"""Segnalazioni (alert, ticket, incidenti) collegate a un PC o a un account, per le schede del SOC.

Collegamenti usati, niente ricerca nel testo libero:

- alert: evento sul dispositivo SOC con quel nome host, oppure evento il cui dato ``host``
  (Registro accessi), ``upn`` (Microsoft Entra) o ``account`` (Registro accessi, Entra) è il PC o
  uno degli account della persona;
- ticket: collegati a quegli alert (alert principale o alert aggiunti) oppure aperti a mano per quel
  PC o quell'account (``SoggettoTicket``);
- incidenti: collegati a quegli alert o a quei ticket.

Una sola funzione per scheda: i numeri del riquadro sono la lunghezza degli elenchi mostrati.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

GIORNI = 180
MASSIMO = 200
RIGHE = 10
TICKET_APERTI = ("new", "open", "in_progress")
INCIDENTI_APERTI = ("open", "contained")


def chiave(tipo: str, nome: str) -> str:
    from security.services.pc_copertura import norm

    nome = (nome or "").strip()
    return (norm(nome) if tipo == "pc" else nome.lower())[:255]


def collega(ticket, soggetti) -> int:
    """Segna a quali PC o account si riferisce un ticket. ``soggetti``: [(tipo, nome)]."""
    from security.models import SoggettoTicket

    voluti = {(t, chiave(t, n)) for t, n in soggetti if t in (SoggettoTicket.PC, SoggettoTicket.ACCOUNT)}
    voluti = {(t, c) for t, c in voluti if c}
    gia = set(SoggettoTicket.objects.filter(ticket=ticket).values_list("tipo", "chiave"))
    nuovi = [SoggettoTicket(ticket=ticket, tipo=t, chiave=c) for t, c in sorted(voluti - gia)]
    SoggettoTicket.objects.bulk_create(nuovi)
    return len(nuovi)


def _varianti(nomi) -> list[str]:
    """I dati JSON degli eventi si confrontano esatti: il nome com'è, minuscolo e maiuscolo."""
    out = set()
    for n in nomi:
        n = (n or "").strip()
        if n:
            out |= {n, n.lower(), n.upper()}
    return sorted(out)


# Alert del Registro accessi nati da file, stampe e USB (dati «riservati», R12): solo per chi consulta il registro.
MOTIVI_RISERVATI = ("file_massivi",)


def _riservato(alert) -> bool:
    from registro_log.ciclo import EVENT_TYPE

    ev = alert.event
    return (ev is not None and ev.event_type == EVENT_TYPE
            and str((ev.payload or {}).get("motivo") or "") in MOTIVI_RISERVATI)


def _raccogli(alert_q: Q, tipo: str, chiavi: list[str], *, riservati: bool = True) -> dict:
    from security.models import SecurityAlert, SecurityIncident, SecurityRemediationTicket

    da = timezone.now() - timedelta(days=GIORNI)
    alert = list(SecurityAlert.objects.filter(alert_q, created_at__gte=da).select_related("source", "event")
                 .order_by("-created_at", "-id").distinct()[:MASSIMO])
    if not riservati:
        alert = [a for a in alert if not _riservato(a)]
    ids = [a.pk for a in alert]
    ticket_q = Q(soggetti__tipo=tipo, soggetti__chiave__in=chiavi) if chiavi else Q(pk__in=[])
    if ids:
        ticket_q |= Q(alert_id__in=ids) | Q(linked_alerts__in=ids)
    ticket = list(SecurityRemediationTicket.objects.filter(ticket_q).distinct().order_by("-updated_at", "-id")[:MASSIMO])
    tids = [t.pk for t in ticket]
    incidenti = []
    if ids or tids:
        inc_q = Q(pk__in=[])
        if ids:
            inc_q |= Q(alerts__in=ids)
        if tids:
            inc_q |= Q(tickets__in=tids)
        incidenti = list(SecurityIncident.objects.filter(inc_q).distinct().order_by("-detected_at", "-id")[:MASSIMO])
    return {
        "giorni": GIORNI,
        "massimo": MASSIMO,
        "righe": RIGHE,
        "alert": alert[:RIGHE],
        "alert_n": len(alert),
        "ticket": ticket[:RIGHE],
        "ticket_n": len(ticket),
        "ticket_aperti": sum(1 for t in ticket if t.status in TICKET_APERTI),
        "incidenti": incidenti[:RIGHE],
        "incidenti_n": len(incidenti),
        "incidenti_aperti": sum(1 for i in incidenti if i.status in INCIDENTI_APERTI),
        "totale": len(alert) + len(ticket) + len(incidenti),
        "troncato": max(len(alert), len(ticket), len(incidenti)) >= MASSIMO,
    }


def per_pc(nome: str, assets=(), host_registro=()) -> dict:
    """Segnalazioni di un PC. ``assets``: dispositivi SOC con quel nome; ``host_registro``: nomi completi
    con cui il Registro accessi lo ha visto (es. ``PC01.dominio.local``)."""
    alert_q = Q(event__payload__host__in=_varianti([nome, *host_registro]))
    asset_ids = [a.pk for a in assets]
    if asset_ids:
        alert_q |= Q(event__asset_id__in=asset_ids)
    return _raccogli(alert_q, "pc", [chiave("pc", nome)] if chiave("pc", nome) else [])


def per_account(nomi, *, riservati: bool = False) -> dict:
    """Segnalazioni che riguardano una persona, per tutti i suoi account (UPN, account AD, alias).

    ``riservati``: anche gli alert nati da file, stampe e USB (solo per chi può consultare il registro accessi).
    """
    v = _varianti(nomi)
    alert_q = Q(event__payload__upn__in=v) | Q(event__payload__account__in=v) if v else Q(pk__in=[])
    chiavi = sorted({chiave("account", n) for n in nomi if (n or "").strip()})
    return _raccogli(alert_q, "account", chiavi, riservati=riservati)
