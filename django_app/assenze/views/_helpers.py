"""Viste del modulo Assenze — Funzioni e costanti condivise dai pilastri del modulo (un solo punto di lookup per i test).

Spacchettamento di ``assenze/views.py`` (18/10/2026): le funzioni condivise stanno in
``_helpers`` e si chiamano ``_helpers.nome`` così i test patchano un solo punto.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone as dt_timezone
import requests
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import connections, transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from config.env_config import get_first_env_value
from core.csv_export import CSV_CONTENT_TYPE, bom_first, safe_csv_writer
from core.acl import user_can_modulo_action
from core.caporeparto_utils import resolve_caporeparto_legacy_user

from core.audit import log_action
from core.graph_utils import acquire_graph_token, is_placeholder_value
from core.legacy_utils import get_legacy_user, legacy_table_columns, legacy_table_has_column
from core.permessi import decisione, sistema_ruoli_attivo

from ..constants import (
    AUTO_FINE_MINUTI,
    TIPI_ASSENZA_STORAGE,
    TIPI_ASSENZA_UI,
    SHORTCUT_PRESETS,
    SHORTCUT_CUSTOM,
    PERMESSO_MIN_MINUTES,
)
from core import naming
from django.http import StreamingHttpResponse

logger = logging.getLogger(__name__)

MODULO = "assenze"
_SYNC_PULL_LAST_TS_KEY = "assenze:sync_pull:last_ts"
_SP_PUSH_LOCK_KEY = "assenze:sp_push:lock"
_SP_PUSH_LOCK_TTL = 300
_SP_PUSH_BATCH = 50
_SP_MOTIVAZIONI_CACHE_KEY = "assenze:sp_motivazioni"
_SP_MOTIVAZIONI_CACHE_TTL = 2 * 60 * 60
_SELECT_RE = re.compile(r"^\s*SELECT\s", re.IGNORECASE)
_SELECT_DISTINCT_RE = re.compile(r"^\s*SELECT\s+DISTINCT\s", re.IGNORECASE)

_TIPI_UI = set(TIPI_ASSENZA_UI)
_TIPI_STORAGE = set(TIPI_ASSENZA_STORAGE)
_CERTIFICA_PRESENZA_MARKER = "[CERTIFICA_PRESENZA]"
_CONSENSI = {"In attesa", "Approvato", "Rifiutato", "Bozza", "Programmato"}
_MOD_TO_CONSENSO = {"0": "Approvato", "1": "Rifiutato", "2": "In attesa", "3": "Bozza", "4": "Programmato"}
_CONSENSO_TO_MOD = {"Approvato": 0, "Rifiutato": 1, "In attesa": 2, "Bozza": 3, "Programmato": 4}
_APPROVAZIONE_DATETIME_COL = "approvazione_datetime"


def _json_error(msg: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": msg}, status=status)


def _db_vendor() -> str:
    return str(connections["default"].vendor or "").lower()


def _quote_identifier(name: str) -> str:
    return connections["default"].ops.quote_name(str(name))


def _quoted_columns(columns: list[str], *, alias: str | None = None) -> str:
    if alias:
        return ", ".join(f"{alias}.{_quote_identifier(col)}" for col in columns)
    return ", ".join(_quote_identifier(col) for col in columns)


def _graph_settings() -> dict[str, str]:
    return {
        "tenant_id": get_first_env_value("GRAPH_TENANT_ID", "AZURE_TENANT_ID"),
        "client_id": get_first_env_value("GRAPH_CLIENT_ID", "AZURE_CLIENT_ID"),
        "client_secret": get_first_env_value("GRAPH_CLIENT_SECRET", "AZURE_CLIENT_SECRET"),
        "site_id": get_first_env_value("GRAPH_SITE_ID"),
        "list_id_assenze": get_first_env_value("GRAPH_LIST_ID_ASSENZE"),
    }


def _graph_configured() -> bool:
    gs = _graph_settings()
    required = ("tenant_id", "client_id", "client_secret", "site_id", "list_id_assenze")
    return all(not is_placeholder_value(gs.get(k, "")) for k in required)


def _graph_base_url() -> str:
    gs = _graph_settings()
    return f"https://graph.microsoft.com/v1.0/sites/{gs['site_id']}/lists/{gs['list_id_assenze']}/items"


def _graph_token() -> str:
    if not _graph_configured():
        raise RuntimeError("Configurazione Graph incompleta")
    gs = _graph_settings()
    return acquire_graph_token(gs["tenant_id"], gs["client_id"], gs["client_secret"])


def _graph_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_graph_token()}", "Content-Type": "application/json"}


def _graph_delta_changes(delta_link: str | None) -> tuple[list[dict], str]:
    """Elementi della lista cambiati dopo ``delta_link`` (tutti, se assente).

    Ritorna (elementi, nuovo deltaLink). Se il token non e' piu' valido Graph
    risponde 410: si riparte da un'enumerazione completa.
    """
    url = delta_link or f"{_graph_base_url()}/delta?$expand=fields"
    items: list[dict] = []
    new_link = ""
    while url:
        r = requests.get(url, headers=_graph_headers(), timeout=25)
        if r.status_code == 410 and delta_link:
            logger.warning("[assenze:sp_delta] token delta scaduto, enumerazione completa")
            return _graph_delta_changes(None)
        if r.status_code != 200:
            raise RuntimeError(f"Graph delta {r.status_code}: {r.text[:300]}")
        payload = r.json()
        items.extend(payload.get("value", []) or [])
        new_link = payload.get("@odata.deltaLink") or new_link
        url = payload.get("@odata.nextLink")
    return items, new_link


def _graph_create(fields_payload: dict) -> tuple[bool, dict | str]:
    r = requests.post(_graph_base_url(), headers=_graph_headers(), json={"fields": fields_payload}, timeout=20)
    if r.status_code in (200, 201):
        return True, r.json()
    return False, r.text


def _graph_update(item_id: str, fields_payload: dict) -> tuple[bool, dict | str]:
    r = requests.patch(f"{_graph_base_url()}/{item_id}/fields", headers=_graph_headers(), json=fields_payload, timeout=20)
    if r.status_code in (200, 204):
        if not r.text:
            return True, {}
        try:
            return True, r.json()
        except Exception:
            return True, {}
    return False, r.text


def _graph_delete(item_id: str) -> tuple[bool, str]:
    r = requests.delete(f"{_graph_base_url()}/{item_id}", headers=_graph_headers(), timeout=20)
    if r.status_code in (200, 202, 204):
        return True, ""
    if r.status_code == 404:
        try:
            payload = r.json()
        except ValueError:
            payload = {}
        error_code = str((payload.get("error") or {}).get("code") or "").strip()
        if error_code == "itemNotFound":
            # DELETE is effectively idempotent: if the remote item is already gone,
            # keep local cleanup moving instead of blocking the user.
            return True, ""
    return False, r.text


def _graph_get_item(item_id: str) -> dict | None:
    if not _graph_configured():
        return None
    rid = str(item_id or "").strip()
    if not rid:
        return None
    r = requests.get(f"{_graph_base_url()}/{rid}?expand=fields", headers=_graph_headers(), timeout=20)
    if r.status_code == 200:
        return r.json()
    return None


def _graph_get_motivazioni() -> list[str]:
    if not _graph_configured():
        return []
    gs = _graph_settings()
    url = f"https://graph.microsoft.com/v1.0/sites/{gs['site_id']}/lists/{gs['list_id_assenze']}/columns/Motivazionerichiesta"
    try:
        r = requests.get(url, headers=_graph_headers(), timeout=20)
        if r.status_code != 200:
            return []
        payload = r.json()
        raw = ((payload.get("choice") or {}).get("choices")) or []
        out: list[str] = []
        for item in raw:
            txt = str(item or "").strip()
            if txt:
                out.append(txt)
        return out
    except Exception:
        return []


def _capo_regola_unica(anagrafica_id) -> int | None:
    """Capo dalla regola unica capo/team di Anagrafica, se accesa; altrimenti None
    e il chiamante resta sulla regola area → reparto di prima."""
    try:
        from anagrafica.services import capo_team

        if not capo_team.regola_unica_attiva():
            return None
        return _as_int(capo_team.capo_effettivo(anagrafica_id))
    except Exception:
        return None


def _capo_mai_se_stesso(anagrafica_id) -> int | None:
    """Capo di chi risulta capo di sé stesso (es. il CAR responsabile della
    propria area): la regola capo/team di Anagrafica salta la persona stessa e
    sale per organigramma (OPM, EM...). Funziona anche a regola unica spenta,
    con i capi scelti a mano. Se nel perimetro non c'è nessuno, vale il
    titolare del ruolo sopra, anche in un altro reparto. None se non c'è
    nessuno sopra."""
    proprio = _as_int(anagrafica_id)
    try:
        from anagrafica.services import capo_team

        capo = _as_int(capo_team.capo_effettivo(anagrafica_id))
        if capo is None or capo == proprio:
            capo = _as_int(capo_team.superiore_per_ruolo(anagrafica_id))
    except Exception:
        return None
    if capo is None or capo == proprio:
        return None
    return capo


def _as_int(value) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    try:
        return bool(int(value))
    except Exception:
        return str(value).strip().lower() in {"1", "true", "yes", "on", "si"}


def _parse_sp_dt(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, dt_timezone.utc)
        dt_local = timezone.localtime(dt, timezone.get_current_timezone())
        return dt_local.replace(tzinfo=None)
    except Exception:
        return None


def _parse_input_dt(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt, timezone.get_current_timezone()).replace(tzinfo=None)
    return dt


def _to_isoz(value) -> str | None:
    dt = value
    if isinstance(dt, str):
        dt = _parse_sp_dt(dt)
    if not isinstance(dt, datetime):
        return None
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    dt = dt.astimezone(dt_timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _dt_label(value) -> str:
    dt = value if isinstance(value, datetime) else _parse_sp_dt(value)
    if not isinstance(dt, datetime):
        return ""
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return timezone.localtime(dt).strftime("%d-%m-%Y %H:%M")


def _norm_tipo(value) -> str:
    raw = str(value or "").strip()
    low = raw.lower()
    if low == "ferie":
        return "Ferie"
    if low == "permesso":
        return "Permesso"
    if low == "malattia":
        return "Malattia"
    if low in {"infortunio", "flessibilita", "flessibilità"}:
        return "Flessibilità"
    if low in {"certifica presenza", "certificapresenza", "certifica_presenza"}:
        return "Certifica presenza"
    if low == "altro":
        return "Altro"
    return "Altro"


def _has_certifica_presenza_marker(motivazione) -> bool:
    return str(motivazione or "").strip().startswith(_CERTIFICA_PRESENZA_MARKER)


def _strip_tipo_metadata_from_motivazione(motivazione) -> str:
    text = str(motivazione or "").strip()
    if not _has_certifica_presenza_marker(text):
        return text
    stripped = text[len(_CERTIFICA_PRESENZA_MARKER):].lstrip()
    return stripped.lstrip("-:| ").strip()


def _motivazione_for_storage(tipo, motivazione) -> str:
    clean = _strip_tipo_metadata_from_motivazione(motivazione)
    return clean


def _tipo_for_display(value, motivazione="") -> str:
    if _has_certifica_presenza_marker(motivazione):
        return "Certifica presenza"
    return _norm_tipo(value)


def _tipo_for_storage(value) -> str:
    tipo_ui = _norm_tipo(value)
    return tipo_ui if tipo_ui in _TIPI_STORAGE else "Altro"


def _tipo_for_graph(value, motivazione="") -> str:
    tipo_ui = _tipo_for_display(value, motivazione)
    return tipo_ui if tipo_ui in _TIPI_STORAGE else "Altro"


def _norm_consenso(value) -> str:
    text = str(value or "").strip()
    if text in _CONSENSI:
        return text
    low = text.lower()
    if "approv" in low:
        return "Approvato"
    if "rifiut" in low:
        return "Rifiutato"
    if "bozza" in low:
        return "Bozza"
    if "programm" in low:
        return "Programmato"
    return "In attesa"


def _has_assenze_column(column_name: str) -> bool:
    return legacy_table_has_column("assenze", column_name)


# Malattia: si registra solo se il certificato e' arrivato (spunta), non il suo
# numero. La colonna legacy `certificato_medico` vale «Arrivato» o resta vuota;
# un numero salvato in passato conta come certificato arrivato.
CERTIFICATO_ARRIVATO = "Arrivato"
_CERTIFICATO_NO = {"", "0", "false", "off", "no", "none", "null"}


def _certificato_medico_for_tipo(tipo: str, value, current=None) -> str:
    if _norm_tipo(tipo) != "Malattia":
        return ""
    if str(value if value is not True else "1").strip().lower() in _CERTIFICATO_NO or value is False:
        return ""
    # Gia' arrivato: si tiene il valore salvato (anche un vecchio numero), cosi'
    # lo storico e la mail di modifica non segnalano un cambio che non c'e'.
    current_txt = str(current or "").strip()
    return current_txt or CERTIFICATO_ARRIVATO


CERTIFICATO_ARRIVATO_MOTIVO = "Certificato medico arrivato"


def _certificato_appena_arrivato(current: dict, modifiche: list[dict]) -> bool:
    """True se fra i cambi c'e' la spunta «Certificato arrivato» appena messa.

    In quel caso la modifica di una richiesta approvata non chiede il motivo:
    l'arrivo del certificato e' il motivo, anche se cambiano pure le date.
    """
    if str((current or {}).get("certificato_medico") or "").strip():
        return False
    return any(m.get("campo") == "Certificato arrivato" for m in modifiche or [])


def _status_from_moderation(value, *, default_pending: bool = False) -> tuple[int | None, str]:
    parsed = _as_int(value)
    if parsed is None and default_pending:
        parsed = 2
    if parsed is None:
        return None, "N/D"
    return parsed, _MOD_TO_CONSENSO.get(str(parsed), "N/D")


def _approval_timestamp_update(consenso, current: dict | None = None) -> dict:
    if not _has_assenze_column(_APPROVAZIONE_DATETIME_COL):
        return {}
    next_status = _norm_consenso(consenso)
    current_status = ""
    if current:
        _current_mod, current_label = _effective_status(
            current.get("consenso"),
            current.get("moderation_status"),
            default_pending=True,
        )
        current_status = current_label
    if next_status == "Approvato":
        if current_status != "Approvato":
            return {_APPROVAZIONE_DATETIME_COL: timezone.now()}
        return {}
    if not current:
        return {_APPROVAZIONE_DATETIME_COL: None}
    if current_status == "Approvato":
        return {_APPROVAZIONE_DATETIME_COL: None}
    return {}


def _table_exists(name: str) -> bool:
    return bool(legacy_table_columns(name))


def _fetch_all_dict(sql: str, params: list | tuple | None = None) -> list[dict]:
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params or [])
        cols = [str(c[0]) for c in cursor.description]
        return [dict(zip(cols, row)) for row in cursor.fetchall()]


def _select_limited(base_sql: str, order_by_sql: str, limit: int) -> str:
    limit = max(1, int(limit))
    if _db_vendor() == "sqlite":
        return f"{base_sql} {order_by_sql} LIMIT {limit}"
    if _SELECT_DISTINCT_RE.search(base_sql):
        # SQL Server: SELECT DISTINCT TOP N ... (TOP must come after DISTINCT)
        sql_with_top = _SELECT_DISTINCT_RE.sub(lambda m: f"{m.group(0)}TOP {limit} ", base_sql, count=1)
        return f"{sql_with_top} {order_by_sql}"
    if _SELECT_RE.search(base_sql):
        sql_with_top = _SELECT_RE.sub(lambda m: f"{m.group(0)}TOP {limit} ", base_sql, count=1)
        return f"{sql_with_top} {order_by_sql}"
    return f"SELECT TOP {limit} * FROM ({base_sql}) _q {order_by_sql}"


def _select_paginated(base_sql: str, order_by_sql: str, *, offset: int, limit: int) -> str:
    """Una pagina di risultati. Richiede un ORDER BY: senza, SQL Server rifiuta
    OFFSET/FETCH e l'ordine delle pagine sarebbe comunque arbitrario."""
    offset = max(0, int(offset))
    limit = max(1, int(limit))
    if not order_by_sql.strip():
        raise ValueError("_select_paginated richiede un ORDER BY")
    if _db_vendor() == "sqlite":
        return f"{base_sql} {order_by_sql} LIMIT {limit} OFFSET {offset}"
    return f"{base_sql} {order_by_sql} OFFSET {offset} ROWS FETCH NEXT {limit} ROWS ONLY"


def _load_dipendenti_attivi_list() -> list[dict]:
    if not _table_exists("anagrafica_dipendenti"):
        return []
    cols = legacy_table_columns("anagrafica_dipendenti")
    if not {"id", "nome", "cognome"}.issubset(cols):
        return []
    where_parts = ["COALESCE(nome, '') <> ''", "COALESCE(cognome, '') <> ''"]
    if "attivo" in cols:
        where_parts.append("attivo = 1")
    if "matricola" in cols:
        from anagrafica.services.esterni import sql_con_matricola

        where_parts.append(sql_con_matricola())  # solo dipendenti CN: i collaboratori esterni non hanno assenze
    rows = _fetch_all_dict(
        f"SELECT {_quoted_columns(['id', 'nome', 'cognome'])} FROM anagrafica_dipendenti "
        f"WHERE {' AND '.join(where_parts)} ORDER BY cognome, nome"
    )
    from core.persone_tendine import cessati_anagrafica_ids

    cessati = cessati_anagrafica_ids()  # rapporto cessato: fuori dalle tendine
    out: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        ana_id = _as_int(row.get("id"))
        if ana_id is None or ana_id in cessati:
            continue
        cognome = str(row.get("cognome") or "").strip()
        nome = str(row.get("nome") or "").strip()
        full_name = naming.nome_completo(nome, cognome)
        key = re.sub(r"\s+", " ", full_name).casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"id": ana_id, "full_name": full_name})
    return out


def _blank_expr(expr: str) -> str:
    if _db_vendor() == "sqlite":
        return f"NULLIF(TRIM(COALESCE({expr}, '')), '')"
    return f"NULLIF(LTRIM(RTRIM(COALESCE({expr}, ''))), '')"


def _legacy_identity(request) -> tuple[str, str, int | None]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user:
        name = (legacy_user.nome or "").strip() or request.user.get_full_name() or request.user.get_username()
        email = (legacy_user.email or "").strip().lower() or (request.user.email or "").strip().lower()
        return name, email, _as_int(getattr(legacy_user, "id", None))
    return request.user.get_full_name() or request.user.get_username(), (request.user.email or "").strip().lower(), None


def _role_key(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def _role_names(request, legacy_user) -> set[str]:
    names: set[str] = set()
    if legacy_user:
        role_txt = str(getattr(legacy_user, "ruolo", "") or "").strip()
        if role_txt:
            names.add(role_txt)
        role_id = _as_int(getattr(legacy_user, "ruolo_id", None))
        if role_id is not None and _table_exists("ruoli"):
            rows = _fetch_all_dict("SELECT nome FROM ruoli WHERE id = %s", [role_id])
            if rows:
                role_name = str(rows[0].get("nome") or "").strip()
                if role_name:
                    names.add(role_name)
    try:
        for group_name in request.user.groups.values_list("name", flat=True):
            txt = str(group_name or "").strip()
            if txt:
                names.add(txt)
    except Exception:
        pass
    return names


def _capo_assignment_where_clause(
    *,
    legacy_user_id: int | None,
    manager_name: str = "",
    manager_email: str = "",
    alias: str = "cr",
    cols: set[str] | None = None,
) -> tuple[str, list]:
    capi_cols = cols if cols is not None else legacy_table_columns("capi_reparto")
    clauses: list[str] = []
    params: list = []
    prefix = f"{alias}." if alias else ""

    if legacy_user_id is not None and "utente_id" in capi_cols:
        clauses.append(f"{prefix}utente_id = %s")
        params.append(int(legacy_user_id))

    manager_email = str(manager_email or "").strip()
    if manager_email and "indirizzo_email" in capi_cols:
        clauses.append(f"UPPER(COALESCE({prefix}indirizzo_email,'')) = UPPER(%s)")
        params.append(manager_email)
        # Fallback dominio: s.user@dominioA deve matchare s.user@dominioB.
        local_part = manager_email.split("@", 1)[0].strip()
        if local_part:
            clauses.append(f"UPPER(COALESCE({prefix}indirizzo_email,'')) LIKE UPPER(%s)")
            params.append(f"{local_part}@%")

    manager_name = str(manager_name or "").strip()
    if manager_name and "nome" in capi_cols:
        clauses.append(f"UPPER(COALESCE({prefix}nome,'')) = UPPER(%s)")
        params.append(manager_name)
        # Fallback ordine nome/cognome: "Smarrella Simone" vs "Simone Smarrella".
        name_tokens = [t for t in manager_name.split() if t]
        if len(name_tokens) >= 2:
            forward_pattern = "%" + "%".join(name_tokens) + "%"
            reverse_pattern = "%" + "%".join(reversed(name_tokens)) + "%"
            clauses.append(f"UPPER(COALESCE({prefix}nome,'')) LIKE UPPER(%s)")
            params.append(forward_pattern)
            if reverse_pattern != forward_pattern:
                clauses.append(f"UPPER(COALESCE({prefix}nome,'')) LIKE UPPER(%s)")
                params.append(reverse_pattern)

    if manager_name and "title" in capi_cols:
        clauses.append(f"UPPER(COALESCE({prefix}title,'')) = UPPER(%s)")
        params.append(manager_name)

    if not clauses:
        return "", []
    return f"({' OR '.join(clauses)})", params


def _local_manager_assignment_where_clause(
    *,
    legacy_user_id: int | None,
    alias: str = "a",
) -> tuple[str, list]:
    if legacy_user_id is None or "capo_reparto_id" not in legacy_table_columns("assenze"):
        return "", []
    prefix = f"{alias}." if alias else ""
    return f"{prefix}capo_reparto_id = %s", [int(legacy_user_id)]


def _capo_scelto_legacy_user_id(assenza_id) -> int | None:
    """Capo scelto a mano per la richiesta (utenti.id), se ce n'e' uno."""
    item_id = _as_int(assenza_id)
    if item_id is None:
        return None
    try:
        from ..models import AssenzaCapoScelto

        return _as_int(
            AssenzaCapoScelto.objects.filter(assenza_id=item_id).values_list("capo_legacy_user_id", flat=True).first()
        )
    except Exception:
        return None


def _con_capo_scelto(
    where: str, params: list, *, legacy_user_id: int | None, alias: str, per_approvazione: bool
) -> tuple[str, list]:
    """Aggiunge al perimetro le richieste con capo scelto a mano.

    Le richieste che hanno scelto questo capo entrano sempre; escono invece
    quelle che hanno scelto un altro capo, sia dalla coda sia dalla
    consultazione (calendario, storico, elenchi): le vede e le approva solo il
    capo scelto, non quello dell'organigramma. ``per_approvazione`` resta per
    compatibilità dei chiamanti.
    """
    if legacy_user_id is None:
        return where, params
    try:
        from ..models import AssenzaCapoScelto

        tabella = AssenzaCapoScelto._meta.db_table
        if not _table_exists(tabella):
            return where, params
    except Exception:
        return where, params
    prefix = f"{alias}." if alias else ""
    scelta = f"SELECT 1 FROM {tabella} cs WHERE cs.assenza_id = {prefix}id AND cs.capo_legacy_user_id"
    mia = f"EXISTS ({scelta} = %s)"
    if not where:
        return mia, [int(legacy_user_id)]
    return (
        f"((({where}) AND NOT EXISTS ({scelta} <> %s)) OR {mia})",
        [*params, int(legacy_user_id), int(legacy_user_id)],
    )


def _combined_manager_assignment_where_clause(
    *,
    legacy_user_id: int | None,
    manager_name: str = "",
    manager_email: str = "",
    assenze_alias: str = "a",
    capi_alias: str = "cr",
    per_approvazione: bool = False,
) -> tuple[str, list, bool]:
    where, params, use_legacy_join = _manager_assignment_where_clause_base(
        legacy_user_id=legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
        assenze_alias=assenze_alias,
        capi_alias=capi_alias,
        solo_diretti=per_approvazione,
    )
    if not _has_assenze_column("id"):
        return where, params, use_legacy_join
    where, params = _con_capo_scelto(
        where, params, legacy_user_id=legacy_user_id, alias=assenze_alias, per_approvazione=per_approvazione
    )
    return where, params, use_legacy_join


def _manager_assignment_where_clause_base(
    *,
    legacy_user_id: int | None,
    manager_name: str = "",
    manager_email: str = "",
    assenze_alias: str = "a",
    capi_alias: str = "cr",
    solo_diretti: bool = False,
) -> tuple[str, list, bool]:
    if sistema_ruoli_attivo():
        # Ruoli del portale: il perimetro del capo e' il suo team d'organigramma
        # (core.permessi.team) per storico e calendario. Coda e conteggi «da
        # approvare» (``solo_diretti``) contano solo chi gli riporta direttamente:
        # chi sta sopra il capo diretto vede le richieste ma non le deve decidere.
        from core.permessi.team import team_di, team_diretto_di

        calcola = team_diretto_di if solo_diretti else team_di
        team = sorted(calcola(legacy_user_id)) if legacy_user_id else []
        where, params = _where_utenti(team, assenze_alias)
        return where, params, False

    clauses: list[str] = []
    params: list = []

    use_legacy_join = _legacy_capi_table_exists()
    local_where, local_params = _local_manager_assignment_where_clause(
        legacy_user_id=legacy_user_id,
        alias=assenze_alias,
    )
    # Con una FK reale, capi_reparto.id NON e' utenti.id.
    if local_where and not use_legacy_join:
        clauses.append(local_where)
        params.extend(local_params)

    if use_legacy_join:
        legacy_where, legacy_params = _capo_assignment_where_clause(
            legacy_user_id=legacy_user_id,
            manager_name=manager_name,
            manager_email=manager_email,
            alias=capi_alias,
            cols=legacy_table_columns("capi_reparto"),
        )
        if legacy_where:
            clauses.append(legacy_where)
            params.extend(legacy_params)

    from ..team_scope import canonical_team_predicates

    known, mine, canonical_params = canonical_team_predicates(legacy_user_id, assenze_alias)
    legacy_where = f"({' OR '.join(clauses)})" if clauses else ""
    if known:
        # Una nuova assegnazione in HR prevale sul capo storico della richiesta.
        where = f"({mine} OR (NOT {known} AND {legacy_where}))" if legacy_where else mine
        return where, [*canonical_params, *params], use_legacy_join
    return legacy_where, params, use_legacy_join


def _owned_capo_ids_for_legacy_user(
    legacy_user_id: int | None,
    *,
    manager_name: str = "",
    manager_email: str = "",
) -> tuple[set[int], set[int]]:
    local_ids: set[int] = set()
    lookup_ids: set[int] = set()
    if legacy_user_id is not None:
        local_ids.add(int(legacy_user_id))
    if not _legacy_capi_table_exists():
        return local_ids, lookup_ids
    cols = legacy_table_columns("capi_reparto")
    where_sql, where_params = _capo_assignment_where_clause(
        legacy_user_id=legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
        alias="c",
        cols=cols,
    )
    if not where_sql:
        return set(), set()

    select_cols = ["id"]
    if "sharepoint_item_id" in cols:
        select_cols.append("sharepoint_item_id")
    rows = _fetch_all_dict(
        f"SELECT {_quoted_columns(select_cols)} FROM capi_reparto c WHERE {where_sql}",
        where_params,
    )
    for row in rows:
        local_id = _as_int(row.get("id"))
        lookup_id = _as_int(row.get("sharepoint_item_id"))
        if local_id is not None:
            local_ids.add(local_id)
        if lookup_id is not None:
            lookup_ids.add(lookup_id)
    return local_ids, lookup_ids


def _assenze_permissions(request) -> dict:
    cached = getattr(request, "_assenze_perm_cache", None)
    if isinstance(cached, dict):
        return cached

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    legacy_user_id = _as_int(getattr(legacy_user, "id", None)) if legacy_user else None
    role_labels = _role_names(request, legacy_user)
    role_keys = {_role_key(v) for v in role_labels if str(v or "").strip()}

    is_amministrazione = bool(getattr(request.user, "is_superuser", False)) or any(
        ("amministraz" in k) or (k in {"admin", "amministratore"}) for k in role_keys
    )
    is_car = any(("caporepart" in k) or (k == "car") for k in role_keys)
    is_utenti = any(k in {"utente", "utenti"} for k in role_keys)

    if is_amministrazione:
        group = "AMMINISTRAZIONE"
    elif is_car:
        group = "CAR"
    elif is_utenti:
        group = "UTENTI"
    else:
        group = "UTENTI"

    can_insert = group in {"UTENTI", "CAR", "AMMINISTRAZIONE"}
    can_insert_for_others = group in {"CAR", "AMMINISTRAZIONE"}
    can_update_any = group == "AMMINISTRAZIONE"
    can_update_owned = group == "CAR"

    # --- Ampiezza di visibilita' sulle assenze altrui ------------------------
    # Tre livelli: "all" (tutta l'azienda: AMMINISTRAZIONE, DIREZIONE, HR),
    # "reparto" (solo i dipendenti di cui si e' capo assegnato: i CAR) e "own"
    # (solo le proprie richieste: tutti gli altri).
    #
    # La fonte canonica sono due capability ACL, assegnabili da /admin-portale/
    # accessi/ sia a un ruolo sia al singolo utente (override): il livello non
    # dipende piu' da come e' scritto il nome del ruolo. Il fallback sui gruppi
    # legacy resta finche' le capability non sono state distribuite, altrimenti
    # al primo deploy tutti i CAR perderebbero il calendario.
    view_scope = "own"
    view_scope_source = "legacy_group"
    try:
        if user_can_modulo_action(request, "assenze", "view_all_assenze"):
            view_scope, view_scope_source = "all", "acl"
        elif user_can_modulo_action(request, "assenze", "view_reparto_assenze"):
            view_scope, view_scope_source = "reparto", "acl"
    except Exception:
        logger.debug("_assenze_permissions: valutazione ACL scope fallita", exc_info=True)
    if view_scope_source != "acl":
        if can_update_any:
            view_scope = "all"
        elif can_update_owned:
            view_scope = "reparto"
        else:
            view_scope = "own"

    # Il calendario mostra assenze altrui: resta riservato a chi ha almeno il
    # perimetro di reparto. Un dipendente senza ruoli continua a non vederlo.
    can_view_calendar = view_scope in {"all", "reparto"}
    can_delete_any = group == "AMMINISTRAZIONE"
    can_skip_approval = group in {"CAR", "AMMINISTRAZIONE"}
    # Scelta del capo a cui inviare la richiesta: chi è nell'elenco di Impostazioni,
    # tutti se l'elenco è vuoto. Il capo proposto resta quello dell'organigramma; se
    # ne sceglie un altro, solo quello vede e approva la richiesta (``AssenzaCapoScelto``).
    can_choose_capo = _puo_cambiare_capo(request)
    manager_name = ""
    manager_email = ""
    if legacy_user:
        manager_name = str(getattr(legacy_user, "nome", "") or "").strip()
        manager_email = str(getattr(legacy_user, "email", "") or "").strip()
    if not manager_name:
        manager_name = (request.user.get_full_name() or request.user.get_username() or "").strip()
    if not manager_email:
        manager_email = (request.user.email or "").strip()

    owned_local_ids, owned_lookup_ids = _owned_capo_ids_for_legacy_user(
        legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
    )

    # Ambito "inserimento per altri": Caporeparto e Amministrazione inseriscono per
    # TUTTI i dipendenti, non solo per i propri. Gli altri profili solo per se'
    # stessi. Il caporeparto che approva resta comunque quello del dipendente
    # scelto (vedi `_effective_capo_option`): poter inserire non vuol dire
    # approvare.
    insert_for_others_scope = "all" if can_insert_for_others else "none"

    team_utenti_ids: frozenset[int] = frozenset()
    team_diretti_ids: frozenset[int] = frozenset()
    if sistema_ruoli_attivo():
        # Ruoli del portale: i flag storici si ricavano dalla matrice. Il team e'
        # quello dell'organigramma (core.permessi.team), non piu' i capi_reparto.
        vedere = decisione(request, MODULO, "vedere")
        creare = decisione(request, MODULO, "creare")
        approvare = decisione(request, MODULO, "approvare")
        cancellare = decisione(request, MODULO, "cancellare")
        view_scope = {"tutti": "all", "team": "reparto"}.get(vedere.ambito, "own") if vedere.consentito else "none"
        view_scope_source = "ruoli"
        can_insert = creare.consentito
        can_insert_for_others = creare.consentito and creare.ambito in {"team", "tutti"}
        insert_for_others_scope = "all" if can_insert_for_others else "none"
        # «Gestire» apre le impostazioni (permessi di pagina), non le approvazioni:
        # approva solo chi ha «approvare», sul perimetro del suo ambito.
        can_update_any = approvare.consentito and approvare.ambito == "tutti"
        can_update_owned = not can_update_any and approvare.consentito and approvare.ambito == "team"
        can_delete_any = cancellare.consentito and cancellare.ambito == "tutti"
        can_skip_approval = can_update_any or can_update_owned
        can_view_calendar = view_scope in {"all", "reparto"}
        group = "AMMINISTRAZIONE" if can_update_any else ("CAR" if can_update_owned else "UTENTI")
        if can_update_owned or view_scope == "reparto":
            from core.permessi.team import team_di, team_diretto_di

            team_utenti_ids = team_di(legacy_user_id)
            if can_update_owned:
                team_diretti_ids = team_diretto_di(legacy_user_id)

    perms = {
        "group": group,
        "view_scope": view_scope,
        "view_scope_source": view_scope_source,
        "view_all": view_scope == "all",
        "legacy_user_id": legacy_user_id,
        "manager_name": manager_name,
        "manager_email": manager_email,
        "can_insert": can_insert,
        "can_insert_for_others": can_insert_for_others,
        "insert_for_others_scope": insert_for_others_scope,
        "can_view_calendar": can_view_calendar,
        "can_update_any": can_update_any,
        "can_update_owned": can_update_owned,
        "can_delete_any": can_delete_any,
        "can_skip_approval": can_skip_approval,
        "can_choose_capo": can_choose_capo,
        "can_edit_events": can_update_any or can_update_owned,
        "owned_capo_local_ids": owned_local_ids,
        "owned_capo_lookup_ids": owned_lookup_ids,
        "team_utenti_ids": team_utenti_ids,
        "team_diretti_ids": team_diretti_ids,
        "role_labels": sorted(role_labels),
    }
    setattr(request, "_assenze_perm_cache", perms)
    return perms


def _can_insert_for_dipendente(request, anagrafica_id: int | None) -> bool:
    """True se l'utente può inserire una richiesta per il dipendente indicato."""
    if anagrafica_id is None:
        return False
    perms = _assenze_permissions(request)
    return perms.get("insert_for_others_scope") == "all"


def _template_perm_context(request) -> dict:
    perms = _assenze_permissions(request)
    return {
        "assenze_group": perms["group"],
        "assenze_can_insert": perms["can_insert"],
        "assenze_can_insert_for_others": perms["can_insert_for_others"],
        "assenze_can_view_calendar": perms["can_view_calendar"],
        "assenze_can_skip_approval": perms["can_skip_approval"],
        "assenze_can_choose_capo": perms.get("can_choose_capo", False),
        "assenze_can_edit_events": perms["can_edit_events"],
        "assenze_can_view_team": perms.get("view_scope") in {"all", "reparto"},
        "assenze_can_delete_events": perms["can_delete_any"],
        "assenze_can_reconcile": perms.get("can_update_any", False),
        "assenze_is_admin": user_can_modulo_action(request, "assenze", "admin_assenze"),
        "assenze_can_impostazioni": puo_impostazioni_assenze(request),
    }


def puo_impostazioni_assenze(request) -> bool:
    """Pagina Impostazioni: a sistema ruoli acceso l'azione «impostazioni» della matrice,
    spento la gestione interna (``admin_assenze``) come prima."""
    from core.permessi.impostazioni import impostazioni_o

    return impostazioni_o(request, "assenze", lambda r: user_can_modulo_action(r, "assenze", "admin_assenze"))


def _can_manage_record(request, row: dict, *, require_delete: bool = False) -> bool:
    perms = _assenze_permissions(request)
    if require_delete:
        return bool(perms.get("can_delete_any"))
    if perms.get("can_update_any"):
        return True
    if not perms.get("can_update_owned"):
        return False

    # Capo scelto a mano nella richiesta: approva solo lui, non il capo
    # dell'organigramma.
    capo_scelto_id = _capo_scelto_legacy_user_id(row.get("id"))
    if capo_scelto_id is not None:
        return capo_scelto_id == _as_int(perms.get("legacy_user_id"))

    if perms.get("view_scope_source") == "ruoli":
        # Ruoli del portale: si approva solo chi riporta direttamente; il resto
        # del team d'organigramma resta in consultazione.
        utente_id = _utente_della_riga(row)
        return utente_id is not None and utente_id in set(perms.get("team_diretti_ids") or ())

    lookup_id = _as_int(row.get("capo_reparto_lookup_id"))
    if lookup_id is not None and lookup_id in set(perms.get("owned_capo_lookup_ids") or set()):
        return True

    local_id = _as_int(row.get("capo_reparto_id"))
    if local_id is not None and local_id in set(perms.get("owned_capo_local_ids") or set()):
        return True

    return False


def _week_window(value: datetime) -> tuple[datetime, datetime]:
    monday = datetime.combine((value.date() - timedelta(days=value.weekday())), datetime.min.time())
    return monday, monday + timedelta(days=7)


def _varianti_nome(name) -> list[str]:
    """Il nominativo in MAIUSCOLO in tutti gli ordini «NOME COGNOME» / «COGNOME NOME».

    ``copia_nome`` è scritto nei due modi (le richieste arrivate da SharePoint o
    dall'import sono «COGNOME NOME», spesso senza email). Le rotazioni delle parole
    coprono anche nomi e cognomi composti senza sapere dove finisce il nome.
    """
    parole = str(name or "").upper().split()
    return list(dict.fromkeys(" ".join(parole[i:] + parole[:i]) for i in range(len(parole))))


def _stesso_nome(a, b) -> bool:
    """I due nominativi sono la stessa persona, in qualunque ordine siano scritti?"""
    return " ".join(str(a or "").upper().split()) in _varianti_nome(b)


def _where_nome(name) -> tuple[str, list[str]]:
    """Condizione SQL su ``copia_nome`` per un nominativo (vuota se manca)."""
    varianti = _varianti_nome(name)
    if not varianti:
        return "", []
    return f"UPPER(LTRIM(RTRIM(COALESCE(copia_nome,'')))) IN ({', '.join(['%s'] * len(varianti))})", varianti


def _count_flessibilita_week(
    *,
    person_name: str,
    person_email: str,
    week_start: datetime,
    week_end: datetime,
    exclude_item_id: int | None = None,
) -> int:
    if not _table_exists("assenze"):
        return 0

    who_clauses = []
    who_params: list = []
    nome_sql, nome_params = _where_nome(person_name)
    if nome_sql:
        who_clauses.append(nome_sql)
        who_params.extend(nome_params)
    if person_email:
        who_clauses.append("UPPER(COALESCE(email_esterna,'')) = UPPER(%s)")
        who_params.append(person_email)
    if not who_clauses:
        return 0

    sql = f"""
        SELECT id, tipo_assenza
        FROM assenze
        WHERE ({' OR '.join(who_clauses)})
          AND data_inizio >= %s
          AND data_inizio < %s
    """
    rows = _fetch_all_dict(sql, [*who_params, week_start, week_end])
    count = 0
    for row in rows:
        rid = _as_int(row.get("id"))
        if exclude_item_id is not None and rid == int(exclude_item_id):
            continue
        if _norm_tipo(row.get("tipo_assenza")) == "Flessibilità":
            count += 1
    return count


_TIPI_UNO_PER_PERIODO = {"Ferie", "Permesso", "Malattia"}


def _assenza_sovrapposta(
    *,
    person_name: str,
    person_email: str,
    dt_start: datetime,
    dt_end: datetime,
    exclude_item_id: int | None = None,
) -> dict | None:
    """Ferie, permesso o malattia della stessa persona che si sovrappone a [inizio, fine).

    Un'assenza su più giorni è una sola richiesta continua: sullo stesso periodo
    non ne può nascere un'altra (le rifiutate non contano). Persona per nome
    (``copia_nome``); l'email solo se il nome manca, perché in alcune righe
    legacy ``email_esterna`` è di chi ha inserito.
    """
    if dt_start is None or dt_end is None or not (person_name or person_email):
        return None
    if not _table_exists("assenze"):
        return None
    if person_name:
        who_sql, who_params = _where_nome(person_name)
    elif person_email:
        who_sql, who_params = "UPPER(LTRIM(RTRIM(COALESCE(email_esterna,'')))) = UPPER(%s)", [person_email.strip()]
    else:
        return None
    if not who_sql:
        return None
    cols = legacy_table_columns("assenze")
    if not {"id", "tipo_assenza", "data_inizio", "data_fine", "copia_nome" if person_name else "email_esterna"} <= set(cols):
        return None
    select_cols = [c for c in ("id", "tipo_assenza", "data_inizio", "data_fine", "consenso", "moderation_status") if c in cols]
    rows = _fetch_all_dict(
        f"SELECT {_quoted_columns(select_cols)} FROM assenze "
        f"WHERE {who_sql} AND data_inizio < %s AND data_fine > %s ORDER BY data_inizio",
        [*who_params, dt_end, dt_start],
    )
    for row in rows:
        rid = _as_int(row.get("id"))
        if exclude_item_id is not None and rid == _as_int(exclude_item_id):
            continue
        if _norm_tipo(row.get("tipo_assenza")) not in _TIPI_UNO_PER_PERIODO:
            continue
        stato, _label = _effective_status(row.get("consenso"), row.get("moderation_status"), default_pending=True)
        if stato == 1:  # rifiutata
            continue
        return row
    return None


def _messaggio_sovrapposta(row: dict) -> str:
    tipo = _norm_tipo(row.get("tipo_assenza"))
    inizio, fine = row.get("data_inizio"), row.get("data_fine")
    if isinstance(inizio, datetime) and isinstance(fine, datetime):
        if inizio.date() == fine.date():
            periodo = f"il {inizio:%d/%m/%Y} {inizio:%H:%M}-{fine:%H:%M}"
        else:
            periodo = f"dal {inizio:%d/%m/%Y} al {fine:%d/%m/%Y}"
    else:
        periodo = "in questo periodo"
    _stato, label = _effective_status(row.get("consenso"), row.get("moderation_status"), default_pending=True)
    return (
        f"Per questa persona c'è già {tipo.lower()} {periodo} ({label.lower()}): "
        "un giorno può avere una sola assenza. Modifica quella richiesta invece di aggiungerne un'altra."
    )


def _anagrafica_id_for_assenza_row(row: dict) -> int | None:
    """Id anagrafica del dipendente di una riga `assenze` (per le regole per-persona)."""
    if not row:
        return None
    return _resolve_anagrafica_employee_id_for_user(
        legacy_user_id=_as_int(row.get("utente_id")),
        email=str(row.get("email_esterna") or ""),
        username=str(row.get("aliasusername") or ""),
        name=str(row.get("copia_nome") or ""),
    )


def _flessibilita_config():
    """Orari ammessi per la Flessibilita' (fail-safe sui default se il DB tace)."""
    from ..models import FlessibilitaImpostazioni

    try:
        return FlessibilitaImpostazioni.get_solo()
    except Exception:
        logger.warning("[assenze] impostazioni flessibilita' non leggibili, uso i default", exc_info=True)
        return FlessibilitaImpostazioni(
            orari_entrata=FlessibilitaImpostazioni.ENTRATE_DEFAULT,
            orari_uscita=FlessibilitaImpostazioni.USCITE_DEFAULT,
        )


def _flessibilita_abilitati_ids() -> set[int]:
    from ..models import FlessibilitaAbilitato

    try:
        return {
            int(v)
            for v in FlessibilitaAbilitato.objects.values_list("legacy_anagrafica_id", flat=True)
            if v is not None
        }
    except Exception:
        logger.warning("[assenze] elenco abilitati flessibilita' non leggibile", exc_info=True)
        return set()


def _flessibilita_abilitata_per(anagrafica_id: int | None) -> bool:
    """Fail-CLOSED: senza un id risolvibile la flessibilita' non si concede."""
    if anagrafica_id is None:
        return False
    return int(anagrafica_id) in _flessibilita_abilitati_ids()


def _cambio_capo_abilitati_ids() -> set[int]:
    from ..models import CambioCapoAbilitato

    try:
        return {
            int(v)
            for v in CambioCapoAbilitato.objects.values_list("legacy_anagrafica_id", flat=True)
            if v is not None
        }
    except Exception:
        logger.warning("[assenze] elenco abilitati al cambio capo non leggibile", exc_info=True)
        return set()


def _puo_cambiare_capo(request) -> bool:
    """Può cambiare il capo proposto? Elenco vuoto = tutti.

    Fail-closed con elenco attivo: senza un id anagrafica risolvibile non può.
    """
    cached = getattr(request, "_assenze_cambio_capo_cache", None)
    if isinstance(cached, bool):
        return cached
    abilitati = _cambio_capo_abilitati_ids()
    if not abilitati:
        esito = True
    else:
        name, email, legacy_id = _legacy_identity(request)
        mio_id = _resolve_anagrafica_employee_id_for_user(
            legacy_user_id=legacy_id,
            email=email,
            username=request.user.get_username(),
            name=name,
        )
        esito = mio_id is not None and int(mio_id) in abilitati
    setattr(request, "_assenze_cambio_capo_cache", esito)
    return esito


def _malattia_abilitati_ids() -> set[int]:
    from ..models import MalattiaAbilitato

    try:
        return {
            int(v)
            for v in MalattiaAbilitato.objects.values_list("legacy_anagrafica_id", flat=True)
            if v is not None
        }
    except Exception:
        logger.warning("[assenze] elenco abilitati malattia non leggibile", exc_info=True)
        return set()


def _malattia_permessi(request) -> dict:
    """Chi vede il pulsante «Malattia» e per chi puo' inserirla.

    - ``elenco_attivo``: in Impostazioni c'e' almeno un abilitato;
    - ``visibile``: il pulsante compare (elenco vuoto = tutti, regola storica);
    - ``per_tutti``: puo' inserirla per qualunque dipendente attivo (solo gli
      abilitati in elenco; senza elenco vale l'inserimento per altri del ruolo).

    Fail-closed con elenco attivo: senza un id anagrafica risolvibile il pulsante
    non compare.
    """
    cached = getattr(request, "_assenze_malattia_cache", None)
    if isinstance(cached, dict):
        return cached
    abilitati = _malattia_abilitati_ids()
    if not abilitati:
        esito = {"elenco_attivo": False, "visibile": True, "per_tutti": False}
    else:
        name, email, legacy_id = _legacy_identity(request)
        mio_id = _resolve_anagrafica_employee_id_for_user(
            legacy_user_id=legacy_id,
            email=email,
            username=request.user.get_username(),
            name=name,
        )
        abilitato = mio_id is not None and int(mio_id) in abilitati
        esito = {"elenco_attivo": True, "visibile": abilitato, "per_tutti": abilitato}
    setattr(request, "_assenze_malattia_cache", esito)
    return esito


def _autocorreggi_fine(dt_start: datetime | None, dt_end: datetime | None) -> tuple[datetime | None, str]:
    """Riallinea la fine quando non e' successiva all'inizio.

    Capitava di compilare l'orario al contrario (inizio 14:00, fine 09:00) e di
    ricevere solo un errore secco. Quando la fine non e' successiva all'inizio la
    si riporta a ``inizio + AUTO_FINE_MINUTI`` **sul giorno dell'inizio**, e si
    restituisce l'avviso da mostrare a chi compila: il dato non cambia in
    silenzio. Le richieste su piu' giorni (fine in una data successiva) non
    vengono toccate.
    """
    if dt_start is None or dt_end is None:
        return dt_end, ""
    if dt_end > dt_start:
        return dt_end, ""
    corretta = dt_start + timedelta(minutes=AUTO_FINE_MINUTI)
    return corretta, (
        f"L'ora di fine non era successiva all'inizio: impostata automaticamente "
        f"alle {corretta:%H:%M} del {corretta:%d/%m/%Y}."
    )


def _validate_business_rules(
    *,
    tipo: str,
    dt_start: datetime | None,
    dt_end: datetime | None,
    person_name: str = "",
    person_email: str = "",
    person_anagrafica_id: int | None = None,
    exclude_item_id: int | None = None,
    shortcut=None,
) -> tuple[str, str]:
    if dt_start is None or dt_end is None:
        return "Compila data e ora inizio/fine.", ""
    if dt_end <= dt_start:
        return "La data/ora di fine deve essere successiva all'inizio.", ""

    # Durata rapida: l'utente può cambiare solo la data, non l'orario.
    shortcut_key = str(shortcut or "").strip().lower()
    if shortcut_key and shortcut_key != SHORTCUT_CUSTOM:
        preset = SHORTCUT_PRESETS.get(shortcut_key)
        if preset is None:
            return "Durata rapida non valida.", ""
        if dt_start.date() != dt_end.date():
            return "Con una durata rapida la richiesta deve restare nello stesso giorno.", ""
        if (dt_start.strftime("%H:%M"), dt_end.strftime("%H:%M")) != preset:
            return "Con una durata rapida puoi modificare solo la data, non l'orario.", ""

    tipo_ui = _norm_tipo(tipo)
    warning = ""
    if tipo_ui in _TIPI_UNO_PER_PERIODO:
        gia = _assenza_sovrapposta(
            person_name=person_name,
            person_email=person_email,
            dt_start=dt_start,
            dt_end=dt_end,
            exclude_item_id=exclude_item_id,
        )
        if gia:
            return _messaggio_sovrapposta(gia), ""
    if tipo_ui == "Permesso":
        if dt_start.date() != dt_end.date():
            return "Il permesso deve iniziare e finire nello stesso giorno.", ""
        minutes = (dt_end - dt_start).total_seconds() / 60.0
        if minutes < PERMESSO_MIN_MINUTES:
            return "Il permesso deve durare almeno 30 minuti.", ""
    if tipo_ui == "Ferie":
        if dt_end.date() <= dt_start.date():
            return "Le ferie devono coprire più di un giorno.", ""
        if (dt_start.hour, dt_start.minute, dt_end.hour, dt_end.minute) != (0, 0, 23, 59):
            return "Le ferie devono coprire giornate intere: orario 00:00-23:59.", ""
    if tipo_ui == "Flessibilità":
        # La flessibilita' non spetta a tutti e non ha orari liberi: entrambe le
        # regole sono configurate in Impostazioni (vedi FlessibilitaAbilitato /
        # FlessibilitaImpostazioni).
        if not _flessibilita_abilitata_per(person_anagrafica_id):
            return (
                "La flessibilità non è abilitata per questo dipendente: "
                "l'Amministrazione può abilitarla dalle impostazioni del modulo.",
                "",
            )
        conf = _flessibilita_config()
        ora_inizio = dt_start.strftime("%H:%M")
        ora_fine = dt_end.strftime("%H:%M")
        if ora_inizio not in conf.entrate:
            return (
                "Orario di entrata non ammesso per la flessibilità: "
                f"scegli fra {', '.join(conf.entrate)}.",
                "",
            )
        if ora_fine not in conf.uscite:
            return (
                "Orario di uscita non ammesso per la flessibilità: "
                f"scegli fra {', '.join(conf.uscite)}.",
                "",
            )
        diff_hours = (dt_end - dt_start).total_seconds() / 3600.0
        if diff_hours < 9:
            return "Devi fare almeno 8 ore lavorative più 1 ora di pausa: altrimenti usa Permesso.", ""
        if diff_hours > 10:
            return "Orario non valido per Flessibilità: durata massima consentita 10 ore.", ""

        week_start, week_end = _week_window(dt_start)
        used = _count_flessibilita_week(
            person_name=person_name,
            person_email=person_email,
            week_start=week_start,
            week_end=week_end,
            exclude_item_id=exclude_item_id,
        )
        if used >= 2:
            return "Hai già richiesto 2 flessibilità in questa settimana.", ""
        if abs(diff_hours - 10.0) < 0.001:
            warning = "Con 10 ore, la pausa pranzo prevista è di 2 ore (12:00-14:00)."

    return "", warning


def _resolve_capo_option_value_from_ids(
    *,
    local_id: int | None,
    lookup_id: int | None,
    capi: list[dict],
) -> str:
    for capo in capi:
        if local_id is not None and _as_int(capo.get("LegacyUserId")) == local_id:
            return _capo_option_value(capo)
        legacy_lookup = _as_int(capo.get("LegacyLookupId"))
        if lookup_id is not None and legacy_lookup == lookup_id:
            return _capo_option_value(capo)
        option_lookup = _as_int(capo.get("LookupId"))
        if lookup_id is not None and option_lookup == lookup_id:
            return _capo_option_value(capo)

    if lookup_id is None or not _legacy_capi_table_exists():
        return ""
    cols = legacy_table_columns("capi_reparto")
    select_cols = []
    if "indirizzo_email" in cols:
        select_cols.append("indirizzo_email")
    if "title" in cols:
        select_cols.append("title")
    if not select_cols:
        return ""
    base_sql = f"SELECT {_quoted_columns(select_cols)} FROM capi_reparto WHERE sharepoint_item_id = %s"
    sql = _select_limited(base_sql, "ORDER BY id DESC", 1)
    rows = _fetch_all_dict(sql, [int(lookup_id)])
    if not rows:
        return ""
    row = rows[0]
    email = str(row.get("indirizzo_email") or "").strip()
    title = str(row.get("title") or "").strip()
    return email or title


def _prepare_row_data(data: dict) -> dict:
    cols = legacy_table_columns("assenze")
    return {k: v for k, v in data.items() if k in cols}


def _fetch_first_row_from_cursor(cursor):
    while True:
        if getattr(cursor, "description", None):
            try:
                return cursor.fetchone()
            except Exception:
                pass
        try:
            has_next = cursor.nextset()
        except Exception:
            return None
        if not has_next:
            return None


def _insert_row_and_return_id(cursor, table: str, cols: list[str], values: list[object]) -> int | None:
    placeholders = ", ".join(["%s"] * len(cols))
    quoted_table = _quote_identifier(table)
    quoted_cols = _quoted_columns(cols)
    vendor = _db_vendor()
    if vendor == "sqlite":
        cursor.execute(f"INSERT INTO {quoted_table} ({quoted_cols}) VALUES ({placeholders})", values)
        return int(cursor.lastrowid) if cursor.lastrowid else None
    if vendor in {"microsoft", "mssql", "sql_server"}:
        cursor.execute(
            (
                "DECLARE @inserted_ids TABLE (id int); "
                f"INSERT INTO {quoted_table} ({quoted_cols}) "
                f"OUTPUT INSERTED.id INTO @inserted_ids VALUES ({placeholders}); "
                "SELECT TOP 1 id FROM @inserted_ids;"
            ),
            values,
        )
        row_inserted = _fetch_first_row_from_cursor(cursor)
        if row_inserted and row_inserted[0] is not None:
            return int(row_inserted[0])
        return None
    cursor.execute(f"INSERT INTO {quoted_table} ({quoted_cols}) VALUES ({placeholders})", values)
    if getattr(cursor, "lastrowid", None):
        return int(cursor.lastrowid)
    cursor.execute("SELECT CAST(SCOPE_IDENTITY() AS int)")
    row_inserted = _fetch_first_row_from_cursor(cursor)
    if row_inserted and row_inserted[0] is not None:
        return int(row_inserted[0])
    return None


def _find_inserted_assenza_id(row: dict) -> int | None:
    match_fields = [
        "sharepoint_item_id",
        "nome_lookup_id",
        "copia_nome",
        "email_esterna",
        "tipo_assenza",
        "capo_reparto_id",
        "capo_reparto_lookup_id",
        "data_inizio",
        "data_fine",
        "motivazione_richiesta",
        "certificato_medico",
        "salta_approvazione",
        "consenso",
        "moderation_status",
        _APPROVAZIONE_DATETIME_COL,
    ]
    clauses: list[str] = []
    params: list[object] = []
    for field in match_fields:
        if field not in row:
            continue
        quoted_field = _quote_identifier(field)
        value = row.get(field)
        if value is None:
            clauses.append(f"{quoted_field} IS NULL")
        else:
            clauses.append(f"{quoted_field} = %s")
            params.append(value)
    if not clauses:
        return None
    sql = _select_limited(f"SELECT id FROM assenze WHERE {' AND '.join(clauses)}", "ORDER BY id DESC", 1)
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params)
        existing = cursor.fetchone()
    if existing and existing[0] is not None:
        return int(existing[0])
    return None


def _update_assenza(item_id: int, updates: dict) -> bool:
    row = _prepare_row_data(updates)
    if not row:
        return False
    sets = ", ".join(f"{_quote_identifier(k)} = %s" for k in row.keys())
    with connections["default"].cursor() as cursor:
        cursor.execute(f"UPDATE assenze SET {sets} WHERE id = %s", [*list(row.values()), int(item_id)])
        ok = bool(cursor.rowcount)
    if ok and ({"consenso", "moderation_status"} & set(updates)):
        # Permesso ripetuto: la decisione sulla prima richiesta vale per i giorni in attesa.
        from .. import serie

        serie.propaga(item_id)
    return ok


def _delete_assenza(item_id: int) -> bool:
    from ..models import AssenzaOrigineSharePoint

    with connections["default"].cursor() as cursor:
        cursor.execute("DELETE FROM assenze WHERE id = %s", [int(item_id)])
        deleted = bool(cursor.rowcount)
    if deleted:
        AssenzaOrigineSharePoint.objects.filter(assenza_id=int(item_id)).delete()
    return deleted


def _get_assenza(item_id: int) -> dict | None:
    if not _table_exists("assenze"):
        return None
    cols = legacy_table_columns("assenze")
    wanted = [
        "id",
        "sharepoint_item_id",
        "nome_lookup_id",
        "capo_reparto_id",
        "capo_reparto_lookup_id",
        "copia_nome",
        "email_esterna",
        "utente_id",
        "aliasusername",
        "tipo_assenza",
        "data_inizio",
        "data_fine",
        "motivazione_richiesta",
        "certificato_medico",
        "salta_approvazione",
        "consenso",
        "moderation_status",
        _APPROVAZIONE_DATETIME_COL,
        "note_gestione",
        "created_datetime",
    ]
    selected = [col for col in wanted if col in cols]
    if "id" not in selected:
        return None
    rows = _fetch_all_dict(f"SELECT {_quoted_columns(selected)} FROM assenze WHERE id = %s", [int(item_id)])
    return rows[0] if rows else None


# ─── Persona e capo su SharePoint (colonne lookup) ────────────────────────────
# Nella lista assenze «Nome» punta alla lista DIPENDENTI e «Capo Reparto» alla
# lista Caporeparto: SharePoint vuole l'id dell'elemento, non il nome. Il portale
# sceglie il capo dall'anagrafica (responsabile dell'area aziendale), quindi l'id
# si cerca per email nella lista Caporeparto. Le tabelle locali dipendenti /
# capi_reparto sono copie storiche e non conoscono i responsabili d'area.

_SP_LOOKUP_MAPS_CACHE_KEY = "assenze:sp_lookup_maps:v1"
_SP_LOOKUP_MAPS_TTL = 60 * 60
_SP_NOME_LOOKUP_COLUMN = "Nome"
_SP_CAPO_LOOKUP_COLUMN = "C_x002e_Reparto"
_SP_CAPO_EMAIL_FIELD = "IndirizozEmail"  # sic: il nome interno della colonna SharePoint ha il refuso
_SP_DIPENDENTE_USERNAME_FIELD = "USERNAME"


def _graph_get_pages(url: str) -> list[dict]:
    rows: list[dict] = []
    while url:
        r = requests.get(url, headers=_graph_headers(), timeout=25)
        if r.status_code != 200:
            raise RuntimeError(f"Graph GET {r.status_code}: {r.text[:300]}")
        payload = r.json()
        rows.extend(payload.get("value", []) or [])
        url = payload.get("@odata.nextLink")
    return rows


def _name_tokens_key(value) -> str:
    """Nominativo come insieme di parole: «BOVA LUCA» e «Luca Bova» coincidono."""
    return " ".join(sorted(_sync_name_key(value).split()))


def _index_unique_sp_items(items: list[dict], key_fn) -> dict[str, int]:
    """Indice chiave -> id elemento. Una chiave presente su due elementi e' ambigua e si scarta."""
    index: dict[str, int] = {}
    ambiguous: set[str] = set()
    for item in items:
        item_id = _as_int(item.get("id"))
        key = key_fn(item.get("fields") or {})
        if item_id is None or not key:
            continue
        if key in index and index[key] != item_id:
            ambiguous.add(key)
        index[key] = item_id
    for key in ambiguous:
        index.pop(key, None)
    return index


def _sp_lookup_maps() -> dict:
    """Tabelle email/username/nominativo -> id delle liste Caporeparto e DIPENDENTI.

    Lette da Graph solo durante l'invio (job in background, mai dalle pagine) e
    tenute in cache un'ora. Le liste si ricavano dalle colonne lookup della lista
    assenze, senza configurazione. Un errore Graph si propaga: l'invio fallisce e
    la richiesta resta in coda per il giro successivo.
    """
    cached = cache.get(_SP_LOOKUP_MAPS_CACHE_KEY)
    if isinstance(cached, dict):
        return cached

    gs = _graph_settings()
    lists_url = f"https://graph.microsoft.com/v1.0/sites/{gs['site_id']}/lists"
    columns = _graph_get_pages(f"{lists_url}/{gs['list_id_assenze']}/columns")
    target = {str(c.get("name") or ""): str((c.get("lookup") or {}).get("listId") or "") for c in columns}

    maps: dict[str, dict[str, int]] = {"capi_email": {}, "dip_username": {}, "dip_nome": {}}
    capi_list = target.get(_SP_CAPO_LOOKUP_COLUMN)
    if capi_list:
        capi = _graph_get_pages(
            f"{lists_url}/{capi_list}/items?$expand=fields($select={_SP_CAPO_EMAIL_FIELD})&$top=999"
        )
        maps["capi_email"] = _index_unique_sp_items(
            capi, lambda f: str(f.get(_SP_CAPO_EMAIL_FIELD) or "").strip().lower()
        )
    nomi_list = target.get(_SP_NOME_LOOKUP_COLUMN)
    if nomi_list:
        dipendenti = _graph_get_pages(
            f"{lists_url}/{nomi_list}/items?$expand=fields($select=Title,{_SP_DIPENDENTE_USERNAME_FIELD})&$top=999"
        )
        maps["dip_username"] = _index_unique_sp_items(
            dipendenti, lambda f: str(f.get(_SP_DIPENDENTE_USERNAME_FIELD) or "").strip().lower()
        )
        maps["dip_nome"] = _index_unique_sp_items(dipendenti, lambda f: _name_tokens_key(f.get("Title")))

    cache.set(_SP_LOOKUP_MAPS_CACHE_KEY, maps, timeout=_SP_LOOKUP_MAPS_TTL)
    return maps


def _capo_email_for_row(row: dict) -> str:
    """Email del capo che approva la richiesta, con la stessa regola del form (area aziendale)."""
    capi = _load_capi_options()
    # Stessi giorni del form: tutto il periodo, o tutta la serie se è un permesso
    # ripetuto (un solo approvatore per la serie).
    from .. import serie

    request_days = serie.giorni_di(row.get("id")) or _giorni_periodo(row.get("data_inizio"), row.get("data_fine"))
    option = ""
    try:
        option, _escalated = _effective_capo_option(
            name=str(row.get("copia_nome") or ""),
            email=str(row.get("email_esterna") or ""),
            username=str(row.get("aliasusername") or ""),
            legacy_user_id=_as_int(row.get("utente_id")),
            capi=capi,
            request_days=request_days,
        )
    except Exception:
        logger.warning("[assenze:sp_push] assenza %s: capo non risolto", row.get("id"), exc_info=True)
    if "@" not in str(option or ""):
        # Il vecchio lookup salvato sulla riga puo' puntare al caporeparto storico: non lo si usa.
        option = _resolve_capo_option_value_from_ids(
            local_id=_as_int(row.get("capo_reparto_id")), lookup_id=None, capi=capi
        )
    option = str(option or "").strip().lower()
    return option if "@" in option else ""


def _sp_lookup_ids_for_row(row: dict, maps: dict) -> tuple[int | None, int | None]:
    """(id DIPENDENTI, id Caporeparto) per la richiesta."""
    dip_username = maps.get("dip_username") or {}
    email = str(row.get("email_esterna") or "").strip().lower()
    candidates = [
        str(row.get("aliasusername") or "").strip().lower(),
        email,
        email.split("@", 1)[0] if "@" in email else "",
    ]
    nome_id = next((dip_username[c] for c in candidates if c and c in dip_username), None)
    if nome_id is None:
        name_key = _name_tokens_key(row.get("copia_nome"))
        nome_id = (maps.get("dip_nome") or {}).get(name_key) if name_key else None

    capo_email = _capo_email_for_row(row)
    capo_id = (maps.get("capi_email") or {}).get(capo_email) if capo_email else None
    return nome_id, capo_id


def _fill_sp_lookups(item_id: int, row: dict) -> list[str]:
    """Compila persona e capo SharePoint della richiesta prima dell'invio.

    Aggiorna ``row`` e la tabella locale; ritorna i campi rimasti senza
    corrispondenza ("nome", "capo"), che il Run-log conta.
    """
    maps = _sp_lookup_maps()
    nome_id, capo_id = _sp_lookup_ids_for_row(row, maps)
    updates: dict = {}
    if nome_id is not None and nome_id != _as_int(row.get("nome_lookup_id")):
        updates["nome_lookup_id"] = nome_id
    if capo_id is not None and capo_id != _as_int(row.get("capo_reparto_lookup_id")):
        updates["capo_reparto_lookup_id"] = capo_id
    if updates:
        row.update(updates)
        _update_assenza(item_id, updates)

    missing = []
    if _as_int(row.get("nome_lookup_id")) is None:
        missing.append("nome")
    if capo_id is None:
        missing.append("capo")
    if missing:
        logger.warning("[assenze:sp_push] assenza %s: nessuna corrispondenza SharePoint per %s", item_id, ", ".join(missing))
    return missing


def _sp_fields_from_row(row: dict) -> dict:
    tipo = _tipo_for_graph(row.get("tipo_assenza"), row.get("motivazione_richiesta"))
    consenso = _norm_consenso(row.get("consenso"))
    fields = {
        "CopiaNome": str(row.get("copia_nome") or ""),
        "emailesterna": str(row.get("email_esterna") or ""),
        "Tipoassenza": tipo,
        "Motivazionerichiesta": _strip_tipo_metadata_from_motivazione(row.get("motivazione_richiesta")),
        "Salta_x0020_approvazione": bool(_as_bool(row.get("salta_approvazione"))),
        "Consenso": consenso,
    }
    nome_lookup = _as_int(row.get("nome_lookup_id"))
    capo_lookup = _as_int(row.get("capo_reparto_lookup_id"))
    if nome_lookup is not None:
        fields["NomeLookupId"] = nome_lookup
    if capo_lookup is not None:
        fields["C_x002e_RepartoLookupId"] = capo_lookup
    dt_start = _to_isoz(row.get("data_inizio"))
    dt_end = _to_isoz(row.get("data_fine"))
    if dt_start:
        fields["Data_x0020_inizio"] = dt_start
    if dt_end:
        fields["Datafine"] = dt_end
    return fields


def _sync_one_to_sharepoint(item_id: int, force_update: bool = True) -> dict:
    row = _get_assenza(item_id)
    if not row:
        return {"ok": False, "error": "Record non trovato"}
    if not _graph_configured():
        return {"ok": False, "error": "SharePoint non configurato"}

    sp_id = str(row.get("sharepoint_item_id") or "").strip()
    # Persona e capo ricalcolati a ogni invio; se Graph non risponde l'eccezione
    # risale e la richiesta resta in coda.
    lookup_missing = _fill_sp_lookups(item_id, row)
    fields = _sp_fields_from_row(row)

    if sp_id and force_update:
        ok, payload = _graph_update(sp_id, fields)
        if not ok:
            return {"ok": False, "error": str(payload)}
        _update_assenza(item_id, {"modified_datetime": timezone.now()})
        return {"ok": True, "action": "update", "sharepoint_item_id": sp_id, "lookup_missing": lookup_missing}

    ok, payload = _graph_create(fields)
    if not ok:
        return {"ok": False, "error": str(payload)}
    created_sp_id = str((payload or {}).get("id") or "").strip()
    if not created_sp_id:
        return {"ok": False, "error": "Risposta SharePoint senza item_id"}
    _update_assenza(item_id, {"sharepoint_item_id": created_sp_id, "modified_datetime": timezone.now()})
    # Creata dal portale: la gestisce il portale, il flusso SharePoint la ignora.
    _record_sp_origin(item_id, created_sp_id, creata_su_sharepoint=False, overwrite=True)
    return {"ok": True, "action": "create", "sharepoint_item_id": created_sp_id, "lookup_missing": lookup_missing}

def _sp_item_to_local(item: dict) -> tuple[str, dict]:
    fields = item.get("fields") or {}
    sp_id = str(item.get("id") or "").strip()
    if not sp_id:
        raise ValueError("SharePoint item senza id")

    consenso = _norm_consenso(fields.get("Consenso"))
    # SharePoint puo restituire un campo custom "Consenso" gia aggiornato mentre
    # il system field "_ModerationStatus" resta ancora a 2 ("In attesa").
    # In quel caso il valore esplicito scelto dal CAR deve vincere, altrimenti
    # il pull successivo rimette la riga tra le richieste pendenti.
    mod_status = _as_int(fields.get("_ModerationStatus"))
    if mod_status in {0, 1, 3, 4}:
        consenso = _MOD_TO_CONSENSO.get(str(mod_status), consenso)
    elif mod_status == 2 and consenso != "In attesa":
        mod_status = _CONSENSO_TO_MOD.get(consenso, 2)
    elif mod_status is None:
        mod_status = _CONSENSO_TO_MOD.get(consenso, 2)

    raw_tipo = fields.get("Tipoassenza")
    data = {
        "sharepoint_item_id": sp_id,
        "nome_lookup_id": _as_int(fields.get("NomeLookupId")),
        "copia_nome": str(fields.get("CopiaNome") or "").strip(),
        "email_esterna": str(fields.get("emailesterna") or "").strip().lower(),
        "tipo_assenza": _tipo_for_storage(raw_tipo),
        "capo_reparto_lookup_id": _as_int(fields.get("C_x002e_RepartoLookupId")),
        "data_inizio": _parse_sp_dt(fields.get("Data_x0020_inizio")),
        "data_fine": _parse_sp_dt(fields.get("Datafine")),
        "motivazione_richiesta": _motivazione_for_storage(raw_tipo, fields.get("Motivazionerichiesta")),
        "salta_approvazione": bool(_as_bool(fields.get("Salta_x0020_approvazione"))),
        "consenso": consenso,
        "moderation_status": mod_status,
        "created_datetime": _parse_sp_dt(item.get("createdDateTime")),
        "modified_datetime": _parse_sp_dt(item.get("lastModifiedDateTime")),
    }
    return sp_id, data


def _effective_status(consenso, moderation_status, *, default_pending: bool = False) -> tuple[int | None, str]:
    parsed, label = _status_from_moderation(moderation_status, default_pending=default_pending)
    if label != "N/D":
        return parsed, label
    consenso_norm = _norm_consenso(consenso)
    return _CONSENSO_TO_MOD.get(consenso_norm, 2), consenso_norm


def _diagnose_sharepoint_sync_item(item_id: int) -> dict | None:
    current = _get_assenza(item_id)
    if not current:
        return None

    local_status, local_label = _effective_status(current.get("consenso"), current.get("moderation_status"), default_pending=True)
    sp_id = str(current.get("sharepoint_item_id") or "").strip()
    row = {
        "id": int(item_id),
        "sharepoint_item_id": sp_id,
        "dipendente": str(current.get("copia_nome") or "N/D"),
        "inizio_label": _dt_label(current.get("data_inizio")),
        "fine_label": _dt_label(current.get("data_fine")),
        "local_status_label": local_label,
        "sp_consenso_field": "-",
        "sp_moderation_label": "-",
        "sp_resolved_status": "-",
        "level": "warn",
        "diagnostic": "",
    }

    if not sp_id:
        row["diagnostic"] = "Record solo locale: sharepoint_item_id assente."
        return row

    try:
        item = _graph_get_item(sp_id)
    except Exception as exc:
        row["level"] = "error"
        row["diagnostic"] = f"Errore Graph: {exc}"
        return row

    if not item:
        row["level"] = "error"
        row["diagnostic"] = "Item SharePoint non trovato."
        return row

    fields = item.get("fields") or {}
    sp_consenso_field = _norm_consenso(fields.get("Consenso"))
    sp_moderation_status = _as_int(fields.get("_ModerationStatus"))
    _, sp_payload = _sp_item_to_local(item)
    sp_resolved_status, sp_resolved_label = _effective_status(
        sp_payload.get("consenso"),
        sp_payload.get("moderation_status"),
        default_pending=True,
    )

    row["sp_consenso_field"] = sp_consenso_field
    row["sp_moderation_label"] = (
        _MOD_TO_CONSENSO.get(str(sp_moderation_status), "-") if sp_moderation_status is not None else "-"
    )
    row["sp_resolved_status"] = sp_resolved_label

    if sp_moderation_status == 2 and sp_consenso_field != "In attesa":
        row["level"] = "warn"
        row["diagnostic"] = (
            f'SharePoint incoerente: "_ModerationStatus" e In attesa ma "Consenso" e {sp_consenso_field}.'
        )
    elif sp_resolved_status != local_status or sp_resolved_label != local_label:
        row["level"] = "warn"
        row["diagnostic"] = "Locale e SharePoint non sono allineati."
    else:
        row["level"] = "ok"
        row["diagnostic"] = "Allineato."

    return row


# ─────────────────────────────────────────────────────────────────────────────
# Sincronizzazione SharePoint in background
#
# Nessuna chiamata Graph durante il caricamento delle pagine. Le modifiche locali
# entrano nella coda AssenzaSharePointOutbox; il job django-q
# "assenze_sharepoint_sync" (ogni 5 minuti) prima svuota la coda verso
# SharePoint, poi legge solo gli elementi cambiati (delta query). Un record con
# modifiche ancora in coda non viene sovrascritto dalla lettura: vince la
# modifica locale non ancora inviata.
# ─────────────────────────────────────────────────────────────────────────────


# ─── Chi gestisce la richiesta ───────────────────────────────────────────────
# Durante la convivenza ogni richiesta la gestisce il sistema in cui e' nata:
# quelle create su SharePoint le approva il flusso Power Automate (sul portale
# restano in sola lettura); quelle create sul portale le approva il portale (il
# flusso le ignora: autore "App di SharePoint"). Le scritture della
# sincronizzazione non fanno partire le automazioni del portale, altrimenti le
# mail partirebbero due volte.

_AUTOMATION_SKIP_SESSION_KEY = "hub_skip_automation"
_SP_APP_AUTHOR_NAMES = {"sharepoint app", "app di sharepoint"}
_SP_MANAGED_ERROR = (
    "Richiesta nata su SharePoint: approvazione, modifica ed eliminazione si fanno "
    "dall'app SharePoint. Sul portale è in sola lettura."
)
_SQLSERVER_IN_CHUNK = 1000  # SQL Server accetta al massimo 2100 parametri per query


def _set_automation_queue_skip(enabled: bool) -> None:
    """Accende o spegne il flag di sessione letto dai trigger ``trg_assenze_automation_*``.

    Solo SQL Server (su SQLite non ci sono trigger). Va sempre spento in un
    ``finally``: la connessione del worker django-q e' riusata dai task successivi.
    """
    if _db_vendor() != "microsoft":
        return
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "EXEC sys.sp_set_session_context @key = %s, @value = %s",
            [_AUTOMATION_SKIP_SESSION_KEY, 1 if enabled else None],
        )


def _sp_item_created_by_portal(item: dict) -> bool:
    """True se l'elemento SharePoint l'ha creato un'app (il portale), non una persona."""
    created_by = item.get("createdBy") or {}
    if created_by.get("application"):
        return True
    user_name = str((created_by.get("user") or {}).get("displayName") or "").strip().lower()
    return user_name in _SP_APP_AUTHOR_NAMES


def _record_sp_origin(assenza_id, sharepoint_item_id, *, creata_su_sharepoint: bool, overwrite: bool = False) -> None:
    """Registra dove e' nata una richiesta. Senza ``overwrite`` non corregge un'origine gia' nota."""
    from ..models import AssenzaOrigineSharePoint as Origine

    local_id = _as_int(assenza_id)
    if local_id is None:
        return
    values = {
        "sharepoint_item_id": str(sharepoint_item_id or "")[:64],
        "creata_su_sharepoint": bool(creata_su_sharepoint),
    }
    if overwrite:
        Origine.objects.update_or_create(assenza_id=local_id, defaults=values)
    else:
        Origine.objects.get_or_create(assenza_id=local_id, defaults=values)


def _sharepoint_managed_ids(item_ids) -> set[int]:
    """Id delle richieste nate su SharePoint, in sola lettura sul portale."""
    from ..models import AssenzaOrigineSharePoint as Origine

    ids = sorted({i for i in (_as_int(x) for x in item_ids) if i is not None})
    if not ids or not _graph_configured():
        return set()
    managed: set[int] = set()
    for start in range(0, len(ids), _SQLSERVER_IN_CHUNK):
        chunk = ids[start:start + _SQLSERVER_IN_CHUNK]
        managed.update(
            Origine.objects.filter(assenza_id__in=chunk, creata_su_sharepoint=True).values_list("assenza_id", flat=True)
        )
    return managed


def _mark_sharepoint_managed(rows: list[dict]) -> None:
    """Aggiunge ``gestita_sp`` a ogni riga: i template nascondono le azioni."""
    managed = _sharepoint_managed_ids(r.get("id") for r in rows)
    for row in rows:
        row["gestita_sp"] = _as_int(row.get("id")) in managed


def _sharepoint_managed_error(item_id):
    """Risposta 409 se la richiesta e' gestita su SharePoint, altrimenti None."""
    if _as_int(item_id) in _sharepoint_managed_ids([item_id]):
        return _json_error(_SP_MANAGED_ERROR, status=409)
    return None


def _sp_kick_push() -> None:
    """Chiede al cluster un invio immediato, a transazione confermata.

    Best-effort: se l'accodamento fallisce la coda la svuota il giro periodico.
    """

    def _enqueue():
        try:
            from django_q.tasks import async_task

            async_task("assenze.tasks.run_assenze_sharepoint_push")
        except Exception:
            logger.warning("[assenze:sp_push] invio immediato non accodato, provvede il job periodico", exc_info=True)

    transaction.on_commit(_enqueue)


def _sp_enqueue_upsert(item_id) -> dict:
    """Mette in coda l'invio a SharePoint di un record creato o modificato."""
    from django.db import IntegrityError
    from django.db.models import F

    from ..models import AssenzaSharePointOutbox as Outbox

    local_id = _as_int(item_id)
    if local_id is None or not _graph_configured():
        return {"ok": False, "reason": "not_configured"}

    bump = {"azione": Outbox.AZIONE_UPSERT, "versione": F("versione") + 1, "updated_at": timezone.now()}
    if not Outbox.objects.filter(assenza_id=local_id).update(**bump):
        try:
            with transaction.atomic():
                Outbox.objects.create(assenza_id=local_id, azione=Outbox.AZIONE_UPSERT)
        except IntegrityError:
            # Accodato in parallelo da un'altra richiesta: basta alzare la versione.
            Outbox.objects.filter(assenza_id=local_id).update(**bump)
    _sp_kick_push()
    return {"ok": True, "queued": True}


def allinea_dopo_automazione(item_id, colonne) -> dict:
    """Un'automazione ha scritto sulla riga (es. approvazione via mail): stato coerente e invio a SharePoint.

    ``update_trigger_record`` cambia solo ``moderation_status``. Senza questo
    passaggio ``consenso`` restava «In attesa», a SharePoint partiva quel testo
    (o niente) e la lettura successiva riportava la richiesta «In attesa»
    sopra l'approvazione (#9656, #9727). L'allineamento di ``consenso`` gira con
    il flag che spegne i trigger delle automazioni: le mail sono già partite.
    """
    local_id = _as_int(item_id)
    if local_id is None:
        return {"ok": False, "reason": "id"}
    if "moderation_status" in {str(c) for c in (colonne or ())}:
        current = _get_assenza(local_id) or {}
        mod = _as_int(current.get("moderation_status"))
        consenso = _MOD_TO_CONSENSO.get(str(mod)) if mod is not None else None
        if consenso and _norm_consenso(current.get("consenso")) != consenso:
            updates = {"consenso": consenso, "modified_datetime": timezone.now()}
            if _has_assenze_column(_APPROVAZIONE_DATETIME_COL):
                if consenso == "Approvato" and not current.get(_APPROVAZIONE_DATETIME_COL):
                    updates[_APPROVAZIONE_DATETIME_COL] = timezone.now()
                elif consenso != "Approvato" and current.get(_APPROVAZIONE_DATETIME_COL):
                    updates[_APPROVAZIONE_DATETIME_COL] = None
            _set_automation_queue_skip(True)
            try:
                _update_assenza(local_id, updates)
            finally:
                _set_automation_queue_skip(False)
        from .. import serie

        serie.propaga(local_id)
    return _sp_enqueue_upsert(local_id)


def _sp_enqueue_delete(item_id, sharepoint_item_id) -> dict:
    """Mette in coda l'eliminazione su SharePoint di un record cancellato in locale.

    Va chiamata PRIMA di cancellare il record: se un invio di creazione e' in
    corso, la riga di coda raccoglie l'id SharePoint appena creato e il giro
    successivo lo elimina.
    """
    from django.db.models import F

    from ..models import AssenzaSharePointOutbox as Outbox

    local_id = _as_int(item_id)
    sp_id = str(sharepoint_item_id or "").strip()
    if local_id is None or not _graph_configured():
        return {"ok": False, "reason": "not_configured"}

    updated = Outbox.objects.filter(assenza_id=local_id).update(
        azione=Outbox.AZIONE_DELETE,
        sharepoint_item_id=sp_id,
        versione=F("versione") + 1,
        updated_at=timezone.now(),
    )
    if not updated:
        if not sp_id:
            # Mai arrivato su SharePoint e nessun invio in coda: nulla da fare.
            return {"ok": True, "queued": False}
        Outbox.objects.create(assenza_id=local_id, azione=Outbox.AZIONE_DELETE, sharepoint_item_id=sp_id)
    _sp_kick_push()
    return {"ok": True, "queued": True}


def _sp_push_outbox(limit: int = _SP_PUSH_BATCH) -> dict:
    """Svuota la coda verso SharePoint. Un solo invio alla volta (lock in cache)."""
    from django.db.models import F

    from ..models import AssenzaSharePointOutbox as Outbox

    if not _graph_configured():
        return {"ok": False, "skipped": True, "reason": "not_configured"}
    if not cache.add(_SP_PUSH_LOCK_KEY, "1", timeout=_SP_PUSH_LOCK_TTL):
        return {"ok": True, "skipped": True, "reason": "busy"}

    totals = {"created": 0, "updated": 0, "deleted": 0, "dropped": 0, "failed": 0, "senza_nome": 0, "senza_capo": 0}
    try:
        _set_automation_queue_skip(True)
        entries = list(Outbox.objects.order_by("tentativi", "updated_at")[: max(1, int(limit))])
        for entry in entries:
            try:
                if entry.azione == Outbox.AZIONE_DELETE:
                    if entry.sharepoint_item_id:
                        ok, err = _graph_delete(entry.sharepoint_item_id)
                        if not ok:
                            raise RuntimeError(str(err)[:500])
                        totals["deleted"] += 1
                    else:
                        totals["dropped"] += 1
                elif _get_assenza(entry.assenza_id) is None:
                    # Record cancellato senza passare dalla coda: niente da inviare.
                    totals["dropped"] += 1
                else:
                    result = _sync_one_to_sharepoint(entry.assenza_id, force_update=True)
                    if not result.get("ok"):
                        raise RuntimeError(str(result.get("error") or "invio fallito")[:500])
                    for campo in result.get("lookup_missing") or []:
                        if f"senza_{campo}" in totals:
                            totals[f"senza_{campo}"] += 1
                    if result.get("action") == "create":
                        totals["created"] += 1
                        # Se nel frattempo e' stata chiesta l'eliminazione, le serve l'id appena nato.
                        Outbox.objects.filter(
                            pk=entry.pk, azione=Outbox.AZIONE_DELETE, sharepoint_item_id=""
                        ).update(sharepoint_item_id=str(result.get("sharepoint_item_id") or ""))
                    else:
                        totals["updated"] += 1
                # Solo se nessuno ha modificato il record durante l'invio.
                Outbox.objects.filter(pk=entry.pk, versione=entry.versione).delete()
            except Exception as exc:
                totals["failed"] += 1
                Outbox.objects.filter(pk=entry.pk).update(
                    tentativi=F("tentativi") + 1,
                    ultimo_errore=str(exc)[:2000],
                    updated_at=timezone.now(),
                )
                logger.warning("[assenze:sp_push] assenza %s: invio fallito: %s", entry.assenza_id, exc)
    finally:
        _set_automation_queue_skip(False)
        cache.delete(_SP_PUSH_LOCK_KEY)

    return {
        "ok": totals["failed"] == 0,
        "mode": "outbox_push",
        "totals": totals,
        "pending": Outbox.objects.count(),
    }


def _find_assenza_id_by_sp_id(sp_id: str) -> int | None:
    rows = _fetch_all_dict("SELECT id FROM assenze WHERE sharepoint_item_id = %s", [str(sp_id)])
    return _as_int(rows[0].get("id")) if rows else None


def _sync_name_key(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).upper()


def _find_duplicate_assenza_id(payload: dict) -> int | None:
    """Richiesta gia' presente sul portale con la stessa chiave dell'import Excel.

    Chiave: (nominativo, giorno di inizio, giorno di fine). Serve a scartare gli
    elementi SharePoint non ancora collegati che il portale ha gia' registrato
    (import da file, o creati dal portale con collegamento mai salvato).
    """
    dt_start = payload.get("data_inizio")
    dt_end = payload.get("data_fine")
    name_key = _sync_name_key(payload.get("copia_nome"))
    if not isinstance(dt_start, datetime) or not isinstance(dt_end, datetime) or not name_key:
        return None
    day_start = dt_start.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = _fetch_all_dict(
        "SELECT id, copia_nome, data_fine FROM assenze WHERE data_inizio >= %s AND data_inizio < %s",
        [day_start, day_start + timedelta(days=1)],
    )
    for row in sorted(rows, key=lambda r: _as_int(r.get("id")) or 0):
        row_end = row.get("data_fine")
        if isinstance(row_end, str):
            row_end = _parse_input_dt(row_end)
        if isinstance(row_end, datetime) and timezone.is_aware(row_end):
            row_end = timezone.localtime(row_end).replace(tzinfo=None)
        if (
            isinstance(row_end, datetime)
            and row_end.date() == dt_end.date()
            and _sync_name_key(row.get("copia_nome")) == name_key
        ):
            return _as_int(row.get("id"))
    return None


def _esito_deciso_sul_portale(assenza_id: int) -> bool:
    """True se la richiesta è nata sul portale e ha già un esito (approvata o rifiutata).

    L'esito di queste richieste lo decide solo il portale. Sulla lista SharePoint un
    flusso mette lo stato nativo «Approvato» a tutto ciò che il portale invia, anche ai
    rifiuti: letto così com'è, trasformava ogni rifiuto in un'approvazione (#10625, #10652).
    """
    from ..models import AssenzaOrigineSharePoint as Origine

    if not Origine.objects.filter(assenza_id=assenza_id, creata_su_sharepoint=False).exists():
        return False
    current = _get_assenza(assenza_id) or {}
    return _as_int(current.get("moderation_status")) in (0, 1)


def _apply_sp_item_to_local(item: dict, row_id: int | None, *, assenze_cols, has_dip: bool, has_capi: bool) -> str:
    """Scrive un elemento SharePoint nella tabella locale. Ritorna 'inserted'/'updated'/'skipped'."""
    sp_id, payload = _sp_item_to_local(item)
    data = _prepare_row_data(payload)
    outcome = "updated"

    with connections["default"].cursor() as cursor:
        if row_id is None:
            cols = list(data.keys())
            row_id = _insert_row_and_return_id(cursor, "assenze", cols, [data[c] for c in cols])
            if row_id is None:
                row_id = _find_inserted_assenza_id(data)
            outcome = "inserted"
        else:
            updates = dict(data)
            updates.pop("sharepoint_item_id", None)
            if _esito_deciso_sul_portale(row_id):
                updates.pop("consenso", None)
                updates.pop("moderation_status", None)
            if updates:
                sets = ", ".join(f"{_quote_identifier(k)} = %s" for k in updates.keys())
                cursor.execute(f"UPDATE assenze SET {sets} WHERE id = %s", [*list(updates.values()), row_id])

        if row_id is None:
            return "skipped"

        _record_sp_origin(row_id, sp_id, creata_su_sharepoint=not _sp_item_created_by_portal(item))

        if has_dip and "dipendente_id" in assenze_cols and "nome_lookup_id" in assenze_cols:
            nome_lookup = _as_int(payload.get("nome_lookup_id"))
            if nome_lookup is not None:
                cursor.execute("SELECT id FROM dipendenti WHERE sharepoint_item_id = %s ORDER BY id DESC", [str(nome_lookup)])
                drow = cursor.fetchone()
                if drow and drow[0] is not None:
                    cursor.execute("UPDATE assenze SET dipendente_id = %s WHERE id = %s", [int(drow[0]), row_id])

        if has_capi and "capo_reparto_id" in assenze_cols and "capo_reparto_lookup_id" in assenze_cols:
            capo_lookup = _as_int(payload.get("capo_reparto_lookup_id"))
            if capo_lookup is not None:
                cursor.execute("SELECT id FROM capi_reparto WHERE sharepoint_item_id = %s ORDER BY id DESC", [str(capo_lookup)])
                crow = cursor.fetchone()
                if crow and crow[0] is not None:
                    cursor.execute("UPDATE assenze SET capo_reparto_id = %s WHERE id = %s", [int(crow[0]), row_id])
    return outcome


def _sp_refresh_motivazioni() -> None:
    """Aggiorna in cache le motivazioni della lista (lette dal job, non dalle pagine)."""
    values = _graph_get_motivazioni()
    if values:
        cache.set(_SP_MOTIVAZIONI_CACHE_KEY, values, timeout=_SP_MOTIVAZIONI_CACHE_TTL)


def _load_personal(name: str, email: str, limit: int = 20, *, prima_aperte: bool = False) -> list[dict]:
    """Le richieste di una persona, dalla più recente.

    ``prima_aperte``: quelle in attesa o non ancora finite vengono prime, così il
    limite taglia solo lo storico e mai un'assenza futura inserita da tempo.
    """
    if not _table_exists("assenze"):
        return []

    clauses = []
    params: list = []
    nome_sql, nome_params = _where_nome(name)
    if nome_sql:
        clauses.append(nome_sql)
        params.extend(nome_params)
    if email:
        clauses.append("UPPER(COALESCE(email_esterna,'')) = UPPER(%s)")
        params.append(email)
    if not clauses:
        return []

    _note_col = ", note_gestione" if _has_assenze_column("note_gestione") else ""
    _cert_col = ", certificato_medico" if _has_assenze_column("certificato_medico") else ""
    _creata_col = ", created_datetime" if _has_assenze_column("created_datetime") else ""
    base_sql = f"""
        SELECT
            id,
            tipo_assenza,
            data_inizio,
            data_fine,
            consenso,
            motivazione_richiesta,
            moderation_status{_note_col}{_cert_col}{_creata_col}
        FROM assenze
        WHERE ({' OR '.join(clauses)})
    """
    ordine = "COALESCE(created_datetime, data_inizio) DESC, id DESC"
    if prima_aperte:
        ordine = f"CASE WHEN COALESCE(moderation_status, 2) = 2 OR data_fine >= %s THEN 0 ELSE 1 END, {ordine}"
        params.append(timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None))
    sql = _select_limited(base_sql, f"ORDER BY {ordine}", limit)
    rows = _fetch_all_dict(sql, params)

    out = []
    for row in rows:
        moderation_status, moderation_label = _status_from_moderation(row.get("moderation_status"), default_pending=True)
        stato_value = moderation_label
        dt_inizio = row.get("data_inizio")
        dt_fine = row.get("data_fine")
        out.append(
            {
                "id": row.get("id"),
                "tipo": _tipo_for_display(row.get("tipo_assenza"), row.get("motivazione_richiesta")),
                "tipo_raw": _tipo_for_display(row.get("tipo_assenza"), row.get("motivazione_richiesta")),
                "consenso": stato_value,
                "stato": stato_value,
                "inizio_label": _dt_label(dt_inizio),
                "fine_label": _dt_label(dt_fine),
                "inizio": _dt_label(dt_inizio),
                "fine": _dt_label(dt_fine),
                "inizio_iso": _to_isoz(dt_inizio) or "",
                "fine_iso": _to_isoz(dt_fine) or "",
                "motivazione": _strip_tipo_metadata_from_motivazione(row.get("motivazione_richiesta")),
                "certificato_medico": str(row.get("certificato_medico") or ""),
                "note_gestione": str(row.get("note_gestione") or ""),
                "moderation_status": moderation_status,
                "moderation_label": moderation_label,
                "creata_label": _dt_label(row.get("created_datetime")),
            }
        )
    _mark_sharepoint_managed(out)
    return out


# Iscrizioni che non contano più per l'avviso «corso nei giorni richiesti»:
# corso già chiuso per la persona (completato, non idoneo) o abbandonato.
_ISCRIZIONI_CHIUSE = ("COMPLETATO", "NON_IDONEO", "RITIRATO")


def _sessioni_formazione_nel_periodo(legacy_ids, d_min, d_max) -> dict:
    """Sessioni di formazione ancora da frequentare che possono toccare [d_min, d_max].

    Ritorna ``{legacy_id: [(sessione, giorni_lezione)]}``; ``giorni_lezione`` è
    l'insieme delle date delle lezioni (vuoto se l'edizione non ha calendario).
    Esclusi: edizioni annullate, corsi «Online: slide + test» (ognuno li fa quando
    può, non occupano giorni), iscrizioni chiuse (_ISCRIZIONI_CHIUSE) e corsi che
    la persona ha già completato in questa edizione o dopo.
    """
    out: dict[int, list] = {}
    legacy_ids = {int(x) for x in legacy_ids if x is not None}
    if not legacy_ids or d_min is None or d_max is None:
        return out
    try:
        from anagrafica.models_formazione import (
            TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson, TrainingSession,
        )
    except Exception:
        return out
    pairs = list(
        TrainingEnrollment.objects
        .filter(legacy_anagrafica_id__in=legacy_ids)
        .exclude(stato__in=_ISCRIZIONI_CHIUSE)
        .values_list("legacy_anagrafica_id", "sessione_id")
    )
    if not pairs:
        return out
    sess_ids = {int(sid) for _lid, sid in pairs}
    sessioni = {
        s.pk: s
        for s in (TrainingSession.objects
                  .select_related("corso")
                  .filter(pk__in=sess_ids, data_inizio__lte=d_max, data_fine__gte=d_min)
                  .exclude(stato="ANNULLATA")
                  .exclude(modalita="ONLINE"))
    }
    if not sessioni:
        return out
    giorni: dict[int, set] = {}
    for sid, giorno in (TrainingLesson.objects
                        .filter(sessione_id__in=list(sessioni))
                        .values_list("sessione_id", "data")):
        giorni.setdefault(int(sid), set()).add(giorno)
    # Completamenti validi: (persona, corso) -> data più recente.
    corsi_ids = {s.corso_id for s in sessioni.values()}
    fatti: dict[tuple, object] = {}
    for lid, cid, dc in (TrainingEmployeeRecord.objects
                         .filter(legacy_anagrafica_id__in=legacy_ids, corso_id__in=corsi_ids)
                         .values_list("legacy_anagrafica_id", "corso_id", "data_completamento")):
        key = (int(lid), int(cid))
        if dc and (key not in fatti or dc > fatti[key]):
            fatti[key] = dc
    for lid, sid in pairs:
        s = sessioni.get(int(sid))
        if s is None:
            continue
        fatto = fatti.get((int(lid), s.corso_id))
        if fatto is not None and fatto >= s.data_inizio:
            continue
        out.setdefault(int(lid), []).append((s, giorni.get(s.pk, set())))
    for lst in out.values():
        lst.sort(key=lambda t: t[0].data_inizio)
    return out


def _primo_giorno_corso(sessione, giorni_lezione, ds, de):
    """Primo giorno di [ds, de] occupato dal corso, o None.

    Con un calendario delle lezioni contano solo i giorni di lezione (un'edizione
    dal 25/11 al 30/12 con due lezioni non occupa tutto il mese); senza, il
    periodo dell'edizione.
    """
    if giorni_lezione:
        dentro = [g for g in giorni_lezione if ds <= g <= de]
        return min(dentro) if dentro else None
    if sessione.data_inizio <= de and sessione.data_fine >= ds:
        return max(sessione.data_inizio, ds)
    return None


def _attach_corsi_conflicts(rows: list[dict]) -> None:
    """Arricchisce in-place ogni riga assenza con `corsi_conflitto` e `n_corsi_conflitto`.

    Richiede `legacy_user_id`, `data_inizio_raw`, `data_fine_raw` sulle righe.
    Poche query batch per tutti i dipendenti coinvolti (vedi
    `_sessioni_formazione_nel_periodo` per cosa conta come corso).
    Se manca legacy_user_id (es. tabella senza `utente_id`) lascia 0 conflitti.
    """
    if not rows:
        return

    def _range(r):
        lid = r.get("legacy_user_id")
        try:
            lid = int(lid)
        except (TypeError, ValueError):
            return None
        ds = r.get("data_inizio_raw")
        de = r.get("data_fine_raw")
        if hasattr(ds, "date"):
            ds = ds.date()
        if hasattr(de, "date"):
            de = de.date()
        if ds is None:
            return None
        return lid, ds, de or ds

    ranges = []
    for r in rows:
        r["corsi_conflitto"] = []
        r["n_corsi_conflitto"] = 0
        ranges.append(_range(r))
    validi = [x for x in ranges if x]
    if not validi:
        return
    per_dip = _sessioni_formazione_nel_periodo(
        {x[0] for x in validi}, min(x[1] for x in validi), max(x[2] for x in validi),
    )
    for r, rg in zip(rows, ranges, strict=True):
        if not rg:
            continue
        lid, ds, de = rg
        conflitti = []
        for s, giorni_lezione in per_dip.get(lid, ()):
            if _primo_giorno_corso(s, giorni_lezione, ds, de) is None:
                continue
            conflitti.append({
                "id": s.pk,
                "code": s.corso.codice,
                "title": s.corso.titolo,
                "data_inizio": s.data_inizio,
                "data_fine":   s.data_fine,
                "stato_display": s.get_stato_display(),
                "url": f"/anagrafica/formazione/sessioni/{s.pk}/",
            })
        r["corsi_conflitto"] = conflitti
        r["n_corsi_conflitto"] = len(conflitti)


def _load_pending_for_manager(
    legacy_user_id: int | None,
    limit: int = 25,
    *,
    manager_name: str = "",
    manager_email: str = "",
) -> list[dict]:
    if not _table_exists("assenze"):
        return []
    manager_where_sql, manager_where_params, use_legacy_join = _combined_manager_assignment_where_clause(
        per_approvazione=True,
        legacy_user_id=legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
        assenze_alias="a",
        capi_alias="cr",
    )
    if not manager_where_sql:
        return []
    join_sql = " LEFT JOIN capi_reparto cr ON cr.id = a.capo_reparto_id " if use_legacy_join else ""
    coda_sql, coda_params = _sql_coda_attiva("a")

    _cert_col = ", a.certificato_medico" if _has_assenze_column("certificato_medico") else ""
    _utente_col = _col_utente_id("a")
    _creata_col = ", a.created_datetime" if _has_assenze_column("created_datetime") else ""
    _capo_cols = "".join(f", a.{col}" for col in ("capo_reparto_id", "capo_reparto_lookup_id") if _has_assenze_column(col))
    base_sql = f"""
        SELECT
            a.id,
            a.copia_nome AS dipendente,
            a.tipo_assenza,
            a.data_inizio,
            a.data_fine,
            a.consenso,
            a.moderation_status,
            a.motivazione_richiesta{_cert_col}{_utente_col}{_creata_col}{_capo_cols}
        FROM assenze a
        {join_sql}
        WHERE {manager_where_sql}
          AND {coda_sql}
    """
    sql = _select_limited(base_sql, "ORDER BY a.data_inizio DESC, a.id DESC", limit)
    rows = _applica_nominativo(_fetch_all_dict(sql, [*manager_where_params, *coda_params]))
    out = []
    for row in rows:
        moderation_status, moderation_label = _status_from_moderation(row.get("moderation_status"), default_pending=True)
        stato_value = moderation_label
        out.append(
            {
                "id": row.get("id"),
                "capo_reparto_id": row.get("capo_reparto_id"),
                "capo_reparto_lookup_id": row.get("capo_reparto_lookup_id"),
                "dipendente": str(row.get("dipendente") or "N/D"),
                "tipo": _tipo_for_display(row.get("tipo_assenza"), row.get("motivazione_richiesta")),
                "consenso": stato_value,
                "inizio_label": _dt_label(row.get("data_inizio")),
                "fine_label": _dt_label(row.get("data_fine")),
                "motivo": _strip_tipo_metadata_from_motivazione(row.get("motivazione_richiesta")),
                "certificato_medico": str(row.get("certificato_medico") or ""),
                "moderation_status": moderation_status,
                "legacy_user_id": row.get("utente_id"),
                "data_inizio_raw": row.get("data_inizio"),
                "data_fine_raw":   row.get("data_fine"),
                "creata_label": _dt_label(row.get("created_datetime")),
            }
        )
    _attach_corsi_conflicts(out)
    _mark_sharepoint_managed(out)
    return out


def riepilogo_per_capo(
    legacy_user_id: int | None,
    *,
    manager_name: str = "",
    manager_email: str = "",
    tutte: bool = False,
    limit: int = 8,
) -> dict:
    """Riepilogo per «Le mie attività»: quante richieste aspettano il capo e quali ha già
    accettato e non sono ancora finite. Stesso perimetro della coda (`_load_pending_for_manager`);
    ``tutte`` = intera azienda (ufficio Amministrazione).

    ``{"da_approvare": n, "approvate": n, "prossime": [{dipendente, tipo, inizio_label, fine_label}]}``
    """
    vuoto = {"da_approvare": 0, "approvate": 0, "prossime": []}
    if not _table_exists("assenze"):
        return vuoto
    if tutte:
        where_sql, where_params, join_sql = "1 = 1", [], ""
    else:
        where_sql, where_params, use_legacy_join = _combined_manager_assignment_where_clause(
            per_approvazione=True,
            legacy_user_id=legacy_user_id,
            manager_name=manager_name,
            manager_email=manager_email,
            assenze_alias="a",
            capi_alias="cr",
        )
        if not where_sql:
            return vuoto
        join_sql = " LEFT JOIN capi_reparto cr ON cr.id = a.capo_reparto_id " if use_legacy_join else ""
    coda_sql, coda_params = _sql_coda_attiva("a")
    oggi = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    if timezone.is_aware(oggi) and not getattr(connections["default"].features, "supports_timezones", False):
        oggi = timezone.make_naive(oggi)
    approvate_sql = "a.moderation_status = 0 AND a.data_fine >= %s"

    def _conta(condizione: str, parametri: list) -> int:
        with connections["default"].cursor() as cursor:
            cursor.execute(
                f"SELECT COUNT(*) FROM assenze a {join_sql} WHERE ({where_sql}) AND {condizione}",
                [*where_params, *parametri],
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0

    da_approvare = _conta(coda_sql, coda_params)
    approvate = _conta(approvate_sql, [oggi])
    prossime = []
    if approvate and limit > 0:
        base_sql = f"""
            SELECT a.id, a.copia_nome AS dipendente, a.tipo_assenza, a.data_inizio, a.data_fine,
                   a.motivazione_richiesta{_col_utente_id("a")}
            FROM assenze a
            {join_sql}
            WHERE ({where_sql}) AND {approvate_sql}
        """
        sql = _select_limited(base_sql, "ORDER BY a.data_inizio ASC, a.id ASC", limit)
        for row in _applica_nominativo(_fetch_all_dict(sql, [*where_params, oggi])):
            prossime.append({
                "id": row.get("id"),
                "dipendente": str(row.get("dipendente") or "N/D"),
                "tipo": _tipo_for_display(row.get("tipo_assenza"), row.get("motivazione_richiesta")),
                "inizio_label": _dt_label(row.get("data_inizio")),
                "fine_label": _dt_label(row.get("data_fine")),
            })
    return {"da_approvare": da_approvare, "approvate": approvate, "prossime": prossime}


def count_pending_for_manager(
    legacy_user_id: int | None,
    *,
    manager_name: str = "",
    manager_email: str = "",
) -> int:
    """Conteggio delle segnalazioni in attesa per un capo, con lo STESSO perimetro
    di `_load_pending_for_manager`.

    Serve al badge della subnav (`core.context_processors`), che prima usava una
    propria clausola di match piu' povera (niente `capi_reparto.utente_id`, niente
    fallback su dominio email o ordine nome/cognome) e mostrava quindi un numero
    diverso da quello che si vede aprendo la dashboard segnalazioni.
    """
    if not _table_exists("assenze"):
        return 0
    manager_where_sql, manager_where_params, use_legacy_join = _combined_manager_assignment_where_clause(
        per_approvazione=True,
        legacy_user_id=legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
        assenze_alias="a",
        capi_alias="cr",
    )
    if not manager_where_sql:
        return 0
    join_sql = " LEFT JOIN capi_reparto cr ON cr.id = a.capo_reparto_id " if use_legacy_join else ""
    coda_sql, coda_params = _sql_coda_attiva("a")
    sql = (
        "SELECT COUNT(*) FROM assenze a "
        + join_sql
        + f"WHERE {manager_where_sql} AND {coda_sql}"
    )
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(sql, [*manager_where_params, *coda_params])
            row = cursor.fetchone()
            return int(row[0]) if row else 0
    except Exception:
        return 0


def _legacy_capi_table_exists() -> bool:
    # Il valore guida il JOIN `cr.id = a.capo_reparto_id`: serve sia la tabella
    # `capi_reparto` sia la colonna FK `assenze.capo_reparto_id`, che in alcuni
    # ambienti legacy puo' mancare e farebbe fallire la query con 42S22.
    return _table_exists("capi_reparto") and _has_assenze_column("capo_reparto_id")


def _resolve_effective_reparto_for_legacy_user(legacy_user_id: int | None) -> str:
    if not legacy_user_id:
        return ""
    try:
        from core.models import UserExtraInfo

        extra = UserExtraInfo.objects.filter(legacy_user_id=int(legacy_user_id)).only("reparto").first()
        if extra and str(extra.reparto or "").strip():
            return str(extra.reparto or "").strip()
    except Exception:
        pass

    if not _table_exists("anagrafica_dipendenti"):
        return ""
    cols = legacy_table_columns("anagrafica_dipendenti")
    if "utente_id" not in cols or "reparto" not in cols:
        return ""

    rows = _fetch_all_dict(
        "SELECT reparto FROM anagrafica_dipendenti WHERE utente_id = %s ORDER BY id DESC",
        [int(legacy_user_id)],
    )
    for row in rows:
        reparto = str(row.get("reparto") or "").strip()
        if reparto:
            return reparto
    return ""


def _resolve_local_capo_legacy_user(raw_value: str | None, *, legacy_user_id: int | None = None):
    try:
        return resolve_caporeparto_legacy_user(raw_value, legacy_user_id=legacy_user_id)
    except Exception:
        return None


def _resolve_legacy_capo_lookup_by_raw_value(raw_value: str | None) -> int | None:
    raw = str(raw_value or "").strip()
    if not raw or not _legacy_capi_table_exists():
        return None
    cols = legacy_table_columns("capi_reparto")
    with connections["default"].cursor() as cursor:
        if "indirizzo_email" in cols:
            if _db_vendor() == "sqlite":
                cursor.execute(
                    "SELECT sharepoint_item_id FROM capi_reparto WHERE UPPER(COALESCE(indirizzo_email,'')) = UPPER(?) ORDER BY id DESC LIMIT 1",
                    [raw],
                )
            else:
                cursor.execute(
                    "SELECT TOP 1 sharepoint_item_id FROM capi_reparto WHERE UPPER(COALESCE(indirizzo_email,'')) = UPPER(%s) ORDER BY id DESC",
                    [raw],
                )
            row = cursor.fetchone()
            if row and row[0] is not None:
                return _as_int(row[0])
        if "title" in cols:
            if _db_vendor() == "sqlite":
                cursor.execute(
                    "SELECT sharepoint_item_id FROM capi_reparto WHERE UPPER(COALESCE(title,'')) = UPPER(?) ORDER BY id DESC LIMIT 1",
                    [raw],
                )
            else:
                cursor.execute(
                    "SELECT TOP 1 sharepoint_item_id FROM capi_reparto WHERE UPPER(COALESCE(title,'')) = UPPER(%s) ORDER BY id DESC",
                    [raw],
                )
            row = cursor.fetchone()
            if row and row[0] is not None:
                return _as_int(row[0])
    return None


def _anagrafica_hr_capo_ids() -> set[int]:
    """Id anagrafica di chi puo' comparire nel menu «Capo reparto».

    Non bastano i caporeparto dei reparti: l'approvatore di un dipendente e' il
    **responsabile della sua area aziendale** quando ce n'e' uno proprio
    (vedi ``_resolve_anagrafica_hr_effective_capo_ids``). Se il menu elencasse
    solo i caporeparto, quel responsabile non avrebbe una voce su cui essere
    selezionato e la richiesta ricadrebbe in silenzio sul caporeparto del
    reparto — cioe' su una persona diversa da quella mostrata in Anagrafica.
    """
    try:
        from anagrafica.models import AreaAziendale, Reparto
    except Exception:
        return set()

    # Capo e co-capi di reparti e aree sono le copie di chi ha la
    # «Responsabilità» nel Mansionario (anagrafica.services.capi_mansione).
    ids: set[int] = set()
    try:
        valori = [
            *Reparto.objects.filter(is_active=True).values_list("caporeparto_legacy_id", flat=True),
            *Reparto.objects.filter(is_active=True).values_list("responsabili", flat=True),
            *AreaAziendale.objects.filter(is_active=True).values_list("responsabile_legacy_id", flat=True),
            *AreaAziendale.objects.filter(is_active=True).values_list("responsabili", flat=True),
        ]
        for value in valori:
            capo_id = _as_int(value)
            if capo_id is not None and capo_id > 0:
                ids.add(capo_id)
    except Exception:
        return set()
    # Con la regola unica capo/team accesa il capo proposto puo' venire anche
    # dalla gerarchia dei ruoli o da un'eccezione sulla persona: il menu deve
    # contenerlo, altrimenti la proposta ricade in silenzio su un altro nome.
    try:
        from anagrafica.services import capo_team

        if capo_team.regola_unica_attiva():
            for value in capo_team.mappa_capi_in_cache().values():
                capo_id = _as_int(value)
                if capo_id is not None and capo_id > 0:
                    ids.add(capo_id)
    except Exception:
        pass
    # Capi aggiunti a mano in Impostazioni e capi fissi dei dipendenti.
    ids.update(_capi_aggiunti_ids())
    ids.update(v for v in _capi_fissi_map().values() if v > 0)
    return ids


def _capi_aggiunti_ids() -> set[int]:
    """Id anagrafica dei capi aggiunti a mano all'elenco (Impostazioni)."""
    try:
        from ..models import CapoAggiunto

        return {
            int(v) for v in CapoAggiunto.objects.values_list("legacy_anagrafica_id", flat=True)
            if _as_int(v) is not None and int(v) > 0
        }
    except Exception:
        logger.warning("[assenze] elenco capi aggiunti non leggibile", exc_info=True)
        return set()


def _capi_fissi_map() -> dict[int, int]:
    """Capo fisso per dipendente: id anagrafica dipendente -> id anagrafica capo."""
    try:
        from ..models import CapoFissoDipendente

        return {
            int(dip): int(capo)
            for dip, capo in CapoFissoDipendente.objects.values_list(
                "dipendente_legacy_anagrafica_id", "capo_legacy_anagrafica_id"
            )
            if _as_int(dip) is not None and _as_int(capo) is not None
        }
    except Exception:
        logger.warning("[assenze] capi fissi non leggibili", exc_info=True)
        return {}


def _capo_fisso_per_dipendente(anagrafica_id) -> int | None:
    """Capo fisso (id anagrafica) del dipendente, se impostato e diverso da lui."""
    dip = _as_int(anagrafica_id)
    if dip is None:
        return None
    capo = _capi_fissi_map().get(dip)
    return capo if capo and capo != dip else None


def _capo_fisso_per_utente(*, legacy_user_id: int | None, email: str, username: str, name: str) -> int | None:
    employee_id = _resolve_anagrafica_employee_id_for_user(
        legacy_user_id=legacy_user_id, email=email, username=username, name=name,
    )
    return _capo_fisso_per_dipendente(employee_id)


def _anagrafica_row_label(row: dict) -> str:
    nome = str(row.get("nome") or "").strip()
    cognome = str(row.get("cognome") or "").strip()
    alias = str(row.get("aliasusername") or "").strip()
    email = str(row.get("email_notifica") or row.get("email") or "").strip()
    return naming.nome_completo(nome, cognome) or alias or email or f"#{row.get('id')}"


def _fetch_anagrafica_rows_by_ids(ids: set[int]) -> dict[int, dict]:
    clean_ids = sorted({int(v) for v in ids if _as_int(v) is not None and int(v) > 0})
    if not clean_ids or not _table_exists("anagrafica_dipendenti"):
        return {}
    cols = legacy_table_columns("anagrafica_dipendenti")
    select_cols = [c for c in ["id", "nome", "cognome", "aliasusername", "email", "email_notifica", "utente_id"] if c in cols]
    if "id" not in select_cols:
        return {}
    placeholders = ", ".join(["%s"] * len(clean_ids))
    rows = _fetch_all_dict(
        f"SELECT {_quoted_columns(select_cols)} FROM anagrafica_dipendenti WHERE id IN ({placeholders})",
        clean_ids,
    )
    return {int(row["id"]): row for row in rows if _as_int(row.get("id")) is not None}


def _legacy_user_for_anagrafica_row(row: dict):
    legacy_user_id = _as_int(row.get("utente_id"))
    if legacy_user_id is not None:
        user = _resolve_local_capo_legacy_user("", legacy_user_id=legacy_user_id)
        if user is not None:
            return user
    for raw in [row.get("email"), row.get("email_notifica"), row.get("aliasusername")]:
        user = _resolve_local_capo_legacy_user(str(raw or "").strip())
        if user is not None:
            return user
    return None


def _build_anagrafica_hr_capo_option(row: dict) -> dict:
    anagrafica_id = _as_int(row.get("id"))
    legacy_user = _legacy_user_for_anagrafica_row(row)
    legacy_user_id = _as_int(getattr(legacy_user, "id", None)) if legacy_user is not None else _as_int(row.get("utente_id"))
    email = str(getattr(legacy_user, "email", "") or "").strip()
    label = naming.normalizza_parte(getattr(legacy_user, "nome", "")) or _anagrafica_row_label(row)
    lookup_value = f"legacy_user:{legacy_user_id}" if legacy_user_id is not None else f"anagrafica:{anagrafica_id or ''}"
    option_value = email or lookup_value
    return {
        "Value": label,
        "Email": email,
        "LookupId": lookup_value,
        "LegacyLookupId": str(_resolve_legacy_capo_lookup_by_raw_value(option_value) or "").strip(),
        "LegacyUserId": str(legacy_user_id or "").strip(),
        "AnagraficaLegacyId": str(anagrafica_id or "").strip(),
    }


def _load_anagrafica_hr_capi_options() -> list[dict]:
    from core.persone_tendine import cessati_anagrafica_ids

    # Un capo con il rapporto cessato non compare più nella tendina.
    cessati = cessati_anagrafica_ids()
    rows_by_id = {
        k: v for k, v in _fetch_anagrafica_rows_by_ids(_anagrafica_hr_capo_ids()).items()
        if _as_int(k) not in cessati
    }
    if not rows_by_id:
        return []

    out: list[dict] = []
    seen: set[str] = set()
    for row in sorted(rows_by_id.values(), key=lambda item: naming.chiave_testo(_anagrafica_row_label(item))):
        option = _build_anagrafica_hr_capo_option(row)
        key = str(option.get("LegacyUserId") or option.get("AnagraficaLegacyId") or option.get("Email") or "").casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(option)
    return out


def _build_local_capo_option(raw_value: str, *, legacy_user_id: int | None = None) -> dict:
    raw = str(raw_value or "").strip()
    legacy_user = _resolve_local_capo_legacy_user(raw, legacy_user_id=legacy_user_id)
    raw_is_email = "@" in raw
    email = raw if raw_is_email else ""
    reparto = ""
    legacy_user_id_value = str(legacy_user_id or "").strip()
    if legacy_user is not None:
        legacy_user_id_value = str(getattr(legacy_user, "id", "") or "").strip()
        reparto = _resolve_effective_reparto_for_legacy_user(_as_int(getattr(legacy_user, "id", None)))
        if not email:
            email = str(getattr(legacy_user, "email", "") or "").strip()
    display_value = reparto or raw or email
    option_value = email or raw
    return {
        "Value": display_value,
        "Email": email,
        "LookupId": option_value,
        "LegacyLookupId": str(_resolve_legacy_capo_lookup_by_raw_value(option_value or raw) or "").strip(),
        "LegacyUserId": legacy_user_id_value,
    }


def _load_local_capi_options() -> list[dict]:
    try:
        from core.models import OptioneConfig
    except Exception:
        return []

    out: list[dict] = []
    seen: set[str] = set()
    for option in OptioneConfig.objects.filter(tipo__iexact="caporeparto", is_active=True).order_by("ordine", "valore", "id"):
        raw = str(option.valore or "").strip()
        if not raw:
            continue
        option_legacy_user_id = _as_int(getattr(option, "legacy_user_id", None))
        key = str(option_legacy_user_id or raw).strip().casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(_build_local_capo_option(raw, legacy_user_id=option_legacy_user_id))
    return out


def _load_legacy_capi_options() -> list[dict]:
    if not _table_exists("capi_reparto"):
        return []
    cols = legacy_table_columns("capi_reparto")
    if "title" not in cols:
        return []
    email_col = "indirizzo_email" if "indirizzo_email" in cols else None
    sp_col = "sharepoint_item_id" if "sharepoint_item_id" in cols else None

    select_cols = ["title"]
    if email_col:
        select_cols.append(email_col)
    if sp_col:
        select_cols.append(sp_col)
    sql = f"SELECT {_quoted_columns(select_cols)} FROM capi_reparto ORDER BY title"
    rows = _fetch_all_dict(sql)

    out: list[dict] = []
    for row in rows:
        value = str(row.get("title") or "").strip()
        email = str(row.get(email_col) or "").strip() if email_col else ""
        if not value:
            continue
        out.append(
            {
                "Value": value,
                "Email": email,
                "LookupId": str(row.get(sp_col) or "").strip() if sp_col else "",
                "LegacyLookupId": str(row.get(sp_col) or "").strip() if sp_col else "",
                "LegacyUserId": "",
            }
        )
    return out


def _load_capi_options() -> list[dict]:
    anagrafica_options = _load_anagrafica_hr_capi_options()
    if anagrafica_options:
        return anagrafica_options
    local_options = _load_local_capi_options()
    if local_options:
        return local_options
    return _load_legacy_capi_options()


def _count_pending_for_car(
    legacy_user_id: int | None,
    *,
    manager_name: str = "",
    manager_email: str = "",
) -> int:
    """Conta le assenze in attesa del personale di un CAR (per il badge topbar)."""
    if not _table_exists("assenze"):
        return 0
    manager_where_sql, manager_where_params, use_legacy_join = _combined_manager_assignment_where_clause(
        per_approvazione=True,
        legacy_user_id=legacy_user_id,
        manager_name=manager_name,
        manager_email=manager_email,
        assenze_alias="a",
        capi_alias="cr",
    )
    if not manager_where_sql:
        return 0
    try:
        join_sql = " LEFT JOIN capi_reparto cr ON cr.id = a.capo_reparto_id " if use_legacy_join else ""
        coda_sql, coda_params = _sql_coda_attiva("a")
        with connections["default"].cursor() as cursor:
            cursor.execute(
                f"""
                SELECT COUNT(*)
                FROM assenze a
                {join_sql}
                WHERE {manager_where_sql}
                  AND {coda_sql}
                """,
                [*manager_where_params, *coda_params],
            )
            row = cursor.fetchone()
            return int(row[0]) if row else 0
    except Exception:
        return 0


def _norm_text_key(value: str | None) -> str:
    return naming.chiave_testo(value)


def _col_utente_id(alias: str = "a") -> str:
    """``, <persona> AS utente_id`` da aggiungere a una SELECT su assenze.

    La colonna ``assenze.utente_id`` non c'è in tutti gli ambienti (in produzione
    la tabella viene da SharePoint e non ce l'ha): la persona si ricava allora da
    nome ed email della richiesta (:func:`_sql_utente_della_riga`). Senza, coda,
    storico e approvazioni del team restavano vuoti per ogni capo.
    """
    expr = _sql_utente_della_riga(alias or "assenze")
    return f", {expr} AS utente_id" if expr else ""


def _sql_testo(col: str) -> str:
    return f"UPPER(LTRIM(RTRIM(COALESCE({col}, ''))))"


def _sql_concat(*parti: str) -> str:
    op = " + " if connections["default"].vendor == "microsoft" else " || "
    return op.join(parti)


def _sql_utente_della_riga(alias: str = "a") -> str:
    """Espressione SQL con l'``utenti.id`` della persona assente.

    In ordine: ``assenze.utente_id`` se la colonna esiste ed è valorizzata; poi
    l'anagrafica collegata a un account (email esatta, oppure «NOME COGNOME» o
    «COGNOME NOME» uguale a ``copia_nome``); poi l'utente del portale con lo
    stesso nome o la stessa email. Stringa vuota se mancano le colonne per
    ricavarla. ``MIN`` e non ``TOP``/``LIMIT``: vale su SQL Server e SQLite, e
    in produzione nessuna richiesta corrisponde a due persone diverse.
    """
    cols = legacy_table_columns("assenze")
    candidati: list[str] = []
    if "utente_id" in cols:
        candidati.append(f"{alias}.utente_id")
    nome_ok = "copia_nome" in cols
    email_ok = "email_esterna" in cols
    email_riga = f"LOWER(LTRIM(RTRIM({alias}.email_esterna)))" if email_ok else ""
    email_piena = f"NULLIF(LTRIM(RTRIM({alias}.email_esterna)), '') IS NOT NULL" if email_ok else ""
    nome_riga = _sql_testo(f"{alias}.copia_nome") if nome_ok else ""
    nome_pieno = f"NULLIF(LTRIM(RTRIM({alias}.copia_nome)), '') IS NOT NULL" if nome_ok else ""

    dip_cols = legacy_table_columns("anagrafica_dipendenti") if _table_exists("anagrafica_dipendenti") else set()
    if "utente_id" in dip_cols:
        cond: list[str] = []
        if email_ok and "email" in dip_cols:
            cond.append(f"({email_piena} AND LOWER(LTRIM(RTRIM(d.email))) = {email_riga})")
        if nome_ok and {"nome", "cognome"}.issubset(dip_cols):
            n, c, spazio = _sql_testo("d.nome"), _sql_testo("d.cognome"), "' '"
            nome_cognome, cognome_nome = _sql_concat(n, spazio, c), _sql_concat(c, spazio, n)
            cond.append(f"({nome_pieno} AND {nome_riga} IN ({nome_cognome}, {cognome_nome}))")
        if cond:
            candidati.append(
                "(SELECT MIN(d.utente_id) FROM anagrafica_dipendenti d "
                f"WHERE d.utente_id IS NOT NULL AND ({' OR '.join(cond)}))"
            )
    ute_cols = legacy_table_columns("utenti") if _table_exists("utenti") else set()
    if "id" in ute_cols:
        cond = []
        if email_ok and "email" in ute_cols:
            cond.append(f"({email_piena} AND LOWER(LTRIM(RTRIM(u.email))) = {email_riga})")
        if nome_ok and "nome" in ute_cols:
            cond.append(f"({nome_pieno} AND {_sql_testo('u.nome')} = {nome_riga})")
        if cond:
            candidati.append(f"(SELECT MIN(u.id) FROM utenti u WHERE {' OR '.join(cond)})")
    if not candidati:
        return ""
    return candidati[0] if len(candidati) == 1 else f"COALESCE({', '.join(candidati)})"


_MAX_CHIAVI_TEAM = 1800  # sotto il limite di 2100 parametri di SQL Server


def _chiavi_persone(ids: list[int]) -> tuple[set[str], set[str]]:
    """Nomi (MAIUSCOLO, nei due ordini) ed email (minuscolo) delle persone ``ids``.

    Sono le stesse chiavi di :func:`_sql_utente_della_riga`, calcolate una volta
    sola: filtrare con ``IN`` sulle colonne della richiesta evita una sottoquery
    per ogni riga di ``assenze`` (secondi per pagina in produzione)."""
    nomi: set[str] = set()
    email: set[str] = set()

    def _n(v) -> str:
        return str(v or "").strip().upper()

    placeholders = ", ".join(["%s"] * len(ids))
    dip_cols = legacy_table_columns("anagrafica_dipendenti") if _table_exists("anagrafica_dipendenti") else set()
    if "utente_id" in dip_cols:
        sel = [c for c in ("nome", "cognome", "email") if c in dip_cols]
        if sel:
            for row in _fetch_all_dict(
                f"SELECT {', '.join(sel)} FROM anagrafica_dipendenti WHERE utente_id IN ({placeholders})", ids
            ):
                n, c = _n(row.get("nome")), _n(row.get("cognome"))
                if n or c:
                    nomi.update({f"{n} {c}", f"{c} {n}"})
                if str(row.get("email") or "").strip():
                    email.add(str(row["email"]).strip().lower())
    ute_cols = legacy_table_columns("utenti") if _table_exists("utenti") else set()
    if "id" in ute_cols:
        sel = [c for c in ("nome", "email") if c in ute_cols]
        if sel:
            for row in _fetch_all_dict(f"SELECT {', '.join(sel)} FROM utenti WHERE id IN ({placeholders})", ids):
                if _n(row.get("nome")):
                    nomi.add(_n(row.get("nome")))
                if str(row.get("email") or "").strip():
                    email.add(str(row["email"]).strip().lower())
    return nomi, email


def _where_utenti(utenti_ids, alias: str = "a") -> tuple[str, list]:
    """Perimetro «team» delle assenze: le richieste delle persone ``utenti_ids``.

    Con la colonna ``assenze.utente_id`` vale quella; le righe senza (e tutte,
    dove la colonna manca, come in produzione) si riconoscono da email e nome
    della richiesta. Vuoto (fail-closed per chi chiama) se non ci sono persone o
    nessun modo di riconoscerle."""
    ids = sorted({int(u) for u in utenti_ids or [] if u is not None})
    if not ids:
        return "", []
    cols = legacy_table_columns("assenze")
    parti: list[str] = []
    params: list = []
    if "utente_id" in cols:
        parti.append(f"{alias}.utente_id IN ({', '.join(['%s'] * len(ids))})")
        params.extend(ids)
    nomi, email = _chiavi_persone(ids)
    nomi = nomi if "copia_nome" in cols else set()
    email = email if "email_esterna" in cols else set()
    if len(nomi) + len(email) > _MAX_CHIAVI_TEAM:
        expr = _sql_utente_della_riga(alias)
        if not expr:
            return "", []
        return f"{expr} IN ({', '.join(['%s'] * len(ids))})", ids
    senza_utente = f"{alias}.utente_id IS NULL AND " if "utente_id" in cols else ""
    if nomi:
        parti.append(
            f"({senza_utente}UPPER(LTRIM(RTRIM({alias}.copia_nome))) IN ({', '.join(['%s'] * len(nomi))}))"
        )
        params.extend(sorted(nomi))
    if email:
        parti.append(
            f"({senza_utente}LOWER(LTRIM(RTRIM({alias}.email_esterna))) IN ({', '.join(['%s'] * len(email))}))"
        )
        params.extend(sorted(email))
    if not parti:
        return "", []
    return f"({' OR '.join(parti)})", params


def _utente_della_riga(row: dict) -> int | None:
    """``utenti.id`` della persona di una richiesta già letta (vedi :func:`_sql_utente_della_riga`)."""
    utente_id = _as_int(row.get("utente_id") or row.get("legacy_user_id"))
    if utente_id is not None:
        return utente_id
    item_id = _as_int(row.get("id"))
    expr = _sql_utente_della_riga("a")
    if item_id is None or not expr:
        return None
    try:
        with connections["default"].cursor() as cursor:
            cursor.execute(f"SELECT {expr} FROM assenze a WHERE a.id = %s", [item_id])
            found = cursor.fetchone()
    except Exception:
        logger.warning("assenze: persona della richiesta %s non ricavabile", item_id, exc_info=True)
        return None
    return _as_int(found[0]) if found else None


# Le richieste rimaste «In attesa» e finite da piu' di tanti giorni (in gran parte
# importate dal vecchio portale SharePoint e mai decise) non stanno nella coda da
# approvare: restano nello storico e nella ricerca, ma non aspettano piu' nessuno.
CODA_GIORNI_DOPO_FINE = 30


def _sql_coda_attiva(alias: str = "a") -> tuple[str, list]:
    """Condizione «ancora da decidere»: in attesa e non finita da oltre CODA_GIORNI_DOPO_FINE."""
    limite = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=CODA_GIORNI_DOPO_FINE
    )
    if timezone.is_aware(limite) and not getattr(connections["default"].features, "supports_timezones", False):
        limite = timezone.make_naive(limite)
    return (
        f"COALESCE({alias}.moderation_status, 2) = 2 AND ({alias}.data_fine IS NULL OR {alias}.data_fine >= %s)",
        [limite],
    )


def _nominativi_per_utente(utente_ids) -> dict[int, str]:
    """``utente_id`` → nominativo nel formato unico (``COGNOME NOME``).

    Prima il dipendente collegato (nome e cognome separati: ordine certo), poi il
    nome dell'utente del portale."""
    ids = sorted({i for i in (_as_int(u) for u in utente_ids) if i})
    if not ids:
        return {}
    out: dict[int, str] = {}
    placeholders = ", ".join(["%s"] * len(ids))
    try:
        if _table_exists("anagrafica_dipendenti") and {"utente_id", "nome", "cognome"}.issubset(
            legacy_table_columns("anagrafica_dipendenti")
        ):
            for row in _fetch_all_dict(
                f"SELECT utente_id, nome, cognome FROM anagrafica_dipendenti WHERE utente_id IN ({placeholders})",
                ids,
            ):
                uid = _as_int(row.get("utente_id"))
                nominativo = naming.nome_completo(row.get("nome"), row.get("cognome"))
                if uid and nominativo:
                    out.setdefault(uid, nominativo)
        mancanti = [i for i in ids if i not in out]
        if mancanti and _table_exists("utenti"):
            for row in _fetch_all_dict(
                f"SELECT id, nome FROM utenti WHERE id IN ({', '.join(['%s'] * len(mancanti))})",
                mancanti,
            ):
                uid = _as_int(row.get("id"))
                nominativo = naming.normalizza_parte(row.get("nome"))
                if uid and nominativo:
                    out[uid] = nominativo
    except Exception:
        logger.warning("assenze: nominativi per utente non risolti", exc_info=True)
    return out


def _applica_nominativo(rows: list[dict], campo: str = "dipendente") -> list[dict]:
    """Sostituisce nel campo mostrato il nome salvato sulla richiesta con il
    nominativo nel formato unico.

    ``copia_nome`` resta invariato a DB: è sincronizzato con SharePoint. Qui si
    cambia solo ciò che si vede; se la richiesta non è collegata a un utente si
    mostra il testo salvato, in MAIUSCOLO."""
    mappa = _nominativi_per_utente(r.get("utente_id") for r in rows)
    for row in rows:
        row[campo] = mappa.get(_as_int(row.get("utente_id"))) or naming.normalizza_parte(row.get(campo))
    return rows


def _capo_option_value(capo: dict) -> str:
    email = str(capo.get("Email") or "").strip()
    if email:
        return email
    return str(capo.get("LookupId") or "").strip()


def _find_reparto_for_user(name: str, email: str, username: str) -> str:
    if not _table_exists("anagrafica_dipendenti"):
        return ""
    cols = legacy_table_columns("anagrafica_dipendenti")

    select_cols = []
    for col in ["nome", "cognome", "email", "aliasusername", "reparto"]:
        if col in cols:
            select_cols.append(col)
    if "reparto" not in select_cols:
        return ""

    if ("email" in cols and email) or ("aliasusername" in cols and username):
        clauses = []
        params: list[str] = []
        if "email" in cols and email:
            clauses.append("UPPER(COALESCE(email,'')) = UPPER(%s)")
            params.append(email)
        if "aliasusername" in cols and username:
            clauses.append("UPPER(COALESCE(aliasusername,'')) = UPPER(%s)")
            params.append(username)
        if clauses:
            sql = f"""
                SELECT {_quoted_columns(select_cols)}
                FROM anagrafica_dipendenti
                WHERE ({' OR '.join(clauses)})
                ORDER BY id DESC
            """
            for row in _fetch_all_dict(sql, params):
                reparto = str(row.get("reparto") or "").strip()
                if reparto:
                    return reparto

    target_name = _norm_text_key(name)
    if not target_name:
        return ""
    base_sql = f"""
        SELECT {_quoted_columns(select_cols)}
        FROM anagrafica_dipendenti
        WHERE {_blank_expr('reparto')} IS NOT NULL
    """
    sql = _select_limited(base_sql, "ORDER BY id DESC", 3000)
    for row in _fetch_all_dict(sql):
        reparto = str(row.get("reparto") or "").strip()
        if not reparto:
            continue
        nome = str(row.get("nome") or "").strip()
        cognome = str(row.get("cognome") or "").strip()
        candidates = naming.chiavi_confronto(nome, cognome)
        if target_name in candidates:
            return reparto
    return ""


def _resolve_anagrafica_employee_id_for_user(
    *,
    legacy_user_id: int | None,
    email: str,
    username: str,
    name: str,
) -> int | None:
    if not _table_exists("anagrafica_dipendenti"):
        return None
    cols = legacy_table_columns("anagrafica_dipendenti")
    if "id" not in cols:
        return None

    clauses: list[str] = []
    params: list[str | int] = []
    if legacy_user_id is not None and "utente_id" in cols:
        clauses.append("utente_id = %s")
        params.append(int(legacy_user_id))

    email = str(email or "").strip()
    if email:
        if "email" in cols:
            clauses.append("UPPER(COALESCE(email,'')) = UPPER(%s)")
            params.append(email)
        if "email_notifica" in cols:
            clauses.append("UPPER(COALESCE(email_notifica,'')) = UPPER(%s)")
            params.append(email)

    username = str(username or "").strip()
    alias_candidates = {username}
    if "@" in username:
        alias_candidates.add(username.split("@", 1)[0].strip())
    if email and "@" in email:
        alias_candidates.add(email.split("@", 1)[0].strip())
    alias_candidates.discard("")
    if "aliasusername" in cols:
        for alias in sorted(alias_candidates):
            clauses.append("UPPER(COALESCE(aliasusername,'')) = UPPER(%s)")
            params.append(alias)

    if clauses:
        sql = _select_limited(
            f"SELECT id FROM anagrafica_dipendenti WHERE {' OR '.join(clauses)}",
            "ORDER BY id DESC",
            1,
        )
        rows = _fetch_all_dict(sql, params)
        if rows:
            return _as_int(rows[0].get("id"))

    target_name = _norm_text_key(name)
    if not target_name or not {"nome", "cognome"}.issubset(cols):
        return None
    sql = _select_limited(
        "SELECT id, nome, cognome FROM anagrafica_dipendenti",
        "ORDER BY id DESC",
        3000,
    )
    for row in _fetch_all_dict(sql):
        nome = str(row.get("nome") or "").strip()
        cognome = str(row.get("cognome") or "").strip()
        candidates = naming.chiavi_confronto(nome, cognome)
        if target_name in candidates:
            return _as_int(row.get("id"))
    return None


def _legacy_user_id_from_anagrafica_employee_id(anagrafica_id: int | None) -> int | None:
    if anagrafica_id is None:
        return None
    row = _fetch_anagrafica_rows_by_ids({int(anagrafica_id)}).get(int(anagrafica_id))
    if not row:
        return None
    user = _legacy_user_for_anagrafica_row(row)
    return _as_int(getattr(user, "id", None)) if user is not None else _as_int(row.get("utente_id"))


def _resolve_anagrafica_hr_effective_capo_ids(
    *,
    legacy_user_id: int | None,
    email: str,
    username: str,
    name: str,
) -> tuple[int | None, int | None]:
    employee_id = _resolve_anagrafica_employee_id_for_user(
        legacy_user_id=legacy_user_id,
        email=email,
        username=username,
        name=name,
    )
    # Capo fisso impostato in Impostazioni: prevale sull'organigramma.
    capo_fisso = _capo_fisso_per_dipendente(employee_id)
    if capo_fisso is not None:
        return _legacy_user_id_from_anagrafica_employee_id(capo_fisso), capo_fisso
    capo_anagrafica_id: int | None = None
    reparto = ""
    try:
        from anagrafica.models import DipendenteAnagraficaAziendale, Reparto
        from anagrafica.services.reparto_canonico import resolve_responsabile_effettivo

        if employee_id is not None:
            aziendale = (
                DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=employee_id)
                .select_related("area_aziendale", "area_aziendale__reparto")
                .only("caporeparto_legacy_id", "area", "area_aziendale")
                .first()
            )
            if aziendale is not None:
                # L'approvatore e' il responsabile dell'AREA AZIENDALE del
                # dipendente; il caporeparto del REPARTO e' solo il fallback
                # (stessa regola di `resolve_responsabile_effettivo`, cosi'
                # assenze e Anagrafica mostrano lo stesso nome). Il campo
                # denormalizzato `caporeparto_legacy_id` viene usato solo se
                # la catena canonica non risolve: e' una copia, aggiornata solo
                # al salvataggio del dipendente, e puo' essere stantia.
                area = getattr(aziendale, "area_aziendale", None)
                rep_canonico = getattr(area, "reparto", None) if area is not None else None
                capo_anagrafica_id = _capo_regola_unica(employee_id)
                if capo_anagrafica_id is None:
                    capo_anagrafica_id = _as_int(
                        resolve_responsabile_effettivo(area=area, reparto=rep_canonico)
                    )
                if capo_anagrafica_id is None:
                    capo_anagrafica_id = _as_int(getattr(aziendale, "caporeparto_legacy_id", None))
                reparto = str(getattr(aziendale, "area", "") or "").strip()

        if capo_anagrafica_id is None:
            reparto = reparto or _find_reparto_for_user(name=name, email=email, username=username)
            if reparto:
                rep = Reparto.objects.filter(nome__iexact=reparto, is_active=True).only("caporeparto_legacy_id").first()
                if rep is not None:
                    capo_anagrafica_id = _as_int(getattr(rep, "caporeparto_legacy_id", None))
    except Exception:
        capo_anagrafica_id = None

    # Nessuno approva le proprie assenze: se area/reparto indicano la persona
    # stessa, la richiesta va a chi le sta sopra.
    if employee_id is not None and capo_anagrafica_id == employee_id:
        capo_anagrafica_id = _capo_mai_se_stesso(employee_id)

    return _legacy_user_id_from_anagrafica_employee_id(capo_anagrafica_id), capo_anagrafica_id


def _resolve_anagrafica_hr_default_capo_option(
    *,
    name: str,
    email: str,
    username: str,
    capi: list[dict],
    legacy_user_id: int | None = None,
) -> str:
    if not capi:
        return ""
    capo_legacy_user_id, capo_anagrafica_id = _resolve_anagrafica_hr_effective_capo_ids(
        legacy_user_id=legacy_user_id,
        email=email,
        username=username,
        name=name,
    )
    if capo_legacy_user_id is not None:
        option = _resolve_capo_option_value_from_ids(local_id=capo_legacy_user_id, lookup_id=None, capi=capi)
        if option:
            return option
    if capo_anagrafica_id is not None:
        for capo in capi:
            if _as_int(capo.get("AnagraficaLegacyId")) == capo_anagrafica_id:
                option = _capo_option_value(capo)
                if option:
                    return option
    return ""


def _resolve_default_capo_for_user(
    *,
    name: str,
    email: str,
    username: str,
    capi: list[dict],
    legacy_user_id: int | None = None,
) -> str:
    if not capi:
        return ""

    by_email: dict[str, str] = {}
    by_lookup: dict[str, str] = {}
    by_title: dict[str, str] = {}
    by_value: dict[str, str] = {}
    for capo in capi:
        option = _capo_option_value(capo)
        if not option:
            continue
        mail = _norm_text_key(capo.get("Email"))
        if mail:
            by_email[mail] = option
        lookup = _norm_text_key(capo.get("LookupId"))
        if lookup:
            by_lookup[lookup] = option
            by_value[lookup] = option
        legacy_lookup = _norm_text_key(capo.get("LegacyLookupId"))
        if legacy_lookup:
            by_lookup[legacy_lookup] = option
        title = _norm_text_key(capo.get("Value"))
        if title:
            by_title[title] = option

    # Il dipendente non e' mai il proprio capo: ogni passo che proporrebbe lui
    # stesso (mapping di reparto, storico, scheda) viene saltato.
    propria_email = _norm_text_key(email)

    def _ok(option: str) -> bool:
        if not option:
            return False
        if propria_email and _norm_text_key(option) == propria_email:
            return False
        capo = _find_capo_dict_for_option(option, capi)
        if capo is None:
            return True
        if propria_email and _norm_text_key(capo.get("Email")) == propria_email:
            return False
        return not (legacy_user_id and _as_int(capo.get("LegacyUserId")) == _as_int(legacy_user_id))

    # Step 1: caporeparto effettivo da Anagrafica HR.
    anagrafica_option = _resolve_anagrafica_hr_default_capo_option(
        name=name,
        email=email,
        username=username,
        capi=capi,
        legacy_user_id=legacy_user_id,
    )
    if _ok(anagrafica_option):
        return anagrafica_option

    # Step 2: UserExtraInfo.caporeparto (compatibilita RepartoCapoMapping)
    if legacy_user_id:
        try:
            from core.models import UserExtraInfo
            uei = UserExtraInfo.objects.filter(legacy_user_id=legacy_user_id).first()
            if uei and uei.caporeparto:
                option = (
                    by_email.get(_norm_text_key(uei.caporeparto))
                    or by_value.get(_norm_text_key(uei.caporeparto))
                    or by_title.get(_norm_text_key(uei.caporeparto))
                )
                if _ok(option):
                    return option
        except Exception:
            pass

    # Step 3: storico assenze precedenti (locale o legacy)
    clauses = []
    params: list[str] = []
    if name:
        clauses.append("UPPER(COALESCE(copia_nome,'')) = UPPER(%s)")
        params.append(name)
    if email:
        clauses.append("UPPER(COALESCE(email_esterna,'')) = UPPER(%s)")
        params.append(email)
    if clauses and _table_exists("assenze"):
        base_sql = f"""
            SELECT capo_reparto_id, capo_reparto_lookup_id
            FROM assenze
            WHERE ({' OR '.join(clauses)})
              AND (capo_reparto_id IS NOT NULL OR capo_reparto_lookup_id IS NOT NULL)
        """
        sql = _select_limited(base_sql, "ORDER BY COALESCE(modified_datetime, created_datetime, data_inizio) DESC, id DESC", 1)
        rows = _fetch_all_dict(sql, params)
        if rows:
            option = _resolve_capo_option_value_from_ids(
                local_id=_as_int(rows[0].get("capo_reparto_id")),
                lookup_id=_as_int(rows[0].get("capo_reparto_lookup_id")),
                capi=capi,
            )
            if _ok(option):
                return option

    # Step 4: mapping reparto -> caporeparto locale
    reparto = _find_reparto_for_user(name=name, email=email, username=username)
    if reparto:
        option = ""
        try:
            from core.models import RepartoCapoMapping

            mapping = RepartoCapoMapping.objects.filter(reparto__iexact=reparto, is_active=True).order_by("id").first()
            if mapping:
                option = (
                    by_email.get(_norm_text_key(mapping.caporeparto))
                    or by_value.get(_norm_text_key(mapping.caporeparto))
                    or by_title.get(_norm_text_key(mapping.caporeparto))
                )
        except Exception:
            option = ""
        if not _ok(option):
            option = by_title.get(_norm_text_key(reparto))
        if _ok(option):
            return option

    return ""


def _find_capo_dict_for_option(option: str, capi: list[dict]) -> dict | None:
    """Ritrova il dict del caporeparto (in ``capi``) data la sua option (email/lookup)."""
    key = _norm_text_key(option)
    if not key:
        return None
    for capo in capi:
        candidates = {
            _norm_text_key(_capo_option_value(capo)),
            _norm_text_key(capo.get("Email")),
            _norm_text_key(capo.get("LookupId")),
        }
        candidates.discard("")
        if key in candidates:
            return capo
    return None


def _capo_absent_on(capo: dict, day) -> bool:
    """True se il caporeparto ha un'assenza APPROVATA che copre ``day``.

    «Approvata» = ``moderation_status = 0`` (0=Approvato, 1=Rifiutato, 2=In attesa).
    Il match avviene per nome/email (come il resto del modulo assenze).
    Fail-safe: qualunque incertezza o errore → ``False`` (nessuna escalation).
    """
    if not _table_exists("assenze"):
        return False
    name = str(capo.get("Value") or "").strip()
    email = str(capo.get("Email") or "").strip()
    clauses: list[str] = []
    params: list = []
    if name:
        clauses.append("UPPER(COALESCE(copia_nome,'')) = UPPER(%s)")
        params.append(name)
    if email:
        clauses.append("UPPER(COALESCE(email_esterna,'')) = UPPER(%s)")
        params.append(email)
    if not clauses:
        return False
    day_start = datetime.combine(day, datetime.min.time())
    day_end = datetime.combine(day, datetime.max.time())
    base_sql = (
        "SELECT 1 FROM assenze WHERE (" + " OR ".join(clauses) + ") "
        "AND COALESCE(moderation_status, 2) = 0 "
        "AND data_inizio <= %s AND data_fine >= %s"
    )
    params.extend([day_end, day_start])
    try:
        rows = _fetch_all_dict(_select_limited(base_sql, "", 1), params)
        return bool(rows)
    except Exception:
        return False


def _superior_capo_option(capo_anagrafica_id: int | None, capi: list[dict]) -> str:
    """Option del superiore del caporeparto = il suo stesso ``caporeparto_legacy_id``.

    È il «capo del capo» dedotto dall'assegnazione gerarchica (coerente con la
    gestione ruoli/gerarchia). Mappato su una capo-option via ``AnagraficaLegacyId``.
    """
    if not capo_anagrafica_id:
        return ""
    try:
        from anagrafica.models import DipendenteAnagraficaAziendale
        from anagrafica.services.reparto_canonico import resolve_responsabile_effettivo

        az = (
            DipendenteAnagraficaAziendale.objects
            .filter(legacy_anagrafica_id=int(capo_anagrafica_id))
            .select_related("area_aziendale", "area_aziendale__reparto")
            .only("caporeparto_legacy_id", "area_aziendale")
            .first()
        )
        # Stessa regola dell'approvatore: area aziendale prima, reparto dopo,
        # campo denormalizzato solo come ultima spiaggia.
        area = getattr(az, "area_aziendale", None) if az else None
        rep_canonico = getattr(area, "reparto", None) if area is not None else None
        sup_id = _capo_regola_unica(capo_anagrafica_id)
        if sup_id is None:
            sup_id = _as_int(resolve_responsabile_effettivo(area=area, reparto=rep_canonico))
        if sup_id is None:
            sup_id = _as_int(getattr(az, "caporeparto_legacy_id", None)) if az else None
        if sup_id == _as_int(capo_anagrafica_id):
            sup_id = _capo_mai_se_stesso(capo_anagrafica_id)
        if not sup_id:
            return ""
        for capo in capi:
            if _as_int(capo.get("AnagraficaLegacyId")) == sup_id:
                return _capo_option_value(capo)
    except Exception:
        return ""
    return ""


def _giorni_periodo(dt_start, dt_end, limite: int = 31) -> list:
    """Giorni da lunedì a venerdì fra inizio e fine (il primo giorno conta sempre).

    Serve a decidere se il caporeparto è assente per TUTTO il periodo di una
    richiesta su più giorni. Oltre ``limite`` giorni si guarda solo il primo.
    """
    def _d(v):
        return v.date() if isinstance(v, datetime) else v

    inizio, fine = _d(dt_start), _d(dt_end)
    if inizio is None:
        return [timezone.localdate()]
    if fine is None or fine <= inizio or (fine - inizio).days > limite:
        return [inizio]
    giorni = [inizio]
    g = inizio + timedelta(days=1)
    while g <= fine:
        if g.weekday() < 5:
            giorni.append(g)
        g += timedelta(days=1)
    return giorni


def _effective_capo_option(
    *, name: str, email: str, username: str, legacy_user_id: int | None,
    capi: list[dict], request_day=None, request_days=None,
) -> tuple[str, bool]:
    """Caporeparto autoritativo per la richiesta: ``(option, escalated)``.

    È sempre il caporeparto ASSEGNATO al dipendente, anche se in quei giorni è
    assente: dal 15/12/2026 la richiesta non passa più al superiore (deciso
    dall'utente: la mail deve arrivare al caporeparto). ``escalated`` resta
    nella firma per compatibilità ed è sempre ``False``; ``request_day`` e
    ``request_days`` non cambiano più l'approvatore.
    """
    base = _resolve_default_capo_for_user(
        name=name, email=email, username=username, capi=capi, legacy_user_id=legacy_user_id,
    )
    return (base or ""), False


def _load_motivazioni_local(limit: int = 30) -> list[str]:
    if not _table_exists("assenze"):
        return []
    base_sql = f"""
        SELECT DISTINCT motivazione_richiesta
        FROM assenze
        WHERE {_blank_expr('motivazione_richiesta')} IS NOT NULL
    """
    sql = _select_limited(base_sql, "ORDER BY motivazione_richiesta ASC", limit)
    rows = _fetch_all_dict(sql)
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        txt = _strip_tipo_metadata_from_motivazione(row.get("motivazione_richiesta"))
        if txt and txt not in seen:
            seen.add(txt)
            out.append(txt)
    return out


def _request_json(request) -> dict:
    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads((request.body or b"{}").decode("utf-8"))
            if isinstance(payload, dict):
                return payload
        except Exception:
            return {}
    return {}


def _resolve_employee_identity_from_anagrafica(anagrafica_id: int) -> tuple[str, str, int | None] | None:
    if not _table_exists("anagrafica_dipendenti"):
        return None
    cols = legacy_table_columns("anagrafica_dipendenti")
    if not {"id", "nome", "cognome"}.issubset(cols):
        return None
    select_cols = [c for c in ["id", "nome", "cognome", "email", "email_notifica", "utente_id"] if c in cols]
    rows = _fetch_all_dict(
        f"SELECT {_quoted_columns(select_cols)} FROM anagrafica_dipendenti WHERE id = %s",
        [int(anagrafica_id)],
    )
    if not rows:
        return None
    row = rows[0]
    cognome = str(row.get("cognome") or "").strip()
    nome = str(row.get("nome") or "").strip()
    full_name = f"{cognome} {nome}".strip()
    if not full_name:
        return None
    email = str(row.get("email_notifica") or row.get("email") or "").strip().lower()
    legacy_user_id = _as_int(row.get("utente_id"))
    return full_name, email, legacy_user_id


@login_required
@require_http_methods(["POST"])
def _applica_moderazione(request, item_id: int, current: dict, consenso: str, note_gestione: str):
    """Approva o rifiuta un record: scrittura, audit, notifica, coda SharePoint.

    Estratta da ``api_car_aggiorna_consenso`` perche' la moderazione in blocco
    deve fare **esattamente** le stesse cose: una seconda implementazione
    avrebbe finito per dimenticarsi l'audit o la notifica al richiedente.
    Ritorna l'esito dell'accodamento SharePoint, oppure ``None`` se la scrittura
    non e' andata a buon fine.
    """
    updates = {
        "consenso": consenso,
        "moderation_status": _CONSENSO_TO_MOD.get(consenso, 2),
        "note_gestione": note_gestione,
        "modified_datetime": timezone.now(),
    }
    updates.update(_approval_timestamp_update(consenso, current))
    if not _update_assenza(item_id, updates):
        return None

    from .. import hr as _hr

    _hr.registra(
        item_id,
        "approvata" if consenso == "Approvato" else "rifiutata",
        utente=request.user.get_username(),
        prima=current,
        dopo=updates,
        motivo=note_gestione,
    )

    try:
        from core.audit import log_action as _log

        _log(request, "assenza_moderata", "assenze", {
            "item_id": item_id,
            "consenso": consenso,
            "note_gestione": note_gestione,
        })
    except Exception:
        pass

    _notify_esito_dipendente(request, current, consenso, note_gestione)
    return _sp_enqueue_upsert(item_id)


def _notify_esito_dipendente(request, record: dict, consenso: str, note: str = "") -> None:
    """Decisione presa dal portale: chiude il link della mail e avvisa il dipendente (best-effort)."""
    from automazioni.services import chiudi_approvazioni_pendenti

    from ..mail_esito_service import send_esito_dipendente

    try:
        nome, email, _ = _legacy_identity(request)
    except Exception:
        nome, email = "", ""
    try:
        chiudi_approvazioni_pendenti(
            "assenze",
            record.get("id"),
            "approved" if consenso == "Approvato" else "rejected",
            decided_by=email or nome or request.user.get_username(),
        )
    except Exception:
        logger.warning("Assenze: richiesta di approvazione via mail non chiusa (id=%s)", record.get("id"), exc_info=True)

    tipo_display = _tipo_for_display(record.get("tipo_assenza"), record.get("motivazione_richiesta"))
    try:
        send_esito_dipendente(
            record,
            consenso=consenso,
            tipo_display=tipo_display,
            note=note,
            deciso_da=nome or email or request.user.get_username(),
        )
    except Exception:
        logger.warning("Assenze: mail di esito al dipendente non inviata (id=%s)", record.get("id"), exc_info=True)
    from .. import avvisi

    avvisi.esito(record, consenso=consenso, tipo_display=tipo_display, note=note, deciso_da=nome)


def _e_propria_assenza(request, current: dict) -> bool:
    """La richiesta e' di chi sta moderando? Stesso riconoscimento di «modifica la tua richiesta».

    Con il sistema dei ruoli acceso nessuno approva o rifiuta la propria assenza
    (separazione dei compiti, come nei DPI): decide un altro responsabile.
    """
    from core.permessi import sistema_ruoli_attivo

    if not sistema_ruoli_attivo():
        return False
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user is not None and _as_int(current.get("utente_id")) == int(legacy_user.id):
        return True
    name, email, _ = _legacy_identity(request)
    rec_email = str(current.get("email_esterna") or "").strip().upper()
    user_email = str(email or "").strip().upper()
    return bool((user_email and rec_email == user_email) or _stesso_nome(current.get("copia_nome"), name))


def _e_mia_richiesta(request, current: dict) -> bool:
    """La richiesta è intestata a chi la guarda? Stessa regola dell'eliminazione delle proprie.

    Prima gli identificatori univoci (utente legacy, username, email), il nome
    solo per le righe che non ne hanno.
    """
    name, email, legacy_user_id = _legacy_identity(request)
    username = str(request.user.get_username() or "").strip()
    rec_utente_id = _as_int(current.get("utente_id"))
    rec_username = str(current.get("aliasusername") or "").strip()
    rec_email = str(current.get("email_esterna") or "").strip()
    if legacy_user_id is not None and rec_utente_id is not None:
        return rec_utente_id == legacy_user_id
    if username and rec_username:
        return rec_username.casefold() == username.casefold()
    if email and rec_email:
        return rec_email.casefold() == email.casefold()
    return _stesso_nome(current.get("copia_nome"), name)


def _notify_assenza_modificata(request, record: dict, modifiche: list[dict], *, motivo: str = "") -> None:
    """Avvisa assenza@ e il capo reparto di una richiesta modificata (best-effort).

    Non parte se e' cambiato solo lo stato: approvazione e rifiuto hanno gia' le
    loro mail dalle automazioni.
    """
    from ..mail_modifica_service import send_assenza_modificata_notification

    rilevanti = [m for m in modifiche or [] if m.get("campo") != "Stato"]
    if not rilevanti:
        return
    # Il capo e' un destinatario in piu': se non si risolve, la mail parte
    # comunque verso la casella assenze.
    capo_email = ""
    try:
        capo_email = _resolve_capo_option_value_from_ids(
            local_id=_as_int(record.get("capo_reparto_id")),
            lookup_id=_as_int(record.get("capo_reparto_lookup_id")),
            capi=_load_capi_options(),
        )
    except Exception:
        logger.warning("Notifica modifica assenza id=%s: capo reparto non risolto", record.get("id"), exc_info=True)
    try:
        nome, email, _ = _legacy_identity(request)
        send_assenza_modificata_notification(
            record,
            modifiche=rilevanti,
            tipo_display=_tipo_for_display(record.get("tipo_assenza"), record.get("motivazione_richiesta")),
            capo_email=capo_email,
            modificata_da=nome or email or request.user.get_username(),
            motivo=motivo,
        )
    except Exception:
        logger.warning("Notifica modifica assenza id=%s non inviata", record.get("id"), exc_info=True)
    try:
        from .. import avvisi

        nome, email, _ = _legacy_identity(request)
        avvisi.modificata(record, capo_email=capo_email, chi=nome, autore_email=email,
                          tipo_display=_tipo_for_display(record.get("tipo_assenza"), record.get("motivazione_richiesta")))
    except Exception:
        logger.warning("Campanella modifica assenza id=%s non creata", record.get("id"), exc_info=True)


def _notify_assenza_deleted(request, record: dict) -> None:
    """Costruisce destinatari/contesto e invia l'avviso di eliminazione.

    Risolve l'email del capo reparto dai lookup del record e l'identita' di chi
    esegue l'eliminazione; delega l'invio a mail_delete_service (fail-open).
    """
    from ..mail_delete_service import send_assenza_deleted_notification

    capi = _load_capi_options()
    capo_email = _resolve_capo_option_value_from_ids(
        local_id=_as_int(record.get("capo_reparto_id")),
        lookup_id=_as_int(record.get("capo_reparto_lookup_id")),
        capi=capi,
    )
    deleted_by_name, deleted_by_email, _ = _legacy_identity(request)
    tipo_display = _tipo_for_display(
        record.get("tipo_assenza"), record.get("motivazione_richiesta")
    )
    send_assenza_deleted_notification(
        record,
        tipo_display=tipo_display,
        capo_email=capo_email,
        deleted_by_name=deleted_by_name,
        deleted_by_email=deleted_by_email,
    )
    # La richiesta non c'è più: il link Approva/Rifiuta nella mail del capo si chiude.
    try:
        from automazioni.services import chiudi_approvazioni_pendenti

        chiudi_approvazioni_pendenti("assenze", record.get("id"), "rejected",
                                     decided_by=deleted_by_email or deleted_by_name or request.user.get_username())
    except Exception:
        logger.warning("Assenza cancellata id=%s: link di approvazione non chiuso", record.get("id"), exc_info=True)
    from .. import avvisi

    avvisi.cancellata(record, capo_email=capo_email, tipo_display=tipo_display, chi=deleted_by_name,
                      autore_email=deleted_by_email)


# ─────────────────────────────────────────────────────────────────────────────
# Export CSV
# ─────────────────────────────────────────────────────────────────────────────


class _Echo:
    """Pseudo-buffer per StreamingHttpResponse con csv.writer."""
    def write(self, value):
        return value


def _csv_streaming_response(rows_iter, headers: list[str], filename: str) -> StreamingHttpResponse:
    writer = safe_csv_writer(_Echo())

    def stream():
        yield writer.writerow(headers)
        for row in rows_iter:
            yield writer.writerow(row)

    resp = StreamingHttpResponse(bom_first(stream()), content_type=CSV_CONTENT_TYPE)
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp

# Colonne ordinabili: chiave usata nell'URL -> espressione SQL. Whitelist, non
# interpolazione: l'ordinamento arriva dalla query string.
ADMIN_ORDINAMENTI = {
    "id": "id",
    "dipendente": "copia_nome",
    "tipo": "tipo_assenza",
    "inizio": "data_inizio",
    "fine": "data_fine",
    "stato": "COALESCE(moderation_status, 2)",
    "creata": "created_datetime",
}
ADMIN_ORDINAMENTO_DEFAULT = "inizio"


def _admin_order_by(ordina: str, verso: str) -> str:
    """ORDER BY del pannello admin, da una whitelist (mai interpolazione libera).

    `id` fa da secondo criterio: senza, due righe con lo stesso valore possono
    scambiarsi di posto fra una pagina e l'altra e una sparirebbe dall'elenco.
    Non lo si ripete quando si ordina gia' per id: SQL Server rifiuta la stessa
    colonna due volte nell'ORDER BY (errore 169).
    """
    if ordina not in ADMIN_ORDINAMENTI:
        ordina = ADMIN_ORDINAMENTO_DEFAULT
    direzione = "ASC" if str(verso or "").lower() == "asc" else "DESC"
    order_by = f"ORDER BY {ADMIN_ORDINAMENTI[ordina]} {direzione}"
    if ordina != "id":
        order_by += ", id DESC"
    return order_by


# Nomi importati che i pilastri chiamano come ``_helpers.X`` (un solo bersaglio per mock.patch).
_VIA_HELPERS = (connections, get_legacy_user, legacy_table_columns, log_action, render, user_can_modulo_action)
