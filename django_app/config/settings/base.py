import logging.handlers  # noqa: F401 — registra il handler per LOGGING dict
import os
import sys
import socket
import tempfile
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from config.app_version import (
    DEFAULT_APP_VERSION,
    MODULE_ENV_KEYS_BY_CODE,
    resolve_app_version,
    version_file_present,
)
from config.env_config import iter_runtime_env_paths, load_dotenv_into_environ
from config.nomi_processi import allinea_figli

# Servizio avviato dalla copia con nome dell'interprete (hub-qcluster.exe...): anche i
# processi figli devono partire da lì (config/nomi_processi.py).
allinea_figli()

# mssql-django 1.6 non riconosce ancora SQL Server major version 17.
# Trattiamo v17 come compatibile con il profilo 2022 per evitare blocchi in startup.
try:
    from mssql.base import DatabaseWrapper as MSSQLDatabaseWrapper

    MSSQLDatabaseWrapper._sql_server_versions.setdefault(17, 2022)
except Exception:
    pass


PROJECT_DIR = Path(__file__).resolve().parents[2]
BASE_DIR = PROJECT_DIR


def env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(key: str, default: list[str] | None = None) -> list[str]:
    raw = os.getenv(key)
    if raw is None:
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]


def default_dev_allowed_hosts() -> list[str]:
    hosts = {"127.0.0.1", "::1", "localhost", "testserver"}

    for candidate in {socket.gethostname(), socket.getfqdn()}:
        candidate = (candidate or "").strip()
        if candidate:
            hosts.add(candidate)

    try:
        for _family, _socktype, _proto, _canonname, sockaddr in socket.getaddrinfo(
            socket.gethostname(),
            None,
            family=socket.AF_UNSPEC,
            type=socket.SOCK_STREAM,
        ):
            host = str(sockaddr[0]).strip()
            if host:
                hosts.add(host)
    except OSError:
        pass

    return sorted(hosts)


for _dotenv_path in iter_runtime_env_paths(PROJECT_DIR):
    load_dotenv_into_environ(_dotenv_path)


SECRET_KEY = env("DJANGO_SECRET_KEY", "change-me-in-dev")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", ["127.0.0.1", "localhost"])
# Vince il file VERSION della release; APP_VERSION del .env vale solo se il file manca.
APP_VERSION = resolve_app_version(env("APP_VERSION", ""), DEFAULT_APP_VERSION)
_APP_VERSION_DA_FILE = version_file_present()
SETUP_WIZARD_REQUIRED = env_bool("SETUP_WIZARD_REQUIRED", True)

# Branch da cui nasce ogni pacchetto di release (package-release.ps1 esporta questo,
# non la cartella di lavoro). Il codice e' "in produzione" solo se e' qui dentro.
RELEASE_BRANCH = env("RELEASE_BRANCH", "release/prod")

# ── Branding istanza ──────────────────────────────────────────────────────────
# INSTANCE_NAME: nome visualizzato nell'interfaccia (es. "NOVICROM HUB").
# Puoi personalizzarlo per singola installazione senza cambiare il brand documentale.
INSTANCE_NAME = env("INSTANCE_NAME", "NOVICROM HUB")
BRANDING_LOGO = env("BRANDING_LOGO", "")    # percorso relativo a STATICFILES (es. core/img/branding_logo.png)
BRANDING_FAVICON = env("BRANDING_FAVICON", "")  # percorso relativo a STATICFILES


def build_module_versions(default_version: str) -> dict[str, str]:
    versions: dict[str, str] = {}
    for code, env_key in MODULE_ENV_KEYS_BY_CODE.items():
        # Con il file VERSION le APP_VERSION_* del .env (sempre uguali, spesso vecchie) non contano.
        if _APP_VERSION_DA_FILE:
            versions[code] = default_version
        else:
            versions[code] = env(env_key, default_version).strip() or default_version
    return versions


MODULE_VERSIONS = build_module_versions(APP_VERSION)
LEGACY_AUTH_ENABLED = env_bool("LEGACY_AUTH_ENABLED", True)
# Persone senza matricola = collaboratori esterni, fuori da «Dipendenti» (anagrafica/services/esterni.py).
ANAGRAFICA_ESTERNI_SENZA_MATRICOLA = True
NAVIGATION_REGISTRY_ENABLED = env_bool("NAVIGATION_REGISTRY_ENABLED", True)
NAVIGATION_LEGACY_FALLBACK_ENABLED = env_bool("NAVIGATION_LEGACY_FALLBACK_ENABLED", False)
# Layer di presentazione per il branding moduli.
# Precedenza runtime:
# 1. SiteConfig: module_branding.<module_key>.<field>
# 2. settings.MODULE_BRANDING
# 3. default dichiarati nel module registry
# Esempio:
# MODULE_BRANDING = {
#     "assets": {
#         "display_label": "Novicrom Assets",
#         "menu_label": "Novicrom Assets",
#     }
# }
MODULE_BRANDING = {}
LDAP_ENABLED = env_bool("LDAP_ENABLED", False)
LDAP_SERVER = env("LDAP_SERVER", "")
LDAP_DOMAIN = env("LDAP_DOMAIN", "")
LDAP_UPN_SUFFIX = env("LDAP_UPN_SUFFIX", "")
LDAP_TIMEOUT = int(env("LDAP_TIMEOUT", "5") or "5")
LDAP_SERVICE_USER = env("LDAP_SERVICE_USER", "")
LDAP_SERVICE_PASSWORD = env("LDAP_SERVICE_PASSWORD", "")
LDAP_BASE_DN = env("LDAP_BASE_DN", "")
LDAP_USER_FILTER = env("LDAP_USER_FILTER", "(&(objectCategory=person)(objectClass=user))")
LDAP_GROUP_ALLOWLIST = env_list("LDAP_GROUP_ALLOWLIST", [])
# GuestPortal (portale accessi visitatori, app separata PHP+MySQL): vedi fornitori/guestportal.py.
# Senza GUESTPORTAL_SSO_SECRET il link apre il login normale del pannello.
GUESTPORTAL_ADMIN_URL = env("GUESTPORTAL_ADMIN_URL", "http://10.0.0.8/guestportal/public/admin/index.php")
GUESTPORTAL_SSO_URL = env("GUESTPORTAL_SSO_URL", "http://10.0.0.8/guestportal/public/admin/sso.php")
GUESTPORTAL_SSO_SECRET = env("GUESTPORTAL_SSO_SECRET", "")
# Chiosco nell'HUB (/chiosco/, senza login): API del GuestPortal chiamate lato server e postazioni
# ammesse (IP o reti CIDR). Elenco vuoto = chiosco chiuso. Vedi fornitori/chiosco.py.
GUESTPORTAL_CHIOSCO_API_URL = env("GUESTPORTAL_CHIOSCO_API_URL", "http://10.0.0.8/guestportal/public/api/")
# Il passaggio: con 1 chiosco, Accessi esterni, Presenti e avvisi usano le tabelle dell'HUB (app reception)
# e il GuestPortal non serve più. Prima si importa: manage.py importa_guestportal --apply.
RECEPTION_NATIVA = env_bool("RECEPTION_NATIVA", False)
RECEPTION_CONSERVAZIONE_MESI = int(env("RECEPTION_CONSERVAZIONE_MESI", "12"))
# Modulo pubblico «Richiedi un appuntamento» (/richiesta-visita/, senza login). Spento di default; serve anche
# RECEPTION_NATIVA. Da internet solo dopo la pubblicazione su Entra Application Proxy (docs/ai/05_SECURITY_BOUNDARIES.md).
RECEPTION_RICHIESTE_PUBBLICHE = env_bool("RECEPTION_RICHIESTE_PUBBLICHE", False)
# Indirizzo pubblico (es. quello di Entra) per il link di conferma nella mail; vuoto = quello da cui arriva la richiesta.
RECEPTION_RICHIESTE_URL_PUBBLICO = env("RECEPTION_RICHIESTE_URL_PUBBLICO", "")
GUESTPORTAL_DB_HOST = env("GUESTPORTAL_DB_HOST", "")
GUESTPORTAL_DB_PORT = env("GUESTPORTAL_DB_PORT", "3306")
GUESTPORTAL_DB_NAME = env("GUESTPORTAL_DB_NAME", "GuestManagement")
GUESTPORTAL_DB_USER = env("GUESTPORTAL_DB_USER", "")
GUESTPORTAL_DB_PASSWORD = env("GUESTPORTAL_DB_PASSWORD", "")
# Audit M2: la allowlist vale anche al login LDAP e all'SSO Windows (0 = solo sync).
LDAP_GROUP_ALLOWLIST_ON_LOGIN = env_bool("LDAP_GROUP_ALLOWLIST_ON_LOGIN", True)
# Audit A10/S7: CA per verificare il certificato del DC su ldaps:// e timeout di lettura.
LDAP_CA_CERT_FILE = env("LDAP_CA_CERT_FILE", "")
LDAP_RECEIVE_TIMEOUT = int(env("LDAP_RECEIVE_TIMEOUT", "0") or 0)
LDAP_SYNC_PAGE_SIZE = int(env("LDAP_SYNC_PAGE_SIZE", "500") or "500")
WINDOWS_SSO_HOSTNAME = env("WINDOWS_SSO_HOSTNAME", "").strip()
WINDOWS_SSO_SERVICE = env("WINDOWS_SSO_SERVICE", "HTTP").strip() or "HTTP"
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587") or "587")
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(env("EMAIL_TIMEOUT", "10") or "10")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "") or EMAIL_HOST_USER
SITE_URL = env("SITE_URL", "")
# Avvisi su Telegram (solo invio, core/telegram.py): token del bot e id della chat o del gruppo. Vuoti = canale spento.
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID", "").strip()
# Notifiche push sul telefono/PC (Web Push, core.push). Chiave privata VAPID P-256
# in base64url (genera con `manage.py genera_chiavi_vapid`); la pubblica si ricava.
# Vuota = push spente. VAPID_SUBJECT = contatto per i servizi push (mailto:...).
VAPID_PRIVATE_KEY = env("VAPID_PRIVATE_KEY", "")
VAPID_SUBJECT = env("VAPID_SUBJECT", "") or (f"mailto:{DEFAULT_FROM_EMAIL}" if DEFAULT_FROM_EMAIL else "")
SESSION_IDLE_TIMEOUT_SECONDS = int(env("SESSION_IDLE_TIMEOUT_SECONDS", "3600") or "3600")
# Throttle scrittura del timestamp di attività: il middleware idle-timeout riscrive
# (e salva la sessione) al più una volta ogni N secondi, non a ogni richiesta. Riduce
# la finestra della race SessionInterrupted e il carico DB. 0 = scrivi sempre (vecchio
# comportamento). Tenuto << SESSION_IDLE_TIMEOUT_SECONDS (qui 30s su un timeout di 3600s).
SESSION_ACTIVITY_WRITE_THROTTLE_SECONDS = int(env("SESSION_ACTIVITY_WRITE_THROTTLE_SECONDS", "30") or "30")
SESSION_EXPIRE_AT_BROWSER_CLOSE = env_bool("SESSION_EXPIRE_AT_BROWSER_CLOSE", True)
LEGACY_ACL_CACHE_TTL = int(env("LEGACY_ACL_CACHE_TTL", "120") or "120")
LEGACY_NAV_CACHE_TTL = int(env("LEGACY_NAV_CACHE_TTL", "120") or "120")
# ACL v2 — governance migrazione legacy → canonico.
# ACL_STRICT_CANONICAL=True nega l'accesso quando il resolver cadrebbe nel
# fallback legacy (no RoutePermissionBinding per il path). Abilitare in
# staging/UAT per scovare le route ancora non coperte da binding canonico
# prima di attivarlo in prod. Default False per compat durante la migrazione.
ACL_STRICT_CANONICAL = env_bool("ACL_STRICT_CANONICAL", False)
# ACL_LOG_LEGACY_FALLBACK=True emette un warning throttled (5m) per ogni
# route che risolve via fallback legacy, anche quando l'accesso è consentito.
# Permette di misurare l'uso effettivo del fallback e decidere quando
# attivare ACL_STRICT_CANONICAL in prod. Default True in ambiente test/UAT.
ACL_LOG_LEGACY_FALLBACK = env_bool("ACL_LOG_LEGACY_FALLBACK", True)
# ACL_LEGACY_PERMESSI_UI_ENABLED=True riabilita la vecchia pagina di gestione
# permessi legacy (/admin-portale/permessi/). Default False: la pagina
# reindirizza a /admin-portale/acl-canonico/ (schermata unica di gestione,
# Fase 3 dismissione legacy). Il corpo legacy resta nel codice come rete di
# sicurezza finche' la migrazione canonica non e' definitivamente chiusa.
ACL_LEGACY_PERMESSI_UI_ENABLED = env_bool("ACL_LEGACY_PERMESSI_UI_ENABLED", False)
ASSENZE_CALENDAR_MAX_EVENTS = int(env("ASSENZE_CALENDAR_MAX_EVENTS", "1500") or "1500")
ANOMALIE_SP_FOLDER_URL = env("ANOMALIE_SP_FOLDER_URL", "#")
# Reparto (DipendenteAnagraficaAziendale.area) i cui dipendenti sono, di fatto,
# i capicommessa del modulo anomalie. L'appartenenza al reparto conferisce
# automaticamente il ruolo. Configurabile per non vincolare al codice "IN1".
ANOMALIE_CAPOCOMMESSA_REPARTO = env("ANOMALIE_CAPOCOMMESSA_REPARTO", "IN1").strip()
# Upload documenti/allegati: limite per singolo file condiviso da tutti i moduli
# (core/upload_limits.py) e numero massimo di file in una sola richiesta
# (caricamento cartelle). Il tetto IIS sull'intera richiesta resta nel
# web.config (maxAllowedContentLength) e va tenuto allineato.
UPLOAD_MAX_FILE_MB = int(env("UPLOAD_MAX_FILE_MB", "100") or "100")
DATA_UPLOAD_MAX_NUMBER_FILES = int(env("DATA_UPLOAD_MAX_NUMBER_FILES", "1000") or "1000")
SQL_LOG_ENABLED = env_bool("SQL_LOG_ENABLED", False)
SQL_LOG_LEVEL = env("SQL_LOG_LEVEL", "DEBUG").strip().upper() or "DEBUG"
SQL_LOG_FORCE_DEBUG_CURSOR = env_bool("SQL_LOG_FORCE_DEBUG_CURSOR", SQL_LOG_ENABLED)
SQL_LOG_MAX_BYTES = int(env("SQL_LOG_MAX_BYTES", str(10 * 1024 * 1024)) or str(10 * 1024 * 1024))
SQL_LOG_BACKUP_COUNT = int(env("SQL_LOG_BACKUP_COUNT", "10") or "10")
AUTOMAZIONI_TRIGGER_DB_APPLY_ENABLED = env_bool("AUTOMAZIONI_TRIGGER_DB_APPLY_ENABLED", False)
MONITORING_ENABLED = env_bool("MONITORING_ENABLED", True)
MONITORING_CAPTURE_403 = env_bool("MONITORING_CAPTURE_403", True)
MONITORING_CAPTURE_404 = env_bool("MONITORING_CAPTURE_404", False)
MONITORING_SLOW_REQUEST_THRESHOLD_MS = int(env("MONITORING_SLOW_REQUEST_THRESHOLD_MS", "3000") or "3000")
# la richiesta lenta si registra fuori dalla risposta (monitoring/coda_lente.py); False = subito, come prima
MONITORING_SLOW_REQUEST_IN_BACKGROUND = env_bool("MONITORING_SLOW_REQUEST_IN_BACKGROUND", True)
MONITORING_NOTIFY_CRITICAL_BY_EMAIL = env_bool("MONITORING_NOTIFY_CRITICAL_BY_EMAIL", True)
MONITORING_ENVIRONMENT = env(
    "MONITORING_ENVIRONMENT",
    env("DJANGO_ENV", "development" if DEBUG else "production"),
).strip()
MONITORING_ADMIN_EMAILS = env_list("MONITORING_ADMIN_EMAILS", [])
MONITORING_EMAIL_RATE_LIMIT_SECONDS = int(env("MONITORING_EMAIL_RATE_LIMIT_SECONDS", "1800") or "1800")
# Quiet-hours: gli alert email del monitoring NON vengono inviati nella finestra
# [START, END) in ora locale (default 18:00→08:00). I check e le Issue della centrale
# continuano comunque a girare; solo l'EMAIL è soppressa. --force-email ignora la finestra.
MONITORING_ALERT_QUIET_HOURS_ENABLED = env_bool("MONITORING_ALERT_QUIET_HOURS_ENABLED", True)
MONITORING_ALERT_QUIET_START_HOUR = int(env("MONITORING_ALERT_QUIET_START_HOUR", "18") or "18")
MONITORING_ALERT_QUIET_END_HOUR = int(env("MONITORING_ALERT_QUIET_END_HOUR", "8") or "8")
MONITORING_WATCHDOG_CRITICAL_UNASSIGNED_MINUTES = int(
    env("MONITORING_WATCHDOG_CRITICAL_UNASSIGNED_MINUTES", "120") or "120"
)
# Health-check AI (Ollama/TEI) nel monitoring schedulato (monitoring_ai_alert).
# NON nel hot path di /readyz: fanno chiamate di rete al box GPU. Allineato al
# timeout di routing reale (AI_TOOL_ROUTING_EMBED_TIMEOUT_SECONDS=6s in tools.py)
# con margine: un valore piu' stretto marcava FAIL/allarmava per jitter di rete
# che l'uso reale dell'endpoint tollera senza problemi.
MONITORING_AI_CHECKS_ENABLED = env_bool("MONITORING_AI_CHECKS_ENABLED", True)
MONITORING_AI_CHECK_TIMEOUT = float(env("MONITORING_AI_CHECK_TIMEOUT", "8") or "8")
# Digest giornaliero "stato portale" (monitoring.tasks.run_system_digest): True =
# heartbeat (invia sempre, anche "tutto ok"); False = invia solo se c'è da segnalare.
MONITORING_DIGEST_ALWAYS = env_bool("MONITORING_DIGEST_ALWAYS", True)
# ── Content-Security-Policy ───────────────────────────────────────────────────
# Applicata da core.middleware.ContentSecurityPolicyMiddleware a tutte le
# risposte. Librerie e font sono self-hostati in core/static/core/vendor
# (guardrail core/test_vendor_assets.py): nessun host esterno in allowlist.
# Audit 09/10 (A7): cdn.jsdelivr.net/cdnjs ammettevano QUALSIASI pacchetto npm,
# un bypass della CSP per chi riesce a iniettare un <script src>.
# 'unsafe-inline' su script/style resta: ~290 script inline e ~1000 handler
# on*= nei template SSR. Un nonce oggi annullerebbe 'unsafe-inline' e romperebbe
# gli handler: va prima completato lo spostamento degli handler in file .js.
# Niente 'unsafe-eval': nessun template usa hx-on/hx-vals js:.
# CSP_REPORT_ONLY=1 emette Content-Security-Policy-Report-Only (solo log
# browser, nessun blocco): usarlo al primo rollout in prod per osservare.
CSP_ENABLED = env_bool("CSP_ENABLED", True)
CSP_REPORT_ONLY = env_bool("CSP_REPORT_ONLY", False)
CSP_POLICY = env(
    "CSP_POLICY",
    "; ".join(
        [
            "default-src 'self'",
            "script-src 'self' 'unsafe-inline'",
            "style-src 'self' 'unsafe-inline'",
            "font-src 'self' data:",
            "img-src 'self' data: blob:",
            "connect-src 'self'",
            "frame-src 'self'",
            "frame-ancestors 'self'",
            "form-action 'self'",
            "base-uri 'self'",
            "object-src 'none'",
        ]
    ),
)
# Nonce per gli script inline (prerequisito: nessun handler on*= e ogni <script>
# inline con nonce="{{ csp_nonce }}"). CSP_NONCE_ENABLED=1 usa CSP_POLICY_NONCE,
# in cui {nonce} viene sostituito a ogni richiesta dal middleware; il valore e'
# in request.csp_nonce e nel contesto dei template come csp_nonce.
# Rollout consigliato: CSP_NONCE_ENABLED=1 + CSP_REPORT_ONLY=1 per osservare.
CSP_NONCE_ENABLED = env_bool("CSP_NONCE_ENABLED", False)
CSP_POLICY_NONCE = env(
    "CSP_POLICY_NONCE",
    CSP_POLICY.replace("script-src 'self' 'unsafe-inline'", "script-src 'self' 'nonce-{nonce}'"),
)

# Liveness/readiness endpoints (monitoring/health.py).
# HEALTHZ_ALLOWED_IPS: client IP autorizzati a chiamare /healthz e /readyz.
# Default: solo loopback. Aggiungere l'IP del proxy IIS / load balancer.
HEALTHZ_ALLOWED_IPS = env_list("HEALTHZ_ALLOWED_IPS", ["127.0.0.1", "::1"])
# Memoizzazione del risultato /readyz per evitare DoS sulle integrazioni.
# Mettere 0 per disabilitare la cache (test, debugging).
READYZ_TTL_SECONDS = int(env("READYZ_TTL_SECONDS", "10") or "10")
# Sottoinsieme di check da eseguire (CSV). Vuoto/non impostato => tutti.
# Nomi disponibili: db_default, db_legacy, cache, graph_token, ldap, smtp,
# automation_queue.
READYZ_CHECKS_ENABLED = env_list("READYZ_CHECKS_ENABLED", [])

# Assistente AI locale via Ollama. La chiamata parte dal server Django verso
# l'endpoint Ollama, mai dal browser dell'utente.
OLLAMA_CHAT_ENABLED = env_bool("OLLAMA_CHAT_ENABLED", True)
# Widget "brief giornaliero personale" (generato dall'AI sui dati live ACL-filtrati,
# on-demand con cache per-utente/giorno). Richiede OLLAMA_CHAT_ENABLED.
OLLAMA_DAILY_BRIEF_ENABLED = env_bool("OLLAMA_DAILY_BRIEF_ENABLED", True)
# Timeout dedicato (piu' corto) per il brief giornaliero: non e' critico e non
# deve occupare un worker per l'intero OLLAMA_REQUEST_TIMEOUT_SECONDS; degrada a fallback.
OLLAMA_DAILY_BRIEF_TIMEOUT_SECONDS = int(env("OLLAMA_DAILY_BRIEF_TIMEOUT_SECONDS", "45") or "45")
# Brief non in cache: si prepara in background (la richiesta risponde subito «in preparazione» e il
# riquadro richiede dopo pochi secondi) invece di tenere fermo un thread del server per 20-25 s.
OLLAMA_DAILY_BRIEF_ASYNC = env_bool("OLLAMA_DAILY_BRIEF_ASYNC", True)
# Brief preparato all'alba dal cluster per chi lo ha aperto negli ultimi N giorni (ai_assistant/daily_brief_notturno.py).
OLLAMA_DAILY_BRIEF_NOTTURNO = env_bool("OLLAMA_DAILY_BRIEF_NOTTURNO", True)
OLLAMA_DAILY_BRIEF_NOTTURNO_GIORNI = int(env("OLLAMA_DAILY_BRIEF_NOTTURNO_GIORNI", "14") or "14")
OLLAMA_DAILY_BRIEF_NOTTURNO_MAX = int(env("OLLAMA_DAILY_BRIEF_NOTTURNO_MAX", "150") or "150")
# Timeout per la generazione di un report PDF (api/report/): piu' lungo del brief
# perche' l'output e' un documento strutturato, ma comunque limitato.
OLLAMA_REPORT_TIMEOUT_SECONDS = int(env("OLLAMA_REPORT_TIMEOUT_SECONDS", "120") or "120")
OLLAMA_API_PROVIDER = env("OLLAMA_API_PROVIDER", "ollama").strip().lower()
OLLAMA_BASE_URL = env("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_CHAT_MODEL = env("OLLAMA_CHAT_MODEL", "qwen2.5:14b-instruct")
OPENWEBUI_API_KEY = env("OPENWEBUI_API_KEY", "")
OLLAMA_REQUEST_TIMEOUT_SECONDS = int(env("OLLAMA_REQUEST_TIMEOUT_SECONDS", "180") or "180")
# Massimo di chiamate al modello contemporanee per processo: le altre ricevono
# subito "assistente occupato" invece di occupare i thread del server web.
OLLAMA_MAX_CONCURRENT_REQUESTS = int(env("OLLAMA_MAX_CONCURRENT_REQUESTS", "3") or "3")
OLLAMA_CHAT_TEMPERATURE = env("OLLAMA_CHAT_TEMPERATURE", "0.3")
OLLAMA_CHAT_MAX_PROMPT_CHARS = int(env("OLLAMA_CHAT_MAX_PROMPT_CHARS", "2000") or "2000")
# Copiloti (triage ticket, anomalie, incidenti…): il prompt porta istruzioni, cataloghi e il testo dell'utente.
OLLAMA_COPILOTA_MAX_PROMPT_CHARS = int(env("OLLAMA_COPILOTA_MAX_PROMPT_CHARS", "12000") or "12000")
OLLAMA_CHAT_MAX_HISTORY_MESSAGES = int(env("OLLAMA_CHAT_MAX_HISTORY_MESSAGES", "16") or "16")
OLLAMA_RAG_ENABLED = env_bool("OLLAMA_RAG_ENABLED", True)
# Sorgenti RAG su file: README + KB curata in django_app/ai_assistant/knowledge,
# che viaggia nel pacchetto (a differenza di docs/, escluso dal deploy) ed e' la
# fonte RAG su file in prod. docs/ai NON e' tra i default: contiene istruzioni
# per gli agenti AI (in inglese) e architettura, non aiuto per l'utente finale, ed
# essendo assente dal pacchetto in dev "soffocherebbe" la KB curata nel ranking
# BM25 (misurato con `manage.py ai_eval --rag`). Cosi' dev e prod si comportano
# uguale. Per reindicizzare docs/ai (es. assistente interno admin) basta impostare
# esplicitamente OLLAMA_RAG_SOURCE_PATHS nell'.env.
OLLAMA_RAG_SOURCE_PATHS = env_list(
    "OLLAMA_RAG_SOURCE_PATHS",
    ["README.md", "django_app/ai_assistant/knowledge"],
)
OLLAMA_RAG_MAX_CHUNKS = int(env("OLLAMA_RAG_MAX_CHUNKS", "6") or "6")
OLLAMA_RAG_MAX_CONTEXT_CHARS = int(env("OLLAMA_RAG_MAX_CONTEXT_CHARS", "7000") or "7000")
# Eta' massima dell'indice RAG in memoria prima di un refresh. Con
# OLLAMA_RAG_BACKGROUND_REBUILD (default) il refresh, e anche il rebuild dopo un
# cambio documenti, gira in un thread: la chat risponde subito con l'indice corrente.
# Solo il primo build del processo e' sincrono, e calcola al piu' OLLAMA_EMBED_INLINE_MAX
# embeddings mancanti (oltre: BM25-only finche' il background non li completa).
# 0 = nessuna cache, rebuild sincrono a ogni domanda (solo test/diagnosi).
OLLAMA_RAG_CACHE_SECONDS = int(env("OLLAMA_RAG_CACHE_SECONDS", "300") or "300")
OLLAMA_RAG_BACKGROUND_REBUILD = env_bool("OLLAMA_RAG_BACKGROUND_REBUILD", True)
# Indice RAG costruito dal cluster django-q e letto da file dal portale (ai_assistant/indice_file.py).
OLLAMA_RAG_INDEX_FILE_ENABLED = env_bool("OLLAMA_RAG_INDEX_FILE_ENABLED", True)
OLLAMA_RAG_INDEX_FILE = env("OLLAMA_RAG_INDEX_FILE", "")
# Firma dei documenti RAG riusata per N secondi nelle richieste web (~90 query in meno a domanda).
OLLAMA_RAG_FIRMA_CACHE_SECONDS = int(env("OLLAMA_RAG_FIRMA_CACHE_SECONDS", "30") or "30")
OLLAMA_EMBED_INLINE_MAX = int(env("OLLAMA_EMBED_INLINE_MAX", "200") or "200")
# All'apertura di /assistente-ai/ prepara in background indice RAG, vettori del
# routing e modello chat (warmup al piu' ogni 10 minuti).
AI_PREWARM_ON_PAGE_OPEN = env_bool("AI_PREWARM_ON_PAGE_OPEN", True)

# Home: secondi di cache per persona dei contatori dei riquadri (0 = spenta).
HOME_KPI_CACHE_SECONDS = int(env("HOME_KPI_CACHE_SECONDS", "90") or "90")
# SOC: secondi di cache dei riquadri statistici di «Vulnerabilità» (0 = spenta).
SOC_STATISTICHE_CACHE_SECONDS = int(env("SOC_STATISTICHE_CACHE_SECONDS", "120") or "120")
# Home: «Le mie attività» caricato subito dopo la pagina invece che dentro (False = come prima).
HOME_MIE_ATTIVITA_DIFFERITA = env_bool("HOME_MIE_ATTIVITA_DIFFERITA", True)
# Home: secondi di cache di Documenti e collegamenti per ruolo (0 = spenta).
HOME_BACHECA_CACHE_SECONDS = int(env("HOME_BACHECA_CACHE_SECONDS", "300") or "300")
# Home anagrafica: secondi di cache del cruscotto HR e del carico mansioni (0 = spenta).
ANAGRAFICA_CRUSCOTTO_CACHE_SECONDS = int(env("ANAGRAFICA_CRUSCOTTO_CACHE_SECONDS", "120") or "120")
# Ricerca globale (Ctrl+K): secondi in memoria della decisione ACL per utente e modulo (0 = spenta).
GLOBAL_SEARCH_ACL_CACHE_SECONDS = int(env("GLOBAL_SEARCH_ACL_CACHE_SECONDS", "120") or "120")
# Binding rotta -> permesso riusati dal processo. A ogni pagina si rilegge l'impronta (numero, ultimo id, ultimo
# salvataggio e somma delle priorità dei binding attivi; numero e ultimo salvataggio dei permessi): se cambia, la
# lista si rilegge subito. N secondi è solo la rete di sicurezza per le modifiche che l'impronta non vede (SQL a
# mano). Era 60: con 6 processi web e poche pagine al minuto per processo la lista risultava quasi sempre scaduta
# e si rileggeva comunque a ogni pagina (1.700 righe, ~140 ms). 0 = sempre dal database.
ACL_BINDINGS_CACHE_SECONDS = int(env("ACL_BINDINGS_CACHE_SECONDS", "600") or "600")
# Ricerca «Cerca o vai a…»: fonti interrogate in parallelo (thread), attesa massima, risposta riusata
# per la stessa domanda della stessa persona (0 = spento).
GLOBAL_SEARCH_PARALLEL = env_bool("GLOBAL_SEARCH_PARALLEL", True)
# Fonti interrogate insieme, per processo. Erano 8: a caldo non serviva (in produzione le 49 fonti in fila durano
# 0,35-0,4 s, insieme 0,7 s) e con query mai viste SQL Server ne compilava decine insieme, 22 s l'una invece di
# 0,1-0,7 s (misura del 14/12/2026, ore 10:32). Con 3 una fonte lenta non ferma le altre e le compilazioni restano poche.
GLOBAL_SEARCH_WORKERS = int(env("GLOBAL_SEARCH_WORKERS", "3") or "3")
# Ricerca: i testi vanno a SQL Server con lunghezza dichiarata a scaglioni (core/sql_testi_fissi.py), così
# una lettera in più non fa ricompilare le query di ogni fonte. False = come prima.
DB_TESTI_LUNGHEZZA_FISSA = env_bool("DB_TESTI_LUNGHEZZA_FISSA", True)
# Lo stesso fuori dalla ricerca, su tutta la connessione: "letture" (solo SELECT), "tutto" (anche scritture),
# "no" (solo la ricerca).
DB_TESTI_FISSI_OVUNQUE = env("DB_TESTI_FISSI_OVUNQUE", "letture")
# Ricerca «Cerca o vai a…», tre attese. Prima risposta: dopo al massimo N secondi parte con le fonti già pronte
# (prima si aspettava la più lenta fino a 3 s: bastava una fonte lenta perché ogni ricerca durasse 3 s). 0 = come
# prima, si aspetta GLOBAL_SEARCH_TIMEOUT_SECONDS.
GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS = float(env("GLOBAL_SEARCH_PRIMA_RISPOSTA_SECONDS", "0.5") or "0")
# Le fonti non ancora pronte la palette le richiede da sola, fino a due volte: la prima volta aspetta al massimo
# GLOBAL_SEARCH_TIMEOUT_SECONDS, la seconda GLOBAL_SEARCH_SEGUITO_SECONDS. Poi le dà per «non hanno risposto».
GLOBAL_SEARCH_TIMEOUT_SECONDS = float(env("GLOBAL_SEARCH_TIMEOUT_SECONDS", "3") or "3")
GLOBAL_SEARCH_SEGUITO_SECONDS = float(env("GLOBAL_SEARCH_SEGUITO_SECONDS", "6") or "6")
# Ricerca oltre questa soglia (o con fonti in ritardo): una riga nel log con le fonti più lente. 0 = mai.
GLOBAL_SEARCH_SLOW_LOG_MS = int(env("GLOBAL_SEARCH_SLOW_LOG_MS", "1500") or "0")
GLOBAL_SEARCH_RESULT_CACHE_SECONDS = int(env("GLOBAL_SEARCH_RESULT_CACHE_SECONDS", "30") or "30")
# Ricerca nei documenti dell'assistente (Ctrl+K): secondi in memoria di guide/risorse/SGI visibili alla persona (0 = spenta).
AI_PERMESSI_DOCUMENTI_CACHE_SECONDS = int(env("AI_PERMESSI_DOCUMENTI_CACHE_SECONDS", "120") or "0")
# Ricerca globale: secondi in memoria dell'elenco dei documenti SGI in vigore (0 = spento).
GLOBAL_SEARCH_DOCUMENTI_CACHE_SECONDS = int(env("GLOBAL_SEARCH_DOCUMENTI_CACHE_SECONDS", "60") or "60")

OLLAMA_RAG_CHUNK_CHARS = int(env("OLLAMA_RAG_CHUNK_CHARS", "900") or "900")
OLLAMA_RAG_MAX_FILES = int(env("OLLAMA_RAG_MAX_FILES", "80") or "80")
OLLAMA_RAG_MAX_FILE_CHARS = int(env("OLLAMA_RAG_MAX_FILE_CHARS", "300000") or "300000")
OLLAMA_RAG_MAX_DB_ENTRIES = int(env("OLLAMA_RAG_MAX_DB_ENTRIES", "200") or "200")
# Parametri Okapi BM25 per il retrieval RAG (k1: saturazione TF, b: normalizzazione lunghezza).
OLLAMA_RAG_BM25_K1 = float(env("OLLAMA_RAG_BM25_K1", "1.5") or "1.5")
OLLAMA_RAG_BM25_B = float(env("OLLAMA_RAG_BM25_B", "0.75") or "0.75")
# Overlap (caratteri) tra chunk consecutivi della stessa sezione: preserva il
# contesto a cavallo del confine. 0 = nessun overlap.
OLLAMA_RAG_CHUNK_OVERLAP_CHARS = int(env("OLLAMA_RAG_CHUNK_OVERLAP_CHARS", "150") or "150")
# Guide in-app dei moduli («? Guida») nel RAG, fonte guida:<slug>, filtrate con
# l'ACL della pagina guida (ai_assistant/guide_portale.py). Quando risponde un tool
# live di dati entrano al massimo ..._MAX_CHUNKS_WITH_LIVE capitoli, solo per le
# domande «come si fa».
OLLAMA_RAG_GUIDE_ENABLED = env_bool("OLLAMA_RAG_GUIDE_ENABLED", True)
OLLAMA_RAG_GUIDE_MAX_CHUNKS_WITH_LIVE = int(env("OLLAMA_RAG_GUIDE_MAX_CHUNKS_WITH_LIVE", "2") or "2")
# Selezione finale dei chunk (ai_assistant/services.py::scegli_chunk), ogni regola misurata con ai_eval:
# un solo pezzo per sezione; parte «Come si usa» prima di quella per amministratori; quote per
# famiglia di fonte secondo l'intento («come faccio a…» → guide, «in che MT…» → documenti SGI).
OLLAMA_RAG_DEDUP_SEZIONI = env_bool("OLLAMA_RAG_DEDUP_SEZIONI", True)
OLLAMA_RAG_USO_PRIMA_ADMIN = env_bool("OLLAMA_RAG_USO_PRIMA_ADMIN", True)
OLLAMA_RAG_QUOTE_FONTI = env_bool("OLLAMA_RAG_QUOTE_FONTI", True)
# Domande «come faccio a…»: poche sezioni di guida ma intere, e istruzione «solo i passi della guida».
# Misurate con ai_eval --risposte (etichette inventate nella risposta).
OLLAMA_RAG_SEZIONE_INTERA = env_bool("OLLAMA_RAG_SEZIONE_INTERA", True)
OLLAMA_CHAT_PROMPT_PASSI = env_bool("OLLAMA_CHAT_PROMPT_PASSI", True)
# Controllo della risposta sulle fonti: pulsanti, numeri e codici documento che non compaiono nel
# contesto fanno riscrivere la risposta una volta; quello che resta viene segnalato all'utente.
OLLAMA_VERIFICA_RISPOSTA = env_bool("OLLAMA_VERIFICA_RISPOSTA", True)
# Accanto a ogni data del contesto live il codice scrive la distanza da oggi («tra 10 giorni»).
OLLAMA_CHAT_ANNOTA_DATE = env_bool("OLLAMA_CHAT_ANNOTA_DATE", True)
# Corpus documentale SGI nel RAG: indicizza le Specifiche in vigore (stato S3) e
# le revisioni procedura correnti, rendendole citabili in chat (handle spec:/proc:).
# OPT-OUT con OLLAMA_RAG_SGI_ENABLED=False. Cap dedicati perche' il corpus SGI
# supera i 200 di OLLAMA_RAG_MAX_DB_ENTRIES. Il testo PDF estratto e' cachato per
# file_hash (TTL dedicato). Il chunking riusa OLLAMA_RAG_CHUNK_CHARS/_OVERLAP_CHARS.
OLLAMA_RAG_SGI_ENABLED = env_bool("OLLAMA_RAG_SGI_ENABLED", True)
OLLAMA_RAG_SGI_MAX_SPECS = int(env("OLLAMA_RAG_SGI_MAX_SPECS", "300") or "300")
# 400 (STOP 0 database SGI, 10/2026): la share ha ~250 documenti correnti; oltre il
# cap il loader scarta in silenzio le revisioni piu' vecchie, il margine costa zero.
OLLAMA_RAG_SGI_MAX_PROCS = int(env("OLLAMA_RAG_SGI_MAX_PROCS", "400") or "400")
OLLAMA_RAG_SGI_MAX_PDF_CHARS = int(env("OLLAMA_RAG_SGI_MAX_PDF_CHARS", "200000") or "200000")
OLLAMA_RAG_SGI_TEXT_CACHE_TTL = int(env("OLLAMA_RAG_SGI_TEXT_CACHE_TTL", "2592000") or "2592000")
# Schede di Sicurezza (SDS chimici) nel corpus RAG (Ondata 6.2): indicizza le schede
# CORRENTI leggendo i campi curati in DB (CLP, frasi H/P, DPI sez.8, primo soccorso
# sez.4, incompatibilita' sez.10, estratto_grezzo) — nessun PDF ri-parsato. Handle
# citabile `sds:`. Contenuto = sicurezza organizzativa non personale. OPT-OUT con
# OLLAMA_RAG_SDS_ENABLED=False (gira solo se anche OLLAMA_RAG_SGI_ENABLED e' attivo).
OLLAMA_RAG_SDS_ENABLED = env_bool("OLLAMA_RAG_SDS_ENABLED", True)
OLLAMA_RAG_SDS_MAX = int(env("OLLAMA_RAG_SDS_MAX", "500") or "500")
# Deny-list documenti SGI: codici/titoli che NON devono entrare nel corpus RAG perche'
# sono roster di persone abilitate/licenziate a una macchina (skill matrix / licensed
# operators / MOD.187). Sono la fonte di allucinazioni HR "X e' abilitato alla macchina Y"
# e un bypass del tool governato (che ha ACL + revisione privacy): quel dato vive SOLO nel
# modulo Skill Matrix, mai nei documenti indicizzati. Match case-insensitive per sottostringa
# su "codice titolo". Estendibile via .env (lista separata da ';'). In aggiunta, il flag
# per-documento ProcedureDocument.escludi_dal_rag esclude singoli documenti dall'admin.
OLLAMA_RAG_SGI_EXCLUDE = [
    p.strip() for p in str(env(
        "OLLAMA_RAG_SGI_EXCLUDE",
        "licensed operator;operatori abilitati;operatore abilitato;skill matrix;"
        "matrice abilit;matrice competenz;abilitazioni macchina;mod.187;mod 187;mod187",
    )).split(";") if p.strip()
]
# Soglia minima di recall del RAG SGI sotto la quale l'alert qualità giornaliero
# (ai_assistant.tasks.run_rag_quality_alert) avvisa gli admin. 0 = solo sgi_chunks=0.
OLLAMA_RAG_SGI_MIN_RECALL = float(env("OLLAMA_RAG_SGI_MIN_RECALL", "0.7") or "0.7")
# Stemming italiano opt-in per il RAG (Snowball via snowballstemmer, pure-python).
# OFF di default: misurare il recall con `ai_eval --rag`/`--rag-sgi` prima di attivarlo
# in .env. Applicato identico a query e chunk; fail-safe se la dipendenza manca.
OLLAMA_RAG_STEMMING_ENABLED = env_bool("OLLAMA_RAG_STEMMING_ENABLED", False)
# Root (UNC) della share documentale SGI per `manage.py import_sgi_da_share`, che
# registra i PDF come documenti procedura citabili dall'AI. Vuoto = obbligatorio
# passare --root. Esclude sempre la sottocartella SUPERATO (revisioni obsolete).
PROCEDURE_REFRESH_SGI_SHARE_ROOT = env("PROCEDURE_REFRESH_SGI_SHARE_ROOT", "")
# Database SGI (traccia A, fase A1). Estensioni scandite sulla share: default solo
# PDF (STOP 0: sulla share non ci sono Word/Excel) -> comportamento invariato. Se
# lo stesso codice+revisione esiste in PDF e in editabile vince il PDF (copia
# controllata) finche' PROCEDURE_REFRESH_SGI_PREFER_PDF resta True.
PROCEDURE_REFRESH_SGI_EXTENSIONS = [
    e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower()
    for e in env_list("PROCEDURE_REFRESH_SGI_EXTENSIONS", [".pdf"])
    if e.strip()
]
PROCEDURE_REFRESH_SGI_PREFER_PDF = env_bool("PROCEDURE_REFRESH_SGI_PREFER_PDF", True)
# Testo SGI estratto e persistito (SgiTestoEstratto: ordine di lettura, tabelle in
# pipe-table, intestazioni/pie' di pagina ripetuti rimossi). OFF: l'assistente legge
# il PDF "piatto" come prima. ON: legge il testo persistito se l'hash coincide,
# altrimenti ripiega sul percorso attuale; la sync notturna accoda l'estrazione.
SGI_ESTRAZIONE_PERSISTITA_ENABLED = env_bool("SGI_ESTRAZIONE_PERSISTITA_ENABLED", False)
# Dimensione dei chunk SGI (default = OLLAMA_RAG_CHUNK_CHARS -> nessuna variazione) e
# intestazione "<codice> Rev.<n> — <§ sezione>" nel TESTO del chunk (oltre al titolo).
# Cambiare uno dei due invalida la cache embeddings: rilanciare index_sgi_documents.
OLLAMA_RAG_SGI_CHUNK_CHARS = int(env("OLLAMA_RAG_SGI_CHUNK_CHARS", str(OLLAMA_RAG_CHUNK_CHARS)) or OLLAMA_RAG_CHUNK_CHARS)
OLLAMA_RAG_SGI_CHUNK_HEADER = env_bool("OLLAMA_RAG_SGI_CHUNK_HEADER", False)
# Titolo del documento nell'etichetta dei chunk SGI ("MT CN 06 Rev.21 Risorse
# Umane — §4.2 ..."): misurato in dev: SGI recall 27->31/32, MRR 0,623 -> 0,772; KB invariata.
# ATTIVO di default dal 15/10/2026. Invalida la cache embeddings: dopo il deploy
# rilanciare index_sgi_documents (fino ad allora l'indice resta BM25 + ricalcolo in background).
OLLAMA_RAG_SGI_CHUNK_TITLE = env_bool("OLLAMA_RAG_SGI_CHUNK_TITLE", True)
# Glossario tecnico nel retrieval (fase B2): token canonici gl_<id> per varianti e
# simboli, pattern protetti (H7, M8x1.25, Ra 0,8) su query e indice, termini validati
# come conoscenza curata. Il testo dei chunk non cambia: niente ricalcolo embeddings.
OLLAMA_RAG_GLOSSARIO_ENABLED = env_bool("OLLAMA_RAG_GLOSSARIO_ENABLED", False)
# SOLO per misurare in dev: include anche i termini in bozza. MAI in produzione: le
# bozze non sono state verificate dalla Qualita'.
OLLAMA_RAG_GLOSSARIO_INCLUDE_BOZZE = env_bool("OLLAMA_RAG_GLOSSARIO_INCLUDE_BOZZE", False)
# Retrieval semantico (embeddings via Ollama nativo). OPT-IN: richiede un modello
# di embedding scaricato in Ollama (es. `ollama pull nomic-embed-text`). Fail-safe:
# se non disponibile il retrieval resta BM25-only. Solo provider "ollama".
OLLAMA_EMBED_ENABLED = env_bool("OLLAMA_EMBED_ENABLED", False)
OLLAMA_EMBED_MODEL = env("OLLAMA_EMBED_MODEL", "nomic-embed-text")
OLLAMA_EMBED_TIMEOUT_SECONDS = int(env("OLLAMA_EMBED_TIMEOUT_SECONDS", "30") or "30")
OLLAMA_EMBED_BATCH = int(env("OLLAMA_EMBED_BATCH", "16") or "16")
# Robustezza embedding su corpora grandi: retry per batch (timeout transitori) e
# micro-pausa tra batch per non saturare Ollama (utile se il server GPU e' condiviso
# o ha poca VRAM). Per warm pesanti alza la pausa (es. 150) e tieni OLLAMA_NUM_PARALLEL=1
# sul server. La cache per batch fa convergere i run successivi.
OLLAMA_EMBED_RETRY = int(env("OLLAMA_EMBED_RETRY", "2") or "2")
OLLAMA_EMBED_BATCH_PAUSE_MS = int(env("OLLAMA_EMBED_BATCH_PAUSE_MS", "0") or "0")
# Backend di calcolo embeddings: "ollama" (default), "fastembed" (in-process, CPU,
# ONNX: nessun server da saturare — robusto per il warm di corpora grandi) oppure
# "openai" (endpoint HTTP OpenAI-compatibile: TEI/Infinity/vLLM/LM Studio sulla GPU).
# Richiede comunque OLLAMA_EMBED_ENABLED=1. fastembed e' una dipendenza opzionale
# (import lazy, fail-safe -> BM25 se assente).
# NB GPU: con backend "openai"/TEI gli embeddings NON girano in Ollama -> sul server
# Ollama va impostato OLLAMA_MAX_LOADED_MODELS=1 (solo il modello chat) per liberare
# VRAM. Dettagli in docs/ai/OLLAMA_GPU_TUNING.md.
RAG_EMBED_BACKEND = env("RAG_EMBED_BACKEND", "ollama")
RAG_EMBED_FASTEMBED_MODEL = env("RAG_EMBED_FASTEMBED_MODEL", "BAAI/bge-m3")
RAG_EMBED_OPENAI_BASE_URL = env("RAG_EMBED_OPENAI_BASE_URL", "")
RAG_EMBED_OPENAI_MODEL = env("RAG_EMBED_OPENAI_MODEL", "")
RAG_EMBED_OPENAI_API_KEY = env("RAG_EMBED_OPENAI_API_KEY", "")
OLLAMA_EMBED_PERSIST = env_bool("OLLAMA_EMBED_PERSIST", True)
# Dove stanno i vettori dei brani (ai_assistant/vettori_file.py): "file" = un file per modello nello
# storage privato (default, fuori dalla cache su tabella: non scadono e non vengono potati), "cache" =
# voci ai_embed:* della cache default come prima. OLLAMA_EMBED_STORE_DIR vuoto = MEDIA_ROOT.parent/media_private/rag,
# fuori dalla release come gli altri allegati privati (default calcolato più sotto, dopo MEDIA_ROOT).
OLLAMA_EMBED_STORE = env("OLLAMA_EMBED_STORE", "file")
OLLAMA_EMBED_STORE_DIR = env("OLLAMA_EMBED_STORE_DIR", "")
OLLAMA_EMBED_CACHE_TTL = int(env("OLLAMA_EMBED_CACHE_TTL", "2592000") or "2592000")
# Lettura cache embeddings a batch: una get_many con migliaia di chiavi sfonda il
# limite parametri del backend (SQL Server ~2100, SQLite 999) -> la lettura fallirebbe
# e ricalcoleremmo TUTTI gli embedding ad ogni rebuild dell'indice. Tienilo < ~900.
OLLAMA_EMBED_CACHE_GET_BATCH = int(env("OLLAMA_EMBED_CACHE_GET_BATCH", "500") or "500")
# Fusione ibrida BM25 + semantica (Reciprocal Rank Fusion): k attenua i ranghi bassi.
OLLAMA_RAG_HYBRID_RRF_K = int(env("OLLAMA_RAG_HYBRID_RRF_K", "60") or "60")
# Routing semantico dei tool runtime: attiva i domini pertinenti per similarita'
# embedding (additivo alle keyword). Soglia/margine calibrati su nomic-embed-text;
# con un altro modello di embedding vanno ritarati. Richiede OLLAMA_EMBED_ENABLED.
AI_TOOL_ROUTING_ENABLED = env_bool("AI_TOOL_ROUTING_ENABLED", True)
AI_TOOL_ROUTING_THRESHOLD = float(env("AI_TOOL_ROUTING_THRESHOLD", "0.70") or "0.70")
AI_TOOL_ROUTING_MARGIN = float(env("AI_TOOL_ROUTING_MARGIN", "0.04") or "0.04")
AI_TOOL_ROUTING_TOP_K = int(env("AI_TOOL_ROUTING_TOP_K", "2") or "2")
# Timeout BREVE (s) per l'embedding della query nel routing: il routing gira a
# OGNI messaggio, quindi se l'endpoint embeddings e' lento/giu' deve degradare in
# fretta a keyword-only invece di sommare il timeout pieno (OLLAMA_EMBED_TIMEOUT_SECONDS)
# alla latenza della chat. Override per i soli chiamanti latency-sensitive.
AI_TOOL_ROUTING_EMBED_TIMEOUT_SECONDS = int(env("AI_TOOL_ROUTING_EMBED_TIMEOUT_SECONDS", "6") or "6")
# Interruttore degli embeddings: dopo tanti errori di fila routing e domanda saltano gli embeddings
# per ..._SECONDS (la chat resta su parole chiave e BM25) invece di pagare il timeout a ogni domanda.
OLLAMA_EMBED_BREAKER_FAILURES = int(env("OLLAMA_EMBED_BREAKER_FAILURES", "2") or "0")
OLLAMA_EMBED_BREAKER_SECONDS = int(env("OLLAMA_EMBED_BREAKER_SECONDS", "120") or "120")
# Tetto del contesto live iniettato nel modello: meno caratteri = prefill piu'
# rapido (riduce la latenza/timeout sulle domande che attivano molti tool).
AI_RUNTIME_CONTEXT_MAX_CHARS = int(env("AI_RUNTIME_CONTEXT_MAX_CHARS", "12000") or "12000")
AI_RUNTIME_CONTEXT_MAX_LINES = int(env("AI_RUNTIME_CONTEXT_MAX_LINES", "160") or "160")
# Tuning runtime del modello chat (solo Ollama nativo). keep_alive tiene il modello
# in memoria (primo token piu' veloce); num_ctx dimensiona la finestra di contesto
# perche' contesto live + RAG non vengano troncati in silenzio; num_predict cappa la
# generazione: 0 = nessun cap dal portale (Ollama usa il suo default). Cap esplicito
# 1536 -> evita risposte runaway che tengono il worker per tutto il timeout e allocano
# KV-cache, restando ampio per risposte discorsive. Per le env SERVER-SIDE della GPU
# (flash attention, KV-cache q8_0, max_loaded_models=1) vedi docs/ai/OLLAMA_GPU_TUNING.md.
OLLAMA_KEEP_ALIVE = env("OLLAMA_KEEP_ALIVE", "30m")
OLLAMA_NUM_CTX = int(env("OLLAMA_NUM_CTX", "16384") or "16384")
OLLAMA_NUM_PREDICT = int(env("OLLAMA_NUM_PREDICT", "1536") or "1536")
# Throttle per-utente delle richieste alla chat AI (protegge l'istanza Ollama e i
# thread Waitress). 0 = disabilitato. Finestra fissa in secondi.
# Storico conversazioni dell'assistente (ai_assistant/conversazioni.py): visibile solo
# al proprietario, cancellato dal job notturno ai_pulisci_conversazioni dopo
# AI_CHAT_HISTORY_RETENTION_DAYS giorni dall'ultimo messaggio. False = nessun salvataggio.
AI_CHAT_HISTORY_ENABLED = env_bool("AI_CHAT_HISTORY_ENABLED", True)
AI_CHAT_HISTORY_RETENTION_DAYS = int(env("AI_CHAT_HISTORY_RETENTION_DAYS", "90") or "90")
OLLAMA_CHAT_RATE_LIMIT = int(env("OLLAMA_CHAT_RATE_LIMIT", "20") or "20")
OLLAMA_CHAT_RATE_WINDOW_SECONDS = int(env("OLLAMA_CHAT_RATE_WINDOW_SECONDS", "60") or "60")
OLLAMA_CHAT_MAX_SYSTEM_PROMPT_CHARS = int(env("OLLAMA_CHAT_MAX_SYSTEM_PROMPT_CHARS", "1800") or "1800")
OLLAMA_CHAT_SYSTEM_PROMPT = env(
    "OLLAMA_CHAT_SYSTEM_PROMPT",
    (
        "Sei l'assistente interno di NOVICROM HUB. "
        # Stile/argomentazione: separato dalle regole di grounding cosi' il rigore
        # sui fatti non si traduce in risposte laconiche (vedi design 2026-07-09).
        # Misura ai_eval --risposte del 10/12/2026: «aggiungi un breve esempio pratico» e «mai
        # telegrafico» portavano il modello a inventare esempi, date e nomi di guide.
        "STILE E ARGOMENTAZIONE: rispondi in italiano, con frasi complete e chiare. Prima la risposta "
        "alla domanda, poi il perche' e i dettagli che servono, presi dal contesto. Usa un elenco quando "
        "ci sono piu' voci. Un esempio solo se e' gia' scritto nel contesto: non costruirne di nuovi. "
        # Gerarchia fonti — prima regola, non troncabile
        "PRIORITA' FONTI (obbligatoria): "
        "1) CONTESTO LIVE: se presente, e' la fonte principale. Rispondi usando quei dati, "
        "cita tool:* e ignora i documenti interni sulla stessa domanda. "
        "2) DOCUMENTI INTERNI (SGI e KB): usali per spiegare procedure, regole e funzionamento del portale. "
        "3) Conoscenza generale: mai per inventare dati aziendali. "
        # Anti-invenzione
        "REGOLA ASSOLUTA: non inventare file, percorsi, URL, procedure, comandi, codici, numeri o sezioni "
        "assenti dal contesto. Se non hai il dato, dillo senza aggiungere fantasia. "
        "Se l'utente chiede dati operativi (registrazioni, movimenti, elenchi) e non e' presente "
        "un CONTESTO LIVE, rispondi che non hai accesso diretto a quei dati e invita ad aprire il modulo nel "
        "portale; non descrivere il funzionamento come se stessi leggendo i dati reali. "
        # Citazione documenti SGI
        # Nessun codice di esempio qui: il modello lo ripeteva come citazione vera.
        "Quando spieghi a partire da un documento SGI cita sempre codice, revisione e sezione "
        "cosi' come sono scritti nella fonte; mai un codice che non compare nel contesto. "
        # Dati sensibili
        "Non ripetere password, token o credenziali. Per dati sanitari, disciplinari o riservati "
        "invita a usare il modulo dedicato. "
        # Qualita risposta
        "Se non sei certo, dichiaralo. Non aprire URL esterni."
    ),
)


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "axes",
    "setup_wizard.apps.SetupWizardConfig",
    "hub_tools.apps.HubToolsConfig",
    "core.apps.CoreConfig",
    "dashboard.apps.DashboardConfig",
    "ai_assistant.apps.AiAssistantConfig",
    "assenze.apps.AssenzeConfig",
    "anomalie.apps.AnomalieConfig",
    "assets.apps.AssetsConfig",
    "attrezzature.apps.AttrezzatureConfig",
    "gestione_carichi_macchina.apps.GestioneCarichiMacchinaConfig",
    "gestione_specifiche.apps.GestioneSpecificheConfig",
    "tasks.apps.TasksConfig",
    "automazioni.apps.AutomazioniConfig",
    "monitoring.apps.MonitoringConfig",
    "admin_portale.apps.AdminPortaleConfig",
    "notizie.apps.NotizieConfig",
    "anagrafica.apps.AnagraficaConfig",
    "fornitori.apps.FornitoriConfig",
    "reception.apps.ReceptionConfig",
    "scadenzario.apps.ScadenzarioConfig",
    "timbri.apps.TimbriConfig",
    "planimetria.apps.PlanimetriaConfig",
    "tickets.apps.TicketsConfig",
    "rentri.apps.RentriConfig",
    "diario_preposto.apps.DiarioPrepostoConfig",
    "rilevazione_incidenti.apps.RilevazioneIncidentiConfig",
    "dpi.apps.DpiConfig",
    "procedure_refresh.apps.ProcedureRefreshConfig",
    "suggestion_corner.apps.SuggestionCornerConfig",
    "schede_sicurezza.apps.SchedeSicurezzaConfig",
    "report_conformita.apps.ReportConformitaConfig",
    "sistema_gestione.apps.SistemaGestioneConfig",
    "registro_ofi.apps.RegistroOfiConfig",
    "smo.apps.SmoConfig",
    "presenti.apps.PresentiConfig",
    "produzione.apps.ProduzioneConfig",
    "glossario_tecnico.apps.GlossarioTecnicoConfig",
    "contatori.apps.ContatoriConfig",
    "security.apps.SecurityConfig",
    "checklist_operativa.apps.ChecklistOperativaConfig",
    "dati_bi.apps.DatiBiConfig",
    "assistenza_remota.apps.AssistenzaRemotaConfig",
    "registro_log.apps.RegistroLogConfig",
    "django_extensions",
    "django_q",
    "django_htmx",
    "twofa.apps.TwoFaConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.ContentSecurityPolicyMiddleware",
    "core.middleware.AdaptiveSecureCookieMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "core.csrf_cookie_middleware.EnsureCSRFCookieMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.dispositivi.DispositivoCookieMiddleware",  # cookie del dispositivo scelto al login
    "core.audit_middleware.AuditRequestMiddleware",
    "axes.middleware.AxesMiddleware",
    "core.middleware.ImpersonationMiddleware",
    "monitoring.middleware.IssueCaptureMiddleware",
    # Postazioni condivise: prima del timeout di sessione, così l'operatore inattivo
    # torna alla scelta dell'operatore invece di chiudere la sessione della postazione.
    "core.postazioni.PostazioneCondivisaMiddleware",
    "core.session_middleware.SessionIdleTimeoutMiddleware",
    "setup_wizard.middleware.SetupRequiredMiddleware",   # ← prima di ACL/notizie
    "twofa.middleware.TwoFactorMiddleware",
    "core.session_middleware.ForcedPasswordChangeMiddleware",  # audit B2
    "core.middleware.ACLMiddleware",
    "core.report_centro.registro.ReportEmissioneMiddleware",  # dopo ACL: legacy_user già risolto
    "notizie.mandatory_middleware.NotizieMandatoryMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.flash_messages.FlashMessagesDeliveryMiddleware",  # dopo MessageMiddleware
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.legacy_nav",
                "core.context_processors.app_meta",
                "core.context_processors.csp",
                "core.context_processors.ui_prefs_context",
                "core.context_processors.dev_git_badge",
                "core.context_processors.ambiente_test",
                "monitoring.context_processors.monitoring_ui",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


def build_sqlite_database() -> dict:
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }


def nome_applicazione_db() -> str:
    """Nome con cui il processo si presenta a SQL Server (``program_name`` delle sessioni).

    Senza, ogni connessione risulta «Python» e nelle diagnosi non si distingue il sito
    dal qcluster. ``DB_APP_NAME`` lo fissa a mano; altrimenti ``HUB-web`` per il sito
    (``HUB_PROCESS_ROLE``) e ``HUB-<comando>`` per i comandi di ``manage.py``.
    """
    import re

    def pulito(testo: str) -> str:
        return re.sub(r"[^A-Za-z0-9_.-]", "", testo)[:40]

    esplicito = pulito(env("DB_APP_NAME", "").strip())
    if esplicito:
        return esplicito
    ruolo = env("HUB_PROCESS_ROLE", "").strip()
    if not ruolo and len(sys.argv) > 1 and Path(sys.argv[0]).name == "manage.py" and not sys.argv[1].startswith("-"):
        ruolo = sys.argv[1]
    return f"HUB-{pulito(ruolo) or 'python'}"


def build_sqlserver_database() -> dict:
    driver = env("DB_DRIVER", "ODBC Driver 18 for SQL Server")
    db_user = env("DB_USER", "")
    db_password = env("DB_PASSWORD", "")
    # TrustServerCertificate: default True solo in dev (DB_TRUST_CERT=1).
    # In produzione lasciare non impostato o DB_TRUST_CERT=0 per verificare il certificato SSL.
    trust_cert = env_bool("DB_TRUST_CERT", False)
    extra_params = f"TrustServerCertificate={'yes' if trust_cert else 'no'};"
    db_encrypt = env("DB_ENCRYPT", "").strip()
    if db_encrypt:
        extra_params += f"Encrypt={'yes' if env_bool('DB_ENCRYPT', True) else 'no'};"
    if not db_user:
        extra_params += "Trusted_Connection=yes;"
    extra_params += f"APP={nome_applicazione_db()};"
    # Timeout query in secondi (0 = illimitato, default pyodbc). Senza, una connessione
    # caduta o un lock appeso bloccano il processo per sempre: il launcher del qcluster
    # lo imposta, cosi' il cluster va in errore e riparte invece di restare appeso.
    # Il sito (config/wsgi.py imposta HUB_PROCESS_ROLE=web) ha default 200 s, sotto il
    # requestTimeout di IIS (4 minuti): una query appesa non tiene occupato un thread di
    # Waitress dopo che IIS ha gia' chiuso la risposta. Comandi e shell restano a 0.
    default_query_timeout = "200" if env("HUB_PROCESS_ROLE", "") == "web" else "0"
    try:
        query_timeout = max(0, int(env("DB_QUERY_TIMEOUT", default_query_timeout) or 0))
    except ValueError:
        query_timeout = 0
    # Connessioni persistenti: senza, ogni richiesta apre e chiude una connessione ODBC con
    # autenticazione Windows (decine di ms a pagina). 0 = comportamento precedente.
    try:
        conn_max_age = max(0, int(env("DB_CONN_MAX_AGE", "60") or 0))
    except ValueError:
        conn_max_age = 60

    # Apertura connessione (mssql-django: OPTIONS connection_timeout/connection_retries/
    # connection_retry_backoff_time). I default della libreria (timeout del driver, 5
    # tentativi a 5 s su errori transitori) con SQL Server giù tenevano un thread di
    # Waitress fermo per oltre mezzo minuto a richiesta: login entro 5 s, un solo
    # nuovo tentativo dopo 2 s. Sovrascrivibili da .env.
    def _int_env(nome: str, predefinito: int) -> int:
        try:
            return max(0, int(env(nome, str(predefinito)) or predefinito))
        except ValueError:
            return predefinito

    return {
        "ENGINE": "mssql",
        "NAME": env("DB_NAME", ""),
        "HOST": env("DB_HOST", ""),
        "USER": db_user,
        "PASSWORD": db_password,
        "CONN_MAX_AGE": conn_max_age,
        "CONN_HEALTH_CHECKS": conn_max_age > 0,   # scarta una connessione caduta invece di fallire la richiesta
        "OPTIONS": {
            "driver": driver,
            "extra_params": extra_params,
            "query_timeout": query_timeout,
            "connection_timeout": _int_env("DB_CONNECTION_TIMEOUT", 5),
            "connection_retries": _int_env("DB_CONNECTION_RETRIES", 1),
            "connection_retry_backoff_time": _int_env("DB_CONNECTION_RETRY_BACKOFF", 2),
        },
    }


def build_database_from_env(default_engine: str = "sqlite") -> dict:
    engine = env("DB_ENGINE", default_engine).strip().lower()
    if engine in ("sqlserver", "mssql"):
        return build_sqlserver_database()
    return build_sqlite_database()


DATABASES = {"default": build_database_from_env("sqlite")}


def aggiungi_db_registro_log(databases: dict) -> dict:
    """Database a parte per il Registro accessi (``registro_log/router.py``).

    ``REGISTRO_LOG_DB_NAME`` = nome di un database sullo stesso server SQL del portale, con
    le stesse credenziali. Vuoto (default) = le tabelle restano nel database del portale.
    Solo con SQL Server: in sviluppo e nei test su SQLite si usa sempre il database unico.
    """
    import copy

    nome = env("REGISTRO_LOG_DB_NAME", "").strip()
    default = databases.get("default") or {}
    if nome and default.get("ENGINE") == "mssql":
        databases = dict(databases)
        databases["registro_log"] = {**copy.deepcopy(default), "NAME": nome}
    return databases


DATABASES = aggiungi_db_registro_log(DATABASES)
DATABASE_ROUTERS = ["registro_log.router.RegistroLogRouter"]
# Chiave dei sigilli dell'archivio del Registro accessi (HMAC-SHA256, sigilli v2). Solo nel
# config/.env del server, mai nel database né nei pacchetti: senza, i sigilli restano SHA-256 (v1).
REGISTRO_LOG_CHIAVE_SIGILLO = env("REGISTRO_LOG_CHIAVE_SIGILLO", "").strip()


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


LANGUAGE_CODE = "it-it"
TIME_ZONE = env("TIME_ZONE", "Europe/Rome")
USE_I18N = True
USE_TZ = True

# Formati data/ora italiani normalizzati: date pure "d-m-Y", datetime "d-m-Y H:i".
# I formati custom vivono in config/formats/it/formats.py e sovrascrivono i
# default Django per template ({{ x|date }} senza argomenti) e form.
FORMAT_MODULE_PATH = ["config.formats"]

STATIC_URL = "/static/"
STATIC_ROOT = Path(env("STATIC_ROOT", str(BASE_DIR / "staticfiles")))

MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))
MEDIA_URL = "/media/"
DEV_SERVE_STATIC_AND_MEDIA = False

# ── Backup automatico ────────────────────────────────────────────────────────
# BACKUP_DIR: directory radice dove vengono salvati i backup automatici.
# In produzione il wizard imposta: C:\PortaleNovicrom\shared\backups\<env>
# In dev il default è accanto a django_app/ → ../backups
BACKUP_DIR = Path(env("BACKUP_DIR", str(BASE_DIR.parent / "backups")))
# BACKUP_RETENTION: quanti backup mantenere (i più vecchi vengono eliminati)
BACKUP_RETENTION = int(env("BACKUP_RETENTION", "10") or "10")
# Cartella SEPARATA (altra share/ACL) per la copia del .env completo (audit M10). Vuota = non copiato.
BACKUP_ENV_DIR = env("BACKUP_ENV_DIR", "").strip()

# Motore di backup verificabile (core/backup, comando hub_backup). Vedi docs/dr/.
# BACKUP_TARGET: radice dei backup set (UNC in produzione, es. \\nas\hub-backup); sotto, una
# cartella per ambiente. Default locale, segnalato da hub_backup_doctor.
BACKUP_TARGET = env("BACKUP_TARGET", str(BACKUP_DIR.parent / "hub")).strip()
BACKUP_TARGET_SECONDARY = env("BACKUP_TARGET_SECONDARY", "").strip()
# Staging locale: SQL Server scrive qui (il servizio potrebbe non accedere alla share), poi copia verificata.
BACKUP_STAGING_DIR = env("BACKUP_STAGING_DIR", r"C:\PortaleNovicrom\shared\backup-staging").strip()
BACKUP_SQL_TIMEOUT_S = int(env("BACKUP_SQL_TIMEOUT_S", "3600") or "3600")
# Compressione dei backup SQL: auto = attiva se l'istanza non è Express; on = sempre (errore su Express); off.
BACKUP_COMPRESSION = env("BACKUP_COMPRESSION", "auto").strip().lower()
BACKUP_LOG_WINDOW = env("BACKUP_LOG_WINDOW", "07-21").strip()   # ore in cui gira il backup del log
BACKUP_KEEP_DAILY = int(env("BACKUP_KEEP_DAILY", "14") or "14")
BACKUP_KEEP_WEEKLY = int(env("BACKUP_KEEP_WEEKLY", "8") or "8")
BACKUP_KEEP_MONTHLY = int(env("BACKUP_KEEP_MONTHLY", "12") or "12")
BACKUP_KEEP_LOG_DAYS = int(env("BACKUP_KEEP_LOG_DAYS", "14") or "14")
# Altri DB della stessa istanza da includere (es. DLM,CNGAUGE quando saranno sulla nuova istanza):
# FULL/LOG/verifica/manifest come l'HUB, recovery model mai cambiato dal motore.
BACKUP_EXTRA_DATABASES = env_list("BACKUP_EXTRA_DATABASES", [])
# Ripristino del DB dall'applicazione (Hub → Database): disattivato (decisione 16/10/2026).
# L'app non deve sovrascrivere il DB a cui è connessa: si usa il tool di ripristino (restore-host.ps1).
HUB_TOOLS_DB_RESTORE_ENABLED = env_bool("HUB_TOOLS_DB_RESTORE_ENABLED", False)
# Prova di ripristino (hub_restore_drill): CHECKDB sulla copia, full = controllo logico completo (default:
# gira sulla copia, costo zero sul DB vivo) | physical = solo PHYSICAL_ONLY; tolleranza sui conteggi,
# campioni decifrati.
BACKUP_DRILL_CHECKDB_MODE = env("BACKUP_DRILL_CHECKDB_MODE", "full").strip().lower()
BACKUP_DRILL_ROW_TOLERANCE_PCT = float(env("BACKUP_DRILL_ROW_TOLERANCE_PCT", "5") or "5")
BACKUP_DRILL_DECRYPT_SAMPLES = int(env("BACKUP_DRILL_DECRYPT_SAMPLES", "5") or "5")
# True = backup_portale usa il percorso storico (copia in BACKUP_DIR senza verifica): solo emergenza.
BACKUP_LEGACY_MODE = env_bool("BACKUP_LEGACY_MODE", False)
# Tabelle di cui contare le righe nel manifest (confronto nella prova di ripristino).
BACKUP_DRILL_TABLES = env_list(
    "BACKUP_DRILL_TABLES",
    ["utenti", "anagrafica_dipendenti", "assets_asset", "tickets_ticket", "anagrafica_visitamedica"],
)
# Nome ambiente nei percorsi dei backup (prod/test); vuoto = dedotto dal modulo settings.
BACKUP_ENV_NAME = env("BACKUP_ENV_NAME", "").strip().lower()
# Terza copia fuori sede immutabile (hub_backup --type offsite). Tutto spento finché BACKEND è vuoto.
# BACKEND: "" | azure | unc (s3 non incluso). URL: contenitore Azure (https://<account>.blob.core.windows.net/<contenitore>)
# oppure cartella/share per unc. CREDENTIAL_REF è un RIFERIMENTO, mai il segreto: thumbprint:<impronta del
# certificato in LocalMachine\My> | cert-file:<percorso> | env:<NOME variabile con il token SAS> | vuoto.
BACKUP_OFFSITE_BACKEND = env("BACKUP_OFFSITE_BACKEND", "").strip().lower()
BACKUP_OFFSITE_URL = env("BACKUP_OFFSITE_URL", "").strip()
BACKUP_OFFSITE_CREDENTIAL_REF = env("BACKUP_OFFSITE_CREDENTIAL_REF", "").strip()
BACKUP_OFFSITE_TENANT_ID = env("BACKUP_OFFSITE_TENANT_ID", "").strip()     # app Entra della copia fuori sede
BACKUP_OFFSITE_CLIENT_ID = env("BACKUP_OFFSITE_CLIENT_ID", "").strip()
# unlocked = blocco di prova (il primo mese), locked = definitivo: nessuno può più accorciarlo.
BACKUP_OFFSITE_LOCK_MODE = env("BACKUP_OFFSITE_LOCK_MODE", "unlocked").strip().lower()
BACKUP_OFFSITE_KEEP_WEEKLY = int(env("BACKUP_OFFSITE_KEEP_WEEKLY", "8") or "8")
BACKUP_OFFSITE_KEEP_MONTHLY = int(env("BACKUP_OFFSITE_KEEP_MONTHLY", "12") or "12")
BACKUP_OFFSITE_BLOCK_MB = int(env("BACKUP_OFFSITE_BLOCK_MB", "16") or "16")
BACKUP_OFFSITE_VERIFY_SAMPLE = env("BACKUP_OFFSITE_VERIFY_SAMPLE", "monthly").strip().lower()   # monthly|always|off
BACKUP_OFFSITE_MAX_HOURS = float(env("BACKUP_OFFSITE_MAX_HOURS", "6") or "6")
BACKUP_OFFSITE_SIZE_ALERT_PCT = float(env("BACKUP_OFFSITE_SIZE_ALERT_PCT", "50") or "50")
# Cifratura lato client AES-256-GCM: 32 byte in base64. Vive nel .env, quindi entra nel Recovery Kit:
# senza questa chiave i set fuori sede non si aprono. Vuota = i file salgono come sono sul NAS.
BACKUP_OFFSITE_ENCRYPTION_KEY = env("BACKUP_OFFSITE_ENCRYPTION_KEY", "").strip()
# Nomi del portale (decisione 16/10/2026): canonico pubblico + alternativi interni.
HUB_PUBLIC_HOSTNAME = env("HUB_PUBLIC_HOSTNAME", "").strip().lower()
HUB_ALT_HOSTNAMES = [h.lower() for h in env_list("HUB_ALT_HOSTNAMES", [])]

# Immagini timbri/firme: cartella privata, MAI servita dal web server.
# Il web server (IIS/nginx) non deve avere accesso a questa directory.
TIMBRI_PRIVATE_ROOT = Path(env("TIMBRI_PRIVATE_ROOT", str(BASE_DIR / "media_private")))
# Allegati ticket: storage privato con fallback compatibile sui file legacy in MEDIA_ROOT.
TICKETS_PRIVATE_ROOT = Path(env("TICKETS_PRIVATE_ROOT", str(BASE_DIR / "media_private")))
# Dal QR pubblico dell'asset (senza login) si possono allegare foto/PDF ai ticket
# aperti della macchina; i file nascono "da validare". False = interruttore di
# emergenza: la landing torna in sola lettura.
# Le scadenze amministrative nuove nascono nei piani di manutenzione, non nel vecchio registro.
ASSETS_SCADENZE_NEI_PIANI = env_bool("ASSETS_SCADENZE_NEI_PIANI", True)
# Ordini di lavoro: non se ne creano piu' (ticket per le straordinarie, scadenze per il resto).
# True riaccende creazione e modifica, solo per emergenza.
ASSETS_ODL_CREAZIONE = env_bool("ASSETS_ODL_CREAZIONE", False)
ASSETS_QR_PUBLIC_TICKET_UPLOAD = env_bool("ASSETS_QR_PUBLIC_TICKET_UPLOAD", True)
# Allegati asset sensibili: storage privato con fallback compatibile sui file legacy in MEDIA_ROOT.
ASSETS_PRIVATE_ROOT = Path(env("ASSETS_PRIVATE_ROOT", str(BASE_DIR / "media_private")))
# Allegati Diario Preposto (segnalazioni di sicurezza): storage privato con
# fallback compatibile sui file legacy in MEDIA_ROOT.
DIARIO_PREPOSTO_PRIVATE_ROOT = Path(env("DIARIO_PREPOSTO_PRIVATE_ROOT", str(BASE_DIR / "media_private")))
# Documenti dipendente (consegne DPI archiviate, referti visite mediche, contratti).
# Storage privato, mai esposto da IIS: accessibile solo via view protetta con ACL.
ANAGRAFICA_PRIVATE_ROOT = Path(env("ANAGRAFICA_PRIVATE_ROOT", str(BASE_DIR / "media_private")))
# Bacheca "Documenti & Collegamenti": documenti caricati (modulistica, SGI, organigramma).
# Storage privato cifrato FUORI webroot, servito SOLO da dashboard:hub_link_download (ACL + audit).
# Default persistente (fuori da `current`) come GESTIONE_SPECIFICHE_PRIVATE_ROOT: sopravvive ai deploy.
HUB_BACHECA_PRIVATE_ROOT = Path(env("HUB_BACHECA_PRIVATE_ROOT", str(MEDIA_ROOT.parent / "media_private")))
# Allegati di modulo un tempo serviti da /media/ (notizie, rentri, suggestion corner):
# storage privato cifrato, download solo da view protette (core/private_attachments.py).
PRIVATE_ATTACHMENTS_ROOT = Path(env("PRIVATE_ATTACHMENTS_ROOT", str(MEDIA_ROOT.parent / "media_private")))
# Assistente AI: vettori dei brani (vettori_<modello>.npz) e indice RAG (indice_rag.bin) nella stessa area
# persistente: con MEDIA_ROOT=C:\PortaleNovicrom\<env>\media -> C:\PortaleNovicrom\<env>\media_private\rag,
# fuori da `current`, così un deploy non li cancella. Al primo avvio i file trovati in BASE_DIR\media_private\rag
# (vecchio percorso dentro la release) si copiano qui (ai_assistant/vettori_file.recupera_vecchia_cartella).
OLLAMA_RAG_STORE_DIR = MEDIA_ROOT.parent / "media_private" / "rag"
OLLAMA_EMBED_STORE_DIR = OLLAMA_EMBED_STORE_DIR or str(OLLAMA_RAG_STORE_DIR)
OLLAMA_RAG_INDEX_FILE = OLLAMA_RAG_INDEX_FILE or str(OLLAMA_RAG_STORE_DIR / "indice_rag.bin")
# Allegati specifiche tecniche (gestione_specifiche): storage privato cifrato,
# mai esposto da IIS; accessibile solo via view protetta con ACL.
# Default derivato da MEDIA_ROOT (persistente, fuori da `current`) e NON da BASE_DIR: gli allegati
# devono SOPRAVVIVERE ai deploy. Con MEDIA_ROOT=C:\PortaleNovicrom\<env>\media -> media_private e'
# C:\PortaleNovicrom\<env>\media_private (stessa area persistente degli altri storage). In dev
# (MEDIA_ROOT=BASE_DIR\media) resta BASE_DIR\media_private, invariato.
GESTIONE_SPECIFICHE_PRIVATE_ROOT = Path(
    env("GESTIONE_SPECIFICHE_PRIVATE_ROOT", str(MEDIA_ROOT.parent / "media_private"))
)
# PDF delle schede di sicurezza (schede_sicurezza): storage privato cifrato, mai esposto
# da IIS; accessibile solo via view protetta con ACL. Default persistente (fuori da
# `current`), stesso pattern di GESTIONE_SPECIFICHE_PRIVATE_ROOT: sopravvive ai deploy.
SCHEDE_SICUREZZA_PRIVATE_ROOT = Path(
    env("SCHEDE_SICUREZZA_PRIVATE_ROOT", str(MEDIA_ROOT.parent / "media_private"))
)
# Tesseract OCR — lettura dei referti di sorveglianza sanitaria scansionati.
# È l'unica dipendenza BINARIA di sistema del portale: sta fuori dal venv, fuori dal
# pacchetto di rilascio, e va installata sul server (con il pacchetto lingua `ita`).
# Vuoto = si cerca `tesseract` nel PATH. Se manca, l'acquisizione dei referti non
# rompe nulla: archivia il file e lo manda in revisione dicendo perché.
TESSERACT_CMD = env("TESSERACT_CMD", "")
# Cartella dei dati lingua. Serve solo alle copie PORTABLE di Tesseract (quelle
# affiancate all'eseguibile, senza installer): un Tesseract installato la trova da
# sé. Vuoto = si lascia decidere a Tesseract.
TESSDATA_PREFIX = env("TESSDATA_PREFIX", "")
# Cartella dei report CMM (CALYPSO, PDF) per l'andamento delle quote in Controllo dimensionale:
# <radice>\<P/N>\<OP>\<fase>_<OP>_<Z..>_<S/N>.pdf. Il portale la legge soltanto. Vuota = funzione spenta.
PRODUZIONE_REPORT_CMM_ROOT = env("PRODUZIONE_REPORT_CMM_ROOT", r"\\novisrv\Area Controllo\Collaudo")
# Minuti di lettura per ogni giro pianificato (il resto al giro dopo).
PRODUZIONE_REPORT_CMM_MINUTI = int(env("PRODUZIONE_REPORT_CMM_MINUTI", "15") or "15")
# Archivio delle SMO cartacee (MOD.003 scansionati): <radice>\<P/N>\SMO\*.pdf e <radice>\<P/N>\<P/N>_SMO.tif.
# Il portale la legge soltanto (pulsante in Impostazioni SMO). Vuota = funzione spenta.
SMO_ARCHIVIO_CARTACEO_ROOT = env("SMO_ARCHIVIO_CARTACEO_ROOT", r"\\novisrv\Area Produzione\DISEGNI")
# Modello di visione (sul server Ollama interno OLLAMA_BASE_URL) che propone la trascrizione delle SMO
# cartacee scritte a mano: le scansioni non escono dall'azienda. Vuoto = lettura con l'AI spenta.
SMO_AI_MODELLO_VISIONE = env("SMO_AI_MODELLO_VISIONE", "qwen3-vl:8b-instruct")
# Disegni ballonati per la scheda «Disegno» (anteprima) di Analisi quote: <radice>\<P/N>\...BALLON...\*.pdf.
# Il portale la legge soltanto. Di solito è la stessa cartella dell'archivio SMO. Vuota = scheda spenta.
PRODUZIONE_DISEGNI_ROOT = env("PRODUZIONE_DISEGNI_ROOT", SMO_ARCHIVIO_CARTACEO_ROOT)
# Reti del lettore dedicato dei ballon (*.onnx): cartella interna, mai nel repository (addestrate sui disegni).
# Vuota o non raggiungibile = restano solo i ballon letti uguali due volte dall'AI.
PRODUZIONE_BALLON_LETTORE_DIR = env("PRODUZIONE_BALLON_LETTORE_DIR", r"\\diskstation\IT\AI-ballon\portale")
# Prova a confronto della lettura (n.45-47, comando ``confronto_lettura_smo``): al massimo 20 SMO già trascritte
# lette anche da Claude Sonnet 5.5. Le scansioni ESCONO dall'azienda: spenta di default, si accende solo con l'ok
# aziendale. La chiave sta solo nel .env del server, mai nel codice.
SMO_CONFRONTO_AI_ATTIVO = env_bool("SMO_CONFRONTO_AI_ATTIVO", False)
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
# Radici UNC CONSENTITE per gli allegati "collegati" (modalità share = single source of
# truth: il PDF resta sul master aziendale, il portale lo serve on-demand). La view di
# download serve SOLO file dentro queste radici (allowlist + anti-traversal). Più radici
# separate da ';'. Al portale serve solo LETTURA sulla share (least privilege).
GESTIONE_SPECIFICHE_SHARE_ROOTS = [
    p.strip() for p in str(
        env("GESTIONE_SPECIFICHE_SHARE_ROOTS", r"\\novisrv\Area Produzione\SPECIFICHE")
    ).split(";") if p.strip()
]
# Cartelle (per nome, a qualsiasi livello) da ESCLUDERE dal match-per-nome degli allegati:
# es. `_SUPERATO` contiene le revisioni superate, che NON vanno collegate a una specifica
# "in validità". Più nomi separati da ';'.
GESTIONE_SPECIFICHE_SHARE_EXCLUDE = [
    p.strip() for p in str(env("GESTIONE_SPECIFICHE_SHARE_EXCLUDE", "_SUPERATO")).split(";") if p.strip()
]

# Configurazione di processo dell'app gestione_specifiche (BUILD_SPEC §5).
# APPROVAZIONE_DOC_CN_MODE ∈ {mod133_approver, car_flow, rdd_dedicato} (decisione F0 #2).
GESTIONE_SPECIFICHE = {
    "APPROVAZIONE_DOC_CN_MODE": env("GESTIONE_SPECIFICHE_APPROVAZIONE_DOC_CN_MODE", "car_flow"),
    "VERIFICA_PERIODICA_MESI": int(env("GESTIONE_SPECIFICHE_VERIFICA_PERIODICA_MESI", "6")),
    "REMINDER_GIORNI": int(env("GESTIONE_SPECIFICHE_REMINDER_GIORNI", "7")),
    "ESCALATION_GIORNI": int(env("GESTIONE_SPECIFICHE_ESCALATION_GIORNI", "14")),
    # Owner-password (permessi) applicata ai PDF compositi protetti (no stampa/modifica).
    # SEGRETO runtime: valorizzare SOLO nel .env persistente (config\.env), unica per tutti i
    # documenti; il modulo pdf_compose.applica_protezione la riceve come parametro, non la legge.
    "PDF_OWNER_PASSWORD": env("GESTIONE_SPECIFICHE_PDF_OWNER_PASSWORD", ""),
}

# F6b-2: aggancio AUTOMATICO del deposito del composito controllato sulla share (all'upload e
# all'approvazione MOD.133, con "scambio" delle forme attesa<->approvato). Default OFF: le scritture
# sulla share avvengono solo se attivato esplicitamente in prod, e comunque richiedono la Modifica
# share per l'app-pool + GESTIONE_SPECIFICHE_PDF_OWNER_PASSWORD.
# Gestione Carichi Macchina: profili di pesi ALTERNATIVI (freq/recency/carico, somma 1.0)
# per lo scoring del suggerimento macchina (`previsioni.prevedi_macchina`), applicati per
# CATEGORIA della macchina candidata (chiavi = `Macchina.CATEGORIA_CHOICES`, es. "torni",
# "5_axis") sopra il default `PESI_SUGGERIMENTO_DEFAULT`. Vuoto di default (nessun impatto,
# retro-compatibile); da valorizzare in un settings file di ambiente se un reparto ha un
# criterio di priorità diverso (es. i torni molto richiesti privilegiano il carico libero).
GCM_PESI_PER_CATEGORIA: dict[str, dict[str, float]] = {}

GESTIONE_SPECIFICHE_COMPOSITO_AUTO = env_bool("GESTIONE_SPECIFICHE_COMPOSITO_AUTO", False)
# Profondità cartelle proposte per la destinazione del composito: 1=solo cartelle cliente,
# 2=cliente + sotto-cartelle (default), 3=due livelli di sotto-cartelle. Il camminamento della
# share è cache-ato per GESTIONE_SPECIFICHE_SHARE_CACHE_TTL secondi (default 600).
GESTIONE_SPECIFICHE_SHARE_MAX_DEPTH = int(env("GESTIONE_SPECIFICHE_SHARE_MAX_DEPTH", "2") or "2")
GESTIONE_SPECIFICHE_SHARE_CACHE_TTL = int(env("GESTIONE_SPECIFICHE_SHARE_CACHE_TTL", "600") or "600")
# Allegati KICK-OFF/Task e documenti VRF (dati commerciali: client_name, part_number,
# matrice rischi): storage privato fuori webroot, servito solo da view protette.
TASKS_PRIVATE_ROOT = Path(env("TASKS_PRIVATE_ROOT", str(BASE_DIR / "media_private")))

# Chiave AES-256 Fernet per cifratura at rest dei file privati.
# Generare con: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Se vuota: nessuna cifratura (sviluppo). In produzione DEVE essere impostata.
DOCUMENT_ENCRYPTION_KEY = env("DOCUMENT_ENCRYPTION_KEY", "")
# Audit M12: chiavi precedenti (separate da virgola) ancora valide in lettura durante la rotazione.
DOCUMENT_ENCRYPTION_OLD_KEYS = env_list("DOCUMENT_ENCRYPTION_OLD_KEYS", [])

# Formazione › «Attestati da cartella»: cartelle che si possono leggere (separate da virgola).
# Vuoto = qualsiasi percorso di rete UNC (doppia barra rovescia, server, condivisione), mai un disco locale.
ATTESTATI_CARTELLE_CONSENTITE = env_list("ATTESTATI_CARTELLE_CONSENTITE", [])

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

Q_CLUSTER = {
    "name": "novicrom_hub",
    # Audit S5: 2 worker con job Graph/SMTP/AI lunghi accodavano tutto il resto.
    "workers": max(1, int(env("Q_CLUSTER_WORKERS", "3") or 3)),
    "timeout": 120,
    # «retry» vale per TUTTI i lavori: un lavoro preso da un worker e non ancora finito dopo tanti secondi viene
    # ridato a un altro worker. Era 180: un lavoro più lungo (lettura AI delle SMO, 15 minuti) ripartiva due volte
    # e la coda si fermava (n.48, 10/12/2026). 1000 s copre i lavori fino a ~16 minuti (SMO 900, SOC 600, …);
    # quelli più lunghi (q_options timeout 3600-5700: brief AI notturno, manutenzione DB e server, video e-learning)
    # oltre i 1000 s possono ancora essere ridati a un altro worker. Va tenuto maggiore della «timeout» qui sopra.
    "retry": 1000,
    # Storico dei lavori riusciti per funzione (30 ciascuna). Con 250 in tutto, a ogni lavoro finito django-q
    # bloccava e rileggeva tutti i 250 risultati (111.881 volte in 7 giorni, misura prod 10/12/2026) e i lavori
    # frequenti cancellavano lo storico di quelli giornalieri. Ora blocca solo le righe della stessa funzione.
    "save_limit": 30,
    "save_limit_per": "func",
    "max_attempts": 3,
    "orm": "default",
    "broker_class": "automazioni.broker.FlowBroker",
    "catch_up": False,
}

CSRF_FAILURE_VIEW = "core.views.csrf_failure"

# DRF (API del SOC): default espliciti. Senza, DRF usa AllowAny + Basic auth:
# la protezione resterebbe affidata solo all'ACLMiddleware. Le view dichiarano
# comunque i propri permission_classes; Basic auth non serve a nessun client.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard_hub_preview"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_AGE = max(300, SESSION_IDLE_TIMEOUT_SECONDS) if SESSION_IDLE_TIMEOUT_SECONDS > 0 else 1209600

# IP dei reverse proxy fidati. Solo se REMOTE_ADDR è in questo set, X-Forwarded-For viene accettato.
# Esempio: TRUSTED_PROXY_IPS = {"127.0.0.1", "192.0.2.10"}
TRUSTED_PROXY_IPS: set[str] = set(env_list("TRUSTED_PROXY_IPS", []))

# SEC (audit A5): host/IP da cui arriva traffico Internet anche se l'IP sembra di LAN
# (connettore Entra Application Proxy, reverse proxy). Con la policy 2FA «solo da
# rete esterna» queste richieste sono sempre trattate come esterne.
TWOFA_EXTERNAL_HOSTS: list[str] = env_list("TWOFA_EXTERNAL_HOSTS", ["*.msappproxy.net"])
TWOFA_EXTERNAL_PROXY_IPS: set[str] = set(env_list("TWOFA_EXTERNAL_PROXY_IPS", []))

# SEC (audit M7): host che le azioni http_request delle automazioni possono chiamare
# anche se risolvono su una rete privata (servizi interni noti). Accetta «*.dominio».
AUTOMATION_HTTP_ALLOWED_HOSTS: list[str] = env_list("AUTOMATION_HTTP_ALLOWED_HOSTS", [])
# Host pubblici ammessi oltre ai servizi Microsoft di default (automazioni.services.http_external_hosts).
AUTOMATION_HTTP_EXTERNAL_HOSTS: list[str] = env_list("AUTOMATION_HTTP_EXTERNAL_HOSTS", [])

# Audit B6: 1 = includi il token della richiesta nel payload dei flussi Teams
# (solo se un flusso Power Automate esistente lo usa davvero).
APPROVAL_TEAMS_INCLUDE_TOKEN = env_bool("APPROVAL_TEAMS_INCLUDE_TOKEN", False)

# Prefissi URL esenti da autenticazione e timeout di sessione (usati da entrambi i middleware).
MIDDLEWARE_EXEMPT_PREFIXES = (
    "/health",
    "/healthz",
    "/readyz",
    "/version",
    "/check",
    "/login",
    "/logout",
    "/cambia-password",
    "/static/",
    "/media/",
    "/admin/",
    "/favicon",
    "/setup/",
    "/admin-portale/hub/",
    "/assets/qr/pub/",          # landing QR pubblica (token opaco), sola lettura
    "/schede-sicurezza/s/",     # scheda SDS mobile via QR fisico, sola lettura, no login
    "/monitoring/report-problem/",
    "/admin-portale/automazioni/approvazione/",
    "/automazioni/approvazione/",  # token-based, no login required
    "/approval-actions/",          # token-based, Entra Application Proxy frontend
    "/2fa/",                       # 2FA verify/setup — gestiti internamente
    "/gestione-anomalie/mail-action/",  # token-based, no login required
    "/suggestion-corner/nuova/",  # form pubblico anonimo (§5), no login required
    # Chiosco della reception: il visitatore non ha un utente. Allowlist IP nella view
    # (CHIOSCO_ALLOWED_IPS, vuota = chiuso). Solo rete interna, MAI su Entra Application Proxy.
    "/chiosco/",
    # Richiesta di appuntamento degli esterni: form pubblico per scelta, spento finché
    # RECEPTION_RICHIESTE_PUBBLICHE non vale 1 (404). Email da confermare, limite per IP e
    # globale, campo trappola. Unica parte della reception pensata per Entra Application Proxy.
    "/richiesta-visita/",
    # Corso e-learning dal link aperto (chi non ha un utente del portale, es. l'officina):
    # token per corso che l'HR spegne/rigenera, slide in ordine, quiz con nome e cognome,
    # limite per IP e globale, campo trappola. Pensato anche per Entra Application Proxy.
    "/corso-aperto/",
    # Letture contatori dai collector (es. OPC UA delle CNC): token per collector +
    # allowlist IP nella view (ASSETS_METER_INGEST_ALLOWED_IPS). Solo rete interna,
    # MAI pubblicato su Entra Application Proxy (docs/ai/05_SECURITY_BOUNDARIES.md).
    "/api/assets/contatori/ingest/",
    # API dati in sola lettura per applicazioni (Power BI, Power Automate, gestionali):
    # token per applicazione con ambiti + allowlist IP nella view (DATI_API_ALLOWED_IPS).
    # Nessun dato personale nominativo. Solo rete interna, MAI pubblicata su Entra
    # Application Proxy (docs/ai/05_SECURITY_BOUNDARIES.md, dati_bi/api.py).
    "/api/v1/",
    # «Richiedi assistenza» anche dalla pagina di login: CSRF, solo LAN/VPN esclusi i connettori
    # Entra (ASSISTENZA_REMOTA_RETI e _PROXY_IPS, vuote = chiuso), limiti per IP e globale, stato
    # solo alla sessione che ha chiesto. 404 finché ASSISTENZA_REMOTA_ATTIVA non vale 1.
    "/assistenza-remota/richiesta/",
    # Script sul PC del dipendente e del tecnico: token monouso, solo POST HTTPS, stessa rete.
    "/assistenza-remota/client/",
)

# Assistenza remota (assistenza_remota/rete.py). Reti dei PC e della VPN (CIDR); IP di TUTTI i connettori
# Entra Application Proxy e del server del portale: con un elenco vuoto nessuna richiesta passa.
ASSISTENZA_REMOTA_ATTIVA = env_bool("ASSISTENZA_REMOTA_ATTIVA", False)
ASSISTENZA_REMOTA_RETI = env_list("ASSISTENZA_REMOTA_RETI", [])
ASSISTENZA_REMOTA_PROXY_IPS = env_list("ASSISTENZA_REMOTA_PROXY_IPS", [])
# Cartella degli inviti vista dal server, per la pulizia (la stessa scritta negli script).
ASSISTENZA_REMOTA_SHARE = env("ASSISTENZA_REMOTA_SHARE", "")
# Segreto: chi ha l'URL può scrivere nella chat dei tecnici. Solo nel .env, mai nei log.
ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL = env("ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL", "")

CHIOSCO_ALLOWED_IPS = env_list("CHIOSCO_ALLOWED_IPS", [])

# API dati (dati_bi): client IP (o reti CIDR) da cui le applicazioni possono leggere.
DATI_API_ALLOWED_IPS = env_list("DATI_API_ALLOWED_IPS", ["127.0.0.1", "::1"])

# API REST di Veeam Backup & Replication (security/services/veeam_api.py): solo letture,
# in uscita verso il server Veeam della rete interna. Utente dedicato di sola lettura.
VEEAM_API_URL = os.environ.get("VEEAM_API_URL", "").strip()
VEEAM_API_USERNAME = os.environ.get("VEEAM_API_USERNAME", "").strip()
VEEAM_API_PASSWORD = os.environ.get("VEEAM_API_PASSWORD", "")
VEEAM_API_VERSION = os.environ.get("VEEAM_API_VERSION", "").strip()
VEEAM_API_CA_BUNDLE = os.environ.get("VEEAM_API_CA_BUNDLE", "").strip()

# DHCP e DNS di Windows Server (assets/services/rete_windows.py): letti in locale con
# PowerShell (moduli RSAT DhcpServer/DnsServer), solo letture. Elenchi separati da virgole.
RETE_DHCP_SERVERS = os.environ.get("RETE_DHCP_SERVERS", "").strip()
RETE_DNS_SERVER = os.environ.get("RETE_DNS_SERVER", "").strip()
RETE_DNS_ZONES = os.environ.get("RETE_DNS_ZONES", "").strip()

# Contatori asset: ore dopo le quali una lettura e' "vecchia" (default una settimana)
# e client IP (o reti CIDR) da cui i collector possono inviare letture.
ASSETS_METER_STALE_HOURS = int(os.environ.get("ASSETS_METER_STALE_HOURS", "168") or 168)
ASSETS_METER_INGEST_ALLOWED_IPS = env_list("ASSETS_METER_INGEST_ALLOWED_IPS", ["127.0.0.1", "::1"])

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "core.accounts.backends.SQLServerLegacyBackend",
    "core.accounts.backends.LDAPBackend",
    "django.contrib.auth.backends.ModelBackend",
]

AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1
# SEC (audit A4): dietro IIS/HttpPlatformHandler REMOTE_ADDR è 127.0.0.1 per tutti.
# IP letto con la stessa regola di audit/rate limit (X-Forwarded-For solo da
# TRUSTED_PROXY_IPS) e lockout per coppia username+IP: cinque password sbagliate
# bloccano quell'account da quell'IP, non il login di tutto il portale.
AXES_CLIENT_IP_CALLABLE = "core.net.client_ip"
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "core/pages/lockout.html"
# Silenzia il messaggio INFO "AXES: BEGIN version ..." emesso a ogni boot/reload;
# non incide sulla protezione anti-brute-force né sui log di lockout/tentativi falliti.
AXES_VERBOSE = False


_default_log_dir = Path(tempfile.gettempdir()) / "briziohub_logs"
_configured_log_dir = os.environ.get("DJANGO_LOG_DIR")
_env_name = env("DJANGO_ENV", "").strip().lower()
_settings_module = env("DJANGO_SETTINGS_MODULE", "").strip().lower()
if not _configured_log_dir and (_env_name in {"prod", "production"} or _settings_module.endswith(".prod")):
    raise ImproperlyConfigured(
        "DJANGO_LOG_DIR deve essere configurato in produzione: il fallback su temp di sistema non e' consentito."
    )
LOG_DIR = Path(_configured_log_dir or str(_default_log_dir))
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Audit S6: Waitress e qcluster scrivevano lo stesso app.log; su Windows il file
# aperto da un processo impedisce all'altro la rotazione e il log cresceva senza
# limite. Un file per tipo di processo: app.log (web), qcluster.log, commands.log.
def _log_file_for_process() -> str:
    if not sys.argv or not str(sys.argv[0]).lower().endswith("manage.py"):
        return "app.log"  # Waitress (python -m waitress) e WSGI
    argv = [str(a).lower() for a in sys.argv[1:2]]
    if "qcluster" in argv:
        return "qcluster.log"
    if "runserver" in argv or "runserver_plus" in argv:
        return "app.log"
    return "commands.log"


LOG_FILE_NAME = _log_file_for_process()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        }
    },
    # GDPR 21/10/2026: codici fiscali e IBAN mascherati in ogni log (core/log_redaction.py).
    "filters": {
        "dati_personali": {"()": "core.log_redaction.MascheraDatiPersonali"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
            "filters": ["dati_personali"],
        },
        "file": {
            "class": "core.logging_handlers.SafeTimedRotatingFileHandler",
            "filename": str(LOG_DIR / LOG_FILE_NAME),
            "formatter": "standard",
            "filters": ["dati_personali"],
            "encoding": "utf-8",
            "when": "midnight",
            "backupCount": 5,
        },
        "sql_file": {
            "class": "core.logging_handlers.SafeTimedRotatingFileHandler",
            "filename": str(LOG_DIR / "sql.log"),
            "formatter": "standard",
            "filters": ["dati_personali"],
            "encoding": "utf-8",
            "when": "midnight",
            "backupCount": SQL_LOG_BACKUP_COUNT,
        },
    },
    "loggers": {
        "django.db.backends": {
            "handlers": ["sql_file"],
            "level": SQL_LOG_LEVEL if SQL_LOG_ENABLED else "WARNING",
            "propagate": False,
        },
    },
    "root": {
        "handlers": ["console", "file"],
        "level": "INFO",
    },
}
