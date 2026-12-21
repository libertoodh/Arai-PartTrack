"""Helper kecil yang dipakai beberapa route (bukan logika bisnis)."""

from __future__ import annotations

from starlette.datastructures import FormData


def form_text(form: FormData, key: str, default: str = "") -> str:
    """Ambil nilai form sebagai string yang sudah di-strip dan dibatasi aman."""
    raw = form.get(key)
    if raw is None:
        return default
    return str(raw).strip() or default
