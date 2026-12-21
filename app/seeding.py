"""Seed data dummy Arai PartTrack: dealer, user, 24 part, 38 pesanan, notifikasi.

Semua data sintetis/dummy. Tidak ada nomor telepon atau alamat pelanggan.
"""

from __future__ import annotations

import logging
import random
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.models import (
    ACTIVE_STATUSES,
    CATEGORIES,
    SOURCES,
    Dealer,
    Notification,
    Order,
    OrderItem,
    Part,
    StatusLog,
    User,
)
from app.security import TRACKING_ALPHABET, hash_password
from app.services.eta import eta_service
from app.utils import format_date_id, to_wib, utcnow

logger = logging.getLogger(__name__)

DEMO_PASSWORD_ADMIN = "Admin#2026"
DEMO_PASSWORD_DEALER = "Dealer#2026"

DEALER_SPECS: list[dict[str, str]] = [
    {"key": "dealer", "nama": "Arai Authorized Dealer Jakarta", "negara": "Indonesia"},
    {"key": "dealer2", "nama": "Arai Authorized Dealer Bandung", "negara": "Indonesia"},
    {"key": "dealer3", "nama": "Arai Authorized Dealer Surabaya", "negara": "Indonesia"},
]

USER_SPECS: list[dict[str, Any]] = [
    {
        "key": "admin",
        "nama": "Dewi Lestari",
        "email": "admin@arai-parttrack.id",
        "password": DEMO_PASSWORD_ADMIN,
        "role": "admin",
        "dealer": None,
    },
    {
        "key": "dealer",
        "nama": "Raka Pratama",
        "email": "dealer@arai-parttrack.id",
        "password": DEMO_PASSWORD_DEALER,
        "role": "dealer",
        "dealer": "dealer",
    },
    {
        "key": "dealer2",
        "nama": "Sinta Dewi",
        "email": "dealer2@arai-parttrack.id",
        "password": DEMO_PASSWORD_DEALER,
        "role": "dealer",
        "dealer": "dealer2",
    },
    {
        "key": "dealer3",
        "nama": "Bayu Santoso",
        "email": "dealer3@arai-parttrack.id",
        "password": DEMO_PASSWORD_DEALER,
        "role": "dealer",
        "dealer": "dealer3",
    },
]

_PART_DESCRIPTIONS = {
    "Visor": "Visor pengganti dengan dudukan pinlock, sesuai model helm.",
    "Cheek Pad": "Bantalan pipi 35 mm sepasang, dapat dilepas dan dicuci.",
    "Interior Liner": "Lapisan dalam lengkap dengan busa dan jaring napas.",
    "Mekanisme Visor": "Mekanisme pengunci visor sisi kiri dan kanan.",
}

# (model_helm, kategori, nama, stok, sumber_pasokan)
PART_SPECS: list[tuple[str, str, str, int, str]] = [
    # RX-7V EVO
    ("RX-7V EVO", "Visor", "Visor VAS-V Max Vision Clear RX-7V EVO", 14, "Gudang Distributor"),
    ("RX-7V EVO", "Cheek Pad", "Cheek Pad 35 mm RX-7V EVO", 5, "Gudang Distributor"),
    ("RX-7V EVO", "Interior Liner", "Interior Liner RX-7V EVO", 2, "Pabrik Jepang"),
    ("RX-7V EVO", "Mekanisme Visor", "Mekanisme Visor VAS-V RX-7V EVO", 12, "Gudang Distributor"),
    # Quantic
    ("Quantic", "Visor", "Visor VAS-V Max Vision Quantic", 9, "Gudang Distributor"),
    ("Quantic", "Cheek Pad", "Cheek Pad 35 mm Quantic", 8, "Gudang Distributor"),
    ("Quantic", "Interior Liner", "Interior Liner Quantic", 0, "Pabrik Jepang"),
    ("Quantic", "Mekanisme Visor", "Mekanisme Visor VAS-V Quantic", 5, "Gudang Distributor"),
    # Concept-XE
    ("Concept-XE", "Visor", "Visor VAS-V Concept-XE Clear", 7, "Gudang Distributor"),
    ("Concept-XE", "Cheek Pad", "Cheek Pad 35 mm Concept-XE", 0, "Gudang Distributor"),
    ("Concept-XE", "Interior Liner", "Interior Liner Concept-XE", 4, "Gudang Distributor"),
    ("Concept-XE", "Mekanisme Visor", "Mekanisme Visor VAS-V Concept-XE", 0, "Pabrik Jepang"),
    # Tour-X5
    ("Tour-X5", "Visor", "Visor VAS-A Max Vision Tour-X5", 4, "Gudang Distributor"),
    ("Tour-X5", "Cheek Pad", "Cheek Pad 35 mm Tour-X5", 2, "Pabrik Jepang"),
    ("Tour-X5", "Interior Liner", "Interior Liner Tour-X5", 0, "Pabrik Jepang"),
    ("Tour-X5", "Mekanisme Visor", "Mekanisme Visor VAS-A Tour-X5", 3, "Gudang Distributor"),
    # SZ-R EVO
    ("SZ-R EVO", "Visor", "Visor VAS-V SZ-R EVO Clear", 11, "Gudang Distributor"),
    ("SZ-R EVO", "Cheek Pad", "Cheek Pad 35 mm SZ-R EVO", 8, "Gudang Distributor"),
    ("SZ-R EVO", "Interior Liner", "Interior Liner SZ-R EVO", 7, "Gudang Distributor"),
    ("SZ-R EVO", "Mekanisme Visor", "Mekanisme Visor VAS-V SZ-R EVO", 10, "Gudang Distributor"),
    # RX-7V FIM Racing #2
    ("RX-7V FIM Racing #2", "Visor", "Visor VAS-V FIM Racing Clear", 0, "Pabrik Jepang"),
    ("RX-7V FIM Racing #2", "Cheek Pad", "Cheek Pad 35 mm RX-7V FIM", 0, "Pabrik Jepang"),
    ("RX-7V FIM Racing #2", "Interior Liner", "Interior Liner RX-7V FIM", 0, "Pabrik Jepang"),
    ("RX-7V FIM Racing #2", "Mekanisme Visor", "Mekanisme Visor VAS-V FIM", 1, "Pabrik Jepang"),
]

# Spesifikasi pesanan dummy: (dealer_key, model, kategori, qty, status, umur_hari, nama_pelanggan, special)
# special: None | "arrive_this_week" | "tiba_hari_ini"
ORDER_SPECS: list[tuple[str, str, str, int, str, float, str, str | None]] = [
    # ---------------- Dealer Jakarta (dealer) — 20 pesanan
    ("dealer", "RX-7V EVO", "Visor", 1, "Diterima", 0.2, "Rizky", None),
    ("dealer", "Quantic", "Visor", 1, "Dikirim", 4.0, "Dimas", "arrive_this_week"),
    ("dealer", "Tour-X5", "Visor", 2, "Dikirim", 4.0, "Yusuf", "arrive_this_week"),
    ("dealer", "RX-7V EVO", "Cheek Pad", 2, "Diterima", 10.0, "Andi", None),
    ("dealer", "RX-7V EVO", "Interior Liner", 3, "Diproses", 13.0, "Budi", None),
    ("dealer", "Concept-XE", "Cheek Pad", 1, "Diproses", 3.0, "Sinta", None),
    ("dealer", "Quantic", "Interior Liner", 1, "Diterima", 0.8, "Fajar", None),
    ("dealer", "RX-7V FIM Racing #2", "Mekanisme Visor", 2, "Dikirim", 14.0, "Hendra", None),
    ("dealer", "RX-7V EVO", "Mekanisme Visor", 1, "Tiba", 12.0, "Ilham", None),
    ("dealer", "SZ-R EVO", "Visor", 2, "Tiba", 14.0, "Joko", None),
    ("dealer", "Concept-XE", "Cheek Pad", 1, "Tiba", 34.0, "Kurnia", None),
    ("dealer", "Tour-X5", "Mekanisme Visor", 4, "Tiba", 35.0, "Lestari", None),
    ("dealer", "Tour-X5", "Interior Liner", 1, "Tiba", 108.0, "Mariam", None),
    ("dealer", "RX-7V FIM Racing #2", "Interior Liner", 1, "Tiba", 116.0, "Naufal", None),
    ("dealer", "Concept-XE", "Mekanisme Visor", 2, "Tiba", 110.0, "Oktavia", None),
    ("dealer", "RX-7V EVO", "Cheek Pad", 1, "Tiba", 6.0, "Pandu", "tiba_hari_ini"),
    ("dealer", "Tour-X5", "Visor", 1, "Tiba", 20.0, "Qori", None),
    ("dealer", "RX-7V EVO", "Visor", 1, "Dibatalkan", 1.5, "Reno", None),
    ("dealer", "SZ-R EVO", "Interior Liner", 2, "Dibatalkan", 4.0, "Sekar", None),
    ("dealer", "Quantic", "Mekanisme Visor", 3, "Dibatalkan", 2.2, "Tegar", None),
    # ---------------- Dealer Bandung (dealer2) — 10 pesanan
    ("dealer2", "Quantic", "Visor", 1, "Diterima", 0.6, "Maya", None),
    ("dealer2", "RX-7V FIM Racing #2", "Visor", 2, "Diproses", 2.0, "Nadia", None),
    ("dealer2", "SZ-R EVO", "Mekanisme Visor", 1, "Dikirim", 4.0, "Rangga", None),
    ("dealer2", "SZ-R EVO", "Cheek Pad", 2, "Tiba", 11.0, "Putri", None),
    ("dealer2", "RX-7V EVO", "Visor", 1, "Tiba", 13.0, "Yoga", None),
    ("dealer2", "Tour-X5", "Mekanisme Visor", 4, "Tiba", 34.0, "Laras", None),
    ("dealer2", "Tour-X5", "Interior Liner", 1, "Tiba", 106.0, "Bagas", None),
    ("dealer2", "Quantic", "Cheek Pad", 1, "Dibatalkan", 1.2, "Intan", None),
    ("dealer2", "SZ-R EVO", "Visor", 1, "Dibatalkan", 3.5, "Dimas", None),
    ("dealer2", "Tour-X5", "Visor", 2, "Tiba", 17.0, "Salsa", None),
    # ---------------- Dealer Surabaya (dealer3) — 8 pesanan
    ("dealer3", "SZ-R EVO", "Visor", 1, "Diterima", 1.1, "Bayu", None),
    ("dealer3", "Tour-X5", "Mekanisme Visor", 4, "Dikirim", 6.0, "Citra", None),
    ("dealer3", "Tour-X5", "Visor", 1, "Tiba", 15.0, "Dian", None),
    ("dealer3", "RX-7V EVO", "Mekanisme Visor", 2, "Tiba", 16.0, "Eko", None),
    ("dealer3", "Tour-X5", "Mekanisme Visor", 4, "Tiba", 32.0, "Fajar", None),
    ("dealer3", "Concept-XE", "Mekanisme Visor", 1, "Tiba", 112.0, "Gita", None),
    ("dealer3", "SZ-R EVO", "Mekanisme Visor", 1, "Dibatalkan", 2.5, "Hana", None),
    ("dealer3", "Quantic", "Visor", 2, "Tiba", 19.0, "Irfan", None),
]

_STATUS_NOTES = {
    "Diproses": "Pesanan sedang diproses distributor.",
    "Dikirim": "Pesanan dikirim ke dealer.",
    "Tiba": "Pesanan diterima dealer.",
    "Dibatalkan": "Pesanan dibatalkan sebelum dikirim.",
}


def _get_password_hash(password: str, cache: dict[str, str] | None) -> str:
    if cache is None:
        return hash_password(password)
    if password not in cache:
        cache[password] = hash_password(password)
    return cache[password]


def _wib_to_utc(local_dt: datetime) -> datetime:
    return local_dt - timedelta(hours=7)


def _seed_tracking_code(rng: random.Random, used: set[str]) -> str:
    while True:
        code = "ART-" + "".join(rng.choice(TRACKING_ALPHABET) for _ in range(8))
        if code not in used:
            used.add(code)
            return code


def _seed_parts(db: Session) -> dict[tuple[str, str], Part]:
    parts: dict[tuple[str, str], Part] = {}
    for model, kategori, nama, stok, sumber in PART_SPECS:
        part = Part(
            nama=nama,
            kategori=kategori,
            model_helm=model,
            stok_distributor=stok,
            sumber_pasokan=sumber,
            deskripsi=f"{_PART_DESCRIPTIONS[kategori]} Untuk {model}.",
        )
        db.add(part)
        parts[(model, kategori)] = part
    db.flush()
    return parts


def _placed_local_for_special(
    part: Part, qty: int, antrean: int, today_local: datetime, rng: random.Random
) -> tuple[datetime, Any, int]:
    """Tempatkan pesanan aktif agar ETA-nya jatuh di minggu berjalan."""
    from app.utils import week_bounds_wib  # lokal untuk menghindari impor melingkar

    monday, sunday = week_bounds_wib(_wib_to_utc(today_local))
    target_offset = 2 if today_local.weekday() <= 3 else 0
    target_date = today_local.date() + timedelta(days=target_offset)
    placed_date = target_date - timedelta(days=5)
    prediction = None
    for _ in range(4):
        placed_local = datetime.combine(placed_date, time(10, 0))
        prediction = eta_service.predict_for_part(
            part, qty, antrean, bulan=placed_date.month, hari_ini=placed_date
        )
        arrival = placed_date + timedelta(days=prediction.eta_hari)
        if monday <= arrival <= sunday:
            return placed_local, prediction, target_offset
        placed_date = target_date - timedelta(days=prediction.eta_hari)
    placed_local = datetime.combine(placed_date, time(10, 0))
    assert prediction is not None
    return placed_local, prediction, target_offset


def _build_logs(
    order_local: datetime,
    final_status: str,
    now_local: datetime,
    actual_local: datetime | None,
) -> list[tuple[str, datetime]]:
    """Jadwal log status relatif terhadap waktu pesan (WIB lokal)."""
    schedule: list[tuple[str, datetime]] = []
    if final_status == "Diterima":
        return schedule
    if final_status == "Dibatalkan":
        schedule.append(("Dibatalkan", order_local + timedelta(hours=4)))
    else:
        schedule.append(("Diproses", order_local + timedelta(days=1)))
        if final_status in ("Dikirim", "Tiba"):
            schedule.append(("Dikirim", order_local + timedelta(days=2)))
        if final_status == "Tiba":
            schedule.append(("Tiba", actual_local or (order_local + timedelta(days=3))))

    previous = order_local
    cleaned: list[tuple[str, datetime]] = []
    for status, target in schedule:
        moment = target
        if moment <= previous:
            moment = previous + timedelta(minutes=25)
        if moment > now_local - timedelta(minutes=5):
            moment = now_local - timedelta(minutes=5)
        if moment <= previous:
            moment = previous + timedelta(minutes=1)
        cleaned.append((status, moment))
        previous = moment
    return cleaned


def seed_database(
    db: Session,
    *,
    reset: bool = True,
    password_cache: dict[str, str] | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """Isi database dengan data dummy. ``reset=True`` menghapus & membuat ulang tabel."""
    if reset:
        bind = db.get_bind()
        Base.metadata.drop_all(bind=bind)
        Base.metadata.create_all(bind=bind)

    # Model harus siap sebelum pesanan dummy dihitung ETA-nya.
    eta_service.ensure_ready()

    now_utc = now or utcnow()
    now_local = to_wib(now_utc)

    # ---- Dealer & user
    dealers: dict[str, Dealer] = {}
    for spec in DEALER_SPECS:
        dealer = Dealer(nama=spec["nama"], negara=spec["negara"])
        db.add(dealer)
        dealers[spec["key"]] = dealer
    db.flush()

    users: dict[str, User] = {}
    for spec in USER_SPECS:
        dealer_obj = dealers.get(spec["dealer"]) if spec["dealer"] else None
        user = User(
            dealer_id=dealer_obj.id if dealer_obj else None,
            nama=spec["nama"],
            email=spec["email"],
            password_hash=_get_password_hash(spec["password"], password_cache),
            role=spec["role"],
            aktif=True,
        )
        db.add(user)
        users[spec["key"]] = user
    db.flush()

    # ---- Part
    parts = _seed_parts(db)

    # ---- Pesanan dummy
    rng = random.Random(2026)
    used_codes: set[str] = set()
    admin_user = users["admin"]
    total_logs = 0
    total_notifications = 0

    for idx, (dealer_key, model, kategori, qty, status, age_days, nickname, special) in enumerate(ORDER_SPECS):
        part = parts[(model, kategori)]
        dealer = dealers[dealer_key]
        dealer_user = users[dealer_key]

        if special == "arrive_this_week":
            # Antrean kecil agar skenario stok tersedia (ETA pendek).
            antrean = rng.randint(0, 3)
            placed_local, prediction, _ = _placed_local_for_special(part, qty, antrean, now_local, rng)
        else:
            if age_days < 1:
                placed_local = (now_local - timedelta(days=age_days)).replace(second=0, microsecond=0)
            else:
                placed_local = datetime.combine(
                    (now_local - timedelta(days=int(age_days))).date(),
                    time(hour=9 + (idx % 6), minute=(idx * 11) % 60),
                )
            seasonal_bump = 3 if placed_local.month in (11, 12) else 0
            antrean = min(24, max(0, int(rng.gauss(5 + seasonal_bump, 2.5))))
            prediction = eta_service.predict_for_part(
                part, qty, antrean, bulan=placed_local.month, hari_ini=placed_local.date()
            )

        order_utc = _wib_to_utc(placed_local)
        actual_local: datetime | None = None
        if status == "Tiba":
            if special == "tiba_hari_ini":
                actual_local = now_local - timedelta(minutes=30)
            else:
                eta_days = prediction.eta_hari
                on_time = rng.random() < 0.72
                if on_time:
                    actual_days = max(2, eta_days - rng.randint(0, min(2, eta_days - 1)))
                else:
                    actual_days = eta_days + rng.randint(1, 4)
                actual_local = placed_local + timedelta(days=actual_days, hours=rng.randint(0, 2))
                latest = now_local - timedelta(hours=1)
                if actual_local > latest:
                    actual_local = latest
                if actual_local <= placed_local:
                    actual_local = placed_local + timedelta(hours=2)
        elif special == "tiba_hari_ini":
            # Tidak dipakai untuk status non-Tiba, tetapi jaga konsistensi.
            actual_local = None

        order = Order(
            dealer_id=dealer.id,
            kode_lacak=_seed_tracking_code(rng, used_codes),
            status=status,
            nama_pelanggan=nickname,
            tgl_pesan=order_utc,
            tgl_tiba=_wib_to_utc(actual_local) if actual_local is not None and status == "Tiba" else None,
            eta_hari=prediction.eta_hari,
            eta_min=prediction.eta_min,
            eta_max=prediction.eta_max,
            eta_tanggal=prediction.eta_tanggal,
            eta_metode=prediction.eta_metode,
            sumber_pasokan=prediction.sumber_pasokan,
            is_backorder=prediction.is_backorder,
            stok_saat_pesan=max(0, part.stok_distributor),
            antrean_saat_pesan=antrean,
            bulan_pesan=placed_local.month,
        )
        order.items.append(OrderItem(part_id=part.id, qty=qty))
        order.status_logs.append(
            StatusLog(
                status="Diterima",
                catatan="Pesanan dibuat dan ETA dihitung.",
                waktu=order_utc,
                user_id=dealer_user.id,
            )
        )
        db.add(order)
        db.flush()
        total_logs += 1

        span = (
            f"rentang {prediction.eta_min}–{prediction.eta_max} hari"
            if prediction.eta_min is not None and prediction.eta_max is not None
            else "rentang tidak tersedia"
        )
        initial_unread = (now_local - placed_local) < timedelta(days=1)
        db.add(
            Notification(
                user_id=dealer_user.id,
                order_id=order.id,
                pesan=(
                    f"Pesanan {order.kode_lacak} dibuat dengan status Diterima. "
                    f"ETA {prediction.eta_hari} hari ({span}), perkiraan tiba "
                    f"{format_date_id(prediction.eta_tanggal)}."
                ),
                dibaca=not initial_unread,
                waktu=order_utc,
            )
        )
        total_notifications += 1

        for log_status, log_local in _build_logs(placed_local, status, now_local, actual_local):
            log_utc = _wib_to_utc(log_local)
            actor_id = dealer_user.id if log_status == "Dibatalkan" and rng.random() < 0.5 else admin_user.id
            order.status_logs.append(
                StatusLog(
                    status=log_status,
                    catatan=_STATUS_NOTES.get(log_status),
                    waktu=log_utc,
                    user_id=actor_id,
                )
            )
            total_logs += 1
            if log_status == "Dibatalkan":
                message = f"Pesanan {order.kode_lacak} dibatalkan sebelum dikirim."
            elif log_status == "Tiba":
                message = f"Pesanan {order.kode_lacak} telah tiba di dealer."
            else:
                message = f"Status pesanan {order.kode_lacak} diperbarui: {log_status}."
            unread = (now_local - log_local) < timedelta(hours=36)
            db.add(
                Notification(
                    user_id=dealer_user.id,
                    order_id=order.id,
                    pesan=message,
                    dibaca=not unread,
                    waktu=log_utc,
                )
            )
            total_notifications += 1

    db.commit()

    summary = {
        "dealers": len(dealers),
        "users": len(users),
        "parts": len(parts),
        "orders": len(ORDER_SPECS),
        "status_logs": total_logs,
        "notifications": total_notifications,
    }
    logger.info("Seed selesai: %s", summary)
    return summary


def reset_and_seed(now: datetime | None = None) -> dict[str, int]:
    """Hapus seluruh tabel, buat ulang, dan isi data dummy (CLI `python -m app.seed`)."""
    eta_service.ensure_ready()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        return seed_database(db, reset=False, now=now)


def ensure_ready_for_app() -> None:
    """Startup: pastikan model siap dan DB berisi data dummy bila masih kosong."""
    from app.config import settings

    eta_service.ensure_ready()
    if not settings.auto_seed:
        return
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user_count = int(db.scalar(select(func.count(User.id))) or 0)
        if user_count == 0:
            logger.info("Database kosong—mengisi data dummy awal.")
            seed_database(db, reset=False)


def demo_accounts() -> list[dict[str, str]]:
    return [
        {"role": "Admin distributor", "email": "admin@arai-parttrack.id", "password": DEMO_PASSWORD_ADMIN},
        {"role": "Dealer Jakarta", "email": "dealer@arai-parttrack.id", "password": DEMO_PASSWORD_DEALER},
        {"role": "Dealer Bandung", "email": "dealer2@arai-parttrack.id", "password": DEMO_PASSWORD_DEALER},
        {"role": "Dealer Surabaya", "email": "dealer3@arai-parttrack.id", "password": DEMO_PASSWORD_DEALER},
    ]


# Petakan status aktif untuk validasi cepat saat pengembangan.
assert set(ACTIVE_STATUSES) <= {"Diterima", "Diproses", "Dikirim"}
assert set(CATEGORIES) == {"Visor", "Cheek Pad", "Interior Liner", "Mekanisme Visor"}
assert set(SOURCES) == {"Gudang Distributor", "Pabrik Jepang"}
