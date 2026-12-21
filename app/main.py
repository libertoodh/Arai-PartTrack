"""Factory aplikasi FastAPI Arai PartTrack: middleware, handler error, rute."""

from __future__ import annotations

import html
import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app.dependencies import (
    CsrfError,
    ForbiddenError,
    LoginRequired,
    login_redirect_url,
)
from app.routes import admin, api, dealer, public
from app.seeding import ensure_ready_for_app
from app.templating import render

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"

# Pastikan MIME aset modern konsisten di runtime minimal (mis. serverless Vercel).
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("font/woff2", ".woff2")

CSP_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.using_default_secret:
        logger.warning("SECRET_KEY masih memakai nilai bawaan; atur di .env sebelum produksi.")
    ensure_ready_for_app()
    yield


def _is_api(request: Request) -> bool:
    return request.url.path.startswith("/api/")


def _safe_error_response(
    request: Request,
    *,
    template: str,
    status_code: int,
    title: str,
    message: str,
    code: str,
) -> Response:
    """Render halaman error ramah; jika template gagal, pakai HTML minimal tanpa stack trace."""
    try:
        return render(
            request,
            template,
            {
                "page_title": title,
                "error_title": title,
                "error_message": message,
                "error_code": code,
            },
            status_code=status_code,
        )
    except Exception:  # noqa: BLE001 — jangan pernah membocorkan stack trace
        logger.exception("Gagal merender halaman error")
        safe_title = html.escape(title)
        safe_message = html.escape(message)
        body = (
            "<!doctype html><html lang=\"id\"><head><meta charset=\"utf-8\">"
            f"<title>{safe_title} — {settings.app_name}</title></head>"
            "<body style=\"font-family:sans-serif;padding:2rem\">"
            f"<h1>{code} — {safe_title}</h1><p>{safe_message}</p>"
            "<p><a href=\"/\">Kembali ke beranda</a></p></body></html>"
        )
        return HTMLResponse(body, status_code=status_code)


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie=settings.session_cookie,
        max_age=settings.session_hours * 3600,
        same_site="lax",
        https_only=settings.cookie_secure,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("Content-Security-Policy", CSP_POLICY)
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("Referrer-Policy", "same-origin")
        headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
        )
        if settings.cookie_secure:
            headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if not request.url.path.startswith("/static/"):
            headers.setdefault("Cache-Control", "no-store")
        return response

    # ------------------------------------------------------------------ handlers
    @app.exception_handler(LoginRequired)
    async def handle_login_required(request: Request, exc: LoginRequired) -> Response:
        if _is_api(request):
            return JSONResponse(
                {"error": "Sesi Anda belum masuk. Silakan masuk terlebih dahulu."},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
        return RedirectResponse(login_redirect_url(exc.next_url), status_code=303)

    @app.exception_handler(ForbiddenError)
    async def handle_forbidden(request: Request, exc: ForbiddenError) -> Response:
        if _is_api(request):
            return JSONResponse(
                {"error": exc.message}, status_code=403, headers={"Cache-Control": "no-store"}
            )
        return _safe_error_response(
            request,
            template="errors/403.html",
            status_code=403,
            title="Akses ditolak",
            message=exc.message,
            code="403",
        )

    @app.exception_handler(CsrfError)
    async def handle_csrf(request: Request, exc: CsrfError) -> Response:
        if _is_api(request):
            return JSONResponse(
                {"error": exc.message}, status_code=403, headers={"Cache-Control": "no-store"}
            )
        return _safe_error_response(
            request,
            template="errors/403.html",
            status_code=403,
            title="Sesi formulir tidak valid",
            message=exc.message,
            code="403",
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> Response:
        status_code = exc.status_code
        detail = exc.detail if isinstance(exc.detail, str) else ""
        headers = dict(getattr(exc, "headers", None) or {})
        headers.setdefault("Cache-Control", "no-store")
        if _is_api(request):
            messages = {
                404: "Data tidak ditemukan.",
                405: "Metode tidak diizinkan.",
                429: "Terlalu banyak permintaan.",
            }
            return JSONResponse(
                {"error": messages.get(status_code, detail or "Permintaan tidak dapat diproses.")},
                status_code=status_code,
                headers=headers,
            )
        if status_code == 404:
            return _safe_error_response(
                request,
                template="errors/404.html",
                status_code=404,
                title="Halaman tidak ditemukan",
                message=detail or "Halaman atau data yang Anda cari tidak ditemukan.",
                code="404",
            )
        if status_code == 403:
            return _safe_error_response(
                request,
                template="errors/403.html",
                status_code=403,
                title="Akses ditolak",
                message=detail or "Anda tidak memiliki akses ke halaman ini.",
                code="403",
            )
        if status_code == 429:
            return _safe_error_response(
                request,
                template="errors/429.html",
                status_code=429,
                title="Terlalu banyak permintaan",
                message=detail or "Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.",
                code="429",
            )
        return _safe_error_response(
            request,
            template="errors/error.html",
            status_code=status_code,
            title="Permintaan tidak dapat diproses",
            message=detail or "Permintaan tidak dapat diproses. Silakan kembali dan coba lagi.",
            code=str(status_code),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
        if _is_api(request):
            return JSONResponse(
                {"error": "Format permintaan tidak valid."},
                status_code=422,
                headers={"Cache-Control": "no-store"},
            )
        return _safe_error_response(
            request,
            template="errors/error.html",
            status_code=400,
            title="Permintaan tidak valid",
            message="Alamat atau parameter yang diminta tidak valid. Periksa kembali tautannya.",
            code="400",
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> Response:
        logger.error(
            "Kesalahan server tak terduga pada %s %s",
            request.method,
            request.url.path,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
        if _is_api(request):
            return JSONResponse(
                {"error": "Terjadi kesalahan pada server. Silakan coba lagi."},
                status_code=500,
                headers={"Cache-Control": "no-store"},
            )
        return _safe_error_response(
            request,
            template="errors/500.html",
            status_code=500,
            title="Terjadi kesalahan pada server",
            message=(
                "Maaf, sistem mengalami kendala saat memproses permintaan Anda. "
                "Tidak ada data yang ditampilkan karena kesalahan. Silakan coba lagi beberapa saat lagi."
            ),
            code="500",
        )

    # -------------------------------------------------------------------- routes
    app.include_router(public.router)
    app.include_router(dealer.router)
    app.include_router(admin.router)
    app.include_router(api.router)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app


app = create_app()

# Pastikan database & model siap juga saat runtime serverless (mis. Vercel) yang
# mungkin tidak menjalankan event lifespan ASGI. Idempoten dan aman dipanggil ulang.
ensure_ready_for_app()
