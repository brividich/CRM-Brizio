import os

from .base import *  # noqa: F403,F401
from .base import BASE_DIR, default_dev_allowed_hosts


_TEST_DB_DIR = BASE_DIR / ".tmp_tests"
_TEST_DB_DIR.mkdir(parents=True, exist_ok=True)

SECRET_KEY = "test-key"

DEBUG = False
MONITORING_ENVIRONMENT = "test"
# nei test la richiesta lenta si scrive subito (in produzione va in coda: monitoring/coda_lente.py)
MONITORING_SLOW_REQUEST_IN_BACKGROUND = False
ALLOWED_HOSTS = default_dev_allowed_hosts()
SETUP_WIZARD_REQUIRED = False
SECURE_SSL_REDIRECT = False
SECURE_CROSS_ORIGIN_OPENER_POLICY = None
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]

# Il profilo test deve ignorare sempre DB_ENGINE del file .env:
# la suite locale/CI usa SQLite in modo esplicito e ripetibile.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        # Il release guard fa girare piu' controlli insieme, ognuno sulla sua copia del DB.
        "NAME": _TEST_DB_DIR / (os.environ.get("PN_TEST_RUNTIME_DB") or "runtime.sqlite3"),
        "TEST": {
            "NAME": _TEST_DB_DIR / f"suite_{os.getpid()}.sqlite3",
        },
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "novicrom-test-cache",
    }
}

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# Impostazioni SOC sempre lette dal DB: la copia in memoria sopravviverebbe al rollback fra un test e l'altro.
SECURITY_SETTINGS_CACHE_SECONDS = 0
# Assistente AI: niente thread in background nei test (indice ricostruito in modo
# sincrono, nessun preriscaldamento verso Ollama all'apertura della pagina).
OLLAMA_RAG_BACKGROUND_REBUILD = False
# Il controllo della risposta farebbe una seconda chiamata al modello finto: lo accende il test che lo prova.
OLLAMA_VERIFICA_RISPOSTA = False
OLLAMA_RAG_INDEX_FILE_ENABLED = False
OLLAMA_RAG_FIRMA_CACHE_SECONDS = 0
AI_PREWARM_ON_PAGE_OPEN = False
# Vettori dell'assistente nella cache (in memoria) come prima: i test del file li attivano da sé.
OLLAMA_EMBED_STORE = "cache"
HOME_KPI_CACHE_SECONDS = 0
SOC_STATISTICHE_CACHE_SECONDS = 0
ASSETS_SOGLIA_RITARDO_CACHE_SECONDS = 0
# I test storici degli OdL ne creano dal modulo; tests_odl_dismissione prova il portale vero (False).
ASSETS_ODL_CREAZIONE = True
# Idem per il registro delle scadenze amministrative: tests_scadenze_in_piani prova True.
ASSETS_SCADENZE_NEI_PIANI = False
HOME_MIE_ATTIVITA_DIFFERITA = False
HOME_BACHECA_CACHE_SECONDS = 0
ANAGRAFICA_CRUSCOTTO_CACHE_SECONDS = 0
GLOBAL_SEARCH_ACL_CACHE_SECONDS = 0
AI_PERMESSI_DOCUMENTI_CACHE_SECONDS = 0
# Brief generato nella richiesta (niente thread nei test): i test del background lo attivano da sé.
OLLAMA_DAILY_BRIEF_ASYNC = False
ACL_BINDINGS_CACHE_SECONDS = 0
# Ricerca: i thread non vedono i dati del TestCase (transazione aperta); niente risposte riusate fra test.
GLOBAL_SEARCH_PARALLEL = False
GLOBAL_SEARCH_RESULT_CACHE_SECONDS = 0
REPORT_RICERCA_CACHE_SECONDS = 0
GLOBAL_SEARCH_DOCUMENTI_CACHE_SECONDS = 0
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Bare Django discovery starts from the caller's current directory. In this
# repo, tests live under django_app/ while commands are commonly launched from
# the repo root, so the release baseline is declared explicitly.
TEST_RUNNER = "config.test_runner.NovicromDiscoverRunner"
DEFAULT_TEST_LABELS = ("core", "tasks", "attrezzature")
# Le fixture inseriscono persone senza matricola: nei test sono dipendenti, salvo
# i test dei collaboratori esterni che riaccendono il criterio con override_settings.
ANAGRAFICA_ESTERNI_SENZA_MATRICOLA = False

# Calendario unico (core.calendario_it): niente cache in memoria nei test, ogni test ha i suoi dati.
CALENDARIO_CACHE_SECONDI = 0
OLLAMA_EMBED_BREAKER_FAILURES = 0  # nei test ogni caso decide da sé se gli embeddings rispondono
