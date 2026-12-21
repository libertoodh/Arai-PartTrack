"""Rute publik: beranda, lacak publik (tanpa data pribadi), login/logout, health."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import client_ip, current_user, validate_csrf
from app.models import Order, User
from app.routes.common import form_text
from app.security import (
    TRACKING_ALPHABET,
    SlidingWindowLimiter,
    normalize_tracking_code,
    verify_password,
)
from app.seeding import demo_accounts
from app.services.eta import eta_service
from app.services.orders import order_eager_options
from app.templating import render
from app.utils import add_flash, dashboard_for_role, safe_next_url, today_wib

router = APIRouter()

# Pembatas percobaan lacak publik per IP (F08) dan percobaan login per IP+email.
public_track_limiter = SlidingWindowLimiter(
    settings.public_track_limit, settings.public_track_window_seconds
)
login_limiter = SlidingWindowLimiter(10, 300)

_TRACKING_RE = re.compile(rf"^ART-[{TRACKING_ALPHABET}]{{8}}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DEALER_ONLY_PREFIXES = ("/dashboard", "/katalog", "/pesanan", "/notifikasi")


# --------------------------------------------------------------------- beranda
@router.get("/")
def home(request: Request) -> object:
    metrics = eta_service.metrics() or {}
    status = eta_service.status()
    return render(
        request,
        "public/home.html",
        {
            "page_title": f"{settings.app_name} — Pelacakan Pesanan & Estimasi ETA",
            "metrics": metrics,
            "model_available": status["model_available"],
            "model_label": status["label"],
            "sample_eta_tanggal": today_wib() + timedelta(days=14),
        },
    )


# ---------------------------------------------------------------- lacak publik
def _tracking_response(
    request: Request,
    db: Session,
    raw_code: str | None,
    *,
    submitted: bool,
    status_code: int | None = None,
):
    code_raw = (raw_code or "").strip()
    context: dict[str, object] = {
        "page_title": "Lacak Pesanan",
        "kode_input": code_raw,
        "order": None,
        "error_message": None,
        "not_found": False,
        "searched": submitted,
    }
    if not code_raw:
        if submitted:
            context["error_message"] = "Masukkan kode lacak terlebih dahulu."
            context["not_found"] = True
            return render(request, "public/track.html", context, status_code=400)
        return render(request, "public/track.html", context)

    ip = client_ip(request)
    if not public_track_limiter.allow(ip):
        retry_after = public_track_limiter.retry_after(ip)
        context["error_message"] = (
            "Terlalu banyak percobaan lacak dari jaringan ini. "
            f"Coba lagi dalam {retry_after} detik."
        )
        context["retry_after"] = retry_after
        return render(
            request,
            "public/track.html",
            context,
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    code = normalize_tracking_code(code_raw)
    if not _TRACKING_RE.fullmatch(code):
        context["error_message"] = (
            "Format kode lacak tidak valid. Gunakan format ART-XXXXXXXX "
            "(8 karakter huruf/angka setelah tanda hubung)."
        )
        context["not_found"] = True
        return render(request, "public/track.html", context, status_code=404)

    context["kode_input"] = code
    order = db.scalar(
        select(Order).options(*order_eager_options()).where(Order.kode_lacak == code)
    )
    if order is None:
        context["error_message"] = (
            "Kode lacak tidak ditemukan. Periksa kembali penulisan kode pada bukti pesanan Anda."
        )
        context["not_found"] = True
        return render(request, "public/track.html", context, status_code=404)

    # Hanya field non-pribadi yang dikirim ke template publik:
    # tanpa nama pelanggan, dealer, email, user, catatan internal, atau harga.
    logs = [
        {"status": log.status, "waktu": log.waktu}
        for log in (order.status_logs or [])
    ]
    context["order"] = order
    context["public_logs"] = logs
    return render(request, "public/track.html", context, status_code=status_code or 200)


@router.get("/lacak")
def track_form(
    request: Request,
    kode: str | None = Query(default=None, max_length=64),
    db: Session = Depends(get_db),
) -> object:
    submitted = "kode" in request.query_params
    return _tracking_response(request, db, kode, submitted=submitted)


@router.post("/lacak")
async def track_submit(request: Request, db: Session = Depends(get_db)) -> object:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    kode = form_text(form, "kode")[:64]
    return _tracking_response(request, db, kode, submitted=True)


# ------------------------------------------------------------------ login/out
def _login_context(next_url: str | None, *, email: str = "", errors: dict[str, str] | None = None):
    return {
        "page_title": "Masuk",
        "next_url": safe_next_url(next_url) or "",
        "email": email,
        "errors": errors or {},
        "error_message": None,
        "accounts": demo_accounts() if settings.demo_mode else [],
    }


@router.get("/masuk")
def login_page(
    request: Request,
    next: str | None = Query(default=None, max_length=300),
    user: User | None = Depends(current_user),
) -> object:
    if user is not None:
        return RedirectResponse(dashboard_for_role(user.role), status_code=303)
    return render(request, "public/login.html", _login_context(next))


@router.post("/masuk")
async def login_submit(request: Request, db: Session = Depends(get_db)) -> object:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    next_raw = form_text(form, "next")[:300]
    email = form_text(form, "email")[:160].lower()
    password = str(form.get("password") or "")

    errors: dict[str, str] = {}
    if not email:
        errors["email"] = "Email wajib diisi."
    elif not _EMAIL_RE.fullmatch(email):
        errors["email"] = "Format email tidak valid."
    if not password:
        errors["password"] = "Password wajib diisi."
    if errors:
        ctx = _login_context(next_raw, email=email, errors=errors)
        ctx["error_message"] = "Periksa kembali isian formulir."
        return render(request, "public/login.html", ctx, status_code=400)

    ip = client_ip(request)
    limiter_key = f"{ip}:{email}"
    if not login_limiter.allow(limiter_key):
        retry_after = login_limiter.retry_after(limiter_key)
        ctx = _login_context(next_raw, email=email)
        ctx["error_message"] = (
            "Terlalu banyak percobaan masuk. "
            f"Coba lagi dalam {retry_after} detik."
        )
        return render(
            request,
            "public/login.html",
            ctx,
            status_code=429,
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.email == email))
    # Selalu jalankan verifikasi (walau user tidak ada) agar waktu respons serupa.
    stored_hash = user.password_hash if user is not None else None
    password_ok = verify_password(password, stored_hash)
    if user is None or not password_ok or not user.aktif:
        ctx = _login_context(next_raw, email=email)
        ctx["error_message"] = "Email atau password salah. Periksa kembali lalu coba lagi."
        return render(request, "public/login.html", ctx, status_code=401)

    login_limiter.reset(limiter_key)
    destination = safe_next_url(next_raw) or ""
    if destination.startswith(("/masuk", "/keluar")):
        destination = ""
    if user.role == "dealer" and destination.startswith("/admin"):
        destination = ""
    if user.role == "admin" and destination.startswith(DEALER_ONLY_PREFIXES):
        destination = ""
    if not destination:
        destination = dashboard_for_role(user.role)

    request.session.clear()
    request.session["user_id"] = user.id
    add_flash(request, f"Selamat datang, {user.nama}. Anda masuk sebagai {user.role}.", "success")
    return RedirectResponse(destination, status_code=303)


@router.post("/keluar")
async def logout(request: Request) -> RedirectResponse:
    form = await request.form()
    validate_csrf(request, form_text(form, "_csrf"))
    request.session.clear()
    add_flash(request, "Anda telah keluar dari sistem.", "info")
    return RedirectResponse("/masuk", status_code=303)


@router.get("/healthz")
def healthz() -> JSONResponse:
    return JSONResponse({"status": "ok", "app": settings.app_name, "version": settings.app_version})
