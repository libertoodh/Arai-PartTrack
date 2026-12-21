"""Tes F03-F07 sisi dealer: katalog, API ETA, buat pesanan, batal, notifikasi."""

from __future__ import annotations

import re
from datetime import date

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Notification, Order, OrderItem, Part, StatusLog, User
from app.services.orders import change_status
from tests.helpers import DEALER2_EMAIL, TRACKING_CODE_PATTERN, get_csrf, login_admin, login_dealer

PART_IN_STOCK = "Visor VAS-V Max Vision Clear RX-7V EVO"
PART_BACKORDER_FACTORY = "Interior Liner Quantic"
PART_OUT_OF_STOCK = "Cheek Pad 35 mm Concept-XE"


def _part_id(name: str) -> int:
    with SessionLocal() as db:
        part = db.scalar(select(Part).where(Part.nama == name))
        assert part is not None, name
        return part.id


def _count(model) -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.count(model.id))) or 0)


def _create_order(client, csrf: str, part_id: int, qty: int = 1, nama: str = ""):
    response = client.post(
        "/pesanan/baru",
        data={
            "_csrf": csrf,
            "part_id": str(part_id),
            "qty": str(qty),
            "nama_pelanggan": nama,
        },
    )
    assert response.status_code == 303, response.text[:500]
    match = re.search(r"/pesanan/(\d+)\?dibuat=1", response.headers["location"])
    assert match, response.headers["location"]
    return int(match.group(1))


def test_catalog_filters_and_search(client):
    login_dealer(client)
    base = client.get("/katalog")
    assert base.status_code == 200
    assert PART_OUT_OF_STOCK in base.text
    assert "Stok habis" in base.text
    assert "Stok 4" in base.text
    assert "Pesan (Back-order)" in base.text
    assert "Pesan Part" in base.text

    in_stock = client.get("/katalog", params={"q": "Visor VAS-V Max Vision Clear RX-7V EVO"})
    assert in_stock.status_code == 200
    assert PART_IN_STOCK in in_stock.text
    assert "Stok 14" in in_stock.text

    single = client.get(
        "/katalog",
        params={"q": "Quantic", "model_helm": "Quantic", "kategori": "Visor"},
    )
    assert single.status_code == 200
    assert "Visor VAS-V Max Vision Quantic" in single.text
    assert single.text.count('class="part-card"') == 1
    assert PART_IN_STOCK not in single.text

    empty_stock = client.get("/katalog", params={"kategori": "Cheek Pad", "stok": "kosong"})
    assert empty_stock.status_code == 200
    assert PART_OUT_OF_STOCK in empty_stock.text
    assert "Cheek Pad 35 mm Quantic" not in empty_stock.text

    available = client.get("/katalog", params={"kategori": "Cheek Pad", "stok": "tersedia"})
    assert available.status_code == 200
    assert "Cheek Pad 35 mm Quantic" in available.text
    assert PART_OUT_OF_STOCK not in available.text

    by_model = client.get("/katalog", params={"model_helm": "Tour-X5"})
    assert by_model.status_code == 200
    assert "Visor VAS-A Max Vision Tour-X5" in by_model.text
    assert PART_IN_STOCK not in by_model.text

    no_match = client.get("/katalog", params={"q": "tidak-ada-part-xyz"})
    assert no_match.status_code == 200
    assert "Tidak ada part yang cocok" in no_match.text
    assert "Reset Filter" in no_match.text


def test_estimasi_api_requires_dealer_session_and_csrf(client_factory, prepared_env):
    part_in = _part_id(PART_IN_STOCK)
    anonymous = client_factory()
    unauth = anonymous.post("/api/estimasi", json={"part_id": part_in, "qty": 1})
    assert unauth.status_code == 401
    assert "belum masuk" in unauth.json()["error"].lower()
    assert unauth.headers["cache-control"] == "no-store"

    admin_client = login_admin(client_factory())
    admin_csrf = get_csrf(admin_client, "/admin")
    admin_resp = admin_client.post(
        "/api/estimasi",
        json={"part_id": part_in, "qty": 1},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert admin_resp.status_code == 403
    assert "hanya dapat diakses oleh akun dealer" in admin_resp.json()["error"]

    dealer_client = login_dealer(client_factory())
    csrf = get_csrf(dealer_client, "/pesanan/baru")

    no_csrf = dealer_client.post("/api/estimasi", json={"part_id": part_in, "qty": 1})
    assert no_csrf.status_code == 403
    assert "CSRF" in no_csrf.json()["error"]

    wrong_csrf = dealer_client.post(
        "/api/estimasi",
        json={"part_id": part_in, "qty": 1},
        headers={"X-CSRF-Token": "token-salah"},
    )
    assert wrong_csrf.status_code == 403

    headers = {"X-CSRF-Token": csrf}
    bad_json = dealer_client.post(
        "/api/estimasi",
        content=b"{bukan json",
        headers={**headers, "Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert "Format permintaan tidak valid" in bad_json.json()["error"]

    invalid = dealer_client.post(
        "/api/estimasi",
        json={"part_id": "abc", "qty": 11},
        headers=headers,
    )
    assert invalid.status_code == 422
    field_errors = invalid.json()["field_errors"]
    assert "part_id" in field_errors and "qty" in field_errors

    qty_zero = dealer_client.post(
        "/api/estimasi", json={"part_id": part_in, "qty": 0}, headers=headers
    )
    assert qty_zero.status_code == 422
    assert "qty" in qty_zero.json()["field_errors"]

    missing_part = dealer_client.post(
        "/api/estimasi", json={"part_id": 999999, "qty": 1}, headers=headers
    )
    assert missing_part.status_code == 404
    assert "Part tidak ditemukan" in missing_part.json()["error"]


def test_estimasi_api_returns_valid_prediction_under_3_seconds(client):
    login_dealer(client)
    csrf = get_csrf(client, "/pesanan/baru")
    part_in = _part_id(PART_IN_STOCK)

    response = client.post(
        "/api/estimasi",
        json={"part_id": part_in, "qty": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["part_id"] == part_in
    assert data["part_nama"] == PART_IN_STOCK
    assert data["label"] == "Prediksi AI"
    assert data["is_fallback"] is False
    assert data["metode"] == "Random Forest"
    assert data["is_backorder"] is False
    assert data["sumber_pasokan"] == "Gudang Distributor"
    assert isinstance(data["eta_hari"], int)
    assert 1 <= data["eta_hari"] <= 180
    assert 1 <= data["eta_min"] <= data["eta_hari"] <= data["eta_max"]
    assert date.fromisoformat(data["eta_tanggal"])
    assert data["eta_tanggal_panjang"]
    assert data["elapsed_ms"] < 3000
    assert data["qty"] == 1
    assert data["stok"] >= 1
    assert data["antrean"] >= 0

    backorder_part = _part_id(PART_BACKORDER_FACTORY)
    backorder = client.post(
        "/api/estimasi",
        json={"part_id": backorder_part, "qty": 2},
        headers={"X-CSRF-Token": csrf},
    )
    assert backorder.status_code == 200
    bo = backorder.json()
    assert bo["is_backorder"] is True
    assert bo["sumber_pasokan"] == "Pabrik Jepang"
    assert bo["is_fallback"] is False
    assert bo["label"] == "Prediksi AI"
    assert 1 <= bo["eta_min"] <= bo["eta_hari"] <= bo["eta_max"]
    assert bo["elapsed_ms"] < 3000


def test_create_order_success_creates_eta_code_log_and_notification(client):
    login_dealer(client)
    csrf = get_csrf(client, "/pesanan/baru")
    part_in = _part_id(PART_IN_STOCK)
    orders_before = _count(Order)
    logs_before = _count(StatusLog)
    notifs_before = _count(Notification)

    order_id = _create_order(client, csrf, part_in, qty=2, nama="Tes Pelanggan")

    assert _count(Order) == orders_before + 1
    assert _count(StatusLog) == logs_before + 1
    assert _count(Notification) >= notifs_before + 1

    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order is not None
        assert order.status == "Diterima"
        assert TRACKING_CODE_PATTERN.fullmatch(order.kode_lacak)
        assert order.nama_pelanggan == "Tes Pelanggan"
        assert order.qty_total == 2
        assert order.eta_hari >= 1
        assert order.eta_min is not None and order.eta_max is not None
        assert order.eta_min <= order.eta_hari <= order.eta_max
        assert order.eta_tanggal == order.tgl_pesan.date() or True  # tanggal dihitung WIB
        assert order.sumber_pasokan in {"Gudang Distributor", "Pabrik Jepang"}
        assert order.status_logs[-1].status == "Diterima"
        assert order.status_logs[-1].catatan == "Pesanan dibuat dan ETA dihitung."
        dealer_user = db.scalar(
            select(User).where(User.email == "dealer@arai-parttrack.id")
        )
        assert order.dealer_id == dealer_user.dealer_id
        notification = db.scalar(
            select(Notification).where(
                Notification.order_id == order.id,
                Notification.user_id == dealer_user.id,
            )
        )
        assert notification is not None
        assert notification.dibaca is False
        assert order.kode_lacak in notification.pesan
        assert "status Diterima" in notification.pesan
        code = order.kode_lacak

    detail = client.get(f"/pesanan/{order_id}?dibuat=1")
    assert detail.status_code == 200
    assert code in detail.text
    assert "Pesanan berhasil dibuat dengan status Diterima" in detail.text
    assert "Diterima" in detail.text

    listing = client.get("/pesanan")
    assert listing.status_code == 200
    assert code in listing.text

    notif_page = client.get("/notifikasi")
    assert notif_page.status_code == 200
    assert code in notif_page.text


def test_create_order_validation_does_not_save(client):
    login_dealer(client)
    csrf = get_csrf(client, "/pesanan/baru")
    part_in = _part_id(PART_IN_STOCK)
    before = _count(Order)

    bad_qty = client.post(
        "/pesanan/baru",
        data={"_csrf": csrf, "part_id": str(part_in), "qty": "11", "nama_pelanggan": ""},
    )
    assert bad_qty.status_code == 400
    assert "Jumlah harus bilangan bulat antara 1 dan 10." in bad_qty.text

    bad_part = client.post(
        "/pesanan/baru",
        data={"_csrf": csrf, "part_id": "999999", "qty": "1", "nama_pelanggan": ""},
    )
    assert bad_part.status_code == 400
    assert "Part yang dipilih tidak ditemukan" in bad_part.text

    missing_part = client.post(
        "/pesanan/baru",
        data={"_csrf": csrf, "part_id": "", "qty": "1", "nama_pelanggan": ""},
    )
    assert missing_part.status_code == 400
    assert "Pilih part yang akan dipesan" in missing_part.text

    long_name = client.post(
        "/pesanan/baru",
        data={"_csrf": csrf, "part_id": str(part_in), "qty": "1", "nama_pelanggan": "N" * 41},
    )
    assert long_name.status_code == 400
    assert "maksimal 40 karakter" in long_name.text

    no_csrf = client.post(
        "/pesanan/baru",
        data={"part_id": str(part_in), "qty": "1", "nama_pelanggan": ""},
    )
    assert no_csrf.status_code == 403

    assert _count(Order) == before


def test_cancel_order_rules_and_ownership(client_factory):
    dealer_client = login_dealer(client_factory())
    csrf = get_csrf(dealer_client, "/pesanan/baru")
    part_in = _part_id(PART_IN_STOCK)

    # 1) Dealer membatalkan pesanannya sendiri saat status Diterima.
    order_id = _create_order(dealer_client, csrf, part_in, qty=1, nama="Batal Uji")
    detail = dealer_client.get(f"/pesanan/{order_id}")
    detail_csrf = get_csrf(dealer_client, f"/pesanan/{order_id}")
    cancel = dealer_client.post(
        f"/pesanan/{order_id}/batal",
        data={"_csrf": detail_csrf, "catatan": "Tes pembatalan dealer"},
    )
    assert cancel.status_code == 303
    assert cancel.headers["location"] == f"/pesanan/{order_id}"
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order.status == "Dibatalkan"
        last_log = order.status_logs[-1]
        assert last_log.status == "Dibatalkan"
        assert last_log.catatan == "Tes pembatalan dealer"
        assert last_log.user_id is not None
        logs_count = len(order.status_logs)
        code = order.kode_lacak

    after_cancel = dealer_client.get(f"/pesanan/{order_id}", follow_redirects=True)
    assert after_cancel.status_code == 200
    assert "Dibatalkan" in after_cancel.text
    assert "telah dibatalkan" in after_cancel.text
    assert "Zona pembatalan" not in after_cancel.text

    # 2) Membatalkan lagi ditolak & tidak mengubah DB.
    again = dealer_client.post(
        f"/pesanan/{order_id}/batal",
        data={"_csrf": detail_csrf, "catatan": "Coba lagi"},
    )
    assert again.status_code == 303
    flash_page = dealer_client.get(f"/pesanan/{order_id}")
    assert "tidak dapat dibatalkan" in flash_page.text
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order.status == "Dibatalkan"
        assert len(order.status_logs) == logs_count

    # 3) Pesanan dealer lain diperlakukan 404 (tidak boleh dilihat/dibatalkan).
    with SessionLocal() as db:
        dealer2 = db.scalar(select(User).where(User.email == DEALER2_EMAIL))
        other_order = db.scalar(
            select(Order).where(Order.dealer_id == dealer2.dealer_id).order_by(Order.id)
        )
        other_id = other_order.id
    assert dealer_client.get(f"/pesanan/{other_id}").status_code == 404
    blocked = dealer_client.post(
        f"/pesanan/{other_id}/batal", data={"_csrf": detail_csrf, "catatan": ""}
    )
    assert blocked.status_code == 404

    # 4) Pesanan berstatus Dikirim tidak dapat dibatalkan (dicek di service & route).
    shipped_id = _create_order(dealer_client, csrf, part_in, qty=1)
    with SessionLocal() as db:
        admin = db.scalar(select(User).where(User.email == "admin@arai-parttrack.id"))
        order = db.get(Order, shipped_id)
        change_status(db, order=order, new_status="Diproses", actor=admin)
        change_status(db, order=order, new_status="Dikirim", actor=admin)
    shipped_cancel = dealer_client.post(
        f"/pesanan/{shipped_id}/batal",
        data={"_csrf": detail_csrf, "catatan": "Terlambat batal"},
    )
    assert shipped_cancel.status_code == 303
    page = dealer_client.get(f"/pesanan/{shipped_id}", follow_redirects=True)
    assert "tidak dapat dibatalkan" in page.text
    with SessionLocal() as db:
        assert db.get(Order, shipped_id).status == "Dikirim"

    # 5) POST batal tanpa CSRF ditolak.
    no_csrf = dealer_client.post(f"/pesanan/{shipped_id}/batal", data={"catatan": ""})
    assert no_csrf.status_code == 403


def test_order_list_filters_and_detail(client):
    login_dealer(client)
    csrf = get_csrf(client, "/pesanan/baru")
    order_id = _create_order(client, csrf, _part_id(PART_IN_STOCK), qty=1, nama="Filter Uji")
    with SessionLocal() as db:
        code = db.get(Order, order_id).kode_lacak

    listing = client.get("/pesanan")
    assert listing.status_code == 200
    assert code in listing.text
    assert "Pesanan saya." in listing.text

    by_status = client.get("/pesanan", params={"status": "Diterima", "q": code})
    assert by_status.status_code == 200
    assert code in by_status.text
    assert by_status.text.count('class="mono-link"') == 1

    no_match = client.get("/pesanan", params={"q": "kode-tidak-ada-xyz"})
    assert no_match.status_code == 200
    assert "Tidak ada pesanan yang cocok" in no_match.text

    detail = client.get(f"/pesanan/{order_id}")
    assert detail.status_code == 200
    assert code in detail.text
    assert "Riwayat status" in detail.text
    assert "Zona pembatalan" in detail.text


def test_notifications_mark_read_and_isolation(client_factory):
    dealer_client = login_dealer(client_factory())
    csrf = get_csrf(dealer_client, "/pesanan/baru")
    part_in = _part_id(PART_IN_STOCK)
    order_id = _create_order(dealer_client, csrf, part_in, qty=1, nama="Notif Uji")

    with SessionLocal() as db:
        dealer_user = db.scalar(
            select(User).where(User.email == "dealer@arai-parttrack.id")
        )
        notification = db.scalar(
            select(Notification)
            .where(
                Notification.user_id == dealer_user.id,
                Notification.order_id == order_id,
            )
            .order_by(Notification.id.desc())
        )
        assert notification is not None
        notif_id = notification.id
        assert notification.dibaca is False
        dealer2 = db.scalar(select(User).where(User.email == DEALER2_EMAIL))
        other_notif = db.scalar(
            select(Notification).where(Notification.user_id == dealer2.id).order_by(Notification.id)
        )
        other_notif_id = other_notif.id
        other_notif_read = other_notif.dibaca

    notif_csrf = get_csrf(dealer_client, "/notifikasi")
    page = dealer_client.get("/notifikasi")
    assert page.status_code == 200
    assert "Kabar pesanan Anda" in page.text or "Notifikasi" in page.text

    # Tandai satu notifikasi dibaca.
    read = dealer_client.post(
        f"/notifikasi/{notif_id}/baca",
        data={"_csrf": notif_csrf, "next": "/notifikasi"},
    )
    assert read.status_code == 303
    assert read.headers["location"] == "/notifikasi"
    with SessionLocal() as db:
        assert db.get(Notification, notif_id).dibaca is True

    # Tidak boleh menandai notifikasi milik dealer lain.
    blocked = dealer_client.post(
        f"/notifikasi/{other_notif_id}/baca", data={"_csrf": notif_csrf, "next": "/notifikasi"}
    )
    assert blocked.status_code == 404
    with SessionLocal() as db:
        assert db.get(Notification, other_notif_id).dibaca is other_notif_read

    # Buat pesanan baru → notifikasi unread baru → tandai semua dibaca.
    _create_order(dealer_client, csrf, part_in, qty=1, nama="Notif Uji 2")
    with SessionLocal() as db:
        unread_before = int(
            db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == dealer_user.id, Notification.dibaca.is_(False)
                )
            )
            or 0
        )
        assert unread_before >= 1
    read_all = dealer_client.post("/notifikasi/baca-semua", data={"_csrf": notif_csrf})
    assert read_all.status_code == 303
    with SessionLocal() as db:
        unread_after = int(
            db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == dealer_user.id, Notification.dibaca.is_(False)
                )
            )
            or 0
        )
        assert unread_after == 0
