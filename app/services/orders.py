"""Logika bisnis pesanan: ETA, pembuatan pesanan, transisi status, notifikasi."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    ACTIVE_STATUSES,
    CANCELLED_STATUS,
    COMPLETED_STATUS,
    STATUSES,
    Dealer,
    Notification,
    Order,
    OrderItem,
    Part,
    StatusLog,
    User,
)
from app.security import generate_tracking_code
from app.services.eta import PredictionResult, eta_service
from app.utils import format_date_id, today_wib, utcnow

# Alur status wajib PRD: Diterima -> Diproses -> Dikirim -> Tiba.
# Dibatalkan hanya boleh sebelum Dikirim (dari Diterima atau Diproses).
ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "Diterima": ("Diproses", "Dibatalkan"),
    "Diproses": ("Dikirim", "Dibatalkan"),
    "Dikirim": ("Tiba",),
    "Tiba": (),
    "Dibatalkan": (),
}
CANCELLABLE_STATUSES: tuple[str, ...] = ("Diterima", "Diproses")
QUEUE_STATUSES: tuple[str, ...] = ("Diterima", "Diproses")

DEFAULT_STATUS_NOTES: dict[str, str] = {
    "Diproses": "Pesanan sedang diproses distributor.",
    "Dikirim": "Pesanan dikirim ke dealer.",
    "Tiba": "Pesanan diterima dealer.",
    "Dibatalkan": "Pesanan dibatalkan sebelum dikirim.",
}


class OrderRuleError(ValueError):
    """Pelanggaran aturan bisnis pesanan (pesan aman ditampilkan ke pengguna)."""


def order_eager_options():
    return (
        selectinload(Order.items).selectinload(OrderItem.part),
        selectinload(Order.dealer),
        selectinload(Order.status_logs).selectinload(StatusLog.user),
    )


def generate_unique_tracking_code(db: Session) -> str:
    for _ in range(25):
        code = generate_tracking_code()
        exists = db.scalar(select(Order.id).where(Order.kode_lacak == code))
        if not exists:
            return code
    raise RuntimeError("Gagal membuat kode lacak unik.")


def queue_length_for_part(db: Session, part_id: int, exclude_order_id: int | None = None) -> int:
    """Panjang antrean = pesanan aktif yang belum dikirim untuk part yang sama."""
    stmt = (
        select(func.count(func.distinct(Order.id)))
        .select_from(Order)
        .join(OrderItem)
        .where(OrderItem.part_id == part_id, Order.status.in_(QUEUE_STATUSES))
    )
    if exclude_order_id is not None:
        stmt = stmt.where(Order.id != exclude_order_id)
    return int(db.scalar(stmt) or 0)


def notify_dealer_users(
    db: Session, dealer_id: int, order_id: int, pesan: str, waktu: datetime | None = None
) -> int:
    recipients = db.scalars(
        select(User).where(
            User.dealer_id == dealer_id, User.role == "dealer", User.aktif.is_(True)
        )
    ).all()
    sent_at = waktu or utcnow()
    for user in recipients:
        db.add(Notification(user_id=user.id, order_id=order_id, pesan=pesan, dibaca=False, waktu=sent_at))
    return len(recipients)


def _eta_span(prediction: PredictionResult) -> str:
    if prediction.eta_min is not None and prediction.eta_max is not None:
        return f"rentang {prediction.eta_min}–{prediction.eta_max} hari"
    return "rentang tidak tersedia (mode cadangan)"


def _clean_note(note: str | None, fallback: str | None = None) -> str | None:
    cleaned = (note or "").strip()
    if len(cleaned) > 300:
        raise OrderRuleError("Catatan maksimal 300 karakter.")
    return cleaned or fallback


def estimate_for_part(
    db: Session,
    part: Part,
    qty: int,
    *,
    antrean: int | None = None,
    hari_ini: date | None = None,
) -> tuple[PredictionResult, int]:
    """Hitung ETA untuk part+qty berdasarkan kondisi antrean saat ini."""
    if not 1 <= qty <= 10:
        raise OrderRuleError("Jumlah pesanan harus antara 1 dan 10.")
    today = hari_ini or today_wib()
    queue = queue_length_for_part(db, part.id) if antrean is None else max(0, int(antrean))
    prediction = eta_service.predict_for_part(part, qty, queue, bulan=today.month, hari_ini=today)
    return prediction, queue


def create_order(
    db: Session,
    *,
    dealer_id: int,
    user_id: int,
    part: Part,
    qty: int,
    nama_pelanggan: str | None = None,
    now: datetime | None = None,
) -> Order:
    if not 1 <= qty <= 10:
        raise OrderRuleError("Jumlah pesanan harus antara 1 dan 10.")
    nickname = (nama_pelanggan or "").strip() or None
    if nickname and len(nickname) > 40:
        raise OrderRuleError("Nama panggilan pelanggan maksimal 40 karakter.")

    now = now or utcnow()
    today = today_wib(now)
    prediction, queue = estimate_for_part(db, part, qty, hari_ini=today)
    code = generate_unique_tracking_code(db)

    order = Order(
        dealer_id=dealer_id,
        kode_lacak=code,
        status="Diterima",
        nama_pelanggan=nickname,
        tgl_pesan=now,
        eta_hari=prediction.eta_hari,
        eta_min=prediction.eta_min,
        eta_max=prediction.eta_max,
        eta_tanggal=prediction.eta_tanggal,
        eta_metode=prediction.eta_metode,
        sumber_pasokan=prediction.sumber_pasokan,
        is_backorder=prediction.is_backorder,
        stok_saat_pesan=max(0, int(part.stok_distributor)),
        antrean_saat_pesan=queue,
        bulan_pesan=today.month,
    )
    order.items.append(OrderItem(part_id=part.id, qty=qty))
    order.status_logs.append(
        StatusLog(
            status="Diterima",
            catatan="Pesanan dibuat dan ETA dihitung.",
            waktu=now,
            user_id=user_id,
        )
    )
    db.add(order)
    db.flush()

    suffix = "" if not prediction.is_fallback else " (mode cadangan: bukan prediksi AI)"
    message = (
        f"Pesanan {code} dibuat dengan status Diterima. ETA {prediction.eta_hari} hari "
        f"({_eta_span(prediction)}), perkiraan tiba {format_date_id(prediction.eta_tanggal)}{suffix}."
    )
    notify_dealer_users(db, dealer_id, order.id, message, waktu=now)
    db.commit()
    db.refresh(order)
    return order


def change_status(
    db: Session,
    *,
    order: Order,
    new_status: str,
    actor: User,
    catatan: str | None = None,
    now: datetime | None = None,
) -> Order:
    if new_status not in STATUSES:
        raise OrderRuleError("Status tujuan tidak dikenal.")
    if order.status == new_status:
        raise OrderRuleError(f"Pesanan sudah berstatus {new_status}.")
    allowed = ALLOWED_TRANSITIONS.get(order.status, ())
    if new_status not in allowed:
        if not allowed:
            detail = f"Pesanan berstatus {order.status} sudah final dan tidak dapat diubah."
        else:
            allowed_text = ", ".join(allowed)
            if order.status == "Dikirim" and new_status == CANCELLED_STATUS:
                detail = "Pesanan yang sudah Dikirim tidak dapat dibatalkan."
            else:
                detail = (
                    f"Transisi status tidak sah: {order.status} → {new_status}. "
                    f"Status yang diizinkan: {allowed_text}."
                )
        raise OrderRuleError(detail)

    now = now or utcnow()
    note = _clean_note(catatan, DEFAULT_STATUS_NOTES.get(new_status))
    order.status = new_status
    if new_status == COMPLETED_STATUS:
        order.tgl_tiba = now
    order.status_logs.append(
        StatusLog(status=new_status, catatan=note, waktu=now, user_id=actor.id if actor else None)
    )
    db.flush()

    code = order.kode_lacak
    if new_status == "Dibatalkan":
        message = f"Pesanan {code} dibatalkan sebelum dikirim."
    elif new_status == "Tiba":
        message = f"Pesanan {code} telah tiba di dealer."
    else:
        message = f"Status pesanan {code} diperbarui: {new_status}."
    if note and note != DEFAULT_STATUS_NOTES.get(new_status):
        message = f"{message} Catatan: {note}"

    notify_dealer_users(db, order.dealer_id, order.id, message, waktu=now)
    db.commit()
    db.refresh(order)
    return order


def cancel_order(
    db: Session, *, order: Order, actor: User, catatan: str | None = None, now: datetime | None = None
) -> Order:
    """Pembatalan oleh dealer (hanya pemilik, hanya sebelum Dikirim—dicek route & service)."""
    if order.status not in CANCELLABLE_STATUSES:
        raise OrderRuleError(
            f"Pesanan berstatus {order.status} tidak dapat dibatalkan. Pembatalan hanya sebelum Dikirim."
        )
    note = _clean_note(catatan, "Dibatalkan oleh dealer sebelum dikirim.")
    return change_status(db, order=order, new_status="Dibatalkan", actor=actor, catatan=note, now=now)


def update_eta(
    db: Session, *, order: Order, actor: User, now: datetime | None = None
) -> tuple[PredictionResult, bool]:
    if order.status in (COMPLETED_STATUS, CANCELLED_STATUS):
        raise OrderRuleError("ETA tidak dapat diperbarui untuk pesanan yang sudah tiba atau dibatalkan.")
    part = order.part
    if part is None:
        raise OrderRuleError("Part pada pesanan tidak ditemukan.")
    qty = order.qty_total
    now = now or utcnow()
    today = today_wib(now)
    queue = queue_length_for_part(db, part.id, exclude_order_id=order.id)
    prediction = eta_service.predict_for_part(part, qty, queue, bulan=today.month, hari_ini=today)

    before = (
        order.eta_hari,
        order.eta_min,
        order.eta_max,
        order.eta_tanggal,
        order.sumber_pasokan,
        order.stok_saat_pesan,
        order.antrean_saat_pesan,
    )
    order.eta_hari = prediction.eta_hari
    order.eta_min = prediction.eta_min
    order.eta_max = prediction.eta_max
    order.eta_tanggal = prediction.eta_tanggal
    order.eta_metode = prediction.eta_metode
    order.eta_diperbarui = now
    order.sumber_pasokan = prediction.sumber_pasokan
    order.is_backorder = prediction.is_backorder
    order.stok_saat_pesan = max(0, int(part.stok_distributor))
    order.antrean_saat_pesan = queue
    order.bulan_pesan = today.month
    after = (
        order.eta_hari,
        order.eta_min,
        order.eta_max,
        order.eta_tanggal,
        order.sumber_pasokan,
        order.stok_saat_pesan,
        order.antrean_saat_pesan,
    )
    changed = before != after
    suffix = "" if not prediction.is_fallback else " (mode cadangan: bukan prediksi AI)"
    if changed:
        message = (
            f"ETA pesanan {order.kode_lacak} diperbarui: {prediction.eta_hari} hari "
            f"({_eta_span(prediction)}), perkiraan tiba {format_date_id(prediction.eta_tanggal)}{suffix}."
        )
    else:
        message = (
            f"ETA pesanan {order.kode_lacak} ditinjau ulang dan tidak berubah: {prediction.eta_hari} hari "
            f"({_eta_span(prediction)}), perkiraan tiba {format_date_id(prediction.eta_tanggal)}{suffix}."
        )
    notify_dealer_users(db, order.dealer_id, order.id, message, waktu=now)
    db.commit()
    db.refresh(order)
    return prediction, changed


def status_after(order_status: str) -> tuple[str, ...]:
    """Daftar status tujuan yang sah dari status saat ini (untuk form admin)."""
    return ALLOWED_TRANSITIONS.get(order_status, ())


def order_summary_counts(orders: list[Order]) -> dict[str, Any]:
    return {
        "total": len(orders),
        "aktif": sum(1 for order in orders if order.status in ACTIVE_STATUSES),
    }
