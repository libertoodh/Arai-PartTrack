"""Tes kontrak UI/UX: disclaimer, CSP tanpa inline script, CSRF form, dialog native."""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Order
from tests.helpers import get_csrf, login_admin, login_dealer

APP_CSS = Path(__file__).resolve().parent.parent / "app" / "static" / "css" / "app.css"


def _assert_base_document(html: str) -> None:
    assert '<html lang="id"' in html
    assert 'name="viewport"' in html
    assert 'class="skip-link"' in html
    assert 'href="#konten"' in html


def _assert_no_inline_scripts(html: str) -> None:
    scripts = re.findall(r"<script\b([^>]*)>", html, flags=re.IGNORECASE)
    for attrs in scripts:
        assert 'src="/static/js/app.js"' in attrs, f"Script inline/CSP violation: {attrs}"
    lowered = html.lower()
    for handler in ["onclick=", "onchange=", "onsubmit=", "oninput=", "onload=", "onerror="]:
        assert handler not in lowered, f"Inline event handler ditemukan: {handler}"
    assert "unsafe-eval" not in lowered


def _assert_post_forms_have_csrf(html: str, page_hint: str) -> None:
    forms = re.findall(
        r"<form\b[^>]*\bmethod=[\"']post[\"'][^>]*>(.*?)</form>",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    assert forms, f"Tidak ada form POST pada {page_hint}"
    for form_body in forms:
        assert 'name="_csrf"' in form_body, f"Form POST tanpa _csrf pada {page_hint}"


def test_public_pages_contract(client):
    home = client.get("/")
    assert home.status_code == 200
    html = home.text
    _assert_base_document(html)
    _assert_no_inline_scripts(html)
    assert '/static/css/app.css' in html
    assert 'defer' in html
    assert "Proyek kuliah" in html
    assert "bukan jaminan" in html.lower()
    assert "bukan situs resmi Arai" in html
    assert "perkiraan" in html.lower()
    assert 'data-confirm-dialog' not in html  # tidak ada penanda debug

    track = client.get("/lacak")
    assert track.status_code == 200
    _assert_base_document(track.text)
    _assert_no_inline_scripts(track.text)
    assert "bukan jaminan" in track.text.lower()
    assert "Proyek kuliah" in track.text
    _assert_post_forms_have_csrf(track.text, "/lacak")

    login_page = client.get("/masuk")
    assert login_page.status_code == 200
    _assert_base_document(login_page.text)
    _assert_no_inline_scripts(login_page.text)
    assert "bukan jaminan" in login_page.text.lower()
    _assert_post_forms_have_csrf(login_page.text, "/masuk")


def test_dealer_shell_contract_and_forms(client):
    login_dealer(client)
    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    html = dashboard.text
    _assert_base_document(html)
    _assert_no_inline_scripts(html)
    assert 'class="app-shell"' in html
    assert 'id="nav-drawer"' in html
    assert 'class="app-sidebar"' in html
    assert 'data-dialog-open="nav-drawer"' in html
    assert 'aria-controls="nav-drawer"' in html
    assert 'data-dialog-close' in html
    assert "ETA adalah perkiraan, bukan jaminan waktu tiba." in html
    assert "Proyek kuliah UAS AI dalam Bisnis" in html
    assert "bukan situs resmi Arai" in html
    _assert_post_forms_have_csrf(html, "/dashboard")

    new_order = client.get("/pesanan/baru")
    assert new_order.status_code == 200
    _assert_post_forms_have_csrf(new_order.text, "/pesanan/baru")
    assert "data-order-form" in new_order.text
    assert "data-eta-region" in new_order.text
    assert "data-estimate-error" in new_order.text
    assert "bisa dicoba lagi" in new_order.text.lower() or "coba lagi" in new_order.text.lower()


def test_order_detail_confirm_dialog_and_cancel_markup(client):
    login_dealer(client)
    from app.models import User

    with SessionLocal() as db:
        dealer_user = db.scalar(select(User).where(User.email == "dealer@arai-parttrack.id"))
        order = db.scalar(
            select(Order).where(
                Order.dealer_id == dealer_user.dealer_id,
                Order.status.in_(["Diterima", "Diproses"]),
            )
        )
        assert order is not None
        order_id = order.id
    response = client.get(f"/pesanan/{order_id}")
    assert response.status_code == 200
    html = response.text
    _assert_no_inline_scripts(html)
    assert "data-confirm" in html
    assert 'id="confirm-dialog"' in html
    assert 'data-confirm-submit' in html
    assert 'data-dialog-close' in html and ">Batal</button>" in html
    assert "autofocus" in html
    # Dialog konfirmasi native + form menerima CSRF.
    assert 'class="confirm-dialog"' in html
    _assert_post_forms_have_csrf(html, f"/pesanan/{order_id}")


def test_admin_shell_forms_and_model_disclaimers(client_factory, prepared_env):
    admin = login_admin(client_factory())
    part_page = admin.get("/admin/part")
    assert part_page.status_code == 200
    html = part_page.text
    _assert_base_document(html)
    _assert_no_inline_scripts(html)
    assert 'class="app-shell"' in html
    assert "data-confirm" in html
    _assert_post_forms_have_csrf(html, "/admin/part")
    assert "Proyek kuliah" in html and "bukan jaminan" in html.lower()

    model_page = admin.get("/admin/model")
    assert model_page.status_code == 200
    _assert_no_inline_scripts(model_page.text)
    assert "bukan prediksi AI" in model_page.text
    assert "Data sintetis" in model_page.text
    _assert_post_forms_have_csrf(model_page.text, "/admin/model")

    reports_page = admin.get("/admin/laporan")
    assert reports_page.status_code == 200
    assert "Proyek kuliah" in reports_page.text
    assert "bukan jaminan" in reports_page.text.lower()


def test_css_design_tokens_and_reduced_motion_present():
    css = APP_CSS.read_text(encoding="utf-8")
    assert "--paper:" in css and "--ink:" in css and "--accent:" in css
    assert "--radius:" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert ".table-wrap" in css and "overflow-x: auto" in css
    assert ".app-sidebar" in css and ".kpi-card" in css
    assert ".donut" in css and ".gauge" in css
    assert "focus-visible" in css
    # Palet Pit-Wall: satu aksen merah, tanpa gradien ungu/biru.
    assert "--accent:" in css
    assert "#d1132f" in css.lower()
    low = css.lower()
    assert "linear-gradient" not in low or "purple" not in low
    assert "purple" not in low and "#8b5cf6" not in low
