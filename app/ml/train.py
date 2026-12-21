"""Latih RandomForestRegressor untuk ETA, evaluasi vs baseline, simpan artefak.

Jalankan langsung:  python -m app.ml.train
"""

from __future__ import annotations

import json
import logging
import math
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.config import settings
from app.ml.synthetic import (
    FEATURE_COLUMNS,
    N_ROWS,
    RANDOM_STATE,
    TARGET_COLUMN,
    generate_synthetic_rows,
    write_rows_csv,
)
from app.models import SOURCES

logger = logging.getLogger(__name__)

N_ESTIMATORS = 240
MIN_SAMPLES_LEAF = 3
MAX_FEATURES = 0.8
TEST_SIZE = 0.2
MIN_IMPROVEMENT_PCT = 15.0

_IMPORTANCE_LABELS = {
    "kategori": "Kategori part",
    "model_helm": "Model helm",
    "sumber_pasokan": "Sumber pasokan",
    "qty": "Jumlah pesanan (qty)",
    "stok": "Stok saat ini",
    "antrean": "Panjang antrean",
    "bulan": "Bulan pesanan",
}


def build_pipeline(seed: int = RANDOM_STATE) -> Pipeline:
    preprocessor = ColumnTransformer(
        transformers=[
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), [0, 1, 2]),
            ("num", StandardScaler(), [3, 4, 5, 6]),
        ],
        verbose_feature_names_out=False,
    )
    forest = RandomForestRegressor(
        n_estimators=N_ESTIMATORS,
        min_samples_leaf=MIN_SAMPLES_LEAF,
        max_features=MAX_FEATURES,
        random_state=seed,
        n_jobs=-1,
    )
    return Pipeline([("prep", preprocessor), ("model", forest)])


def _matrix(rows: list[dict[str, Any]]) -> np.ndarray:
    return np.array([[row[col] for col in FEATURE_COLUMNS] for row in rows], dtype=object)


def _feature_display_name(raw_name: str) -> str:
    # ColumnTransformer menerima array NumPy tanpa nama kolom, sehingga nama
    # keluarannya berbentuk ``x0_Visor``, ``x1_RX-7V EVO``, ``x3``, dst.
    positional = {
        "x0": "kategori",
        "x1": "model_helm",
        "x2": "sumber_pasokan",
        "x3": "qty",
        "x4": "stok",
        "x5": "antrean",
        "x6": "bulan",
    }
    for token, column in positional.items():
        marker = f"{token}_"
        if raw_name.startswith(marker):
            return f"{_IMPORTANCE_LABELS[column]}: {raw_name[len(marker):]}"
        if raw_name == token:
            return _IMPORTANCE_LABELS[column]
    return _IMPORTANCE_LABELS.get(raw_name, raw_name)


def _example(row: dict[str, Any], actual: float, predicted: float) -> dict[str, Any]:
    error = float(predicted) - float(actual)
    abs_error = abs(error)
    example: dict[str, Any] = {col: row[col] for col in FEATURE_COLUMNS}
    example.update(
        {
            "aktual": round(float(actual), 1),
            "prediksi": round(float(predicted), 2),
            "selisih": round(error, 2),
            "galat_absolut": round(abs_error, 2),
            "benar": bool(abs_error <= 5.0),
        }
    )
    return example


def train_and_evaluate(
    n_rows: int = N_ROWS,
    seed: int = RANDOM_STATE,
    model_dir: Path | None = None,
) -> dict[str, Any]:
    """Latih model, evaluasi pada split 80:20, simpan joblib + metrics.json + CSV."""
    started = time.perf_counter()
    target_dir = Path(model_dir or settings.model_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    rows = generate_synthetic_rows(n_rows=n_rows, seed=seed)
    X = _matrix(rows)
    y = np.array([row[TARGET_COLUMN] for row in rows], dtype=float)

    indices = np.arange(len(rows))
    train_idx, test_idx = train_test_split(
        indices, test_size=TEST_SIZE, random_state=seed, shuffle=True
    )
    X_train, X_test = X[train_idx], X[test_idx]
    y_train, y_test = y[train_idx], y[test_idx]

    # Baseline: median hari per sumber pasokan, hanya dari data latih.
    global_median = float(np.median(y_train))
    baseline_medians: dict[str, float] = {}
    train_sources = X_train[:, 2]
    for source in SOURCES:
        mask = train_sources == source
        baseline_medians[source] = (
            float(np.median(y_train[mask])) if bool(mask.any()) else global_median
        )

    pipeline = build_pipeline(seed=seed)
    pipeline.fit(X_train, y_train)
    model_pred = np.clip(pipeline.predict(X_test).astype(float), 1.0, 180.0)
    baseline_pred = np.array(
        [baseline_medians.get(str(src), global_median) for src in X_test[:, 2]], dtype=float
    )

    model_abs = np.abs(model_pred - y_test)
    baseline_abs = np.abs(baseline_pred - y_test)

    mae_model = float(mean_absolute_error(y_test, model_pred))
    mae_baseline = float(mean_absolute_error(y_test, baseline_pred))
    improvement_pct = (mae_baseline - mae_model) / mae_baseline * 100.0 if mae_baseline > 0 else 0.0
    within5_model = float(np.mean(model_abs <= 5.0) * 100.0)
    within5_baseline = float(np.mean(baseline_abs <= 5.0) * 100.0)
    r2_model = float(r2_score(y_test, model_pred))
    r2_baseline = float(r2_score(y_test, baseline_pred))

    # Contoh benar = 5 galat absolut terkecil; contoh salah = 5 galat terbesar.
    order_good = np.argsort(model_abs, kind="stable")[:5]
    order_bad = np.argsort(-model_abs, kind="stable")[:5]
    contoh_benar = [_example(rows[int(test_idx[i])], y_test[i], model_pred[i]) for i in order_good]
    contoh_salah = [_example(rows[int(test_idx[i])], y_test[i], model_pred[i]) for i in order_bad]

    raw_importances = pipeline.named_steps["model"].feature_importances_
    feature_names = list(pipeline.named_steps["prep"].get_feature_names_out())
    importance_pairs = sorted(
        zip(feature_names, raw_importances), key=lambda pair: float(pair[1]), reverse=True
    )
    feature_importances = [
        {"fitur": _feature_display_name(name), "importance": round(float(value), 4)}
        for name, value in importance_pairs[:10]
    ]

    elapsed = time.perf_counter() - started
    metrics: dict[str, Any] = {
        "versi_model": datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S"),
        "algoritma": "RandomForestRegressor (scikit-learn)",
        "n_estimators": N_ESTIMATORS,
        "min_samples_leaf": MIN_SAMPLES_LEAF,
        "max_features": MAX_FEATURES,
        "n_rows": len(rows),
        "n_train": int(len(train_idx)),
        "n_test": int(len(test_idx)),
        "test_size": TEST_SIZE,
        "random_state": seed,
        "fitur": list(FEATURE_COLUMNS),
        "fitur_kategorikal": ["kategori", "model_helm", "sumber_pasokan"],
        "fitur_numerik": ["qty", "stok", "antrean", "bulan"],
        "mae_model": round(mae_model, 3),
        "mae_baseline": round(mae_baseline, 3),
        "mae_improvement_pct": round(improvement_pct, 2),
        "within5_model_pct": round(within5_model, 2),
        "within5_baseline_pct": round(within5_baseline, 2),
        "r2_model": round(r2_model, 4),
        "r2_baseline": round(r2_baseline, 4),
        "baseline_median_per_sumber": {k: round(v, 2) for k, v in baseline_medians.items()},
        "baseline_global_median": round(global_median, 2),
        "target_mae_15_persen": bool(improvement_pct >= MIN_IMPROVEMENT_PCT),
        "feature_importances": feature_importances,
        "contoh_benar": contoh_benar,
        "contoh_salah": contoh_salah,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "durasi_latih_detik": round(elapsed, 2),
        "catatan": (
            "Data sintetis; metrik hanya membuktikan pipeline dan pola buatan, "
            "bukan akurasi di dunia nyata."
        ),
    }

    model_path = target_dir / "eta_model.joblib"
    metrics_path = target_dir / "metrics.json"
    dataset_path = target_dir / "synthetic_orders.csv"

    # Tulis atomik via file sementara agar model tidak setengah tertulis bila gagal.
    tmp_model = target_dir / "eta_model.joblib.tmp"
    joblib.dump(pipeline, tmp_model, compress=3)
    tmp_model.replace(model_path)
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    write_rows_csv(rows, dataset_path)

    logger.info(
        "Model ETA dilatih: MAE=%.2f vs baseline=%.2f (-%.1f%%), R2=%.3f, %.2fs",
        mae_model, mae_baseline, improvement_pct, r2_model, elapsed,
    )
    return metrics


def load_metrics(metrics_path: Path | None = None) -> dict[str, Any] | None:
    path = Path(metrics_path or settings.metrics_path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


if __name__ == "__main__":  # pragma: no cover - entrypoint CLI
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    result = train_and_evaluate()
    print(
        "Selesai. MAE model={mae_model} vs baseline={mae_baseline} "
        "(turun {mae_improvement_pct}%), galat <=5 hari={within5_model_pct}%.".format(**result)
    )
    print(f"Target MAE >=15% lebih baik: {'TERCAPAI' if result['target_mae_15_persen'] else 'BELUM'}")
