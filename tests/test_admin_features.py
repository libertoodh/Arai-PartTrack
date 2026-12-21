"""Tes F02, F06, F09, F10 sisi admin: CRUD part, status, laporan/CSV, model."""

from __future__ import annotations

import csv
import io
import re

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Notification, Order, OrderItem, Part, StatusLog, User
from app.routes import admin as admin_routes
from app.services.orders import create_order
from tests.helpers import (
    ADMIN_EMAIL,
    get_csrf,
    login_admin,
)

UNIQUE_NAME = "Part Uji Otomatis 9F3K"


def _part_by_identity(db, nama: str) -> Part | None:
    return db.scalar(select(Part).where(Part.nama == nama))


def _order_count() -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.count(Order.id))) or 0)


def _make_fresh_order() -> tuple[int, str, int]:
    """Buat pesanan baru lewat service dan kembalikan (id, kode, dealer_user_id)."""
    with SessionLocal() as db:
        dealer_user = db.scalar(select(User).where(User.email == "dealer@arai-parttrack.id"))
        admin_user = db.scalar(select(User).where(User.email == ADMIN_EMAIL))
        part = db.scalar(select(Part).where(Part.nama == "Visor VAS-V Max Vision Clear RX-7V EVO"))
        order = create_order(
            db,
            dealer_id=dealer_user.dealer_id,
            user_id=dealer_user.id,
            part=part,
            qty=1,
            nama_pelanggan="Pesanan Admin Uji",
        )
        return order.id, order.kode_lacak, dealer_user.id


def test_admin_dashboard_and_pages_render(client):
    login_admin(client)
    dashboard = client.get("/admin")
    assert dashboard.status_code == 200
    for text in [
        "Ringkasan operasi distributor",
        "Pesanan aktif",
        "Back-order aktif",
        "Kinerja prediksi",
        "MAE model",
        "/admin/part",
        "/admin/pesanan",
        "/admin/laporan",
        "/admin/model",
    ]:
        assert text in dashboard.text, text

    for path in ["/admin/part", "/admin/pesanan", "/admin/laporan", "/admin/model"]:
        response = client.get(path)
        assert response.status_code == 200, path


def test_part_crud_search_validation_and_used_delete(client, prepared_env):
    login_admin(client)
    csrf = get_csrf(client, "/admin/part/baru")

    listing = client.get("/admin/part")
    assert listing.status_code == 200
    assert "Kelola part." in listing.text
    assert "Cheek Pad 35 mm Concept-XE" in listing.text  # urutan pertama halaman 1
    in_stock = client.get("/admin/part", params={"q": "Visor VAS-V Max Vision Clear RX-7V EVO"})
    assert in_stock.status_code == 200
    assert "Visor VAS-V Max Vision Clear RX-7V EVO" in in_stock.text

    search = client.get(
        "/admin/part",
        params={"q": "Quantic", "model_helm": "Quantic", "kategori": "Visor"},
    )
    assert search.status_code == 200
    assert "Visor VAS-V Max Vision Quantic" in search.text
    assert "Visor VAS-V Max Vision Clear RX-7V EVO" not in search.text
    assert search.text.count('href="/admin/part/') >= 1  # tautan ubah

    # Bersihkan sisa nama uji bila ada.
    with SessionLocal() as db:
        old = _part_by_identity(db, UNIQUE_NAME)
        if old is not None:
            db.delete(old)
            db.commit()

    # ---- Tambah part valid
    created = client.post(
        "/admin/part/baru",
        data={
            "_csrf": csrf,
            "nama": UNIQUE_NAME,
            "kategori": "Cheek Pad",
            "model_helm": "RX-7V EVO",
            "stok_distributor": "5",
            "sumber_pasokan": "Gudang Distributor",
            "deskripsi": "Part untuk pengujian CRUD.",
        },
    )
    assert created.status_code == 303
    assert created.headers["location"] == "/admin/part"
    with SessionLocal() as db:
        part = _part_by_identity(db, UNIQUE_NAME)
        assert part is not None
        part_id = part.id
        assert part.stok_distributor == 5
        assert part.kategori == "Cheek Pad"

    found = client.get("/admin/part", params={"q": UNIQUE_NAME})
    assert found.status_code == 200
    assert UNIQUE_NAME in found.text

    # ---- Duplikat identitas (case-insensitive) ditolak
    duplicate = client.post(
        "/admin/part/baru",
        data={
            "_csrf": csrf,
            "nama": UNIQUE_NAME.lower(),
            "kategori": "Cheek Pad",
            "model_helm": "RX-7V EVO",
            "stok_distributor": "1",
            "sumber_pasokan": "Gudang Distributor",
            "deskripsi": "",
        },
    )
    assert duplicate.status_code == 400
    assert "sudah terdaftar" in duplicate.text

    # ---- Validasi field
    invalid = client.post(
        "/admin/part/baru",
        data={
            "_csrf": csrf,
            "nama": "",
            "kategori": "Kategori Aneh",
            "model_helm": "Model Aneh",
            "stok_distributor": "10000",
            "sumber_pasokan": "Sumber Aneh",
            "deskripsi": "x" * 501,
        },
    )
    assert invalid.status_code == 400
    for message in [
        "Nama part wajib diisi",
        "Pilih kategori yang tersedia",
        "Pilih model helm yang tersedia",
        "Stok harus bilangan bulat antara 0 dan 9.999",
        "Pilih sumber pasokan yang tersedia",
        "Deskripsi maksimal 500 karakter",
    ]:
        assert message in invalid.text, message

    # ---- Ubah part
    edit_page = client.get(f"/admin/part/{part_id}/ubah")
    assert edit_page.status_code == 200
    assert UNIQUE_NAME in edit_page.text
    edit_csrf = get_csrf(client, f"/admin/part/{part_id}/ubah")
    updated = client.post(
        f"/admin/part/{part_id}/ubah",
        data={
            "_csrf": edit_csrf,
            "nama": UNIQUE_NAME + " Revisi",
            "kategori": "Visor",
            "model_helm": "Quantic",
            "stok_distributor": "7",
            "sumber_pasokan": "Pabrik Jepang",
            "deskripsi": "Sudah diperbarui.",
        },
    )
    assert updated.status_code == 303
    with SessionLocal() as db:
        part = db.get(Part, part_id)
        assert part.nama == UNIQUE_NAME + " Revisi"
        assert part.kategori == "Visor"
        assert part.model_helm == "Quantic"
        assert part.stok_distributor == 7
        assert part.sumber_pasokan == "Pabrik Jepang"
        assert part.deskripsi == "Sudah diperbarui."

    # Edit ke identitas part lain ditolak.
    with SessionLocal() as db:
        existing = _part_by_identity(db, "Visor VAS-V Max Vision Clear RX-7V EVO")
    conflict = client.post(
        f"/admin/part/{part_id}/ubah",
        data={
            "_csrf": edit_csrf,
            "nama": existing.nama,
            "kategori": existing.kategori,
            "model_helm": existing.model_helm,
            "stok_distributor": "1",
            "sumber_pasokan": "Gudang Distributor",
            "deskripsi": "",
        },
    )
    assert conflict.status_code == 400
    assert "sudah terdaftar" in conflict.text

    # ---- Hapus part tak terpakai berhasil
    delete_csrf = get_csrf(client, "/admin/part")
    deleted = client.post(f"/admin/part/{part_id}/hapus", data={"_csrf": delete_csrf})
    assert deleted.status_code == 303
    with SessionLocal() as db:
        assert db.get(Part, part_id) is None

    # ---- Hapus part yang dipakai pesanan ditolak
    with SessionLocal() as db:
        used_part_id = db.scalar(select(OrderItem.part_id).limit(1))
        used_part = db.get(Part, used_part_id)
        used_name = used_part.nama
    refused = client.post(f"/admin/part/{used_part_id}/hapus", data={"_csrf": delete_csrf})
    assert refused.status_code == 303
    flash_page = client.get("/admin/part", params={"q": used_name}, follow_redirects=True)
    assert "tidak dapat dihapus" in flash_page.text
    with SessionLocal() as db:
        assert db.get(Part, used_part_id) is not None

    # Hapus tanpa CSRF → 403.
    no_csrf = client.post(f"/admin/part/{used_part_id}/hapus", data={})
    assert no_csrf.status_code == 403


def test_admin_orders_filters_and_detail(client):
    login_admin(client)
    with SessionLocal() as db:
        diterima = db.scalar(
            select(Order).where(Order.status == "Diterima").order_by(Order.id)
        )
        tiba = db.scalar(select(Order).where(Order.status == "Tiba").order_by(Order.id))
        backorder = db.scalar(
            select(Order).where(Order.is_backorder.is_(True)).order_by(Order.id)
        )
        diterima_code = diterima.kode_lacak
        tiba_code = tiba.kode_lacak
        backorder_code = backorder.kode_lacak
        order_id = diterima.id

    page = client.get("/admin/pesanan")
    assert page.status_code == 200
    assert "Kelola pesanan." in page.text

    filtered = client.get("/admin/pesanan", params={"status": "Diterima"})
    assert filtered.status_code == 200
    assert diterima_code in filtered.text
    assert tiba_code not in filtered.text

    by_backorder = client.get("/admin/pesanan", params={"backorder": "ya"})
    assert by_backorder.status_code == 200
    assert backorder_code in by_backorder.text

    by_query = client.get("/admin/pesanan", params={"q": "Bandung"})
    assert by_query.status_code == 200
    assert "Bandung" in by_query.text

    detail = client.get(f"/admin/pesanan/{order_id}")
    assert detail.status_code == 200
    assert diterima_code in detail.text
    assert "Status &amp; ETA" in detail.text or "Status & ETA" in detail.text
    assert "Riwayat status" in detail.text


def test_admin_status_flow_rules_notifications_and_eta(client):
    login_admin(client)
    order_id, code, dealer_user_id = _make_fresh_order()
    detail_url = f"/admin/pesanan/{order_id}"
    csrf = get_csrf(client, detail_url)

    def notification_count() -> int:
        with SessionLocal() as db:
            return int(
                db.scalar(
                    select(func.count(Notification.id)).where(
                        Notification.user_id == dealer_user_id,
                        Notification.order_id == order_id,
                    )
                )
                or 0
            )

    def get_status() -> str:
        with SessionLocal() as db:
            return db.get(Order, order_id).status

    def log_count() -> int:
        with SessionLocal() as db:
            return int(
                db.scalar(
                    select(func.count(StatusLog.id)).where(StatusLog.order_id == order_id)
                )
                or 0
            )

    notif_before = notification_count()
    logs_before = log_count()

    # Transisi tidak sah: Diterima → Dikirim langsung.
    bad = client.post(
        detail_url + "/status",
        data={"_csrf": csrf, "status": "Dikirim", "catatan": "Lompat status"},
    )
    assert bad.status_code == 303
    assert get_status() == "Diterima"
    assert log_count() == logs_before
    flash = client.get(detail_url)
    assert "Transisi status tidak sah" in flash.text

    # Status tidak dikenal.
    unknown = client.post(
        detail_url + "/status", data={"_csrf": csrf, "status": "Selesai", "catatan": ""}
    )
    assert unknown.status_code == 303
    assert get_status() == "Diterima"
    assert "tidak dikenal" in client.get(detail_url).text

    # Alur sah: Diterima → Diproses → Dikirim → Tiba, masing-masing +log & +notifikasi.
    for new_status, expected_fragment in [
        ("Diproses", "diperbarui: Diproses"),
        ("Dikirim", "diperbarui: Dikirim"),
    ]:
        response = client.post(
            detail_url + "/status",
            data={"_csrf": csrf, "status": new_status, "catatan": ""},
        )
        assert response.status_code == 303
        assert get_status() == new_status
        assert notification_count() == notif_before + (1 if new_status == "Diproses" else 2)
        with SessionLocal() as db:
            last_notif = db.scalar(
                select(Notification)
                .where(Notification.order_id == order_id)
                .order_by(Notification.id.desc())
            )
            assert expected_fragment in last_notif.pesan

    # Dikirim tidak dapat dibatalkan.
    logs_shipped = log_count()
    notifs_shipped = notification_count()
    cancel = client.post(
        detail_url + "/status",
        data={"_csrf": csrf, "status": "Dibatalkan", "catatan": "Coba batal"},
    )
    assert cancel.status_code == 303
    assert get_status() == "Dikirim"
    assert log_count() == logs_shipped
    assert notification_count() == notifs_shipped
    assert "tidak dapat dibatalkan" in client.get(detail_url).text

    # Dikirim → Tiba.
    arrived = client.post(
        detail_url + "/status",
        data={"_csrf": csrf, "status": "Tiba", "catatan": ""},
    )
    assert arrived.status_code == 303
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order.status == "Tiba"
        assert order.tgl_tiba is not None
        statuses = [log.status for log in order.status_logs]
        assert statuses == ["Diterima", "Diproses", "Dikirim", "Tiba"]
        assert order.status_logs[-1].catatan == "Pesanan diterima dealer."
    assert notification_count() == notif_before + 3
    with SessionLocal() as db:
        last_notif = db.scalar(
            select(Notification)
            .where(Notification.order_id == order_id)
            .order_by(Notification.id.desc())
        )
        assert f"Pesanan {code} telah tiba di dealer." == last_notif.pesan

    # Pesanan final tidak bisa diubah.
    final = client.post(
        detail_url + "/status", data={"_csrf": csrf, "status": "Diproses", "catatan": ""}
    )
    assert final.status_code == 303
    assert get_status() == "Tiba"
    assert "sudah final" in client.get(detail_url).text

    # ETA tidak dapat diperbarui untuk pesanan Tiba.
    eta_done = client.post(detail_url + "/eta", data={"_csrf": csrf})
    assert eta_done.status_code == 303
    assert "ETA tidak dapat diperbarui" in client.get(detail_url).text
    with SessionLocal() as db:
        assert db.get(Order, order_id).eta_diperbarui is None

    # ETA dapat diperbarui untuk pesanan aktif dan memberi notifikasi.
    active_id, _, active_dealer_user = _make_fresh_order()
    active_url = f"/admin/pesanan/{active_id}"
    active_csrf = get_csrf(client, active_url)
    with SessionLocal() as db:
        before_notif = int(
            db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == active_dealer_user,
                    Notification.order_id == active_id,
                )
            )
            or 0
        )
    eta_update = client.post(active_url + "/eta", data={"_csrf": active_csrf})
    assert eta_update.status_code == 303
    with SessionLocal() as db:
        order = db.get(Order, active_id)
        assert order.eta_diperbarui is not None
        after_notif = int(
            db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == active_dealer_user,
                    Notification.order_id == active_id,
                )
            )
            or 0
        )
        assert after_notif == before_notif + 1
        latest = db.scalar(
            select(Notification)
            .where(Notification.order_id == active_id)
            .order_by(Notification.id.desc())
        )
        assert "ditinjau ulang" in latest.pesan or "diperbarui" in latest.pesan

    eta_flash = client.get(active_url)
    assert "ETA pesanan" in eta_flash.text

    # POST status tanpa CSRF ditolak.
    no_csrf = client.post(detail_url + "/status", data={"status": "Diproses"})
    assert no_csrf.status_code == 403


def test_reports_page_and_csv_export(client, prepared_env):
    login_admin(client)
    reports = client.get("/admin/laporan")
    assert reports.status_code == 200
    for text in [
        "Laporan &amp; KPI",
        "Pesanan aktif",
        "Back-order aktif",
        "Rata-rata ETA",
        "Ketepatan ETA",
        "Pesanan basi",
        "Unduh CSV",
        "/admin/laporan.csv",
    ]:
        assert text in reports.text, text

    csv_response = client.get("/admin/laporan.csv")
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    disposition = csv_response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert re.search(r'filename="laporan_arai_parttrack_\d{8}\.csv"', disposition)
    assert csv_response.headers["cache-control"] == "no-store"

    rows = list(csv.reader(io.StringIO(csv_response.text)))
    assert rows[0][0] == "kode_lacak"
    assert "dealer" in rows[0] and "ketepatan_eta" in rows[0] and "metode_eta" in rows[0]
    assert len(rows) - 1 == _order_count()
    with SessionLocal() as db:
        any_code = db.scalar(select(Order.kode_lacak).order_by(Order.id))
    codes = {row[0] for row in rows[1:]}
    assert any_code in codes
    assert "Traceback" not in csv_response.text


def test_model_page_and_retrain_wiring(client, monkeypatch):
    login_admin(client)
    model_page = client.get("/admin/model")
    assert model_page.status_code == 200
    for text in [
        "Random Forest vs baseline median",
        "MAE Random Forest",
        "MAE baseline",
        "Penurunan MAE",
        "Galat",
        "Latih Ulang Model",
        "bukan prediksi AI",
    ]:
        assert text in model_page.text or text in model_page.text.replace("&amp;", "&"), text

    # POST tanpa CSRF ditolak.
    no_csrf = client.post("/admin/model/latih-ulang", data={})
    assert no_csrf.status_code == 403

    called = {"count": 0}

    def fake_train(model_dir=None):
        called["count"] += 1
        return {
            "mae_model": 1.234,
            "mae_baseline": 5.678,
            "mae_improvement_pct": 78.26,
        }

    monkeypatch.setattr(admin_routes, "train_and_evaluate", fake_train)
    csrf = get_csrf(client, "/admin/model")
    response = client.post("/admin/model/latih-ulang", data={"_csrf": csrf})
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/model"
    assert called["count"] == 1
    page_after = client.get("/admin/model")
    assert page_after.status_code == 200
    assert "Model berhasil dilatih ulang" in page_after.text
    assert "1.234" in page_after.text and "5.678" in page_after.text
    assert "78.26%" in page_after.text

    # Dealer tidak boleh memicu latih ulang.
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.helpers import login_dealer

    dealer_client = login_dealer(TestClient(app, follow_redirects=False))
    dealer_csrf = get_csrf(dealer_client, "/dashboard")
    blocked = dealer_client.post("/admin/model/latih-ulang", data={"_csrf": dealer_csrf})
    assert blocked.status_code == 403
    assert called["count"] == 1
    dealer_client.close()


def test_invalid_transition_does_not_change_db(prepared_env):
    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.email == ADMIN_EMAIL))
        dealer_user = db.scalar(select(User).where(User.email == "dealer@arai-parttrack.id"))
        part = db.scalar(select(Part).where(Part.nama == "Visor VAS-V Max Vision Clear RX-7V EVO"))
        order = create_order(
            db,
            dealer_id=dealer_user.dealer_id,
            user_id=dealer_user.id,
            part=part,
            qty=1,
        )
        order_id = order.id
        logs_before = len(order.status_logs)
        notif_before = int(
            db.scalar(
                select(func.count(Notification.id)).where(Notification.order_id == order_id)
            )
            or 0
        )

    from app.services.orders import OrderRuleError, change_status

    with SessionLocal() as db:
        order = db.get(Order, order_id)
        actor = db.get(User, admin_user.id)
        try:
            change_status(db, order=order, new_status="Tiba", actor=actor)
            raise AssertionError("Transisi Diterima → Tiba seharusnya ditolak.")
        except OrderRuleError as exc:
            assert "Transisi status tidak sah" in str(exc)
        db.rollback()

    with SessionLocal() as db:
        order = db.get(Order, order_id)
        assert order.status == "Diterima"
        assert len(order.status_logs) == logs_before
        assert (
            int(
                db.scalar(
                    select(func.count(Notification.id)).where(
                        Notification.order_id == order_id
                    )
                )
                or 0
            )
            == notif_before
        )
