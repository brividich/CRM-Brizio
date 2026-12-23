"""Assenze degli iscritti e occupazione della sala, un mese alla volta, per la finestra delle lezioni (23/12/2026).

Una lettura sola per mese (Outlook compreso): la pagina segna i giorni sul calendario e avvisa sulle
righe. Sono avvisi, mai blocchi: una fonte che non risponde toglie solo la sua parte e lo si dice.
"""
from __future__ import annotations

import hashlib
import logging
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.core.cache import cache

from ..models_formazione import TrainingEnrollment, TrainingEnrollmentLesson, TrainingLesson

logger = logging.getLogger(__name__)


def limiti_mese(mese: str) -> tuple[date, date]:
    """«2027-01» → primo e ultimo giorno. ``ValueError`` se non è un mese."""
    primo = datetime.strptime(mese or "", "%Y-%m").date()
    if not 2000 <= primo.year <= 2100:
        raise ValueError("anno fuori intervallo")
    return primo, primo.replace(day=monthrange(primo.year, primo.month)[1])


def persone_impegnate(sessione, dal: date, al: date) -> tuple[dict[str, list[dict]], str]:
    """``{giorno: [{nome, cosa, da, a, gruppo}]}`` degli iscritti assenti o a un altro corso.
    ``da``/``a`` vuoti = tutto il giorno; ``gruppo`` = quello della persona, se l'edizione è divisa."""
    from ..views import _helpers

    iscritti = dict(TrainingEnrollment.objects.filter(sessione=sessione).exclude(stato="RITIRATO")
                    .values_list("legacy_anagrafica_id", "pk"))
    if not iscritti:
        return {}, ""
    gruppo_di = dict(TrainingEnrollmentLesson.objects.filter(
        enrollment__sessione=sessione, lezione__gruppo__isnull=False).values_list("enrollment_id", "lezione__gruppo"))
    nomi = _helpers._build_nomi_map()
    esito: dict[str, list[dict]] = defaultdict(list)

    def segna(giorno: date, lid: int, cosa: str, da: str = "", a: str = "") -> None:
        esito[giorno.isoformat()].append({"nome": nomi.get(lid) or f"#{lid}", "cosa": cosa, "da": da, "a": a,
                                          "gruppo": gruppo_di.get(iscritti[lid])})

    msg = ""
    try:
        from assenze.availability import assenze_per_anagrafica
        for lid, righe in assenze_per_anagrafica(list(iscritti), dal, al).items():
            visti = set()
            for r in righe:
                g, fine = max(r["data_inizio"], dal), min(r["data_fine"], al)
                while g <= fine:
                    if g not in visti:
                        visti.add(g)
                        segna(g, lid, r.get("tipo") or "Assenza")
                    g += timedelta(days=1)
    except Exception:  # noqa: BLE001 - l'avviso manca, la finestra continua
        logger.warning("Lezioni: assenze degli iscritti non lette", exc_info=True)
        msg = "Assenze non lette."

    altre = (TrainingLesson.objects.filter(data__range=(dal, al), sessione__iscrizioni__legacy_anagrafica_id__in=list(iscritti))
             .exclude(sessione=sessione).exclude(sessione__stato="ANNULLATA").distinct().select_related("sessione"))
    per_sessione = defaultdict(list)
    for lz in altre:
        per_sessione[lz.sessione_id].append(lz)
    for sid, lid in (TrainingEnrollment.objects.filter(sessione_id__in=list(per_sessione), legacy_anagrafica_id__in=list(iscritti))
                     .exclude(stato="RITIRATO").values_list("sessione_id", "legacy_anagrafica_id")):
        for lz in per_sessione[sid]:
            segna(lz.data, lid, f"corso {lz.sessione.codice_sessione}", f"{lz.ora_inizio:%H:%M}", f"{lz.ora_fine:%H:%M}")
    return dict(esito), msg


def _outlook_sala(sala, dal: date, al: date, organizzatore: str) -> list[tuple[datetime, datetime]] | None:
    """Occupazioni della sala in Outlook, ricordate due minuti; None se non si possono leggere."""
    from core.outlook_calendar import get_schedule, graph_ready

    email = (sala.email or "").strip().lower()
    if not (email and "@" in (organizzatore or "") and graph_ready()):
        return None
    impronta = hashlib.sha256(f"{organizzatore}|{email}".lower().encode()).hexdigest()[:20]
    chiave = f"lezioni:sala:{impronta}:{dal:%Y%m}"
    voci = cache.get(chiave)
    if voci is None:
        letto = get_schedule(organizer_email=organizzatore, emails=[email], start=datetime.combine(dal, time(0)),
                             end=datetime.combine(al + timedelta(days=1), time(0)))
        if email not in letto:
            return None
        voci = [(v["start"], v["end"]) for v in letto[email]]
        cache.set(chiave, voci, 120)
    return voci


def dimentica_sala(sala, giorni, organizzatore: str) -> None:
    """Dopo una prenotazione: il prossimo sguardo rilegge Outlook."""
    if sala is None:
        return
    impronta = hashlib.sha256(f"{organizzatore}|{(sala.email or '').strip()}".lower().encode()).hexdigest()[:20]
    cache.delete_many([f"lezioni:sala:{impronta}:{m}" for m in {f"{g:%Y%m}" for g in giorni}])


def sala_occupata(sala, dal: date, al: date, organizzatore: str, sessione=None) -> tuple[dict[str, list[dict]], str]:
    """``{giorno: [{da, a, cosa}]}``: portale (formazione, KICK-OFF, visite) più Outlook, senza doppioni
    e senza le giornate di ``sessione``. Le prenotazioni sparite da Outlook non occupano."""
    portale: list[tuple[datetime, datetime, str, bool]] = []
    msg = ""
    mie = set()
    for lz in (TrainingLesson.objects.filter(data__range=(dal, al), sessione__sala=sala)
               .exclude(sessione__stato="ANNULLATA").select_related("sessione")):
        f = datetime.combine(lz.data, lz.ora_inizio), datetime.combine(lz.data, lz.ora_fine)
        if sessione is not None and lz.sessione_id == sessione.pk:
            mie.add(f)
        else:
            portale.append((*f, f"formazione {lz.sessione.codice_sessione}", bool(lz.outlook_event_id)))
    try:
        from reception.sale import visite_in_sala
        from tasks.services.sale import finestra_incontro, incontri_in_sala_tra
        for m in incontri_in_sala_tra(dal, al).filter(sala=sala):
            if f := finestra_incontro(m):
                portale.append((*f, "incontro KICK-OFF", bool(m.outlook_event_id)))
        for f, in_outlook in visite_in_sala(sala, dal, al):
            portale.append((*f, "visita ospiti", in_outlook))
    except Exception:  # noqa: BLE001
        logger.warning("Lezioni: prenotazioni della sala non lette", exc_info=True)
        msg = "Incontri e visite nella sala non letti."
    try:
        outlook = _outlook_sala(sala, dal, al, organizzatore)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Lezioni: calendario Outlook della sala %s non letto: %s", sala.pk, exc)
        outlook = None
    if outlook is None:
        msg = f"{msg} Outlook non letto: vedi solo le prenotazioni del portale.".strip()
    else:
        portale = [p for p in portale if not p[3] or any(p[0] < b and a < p[1] for a, b in outlook)]

    noti = mie | {(p[0], p[1]) for p in portale}
    righe = [(a, b, cosa) for a, b, cosa, _ in portale] + [(a, b, "Outlook") for a, b in outlook or [] if (a, b) not in noti]
    esito: dict[str, list[dict]] = defaultdict(list)
    for a, b, cosa in sorted(righe):
        g = max(a.date(), dal)
        while g <= al and datetime.combine(g, time(0)) < b:  # le prenotazioni di più giorni valgono per ognuno
            esito[g.isoformat()].append({"da": f"{a:%H:%M}" if a.date() == g else "00:00",
                                         "a": f"{b:%H:%M}" if b.date() == g else "23:59", "cosa": cosa})
            g += timedelta(days=1)
    return dict(esito), msg
