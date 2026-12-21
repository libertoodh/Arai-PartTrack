"""Helper pengujian: login via CSRF, ambil token, dan konstanta akun demo."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.config import settings
from app.security import TRACKING_ALPHABET

ADMIN_EMAIL = "admin@arai-parttrack.id"
ADMIN_PASSWORD = "Admin#2026"
DEALER_EMAIL = "dealer@arai-parttrack.id"
DEALER2_EMAIL = "dealer2@arai-parttrack.id"
DEALER_PASSWORD = "Dealer#2026"

CSRF_PATTERN = re.compile(r'name="_csrf"\s+value="([^"]+)"')
TRACKING_CODE_PATTERN = re.compile(
    rf"^ART-[{TRACKING_ALPHABET}]{{8}}$"
)
TRACKING_CODE_IN_TEXT = re.compile(rf"ART-[{TRACKING_ALPHABET}]{{8}}")


def extract_csrf(html: str) -> str | None:
    match = CSRF_PATTERN.search(html)
    return match.group(1) if match else None


def get_csrf(client: TestClient, path: str) -> str:
    response = client.get(path)
    assert response.status_code == 200, f"GET {path} -> {response.status_code}"
    token = extract_csrf(response.text)
    assert token, f"Token CSRF tidak ditemukan pada {path}"
    return token


def login(client: TestClient, email: str, password: str):
    token = get_csrf(client, "/masuk")
    return client.post(
        "/masuk",
        data={"_csrf": token, "email": email, "password": password, "next": ""},
    )


def login_dealer(client: TestClient, *, email: str = DEALER_EMAIL):
    response = login(client, email, DEALER_PASSWORD)
    assert response.status_code == 303, response.text[:300]
    assert response.headers["location"] == "/dashboard"
    return client


def login_admin(client: TestClient):
    response = login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert response.status_code == 303, response.text[:300]
    assert response.headers["location"] == "/admin"
    return client


def flash_text(html: str) -> str:
    """Gabungkan teks flash untuk pencarian pesan sederhana."""
    return re.sub(r"\s+", " ", html)
