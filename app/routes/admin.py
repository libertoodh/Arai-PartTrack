"""Rute admin: dashboard, CRUD part, pesanan & status, laporan/CSV, evaluasi model."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import parse_positive_int, require_admin, validate_csrf
from app.helmets import MODEL_NAMES
from app.ml.train import train_and_evaluate
from app.models import (
    CATEGORIES,
    COMPLETED_STATUS,
    CANCELLED_STATUS,
    SOURCES,
    STATUSES,
    Dealer,
    Order,
    OrderItem,
    Part,
    User,
)
from app.routes.common import form_text
from app.services.eta import eta_service
from app.services.orders import (
    OrderRuleError,
    change_status,
    order_eager_options,
    status_after,
    update_eta,
)
from app.services.reports import (
    admin_dashboard,
    admin_report,
    all_orders_for_export,
    build_orders_csv,
    report_csv_filename,
)
from app.templating import render
from app.utils import add_flash, format_date_id, page_window

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin")

PARTS_PER_PAGE = 10
ORDERS_PER_PAGE = 12


# ------------------------------------------------------------------ dashboard
@router.get("")
def admin_home(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    data = admin_dashboard(db)
    return render(
        request,
        "admin/dashboard.html",
        {"page_title": "Dashboard Admin", "admin": admin, **data},
    )


# ----------------------------------------------------------------------- part
def _validate_part_form(
    db: Session, form, *, part_id: int | None = None
) -> tuple[dict[str, object], dict[str, str]]:
    errors: dict[str, str] = {}
    nama = form_text(form, "nama")
    kategori = form_text(form, "kategori")
    model_helm = form_text(form, "model_helm")
    stok_raw = form_text(form, "stok_distributor")
    sumber = form_text(form, "sumber_pasokan")
    deskripsi = form_text(form, "deskripsi")

    if not nama:
        errors["nama"] = "Nama part wajib diisi."
    elif len(nama) < 3:
        errors["nama"] = "Nama part minimal 3 karakter."
    elif len(nama) > 140:
        errors["nama"] = "Nama part maksimal 140 karakter."

    if kategori not in CATEGORIES:
        errors["kategori"] = "Pilih kategori yang tersedia."
    if model_helm not in MODEL_NAMES:
        errors["model_helm"] = "Pilih model helm yang tersedia."

    stok = parse_positive_int(stok_raw, default=None, minimum=0, maximum=9999)
    if stok is None:
        errors["stok_distributor"] = "Stok harus bilangan bulat antara 0 dan 9.999."
    if sumber not in SOURCES:
        errors["sumber_pasokan"] = "Pilih sumber pasokan yang tersedia."
    if len(deskripsi) > 500:
        errors["deskripsi"] = "Deskripsi maksimal 500 karakter."

    if "nama" not in errors and "kategori" not in errors and "model_helm" not in errors:
        duplicate = select(Part.id).where(
            func.lower(Part.nama) == nama.lower(),
            func.lower(Part.kategori) == kategori.lower(),
            func.lower(Part.model_helm) == model_helm.lower(),
        )
        if part_id is not None:
            duplicate = duplicate.where(Part.id != part_id)
        if db.scalar(duplicate) is not None:
            errors["nama"] = (
                "Part dengan nama, kategori, dan model helm yang sama sudah terdaftar."
            )

    data: dict[str, object] = {
        "nama": nama,
        "kategori": kategori,
        "model_helm": model_helm,
        "stok_distributor": stok,
        "sumber_pasokan": sumber,
        "deskripsi": deskripsi or None,
    }
    return data, errors


def _part_form_context(
    part: Part | None,
    values: dict[str, object],
    errors: dict[str, str],
    *,
    mode: str,
) -> dict[str, object]:
    if mode == "ubah" and part is not None:
        title = f"Ubah Part — {part.nama}"
    else:
        title = "Tambah Part Baru"
    return {
        "page_title": title,
        "part": part,
        "values": values,
        "errors": errors,
        "mode": mode,
        "form_title": title,
        "categories": CATEGORIES,
        "models": MODEL_NAMES,
        "sources": SOURCES,
    }


def _part_to_values(part: Part) -> dict[str, object]:
    return {
        "nama": part.nama,
        "kategori": part.kategori,
        "model_helm": part.model_helm,
        "stok_distributor": str(part.stok_distributor),
        "sumber_pasokan": part.sumber_pasokan,
        "deskripsi": part.deskripsi or "",
    }


@router.get("/part")
def parts_list(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    qp = request.query_params
    q = (qp.get("q") or "").strip()[:80]
    model_helm = (qp.get("model_helm") or "").strip()[:60]
    kategori = (qp.get("kategori") or "").strip()[:40]
    sumber = (qp.get("sumber_pasokan") or "").strip()[:40]
    page = parse_positive_int(qp.get("page"), default=1, maximum=100_000) or 1

    conditions = []
    if q:
        conditions.append(
            or_(
                Part.nama.icontains(q, autoescape=True),
                Part.deskripsi.icontains(q, autoescape=True),
                Part.model_helm.icontains(q, autoescape=True),
            )
        )
    if model_helm:
        conditions.append(Part.model_helm == model_helm)
    if kategori:
        conditions.append(Part.kategori == kategori)
    if sumber:
        conditions.append(Part.sumber_pasokan == sumber)

    total = int(db.scalar(select(func.count(Part.id)).where(*conditions)) or 0)
    pager = page_window(total, page, PARTS_PER_PAGE)
    parts = list(
        db.scalars(
            select(Part)
            .where(*conditions)
            .order_by(Part.model_helm, Part.kategori, Part.nama)
            .offset(pager["start"])
            .limit(PARTS_PER_PAGE)
        ).all()
    )
    filters = {
        "q": q,
        "model_helm": model_helm,
        "kategori": kategori,
        "sumber_pasokan": sumber,
    }
    return render(
        request,
        "admin/parts.html",
        {
            "page_title": "Kelola Part",
            "admin": admin,
            "parts": parts,
            "pager": pager,
            "filters": filters,
            "has_filters": any(filters.values()),
            "models": MODEL_NAMES,
            "categories": CATEGORIES,
            "sources": SOURCES,
        },
    )


@router.get("/part/baru")
def part_new_form(
    request: Request,
    admin: User = Depends(require_admin),
) -> object:
    values: dict[str, object] = {
        "nama": "",
        "kategori": CATEGORIES[0],
        "model_helm": MODEL_NAMES[0],
        "stok_distributor": "0",
        "sumber_pasokan": SOURCES[0],
        "deskripsi": "",
    }
    return render(
        request, "admin/part_form.html", _part_form_context(None, values, {}, mode="baru")
    )


@router.post("/part/baru")
async def part_new_submit(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    values = {
        "nama": form_text(form, "nama"),
        "kategori": form_text(form, "kategori"),
        "model_helm": form_text(form, "model_helm"),
        "stok_distributor": form_text(form, "stok_distributor"),
        "sumber_pasokan": form_text(form, "sumber_pasokan"),
        "deskripsi": form_text(form, "deskripsi"),
    }
    data, errors = _validate_part_form(db, form)
    if errors:
        return render(
            request,
            "admin/part_form.html",
            _part_form_context(None, values, errors, mode="baru"),
            status_code=400,
        )
    part = Part(
        nama=data["nama"],
        kategori=data["kategori"],
        model_helm=data["model_helm"],
        stok_distributor=data["stok_distributor"],
        sumber_pasokan=data["sumber_pasokan"],
        deskripsi=data["deskripsi"],
    )
    db.add(part)
    db.commit()
    db.refresh(part)
    add_flash(request, f"Part “{part.nama}” berhasil ditambahkan.", "success")
    return RedirectResponse("/admin/part", status_code=303)


@router.get("/part/{part_id}/ubah")
def part_edit_form(
    part_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    part = db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=404, detail="Part tidak ditemukan.")
    return render(
        request,
        "admin/part_form.html",
        _part_form_context(part, _part_to_values(part), {}, mode="ubah"),
    )


@router.post("/part/{part_id}/ubah")
async def part_edit_submit(
    part_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    part = db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=404, detail="Part tidak ditemukan.")
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    values = {
        "nama": form_text(form, "nama"),
        "kategori": form_text(form, "kategori"),
        "model_helm": form_text(form, "model_helm"),
        "stok_distributor": form_text(form, "stok_distributor"),
        "sumber_pasokan": form_text(form, "sumber_pasokan"),
        "deskripsi": form_text(form, "deskripsi"),
    }
    data, errors = _validate_part_form(db, form, part_id=part.id)
    if errors:
        return render(
            request,
            "admin/part_form.html",
            _part_form_context(part, values, errors, mode="ubah"),
            status_code=400,
        )
    part.nama = str(data["nama"])
    part.kategori = str(data["kategori"])
    part.model_helm = str(data["model_helm"])
    part.stok_distributor = int(data["stok_distributor"])  # type: ignore[arg-type]
    part.sumber_pasokan = str(data["sumber_pasokan"])
    part.deskripsi = data["deskripsi"]  # type: ignore[assignment]
    db.commit()
    add_flash(request, f"Part “{part.nama}” berhasil diperbarui.", "success")
    return RedirectResponse("/admin/part", status_code=303)


@router.post("/part/{part_id}/hapus")
async def part_delete(
    part_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    part = db.get(Part, part_id)
    if part is None:
        raise HTTPException(status_code=404, detail="Part tidak ditemukan.")
    used = int(
        db.scalar(select(func.count(OrderItem.id)).where(OrderItem.part_id == part.id)) or 0
    )
    if used > 0:
        add_flash(
            request,
            f"Part “{part.nama}” tidak dapat dihapus karena dipakai oleh {used} item pesanan. "
            "Ubah stok atau datanya bila perlu.",
            "error",
        )
        return RedirectResponse("/admin/part", status_code=303)
    name = part.nama
    db.delete(part)
    db.commit()
    add_flash(request, f"Part “{name}” berhasil dihapus.", "success")
    return RedirectResponse("/admin/part", status_code=303)


# -------------------------------------------------------------------- pesanan
def _admin_orders_query(request: Request) -> tuple[list, dict[str, object], int, int]:
    qp = request.query_params
    q = (qp.get("q") or "").strip()[:80]
    status = (qp.get("status") or "").strip()[:20]
    sumber = (qp.get("sumber_pasokan") or "").strip()[:40]
    backorder = (qp.get("backorder") or "").strip()[:10]
    page = parse_positive_int(qp.get("page"), default=1, maximum=100_000) or 1

    conditions = []
    if status:
        conditions.append(Order.status == status)
    if sumber:
        conditions.append(Order.sumber_pasokan == sumber)
    if backorder == "ya":
        conditions.append(Order.is_backorder.is_(True))
    elif backorder == "tidak":
        conditions.append(Order.is_backorder.is_(False))
    if q:
        conditions.append(
            or_(
                Order.kode_lacak.icontains(q, autoescape=True),
                func.coalesce(Order.nama_pelanggan, "").icontains(q, autoescape=True),
                Order.dealer.has(Dealer.nama.icontains(q, autoescape=True)),
                Order.items.any(
                    OrderItem.part.has(
                        or_(
                            Part.nama.icontains(q, autoescape=True),
                            Part.model_helm.icontains(q, autoescape=True),
                        )
                    )
                ),
            )
        )
    filters = {
        "q": q,
        "status": status,
        "sumber_pasokan": sumber,
        "backorder": backorder,
    }
    return conditions, filters, page, len(conditions)


@router.get("/pesanan")
def admin_orders_list(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    conditions, filters, page, _ = _admin_orders_query(request)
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
    return render(
        request,
        "admin/orders.html",
        {
            "page_title": "Kelola Pesanan",
            "admin": admin,
            "orders": orders,
            "pager": pager,
            "filters": filters,
            "has_filters": any(filters.values()),
            "statuses": STATUSES,
            "sources": SOURCES,
        },
    )


def _admin_order_or_404(db: Session, order_id: int) -> Order:
    order = db.scalar(
        select(Order).options(*order_eager_options()).where(Order.id == order_id)
    )
    if order is None:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    return order


@router.get("/pesanan/{order_id}")
def admin_order_detail(
    order_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    order = _admin_order_or_404(db, order_id)
    next_statuses = status_after(order.status)
    return render(
        request,
        "admin/order_detail.html",
        {
            "page_title": f"Pesanan {order.kode_lacak}",
            "admin": admin,
            "order": order,
            "part": order.part,
            "next_statuses": next_statuses,
            "can_update_eta": order.status not in (COMPLETED_STATUS, CANCELLED_STATUS),
            "max_note": 300,
        },
    )


@router.post("/pesanan/{order_id}/status")
async def admin_order_status(
    order_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    order = _admin_order_or_404(db, order_id)
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    new_status = form_text(form, "status")
    catatan = form_text(form, "catatan")
    try:
        change_status(
            db, order=order, new_status=new_status, actor=admin, catatan=catatan or None
        )
    except OrderRuleError as exc:
        add_flash(request, str(exc), "error")
    else:
        add_flash(
            request,
            f"Status pesanan {order.kode_lacak} berhasil diubah menjadi {order.status}.",
            "success",
        )
    return RedirectResponse(f"/admin/pesanan/{order.id}", status_code=303)


@router.post("/pesanan/{order_id}/eta")
async def admin_order_eta(
    order_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    order = _admin_order_or_404(db, order_id)
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    try:
        prediction, changed = update_eta(db, order=order, actor=admin)
    except OrderRuleError as exc:
        add_flash(request, str(exc), "error")
    else:
        suffix = (
            f" Perkiraan tiba {format_date_id(prediction.eta_tanggal)}."
            if not prediction.is_fallback
            else " (mode cadangan: bukan prediksi AI)."
        )
        if changed:
            add_flash(
                request,
                f"ETA pesanan {order.kode_lacak} diperbarui menjadi {prediction.eta_hari} hari.{suffix}",
                "success",
            )
        else:
            add_flash(
                request,
                f"ETA pesanan {order.kode_lacak} ditinjau ulang dan tidak berubah: "
                f"{prediction.eta_hari} hari.{suffix}",
                "info",
            )
    return RedirectResponse(f"/admin/pesanan/{order.id}", status_code=303)


# -------------------------------------------------------------------- laporan
@router.get("/laporan")
def admin_reports(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> object:
    report = admin_report(db)
    return render(
        request,
        "admin/reports.html",
        {"page_title": "Laporan Operasional", "admin": admin, "report": report},
    )


@router.get("/laporan.csv")
def admin_reports_csv(
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    orders = all_orders_for_export(db)
    content = build_orders_csv(orders)
    filename = report_csv_filename()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------------------- model
@router.get("/model")
def admin_model(
    request: Request,
    admin: User = Depends(require_admin),
) -> object:
    status = eta_service.status()
    metrics = eta_service.metrics()
    fallback_medians = eta_service.fallback_medians()
    importances: list[dict[str, object]] = []
    if metrics:
        raw_importances = list(metrics.get("feature_importances") or [])
        importances = sorted(raw_importances, key=lambda item: float(item.get("importance", 0)), reverse=True)
    max_importance = max((float(item["importance"]) for item in importances), default=1.0) or 1.0
    return render(
        request,
        "admin/model.html",
        {
            "page_title": "Evaluasi Model AI",
            "admin": admin,
            "status": status,
            "metrics": metrics,
            "fallback_medians": fallback_medians,
            "importances": importances,
            "max_importance": max_importance,
            "contoh_benar": list((metrics or {}).get("contoh_benar") or []),
            "contoh_salah": list((metrics or {}).get("contoh_salah") or []),
        },
    )


@router.post("/model/latih-ulang")
async def admin_model_retrain(
    request: Request,
    admin: User = Depends(require_admin),
) -> RedirectResponse:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    try:
        metrics = train_and_evaluate(model_dir=eta_service.model_dir)
        reloaded = eta_service.reload()
    except Exception:  # noqa: BLE001 — jangan bocorkan stack trace ke pengguna
        logger.exception("Latih ulang model ETA gagal")
        add_flash(
            request,
            "Pelatihan ulang model gagal. Artefak lama tetap dipakai bila masih dapat dimuat. "
            "Periksa log server untuk detailnya.",
            "error",
        )
        return RedirectResponse("/admin/model", status_code=303)

    if reloaded:
        add_flash(
            request,
            "Model berhasil dilatih ulang dengan data sintetis deterministik (seed 42). "
            f"MAE model {metrics['mae_model']:.3f} hari vs baseline {metrics['mae_baseline']:.3f} hari "
            f"(turun {metrics['mae_improvement_pct']:.2f}%).",
            "success",
        )
    else:
        add_flash(
            request,
            "Pelatihan selesai, tetapi artefak model gagal dimuat. Sistem memakai fallback median "
            "per sumber dengan label “bukan prediksi AI”.",
            "warning",
        )
    return RedirectResponse("/admin/model", status_code=303)
