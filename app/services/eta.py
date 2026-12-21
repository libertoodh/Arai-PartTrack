"""Prediksi ETA dengan Random Forest + fallback median per sumber."""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.config import settings
from app.models import SOURCES
from app.utils import today_wib

logger = logging.getLogger(__name__)

DEFAULT_FALLBACK_MEDIANS: dict[str, float] = {
    "Gudang Distributor": 9.0,
    "Pabrik Jepang": 75.0,
}
MIN_ETA_DAYS = 1
MAX_ETA_DAYS = 180


@dataclass(frozen=True)
class PredictionResult:
    eta_hari: int
    eta_min: int | None
    eta_max: int | None
    eta_tanggal: date
    sumber_pasokan: str
    is_backorder: bool
    is_fallback: bool
    metode: str
    label: str
    eta_metode: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "eta_hari": self.eta_hari,
            "eta_min": self.eta_min,
            "eta_max": self.eta_max,
            "eta_tanggal": self.eta_tanggal.isoformat(),
            "sumber_pasokan": self.sumber_pasokan,
            "is_backorder": self.is_backorder,
            "is_fallback": self.is_fallback,
            "metode": self.metode,
            "label": self.label,
            "eta_metode": self.eta_metode,
        }


def effective_source(stock: int, qty: int, preferred_source: str) -> tuple[str, bool]:
    """Tentukan sumber efektif & status back-order berdasarkan stok saat ini.

    Jika stok cukup, part diambil dari gudang distributor (bukan back-order).
    Jika stok kurang, sumber mengikuti sumber pasokan part (gudang = back-order
    distributor, pabrik = kirim dari pabrik Jepang).
    """
    if stock >= qty:
        return "Gudang Distributor", False
    source = preferred_source if preferred_source in SOURCES else "Gudang Distributor"
    return source, True


class EtaService:
    def __init__(self, model_dir: Path | None = None) -> None:
        self.model_dir = Path(model_dir or settings.model_dir)
        self._pipeline: Any = None
        self._metrics: dict[str, Any] | None = None
        self._fallback_medians: dict[str, float] = dict(DEFAULT_FALLBACK_MEDIANS)
        self._load_attempted = False
        self._load_error: str | None = None
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ paths
    @property
    def model_path(self) -> Path:
        return self.model_dir / "eta_model.joblib"

    @property
    def metrics_path(self) -> Path:
        return self.model_dir / "metrics.json"

    # --------------------------------------------------------------- loading
    def ensure_ready(self) -> bool:
        """Pastikan artefak ada; latih otomatis bila file model belum ada."""
        with self._lock:
            if not self.model_path.exists() or not self.metrics_path.exists():
                from app.ml.train import train_and_evaluate

                logger.info("Artefak model belum ada—melatih model ETA secara otomatis.")
                train_and_evaluate(model_dir=self.model_dir)
            self._load_attempted = False
            self._pipeline = None
            return self._ensure_loaded()

    def reload(self) -> bool:
        """Muat ulang artefak dari disk. Mengembalikan True bila model AI aktif."""
        with self._lock:
            self._load_attempted = False
            self._pipeline = None
            self._load_error = None
            return self._ensure_loaded()

    def _read_metrics_file(self) -> dict[str, Any] | None:
        if not self.metrics_path.exists():
            return None
        try:
            return json.loads(self.metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("metrics.json tidak dapat dibaca: %s", exc)
            return None

    def _ensure_loaded(self) -> bool:
        with self._lock:
            if self._load_attempted:
                return self._pipeline is not None
            self._load_attempted = True
            metrics = self._read_metrics_file()
            self._metrics = metrics
            if metrics:
                medians = metrics.get("baseline_median_per_sumber") or {}
                self._fallback_medians = {
                    source: float(medians.get(source, DEFAULT_FALLBACK_MEDIANS[source]))
                    for source in SOURCES
                }
            else:
                self._fallback_medians = dict(DEFAULT_FALLBACK_MEDIANS)

            try:
                if not self.model_path.exists():
                    raise FileNotFoundError("Berkas model ETA tidak ditemukan.")
                loaded = joblib.load(self.model_path)
                if not hasattr(loaded, "named_steps") or "prep" not in loaded.named_steps or "model" not in loaded.named_steps:
                    raise ValueError("Format artefak model tidak dikenali.")
                pipeline = loaded
                # Sanity check: pipeline harus bisa memprediksi satu baris.
                probe = np.array([["Visor", "RX-7V EVO", "Gudang Distributor", 1, 5, 3, 1]], dtype=object)
                pipeline.predict(probe)
                self._pipeline = pipeline
                self._load_error = None
                return True
            except Exception as exc:  # fallback wajib aktif untuk kegagalan apa pun
                self._pipeline = None
                self._load_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Model ETA gagal dimuat; memakai fallback median (%s)", self._load_error)
                return False

    # ----------------------------------------------------------------- status
    @property
    def model_available(self) -> bool:
        self._ensure_loaded()
        return self._pipeline is not None

    def metrics(self) -> dict[str, Any] | None:
        self._ensure_loaded()
        return self._metrics

    def fallback_medians(self) -> dict[str, float]:
        self._ensure_loaded()
        return dict(self._fallback_medians)

    def status(self) -> dict[str, Any]:
        available = self.model_available
        metrics = self.metrics() or {}
        return {
            "model_available": available,
            "label": "Prediksi AI" if available else "bukan prediksi AI",
            "metode": "Random Forest" if available else "Median per sumber (fallback)",
            "load_error": self._load_error,
            "trained_at": metrics.get("trained_at"),
            "versi_model": metrics.get("versi_model"),
            "model_path": str(self.model_path),
            "metrics_tersedia": bool(metrics),
        }

    # -------------------------------------------------------------- prediction
    def predict(
        self,
        *,
        kategori: str,
        model_helm: str,
        sumber_pasokan: str,
        qty: int,
        stok: int,
        antrean: int,
        bulan: int | None = None,
        hari_ini: date | None = None,
    ) -> PredictionResult:
        self._ensure_loaded()
        qty = max(1, int(qty))
        stok = max(0, int(stok))
        antrean = max(0, int(antrean))
        today = hari_ini or today_wib()
        month = int(bulan or today.month)
        source, is_backorder = effective_source(stok, qty, sumber_pasokan)

        with self._lock:
            pipeline = self._pipeline
            fallback_medians = dict(self._fallback_medians)

        if pipeline is not None:
            features = np.array(
                [[kategori, model_helm, source, qty, stok, antrean, month]], dtype=object
            )
            prep = pipeline.named_steps["prep"]
            forest = pipeline.named_steps["model"]
            transformed = prep.transform(features)
            tree_predictions = np.array(
                [tree.predict(transformed) for tree in forest.estimators_], dtype=float
            ).reshape(-1)
            tree_predictions = np.clip(tree_predictions, MIN_ETA_DAYS, MAX_ETA_DAYS)
            mean_prediction = float(np.mean(tree_predictions))
            eta_hari = int(np.clip(round(mean_prediction), MIN_ETA_DAYS, MAX_ETA_DAYS))
            low = int(np.clip(round(float(np.percentile(tree_predictions, 10))), MIN_ETA_DAYS, MAX_ETA_DAYS))
            high = int(np.clip(round(float(np.percentile(tree_predictions, 90))), MIN_ETA_DAYS, MAX_ETA_DAYS))
            eta_min = min(low, eta_hari)
            eta_max = max(high, eta_hari)
            return PredictionResult(
                eta_hari=eta_hari,
                eta_min=eta_min,
                eta_max=eta_max,
                eta_tanggal=today + timedelta(days=eta_hari),
                sumber_pasokan=source,
                is_backorder=is_backorder,
                is_fallback=False,
                metode="Random Forest",
                label="Prediksi AI",
                eta_metode="Random Forest",
            )

        # Fallback: median per sumber, tanpa rentang, label jelas "bukan prediksi AI".
        median = float(fallback_medians.get(source, 17.0))
        eta_hari = int(np.clip(round(median), MIN_ETA_DAYS, MAX_ETA_DAYS))
        return PredictionResult(
            eta_hari=eta_hari,
            eta_min=None,
            eta_max=None,
            eta_tanggal=today + timedelta(days=eta_hari),
            sumber_pasokan=source,
            is_backorder=is_backorder,
            is_fallback=True,
            metode="Median per sumber (fallback)",
            label="bukan prediksi AI",
            eta_metode="Median per sumber (fallback)",
        )

    def predict_for_part(
        self,
        part: Any,
        qty: int,
        antrean: int,
        *,
        bulan: int | None = None,
        hari_ini: date | None = None,
    ) -> PredictionResult:
        return self.predict(
            kategori=part.kategori,
            model_helm=part.model_helm,
            sumber_pasokan=part.sumber_pasokan,
            qty=qty,
            stok=part.stok_distributor,
            antrean=antrean,
            bulan=bulan,
            hari_ini=hari_ini,
        )


# Singleton aplikasi (dapat di-reload setelah latih ulang).
eta_service = EtaService()


def get_eta_service() -> EtaService:
    return eta_service
