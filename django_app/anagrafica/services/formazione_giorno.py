"""Formazione del giorno: chi ha partecipato a un corso in un giorno (o in un intervallo).

Serve all'amministrazione per sapere, ogni mattina, chi ha seguito formazione dall'ultimo
giorno lavorativo a ieri. Unisce quattro canali:

- **corso online** (e-learning con login): sessioni di studio con orario e minuti, quiz, completamenti;
- **link aperto**: partecipazioni senza login, risposte al quiz;
- **lezione online** di una sessione: avanzamento, tentativi del test, completamento;
- **aula** (registro presenze): solo per i corsi con «Includi nel riepilogo per l'amministrazione».

I canali online ci sono sempre; l'aula è facoltativa per corso. Orari e minuti compaiono solo
quando il portale li ha registrati per quel giorno: link aperto e lezione online salvano il tempo
totale, quindi i minuti si mostrano solo se la persona ha iniziato e finito nello stesso giorno.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

CANALI = {
    "elearning": "Corso online",
    "aperto": "Link aperto",
    "lezione": "Lezione online",
    "aula": "Aula",
}

# Esiti in ordine di importanza: nella stessa riga vince il più alto.
COMPLETATO, SUPERATO, NON_SUPERATO, PRESENTE, PARZIALE, IN_CORSO = (
    "COMPLETATO", "SUPERATO", "NON_SUPERATO", "PRESENTE", "PARZIALE", "IN_CORSO")
ESITI = {
    COMPLETATO: "Completato",
    SUPERATO: "Test superato",
    NON_SUPERATO: "Test non superato",
    PRESENTE: "Presente",
    PARZIALE: "Presenza parziale",
    IN_CORSO: "In corso",
}
_PESO = {COMPLETATO: 6, SUPERATO: 5, NON_SUPERATO: 4, PRESENTE: 3, PARZIALE: 2, IN_CORSO: 1}
TONI = {COMPLETATO: "success", SUPERATO: "success", NON_SUPERATO: "danger", PRESENTE: "success",
        PARZIALE: "warning", IN_CORSO: "neutral"}

GIORNI_INDIETRO_MAX = 14


# ─────────────────────────────────────────────────────────────────────────────
# Periodo
# ─────────────────────────────────────────────────────────────────────────────

def ultimo_giorno_lavorativo(oggi: date | None = None) -> date:
    """Ultimo giorno lavorativo prima di ``oggi`` (calendario di Assenze: festivi, chiusure,
    sabato lavorativo). Se il calendario non è leggibile: ultimo giorno da lunedì a venerdì."""
    oggi = oggi or timezone.localdate()
    dal = oggi - timedelta(days=GIORNI_INDIETRO_MAX)
    try:
        from assenze.hr import calendario

        cal = calendario(dal, oggi)
        lavorativo = cal.lavorativo
    except Exception:  # noqa: BLE001
        logger.warning("formazione_giorno: calendario non leggibile, uso lun-ven", exc_info=True)

        def lavorativo(d):
            return d.weekday() < 5
    d = oggi - timedelta(days=1)
    while d >= dal:
        if lavorativo(d):
            return d
        d -= timedelta(days=1)
    return oggi - timedelta(days=1)


def periodo_predefinito(oggi: date | None = None) -> tuple[date, date]:
    """Dall'ultimo giorno lavorativo a ieri: il lunedì comprende anche sabato e domenica,
    così chi ha seguito un corso nel fine settimana non si perde."""
    oggi = oggi or timezone.localdate()
    return ultimo_giorno_lavorativo(oggi), oggi - timedelta(days=1)


def _limiti(dal: date, al: date) -> tuple[datetime, datetime]:
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(dal, time.min), tz),
            timezone.make_aware(datetime.combine(al + timedelta(days=1), time.min), tz))


def _giorno(dt) -> date | None:
    return timezone.localtime(dt).date() if dt else None


def _ora(dt) -> time | None:
    return timezone.localtime(dt).time().replace(second=0, microsecond=0) if dt else None


# ─────────────────────────────────────────────────────────────────────────────
# Righe
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Riga:
    giorno: date
    canale: str
    corso_id: int | None
    legacy_id: int | None = None
    nome_scritto: str = ""          # link aperto non abbinato: il nome scritto dalla persona
    dalle: time | None = None
    alle: time | None = None
    minuti: int | None = None
    esito: str = IN_CORSO
    url: str = ""
    note: list[str] = field(default_factory=list)
    # riempiti alla fine
    nome: str = ""
    reparto: str = ""
    corso_codice: str = ""
    corso_titolo: str = ""

    @property
    def canale_label(self) -> str:
        return CANALI.get(self.canale, self.canale)

    @property
    def esito_label(self) -> str:
        return ESITI.get(self.esito, self.esito)

    @property
    def tono(self) -> str:
        return TONI.get(self.esito, "neutral")

    @property
    def nota(self) -> str:
        return "; ".join(dict.fromkeys(n for n in self.note if n))

    @property
    def orario(self) -> str:
        if self.dalle and self.alle and self.alle != self.dalle:
            return f"{self.dalle:%H:%M}–{self.alle:%H:%M}"
        if self.dalle or self.alle:
            return f"{(self.dalle or self.alle):%H:%M}"
        return ""


class _Raccolta:
    """Una riga per giorno, persona, corso e canale: i pezzi dello stesso giorno si uniscono."""

    def __init__(self):
        self.righe: dict[tuple, Riga] = {}

    def aggiungi(self, riga: Riga) -> None:
        chiave = (riga.giorno, riga.legacy_id or ("?", riga.nome_scritto.lower()), riga.corso_id, riga.canale)
        r = self.righe.get(chiave)
        if r is None:
            self.righe[chiave] = riga
            return
        if riga.dalle and (not r.dalle or riga.dalle < r.dalle):
            r.dalle = riga.dalle
        if riga.alle and (not r.alle or riga.alle > r.alle):
            r.alle = riga.alle
        if riga.minuti is not None:
            r.minuti = (r.minuti or 0) + riga.minuti
        if _PESO.get(riga.esito, 0) > _PESO.get(r.esito, 0):
            r.esito = riga.esito
        r.url = r.url or riga.url
        r.note += riga.note


def _elearning(raccolta: _Raccolta, dal: date, al: date, inizio, fine) -> None:
    from ..models_elearning import TrainingElearningSessione
    from ..models_formazione import TrainingElearningEnrollment, TrainingQuizAttempt

    url = reverse("anagrafica:elearning_registro")
    for s in (TrainingElearningSessione.objects.filter(avviata_il__gte=inizio, avviata_il__lt=fine)
              .select_related("enrollment")):
        e = s.enrollment
        raccolta.aggiungi(Riga(giorno=_giorno(s.avviata_il), canale="elearning", corso_id=e.corso_id,
                               legacy_id=e.legacy_anagrafica_id, dalle=_ora(s.avviata_il),
                               alle=_ora(s.ultimo_beat_il) if _giorno(s.ultimo_beat_il) == _giorno(s.avviata_il) else None,
                               minuti=round((s.secondi_accreditati or 0) / 60),
                               url=f"{url}?corso={e.corso_id}"))
    for t in TrainingQuizAttempt.objects.filter(inviato_il__gte=inizio, inviato_il__lt=fine, stato="INVIATO"):
        raccolta.aggiungi(Riga(giorno=_giorno(t.inviato_il), canale="elearning", corso_id=t.corso_id,
                               legacy_id=t.legacy_anagrafica_id, alle=_ora(t.inviato_il),
                               esito=SUPERATO if t.superato else NON_SUPERATO,
                               note=[f"test {t.punteggio_pct:.0f}%"], url=f"{url}?corso={t.corso_id}"))
    for e in TrainingElearningEnrollment.objects.filter(stato="COMPLETATO", data_completamento__gte=dal,
                                                        data_completamento__lte=al):
        raccolta.aggiungi(Riga(giorno=e.data_completamento, canale="elearning", corso_id=e.corso_id,
                               legacy_id=e.legacy_anagrafica_id, esito=COMPLETATO,
                               url=f"{url}?corso={e.corso_id}"))


def _aperto(raccolta: _Raccolta, dal: date, al: date, inizio, fine) -> None:
    from ..models_elearning import TrainingElearningPartecipazioneAperta as P
    from ..models_elearning import TrainingElearningRispostaAperta as R

    nel = Q()
    for campo in ("registrato_il", "ultimo_accesso_il", "completata_il"):
        nel |= Q(**{f"{campo}__gte": inizio, f"{campo}__lt": fine})
    parte = list(P.objects.filter(nel))
    # Partecipazione non abbinata ma quiz abbinato dopo dall'HR: la persona è quella del quiz.
    da_quiz = dict(R.objects.filter(partecipazione__in=[p for p in parte if not p.legacy_anagrafica_id],
                                    legacy_anagrafica_id__isnull=False)
                   .exclude(stato=R.SCARTATA).values_list("partecipazione_id", "legacy_anagrafica_id"))
    viste: set[int] = set()
    for p in parte:
        viste.add(p.pk)
        if not p.legacy_anagrafica_id and da_quiz.get(p.pk):
            p.legacy_anagrafica_id = da_quiz[p.pk]
        giorni = {g for g in (_giorno(p.registrato_il), _giorno(p.ultimo_accesso_il), _giorno(p.completata_il))
                  if g and dal <= g <= al}
        stesso_giorno = _giorno(p.registrato_il) == _giorno(p.ultimo_accesso_il or p.registrato_il)
        for g in giorni:
            raccolta.aggiungi(Riga(
                giorno=g, canale="aperto", corso_id=p.corso_id, legacy_id=p.legacy_anagrafica_id,
                nome_scritto="" if p.legacy_anagrafica_id else f"{p.cognome} {p.nome}".strip(),
                dalle=_ora(p.registrato_il) if _giorno(p.registrato_il) == g else None,
                alle=_ora(p.ultimo_accesso_il) if _giorno(p.ultimo_accesso_il) == g else None,
                minuti=round((p.secondi or 0) / 60) if stesso_giorno and p.secondi else None,
                esito=COMPLETATO if _giorno(p.completata_il) == g else IN_CORSO,
                note=[] if p.legacy_anagrafica_id else ["da abbinare alla persona"],
                url=reverse("anagrafica:elearning_link_aperto", args=[p.corso_id])))
    for x in R.objects.filter(inviato_il__gte=inizio, inviato_il__lt=fine).exclude(stato=R.SCARTATA):
        lid = x.legacy_anagrafica_id
        if not lid and x.partecipazione_id in viste:
            lid = next((p.legacy_anagrafica_id for p in parte if p.pk == x.partecipazione_id), None)
        esito = (COMPLETATO if x.record_id else SUPERATO) if x.superato else NON_SUPERATO
        raccolta.aggiungi(Riga(
            giorno=_giorno(x.inviato_il), canale="aperto", corso_id=x.corso_id, legacy_id=lid,
            nome_scritto="" if lid else f"{x.cognome} {x.nome}".strip(), alle=_ora(x.inviato_il), esito=esito,
            note=[f"test {x.punteggio_pct:.0f}%"] + ([] if lid else ["da abbinare alla persona"]),
            url=reverse("anagrafica:elearning_risposta_aperta", args=[x.corso_id, x.pk])))


def _lezione(raccolta: _Raccolta, dal: date, al: date, inizio, fine) -> None:
    from ..models_formazione import TrainingEnrollment
    from ..models_sessione_online import TrainingSessionAttempt, TrainingSessionProgress

    nel = Q()
    for campo in ("iniziata_il", "ultimo_accesso_il", "superata_il"):
        nel |= Q(**{f"{campo}__gte": inizio, f"{campo}__lt": fine})
    for p in TrainingSessionProgress.objects.filter(nel).select_related("enrollment__sessione"):
        e = p.enrollment
        url = reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"
        stesso_giorno = _giorno(p.iniziata_il) and _giorno(p.iniziata_il) == _giorno(p.ultimo_accesso_il)
        for g in {g for g in (_giorno(p.iniziata_il), _giorno(p.ultimo_accesso_il), _giorno(p.superata_il))
                  if g and dal <= g <= al}:
            raccolta.aggiungi(Riga(
                giorno=g, canale="lezione", corso_id=e.sessione.corso_id, legacy_id=e.legacy_anagrafica_id,
                dalle=_ora(p.iniziata_il) if _giorno(p.iniziata_il) == g else None,
                alle=_ora(p.ultimo_accesso_il) if _giorno(p.ultimo_accesso_il) == g else None,
                minuti=round((p.secondi or 0) / 60) if stesso_giorno and p.secondi else None,
                esito=SUPERATO if _giorno(p.superata_il) == g else IN_CORSO,
                note=[f"edizione {e.sessione.codice_sessione}"], url=url))
    for t in (TrainingSessionAttempt.objects.filter(inviato_il__gte=inizio, inviato_il__lt=fine)
              .select_related("enrollment__sessione")):
        e = t.enrollment
        raccolta.aggiungi(Riga(
            giorno=_giorno(t.inviato_il), canale="lezione", corso_id=e.sessione.corso_id,
            legacy_id=e.legacy_anagrafica_id, alle=_ora(t.inviato_il),
            esito=SUPERATO if t.superato else NON_SUPERATO, note=[f"test {t.punteggio_pct:.0f}%"],
            url=reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"))
    for e in (TrainingEnrollment.objects.filter(stato="COMPLETATO", sessione__modalita="ONLINE",
                                                data_completamento__gte=dal, data_completamento__lte=al)
              .select_related("sessione")):
        raccolta.aggiungi(Riga(
            giorno=e.data_completamento, canale="lezione", corso_id=e.sessione.corso_id,
            legacy_id=e.legacy_anagrafica_id, esito=COMPLETATO,
            url=reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"))


def _aula(raccolta: _Raccolta, dal: date, al: date) -> None:
    from ..models_formazione import TrainingLessonAttendance

    for a in (TrainingLessonAttendance.objects
              .filter(lezione__data__gte=dal, lezione__data__lte=al, stato_presenza__in=("PRESENTE", "PARZIALE"),
                      lezione__sessione__corso__riepilogo_amministrazione=True)
              .exclude(lezione__sessione__modalita="ONLINE")
              .select_related("lezione__sessione")):
        lez = a.lezione
        raccolta.aggiungi(Riga(
            giorno=lez.data, canale="aula", corso_id=lez.sessione.corso_id, legacy_id=a.legacy_anagrafica_id,
            dalle=a.ora_ingresso or lez.ora_inizio, alle=a.ora_uscita or lez.ora_fine,
            minuti=round(float(a.ore_effettive) * 60) if a.ore_effettive else None,
            esito=PRESENTE if a.stato_presenza == "PRESENTE" else PARZIALE,
            note=[f"edizione {lez.sessione.codice_sessione}"],
            url=reverse("anagrafica:formazione_sessione_detail", args=[lez.sessione_id])))


def partecipazioni(dal: date, al: date, *, reparto: str = "", corso_id: int | None = None,
                   canale: str = "") -> list[Riga]:
    """Righe del periodo, ordinate per giorno, reparto e nome."""
    from core.legacy_anagrafica import fetch_anagrafica_rows
    from core import naming

    from ..models_formazione import TrainingCourse

    if al < dal:
        dal, al = al, dal
    inizio, fine = _limiti(dal, al)
    raccolta = _Raccolta()
    canali = [canale] if canale in CANALI else list(CANALI)
    for nome, fn in (("elearning", lambda: _elearning(raccolta, dal, al, inizio, fine)),
                     ("aperto", lambda: _aperto(raccolta, dal, al, inizio, fine)),
                     ("lezione", lambda: _lezione(raccolta, dal, al, inizio, fine)),
                     ("aula", lambda: _aula(raccolta, dal, al))):
        if nome in canali:
            try:
                fn()
            except Exception:  # un canale rotto non deve svuotare il riepilogo
                logger.exception("formazione_giorno: canale %s non letto", nome)
    righe = [r for r in raccolta.righe.values() if r.giorno and dal <= r.giorno <= al]
    if corso_id:
        righe = [r for r in righe if r.corso_id == corso_id]

    ids = sorted({r.legacy_id for r in righe if r.legacy_id})
    anag = {}
    if ids:
        try:
            anag = {int(x["id"]): x for x in fetch_anagrafica_rows(ids=ids) if x.get("id")}
        except Exception:  # noqa: BLE001
            logger.exception("formazione_giorno: anagrafica non leggibile")
    corsi = {c.pk: c for c in TrainingCourse.objects.filter(pk__in={r.corso_id for r in righe if r.corso_id})
             .only("codice", "titolo")}
    for r in righe:
        a = anag.get(r.legacy_id or 0, {})
        r.nome = (naming.nome_completo(a.get("nome"), a.get("cognome")) if a else "") \
            or (r.nome_scritto.upper() if r.nome_scritto else f"#{r.legacy_id}")
        r.reparto = (a.get("reparto") or a.get("mansione") or "").strip()
        c = corsi.get(r.corso_id)
        r.corso_codice, r.corso_titolo = (c.codice, c.titolo) if c else ("", "")
    if reparto:
        righe = [r for r in righe if r.reparto.lower() == reparto.lower()]
    righe.sort(key=lambda r: (r.giorno, r.reparto.lower() or "~", r.nome, r.corso_titolo.lower()))
    return righe


def riepilogo(righe: list[Riga]) -> dict:
    """Totali per pagina, mail e riquadro della dashboard (una sola funzione per tutti)."""
    persone = {r.legacy_id or r.nome for r in righe}
    completati = [r for r in righe if r.esito in (COMPLETATO, SUPERATO)]
    per_canale = {k: sum(1 for r in righe if r.canale == k) for k in CANALI}
    per_reparto: dict[str, int] = {}
    for r in righe:
        per_reparto[r.reparto or "Senza reparto"] = per_reparto.get(r.reparto or "Senza reparto", 0) + 1
    return {
        "righe": len(righe),
        "persone": len(persone),
        "completati": len(completati),
        "non_superati": sum(1 for r in righe if r.esito == NON_SUPERATO),
        "da_abbinare": sum(1 for r in righe if not r.legacy_id),
        "minuti": sum(r.minuti or 0 for r in righe),
        "per_canale": [(CANALI[k], n) for k, n in per_canale.items() if n],
        "per_reparto": sorted(per_reparto.items(), key=lambda x: (-x[1], x[0])),
        "corsi": len({r.corso_id for r in righe}),
    }


def etichetta_periodo(dal: date, al: date) -> str:
    if dal == al:
        return f"{dal:%d-%m-%Y}"
    return f"dal {dal:%d-%m-%Y} al {al:%d-%m-%Y}"


CRUSCOTTO_CACHE_SECONDI = 600


def cruscotto(limite: int = 8, oggi: date | None = None) -> dict:
    """Dati del riquadro in home e nella scheda dashboard: periodo predefinito, numeri e prime righe.

    Uguale per chiunque abbia il permesso (il controllo lo fa chi chiama): in cache 10 minuti,
    così la home non rifà le query a ogni apertura."""
    from django.core.cache import cache

    dal, al = periodo_predefinito(oggi)
    chiave = f"formazione_giorno:cruscotto:{dal:%Y%m%d}:{al:%Y%m%d}:{int(limite)}"
    dati = cache.get(chiave)
    if dati is not None:
        return dati
    righe = partecipazioni(dal, al)
    num = riepilogo(righe)
    dati = {
        "periodo": etichetta_periodo(dal, al),
        "persone": num["persone"], "corsi": num["corsi"], "completati": num["completati"],
        "non_superati": num["non_superati"], "da_abbinare": num["da_abbinare"], "totale": len(righe),
        "per_canale": num["per_canale"],
        "righe": [{"nome": r.nome, "reparto": r.reparto, "corso": r.corso_titolo, "canale": r.canale_label,
                   "esito": r.esito_label, "tono": r.tono, "giorno": r.giorno.strftime("%d-%m"),
                   "legacy_id": r.legacy_id} for r in righe[:limite]],
        "altre": max(0, len(righe) - limite),
        "url": reverse("anagrafica:formazione_giorno"),
    }
    cache.set(chiave, dati, CRUSCOTTO_CACHE_SECONDI)
    return dati
