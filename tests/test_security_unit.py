"""Tes unit keamanan & utilitas domain (tanpa HTTP)."""

from __future__ import annotations

from datetime import datetime

import pytest

from app.security import (
    PBKDF2_ALGORITHM,
    PBKDF2_ITERATIONS,
    TRACKING_ALPHABET,
    SlidingWindowLimiter,
    csrf_matches,
    generate_tracking_code,
    hash_password,
    normalize_tracking_code,
    verify_password,
)
from app.services.eta import effective_source
from app.utils import safe_next_url, to_wib


def test_password_hash_uses_pbkdf2_and_unique_salt():
    first = hash_password("Rahasia#123")
    second = hash_password("Rahasia#123")

    assert first.startswith(f"{PBKDF2_ALGORITHM}${PBKDF2_ITERATIONS}$")
    assert PBKDF2_ALGORITHM == "pbkdf2_sha256"
    assert PBKDF2_ITERATIONS >= 600_000
    assert first != second  # salt acak berbeda
    assert "Rahasia#123" not in first
    assert verify_password("Rahasia#123", first) is True
    assert verify_password("Rahasia#123", second) is True
    assert verify_password("salah", first) is False
    assert len(first.split("$")[2]) >= 20  # salt base64 16 byte


def test_verify_password_rejects_missing_or_malformed_hash():
    assert verify_password("apa saja", None) is False
    assert verify_password("", hash_password("x")) is False
    assert verify_password("x", "plaintext") is False
    assert verify_password("x", "pbkdf2_sha256$abc$def$ghi") is False
    assert verify_password("x", "md5$1$salt$hash") is False


def test_csrf_matches_requires_exact_token():
    token = "abc123"
    assert csrf_matches(token, token) is True
    assert csrf_matches(token, "abc124") is False
    assert csrf_matches(None, token) is False
    assert csrf_matches(token, None) is False
    assert csrf_matches("", "") is False


def test_tracking_code_format_uses_secrets_alphabet_and_is_unique():
    codes = [generate_tracking_code() for _ in range(250)]
    for code in codes:
        assert code.startswith("ART-")
        assert len(code) == 12
        assert set(code[4:]) <= set(TRACKING_ALPHABET)
        assert not set(code[4:]) & set("IO01")
    assert len(set(codes)) > 240


def test_normalize_tracking_code():
    assert normalize_tracking_code("art-gq496raf") == "ART-GQ496RAF"
    assert normalize_tracking_code("  artgq496raf ") == "ART-GQ496RAF"
    assert normalize_tracking_code("ART GQ49 6RAF") == "ART-GQ496RAF"
    assert normalize_tracking_code("") == ""
    assert normalize_tracking_code(None) == ""


def test_sliding_window_limiter_limits_and_recovers():
    limiter = SlidingWindowLimiter(limit=3, window_seconds=60)
    assert limiter.allow("ip-1", now=1000.0) is True
    assert limiter.allow("ip-1", now=1001.0) is True
    assert limiter.allow("ip-1", now=1002.0) is True
    assert limiter.allow("ip-1", now=1003.0) is False
    assert limiter.allow("ip-2", now=1003.0) is True  # kunci lain independen
    assert 1 <= limiter.retry_after("ip-1", now=1003.0) <= 59
    # Setelah jendela bergeser, permintaan diterima lagi.
    assert limiter.allow("ip-1", now=1061.0) is True
    limiter.reset("ip-1")
    assert limiter.retry_after("ip-1", now=1061.0) == 0


def test_effective_source_switches_based_on_stock():
    assert effective_source(10, 2, "Pabrik Jepang") == ("Gudang Distributor", False)
    assert effective_source(0, 2, "Pabrik Jepang") == ("Pabrik Jepang", True)
    assert effective_source(2, 3, "Gudang Distributor") == ("Gudang Distributor", True)
    assert effective_source(0, 1, "Sumber Aneh") == ("Gudang Distributor", True)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("/dashboard", "/dashboard"),
        ("/admin/pesanan?status=Diterima", "/admin/pesanan?status=Diterima"),
        ("https://evil.example/", None),
        ("//evil.example/", None),
        ("/\\evil", None),
        ("/ok\nSet-Cookie: x=1", None),
        ("", None),
        (None, None),
    ],
)
def test_safe_next_url_only_allows_local_paths(raw, expected):
    assert safe_next_url(raw) == expected


def test_utc_to_wib_conversion():
    utc_naive = datetime(2026, 12, 21, 18, 30)
    assert to_wib(utc_naive) == datetime(2026, 12, 22, 1, 30)
