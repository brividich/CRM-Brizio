"""Gruppi dentro l'edizione (snellimento formazione, 16/12/2026).

Quando gli iscritti non stanno tutti nella stessa aula l'edizione resta **una**: le
giornate si duplicano per gruppo (``TrainingLesson.gruppo`` = 1, 2, …) e ogni persona ha
come turni le giornate del suo gruppo. Registro presenze, foglio firme, percentuali,
chiusura, MOD.040 e attestati sono quelli dell'edizione: niente edizioni gemelle da
tenere allineate.

Chi è iscritto dopo la divisione e non ha turni sta nel Gruppo 1
(``training_turni.mappa_turni_sessione``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction

from ..models_formazione import (
    TrainingEnrollment, TrainingLesson, TrainingLessonAttendance, ore_per_partecipante,
)

MAX_GRUPPI = 8


@dataclass
class Gruppo:
    n: int
    lezioni: list = field(default_factory=list)
    iscrizioni: list = field(default_factory=list)

    @property
    def nome(self) -> str:
        return f"Gruppo {self.n}"

    @property
    def ore(self) -> float:
        return ore_per_partecipante(self.lezioni)

    @property
    def quando(self) -> str:
        lz = self.lezioni
        if not lz:
            return "senza giornate"
        testo = f"{lz[0].data:%d/%m}" + (f"–{lz[-1].data:%d/%m}" if lz[-1].data != lz[0].data else "")
        return testo + f" · {lz[0].ora_inizio:%H:%M}–{lz[0].ora_fine:%H:%M}"


def divisa(sessione) -> bool:
    return sessione.lezioni.filter(gruppo__isnull=False).exists()


def gruppi(sessione) -> list[Gruppo]:
    """I gruppi dell'edizione con giornate e iscritti (non ritirati); vuoto se non è divisa."""
    from .training_turni import mappa_turni_sessione

    lezioni = list(sessione.lezioni.filter(gruppo__isnull=False).order_by("data", "ora_inizio", "numero"))
    if not lezioni:
        return []
    per_n: dict[int, Gruppo] = {}
    di_lezione = {}
    for lz in lezioni:
        per_n.setdefault(lz.gruppo, Gruppo(lz.gruppo)).lezioni.append(lz)
        di_lezione[lz.pk] = lz.gruppo
    turni = mappa_turni_sessione(sessione)
    for e in sessione.iscrizioni.exclude(stato="RITIRATO").order_by("legacy_anagrafica_id"):
        n = min((di_lezione[l] for l in turni.get(e.pk, ()) if l in di_lezione), default=min(per_n))
        per_n[n].iscrizioni.append(e)
    return [per_n[k] for k in sorted(per_n)]


def gruppo_di(sessione, enrollment) -> int | None:
    for g in gruppi(sessione):
        if any(e.pk == enrollment.pk for e in g.iscrizioni):
            return g.n
    return None


def _assegna(enrollment, lezioni_gruppo: list[int], user) -> None:
    from .training_turni import set_turni
    set_turni(enrollment, lezioni_gruppo, user=user)


def dividi(sessione, n_gruppi: int, user=None, *, assegnazione: dict | None = None,
           giorni_tra_gruppi: int = 0, orari_gruppi: dict | None = None,
           giorni_lavorativi: bool = True) -> list[Gruppo]:
    """Divide gli iscritti in ``n_gruppi`` dentro l'edizione.

    Le giornate di oggi diventano del Gruppo 1; per ogni gruppo in più si copiano, spostate
    di ``giorni_tra_gruppi`` (lavorativi) per gruppo o con l'ora d'inizio di ``orari_gruppi``
    (``{indice: ora}``, indice da 1). ``assegnazione`` = ``{legacy_id: indice}`` (da 0); chi
    non c'è va a rotazione. Prima delle presenze soltanto."""
    from .formazione_pianificazione import _orari_spostati, aggiungi_lavorativi

    n_gruppi = int(n_gruppi)
    if not 2 <= n_gruppi <= MAX_GRUPPI:
        raise ValueError(f"I gruppi vanno da 2 a {MAX_GRUPPI}.")
    if divisa(sessione):
        raise ValueError("L'edizione è già divisa in gruppi: sposta le persone fra i gruppi esistenti.")
    if TrainingLessonAttendance.objects.filter(lezione__sessione=sessione).exists():
        raise ValueError("Questa edizione ha già presenze registrate: dividi i gruppi prima di "
                         "iniziare a registrare le presenze.")
    lezioni = list(sessione.lezioni.order_by("data", "ora_inizio", "numero"))
    if not lezioni:
        raise ValueError("Metti prima le giornate dell'edizione: ogni gruppo ne riceve una copia.")

    with transaction.atomic():
        numero = max(lz.numero for lz in lezioni)
        per_gruppo: dict[int, list[int]] = {0: [lz.pk for lz in lezioni]}
        TrainingLesson.objects.filter(pk__in=per_gruppo[0]).update(gruppo=1)
        for k in range(1, n_gruppi):
            passo = giorni_tra_gruppi * k

            def sposta(giorno, _n=passo):
                if not _n:
                    return giorno
                return aggiungi_lavorativi(giorno, _n) if giorni_lavorativi else giorno + timedelta(days=_n)

            orari = _orari_spostati(lezioni, (orari_gruppi or {}).get(k))
            per_gruppo[k] = []
            for lz in lezioni:
                numero += 1
                ora_inizio, ora_fine = orari.get(lz.pk, (lz.ora_inizio, lz.ora_fine))
                nuova = TrainingLesson.objects.create(
                    sessione=sessione, numero=numero, gruppo=k + 1, data=sposta(lz.data),
                    ora_inizio=ora_inizio, ora_fine=ora_fine, pausa_minuti=lz.pausa_minuti,
                    argomento=lz.argomento, docente=lz.docente, docente_ente=lz.docente_ente,
                    docente_nome=lz.docente_nome, updated_by=user,
                )
                nuova.argomenti_svolti.set(lz.argomenti_svolti.all())
                per_gruppo[k].append(nuova.pk)
        iscrizioni = list(TrainingEnrollment.objects.filter(sessione=sessione).exclude(stato="RITIRATO")
                          .order_by("legacy_anagrafica_id"))
        for i, e in enumerate(iscrizioni):
            k = (assegnazione or {}).get(e.legacy_anagrafica_id)
            k = k if isinstance(k, int) and 0 <= k < n_gruppi else (i % n_gruppi if assegnazione is None else 0)
            _assegna(e, per_gruppo[k], user)
        date = list(sessione.lezioni.values_list("data", flat=True))
        sessione.data_inizio, sessione.data_fine = min(date), max(date)
        sessione.save(update_fields=["data_inizio", "data_fine"])
    return gruppi(sessione)


def sposta(sessione, mappa: dict[int, int], user=None) -> tuple[int, list[str]]:
    """``mappa`` = ``{iscrizione_id: numero gruppo}``. Chi ha già firmato una giornata resta
    dov'è. Ritorna (spostati, avvisi)."""
    elenco = {g.n: g for g in gruppi(sessione)}
    dove = {e.pk: g.n for g in elenco.values() for e in g.iscrizioni}
    firmati = set(TrainingLessonAttendance.objects.filter(lezione__sessione=sessione)
                  .values_list("legacy_anagrafica_id", flat=True))
    spostati, avvisi = 0, []
    with transaction.atomic():
        for e in TrainingEnrollment.objects.filter(sessione=sessione, pk__in=list(mappa)):
            dest = mappa[e.pk]
            if dest not in elenco or dove.get(e.pk) == dest:
                continue
            if e.legacy_anagrafica_id in firmati:
                avvisi.append(f"#{e.legacy_anagrafica_id} ha già firmato una giornata: resta nel suo gruppo.")
                continue
            _assegna(e, [lz.pk for lz in elenco[dest].lezioni], user)
            spostati += 1
    return spostati, avvisi

