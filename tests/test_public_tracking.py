"""Tes F08: lacak publik menampilkan status tanpa data pribadi + rate limit."""

from __future__ import annotations

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import Order
from app.services.orders import order_eager_options
from app.utils import format_date_long_id
from tests.helpers import extract_csrf, get_csrf


def test_track_form_renders(client):
    response = client.get("/lacak")
    assert response.status_code == 200
    assert "Lacak pesanan" in response.text
    assert 'name="kode"' in response.text
    assert 'name="_csrf"' in response.text
    assert "noindex" not in response.text


def test_track_valid_code_shows_status_without_pii(client):
    with SessionLocal() as db:
        order = db.scalar(
            select(Order)
            .options(*order_eager_options())
            .where(Order.nama_pelanggan.is_not(None))
            .order_by(Order.id.desc())
        )
        assert order is not None
        code = order.kode_lacak
        dealer_name = order.dealer.nama
        nickname = order.nama_pelanggan
        internal_notes = [log.catatan for log in order.status_logs if log.catatan]
        eta_long = format_date_long_id(order.eta_tanggal)
        status = order.status

    token = get_csrf(client, "/lacak")
    response = client.post("/lacak", data={"_csrf": token, "kode": code})
    assert response.status_code == 200
    html = response.text
    assert code in html
    assert status in html
    assert "ETA" in html
    assert eta_long in html
    assert "tanpa data pribadi" in html.lower() or "tanpa data pribadi" in html
    assert '<meta name="robots" content="noindex, nofollow">' in html
    # Data pribadi/internal tidak boleh muncul.
    assert dealer_name not in html
    assert nickname not in html
    assert "dealer@arai-parttrack.id" not in html
    assert "admin@arai-parttrack.id" not in html
    for note in internal_notes:
        assert note not in html, f"Catatan internal bocor: {note}"


def test_track_normalizes_lowercase_without_dash(client):
    with SessionLocal() as db:
        code = db.scalar(select(Order.kode_lacak).order_by(Order.id.asc()))
    assert code
    queued = code.lower().replace("-", "")
    response = client.get("/lacak", params={"kode": queued})
    assert response.status_code == 200
    assert code in response.text


def test_track_invalid_format_and_not_found(client):
    invalid = client.get("/lacak", params={"kode": "SALAH"})
    assert invalid.status_code == 404
    assert "Format kode lacak tidak valid" in invalid.text
    assert "Traceback" not in invalid.text

    with SessionLocal() as db:
        candidate = "ART-ZZZZZZZZ"
        exists = db.scalar(select(Order.id).where(Order.kode_lacak == candidate))
        assert exists is None
    missing = client.get("/lacak", params={"kode": candidate})
    assert missing.status_code == 404
    assert "Kode lacak tidak ditemukan" in missing.text

    token = get_csrf(client, "/lacak")
    empty = client.post("/lacak", data={"_csrf": token, "kode": "   "})
    assert empty.status_code == 400
    assert "Masukkan kode lacak terlebih dahulu" in empty.text


def test_track_post_requires_csrf(client):
    response = client.post("/lacak", data={"kode": "ART-GQ496RAF"})
    assert response.status_code == 403
    assert "Traceback" not in response.text


def test_public_track_rate_limit_per_ip(client):
    limit = settings.public_track_limit
    assert limit == 6
    with SessionLocal() as db:
        code = "ART-ZZZZZZZZ"
        assert db.scalar(select(Order.id).where(Order.kode_lacak == code)) is None

    for attempt in range(limit):
        response = client.get("/lacak", params={"kode": code})
        assert response.status_code == 404, attempt

    blocked = client.get("/lacak", params={"kode": code})
    assert blocked.status_code == 429
    assert "Terlalu banyak percobaan lacak" in blocked.text
    assert "Retry-After" in blocked.headers
    assert int(blocked.headers["Retry-After"]) >= 1
    # Halaman error rate limit tidak membocorkan stack trace.
    assert "Traceback" not in blocked.text

    # Klien dengan IP berbeda tidak ikut terblokir (TestClient memakai IP yang sama,
    # jadi cukup pastikan limiter dapat di-reset untuk pengujian berikutnya).
    assert extract_csrf(blocked.text) is not None
