from __future__ import annotations

from anomalie.avvisi import invia_notifica as _invia_notifica
from anomalie.codice import codice_anomalia
from anomalie.guida import con_guida
from anomalie.segnalato_service import AVANZAMENTO_RISPOSTA_CLIENTE, AVANZAMENTO_RISPOSTA_TERZISTA, STATI_RISPOSTA
import json
import logging
import mimetypes
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, connections, transaction
from django.http import FileResponse, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import redirect, render
from django.urls import NoReverseMatch, reverse
from django.conf import settings
from django.utils import timezone as dj_tz
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_POST
from config.env_config import get_first_env_value, update_env_file_values
from core.csv_export import CSV_CONTENT_TYPE, bom_first, safe_csv_writer
from core.acl import user_can_modulo_action
from core.acl_v2 import request_has_permission_code
from core.audit import log_action
from core.net import client_ip as _client_ip
from core.upload_mime import (
    UploadMimeValidationError,
    safe_filename,
    validate_extension_and_mime,
)
from core.legacy_models import AnagraficaDipendente, Ruolo, UtenteLegacy
from core.legacy_utils import get_legacy_user, is_legacy_admin, legacy_table_columns, sync_django_user_from_legacy
from core.models import AuditLog, Profile
from core.operational_roles import (
    get_active_roles,
    get_anagrafica_ids_for_role,
    get_role_ids_for_user,
    get_roster_by_role,
)

from .models import (
    AnomalieAccessLevel,
    AnomalieLegacyRoleAccessRule,
    AnomalieListScope,
    AnomalieRoleAccessRule,
    AnomalieRoleType,
    AnomalieUserAccessRule,
)
from core import naming
from core.upload_limits import DOCUMENT_MAX_BYTES, DOCUMENT_MAX_MB


logger = logging.getLogger(__name__)
User = get_user_model()


# Nome fisico della colonna chiave dell'ordine di produzione in `ordini_produzione`.
# Storicamente "sharepoint_item_id" (id dell'item SharePoint durante il porting),
# oggi e' semplicemente l'id univoco dell'OP — SharePoint non c'entra piu'. Il
# nome fisico resta invariato in DB (la tabella e' ricreata da un processo
# esterno), ma nel codice ci si riferisce ad esso tramite questo alias neutro,
# cosi' il nome "storico" compare in un solo punto.
OP_ITEM_ID_COL = "sharepoint_item_id"


ANOMALIE_LIST_KEYS = (
    "capi_reparto",
    "capi_commessa",
    "causali_doc",
    "stati_superficie",
    "avanzamenti",
    "autorizzati_modifica",
    "conferma_aggiornamenti",
    "rdc_segnalazione",
    "escalation_supervisori",
    "azioni_effettuate",
    "referenti_rdc",
    "avanzamenti_qualita",
    "fasi_controllo",
    "messaggi_rapidi",
)
ANOMALIE_LIST_DEFAULTS = {
    "capi_reparto": [],
    "capi_commessa": [],
    "causali_doc": ["OP", "OG"],
    "stati_superficie": ["Finito macchinato", "Con sovrametallo", "Finito trattato"],
    "avanzamenti": ["Accetto lo stato", "In attesa", "Finito trattato"],
    "autorizzati_modifica": [
        "Benedetta Bellucci",
        "Serena Giani",
        "Luca Bova",
        "Simone Smarrella",
        "Sara Gentile",
    ],
    # Email destinatarie fisse della mail di conferma aggiornamenti anomalie.
    "conferma_aggiornamenti": [],
    # Email dedicata alle anomalie da aprire RDC / segnalare a cliente
    # (riceve la mail solo quando l'aggiornamento contiene quei flag).
    "rdc_segnalazione": [],
    # Email supervisori del resoconto escalation "OP da controllare"
    # (anomalie ferme in "In attesa" oltre soglia ore).
    "escalation_supervisori": [],
    # Scelte del riquadro «Azione effettuata» (rilavorazione, scarto...): chi
    # contiene «rilavor» o «ripar» chiede la riverifica per chiudere.
    "azioni_effettuate": ["Rilavorato", "Riparato", "Scartato", "Reso al fornitore", "Accettato in deroga"],
    # Persone (nome o email) che seguono RDC e segnalazioni al cliente: in «In carico
    # a me» vedono gli OP con anomalie aperte da aprire RDC o da segnalare al cliente.
    "referenti_rdc": [],
    # «Avanzamento qualità» della decisione qualità (il vuoto = nessuno stato c'è
    # sempre); «In attesa chiarimenti» lo usa «Richiedi info aggiuntive».
    "avanzamenti_qualita": ["In attesa", "In attesa chiarimenti"],
    # Fasi proposte al controllore in «Fase del controllo» (si può sempre scrivere
    # a mano): insieme alle fasi già usate sull'OP e alle più usate in generale.
    "fasi_controllo": ["Accettazione materiale", "Controllo intermedio", "Controllo in partenza",
                       "Collaudo pre-trattamento", "Collaudo finale", "Visivo finale"],
    # Pulsanti della Conversazione e di «Rispondi dalla mail»: mettono il testo, non inviano.
    "messaggi_rapidi": ["Ci guardo oggi", "Rimisurato: stesso valore", "Serve una foto",
                        "Pezzo spostato", "Attendo risposta del cliente"],
}
ANOMALIE_NON_EMPTY_DEFAULT_KEYS = frozenset({"causali_doc", "stati_superficie", "avanzamenti", "azioni_effettuate",
                                             "avanzamenti_qualita"})
# SEC: liste di sola configurazione (email notifica/escalation, destinatari RDC,
# whitelist autorizzati alla modifica). Vanno esposte solo a chi gestisce la config,
# non a tutti gli utenti del modulo via il GET di api_anomalie_config_liste.
_ANOMALIE_SENSITIVE_LIST_KEYS = frozenset({
    "autorizzati_modifica", "conferma_aggiornamenti", "rdc_segnalazione", "escalation_supervisori",
    "referenti_rdc",
})
# Liste derivate dall'anagrafica: sola lettura, mai persistite nel file JSON.
ANOMALIE_DERIVED_LIST_KEYS = frozenset({"capi_reparto", "capi_commessa"})
# Chiave (non-lista) del file JSON che tiene la *sorgente* delle liste derivate:
# quali Ruoli Operativi le compongono e gli override per singola persona.
ANOMALIE_DERIVED_SOURCES_KEY = "derived_sources"
ANOMALIE_DERIVED_SOURCE_LABELS = {
    "capi_reparto": "Capi reparto (CAR)",
    "capi_commessa": "Capi commessa",
}
# I due ruoli di SISTEMA riusano le stesse sorgenti delle liste derivate:
# CAR <-> capi_reparto, Capocommessa <-> capi_commessa. Cosi' "chi e' CAR" e'
# definito in un solo punto (tab Configurazione) e il tab Permessi lo rispecchia.
ANOMALIE_SYSTEM_ROLE_DERIVED_KEY = {
    AnomalieRoleType.CAR: "capi_reparto",
    AnomalieRoleType.CAPO_COMMESSA: "capi_commessa",
}
# Chiave (non-lista) del file JSON: quali Ruoli Operativi mostrare nel tab
# Permessi. Vuota = tutti (nessuna rottura finche' non viene configurata).
ANOMALIE_PERMESSI_RUOLI_KEY = "permessi_ruoli_visibili"
ANOMALIE_ATTACHMENTS_DIR_DEFAULT = r"media\anomalie_allegati"
ALLEGATI_ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".webp",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".xlsm",
    ".csv",
    # Mail salvate (Outlook .msg, .eml): si scaricano sempre, mai aperte nel browser.
    ".msg",
    ".eml",
    # Video (es. il difetto ripreso col telefono).
    ".mp4",
}
ALLEGATI_MAX_FILE_SIZE = DOCUMENT_MAX_BYTES
# Allegati di «Risposta del cliente» e «Azione effettuata»: anche i testi.
# Mail e testi si scaricano sempre, mai aperti nel browser.
ESITI_SOLO_DOWNLOAD = {".msg", ".eml", ".txt"}
ESITI_ALLOWED_EXTENSIONS = ALLEGATI_ALLOWED_EXTENSIONS | ESITI_SOLO_DOWNLOAD
_ALLEGATI_FILE_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
ALLEGATI_SYNC_META_FILENAME = "__sync_meta__.json"
ALLEGATI_SYNC_PENDING = "pending"
ALLEGATI_SYNC_SYNCED = "synced"
ALLEGATI_SYNC_ERROR = "error"
ANOMALIE_SETTINGS_TABS = ("riepilogo", "config", "notifiche", "qualita", "permessi", "record", "log")
# Alias retrocompatibili: le vecchie URL ?tab=ruoli|accessi restano valide e
# vengono normalizzate nella view al nuovo tab "permessi" con sub corrispondente.
ANOMALIE_SETTINGS_TAB_ALIASES = {
    "ruoli": ("permessi", "ruoli"),
    "accessi": ("permessi", "accessi"),
}
ANOMALIE_PERMESSI_SUBTABS = ("ruoli", "accessi")
ANOMALIE_ACCESS_LEVEL_ORDER = {
    AnomalieAccessLevel.NONE: 0,
    AnomalieAccessLevel.READ_ALL: 1,
    AnomalieAccessLevel.EDIT_ASSIGNED: 2,
    AnomalieAccessLevel.EDIT_ALL: 3,
}
ANOMALIE_LIST_SCOPE_ORDER = {
    AnomalieListScope.OWN_ANOMALIE: 0,
    AnomalieListScope.ASSIGNED: 1,
    AnomalieListScope.ALL: 2,
}
SYSTEM_ANOMALIE_ROLE_DEFINITIONS = (
    (
        AnomalieRoleType.CAPO_COMMESSA,
        "Capocommessa",
        "Ruolo collegato al campo Capocommessa dell'OP.",
        10,
        AnomalieAccessLevel.EDIT_ASSIGNED,
    ),
    (
        AnomalieRoleType.CAR,
        "CAR / Incaricato",
        "Ruolo collegato al campo Incaricato/CAR dell'OP.",
        20,
        AnomalieAccessLevel.EDIT_ASSIGNED,
    ),
)


def _json_error(msg: str, status: int = 400):
    return JsonResponse({"error": msg}, status=status)


def _normalize_anomalie_settings_tab(raw_tab: str | None, *, default: str = "config") -> str:
    tab = str(raw_tab or "").strip().lower()
    if tab in ANOMALIE_SETTINGS_TAB_ALIASES:
        return ANOMALIE_SETTINGS_TAB_ALIASES[tab][0]
    return tab if tab in ANOMALIE_SETTINGS_TABS else default


def _normalize_anomalie_permessi_sub(raw_tab: str | None, raw_sub: str | None, *, default: str = "ruoli") -> str:
    raw_tab_norm = str(raw_tab or "").strip().lower()
    if raw_tab_norm in ANOMALIE_SETTINGS_TAB_ALIASES:
        return ANOMALIE_SETTINGS_TAB_ALIASES[raw_tab_norm][1]
    sub = str(raw_sub or "").strip().lower()
    return sub if sub in ANOMALIE_PERMESSI_SUBTABS else default


def _ensure_system_anomalie_roles() -> None:
    """Garantisce le regole di accesso per i ruoli di SISTEMA (CC/CAR).

    Il catalogo dei ruoli custom non e' piu' locale: la fonte unica e'
    ``anagrafica.RuoloOperativo`` (vedi ``core.operational_roles``).
    """
    for code, _name, _description, _order_index, default_access in SYSTEM_ANOMALIE_ROLE_DEFINITIONS:
        AnomalieRoleAccessRule.objects.get_or_create(
            role_type=code,
            ruolo_operativo=None,
            defaults={"access_level": default_access},
        )


def _anomalie_system_roles() -> list[dict]:
    """Ruoli di sistema (CC/CAR) come righe pronte per template/logica."""
    _ensure_system_anomalie_roles()
    return [
        {"code": code, "name": name, "description": description, "is_system": True}
        for code, name, description, _order_index, _default_access in SYSTEM_ANOMALIE_ROLE_DEFINITIONS
    ]


def _anomalie_system_roles_with_sources(derived_sources: dict, ruoli_by_id: dict) -> list[dict]:
    """Ruoli di sistema arricchiti con i Ruoli Operativi che li definiscono.

    La sorgente e' la stessa delle liste derivate del tab Configurazione
    (CAR <-> capi reparto, Capocommessa <-> capi commessa): qui la si mostra
    per non lasciare l'operatore a indovinare da dove arriva il ruolo.
    """
    rows = _anomalie_system_roles()
    for row in rows:
        key = ANOMALIE_SYSTEM_ROLE_DERIVED_KEY.get(row["code"], "")
        cfg = (derived_sources or {}).get(key) or {}
        names = [
            ruoli_by_id[rid].nome for rid in cfg.get("ruoli") or [] if rid in ruoli_by_id
        ]
        row["source_key"] = key
        row["source_label"] = ANOMALIE_DERIVED_SOURCE_LABELS.get(key, "")
        row["source_names"] = names
        row["source_extra"] = list(cfg.get("extra") or [])
        row["source_esclusi"] = list(cfg.get("esclusi") or [])
    return rows


def _anomalie_custom_rules_for_user(user) -> list[AnomalieRoleAccessRule]:
    """Regole accesso custom applicabili a un utente Django.

    I ruoli custom provengono dal catalogo anagrafica: si recuperano gli id
    ``RuoloOperativo`` ricoperti dall'utente e si filtrano le regole su quegli id.
    """
    if not getattr(user, "is_authenticated", False):
        return []
    role_ids = get_role_ids_for_user(user)
    if not role_ids:
        return []
    return list(
        AnomalieRoleAccessRule.objects.filter(ruolo_operativo_id__in=role_ids)
    )


def _anomalie_settings_users_queryset():
    """Utenti disponibili nelle impostazioni anomalie, sincronizzati da `utenti`.

    Le regole salvano FK verso auth_user, ma la sorgente aziendale resta la
    tabella legacy `utenti`. Quando manca lo specchio Django, lo creiamo qui.
    """
    base_qs = User.objects.filter(is_active=True).select_related("profile")
    try:
        active_legacy_users = list(
            UtenteLegacy.objects.filter(attivo=True).only("id", "nome", "email", "ruolo", "ruolo_id")
        )
    except DatabaseError:
        return base_qs.order_by("first_name", "last_name", "username")

    if not active_legacy_users:
        return base_qs.order_by("first_name", "last_name", "username")

    active_legacy_ids = [int(user.id) for user in active_legacy_users]
    mapped_ids = set(
        Profile.objects.filter(legacy_user_id__in=active_legacy_ids).values_list("legacy_user_id", flat=True)
    )
    for legacy_user in active_legacy_users:
        if int(legacy_user.id) in mapped_ids:
            continue
        try:
            sync_django_user_from_legacy(legacy_user)
        except Exception:
            logger.exception(
                "Impossibile sincronizzare utente legacy anomalie legacy_user_id=%s",
                getattr(legacy_user, "id", None),
            )

    mapped_qs = base_qs.filter(profile__legacy_user_id__in=active_legacy_ids)
    if not mapped_qs.exists():
        return base_qs.order_by("first_name", "last_name", "username")
    return mapped_qs.order_by("first_name", "last_name", "username")


def _filter_anomalie_user_rows(users, query: str):
    users = list(users)
    query = str(query or "").strip().casefold()
    if not query:
        return users

    legacy_ids = []
    for user in users:
        profile = getattr(user, "profile", None)
        legacy_user_id = getattr(profile, "legacy_user_id", None) if profile is not None else None
        if legacy_user_id:
            legacy_ids.append(legacy_user_id)

    legacy_by_id = {}
    if legacy_ids:
        try:
            legacy_by_id = {
                row["id"]: row
                for row in UtenteLegacy.objects.filter(id__in=legacy_ids).values("id", "nome", "email", "ruolo")
            }
        except DatabaseError:
            legacy_by_id = {}

    def _haystack(user) -> str:
        parts = [
            user.get_full_name(),
            getattr(user, "first_name", ""),
            getattr(user, "last_name", ""),
            getattr(user, "username", ""),
            getattr(user, "email", ""),
        ]
        profile = getattr(user, "profile", None)
        if profile is not None:
            legacy_user_id = getattr(profile, "legacy_user_id", None)
            parts.append(str(legacy_user_id or ""))
            legacy_row = legacy_by_id.get(legacy_user_id)
            if legacy_row:
                parts.extend([legacy_row.get("nome"), legacy_row.get("email"), legacy_row.get("ruolo")])
        return " ".join(str(part or "") for part in parts).casefold()

    return [user for user in users if query in _haystack(user)]


def _anomalie_legacy_role_rows() -> list[dict]:
    """Ruoli aziendali disponibili dalla tabella legacy `ruoli`."""
    rows: list[dict] = []
    try:
        rows = [
            {
                "id": int(role.id),
                "label": str(role.nome or "").strip() or f"Ruolo #{role.id}",
            }
            for role in Ruolo.objects.all().order_by("nome", "id")
        ]
    except DatabaseError:
        rows = []

    if rows:
        return rows

    # Fallback prudente: se `ruoli` non e' raggiungibile ma `utenti` si',
    # mostriamo comunque i ruolo_id incontrati sugli utenti attivi.
    try:
        seen: dict[int, str] = {}
        for role_id, role_name in (
            UtenteLegacy.objects.filter(attivo=True, ruolo_id__isnull=False)
            .values_list("ruolo_id", "ruolo")
            .distinct()
        ):
            role_id_int = int(role_id)
            seen[role_id_int] = str(role_name or "").strip() or f"Ruolo #{role_id_int}"
        rows = [{"id": role_id, "label": label} for role_id, label in seen.items()]
    except (DatabaseError, TypeError, ValueError):
        rows = []
    return sorted(rows, key=lambda row: (str(row["label"]).casefold(), int(row["id"])))


def _access_level_at_least(level: str, minimum: str) -> bool:
    return ANOMALIE_ACCESS_LEVEL_ORDER.get(level, 0) >= ANOMALIE_ACCESS_LEVEL_ORDER.get(minimum, 0)


def _max_anomalie_access_level(levels: list[str]) -> str:
    if not levels:
        return AnomalieAccessLevel.NONE
    return max(levels, key=lambda level: ANOMALIE_ACCESS_LEVEL_ORDER.get(level, 0))


def _max_anomalie_list_scope(scopes: list[str]) -> str:
    if not scopes:
        return AnomalieListScope.ALL
    return max(scopes, key=lambda s: ANOMALIE_LIST_SCOPE_ORDER.get(s, 2))


def _request_anomalie_list_scope(request) -> str:
    """Calcola lo scope di visibilità lista OP dell'utente corrente.

    ALL            → vede tutti gli OP (default)
    ASSIGNED       → vede solo gli OP in cui compare come capocommessa/CAR
    OWN_ANOMALIE   → vede solo gli OP con almeno una propria anomalia creata

    Priorità (vince il più permissivo): superuser/admin > EDIT_ALL > user override
    > legacy role > custom role. I ruoli di sistema (CC, CAR) vengono applicati solo
    se l'utente risulta effettivamente capocommessa/CAR su almeno un OP.
    """
    user = getattr(request, "user", None)
    if bool(getattr(user, "is_superuser", False)):
        return AnomalieListScope.ALL
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user and is_legacy_admin(legacy_user):
        return AnomalieListScope.ALL

    global_level = _request_anomalie_global_access_level(request)
    if _access_level_at_least(global_level, AnomalieAccessLevel.EDIT_ALL):
        return AnomalieListScope.ALL

    if not getattr(user, "is_authenticated", False):
        return AnomalieListScope.ALL

    scopes: list[str] = []

    # 1. Override per singolo utente
    try:
        scopes.append(user.anomalie_access_rule.list_scope)
    except AnomalieUserAccessRule.DoesNotExist:
        pass

    # 2. Ruolo aziendale legacy
    role_id = _request_legacy_role_id(request)
    if role_id is not None:
        s = (
            AnomalieLegacyRoleAccessRule.objects.filter(legacy_role_id=role_id)
            .values_list("list_scope", flat=True)
            .first()
        )
        if s:
            scopes.append(s)

    # 3. Ruoli operativi custom (dall'anagrafica) ricoperti dall'utente
    custom_rules = _anomalie_custom_rules_for_user(user)
    if custom_rules:
        scopes.extend(rule.list_scope for rule in custom_rules)

    # 4. Ruoli di sistema (CC, CAR): applica solo se l'utente compare su almeno un OP
    system_rule_map = {
        r["role_type"]: r["list_scope"]
        for r in AnomalieRoleAccessRule.objects.filter(
            role_type__in=[AnomalieRoleType.CAPO_COMMESSA, AnomalieRoleType.CAR]
        ).values("role_type", "list_scope")
    }
    non_all_system = [s for s in system_rule_map.values() if s != AnomalieListScope.ALL]
    if non_all_system and _has_table("ordini_produzione"):
        identity = _current_user_identity(request)
        user_name = identity["name"]
        if user_name:
            try:
                match = _fetch_all_dict(
                    "SELECT TOP 1 1 AS m FROM ordini_produzione WHERE capocomessa LIKE %s OR incaricato LIKE %s",
                    [f"%{user_name}%", f"%{user_name}%"],
                )
                if match:
                    scopes.extend(system_rule_map.values())
            except Exception:
                logger.exception("_request_anomalie_list_scope: errore ignorato")

    return _max_anomalie_list_scope(scopes) if scopes else AnomalieListScope.ALL


def _has_table(table_name: str) -> bool:
    return bool(legacy_table_columns(table_name))


def _fetch_all_dict(sql: str, params: list | tuple | None = None) -> list[dict]:
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params or [])
        cols = [str(c[0]) for c in cursor.description]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]


def _quote_identifier(name: str) -> str:
    return connections["default"].ops.quote_name(str(name))


def _quoted_columns(columns: list[str], *, alias: str | None = None) -> str:
    if alias:
        return ", ".join(f"{alias}.{_quote_identifier(col)}" for col in columns)
    return ", ".join(_quote_identifier(col) for col in columns)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_anomalie_attachments_path(raw_value: str | None = None) -> tuple[str, Path]:
    rel = str(raw_value or "").strip() or ANOMALIE_ATTACHMENTS_DIR_DEFAULT
    if len(rel) > 500:
        raise ValueError("Percorso allegati troppo lungo")
    path = Path(rel)
    if not path.is_absolute():
        path = _repo_root() / path
    return rel, path


def _anomalie_attachments_root() -> Path:
    rel_cfg = get_first_env_value("ANOMALIE_ATTACHMENTS_DIR", default=ANOMALIE_ATTACHMENTS_DIR_DEFAULT)
    _, path = _resolve_anomalie_attachments_path(rel_cfg)
    return path


def _anomalie_attachments_dir_value() -> str:
    return get_first_env_value("ANOMALIE_ATTACHMENTS_DIR", default=ANOMALIE_ATTACHMENTS_DIR_DEFAULT)


def _save_anomalie_attachments_dir(value: str) -> str:
    cleaned, _ = _resolve_anomalie_attachments_path(value)
    update_env_file_values({"ANOMALIE_ATTACHMENTS_DIR": cleaned})
    return cleaned


def _validate_anomalie_attachments_dir(value: str) -> str:
    cleaned, path = _resolve_anomalie_attachments_path(value)
    if not path.exists():
        raise ValueError(f"La cartella allegati non esiste: {path}")
    if not path.is_dir():
        raise ValueError(f"Il percorso allegati non è una cartella: {path}")

    probe = path / f".write_test_{uuid4().hex}.tmp"
    try:
        with probe.open("wb") as fh:
            fh.write(b"ok")
    except OSError as exc:
        raise ValueError(f"La cartella allegati non è scrivibile: {path} ({exc})") from exc
    finally:
        try:
            if probe.exists():
                probe.unlink()
        except OSError:
            pass
    return cleaned


def _safe_attachment_filename(raw_name: str) -> str:
    name = Path(str(raw_name or "").strip()).name
    if not name:
        return ""
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    clean = re.sub(r"_+", "_", clean).strip("._")
    if not clean:
        return ""
    if len(clean) > 120:
        stem = Path(clean).stem[:80]
        suffix = Path(clean).suffix[:20]
        clean = f"{stem}{suffix}"
    return clean


def _is_allowed_attachment(filename: str) -> bool:
    ext = Path(filename).suffix.lower()
    return bool(ext and ext in ALLEGATI_ALLOWED_EXTENSIONS)


def _is_image_attachment(filename: str, mime_type: str | None = None) -> bool:
    ext = Path(filename).suffix.lower()
    if ext in {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}:
        return True
    return bool(mime_type and str(mime_type).startswith("image/"))


def _anomaly_local_row(local_id: int) -> dict | None:
    if not _has_table("anomalie"):
        return None
    rows = _fetch_all_dict(
        "SELECT TOP 1 id, ex_op_nominativo FROM anomalie WHERE id = %s",
        [int(local_id)],
    )
    return rows[0] if rows else None


def _attachment_dir_for_local(local_id: int, *, create: bool = False) -> Path:
    base = _anomalie_attachments_root()
    if create:
        base.mkdir(parents=True, exist_ok=True)
    folder = base / str(int(local_id))
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


# Allegati caricati nel riquadro «Decisione del capocommessa»: stessa cartella
# dell'anomalia, riconoscibili dal suffisso prima di «__» (``<uuid>-cc__nome``).
ALLEGATI_DECISIONE_SUFFIX = "-cc"
# Allegati della «Decisione qualità»: ``<uuid>-qa__nome``.
ALLEGATI_QUALITA_SUFFIX = "-qa"


def _is_allegato_decisione(file_id: str) -> bool:
    return "__" in file_id and file_id.split("__", 1)[0].endswith(ALLEGATI_DECISIONE_SUFFIX)


def _is_allegato_qualita(file_id: str) -> bool:
    return "__" in file_id and file_id.split("__", 1)[0].endswith(ALLEGATI_QUALITA_SUFFIX)


def _attachment_display_name(file_id: str) -> str:
    if "__" in file_id:
        return file_id.split("__", 1)[1]
    return file_id


def _attachment_file_path(local_id: int, file_id: str) -> Path | None:
    token = str(file_id or "").strip()
    if not token or not _ALLEGATI_FILE_ID_RE.match(token):
        return None
    if token == ALLEGATI_SYNC_META_FILENAME:
        return None
    folder = _attachment_dir_for_local(local_id, create=False)
    if not folder.exists():
        return None
    path = folder / token
    try:
        resolved_folder = folder.resolve()
        resolved_path = path.resolve()
    except OSError:
        return None
    if resolved_folder not in resolved_path.parents:
        return None
    return resolved_path


def _attachment_sync_meta_path(local_id: int) -> Path:
    folder = _attachment_dir_for_local(local_id, create=False)
    return folder / ALLEGATI_SYNC_META_FILENAME


def _default_attachment_sync_state() -> dict:
    return {
        "status": ALLEGATI_SYNC_PENDING,
        "retry_count": 0,
        "last_error": "",
        "queued_at": _utcnow_iso(),
        "last_attempt_at": None,
        "last_synced_at": None,
    }


def _normalize_attachment_sync_state(raw_state) -> dict:
    base = _default_attachment_sync_state()
    if isinstance(raw_state, dict):
        status = str(raw_state.get("status") or "").strip().lower()
        if status in {ALLEGATI_SYNC_PENDING, ALLEGATI_SYNC_SYNCED, ALLEGATI_SYNC_ERROR}:
            base["status"] = status
        try:
            retry = int(raw_state.get("retry_count") or 0)
        except Exception:
            retry = 0
        base["retry_count"] = max(0, retry)
        base["last_error"] = str(raw_state.get("last_error") or "").strip()[:500]
        queued = str(raw_state.get("queued_at") or "").strip()
        if queued:
            base["queued_at"] = queued
        attempted = str(raw_state.get("last_attempt_at") or "").strip()
        if attempted:
            base["last_attempt_at"] = attempted
        synced = str(raw_state.get("last_synced_at") or "").strip()
        if synced:
            base["last_synced_at"] = synced
    return base


def _load_attachment_sync_meta(local_id: int) -> dict:
    path = _attachment_sync_meta_path(local_id)
    if not path.exists():
        return {"files": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        logger.exception("[anomalie] impossibile leggere meta allegati local_id=%s", local_id)
        return {"files": {}}
    if not isinstance(payload, dict):
        return {"files": {}}
    files_raw = payload.get("files")
    if not isinstance(files_raw, dict):
        return {"files": {}}
    files_clean: dict[str, dict] = {}
    for file_id, state in files_raw.items():
        token = str(file_id or "").strip()
        if token == ALLEGATI_SYNC_META_FILENAME:
            continue
        if not token or not _ALLEGATI_FILE_ID_RE.match(token):
            continue
        files_clean[token] = _normalize_attachment_sync_state(state)
    return {"files": files_clean}


def _save_attachment_sync_meta(local_id: int, meta_payload: dict) -> None:
    folder = _attachment_dir_for_local(local_id, create=True)
    path = folder / ALLEGATI_SYNC_META_FILENAME
    files_raw = meta_payload.get("files") if isinstance(meta_payload, dict) else {}
    files_clean: dict[str, dict] = {}
    if isinstance(files_raw, dict):
        for file_id, state in files_raw.items():
            token = str(file_id or "").strip()
            if token == ALLEGATI_SYNC_META_FILENAME:
                continue
            if not token or not _ALLEGATI_FILE_ID_RE.match(token):
                continue
            files_clean[token] = _normalize_attachment_sync_state(state)
    payload = {"files": files_clean}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _mark_attachment_pending(local_id: int, file_ids: list[str]) -> None:
    tokens = []
    for file_id in file_ids:
        token = str(file_id or "").strip()
        if token and _ALLEGATI_FILE_ID_RE.match(token) and token != ALLEGATI_SYNC_META_FILENAME:
            tokens.append(token)
    if not tokens:
        return
    meta = _load_attachment_sync_meta(local_id)
    files_meta = meta.setdefault("files", {})
    now_iso = _utcnow_iso()
    for token in tokens:
        rec = _normalize_attachment_sync_state(files_meta.get(token))
        rec["status"] = ALLEGATI_SYNC_PENDING
        rec["retry_count"] = 0
        rec["last_error"] = ""
        rec["queued_at"] = now_iso
        rec["last_attempt_at"] = None
        rec["last_synced_at"] = None
        files_meta[token] = rec
    _save_attachment_sync_meta(local_id, meta)


def _remove_attachment_sync_meta_entry(local_id: int, file_id: str) -> None:
    token = str(file_id or "").strip()
    if not token or not _ALLEGATI_FILE_ID_RE.match(token):
        return
    meta = _load_attachment_sync_meta(local_id)
    files_meta = meta.get("files", {})
    if token in files_meta:
        files_meta.pop(token, None)
        if files_meta:
            _save_attachment_sync_meta(local_id, meta)
        else:
            meta_path = _attachment_sync_meta_path(local_id)
            try:
                if meta_path.exists():
                    meta_path.unlink()
            except OSError:
                pass


def _list_attachments_for_local(local_id: int) -> list[dict]:
    folder = _attachment_dir_for_local(local_id, create=False)
    paths: list[Path] = []
    if folder.exists():
        for path in folder.iterdir():
            if not path.is_file():
                continue
            file_id = path.name
            if file_id == ALLEGATI_SYNC_META_FILENAME:
                continue
            if not _ALLEGATI_FILE_ID_RE.match(file_id):
                continue
            paths.append(path)
    paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    items: list[dict] = []
    for path in paths:
        file_id = path.name
        stat = path.stat()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        items.append(
            {
                "file_id": file_id,
                "name": _attachment_display_name(file_id),
                "size": int(stat.st_size),
                "mime_type": mime,
                "is_image": _is_image_attachment(path.name, mime),
                "modified": mtime,
                "decisione": _is_allegato_decisione(file_id),
                "qualita": _is_allegato_qualita(file_id),
            }
        )
    from .quality_models import AnomaliaDescrizioneAllegato
    for attachment in AnomaliaDescrizioneAllegato.objects.filter(
        descrizione__segnalazione__anomalia_id=local_id,
    ).select_related("descrizione"):
        items.append({
            "file_id": f"descrizione:{attachment.pk}",
            "name": attachment.nome,
            "size": attachment.size,
            "mime_type": attachment.mime or "application/octet-stream",
            "is_image": _is_image_attachment(attachment.nome, attachment.mime),
            "modified": attachment.created_at.isoformat(),
            "descrizione_id": attachment.descrizione_id,
        })
    return items


# Allegati tolti: non si cancellano, vanno in questa sottocartella dell'anomalia
# e si possono rimettere («Ripristina»). L'elenco allegati legge solo i file
# del primo livello, quindi qui dentro restano invisibili a mail, report e copie.
ALLEGATI_CESTINO_DIRNAME = "_cestino"


def _cestino_dir_for_local(local_id: int, *, create: bool = False) -> Path:
    folder = _attachment_dir_for_local(local_id, create=create) / ALLEGATI_CESTINO_DIRNAME
    if create:
        folder.mkdir(parents=True, exist_ok=True)
    return folder


def _cestina_allegato(local_id: int, path: Path) -> str:
    """Sposta il file nel cestino dell'anomalia; ritorna il ``file_id`` con cui ripristinarlo."""
    cestino = _cestino_dir_for_local(local_id, create=True)
    file_id = path.name
    if not _ALLEGATI_FILE_ID_RE.match(file_id) or (cestino / file_id).exists():
        file_id = f"{uuid4().hex}__{_safe_attachment_filename(_attachment_display_name(path.name)) or 'allegato'}"
    path.replace(cestino / file_id)
    return file_id


def _list_removed_attachments(local_id: int) -> list[dict]:
    """Allegati tolti e ancora ripristinabili, dal più recente."""
    cestino = _cestino_dir_for_local(local_id, create=False)
    if not cestino.is_dir():
        return []
    righe = []
    for path in cestino.iterdir():
        if not path.is_file() or not _ALLEGATI_FILE_ID_RE.match(path.name):
            continue
        stat = path.stat()
        righe.append((stat.st_ctime, {
            "file_id": path.name,
            "name": _attachment_display_name(path.name),
            "size": int(stat.st_size),
            "is_image": _is_image_attachment(path.name),
            "decisione": _is_allegato_decisione(path.name),
            "qualita": _is_allegato_qualita(path.name),
        }))
    righe.sort(key=lambda r: r[0], reverse=True)
    return [r[1] for r in righe]


ANOMALIE_CONFIG_SITECONFIG_KEY = "anomalie_config_json"


def _anomalie_lists_path() -> Path:
    """File storico della configurazione (dentro la release: NON sopravvive ai deploy).

    Resta solo come sorgente di import una tantum verso il DB.
    """
    return _repo_root() / "config" / "anomalie_liste.json"


def _anomalie_config_legacy_paths() -> list[Path]:
    """Copie storiche da cui importare la configurazione se il DB è ancora vuoto.

    In produzione ogni deploy è una cartella ``releases/<tag>``: il file modificato
    dagli utenti resta nella release precedente, quindi si guardano anche le altre
    release (la copia modificata più di recente per prima).
    """
    paths = [_anomalie_lists_path()]
    releases_dir = _repo_root().parent
    if releases_dir.name.lower() == "releases":
        try:
            others = [
                p for p in releases_dir.glob("*/config/anomalie_liste.json")
                if p != paths[0]
            ]
            paths = sorted(paths + others, key=lambda p: p.stat().st_mtime if p.exists() else 0,
                           reverse=True)
        except OSError:
            logger.warning("[anomalie] release precedenti non leggibili", exc_info=True)
    private_root = getattr(settings, "PRIVATE_ATTACHMENTS_ROOT", None)
    if private_root:
        paths.append(Path(private_root) / "anomalie_config" / "anomalie_liste.json")
    return paths


def _read_anomalie_config() -> dict:
    """Configurazione del modulo (liste, capi reparto/commessa, logo, permessi).

    Fonte unica: ``SiteConfig[anomalie_config_json]`` nel DB, così sopravvive ai deploy
    (ogni release è una cartella nuova e il vecchio file JSON andava perso). Se il DB
    è ancora vuoto importa una volta la prima copia storica trovata.
    """
    from core.models import SiteConfig

    raw = SiteConfig.get(ANOMALIE_CONFIG_SITECONFIG_KEY, "")
    if raw:
        try:
            payload = json.loads(raw)
        except Exception:
            logger.exception("[anomalie] configurazione nel DB non leggibile")
            return {}
        return payload if isinstance(payload, dict) else {}
    for path in _anomalie_config_legacy_paths():
        try:
            if not path.exists():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            logger.exception("[anomalie] impossibile leggere file liste: %s", path)
            continue
        if not isinstance(payload, dict) or not payload:
            continue
        if SiteConfig.set(ANOMALIE_CONFIG_SITECONFIG_KEY, json.dumps(payload, ensure_ascii=False),
                          "Configurazione modulo anomalie (liste, capi, logo)"):
            logger.info("[anomalie] configurazione importata nel DB da %s", path)
        return payload
    return {}


# Parti del blocco del controllore (Apertura segnalazione) accendibili da Configurazione:
# servono a provarle con i controllori senza rilasci. Tutte accese di serie.
CAMPI_CONTROLLO = (
    ("dove_pezzi", "«Dove sono i pezzi?»", "Campo del blocco: vale per tutti i pezzi, esce nelle mail e in Gestione."),
    ("simboli", "Pulsanti dei simboli", "Ø ± ° ⊥ ∥ ◎ ⌖ … sopra la descrizione: scrivono dove c'è il cursore."),
    ("caso", "«Che cosa hai trovato?»", "Scelta facoltativa del caso per ogni anomalia: spento, nasconde anche i tre casi."),
    ("caso_misura", "Caso «Misura fuori tolleranza»", "Righe di misura con esito e frase calcolati."),
    ("report_zeiss", "Riquadro «Dal report ZEISS»", "Screenshot del protocollo incollato → misure proposte (dentro il caso misura)."),
    ("caso_difetto", "Caso «Difetto sul pezzo»", "Genere del difetto, dove, dimensioni."),
    ("caso_documenti", "Caso «Marcatura / documenti»", "Sul pezzo / atteso / documenti coinvolti."),
    ("riferimento", "«+ Riferimento»", "Disegno/revisione, sezione/vista, fase del ciclo."),
    ("tipo_difetto", "«Tipo di difetto» proposto", "Compare con un caso scelto; il portale lo propone, il controllore lo cambia."),
    ("copia_testo", "«↓ Copia nella descrizione»", "Porta le frasi delle misure nel testo dell'anomalia."),
)
CAMPI_CONTROLLO_KEY = "campi_controllo"
# «Chi fa cosa»: gruppi di controllori del modulo (i ruoli operativi sono generici).
GRUPPI_CONTROLLORI_KEY = "gruppi_controllori"
GRUPPI_CONTROLLORI_DEFAULT = (("cmm", "Controllo CMM"), ("visivo", "Controllo visivo"))


def _codice_gruppo(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", naming.chiave_testo(nome).lower()).strip("-")[:40]


def gruppi_controllori() -> list[dict]:
    """Gruppi di controllori ``[{codice, nome, persone}]`` (di serie CMM e visivo, vuoti)."""
    salvati = (_read_anomalie_config() or {}).get(GRUPPI_CONTROLLORI_KEY)
    if not isinstance(salvati, list):
        return [{"codice": c, "nome": n, "persone": []} for c, n in GRUPPI_CONTROLLORI_DEFAULT]
    return _pulisci_gruppi(salvati)


def _pulisci_gruppi(raw) -> list[dict]:
    out, visti = [], set()
    for g in (raw or [])[:20]:
        if not isinstance(g, dict):
            continue
        nome = " ".join(str(g.get("nome") or "").split())[:60]
        codice = _codice_gruppo(g.get("codice") or nome)
        if not nome or not codice or codice in visti:
            continue
        visti.add(codice)
        persone = [" ".join(str(x).split())[:120] for x in (g.get("persone") or []) if str(x).strip()][:100]
        out.append({"codice": codice, "nome": nome, "persone": persone})
    return out


# Parti a livello di blocco: la condizione sul tipo di difetto (che è dell'anomalia) non si applica.
CAMPI_CONTROLLO_DI_BLOCCO = frozenset({"dove_pezzi"})
MODI_VISIBILITA = ("sempre", "mai", "se")


def _regola_campo(raw) -> dict:
    """Regola «Visibile se» di una parte: sempre / mai / se (persone, ruoli, fasi, tipi difetto)."""
    if isinstance(raw, bool):  # formato del primo rilascio: acceso / spento
        raw = {"modo": "sempre" if raw else "mai"}
    raw = raw if isinstance(raw, dict) else {}
    pulisci = lambda v, n=120: [" ".join(str(x).split())[:n] for x in (v or []) if str(x).strip()][:50]  # noqa: E731
    ruoli = []
    for x in raw.get("ruoli") or []:
        try:
            ruoli.append(int(x))
        except (TypeError, ValueError):
            continue
    return {
        "modo": raw.get("modo") if raw.get("modo") in MODI_VISIBILITA else "sempre",
        "persone": pulisci(raw.get("persone")),
        "ruoli": ruoli[:50],
        "fasi": pulisci(raw.get("fasi"), 60),
        "tipi": pulisci(raw.get("tipi"), 40),
        "gruppi": [_codice_gruppo(x) for x in pulisci(raw.get("gruppi"), 40)],
    }


def campi_controllo() -> dict[str, dict]:
    """Regole «Visibile se» delle parti del blocco del controllore (di serie: sempre)."""
    salvati = (_read_anomalie_config() or {}).get(CAMPI_CONTROLLO_KEY)
    salvati = salvati if isinstance(salvati, dict) else {}
    return {k: _regola_campo(salvati.get(k, True)) for k, _l, _h in CAMPI_CONTROLLO}


def campi_controllo_per(request) -> dict[str, dict]:
    """Per la pagina del controllore: ``{campo: {"visibile", "fasi", "tipi"}}``.

    Persone e ruoli si valutano qui (sulla persona collegata); fase del controllo e
    tipo di difetto dell'anomalia li valuta la pagina, perché cambiano mentre si scrive.
    """
    mie = {_chiave_persona(n) for n in _request_name_norms(request)}
    email = _current_user_identity(request).get("email_norm") or ""
    if email:
        mie.add(_chiave_persona(email))
    mie.discard("")
    out = {}
    persone_gruppo = {g["codice"]: g["persone"] for g in gruppi_controllori()}
    for chiave, regola in campi_controllo().items():
        visibile = regola["modo"] != "mai"
        if regola["modo"] == "se" and (regola["persone"] or regola["ruoli"] or regola["gruppi"]):
            ammessi = {_chiave_persona(n) for n in regola["persone"]}
            for codice in regola["gruppi"]:
                ammessi |= {_chiave_persona(n) for n in persone_gruppo.get(codice, [])}
            if regola["ruoli"]:
                try:
                    ammessi |= {_chiave_persona(n) for n in _names_for_ruoli_operativi(regola["ruoli"])}
                except Exception:
                    logger.warning("anomalie: persone dei ruoli operativi non lette", exc_info=True)
            visibile = bool(mie & ammessi)
        se = regola["modo"] == "se"
        out[chiave] = {
            "visibile": visibile,
            "fasi": regola["fasi"] if se else [],
            "tipi": regola["tipi"] if se and chiave not in CAMPI_CONTROLLO_DI_BLOCCO else [],
        }
    return out


def _write_anomalie_config(payload: dict) -> None:
    from core.models import SiteConfig

    ok = SiteConfig.set(ANOMALIE_CONFIG_SITECONFIG_KEY, json.dumps(payload, ensure_ascii=False),
                        "Configurazione modulo anomalie (liste, capi, logo)")
    if not ok:
        raise RuntimeError("Impossibile salvare la configurazione anomalie nel database")


def _normalize_choice_list(values) -> list[str]:
    if isinstance(values, str):
        source = values.splitlines()
    elif isinstance(values, (list, tuple)):
        source = values
    else:
        source = []
    out: list[str] = []
    seen: set[str] = set()
    for raw in source:
        text = str(raw or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _default_anomalie_lists() -> dict[str, list[str]]:
    return {k: list(v) for k, v in ANOMALIE_LIST_DEFAULTS.items()}


def _label_from_anagrafica_row(row: dict) -> str:
    """Compone l'etichetta dipendente («COGNOME NOME», ``core.naming``) da una riga anagrafica.

    Usa la stessa fonte (``anagrafica_dipendenti``) e gli stessi id legacy
    impiegati da Anagrafica per popolare/risolvere ``caporeparto_legacy_id`` e
    ``ruolo_aziendale``, così le label coincidono con quelle mostrate nei
    moduli HR. Fino al 24/11/2026 era «Nome Cognome»: i confronti con i valori
    salvati passano da ``naming.chiave_persona``, che non dipende dall'ordine.
    """
    return naming.nome_completo(row.get("nome"), row.get("cognome"))


def _capireparto_from_anagrafica() -> list[str]:
    """Nomi distinti dei capireparto dai reparti attivi in anagrafica.

    ``Reparto.caporeparto_legacy_id`` è l'id legacy del *dipendente*
    (tabella ``anagrafica_dipendenti``), non di ``UtenteLegacy``: vanno quindi
    risolti dalla stessa fonte usata da Anagrafica, altrimenti gli id collidono
    con account diversi e si ottengono nomi errati.
    """
    try:
        from anagrafica.models import Reparto
        from core.legacy_anagrafica import fetch_anagrafica_rows
        ids = sorted({
            int(v)
            for v in Reparto.objects.filter(
                is_active=True, caporeparto_legacy_id__isnull=False
            )
            .exclude(caporeparto_legacy_id=0)
            .values_list("caporeparto_legacy_id", flat=True)
            if int(v or 0) > 0
        })
        if not ids:
            return []
        names = [
            _label_from_anagrafica_row(row)
            for row in fetch_anagrafica_rows(ids=ids, deduplicate=True)
        ]
        return sorted({n for n in names if n})
    except Exception:
        logger.debug("[anomalie] impossibile caricare capireparto da anagrafica", exc_info=True)
        return []


def _capicommessa_from_anagrafica() -> list[str]:
    """Nomi distinti dei dipendenti che fanno parte del reparto capocommessa.

    I capicommessa NON sono identificati da un ruolo aziendale testuale: sono i
    dipendenti appartenenti a uno specifico reparto (default "IN1"), il cui
    nome è in ``DipendenteAnagraficaAziendale.area``. L'appartenenza al reparto
    conferisce automaticamente il ruolo di capocommessa. Il reparto sorgente è
    configurabile via ``settings.ANOMALIE_CAPOCOMMESSA_REPARTO``.
    """
    reparto = str(getattr(settings, "ANOMALIE_CAPOCOMMESSA_REPARTO", "IN1") or "").strip()
    if not reparto:
        return []
    try:
        from anagrafica.models import DipendenteAnagraficaAziendale
        from core.legacy_anagrafica import fetch_anagrafica_rows
        ids = sorted({
            int(v)
            for v in DipendenteAnagraficaAziendale.objects.filter(
                area__iexact=reparto
            ).values_list("legacy_anagrafica_id", flat=True)
            if int(v or 0) > 0
        })
        if not ids:
            return []
        names = [
            _label_from_anagrafica_row(row)
            for row in fetch_anagrafica_rows(ids=ids, deduplicate=True)
        ]
        return sorted({n for n in names if n})
    except Exception:
        logger.debug("[anomalie] impossibile caricare capicommessa da anagrafica", exc_info=True)
        return []


def _default_derived_sources() -> dict[str, dict]:
    return {key: {"ruoli": [], "extra": [], "esclusi": []} for key in ANOMALIE_DERIVED_LIST_KEYS}


def _normalize_derived_source(raw) -> dict:
    """Normalizza una configurazione sorgente (ruoli + override per persona)."""
    if not isinstance(raw, dict):
        raw = {}
    ruoli = []
    for value in raw.get("ruoli") or []:
        try:
            rid = int(value)
        except (TypeError, ValueError):
            continue
        if rid > 0 and rid not in ruoli:
            ruoli.append(rid)
    return {
        "ruoli": ruoli,
        "extra": _normalize_choice_list(raw.get("extra")),
        "esclusi": _normalize_choice_list(raw.get("esclusi")),
    }


def _load_anomalie_derived_sources() -> dict[str, dict]:
    """Sorgenti configurate per le liste derivate (ruoli + override utente)."""
    data = _default_derived_sources()
    raw = _read_anomalie_config().get(ANOMALIE_DERIVED_SOURCES_KEY)
    if not isinstance(raw, dict):
        return data
    for key in ANOMALIE_DERIVED_LIST_KEYS:
        data[key] = _normalize_derived_source(raw.get(key))
    return data


def _save_anomalie_derived_sources(payload: dict) -> dict[str, dict]:
    """Persiste le sorgenti delle liste derivate nella configurazione del modulo."""
    normalized = _default_derived_sources()
    if isinstance(payload, dict):
        for key in ANOMALIE_DERIVED_LIST_KEYS:
            normalized[key] = _normalize_derived_source(payload.get(key))
    existing = _read_anomalie_config()
    existing[ANOMALIE_DERIVED_SOURCES_KEY] = normalized
    _write_anomalie_config(existing)
    return normalized


def _load_anomalie_permessi_ruoli() -> list[int]:
    """Id dei Ruoli Operativi da mostrare nel tab Permessi (vuoto = tutti)."""
    raw = _read_anomalie_config().get(ANOMALIE_PERMESSI_RUOLI_KEY)
    out: list[int] = []
    for value in raw or []:
        try:
            rid = int(value)
        except (TypeError, ValueError):
            continue
        if rid > 0 and rid not in out:
            out.append(rid)
    return out


def _save_anomalie_permessi_ruoli(ruolo_ids) -> list[int]:
    """Persiste la selezione dei Ruoli Operativi visibili nel tab Permessi."""
    normalized: list[int] = []
    for value in ruolo_ids or []:
        try:
            rid = int(value)
        except (TypeError, ValueError):
            continue
        if rid > 0 and rid not in normalized:
            normalized.append(rid)
    existing = _read_anomalie_config()
    existing[ANOMALIE_PERMESSI_RUOLI_KEY] = normalized
    _write_anomalie_config(existing)
    return normalized


def _names_for_ruoli_operativi(ruolo_ids: list[int]) -> list[str]:
    """Nomi dei dipendenti che ricoprono almeno uno dei Ruoli Operativi dati.

    Il ponte e' ``DipendenteRuoloOperativo.legacy_anagrafica_id`` -> anagrafica
    dipendenti: gli stessi id usati dalle altre liste derivate, cosi' i nomi
    risultano nello stesso formato "Nome Cognome".
    """
    ids: set[int] = set()
    for ruolo_id in ruolo_ids or []:
        try:
            ids.update(int(v) for v in get_anagrafica_ids_for_role(int(ruolo_id)) if int(v or 0) > 0)
        except Exception:
            logger.debug("[anomalie] ruolo operativo %s non risolvibile", ruolo_id, exc_info=True)
    if not ids:
        return []
    try:
        from core.legacy_anagrafica import fetch_anagrafica_rows

        # Chi non e' piu' dipendente esce dalla lista anche se l'assegnazione e' aperta.
        names = [
            _label_from_anagrafica_row(row)
            for row in fetch_anagrafica_rows(ids=sorted(ids), deduplicate=True)
            if row.get("attivo") is None or row.get("attivo")
        ]
    except Exception:
        logger.debug("[anomalie] impossibile risolvere i nomi dei ruoli operativi", exc_info=True)
        return []
    return sorted({n for n in names if n})


def _anomalie_anagrafica_name_choices() -> list[str]:
    """Elenco nomi dei dipendenti attivi, per i menu di override della config."""
    try:
        from core.legacy_anagrafica import fetch_anagrafica_rows

        rows = fetch_anagrafica_rows(deduplicate=True)
    except Exception:
        logger.debug("[anomalie] impossibile caricare l'elenco dipendenti", exc_info=True)
        return []
    from core.persone_tendine import cessati_anagrafica_ids

    # Fuori anche chi ha il rapporto cessato (data_cessazione), non solo attivo=0.
    # Il formato «Nome Cognome» resta: è il testo salvato negli override.
    cessati = cessati_anagrafica_ids()
    names = set()
    for row in rows:
        attivo = row.get("attivo")
        if attivo is not None and not attivo:
            continue
        if row.get("id") is not None and int(row["id"]) in cessati:
            continue
        label = _label_from_anagrafica_row(row)
        if label:
            names.add(label)
    return sorted(names)


def _resolve_derived_list(key: str, sources: dict[str, dict]) -> list[str]:
    """Calcola una lista derivata: ruoli configurati (o fallback) + override.

    Se non e' selezionato alcun Ruolo Operativo si mantiene la derivazione
    storica (caporeparto dei Reparti / reparto capocommessa), cosi' nulla
    cambia finche' la configurazione non viene compilata.
    """
    cfg = sources.get(key) or {}
    ruoli = cfg.get("ruoli") or []
    if ruoli:
        base = _names_for_ruoli_operativi(ruoli)
    elif key == "capi_reparto":
        base = _capireparto_from_anagrafica()
    elif key == "capi_commessa":
        base = _capicommessa_from_anagrafica()
    else:
        base = []
    # Confronti per chiave di persona: un escluso o un aggiunto salvato come
    # «Mario Rossi» vale anche per «ROSSI MARIO» (formato delle liste dal 24/11/2026).
    ch = naming.chiave_persona
    esclusi = {ch(n) for n in (cfg.get("esclusi") or [])}
    values = [n for n in base if ch(n) not in esclusi]
    seen = {ch(n) for n in values}
    for extra in cfg.get("extra") or []:
        if ch(extra) in esclusi or ch(extra) in seen:
            continue
        values.append(extra)
        seen.add(ch(extra))
    return sorted(values, key=naming.chiave_testo)


def _apply_derived_anomalie_lists(data: dict[str, list[str]]) -> None:
    """Sovrascrive le liste derivate (ruoli operativi + override per persona)."""
    sources = _load_anomalie_derived_sources()
    data["capi_reparto"] = _resolve_derived_list("capi_reparto", sources)
    data["capi_commessa"] = _resolve_derived_list("capi_commessa", sources)


def _load_anomalie_lists() -> dict[str, list[str]]:
    data = _default_anomalie_lists()
    payload = _read_anomalie_config()
    for key in ANOMALIE_LIST_KEYS:
        if key in ANOMALIE_DERIVED_LIST_KEYS:
            continue  # sempre da anagrafica
        if key in payload:
            values = _normalize_choice_list(payload.get(key))
            if values or key not in ANOMALIE_NON_EMPTY_DEFAULT_KEYS:
                data[key] = values
            else:
                data[key] = list(ANOMALIE_LIST_DEFAULTS[key])
    _apply_derived_anomalie_lists(data)
    return data


def _save_anomalie_lists(lists_payload: dict[str, list[str]]) -> None:
    # Rilegge la configurazione per preservare chiavi non-lista (es. menu_logo)
    existing = _read_anomalie_config()
    for key in ANOMALIE_LIST_KEYS:
        if key in ANOMALIE_DERIVED_LIST_KEYS:
            existing.pop(key, None)  # derivata da anagrafica: mai persistita
            continue
        existing[key] = _normalize_choice_list(lists_payload.get(key, []))
    _write_anomalie_config(existing)


def _load_anomalie_menu_logo() -> str:
    """Restituisce l'URL del logo personalizzato del menu anomalie, o stringa vuota."""
    return str(_read_anomalie_config().get("menu_logo") or "").strip()


def _save_anomalie_menu_logo(url: str) -> None:
    existing = _read_anomalie_config()
    existing["menu_logo"] = str(url or "").strip()
    _write_anomalie_config(existing)




def _serialize_anomalie_rows(rows: list[dict]) -> list[dict]:
    return [
        {
            "item_id": _display_item_id(r),
            "local_id": r.get("id"),
            "op_id": r.get("ex_op_nominativo") or "",
            "sn": r.get("seriale") or "",
            "desc": r.get("descrizione") or "",
            "note": r.get("note_capocommessa") or "",
            "pezzi_prec": bool(r.get("pezzo_recuperato")),
            "aprire_rdc": bool(r.get("aprire_rdc")),
            "numero_rdc": r.get("numero_rdc") or "",
            "segnalare": bool(r.get("segnalare_cliente")),
            "chiudere": bool(r.get("chiudere")),
            "avanzamento": r.get("avanzamento") or "Accetto lo stato",
            "modified": str(r.get("modified_datetime")) if r.get("modified_datetime") else None,
        }
        for r in rows
    ]


def _arricchisci_con_blocchi(payload_rows: list[dict]) -> None:
    """Aggiunge fase, blocco di seriali e controllo di provenienza a ogni anomalia
    e rende contigue le anomalie dello stesso blocco (ordine di prima comparsa),
    così la gestione le mostra raggruppate senza cambiare l'ordine dei blocchi."""
    from .controllo_service import separa_descrizione
    from .quality_models import AnomaliaDescrizione, AnomaliaSegnalazioneMeta

    ids = []
    for row in payload_rows:
        try:
            ids.append(int(row.get("local_id")))
        except (TypeError, ValueError):
            continue
    metas = {
        m.anomalia_id: m
        for m in AnomaliaSegnalazioneMeta.objects.filter(anomalia_id__in=ids).select_related("blocco", "controllo")
    }
    descrizioni_by_id: dict[int, list[dict]] = {}
    for detail in AnomaliaDescrizione.objects.filter(
        segnalazione__anomalia_id__in=ids
    ).select_related("segnalazione").prefetch_related("allegati"):
        descrizioni_by_id.setdefault(detail.segnalazione.anomalia_id, []).append({
            "id": detail.pk,
            "ordine": detail.ordine,
            "seriali": detail.seriali if isinstance(detail.seriali, list) else [],
            "testo": detail.testo,
            "risposta": detail.risposta_capocommessa,
            "risposta_da": detail.risposta_da,
            "risposta_il": detail.risposta_il.isoformat() if detail.risposta_il else "",
            "allegati": [{"id": a.pk, "nome": a.nome, "size": a.size} for a in detail.allegati.all()],
        })
    for row in payload_rows:
        try:
            local_id = int(row.get("local_id"))
        except (TypeError, ValueError):
            local_id = None
        meta = metas.get(local_id)
        stati, testo = separa_descrizione(row.get("desc"))
        row["testo"] = testo
        row["stato_superficie"] = ", ".join(stati)
        row["fase"] = meta.fase if meta else ""
        row["blocco_id"] = meta.blocco_id if meta and meta.blocco_id else None
        row["blocco_label"] = (meta.blocco.seriale_label if meta and meta.blocco_id else "") or row.get("sn") or ""
        # Anomalia presente solo su una parte dei seriali del blocco.
        row["seriali_parziali"] = ""
        # Voci (singoli/range) per i chip «Pezzi interessati» del dettaglio.
        # Gli altri seriali del blocco (non coinvolti) vanno in ``seriali_esclusi``.
        from .seriali import comprimi_seriali, conta_pezzi, espandi_seriale_composito, espandi_voce

        row["seriali_coinvolti"] = comprimi_seriali(espandi_seriale_composito(row.get("sn")))
        row["seriali_esclusi"] = []
        if meta and meta.blocco_id:
            from .controllo_service import seriali_anomalia

            info = seriali_anomalia(row.get("sn"), meta.blocco)
            if info["seriali"]:
                row["seriali_coinvolti"] = info["seriali"]
            if not info["tutti"]:
                row["seriali_parziali"] = info["seriale_label"]
                coinvolti = {t.lower() for v in info["seriali"] for t in espandi_voce(v)}
                voci_blocco = meta.blocco.seriali if isinstance(meta.blocco.seriali, list) else []
                row["seriali_esclusi"] = comprimi_seriali(
                    [t for v in voci_blocco for t in espandi_voce(v) if t.lower() not in coinvolti]
                )
        row["pezzi_coinvolti"] = conta_pezzi(row["seriali_coinvolti"])
        # Un S/N per voce: vista «Pezzi» (una riga per S/N, una colonna per fase).
        row["pezzi_sn"] = [t for v in row["seriali_coinvolti"] for t in espandi_voce(v)][:500]
        row["pezzi_blocco"] = row["pezzi_coinvolti"] + conta_pezzi(row["seriali_esclusi"])
        controllo = meta.controllo if meta and meta.controllo_id else None
        row["controllo_id"] = controllo.pk if controllo else None
        row["controllo_operatore"] = controllo.operatore_display if controllo else ""
        # CAR della fase, se diverso da quello dell'OP.
        row["fase_car"] = controllo.car_nome if controllo else ""
        row["controllo_data"] = controllo.created_at.isoformat() if controllo and controllo.created_at else ""
        # Le descrizioni multiple esistono solo per le righe della prima versione del form.
        descrizioni = descrizioni_by_id.get(local_id, []) if local_id is not None else []
        row["descrizioni"] = descrizioni if len(descrizioni) > 1 else []
    ordine: dict = {}
    for index, row in enumerate(payload_rows):
        chiave = f"b{row['blocco_id']}" if row.get("blocco_id") else f"r{index}"
        ordine.setdefault(chiave, len(ordine))
        row["_gruppo"] = ordine[chiave]
    payload_rows.sort(key=lambda r: r.pop("_gruppo"))


def _as_bool_int(value) -> int:
    return 1 if bool(value) else 0


def _safe_text(value, max_len: int | None = None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    if max_len:
        return text[:max_len]
    return text


def _display_item_id(row: dict) -> str:
    # La chiave d'identita' dell'anomalia e' sempre la PK locale `id`.
    # `sharepoint_item_id` non e' piu' usata come chiave (residuo del porting
    # da SharePoint, NULL su tutti i record nuovi): resta in tabella solo per
    # i record legacy importati, ma non indirizza piu' il salvataggio.
    local_id = row.get("id")
    return f"local:{int(local_id)}" if local_id is not None else ""


def _row_capocommessa(row: dict):
    return row.get("capocommessa") or row.get("capocomessa")


def _resolve_op_lookup_id(op_item_id, op_title) -> int | None:
    if op_item_id is not None and str(op_item_id).strip():
        try:
            return int(str(op_item_id).strip())
        except ValueError:
            pass
    if not _has_table("ordini_produzione"):
        return None
    op_title_clean = _safe_text(op_title, 100)
    if not op_title_clean:
        return None
    try:
        rows = _fetch_all_dict(
            f"""
            SELECT TOP 1 {OP_ITEM_ID_COL}
            FROM ordini_produzione
            WHERE title = %s
            ORDER BY id DESC
            """,
            [op_title_clean],
        )
        if not rows:
            return None
        sp_id = str(rows[0].get(OP_ITEM_ID_COL) or "").strip()
        # Gli OP creati nel portale hanno id negativi ("-3"): isdigit() li scartava
        # e ogni salvataggio azzerava op_lookup_id della riga.
        try:
            return int(sp_id) if sp_id else None
        except ValueError:
            return None
    except Exception:
        return None


def _canonicalize_avanzamento(value: str) -> str:
    """Normalizza lo stato di avanzamento sul catalogo configurato (`avanzamenti`).

    Catalogo stati controllato: evita la deriva delle stringhe di stato (es.
    "in attesa" vs "In attesa") che romperebbe in silenzio il filtro di escalation
    (match esatto su 'In attesa') e i raggruppamenti dei KPI. Se esiste un match
    case-insensitive nel catalogo restituisce il valore CANONICO (casing del
    catalogo); se lo stato e' fuori catalogo lo accetta comunque ma lo segnala a
    log (telemetria della deriva). Valore vuoto -> 'In attesa'.
    """
    raw = (value or "").strip()
    if not raw:
        return "In attesa"
    try:
        choices = (_load_anomalie_lists() or {}).get("avanzamenti") or []
    except Exception:
        choices = []
    for c in choices:
        if str(c).strip().lower() == raw.lower():
            return str(c).strip()
    for fisso in (AVANZAMENTO_RISPOSTA_CLIENTE, AVANZAMENTO_RISPOSTA_TERZISTA, AVANZAMENTO_INFO_RICHIESTE):
        if raw.lower() == fisso.lower():
            return fisso
    if choices:
        logger.warning(
            "anomalie: avanzamento fuori catalogo: %r (catalogo=%s)", raw, list(choices)
        )
    return raw


def _legacy_role_name(request) -> str:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    return str(getattr(legacy_user, "ruolo", "") or "").strip().lower()


def _request_legacy_role_id(request) -> int | None:
    cached = getattr(request, "_anomalie_legacy_role_id", None)
    if cached is not None:
        return cached

    raw_role_id = None
    user = getattr(request, "user", None)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        raw_role_id = getattr(legacy_user, "ruolo_id", None)

    if raw_role_id is None and getattr(user, "is_authenticated", False):
        try:
            raw_role_id = user.profile.legacy_ruolo_id
        except Profile.DoesNotExist:
            raw_role_id = None

    try:
        cached = int(raw_role_id) if raw_role_id is not None else None
    except (TypeError, ValueError):
        cached = None
    request._anomalie_legacy_role_id = cached
    return cached


def _normalize_identity_text(value: str) -> str:
    return naming.chiave_testo(value)


def _current_user_identity(request) -> dict[str, str]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    display_name = (
        (legacy_user.nome if legacy_user else None)
        or request.user.get_full_name()
        or request.user.username
        or ""
    )
    email = (
        (legacy_user.email if legacy_user else None)
        or request.user.email
        or ""
    )
    return {
        "name": str(display_name or "").strip(),
        "name_norm": _normalize_identity_text(display_name),
        "email": str(email or "").strip(),
        "email_norm": _normalize_identity_text(email),
    }


def _current_user_name_norms(request) -> set[str]:
    """Ritorna i nomi normalizzati dell'utente corrente da tabelle utenti/anagrafica.

    Memorizzati sulla richiesta: chi controlla molte righe (le NC aperte di «Le mie
    attività», fino a 200) la chiamava per ognuna, con una lettura dell'anagrafica a volta.
    """
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    memo = getattr(request, "_hub_name_norms", None)
    chiave = getattr(legacy_user, "id", None)
    if memo is not None and memo[0] == chiave:
        return set(memo[1])
    names = _calcola_user_name_norms(legacy_user)
    try:
        request._hub_name_norms = (chiave, frozenset(names))
    except Exception:
        pass
    return names


def _calcola_user_name_norms(legacy_user) -> set[str]:
    names: set[str] = set()

    if legacy_user and legacy_user.nome:
        names.add(_normalize_identity_text(legacy_user.nome))

    if legacy_user:
        try:
            ana = AnagraficaDipendente.objects.filter(utente_id=legacy_user.id).first()
            if not ana and getattr(legacy_user, "email", None):
                ana = AnagraficaDipendente.objects.filter(email__iexact=str(legacy_user.email).strip()).first()
            if ana:
                if ana.nome:
                    names.add(_normalize_identity_text(ana.nome))
                # Entrambi gli ordini: gli OP e le liste salvate usano l'uno o l'altro.
                for full_name in (f"{ana.cognome or ''} {ana.nome or ''}", f"{ana.nome or ''} {ana.cognome or ''}"):
                    if full_name.strip():
                        names.add(_normalize_identity_text(full_name))
        except Exception:
            # Fail-open solo sul fallback legacy_user.nome già presente in names.
            logger.exception("_current_user_name_norms: errore ignorato")

    return {n for n in names if n}


def _split_people_tokens(raw_value: str) -> list[str]:
    text = str(raw_value or "").strip()
    if not text:
        return []
    parts = re.split(r"[,\n;|]+", text)
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        token = str(part or "").strip().strip("\"'[]()")
        if not token:
            continue
        key = _normalize_identity_text(token)
        if key in seen:
            continue
        seen.add(key)
        out.append(token)
    return out


def _request_anomalie_custom_role_access_level(request) -> str:
    user = getattr(request, "user", None)
    custom_rules = _anomalie_custom_rules_for_user(user)
    if not custom_rules:
        return AnomalieAccessLevel.NONE
    levels = [rule.access_level for rule in custom_rules]
    return _max_anomalie_access_level(levels)


def _request_anomalie_user_override_level(request) -> str:
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return AnomalieAccessLevel.NONE
    try:
        return user.anomalie_access_rule.access_level
    except AnomalieUserAccessRule.DoesNotExist:
        return AnomalieAccessLevel.NONE


def _request_anomalie_legacy_role_access_level(request) -> str:
    role_id = _request_legacy_role_id(request)
    if role_id is None:
        return AnomalieAccessLevel.NONE
    return (
        AnomalieLegacyRoleAccessRule.objects.filter(legacy_role_id=role_id)
        .values_list("access_level", flat=True)
        .first()
        or AnomalieAccessLevel.NONE
    )


def _request_anomalie_global_access_level(request) -> str:
    if bool(getattr(getattr(request, "user", None), "is_superuser", False)):
        return AnomalieAccessLevel.EDIT_ALL
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return AnomalieAccessLevel.EDIT_ALL
    from core.permessi import decisione, sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        # Ruoli: il livello globale viene dalla matrice («tutti» su modificare/vedere).
        # Sotto «tutti» restano le regole per OP in carico (capocommessa/CAR) del modulo.
        modificare = decisione(request, "anomalie", "modificare")
        if modificare.consentito and modificare.ambito == "tutti":
            return AnomalieAccessLevel.EDIT_ALL
        vedere = decisione(request, "anomalie", "vedere")
        if vedere.consentito and vedere.ambito == "tutti":
            return AnomalieAccessLevel.READ_ALL
        return AnomalieAccessLevel.NONE
    return _max_anomalie_access_level(
        [
            _request_anomalie_user_override_level(request),
            _request_anomalie_legacy_role_access_level(request),
            _request_anomalie_custom_role_access_level(request),
        ]
    )


def _anomalie_frontend_access_context(request) -> dict:
    _ensure_system_anomalie_roles()
    role_access = {
        role_type: access_level
        for role_type, access_level in AnomalieRoleAccessRule.objects.filter(
            ruolo_operativo__isnull=True
        )
        .exclude(role_type="")
        .values_list("role_type", "access_level")
    }
    global_level = _request_anomalie_global_access_level(request)
    return {
        "global_level": global_level,
        "can_edit_all": _access_level_at_least(global_level, AnomalieAccessLevel.EDIT_ALL),
        "role_access": role_access,
        "smo_redige": _smo_redige(request),
        **_contesto_decisione_qualita(request),
    }


def _segna_smo(payload_rows: list[dict]) -> None:
    """SMO nate da ogni anomalia («+ Crea SMO»): ``smo`` = elenco per il riquadro e le etichette. Mai bloccante."""
    try:
        from smo.anomalie_link import per_anomalie

        dati = per_anomalie([r.get("local_id") for r in payload_rows])
    except Exception:
        logger.warning("anomalie: SMO collegate non lette", exc_info=True)
        return
    for r in payload_rows:
        try:
            r["smo"] = dati.get(int(r.get("local_id") or 0), [])
        except (TypeError, ValueError):
            r["smo"] = []


def _smo_redige(request) -> bool:
    """Chi ricopre un ruolo Redattore SMO vede attivo «+ Crea SMO»."""
    try:
        from smo.services import permessi

        return bool(permessi(request).redige)
    except Exception:
        logger.warning("anomalie: ruolo Redattore SMO non letto", exc_info=True)
        return False


def _contesto_decisione_qualita(request) -> dict:
    """Per la pagina: chi decide la qualità, le scelte di «Avanzamento qualità» e se
    il capocommessa può chiudere (Configurazione)."""
    try:
        from anomalie import decisione_qualita as dq
        from anomalie.qualita_views import puo_decisione_qualita

        from anomalie.registro_views import puo_vedere_registro

        return {"can_qualita": puo_decisione_qualita(request), "avanzamenti_qualita": dq.avanzamenti_qualita(),
                "cc_puo_chiudere": dq.cc_puo_chiudere(), "can_registro": puo_vedere_registro(request)}
    except Exception:
        logger.warning("anomalie: contesto decisione qualità non letto", exc_info=True)
        return {"can_qualita": False, "avanzamenti_qualita": [], "cc_puo_chiudere": True}


def _op_role_codes_for_current_user(request, op_id: str) -> list[str]:
    _ensure_system_anomalie_roles()
    op_title = _safe_text(op_id, 100)
    if not op_title or not _has_table("ordini_produzione"):
        return []

    try:
        rows = _fetch_all_dict(
            "SELECT TOP 1 capocomessa, incaricato FROM ordini_produzione WHERE title = %s",
            [op_title],
        )
    except Exception:
        return []
    if not rows:
        return []
    return _op_role_codes_da_persone(request, _row_capocommessa(rows[0]), rows[0].get("incaricato"))


def _request_name_norms(request) -> set[str]:
    """Nomi normalizzati della persona collegata (calcolati una volta per richiesta)."""
    cached = getattr(request, "_anomalie_name_norms", None)
    if cached is not None:
        return cached
    names = _current_user_name_norms(request)
    if not names:
        name_norm = _current_user_identity(request)["name_norm"]
        names = {name_norm} if name_norm else set()
    request._anomalie_name_norms = names
    return names


def _chiave_persona(value) -> str:
    """Chiave di confronto di un nominativo indipendente dall'ordine (nome/cognome)."""
    return " ".join(sorted(_normalize_identity_text(value).split()))


def _is_referente_rdc(request) -> bool:
    """La persona è nella lista «Referenti RDC / segnalazione cliente» di Configurazione.

    Confronto per nominativo (in qualunque ordine nome/cognome) o per email.
    Calcolato una volta per richiesta.
    """
    cached = getattr(request, "_anomalie_referente_rdc", None)
    if cached is not None:
        return cached
    esito = False
    try:
        lista = _load_anomalie_lists().get("referenti_rdc") or []
    except Exception:
        lista = []
    if lista:
        voci = {_chiave_persona(v) for v in lista if v}
        mie = {_chiave_persona(n) for n in _request_name_norms(request)}
        email = _current_user_identity(request).get("email_norm") or ""
        if email:
            mie.add(_chiave_persona(email))
        esito = bool(voci & {m for m in mie if m})
    request._anomalie_referente_rdc = esito
    return esito


def _op_ha_rdc_o_cliente(op_title: str) -> bool:
    """L'OP ha almeno un'anomalia da aprire RDC o da segnalare al cliente."""
    if not op_title or not _has_table("anomalie"):
        return False
    try:
        rows = _fetch_all_dict(
            "SELECT COUNT(*) AS n FROM anomalie "
            "WHERE LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) = LOWER(%s) "
            "AND (COALESCE(aprire_rdc, 0) = 1 OR COALESCE(segnalare_cliente, 0) = 1)",
            [op_title],
        )
        return bool(rows and int(rows[0].get("n") or 0) > 0)
    except Exception:
        return False


def _op_ha_anomalie(op_title: str) -> bool:
    """L'OP ha almeno un'anomalia (la qualità le vede tutte)."""
    if not op_title or not _has_table("anomalie"):
        return False
    try:
        rows = _fetch_all_dict(
            "SELECT COUNT(*) AS n FROM anomalie WHERE LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) = LOWER(%s)",
            [op_title],
        )
        return bool(rows and int(rows[0].get("n") or 0) > 0)
    except Exception:
        return False


def _car_segnalato_su_op(request, op_title: str) -> bool:
    """Chi guarda è fra i CAR a cui il capocommessa ha segnalato un'anomalia dell'OP."""
    if not op_title or not _has_table("anomalie"):
        return False
    try:
        from anomalie.incaricati import op_incaricato

        if op_title.strip().lower() in op_incaricato(request):
            return True
    except Exception:
        logger.warning("anomalie: OP affidati non letti", exc_info=True)
    mie = {_chiave_persona(n) for n in _request_name_norms(request)}
    if not mie:
        return False
    try:
        from anomalie.automazioni_service import separa_car_scelti
        from anomalie.quality_models import AnomaliaSchedaQualita

        ids = [int(r["id"]) for r in _fetch_all_dict(
            "SELECT id FROM anomalie WHERE LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) = LOWER(%s)", [op_title])]
        for nomi in AnomaliaSchedaQualita.objects.filter(anomalia_id__in=ids, segnala_car=True).values_list(
                "car_segnalati", flat=True):
            if mie & {_chiave_persona(n) for n in separa_car_scelti(nomi)}:
                return True
    except Exception:
        logger.warning("anomalie: CAR segnalati dell'OP non letti", exc_info=True)
    return False


def _persona_in_carico_su_op(request, op_title: str) -> bool:
    """Un'anomalia aperta dell'OP è in carico proprio a chi guarda («Poi passa a», compito da
    verificare, tabella «Chi ha in carico»): stessa regola dell'elenco OP (``_in_carico_per_op``),
    altrimenti l'OP compare in elenco ma non si apre."""
    me = _request_legacy_user_id(request)
    if me is None or not op_title or not _has_table("anomalie"):
        return False
    try:
        from anomalie import decisione_qualita as dq

        righe = _fetch_all_dict(
            "SELECT * FROM anomalie WHERE COALESCE(chiudere, 0) = 0 "
            "AND LOWER(LTRIM(RTRIM(CAST(ex_op_nominativo AS NVARCHAR(200))))) = LOWER(%s)", [op_title.strip()])
        info = dq.info_per_anomalie([r["id"] for r in righe])
        return any(f"p:{me}" in dq.ruoli_in_carico(r, info.get(r["id"])) for r in righe)
    except Exception:
        logger.warning("anomalie: «in carico» dell'OP non letto", exc_info=True)
        return False


def _op_role_codes_da_persone(request, capocommessa, incaricato) -> list[str]:
    """Ruoli (CC/CAR) che la persona ricopre su un OP, dai campi già letti."""
    current_name_norms = _request_name_norms(request)
    if not current_name_norms:
        return []

    matched_roles: list[str] = []
    role_to_people = {
        AnomalieRoleType.CAPO_COMMESSA: capocommessa,
        AnomalieRoleType.CAR: incaricato,
    }
    for role_code, raw_people in role_to_people.items():
        tokens = _split_people_tokens(str(raw_people or ""))
        if not tokens:
            continue
        token_norms = {_normalize_identity_text(t) for t in tokens}
        if current_name_norms.intersection(token_norms):
            matched_roles.append(role_code)

    return matched_roles


def _anomalie_role_access_level_for_codes(role_codes: list[str]) -> str:
    matched_roles = [str(role_code or "").strip() for role_code in role_codes if str(role_code or "").strip()]
    if not matched_roles:
        return AnomalieAccessLevel.NONE
    levels = list(
        AnomalieRoleAccessRule.objects.filter(
            role_type__in=matched_roles, ruolo_operativo__isnull=True
        ).values_list("access_level", flat=True)
    )
    return _max_anomalie_access_level(levels)


def _op_role_access_level_for_current_user(request, op_id: str) -> str:
    return _anomalie_role_access_level_for_codes(_op_role_codes_for_current_user(request, op_id))


# ─── Permessi per OP con il sistema dei ruoli ───────────────────────────────
# La matrice decide l'ambito di «vedere» e «modificare» sulle anomalie:
#   «tutti»  → ogni OP;
#   «team»   → gli OP dove capocommessa/CAR o chi ha aperto un'anomalia è la
#              persona o qualcuno del suo team;
#   «propri» → solo gli OP della persona (capocommessa/CAR o anomalie aperte da lei).
# Chi è capocommessa/CAR dell'OP lo vede sempre e lo modifica secondo le regole
# CC/CAR del modulo; chi ha aperto un'anomalia vede sempre il suo OP.


def _nomi_norm_di_utenti(legacy_ids) -> frozenset[str]:
    """Nomi normalizzati («Nome Cognome» e «Cognome Nome») di un insieme di utenti legacy."""
    ids = {int(i) for i in legacy_ids if i}
    if not ids:
        return frozenset()
    names: set[str] = set()
    try:
        for nome in UtenteLegacy.objects.filter(id__in=ids).values_list("nome", flat=True):
            if nome:
                names.add(_normalize_identity_text(nome))
        for nome, cognome in AnagraficaDipendente.objects.filter(utente_id__in=ids).values_list("nome", "cognome"):
            nome, cognome = str(nome or "").strip(), str(cognome or "").strip()
            if nome and cognome:
                names.add(_normalize_identity_text(f"{nome} {cognome}"))
                names.add(_normalize_identity_text(f"{cognome} {nome}"))
    except DatabaseError:
        logger.warning("anomalie: nomi del team non risolti", exc_info=True)
    return frozenset(n for n in names if n)


def _ambito_anomalie(request, azione: str):
    """``None`` = tutti gli OP; altrimenti ``(utenti.id ammessi, loro nomi normalizzati)``.

    Insiemi vuoti = azione non concessa dalla matrice.
    """
    cache = request.__dict__.setdefault("_anomalie_ambiti", {})
    if azione not in cache:
        from core.permessi import utenti_visibili

        ids = utenti_visibili(request, "anomalie", azione)
        cache[azione] = None if ids is None else (frozenset(ids), _nomi_norm_di_utenti(ids))
    return cache[azione]


def _request_legacy_user_id(request) -> int | None:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    return int(legacy_user.id) if legacy_user and getattr(legacy_user, "id", None) else None


def _persone_op_norm(capocommessa, incaricato) -> set[str]:
    return {
        _normalize_identity_text(t)
        for raw in (capocommessa, incaricato)
        for t in _split_people_tokens(str(raw or ""))
    }


def _ambito_copre_op(request, azione: str, capocommessa, incaricato, creatori) -> bool:
    ambito = _ambito_anomalie(request, azione)
    if ambito is None:
        return True
    ids, nomi = ambito
    if not ids:
        return False
    return bool(_persone_op_norm(capocommessa, incaricato) & nomi) or bool(set(creatori) & ids)


def _vede_op_ruoli(request, capocommessa, incaricato, creatori) -> bool:
    """Visibilità di un OP con il sistema dei ruoli (dati dell'OP già letti)."""
    if _op_role_codes_da_persone(request, capocommessa, incaricato):
        return True
    me = _request_legacy_user_id(request)
    if me is not None and me in set(creatori):
        return True
    return (
        _ambito_copre_op(request, "vedere", capocommessa, incaricato, creatori)
        or _ambito_copre_op(request, "modificare", capocommessa, incaricato, creatori)
    )


def _in_autorizzati_modifica(request) -> bool:
    """Chi è in «Utenti extra autorizzati modifica» della Configurazione liste (nome o email)."""
    lists = _load_anomalie_lists()
    elenco = lists.get("autorizzati_modifica", []) if isinstance(lists, dict) else []
    if not elenco:
        return False
    nomi = set(_current_user_name_norms(request))
    identity = _current_user_identity(request)
    if identity.get("name_norm"):
        nomi.add(identity["name_norm"])
    email = str(getattr(request.user, "email", "") or "").strip()
    if email:
        nomi.add(_normalize_identity_text(email))
    return bool(nomi & {_normalize_identity_text(v) for v in elenco})


def _modifica_op_extra(request) -> bool:
    """«Modifica OP» su ogni OP del portale: Configurazione liste (gestione o utenti extra autorizzati)."""
    return _can_manage_anomalie_config(request) or _in_autorizzati_modifica(request)


def _puo_modifica_op(request, row: dict | None, *, extra: bool | None = None, affidati: set | None = None) -> bool:
    """«Modifica OP» (dati e numero) di un OP creato dal portale: il controllore che l'ha inserito, il
    capocommessa dell'OP (anche affidato con «Cambia capocommessa») e chi ha i permessi in Configurazione liste."""
    from . import modifica_op as mo

    if not row or not mo.is_op_locale(row.get(OP_ITEM_ID_COL, row.get("item_id"))):
        return False
    if mo.puo_modificare(request, row):
        return True
    if extra if extra is not None else _modifica_op_extra(request):
        return True
    if AnomalieRoleType.CAPO_COMMESSA in _op_role_codes_da_persone(request, _row_capocommessa(row), row.get("incaricato")):
        return True
    titolo = str(row.get("title") or row.get("op_title") or "").strip().lower()
    if affidati is None:
        try:
            from .incaricati import op_incaricato

            affidati = op_incaricato(request, ruoli={"cc"})
        except Exception:
            affidati = set()
    return bool(titolo) and titolo in affidati


def _modifica_op_ruoli(request, capocommessa, incaricato, creatori) -> bool:
    """Modifica delle anomalie di un OP con il sistema dei ruoli."""
    ruoli = _op_role_codes_da_persone(request, capocommessa, incaricato)
    if ruoli and _access_level_at_least(
        _anomalie_role_access_level_for_codes(ruoli), AnomalieAccessLevel.EDIT_ASSIGNED
    ):
        return True
    return _ambito_copre_op(request, "modificare", capocommessa, incaricato, creatori)


def _op_car_di_fase(request) -> set[str]:
    """OP (minuscoli) di cui chi guarda è il CAR di una fase (memo per richiesta)."""
    if not hasattr(request, "_anomalie_op_car_fase"):
        try:
            from anomalie.fasi import op_della_persona

            request._anomalie_op_car_fase = op_della_persona(_request_legacy_user_id(request))
        except Exception:
            logger.warning("anomalie: OP delle fasi non letti", exc_info=True)
            request._anomalie_op_car_fase = set()
    return request._anomalie_op_car_fase


def _modifica_da_car_di_fase(request, op_id) -> bool:
    """Il CAR di una fase modifica l'OP con la stessa regola CC/CAR che vale per il CAR dell'OP."""
    return str(op_id or "").strip().lower() in _op_car_di_fase(request) and _access_level_at_least(
        _anomalie_role_access_level_for_codes([AnomalieRoleType.CAR]), AnomalieAccessLevel.EDIT_ASSIGNED)


def _op_persone_row(op_title: str) -> dict:
    """Capocommessa/CAR di un OP per titolo ({} se l'OP non è in ordini_produzione)."""
    if not op_title or not _has_table("ordini_produzione"):
        return {}
    try:
        rows = _fetch_all_dict(
            "SELECT TOP 1 capocomessa, incaricato FROM ordini_produzione WHERE title = %s",
            [op_title],
        )
    except Exception:
        return {}
    return rows[0] if rows else {}


def _creatori_anomalie_op(op_title: str) -> set[int]:
    """``utenti.id`` di chi ha aperto anomalie sull'OP (per titolo, copre op_lookup_id NULL)."""
    if not op_title or "created_by_user_id" not in (legacy_table_columns("anomalie") or set()):
        return set()
    try:
        rows = _fetch_all_dict(
            "SELECT DISTINCT created_by_user_id AS uid FROM anomalie "
            "WHERE LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) = LOWER(%s) AND created_by_user_id IS NOT NULL",
            [op_title],
        )
    except Exception:
        return set()
    return {int(r["uid"]) for r in rows if r.get("uid") is not None}


def _dati_op_per_permessi(op_id: str) -> tuple:
    op_title = _safe_text(op_id, 100) or ""
    row = _op_persone_row(op_title)
    return _row_capocommessa(row), row.get("incaricato"), _creatori_anomalie_op(op_title)


def _can_create_anomalie_for_op(request, op_id: str) -> bool:
    """Aprire segnalazioni su un OP: chi può modificarlo o, con i ruoli accesi, chi
    ha «creare» sulle anomalie (la segnalazione nasce sua, la decisione resta del
    capocommessa)."""
    if _can_edit_anomalie_for_op(request, op_id):
        return True
    from core.permessi import decisione, sistema_ruoli_attivo

    return bool(sistema_ruoli_attivo() and decisione(request, "anomalie", "creare").consentito)


def _is_creatore_anomalia(request, local_id: int) -> bool:
    me = _request_legacy_user_id(request)
    if me is None or "created_by_user_id" not in (legacy_table_columns("anomalie") or set()):
        return False
    try:
        rows = _fetch_all_dict("SELECT TOP 1 created_by_user_id AS uid FROM anomalie WHERE id = %s", [int(local_id)])
    except Exception:
        return False
    return bool(rows and rows[0].get("uid") is not None and int(rows[0]["uid"]) == me)


def _can_attach_anomalia(request, local_id: int, op_id: str) -> bool:
    """Allegati di un'anomalia: chi modifica l'OP, chi l'ha aperta (foto del controllo)
    o chi ha un compito affidato su di lei."""
    if _can_edit_anomalie_for_op(request, op_id) or _is_creatore_anomalia(request, local_id):
        return True
    # Chi ha (o ha avuto) un compito su questa anomalia allega la prova di cosa ha fatto.
    me = _request_legacy_user_id(request)
    if me is None:
        return False
    try:
        from anomalie.quality_models import AnomaliaCompito

        return AnomaliaCompito.objects.filter(anomalia_id=int(local_id), assegnato_legacy_id=int(me)).exists()
    except Exception:
        logger.warning("allegati: compiti non letti id=%s", local_id, exc_info=True)
        return False


def _riapre_su_op(request, op_id: str) -> bool:
    """Riaprire per ruolo sull'OP: chi lo modifica o chi ne è capocommessa/CAR."""
    if _can_edit_anomalie_for_op(request, op_id):
        return True
    row = _op_persone_row(_safe_text(op_id, 100) or "")
    return bool(_op_role_codes_da_persone(request, _row_capocommessa(row), row.get("incaricato")))


def _controlli_dell_utente(request) -> set[int]:
    """Id dei controlli eseguiti dall'utente (è il controllore delle loro anomalie)."""
    from anomalie.quality_models import AnomaliaControllo

    uid = getattr(getattr(request, "user", None), "pk", None)
    if not uid:
        return set()
    return set(AnomaliaControllo.objects.filter(operatore_id=uid).values_list("pk", flat=True))


def _is_controllore_anomalia(request, local_id: int) -> bool:
    if _is_creatore_anomalia(request, local_id):
        return True
    from anomalie.quality_models import AnomaliaSegnalazioneMeta

    controlli = _controlli_dell_utente(request)
    return bool(controlli) and AnomaliaSegnalazioneMeta.objects.filter(
        anomalia_id=int(local_id), controllo_id__in=controlli
    ).exists()


def _dove_pezzi_di(local_id) -> str:
    """«Dove sono i pezzi?» indicato dal controllore (scheda qualità), "" se non c'è."""
    from anomalie.quality_models import AnomaliaSchedaQualita

    try:
        return AnomaliaSchedaQualita.objects.filter(anomalia_id=int(local_id)).values_list(
            "dove_pezzi", flat=True).first() or ""
    except Exception:
        return ""


def _salva_dove_pezzi_terzista(request, scheda, data: dict) -> None:
    """«Dove sono i pezzi?», «Segnala a terzista» e «Segnala a CAR» della decisione
    (scheda qualità). I CAR aggiunti ricevono la mail dopo il commit.

    Solo chi può modificare l'OP (come le altre scelte della decisione) e solo i
    campi presenti nel payload: i salvataggi che non li mandano non li azzerano.
    """
    if scheda is None or not any(k in data for k in ("dove_pezzi", "segnala_terzista", "segnala_car")):
        return
    if not _can_edit_anomalie_for_op(request, _safe_text(data.get("op_id"), 100)):
        return
    campi = []
    if "dove_pezzi" in data:
        dove = _safe_text(data.get("dove_pezzi"), 200) or ""
        if dove != scheda.dove_pezzi:
            scheda.dove_pezzi = dove
            campi.append("dove_pezzi")
    if "segnala_terzista" in data:
        terzista = bool(_as_bool_int(data.get("segnala_terzista")))
        if terzista != scheda.segnala_terzista:
            scheda.segnala_terzista = terzista
            campi.append("segnala_terzista")
    da_avvisare: list[str] = []
    if "segnala_car" in data:
        from anomalie.automazioni_service import separa_car_scelti

        segnala = bool(_as_bool_int(data.get("segnala_car")))
        scelti = separa_car_scelti(data.get("car_segnalati")) if segnala else []
        segnala = segnala and bool(scelti)
        from core.naming import chiave_persona

        prima = {chiave_persona(n) for n in separa_car_scelti(scheda.car_segnalati)} if scheda.segnala_car else set()
        # Mail solo ai CAR aggiunti ora: risalvare la stessa decisione non rimanda nulla
        # (anche se il nominativo salvato è in un altro ordine, es. «Mario Rossi» / «ROSSI MARIO»).
        da_avvisare = [n for n in scelti if chiave_persona(n) not in prima]
        testo = "; ".join(scelti)[:500]
        if segnala != scheda.segnala_car or testo != scheda.car_segnalati:
            scheda.segnala_car = segnala
            scheda.car_segnalati = testo
            campi += ["segnala_car", "car_segnalati"]
        if da_avvisare:
            scheda.car_segnalati_il = dj_tz.now()
            campi.append("car_segnalati_il")
    if campi:
        scheda.save(update_fields=[*campi, "updated_at"])
    if da_avvisare:
        _programma_mail_segnala_car(request, scheda, data, da_avvisare)


def _salva_passa_a(request, scheda, data: dict, local_id) -> None:
    """«Poi passa a» della decisione (anomalie/passa_a.py): solo chi modifica l'OP e
    solo se il payload lo manda. Chi riceve l'anomalia è avvisato dopo il commit."""
    if scheda is None or "passa_a" not in data:
        return
    if not _can_edit_anomalie_for_op(request, _safe_text(data.get("op_id"), 100)):
        return
    from anomalie import passa_a
    from anomalie.qualita_views import _chi, _riga

    row = _riga(int(local_id)) or {}
    chi = _chi(request)
    dest = passa_a.salva(scheda, data, avanzamento=str(row.get("avanzamento") or ""),
                         chiusa=bool(row.get("chiudere")), chi=chi)
    if not dest:
        return
    from anomalie.qualita_views import _timeline

    _timeline(request, int(local_id), str(row.get("ex_op_nominativo") or "").strip(), "passa_a",
              note=f"Passa a {passa_a.etichetta(dest, scheda.passa_a_nome)}", new=str(row.get("avanzamento") or ""))
    nota = _safe_text(data.get("note"), 300) or ""
    legacy = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    io_id = int(legacy.id) if legacy else None
    transaction.on_commit(lambda: passa_a.avvisa(local_id=int(local_id), dest=dest, chi=chi, nota=nota, escludi=io_id))


def _programma_mail_segnala_car(request, scheda, data: dict, car: list[str]) -> None:
    """Mail «Segnala a CAR» dopo il commit del salvataggio (mai bloccante)."""
    from anomalie.automazioni_service import _etichetta_decisione, invia_segnalazione_car

    op_id = _safe_text(data.get("op_id"), 100) or ""
    identity = _current_user_identity(request)
    deciso_da = identity.get("name") or request.user.get_full_name() or request.user.username
    decisione = _etichetta_decisione({
        "chiudere": _as_bool_int(data.get("chiudere")),
        "avanzamento": _safe_text(data.get("avanzamento"), 100),
        "aprire_rdc": _as_bool_int(data.get("aprire_rdc")),
        "numero_rdc": _safe_text(data.get("numero_rdc"), 100),
        "segnalare_cliente": _as_bool_int(data.get("segnalare")),
    })
    if scheda.segnala_terzista:
        decisione += " · Segnalare al terzista"
    kwargs = {
        "anomalia_id": scheda.anomalia_id, "op_id": op_id, "car": car,
        "seriale": _safe_text(data.get("sn"), 200) or "",
        "descrizione": _safe_text(data.get("desc")) or "",
        "decisione": decisione, "note": _safe_text(data.get("note")) or "",
        "dove_pezzi": scheda.dove_pezzi, "deciso_da": deciso_da,
    }

    def _invia():
        try:
            esito = invia_segnalazione_car(**kwargs)
            log_action(request, "anomalia_segnala_car", "anomalie", {
                "local_id": scheda.anomalia_id, "op_id": op_id, "car": car, **esito,
            })
        except Exception:
            logger.warning("segnala CAR: invio fallito anomalia=%s", scheda.anomalia_id, exc_info=True)

    transaction.on_commit(_invia)


def _extra_decisione_per_mail(local_id, data: dict) -> dict:
    """Terzista, CAR segnalati e «Segnalato» per la mail di riepilogo.

    La scheda si aggiorna dopo che il salvataggio ha accodato la mail: i valori
    appena scelti si prendono dal payload, il resto (e «Segnalato») dalla scheda.
    """
    out = {"segnala_terzista": False, "car_segnalati": [], "segnalato_cliente": None, "segnalato_terzista": None}
    try:
        from anomalie.automazioni_service import separa_car_scelti
        from anomalie.quality_models import AnomaliaSchedaQualita

        scheda = AnomaliaSchedaQualita.objects.filter(anomalia_id=int(local_id)).first() if local_id else None
        if scheda is not None:
            out["segnala_terzista"] = bool(scheda.segnala_terzista)
            out["car_segnalati"] = separa_car_scelti(scheda.car_segnalati) if scheda.segnala_car else []
            out["segnalato_cliente"] = _segnalato_payload(scheda.segnalato_cliente_il, scheda.segnalato_cliente_da)
            out["segnalato_terzista"] = _segnalato_payload(scheda.segnalato_terzista_il, scheda.segnalato_terzista_da)
        if "segnala_terzista" in data:
            out["segnala_terzista"] = bool(_as_bool_int(data.get("segnala_terzista")))
        if "segnala_car" in data:
            out["car_segnalati"] = (separa_car_scelti(data.get("car_segnalati"))
                                    if _as_bool_int(data.get("segnala_car")) else [])
        if not _as_bool_int(data.get("segnalare")):
            out["segnalato_cliente"] = None
        if not out["segnala_terzista"]:
            out["segnalato_terzista"] = None
    except Exception:
        logger.warning("anomalie: dati decisione per la mail non letti id=%s", local_id, exc_info=True)
    return out


@login_required
def api_misura_cmm_aggiungi(request):
    """«+ Aggiungi» dei pannelli delle quote: la misura di un report CMM dell'OP entra nelle misure dell'anomalia
    aperta, con il legame alla quota. Vale per chi può modificare le anomalie dell'OP; resta nel registro attività."""
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        local_id, report_id, indice = int(data.get("local_id")), int(data.get("report")), int(data.get("indice"))
    except Exception:
        return _json_error("Dati non validi", status=400)
    rows = _fetch_all_dict("SELECT * FROM anomalie WHERE id = %s", [local_id]) if _has_table("anomalie") else []
    if not rows:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(rows[0].get("ex_op_nominativo") or "").strip()
    if not _can_edit_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato", status=403)
    if _as_bool_int(rows[0].get("chiudere")):
        return _json_error("L'anomalia è chiusa: riaprila per aggiungere una misura", status=400)

    from anomalie.dettaglio_controllo import MAX_MISURE, frase_misura, normalizza
    from anomalie.qualita_service import sync_da_anomalia
    from produzione.models import MisuraCMM
    from produzione.segnalazioni import misura_per_scheda

    misura = MisuraCMM.objects.filter(report_id=report_id, indice=indice).select_related("report").first()
    stesso_op = lambda a, b: re.sub(r"[^A-Z0-9]", "", str(a).upper()) == re.sub(r"[^A-Z0-9]", "", str(b).upper())  # noqa: E731
    if misura is None or not stesso_op(misura.report.op, op_id):
        return _json_error("La quota non è in un report CMM di questo OP", status=400)
    nuova = misura_per_scheda(misura)
    with transaction.atomic():
        scheda = sync_da_anomalia(local_id)
        if scheda is None:
            return _json_error("Scheda dell'anomalia non disponibile", status=500)
        dettaglio = dict(scheda.dettaglio_controllo or {})
        if dettaglio.get("tipo") not in (None, "", "misura"):
            return _json_error("Questa anomalia descrive un difetto o dei documenti, non delle misure", status=400)
        misure = list(dettaglio.get("misure") or [])
        if any((m.get("cmm") or {}).get("q") == nuova["cmm"]["q"] and (m.get("cmm") or {}).get("r") == nuova["cmm"]["r"] for m in misure):
            return _json_error("La quota è già in questa anomalia", status=400)
        if len(misure) >= MAX_MISURE:
            return _json_error(f"L'anomalia ha già {MAX_MISURE} misure: apri una segnalazione nuova", status=400)
        dettaglio.update(tipo="misura", misure=misure + [nuova])
        scheda.dettaglio_controllo = normalizza(dettaglio)
        scheda.save(update_fields=["dettaglio_controllo", "updated_at"])
    frase = frase_misura(nuova)
    try:
        log_action(request, "anomalia_misura_cmm_aggiunta", "anomalie",
                   {"local_id": local_id, "op_id": op_id, "report_cmm": report_id, "quota": nuova["cmm"]["q"]})
    except Exception:
        logger.exception("api_misura_cmm_aggiungi: registro attività non scritto")
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action

        identity = _current_user_identity(request)
        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        log_anomalia_portal_action(
            anomalia_id=local_id, op_id=op_id, action="misura_cmm", user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=_safe_text(identity.get("name") or request.user.get_full_name() or request.user.username, 200) or "",
            note=f"Aggiunta dal report CMM ({misura.report.seriale or misura.report.file}): {frase}"[:500],
            ip_address=_client_ip(request), user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
    except Exception:
        logger.warning("api_misura_cmm_aggiungi: timeline log fallita id=%s", local_id, exc_info=True)
    return JsonResponse({"success": True, "frase": frase, "misure": len(misure) + 1})


def _segnalato_payload(il, da: str) -> dict | None:
    """«Segnalato» per la pagina: ``None`` se non spuntato, altrimenti quando e chi."""
    if not il:
        return None
    return {"il": dj_tz.localtime(il).strftime("%d/%m/%Y %H:%M"), "da": da or ""}


SEGNALATO_A = {"cliente": "al cliente", "terzista": "al terzista"}


@login_required
def api_segnalato(request):
    """Spunta «Segnalato» (cliente o terzista) della decisione.

    Registra solo quando e chi: nessuna mail di aggiornamento, nessun passaggio
    dalla coda delle conferme (per questo non passa da ``api_salva``). Si spunta
    solo se la decisione salvata chiede di segnalare a quel destinatario; vale
    anche su un'anomalia già chiusa (la segnalazione può arrivare dopo).
    """
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        local_id = int(data.get("local_id"))
    except Exception:
        return _json_error("local_id non valido", status=400)
    chi = str(data.get("chi") or "").strip()
    if chi not in SEGNALATO_A:
        return _json_error("Destinatario non valido", status=400)
    acceso = bool(_as_bool_int(data.get("segnalato")))
    rows = _fetch_all_dict("SELECT TOP 1 * FROM anomalie WHERE id = %s", [local_id]) if _has_table("anomalie") else []
    if not rows:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(rows[0].get("ex_op_nominativo") or "").strip()
    if not _can_edit_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato", status=403)

    from anomalie.qualita_service import sync_da_anomalia

    with transaction.atomic():
        scheda = sync_da_anomalia(local_id)
        if scheda is None:
            return _json_error("Scheda dell'anomalia non disponibile", status=500)
        richiesto = bool(rows[0].get("segnalare_cliente")) if chi == "cliente" else scheda.segnala_terzista
        if acceso and not richiesto:
            etichetta = "Segnalare al cliente" if chi == "cliente" else "Segnala a terzista"
            return _json_error(f"Prima spunta «{etichetta}» e salva la decisione", status=400)
        identity = _current_user_identity(request)
        chi_utente = _safe_text(identity.get("name") or request.user.get_full_name() or request.user.username, 200) or ""
        setattr(scheda, f"segnalato_{chi}_il", dj_tz.now() if acceso else None)
        setattr(scheda, f"segnalato_{chi}_da", chi_utente if acceso else "")
        scheda.save(update_fields=[f"segnalato_{chi}_il", f"segnalato_{chi}_da", "updated_at"])

    nota = f"Segnalato {SEGNALATO_A[chi]}" if acceso else f"Tolta la spunta «Segnalato {SEGNALATO_A[chi]}»"
    try:
        log_action(request, "anomalia_segnalato", "anomalie",
                   {"local_id": local_id, "op_id": op_id, "chi": chi, "segnalato": acceso})
    except Exception:
        logger.exception("api_segnalato: registro attività non scritto")
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action

        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        log_anomalia_portal_action(
            anomalia_id=local_id, op_id=op_id, action="segnalato", user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=chi_utente, note=nota,
            ip_address=_client_ip(request), user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
    except Exception:
        logger.warning("api_segnalato: timeline log fallita id=%s", local_id, exc_info=True)
    return JsonResponse({
        "success": True,
        "segnalato": _segnalato_payload(getattr(scheda, f"segnalato_{chi}_il"), getattr(scheda, f"segnalato_{chi}_da")),
    })


def _segna_eliminabili(request, rows: list[dict], raw_by_id: dict, autori: dict, op_title: str) -> None:
    """``can_elimina`` (solo chi l'ha inserita) e ``can_sposta`` («Taglia»: chi l'ha
    inserita o chi modifica l'OP), finché l'anomalia non ha avanzamenti."""
    from . import controllo_service as cs
    from .elimina_sposta import ids_con_avanzamenti

    for r in rows:
        r["can_elimina"] = False
        r["can_sposta"] = False
    ids = [r.get("local_id") for r in rows if r.get("local_id") is not None]
    if not ids:
        return
    me = _request_legacy_user_id(request)
    edit_op = _can_edit_anomalie_for_op(request, op_title) if op_title else False
    if me is None and not edit_op:
        return
    bloccate = ids_con_avanzamenti(ids)
    for r in rows:
        lid = r.get("local_id")
        raw = raw_by_id.get(lid) or {}
        if lid is None or lid in bloccate or cs.riga_gestita(raw):
            continue
        autore = autori.get(lid)
        mia = me is not None and autore is not None and int(autore) == me
        r["can_elimina"] = mia
        r["can_sposta"] = mia or edit_op


def _anomalia_da_body(request):
    """``(local_id, data, riga, errore)`` per le API che agiscono su una sola anomalia."""
    if request.method != "POST":
        return None, {}, None, _json_error("Metodo non consentito", status=405)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        local_id = int(data.get("local_id"))
    except Exception:
        return None, {}, None, _json_error("local_id non valido", status=400)
    from .elimina_sposta import riga

    row = riga(local_id) if _has_table("anomalie") else None
    if row is None:
        return local_id, data, None, _json_error("Anomalia non trovata", status=404)
    return local_id, data, row, None


@login_required
def api_anomalie_elimina(request):
    """Elimina una singola anomalia: solo chi l'ha inserita e solo senza avanzamenti."""
    from .elimina_sposta import elimina, motivi_avanzamento, testo_motivi

    local_id, _data, row, err = _anomalia_da_body(request)
    if err:
        return err
    if not _is_creatore_anomalia(request, local_id):
        return _json_error("Elimina l'anomalia solo chi l'ha inserita", status=403)
    motivi = motivi_avanzamento(local_id, row)
    from .conversazione import messaggi_di_altri

    if messaggi_di_altri(local_id, request.user.pk):
        motivi.append("altri ci hanno già scritto nella conversazione")
    if motivi:
        return _json_error(f"Non si può più eliminare: {testo_motivi(motivi)}", status=409)
    try:
        istantanea = elimina(local_id)
    except DatabaseError as exc:
        logger.exception("api_anomalie_elimina: id=%s", local_id)
        return _json_error(f"Eliminazione non riuscita: {exc}", status=500)
    try:
        log_action(request, "anomalia_eliminata", "anomalie", istantanea)
    except Exception:
        logger.warning("api_anomalie_elimina: audit non scritto id=%s", local_id, exc_info=True)
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action

        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        log_anomalia_portal_action(
            anomalia_id=local_id, op_id=istantanea.get("op_id") or "", action="elimina", user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=_current_user_identity(request).get("name") or request.user.username,
            note=str(istantanea.get("descrizione") or "")[:500], ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            payload={"seriale": istantanea.get("seriale") or "", "descrizione": str(istantanea.get("descrizione") or "")[:500]},
        )
    except Exception:
        logger.warning("api_anomalie_elimina: registro attività non scritto id=%s", local_id, exc_info=True)
    return JsonResponse({"success": True, "local_id": local_id, "controllo_id": istantanea.get("controllo_id")})


@login_required
def api_anomalie_sposta(request):
    """«Taglia»: sposta l'anomalia su un altro S/N dello stesso OP o di un altro OP.

    Chi l'ha inserita o chi modifica l'OP di partenza, con il permesso di aprire
    segnalazioni sull'OP di arrivo; solo finché non ci sono avanzamenti.
    """
    from .controllo_views import _op_esiste
    from .elimina_sposta import motivi_avanzamento, sposta, testo_motivi
    from .seriali import etichetta_blocco, normalizza_voci

    local_id, data, row, err = _anomalia_da_body(request)
    if err:
        return err
    op_da = str(row.get("ex_op_nominativo") or "").strip()
    if not (_is_creatore_anomalia(request, local_id) or _can_edit_anomalie_for_op(request, op_da)):
        return _json_error("Sposta l'anomalia chi l'ha inserita o chi gestisce l'OP", status=403)
    motivi = motivi_avanzamento(local_id, row)
    if motivi:
        return _json_error(f"Non si può più spostare: {testo_motivi(motivi)}", status=409)
    op_dest = _safe_text(data.get("op_id"), 100) or op_da
    raw_sn = data.get("seriali")
    voci = normalizza_voci(raw_sn if isinstance(raw_sn, list) else [raw_sn or ""])
    if not voci:
        return _json_error("Indica il S/N di destinazione")
    stesso_op = op_dest.lower() == op_da.lower()
    if not stesso_op:
        if not _op_esiste(op_dest):
            return _json_error(f"OP «{op_dest}» non trovato", status=404)
        if not _can_create_anomalie_for_op(request, op_dest):
            return _json_error(f"Non puoi inserire anomalie sull'OP «{op_dest}»", status=403)
    elif etichetta_blocco(voci).lower() == str(row.get("seriale") or "").lower():
        return _json_error("L'anomalia è già su questo S/N")
    try:
        esito = sposta(local_id, op_dest=op_dest, op_dest_item_id=data.get("op_item_id"), voci=voci)
    except DatabaseError as exc:
        logger.exception("api_anomalie_sposta: id=%s", local_id)
        return _json_error(f"Spostamento non riuscito: {exc}", status=500)

    identity = _current_user_identity(request)
    chi = identity.get("name") or request.user.username
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    da, a = esito["da"], esito["a"]
    if esito["cambia_op"]:
        nota = f"Spostata dall'OP {da['op_id']} (S/N {da['seriale']}) all'OP {a['op_id']} (S/N {a['seriale']})"
    else:
        nota = f"Spostata da S/N {da['seriale']} a S/N {a['seriale']}"
    try:
        log_action(request, "anomalia_spostata", "anomalie", {"local_id": local_id, **esito})
    except Exception:
        logger.exception("api_anomalie_sposta: registro attività non scritto")
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action, register_pending_update

        log_anomalia_portal_action(
            anomalia_id=local_id, op_id=a["op_id"], action="spostata", user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None, user_display=chi, note=nota,
            ip_address=_client_ip(request), user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
        if esito["cambia_op"]:
            # Il capocommessa del nuovo OP la riceve nel riepilogo delle modifiche.
            register_pending_update(op_id=a["op_id"], op_nominativo=a["op_id"], modified_by=chi, update_row={
                "id": local_id, "seriale": a["seriale"], "avanzamento": esito["avanzamento"],
                "descrizione": esito["descrizione"], "dove_pezzi": _dove_pezzi_di(local_id),
                "note": nota, "aprire_rdc": False, "segnalare": False, "chiudere": False,
                "modified_by": chi, "modified_by_legacy_id": int(legacy_user.id) if legacy_user else None,
            })
    except Exception:
        logger.warning("api_anomalie_sposta: timeline/riepilogo non scritti id=%s", local_id, exc_info=True)
    return JsonResponse({"success": True, "local_id": local_id, "nota": nota, **esito})


def _segna_dove_pezzi_terzista(rows: list[dict]) -> None:
    """``dove_pezzi`` e ``segnala_terzista`` dalla scheda qualità di ogni riga."""
    from anomalie.quality_models import AnomaliaSchedaQualita

    per_id = {}
    for r in rows:
        r["dove_pezzi"] = ""
        r["segnala_terzista"] = False
        r["segnala_car"] = False
        r["car_segnalati"] = []
        r["dettaglio_righe"] = []
        r["tipo_difetto"] = ""
        r["segnalato_cliente"] = None
        r["segnalato_terzista"] = None
        if r.get("local_id"):
            try:
                per_id[int(r["local_id"])] = r
            except (TypeError, ValueError):
                pass
    if not per_id:
        return
    dettagli: dict[int, dict] = {}
    try:
        schede = AnomaliaSchedaQualita.objects.filter(anomalia_id__in=list(per_id)).values_list(
            "anomalia_id", "dove_pezzi", "segnala_terzista", "segnala_car", "car_segnalati",
            "dettaglio_controllo", "tipo_difetto__nome",
            "segnalato_cliente_il", "segnalato_cliente_da", "segnalato_terzista_il", "segnalato_terzista_da",
        )
        from anomalie.automazioni_service import separa_car_scelti
        from anomalie.dettaglio_controllo import frasi

        for aid, dove, terzista, car, car_nomi, dettaglio, difetto, cli_il, cli_da, ter_il, ter_da in schede:
            per_id[aid]["segnalato_cliente"] = _segnalato_payload(cli_il, cli_da)
            per_id[aid]["segnalato_terzista"] = _segnalato_payload(ter_il, ter_da)
            per_id[aid]["dove_pezzi"] = dove or ""
            per_id[aid]["segnala_terzista"] = bool(terzista)
            per_id[aid]["segnala_car"] = bool(car)
            per_id[aid]["car_segnalati"] = separa_car_scelti(car_nomi) if car else []
            per_id[aid]["dettaglio_righe"] = frasi(dettaglio or {})
            per_id[aid]["tipo_difetto"] = difetto or ""
            dettagli[aid] = dettaglio or {}
    except Exception:
        logger.warning("anomalie: dove sono i pezzi / terzista non letti", exc_info=True)
    try:
        from anomalie.fasi import segna_misure_precedenti

        segna_misure_precedenti(rows, dettagli)
    except Exception:
        logger.warning("anomalie: misure delle fasi precedenti non lette", exc_info=True)
    try:
        # Legame con i report CMM (Controllo dimensionale): prospetto della quota e quote fuori del pezzo / dell'OP.
        from produzione.segnalazioni import per_gestione

        per_gestione(rows, dettagli)
    except Exception:
        logger.warning("anomalie: quote CMM non collegate", exc_info=True)


def _in_carico_per_op(request) -> dict:
    """Anomalie aperte di tutti gli OP, con i dati di «in carico», per l'elenco OP.

    ``{"per_op": {chiave: [(riga, info)]}, "car_ops": {titolo minuscolo}}``: la
    chiave è ``id:<op_lookup_id>`` o ``t:<titolo minuscolo>``.
    """
    from anomalie import decisione_qualita as dq

    out = {"per_op": {}, "car_ops": set()}
    if not _has_table("anomalie"):
        return out
    cols = legacy_table_columns("anomalie") or set()
    voluti = ("id", "op_lookup_id", "ex_op_nominativo", "chiudere", "aprire_rdc", "numero_rdc", "segnalare_cliente",
              "note_capocommessa", "avanzamento", "created_by_user_id", "modified_datetime")
    try:
        righe = _fetch_all_dict(
            f"SELECT {', '.join(c for c in voluti if c in cols)} FROM anomalie WHERE COALESCE(chiudere, 0) = 0")
    except Exception:
        logger.warning("anomalie: anomalie aperte per «in carico» non lette", exc_info=True)
        return out
    info = dq.info_per_anomalie([r["id"] for r in righe if r.get("id") is not None])
    mie = {_chiave_persona(n) for n in _request_name_norms(request)}
    for r in righe:
        i = info.get(r.get("id"))
        titolo = str(r.get("ex_op_nominativo") or "").strip().lower()
        chiave = f"id:{r['op_lookup_id']}" if r.get("op_lookup_id") is not None else f"t:{titolo}"
        out["per_op"].setdefault(chiave, []).append((r, i))
        if i and i.get("car_assegnati") and mie & {_chiave_persona(n) for n in i["car_assegnati"]}:
            out["car_ops"].add(titolo)
    try:
        from anomalie.incaricati import op_incaricato

        out["car_ops"] |= op_incaricato(request)
    except Exception:
        logger.warning("anomalie: OP affidati non letti", exc_info=True)
    # Persona indicata nella tabella «Chi ha in carico l'anomalia»: vede quegli OP.
    me = _request_legacy_user_id(request)
    if me is not None:
        for r in righe:
            if f"p:{me}" in dq.ruoli_in_carico(r, info.get(r.get("id"))):
                out["car_ops"].add(str(r.get("ex_op_nominativo") or "").strip().lower())
    return out


def _conta_in_carico(request, carico: dict, titolo_l: str, item_id: str, capo, car) -> tuple[int, int | None]:
    """(anomalie in carico a chi guarda, giorni da cui la più vecchia è ferma)."""
    from anomalie import decisione_qualita as dq

    coppie = list(carico["per_op"].get(f"t:{titolo_l}", []))
    if item_id:
        coppie += carico["per_op"].get(f"id:{item_id}", [])
    if not coppie:
        return 0, None
    io = dq.chi_sono(request, capo, car)
    mie = [riga for riga, info in coppie if dq.in_carico_a_me(io, riga, info)]
    oggi = dj_tz.now()
    giorni = []
    for riga in mie:
        m = riga.get("modified_datetime")
        if m is None:
            continue
        if isinstance(m, str):
            try:
                m = datetime.fromisoformat(m)
            except ValueError:
                continue
        if dj_tz.is_naive(m):
            m = m.replace(tzinfo=timezone.utc)
        giorni.append(max(0, (oggi - m).days))
    return len(mie), (max(giorni) if giorni else None)


def _capo_car_di_op(op_title: str) -> tuple[str, str]:
    if not op_title or not _has_table("ordini_produzione"):
        return "", ""
    try:
        rows = _fetch_all_dict("SELECT TOP 1 capocomessa, incaricato FROM ordini_produzione WHERE title = %s", [op_title])
    except Exception:
        return "", ""
    return (str(_row_capocommessa(rows[0]) or ""), str(rows[0].get("incaricato") or "")) if rows else ("", "")


def _segna_qualita_e_carico(request, rows: list[dict], raw_by_id: dict, op_title: str) -> None:
    """Decisione qualità, richieste di informazioni, «Segnalato» del CAR e «in carico
    a me» (``in_carico_a_me``, ``ruoli_in_carico``) di ogni riga."""
    from anomalie import decisione_qualita as dq
    from anomalie.qualita_views import ruoli_risposta
    from anomalie.quality_models import AnomaliaRichiestaInfo, AnomaliaSchedaQualita

    for r in rows:
        r.update({"avanzamento_qualita": "", "note_qualita": "", "qualita_da": "", "qualita_il": "",
                  "richieste_info": [], "in_carico_a_me": False, "ruoli_in_carico": [], "ruoli_risposta": [],
                  "segnalato_car": None, "incaricati": {}, "puo_cambiare_incaricato": False,
                  "passa_a": "", "passa_a_nome": "", "passa_a_da": "",
                  "compiti": [], "attesa": {}, "ruoli_richiesta": [], "puo_gestire_risposta": False})
    ids = [int(r["local_id"]) for r in rows if r.get("local_id")]
    if not ids:
        return
    try:
        from anomalie import flusso

        flusso.arricchisci_righe(rows, chiave_id="local_id")
        oggi = dj_tz.localdate()
        schede = {s["anomalia_id"]: s for s in AnomaliaSchedaQualita.objects.filter(anomalia_id__in=ids).values(
            "anomalia_id", "avanzamento_qualita", "note_qualita", "qualita_da", "qualita_il", "segnala_car",
            "car_segnalati_il", "segnalato_cliente_ruolo", "segnalato_terzista_ruolo", "passa_a", "passa_a_nome",
            "passa_a_avanzamento", "passa_a_da", "passa_a_il")}
        richieste: dict[int, list] = {}
        for q in AnomaliaRichiestaInfo.objects.filter(anomalia_id__in=ids):
            richieste.setdefault(q.anomalia_id, []).append({
                "id": q.pk, "destinatari": q.destinatari or [], "messaggio": q.messaggio, "da": q.richiesta_da_display,
                "il": dj_tz.localtime(q.created_at).strftime("%d/%m/%Y %H:%M"), "aperta": q.aperta,
                "risposta": q.risposta, "risposta_da": q.risposta_da_display,
                "risposta_il": dj_tz.localtime(q.risposta_il).strftime("%d/%m/%Y %H:%M") if q.risposta_il else "",
                "mittente_ruolo": q.mittente_ruolo or "qualita",
                "scadenza": q.scadenza.strftime("%d/%m/%Y") if q.scadenza else "",
                "in_ritardo": bool(q.aperta and q.scadenza and q.scadenza < oggi), "solleciti": q.solleciti or 0,
                "da_vedere": bool(q.risposta_il and not q.vista_il
                                  and q.risposta_ruolo != dq.RUOLO_RISPOSTA_CHIUSURA),
            })
        info = dq.info_per_anomalie(ids)
        capo, car = _capo_car_di_op(op_title)
        io = dq.chi_sono(request, capo, car)
        modifica_op = bool(_can_edit_anomalie_for_op(request, op_title))
        from anomalie import incaricati as inc

        cambia_su_op = inc.puo_cambiare_su_op(request, capo, car, op_title)
    except Exception:
        logger.warning("anomalie: decisione qualità / in carico non letti", exc_info=True)
        return
    for r in rows:
        aid = int(r["local_id"]) if r.get("local_id") else None
        if aid is None:
            continue
        sc = schede.get(aid) or {}
        r["avanzamento_qualita"] = sc.get("avanzamento_qualita") or ""
        r["note_qualita"] = sc.get("note_qualita") or ""
        r["qualita_da"] = sc.get("qualita_da") or ""
        r["qualita_il"] = dj_tz.localtime(sc["qualita_il"]).strftime("%d/%m/%Y %H:%M") if sc.get("qualita_il") else ""
        if sc.get("segnala_car") and sc.get("car_segnalati_il"):
            r["segnalato_car"] = {"il": dj_tz.localtime(sc["car_segnalati_il"]).strftime("%d/%m/%Y %H:%M"),
                                  "da": "portale (mail automatica)"}
        for chi in ("cliente", "terzista"):
            if isinstance(r.get(f"segnalato_{chi}"), dict):
                r[f"segnalato_{chi}"]["ruolo"] = sc.get(f"segnalato_{chi}_ruolo") or "cc"
        r["richieste_info"] = richieste.get(aid, [])
        raw = raw_by_id.get(aid) or {}
        riga = {**raw, "chiudere": raw.get("chiudere"), "note_capocommessa": raw.get("note_capocommessa"),
                "segnalare_cliente": raw.get("segnalare_cliente"), "aprire_rdc": raw.get("aprire_rdc"),
                "avanzamento": raw.get("avanzamento")}
        r["ruoli_in_carico"] = sorted(dq.ruoli_in_carico(riga, info.get(aid)))
        # «Poi passa a» del capocommessa, se vale ancora con l'avanzamento attuale.
        from anomalie.passa_a import etichetta, scelta_attiva

        scelta = scelta_attiva(riga, {"passa_a": sc.get("passa_a"), "passa_a_avanzamento": sc.get("passa_a_avanzamento")})
        r["passa_a"] = scelta
        r["passa_a_nome"] = etichetta(scelta, sc.get("passa_a_nome") or "") if scelta else ""
        r["passa_a_da"] = (sc.get("passa_a_da") or "") if scelta else ""
        r["in_carico_a_me"] = dq.in_carico_a_me(io, riga, info.get(aid))
        r["incaricati"] = (info.get(aid) or {}).get("incaricati") or {}
        r["qualita_mia"] = inc.e_incaricato(info.get(aid), "qualita", io.get("legacy_id"))
        persone = [x[2:] for x in r["ruoli_in_carico"] if x.startswith("p:")]
        if persone:
            from anomalie.regole_carico import nomi_persone

            nomi = nomi_persone()
            if r["passa_a"].startswith("persona:"):
                nomi = {**nomi, r["passa_a"][8:]: r["passa_a_nome"]}
            # Compiti: chi lo deve fare e chi l'ha affidato hanno già il nome sul compito.
            for c in r["compiti"]:
                nomi = {**nomi, str(c["a_id"]): c["a"], **({str(c["da_id"]): c["da"]} if c.get("da_id") else {})}
            r["persone_in_carico"] = {p: nomi.get(p) or f"utente {p}" for p in persone}
        r["puo_cambiare_incaricato"] = not raw.get("chiudere") and (
            cambia_su_op or inc.puo_cambiare_su_anomalia(request, info.get(aid)))
        # «Cambia capocommessa» su tutto l'OP (stesso valore su ogni riga).
        r["puo_cambiare_capo_op"] = cambia_su_op
        if any(q["aperta"] for q in r["richieste_info"]):
            r["ruoli_risposta"] = ruoli_risposta(request, riga)
        # Con quali ruoli chi guarda può chiedere informazioni (qualità, capocommessa, controllore).
        miei = []
        if io.get("qualita") or r["qualita_mia"]:
            miei.append("qualita")
        if modifica_op:
            miei.append("cc")
        try:
            if io.get("legacy_id") is not None and int(raw.get("created_by_user_id") or 0) == int(io["legacy_id"]):
                miei.append("controllore")
        except (TypeError, ValueError):
            pass
        r["ruoli_richiesta"] = miei
        r["puo_gestire_risposta"] = bool(modifica_op or "qualita" in miei)
        for c in r["compiti"]:
            c["mio"] = bool(c["aperto"] and io.get("legacy_id") is not None and int(c["a_id"]) == int(io["legacy_id"]))


def _segna_serve_azione(rows: list[dict]) -> None:
    """``serve_azione`` sulle righe aperte la cui prima decisione è stata «Azione di
    recupero» senza azione effettuata: la chiusura per loro non è ammessa."""
    from anomalie.quality_models import AnomaliaSchedaQualita
    from anomalie.tempi_service import AVANZAMENTO_RECUPERO

    aperte = {int(r["local_id"]): r for r in rows if r.get("local_id") and not r.get("chiudere")}
    for r in rows:
        r["serve_azione"] = False
    if not aperte:
        return
    try:
        ids = set(AnomaliaSchedaQualita.objects.filter(
            anomalia_id__in=list(aperte), primo_avanzamento__iexact=AVANZAMENTO_RECUPERO,
            azione_effettuata_il__isnull=True,
        ).values_list("anomalia_id", flat=True))
    except Exception:
        logger.warning("anomalie: verifica azione effettuata non riuscita", exc_info=True)
        return
    for aid in ids:
        aperte[aid]["serve_azione"] = True


def _segna_riapribili(request, rows: list[dict], op_title: str, autori: dict) -> None:
    """``can_riaprire`` sulle righe chiuse (stessa regola di ``_can_riaprire_anomalia``)."""
    chiuse = [r for r in rows if r.get("chiudere")]
    for r in rows:
        r["can_riaprire"] = False
        r["correggi_chiusa"] = None
    if not chiuse:
        return
    # «Correggi» senza riaprire: capocommessa (note) e controllore (testo).
    try:
        from anomalie.correggi_chiusa import segna_righe

        segna_righe(request, chiuse, op_title, autori)
    except Exception:
        logger.warning("anomalie: permessi «Correggi» non letti op=%s", op_title, exc_info=True)
    if _riapre_su_op(request, op_title):
        for r in chiuse:
            r["can_riaprire"] = True
        return
    me = _request_legacy_user_id(request)
    controlli = _controlli_dell_utente(request)
    for r in chiuse:
        autore = autori.get(r.get("local_id"))
        r["can_riaprire"] = bool(
            (me is not None and autore is not None and int(autore) == me)
            or (r.get("controllo_id") and r["controllo_id"] in controlli)
        )


def _can_riaprire_anomalia(request, local_id: int, op_id: str) -> bool:
    """Riapre un'anomalia chiusa chi ne è incaricato: capocommessa, CAR, controllore
    (chi l'ha segnalata) e chi può modificare l'OP."""
    return _riapre_su_op(request, op_id) or _is_controllore_anomalia(request, local_id)


def _user_created_anomalia_on_op(request, op_id: str) -> bool:
    """True se l'utente corrente ha creato almeno un'anomalia sull'OP (scope OWN)."""
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if not legacy_user:
        return False
    op_title = _safe_text(op_id, 100)
    if not op_title or not _has_table("anomalie"):
        return False
    if "created_by_user_id" not in (legacy_table_columns("anomalie") or set()):
        return False
    try:
        rows = _fetch_all_dict(
            "SELECT COUNT(*) AS n FROM anomalie "
            "WHERE created_by_user_id = %s AND ex_op_nominativo = %s",
            [legacy_user.id, op_title],
        )
        return bool(rows and int(rows[0].get("n") or 0) > 0)
    except Exception:
        return False


def _can_view_anomalie_for_op(request, op_id: str) -> bool:
    """Visibilità in lettura delle anomalie di un OP.

    Default storico: qualsiasi utente autenticato può consultare. Se però un
    amministratore ha ristretto lo scope dell'utente (ASSIGNED / OWN_ANOMALIE),
    la restrizione vale anche in lettura sul singolo OP, non solo sull'elenco:
    senza questo lo scope sarebbe puramente cosmetico (qualunque utente potrebbe
    leggere le anomalie di un OP qualsiasi passando op_id/op_item_id all'API).
    I permessi di modifica restano vincolati a _can_edit_anomalie_for_op.
    """
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False

    from core.permessi import sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        if bool(getattr(user, "is_superuser", False)):
            return True
        if _vede_op_ruoli(request, *_dati_op_per_permessi(op_id)):
            return True
        # Qualità (referenti RDC): vedono gli OP con anomalie; il CAR quelli dove gli
        # sono state segnalate. In lettura: la modifica resta a _can_edit_anomalie_for_op.
        return ((_is_referente_rdc(request) and _op_ha_anomalie(_safe_text(op_id, 100)))
                or _car_segnalato_su_op(request, _safe_text(op_id, 100))
                or _persona_in_carico_su_op(request, _safe_text(op_id, 100)))

    scope = _request_anomalie_list_scope(request)
    if scope == AnomalieListScope.ALL:
        return True
    if _is_referente_rdc(request) and _op_ha_anomalie(_safe_text(op_id, 100)):
        return True
    if _car_segnalato_su_op(request, _safe_text(op_id, 100)) or _persona_in_carico_su_op(request, _safe_text(op_id, 100)):
        return True

    # Scope ristretto: consentito solo se l'utente ha titolo sull'OP.
    if _can_edit_anomalie_for_op(request, op_id):
        return True
    if _op_role_codes_for_current_user(request, op_id):
        return True
    if scope == AnomalieListScope.OWN_ANOMALIE and _user_created_anomalia_on_op(request, op_id):
        return True
    return False


def _can_export_anomalie(request) -> bool:
    """Export massivo riservato ad admin / utenti con EDIT_ALL.

    L'export scarica fino a migliaia di righe in un colpo solo: a differenza
    della consultazione (aperta), va ristretto a chi ha pieni diritti sul
    modulo (superuser, admin legacy o livello accesso EDIT_ALL).
    """
    return _access_level_at_least(
        _request_anomalie_global_access_level(request),
        AnomalieAccessLevel.EDIT_ALL,
    )


def _can_edit_anomalie_for_op(request, op_id: str) -> bool:
    if bool(getattr(request.user, "is_superuser", False)):
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True

    global_level = _request_anomalie_global_access_level(request)
    if _access_level_at_least(global_level, AnomalieAccessLevel.EDIT_ALL):
        return True

    # Referenti RDC / segnalazione cliente (Configurazione): modificano gli OP con
    # anomalie da aprire RDC o da segnalare al cliente (es. per il numero RDC).
    if _is_referente_rdc(request) and _op_ha_rdc_o_cliente(_safe_text(op_id, 100)):
        return True

    # Incaricato del capocommessa su un'anomalia aperta dell'OP (incaricati.py).
    try:
        from anomalie.incaricati import op_incaricato

        if str(op_id or "").strip().lower() in op_incaricato(request, ruoli={"cc"}):
            return True
    except Exception:
        logger.warning("anomalie: incarichi del capocommessa non letti", exc_info=True)

    if _modifica_da_car_di_fase(request, op_id):
        return True

    from core.permessi import sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        # Ruoli: niente whitelist per nome (omonimi); valgono i ruoli dell'OP e
        # l'ambito di «modificare» (propri / team) della matrice.
        return _modifica_op_ruoli(request, *_dati_op_per_permessi(op_id))

    config_lists = _load_anomalie_lists()
    edit_whitelist = config_lists.get("autorizzati_modifica", []) if isinstance(config_lists, dict) else []
    current_name_norms = _current_user_name_norms(request)
    identity = _current_user_identity(request)
    if not current_name_norms and identity["name_norm"]:
        current_name_norms = {identity["name_norm"]}
    whitelist_norms = {_normalize_identity_text(v) for v in edit_whitelist}
    if current_name_norms.intersection(whitelist_norms):
        return True

    matched_op_roles = _op_role_codes_for_current_user(request, op_id)
    if matched_op_roles and _access_level_at_least(global_level, AnomalieAccessLevel.EDIT_ASSIGNED):
        return True

    op_role_level = _anomalie_role_access_level_for_codes(matched_op_roles)
    if _access_level_at_least(op_role_level, AnomalieAccessLevel.EDIT_ASSIGNED):
        return True

    return False


def _can_manage_anomalie_config(request) -> bool:
    if bool(getattr(request.user, "is_superuser", False)):
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    # ACL v2 canonico: concedibile per ruolo da /admin-portale/acl-canonico/
    # (additivo, fail-closed).
    from .acl_bootstrap import PERM_ANOMALIE_CONFIG
    return request_has_permission_code(request, PERM_ANOMALIE_CONFIG)


def _anomalie_ruoli_anagrafica_url() -> str:
    """URL del catalogo Ruoli Operativi in anagrafica (gestione assegnazioni)."""
    try:
        return reverse("ruoli_operativi_list")
    except NoReverseMatch:
        return ""


def _anomalie_settings_redirect(tab: str, **params):
    query = {"tab": tab}
    query.update({k: v for k, v in params.items() if v})
    qs = "&".join(f"{quote(str(k))}={quote(str(v))}" for k, v in query.items())
    return redirect(f"{reverse('anomalie_configurazione_page')}?{qs}")


def _handle_anomalie_roles_post(request):
    """Il catalogo ruoli e le assegnazioni sono ora gestiti in Anagrafica.

    Manteniamo l'endpoint solo per retro-compatibilita': qualsiasi POST sul
    sub-tab ruoli rimanda al pannello (sola lettura) con un avviso.
    """
    q_user = request.POST.get("q_user", "").strip()
    messages.info(
        request,
        "Catalogo e assegnazioni dei ruoli operativi si gestiscono da Anagrafica > Ruoli operativi.",
    )
    return _anomalie_settings_redirect("permessi", sub="ruoli", q_user=q_user)


def _handle_anomalie_tipo_difetto_post(request):
    """Catalogo tipi difetto: crea/rinomina (``save_tipo_difetto``) o attiva/disattiva.

    Nessuna cancellazione: un tipo gia' usato nelle schede resta per lo storico
    (FK PROTECT), si disattiva e sparisce dalle scelte.
    """
    from django.utils.text import slugify

    from .quality_models import AnomaliaTipoDifetto

    action = str(request.POST.get("action") or "").strip()
    raw_id = str(request.POST.get("tipo_id") or "").strip()
    tipo = AnomaliaTipoDifetto.objects.filter(pk=int(raw_id)).first() if raw_id.isdigit() else None

    if action == "toggle_tipo_difetto":
        if tipo is None:
            messages.error(request, "Tipo difetto non trovato.")
        else:
            tipo.attivo = not tipo.attivo
            tipo.save(update_fields=["attivo", "updated_at"])
            messages.success(request, f"«{tipo.nome}» {'riattivato' if tipo.attivo else 'disattivato'}.")
        return _anomalie_settings_redirect("qualita")

    nome = str(request.POST.get("nome") or "").strip()[:120]
    famiglia = str(request.POST.get("famiglia") or "").strip()[:80]
    try:
        ordine = max(0, int(request.POST.get("ordine") or 0))
    except (TypeError, ValueError):
        ordine = 0
    if not nome:
        messages.error(request, "Il nome del tipo difetto è obbligatorio.")
        return _anomalie_settings_redirect("qualita")
    doppione = AnomaliaTipoDifetto.objects.filter(nome__iexact=nome)
    if tipo is not None:
        doppione = doppione.exclude(pk=tipo.pk)
    if doppione.exists():
        messages.error(request, f"Esiste già un tipo difetto «{nome}».")
        return _anomalie_settings_redirect("qualita")
    if tipo is None:
        base = slugify(nome)[:34] or "difetto"
        codice, n = base, 1
        while AnomaliaTipoDifetto.objects.filter(codice=codice).exists():
            n += 1
            codice = f"{base}-{n}"
        if not ordine:
            ordine = (AnomaliaTipoDifetto.objects.order_by("-ordine").values_list("ordine", flat=True).first() or 0) + 10
        AnomaliaTipoDifetto.objects.create(codice=codice, nome=nome, famiglia=famiglia, ordine=ordine)
        messages.success(request, f"Tipo difetto «{nome}» aggiunto.")
    else:
        tipo.nome, tipo.famiglia, tipo.ordine = nome, famiglia, ordine
        tipo.save(update_fields=["nome", "famiglia", "ordine", "updated_at"])
        messages.success(request, f"Tipo difetto «{nome}» aggiornato.")
    return _anomalie_settings_redirect("qualita")


def _anomalie_qualita_tab_context() -> dict:
    from django.db.models import Count

    from .quality_models import AnomaliaSchedaQualita, AnomaliaTipoDifetto

    tipi = list(AnomaliaTipoDifetto.objects.annotate(n_schede=Count("schede")).order_by("ordine", "nome"))
    from . import regole_carico as rc
    from .incaricati import persone

    regole = rc.carica()["regole"]
    righe_carico = []
    for ev in rc.eventi():
        di_serie = rc.REGOLA_DI_SERIE.get(ev["chiave"], "")
        righe_carico.append({**ev, "valore": regole.get(ev["chiave"], ""),
                             "di_serie": dict(rc.RUOLI_DESTINAZIONE).get(di_serie[6:], "") if di_serie else ""})
    return {
        "regole_carico": righe_carico,
        "regole_ruoli": [(f"ruolo:{v}", label) for v, label in rc.RUOLI_DESTINAZIONE],
        "regole_persone": [{**p, "v": f"persona:{p['id']}"} for p in persone("cc")],
        "tipi_difetto": tipi,
        "qualita_stats": {
            "schede": AnomaliaSchedaQualita.objects.count(),
            "classificate": AnomaliaSchedaQualita.objects.exclude(tipo_difetto__isnull=True).count(),
            "tipi_attivi": sum(1 for t in tipi if t.attivo),
        },
    }

def _handle_anomalie_email_resend_post(request):
    """Reinvia una mail gia' registrata nel log del modulo.

    Rispedisce il messaggio *salvato* (stessi destinatari, oggetto e corpo):
    non ricostruisce la mail da dati che nel frattempo possono essere cambiati.
    Il reinvio genera una nuova riga di log collegata all'originale.
    """
    from .mail_action_service import resend_logged_email
    from .mail_log_models import AnomalieEmailLog

    raw_id = str(request.POST.get("email_log_id") or "").strip()
    try:
        log_row = AnomalieEmailLog.objects.get(pk=int(raw_id))
    except (TypeError, ValueError, AnomalieEmailLog.DoesNotExist):
        messages.error(request, "Voce di log non trovata: reinvio annullato.")
        return _anomalie_settings_redirect("log")

    if not log_row.to_emails:
        messages.error(request, "La mail non ha destinatari registrati: reinvio impossibile.")
        return _anomalie_settings_redirect("log")

    sent, new_row = resend_logged_email(log_row, user=request.user)
    if sent:
        messages.success(
            request,
            f"Mail reinviata a {log_row.to_display} (oggetto: {log_row.subject or '—'}).",
        )
    else:
        messages.error(
            request,
            "Reinvio non riuscito: "
            + (getattr(new_row, "error", "") or "errore SMTP non specificato"),
        )
    try:
        log_action(
            request,
            "anomalie_email_resend",
            "anomalie",
            {
                "email_log_id": log_row.pk,
                "kind": log_row.kind,
                "to": log_row.to_emails,
                "esito": "inviata" if sent else "fallita",
            },
        )
    except Exception:
        logger.exception("_handle_anomalie_email_resend_post: registro attività non scritto")
    return _anomalie_settings_redirect("log")


def _handle_anomalie_access_post(request):
    system_codes = {row["code"] for row in _anomalie_system_roles()}
    custom_role_ids = set(get_active_roles().values_list("id", flat=True))
    legacy_role_rows = _anomalie_legacy_role_rows()
    legacy_role_labels = {int(row["id"]): str(row["label"]) for row in legacy_role_rows}
    valid_levels = {choice for choice, _label in AnomalieAccessLevel.choices}
    valid_scopes = {choice for choice, _label in AnomalieListScope.choices}

    # Regole sui ruoli di sistema (CC/CAR) -> chiave role_type
    for role_code in system_codes:
        level = (request.POST.get(f"access_role__{role_code}") or AnomalieAccessLevel.NONE).strip()
        if level not in valid_levels:
            level = AnomalieAccessLevel.NONE
        scope = (request.POST.get(f"list_scope_role__{role_code}") or AnomalieListScope.ALL).strip()
        if scope not in valid_scopes:
            scope = AnomalieListScope.ALL
        AnomalieRoleAccessRule.objects.update_or_create(
            role_type=role_code,
            ruolo_operativo=None,
            defaults={"access_level": level, "list_scope": scope},
        )

    # Regole sui ruoli operativi custom (anagrafica) -> chiave ruolo_operativo_id
    for ruolo_id in custom_role_ids:
        level = (request.POST.get(f"access_custom_role__{ruolo_id}") or "").strip()
        scope = (request.POST.get(f"list_scope_custom_role__{ruolo_id}") or AnomalieListScope.ALL).strip()
        if scope not in valid_scopes:
            scope = AnomalieListScope.ALL
        if not level or level == AnomalieAccessLevel.NONE or level not in valid_levels:
            AnomalieRoleAccessRule.objects.filter(ruolo_operativo_id=ruolo_id).delete()
            continue
        AnomalieRoleAccessRule.objects.update_or_create(
            ruolo_operativo_id=ruolo_id,
            defaults={"role_type": "", "access_level": level, "list_scope": scope},
        )

    visible_ids = [int(v) for v in request.POST.getlist("visible_access_user_id") if str(v).isdigit()]
    for user_id in visible_ids:
        level = (request.POST.get(f"access_user__{user_id}") or "").strip()
        scope = (request.POST.get(f"list_scope_user__{user_id}") or AnomalieListScope.ALL).strip()
        if scope not in valid_scopes:
            scope = AnomalieListScope.ALL
        if not level:
            AnomalieUserAccessRule.objects.filter(user_id=user_id).delete()
            continue
        if level not in valid_levels or level == AnomalieAccessLevel.NONE:
            AnomalieUserAccessRule.objects.filter(user_id=user_id).delete()
            continue
        AnomalieUserAccessRule.objects.update_or_create(
            user_id=user_id,
            defaults={"access_level": level, "list_scope": scope},
        )

    visible_legacy_role_ids = [
        int(v)
        for v in request.POST.getlist("visible_legacy_role_id")
        if str(v).strip().isdigit()
    ]
    for role_id in visible_legacy_role_ids:
        level = (request.POST.get(f"access_legacy_role__{role_id}") or "").strip()
        scope = (request.POST.get(f"list_scope_legacy_role__{role_id}") or AnomalieListScope.ALL).strip()
        if scope not in valid_scopes:
            scope = AnomalieListScope.ALL
        if not level or level == AnomalieAccessLevel.NONE:
            AnomalieLegacyRoleAccessRule.objects.filter(legacy_role_id=role_id).delete()
            continue
        if level not in valid_levels:
            AnomalieLegacyRoleAccessRule.objects.filter(legacy_role_id=role_id).delete()
            continue
        AnomalieLegacyRoleAccessRule.objects.update_or_create(
            legacy_role_id=role_id,
            defaults={
                "legacy_role_name": legacy_role_labels.get(role_id, f"Ruolo #{role_id}")[:100],
                "access_level": level,
                "list_scope": scope,
            },
        )

    messages.success(request, "Regole accesso anomalie aggiornate.")
    return _anomalie_settings_redirect(
        "permessi", sub="accessi", q_access_user=request.POST.get("q_access_user", "").strip()
    )


def _notify_anomalia_event(request, event: str, local_id: int | None, op_id: str, sn: str) -> None:
    """Invia notifica in-app (fire-and-forget) per eventi anomalia.

    event="segnalare": notifica capocommessa OP
    event="chiudere":  notifica autore anomalia
    event="info_richieste": notifica capocommessa OP (il referente RDC chiede altre informazioni)
    """
    try:
        if event in ("segnalare", "info_richieste"):
            # Tenta di trovare la capocommessa per l'OP e notificarla
            if not op_id or not _has_table("ordini_produzione"):
                return
            op_rows = _fetch_all_dict(
                "SELECT TOP 1 capocomessa FROM ordini_produzione WHERE title = %s",
                [op_id],
            )
            if not op_rows:
                return
            capo_val = str(_row_capocommessa(op_rows[0]) or "").strip()
            if not capo_val:
                return
            # Lookup capocommessa in utenti: prima per alias (email LIKE 'alias@%'), poi per nome
            capo_user = None
            try:
                alias_part = capo_val.split("@")[0].strip() if "@" in capo_val else capo_val
                from core.legacy_models import UtenteLegacy
                capo_user = UtenteLegacy.objects.filter(email__istartswith=f"{alias_part}@").first()
                if not capo_user:
                    from anomalie.mail_action_service import find_legacy_user_by_name
                    capo_user = find_legacy_user_by_name(capo_val)
            except Exception:
                logger.exception("_notify_anomalia_event: errore ignorato")
            if capo_user and event == "info_richieste" and request is not None \
                    and _request_legacy_user_id(request) == int(capo_user.id):
                # L'ha scelto il capocommessa stesso: niente «torna in carico a te» a chi ha appena salvato.
                return
            if capo_user and event == "info_richieste":
                _invia_notifica(
                    legacy_user_id=capo_user.id,
                    tipo="anomalia_da_gestire",
                    messaggio=(f"Anomalia {codice_anomalia(local_id)} S/N {sn or '—'} (OP {op_id}): servono ulteriori informazioni, "
                               "l'anomalia torna in carico a te."),
                    url_azione="/gestione-anomalie",
                )
            elif capo_user:
                _invia_notifica(
                    legacy_user_id=capo_user.id,
                    tipo="anomalia_segnalata",
                    messaggio=f"Anomalia {codice_anomalia(local_id)} S/N {sn or '—'} (OP {op_id}) segnalata al cliente.",
                    url_azione="/gestione-anomalie",
                )

        elif event == "chiudere":
            # Notifica l'autore dell'anomalia (se diverso dall'utente corrente)
            if local_id is None or not _has_table("anomalie"):
                return
            cols = legacy_table_columns("anomalie")
            if "created_by_user_id" not in cols:
                return
            rows = _fetch_all_dict(
                "SELECT TOP 1 created_by_user_id FROM anomalie WHERE id = %s",
                [local_id],
            )
            if not rows:
                return
            creator_id = rows[0].get("created_by_user_id")
            if not creator_id:
                return
            current_legacy = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
            current_id = current_legacy.id if current_legacy else None
            if creator_id == current_id:
                return
            _invia_notifica(
                legacy_user_id=int(creator_id),
                tipo="anomalia_chiusa",
                messaggio=f"Anomalia {codice_anomalia(local_id)} S/N {sn or '—'} (OP {op_id}) è stata chiusa.",
                url_azione="/gestione-anomalie",
            )
    except Exception:
        logger.exception("[anomalie] notifica fallita: event=%s local_id=%s", event, local_id)


@login_required
@ensure_csrf_cookie
@con_guida
def gestione_anomalie_page(request):
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = user_can_modulo_action(request, "anomalie", "admin_anomalie")
    identity = _current_user_identity(request)
    lists_cfg = _load_anomalie_lists()
    context = {
        "page_title": "Gestione Anomalie",
        "legacy_user": legacy_user,
        "is_admin": is_admin,
        "db_has_ordini": _has_table("ordini_produzione"),
        "db_has_anomalie": _has_table("anomalie"),
        "config_lists_json": json.dumps(lists_cfg, ensure_ascii=False),
        "current_user_name": identity["name"],
        "current_user_email": identity["email"],
        "current_user_name_norms_json": json.dumps(
            sorted({identity["name_norm"], *_current_user_name_norms(request)} - {""}),
            ensure_ascii=False,
        ),
        "access_context_json": json.dumps(_anomalie_frontend_access_context(request), ensure_ascii=False),
    }
    return render(request, "anomalie/pages/gestione_anomalie_react.html", context)


@login_required
def legacy_apertura_redirect(request):
    # Compat route legacy: /gestione-anomalie/apertura
    return redirect(f"{reverse('gestione_anomalie_page')}?view=apertura")


@login_required
def legacy_apertura_anomalie_redirect(request):
    # Compat route legacy: /gestione-anomalie/apertura/anomalie
    return redirect(f"{reverse('gestione_anomalie_page')}?view=apertura_anomalie")


# Anomalia aperta (alias ``a``) su cui il capocommessa non ha ancora deciso.
def _sql_caso_da_decidere() -> str:
    return f"""CASE WHEN a.id IS NOT NULL AND COALESCE(a.chiudere, 0) = 0
                      AND COALESCE(a.aprire_rdc, 0) = 0 AND COALESCE(a.segnalare_cliente, 0) = 0
                      AND LOWER(LTRIM(RTRIM(COALESCE(CAST(a.avanzamento AS NVARCHAR(200)), '')))) IN ('', 'in attesa')
                      AND LTRIM(RTRIM(COALESCE(CAST(a.note_capocommessa AS NVARCHAR(200)), ''))) = ''
                 THEN 1
                 WHEN a.id IS NOT NULL AND COALESCE(a.chiudere, 0) = 0
                      AND LOWER(LTRIM(RTRIM(COALESCE(CAST(a.avanzamento AS NVARCHAR(200)), '')))) = '{_SQL_INFO}'
                 THEN 1 ELSE 0 END"""


def _nomi_utenti_legacy(ids) -> dict[int, str]:
    ids = {int(i) for i in ids if i}
    if not ids:
        return {}
    return {uid: str(nome or "").strip() for uid, nome in UtenteLegacy.objects.filter(id__in=ids).values_list("id", "nome")}


def _controllori_per_op() -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Chi ha inserito le anomalie di ogni OP, con quante sono (tutte, aperte, da decidere): per ``op_lookup_id`` e,
    dove manca, per titolo in minuscolo. Stesso aggancio dei conteggi di ``_ordini_payload``."""
    per_id: dict[str, list[dict]] = {}
    per_titolo: dict[str, list[dict]] = {}
    if "created_by_user_id" not in (legacy_table_columns("anomalie") or set()):
        return per_id, per_titolo
    righe = _fetch_all_dict(f"""
        SELECT t.op_id, t.op, t.uid, COUNT(*) AS totale, SUM(t.aperta) AS aperte, SUM(t.da_decidere) AS da_decidere
        FROM (
            SELECT a.op_lookup_id AS op_id,
                   CASE WHEN a.op_lookup_id IS NULL THEN LOWER(CAST(a.ex_op_nominativo AS NVARCHAR(200))) ELSE '' END AS op,
                   a.created_by_user_id AS uid,
                   CASE WHEN COALESCE(a.chiudere, 0) = 0 THEN 1 ELSE 0 END AS aperta,
                   {_sql_caso_da_decidere()} AS da_decidere
            FROM anomalie a WHERE a.created_by_user_id IS NOT NULL
        ) t
        GROUP BY t.op_id, t.op, t.uid
    """)
    nomi = _nomi_utenti_legacy(r.get("uid") for r in righe)
    for r in righe:
        nome = nomi.get(int(r["uid"]))
        if not nome:
            continue
        voce = {"id": int(r["uid"]), "nome": nome, "totale": int(r.get("totale") or 0),
                "aperte": int(r.get("aperte") or 0), "da_decidere": int(r.get("da_decidere") or 0)}
        if r.get("op_id") is not None:
            per_id.setdefault(str(r["op_id"]), []).append(voce)
        else:
            per_titolo.setdefault(str(r.get("op") or "").strip(), []).append(voce)
    return per_id, per_titolo


def _unisci_controllori(*elenchi) -> list[dict]:
    """Un controllore una volta sola: sullo stesso OP può avere anomalie agganciate per id e per titolo."""
    uniti: dict[int, dict] = {}
    for voce in (v for elenco in elenchi for v in elenco or []):
        gia = uniti.setdefault(voce["id"], {"id": voce["id"], "nome": voce["nome"], "totale": 0, "aperte": 0, "da_decidere": 0})
        for k in ("totale", "aperte", "da_decidere"):
            gia[k] += voce[k]
    return sorted(uniti.values(), key=lambda v: v["nome"].casefold())


def _ordini_payload(request, *, per_apertura: bool):
    """Elenco OP con i conteggi delle anomalie.

    Gestione (``per_apertura=False``): con il sistema dei ruoli solo gli OP che la
    persona può vedere (vedi ``_vede_op_ruoli``). Apertura segnalazione: chi può
    «creare» sceglie fra tutti gli OP. Ogni riga dice se l'OP è «in carico» alla
    persona (capocommessa/CAR) e, con i ruoli, se può modificarlo.
    """
    from core.permessi import decisione, sistema_ruoli_attivo

    ruoli_attivi = sistema_ruoli_attivo()
    is_super = bool(getattr(request.user, "is_superuser", False))
    scope_where = ""
    scope_params: list = []
    if not ruoli_attivi:
        list_scope = _request_anomalie_list_scope(request)
        identity = _current_user_identity(request)
        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)

        if list_scope == AnomalieListScope.ASSIGNED:
            user_name = identity["name"]
            if user_name:
                scope_where = "WHERE (op.capocomessa LIKE %s OR op.incaricato LIKE %s)"
                scope_params = [f"%{user_name}%", f"%{user_name}%"]
            # se il nome non è disponibile, mostra nulla per sicurezza
            else:
                scope_where = "WHERE 1=0"

        elif list_scope == AnomalieListScope.OWN_ANOMALIE:
            has_created_by = "created_by_user_id" in (legacy_table_columns("anomalie") or set())
            if has_created_by and legacy_user:
                scope_where = (
                    "WHERE EXISTS ("
                    "SELECT 1 FROM anomalie a "
                    f"WHERE a.op_lookup_id = TRY_CAST(op.{OP_ITEM_ID_COL} AS INT) "
                    "AND a.created_by_user_id = %s)"
                )
                scope_params = [legacy_user.id]
            elif legacy_user:
                # fallback: filtra per nome come ASSIGNED se created_by_user_id assente
                user_name = identity["name"]
                if user_name:
                    scope_where = "WHERE (op.capocomessa LIKE %s OR op.incaricato LIKE %s)"
                    scope_params = [f"%{user_name}%", f"%{user_name}%"]
                else:
                    scope_where = "WHERE 1=0"
            else:
                scope_where = "WHERE 1=0"

    # Le anomalie si agganciano all'OP per op_lookup_id oppure, quando è NULL
    # (OP senza sharepoint_item_id), per titolo: altrimenti chiuse e aperte di
    # quegli OP sparivano dai conteggi.
    sql = f"""
        SELECT
            op.{OP_ITEM_ID_COL} AS item_id,
            op.title AS op_title,
            op.part_number,
            op.incaricato,
            op.capocomessa,
            op.stato,
            COUNT(a.id) AS anomalie_count,
            SUM(CASE WHEN a.id IS NOT NULL AND COALESCE(a.chiudere, 0) = 0 THEN 1 ELSE 0 END) AS anomalie_aperte_count,
            SUM({_sql_caso_da_decidere()}) AS anomalie_da_decidere_count,
            SUM(CASE WHEN a.id IS NOT NULL AND COALESCE(a.chiudere, 0) = 0
                      AND (COALESCE(a.aprire_rdc, 0) = 1 OR COALESCE(a.segnalare_cliente, 0) = 1)
                 THEN 1 ELSE 0 END) AS anomalie_rdc_cliente_count,
            SUM(CASE WHEN a.id IS NOT NULL AND COALESCE(a.chiudere, 0) = 0
                      AND (COALESCE(a.aprire_rdc, 0) = 1 OR COALESCE(a.segnalare_cliente, 0) = 1)
                      AND LOWER(LTRIM(RTRIM(COALESCE(CAST(a.avanzamento AS NVARCHAR(200)), '')))) <> '{_SQL_INFO}'
                 THEN 1 ELSE 0 END) AS anomalie_rdc_in_carico_count
        FROM ordini_produzione op
        LEFT JOIN anomalie a
            ON a.op_lookup_id = TRY_CAST(op.{OP_ITEM_ID_COL} AS INT)
            OR (a.op_lookup_id IS NULL
                AND LOWER(CAST(a.ex_op_nominativo AS NVARCHAR(200))) = LOWER(CAST(op.title AS NVARCHAR(200))))
        {{SCOPE}}
        GROUP BY
            op.{OP_ITEM_ID_COL}, op.title, op.part_number,
            op.incaricato, op.capocomessa, op.stato
        ORDER BY op.title
    """
    referente_rdc = _is_referente_rdc(request)
    # «In carico» per singola anomalia (decisione_qualita.ruoli_in_carico): quante
    # anomalie aperte di ogni OP toccano a chi guarda, e gli OP dove è CAR segnalato.
    carico = _in_carico_per_op(request)
    if scope_where and (referente_rdc or carico["car_ops"]):
        # Scope ristretto: la qualità vede gli OP con anomalie aperte, il CAR quelli
        # dove il capocommessa gliele ha segnalate.
        extra = []
        if referente_rdc:
            extra.append(
                " EXISTS (SELECT 1 FROM anomalie ar"
                f" WHERE (ar.op_lookup_id = TRY_CAST(op.{OP_ITEM_ID_COL} AS INT)"
                " OR (ar.op_lookup_id IS NULL AND LOWER(CAST(ar.ex_op_nominativo AS NVARCHAR(200)))"
                " = LOWER(CAST(op.title AS NVARCHAR(200)))))"
                " AND COALESCE(ar.chiudere, 0) = 0)"
            )
        if carico["car_ops"]:
            extra.append(" LOWER(CAST(op.title AS NVARCHAR(200))) IN ("
                         + ", ".join(["%s"] * len(carico["car_ops"])) + ")")
            scope_params = list(scope_params) + sorted(carico["car_ops"])
        scope_where = "WHERE (" + scope_where[len("WHERE "):] + " OR" + " OR".join(extra) + ")"
    rows = _fetch_all_dict(sql.replace("{SCOPE}", scope_where), scope_params or None)

    filtra = ruoli_attivi and not is_super
    if filtra and per_apertura and decisione(request, "anomalie", "creare").consentito:
        filtra = False
    creatori_per_op: dict[str, set[int]] = {}
    if ruoli_attivi and not is_super and "created_by_user_id" in (legacy_table_columns("anomalie") or set()):
        try:
            for r in _fetch_all_dict(
                "SELECT DISTINCT LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) AS op, created_by_user_id AS uid "
                "FROM anomalie WHERE created_by_user_id IS NOT NULL"
            ):
                creatori_per_op.setdefault(str(r.get("op") or ""), set()).add(int(r["uid"]))
        except Exception:
            logger.warning("anomalie: autori delle anomalie per OP non letti", exc_info=True)

    # «Modifica OP»: OP creati dal portale da chi guarda, o di cui è capocommessa, o tutti per chi ha i
    # permessi in Configurazione liste (solo in Gestione).
    modificabili: set[str] = set()
    modifica_extra = False
    if not per_apertura:
        try:
            from .modifica_op import op_modificabili_da

            modificabili = op_modificabili_da(request)
            modifica_extra = _modifica_op_extra(request)
        except Exception:
            logger.warning("anomalie: OP modificabili non letti", exc_info=True)

    # Capocommessa affidato su tutto l'OP («Cambia capocommessa»): si mostra lui.
    try:
        from .incaricati import op_map

        capi_affidati = {k: v["cc"] for k, v in op_map().items() if v.get("cc")}
    except Exception:
        logger.warning("anomalie: capocommessa affidati agli OP non letti", exc_info=True)
        capi_affidati = {}
    # OP che chi guarda modifica perché ne ha ricevuto il capocommessa (tutto l'OP o
    # una sua anomalia aperta): stessa regola di _can_edit_anomalie_for_op, altrimenti
    # la pagina lo mette in «Sola lettura» mentre il server gli darebbe ragione.
    try:
        from .incaricati import op_incaricato

        op_affidati_a_me = op_incaricato(request, ruoli={"cc"})
    except Exception:
        logger.warning("anomalie: OP affidati a chi guarda non letti", exc_info=True)
        op_affidati_a_me = set()

    non_letti: dict[str, int] = {}
    if not per_apertura:
        try:
            from .conversazione import non_letti_per_op

            non_letti = non_letti_per_op(request)
        except Exception:
            logger.warning("anomalie: messaggi non letti per OP non contati", exc_info=True)

    # Chi ha inserito le anomalie: vista «Per controllore» e ricerca per nome (solo Gestione).
    contr_id: dict[str, list[dict]] = {}
    contr_titolo: dict[str, list[dict]] = {}
    if not per_apertura:
        try:
            contr_id, contr_titolo = _controllori_per_op()
        except Exception:
            logger.warning("anomalie: controllori per OP non letti", exc_info=True)

    result = []
    for r in rows:
        capo = _row_capocommessa(r)
        car = r.get("incaricato")
        creatori = creatori_per_op.get(str(r.get("op_title") or "").lower(), set())
        rdc_cliente = int(r.get("anomalie_rdc_cliente_count") or 0)
        # Referente RDC: vede e modifica gli OP con anomalie aperte RDC / da segnalare
        # al cliente; sono «in carico» a lui solo quelle che non ha rimandato al
        # capocommessa con «In attesa di ulteriori informazioni».
        vede_rdc = referente_rdc and rdc_cliente > 0
        titolo_l = str(r.get("op_title") or "").strip().lower()
        n_carico, ferma_da = _conta_in_carico(request, carico, titolo_l, str(r.get("item_id") or ""), capo, car)
        vede_qualita = referente_rdc and int(r.get("anomalie_aperte_count") or 0) > 0
        if (filtra and not vede_rdc and not vede_qualita and titolo_l not in carico["car_ops"]
                and not _vede_op_ruoli(request, capo, car, creatori)):
            continue
        item = {
            "item_id": r.get("item_id"),
            "id": r.get("op_title") or "—",
            "pn": r.get("part_number") or "—",
            "capo": (capi_affidati.get(titolo_l) or {}).get("nome") or capo or "—",
            "capo_di_serie": capo or "—",
            "capo_affidato": capi_affidati.get(titolo_l),
            "car": car or "—",
            "stato": r.get("stato"),
            "anomalie_count": int(r.get("anomalie_count") or 0),
            "anomalie_aperte_count": int(r.get("anomalie_aperte_count") or 0),
            # Aperte su cui il capocommessa non ha ancora deciso nulla (stessa regola
            # di controllo_service.riga_gestita): ordinano e segnalano gli OP in carico.
            "anomalie_da_decidere_count": int(r.get("anomalie_da_decidere_count") or 0),
            # «In carico a me»: almeno un'anomalia aperta dell'OP tocca a chi guarda
            # (capocommessa, qualità, controllore, CAR segnalato); poterlo modificare
            # non basta.
            "in_carico": n_carico > 0,
            "anomalie_in_carico_count": n_carico,
            "ferma_da_giorni": ferma_da,
            "anomalie_rdc_cliente_count": rdc_cliente,
            "messaggi_non_letti": non_letti.get(titolo_l, 0),
        }
        if ruoli_attivi:
            item["can_edit"] = (is_super or vede_rdc or titolo_l in op_affidati_a_me
                                or _modifica_da_car_di_fase(request, titolo_l)
                                or _modifica_op_ruoli(request, capo, car, creatori))
        elif vede_rdc or titolo_l in op_affidati_a_me or _modifica_da_car_di_fase(request, titolo_l):
            item["can_edit"] = True
        if not per_apertura:
            item_id_s = str(r.get("item_id") or "").strip()
            item["controllori"] = _unisci_controllori(contr_id.get(item_id_s), contr_titolo.get(titolo_l))
            item["can_modifica_op"] = item_id_s in modificabili or _puo_modifica_op(
                request, {"item_id": item_id_s, "title": r.get("op_title"), "capocomessa": capo, "incaricato": car},
                extra=modifica_extra, affidati=op_affidati_a_me)
        result.append(item)
    return result


@login_required
def api_op_modifica(request):
    """«Modifica OP»: GET legge i dati, POST li corregge con una motivazione.

    Solo OP creati dal portale: il controllore che l'ha inserito, il capocommessa, chi ha i permessi in
    Configurazione liste (``_puo_modifica_op``). Si può cambiare anche il numero (causale/anno/numero).
    """
    from . import modifica_op as mo

    if request.method == "GET":
        item_id = request.GET.get("item_id")
        data = {}
    elif request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            return _json_error("Body JSON non valido", status=400)
        if not isinstance(data, dict):
            return _json_error("Body JSON non valido", status=400)
        item_id = data.get("item_id")
    else:
        return _json_error("Metodo non consentito", status=405)
    if not _has_table("ordini_produzione"):
        return _json_error("Tabella ordini_produzione non disponibile", status=500)
    if not str(item_id or "").strip():
        return _json_error("OP non indicato", status=400)
    try:
        row = mo.riga_op(item_id)
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)
    if row is None:
        return _json_error("OP non trovato", status=404)
    if not _puo_modifica_op(request, row):
        return _json_error("Modificano l'OP il controllore che l'ha inserito dal portale, il capocommessa e chi ha "
                           "i permessi in Configurazione liste", status=403)
    if request.method == "GET":
        op = mo.dati_modulo(row)
        if op["numero_da_correggere"] and op["numero"]:
            # Il numero proposto è già di un altro OP (doppione): lo dice subito, il rinomino verrebbe rifiutato.
            proposto = f"{op['causale']}/{op['anno']}/{op['numero']}"
            op["numero_gia_usato"] = mo.numero_usato(proposto, escludi_item=op["item_id"])
        return JsonResponse({"success": True, "op": op, "causali": mo.causali_ammesse()})

    try:
        esito = mo.applica(request, row, data)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    except DatabaseError as exc:
        logger.exception("api_op_modifica: item_id=%s", item_id)
        return _json_error(f"Modifica non riuscita: {exc}", status=500)

    op_title = esito["dopo"]["op_id"] or str(row.get("title") or "")
    cambi = mo.testo_modifiche(esito["modifiche"])
    log_action(request, "op_modificato", "anomalie", {
        "op_id": op_title, "op_id_prima": esito["prima"]["op_id"], "collegati_rinominati": esito.get("collegati") or {},
        "item_id": esito["prima"]["item_id"], "motivazione": esito["motivazione"],
        "modifiche": esito["modifiche"], "prima": esito["prima"], "dopo": esito["dopo"],
    }, oggetto_tipo="ordini_produzione", oggetto_id=str(row.get("id") or esito["prima"]["item_id"]))
    try:
        from .mail_action_models import AnomaliaActionLog

        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        # anomalia_id=0: azione sull'OP, non su un'anomalia; la cronologia la trova per op_id.
        AnomaliaActionLog.objects.create(
            anomalia_id=0, op_id=op_title[:100], user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=(_current_user_identity(request).get("name") or request.user.username)[:200],
            action="op_modificato", note=f"{cambi}. Motivo: {esito['motivazione']}",
            source=AnomaliaActionLog.Source.PORTAL, ip_address=_client_ip(request),
            user_agent=str(request.META.get("HTTP_USER_AGENT", ""))[:500],
        )
    except Exception:
        logger.warning("api_op_modifica: cronologia non scritta op=%s", op_title, exc_info=True)
    dopo = esito["dopo"]
    return JsonResponse({
        "success": True,
        "modifiche": esito["modifiche"],
        "collegati": esito.get("collegati") or {},
        "op": {"item_id": dopo["item_id"], "id": op_title, "pn": dopo["pn"], "capo": dopo["capocommessa"],
               "car": dopo["car"], "stato": esito["stato"]},
    })


@login_required
def api_db_ordini(request):
    """OP per l'apertura di una segnalazione."""
    if not _has_table("ordini_produzione"):
        return JsonResponse([], safe=False)
    try:
        return JsonResponse(_ordini_payload(request, per_apertura=True), safe=False)
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)


@login_required
def api_db_ordini_crea(request):
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    if not _has_table("ordini_produzione"):
        return _json_error("Tabella ordini_produzione non disponibile", status=500)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return _json_error("Body JSON non valido", status=400)
    if not isinstance(data, dict):
        return _json_error("Body JSON non valido", status=400)
    return _crea_op_response(request, data)


def titolo_nuovo_op(data: dict) -> str:
    """Titolo dell'OP che ``_crea_op_response`` creerebbe con questi dati."""
    causale_doc = (_safe_text(data.get("causale_doc"), 20) or "OP").upper()
    return _safe_text(f"{causale_doc}/{_safe_text(data.get('anno'), 10)}/{_safe_text(data.get('numero'), 30)}", 100) or ""


def crea_op_da_dati(request, data: dict) -> dict:
    """Crea l'OP dai dati del modulo «+ Nuovo OP» (stesse regole di
    ``/api/anomalie/db/ordini/crea``): ``{"success", "op", "error", "status"}``."""
    if not _has_table("ordini_produzione"):
        return {"success": False, "error": "Tabella ordini_produzione non disponibile", "status": 500}
    response = _crea_op_response(request, {k: v for k, v in (data or {}).items() if k != "verifica"})
    try:
        payload = json.loads(response.content.decode("utf-8") or "{}")
    except Exception:
        payload = {}
    return {"success": bool(payload.get("success")), "op": payload.get("op"),
            "error": payload.get("error", ""), "status": response.status_code}


def _crea_op_response(request, data: dict):
    causale_doc = (_safe_text(data.get("causale_doc"), 20) or "OP").upper()
    anno = _safe_text(data.get("anno"), 10)
    numero = _safe_text(data.get("numero"), 30)
    if anno and numero:
        # Stesse regole di «Modifica OP»: causale delle liste, anno a 4 cifre, numero solo cifre. Prima passava
        # qualsiasi testo (es. «OP/2026/1729/2026/AW5025», «OP-2026-1491/2026/LCN60004»).
        from .modifica_op import valida_numero

        try:
            valida_numero(causale_doc, anno, numero)
        except ValueError as exc:
            return _json_error(str(exc), status=400)
    fase = _safe_text(data.get("fase"), 30)
    pn = _safe_text(data.get("pn"), 200)
    capocommessa = _safe_text(data.get("capocommessa"), 255)
    car = _safe_text(data.get("car"), 255)
    note = _safe_text(data.get("note"), 180)
    collaudo_benestare = bool(data.get("collaudo_benestare"))

    if not anno:
        return _json_error("anno obbligatorio", status=400)
    if not numero:
        return _json_error("numero obbligatorio", status=400)
    if not pn:
        return _json_error("P/N obbligatorio", status=400)
    if not capocommessa:
        return _json_error("Capocommessa obbligatorio", status=400)
    if not car:
        return _json_error("CAR obbligatorio", status=400)

    cols = legacy_table_columns("ordini_produzione")
    if OP_ITEM_ID_COL not in cols:
        return _json_error("Schema ordini_produzione non compatibile", status=500)

    op_title = _safe_text(f"{causale_doc}/{anno}/{numero}", 100)
    stato_val = "Benestare" if collaudo_benestare else "Aperto"

    if data.get("verifica"):
        # Solo controllo, nessun inserimento: la pagina crea l'OP al primo salvataggio
        # di un blocco, così chi esce prima non lascia OP vuoti.
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM ordini_produzione WHERE title = %s", [op_title])
                esiste = bool((cursor.fetchone() or [0])[0])
        except DatabaseError as exc:
            return _json_error(str(exc), status=500)
        if esiste:
            return _json_error(f"L'OP {op_title} esiste già: sceglilo dall'elenco.", status=409)
        return JsonResponse({
            "success": True,
            "verifica": True,
            "op": {"item_id": None, "id": op_title, "pn": pn, "capo": capocommessa, "car": car, "stato": stato_val},
        })

    info_chunks: list[str] = []
    if fase:
        info_chunks.append(f"Fase {fase}")
    if collaudo_benestare:
        info_chunks.append("Collaudo benestare: SI")
    if note:
        info_chunks.append(note)
    in1text_val = _safe_text(" | ".join(info_chunks), 255)

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    display_name = _safe_text(
        (legacy_user.nome if legacy_user else None) or request.user.get_full_name() or request.user.username,
        255,
    )

    payload_map = {
        "title": op_title,
        "part_number": pn,
        "in1text": in1text_val,
        "capocomessa": capocommessa,
        "incaricato": car,
        "stato": _safe_text(stato_val, 50),
        "created_by": display_name,
        "modified_by": display_name,
    }
    insert_writable = {k: v for k, v in payload_map.items() if k in cols}
    if "created_datetime" in cols:
        insert_writable["created_datetime"] = ("__sql__", "SYSUTCDATETIME()")
    if "modified_datetime" in cols:
        insert_writable["modified_datetime"] = ("__sql__", "SYSUTCDATETIME()")

    try:
        with transaction.atomic(using="default"):
            with connections["default"].cursor() as cursor:
                # Gli OP locali usano item_id negativi per evitare collisioni future con SharePoint.
                cursor.execute(
                    f"""
                    SELECT COALESCE(MIN(TRY_CAST({OP_ITEM_ID_COL} AS INT)), 0)
                    FROM ordini_produzione WITH (UPDLOCK, HOLDLOCK)
                    """
                )
                row_min = cursor.fetchone()
                min_numeric = int(row_min[0] or 0) if row_min else 0
                next_local_item_id = -1 if min_numeric >= 0 else (min_numeric - 1)
                insert_writable[OP_ITEM_ID_COL] = str(next_local_item_id)

                insert_cols: list[str] = []
                insert_placeholders: list[str] = []
                insert_params: list = []
                for col, val in insert_writable.items():
                    insert_cols.append(col)
                    if isinstance(val, tuple) and val[0] == "__sql__":
                        insert_placeholders.append(val[1])
                    else:
                        insert_placeholders.append("%s")
                        insert_params.append(val)

                quoted_insert_cols = _quoted_columns(insert_cols)
                cursor.execute(
                    f"""
                    INSERT INTO ordini_produzione ({quoted_insert_cols})
                    OUTPUT
                        INSERTED.id,
                        INSERTED.{OP_ITEM_ID_COL},
                        INSERTED.title,
                        INSERTED.part_number,
                        INSERTED.capocomessa,
                        INSERTED.incaricato,
                        INSERTED.stato
                    VALUES ({', '.join(insert_placeholders)})
                    """,
                    insert_params,
                )
                row = cursor.fetchone()

        if not row:
            return JsonResponse({"success": False, "error": "Inserimento OP non riuscito"}, status=500)

        local_id = int(row[0]) if row[0] is not None else None
        sp_item_id = str(row[1] or "").strip()
        op_row = {
            "item_id": sp_item_id,
            "id": row[2] or "—",
            "pn": row[3] or "—",
            "capo": row[4] or "—",
            "car": row[5] or "—",
            "stato": row[6] or "Aperto",
            "anomalie_count": 0,
        }

        try:
            log_action(
                request,
                "op_creato",
                "ordini_produzione",
                {"local_id": local_id, "item_id": sp_item_id, "title": op_row["id"]},
            )
        except Exception:
            logger.exception("_crea_op_response: registro attività non scritto")

        return JsonResponse(
            {
                "success": True,
                "item_id": sp_item_id or (f"local:{local_id}" if local_id is not None else None),
                "local_id": local_id,
                "op": op_row,
            }
        )
    except DatabaseError as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=500)


@login_required
def api_db_anomalie(request):
    sp_item_id = request.GET.get("sp_item_id")
    if not sp_item_id:
        return JsonResponse([], safe=False)
    try:
        sp_item_id_int = int(sp_item_id)
    except (TypeError, ValueError):
        return _json_error("sp_item_id non valido", status=400)

    if not _has_table("anomalie"):
        return JsonResponse([], safe=False)

    # Scope ristretto (ASSIGNED/OWN) o sistema dei ruoli: lettura del singolo OP
    # consentita solo se l'utente ha titolo. Per lo scope ALL si salta la verifica.
    from core.permessi import sistema_ruoli_attivo

    if sistema_ruoli_attivo() or _request_anomalie_list_scope(request) != AnomalieListScope.ALL:
        op_row = _report_op_row(sp_item_id_int, None)
        op_title = _safe_text((op_row or {}).get("title"), 100)
        if not _can_view_anomalie_for_op(request, op_title):
            return _json_error("Permesso negato", status=403)

    cols = legacy_table_columns("anomalie")
    rdc_col = ", numero_rdc" if "numero_rdc" in cols else ""

    try:
        sql = f"""
            SELECT
                id,
                sharepoint_item_id,
                ex_op_nominativo,
                seriale,
                descrizione,
                note_capocommessa,
                pezzo_recuperato,
                aprire_rdc{rdc_col},
                segnalare_cliente,
                chiudere,
                avanzamento,
                modified_datetime
            FROM anomalie
            WHERE op_lookup_id = %s
            ORDER BY seriale
        """
        rows = _fetch_all_dict(sql, [sp_item_id_int])
        result = _serialize_anomalie_rows(rows)
        return JsonResponse(result, safe=False)
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)


@login_required
def api_ordini(request):
    """OP della pagina Gestione anomalie: solo quelli che la persona può vedere."""
    if not _has_table("ordini_produzione"):
        return JsonResponse([], safe=False)
    try:
        return JsonResponse(_ordini_payload(request, per_apertura=False), safe=False)
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)


@login_required
def api_anomalie(request):
    # Compatibilita frontend legacy: accetta op_item_id o sp_item_id e usa il DB locale.
    sp_item_id = request.GET.get("sp_item_id") or request.GET.get("op_item_id")
    # Titolo OP (ex_op_nominativo): usato come fallback quando op_lookup_id e' NULL.
    # Molti OP non hanno sharepoint_item_id (sistema in migrazione da SharePoint),
    # quindi le anomalie salvate restano con op_lookup_id NULL e sparirebbero
    # dall'elenco filtrato per solo op_lookup_id. Il match per titolo le recupera.
    op_title = _safe_text(request.GET.get("op_id"), 100)
    if not sp_item_id:
        resolved = _resolve_op_lookup_id(None, request.GET.get("op_id"))
        if resolved is not None:
            sp_item_id = str(resolved)
    if not sp_item_id and not op_title:
        return JsonResponse([], safe=False)

    sp_item_id_int = None
    if sp_item_id:
        try:
            sp_item_id_int = int(sp_item_id)
        except (TypeError, ValueError):
            return _json_error("sp_item_id non valido", status=400)
    if not _has_table("anomalie"):
        return JsonResponse([], safe=False)

    cols = legacy_table_columns("anomalie")
    rdc_col = ", numero_rdc" if "numero_rdc" in cols else ""
    autore_col = ", created_by_user_id" if "created_by_user_id" in cols else ""

    # Se non ho il titolo OP ma ho il lookup id, lo derivo per estendere il match
    # anche ai record con op_lookup_id NULL ma stesso ex_op_nominativo.
    if not op_title and sp_item_id_int is not None:
        try:
            op_rows = _fetch_all_dict(
                f"SELECT TOP 1 title FROM ordini_produzione WHERE {OP_ITEM_ID_COL} = %s",
                [sp_item_id_int],
            )
            if op_rows:
                op_title = _safe_text(op_rows[0].get("title"), 100)
        except Exception:
            op_title = ""

    if not _can_view_anomalie_for_op(request, op_title or str(sp_item_id_int or "")):
        return _json_error("Permesso negato", status=403)

    # Costruisce la WHERE: per lookup id (se presente) E/O per titolo OP.
    where_parts: list[str] = []
    params: list = []
    if sp_item_id_int is not None:
        where_parts.append("op_lookup_id = %s")
        params.append(sp_item_id_int)
    if op_title:
        if connections["default"].vendor == "sqlite":
            where_parts.append("LOWER(ex_op_nominativo) = LOWER(%s)")
        else:
            where_parts.append("LOWER(CAST(ex_op_nominativo AS NVARCHAR(MAX))) = LOWER(%s)")
        params.append(op_title)
    where_clause = " OR ".join(where_parts)

    try:
        rows = _fetch_all_dict(
            f"""
            SELECT
                id,
                sharepoint_item_id,
                ex_op_nominativo,
                seriale,
                descrizione,
                note_capocommessa,
                pezzo_recuperato,
                aprire_rdc{rdc_col},
                segnalare_cliente,
                chiudere,
                avanzamento,
                modified_datetime{autore_col}
            FROM anomalie
            WHERE {where_clause}
            ORDER BY seriale
            """,
            params,
        )
        # Dedup difensivo: con WHERE in OR un record puo' matchare entrambi i rami.
        seen_ids = set()
        unique_rows = []
        for r in rows:
            rid = r.get("id")
            if rid in seen_ids:
                continue
            seen_ids.add(rid)
            unique_rows.append(r)
        autori = {r.get("id"): r.get("created_by_user_id") for r in unique_rows}
        payload_rows = _serialize_anomalie_rows(unique_rows)
        _arricchisci_con_blocchi(payload_rows)
        nomi_autori = _nomi_utenti_legacy(autori.values())
        for r in payload_rows:
            r["autore_id"] = autori.get(r.get("local_id"))
            r["inserita_da"] = nomi_autori.get(r["autore_id"], "")
        _segna_riapribili(request, payload_rows, op_title, autori)
        _segna_serve_azione(payload_rows)
        _segna_dove_pezzi_terzista(payload_rows)
        _segna_eliminabili(request, payload_rows, {r.get("id"): r for r in unique_rows}, autori, op_title)
        _segna_qualita_e_carico(request, payload_rows, {r.get("id"): r for r in unique_rows}, op_title)
        _segna_smo(payload_rows)
        return JsonResponse(payload_rows, safe=False)
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)


@login_required
def api_anomalie_allegati(request):
    try:
        if request.method != "GET":
            return _json_error("Metodo non consentito", status=405)
        local_id_raw = str(request.GET.get("local_id") or "").strip()
        if not local_id_raw.isdigit():
            return _json_error("local_id non valido", status=400)
        local_id = int(local_id_raw)
        row = _anomaly_local_row(local_id)
        if not row:
            return _json_error("Anomalia non trovata", status=404)
        op_id = str(row.get("ex_op_nominativo") or "").strip()
        if not _can_view_anomalie_for_op(request, op_id):
            return _json_error("Permesso negato", status=403)
        can_edit = _can_edit_anomalie_for_op(request, op_id)
        return JsonResponse(
            {
                "success": True,
                "attachments": _list_attachments_for_local(local_id),
                "removed": _list_removed_attachments(local_id),
                "local_id": local_id,
                "can_edit": bool(can_edit),
            }
        )
    except Exception as exc:
        logger.exception("[anomalie] errore api_anomalie_allegati")
        return _json_error(f"Errore allegati: {exc}", status=500)


def _registro_allegati(request, local_id: int, op_id: str, azione: str, nomi: list[str], dove: str = "") -> None:
    """Registro attività: allegati aggiunti (``allegato``) o tolti (``allegato_tolto``)."""
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action

        legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        identity = _current_user_identity(request)
        log_anomalia_portal_action(
            anomalia_id=local_id, op_id=op_id, action=azione, user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=identity.get("name") or request.user.username,
            note=", ".join(str(n) for n in nomi)[:500], ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            payload={"allegati": [str(n)[:200] for n in nomi][:50], **({"dove": dove} if dove else {})},
        )
    except Exception:
        logger.warning("allegati: registro non scritto id=%s", local_id, exc_info=True)


@login_required
@require_POST
def api_anomalie_allegati_copia(request):
    """Copia gli allegati di un'anomalia di origine su una nuova (clonazione di un OP)."""
    import shutil

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        da_id, a_id = int(data.get("da")), int(data.get("a"))
    except Exception:
        return _json_error("Anomalie non valide", status=400)
    origine, destinazione = _anomaly_local_row(da_id), _anomaly_local_row(a_id)
    if not origine or not destinazione:
        return _json_error("Anomalia non trovata", status=404)
    if not _can_view_anomalie_for_op(request, str(origine.get("ex_op_nominativo") or "").strip()):
        return _json_error("Permesso negato sull'anomalia di origine", status=403)
    if not _can_attach_anomalia(request, a_id, str(destinazione.get("ex_op_nominativo") or "").strip()):
        return _json_error("Permesso negato sulla nuova anomalia", status=403)

    sorgente = _attachment_dir_for_local(da_id)
    allegati = _list_attachments_for_local(da_id)
    if not allegati:
        return JsonResponse({"success": True, "copiati": 0})
    cartella = _attachment_dir_for_local(a_id, create=True)
    copiati, errori = 0, []
    for item in allegati:
        try:
            nome = _safe_attachment_filename(item["name"]) or "allegato"
            shutil.copy2(sorgente / item["file_id"], cartella / f"{uuid4().hex}__{nome}")
            copiati += 1
        except OSError as exc:
            errori.append(f"{item['name']}: {exc}")
    if copiati:
        _registro_allegati(request, a_id, str(destinazione.get("ex_op_nominativo") or "").strip(), "allegato",
                           [i["name"] for i in allegati], f"copiati da {codice_anomalia(da_id)}")
    try:
        log_action(request, "anomalia_allegati_copiati", "anomalie", {"da": da_id, "a": a_id, "copiati": copiati})
    except Exception:
        logger.exception("api_anomalie_allegati_copia: registro attività non scritto")
    if errori:
        logger.warning("[anomalie] copia allegati %s -> %s: %s", da_id, a_id, "; ".join(errori))
    return JsonResponse({"success": not errori, "copiati": copiati, "errors": errori})


@login_required
def api_anomalie_allegati_upload(request):
    try:
        if request.method != "POST":
            return _json_error("Metodo non consentito", status=405)
        local_id_raw = str(request.POST.get("local_id") or "").strip()
        if not local_id_raw.isdigit():
            return _json_error("local_id non valido", status=400)
        local_id = int(local_id_raw)
        row = _anomaly_local_row(local_id)
        if not row:
            return _json_error("Anomalia non trovata", status=404)
        op_id = str(row.get("ex_op_nominativo") or "").strip()
        ambito = str(request.POST.get("ambito") or "").strip().lower()
        per_qualita = ambito == "qualita"
        if per_qualita:
            # Allegati della decisione qualità: solo chi decide la qualità.
            from anomalie.incaricati import incaricato_qualita
            from anomalie.qualita_views import puo_decisione_qualita
            if not (puo_decisione_qualita(request) or incaricato_qualita(request, local_id)):
                return _json_error("Permesso negato: allega alla decisione qualità solo la qualità", status=403)
        elif not _can_attach_anomalia(request, local_id, op_id):
            return _json_error("Permesso negato", status=403)
        # Allegati della decisione del capocommessa: solo chi decide (modifica l'OP).
        per_decisione = ambito == "decisione"
        if per_decisione and not _can_edit_anomalie_for_op(request, op_id):
            return _json_error("Permesso negato: solo chi decide può allegare alla decisione", status=403)

        files = request.FILES.getlist("files")
        if not files:
            return _json_error("Nessun file caricato", status=400)

        folder = _attachment_dir_for_local(local_id, create=True)
        # Diagnostica upload (prod): traccia destinazione e scrivibilità reale.
        try:
            probe = folder / f".write_test_{uuid4().hex}.tmp"
            with probe.open("wb") as _fh:
                _fh.write(b"ok")
            probe.unlink()
            writable_ok = True
            writable_err = ""
        except OSError as _wexc:
            writable_ok = False
            writable_err = str(_wexc)
        logger.info(
            "[anomalie] allegati_upload start local_id=%s op=%s dir=%s scrivibile=%s%s file_count=%s",
            local_id, op_id, folder, writable_ok,
            f" err={writable_err}" if writable_err else "", len(files),
        )
        # Fail-fast esplicito: se la cartella destinazione non è scrivibile (es.
        # ANOMALIE_ATTACHMENTS_DIR errato o senza permessi IIS_IUSRS in prod), NON
        # restituire un falso successo. Errore chiaro + log, così il problema non
        # resta silenzioso ("messaggio verde" ma file mai salvato).
        if not writable_ok:
            logger.error(
                "[anomalie] allegati_upload cartella non scrivibile local_id=%s op=%s dir=%s err=%s",
                local_id, op_id, folder, writable_err,
            )
            return _json_error(
                f"Cartella allegati non scrivibile sul server ({folder}): {writable_err}",
                status=500,
            )
        saved_file_ids, saved_names, errors = salva_file_allegati(local_id, folder, files, per_decisione=per_decisione,
                                                                  per_qualita=per_qualita)
        saved = len(saved_file_ids)
        if saved_names:
            _registro_allegati(request, local_id, op_id, "allegato", saved_names,
                               "decisione qualità" if per_qualita else ("decisione" if per_decisione else ""))

        logger.info(
            "[anomalie] allegati_upload done local_id=%s op=%s saved=%s errors=%s",
            local_id, op_id, saved, len(errors),
        )

        if saved_file_ids:
            try:
                log_action(
                    request,
                    "anomalia_allegato_upload",
                    "anomalie",
                    {
                        "local_id": local_id,
                        "op_id": op_id,
                        "file_count": len(saved_file_ids),
                        "files": saved_names,
                    },
                )
            except Exception:
                logger.exception("api_anomalie_allegati_upload: registro attività non scritto")

        return JsonResponse(
            {
                "success": saved > 0 and not errors,
                "saved": saved,
                "errors": errors,
                "attachments": _list_attachments_for_local(local_id),
                "local_id": local_id,
            },
            status=200 if saved > 0 else 400,
        )
    except Exception as exc:
        logger.exception("[anomalie] errore api_anomalie_allegati_upload")
        return _json_error(f"Errore upload allegati: {exc}", status=500)


def salva_file_allegati(local_id: int, folder, files, *, per_decisione: bool = False, per_qualita: bool = False):
    """Scrive i file caricati nella cartella allegati dell'anomalia (stesse regole per
    pagina e link mail). Ritorna ``(file_id salvati, nomi, errori)``; non solleva."""
    saved_file_ids: list[str] = []
    saved_names: list[str] = []
    errors: list[str] = []
    for f in files:
        original = str(getattr(f, "name", "") or "").strip()
        safe_name = _safe_attachment_filename(original)
        if not safe_name:
            errors.append(f"{original or 'file'}: nome non valido")
            continue
        if not _is_allowed_attachment(safe_name):
            errors.append(f"{original}: formato non supportato")
            continue
        file_size = int(getattr(f, "size", 0) or 0)
        if file_size <= 0:
            errors.append(f"{original}: file vuoto")
            continue
        if file_size > ALLEGATI_MAX_FILE_SIZE:
            errors.append(f"{original}: supera {DOCUMENT_MAX_MB} MB")
            continue
        suffisso = ALLEGATI_QUALITA_SUFFIX if per_qualita else (ALLEGATI_DECISIONE_SUFFIX if per_decisione else "")
        file_id = f"{uuid4().hex}{suffisso}__{safe_name}"
        target = folder / file_id
        try:
            with target.open("wb") as dest:
                for chunk in f.chunks():
                    dest.write(chunk)
        except OSError as wexc:
            # Es. cartella non scrivibile da IIS_IUSRS in prod: non abbattere
            # l'intero upload, registra l'errore per-file e prosegui.
            logger.error(
                "[anomalie] allegati_upload scrittura fallita local_id=%s file=%s target=%s: %s",
                local_id, safe_name, target, wexc,
            )
            errors.append(f"{original}: scrittura fallita ({wexc})")
            continue
        saved_file_ids.append(file_id)
        saved_names.append(safe_name)
    if saved_file_ids:
        _mark_attachment_pending(local_id, saved_file_ids)
    return saved_file_ids, saved_names, errors


@login_required
def api_anomalie_allegati_delete(request):
    try:
        if request.method != "POST":
            return _json_error("Metodo non consentito", status=405)
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        local_id_raw = str(payload.get("local_id") or "").strip()
        file_id = str(payload.get("file_id") or "").strip()
        if not local_id_raw.isdigit():
            return _json_error("local_id non valido", status=400)
        local_id = int(local_id_raw)
        row = _anomaly_local_row(local_id)
        if not row:
            return _json_error("Anomalia non trovata", status=404)
        op_id = str(row.get("ex_op_nominativo") or "").strip()
        if not _can_attach_anomalia(request, local_id, op_id):
            return _json_error("Permesso negato", status=403)
        if file_id.startswith("descrizione:") and file_id.split(":", 1)[1].isdigit():
            from .quality_models import AnomaliaDescrizioneAllegato
            attached = AnomaliaDescrizioneAllegato.objects.filter(
                pk=int(file_id.split(":", 1)[1]),
                descrizione__segnalazione__anomalia_id=local_id,
            ).first()
            folder = _attachment_dir_for_local(local_id, create=False).resolve()
            path = (folder / attached.file_rel).resolve() if attached else None
            if path and not path.is_relative_to(folder):
                path = None
        else:
            path = _attachment_file_path(local_id, file_id)
        if not path or not path.exists() or not path.is_file():
            return _json_error("Allegato non trovato", status=404)
        deleted_name = _attachment_display_name(path.name)
        # Non si cancella: il file va nel cestino dell'anomalia e si può ripristinare.
        try:
            _cestina_allegato(local_id, path)
        except OSError as exc:
            return _json_error(str(exc), status=500)
        if file_id.startswith("descrizione:") and attached:
            attached.delete()
        _remove_attachment_sync_meta_entry(local_id, file_id)
        _registro_allegati(request, local_id, op_id, "allegato_tolto", [deleted_name])
        try:
            log_action(
                request,
                "anomalia_allegato_delete",
                "anomalie",
                {"local_id": local_id, "op_id": op_id, "file_id": file_id, "file_name": deleted_name},
            )
        except Exception:
            logger.exception("api_anomalie_allegati_delete: registro attività non scritto")
        return JsonResponse({"success": True, "attachments": _list_attachments_for_local(local_id),
                             "removed": _list_removed_attachments(local_id), "local_id": local_id})
    except Exception as exc:
        logger.exception("[anomalie] errore api_anomalie_allegati_delete")
        return _json_error(f"Errore eliminazione allegato: {exc}", status=500)



@login_required
def api_anomalie_allegati_ripristina(request):
    """Rimette tra gli allegati un file tolto (stessi permessi di chi può toglierlo)."""
    try:
        if request.method != "POST":
            return _json_error("Metodo non consentito", status=405)
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            payload = {}
        local_id_raw = str(payload.get("local_id") or "").strip()
        file_id = str(payload.get("file_id") or "").strip()
        if not local_id_raw.isdigit():
            return _json_error("local_id non valido", status=400)
        local_id = int(local_id_raw)
        row = _anomaly_local_row(local_id)
        if not row:
            return _json_error("Anomalia non trovata", status=404)
        op_id = str(row.get("ex_op_nominativo") or "").strip()
        if not _can_attach_anomalia(request, local_id, op_id):
            return _json_error("Permesso negato", status=403)
        if not file_id or not _ALLEGATI_FILE_ID_RE.match(file_id) or file_id == ALLEGATI_SYNC_META_FILENAME:
            return _json_error("Allegato non trovato", status=404)
        cestino = _cestino_dir_for_local(local_id, create=False)
        path = cestino / file_id
        try:
            dentro = cestino.resolve() in path.resolve().parents
        except OSError:
            dentro = False
        if not dentro or not path.is_file():
            return _json_error("Allegato non trovato", status=404)
        folder = _attachment_dir_for_local(local_id, create=True)
        nuovo_id = file_id
        if (folder / nuovo_id).exists():
            prefisso, _sep, nome = file_id.partition("__")
            suffisso = next((x for x in (ALLEGATI_QUALITA_SUFFIX, ALLEGATI_DECISIONE_SUFFIX) if prefisso.endswith(x)), "")
            nuovo_id = f"{uuid4().hex}{suffisso}__{nome or 'allegato'}"
        try:
            path.replace(folder / nuovo_id)
        except OSError as exc:
            return _json_error(str(exc), status=500)
        _mark_attachment_pending(local_id, [nuovo_id])
        nome = _attachment_display_name(nuovo_id)
        _registro_allegati(request, local_id, op_id, "allegato_ripristinato", [nome])
        try:
            log_action(request, "anomalia_allegato_ripristina", "anomalie",
                       {"local_id": local_id, "op_id": op_id, "file_id": nuovo_id, "file_name": nome})
        except Exception:
            logger.exception("api_anomalie_allegati_ripristina: registro attività non scritto")
        return JsonResponse({"success": True, "attachments": _list_attachments_for_local(local_id),
                             "removed": _list_removed_attachments(local_id), "local_id": local_id})
    except Exception as exc:
        logger.exception("[anomalie] errore api_anomalie_allegati_ripristina")
        return _json_error(f"Errore ripristino allegato: {exc}", status=500)


@login_required
def api_anomalie_descrizione_allegati_upload(request):
    """Carica allegati privati associandoli a una specifica descrizione."""
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    local_id_raw = str(request.POST.get("local_id") or "").strip()
    descrizione_id_raw = str(request.POST.get("descrizione_id") or "").strip()
    if not local_id_raw.isdigit() or not descrizione_id_raw.isdigit():
        return _json_error("Riferimento segnalazione o descrizione non valido", status=400)
    local_id = int(local_id_raw)
    row = _anomaly_local_row(local_id)
    if not row:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(row.get("ex_op_nominativo") or "").strip()
    if not _can_attach_anomalia(request, local_id, op_id):
        return _json_error("Permesso negato", status=403)
    from .quality_models import AnomaliaDescrizione, AnomaliaDescrizioneAllegato
    descrizione = AnomaliaDescrizione.objects.filter(
        pk=int(descrizione_id_raw), segnalazione__anomalia_id=local_id,
    ).first()
    if not descrizione:
        return _json_error("Descrizione non trovata", status=404)
    files = request.FILES.getlist("files")
    if not files:
        return _json_error("Nessun file caricato", status=400)
    folder = _attachment_dir_for_local(local_id, create=True)
    saved = []
    errors = []
    for uploaded in files:
        name = _safe_attachment_filename(getattr(uploaded, "name", ""))
        size = int(getattr(uploaded, "size", 0) or 0)
        if not name or not _is_allowed_attachment(name):
            errors.append("Formato o nome file non supportato")
            continue
        if size <= 0 or size > ALLEGATI_MAX_FILE_SIZE:
            errors.append(f"{name}: dimensione non valida o oltre {DOCUMENT_MAX_MB} MB")
            continue
        file_rel = f"{uuid4().hex}__{name}"
        target = folder / file_rel
        try:
            with target.open("wb") as destination:
                for chunk in uploaded.chunks():
                    destination.write(chunk)
            attachment = AnomaliaDescrizioneAllegato.objects.create(
                descrizione=descrizione,
                nome=name,
                file_rel=file_rel,
                size=size,
                mime=getattr(uploaded, "content_type", "") or mimetypes.guess_type(name)[0] or "",
                uploaded_by=request.user,
            )
            saved.append({"id": attachment.pk, "nome": name, "size": size})
        except OSError:
            logger.exception("Upload allegato descrizione fallito: anomalia=%s", local_id)
            errors.append(f"{name}: scrittura fallita")
    return JsonResponse({"success": bool(saved) and not errors, "allegati": saved, "errors": errors}, status=200 if saved else 400)


def _resolve_anomalia_attachment_path(local_id: int, file_id: str):
    """Percorso dell'allegato ``file_id`` dell'anomalia, o ``None``.

    Vale per gli allegati della segnalazione e per quelli di una riga di
    descrizione (``descrizione:<id>``); il file deve stare dentro la cartella
    dell'anomalia. Nessun controllo d'accesso: lo fa chi chiama (permesso ACL
    nel portale, token nella pagina raggiunta dalla mail).
    """
    file_id = str(file_id or "").strip()
    if file_id.startswith("descrizione:") and file_id.split(":", 1)[1].isdigit():
        from .quality_models import AnomaliaDescrizioneAllegato
        attached = AnomaliaDescrizioneAllegato.objects.filter(
            pk=int(file_id.split(":", 1)[1]),
            descrizione__segnalazione__anomalia_id=local_id,
        ).first()
        folder = _attachment_dir_for_local(local_id, create=False).resolve()
        path = (folder / attached.file_rel).resolve() if attached else None
        if path and not path.is_relative_to(folder):
            path = None
    else:
        path = _attachment_file_path(local_id, file_id)
    if not path or not path.exists() or not path.is_file():
        return None
    return path


@login_required
def api_anomalie_allegati_file(request):
    try:
        if request.method != "GET":
            return _json_error("Metodo non consentito", status=405)
        local_id_raw = str(request.GET.get("local_id") or "").strip()
        file_id = str(request.GET.get("file_id") or "").strip()
        if not local_id_raw.isdigit():
            return _json_error("local_id non valido", status=400)
        local_id = int(local_id_raw)
        row = _anomaly_local_row(local_id)
        if not row:
            return _json_error("Anomalia non trovata", status=404)
        op_id = str(row.get("ex_op_nominativo") or "").strip()
        if not _can_view_anomalie_for_op(request, op_id):
            return _json_error("Permesso negato", status=403)
        path = _resolve_anomalia_attachment_path(local_id, file_id)
        if not path:
            return _json_error("Allegato non trovato", status=404)

        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        display_name = _attachment_display_name(path.name)
        force_download = str(request.GET.get("download") or "").strip() in {"1", "true", "yes", "on"}
        # Mail e testi degli esiti si scaricano sempre: il browser non li apre in modo sicuro.
        force_download = force_download or path.suffix.lower() in ESITI_SOLO_DOWNLOAD
        try:
            log_action(
                request,
                "anomalia_allegato_download" if force_download else "anomalia_allegato_open",
                "anomalie",
                {"local_id": local_id, "op_id": op_id, "file_id": file_id, "file_name": display_name},
            )
        except Exception:
            logger.exception("api_anomalie_allegati_file: registro attività non scritto")
        from core.download_security import ALLEGATI_INLINE_MIME_TYPES, harden_sniffed_response, read_head

        fh = path.open("rb")
        response = FileResponse(fh, as_attachment=force_download, filename=display_name, content_type=mime)
        # Inline solo se il contenuto coincide con l'estensione; il resto esce come allegato in sandbox (audit [56]).
        return harden_sniffed_response(response, display_name, read_head(fh),
                                       inline_types=frozenset() if force_download else ALLEGATI_INLINE_MIME_TYPES)
    except Exception as exc:
        logger.exception("[anomalie] errore api_anomalie_allegati_file")
        return _json_error(f"Errore apertura allegato: {exc}", status=500)


@login_required
def api_campi(request):
    return JsonResponse(
        {
            "db_tables": {
                "ordini_produzione": sorted(list(legacy_table_columns("ordini_produzione"))),
                "anomalie": sorted(list(legacy_table_columns("anomalie"))),
            },
        }
    )


@login_required
def api_salva(request):
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile", status=500)

    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return _json_error("Body JSON non valido", status=400)

    if not isinstance(data, dict):
        return _json_error("Body JSON non valido", status=400)

    item_id = _safe_text(data.get("item_id"), 100)
    fase_segnalazione = _safe_text(data.get("fase"), 100)
    if not item_id and not fase_segnalazione:
        return _json_error("Fase obbligatoria", status=400)

    result = _salva_riga_anomalia(request, data)
    if not result.get("success"):
        return JsonResponse({"success": False, "error": result.get("error", "")}, status=result.get("status", 500))
    local_id = result.get("local_id")

    # Scheda qualita' (fire-and-forget, savepoint: un errore qui
    # non deve mai invalidare il salvataggio della segnalazione).
    if local_id is not None:
        try:
            from anomalie.qualita_service import sync_da_anomalia
            from anomalie.quality_models import AnomaliaSegnalazioneMeta
            with transaction.atomic():
                scheda = sync_da_anomalia(local_id)
                _salva_dove_pezzi_terzista(request, scheda, data)
                _salva_passa_a(request, scheda, data, local_id)
                meta = AnomaliaSegnalazioneMeta.objects.filter(anomalia_id=local_id).first()
                if meta is None and fase_segnalazione:
                    meta = AnomaliaSegnalazioneMeta.objects.create(anomalia_id=local_id, fase=fase_segnalazione)
                if meta is not None:
                    if fase_segnalazione:
                        meta.fase = fase_segnalazione
                    meta.save(update_fields=["fase", "updated_at"])
                    # Risposte per descrizione (segnalazioni con piu' descrizioni nella
                    # stessa riga): si registra solo cio' che e' davvero cambiato, cosi'
                    # autore e data della risposta restano quelli di chi l'ha scritta.
                    risposte_raw = data.get("descrizioni_risposte")
                    if isinstance(risposte_raw, dict):
                        identity = _current_user_identity(request)
                        risposta_da = _safe_text(identity.get("name") or request.user.get_full_name() or request.user.username, 200)
                        for detail in meta.descrizioni.all():
                            if str(detail.pk) not in risposte_raw:
                                continue
                            nuova = _safe_text(risposte_raw.get(str(detail.pk)), 5000) or ""
                            if nuova == (detail.risposta_capocommessa or ""):
                                continue
                            detail.risposta_capocommessa = nuova
                            detail.risposta_da = risposta_da or ""
                            detail.risposta_il = timezone.now()
                            detail.save(update_fields=["risposta_capocommessa", "risposta_da", "risposta_il", "updated_at"])
        except Exception:
            logger.warning("api_salva: scheda qualita' non aggiornata id=%s", local_id, exc_info=True)

    return JsonResponse(
        {
            "success": True,
            "item_id": result.get("item_id"),
            "local_id": local_id,
        }
    )


@login_required
def nc_dismessa_redirect(request, resto=""):
    """Vecchi link della sezione «Non conformità», tolta: si va a Gestione anomalie."""
    return redirect("gestione_anomalie_page")


@login_required
def api_riapri(request):
    """Riapre un'anomalia chiusa: torna aperta e «In attesa» della decisione."""
    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        local_id = int(data.get("local_id"))
    except Exception:
        return _json_error("local_id non valido", status=400)
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile", status=500)
    rows = _fetch_all_dict("SELECT TOP 1 id, ex_op_nominativo, chiudere FROM anomalie WHERE id = %s", [local_id])
    if not rows:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(rows[0].get("ex_op_nominativo") or "").strip()
    if not _can_riaprire_anomalia(request, local_id, op_id):
        return _json_error("Permesso negato: riapre l'anomalia solo chi ne è incaricato", status=403)
    if not rows[0].get("chiudere"):
        return _json_error("L'anomalia è già aperta", status=400)

    cols = legacy_table_columns("anomalie")
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    sets = ["chiudere = 0"]
    params: list = []
    if "avanzamento" in cols:
        sets.append("avanzamento = %s")
        params.append(_canonicalize_avanzamento("In attesa"))
    if "modified_datetime" in cols:
        sets.append("modified_datetime = SYSUTCDATETIME()")
    if "modified_by_user_id" in cols and legacy_user:
        sets.append("modified_by_user_id = %s")
        params.append(legacy_user.id)
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(f"UPDATE anomalie SET {', '.join(sets)} WHERE id = %s", params + [local_id])
    except DatabaseError as exc:
        return _json_error(str(exc), status=500)

    try:
        log_action(request, "anomalia_riaperta", "anomalie", {"local_id": local_id, "op_id": op_id})
    except Exception:
        logger.exception("api_riapri: registro attività non scritto")
    try:
        identity = _current_user_identity(request)
        from anomalie.mail_action_service import log_anomalia_portal_action
        log_anomalia_portal_action(
            anomalia_id=local_id,
            op_id=op_id,
            action="riapri",
            user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=identity.get("name") or request.user.username,
            previous_status="Chiusa",
            new_status="In attesa",
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
    except Exception:
        logger.warning("api_riapri: timeline log fallita id=%s", local_id, exc_info=True)
    try:
        from anomalie.qualita_service import sync_da_anomalia
        with transaction.atomic():
            sync_da_anomalia(local_id)
    except Exception:
        logger.warning("api_riapri: scheda qualita' non aggiornata id=%s", local_id, exc_info=True)
    return JsonResponse({"success": True, "local_id": local_id, "item_id": f"local:{local_id}"})


# ── Esiti: risposta del cliente e azione effettuata ──────────────────────────
# Li registra chi e' incaricato dell'anomalia (capocommessa, CAR, controllore, chi
# modifica l'OP), con i file allegati: stanno nella cartella dell'anomalia, quindi si
# vedono e si scaricano come gli altri allegati.

_AZIONI_CON_RIVERIFICA = ("rilavor", "ripar")


def _azione_chiede_riverifica(azione: str) -> bool:
    nome = str(azione or "").strip().lower()
    return any(k in nome for k in _AZIONI_CON_RIVERIFICA)


def _salva_file_esito(local_id: int, files) -> tuple[list[str], list[str]]:
    """Salva i file nella cartella allegati dell'anomalia: ``(file_id salvati, errori)``."""
    salvati: list[str] = []
    errori: list[str] = []
    if not files:
        return salvati, errori
    folder = _attachment_dir_for_local(local_id, create=True)
    for f in files:
        originale = str(getattr(f, "name", "") or "").strip()
        nome = _safe_attachment_filename(originale)
        if not nome:
            errori.append(f"{originale or 'file'}: nome non valido")
            continue
        if Path(nome).suffix.lower() not in ESITI_ALLOWED_EXTENSIONS:
            errori.append(f"{originale}: formato non supportato")
            continue
        size = int(getattr(f, "size", 0) or 0)
        if size <= 0:
            errori.append(f"{originale}: file vuoto")
            continue
        if size > ALLEGATI_MAX_FILE_SIZE:
            errori.append(f"{originale}: supera {DOCUMENT_MAX_MB} MB")
            continue
        file_id = f"{uuid4().hex}__{nome}"
        try:
            with (folder / file_id).open("wb") as dest:
                for chunk in f.chunks():
                    dest.write(chunk)
        except OSError as exc:
            logger.error("[anomalie] esito: scrittura allegato fallita id=%s file=%s: %s", local_id, nome, exc)
            errori.append(f"{originale}: scrittura fallita ({exc})")
            continue
        salvati.append(file_id)
    if salvati:
        _mark_attachment_pending(local_id, salvati)
    return salvati, errori


def _serializza_esito(e) -> dict:
    return {
        "id": e.pk,
        "tipo": e.tipo,
        "tipo_label": e.get_tipo_display(),
        "azione": e.azione,
        "testo": e.testo,
        "riverificato": e.riverificato,
        "chiusa": e.chiusa,
        "utente": e.utente_display or "—",
        "data": e.created_at.isoformat() if e.created_at else "",
        "allegati": [{"file_id": f, "name": _attachment_display_name(f)} for f in (e.allegati or [])],
    }


def _tempi_payload(local_id: int, created) -> dict:
    from anomalie.quality_models import AnomaliaSchedaQualita
    from anomalie.tempi_service import (
        METRICHE, etichetta_durata, etichetta_orario, notifiche_il, soglie, tempi_anomalia,
    )

    scheda = AnomaliaSchedaQualita.objects.filter(anomalia_id=local_id).first()
    tempi = tempi_anomalia(creata_il=created, scheda=scheda, notificata_il=notifiche_il([local_id]).get(local_id))
    out = []
    for chiave, label in METRICHE:
        t = tempi.get(chiave)
        if t:
            out.append({"chiave": chiave, "label": label, "giorni": t["giorni"], "ore": t.get("ore"),
                        "in_corso": t["in_corso"], "testo": etichetta_durata(t["giorni"])})
    return {"tempi": out, "soglie": soglie(), "scheda": scheda, "unita": etichetta_orario()}


def _iso(valore) -> str:
    if not valore:
        return ""
    if isinstance(valore, str):
        return valore
    if dj_tz.is_naive(valore):
        valore = dj_tz.make_aware(valore, timezone.utc)
    return valore.isoformat()


def _percorso_anomalia(row: dict, scheda, esiti_azione) -> list[dict]:
    """Passi del percorso dell'anomalia con la loro data: segnalata, decisa, cliente
    (solo se coinvolto), azione effettuata (solo con «Azione di recupero» o se c'e'),
    chiusa. Il primo passo senza data e' quello in corso."""
    from anomalie.tempi_service import AVANZAMENTO_RECUPERO

    primo = (scheda.primo_avanzamento if scheda else "").strip()
    avanz = str(row.get("avanzamento") or "").strip()
    decisione = avanz if avanz and avanz.lower() != "in attesa" else primo
    passi = [
        {"chiave": "segnalata", "label": "Segnalata", "data": _iso(row.get("created_datetime")), "dettaglio": ""},
        {"chiave": "decisa", "label": "Decisa", "data": _iso(scheda.prima_decisione_il if scheda else None),
         "dettaglio": decisione if scheda and scheda.prima_decisione_il else ""},
    ]
    if scheda and scheda.attesa_cliente_dal:
        passi.append({"chiave": "cliente", "label": "Risposta del cliente", "data": _iso(scheda.risposta_cliente_il),
                      "dettaglio": "chiesta il " + dj_tz.localtime(scheda.attesa_cliente_dal).strftime("%d/%m")})
    recupero = AVANZAMENTO_RECUPERO.lower() in (primo.lower(), avanz.lower())
    if recupero or (scheda and scheda.azione_effettuata_il):
        ultima = esiti_azione[-1] if esiti_azione else None
        passi.append({"chiave": "azione", "label": "Azione effettuata",
                      "data": _iso(scheda.azione_effettuata_il if scheda else None),
                      "dettaglio": (ultima.azione + (" · riverificato" if ultima.riverificato else "")) if ultima else ""})
    chiusa = bool(row.get("chiudere"))
    passi.append({"chiave": "chiusa", "label": "Chiusa",
                  "data": _iso(scheda.chiusa_il if scheda and scheda.chiusa_il else None) if chiusa else "",
                  "dettaglio": ""})
    in_corso = False
    for p in passi:
        if p["data"] or (p["chiave"] == "chiusa" and chiusa):
            p["stato"] = "fatto"
        elif not in_corso:
            p["stato"], in_corso = "attuale", True
        else:
            p["stato"] = "da_fare"
    return passi


@login_required
def api_decisioni_coda(request):
    """GET: decisioni dell'OP in attesa del riepilogo; POST {op_id}: le invia subito."""
    from anomalie.mail_action_service import decisioni_in_coda, flush_pending_update_notifications

    if request.method == "POST":
        try:
            data = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            data = {}
        op_id = _safe_text(data.get("op_id"), 100)
    else:
        op_id = _safe_text(request.GET.get("op_id"), 100)
    if not op_id:
        return _json_error("op_id obbligatorio", status=400)
    if not _can_edit_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato", status=403)
    if request.method == "POST":
        coda = decisioni_in_coda(op_id)
        if not coda:
            return JsonResponse({"success": True, "inviate": 0, "coda": None})
        esito = flush_pending_update_notifications(op_id=op_id)
        try:
            log_action(request, "anomalie_riepilogo_inviato_subito", "anomalie", {"op_id": op_id, "decisioni": coda["n"]})
        except Exception:
            logger.exception("api_decisioni_coda: registro attività non scritto")
        rimaste = decisioni_in_coda(op_id)
        if rimaste:
            return _json_error("Invio non riuscito: il sistema riprova da solo fra poco.", status=502)
        return JsonResponse({"success": True, "inviate": coda["n"], "mail": bool(esito.get("sent")), "coda": None})
    coda = decisioni_in_coda(op_id)
    return JsonResponse({
        "success": True,
        "coda": {"n": coda["n"], "partenza": coda["partenza"].isoformat()} if coda else None,
    })


@login_required
def api_anomalie_esiti(request):
    """Tempi ed esiti (risposta del cliente, azione effettuata) di un'anomalia."""
    from anomalie.quality_models import AnomaliaEsito
    from anomalie.tempi_service import AVANZAMENTO_RECUPERO, AVANZAMENTO_RISPOSTA_CLIENTE

    local_id_raw = str(request.GET.get("local_id") or "").strip()
    if not local_id_raw.isdigit():
        return _json_error("local_id non valido", status=400)
    local_id = int(local_id_raw)
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile", status=500)
    cols = legacy_table_columns("anomalie") or set()
    select = ", ".join(c for c in ("id", "ex_op_nominativo", "chiudere", "avanzamento", "segnalare_cliente",
                                   "created_datetime") if c in cols)
    rows = _fetch_all_dict(f"SELECT TOP 1 {select} FROM anomalie WHERE id = %s", [local_id])
    if not rows:
        return _json_error("Anomalia non trovata", status=404)
    row = rows[0]
    op_id = str(row.get("ex_op_nominativo") or "").strip()
    if not _can_view_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato", status=403)
    tempi = _tempi_payload(local_id, row.get("created_datetime"))
    scheda = tempi.pop("scheda")
    esiti_azione = list(AnomaliaEsito.objects.filter(anomalia_id=local_id, tipo=AnomaliaEsito.Tipo.AZIONE))
    primo = (scheda.primo_avanzamento if scheda else "").strip()
    avanz = str(row.get("avanzamento") or "").strip()
    return JsonResponse({
        "success": True,
        "local_id": local_id,
        **tempi,
        "esiti": [_serializza_esito(e) for e in AnomaliaEsito.objects.filter(anomalia_id=local_id)],
        "can_registrare": _can_riaprire_anomalia(request, local_id, op_id),
        "chiusa": bool(row.get("chiudere")),
        "in_attesa_cliente": avanz.lower() == AVANZAMENTO_RISPOSTA_CLIENTE.lower(),
        "segnalata_cliente": bool(row.get("segnalare_cliente")),
        "recupero": primo.lower() == AVANZAMENTO_RECUPERO.lower() or avanz.lower() == AVANZAMENTO_RECUPERO.lower(),
        "serve_azione": bool(scheda and primo.lower() == AVANZAMENTO_RECUPERO.lower() and not scheda.azione_effettuata_il),
        "azione_registrata": bool(scheda and scheda.azione_effettuata_il),
        "percorso": _percorso_anomalia(row, scheda, esiti_azione),
    })


@login_required
@require_POST
def api_anomalie_esito(request):
    """Registra la risposta del cliente o l'azione effettuata, con gli allegati.

    Azione effettuata con «Chiudi l'anomalia»: la chiude; dopo una rilavorazione o
    riparazione serve anche «Pezzo riverificato conforme» (EN 9100 §8.7).
    """
    from anomalie.quality_models import AnomaliaEsito, AnomaliaSchedaQualita

    local_id_raw = str(request.POST.get("local_id") or "").strip()
    if not local_id_raw.isdigit():
        return _json_error("local_id non valido", status=400)
    local_id = int(local_id_raw)
    tipo = str(request.POST.get("tipo") or "").strip().upper()
    if tipo not in AnomaliaEsito.Tipo.values:
        return _json_error("Tipo non valido", status=400)
    testo = _safe_text(request.POST.get("testo"), 4000) or ""
    azione = _safe_text(request.POST.get("azione"), 100) or ""
    riverificato = str(request.POST.get("riverificato") or "").lower() in ("1", "true", "on")
    chiudi = str(request.POST.get("chiudi") or "").lower() in ("1", "true", "on")
    files = request.FILES.getlist("files")
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile", status=500)
    rows = _fetch_all_dict("SELECT TOP 1 id, ex_op_nominativo, chiudere FROM anomalie WHERE id = %s", [local_id])
    if not rows:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(rows[0].get("ex_op_nominativo") or "").strip()
    if not _can_riaprire_anomalia(request, local_id, op_id):
        return _json_error("Permesso negato: registra l'esito solo chi è incaricato dell'anomalia", status=403)
    gia_chiusa = bool(rows[0].get("chiudere"))
    if gia_chiusa:
        return _json_error("L'anomalia è chiusa: riaprila prima di registrare un esito", status=400)
    risposte_tipi = (AnomaliaEsito.Tipo.RISPOSTA_CLIENTE, AnomaliaEsito.Tipo.RISPOSTA_TERZISTA)
    if tipo in risposte_tipi:
        if not testo and not files:
            return _json_error("Scrivi la risposta o allega la mail.", status=400)
        azione, riverificato, chiudi = "", False, False
    else:
        if not azione:
            return _json_error("Scegli l'azione effettuata.", status=400)
        if chiudi and _azione_chiede_riverifica(azione) and not riverificato:
            return _json_error("Dopo una rilavorazione o riparazione la chiusura chiede «Pezzo riverificato "
                               "conforme».", status=400)

    salvati, errori = _salva_file_esito(local_id, files)
    if files and not salvati:
        return _json_error("Allegati non salvati: " + " · ".join(errori), status=400)

    identity = _current_user_identity(request)
    nome_utente = identity.get("name") or request.user.get_username()
    esito = AnomaliaEsito.objects.create(
        anomalia_id=local_id, tipo=tipo, azione=azione, testo=testo, riverificato=riverificato,
        chiusa=chiudi, allegati=salvati, utente=request.user, utente_display=nome_utente[:200],
    )
    from anomalie.qualita_service import get_or_create_scheda
    scheda, _ = get_or_create_scheda(local_id)
    if scheda is not None and tipo != AnomaliaEsito.Tipo.RISPOSTA_TERZISTA:
        campo = "risposta_cliente_il" if tipo == AnomaliaEsito.Tipo.RISPOSTA_CLIENTE else "azione_effettuata_il"
        if tipo == AnomaliaEsito.Tipo.AZIONE or getattr(scheda, campo) is None:
            AnomaliaSchedaQualita.objects.filter(pk=scheda.pk).update(**{campo: esito.created_at})

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if chiudi:
        cols = legacy_table_columns("anomalie")
        sets = ["chiudere = 1"]
        params: list = []
        if "modified_datetime" in cols:
            sets.append("modified_datetime = SYSUTCDATETIME()")
        if "modified_by_user_id" in cols and legacy_user:
            sets.append("modified_by_user_id = %s")
            params.append(legacy_user.id)
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute(f"UPDATE anomalie SET {', '.join(sets)} WHERE id = %s", params + [local_id])
        except DatabaseError as exc:
            return _json_error(f"Esito registrato ma chiusura non riuscita: {exc}", status=500)
        from anomalie.chiusura_service import dopo_chiusura

        dopo_chiusura(local_id, chi=nome_utente)

    try:
        log_action(request, "anomalia_esito", "anomalie",
                   {"local_id": local_id, "op_id": op_id, "tipo": tipo, "azione": azione, "chiusa": chiudi,
                    "allegati": len(salvati)})
    except Exception:
        logger.exception("api_anomalie_esito: registro attività non scritto")
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action
        log_anomalia_portal_action(
            anomalia_id=local_id,
            op_id=op_id,
            action={AnomaliaEsito.Tipo.RISPOSTA_CLIENTE: "risposta_cliente",
                    AnomaliaEsito.Tipo.RISPOSTA_TERZISTA: "risposta_terzista"}.get(tipo, "azione"),
            user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=nome_utente,
            previous_status="",
            new_status="Chiusa" if chiudi else (azione or ""),
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
        )
    except Exception:
        logger.warning("api_anomalie_esito: timeline log fallita id=%s", local_id, exc_info=True)
    # L'azione effettuata (e la chiusura) entra nel riepilogo delle modifiche dell'OP.
    if tipo == AnomaliaEsito.Tipo.AZIONE:
        try:
            from anomalie.mail_action_service import register_pending_update

            riga = (_fetch_all_dict("SELECT TOP 1 seriale, descrizione, avanzamento, note_capocommessa, aprire_rdc, "
                                    "segnalare_cliente FROM anomalie WHERE id = %s", [local_id]) or [{}])[0]
            register_pending_update(op_id=op_id, op_nominativo=op_id, modified_by=nome_utente, update_row={
                "id": local_id, "seriale": str(riga.get("seriale") or ""),
                "avanzamento": str(riga.get("avanzamento") or ""), "descrizione": str(riga.get("descrizione") or ""),
                "note": str(riga.get("note_capocommessa") or ""), "dove_pezzi": _dove_pezzi_di(local_id),
                "aprire_rdc": bool(riga.get("aprire_rdc")), "segnalare": bool(riga.get("segnalare_cliente")),
                "chiudere": bool(chiudi),
                "azione_effettuata": azione + (f" — {testo[:200]}" if testo else "")
                                     + (" · pezzo riverificato conforme" if riverificato else ""),
                "modified_by": nome_utente, "modified_by_legacy_id": int(legacy_user.id) if legacy_user else None,
            })
        except Exception:
            logger.warning("api_anomalie_esito: riepilogo non accodato id=%s", local_id, exc_info=True)
    try:
        from anomalie.qualita_service import sync_da_anomalia
        with transaction.atomic():
            sync_da_anomalia(local_id)
    except Exception:
        logger.warning("api_anomalie_esito: scheda qualita' non aggiornata id=%s", local_id, exc_info=True)
    return JsonResponse({"success": True, "esito": _serializza_esito(esito), "chiusa": chiudi, "errors": errori})


def _insert_anomalia_return_id(cursor, quoted_cols: str, placeholders: str, params: list) -> int | None:
    """INSERT nella tabella legacy ``anomalie`` restituendo l'id della nuova riga.

    Su SQL Server l'id va letto NELLO STESSO batch dell'INSERT: con pyodbc un
    ``SELECT SCOPE_IDENTITY()`` eseguito con una chiamata successiva gira in un
    altro scope e restituisce sempre NULL (cosi' il salvataggio non riportava mai
    l'id delle anomalie nuove). ``OUTPUT INSERTED`` diretto non e' ammesso sulle
    tabelle con trigger (errore 334), ``OUTPUT ... INTO`` una variabile tabella si'.
    La colonna ha un alias riconoscibile perche' i trigger possono aggiungere
    altri result set prima di quello dell'id.
    """
    if connections["default"].vendor == "sqlite":
        cursor.execute(f"INSERT INTO anomalie ({quoted_cols}) VALUES ({placeholders})", params)
        return int(cursor.lastrowid) if getattr(cursor, "lastrowid", None) else None
    cursor.execute(
        "SET NOCOUNT ON; DECLARE @nuove_anomalie TABLE (id INT); "
        f"INSERT INTO anomalie ({quoted_cols}) OUTPUT INSERTED.id INTO @nuove_anomalie VALUES ({placeholders}); "
        "SELECT TOP 1 id AS nuova_anomalia_id FROM @nuove_anomalie;",
        params,
    )
    while True:
        description = getattr(cursor, "description", None)
        if description and str(description[0][0]).lower() == "nuova_anomalia_id":
            row = cursor.fetchone()
            return int(row[0]) if row and row[0] is not None else None
        try:
            if not cursor.nextset():
                return None
        except Exception:
            return None


# Campi con cui il capocommessa decide sull'anomalia: chi l'ha aperta non li cambia.
_CAMPI_DECISIONE = ("note_capocommessa", "segnalare_cliente", "aprire_rdc", "chiudere")


def _decisione_su_propria_anomalia(local_pk_id, cols, writable: dict, legacy_user, *, request=None, op_id: str = "") -> str:
    """Messaggio d'errore se l'autore dell'anomalia prova a deciderla, altrimenti "".

    Separazione dei compiti (EN 9100 §8.7): chi rileva la non conformità non ne
    decide la disposizione. Vale con il sistema dei ruoli acceso, come nei DPI e
    nelle assenze; le altre modifiche (descrizione, seriale, avanzamento) restano.
    Eccezione: il capocommessa (o CAR) dell'OP decide anche le anomalie che ha
    aperto lui, perché la disposizione spetta comunque a lui; resta tracciato
    nell'audit come «decisa da chi l'ha aperta».
    """
    from core.permessi import sistema_ruoli_attivo

    campi = [c for c in _CAMPI_DECISIONE if c in writable and c in cols]
    if not campi or legacy_user is None or "created_by_user_id" not in cols or not sistema_ruoli_attivo():
        return ""
    try:
        with connections["default"].cursor() as cur:
            cur.execute(
                f"SELECT created_by_user_id, {', '.join(_quote_identifier(c) for c in campi)} FROM anomalie WHERE id = %s",
                [local_pk_id],
            )
            riga = cur.fetchone()
    except DatabaseError:
        logger.warning("api_salva: lettura autore fallita id=%s", local_pk_id, exc_info=True)
        return ""
    if not riga or riga[0] is None or int(riga[0]) != int(legacy_user.id):
        return ""

    def norma(campo, valore):
        if campo == "note_capocommessa":
            return str(valore or "").strip()
        return int(bool(valore))

    cambiati = [c for c, prima in zip(campi, riga[1:]) if norma(c, prima) != norma(c, writable.get(c))]
    if not cambiati:
        return ""
    if request is not None and op_id:
        capocommessa, incaricato, _creatori = _dati_op_per_permessi(op_id)
        ruoli = _op_role_codes_da_persone(request, capocommessa, incaricato)
        if ruoli:
            log_action(request, "anomalia_decisa_da_autore", "anomalie", {
                "local_id": local_pk_id, "op_id": op_id, "campi": cambiati,
                "ruolo_su_op": sorted(str(r) for r in ruoli),
            })
            return ""
    return ("Hai aperto tu questa anomalia: la decisione (note del capocommessa, segnalazione al cliente, "
            "RDC, chiusura) la prende il capocommessa dell'OP o un'altra persona.")


def _nota_con_stato_in_attesa(note, avanzamento) -> bool:
    """Una risposta scritta nelle note non può lasciare l'anomalia «In attesa»."""
    from anomalie.controllo_service import _STATI_LIBERI

    return bool(str(note or "").strip()) and str(avanzamento or "").strip().lower() in _STATI_LIBERI


MSG_NOTA_STATO_IN_ATTESA = (
    "Hai scritto una nota: scegli anche lo stato di avanzamento, "
    "l'anomalia non può restare «In attesa»."
)

# Risposta del referente RDC: rimanda l'anomalia al capocommessa, spunte comprese.
AVANZAMENTO_INFO_RICHIESTE = "In attesa di ulteriori informazioni"
_SQL_INFO = AVANZAMENTO_INFO_RICHIESTE.lower()  # costante, mai input: sicuro nelle query
_STATI_CHIUSURA = {"accetto lo stato", "apertura ore/ripi"}
# Stati di Configurazione che chiudono anche con un testo dopo (es. «Accettato con
# riserva (necessario ripetere controlli successivi)»).
_PREFISSI_CHIUSURA = ("accettato con riserva",)
MSG_RISPOSTA_SENZA_STATO = ("Hai scritto la risposta: scegli lo stato definitivo "
                            "(oppure spunta «Chiudi»).")


def stato_di_chiusura(avanzamento) -> bool:
    """Lo stato chiude da solo l'anomalia (senza spunte, se il capocommessa può chiudere)."""
    from anomalie.segnalato_service import stato_canonico

    av = stato_canonico(avanzamento)
    return av in _STATI_CHIUSURA or av.startswith(_PREFISSI_CHIUSURA)


def chiusura_automatica(aprire_rdc, numero_rdc, segnalare, segnalato_fatto, avanzamento,
                        terzista: bool = False, segnalato_terzista: bool = False, *,
                        cc_chiude: bool = True, chiarimenti: bool = False, attesa_risposta: bool = False,
                        risposta_registrata: bool = False) -> bool:
    """Regola unica della chiusura automatica (pagina, link mail, decisione qualità).

    - richiesta di chiarimenti aperta o «In attesa di ulteriori informazioni»: aperta;
    - «Segnalare al cliente» / «Segnala a terzista» non ancora «Segnalato»: aperta;
    - «Segnalato» e risposta non ancora registrata (``attesa_risposta``, anche con il
      numero RDC): aperta. Si chiude da «Registra risposta» o con «Chiudi» (a mano);
    - risposta registrata (``risposta_registrata``): tornano le regole di sempre, cioè
      con «Aprire RDC» serve il numero RDC, altrimenti uno stato di chiusura;
    - con «Aprire RDC» senza segnalazioni: si chiude quando c'è il numero RDC;
    - senza spunte: uno stato di chiusura («Accetto lo stato», «Apertura ORE/RIPI»,
      «Accettato con riserva…»), se in Configurazione il capocommessa può chiudere.
    Le varianti di Configurazione contano come lo stato che intendono
    (``segnalato_service.stato_canonico``). «Chiudi» (a mano) non passa da qui.
    """
    from anomalie.segnalato_service import stato_canonico

    av = stato_canonico(avanzamento)
    if chiarimenti or av == _SQL_INFO:
        return False
    if segnalare and not segnalato_fatto:
        return False
    if terzista and not segnalato_terzista:
        return False
    if attesa_risposta or av in STATI_RISPOSTA:
        return False
    if aprire_rdc:
        return bool(str(numero_rdc or "").strip())
    if (segnalare or terzista) and not risposta_registrata:
        return True
    return cc_chiude and stato_di_chiusura(av)


_CAMPI_REGISTRO_EXTRA = ("descrizione", "seriale", "aprire_rdc", "segnalare_cliente", "pezzo_recuperato")
# Campi della riga legacy riportati nel registro attività, con il nome che vede l'utente.
_CAMPI_REGISTRO = (
    ("seriale", "S/N"), ("descrizione", "Testo"), ("avanzamento", "Avanzamento"),
    ("note_capocommessa", "Note"), ("aprire_rdc", "Aprire RDC"), ("numero_rdc", "N° RDC"),
    ("segnalare_cliente", "Segnalare al cliente"), ("pezzo_recuperato", "Pezzi precedenti al benestare"),
    ("chiudere", "Chiusa"),
)
_CAMPI_SI_NO = {"aprire_rdc", "segnalare_cliente", "pezzo_recuperato", "chiudere"}


def _valore_registro(campo, valore) -> str:
    if campo in _CAMPI_SI_NO:
        return "sì" if valore and str(valore) not in ("0", "False") else "no"
    testo = str(valore or "").strip()
    return testo[:300]


def modifiche_registro(prima: dict, dopo: dict, *, nuova: bool = False) -> list:
    """``[[campo leggibile, prima, dopo], ...]`` dei campi cambiati (per una nuova
    anomalia solo quelli compilati, con «prima» vuoto)."""
    out = []
    for campo, nome in _CAMPI_REGISTRO:
        if campo not in dopo:
            continue
        nuovo = _valore_registro(campo, dopo.get(campo))
        if nuova:
            if nuovo and nuovo != "no":
                out.append([nome, "", nuovo])
            continue
        vecchio = _valore_registro(campo, prima.get(campo))
        if vecchio != nuovo:
            out.append([nome, vecchio, nuovo])
    return out


def _registra_segnalati_e_risposte(request, local_id, op_id, legacy_user, segnalati, gia_segnalati, risposte,
                                   entro: dict | None = None) -> None:
    """«Segnalato al cliente/terzista» e risposte del destinatario salvati con la decisione."""
    from anomalie import segnalato_service as segn
    from anomalie.mail_action_service import log_anomalia_portal_action

    identity = _current_user_identity(request)
    chi_utente = _safe_text(identity.get("name") or request.user.get_full_name() or request.user.username, 200) or ""
    comuni = {
        "anomalia_id": local_id, "op_id": op_id, "user": request.user, "user_display": chi_utente,
        "legacy_user_id": int(legacy_user.id) if legacy_user else None,
        "ip_address": _client_ip(request), "user_agent": request.META.get("HTTP_USER_AGENT", ""),
    }
    for chi in segn.DESTINATARI:
        try:
            if segnalati[chi] != gia_segnalati[chi] and segn.registra_segnalato(local_id, chi, segnalati[chi], chi_utente,
                                                                                ruolo="cc"):
                nota = (f"Segnalato {SEGNALATO_A[chi]}" if segnalati[chi]
                        else f"Tolta la spunta «Segnalato {SEGNALATO_A[chi]}»")
                log_anomalia_portal_action(action="segnalato", note=nota, **comuni)
            if risposte.get(chi) and segn.registra_risposta(local_id, chi, risposte[chi], user=request.user,
                                                            utente_display=chi_utente):
                log_anomalia_portal_action(action=f"risposta_{chi}", note=risposte[chi][:500], **comuni)
            # Entro quando ci si aspetta la risposta (la indica chi segnala).
            if entro is not None and f"risposta_{chi}_entro" in entro and segnalati[chi]:
                from anomalie import flusso

                flusso.imposta_attesa_entro(local_id, chi, flusso.data_da_testo(entro[f"risposta_{chi}_entro"]))
        except Exception:
            logger.warning("api_salva: segnalato/risposta %s non registrati id=%s", chi, local_id, exc_info=True)


def _serve_azione_per_chiudere(anomalia_id: int, nuovo_avanzamento: str | None = None) -> bool:
    try:
        from anomalie.tempi_service import serve_azione_per_chiudere
        return serve_azione_per_chiudere(anomalia_id, nuovo_avanzamento)
    except Exception:
        logger.warning("tempi: verifica azione effettuata fallita id=%s", anomalia_id, exc_info=True)
        return False


def _salva_riga_anomalia(request, data: dict, *, notifica_debounce: bool = True, da_controllo: bool = False) -> dict:
    """Inserisce o aggiorna UNA riga della tabella legacy ``anomalie``.

    Percorso unico per il portale (``api_salva``) e per l'inserimento a blocchi
    (``controllo_views``): permessi per OP, audit, timeline e notifiche restano
    gli stessi. ``notifica_debounce=False`` lascia fuori la riga dalla coda della
    mail di riepilogo, quando la mail la gestisce il controllo.
    ``da_controllo=True``: righe del controllo dell'operatore (nuove o non ancora
    decise), ammesse con il permesso di aprire segnalazioni.

    Ritorna ``{"success", "error", "status", "local_id", "item_id", "created"}``.
    """
    item_id = _safe_text(data.get("item_id"), 100)
    op_id = _safe_text(data.get("op_id"), 100)
    if not op_id:
        return {"success": False, "error": "op_id obbligatorio", "status": 400}
    puo_modificare = _can_edit_anomalie_for_op(request, op_id)
    if da_controllo or not item_id:
        if not puo_modificare and not _can_create_anomalie_for_op(request, op_id):
            return {"success": False, "error": "Permesso negato: non autorizzato ad aprire segnalazioni su questo OP", "status": 403}
    elif not puo_modificare:
        return {"success": False, "error": "Permesso negato: non autorizzato a modificare questo OP", "status": 403}
    if not puo_modificare:
        # Chi apre soltanto la segnalazione non ne decide la disposizione.
        data = {**data, "note": "", "aprire_rdc": False, "numero_rdc": "", "segnalare": False, "chiudere": False,
                "avanzamento": "In attesa"}
    # Con RDC, cliente o terzista da segnalare la nota può restare «In attesa»:
    # l'anomalia aspetta la segnalazione, non una decisione.
    # «Chiudi» a mano non vale come decisione: con una nota serve lo stato anche lì.
    in_attesa_di_segnalazione = any(_as_bool_int(data.get(k)) for k in ("aprire_rdc", "segnalare", "segnala_terzista"))
    chiudi_manuale = bool(_as_bool_int(data.get("chiudi_manuale"))) and puo_modificare
    if (not da_controllo and (chiudi_manuale or not in_attesa_di_segnalazione)
            and _nota_con_stato_in_attesa(data.get("note"), data.get("avanzamento"))):
        return {"success": False, "error": MSG_NOTA_STATO_IN_ATTESA, "status": 400}
    risposte = {chi: _safe_text(data.get(f"risposta_{chi}"), 4000) or "" for chi in ("cliente", "terzista")}
    if (puo_modificare and any(risposte.values()) and not chiudi_manuale
            and str(data.get("avanzamento") or "").strip().lower() in STATI_RISPOSTA):
        return {"success": False, "error": MSG_RISPOSTA_SENZA_STATO, "status": 400}

    cols = legacy_table_columns("anomalie")
    if not cols:
        return {"success": False, "error": "Schema tabella anomalie non rilevato", "status": 500}

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)

    segnalare_val = _as_bool_int(data.get("segnalare"))
    chiudere_val = _as_bool_int(data.get("chiudere"))

    payload_map = {
        "ex_op_nominativo": op_id,
        "op_lookup_id": _resolve_op_lookup_id(data.get("op_item_id"), op_id),
        "seriale": _safe_text(data.get("sn"), 200),
        "descrizione": _safe_text(data.get("desc")),
        "note_capocommessa": _safe_text(data.get("note")),
        "pezzo_recuperato": _as_bool_int(data.get("pezzi_prec")),
        "aprire_rdc": _as_bool_int(data.get("aprire_rdc")),
        "numero_rdc": _safe_text(data.get("numero_rdc"), 100),
        "segnalare_cliente": segnalare_val,
        "chiudere": chiudere_val,
        "avanzamento": _canonicalize_avanzamento(_safe_text(data.get("avanzamento"), 100)),
    }

    # Chiave OP canonica: se non si risolve l'op_lookup_id dal titolo (refuso o OP
    # non presente in ordini_produzione) lo si segnala — il record resterebbe
    # agganciabile solo per titolo (fallback fragile). Riconciliabile a posteriori
    # con `manage.py reconcile_anomalie_op_lookup`.
    if payload_map.get("op_lookup_id") is None and op_id:
        logger.info(
            "anomalie api_salva: op_lookup_id non risolto per OP %r (titolo assente da ordini_produzione)",
            op_id,
        )

    writable = {k: v for k, v in payload_map.items() if k in cols}
    insert_writable = dict(writable)
    update_writable = dict(writable)
    if "modified_datetime" in cols:
        insert_writable["modified_datetime"] = ("__sql__", "SYSUTCDATETIME()")
        update_writable["modified_datetime"] = ("__sql__", "SYSUTCDATETIME()")
    if "created_datetime" in cols:
        insert_writable.setdefault("created_datetime", ("__sql__", "SYSUTCDATETIME()"))
    if "created_by_user_id" in cols and legacy_user:
        insert_writable.setdefault("created_by_user_id", legacy_user.id)
    # AU-GAP1: traccia CHI modifica l'anomalia, cosi' il trigger SQL puo' proiettare
    # modified_by_user_id nel payload automazioni e le regole possono filtrare per ruolo
    # (il ruolo CC/CAR viene poi risolto a runtime da _enrich_anomalie_payload).
    if "modified_by_user_id" in cols and legacy_user:
        insert_writable["modified_by_user_id"] = legacy_user.id
        update_writable["modified_by_user_id"] = legacy_user.id

    where_clause = None
    where_params: list = []
    local_pk_id = None

    # La chiave d'identita' e' sempre la PK locale `id`. `item_id` arriva come
    # "local:<id>"; per retro-compatibilita' si accetta anche un id numerico
    # nudo (vecchi link). `sharepoint_item_id` non e' piu' usata come chiave.
    if item_id and "id" in cols:
        raw = item_id.split(":", 1)[1] if item_id.lower().startswith("local:") else item_id
        try:
            local_pk_id = int(raw)
            where_clause = "id = %s"
            where_params = [local_pk_id]
        except ValueError:
            pass

    # Stato precedente (solo per UPDATE), per la timeline AnomaliaActionLog.
    previous_status = ""
    prev_chiuso = False
    prev_av = ""
    prev_note = ""
    prev_numero_rdc = ""
    prev_valori: dict = {}
    if where_clause == "id = %s" and local_pk_id is not None:
        try:
            with connections["default"].cursor() as pre_cur:
                pre_cur.execute(
                    "SELECT avanzamento, chiudere, {nota}, {num}, {extra} FROM anomalie WHERE id = %s".format(
                        nota="note_capocommessa" if "note_capocommessa" in cols else "NULL",
                        num="numero_rdc" if "numero_rdc" in cols else "NULL",
                        extra=", ".join(c if c in cols else "NULL" for c in _CAMPI_REGISTRO_EXTRA)),
                    [local_pk_id],
                )
                pre_row = pre_cur.fetchone()
            if pre_row is not None:
                prev_av = str(pre_row[0] or "").strip()
                prev_chiuso = bool(pre_row[1])
                prev_note = str(pre_row[2] or "")
                prev_numero_rdc = str(pre_row[3] or "")
                prev_valori = {"avanzamento": prev_av, "chiudere": prev_chiuso, "note_capocommessa": prev_note,
                               "numero_rdc": prev_numero_rdc,
                               **{c: pre_row[4 + i] for i, c in enumerate(_CAMPI_REGISTRO_EXTRA)}}
                previous_status = "Chiusa" if prev_chiuso else (prev_av or "In attesa")
                # Prima decisione «Azione di recupero»: si chiude solo con l'azione
                # effettuata (o aprendo un RDC, che porta la decisione al cliente).
                # Con segnalazioni la chiusura è automatica: lì resta aperta senza errore.
                if (not prev_chiuso and (chiudere_val or chiudi_manuale) and not _as_bool_int(data.get("aprire_rdc"))
                        and (chiudi_manuale or not (segnalare_val or _as_bool_int(data.get("segnala_terzista"))))
                        and _serve_azione_per_chiudere(local_pk_id, payload_map.get("avanzamento"))):
                    from anomalie.tempi_service import MSG_SERVE_AZIONE
                    return {"success": False, "error": MSG_SERVE_AZIONE, "status": 400}
        except DatabaseError:
            logger.warning("api_salva: lettura stato precedente fallita id=%s", local_pk_id, exc_info=True)
        errore = _decisione_su_propria_anomalia(local_pk_id, cols, writable, legacy_user, request=request, op_id=op_id)
        if errore:
            return {"success": False, "error": errore, "status": 403}

    # «Segnalato al cliente/terzista» della decisione: dal payload se c'è (pagina e
    # mail nuove), altrimenti quello già registrato sulla scheda.
    from anomalie import segnalato_service as segn

    gia_segnalati = segn.stato_segnalati(local_pk_id)
    terzista_val = (bool(_as_bool_int(data.get("segnala_terzista"))) if "segnala_terzista" in data
                    else gia_segnalati["segnala_terzista"])
    richiesti = {"cliente": bool(segnalare_val), "terzista": terzista_val}
    segnalati = {"cliente": gia_segnalati["cliente"], "terzista": gia_segnalati["terzista"]}
    if puo_modificare:
        for chi in segn.DESTINATARI:
            if f"segnalato_{chi}" in data and richiesti[chi]:
                segnalati[chi] = bool(_as_bool_int(data.get(f"segnalato_{chi}")))
    # Il numero RDC lo scrive la qualità: un salvataggio che non lo manda non lo tocca.
    if "numero_rdc" not in data:
        payload_map["numero_rdc"] = prev_numero_rdc
        for d in (writable, insert_writable, update_writable):
            d.pop("numero_rdc", None)
    # In attesa di risposta la nota già mandata resta com'era (bundle vecchi compresi).
    if segn.nota_congelata(prev_av, prev_note):
        payload_map["note_capocommessa"] = prev_note
    for d in (writable, insert_writable, update_writable):
        for k in ("avanzamento", "note_capocommessa"):
            if k in d:
                d[k] = payload_map[k]
    # Chiusura decisa dal server con la regola unica (anche per pagine vecchie):
    # «Chiudi» a mano solo se in Configurazione il capocommessa può chiudere; con
    # «Azione di recupero» senza azione effettuata non si chiude da sola. Una già
    # chiusa non si riapre da qui.
    if puo_modificare and not da_controllo and not prev_chiuso:
        from anomalie.decisione_qualita import cc_puo_chiudere, info_per_anomalie

        cc_chiude = cc_puo_chiudere()
        chiudi_manuale = chiudi_manuale and cc_chiude
        info_q = info_per_anomalie([local_pk_id]).get(local_pk_id, {}) if local_pk_id else {}
        from anomalie import flusso

        appena_risposto = [chi for chi in ("cliente", "terzista") if risposte.get(chi)]
        regola = chiusura_automatica(
            payload_map["aprire_rdc"], payload_map["numero_rdc"], segnalare_val, segnalati["cliente"],
            payload_map["avanzamento"], terzista_val, segnalati["terzista"],
            cc_chiude=cc_chiude, chiarimenti=bool(info_q.get("richiesta_aperta")),
            attesa_risposta=flusso.in_attesa_risposta(richiesti, segnalati, info_q, appena_risposto=appena_risposto),
            risposta_registrata=bool(appena_risposto or info_q.get("risposta_cliente")
                                     or info_q.get("risposta_terzista")),
        )
        # Un compito aperto tiene aperta l'anomalia: la chiude chi l'ha affidato.
        if regola and info_q.get("compiti_aperti"):
            regola = False
        # Segnalato e stato ancora libero: l'anomalia dichiara che aspetta la risposta.
        if (not chiudi_manuale and not regola
                and str(payload_map["avanzamento"] or "").strip().lower() in ("", "in attesa")):
            for chi in segn.DESTINATARI:
                if (richiesti[chi] and segnalati[chi] and not info_q.get(f"risposta_{chi}")
                        and chi not in appena_risposto):
                    payload_map["avanzamento"] = segn.AVANZAMENTO_RISPOSTA[chi]
                    for d in (writable, insert_writable, update_writable):
                        if "avanzamento" in d:
                            d["avanzamento"] = payload_map["avanzamento"]
                    break
        if (regola and not payload_map["aprire_rdc"] and local_pk_id
                and _serve_azione_per_chiudere(local_pk_id, payload_map["avanzamento"])):
            regola = False
        chiudere_val = 1 if (chiudi_manuale or regola) else 0
    elif prev_chiuso:
        chiudere_val = 1 if chiudere_val else 0
    payload_map["chiudere"] = chiudere_val
    for d in (writable, insert_writable, update_writable):
        if "chiudere" in d:
            d["chiudere"] = chiudere_val

    try:
        with connections["default"].cursor() as cursor:
            updated = 0
            if where_clause:
                set_sql_parts = []
                set_params: list = []
                for col, val in update_writable.items():
                    quoted_col = _quote_identifier(col)
                    if isinstance(val, tuple) and val[0] == "__sql__":
                        set_sql_parts.append(f"{quoted_col} = {val[1]}")
                    else:
                        set_sql_parts.append(f"{quoted_col} = %s")
                        set_params.append(val)
                if set_sql_parts:
                    cursor.execute(
                        f"UPDATE anomalie SET {', '.join(set_sql_parts)} WHERE {where_clause}",
                        set_params + where_params,
                    )
                    updated = int(cursor.rowcount or 0)

            if updated <= 0:
                insert_cols = []
                insert_placeholders = []
                insert_params: list = []
                for col, val in insert_writable.items():
                    insert_cols.append(col)
                    if isinstance(val, tuple) and val[0] == "__sql__":
                        insert_placeholders.append(val[1])
                    else:
                        insert_placeholders.append("%s")
                        insert_params.append(val)
                # sharepoint_item_id rimane NULL per record locali non ancora sincronizzati
                local_id = _insert_anomalia_return_id(
                    cursor, _quoted_columns(insert_cols), ", ".join(insert_placeholders), insert_params,
                )
            else:
                # UPDATE riuscito: avviene solo con where_clause "id = %s", quindi
                # l'id e' quello della richiesta. Niente piu' "ultima riga inserita"
                # (ORDER BY id DESC), che con salvataggi concorrenti dava l'id sbagliato.
                local_id = local_pk_id
    except DatabaseError as exc:
        return {"success": False, "error": str(exc), "status": 500}

    returned_item_id = f"local:{local_id}" if local_id is not None else None

    # «Segnalato» e risposte del destinatario (scheda qualità ed esiti): prima della
    # mail di riepilogo, che li legge dalla scheda. Mai bloccanti.
    if local_id is not None and puo_modificare:
        _registra_segnalati_e_risposte(request, local_id, op_id, legacy_user, segnalati, gia_segnalati, risposte,
                                       entro=data if puo_modificare else None)

    # Audit log (fire-and-forget)
    try:
        log_action(request, "anomalia_creata" if updated <= 0 else "anomalia_modificata", "anomalie", {
            "local_id": local_id,
            "item_id": returned_item_id,
            "op_id": op_id,
            "sn": payload_map.get("seriale"),
        })
    except Exception:
        logger.exception("_salva_riga_anomalia: registro attività non scritto")

    # Timeline azioni (fire-and-forget): registra il cambio stato dal portale
    # cosi' AnomaliaActionLog copre sia il canale mail sia quello web.
    try:
        new_status = "Chiusa" if chiudere_val else (payload_map.get("avanzamento") or "In attesa")
        action_kind = "crea" if updated <= 0 else ("chiudi" if chiudere_val else "aggiorna")
        identity = _current_user_identity(request)
        from anomalie.mail_action_service import log_anomalia_portal_action
        log_anomalia_portal_action(
            anomalia_id=local_id,
            op_id=op_id,
            action=action_kind,
            user=request.user,
            legacy_user_id=int(legacy_user.id) if legacy_user else None,
            user_display=identity.get("name") or request.user.username,
            previous_status=previous_status,
            new_status=new_status,
            ip_address=_client_ip(request),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            payload={"modifiche": modifiche_registro(prev_valori if updated > 0 else {}, payload_map,
                                                     nuova=updated <= 0),
                     **({"clonata_da": int(data["clonata_da"])} if str(data.get("clonata_da") or "").isdigit() else {})},
        )
    except Exception:
        logger.warning("api_salva: timeline log fallita op=%s", op_id, exc_info=True)

    # Appena chiusa: stato finale e richieste di informazioni (chiusura_service).
    if chiudere_val and not prev_chiuso and local_id is not None:
        from anomalie.chiusura_service import dopo_chiusura

        dopo_chiusura(local_id, chi=_current_user_identity(request).get("name") or request.user.username)

    # Notifiche in-app (fire-and-forget)
    sn_val = _safe_text(data.get("sn")) or ""
    if segnalare_val:
        _notify_anomalia_event(request, "segnalare", local_id, op_id, sn_val)
    if chiudere_val:
        _notify_anomalia_event(request, "chiudere", local_id, op_id, sn_val)
    if (str(payload_map.get("avanzamento") or "").lower() == AVANZAMENTO_INFO_RICHIESTE.lower()
            and prev_av.lower() != AVANZAMENTO_INFO_RICHIESTE.lower()):
        _notify_anomalia_event(request, "info_richieste", local_id, op_id, sn_val)

    # Mail di conferma post-salvataggio: parte SEMPRE, su qualsiasi salvataggio
    # (INSERT di nuova anomalia o UPDATE), da qualsiasi pulsante. Per evitare di
    # inondare CC/CAR quando si salva più volte di fila sullo stesso OP, l'invio è
    # gestito dalla coda di DEBOUNCE: `register_pending_update` accumula gli update e
    # il task periodico `anomalie_pending_notifications` invia UNA mail riepilogativa
    # quando l'OP è fermo da più della soglia (~5 min). Niente più ramo "immediato"
    # legato a un bottone dedicato: la notifica è implicita in ogni "Salva".
    if local_id is not None and notifica_debounce:
        try:
            identity = _current_user_identity(request)
            modified_by = identity.get("name") or request.user.username
            update_row = {
                "id": local_id,
                "seriale": sn_val,
                "avanzamento": payload_map.get("avanzamento") or "",
                "descrizione": _safe_text(data.get("desc")) or "",
                "numero_rdc": _safe_text(data.get("numero_rdc"), 100) or "",
                "pezzi_recuperato": bool(_as_bool_int(data.get("pezzi_prec"))),
                "dove_pezzi": _dove_pezzi_di(local_id),
                **_extra_decisione_per_mail(local_id, data),
                "note": payload_map.get("note_capocommessa") or "",
                "aprire_rdc": bool(payload_map.get("aprire_rdc")),
                "segnalare": bool(segnalare_val),
                "chiudere": bool(chiudere_val),
                # Chi ha salvato: l'automazione «decisioni all'operatore» non avvisa
                # l'operatore delle modifiche fatte da lui stesso.
                "modified_by": modified_by,
                "modified_by_legacy_id": int(legacy_user.id) if legacy_user else None,
            }
            from anomalie.mail_action_service import register_pending_update
            register_pending_update(
                op_id=op_id,
                op_nominativo=op_id,
                update_row=update_row,
                modified_by=modified_by,
            )
        except Exception:
            logger.warning("api_salva: gestione conferma salvataggio fallita op=%s", op_id, exc_info=True)

    return {
        "success": True,
        "local_id": local_id,
        "item_id": returned_item_id,
        "created": updated <= 0,
    }


# Etichette leggibili per le action loggate (mail + portale), per la timeline.
_TIMELINE_ACTION_LABELS = {
    "crea": "Anomalia creata",
    "aggiorna": "Anomalia aggiornata",
    "chiudi": "Anomalia chiusa",
    "riapri": "Anomalia riaperta",
    "corretta": "Corretta da chiusa (resta chiusa)",
    "segnalato": "Segnalato (senza mail)",
    "spostata": "Spostata («Taglia»)",
    "op_modificato": "Dati dell'OP modificati",
    "risposta_cliente": "Risposta del cliente registrata",
    "risposta_terzista": "Risposta del terzista registrata",
    "qualita": "Decisione qualità",
    "richiesta_info": "Richiesta di informazioni (qualità)",
    "risposta_info": "Risposta alla richiesta di informazioni",
    "azione": "Azione effettuata",
    "prendi_in_carico": "Presa in carico",
    "approva": "Approvata",
    "respingi": "Respinta",
    "richiedi_modifica": "Richiesta modifica",
    "visualizza": "Visualizzata",
    "incaricato": "Incaricato cambiato",
    "passa_a": "Incarico passato (decisione del capocommessa)",
    "capo_op": "Capocommessa di tutto l'OP cambiato",
    "allegato": "Allegati aggiunti",
    "allegato_tolto": "Allegato tolto",
    "allegato_ripristinato": "Allegato ripristinato",
    "elimina": "Anomalia eliminata",
}

# Etichette canale (AnomaliaActionLog.Source) per la timeline.
_TIMELINE_SOURCE_LABELS = {
    "mail_action": "Link da mail",
    "portal": "Portale",
    "system": "Sistema",
}


@login_required
def api_anomalie_timeline(request):
    """Timeline aggregata delle azioni su un OP (lettura AnomaliaActionLog).

    Aggrega per OP: raccoglie gli id anomalia legacy dell'OP e restituisce i log
    sia per quegli id sia per op_id (così copre anche azioni storiche su righe
    poi rimosse). Sola lettura: accessibile a qualsiasi utente autenticato,
    coerente con _can_view_anomalie_for_op.
    """
    op_title = _safe_text(request.GET.get("op_id"), 100)
    op_item_id = request.GET.get("op_item_id") or request.GET.get("sp_item_id")
    if not op_title and not op_item_id:
        return JsonResponse({"items": []})
    if not _can_view_anomalie_for_op(request, op_title):
        return _json_error("Permesso negato", status=403)

    from django.db.models import Q

    from anomalie.mail_action_models import AnomaliaActionLog

    # Id anomalie dell'OP dalla tabella legacy (match per lookup id e/o titolo).
    anomalia_ids: list[int] = []
    if _has_table("anomalie"):
        where_parts: list[str] = []
        params: list = []
        resolved = _resolve_op_lookup_id(op_item_id, op_title)
        if resolved is not None:
            where_parts.append("op_lookup_id = %s")
            params.append(resolved)
        if op_title:
            if connections["default"].vendor == "sqlite":
                where_parts.append("LOWER(ex_op_nominativo) = LOWER(%s)")
            else:
                where_parts.append("LOWER(CAST(ex_op_nominativo AS NVARCHAR(MAX))) = LOWER(%s)")
            params.append(op_title)
        if where_parts:
            try:
                rows = _fetch_all_dict(
                    f"SELECT id FROM anomalie WHERE {' OR '.join(where_parts)}", params
                )
                anomalia_ids = [int(r["id"]) for r in rows if r.get("id") is not None]
            except DatabaseError:
                logger.warning("api_anomalie_timeline: lettura id anomalie fallita op=%s", op_title, exc_info=True)

    filt = Q()
    if anomalia_ids:
        filt |= Q(anomalia_id__in=anomalia_ids)
    if op_title:
        filt |= Q(op_id=op_title)
    if not filt:
        return JsonResponse({"items": []})

    try:
        logs = list(
            AnomaliaActionLog.objects.filter(filt).order_by("-created_at")[:200]
        )
    except Exception:
        logger.warning("api_anomalie_timeline: lettura log fallita op=%s", op_title, exc_info=True)
        return JsonResponse({"items": []})

    # NB: il `timezone` di modulo e' datetime.timezone (stdlib); per localtime
    # serve django.utils.timezone, importato localmente con alias.
    from django.utils import timezone as dj_tz

    items = []
    for log in logs:
        items.append({
            "id": log.id,
            "anomalia_id": log.anomalia_id,
            "action": log.action,
            "action_label": _TIMELINE_ACTION_LABELS.get(log.action, log.action or "Azione"),
            "user": log.user_display or "—",
            "previous_status": log.previous_status or "",
            "new_status": log.new_status or "",
            "note": log.note or "",
            "source": log.source,
            "source_label": _TIMELINE_SOURCE_LABELS.get(log.source, log.source or ""),
            "created_at": dj_tz.localtime(log.created_at).strftime("%d-%m-%Y %H:%M") if log.created_at else "",
        })
    return JsonResponse({"items": items})


@login_required
def api_seriali_op(request):
    """Ritorna i seriali con anomalie APERTE sull'OP, per il check duplicati live.

    Risposta::

        {
          "seriali": ["LCN0001", "LCN0005", ...],
          "dettagli": {
            "lcn0001": {"seriale": "LCN0001", "descrizione": "...",
                        "avanzamento": "...", "autore": "Mario Rossi"},
            ...
          }
        }

    I seriali compositi (range "LCN0001-LCN0010" o liste "LCN0001, LCN0005")
    vengono espansi nei singoli token così il confronto lato client copre anche
    i pezzi dentro un range. ``dettagli`` mappa ogni token (lowercase) a
    descrizione/avanzamento/autore dell'anomalia aperta corrispondente, così il
    client può mostrare un popup d'aiuto all'operatore quando digita un S/N già
    segnalato (``autore`` = chi l'ha inserita, vuoto se la colonna
    ``created_by_user_id`` non è nello schema legacy o l'utente non è risolvibile).
    """
    op_id = _safe_text(request.GET.get("op_id"), 100)
    if not op_id:
        return JsonResponse({"seriali": [], "dettagli": {}})
    # SEC: rispetta lo scope di visibilità per-OP come gli altri endpoint di lettura
    # (ASSIGNED/OWN): senza questo un utente a scope ristretto enumererebbe i seriali
    # di qualunque OP. Ritorna lista vuota (no enumerazione) se fuori scope.
    # NB: si mantiene la chiave `dettagli` anche nei ritorni vuoti, che il client si aspetta.
    if not _can_view_anomalie_for_op(request, op_id):
        return JsonResponse({"seriali": [], "dettagli": {}})
    if not _has_table("anomalie"):
        return JsonResponse({"seriali": [], "dettagli": {}})
    # L'autore (created_by_user_id) c'è solo se lo schema legacy ha la colonna.
    cols = legacy_table_columns("anomalie") or set()
    has_author = "created_by_user_id" in cols
    author_sel = ", created_by_user_id" if has_author else ""
    try:
        with connections["default"].cursor() as cur:
            if connections["default"].vendor == "sqlite":
                sql = (
                    f"SELECT seriale, descrizione, avanzamento{author_sel} FROM anomalie "
                    "WHERE LOWER(ex_op_nominativo) = LOWER(%s) "
                    "AND (chiudere IS NULL OR chiudere = 0)"
                )
            else:
                sql = (
                    f"SELECT seriale, descrizione, avanzamento{author_sel} FROM anomalie "
                    "WHERE LOWER(CAST(ex_op_nominativo AS NVARCHAR(MAX))) = LOWER(%s) "
                    "AND (chiudere IS NULL OR chiudere = 0)"
                )
            cur.execute(sql, [op_id])
            rows = [
                (
                    str(r[0] or "").strip(),
                    str(r[1] or "").strip()[:600],
                    str(r[2] or "").strip(),
                    (r[3] if has_author and len(r) > 3 else None),
                )
                for r in cur.fetchall()
            ]
    except DatabaseError:
        logger.warning("api_seriali_op: lettura fallita op=%s", op_id, exc_info=True)
        return JsonResponse({"seriali": [], "dettagli": {}})

    # Risolvi gli id autore in nomi leggibili con un'unica query (no N+1).
    autori_by_id: dict = {}
    if has_author:
        ids = {r[3] for r in rows if r[3]}
        if ids:
            try:
                for uid, nome in UtenteLegacy.objects.filter(id__in=ids).values_list("id", "nome"):
                    autori_by_id[uid] = str(nome or "").strip()
            except Exception:
                logger.warning("api_seriali_op: risoluzione autori fallita op=%s", op_id, exc_info=True)
                autori_by_id = {}

    # Espandi range numerici e liste in singoli token per il confronto duplicati;
    # per ogni token tieni descrizione/avanzamento/autore dell'anomalia aperta così
    # il client può mostrarli nel popup d'aiuto.
    seriali: set[str] = set()
    dettagli: dict[str, dict] = {}

    def _registra(tok: str, seriale_orig: str, descr: str, avanz: str, autore: str) -> None:
        tok = tok.strip()
        if not tok:
            return
        seriali.add(tok)
        # La prima anomalia aperta che cita il token vince (non sovrascrivere).
        dettagli.setdefault(
            tok.lower(),
            {"seriale": seriale_orig, "descrizione": descr, "avanzamento": avanz, "autore": autore},
        )

    from .seriali import espandi_seriale_composito

    for val, descr, avanz, autore_id in rows:
        autore = autori_by_id.get(autore_id, "") if autore_id else ""
        if not val:
            continue
        base = val.strip()
        for tok in espandi_seriale_composito(base):
            _registra(tok, base, descr, avanz, autore)

    return JsonResponse({"seriali": sorted(seriali), "dettagli": dettagli})


def _op_is_benestare(op_title: str) -> bool:
    """True se l'OP è un collaudo di benestare (ordini_produzione.stato = 'Benestare')."""
    op_str = str(op_title or "").strip()
    if not op_str:
        return False
    try:
        with connections["default"].cursor() as cur:
            cur.execute(
                "SELECT TOP 1 stato FROM ordini_produzione WHERE LOWER(title) = LOWER(%s)"
                if connections["default"].vendor != "sqlite"
                else "SELECT stato FROM ordini_produzione WHERE LOWER(title) = LOWER(%s) LIMIT 1",
                [op_str],
            )
            row = cur.fetchone()
        if row:
            return "benestare" in str(row[0] or "").strip().lower()
    except DatabaseError:
        logger.warning("_op_is_benestare: lettura stato fallita op=%s", op_str, exc_info=True)
    return False


# Code della regola automazione che gestisce la notifica mail-action OP.
# La regola è gestibile da /automazioni/regole/ (destinatari via action config,
# scadenza link, attiva/disattiva). L'endpoint la invoca a richiesta sul "Salva ed esci".
ANOMALIE_NOTIFICA_OP_RULE_CODE = "au51-anomalia-creata-mail-action-op"


@login_required
@require_POST
def api_notifica_op(request):
    """Invia la mail-action aggregata a CC/CAR dell'OP eseguendo la regola automazione.

    Chiamato dal frontend al 'Salva ed esci'. Invece di mandare la mail in modo
    diretto, esegue la regola automazione `ANOMALIE_NOTIFICA_OP_RULE_CODE` via
    `run_rule(...)`: così la configurazione (action, destinatari, scadenza link,
    attivazione) vive nella regola gestibile da UI e ogni invio finisce nel run log.

    Il trigger resta il bottone (non l'insert): nessun cooldown, nessun doppione.
    Se la regola non esiste o è disattivata, non viene inviata alcuna mail.
    """
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return _json_error("Body JSON non valido", status=400)
    if not isinstance(data, dict):
        return _json_error("Body JSON non valido", status=400)

    op_id = _safe_text(data.get("op_id"), 100)
    if not op_id:
        return _json_error("op_id obbligatorio", status=400)
    if not _can_create_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato: non autorizzato su questo OP", status=403)

    from automazioni.models import AutomationRule
    from automazioni.services import run_rule, _fetch_anomalie_by_op

    # Niente mail se non ci sono anomalie aperte sull'OP.
    anomalie_rows = _fetch_anomalie_by_op(op_id)
    if not anomalie_rows:
        return JsonResponse({"success": True, "sent": False, "reason": "no_open_anomalie"})

    rule = (
        AutomationRule.objects.filter(code=ANOMALIE_NOTIFICA_OP_RULE_CODE, is_active=True)
        .order_by("id")
        .first()
    )
    if rule is None:
        # Regola assente o disattivata: gestione interamente da UI, nessun invio.
        return JsonResponse({"success": True, "sent": False, "reason": "rule_inactive"})

    # Il payload deve contenere ex_op_nominativo (per risolvere CC/CAR e anomalie)
    # e il pk dell'anomalia (richiesto dall'handler dell'action). Usa la prima aperta.
    first_anomalia_id = anomalie_rows[0].get("id")
    payload = {
        "id": first_anomalia_id,
        "ex_op_nominativo": op_id,
    }

    try:
        run_log = run_rule(rule, payload, initiated_by=request.user)
    except Exception as exc:
        logger.warning("api_notifica_op: run_rule fallita op=%s: %s", op_id, exc, exc_info=True)
        return JsonResponse({"success": False, "sent": False, "reason": "run_error", "error": str(exc)}, status=500)

    try:
        log_action(request, "anomalia_notifica_op", "anomalie", {
            "op_id": op_id,
            "rule_code": ANOMALIE_NOTIFICA_OP_RULE_CODE,
            "run_log_id": run_log.id,
            "run_status": run_log.status,
            "n_anomalie": len(anomalie_rows),
        })
    except Exception:
        logger.exception("api_notifica_op: registro attività non scritto")

    sent = run_log.status == "success"
    return JsonResponse({
        "success": True,
        "sent": sent,
        "run_log_id": run_log.id,
        "run_status": run_log.status,
        "n_anomalie": len(anomalie_rows),
    })


@login_required
def api_sync(request):
    return _json_error("Sincronizzazione SharePoint non disponibile", status=410)


# Etichette leggibili per il tab «Log attività» della configurazione.
_AUDIT_AZIONI_LABEL = {
    "export_csv": "Export CSV",
    "anomalia_creata": "Anomalia creata",
    "anomalia_modificata": "Anomalia modificata",
    "anomalia_sync": "Sincronizzazione",
    "auto_insert": "Inserimento automatico",
    "auto_update": "Modifica automatica",
    "auto_delete": "Eliminazione automatica",
    "anomalie_config_liste_update": "Configurazione salvata",
}
_AUDIT_CHIAVI_LABEL = {
    "rows": "righe",
    "filters": "filtri",
    "local_id": "anomalia",
    "item_id": "item",
    "op_id": "OP",
    "sn": "S/N",
    "model": "modello",
    "pk": "id",
    "valori": "valori",
    "inseriti": "inseriti",
    "aggiornati": "aggiornati",
}


def _audit_value_text(value, limit: int = 140) -> str:
    if isinstance(value, dict):
        parts = [f"{k}={_audit_value_text(v, 40)}" for k, v in value.items() if v not in (None, "", [], {})]
        text = ", ".join(parts) or "—"
    elif isinstance(value, (list, tuple)):
        text = ", ".join(_audit_value_text(v, 40) for v in value) or "—"
    elif isinstance(value, bool):
        text = "sì" if value else "no"
    else:
        text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _audit_detail_items(dettaglio) -> list[tuple[str, str]]:
    """Dettaglio AuditLog come coppie (etichetta, valore) leggibili, senza i campi vuoti."""
    if not isinstance(dettaglio, dict):
        text = str(dettaglio or "").strip()
        return [("", _audit_value_text(text))] if text else []
    items = []
    for key, value in dettaglio.items():
        if value in (None, "", [], {}):
            continue
        items.append((_AUDIT_CHIAVI_LABEL.get(key, str(key).replace("_", " ")), _audit_value_text(value)))
    return items


@login_required
@ensure_csrf_cookie
@con_guida
def anomalie_configurazione_page(request):
    if not _can_manage_anomalie_config(request):
        return _json_error("Permesso negato", status=403)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    display_name = (
        (legacy_user.nome if legacy_user else None)
        or request.user.get_full_name()
        or request.user.username
    )

    if request.method == "POST":
        action = str(request.POST.get("action") or "").strip()
        config_redirect = redirect(f"{reverse('anomalie_configurazione_page')}?tab=config")
        if action in {"create_role", "delete_role", "save_roles"}:
            return _handle_anomalie_roles_post(request)
        if action == "save_access":
            return _handle_anomalie_access_post(request)
        if action == "resend_email":
            return _handle_anomalie_email_resend_post(request)
        if action in {"save_tipo_difetto", "toggle_tipo_difetto"}:
            return _handle_anomalie_tipo_difetto_post(request)
        if action == "save_regole_carico":
            from . import regole_carico as rc
            from .incaricati import persone

            nomi_utenti = {str(p["id"]): p["nome"] for p in persone("cc")}
            regole, nomi = {}, {}
            for ev in rc.eventi():
                v = str(request.POST.get(f"regola__{ev['chiave']}") or "").strip()
                if v.startswith("persona:") and v[8:] in nomi_utenti:
                    nomi[v[8:]] = nomi_utenti[v[8:]]
                elif not v.startswith("ruolo:"):
                    continue
                regole[ev["chiave"]] = v
            rc.salva(regole, nomi)
            messages.success(request, "Tabella «Chi ha in carico l'anomalia» salvata.")
            try:
                log_action(request, "anomalie_regole_carico", "anomalie", {"regole": regole})
            except Exception:
                logger.exception("anomalie_configurazione_page: registro attività non scritto")
            return _anomalie_settings_redirect("qualita")
        if action == "save_permessi_ruoli":
            saved = _save_anomalie_permessi_ruoli(request.POST.getlist("permessi_ruolo_id"))
            messages.success(
                request,
                "Ruoli mostrati aggiornati: "
                + (f"{len(saved)} selezionati." if saved else "tutti i ruoli operativi."),
            )
            try:
                log_action(request, "anomalie_permessi_ruoli_update", "anomalie", {"ruoli": saved})
            except Exception:
                logger.exception("anomalie_configurazione_page: registro attività non scritto")
            return _anomalie_settings_redirect(
                "permessi", sub=request.POST.get("sub") or "accessi"
            )

    raw_tab = request.GET.get("tab")
    tab = _normalize_anomalie_settings_tab(raw_tab, default="config")
    permessi_sub = (
        _normalize_anomalie_permessi_sub(raw_tab, request.GET.get("sub"))
        if tab == "permessi"
        else ""
    )

    # --- Statistiche ---
    stats = {"total": 0, "chiuse": 0, "aperte": 0}
    by_avanzamento = []
    anomalie_record = []
    anomalie_record_totale = 0
    # Stato del tab Record (?stato_anomalie=aperte|chiuse): stesse condizioni delle
    # tessere del Riepilogo, che vi portano.
    condizioni_stato = {"aperte": "COALESCE(chiudere, 0) = 0", "chiuse": "chiudere = 1"}
    stato_anomalie = str(request.GET.get("stato_anomalie") or "").strip().lower()
    if stato_anomalie not in condizioni_stato:
        stato_anomalie = ""
    tabella_ok = _has_table("anomalie")
    if tabella_ok:
        def _count(where="", count_params=None):
            sql = "SELECT COUNT(*) FROM anomalie" + (f" WHERE {where}" if where else "")
            with connections["default"].cursor() as cur:
                cur.execute(sql, count_params or [])
                return cur.fetchone()[0]
        stats["total"] = _count()
        stats["chiuse"] = _count(condizioni_stato["chiuse"])
        stats["aperte"] = _count(condizioni_stato["aperte"])
        try:
            by_avanzamento = _fetch_all_dict(
                "SELECT TOP 20 avanzamento, COUNT(*) AS n FROM anomalie GROUP BY avanzamento ORDER BY n DESC"
            )
        except Exception:
            by_avanzamento = []
        if tab == "record":
            q_anomalie = request.GET.get("q_anomalie", "").strip()
            where_parts = []
            params_q = []
            if q_anomalie:
                where_parts.append(
                    "(UPPER(COALESCE(ex_op_nominativo,'')) LIKE UPPER(%s) OR UPPER(COALESCE(seriale,'')) LIKE UPPER(%s))"
                )
                params_q = [f"%{q_anomalie}%", f"%{q_anomalie}%"]
            if stato_anomalie:
                where_parts.append(condizioni_stato[stato_anomalie])
            where_q = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
            sql_rec = f"SELECT TOP 100 id, ex_op_nominativo, seriale, avanzamento, chiudere, modified_datetime FROM anomalie {where_q} ORDER BY id DESC"
            try:
                anomalie_record = _fetch_all_dict(sql_rec, params_q)
                # Totale pieno dello stesso filtro: la tabella si ferma alle ultime 100.
                anomalie_record_totale = _count(" AND ".join(where_parts), params_q)
            except Exception:
                anomalie_record = []
        else:
            q_anomalie = ""
    else:
        q_anomalie = ""

    audit_entries = list(AuditLog.objects.filter(modulo="anomalie").order_by("-created_at")[:100])
    for entry in audit_entries:
        entry.azione_label = _AUDIT_AZIONI_LABEL.get(entry.azione, str(entry.azione or "").replace("_", " ").capitalize())
        entry.dettaglio_items = _audit_detail_items(entry.dettaglio)

    email_log_context = {}
    if tab == "log":
        from django.db.models import Q

        from .mail_log_models import AnomalieEmailLog

        email_status_filter = str(request.GET.get("mail_status") or "").strip().lower()
        email_qs = AnomalieEmailLog.objects.all()
        if email_status_filter in {AnomalieEmailLog.Status.SENT, AnomalieEmailLog.Status.FAILED}:
            email_qs = email_qs.filter(status=email_status_filter)
        q_mail = str(request.GET.get("q_mail") or "").strip()
        if q_mail:
            email_qs = email_qs.filter(
                Q(subject__icontains=q_mail) | Q(op_id__icontains=q_mail)
            )
        from core.paginazione import pagina_elenco

        email_logs_page = pagina_elenco(
            request, email_qs.select_related("created_by").order_by("-created_at", "-id"), param="mail_page"
        )
        email_log_context = {
            "email_logs": list(email_logs_page.object_list),
            "email_logs_page": email_logs_page,
            "email_log_stats": {
                "total": AnomalieEmailLog.objects.count(),
                "failed": AnomalieEmailLog.objects.filter(
                    status=AnomalieEmailLog.Status.FAILED
                ).count(),
            },
            "email_status_filter": email_status_filter,
            "q_mail": q_mail,
        }

    ruoli_context = {}
    if tab == "permessi" and permessi_sub == "ruoli":
        # Catalogo e assegnazioni sono di sola lettura: fonte unica = anagrafica.
        roster = get_roster_by_role()
        permessi_ruoli_visibili = _load_anomalie_permessi_ruoli()
        if permessi_ruoli_visibili:
            # I ruoli con una regola gia' configurata restano sempre visibili:
            # nasconderli lascerebbe attiva una regola invisibile.
            with_rules = set(
                AnomalieRoleAccessRule.objects.filter(ruolo_operativo__isnull=False)
                .values_list("ruolo_operativo_id", flat=True)
            )
            allowed = set(permessi_ruoli_visibili) | with_rules
            roster = [item for item in roster if item["ruolo"].id in allowed]
        ruoli_catalog_rows = [
            {
                "id": item["ruolo"].id,
                "name": item["ruolo"].nome,
                "description": item["ruolo"].descrizione or "",
                "icona": item["ruolo"].icona or "",
                "colore": item["ruolo"].colore or "",
                "users": [
                    {"id": u.id, "label": u.get_full_name() or u.username, "email": u.email or ""}
                    for u in item["users"]
                ],
            }
            for item in roster
        ]
        total_assignments = sum(len(r["users"]) for r in ruoli_catalog_rows)
        derived_sources_ruoli = _load_anomalie_derived_sources()
        ruoli_by_id = {r.id: r for r in get_active_roles()}
        ruoli_context = {
            "ruoli_system_rows": _anomalie_system_roles_with_sources(
                derived_sources_ruoli, ruoli_by_id
            ),
            "permessi_ruoli_visibili": permessi_ruoli_visibili,
            "permessi_ruoli_choices": [
                {
                    "id": r.id,
                    "nome": r.nome,
                    "checked": (not permessi_ruoli_visibili) or (r.id in permessi_ruoli_visibili),
                }
                for r in ruoli_by_id.values()
            ],
            "anomalie_config_url": f"{reverse('anomalie_configurazione_page')}?tab=config",
            "ruoli_catalog_rows": ruoli_catalog_rows,
            "ruoli_anagrafica_url": _anomalie_ruoli_anagrafica_url(),
            "ruoli_stats": {
                "roles": len(ruoli_catalog_rows),
                "assignments": total_assignments,
                "total_users": len({u["id"] for r in ruoli_catalog_rows for u in r["users"]}),
            },
        }

    access_context = {}
    if tab == "permessi" and permessi_sub == "accessi":
        derived_sources_accessi = _load_anomalie_derived_sources()
        ruoli_by_id_accessi = {r.id: r for r in get_active_roles()}
        system_rows = _anomalie_system_roles_with_sources(
            derived_sources_accessi, ruoli_by_id_accessi
        )
        permessi_ruoli_visibili = _load_anomalie_permessi_ruoli()
        custom_roles = list(ruoli_by_id_accessi.values())
        if permessi_ruoli_visibili:
            with_rules = set(
                AnomalieRoleAccessRule.objects.filter(ruolo_operativo__isnull=False)
                .values_list("ruolo_operativo_id", flat=True)
            )
            allowed = set(permessi_ruoli_visibili) | with_rules
            custom_roles = [r for r in custom_roles if r.id in allowed]
        access_filter_q = request.GET.get("q_access_user", "").strip()
        all_users = list(_anomalie_settings_users_queryset())
        filtered_users = _filter_anomalie_user_rows(all_users, access_filter_q)
        legacy_role_rows = _anomalie_legacy_role_rows()
        # Regole di sistema: chiave role_type; regole custom: chiave ruolo_operativo_id.
        system_rule_map = {
            role_type: {"access_level": access_level, "list_scope": list_scope}
            for role_type, access_level, list_scope in AnomalieRoleAccessRule.objects.filter(
                ruolo_operativo__isnull=True
            )
            .exclude(role_type="")
            .values_list("role_type", "access_level", "list_scope")
        }
        custom_rule_map = {
            ruolo_id: {"access_level": access_level, "list_scope": list_scope}
            for ruolo_id, access_level, list_scope in AnomalieRoleAccessRule.objects.filter(
                ruolo_operativo__isnull=False
            ).values_list("ruolo_operativo_id", "access_level", "list_scope")
        }
        legacy_role_rule_map = {
            role_id: {"access_level": access_level, "list_scope": list_scope}
            for role_id, access_level, list_scope in AnomalieLegacyRoleAccessRule.objects.values_list(
                "legacy_role_id", "access_level", "list_scope"
            )
        }
        user_rule_map = {
            user_id: {"access_level": access_level, "list_scope": list_scope}
            for user_id, access_level, list_scope in AnomalieUserAccessRule.objects.values_list(
                "user_id", "access_level", "list_scope"
            )
        }
        list_scope_choices = list(AnomalieListScope.choices)
        access_context = {
            "access_filter_q": access_filter_q,
            "permessi_ruoli_visibili": permessi_ruoli_visibili,
            "permessi_ruoli_choices": [
                {
                    "id": r.id,
                    "nome": r.nome,
                    "checked": (not permessi_ruoli_visibili) or (r.id in permessi_ruoli_visibili),
                }
                for r in ruoli_by_id_accessi.values()
            ],
            "anomalie_config_url": f"{reverse('anomalie_configurazione_page')}?tab=config",
            "access_role_rows": [
                {
                    "code": row["code"],
                    "label": row["name"],
                    "help": row["description"] or "Ruolo di sistema collegato all'OP.",
                    "source_label": row.get("source_label", ""),
                    "source_names": row.get("source_names", []),
                    "access_level": system_rule_map.get(row["code"], {}).get(
                        "access_level", AnomalieAccessLevel.NONE
                    ),
                    "list_scope": system_rule_map.get(row["code"], {}).get(
                        "list_scope", AnomalieListScope.ALL
                    ),
                }
                for row in system_rows
            ],
            "access_custom_role_rows": [
                {
                    "id": ruolo.id,
                    "label": ruolo.nome,
                    "help": ruolo.descrizione or "Ruolo operativo (anagrafica): vale per gli utenti assegnati.",
                    "access_level": custom_rule_map.get(ruolo.id, {}).get("access_level", ""),
                    "list_scope": custom_rule_map.get(ruolo.id, {}).get("list_scope", AnomalieListScope.ALL),
                }
                for ruolo in custom_roles
            ],
            "access_custom_role_choices": [
                ("", "Nessuna regola extra"),
                (AnomalieAccessLevel.READ_ALL, "Vede tutte le anomalie"),
                (AnomalieAccessLevel.EDIT_ASSIGNED, "Modifica solo OP/anomalie in carico"),
                (AnomalieAccessLevel.EDIT_ALL, "Vede e modifica tutto il modulo"),
            ],
            "access_ruoli_anagrafica_url": _anomalie_ruoli_anagrafica_url(),
            "access_legacy_role_rows": [
                {
                    "id": row["id"],
                    "label": row["label"],
                    "access_level": legacy_role_rule_map.get(row["id"], {}).get("access_level", ""),
                    "list_scope": legacy_role_rule_map.get(row["id"], {}).get("list_scope", AnomalieListScope.ALL),
                }
                for row in legacy_role_rows
            ],
            "access_user_rows": [
                {
                    "id": user.id,
                    "label": user.get_full_name() or user.username,
                    "email": user.email or "",
                    "access_level": user_rule_map.get(user.id, {}).get("access_level", ""),
                    "list_scope": user_rule_map.get(user.id, {}).get("list_scope", AnomalieListScope.ALL),
                }
                for user in filtered_users
            ],
            "access_role_choices": [
                (AnomalieAccessLevel.NONE, "Nessun accesso extra"),
                (AnomalieAccessLevel.READ_ALL, "Vede tutte le anomalie"),
                (AnomalieAccessLevel.EDIT_ASSIGNED, "Modifica solo OP/anomalie in carico"),
                (AnomalieAccessLevel.EDIT_ALL, "Vede e modifica tutto il modulo"),
            ],
            "access_legacy_role_choices": [
                ("", "Nessuna regola extra"),
                (AnomalieAccessLevel.READ_ALL, "Vede tutto il modulo"),
                (AnomalieAccessLevel.EDIT_ASSIGNED, "Vede tutto + modifica solo OP/anomalie in carico"),
                (AnomalieAccessLevel.EDIT_ALL, "Vede e modifica tutto il modulo"),
            ],
            "access_user_choices": [
                ("", "Eredita scope standard"),
                (AnomalieAccessLevel.READ_ALL, "Vede tutto il modulo"),
                (AnomalieAccessLevel.EDIT_ASSIGNED, "Vede tutto + modifica solo OP/anomalie in carico"),
                (AnomalieAccessLevel.EDIT_ALL, "Vede e modifica tutto il modulo"),
            ],
            "list_scope_choices": list_scope_choices,
            "access_stats": {
                "role_rules": len(system_rule_map) + len(custom_rule_map),
                "custom_role_rules": len(custom_rule_map),
                "legacy_role_rules": len(legacy_role_rule_map),
                "user_overrides": len(user_rule_map),
                "edit_all_roles": sum(
                    1
                    for v in list(system_rule_map.values()) + list(custom_rule_map.values())
                    if v.get("access_level") == AnomalieAccessLevel.EDIT_ALL
                ),
                "edit_all_legacy_roles": sum(
                    1 for v in legacy_role_rule_map.values() if v.get("access_level") == AnomalieAccessLevel.EDIT_ALL
                ),
                "edit_all_users": sum(
                    1 for v in user_rule_map.values() if v.get("access_level") == AnomalieAccessLevel.EDIT_ALL
                ),
                "total_users": len(all_users),
                "filtered_users": len(filtered_users),
                "legacy_roles": len(legacy_role_rows),
            },
        }

    from anomalie.escalation_config import get_escalation_config

    config_tab_context = {}
    if tab == "config" or not raw_tab:
        config_tab_context = {
            "derived_sources_json": json.dumps(
                _load_anomalie_derived_sources(), ensure_ascii=False
            ),
            "ruoli_operativi_json": json.dumps(
                [
                    {"id": r.id, "nome": r.nome, "icona": r.icona or ""}
                    for r in get_active_roles()
                ],
                ensure_ascii=False,
            ),
            "anagrafica_names_json": json.dumps(
                _anomalie_anagrafica_name_choices(), ensure_ascii=False
            ),
        }
        regole = campi_controllo()
        config_tab_context["campi_controllo"] = [
            {"chiave": k, "etichetta": etichetta, "aiuto": aiuto, "regola": regole[k],
             "di_blocco": k in CAMPI_CONTROLLO_DI_BLOCCO}
            for k, etichetta, aiuto in CAMPI_CONTROLLO
        ]
        from .dettaglio_controllo import catalogo_per_pagina

        config_tab_context["tipi_difetto_cfg"] = catalogo_per_pagina()["tipi_difetto"]
        config_tab_context["gruppi_controllori"] = gruppi_controllori()
        # Anteprima «Vedi come»: chi ricopre ciascun ruolo operativo.
        membri = {}
        for r in get_active_roles():
            try:
                membri[r.id] = _names_for_ruoli_operativi([r.id])
            except Exception:
                membri[r.id] = []
        config_tab_context["ruoli_membri"] = membri
        config_tab_context["gruppi_controllori_json"] = json.dumps(gruppi_controllori(), ensure_ascii=False)

    context = {
        "page_title": "Gestione Anomalie",
        "username": display_name,
        "config_lists_json": json.dumps(_load_anomalie_lists(), ensure_ascii=False),
        "attachments_dir": _anomalie_attachments_dir_value(),
        "escalation_cfg": get_escalation_config(),
        "tab": tab,
        "permessi_sub": permessi_sub,
        "tabella_ok": tabella_ok,
        "stats": stats,
        "by_avanzamento": by_avanzamento,
        "anomalie_record": anomalie_record,
        "anomalie_record_totale": anomalie_record_totale,
        "stato_anomalie": stato_anomalie,
        "q_anomalie": q_anomalie,
        "audit_entries": audit_entries,
        "derived_list_labels": ANOMALIE_DERIVED_SOURCE_LABELS,
    }
    context.update(config_tab_context)
    context.update(email_log_context)
    if tab == "qualita":
        context.update(_anomalie_qualita_tab_context())
    if tab == "notifiche":
        from .notifiche import stato_pannello

        context["notifiche"] = stato_pannello()
        context["notifiche_modificabile"] = _can_manage_anomalie_config(request)
    context.update(ruoli_context)
    context.update(access_context)
    return render(request, "anomalie/pages/anomalie_configurazione.html", context)


@login_required
def api_anomalie_config_liste(request):
    if request.method == "GET":
        lists = _load_anomalie_lists()
        if not _can_manage_anomalie_config(request):
            # SEC: nascondi le liste di notifica/whitelist a chi non gestisce la config.
            lists = {k: v for k, v in lists.items() if k not in _ANOMALIE_SENSITIVE_LIST_KEYS}
        payload = {
            "success": True,
            "lists": lists,
            "attachments_dir": _anomalie_attachments_dir_value(),
            "menu_logo": _load_anomalie_menu_logo(),
        }
        if _can_manage_anomalie_config(request):
            payload["derived_sources"] = _load_anomalie_derived_sources()
        from anomalie.decisione_qualita import cc_puo_chiudere
        payload["cc_puo_chiudere"] = cc_puo_chiudere()
        return JsonResponse(payload)

    if request.method != "POST":
        return _json_error("Metodo non consentito", status=405)
    if not _can_manage_anomalie_config(request):
        return _json_error("Permesso negato", status=403)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return _json_error("Body JSON non valido", status=400)
    if not isinstance(payload, dict):
        return _json_error("Body JSON non valido", status=400)

    current = _load_anomalie_lists()
    updated: dict[str, list[str]] = {}
    for key in ANOMALIE_LIST_KEYS:
        if key in ANOMALIE_DERIVED_LIST_KEYS:
            continue  # derivato da anagrafica, non salvato nel JSON
        raw_val = payload.get(key, current.get(key, []))
        normalized = _normalize_choice_list(raw_val)
        if key in ANOMALIE_NON_EMPTY_DEFAULT_KEYS and not normalized:
            normalized = list(ANOMALIE_LIST_DEFAULTS[key])
        updated[key] = normalized

    attachments_dir_raw = str(payload.get("attachments_dir") or "").strip()
    try:
        validated_attachments_dir = _validate_anomalie_attachments_dir(attachments_dir_raw)
    except ValueError as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)

    saved_derived_sources = None
    try:
        _save_anomalie_lists(updated)
        if isinstance(payload.get(ANOMALIE_DERIVED_SOURCES_KEY), dict):
            saved_derived_sources = _save_anomalie_derived_sources(
                payload[ANOMALIE_DERIVED_SOURCES_KEY]
            )
        saved_attachments_dir = _save_anomalie_attachments_dir(validated_attachments_dir)
        if "cc_puo_chiudere" in payload:
            from anomalie.decisione_qualita import salva_cc_puo_chiudere
            salva_cc_puo_chiudere(bool(payload.get("cc_puo_chiudere")))
    except Exception as exc:
        logger.exception("[anomalie] salvataggio liste fallito")
        return JsonResponse({"success": False, "error": str(exc)}, status=500)

    # Impostazioni promemoria & escalation (SiteConfig), se presenti nel payload.
    escalation_saved = None
    esc_payload = payload.get("escalation")
    if isinstance(esc_payload, dict):
        try:
            from anomalie.escalation_config import (
                get_escalation_config,
                save_automazioni_config,
                save_escalation_config,
            )
            save_escalation_config(
                attivo=bool(esc_payload.get("attivo")),
                soglia_ore=esc_payload.get("soglia_ore"),
                ora_invio=esc_payload.get("ora_invio"),
            )
            if isinstance(esc_payload.get("automazioni"), dict):
                save_automazioni_config(esc_payload["automazioni"])
            escalation_saved = get_escalation_config()
        except Exception:
            logger.exception("[anomalie] salvataggio escalation fallito")

    try:
        log_action(
            request,
            "anomalie_config_liste_update",
            "anomalie",
            {
                "keys": list(updated.keys()),
                "attachments_dir": saved_attachments_dir,
                "escalation": escalation_saved,
                "derived_sources": saved_derived_sources,
            },
        )
    except Exception:
        logger.exception("api_anomalie_config_liste: registro attività non scritto")

    _apply_derived_anomalie_lists(updated)
    return JsonResponse({
        "success": True,
        "lists": updated,
        "attachments_dir": saved_attachments_dir,
        "escalation": escalation_saved,
        "derived_sources": saved_derived_sources if saved_derived_sources is not None
        else _load_anomalie_derived_sources(),
    })


@login_required
@csrf_protect
@require_POST
def api_anomalie_notifiche(request):
    """Salva il pannello unico delle mail (Configurazione → Notifiche e Automazioni)."""
    if not _can_manage_anomalie_config(request):
        return JsonResponse({"success": False, "error": "Permesso negato"}, status=403)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"success": False, "error": "Body JSON non valido"}, status=400)
    from .notifiche import salva_pannello

    try:
        ok, message = salva_pannello(payload)
    except Exception:
        logger.exception("[anomalie] salvataggio notifiche fallito")
        return JsonResponse({"success": False, "error": "Salvataggio non riuscito"}, status=500)
    if not ok:
        return JsonResponse({"success": False, "error": message}, status=400)
    try:
        log_action(request, "anomalie_notifiche_update", "anomalie", {
            "liste": sorted((payload.get("liste") or {}).keys()) if isinstance(payload.get("liste"), dict) else [],
            "attivi": payload.get("attivi") if isinstance(payload.get("attivi"), dict) else {},
            "parametri": payload.get("parametri") if isinstance(payload.get("parametri"), dict) else {},
        })
    except Exception:
        logger.exception("api_anomalie_notifiche: registro attività non scritto")
    return JsonResponse({"success": True, "message": message})


@login_required
@csrf_protect
@require_POST
def api_anomalie_config_logo(request):
    """Upload del logo personalizzato per il menu anomalie."""
    if not _can_manage_anomalie_config(request):
        return JsonResponse({"success": False, "error": "Permesso negato"}, status=403)
    uploaded = request.FILES.get("logo")
    if not uploaded:
        return JsonResponse({"success": False, "error": "Nessun file ricevuto"}, status=400)
    safe_name = safe_filename(uploaded.name)
    ext = Path(safe_name).suffix.lower() if safe_name else ""
    # Per il logo, usiamo whitelist allargata che include SVG (testuale) e
    # validazione MIME via libmagic per i formati binari. Bloccato fail-closed.
    binary_exts = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
    if ext == ".svg":
        size = int(getattr(uploaded, "size", 0) or 0)
        if size <= 0:
            return JsonResponse({"success": False, "error": "Logo: file vuoto"}, status=400)
        if size > 2 * 1024 * 1024:
            return JsonResponse({"success": False, "error": "Logo: supera il limite di 2 MB"}, status=400)
    elif ext in binary_exts:
        try:
            validate_extension_and_mime(
                uploaded,
                allowed_extensions=binary_exts,
                allowed_mimes={
                    "image/png", "image/jpeg", "image/gif", "image/webp",
                },
                max_bytes=2 * 1024 * 1024,
                label=safe_name or "Logo",
                allow_empty=False,
            )
        except UploadMimeValidationError as exc:
            return JsonResponse({"success": False, "error": str(exc)}, status=400)
    else:
        return JsonResponse({"success": False, "error": f"Formato non supportato: {ext or 'sconosciuto'}"}, status=400)
    logo_dir = Path(settings.MEDIA_ROOT) / "anomalie_logo"
    logo_dir.mkdir(parents=True, exist_ok=True)
    logo_path = logo_dir / f"menu_logo{ext}"
    # Rimuove eventuali loghi precedenti con estensione diversa
    for old in logo_dir.glob("menu_logo.*"):
        if old != logo_path:
            old.unlink(missing_ok=True)
    with open(logo_path, "wb") as fh:
        for chunk in uploaded.chunks():
            fh.write(chunk)
    logo_url = f"{settings.MEDIA_URL.rstrip('/')}/anomalie_logo/menu_logo{ext}"
    _save_anomalie_menu_logo(logo_url)
    return JsonResponse({"success": True, "url": logo_url})


@login_required
@csrf_protect
@require_POST
def api_anomalie_config_campi_controllo(request):
    """Accende/spegne le parti del blocco del controllore (``{"campi": {chiave: bool}}``)."""
    if not _can_manage_anomalie_config(request):
        return JsonResponse({"success": False, "error": "Permesso negato"}, status=403)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"success": False, "error": "Body JSON non valido"}, status=400)
    richiesti = payload.get("campi") if isinstance(payload, dict) else None
    if not isinstance(richiesti, dict):
        return JsonResponse({"success": False, "error": "Campi mancanti"}, status=400)
    attuali = campi_controllo()
    nuovi = {k: _regola_campo(richiesti[k]) if k in richiesti else attuali[k] for k in attuali}
    existing = _read_anomalie_config()
    existing[CAMPI_CONTROLLO_KEY] = nuovi
    if isinstance(payload.get("gruppi"), list):
        existing[GRUPPI_CONTROLLORI_KEY] = _pulisci_gruppi(payload["gruppi"])
    _write_anomalie_config(existing)
    log_action(request, "anomalie_config_campi_controllo", "anomalie", {
        "regole": {k: v["modo"] for k, v in nuovi.items()},
    })
    return JsonResponse({"success": True, "campi": nuovi})


@login_required
@csrf_protect
@require_POST
def api_anomalie_config_logo_reset(request):
    """Rimuove il logo personalizzato e ripristina quello di default."""
    if not _can_manage_anomalie_config(request):
        return JsonResponse({"success": False, "error": "Permesso negato"}, status=403)
    logo_dir = Path(settings.MEDIA_ROOT) / "anomalie_logo"
    for f in logo_dir.glob("menu_logo.*"):
        f.unlink(missing_ok=True)
    _save_anomalie_menu_logo("")
    return JsonResponse({"success": True})


@login_required
@ensure_csrf_cookie
@con_guida
def apertura_segnalazione_page(request):
    from .dettaglio_controllo import catalogo_per_pagina

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    display_name = (
        (legacy_user.nome if legacy_user else None)
        or request.user.get_full_name()
        or request.user.username
    )
    from .escalation_config import tempi_controllo

    context = {
        "page_title": "Apertura Segnalazione",
        "legacy_user": legacy_user,
        "username": display_name,
        "db_has_ordini": _has_table("ordini_produzione"),
        "db_has_anomalie": _has_table("anomalie"),
        "can_manage_config": _can_manage_anomalie_config(request),
        "config_lists_json": json.dumps(_load_anomalie_lists(), ensure_ascii=False),
        "controllo_tempi": tempi_controllo(),
        "dettaglio_catalogo_json": json.dumps(catalogo_per_pagina(), ensure_ascii=False),
        "campi_controllo_json": json.dumps(campi_controllo_per(request)),
        "legacy_user_id": _request_legacy_user_id(request),
    }
    return render(request, "anomalie/pages/apertura_segnalazione.html", context)


# ─────────────────────────────────────────────────────────────────────────────
# Copilota AI anomalie (Fase 2 - A3): triage PROPOSTO, l'operatore rivede e firma
# ─────────────────────────────────────────────────────────────────────────────


@login_required
@csrf_protect
@require_POST
def api_copilota_anomalia(request):
    """Proposta di triage AI per una segnalazione (read-only, NON salva nulla).

    Gate: serve almeno EDIT_ASSIGNED sulle anomalie (CAR/capocommessa o admin); i
    soli lettori sono esclusi. Endpoint protetto -> JSON 403, mai redirect HTML.
    I valori proposti sono validati contro le liste reali (_load_anomalie_lists).
    """
    if not _access_level_at_least(
        _request_anomalie_global_access_level(request), AnomalieAccessLevel.EDIT_ASSIGNED
    ):
        return JsonResponse({"error": "forbidden"}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except Exception:
        payload = {}
    descrizione = ""
    if isinstance(payload, dict):
        descrizione = str(payload.get("descrizione") or "").strip()
    if not descrizione:
        return JsonResponse({"error": "descrizione mancante"}, status=400)

    from anomalie.ai_copilota import proponi_triage_anomalia

    lists = _load_anomalie_lists()
    proposta = proponi_triage_anomalia(
        descrizione=descrizione,
        stati_superficie=lists.get("stati_superficie") or [],
        avanzamenti=lists.get("avanzamenti") or [],
    )
    return JsonResponse({"success": True, "proposta": proposta})


# ─────────────────────────────────────────────────────────────────────────────
# Scheda qualita' (classificazione NC) + proposta AI
# ─────────────────────────────────────────────────────────────────────────────


def _scheda_request_payload(request) -> dict:
    if request.method == "GET":
        return {"local_id": request.GET.get("local_id")}
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _scheda_legacy_row(data: dict):
    """(local_id, riga legacy) dal payload; riga None se l'anomalia non esiste."""
    try:
        local_id = int(str(data.get("local_id") or "").split(":")[-1])
    except (TypeError, ValueError):
        return None, None
    from anomalie.qualita_service import legacy_row
    return local_id, legacy_row(local_id)


@login_required
def api_anomalie_qualita(request):
    """GET: scheda qualita' dell'anomalia (creata al primo accesso) + liste scelte.
    POST: salva la classificazione e rivaluta la registrazione nel registro NC.

    La scheda resta modificabile anche ad anomalia chiusa: la classificazione
    qualita' spesso si completa dopo la chiusura operativa.
    """
    if request.method not in ("GET", "POST"):
        return _json_error("Metodo non consentito", status=405)
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile", status=503)
    data = _scheda_request_payload(request)
    local_id, row = _scheda_legacy_row(data)
    if local_id is None:
        return _json_error("local_id obbligatorio", status=400)
    if row is None:
        return _json_error("Anomalia non trovata", status=404)
    op_id = str(row.get("ex_op_nominativo") or "")
    if not _can_view_anomalie_for_op(request, op_id):
        return _json_error("Permesso negato", status=403)

    from anomalie import qualita_service as qs

    if request.method == "POST":
        if not _can_edit_anomalie_for_op(request, op_id):
            return _json_error("Permesso negato: non autorizzato a modificare questo OP", status=403)
        with transaction.atomic():
            scheda, _ = qs.get_or_create_scheda(local_id, row=row)
            errori = qs.applica_modifiche(scheda, data, user=request.user)
            if errori:
                return JsonResponse({"success": False, "error": " ".join(errori)}, status=400)
        try:
            from ai_assistant.apprendimento import registra_decisione

            registra_decisione(modulo="anomalie", azione="classificazione", oggetto_ref=local_id, user=request.user, decisione={
                "tipo_difetto": scheda.tipo_difetto.nome if scheda.tipo_difetto_id else "", "gravita": scheda.gravita,
            })
        except Exception:  # noqa: BLE001
            logger.exception("Decisione classificazione non registrata")
        try:
            log_action(request, "anomalia_scheda_qualita", "anomalie", {
                "local_id": local_id, "op_id": op_id,
            })
        except Exception:
            logger.exception("api_anomalie_qualita: registro attività non scritto")
        return JsonResponse({"success": True, "scheda": qs.serializza(scheda)})

    with transaction.atomic():
        scheda, _ = qs.get_or_create_scheda(local_id, row=row)
        qs.aggiorna_automatici(scheda, row)
    return JsonResponse({
        "success": True,
        "scheda": qs.serializza(scheda),
        "scelte": qs.scelte(),
        "can_edit": _can_edit_anomalie_for_op(request, op_id),
    })


@login_required
@csrf_protect
@require_POST
def api_anomalie_qualita_copilota(request):
    """Proposta AI di tipo difetto, gravita' e causa probabile (NON salva nulla)."""
    if not _access_level_at_least(
        _request_anomalie_global_access_level(request), AnomalieAccessLevel.EDIT_ASSIGNED
    ):
        return JsonResponse({"error": "forbidden"}, status=403)
    data = _scheda_request_payload(request)
    local_id, row = _scheda_legacy_row(data)
    if row is None:
        return _json_error("Anomalia non trovata", status=404)
    descrizione = str(data.get("descrizione") or row.get("descrizione") or "").strip()
    if not descrizione:
        return _json_error("descrizione mancante", status=400)

    from anomalie.ai_copilota import proponi_classificazione_qualita
    from anomalie.quality_models import AnomaliaSchedaQualita, AnomaliaTipoDifetto

    scheda = AnomaliaSchedaQualita.objects.filter(anomalia_id=local_id).first()
    proposta = proponi_classificazione_qualita(
        descrizione=descrizione,
        note=str(data.get("note") or row.get("note_capocommessa") or ""),
        part_number=scheda.part_number if scheda else "",
        anomalia_id=local_id,
        tipi_difetto=list(AnomaliaTipoDifetto.objects.filter(attivo=True).values_list("id", "nome")),
        gravita=AnomaliaSchedaQualita.Gravita.choices,
    )
    try:
        from ai_assistant.apprendimento import registra_proposta

        tipo = AnomaliaTipoDifetto.objects.filter(pk=proposta.get("tipo_difetto")).values_list("nome", flat=True).first()
        registra_proposta(modulo="anomalie", azione="classificazione", oggetto_ref=local_id,
                          proposta={"tipo_difetto": tipo or "", "gravita": proposta.get("gravita") or ""}, user=request.user)
    except Exception:  # noqa: BLE001 - l'apprendimento non blocca la proposta
        logger.exception("Proposta classificazione non registrata")
    return JsonResponse({"success": True, "proposta": proposta})


# ─────────────────────────────────────────────────────────────────────────────
# Export CSV anomalie
# ─────────────────────────────────────────────────────────────────────────────


class _Echo:
    def write(self, value):
        return value


@login_required
def export_anomalie_csv(request):
    """Scarica le anomalie in formato CSV."""
    if not _can_export_anomalie(request):
        return HttpResponse("Permesso negato.", status=403)
    if not _has_table("anomalie"):
        return HttpResponse("Tabella anomalie non disponibile.", status=503)

    cols = legacy_table_columns("anomalie")
    wanted = [c for c in ["id", "ex_op_nominativo", "seriale", "descrizione",
                           "note_capocommessa", "numero_rdc", "avanzamento",
                           "created_datetime", "modified_datetime", "sharepoint_item_id"] if c in cols]
    if not wanted:
        wanted = list(cols)[:10]
    quoted_wanted = _quoted_columns(wanted)
    with connections["default"].cursor() as cur:
        cur.execute(f"SELECT TOP 5000 {quoted_wanted} FROM anomalie ORDER BY id DESC")
        rows_data = cur.fetchall()

    log_action(
        request,
        "export_csv",
        "anomalie",
        {
            "rows": len(rows_data),
            "filters": {"mode": "all", "limit": 5000},
        },
    )

    def stream():
        writer = safe_csv_writer(_Echo())
        yield writer.writerow(wanted)
        for row in rows_data:
            yield writer.writerow([str(v) if v is not None else "" for v in row])

    resp = StreamingHttpResponse(bom_first(stream()), content_type=CSV_CONTENT_TYPE)
    resp["Content-Disposition"] = 'attachment; filename="anomalie.csv"'
    return resp


# ─────────────────────────────────────────────────────────────────────────────
# Statistiche anomalie
# ─────────────────────────────────────────────────────────────────────────────


@login_required
@con_guida
def anomalie_statistiche_page(request):
    """Pagina statistiche ed estrazioni anomalie."""
    context = {
        "page_title": "Statistiche Anomalie",
        "db_has_anomalie": _has_table("anomalie"),
        "can_manage_config": _can_manage_anomalie_config(request),
    }
    return render(request, "anomalie/pages/anomalie_statistiche.html", context)


def _anomalie_scope_where(request) -> tuple[list[str], list]:
    """Filtro di visibilità sulle righe di ``anomalie`` per lo scope dell'utente.

    Stessa regola dell'elenco OP (``api_db_ordini``): ALL vede tutto, ASSIGNED
    solo gli OP in cui è capocommessa/CAR, OWN_ANOMALIE solo gli OP su cui ha
    aperto almeno un'anomalia. Statistiche, ricerca e contatore della home
    passano da qui, così il numero coincide con quello dell'elenco.
    Con il sistema dei ruoli: gli OP che ``_ordini_payload`` (Gestione) mostra.
    """
    from core.permessi import sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        if bool(getattr(request.user, "is_superuser", False)) or (
            _ambito_anomalie(request, "vedere") is None or _ambito_anomalie(request, "modificare") is None
        ):
            return [], []
        titoli = sorted({
            str(r["id"]).lower() for r in _ordini_payload(request, per_apertura=False) if r.get("id") not in ("", "—")
        })
        if not titoli:
            return ["1=0"], []
        return [
            f"LOWER(CAST(ex_op_nominativo AS NVARCHAR(200))) IN ({', '.join(['%s'] * len(titoli))})"
        ], titoli
    scope = _request_anomalie_list_scope(request)
    if scope == AnomalieListScope.ALL:
        return [], []
    if connections["default"].vendor == "sqlite":
        op_id = f"CAST(op.{OP_ITEM_ID_COL} AS INTEGER)"
    else:
        op_id = f"TRY_CAST(op.{OP_ITEM_ID_COL} AS INT)"
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if (
        scope == AnomalieListScope.OWN_ANOMALIE
        and legacy_user
        and "created_by_user_id" in (legacy_table_columns("anomalie") or set())
    ):
        return [
            "op_lookup_id IN (SELECT a_own.op_lookup_id FROM anomalie a_own "
            "WHERE a_own.created_by_user_id = %s)"
        ], [legacy_user.id]
    user_name = _current_user_identity(request)["name"]
    if not user_name or (scope == AnomalieListScope.OWN_ANOMALIE and not legacy_user):
        return ["1=0"], []
    return [
        f"op_lookup_id IN (SELECT {op_id} FROM ordini_produzione op "
        "WHERE op.capocomessa LIKE %s OR op.incaricato LIKE %s)"
    ], [f"%{user_name}%", f"%{user_name}%"]


def conta_anomalie_aperte_visibili(request) -> int:
    """Anomalie aperte che l'utente vede nell'elenco: il numero della home."""
    if not _has_table("anomalie"):
        return 0
    where_parts, params = _anomalie_scope_where(request)
    where_parts = ["COALESCE(chiudere, 0) = 0", *where_parts]
    rows = _fetch_all_dict(f"SELECT COUNT(*) AS n FROM anomalie WHERE {' AND '.join(where_parts)}", params or None)
    return int((rows or [{"n": 0}])[0]["n"])


def _statistiche_where(request, cols: set[str]) -> tuple[list[str], list]:
    """Costruisce i frammenti WHERE condivisi tra statistiche, ricerca ed export."""
    da = request.GET.get("da", "").strip()
    a_val = request.GET.get("a", "").strip()
    avanzamento = request.GET.get("avanzamento", "").strip()
    capocommessa = request.GET.get("capocommessa", "").strip()
    stato = request.GET.get("stato", "").strip().lower()          # "", "aperte", "chiuse"
    rdc = request.GET.get("rdc", "").strip().lower()              # "", "si", "no"
    segnalazione = request.GET.get("segnalazione", "").strip().lower()
    recuperato = request.GET.get("recuperato", "").strip().lower()  # "", "si", "no"
    q = request.GET.get("q", "").strip()

    where_parts: list[str] = []
    params: list = []

    if da and "created_datetime" in cols:
        where_parts.append("created_datetime >= %s")
        params.append(da)
    if a_val and "created_datetime" in cols:
        where_parts.append("created_datetime < %s")
        params.append(a_val + "T23:59:59")
    if avanzamento and "avanzamento" in cols:
        where_parts.append("avanzamento = %s")
        params.append(avanzamento)
    if capocommessa and "ex_op_nominativo" in cols:
        where_parts.append("ex_op_nominativo = %s")
        params.append(capocommessa)
    if stato == "aperte":
        where_parts.append("COALESCE(chiudere, 0) = 0")
    elif stato == "chiuse":
        where_parts.append("COALESCE(chiudere, 0) = 1")
    if rdc == "si" and "aprire_rdc" in cols:
        where_parts.append("COALESCE(aprire_rdc, 0) = 1")
    elif rdc == "no" and "aprire_rdc" in cols:
        where_parts.append("COALESCE(aprire_rdc, 0) = 0")
    if segnalazione == "si" and "segnalare_cliente" in cols:
        where_parts.append("COALESCE(segnalare_cliente, 0) = 1")
    elif segnalazione == "no" and "segnalare_cliente" in cols:
        where_parts.append("COALESCE(segnalare_cliente, 0) = 0")
    # Tessera «Pezzi recuperati»: stessa condizione del suo conteggio.
    if recuperato == "si" and "pezzo_recuperato" in cols:
        where_parts.append("COALESCE(pezzo_recuperato, 0) = 1")
    elif recuperato == "no" and "pezzo_recuperato" in cols:
        where_parts.append("COALESCE(pezzo_recuperato, 0) = 0")
    if q:
        text_cols = [c for c in ("seriale", "descrizione", "ex_op_nominativo", "note_capocommessa", "numero_rdc") if c in cols]
        if text_cols:
            like = "%" + q + "%"
            ors = " OR ".join(f"{_quote_identifier(c)} LIKE %s" for c in text_cols)
            where_parts.append("(" + ors + ")")
            params.extend([like] * len(text_cols))
    scope_parts, scope_params = _anomalie_scope_where(request)
    return where_parts + scope_parts, params + scope_params


def _capocommessa_per_op(op_titles) -> dict[str, str]:
    """{titolo OP in minuscolo: capocommessa} da ordini_produzione."""
    titoli = sorted({str(t).strip() for t in op_titles if str(t or "").strip()})
    if not titoli or not _has_table("ordini_produzione"):
        return {}
    out: dict[str, str] = {}
    for i in range(0, len(titoli), 500):
        chunk = titoli[i:i + 500]
        ph = ",".join(["%s"] * len(chunk))
        for r in _fetch_all_dict(f"SELECT title, capocomessa FROM ordini_produzione WHERE title IN ({ph})", chunk):
            out[str(r.get("title") or "").strip().lower()] = str(r.get("capocomessa") or "").strip()
    return out


def _tempi_statistiche(rows: list[dict]) -> dict:
    from anomalie.tempi_service import riepilogo, tempi_per_anomalie

    capi = _capocommessa_per_op(r.get("ex_op_nominativo") for r in rows)
    gruppi = {int(r["id"]): capi.get(str(r.get("ex_op_nominativo") or "").strip().lower(), "") for r in rows}
    return riepilogo(tempi_per_anomalie(rows), gruppi=gruppi)


@login_required
def api_anomalie_statistiche(request):
    """Statistiche aggregate anomalie con filtri opzionali."""
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile.", 503)

    cols = set(legacy_table_columns("anomalie"))
    where_parts, params = _statistiche_where(request, cols)

    def _where(extra: str = "") -> str:
        parts = list(where_parts) + ([extra] if extra else [])
        return ("WHERE " + " AND ".join(parts)) if parts else ""

    def _count(extra: str = "") -> int:
        return int((_fetch_all_dict(f"SELECT COUNT(*) AS n FROM anomalie {_where(extra)}", params) or [{"n": 0}])[0]["n"])

    totale = _count()
    chiuse = _count("COALESCE(chiudere, 0) = 1")
    # Stessa condizione del filtro «aperte» della ricerca (prima «totale - chiuse»).
    aperte = _count("COALESCE(chiudere, 0) = 0")
    rdc_aperti = _count("COALESCE(aprire_rdc, 0) = 1") if "aprire_rdc" in cols else 0
    segnalazioni = _count("COALESCE(segnalare_cliente, 0) = 1") if "segnalare_cliente" in cols else 0
    recuperati = _count("COALESCE(pezzo_recuperato, 0) = 1") if "pezzo_recuperato" in cols else 0
    in_attesa = 0
    if "avanzamento" in cols:
        params_attesa = list(params) + ["In attesa"]
        in_attesa = int(
            (_fetch_all_dict(f"SELECT COUNT(*) AS n FROM anomalie {_where('avanzamento = %s')}", params_attesa) or [{"n": 0}])[0]["n"]
        )

    # Tempo medio di gestione (giorni) per le anomalie chiuse: modified - created.
    tempo_medio_giorni = None
    if {"created_datetime", "modified_datetime", "chiudere"} <= cols:
        try:
            row = _fetch_all_dict(
                f"SELECT AVG(CAST(DATEDIFF(hour, created_datetime, modified_datetime) AS float)) AS h "
                f"FROM anomalie {_where('COALESCE(chiudere,0) = 1 AND modified_datetime IS NOT NULL')}",
                params,
            )
            if row and row[0].get("h") is not None:
                tempo_medio_giorni = round(float(row[0]["h"]) / 24.0, 1)
        except Exception:
            tempo_medio_giorni = None

    per_avanzamento: list[dict] = []
    if "avanzamento" in cols:
        per_avanzamento = _fetch_all_dict(
            f"SELECT COALESCE(avanzamento, '(non specificato)') AS avanzamento, COUNT(*) AS n "
            f"FROM anomalie {_where()} GROUP BY avanzamento ORDER BY n DESC",
            params,
        )

    per_mese: list[dict] = []
    if "created_datetime" in cols:
        try:
            per_mese = _fetch_all_dict(
                f"SELECT FORMAT(created_datetime, 'yyyy-MM') AS mese, COUNT(*) AS n "
                f"FROM anomalie {_where()} "
                f"GROUP BY FORMAT(created_datetime, 'yyyy-MM') ORDER BY mese DESC",
                params,
            )
        except Exception:
            per_mese = []

    # Top OP (nominativo) con più anomalie nel filtro corrente.
    per_op: list[dict] = []
    if "ex_op_nominativo" in cols:
        try:
            per_op = _fetch_all_dict(
                f"SELECT TOP 15 COALESCE(ex_op_nominativo, '(non specificato)') AS op, "
                f"COUNT(*) AS n, "
                f"SUM(CASE WHEN COALESCE(chiudere,0)=1 THEN 1 ELSE 0 END) AS chiuse "
                f"FROM anomalie {_where()} GROUP BY ex_op_nominativo ORDER BY n DESC",
                params,
            )
        except Exception:
            per_op = _fetch_all_dict(
                f"SELECT COALESCE(ex_op_nominativo, '(non specificato)') AS op, COUNT(*) AS n, 0 AS chiuse "
                f"FROM anomalie {_where()} GROUP BY ex_op_nominativo ORDER BY n DESC",
                params,
            )[:15]

    avanzamenti_list: list[str] = []
    if "avanzamento" in cols:
        avanzamenti_list = [
            str(r["avanzamento"])
            for r in _fetch_all_dict(
                "SELECT DISTINCT avanzamento FROM anomalie "
                "WHERE avanzamento IS NOT NULL AND avanzamento != '' ORDER BY avanzamento"
            )
        ]

    capocommessa_list: list[str] = []
    if "ex_op_nominativo" in cols:
        # Solo gli OP che l'utente può vedere: la tendina non deve elencare quelli altrui.
        scope_parts, scope_params = _anomalie_scope_where(request)
        scope_sql = "".join(f" AND {p}" for p in scope_parts)
        capocommessa_list = [
            str(r["ex_op_nominativo"])
            for r in _fetch_all_dict(
                "SELECT DISTINCT ex_op_nominativo FROM anomalie "
                f"WHERE ex_op_nominativo IS NOT NULL AND ex_op_nominativo != ''{scope_sql} ORDER BY ex_op_nominativo",
                scope_params or None,
            )
        ]

    # Pareto qualita' (schede): ristretto alle anomalie del filtro corrente.
    qualita = None
    try:
        from anomalie.qualita_service import pareto
        ids = None
        if where_parts:
            ids = [int(r["id"]) for r in _fetch_all_dict(f"SELECT id FROM anomalie {_where()}", params)]
        qualita = pareto(ids)
    except Exception:
        logger.warning("statistiche anomalie: pareto qualita' non disponibile", exc_info=True)

    # Tempi (giorni lavorativi) delle anomalie del filtro, per capocommessa dell'OP.
    tempi = None
    if "created_datetime" in cols:
        try:
            tempi = _tempi_statistiche(
                _fetch_all_dict(f"SELECT id, created_datetime, ex_op_nominativo FROM anomalie {_where()}", params)
            )
        except Exception:
            logger.warning("statistiche anomalie: tempi non disponibili", exc_info=True)

    return JsonResponse({
        "qualita": qualita,
        "tempi": tempi,
        "totale": totale,
        "aperte": aperte,
        "chiuse": chiuse,
        "rdc_aperti": rdc_aperti,
        "segnalazioni": segnalazioni,
        "recuperati": recuperati,
        "in_attesa": in_attesa,
        "tempo_medio_giorni": tempo_medio_giorni,
        "per_avanzamento": [dict(r) for r in per_avanzamento],
        "per_mese": [dict(r) for r in per_mese],
        "per_op": [dict(r) for r in per_op],
        "avanzamenti_disponibili": avanzamenti_list,
        "capocommessa_disponibili": capocommessa_list,
    })


@login_required
def api_anomalie_ricerca(request):
    """Tabella di ricerca dettaglio anomalie, paginata, con gli stessi filtri delle statistiche."""
    if not _has_table("anomalie"):
        return _json_error("Tabella anomalie non disponibile.", 503)

    cols = set(legacy_table_columns("anomalie"))
    where_parts, params = _statistiche_where(request, cols)
    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""

    try:
        page = max(1, int(request.GET.get("page", "1")))
    except ValueError:
        page = 1
    page_size = 25
    offset = (page - 1) * page_size

    totale = int((_fetch_all_dict(f"SELECT COUNT(*) AS n FROM anomalie {where_clause}", params) or [{"n": 0}])[0]["n"])

    wanted = [
        c for c in (
            "id", "ex_op_nominativo", "seriale", "descrizione",
            "avanzamento", "numero_rdc", "aprire_rdc", "segnalare_cliente",
            "chiudere", "created_datetime", "modified_datetime",
        )
        if c in cols
    ]
    quoted = _quoted_columns(wanted)
    order_col = "id" if "id" in cols else wanted[0]
    sql = (
        f"SELECT {quoted} FROM anomalie {where_clause} "
        f"ORDER BY {_quote_identifier(order_col)} DESC "
        f"OFFSET %s ROWS FETCH NEXT %s ROWS ONLY"
    )
    try:
        rows = _fetch_all_dict(sql, list(params) + [offset, page_size])
    except Exception:
        # Fallback per backend senza OFFSET/FETCH (es. SQLite in dev).
        sql_lim = f"SELECT {quoted} FROM anomalie {where_clause} ORDER BY {_quote_identifier(order_col)} DESC LIMIT %s OFFSET %s"
        rows = _fetch_all_dict(sql_lim, list(params) + [page_size, offset])

    def _clean(r: dict) -> dict:
        out = {}
        for k, v in r.items():
            out[k] = v.isoformat() if hasattr(v, "isoformat") else v
        return out

    return JsonResponse({
        "totale": totale,
        "page": page,
        "page_size": page_size,
        "pages": (totale + page_size - 1) // page_size if totale else 0,
        "righe": [_clean(r) for r in rows],
    })


@login_required
def export_anomalie_csv_filtrato(request):
    """Export CSV anomalie con filtri (da, a, avanzamento, capocommessa)."""
    if not _can_export_anomalie(request):
        return HttpResponse("Permesso negato.", status=403)
    if not _has_table("anomalie"):
        return HttpResponse("Tabella anomalie non disponibile.", status=503)

    cols_all = legacy_table_columns("anomalie")
    wanted = [
        c for c in [
            "id", "ex_op_nominativo", "seriale", "descrizione",
            "note_capocommessa", "numero_rdc", "avanzamento",
            "chiudere", "created_datetime", "modified_datetime",
        ]
        if c in cols_all
    ] or list(cols_all)[:10]

    where_parts, params = _statistiche_where(request, set(cols_all))
    where_clause = ("WHERE " + " AND ".join(where_parts)) if where_parts else ""
    quoted_wanted = _quoted_columns(wanted)
    sql = f"SELECT TOP 5000 {quoted_wanted} FROM anomalie {where_clause} ORDER BY id DESC"
    with connections["default"].cursor() as cur:
        cur.execute(sql, params)
        rows_data = cur.fetchall()

    log_action(
        request,
        "export_csv",
        "anomalie",
        {
            "rows": len(rows_data),
            "filters": {k: request.GET.get(k, "") for k in ("da", "a", "avanzamento", "capocommessa", "stato", "rdc", "segnalazione", "q")},
            "limit": 5000,
        },
    )

    def stream():
        writer = safe_csv_writer(_Echo())
        yield writer.writerow(wanted)
        for row in rows_data:
            yield writer.writerow([str(v) if v is not None else "" for v in row])

    resp = StreamingHttpResponse(bom_first(stream()), content_type=CSV_CONTENT_TYPE)
    resp["Content-Disposition"] = 'attachment; filename="anomalie_export.csv"'
    return resp


# ─────────────────────────────────────────────────────────────────────────────
# Report riepilogativo OP
# ─────────────────────────────────────────────────────────────────────────────

_REPORT_TEMPLATE_FILENAME = "anomalie_report_template.html"
_REPORT_TEMPLATE_MAX_SIZE = 512 * 1024  # 512 KB
_REPORT_REQUIRED_PLACEHOLDER_GROUPS = [
    ("{{ op.id }}", "{{ anomalia.seriale }}", "{{ anomalia.descrizione }}"),
    ("{{ anomalia.id }}", "{{ anomalia.seriale }}", "{{ anomalia.descrizione }}"),
]
_EXTERNAL_SCRIPT_RE = re.compile(r'<script[^>]+src\s*=\s*["\']https?://', re.IGNORECASE)
# SEC: il template OP viene reso col motore Django e servito a qualsiasi utente che
# apre il report; un caricatore (anche legacy-admin non superuser) potrebbe iniettare
# script che colpiscono utenti più privilegiati. Si bloccano in validazione TUTTI gli
# <script> (inline o esterni), gli handler di evento on*= e gli URI javascript:/data:
# (i placeholder {{ }} restano consentiti e i dati sono comunque auto-escapati).
_ANY_SCRIPT_RE = re.compile(r'<\s*script', re.IGNORECASE)
_EVENT_HANDLER_RE = re.compile(r'<[^>]*\son\w+\s*=', re.IGNORECASE)
_DANGEROUS_URI_RE = re.compile(r'(?:href|src|action|formaction)\s*=\s*["\']?\s*(?:javascript|data|vbscript):', re.IGNORECASE)


ANOMALIE_REPORT_TEMPLATE_SITECONFIG_KEY = "anomalie_report_template_html"


def _report_template_path() -> Path:
    """File storico del modello Report OP (dentro la release: NON sopravvive ai deploy).

    Resta solo come sorgente di import una tantum verso il DB.
    """
    return _repo_root() / "config" / _REPORT_TEMPLATE_FILENAME


def _report_template_row():
    """Riga SiteConfig del modello Report OP; la crea importando il vecchio file se esiste.

    Valore vuoto = nessun modello personalizzato (si usa il default).
    """
    from core.models import SiteConfig

    try:
        return SiteConfig.objects.get(chiave=ANOMALIE_REPORT_TEMPLATE_SITECONFIG_KEY)
    except SiteConfig.DoesNotExist:
        pass
    except DatabaseError:
        return None
    legacy = _report_template_path()
    try:
        content = legacy.read_text(encoding="utf-8") if legacy.exists() else ""
    except Exception:
        logger.exception("[anomalie] modello report storico non leggibile: %s", legacy)
        content = ""
    if not content:
        return None
    try:
        row, _ = SiteConfig.objects.get_or_create(
            chiave=ANOMALIE_REPORT_TEMPLATE_SITECONFIG_KEY,
            defaults={"valore": content, "descrizione": "Modello HTML del Report OP anomalie"},
        )
    except DatabaseError:
        return None
    logger.info("[anomalie] modello report importato nel DB da %s", legacy)
    return row


def _save_report_template(content: str) -> None:
    from core.models import SiteConfig

    if not SiteConfig.set(ANOMALIE_REPORT_TEMPLATE_SITECONFIG_KEY, content, "Modello HTML del Report OP anomalie"):
        raise RuntimeError("Impossibile salvare il modello report nel database")


def _default_report_template_path() -> Path:
    return _repo_root() / "django_app" / "anomalie" / "templates" / "anomalie" / "pages" / "report_segnalazione.html"


def _load_report_template() -> str | None:
    row = _report_template_row()
    return (row.valore or None) if row is not None else None


def _validate_report_template(content: bytes, filename: str) -> list[str]:
    """Valida un template HTML per il report riepilogativo OP."""
    errors: list[str] = []
    if not filename.lower().endswith(".html"):
        errors.append("Sono accettati solo file .html.")
    if len(content) > _REPORT_TEMPLATE_MAX_SIZE:
        errors.append("Il file supera il limite di 512 KB.")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        errors.append("Il file deve essere in formato UTF-8.")
        return errors
    has_required_group = any(all(placeholder in text for placeholder in group) for group in _REPORT_REQUIRED_PLACEHOLDER_GROUPS)
    if not has_required_group:
        errors.append(
            "Il template deve includere i placeholder del report OP "
            "({{ op.id }}, {{ anomalia.seriale }}, {{ anomalia.descrizione }}) "
            "oppure quelli legacy della singola anomalia."
        )
    if _ANY_SCRIPT_RE.search(text):
        errors.append("Il template non può contenere tag <script> (né inline né esterni).")
    if _EVENT_HANDLER_RE.search(text):
        errors.append("Il template non può contenere handler di evento inline (es. onclick=, onerror=).")
    if _DANGEROUS_URI_RE.search(text):
        errors.append("Il template non può contenere URI javascript:/data:/vbscript: in href/src.")
    return errors


def _report_default_template_response() -> HttpResponse:
    content = _default_report_template_path().read_text(encoding="utf-8")
    response = HttpResponse(content, content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="report_default_op.html"'
    return response


def _report_focus_anomaly_row(local_id: int) -> dict | None:
    rows = _fetch_all_dict(
        """
        SELECT TOP 1 id, op_lookup_id, ex_op_nominativo
        FROM anomalie
        WHERE id = %s
        """,
        [int(local_id)],
    )
    return rows[0] if rows else None


def _report_op_row(op_item_id: int | None, op_title: str | None) -> dict | None:
    if not _has_table("ordini_produzione"):
        return None

    sql = f"""
        SELECT TOP 1
            {OP_ITEM_ID_COL},
            title,
            part_number,
            incaricato,
            capocomessa,
            stato,
            in1text,
            created_datetime,
            modified_datetime
        FROM ordini_produzione
        WHERE {{where_clause}}
        ORDER BY id DESC
    """
    if op_item_id is not None:
        rows = _fetch_all_dict(sql.format(where_clause=f"TRY_CAST({OP_ITEM_ID_COL} AS INT) = %s"), [int(op_item_id)])
        if rows:
            return rows[0]
    if op_title:
        rows = _fetch_all_dict(sql.format(where_clause="title = %s"), [str(op_title)])
        if rows:
            return rows[0]
    return None


def _report_anomalie_rows(op_item_id: int | None, op_title: str | None) -> list[dict]:
    cols = set(legacy_table_columns("anomalie"))
    select_cols = [
        "id",
        "sharepoint_item_id",
        "ex_op_nominativo",
        "seriale",
        "descrizione",
        "note_capocommessa",
        "pezzo_recuperato",
        "aprire_rdc",
        "segnalare_cliente",
        "chiudere",
        "avanzamento",
    ]
    for optional_col in ("numero_rdc", "created_datetime", "modified_datetime"):
        if optional_col in cols:
            select_cols.append(optional_col)
    quoted_select_cols = _quoted_columns(select_cols)

    where_parts: list[str] = []
    params: list[object] = []
    if op_item_id is not None:
        where_parts.append("op_lookup_id = %s")
        params.append(int(op_item_id))
    if op_title:
        where_parts.append("ex_op_nominativo = %s")
        params.append(str(op_title))
    if not where_parts:
        return []

    sql = f"""
        SELECT {quoted_select_cols}
        FROM anomalie
        WHERE {" OR ".join(where_parts)}
        ORDER BY seriale, id
    """
    return _fetch_all_dict(sql, params)


def _report_datetime_text(value) -> str:
    """Data/ora leggibile per il report: le colonne sono scritte con SYSUTCDATETIME (UTC naive)."""
    if not isinstance(value, datetime):
        return str(value or "")
    if dj_tz.is_naive(value):
        value = value.replace(tzinfo=timezone.utc)
    return dj_tz.localtime(value).strftime("%d-%m-%Y %H:%M")


def _serialize_report_anomalia(row: dict) -> dict:
    local_id = int(row["id"]) if row.get("id") is not None else None
    attachments: list[dict] = []
    if local_id is not None:
        try:
            attachments = _list_attachments_for_local(local_id)
        except Exception:
            logger.exception("[anomalie] impossibile leggere allegati report local_id=%s", local_id)
            attachments = []

    data = {k: (str(v) if v is not None else "") for k, v in row.items()}
    data.update(
        {
            "created_datetime": _report_datetime_text(row.get("created_datetime")),
            "modified_datetime": _report_datetime_text(row.get("modified_datetime")),
            "local_id": local_id,
            "item_id": _display_item_id(row),
            "is_closed": bool(row.get("chiudere")),
            "aprire_rdc_bool": bool(row.get("aprire_rdc")),
            "segnalare_cliente_bool": bool(row.get("segnalare_cliente")),
            "pezzo_recuperato_bool": bool(row.get("pezzo_recuperato")),
            "attachments": attachments,
            "attachments_count": len(attachments),
        }
    )
    return data


def _render_op_report_pdf(request, context: dict) -> HttpResponse:
    """Genera il PDF del report OP dal contesto già costruito per la resa HTML."""
    try:
        from anomalie.services.report_pdf import build_op_report_pdf_bytes

        pdf_bytes = build_op_report_pdf_bytes(
            context.get("op") or {},
            context.get("report") or {},
            context.get("anomalie") or [],
            attachment_path_resolver=_attachment_file_path,
        )
    except Exception:
        logger.exception("[anomalie] generazione report PDF fallita")
        return HttpResponse("Generazione PDF non riuscita.", status=500)

    op_id = str((context.get("op") or {}).get("id") or "OP").strip() or "OP"
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", op_id).strip("_") or "OP"
    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="report_{safe_name}.pdf"'
    return resp


@login_required
def report_segnalazione_html(request):
    """Genera un report HTML stampabile per un OP e le sue anomalie collegate."""
    if request.GET.get("_tpl_default"):
        return _report_default_template_response()

    if not _has_table("anomalie"):
        return HttpResponse("Tabella anomalie non disponibile.", status=503)

    anomalia_id_raw = str(request.GET.get("id") or "").strip()
    op_item_id_raw = str(request.GET.get("op_item_id") or "").strip()
    op_title = _safe_text(request.GET.get("op_id"), 100)

    anomalia_id: int | None = None
    if anomalia_id_raw:
        try:
            anomalia_id = int(anomalia_id_raw)
        except ValueError:
            return HttpResponse("ID anomalia non valido.", status=400)

    op_item_id: int | None = None
    if op_item_id_raw:
        try:
            op_item_id = int(op_item_id_raw)
        except ValueError:
            return HttpResponse("OP item_id non valido.", status=400)

    if anomalia_id is None and op_item_id is None and not op_title:
        return HttpResponse("Parametro mancante: usa 'op_item_id', 'op_id' oppure 'id'.", status=400)

    focus_row = None
    if anomalia_id is not None:
        focus_row = _report_focus_anomaly_row(anomalia_id)
        if not focus_row:
            return HttpResponse("Anomalia non trovata.", status=404)
        if op_item_id is None:
            try:
                op_item_id = int(focus_row.get("op_lookup_id"))
            except (TypeError, ValueError):
                op_item_id = None
        op_title = op_title or _safe_text(focus_row.get("ex_op_nominativo"), 100)

    if op_item_id is None and op_title:
        op_item_id = _resolve_op_lookup_id(None, op_title)

    op_row = _report_op_row(op_item_id, op_title)
    if not op_title and op_row:
        op_title = _safe_text(op_row.get("title"), 100)

    rows = _report_anomalie_rows(op_item_id, op_title)
    if not rows and not op_row:
        return HttpResponse("Documento OP non trovato.", status=404)

    if not op_title and rows:
        op_title = _safe_text(rows[0].get("ex_op_nominativo"), 100)

    if op_title and not _can_view_anomalie_for_op(request, op_title):
        return HttpResponse("Permesso negato.", status=403)

    anomalie = [_serialize_report_anomalia(row) for row in rows]
    focus_anomalia = next((row for row in anomalie if row.get("local_id") == anomalia_id), None)
    if focus_anomalia is None and anomalie:
        focus_anomalia = anomalie[0]

    from anomalie.fasi import testo_car

    op = {
        "item_id": str((op_row or {}).get(OP_ITEM_ID_COL) or (op_item_id if op_item_id is not None else "") or ""),
        "id": str((op_row or {}).get("title") or op_title or ""),
        "pn": str((op_row or {}).get("part_number") or ""),
        "capo": str(_row_capocommessa(op_row or {}) or ""),
        "car": testo_car(op_title, str((op_row or {}).get("incaricato") or "")),
        "stato": str((op_row or {}).get("stato") or ""),
        "info": str((op_row or {}).get("in1text") or ""),
        "created_datetime": _report_datetime_text((op_row or {}).get("created_datetime")),
        "modified_datetime": _report_datetime_text((op_row or {}).get("modified_datetime")),
    }
    anomalie_aperte = sum(1 for row in anomalie if not row.get("is_closed"))
    total_attachments = sum(int(row.get("attachments_count") or 0) for row in anomalie)
    focus_attachments = [str(item.get("name") or "") for item in (focus_anomalia or {}).get("attachments", [])]
    context = {
        "op": op,
        "report": {
            "anomalie_totali": len(anomalie),
            "anomalie_aperte": anomalie_aperte,
            "anomalie_chiuse": max(len(anomalie) - anomalie_aperte, 0),
            "allegati_totali": total_attachments,
            "generated_at": dj_tz.localtime(dj_tz.now()).strftime("%d-%m-%Y %H:%M"),
            "focus_local_id": anomalia_id or "",
        },
        "anomalie": anomalie,
        "anomalia": focus_anomalia or {"id": "", "seriale": "", "descrizione": ""},
        "allegati": focus_attachments,
    }

    # Variante PDF: stessa fonte dati della resa HTML, veste sobria archiviabile.
    # Ignora il template HTML personalizzato (il PDF usa il layout strutturato
    # condiviso del portale, non il markup libero).
    if str(request.GET.get("format") or "").strip().lower() == "pdf":
        return _render_op_report_pdf(request, context)

    custom_tpl = _load_report_template()
    if custom_tpl:
        from django.template import Context
        try:
            html = _restricted_report_engine().from_string(custom_tpl).render(Context(context, autoescape=True))
            response = HttpResponse(html)
            # SEC (audit B5): il markup caricato non esegue script sull'origin del portale.
            response["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
            )
            return response
        except Exception as exc:
            logger.warning("Errore rendering template report personalizzato: %s", exc)
            # Fallback al template di default

    return render(request, "anomalie/pages/report_segnalazione.html", context)


_REPORT_TEMPLATE_SAFE_TAGS = (
    "autoescape", "comment", "cycle", "filter", "firstof", "for", "if", "ifchanged",
    "now", "regroup", "spaceless", "templatetag", "verbatim", "widthratio", "with",
)
_REPORT_ENGINE = None


def _restricted_report_engine():
    """Motore per il template report caricato da un gestore (audit B5).

    Solo filtri e tag di presentazione: niente ``{% debug %}`` (stampa il
    contesto), ``{% load %}`` (librerie arbitrarie), ``{% include %}``/
    ``{% extends %}`` (altri template del portale) né ``{% url %}``/``csrf_token``.
    """
    global _REPORT_ENGINE
    if _REPORT_ENGINE is None:
        from django.template import Engine, Library
        from django.template import defaulttags

        safe_tags = Library()
        for name in _REPORT_TEMPLATE_SAFE_TAGS:
            safe_tags.tags[name] = defaulttags.register.tags[name]
        from django.template.library import import_library

        engine = Engine(libraries={}, autoescape=True, debug=False)
        # Engine aggiunge sempre defaulttags/loader_tags: si sostituisce l'elenco.
        engine.template_builtins = [import_library("django.template.defaultfilters"), safe_tags]
        engine.template_libraries = {}
        _REPORT_ENGINE = engine
    return _REPORT_ENGINE


# ─────────────────────────────────────────────────────────────────────────────
# Configurazione template report
# ─────────────────────────────────────────────────────────────────────────────


@login_required
@csrf_protect
def api_anomalie_config_report_template(request):
    """GET: stato template report. POST action=upload: carica nuovo. POST action=reset: ripristina default."""
    if not _can_manage_anomalie_config(request):
        return JsonResponse({"error": "Permesso negato"}, status=403)

    if request.method == "GET":
        row = _report_template_row()
        if row is not None and row.valore:
            return JsonResponse({
                "has_custom": True,
                "size": len(row.valore.encode("utf-8")),
                "modified": dj_tz.localtime(row.updated_at).strftime("%d-%m-%Y %H:%M"),
            })
        return JsonResponse({"has_custom": False})

    if request.method == "POST":
        action = request.POST.get("action", "upload")
        if action == "reset":
            # Valore vuoto (non riga cancellata): così il vecchio file non viene reimportato.
            _save_report_template("")
            log_action(request, "anomalie_report_template_reset", "Template report ripristinato al default")
            return JsonResponse({"success": True, "message": "Template ripristinato al default."})

        file_obj = request.FILES.get("template")
        if not file_obj:
            return JsonResponse({"success": False, "errors": ["Nessun file caricato."]})

        content = file_obj.read()
        errors = _validate_report_template(content, file_obj.name)
        if errors:
            return JsonResponse({"success": False, "errors": errors})

        _save_report_template(content.decode("utf-8"))
        log_action(request, "anomalie_report_template_upload", f"Template report aggiornato: {file_obj.name}")
        return JsonResponse({"success": True, "message": f"Template '{file_obj.name}' caricato correttamente."})

    return _json_error("Metodo non supportato.", 405)
