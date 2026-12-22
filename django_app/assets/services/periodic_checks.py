"""Dominio delle verifiche periodiche sugli impianti.

Tutta la logica che cambia dati passa da qui (viste, import dello storico, test):
registrazione di una verifica, conferma, ricalcolo della prossima scadenza del tipo.
I rilievi non conformi restano segnalati sulla verifica: non aprono ordini di lavoro.
Vedi docs/ai/VERIFICHE_PERIODICHE.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Iterable

from django.db import transaction
from django.utils import timezone

from ..models import (
    PeriodicCheckAttachment,
    PeriodicCheckItem,
    PeriodicCheckResult,
    PeriodicCheckSession,
    PeriodicCheckType,
)

STATE_OVERDUE = "overdue"
STATE_DUE_SOON = "due_soon"
STATE_OK = "ok"
STATE_UNSCHEDULED = "unscheduled"

STATE_LABELS = {
    STATE_OVERDUE: "Scaduta",
    STATE_DUE_SOON: "In scadenza",
    STATE_OK: "In regola",
    STATE_UNSCHEDULED: "Da pianificare",
}


def type_state(check_type: PeriodicCheckType, today: date | None = None) -> str:
    today = today or timezone.localdate()
    due = check_type.next_due_date
    if due is None:
        return STATE_UNSCHEDULED
    if due < today:
        return STATE_OVERDUE
    if due <= today + timedelta(days=check_type.warning_days):
        return STATE_DUE_SOON
    return STATE_OK


@dataclass
class ResultInput:
    label: str
    result: str = PeriodicCheckResult.RESULT_OK
    note: str = ""
    item: PeriodicCheckItem | None = None
    kind: str = PeriodicCheckResult.KIND_ITEM
    point: object | None = None
    category: str = ""
    values: dict = field(default_factory=dict)


@dataclass
class SessionInput:
    check_type: PeriodicCheckType
    performed_on: date
    outcome: str
    technician: str = ""
    supplier_id: int | None = None
    notes: str = ""
    next_due_date: date | None = None
    results: list[ResultInput] = field(default_factory=list)
    source: str = PeriodicCheckSession.SOURCE_MANUAL
    status: str = PeriodicCheckSession.STATUS_CONFIRMED
    import_key: str = ""
    # Scadenze amministrative da chiudere e rinnovare (None = quella collegata al tipo).
    deadline_ids: list[int] | None = None
    # Adempimenti nei piani (applicazioni su asset) da registrare con questa verifica.
    assignment_ids: list[int] = field(default_factory=list)


def outcome_from_results(results: Iterable[ResultInput], *, fallback: str) -> str:
    """Una voce non OK rende la verifica "con rilievi" se l'utente la dava conforme."""
    if fallback == PeriodicCheckSession.OUTCOME_OK and any(
        r.result == PeriodicCheckResult.RESULT_KO for r in results
    ):
        return PeriodicCheckSession.OUTCOME_REMARKS
    return fallback


@transaction.atomic
def register_session(data: SessionInput, *, user=None, files: Iterable = ()) -> PeriodicCheckSession:
    session = PeriodicCheckSession.objects.create(
        check_type=data.check_type,
        performed_on=data.performed_on,
        technician=data.technician[:120],
        supplier_id=data.supplier_id or data.check_type.supplier_id,
        outcome=outcome_from_results(data.results, fallback=data.outcome),
        status=data.status,
        source=data.source,
        notes=data.notes,
        next_due_date=data.next_due_date,
        import_key=data.import_key[:255],
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
    for index, row in enumerate(data.results):
        PeriodicCheckResult.objects.create(
            session=session,
            item=row.item,
            kind=row.kind,
            point=row.point,
            category=row.category[:60],
            values=row.values,
            label=row.label[:255],
            result=row.result,
            note=row.note[:500],
            sort_order=(index + 1) * 10,
        )
    for upload in files:
        add_attachment(session, upload, user=user)
    if session.status == PeriodicCheckSession.STATUS_CONFIRMED:
        _stamp_confirmation(session, user)
        refresh_next_due(session.check_type)
        renew_deadlines(session, data.deadline_ids, user=user)
        session.piani_non_rinnovati = renew_plan_deadlines(session, data.assignment_ids, user=user)
    return session


def add_attachment(session: PeriodicCheckSession, upload, *, user=None, name: str = "") -> PeriodicCheckAttachment:
    return PeriodicCheckAttachment.objects.create(
        session=session,
        file=upload,
        original_name=(name or Path(getattr(upload, "name", "") or "").name)[:255],
        uploaded_by=user if getattr(user, "is_authenticated", False) else None,
    )


def _stamp_confirmation(session: PeriodicCheckSession, user) -> None:
    session.confirmed_by = user if getattr(user, "is_authenticated", False) else None
    session.confirmed_at = timezone.now()
    session.save(update_fields=["confirmed_by", "confirmed_at", "updated_at"])


@transaction.atomic
def confirm_session(session: PeriodicCheckSession, *, user=None) -> None:
    session.status = PeriodicCheckSession.STATUS_CONFIRMED
    session.save(update_fields=["status", "updated_at"])
    _stamp_confirmation(session, user)
    refresh_next_due(session.check_type)
    renew_linked_deadline(session, user=user)


def renew_linked_deadline(session: PeriodicCheckSession, *, user=None):
    """Rinnova la scadenza amministrativa collegata al tipo di verifica (es. verifica SAT).

    Ritorna l'esecuzione creata, o None. Vedi ``renew_deadlines``.
    """
    completions = renew_deadlines(session, None, user=user)
    return completions[0] if completions else None


def renew_deadlines(session: PeriodicCheckSession, deadline_ids=None, *, user=None) -> list:
    """Chiude e rinnova le scadenze amministrative adempiute da questa verifica.

    ``deadline_ids`` = scelte nella registrazione; ``None`` = solo quella collegata al tipo
    di verifica (registrazioni senza scelta: conferma di una scansione, import).
    Per ogni scadenza si registra un'esecuzione con la data e i documenti della verifica
    (senza copiarli) e la scadenza passa alla prossima data: per quella collegata la
    prossima scadenza della verifica; per le altre la periodicita' della scadenza,
    altrimenti quella della verifica; senza nessuna delle due la scadenza si chiude.
    Saltate: non attive, gia' rinnovate da questa verifica, con un'esecuzione piu' recente
    (verifica vecchia registrata dopo).
    """
    from ..models import (
        AssetAdministrativeDeadline,
        AssetAdministrativeDeadlineCompletion,
        AssetAdministrativeDeadlineCompletionAttachment,
    )

    check_type = session.check_type
    if session.status != PeriodicCheckSession.STATUS_CONFIRMED:
        return []
    if deadline_ids is None:
        deadline_ids = [check_type.administrative_deadline_id] if check_type.administrative_deadline_id else []
    ids = list(dict.fromkeys(int(i) for i in deadline_ids if i))
    if not ids:
        return []
    check_type.refresh_from_db(fields=["next_due_date"])
    check_due = check_type.next_due_date if check_type.next_due_date and check_type.next_due_date > session.performed_on else None
    author = user if getattr(user, "is_authenticated", False) else None
    note = f"Dalla verifica impianto «{check_type.name}» del {session.performed_on:%d/%m/%Y}: {session.get_outcome_display()}."
    if session.technician:
        note += f" Tecnico: {session.technician}."
    attachments = list(session.attachments.all())
    completions = []
    for deadline in AssetAdministrativeDeadline.objects.select_for_update().filter(pk__in=ids, is_active=True).order_by("pk"):
        if deadline.completions.filter(periodic_check_session=session).exists():
            continue
        if deadline.completions.filter(completed_on__gt=session.performed_on).exists():
            continue
        if deadline.pk == check_type.administrative_deadline_id:
            next_due = check_due or deadline.next_due_after(session.performed_on)
        else:
            next_due = deadline.next_due_after(session.performed_on) or check_due
        completion = AssetAdministrativeDeadlineCompletion.objects.create(
            deadline=deadline,
            completed_on=session.performed_on,
            completed_by=author,
            notes=note,
            next_due_date=next_due,
            periodic_check_session=session,
        )
        for attachment in attachments:
            AssetAdministrativeDeadlineCompletionAttachment.objects.create(
                completion=completion,
                file=attachment.file.name,
                original_name=attachment.original_name,
                uploaded_by=author,
            )
        if next_due is not None:
            deadline.due_date = next_due
            deadline.save(update_fields=["due_date", "updated_at"])
        else:
            deadline.is_active = False
            deadline.save(update_fields=["is_active", "updated_at"])
        completions.append(completion)
    return completions


def renew_plan_deadlines(session: PeriodicCheckSession, assignment_ids, *, user=None) -> list[str]:
    """Registra con questa verifica gli adempimenti che stanno nei piani di manutenzione.

    Data e documenti sono quelli della verifica (file condivisi, non copiati); la prossima
    scadenza la calcola il piano. Ritorna cosa non si e' potuto registrare e perche'."""
    from ..models import MaintenanceOccurrence, MaintenanceOccurrenceAttachment, MaintenancePlanAssignment
    from . import maintenance_domain as domain

    saltate: list[str] = []
    note = f"Dalla verifica impianto «{session.check_type.name}» del {session.performed_on:%d/%m/%Y}: {session.get_outcome_display()}."
    allegati = list(session.attachments.all())
    author = user if getattr(user, "is_authenticated", False) else None
    for assegnazione in MaintenancePlanAssignment.objects.filter(
        pk__in=list(assignment_ids or []), target_type=MaintenancePlanAssignment.TARGET_ASSET,
    ).select_related("plan", "asset"):
        nome = f"{assegnazione.asset.asset_tag} «{assegnazione.plan.label}»"
        fatte = MaintenanceOccurrence.objects.filter(
            plan=assegnazione.plan, asset=assegnazione.asset, status=MaintenanceOccurrence.STATUS_DONE)
        if fatte.filter(completed_on__gte=session.performed_on).exists():
            saltate.append(f"{nome}: c'è già una registrazione in questa data o dopo")
            continue
        try:
            with transaction.atomic():
                scadenza = MaintenanceOccurrence.objects.filter(
                    plan=assegnazione.plan, asset=assegnazione.asset, status=MaintenanceOccurrence.STATUS_OPEN,
                ).order_by("due_date", "id").first()
                if scadenza is None:
                    # Fatta prima del preavviso: la scadenza non e' ancora nata.
                    domain.generate_occurrences(
                        plan_ids=[assegnazione.plan_id],
                        asset_queryset=type(assegnazione.asset).objects.filter(pk=assegnazione.asset_id),
                        horizon_days=3660,
                    )
                    scadenza = MaintenanceOccurrence.objects.filter(
                        plan=assegnazione.plan, asset=assegnazione.asset, status=MaintenanceOccurrence.STATUS_OPEN,
                    ).order_by("due_date", "id").first()
                if scadenza is None:
                    saltate.append(f"{nome}: nessuna scadenza aperta")
                    continue
                for allegato in allegati:
                    MaintenanceOccurrenceAttachment.objects.create(
                        occurrence=scadenza, file=allegato.file.name, original_name=allegato.original_name, uploaded_by=author)
                domain.complete_occurrence(scadenza, completed_on=session.performed_on, user=user, notes=note)
        except domain.OccurrenceCompletionError as exc:
            saltate.append(f"{nome}: {exc}")
    return saltate


def deadline_link_issues(check_type: PeriodicCheckType) -> list[str]:
    """Controllo di coerenza verifica ↔ scadenza amministrativa, per la scheda della verifica."""
    issues: list[str] = []
    deadline = check_type.administrative_deadline
    if deadline is None:
        return issues
    if not deadline.is_active:
        issues.append("La scadenza amministrativa collegata non è più attiva.")
        return issues
    asset_id = check_type.system.asset_id if check_type.system_id else None
    if asset_id and deadline.asset_id != asset_id:
        issues.append("La scadenza è di un asset diverso da quello dell'impianto.")
    if check_type.next_due_date and deadline.due_date != check_type.next_due_date:
        issues.append(
            f"Date diverse: la verifica scade il {check_type.next_due_date:%d/%m/%Y}, "
            f"la scadenza amministrativa il {deadline.due_date:%d/%m/%Y}."
        )
    return issues


@transaction.atomic
def update_session(session: PeriodicCheckSession, *, performed_on, outcome: str, technician: str = "",
                   supplier_id=None, notes: str = "", next_due_date=None) -> None:
    session.performed_on = performed_on
    session.outcome = outcome
    session.technician = technician[:120]
    session.supplier_id = supplier_id
    session.notes = notes
    session.next_due_date = next_due_date
    session.save()
    refresh_next_due(session.check_type)


@transaction.atomic
def delete_session(session: PeriodicCheckSession) -> None:
    """Elimina la verifica con esiti e allegati (i file su disco vanno via con la riga)
    e ricalcola la scadenza del tipo dall'ultima verifica confermata rimasta."""
    check_type = session.check_type
    for attachment in list(session.attachments.all()):
        attachment.delete()
    session.delete()
    refresh_next_due(check_type)


def refresh_next_due(check_type: PeriodicCheckType) -> date | None:
    """Prossima scadenza = dall'ultima verifica confermata (la data indicata a mano
    vince, es. la scadenza scritta sul verbale DPR 462). Senza verifiche confermate
    la scadenza impostata a mano resta com'e'."""
    last = (
        check_type.sessions.filter(status=PeriodicCheckSession.STATUS_CONFIRMED)
        .order_by("-performed_on", "-id")
        .first()
    )
    if last is None:
        return check_type.next_due_date
    due = last.next_due_date or check_type.next_due_from(last.performed_on)
    if check_type.next_due_date != due:
        check_type.next_due_date = due
        check_type.save(update_fields=["next_due_date", "updated_at"])
    return due


def last_session(check_type: PeriodicCheckType) -> PeriodicCheckSession | None:
    return (
        check_type.sessions.filter(status=PeriodicCheckSession.STATUS_CONFIRMED)
        .order_by("-performed_on", "-id")
        .first()
    )


# ---------------------------------------------------------------------------
# Metodo planimetria: planimetrie, foglio con QR, lettura della scansione
# ---------------------------------------------------------------------------

class LayoutError(ValueError):
    """Planimetria o scansione non utilizzabile: il messaggio va mostrato all'utente."""


def create_layout(check_type: PeriodicCheckType, pdf_bytes: bytes, *, name: str = "",
                  exclude_areas: list | None = None, user=None):
    """Nuova versione della planimetria: estrae i punti e la rende quella attiva."""
    from django.core.files.base import ContentFile

    from ..models import PeriodicCheckLayout, PeriodicCheckPoint
    from . import periodic_layout

    try:
        points = periodic_layout.extract_points(pdf_bytes)
    except Exception as exc:  # PDF illeggibile
        raise LayoutError(f"PDF non leggibile: {exc}") from exc
    if len(points) < 3:
        raise LayoutError(
            "Nella planimetria non ho trovato i punti numerati. Riconosco due disegni: riquadro rosso con la X "
            "e numero rosso (luci di emergenza), oppure quadratino colorato con l'etichetta accanto (differenziali, "
            "es. «D12»). Serve il PDF vettoriale, non una scansione."
        )
    with transaction.atomic():
        version = (check_type.layouts.order_by("-version").values_list("version", flat=True).first() or 0) + 1
        layout = PeriodicCheckLayout(
            check_type=check_type, version=version, original_name=(name or "planimetria.pdf")[:255],
            exclude_areas=[[float(v) for v in area] for area in (exclude_areas or [])],
            notes=f"{len(points)} punti riconosciuti · {points[0].get('style', '')}"[:255],
            created_by=user if getattr(user, "is_authenticated", False) else None,
        )
        layout.source_pdf.save(name or "planimetria.pdf", ContentFile(pdf_bytes), save=False)
        layout.save()
        PeriodicCheckPoint.objects.bulk_create([
            PeriodicCheckPoint(layout=layout, code=p["code"], x=p["x"], y=p["y"], label_x=p["label_x"],
                               label_y=p["label_y"], sort_order=index)
            for index, p in enumerate(points)
        ])
        check_type.layouts.exclude(pk=layout.pk).update(is_active=False)
    return layout


def _layout_bytes(layout) -> bytes:
    with layout.source_pdf.open("rb") as handle:
        return handle.read()


def build_sheet_for(layout, *, token: str = ""):
    """PDF del foglio (con QR se c'e' il token) e la sua geometria."""
    from . import periodic_layout

    check_type = layout.check_type
    subtitle = f"{check_type.system.name} · {check_type.frequency_label.lower()} · planimetria v{layout.version}"
    return periodic_layout.build_sheet(
        _layout_bytes(layout),
        page_index=layout.page_index,
        title=check_type.name,
        subtitle=subtitle,
        token=token,
        categories=check_type.category_list,
        exclude_areas=layout.exclude_areas,
        printed_on=timezone.localdate() if token else None,
    )


@transaction.atomic
def issue_sheet(check_type: PeriodicCheckType, *, user=None) -> PeriodicCheckSession:
    """Verifica in stato «foglio stampato» con il suo token: il QR la ritrova."""
    from . import periodic_layout

    layout = None
    if check_type.method == PeriodicCheckType.METHOD_MEASURES:
        if not (check_type.items.filter(is_active=True).exists() and check_type.measure_fields.filter(is_active=True).exists()):
            raise LayoutError("Prima definisci i punti di misura e le grandezze (Modifica verifica).")
    else:
        layout = check_type.active_layout
        if layout is None:
            raise LayoutError("Questa verifica non ha ancora una planimetria.")
    token = periodic_layout.generate_token(lambda t: PeriodicCheckSession.objects.filter(sheet_token=t).exists())
    return PeriodicCheckSession.objects.create(
        check_type=check_type,
        performed_on=timezone.localdate(),
        outcome=PeriodicCheckSession.OUTCOME_OK,
        status=PeriodicCheckSession.STATUS_ISSUED,
        source=PeriodicCheckSession.SOURCE_PARSER,
        supplier_id=check_type.supplier_id,
        sheet_token=token,
        layout=layout,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )


def session_for_token(text: str) -> PeriodicCheckSession | None:
    from . import periodic_layout

    token = periodic_layout.token_from_qr(text)
    if not token:
        return None
    return PeriodicCheckSession.objects.select_related("check_type", "layout").filter(sheet_token=token).first()


def _code_key(code: str):
    from .periodic_layout import point_sort_key

    return point_sort_key(code)


def read_scan_into(session: PeriodicCheckSession, data: bytes, *, name: str = "", user=None) -> dict:
    """Legge la scansione, la allega e propone i punti segnati. Non conferma nulla."""
    from django.core.files.base import ContentFile

    from . import periodic_layout_reader as reader

    if session.is_confirmed:
        raise LayoutError("La verifica e' gia' confermata: la scansione non viene riletta.")
    if session.check_type.method == PeriodicCheckType.METHOD_MEASURES:
        return _attach_measure_scan(session, data, name=name, user=user)
    layout = session.layout or session.check_type.active_layout
    if layout is None:
        raise LayoutError("La verifica non ha una planimetria da confrontare.")
    template, geo = build_sheet_for(layout)
    points = []
    for p in layout.points.all():
        x, y = geo.to_sheet(p.x, p.y)
        lx, ly = geo.to_sheet(p.label_x if p.label_x is not None else p.x, p.label_y if p.label_y is not None else p.y)
        points.append({"code": p.code, "x": x, "y": y, "label_x": lx, "label_y": ly})
    try:
        result = reader.read_scan(
            data, template_pdf=template, points=points, search_rect=geo.plan_rect,
            exclude=[geo.rect_to_sheet(a) for a in layout.exclude_areas], unit=geo.scale, scan_name=name,
        )
    except Exception as exc:
        raise LayoutError(f"Scansione non leggibile: {exc}") from exc

    categories = session.check_type.category_list
    by_code = {p.code: p for p in layout.points.all()}
    file_name = name or "scansione.pdf"
    with transaction.atomic():
        add_attachment(session, ContentFile(data, name=file_name), user=user, name=file_name)
        add_attachment(session, ContentFile(result.overlay_png, name="lettura-automatica.png"), user=user,
                       name="lettura-automatica.png")
        session.results.filter(kind=PeriodicCheckResult.KIND_POINT, work_order__isnull=True).delete()
        for index, (code, kind) in enumerate(sorted(result.proposed.items(), key=lambda kv: _code_key(kv[0]))):
            category = categories[1] if kind == reader.KIND_PEN and len(categories) > 1 else categories[0]
            PeriodicCheckResult.objects.create(
                session=session, kind=PeriodicCheckResult.KIND_POINT, point=by_code.get(code),
                label=f"Punto {code}", category=category, result=PeriodicCheckResult.RESULT_KO,
                note=f"Letto dalla scansione ({kind})", sort_order=(index + 1) * 10,
            )
        session.layout = layout
        session.status = PeriodicCheckSession.STATUS_DRAFT
        session.reading = {
            "ok": result.ok,
            "registrazione": result.registration,
            "proposti": result.proposed,
            "non_associati": [{"colore": m.color, "tipo": m.kind, "vicini": m.candidates} for m in result.unmatched],
            "letta_il": timezone.now().isoformat(timespec="seconds"),
            "file": file_name,
        }
        session.save(update_fields=["layout", "status", "reading", "updated_at"])
    return session.reading


@transaction.atomic
def confirm_layout_session(session: PeriodicCheckSession, *, performed_on, technician: str = "",
                           decisions: dict[int, str], added: dict[str, str], user=None) -> None:
    """Conferma i punti: ``decisions`` = id esito -> categoria, o "" per scartarlo;
    ``added`` = codice punto -> categoria per quelli che la lettura non ha visto."""
    layout = session.layout
    by_code = {p.code: p for p in layout.points.all()} if layout else {}
    for result in session.results.filter(kind=PeriodicCheckResult.KIND_POINT):
        category = decisions.get(result.id)
        if category is None:
            continue
        if not category:
            if result.work_order_id is None:
                result.delete()
            continue
        result.category = category
        result.save(update_fields=["category"])
    existing = set(session.results.filter(kind=PeriodicCheckResult.KIND_POINT).values_list("point__code", flat=True))
    for code, category in added.items():
        if code in existing or code not in by_code:
            continue
        PeriodicCheckResult.objects.create(
            session=session, kind=PeriodicCheckResult.KIND_POINT, point=by_code[code], label=f"Punto {code}",
            category=category, result=PeriodicCheckResult.RESULT_KO, note="Aggiunto a mano alla conferma",
            sort_order=1000 + _code_key(code)[1],
        )
    has_ko = session.results.filter(result=PeriodicCheckResult.RESULT_KO).exists()
    session.performed_on = performed_on
    if technician:
        session.technician = technician[:120]
    session.outcome = PeriodicCheckSession.OUTCOME_REMARKS if has_ko else PeriodicCheckSession.OUTCOME_OK
    session.save(update_fields=["performed_on", "technician", "outcome", "updated_at"])
    confirm_session(session, user=user)


# ---------------------------------------------------------------------------
# Metodo misure: griglia punti x grandezze, soglie, foglio da compilare a mano
# ---------------------------------------------------------------------------

def measure_fields(check_type: PeriodicCheckType):
    return list(check_type.measure_fields.filter(is_active=True))


def build_measure_sheet_for(check_type: PeriodicCheckType, *, token: str = "") -> bytes:
    from . import periodic_layout

    return periodic_layout.build_measure_sheet(
        title=check_type.name,
        subtitle=f"{check_type.system.name} · {check_type.frequency_label.lower()}",
        token=token,
        rows=list(check_type.items.filter(is_active=True).values_list("label", flat=True)),
        fields=[{"label": f.label, "unit": f.unit, "range": f.range_text} for f in measure_fields(check_type)],
        printed_on=timezone.localdate() if token else None,
    )


def measure_input(label: str, *, item=None, values: dict, fields, replace: bool = False, note: str = "") -> ResultInput:
    """Riga misurata: fuori soglia o «da sostituire» -> rilievo non conforme."""
    out = [f for f in fields if f.is_out_of_range(values.get(f.id))]
    parts = [f"{f.label} fuori soglia ({f.range_label})" for f in out]
    if replace:
        parts.insert(0, "Da sostituire")
    if note:
        parts.append(note)
    return ResultInput(
        label=label, item=item, kind=PeriodicCheckResult.KIND_MEASURE,
        result=PeriodicCheckResult.RESULT_KO if (out or replace) else PeriodicCheckResult.RESULT_OK,
        category="Da sostituire" if replace else ("Fuori soglia" if out else ""),
        note="; ".join(parts),
        values={str(k): float(v) for k, v in values.items() if v is not None},
    )


def _attach_measure_scan(session: PeriodicCheckSession, data: bytes, *, name: str = "", user=None) -> dict:
    """Foglio a misure tornato dallo scanner: si allega, i valori li riporta una persona."""
    from django.core.files.base import ContentFile

    file_name = name or "scansione.pdf"
    with transaction.atomic():
        add_attachment(session, ContentFile(data, name=file_name), user=user, name=file_name)
        session.status = PeriodicCheckSession.STATUS_DRAFT
        session.reading = {
            "ok": True, "misure": True, "proposti": {},
            "letta_il": timezone.now().isoformat(timespec="seconds"), "file": file_name,
        }
        session.save(update_fields=["status", "reading", "updated_at"])
    return session.reading


@transaction.atomic
def confirm_measure_session(session: PeriodicCheckSession, *, performed_on, technician: str = "",
                            rows: list[ResultInput], user=None) -> None:
    """Scrive i valori riportati dal foglio e conferma la verifica."""
    session.results.filter(kind=PeriodicCheckResult.KIND_MEASURE, work_order__isnull=True).delete()
    for index, row in enumerate(rows):
        PeriodicCheckResult.objects.create(
            session=session, item=row.item, kind=PeriodicCheckResult.KIND_MEASURE, label=row.label[:255],
            result=row.result, category=row.category[:60], note=row.note[:500], values=row.values,
            sort_order=(index + 1) * 10,
        )
    has_ko = session.results.filter(result=PeriodicCheckResult.RESULT_KO).exists()
    session.performed_on = performed_on
    if technician:
        session.technician = technician[:120]
    session.outcome = PeriodicCheckSession.OUTCOME_REMARKS if has_ko else PeriodicCheckSession.OUTCOME_OK
    session.save(update_fields=["performed_on", "technician", "outcome", "updated_at"])
    confirm_session(session, user=user)
