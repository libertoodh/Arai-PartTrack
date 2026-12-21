# Artefak model dibuat otomatis

Folder ini menyimpan artefak runtime hasil `python -m app.ml.train`:

- `eta_model.joblib` — pipeline scikit-learn (preprocessor + Random Forest)
- `metrics.json` — metrik evaluasi, median baseline, contoh benar/salah
- `synthetic_orders.csv` — 2.000 baris data sintetis untuk transparansi

Semua file di atas **tidak di-commit** (lihat `.gitignore`). Saat aplikasi pertama
kali dijalankan atau `python -m app.seed` dipanggil, artefak dibuat ulang secara
deterministik (seed 42).
