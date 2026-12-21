"""KPI dashboard, laporan admin, deteksi pesanan basi, dan ekspor CSV."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from statistics import mean
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import (
    ACTIVE_STATUSES,
    CANCELLED_STATUS,
    COMPLETED_STATUS,
    SOURCES,
    STATUSES,
    Notification,
    Order,
    Part,
    User,
)
from app.services.eta import eta_service
from app.services.orders import order_eager_options
from app.utils import to_wib, today_wib, utcnow, week_bounds_wib


def is_stale(order: Order, now: datetime | None = None) -> bool:
    """True bila pesanan aktif tidak berubah lebih dari 7 hari."""
    current = now or utcnow()
    cutoff = current - timedelta(days=settings.stale_after_days)
    return order.status in ACTIVE_STATUSES and order.last_activity_at < cutoff


def _arrivals_this_week(orders: list[Order], now: datetime) -> int:
    monday, sunday = week_bounds_wib(now)
    hit_ids: set[int] = set()
    for order in orders:
        if order.status in ACTIVE_STATUSES and monday <= order.eta_tanggal <= sunday:
            hit_ids.add(order.id)
        elif order.status == COMPLETED_STATUS and order.tgl_tiba is not None:
            if monday <= to_wib(order.tgl_tiba).date() <= sunday:
                hit_ids.add(order.id)
    return len(hit_ids)


def _all_orders(db: Session) -> list[Order]:
    stmt = select(Order).options(*order_eager_options()).order_by(Order.tgl_pesan.desc(), Order.id.desc())
    return list(db.scalars(stmt).unique().all())


def _unread_count(db: Session, user_id: int) -> int:
    return int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id, Notification.dibaca.is_(False)
            )
        )
        or 0
    )


def dealer_dashboard(db: Session, user: User, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    stmt = (
        select(Order)
        .options(*order_eager_options())
        .where(Order.dealer_id == user.dealer_id)
        .order_by(Order.tgl_pesan.desc(), Order.id.desc())
    )
    orders = list(db.scalars(stmt).unique().all())
    active = [order for order in orders if order.status in ACTIVE_STATUSES]
    notifications = list(
        db.scalars(
            select(Notification)
            .options(selectinload(Notification.order).options(*order_eager_options()))
            .where(Notification.user_id == user.id)
            .order_by(Notification.waktu.desc(), Notification.id.desc())
            .limit(6)
        )
        .unique()
        .all()
    )
    status_counts = {status: 0 for status in STATUSES}
    for order in orders:
        status_counts[order.status] = status_counts.get(order.status, 0) + 1

    return {
        "orders": orders,
        "recent_orders": orders[:5],
        "active_count": len(active),
        "backorder_count": sum(1 for order in active if order.is_backorder),
        "arrivals_this_week": _arrivals_this_week(orders, now),
        "unread_notifications": _unread_count(db, user.id),
        "recent_notifications": notifications,
        "status_counts": status_counts,
        "stale_count": sum(1 for order in active if is_stale(order, now)),
    }


def admin_dashboard(db: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    orders = _all_orders(db)
    active = [order for order in orders if order.status in ACTIVE_STATUSES]
    stale = sorted(
        [order for order in active if is_stale(order, now)],
        key=lambda order: order.last_activity_at,
    )
    status_counts = {status: 0 for status in STATUSES}
    for order in orders:
        status_counts[order.status] = status_counts.get(order.status, 0) + 1

    dealer_count = int(db.scalar(select(func.count(func.distinct(Order.dealer_id)))) or 0)
    part_count = int(db.scalar(select(func.count(Part.id))) or 0)
    metrics = eta_service.metrics() or {}

    return {
        "orders": orders,
        "recent_orders": orders[:6],
        "total_orders": len(orders),
        "active_count": len(active),
        "backorder_count": sum(1 for order in active if order.is_backorder),
        "arrivals_this_week": _arrivals_this_week(orders, now),
        "stale_orders": stale[:6],
        "stale_count": len(stale),
        "status_counts": status_counts,
        "dealer_count": dealer_count,
        "part_count": part_count,
        "model_metrics": metrics,
        "model_available": eta_service.model_available,
    }


def _eta_accuracy(completed: list[Order]) -> dict[str, Any]:
    finished = [order for order in completed if order.tgl_tiba is not None]
    if not finished:
        return {
            "completed_count": 0,
            "on_time_count": 0,
            "on_time_pct": None,
            "avg_abs_error_days": None,
            "late_count": 0,
        }
    on_time = 0
    abs_errors: list[float] = []
    for order in finished:
        arrival_date = to_wib(order.tgl_tiba).date()  # type: ignore[arg-type]
        abs_errors.append(abs((arrival_date - order.eta_tanggal).days))
        if arrival_date <= order.eta_tanggal:
            on_time += 1
    return {
        "completed_count": len(finished),
        "on_time_count": on_time,
        "on_time_pct": on_time / len(finished) * 100.0,
        "avg_abs_error_days": mean(abs_errors),
        "late_count": len(finished) - on_time,
    }


def admin_report(db: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    orders = _all_orders(db)
    active = [order for order in orders if order.status in ACTIVE_STATUSES]
    non_cancelled = [order for order in orders if order.status != CANCELLED_STATUS]
    completed = [order for order in orders if order.status == COMPLETED_STATUS]
    cancelled = [order for order in orders if order.status == CANCELLED_STATUS]

    status_counts = {status: 0 for status in STATUSES}
    for order in orders:
        status_counts[order.status] = status_counts.get(order.status, 0) + 1

    eta_values = [order.eta_hari for order in non_cancelled if order.eta_hari is not None]
    actual_days = [
        (order.tgl_tiba - order.tgl_pesan).total_seconds() / 86400.0
        for order in completed
        if order.tgl_tiba is not None
    ]
    eta_with_specific = sum(1 for order in orders if order.eta_hari is not None)
    accuracy = _eta_accuracy(completed)
    stale_active = sorted(
        [order for order in active if is_stale(order, now)],
        key=lambda order: order.last_activity_at,
    )

    by_source: list[dict[str, Any]] = []
    for source in SOURCES:
        group = [order for order in non_cancelled if order.sumber_pasokan == source]
        group_all = [order for order in orders if order.sumber_pasokan == source]
        group_completed = [order for order in group_all if order.status == COMPLETED_STATUS]
        source_accuracy = _eta_accuracy(group_completed)
        by_source.append(
            {
                "sumber": source,
                "total": len(group_all),
                "aktif": sum(1 for order in group_all if order.status in ACTIVE_STATUSES),
                "selesai": len(group_completed),
                "rata_eta": mean([order.eta_hari for order in group]) if group else None,
                "ketepatan_eta": source_accuracy["on_time_pct"],
            }
        )

    total = len(orders) or 1
    by_status = [
        {
            "status": status,
            "jumlah": status_counts[status],
            "persen": status_counts[status] / total * 100.0,
        }
        for status in STATUSES
    ]
    completed_recent = sorted(
        [order for order in completed if order.tgl_tiba is not None],
        key=lambda order: order.tgl_tiba,  # type: ignore[arg-type,return-value]
        reverse=True,
    )[:10]

    return {
        "generated_at": now,
        "total_orders": len(orders),
        "active_count": len(active),
        "backorder_active": sum(1 for order in active if order.is_backorder),
        "completed_count": len(completed),
        "cancelled_count": len(cancelled),
        "avg_eta_days": mean(eta_values) if eta_values else None,
        "avg_actual_days": mean(actual_days) if actual_days else None,
        "eta_accuracy_pct": accuracy["on_time_pct"],
        "eta_completed_count": accuracy["completed_count"],
        "eta_on_time_count": accuracy["on_time_count"],
        "eta_late_count": accuracy["late_count"],
        "eta_avg_abs_error_days": accuracy["avg_abs_error_days"],
        "eta_specific_pct": eta_with_specific / len(orders) * 100.0 if orders else None,
        "stale_count": len(stale_active),
        "stale_orders": stale_active[:10],
        "by_status": by_status,
        "by_source": by_source,
        "completed_recent": completed_recent,
        "status_counts": status_counts,
    }


def all_orders_for_export(db: Session) -> list[Order]:
    return _all_orders(db)


def _format_wib_iso(value: datetime | None) -> str:
    if value is None:
        return ""
    return to_wib(value).strftime("%Y-%m-%d %H:%M")


def _accuracy_label(order: Order) -> str:
    if order.status == CANCELLED_STATUS:
        return "Dibatalkan"
    if order.status != COMPLETED_STATUS or order.tgl_tiba is None:
        return "Belum tiba"
    return "Tepat waktu" if to_wib(order.tgl_tiba).date() <= order.eta_tanggal else "Terlambat"


CSV_HEADERS = [
    "kode_lacak",
    "dealer",
    "negara",
    "status",
    "part",
    "kategori",
    "model_helm",
    "qty",
    "sumber_pasokan",
    "backorder",
    "tgl_pesan_wib",
    "eta_hari",
    "eta_min",
    "eta_max",
    "eta_tanggal",
    "tgl_tiba_wib",
    "ketepatan_eta",
    "metode_eta",
    "eta_diperbarui_wib",
]


def build_orders_csv(orders: list[Order]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(CSV_HEADERS)
    for order in orders:
        item = order.item_utama
        part = item.part if item else None
        writer.writerow(
            [
                order.kode_lacak,
                order.dealer.nama if order.dealer else "",
                order.dealer.negara if order.dealer else "",
                order.status,
                part.nama if part else "",
                part.kategori if part else "",
                part.model_helm if part else "",
                order.qty_total,
                order.sumber_pasokan,
                "Ya" if order.is_backorder else "Tidak",
                _format_wib_iso(order.tgl_pesan),
                order.eta_hari,
                "" if order.eta_min is None else order.eta_min,
                "" if order.eta_max is None else order.eta_max,
                order.eta_tanggal.isoformat() if order.eta_tanggal else "",
                _format_wib_iso(order.tgl_tiba),
                _accuracy_label(order),
                order.eta_metode,
                _format_wib_iso(order.eta_diperbarui),
            ]
        )
    return buffer.getvalue()


def report_csv_filename(now: datetime | None = None) -> str:
    return f"laporan_arai_parttrack_{today_wib(now):%Y%m%d}.csv"
