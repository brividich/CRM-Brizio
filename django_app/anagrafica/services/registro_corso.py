"""Registro persone del corso: cronologia di una persona e «Fai ripetere».

- ``cronologia``: tutto quello che è successo fra la persona e il corso, dal più recente, diviso per
  ciclo (assegnazioni, iscrizioni e-learning, link aperto, tentativi del quiz, edizioni d'aula,
  completamenti anche annullati);
- ``fai_ripetere``: nuovo ciclo con motivo e termine; il completamento di prima resta valido fino al
  nuovo oppure si annulla subito (scelta di chi lo chiede, ogni volta).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime

from django.db import transaction
from django.utils import timezone

from .elearning_corso_gestione import origine_record
from .formazione_completamento import PREFISSO_RIPETERE

logger = logging.getLogger(__name__)

OK, KO, INFO, NEUTRO = "ok", "ko", "info", ""


@dataclass
class Evento:
    quando: datetime | date | None
    titolo: str
    dettaglio: str = ""
    tono: str = NEUTRO
    ciclo: int | None = None

    @property
    def ordine(self):
        q = self.quando
        if q is None:
            return datetime.min
        if isinstance(q, datetime):
            return timezone.localtime(q).replace(tzinfo=None) if timezone.is_aware(q) else q
        return datetime(q.year, q.month, q.day, 23, 59)

    @property
    def con_ora(self) -> bool:
        return isinstance(self.quando, datetime)


@dataclass
class Ciclo:
    numero: int | None
    corrente: bool = False
    eventi: list[Evento] = field(default_factory=list)


def _chi(user) -> str:
    if user is None:
        return ""
    nome = f"{(user.first_name or '')[:1]}. {user.last_name}".strip(". ") if user.last_name else user.username
    return nome


def cronologia(corso, legacy_id: int) -> list[Ciclo]:
    """Eventi persona × corso divisi per ciclo (il più recente in cima)."""
    from ..models_elearning import TrainingElearningPartecipazioneAperta, TrainingElearningRispostaAperta
    from ..models_formazione import (
        TrainingAssignment,
        TrainingElearningEnrollment,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingQuizAttempt,
    )

    ev: list[Evento] = []
    for a in (TrainingAssignment.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id)
              .select_related("assigned_by")):
        nota = a.note or ""
        if nota.startswith(PREFISSO_RIPETERE):
            titolo, det = "Da ripetere", f"chiesto da {_chi(a.assigned_by) or '—'}: «{nota[len(PREFISSO_RIPETERE):].strip()}»"
        elif a.stato == "ESONERATO":
            titolo, det = "Esonerato", nota
        else:
            titolo, det = "Assegnato", " · ".join(x for x in (f"da {_chi(a.assigned_by)}" if a.assigned_by_id else "",
                                                               nota) if x)
        if a.due_date:
            det = " · ".join(x for x in (det, f"entro il {a.due_date:%d/%m/%Y}") if x)
        ev.append(Evento(a.created_at or a.data_assegnazione, titolo, det, KO if titolo == "Da ripetere" else NEUTRO,
                         a.ciclo))
    for e in TrainingElearningEnrollment.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id):
        ev.append(Evento(e.data_iscrizione, "Primo accesso", "Online, dal portale", INFO, e.ciclo))
        if e.ultima_slide_ordine and e.stato != "COMPLETATO":
            minuti = round((e.secondi_accreditati or 0) / 60)
            ev.append(Evento(e.updated_at, "Ultimo accesso",
                             f"slide {e.ultima_slide_ordine} di {e.n_slide_totali or '—'} · {minuti} min accreditati",
                             INFO, e.ciclo))
        cicli_enr = e.ciclo
        for t in TrainingQuizAttempt.objects.filter(enrollment=e, stato="INVIATO").order_by("inviato_il"):
            esito = "superato" if t.superato else "non superato"
            ev.append(Evento(t.inviato_il, f"Quiz {esito} · {t.punteggio_pct:.0f}%",
                             f"{t.n_corrette}/{t.n_totali} risposte corrette", OK if t.superato else KO, cicli_enr))
    for p in TrainingElearningPartecipazioneAperta.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id):
        det = "Online, dal link aperto" + (f" (QR {p.reparto})" if p.reparto else "")
        ev.append(Evento(p.registrato_il, "Primo accesso", det, INFO))
        if p.ultimo_accesso_il and not p.completata_il:
            ev.append(Evento(p.ultimo_accesso_il, "Ultimo accesso",
                             f"{len(p.slide_viste or {})} slide viste · {round((p.secondi or 0) / 60)} min", INFO))
    for r in TrainingElearningRispostaAperta.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id):
        esito = "superato" if r.superato else "non superato"
        abb = {"AUTO": "abbinato in automatico", "MANUALE": "abbinato a mano"}.get(r.stato, r.get_stato_display().lower())
        ev.append(Evento(r.inviato_il, f"Quiz {esito} · {r.punteggio_pct:.0f}%",
                         f"Link aperto · {r.n_corrette}/{r.n_totali} corrette · {abb}", OK if r.superato else KO))
    for en in (TrainingEnrollment.objects.filter(sessione__corso=corso, legacy_anagrafica_id=legacy_id)
               .select_related("sessione")):
        s = en.sessione
        ev.append(Evento(en.created_at, f"Iscritto all'edizione {s.codice_sessione}",
                         f"{s.get_modalita_display()} · dal {s.data_inizio:%d/%m/%Y}" if s.data_inizio else s.get_modalita_display(),
                         NEUTRO, en.assignment.ciclo if en.assignment_id else None))
        if en.stato in ("ASSENTE", "RITIRATO", "NON_IDONEO"):
            ev.append(Evento(en.updated_at, en.get_stato_display(), f"edizione {s.codice_sessione}", KO,
                             en.assignment.ciclo if en.assignment_id else None))
    da_link = set(TrainingElearningRispostaAperta.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id,
                                                                record__isnull=False).values_list("record_id", flat=True))
    from .elearning_corso_gestione import COME
    for rec in (TrainingEmployeeRecord.tutti.filter(corso=corso, legacy_anagrafica_id=legacy_id)
                .select_related("sessione")):
        tipo, det = origine_record(rec, da_link)
        parti = [f"{COME[tipo]}, {det}" if det else COME[tipo]]
        parti.append(f"valido fino al {rec.data_scadenza:%d/%m/%Y}" if rec.data_scadenza else "senza scadenza")
        if rec.numero_protocollo:
            parti.append(f"attestato {rec.numero_protocollo}")
        if rec.course_version_snapshot:
            parti.append(f"versione {rec.course_version_snapshot}")
        titolo = "Completato" if rec.idoneo else "Non idoneo"
        ev.append(Evento(rec.data_completamento, titolo, " · ".join(parti), OK if rec.idoneo else KO))
        if rec.annullato_il:
            ev.append(Evento(rec.annullato_il, "Completamento annullato",
                             f"da {rec.annullato_da_nome or '—'}: «{rec.annullato_motivo}»", KO))
    return _per_ciclo(ev, corso, legacy_id)


def _per_ciclo(ev: list[Evento], corso, legacy_id: int) -> list[Ciclo]:
    """Gli eventi senza ciclo (link aperto, completamenti) vanno nel ciclo in corso alla loro data."""
    from ..models_formazione import TrainingAssignment
    inizi = sorted((Evento(a.created_at or a.data_assegnazione, "").ordine, a.ciclo)
                   for a in TrainingAssignment.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id))
    for e in ev:
        if e.ciclo is None:
            e.ciclo = 1
            for quando, c in inizi:
                if quando <= e.ordine:
                    e.ciclo = max(e.ciclo, c)
    numeri = sorted({e.ciclo for e in ev}, reverse=True)
    cicli = []
    for i, n in enumerate(numeri):
        voci = sorted((e for e in ev if e.ciclo == n), key=lambda x: x.ordine, reverse=True)
        cicli.append(Ciclo(n if len(numeri) > 1 else None, corrente=(i == 0 and len(numeri) > 1), eventi=voci))
    return cicli


class RipetereError(ValueError):
    pass


def fai_ripetere(corso, legacy_ids, *, user, motivo: str, entro: date | None = None,
                 annulla: bool = False, avvisa: bool = True) -> dict:
    """Apre un nuovo ciclo del corso per chi l'ha già fatto. Ritorna ``{"fatti": [...], "saltati": [(id, motivo)]}``.

    - ``annulla=False``: il completamento resta valido fino al nuovo (scadenze e qualifica invariate);
    - ``annulla=True``: il completamento in vigore si annulla con lo stesso motivo (resta leggibile).
    La nuova assegnazione porta la nota «Da ripetere: <motivo>»: il completamento di prima non si
    riusa (``completamento_riusabile``) e l'assegnazione si chiude solo con un completamento nuovo."""
    from ..models_formazione import TrainingAssignment
    from .elearning_fruizione import ciclo_corrente
    from .formazione_completamento import ultimi_record_idonei
    from .formazione_integrita import annulla_record

    motivo = (motivo or "").strip()
    if not motivo:
        raise RipetereError("Indica il motivo: resta nella cronologia della persona.")
    fatti, saltati = [], []
    oggi = timezone.localdate()
    ultimi = ultimi_record_idonei([corso.pk], list(legacy_ids), oggi=oggi)
    from .esterni import esterni_ids
    esterni = esterni_ids()
    for lid in legacy_ids:
        if lid in esterni:
            saltati.append((lid, "collaboratore esterno: non si iscrive ai corsi"))
            continue
        rec = ultimi.get((lid, corso.pk))
        if rec is None:
            saltati.append((lid, "non ha un completamento del corso: assegnalo"))
            continue
        aperta = (TrainingAssignment.objects.filter(corso=corso, legacy_anagrafica_id=lid)
                  .exclude(stato__in=("COMPLETATO", "ESONERATO")).order_by("-ciclo").first())
        try:
            with transaction.atomic():
                if annulla:
                    from .formazione_completamento import record_in_vigore
                    if record_in_vigore(rec, oggi):
                        annulla_record(rec, user, f"Da ripetere: {motivo}")
                    # L'annullamento può riaprire l'assegnazione del ciclo: si riusa quella.
                    aperta = (TrainingAssignment.objects.filter(corso=corso, legacy_anagrafica_id=lid)
                              .exclude(stato__in=("COMPLETATO", "ESONERATO")).order_by("-ciclo").first())
                nota = f"{PREFISSO_RIPETERE} {motivo}"[:2000]
                if aperta is not None:
                    aperta.note = nota
                    aperta.due_date = entro or aperta.due_date
                    aperta.assigned_by = user
                    aperta.stato = "ASSEGNATO"
                    aperta.save(update_fields=["note", "due_date", "assigned_by", "stato"])
                    # Ciclo nuovo anche per l'e-learning: si riparte da capo (slide e tentativi).
                    if aperta.ciclo <= ciclo_corrente(corso, lid) and _iscrizione_del_ciclo_usata(corso, lid, aperta.ciclo):
                        aperta.ciclo = ciclo_corrente(corso, lid) + 1
                        aperta.save(update_fields=["ciclo"])
                else:
                    TrainingAssignment.objects.create(
                        corso=corso, legacy_anagrafica_id=lid, ciclo=ciclo_corrente(corso, lid) + 1,
                        stato="ASSEGNATO", piano=corso.piano, due_date=entro, assigned_by=user, note=nota,
                    )
        except Exception as exc:  # edizione chiusa, record già annullato, ...
            logger.info("Fai ripetere saltato per %s sul corso %s: %s", lid, corso.pk, exc)
            saltati.append((lid, str(exc) or "errore"))
            continue
        fatti.append(lid)
        if avvisa and corso.is_elearning:
            try:
                from .elearning_notifications import notify_corso_assegnato
                notify_corso_assegnato(corso.pk, lid)
            except Exception:
                logger.debug("Avviso «Fai ripetere» non inviato", exc_info=True)
    return {"fatti": fatti, "saltati": saltati}


def _iscrizione_del_ciclo_usata(corso, legacy_id: int, ciclo: int) -> bool:
    from ..models_formazione import TrainingElearningEnrollment
    return TrainingElearningEnrollment.objects.filter(corso=corso, legacy_anagrafica_id=legacy_id, ciclo=ciclo).exists()
