"""Katalog model helm Arai untuk tampilan (metadata + foto produk).

Nama model di sini adalah nilai yang sah untuk kolom ``Part.model_helm`` dan
fitur kategorikal ``model_helm`` pada model AI.
"""

from __future__ import annotations

from typing import TypedDict


class HelmetModel(TypedDict):
    nama: str
    slug: str
    gambar: str
    alt: str
    tagline: str
    tipe: str
    ringkasan: str
    kode: str


HELMET_MODELS: list[HelmetModel] = [
    {
        "kode": "01",
        "nama": "RX-7V EVO",
        "slug": "rx-7v-evo",
        "gambar": "rx-7v-evo.webp",
        "alt": "Helm full-face Arai RX-7V EVO warna Gunmetal tampak tiga perempat depan",
        "tagline": "Flagman balap. Standar baru.",
        "tipe": "Full-face racing",
        "ringkasan": "Cangkang PB-SNC2, ventilasi FFS, dan visor VAS-V untuk performa lintasan.",
    },
    {
        "kode": "02",
        "nama": "Quantic",
        "slug": "quantic",
        "gambar": "quantic.webp",
        "alt": "Helm full-face Arai Quantic warna Frost Gunmetal tampak tiga perempat depan",
        "tagline": "Nyaman untuk perjalanan jauh.",
        "tipe": "Full-face touring",
        "ringkasan": "Kenyamanan jarak jauh dengan 13 port ventilasi dan interior brushed nylon.",
    },
    {
        "kode": "03",
        "nama": "Concept-XE",
        "slug": "concept-xe",
        "gambar": "concept-xe.webp",
        "alt": "Dua helm Arai Concept-XE warna hitam doff tampak depan dan belakang",
        "tagline": "Gaya retro, teknologi modern.",
        "tipe": "Full-face retro",
        "ringkasan": "Siluet klasik dengan visor VAS-V dan perlindungan standar modern.",
    },
    {
        "kode": "04",
        "nama": "Tour-X5",
        "slug": "tour-x5",
        "gambar": "tour-x5.webp",
        "alt": "Helm adventure Arai Tour-X5 warna Gunmetal dengan moncong dan visor",
        "tagline": "Petualangan tanpa batas.",
        "tipe": "Adventure",
        "ringkasan": "Helm dual-sport dengan visor panjang dan ventilasi untuk segala medan.",
    },
    {
        "kode": "05",
        "nama": "SZ-R EVO",
        "slug": "sz-r-evo",
        "gambar": "sz-r-evo.webp",
        "alt": "Dua helm open-face Arai SZ-R EVO warna hitam dengan visor panjang",
        "tagline": "Ringan untuk pemakaian harian.",
        "tipe": "Open-face / jet",
        "ringkasan": "Open-face dengan visor panjang, ringan, dan mudah dipakai sehari-hari.",
    },
    {
        "kode": "06",
        "nama": "RX-7V FIM Racing #2",
        "slug": "rx-7v-fim-racing-2",
        "gambar": "rx-7v-fim.webp",
        "alt": "Helm balap Arai RX-7V FIM Racing #2 warna putih tampak samping",
        "tagline": "Homologasi FIM FRHPhe-02.",
        "tipe": "Full-face racing",
        "ringkasan": "Helm balap homologasi FIM FRHPhe-02 dan ECE R22-06 untuk kompetisi.",
    },
]

MODEL_NAMES: tuple[str, ...] = tuple(model["nama"] for model in HELMET_MODELS)
_MODEL_MAP: dict[str, HelmetModel] = {model["nama"]: model for model in HELMET_MODELS}
FALLBACK_HELMET: HelmetModel = {
    "kode": "—",
    "nama": "Model Arai",
    "slug": "placeholder",
    "gambar": "placeholder.svg",
    "alt": "Ilustrasi siluet helm Arai",
    "tagline": "Suku cadang helm Arai.",
    "tipe": "Helm",
    "ringkasan": "Model helm Arai.",
}


def helmet_for(model_name: str | None) -> HelmetModel:
    if model_name and model_name in _MODEL_MAP:
        return _MODEL_MAP[model_name]
    fallback = dict(FALLBACK_HELMET)
    if model_name:
        fallback["nama"] = model_name
    return fallback  # type: ignore[return-value]


def helmet_image(model_name: str | None) -> str:
    return f"/static/img/helmets/{helmet_for(model_name)['gambar']}"
