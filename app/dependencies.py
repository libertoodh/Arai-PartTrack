"""Dependency FastAPI: autentikasi sesi, otorisasi role, CSRF, helper form."""

from __future__ import annotations

from urllib.parse import quote, urlencode

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import csrf_matches, get_or_create_csrf_token


class LoginRequired(Exception):
    """Belum login—dialihkan ke /masuk dengan parameter next."""

    def __init__(self, next_url: str = "/") -> None:
        self.next_url = next_url or "/"
        super().__init__("Login diperlukan")


class ForbiddenError(Exception):
    """Sudah login tetapi role tidak berhak."""

    def __init__(self, message: str = "Anda tidak memiliki akses ke halaman ini.") -> None:
        self.message = message
        super().__init__(message)


class CsrfError(Exception):
    """Token CSRF tidak cocok/kedaluwarsa."""

    def __init__(self, message: str = "Sesi formulir tidak valid. Muat ulang halaman lalu coba lagi.") -> None:
        self.message = message
        super().__init__(message)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _current_url(request: Request) -> str:
    query = request.url.query
    return f"{request.url.path}?{query}" if query else request.url.path


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    user = db.get(User, int(user_id))
    if user is None or not user.aktif:
        return None
    return user


def require_user(request: Request, user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired(_current_url(request))
    return user


def require_dealer(request: Request, user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired(_current_url(request))
    if user.role != "dealer" or user.dealer_id is None:
        raise ForbiddenError("Halaman ini hanya untuk akun dealer. Anda masuk sebagai admin distributor.")
    return user


def require_admin(request: Request, user: User | None = Depends(current_user)) -> User:
    if user is None:
        raise LoginRequired(_current_url(request))
    if user.role != "admin":
        raise ForbiddenError("Halaman ini hanya untuk admin distributor. Akun dealer tidak memiliki akses.")
    return user


def csrf_token(request: Request) -> str:
    return get_or_create_csrf_token(request.session)


def validate_csrf(request: Request, provided: str | None) -> None:
    if not csrf_matches(request.session.get("csrf"), provided):
        raise CsrfError()


def login_redirect_url(next_url: str | None) -> str:
    return f"/masuk?next={quote(next_url, safe='/')}" if next_url else "/masuk"


def query_string(**params: object) -> str:
    clean = {key: value for key, value in params.items() if value not in (None, "")}
    return urlencode(clean)


def parse_positive_int(raw: str | None, default: int = 1, minimum: int = 1, maximum: int = 10**9) -> int | None:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    if value < minimum or value > maximum:
        return None
    return value
