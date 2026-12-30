from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import get_script_prefix, get_urlconf, reverse

from core.impersonation import is_impersonation_stop_path, resolve_impersonation_context
from core.acl_v2 import resolve_acl_access
from core.legacy_utils import get_legacy_user, legacy_auth_enabled

API_ACL_GATE_PATHS = {
    "/api/anomalie/": "/gestione-anomalie",
    # Ricerche live del pannello Reception (ospiti già venuti, dipendenti dell'anagrafica):
    # stesso permesso del pannello (Presenti, binding copiato da Accessi esterni).
    # Disponibilità delle sale: la usa chi annuncia un ospite (dotazione base), non solo la reception.
    # Prima della voce generica: vince il primo prefisso che combacia.
    "/reception/api/sale/": "/reception/annuncia/",
    "/reception/api/": "/reception/",
    # Copilota AI incidenti: gate come il modulo Rilevazione Incidenti (rilev_inc_lista);
    # il gate fine preposti/RSPP resta dentro la view (_can_create / _can_manage_rspp).
    "/rilevazione-incidenti/api/": "/rilevazione-incidenti/",
    # API django-ninja delle specifiche: gate come la lista (PERM_VIEW). Il permesso FINE
    # per-azione (approva/sospendi/annulla/...) e' verificato dentro `transizione_specifica`.
    "/gestione-specifiche/api/": "/gestione-specifiche/",
    # API presa visione (parse URL SharePoint): gate come l'area gestione del modulo
    # (impostazioni). Senza mappatura, con ACL_STRICT_CANONICAL i non-superuser
    # prenderebbero 403 sull'endpoint (la view fa comunque il proprio _can_manage).
    "/procedure-refresh/api/": "/procedure-refresh/impostazioni/",
    # API anagrafica (anteprima idoneità negli spostamenti organizzativi): gate come
    # la scheda dipendente. La view applica comunque il proprio gate admin e risponde
    # in JSON; senza mappatura il middleware rimanderebbe un redirect HTML.
    "/anagrafica/api/": "/anagrafica/dipendenti/",
    # Anteprima impatto di un'applicazione di piano manutenzione: gate come la
    # pagina dei piani. La view fa comunque il proprio gate e risponde in JSON;
    # senza mappatura, con ACL_STRICT_CANONICAL il middleware la negherebbe.
    "/api/assets/manutenzione/": "/assets/manutenzione/piani/",
    # Moderazione in blocco delle assenze: gate come la pagina da cui si usa,
    # cioe' le Impostazioni assenze. La view applica comunque i propri controlli
    # per ogni record; senza mappatura, con ACL_STRICT_CANONICAL una route nuova
    # e senza binding canonico verrebbe negata.
    "/assenze/api/admin/bulk-consenso": "/assenze/gestione-admin/",
    # «Certificato arrivato» in blocco (senza mail): stesso gate, stessa pagina.
    "/assenze/api/admin/bulk-certificato": "/assenze/gestione-admin/",
    # Area HR delle assenze (saldi, calendario aziendale, contatori, copertura):
    # stesso gate delle Impostazioni; la view verifica comunque «admin_assenze».
    "/assenze/hr/": "/assenze/gestione-admin/",
    # Storico di una richiesta: gate come «Le mie richieste» (tutti gli utenti del
    # modulo); la view lo mostra solo a chi gestisce la richiesta o la possiede.
    "/assenze/api/storico/": "/assenze/le-mie-richieste/",
    # «Sollecita» di una propria richiesta: gate come «Le mie richieste»; la view
    # accetta solo le richieste intestate a chi chiama.
    "/assenze/api/sollecita/": "/assenze/le-mie-richieste/",
    # Controllo live della richiesta (saldo, contatori, chiusure): gate come il form.
    "/assenze/api/verifica-richiesta": "/assenze/richiesta_assenze",
    # Pezzi HTMX del form di richiesta (campo capo, controlli): gate come il form.
    "/assenze/richiesta/": "/assenze/richiesta_assenze",
    # API glossario tecnico: gate di consultazione come la lista. La gestione
    # (cambio stato) e' verificata nella view con il permesso dedicato, in JSON.
    "/glossario/api/": "/glossario/",
}
_ACL_MIDDLEWARE_LOG_TTL_SECONDS = 300
logger = logging.getLogger(__name__)

_ACL_ONBOARDING_SHARED_ROUTE_NAMES = (
    "onboarding_wizard",
    "notifiche",
    "api_onboarding_email_save",
    # Il wizard di primo accesso attiva le push: il browser deve poter scaricare il service worker.
    "push_service_worker",
)
_ACL_ONBOARDING_SHARED_PREFIXES = (
    # Chi è collegato e codice CSRF aggiornato (hub-codice-scaduto.js): serve da ogni pagina, solo dati propri.
    "/api/sessione/stato/",
    "/api/notifiche/",
    # Postazione condivisa (core.postazioni): l'account del PC sceglie l'operatore qui,
    # prima di qualsiasi wizard; il gate vero è nelle view (sessione della postazione).
    "/postazione/",
)
_ACL_SHARED_ROUTE_NAMES = _ACL_ONBOARDING_SHARED_ROUTE_NAMES + (
    "root",
    "profilo",
    # «I miei report»: elenca solo le voci le cui pagine l'utente può già aprire
    # (filtro in-view con acl_allows_path) e i suoi scaricamenti.
    "miei_report",
    "gestione_reparto",
    "rubrica",
    "organigramma",
    "ui_prefs_page",
    "ui_prefs_api_save",
    # Preferenze notifiche personali (canali, push, riepilogo): solo i dati
    # dell'utente collegato, come le preferenze interfaccia.
    "notifiche_impostazioni",
    "ui_sidebar_save",
    "api_global_search",
    "stop_impersonation",
    "employee_board",
    "mie_attivita",
    "scadenze_globali",
    "bacheca",
    "hub_link_download",
    "api_employee_board_layout",
    "api_employee_board_widget_config",
    "api_employee_board_reset",
    "api_employee_board_admin_template",
    "api_employee_board_data",
    "employee_board_pdf",
    "api_debug_ui_meta",
    "ai_assistant:chat",
    "ai_assistant:api_chat",
    "ai_assistant:api_chat_stream",
    "ai_assistant:api_daily_brief",
    # Ricerca nei documenti dalla barra «Cerca o vai a…»: stessi filtri per fonte
    # della chat (guide consentite, specifiche/procedure secondo il modulo).
    "ai_assistant:api_cerca_documenti",
    # Storico chat: ogni utente vede e cancella solo le proprie (filtro in-view).
    "ai_assistant:api_conversazioni",
    "ai_assistant:api_conversazione",
    "ai_assistant:api_conversazione_elimina",
    "ai_assistant:api_conversazioni_elimina_tutte",
    "ai_assistant:guida",
    # «Cosa faccio qui?» (pulsante in testata per chi ha fatto l'accesso): la view rilegge
    # l'ACL del percorso chiesto (guida_dinamica.percorso_consentito) e risponde 403 JSON
    # se la pagina non è consentita. Senza questa voce, con ACL_STRICT_CANONICAL i
    # non-amministratori prendevano 403 sul popup di qualsiasi pagina.
    "ai_assistant:api_guida_pagina",
    "ai_assistant:api_guida_pagina_esito",
    # Guida della home: aperta a chiunque vede la home, nessun dato personale.
    "home_portale:guida",
    # Blocco «Le mie attività» caricato dalla home dopo la pagina: stesso contenuto della
    # pagina condivisa ``mie_attivita`` (solo le azioni della persona stessa).
    "home_portale:mie_attivita_blocco",
    # Apertura del GuestPortal con accesso automatico: emette solo un token col nome
    # dell'utente collegato; chi entra nel pannello lo decide il GuestPortal
    # (tabella AdminUsers). Prima il link puntava direttamente al GuestPortal,
    # visibile a tutti: stesso perimetro.
    "fornitori:guestportal_apri",
    # Riquadro «Presenze in azienda» dentro ticket e OdL: la view applica la regola
    # della pagina che lo ospita (gestore del ticket / chi apre e chi esegue l'OdL).
    "fornitori:presenze_intervento",
    "fornitori:presenze_collega",
    "fornitori:presenze_scollega",
    "fornitori:presenze_imposta_ditta",
    "assets:api_dashboard_save_config",
    "legacy_modifica_capo",
    "legacy_modifica_info_completa",
    "legacy_flask_check",
    # Service worker delle notifiche push: script statico senza dati, deve
    # potersi aggiornare per ogni utente collegato (le API stanno sotto
    # /api/notifiche/, già condiviso: ognuno vede solo i propri dati).
    "push_service_worker",
)
_ACL_SHARED_PREFIXES = _ACL_ONBOARDING_SHARED_PREFIXES + (
    # Preferenze delle tabelle (colonne, larghezze, ordine): solo quelle dell'utente
    # collegato, come le preferenze interfaccia. Il permesso «api» era solo per
    # amministratori e bloccava tutti gli altri.
    "/api/table-prefs/",
    # «Non voglio più aggiornamenti su questo OP»: ci arriva chiunque riceva la mail, anche
    # senza permessi sul modulo; agisce solo sugli indirizzi dell'utente collegato.
    "/anomalie-op-silenzia",
    "/api/onboarding/",
    "/api/gestione-reparto/",
    "/api/employee-board/widget/",
    "/gestione_utenti/modifica/",
    "/diario-preposto/allegato/",
    # Allegati notizie: visibilita' della notizia verificata dentro la view.
    "/notizie/allegato/",
    # CAPA: gating fail-closed dentro le view (gestore vs responsabile),
    # la middleware non deve bloccare per no_pulsante_match.
    "/capa/",
    # Riquadri «Presenze in azienda» (ticket, OdL, sessioni formative): permesso
    # deciso nella view (gestore del ticket, chi apre l'OdL, formazione). I nomi in
    # _ACL_SHARED_ROUTE_NAMES non bastano: le rotte hanno parametri e reverse() fallisce.
    "/fornitori/presenze/",
    # Immagini delle planimetrie, mostrate anche da ticket, incidenti e Contatori: login e
    # controllo del file (pianta attiva, oppure editor) dentro la view.
    "/planimetrie/file/",
    # Scadenzario generale (pannello e scadenze generiche): permesso deciso nelle
    # view dalle regole del pannello (scadenzario/permessi.py).
    "/scadenze/gestione/",
    "/scadenze/generiche/",
    "/scadenze/azioni/",
    # Formazione e-learning — area discente (micro-corsi: catalogo, player, quiz):
    # accessibile a tutti i dipendenti autenticati; il gating reale è dentro le view
    # (@login_required + dati del solo dipendente collegato). Stesso schema di /capa/.
    "/anagrafica/formazione/corsi-online/",
    # «Il mio team»: ogni capo vede solo le persone di cui è responsabile effettivo
    # (filtro in-view, nessun dato sanitario); chi non è capo vede lo stato vuoto.
    "/anagrafica/il-mio-team/",
    # «La mia scheda»: solo i dati del dipendente collegato all'utente (nessun id
    # nell'URL sceglie la persona; l'attestato di un altro risponde 404).
    "/anagrafica/la-mia-scheda/",
    # Stanza «Sapere» (cataloghi, pagina catalogo, copertine): aperta a chi ha fatto
    # l'accesso; cataloghi, voci e copertine sono filtrati per ruolo in-view (core.sapere).
    "/sapere/",
    # Centro guide: aperto a chi ha fatto l'accesso, nessun dato personale; le
    # parti per amministratori sono verificate nella view (403).
    "/guide/",
)


def _normalize_acl_runtime_path(path: str) -> str:
    value = str(path or "/").split("?", 1)[0].strip()
    if not value:
        return "/"
    if not value.startswith("/"):
        value = "/" + value
    if value != "/":
        value = value.rstrip("/")
    return value or "/"


def _path_matches_prefixes(path: str, prefixes: tuple[str, ...]) -> bool:
    path_norm = _normalize_acl_runtime_path(path)
    for prefix in prefixes:
        prefix_norm = _normalize_acl_runtime_path(prefix)
        if prefix_norm == "/":
            return True
        if path_norm == prefix_norm or path_norm.startswith(prefix_norm + "/"):
            return True
    return False


def _route_names_to_paths(route_names: tuple[str, ...]) -> frozenset[str]:
    """Percorsi delle rotte indicate, calcolati una volta per processo.

    Le liste sono costanti di modulo e le rotte non cambiano a processo acceso: prima
    ogni controllo ACL rifaceva decine di ``reverse()`` (una barra di sottomenu con 50
    link = migliaia di reverse per pagina). La chiave include URLconf e prefisso, così
    un ``override_settings(ROOT_URLCONF=...)`` nei test non riusa percorsi vecchi.
    """
    return _route_names_to_paths_cached(
        tuple(route_names), str(get_urlconf() or settings.ROOT_URLCONF), get_script_prefix()
    )


@lru_cache(maxsize=64)
def _route_names_to_paths_cached(route_names: tuple[str, ...], _urlconf: str, _prefix: str) -> frozenset[str]:
    paths: set[str] = set()
    for route_name in route_names:
        try:
            path = reverse(route_name)
        except Exception:
            continue
        paths.add(_normalize_acl_runtime_path(path))
    return frozenset(paths)


def is_acl_exempt_path(path: str, prefixes: tuple[str, ...] | None = None) -> bool:
    configured_prefixes = prefixes if prefixes is not None else tuple(getattr(settings, "MIDDLEWARE_EXEMPT_PREFIXES", ()))
    return _path_matches_prefixes(path, tuple(configured_prefixes))


def is_acl_onboarding_shared_path(path: str) -> bool:
    path_norm = _normalize_acl_runtime_path(path)
    if path_norm in _route_names_to_paths(_ACL_ONBOARDING_SHARED_ROUTE_NAMES):
        return True
    return _path_matches_prefixes(path_norm, _ACL_ONBOARDING_SHARED_PREFIXES)


def is_acl_shared_path(path: str) -> bool:
    path_norm = _normalize_acl_runtime_path(path)
    if path_norm in _route_names_to_paths(_ACL_SHARED_ROUTE_NAMES):
        return True
    return _path_matches_prefixes(path_norm, _ACL_SHARED_PREFIXES)


def resolve_acl_gate_target_path(path: str) -> str:
    path_norm = _normalize_acl_runtime_path(path)
    for prefix, mapped_path in API_ACL_GATE_PATHS.items():
        if _path_matches_prefixes(path_norm, (prefix,)):
            return _normalize_acl_runtime_path(mapped_path)
    return path_norm


def enforce_strict_canonical(decision: dict) -> bool:
    """Applica il deny di ``ACL_STRICT_CANONICAL`` a una decisione ACL. Ritorna True se ha negato.

    `resolve_acl_access` NON conosce lo strict-mode: una route senza
    ``RoutePermissionBinding`` canonico passa dal fallback legacy e può risultare
    consentita. Lo strict-mode nega comunque, per forzare la migrazione delle
    route residue al binding canonico.

    Sede unica della regola: la usano sia l'``ACLMiddleware`` sia i gate che devono
    decidere "questo utente potrebbe aprire questa pagina?" (es. gli export di
    anagrafica). Se le due decisioni divergessero, un endpoint diventerebbe più
    permissivo della pagina che rappresenta.
    """
    if decision.get("decision_source") != "legacy_fallback":
        return False
    if not getattr(settings, "ACL_STRICT_CANONICAL", False):
        return False
    if not bool(decision.get("allowed")):
        return False
    decision["allowed"] = False
    decision["decision_source"] = "legacy_fallback_denied_by_strict"
    decision["decision_kind"] = "deny"
    decision["reason"] = (
        "ACL_STRICT_CANONICAL attivo: route senza RoutePermissionBinding "
        "canonico — creane uno in /admin-portale/acl-canonico/."
    )
    return True


def acl_allows_path(path: str, *, django_user, legacy_user=None, request=None) -> bool:
    """`django_user` potrebbe accedere a `path`? Stessa politica dell'``ACLMiddleware``.

    Replica i bypass del middleware (superuser, auth legacy disattivata, path
    condivisi), risolve il target del gate e applica lo strict-mode. Da usare nei
    gate applicativi (export, azioni, API) invece di re-implementare la regola:
    è così che un endpoint resta allineato alla pagina che rappresenta.
    """
    if getattr(django_user, "is_superuser", False):
        return True
    if not legacy_auth_enabled():
        return True
    if is_acl_shared_path(path):
        return True

    if legacy_user is None:
        legacy_user = get_legacy_user(django_user)

    decision = resolve_acl_access(
        path=resolve_acl_gate_target_path(path),
        legacy_user=legacy_user,
        django_user=django_user,
        request=request,
        include_legacy_diagnostic=False,
    )
    enforce_strict_canonical(decision)
    return bool(decision.get("allowed", False))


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


def _log_acl_once(level: str, cache_key: str, message: str, **extra) -> None:
    throttle_key = f"acl_middleware:log:{level}:{cache_key}"
    try:
        if not cache.add(throttle_key, 1, timeout=_ACL_MIDDLEWARE_LOG_TTL_SECONDS):
            return
    except Exception:
        logger.debug("ACL middleware: cache non disponibile per il throttling dei log", exc_info=True)
    log_fn = getattr(logger, level, logger.info)
    log_fn(message, extra=extra)


class AdaptiveSecureCookieMiddleware:
    """Downgrade CSRF/session cookies on plain HTTP when HTTPS is not in use."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.csrf_cookie_name = getattr(settings, "CSRF_COOKIE_NAME", "csrftoken")
        self.session_cookie_name = getattr(settings, "SESSION_COOKIE_NAME", "sessionid")

    def __call__(self, request):
        response = self.get_response(request)
        if request.is_secure():
            return response
        # Con i cookie sicuri chiesti dalla configurazione (produzione) non si declassa
        # niente: se IIS non segnalasse l'HTTPS, il cookie resta comunque Secure (audit P2).
        if getattr(settings, "SESSION_COOKIE_SECURE", False):
            return response

        for cookie_name in (self.csrf_cookie_name, self.session_cookie_name):
            morsel = response.cookies.get(cookie_name)
            if morsel is not None:
                morsel["secure"] = ""
        return response


class ContentSecurityPolicyMiddleware:
    """Aggiunge l'header Content-Security-Policy a tutte le risposte.

    La policy di default (settings.CSP_POLICY) e' costruita sull'inventario
    reale delle risorse esterne usate dai template (cdn.jsdelivr.net,
    cdnjs.cloudflare.com, Google Fonts): non restringerla a 'self' puro
    senza prima aggiornare quell'inventario. Override per installazione via
    env CSP_POLICY; kill-switch CSP_ENABLED=0; rollout osservativo con
    CSP_REPORT_ONLY=1 (header Report-Only, nessun blocco).
    Una view puo' impostare il proprio header CSP: non viene sovrascritto.

    Nonce (CSP_NONCE_ENABLED=1): ogni richiesta riceve ``request.csp_nonce`` e la
    policy usata e' CSP_POLICY_NONCE con ``{nonce}`` sostituito; i template la
    leggono come ``{{ csp_nonce }}`` (context processor ``core.context_processors.csp``).
    Attenzione: con un nonce in script-src i browser ignorano 'unsafe-inline', quindi
    va acceso solo quando ogni ``<script>`` inline porta ``nonce="{{ csp_nonce }}"`` e
    non restano handler ``on*=`` nei template; prima in Report-Only per osservare.
    """

    NONCE_PLACEHOLDER = "{nonce}"

    def __init__(self, get_response):
        self.get_response = get_response
        self.enabled = bool(getattr(settings, "CSP_ENABLED", True))
        report_only = bool(getattr(settings, "CSP_REPORT_ONLY", False))
        self.header_name = (
            "Content-Security-Policy-Report-Only" if report_only else "Content-Security-Policy"
        )
        self.nonce_enabled = bool(getattr(settings, "CSP_NONCE_ENABLED", False))
        policy_key = "CSP_POLICY_NONCE" if self.nonce_enabled else "CSP_POLICY"
        self.policy = str(getattr(settings, policy_key, "") or "").strip()

    @staticmethod
    def new_nonce() -> str:
        return secrets.token_urlsafe(18)

    def __call__(self, request):
        request.csp_nonce = self.new_nonce()
        response = self.get_response(request)
        if not self.enabled or not self.policy:
            return response
        if "Content-Security-Policy" in response or "Content-Security-Policy-Report-Only" in response:
            return response
        policy = self.policy
        if self.nonce_enabled:
            policy = policy.replace(self.NONCE_PLACEHOLDER, request.csp_nonce)
        response[self.header_name] = policy
        return response


class ACLMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.exempt_prefixes = getattr(settings, "MIDDLEWARE_EXEMPT_PREFIXES", ())

    def __call__(self, request):
        # Richieste di sola lettura: tutti i controlli dei permessi della richiesta (gate,
        # menu, righe delle pagine) leggono una volta binding, gruppi e permessi della
        # persona (core.acl_resolver.memo_permessi). POST e simili restano senza memoria:
        # chi salva un permesso e ricontrolla subito vede il valore nuovo.
        if request.method in ("GET", "HEAD"):
            from core.acl_resolver import memo_permessi

            with memo_permessi():
                return self._call(request)
        return self._call(request)

    def _call(self, request):
        path = request.path or "/"
        onboarding_path = reverse("onboarding_wizard")
        is_onboarding_shared_path = is_acl_onboarding_shared_path(path)
        is_shared_acl_path = is_acl_shared_path(path)
        if is_acl_exempt_path(path, self.exempt_prefixes):
            return self.get_response(request)

        if not request.user.is_authenticated:
            login_url = reverse("login")
            query = urlencode({"next": request.get_full_path()})
            target = f"{login_url}?{query}"
            if _is_json_request(request):
                return JsonResponse(
                    {
                        "ok": False,
                        "error": "Autenticazione richiesta.",
                        "reason": "unauthenticated",
                        "login_url": target,
                    },
                    status=401,
                )
            return redirect(target)

        if getattr(request, "impersonation_active", False) and is_impersonation_stop_path(path):
            return self.get_response(request)

        # Risolvere un 403 mentre si impersona: la richiesta porta l'utente
        # impersonato, ma decide l'admin reale, verificato dentro la view.
        if getattr(request, "impersonation_active", False):
            from core.acl_resolution import is_resolution_action_path

            if is_resolution_action_path(path):
                return self.get_response(request)

        # Onboarding wizard: reindirizza l'utente se non ha ancora completato il wizard
        # (solo utenti non-superuser; /onboarding/ stesso è sempre permesso)
        if not getattr(request.user, "is_superuser", False) and not is_onboarding_shared_path:
            try:
                from core.models import UserOnboarding
                onboarding = UserOnboarding.objects.filter(user=request.user).first()
                if onboarding is None or not onboarding.is_done():
                    if _is_json_request(request):
                        return JsonResponse(
                            {"ok": False, "reason": "onboarding_required", "redirect": onboarding_path},
                            status=403,
                        )
                    return redirect(onboarding_path)
            except Exception:
                # non bloccare l'accesso in caso di errore DB, ma lasciarne traccia
                _log_acl_once("warning", "onboarding_check_failed", "ACL: verifica onboarding fallita (accesso non bloccato).")

        if not legacy_auth_enabled():
            return self.get_response(request)

        if getattr(request.user, "is_superuser", False):
            return self.get_response(request)

        if is_shared_acl_path:
            return self.get_response(request)

        legacy_user = get_legacy_user(request.user)
        request.legacy_user = legacy_user
        request.acl_decision = None

        gate_target = resolve_acl_gate_target_path(path)

        decision = resolve_acl_access(
            path=gate_target,
            legacy_user=legacy_user,
            django_user=request.user,
            request=request,
            include_legacy_diagnostic=True,
        )
        request.acl_decision = decision

        # Governance migrazione ACL v2: osserva e/o blocca il fallback legacy.
        # Vedi settings ACL_STRICT_CANONICAL e ACL_LOG_LEGACY_FALLBACK.
        if decision.get("decision_source") == "legacy_fallback":
            path_norm = decision.get("path_normalized")
            route_name = decision.get("route_name") or ""
            if getattr(settings, "ACL_LOG_LEGACY_FALLBACK", True):
                _log_acl_once(
                    level="info" if decision.get("allowed") else "warning",
                    cache_key=f"fallback:{'allow' if decision.get('allowed') else 'deny'}:{path_norm}",
                    message=(
                        "ACL legacy fallback in uso: la route non ha un "
                        "RoutePermissionBinding canonico."
                    ),
                    path=path_norm,
                    route_name=route_name,
                    allowed=bool(decision.get("allowed")),
                    user_id=getattr(getattr(request, "user", None), "id", None),
                    legacy_user_id=(decision.get("legacy_user") or {}).get("id"),
                )
            # Deny strict-mode: regola condivisa con i gate applicativi (vedi
            # `enforce_strict_canonical`), così un endpoint non può essere più
            # permissivo della pagina che rappresenta.
            if enforce_strict_canonical(decision):
                _log_acl_once(
                    level="warning",
                    cache_key=f"strict_deny:{path_norm}",
                    message="ACL strict: deny su route in fallback legacy.",
                    path=path_norm,
                    route_name=route_name,
                )

        if bool(decision.get("allowed", False)):
            return self.get_response(request)

        legacy_diag = decision.get("legacy_fallback") or {}
        reason_code = str(legacy_diag.get("reason_code") or "").strip().lower()
        if decision.get("decision_source") == "legacy_fallback" and reason_code == "no_pulsante_match":
            _log_acl_once(
                level="warning",
                cache_key=f"no_pulsante:{decision.get('path_normalized')}",
                message="ACL deny: path protetto senza binding canonico e senza pulsante legacy matchato.",
                path=decision.get("path_normalized"),
                route_name=decision.get("route_name"),
                user_id=getattr(getattr(request, "user", None), "id", None),
                legacy_user_id=(decision.get("legacy_user") or {}).get("id"),
                decision_source=decision.get("decision_source"),
                decision_reason=decision.get("reason"),
            )
        elif decision.get("decision_source") == "legacy_fallback" and reason_code == "db_error":
            _log_acl_once(
                level="warning",
                cache_key=f"db_error:{decision.get('path_normalized')}",
                message="ACL deny: errore DB durante fallback legacy ACL.",
                path=decision.get("path_normalized"),
                route_name=decision.get("route_name"),
                user_id=getattr(getattr(request, "user", None), "id", None),
                legacy_user_id=(decision.get("legacy_user") or {}).get("id"),
                db_error=legacy_diag.get("db_error"),
                decision_source=decision.get("decision_source"),
                decision_reason=decision.get("reason"),
            )

        from core.acl_resolution import build_forbidden_context, record_denial

        record_denial(request, decision)

        if _is_json_request(request):
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Permessi insufficienti.",
                    "reason": "forbidden",
                },
                status=403,
            )

        return render(
            request,
            "core/pages/forbidden.html",
            {
                "page_title": "Accesso negato",
                "acl_decision": decision,
                "acl_view": build_forbidden_context(request, decision),
            },
            status=403,
        )


class ImpersonationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.impersonation_active = False
        request.impersonation_state = {}
        request.impersonator_user = None
        request.impersonator_legacy_user = None
        request.impersonated_user = None
        request.impersonated_legacy_user = None

        context = resolve_impersonation_context(request, authenticated_user=getattr(request, "user", None))
        if context:
            request.impersonation_active = True
            request.impersonation_state = context["state"]
            request.impersonator_user = context["original_user"]
            request.impersonator_legacy_user = context["original_legacy_user"]
            request.impersonated_user = context["target_user"]
            request.impersonated_legacy_user = context["target_legacy_user"]
            request.user = context["target_user"]
            request.legacy_user = context["target_legacy_user"]

        return self.get_response(request)
