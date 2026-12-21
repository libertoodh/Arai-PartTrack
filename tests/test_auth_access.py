"""Tes F01: login, role, CSRF, sesi, header keamanan, dan hash password."""

from __future__ import annotations

from sqlalchemy import select

from app.database import SessionLocal
from app.models import User
from tests.helpers import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    DEALER_EMAIL,
    DEALER_PASSWORD,
    extract_csrf,
    get_csrf,
    login,
    login_admin,
    login_dealer,
)


def test_healthz_and_security_headers(client):
    health = client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    home = client.get("/")
    assert home.status_code == 200
    headers = home.headers
    csp = headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "unsafe-eval" not in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "same-origin"
    assert "camera=()" in headers["permissions-policy"]
    assert headers["cache-control"] == "no-store"


def test_session_cookie_flags_and_csrf_hidden_input(client):
    response = client.get("/masuk")
    assert response.status_code == 200
    cookies = " ".join(response.headers.get_list("set-cookie")).lower()
    assert "parttrack_session=" in cookies
    assert "httponly" in cookies
    assert "samesite=lax" in cookies
    assert "secure" not in cookies  # COOKIE_SECURE=false pada konfigurasi uji
    assert extract_csrf(response.text)


def test_protected_pages_redirect_to_login(client):
    protected = [
        "/dashboard",
        "/katalog",
        "/pesanan",
        "/pesanan/baru",
        "/notifikasi",
        "/admin",
        "/admin/part",
        "/admin/pesanan",
        "/admin/laporan",
        "/admin/model",
    ]
    for path in protected:
        response = client.get(path)
        assert response.status_code == 303, path
        assert response.headers["location"].startswith("/masuk?next="), path
        assert response.headers.get("cache-control") == "no-store"


def test_login_rejects_bad_credentials_with_safe_message(client):
    bad = login(client, DEALER_EMAIL, "PasswordSalah#1")
    assert bad.status_code == 401
    assert "Email atau password salah" in bad.text
    assert "Traceback" not in bad.text

    unknown = login(client, "tidak-ada@arai-parttrack.id", "ApaSaja#1")
    assert unknown.status_code == 401
    assert "Email atau password salah" in unknown.text


def test_login_validation_and_csrf(client):
    # POST tanpa token CSRF ditolak.
    direct = client.post(
        "/masuk", data={"email": DEALER_EMAIL, "password": DEALER_PASSWORD}
    )
    assert direct.status_code == 403
    assert "Traceback" not in direct.text

    token = get_csrf(client, "/masuk")
    missing = client.post("/masuk", data={"_csrf": token, "email": "", "password": ""})
    assert missing.status_code == 400
    assert "Email wajib diisi" in missing.text
    assert "Password wajib diisi" in missing.text

    invalid_email = client.post(
        "/masuk", data={"_csrf": token, "email": "bukan-email", "password": "x"}
    )
    assert invalid_email.status_code == 400
    assert "Format email tidak valid" in invalid_email.text


def test_dealer_and_admin_login_redirects_by_role(client_factory):
    dealer_client = login_dealer(client_factory())
    page = dealer_client.get("/dashboard")
    assert page.status_code == 200
    assert "Dashboard Dealer" in page.text

    admin_client = login_admin(client_factory())
    page = admin_client.get("/admin")
    assert page.status_code == 200
    assert "Dashboard Admin" in page.text


def test_role_isolation_between_dealer_and_admin(client_factory):
    dealer_client = login_dealer(client_factory())
    for path in [
        "/admin",
        "/admin/part",
        "/admin/part/baru",
        "/admin/pesanan",
        "/admin/laporan",
        "/admin/laporan.csv",
        "/admin/model",
    ]:
        response = dealer_client.get(path)
        assert response.status_code == 403, path
        assert "Akses ditolak" in response.text
        assert "Traceback" not in response.text

    dealer_csrf = get_csrf(dealer_client, "/dashboard")
    blocked = dealer_client.post(
        "/admin/part/baru",
        data={
            "_csrf": dealer_csrf,
            "nama": "Part Tidak Boleh",
            "kategori": "Visor",
            "model_helm": "RX-7V EVO",
            "stok_distributor": "1",
            "sumber_pasokan": "Gudang Distributor",
            "deskripsi": "",
        },
    )
    assert blocked.status_code == 403

    admin_client = login_admin(client_factory())
    for path in ["/dashboard", "/katalog", "/pesanan", "/pesanan/baru", "/notifikasi"]:
        response = admin_client.get(path)
        assert response.status_code == 403, path
        assert "Akses ditolak" in response.text

    admin_csrf = get_csrf(admin_client, "/admin")
    before = _count_orders()
    forbidden_order = admin_client.post(
        "/pesanan/baru",
        data={"_csrf": admin_csrf, "part_id": "1", "qty": "1"},
    )
    assert forbidden_order.status_code == 403
    assert _count_orders() == before


def test_csrf_required_for_state_changing_post(client):
    login_dealer(client)
    # Sesi baru setelah login belum punya token CSRF; POST tanpa token harus 403.
    response = client.post("/pesanan/baru", data={"part_id": "1", "qty": "1"})
    assert response.status_code == 403
    assert "Traceback" not in response.text


def test_logout_clears_session(client):
    login_dealer(client)
    csrf = get_csrf(client, "/dashboard")
    logout = client.post("/keluar", data={"_csrf": csrf})
    assert logout.status_code == 303
    assert logout.headers["location"] == "/masuk"

    after = client.get("/dashboard")
    assert after.status_code == 303
    assert after.headers["location"].startswith("/masuk")

    login_page = client.get("/masuk", follow_redirects=False)
    assert login_page.status_code == 200
    assert "Anda telah keluar" in login_page.text


def test_logout_requires_csrf(client):
    login_dealer(client)
    response = client.post("/keluar", data={"_csrf": "salah"})
    assert response.status_code == 403
    # Sesi tetap aktif.
    assert client.get("/dashboard").status_code == 200


def test_password_hashes_in_database_are_pbkdf2_not_plaintext(prepared_env):
    with SessionLocal() as db:
        users = list(db.scalars(select(User)).all())
    assert len(users) == 4
    for user in users:
        assert user.password_hash.startswith("pbkdf2_sha256$600000$")
        assert user.password_hash not in {"Admin#2026", "Dealer#2026"}
        assert user.email != user.password_hash


def _count_orders() -> int:
    from sqlalchemy import func

    from app.models import Order

    with SessionLocal() as db:
        return int(db.scalar(select(func.count(Order.id))) or 0)
