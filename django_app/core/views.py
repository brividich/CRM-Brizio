import json
import logging
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import connections
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.middleware.csrf import get_token
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from core import naming
from core.redirects import safe_next
from core.audit import log_action
from core.context_processors import (
    _UI_PREFS_DEFAULTS,
    _UI_PREFS_SESSION_KEY,
    compact_sidebar_footer_actions,
    get_default_sidebar_footer_actions,
    get_sidebar_footer_catalog,
    legacy_nav,
    normalize_sidebar_footer_actions,
)
from core.exporting import export_rows_response
from core.impersonation import clear_impersonation_state, display_name_for_user, get_impersonation_state, is_impersonation_stop_path
from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.legacy_utils import get_legacy_user, is_legacy_admin, legacy_table_columns
from core.module_registry import get_registered_modules, resolve_module_label
from core.models import OptioneConfig, UserExtraInfo, UserUiPreference


_SAFE_HTTP_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
_MODULE_REGISTRY = get_registered_modules()
_NAV_CODE_TO_MODULE_KEY: dict[str, str] = {}
for _module_key, _definition in _MODULE_REGISTRY.items():
    for _nav_code in _definition.navigation_codes:
        _normalized_code = str(_nav_code or "").strip().lower()
        if _normalized_code:
            _NAV_CODE_TO_MODULE_KEY[_normalized_code] = _module_key

_ONBOARDING_NOTIFICATION_SPECS: tuple[dict[str, object], ...] = (
    {
        "key": "assenze",
        "label": "Assenze e presenze",
        "description": "Aggiornamenti sulle tue richieste di assenza, approvazioni e rifiuti.",
        "default": True,
        "module_keys": {"assenze"},
    },
    {
        "key": "comunicazioni",
        "label": "Comunicazioni aziendali",
        "description": "Notizie, avvisi e comunicazioni dalla direzione.",
        "default": True,
        "module_keys": {"notizie"},
    },
    {
        "key": "scadenzari",
        "label": "Scadenzari e manutenzioni",
        "description": "Promemoria per scadenze, DPI, verifiche periodiche e procedure assegnate.",
        "default": True,
        "module_keys": {"assets", "dpi", "procedure_refresh", "rentri"},
    },
    {
        "key": "ticket",
        "label": "Ticket e segnalazioni",
        "description": "Aggiornamenti sui ticket aperti o assegnati a te.",
        "default": False,
        "module_keys": {"tickets"},
    },
    {
        "key": "operativita",
        "label": "Operatività (anomalie, task, CAPA, specifiche)",
        "description": "Anomalie da gestire, attività assegnate, azioni CAPA e specifiche.",
        "default": True,
        "module_keys": {"anomalie", "tasks", "gestione_specifiche"},
    },
    {
        "key": "sicurezza",
        "label": "Sicurezza dell'account",
        "description": "Accessi al portale da un browser o un PC che non avevi mai usato.",
        "default": True,
        "module_keys": set(),
        "sempre": True,  # vale per tutti, a prescindere dai moduli visibili
    },
)


def _ui_prefs_session_payload(prefs: UserUiPreference) -> dict:
    return {
        "nav_mode": prefs.nav_mode,
        "theme_mode": getattr(prefs, "theme_mode", "light"),
        "font_scale": prefs.font_scale,
        "sidebar_collapsed": prefs.sidebar_collapsed,
        "sidebar_footer_actions": normalize_sidebar_footer_actions(
            prefs.sidebar_footer_actions, fallback_to_default=True
        ),
    }


def _get_current_ui_prefs_for_user(user) -> dict:
    prefs = UserUiPreference.objects.filter(user=user).first()
    if prefs:
        return _ui_prefs_session_payload(prefs)
    return {
        "nav_mode": _UI_PREFS_DEFAULTS["nav_mode"],
        "theme_mode": _UI_PREFS_DEFAULTS["theme_mode"],
        "font_scale": _UI_PREFS_DEFAULTS["font_scale"],
        "sidebar_collapsed": _UI_PREFS_DEFAULTS["sidebar_collapsed"],
        "sidebar_footer_actions": get_default_sidebar_footer_actions(),
    }


def _save_user_ui_preferences(
    request,
    *,
    nav_mode: str = "",
    theme_mode: str = "",
    font_scale: str = "",
    sidebar_collapsed_raw: str | None = None,
    sidebar_footer_actions_raw=None,
) -> tuple[UserUiPreference, dict]:
    prefs, _ = UserUiPreference.objects.get_or_create(
        user=request.user,
        defaults={
            "nav_mode": _UI_PREFS_DEFAULTS["nav_mode"],
            "theme_mode": "light",
            "font_scale": "normal",
            "sidebar_collapsed": False,
            "sidebar_footer_actions": None,
        },
    )

    changed = False
    if nav_mode in _VALID_NAV_MODES and prefs.nav_mode != nav_mode:
        prefs.nav_mode = nav_mode
        changed = True
    if theme_mode in _VALID_THEME_MODES and getattr(prefs, "theme_mode", "") != theme_mode:
        prefs.theme_mode = theme_mode
        changed = True
    if font_scale in _VALID_FONT_SCALES and prefs.font_scale != font_scale:
        prefs.font_scale = font_scale
        changed = True
    if sidebar_collapsed_raw in {"0", "1"}:
        collapsed = sidebar_collapsed_raw == "1"
        if prefs.sidebar_collapsed != collapsed:
            prefs.sidebar_collapsed = collapsed
            changed = True
    if sidebar_footer_actions_raw is not None:
        compact_actions = compact_sidebar_footer_actions(sidebar_footer_actions_raw)
        if prefs.sidebar_footer_actions != compact_actions:
            prefs.sidebar_footer_actions = compact_actions
            changed = True

    if changed:
        prefs.save()

    session_data = _ui_prefs_session_payload(prefs)
    try:
        request.session[_UI_PREFS_SESSION_KEY] = session_data
    except Exception:
        pass
    return prefs, session_data


def _module_key_from_nav_item(item) -> str:
    modulo = str(getattr(item, "modulo", "") or "").strip().lower()
    if modulo in _MODULE_REGISTRY:
        return modulo
    codice = str(getattr(item, "codice", "") or "").strip().lower()
    return _NAV_CODE_TO_MODULE_KEY.get(codice, "")


def _visible_module_keys_for_request(request) -> set[str]:
    try:
        nav_items = list((legacy_nav(request) or {}).get("nav_items") or [])
    except Exception:
        nav_items = []
    visible: set[str] = set()
    for item in nav_items:
        module_key = _module_key_from_nav_item(item)
        if module_key:
            visible.add(module_key)
    return visible


def _build_onboarding_notification_options(request, onboarding=None) -> list[dict[str, object]]:
    visible_module_keys = _visible_module_keys_for_request(request)
    saved_config = onboarding.notifiche_config if onboarding and isinstance(onboarding.notifiche_config, dict) else {}
    options: list[dict[str, object]] = []
    for spec in _ONBOARDING_NOTIFICATION_SPECS:
        key = str(spec["key"])
        label = str(spec["label"])
        default_enabled = bool(spec.get("default", True))
        module_keys = {str(value).strip().lower() for value in spec.get("module_keys", set()) if str(value).strip()}
        visible = bool(spec.get("sempre")) or bool(visible_module_keys.intersection(module_keys))
        enabled = bool(saved_config.get(key, default_enabled if visible else False))
        visible_labels = sorted(
            {
                resolve_module_label(module_key, fallback=module_key.replace("_", " ").title(), surface="menu")
                for module_key in module_keys
                if module_key in visible_module_keys
            }
        )
        options.append(
            {
                "key": key,
                "label": label,
                "description": str(spec["description"]),
                "default": default_enabled,
                "visible": visible,
                "enabled": enabled,
                "visible_module_labels": visible_labels,
            }
        )
    return options


def _csrf_recovery_target(request, login_path: str) -> str:
    referer = (request.META.get("HTTP_REFERER") or "").strip()
    if referer and url_has_allowed_host_and_scheme(
        referer,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        parsed = urlsplit(referer)
        target = parsed.path or login_path
        if parsed.query:
            target = f"{target}?{parsed.query}"
        return target

    if request.method in _SAFE_HTTP_METHODS:
        return request.path

    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False):
        return reverse("dashboard_home")

    return login_path


def _append_query_param(url: str, key: str, value: str) -> str:
    parsed = urlsplit(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query[key] = value
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def _is_json_request(request) -> bool:
    accept = (request.headers.get("Accept") or "").lower()
    content_type = (request.headers.get("Content-Type") or "").lower()
    requested_with = (request.headers.get("X-Requested-With") or "").lower()
    path = request.path or ""
    return (
        "application/json" in accept
        or "application/json" in content_type
        or requested_with == "xmlhttprequest"
        or "/api/" in path
    )


def _current_legacy_user_id(request) -> int | None:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if not legacy_user or not getattr(legacy_user, "id", None):
        return None
    try:
        return int(legacy_user.id)
    except Exception:
        return None


def _notification_panel_context(request) -> dict:
    from core.models import Notifica

    legacy_user_id = _current_legacy_user_id(request)
    if not legacy_user_id:
        return {"notifications": [], "unread_count": 0, "latest_count": 0}
    qs = Notifica.objects.filter(legacy_user_id=legacy_user_id, archiviata=False)
    # Prima le non lette (fino a 15), poi le ultime 5 già lette, separate.
    notifications = list(qs.filter(letta=False).order_by("-created_at")[:15])
    recenti = list(qs.filter(letta=True).order_by("-created_at")[:5])
    unread_count = qs.filter(letta=False).count()
    gruppi = [{"titolo": "", "voci": notifications}]
    if recenti:
        gruppi.append({"titolo": "Già lette" if notifications else "Ultime", "voci": recenti})
    return {
        "notifications": notifications,
        "recenti": recenti,
        "gruppi": gruppi,
        "unread_count": unread_count,
        "latest_count": len(notifications) + len(recenti),
    }


def _notification_payload(notifica) -> dict:
    created_at = getattr(notifica, "created_at", None)
    if created_at:
        created_local = timezone.localtime(created_at)
        created_iso = created_local.isoformat()
        created_label = created_local.strftime("%d-%m-%Y %H:%M")
    else:
        created_iso = ""
        created_label = ""
    from core.notifiche_meta import notifica_meta
    meta = notifica_meta(notifica.tipo)
    return {
        "id": notifica.id,
        "tipo": notifica.tipo,
        "tipo_label": meta["label"],
        "tipo_icona": meta["icona"],
        "tipo_tono": meta["tono"],
        "messaggio": notifica.messaggio,
        "url_azione": notifica.url_azione or "",
        "created_at": created_iso,
        "created_label": created_label,
        "letta": bool(notifica.letta),
    }


def csrf_failure(request, reason=""):
    """Custom CSRF failure view.

    Quando il cookie manca (tipicamente da browser/VPN che non ha ancora il cookie),
    reindirizza alla login con un messaggio invece di mostrare il 403 tecnico.
    Per qualsiasi altra pagina mostra una pagina italiana con pulsante reload.
    """
    from django.contrib import messages

    login_path = reverse("login")
    # Se il cookie manca del tutto, basta un reload con GET per ottenerlo
    if "cookie" in reason.lower():
        target = _csrf_recovery_target(request, login_path)
        if request.method not in _SAFE_HTTP_METHODS and target.rstrip("/") != login_path.rstrip("/"):
            target = _append_query_param(target, "csrf_retry", "1")
        if _is_json_request(request):
            return JsonResponse(
                {
                    "ok": False,
                    "csrf_retry": True,
                    "error": "Sessione scaduta o cookie mancante. Ricarico la pagina e riprova.",
                    "reload_url": target,
                },
                status=403,
            )
        if request.path.rstrip("/") == login_path.rstrip("/"):
            messages.warning(request, "Sessione scaduta o cookie mancante. Riprova il login.")
            return redirect(login_path)
        messages.warning(request, "Sessione scaduta o cookie mancante. Riapri la pagina e riprova.")
        return redirect(target)

    if _is_json_request(request):
        risposta = JsonResponse(
            {"ok": False, "csrf_retry": True, "error": "La pagina non era aggiornata: ricaricala e riprova."},
            status=403,
        )
    else:
        risposta = render(
            request,
            "core/pages/csrf_failure.html",
            {"reason": reason, "login_path": login_path, "ritorno": _csrf_recovery_target(request, login_path)},
            status=403,
        )
    # Dice agli script che il rifiuto è per il codice scaduto, non per i permessi.
    risposta["X-Hub-Codice-Scaduto"] = "1"
    return risposta


@require_GET
@never_cache
def api_sessione_stato(request):
    """Chi è collegato ora e il codice CSRF valido: lo chiede ``hub-codice-scaduto.js`` prima di un invio.

    L'id serve a non inviare a nome di un'altra persona una pagina aperta prima di un cambio
    di accesso (postazioni condivise).
    """
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "reason": "unauthenticated"}, status=401)
    return JsonResponse({"ok": True, "utente": str(request.user.pk), "token": get_token(request)})


def health(request):
    return HttpResponse("ok", content_type="text/plain; charset=utf-8")


def version(request):
    version_value = getattr(settings, "APP_VERSION", "0.0.0")
    version_file = Path(settings.BASE_DIR) / "VERSION"
    if version_file.exists():
        try:
            file_value = version_file.read_text(encoding="utf-8").strip()
            if file_value:
                version_value = file_value
        except OSError:
            pass
    return HttpResponse(version_value, content_type="text/plain; charset=utf-8")


def _italian_date_label() -> str:
    dt = timezone.now().astimezone(ZoneInfo(getattr(settings, "TIME_ZONE", "Europe/Rome")))
    weekdays = [
        "Lunedì",
        "Martedì",
        "Mercoledì",
        "Giovedì",
        "Venerdì",
        "Sabato",
        "Domenica",
    ]
    months = [
        "gennaio",
        "febbraio",
        "marzo",
        "aprile",
        "maggio",
        "giugno",
        "luglio",
        "agosto",
        "settembre",
        "ottobre",
        "novembre",
        "dicembre",
    ]
    return f"{weekdays[dt.weekday()]} {dt.day} {months[dt.month - 1]} {dt.year} - Hub Operativo"


def dashboard(request):
    stats = [
        {"icon": "✅", "icon_class": "green", "value": 12, "label": "Approvate"},
        {"icon": "⏳", "icon_class": "yellow", "value": 3, "label": "In attesa"},
        {"icon": "⚠️", "icon_class": "red", "value": 7, "label": "Anomalie aperte"},
        {"icon": "👥", "icon_class": "blue", "value": 48, "label": "Utenti attivi"},
    ]
    modules = [
        {"icon": "📅", "name": "Gestione Assenze", "sub": "Visualizza richieste", "url_name": "assenze_menu"},
        {"icon": "✏️", "name": "Richiedi Assenza", "sub": "Nuovo permesso/ferie", "url_name": "assenze_richiesta"},
        {"icon": "👥", "name": "Utenti", "sub": "Gestione anagrafica", "url_name": "coming_admin"},
        {"icon": "🔒", "name": "Permessi", "sub": "Ruoli e accessi", "url_name": "coming_admin"},
        {"icon": "⚠️", "name": "Anomalie", "sub": "Non conformità", "url_name": "coming_anomalie"},
        {"icon": "💻", "name": "Asset", "sub": "Inventario", "url_name": "coming_admin"},
    ]
    activities = [
        {"dot_class": "", "text": "M. Rossi ha richiesto 3 giorni di ferie", "time": "Oggi, 08:42"},
        {"dot_class": "green", "text": "Assenza di G. Verdi approvata", "time": "Ieri, 16:15"},
        {"dot_class": "blue", "text": "Nuovo utente aggiunto: F. Bianchi", "time": "Ieri, 11:30"},
        {"dot_class": "", "text": "Anomalia #047 segnalata - Qualità", "time": "24 feb, 14:20"},
        {"dot_class": "green", "text": "Permesso di L. Neri approvato", "time": "24 feb, 09:05"},
    ]

    display_name = "Guest"
    if request.user.is_authenticated:
        display_name = request.user.get_full_name() or request.user.get_username()

    context = {
        "page_title": "Dashboard",
        "greeting_name": display_name,
        "date_label": _italian_date_label(),
        "pending_approvals": 3,
        "stats": stats,
        "modules": modules,
        "activities": activities,
    }
    return render(request, "core/pages/dashboard.html", context)


def root_redirect_to_dashboard(request):
    """Mantiene / come entrypoint tecnico ma forza l'URL canonico /dashboard."""
    return redirect("dashboard_home")


def _coming_soon(request, section_title: str):
    return render(
        request,
        "core/pages/coming_soon.html",
        {
            "page_title": section_title,
            "section_title": section_title,
            "date_label": _italian_date_label(),
        },
    )


def coming_assenze(request):
    return redirect("assenze_menu")


def coming_anomalie(request):
    return _coming_soon(request, "Anomalie")


def coming_admin(request):
    return redirect("admin_portale:index")


def _anagrafica_columns(needed: list[str]) -> list[str]:
    cols = legacy_table_columns("anagrafica_dipendenti")
    return [c for c in needed if c in cols]


_TEAM_MANAGER_ROLES = {"caporeparto", "capo reparto", "car"}


def _legacy_role_name(legacy_user) -> str:
    return " ".join(str(getattr(legacy_user, "ruolo", "") or "").strip().lower().split())


def _can_manage_team_assignments(legacy_user) -> bool:
    return bool(is_legacy_admin(legacy_user) or _legacy_role_name(legacy_user) in _TEAM_MANAGER_ROLES)


def _load_option_values(tipo: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in (
        OptioneConfig.objects.filter(tipo__iexact=tipo, is_active=True)
        .order_by("ordine", "valore", "id")
        .values_list("valore", flat=True)
    ):
        txt = str(value or "").strip()
        if not txt:
            continue
        key = txt.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(txt)
    return out


def _resolve_effective_reparto(legacy_user_id: int | None) -> str:
    if not legacy_user_id:
        return ""
    extra = UserExtraInfo.objects.filter(legacy_user_id=legacy_user_id).only("reparto").first()
    if extra and str(extra.reparto or "").strip():
        return str(extra.reparto or "").strip()
    try:
        ana = AnagraficaDipendente.objects.filter(utente_id=legacy_user_id).only("reparto").first()
    except Exception:
        ana = None
    return str(getattr(ana, "reparto", "") or "").strip()


def _resolve_team_manager_value(legacy_user, caporeparto_options: list[str] | None = None) -> str:
    options = caporeparto_options if caporeparto_options is not None else _load_option_values("caporeparto")
    by_key = {str(v).strip().lower(): str(v).strip() for v in options if str(v or "").strip()}
    candidates = [
        str(getattr(legacy_user, "nome", "") or "").strip(),
        str(getattr(legacy_user, "email", "") or "").strip(),
    ]
    for candidate in candidates:
        key = candidate.lower()
        if key and key in by_key:
            return by_key[key]
    for candidate in candidates:
        if candidate:
            return candidate
    return ""


@login_required
def profilo(request):
    legacy_user = get_legacy_user(request.user)
    profile = getattr(request.user, "profile", None)

    anagrafica_row: dict | None = None
    extra_info = None
    try:
        select_cols = _anagrafica_columns(
            ["nome", "cognome", "reparto", "mansione", "email", "aliasusername", "attivo"]
        )
        if not select_cols:
            raise RuntimeError("anagrafica_dipendenti non disponibile")
        with connections["default"].cursor() as cur:
            cur.execute(
                f"SELECT {', '.join(select_cols)} "
                "FROM anagrafica_dipendenti WHERE LOWER(aliasusername) = LOWER(%s)",
                [request.user.username],
            )
            cols = [c[0] for c in cur.description]
            row = cur.fetchone()
            if row:
                anagrafica_row = dict(zip(cols, row))
    except Exception:
        pass

    if legacy_user:
        extra_info = UserExtraInfo.objects.filter(legacy_user_id=legacy_user.id).first()

    from core.models import UserOnboarding
    onboarding = UserOnboarding.objects.filter(user=request.user).first()

    # Lista (label, abilitato) per il template — nessuna logica nel template
    onboarding_notifiche = []
    if onboarding and onboarding.completed:
        onboarding_notifiche = [
            (option["label"], option["enabled"])
            for option in _build_onboarding_notification_options(request, onboarding=onboarding)
            if option["visible"]
        ]

    return render(request, "core/pages/profilo.html", {
        "page_title": "Profilo",
        "legacy_user": legacy_user,
        "profile": profile,
        "anagrafica_row": anagrafica_row,
        "extra_info": extra_info,
        "onboarding": onboarding,
        "onboarding_notifiche": onboarding_notifiche,
        "can_manage_team_assignments": _can_manage_team_assignments(legacy_user),
    })


@login_required
def gestione_reparto(request):
    legacy_user = get_legacy_user(request.user)
    if not _can_manage_team_assignments(legacy_user):
        return render(request, "core/pages/forbidden.html", status=403)

    q = str(request.GET.get("q") or "").strip()
    is_admin = is_legacy_admin(legacy_user)
    reparti_options = _load_option_values("reparto")
    caporeparto_options = _load_option_values("caporeparto")
    reparti_keys = {v.lower() for v in reparti_options}
    caporeparto_keys = {v.lower() for v in caporeparto_options}
    manager_reparto = _resolve_effective_reparto(getattr(legacy_user, "id", None))
    manager_caporeparto = _resolve_team_manager_value(legacy_user, caporeparto_options)

    rows: list[dict] = []
    try:
        utenti_qs = UtenteLegacy.objects.filter(attivo=True)
        if q:
            utenti_qs = utenti_qs.filter(Q(nome__icontains=q) | Q(email__icontains=q) | naming.q_persona(q, "nome"))
        # Nessun tetto: il filtro per reparto del caporeparto si applica dopo,
        # in memoria, e un tetto qui faceva sparire i colleghi oltre i primi
        # 200 in ordine alfabetico. Le righe tante le disegna a blocchi la tabella.
        utenti = list(utenti_qs.order_by("nome", "email", "id"))
        user_ids = [int(u.id) for u in utenti]
        extra_map = {int(obj.legacy_user_id): obj for obj in UserExtraInfo.objects.filter(legacy_user_id__in=user_ids)}
        ana_map = {int(obj.utente_id): obj for obj in AnagraficaDipendente.objects.filter(utente_id__in=user_ids)}

        for utente in utenti:
            extra = extra_map.get(int(utente.id))
            ana = ana_map.get(int(utente.id))
            reparto_attuale = ""
            if extra and str(extra.reparto or "").strip():
                reparto_attuale = str(extra.reparto or "").strip()
            elif ana and str(ana.reparto or "").strip():
                reparto_attuale = str(ana.reparto or "").strip()
            caporeparto_attuale = str(extra.caporeparto or "").strip() if extra else ""

            if not is_admin and not q and manager_reparto:
                reparto_key = reparto_attuale.lower()
                if reparto_key and reparto_key != manager_reparto.lower():
                    continue

            rows.append(
                {
                    "id": int(utente.id),
                    "nome": str(utente.nome or "").strip() or f"Utente #{utente.id}",
                    "email": str(utente.email or "").strip(),
                    "ruolo": str(utente.ruolo or "").strip(),
                    "reparto_attuale": reparto_attuale,
                    "caporeparto_attuale": caporeparto_attuale,
                    "reparto_in_options": reparto_attuale.lower() in reparti_keys if reparto_attuale else False,
                    "caporeparto_in_options": caporeparto_attuale.lower() in caporeparto_keys if caporeparto_attuale else False,
                }
            )
    except Exception:
        rows = []

    return render(
        request,
        "core/pages/gestione_reparto.html",
        {
            "page_title": "Gestione reparto",
            "legacy_user": legacy_user,
            "is_admin": is_admin,
            "q": q,
            "rows": rows,
            "reparti_options": reparti_options,
            "caporeparto_options": caporeparto_options,
            "manager_reparto": manager_reparto,
            "manager_caporeparto": manager_caporeparto,
        },
    )


@login_required
@require_POST
def api_gestione_reparto_assegna(request, user_id: int):
    legacy_user = get_legacy_user(request.user)
    if not _can_manage_team_assignments(legacy_user):
        return JsonResponse({"ok": False, "error": "Permessi insufficienti."}, status=403)

    target = UtenteLegacy.objects.filter(id=user_id).first()
    if target is None:
        return JsonResponse({"ok": False, "error": "Utente non trovato."}, status=404)

    try:
        payload = json.loads((request.body or b"{}").decode("utf-8"))
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}

    if is_legacy_admin(legacy_user):
        reparto = str(payload.get("reparto") or "").strip()[:200]
        caporeparto = str(payload.get("caporeparto") or "").strip()[:200]
    else:
        reparto = _resolve_effective_reparto(getattr(legacy_user, "id", None))[:200]
        if not reparto:
            return JsonResponse(
                {"ok": False, "error": "Imposta prima il tuo reparto nel profilo o nell'anagrafica utente."},
                status=400,
            )
        requested_reparto = str(payload.get("reparto") or "").strip()
        if requested_reparto and requested_reparto.lower() != reparto.lower():
            return JsonResponse({"ok": False, "error": "Puoi assegnare solo il tuo reparto."}, status=403)
        # SEC (audit M5): un caporeparto non sottrae dipendenti ad altri reparti
        # (vedrebbe poi le loro assenze, malattie comprese). Solo chi e' senza
        # reparto o gia' nel suo.
        target_reparto = (_resolve_effective_reparto(int(target.id)) or "").strip()
        if target_reparto and target_reparto.lower() != reparto.lower():
            return JsonResponse(
                {"ok": False, "error": "Il dipendente appartiene a un altro reparto: chiedi a un amministratore."},
                status=403,
            )
        caporeparto = _resolve_team_manager_value(legacy_user, _load_option_values("caporeparto"))[:200]

    extra_info, _created = UserExtraInfo.objects.get_or_create(legacy_user_id=int(target.id))
    extra_info.reparto = reparto
    extra_info.caporeparto = caporeparto
    extra_info.save()

    return JsonResponse(
        {
            "ok": True,
            "reparto": reparto,
            "caporeparto": caporeparto,
            "utente": str(target.nome or target.email or f"Utente #{target.id}").strip(),
        }
    )


@login_required
def rubrica(request):
    q = request.GET.get("q", "").strip()
    reparto_sel = request.GET.get("reparto", "").strip()
    mansione_sel = request.GET.get("mansione", "").strip()

    dipendenti = []
    reparti = []
    mansioni = []
    try:
        select_cols = _anagrafica_columns(["nome", "cognome", "reparto", "mansione", "email", "aliasusername", "attivo"])
        if "attivo" not in select_cols:
            raise RuntimeError("Colonna attivo non presente")
        with connections["default"].cursor() as cur:
            sql = (
                f"SELECT {', '.join(select_cols)} "
                "FROM anagrafica_dipendenti WHERE attivo = 1"
            )
            params: list = []
            if q:
                sql += " AND (LOWER(COALESCE(nome,'')) LIKE %s OR LOWER(COALESCE(cognome,'')) LIKE %s OR LOWER(COALESCE(email,'')) LIKE %s)"
                like = f"%{q.lower()}%"
                params += [like, like, like]
            if reparto_sel:
                sql += " AND reparto = %s"
                params.append(reparto_sel)
            if mansione_sel and "mansione" in select_cols:
                sql += " AND mansione = %s"
                params.append(mansione_sel)
            sql += " ORDER BY cognome, nome"
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            dipendenti = [dict(zip(cols, row)) for row in cur.fetchall()]

        with connections["default"].cursor() as cur:
            if "reparto" in select_cols:
                cur.execute(
                    "SELECT DISTINCT reparto FROM anagrafica_dipendenti "
                    "WHERE attivo = 1 AND reparto IS NOT NULL AND reparto <> '' "
                    "ORDER BY reparto"
                )
                reparti = [r[0] for r in cur.fetchall()]
            if "mansione" in select_cols:
                cur.execute(
                    "SELECT DISTINCT mansione FROM anagrafica_dipendenti "
                    "WHERE attivo = 1 AND mansione IS NOT NULL AND mansione <> '' "
                    "ORDER BY mansione"
                )
                mansioni = [r[0] for r in cur.fetchall()]
    except Exception:
        pass

    return render(request, "core/pages/rubrica.html", {
        "page_title": "Rubrica",
        "dipendenti": dipendenti,
        "reparti": reparti,
        "mansioni": mansioni,
        "q": q,
        "reparto_sel": reparto_sel,
        "mansione_sel": mansione_sel,
    })


@login_required
def organigramma(request):
    q = request.GET.get("q", "").strip()
    reparto_sel = request.GET.get("reparto", "").strip()
    mansione_sel = request.GET.get("mansione", "").strip()

    reparti: list[str] = []
    mansioni: list[str] = []
    gruppi: list[dict] = []
    totale = 0

    try:
        select_cols = _anagrafica_columns(["nome", "cognome", "reparto", "mansione", "email", "aliasusername", "attivo"])
        if "attivo" not in select_cols:
            raise RuntimeError("Colonna attivo non presente")
        with connections["default"].cursor() as cur:
            sql = (
                f"SELECT {', '.join(select_cols)} "
                "FROM anagrafica_dipendenti WHERE attivo = 1"
            )
            params: list = []
            if q:
                sql += " AND (LOWER(COALESCE(nome,'')) LIKE %s OR LOWER(COALESCE(cognome,'')) LIKE %s OR LOWER(COALESCE(email,'')) LIKE %s)"
                like = f"%{q.lower()}%"
                params += [like, like, like]
            if reparto_sel and "reparto" in select_cols:
                sql += " AND reparto = %s"
                params.append(reparto_sel)
            if mansione_sel and "mansione" in select_cols:
                sql += " AND mansione = %s"
                params.append(mansione_sel)
            sql += " ORDER BY reparto, mansione, cognome, nome"
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            rows = [dict(zip(cols, row)) for row in cur.fetchall()]

        by_key: dict[tuple[str, str], list[dict]] = {}
        for r in rows:
            reparto = str(r.get("reparto") or "").strip() or "Senza reparto"
            mansione = str(r.get("mansione") or "").strip() or "Senza mansione"
            by_key.setdefault((reparto, mansione), []).append(r)

        grouped_by_reparto: dict[str, dict] = {}
        for (reparto, mansione), people in by_key.items():
            blocco = grouped_by_reparto.setdefault(reparto, {"reparto": reparto, "mansioni": [], "count": 0})
            blocco["mansioni"].append({"mansione": mansione, "count": len(people), "persone": people})
            blocco["count"] += len(people)

        gruppi = sorted(grouped_by_reparto.values(), key=lambda g: g["reparto"].lower())
        for g in gruppi:
            g["mansioni"].sort(key=lambda x: x["mansione"].lower())
            totale += int(g["count"])

        with connections["default"].cursor() as cur:
            if "reparto" in select_cols:
                cur.execute(
                    "SELECT DISTINCT reparto FROM anagrafica_dipendenti "
                    "WHERE attivo = 1 AND reparto IS NOT NULL AND reparto <> '' "
                    "ORDER BY reparto"
                )
                reparti = [r[0] for r in cur.fetchall()]
            if "mansione" in select_cols:
                cur.execute(
                    "SELECT DISTINCT mansione FROM anagrafica_dipendenti "
                    "WHERE attivo = 1 AND mansione IS NOT NULL AND mansione <> '' "
                    "ORDER BY mansione"
                )
                mansioni = [r[0] for r in cur.fetchall()]
    except Exception:
        pass

    return render(
        request,
        "core/pages/organigramma.html",
        {
            "page_title": "Organigramma",
            "q": q,
            "reparto_sel": reparto_sel,
            "mansione_sel": mansione_sel,
            "reparti": reparti,
            "mansioni": mansioni,
            "gruppi": gruppi,
            "totale": totale,
        },
    )


_NOTIFICHE_VISTE = ("attive", "non_lette", "archiviate")


def _filtra_categoria_notifiche(qs, categoria: str):
    """Filtra per categoria (core.notifiche_meta): i tipi non registrati ricadono
    in «operativita», come nell'enforcement delle preferenze."""
    from core.notifiche_meta import CATEGORIE, TIPO_META

    if categoria not in CATEGORIE:
        return qs
    if categoria == "operativita":
        altri = [t for t, m in TIPO_META.items() if m.get("categoria") != "operativita"]
        return qs.exclude(tipo__in=altri)
    return qs.filter(tipo__in=[t for t, m in TIPO_META.items() if m.get("categoria") == categoria])


def _filtra_modulo_notifiche(qs, modulo: str):
    """Filtra per modulo (core.notifiche_meta.MODULI): «altro» comprende anche i tipi non registrati."""
    from core.notifiche_meta import MODULI, TIPO_META, tipi_del_modulo

    if modulo not in MODULI:
        return qs
    if modulo == "altro":
        return qs.exclude(tipo__in=[t for t, m in TIPO_META.items() if m.get("modulo") != "altro"])
    return qs.filter(tipo__in=tipi_del_modulo(modulo))


@login_required
def notifiche(request):
    """Centro notifiche personale: attive / da leggere / archiviate, con filtri.

    Aprire la pagina NON marca nulla come letto: si marca aprendo la singola
    notifica (api_notifica_leggi) o con «Segna tutte come lette»."""
    from datetime import timedelta

    from django.core.paginator import Paginator

    from core.models import Notifica
    from core.notifiche_archivio import data_archiviazione, get_politica
    from core.notifiche_meta import CATEGORIE, MODULI, notifica_meta

    vista = (request.GET.get("vista") or "attive").strip()
    if vista not in _NOTIFICHE_VISTE:
        vista = "attive"
    categoria = (request.GET.get("categoria") or "").strip()
    if categoria not in CATEGORIE:
        categoria = ""
    modulo = (request.GET.get("modulo") or "").strip()
    if modulo not in MODULI:
        modulo = ""
    q = (request.GET.get("q") or "").strip()[:100]
    politica = get_politica()

    legacy_user = get_legacy_user(request.user)
    conteggi = {"attive": 0, "non_lette": 0, "archiviate": 0}
    page = None
    if legacy_user:
        base = Notifica.objects.filter(legacy_user_id=legacy_user.id)
        conteggi = {
            "attive": base.filter(archiviata=False).count(),
            "non_lette": base.filter(archiviata=False, letta=False).count(),
            "archiviate": base.filter(archiviata=True).count(),
        }
        if vista == "archiviate":
            qs = base.filter(archiviata=True)
        elif vista == "non_lette":
            qs = base.filter(archiviata=False, letta=False)
        else:
            qs = base.filter(archiviata=False)
        qs = _filtra_categoria_notifiche(qs, categoria)
        qs = _filtra_modulo_notifiche(qs, modulo)
        if q:
            qs = qs.filter(messaggio__icontains=q)
        qs = qs.order_by("-created_at")
        if (request.GET.get("export") or "").strip().lower() in {"csv", "xlsx"}:
            return export_rows_response(
                rows=qs[:1000],
                columns=[
                    ("Data", "created_at"),
                    ("Tipo", lambda n: notifica_meta(n.tipo)["label"]),
                    ("Messaggio", "messaggio"),
                    ("Letta", lambda n: "Si" if n.letta else "No"),
                    ("Archiviata", lambda n: n.archiviata_il if n.archiviata else ""),
                    ("URL", "url_azione"),
                ],
                filename="notifiche",
                fmt=request.GET.get("export"),
            )
        page = Paginator(qs, 25).get_page(request.GET.get("page"))
        presto = timezone.now() + timedelta(days=7)
        for n in page.object_list:
            n.archivio_il = data_archiviazione(n, politica)
            n.archivio_presto = bool(n.archivio_il and not n.letta and n.archivio_il <= presto)

    filtri_qs = urlencode({k: v for k, v in (("vista", vista), ("categoria", categoria), ("modulo", modulo), ("q", q)) if v})
    filtri_tab = urlencode({k: v for k, v in (("categoria", categoria), ("modulo", modulo)) if v})
    return render(request, "core/pages/notifiche.html", {
        "page_title": "Notifiche",
        "page_obj": page,
        "notifiche_list": list(page.object_list) if page else [],
        "vista": vista,
        "categoria": categoria,
        "q": q,
        "categorie": list(CATEGORIE.items()),
        "modulo": modulo,
        "moduli": list(MODULI.items()),
        "filtri_tab": filtri_tab,
        "conteggi": conteggi,
        "unread_count": conteggi["non_lette"],
        "politica": politica,
        "filtri_qs": filtri_qs,
    })


@login_required
def notifiche_impostazioni(request):
    """Impostazioni notifiche dell'utente: gestisci le preferenze per categoria
    anche dopo l'onboarding. Effettive ovunque via core.notifiche_prefs."""
    from core.models import NotificaCanali, PushIscrizione, UserOnboarding
    from core.notifiche_prefs import is_category_enabled_globally
    from core.push import chiave_pubblica, push_configurato

    onb, _ = UserOnboarding.objects.get_or_create(user=request.user)
    canali = NotificaCanali.objects.filter(user=request.user).first()

    if request.method == "POST" and request.POST.get("azione") == "non_ero_io":
        from core.dispositivi import non_ero_io
        from core.models import DispositivoAccesso

        disp = DispositivoAccesso.objects.filter(user=request.user, pk=request.POST.get("dispositivo") or 0).first()
        if disp is not None and not disp.non_riconosciuto:
            non_ero_io(request, disp)
            messages.warning(request, "Abbiamo chiuso la sessione di quel dispositivo e avvisato la sicurezza IT. "
                                      "Cambia subito la password.")
        return redirect(reverse("notifiche_impostazioni") + "#ni-accessi")
    if request.method == "POST":
        cfg = onb.notifiche_config if isinstance(onb.notifiche_config, dict) else {}
        push_categorie = []
        for spec in _ONBOARDING_NOTIFICATION_SPECS:
            key = str(spec["key"])
            cfg[key] = request.POST.get(f"notifiche_{key}") == "1"
            if cfg[key] and request.POST.get(f"push_{key}") == "1":
                push_categorie.append(key)
        onb.notifiche_config = cfg
        onb.save(update_fields=["notifiche_config"])
        try:
            digest_giorni = int(request.POST.get("digest_giorni") or 7)
        except (TypeError, ValueError):
            digest_giorni = 7
        if digest_giorni not in dict(NotificaCanali.DIGEST_GIORNI_CHOICES):
            digest_giorni = 7
        canali = canali or NotificaCanali(user=request.user)
        canali.push_categorie = push_categorie
        canali.digest_scadenze = request.POST.get("digest_scadenze") == "1"
        canali.digest_giorni = digest_giorni
        canali.outlook_scadenze = request.POST.get("outlook_scadenze") == "1"
        canali.sicurezza_mail = request.POST.get("sicurezza_mail") == "1"
        canali.save()
        messages.success(request, "Preferenze notifiche salvate.")
        return redirect("notifiche_impostazioni")

    saved = onb.notifiche_config if isinstance(onb.notifiche_config, dict) else {}
    options = [
        {
            "key": str(spec["key"]),
            "label": str(spec["label"]),
            "description": str(spec["description"]),
            "enabled": bool(saved.get(str(spec["key"]), bool(spec.get("default", True)))),
            "global_off": not is_category_enabled_globally(str(spec["key"])),
            "push": bool(canali and canali.push_per_categoria(str(spec["key"]))),
        }
        for spec in _ONBOARDING_NOTIFICATION_SPECS
    ]
    return render(request, "core/pages/notifiche_impostazioni.html", {
        "page_title": "Impostazioni notifiche",
        "options": options,
        "push_configurato": push_configurato(),
        "vapid_public_key": chiave_pubblica(),
        "dispositivi": list(PushIscrizione.objects.filter(user=request.user, attiva=True)),
        "digest_scadenze": bool(canali and canali.digest_scadenze),
        "digest_giorni": int(canali.digest_giorni) if canali else 7,
        "digest_giorni_choices": NotificaCanali.DIGEST_GIORNI_CHOICES,
        "outlook_scadenze": bool(canali and canali.outlook_scadenze),
        "outlook_ultimo_sync": canali.outlook_ultimo_sync if canali else None,
        "outlook_errore": canali.outlook_errore if canali else "",
        "outlook_disponibile": _graph_configurato(),
        "sicurezza_mail": bool(canali.sicurezza_mail) if canali else True,
        "accessi": _accessi_recenti(request),
    })


def _accessi_recenti(request) -> list:
    from core.dispositivi import _impronta, _token_dal_cookie
    from core.models import DispositivoAccesso

    token = _token_dal_cookie(request)
    corrente = _impronta(token) if token else ""
    righe = list(DispositivoAccesso.objects.filter(user=request.user)[:15])
    for r in righe:
        r.questo = bool(corrente) and r.token_hash == corrente
    return righe


def _graph_configurato() -> bool:
    from core import m365_graph

    return m365_graph.configurato()


@login_required
@require_POST
def stop_impersonation(request):
    state = get_impersonation_state(request)
    if not state or not getattr(request, "impersonation_active", False):
        messages.info(request, "Nessuna impersonazione attiva.")
        return redirect("dashboard_home")

    admin_display = display_name_for_user(
        django_user=getattr(request, "impersonator_user", None),
        legacy_user=getattr(request, "impersonator_legacy_user", None),
    )
    target_display = display_name_for_user(
        django_user=getattr(request, "impersonated_user", None) or getattr(request, "user", None),
        legacy_user=getattr(request, "impersonated_legacy_user", None) or getattr(request, "legacy_user", None),
    )
    next_url = safe_next(request, request.POST.get("next"), "dashboard_home")
    if is_impersonation_stop_path(next_url):
        next_url = "dashboard_home"

    log_action(
        request,
        "impersonation_stop",
        "core",
        {
            "target_legacy_user_id": getattr(getattr(request, "impersonated_legacy_user", None), "id", None),
            "target_display": target_display,
        },
    )
    clear_impersonation_state(request)
    messages.success(request, f"Impersonazione terminata. Sei tornato a {admin_display or 'amministratore'}.")
    return redirect(next_url)


@login_required
@require_POST
def api_notifica_leggi(request, notifica_id: int):
    from core.models import Notifica
    legacy_user = get_legacy_user(request.user)
    if not legacy_user:
        return JsonResponse({"ok": False, "error": "Utente non trovato"}, status=403)
    from core.notifiche_archivio import segna_lette

    qs = Notifica.objects.filter(id=notifica_id, legacy_user_id=legacy_user.id)
    if not qs.exists():
        return JsonResponse({"ok": False, "error": "Notifica non trovata"}, status=404)
    segna_lette(qs)
    return JsonResponse({"ok": True, "unread_count": _unread_notifiche(legacy_user.id)})


def _unread_notifiche(legacy_user_id: int) -> int:
    from core.models import Notifica

    return Notifica.objects.filter(legacy_user_id=legacy_user_id, archiviata=False, letta=False).count()


@login_required
@require_POST
def api_notifica_archivia(request, notifica_id: int):
    """Archivia (o ripristina con ``?azione=ripristina``) una notifica propria."""
    from core.models import Notifica
    from core.notifiche_archivio import MOTIVO_UTENTE, archivia, ripristina

    legacy_user_id = _current_legacy_user_id(request)
    if not legacy_user_id:
        return JsonResponse({"ok": False, "error": "Utente non trovato"}, status=403)
    qs = Notifica.objects.filter(id=notifica_id, legacy_user_id=legacy_user_id)
    if not qs.exists():
        return JsonResponse({"ok": False, "error": "Notifica non trovata"}, status=404)
    if (request.GET.get("azione") or request.POST.get("azione") or "") == "ripristina":
        ripristina(qs)
    else:
        archivia(qs, MOTIVO_UTENTE)
    return JsonResponse({"ok": True, "unread_count": _unread_notifiche(legacy_user_id)})


@login_required
@require_POST
def api_notifiche_archivia_lette(request):
    """Archivia in blocco tutte le notifiche già lette dell'utente."""
    from core.models import Notifica
    from core.notifiche_archivio import MOTIVO_UTENTE, archivia

    legacy_user_id = _current_legacy_user_id(request)
    if not legacy_user_id:
        return JsonResponse({"ok": False, "error": "Utente non trovato"}, status=403)
    updated = archivia(Notifica.objects.filter(legacy_user_id=legacy_user_id, letta=True), MOTIVO_UTENTE)
    return JsonResponse({"ok": True, "updated": updated, "unread_count": _unread_notifiche(legacy_user_id)})


@login_required
@require_POST
def api_notifiche_popup_ack(request):
    """Marca come popup_shown=True le notifiche indicate mostrate nella UI globale."""
    from core.models import Notifica
    legacy_user = get_legacy_user(request.user)
    if not legacy_user:
        return JsonResponse({"ok": False}, status=403)
    try:
        data = json.loads(request.body)
        ids = [int(i) for i in (data.get("ids") or []) if str(i).lstrip("-").isdigit()]
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"ok": False, "error": "JSON non valido"}, status=400)
    if ids:
        Notifica.objects.filter(
            id__in=ids,
            legacy_user_id=legacy_user.id,
        ).update(popup_shown=True)
    return JsonResponse({"ok": True})


@login_required
def api_notifiche_panel(request):
    return render(request, "core/components/notification_center_panel.html", _notification_panel_context(request))


@login_required
def api_notifiche_live(request):
    """Endpoint leggero per badge e popup live delle notifiche in-app."""
    from core.models import Notifica

    legacy_user_id = _current_legacy_user_id(request)
    if not legacy_user_id:
        return JsonResponse({"ok": False, "error": "Utente non trovato"}, status=403)
    qs = Notifica.objects.filter(legacy_user_id=legacy_user_id, archiviata=False)
    popup_notifications = list(
        qs.filter(letta=False, popup_shown=False).order_by("-created_at")[:5]
    )
    return JsonResponse({
        "ok": True,
        "unread_count": qs.filter(letta=False).count(),
        "popup_notifications": [
            _notification_payload(notifica)
            for notifica in popup_notifications
        ],
        "poll_after_ms": 15000,
    })


@login_required
@require_POST
def api_notifiche_mark_all_read(request):
    from core.models import Notifica

    legacy_user_id = _current_legacy_user_id(request)
    if not legacy_user_id:
        return JsonResponse({"ok": False, "error": "Utente non trovato"}, status=403)
    from core.notifiche_archivio import segna_lette

    updated = segna_lette(Notifica.objects.filter(legacy_user_id=legacy_user_id, archiviata=False))
    return JsonResponse({"ok": True, "updated": updated})


_VALID_NAV_MODES = {"top", "side"}
_VALID_THEME_MODES = {"light", "dark"}
_VALID_FONT_SCALES = {"small", "normal", "large", "xl"}


@login_required
def ui_prefs_page(request):
    if request.method == "POST":
        nav_mode = request.POST.get("nav_mode", "").strip()
        theme_mode = request.POST.get("theme_mode", "").strip()
        font_scale = request.POST.get("font_scale", "").strip()
        sidebar_collapsed_raw = request.POST.get("sidebar_collapsed", "0").strip()
        sidebar_footer_actions_raw = request.POST.get("sidebar_footer_actions") if "sidebar_footer_actions" in request.POST else None
        _prefs, _session_data = _save_user_ui_preferences(
            request,
            nav_mode=nav_mode,
            theme_mode=theme_mode,
            font_scale=font_scale,
            sidebar_collapsed_raw=sidebar_collapsed_raw,
            sidebar_footer_actions_raw=sidebar_footer_actions_raw,
        )
        return redirect(reverse("ui_prefs_page") + "?saved=1")

    current = _get_current_ui_prefs_for_user(request.user)
    sidebar_footer_catalog = get_sidebar_footer_catalog()
    return render(request, "core/pages/ui_prefs.html", {
        "page_title": "Preferenze interfaccia",
        "current": current,
        "saved": request.GET.get("saved") == "1",
        "sidebar_footer_catalog": sidebar_footer_catalog,
    })


@login_required
@require_POST
def api_ui_prefs_save(request):  # route: ui_prefs_api_save
    nav_mode = request.POST.get("nav_mode", "").strip()
    theme_mode = request.POST.get("theme_mode", "").strip()
    font_scale = request.POST.get("font_scale", "").strip()
    sidebar_collapsed_raw = request.POST.get("sidebar_collapsed", "").strip()
    sidebar_footer_actions_raw = request.POST.get("sidebar_footer_actions") if "sidebar_footer_actions" in request.POST else None

    _prefs, session_data = _save_user_ui_preferences(
        request,
        nav_mode=nav_mode,
        theme_mode=theme_mode,
        font_scale=font_scale,
        sidebar_collapsed_raw=sidebar_collapsed_raw,
        sidebar_footer_actions_raw=sidebar_footer_actions_raw,
    )

    return JsonResponse({"ok": True, "prefs": session_data})


@login_required
def api_table_prefs(request, table_id: str):
    """GET/POST/DELETE delle preferenze tabella per (utente, table_id).

    Vedi `docs/ai/TABELLE_PERSONALIZZABILI.md`. Lo stato è un blob JSON opaco
    salvato dal JS `fm-table-enhanced.js`. Il backend non interpreta il contenuto.

    - GET    → ritorna `{"ok": true, "state": {...}}` (vuoto se mai salvato).
    - POST   → body JSON `{"state": {...}}`; upsert sul record (utente, table_id).
    - DELETE → rimuove il record (reset preferenze al default).
    """
    from core.models import UserTablePreference

    table_id = (table_id or "").strip()
    if not table_id or len(table_id) > 100:
        return JsonResponse({"ok": False, "error": "table_id non valido"}, status=400)

    if request.method == "GET":
        from core.models import SharedTableView

        pref = UserTablePreference.objects.filter(user=request.user, table_id=table_id).first()
        # Vista comune predefinita: come si apre la tabella per chi non ha preferenze proprie.
        default = (SharedTableView.objects.filter(table_id=table_id, predefinita=True)
                   .values("nome", "state_json").first())
        return JsonResponse({
            "ok": True,
            "state": (pref.state_json if pref else None) or {},
            "default": {"nome": default["nome"], "stato": default["state_json"] or {}} if default else None,
        })

    if request.method == "POST":
        try:
            data = json.loads(request.body or b"{}")
        except (ValueError, TypeError, json.JSONDecodeError):
            return JsonResponse({"ok": False, "error": "JSON non valido"}, status=400)
        state = data.get("state")
        if not isinstance(state, dict):
            return JsonResponse({"ok": False, "error": "campo 'state' deve essere un oggetto"}, status=400)
        # Cap dimensione blob (evita abuso): 32 KB. Le tabelle con molte colonne
        # (es. Cedolini, una colonna per voce retributiva) tra visibili, ordine e
        # larghezze superano i 10 KB di prima.
        try:
            blob = json.dumps(state)
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "state non serializzabile"}, status=400)
        if len(blob) > 32768:
            return JsonResponse({"ok": False, "error": "state troppo grande"}, status=400)
        UserTablePreference.objects.update_or_create(
            user=request.user, table_id=table_id,
            defaults={"state_json": state},
        )
        return JsonResponse({"ok": True})

    if request.method == "DELETE":
        UserTablePreference.objects.filter(user=request.user, table_id=table_id).delete()
        return JsonResponse({"ok": True})

    from django.http import HttpResponseNotAllowed
    return HttpResponseNotAllowed(["GET", "POST", "DELETE"])


SHARED_TABLE_VIEWS_MAX = 20


def can_manage_shared_table_views(request) -> bool:
    """Chi può salvare, eliminare e rendere predefinite le viste comuni: gli amministratori."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    try:
        return is_legacy_admin(getattr(request, "legacy_user", None) or get_legacy_user(user))
    except Exception:  # noqa: BLE001 - fail-closed
        return False


def api_table_views_shared(request, table_id: str):
    """Viste comuni di una tabella (uguali per tutti), menu «Viste ▾» di fm-table-enhanced.

    - GET    → ``{"ok", "viste": [{id, nome, stato, predefinita}], "can_manage"}``; per tutti.
    - POST   → ``{"nome", "stato", "predefinita"}``: crea o sostituisce per nome; solo admin.
      Con ``{"id", "predefinita"}`` e senza ``stato`` cambia solo la predefinita.
    - DELETE → ``?id=N``; solo admin.

    Niente ``@login_required``: le chiamate sono AJAX, l'anonimo riceve JSON 401.
    """
    from django.db import transaction
    from django.http import HttpResponseNotAllowed

    from core.models import SharedTableView

    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "error": "Accesso richiesto"}, status=401)
    table_id = (table_id or "").strip()
    if not table_id or len(table_id) > 100:
        return JsonResponse({"ok": False, "error": "table_id non valido"}, status=400)
    can_manage = can_manage_shared_table_views(request)

    if request.method == "GET":
        viste = [
            {"id": v.pk, "nome": v.nome, "stato": v.state_json or {}, "predefinita": v.predefinita}
            for v in SharedTableView.objects.filter(table_id=table_id).order_by("nome")
        ]
        return JsonResponse({"ok": True, "viste": viste, "can_manage": can_manage})

    if request.method not in ("POST", "DELETE"):
        return HttpResponseNotAllowed(["GET", "POST", "DELETE"])
    if not can_manage:
        return JsonResponse({"ok": False, "error": "Solo gli amministratori gestiscono le viste comuni"}, status=403)

    if request.method == "DELETE":
        try:
            pk = int(request.GET.get("id") or 0)
        except (TypeError, ValueError):
            pk = 0
        nome = SharedTableView.objects.filter(table_id=table_id, pk=pk).values_list("nome", flat=True).first()
        SharedTableView.objects.filter(table_id=table_id, pk=pk).delete()
        if nome:
            log_action(request, "table_view_shared_deleted", "core", {"table_id": table_id, "nome": nome})
        return JsonResponse({"ok": True})

    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, TypeError):
        return JsonResponse({"ok": False, "error": "JSON non valido"}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"ok": False, "error": "JSON non valido"}, status=400)
    predefinita = bool(data.get("predefinita"))

    # Solo la predefinita (stella nel menu).
    if "stato" not in data:
        try:
            pk = int(data.get("id") or 0)
        except (TypeError, ValueError):
            pk = 0
        vista = SharedTableView.objects.filter(table_id=table_id, pk=pk).first()
        if vista is None:
            return JsonResponse({"ok": False, "error": "Vista non trovata"}, status=404)
        with transaction.atomic():
            if predefinita:
                SharedTableView.objects.filter(table_id=table_id, predefinita=True).exclude(pk=pk).update(predefinita=False)
            vista.predefinita = predefinita
            vista.aggiornata_da = request.user
            vista.save(update_fields=["predefinita", "aggiornata_da", "aggiornata_il"])
        return JsonResponse({"ok": True})

    nome = " ".join(str(data.get("nome") or "").split())[:60]
    stato = data.get("stato")
    if not nome:
        return JsonResponse({"ok": False, "error": "Nome obbligatorio"}, status=400)
    if not isinstance(stato, dict):
        return JsonResponse({"ok": False, "error": "campo 'stato' deve essere un oggetto"}, status=400)
    try:
        blob = json.dumps(stato)
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "stato non serializzabile"}, status=400)
    if len(blob) > 32768:
        return JsonResponse({"ok": False, "error": "stato troppo grande"}, status=400)
    esistente = SharedTableView.objects.filter(table_id=table_id, nome__iexact=nome).first()
    if esistente is None and SharedTableView.objects.filter(table_id=table_id).count() >= SHARED_TABLE_VIEWS_MAX:
        return JsonResponse({"ok": False, "error": f"Al massimo {SHARED_TABLE_VIEWS_MAX} viste comuni per tabella"}, status=400)
    with transaction.atomic():
        if predefinita:
            SharedTableView.objects.filter(table_id=table_id, predefinita=True).update(predefinita=False)
        if esistente is None:
            esistente = SharedTableView(table_id=table_id)
        esistente.nome = nome
        esistente.state_json = stato
        esistente.predefinita = predefinita
        esistente.aggiornata_da = request.user
        esistente.save()
    log_action(request, "table_view_shared_saved", "core", {"table_id": table_id, "nome": nome, "predefinita": predefinita})
    return JsonResponse({"ok": True, "id": esistente.pk})


def sidebar_toggle_save(request):
    """Endpoint dedicato e leggero per salvare solo sidebar_collapsed.

    Non usa @login_required (che farebbe redirect 302): restituisce JSON 401
    per utenti non autenticati, così il client AJAX non va in errore silenzioso.
    CSRF verificato automaticamente da CsrfViewMiddleware su ogni POST.
    """
    if request.method != "POST":
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(["POST"])

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return JsonResponse({"ok": False, "reason": "unauthenticated"}, status=401)

    raw = request.POST.get("sidebar_collapsed", "").strip()
    if raw not in {"0", "1"}:
        return JsonResponse({"ok": False, "reason": "invalid_value"}, status=400)

    collapsed = raw == "1"

    # Crea il record solo se non esiste ancora; altrimenti aggiorna solo il campo.
    prefs, created = UserUiPreference.objects.get_or_create(
        user=request.user,
        defaults={
            "nav_mode": _UI_PREFS_DEFAULTS["nav_mode"],
            "theme_mode": "light",
            "font_scale": "normal",
            "sidebar_collapsed": collapsed,
            "sidebar_footer_actions": None,
        },
    )
    if not created:
        prefs.sidebar_collapsed = collapsed
        prefs.save(update_fields=["sidebar_collapsed"])

    # Aggiorna cache di sessione senza invalidarla completamente
    cached = request.session.get(_UI_PREFS_SESSION_KEY)
    if isinstance(cached, dict) and "nav_mode" in cached:
        cached["theme_mode"] = cached.get("theme_mode") or getattr(prefs, "theme_mode", "light")
        cached["sidebar_collapsed"] = collapsed
        cached["sidebar_footer_actions"] = normalize_sidebar_footer_actions(
            cached.get("sidebar_footer_actions"), fallback_to_default=True
        )
    else:
        cached = {
            "nav_mode": prefs.nav_mode,
            "theme_mode": getattr(prefs, "theme_mode", "light"),
            "font_scale": prefs.font_scale,
            "sidebar_collapsed": collapsed,
            "sidebar_footer_actions": normalize_sidebar_footer_actions(
                prefs.sidebar_footer_actions, fallback_to_default=True
            ),
        }
    try:
        request.session[_UI_PREFS_SESSION_KEY] = cached
    except Exception:
        pass

    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# Onboarding wizard (primo accesso)
# ---------------------------------------------------------------------------

@login_required
def onboarding_wizard(request):
    """Wizard di primo accesso: raccoglie contatti, UI prefs e preferenze notifiche."""
    from core.models import UserOnboarding

    onboarding = UserOnboarding.get_or_create_for(request.user)

    # Se già completato/esentato, vai alla dashboard
    if onboarding.is_done():
        return redirect("dashboard_home")

    notification_options = _build_onboarding_notification_options(request, onboarding=onboarding)
    visible_notification_options = [option for option in notification_options if option["visible"]]

    if request.method == "POST":
        email_contatto = request.POST.get("email_contatto", "").strip()
        cellulare_contatto = request.POST.get("cellulare_contatto", "").strip()

        # Raccoglie tutti i toggle "notifiche_*" dal POST in modo dinamico —
        # aggiungere nuovi moduli al wizard non richiede modifiche qui.
        nav_mode = request.POST.get("nav_mode", "").strip()
        theme_mode = request.POST.get("theme_mode", "").strip()
        font_scale = request.POST.get("font_scale", "").strip()
        sidebar_collapsed_raw = request.POST.get("sidebar_collapsed", "0").strip()
        sidebar_footer_actions_raw = request.POST.getlist("sidebar_footer_actions")

        existing_config = onboarding.notifiche_config if isinstance(onboarding.notifiche_config, dict) else {}
        known_keys = {str(spec["key"]) for spec in _ONBOARDING_NOTIFICATION_SPECS}
        notifiche_config = {
            key: bool(value)
            for key, value in existing_config.items()
            if key not in known_keys
        }
        for option in notification_options:
            key = str(option["key"])
            if option["visible"]:
                notifiche_config[key] = request.POST.get(f"notifiche_{key}") == "1"
            else:
                notifiche_config[key] = False

        _prefs, _session_data = _save_user_ui_preferences(
            request,
            nav_mode=nav_mode,
            theme_mode=theme_mode,
            font_scale=font_scale,
            sidebar_collapsed_raw=sidebar_collapsed_raw,
            sidebar_footer_actions_raw=sidebar_footer_actions_raw,
        )

        onboarding.email_contatto = email_contatto
        onboarding.cellulare_contatto = cellulare_contatto
        onboarding.notifiche_config = notifiche_config
        # Push per categoria scelta nel wizard (stesso campo delle Impostazioni notifiche).
        from core.models import NotificaCanali

        canali_onb = NotificaCanali.objects.filter(user=request.user).first() or NotificaCanali(user=request.user)
        canali_onb.push_categorie = [
            str(o["key"]) for o in notification_options
            if o["visible"] and notifiche_config.get(str(o["key"])) and request.POST.get(f"push_{o['key']}") == "1"
        ]
        canali_onb.save()
        onboarding.completed = True
        onboarding.completed_at = timezone.now()
        onboarding.save()

        try:
            log_action(
                request,
                "onboarding_completato",
                "core",
                {
                    "wizard": "primo_accesso",
                    "email_contatto": email_contatto,
                    "ui_nav_mode": nav_mode,
                    "ui_theme_mode": theme_mode,
                },
            )
        except Exception:
            pass

        messages.success(request, "Profilo configurato. Benvenuto nel portale!")
        return redirect("dashboard_home")

    # Prefill: usa email django user se disponibile, cellulare da UserExtraInfo se presente
    prefill_email = onboarding.email_contatto or request.user.email or ""
    prefill_cellulare = onboarding.cellulare_contatto
    if not prefill_cellulare:
        try:
            from core.legacy_utils import get_legacy_user as _glu
            lu = _glu(request.user)
            if lu:
                extra = UserExtraInfo.objects.filter(legacy_user_id=lu.id).first()
                if extra:
                    prefill_cellulare = extra.cellulare or ""
        except Exception:
            pass
    ui_prefs_current = _get_current_ui_prefs_for_user(request.user)

    return render(request, "core/pages/onboarding_wizard.html", {
        "page_title": "Benvenuto",
        "prefill_email": prefill_email,
        "prefill_cellulare": prefill_cellulare,
        "onboarding": onboarding,
        "notification_options": notification_options,
        "visible_notification_options": visible_notification_options,
        "sidebar_footer_catalog": get_sidebar_footer_catalog(),
        "ui_prefs_current": ui_prefs_current,
        "push_configurato": _push_configurato(),
        "vapid_public_key": _push_chiave_pubblica(),
    })


def _push_configurato() -> bool:
    from core.push import push_configurato

    return push_configurato()


def _push_chiave_pubblica() -> str:
    from core.push import chiave_pubblica

    return chiave_pubblica()


@require_POST
@login_required
def api_onboarding_email_save(request):
    """Salva solo l'email di contatto dell'onboarding per l'utente corrente."""
    from core.models import UserOnboarding
    import re

    email = request.POST.get("email_contatto", "").strip()
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        return JsonResponse({"ok": False, "reason": "email_invalida"}, status=400)

    onboarding = UserOnboarding.get_or_create_for(request.user)
    onboarding.email_contatto = email
    onboarding.save(update_fields=["email_contatto"])
    return JsonResponse({"ok": True, "email_contatto": email})


@require_POST
@login_required
def api_onboarding_reset(request, user_id: int):
    """Resetta il wizard di onboarding per un utente specifico (solo admin)."""
    from core.models import UserOnboarding

    if not (request.user.is_superuser or is_legacy_admin(get_legacy_user(request.user))):
        return JsonResponse({"ok": False, "reason": "forbidden"}, status=403)

    from django.contrib.auth import get_user_model
    User = get_user_model()
    try:
        target_user = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return JsonResponse({"ok": False, "reason": "user_not_found"}, status=404)

    onboarding, _ = UserOnboarding.objects.get_or_create(user=target_user)
    action = request.POST.get("action", "reset")

    if action == "skip":
        onboarding.skipped = True
        onboarding.completed = False
        onboarding.reset_at = timezone.now()
        onboarding.reset_by = request.user
        onboarding.save(update_fields=["skipped", "completed", "reset_at", "reset_by"])
        try:
            log_action(
                request,
                "onboarding_esentato",
                "core",
                {"target_username": target_user.username, "action": "skip"},
            )
        except Exception:
            pass
        return JsonResponse({"ok": True, "stato": "esentato"})
    else:
        # reset: rimanda il wizard
        onboarding.completed = False
        onboarding.skipped = False
        onboarding.completed_at = None
        onboarding.reset_at = timezone.now()
        onboarding.reset_by = request.user
        onboarding.save(update_fields=["completed", "skipped", "completed_at", "reset_at", "reset_by"])
        try:
            log_action(
                request,
                "onboarding_reset",
                "core",
                {"target_username": target_user.username, "action": "reset"},
            )
        except Exception:
            pass
        return JsonResponse({"ok": True, "stato": "reset"})


class _ModuleHidden(Exception):
    """Sentinella interna: il modulo non è visibile all'utente → salta il blocco."""


def _global_search_module_allowed(request, path: str) -> bool:
    """True se l'utente può vedere il modulo a cui appartiene ``path``, riusando la
    stessa decisione ACL della navigazione (superuser sempre True). Evita che la
    ricerca globale esponga dati (nominativi, motivazioni DPI, client_name/part_number
    KICK-OFF, ecc.) di moduli a cui l'utente non avrebbe accesso. Cache per-request."""
    if getattr(request.user, "is_superuser", False):
        return True
    cache = getattr(request, "_global_search_acl_cache", None)
    if cache is None:
        cache = {}
        setattr(request, "_global_search_acl_cache", cache)
    if path in cache:
        return cache[path]
    # La ricerca parte a ogni tasto: la decisione per (utente, modulo) resta valida
    # per GLOBAL_SEARCH_ACL_CACHE_SECONDS (0 = spento) o finché cambia la versione dei permessi.
    import time as _time

    durata = int(getattr(settings, "GLOBAL_SEARCH_ACL_CACHE_SECONDS", 120) or 0)
    chiave = None
    if durata > 0 and getattr(request.user, "pk", None):
        from core.permessi.cache import versione_permessi

        chiave = (request.user.pk, versione_permessi(), path)
    memo = _GS_ACL_MEMO.get(chiave) if chiave else None
    if memo is not None and memo[1] > _time.monotonic():
        cache[path] = memo[0]
        return memo[0]
    allowed = False
    try:
        from core.acl_v2 import resolve_acl_access
        from core.legacy_utils import get_legacy_user
        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        decision = resolve_acl_access(
            path=path,
            legacy_user=legacy_user,
            django_user=request.user,
            request=request,
            include_legacy_diagnostic=False,
        )
        allowed = bool(decision.get("allowed", False))
    except Exception:
        cache[path] = False
        return False
    cache[path] = allowed
    if chiave:
        if len(_GS_ACL_MEMO) > 5000:
            _GS_ACL_MEMO.clear()
        _GS_ACL_MEMO[chiave] = (allowed, _time.monotonic() + durata)
    return allowed


_GS_ACL_MEMO: dict = {}


def _cerca_processi_qualificati(request, q: str, limite: int = 5) -> list[dict]:
    """Processi MOD.128 per nome, sigla o titolo della sezione, riferimento o cliente.

    Un processo con la sezione dedicata porta alla sezione (una riga per sigla, anche se
    la sigla raccoglie più processi); gli altri alla scheda del processo.
    """
    from anagrafica.models_mpq import ProcessoQualificato
    from anagrafica.services.mpq_sezioni import normalizza_sigla, url_asset, url_qualifiche

    trovati = (ProcessoQualificato.objects
               .filter(Q(nome__icontains=q) | Q(sezione_sigla__icontains=q) | Q(sezione_titolo__icontains=q)
                       | Q(riferimenti__codice__icontains=q) | Q(cliente__nome__icontains=q))
               .select_related("cliente").distinct().order_by("-sezione_dedicata", "nome")[:limite * 3])
    righe, sigle = [], set()
    for p in trovati:
        sigla = normalizza_sigla(p.sezione_sigla)
        if p.sezione_in_qualifiche or (p.sezione_in_asset and _global_search_module_allowed(request, "/assets/lista/")):
            if sigla in sigle:
                continue
            sigle.add(sigla)
            titolo = (p.sezione_titolo or "").strip()
            righe.append({
                "tipo": "processo",
                "label": f"{sigla} – {titolo}" if titolo else sigla,
                "sub": f"Sezione dedicata · {p.nome}",
                "url": url_qualifiche(sigla) if p.sezione_in_qualifiche else url_asset(sigla),
            })
        else:
            righe.append({
                "tipo": "processo",
                "label": p.nome,
                "sub": " · ".join(x for x in (str(p.cliente.nome) if p.cliente_id else "", p.get_stato_display()) if x),
                "url": reverse("anagrafica:mpq_processo_detail", args=[p.pk]),
            })
        if len(righe) >= limite:
            break
    return righe


def _cerca_sapere(request, q: str, limite: int = 6) -> list[dict]:
    """Risorse (titolo, descrizione, nome file, categoria) e cataloghi della stanza Sapere
    che l'utente può aprire. Il testo dentro i documenti lo cerca l'assistente
    (``/assistente-ai/api/cerca-documenti/``), che ne indicizza il contenuto."""
    from core.hub_bacheca import link_visible_to_role
    from core.models import Catalogo, CatalogoVoce, HubLink, HubLinkCategory
    from core.sapere import catalogo_visibile, identita

    ident = identita(request)
    righe: list[dict] = []
    links = (HubLink.objects.filter(is_visible=True)
             .filter(Q(title__icontains=q) | Q(description__icontains=q)
                     | Q(original_filename__icontains=q) | Q(category__name__icontains=q)
                     | Q(sigla__icontains=q))
             .select_related("category").prefetch_related("role_accesses")
             .order_by("order", "title")[:limite * 4])
    for link in links:
        if not link_visible_to_role(link, ident.role_id, ident.is_admin):
            continue
        sezione = "Risorse self-help" if link.category.sezione == HubLinkCategory.SEZIONE_SELF_HELP else "Documenti"
        righe.append({
            "tipo": "sapere",
            "label": link.title,
            "sub": " · ".join(x for x in (sezione, link.category.name, link.description) if x),
            "url": link.resolve_href(),
        })
        if len(righe) >= limite:
            return righe
    cataloghi = (Catalogo.objects.filter(is_visible=True)
                 .filter(Q(titolo__icontains=q) | Q(descrizione__icontains=q)
                         | Q(voci__tipo=CatalogoVoce.TIPO_COLLEGAMENTO, voci__titolo__icontains=q))
                 .prefetch_related("role_accesses").distinct().order_by("ordine", "titolo")[:limite])
    for catalogo in cataloghi:
        if not catalogo_visibile(catalogo, ident):
            continue
        righe.append({
            "tipo": "sapere",
            "label": catalogo.titolo,
            "sub": " · ".join(x for x in ("Catalogo", catalogo.descrizione) if x),
            "url": reverse("sapere_catalogo", args=[catalogo.slug]),
        })
        if len(righe) >= limite:
            break
    return righe


def _cerca_report(request, q: str, limite: int = 8) -> list[dict]:
    """Tutti i report del portale che l'utente può aprire (``core.report_ricerca``): catalogo del Centro
    report, catalogo report asset, modelli della Reportistica, report asset salvati."""
    from core import report_ricerca

    return report_ricerca.cerca(request, q, puo_aprire=_global_search_module_allowed, limite=limite)


_GS_ESECUTORE = None
_GS_ESECUTORE_LOCK = threading.Lock()
_GS_RISULTATI: dict = {}
# Fonti partite e non ancora consegnate: (chiave della domanda, nome della fonte) -> (futuro, scadenza).
# La seconda richiesta («fonti in arrivo») riprende il lavoro già avviato nello stesso processo invece
# di rifarlo; in un altro processo la fonte si ricalcola.
_GS_IN_CORSO: dict = {}
_GS_IN_CORSO_LOCK = threading.Lock()
_GS_IN_CORSO_SECONDI = 90
# Ultima domanda di ogni persona in questo processo: le fonti di una domanda superata (si è scritto
# altro) che non sono ancora partite non partono più, così non tengono occupati i thread.
_GS_ULTIMA_DOMANDA: dict = {}


class _GsSuperata(Exception):
    """La persona ha già cercato altro: la fonte non serve più."""


def _gs_esecutore():
    global _GS_ESECUTORE
    if _GS_ESECUTORE is None:
        with _GS_ESECUTORE_LOCK:
            if _GS_ESECUTORE is None:
                from concurrent.futures import ThreadPoolExecutor

                n = max(1, int(getattr(settings, "GLOBAL_SEARCH_WORKERS", 3) or 3))
                _GS_ESECUTORE = ThreadPoolExecutor(max_workers=n, thread_name_prefix="ricerca")
    return _GS_ESECUTORE


from .sql_testi_fissi import testi_a_lunghezza_fissa  # noqa: E402


def _gs_in_thread(blocco):
    """Un blocco della ricerca in un thread dell'esecutore, con le sue connessioni al database.

    Ritorna ``(righe, millisecondi, esito)`` con esito ``ok`` / ``errore`` / ``superata``: i tempi per
    fonte finiscono nella risposta e nel log.
    """
    from django.db import close_old_connections

    close_old_connections()  # scadute (CONN_MAX_AGE) o rotte da un errore precedente
    out: list = []
    inizio = time.perf_counter()
    esito = "ok"
    try:
        with testi_a_lunghezza_fissa():  # ogni lettera in più non deve far ricompilare la query
            blocco(out)
    except _GsSuperata:
        esito = "superata"
    except Exception:
        esito = "errore"
        logging.getLogger(__name__).warning("ricerca globale: blocco fallito", exc_info=True)
    return out, int((time.perf_counter() - inizio) * 1000), esito


def _gs_nome_e_blocco(voce):
    if isinstance(voce, tuple):
        return str(voce[0]), voce[1]
    return getattr(voce, "__name__", "blocco"), voce


def _gs_pulisci_in_corso(adesso: float) -> None:
    for k in [k for k, (_f, scade) in list(_GS_IN_CORSO.items()) if scade <= adesso]:
        _GS_IN_CORSO.pop(k, None)


def _esegui_blocchi_ricerca(blocchi, tempi: list | None = None, *, attesa: float | None = None,
                            chiave: tuple | None = None) -> list:
    """Esegue i blocchi della ricerca e unisce i risultati nell'ordine dei blocchi.

    Ogni blocco aspetta il database (decine di LIKE su SQL Server): in parallelo il tempo è quello del
    blocco più lento, non la somma. ``GLOBAL_SEARCH_PARALLEL = False`` (test) li esegue uno dopo l'altro.
    Un blocco che fallisce o supera l'attesa (``attesa``, di serie ``GLOBAL_SEARCH_TIMEOUT_SECONDS``) non
    toglie i risultati degli altri. Il blocco in ritardo **non viene fermato**: con ``chiave`` (la domanda)
    resta in ``_GS_IN_CORSO`` e la richiesta successiva per le stesse fonti ne prende il risultato.

    ``blocchi``: funzioni o coppie ``(nome della fonte, funzione)``. ``tempi``: se è una lista, riceve
    per ogni blocco ``{"nome", "ms", "n", "esito"}`` (esito ``ok`` / ``errore`` / ``in_ritardo`` / ``superata``).
    """
    voci = [_gs_nome_e_blocco(b) for b in blocchi]

    def _annota(nome, ms, n, esito):
        if tempi is not None:
            tempi.append({"nome": nome, "ms": ms, "n": n, "esito": esito})

    # Una sola fonte va in linea, salvo la richiesta delle fonti in arrivo (``chiave``): lì serve l'attesa
    # massima e il lavoro già avviato da riprendere.
    if not getattr(settings, "GLOBAL_SEARCH_PARALLEL", True) or (len(voci) < 2 and chiave is None):
        risultati: list = []
        for nome, blocco in voci:
            parziale: list = []
            inizio = time.perf_counter()
            esito = "ok"
            try:
                with testi_a_lunghezza_fissa():
                    blocco(parziale)
            except _GsSuperata:
                esito = "superata"
            except Exception:
                esito = "errore"
                logging.getLogger(__name__).warning("ricerca globale: blocco fallito", exc_info=True)
            _annota(nome, int((time.perf_counter() - inizio) * 1000), len(parziale), esito)
            risultati.extend(parziale)
        return risultati
    from concurrent.futures import wait

    if attesa is None:
        attesa = float(getattr(settings, "GLOBAL_SEARCH_TIMEOUT_SECONDS", 3) or 3)
    import contextvars

    adesso = time.monotonic()
    futuri = []
    with _GS_IN_CORSO_LOCK:
        _gs_pulisci_in_corso(adesso)
        for nome, blocco in voci:
            gia = _GS_IN_CORSO.get((chiave, nome)) if chiave is not None else None
            f = gia[0] if gia else None
            # Un lavoro già avviato si riprende, a meno che sia stato saltato perché superato.
            if f is None or f.cancelled() or (f.done() and (f.exception() is not None or f.result()[2] == "superata")):
                # Ogni attività porta con sé il contesto della richiesta (memoria dei permessi e simili).
                f = _gs_esecutore().submit(contextvars.copy_context().run, _gs_in_thread, blocco)
                if chiave is not None:
                    _GS_IN_CORSO[(chiave, nome)] = (f, adesso + _GS_IN_CORSO_SECONDI)
            futuri.append(f)
    wait(futuri, timeout=attesa)
    risultati = []
    for (nome, _b), f in zip(voci, futuri):
        if f.done() and not f.cancelled() and f.exception() is None:
            righe, ms, esito = f.result()
            _annota(nome, ms, len(righe), esito)
            risultati.extend(righe)
            if chiave is not None and esito != "superata":
                with _GS_IN_CORSO_LOCK:
                    _GS_IN_CORSO.pop((chiave, nome), None)  # consegnato: la prossima domanda ricalcola
        else:
            _annota(nome, None, 0, "in_ritardo")
    return risultati


def _gs_riepilogo_tempi(tempi: list, totale_ms: int, q: str, *, seguito: bool = False) -> dict:
    """Limiti e tempi della ricerca da mostrare sotto i risultati (regola «restrizioni visibili»).

    Le fonti senza permesso o senza risultati restano nel conteggio ma non in elenco. ``in_ritardo`` sono le
    fonti non ancora arrivate: la palette le chiede di nuovo (``?fonti=``) e le aggiunge quando sono pronte.
    Una ricerca oltre ``GLOBAL_SEARCH_SLOW_LOG_MS`` finisce nel log con le fonti più lente: solo nomi delle
    fonti, tempi e lunghezza della domanda, **mai il testo cercato**.
    """
    finite = [t for t in tempi if t["esito"] in ("ok", "errore")]
    lente = sorted((t for t in finite if t["ms"] is not None), key=lambda t: t["ms"], reverse=True)[:3]
    in_ritardo = [t["nome"] for t in tempi if t["esito"] == "in_ritardo"]
    riepilogo = {
        "ms": totale_ms,
        "cercate": len(tempi),
        "lente": [{"nome": t["nome"], "ms": t["ms"]} for t in lente],
        "in_ritardo": in_ritardo,
        "errori": [t["nome"] for t in tempi if t["esito"] == "errore"],
        "per_gruppo": 5,
        "attesa_s": float(getattr(settings, "GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS", 0.5) or 0)
        or float(getattr(settings, "GLOBAL_SEARCH_TIMEOUT_SECONDS", 3) or 3),
        "seguito": seguito,
        "dalla_memoria": False,
    }
    # Frase lunga: nei dati si cercano solo le parole più lunghe (``ricerca_contenuti.MAX_PAROLE``), e si dice quali.
    from .ricerca_contenuti import parole_lasciate

    lasciate = parole_lasciate(q)
    if lasciate:
        riepilogo["parole"] = lasciate
    soglia = int(getattr(settings, "GLOBAL_SEARCH_SLOW_LOG_MS", 1500) or 0)
    # Fonti ancora al lavoro alla prima risposta: è il funzionamento normale (GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS),
    # non si scrive. La riga resta per la ricerca lenta e per le fonti che mancano ancora al seguito.
    if soglia and (totale_ms >= soglia or (in_ritardo and seguito)):
        logging.getLogger(__name__).warning(
            "ricerca globale lenta%s: %d ms, %d caratteri, %d fonti; più lente: %s; in ritardo: %s",
            " (fonti in arrivo)" if seguito else "", totale_ms, len(q), len(tempi),
            ", ".join(f"{t['nome']} {t['ms']} ms" for t in lente) or "-",
            ", ".join(in_ritardo) or "-",
        )
    return riepilogo


def _gs_chiave_cache(request, q: str):
    durata = int(getattr(settings, "GLOBAL_SEARCH_RESULT_CACHE_SECONDS", 30) or 0)
    if durata <= 0 or not getattr(request.user, "pk", None):
        return None, 0
    from core.permessi.cache import versione_permessi

    return (request.user.pk, versione_permessi(), q.casefold(), (request.GET.get("module") or "").strip().lower()), durata


@login_required
def api_global_search(request):
    """
    GET /api/search/?q=<query>
    Ricerca globale su Dipendenti, Asset, Ticket, Kickoff/Task, OP, report CMM, SMO (anche cartacee), FAI, Procedure,
    Processi qualificati, DPI, Sapere, report (tutti i cataloghi),
    account e gruppi Microsoft 365 del SOC.
    Restituisce risultati raggruppati per tipo, max 5 per gruppo.
    Ogni blocco è eseguito solo se l'utente ha accesso ACL al modulo relativo.
    """
    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse({"results": [], "query": q})

    # Stessa domanda della stessa persona negli ultimi secondi (cancella e riscrivi, palette riaperta):
    # risposta già pronta. La chiave contiene la versione dei permessi: un permesso cambiato la invalida.
    import time as _time

    try:
        chiave_cache, durata_cache = _gs_chiave_cache(request, q)
    except Exception:
        chiave_cache, durata_cache = None, 0
    # Seconda richiesta della palette: solo le fonti che non erano arrivate in tempo (``?fonti=``).
    # Ogni fonte resta filtrata per permessi come nella prima: qui cambia solo quali si eseguono.
    solo_fonti = {f.strip() for f in request.GET.getlist("fonti") if f.strip()}
    pronta = _GS_RISULTATI.get(chiave_cache) if chiave_cache else None
    if pronta is not None and pronta[1] > _time.monotonic():
        fonti_pronte = dict(pronta[2] if len(pronta) > 2 else {}, dalla_memoria=True)
        if not solo_fonti:
            return JsonResponse({"results": pronta[0], "query": q, "fonti": fonti_pronte})
        # Arrivate nel frattempo in questo processo: si consegnano subito.
        if not solo_fonti & set(fonti_pronte.get("in_ritardo") or ()):
            arrivate = [r for r in pronta[0] if r.get("_fonte") in solo_fonti]
            return JsonResponse({"results": arrivate, "query": q,
                                 "fonti": dict(fonti_pronte, seguito=True, in_ritardo=[], cercate=len(solo_fonti))})
    utente_pk = getattr(request.user, "pk", None)
    domanda = q.casefold()
    try:
        from core.permessi.cache import versione_permessi

        versione = versione_permessi()
    except Exception:
        versione = None
    # Un lavoro avviato si riprende solo per la stessa persona, domanda e versione dei permessi.
    chiave_domanda = (utente_pk, versione, domanda, (request.GET.get("module") or "").strip().lower())
    if utente_pk is not None:
        _GS_ULTIMA_DOMANDA[utente_pk] = domanda
        if len(_GS_ULTIMA_DOMANDA) > 5000:
            _GS_ULTIMA_DOMANDA.clear()

    # ── Pagine dei sottomenu dei moduli (es. «Recruiting» dentro Anagrafica) ──
    # La palette conosce solo il menu principale e il sottomenu della pagina corrente.
    def _blocco_01(results):
        try:
            from core.ricerca_pagine import cerca_pagine

            for voce in cerca_pagine(request, q, puo_aprire=_global_search_module_allowed):
                voce["module"] = voce.get("sub") or ""
                results.append(voce)
        except Exception:
            import logging

            logging.getLogger(__name__).warning("ricerca globale: pagine dei moduli non disponibili", exc_info=True)

    # ── Dipendenti ──────────────────────────────────────────────────────────
    def _blocco_02(results):
        try:
            if not _global_search_module_allowed(request, "/anagrafica/dipendenti/"):
                raise _ModuleHidden
            dips = AnagraficaDipendente.objects.filter(
                Q(nome__contiene=q)
                | Q(cognome__contiene=q)
                | naming.q_persona(q, "nome", "cognome")
                | Q(aliasusername__contiene=q)
                | Q(email__contiene=q)
                | Q(mansione__contiene=q)
                | Q(reparto__contiene=q)
            ).order_by("cognome", "nome")[:5]
            # Pallino «In azienda»: solo la fotografia già in cache, la ricerca non aspetta mai Solari.
            # None = Solari non configurato/non risponde o modulo non visibile: nessun pallino.
            presenti_ids = None
            if dips and _global_search_module_allowed(request, "/presenti/"):
                try:
                    from presenti.services import ids_presenti

                    presenti_ids = ids_presenti(attendi=False)
                except Exception:
                    presenti_ids = None
            for d in dips:
                try:
                    url = reverse("anagrafica:dipendente_detail", args=[d.id])
                except Exception:
                    url = "/anagrafica/dipendenti/"
                results.append({
                    "tipo": "dipendente",
                    "label": naming.nome_completo(d.nome, d.cognome),
                    "sub": d.mansione or d.reparto or "",
                    "url": url,
                    "presenza": None if presenti_ids is None else (d.id in presenti_ids),
                })
        except Exception:
            pass

    # ── Asset ────────────────────────────────────────────────────────────────
    def _blocco_03(results):
        try:
            if not _global_search_module_allowed(request, "/assets/lista/"):
                raise _ModuleHidden
            from assets.models import Asset as AssetModel
            assets_qs = AssetModel.objects.filter(
                Q(name__contiene=q)
                | Q(acronimo__contiene=q)
                | Q(asset_tag__contiene=q)
                | Q(serial_number__contiene=q)
                | Q(manufacturer__contiene=q)
                | Q(model__contiene=q)
            ).order_by("name")[:5]
            for a in assets_qs:
                try:
                    url = reverse("assets:asset_view", args=[a.id])
                except Exception:
                    url = "/assets/lista/"
                results.append({
                    "tipo": "asset",
                    "label": (f"{a.acronimo} · {a.name}" if a.acronimo else a.name) or a.asset_tag,
                    "sub": f"{a.asset_tag} ·{a.get_asset_type_display() if hasattr(a, 'get_asset_type_display') else ''}".strip(" ·"),
                    "url": url,
                })
        except Exception:
            pass

    # ── Ticket ───────────────────────────────────────────────────────────────
    def _blocco_04(results):
        try:
            if not _global_search_module_allowed(request, "/tickets/"):
                raise _ModuleHidden
            from tickets.models import Ticket
            from tickets.views import ticket_visibili_queryset

            # Stessa visibilita' della lista ticket: avere accesso al modulo non
            # vuol dire vedere i ticket degli altri.
            tickets_qs = ticket_visibili_queryset(request, Ticket.objects.all()).filter(
                Q(numero_ticket__contiene=q)
                | Q(titolo__contiene=q)
                | Q(descrizione__contiene=q)
                | Q(richiedente_nome__contiene=q)
            ).order_by("-data_apertura")[:5]
            for t in tickets_qs:
                try:
                    url = reverse("tickets:detail", args=[t.pk])
                except Exception:
                    url = "/tickets/"
                results.append({
                    "tipo": "ticket",
                    "label": t.titolo or t.numero_ticket,
                    "sub": f"{t.numero_ticket} · {t.get_stato_display() if hasattr(t, 'get_stato_display') else t.stato}",
                    "url": url,
                })
        except Exception:
            pass

    # ── Kickoff / Progetto ───────────────────────────────────────────────────
    def _blocco_05(results):
        try:
            if not _global_search_module_allowed(request, "/tasks/projects/"):
                raise _ModuleHidden
            from tasks.models import Project
            projects_qs = Project.objects.filter(
                Q(name__contiene=q)
                | Q(part_number__contiene=q)
                | Q(client_name__contiene=q)
                | Q(description__contiene=q)
                | Q(vrf_description__contiene=q)
            ).order_by("-id")[:5]
            for p in projects_qs:
                url = reverse("tasks:project_overview", args=[p.id])
                results.append({
                    "tipo": "kickoff",
                    "label": p.name or f"KICK-OFF {p.kickoff_number}",
                    "sub": " · ".join(filter(None, [p.part_number, p.client_name])),
                    "url": url,
                })
        except Exception:
            pass

    # ── Task / Attività ──────────────────────────────────────────────────────
    def _blocco_06(results):
        try:
            if not _global_search_module_allowed(request, "/tasks/projects/"):
                raise _ModuleHidden
            from tasks.models import Task
            tasks_qs = Task.objects.filter(
                Q(title__contiene=q)
                | Q(description__contiene=q)
                | Q(tags__contiene=q)
            ).select_related("project").order_by("-id")[:5]
            for t in tasks_qs:
                try:
                    url = reverse("tasks:detail", args=[t.pk])
                except Exception:
                    url = "/tasks/"
                results.append({
                    "tipo": "task",
                    "label": t.title,
                    "sub": t.project.name if t.project else "",
                    "url": url,
                })
        except Exception:
            pass

    # ── Procedure / Documenti ────────────────────────────────────────────────
    def _blocco_07(results):
        try:
            # CN-SGI: la scheda nella libreria, solo i documenti che l'utente può vedere.
            if not _global_search_module_allowed(request, "/procedure-refresh/"):
                raise _ModuleHidden
            # Stessa ricerca flessibile della libreria (parole in qualunque ordine, radici,
            # numeri senza zeri), qui solo su codice e titolo.
            from procedure_refresh import libreria as cnsgi
            from procedure_refresh.libreria import etichetta_sezione, identita_da_cartella
            vis = cnsgi.Visibilita(request)
            visibili = vis.filtra(cnsgi.documenti_in_vigore_memo())
            trovati = 0
            trovate = cnsgi.cerca(q, visibili, campo="titolo")
            for r in ([] if trovate.approssimati else trovate):
                d = r.doc
                results.append({
                    "tipo": "procedura",
                    "label": f"{d.code} · {d.title}",
                    "sub": " › ".join(x for x in (identita_da_cartella(d.category)["nome"], etichetta_sezione(d.sezione)) if x),
                    "url": reverse("procedure_refresh:libreria_documento", args=[d.pk]),
                })
                trovati += 1
                if trovati >= 5:
                    break
        except Exception:
            pass

    # ── Processi qualificati (MOD.128) e loro sezioni dedicate ───────────────
    def _blocco_08(results):
        try:
            if not _global_search_module_allowed(request, "/anagrafica/mod128/"):
                raise _ModuleHidden
            from anagrafica.views_mpq import _check_mpq_permission

            if not _check_mpq_permission(request):
                raise _ModuleHidden
            results.extend(_cerca_processi_qualificati(request, q))
        except Exception:
            pass

        # DPI / Richieste
        try:
            if not _global_search_module_allowed(request, "/dpi/gestione/"):
                raise _ModuleHidden
            from dpi.models import RichiestaDPI
            dpi_qs = RichiestaDPI.objects.filter(
                Q(numero__contiene=q)
                | Q(richiedente_nome__contiene=q)
                | Q(richiedente_reparto__contiene=q)
                | Q(motivazione__contiene=q)
                | Q(categoria__nome__contiene=q)
            ).select_related("categoria").order_by("-created_at")[:5]
            for r in dpi_qs:
                try:
                    url = reverse("dpi:gestione_detail", args=[r.pk])
                except Exception:
                    url = "/dpi/gestione/"
                results.append({
                    "tipo": "dpi",
                    "label": r.numero or str(r),
                    "sub": f"{(r.richiedente_nome or '').upper()} - {r.label_stato}",
                    "preview": " - ".join(filter(None, [
                        r.categoria.nome if r.categoria_id else "",
                        r.richiedente_reparto,
                        r.motivazione,
                    ]))[:220],
                    "url": url,
                })
        except Exception:
            pass

    # ── Ordini di produzione (tabella legacy ordini_produzione) ──────────────
    def _blocco_09(results):
        try:
            if not _global_search_module_allowed(request, "/produzione/"):
                raise _ModuleHidden
            from core import ordini_produzione

            for o in ordini_produzione.cerca(q, limite=5):
                results.append({
                    "tipo": "op",
                    "label": o["op"],
                    "sub": " · ".join(filter(None, [o.get("pn"), o.get("capocommessa"), o.get("stato")])),
                    "url": reverse("produzione:scheda", args=[o["id"]]),
                })
        except Exception:
            pass

    # ── Report CMM (archivio letto dalla share Collaudo): per S/N, P/N o OP ──
    def _blocco_10(results):
        try:
            if not _global_search_module_allowed(request, "/produzione/"):
                raise _ModuleHidden
            from produzione.models import ReportCMM

            # In due tempi: prima le chiavi dei 5 più recenti (filtro e ordine stanno nell'indice ``prod_rcmm_data``),
            # poi le 5 righe intere. In una query sola SQL Server tornava alla tabella per ogni report scorso
            # (180.000-286.000 pagine a ricerca, misura di produzione del 10/12/2026).
            ids = list(ReportCMM.objects.filter(righe__gt=0)
                       .filter(Q(seriale__contiene=q) | Q(pn__contiene=q) | Q(op__contiene=q) | Q(file__contiene=q))
                       .order_by("-data", "-id").values_list("pk", flat=True)[:5])
            per_chiave = ReportCMM.objects.in_bulk(ids)
            for r in (per_chiave[pk] for pk in ids if pk in per_chiave):
                results.append({
                    "tipo": "cmm",
                    "label": r.seriale or r.file,
                    "sub": " · ".join(filter(None, [r.pn, r.op, r.data.strftime("%d/%m/%Y") if r.data else "",
                                                    f"{r.fuori} fuori" if r.fuori else "in tolleranza"])),
                    "preview": r.programma,
                    "url": reverse("produzione:report_cmm", args=[r.pk]),
                })
        except Exception:
            pass

    # ── SMO (MOD.003): schede del portale e scansioni dell'archivio cartaceo ──
    def _blocco_11(results):
        try:
            if not _global_search_module_allowed(request, "/smo/"):
                raise _ModuleHidden
            from smo import persone as smo_persone
            from smo import programmi as smo_programmi
            from smo.models import SchedaModifica, SmoCartacea

            for s in (SchedaModifica.objects
                      .select_related("redattore", "eseguita_da", "verificata_da", "esecutore")
                      .prefetch_related("programmi")
                      .filter(Q(numero__contiene=q) | Q(pn__contiene=q) | smo_programmi.q_programma(q)
                              | Q(descrizione__contiene=q) | smo_persone.q_persona(q))
                      .order_by("-anno", "-progressivo")[:5]):
                results.append({
                    "tipo": "smo",
                    "label": f"{s.numero} · {s.pn}",
                    "sub": " · ".join(filter(None, [s.get_stato_display(), s.programmi_testo]
                                             + [f"{r} {n}" for r, n in smo_persone.nomi(s)])),
                    "preview": (s.descrizione or "")[:160],
                    "url": reverse("smo:dettaglio", args=[s.pk]),
                })
            for c in (SmoCartacea.objects.filter(presente=True)
                      .filter(Q(pn__contiene=q) | Q(programma__contiene=q) | Q(nome_file__contiene=q))
                      .order_by("pn", "programma", "nome_file")[:5]):
                results.append({
                    "tipo": "smo",
                    "label": f"{c.pn} · {c.programma or c.nome_file}",
                    "sub": "SMO cartacea" + (f" · file del {c.data_file:%d/%m/%Y}" if c.data_file else ""),
                    "url": reverse("smo:archivio_file", args=[c.pk]),
                })
        except Exception:
            pass

    # ── FAI (Registro FAI, solo quelli che l'utente vede) ────────────────────
    def _blocco_12(results):
        try:
            if not _global_search_module_allowed(request, "/tasks/fai/"):
                raise _ModuleHidden
            from tasks.views.fai import _fai_visibili

            fai_qs = _fai_visibili(request).filter(
                Q(piano_numero__icontains=q)
                | Q(op__icontains=q)
                | Q(articolo__part_number__icontains=q)
                | Q(articolo__client_name__icontains=q)
            ).select_related("articolo", "stato").order_by("-id")[:5]
            for f in fai_qs:
                results.append({
                    "tipo": "fai",
                    "label": f.piano_numero or f"FAI {f.articolo.part_number}",
                    "sub": " · ".join(filter(None, [f.articolo.part_number, f.op, f.stato.etichetta if f.stato_id else ""])),
                    "url": reverse("tasks:fai_scheda", args=[f.id]),
                })
        except Exception:
            pass

    # ── SOC › Persone: account e gruppi di Microsoft 365 ──────────────────────
    # Stesso cancello delle pagine /soc/ (ACL del percorso + lettura del Security Center).
    def _blocco_13(results):
        try:
            if not _global_search_module_allowed(request, "/soc/persone/"):
                raise _ModuleHidden
            from security.models import GruppoM365, UtenteM365
            from security.permissions import can_view_security_center

            if not can_view_security_center(request.user):
                raise _ModuleHidden
            for u in UtenteM365.objects.filter(
                Q(nome__contiene=q) | Q(upn__contiene=q) | Q(email__contiene=q) | Q(anagrafica_nome__contiene=q)
            ).order_by("-presente", "nome")[:5]:
                results.append({
                    "tipo": "account_m365",
                    "label": u.nome or u.upn,
                    "sub": " · ".join(x for x in (u.upn, u.reparto, "" if u.abilitato else "disabilitato") if x),
                    "url": reverse("security:persona_utente", args=[u.pk]),
                })
            # Registro identità: un account qualunque (login AD, utente VPN, badge, account del portale) porta al titolare.
            from security.models import IdentitaAccount

            for r in IdentitaAccount.objects.filter(Q(chiave__contiene=q) | Q(nome__contiene=q), presente=True).exclude(
                tipo=IdentitaAccount.TIPO_M365
            ).select_related("fornitore", "tecnico").order_by("tipo", "chiave")[:5]:
                results.append({
                    "tipo": "account_identita",
                    "label": f"{r.get_tipo_display()}: {r.chiave}",
                    "sub": r.titolare_testo or "senza titolare",
                    "url": reverse("security:identita_riga", args=[r.pk]),
                })
            for g in GruppoM365.objects.filter(Q(nome__contiene=q) | Q(email__contiene=q), presente=True).order_by("nome")[:5]:
                results.append({
                    "tipo": "gruppo_m365",
                    "label": g.nome,
                    "sub": " · ".join(x for x in (g.email, g.get_tipo_display(), f"{g.membri_n} membri") if x),
                    "url": reverse("security:persona_gruppo", args=[g.pk]),
                })
        except Exception:
            pass

    # ── Sapere: risorse della bacheca (documenti e self-help) e cataloghi ────
    # Stesse regole di bacheca, download e pagine /sapere/ (ruolo legacy della voce).
    def _blocco_14(results):
        try:
            results.extend(_cerca_sapere(request, q))
        except Exception:
            pass

    # ── Contenuti dei moduli dal registro (corsi, mansioni, fornitori, audit, notizie…) ──
    # Ogni fonte decide i permessi da sé (core/ricerca_contenuti.py, <app>/ricerca_fonti.py).
    # Una attività per fonte: girano in parallelo con gli altri blocchi.
    def _blocchi_registro():
        try:
            from core import ricerca_contenuti

            return [(f.etichetta or f.chiave,
                     lambda results, f=f: results.extend(ricerca_contenuti.cerca_fonte(request, q, f)))
                    for f in ricerca_contenuti.fonti()]
        except Exception:
            return []

    # ── Report: tutti i cataloghi dei report, col permesso della pagina che si apre ──
    def _blocco_16(results):
        try:
            results.extend(_cerca_report(request, q))
        except Exception:
            pass

    def _se_attuale(nome, blocco):
        """Il blocco parte solo se la persona non ha già cercato altro; ogni riga ricorda la sua fonte."""
        def esegui(results):
            if utente_pk is not None and _GS_ULTIMA_DOMANDA.get(utente_pk, domanda) != domanda:
                raise _GsSuperata
            parziale: list = []
            blocco(parziale)
            for riga in parziale:
                if isinstance(riga, dict):
                    riga["_fonte"] = nome
            results.extend(parziale)
        return nome, esegui

    tempi: list = []
    inizio_ricerca = _time.perf_counter()
    tutte = [
        ("Pagine", _blocco_01),
        ("Dipendenti", _blocco_02),
        ("Asset", _blocco_03),
        ("Ticket", _blocco_04),
        ("KICK-OFF", _blocco_05),
        ("Attività KICK-OFF", _blocco_06),
        ("Procedure", _blocco_07),
        ("Processi qualificati", _blocco_08),
        ("Ordini di produzione", _blocco_09),
        ("Report CMM", _blocco_10),
        ("SMO", _blocco_11),
        ("Registro FAI", _blocco_12),
        ("SOC · Persone e gruppi", _blocco_13),
        ("Sapere", _blocco_14),
        *_blocchi_registro(),
        ("Report", _blocco_16),
    ]
    # Nomi unici: il nome è la chiave con cui la palette richiede una fonte arrivata in ritardo.
    visti: dict = {}
    for i, (nome, b) in enumerate(tutte):
        visti[nome] = visti.get(nome, 0) + 1
        if visti[nome] > 1:
            tutte[i] = (f"{nome} ({visti[nome]})", b)
    if solo_fonti:
        # Fonti in arrivo: al primo giro un'attesa corta (chi è quasi pronto non aspetta la più lenta), poi la lunga.
        tutte = [(nome, b) for nome, b in tutte if nome in solo_fonti]
        if (request.GET.get("giro") or "") == "1":
            attesa = float(getattr(settings, "GLOBAL_SEARCH_TIMEOUT_SECONDS", 3) or 3)
        else:
            attesa = float(getattr(settings, "GLOBAL_SEARCH_SEGUITO_SECONDS", 6) or 6)
    else:
        # Prima risposta: parte con le fonti già pronte; le altre restano al lavoro e arrivano col seguito.
        attesa = float(getattr(settings, "GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS", 0.5) or 0) or None
    results = _esegui_blocchi_ricerca([_se_attuale(nome, b) for nome, b in tutte], tempi=tempi,
                                      attesa=attesa, chiave=chiave_domanda)
    fonti = _gs_riepilogo_tempi(tempi, int((_time.perf_counter() - inizio_ricerca) * 1000), q,
                                seguito=bool(solo_fonti))
    # Se la richiesta finisce fra le lente, la segnalazione dice quali fonti hanno pesato (solo nomi e tempi).
    try:
        request.fasi_ms = {
            **{f"fonte {t['nome']}": t["ms"] for t in sorted(
                (t for t in tempi if t.get("ms") is not None), key=lambda t: -t["ms"])[:5]},
            **{f"non arrivata {nome}": fonti["ms"] for nome in fonti["in_ritardo"][:8]},
        }
    except Exception:
        pass
    superata = any(t["esito"] == "superata" for t in tempi)

    module_labels = {
        "sapere": "Sapere",
        "report": "Report",
        "dipendente": "Anagrafica",
        "asset": "Asset",
        "ticket": "Ticket",
        "kickoff": "KICK-OFF",
        "task": "KICK-OFF",
        "op": "Ordini di produzione",
        "fai": "Registro FAI",
        "cmm": "Report CMM",
        "procedura": "CN-SGI · Procedure",
        "dpi": "DPI",
        "processo": "Processi qualificati",
        "account_m365": "SOC · Persone",
        "gruppo_m365": "SOC · Gruppi mail",
    }
    module_filter = (request.GET.get("module") or "").strip().lower()
    enriched = []
    for item in results:
        tipo = str(item.get("tipo") or "")
        module = module_labels.get(tipo, tipo.title())
        if module_filter and module_filter not in {tipo.lower(), module.lower()}:
            continue
        item.setdefault("module", module)
        item.setdefault("preview", item.get("sub") or "")
        enriched.append(item)

    if chiave_cache and not superata:
        adesso = _time.monotonic()
        if len(_GS_RISULTATI) > 2000:
            for k in [k for k, v in list(_GS_RISULTATI.items()) if v[1] <= adesso]:
                _GS_RISULTATI.pop(k, None)
            if len(_GS_RISULTATI) > 2000:
                _GS_RISULTATI.clear()
        if solo_fonti:
            # Le fonti arrivate dopo completano la risposta in memoria della prima richiesta.
            prima = _GS_RISULTATI.get(chiave_cache)
            if prima is not None and prima[1] > adesso and len(prima) > 2:
                arrivate = {t["nome"] for t in tempi if t["esito"] in ("ok", "errore")}
                fonti_prima = dict(prima[2], in_ritardo=[n for n in prima[2].get("in_ritardo", []) if n not in arrivate])
                _GS_RISULTATI[chiave_cache] = (prima[0] + enriched, prima[1], fonti_prima)
        else:
            _GS_RISULTATI[chiave_cache] = (enriched, adesso + durata_cache, fonti)
    return JsonResponse({"results": enriched, "query": q, "fonti": fonti})
