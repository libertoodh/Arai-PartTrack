"""API JSON estimasi ETA (F04): POST /api/estimasi dengan sesi dealer + CSRF."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import current_user
from app.models import Part, User
from app.security import csrf_matches
from app.services.orders import OrderRuleError, estimate_for_part
from app.utils import format_date_id, format_date_long_id

router = APIRouter(prefix="/api")

NO_STORE = {"Cache-Control": "no-store"}


def _json_error(message: str, status_code: int, **extra: object) -> JSONResponse:
    payload: dict[str, object] = {"error": message}
    payload.update(extra)
    return JSONResponse(payload, status_code=status_code, headers=NO_STORE)


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text and (text.isdigit() or (text.startswith("-") and text[1:].isdigit())):
            return int(text)
    return None


@router.post("/estimasi")
async def estimasi(
    request: Request,
    user: User | None = Depends(current_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    if user is None:
        return _json_error("Sesi Anda belum masuk. Silakan masuk terlebih dahulu.", 401)
    if user.role != "dealer" or user.dealer_id is None:
        return _json_error("Estimasi hanya dapat diakses oleh akun dealer.", 403)

    token = request.headers.get("X-CSRF-Token")
    if not csrf_matches(request.session.get("csrf"), token):
        return _json_error(
            "Token CSRF tidak valid. Muat ulang halaman lalu coba lagi.", 403
        )

    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — body bukan JSON yang valid
        return _json_error("Format permintaan tidak valid. Kirim JSON {part_id, qty}.", 400)
    if not isinstance(payload, dict):
        return _json_error("Format permintaan tidak valid. Kirim JSON {part_id, qty}.", 400)

    part_id = _as_int(payload.get("part_id"))
    qty = _as_int(payload.get("qty"))
    field_errors: dict[str, str] = {}
    if part_id is None or part_id < 1:
        field_errors["part_id"] = "Part tidak valid."
    if qty is None or not 1 <= qty <= 10:
        field_errors["qty"] = "Jumlah pesanan harus bilangan bulat antara 1 dan 10."
    if field_errors:
        return JSONResponse(
            {
                "error": "Periksa kembali pilihan part dan jumlah pesanan.",
                "field_errors": field_errors,
            },
            status_code=422,
            headers=NO_STORE,
        )

    assert part_id is not None and qty is not None
    part = db.get(Part, part_id)
    if part is None:
        return _json_error("Part tidak ditemukan.", 404)

    started = time.perf_counter()
    try:
        prediction, antrean = estimate_for_part(db, part, qty)
    except OrderRuleError as exc:
        return _json_error(str(exc), 422)
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)

    body = prediction.as_dict()
    body.update(
        {
            "part_id": part.id,
            "part_nama": part.nama,
            "kategori": part.kategori,
            "model_helm": part.model_helm,
            "qty": qty,
            "stok": max(0, int(part.stok_distributor)),
            "antrean": antrean,
            "sumber_pasokan": prediction.sumber_pasokan,
            "eta_tanggal_label": format_date_id(prediction.eta_tanggal),
            "eta_tanggal_panjang": format_date_long_id(prediction.eta_tanggal),
            "elapsed_ms": elapsed_ms,
        }
    )
    return JSONResponse(body, status_code=200, headers=NO_STORE)
