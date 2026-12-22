from __future__ import annotations

import csv
import io
import json
import logging
import mimetypes
from io import BytesIO
from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import BooleanField, Q, Case, When, Value, IntegerField, Count, OuterRef, Subquery
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_naive, make_aware, now as tz_now
from django.views.decorators.http import require_POST
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from core.pdf import PdfTheme, draw_canvas_footer, draw_canvas_header

from core.acl_v2 import request_has_permission_code
from core.legacy_utils import get_legacy_user, is_legacy_admin
from core.audit import log_action
from core.permessi import decisione, puo_fare, sistema_ruoli_attivo, utenti_visibili

from .models import (
    CategoriaTicket,
    EsitoIntervento,
    PrioritaTicket,
    StatoTicket,
    Ticket,
    TicketAllegato,
    TicketCommento,
    TicketImpostazioni,
    TicketIntervento,
    TicketStatoLog,
    TipoFermo,
    TipoTicket,
    get_categorie,
)
from core import naming
from core.upload_limits import DOCUMENT_MAX_BYTES
from core.upload_mime import VIDEO_MP4_MIMES

from .registro_permessi import MODULO_PER_TIPO
from .services import avvisi as avvisi_ticket
from .services.accesso import utente_puo_gestire_ticket
from .services.lavorazione import chiudi_con_intervento, prendi_in_carico
from .services.stato import STATI_APERTI, cambia_stato_ticket, stato_di_chiusura
from .services import vista as vista_ticket

logger = logging.getLogger(__name__)


def _stato_chiusura(request, ticket: Ticket, richiesto: str = StatoTicket.CHIUSO, *, gestore: bool = False) -> str:
    """«Chiuso» chiesto da chi non ha aperto il ticket diventa «Risolto», da confermare.

    ``gestore=True`` (chiamanti che hanno gia' verificato la gestione del tipo): un
    ticket gia' «Risolto» il gestore lo chiude, senza aspettare la conferma.
    """
    if richiesto != StatoTicket.CHIUSO:
        return richiesto
    _name, email, legacy_id = _legacy_identity(request)
    return stato_di_chiusura(
        ticket, user_id=request.user.id, legacy_id=legacy_id, email=email, gestore=gestore,
    )

TICKET_ALLOWED_UPLOAD_EXTENSIONS = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".bmp",
    ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods",
    ".txt", ".csv", ".msg", ".eml", ".zip", ".7z", ".mp4",
}
TICKET_ALLOWED_UPLOAD_MIMES = {
    *VIDEO_MP4_MIMES,
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/bmp",
    "image/x-ms-bmp",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "text/plain",
    "text/csv",
    "application/csv",
    "application/vnd.ms-outlook",
    "message/rfc822",
    "application/zip",
    "application/x-zip-compressed",
    "application/x-7z-compressed",
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _legacy_identity(request) -> tuple[str, str, int | None]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user:
        name  = (legacy_user.nome or "").strip() or request.user.get_full_name() or request.user.get_username()
        email = (legacy_user.email or "").strip().lower() or (request.user.email or "").strip().lower()
        return name, email, getattr(legacy_user, "id", None)
    name  = request.user.get_full_name() or request.user.get_username()
    email = (request.user.email or "").strip().lower()
    return name, email, None


def _identita_di(user) -> tuple[str, str, int | None]:
    """Nome, email e id legacy di un altro utente (stessa regola di ``_legacy_identity``)."""
    legacy_user = get_legacy_user(user)
    if legacy_user:
        name = (legacy_user.nome or "").strip() or user.get_full_name() or user.get_username()
        email = (legacy_user.email or "").strip().lower() or (user.email or "").strip().lower()
        return name, email, getattr(legacy_user, "id", None)
    return user.get_full_name() or user.get_username(), (user.email or "").strip().lower(), None


def _puo_aprire_per_altri(request, tipo: str) -> bool:
    """Ticket a nome di un collega e intervento chiuso al volo: solo chi interviene.

    IT: i gestori dei ticket IT. Manutenzione: i gestori dei ticket di
    manutenzione e la squadra, cioè il ruolo configurato in Assets > Impostazioni
    > Configurazione («Squadra manutenzione»), lo stesso degli interventi
    «Interno». Senza squadra configurata restano solo i gestori: mai tutti.
    """
    if tipo not in (TipoTicket.IT, TipoTicket.MAN) or not request.user.is_authenticated:
        return False
    if _can_manage_tickets(request, tipo):
        return True
    if tipo != TipoTicket.MAN:
        return False
    try:
        from assets.services.squadra_manutenzione import membri_squadra

        membri = membri_squadra()
    except Exception:
        logger.warning("Squadra manutenzione non leggibile per «per conto di»", exc_info=True)
        return False
    return bool(membri is not None and membri.filter(pk=request.user.pk).exists())


def _persone_per_conto_di(escludi_id: int | None) -> list[dict]:
    """Colleghi a nome dei quali si puo' aprire il ticket: utenti attivi del portale."""
    from django.contrib.auth import get_user_model

    from core.persone_tendine import utenti_in_forza

    # In forza e in ordine COGNOME NOME (first_name = cognome; prima ordinava per nome).
    qs = utenti_in_forza(
        get_user_model().objects.filter(profile__legacy_user_id__isnull=False).exclude(pk=escludi_id or 0)
    )
    return [{"id": u.pk, "label": u.get_full_name() or u.get_username()} for u in qs]


# Testi pronti per l'aggiornamento al richiedente, nella scheda di gestione.
RISPOSTE_RAPIDE = ("Ricambio ordinato", "Arrivo tra poco", "Serve fornitore esterno")

# Viste dell'elenco di gestione: la prima è quella con cui si apre.
VISTE_GESTIONE = {
    "fare": "Da fare",
    "miei": "I miei",
    "liberi": "Non assegnati",
    "chiusi": "Chiusi",
}


def _intervento_al_volo(post) -> tuple[dict | None, str]:
    """Dati dell'intervento già concluso scritti nel form: (dati, errore)."""
    lavoro = (post.get("intervento_svolto") or "").strip()
    if not lavoro:
        return None, "Scrivi cosa è stato fatto: serve per registrare l'intervento."

    fine = tz_now()
    quando = (post.get("intervento_quando") or "").strip()
    if quando:
        try:
            fine = parse_datetime(quando)
        except ValueError:
            fine = None
        if fine is None:
            return None, "La data dell'intervento non è valida."
        if is_naive(fine):
            fine = make_aware(fine)
        if fine > tz_now() + timedelta(minutes=5):
            return None, "L'intervento è già concluso: la data non può essere futura."

    ore = None
    ore_raw = (post.get("intervento_ore") or "").strip().replace(",", ".")
    if ore_raw:
        try:
            ore = Decimal(ore_raw).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None, "Le ore di lavoro non sono valide."
        if not Decimal("0") <= ore <= Decimal("9999"):
            return None, "Le ore di lavoro non sono valide."

    inizio = fine - timedelta(hours=float(ore)) if ore else fine
    # Dalla visita collegata arrivano anche gli orari veri.
    try:
        dal = parse_datetime((post.get("intervento_dal") or "").strip())
    except ValueError:
        dal = None
    if dal is not None:
        dal = make_aware(dal) if is_naive(dal) else dal
        if dal < fine:
            inizio = dal
    return {"lavoro": lavoro, "inizio": inizio, "fine": fine, "ore": ore}, ""


def _data_apertura(post) -> tuple[object | None, str]:
    """«Aperto il» del form: (datetime o None se vuoto, errore). Mai futuro."""
    raw = (post.get("aperto_il") or "").strip()
    if not raw:
        return None, ""
    try:
        quando = parse_datetime(raw)
    except ValueError:
        quando = None
    if quando is None:
        return None, "La data di apertura non è valida."
    if is_naive(quando):
        quando = make_aware(quando)
    if quando > tz_now() + timedelta(minutes=5):
        return None, "La data di apertura non può essere futura: lascia vuoto per «adesso»."
    return quando, ""


def _q_miei(name: str, email: str) -> Q:
    """Ticket assegnati a me: per email se c'è, altrimenti per nome."""
    miei = Q(assegnato_a__iexact=name) if name else Q(pk__in=[])
    if email:
        miei |= Q(assegnato_email__iexact=email)
    return miei


def _e_mio(ticket: Ticket, name: str, email: str) -> bool:
    if email and (ticket.assegnato_email or "").strip().lower() == email.lower():
        return True
    return bool(name) and (ticket.assegnato_a or "").strip().lower() == name.lower()


def _ore_proposte(ticket: Ticket) -> str:
    """Ore dalla presa in carico, al quarto d'ora. Oltre le 8 non indovina: resta vuoto."""
    if not ticket.data_presa_in_carico:
        return ""
    ore = (tz_now() - ticket.data_presa_in_carico).total_seconds() / 3600
    if not 0 < ore <= 8:
        return ""
    return f"{max(round(ore * 4) / 4, 0.25):g}"


def _prossimo_ticket(ticket: Ticket, name: str, email: str) -> Ticket | None:
    """Il ticket dello stesso tipo da fare dopo: libero o mio, prima i più urgenti."""
    return (
        Ticket.objects.filter(tipo=ticket.tipo, stato__in=STATI_APERTI)
        .filter(Q(assegnato_a="", delegato_fornitore__isnull=True) | _q_miei(name, email))
        .exclude(pk=ticket.pk)
        .annotate(_po=Case(
            When(priorita="URGENTE", then=Value(0)),
            When(priorita="ALTA", then=Value(1)),
            When(priorita="MEDIA", then=Value(2)),
            default=Value(3),
            output_field=IntegerField(),
        ))
        .order_by("_po", "created_at")
        .only("pk", "titolo", "numero_ticket")
        .first()
    )


def _build_ticket_activity_feed(ticket: Ticket) -> list[dict[str, object]]:
    """Costruisce una timeline operativa unificata per il dettaglio ticket."""
    feed: list[dict[str, object]] = []
    fallback_dt = datetime.min.replace(tzinfo=dt_timezone.utc)

    opened_meta = [ticket.label_tipo, ticket.label_categoria, ticket.label_priorita]
    if ticket.incide_sicurezza:
        opened_meta.append("Sicurezza")

    feed.append({
        "kind": "opened",
        "created_at": ticket.created_at,
        "actor": (ticket.richiedente_nome or "").upper() or "Sistema",
        "title": "Ticket aperto",
        "summary": " | ".join(part for part in opened_meta if part),
        "body": "",
        "meta": "",
        "badge": "Apertura",
        "is_internal": False,
        "sort_at": ticket.created_at or fallback_dt,
    })

    for commento in ticket.commenti.all():
        feed.append({
            "kind": "comment",
            "created_at": commento.created_at,
            "actor": (commento.autore_nome or "").upper() or "Utente",
            "title": "Nota interna" if commento.is_interno else "Commento",
            "summary": "",
            "body": commento.testo or "",
            "meta": "",
            "badge": "Interna" if commento.is_interno else "Commento",
            "is_internal": bool(commento.is_interno),
            "sort_at": commento.created_at or fallback_dt,
        })

    for log in ticket.stato_log.all():
        summary = f"{log.label_da} -> {log.label_a}" if log.da_stato else log.label_a
        feed.append({
            "kind": "state",
            "created_at": log.created_at,
            "actor": (log.utente_nome or "").upper() or "Utente",
            "title": "Stato aggiornato",
            "summary": summary,
            "body": log.nota or "",
            "meta": "",
            "badge": log.label_a,
            "is_internal": False,
            "sort_at": log.created_at or fallback_dt,
        })

    for intervento in ticket.interventi.all():
        detail_lines: list[str] = []
        if intervento.componente_interessato:
            detail_lines.append(f"Componente: {intervento.componente_interessato}")
        if intervento.descrizione_lavoro:
            detail_lines.append(f"Lavoro: {intervento.descrizione_lavoro}")
        if intervento.azioni_svolte:
            detail_lines.append(f"Azioni: {intervento.azioni_svolte}")

        meta_parts = []
        if intervento.data_inizio:
            window = intervento.data_inizio.strftime("%d-%m-%Y %H:%M")
            if intervento.data_fine:
                window = f"{window} -> {intervento.data_fine.strftime('%d-%m-%Y %H:%M')}"
            meta_parts.append(window)
        if intervento.durata_ore is not None:
            meta_parts.append(f"{intervento.durata_ore:g}h")

        feed.append({
            "kind": "intervento",
            "created_at": intervento.data_inizio or intervento.created_at,
            "actor": (intervento.tecnico_nome or "").upper() or "Tecnico",
            "title": "Intervento registrato",
            "summary": intervento.label_esito,
            "body": "\n".join(detail_lines),
            "meta": " | ".join(meta_parts),
            "badge": intervento.label_esito,
            "is_internal": False,
            "sort_at": intervento.data_inizio or intervento.created_at or fallback_dt,
        })

    feed.sort(key=lambda item: item.get("sort_at") or fallback_dt, reverse=True)
    for item in feed:
        item.pop("sort_at", None)
    return feed


def _user_acl_identities(request) -> set[str]:
    """Raccoglie tutte le identità (lowercase) con cui l'utente può essere
    stato registrato in una ACL list dei ticket.

    Le liste ``acl_apertura``/``acl_gestione`` possono contenere — a seconda di
    cosa salva il widget impostazioni — l'username Django (UPN), l'email di
    login aziendale o l'``aliasusername`` legacy. Per evitare 403 da mismatch
    (es. ``a.astarita`` vs ``a.astarita@dominio``) il match considera tutte
    queste forme, incluso il prefisso dell'UPN. NON si considera
    ``email_notifica`` (mail privata): l'identità valida è solo mail aziendale
    o username.
    """
    identities: set[str] = set()

    def _add(value) -> None:
        text = str(value or "").strip().lower()
        if text:
            identities.add(text)
            if "@" in text:
                identities.add(text.split("@", 1)[0])  # prefisso UPN

    _add(request.user.get_username())
    _add(request.user.email)

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    legacy_id = getattr(legacy_user, "id", None) if legacy_user else None
    if legacy_id:
        try:
            from core.legacy_models import AnagraficaDipendente
            ana = (
                AnagraficaDipendente.objects
                .filter(utente_id=legacy_id)
                .only("aliasusername", "email")
                .first()
            )
            if ana:
                _add(ana.aliasusername)   # username legacy
                _add(ana.email)           # mail aziendale / UPN
        except Exception:
            pass  # in caso di errore DB usiamo solo le identità Django
    return identities


def _acl_list_matches(acl: list, identities: set[str]) -> bool:
    """True se una qualsiasi voce della ACL list combacia con un'identità utente."""
    for raw in acl or []:
        value = str(raw or "").strip().lower()
        if not value:
            continue
        if value in identities:
            return True
        if "@" in value and value.split("@", 1)[0] in identities:
            return True
    return False


def _can_open_tickets(request, tipo: str) -> bool:
    """Controlla se l'utente può aprire ticket del tipo dato."""
    if not request.user.is_authenticated:
        return False
    if sistema_ruoli_attivo():
        return puo_fare(request, MODULO_PER_TIPO.get(tipo, "ticket_it"), "creare")
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    cfg = TicketImpostazioni.objects.filter(tipo=tipo).first()
    if not cfg:
        return True  # no config = open to all
    acl = cfg.acl_apertura or []
    if not acl:
        return True  # empty acl = open to all
    return _acl_list_matches(acl, _user_acl_identities(request))


def _can_manage_tickets(request, tipo: str | None = None) -> bool:
    """Controlla se l'utente è gestore ticket (IT o MAN o entrambi)."""
    if not request.user.is_authenticated:
        return False
    tipi = [tipo] if tipo else [TipoTicket.IT, TipoTicket.MAN]
    if sistema_ruoli_attivo():
        # Gestire IT non vuol dire gestire la manutenzione: due moduli in matrice.
        return any(puo_fare(request, MODULO_PER_TIPO.get(t, "ticket_it"), "gestire") for t in tipi)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    identities = _user_acl_identities(request)
    for t in tipi:
        cfg = TicketImpostazioni.objects.filter(tipo=t).first()
        if not cfg:
            continue
        if _acl_list_matches(cfg.acl_gestione or [], identities):
            return True
    return False


def _tickets_gestione_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not _can_manage_tickets(request):
            return render(request, "core/pages/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)
    return _wrapped


def _json_err(msg: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": msg}, status=status)


def _int_or_none(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _get_user_reparto(legacy_id) -> str:
    """Ritorna il reparto dell'utente legacy (da UserExtraInfo o AnagraficaDipendente)."""
    if not legacy_id:
        return ""
    try:
        from core.models import UserExtraInfo
        extra = UserExtraInfo.objects.filter(legacy_user_id=legacy_id).only("reparto").first()
        if extra and extra.reparto:
            return extra.reparto.strip()
        from core.legacy_models import AnagraficaDipendente
        ana = AnagraficaDipendente.objects.filter(utente_id=legacy_id).only("reparto").first()
        if ana and ana.reparto:
            return ana.reparto.strip()
    except Exception:
        logger.warning("Reparto utente legacy %s non risolto", legacy_id, exc_info=True)
    return ""


def _anagrafica_id(request) -> int | None:
    """Id anagrafica della persona collegata (capo/co-capo dei reparti), se c'è."""
    try:
        from core.legacy_models import AnagraficaDipendente
        return (
            AnagraficaDipendente.objects
            .filter(aliasusername=request.user.username)
            .values_list("id", flat=True)
            .first()
        )
    except Exception:
        logger.debug("Anagrafica di %s non risolta", request.user.username, exc_info=True)
        return None


def _get_my_assets(legacy_id, name: str, reparto: str, tipo: str,
                   anagrafica_id: int | None = None) -> tuple[list[dict], str]:
    """
    Ritorna (lista_asset, label) in base al tipo ticket.
    - IT:  asset assegnati all'utente; fallback → asset IT-type (PC/NB/Stampante/HW)
    - MAN: asset del reparto; fallback → tutte le macchine CNC/WORK_MACHINE attive
    Ritorna label vuota se la lista è vuota.
    """
    try:
        from assets.models import Asset as AssetModel

        def _serialize(qs):
            return [
                {
                    "id": a.id,
                    "name": a.name,
                    "asset_tag": a.asset_tag,
                    "asset_type_label": a.get_asset_type_display(),
                    "asset_category": a.asset_category.label if a.asset_category_id else "",
                    "model": a.model or "",
                }
                for a in qs.select_related("asset_category")
                          .filter(status__in=["IN_USE", "IN_STOCK"])
                          .order_by("name")[:50]
            ]

        if tipo == TipoTicket.IT:
            # 1° tentativo: asset assegnati all'utente
            f = Q()
            if legacy_id:
                f |= Q(assigned_legacy_user_id=legacy_id)
            if name:
                f |= Q(assignment_to__iexact=name)
            if f:
                items = _serialize(AssetModel.objects.filter(f))
                if items:
                    return items, "Miei asset"
            # Fallback: asset IT per tipo
            items = _serialize(AssetModel.objects.filter(
                asset_type__in=["PC", "NOTEBOOK", "STAMPANTE", "HW", "SERVER", "FIREWALL"]
            ))
            return items, "Asset IT" if items else ""

        elif tipo == TipoTicket.MAN:
            # 1° tentativo: asset del reparto utente, col testo del reparto
            # riconosciuto come nella planimetria (nomi, aree, «Reparti e capi»)
            if reparto or anagrafica_id:
                from assets.models import IT_DEVICE_TYPES
                from assets.services.mappa_ticket import asset_del_reparto
                candidati = (
                    AssetModel.objects.exclude(asset_type__in=IT_DEVICE_TYPES)
                    .filter(status__in=["IN_USE", "IN_STOCK"])
                    .only("pk", "reparto", "assignment_reparto")
                )
                ids = [a.pk for a in asset_del_reparto(reparto, anagrafica_id, candidati)]
                items = _serialize(AssetModel.objects.filter(pk__in=ids)) if ids else []
                if items:
                    return items, f"Asset reparto «{reparto}»" if reparto else "Asset dei tuoi reparti"
            # Fallback: tutte le macchine/impianti
            items = _serialize(AssetModel.objects.filter(
                asset_type__in=["CNC", "WORK_MACHINE"]
            ))
            return items, "Macchine e impianti" if items else ""

    except Exception:
        pass
    return [], ""


def _sinonimi_categoria(categoria) -> str:
    """Parole comuni della categoria asset e della categoria madre (ricerca del ticket)."""
    if categoria is None:
        return ""
    parti = [categoria.sinonimi]
    if categoria.parent_id and categoria.parent is not None:
        parti.append(categoria.parent.sinonimi)
    return ", ".join(p for p in parti if p)


def _mappa_context(request, reparto: str, *, solo_asset: int | None = None,
                   solo_layout: int | None = None) -> dict:
    """Planimetrie per scegliere o mostrare l'asset di un ticket di manutenzione."""
    try:
        from assets.services.mappa_ticket import mappe
        cfg = TicketImpostazioni.objects.filter(tipo=TipoTicket.MAN).only("mappa_reparto_da").first()
        modalita = cfg.mappa_reparto_da if cfg else TicketImpostazioni.MAPPA_REPARTO_TESTO
        dati = mappe(reparto, _anagrafica_id(request), modalita,
                     solo_asset=solo_asset, solo_layout=solo_layout)
        preferite = dict(
            CategoriaTicket.objects.filter(tipo=TipoTicket.MAN).exclude(planimetria="")
            .values_list("codice", "planimetria")
        )
    except Exception:
        logger.warning("Planimetrie per il ticket non disponibili", exc_info=True)
        dati, preferite = [], {}
    return {"mappe_ticket": dati, "mappa_preferite": preferite}


def _punto_mappa(post) -> tuple[object, Decimal | None, Decimal | None]:
    """(planimetria, x, y) del punto indicato sul form; niente se manca un pezzo."""
    from assets.models import PlantLayout
    try:
        layout_id = int(post.get("mappa_layout_id") or 0)
        x = Decimal(str(post.get("mappa_x") or "")).quantize(Decimal("0.01"))
        y = Decimal(str(post.get("mappa_y") or "")).quantize(Decimal("0.01"))
    except (ValueError, TypeError, InvalidOperation):
        return None, None, None
    if not layout_id or not (0 <= x <= 100 and 0 <= y <= 100):
        return None, None, None
    layout = PlantLayout.objects.filter(pk=layout_id, is_active=True).first()
    if layout is None:
        return None, None, None
    return layout, x, y


def _get_assets_for_select() -> list[dict]:
    """Carica asset attivi per il datalist nel form."""
    try:
        from assets.models import Asset
        assets = (
            Asset.objects.filter(status__in=["IN_USE", "IN_STOCK"])
            .select_related("asset_category", "asset_category__parent")
            .order_by("name")[:500]
        )
        return [
            {
                "id": asset.id,
                "name": asset.name,
                "asset_tag": asset.asset_tag,
                "internal_number": asset.internal_number or "",
                "asset_type": asset.asset_type,
                "asset_type_label": asset.get_asset_type_display(),
                "asset_category": asset.asset_category.label if asset.asset_category_id else "",
                "manufacturer": asset.manufacturer or "",
                "model": asset.model or "",
                "serial_number": asset.serial_number or "",
                "reparto": asset.reparto or asset.assignment_reparto or "",
                "sinonimi": _sinonimi_categoria(asset.asset_category),
            }
            for asset in assets
        ]
    except Exception:
        return []


def _get_fornitori_for_select() -> list[dict]:
    """Carica fornitori attivi per la delega."""
    try:
        from anagrafica.models import Fornitore
        return list(
            Fornitore.objects.filter(is_active=True)
            .values("id", "ragione_sociale")
            .order_by("ragione_sociale")[:200]
        )
    except Exception:
        return []


def _ticket_form_context(tipo: str = "", error: str = "", form_data=None,
                         my_assets_list=None, my_assets_label: str = "") -> dict:
    return {
        "error": error,
        "tipo": tipo,
        "categorie_it": get_categorie(TipoTicket.IT),
        "categorie_man": get_categorie(TipoTicket.MAN),
        "assets_list": _get_assets_for_select(),
        "priorita_list": PrioritaTicket.choices,
        "tipi": TipoTicket.choices,
        "form_data": form_data,
        "my_assets_list": my_assets_list or [],
        "my_assets_label": my_assets_label,
        "include_in_maintenance_register": True if tipo == TipoTicket.MAN else False,
    }


def _is_richiedente(request, ticket: Ticket) -> bool:
    """La persona e' il richiedente del ticket? Solo identificativi stabili.

    Account Django, id utente legacy, email aziendale non vuota. Mai il solo
    nome: due omonimi vedrebbero l'uno i ticket dell'altro.
    """
    _name, email, legacy_id = _legacy_identity(request)
    return bool(
        ticket.richiedente_user_id == request.user.id
        or (legacy_id and ticket.richiedente_legacy_user_id == legacy_id)
        # Email vuota da entrambe le parti non e' un'identita'.
        or (email and (ticket.richiedente_email or "").lower() == email.lower())
    )


def filtro_ticket_visibili(request) -> Q:
    """Q dei ticket che la persona puo' vedere secondo i ruoli, tipo per tipo.

    Propri sempre per identificativi stabili; team o tutti secondo la
    visibilita' del ruolo su «Ticket IT» e «Ticket manutenzione». Usato da
    lista, ricerca globale e assistente AI: la regola e' una sola.
    """
    _name, email, legacy_id = _legacy_identity(request)
    # Anche quelli aperti per conto di un collega: chi li ha compilati li segue.
    propri = Q(richiedente_user_id=request.user.id) | Q(aperto_da_user_id=request.user.id)
    if legacy_id:
        propri |= Q(richiedente_legacy_user_id=legacy_id)
    if email:
        propri |= Q(richiedente_email__iexact=email)

    risultato = Q(pk__in=[])
    for tipo, chiave in MODULO_PER_TIPO.items():
        ammessi = utenti_visibili(request, chiave, "vedere")
        if ammessi is None:
            risultato |= Q(tipo=tipo)
        elif ammessi:
            ids = list(ammessi)
            risultato |= Q(tipo=tipo) & (
                propri
                | Q(richiedente_legacy_user_id__in=ids)
                | Q(richiedente_user__profile__legacy_user_id__in=ids)
            )
    # I propri sempre, di ogni tipo: anche quando il ruolo non da' «vedere» su
    # quel tipo (es. ruolo con soli ticket manutenzione che apre un ticket IT).
    return risultato | propri


def ticket_visibili_queryset(request, qs):
    """Restringe ``qs`` ai ticket visibili: ruoli se attivi, altrimenti regola storica."""
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if getattr(request.user, "is_superuser", False) or (legacy_user and is_legacy_admin(legacy_user)):
        return qs
    if sistema_ruoli_attivo():
        return qs.filter(filtro_ticket_visibili(request))
    _name, email, legacy_id = _legacy_identity(request)
    visibili = Q(richiedente_user_id=request.user.id) | Q(aperto_da_user_id=request.user.id)
    if legacy_id:
        visibili |= Q(richiedente_legacy_user_id=legacy_id)
    if email:
        visibili |= Q(richiedente_email__iexact=email)
    for tipo in (TipoTicket.IT, TipoTicket.MAN):
        if _can_manage_tickets(request, tipo):
            visibili |= Q(tipo=tipo)
    return qs.filter(visibili)


def _ticket_access_flags(request, ticket: Ticket) -> dict:
    name, email, legacy_id = _legacy_identity(request)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin = bool(legacy_user and is_legacy_admin(legacy_user))
    is_gestore = _can_manage_tickets(request, ticket.tipo)
    is_richiedente = _is_richiedente(request, ticket)
    aperto_da_me = bool(ticket.aperto_da_user_id and ticket.aperto_da_user_id == request.user.id)
    can_view = bool(is_richiedente or aperto_da_me or is_gestore or is_admin)
    if not can_view and sistema_ruoli_attivo():
        # Visibilita' del ruolo: «team» (preposto, responsabile) o «tutti» (Direzione).
        can_view = puo_fare(request, MODULO_PER_TIPO.get(ticket.tipo, "ticket_it"), "vedere", ticket)
    return {
        "name": name,
        "email": email,
        "legacy_id": legacy_id,
        "is_admin": is_admin,
        "is_gestore": is_gestore,
        "is_richiedente": is_richiedente,
        "can_view": can_view,
    }


def _api_require_ticket_access(request, ticket: Ticket):
    """Guard object-level per le API di gestione ticket.

    Il decoratore ``_tickets_gestione_required`` verifica solo che l'utente
    sia gestore di *almeno un* tipo di ticket; non garantisce l'accesso allo
    specifico ticket collegato all'oggetto manipolato. Questa funzione
    richiede che l'utente sia gestore del tipo del ticket (o admin legacy).

    Ritorna ``JsonResponse`` 403 se l'accesso è negato, altrimenti ``None``.
    """
    if utente_puo_gestire_ticket(request, ticket):
        return None
    return _json_err("Accesso non consentito a questo ticket.", status=403)


# ── Costanti PDF ──────────────────────────────────────────────────────────────
_PDF_MARGIN   = 16 * mm
_PDF_COLOR_IT  = HexColor("#0369a1")
_PDF_COLOR_MAN = HexColor("#15803d")
_PDF_COLOR_DARK = HexColor("#0f172a")
_PDF_COLOR_GRAY = HexColor("#64748b")
_PDF_COLOR_LIGHT = HexColor("#f8fafc")
_PDF_COLOR_BORDER = HexColor("#e2e8f0")
_PDF_COLOR_URGENTE = HexColor("#dc2626")
_PDF_COLOR_ALTA    = HexColor("#d97706")
_PDF_FOOTER_H = 12 * mm


def _pdf_accent(ticket: Ticket) -> HexColor:
    return _PDF_COLOR_MAN if ticket.tipo == "MAN" else _PDF_COLOR_IT


def _pdf_wrap(text: str, max_chars: int) -> list[str]:
    """Spezza testo in righe di max_chars caratteri, rispettando le newline."""
    result = []
    for raw in (text or "-").splitlines():
        line = raw.strip() or " "
        while len(line) > max_chars:
            split_at = line.rfind(" ", 0, max_chars)
            if split_at < 10:
                split_at = max_chars
            result.append(line[:split_at].rstrip())
            line = line[split_at:].lstrip()
        result.append(line)
    return result or ["-"]


def _pdf_theme(pdf: canvas.Canvas) -> PdfTheme:
    """Tema PDF del portale, calcolato una volta e memorizzato sul canvas."""
    theme = getattr(pdf, "_hub_theme", None)
    if theme is None:
        theme = PdfTheme.from_branding()
        pdf._hub_theme = theme
    return theme


def _pdf_footer(pdf: canvas.Canvas, ticket: Ticket, page_num: int, page_width: float) -> None:
    """Footer standard del portale (nome portale + numero pagina)."""
    draw_canvas_footer(
        pdf,
        theme=_pdf_theme(pdf),
        page_width=page_width,
        left_margin=_PDF_MARGIN,
        right_margin=_PDF_MARGIN,
        baseline_y=_PDF_FOOTER_H - 4 * mm,
        page_number=page_num,
    )


def _pdf_new_page(pdf: canvas.Canvas, ticket: Ticket, page_num: int, page_width: float, page_height: float) -> tuple[float, int]:
    """Chiude la pagina corrente e ne apre una nuova, ritorna (y, nuovo_page_num)."""
    _pdf_footer(pdf, ticket, page_num, page_width)
    pdf.showPage()
    page_num += 1
    # Header di continuazione standard (logo/monogramma + numero ticket).
    content_y = draw_canvas_header(
        pdf,
        theme=_pdf_theme(pdf),
        page_width=page_width,
        page_height=page_height,
        left_margin=_PDF_MARGIN,
        right_margin=_PDF_MARGIN,
        title=ticket.numero_ticket,
        subtitle=(ticket.titolo or "")[:70],
    )
    return content_y, page_num


def _pdf_check_space(pdf, ticket, y, needed, page_num, page_width, page_height):
    if y - needed < _PDF_FOOTER_H + 8 * mm:
        y, page_num = _pdf_new_page(pdf, ticket, page_num, page_width, page_height)
    return y, page_num


def _pdf_section_title(pdf: canvas.Canvas, title: str, accent: HexColor, x: float, y: float, width: float) -> float:
    """Intestazione sezione con band colorata."""
    h = 7 * mm
    pdf.setFillColor(accent)
    pdf.rect(x, y - h, width, h, fill=1, stroke=0)
    pdf.setFillColor(white)
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(x + 3 * mm, y - h + 2 * mm, title.upper())
    return y - h - 2 * mm


def _pdf_info_grid(pdf, items_left, items_right, x, y, width, accent) -> float:
    """Griglia 2-colonne per metadati."""
    col_w = (width - 4 * mm) / 2
    row_h = 7.5 * mm
    rows = max(len(items_left), len(items_right))
    for i in range(rows):
        ry = y - (i + 1) * row_h
        for col_idx, items in enumerate((items_left, items_right)):
            cx = x + col_idx * (col_w + 4 * mm)
            if i < len(items):
                lbl, val = items[i]
                pdf.setFillColor(_PDF_COLOR_LIGHT)
                pdf.setStrokeColor(_PDF_COLOR_BORDER)
                pdf.setLineWidth(0.4)
                pdf.rect(cx, ry, col_w, row_h - 1 * mm, fill=1, stroke=1)
                pdf.setFillColor(accent)
                pdf.setFont("Helvetica-Bold", 7)
                pdf.drawString(cx + 2 * mm, ry + row_h - 3.5 * mm, lbl.upper())
                pdf.setFillColor(_PDF_COLOR_DARK)
                pdf.setFont("Helvetica", 8.5)
                pdf.drawString(cx + 2 * mm, ry + 1.5 * mm, str(val)[:45])
    return y - rows * row_h - 3 * mm


def _pdf_text_block(pdf, ticket, text, x, y, width, page_num, page_width, page_height, font_size=9) -> tuple[float, int]:
    """Testo multiriga con gestione automatica di pagina."""
    max_chars = max(50, int(width / (font_size * 0.52)))
    lines = _pdf_wrap(text, max_chars)
    line_h = font_size * 0.45 * mm + 1.5 * mm
    pdf.setFont("Helvetica", font_size)
    pdf.setFillColor(_PDF_COLOR_DARK)
    for line in lines:
        y, page_num = _pdf_check_space(pdf, ticket, y, line_h + 2 * mm, page_num, page_width, page_height)
        pdf.drawString(x, y, line)
        y -= line_h
    return y, page_num


def _ticket_pdf_response(ticket: Ticket, *, commenti, allegati, include_internal: bool) -> HttpResponse:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    page_width, page_height = A4
    pdf.setTitle(f"Rapporto Intervento — {ticket.numero_ticket}")
    pdf.setAuthor("Portale Applicativo — Costruzioni Novicrom S.r.l.")
    pdf.setSubject(f"Ticket {ticket.numero_ticket}")

    accent   = _pdf_accent(ticket)
    mx       = _PDF_MARGIN
    bw       = page_width - 2 * mx
    page_num = 1
    tipo_label = "RAPPORTO DI INTERVENTO IT" if ticket.tipo == "IT" else "RAPPORTO DI MANUTENZIONE"

    # ── HEADER PAGINA 1 (template standard del portale) ───────────────────────
    y = draw_canvas_header(
        pdf,
        theme=_pdf_theme(pdf),
        page_width=page_width,
        page_height=page_height,
        left_margin=mx,
        right_margin=mx,
        title=tipo_label,
        subtitle="Costruzioni Novicrom S.r.l. · Portale Applicativo",
        right_title=ticket.numero_ticket,
        right_subtitle="Rapporto intervento",
    )
    y -= 3 * mm

    # Titolo ticket in grande (corpo)
    pdf.setFillColor(_PDF_COLOR_DARK)
    pdf.setFont("Helvetica-Bold", 14)
    # wrap titolo su più righe se lungo
    title_lines = _pdf_wrap(ticket.titolo, 80)
    for tl in title_lines[:2]:
        pdf.drawString(mx, y, tl)
        y -= 6 * mm

    # Badge sicurezza se attivo
    if ticket.incide_sicurezza:
        y -= 1 * mm
        pdf.setFillColor(HexColor("#fef2f2"))
        pdf.setStrokeColor(_PDF_COLOR_URGENTE)
        pdf.setLineWidth(0.8)
        pdf.roundRect(mx, y - 6 * mm, 70 * mm, 6 * mm, 2 * mm, fill=1, stroke=1)
        pdf.setFillColor(_PDF_COLOR_URGENTE)
        pdf.setFont("Helvetica-Bold", 8)
        pdf.drawString(mx + 3 * mm, y - 4.2 * mm, "⚠  PROBLEMA DI SICUREZZA SUL LAVORO — INTERVENTO PRIORITARIO")
        y -= 9 * mm

    y -= 4 * mm

    # ── GRIGLIA METADATI ──────────────────────────────────────────────────────
    y = _pdf_section_title(pdf, "Dati del ticket", accent, mx, y, bw)
    y -= 1 * mm

    asset_label = "-"
    if ticket.asset_id and ticket.asset:
        asset_label = f"{ticket.asset.name}  [{ticket.asset.asset_tag}]"
    elif ticket.asset_descrizione_libera:
        asset_label = ticket.asset_descrizione_libera

    prio_color_map = {"URGENTE": "🔴 Urgente", "ALTA": "🟠 Alta", "MEDIA": "🔵 Media", "BASSA": "🟢 Bassa"}
    prio_label = prio_color_map.get(ticket.priorita, ticket.label_priorita)

    items_left = [
        ("Tipo",         ticket.label_tipo),
        ("Categoria",    ticket.label_categoria),
        ("Priorità",     prio_label),
        ("Stato",        ticket.label_stato),
        ("Imp. sicurezza", "Sì" if ticket.incide_sicurezza else "No"),
    ]
    items_right = [
        ("Data apertura",  ticket.created_at.strftime("%d-%m-%Y %H:%M") if ticket.created_at else "-"),
        ("Data chiusura",  ticket.closed_at.strftime("%d-%m-%Y %H:%M") if ticket.closed_at else "-"),
        ("Richiedente",    (ticket.richiedente_nome or "").upper() or "-"),
        ("Assegnato a",    (ticket.assegnato_a or "").upper() or "-"),
        ("Asset / Macch.", asset_label[:45]),
    ]
    y = _pdf_info_grid(pdf, items_left, items_right, mx, y, bw, accent)
    y -= 5 * mm

    # ── DESCRIZIONE ───────────────────────────────────────────────────────────
    y, page_num = _pdf_check_space(pdf, ticket, y, 20 * mm, page_num, page_width, page_height)
    y = _pdf_section_title(pdf, "Descrizione del problema", accent, mx, y, bw)
    y -= 2 * mm
    # Box sfondo
    desc_lines = _pdf_wrap(ticket.descrizione, 105)
    box_h = len(desc_lines) * 4.8 * mm + 6 * mm
    pdf.setFillColor(_PDF_COLOR_LIGHT)
    pdf.setStrokeColor(_PDF_COLOR_BORDER)
    pdf.setLineWidth(0.4)
    pdf.rect(mx, y - box_h, bw, box_h, fill=1, stroke=1)
    txt_y = y - 4 * mm
    pdf.setFont("Helvetica", 9)
    pdf.setFillColor(_PDF_COLOR_DARK)
    for dl in desc_lines:
        txt_y, page_num = _pdf_check_space(pdf, ticket, txt_y, 5 * mm, page_num, page_width, page_height)
        pdf.drawString(mx + 3 * mm, txt_y, dl)
        txt_y -= 4.8 * mm
    y = txt_y - 4 * mm

    # ── ALLEGATI ──────────────────────────────────────────────────────────────
    if allegati:
        y, page_num = _pdf_check_space(pdf, ticket, y, 14 * mm, page_num, page_width, page_height)
        y = _pdf_section_title(pdf, f"Allegati ({len(allegati)})", accent, mx, y, bw)
        y -= 2 * mm
        pdf.setFont("Helvetica", 8.5)
        pdf.setFillColor(_PDF_COLOR_DARK)
        for a in allegati:
            y, page_num = _pdf_check_space(pdf, ticket, y, 5 * mm, page_num, page_width, page_height)
            pdf.drawString(mx + 3 * mm, y, f"•  {a.nome_originale}")
            y -= 4.5 * mm
        y -= 3 * mm

    # ── STORICO ATTIVITÀ ──────────────────────────────────────────────────────
    visible_comments = [c for c in commenti if include_internal or not c.is_interno]
    if visible_comments:
        y, page_num = _pdf_check_space(pdf, ticket, y, 14 * mm, page_num, page_width, page_height)
        y = _pdf_section_title(pdf, f"Storico attività ({len(visible_comments)} voci)", accent, mx, y, bw)
        y -= 3 * mm

        for c in visible_comments:
            is_int = include_internal and c.is_interno
            bg_col = HexColor("#fefce8") if is_int else HexColor("#f0f9ff")
            bord_col = HexColor("#fde68a") if is_int else HexColor("#bae6fd")
            c_lines = _pdf_wrap(c.testo, 95)
            c_h = len(c_lines) * 4.5 * mm + 9 * mm

            y, page_num = _pdf_check_space(pdf, ticket, y, c_h + 2 * mm, page_num, page_width, page_height)

            # Box commento
            pdf.setFillColor(bg_col)
            pdf.setStrokeColor(bord_col)
            pdf.setLineWidth(0.6)
            pdf.roundRect(mx, y - c_h, bw, c_h, 2 * mm, fill=1, stroke=1)

            # Header commento
            pdf.setFillColor(HexColor("#1e40af") if not is_int else HexColor("#92400e"))
            pdf.setFont("Helvetica-Bold", 8)
            date_str = c.created_at.strftime("%d-%m-%Y %H:%M") if c.created_at else ""
            label_int = "  [NOTA INTERNA]" if is_int else ""
            pdf.drawString(mx + 3 * mm, y - 4.5 * mm, f"{(c.autore_nome or '').upper()}{label_int}")
            pdf.setFont("Helvetica", 7.5)
            pdf.setFillColor(_PDF_COLOR_GRAY)
            pdf.drawRightString(mx + bw - 3 * mm, y - 4.5 * mm, date_str)

            # Testo
            pdf.setFont("Helvetica", 8.5)
            pdf.setFillColor(_PDF_COLOR_DARK)
            txt_y2 = y - 9 * mm
            for cl in c_lines:
                pdf.drawString(mx + 3 * mm, txt_y2, cl)
                txt_y2 -= 4.5 * mm

            y -= c_h + 3 * mm
        y -= 3 * mm

    # ── FIRME (solo MAN o se ticket ha assegnato) ─────────────────────────────
    sig_needed = 38 * mm
    y, page_num = _pdf_check_space(pdf, ticket, y, sig_needed, page_num, page_width, page_height)
    y = _pdf_section_title(pdf, "Validazione e firme", accent, mx, y, bw)
    y -= 5 * mm
    col_w3 = (bw - 8 * mm) / 3
    for i, (lbl, name) in enumerate([
        ("Richiedente", (ticket.richiedente_nome or "").upper()),
        ("Tecnico / Assegnato", (ticket.assegnato_a or "").upper()),
        ("Responsabile", ""),
    ]):
        fx = mx + i * (col_w3 + 4 * mm)
        pdf.setFillColor(_PDF_COLOR_LIGHT)
        pdf.setStrokeColor(_PDF_COLOR_BORDER)
        pdf.setLineWidth(0.4)
        pdf.rect(fx, y - 28 * mm, col_w3, 28 * mm, fill=1, stroke=1)
        pdf.setFillColor(accent)
        pdf.setFont("Helvetica-Bold", 7)
        pdf.drawString(fx + 2 * mm, y - 4 * mm, lbl.upper())
        if name:
            pdf.setFillColor(_PDF_COLOR_DARK)
            pdf.setFont("Helvetica", 8)
            pdf.drawString(fx + 2 * mm, y - 9 * mm, name)
        # linea firma
        pdf.setStrokeColor(_PDF_COLOR_GRAY)
        pdf.setLineWidth(0.5)
        pdf.line(fx + 3 * mm, y - 22 * mm, fx + col_w3 - 3 * mm, y - 22 * mm)
        pdf.setFillColor(_PDF_COLOR_GRAY)
        pdf.setFont("Helvetica", 6.5)
        pdf.drawCentredString(fx + col_w3 / 2, y - 25.5 * mm, "Firma e data")

    # ── FOOTER ULTIMA PAGINA ──────────────────────────────────────────────────
    _pdf_footer(pdf, ticket, page_num, page_width)
    pdf.showPage()
    pdf.save()

    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{ticket.numero_ticket}.pdf"'
    response.write(buffer.getvalue())
    return response


# ---------------------------------------------------------------------------
# «I miei ticket» (solo i propri) e «Ticket» (tutti quelli che il ruolo vede)
# ---------------------------------------------------------------------------

def puo_vedere_altri_ticket(request) -> bool:
    """La persona vede ticket di altri? (sezione «Ticket»).

    A sistema ruoli acceso: «vedere» con ambito team o tutti su Ticket IT o
    manutenzione. Spento: gestori e amministratori, come la lista storica.
    """
    if not request.user.is_authenticated:
        return False
    if request.user.is_superuser:
        return True
    if sistema_ruoli_attivo():
        for chiave in MODULO_PER_TIPO.values():
            esito = decisione(request, chiave, "vedere")
            if esito.consentito and esito.ambito in ("team", "tutti"):
                return True
        return False
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    return bool(legacy_user and is_legacy_admin(legacy_user)) or _can_manage_tickets(request)


@login_required
def ticket_elenco(request):
    """Sezione «Ticket»: tutti i ticket visibili al ruolo. Sui ticket di altri si
    legge soltanto: si agisce sui propri da «I miei ticket» (o da gestore)."""
    if not puo_vedere_altri_ticket(request):
        return redirect("tickets:dashboard")
    return ticket_dashboard(request, sezione="tutti")


# Stati della tessera «Urgenti aperti» e del filtro ``?attivi=1`` della lista.
STATI_ATTIVI_KPI = (StatoTicket.APERTA, StatoTicket.IN_CARICO)


def q_ticket_propri(user, legacy_id: int | None, email: str) -> Q:
    """Ticket «miei»: aperti dalla persona o a suo nome, per identificativi stabili
    (account, id legacy, email; mai il solo nome, ambiguo tra omonimi).

    Unica regola per elenco e tessere KPI di «I miei ticket»: stesso insieme,
    stesso numero."""
    own = Q(richiedente_user=user) | Q(aperto_da_user=user)
    if legacy_id:
        own |= Q(richiedente_legacy_user_id=legacy_id)
    if email:
        own |= Q(richiedente_email__iexact=email)
    return own


def kpi_ticket_propri(qs) -> dict:
    """Conteggi delle tessere di «I miei ticket» su ``qs`` (gia' ristretto)."""
    return {
        "da_confermare": qs.filter(stato=StatoTicket.RISOLTO).count(),
        "aperte": qs.filter(stato=StatoTicket.APERTA).count(),
        "in_carico": qs.filter(stato=StatoTicket.IN_CARICO).count(),
        "in_attesa": qs.filter(stato=StatoTicket.IN_ATTESA).count(),
        "urgenti": qs.filter(priorita=PrioritaTicket.URGENTE, stato__in=STATI_ATTIVI_KPI).count(),
    }


@login_required
def ticket_dashboard(request, sezione: str = "miei"):
    name, email, legacy_id = _legacy_identity(request)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin    = bool(legacy_user and is_legacy_admin(legacy_user))
    is_gestore  = _can_manage_tickets(request)

    qs = Ticket.objects.select_related("asset")
    kpi_qs = Ticket.objects.all()

    if sezione == "miei":
        # «I miei ticket»: solo quelli aperti dalla persona, per tutti (anche gestori
        # e CAR che vedono l'azienda: quelli stanno nella sezione «Ticket»).
        own = q_ticket_propri(request.user, legacy_id, email)
        qs = qs.filter(own)
        kpi_qs = kpi_qs.filter(own)
    # SEC: chi NON è gestore/admin vede solo i ticket di cui è richiedente.
    # Senza questo filtro la dashboard esponeva numero/titolo/categoria/asset e
    # flag "Sicurezza" di TUTTI i ticket a qualsiasi utente autenticato. Si usano
    # gli identificatori stabili (account Django, id legacy, email); il match
    # solo-per-nome è escluso di proposito perché ambiguo tra omonimi.
    elif sistema_ruoli_attivo() and not is_admin:
        visibili = filtro_ticket_visibili(request)
        qs = qs.filter(visibili)
        kpi_qs = kpi_qs.filter(visibili)
    elif not (is_admin or is_gestore or request.user.is_superuser):
        own = q_ticket_propri(request.user, legacy_id, email)
        qs = qs.filter(own)
        kpi_qs = kpi_qs.filter(own)

    # Filtri GET
    tipo_f   = request.GET.get("tipo", "").strip().upper()
    stato_f  = request.GET.get("stato", "").strip().upper()
    prio_f   = request.GET.get("priorita", "").strip().upper()
    cerca_f  = request.GET.get("q", "").strip()

    if tipo_f  in (TipoTicket.IT, TipoTicket.MAN):
        qs = qs.filter(tipo=tipo_f)
    if stato_f in dict(StatoTicket.choices):
        qs = qs.filter(stato=stato_f)
    if prio_f  in dict(PrioritaTicket.choices):
        qs = qs.filter(priorita=prio_f)
    # «attivi=1» = aperti o in carico: lo stesso insieme della tessera «Urgenti aperti».
    attivi_f = request.GET.get("attivi") == "1"
    if attivi_f:
        qs = qs.filter(stato__in=STATI_ATTIVI_KPI)
    if cerca_f:
        qs = qs.filter(
            Q(titolo__icontains=cerca_f) | Q(numero_ticket__icontains=cerca_f)
            | Q(asset_descrizione_libera__icontains=cerca_f) | Q(asset__name__icontains=cerca_f)
            | Q(richiedente_nome__icontains=cerca_f) | Q(assegnato_a__icontains=cerca_f)
        )

    qs = qs.order_by("-created_at")

    can_open_it  = _can_open_tickets(request, TipoTicket.IT)
    can_open_man = _can_open_tickets(request, TipoTicket.MAN)

    ctx = {
        "tickets":       qs,
        "sezione":       sezione,
        "is_admin":      is_admin,
        "is_gestore":    is_gestore,
        # Tipi che la persona gestisce: solo quelli aprono la pagina di gestione.
        # Un gestore della sola manutenzione apre i propri ticket IT nella scheda
        # del richiedente (la gestione IT gli risponderebbe 403).
        "tipi_gestiti":  [t for t in (TipoTicket.IT, TipoTicket.MAN)
                          if is_admin or _can_manage_tickets(request, t)],
        "can_open_it":   can_open_it,
        "can_open_man":  can_open_man,
        "stati":         StatoTicket.choices,
        "priorita_list": PrioritaTicket.choices,
        "tipi":          TipoTicket.choices,
        "filtro_tipo":   tipo_f,
        "filtro_stato":  stato_f,
        "filtro_prio":   prio_f,
        "filtro_cerca":  cerca_f,
        "filtro_attivi": attivi_f,
        # KPI (ogni tessera apre questa stessa pagina col filtro che riproduce il numero)
        **{f"n_{k}": v for k, v in kpi_ticket_propri(kpi_qs).items()},
    }
    if sezione == "miei":
        ctx.update(_sezioni_miei(request, qs))
        return render(request, "tickets/pages/dashboard.html", ctx)
    ctx.update(_pagina_elenco(request, qs))
    return render(request, "tickets/pages/elenco.html", ctx)


# Quanti conclusi mostra «I miei ticket» prima di «Mostra tutti» (scritto in pagina).
MIEI_CONCLUSI_DEFAULT = 8
MIEI_CONCLUSI_MAX = 300


def _sezioni_miei(request, qs) -> dict:
    """«I miei ticket» a sezioni: tocca a te (risolti da confermare), in corso, conclusi."""
    base = vista_ticket.con_ultimo_messaggio(qs)
    conclusi = base.filter(stato__in=vista_ticket.STATI_CONCLUSI).order_by("-closed_at", "-created_at")
    n_conclusi = conclusi.count()
    tutti = request.GET.get("conclusi") == "tutti"
    limite = MIEI_CONCLUSI_MAX if tutti else MIEI_CONCLUSI_DEFAULT
    da_confermare = list(base.filter(stato=StatoTicket.RISOLTO).order_by("-updated_at"))
    in_corso = list(base.filter(stato__in=vista_ticket.STATI_IN_CORSO).order_by("-updated_at"))
    for t in (*da_confermare, *in_corso):
        t.passi = vista_ticket.percorso_breve(t.stato)
    return {
        "da_confermare": da_confermare,
        "in_corso": in_corso,
        "conclusi": list(conclusi[:limite]),
        "n_conclusi": n_conclusi,
        "conclusi_tutti": tutti,
        "conclusi_limite": limite,
    }


ELENCO_PER_PAGINA = 50


def _pagina_elenco(request, qs) -> dict:
    """Sezione «Ticket»: linguette Aperti/Conclusi, 50 righe per pagina."""
    from django.core.paginator import Paginator

    vista = request.GET.get("vista", "")
    aperti = qs.exclude(stato__in=vista_ticket.STATI_CONCLUSI)
    conclusi = qs.filter(stato__in=vista_ticket.STATI_CONCLUSI)
    n_aperti, n_conclusi = aperti.count(), conclusi.count()
    if vista not in ("aperti", "conclusi", "tutti"):
        vista = "aperti"
    righe = {"aperti": aperti, "conclusi": conclusi, "tutti": qs}[vista].select_related("delegato_fornitore")
    pagina = Paginator(righe, ELENCO_PER_PAGINA).get_page(request.GET.get("pagina"))
    parametri = request.GET.copy()
    parametri.pop("pagina", None)
    return {
        "vista": vista, "n_aperti": n_aperti, "n_conclusi": n_conclusi, "n_tutti": n_aperti + n_conclusi,
        "pagina": pagina, "per_pagina": ELENCO_PER_PAGINA, "qs_senza_pagina": parametri.urlencode(),
    }


# ---------------------------------------------------------------------------
# Creazione ticket
# ---------------------------------------------------------------------------

@login_required
def ticket_nuovo(request):
    tipo = request.GET.get("tipo", "").strip().upper()
    if tipo not in (TipoTicket.IT, TipoTicket.MAN):
        tipo = ""

    if tipo and not _can_open_tickets(request, tipo):
        return render(request, "core/pages/forbidden.html", status=403)

    # Asset pre-selezionato via ?asset=<id> (proveniente dalla scheda asset)
    initial_asset_id = request.GET.get("asset", "").strip()
    initial_asset = None
    if initial_asset_id:
        try:
            from assets.models import Asset as AssetModel
            initial_asset = AssetModel.objects.filter(pk=int(initial_asset_id)).only(
                "pk", "name", "asset_tag"
            ).first()
        except (ValueError, TypeError):
            pass

    name, email, legacy_id = _legacy_identity(request)
    reparto = _get_user_reparto(legacy_id)

    anagrafica_id = _anagrafica_id(request)

    def _ctx(tipo_eff=None, **kwargs):
        t = tipo_eff or tipo
        my, lbl = _get_my_assets(legacy_id, name, reparto, t, anagrafica_id)
        ctx = _ticket_form_context(tipo=t, my_assets_list=my, my_assets_label=lbl, **kwargs)
        ctx["initial_asset"] = initial_asset
        if t == TipoTicket.MAN:
            ctx.update(_mappa_context(request, reparto))
        if _puo_aprire_per_altri(request, t):
            ctx["puo_aprire_per_altri"] = True
            ctx["persone_per_conto_di"] = _persone_per_conto_di(request.user.pk)
        return ctx

    if request.method == "POST":
        tipo_post = (request.POST.get("tipo") or "").strip().upper()
        if tipo_post not in (TipoTicket.IT, TipoTicket.MAN):
            return render(request, "tickets/pages/nuovo.html",
                _ctx(tipo_eff=tipo_post, error="Tipo ticket non valido.", form_data=request.POST))

        if not _can_open_tickets(request, tipo_post):
            return render(request, "core/pages/forbidden.html", status=403)

        titolo      = (request.POST.get("titolo") or "").strip()[:300]
        descrizione = (request.POST.get("descrizione") or "").strip()
        categoria   = (request.POST.get("categoria") or "").strip()[:30]
        priorita    = (request.POST.get("priorita") or PrioritaTicket.MEDIA).strip()
        sicurezza_raw = (request.POST.get("incide_sicurezza") or "").strip()
        sicurezza   = sicurezza_raw == "1"
        asset_id    = (request.POST.get("asset_id") or "").strip()
        asset_libera= (request.POST.get("asset_descrizione_libera") or "").strip()[:300]

        if sicurezza_raw not in {"0", "1"}:
            return render(request, "tickets/pages/nuovo.html",
                _ctx(tipo_eff=tipo_post,
                     error="Indica se il problema incide sulla sicurezza sul lavoro prima di proseguire.",
                     form_data=request.POST))

        if not titolo or not descrizione or not categoria:
            return render(request, "tickets/pages/nuovo.html",
                _ctx(tipo_eff=tipo_post,
                     error="Titolo, descrizione e categoria sono obbligatori.",
                     form_data=request.POST))

        mappa_layout, mappa_x, mappa_y = (
            _punto_mappa(request.POST) if tipo_post == TipoTicket.MAN else (None, None, None)
        )
        if not asset_id and not asset_libera and mappa_layout is not None:
            asset_libera = f"Punto indicato sulla {mappa_layout.name}"[:300]

        if not asset_id and not asset_libera:
            return render(request, "tickets/pages/nuovo.html",
                _ctx(tipo_eff=tipo_post,
                     error="Indica l'asset coinvolto: seleziona un asset dal catalogo, dai tuoi asset, dalla mappa o inserisci almeno un nome generico.",
                     form_data=request.POST))

        if priorita not in dict(PrioritaTicket.choices):
            priorita = PrioritaTicket.MEDIA

        # «Per conto di»: il richiedente diventa il collega, chi compila resta tracciato.
        richiedente_user = request.user
        rich_name, rich_email, rich_legacy_id = name, email, legacy_id
        aperto_da_user, aperto_da_nome = None, ""
        per_conto_di = (request.POST.get("per_conto_di") or "").strip()
        if per_conto_di and _puo_aprire_per_altri(request, tipo_post):
            from django.contrib.auth import get_user_model

            collega = get_user_model().objects.filter(
                pk=_int_or_none(per_conto_di) or 0, is_active=True
            ).first()
            if collega is None:
                return render(request, "tickets/pages/nuovo.html",
                    _ctx(tipo_eff=tipo_post,
                         error="Il collega scelto in «Per conto di» non è più attivo: scegline un altro.",
                         form_data=request.POST))
            if collega.pk != request.user.pk:
                richiedente_user = collega
                rich_name, rich_email, rich_legacy_id = _identita_di(collega)
                aperto_da_user, aperto_da_nome = request.user, name

        # «Aperto il»: data anche retroattiva (segnalazione arrivata prima a voce o via mail).
        aperto_il, errore_data = _data_apertura(request.POST)
        if errore_data:
            return render(request, "tickets/pages/nuovo.html",
                _ctx(tipo_eff=tipo_post, error=errore_data, form_data=request.POST))

        # «Già risolto»: il ticket nasce chiuso, con l'intervento registrato.
        al_volo = None
        if request.POST.get("chiudi_subito") == "1" and _puo_aprire_per_altri(request, tipo_post):
            al_volo, errore_al_volo = _intervento_al_volo(request.POST)
            if al_volo is None:
                return render(request, "tickets/pages/nuovo.html",
                    _ctx(tipo_eff=tipo_post, error=errore_al_volo, form_data=request.POST))

        asset_obj = None
        if asset_id:
            try:
                from assets.models import Asset
                asset_obj = Asset.objects.filter(pk=int(asset_id)).first()
            except (ValueError, TypeError):
                pass

        ticket = Ticket(
            tipo=tipo_post,
            titolo=titolo,
            descrizione=descrizione,
            categoria=categoria,
            priorita=priorita,
            incide_sicurezza=sicurezza,
            asset=asset_obj,
            asset_descrizione_libera=asset_libera,
            mappa_layout=mappa_layout,
            mappa_x=mappa_x,
            mappa_y=mappa_y,
            richiedente_nome=rich_name,
            richiedente_email=rich_email,
            richiedente_legacy_user_id=rich_legacy_id,
            richiedente_user=richiedente_user,
            aperto_da_user=aperto_da_user,
            aperto_da_nome=aperto_da_nome,
            include_in_maintenance_register=tipo_post == TipoTicket.MAN,
        )
        with transaction.atomic():
            ticket.save()
            if al_volo and aperto_il is not None and aperto_il < al_volo["inizio"]:
                # Segnalato prima dell'intervento: l'apertura è la data scritta nel form.
                al_volo["inizio"] = aperto_il
            if al_volo:
                # Una data sola: apertura e chiusura sono quelle del lavoro reale. Il
                # momento della registrazione resta nel log di stato e nell'audit.
                Ticket.objects.filter(pk=ticket.pk).update(created_at=al_volo["inizio"])
                ticket.created_at = al_volo["inizio"]
                with avvisi_ticket.silenzio():
                    chiudi_con_intervento(
                        ticket, nome=name, email=email, lavoro=al_volo["lavoro"], inizio=al_volo["inizio"],
                        fine=al_volo["fine"], ore=al_volo["ore"], nota="Registrato a intervento concluso.",
                        stato_finale=_stato_chiusura(request, ticket),
                    )
                # Chiuso da un tecnico per conto di qualcuno: resta «Risolto» e chi l'ha aperto conferma.
                if ticket.stato == StatoTicket.RISOLTO:
                    avvisi_ticket.stato(ticket, vecchio=StatoTicket.APERTA, nuovo_stato=StatoTicket.RISOLTO, autore_email=email)
                # Niente da gestire: le regole «nuovo ticket» non devono chiamare il
                # team. Se incide sulla sicurezza gli avvisi restano.
                if not sicurezza:
                    _silenzia_automazioni_import(
                        [ticket.pk], motivo="Ticket registrato a intervento concluso: automazioni non eseguite",
                    )
            elif aperto_il is not None:
                # auto_now_add ignora il valore passato: si aggiorna dopo il save.
                Ticket.objects.filter(pk=ticket.pk).update(created_at=aperto_il)
                ticket.created_at = aperto_il
            if not al_volo:
                avvisi_ticket.nuovo(ticket, autore_email=email)
        if al_volo:
            log_action(
                request, "ticket_chiuso_al_volo", "tickets",
                {"ticket": ticket.numero_ticket, "richiedente": rich_name},
            )
        if aperto_da_user is not None:
            log_action(
                request, "ticket_aperto_per_conto_di", "tickets",
                {"ticket": ticket.numero_ticket, "richiedente": rich_name},
            )
        if aperto_il is not None:
            log_action(
                request, "ticket_data_apertura_manuale", "tickets",
                {"ticket": ticket.numero_ticket, "aperto_il": aperto_il.isoformat()},
            )

        # Allegati
        for f in request.FILES.getlist("allegati"):
            TicketAllegato.objects.create(
                ticket=ticket,
                file=f,
                nome_originale=f.name[:255],
                tipo_mime=(f.content_type or "")[:100],
                uploaded_by_nome=name,
            )

        # Push SP (fire-and-forget, non blocca)
        try:
            _push_ticket_to_sharepoint(ticket)
        except Exception:
            pass

        # Conferma visibile nella scheda appena aperta (riquadro con link a «I miei ticket»).
        return redirect(reverse("tickets:detail", kwargs={"pk": ticket.pk}) + "?creato=1")

    ctx = _ctx(form_data=_form_da_querystring(request.GET))
    if not tipo:
        ctx["tessere"] = _tessere_nuovo_ticket(request)
    else:
        ctx["simili"] = _ticket_simili_aperti(request, tipo, (request.GET.get("categoria") or "").strip())
    return render(request, "tickets/pages/nuovo.html", ctx)


# Icone delle tessere «Cosa non va?» per parola chiave nel codice o nell'etichetta della categoria.
_ICONE_CATEGORIA = (
    (("pc", "notebook", "computer"), "💻"), (("stampant", "scanner"), "🖨"), (("rete", "vpn", "connett"), "🌐"),
    (("software", "sistema", "account", "password"), "🔑"), (("telefon",), "📞"), (("server",), "🗄"),
    (("hub",), "🧭"), (("cnc",), "⚙"), (("macchin",), "🏭"), (("struttur", "edific"), "🏢"),
    (("impiant", "elettr", "idraul", "clima"), "💡"), (("sicurezz", "estint", "dpi"), "🧯"),
)


def _icona_categoria(codice: str, etichetta: str, tipo: str) -> str:
    testo = f"{codice} {etichetta}".lower()
    for chiavi, icona in _ICONE_CATEGORIA:
        if any(k in testo for k in chiavi):
            return icona
    return "💻" if tipo == TipoTicket.IT else "🔧"


def _tessere_nuovo_ticket(request) -> list[dict]:
    """Primo passo di «Nuovo ticket»: una tessera per categoria attiva dei tipi che la
    persona può aprire. IT o Manutenzione lo decide la categoria scelta."""
    tessere = []
    for tipo in (TipoTicket.IT, TipoTicket.MAN):
        if not _can_open_tickets(request, tipo):
            continue
        for codice, etichetta in get_categorie(tipo):
            tessere.append({"tipo": tipo, "codice": codice, "etichetta": etichetta,
                            "icona": _icona_categoria(codice, etichetta, tipo)})
    return tessere


def _ticket_simili_aperti(request, tipo: str, categoria: str) -> list:
    """Ticket ancora aperti della persona nella stessa categoria: avviso prima di aprirne un altro."""
    if not categoria:
        return []
    _, email, legacy_id = _legacy_identity(request)
    return list(
        Ticket.objects.filter(q_ticket_propri(request.user, legacy_id, email), tipo=tipo, categoria=categoria,
                              stato__in=(*STATI_APERTI, StatoTicket.RISOLTO))
        .order_by("-created_at")[:3]
    )


def _form_da_querystring(get) -> dict | None:
    """Valori iniziali del form arrivando da un altro modulo (es. «Apri ticket» di una stampante).

    Solo precompilazione: l'utente controlla e invia il form, nessun ticket si crea da un GET.
    """
    titolo = (get.get("titolo") or "").strip()[:300]
    descrizione = (get.get("descrizione") or "").strip()[:4000]
    if not (titolo or descrizione or get.get("categoria") or get.get("asset_libero") or get.get("sicurezza")):
        return None
    priorita = (get.get("priorita") or "").strip().upper()
    return {
        "titolo": titolo,
        "descrizione": descrizione,
        "categoria": (get.get("categoria") or "").strip()[:30],
        "asset_descrizione_libera": (get.get("asset_libero") or "").strip()[:300],
        # Solo «No» si preimposta (segnalazioni software): il «Sì» resta una scelta esplicita.
        "incide_sicurezza": "0" if get.get("sicurezza") == "0" else "",
        "priorita": priorita if priorita in PrioritaTicket.values else PrioritaTicket.MEDIA,
    }


# ---------------------------------------------------------------------------
# Dettaglio ticket (richiedente)
# ---------------------------------------------------------------------------

@login_required
def ticket_detail(request, pk: int):
    ticket = get_object_or_404(Ticket.objects.select_related("richiedente_user"), pk=pk)
    access = _ticket_access_flags(request, ticket)
    is_admin = access["is_admin"]
    is_gestore = access["is_gestore"]
    is_richiedente = access["is_richiedente"]
    if not access["can_view"]:
        return render(request, "core/pages/forbidden.html", status=403)

    commenti = ticket.commenti.all()
    if not (is_gestore or is_admin):
        commenti = commenti.filter(is_interno=False)

    from core.legacy_models import AnagraficaDipendente
    richiedente_anagrafica_id = None
    if ticket.richiedente_user_id:
        richiedente_anagrafica_id = (
            AnagraficaDipendente.objects
            .filter(aliasusername=ticket.richiedente_user.username)
            .values_list("id", flat=True)
            .first()
        )

    allegati = list(ticket.allegati.all())
    appena_creato = request.GET.get("creato") == "1"
    io_nome, io_email = access["name"], access["email"]
    ctx = {
        "percorso":      vista_ticket.percorso(ticket),
        "conversazione": vista_ticket.conversazione(ticket, commenti, allegati, io_nome=io_nome, io_email=io_email),
        "ticket":        ticket,
        "commenti":      commenti,
        "allegati":      allegati,
        "n_da_validare": sum(1 for a in allegati if a.is_da_validare),
        "next_url":      request.path,
        "is_gestore":    is_gestore,
        "is_admin":      is_admin,
        "is_richiedente":is_richiedente,
        "richiedente_anagrafica_id": richiedente_anagrafica_id,
        "azioni_richiedente": _azioni_richiedente(request, ticket, access),
    }
    if ticket.tipo == TipoTicket.MAN and (ticket.asset_id or ticket.mappa_layout_id):
        _, _, legacy_id = _legacy_identity(request)
        ctx.update(_mappa_context(
            request, _get_user_reparto(legacy_id),
            solo_asset=None if ticket.mappa_layout_id and not ticket.asset_id else ticket.asset_id,
            solo_layout=ticket.mappa_layout_id if not ticket.asset_id else None,
        ))
    ctx["appena_creato"] = appena_creato
    return render(request, "tickets/pages/detail.html", ctx)



def _azioni_richiedente(request, ticket: Ticket, access: dict) -> list[str]:
    """Le mosse di chi ha aperto il ticket: «annulla» finché nessuno l'ha preso in carico,
    «conferma»/«riapri» quando il tecnico l'ha segnato risolto."""
    aperto_da_me = bool(ticket.aperto_da_user_id and ticket.aperto_da_user_id == request.user.id)
    if not (access["is_richiedente"] or aperto_da_me):
        return []
    if ticket.stato == StatoTicket.APERTA:
        return ["annulla"]
    if ticket.stato == StatoTicket.RISOLTO:
        return ["conferma", "riapri"]
    return []


@login_required
@require_POST
def ticket_azione_richiedente(request, pk: int):
    """Annulla la richiesta, conferma la risoluzione o riapre: solo chi ha aperto il ticket."""
    ticket = get_object_or_404(Ticket, pk=pk)
    access = _ticket_access_flags(request, ticket)
    azione = (request.POST.get("azione") or "").strip()
    nota = (request.POST.get("nota") or "").strip()[:2000]
    url = _safe_next(request, reverse("tickets:detail", args=[ticket.pk]))
    if azione not in _azioni_richiedente(request, ticket, access):
        if not (access["is_richiedente"] or ticket.aperto_da_user_id == request.user.id):
            return render(request, "core/pages/forbidden.html", status=403)
        messages.error(request, "Questa azione non è più disponibile: lo stato del ticket è cambiato.")
        return redirect(url)

    name, email = access["name"], access["email"]
    if azione == "annulla":
        cambia_stato_ticket(ticket, StatoTicket.ANNULLATO, utente_nome=name, utente_email=email,
                            nota="Annullato dal richiedente." + (f" Motivo: {nota}" if nota else ""))
        testo = "Ho annullato la richiesta." + (f"\n{nota}" if nota else "")
        evento, msg = "ticket_annullato_richiedente", f"Ticket {ticket.numero_ticket} annullato."
    elif azione == "conferma":
        cambia_stato_ticket(ticket, StatoTicket.CHIUSO, utente_nome=name, utente_email=email,
                            nota="Risoluzione confermata dal richiedente.")
        testo = "Confermo: il problema è risolto. Grazie." + (f"\n{nota}" if nota else "")
        evento, msg = "ticket_confermato_richiedente", f"Ticket {ticket.numero_ticket} chiuso: grazie della conferma."
    else:
        if not nota:
            messages.error(request, "Scrivi cosa non funziona ancora: serve al tecnico per riprendere il lavoro.")
            return redirect(url)
        nuovo = StatoTicket.IN_CARICO if (ticket.assegnato_a or ticket.delegato_fornitore_id) else StatoTicket.APERTA
        cambia_stato_ticket(ticket, nuovo, utente_nome=name, utente_email=email,
                            nota=f"Riaperto dal richiedente: {nota}")
        testo = f"Non è risolto, riapro il ticket.\n{nota}"
        evento, msg = "ticket_riaperto_richiedente", f"Ticket {ticket.numero_ticket} riaperto: il team riceve la tua nota."
    TicketCommento.objects.create(ticket=ticket, autore_nome=name, autore_email=email, testo=testo, is_interno=False)
    avvisi_ticket.azione_richiedente(ticket, azione=azione, autore_email=email, nota=nota)
    log_action(request, evento, "tickets", {"ticket": ticket.numero_ticket, "nota": nota[:200]})
    messages.success(request, msg)
    return redirect(url)


@require_POST
@_tickets_gestione_required
def ticket_gestione_data_apertura(request, pk: int):
    """Il gestore corregge la data di apertura (segnalazione arrivata prima del ticket)."""
    ticket = get_object_or_404(Ticket, pk=pk)
    access = _ticket_access_flags(request, ticket)
    if not (access["is_gestore"] or access["is_admin"]):
        return render(request, "core/pages/forbidden.html", status=403)
    url = reverse("tickets:gestione_detail", args=[ticket.pk])
    quando, errore = _data_apertura(request.POST)
    if quando is None:
        messages.error(request, errore or "Indica la nuova data di apertura.")
        return redirect(url)
    if ticket.closed_at and quando > ticket.closed_at:
        messages.error(request, "La data di apertura non può essere dopo la chiusura del ticket.")
        return redirect(url)
    prima = ticket.created_at
    Ticket.objects.filter(pk=ticket.pk).update(created_at=quando)
    TicketCommento.objects.create(
        ticket=ticket, autore_nome=access["name"], autore_email=access["email"], is_interno=True,
        testo=(f"Data di apertura corretta: da {timezone.localtime(prima):%d-%m-%Y %H:%M} "
               f"a {timezone.localtime(quando):%d-%m-%Y %H:%M}."),
    )
    log_action(request, "ticket_data_apertura_corretta", "tickets",
               {"ticket": ticket.numero_ticket, "da": prima.isoformat(), "a": quando.isoformat()})
    messages.success(request, f"Data di apertura aggiornata al {timezone.localtime(quando):%d-%m-%Y %H:%M}.")
    return redirect(url)


@require_POST
@_tickets_gestione_required
def ticket_gestione_rimanda_mail_chiusura(request, pk: int):
    """Il gestore rimanda al richiedente la mail di chiusura (regola automazioni)."""
    from .services.mail_chiusura import rimanda_mail_chiusura

    ticket = get_object_or_404(Ticket, pk=pk)
    access = _ticket_access_flags(request, ticket)
    if not (access["is_gestore"] or access["is_admin"]):
        return render(request, "core/pages/forbidden.html", status=403)
    riuscito, messaggio = rimanda_mail_chiusura(ticket, request.user)
    log_action(request, "ticket_mail_chiusura_rimandata", "tickets",
               {"ticket": ticket.numero_ticket, "esito": "ok" if riuscito else "ko"})
    if riuscito:
        TicketCommento.objects.create(
            ticket=ticket, autore_nome=access["name"], autore_email=access["email"], is_interno=True,
            testo="Mail di chiusura rimandata al richiedente.",
        )
        messages.success(request, messaggio)
    else:
        messages.error(request, messaggio)
    return redirect(reverse("tickets:gestione_detail", args=[ticket.pk]))

@login_required
def ticket_download_allegato(request, allegato_id: int):
    allegato = get_object_or_404(TicketAllegato.objects.select_related("ticket"), pk=allegato_id)
    access = _ticket_access_flags(request, allegato.ticket)
    if not access["can_view"]:
        log_action(
            request,
            "download_allegato",
            "tickets",
            {
                "allegato_id": allegato.id,
                "ticket_id": allegato.ticket_id,
                "esito": "denied",
                "motivo": "permission_denied",
            },
        )
        return render(request, "core/pages/forbidden.html", status=403)
    storage = allegato.file.storage
    if not allegato.file or not allegato.file.name or not storage.exists(allegato.file.name):
        log_action(
            request,
            "download_allegato",
            "tickets",
            {
                "allegato_id": allegato.id,
                "ticket_id": allegato.ticket_id,
                "esito": "not_found",
            },
        )
        return HttpResponse("Allegato non trovato.", status=404)
    content_type = allegato.tipo_mime or mimetypes.guess_type(allegato.nome_originale)[0] or "application/octet-stream"
    log_action(
        request,
        "download_allegato",
        "tickets",
        {
            "allegato_id": allegato.id,
            "ticket_id": allegato.ticket_id,
            "filename": allegato.nome_originale,
            "esito": "success",
        },
    )
    # Anteprima nel browser solo per i tipi che non eseguono script (foto e PDF
    # dei rapportini da validare); tutto il resto resta un download.
    inline = request.GET.get("inline") == "1" and content_type in _INLINE_PREVIEW_MIMES
    return FileResponse(
        storage.open(allegato.file.name, "rb"),
        as_attachment=not inline,
        filename=allegato.nome_originale,
        content_type=content_type,
    )


_INLINE_PREVIEW_MIMES = {"image/jpeg", "image/png", "application/pdf"}


def _safe_next(request, fallback: str) -> str:
    from django.utils.http import url_has_allowed_host_and_scheme

    target = (request.POST.get("next") or "").strip()
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return fallback


def _can_upload_to_ticket(request, ticket: Ticket, access: dict) -> bool:
    """Chi puo' allegare file a un ticket esistente.

    Oltre a richiedente/gestori/admin, sui ticket collegati a un asset puo'
    allegare chiunque possa aprire ticket di quel tipo: e' il caso del capo
    reparto che dal QR della macchina carica il rapportino del tecnico esterno.
    Il file resta comunque DA_VALIDARE finche' il team non lo valida.
    """
    if access["is_richiedente"] or access["is_gestore"] or access["is_admin"]:
        return True
    return bool(ticket.asset_id) and _can_open_tickets(request, ticket.tipo)


@require_POST
@login_required
def ticket_carica_allegati(request, pk: int):
    """Caricamento allegati da pagina web (dettaglio ticket, landing QR autenticata)."""
    from .allegati import AllegatoError, carica_allegato, registra_caricamento, ticket_accetta_allegati

    ticket = get_object_or_404(Ticket, pk=pk)
    access = _ticket_access_flags(request, ticket)
    fallback = reverse("tickets:detail", args=[ticket.pk])
    if access["is_gestore"] or access["is_admin"]:
        fallback = reverse("tickets:gestione_detail", args=[ticket.pk])
    next_url = _safe_next(request, fallback)

    if not _can_upload_to_ticket(request, ticket, access):
        return render(request, "core/pages/forbidden.html", status=403)
    if not ticket_accetta_allegati(ticket):
        messages.error(request, f"Il ticket {ticket.numero_ticket} è chiuso: non accetta nuovi allegati.")
        return redirect(next_url)

    files = request.FILES.getlist("file")[:10]
    if not files:
        messages.error(request, "Seleziona almeno un file da allegare.")
        return redirect(next_url)

    auto_valida = bool(access["is_gestore"] or access["is_admin"])
    caricati = []
    errori = []
    for f in files:
        try:
            caricati.append(
                carica_allegato(
                    ticket,
                    f,
                    caricato_da_nome=access["name"],
                    caricato_da_email=access["email"],
                    tipo_documento=(request.POST.get("tipo_documento") or "").strip().upper(),
                    descrizione=(request.POST.get("descrizione") or "").strip(),
                    da_validare=not auto_valida,
                    allowed_extensions=TICKET_ALLOWED_UPLOAD_EXTENSIONS,
                    allowed_mimes=TICKET_ALLOWED_UPLOAD_MIMES,
                    max_bytes=DOCUMENT_MAX_BYTES,
                )
            )
        except AllegatoError as exc:
            errori.append(f"{getattr(f, 'name', 'file')}: {exc}")

    registra_caricamento(ticket, caricati)
    log_action(
        request,
        "ticket_allegato_caricato",
        "tickets",
        {
            "ticket_id": ticket.pk,
            "numero_ticket": ticket.numero_ticket,
            "allegati": [a.pk for a in caricati],
            "scartati": len(errori),
            "da_validare": not auto_valida,
        },
        oggetto=ticket,
    )
    if caricati:
        msg = f"{len(caricati)} file allegat{'o' if len(caricati) == 1 else 'i'} a {ticket.numero_ticket}."
        if not auto_valida:
            msg += f" Il team gestore {'lo' if len(caricati) == 1 else 'li'} validerà a breve."
        messages.success(request, msg)
    for err in errori:
        messages.error(request, err)
    return redirect(next_url)


@require_POST
@_tickets_gestione_required
def ticket_valida_allegato(request, allegato_id: int):
    """Validazione (o rifiuto motivato) di un allegato da parte del team gestore."""
    from .allegati import AllegatoError, valida_allegato

    allegato = get_object_or_404(TicketAllegato.objects.select_related("ticket"), pk=allegato_id)
    ticket = allegato.ticket
    access = _ticket_access_flags(request, ticket)
    if not (access["is_gestore"] or access["is_admin"]):
        return render(request, "core/pages/forbidden.html", status=403)
    next_url = _safe_next(request, reverse("tickets:gestione_detail", args=[ticket.pk]) + "#allegati")

    esito = (request.POST.get("esito") or "").strip().upper()
    nota = (request.POST.get("nota") or "").strip()
    stato_prima = allegato.stato_validazione
    try:
        valida_allegato(allegato, esito=esito, nome=access["name"], email=access["email"], nota=nota)
    except AllegatoError as exc:
        messages.error(request, str(exc))
        return redirect(next_url)
    log_action(
        request,
        "ticket_allegato_validazione",
        "tickets",
        {
            "ticket_id": ticket.pk,
            "allegato_id": allegato.pk,
            "da": stato_prima,
            "a": allegato.stato_validazione,
            "nota": nota[:200],
        },
        oggetto=ticket,
    )
    messages.success(request, f"Allegato «{allegato.nome_originale}» {allegato.label_stato_validazione.lower()}.")
    return redirect(next_url)


@login_required
def ticket_pdf(request, pk: int):
    ticket = get_object_or_404(Ticket, pk=pk)
    access = _ticket_access_flags(request, ticket)
    if not access["can_view"]:
        return render(request, "core/pages/forbidden.html", status=403)

    include_internal = bool(access["is_gestore"] or access["is_admin"])
    commenti = ticket.commenti.all()
    if not include_internal:
        commenti = commenti.filter(is_interno=False)

    return _ticket_pdf_response(
        ticket,
        commenti=list(commenti),
        allegati=list(ticket.allegati.all()),
        include_internal=include_internal,
    )


# ---------------------------------------------------------------------------
# Gestione lista (team)
# ---------------------------------------------------------------------------

@_tickets_gestione_required
def ticket_gestione_list(request):
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin    = bool(legacy_user and is_legacy_admin(legacy_user))

    # ── Vista predefinita: tab IT/MAN/TUTTI ──
    # Priorità: parametro GET esplicito > sessione > auto-detect da ACL
    tipo_f = request.GET.get("tipo", "").strip().upper()
    if tipo_f in (TipoTicket.IT, TipoTicket.MAN, "TUTTI"):
        if tipo_f == "TUTTI":
            tipo_f = ""
        request.session["tkt_gestione_default_tipo"] = tipo_f
    else:
        # Recupera da sessione
        tipo_f = request.session.get("tkt_gestione_default_tipo", None)
        if tipo_f is None:
            # Auto-detect: se gestore solo di un tipo, predisponi quello
            can_it  = _can_manage_tickets(request, TipoTicket.IT)
            can_man = _can_manage_tickets(request, TipoTicket.MAN)
            if can_it and not can_man:
                tipo_f = TipoTicket.IT
            elif can_man and not can_it:
                tipo_f = TipoTicket.MAN
            else:
                tipo_f = ""
            request.session["tkt_gestione_default_tipo"] = tipo_f

    stato_f    = request.GET.get("stato", "").strip().upper()
    prio_f     = request.GET.get("priorita", "").strip().upper()
    cerca_f    = request.GET.get("q", "").strip()
    ass_f      = request.GET.get("assegnato", "").strip()
    asset_f    = request.GET.get("asset", "").strip()
    cat_f      = request.GET.get("categoria", "").strip()
    data_da_f  = request.GET.get("data_da", "").strip()
    data_a_f   = request.GET.get("data_a", "").strip()
    sicurezza_f  = request.GET.get("sicurezza", "").strip()
    ricorrente_f = request.GET.get("ricorrente", "").strip()
    ordine_f     = request.GET.get("ordine", "").strip()
    allegati_f   = request.GET.get("allegati", "").strip()
    vista_f      = request.GET.get("vista", "").strip()
    # ``vista=tutti`` (senza scheda propria): ogni stato, per i KPI «totali» che arrivano da altre pagine.
    if vista_f not in VISTE_GESTIONE and vista_f != "tutti":
        vista_f = "fare"
    # Filtri dei KPI cliccabili del cruscotto asset: restringono soltanto l'elenco
    # che il gestore vede già, con le stesse funzioni che calcolano le tessere.
    registro_f = request.GET.get("registro", "").strip().lower()
    if registro_f not in ("1", "asset"):
        registro_f = ""
    urgenza_f = "1" if request.GET.get("urgenza", "").strip() == "1" else ""
    famiglia_f = None
    famiglia_label = ""
    famiglia_raw = request.GET.get("famiglia", "").strip()
    if famiglia_raw.isdigit():
        from assets.models import AssetCategory

        _famiglia = AssetCategory.objects.filter(pk=int(famiglia_raw), is_active=True).first()
        if _famiglia:
            famiglia_f, famiglia_label = _famiglia.pk, _famiglia.label

    def _data_get(nome: str):
        try:
            return datetime.strptime(request.GET.get(nome, "").strip(), "%Y-%m-%d").date()
        except ValueError:
            return None

    # Dalla scheda dipendente: i ticket chiesti da una persona (id utente, come nel conteggio).
    richiedente_raw = request.GET.get("richiedente", "").strip()
    richiedente_f = int(richiedente_raw) if richiedente_raw.isdigit() and len(richiedente_raw) < 10 else None
    chiusi_dal_f = _data_get("chiusi_dal")
    chiusi_al_f = _data_get("chiusi_al")
    # Un filtro esplicito di stato (link da cruscotti e filtri) vale più della vista.
    vista_attiva = "" if (stato_f or allegati_f) else vista_f
    nome_io, email_io, _legacy_io = _legacy_identity(request)
    miei_q = _q_miei(nome_io, email_io)

    def _q_vista(codice: str) -> Q:
        if codice == "tutti":
            return Q()
        if codice == "miei":
            # Anche i risolti in attesa della conferma di chi ha aperto il ticket.
            return Q(stato__in=(*STATI_APERTI, StatoTicket.RISOLTO)) & miei_q
        if codice == "liberi":
            return Q(stato__in=STATI_APERTI, assegnato_a="", delegato_fornitore__isnull=True)
        if codice == "chiusi":
            return ~Q(stato__in=STATI_APERTI)
        return Q(stato__in=STATI_APERTI)

    _priority_order = Case(
        When(priorita="URGENTE", then=Value(0)),
        When(priorita="ALTA",    then=Value(1)),
        When(priorita="MEDIA",   then=Value(2)),
        When(priorita="BASSA",   then=Value(3)),
        default=Value(4),
        output_field=IntegerField(),
    )
    _stato_order = Case(
        When(stato="APERTA",    then=Value(0)),
        When(stato="IN_CARICO", then=Value(1)),
        When(stato="RISOLTO",   then=Value(2)),
        When(stato="CHIUSO",    then=Value(3)),
        When(stato="ANNULLATO", then=Value(4)),
        default=Value(5),
        output_field=IntegerField(),
    )

    def _apply_filters(qs):
        if stato_f in dict(StatoTicket.choices):
            qs = qs.filter(stato=stato_f)
        if prio_f in dict(PrioritaTicket.choices):
            qs = qs.filter(priorita=prio_f)
        if cerca_f:
            qs = qs.filter(
                Q(titolo__icontains=cerca_f) |
                Q(numero_ticket__icontains=cerca_f) |
                Q(richiedente_nome__icontains=cerca_f)
            )
        if ass_f:
            qs = qs.filter(assegnato_a="") if ass_f == "__none__" else qs.filter(assegnato_a__icontains=ass_f)
        if asset_f:
            qs = qs.filter(
                Q(asset__name__icontains=asset_f) |
                Q(asset__asset_tag__icontains=asset_f) |
                Q(asset__internal_number__icontains=asset_f) |
                Q(asset_descrizione_libera__icontains=asset_f)
            )
        if cat_f:
            qs = qs.filter(categoria=cat_f)
        if sicurezza_f == "1":
            qs = qs.filter(incide_sicurezza=True)
        if ricorrente_f == "1":
            qs = qs.filter(ricorrente=True)
        if allegati_f == "da_validare":
            qs = qs.filter(n_allegati_da_validare__gt=0)
        if registro_f == "asset":
            from assets.services.dashboard_kpi import filtra_ticket_man_cruscotto

            qs = filtra_ticket_man_cruscotto(qs, request, famiglia_f)
        else:
            if registro_f == "1":
                qs = qs.filter(tipo=TipoTicket.MAN, include_in_maintenance_register=True)
            if famiglia_f:
                qs = qs.filter(asset__asset_category_id=famiglia_f)
        if richiedente_f:
            qs = qs.filter(richiedente_legacy_user_id=richiedente_f)
        if urgenza_f:
            from assets.services.dashboard_kpi import q_segnalazione_urgente

            qs = qs.filter(q_segnalazione_urgente())
        if chiusi_dal_f or chiusi_al_f:
            # «Chiusi nel periodo»: chiusi o risolti, per data di chiusura.
            qs = qs.filter(stato__in=(StatoTicket.CHIUSO, StatoTicket.RISOLTO))
            if chiusi_dal_f:
                qs = qs.filter(closed_at__date__gte=chiusi_dal_f)
            if chiusi_al_f:
                qs = qs.filter(closed_at__date__lte=chiusi_al_f)
        if data_da_f:
            try:
                qs = qs.filter(created_at__date__gte=datetime.strptime(data_da_f, "%Y-%m-%d").date())
            except ValueError:
                pass
        if data_a_f:
            try:
                qs = qs.filter(created_at__date__lte=datetime.strptime(data_a_f, "%Y-%m-%d").date())
            except ValueError:
                pass
        # Ordinamento
        if ordine_f == "priorita":
            return qs.annotate(_po=_priority_order).order_by("_po", "-created_at")
        elif ordine_f == "stato":
            return qs.annotate(_so=_stato_order).order_by("_so", "-created_at")
        elif ordine_f == "assegnato":
            return qs.order_by("assegnato_a", "-created_at")
        elif ordine_f == "apertura_asc":
            return qs.order_by("created_at")
        elif ordine_f == "apertura_desc" or not vista_attiva:
            return qs.order_by("-created_at")
        elif vista_attiva == "chiusi":
            return qs.order_by("-closed_at", "-created_at")
        # Lista di lavoro: prima gli urgenti, a pari priorità il più vecchio; in fondo
        # i risolti che aspettano la conferma (non c'è più niente da fare).
        _da_confermare = Case(When(stato=StatoTicket.RISOLTO, then=Value(1)), default=Value(0),
                              output_field=IntegerField())
        return qs.annotate(_po=_priority_order, _dc=_da_confermare).order_by("_dc", "_po", "created_at")

    from core.legacy_models import AnagraficaDipendente
    from .allegati import subquery_conteggio_allegati
    from .models import StatoValidazioneAllegato

    base = Ticket.objects.select_related("asset", "richiedente_user").annotate(
        richiedente_anagrafica_id=Subquery(
            AnagraficaDipendente.objects.filter(
                aliasusername=OuterRef("richiedente_user__username")
            ).values("id")[:1]
        ),
        n_allegati_da_validare=subquery_conteggio_allegati(StatoValidazioneAllegato.DA_VALIDARE),
        e_mio=Case(When(miei_q, then=Value(True)), default=Value(False), output_field=BooleanField()),
    )
    # Ogni team vede solo i ticket del tipo che gestisce: chi gestisce l'IT non
    # gestisce per questo la manutenzione (e viceversa).
    can_it = is_admin or _can_manage_tickets(request, TipoTicket.IT)
    can_man = is_admin or _can_manage_tickets(request, TipoTicket.MAN)
    mostra_it = can_it and tipo_f in ("", TipoTicket.IT)
    mostra_man = can_man and tipo_f in ("", TipoTicket.MAN)
    tipi_mostrati = [t for t, ok in ((TipoTicket.IT, mostra_it), (TipoTicket.MAN, mostra_man)) if ok]

    tickets_lista = None
    if tipi_mostrati:
        qs_lista = base.filter(tipo__in=tipi_mostrati)
        if vista_attiva:
            qs_lista = qs_lista.filter(_q_vista(vista_attiva))
        tickets_lista = _apply_filters(qs_lista)

    # Stessi filtri dell'elenco, così il numero sulla vista è quello delle righe.
    parametri_viste = request.GET.copy()
    for chiave in ("vista", "stato", "allegati"):
        parametri_viste.pop(chiave, None)
    parametri_viste["tipo"] = tipo_f or "TUTTI"
    base_viste = _apply_filters(base.filter(tipo__in=tipi_mostrati))
    viste_gestione = [
        {
            "codice": codice,
            "etichetta": etichetta,
            "conta": base_viste.filter(_q_vista(codice)).count(),
            "attiva": codice == vista_attiva,
            "url": f"?{parametri_viste.urlencode()}&vista={codice}",
        }
        for codice, etichetta in VISTE_GESTIONE.items()
    ]

    # Bacheca o elenco: scelta ricordata in sessione; i link filtrati dei cruscotti
    # (stato, allegati, registro, vista…) aprono sempre l'elenco, che li mostra tutti.
    mostra_f = request.GET.get("mostra", "").strip()
    if mostra_f in ("bacheca", "elenco"):
        request.session["tkt_gestione_mostra"] = mostra_f
    else:
        mostra_f = request.session.get("tkt_gestione_mostra", "bacheca")
    filtri_elenco = (stato_f, prio_f, ass_f, asset_f, cat_f, data_da_f, data_a_f, ricorrente_f, ordine_f,
                     allegati_f, registro_f, urgenza_f, famiglia_f, richiedente_f, chiusi_dal_f, chiusi_al_f)
    if any(filtri_elenco) or "vista" in request.GET:
        mostra_f = "elenco"
    bacheca = None
    if mostra_f == "bacheca" and tipi_mostrati:
        bacheca = _bacheca_gestione(_apply_filters(base.filter(tipo__in=tipi_mostrati)), miei_q)

    # KPI sui soli tipi che l'utente gestisce (come le liste sotto): un gestore
    # solo IT non deve contare i ticket di manutenzione.
    kpi_qs = Ticket.objects.filter(tipo__in=[t for t, ok in ((TipoTicket.IT, can_it), (TipoTicket.MAN, can_man)) if ok])
    ctx = {
        "is_gestore":    True,
        "mostra":        mostra_f,
        "bacheca":       bacheca,
        "tickets_lista": tickets_lista,
        "tabella_id":    (tipo_f or "tutti").lower(),
        "tab_attivo":    tipo_f or "TUTTI",
        "viste_gestione": viste_gestione,
        "filtro_vista":   vista_f,
        "is_admin":      is_admin,
        "stati":         StatoTicket.choices,
        "priorita_list": PrioritaTicket.choices,
        "filtro_stato":    stato_f,
        "filtro_prio":     prio_f,
        "filtro_cerca":    cerca_f,
        "filtro_ass":      ass_f,
        "filtro_asset":    asset_f,
        "filtro_cat":      cat_f,
        "filtro_data_da":  data_da_f,
        "filtro_data_a":   data_a_f,
        "filtro_sicurezza":  sicurezza_f,
        "filtro_ricorrente": ricorrente_f,
        "filtro_ordine":     ordine_f,
        "filtro_allegati":   allegati_f,
        "filtro_registro":   registro_f,
        "filtro_urgenza":    urgenza_f,
        "filtro_richiedente": richiedente_f or "",
        "filtro_famiglia":   famiglia_f or "",
        "filtro_chiusi_dal": chiusi_dal_f.isoformat() if chiusi_dal_f else "",
        "filtro_chiusi_al":  chiusi_al_f.isoformat() if chiusi_al_f else "",
        # Etichette dei filtri arrivati dai cruscotti (non hanno un campo nel modulo).
        "filtri_cruscotto": [
            etichetta for attivo, etichetta in (
                (registro_f == "1", "solo registro manutenzione"),
                (registro_f == "asset", "registro manutenzione, asset non dismessi"),
                (famiglia_f, f"famiglia {famiglia_label}"),
                (urgenza_f, "urgenti (priorità alta/urgente o sicurezza)"),
                (richiedente_f, "ticket chiesti da una sola persona"),
                (vista_f == "tutti" and not stato_f, "tutti gli stati"),
                (chiusi_dal_f, f"chiusi dal {chiusi_dal_f:%d/%m/%Y}" if chiusi_dal_f else ""),
                (chiusi_al_f, f"chiusi fino al {chiusi_al_f:%d/%m/%Y}" if chiusi_al_f else ""),
            ) if attivo
        ],
        # Ticket (non allegati) dei tipi mostrati con almeno un allegato da validare:
        # lo stesso insieme che la tessera apre con ?allegati=da_validare.
        # Prima contava gli allegati di tutti i tipi gestiti, e il numero non
        # coincideva con le righe dell'elenco filtrato.
        "n_allegati_da_validare": base.filter(
            tipo__in=tipi_mostrati, n_allegati_da_validare__gt=0,
        ).count() if tipi_mostrati else 0,
        "categorie_it":    get_categorie(TipoTicket.IT),
        "categorie_man":   get_categorie(TipoTicket.MAN),
        "n_aperte":    kpi_qs.filter(stato=StatoTicket.APERTA).count(),
        "n_in_carico": kpi_qs.filter(stato=StatoTicket.IN_CARICO).count(),
        "n_urgenti":   kpi_qs.filter(priorita=PrioritaTicket.URGENTE, stato__in=[StatoTicket.APERTA, StatoTicket.IN_CARICO]).count(),
        "n_risolti":   kpi_qs.filter(stato=StatoTicket.RISOLTO).count(),
    }
    return render(request, "tickets/pages/gestione_list.html", ctx)


# Soglie dell'etichetta di scadenza in bacheca (ore di calendario che mancano).
SCADENZA_ROSSA_ORE = 2
SCADENZA_ARANCIO_ORE = 8
# Finestra del tempo medio di presa in carico mostrato sopra la bacheca.
PRESA_MEDIA_GIORNI = 30


def _etichetta_scadenza(t, adesso) -> tuple[str, str, object]:
    """(testo, classe, scadenza) per la scheda: presa in carico per i liberi,
    risoluzione per gli altri; in attesa e da confermare non hanno scadenza attiva."""
    if t.stato == StatoTicket.RISOLTO:
        return ("da confermare", "g", None)
    if t.stato == StatoTicket.IN_ATTESA:
        return ("in attesa", "g", None)
    libero = not t.assegnato_a and not t.delegato_fornitore_id
    scadenza = t.sla_scadenza_risposta if libero else t.sla_scadenza_risoluzione
    if scadenza is None:
        return ("", "g", None)
    ore = (scadenza - adesso).total_seconds() / 3600
    cosa = "presa in carico" if libero else "risoluzione"
    if ore < 0:
        testo = f"{cosa} scaduta da {_durata_breve(-ore)}"
        return (testo, "r", scadenza)
    if ore < 24:
        testo = f"{cosa} entro {_durata_breve(ore)}"
    else:
        testo = f"{cosa} entro il {timezone.localtime(scadenza):%d/%m}"
    return (testo, "r" if ore < SCADENZA_ROSSA_ORE else ("o" if ore < SCADENZA_ARANCIO_ORE else "g"), scadenza)


def _durata_breve(ore: float) -> str:
    if ore < 1:
        return f"{max(1, round(ore * 60))} min"
    if ore < 48:
        return f"{round(ore)} h"
    return f"{round(ore / 24)} giorni"


def _bacheca_gestione(qs, miei_q) -> dict:
    """Colonne della bacheca dei tecnici, ordinate per scadenza (prima quelle più vicine)."""
    adesso = timezone.now()
    righe = list(qs.filter(stato__in=(*STATI_APERTI, StatoTicket.RISOLTO)).select_related("delegato_fornitore"))
    colonne = {"liberi": [], "miei": [], "altri": [], "attesa": [], "confermare": []}
    for t in righe:
        t.sla_txt, t.sla_cls, t.scadenza = _etichetta_scadenza(t, adesso)
        if t.stato == StatoTicket.RISOLTO:
            colonne["confermare"].append(t)
        elif t.stato == StatoTicket.IN_ATTESA:
            colonne["attesa"].append(t)
        elif not t.assegnato_a and not t.delegato_fornitore_id:
            colonne["liberi"].append(t)
        elif t.e_mio:
            colonne["miei"].append(t)
        else:
            colonne["altri"].append(t)
    lontano = adesso + timedelta(days=3650)
    for chiave, lista in colonne.items():
        if chiave in ("attesa", "confermare"):
            lista.sort(key=lambda t: t.updated_at or adesso)
        else:
            lista.sort(key=lambda t: (t.scadenza or lontano, t.created_at))
    da = adesso - timedelta(days=PRESA_MEDIA_GIORNI)
    tempi = [
        (presa - aperto).total_seconds()
        for aperto, presa in qs.filter(data_presa_in_carico__gte=da).values_list("created_at", "data_presa_in_carico")[:2000]
        if aperto and presa and presa >= aperto
    ]
    media = sum(tempi) / len(tempi) / 3600 if tempi else None
    return {
        "colonne": [
            ("Da prendere", colonne["liberi"]), ("In lavorazione · miei", colonne["miei"]),
            ("In lavorazione · altri", colonne["altri"]), ("In attesa", colonne["attesa"]),
            ("Da confermare", colonne["confermare"]),
        ],
        "n_critici": sum(1 for t in righe if t.sla_cls == "r"),
        "n_liberi": len(colonne["liberi"]),
        "n_miei": len(colonne["miei"]),
        "presa_media": _durata_breve(media) if media is not None else "",
        "presa_media_giorni": PRESA_MEDIA_GIORNI,
    }


# ---------------------------------------------------------------------------
# Gestione dettaglio (team)
# ---------------------------------------------------------------------------

@_tickets_gestione_required
def ticket_gestione_detail(request, pk: int):
    ticket = get_object_or_404(Ticket.objects.select_related("richiedente_user"), pk=pk)
    name, email, legacy_id = _legacy_identity(request)
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin    = bool(legacy_user and is_legacy_admin(legacy_user))

    # SEC: il decoratore garantisce solo "gestore di almeno un tipo". Il dettaglio
    # gestione (note interne, dati richiedente, costi) deve essere visibile solo al
    # gestore del TIPO specifico (o admin), non a un gestore di un altro tipo.
    if not (is_admin or _can_manage_tickets(request, ticket.tipo)):
        return render(request, "core/pages/forbidden.html", status=403)

    cfg         = TicketImpostazioni.get_or_create_for(ticket.tipo)
    fornitori   = _get_fornitori_for_select()
    commenti    = ticket.commenti.all()
    allegati    = list(ticket.allegati.all())
    interventi  = ticket.interventi.all()
    stato_log   = ticket.stato_log.all()

    reparto          = _get_user_reparto(legacy_id)
    my_assets, my_assets_label = _get_my_assets(legacy_id, name, reparto, ticket.tipo,
                                                _anagrafica_id(request))

    # Workorder generati da questo ticket
    workorders_generati = ticket.workorders_generati.select_related("asset", "supplier").all()

    # Costi totali interventi
    costo_manodopera_tot = sum(
        float(i.costo_manodopera_eur) for i in interventi if i.costo_manodopera_eur
    )
    costo_materiali_tot = sum(
        float(i.materiali_costo_eur) for i in interventi if i.materiali_costo_eur
    )

    from core.legacy_models import AnagraficaDipendente
    richiedente_anagrafica_id = None
    if ticket.richiedente_user_id:
        richiedente_anagrafica_id = (
            AnagraficaDipendente.objects
            .filter(aliasusername=ticket.richiedente_user.username)
            .values_list("id", flat=True)
            .first()
        )

    ctx = {
        "ticket":           ticket,
        "commenti":         commenti,
        "allegati":         allegati,
        "n_da_validare":    sum(1 for a in allegati if a.is_da_validare),
        "next_url":         request.path,
        "cfg":              cfg,
        "stati":            StatoTicket.choices,
        "fornitori":        fornitori,
        "is_admin":         is_admin,
        "current_user_name":  name,
        "current_user_email": email,
        "assets_list":      _get_assets_for_select(),
        "my_assets_list":   my_assets,
        "my_assets_label":  my_assets_label,
        # Analytics
        "interventi":       interventi,
        "stato_log":        stato_log,
        "activity_feed":    _build_ticket_activity_feed(ticket),
        "tipo_fermo_choices": TipoFermo.choices,
        "esito_intervento_choices": EsitoIntervento.choices,
        # Manutenzione / costi
        "workorders_generati":   workorders_generati,
        "costo_manodopera_tot":  round(costo_manodopera_tot, 2) if costo_manodopera_tot else None,
        "costo_materiali_tot":   round(costo_materiali_tot, 2) if costo_materiali_tot else None,
        "costo_totale":          round(costo_manodopera_tot + costo_materiali_tot, 2) if (costo_manodopera_tot or costo_materiali_tot) else None,
        "richiedente_anagrafica_id": richiedente_anagrafica_id,
        "e_mio":            _e_mio(ticket, name, email),
        "puo_risolvere":    ticket.stato in STATI_APERTI,
        "ore_proposte":     _ore_proposte(ticket),
        "risposte_rapide":  RISPOSTE_RAPIDE,
        "apri_risolvi":     request.GET.get("azione") == "risolvi",
        "appena_chiuso":    request.GET.get("chiuso") == "1" and ticket.stato in (StatoTicket.CHIUSO, StatoTicket.RISOLTO),
        # Chiude davvero solo chi ha aperto il ticket; per gli altri «Risolto», da confermare.
        "chiude_davvero":   _stato_chiusura(request, ticket, gestore=True) == StatoTicket.CHIUSO,
    }
    if ctx["appena_chiuso"]:
        ctx["prossimo"] = _prossimo_ticket(ticket, name, email)
    if ticket.tipo == TipoTicket.MAN:
        ctx.update(_mappa_context(request, reparto))
    adesso = timezone.now()
    sla_txt, sla_cls, sla_scad = _etichetta_scadenza(ticket, adesso)
    ctx.update({
        "is_gestore":    True,
        "percorso":      vista_ticket.percorso(ticket, etichette=("Aperto", "Preso in carico", "In lavorazione", "Risolto", "Confermato")),
        "conversazione": vista_ticket.conversazione(ticket, commenti, allegati, io_nome=name, io_email=email),
        "sla_txt": sla_txt, "sla_cls": sla_cls,
        "sla_risposta": ticket.sla_scadenza_risposta,
        "sla_risoluzione": ticket.sla_scadenza_risoluzione,
        "storico_asset": _storico_asset(ticket),
        "storico_mesi": STORICO_ASSET_MESI,
    })
    return render(request, "tickets/pages/gestione_detail.html", ctx)


# Finestra dei «ticket sulla stessa macchina» nella scheda di gestione.
STORICO_ASSET_MESI = 12


def _storico_asset(ticket: Ticket) -> dict | None:
    """Altri ticket sullo stesso asset negli ultimi 12 mesi (solo asset da catalogo)."""
    if not ticket.asset_id:
        return None
    da = timezone.now() - timedelta(days=30 * STORICO_ASSET_MESI)
    altri = Ticket.objects.filter(asset_id=ticket.asset_id, created_at__gte=da).exclude(pk=ticket.pk).order_by("-created_at")
    return {"n": altri.count(), "ultimi": list(altri[:3])}


# ---------------------------------------------------------------------------
# Impostazioni admin
# ---------------------------------------------------------------------------

def _can_manage_settings(request) -> bool:
    """Gate dell'area impostazioni tickets.

    Additivo: superuser, admin legacy o il grant canonico
    `tickets.impostazioni.manage` (concedibile da /admin-portale/acl-canonico/,
    fail-closed). Prima era `is_legacy_admin` puro — vero solo per il ruolo
    "admin" e senza bypass superuser.
    """
    if getattr(request.user, "is_superuser", False):
        return True
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user and is_legacy_admin(legacy_user):
        return True
    from .acl_bootstrap import PERM_IMPOSTAZIONI_MANAGE
    return request_has_permission_code(request, PERM_IMPOSTAZIONI_MANAGE)


@login_required
def ticket_impostazioni(request):
    if not _can_manage_settings(request):
        return render(request, "core/pages/forbidden.html", status=403)

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        redirect_target = redirect("tickets:impostazioni")

        if action in {"add_categoria_ticket", "toggle_categoria_ticket", "delete_categoria_ticket"}:
            if action == "add_categoria_ticket":
                tipo = (request.POST.get("cat_tipo") or "").strip()
                codice = (request.POST.get("cat_codice") or "").strip().upper().replace(" ", "_")[:30]
                etichetta = (request.POST.get("cat_etichetta") or "").strip()[:100]
                ordine = _int_or_none(request.POST.get("cat_ordine")) or 0
                if tipo in (TipoTicket.IT, TipoTicket.MAN) and codice and etichetta:
                    _, created = CategoriaTicket.objects.get_or_create(
                        codice=codice,
                        defaults={
                            "tipo": tipo,
                            "etichetta": etichetta,
                            "ordine": ordine,
                            "attivo": True,
                        },
                    )
                    if created:
                        log_action(request, "add_categoria_ticket", "tickets", {"tipo": tipo, "codice": codice})
                        messages.success(request, f"Categoria '{etichetta}' aggiunta.")
                    else:
                        messages.warning(request, f"Codice '{codice}' gia esistente.")
                else:
                    messages.error(request, "Dati categoria mancanti o non validi.")
                return redirect_target

            cat_id = _int_or_none(request.POST.get("cat_id"))
            cat = CategoriaTicket.objects.filter(pk=cat_id).first() if cat_id else None
            if cat is None:
                messages.error(request, "Categoria ticket non trovata.")
                return redirect_target

            if action == "toggle_categoria_ticket":
                cat.attivo = not cat.attivo
                cat.save(update_fields=["attivo"])
                log_action(
                    request,
                    "toggle_categoria_ticket",
                    "tickets",
                    {"id": cat.pk, "attivo": cat.attivo},
                )
                messages.success(
                    request,
                    f"Categoria '{cat.etichetta}' {'attivata' if cat.attivo else 'disattivata'}.",
                )
                return redirect_target

            in_use = Ticket.objects.filter(categoria=cat.codice).exists()
            if in_use:
                messages.error(
                    request,
                    f"Impossibile eliminare '{cat.etichetta}': e usata da ticket esistenti. Disattivala.",
                )
                return redirect_target
            cat_label = cat.etichetta
            cat_id_value = cat.pk
            cat.delete()
            log_action(request, "delete_categoria_ticket", "tickets", {"id": cat_id_value})
            messages.success(request, f"Categoria '{cat_label}' eliminata.")
            return redirect_target

        if action == "save_chiusura_auto":
            valori = {}
            for tipo in (TipoTicket.MAN, TipoTicket.IT):
                giorni = _int_or_none(request.POST.get(f"chiusura_auto_{tipo.lower()}")) or 0
                giorni = max(0, min(giorni, 365))
                cfg = TicketImpostazioni.get_or_create_for(tipo)
                if cfg.chiusura_auto_giorni != giorni:
                    cfg.chiusura_auto_giorni = giorni
                    cfg.save(update_fields=["chiusura_auto_giorni", "updated_at"])
                valori[tipo] = giorni
            log_action(request, "save_ticket_chiusura_auto", "tickets", valori)
            messages.success(request, "Chiusura automatica dei ticket risolti salvata.")
            return redirect_target

        if action == "save_mappa_config":
            from assets.models import PlantLayout
            cfg = TicketImpostazioni.get_or_create_for(TipoTicket.MAN)
            modalita = (request.POST.get("mappa_reparto_da") or "").strip()
            if modalita in dict(TicketImpostazioni.MAPPA_REPARTO_CHOICES):
                cfg.mappa_reparto_da = modalita
                cfg.save(update_fields=["mappa_reparto_da", "updated_at"])
            planimetrie = {
                c.casefold(): c for c in PlantLayout.objects.filter(is_active=True).values_list("category", flat=True)
            }
            cambiate = 0
            for cat in CategoriaTicket.objects.filter(tipo=TipoTicket.MAN):
                scelta = (request.POST.get(f"planimetria_{cat.pk}") or "").strip()
                scelta = planimetrie.get(scelta.casefold(), "") if scelta else ""
                if scelta != cat.planimetria:
                    cat.planimetria = scelta
                    cat.save(update_fields=["planimetria"])
                    cambiate += 1
            log_action(request, "save_ticket_mappa_config", "tickets",
                       {"mappa_reparto_da": cfg.mappa_reparto_da, "categorie_cambiate": cambiate})
            messages.success(request, "Impostazioni della mappa salvate.")
            return redirect_target

        if action == "save_escalation_config":
            from tickets.escalation_config import save_escalation_config
            attivo = (request.POST.get("esc_attivo") or "").strip().lower() in {"1", "on", "true", "si"}
            soglia = _int_or_none(request.POST.get("esc_soglia_ore")) or 0
            ora = _int_or_none(request.POST.get("esc_ora_invio"))
            ora = ora if ora is not None else 8
            ok = save_escalation_config(attivo=attivo, soglia_ore=soglia, ora_invio=ora)
            log_action(request, "save_ticket_escalation_config", "tickets",
                       {"attivo": attivo, "soglia_ore": soglia, "ora_invio": ora})
            if ok:
                messages.success(request, "Configurazione escalation ticket salvata.")
            else:
                messages.error(request, "Salvataggio escalation parzialmente fallito.")
            return redirect_target

        if action == "save_sla_orario":
            # Orario di lavoro in cui contano le ore SLA (audit P11).
            from tickets.sla import salva_orario_sla
            inizio = _int_or_none(request.POST.get("sla_ora_inizio"))
            fine = _int_or_none(request.POST.get("sla_ora_fine"))
            if inizio is None or fine is None or not salva_orario_sla(inizio, fine):
                messages.error(request, "Orario SLA non valido: l'ora di fine deve venire dopo quella di inizio (ore 0-24).")
                return redirect_target
            log_action(request, "save_ticket_sla_orario", "tickets", {"ora_inizio": inizio, "ora_fine": fine})
            messages.success(request, f"Orario SLA salvato: dalle {inizio} alle {fine}, da lunedì a venerdì.")
            return redirect_target

    cfg_it  = TicketImpostazioni.get_or_create_for(TipoTicket.IT)
    cfg_man = TicketImpostazioni.get_or_create_for(TipoTicket.MAN)

    cutoff = tz_now() - timedelta(days=90)
    top_cause = list(
        Ticket.objects
        .filter(ricorrente=True, causa_radice__gt="", created_at__gte=cutoff)
        .values("causa_radice")
        .annotate(n=Count("id"))
        .order_by("-n")[:5]
    )

    from tickets.escalation_config import get_escalation_config

    ctx = {
        "cfg_it":  cfg_it,
        "cfg_man": cfg_man,
        "sp_man_stato": _sp_man_stato(),
        "escalation_cfg": get_escalation_config(),
        "sla_orario": _sla_orario_context(),
        "tipi":    TipoTicket.choices,
        "categorie_it":  get_categorie(TipoTicket.IT),
        "categorie_man": get_categorie(TipoTicket.MAN),
        "categorie_ticket_it": list(
            CategoriaTicket.objects.filter(tipo=TipoTicket.IT).order_by("ordine", "etichetta")
        ),
        "categorie_ticket_man": list(
            CategoriaTicket.objects.filter(tipo=TipoTicket.MAN).order_by("ordine", "etichetta")
        ),
        "top_cause": top_cause,
        "mappa_choices": TicketImpostazioni.MAPPA_REPARTO_CHOICES,
        **_mappa_impostazioni(),
    }
    return render(request, "tickets/pages/impostazioni.html", ctx)


def _mappa_impostazioni() -> dict:
    """Planimetrie attive e quante aree di reparto hanno (riquadro «Mappa asset»)."""
    try:
        from assets.models import PlantLayout
        planimetrie = list(
            PlantLayout.objects.filter(is_active=True)
            .annotate(n_aree=Count("areas", distinct=True), n_marker=Count("markers", distinct=True))
            .order_by("category", "name")
            .values("category", "name", "n_aree", "n_marker")
        )
    except Exception:
        logger.warning("Planimetrie non disponibili per le impostazioni ticket", exc_info=True)
        planimetrie = []
    return {"mappa_planimetrie": planimetrie}


# ---------------------------------------------------------------------------
# SharePoint: i ticket MAN vanno in coda (tickets/sharepoint_man.py), il job
# «tickets_man_sharepoint_sync» li invia. Il segnale post_save accoda gia' ogni
# salvataggio: queste chiamate restano per gli aggiornamenti fatti con update().
# ---------------------------------------------------------------------------

def _sp_man_stato() -> dict:
    from .sharepoint_man import stato_sincronizzazione

    try:
        return stato_sincronizzazione()
    except Exception:
        logger.warning("stato sincronizzazione SharePoint MAN non disponibile", exc_info=True)
        return {"in_coda": 0, "ultimo_errore": ""}


def _push_ticket_to_sharepoint(ticket: Ticket) -> None:
    from .sharepoint_man import accoda

    accoda(ticket)


def _update_ticket_sharepoint(ticket: Ticket) -> None:
    from .sharepoint_man import accoda

    accoda(ticket)


# ---------------------------------------------------------------------------
# API: commento
# ---------------------------------------------------------------------------

@require_POST
@login_required
def api_commento(request):
    try:
        payload    = json.loads(request.body)
        ticket_id  = int(payload.get("ticket_id") or 0)
        testo      = (payload.get("testo") or "").strip()
        is_interno = bool(payload.get("is_interno"))
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    name, email, legacy_id = _legacy_identity(request)

    is_gestore = _can_manage_tickets(request, ticket.tipo)
    legacy_user= getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin   = bool(legacy_user and is_legacy_admin(legacy_user))

    # Solo gestori possono scrivere note interne
    if is_interno and not (is_gestore or is_admin):
        return _json_err("Non autorizzato", 403)

    # Verifica che l'utente possa commentare su questo ticket
    is_richiedente = _is_richiedente(request, ticket)
    if not (is_richiedente or is_gestore or is_admin):
        return _json_err("Non autorizzato", 403)

    if not testo:
        return _json_err("Testo vuoto")

    c = TicketCommento.objects.create(
        ticket=ticket,
        autore_nome=name,
        autore_email=email,
        testo=testo,
        is_interno=is_interno,
    )
    avvisi_ticket.commento(ticket, autore_email=email, testo=testo, interno=is_interno,
                           da_richiedente=bool(is_richiedente and not (is_gestore or is_admin)))

    # Auto presa in carico: se il gestore commenta su un ticket ancora APERTA,
    # lo porta automaticamente in IN_CARICO (prima risposta operativa)
    auto_in_carico = False
    if ticket.stato == StatoTicket.APERTA and (is_gestore or is_admin):
        now = tz_now()
        ticket.stato = StatoTicket.IN_CARICO
        upd = ["stato", "updated_at"]
        if not ticket.data_presa_in_carico:
            ticket.data_presa_in_carico = now
            upd.append("data_presa_in_carico")
        ticket.save(update_fields=upd)
        TicketStatoLog.objects.create(
            ticket=ticket,
            da_stato=StatoTicket.APERTA,
            a_stato=StatoTicket.IN_CARICO,
            utente_nome=name,
            utente_email=email,
            nota="Preso in carico automaticamente alla prima risposta operativa",
        )
        TicketCommento.objects.create(
            ticket=ticket,
            autore_nome=name,
            autore_email=email,
            testo="Stato aggiornato: Aperta → In carico",
            is_interno=True,
        )
        auto_in_carico = True
        try:
            _update_ticket_sharepoint(ticket)
        except Exception:
            logger.exception("Ticket %s: sincronizzazione SharePoint fallita", ticket.pk)

    return JsonResponse({
        "ok": True,
        "commento_id": c.pk,
        "autore_nome": c.autore_nome,
        "testo": c.testo,
        "is_interno": c.is_interno,
        "created_at": c.created_at.strftime("%d-%m-%Y %H:%M"),
        "auto_in_carico": auto_in_carico,
    })


# ---------------------------------------------------------------------------
# API: allegato upload
# ---------------------------------------------------------------------------

@require_POST
@login_required
def api_allegato(request):
    ticket_id = int(request.POST.get("ticket_id") or 0)
    ticket    = get_object_or_404(Ticket, pk=ticket_id)
    name, email, legacy_id = _legacy_identity(request)

    is_gestore = _can_manage_tickets(request, ticket.tipo)
    legacy_user= getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    is_admin   = bool(legacy_user and is_legacy_admin(legacy_user))
    is_richiedente = _is_richiedente(request, ticket)
    if not (is_richiedente or is_gestore or is_admin):
        return _json_err("Non autorizzato", 403)

    f = request.FILES.get("file")
    if not f:
        return _json_err("Nessun file")

    from .allegati import AllegatoError, carica_allegato, registra_caricamento, ticket_accetta_allegati

    if not ticket_accetta_allegati(ticket):
        return _json_err("Il ticket e' chiuso: non accetta altri allegati.")

    # Stessa regola della pagina web: chi non gestisce il ticket carica "da validare".
    auto_valida = bool(is_gestore or is_admin)
    try:
        allegato = carica_allegato(
            ticket,
            f,
            caricato_da_nome=name,
            caricato_da_email=email,
            tipo_documento=(request.POST.get("tipo_documento") or "").strip().upper(),
            descrizione=(request.POST.get("descrizione") or "").strip(),
            da_validare=not auto_valida,
            allowed_extensions=TICKET_ALLOWED_UPLOAD_EXTENSIONS,
            allowed_mimes=TICKET_ALLOWED_UPLOAD_MIMES,
            max_bytes=DOCUMENT_MAX_BYTES,
        )
    except AllegatoError as exc:
        return _json_err(str(exc))
    registra_caricamento(ticket, [allegato])
    return JsonResponse({
        "ok": True,
        "allegato_id": allegato.pk,
        "nome": allegato.nome_originale,
        "url":  reverse("tickets:download_allegato", args=[allegato.pk]),
        "stato_validazione": allegato.stato_validazione,
    })


# ---------------------------------------------------------------------------
# API: aggiorna stato (solo gestori)
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_stato(request):
    files = []
    try:
        if (request.content_type or "").startswith("multipart/"):
            # «Risolvi» con allegati: stessi campi del JSON più i file.
            payload = request.POST.dict()
            files = request.FILES.getlist("file")
        else:
            payload = json.loads(request.body)
        ticket_id = int(payload.get("ticket_id") or 0)
        nuovo_stato = (payload.get("stato") or "").strip().upper()
        nota        = (payload.get("nota") or "").strip()
        data_prevista = (payload.get("data_prevista") or "").strip()
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    if payload.get("azione"):
        return _api_azione_tecnico(request, ticket_id, payload, files=files)
    if files:
        return _json_err("Allegati accettati solo con «Risolvi».")

    if nuovo_stato not in dict(StatoTicket.choices):
        return _json_err("Stato non valido")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)  # SEC: gestore del TIPO specifico
    if denied is not None:
        return denied
    name, email, _ = _legacy_identity(request)
    richiesto = nuovo_stato
    nuovo_stato = _stato_chiusura(request, ticket, nuovo_stato, gestore=True)
    if nuovo_stato == ticket.stato and richiesto != nuovo_stato:
        return _json_err("Il ticket è già «Risolto»: la chiusura la conferma chi l'ha aperto.", status=409)
    cambia_stato_ticket(
        ticket,
        nuovo_stato,
        utente_nome=name,
        utente_email=email,
        nota=nota,
        data_prevista=data_prevista,
    )
    label_stato = dict(StatoTicket.choices).get(nuovo_stato, nuovo_stato)
    risposta = {"ok": True, "stato": nuovo_stato, "label": label_stato}
    if richiesto != nuovo_stato:
        risposta["avviso"] = "Segnato «Risolto»: lo chiude chi ha aperto il ticket confermando la risoluzione."
    return JsonResponse(risposta)


def _decimale_o_none(valore, massimo: int) -> tuple[Decimal | None, bool]:
    """Numero facoltativo dal form: (valore, valido)."""
    testo = str(valore if valore is not None else "").strip().replace(",", ".")
    if not testo:
        return None, True
    try:
        numero = Decimal(testo).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None, False
    return numero, Decimal("0") <= numero <= Decimal(massimo)


def _valida_allegati_risoluzione(files) -> str:
    """Controlla i file prima di toccare il ticket: messaggio d'errore o stringa vuota."""
    from core.upload_mime import UploadMimeValidationError, validate_extension_and_mime

    if len(files) > 10:
        return "Massimo 10 allegati per volta."
    for f in files:
        try:
            validate_extension_and_mime(
                f, allowed_extensions=TICKET_ALLOWED_UPLOAD_EXTENSIONS, allowed_mimes=TICKET_ALLOWED_UPLOAD_MIMES,
                max_bytes=DOCUMENT_MAX_BYTES, allow_empty=False,
            )
        except UploadMimeValidationError as exc:
            return f"Allegato non accettato, ticket non risolto. {exc}"
    return ""


def _api_azione_tecnico(request, ticket_id: int, payload: dict, files=()) -> JsonResponse:
    """«Prendo io» e «Risolvi»: stessa rotta e stesso permesso del cambio di stato.

    «Risolvi» accetta anche allegati (foto, screenshot, rapportino): salvati insieme
    alla risoluzione, tutto o niente; già validati perché li carica chi gestisce.
    """
    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)
    if denied is not None:
        return denied
    if ticket.stato not in STATI_APERTI:
        return _json_err("Questo ticket è già chiuso.", status=409)

    name, email, _ = _legacy_identity(request)
    azione = payload.get("azione")

    if azione == "prendi":
        # Dall'elenco: se un collega l'ha preso un attimo prima non glielo si toglie.
        if payload.get("solo_se_libero") and (ticket.assegnato_a or ticket.delegato_fornitore_id):
            chi = ticket.assegnato_a or "un fornitore"
            return _json_err(f"L'ha appena preso {chi}.", status=409)
        prendi_in_carico(ticket, nome=name, email=email)
        return JsonResponse({"ok": True, "assegnato_a": ticket.assegnato_a, "stato": ticket.stato})

    if azione != "risolvi":
        return _json_err("Azione non valida")

    dati, errore = _intervento_al_volo(payload)
    if dati is None:
        return _json_err(errore)
    ore_fermo, fermo_ok = _decimale_o_none(payload.get("ore_fermo"), 99999)
    materiali, materiali_ok = _decimale_o_none(payload.get("costo_materiali"), 99999999)
    if not fermo_ok:
        return _json_err("Le ore di fermo non sono valide.")
    if not materiali_ok:
        return _json_err("Il costo dei materiali non è valido.")
    errore_file = _valida_allegati_risoluzione(files)
    if errore_file:
        return _json_err(errore_file)

    from .allegati import (
        DESCRIZIONE_RISOLUZIONE, AllegatoError, carica_allegato, registra_caricamento, tipo_documento_per_mime,
    )

    try:
        with transaction.atomic():
            caricati = [
                carica_allegato(
                    ticket, f, caricato_da_nome=name, caricato_da_email=email,
                    tipo_documento=tipo_documento_per_mime(getattr(f, "content_type", "")),
                    descrizione=DESCRIZIONE_RISOLUZIONE, da_validare=False,
                    allowed_extensions=TICKET_ALLOWED_UPLOAD_EXTENSIONS, allowed_mimes=TICKET_ALLOWED_UPLOAD_MIMES,
                    max_bytes=DOCUMENT_MAX_BYTES,
                )
                for f in files
            ]
            registra_caricamento(ticket, caricati)
            _risolvi(request, ticket, payload, dati, name, email, ore_fermo, materiali)
    except AllegatoError as exc:
        return _json_err(f"Allegato non accettato, ticket non risolto. {exc}")
    if caricati:
        log_action(request, "ticket_allegato_caricato", "tickets",
                   {"ticket_id": ticket.pk, "numero_ticket": ticket.numero_ticket,
                    "allegati": [a.pk for a in caricati], "da_validare": False, "con_risoluzione": True},
                   oggetto=ticket)
    return JsonResponse({"ok": True, "stato": ticket.stato, "allegati": len(caricati)})


def _risolvi(request, ticket: Ticket, payload: dict, dati: dict, name: str, email: str, ore_fermo, materiali) -> None:
    chiudi_con_intervento(
        ticket,
        nome=name,
        email=email,
        lavoro=dati["lavoro"],
        inizio=dati["inizio"],
        fine=dati["fine"],
        ore=dati["ore"],
        tecnico=(payload.get("tecnico") or "").strip(),
        tipo_fermo=(payload.get("tipo_fermo") or "").strip(),
        ore_fermo=ore_fermo,
        componente=(payload.get("componente") or "").strip(),
        causa=(payload.get("causa") or "").strip(),
        ricorrente=bool(payload.get("ricorrente")),
        materiali=materiali,
        rapportino=(payload.get("rapportino") or "").strip(),
        stato_finale=_stato_chiusura(request, ticket),
    )


# ---------------------------------------------------------------------------
# API: assegna tecnico (solo gestori)
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_assegna(request):
    try:
        payload       = json.loads(request.body)
        ticket_id     = int(payload.get("ticket_id") or 0)
        assegnato_a   = (payload.get("assegnato_a") or "").strip()[:200]
        assegnato_email = (payload.get("assegnato_email") or "").strip()[:200]
        fornitore_id  = payload.get("fornitore_id")
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)  # SEC: gestore del TIPO specifico
    if denied is not None:
        return denied
    ticket.assegnato_a    = assegnato_a
    ticket.assegnato_email= assegnato_email

    if fornitore_id:
        try:
            from anagrafica.models import Fornitore
            ticket.delegato_fornitore = Fornitore.objects.filter(pk=int(fornitore_id)).first()
        except (ValueError, TypeError):
            ticket.delegato_fornitore = None
    else:
        ticket.delegato_fornitore = None

    if ticket.stato == StatoTicket.APERTA and assegnato_a:
        ticket.stato = StatoTicket.IN_CARICO

    ticket.save(update_fields=["assegnato_a", "assegnato_email", "delegato_fornitore", "stato", "updated_at"])

    name, email, _ = _legacy_identity(request)
    desc = assegnato_a or (ticket.delegato_fornitore.ragione_sociale if ticket.delegato_fornitore else "—")
    TicketCommento.objects.create(
        ticket=ticket,
        autore_nome=name,
        autore_email=email,
        testo=f"Ticket assegnato a: {desc}",
        is_interno=True,
    )
    avvisi_ticket.assegnato(ticket, autore_email=email, autore_nome=name)

    try:
        _update_ticket_sharepoint(ticket)
    except Exception:
        logger.exception("Ticket %s: sincronizzazione SharePoint fallita", ticket.pk)

    return JsonResponse({
        "ok": True,
        "assegnato_a": ticket.assegnato_a,
        "stato": ticket.stato,
    })


# ---------------------------------------------------------------------------
# API: Copilota triage AI (solo gestori) - proposta read-only, l'umano firma
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_copilota_triage(request):
    """Propone (NON salva) categoria/priorita/assegnatario/bozza dal testo ticket.

    Read-only: il gestore rivede la proposta e applica con i pulsanti esistenti
    (assegna/stato). Audit solo-metadati, nessun prompt/testo salvato.
    """
    try:
        payload = json.loads(request.body)
        ticket_id = payload.get("ticket_id")
        tipo = (payload.get("tipo") or "").strip().upper()
        titolo = (payload.get("titolo") or "").strip()
        descrizione = (payload.get("descrizione") or "").strip()
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = None
    tid = _int_or_none(ticket_id)
    if tid:
        ticket = Ticket.objects.filter(pk=tid).first()
        if ticket is not None:
            tipo = ticket.tipo
            titolo = titolo or ticket.titolo
            descrizione = descrizione or ticket.descrizione

    if tipo not in (TipoTicket.IT, TipoTicket.MAN):
        return _json_err("Tipo ticket non valido")
    if not (titolo or descrizione):
        return _json_err("Testo del ticket mancante")

    categorie = list(get_categorie(tipo))
    cfg = TicketImpostazioni.objects.filter(tipo=tipo).first()
    gestori = (cfg.team_gestori if cfg else []) or []

    from .ai_copilota import proponi_triage
    proposta = proponi_triage(
        titolo=titolo, descrizione=descrizione, tipo=tipo,
        categorie=categorie, gestori=gestori,
    )

    # Audit metadata-only: niente prompt, testo o contenuti del modello.
    log_action(request, "ticket_copilota_triage", "tickets", {
        "ticket_id": ticket.pk if ticket else None,
        "tipo": tipo,
        "ai_disponibile": proposta.get("ai_disponibile"),
        "ha_categoria": bool(proposta.get("categoria")),
        "ha_assegnatario": bool(proposta.get("assegnatario")),
    })

    return JsonResponse({"ok": True, "proposta": proposta})


# ---------------------------------------------------------------------------
# API: aggiorna asset collegato al ticket (gestori e admin)
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_asset(request):
    try:
        payload   = json.loads(request.body)
        ticket_id = int(payload.get("ticket_id") or 0)
        asset_id  = payload.get("asset_id")           # int o null
        asset_lib = (payload.get("asset_descrizione_libera") or "").strip()[:300]
        motivo    = (payload.get("motivo") or "").strip()[:300]
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)  # SEC: gestore del TIPO specifico
    if denied is not None:
        return denied

    asset_obj = None
    if asset_id:
        try:
            from assets.models import Asset as AssetModel
            asset_obj = AssetModel.objects.filter(pk=int(asset_id)).first()
        except (ValueError, TypeError):
            pass

    vecchio = ticket.asset
    cambia_asset = (vecchio.pk if vecchio else None) != (asset_obj.pk if asset_obj else None)
    # Ticket gia' risolto o chiuso: l'asset si corregge (es. ticket aperto sulla
    # macchina sbagliata), ma con un motivo che resta nello storico.
    concluso = ticket.is_chiuso or ticket.stato == StatoTicket.RISOLTO
    if concluso and cambia_asset and not motivo:
        return _json_err("Il ticket e' gia' concluso: scrivi il motivo dello spostamento.")

    def _etichetta(a):
        return f"{a.name} [{a.asset_tag}]" if a else ""

    with transaction.atomic():
        ticket.asset = asset_obj
        ticket.asset_descrizione_libera = asset_lib if not asset_obj else ""
        ticket.save(update_fields=["asset", "asset_descrizione_libera", "updated_at"])
        # Gli OdL nati dal ticket seguono il ticket, se stavano sul vecchio asset.
        odl_spostati = []
        if cambia_asset and vecchio is not None and asset_obj is not None:
            odl = ticket.workorders_generati.filter(asset_id=vecchio.pk)
            odl_spostati = list(odl.values_list("id", flat=True))
            odl.update(asset=asset_obj)

    # Anche gli allegati gia' nei Documenti seguono il ticket; poi si copiano quelli mancanti.
    doc_spostati = 0
    if asset_obj is not None and cambia_asset:
        from .services import archivio_asset

        if vecchio is not None:
            try:
                doc_spostati = archivio_asset.segui_asset(ticket, vecchio, asset_obj)
            except Exception:
                logger.exception("Ticket %s: documenti non spostati sull'asset %s", ticket.pk, asset_obj.pk)
        archivio_asset.archivia_dopo_commit(ticket.pk)

    name, email, _ = _legacy_identity(request)
    label = _etichetta(asset_obj) or (asset_lib or "—")
    if cambia_asset and vecchio is not None:
        testo = f"Asset spostato da {_etichetta(vecchio)} a {label}"
    else:
        testo = f"Asset collegato: {label}"
    if motivo:
        testo += f" — motivo: {motivo}"
    if odl_spostati:
        testo += f" (spostati anche {len(odl_spostati)} OdL)"
    if doc_spostati:
        testo += f" (spostati anche {doc_spostati} documenti)"
    TicketCommento.objects.create(
        ticket=ticket,
        autore_nome=name,
        autore_email=email,
        testo=testo,
        is_interno=True,
    )
    if cambia_asset:
        log_action(
            request,
            "ticket_sposta_asset",
            "tickets",
            {
                "ticket_id": ticket.pk,
                "numero": ticket.numero_ticket,
                "stato": ticket.stato,
                "da_asset": vecchio.pk if vecchio else None,
                "a_asset": asset_obj.pk if asset_obj else None,
                "motivo": motivo,
                "odl_spostati": odl_spostati,
            },
        )

    return JsonResponse({
        "ok":         True,
        "asset_id":   asset_obj.pk if asset_obj else None,
        "asset_name": asset_obj.name if asset_obj else "",
        "asset_tag":  asset_obj.asset_tag if asset_obj else "",
        "asset_url":  reverse("assets:asset_view", args=[asset_obj.pk]) if asset_obj else "",
        "asset_lib":  ticket.asset_descrizione_libera,
    })


# ---------------------------------------------------------------------------
# API: autocomplete asset per filtro gestione lista
# ---------------------------------------------------------------------------

@login_required
def api_assets_autocomplete(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    try:
        from assets.models import Asset as AssetModel
        from assets.services.ricerca_flessibile import testo_q
        assets = (
            AssetModel.objects.filter(status__in=["IN_USE", "IN_STOCK"])
            .filter(testo_q(q, ("name", "asset_tag", "internal_number")))
            .order_by("name")[:20]
        )
        results = [
            {"name": a.name, "tag": a.asset_tag or "", "internal_number": a.internal_number or "", "tipo": a.get_asset_type_display() if hasattr(a, 'get_asset_type_display') else ""}
            for a in assets
        ]
    except Exception:
        results = []
    return JsonResponse({"results": results})


# ---------------------------------------------------------------------------
# API: salva impostazioni (solo admin)
# ---------------------------------------------------------------------------

@require_POST
@login_required
def api_impostazioni(request):
    if not _can_manage_settings(request):
        return _json_err("Non autorizzato", 403)

    try:
        payload = json.loads(request.body)
        tipo    = (payload.get("tipo") or "").strip().upper()
    except json.JSONDecodeError:
        return _json_err("JSON non valido")

    if tipo not in (TipoTicket.IT, TipoTicket.MAN):
        return _json_err("Tipo non valido")

    from .sharepoint_man import errore_list_id, errore_site_id

    cfg = TicketImpostazioni.get_or_create_for(tipo)
    list_id = (payload.get("sharepoint_list_id") or "").strip()
    if errore_list_id(list_id) or len(list_id) > 100:
        return _json_err(errore_list_id(list_id) or "List ID troppo lungo.")
    cfg.sharepoint_list_id = list_id.strip("{}")
    if tipo == TipoTicket.MAN:
        site_id = (payload.get("sharepoint_site_id") or "").strip()
        if errore_site_id(site_id) or len(site_id) > 200:
            return _json_err(errore_site_id(site_id) or "Site ID troppo lungo.")
        cfg.sharepoint_site_id = site_id
        cfg.sharepoint_sync_attivo = bool(payload.get("sharepoint_sync_attivo"))
        if cfg.sharepoint_sync_attivo and not (cfg.sharepoint_site_id and cfg.sharepoint_list_id):
            return _json_err("Per attivare la sincronizzazione servono Site ID e List ID.")

    # team_gestori: lista di {nome, email}
    raw_team = payload.get("team_gestori")
    if isinstance(raw_team, list):
        cfg.team_gestori = [
            {"nome": (m.get("nome") or "").strip(), "email": (m.get("email") or "").strip()}
            for m in raw_team if isinstance(m, dict)
        ]

    # acl_apertura / acl_gestione: lista di stringhe username/email
    for field in ("acl_apertura", "acl_gestione"):
        raw = payload.get(field)
        if isinstance(raw, list):
            setattr(cfg, field, [str(v).strip() for v in raw if str(v).strip()])

    cfg.save()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# API: ricerca utenti (per autocomplete impostazioni)
# ---------------------------------------------------------------------------

@login_required
def api_cerca_utenti(request):
    if not _can_manage_settings(request):
        return _json_err("Non autorizzato", 403)

    q = (request.GET.get("q") or "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})

    results = []
    try:
        from core.legacy_models import AnagraficaDipendente
        from django.db.models import Q

        # Cerca in anagrafica_dipendenti (nome + cognome) e utenti (email/UPN)
        from core.persone_tendine import anagrafica_in_forza

        # Solo chi è in forza (regola unica delle tendine persone).
        qs = anagrafica_in_forza(AnagraficaDipendente.objects.filter(
            Q(nome__icontains=q) | Q(cognome__icontains=q) | naming.q_persona(q, "nome", "cognome") |
            Q(email__icontains=q) | Q(aliasusername__icontains=q) |
            Q(email_notifica__icontains=q)
        ).select_related("utente"))[:20]

        for a in qs:
            nome_completo = naming.nome_completo(a.nome, a.cognome)
            username      = (a.aliasusername or "").strip()
            email_login   = (a.email or "").strip()          # UPN (login)
            email_notifica= (a.email_notifica or "").strip() # email reale
            results.append({
                "nome":     nome_completo,
                "username": username,
                "email":    email_login,
                "email_notifica": email_notifica,
                "label":    f"{nome_completo}" + (f" — {username}" if username else ""),
            })
    except Exception:
        # Fallback su Django auth users
        from django.contrib.auth import get_user_model
        User = get_user_model()
        qs = User.objects.filter(
            username__icontains=q
        ).order_by("first_name", "last_name")[:20]
        for u in qs:
            nome = u.get_full_name() or u.username
            results.append({
                "nome":     nome,
                "username": u.username,
                "email":    u.email or "",
                "email_notifica": u.email or "",
                "label":    f"{nome} — {u.username}",
            })

    return JsonResponse({"results": results})


# ---------------------------------------------------------------------------
# API: test connessione SharePoint (verifica list ID)
# ---------------------------------------------------------------------------

@require_POST
@login_required
def api_test_sp(request):
    if not _can_manage_settings(request):
        return _json_err("Non autorizzato", 403)

    try:
        payload = json.loads(request.body)
        list_id = (payload.get("sharepoint_list_id") or "").strip()
        site_override = (payload.get("sharepoint_site_id") or "").strip()
    except json.JSONDecodeError:
        return _json_err("JSON non valido")

    if not list_id:
        return _json_err("List ID vuoto")

    try:
        from core.graph_utils import acquire_graph_token, is_placeholder_value
        from config.env_config import get_first_env_value

        tenant_id = get_first_env_value("GRAPH_TENANT_ID", "AZURE_TENANT_ID")
        client_id = get_first_env_value("GRAPH_CLIENT_ID", "AZURE_CLIENT_ID")
        client_secret = get_first_env_value("GRAPH_CLIENT_SECRET", "AZURE_CLIENT_SECRET")
        # La lista MAN sta su un altro sito (CNManutenzioni): vale il Site ID indicato.
        site_id = site_override or get_first_env_value("GRAPH_SITE_ID")

        if any(is_placeholder_value(v) or not v for v in [tenant_id, client_id, client_secret, site_id]):
            return _json_err("Configurazione Graph incompleta in .env (tenant_id/client_id/client_secret/site_id)")

        import requests as req_lib
        token   = acquire_graph_token(tenant_id, client_id, client_secret)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

        # GET lista — titolo
        url_list = f"https://graph.microsoft.com/v1.0/sites/{site_id}/lists/{list_id}"
        r = req_lib.get(url_list, headers=headers, timeout=10)
        if r.status_code == 404:
            return _json_err("Lista non trovata (404). Verifica il List ID.")
        if r.status_code == 403:
            return _json_err("Permessi insufficienti (403). Verifica che l'app Azure abbia accesso alla lista.")
        if not r.ok:
            return _json_err(f"Errore Graph {r.status_code}: {r.text[:200]}")

        list_title = r.json().get("displayName") or r.json().get("name") or list_id

        # Conta item (prima pagina + @odata.count)
        r2 = req_lib.get(
            f"{url_list}/items?$top=1&$count=true",
            headers={**headers, "ConsistencyLevel": "eventual"},
            timeout=10,
        )
        item_count = r2.json().get("@odata.count", "—") if r2.ok else "—"

        return JsonResponse({"ok": True, "list_title": list_title, "item_count": item_count})

    except Exception as e:
        return _json_err(str(e))


# ---------------------------------------------------------------------------
# API: import CSV/Excel ticket (solo admin)
# ---------------------------------------------------------------------------

def _xlsx_rows_to_dicts(file_obj) -> list[dict]:
    """Parses the first non-Mappa sheet of an xlsx file into a list of row dicts."""
    import openpyxl
    wb = openpyxl.load_workbook(file_obj, read_only=True, data_only=True)
    ws = next(
        (wb[s] for s in wb.sheetnames if "mappa" not in s.lower()),
        wb.active,
    )
    rows_iter = ws.iter_rows(values_only=True)
    headers = [str(v or "").strip() for v in next(rows_iter)]
    result = []
    for row in rows_iter:
        if all(v is None for v in row):
            continue
        d: dict[str, str] = {}
        for h, v in zip(headers, row):
            if v is None:
                d[h] = ""
            elif isinstance(v, bool):
                d[h] = "1" if v else "0"
            elif hasattr(v, "isoformat"):
                d[h] = v.isoformat(sep=" ")[:19]
            else:
                d[h] = str(v)
        result.append(d)
    return result


def _resolve_asset_by_name(name: str, all_assets: list) -> "object | None":
    """3-level asset matching: exact → forward icontains → reverse icontains.

    Reverse: ticket name 'HH - HERMLE C1200U' contains asset name 'HERMLE C1200U'.
    Only returns a result when the match is unambiguous.
    """
    if not name:
        return None
    try:
        from assets.models import Asset as _Asset
        # 1. Exact (case-insensitive)
        exact = list(_Asset.objects.filter(name__iexact=name))
        if len(exact) == 1:
            return exact[0]
        if len(exact) > 1:
            return None
        # 2. Forward: DB asset name contains the ticket machine name
        forward = list(_Asset.objects.filter(name__icontains=name))
        if len(forward) == 1:
            return forward[0]
        if len(forward) > 1:
            return None
        # 3. Reverse: ticket machine name contains the DB asset name (Python filter)
        name_lower = name.lower()
        reverse = [a for a in all_assets if len(a.name) > 4 and a.name.lower() in name_lower]
        if not reverse:
            return None
        reverse.sort(key=lambda a: len(a.name), reverse=True)
        if len(reverse) == 1:
            return reverse[0]
        # Multiple candidates: accept only if top is clearly more specific than second
        if len(reverse[0].name) > len(reverse[1].name) + 3:
            return reverse[0]
    except Exception:
        pass
    return None


_VALORI_SI = {"1", "true", "vero", "si", "sì", "s", "yes", "y", "x", "chiuso", "chiusa"}

# Stati scritti a mano / in italiano nell'export → valore interno
_STATO_ALIAS = {
    "APERTO": "APERTA", "CHIUSA": "CHIUSO", "RISOLTA": "RISOLTO",
    "ANNULLATA": "ANNULLATO", "IN_LAVORAZIONE": "IN_CARICO",
}

# Colonne che contengono la data di chiusura (interna, SharePoint MAN, SharePoint IT)
_COLONNE_CHIUSURA = ("closed_at", "Data chiusura ticket", "Data fine lavori")


def _stato_da_riga(row: dict) -> str:
    """Stato del ticket importato.

    Ordine: colonna ``stato`` (anche in italiano), poi flag ``Chiuso`` di
    SharePoint (1/Sì/Vero/TRUE/x), poi presenza di una data di chiusura:
    un ticket con data di chiusura non può restare APERTA, altrimenti finisce
    nei promemoria SLA ed escalation.
    """
    valid = set(dict(StatoTicket.choices).keys())
    for col in ("stato", "Stato"):
        raw = str(row.get(col) or "").strip().upper().replace(" ", "_")
        raw = _STATO_ALIAS.get(raw, raw)
        if raw in valid:
            return raw
    for col in ("Chiuso", "Chiuso?", "chiuso"):
        if str(row.get(col) or "").strip().lower() in _VALORI_SI:
            return StatoTicket.CHIUSO
    if any(str(row.get(col) or "").strip() for col in _COLONNE_CHIUSURA):
        return StatoTicket.CHIUSO
    return StatoTicket.APERTA


def _silenzia_automazioni_import(
    ticket_ids, motivo: str = "Import CSV ticket: automazioni non eseguite",
) -> int:
    """Marca come già eseguiti gli eventi automazione generati dall'import.

    I trigger SQL su ``tickets_ticket`` accodano un evento per ogni INSERT/UPDATE:
    senza questo passaggio un import storico fa partire le regole «nuovo
    ticket» (mail, escalation) per ogni riga. Va chiamata nella stessa
    transazione dell'import: il worker legge la coda con READPAST, quindi non
    vede gli eventi finché la transazione non è confermata.
    """
    from django.db import connection, transaction

    ids = [str(int(pk)) for pk in ticket_ids if pk]
    if not ids:
        return 0
    marcati = 0
    try:
        # savepoint: se la coda non esiste l'errore non invalida l'import
        with transaction.atomic(), connection.cursor() as cursor:
            for i in range(0, len(ids), 500):
                blocco = ids[i:i + 500]
                segnaposto = ", ".join(["%s"] * len(blocco))
                cursor.execute(
                    "UPDATE dbo.automation_event_queue "
                    "SET status = 'done', processed_at = SYSUTCDATETIME(), "
                    "error_message = %s "
                    "WHERE source_table = 'tickets_ticket' AND status = 'pending' "
                    f"AND CAST(source_pk AS NVARCHAR(50)) IN ({segnaposto})",
                    [motivo, *blocco],
                )
                marcati += int(cursor.rowcount or 0)
    except Exception:
        # SQLite di sviluppo: niente coda né trigger, quindi niente da silenziare.
        logger.debug("import ticket: coda automazioni non disponibile", exc_info=True)
    return marcati


@require_POST
@login_required
def api_import_csv(request):
    from django.db import transaction
    from django.utils.timezone import make_aware

    if not _can_manage_settings(request):
        return _json_err("Non autorizzato", 403)

    csv_file = request.FILES.get("csv_file")
    if not csv_file:
        return _json_err("Nessun file caricato")

    filename = (csv_file.name or "").lower()
    is_excel = filename.endswith(".xlsx") or filename.endswith(".xlsm")

    if is_excel:
        try:
            rows = _xlsx_rows_to_dicts(csv_file)
        except Exception as exc:
            return _json_err(f"Impossibile leggere il file Excel: {exc}")
        reader = iter(rows)
    else:
        try:
            raw = csv_file.read()
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("latin-1")
        except Exception:
            return _json_err("Impossibile leggere il file. Usa codifica UTF-8.")
        reader = csv.DictReader(io.StringIO(content))

    # Preload all assets once for reverse-matching (avoids N+1)
    try:
        from assets.models import Asset as _AssetModel
        _all_assets = list(_AssetModel.objects.only("id", "name"))
    except Exception:
        _all_assets = []
    update_existing = request.POST.get("update_existing") == "1"
    tipo_override   = (request.POST.get("tipo_override") or "").strip().upper()

    VALID_TIPI     = {TipoTicket.IT, TipoTicket.MAN}
    VALID_PRIORITA = set(dict(PrioritaTicket.choices).keys())

    # Normalizza priorità italiana (SharePoint) → valore interno
    _PRIO_MAP = {
        "alta": "ALTA", "media": "MEDIA", "bassa": "BASSA",
        "urgente": "URGENTE", "critica": "URGENTE", "normale": "MEDIA",
    }

    def _get(row, *keys):
        """Cerca il primo campo non-vuoto tra più alias di colonna."""
        for k in keys:
            v = row.get(k)
            if v is not None and str(v).strip():
                return str(v).strip()
        return ""

    created = 0
    updated = 0
    skipped = 0
    linked  = 0
    errors  = []

    def _parse_dt(raw: str):
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return make_aware(datetime.strptime(raw.strip(), fmt))
            except (ValueError, OverflowError):
                continue
        return None

    def _build_fields(row, tipo, priorita, stato, incide_sicurezza) -> dict:
        return dict(
            tipo=tipo,
            titolo=_get(row, "titolo", "Titolo", "Problema")[:300],
            descrizione=_get(row, "descrizione", "Descrizione del problema"),
            categoria=_get(row, "categoria", "Tipologia problema", "Tipologia")[:30],
            priorita=priorita,
            stato=stato,
            incide_sicurezza=incide_sicurezza,
            richiedente_nome=_get(row, "richiedente_nome", "Problema registrato da")[:200],
            richiedente_email=_get(row, "richiedente_email")[:200],
            assegnato_a=_get(row, "assegnato_a", "Assegnato a:", "Assegnato a")[:200],
            assegnato_email=_get(row, "assegnato_email")[:200],
            note_interne=_get(row, "note_interne", "Note"),
            asset_descrizione_libera=_get(row, "asset_descrizione_libera", "Macchinario")[:300],
            sharepoint_item_id=_get(row, "sharepoint_item_id", "ID")[:100],
        )

    # Tutto in una transazione: i trigger SQL accodano un evento per riga e
    # vanno silenziati prima che il worker automazioni li veda (vedi helper).
    importati: list[int] = []
    with transaction.atomic():
        for row_num, row in enumerate(reader, start=2):
            # tipo: da override POST oppure da colonna CSV
            if tipo_override in VALID_TIPI:
                tipo = tipo_override
            else:
                tipo = (row.get("tipo") or "").strip().upper()
                if tipo not in VALID_TIPI:
                    errors.append(f"Riga {row_num}: tipo '{tipo}' non valido (usa IT o MAN)")
                    continue

            titolo           = _get(row, "titolo", "Titolo", "Problema")
            descrizione      = _get(row, "descrizione", "Descrizione del problema")
            categoria        = _get(row, "categoria", "Tipologia problema", "Tipologia")
            richiedente_nome = _get(row, "richiedente_nome", "Problema registrato da")

            if not titolo or not descrizione or not categoria or not richiedente_nome:
                errors.append(
                    f"Riga {row_num}: campi obbligatori mancanti "
                    "(titolo/Problema, descrizione/Descrizione del problema, "
                    "categoria/Tipologia, richiedente_nome/Problema registrato da)"
                )
                continue

            # Priorità: normalizza sia formato interno che italiano SharePoint
            # L'export SharePoint può avere la «à» rovinata («Priorit�»): basta il prefisso
            priorita_raw = (_get(row, "priorita", "Priorità") or next(
                (str(v).strip() for k, v in row.items()
                 if k and k.strip().lower().startswith("priorit") and str(v or "").strip()),
                "",
            )).upper()
            priorita = _PRIO_MAP.get(priorita_raw.lower(), priorita_raw)
            if priorita not in VALID_PRIORITA:
                priorita = PrioritaTicket.MEDIA

            # Stato: colonna "stato", flag "Chiuso" (SharePoint) o data di chiusura
            stato = _stato_da_riga(row)

            incide_raw       = _get(row, "incide_sicurezza", "Impatto su sicurezza").lower()
            incide_sicurezza = incide_raw in _VALORI_SI - {"chiuso", "chiusa"}
            if incide_sicurezza:
                priorita = PrioritaTicket.URGENTE

            numero_ticket = (row.get("numero_ticket") or "").strip()
            sp_item_id    = _get(row, "sharepoint_item_id", "ID")
            fields        = _build_fields(row, tipo, priorita, stato, incide_sicurezza)

            # ── Deduplicazione: prima per numero_ticket, poi per sharepoint_item_id ──
            existing = None
            if numero_ticket:
                existing = Ticket.objects.filter(numero_ticket=numero_ticket).first()
            if not existing and sp_item_id:
                existing = Ticket.objects.filter(sharepoint_item_id=sp_item_id, tipo=tipo).first()

            if existing:
                if not update_existing:
                    skipped += 1
                    continue
                for attr, val in fields.items():
                    setattr(existing, attr, val)
                existing.save()
                ticket = existing
                updated += 1
            else:
                ticket = Ticket(**fields)
                if numero_ticket:
                    ticket.numero_ticket = numero_ticket
                else:
                    # Usa l'anno da created_at del CSV per il numero ticket (storico)
                    from .models import _next_ticket_number
                    created_at_raw_pre = _get(row, "created_at", "Data/ora creazione", "Data segnalazione")
                    pre_year = None
                    if created_at_raw_pre:
                        dt_pre = _parse_dt(created_at_raw_pre)
                        if dt_pre:
                            pre_year = dt_pre.year
                    ticket.numero_ticket = _next_ticket_number(tipo, pre_year)
                ticket.save()
                created += 1

            # Campi auto_now_add / nullable: aggiornati con .update()
            dt_updates = {}
            created_at_raw = _get(row, "created_at", "Data/ora creazione", "Data segnalazione")
            if created_at_raw:
                dt_val = _parse_dt(created_at_raw)
                if dt_val:
                    dt_updates["created_at"] = dt_val

            closed_at_raw = _get(row, *_COLONNE_CHIUSURA)
            if closed_at_raw:
                dt_val = _parse_dt(closed_at_raw)
                if dt_val:
                    dt_updates["closed_at"] = dt_val
            elif not closed_at_raw and update_existing:
                dt_updates["closed_at"] = None

            if dt_updates:
                Ticket.objects.filter(pk=ticket.pk).update(**dt_updates)

            # ── Auto-link asset: se asset_descrizione_libera è valorizzato e FK è vuota ──
            if not ticket.asset_id and ticket.asset_descrizione_libera:
                matched = _resolve_asset_by_name(ticket.asset_descrizione_libera, _all_assets)
                if matched:
                    Ticket.objects.filter(pk=ticket.pk).update(asset=matched)
                    linked += 1

            importati.append(ticket.pk)

        _silenzia_automazioni_import(importati)

    return JsonResponse({
        "ok":      True,
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "linked":  linked,
        "errors":  errors[:30],
    })


# ---------------------------------------------------------------------------
# API: azioni bulk su più ticket (solo gestori)
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_bulk(request):
    try:
        payload = json.loads(request.body)
        ids     = [int(x) for x in (payload.get("ids") or [])]
        azione  = (payload.get("azione") or "").strip()
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    if not ids:
        return _json_err("Nessun ticket selezionato")
    if len(ids) > 200:
        return _json_err("Troppi ticket (max 200)")

    tickets = list(Ticket.objects.filter(pk__in=ids))
    if not tickets:
        return _json_err("Ticket non trovati")

    # SEC: opera solo sui ticket di cui l'utente è gestore del TIPO specifico (o
    # admin). _tickets_gestione_required garantisce solo "gestore di almeno un tipo".
    tickets = [t for t in tickets if _api_require_ticket_access(request, t) is None]
    if not tickets:
        return _json_err("Accesso non consentito ai ticket selezionati", status=403)

    name, email, _ = _legacy_identity(request)
    aggiornati = 0

    # ── Cambia stato ──────────────────────────────────────────────────────────
    if azione == "stato":
        nuovo_stato = (payload.get("stato") or "").strip().upper()
        nota        = (payload.get("nota") or "").strip()
        if nuovo_stato not in dict(StatoTicket.choices):
            return _json_err("Stato non valido")

        richiesto = nuovo_stato
        for t in tickets:
            # Gestore: i «Risolti» si chiudono (controllo periodico del reparto);
            # gli altri passano a «Risolto» e li conferma chi li ha aperti.
            nuovo_stato = _stato_chiusura(request, t, richiesto, gestore=True)
            if nuovo_stato == t.stato:
                continue
            # Stesso percorso del cambio singolo: storico stati, commento, avvisi, SharePoint.
            cambia_stato_ticket(
                t, nuovo_stato, utente_nome=name, utente_email=email,
                nota=("(in blocco) " + nota) if nota else "(in blocco)",
            )
            aggiornati += 1

    # ── Assegna tecnico ───────────────────────────────────────────────────────
    elif azione == "assegna":
        assegnato_a     = (payload.get("assegnato_a") or "").strip()[:200]
        assegnato_email = (payload.get("assegnato_email") or "").strip()[:200]
        for t in tickets:
            t.assegnato_a     = assegnato_a
            t.assegnato_email = assegnato_email
            if t.stato == StatoTicket.APERTA and assegnato_a:
                t.stato = StatoTicket.IN_CARICO
            t.save(update_fields=["assegnato_a", "assegnato_email", "stato", "updated_at"])
            TicketCommento.objects.create(
                ticket=t, autore_nome=name, autore_email=email,
                testo=f"Ticket assegnato (bulk) a: {assegnato_a or '—'}",
                is_interno=True,
            )
            avvisi_ticket.assegnato(t, autore_email=email, autore_nome=name)
            try:
                _update_ticket_sharepoint(t)
            except Exception:
                logger.exception("Ticket %s: sincronizzazione SharePoint fallita (bulk)", t.pk)
            aggiornati += 1

    else:
        return _json_err(f"Azione non riconosciuta: {azione}")

    return JsonResponse({"ok": True, "aggiornati": aggiornati})


# ---------------------------------------------------------------------------
# API: aggiornamento campi analitici ticket
# ---------------------------------------------------------------------------

@require_POST
@_tickets_gestione_required
def api_ticket_analytics(request):
    """Salva i campi analitici (componente, causa_radice, tipo_fermo, ore_fermo,
    ricorrente, ticket_origine) sul ticket indicato."""
    try:
        payload   = json.loads(request.body)
        ticket_id = int(payload.get("ticket_id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)  # SEC: gestore del TIPO specifico
    if denied is not None:
        return denied
    update_fields = ["updated_at"]

    if "componente" in payload:
        ticket.componente = (payload["componente"] or "").strip()[:200]
        update_fields.append("componente")
    if "causa_radice" in payload:
        ticket.causa_radice = (payload["causa_radice"] or "").strip()[:500]
        update_fields.append("causa_radice")
    if "tipo_fermo" in payload:
        valore = (payload["tipo_fermo"] or "").strip().upper()
        if valore not in dict(TipoFermo.choices):
            return _json_err("tipo_fermo non valido")
        ticket.tipo_fermo = valore
        update_fields.append("tipo_fermo")
    if "ore_fermo_macchina" in payload:
        try:
            ore = payload["ore_fermo_macchina"]
            ticket.ore_fermo_macchina = float(ore) if ore not in (None, "") else None
        except (TypeError, ValueError):
            return _json_err("ore_fermo_macchina non valido")
        update_fields.append("ore_fermo_macchina")
    if "ricorrente" in payload:
        ticket.ricorrente = bool(payload["ricorrente"])
        update_fields.append("ricorrente")
    if "include_in_maintenance_register" in payload:
        ticket.include_in_maintenance_register = bool(payload["include_in_maintenance_register"])
        update_fields.append("include_in_maintenance_register")
    if "ticket_origine_id" in payload:
        orig_id = payload["ticket_origine_id"]
        if orig_id:
            try:
                orig_id = int(orig_id)
                if orig_id == ticket.pk:
                    return _json_err("Il ticket origine non può essere se stesso")
                if not Ticket.objects.filter(pk=orig_id).exists():
                    return _json_err("Ticket origine non trovato")
                ticket.ticket_origine_id = orig_id
            except (TypeError, ValueError):
                return _json_err("ticket_origine_id non valido")
        else:
            ticket.ticket_origine_id = None
        update_fields.append("ticket_origine_id")

    ticket.save(update_fields=update_fields)
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# API: CRUD interventi (sessioni di lavoro)
# ---------------------------------------------------------------------------

@_tickets_gestione_required
def api_intervento(request):
    if request.method == "POST":
        return _api_intervento_create(request)
    if request.method == "PATCH":
        return _api_intervento_update(request)
    if request.method == "DELETE":
        return _api_intervento_delete(request)
    return _json_err("Metodo non supportato", status=405)


def _api_intervento_create(request):
    try:
        payload   = json.loads(request.body)
        ticket_id = int(payload.get("ticket_id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)
    if denied is not None:
        return denied
    name, email, _ = _legacy_identity(request)

    try:
        data_inizio = datetime.fromisoformat(payload["data_inizio"])
    except (KeyError, ValueError, TypeError):
        return _json_err("data_inizio non valida (formato ISO 8601)")

    data_fine = None
    if payload.get("data_fine"):
        try:
            data_fine = datetime.fromisoformat(payload["data_fine"])
        except (ValueError, TypeError):
            return _json_err("data_fine non valida (formato ISO 8601)")

    ore_lavorate = None
    if payload.get("ore_lavorate") not in (None, ""):
        try:
            ore_lavorate = float(payload["ore_lavorate"])
            if ore_lavorate < 0:
                return _json_err("ore_lavorate non può essere negativo")
        except (TypeError, ValueError):
            return _json_err("ore_lavorate non valido")

    esito = (payload.get("esito") or EsitoIntervento.IN_CORSO).strip().upper()
    if esito not in dict(EsitoIntervento.choices):
        return _json_err("esito non valido")

    tecnico_nome  = (payload.get("tecnico_nome") or name).strip()[:200]
    tecnico_email = (payload.get("tecnico_email") or email).strip()[:200]

    def _decimal_or_none(val):
        if val in (None, ""):
            return None
        try:
            v = float(val)
            return v if v >= 0 else None
        except (TypeError, ValueError):
            return None

    interv = TicketIntervento.objects.create(
        ticket=ticket,
        tecnico_nome=tecnico_nome,
        tecnico_email=tecnico_email,
        data_inizio=data_inizio,
        data_fine=data_fine,
        ore_lavorate=ore_lavorate,
        descrizione_lavoro=(payload.get("descrizione_lavoro") or "").strip(),
        componente_interessato=(payload.get("componente_interessato") or "").strip()[:200],
        azioni_svolte=(payload.get("azioni_svolte") or "").strip(),
        esito=esito,
        note=(payload.get("note") or "").strip(),
        costo_manodopera_eur=_decimal_or_none(payload.get("costo_manodopera_eur")),
        materiali_costo_eur=_decimal_or_none(payload.get("materiali_costo_eur")),
        numero_rapportino=(payload.get("numero_rapportino") or "").strip()[:50],
    )

    # Aggiorna data_primo_intervento sul ticket se è il primo
    if not ticket.data_primo_intervento:
        ticket.data_primo_intervento = interv.created_at
        ticket.save(update_fields=["data_primo_intervento", "updated_at"])

    return JsonResponse({
        "ok": True,
        "id": interv.pk,
        "tecnico_nome": interv.tecnico_nome,
        "data_inizio": interv.data_inizio.strftime("%d-%m-%Y %H:%M"),
        "esito": interv.esito,
        "label_esito": interv.label_esito,
        "durata_ore": interv.durata_ore,
    })


def _api_intervento_update(request):
    try:
        payload      = json.loads(request.body)
        intervento_id = int(payload.get("id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    interv = get_object_or_404(TicketIntervento.objects.select_related("ticket"), pk=intervento_id)
    denied = _api_require_ticket_access(request, interv.ticket)
    if denied is not None:
        return denied
    update_fields = ["updated_at"]

    if "data_fine" in payload:
        if payload["data_fine"]:
            try:
                interv.data_fine = datetime.fromisoformat(payload["data_fine"])
                update_fields.append("data_fine")
            except (ValueError, TypeError):
                return _json_err("data_fine non valida")
        else:
            interv.data_fine = None
            update_fields.append("data_fine")

    if "ore_lavorate" in payload:
        ore = payload["ore_lavorate"]
        interv.ore_lavorate = float(ore) if ore not in (None, "") else None
        update_fields.append("ore_lavorate")

    if "esito" in payload:
        esito = (payload["esito"] or "").strip().upper()
        if esito not in dict(EsitoIntervento.choices):
            return _json_err("esito non valido")
        interv.esito = esito
        update_fields.append("esito")

    for campo in ("descrizione_lavoro", "componente_interessato", "azioni_svolte", "note", "numero_rapportino"):
        if campo in payload:
            setattr(interv, campo, (payload[campo] or "").strip())
            update_fields.append(campo)

    for campo in ("costo_manodopera_eur", "materiali_costo_eur"):
        if campo in payload:
            val = payload[campo]
            try:
                setattr(interv, campo, float(val) if val not in (None, "") else None)
            except (TypeError, ValueError):
                pass
            else:
                update_fields.append(campo)

    interv.save(update_fields=update_fields)
    return JsonResponse({"ok": True, "durata_ore": interv.durata_ore, "label_esito": interv.label_esito})


def _api_intervento_delete(request):
    try:
        payload      = json.loads(request.body)
        intervento_id = int(payload.get("id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    interv = get_object_or_404(TicketIntervento.objects.select_related("ticket"), pk=intervento_id)
    ticket = interv.ticket
    denied = _api_require_ticket_access(request, ticket)
    if denied is not None:
        return denied
    interv.delete()

    # Ricalcola data_primo_intervento
    primo = ticket.interventi.order_by("data_inizio").first()
    ticket.data_primo_intervento = primo.created_at if primo else None
    ticket.save(update_fields=["data_primo_intervento", "updated_at"])

    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# API: CRUD componenti sostituiti (ricambi per sessione di intervento)
# ---------------------------------------------------------------------------

@_tickets_gestione_required
def api_componente(request):
    if request.method == "POST":
        return _api_componente_create(request)
    if request.method == "DELETE":
        return _api_componente_delete(request)
    return _json_err("Metodo non supportato", status=405)


def _api_componente_create(request):
    from .models import TicketComponenteSostituito
    try:
        payload       = json.loads(request.body)
        intervento_id = int(payload.get("intervento_id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    interv = get_object_or_404(TicketIntervento.objects.select_related("ticket"), pk=intervento_id)
    denied = _api_require_ticket_access(request, interv.ticket)
    if denied is not None:
        return denied
    nome   = (payload.get("nome") or "").strip()[:200]
    if not nome:
        return _json_err("Nome componente obbligatorio")

    def _dec(val):
        if val in (None, ""):
            return None
        try:
            v = float(val)
            return v if v >= 0 else None
        except (TypeError, ValueError):
            return None

    comp = TicketComponenteSostituito.objects.create(
        intervento=interv,
        nome=nome,
        codice_parte=(payload.get("codice_parte") or "").strip()[:100],
        quantita=max(1, int(payload.get("quantita") or 1)),
        costo_unitario_eur=_dec(payload.get("costo_unitario_eur")),
        note=(payload.get("note") or "").strip()[:300],
    )
    return JsonResponse({
        "ok": True,
        "id": comp.pk,
        "nome": comp.nome,
        "codice_parte": comp.codice_parte,
        "quantita": comp.quantita,
        "costo_unitario_eur": float(comp.costo_unitario_eur) if comp.costo_unitario_eur is not None else None,
        "costo_totale_eur": comp.costo_totale_eur,
        "note": comp.note,
    })


def _api_componente_delete(request):
    from .models import TicketComponenteSostituito
    try:
        payload = json.loads(request.body)
        comp_id = int(payload.get("id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    comp = get_object_or_404(
        TicketComponenteSostituito.objects.select_related("intervento__ticket"), pk=comp_id
    )
    denied = _api_require_ticket_access(request, comp.intervento.ticket)
    if denied is not None:
        return denied
    comp.delete()
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------------------
# API: Crea WorkOrder (manutenzione straordinaria) da ticket
# ---------------------------------------------------------------------------

@_tickets_gestione_required
def api_crea_workorder_da_ticket(request):
    if request.method != "POST":
        return _json_err("Metodo non supportato", status=405)

    try:
        payload   = json.loads(request.body)
        ticket_id = int(payload.get("ticket_id") or 0)
    except (json.JSONDecodeError, ValueError):
        return _json_err("Dati non validi")

    ticket = get_object_or_404(Ticket, pk=ticket_id)
    denied = _api_require_ticket_access(request, ticket)
    if denied is not None:
        return denied

    if not ticket.asset_id:
        return _json_err("Il ticket non ha un asset collegato: collegalo prima dal riquadro «Asset collegato».")

    from assets.models import WorkOrder

    title       = (payload.get("title") or ticket.titolo).strip()[:255]
    description = (payload.get("description") or ticket.descrizione).strip()

    from django.db import transaction

    with transaction.atomic():
        wo = WorkOrder.objects.create(
            asset=ticket.asset,
            ticket=ticket,
            supplier=ticket.delegato_fornitore,
            kind=WorkOrder.KIND_CORRECTIVE,
            origin=WorkOrder.ORIGIN_TICKET,
            title=title,
            description=description,
        )
        # Aprire l'intervento vuol dire prendere in carico la segnalazione: senza
        # questo il ticket restava «Aperta» con un OdL gia' al lavoro.
        if ticket.stato == StatoTicket.APERTA:
            name, email, _ = _legacy_identity(request)
            cambia_stato_ticket(
                ticket,
                StatoTicket.IN_CARICO,
                utente_nome=name,
                utente_email=email,
                nota=f"Creato intervento #{wo.pk}",
            )

    wo_url = reverse("assets:wo_view", args=[wo.pk])
    return JsonResponse({
        "ok": True,
        "workorder_id": wo.pk,
        "workorder_url": wo_url,
        "numero": wo.pk,
        "title": wo.title,
        "asset_name": ticket.asset.name,
        "asset_tag": ticket.asset.asset_tag,
    })


def _sla_orario_context() -> dict:
    from tickets.sla import RICHIAMO_GIORNI, orario_sla

    inizio, fine = orario_sla()
    return {"inizio": inizio, "fine": fine, "richiamo_giorni": RICHIAMO_GIORNI}
