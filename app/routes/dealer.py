"""Rute dealer: dashboard, katalog, pesanan, notifikasi. Semua wajib role dealer."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.database import get_db
from app.dependencies import parse_positive_int, require_dealer, validate_csrf
from app.helmets import MODEL_NAMES, helmet_for, helmet_image
from app.models import (
    CATEGORIES,
    SOURCES,
    STATUSES,
    Notification,
    Order,
    OrderItem,
    Part,
    User,
)
from app.routes.common import form_text
from app.services.orders import (
    CANCELLABLE_STATUSES,
    OrderRuleError,
    cancel_order,
    create_order,
    estimate_for_part,
    order_eager_options,
)
from app.services.reports import dealer_dashboard
from app.templating import render
from app.utils import add_flash, format_date_id, format_date_long_id, page_window, safe_next_url, today_wib

router = APIRouter()

CATALOG_PER_PAGE = 9
ORDERS_PER_PAGE = 10
NOTIFS_PER_PAGE = 12


def _dealer_order_or_404(db: Session, user: User, order_id: int) -> Order:
    """Ambil pesanan milik dealer sendiri; pesanan dealer lain diperlakukan tidak ada (404)."""
    order = db.scalar(
        select(Order)
        .options(*order_eager_options())
        .where(Order.id == order_id, Order.dealer_id == user.dealer_id)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    return order


def _part_json(part: Part) -> dict[str, object]:
    return {
        "id": part.id,
        "nama": part.nama,
        "kategori": part.kategori,
        "model_helm": part.model_helm,
        "stok": part.stok_distributor,
        "sumber_pasokan": part.sumber_pasokan,
        "gambar": helmet_image(part.model_helm),
        "alt": helmet_for(part.model_helm)["alt"],
    }


def _new_order_context(
    db: Session,
    *,
    selected_part_id: int | None,
    qty: int | None,
    nama: str,
    errors: dict[str, str],
) -> dict[str, object]:
    parts = list(
        db.scalars(select(Part).order_by(Part.model_helm, Part.kategori, Part.nama)).all()
    )
    part = db.get(Part, selected_part_id) if selected_part_id else None
    prediction = None
    antrean = None
    if part is not None and qty is not None and 1 <= qty <= 10:
        prediction, antrean = estimate_for_part(db, part, qty)
    return {
        "page_title": "Buat Pesanan",
        "parts": parts,
        "parts_json": [_part_json(item) for item in parts],
        "selected_part": part,
        "qty": qty if qty is not None else 1,
        "nama_pelanggan": nama,
        "prediction": prediction,
        "antrean": antrean,
        "errors": errors,
        "error_message": errors.get("form") if errors else None,
        "today_label": format_date_long_id(today_wib()),
        "eta_hari_label": format_date_id(
            prediction.eta_tanggal if prediction else today_wib()
        ),
        "eta_tanggal_panjang": format_date_long_id(prediction.eta_tanggal)
        if prediction
        else "",
        "estimasi_url": "/api/estimasi",
    }


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    data = dealer_dashboard(db, user)
    return render(
        request,
        "dealer/dashboard.html",
        {
            "page_title": "Dashboard Dealer",
            **data,
            "today_label": format_date_long_id(today_wib()),
        },
    )


# --------------------------------------------------------------------- katalog
@router.get("/katalog")
def catalog(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    qp = request.query_params
    q = (qp.get("q") or "").strip()[:80]
    model_helm = (qp.get("model_helm") or "").strip()[:60]
    kategori = (qp.get("kategori") or "").strip()[:40]
    sumber = (qp.get("sumber_pasokan") or "").strip()[:40]
    stok_filter = (qp.get("stok") or "").strip()[:10]
    page = parse_positive_int(qp.get("page"), default=1, maximum=100_000) or 1

    conditions = []
    if q:
        conditions.append(
            or_(
                Part.nama.icontains(q, autoescape=True),
                Part.deskripsi.icontains(q, autoescape=True),
            )
        )
    if model_helm:
        conditions.append(Part.model_helm == model_helm)
    if kategori:
        conditions.append(Part.kategori == kategori)
    if sumber:
        conditions.append(Part.sumber_pasokan == sumber)
    if stok_filter == "tersedia":
        conditions.append(Part.stok_distributor > 0)
    elif stok_filter == "kosong":
        conditions.append(Part.stok_distributor == 0)

    total = int(db.scalar(select(func.count(Part.id)).where(*conditions)) or 0)
    pager = page_window(total, page, CATALOG_PER_PAGE)
    parts = list(
        db.scalars(
            select(Part)
            .where(*conditions)
            .order_by(Part.model_helm, Part.kategori, Part.nama)
            .offset(pager["start"])
            .limit(CATALOG_PER_PAGE)
        ).all()
    )
    filters = {
        "q": q,
        "model_helm": model_helm,
        "kategori": kategori,
        "sumber_pasokan": sumber,
        "stok": stok_filter,
    }
    has_filters = any(filters.values())
    return render(
        request,
        "dealer/catalog.html",
        {
            "page_title": "Katalog Part",
            "parts": parts,
            "pager": pager,
            "filters": filters,
            "has_filters": has_filters,
            "models": MODEL_NAMES,
            "categories": CATEGORIES,
            "sources": SOURCES,
        },
    )


# ----------------------------------------------------------------- buat pesanan
@router.get("/pesanan/baru")
def new_order_form(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    part_id = parse_positive_int(request.query_params.get("part_id"), default=None, maximum=10**9)
    qty_raw = request.query_params.get("qty")
    qty = parse_positive_int(qty_raw, default=1, minimum=1, maximum=10)
    errors: dict[str, str] = {}
    if part_id is not None and db.get(Part, part_id) is None:
        errors["part_id"] = "Part yang dipilih tidak ditemukan. Silakan pilih part lain."
        part_id = None
    if qty is None:
        errors["qty"] = "Jumlah harus bilangan bulat antara 1 dan 10."
        qty = 1
    context = _new_order_context(
        db, selected_part_id=part_id, qty=qty, nama="", errors=errors
    )
    return render(request, "dealer/new_order.html", context)


@router.post("/pesanan/baru")
async def new_order_submit(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    part_id_raw = form_text(form, "part_id")
    qty_raw = form_text(form, "qty")
    nama = form_text(form, "nama_pelanggan")

    errors: dict[str, str] = {}
    part_id = parse_positive_int(part_id_raw, default=None, maximum=10**9)
    qty = parse_positive_int(qty_raw, default=None, minimum=1, maximum=10)
    if part_id is None:
        errors["part_id"] = (
            "Pilih part yang akan dipesan." if not part_id_raw else "Part yang dipilih tidak valid."
        )
    if qty is None:
        errors["qty"] = "Jumlah harus bilangan bulat antara 1 dan 10."
    if len(nama) > 40:
        errors["nama_pelanggan"] = "Nama panggilan pelanggan maksimal 40 karakter."
    part = db.get(Part, part_id) if part_id is not None else None
    if part_id is not None and part is None:
        errors["part_id"] = "Part yang dipilih tidak ditemukan. Silakan pilih part lain."

    if errors:
        context = _new_order_context(
            db,
            selected_part_id=part.id if part is not None else None,
            qty=qty if qty is not None else 1,
            nama=nama,
            errors=errors,
        )
        return render(request, "dealer/new_order.html", context, status_code=400)

    assert part is not None and qty is not None
    try:
        order = create_order(
            db,
            dealer_id=user.dealer_id,  # type: ignore[arg-type]
            user_id=user.id,
            part=part,
            qty=qty,
            nama_pelanggan=nama or None,
        )
    except OrderRuleError as exc:
        context = _new_order_context(
            db, selected_part_id=part.id, qty=qty, nama=nama, errors={"form": str(exc)}
        )
        return render(request, "dealer/new_order.html", context, status_code=400)

    add_flash(
        request,
        f"Pesanan {order.kode_lacak} berhasil dibuat. Simpan kode lacak ini untuk pelanggan Anda.",
        "success",
    )
    return RedirectResponse(f"/pesanan/{order.id}?dibuat=1", status_code=303)


# ----------------------------------------------------------------- daftar pesanan
@router.get("/pesanan")
def orders_list(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    qp = request.query_params
    q = (qp.get("q") or "").strip()[:80]
    status = (qp.get("status") or "").strip()[:20]
    page = parse_positive_int(qp.get("page"), default=1, maximum=100_000) or 1

    base_conditions = [Order.dealer_id == user.dealer_id]
    conditions = list(base_conditions)
    if status:
        conditions.append(Order.status == status)
    if q:
        conditions.append(
            or_(
                Order.kode_lacak.icontains(q, autoescape=True),
                func.coalesce(Order.nama_pelanggan, "").icontains(q, autoescape=True),
                Order.items.any(OrderItem.part.has(Part.nama.icontains(q, autoescape=True))),
                Order.items.any(OrderItem.part.has(Part.model_helm.icontains(q, autoescape=True))),
            )
        )

    total = int(db.scalar(select(func.count(Order.id)).where(*conditions)) or 0)
    pager = page_window(total, page, ORDERS_PER_PAGE)
    orders = list(
        db.scalars(
            select(Order)
            .options(*order_eager_options())
            .where(*conditions)
            .order_by(Order.tgl_pesan.desc(), Order.id.desc())
            .offset(pager["start"])
            .limit(ORDERS_PER_PAGE)
        )
        .unique()
        .all()
    )
    status_counts = {name: 0 for name in STATUSES}
    rows = db.execute(
        select(Order.status, func.count(Order.id)).where(*base_conditions).group_by(Order.status)
    ).all()
    for row_status, count in rows:
        status_counts[row_status] = count
    all_count = sum(status_counts.values())
    filters = {"q": q, "status": status}
    return render(
        request,
        "dealer/orders.html",
        {
            "page_title": "Pesanan Saya",
            "orders": orders,
            "pager": pager,
            "filters": filters,
            "has_filters": bool(q or status),
            "statuses": STATUSES,
            "status_counts": status_counts,
            "all_count": all_count,
        },
    )


# ------------------------------------------------------------------ detail pesanan
@router.get("/pesanan/{order_id}")
def order_detail(
    order_id: int,
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    order = _dealer_order_or_404(db, user, order_id)
    return render(
        request,
        "dealer/order_detail.html",
        {
            "page_title": f"Pesanan {order.kode_lacak}",
            "order": order,
            "part": order.part,
            "cancellable": order.status in CANCELLABLE_STATUSES,
            "dibuat": request.query_params.get("dibuat") == "1",
            "max_note": 300,
        },
    )


@router.post("/pesanan/{order_id}/batal")
async def cancel_order_submit(
    order_id: int,
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    order = _dealer_order_or_404(db, user, order_id)
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    catatan = form_text(form, "catatan")
    try:
        cancel_order(db, order=order, actor=user, catatan=catatan or None)
    except OrderRuleError as exc:
        add_flash(request, str(exc), "error")
    else:
        add_flash(request, f"Pesanan {order.kode_lacak} telah dibatalkan.", "success")
    return RedirectResponse(f"/pesanan/{order.id}", status_code=303)


# ------------------------------------------------------------------- notifikasi
@router.get("/notifikasi")
def notifications_list(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> object:
    page = parse_positive_int(request.query_params.get("page"), default=1, maximum=100_000) or 1
    total = int(
        db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id)) or 0
    )
    pager = page_window(total, page, NOTIFS_PER_PAGE)
    notifications = list(
        db.scalars(
            select(Notification)
            .options(selectinload(Notification.order))
            .where(Notification.user_id == user.id)
            .order_by(Notification.waktu.desc(), Notification.id.desc())
            .offset(pager["start"])
            .limit(NOTIFS_PER_PAGE)
        ).all()
    )
    unread_total = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user.id, Notification.dibaca.is_(False)
            )
        )
        or 0
    )
    return render(
        request,
        "dealer/notifications.html",
        {
            "page_title": "Notifikasi",
            "notifications": notifications,
            "pager": pager,
            "unread_total": unread_total,
        },
    )


@router.post("/notifikasi/{notification_id}/baca")
async def notification_mark_read(
    notification_id: int,
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if notification is None:
        raise HTTPException(status_code=404, detail="Notifikasi tidak ditemukan.")
    if not notification.dibaca:
        notification.dibaca = True
        db.commit()
    destination = safe_next_url(form_text(form, "next")) or "/notifikasi"
    if not destination.startswith("/"):
        destination = "/notifikasi"
    return RedirectResponse(destination, status_code=303)


@router.post("/notifikasi/baca-semua")
async def notifications_mark_all(
    request: Request,
    user: User = Depends(require_dealer),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.dibaca.is_(False))
        .values(dibaca=True)
    )
    db.commit()
    count = result.rowcount or 0
    if count:
        add_flash(request, f"{count} notifikasi ditandai sudah dibaca.", "success")
    else:
        add_flash(request, "Tidak ada notifikasi belum dibaca.", "info")
    return RedirectResponse("/notifikasi", status_code=303)
