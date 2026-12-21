# AGENTS.md — Panduan Kerja Arai PartTrack

Dokumen ini adalah kontrak kerja untuk agen/kontributor yang mengubah repositori ini. Baca `PRD.md` lebih dulu.

## 1. Stack

- **Bahasa:** Python 3.12
- **Web:** FastAPI + Uvicorn, server-rendered Jinja2, satu berkas CSS/JS tanpa framework front-end
- **Database:** SQLite + SQLAlchemy 2.x (`Mapped` / `mapped_column`)
- **AI:** scikit-learn `RandomForestRegressor` + `OneHotEncoder`, joblib
- **Gambar:** Pillow (hanya untuk menyiapkan aset), font di-host lokal
- **Tes:** pytest + Starlette/FastAPI `TestClient` (httpx)
- **Konfigurasi:** `.env` (python-dotenv), contoh di `.env.example`

## 2. Struktur Folder

```text
app/
  main.py             # factory app, middleware, handler error, filter Jinja
  config.py           # Settings dari environment/.env
  database.py         # engine, SessionLocal, Base, get_db
  models.py           # tabel & konstanta domain (role, status, sumber, kategori)
  security.py         # hash password, CSRF, kode lacak, rate limiter
  utils.py            # waktu WIB, format tanggal Indonesia, pagination
  helmets.py          # katalog model helm + gambar (metadata presentasi)
  dependencies.py     # current user, require_admin, require_dealer, CSRF, flash
  seeding.py          # data awal idempoten (dipakai seed & tes)
  seed.py             # entrypoint: reset DB + seed + pastikan model
  routes/
    public.py         # beranda, lacak publik, login/logout, error
    dealer.py         # dashboard, katalog, pesanan, notifikasi
    admin.py          # dashboard, CRUD part, pesanan, laporan/CSV, model AI
    api.py            # POST /api/estimasi (JSON)
  services/
    eta.py            # predictor, fallback median, format hasil
    orders.py         # transisi status, create order, ETA, notifikasi
    reports.py        # KPI dashboard/laporan, CSV
  ml/
    synthetic.py      # generator 2.000 baris data sintetis
    train.py          # latih/evaluasi/simpan artefak; bisa dijalankan `python -m app.ml.train`
    artifacts/        # joblib + metrics.json + dataset.csv (gitignored)
  templates/          # base, _macros, public/, dealer/, admin/, errors/
  static/
    css/app.css       # token desain + komponen
    js/app.js         # progressive enhancement saja
    fonts/            # font lokal (OFL)
    img/helmets/      # foto produk + ATTRIBUTION.md
tests/                # tes per fitur (F01-F10) + keamanan
docs/prd/             # gambar dari dokumen PRD
scripts/              # skrip bantu (mis. unduh aset)
data/                 # SQLite lokal (gitignored)
```

## 3. Aturan Kode

- Bahasa antarmuka **Indonesia**; nama variabel/fungsi kode dalam bahasa Inggris yang jelas, istilah domain boleh Indonesia (`eta_hari`, `kode_lacak`, `toko` tidak dipakai).
- Route tipis: validasi/form di route, logika bisnis di `services/`, query di route/service. Jangan menaruh logika model di template.
- Semua query SQLAlchemy 2.x (`select(...)`, `db.scalars(...)`), bukan API legacy.
- Setiap form POST wajib `_csrf`; setiap route terproteksi wajib dependency role yang sesuai.
- Uang tidak diproses. Jangan menambah kolom kontak/alamat pelanggan.
- Tanggal disimpan UTC naive (`utcnow()`), ditampilkan WIB (UTC+7) lewat filter Jinja.
- Nominal/angka teknis memakai `font-variant-numeric: tabular-nums`.
- Tidak ada `console.log` atau kode debug di rilis; tidak ada inline script (CSP `script-src 'self'`).
- Semua teks yang bisa diubah pengguna dirender lewat escaping Jinja otomatis; jangan memakai `|safe` untuk input pengguna.
- Tes baru wajib menyertai fitur baru. Jalankan `pytest -q` sebelum commit.

## 4. Aturan Keamanan

- Password hanya disimpan sebagai hash PBKDF2-HMAC-SHA256 (600.000 iterasi, salt acak 16 byte). Jangan pernah mencatat password plaintext di log/DB.
- `SECRET_KEY` dan konfigurasi sensitif hanya dari `.env`; `.env` tidak boleh masuk Git. `.env.example` hanya placeholder.
- Session cookie: `HttpOnly`, `SameSite=Lax`, `Secure` bila `COOKIE_SECURE=true`.
- CSRF token per sesi untuk semua POST (form `_csrf`, API header `X-CSRF-Token`).
- Otorisasi dicek di server: dealer hanya boleh melihat/membatalkan pesanannya sendiri; admin tidak bisa membuat pesanan; dealer tidak bisa membuka `/admin/*`.
- Lacak publik hanya mengembalikan data non-pribadi (tanpa nama pelanggan, dealer, email, user). Rate limit percobaan per IP.
- Kode lacak memakai `secrets` (bukan `random`), format `ART-XXXXXXXX` dari alfabet 32 karakter.
- Transisi status tidak sah ditolak di service (`ValueError`) dan tidak mengubah DB.
- Kode lacak & pesan error tidak boleh membocorkan stack trace; handler error mengembalikan halaman ramah.
- Header keamanan: CSP, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.

## 5. Aturan Model AI

- Data sintetis harus deterministik (seed 42) dan 2.000 baris.
- Fitur: `kategori`, `model_helm`, `sumber_pasokan`, `qty`, `stok`, `antrean`, `bulan`.
- Baseline: median `hari` per `sumber_pasokan` yang dihitung **hanya dari data latih**.
- Split 80:20 (`train_test_split`, `random_state=42`).
- Metrik wajib: MAE model, MAE baseline, persentase penurunan MAE, % prediksi galat ≤ 5 hari, R², 5 contoh benar (galat terkecil) dan 5 contoh salah (galat terbesar).
- Target: MAE model ≥ 15% lebih rendah dari baseline. Jika gagal, perbaiki data/model — jangan memalsukan metrik.
- Rentang ETA = persentil 10–90 dari prediksi pohon-pohon (`estimators_`) setelah preprocessor yang sama; pastikan `min ≥ 1` dan `min ≤ hari ≤ max`.
- Fallback: jika artefak hilang/rusak, gunakan median per sumber dari `metrics.json`/data latih dan tampilkan label **"bukan prediksi AI"**.
- Latih ulang dari UI admin memakai seed deterministik yang sama dan menulis ulang `metrics.json`.

## 6. Aturan UI/UX

- Arah desain: **Pit-Wall Technical Dossier** (lihat `static/css/app.css` blok token). Jangan menambah gradien ungu/biru, sudut bulat besar, atau bayangan berlapis.
- Semua ukuran font/padding/gap/radius memakai token CSS; satu aksen merah `--accent`.
- Semua elemen interaktif punya state rest/hover/active/focus-visible/disabled/busy. Fokus tidak boleh dihapus tanpa pengganti.
- Target sentuh ≥ 44px; tabel lebar scroll di dalam `.table-wrap`; tidak boleh ada overflow horizontal halaman di 390px.
- Setiap komponen data punya state kosong (pertama kali vs filter tidak cocok), loading, error + retry, dan sukses.
- Dialog memakai `<dialog>` native; konfirmasi destruktif menyebut nama part/pesanan dan memfokuskan opsi aman.
- `prefers-reduced-motion` dihormati; animasi hanya transform/opacity.
- Teks disclaimer("perkiraan, bukan jaminan"; "proyek kuliah, bukan situs resmi Arai") wajib tampil di halaman yang relevan.

## 7. Perintah Penting

```powershell
.\.venv\Scripts\Activate.ps1          # PowerShell
pip install -r requirements.txt
python -m app.ml.train                # latih model & simpan artefak
python -m app.seed                    # reset DB + seed + pastikan model
pytest -q                             # semua tes
uvicorn app.main:app --reload         # jalankan di http://127.0.0.1:8000
```

## 8. Definition of Done per Perubahan

- [ ] Fitur sesuai ID di PRD dan punya tes.
- [ ] `pytest -q` hijau.
- [ ] Tidak ada rahasia/password nyata di diff.
- [ ] Tidak ada regresi akses role/dealer.
- [ ] Tampilan diperiksa di 1440px dan 390px (screenshot) untuk perubahan UI.
- [ ] Commit kecil dengan pesan jelas; jangan commit `.env`, DB, atau artefak model.
