"""
dashboard/views_home_portale.py
================================
Home portale interattiva di NOVICROM HUB — Django SSR + HTMX.

Integrazione: basata sul port Django generato da Claude Design (docs/UI/django_port/).
ACL: usa _visible_pulsanti_for_request() dalla dashboard esistente.
Dati: riusa _board_data_tasks(), _board_data_anomalie(), _board_data_assenze_da_approvare()
      già presenti in dashboard/views.py.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.legacy_utils import get_legacy_user, is_legacy_admin
from core.hub_bacheca import visible_bacheca
from core.models import HubLink

# Riusa helpers già in dashboard/views.py (stessa app, no circular import)
from dashboard.views import (
    _board_data_anomalie,
    _board_data_assenze_da_approvare,
    _board_data_tasks,
    _board_related_tickets_queryset,
    _module_card_image_lookup,
    _module_image_url_for,
    _visible_pulsanti_for_request,
)

logger = logging.getLogger(__name__)

# ── Helpers ───────────────────────────────────────────────────────────────────

def _greeting(now) -> str:
    h = now.hour
    if h < 12:
        return "Buongiorno"
    if h < 18:
        return "Buon pomeriggio"
    return "Buonasera"


def _date_label(now) -> str:
    giorni = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]
    mesi = [
        "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
        "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre",
    ]
    return f"{giorni[now.weekday()]} {now.day} {mesi[now.month - 1]} {now.year}"


def _safe_url(name: str) -> str:
    try:
        return reverse(name)
    except NoReverseMatch:
        return "#"


def _url_lista(name: str, _ancora: str = "", **params) -> str | None:
    """URL di un elenco filtrato per una tessera KPI; ``None`` se la pagina non esiste."""
    from urllib.parse import urlencode

    base = _safe_url(name)
    if base == "#":
        return None
    if params:
        base = f"{base}?{urlencode(params)}"
    return f"{base}#{_ancora}" if _ancora else base


def incidenti_elenco_locale() -> bool:
    """L'elenco incidenti legge il registro locale (le stesse righe contate dai KPI)?

    Con la lista SharePoint configurata l'elenco viene da un'altra fonte: i numeri
    calcolati sul registro locale non hanno un elenco che li riproduca.
    """
    try:
        from rilevazione_incidenti.views import _get_impostazioni, _use_local

        return bool(_use_local(_get_impostazioni()))
    except Exception:
        logger.exception("Home: fonte dell'elenco incidenti non leggibile")
        return False


def _puo_gestire_procedure(request) -> bool:
    try:
        from procedure_refresh.views import _can_manage

        return bool(_can_manage(request))
    except Exception:
        logger.exception("Home: permesso di gestione CN-SGI non leggibile")
        return False


# ── Catalogo moduli ───────────────────────────────────────────────────────────

_CATEGORIES = [
    {"key": "ops",   "label": "Operations",            "hint": "Eventi e ciclo di lavoro"},
    {"key": "hr",    "label": "Persone & sicurezza",   "hint": "Anagrafica, assenze, formazione, DPI"},
    {"key": "plant", "label": "Stabilimento",          "hint": "Asset, planimetria, fornitori"},
    {"key": "comp",  "label": "Compliance",            "hint": "Documenti, rifiuti, audit"},
    {"key": "sys",   "label": "Automazione & sistema", "hint": "Workflow, AI, ACL, amministrazione"},
    {"key": "secit", "label": "SOC IT - CN",           "hint": "Contatori, sicurezza IT"},
]

# url_name: nome URL Django (con namespace se presente), o "#" se non esiste ancora.
_MODULE_CATALOG: list[dict] = [
    # OPS
    {"id": "anomalie",    "cat": "ops",   "label": "Anomalie",              "sub": "Eventi e segnalazioni",      "tone": "danger",  "kpi_unit": "aperte",      "url_name": "gestione_anomalie_page",          "pulsante_aliases": ("anomalie", "gestione-anomalie"), "diretto": True},
    {"id": "ticket",      "cat": "ops",   "label": "Ticket",                "sub": "Interventi e richieste",     "tone": "warning", "kpi_unit": "attivi",      "url_name": "tickets:dashboard",               "pulsante_aliases": ("ticket", "tickets", "assistenza")},
    {"id": "task",        "cat": "ops",   "label": "Task / Kick-off",       "sub": "Attività di reparto",        "tone": "info",    "kpi_unit": "in corso",    "url_name": "tasks:list",                      "pulsante_aliases": ("task", "tasks", "vrf-kickoff", "kickoff")},
    {"id": "diario",      "cat": "ops",   "label": "Diario preposto",       "sub": "Giornale di sicurezza",      "tone": "warning", "kpi_unit": "da firmare",  "url_name": "diario_preposto:lista",           "pulsante_aliases": ("diario-preposto",)},
    {"id": "incidenti",   "cat": "ops",   "label": "Rilevazione incidenti", "sub": "Near miss e infortuni",      "tone": "danger",  "kpi_unit": "in analisi",  "url_name": "rilevazione_incidenti:lista",     "pulsante_aliases": ("rilevazione-incidenti", "incidenti")},
    {"id": "procedure",   "cat": "ops",   "label": "Refresh procedure",     "sub": "Letture da fare",       "tone": "info",    "kpi_unit": "da rivedere", "url_name": "procedure_refresh:my_assignments","pulsante_aliases": ("procedure-refresh", "refresh-procedure", "procedure")},
    # HR
    {"id": "anagrafica",  "cat": "hr",    "label": "Anagrafica HR",         "sub": "Dipendenti attivi",          "tone": "info",    "kpi_unit": "dipendenti",  "url_name": "anagrafica:index",                "pulsante_aliases": ("anagrafica", "dipendenti")},
    {"id": "assenze",     "cat": "hr",    "label": "Assenze",               "sub": "Ferie, malattia, permessi",  "tone": "warning", "kpi_unit": "oggi assenti","url_name": "assenze_menu",                    "pulsante_aliases": ("assenze", "assenza")},
    {"id": "timbri",      "cat": "hr",    "label": "Timbri",                "sub": "Timbri, firme e sigle",      "tone": "success", "kpi_unit": "attivi",    "url_name": "timbri:index",                    "pulsante_aliases": ("timbri",)},
    {"id": "formazione",  "cat": "hr",    "label": "Formazione",            "sub": "Corsi e aggiornamenti",      "tone": "warning", "kpi_unit": "scaduti",     "url_name": "anagrafica:index",                "pulsante_aliases": ("formazione",)},
    {"id": "dpi",         "cat": "hr",    "label": "DPI",                   "sub": "Consegne e firma",           "tone": "danger",  "kpi_unit": "da firmare",  "url_name": "dpi:dashboard",                   "pulsante_aliases": ("dpi", "dispositivi-protezione")},
    {"id": "sicurezza",   "cat": "hr",    "label": "Sorv. sanitaria",       "sub": "Visite mediche",             "tone": "danger",  "kpi_unit": "da pianific.","url_name": "anagrafica:index",                "pulsante_aliases": ("visite", "sicurezza", "sorveglianza-sanitaria")},
    {"id": "notizie",     "cat": "hr",    "label": "Notizie aziendali",     "sub": "Comunicazioni interne",      "tone": "info",    "kpi_unit": "nuove",       "url_name": "notizie_lista",                   "pulsante_aliases": ("notizie", "notizia", "news")},
    # PLANT
    {"id": "asset",       "cat": "plant", "label": "Attrezzature",          "sub": "Asset register",             "tone": "info",    "kpi_unit": "asset",       "url_name": "assets:asset_list",               "pulsante_aliases": ("asset", "assets", "attrezzature", "inventario")},
    {"id": "planimetria", "cat": "plant", "label": "Planimetria",           "sub": "Layout stabilimenti",        "tone": "info",    "kpi_unit": "reparti",     "url_name": "planimetria:mappa",               "pulsante_aliases": ("planimetria",)},
    {"id": "fornitori",   "cat": "plant", "label": "Fornitori",             "sub": "Anagrafica fornitori",       "tone": "info",    "kpi_unit": "attivi",      "url_name": "fornitori:index",                 "pulsante_aliases": ("fornitori", "fornitore")},
    {"id": "monitoring",  "cat": "plant", "label": "Monitoring",            "sub": "Telemetria di linea",        "tone": "success", "kpi_unit": "allarmi",     "url_name": "monitoring:dashboard",            "pulsante_aliases": ("monitoring",)},
    # COMP
    {"id": "rentri",      "cat": "comp",  "label": "Rentri",                "sub": "Tracciamento rifiuti",       "tone": "warning", "kpi_unit": "FIR",         "url_name": "rentri_menu",                     "pulsante_aliases": ("rentri",)},
    {"id": "documenti",   "cat": "comp",  "label": "Documenti",             "sub": "Contratti, ACL, audit",      "tone": "warning", "kpi_unit": "in attesa",   "url_name": "#",                               "pulsante_aliases": ("documenti",)},
    # SYS
    {"id": "automazioni", "cat": "sys",   "label": "Automazioni",           "sub": "Workflow designer",          "tone": "success", "kpi_unit": "flussi attivi","url_name": "automazioni:automazioni_settings","pulsante_aliases": ("automazioni",)},
    {"id": "ai",          "cat": "sys",   "label": "Assistente AI",         "sub": "Knowledge & helper",         "tone": "success", "kpi_unit": "online",      "url_name": "ai_assistant:chat",               "pulsante_aliases": ("ai-assistant", "assistente-ai")},
    {"id": "hubtools",    "cat": "sys",   "label": "Hub Tools",             "sub": "Branding & pulsanti",        "tone": "info",    "kpi_unit": "strumenti",   "url_name": "hub_tools:hub_index",             "pulsante_aliases": ("hub-tools",)},
    {"id": "admin",       "cat": "sys",   "label": "Admin portale",         "sub": "Utenze e impersonificaz.",   "tone": "info",    "kpi_unit": "riservato",   "url_name": "admin_portale:index",             "pulsante_aliases": ("admin", "admin-portale")},
    {"id": "permessi",    "cat": "sys",   "label": "Permessi e ruoli",      "sub": "ACL v2",                     "tone": "info",    "kpi_unit": "ruoli",       "url_name": "admin_portale:index",             "pulsante_aliases": ("permessi", "acl")},
    # SOC IT - CN
    {"id": "contatori",   "cat": "secit", "label": "Contatori IT",          "sub": "Stampanti, letture, consumabili", "tone": "info", "kpi_unit": "stampanti",   "url_name": "contatori:dashboard",             "pulsante_aliases": ("contatori",)},
    {"id": "security_center", "cat": "secit", "label": "Security Center",   "sub": "Alert, ticket, KPI sicurezza",    "tone": "danger", "kpi_unit": "alert",     "url_name": "security:dashboard",              "pulsante_aliases": ("security-center", "soc")},
]


# Tessera → moduli del registro permessi (core.permessi). Con il sistema dei ruoli
# attivo la tessera si vede se un ruolo della persona concede «vedere» su almeno
# uno di questi moduli. Tessera senza voce = solo amministratori.
_MODULE_PERMESSI: dict[str, tuple[str, ...]] = {
    "anomalie":        ("anomalie",),
    "ticket":          ("ticket_it", "ticket_manutenzione"),
    "task":            ("kickoff",),
    "diario":          ("diario_preposto",),
    "incidenti":       ("rilevazione_incidenti",),
    "procedure":       ("procedure",),
    "anagrafica":      ("anagrafica",),
    "assenze":         ("assenze",),
    "timbri":          ("timbri",),
    "formazione":      ("formazione",),
    "dpi":             ("dpi",),
    "sicurezza":       ("visite_mediche",),
    "notizie":         ("notizie",),
    "asset":           ("assets",),
    "planimetria":     ("planimetria",),
    "fornitori":       ("fornitori",),
    "monitoring":      ("piattaforma",),
    "rentri":          ("rentri",),
    "automazioni":     ("automazioni",),
    "ai":              ("assistente_ai",),
    "hubtools":        ("piattaforma",),
    "admin":           ("gestione_utenti",),
    "permessi":        ("gestione_utenti",),
    "contatori":       ("contatori",),
    "security_center": ("soc",),
}


def _mod_visibile_da_ruoli(request, mod: dict, is_admin: bool) -> bool:
    if is_admin:
        return True
    from core.permessi.motore import puo_fare

    return any(puo_fare(request, chiave, "vedere") for chiave in _MODULE_PERMESSI.get(mod["id"], ()))


def _sistema_ruoli_attivo() -> bool:
    try:
        from core.permessi.motore import sistema_ruoli_attivo

        return sistema_ruoli_attivo()
    except Exception:
        logger.exception("Home: stato del sistema dei ruoli non leggibile")
        return False


def _build_accessible_set(request) -> set[str]:
    """Slug set derivato dai pulsanti visibili all'utente — usato per ACL del module hub."""
    pulsanti = _visible_pulsanti_for_request(request)
    slugs: set[str] = set()
    for p in pulsanti:
        for val in (p.modulo, p.codice, p.label, p.url):
            s = str(val or "").lower().strip().strip("/").replace("-", "").replace("_", "").replace(" ", "")
            if s:
                slugs.add(s)
    return slugs


def _mod_is_accessible(mod: dict, user_slugs: set[str], is_admin: bool) -> bool:
    if is_admin:
        return True
    for alias in mod.get("pulsante_aliases", (mod["id"],)):
        normalized = alias.lower().replace("-", "").replace("_", "")
        if normalized in user_slugs:
            return True
    return False



def moduli_visibili(request, is_admin: bool) -> set[str]:
    """Id dei moduli del catalogo che l'utente può aprire: stessa regola delle tessere."""
    if _sistema_ruoli_attivo():
        return {spec["id"] for spec in _MODULE_CATALOG if _mod_visibile_da_ruoli(request, spec, is_admin)}
    accessible = _build_accessible_set(request)
    return {spec["id"] for spec in _MODULE_CATALOG if _mod_is_accessible(spec, accessible, is_admin)}

# ── Data layer ────────────────────────────────────────────────────────────────

def _first_kpi_value(tile_kpis: dict, module_id: str) -> int:
    """Estrae il primo conteggio KPI di un modulo da _tile_kpi_counts, 0 se assente."""
    rows = tile_kpis.get(module_id) or []
    if not rows:
        return 0
    value = rows[0].get("value")
    return int(value) if isinstance(value, (int, float)) else 0


def _priority_kpis(request, tile_kpis: dict | None = None) -> list[dict]:
    """4 KPI prioritari in hero. Riusa i conteggi già calcolati da
    _tile_kpi_counts (passati in tile_kpis) per evitare query duplicate.
    Il KPI 'Approvazioni' usa il modulo assenze (in approvazione)."""
    tile_kpis = tile_kpis or {}
    task_stats = (tile_kpis.get("task") or [])

    task_open = _first_kpi_value(tile_kpis, "task")
    # 'task' espone [in corso, scaduti]: lo scaduto è il secondo elemento.
    task_overdue = 0
    if len(task_stats) > 1 and isinstance(task_stats[1].get("value"), (int, float)):
        task_overdue = int(task_stats[1]["value"])

    anomalie_open = _first_kpi_value(tile_kpis, "anomalie")
    ticket_attivi = _first_kpi_value(tile_kpis, "ticket")
    approvazioni = _first_kpi_value(tile_kpis, "assenze")

    ticket_url = _safe_url("tickets:dashboard")
    anomalie_url = _safe_url("gestione_anomalie_page")
    # Dove il riquadro conosce la lista che riproduce il suo numero, la usa.
    task_url = (task_stats[0].get("url") if task_stats else None) or _safe_url("tasks:list")
    assenze_kpi = tile_kpis.get("assenze") or []
    assenze_url = (assenze_kpi[0].get("url") if assenze_kpi else None) or _safe_url("assenze_menu")

    return [
        {"tone": "red",    "icon_char": "⚠", "value": anomalie_open, "label": "Anomalie aperte", "sub": "aggiornato in tempo reale", "url": anomalie_url},
        {"tone": "orange", "icon_char": "🎫", "value": ticket_attivi, "label": "Ticket attivi",   "sub": "aggiornato in tempo reale", "url": ticket_url},
        {"tone": "blue",   "icon_char": "✔", "value": task_open,     "label": "Task in corso",   "sub": f"{task_overdue} scaduti",   "url": task_url},
        {"tone": "green",  "icon_char": "✓", "value": approvazioni,  "label": "Approvazioni",    "sub": "richieste in attesa",       "url": assenze_url},
    ]


_TUTTI = object()


def _ambito_kpi(request_user, is_admin: bool, chiave: str):
    """Di chi sono i dati che la tessera può contare.

    ``_TUTTI`` = tutta l'azienda (admin, sistema dei ruoli spento, ruolo con
    visibilità «tutti»); altrimenti l'insieme degli ``utenti.id`` visibili
    (sé stesso, più il team con «team»). Insieme vuoto = nessun dato.
    """
    if is_admin or request_user is None or not _sistema_ruoli_attivo():
        return _TUTTI
    from core.permessi.motore import utenti_visibili

    ids = utenti_visibili(request_user, chiave, "vedere")
    return _TUTTI if ids is None else ids


def _user_ids_da_legacy(legacy_ids) -> list[int]:
    from core.models import Profile

    return list(Profile.objects.filter(legacy_user_id__in=list(legacy_ids)).values_list("user_id", flat=True))


def _tile_kpi_counts_cached(legacy_user, is_admin: bool, request) -> dict:
    """``_tile_kpi_counts`` tenuto ``HOME_KPI_CACHE_SECONDS`` secondi per persona.

    I numeri dei riquadri costano decine di query a ogni apertura della home (in prod
    la pagina più aperta): un minuto e mezzo di ritardo sui contatori è accettabile,
    come la cache dei permessi. 0 = spenta. La chiave include l'utente legacy effettivo
    (impersonazione) e il giorno, così un cambio di data o di persona non riusa i numeri.
    """
    from django.core.cache import cache

    durata = int(getattr(settings, "HOME_KPI_CACHE_SECONDS", 90) or 0)
    if durata <= 0:
        return _tile_kpi_counts(legacy_user, is_admin, request_user=request.user, request=request)
    legacy_id = getattr(legacy_user, "id", None) or 0
    chiave = f"home:kpi:v1:{request.user.pk}:{legacy_id}:{int(bool(is_admin))}:{timezone.localdate().isoformat()}"
    try:
        trovato = cache.get(chiave)
    except Exception:
        trovato = None
    if isinstance(trovato, dict):
        return trovato
    valori = _tile_kpi_counts(legacy_user, is_admin, request_user=request.user, request=request)
    try:
        cache.set(chiave, valori, durata)
    except Exception:
        logger.warning("Home: contatori dei riquadri non salvati in cache", exc_info=True)
    return valori


def _tile_kpi_counts(legacy_user, is_admin: bool, request_user=None, request=None) -> dict:
    """Multi-KPI per tile. Returns dict[module_id, list[{value, unit, tone}]].
    Tutte le query sono lightweight e avvolte in try/except — un errore non blocca la home."""
    from datetime import timedelta
    from django.utils import timezone as tz

    today = tz.localdate()
    year_start = today.replace(month=1, day=1)
    days_30 = today + timedelta(days=30)
    week_ago = today - timedelta(days=7)

    out: dict = {}

    # ── ANOMALIE ──────────────────────────────────────────────────────
    try:
        # Conteggio pieno con lo stesso ambito dell'elenco anomalie: la lista del
        # widget è troncata (MAX_BOARD_WIDGET_ITEMS) e non va mai contata.
        if request is not None:
            from anomalie.views import conta_anomalie_aperte_visibili

            out["anomalie"] = [
                # «Con aperte» è il filtro dell'elenco OP: stesse anomalie, stesso ambito.
                {"value": conta_anomalie_aperte_visibili(request), "unit": "aperte", "tone": "danger",
                 "url": _url_lista("gestione_anomalie_page", filter="aperte")},
            ]
    # Un riquadro che si rompe non deve far cadere la home — ma se sparisce in
    # silenzio e' indistinguibile da "nessun dato", e nessuno lo scopre mai.
    except Exception:
        logger.exception("Home: riquadro «Anomalie» non calcolato")

    # ── TICKET ────────────────────────────────────────────────────────
    try:
        from tickets.models import Ticket
        from tickets.views import STATI_ATTIVI_KPI

        legacy_user_id = int(legacy_user.id) if legacy_user else None
        if is_admin:
            qs = Ticket.objects.all()
        else:
            qs = _board_related_tickets_queryset(request_user, legacy_user, legacy_user_id)
        # «Attivi» = aperti o in carico: la stessa regola del filtro ``?attivi=1`` dell'elenco
        # (prima si contavano solo gli aperti, con l'etichetta «attivi»).
        attivi = qs.filter(stato__in=STATI_ATTIVI_KPI).count()
        kpi_ticket = {"value": attivi, "unit": "attivi", "tone": "warning"}
        if is_admin:
            # Solo chi vede tutta l'azienda: l'elenco «Ticket» mostra lo stesso insieme.
            # Il numero di chi non è admin comprende anche i ticket seguiti come tecnico,
            # che nessun elenco riproduce: resta senza link.
            kpi_ticket["url"] = _url_lista("tickets:elenco", attivi="1")
        out["ticket"] = [kpi_ticket]
    except Exception:
        logger.exception("Home: riquadro «Ticket» non calcolato")

    # ── TASK ──────────────────────────────────────────────────────────
    try:
        uid = int(legacy_user.id) if legacy_user else None
        td = _board_data_tasks(uid, {"filter_status": "open", "max_items": 1})
        s = td.get("stats", {})
        scaduti = s.get("overdue", 0)
        out["task"] = [
            {"value": s.get("todo", 0) + s.get("in_progress", 0), "unit": "in corso", "tone": "info"},
            {"value": scaduti, "unit": "scaduti", "tone": "danger" if scaduti else "info"},
        ]
        if td.get("user_id"):
            # Elenco attività con lo stesso insieme del numero: aperte assegnate alla persona.
            out["task"][0]["url"] = f"{reverse('tasks:list')}?mine=0&assigned_to={td['user_id']}&open=on"
            # «Scaduti»: stessa condizione del filtro «Solo scadute» dell'elenco.
            out["task"][1]["url"] = f"{reverse('tasks:list')}?mine=0&assigned_to={td['user_id']}&overdue=on"
    except Exception:
        logger.exception("Home: riquadro «Task» non calcolato")

    # ── DIARIO PREPOSTO ───────────────────────────────────────────────
    try:
        from diario_preposto.cruscotto import filtra_vista
        from diario_preposto.models import SegnalazionePreposto
        qs_diario = SegnalazionePreposto.objects.attive()
        ambito = _ambito_kpi(request_user, is_admin, "diario_preposto")
        if ambito is not _TUTTI:
            # Stessa regola del registro (``diario_preposto.views._filtra_visibili``).
            qs_diario = qs_diario.filter(creato_da_id__in=_user_ids_da_legacy(ambito))
        # «Ultimi 7 giorni» e «ultimi 30 giorni» con ``filtra_vista``: le stesse righe che
        # il registro mostra con ``?vista=7g`` / ``?vista=30g`` (prima «questa settimana»
        # contava 8 giorni e non aveva un elenco corrispondente). «Oggi» non ha una vista
        # nel registro: resta un numero informativo.
        out["diario"] = [
            {"value": filtra_vista(qs_diario, "7g", oggi=today).count(),
             "unit": "ultimi 7 giorni", "tone": "warning",
             "url": _url_lista("diario_preposto:lista", "dp-elenco", vista="7g")},
            {"value": filtra_vista(qs_diario, "30g", oggi=today).count(),
             "unit": "ultimi 30 giorni", "tone": "info",
             "url": _url_lista("diario_preposto:lista", "dp-elenco", vista="30g")},
            {"value": qs_diario.filter(data_segnalazione__date=today).count(),
             "unit": "oggi", "tone": "info"},
        ]
    except Exception:
        logger.exception("Home: riquadro «Diario preposto» non calcolato")

    # ── INCIDENTI ─────────────────────────────────────────────────────
    try:
        from rilevazione_incidenti.models import RilevazioneIncidente
        qs_inc = RilevazioneIncidente.objects.all()
        ambito = _ambito_kpi(request_user, is_admin, "rilevazione_incidenti")
        if ambito is not _TUTTI:
            qs_inc = qs_inc.filter(segnalato_da_legacy_id__in=list(ambito))
        aperti = qs_inc.filter(chiusura_rspp=False).count()
        # Solo l'anno in corso (prima contava anche le date future): come il filtro ``?anno=``.
        anno = qs_inc.filter(
            data_segnalazione__date__gte=year_start,
            data_segnalazione__date__lt=year_start.replace(year=today.year + 1),
        ).count()
        out["incidenti"] = [
            {"value": aperti, "unit": "in analisi", "tone": "danger"},
            {"value": anno, "unit": str(today.year), "tone": "warning"},
        ]
        if incidenti_elenco_locale():
            # L'elenco legge le stesse righe (stesso ambito per autore) solo con il registro
            # locale: con la lista SharePoint i numeri verrebbero da un'altra fonte.
            out["incidenti"][0]["url"] = _url_lista("rilevazione_incidenti:lista", "sic-elenco", stato="IN_ANALISI")
            out["incidenti"][1]["url"] = _url_lista("rilevazione_incidenti:lista", "sic-elenco", anno=today.year)
    except Exception:
        logger.exception("Home: riquadro «Incidenti» non calcolato")

    # ── PROCEDURE REFRESH ─────────────────────────────────────────────
    try:
        from procedure_refresh.models import CampaignStatus, ProcedureAssignment, ProcedureCampaign
        from procedure_refresh.views import conteggi_assegnazioni

        qs_proc = ProcedureAssignment.objects.exclude(campaign__status=CampaignStatus.DRAFT)
        ambito = _ambito_kpi(request_user, is_admin, "procedure")
        if ambito is not _TUTTI:
            qs_proc = qs_proc.filter(user_id__in=_user_ids_da_legacy(ambito))
        # Stessi conteggi del report «Tutte le sessioni» (``conteggi_assegnazioni``): «in
        # attesa» = da leggere non scadute (anche quelle già aperte), «scadute» = scadute
        # adesso. Prima «da rivedere» sommava assegnate e scadute e saltava le aperte.
        conteggi = conteggi_assegnazioni(qs_proc, today)
        campagne = ProcedureCampaign.objects.filter(status=CampaignStatus.PUBLISHED).count()
        out["procedure"] = [
            {"value": conteggi["pending"], "unit": "letture in attesa", "tone": "warning"},
            {"value": conteggi["overdue"], "unit": "scadute", "tone": "danger" if conteggi["overdue"] else "info"},
            {"value": campagne, "unit": "campagne attive", "tone": "info"},
        ]
        if ambito is _TUTTI and request is not None and _puo_gestire_procedure(request):
            # Il report elenca le letture di tutta l'azienda: solo a chi lo può aprire
            # e ha un numero non ristretto al proprio ambito.
            out["procedure"][0]["url"] = _url_lista(
                "procedure_refresh:report_campaign", camp_id="tutte", stato="in_attesa")
            out["procedure"][1]["url"] = _url_lista(
                "procedure_refresh:report_campaign", camp_id="tutte", stato="scadute")
            out["procedure"][2]["url"] = _url_lista(
                "procedure_refresh:campaign_list", stato=CampaignStatus.PUBLISHED.value)
    except Exception:
        logger.exception("Home: riquadro «Procedure» non calcolato")

    # ── ANAGRAFICA HR ─────────────────────────────────────────────────
    # Solo admin: conta tutti i dipendenti attivi. Per non-admin il tile
    # mostra il valore placeholder dal catalogo (value=None).
    if is_admin:
        try:
            if request is not None:
                # Stessa funzione della tessera «Attivi» dell'elenco dipendenti e del suo
                # filtro ``?stato=attivi``: senza cessati, senza doppioni, senza chi è fuori
                # conteggio. Prima era una query a parte sulla tabella legacy.
                from anagrafica.views.dipendenti import build_dipendenti_rows, riepilogo_stati_dipendenti

                in_forza = riepilogo_stati_dipendenti(build_dipendenti_rows(request, apply_filters=False))["attivi"]
                out["anagrafica"] = [
                    {"value": in_forza, "unit": "in forza", "tone": "info",
                     "url": _url_lista("anagrafica:dipendenti_list", "elenco", stato="attivi", vf="0")},
                ]
            else:
                from django.db import connections
                from anagrafica.services.conteggi_organico import esclusi_dai_conteggi_ids
                with connections["default"].cursor() as cur:
                    cur.execute("SELECT id FROM anagrafica_dipendenti WHERE COALESCE(attivo,1) = 1")
                    attivi = {int(r[0]) for r in cur.fetchall()}
                # Chi e' escluso dai conteggi dell'organico (CEO, RSPP esterno) non si conta.
                out["anagrafica"] = [
                    {"value": len(attivi - esclusi_dai_conteggi_ids()), "unit": "in forza", "tone": "info"},
                ]
        except Exception:
            logger.exception("Home: riquadro «Anagrafica» non calcolato")

    # ── ASSENZE ───────────────────────────────────────────────────────
    try:
        # Conteggio pieno, stesso perimetro della coda di approvazione: chi vede
        # tutto (admin/amministrazione) conta tutte le attese, il capo le sue —
        # con la stessa funzione del badge in alto, non con la lista troncata.
        if legacy_user:
            ruolo = str(getattr(legacy_user, "ruolo", "") or "").strip().upper()
            # Link alla coda della dashboard segnalazioni solo se la persona può aprirla
            # con lo stesso perimetro del numero; altrimenti resta il menu assenze.
            view_scope = ""
            if request is not None:
                try:
                    from assenze.views._helpers import _assenze_permissions

                    view_scope = str(_assenze_permissions(request).get("view_scope") or "")
                except Exception:
                    view_scope = ""
            url_coda = None
            if is_admin or ruolo in ("AMMINISTRAZIONE", "ADMIN"):
                from assenze.views import count_all_pending

                in_attesa = count_all_pending()
                # Coda aziendale: conta con count_all_pending.
                if view_scope == "all":
                    url_coda = f"{reverse('assenze_car_dashboard')}?scope=all#in-attesa"
            else:
                from core.context_processors import _count_car_pending

                in_attesa = _count_car_pending(int(legacy_user.id), legacy_user=legacy_user)
                # Coda del capo: count_pending_for_manager, la stessa della pagina.
                if view_scope in ("all", "reparto"):
                    url_coda = f"{reverse('assenze_car_dashboard')}#in-attesa"
            out["assenze"] = [
                {"value": in_attesa, "unit": "in approvazione", "tone": "warning", "url": url_coda},
            ]
    except Exception:
        logger.exception("Home: riquadro «Assenze» non calcolato")

    # ── TIMBRI ────────────────────────────────────────────────────────
    try:
        from timbri.models import RegistroTimbro
        from timbri.views import _legacy_employee_rows

        # Come la tessera «Record attivi» del registro timbri: i record attivi delle persone
        # in elenco (un record il cui operatore non è più in anagrafica lì non compare).
        in_elenco = {int(r.get("id") or 0) for r in _legacy_employee_rows()} - {0}
        record_attivi = sum(
            1
            for lid in RegistroTimbro.objects.filter(is_attivo=True, is_archived=False)
            .values_list("operatore__legacy_anagrafica_id", flat=True)
            if lid and int(lid) in in_elenco
        )
        out["timbri"] = [
            {"value": record_attivi, "unit": "record attivi", "tone": "success",
             "url": _url_lista("timbri:index", stato="attivi")},
        ]
    except Exception:
        logger.exception("Home: riquadro «Timbri» non calcolato")

    # ── FORMAZIONE ────────────────────────────────────────────────────
    # Solo admin: dati HR aggregati (qualifiche scadute di tutti i dipendenti).
    if is_admin:
        try:
            from anagrafica.models import DipendenteQualifica
            qs_scadute = DipendenteQualifica.objects.filter(data_scadenza__isnull=False, data_scadenza__lt=today)
            qs_in_scad = DipendenteQualifica.objects.filter(data_scadenza__gte=today, data_scadenza__lte=days_30)
            if request is not None:
                # Stessa regola dello scadenzario qualifiche (``_qualifica_nel_perimetro``): solo
                # la qualifica corrente per persona e tipo, senza i cessati. Prima si contavano
                # anche le righe superate da un rinnovo e quelle degli ex dipendenti.
                from anagrafica.views.qualifiche import _qualifica_nel_perimetro

                from anagrafica.services.requisiti import qualifica_da_seguire

                perimetro = _qualifica_nel_perimetro(request)
                serve = qualifica_da_seguire(today)

                def conta(q):  # corrente, in forza e richiesta oggi (ruolo in essere, mansione, processi)
                    return perimetro(q) and serve(q.legacy_anagrafica_id, q.tipo_id)
                out["formazione"] = [
                    {"value": sum(1 for q in qs_scadute if conta(q)), "unit": "qualifiche scadute", "tone": "danger",
                     "url": _url_lista("anagrafica:qualifiche_scadenzario", stato="scaduta")},
                    {"value": sum(1 for q in qs_in_scad if conta(q)), "unit": "in scadenza 30gg", "tone": "warning",
                     "url": _url_lista("anagrafica:qualifiche_scadenzario", stato="30")},
                ]
            else:
                out["formazione"] = [
                    {"value": qs_scadute.count(), "unit": "qualifiche scadute", "tone": "danger"},
                    {"value": qs_in_scad.count(), "unit": "in scadenza 30gg", "tone": "warning"},
                ]
        except Exception:
            logger.exception("Home: riquadro «Formazione» non calcolato")

    # ── VISITE MEDICHE (sicurezza) ────────────────────────────────────
    # Solo admin: dati sanitari aggregati su tutti i dipendenti.
    if is_admin:
        try:
            from anagrafica.models import VisitaMedica
            from anagrafica.services.visite import ultime_visite_correnti_ids
            from anagrafica.views._helpers import _cessati_legacy_ids

            # Come il cruscotto «Visite mediche» e lo scadenzario a cui porta: solo l'ultima
            # visita per persona e tipo, senza i cessati, finestra di 60 giorni. Prima si
            # contavano anche le visite storiche già rinnovate, su 30 giorni.
            correnti = VisitaMedica.objects.filter(id__in=ultime_visite_correnti_ids()).exclude(
                legacy_anagrafica_id__in=_cessati_legacy_ids())
            scadute_v = correnti.filter(data_scadenza__isnull=False, data_scadenza__lt=today).count()
            in_scad_v = correnti.filter(
                data_scadenza__isnull=False, data_scadenza__range=[today, today + timedelta(days=60)]
            ).count()
            out["sicurezza"] = [
                {"value": scadute_v, "unit": "visite scadute", "tone": "danger",
                 "url": _url_lista("anagrafica:scadenzario", tipo="visita", stato="scaduta")},
                {"value": in_scad_v, "unit": "in scadenza 60gg", "tone": "warning",
                 "url": _url_lista("anagrafica:scadenzario", tipo="visita", stato="60")},
            ]
        except Exception:
            logger.exception("Home: riquadro «Visite mediche» non calcolato")

    # ── NOTIZIE ───────────────────────────────────────────────────────
    try:
        from notizie.models import STATO_PUBBLICATA, Notizia
        if request is not None:
            # Le notizie che la persona trova nella pagina Notizie (stesso filtro di pubblico):
            # prima si contavano tutte le pubblicate, anche quelle riservate ad altri ruoli.
            from notizie.views import _get_legacy_role_id, _notizie_visibili

            visibili = _notizie_visibili(_get_legacy_role_id(request))
            limite = tz.now() - timedelta(days=7)
            nuove = sum(1 for n in visibili if n.pubblicato_il and n.pubblicato_il >= limite)
            out["notizie"] = [
                {"value": len(visibili), "unit": "pubblicate", "tone": "info", "url": _url_lista("notizie_lista")},
                # «Ultima settimana»: la pagina Notizie non ha un filtro per data, resta informativo.
                {"value": nuove, "unit": "ultima settimana", "tone": "success" if nuove else "info"},
            ]
        else:
            pubblicate = Notizia.objects.filter(stato=STATO_PUBBLICATA).count()
            nuove = Notizia.objects.filter(stato=STATO_PUBBLICATA, pubblicato_il__gte=week_ago).count()
            out["notizie"] = [
                {"value": pubblicate, "unit": "pubblicate", "tone": "info"},
                {"value": nuove, "unit": "ultima settimana", "tone": "success" if nuove else "info"},
            ]
    except Exception:
        logger.exception("Home: riquadro «Notizie» non calcolato")

    # ── ASSET (attrezzature) ──────────────────────────────────────────
    try:
        from assets.models import Asset
        _uid = int(legacy_user.id) if legacy_user else None
        if is_admin:
            # Chi vede tutto l'inventario: il filtro «Stato» dell'elenco asset mostra le stesse righe.
            # Il ramo «assegnati a me» qui sotto non ha un elenco corrispondente: senza link.
            out["asset"] = [
                {"value": Asset.objects.filter(status=Asset.STATUS_IN_USE).count(), "unit": "in uso", "tone": "info",
                 "url": _url_lista("assets:asset_list", status=Asset.STATUS_IN_USE)},
                {"value": Asset.objects.filter(status=Asset.STATUS_IN_REPAIR).count(), "unit": "in riparazione",
                 "tone": "warning", "url": _url_lista("assets:asset_list", status=Asset.STATUS_IN_REPAIR)},
            ]
        elif _uid:
            qs_mine = Asset.objects.filter(assigned_legacy_user_id=_uid)
            out["asset"] = [
                {"value": qs_mine.count(), "unit": "assegnati", "tone": "info"},
                {"value": qs_mine.filter(status="IN_USE").count(), "unit": "in uso", "tone": "info"},
            ]
    except Exception:
        logger.exception("Home: riquadro «Asset» non calcolato")

    # ── FORNITORI ─────────────────────────────────────────────────────
    try:
        from anagrafica.models import Fornitore
        out["fornitori"] = [
            {"value": Fornitore.objects.filter(is_active=True).count(), "unit": "attivi", "tone": "info",
             "url": _url_lista("fornitori:fornitori_list", attivi="1")},
        ]
    except Exception:
        logger.exception("Home: riquadro «Fornitori» non calcolato")

    # ── AUTOMAZIONI ───────────────────────────────────────────────────
    try:
        from automazioni.models import AutomationRule, AutomationRunLog
        attive = AutomationRule.objects.filter(is_active=True, is_draft=False).count()
        # Ultime 24 ore, come il filtro ``recent=24h`` del registro esecuzioni (che non ha un
        # filtro «oggi»): prima era «eseguiti oggi», senza un elenco che lo riproducesse.
        eseguiti = AutomationRunLog.objects.filter(
            started_at__gte=tz.now() - timedelta(hours=24), is_test=False, status="success"
        ).count()
        out["automazioni"] = [
            {"value": attive, "unit": "flussi attivi", "tone": "success",
             "url": _url_lista("automazioni:automazioni_rule_list", is_active="true", is_draft="false")},
            {"value": eseguiti, "unit": "eseguiti nelle 24 ore", "tone": "info",
             "url": _url_lista("automazioni:automazioni_run_log_list", status="success", is_test="false",
                               recent="24h")},
        ]
    except Exception:
        logger.exception("Home: riquadro «Automazioni» non calcolato")

    # ── RENTRI ────────────────────────────────────────────────────────
    try:
        from rentri.views import _scadenzario_buckets

        # Le stesse sezioni dello scadenzario RENTRI («Da comunicare», «FIR mancante»): prima
        # i FIR mancanti contavano anche le rettifiche (R) e le registrazioni annullate.
        sezioni = {b["key"]: len(b["rows"]) for b in _scadenzario_buckets(today)}
        fir = sezioni.get("fir", 0)
        url_scadenzario = _url_lista("rentri_scadenzario")
        out["rentri"] = [
            {"value": sezioni.get("comunicare", 0), "unit": "da comunicare RENTRI", "tone": "warning",
             "url": url_scadenzario},
            {"value": fir, "unit": "FIR mancanti", "tone": "danger" if fir else "info", "url": url_scadenzario},
        ]
    except Exception:
        logger.exception("Home: riquadro «RENTRI» non calcolato")

    # ── PLANIMETRIA ───────────────────────────────────────────────────
    try:
        from anagrafica.models import Reparto
        out["planimetria"] = [
            {"value": Reparto.objects.count(), "unit": "reparti", "tone": "info"},
        ]
    except Exception:
        logger.exception("Home: riquadro «Planimetria» non calcolato")

    # ── UTENTI (admin) ────────────────────────────────────────────────
    try:
        if is_admin:
            # Gli utenti del portale dell'elenco «Utenti» (filtro «Attivo: sì»): prima si
            # contavano gli account Django, che quell'elenco non mostra.
            from core.legacy_models import UtenteLegacy

            out["admin"] = [
                {"value": UtenteLegacy.objects.filter(attivo=True).count(), "unit": "utenti attivi", "tone": "info",
                 "url": _url_lista("admin_portale:utenti_list", attivo="1")},
            ]
        else:
            from django.contrib.auth import get_user_model
            User = get_user_model()
            out["admin"] = [
                {"value": User.objects.filter(is_active=True).count(), "unit": "utenti attivi", "tone": "info"},
            ]
    except Exception:
        logger.exception("Home: riquadro «Utenti» non calcolato")

    # ── PULSANTI (hubtools) ───────────────────────────────────────────
    try:
        from core.models import NavigationItem
        out["hubtools"] = [
            {"value": NavigationItem.objects.filter(is_visible=True).count(),
             "unit": "pulsanti attivi", "tone": "info"},
        ]
    except Exception:
        logger.exception("Home: riquadro «Pulsanti» non calcolato")

    # Moduli i cui dati non hanno un proprietario: il totale aziendale lo vede
    # solo chi ha visibilità «tutti»; gli altri vedono la tessera senza numero.
    for tessera, chiave in (("timbri", "timbri"), ("rentri", "rentri"), ("automazioni", "automazioni")):
        if tessera in out and _ambito_kpi(request_user, is_admin, chiave) is not _TUTTI:
            del out[tessera]

    return out


def _module_groups(request, accessible_set: set[str], is_admin: bool,
                   image_lookup: dict, kpi_counts: dict | None = None) -> list[dict]:
    kpi_counts = kpi_counts or {}
    # Sistema dei ruoli attivo: decidono i ruoli (come nel resto del portale),
    # non più i Pulsanti abilitati sul ruolo legacy.
    da_ruoli = _sistema_ruoli_attivo()
    groups = []
    for cat in _CATEGORIES:
        modules = []
        accessible_count = 0
        for spec in _MODULE_CATALOG:
            if spec["cat"] != cat["key"]:
                continue
            if da_ruoli:
                can = _mod_visibile_da_ruoli(request, spec, is_admin)
            else:
                can = _mod_is_accessible(spec, accessible_set, is_admin)
            if not can:
                continue
            url = _safe_url(spec["url_name"]) if spec["url_name"] != "#" else "#"
            icon_image = _module_image_url_for(image_lookup, *spec["pulsante_aliases"])
            # kpis: list[{value, unit, tone}] — multi-KPI per tile
            raw_kpis: list = kpi_counts.get(spec["id"]) or []
            if not raw_kpis and spec.get("kpi_unit"):
                raw_kpis = [{"value": None, "unit": spec["kpi_unit"], "tone": spec.get("tone", "info")}]
            first = raw_kpis[0] if raw_kpis else {}
            modules.append({
                "id":         spec["id"],
                "label":      spec["label"],
                "sub":        spec["sub"],
                "icon":       None,
                "icon_image": icon_image,
                "tone":       spec["tone"],
                "url":        url,
                # Tessera che apre subito il modulo, senza il pannello «Vai al modulo».
                "diretto":    bool(spec.get("diretto")) and url != "#",
                "accessible": can,
                "kpis":       raw_kpis,
                "kpi_value":  first.get("value"),
                "kpi_unit":   first.get("unit"),
            })
            if can:
                accessible_count += 1
        if modules:
            groups.append({
                "key":             cat["key"],
                "label":          cat["label"],
                "hint":           cat["hint"],
                "modules":        modules,
                "total":          len(modules),
                "accessible_count": accessible_count,
            })
    return groups


def _my_tasks(request) -> list[dict]:
    """Task assegnati all'utente — ticket aperti con scadenza."""
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    legacy_user_id = int(legacy_user.id) if legacy_user else None
    data = _board_data_tasks(legacy_user_id, {"filter_status": "open", "max_items": 5})
    out = []
    for t in data.get("items", []):
        tone = "danger" if t.get("is_overdue") else ("warning" if t.get("priority") in ("H", "high", "Alta") else "info")
        url = _safe_url("tickets:dashboard")
        out.append({
            "code":     f"T-{t['id']}",
            "title":    t["title"],
            "due":      t.get("due_date") or "—",
            "priority": t.get("priority_label") or t.get("priority") or "—",
            "tone":     tone,
            "url":      url,
        })
    return out


def _pending_approvals(request) -> list[dict]:
    """Assenze in attesa di approvazione (CAR / admin)."""
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    raw = _board_data_assenze_da_approvare(legacy_user, is_admin, {"max_items": 6})
    out = []
    for i, a in enumerate(raw):
        out.append({
            "id":        i,
            "code":      f"CAR-{i:04d}",
            "title":     f"{a.get('tipo', '')} · {a.get('inizio', '')}",
            "requester": a.get("dipendente", ""),
            "category":  "Assenze",
            "url":       _safe_url("assenze_gestione"),
            "approve_url": None,
            "reject_url":  None,
        })
    return out


def _anomalie_aperte(request) -> list[dict]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    raw = _board_data_anomalie(legacy_user, is_admin, {"max_items": 5, "solo_aperte": True})
    url_base = _safe_url("gestione_anomalie_page")
    out = []
    for a in raw:
        out.append({
            "code":    f"A-{a['id']}",
            "title":   a.get("seriale") or "Anomalia",
            "area":    a.get("operatore") or "—",
            "elapsed": "—",
            "tone":    "warning",
            "status":  a.get("avanzamento") or "Aperta",
            "url":     url_base,
        })
    return out


def _calendar_week(request) -> list[dict]:
    today = timezone.localdate()
    start = today - timedelta(days=today.weekday())
    days = []
    for i in range(7):
        d = start + timedelta(days=i)
        days.append({
            "day":          ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"][i],
            "num":          d.day,
            "iso":          d.isoformat(),
            "is_today":     d == today,
            "is_weekend":   i >= 5,
            "absent_count": 0,  # TODO: count assenze approvate per il giorno
        })
    return days


def _news_items(request) -> list[dict]:
    """Ultime 5 notizie pubblicate che l'utente può leggere (stesso filtro
    di pubblico della pagina Notizie)."""
    try:
        from notizie.views import _get_legacy_role_id, _notizie_visibili

        visibili = _notizie_visibili(_get_legacy_role_id(request))
        visibili.sort(key=lambda n: n.pubblicato_il or n.created_at, reverse=True)
        url_base = _safe_url("notizie_lista")
        oggi = timezone.localdate()
        out = []
        for n in visibili[:5]:
            quando = n.pubblicato_il or n.created_at
            giorni = (oggi - timezone.localtime(quando).date()).days if quando else None
            if giorni is None:
                ago = ""
            elif giorni <= 0:
                ago = "oggi"
            elif giorni == 1:
                ago = "ieri"
            else:
                ago = f"{giorni} giorni fa"
            out.append({
                "title":  str(n.titolo or ""),
                "source": "Obbligatoria" if n.obbligatoria else "",
                "ago":    ago,
                "url":    url_base,
            })
        return out
    except Exception:
        logger.exception("Home: news non calcolate")
        return []


def _activity_items(request) -> list[dict]:
    """Attività recenti — placeholder (TODO: audit trail)."""
    return []


def _safety_kpis(request) -> list[dict]:
    """KPI sicurezza — placeholder (TODO: da rilevazione_incidenti)."""
    return []


def _system_status(request) -> list[dict]:
    """Stato servizi — placeholder (TODO: ping ACL/Graph/LDAP)."""
    return []


def _active_role(legacy_user) -> dict:
    from core.context_processors import ruolo_da_mostrare

    ruolo = ruolo_da_mostrare(legacy_user)
    # Ruolo in azienda «CAR · Caporeparto»: sigla e nome sono già lì.
    if " · " in ruolo:
        code, label = ruolo.split(" · ", 1)
        return {"code": code.strip()[:4].upper(), "label": label.strip()}
    _map = {
        "AMMINISTRAZIONE": ("IT", "Amministratore"),
        "ADMIN":           ("IT", "Amministratore"),
        "CAR":             ("CR", "Capo Reparto"),
        "CAPO REPARTO":    ("CR", "Capo Reparto"),
        "DIRETTORE":       ("DIR", "Direzione"),
        "HR":              ("HR", "HR Specialist"),
        "PREPOSTO":        ("PR", "Preposto"),
        "OPERATORE":       ("OP", "Operatore"),
    }
    code, label = _map.get(ruolo.upper(), (ruolo[:3].upper() or "?", ruolo or "Utente"))
    return {"code": code, "label": label}


def _active_unit(legacy_user_id) -> str | None:
    try:
        from core.models import UserExtraInfo
        extra = UserExtraInfo.objects.filter(legacy_user_id=legacy_user_id).first()
        return str(extra.reparto or "") or None if extra else None
    except Exception:
        return None


# Azioni rapide della colonna «polso». Ogni voce dichiara la tessera del catalogo
# (regola legacy: Pulsanti del ruolo) e i permessi che la aprono col sistema dei
# ruoli (basta uno). Senza tessera/permessi = sempre visibile (pagine personali).
# Si mostrano le prime HOME_AZIONI_MAX che la persona può davvero usare.
_AZIONI_RAPIDE: list[dict] = [
    {"code": "mie_attivita", "label": "Le mie attività",       "url_name": "mie_attivita"},
    {"code": "scadenzario", "label": "Scadenzario",           "url_name": "scadenze_globali"},
    {"code": "anomalia", "label": "Segnala anomalia",      "url_name": "apertura_segnalazione",     "mod": "anomalie",   "perm": (("anomalie", "creare"),)},
    {"code": "ticket", "label": "Nuovo ticket",          "url_name": "tickets:nuovo",             "mod": "ticket",     "perm": (("ticket_it", "creare"), ("ticket_manutenzione", "creare"))},
    {"code": "permesso", "label": "Richiedi permesso",     "url_name": "assenze_richiesta",         "mod": "assenze",    "perm": (("assenze", "creare"),)},
    {"code": "near_miss", "label": "Segnala near miss",     "url_name": "rilevazione_incidenti:nuovo", "mod": "incidenti", "perm": (("rilevazione_incidenti", "creare"),)},
    {"code": "diario", "label": "Nuova voce di diario",  "url_name": "diario_preposto:nuovo",     "mod": "diario",     "perm": (("diario_preposto", "creare"),)},
    {"code": "task", "label": "Nuovo task",            "url_name": "tasks:create",              "mod": "task",       "perm": (("kickoff", "creare"),)},
    {"code": "dpi", "label": "Richiedi DPI",          "url_name": "dpi:nuova",                 "mod": "dpi",        "perm": (("dpi", "creare"),)},
    {"code": "assistente", "label": "Chiedi all'assistente", "url_name": "ai_assistant:chat",         "mod": "ai",         "perm": (("assistente_ai", "vedere"),)},
]
HOME_AZIONI_MAX = 6


def _azione_consentita(request, spec: dict, is_admin: bool, da_ruoli: bool, visibili: set[str] | None) -> bool:
    if is_admin or not spec.get("mod"):
        return True
    if da_ruoli:
        from core.permessi.motore import puo_fare

        return any(puo_fare(request, chiave, azione) for chiave, azione in spec.get("perm", ()))
    return visibili is not None and spec["mod"] in visibili


def _header_actions(request, is_admin: bool = False) -> list[dict]:
    """Azioni rapide filtrate su ciò che la persona può aprire (stessa regola delle tessere)."""
    da_ruoli = _sistema_ruoli_attivo()
    visibili = None if (da_ruoli or is_admin) else moduli_visibili(request, is_admin)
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
        if not ok:
            continue
        out.append({"label": spec["label"], "href": href, "variant": "primary" if not out else "ghost"})
        if len(out) >= HOME_AZIONI_MAX:
            break
    return out


# ── Bacheca "Documenti & Collegamenti" ────────────────────────────────────────

BACHECA_PREVIEW_PER_CATEGORY = 4

_KIND_LABEL = {HubLink.KIND_FILE: "File", HubLink.KIND_URL: "Link", HubLink.KIND_INTERNAL: "Interna"}


BACHECA_VERSIONE_KEY = "home:bacheca:versione"


def bacheca_cache_invalida(**_kwargs) -> None:
    """Nuova versione della cache della bacheca (al salvataggio di documenti e categorie).

    La versione sta nella cache condivisa: vale per tutti i processi IIS."""
    from django.core.cache import cache

    try:
        cache.set(BACHECA_VERSIONE_KEY, int(cache.get(BACHECA_VERSIONE_KEY) or 0) + 1, None)
    except Exception:
        logger.warning("Bacheca: versione della cache non aggiornata", exc_info=True)


def _documenti_collegamenti(request, preview: bool = True, sezione: str | None = None) -> list[dict]:
    """Sezione Documenti & Collegamenti per la home / pagina bacheca.

    ``sezione`` restringe alle categorie di quella sezione (la home passa
    «documenti»: le categorie self-help hanno il loro scaffale).

    Il risultato dipende solo da ruolo e amministratore: in cache
    ``HOME_BACHECA_CACHE_SECONDS`` (default 300), svuotata a ogni modifica di
    documenti e categorie (``bacheca_cache_invalida``).
    """
    from django.core.cache import cache

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    role_id = getattr(legacy_user, "ruolo_id", None)
    durata = int(getattr(settings, "HOME_BACHECA_CACHE_SECONDS", 300) or 0)
    if durata <= 0:
        return _documenti_collegamenti_calcola(role_id, is_admin, preview, sezione)
    try:
        versione = int(cache.get(BACHECA_VERSIONE_KEY) or 0)
        chiave = f"home:bacheca:v{versione}:{role_id}:{int(bool(is_admin))}:{int(bool(preview))}:{sezione or ''}"
        trovato = cache.get(chiave)
    except Exception:
        chiave, trovato = None, None
    if isinstance(trovato, list):
        return trovato
    valore = _documenti_collegamenti_calcola(role_id, is_admin, preview, sezione)
    if chiave:
        try:
            cache.set(chiave, valore, durata)
        except Exception:
            logger.warning("Bacheca: elenco non salvato in cache", exc_info=True)
    return valore


def _documenti_collegamenti_calcola(role_id, is_admin: bool, preview: bool, sezione: str | None) -> list[dict]:
    limit = BACHECA_PREVIEW_PER_CATEGORY if preview else None
    groups = visible_bacheca(role_id, is_admin=is_admin, preview_limit=limit, sezione=sezione)
    out: list[dict] = []
    for g in groups:
        cat = g["category"]
        out.append({
            "name": cat.name,
            "icon": cat.icon,
            "slug": cat.slug,
            "more": g["more"],
            "items": [{
                "pk": l.pk,
                "title": l.title,
                "description": l.description,
                "kind": l.kind,
                "kind_label": _KIND_LABEL.get(l.kind, ""),
                "icon": l.icon,
                "href": l.resolve_href(),
                "open_in_new_tab": bool(l.open_in_new_tab or l.kind == HubLink.KIND_URL),
            } for l in g["items"]],
        })

    # Gruppo virtuale «Procedure SGI»: documenti procedura consultabili (esclusi i
    # sensibili). Costruito al volo da procedure_refresh, non da HubLink.
    try:
        from procedure_refresh.bacheca import build_procedure_group

        proc = build_procedure_group(role_id, is_admin=is_admin, preview_limit=limit)
        if proc:
            out.append({
                "name": proc["category"].name,
                "icon": proc["category"].icon,
                "slug": proc["category"].slug,
                "more": proc["more"],
                "items": [{**it, "icon": ""} for it in proc["items"]],
            })
    except Exception:
        logger.exception("Home: gruppo bacheca Procedure SGI non disponibile")
    return out


SELF_HELP_NUOVA_GIORNI = 14
SELF_HELP_COLORE_DEFAULT = "#1f4f86"
SAPERE_PER_TE_RISORSE = 6  # risorse nuove nel riquadro «Per te» della stanza Sapere
SAPERE_CATALOGHI_HOME = 8  # copertine dei cataloghi nella stanza; gli altri in /sapere/


def _risorse_self_help(request) -> list[dict]:
    """Scaffale «Risorse self-help»: categorie della sezione self-help, voci complete.

    Ogni voce porta la sigla e il colore della copertina; «nuova» se caricata
    negli ultimi ``SELF_HELP_NUOVA_GIORNI`` giorni.
    """
    from core.models import HubLinkCategory

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    role_id = getattr(legacy_user, "ruolo_id", None)
    soglia = timezone.now() - timedelta(days=SELF_HELP_NUOVA_GIORNI)
    out: list[dict] = []
    for g in visible_bacheca(role_id, is_admin=is_admin, sezione=HubLinkCategory.SEZIONE_SELF_HELP):
        cat = g["category"]
        out.append({
            "name": cat.name,
            "slug": cat.slug,
            "colore": cat.colore or SELF_HELP_COLORE_DEFAULT,
            "icon": cat.icon,
            "items": [{
                "pk": l.pk,
                "title": l.title,
                "description": l.description,
                "sigla": l.sigla_copertina,
                "kind": l.kind,
                "kind_label": _KIND_LABEL.get(l.kind, ""),
                "href": l.resolve_href(),
                "open_in_new_tab": bool(l.open_in_new_tab or l.kind == HubLink.KIND_URL),
                "is_new": bool(l.created_at and l.created_at >= soglia),
                "copertina": l.copertina_url,
            } for l in g["items"]],
        })
    return out


def _sicurezza(legacy_user) -> dict:
    from dashboard.home_sicurezza import build_sicurezza

    try:
        return build_sicurezza(legacy_user)
    except Exception:
        logger.exception("Home: organizzazione della sicurezza non calcolata")
        return {"ambito": None, "figure": [], "persone": [], "mie": [], "emergenza": [], "reparto": ""}


def _module_launcher(groups: list[dict]) -> list[dict]:
    """Appiattisce i module_groups in un'unica lista di card 'home modulo' (dedup)."""
    seen: set[str] = set()
    flat: list[dict] = []
    for grp in groups:
        for mod in grp.get("modules", []):
            key = str(mod.get("id") or mod.get("label") or "").lower()
            if not key or key in seen:
                continue
            seen.add(key)
            flat.append(mod)
    return flat


# ── Home personalizzata ───────────────────────────────────────────────────────
# Preferenze in UserUiPreference.home_prefs. I preferiti sono solo id di modulo:
# i collegamenti nascono sempre da _module_groups, quindi un modulo non più
# accessibile sparisce dai preferiti senza bisogno di pulizia.

HOME_STANZE = (("oggi", "Oggi"), ("sapere", "Sapere"), ("persone", "Persone & sicurezza"), ("moduli", "Moduli"))
HOME_RIQUADRI = (
    ("azioni", "Azioni rapide"), ("brief", "Il tuo brief di oggi"), ("news", "News aziendali"),
    ("banco_dpi", "Banco consegne DPI"), ("formazione_giorno", "Formazione del giorno"),
)
PREFERITI_MAX = 12


def _gestisce_consegne_dpi(request) -> bool:
    try:
        from dpi.views import _is_gestore

        return _is_gestore(request)
    except Exception:
        logger.exception("Home: permesso consegne DPI non verificato")
        return False


def _riquadri_offerti(request) -> list[tuple[str, str]]:
    """Riquadri proposti in «Personalizza»: il banco DPI solo a chi gestisce le consegne,
    «Formazione del giorno» solo a chi ha il permesso della pagina (amministrazione)."""
    permessi = {"banco_dpi": _gestisce_consegne_dpi(request), "formazione_giorno": _vede_formazione_giorno(request)}
    return [(k, label) for k, label in HOME_RIQUADRI if permessi.get(k, True)]


def _vede_formazione_giorno(request) -> bool:
    try:
        from anagrafica.views_formazione_giorno import puo_vedere_formazione_giorno

        return puo_vedere_formazione_giorno(request)
    except Exception:
        logger.exception("Home: permesso «Formazione del giorno» non verificato")
        return False


def _pulisci_home_prefs(raw: Any) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    preferiti: list[str] = []
    for x in raw.get("preferiti") or []:
        val = str(x).strip()[:40] if isinstance(x, (str, int)) else ""
        if val and val not in preferiti:
            preferiti.append(val)
    stanze = {k for k, _ in HOME_STANZE}
    riquadri = {k for k, _ in HOME_RIQUADRI}
    out = {
        "preferiti": preferiti[:PREFERITI_MAX],
        "stanza": raw.get("stanza") if raw.get("stanza") in stanze else "",
        "nascosti": [k for k in (raw.get("nascosti") or []) if k in riquadri],
        "tour_visto": bool(raw.get("tour_visto")),
    }
    # Azioni rapide personali: assenti = valgono le predefinite (dashboard.azioni_rapide).
    if isinstance(raw.get("azioni"), list):
        from dashboard import azioni_rapide

        out["azioni"] = azioni_rapide.pulisci(raw["azioni"])
        out["azioni_fonte"] = (
            azioni_rapide.FONTE_ADMIN if raw.get("azioni_fonte") == azioni_rapide.FONTE_ADMIN
            else azioni_rapide.FONTE_UTENTE
        )
    return out


def _home_prefs(user) -> dict:
    from core.models import UserUiPreference

    if not getattr(user, "pk", None):
        return _pulisci_home_prefs({})
    pref = UserUiPreference.objects.filter(user=user).only("home_prefs").first()
    return _pulisci_home_prefs(pref.home_prefs if pref else {})


def _salva_home_prefs(request: HttpRequest) -> HttpResponse:
    """POST sulla home stessa (stessa rotta, stesso ACL): JSON, solo dati dell'utente."""
    from django.http import JsonResponse

    from core.models import UserUiPreference

    prefs = _home_prefs(request.user)
    azione = request.POST.get("azione") or ""
    if azione == "preferito":
        modulo = (request.POST.get("modulo") or "").strip()[:40]
        if not modulo:
            return JsonResponse({"ok": False, "error": "Modulo mancante."}, status=400)
        lista = [m for m in prefs["preferiti"] if m != modulo]
        if request.POST.get("on") == "1":
            if len(lista) >= PREFERITI_MAX:
                return JsonResponse(
                    {"ok": False, "error": f"Puoi avere al massimo {PREFERITI_MAX} preferiti."}, status=400
                )
            lista.append(modulo)
        prefs["preferiti"] = lista
    elif azione == "personalizza":
        prefs["stanza"] = request.POST.get("stanza") or ""
        mostra = set(request.POST.getlist("mostra"))
        offerti = {k for k, _ in _riquadri_offerti(request)}
        # I riquadri non proposti a questa persona (es. banco DPI) restano com'erano.
        prefs["nascosti"] = [
            k for k, _ in HOME_RIQUADRI
            if (k not in mostra if k in offerti else k in prefs["nascosti"])
        ]
        if request.POST.get("azioni_modificate") == "1":
            prefs["azioni"] = _azioni_scelte_valide(request, request.POST.getlist("voce"), prefs)
            prefs["azioni_fonte"] = "utente"
    elif azione == "azioni_ripristina":
        prefs.pop("azioni", None)
        prefs.pop("azioni_fonte", None)
    elif azione == "tour_visto":
        prefs["tour_visto"] = True
    else:
        return JsonResponse({"ok": False, "error": "Azione non valida."}, status=400)
    prefs = _pulisci_home_prefs(prefs)
    obj, _ = UserUiPreference.objects.get_or_create(user=request.user)
    obj.home_prefs = prefs
    obj.save(update_fields=["home_prefs"])
    return JsonResponse({"ok": True, "prefs": prefs})


def _azioni_scelte_valide(request: HttpRequest, voci: list[str], prefs: dict) -> list[str]:
    """Le voci scelte dalla persona, tenute solo se può aprirle (il resto si scarta).

    Le voci della sua lista attuale che oggi non può aprire restano in coda: se
    il permesso torna, l'azione ricompare senza doverla rifare.
    """
    from dashboard import azioni_rapide

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    groups = _module_groups(request, _build_accessible_set(request), is_admin, {}, {})
    consentite = {v["key"] for v in azioni_rapide.voci_consentite(request, is_admin, groups)}
    scelte = [k for k in azioni_rapide.pulisci(voci) if k in consentite]
    for k in prefs.get("azioni") or []:
        if k not in consentite and k not in scelte:
            scelte.append(k)
    return azioni_rapide.pulisci(scelte)


def _preferiti(groups: list[dict], ids: list[str]) -> list[dict]:
    per_id = {}
    for grp in groups:
        for mod in grp["modules"]:
            if mod.get("accessible") and mod.get("url") and mod["url"] != "#":
                per_id.setdefault(mod["id"], mod)
    return [per_id[i] for i in ids if i in per_id]


# ── Views ─────────────────────────────────────────────────────────────────────

@login_required
def home_portale(request: HttpRequest) -> HttpResponse:
    if getattr(request, "method", "GET") == "POST":
        return _salva_home_prefs(request)
    now = timezone.localtime()
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = request.user.is_superuser or (is_legacy_admin(legacy_user) if legacy_user else False)
    legacy_user_id = int(legacy_user.id) if legacy_user else None
    display_name = (request.user.first_name
                    or getattr(legacy_user, "nome", "")
                    or request.user.get_username())

    image_lookup = _module_card_image_lookup()
    accessible_set = _build_accessible_set(request)

    my_tasks_list = _my_tasks(request)
    pending = _pending_approvals(request)

    parts = []
    if my_tasks_list:
        parts.append(f"{len(my_tasks_list)} attività assegnate")
    if pending:
        parts.append(f"{len(pending)} richieste in approvazione")
    greeting_summary = " e ".join(parts) + "." if parts else "Benvenuto nel portale."

    tile_kpis = _tile_kpi_counts_cached(legacy_user, is_admin, request)
    groups =_module_groups(request, accessible_set, is_admin, image_lookup, tile_kpis)

    # "Cose da gestire": aggregato cross-modulo delle azioni che spettano all'utente.
    from dashboard.views_mie_attivita import build_cose_da_gestire, contesto_mie_attivita
    # Con HOME_MIE_ATTIVITA_DIFFERITA il blocco arriva subito dopo la pagina
    # (``mie_attivita_blocco``): 17 fonti e ~40% del tempo della home non la trattengono.
    differita = bool(getattr(settings, "HOME_MIE_ATTIVITA_DIFFERITA", True))
    if differita:
        cose_da_gestire = {"sections": [], "total": None, "overdue": 0, "soon": 0}
    else:
        cose_da_gestire = build_cose_da_gestire(request)

    from core.models import HubLinkCategory

    bacheca_groups = _documenti_collegamenti(request, sezione=HubLinkCategory.SEZIONE_DOCUMENTI)
    self_help = _risorse_self_help(request)
    try:
        from core import sapere

        sapere_cataloghi = sapere.schede_cataloghi(sapere.identita(request))
    except Exception:
        logger.exception("home: cataloghi Sapere non disponibili")
        sapere_cataloghi = []
    # CN-SGI nella stanza Sapere: copertina tra i cataloghi e riquadro con novità e letture.
    sapere_sgi = None
    try:
        from procedure_refresh.libreria import catalogo_sapere, riquadro_sapere

        sapere_sgi = riquadro_sapere(request)
        if sapere_sgi is not None:
            sapere_cataloghi = [catalogo_sapere(), *sapere_cataloghi]
    except Exception:
        logger.exception("home: riquadro CN-SGI non disponibile")
    # «Corsi e dispense» (formazione) tra i cataloghi, se ci sono dispense da leggere.
    try:
        from anagrafica.services.dispense import catalogo_sapere as catalogo_dispense

        scheda_dispense = catalogo_dispense(request)
        if scheda_dispense is not None:
            sapere_cataloghi = [*sapere_cataloghi[:1], scheda_dispense, *sapere_cataloghi[1:]] if sapere_sgi else [scheda_dispense, *sapere_cataloghi]
    except Exception:
        logger.exception("home: catalogo «Corsi e dispense» non disponibile")
    # Stanza Sapere: risorse nuove per «Per te», sigle delle copertine dei documenti.
    self_help_nuove = [
        {**it, "categoria": g["name"], "colore": g["colore"], "icona": g["icon"]}
        for g in self_help for it in g["items"] if it.get("is_new")
    ][:SAPERE_PER_TE_RISORSE]
    try:
        from core.sapere import sigla_da_titolo

        bacheca_groups = [
            {**g, "items": [{**it, "sigla": it.get("sigla") or sigla_da_titolo(it.get("title", ""))} for it in g["items"]]}
            for g in bacheca_groups
        ]
    except Exception:
        logger.exception("home: sigle dei documenti non calcolate")
    sicurezza = _sicurezza(legacy_user)
    home_prefs = _home_prefs(request.user)
    riquadri = _riquadri_offerti(request)
    banco_dpi = None
    if "banco_dpi" not in home_prefs["nascosti"] and any(k == "banco_dpi" for k, _ in riquadri):
        from dpi.pannello_home import riepilogo_banco

        banco_dpi = riepilogo_banco(request)
    formazione_giorno = None
    if "formazione_giorno" not in home_prefs["nascosti"] and any(k == "formazione_giorno" for k, _ in riquadri):
        try:
            from anagrafica.services.formazione_giorno import cruscotto

            formazione_giorno = cruscotto(6)
        except Exception:
            logger.exception("home: riquadro «Formazione del giorno» non disponibile")

    from dashboard import azioni_rapide

    azioni_home = azioni_rapide.azioni_home(
        home_prefs,
        getattr(legacy_user, "ruolo_id", None),
        azioni_rapide.voci_consentite(request, is_admin, groups),
    )

    context: dict[str, Any] = {
        "home_prefs":         home_prefs,
        "home_azioni":        azioni_home,
        "home_azioni_max":    azioni_rapide.AZIONI_MAX,
        "home_is_admin":      is_admin,
        "home_preferiti":     _preferiti(groups, home_prefs["preferiti"]),
        "home_preferiti_ids": home_prefs["preferiti"],
        "home_nascosti":      home_prefs["nascosti"],
        "home_stanze":        HOME_STANZE,
        "home_riquadri":      riquadri,
        "banco_dpi":          banco_dpi,
        "formazione_giorno":  formazione_giorno,
        "home_star":          True,
        "greeting":           _greeting(now),
        "greeting_name":      display_name,
        "greeting_summary":   greeting_summary,
        "date_label":         _date_label(now),
        "time_label":         now.strftime("%H:%M"),
        "active_role":        _active_role(legacy_user),
        "active_unit":        _active_unit(legacy_user_id),
        "header_actions":     azioni_home["azioni"],
        "priority_kpis":      _priority_kpis(request, tile_kpis),
        "module_groups":      groups,
        "module_total":       sum(g["total"] for g in groups),
        # my_tasks/pending alimentano il riepilogo del saluto; i singoli pannelli
        # d'azione sono stati sostituiti dal cockpit "Le mie attività" (cose_da_gestire).
        "my_tasks":           my_tasks_list,
        "pending_approvals":  pending,
        **contesto_mie_attivita(cose_da_gestire),
        "ma_titolo":              "Le mie attività",
        "cose_da_gestire":        cose_da_gestire["sections"],
        "cose_da_gestire_total":  cose_da_gestire["total"],
        "cose_da_gestire_differita": differita,
        "bacheca_groups":     bacheca_groups,
        "self_help_groups":   self_help,
        "self_help_nuove":    self_help_nuove,
        "self_help_nuova_giorni": SELF_HELP_NUOVA_GIORNI,
        "sapere_n_categorie": len(self_help) + len(bacheca_groups),
        "self_help_total":    sum(len(g["items"]) for g in self_help) + len(sapere_cataloghi),
        "sapere_cataloghi":   sapere_cataloghi[:SAPERE_CATALOGHI_HOME],
        "sapere_sgi":         sapere_sgi,
        "sapere_cataloghi_altri": max(0, len(sapere_cataloghi) - SAPERE_CATALOGHI_HOME),
        "sicurezza":          sicurezza,
        "module_launcher":    _module_launcher(groups),
        "news_items":         _news_items(request),
        "activity_items":     _activity_items(request),
        "app_version":        str(getattr(settings, "APP_VERSION", "") or ""),
        "ai_daily_brief_enabled": bool(
            getattr(settings, "OLLAMA_CHAT_ENABLED", True)
            and getattr(settings, "OLLAMA_DAILY_BRIEF_ENABLED", True)
        ),
    }
    return render(request, "dashboard/pages/home_portale.html", context)


@login_required
@require_GET
def home_guida(request: HttpRequest) -> HttpResponse:
    """Guida d'uso della home (pulsante «? Guida»)."""
    from core.guide_moduli import puo_vedere_admin
    from dashboard.guida import DOC_TITOLO, sezioni_per

    sezioni = sezioni_per(puo_vedere_admin(request))
    return render(request, "dashboard/pages/home_guida.html", {"doc_titolo": DOC_TITOLO, "sezioni": sezioni})


# ── HTMX endpoints ────────────────────────────────────────────────────────────

@login_required
@require_POST
def toggle_locked(request: HttpRequest) -> HttpResponse:
    request.session["hp_show_locked"] = False
    return HttpResponse(status=204)


@login_required
@require_GET
def activity_recent(request: HttpRequest) -> HttpResponse:
    items = _activity_items(request)
    return render(request, "core/partials/_home_activity.html", {"items": items})


@login_required
@require_GET
def mie_attivita_blocco(request: HttpRequest) -> HttpResponse:
    """Blocco «Le mie attività» della home, chiesto dalla pagina appena caricata.

    Stesso contenuto della pagina ``mie_attivita`` (condivisa con chiunque ha fatto
    l'accesso: sono le azioni della persona stessa). Aggiorna anche il numero sulla
    linguetta «Oggi» con uno swap fuori banda.
    """
    from dashboard.views_mie_attivita import build_cose_da_gestire, contesto_mie_attivita

    dati = build_cose_da_gestire(request)
    return render(request, "dashboard/partials/home_mie_attivita.html", {
        **contesto_mie_attivita(dati),
        "ma_titolo": "Le mie attività",
        "cose_da_gestire_total": dati["total"],
    })
