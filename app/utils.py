"""Utilitas waktu (UTC di database, WIB di tampilan) dan format Indonesia."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

WIB = timezone(timedelta(hours=7), name="WIB")

BULAN_ID = {
    1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "Mei", 6: "Jun",
    7: "Jul", 8: "Agu", 9: "Sep", 10: "Okt", 11: "Nov", 12: "Des",
}
BULAN_PANJANG_ID = {
    1: "Januari", 2: "Februari", 3: "Maret", 4: "April", 5: "Mei", 6: "Juni",
    7: "Juli", 8: "Agustus", 9: "September", 10: "Oktober", 11: "November", 12: "Desember",
}
HARI_ID = {0: "Senin", 1: "Selasa", 2: "Rabu", 3: "Kamis", 4: "Jumat", 5: "Sabtu", 6: "Minggu"}


def utcnow() -> datetime:
    """Waktu UTC tanpa tzinfo—format yang disimpan SQLite."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_wib(value: datetime) -> datetime:
    """Konversi datetime UTC naive/aware menjadi datetime WIB naive."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(WIB).replace(tzinfo=None)


def today_wib(now: datetime | None = None) -> date:
    return to_wib(now or utcnow()).date()


def now_wib_naive(now: datetime | None = None) -> datetime:
    return to_wib(now or utcnow())


def format_date_id(value: date | datetime | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = to_wib(value).date() if value.tzinfo is not None else value.date()
    return f"{value.day} {BULAN_ID[value.month]} {value.year}"


def format_date_long_id(value: date | datetime | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, datetime):
        value = to_wib(value).date() if value.tzinfo is not None else value.date()
    return f"{HARI_ID[value.weekday()]}, {value.day} {BULAN_PANJANG_ID[value.month]} {value.year}"


def format_datetime_id(value: datetime | None, with_time: bool = True) -> str:
    if value is None:
        return "—"
    local = to_wib(value)
    base = f"{local.day} {BULAN_ID[local.month]} {local.year}"
    if not with_time:
        return base
    return f"{base}, {local:%H.%M} WIB"


def format_time_id(value: datetime | None) -> str:
    if value is None:
        return "—"
    return f"{to_wib(value):%H.%M} WIB"


def format_iso_id(value: str | datetime | None) -> str:
    return format_iso_date_id(value if isinstance(value, str) or value is None else value.isoformat())


def format_iso_date_id(value: str | None) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return format_datetime_id(parsed, with_time=True)


def add_flash(request, message: str, category: str = "success") -> None:
    """Tambahkan pesan flash ke sesi (ditampilkan sekali pada request berikutnya)."""
    flashes = list(request.session.get("_flashes", []))
    flashes.append({"message": message, "category": category})
    request.session["_flashes"] = flashes


def pop_flashes(request) -> list[dict[str, str]]:
    return list(request.session.pop("_flashes", []))


def safe_next_url(value: str | None) -> str | None:
    """Hanya izinkan path lokal (cegah open redirect)."""
    if not value:
        return None
    candidate = value.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return None
    if "\r" in candidate or "\n" in candidate:
        return None
    return candidate


def dashboard_for_role(role: str | None) -> str:
    return "/admin" if role == "admin" else "/dashboard"


def time_ago(value: datetime | None, now: datetime | None = None) -> str:
    if value is None:
        return "—"
    now = now or utcnow()
    seconds = max(0, int((now - value).total_seconds()))
    if seconds < 60:
        return "baru saja"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} mnt lalu"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} jam lalu"
    days = hours // 24
    if days == 1:
        return "kemarin"
    if days < 7:
        return f"{days} hari lalu"
    return format_date_id(value)


def week_bounds_wib(now: datetime | None = None) -> tuple[date, date]:
    """Senin–Minggu pada minggu berjalan menurut WIB."""
    local_date = today_wib(now)
    monday = local_date - timedelta(days=local_date.weekday())
    return monday, monday + timedelta(days=6)


def format_number_id(value: float | int | None, decimals: int = 0) -> str:
    if value is None:
        return "—"
    if decimals <= 0:
        number = f"{int(round(value)):,}".replace(",", ".")
    else:
        number = f"{float(value):,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return number


def format_angka(value: float | int | None, decimals: int = 1) -> str:
    return format_number_id(value, decimals=decimals)


def page_window(total: int, page: int, per_page: int = 10) -> dict:
    pages = max(1, math.ceil(total / per_page)) if total else 1
    page = min(max(page, 1), pages)
    start = (page - 1) * per_page
    end = min(start + per_page, total)
    return {
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "total": total,
        "start": start,
        "end": end,
        "has_prev": page > 1,
        "has_next": page < pages,
        "prev_page": page - 1,
        "next_page": page + 1,
    }
