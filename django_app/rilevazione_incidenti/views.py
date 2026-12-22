from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from datetime import datetime
from functools import wraps

import requests
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.acl_v2 import request_has_permission_code
from core.csv_export import safe_csv_writer
from core.audit import log_action
from core.graph_utils import acquire_graph_token
from core.legacy_utils import get_legacy_user, is_legacy_admin
from core.module_branding import get_module_branding_context, handle_module_branding_post
from core.permessi import legacy_id, puo_fare, sistema_ruoli_attivo, utenti_visibili
from core.permessi.negato import risposta_negata

from .acl_bootstrap import PERM_IMPOSTAZIONI_MANAGE

from .models import RilevazioneIncidente, SicurezzaImpostazioni, TipoEventoSicurezza
from .services import EVENT_TYPE_LABELS, get_safety_kpis, normalize_tipo_evento

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Costanti
# ---------------------------------------------------------------------------

TIPOLOGIE = [
    ("Unsafe Condition", "Unsafe Condition"),
    ("Unsafe Act", "Unsafe Act"),
    ("Near Miss", "Near Miss"),
    ("Accident", "Accident"),
    ("Early Warning", "Early Warning"),
]

TIPI_EVENTO_NORMALIZZATI = [
    (TipoEventoSicurezza.UNSAFE_CONDITION, EVENT_TYPE_LABELS[TipoEventoSicurezza.UNSAFE_CONDITION]),
    (TipoEventoSicurezza.NEAR_MISS, EVENT_TYPE_LABELS[TipoEventoSicurezza.NEAR_MISS]),
    (TipoEventoSicurezza.INCIDENTE, EVENT_TYPE_LABELS[TipoEventoSicurezza.INCIDENTE]),
]

REPARTI = [
    "AGGIUSTAGGIO",
    "TORNI / FRESE",
    "CNC",
    "CNC 5 ASSI",
    "CN5",
    "CQF",
    "LOGISTICA",
    "IMBALLAGGIO",
    "P.PRESSIONE / LAV.CONDOTTI",
    "UFFICI",
    "MANUTENZIONE",
    "ALTRO",
]

CAUSE_EVENTO = [
    "Comportamento non sicuro",
    "Condizione non sicura",
    "Mancanza di formazione",
    "Mancanza di DPI",
    "Guasto attrezzatura",
    "Procedure non rispettate",
    "Fattore ambientale",
    "Altro",
]

PERSONE_COINVOLTE_CHOICES = [
    "Dipendente",
    "Visitatore",
    "Appaltatore",
    "Fornitore",
]

APPROVAZIONE_RLS_CHOICES = [
    "Approvato",
    "Non approvato",
    "In attesa",
]

# ---------------------------------------------------------------------------
# Helpers interni
# ---------------------------------------------------------------------------


def _get_impostazioni() -> SicurezzaImpostazioni:
    obj, _ = SicurezzaImpostazioni.objects.get_or_create(pk=1)
    return obj


def _get_reparti() -> list[str]:
    # Fonte unica: catalogo Reparto canonico (anagrafica). Le nuove segnalazioni
    # scelgono da qui, non più da liste legacy di modulo. Fallback alla config
    # di modulo / lista statica solo se il catalogo canonico è vuoto.
    try:
        from anagrafica.models import Reparto
        canonici = list(
            Reparto.objects.filter(is_active=True)
            .order_by("nome")
            .values_list("nome", flat=True)
        )
        if canonici:
            return canonici
    except Exception:
        logger.warning("rilevazione_incidenti: catalogo Reparto canonico non leggibile", exc_info=True)
    cfg = _get_impostazioni()
    return list(cfg.reparti_custom) if cfg.reparti_custom else REPARTI


def _get_cause_evento() -> list[str]:
    cfg = _get_impostazioni()
    return list(cfg.cause_evento_custom) if cfg.cause_evento_custom else CAUSE_EVENTO


def _planimetria_layout_options() -> list[dict]:
    """Piante attive per il selettore del punto nel modulo (id, nome, immagine)."""
    try:
        from assets.models import PlantLayout
        from assets.services.planimetria_livelli import piante_autonome
        from assets.services.planimetria_unica import pianta_principale

        prima = pianta_principale()  # già scelta quando si apre il modulo
        piante = sorted(
            piante_autonome(PlantLayout.objects.filter(is_active=True)).order_by("category", "name"),
            key=lambda row: prima is None or row.pk != prima.pk,
        )
        return [
            {"id": row.id, "name": f"{row.category} · {row.name}", "image_url": row.image.url}
            for row in piante
            if row.image
        ]
    except Exception:
        return []


def _planimetria_area_options():
    try:
        from assets.models import PlantLayoutArea
        return (
            PlantLayoutArea.objects.select_related("layout")
            .filter(layout__is_active=True)
            .order_by("layout__category", "sort_order", "name")
        )
    except Exception:
        return []


def _legacy_identity(request) -> tuple[str, str]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user:
        name = (legacy_user.nome or "").strip() or request.user.get_full_name() or request.user.get_username()
        email = (legacy_user.email or "").strip().lower() or (request.user.email or "").strip().lower()
        return name, email
    name = request.user.get_full_name() or request.user.get_username()
    email = (request.user.email or "").strip().lower()
    return name, email


MODULO = "rilevazione_incidenti"


def _visibili(request, items: list[dict]) -> list[dict]:
    """Con i ruoli attivi tiene solo le rilevazioni che la persona puo' vedere."""
    if not sistema_ruoli_attivo():
        return items
    ammessi = utenti_visibili(request, MODULO, "vedere")
    if ammessi is None:
        return items
    return [f for f in items if _autore(f) in ammessi]


def _autore(fields: dict) -> int | None:
    try:
        valore = (fields or {}).get("SegnalatoDaLegacyId")
        return int(valore) if valore else None
    except (TypeError, ValueError):
        return None


def _nega_se_non_visibile(request, fields: dict | None, azione: str = "vedere"):
    """Risposta 403 se i ruoli non consentono ``azione`` su questa rilevazione, altrimenti None."""
    if not sistema_ruoli_attivo() or fields is None:
        return None
    if puo_fare(request, MODULO, azione, fields):
        return None
    return risposta_negata(
        request,
        "Questa rilevazione non rientra fra quelle che il tuo ruolo ti consente di vedere.",
        pagina="Segnalazione incidenti",
    )


def _can_create(request) -> bool:
    """Capireparto/preposti: acl_preposti whitelist. Vuota = accesso aperto."""
    if not request.user.is_authenticated:
        return False
    if sistema_ruoli_attivo():
        return puo_fare(request, MODULO, "creare")
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    cfg = _get_impostazioni()
    acl = cfg.acl_preposti or []
    if not acl:
        return True
    username = request.user.get_username().lower()
    email = (request.user.email or "").lower()
    return any(v.lower() in (username, email) for v in acl)


def _can_manage_rspp(request) -> bool:
    """RSPP/ASPP: acl_rspp whitelist. Solo admin se vuota."""
    if not request.user.is_authenticated:
        return False
    if sistema_ruoli_attivo():
        return puo_fare(request, MODULO, "gestire")
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    cfg = _get_impostazioni()
    acl = cfg.acl_rspp or []
    if not acl:
        return False
    username = request.user.get_username().lower()
    email = (request.user.email or "").lower()
    return any(v.lower() in (username, email) for v in acl)


def _can_manage_settings(request) -> bool:
    if not request.user.is_authenticated:
        return False
    if getattr(request.user, "is_superuser", False):
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    # ACL v2 canonico: concedibile per ruolo da /admin-portale/acl-canonico/
    # (additivo, fail-closed).
    return request_has_permission_code(request, PERM_IMPOSTAZIONI_MANAGE)


@login_required
@require_POST
def api_copilota_incidente(request):
    """Analisi RCA proposta per un evento di sicurezza (read-only, NON salva nulla).

    Gate: preposti/creatori (acl_preposti) o RSPP (acl_rspp). Endpoint protetto ->
    JSON 403, mai redirect HTML. CSRF via middleware. L'audit a monte resta
    metadata-only: qui non si logga il testo dell'evento.
    """
    from django.http import JsonResponse

    if not (_can_create(request) or _can_manage_rspp(request)):
        return JsonResponse({"error": "forbidden"}, status=403)

    try:
        payload = json.loads(request.body or b"{}")
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    attivita = str(payload.get("descrizione_attivita") or "").strip()
    avvenimento = str(payload.get("descrizione_avvenimento") or "").strip()
    if not (attivita or avvenimento):
        return JsonResponse({"error": "descrizione mancante"}, status=400)

    from rilevazione_incidenti.ai_copilota import proponi_analisi_incidente

    proposta = proponi_analisi_incidente(
        descrizione_attivita=attivita, descrizione_avvenimento=avvenimento
    )
    return JsonResponse({"success": True, "proposta": proposta})


def _create_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not _can_create(request):
            return render(request, "core/pages/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)
    return _wrapped


# ---------------------------------------------------------------------------
# Graph API helpers
# ---------------------------------------------------------------------------


def _graph_headers() -> dict:
    from django.conf import settings
    tenant_id = getattr(settings, "GRAPH_TENANT_ID", "")
    client_id = getattr(settings, "GRAPH_CLIENT_ID", "")
    client_secret = getattr(settings, "GRAPH_CLIENT_SECRET", "")
    token = acquire_graph_token(tenant_id, client_id, client_secret)
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _sp_base_url() -> str:
    cfg = _get_impostazioni()
    site_id = cfg.sharepoint_site_id.strip()
    list_id = cfg.sharepoint_list_id.strip()
    return f"https://graph.microsoft.com/v1.0/sites/{site_id}/lists/{list_id}"


# Lista, statistiche ed export leggono TUTTA la lista SharePoint: senza cache ogni
# apertura di pagina tiene occupato un thread del server per l'intera paginazione.
# Cache breve, invalidata da ogni scrittura (_create/_update/_delete_item).
_SP_ITEMS_CACHE_KEY = "rilevazione_incidenti:sp_items:v1"
_SP_ITEMS_CACHE_TTL = 60
_SP_FETCH_BUDGET_SECONDS = 45


def _invalidate_items_cache() -> None:
    from django.core.cache import cache

    try:
        cache.delete(_SP_ITEMS_CACHE_KEY)
    except Exception:
        logger.warning("rilevazione_incidenti: invalidazione cache lista fallita", exc_info=True)


def _fetch_items() -> list[dict]:
    """Recupera tutti gli item dalla lista SharePoint (cache 60s, tempo massimo 45s)."""
    import time

    from django.core.cache import cache

    try:
        cached = cache.get(_SP_ITEMS_CACHE_KEY)
    except Exception:
        cached = None
    if cached is not None:
        return cached

    url = (
        _sp_base_url()
        + "/items?$expand=fields"
        "&$top=999"
        "&$orderby=fields/Data_e_ora_rilevazione desc"
    )
    headers = _graph_headers()
    items = []
    deadline = time.monotonic() + _SP_FETCH_BUDGET_SECONDS
    while url:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("SharePoint non ha risposto in tempo: riprovare fra poco.")
        resp = requests.get(url, headers=headers, timeout=min(30, max(5, remaining)))
        resp.raise_for_status()
        data = resp.json()
        items.extend(data.get("value", []))
        url = data.get("@odata.nextLink")
    try:
        cache.set(_SP_ITEMS_CACHE_KEY, items, timeout=_SP_ITEMS_CACHE_TTL)
    except Exception:
        logger.warning("rilevazione_incidenti: salvataggio cache lista fallito", exc_info=True)
    return items


def _fetch_item(sp_id: str) -> dict:
    url = _sp_base_url() + f"/items/{sp_id}?$expand=fields"
    resp = requests.get(url, headers=_graph_headers(), timeout=15)
    resp.raise_for_status()
    return resp.json()


def _create_item(fields: dict) -> dict:
    url = _sp_base_url() + "/items"
    payload = {"fields": fields}
    resp = requests.post(url, json=payload, headers=_graph_headers(), timeout=15)
    resp.raise_for_status()
    _invalidate_items_cache()
    return resp.json()


def _update_item(sp_id: str, fields: dict) -> None:
    url = _sp_base_url() + f"/items/{sp_id}/fields"
    resp = requests.patch(url, json=fields, headers=_graph_headers(), timeout=15)
    resp.raise_for_status()
    _invalidate_items_cache()


def _delete_item(sp_id: str) -> None:
    url = _sp_base_url() + f"/items/{sp_id}"
    resp = requests.delete(url, headers=_graph_headers(), timeout=15)
    resp.raise_for_status()
    _invalidate_items_cache()


# ---------------------------------------------------------------------------
# Derivazione stato
# ---------------------------------------------------------------------------


def _deriva_stato(fields: dict) -> str:
    """Restituisce CHIUSO / APPROVATO / APERTO in base ai campi SharePoint."""
    if fields.get("Chiusura_RSPP"):
        return "CHIUSO"
    # Solo «Approvato»: anche «Non approvato» e «In attesa» sono valori pieni.
    if str(fields.get("Approvazione_RLS") or "").strip().lower() == "approvato":
        return "APPROVATO"
    return "APERTO"


# Filtro ``?stato=IN_ANALISI`` della lista: tutto cio' che l'RSPP non ha ancora chiuso
# (APERTO + APPROVATO). E' l'insieme della tessera «in analisi» della home.
STATO_IN_ANALISI = "IN_ANALISI"


def anno_rilevazione(fields: dict) -> int | None:
    """Anno (ora locale) della data di rilevazione, per il filtro ``?anno=`` della lista.

    Stessa regola dei conteggi per anno (``data_segnalazione__date`` e' in ora locale)."""
    from django.utils import timezone

    raw = str((fields or {}).get("Data_e_ora_rilevazione") or "").strip()
    if not raw:
        return None
    try:
        quando = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return int(raw[:4]) if raw[:4].isdigit() else None
    if timezone.is_aware(quando):
        quando = timezone.localtime(quando)
    return quando.year


def _safe_year(date_str: str) -> bool:
    try:
        datetime.fromisoformat(date_str[:10])
        return True
    except Exception:
        return False


def _bool_field(fields: dict, key: str) -> bool:
    val = fields.get(key)
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in ("true", "1", "si", "sì", "yes")
    return bool(val)


def _enrich_event_fields(fields: dict) -> dict:
    tipo = normalize_tipo_evento(fields.get("Tipo_evento") or fields.get("Tipologia_scheda"))
    fields["Tipo_evento"] = tipo
    fields["Tipo_evento_label"] = EVENT_TYPE_LABELS.get(tipo, tipo)
    return fields


def _fornitori_options():
    """Ditte attive per «Ditta esterna coinvolta» (solo archivio locale)."""
    try:
        from anagrafica.models import Fornitore

        return list(Fornitore.objects.filter(is_active=True).order_by("ragione_sociale").only("id", "ragione_sociale"))
    except Exception:  # noqa: BLE001
        return []


def _add_local_only_fields(fields: dict, post) -> dict:
    tipo_evento = post.get("tipo_evento") or normalize_tipo_evento(post.get("Tipologia_scheda", ""))
    fields["Tipo_evento"] = normalize_tipo_evento(tipo_evento)
    area_id = (post.get("planimetria_area_id") or "").strip()
    fields["PlanimetriaAreaId"] = area_id
    fields["PlanimetriaPunto"] = (post.get("planimetria_punto") or "").strip()
    fields["FornitoreId"] = (post.get("fornitore_id") or "").strip()
    return fields


def parse_planimetria_punto(raw) -> tuple[int, float, float] | None:
    """«id_pianta;x;y» → (id, x, y) con x/y entro 0-100; None se vuoto o non valido."""
    parts = str(raw or "").strip().split(";")
    if len(parts) != 3:
        return None
    try:
        layout_id, x, y = int(parts[0]), float(parts[1]), float(parts[2])
    except (TypeError, ValueError):
        return None
    if layout_id <= 0 or not (0 <= x <= 100 and 0 <= y <= 100):
        return None
    return layout_id, round(x, 2), round(y, 2)


# ---------------------------------------------------------------------------
# Storage locale (fallback quando SharePoint non è configurato)
# ---------------------------------------------------------------------------

# Mapping nome-campo SP → campo modello RilevazioneIncidente
_SP_TO_MODEL: dict[str, str] = {
    "Nominativo": "nominativo",
    "Tipologia_scheda": "tipologia_scheda",
    "Tipo_evento": "tipo_evento",
    "Reparto": "reparto",
    "Reparto_txt": "reparto",
    "Data_e_ora_rilevazione": "data_segnalazione",
    "Descrizione_x0020_attivit_x00e0__x0020_che_x0020_venivano_x0020_svolte_x0020_durante_x0020_l_x0027_accaduto": "descrizione_attivita",
    "Descrizione_x0020_avvenimento": "descrizione_avvenimento",
    "Descrizione_x0020_avvenimento_x0020__x0022_Quasi_x0020_incidente_x0022_": "descrizione_avvenimento",
    "Incidenti_causato_da_uso_macchina_x0020_": "usa_macchina",
    "Nome_x0020_macchina_x002F_attrezzatura_e_utilizzo": "nome_macchina",
    "Buono_x0020_stato_x0020_macchina_x002F_attrezzatura": "buono_stato_macchina",
    "Utilizzo_x0020_DPI_x0020_previsti": "utilizzo_dpi",
    "Prima_x0020_volta_x0020_quasi_x0020_incidente": "prima_volta",
    "Persone_x0020_coinvolte": "persone_coinvolte",
    "Causa_x0020_che_x0020_ha_x0020_determinato_x0020_l_x0027_evento": "causa_evento",
    "Altre_x0020_cause": "altre_cause",
    "Misure_x0020_tecniche_x002C__x0020_organizzative_x0020_o_x0020_procedurali_x0020_per_x0020_evitare_x0020_che_x0020_possa_x0020_riaccedere_x0020_questo_x0020_genere_x0020_di_x0020_evento": "misure_tecniche",
    "Quali_x0020_misure_x0020_adottare": "quali_misure",
    "Approvazione_RLS": "approvazione_rls",
    "Note_x0020_preposto": "note_preposto",
    "Note_RSPP_x0020__x002F__x0020_ASPP": "note_rspp",
    "Data_approvazione_RLS": "data_approvazione_rls",
    "Chiusura_RSPP": "chiusura_rspp",
    "Data_chiusura_RSPP": "data_chiusura_rspp",
    "x31__x0020_WHY": "why_1",
    "x32__x0020_WHY": "why_2",
    "x33__x0020_WHY": "why_3",
    "x34__x0020_WHY": "why_4",
    "x35__x0020_WHY": "why_5",
    "Partecipanti": "partecipanti",
    "SegnalatoDaLegacyId": "segnalato_da_legacy_id",
}

_BOOL_MODEL_FIELDS = {
    "usa_macchina", "buono_stato_macchina", "utilizzo_dpi",
    "prima_volta", "misure_tecniche", "chiusura_rspp",
}
_DATE_MODEL_FIELDS = {"data_approvazione_rls", "data_chiusura_rspp"}
_DATETIME_MODEL_FIELDS = {"data_segnalazione"}


def _use_local(cfg: SicurezzaImpostazioni) -> bool:
    return not (cfg.sharepoint_site_id and cfg.sharepoint_list_id)


def _sp_fields_to_kwargs(sp_fields: dict) -> dict:
    """Converte un dict con nomi-campo SP in kwargs per il modello RilevazioneIncidente."""
    from datetime import date as date_type

    result: dict = {}
    seen: set[str] = set()  # evita doppio write su campi con più chiavi SP

    for sp_key, value in sp_fields.items():
        model_field = _SP_TO_MODEL.get(sp_key)
        if model_field is None or model_field in seen:
            continue
        seen.add(model_field)

        if model_field == "segnalato_da_legacy_id":
            try:
                result[model_field] = int(value) if value else None
            except (TypeError, ValueError):
                result[model_field] = None
        elif model_field in _BOOL_MODEL_FIELDS:
            if isinstance(value, bool):
                result[model_field] = value
            else:
                result[model_field] = str(value).lower() in ("true", "1", "on", "si", "sì")
        elif model_field in _DATETIME_MODEL_FIELDS:
            if value:
                try:
                    from django.utils import timezone as tz
                    naive = datetime.fromisoformat(str(value))
                    result[model_field] = tz.make_aware(naive) if tz.is_naive(naive) else naive
                except (ValueError, TypeError):
                    result[model_field] = None
            else:
                result[model_field] = None
        elif model_field in _DATE_MODEL_FIELDS:
            if value:
                try:
                    result[model_field] = date_type.fromisoformat(str(value)[:10])
                except (ValueError, TypeError):
                    result[model_field] = None
            else:
                result[model_field] = None
        else:
            result[model_field] = value or ""

    result["tipo_evento"] = normalize_tipo_evento(
        sp_fields.get("Tipo_evento") or sp_fields.get("Tipologia_scheda")
    )
    if "PlanimetriaPunto" in sp_fields:
        punto = parse_planimetria_punto(sp_fields.get("PlanimetriaPunto"))
        from assets.models import PlantLayout

        if punto and PlantLayout.objects.filter(pk=punto[0]).exists():
            result["planimetria_layout_id"], result["planimetria_x"], result["planimetria_y"] = punto
        else:
            result["planimetria_layout_id"] = result["planimetria_x"] = result["planimetria_y"] = None
    if "FornitoreId" in sp_fields:
        fid = str(sp_fields.get("FornitoreId") or "")
        result["fornitore_id"] = int(fid) if fid.isdigit() else None
    if "PlanimetriaAreaId" in sp_fields:
        area_id = sp_fields.get("PlanimetriaAreaId")
        try:
            result["planimetria_area_id"] = int(area_id) if area_id else None
        except (TypeError, ValueError):
            result["planimetria_area_id"] = None

    return result


def _fetch_items_local(*, archiviate: bool = False) -> list[dict]:
    qs = RilevazioneIncidente.tutte.filter(archiviata_il__isnull=False) if archiviate else RilevazioneIncidente.objects.all()
    # Area e punto della planimetria in una sola query, non riga per riga (audit P7).
    qs = qs.select_related("planimetria_area", "planimetria_layout", "fornitore")
    items = []
    for inst in qs:
        items.append({"id": str(inst.pk), "fields": inst.as_sp_fields()})
    return items


def _fetch_item_local(pk: str) -> dict:
    # Anche le archiviate: il dettaglio le mostra con il motivo e «Ripristina».
    inst = RilevazioneIncidente.tutte.select_related("archiviata_da").get(pk=int(pk))
    return {"id": str(inst.pk), "fields": inst.as_sp_fields(), "archiviata": inst if inst.is_archiviata else None}


def _create_item_local(sp_fields: dict) -> dict:
    kwargs = _sp_fields_to_kwargs(sp_fields)
    inst = RilevazioneIncidente.objects.create(**kwargs)
    return {"id": str(inst.pk)}


def _update_item_local(pk: str, sp_fields: dict) -> None:
    inst = RilevazioneIncidente.objects.get(pk=int(pk))
    kwargs = _sp_fields_to_kwargs(sp_fields)
    for field, value in kwargs.items():
        setattr(inst, field, value)
    if kwargs:
        inst.save(update_fields=list(kwargs.keys()))


def _archivia_item_local(pk: str, *, utente, motivo: str) -> bool:
    """Archivia (non cancella) una segnalazione locale. False se era gia' archiviata."""
    return bool(RilevazioneIncidente.objects.filter(pk=int(pk)).update(
        archiviata_il=timezone.now(), archiviata_da=utente, motivo_archiviazione=motivo[:500],
    ))


# ---------------------------------------------------------------------------
# View: lista
# ---------------------------------------------------------------------------


@login_required
def lista(request):
    cfg = _get_impostazioni()
    items = []
    error = None
    # «Eliminate»: le segnalazioni archiviate, solo per chi puo' ripristinarle.
    vedi_archiviate = request.GET.get("archiviate") == "1" and _use_local(cfg) and _can_manage_rspp(request)

    if not _use_local(cfg):
        try:
            raw = _fetch_items()
            for item in raw:
                f = item.get("fields", {})
                f["sp_id"] = item["id"]
                f["stato"] = _deriva_stato(f)
                _enrich_event_fields(f)
                items.append(f)
        except Exception as exc:
            logger.warning("rilevazione_incidenti lista: errore Graph API: %s", exc)
            error = str(exc)
    else:
        try:
            raw = _fetch_items_local(archiviate=vedi_archiviate)
            for item in raw:
                f = item.get("fields", {})
                f["sp_id"] = item["id"]
                f["stato"] = _deriva_stato(f)
                _enrich_event_fields(f)
                items.append(f)
        except Exception as exc:
            logger.warning("rilevazione_incidenti lista: errore DB locale: %s", exc)
            error = str(exc)

    items = _visibili(request, items)

    # Stats globali (prima dei filtri)
    _stati_cnt = Counter(f["stato"] for f in items)
    _tipi_cnt = Counter((f.get("Tipologia_scheda") or "").strip() for f in items)
    _eventi_cnt = Counter(normalize_tipo_evento(f.get("Tipo_evento") or f.get("Tipologia_scheda")) for f in items)
    # Filtro reparto = valori canonici (catalogo) UNITI ai testi storici dei
    # record esistenti, così si può filtrare sia i nuovi (canonici) sia lo storico.
    all_reparti = sorted(
        {
            (f.get("Reparto") or f.get("Reparto_txt") or "").strip()
            for f in items
            if (f.get("Reparto") or f.get("Reparto_txt") or "").strip()
        }
        | set(_get_reparti())
    )
    stats = {
        "totale": len(items),
        "aperti": _stati_cnt.get("APERTO", 0),
        "approvati": _stati_cnt.get("APPROVATO", 0),
        "chiusi": _stati_cnt.get("CHIUSO", 0),
        "unsafe_condition": _tipi_cnt.get("Unsafe Condition", 0),
        "unsafe_act": _tipi_cnt.get("Unsafe Act", 0),
        "near_miss": _tipi_cnt.get("Near Miss", 0),
        "accident": _tipi_cnt.get("Accident", 0),
        "early_warning": _tipi_cnt.get("Early Warning", 0),
        "eventi_unsafe_condition": _eventi_cnt.get(TipoEventoSicurezza.UNSAFE_CONDITION, 0),
        "eventi_near_miss": _eventi_cnt.get(TipoEventoSicurezza.NEAR_MISS, 0),
        "eventi_incidente": _eventi_cnt.get(TipoEventoSicurezza.INCIDENTE, 0),
    }

    # Filtri
    search = (request.GET.get("q") or "").strip()
    tipo_filter = (request.GET.get("tipo") or "").strip()
    evento_filter = (request.GET.get("tipo_evento") or "").strip()
    stato_filter = (request.GET.get("stato") or "").strip()
    reparto_filter = (request.GET.get("reparto") or "").strip()
    # «anno=AAAA» (tessere per anno di home e hub): solo le rilevazioni di quell'anno.
    anno_raw = (request.GET.get("anno") or "").strip()
    anno_filter = int(anno_raw) if anno_raw.isdigit() and len(anno_raw) == 4 else None

    if anno_filter:
        items = [f for f in items if anno_rilevazione(f) == anno_filter]
    if search:
        sl = search.lower()
        items = [
            f for f in items
            if sl in (f.get("Nominativo") or "").lower()
            or sl in (f.get("Reparto") or "").lower()
            or sl in (f.get("Reparto_txt") or "").lower()
            or sl in (f.get("Descrizione_x0020_avvenimento") or "").lower()
        ]
    if tipo_filter:
        # strip() come nei conteggi delle tessere (_tipi_cnt): stesso insieme, stesso numero.
        items = [f for f in items if (f.get("Tipologia_scheda") or "").strip() == tipo_filter]
    if evento_filter:
        items = [
            f for f in items
            if normalize_tipo_evento(f.get("Tipo_evento") or f.get("Tipologia_scheda")) == evento_filter
        ]
    if stato_filter == STATO_IN_ANALISI:
        items = [f for f in items if f["stato"] != "CHIUSO"]
    elif stato_filter:
        items = [f for f in items if f["stato"] == stato_filter]
    if reparto_filter:
        items = [
            f for f in items
            if (f.get("Reparto") or f.get("Reparto_txt") or "") == reparto_filter
        ]

    can_create = _can_create(request)
    can_rspp = _can_manage_rspp(request)

    return render(request, "rilevazione_incidenti/pages/lista.html", {
        "items": items,
        "search": search,
        "tipo_filter": tipo_filter,
        "evento_filter": evento_filter,
        "stato_filter": stato_filter,
        "reparto_filter": reparto_filter,
        "anno_filter": anno_filter or "",
        "tipologie": [t[0] for t in TIPOLOGIE],
        "tipi_evento": TIPI_EVENTO_NORMALIZZATI,
        "all_reparti": all_reparti,
        "can_create": can_create,
        "can_rspp": can_rspp,
        "can_manage_settings": _can_manage_settings(request),
        "error": error,
        "stats": stats,
        "vedi_archiviate": vedi_archiviate,
        "n_archiviate": (RilevazioneIncidente.tutte.filter(archiviata_il__isnull=False).count()
                         if can_rspp and _use_local(cfg) else 0),
    })


# ---------------------------------------------------------------------------
# View: nuovo (selezione tipo + form)
# ---------------------------------------------------------------------------


@_create_required
def nuovo(request):
    tipo = (request.GET.get("tipo") or "").strip()
    valid_types = [t[0] for t in TIPOLOGIE]
    if tipo not in valid_types:
        tipo = ""

    error = None
    form_data = {}

    if request.method == "POST":
        tipo_post = (request.POST.get("Tipologia_scheda") or "").strip()
        if tipo_post not in valid_types:
            error = "Tipologia non valida."
            tipo = tipo_post
        else:
            name, email = _legacy_identity(request)
            fields = _build_fields_from_post(request.POST, request.user)
            cfg = _get_impostazioni()
            try:
                if _use_local(cfg):
                    _add_local_only_fields(fields, request.POST)
                    # Autore della segnalazione: base della visibilita' «propri / team».
                    fields["SegnalatoDaLegacyId"] = legacy_id(request)
                    created = _create_item_local(fields)
                    from .mail_scheda import dopo_creazione

                    dopo_creazione(created["id"])
                else:
                    created = _create_item(fields)
                sp_id = created["id"]
                log_action(request, "crea", "rilevazione_incidenti", f"Nuova rilevazione {tipo_post} id={sp_id}")
                messages.success(request, "Rilevazione salvata correttamente.")
                return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)
            except Exception as exc:
                logger.error("rilevazione_incidenti nuovo POST: %s", exc)
                error = f"Errore durante il salvataggio: {exc}"
                tipo = tipo_post
                form_data = dict(request.POST)

    name, _email = _legacy_identity(request)
    return render(request, "rilevazione_incidenti/pages/nuovo.html", {
        "tipo": tipo,
        "tipologie": TIPOLOGIE,
        "reparti": _get_reparti(),
        "cause_evento": _get_cause_evento(),
        "tipo_evento": normalize_tipo_evento(tipo),
        "planimetria_aree": _planimetria_area_options(),
        "planimetria_layouts": _planimetria_layout_options(),
        "persone_coinvolte_choices": PERSONE_COINVOLTE_CHOICES,
        "fornitori_hse": _fornitori_options(),
        "error": error,
        "form_data": form_data,
        "nome_utente": name,
    })


def _build_fields_from_post(post, user) -> dict:
    def b(key) -> bool:
        return post.get(key, "0") in ("1", "true", "on", "si", "sì")

    fields = {
        "Tipologia_scheda": post.get("Tipologia_scheda", ""),
        "Nominativo": post.get("Nominativo", ""),
        "Data_e_ora_rilevazione": post.get("Data_e_ora_rilevazione", ""),
        "Reparto": post.get("Reparto", ""),
        "Reparto_txt": post.get("Reparto", ""),
        "RepScelto": post.get("Reparto", ""),
        "Incidenti_causato_da_uso_macchina_x0020_": b("usa_macchina"),
        "Nome_x0020_macchina_x002F_attrezzatura_e_utilizzo": post.get("nome_macchina", ""),
        "Buono_x0020_stato_x0020_macchina_x002F_attrezzatura": b("buono_stato_macchina"),
        "Utilizzo_x0020_DPI_x0020_previsti": b("utilizzo_dpi"),
        "Descrizione_x0020_attivit_x00e0__x0020_che_x0020_venivano_x0020_svolte_x0020_durante_x0020_l_x0027_accaduto": post.get("descrizione_attivita", ""),
        "Descrizione_x0020_avvenimento": post.get("descrizione_avvenimento", ""),
        "Descrizione_x0020_avvenimento_x0020__x0022_Quasi_x0020_incidente_x0022_": post.get("descrizione_quasi_incidente", ""),
        "Prima_x0020_volta_x0020_quasi_x0020_incidente": b("prima_volta_quasi_incidente"),
        "Causa_x0020_che_x0020_ha_x0020_determinato_x0020_l_x0027_evento": post.get("causa_evento", ""),
        "Altre_x0020_cause": post.get("altre_cause", ""),
        "Persone_x0020_coinvolte": post.get("persone_coinvolte", ""),
        "Misure_x0020_tecniche_x002C__x0020_organizzative_x0020_o_x0020_procedurali_x0020_per_x0020_evitare_x0020_che_x0020_possa_x0020_riaccedere_x0020_questo_x0020_genere_x0020_di_x0020_evento": b("misure_tecniche"),
        "Quali_x0020_misure_x0020_adottare": post.get("quali_misure", ""),
        # 5WHY
        "x31__x0020_WHY": post.get("why_1", ""),
        "x32__x0020_WHY": post.get("why_2", ""),
        "x33__x0020_WHY": post.get("why_3", ""),
        "x34__x0020_WHY": post.get("why_4", ""),
        "x35__x0020_WHY": post.get("why_5", ""),
        "Partecipanti": post.get("partecipanti", ""),
        "Note_x0020_preposto": post.get("note_preposto", ""),
    }
    # Rimuovi campi vuoti per non sovrascrivere valori SP con string vuote inutili
    return {k: v for k, v in fields.items() if v != ""}


# ---------------------------------------------------------------------------
# View: dettaglio
# ---------------------------------------------------------------------------


@login_required
def dettaglio(request, sp_id):
    cfg = _get_impostazioni()
    item_fields = None
    error = None
    archiviata = None

    if not _use_local(cfg):
        try:
            item = _fetch_item(sp_id)
            item_fields = item.get("fields", {})
            item_fields["sp_id"] = sp_id
            item_fields["stato"] = _deriva_stato(item_fields)
            _enrich_event_fields(item_fields)
        except Exception as exc:
            logger.warning("rilevazione_incidenti dettaglio %s: %s", sp_id, exc)
            error = str(exc)
    else:
        try:
            item = _fetch_item_local(sp_id)
            archiviata = item.get("archiviata")
            if archiviata is not None and not _can_manage_rspp(request):
                # Eliminata: la vede solo chi puo' ripristinarla.
                raise RilevazioneIncidente.DoesNotExist("Rilevazione eliminata.")
            item_fields = item.get("fields", {})
            item_fields["sp_id"] = sp_id
            item_fields["stato"] = _deriva_stato(item_fields)
            _enrich_event_fields(item_fields)
        except Exception as exc:
            logger.warning("rilevazione_incidenti dettaglio locale %s: %s", sp_id, exc)
            error = str(exc)

    negata = _nega_se_non_visibile(request, item_fields)
    if negata is not None:
        return negata

    can_edit_preposto = _can_create(request) and (
        item_fields is None or item_fields.get("stato") == "APERTO"
    )
    if sistema_ruoli_attivo() and item_fields is not None:
        can_edit_preposto = can_edit_preposto and puo_fare(request, MODULO, "modificare", item_fields)
    can_edit_rspp = _can_manage_rspp(request)
    if archiviata is not None:
        can_edit_preposto = False

    # CAPA — Azioni correttive/preventive collegate a questo incidente.
    capa_items, capa_new_url = _capa_panel_context(request, sp_id, item_fields)

    # Storia e infografica come nel dettaglio del Diario del preposto.
    scheda_ctx = {}
    if item_fields is not None:
        from . import scheda

        locale = _use_local(cfg)
        try:
            items = _fetch_items_local() if locale else _fetch_items()
            for it in items:
                _enrich_event_fields(it.get("fields") or {})
            visibili = _visibili(request, items)
        except Exception as exc:
            logger.warning("rilevazione_incidenti dettaglio confronto reparto: %s", exc)
            visibili = []
        storyline = scheda.costruisci_storyline(item_fields, sp_id, locale=locale, capa_items=capa_items)
        scheda_ctx = {
            "storyline": storyline,
            "infografica": scheda.infografica(item_fields, sp_id, storyline, visibili),
            "descrizione": scheda.descrizione(item_fields),
            "data_rilevazione": scheda.data_ora(item_fields.get("Data_e_ora_rilevazione")),
            "data_rls": scheda.solo_data(item_fields.get("Data_approvazione_RLS")),
            "data_chiusura": scheda.solo_data(item_fields.get("Data_chiusura_RSPP")),
            "why": [{"n": i, "testo": str(item_fields.get(c) or "").strip()} for i, c in enumerate(scheda.CAMPI_WHY, 1)],
        }

    return render(request, "rilevazione_incidenti/pages/dettaglio.html", {
        **scheda_ctx,
        "f": item_fields,
        "sp_id": sp_id,
        "error": error,
        "can_edit_preposto": can_edit_preposto,
        "can_edit_rspp": can_edit_rspp,
        # «Rimanda la scheda» dal flusso: solo con i dati nel database del portale.
        "puo_rimandare_scheda": can_edit_rspp and _use_local(cfg) and item_fields is not None and archiviata is None,
        "ofi_id": sp_id if _use_local(cfg) and item_fields is not None and archiviata is None else "",
        "archiviata": archiviata,
        "b": _bool_field,
        "capa_items": capa_items,
        "capa_new_url": capa_new_url,
        "formazione_url": _richiesta_formazione_url(request, sp_id, item_fields, can_edit_rspp or can_edit_preposto),
    })


def _richiesta_formazione_url(request, sp_id, item_fields, puo: bool) -> str:
    """«Richiedi formazione» (14/12/2026): la nuova richiesta di competenze già compilata con il riferimento
    all'evento (persona = chi è indicato come segnalante, se in anagrafica). Vuoto senza dati o permesso."""
    if not puo or not item_fields:
        return ""
    from urllib.parse import urlencode

    from django.urls import reverse

    tipo = str(item_fields.get("Tipologia_scheda") or "evento").strip()
    motivo = (f"Formazione dopo la segnalazione di sicurezza #{sp_id} ({tipo}): "
              f"{request.build_absolute_uri(reverse('rilevazione_incidenti:dettaglio', kwargs={'sp_id': sp_id}))}")
    parametri = {"tipo": "competenza", "motivazione": motivo}
    persona = item_fields.get("SegnalatoDaLegacyId")
    if persona:
        parametri["persona"] = persona
    return f"{reverse('anagrafica:richiesta_nuova')}?{urlencode(parametri)}"


def _capa_panel_context(request, sp_id, item_fields):
    """Costruisce (azioni_collegate, url_nuova) per il pannello CAPA del detail.

    Il bottone "Nuova azione" appare solo a chi può gestire le CAPA; l'URL di
    creazione precompila origine (rilevazione_incidenti+sp_id), label, link al
    record e reparto, oltre al ritorno a questa pagina.
    """
    from urllib.parse import urlencode

    from django.urls import reverse

    from core.services import capa as capa_service

    capa_items = list(capa_service.azioni_collegate("rilevazione_incidenti", sp_id))
    capa_new_url = ""
    # Chi opera sull'incidente (preposti + RSPP/ASPP) può creare azioni correttive.
    if _can_create(request) or _can_manage_rspp(request):
        try:
            detail_path = reverse("rilevazione_incidenti:dettaglio", args=[sp_id])
        except Exception:
            detail_path = ""
        f = item_fields or {}
        label = " — ".join(
            p for p in [str(f.get("tipologia_scheda") or "Incidente").strip(), str(f.get("nominativo") or "").strip()] if p
        )
        capa_new_url = reverse("capa_create") + "?" + urlencode({
            "source": "rilevazione_incidenti",
            "pk": sp_id,
            "label": label[:255],
            "url": detail_path,
            "reparto": str(f.get("reparto") or "").strip(),
            "torna": detail_path,
        })
    return capa_items, capa_new_url


# ---------------------------------------------------------------------------
# View: modifica
# ---------------------------------------------------------------------------


@login_required
def modifica(request, sp_id):
    cfg = _get_impostazioni()
    use_local = _use_local(cfg)

    can_preposto = _can_create(request)
    can_rspp = _can_manage_rspp(request)

    if not can_preposto and not can_rspp:
        return render(request, "core/pages/forbidden.html", status=403)

    item_fields = {}
    error = None
    try:
        if use_local:
            item = _fetch_item_local(sp_id)
        else:
            item = _fetch_item(sp_id)
        item_fields = item.get("fields", {})
        item_fields["stato"] = _deriva_stato(item_fields)
        _enrich_event_fields(item_fields)
    except Exception as exc:
        logger.error("rilevazione_incidenti modifica GET %s: %s", sp_id, exc)
        error = str(exc)

    if sistema_ruoli_attivo():
        if not can_rspp:
            # Il preposto modifica solo cio' che il suo ruolo gli fa vedere e modificare.
            negata = _nega_se_non_visibile(request, item_fields, "modificare")
            if negata is not None:
                return negata
        elif not puo_fare(request, MODULO, "gestire", item_fields):
            return risposta_negata(request, pagina="Segnalazione incidenti")

    # Verifica che preposto possa ancora modificare
    if can_preposto and not can_rspp and item_fields.get("stato") != "APERTO":
        messages.warning(request, "La scheda è già approvata o chiusa: non modificabile.")
        return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)

    if request.method == "POST":
        fields_to_update = {}
        if can_preposto and item_fields.get("stato") == "APERTO":
            fields_to_update.update(_build_fields_from_post(request.POST, request.user))
            if use_local:
                _add_local_only_fields(fields_to_update, request.POST)
        if can_rspp:
            def b(key): return request.POST.get(key, "0") in ("1", "true", "on", "si", "sì")
            approvazione = request.POST.get("Approvazione_RLS", "")
            if approvazione:
                fields_to_update["Approvazione_RLS"] = approvazione
            data_approv = request.POST.get("Data_approvazione_RLS", "")
            if data_approv:
                fields_to_update["Data_approvazione_RLS"] = data_approv
            note_rspp = request.POST.get("note_rspp_aspp", "")
            if note_rspp:
                fields_to_update["Note_RSPP_x0020__x002F__x0020_ASPP"] = note_rspp
            chiusura = b("chiusura_rspp")
            fields_to_update["Chiusura_RSPP"] = chiusura
            if chiusura:
                data_chiusura = request.POST.get("data_chiusura_rspp", "")
                if data_chiusura:
                    fields_to_update["Data_chiusura_RSPP"] = data_chiusura

        if fields_to_update:
            try:
                if use_local:
                    _update_item_local(sp_id, fields_to_update)
                else:
                    _update_item(sp_id, fields_to_update)
                log_action(request, "modifica", "rilevazione_incidenti", f"Modifica rilevazione id={sp_id}")
                messages.success(request, "Modifiche salvate.")
                return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)
            except Exception as exc:
                logger.error("rilevazione_incidenti modifica POST %s: %s", sp_id, exc)
                error = f"Errore: {exc}"
        else:
            messages.info(request, "Nessuna modifica da salvare.")
            return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)

    return render(request, "rilevazione_incidenti/pages/modifica.html", {
        "f": item_fields,
        "sp_id": sp_id,
        "error": error,
        "can_preposto": can_preposto,
        "can_rspp": can_rspp,
        "tipologie": TIPOLOGIE,
        "reparti": _get_reparti(),
        "cause_evento": _get_cause_evento(),
        "tipi_evento": TIPI_EVENTO_NORMALIZZATI,
        "planimetria_aree": _planimetria_area_options(),
        "planimetria_layouts": _planimetria_layout_options(),
        "persone_coinvolte_choices": PERSONE_COINVOLTE_CHOICES,
        "fornitori_hse": _fornitori_options(),
        "approvazione_rls_choices": APPROVAZIONE_RLS_CHOICES,
    })


# ---------------------------------------------------------------------------
# View: elimina
# ---------------------------------------------------------------------------


@login_required
@require_POST
def elimina(request, sp_id):
    """Elimina = archivia con motivo obbligatorio: la segnalazione resta, fuori da elenchi e indici.

    Prima la riga veniva cancellata e restava solo l'identificativo nel registro azioni (audit G3).
    Con la sorgente SharePoint l'elemento si cancella ancora dalla lista, ma il motivo resta nel registro.
    """
    if sistema_ruoli_attivo():
        try:
            fields = _fetch_item_local(sp_id)["fields"] if _use_local(_get_impostazioni()) else {}
        except Exception:
            fields = {}
        if not puo_fare(request, MODULO, "cancellare", fields):
            return risposta_negata(request, pagina="Segnalazione incidenti")
    elif not _can_manage_rspp(request):
        return render(request, "core/pages/forbidden.html", status=403)
    motivo = (request.POST.get("motivo") or "").strip()
    if len(motivo) < 5:
        messages.error(request, "Per eliminare la rilevazione scrivi il motivo (almeno 5 caratteri).")
        return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)
    cfg = _get_impostazioni()
    try:
        if _use_local(cfg):
            if _archivia_item_local(sp_id, utente=request.user, motivo=motivo):
                log_action(request, "archivia", "rilevazione_incidenti", {"id": sp_id, "motivo": motivo[:500]})
                messages.success(request, "Rilevazione eliminata: chi gestisce il modulo può ripristinarla da «Eliminate».")
            else:
                messages.info(request, "La rilevazione era già eliminata.")
        else:
            _delete_item(sp_id)
            log_action(request, "elimina", "rilevazione_incidenti", {"id": sp_id, "motivo": motivo[:500], "sorgente": "sharepoint"})
            messages.success(request, "Rilevazione eliminata dalla lista SharePoint.")
    except Exception as exc:
        logger.error("rilevazione_incidenti elimina %s: %s", sp_id, exc)
        messages.error(request, f"Errore: {exc}")
    return redirect("rilevazione_incidenti:lista")


@login_required
@require_POST
def ripristina(request, sp_id):
    """Riporta nel registro una segnalazione eliminata (solo RSPP/ASPP o chi gestisce il modulo)."""
    if not _can_manage_rspp(request):
        return render(request, "core/pages/forbidden.html", status=403)
    if not str(sp_id).isdigit():
        messages.error(request, "Si ripristinano solo le segnalazioni salvate nel portale.")
        return redirect("rilevazione_incidenti:lista")
    n = RilevazioneIncidente.tutte.filter(pk=int(sp_id), archiviata_il__isnull=False).update(
        archiviata_il=None, archiviata_da=None, motivo_archiviazione="",
    )
    if n:
        log_action(request, "ripristina", "rilevazione_incidenti", {"id": sp_id})
        messages.success(request, "Rilevazione ripristinata.")
    return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)


@login_required
@require_POST
def rimanda_scheda(request, sp_id):
    """Rimanda la scheda completa dal flusso «Segnalazione di sicurezza - scheda completa»."""
    if not _can_manage_rspp(request):
        return render(request, "core/pages/forbidden.html", status=403)
    locale = _use_local(_get_impostazioni()) and str(sp_id).isdigit()
    if not locale or not RilevazioneIncidente.objects.filter(pk=int(sp_id)).exists():
        messages.error(request, "La scheda si rimanda solo per le segnalazioni salvate nel portale.")
        return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)
    from automazioni.ripeti import rimanda_evento_modulo

    from .mail_scheda import destinatari_automatici, invia_alla_creazione

    riuscito, messaggio = rimanda_evento_modulo("sicurezza_scheda_segnalazione", invia_alla_creazione,
                                                destinatari_automatici, int(sp_id))
    (messages.success if riuscito else messages.error)(request, messaggio)
    if riuscito:
        log_action(request, "rimanda_scheda", "rilevazione_incidenti", f"Scheda rimandata rilevazione id={sp_id}")
    return redirect("rilevazione_incidenti:dettaglio", sp_id=sp_id)


# ---------------------------------------------------------------------------
# View: statistiche
# ---------------------------------------------------------------------------


@login_required
def statistiche(request):
    cfg = _get_impostazioni()
    items = []
    error = None

    if not _use_local(cfg):
        try:
            raw = _fetch_items()
            for item in raw:
                f = item.get("fields", {})
                f["stato"] = _deriva_stato(f)
                _enrich_event_fields(f)
                items.append(f)
        except Exception as exc:
            logger.warning("rilevazione_incidenti statistiche: %s", exc)
            error = str(exc)
    else:
        try:
            raw = _fetch_items_local()
            for item in raw:
                f = item.get("fields", {})
                f["stato"] = _deriva_stato(f)
                _enrich_event_fields(f)
                items.append(f)
        except Exception as exc:
            logger.warning("rilevazione_incidenti statistiche locale: %s", exc)
            error = str(exc)

    items = _visibili(request, items)

    # Aggregazioni
    totale = len(items)
    # Stessa normalizzazione del filtro ?tipo= della lista, dove portano le tessere.
    per_tipologia = Counter((f.get("Tipologia_scheda") or "").strip() or "N/D" for f in items)
    per_tipo_evento = Counter(normalize_tipo_evento(f.get("Tipo_evento") or f.get("Tipologia_scheda")) for f in items)
    per_reparto = Counter(f.get("Reparto", f.get("Reparto_txt", "N/D")) or "N/D" for f in items)
    per_stato = Counter(f["stato"] for f in items)

    # Trend mensile ultimi 12 mesi
    mesi_labels = []
    mesi_values = []
    mesi_counter: dict[str, int] = defaultdict(int)
    for f in items:
        raw_date = f.get("Data_e_ora_rilevazione") or f.get("Created", "")
        if raw_date:
            try:
                dt = datetime.fromisoformat(raw_date[:10])
                key = dt.strftime("%Y-%m")
                mesi_counter[key] += 1
            except Exception:
                pass

    if mesi_counter:
        sorted_keys = sorted(mesi_counter.keys())[-12:]
        for k in sorted_keys:
            y, m = k.split("-")
            mesi_labels.append(f"{int(m):02d}/{y[2:]}")
            mesi_values.append(mesi_counter[k])

    max_val = max(mesi_values) if mesi_values else 1
    trend_pairs = [
        (mesi_labels[i], mesi_values[i], max(4, int(mesi_values[i] / max_val * 100)))
        for i in range(len(mesi_labels))
    ]

    # Valutazione media
    voti = [f.get("Valutazione_x0020__x00280_2D5_x0029_") or f.get("OData__x0052_ating") for f in items]
    voti_num = [float(v) for v in voti if v is not None]
    valutazione_media = round(sum(voti_num) / len(voti_num), 1) if voti_num else None

    reparto_top = sorted(per_reparto.items(), key=lambda x: x[1], reverse=True)[:10]

    # Distribuzione cause evento
    per_causa = Counter(
        (f.get("Causa_x0020_che_x0020_ha_x0020_determinato_x0020_l_x0027_evento") or "Non specificata").strip()
        for f in items
    )
    cause_top = sorted(per_causa.items(), key=lambda x: x[1], reverse=True)[:8]

    # Anni attivi
    anni = sorted({
        datetime.fromisoformat(f.get("Data_e_ora_rilevazione", "")[:10]).year
        for f in items
        if f.get("Data_e_ora_rilevazione")
        and len(f.get("Data_e_ora_rilevazione", "")) >= 10
        and _safe_year(f.get("Data_e_ora_rilevazione", ""))
    })

    # Dati JSON per Chart.js
    n_uc = per_tipologia.get("Unsafe Condition", 0)
    n_ua = per_tipologia.get("Unsafe Act", 0)
    n_nm = per_tipologia.get("Near Miss", 0)
    n_ac = per_tipologia.get("Accident", 0)
    safety_kpis = get_safety_kpis()
    n_ap = per_stato.get("APERTO", 0)
    n_appr = per_stato.get("APPROVATO", 0)
    n_ch = per_stato.get("CHIUSO", 0)

    def _safe_json(obj):
        # SEC: JSON sicuro in contesto <script>. Le label (es. Reparto) possono
        # contenere input utente non validato: neutralizza la sequenza </script>
        # e i separatori di riga JS, evitando lo stored XSS (questi blocchi sono
        # resi nel template con |safe).
        s = json.dumps(obj)
        # Neutralizza la sequenza </script> (vettore XSS in contesto <script>).
        return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

    chart_tipologie = _safe_json({
        "labels": ["Unsafe Condition", "Unsafe Act", "Near Miss", "Accident"],
        "data": [n_uc, n_ua, n_nm, n_ac],
        "colors": ["#16a34a", "#0369a1", "#ea580c", "#dc2626"],
        "bg": ["#dcfce7", "#e0f2fe", "#fff7ed", "#fee2e2"],
    })
    chart_stati = _safe_json({
        "labels": ["Aperti", "Approvati", "Chiusi"],
        "data": [n_ap, n_appr, n_ch],
        "colors": ["#eab308", "#22c55e", "#15803d"],
    })
    chart_trend = _safe_json({
        "labels": mesi_labels,
        "data": mesi_values,
    })
    chart_reparti = _safe_json({
        "labels": [r[0] for r in reparto_top],
        "data": [r[1] for r in reparto_top],
    })
    chart_cause = _safe_json({
        "labels": [c[0] for c in cause_top],
        "data": [c[1] for c in cause_top],
    })

    return render(request, "rilevazione_incidenti/pages/statistiche.html", {
        "totale": totale,
        "n_unsafe_condition": n_uc,
        "n_unsafe_act": n_ua,
        "n_near_miss": n_nm,
        "n_accident": n_ac,
        "n_eventi_unsafe_condition": per_tipo_evento.get(TipoEventoSicurezza.UNSAFE_CONDITION, 0),
        "n_eventi_near_miss": per_tipo_evento.get(TipoEventoSicurezza.NEAR_MISS, 0),
        "n_eventi_incidente": per_tipo_evento.get(TipoEventoSicurezza.INCIDENTE, 0),
        "safety_kpis": safety_kpis,
        "n_aperto": n_ap,
        "n_approvato": n_appr,
        "n_chiuso": n_ch,
        "reparto_top": reparto_top,
        "cause_top": cause_top,
        "trend_pairs": trend_pairs,
        "valutazione_media": valutazione_media,
        "anni_attivi": len(anni),
        "chart_tipologie": chart_tipologie,
        "chart_stati": chart_stati,
        "chart_trend": chart_trend,
        "chart_reparti": chart_reparti,
        "chart_cause": chart_cause,
        "error": error,
    })


# ---------------------------------------------------------------------------
# View: heatmap planimetria
# ---------------------------------------------------------------------------


@login_required
def heatmap(request):
    try:
        from assets.models import PlantLayout
    except Exception as exc:
        return render(request, "rilevazione_incidenti/pages/heatmap.html", {
            "error": str(exc),
            "layouts": [],
            "layout": None,
            "points": [],
        })

    layout_id = (request.GET.get("layout") or "").strip()
    from assets.services.planimetria_livelli import piante_autonome
    from assets.services.planimetria_unica import pianta_principale

    layouts = piante_autonome(PlantLayout.objects.filter(is_active=True)).order_by("category", "name")
    layout = None
    if layout_id:
        try:
            layout = layouts.get(pk=int(layout_id))
        except (PlantLayout.DoesNotExist, ValueError):
            layout = None
    if layout is None:
        layout = pianta_principale() or layouts.first()

    points: list[dict] = []
    fonti = Counter()
    if layout:
        rilevazioni = RilevazioneIncidente.objects.all()
        if sistema_ruoli_attivo():
            ammessi = utenti_visibili(request, MODULO, "vedere")
            if ammessi is not None:
                rilevazioni = rilevazioni.filter(segnalato_da_legacy_id__in=list(ammessi))
        points, fonti = heatmap_points(layout, rilevazioni)

    return render(request, "rilevazione_incidenti/pages/heatmap.html", {
        "layouts": layouts,
        "layout": layout,
        "points": points,
        "fonti": fonti,
        "error": None,
    })


# Da dove prende la posizione ogni rilevazione, in ordine di precisione.
HEATMAP_FONTI = {
    "punto": "punto indicato sulla pianta",
    "macchina": "posizione della macchina coinvolta",
    "area": "riquadro del reparto o dell'area",
    "reparto": "zona delle macchine del reparto",
}


def heatmap_points(layout, rilevazioni) -> tuple[list[dict], Counter]:
    """Rilevazioni → punti sulla pianta, raggruppati su una griglia del 2%.

    La posizione si prende dalla fonte più precisa disponibile: punto cliccato nel
    modulo, macchina coinvolta (marker in planimetria), area scelta, riquadro del
    reparto, baricentro delle macchine collocate dello stesso reparto. Le rilevazioni
    di altre piante o senza alcun indizio restano fuori (contate in «fuori»)."""
    from assets.models import PlantLayoutArea, PlantLayoutMarker
    from assets.services.planimetria_livelli import livelli_della_base, marker_con_livelli

    def norm(value) -> str:
        return str(value or "").strip().casefold()

    areas = list(PlantLayoutArea.objects.filter(layout=layout))
    # punto dentro la forma: per un reparto a «L» il centro del riquadro può cadere fuori
    area_center = {a.id: a.punto_interno() for a in areas}
    area_by_reparto: dict[str, tuple[float, float]] = {}
    for a in areas:
        for key in (norm(a.reparto_code), norm(a.name)):
            if key:
                area_by_reparto.setdefault(key, area_center[a.id])
    marker_pos: dict[int, tuple[float, float]] = {}
    reparto_pts: dict[str, list[tuple[float, float]]] = defaultdict(list)
    livelli = {x.pk: x for x in livelli_della_base(layout)}
    for m, px, py in marker_con_livelli(layout, PlantLayoutMarker.objects.select_related("asset")):
        pos = (px, py)
        marker_pos[m.asset_id] = pos
        if norm(m.asset.reparto):
            reparto_pts[norm(m.asset.reparto)].append(pos)
    reparto_center = {
        k: (sum(p[0] for p in v) / len(v), sum(p[1] for p in v) / len(v)) for k, v in reparto_pts.items()
    }

    fonti: Counter = Counter()
    buckets: dict[tuple[int, int], dict] = {}
    for r in rilevazioni.only(
        "id", "planimetria_layout_id", "planimetria_x", "planimetria_y", "asset_id", "planimetria_area_id", "reparto", "tipo_evento",
    ):
        pos, fonte = None, ""
        if r.planimetria_layout_id == layout.id and r.planimetria_x is not None and r.planimetria_y is not None:
            pos, fonte = (float(r.planimetria_x), float(r.planimetria_y)), "punto"
        elif r.planimetria_layout_id in livelli and r.planimetria_x is not None and r.planimetria_y is not None:
            pos, fonte = livelli[r.planimetria_layout_id].su_base(r.planimetria_x, r.planimetria_y), "punto"
        elif r.planimetria_layout_id:
            pos = None  # punto indicato su un'altra pianta: non va spostato qui
        elif r.asset_id and r.asset_id in marker_pos:
            pos, fonte = marker_pos[r.asset_id], "macchina"
        elif r.planimetria_area_id and r.planimetria_area_id in area_center:
            pos, fonte = area_center[r.planimetria_area_id], "area"
        elif norm(r.reparto) in area_by_reparto:
            pos, fonte = area_by_reparto[norm(r.reparto)], "area"
        elif norm(r.reparto) in reparto_center:
            pos, fonte = reparto_center[norm(r.reparto)], "reparto"
        if pos is None:
            fonti["fuori"] += 1
            continue
        fonti[fonte] += 1
        key = (round(pos[0] / 2), round(pos[1] / 2))
        b = buckets.setdefault(key, {"x": 0.0, "y": 0.0, "count": 0, "reparti": Counter(), "tipi": Counter()})
        b["x"] += pos[0]
        b["y"] += pos[1]
        b["count"] += 1
        if r.reparto:
            b["reparti"][r.reparto.strip()] += 1
        b["tipi"][r.get_tipo_evento_display() if r.tipo_evento else "Non classificata"] += 1

    max_count = max((b["count"] for b in buckets.values()), default=1)
    points = []
    for b in sorted(buckets.values(), key=lambda b: -b["count"]):
        x, y = b["x"] / b["count"], b["y"] / b["count"]
        points.append({
            "count": b["count"],
            "x": round(x, 2),
            "y": round(y, 2),
            "label_y": round(max(3, y - 2), 2),
            "radius": 3 + round((b["count"] / max_count) * 7, 1),
            "titolo": ", ".join(f"{k} ({v})" for k, v in b["reparti"].most_common(3)) or "Senza reparto",
            "tipi": ", ".join(f"{k} {v}" for k, v in b["tipi"].most_common()),
        })
    return points, fonti


# ---------------------------------------------------------------------------
# View: impostazioni
# ---------------------------------------------------------------------------


@login_required
def impostazioni(request):
    if not _can_manage_settings(request):
        return render(request, "core/pages/forbidden.html", status=403)

    cfg = _get_impostazioni()
    error = None
    active_tab = request.GET.get("tab", "sharepoint")

    if request.method == "POST":
        branding_response = handle_module_branding_post(
            request,
            module_key="rilevazione_incidenti",
            redirect_to=request.get_full_path() or f"{request.path}?tab={active_tab}",
            audit_module="rilevazione_incidenti",
            fallback_label="Rilevazione Incidenti",
        )
        if branding_response is not None:
            return branding_response
        tab = request.POST.get("_tab", "sharepoint")
        if tab == "sharepoint":
            cfg.sharepoint_site_id = request.POST.get("sharepoint_site_id", "").strip()
            cfg.sharepoint_list_id = request.POST.get("sharepoint_list_id", "").strip()
        elif tab == "permessi":
            raw_preposti = request.POST.get("acl_preposti", "").strip()
            raw_rspp = request.POST.get("acl_rspp", "").strip()
            cfg.acl_preposti = [v.strip() for v in raw_preposti.splitlines() if v.strip()]
            cfg.acl_rspp = [v.strip() for v in raw_rspp.splitlines() if v.strip()]
        elif tab == "liste":
            raw_reparti = request.POST.get("reparti_custom", "").strip()
            raw_cause = request.POST.get("cause_evento_custom", "").strip()
            cfg.reparti_custom = [v.strip() for v in raw_reparti.splitlines() if v.strip()]
            cfg.cause_evento_custom = [v.strip() for v in raw_cause.splitlines() if v.strip()]
        try:
            cfg.save()
            messages.success(request, "Impostazioni salvate.")
            return redirect(f"{request.path}?tab={tab}")
        except Exception as exc:
            error = str(exc)
    n_record_db = RilevazioneIncidente.objects.count()
    storage_mode = "locale" if _use_local(cfg) else "sharepoint"

    return render(request, "rilevazione_incidenti/pages/impostazioni.html", {
        "cfg": cfg,
        "error": error,
        "active_tab": active_tab,
        "acl_preposti_text": "\n".join(cfg.acl_preposti or []),
        "acl_rspp_text": "\n".join(cfg.acl_rspp or []),
        "reparti_custom_text": "\n".join(cfg.reparti_custom or []),
        "cause_evento_custom_text": "\n".join(cfg.cause_evento_custom or []),
        "reparti_default": REPARTI,
        "cause_evento_default": CAUSE_EVENTO,
        "n_record_db": n_record_db,
        "storage_mode": storage_mode,
        **get_module_branding_context("rilevazione_incidenti", fallback_label="Rilevazione Incidenti"),
    })


# ---------------------------------------------------------------------------
# View: export CSV
# ---------------------------------------------------------------------------


@login_required
def export_csv(request):
    from django.http import HttpResponse

    if sistema_ruoli_attivo():
        if not puo_fare(request, MODULO, "esportare"):
            return risposta_negata(request, pagina="Segnalazione incidenti")
    elif not _can_manage_rspp(request):
        return render(request, "core/pages/forbidden.html", status=403)

    cfg = _get_impostazioni()
    items = []
    try:
        if _use_local(cfg):
            raw = _fetch_items_local()
        else:
            raw = _fetch_items()
        for item in raw:
            f = item.get("fields", {})
            f["sp_id"] = item["id"]
            f["stato"] = _deriva_stato(f)
            _enrich_event_fields(f)
            items.append(f)
    except Exception as exc:
        messages.error(request, f"Errore durante l'export: {exc}")
        return redirect("rilevazione_incidenti:lista")

    if sistema_ruoli_attivo():
        ammessi = utenti_visibili(request, MODULO, "esportare")
        if ammessi is not None:
            items = [f for f in items if _autore(f) in ammessi]
    log_action(request, "export_csv", MODULO, {"righe": len(items)})

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="rilevazioni_sicurezza.csv"'
    response.write("\ufeff")  # BOM per Excel

    writer = safe_csv_writer(response)
    writer.writerow([
        "ID", "Stato", "Tipologia", "Nominativo", "Reparto", "Data segnalazione",
        "Causa evento", "Persone coinvolte", "Utilizzo DPI", "Usa macchina",
        "Nome macchina", "Approvazione RLS", "Data approvazione", "Chiusura RSPP",
        "Data chiusura", "Note preposto", "Note RSPP/ASPP",
        "1 WHY", "2 WHY", "3 WHY", "4 WHY", "5 WHY",
    ])
    for f in items:
        writer.writerow([
            f.get("sp_id", ""),
            f.get("stato", ""),
            f.get("Tipologia_scheda", ""),
            f.get("Nominativo", ""),
            f.get("Reparto") or f.get("Reparto_txt", ""),
            (f.get("Data_e_ora_rilevazione") or "")[:16],
            f.get("Causa_x0020_che_x0020_ha_x0020_determinato_x0020_l_x0027_evento", ""),
            f.get("Persone_x0020_coinvolte", ""),
            "Sì" if f.get("Utilizzo_x0020_DPI_x0020_previsti") else "No",
            "Sì" if f.get("Incidenti_causato_da_uso_macchina_x0020_") else "No",
            f.get("Nome_x0020_macchina_x002F_attrezzatura_e_utilizzo", ""),
            f.get("Approvazione_RLS", ""),
            (f.get("Data_approvazione_RLS") or "")[:10],
            "Sì" if f.get("Chiusura_RSPP") else "No",
            (f.get("Data_chiusura_RSPP") or "")[:10],
            f.get("Note_x0020_preposto", ""),
            f.get("Note_RSPP_x0020__x002F__x0020_ASPP", ""),
            f.get("x31__x0020_WHY", ""),
            f.get("x32__x0020_WHY", ""),
            f.get("x33__x0020_WHY", ""),
            f.get("x34__x0020_WHY", ""),
            f.get("x35__x0020_WHY", ""),
        ])

    log_action(request, "export", "rilevazione_incidenti", f"Export CSV {len(items)} rilevazioni")
    return response


# ---------------------------------------------------------------------------
# View: export PDF singola rilevazione
# ---------------------------------------------------------------------------


@login_required
def export_pdf(request, sp_id):
    from django.http import Http404, HttpResponse
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

    from core.pdf import (
        PdfTheme, build_styles, header_footer_callback,
        make_document, section_heading,
    )

    # SEC-PREPROD-02 (H1): l'export PDF contiene PII e dati sicurezza della
    # singola rilevazione. Consentito solo a gestori sicurezza (preposti/RSPP)
    # o amministratori; mai a chi ha solo accesso generico al modulo.
    if sistema_ruoli_attivo():
        if not puo_fare(request, MODULO, "esportare"):
            return risposta_negata(request, pagina="Segnalazione incidenti")
    elif not (
        getattr(request.user, "is_superuser", False)
        or _can_manage_rspp(request)
        or _can_create(request)
    ):
        return render(request, "core/pages/forbidden.html", status=403)

    cfg = _get_impostazioni()
    item_fields = None
    try:
        if _use_local(cfg):
            item = _fetch_item_local(sp_id)
        else:
            item = _fetch_item(sp_id)
        item_fields = item.get("fields", {})
        item_fields["stato"] = _deriva_stato(item_fields)
        _enrich_event_fields(item_fields)
    except Exception as exc:
        # Rilevazione inesistente o non recuperabile: 404 reale (in passato
        # veniva restituito il template "forbidden" con status 404 incoerente).
        logger.warning("rilevazione_incidenti export_pdf %s: %s", sp_id, exc)
        raise Http404("Rilevazione non trovata.")

    negata = _nega_se_non_visibile(request, item_fields, "esportare")
    if negata is not None:
        return negata

    f = item_fields
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="rilevazione_{sp_id}.pdf"'

    theme = PdfTheme.from_branding()
    doc = make_document(response, title=f"Rilevazione {sp_id}")

    styles = build_styles(theme)
    PRIMARY = theme.c_primary()
    PRIMARY_LIGHT = colors.HexColor(theme.accent_light)
    GREY_BG = theme.c_row_alt()
    BORDER = theme.c_border()

    style_label = styles["label"]
    style_value = styles["value"]
    style_body = styles["body"]

    def val(key, default="—"):
        v = f.get(key) or ""
        return str(v).strip() or default

    def bool_val(key):
        return "Sì" if _bool_field(f, key) else "No"

    TIPO = val("Tipologia_scheda")
    STATO = {"CHIUSO": "Chiuso RSPP/ASPP", "APPROVATO": "Approvato RLS"}.get(f.get("stato", ""), "Aperto Preposto")

    story = []

    # Titolo/stato (prima nel banner del corpo) ora nell'header del template.
    pdf_title = "RILEVAZIONE SICUREZZA" + (f" — {TIPO}" if TIPO and TIPO != "—" else "")
    pdf_subtitle = f"ID: {sp_id}  |  Stato: {STATO}"

    # --- Sezione 1: Dati evento ---
    story.extend(section_heading("1. Dati dell'evento", theme, styles))

    row1 = [
        [Paragraph("Nominativo", style_label), Paragraph(val("Nominativo"), style_value)],
        [Paragraph("Data e ora rilevazione", style_label), Paragraph(val("Data_e_ora_rilevazione")[:16], style_value)],
    ]
    row2 = [
        [Paragraph("Reparto", style_label), Paragraph(val("Reparto") if f.get("Reparto") else val("Reparto_txt"), style_value)],
        [Paragraph("Persone coinvolte", style_label), Paragraph(val("Persone_x0020_coinvolte"), style_value)],
    ]
    row3 = [
        [Paragraph("Causa evento", style_label), Paragraph(val("Causa_x0020_che_x0020_ha_x0020_determinato_x0020_l_x0027_evento"), style_value)],
        [Paragraph("Utilizzo DPI previsti", style_label), Paragraph(bool_val("Utilizzo_x0020_DPI_x0020_previsti"), style_value)],
    ]
    row4 = [
        [Paragraph("Causato da macchina", style_label), Paragraph(bool_val("Incidenti_causato_da_uso_macchina_x0020_"), style_value)],
        [Paragraph("Nome macchina/attrezzatura", style_label), Paragraph(val("Nome_x0020_macchina_x002F_attrezzatura_e_utilizzo"), style_value)],
    ]
    row5 = [
        [Paragraph("Misure tecniche previste", style_label), Paragraph(bool_val("Misure_x0020_tecniche_x002C__x0020_organizzative_x0020_o_x0020_procedurali_x0020_per_x0020_evitare_x0020_che_x0020_possa_x0020_riaccedere_x0020_questo_x0020_genere_x0020_di_x0020_evento"), style_value)],
        [Paragraph("Prima volta quasi incidente", style_label), Paragraph(bool_val("Prima_x0020_volta_x0020_quasi_x0020_incidente"), style_value)],
    ]

    half = doc.width / 2 - 4 * mm
    for row_data in [row1, row2, row3, row4, row5]:
        t = Table(
            [[Table([row_data[0]], colWidths=[half]), Table([row_data[1]], colWidths=[half])]],
            colWidths=[half + 4 * mm, half + 4 * mm],
        )
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(t)

    # Testi lunghi
    for lbl, key in [
        ("Descrizione attività durante l'accaduto", "Descrizione_x0020_attivit_x00e0__x0020_che_x0020_venivano_x0020_svolte_x0020_durante_x0020_l_x0027_accaduto"),
        ("Descrizione avvenimento", "Descrizione_x0020_avvenimento"),
        ("Altre cause", "Altre_x0020_cause"),
        ("Quali misure adottare", "Quali_x0020_misure_x0020_adottare"),
    ]:
        v = (f.get(key) or "").strip()
        if v:
            story.append(Paragraph(lbl, style_label))
            bg_table = Table(
                [[Paragraph(v, style_body)]],
                colWidths=[doc.width],
            )
            bg_table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), GREY_BG),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("ROUNDEDCORNERS", (0, 0), (-1, -1), [4, 4, 4, 4]),
            ]))
            story.append(bg_table)
            story.append(Spacer(1, 3 * mm))

    # --- Sezione 2: 5WHY ---
    story.append(Spacer(1, 4 * mm))
    story.extend(section_heading("2. Modello 5WHY", theme, styles))

    if f.get("Partecipanti"):
        story.append(Paragraph("Partecipanti", style_label))
        story.append(Paragraph(val("Partecipanti"), style_value))

    why_keys = [
        ("x31__x0020_WHY", "1° WHY"),
        ("x32__x0020_WHY", "2° WHY"),
        ("x33__x0020_WHY", "3° WHY"),
        ("x34__x0020_WHY", "4° WHY"),
        ("x35__x0020_WHY", "5° WHY"),
    ]
    why_label_style = ParagraphStyle(
        "wl", parent=style_body, fontName="Helvetica-Bold", textColor=PRIMARY,
    )
    why_data = []
    for key, lbl in why_keys:
        why_data.append([
            Paragraph(lbl, why_label_style),
            Paragraph((f.get(key) or "—"), style_body),
        ])
    why_table = Table(why_data, colWidths=[20 * mm, doc.width - 20 * mm])
    why_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), GREY_BG),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [GREY_BG, colors.white]),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
    ]))
    story.append(why_table)

    if f.get("Note_x0020_preposto"):
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("Note preposto", style_label))
        story.append(Paragraph(val("Note_x0020_preposto"), style_body))

    # --- Sezione 3: Approvazione / Chiusura ---
    has_approv = bool(f.get("Approvazione_RLS") or f.get("Chiusura_RSPP") or f.get("Note_RSPP_x0020__x002F__x0020_ASPP"))
    if has_approv:
        story.append(Spacer(1, 4 * mm))
        story.extend(section_heading("3. Approvazione & Chiusura", theme, styles))
        approv_data = [
            [Paragraph("Approvazione RLS", style_label), Paragraph(val("Approvazione_RLS"), style_value)],
            [Paragraph("Data approvazione RLS", style_label), Paragraph((val("Data_approvazione_RLS") or "")[:10] or "—", style_value)],
            [Paragraph("Note RSPP/ASPP", style_label), Paragraph(val("Note_RSPP_x0020__x002F__x0020_ASPP"), style_value)],
            [Paragraph("Chiusura RSPP", style_label), Paragraph("Sì" if f.get("Chiusura_RSPP") else "No", style_value)],
            [Paragraph("Data chiusura RSPP", style_label), Paragraph((val("Data_chiusura_RSPP") or "")[:10] or "—", style_value)],
        ]
        approv_table = Table(approv_data, colWidths=[50 * mm, doc.width - 50 * mm])
        approv_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), PRIMARY_LIGHT),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
        ]))
        story.append(approv_table)

    draw = header_footer_callback(theme, title=pdf_title, subtitle=pdf_subtitle)
    doc.build(story, onFirstPage=draw, onLaterPages=draw)
    log_action(request, "export_pdf", "rilevazione_incidenti", f"Export PDF rilevazione id={sp_id}")
    return response
