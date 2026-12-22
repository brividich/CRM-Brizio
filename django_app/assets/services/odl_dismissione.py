"""Uscita dagli ordini di lavoro: cosa fare di quelli ancora aperti, uno per uno.

Gli OdL non si creano piu' (``ASSETS_ODL_CREAZIONE``): le straordinarie sono ticket, le
manutenzioni programmate si registrano sulla scadenza. La tabella resta: porta allegati,
registro, ricambi e ingressi in reception dello storico.
"""
from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import MaintenanceOccurrence, WorkOrder, WorkOrderLog

AZIONE_TICKET = "ticket"
AZIONE_ANNULLA = "annulla"
AZIONI = (AZIONE_TICKET, AZIONE_ANNULLA)


def creazione_attiva() -> bool:
    return bool(getattr(settings, "ASSETS_ODL_CREAZIONE", False))


def _nome(user) -> str:
    return (user.get_full_name() or user.get_username() or "").strip() if user is not None else ""


def proposta(odl) -> tuple[str, str]:
    """(azione consigliata, perche'). Vuota se decide solo la persona."""
    if odl.n_scadenze:
        return AZIONE_ANNULLA, "Le manutenzioni raccolte tornano nello Scadenzario, da registrare lì."
    if odl.ticket_id:
        return AZIONE_ANNULLA, f"Il lavoro continua nel ticket {odl.ticket.numero_ticket}."
    if odl.kind == WorkOrder.KIND_CORRECTIVE:
        return AZIONE_TICKET, "Lavoro straordinario: continua come ticket."
    return "", "Scegli tu: ticket se è ancora da fare, annulla se non serve più."


def da_sistemare(queryset) -> list:
    righe = list(
        queryset.filter(status=WorkOrder.STATUS_OPEN)
        .select_related("asset", "assigned_to", "supplier", "ticket").order_by("opened_at", "id")
    )
    raccolte: dict[int, int] = {}
    for pk in MaintenanceOccurrence.objects.filter(
        work_order__status=WorkOrder.STATUS_OPEN, status=MaintenanceOccurrence.STATUS_OPEN
    ).values_list("work_order_id", flat=True):
        raccolte[pk] = raccolte.get(pk, 0) + 1
    for odl in righe:
        odl.n_scadenze = raccolte.get(odl.pk, 0)
        odl.proposta, odl.proposta_motivo = proposta(odl)
    return righe


def crea_ticket(*, asset, titolo, descrizione, user, supplier=None, assegnato=None, priorita="MEDIA", avvisa=True):
    """Ticket di straordinaria su un asset (IT su PC e server, altrimenti manutenzione)."""
    from tickets.models import Ticket, TipoTicket, get_categorie
    from tickets.services import avvisi

    from .lavori_ticket import tipo_straordinaria

    tipo = tipo_straordinaria(asset)
    codici = [codice for codice, _ in get_categorie(tipo)]
    ticket = Ticket.objects.create(
        tipo=tipo, titolo=titolo[:300], descrizione=descrizione or titolo,
        categoria="ALTRO" if "ALTRO" in codici else (codici[0] if codici else ""),
        priorita=priorita, asset=asset, delegato_fornitore=supplier,
        richiedente_nome=_nome(user), richiedente_email=getattr(user, "email", "") or "", richiedente_user=user,
        assegnato_a=_nome(assegnato), assegnato_email=getattr(assegnato, "email", "") or "",
        include_in_maintenance_register=tipo == TipoTicket.MAN,
    )
    if avvisa:
        avvisi.nuovo(ticket, autore_email=ticket.richiedente_email)
    return ticket


def _in_ticket(odl, user):
    from tickets.models import EsitoIntervento, PrioritaTicket, TicketIntervento
    from tickets.views import _silenzia_automazioni_import

    aperto = timezone.localtime(odl.opened_at)
    parti = [odl.description.strip(), f"Dall'intervento n. {odl.pk}, aperto il {aperto:%d/%m/%Y}."]
    if odl.due_at:
        parti.append(f"Da fare entro il {timezone.localtime(odl.due_at):%d/%m/%Y}.")
    if odl.is_waiting and odl.wait_reason:
        parti.append(f"In attesa: {odl.get_wait_reason_display()}.")
    if odl.notes:
        parti.append(odl.notes.strip())
    allegati = odl.attachments.count()
    if allegati:
        parti.append(f"Allegati sull'intervento originale: {allegati}.")
    priorita = {WorkOrder.PRIORITY_URGENT: PrioritaTicket.URGENTE, WorkOrder.PRIORITY_LOW: PrioritaTicket.BASSA}
    # Nessuna mail: e' lavoro gia' noto che cambia posto, non una segnalazione nuova.
    ticket = crea_ticket(
        asset=odl.asset, titolo=odl.title, descrizione="\n".join(p for p in parti if p), user=user,
        supplier=odl.supplier, assegnato=odl.assigned_to,
        priorita=priorita.get(odl.priority, PrioritaTicket.MEDIA), avvisa=False,
    )
    _silenzia_automazioni_import([ticket.pk], motivo="Ticket nato da un intervento già aperto: automazioni non eseguite")
    minuti = odl.intervention_duration_minutes or 0
    if minuti or odl.resolved_total_cost_eur:
        from decimal import Decimal

        # Il costo unico va fra i materiali: senza la divisione non si inventa la manodopera.
        diviso = odl.labor_cost_eur is not None or odl.materials_cost_eur is not None
        TicketIntervento.objects.create(
            ticket=ticket, tecnico_nome=_nome(odl.assigned_to) or _nome(user), data_inizio=odl.started_at or odl.opened_at,
            ore_lavorate=(Decimal(minuti) / 60).quantize(Decimal("0.01")) if minuti else None,
            descrizione_lavoro=f"Lavoro già registrato sull'intervento n. {odl.pk}.", esito=EsitoIntervento.IN_CORSO,
            costo_manodopera_eur=odl.labor_cost_eur if diviso else None,
            materiali_costo_eur=odl.materials_cost_eur if diviso else odl.cost_eur,
        )
    if odl.downtime_minutes:
        ticket.ore_fermo_macchina = round(odl.downtime_minutes / 60, 2)
        ticket.save(update_fields=["ore_fermo_macchina", "updated_at"])
    return ticket


@transaction.atomic
def sistema(odl_id: int, azione: str, *, user, queryset=None) -> dict:
    """Applica la scelta a un OdL aperto. Ritorna ``{"ticket": Ticket|None, "scadenze": n}``."""
    if azione not in AZIONI:
        raise ValueError("Azione non riconosciuta.")
    base = queryset if queryset is not None else WorkOrder.objects.all()
    odl = WorkOrder.objects.select_for_update().filter(pk__in=base.filter(pk=odl_id).values("pk")).first()
    if odl is None or odl.status != WorkOrder.STATUS_OPEN:
        raise ValueError(f"L'intervento n. {odl_id} non è più aperto.")
    ticket = None
    if azione == AZIONE_TICKET and odl.occurrences.filter(status=MaintenanceOccurrence.STATUS_OPEN).exists():
        raise ValueError(f"L'intervento n. {odl_id} raccoglie manutenzioni programmate: si registrano dallo Scadenzario.")
    if azione == AZIONE_TICKET:
        ticket = odl.ticket or _in_ticket(odl, user)
        odl.ticket = ticket
    scadenze = MaintenanceOccurrence.objects.filter(work_order=odl, status=MaintenanceOccurrence.STATUS_OPEN).update(
        work_order=None, execution_day=None, updated_at=timezone.now())
    odl.status = WorkOrder.STATUS_CANCELED
    odl.closed_at = timezone.now()
    odl.save(update_fields=["status", "closed_at", "ticket"])
    nota = f"Continua nel ticket {ticket.numero_ticket}." if ticket else "Annullato: gli ordini di lavoro non si usano più."
    if scadenze:
        nota += f" {scadenze} manutenzioni tornate nello Scadenzario."
    WorkOrderLog.objects.create(work_order=odl, note=nota, author=user)
    return {"ticket": ticket, "scadenze": scadenze}
