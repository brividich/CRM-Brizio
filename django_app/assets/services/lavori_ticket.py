"""Manutenzioni straordinarie registrate nei ticket, lette come gli ordini di lavoro.

La straordinaria si apre con un ticket di manutenzione; gli OdL restano per lo storico.
Costi, ore, fermi e conteggi devono quindi sommare le due fonti: ``LavoroTicket`` ha gli
stessi attributi che i report leggono da ``WorkOrder``.

Un ticket da cui e' nato un OdL non annullato NON si conta: il lavoro e' gia' nell'OdL.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import urlencode

from django.urls import reverse


@dataclass
class LavoroTicket:
    ticket: object
    intervention_duration_minutes: int = 0
    downtime_minutes: int = 0
    labor_cost_eur: Decimal | None = None
    materials_cost_eur: Decimal | None = None

    is_ticket = True
    kind = "CORRECTIVE"
    status = "DONE"
    covered_by_contract = False
    assistance_contract = None

    def get_kind_display(self):
        return "Correttiva"

    @property
    def id(self):
        return self.ticket.pk

    pk = id

    @property
    def title(self):
        return self.ticket.titolo

    @property
    def display_number(self):
        return self.ticket.numero_ticket

    @property
    def asset(self):
        return self.ticket.asset

    @property
    def asset_id(self):
        return self.ticket.asset_id

    @property
    def supplier(self):
        return self.ticket.delegato_fornitore

    @property
    def supplier_id(self):
        return self.ticket.delegato_fornitore_id

    @property
    def opened_at(self):
        return self.ticket.created_at

    @property
    def closed_at(self):
        return self.ticket.closed_at

    @property
    def resolved_total_cost_eur(self) -> Decimal | None:
        if self.labor_cost_eur is None and self.materials_cost_eur is None:
            return None
        return (self.labor_cost_eur or Decimal("0")) + (self.materials_cost_eur or Decimal("0"))

    cost_eur = resolved_total_cost_eur

    @property
    def url(self):
        return reverse("tickets:gestione_detail", args=[self.ticket.pk])


def ticket_straordinari(*, conclusi: bool = True, request=None):
    """Ticket MAN del registro manutenzione, su un asset, senza un OdL che li rappresenti."""
    from tickets.models import StatoTicket, Ticket, TipoTicket

    from ..models import WorkOrder

    con_odl = WorkOrder.objects.filter(ticket__isnull=False).exclude(status=WorkOrder.STATUS_CANCELED)
    qs = Ticket.objects.filter(
        tipo=TipoTicket.MAN, asset__isnull=False, include_in_maintenance_register=True,
    ).exclude(pk__in=con_odl.values("ticket_id"))
    if conclusi:
        qs = qs.filter(stato__in=(StatoTicket.RISOLTO, StatoTicket.CHIUSO), closed_at__isnull=False)
    else:
        qs = qs.filter(stato__in=(StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA))
    if request is not None:
        from ..registro_permessi import MODULO_ODL
        from .visibilita import filtra_per_asset

        qs = filtra_per_asset(request, qs, MODULO_ODL)
    return qs


def _somma(valori):
    presenti = [v for v in valori if v is not None]
    return sum(presenti, Decimal("0")) if presenti else None


def da_ticket(ticket) -> LavoroTicket:
    minuti, manodopera, materiali = 0, [], []
    for sessione in ticket.interventi.all():
        minuti += round((sessione.durata_ore or 0) * 60)
        manodopera.append(sessione.costo_manodopera_eur)
        if sessione.materiali_costo_eur is not None:
            materiali.append(sessione.materiali_costo_eur)
        else:
            # Senza il totale dei materiali valgono i componenti sostituiti, se hanno un prezzo.
            materiali += [c.costo_unitario_eur * c.quantita for c in sessione.componenti_sostituiti.all()
                          if c.costo_unitario_eur is not None]
    return LavoroTicket(
        ticket=ticket,
        intervention_duration_minutes=max(0, minuti),
        downtime_minutes=max(0, round((ticket.ore_fermo_macchina or 0) * 60)),
        labor_cost_eur=_somma(manodopera),
        materials_cost_eur=_somma(materiali),
    )


def lavori_da_ticket(*, dal: date | None = None, prima_del: date | None = None, request=None, limite=50000,
                     **filtri) -> list[LavoroTicket]:
    """Straordinarie concluse nei ticket, dalla piu' recente.

    ``dal`` compreso, ``prima_del`` escluso (giorni locali); ``filtri`` sono lookup su ``Ticket``.
    """
    from .storico_asset import inizio_giorno

    qs = ticket_straordinari(request=request).filter(**filtri)
    if dal:
        qs = qs.filter(closed_at__gte=dal if isinstance(dal, datetime) else inizio_giorno(dal))
    if prima_del:
        qs = qs.filter(closed_at__lt=inizio_giorno(prima_del))
    qs = (qs.select_related("asset", "asset__asset_category", "delegato_fornitore")
          .prefetch_related("interventi__componenti_sostituiti").order_by("-closed_at", "-pk"))
    return [da_ticket(t) for t in qs[:limite]]


def costo_totale(lavori) -> Decimal:
    return sum((x.resolved_total_cost_eur or Decimal("0") for x in lavori), Decimal("0"))


def tipo_straordinaria(asset) -> str:
    """Su PC, server e stampanti il guasto lo segue l'IT, sul resto la manutenzione."""
    from .it_presentation import it_context

    return "IT" if it_context(asset) is not None else "MAN"


def url_nuova_straordinaria(request, asset, **precompila) -> str:
    """Modulo «Nuovo ticket» con l'asset gia' scelto; vuoto se la persona non puo' aprirne.

    ``precompila``: titolo, descrizione (valori proposti, l'utente li controlla)."""
    from tickets.views import _can_open_tickets

    tipo = tipo_straordinaria(asset)
    if not _can_open_tickets(request, tipo):
        return ""
    return f"{reverse('tickets:nuovo')}?{urlencode({'tipo': tipo, 'asset': asset.pk, **precompila})}"
