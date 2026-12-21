"""Konfigurasi Jinja2: template response, filter format Indonesia, context global."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload
from starlette.templating import Jinja2Templates

from app.config import settings
from app.database import SessionLocal
from app.helmets import HELMET_MODELS, helmet_for, helmet_image
from app.models import Notification, User
from app.security import get_or_create_csrf_token
from app.utils import (
    dashboard_for_role,
    format_angka,
    format_date_id,
    format_date_long_id,
    format_datetime_id,
    format_iso_date_id,
    format_iso_id,
    format_number_id,
    pop_flashes,
    safe_next_url,
    time_ago,
    to_wib,
)

APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


def _fmt_persen(value: float | int | None) -> str:
    if value is None:
        return "—"
    return f"{format_angka(value, 1)}%"


def _fmt_tanggal_wib(value: object) -> str:
    """Tanggal menurut WIB; untuk datetime naive dianggap UTC."""
    if value is None:
        return "—"
    if hasattr(value, "tzinfo") and hasattr(value, "hour"):
        return format_date_id(to_wib(value))  # type: ignore[arg-type]
    return format_date_id(value)  # type: ignore[arg-type]


def _fmt_tanggal_iso_wib(value: object) -> str:
    if value is None:
        return ""
    if hasattr(value, "tzinfo") and hasattr(value, "hour"):
        return to_wib(value).date().isoformat()  # type: ignore[arg-type]
    return str(value)


templates.env.filters["tanggal"] = format_date_id
templates.env.filters["tanggal_wib"] = _fmt_tanggal_wib
templates.env.filters["tanggal_iso_wib"] = _fmt_tanggal_iso_wib
templates.env.filters["tanggal_panjang"] = format_date_long_id
templates.env.filters["waktu"] = format_datetime_id
templates.env.filters["waktu_relatif"] = time_ago
templates.env.filters["iso_waktu"] = format_iso_id
templates.env.filters["iso_tanggal"] = format_iso_date_id
templates.env.filters["angka"] = format_number_id
templates.env.filters["desimal"] = format_angka
templates.env.filters["persen"] = _fmt_persen
templates.env.filters["safe_next"] = safe_next_url

templates.env.globals.update(
    app_name=settings.app_name,
    app_version=settings.app_version,
    current_year=2026,
    demo_mode=settings.demo_mode,
    helmet_models=HELMET_MODELS,
    helmet_image=helmet_image,
    helmet_for=helmet_for,
)


def _load_current_user(request: Request) -> tuple[User | None, int]:
    """Muat user dari sesi untuk kebutuhan render (di luar dependency route)."""
    user_id = request.session.get("user_id")
    if not user_id:
        return None, 0
    with SessionLocal() as db:
        user = db.scalar(
            select(User).options(joinedload(User.dealer)).where(User.id == int(user_id))
        )
        if user is None or not user.aktif:
            return None, 0
        unread = 0
        if user.role == "dealer":
            unread = int(
                db.scalar(
                    select(func.count(Notification.id)).where(
                        Notification.user_id == user.id, Notification.dibaca.is_(False)
                    )
                )
                or 0
            )
        db.expunge(user)
        return user, unread


def render(
    request: Request,
    template_name: str,
    context: dict[str, Any] | None = None,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    ctx: dict[str, Any] = dict(context or {})
    user, unread = _load_current_user(request)
    if "current_user" in ctx and ctx["current_user"] is not None:
        user = ctx["current_user"]
    if "unread_count" not in ctx:
        ctx["unread_count"] = unread if user is not None else 0
    ctx.setdefault("current_user", user)
    ctx.setdefault("csrf_token", get_or_create_csrf_token(request.session))
    ctx.setdefault("flashes", pop_flashes(request))
    ctx.setdefault("current_path", request.url.path)
    ctx.setdefault("dashboard_url", dashboard_for_role(user.role if user else None))
    ctx.setdefault("page_title", settings.app_name)
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context=ctx,
        status_code=status_code,
        headers=headers,
    )
