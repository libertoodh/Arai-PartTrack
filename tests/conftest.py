"""Konfigurasi pytest: database & model terisolasi di tests/_tmp.

Environment harus diatur SEBELUM modul ``app`` diimpor karena engine,
settings, dan service model dibuat saat import.
"""

from __future__ import annotations

import os
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
TMP_DIR = TESTS_DIR / "_tmp"
TMP_DIR.mkdir(parents=True, exist_ok=True)

os.environ["SECRET_KEY"] = "pytest-secret-key-hanya-untuk-pengujian-1234567890"
os.environ["DATABASE_URL"] = "sqlite:///./tests/_tmp/test_parttrack.db"
os.environ["MODEL_DIR"] = "tests/_tmp/model"
os.environ["AUTO_SEED"] = "false"
os.environ["DEMO_MODE"] = "true"
os.environ["COOKIE_SECURE"] = "false"
os.environ["PUBLIC_TRACK_LIMIT"] = "6"
os.environ["PUBLIC_TRACK_WINDOW_SECONDS"] = "60"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.routes.public import login_limiter, public_track_limiter  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.seeding import DEMO_PASSWORD_ADMIN, DEMO_PASSWORD_DEALER, seed_database  # noqa: E402
from app.services.eta import eta_service  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def prepared_env():
    """Siapkan model (latih bila belum ada) dan seed database uji sekali per sesi."""
    eta_service.ensure_ready()
    with SessionLocal() as db:
        password_cache = {
            DEMO_PASSWORD_ADMIN: hash_password(DEMO_PASSWORD_ADMIN),
            DEMO_PASSWORD_DEALER: hash_password(DEMO_PASSWORD_DEALER),
        }
        seed_database(db, reset=True, password_cache=password_cache)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    for path in (TMP_DIR / "test_parttrack.db", TMP_DIR / "test_parttrack.db-journal"):
        if path.exists():
            try:
                path.unlink()
            except OSError:
                pass


@pytest.fixture(autouse=True)
def reset_limiters():
    """Setiap tes mulai dengan jendela rate-limit yang bersih."""
    public_track_limiter.reset()
    login_limiter.reset()
    yield
    public_track_limiter.reset()
    login_limiter.reset()


@pytest.fixture()
def client_factory(prepared_env):
    """Buat TestClient baru (cookie/sesi terpisah) tanpa menjalankan lifespan ulang."""
    created: list[TestClient] = []

    def _make() -> TestClient:
        test_client = TestClient(app, follow_redirects=False)
        created.append(test_client)
        return test_client

    yield _make
    for test_client in created:
        test_client.close()


@pytest.fixture()
def client(client_factory):
    return client_factory()
