"""Formazione del giorno: chi ha seguito un corso in un giorno (o in un intervallo) e con che esito.

Serve all'amministrazione per sapere, ogni mattina, chi ha fatto formazione dall'ultimo giorno
lavorativo a ieri e **chi l'ha superata**. Il corso è uno solo, comunque lo si segua: una riga
per giorno, persona e corso, con in «Come» le strade usate quel giorno:

- **portale** (corso online con utente): sessioni di studio con orario e minuti, test, completamenti;
- **link pubblico** (chi non ha l'utente): partecipazioni senza login, risposte al test;
- **lezione online** di un'edizione: avanzamento, tentativi del test, completamento;
- **aula** (registro presenze): solo per i corsi con «Includi nel riepilogo per l'amministrazione».

Esiti: Superato (test passato), Completato (corso finito, senza test quel giorno), Non superato,
Presente / Presenza parziale (aula), Iniziato (aperto ma non finito). Chi riapre un corso già
completato in un giorno precedente non compare: è un ripasso, non formazione nuova.

Orari e minuti compaiono solo quando il portale li ha registrati per quel giorno: link pubblico e
lezione online salvano il tempo totale, quindi i minuti si mostrano solo se la persona ha
iniziato e finito nello stesso giorno.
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
    "elearning": "Portale",
    "aperto": "Link pubblico",
    "lezione": "Lezione online",
    "aula": "Aula",
}

# Esiti in ordine di importanza: nella stessa riga vince il più alto.
SUPERATO, COMPLETATO, NON_SUPERATO, PRESENTE, PARZIALE, INIZIATO = (
    "SUPERATO", "COMPLETATO", "NON_SUPERATO", "PRESENTE", "PARZIALE", "INIZIATO")
IN_CORSO = INIZIATO  # nome storico
ESITI = {
    SUPERATO: "Superato",
    COMPLETATO: "Completato",
    NON_SUPERATO: "Non superato",
    PRESENTE: "Presente in aula",
    PARZIALE: "Presenza parziale",
    INIZIATO: "Iniziato",
}
_PESO = {SUPERATO: 6, COMPLETATO: 5, NON_SUPERATO: 4, PRESENTE: 3, PARZIALE: 2, INIZIATO: 1}
TONI = {SUPERATO: "success", COMPLETATO: "success", NON_SUPERATO: "danger", PRESENTE: "success",
        PARZIALE: "warning", INIZIATO: "neutral"}

# Tre gruppi, nello stesso ordine in pagina, mail ed Excel.
GRUPPI = {
    "superati": "Superati o completati",
    "non_superati": "Non superati",
    "iniziati": "Iniziati, non finiti",
}
_GRUPPO = {SUPERATO: "superati", COMPLETATO: "superati", PRESENTE: "superati",
           NON_SUPERATO: "non_superati", PARZIALE: "iniziati", INIZIATO: "iniziati"}

GIORNI_RICHIAMO = 7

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
    canale: str                     # canale del pezzo; nella riga finale vedi ``canali``
    corso_id: int | None
    legacy_id: int | None = None
    nome_scritto: str = ""          # link pubblico non abbinato: il nome scritto dalla persona
    dalle: time | None = None
    alle: time | None = None
    minuti: int | None = None
    esito: str = INIZIATO
    url: str = ""
    note: list[str] = field(default_factory=list)
    punteggio: float | None = None  # miglior punteggio del giorno
    tentativi: int = 0              # test inviati quel giorno
    abbina_url: str = ""            # link pubblico non abbinato: dove abbinarlo
    canali: list[str] = field(default_factory=list)
    link: dict = field(default_factory=dict)   # canale -> url
    # riempiti alla fine
    nome: str = ""
    reparto: str = ""
    corso_codice: str = ""
    corso_titolo: str = ""

    def __post_init__(self):
        if not self.canali:
            self.canali = [self.canale]
        if self.url and self.canale not in self.link:
            self.link[self.canale] = self.url

    @property
    def canale_label(self) -> str:
        return " + ".join(CANALI.get(c, c) for c in self.canali)

    @property
    def come(self) -> list[tuple[str, str]]:
        """(etichetta, url) per ogni strada usata quel giorno."""
        return [(CANALI.get(c, c), self.link.get(c, "")) for c in self.canali]

    @property
    def esito_label(self) -> str:
        return ESITI.get(self.esito, self.esito)

    @property
    def tono(self) -> str:
        return TONI.get(self.esito, "neutral")

    @property
    def gruppo(self) -> str:
        return _GRUPPO.get(self.esito, "iniziati")

    @property
    def punteggio_label(self) -> str:
        return f"{self.punteggio:.0f}%" if self.punteggio is not None else ""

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


def _con_test(riga: Riga, superato: bool, pct) -> Riga:
    riga.tentativi = 1
    riga.esito = SUPERATO if superato else NON_SUPERATO
    riga.punteggio = float(pct) if pct is not None else None
    return riga


class _Raccolta:
    """Una riga per giorno, persona e corso: i pezzi dello stesso giorno si uniscono, da
    qualunque strada arrivino (portale, link pubblico, lezione online, aula)."""

    def __init__(self):
        self.righe: dict[tuple, Riga] = {}

    def aggiungi(self, riga: Riga) -> None:
        chiave = (riga.giorno, riga.legacy_id or ("?", riga.nome_scritto.lower()), riga.corso_id)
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
        if riga.punteggio is not None and (r.punteggio is None or riga.punteggio > r.punteggio):
            r.punteggio = riga.punteggio
        r.tentativi += riga.tentativi
        for c in riga.canali:
            if c not in r.canali:
                r.canali.append(c)
        for c, u in riga.link.items():
            r.link.setdefault(c, u)
        r.url = r.url or riga.url
        r.abbina_url = r.abbina_url or riga.abbina_url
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
        raccolta.aggiungi(_con_test(Riga(giorno=_giorno(t.inviato_il), canale="elearning", corso_id=t.corso_id,
                                         legacy_id=t.legacy_anagrafica_id, alle=_ora(t.inviato_il),
                                         url=f"{url}?corso={t.corso_id}"), t.superato, t.punteggio_pct))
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
    # Partecipazione non abbinata ma test abbinato dopo dall'HR: la persona è quella del test.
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
        # Scheda «Link aperto» della gestione del corso, dove si abbinano le risposte.
        # Non la rotta elearning_link_aperto: accetta solo POST (attiva/spegni) e in GET dava 405.
        pagina = reverse("anagrafica:formazione_elearning_manage", args=[p.corso_id]) + "?scheda=link"
        for g in giorni:
            raccolta.aggiungi(Riga(
                giorno=g, canale="aperto", corso_id=p.corso_id, legacy_id=p.legacy_anagrafica_id,
                nome_scritto="" if p.legacy_anagrafica_id else f"{p.cognome} {p.nome}".strip(),
                dalle=_ora(p.registrato_il) if _giorno(p.registrato_il) == g else None,
                alle=_ora(p.ultimo_accesso_il) if _giorno(p.ultimo_accesso_il) == g else None,
                minuti=round((p.secondi or 0) / 60) if stesso_giorno and p.secondi else None,
                # completata_il si scrive solo a test superato
                esito=SUPERATO if _giorno(p.completata_il) == g else INIZIATO,
                abbina_url="" if p.legacy_anagrafica_id else pagina, url=pagina))
    for x in R.objects.filter(inviato_il__gte=inizio, inviato_il__lt=fine).exclude(stato=R.SCARTATA):
        lid = x.legacy_anagrafica_id
        if not lid and x.partecipazione_id in viste:
            lid = next((p.legacy_anagrafica_id for p in parte if p.pk == x.partecipazione_id), None)
        dettaglio = reverse("anagrafica:elearning_risposta_aperta", args=[x.corso_id, x.pk])
        raccolta.aggiungi(_con_test(Riga(
            giorno=_giorno(x.inviato_il), canale="aperto", corso_id=x.corso_id, legacy_id=lid,
            nome_scritto="" if lid else f"{x.cognome} {x.nome}".strip(), alle=_ora(x.inviato_il),
            abbina_url="" if lid else dettaglio, url=dettaglio), x.superato, x.punteggio_pct))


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
                esito=SUPERATO if _giorno(p.superata_il) == g else INIZIATO,
                note=[f"edizione {e.sessione.codice_sessione}"], url=url))
    for t in (TrainingSessionAttempt.objects.filter(inviato_il__gte=inizio, inviato_il__lt=fine)
              .select_related("enrollment__sessione")):
        e = t.enrollment
        raccolta.aggiungi(_con_test(Riga(
            giorno=_giorno(t.inviato_il), canale="lezione", corso_id=e.sessione.corso_id,
            legacy_id=e.legacy_anagrafica_id, alle=_ora(t.inviato_il),
            url=reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"),
            t.superato, t.punteggio_pct))
    for e in (TrainingEnrollment.objects.filter(stato="COMPLETATO", sessione__modalita="ONLINE",
                                                data_completamento__gte=dal, data_completamento__lte=al)
              .select_related("sessione")):
        raccolta.aggiungi(Riga(
            giorno=e.data_completamento, canale="lezione", corso_id=e.sessione.corso_id,
            legacy_id=e.legacy_anagrafica_id, esito=COMPLETATO,
            url=reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"))


def _aula(raccolta: _Raccolta, dal: date, al: date) -> None:
    from ..models_formazione import TrainingLessonAttendance
    from ..views._helpers import _ore_presenza

    for a in (TrainingLessonAttendance.objects
              .filter(lezione__data__gte=dal, lezione__data__lte=al, stato_presenza__in=("PRESENTE", "PARZIALE"),
                      lezione__sessione__corso__riepilogo_amministrazione=True)
              .exclude(lezione__sessione__modalita="ONLINE")
              .select_related("lezione__sessione")):
        lez = a.lezione
        raccolta.aggiungi(Riga(
            giorno=lez.data, canale="aula", corso_id=lez.sessione.corso_id, legacy_id=a.legacy_anagrafica_id,
            dalle=a.ora_ingresso or lez.ora_inizio, alle=a.ora_uscita or lez.ora_fine,
            minuti=(round(_ore_presenza(a, lez.durata_ore) * 60)
                    if a.ore_effettive or a.stato_presenza == "PARZIALE" else None),
            esito=PRESENTE if a.stato_presenza == "PRESENTE" else PARZIALE,
            note=[f"edizione {lez.sessione.codice_sessione}"],
            url=reverse("anagrafica:formazione_sessione_detail", args=[lez.sessione_id])))


def _senza_ripassi(righe: list[Riga]) -> list[Riga]:
    """Toglie le righe «Iniziato» di chi aveva già completato il corso in un giorno precedente."""
    from ..models_formazione import TrainingEmployeeRecord

    sospette = [r for r in righe if r.esito == INIZIATO and r.legacy_id and r.corso_id]
    if not sospette:
        return righe
    primo: dict[tuple, date] = {}
    for lid, cid, d in (TrainingEmployeeRecord.objects
                        .filter(legacy_anagrafica_id__in={r.legacy_id for r in sospette},
                                corso_id__in={r.corso_id for r in sospette}, idoneo=True)
                        .values_list("legacy_anagrafica_id", "corso_id", "data_completamento")):
        if d and ((lid, cid) not in primo or d < primo[(lid, cid)]):
            primo[(lid, cid)] = d
    ripassi = {id(r) for r in sospette
               if primo.get((r.legacy_id, r.corso_id)) and primo[(r.legacy_id, r.corso_id)] < r.giorno}
    return [r for r in righe if id(r) not in ripassi]


def _anagrafica(ids) -> dict:
    from core.legacy_anagrafica import fetch_anagrafica_rows

    if not ids:
        return {}
    try:
        return {int(x["id"]): x for x in fetch_anagrafica_rows(ids=sorted(ids)) if x.get("id")}
    except Exception:  # noqa: BLE001
        logger.exception("formazione_giorno: anagrafica non leggibile")
        return {}


def _nomi(righe, anag: dict, corsi: dict) -> None:
    from core import naming

    for r in righe:
        a = anag.get(r.legacy_id or 0, {})
        r.nome = (naming.nome_completo(a.get("nome"), a.get("cognome")) if a else "") \
            or (r.nome_scritto.upper() if r.nome_scritto else f"#{r.legacy_id}")
        r.reparto = (a.get("reparto") or a.get("mansione") or "").strip()
        c = corsi.get(r.corso_id)
        r.corso_codice, r.corso_titolo = (c.codice, c.titolo) if c else ("", "")


def _corsi(ids) -> dict:
    from ..models_formazione import TrainingCourse

    return {c.pk: c for c in TrainingCourse.objects.filter(pk__in={i for i in ids if i}).only("codice", "titolo")}


_ORDINE_GRUPPI = {k: i for i, k in enumerate(GRUPPI)}


def partecipazioni(dal: date, al: date, *, reparto: str = "", corso_id: int | None = None,
                   canale: str = "", esito: str = "", persona: str = "") -> list[Riga]:
    """Righe del periodo: per giorno, poi superati / non superati / iniziati, reparto e nome.

    ``canale`` tiene le righe che hanno usato quella strada; ``esito`` è un gruppo di ``GRUPPI``;
    ``persona`` cerca nel nome (anche quello scritto sul link pubblico)."""
    if al < dal:
        dal, al = al, dal
    inizio, fine = _limiti(dal, al)
    raccolta = _Raccolta()
    for nome, fn in (("elearning", lambda: _elearning(raccolta, dal, al, inizio, fine)),
                     ("aperto", lambda: _aperto(raccolta, dal, al, inizio, fine)),
                     ("lezione", lambda: _lezione(raccolta, dal, al, inizio, fine)),
                     ("aula", lambda: _aula(raccolta, dal, al))):
        try:
            fn()
        except Exception:  # un canale rotto non deve svuotare il riepilogo
            logger.exception("formazione_giorno: canale %s non letto", nome)
    righe = [r for r in raccolta.righe.values() if r.giorno and dal <= r.giorno <= al]
    try:
        righe = _senza_ripassi(righe)
    except Exception:  # noqa: BLE001
        logger.exception("formazione_giorno: controllo ripassi non riuscito")
    if corso_id:
        righe = [r for r in righe if r.corso_id == corso_id]
    if canale in CANALI:
        righe = [r for r in righe if canale in r.canali]
    if esito in GRUPPI:
        righe = [r for r in righe if r.gruppo == esito]
    for r in righe:
        if r.tentativi > 1:
            r.note.insert(0, f"{r.tentativi} tentativi")
        if r.abbina_url:
            r.note.append("da abbinare alla persona")
    _nomi(righe, _anagrafica({r.legacy_id for r in righe if r.legacy_id}), _corsi({r.corso_id for r in righe}))
    if reparto:
        righe = [r for r in righe if r.reparto.lower() == reparto.lower()]
    if persona.strip():
        cerca = persona.strip().lower()
        righe = [r for r in righe if cerca in r.nome.lower()]
    righe.sort(key=lambda r: (r.giorno, _ORDINE_GRUPPI.get(r.gruppo, 9), r.reparto.lower() or "~", r.nome,
                              r.corso_titolo.lower()))
    return righe


def per_gruppo(righe: list[Riga]) -> list[dict]:
    """[{chiave, titolo, righe}] nei tre gruppi, solo quelli con righe."""
    return [{"chiave": k, "titolo": t, "righe": [r for r in righe if r.gruppo == k]}
            for k, t in GRUPPI.items() if any(r.gruppo == k for r in righe)]


def riepilogo(righe: list[Riga]) -> dict:
    """Totali per pagina, mail e riquadro della dashboard (una sola funzione per tutti)."""
    persone = {r.legacy_id or r.nome for r in righe}
    superati = sum(1 for r in righe if r.gruppo == "superati")
    per_canale = {k: sum(1 for r in righe if k in r.canali) for k in CANALI}
    per_reparto: dict[str, int] = {}
    for r in righe:
        per_reparto[r.reparto or "Senza reparto"] = per_reparto.get(r.reparto or "Senza reparto", 0) + 1
    return {
        "righe": len(righe),
        "persone": len(persone),
        "superati": superati,
        "completati": superati,  # nome storico
        "non_superati": sum(1 for r in righe if r.gruppo == "non_superati"),
        "iniziati": sum(1 for r in righe if r.gruppo == "iniziati"),
        "da_abbinare": sum(1 for r in righe if r.abbina_url),
        "minuti": sum(r.minuti or 0 for r in righe),
        "per_canale": [(CANALI[k], n) for k, n in per_canale.items() if n],
        "per_reparto": sorted(per_reparto.items(), key=lambda x: (-x[1], x[0])),
        "corsi": len({r.corso_id for r in righe}),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Da richiamare: test non superato e non ancora ripassato
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class Richiamo:
    legacy_id: int | None
    nome_scritto: str
    corso_id: int
    quando: datetime
    tentativi: int = 1
    punteggio: float | None = None
    url: str = ""
    nome: str = ""
    reparto: str = ""
    corso_codice: str = ""
    corso_titolo: str = ""

    @property
    def giorno(self) -> date:
        return _giorno(self.quando)

    @property
    def punteggio_label(self) -> str:
        return f"{self.punteggio:.0f}%" if self.punteggio is not None else ""


def da_richiamare(oggi: date | None = None, giorni: int = GIORNI_RICHIAMO) -> list[Richiamo]:
    """Chi nei ``giorni`` prima del periodo predefinito non ha superato il test di un corso e da
    allora non l'ha superato né completato, da nessuna strada. I non superati del periodo
    predefinito (ultimo giorno lavorativo-ieri) stanno già in «Non superati»: qui non si ripetono."""
    from ..models_elearning import TrainingElearningRispostaAperta as R
    from ..models_formazione import TrainingEmployeeRecord, TrainingQuizAttempt
    from ..models_sessione_online import TrainingSessionAttempt

    oggi = oggi or timezone.localdate()
    dal_periodo, _al = periodo_predefinito(oggi)
    inizio, fine = _limiti(dal_periodo - timedelta(days=giorni), dal_periodo - timedelta(days=1))
    prove: list[tuple] = []  # (chiave persona, corso, quando, superato, pct, url)
    registro = reverse("anagrafica:elearning_registro")
    for t in TrainingQuizAttempt.objects.filter(inviato_il__gte=inizio, stato="INVIATO"):
        prove.append((t.legacy_anagrafica_id, t.corso_id, t.inviato_il, t.superato, t.punteggio_pct,
                      f"{registro}?corso={t.corso_id}"))
    for x in R.objects.filter(inviato_il__gte=inizio).exclude(stato=R.SCARTATA):
        chi = x.legacy_anagrafica_id or ("?", f"{x.cognome} {x.nome}".strip().lower())
        prove.append((chi, x.corso_id, x.inviato_il, x.superato, x.punteggio_pct,
                      reverse("anagrafica:elearning_risposta_aperta", args=[x.corso_id, x.pk])))
    for t in TrainingSessionAttempt.objects.filter(inviato_il__gte=inizio).select_related("enrollment__sessione"):
        e = t.enrollment
        prove.append((e.legacy_anagrafica_id, e.sessione.corso_id, t.inviato_il, t.superato, t.punteggio_pct,
                      reverse("anagrafica:formazione_sessione_detail", args=[e.sessione_id]) + "#lezione-online"))

    falliti: dict[tuple, Richiamo] = {}
    superati: dict[tuple, datetime] = {}
    for chi, cid, quando, ok, pct, url in prove:
        if not chi or not cid or not quando:
            continue
        k = (chi, cid)
        if ok:
            superati[k] = max(superati.get(k, quando), quando)
            continue
        if not (inizio <= quando < fine):
            continue
        r = falliti.get(k)
        if r is None:
            falliti[k] = Richiamo(legacy_id=chi if isinstance(chi, int) else None,
                                  nome_scritto="" if isinstance(chi, int) else chi[1].upper(),
                                  corso_id=cid, quando=quando, punteggio=float(pct) if pct is not None else None,
                                  url=url)
        else:
            r.tentativi += 1
            if quando > r.quando:
                r.quando, r.url = quando, url
            if pct is not None and (r.punteggio is None or float(pct) > r.punteggio):
                r.punteggio = float(pct)
    completati = set(TrainingEmployeeRecord.objects
                     .filter(legacy_anagrafica_id__in={k[0] for k in falliti if isinstance(k[0], int)},
                             corso_id__in={k[1] for k in falliti}, idoneo=True,
                             data_completamento__gte=dal_periodo - timedelta(days=giorni))
                     .values_list("legacy_anagrafica_id", "corso_id")) if falliti else set()
    elenco = [r for k, r in falliti.items()
              if not (k in superati and superati[k] > r.quando) and (k[0], k[1]) not in completati]
    anag = _anagrafica({r.legacy_id for r in elenco if r.legacy_id})
    corsi = _corsi({r.corso_id for r in elenco})
    _nomi(elenco, anag, corsi)
    elenco.sort(key=lambda r: (r.reparto.lower() or "~", r.nome, r.corso_titolo.lower()))
    return elenco


# ─────────────────────────────────────────────────────────────────────────────
# Excel (pagina e mail usano le stesse colonne)
# ─────────────────────────────────────────────────────────────────────────────

COLONNE_EXCEL = ["Giorno", "Persona", "Reparto", "Corso", "Esito", "Punteggio", "Tentativi", "Come",
                 "Orario", "Minuti", "Note"]


def riga_excel(r: Riga) -> list:
    return [f"{r.giorno:%d-%m-%Y}", r.nome, r.reparto, f"{r.corso_codice} {r.corso_titolo}".strip(),
            r.esito_label, r.punteggio_label, r.tentativi or "", r.canale_label, r.orario,
            r.minuti if r.minuti is not None else "", r.nota]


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
    chiave = f"formazione_giorno:cruscotto:v2:{dal:%Y%m%d}:{al:%Y%m%d}:{int(limite)}"
    dati = cache.get(chiave)
    if dati is not None:
        return dati
    righe = partecipazioni(dal, al)
    num = riepilogo(righe)
    dati = {
        "periodo": etichetta_periodo(dal, al),
        "persone": num["persone"], "corsi": num["corsi"], "superati": num["superati"],
        "completati": num["superati"], "non_superati": num["non_superati"], "iniziati": num["iniziati"],
        "da_abbinare": num["da_abbinare"], "totale": len(righe), "per_canale": num["per_canale"],
        "righe": [{"nome": r.nome, "reparto": r.reparto, "corso": r.corso_titolo, "canale": r.canale_label,
                   "esito": r.esito_label + (f" {r.punteggio_label}" if r.punteggio_label else ""),
                   "tono": r.tono, "giorno": r.giorno.strftime("%d-%m"),
                   "legacy_id": r.legacy_id} for r in righe[:limite]],
        "altre": max(0, len(righe) - limite),
        "url": reverse("anagrafica:formazione_giorno"),
    }
    cache.set(chiave, dati, CRUSCOTTO_CACHE_SECONDI)
    return dati
