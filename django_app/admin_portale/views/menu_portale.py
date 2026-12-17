"""«Menu del portale»: la pagina pratica del Navigation Builder (28/10/2026).

Una pagina sola: a sinistra le voci del menu per area, a destra la voce scelta
con chi la vede, spiegato a parole. In alto «Guarda il menu come» un ruolo o
una persona. Niente codici, rotte o permessi: chi vede una voce lo decide la
pagina a cui porta (``core.navigation_registry._item_permission_info``) e si
cambia in «Ruoli e permessi». Snapshot, redirect, import e campi tecnici
restano nella vecchia pagina, ora «Strumenti avanzati»
(``navigazione.navigation_builder``).
"""
from __future__ import annotations

import logging
from urllib.parse import urlsplit

from django.db import DatabaseError, transaction
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.urls import NoReverseMatch, Resolver404, resolve, reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from core.icon_utils import render_semantic_icon
from core.templatetags.ui_icons import render_icon
from core.legacy_models import UtenteLegacy
from core.acl_v2 import normalize_permission_code
from core.models import (
    AccessGroup, GroupPermissionGrant, ModuleCategory, NavigationItem, NavigationSnapshot, PermissionDefinition,
    RoutePermissionBinding,
)
from core.module_registry import MODULE_DEFINITIONS, navigation_code_label_map
from core.navigation_registry import (
    PERMESSO_ASSENTE,
    PERMESSO_ESPLICITO_IGNORATO,
    bump_navigation_registry_version,
    describe_navigation_items_permission,
    is_external_navigation_item,
    publish_navigation_snapshot,
    restore_navigation_snapshot,
)

from ..decorators import legacy_admin_required
from . import _helpers

logger = logging.getLogger(__name__)

SEZIONI = ("topbar", "subnav")
MAX_SNAPSHOT_ELENCO = 15

# Icone proposte nella galleria della pagina (alias SVG di core.icon_utils).
ICONE_GALLERIA = (
    "home", "layout-dashboard", "calendar", "user", "users", "id-card", "clock", "briefcase",
    "ticket", "wrench", "tool", "settings", "shield", "shield-check", "siren", "triangle-alert",
    "package", "box", "layers", "clipboard-list", "list-todo", "check-circle", "file-text",
    "file-check", "book-open", "newspaper", "bell", "mail", "message-square", "map", "pin",
    "bar-chart", "pie-chart", "table", "folder", "database", "server", "cpu", "globe", "star",
    "flag", "workflow", "activity", "recycle", "archive", "key-round", "lock", "link",
)


def _sistema_attivo() -> bool:
    from core.permessi.motore import sistema_ruoli_attivo

    return sistema_ruoli_attivo()


def _nomi_da_branding() -> dict[str, str]:
    """Codice voce -> chiave del modulo, per le voci il cui nome lo decide il Branding."""
    brandizzati = navigation_code_label_map(surface="menu")
    result: dict[str, str] = {}
    for module_key, definition in MODULE_DEFINITIONS.items():
        for code in definition.navigation_codes:
            normalized = str(code or "").strip().lower()
            if normalized in brandizzati:
                result[normalized] = module_key
    return result


def _ruoli_portale() -> tuple[list[dict], int | None]:
    from core.permessi.motore import id_ruolo_base

    base_id = id_ruolo_base()
    try:
        gruppi = list(AccessGroup.objects.filter(is_active=True).order_by("-priority", "label"))
    except DatabaseError:
        return [], base_id
    ruoli = [
        {
            "id": int(g.id),
            "nome": g.label,
            "amministratore": bool(g.amministratore),
            "base": base_id is not None and int(g.id) == int(base_id),
            "priority": int(g.priority or 0),
        }
        for g in gruppi
    ]
    # Il ruolo base per primo: e' quello di chi non ha altri ruoli.
    ruoli.sort(key=lambda r: (not r["base"], r["amministratore"], -r["priority"], r["nome"].lower()))
    return ruoli, base_id


def _grant_per_ruolo(ruoli: list[dict]) -> dict[int, dict[str, tuple[int, bool]]]:
    ids = [r["id"] for r in ruoli]
    priorita = {r["id"]: r["priority"] for r in ruoli}
    mappa: dict[int, dict[str, tuple[int, bool]]] = {i: {} for i in ids}
    try:
        rows = GroupPermissionGrant.objects.filter(group_id__in=ids).values_list("group_id", "permission_id", "enabled")
        for group_id, code, enabled in rows:
            code = str(code or "").strip()
            if code:
                mappa[int(group_id)][code] = (priorita.get(int(group_id), 0), bool(enabled))
    except DatabaseError:
        logger.warning("menu_portale: grant dei ruoli non leggibili", exc_info=True)
    return mappa


def _ruolo_vede(ruolo: dict, codes: list[str], grants) -> bool:
    """Una persona con questo ruolo vede la voce?

    Stessa regola di ``core.acl_resolver.group_grants_map``: vince la priorita'
    piu' alta, a parita' il diniego; nessuno si esprime = negato.
    """
    if ruolo["amministratore"]:
        return True
    if not codes:
        return False
    # Chi ha un ruolo non ha anche il ruolo base: conta solo la sua colonna.
    gruppi = [ruolo["id"]]
    for code in codes:
        best: tuple[int, bool] | None = None
        for gid in gruppi:
            decisione = grants.get(gid, {}).get(code)
            if decisione is None:
                continue
            if best is None or decisione[0] > best[0] or (decisione[0] == best[0] and not decisione[1]):
                best = decisione
        if best is None or not best[1]:
            return False
    return True


def _permessi_sceglibili() -> list[dict]:
    """Permessi che si possono mettere su un link esterno: quelli che proteggono una pagina.

    Solo questi li concede la matrice di «Ruoli e permessi»: un codice che non
    protegge niente non lo avrebbe nessun ruolo e il link sparirebbe a tutti.
    """
    try:
        legati = {
            normalize_permission_code(str(c or ""))
            for c in RoutePermissionBinding.objects.filter(is_active=True).values_list("permission_id", flat=True)
        }
        definizioni = list(PermissionDefinition.objects.filter(is_active=True, code__in=legati).order_by("module", "label"))
    except DatabaseError:
        return []
    return [{"code": d.code, "nome": d.label or d.code, "modulo": d.module} for d in definizioni]


def _href(item: NavigationItem) -> str:
    if item.route_name:
        try:
            return reverse(item.route_name)
        except NoReverseMatch:
            return ""
    return str(item.url_path or "")


def _problema(stato: str, ruoli_che_vedono: list[dict], href: str) -> dict | None:
    if stato == PERMESSO_ESPLICITO_IGNORATO:
        return {
            "tipo": "vecchio",
            "titolo": "È rimasta legata al vecchio menu",
            "testo": "Chi può aprire la pagina potrebbe non trovare la voce. «Sistema da solo» la fa seguire la pagina.",
            "rimedio": "Sistema da solo",
        }
    if href.startswith(("http://", "https://")):
        return None
    if stato == PERMESSO_ASSENTE:
        return {
            "tipo": "senza_pagina",
            "titolo": "Non è legata a una pagina protetta",
            "testo": "Con «Ruoli e permessi» acceso la vedono solo gli amministratori.",
            "rimedio": "",
        }
    if not any(not r["amministratore"] for r in ruoli_che_vedono):
        return {
            "tipo": "nessuno",
            "titolo": "Nessun ruolo può aprire la pagina",
            "testo": "Oggi la vedono solo gli amministratori. Se serve ad altri, dagli l'accesso in «Ruoli e permessi».",
            "rimedio": "",
        }
    return None


def _app_di(item: NavigationItem, href: str) -> str:
    """App della pagina a cui porta la voce: e' la chiave delle sottovoci.

    La barra sotto la barra (sezione ``subnav``) compare nelle pagine dell'app
    ``parent_code`` (``core.context_processors._detect_subnav_parent_code``),
    non sotto un codice voce.
    """
    route = str(item.route_name or "").strip()
    if ":" in route:
        return route.split(":", 1)[0]
    if not href or href.startswith(("http://", "https://")):
        return ""
    try:
        return resolve(urlsplit(href).path).app_name or "dashboard"
    except Resolver404:
        return ""


def _sezioni_tendina(ids: list[int], voci: dict[int, dict]) -> list[dict]:
    """Sottogruppi della tendina come li disegna la barra (``_nav_sections``).

    Voci consecutive con lo stesso gruppo stanno insieme; con meno di due
    gruppi distinti la tendina non mostra intestazioni.
    """
    sezioni: list[dict] = []
    for vid in ids:
        nome = voci[vid]["gruppo"]
        if sezioni and sezioni[-1]["nome"] == nome:
            sezioni[-1]["voci"].append(vid)
        else:
            sezioni.append({"nome": nome, "voci": [vid]})
    if len({s["nome"] for s in sezioni if s["nome"]}) < 2:
        return [{"nome": "", "voci": list(ids)}]
    return sezioni


MAX_SCORCIATOIE = 8


def _scorciatoie_per_editor(item: NavigationItem) -> list[dict]:
    from core.topbar_extra import href_scorciatoia

    out = []
    for s in item.scorciatoie if isinstance(item.scorciatoie, list) else []:
        if isinstance(s, dict) and str(s.get("label") or "").strip():
            href = href_scorciatoia(s)
            out.append({
                "label": str(s.get("label")).strip(),
                "indirizzo": href or str(s.get("url_path") or s.get("route_name") or ""),
                "rotta": not href,  # non porta più a nessuna pagina
            })
    return out


def _incompleta(item: NavigationItem) -> list[str]:
    """Cosa manca a una voce dentro una tendina: lì si vedono icona e descrizione."""
    if item.section != "topbar" or not item.category_id or not item.is_visible:
        return []
    mancano = []
    if not str(item.icon or "").strip():
        mancano.append("icona")
    if not str(item.description or "").strip():
        mancano.append("descrizione")
    return mancano


def _pulisci_scorciatoie(righe) -> tuple[list[dict], str]:
    """Scorciatoie dall'editor -> ``[{label, route_name|url_path}]``. Solo pagine del portale."""
    if not isinstance(righe, list):
        return [], "Scorciatoie non valide."
    out: list[dict] = []
    for r in righe:
        if not isinstance(r, dict):
            return [], "Scorciatoie non valide."
        label = str(r.get("label") or "").strip()[:80]
        indirizzo = str(r.get("indirizzo") or "").strip()
        if not label and not indirizzo:
            continue
        if not label or not indirizzo:
            return [], "Ogni scorciatoia vuole un nome e una pagina."
        if not indirizzo.startswith("/") or indirizzo.startswith("//"):
            return [], f"«{label}»: le scorciatoie portano solo a pagine del portale (es. /anagrafica/)."
        percorso = urlsplit(indirizzo).path
        try:
            match = resolve(percorso)
        except Resolver404:
            return [], f"«{label}»: pagina del portale non trovata ({indirizzo})."
        nome = match.view_name if not match.args and not match.kwargs and percorso == indirizzo else ""
        try:
            if nome and reverse(nome) != percorso:
                nome = ""
        except NoReverseMatch:
            nome = ""
        out.append({"label": label, "route_name": nome} if nome else {"label": label, "url_path": indirizzo[:500]})
    if len(out) > MAX_SCORCIATOIE:
        return [], f"Al massimo {MAX_SCORCIATOIE} scorciatoie per voce."
    return out, ""


def dati_menu() -> dict:
    """Il menu com'e' nella barra in alto, con chi vede ogni voce e cosa non va.

    ``barra``: categorie (tendine) e voci da sole, nello stesso ordine della
    barra (``core.context_processors._group_nav_items``); ogni voce porta le sue
    sottovoci (la barra dentro le sue pagine).
    """
    items = list(
        NavigationItem.objects.filter(section__in=SEZIONI).select_related("category").order_by("order", "id")
    )
    info_map = describe_navigation_items_permission(items)
    nomi_menu = navigation_code_label_map(surface="menu")
    da_branding = _nomi_da_branding()
    ruoli, _base_id = _ruoli_portale()
    grants = _grant_per_ruolo(ruoli)
    categorie = list(ModuleCategory.objects.all().order_by("order", "label"))

    voci: dict[int, dict] = {}
    for item in items:
        info = info_map.get(int(item.id)) or {}
        codes = list(info.get("codes") or [])
        if not codes and is_external_navigation_item(item):
            vedono = list(ruoli)  # link esterno: lo vedono tutti
        else:
            vedono = [r for r in ruoli if _ruolo_vede(r, codes, grants)]
        href = _href(item)
        code_norm = str(item.code or "").strip().lower()
        nome = nomi_menu.get(code_norm, item.label)
        voci[int(item.id)] = {
            "id": int(item.id),
            "code": item.code,
            "nome": nome,
            "nome_da_branding": code_norm in da_branding,
            "sezione": item.section,
            "categoria": int(item.category_id) if item.category_id else None,
            "gruppo": str(item.group or "").strip(),
            "padre": str(item.parent_code or "").strip(),
            "app": _app_di(item, href) if item.section == "topbar" else "",
            "ordine": int(item.order or 0),
            "icona": item.icon or "",
            "icona_html": str(render_icon(item.icon or "", nome)),
            "visibile": bool(item.is_visible and item.is_enabled),
            "href": href,
            "esterno": is_external_navigation_item(item),
            "nuova_scheda": bool(item.open_in_new_tab),
            "descrizione": str(item.description or ""),
            "scorciatoie": _scorciatoie_per_editor(item) if item.section == "topbar" else [],
            "incompleta": _incompleta(item),
            # Indirizzo come lo scrive l'admin: percorso della pagina o https://…
            "indirizzo": href if item.route_name else str(item.url_path or ""),
            "permesso": str(info.get("explicit") or "") if is_external_navigation_item(item) else "",
            "ruoli": [r["id"] for r in vedono],
            # Operatore vale solo per chi non ha altri ruoli: «tutti» = ogni ruolo la vede.
            "tutti": bool(ruoli) and len(vedono) == len(ruoli),
            "problema": _problema(str(info.get("stato") or ""), vedono, href) if item.is_visible else None,
            "figli": [],
        }

    barra_voci = [v for v in voci.values() if v["sezione"] == "topbar"]

    # Sottovoci: sotto la voce della barra che porta alla stessa app. Se piu'
    # voci portano alla stessa app vince una nel menu, poi quella col codice
    # uguale, poi quella che porta piu' in alto nell'app (percorso piu' corto).
    voce_di_app: dict[str, dict] = {}
    for v in sorted(
        barra_voci,
        key=lambda v: (
            not v["visibile"],
            str(v["code"] or "").replace("-", "_").lower() != v["app"],
            len(urlsplit(v["href"]).path or "/"),
            v["ordine"],
        ),
    ):
        if v["app"]:
            voce_di_app.setdefault(v["app"], v)
    orfani: dict[str, list[int]] = {}
    for v in voci.values():
        if v["sezione"] != "subnav":
            continue
        padre = voce_di_app.get(v["padre"])
        if padre is not None:
            padre["figli"].append(v["id"])
            v["sotto"] = padre["id"]
        else:
            orfani.setdefault(v["padre"] or "?", []).append(v["id"])

    barra: list[dict] = []
    for cat in categorie:
        ids = [v["id"] for v in barra_voci if v["categoria"] == int(cat.id)]
        barra.append({
            "tipo": "categoria",
            "id": int(cat.id),
            "nome": cat.label,
            "icona": cat.icon or "",
            "icona_html": str(render_icon(cat.icon or "", cat.label)) if cat.icon else "",
            "ordine": int(cat.order or 0),
            "voci": ids,
            "sezioni": _sezioni_tendina(ids, voci),
            "gruppi": sorted({voci[i]["gruppo"] for i in ids if voci[i]["gruppo"]}),
        })
    for v in barra_voci:
        if v["categoria"] is None:
            barra.append({"tipo": "voce", "id": v["id"], "ordine": v["ordine"]})
    barra.sort(key=lambda n: n["ordine"])

    nomi_cat = {int(c.id): c.label for c in categorie}
    return {
        "barra": barra,
        "voci": {str(k): v for k, v in voci.items()},
        "orfani": [{"app": app, "voci": ids} for app, ids in sorted(orfani.items())],
        "ruoli": [r for r in ruoli if not r["amministratore"]],
        "categorie": [{"id": int(c.id), "nome": c.label} for c in categorie],
        "moduli": [
            {"app": app, "nome": v["nome"], "categoria": nomi_cat.get(v["categoria"], "")}
            for app, v in sorted(voce_di_app.items(), key=lambda kv: kv[1]["ordine"])
        ],
        "problemi": sum(1 for v in voci.values() if v["problema"]),
        "incomplete": sum(1 for v in voci.values() if v["incompleta"]),
        "permessi": _permessi_sceglibili(),
    }


@legacy_admin_required
def menu_portale(request):
    dati = dati_menu()
    icone = [{"nome": nome, "svg": render_semantic_icon(nome)} for nome in ICONE_GALLERIA]
    return render(
        request,
        "admin_portale/pages/menu_portale.html",
        {
            "dati": dati,
            "icone": icone,
            "sistema_attivo": _sistema_attivo(),
            "n_problemi": dati["problemi"],
            "route_catalog": _helpers._route_catalog(),
            "snapshots": NavigationSnapshot.objects.select_related("created_by").order_by("-version", "-id")[:MAX_SNAPSHOT_ELENCO],
            "snapshot_aperto": request.GET.get("istantanee") == "1",
        },
    )


@legacy_admin_required
@require_GET
def api_menu_vedi_persona(request):
    """Il menu come lo vede una persona: per voce si' / no e perche' (stesso risolutore delle pagine)."""
    from core.models import UserNavigationOverride

    from .navigazione import _nav_preview_rows

    user_id = _helpers._int_or_none(request.GET.get("user_id"))
    if not user_id:
        return _helpers._json_error("Persona mancante.")
    persona = UtenteLegacy.objects.filter(id=user_id).first()
    if persona is None:
        return _helpers._json_error("Persona non trovata.", status=404)
    items = list(NavigationItem.objects.filter(section__in=SEZIONI).order_by("order", "id"))
    nascoste = {
        int(ov.item_id): bool(ov.enabled)
        for ov in UserNavigationOverride.objects.filter(legacy_user_id=user_id)
    }
    righe = _nav_preview_rows(persona, items, nascoste, describe_navigation_items_permission(items))
    voci = {
        str(r["item_id"]): {
            "vede": bool(r["role_allowed"]) and r["state"] != "ov-hide",
            "nascosta_a_lui": r["state"] == "ov-hide",
            "perche": _perche_a_parole(r),
        }
        for r in righe
    }
    return JsonResponse({"ok": True, "voci": voci})


def _perche_a_parole(riga: dict) -> str:
    if riga["state"] == "ov-hide":
        return "L'hai nascosta tu a questa persona."
    reason = str(riga.get("reason") or "")
    if reason.startswith("Amministratore"):
        return "È un amministratore: vede tutto il menu."
    if riga["role_allowed"]:
        return "Può aprire la pagina, quindi la trova nel menu."
    if reason.startswith("Link esterno"):
        return "È un link a un sito esterno: lo vedono tutti."
    if "senza permesso" in reason.lower():
        return "La voce non è legata a una pagina protetta: la vedono solo gli amministratori."
    return "Non può aprire la pagina, quindi la voce non compare."


@legacy_admin_required
@csrf_protect
@require_POST
def api_menu_voce_salva(request):
    """Nome, descrizione, categoria e sottogruppo (o voce madre), icona, «Nel menu»,
    indirizzo, nuova scheda, scorciatoie nella tendina e, per i link esterni, il
    permesso che decide chi li vede. Il resto non si tocca."""
    from .navigazione import _normalize_nav_url_path

    payload = _helpers._post_or_json_payload(request)
    item = get_object_or_404(NavigationItem, id=_helpers._int_or_none(payload.get("id")) or 0)
    campi: list[str] = []
    if "route_name" in payload or "url_path" in payload:
        route_name = str(payload.get("route_name") or "").strip()
        url_path = "" if route_name else _normalize_nav_url_path(payload.get("url_path") or "")
        if route_name:
            try:
                reverse(route_name)
            except NoReverseMatch:
                return _helpers._json_error("Pagina del portale non trovata.")
        elif not url_path:
            return _helpers._json_error("Scrivi la pagina a cui porta la voce.")
        item.route_name = route_name[:120]
        item.url_path = url_path[:500]
        campi += ["route_name", "url_path"]
        if not is_external_navigation_item(item) and item.required_permission_code:
            # Torna una pagina del portale: chi la vede lo decide la pagina.
            item.required_permission_code = ""
            campi.append("required_permission_code")
    if "nuova_scheda" in payload:
        item.open_in_new_tab = _helpers._bool_from_any(payload.get("nuova_scheda"))
        campi.append("open_in_new_tab")
    if "permesso" in payload and is_external_navigation_item(item):
        code = normalize_permission_code(str(payload.get("permesso") or ""))
        if code and code not in {p["code"] for p in _permessi_sceglibili()}:
            return _helpers._json_error("Permesso non trovato fra quelli delle pagine del portale.")
        item.required_permission_code = code
        if "required_permission_code" not in campi:
            campi.append("required_permission_code")
    if "nome" in payload and str(item.code or "").strip().lower() not in _nomi_da_branding():
        nome = str(payload.get("nome") or "").strip()
        if not nome:
            return _helpers._json_error("Il nome non può essere vuoto.")
        item.label = nome[:120]
        campi.append("label")
    if "descrizione" in payload:
        item.description = str(payload.get("descrizione") or "").strip()[:500]
        campi.append("description")
    if "scorciatoie" in payload and item.section == "topbar":
        scorciatoie, errore = _pulisci_scorciatoie(payload.get("scorciatoie"))
        if errore:
            return _helpers._json_error(errore)
        item.scorciatoie = scorciatoie
        campi.append("scorciatoie")
    if "icona" in payload:
        item.icon = str(payload.get("icona") or "").strip()[:500]
        campi.append("icon")
    if "visibile" in payload:
        item.is_visible = _helpers._bool_from_any(payload.get("visibile"))
        campi.append("is_visible")
    if "categoria" in payload and item.section == "topbar":
        cat_id = _helpers._int_or_none(payload.get("categoria"))
        if cat_id and not ModuleCategory.objects.filter(id=cat_id).exists():
            return _helpers._json_error("Categoria non trovata.")
        item.category_id = cat_id
        campi.append("category")
    if "gruppo" in payload and item.section == "topbar":
        item.group = str(payload.get("gruppo") or "").strip()[:80]
        campi.append("group")
    if "padre" in payload and item.section == "subnav":
        padre = str(payload.get("padre") or "").strip()
        if padre not in {m["app"] for m in dati_menu()["moduli"]}:
            return _helpers._json_error("Voce del menu non trovata.")
        item.parent_code = padre
        campi.append("parent_code")
    if not campi:
        return JsonResponse({"ok": True, "salvati": []})
    item.updated_by = request.user
    campi += ["updated_by", "updated_at"]
    with transaction.atomic():
        item.save(update_fields=campi)
        transaction.on_commit(bump_navigation_registry_version)
    return JsonResponse({"ok": True, "salvati": campi})


@legacy_admin_required
@csrf_protect
@require_POST
def api_menu_voce_sistema(request):
    """«Sistema da solo»: la voce smette di usare il permesso del vecchio menu e segue la pagina."""
    payload = _helpers._post_or_json_payload(request)
    item = get_object_or_404(NavigationItem, id=_helpers._int_or_none(payload.get("id")) or 0)
    info = describe_navigation_items_permission([item]).get(int(item.id)) or {}
    if info.get("stato") != PERMESSO_ESPLICITO_IGNORATO:
        return _helpers._json_error("Questa voce non ha niente da sistemare in automatico.")
    with transaction.atomic():
        NavigationItem.objects.filter(id=item.id).update(required_permission_code="")
        transaction.on_commit(bump_navigation_registry_version)
    return JsonResponse({"ok": True})



def _chiave_categoria(nome: str) -> str:
    base = (slugify(nome) or "categoria")[:34]
    chiave, n = base, 2
    while ModuleCategory.objects.filter(key=chiave).exists():
        chiave = f"{base}-{n}"
        n += 1
    return chiave


@legacy_admin_required
@csrf_protect
@require_POST
def api_menu_categoria_salva(request):
    """Crea o rinomina una categoria (tendina della barra) e ne cambia l'icona."""
    payload = _helpers._post_or_json_payload(request)
    nome = str(payload.get("nome") or "").strip()[:80]
    if not nome:
        return _helpers._json_error("Il nome della categoria non può essere vuoto.")
    cat_id = _helpers._int_or_none(payload.get("id"))
    with transaction.atomic():
        if cat_id:
            cat = get_object_or_404(ModuleCategory, id=cat_id)
            cat.label = nome
            campi = ["label"]
            if "icona" in payload:
                cat.icon = str(payload.get("icona") or "").strip()[:500]
                campi.append("icon")
            cat.save(update_fields=campi)
        else:
            # In fondo alla barra: dopo l'ultima categoria e l'ultima voce da sola.
            ultimo = max(
                [int(c.order or 0) for c in ModuleCategory.objects.all()]
                + [int(o or 0) for o in NavigationItem.objects.filter(section="topbar", category__isnull=True).values_list("order", flat=True)]
                + [0]
            )
            cat = ModuleCategory.objects.create(
                key=_chiave_categoria(nome),
                label=nome,
                icon=str(payload.get("icona") or "").strip()[:500],
                order=ultimo + 10,
            )
        transaction.on_commit(bump_navigation_registry_version)
    return JsonResponse({"ok": True, "id": int(cat.id)})


@legacy_admin_required
@csrf_protect
@require_POST
def api_menu_categoria_elimina(request):
    """Elimina una categoria solo se non ha voci: niente sparisce dal menu per sbaglio."""
    payload = _helpers._post_or_json_payload(request)
    cat = get_object_or_404(ModuleCategory, id=_helpers._int_or_none(payload.get("id")) or 0)
    if NavigationItem.objects.filter(category=cat).exists():
        return _helpers._json_error("La categoria ha ancora delle voci: spostale prima in un'altra categoria.")
    with transaction.atomic():
        cat.delete()
        transaction.on_commit(bump_navigation_registry_version)
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_menu_barra_riordina(request):
    """Ordine della barra in alto: categorie e voci da sole nella stessa sequenza.

    ``elementi``: lista di ``{"tipo": "categoria"|"voce", "id": int}``. La barra
    ordina categorie (``ModuleCategory.order``) e voci senza categoria
    (``NavigationItem.order``) sulla stessa scala, quindi si numerano insieme.
    """
    payload = _helpers._post_or_json_payload(request)
    elementi = payload.get("elementi")
    if not isinstance(elementi, list) or not elementi:
        return _helpers._json_error("Ordine mancante.")
    righe: list[tuple[str, int]] = []
    for el in elementi:
        tipo = str((el or {}).get("tipo") or "") if isinstance(el, dict) else ""
        el_id = _helpers._int_or_none((el or {}).get("id")) if isinstance(el, dict) else None
        if tipo not in {"categoria", "voce"} or not el_id:
            return _helpers._json_error("Ordine non valido.")
        righe.append((tipo, el_id))
    with transaction.atomic():
        for idx, (tipo, el_id) in enumerate(righe):
            ordine = (idx + 1) * 10
            if tipo == "categoria":
                ModuleCategory.objects.filter(id=el_id).update(order=ordine)
            else:
                NavigationItem.objects.filter(id=el_id, section="topbar", category__isnull=True).update(order=ordine)
        transaction.on_commit(bump_navigation_registry_version)
    return JsonResponse({"ok": True})


def _pagina_della_voce(item: NavigationItem) -> str:
    """Nome della rotta a cui porta la voce (anche se salvata come indirizzo); vuoto se esterna."""
    if item.route_name:
        return item.route_name
    percorso = urlsplit(_href(item)).path
    if not percorso.startswith("/"):
        return ""
    try:
        return resolve(percorso).view_name
    except Resolver404:
        return ""


@legacy_admin_required
@csrf_protect
@require_POST
def menu_proponi_scorciatoie(request):
    """«Proponi scorciatoie»: riempie le voci della barra che non ne hanno ancora.

    Le proposte stanno in ``admin_portale/scorciatoie_proposte.py``; le voci già
    compilate restano come sono, quindi si può premere più volte.
    """
    from ..scorciatoie_proposte import proposta_per

    riempite: list[str] = []
    with transaction.atomic():
        publish_navigation_snapshot(created_by=request.user, note="Prima di «Proponi scorciatoie»")
        for item in NavigationItem.objects.filter(section="topbar").order_by("order", "id"):
            if item.scorciatoie:
                continue
            voci = proposta_per(_pagina_della_voce(item))
            if not voci:
                continue
            item.scorciatoie = voci
            item.updated_by = request.user
            item.save(update_fields=["scorciatoie", "updated_by", "updated_at"])
            riempite.append(item.label)
        if riempite:
            transaction.on_commit(bump_navigation_registry_version)
    if riempite:
        messages.success(request, f"Scorciatoie aggiunte a {len(riempite)} voci: {', '.join(riempite)}. "
                                  "Controllale e correggile nella scheda di ogni voce.")
    else:
        messages.info(request, "Nessuna voce da riempire: quelle con una proposta hanno già le loro scorciatoie.")
    return redirect("admin_portale:navigation_builder")


@legacy_admin_required
@csrf_protect
@require_POST
def menu_snapshot_salva(request):
    """«Salva istantanea»: foto del menu com'è adesso (voci, categorie, scorciatoie, ruoli)."""
    nota = str(request.POST.get("nota") or "").strip()[:200]
    with transaction.atomic():
        snap = publish_navigation_snapshot(created_by=request.user, note=nota)
    messages.success(request, f"Istantanea v{snap.version} salvata.")
    return redirect(f"{reverse('admin_portale:navigation_builder')}?istantanee=1")


@legacy_admin_required
@csrf_protect
@require_POST
def menu_snapshot_ripristina(request, snapshot_id: int):
    """«Ripristina»: prima una foto di adesso, poi il menu torna com'era nello snapshot."""
    snapshot = get_object_or_404(NavigationSnapshot, id=snapshot_id)
    try:
        with transaction.atomic():
            prima = publish_navigation_snapshot(created_by=request.user, note=f"Prima di ripristinare la v{snapshot.version}")
            esito = restore_navigation_snapshot(snapshot)
    except DatabaseError:
        logger.exception("Menu del portale: ripristino della v%s non riuscito", snapshot.version)
        messages.error(request, "Ripristino non riuscito: il menu è rimasto com'era.")
        return redirect(f"{reverse('admin_portale:navigation_builder')}?istantanee=1")
    testo = f"Menu riportato alla v{snapshot.version}: {esito['aggiornate']} voci aggiornate"
    if esito["ricreate"]:
        testo += f", {esito['ricreate']} ricreate"
    if esito["nascoste"]:
        testo += f", {esito['nascoste']} nate dopo tolte dal menu (non cancellate)"
    messages.success(request, f"{testo}. Per annullare: «Ripristina» sulla v{prima.version}.")
    return redirect(f"{reverse('admin_portale:navigation_builder')}?istantanee=1")
