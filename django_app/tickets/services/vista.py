"""Dati di presentazione condivisi dalle pagine ticket: percorso, iniziali,
ultimo messaggio e conversazione in ordine di tempo.

Nessuna regola di permesso qui: chi chiama passa commenti e allegati già
filtrati (le note interne arrivano solo a gestori e amministratori)."""
from __future__ import annotations

from datetime import datetime, timezone as dt_timezone

from django.db.models import OuterRef, Subquery

from tickets.models import StatoTicket, Ticket, TicketCommento

_MIN = datetime.min.replace(tzinfo=dt_timezone.utc)

STATI_IN_CORSO = (StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA)
STATI_CONCLUSI = (StatoTicket.CHIUSO, StatoTicket.ANNULLATO)

# Passo raggiunto per stato (0 Inviato … 4 Chiuso): usato dalla barretta a 5 tacche.
PASSO_STATO = {
    StatoTicket.APERTA: 1, StatoTicket.IN_CARICO: 2, StatoTicket.IN_ATTESA: 3,
    StatoTicket.RISOLTO: 4, StatoTicket.CHIUSO: 5, StatoTicket.ANNULLATO: 0,
}


def iniziali(nome: str) -> str:
    parti = [p for p in (nome or "").replace(".", " ").split() if p]
    return "".join(p[0] for p in parti[:2]).upper() or "?"


def con_ultimo_messaggio(qs):
    """Annota testo, autore e data dell'ultimo commento visibile al richiedente."""
    ultimo = TicketCommento.objects.filter(ticket=OuterRef("pk"), is_interno=False).order_by("-created_at", "-pk")
    return qs.annotate(
        ult_testo=Subquery(ultimo.values("testo")[:1]),
        ult_autore=Subquery(ultimo.values("autore_nome")[:1]),
        ult_quando=Subquery(ultimo.values("created_at")[:1]),
    )


def percorso(ticket: Ticket, *, etichette=None) -> list[dict]:
    """Cinque passi con data: Inviato, Preso in carico, In lavorazione (o In attesa),
    Risolto, Chiuso. Le date vengono dal registro degli stati; per i ticket vecchi
    senza registro si usano i campi del ticket."""
    log = list(ticket.stato_log.all())

    def primo(*stati):
        return next((r.created_at for r in log if r.a_stato in stati), None)

    def ultimo(*stati):
        return next((r.created_at for r in reversed(log) if r.a_stato in stati), None)

    nomi = list(etichette or ("Inviato", "Preso in carico", "In lavorazione", "Risolto", "Chiuso"))
    if ticket.stato == StatoTicket.IN_ATTESA:
        nomi[2] = "In attesa"
    date = [
        ticket.created_at,
        ticket.data_presa_in_carico or primo(StatoTicket.IN_CARICO),
        ticket.data_primo_intervento or primo(StatoTicket.IN_ATTESA) or None,
        ultimo(StatoTicket.RISOLTO),
        ticket.closed_at if ticket.stato == StatoTicket.CHIUSO else None,
    ]
    attuale = {StatoTicket.APERTA: 0, StatoTicket.IN_CARICO: 1, StatoTicket.IN_ATTESA: 2,
               StatoTicket.RISOLTO: 3, StatoTicket.CHIUSO: 4}.get(ticket.stato)
    if ticket.stato == StatoTicket.IN_CARICO and date[2]:
        attuale = 2
    passi = []
    for i, nome in enumerate(nomi):
        if ticket.stato == StatoTicket.ANNULLATO:
            classe = "d" if i == 0 else ""
        elif ticket.stato == StatoTicket.CHIUSO or i < attuale:
            classe = "d"
        elif i == attuale:
            classe = "c"
        else:
            classe = ""
        passi.append({"nome": nome, "data": date[i] if classe else None, "classe": classe})
    if ticket.stato == StatoTicket.ANNULLATO:
        passi[-1] = {"nome": "Annullato", "data": ticket.closed_at or ultimo(StatoTicket.ANNULLATO), "classe": "ko"}
    return passi


def _stessa_persona(nome: str, email: str, io_nome: str, io_email: str) -> bool:
    if email and io_email:
        return email.strip().lower() == io_email.strip().lower()
    return bool(nome and io_nome) and nome.strip().lower() == io_nome.strip().lower()


def conversazione(ticket: Ticket, commenti, allegati, *, io_nome: str, io_email: str) -> list[dict]:
    """Eventi in ordine di tempo: richiesta iniziale, commenti, cambi di stato,
    interventi. Gli allegati si agganciano al messaggio della stessa persona entro
    due minuti; altrimenti diventano un messaggio a sé."""
    eventi: list[dict] = []
    rich_me = _stessa_persona(ticket.richiedente_nome, ticket.richiedente_email, io_nome, io_email)
    eventi.append({
        "tipo": "msg", "quando": ticket.created_at, "autore": ticket.richiedente_nome or "Richiedente",
        "email": ticket.richiedente_email, "testo": ticket.descrizione, "me": rich_me, "rich": True,
        "interno": False, "file": [],
    })
    for c in commenti:
        eventi.append({
            "tipo": "msg", "quando": c.created_at, "autore": c.autore_nome or "Utente", "email": c.autore_email,
            "testo": c.testo, "me": _stessa_persona(c.autore_nome, c.autore_email, io_nome, io_email),
            "rich": _stessa_persona(c.autore_nome, c.autore_email, ticket.richiedente_nome, ticket.richiedente_email),
            "interno": bool(c.is_interno), "file": [],
        })
    for log in ticket.stato_log.all():
        if not log.da_stato and log.a_stato == StatoTicket.APERTA:
            continue
        eventi.append({"tipo": "stato", "quando": log.created_at, "autore": log.utente_nome,
                       "a": log.a_stato, "label": log.label_a, "nota": log.nota})
    for iv in ticket.interventi.all():
        eventi.append({"tipo": "intervento", "quando": iv.data_inizio or iv.created_at, "autore": iv.tecnico_nome,
                       "label": iv.label_esito, "testo": iv.descrizione_lavoro or iv.azioni_svolte or "",
                       "ore": iv.durata_ore})
    eventi.sort(key=lambda e: e["quando"] or _MIN)

    messaggi = [e for e in eventi if e["tipo"] == "msg"]
    for a in sorted(allegati, key=lambda x: x.uploaded_at or _MIN):
        vicino = None
        for m in messaggi:
            if not (m["quando"] and a.uploaded_at):
                continue
            stesso = _stessa_persona(m["autore"], m["email"], a.uploaded_by_nome, a.uploaded_by_email)
            if stesso and abs((a.uploaded_at - m["quando"]).total_seconds()) <= 120:
                vicino = m
                break
        if vicino is not None:
            vicino["file"].append(a)
            continue
        nuovo = {"tipo": "msg", "quando": a.uploaded_at, "autore": a.uploaded_by_nome or a.uploaded_by_ditta or "Utente",
                 "email": a.uploaded_by_email, "testo": a.descrizione or "",
                 "me": _stessa_persona(a.uploaded_by_nome, a.uploaded_by_email, io_nome, io_email),
                 "rich": False, "interno": False, "file": [a]}
        eventi.append(nuovo)
        messaggi.append(nuovo)
    eventi.sort(key=lambda e: e["quando"] or _MIN)
    for e in eventi:
        e["iniziali"] = iniziali(e.get("autore", ""))
    return eventi


def percorso_breve(stato: str) -> list[dict]:
    """Percorso senza date (schede ed elenchi): nessuna query sul registro stati."""
    nomi = ["Inviato", "Preso in carico", "In lavorazione", "Risolto", "Chiuso"]
    if stato == StatoTicket.IN_ATTESA:
        nomi[2] = "In attesa"
    attuale = {StatoTicket.APERTA: 0, StatoTicket.IN_CARICO: 1, StatoTicket.IN_ATTESA: 2,
               StatoTicket.RISOLTO: 3, StatoTicket.CHIUSO: 5}.get(stato, 0)
    return [{"nome": n, "classe": "d" if i < attuale else ("c" if i == attuale else "")} for i, n in enumerate(nomi)]
