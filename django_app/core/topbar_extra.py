"""Topbar: griglia «Moduli», tendina «Preferiti», colonne «Dentro <voce>» delle tendine.

Tutto nasce da ``topbar_groups``, già filtrato per permessi: qui non si aggiunge nessuna voce che
la persona non veda già. I calcoli che fanno query sono pigri e partono solo se la topbar viene
disegnata, non a ogni frammento HTMX.

I preferiti sono quelli della home (``UserUiPreference.home_prefs``). Un modulo presente nel
catalogo della home usa il suo id, così la stella è la stessa nei due posti; le altre voci usano
``nav:<codice>``, che la home ignora.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from urllib.parse import urlsplit

from django.urls import NoReverseMatch, reverse
from django.utils.functional import SimpleLazyObject

logger = logging.getLogger(__name__)

# Descrizioni (``NavigationItem.description``) e scorciatoie «Dentro <voce>»
# (``NavigationItem.scorciatoie``) si gestiscono da «Menu del portale»
# (``admin_portale.views.menu_portale``): qui si leggono e si filtrano per permessi.
CODICE_ICONA = "suggestion-corner"
MAX_SCORCIATOIE = 8


def href_scorciatoia(s) -> str:
    """Indirizzo di una scorciatoia ``{label, route_name|url_path}``; vuoto se non risolvibile."""
    if not isinstance(s, dict):
        return ""
    route = str(s.get("route_name") or "").strip()
    if route:
        try:
            return reverse(route)
        except NoReverseMatch:
            return ""
    url = str(s.get("url_path") or "").strip()
    return url if url.startswith("/") and not url.startswith("//") else ""


@lru_cache(maxsize=1)
def _id_modulo_per_percorso() -> dict[str, str]:
    from dashboard.views_home_portale import _MODULE_CATALOG

    out: dict[str, str] = {}
    for spec in _MODULE_CATALOG:
        if spec.get("url_name") in (None, "", "#"):
            continue
        try:
            out.setdefault(reverse(spec["url_name"]), spec["id"])
        except NoReverseMatch:
            continue
    return out


def id_preferito(item) -> str:
    percorso = urlsplit(getattr(item, "href", "") or "").path
    return _id_modulo_per_percorso().get(percorso) or f"nav:{item.codice}"[:40]


def _preferiti_salvati(user) -> list[str]:
    from core.models import UserUiPreference
    from dashboard.views_home_portale import _pulisci_home_prefs

    riga = UserUiPreference.objects.filter(user=user).values_list("home_prefs", flat=True).first()
    return _pulisci_home_prefs(riga or {})["preferiti"]


def _scorciatoie_visibili(request, item) -> list[dict]:
    """Scorciatoie di una voce: solo le pagine che la persona può aprire."""
    from anagrafica.subnav_gates import section_gate_allows
    from core.middleware import acl_allows_path

    voci = []
    for s in list(getattr(item, "scorciatoie", ()) or ())[:MAX_SCORCIATOIE]:
        label = str((s or {}).get("label") or "").strip() if isinstance(s, dict) else ""
        url = href_scorciatoia(s)
        if not label or not url:
            continue
        try:
            if acl_allows_path(url, django_user=request.user, legacy_user=getattr(request, "legacy_user", None),
                               request=None) and section_gate_allows(request, url):
                voci.append({"label": label, "href": url})
        except Exception:
            logger.warning("Topbar: scorciatoia %s non verificata", url, exc_info=True)
    return voci


def _colonne_dentro(request, items) -> list[dict]:
    colonne = []
    for item in items:
        voci = _scorciatoie_visibili(request, item)
        if voci:
            colonne.append({"titolo": f"Dentro {item.label}", "voci": voci})
    return colonne


def _griglia(request, gruppi: list[dict]) -> dict:
    try:
        salvati = _preferiti_salvati(request.user)
    except Exception:
        logger.warning("Topbar: preferiti non disponibili", exc_info=True)
        salvati = []
    per_id: dict[str, dict] = {}

    def voce(item) -> dict:
        v = {"label": item.label, "href": item.href, "active": item.active, "star": id_preferito(item),
             "new_tab": bool(getattr(item, "new_tab", False))}
        v["preferito"] = v["star"] in salvati
        per_id.setdefault(v["star"], v)
        return v

    aree, dirette = [], []
    for grp in gruppi:
        if grp["type"] == "category":
            aree.append({"label": grp["label"], "icon": grp.get("icon") or "", "voci": [voce(i) for i in grp["items"]]})
        elif not grp.get("is_home") and not getattr(grp["item"], "coming", False):
            dirette.append(voce(grp["item"]))
    return {"aree": aree, "dirette": dirette, "preferiti": [per_id[i] for i in salvati if i in per_id]}


def arricchisci_topbar(request, result: dict) -> None:
    gruppi = result.get("topbar_groups") or []
    if not gruppi:
        return
    for grp in gruppi:
        if grp["type"] == "category":
            con_scorciatoie = [i for i in grp["items"] if getattr(i, "scorciatoie", None)]
            if con_scorciatoie:
                grp["dentro"] = SimpleLazyObject(lambda items=con_scorciatoie: _colonne_dentro(request, items))
                grp["cols_totali"] = grp["cols"] + len(con_scorciatoie)
        elif grp["item"].codice == CODICE_ICONA:
            grp["in_icona"] = True
            result["topbar_icona_suggerimenti"] = grp["item"]
    griglia = SimpleLazyObject(lambda: _griglia(request, gruppi))
    result["topbar_griglia"] = griglia
    try:
        result["topbar_preferito_url"] = reverse("home_portale:index")
    except NoReverseMatch:
        result["topbar_preferito_url"] = ""
