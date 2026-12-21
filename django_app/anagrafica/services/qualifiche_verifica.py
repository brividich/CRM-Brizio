"""Qualifiche da verificare: qual è la prova di ognuna e conferma di più qualifiche insieme.

Prova, in ordine: documento caricato sulla qualifica, attestato archiviato del corso che l'ha
rilasciata, completamento del corso registrato (senza documento), nessuna.
"""
from __future__ import annotations

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from ..models import DipendenteQualifica
from ..models_formazione import TrainingCertificate, TrainingEmployeeRecord

DOCUMENTO, CORSO, NESSUNA = "documento", "corso", "nessuna"
PROVE = {DOCUMENTO: "Con documento", CORSO: "Solo corso registrato", NESSUNA: "Senza prova"}


def prove(quals) -> dict[int, dict]:
    """{qualifica: {"tipo", "etichetta", "url"}}."""
    from ..reportistica.dati import filtra_in

    record_ids = {q.record_formazione_id for q in quals if q.record_formazione_id}
    validi = {r.pk: r for r in filtra_in(TrainingEmployeeRecord.objects.filter(annullato_il__isnull=True), "pk", record_ids)}
    con_file = {c.record_id for c in filtra_in(TrainingCertificate.objects.filter(file_attestato__isnull=False)
                                               .exclude(file_attestato__file=""), "record_id", validi)}
    out = {}
    for q in quals:
        rec = validi.get(q.record_formazione_id)
        if q.documento:
            out[q.pk] = {"tipo": DOCUMENTO, "etichetta": "Documento", "url": reverse(
                "anagrafica:dipendente_qualifica_evidenza", args=[q.legacy_anagrafica_id, q.pk])}
        elif rec is not None and rec.pk in con_file:
            out[q.pk] = {"tipo": DOCUMENTO, "etichetta": "Attestato", "url": reverse(
                "anagrafica:formazione_attestato_file", args=[rec.pk])}
        elif rec is not None:
            out[q.pk] = {"tipo": CORSO, "etichetta": f"Corso del {rec.data_completamento:%d/%m/%Y}", "url": reverse(
                "anagrafica:dipendente_libretto_formativo", args=[q.legacy_anagrafica_id])}
        else:
            out[q.pk] = {"tipo": NESSUNA, "etichetta": "Nessuna", "url": ""}
    return out


def da_verificare(conta) -> list:
    """Qualifiche correnti non verificate né revocate, nel perimetro ``conta`` (vedi views.qualifiche)."""
    return [q for q in (DipendenteQualifica.objects.filter(verificata=False, revocata_il__isnull=True)
                        .select_related("tipo")) if conta(q)]


def verifica(quals, utente) -> list[int]:
    """Segna come verificate; salta quelle verificate nel frattempo. Ritorna gli id cambiati."""
    ora, fatti = timezone.now(), []
    with transaction.atomic():
        for q in quals:
            corrente = DipendenteQualifica.objects.select_for_update().filter(pk=q.pk, verificata=False).first()
            if corrente is None:
                continue
            corrente.verificata, corrente.verificata_da, corrente.verificata_il = True, utente, ora
            corrente.save(update_fields=["verificata", "verificata_da", "verificata_il"])
            fatti.append(corrente.pk)
    return fatti
