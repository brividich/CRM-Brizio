"""Firma BRIZWARE (voce n. 112): piè di pagina, finestra «Informazioni», riga sotto il login.

Il marchio delle pagine operative resta NOVICROM HUB (anche il favicon). Loghi BRIZWARE in
``core/static/core/img/brizware/`` (forniti il 10/12/2026, testo già in tracciati):

* ``brizware-orizzontale-colore.svg`` — tema chiaro;
* ``brizware-orizzontale-negativo.svg`` — tema scuro;
* ``brizware-orizzontale-nero-512px.png`` — piè di pagina dei PDF (``core/pdf.py``).

Se un file manca si vede la scritta «BRIZWARE».
"""
from __future__ import annotations

from functools import lru_cache

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

register = template.Library()

MARCHIO = "BRIZWARE"
LOGHI = {"chiaro": "core/img/brizware/brizware-orizzontale-colore.svg", "scuro": "core/img/brizware/brizware-orizzontale-negativo.svg"}


@lru_cache(maxsize=None)
def logo(variante: str) -> str:
    """URL del logo («chiaro» o «scuro») se il file c'è, altrimenti stringa vuota."""
    percorso = LOGHI.get(variante)
    return static(percorso) if percorso and finders.find(percorso) else ""


@register.inclusion_tag("core/components/brizware_marchio.html")
def brizware_marchio(altezza: int = 20):
    chiaro, scuro = logo("chiaro"), logo("scuro")
    return {"marchio": MARCHIO, "logo_chiaro": chiaro, "logo_scuro": scuro or chiaro, "altezza": altezza}


@lru_cache(maxsize=1)
def _build() -> dict:
    """Commit e data del pacchetto installato (BUILD_INFO.json): cambiano solo col deploy, che riavvia."""
    try:
        from core.build_info import read_build_info

        info = read_build_info() or {}
    except Exception:  # noqa: BLE001
        info = {}
    commit = str(info.get("commit_short") or info.get("commit") or "")[:9]
    return {"commit": commit, "data": str(info.get("built_at") or "")[:10]}


@register.simple_tag
def brizware_build():
    """Per la finestra «Informazioni». Niente nomi di persone (``built_by`` resta fuori)."""
    return _build()
