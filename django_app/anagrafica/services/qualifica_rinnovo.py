"""Rinnovo di una qualifica = edizione del corso che la rilascia (16/12/2026).

Prima una qualifica con un corso collegato si poteva rinnovare in due modi, che non si
parlavano: la «Sessione di rinnovo» delle Qualifiche (scrive la qualifica e basta) e
l'edizione del corso (presenze, verifica, attestato, MOD.040, e alla chiusura la qualifica).
In produzione la sessione n. 1 (RLS, 02/12/2026) era lo stesso evento dell'edizione
25095-26E1 del corso che rilascia RLS, registrato due volte.

Regola: se un corso attivo rilascia la qualifica, il rinnovo passa SEMPRE da un'edizione di
quel corso. A chi ha già la qualifica si propone l'aggiornamento, a chi non ce l'ha il corso
base (``abilitazioni.corso_per``). La qualifica si rinnova da sola alla chiusura dell'edizione
(``formazione_completamento.dopo_completamento``). La sessione di sole qualifiche resta per le
qualifiche che nessun corso rilascia.
"""
from __future__ import annotations

from datetime import timedelta

__all__ = ["corsi_del_tipo", "dividi_per_corso", "edizioni_vicine", "collega", "GIORNI_VICINANZA"]

GIORNI_VICINANZA = 7


def corsi_del_tipo(tipo) -> dict:
    """{"BASE": corso, "AGGIORNAMENTO": corso} fra i corsi attivi che rilasciano la qualifica."""
    from .abilitazioni import corsi_per_tipo
    return corsi_per_tipo([tipo]).get(tipo.pk, {})


def dividi_per_corso(tipo, legacy_ids) -> list[tuple[object, list[int]]]:
    """[(corso, [id])] dal gruppo più numeroso: aggiornamento a chi ha già la qualifica, base agli altri."""
    from ..models import DipendenteQualifica
    from .abilitazioni import MANCANTE, SCADUTA, corso_per

    corsi = corsi_del_tipo(tipo)
    if not corsi:
        return []
    con = set(DipendenteQualifica.objects.filter(tipo=tipo, legacy_anagrafica_id__in=list(legacy_ids))
              .values_list("legacy_anagrafica_id", flat=True))
    gruppi: dict[int, tuple[object, list[int]]] = {}
    for lid in legacy_ids:
        corso = corso_per(corsi, SCADUTA if lid in con else MANCANTE)
        gruppi.setdefault(corso.pk, (corso, []))[1].append(lid)
    return sorted(gruppi.values(), key=lambda g: -len(g[1]))


def edizioni_vicine(sessione_qualifica):
    """Edizioni dei corsi che rilasciano la qualifica entro una settimana dalla data della sessione."""
    from ..models_formazione import TrainingSession

    d = sessione_qualifica.data_conseguimento
    return (TrainingSession.objects
            .filter(corso__qualifica_id=sessione_qualifica.tipo_id,
                    data_inizio__lte=d + timedelta(days=GIORNI_VICINANZA),
                    data_fine__gte=d - timedelta(days=GIORNI_VICINANZA))
            .exclude(stato="ANNULLATA").select_related("corso").order_by("data_inizio"))


def collega(sessione_qualifica, edizione) -> dict:
    """Lega la sessione di qualifica all'edizione (lo stesso evento) e dice chi non è iscritto.

    Niente si cancella: le qualifiche già scritte restano, la sessione diventa la vista
    «qualifiche» dell'edizione. Chi è nella sessione ma non fra gli iscritti dell'edizione
    viene iscritto se l'edizione è ancora aperta, altrimenti resta nell'elenco da guardare."""
    from ..models_formazione import TrainingEnrollment

    if edizione.corso.qualifica_id != sessione_qualifica.tipo_id:
        raise ValueError("L'edizione è di un corso che non rilascia questa qualifica.")
    sessione_qualifica.training_session = edizione
    sessione_qualifica.save(update_fields=["training_session", "updated_at"])
    persone = list(sessione_qualifica.qualifiche.values_list("legacy_anagrafica_id", flat=True))
    iscritti = set(edizione.iscrizioni.values_list("legacy_anagrafica_id", flat=True))
    mancano = [lid for lid in persone if lid not in iscritti]
    iscritti_ora = []
    if mancano and not edizione.is_chiusa:
        for lid in mancano:
            TrainingEnrollment.objects.get_or_create(sessione=edizione, legacy_anagrafica_id=lid,
                                                     defaults={"stato": "ISCRITTO"})
            iscritti_ora.append(lid)
        mancano = []
    return {"iscritti_ora": iscritti_ora, "non_iscritti": mancano}
