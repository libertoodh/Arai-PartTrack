"""Konfigurasi aplikasi dari environment / .env (tanpa rahasia hard-coded)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=False)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _sqlite_url_from_path(path: Path) -> str:
    return "sqlite:///" + path.as_posix()


def _resolve_database_url() -> str:
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        return _sqlite_url_from_path(BASE_DIR / "data" / "arai_parttrack.db")
    # Path relatif dari .env (mis. sqlite:///./data/...) diikat ke root proyek,
    # bukan ke working directory proses, agar konsisten saat dijalankan dari mana pun.
    prefix = "sqlite:///./"
    if raw.startswith(prefix):
        return _sqlite_url_from_path(BASE_DIR / raw[len(prefix):])
    return raw


def _model_dir() -> Path:
    raw = os.getenv("MODEL_DIR", "").strip()
    if raw:
        path = Path(raw)
        return path if path.is_absolute() else BASE_DIR / path
    return BASE_DIR / "app" / "ml" / "artifacts"


@dataclass(frozen=True)
class Settings:
    app_name: str = "Arai PartTrack"
    app_version: str = "1.0.0"
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY") or "dev-only-secret-ganti-di-env")
    database_url: str = field(default_factory=_resolve_database_url)
    model_dir: Path = field(default_factory=_model_dir)
    cookie_secure: bool = field(default_factory=lambda: _as_bool(os.getenv("COOKIE_SECURE"), False))
    session_hours: int = field(default_factory=lambda: int(os.getenv("SESSION_HOURS", "8")))
    public_track_limit: int = field(default_factory=lambda: int(os.getenv("PUBLIC_TRACK_LIMIT", "20")))
    public_track_window_seconds: int = field(
        default_factory=lambda: int(os.getenv("PUBLIC_TRACK_WINDOW_SECONDS", "300"))
    )
    auto_seed: bool = field(default_factory=lambda: _as_bool(os.getenv("AUTO_SEED"), True))
    demo_mode: bool = field(default_factory=lambda: _as_bool(os.getenv("DEMO_MODE"), True))
    stale_after_days: int = 7

    @property
    def using_default_secret(self) -> bool:
        return self.secret_key == "dev-only-secret-ganti-di-env"

    @property
    def model_path(self) -> Path:
        return self.model_dir / "eta_model.joblib"

    @property
    def metrics_path(self) -> Path:
        return self.model_dir / "metrics.json"

    @property
    def dataset_path(self) -> Path:
        return self.model_dir / "synthetic_orders.csv"

    @property
    def session_cookie(self) -> str:
        return "parttrack_session"


settings = Settings()
