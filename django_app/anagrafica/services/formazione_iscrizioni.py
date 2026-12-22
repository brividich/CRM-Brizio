"""Stato ed esito delle iscrizioni a un'edizione, per una persona o per molte (22/12/2026).

- ``salva_iscrizione``: l'unico punto che applica i controlli di «Modifica iscrizione» (dati del modulo,
  completamento già a libretto, regola di superamento, forzatura) e crea il completamento;
- ``esiti_in_blocco``: gli stessi controlli persona per persona. Chi non li supera resta com'era, col motivo;
- ``cosa_si_perde``: che cosa sparirebbe togliendo una persona dagli iscritti.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from django.db import transaction
from django.forms.models import model_to_dict
from django.utils import timezone

from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment

logger = logging.getLogger(__name__)

A_LIBRETTO = ("Il completamento è già a libretto: per cambiare l'esito annulla prima il "
              "completamento indicando il motivo.")
CAMPI_BLOCCO = ("stato", "idoneo", "verifica_superata", "data_verifica", "data_completamento")


@dataclass
class Esito:
    ok: bool = False
    errori: list[str] = field(default_factory=list)
    bloccanti: list[str] = field(default_factory=list)  # regola di superamento: si può forzare
    completato: bool = False                            # con questo salvataggio è andato a libretto
    forzato: list[str] = field(default_factory=list)    # motivi superati con la forzatura (per l'audit)


def dati_attuali(iscrizione) -> dict:
    """I valori di oggi nella forma del modulo: ciò che non si cambia resta com'è."""
    from ..forms import TrainingEnrollmentEditForm
    valori = model_to_dict(iscrizione, fields=TrainingEnrollmentEditForm.Meta.fields)
    return {k: "" if v is None else v for k, v in valori.items()}


def salva_iscrizione(iscrizione, dati, user, *, forza=False, conserva=False, prova=False) -> Esito:
    """Applica ``dati`` (campi di ``TrainingEnrollmentEditForm``) all'iscrizione.

    ``conserva``: se la regola di superamento blocca il completamento salva gli altri dati e lascia lo
    stato di prima (invio classico della pagina); altrimenti non salva niente. ``prova``: solo i controlli."""
    from ..forms import TrainingEnrollmentEditForm
    from ..views.formazione import _crea_employee_record, _motivi_blocco_completamento

    prima, idoneo_prima, verifica_prima = iscrizione.stato, iscrizione.idoneo, iscrizione.verifica_superata
    form = TrainingEnrollmentEditForm(dati, instance=iscrizione)
    if not form.is_valid():
        return Esito(errori=[str(e) for errori in form.errors.values() for e in errori])
    # Vuoto = «non indicato», non inviato = com'era: la spunta da sola non distingue il no dal non so.
    dedotta = form.cleaned_data.get("punteggio") is not None and form.cleaned_data.get("punteggio_minimo") is not None
    if not dati.get("idoneo"):
        iscrizione.idoneo = None if "idoneo" in dati else idoneo_prima
    if not dati.get("verifica_superata") and not dedotta:
        iscrizione.verifica_superata = None if "verifica_superata" in dati else verifica_prima
    if (prima == "COMPLETATO" and iscrizione.stato != "COMPLETATO"
            and TrainingEmployeeRecord.objects.filter(enrollment_id=iscrizione.pk).exists()):
        return Esito(errori=[A_LIBRETTO])
    completa = iscrizione.stato == "COMPLETATO" and prima != "COMPLETATO"
    if completa and iscrizione.idoneo is not False and TrainingEmployeeRecord.objects.filter(
            enrollment_id=iscrizione.pk, idoneo=False).exists():
        return Esito(errori=["A libretto c'è già un completamento «non idoneo» per questa iscrizione: "
                             "annullalo indicando il motivo, poi registra quello nuovo."])
    motivi = _motivi_blocco_completamento(iscrizione) if completa else []
    if motivi and not forza:
        if conserva:
            iscrizione.stato = prima
            form.save()
        return Esito(bloccanti=motivi)
    if not prova:
        with transaction.atomic():
            form.save()
            if completa:
                _crea_employee_record(iscrizione, user)
    return Esito(ok=True, completato=completa, forzato=motivi)


def data_completamento_proposta(sessione, isc, oggi):
    """Come «Chiudi l'edizione»: ultima presenza, poi fine edizione (mai dopo oggi). Online: il giorno del test."""
    from .formazione_completamento import ultima_presenza
    return (isc.data_completamento
            or ultima_presenza(sessione.pk, isc.legacy_anagrafica_id, oggi=oggi)
            or (isc.data_verifica if sessione.modalita == "ONLINE" else None)
            or min(sessione.data_fine or oggi, oggi))


def esiti_in_blocco(sessione, ids, modifiche: dict, user, *, forza=False, prova=False) -> dict:
    """Stesso stato/esito a più persone (``ids`` = id anagrafica). Ognuna passa da ``salva_iscrizione``.

    ``fatti``; ``saltati`` {id: motivo}; ``forzabili`` {id: motivi} = fermati solo dalla regola di
    superamento; ``a_libretto``; ``avvisi`` {id: testo} da leggere prima di confermare; ``prima`` {id: valori}
    per tornare indietro (solo dove si può); ``forzati`` [(iscrizione_id, motivi)] per l'audit."""
    from .formazione_aula import _completamenti_altra_strada

    ids = list(dict.fromkeys(int(i) for i in ids))
    righe = {i.legacy_anagrafica_id: i for i in TrainingEnrollment.objects.filter(
        sessione=sessione, legacy_anagrafica_id__in=ids)}
    stato = modifiche.get("stato") or ""
    completa = stato == "COMPLETATO"
    altrove = _completamenti_altra_strada(sessione, righe) if completa and prova else {}
    oggi = timezone.localdate()
    out = {"fatti": [], "saltati": {}, "forzabili": {}, "a_libretto": [], "avvisi": {}, "prima": {}, "forzati": []}
    for lid in ids:
        isc = righe.get(lid)
        if isc is None:
            out["saltati"][lid] = "non è più fra gli iscritti"
            continue
        if completa and isc.stato == "COMPLETATO":
            out["saltati"][lid] = "è già «Completato»"
            continue
        isc.sessione = sessione
        prima = {"stato": isc.stato, "idoneo": isc.idoneo}
        avvisi = []
        if completa and (isc.idoneo is False or isc.stato in ("NON_IDONEO", "ASSENTE", "RITIRATO")):
            avvisi.append("oggi è «Non idoneo»" if isc.idoneo is False else f"oggi è «{isc.get_stato_display()}»")
        if lid in altrove:
            avvisi.append(f"già completato il {altrove[lid].data_completamento:%d/%m/%Y} per altra strada")
        dati = {**dati_attuali(isc), **{k: v for k, v in modifiche.items() if k in CAMPI_BLOCCO}}
        try:
            if completa:
                dati["idoneo"] = True
                dati["data_completamento"] = modifiche.get("data_completamento") or data_completamento_proposta(
                    sessione, isc, oggi)
            elif stato == "NON_IDONEO":
                dati["idoneo"] = False
            esito = salva_iscrizione(isc, dati, user, forza=forza, prova=prova)
        except Exception:  # noqa: BLE001 - una persona non deve fermare le altre
            logger.exception("Esito in blocco non salvato (sessione %s, persona %s)", sessione.pk, lid)
            out["saltati"][lid] = "errore interno, non salvato"
            continue
        if not esito.ok:
            motivi = esito.bloccanti or esito.errori
            out["saltati"][lid] = "; ".join(motivi)
            if esito.bloccanti:
                out["forzabili"][lid] = esito.bloccanti
            continue
        out["fatti"].append(lid)
        if avvisi:
            out["avvisi"][lid] = ", ".join(avvisi)
        if esito.completato:
            out["a_libretto"].append(lid)
        if esito.forzato:
            out["forzati"].append((isc.pk, esito.forzato))
        if stato and prima["stato"] != "COMPLETATO" and not completa:
            out["prima"][lid] = prima
    return out


# Dati legati all'iscrizione che rimettendo la persona non tornano.
_COLLEGATI = {
    "presenze_lezione": "ha già presenze registrate",
    "turni": "ha turni assegnati",
    "avanzamento_online": "ha già iniziato la lezione online",
    "percorsi": "è in un percorso formativo",
}


def cosa_si_perde(sessione, iscrizioni) -> dict[int, str]:
    """``{iscrizione_id: testo}`` solo per chi, tolto e rimesso, non tornerebbe com'era."""
    from .formazione_preparazione import con_presenze

    iscrizioni = list(iscrizioni)
    presenze = con_presenze(sessione)
    out: dict[int, str] = {}
    for i in iscrizioni:
        if i.legacy_anagrafica_id in presenze:
            out[i.pk] = _COLLEGATI["presenze_lezione"]
        elif i.stato != "ISCRITTO":
            out[i.pk] = f"è «{i.get_stato_display()}»"
        elif i.note:
            out[i.pk] = "ha una nota sull'iscrizione"
        elif (i.ore_frequentate or i.punteggio is not None or i.idoneo is not None or i.verifica_superata is not None
              or i.esito_esame or i.data_verifica or i.data_completamento or i.modalita_verifica):
            out[i.pk] = "ha già dati sull'esito"
    for rel in TrainingEnrollment._meta.related_objects:
        campo = rel.field.name
        for pk in (rel.related_model._default_manager.filter(**{f"{campo}__in": iscrizioni})
                   .values_list(f"{campo}_id", flat=True)):
            out.setdefault(pk, _COLLEGATI.get(rel.get_accessor_name(), "ha dati collegati"))
    return out
