"""«Delega al fornitore»: dal ticket del SOC nasce il ticket HUB (modulo Ticket) assegnato alla ditta esterna.

I due ticket restano collegati (``SecurityRemediationTicket.ticket_hub``): l'intervento compare nella scheda
del fornitore (sezione Manutenzione, ticket delegati) e lo stato si segue da entrambe le parti. Il fornitore
proposto è il «Fornitore IT di supporto» delle impostazioni ISO, se il nome corrisponde a una ditta registrata.
"""
from __future__ import annotations

from django.urls import reverse

PRIORITA = {"critical": "URGENTE", "high": "ALTA", "medium": "MEDIA", "warning": "MEDIA", "low": "BASSA", "info": "BASSA"}


def fornitore_it():
    """La ditta del «Fornitore IT di supporto» (Impostazioni › ruoli ISO), se il nome corrisponde a un fornitore attivo."""
    from anagrafica.models import Fornitore
    from security.services import soc_settings
    from security.services.identita import _nome_ditta

    testo = _nome_ditta(soc_settings.value("iso.ruoli.fornitore") or "")
    if not testo:
        return None
    for f in Fornitore.objects.filter(is_active=True).only("id", "ragione_sociale"):
        nome = _nome_ditta(f.ragione_sociale)
        if nome and (nome == testo or nome in testo or testo in nome):
            return f
    return None


def fornitori_proposti():
    """Ditte IT e di manutenzione attive, la ditta IT di supporto per prima."""
    from anagrafica.models import Fornitore

    supporto = fornitore_it()
    elenco = list(Fornitore.objects.filter(is_active=True).order_by("ragione_sociale").only("id", "ragione_sociale", "categoria"))
    elenco.sort(key=lambda f: (f != supporto, f.categoria != Fornitore.CATEGORIA_IT, f.ragione_sociale.casefold()))
    return elenco, supporto


def _categoria(case, asset) -> str:
    from tickets.models import get_categorie, TipoTicket

    codici = {c for c, _ in get_categorie(TipoTicket.IT)}
    tipo = (getattr(asset, "asset_type", "") or "").upper() if asset else ""
    for codice in ("SERVER" if "SERVER" in tipo else "PC", "ALTRO_IT"):
        if codice in codici:
            return codice
    return next(iter(codici), "ALTRO_IT")


def delega(case, fornitore, user, *, nota: str = "", url_soc: str = ""):
    """Crea il ticket HUB delegato alla ditta e lo collega al ticket SOC. Ritorna il ticket HUB."""
    from security.services.cases import case_alerts
    from security.services.incidents import assets_degli_alert
    from tickets.models import StatoTicket, Ticket, TicketCommento, TipoTicket

    if case.ticket_hub_id:
        return case.ticket_hub
    assets = assets_degli_alert(case_alerts(case))
    asset = assets[0] if assets else None
    nome = (user.get_full_name() or user.get_username()) if getattr(user, "pk", None) else "Security Center"
    righe = [case.description or case.title, "", f"Dal ticket #{case.pk} del Security Center: {url_soc}" if url_soc else f"Dal ticket #{case.pk} del Security Center."]
    if nota:
        righe += ["", f"Nota per la ditta: {nota}"]
    if len(assets) > 1:
        righe += ["", "PC coinvolti: " + ", ".join(str(a) for a in assets)]
    ticket = Ticket.objects.create(
        tipo=TipoTicket.IT, titolo=case.title[:300], descrizione="\n".join(righe), categoria=_categoria(case, asset),
        priorita=PRIORITA.get(str(case.severity or "").lower(), "MEDIA"), asset=asset,
        richiedente_nome=nome[:200], richiedente_email=(getattr(user, "email", "") or "")[:200],
        richiedente_user=user if getattr(user, "pk", None) else None,
        delegato_fornitore=fornitore, stato=StatoTicket.IN_CARICO,
    )
    TicketCommento.objects.create(ticket=ticket, autore_nome=nome[:200], autore_email=(getattr(user, "email", "") or "")[:200],
                                  testo=f"Ticket delegato a: {fornitore.ragione_sociale} (dal Security Center, ticket #{case.pk})",
                                  is_interno=True)
    case.ticket_hub = ticket
    case.save(update_fields=["ticket_hub", "updated_at"])
    try:
        from tickets.services import avvisi as avvisi_ticket

        avvisi_ticket.assegnato(ticket, autore_email=getattr(user, "email", "") or "", autore_nome=nome)
    except Exception:  # noqa: BLE001 - l'avviso è un di più: il ticket resta creato
        import logging

        logging.getLogger(__name__).exception("Avviso del ticket %s delegato non inviato", ticket.pk)
    return ticket


def url_ticket_hub(ticket) -> str:
    return reverse("tickets:detail", args=[ticket.pk])
