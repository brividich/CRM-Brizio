"""Topbar: griglia «Moduli», tendina «Preferiti», pannello «Dentro <voce>» delle tendine.

La stessa griglia disegna la stanza «Moduli» della home (``griglia_menu``): il menu comanda, la home
non ha un elenco suo. Tutto nasce da ``topbar_groups``, già filtrato per permessi. Unica aggiunta: l'area «Sapere» della
griglia (home Sapere, cataloghi, CN-SGI, dispense, documenti), sempre presente e filtrata con le
stesse regole delle pagine di destinazione. I calcoli che fanno query sono pigri e partono solo se la topbar viene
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


@lru_cache(maxsize=1)
def _id_modulo_per_altra_rotta() -> dict[str, str]:
    """Pagine d'ingresso dello stesso modulo diverse da quella del catalogo (``altre_rotte``)."""
    from dashboard.views_home_portale import _MODULE_CATALOG

    out: dict[str, str] = {}
    for spec in _MODULE_CATALOG:
        for rotta in spec.get("altre_rotte", ()):
            try:
                out.setdefault(reverse(rotta), spec["id"])
            except NoReverseMatch:
                continue
    return out


def id_modulo(href: str) -> str:
    """Id del catalogo della home a cui porta l'indirizzo (numeri e icona della tessera), o vuoto."""
    percorso = urlsplit(href or "").path
    return _id_modulo_per_percorso().get(percorso) or _id_modulo_per_altra_rotta().get(percorso, "")


def alias_preferiti(griglia: dict) -> dict[str, str]:
    """Id salvati in passato → id attuale della voce di menu dello stesso modulo.

    La home salvava l'id del catalogo («asset»), la barra ``nav:<codice>``: con un
    solo elenco i preferiti già scelti devono restare accesi in tutti e due i posti.
    """
    voci = [v for area in griglia["aree"] for v in area["voci"]] + list(griglia["dirette"])
    out = {v["star"]: v["star"] for v in voci}
    for v in voci:
        for vecchio in (v.get("modulo"), f"nav:{v.get('codice')}"[:40] if v.get("codice") else ""):
            if vecchio:
                out.setdefault(vecchio, v["star"])
    return out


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
    """Un pannello per voce con scorciatoie: la tendina ne mostra uno, quello della voce sotto il mouse.

    Aperto all'inizio: quello della pagina in cui si è, altrimenti il primo.
    """
    colonne = []
    for item in items:
        voci = _scorciatoie_visibili(request, item)
        if voci:
            colonne.append({"codice": item.codice, "titolo": f"Dentro {item.label}", "voci": voci,
                            "aperto": bool(getattr(item, "active", False))})
    if colonne and not any(c["aperto"] for c in colonne):
        colonne[0]["aperto"] = True
    return colonne


MAX_CATALOGHI_MENU = 12


def _area_sapere(request) -> dict | None:
    """Area «Sapere» della griglia «Moduli»: le pagine della stanza Sapere della home, sempre a portata."""
    from core import sapere
    from core.middleware import acl_allows_path

    legacy = getattr(request, "legacy_user", None)

    def apribile(url: str) -> bool:
        try:
            return bool(acl_allows_path(url, django_user=request.user, legacy_user=legacy, request=None))
        except Exception:
            logger.warning("Topbar: pagina Sapere %s non verificata", url, exc_info=True)
            return False

    voci: list[tuple[str, str, str]] = []  # (id stella, etichetta, indirizzo)

    def aggiungi(star: str, label: str, route: str, *args) -> None:
        try:
            url = reverse(route, args=args)
        except NoReverseMatch:
            return
        if apribile(url):
            voci.append((star, label, url))

    try:
        home = reverse("home_portale:index")
        if apribile(home):
            voci.append(("sapere:home", "Home Sapere", f"{home}#sapere"))
    except NoReverseMatch:
        pass
    aggiungi("sapere:cataloghi", "Tutti i cataloghi", "sapere_cataloghi")
    try:
        from procedure_refresh.libreria import puo_aprire_libreria

        if puo_aprire_libreria(request):
            aggiungi("sapere:cn-sgi", "CN-SGI · Procedure", "procedure_refresh:libreria")
    except Exception:
        logger.warning("Topbar: libreria CN-SGI non verificata", exc_info=True)
    aggiungi("sapere:dispense", "Corsi e dispense", "anagrafica:dispense_libreria")
    try:
        for c in sapere.cataloghi_visibili(sapere.identita(request))[:MAX_CATALOGHI_MENU]:
            aggiungi(f"sapere:{c.slug}"[:40], c.titolo, "sapere_catalogo", c.slug)
    except Exception:
        logger.warning("Topbar: cataloghi Sapere non disponibili", exc_info=True)
    aggiungi("sapere:documenti", "Documenti e collegamenti", "bacheca")
    if not voci:
        return None
    return {"key": "sapere", "label": "Sapere", "icon": "book-open", "voci": [
        {"label": label, "href": url, "star": star, "new_tab": False,
         "active": url.split("#")[0] == request.path and "#" not in url and url != "/"}
        for star, label, url in voci
    ]}


def _griglia(request, gruppi: list[dict]) -> dict:
    try:
        salvati = _preferiti_salvati(request.user)
    except Exception:
        logger.warning("Topbar: preferiti non disponibili", exc_info=True)
        salvati = []
    per_id: dict[str, dict] = {}

    def voce(item) -> dict:
        return {"label": item.label, "href": item.href, "active": item.active, "star": id_preferito(item),
                "new_tab": bool(getattr(item, "new_tab", False)), "codice": item.codice, "modulo": id_modulo(item.href),
                "icon": item.icon, "descrizione": item.descrizione}

    aree, dirette = [], []
    for grp in gruppi:
        if grp["type"] == "category":
            aree.append({"key": grp["key"], "label": grp["label"], "icon": grp.get("icon") or "", "voci": [voce(i) for i in grp["items"]]})
        elif not grp.get("is_home") and not getattr(grp["item"], "coming", False):
            dirette.append(voce(grp["item"]))
    try:
        area = _area_sapere(request)
    except Exception:
        logger.warning("Topbar: area Sapere non disponibile", exc_info=True)
        area = None
    if area:
        aree.append(area)
    griglia = {"aree": aree, "dirette": dirette}
    alias = alias_preferiti(griglia)
    scelti = list(dict.fromkeys(alias.get(i, i) for i in salvati))
    for v in [v for a in aree for v in a["voci"]] + dirette:
        v["preferito"] = v["star"] in scelti
        per_id.setdefault(v["star"], v)
    griglia["preferiti"] = [per_id[i] for i in scelti if i in per_id]
    return griglia


def griglia_menu(request) -> dict:
    """La griglia «Moduli» del menu in alto, una volta sola per richiesta."""
    griglia = getattr(request, "_griglia_menu", None)
    if griglia is None:
        from core.context_processors import gruppi_menu

        griglia = _griglia(request, gruppi_menu(request))
        request._griglia_menu = griglia
    return griglia


def arricchisci_topbar(request, result: dict) -> None:
    gruppi = result.get("topbar_groups") or []
    if not gruppi:
        return
    for grp in gruppi:
        if grp["type"] == "category":
            con_scorciatoie = [i for i in grp["items"] if getattr(i, "scorciatoie", None)]
            if con_scorciatoie:
                grp["dentro"] = SimpleLazyObject(lambda items=con_scorciatoie: _colonne_dentro(request, items))
                # Una sola colonna in più: il pannello cambia con la voce sotto il mouse.
                grp["cols_totali"] = grp["cols"] + 1
        elif grp["item"].codice == CODICE_ICONA:
            grp["in_icona"] = True
            result["topbar_icona_suggerimenti"] = grp["item"]
    griglia = SimpleLazyObject(lambda: getattr(request, "_griglia_menu", None) or _griglia(request, gruppi))
    result["topbar_griglia"] = griglia
    try:
        result["topbar_preferito_url"] = reverse("home_portale:index")
    except NoReverseMatch:
        result["topbar_preferito_url"] = ""
