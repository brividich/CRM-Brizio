"""Assegnazioni automatiche dei corsi e-learning e cicli di aggiornamento.

Fonte unica degli obblighi: il motore dei requisiti (``services.requisiti``), lo
stesso di scadenzario, libretto e cruscotto. Copre già mansione di rischio,
mansione lavorativa, area, ruoli operativi, regole per persona e processi
MOD.128. Qui si trasforma ogni obbligo **non soddisfatto** su un corso
e-learning pubblicato in una ``TrainingAssignment`` del ciclo corrente, con
scadenza, e si notifica il dipendente.

- Idempotente: ``get_or_create`` su (corso, dipendente, ciclo); non cancella nulla.
- Rinnovo: un obbligo **completato in passato** e in scadenza entro la finestra
  delle impostazioni (o scaduto) apre il ciclo successivo (iscrizione e
  assegnazione nuove), lasciando intatta la storia del ciclo precedente.
- Cessati e persone senza anagrafica attiva esclusi.
- Chi è già iscritto a un'edizione aperta dello stesso corso (es. «Online: slide + test»)
  non riceve anche l'assegnazione: il corso lo fa dall'edizione (un corso, una voce).
- Chi non l'ha fatto in tempo (o non l'ha superato) in un'edizione online non viene riassegnato né
  avvisato: per recuperare lo si iscrive a un'altra edizione (richiesta del 30/12/2026).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db import IntegrityError, transaction

logger = logging.getLogger(__name__)

STATI_DA_ASSEGNARE = ("MAI_FREQUENTATO", "SCADUTO")  # in scadenza: vedi finestra di rinnovo


def esonera_esterni() -> int:
    """Le assegnazioni mai iniziate dei collaboratori esterni diventano «Esonerato»: non sono da formare.

    Riguarda quelle nate prima della regola (30/12/2026); chi ha già iniziato o finito non si tocca."""
    from ..models_formazione import TrainingAssignment
    from .esterni import esterni_ids

    fuori = esterni_ids()
    if not fuori:
        return 0
    return TrainingAssignment.objects.filter(legacy_anagrafica_id__in=fuori, stato="ASSEGNATO").update(stato="ESONERATO")


def sincronizza(legacy_ids=None, *, oggi=None, notifica: bool = True) -> dict:
    """Crea le assegnazioni mancanti per gli obblighi su corsi e-learning pubblicati."""
    from ..models_formazione import ElearningConfig, TrainingAssignment
    from . import requisiti
    from ..scadenze_soglie import GIORNI_PREAVVISO
    from .elearning_fruizione import ciclo_per_nuova_assegnazione

    ctx = requisiti.ambito(oggi)
    oggi = ctx.today
    cfg = ElearningConfig.get_instance()
    entro = oggi + timedelta(days=int(cfg.giorni_entro_default or 30))
    finestra = oggi + timedelta(days=int(cfg.finestra_rinnovo_giorni or GIORNI_PREAVVISO))

    from .elearning_fruizione import corsi_pubblicati
    pubblicati = set(corsi_pubblicati().values_list("pk", flat=True))
    report = {"persone": 0, "assegnate": 0, "rinnovi": 0, "gia_presenti": 0}
    report["esterni_esonerati"] = esonera_esterni()
    if not pubblicati:
        return report
    persone = {d.id: d for d in ctx._tutti() if d.data_cessazione is None and d.attivo_legacy and not d.esterno}
    if legacy_ids is not None:
        voluti = {ctx.canonico(int(i)) for i in legacy_ids}
        persone = {pid: p for pid, p in persone.items() if pid in voluti}
    report["persone"] = len(persone)
    report["gia_iscritti"] = 0
    report["non_in_tempo"] = 0
    iscritti = iscritti_edizioni_aperte(pubblicati)
    non_in_tempo = non_completati_online(pubblicati)
    for voce in requisiti.formazione(ctx, persone):
        if voce.corso.pk not in pubblicati or not voce.obbligatorio:
            continue
        if (voce.corso.pk, voce.persona) in iscritti:
            report["gia_iscritti"] += 1
            continue
        edizione = non_in_tempo.get((voce.corso.pk, voce.persona))
        if edizione and (voce.completato is None or voce.completato < edizione):
            report["non_in_tempo"] += 1
            continue
        in_scadenza = voce.scadenza is not None and voce.scadenza <= finestra
        if voce.stato not in STATI_DA_ASSEGNARE and not in_scadenza:
            continue
        rinnovo = voce.completato is not None
        # Ciclo completato da qualunque strada (aula, e-learning, link aperto, import): il rinnovo
        # apre il successivo; altrimenti si riusa l'assegnazione aperta del ciclo corrente.
        ciclo = ciclo_per_nuova_assegnazione(voce.corso, voce.persona)
        try:
            with transaction.atomic():
                assegnazione, creata = TrainingAssignment.objects.get_or_create(
                    corso=voce.corso, legacy_anagrafica_id=voce.persona, ciclo=ciclo,
                    defaults={"due_date": min(entro, voce.scadenza) if (rinnovo and voce.scadenza and voce.scadenza > oggi) else entro,
                              "note": ("Rinnovo: " if rinnovo else "Obbligo: ") + "; ".join(voce.origini)[:400]},
                )
        except IntegrityError:
            creata = False
        if not creata:
            report["gia_presenti"] += 1
            continue
        report["rinnovi" if rinnovo else "assegnate"] += 1
        if notifica:
            pid, corso_id = voce.persona, voce.corso.pk
            transaction.on_commit(lambda pid=pid, corso_id=corso_id: _notifica(corso_id, pid))
    return report


def iscritti_edizioni_aperte(corsi_ids=None) -> set[tuple[int, int]]:
    """(corso, persona) con un'iscrizione ancora valida a un'edizione non chiusa né annullata."""
    from ..models_formazione import TrainingEnrollment
    from .sessione_online import ESITI_FINALI_NEGATIVI, STATI_SESSIONE_CHIUSA
    qs = (TrainingEnrollment.objects.exclude(stato__in=ESITI_FINALI_NEGATIVI)
          .exclude(sessione__stato__in=STATI_SESSIONE_CHIUSA)
          .filter(sessione__approvata_il__isnull=True))
    if corsi_ids is not None:
        qs = qs.filter(sessione__corso_id__in=list(corsi_ids))
    return set(qs.values_list("sessione__corso_id", "legacy_anagrafica_id"))


def non_completati_online(corsi_ids) -> dict[tuple[int, int], object]:
    """{(corso, persona): inizio dell'ultima edizione online finita senza completamento}."""
    from ..models_formazione import TrainingEnrollment
    return {(c, p): inizio for c, p, inizio in (
        TrainingEnrollment.objects.filter(stato__in=("ASSENTE", "NON_IDONEO"), sessione__modalita="ONLINE",
                                          sessione__corso_id__in=list(corsi_ids), sessione__data_inizio__isnull=False)
        .exclude(sessione__stato="ANNULLATA").order_by("sessione__data_inizio")
        .values_list("sessione__corso_id", "legacy_anagrafica_id", "sessione__data_inizio"))}


def _notifica(corso_id: int, legacy_id: int) -> None:
    try:
        from .elearning_notifications import notify_corso_assegnato
        notify_corso_assegnato(corso_id, legacy_id)
    except Exception:
        logger.warning("notifica assegnazione e-learning fallita (%s, %s)", corso_id, legacy_id, exc_info=True)
