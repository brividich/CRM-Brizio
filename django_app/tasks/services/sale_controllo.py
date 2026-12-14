"""Controllo periodico delle prenotazioni delle sale in Outlook (schedule ``sale_controllo_outlook``).

Ogni due ore, nelle ore di lavoro, rilegge da Outlook le prenotazioni future del portale che hanno un
evento (incontri KICK-OFF, visite della reception, giornate di formazione) e salva la risposta della
sala. Se la sala è stata rifiutata o la prenotazione è stata cancellata in Outlook, avvisa una volta
per mail chi aveva prenotato: nel portale la sala non risulta più occupata (``sale.disponibilita_giorno``).
Un errore di Outlook su una prenotazione non ferma le altre e non cambia niente.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from .sale import RISPOSTE_PERSE, risposta_in_outlook

logger = logging.getLogger(__name__)

GIORNI_AVANTI = 60
# Le giornate di formazione non hanno un campo per la risposta: l'avviso già mandato si ricorda qui.
CACHE_AVVISO_LEZIONE = "sale_controllo:lezione:{pk}:{risposta}"
CACHE_DURATA = 60 * 60 * 24 * GIORNI_AVANTI


def _link(nome: str, *args) -> str:
    base = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    try:
        percorso = reverse(nome, args=args)
    except Exception:  # noqa: BLE001
        return ""
    return f"{base}{percorso}" if base else ""


def _avvisa(destinatari, *, sala: str, cosa: str, quando: str, risposta: str, link: str = "") -> bool:
    from core.email_utils import send_hub_mail

    indirizzi = sorted({(e or "").strip().lower() for e in destinatari if e and "@" in e})
    if not indirizzi:
        return False
    perche = ("la sala ha rifiutato la prenotazione: in quell'orario è già occupata"
              if risposta == "declined" else "la prenotazione della sala è stata cancellata in Outlook")
    testo = (f"{cosa} del {quando}: {perche}.\n"
             f"Nel portale la {sala} non risulta più occupata da te. Se ti serve ancora, prenotala di nuovo "
             "(o scegline un'altra) dal portale o da Outlook.")
    if link:
        testo += f"\n\nApri: {link}"
    try:
        send_hub_mail(f"{sala}: prenotazione persa per {quando}", testo, indirizzi,
                      title="Sala riunioni non più prenotata", email_type="Sale riunioni", badge="Sala")
    except Exception as exc:  # noqa: BLE001 - la risposta è già salvata; il prossimo giro non riprova la mail
        logger.warning("Sale: avviso prenotazione persa non inviato (%s): %s", cosa, exc)
        return False
    return True


def _leggi(sala_email: str, organizzatore: str, event_id: str, esito: dict) -> str | None:
    try:
        return risposta_in_outlook(sala_email, organizzatore, event_id)
    except Exception as exc:  # noqa: BLE001
        esito["errori"] += 1
        logger.warning("Sale: risposta Outlook non letta (%s): %s", sala_email, exc)
        return None


def controlla_prenotazioni_sale() -> dict:
    from core.outlook_calendar import graph_ready

    esito = {"lette": 0, "perse": 0, "avvisi": 0, "errori": 0}
    if not graph_ready():
        esito["saltato"] = "Outlook non configurato"
        return esito
    oggi = timezone.localdate()
    fino = oggi + timedelta(days=GIORNI_AVANTI)
    adesso = timezone.now()

    from ..models import KickoffMeeting, MeetingStatus

    for m in (KickoffMeeting.objects.select_related("sala", "project", "created_by")
              .filter(data__gte=oggi, data__lte=fino, sala__isnull=False).exclude(sala__email="")
              .exclude(outlook_event_id="").exclude(stato=MeetingStatus.ANNULLATO)):
        risposta = _leggi(m.sala.email, m.outlook_organizer_email, m.outlook_event_id, esito)
        if risposta is None:
            continue
        esito["lette"] += 1
        prima = m.sala_risposta
        KickoffMeeting.objects.filter(pk=m.pk).update(sala_risposta=risposta, sala_risposta_at=adesso)
        if risposta in RISPOSTE_PERSE and prima != risposta:
            esito["perse"] += 1
            quando = f"{m.data:%d/%m/%Y}" + (f" alle {m.ora:%H:%M}" if m.ora else "")
            if _avvisa([m.outlook_organizer_email, getattr(m.created_by, "email", "")], sala=m.sala.nome,
                       cosa=f"Incontro {m.numero} di {m.project.name}", quando=quando, risposta=risposta,
                       link=_link("tasks:project_meeting_detail", m.project_id, m.pk)):
                esito["avvisi"] += 1

    from reception.models import Preregistrazione

    for p in (Preregistrazione.objects.select_related("sala")
              .filter(data_visita__gte=oggi, data_visita__lte=fino, sala__isnull=False, scade_il__gte=adesso)
              .exclude(sala__email="").exclude(outlook_event_id="")):
        risposta = _leggi(p.sala.email, p.outlook_organizer_email, p.outlook_event_id, esito)
        if risposta is None:
            continue
        esito["lette"] += 1
        prima = p.sala_risposta
        Preregistrazione.objects.filter(pk=p.pk).update(sala_risposta=risposta, sala_risposta_at=adesso)
        if risposta in RISPOSTE_PERSE and prima != risposta:
            esito["perse"] += 1
            quando = f"{p.data_visita:%d/%m/%Y}" + (f" alle {p.ora_inizio:%H:%M}" if p.ora_inizio else "")
            # Nel testo solo «visita ospiti», mai il nome dell'ospite (come nella griglia).
            if _avvisa([p.referente_email, p.outlook_organizer_email], sala=p.sala.nome, cosa="La visita ospiti",
                       quando=quando, risposta=risposta, link=_link("reception:annuncia")):
                esito["avvisi"] += 1

    try:
        from anagrafica.models_formazione import TrainingLesson
    except Exception:  # noqa: BLE001
        return esito
    for lz in (TrainingLesson.objects.select_related("sessione", "sessione__sala", "sessione__corso")
               .filter(data__gte=oggi, data__lte=fino, sessione__sala__isnull=False)
               .exclude(sessione__sala__email="").exclude(outlook_event_id="").exclude(sessione__stato="ANNULLATA")):
        risposta = _leggi(lz.sessione.sala.email, lz.outlook_organizer_email, lz.outlook_event_id, esito)
        if risposta is None:
            continue
        esito["lette"] += 1
        if risposta in RISPOSTE_PERSE and cache.add(CACHE_AVVISO_LEZIONE.format(pk=lz.pk, risposta=risposta), 1, CACHE_DURATA):
            esito["perse"] += 1
            quando = f"{lz.data:%d/%m/%Y}" + (f" alle {lz.ora_inizio:%H:%M}" if lz.ora_inizio else "")
            if _avvisa([lz.outlook_organizer_email], sala=lz.sessione.sala.nome,
                       cosa=f"La giornata di formazione «{lz.sessione.corso.titolo}»", quando=quando, risposta=risposta):
                esito["avvisi"] += 1
    return esito
