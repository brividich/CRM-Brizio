"""Azioni rapide della home: catalogo, liste predefinite e scelte personali.

Una voce ha una chiave stabile:

- ``a:<code>`` azione del catalogo ``_AZIONI_RAPIDE`` (es. «Segnala anomalia»);
- ``m:<id>`` voce del menu in alto (apre il modulo): id del catalogo ``_MODULE_CATALOG``
  se la voce porta a un suo modulo, altrimenti ``nav:<codice>``. I moduli del catalogo
  che non sono nel menu non si propongono più, ma una scelta già fatta continua a valere.

Da dove arriva la lista di una persona, in ordine di precedenza:

1. la sua lista personale (``UserUiPreference.home_prefs["azioni"]``), scelta da
   lei in «⚙ Personalizza» o impostata da un amministratore;
2. la lista predefinita del suo ruolo legacy (``SiteConfig`` ``home_azioni_ruolo_<id>``);
3. la lista predefinita per tutti (``SiteConfig`` ``home_azioni_predefinite``);
4. lo standard del portale: le prime ``HOME_AZIONI_MAX`` azioni del catalogo.

Il server filtra SEMPRE per permessi al momento di mostrare la home: una voce
che la persona non può aprire non compare, qualunque lista la contenga.
"""
from __future__ import annotations

import json
import logging

from core.models import SiteConfig

logger = logging.getLogger(__name__)

CHIAVE_PREDEFINITE = "home_azioni_predefinite"
CHIAVE_RUOLO = "home_azioni_ruolo_{}"
AZIONI_MAX = 12

FONTE_UTENTE = "utente"
FONTE_ADMIN = "admin"

FONTI_LABEL = {
    "utente": "Scelte da te",
    "admin": "Impostate dall'amministratore",
    "ruolo": "Predefinite del tuo ruolo",
    "predefinite": "Predefinite del portale",
    "standard": "Standard del portale",
}


def catalogo() -> list[dict]:
    """Tutte le voci proponibili, senza filtro permessi (per la pagina admin).

    Moduli: le voci del menu in alto, poi quelli del catalogo che nel menu non ci sono
    (``fuori_menu``), così le liste già salvate restano leggibili e modificabili.
    """
    from core.models import NavigationItem
    from core.navigation_registry import _resolve_item_href
    from core.module_registry import navigation_code_label_map
    from core.topbar_extra import id_modulo
    from dashboard.views_home_portale import _AZIONI_RAPIDE, _MODULE_CATALOG

    out = [
        {"key": f"a:{spec['code']}", "label": spec["label"], "gruppo": "Azioni"}
        for spec in _AZIONI_RAPIDE
    ]
    visti: set[str] = set()
    etichette = navigation_code_label_map(surface="menu")
    voci = NavigationItem.objects.filter(section="topbar", is_visible=True, is_enabled=True).select_related("category")
    for item in sorted(voci, key=lambda i: (i.category.order if i.category_id else i.order, i.order, i.id)):
        href, coming = _resolve_item_href(item)
        if coming or item.code == "dashboard":
            continue
        chiave = id_modulo(href) or f"nav:{item.code}"[:40]
        if chiave in visti:
            continue
        visti.add(chiave)
        out.append({"key": f"m:{chiave}", "label": etichette.get(item.code.strip().lower(), item.label), "gruppo": "Moduli"})
    for spec in _MODULE_CATALOG:
        if spec.get("url_name") in (None, "", "#") or spec["id"] in visti:
            continue
        visti.add(spec["id"])
        out.append({"key": f"m:{spec['id']}", "label": f"{spec['label']} (non nel menu)", "gruppo": "Moduli",
                    "fuori_menu": True})
    return out


def chiavi_valide() -> set[str]:
    """Chiavi fisse del codice; le voci di menu (``m:nav:…``) le riconosce ``pulisci`` senza query."""
    from dashboard.views_home_portale import _AZIONI_RAPIDE, _MODULE_CATALOG

    return {f"a:{s['code']}" for s in _AZIONI_RAPIDE} | {
        f"m:{s['id']}" for s in _MODULE_CATALOG if s.get("url_name") not in (None, "", "#")
    }


def pulisci(raw, valide: set[str] | None = None) -> list[str]:
    """Lista di chiavi note, senza doppioni, al massimo ``AZIONI_MAX``."""
    valide = chiavi_valide() if valide is None else valide
    out: list[str] = []
    for x in raw or []:
        k = str(x).strip()[:60] if isinstance(x, (str, int)) else ""
        if (k in valide or k.startswith("m:nav:")) and k not in out:
            out.append(k)
    return out[:AZIONI_MAX]


def _leggi(chiave: str) -> list[str] | None:
    raw = SiteConfig.get(chiave, "")
    if not raw:
        return None
    try:
        dati = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return pulisci(dati) if isinstance(dati, list) else None


def _scrivi(chiave: str, keys: list[str] | None, descrizione: str) -> None:
    if keys is None:
        SiteConfig.objects.filter(chiave=chiave).delete()
        return
    SiteConfig.set(chiave, json.dumps(pulisci(keys)), descrizione)


def leggi_predefinite() -> list[str] | None:
    return _leggi(CHIAVE_PREDEFINITE)


def salva_predefinite(keys: list[str] | None) -> None:
    _scrivi(CHIAVE_PREDEFINITE, keys, "Azioni rapide della home predefinite per tutti")


def leggi_ruolo(role_id) -> list[str] | None:
    if role_id in (None, ""):
        return None
    return _leggi(CHIAVE_RUOLO.format(int(role_id)))


def salva_ruolo(role_id, keys: list[str] | None) -> None:
    _scrivi(CHIAVE_RUOLO.format(int(role_id)), keys, f"Azioni rapide della home predefinite per il ruolo {int(role_id)}")


def ruoli_personalizzati() -> set[int]:
    prefisso = CHIAVE_RUOLO.format("")
    out: set[int] = set()
    for chiave in SiteConfig.objects.filter(chiave__startswith=prefisso).values_list("chiave", flat=True):
        coda = chiave[len(prefisso):]
        if coda.isdigit():
            out.add(int(coda))
    return out


def standard() -> list[str]:
    from dashboard.views_home_portale import _AZIONI_RAPIDE

    return [f"a:{spec['code']}" for spec in _AZIONI_RAPIDE]


def lista_effettiva(prefs: dict, role_id) -> tuple[list[str], str, int | None]:
    """(chiavi, fonte, limite). Il limite vale solo per lo standard (prime N consentite)."""
    from dashboard.views_home_portale import HOME_AZIONI_MAX

    personali = prefs.get("azioni")
    if isinstance(personali, list):
        fonte = FONTE_ADMIN if prefs.get("azioni_fonte") == FONTE_ADMIN else FONTE_UTENTE
        return personali, fonte, None
    di_ruolo = leggi_ruolo(role_id)
    if di_ruolo is not None:
        return di_ruolo, "ruolo", None
    predefinite = leggi_predefinite()
    if predefinite is not None:
        return predefinite, "predefinite", None
    return standard(), "standard", HOME_AZIONI_MAX


def voci_consentite(request, is_admin: bool, groups: list[dict]) -> list[dict]:
    """Voci che QUESTA persona può aprire, con l'indirizzo già risolto.

    ``groups`` sono i gruppi moduli della home (il menu in alto), già filtrati per permessi.
    Le pagine di Sapere non sono moduli e restano fuori. I moduli fuori dal menu hanno
    ``fuori_menu``: valgono per chi li aveva già scelti, non si propongono a nessuno.
    """
    from dashboard.views_home_portale import (
        _AZIONI_RAPIDE,
        _MODULE_CATALOG,
        _azione_consentita,
        _safe_url,
        _sistema_ruoli_attivo,
        moduli_visibili,
    )

    da_ruoli = _sistema_ruoli_attivo()
    visibili = moduli_visibili(request, is_admin)
    out: list[dict] = []
    for spec in _AZIONI_RAPIDE:
        href = _safe_url(spec["url_name"])
        if href == "#":
            continue
        try:
            ok = _azione_consentita(request, spec, is_admin, da_ruoli, visibili)
        except Exception:
            logger.exception("Home: azione rapida %s non valutata", spec["label"])
            ok = False
        if ok:
            out.append({"key": f"a:{spec['code']}", "label": spec["label"], "href": href, "gruppo": "Azioni"})
    visti: set[str] = set()
    for grp in groups:
        if grp.get("key") == "sapere":
            continue
        for mod in grp.get("modules", []):
            if mod["azione"] in visti:
                continue
            visti.add(mod["azione"])
            out.append({"key": mod["azione"], "label": mod["label"], "href": mod["url"], "gruppo": "Moduli"})
    for spec in _MODULE_CATALOG:
        key, href = f"m:{spec['id']}", _safe_url(spec["url_name"])
        if key not in visti and href != "#" and spec["id"] in visibili:
            visti.add(key)
            out.append({"key": key, "label": spec["label"], "href": href, "gruppo": "Moduli", "fuori_menu": True})
    return out


def azioni_home(prefs: dict, role_id, consentite: list[dict]) -> dict:
    """Azioni da mostrare nella colonna di sinistra + dati per «Personalizza»."""
    keys, fonte, limite = lista_effettiva(prefs, role_id)
    per_key = {v["key"]: v for v in consentite}
    scelte = [per_key[k] for k in keys if k in per_key]
    if limite:
        scelte = scelte[:limite]
    azioni = [
        {"label": v["label"], "href": v["href"], "variant": "primary" if i == 0 else "ghost"}
        for i, v in enumerate(scelte)
    ]
    return {
        "azioni": azioni,
        "scelte": scelte,
        "offerte": [v for v in consentite if not v.get("fuori_menu")],
        "fonte": fonte,
        "fonte_label": FONTI_LABEL.get(fonte, ""),
    }
