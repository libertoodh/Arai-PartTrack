"""Tes model AI (F04, F10): data sintetis deterministik, metrik, rentang, fallback."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.helmets import MODEL_NAMES
from app.ml.synthetic import (
    FEATURE_COLUMNS,
    N_ROWS,
    RANDOM_STATE,
    TARGET_COLUMN,
    generate_synthetic_rows,
    write_rows_csv,
)
from app.models import CATEGORIES, SOURCES
from app.services.eta import DEFAULT_FALLBACK_MEDIANS, EtaService, eta_service
from app.utils import format_date_id


def test_synthetic_dataset_is_deterministic_and_complete():
    rows_first = generate_synthetic_rows()
    rows_second = generate_synthetic_rows()

    assert N_ROWS == 2000
    assert RANDOM_STATE == 42
    assert len(rows_first) == 2000
    assert rows_first == rows_second  # deterministik dengan seed yang sama
    assert list(FEATURE_COLUMNS) == [
        "kategori",
        "model_helm",
        "sumber_pasokan",
        "qty",
        "stok",
        "antrean",
        "bulan",
    ]
    for row in rows_first[:200] + rows_first[-50:]:
        assert row["kategori"] in CATEGORIES
        assert row["model_helm"] in MODEL_NAMES
        assert row["sumber_pasokan"] in SOURCES
        assert 1 <= row["qty"] <= 4
        assert 0 <= row["stok"] <= 24
        assert 0 <= row["antrean"] <= 24
        assert 1 <= row["bulan"] <= 12
        assert 2.0 <= row[TARGET_COLUMN] <= 180.0

    # Seed berbeda menghasilkan data berbeda.
    assert generate_synthetic_rows(n_rows=50, seed=7) != generate_synthetic_rows(
        n_rows=50, seed=8
    )


def test_write_rows_csv(tmp_path):
    rows = generate_synthetic_rows(n_rows=25, seed=RANDOM_STATE)
    target = tmp_path / "dataset.csv"
    write_rows_csv(rows, target)
    lines = target.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 26
    assert lines[0].split(",") == [*FEATURE_COLUMNS, TARGET_COLUMN]


def test_metrics_artifact_meets_prd_targets(prepared_env):
    metrics = eta_service.metrics()
    assert metrics is not None, "Artefak evaluasi model harus tersedia setelah prepared_env."

    required = {
        "mae_model",
        "mae_baseline",
        "mae_improvement_pct",
        "within5_model_pct",
        "within5_baseline_pct",
        "r2_model",
        "r2_baseline",
        "baseline_median_per_sumber",
        "target_mae_15_persen",
        "contoh_benar",
        "contoh_salah",
        "feature_importances",
        "n_rows",
        "n_train",
        "n_test",
        "random_state",
    }
    assert required <= set(metrics)
    assert metrics["n_rows"] == 2000
    assert metrics["n_train"] == 1600
    assert metrics["n_test"] == 400
    assert metrics["random_state"] == 42
    assert metrics["mae_model"] > 0
    assert metrics["mae_baseline"] > metrics["mae_model"]
    assert metrics["mae_improvement_pct"] >= 15.0
    assert metrics["target_mae_15_persen"] is True
    assert metrics["within5_model_pct"] > metrics["within5_baseline_pct"]
    assert metrics["r2_model"] > 0.8
    assert metrics["r2_model"] > metrics["r2_baseline"]
    assert set(metrics["baseline_median_per_sumber"]) == set(SOURCES)
    assert len(metrics["contoh_benar"]) == 5
    assert len(metrics["contoh_salah"]) == 5
    assert len(metrics["feature_importances"]) == 10

    for example in metrics["contoh_benar"] + metrics["contoh_salah"]:
        assert {"kategori", "model_helm", "sumber_pasokan", "aktual", "prediksi", "galat_absolut", "benar"} <= set(example)
        assert example["galat_absolut"] >= 0
    # Contoh benar = galat terkecil; contoh salah = galat terbesar.
    assert max(ex["galat_absolut"] for ex in metrics["contoh_benar"]) <= min(
        ex["galat_absolut"] for ex in metrics["contoh_salah"]
    )


def test_prediction_range_invariants(prepared_env):
    today = date(2026, 12, 21)
    sessions = [
        ("Visor", "RX-7V EVO", "Gudang Distributor", 1, 14, 3, 12),
        ("Cheek Pad", "Concept-XE", "Gudang Distributor", 2, 0, 6, 12),
        ("Interior Liner", "Quantic", "Pabrik Jepang", 1, 0, 2, 6),
        ("Mekanisme Visor", "RX-7V FIM Racing #2", "Pabrik Jepang", 3, 0, 8, 1),
    ]
    for kategori, model, sumber, qty, stok, antrean, bulan in sessions:
        result = eta_service.predict(
            kategori=kategori,
            model_helm=model,
            sumber_pasokan=sumber,
            qty=qty,
            stok=stok,
            antrean=antrean,
            bulan=bulan,
            hari_ini=today,
        )
        assert result.is_fallback is False
        assert result.label == "Prediksi AI"
        assert result.metode == "Random Forest"
        assert result.eta_metode == "Random Forest"
        assert 1 <= result.eta_hari <= 180
        assert result.eta_min is not None and result.eta_max is not None
        assert 1 <= result.eta_min <= result.eta_hari <= result.eta_max
        assert result.eta_tanggal == today + timedelta(days=result.eta_hari)
        assert result.sumber_pasokan in SOURCES
        assert isinstance(result.is_backorder, bool)


def test_prediction_source_and_backorder(prepared_env):
    enough = eta_service.predict(
        kategori="Visor",
        model_helm="RX-7V EVO",
        sumber_pasokan="Pabrik Jepang",
        qty=2,
        stok=5,
        antrean=1,
        hari_ini=date(2026, 12, 21),
    )
    assert enough.sumber_pasokan == "Gudang Distributor"
    assert enough.is_backorder is False

    backorder = eta_service.predict(
        kategori="Visor",
        model_helm="RX-7V FIM Racing #2",
        sumber_pasokan="Pabrik Jepang",
        qty=2,
        stok=0,
        antrean=1,
        hari_ini=date(2026, 12, 21),
    )
    assert backorder.sumber_pasokan == "Pabrik Jepang"
    assert backorder.is_backorder is True
    assert backorder.eta_hari > enough.eta_hari


def test_fallback_when_artifacts_missing(tmp_path):
    service = EtaService(tmp_path)
    assert service.reload() is False
    assert service.model_available is False
    status = service.status()
    assert status["model_available"] is False
    assert status["label"] == "bukan prediksi AI"

    today = date(2026, 12, 21)
    result = service.predict(
        kategori="Visor",
        model_helm="RX-7V EVO",
        sumber_pasokan="Gudang Distributor",
        qty=1,
        stok=5,
        antrean=0,
        hari_ini=today,
    )
    assert result.is_fallback is True
    assert result.label == "bukan prediksi AI"
    assert result.eta_metode == "Median per sumber (fallback)"
    assert result.eta_min is None and result.eta_max is None
    assert result.eta_hari == round(DEFAULT_FALLBACK_MEDIANS["Gudang Distributor"])
    assert result.eta_tanggal == today + timedelta(days=result.eta_hari)


def test_fallback_reads_medians_from_metrics_and_survives_corrupt_model(tmp_path):
    (tmp_path / "metrics.json").write_text(
        json.dumps(
            {
                "mae_model": 1.0,
                "mae_baseline": 2.0,
                "baseline_median_per_sumber": {
                    "Gudang Distributor": 11.6,
                    "Pabrik Jepang": 70.2,
                },
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "eta_model.joblib").write_text("bukan joblib valid", encoding="utf-8")

    service = EtaService(tmp_path)
    assert service.reload() is False
    assert service.fallback_medians() == {
        "Gudang Distributor": 11.6,
        "Pabrik Jepang": 70.2,
    }

    today = date(2026, 12, 21)
    backorder = service.predict(
        kategori="Visor",
        model_helm="RX-7V FIM Racing #2",
        sumber_pasokan="Pabrik Jepang",
        qty=1,
        stok=0,
        antrean=0,
        hari_ini=today,
    )
    assert backorder.is_fallback is True
    assert backorder.eta_hari == round(70.2)
    assert backorder.label == "bukan prediksi AI"
    assert backorder.eta_min is None and backorder.eta_max is None
    assert format_date_id(backorder.eta_tanggal)  # tanggal tetap dapat diformat
