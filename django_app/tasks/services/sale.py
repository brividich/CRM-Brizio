"""Sale riunioni degli incontri KICK-OFF: disponibilità del giorno e risposta della sala.

Due fonti, sempre insieme:
- il portale: gli incontri già fissati in quella sala (funziona anche senza Outlook);
- Outlook (Graph ``getSchedule``): occupato/libero delle caselle delle sale e dei
  partecipanti, se l'integrazione è configurata e autorizzata.
Un errore di Outlook non toglie mai la vista del portale.

Quando Outlook risponde comanda il calendario vero della sala: una prenotazione del portale che
era stata mandata in Outlook (ha l'evento) ma che nel calendario della sala non c'è più
(cancellata, rifiutata, spostata) non occupa la sala, e la griglia lo dice.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

from django.utils import timezone

from ..models import KickoffMeeting, MeetingRoom, MeetingStatus

logger = logging.getLogger(__name__)

ORA_INIZIO = 8
ORA_FINE = 19

RISPOSTE = {
    "accepted": ("Sala confermata", "ok"),
    "tentativelyAccepted": ("Sala in forse", "warn"),
    "declined": ("Sala rifiutata: è già occupata", "danger"),
    "none": ("In attesa della risposta della sala", "info"),
    "notResponded": ("In attesa della risposta della sala", "info"),
    "organizer": ("Sala confermata", "ok"),
    "cancellata": ("Prenotazione cancellata in Outlook: la sala è libera", "danger"),
}
# Risposte che vogliono dire «la sala non è più tua»: il controllo periodico avvisa chi aveva prenotato.
RISPOSTE_PERSE = ("declined", "cancellata")


def _hhmm(valore: datetime) -> str:
    return valore.strftime("%H:%M")


def finestra_incontro(meeting) -> tuple[datetime, datetime] | None:
    from ..meeting_outlook import meeting_duration_minutes

    if not meeting.ora:
        return None
    inizio = datetime.combine(meeting.data, meeting.ora)
    return inizio, inizio + timedelta(minutes=meeting_duration_minutes(meeting))


def _si_sovrappone(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def sale_attive():
    return MeetingRoom.objects.filter(attiva=True).order_by("ordine", "nome")


def incontri_in_sala(giorno: date, *, escludi_id=None):
    return incontri_in_sala_tra(giorno, giorno, escludi_id=escludi_id)


def incontri_in_sala_tra(dal: date, al: date, *, escludi_id=None):
    qs = (
        KickoffMeeting.objects.filter(data__range=(dal, al), sala__isnull=False)
        .exclude(stato=MeetingStatus.ANNULLATO)
        .select_related("project", "sala")
        .prefetch_related("agenda_rows")
    )
    if escludi_id:
        qs = qs.exclude(pk=escludi_id)
    return qs


def disponibilita_giorno(
    giorno: date, *, escludi_id=None, organizer_email: str = "", partecipanti: list[str] | None = None,
    sale=None, blocchi_extra: list[dict] | None = None,
) -> dict:
    """``sale``: le sale da mostrare (di norma tutte le attive). ``blocchi_extra``: altre prenotazioni
    del portale ``{sala_id, inizio, fine, titolo}`` che solo chi chiama conosce (la reception passa le
    sue visite: il KICK-OFF non le vede, per lui la sala risulta occupata solo da Outlook)."""
    sale = list(sale_attive() if sale is None else sale)
    righe = {s.pk: {"id": s.pk, "nome": s.nome, "email": s.email, "capienza": s.capienza, "blocchi": []} for s in sale}
    # Prenotazioni del portale per sala: (finestra, titolo, mandata in Outlook?).
    portale: dict[int, list[tuple[tuple[datetime, datetime], str, bool]]] = {}
    for m in incontri_in_sala(giorno, escludi_id=escludi_id):
        finestra = finestra_incontro(m)
        if finestra is None or m.sala_id not in righe:
            continue
        portale.setdefault(m.sala_id, []).append(
            (finestra, f"Incontro {m.numero} · {m.project.name}", bool(m.outlook_event_id)))
    for v in list(blocchi_extra or []) + _blocchi_formazione(giorno):
        if v["sala_id"] not in righe:
            continue
        portale.setdefault(v["sala_id"], []).append(((v["inizio"], v["fine"]), v["titolo"], bool(v.get("organizzatore"))))

    esito = {
        "giorno": giorno.isoformat(), "ora_inizio": ORA_INIZIO, "ora_fine": ORA_FINE,
        "sale": list(righe.values()), "partecipanti": None, "outlook": "non_configurato", "outlook_msg": "",
    }

    def metti_portale(letti: dict[int, list[tuple[datetime, datetime]]] | None = None) -> int:
        """Blocchi del portale nella griglia; ``letti``: occupazioni Outlook delle sale lette. Ritorna gli scartati."""
        scartati = 0
        for sala_id, voci in portale.items():
            outlook = (letti or {}).get(sala_id)
            for finestra, titolo, in_outlook in voci:
                if in_outlook and outlook is not None and not any(_si_sovrappone(finestra, o) for o in outlook):
                    scartati += 1
                    continue
                righe[sala_id]["blocchi"].append({
                    "inizio": _hhmm(finestra[0]), "fine": _hhmm(finestra[1]), "fonte": "portale", "titolo": titolo,
                })
        return scartati

    from core.outlook_calendar import get_schedule, graph_ready

    caselle_sale = {s.email.lower(): s.pk for s in sale if s.email}
    persone = [e for e in (partecipanti or []) if e and "@" in e][:15]
    if not graph_ready():
        metti_portale()
        esito["outlook_msg"] = "Outlook non configurato sul server: vedi solo gli incontri del portale."
        return esito
    if not organizer_email:
        metti_portale()
        esito["outlook_msg"] = "Manca un'email per interrogare Outlook: vedi solo gli incontri del portale."
        return esito
    if not caselle_sale and not persone:
        metti_portale()
        esito["outlook"] = "ok"
        return esito
    inizio = datetime.combine(giorno, time(ORA_INIZIO))
    fine = datetime.combine(giorno, time(ORA_FINE))
    escluso = None
    if escludi_id:
        corrente = KickoffMeeting.objects.filter(pk=escludi_id).prefetch_related("agenda_rows").first()
        escluso = finestra_incontro(corrente) if corrente else None
    try:
        calendario = get_schedule(
            organizer_email=organizer_email, emails=list(caselle_sale) + persone, start=inizio, end=fine,
        )
    except Exception as exc:
        logger.warning("Disponibilità sale da Outlook non letta (%s): %s", giorno, exc)
        metti_portale()
        esito["outlook"] = "errore"
        esito["outlook_msg"] = "Outlook non risponde o non autorizza la lettura dei calendari: vedi solo gli incontri del portale."
        return esito

    esito["outlook"] = "ok"
    avvisi = []
    letti: dict[int, list[tuple[datetime, datetime]]] = {}
    non_lette = []
    for casella, sala_id in caselle_sale.items():
        if casella not in calendario:
            # getSchedule risponde con un errore per quella casella: la sala non è stata letta.
            non_lette.append(righe[sala_id]["nome"])
            continue
        letti[sala_id] = [(item["start"], item["end"]) for item in calendario[casella]]
        for item in calendario[casella]:
            finestra = (item["start"], item["end"])
            # L'incontro che stai modificando e quelli del portale già in Outlook non si contano due volte.
            if escluso and finestra == escluso:
                continue
            if any(finestra == f for f, _t, _o in portale.get(sala_id, [])):
                continue
            righe[sala_id]["blocchi"].append({
                "inizio": _hhmm(item["start"]), "fine": _hhmm(item["end"]), "fonte": "outlook",
                "titolo": _titolo_outlook(item),
            })
    scartati = metti_portale(letti)
    if scartati == 1:
        avvisi.append("1 prenotazione del portale non è più nel calendario Outlook della sala "
                      "(cancellata o rifiutata in Outlook): non occupa la sala.")
    elif scartati:
        avvisi.append(f"{scartati} prenotazioni del portale non sono più nel calendario Outlook della sala "
                      "(cancellate o rifiutate in Outlook): non occupano la sala.")
    if non_lette:
        avvisi.append("Outlook non legge il calendario di " + ", ".join(non_lette)
                      + ": per " + ("questa sala" if len(non_lette) == 1 else "queste sale") + " vedi solo il portale.")
    esito["outlook_msg"] = " ".join(avvisi)
    if persone:
        nomi = _nomi_per_email(persone)
        blocchi = []
        for email in persone:
            for item in calendario.get(email.lower(), []):
                finestra = (item["start"], item["end"])
                if escluso and finestra == escluso:
                    continue
                blocchi.append({
                    "inizio": _hhmm(item["start"]), "fine": _hhmm(item["end"]), "fonte": "persona",
                    "titolo": f"{nomi.get(email.lower(), email)} occupato" + (" (fuori sede)" if item["status"] == "oof" else ""),
                })
        esito["partecipanti"] = {"n": len(persone), "blocchi": blocchi}
    return esito


def ancora_in_outlook(sala, finestra: tuple[datetime, datetime], organizzatore: str) -> bool:
    """La prenotazione del portale c'è ancora nel calendario Outlook della sala? Nel dubbio sì.

    Serve ai controlli «sala già prenotata»: una prenotazione cancellata o rifiutata in Outlook
    non deve bloccare la sala. Senza Outlook, senza casella o con errore resta valida.
    """
    email = (getattr(sala, "email", "") or "").strip().lower()
    if not (email and organizzatore and "@" in organizzatore):
        return True
    from core.outlook_calendar import get_schedule, graph_ready

    if not graph_ready():
        return True
    try:
        calendario = get_schedule(organizer_email=organizzatore, emails=[email], start=finestra[0], end=finestra[1])
    except Exception as exc:  # noqa: BLE001 - nel dubbio la prenotazione resta
        logger.warning("Sala %s: calendario Outlook non letto per il controllo: %s", getattr(sala, "pk", "?"), exc)
        return True
    voci = calendario.get(email)
    if voci is None:
        return True
    return any(_si_sovrappone(finestra, (v["start"], v["end"])) for v in voci)


def _nomi_per_email(emails: list[str]) -> dict[str, str]:
    from django.contrib.auth import get_user_model

    nomi = {}
    for u in get_user_model().objects.filter(email__in=emails).only("email", "first_name", "last_name", "username"):
        nomi[(u.email or "").lower()] = u.get_full_name() or u.get_username()
    return nomi


def _blocchi_formazione(giorno: date) -> list[dict]:
    """Giornate di formazione con sala (Anagrafica → Formazione): anche loro occupano la sala."""
    try:
        from anagrafica.services.formazione_preparazione import blocchi_formazione
        return blocchi_formazione(giorno)
    except Exception:  # noqa: BLE001 - la disponibilità resta con gli incontri
        logger.warning("Sale: giornate di formazione non lette per %s", giorno, exc_info=True)
        return []


def conflitti_portale(meeting) -> list[str]:
    """Incontri del portale nella stessa sala che si sovrappongono a questo."""
    if not meeting.sala_id:
        return []
    finestra = finestra_incontro(meeting)
    if finestra is None:
        return []
    messaggi = []
    for altro in incontri_in_sala(meeting.data, escludi_id=meeting.pk).filter(sala_id=meeting.sala_id):
        f = finestra_incontro(altro)
        if f and _si_sovrappone(finestra, f) and (
            not altro.outlook_event_id or ancora_in_outlook(meeting.sala, f, altro.outlook_organizer_email)
        ):
            messaggi.append(
                f"La sala {meeting.sala.nome} è già prenotata dalle {_hhmm(f[0])} alle {_hhmm(f[1])} "
                f"per l'incontro {altro.numero} di {altro.project.name}."
            )
    for b in _blocchi_formazione(meeting.data):
        if b["sala_id"] == meeting.sala_id and _si_sovrappone(finestra, (b["inizio"], b["fine"])) and (
            not b.get("organizzatore") or ancora_in_outlook(meeting.sala, (b["inizio"], b["fine"]), b["organizzatore"])
        ):
            messaggi.append(
                f"La sala {meeting.sala.nome} è già prenotata dalle {_hhmm(b['inizio'])} alle {_hhmm(b['fine'])} "
                f"per una giornata di formazione."
            )
    return messaggi


def _titolo_outlook(item: dict) -> str:
    """Chi occupa la sala secondo Outlook (per le sale l'oggetto è di solito chi ha prenotato)."""
    chi = (item.get("subject") or "").strip()
    provvisoria = item.get("status") == "tentative"
    if not chi:
        return "Provvisoria in Outlook" if provvisoria else "Occupata in Outlook"
    return f"{chi} (provvisoria)" if provvisoria else chi


def risposta_in_outlook(sala_email: str, organizzatore: str, event_id: str) -> str:
    """Risposta della sala all'evento: ``accepted``, ``declined``…, ``cancellata`` se l'evento non c'è più
    o è annullato. Solleva l'errore se Outlook non risponde (chi chiama decide)."""
    from core.outlook_calendar import get_event

    try:
        evento = get_event(target_email=organizzatore, event_id=event_id)
    except RuntimeError as exc:
        if "HTTP 404" in str(exc):
            return "cancellata"
        raise
    if evento.get("isCancelled"):
        return "cancellata"
    for att in evento.get("attendees") or []:
        indirizzo = str((att.get("emailAddress") or {}).get("address") or "").lower()
        if indirizzo == (sala_email or "").lower():
            return str((att.get("status") or {}).get("response") or "none")
    # La sala non è più fra gli invitati: per lei la prenotazione non c'è.
    return "cancellata"


def aggiorna_risposta_sala(meeting) -> tuple[str, str]:
    """Legge da Outlook la risposta della sala all'invito e la salva. Ritorna (etichetta, classe)."""
    from core.outlook_calendar import graph_ready

    sala = meeting.sala if meeting.sala_id else None
    if sala is None or not sala.email:
        return ("", "")
    if not (graph_ready() and meeting.outlook_event_id and meeting.outlook_organizer_email):
        return ("Sala non prenotata in Outlook", "warn")
    risposta = risposta_in_outlook(sala.email, meeting.outlook_organizer_email, meeting.outlook_event_id)
    KickoffMeeting.objects.filter(pk=meeting.pk).update(sala_risposta=risposta, sala_risposta_at=timezone.now())
    meeting.sala_risposta = risposta
    return RISPOSTE.get(risposta, RISPOSTE["none"])
