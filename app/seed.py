"""Entrypoint seed: ``python -m app.seed``.

Mereset database, melatih model (bila perlu), lalu mengisi data dummy.
PERINGATAN: perintah ini menghapus seluruh data di database lokal.
"""

from __future__ import annotations

import logging

from app.seeding import reset_and_seed

if __name__ == "__main__":  # pragma: no cover - CLI
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    summary = reset_and_seed()
    print("Seed selesai:")
    for key, value in summary.items():
        print(f"  {key}: {value}")
    print("Akun demo:")
    print("  admin@arai-parttrack.id / Admin#2026")
    print("  dealer@arai-parttrack.id / Dealer#2026")
    print("  dealer2@arai-parttrack.id / Dealer#2026")
    print("  dealer3@arai-parttrack.id / Dealer#2026")
