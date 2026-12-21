# Arai PartTrack

Sistem pemesanan dan pelacakan suku cadang helm Arai dengan estimasi kedatangan (ETA) berbasis **Random Forest** untuk dealer resmi dan distributor. Dealer memesan part, melihat estimasi ETA dan rentangnya, lalu memantau status pesanan; pelanggan dapat melacak status lewat kode `ART-XXXXXXXX` tanpa data pribadi.

> **Proyek kuliah UAS AI dalam Bisnis** — bukan situs resmi Arai dan tidak berafiliasi dengan Arai Helmet Ltd. Seluruh data pada sistem adalah data dummy/sintetis. ETA adalah perkiraan statistik, bukan jaminan waktu tiba.

**Demo online:** https://arai-parttrack.vercel.app  
**Repositori:** https://github.com/libertoodh/Arai-PartTrack  
Catatan deployment Vercel: database SQLite dan artefak model disimpan sementara di `/tmp` (ephemeral), sehingga data demo dapat di-seed ulang otomatis saat instance dingin dimulai.

## Fitur (F01–F10)

| ID | Fitur | Ringkasan |
|---|---|---|
| F01 | Login & role | Sesi aman, redirect sesuai peran (admin/dealer), otorisasi dicek di server. |
| F02 | CRUD part | Admin menambah, mencari, memfilter, mengubah, dan menghapus part (part yang dipakai pesanan tidak dapat dihapus). |
| F03 | Katalog | Dealer memfilter berdasarkan nama, model helm, kategori, sumber pasokan, dan ketersediaan stok. |
| F04 | Prediksi ETA | `POST /api/estimasi` mengembalikan ETA, rentang persentil 10–90, sumber efektif, dan label metode (< 3 detik). |
| F05 | Buat pesanan | Pesanan tersimpan dengan status **Diterima**, ETA, dan kode lacak acak dari `secrets`. |
| F06 | Status tracking | Alur **Diterima → Diproses → Dikirim → Tiba**; pembatalan dealer hanya sebelum **Dikirim**. Transisi tidak sah ditolak di service. |
| F07 | Notifikasi | Perubahan status dan pembaruan ETA membuat notifikasi dalam aplikasi untuk dealer terkait. |
| F08 | Lacak publik | Kode valid menampilkan status, ETA, item, dan riwayat tanpa nama pelanggan/dealer/email/catatan internal; dibatasi per IP. |
| F09 | Dashboard & laporan | KPI aktif, back-order, rata-rata tunggu, ketepatan ETA, pesanan basi, ekspor CSV seluruh pesanan. |
| F10 | Evaluasi & latih ulang | Halaman admin membandingkan MAE model vs baseline median, menampilkan contoh benar/salah, dan dapat melatih ulang model deterministik. |

## Stack

- Python 3.12, FastAPI + Uvicorn
- Jinja2 server-rendered, satu CSS & satu JS vanilla (tanpa framework front-end, tanpa inline script)
- SQLite + SQLAlchemy 2.x (`Mapped` / `mapped_column`)
- scikit-learn `RandomForestRegressor` + `OneHotEncoder`, joblib
- pytest + FastAPI/Starlette `TestClient`

## Menjalankan

PowerShell (Windows):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env    # lalu isi SECRET_KEY acak minimal 32 karakter
python -m app.seed             # reset database + seed data dummy + pastikan model
uvicorn app.main:app --reload  # http://127.0.0.1:8000
```

Perintah lain:

```powershell
python -m app.ml.train         # latih ulang model & tulis app/ml/artifacts (gitignored)
pytest -q                      # jalankan seluruh tes
```

Jika artefak model belum ada, aplikasi melatih model secara otomatis saat pertama kali berjalan.

## Akun demo

| Peran | Email | Password |
|---|---|---|
| Admin distributor | `admin@arai-parttrack.id` | `Admin#2026` |
| Dealer Jakarta | `dealer@arai-parttrack.id` | `Dealer#2026` |
| Dealer Bandung | `dealer2@arai-parttrack.id` | `Dealer#2026` |
| Dealer Surabaya | `dealer3@arai-parttrack.id` | `Dealer#2026` |

Akun hanya untuk penilaian/demo. Ganti `SECRET_KEY` di `.env`; file `.env`, database `data/*.db`, dan artefak model tidak di-commit.

## Model AI

- Data sintetis **2.000 baris** deterministik (`random_state=42`) di `app/ml/synthetic.py`; split 80:20 (1.600 latih / 400 uji).
- Fitur: `kategori`, `model_helm`, `sumber_pasokan`, `qty`, `stok`, `antrean`, `bulan`.
- Baseline: median `hari` per sumber pasokan yang dihitung **hanya dari data latih**.
- Rentang ETA = persentil 10–90 prediksi pohon (`estimators_`) setelah preprocessor yang sama, dengan `1 ≤ min ≤ hari ≤ max`.
- Fallback: bila artefak hilang/rusak, sistem memakai median per sumber pasokan dan memberi label **"bukan prediksi AI"** tanpa rentang prediksi.

Hasil evaluasi artefak saat ini (seed 42, 240 pohon):

| Metrik | Model | Baseline |
|---|---|---|
| MAE (hari) | **1,631** | 5,827 |
| Turun | **72,01%** | — |
| Prediksi galat ≤ 5 hari | **93,25%** | 55,75% |
| R² | **0,9952** | 0,9515 |

Target PRD (MAE model minimal 15% lebih rendah dari baseline) tercapai. Angka ini hanya membuktikan pipeline dan pola data sintetis, **bukan** klaim akurasi pada pengiriman nyata.

## Tampilan & UX

Desain memakai identitas **Pit-Wall** (merah balap, tinta gelap, kertas hangat) yang diwujudkan ulang sebagai antarmuka SaaS modern:

- Palet: latar kertas hangat (`--paper`), permukaan putih, tinta gelap (`--ink`), satu aksen merah balap (`--accent #d1132f`), dan font lokal IBM Plex Sans / IBM Plex Mono / Barlow Condensed.
- Hero publik gelap dengan sorotan merah, kartu kaca-etched di sidebar, tipografi sans modern ber-hierarki jelas, kartu KPI berwarna dengan kartu unggulan gelap, dan tombol gradien merah.
- Sidebar gelap berikon dengan pill aktif; pada layar ≤ 1180 px menjadi drawer `<dialog>` native (tombol **Menu**, tombol tutup, Escape, fokus kembali ke pembuka).
- Panel, filter bar, tabel yang dapat digulir horizontal di dalam `.table-wrap`, donut status SVG, gauge, bar perbandingan MAE, dan daftar notifikasi ringkas dengan teks pendamping warna.
- State kosong/loading/error+retry/sukses; dialog konfirmasi native menyebut nama part/pesanan dan memfokuskan opsi **Batal**.
- Target sentuh ≥ 44 px, `focus-visible`, `prefers-reduced-motion`, tanpa overflow horizontal halaman pada lebar 390 px.

## Keamanan & Privasi

- Password disimpan sebagai hash **PBKDF2-HMAC-SHA256** (600.000 iterasi, salt acak 16 byte).
- Semua form POST wajib `_csrf`; API memakai header `X-CSRF-Token`.
- Cookie sesi `HttpOnly`, `SameSite=Lax`, `Secure` bila `COOKIE_SECURE=true`.
- Header keamanan: CSP (`script-src 'self'`), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`.
- Lacak publik hanya menampilkan data non-pribadi dan dibatasi laju per IP; tidak menyimpan kontak/alamat pembayaran.

## Struktur Folder

```text
app/
  main.py            # factory app, middleware, handler error, filter Jinja
  config.py          # Settings dari .env
  database.py        # engine, SessionLocal, Base, get_db
  models.py          # tabel & konstanta domain
  security.py        # PBKDF2, CSRF, kode lacak, rate limiter
  helmets.py         # katalog model helm + gambar
  dependencies.py    # current user, role, CSRF, flash
  seeding.py         # seed data dummy idempoten
  routes/            # public, dealer, admin, api
  services/          # eta, orders, reports
  ml/                # synthetic, train, artifacts (gitignored)
  templates/         # base, _macros, public/, dealer/, admin/, errors/
  static/            # css/app.css, js/app.js, fonts/, img/helmets/
tests/               # tes pytest per fitur + keamanan + kontrak UI
docs/prd/            # gambar dari dokumen PRD
```

## Pengujian

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Tes memakai database dan artefak model terisolasi di `tests/_tmp/` (gitignored), sehingga tidak menyentuh database lokal `data/`. Cakupan: keamanan unit, model AI (determinisme, metrik, rentang, fallback), autentikasi & isolasi role, lacak publik tanpa PII & rate limit, katalog/pesanan/pembatalan/notifikasi dealer, CRUD part/status/laporan CSV/latih ulang admin, serta kontrak UI (disclaimer, CSP tanpa inline script, CSRF form, dialog native).
