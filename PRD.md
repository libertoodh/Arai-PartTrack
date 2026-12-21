# PRODUCT REQUIREMENTS DOCUMENT (PRD)

# Arai PartTrack

**Sistem Pemesanan dan Pelacakan Suku Cadang Helm Arai dengan Prediksi Estimasi Kedatangan (Opsi A)**

Mata Kuliah: AI dalam Bisnis (Ujian Akhir Semester)  
Nama: [ISI nama]  
NIM: [ISI NIM]  
Dosen: [ISI nama dosen]  
Program Studi / Universitas: [ISI]  
2026

> Disalin dari `PRD_Arai_PartTrack.docx` sebagai acuan pengembangan. Isian identitas pada sampul sengaja dipertahankan sebagai placeholder agar diisi oleh mahasiswa.

## 1. Ringkasan Produk

Arai PartTrack adalah aplikasi web untuk dealer resmi dan distributor helm Arai. Dealer memesan suku cadang (visor, cheek pad, interior liner, mekanisme visor), memperoleh estimasi tanggal tiba (ETA) dari model AI, lalu memantau statusnya. Pelanggan dapat mengecek status sendiri dengan kode lacak.

### 1.1 Latar belakang

Arai adalah produsen helm asal Jepang milik keluarga dengan pabrik di Saitama serta jaringan penjualan lintas negara, antara lain Arai Europe dan Arai Americas. FAQ Arai Europe menyebutkan suku cadang yang back-order dari Arai Europe rata-rata tiba dalam 2-3 minggu, sedangkan yang harus didatangkan dari pabrik Jepang dapat mencapai 2-3 bulan. FAQ tersebut juga menyatakan dealer semestinya memberi kabar mengenai tanggalnya, tetapi tanggal tidak selalu tersedia.

### 1.2 Pernyataan masalah

Rentang tunggu yang lebar (dari 2 minggu sampai 3 bulan) membuat dealer sulit menjanjikan tanggal kepada pelanggan. Dampak yang diduga: pertanyaan status berulang, waktu staf terbuang, pembatalan pesanan, dan turunnya kepuasan pelanggan. Dampak ini merupakan hipotesis mahasiswa dan perlu divalidasi lewat wawancara dealer; data internal Arai tidak tersedia.

### 1.3 Tujuan dan batasan

- Setiap pesanan memiliki status, riwayat, dan ETA yang dapat dilihat dealer serta pelanggan.
- ETA diprediksi per pesanan, bukan hanya rentang umum, dan dievaluasi dengan MAE.
- Di luar lingkup: pembayaran, penjualan helm utuh, integrasi ERP asli Arai, aplikasi mobile native, dan chatbot.

### 1.4 Alasan memakai AI

Status tracking cukup diselesaikan dengan sistem informasi biasa. AI hanya dipakai untuk ETA karena lama tunggu dipengaruhi banyak faktor sekaligus (sumber pasokan, kategori part, jumlah, antrean, musim).

## 2. Pengguna dan User Story

| Role | Hak akses | User story utama |
|---|---|---|
| Pelanggan (publik) | Melihat status lewat kode lacak | Sebagai pelanggan, saya ingin mengecek status part tanpa menelepon dealer. |
| Dealer | Katalog, membuat dan melihat pesanan milik sendiri, notifikasi | Sebagai dealer, saya ingin melihat stok dan ETA sebelum memesan agar dapat memberi informasi yang jelas. |
| Admin distributor | CRUD part, semua pesanan, status, model AI, laporan | Sebagai admin, saya ingin memperbarui status sekali dan dealer otomatis diberi tahu. |

## 3. Kebutuhan Fungsional

| ID | Fitur | Kriteria penerimaan | Prioritas |
|---|---|---|---|
| F01 | Login dan role | Email dan password benar membuka dashboard sesuai role; halaman admin ditolak untuk dealer. | Wajib |
| F02 | CRUD suku cadang | Admin dapat menambah, mengubah, menghapus, dan mencari part. | Wajib |
| F03 | Katalog | Dealer dapat memfilter berdasarkan nama, model helm, dan kategori serta melihat stok. | Wajib |
| F04 | Prediksi ETA | Setelah part dan jumlah diisi, tampil perkiraan hari dan rentangnya dalam ≤ 3 detik. | Wajib |
| F05 | Buat pesanan | Pesanan tersimpan dengan status Diterima, ETA, dan kode lacak acak. | Wajib |
| F06 | Status tracking | Alur Diterima → Diproses → Dikirim → Tiba; setiap perubahan tercatat. Dibatalkan hanya sebelum Dikirim. | Wajib |
| F07 | Notifikasi | Perubahan status atau ETA memunculkan notifikasi dalam aplikasi bagi dealer terkait. | Wajib |
| F08 | Lacak publik | Kode valid menampilkan status dan ETA tanpa data pribadi; kode salah menampilkan pesan. | Wajib |
| F09 | Dashboard dan laporan | Menampilkan pesanan aktif, back-order, rata-rata tunggu, ketepatan ETA, dan unduhan CSV. | Wajib |
| F10 | Evaluasi dan latih ulang | Admin melihat MAE model vs baseline serta contoh benar dan salah. | Wajib |

## 4. Kebutuhan Non-Fungsional

- **Keamanan:** password di-hash, pembatasan akses per role dan per dealer, rahasia disimpan di file `.env` yang tidak masuk Git.
- **Privasi:** hanya data dummy; tidak menyimpan nomor telepon atau alamat pelanggan.
- **Kinerja:** halaman umum tampil ≤ 2 detik dengan data uji 2.000 pesanan.
- **Kemudahan:** responsif di ponsel, antarmuka berbahasa Indonesia.
- **Keterpeliharaan:** README berisi petunjuk instalasi, data awal (seed), dan akun demo.

## 5. Spesifikasi Fitur AI

| Aspek | Rancangan |
|---|---|
| Tugas | Regresi: memprediksi jumlah hari dari pesanan sampai part tiba. |
| Input | Kategori part, model helm, sumber pasokan (gudang distributor / pabrik Jepang), jumlah, stok saat ini, panjang antrean, bulan. |
| Output | ETA (hari dan tanggal) serta rentang dari sebaran prediksi antar-pohon. |
| Metode | `RandomForestRegressor` (scikit-learn); pembanding: median lama tunggu per sumber pasokan. |
| Data | 2.000 baris sintetis. Stok tersedia: 2-7 hari (asumsi); back-order distributor: berpusat 14-21 hari; dari pabrik: 60-90 hari (mengacu FAQ Arai Europe); ditambah efek musim, antrean, dan noise acak. |
| Evaluasi | Pembagian 80:20; MAE, persentase prediksi dengan galat ≤ 5 hari, 5 contoh benar dan 5 contoh salah. |
| Target | MAE model minimal 15% lebih rendah daripada baseline. |
| Keterbatasan | Data sintetis hanya membuktikan pipeline berjalan dan model menangkap pola buatan, bukan akurasi di dunia nyata. |
| Cadangan | Jika model gagal dimuat, tampilkan median per sumber dengan label "bukan prediksi AI". |

## 6. Proses Bisnis

Proses as-is berikut adalah gambaran asumsi untuk studi kasus, bukan SOP resmi Arai.

![Gambar 1. Proses as-is](docs/prd/fig-1-proses-as-is.png)

*Gambar 1. Proses as-is*

![Gambar 2. Proses to-be](docs/prd/fig-2-proses-to-be.png)

*Gambar 2. Proses to-be*

## 7. Arsitektur dan Desain Data

Stack: Python, FastAPI, Jinja2, SQLite, SQLAlchemy, scikit-learn, dan pytest. Satu basis kode agar mudah dipahami dan dijelaskan saat presentasi. Deploy ke Railway atau Render.

![Gambar 3. Arsitektur sistem](docs/prd/fig-3-arsitektur.png)

*Gambar 3. Arsitektur sistem*

![Gambar 4. ERD](docs/prd/fig-4-erd.png)

*Gambar 4. ERD*

## 8. Wireframe Halaman Utama

![Gambar 5. Dashboard dealer](docs/prd/fig-5-wireframe-dashboard.png)

*Gambar 5. Dashboard dealer*

![Gambar 6. Buat pesanan dengan estimasi AI](docs/prd/fig-6-wireframe-buat-pesanan.png)

*Gambar 6. Buat pesanan dengan estimasi AI*

Wireframe seluruh sepuluh halaman dimuat pada Bagian 2 laporan proyek.

## 9. KPI Keberhasilan

| KPI | Sebelum (asumsi) | Target | Cara ukur |
|---|---|---|---|
| Pesanan yang memiliki ETA spesifik | 30% | 100% | Data pesanan |
| Waktu dealer menjawab pertanyaan status | 1 hari kerja | < 2 menit | Uji skenario |
| Pertanyaan status ke distributor per bulan | 160 | 64 (turun 60%) | Log pertanyaan |
| MAE prediksi ETA | Baseline median | ≥ 15% lebih baik | Data uji |

## 10. Risiko, Etika, dan Privasi

| Risiko | Mitigasi |
|---|---|
| ETA meleset dan dianggap janji pasti | Tampilkan rentang dan label "perkiraan"; perbarui bila status berubah. |
| Data sintetis menimbulkan bias | Nyatakan keterbatasan; latih ulang dengan data aktual. |
| Kode lacak ditebak | Kode acak panjang dan pembatasan percobaan. |
| Dealer jarang diperbarui admin | Penanda pesanan yang tidak berubah lebih dari 7 hari. |
| Dikira produk resmi Arai | Cantumkan bahwa aplikasi adalah proyek kuliah. |

## 11. Tahapan dan Instruksi untuk AI Coding Agent

Simpan dokumen ini sebagai `PRD.md` di repository, lalu berikan prompt berikut secara bertahap. Uji dan commit setiap tahap.

1. "Baca PRD.md. Buat AGENTS.md berisi stack, struktur folder, aturan kode, dan aturan keamanan. Jangan menulis fitur dulu."
2. "Buat model database sesuai ERD, seed data dummy, serta login dengan role (F01). Sertakan tes."
3. "Implementasikan CRUD part dan katalog (F02, F03)."
4. "Buat generator data sintetis, latih Random Forest, bandingkan dengan baseline, simpan MAE (F04, F10)."
5. "Implementasikan pesanan, status tracking, notifikasi, dan lacak publik (F05-F08). Tolak transisi status yang tidak sah."
6. "Buat dashboard, laporan, dan unduhan CSV (F09)."
7. "Jalankan semua tes, periksa akses antar-role, rapikan tampilan ponsel, tulis README, dan jelaskan alur kode kepada saya."

## 12. Definisi Selesai

- F01-F10 lulus uji black-box dan dapat didemokan.
- Repository memiliki riwayat commit bertahap tanpa API key atau password.
- Evaluasi AI ditampilkan, README dan akun demo tersedia.
- Mahasiswa dapat menjelaskan alur autentikasi, transisi status, dan model AI.

## 13. Sumber

- Arai Europe, FAQ: <https://www.araihelmet.eu/en/faq>
- Rider Magazine (2019), Inside Arai Helmets: <https://ridermagazine.com/2019/10/23/inside-arai-helmets/>
- Cycle News (2019), Arai Helmets Factory Tour: <https://www.cyclenews.com/2019/10/article/arai-helmets-factory-tour/>

## Catatan implementasi

- Kode sumber: `app/` (FastAPI, Jinja2, SQLAlchemy, scikit-learn).
- Data awal & akun demo: lihat `README.md`.
- Aturan kontribusi & keamanan: lihat `AGENTS.md`.
- Model dilatih ulang secara deterministik dari 2.000 baris sintetis (seed 42) di `app/ml/train.py`; artefak model tidak di-commit.
