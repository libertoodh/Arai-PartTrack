"""Generator 2.000 baris data sintetis pesanan suku cadang helm Arai.

Data ini adalah SIMULASI untuk membuktikan pipeline AI berjalan dan menangkap
pola buatan—bukan data internal Arai. Pola mengacu pada PRD:
- stok tersedia: 2–7 hari
- back-order distributor: berpusat 14–21 hari
- pabrik Jepang: 60–90 hari (dengan ekor lebih panjang karena musim/antrean)
ditambah efek musim, panjang antrean, kategori, jumlah, dan noise acak.
"""

from __future__ import annotations

import csv
from pathlib import Path
import random
from typing import Any

from app.helmets import MODEL_NAMES
from app.models import CATEGORIES, SOURCES

FEATURE_COLUMNS: tuple[str, ...] = (
    "kategori",
    "model_helm",
    "sumber_pasokan",
    "qty",
    "stok",
    "antrean",
    "bulan",
)
TARGET_COLUMN = "hari"
N_ROWS = 2000
RANDOM_STATE = 42

_SEASON_EFFECT = {
    1: 2.2, 2: 0.8, 3: 0.0, 4: 0.4, 5: 0.6, 6: 0.9,
    7: 1.4, 8: 1.6, 9: 0.5, 10: 0.6, 11: 1.6, 12: 2.8,
}
_BACKORDER_CATEGORY_EFFECT = {
    "Visor": -0.8, "Mekanisme Visor": -0.3, "Cheek Pad": 0.4, "Interior Liner": 1.0,
}
_FACTORY_CATEGORY_EFFECT = {
    "Visor": -2.0, "Mekanisme Visor": -1.0, "Cheek Pad": 1.5, "Interior Liner": 3.0,
}
_FACTORY_MODEL_EFFECT = {
    "RX-7V EVO": 0.0,
    "RX-7V FIM Racing #2": 2.5,
    "Quantic": -1.0,
    "Concept-XE": 1.0,
    "Tour-X5": 0.5,
    "SZ-R EVO": -1.5,
}
_QTY_CHOICES = (1, 2, 3, 4)
_QTY_WEIGHTS = (0.50, 0.28, 0.15, 0.07)


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def generate_synthetic_rows(n_rows: int = N_ROWS, seed: int = RANDOM_STATE) -> list[dict[str, Any]]:
    """Hasilkan baris sintetis deterministik dengan seed tertentu."""
    rng = random.Random(seed)
    rows: list[dict[str, Any]] = []

    for _ in range(n_rows):
        kategori = rng.choice(CATEGORIES)
        model = rng.choice(MODEL_NAMES)
        qty = rng.choices(_QTY_CHOICES, weights=_QTY_WEIGHTS, k=1)[0]
        bulan = rng.randint(1, 12)
        season = _SEASON_EFFECT[bulan]
        # Antrean cenderung naik menjelang akhir tahun (puncak musim belanja).
        queue_base = 5 + (2 if bulan in (11, 12) else 0) + (1 if bulan in (1, 7) else 0)
        antrean = max(0, min(24, int(rng.gauss(queue_base, 3.0))))

        skenario = rng.choices(("stok", "backorder", "pabrik"), weights=(0.38, 0.27, 0.35), k=1)[0]

        if skenario == "stok":
            sumber = "Gudang Distributor"
            stok = rng.randint(qty, qty + 16)
            rasio_stok = min(stok, 24) / 24.0
            hari = (
                2.2
                + (1.0 - rasio_stok) * 3.2
                + (qty - 1) * 0.55
                + antrean * 0.05
                + season * 0.15
                + rng.gauss(0.0, 0.55)
            )
            hari = _clip(hari, 2.0, 7.0)
        elif skenario == "backorder":
            sumber = "Gudang Distributor"
            stok = 0 if qty == 1 else rng.randint(0, qty - 1)
            hari = (
                15.2
                + (qty - 1) * 1.5
                + antrean * 0.32
                + season * 0.9
                + _BACKORDER_CATEGORY_EFFECT[kategori]
                + rng.gauss(0.0, 1.35)
            )
            hari = _clip(hari, 12.0, 32.0)
        else:
            sumber = "Pabrik Jepang"
            stok = 0 if qty == 1 else rng.randint(0, min(qty - 1, 1))
            hari = (
                75.0
                + (qty - 1) * 3.0
                + antrean * 0.85
                + season * 2.6
                + _FACTORY_CATEGORY_EFFECT[kategori]
                + _FACTORY_MODEL_EFFECT[model]
                + rng.gauss(0.0, 3.6)
            )
            hari = _clip(hari, 54.0, 122.0)

        rows.append(
            {
                "kategori": kategori,
                "model_helm": model,
                "sumber_pasokan": sumber,
                "qty": int(qty),
                "stok": int(stok),
                "antrean": int(antrean),
                "bulan": int(bulan),
                TARGET_COLUMN: round(float(hari), 1),
            }
        )

    return rows


def write_rows_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[*FEATURE_COLUMNS, TARGET_COLUMN])
        writer.writeheader()
        writer.writerows(rows)


assert set(SOURCES) == {"Gudang Distributor", "Pabrik Jepang"}
