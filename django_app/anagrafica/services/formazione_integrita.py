"""Integrità dei dati della formazione d'aula (MT CN 06 §9, MT CN 08 §7.3, MOD.040).

Tre responsabilità, tutte qui perché viste, comando e test leggano le stesse regole:

1. **Edizione chiusa.** Un'edizione COMPLETATA o approvata non si modifica più:
   calendario, iscritti e presenze sono l'evidenza degli attestati già emessi.
   Si corregge riaprendola con un motivo (``riapri_edizione``).
2. **Approvazione del MOD.040** (``approva_edizione``) con i controlli di
   completezza della registrazione richiesti da MT CN 06 §9.2
   (``requisiti_approvazione``), e verifica «assenza NC nei 6 mesi»
   (``registra_verifica_nc``).
3. **Annullamento motivato** di un completamento (``annulla_record``) al posto
   della cancellazione, e **controlli di integrità** sull'archivio
   (``controlli_integrita``) usati dalla pagina «Integrità dati» e dal comando
   ``verifica_integrita_formazione``.
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone

logger = logging.getLogger(__name__)

__all__ = [
    "EdizioneChiusa",
    "motivo_blocco_edizione",
    "verifica_edizione_modificabile",
    "requisiti_approvazione",
    "approva_edizione",
    "riapri_edizione",
    "registra_verifica_nc",
    "annulla_record",
    "controlli_integrita",
    "correggi",
    "nome_utente",
]

STATI_FINALI_ISCRIZIONE = ("COMPLETATO", "NON_IDONEO", "ASSENTE", "RITIRATO")


class EdizioneChiusa(Exception):
    """L'edizione è chiusa: la modifica richiesta va fatta dopo averla riaperta."""


def nome_utente(user) -> str:
    if user is None:
        return ""
    nome = ""
    try:
        nome = (user.get_full_name() or "").strip()
    except Exception:
        nome = ""
    return (nome or getattr(user, "username", "") or "")[:200]


# ── 1. Edizione chiusa ──────────────────────────────────────────────────────

def motivo_blocco_edizione(sessione) -> str:
    """Testo da mostrare se l'edizione è chiusa, stringa vuota altrimenti."""
    if sessione is None:
        return ""
    if sessione.is_approvata:
        return (f"L'edizione «{sessione.codice_sessione}» è approvata (MOD.040): "
                "per correggerla riaprila indicando il motivo.")
    if sessione.stato == "COMPLETATA":
        return (f"L'edizione «{sessione.codice_sessione}» è completata: calendario, iscritti "
                "e presenze non si modificano più. Per correggerla riaprila indicando il motivo.")
    if sessione.stato == "ANNULLATA":
        return (f"L'edizione «{sessione.codice_sessione}» è annullata: calendario, iscritti "
                "e presenze non si modificano. Per usarla di nuovo riaprila indicando il motivo.")
    return ""


def verifica_edizione_modificabile(sessione) -> None:
    motivo = motivo_blocco_edizione(sessione)
    if motivo:
        raise EdizioneChiusa(motivo)


# ── 2. Approvazione MOD.040 ─────────────────────────────────────────────────

@dataclass
class EsitoRequisiti:
    mancanti: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.mancanti


def requisiti_approvazione(sessione) -> EsitoRequisiti:
    """Contenuto minimo della registrazione (MT CN 06 §9.2): argomento, date,
    partecipanti, docente o tutor, esito. Più lo stato COMPLETATA."""
    esito = EsitoRequisiti()
    lezioni = list(sessione.lezioni.all())
    iscrizioni = list(sessione.iscrizioni.all())

    if sessione.stato != "COMPLETATA":
        esito.mancanti.append("l'edizione non è nello stato «Completata»")
    ha_argomento = sessione.programma.exists() or any((lz.argomento or "").strip() for lz in lezioni)
    if not ha_argomento:
        esito.mancanti.append("manca l'argomento: nessuna voce di programma e nessuna giornata con argomento")
    if not lezioni and not sessione.data_inizio:
        esito.mancanti.append("mancano le date")
    if not iscrizioni:
        esito.mancanti.append("nessun partecipante iscritto")
    ha_docente = bool(
        sessione.docente_id or sessione.docente_ente_id or (sessione.docente_nome or "").strip()
        or any(lz.docente_id or lz.docente_ente_id or (lz.docente_nome or "").strip() for lz in lezioni)
    )
    if not ha_docente:
        esito.mancanti.append("manca il docente o tutor (sull'edizione o su almeno una giornata)")
    aperti = [i for i in iscrizioni if i.stato not in STATI_FINALI_ISCRIZIONE]
    if aperti:
        esito.mancanti.append(
            f"{len(aperti)} partecipant{'e' if len(aperti) == 1 else 'i'} senza esito "
            "(ancora «Iscritto» o «In corso»)"
        )
    return esito


def approva_edizione(sessione, user, note: str = "") -> int:
    """Approva il MOD.040 dell'edizione. Ritorna i completamenti validati.

    I completamenti dell'edizione ancora senza validazione prendono la stessa
    firma: l'approvazione MSM/MSO è la loro validazione formale (§9.3)."""
    from ..models_formazione import TrainingEmployeeRecord

    if sessione.is_approvata:
        raise ValueError("L'edizione è già approvata.")
    req = requisiti_approvazione(sessione)
    if not req.ok:
        raise ValueError("Approvazione non possibile: " + "; ".join(req.mancanti) + ".")
    adesso = timezone.now()
    with transaction.atomic():
        sessione.approvata_il = adesso
        sessione.approvata_da = user
        sessione.approvata_da_nome = nome_utente(user)
        sessione.approvazione_note = (note or "").strip()
        sessione.save(update_fields=["approvata_il", "approvata_da", "approvata_da_nome",
                                     "approvazione_note", "updated_at"])
        validati = 0
        for rec in TrainingEmployeeRecord.objects.filter(sessione=sessione, validato_da__isnull=True):
            rec.validato_da = user
            rec.validato_il = timezone.localdate()
            rec.save(update_fields=["validato_da", "validato_il"])
            validati += 1
    return validati


def riapri_edizione(sessione, user, motivo: str) -> dict:
    """Riapre un'edizione chiusa. Il motivo è obbligatorio e torna al chiamante
    per il registro attività: l'approvazione revocata resta leggibile lì."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Indica il motivo della riapertura.")
    annullata = sessione.stato == "ANNULLATA"
    if not sessione.is_chiusa and not annullata:
        raise ValueError("L'edizione non è chiusa.")
    traccia = {
        "stato_precedente": sessione.stato,
        "approvata_il": sessione.approvata_il.isoformat() if sessione.approvata_il else None,
        "approvata_da": sessione.approvata_da_nome,
        "motivo": motivo,
    }
    if annullata:
        # Chi era stato ritirato dall'annullamento torna iscritto; i ritiri scelti a mano restano.
        from .formazione_aula import NOTA_EDIZIONE_ANNULLATA
        n = 0
        for e in sessione.iscrizioni.filter(stato="RITIRATO", note__endswith=NOTA_EDIZIONE_ANNULLATA):
            e.stato = "ISCRITTO"
            e.note = (e.note[: -len(NOTA_EDIZIONE_ANNULLATA)]).rstrip("\n")
            e.save(update_fields=["stato", "note", "updated_at"])
            n += 1
        traccia["iscrizioni_ripristinate"] = n
    oggi = timezone.localdate()
    sessione.stato = "PIANIFICATA" if annullata and sessione.data_inizio and sessione.data_inizio > oggi else "IN_CORSO"
    sessione.approvata_il = None
    sessione.approvata_da = None
    sessione.approvata_da_nome = ""
    sessione.approvazione_note = ""
    sessione.save(update_fields=["stato", "approvata_il", "approvata_da", "approvata_da_nome",
                                 "approvazione_note", "updated_at"])
    return traccia


def registra_verifica_nc(sessione, user, esito: str, note: str = "") -> None:
    validi = {c for c, _ in sessione.VERIFICA_NC_CHOICES}
    if esito not in validi:
        raise ValueError("Esito della verifica NC non valido.")
    if esito == "NO" and not (note or "").strip():
        raise ValueError("Con NC riconducibili alla formazione descrivi l'esito e l'azione decisa.")
    sessione.verifica_nc_esito = esito
    sessione.verifica_nc_note = (note or "").strip()
    sessione.verifica_nc_il = timezone.localdate()
    sessione.verifica_nc_da = user
    sessione.verifica_nc_da_nome = nome_utente(user)
    sessione.save(update_fields=["verifica_nc_esito", "verifica_nc_note", "verifica_nc_il",
                                 "verifica_nc_da", "verifica_nc_da_nome", "updated_at"])


# ── 3. Annullamento motivato ────────────────────────────────────────────────

def annulla_record(record, user, motivo: str, *, non_era_presente: bool = False) -> dict:
    """Annulla un completamento senza cancellarlo.

    Con ``non_era_presente`` (corso finito sulla persona sbagliata) l'iscrizione diventa «Ritirato»
    e l'edizione resta chiusa: per gli altri partecipanti non cambia niente.

    - il record esce da requisiti, scadenze, libretto ed export;
    - l'iscrizione collegata torna «In corso» e si stacca, così il corso si
      può chiudere di nuovo con i dati giusti;
    - la qualifica che aveva questo record come prova torna sul completamento
      valido precedente, oppure resta da verificare;
    - l'edizione «Completata» del record torna «In corso» con lo stesso motivo
      (come ``riapri_edizione``), così l'esito si richiude da «Chiudi l'edizione»;
    - le valutazioni di efficacia non ancora compilate del record si eliminano;
    - le assegnazioni del corso chiuse da questo completamento tornano «Assegnato»
      se non resta un altro completamento valido;
    - l'iscrizione e-learning chiusa da questo record torna «In corso» e si stacca.
    Ritorna un riepilogo per messaggio e registro attività."""
    from ..models import DipendenteQualifica
    from ..models_formazione import (
        TrainingAssignment,
        TrainingEfficacia,
        TrainingElearningEnrollment,
        TrainingEmployeeRecord,
    )
    from .formazione_completamento import completamento_valido

    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Indica il motivo dell'annullamento.")
    if record.is_annullato:
        raise ValueError("Il completamento è già annullato.")
    if record.sessione_id and record.sessione.is_approvata:
        raise EdizioneChiusa(motivo_blocco_edizione(record.sessione))

    riepilogo = {"record_id": record.pk, "corso": record.course_code_snapshot or record.corso.codice,
                 "legacy_anagrafica_id": record.legacy_anagrafica_id,
                 "data_completamento": record.data_completamento.isoformat(), "motivo": motivo,
                 "qualifica": ""}
    with transaction.atomic():
        enrollment = record.enrollment
        record.annullato_il = timezone.now()
        record.annullato_da = user
        record.annullato_da_nome = nome_utente(user)
        record.annullato_motivo = motivo
        record.enrollment = None
        # save() rifirma da sé il codice di verifica quando c'è.
        record.save(update_fields=["annullato_il", "annullato_da", "annullato_da_nome",
                                   "annullato_motivo", "enrollment"])
        if enrollment is not None and enrollment.stato == "COMPLETATO":
            enrollment.stato = "RITIRATO" if non_era_presente else "IN_CORSO"
            enrollment.save(update_fields=["stato", "updated_at"])

        sessione = record.sessione if record.sessione_id else None
        if (sessione is not None and sessione.stato == "COMPLETATA" and not sessione.is_approvata
                and not non_era_presente):
            riapri_edizione(sessione, user, motivo)
            riepilogo["edizione_riaperta"] = sessione.codice_sessione

        n_eff, _ = TrainingEfficacia.objects.filter(record=record, valutata_il__isnull=True).delete()
        riepilogo["efficacie_eliminate"] = n_eff

        for el in TrainingElearningEnrollment.objects.filter(record_completamento=record):
            el.stato = "IN_CORSO"
            el.record_completamento = None
            el.data_completamento = None
            el.save(update_fields=["stato", "record_completamento", "data_completamento", "updated_at"])

        if record.corso_id and completamento_valido(record.corso, record.legacy_anagrafica_id) is None:
            # L'assegnazione del ciclo in corso (l'ultimo) era chiusa da questo completamento:
            # senza un altro completamento valido torna da fare. I cicli precedenti restano storia.
            ultima = (TrainingAssignment.objects
                      .filter(corso_id=record.corso_id, legacy_anagrafica_id=record.legacy_anagrafica_id)
                      .order_by("-ciclo", "-pk").first())
            if ultima is not None and ultima.stato == "COMPLETATO":
                TrainingAssignment.objects.filter(pk=ultima.pk).update(stato="ASSEGNATO")
                riepilogo["assegnazione_riaperta"] = ultima.pk

        for qual in DipendenteQualifica.objects.filter(record_formazione_id=record.pk):
            # La prova precedente può stare su un altro corso che rilascia o rinnova la stessa
            # abilitazione (base ↔ aggiornamento): prima si cercava solo nello stesso corso e
            # annullando un aggiornamento la qualifica restava con le date del record annullato.
            from django.db.models import Q

            from .corsi_famiglia import membri
            famiglia = set(next(iter(membri([record.corso_id]).values()))) if record.corso_id else set()
            precedente = (
                TrainingEmployeeRecord.objects
                .filter(Q(corso_id__in=famiglia) | Q(corso__qualifica_id=qual.tipo_id),
                        legacy_anagrafica_id=record.legacy_anagrafica_id, idoneo=True,
                        data_completamento__lte=timezone.localdate())
                .exclude(pk=record.pk)
                .order_by("-data_completamento", "-id").first()
            )
            if precedente is not None:
                qual.record_formazione = precedente
                qual.data_conseguimento = precedente.data_completamento
                qual.data_scadenza = precedente.data_scadenza
                qual.save(update_fields=["record_formazione", "data_conseguimento", "data_scadenza"])
                riepilogo["qualifica"] = f"«{qual.tipo}» riallineata al completamento del {precedente.data_completamento:%d/%m/%Y}"
            else:
                qual.record_formazione = None
                campi = ["record_formazione"]
                if hasattr(qual, "verificata"):
                    qual.verificata = False
                    campi.append("verificata")
                qual.save(update_fields=campi)
                riepilogo["qualifica"] = f"«{qual.tipo}» senza altra prova formativa: da verificare"

    try:
        from .training_deadline_service import refresh_deadlines
        refresh_deadlines(legacy_id=record.legacy_anagrafica_id, corso_id=record.corso_id)
    except Exception:
        logger.exception("Ricalcolo scadenze dopo annullamento del record %s fallito", record.pk)
    return riepilogo


# ── Controlli di integrità ──────────────────────────────────────────────────

@dataclass
class Controllo:
    codice: str
    titolo: str
    riferimento: str
    spiegazione: str
    n: int = 0
    esempi: list = field(default_factory=list)
    correggibile: bool = False
    gravita: str = "media"   # alta | media | bassa
    # Esempi da aprire: [(id sessione, codice)] per i controlli su edizioni o iscrizioni.
    sessioni: list = field(default_factory=list)


def _esempi(qs, n: int = 10) -> list:
    return list(qs.order_by().values_list("pk", flat=True)[:n])


def _sessioni_di(qs, n: int = 10) -> list:
    """[(id, codice)] delle edizioni: ``qs`` di sessioni."""
    return [(pk, cod) for pk, cod in qs.order_by().values_list("pk", "codice_sessione").distinct()[:n]]


def _sessioni_da_iscrizioni(qs, n: int = 10) -> list:
    """[(id, codice)] delle edizioni a cui appartengono le iscrizioni di ``qs``, senza doppioni."""
    out, visti = [], set()
    for pk, cod in qs.order_by().values_list("sessione_id", "sessione__codice_sessione")[:n * 5]:
        if pk not in visti:
            visti.add(pk)
            out.append((pk, cod))
        if len(out) >= n:
            break
    return out


def _sessione(c: Controllo, qs, *, iscrizioni: bool = False) -> Controllo:
    c.sessioni = _sessioni_da_iscrizioni(qs) if iscrizioni else _sessioni_di(qs)
    return c


def controlli_integrita(oggi: date | None = None) -> list[Controllo]:
    """Controlli in sola lettura. Ogni voce dice cosa non torna, il riferimento
    SGI e se il comando sa correggerla da solo (``--correggi``)."""
    from ..models_formazione import (
        TrainingEmployeeRecord, TrainingEnrollment, TrainingLesson, TrainingLessonAttendance,
        TrainingRequirementRule, TrainingSession, aggiungi_mesi,
    )

    oggi = oggi or timezone.localdate()
    out: list[Controllo] = []

    qs = TrainingSession.objects.filter(data_fine__lt=F("data_inizio"))
    out.append(_sessione(Controllo("sessione_date_invertite", "Edizioni con fine prima dell'inizio", "MT CN 06 §9.2",
                         "La data di fine precede quella di inizio.", qs.count(), _esempi(qs), True, "alta"), qs))

    qs = TrainingLesson.objects.filter(Q(data__lt=F("sessione__data_inizio")) | Q(data__gt=F("sessione__data_fine")))
    out.append(Controllo("lezioni_fuori_intervallo", "Giornate fuori dalle date dell'edizione", "MT CN 06 §9.2",
                         "La giornata cade prima dell'inizio o dopo la fine dell'edizione.",
                         qs.count(), _esempi(qs), True, "media"))

    qs = TrainingLesson.objects.filter(ora_fine__lte=F("ora_inizio"))
    out.append(Controllo("lezioni_durata_nulla", "Giornate senza durata (ora fine ≤ ora inizio)", "MT CN 06 §9.2",
                         "Spesso import storici con orario 09:00–09:00: la giornata vale 0 ore e la "
                         "percentuale di presenza perde significato. Va corretto l'orario a mano.",
                         qs.count(), _esempi(qs), False, "media"))

    iscritti = set(TrainingEnrollment.objects.values_list("sessione_id", "legacy_anagrafica_id"))
    non_iscritti = [pk for pk, sid, lid in TrainingLessonAttendance.objects
                    .values_list("pk", "lezione__sessione_id", "legacy_anagrafica_id")
                    if (sid, lid) not in iscritti]
    out.append(Controllo("presenze_non_iscritti", "Presenze di persone non iscritte", "MT CN 06 §9.2",
                         "Una presenza senza iscrizione non entra nel calcolo della frequenza.",
                         len(non_iscritti), non_iscritti[:10], False, "media"))

    qs = TrainingLessonAttendance.objects.filter(stato_presenza__startswith="ASSENTE", ore_effettive__gt=0)
    out.append(Controllo("assenti_con_ore", "Assenze con ore registrate", "MT CN 08 §7.3",
                         "Assente con ore effettive maggiori di zero: le ore vengono azzerate.",
                         qs.count(), _esempi(qs), True, "bassa"))

    oltre = [p.pk for p in TrainingLessonAttendance.objects.filter(ore_effettive__isnull=False)
             .select_related("lezione").only("ore_effettive", "lezione__ora_inizio", "lezione__ora_fine",
                                             "lezione__pausa_minuti")
             if p.lezione.durata_ore > 0 and float(p.ore_effettive) > p.lezione.durata_ore + 0.01]
    out.append(Controllo("presenze_oltre_durata", "Presenze con più ore della giornata", "MT CN 08 §7.3",
                         "Ore effettive superiori alla durata formativa della giornata: vengono "
                         "riportate alla durata della giornata.", len(oltre), oltre[:10], True, "media"))

    qs = TrainingEnrollment.objects.filter(stato="COMPLETATO", record_completamento__isnull=True)
    out.append(_sessione(Controllo("completati_senza_record", "Iscrizioni «Completato» senza completamento a libretto",
                         "MT CN 06 §9.2", "Lo stato dice completato ma nessun record è a libretto: "
                         "riaprire l'iscrizione e chiuderla di nuovo.", qs.count(), _esempi(qs), False, "alta"),
                         qs, iscrizioni=True))

    qs = (TrainingEnrollment.objects.filter(verifica_superata=True, record_completamento__isnull=True)
          .exclude(stato__in=("COMPLETATO", "RITIRATO", "NON_IDONEO")).exclude(sessione__stato="ANNULLATA"))
    out.append(_sessione(Controllo("test_superato_non_a_libretto", "Test superato ma corso non a libretto",
                         "MT CN 06 §9.2", "La verifica è superata ma l'iscrizione non è completata: manca la "
                         "presenza, una regola del corso blocca o l'edizione non è stata chiusa.",
                         qs.count(), _esempi(qs), False, "media"), qs, iscrizioni=True))

    doppi = (TrainingEmployeeRecord.objects.values("corso_id", "legacy_anagrafica_id", "data_completamento")
             .order_by().annotate(n=Count("id")).filter(n__gt=1))
    out.append(Controllo("record_doppi", "Completamenti doppi (persona, corso, data)", "MT CN 08 §7.3",
                         "Due completamenti uguali: si sistemano con «manage.py pulisci_scadenze_hr --doppioni», "
                         "che tiene il più collegato e lascia a mano i casi dubbi.",
                         doppi.count(), [], False, "media"))

    from .formazione_completamento import alla_fine_edizione_in_corso

    futuri = TrainingEmployeeRecord.objects.filter(data_completamento__gt=oggi).select_related("sessione")
    qs = TrainingEmployeeRecord.objects.filter(
        pk__in=[r.pk for r in futuri if not alla_fine_edizione_in_corso(r, oggi)])
    out.append(Controllo("record_futuri", "Completamenti con data futura", "MT CN 06 §9.2",
                         "Un completamento non può essere avvenuto dopo oggi: correggere la data o annullarlo. "
                         "Non conta quelli datati alla fine di un'edizione lunga già iniziata (es. 31/12 "
                         "di un corso annuale): sono in «Date da correggere», dove si confermano.",
                         qs.count(), _esempi(qs), False, "alta"))

    qs = TrainingEmployeeRecord.objects.filter(sessione__isnull=False, data_completamento__lt=F("sessione__data_inizio"))
    out.append(Controllo("record_prima_edizione", "Completamenti datati prima dell'inizio dell'edizione",
                         "MT CN 06 §9.2", "La data di completamento precede l'inizio dell'edizione.",
                         qs.count(), _esempi(qs), False, "media"))

    incoerenti = []
    for r in TrainingEmployeeRecord.objects.only("data_completamento", "data_scadenza", "validity_months_snapshot"):
        m = r.validity_months_snapshot
        if m is None:
            continue
        attesa = aggiungi_mesi(r.data_completamento, m) if m else None
        if attesa != r.data_scadenza:
            incoerenti.append(r.pk)
    out.append(Controllo("scadenze_incoerenti", "Scadenze diverse da completamento + validità", "MT CN 06 §9.2",
                         "La scadenza scritta non corrisponde alla validità del corso al momento del "
                         "completamento. Può essere voluta (attestato esterno): verificare prima di correggere.",
                         len(incoerenti), incoerenti[:10], False, "media"))

    # Presso ente esterno l'evidenza è l'attestato dell'ente; online in diretta e slide + test
    # non hanno un registro firme d'aula.
    qs = (TrainingSession.objects.filter(stato="COMPLETATA").exclude(modalita__in=("ESTERNO", "REMOTO", "ONLINE"))
          .annotate(np=Count("lezioni__presenze")).filter(np=0))
    out.append(_sessione(Controllo("completate_senza_presenze", "Edizioni completate senza presenze", "MT CN 06 §9.2",
                         "Nessuna presenza registrata: il registro firme è l'evidenza della partecipazione "
                         "(escluse le edizioni presso ente esterno e online).",
                         qs.count(), _esempi(qs), False, "media"), qs))

    qs = TrainingSession.objects.filter(stato="COMPLETATA", iscrizioni__stato__in=("ISCRITTO", "IN_CORSO")).distinct()
    out.append(_sessione(Controllo("completate_iscrizioni_aperte", "Edizioni completate con iscrizioni ancora aperte",
                         "MT CN 06 §9.2", "L'edizione è chiusa ma qualcuno è ancora «Iscritto» o «In corso»: "
                         "dagli un esito da «Rivedi gli esiti».", qs.count(), _esempi(qs), False, "media"), qs))

    qs = TrainingSession.objects.filter(docente__isnull=True, docente_ente__isnull=True, docente_nome="")
    qs = qs.exclude(lezioni__docente__isnull=False).exclude(lezioni__docente_ente__isnull=False)
    out.append(_sessione(Controllo("edizioni_senza_docente", "Edizioni senza docente o tutor", "MT CN 06 §9.2",
                         "La registrazione deve riportare il docente o tutor.",
                         qs.distinct().count(), _esempi(qs.distinct()), False, "media"), qs.distinct()))

    # Stessa definizione dell'elenco «Da chiudere» delle Sessioni (formazione_aula.da_chiudere).
    from .formazione_aula import da_chiudere, q_da_approvare
    qs = da_chiudere(oggi)
    out.append(_sessione(Controllo("pianificate_passate", "Edizioni finite e non chiuse", "MT CN 06 §9.1",
                         "L'edizione è finita (le online: lezione scaduta) ma risulta ancora pianificata o in "
                         "corso: sono le stesse dell'elenco «Da chiudere» delle Sessioni.",
                         qs.count(), _esempi(qs), False, "bassa"), qs))

    qs = da_chiudere(oggi).filter(modalita="ONLINE")
    out.append(_sessione(Controllo("online_scadute_aperte", "Edizioni online scadute ancora aperte", "MT CN 06 §9.2",
                         "La lezione online è scaduta: «Chiudi l'edizione» registra chi ha superato il test e "
                         "chiude la sessione.", qs.count(), _esempi(qs), False, "bassa"), qs))

    qs = TrainingSession.objects.filter(q_da_approvare())
    out.append(_sessione(Controllo("completate_non_approvate", "Edizioni completate da approvare (MOD.040)", "MT CN 06 §9.3",
                         "MSM o MSO approvano il registro con una verifica formale.",
                         qs.count(), _esempi(qs), False, "bassa"), qs))

    from .formazione_aula import q_verifiche_nc_dovute
    qs = TrainingSession.objects.filter(q_verifiche_nc_dovute(oggi))
    out.append(_sessione(Controllo("verifiche_nc_dovute", "Verifiche «assenza NC a 6 mesi» dovute", "MOD.040",
                         "Sono passati 6 mesi dalla fine dell'edizione: registrare l'esito della verifica.",
                         qs.count(), _esempi(qs), False, "bassa"), qs))

    qs = TrainingRequirementRule.objects.filter(override_frequenza_mesi__isnull=False, is_active=True)
    out.append(Controllo("override_frequenza", "Regole con «frequenza diversa dal corso»", "—",
                         "Il campo non è applicato al calcolo delle scadenze (vale la validità del corso): "
                         "spostare la frequenza sul corso o creare un corso dedicato.",
                         qs.count(), _esempi(qs), False, "bassa"))
    return out


def correggi(oggi: date | None = None) -> dict[str, int]:
    """Correzioni deterministiche, senza margine di interpretazione:

    - edizione con date invertite → si scambiano;
    - giornata fuori intervallo → l'intervallo dell'edizione si allarga a coprirla;
    - assente con ore → ore azzerate;
    - ore oltre la durata della giornata → riportate alla durata;
    - poi ricalcolo di ore e percentuale delle iscrizioni toccate.
    Tutto il resto richiede una persona e resta nel report."""
    from ..models_formazione import TrainingEnrollment, TrainingLesson, TrainingLessonAttendance, TrainingSession
    from ..views import _ricalcola_presenza_enrollment
    from decimal import Decimal

    fatti = {"sessione_date_invertite": 0, "lezioni_fuori_intervallo": 0,
             "assenti_con_ore": 0, "presenze_oltre_durata": 0, "iscrizioni_ricalcolate": 0}
    da_ricalcolare: set[tuple[int, int]] = set()
    with transaction.atomic():
        for s in TrainingSession.objects.filter(data_fine__lt=F("data_inizio")):
            s.data_inizio, s.data_fine = s.data_fine, s.data_inizio
            s.save(update_fields=["data_inizio", "data_fine"])
            fatti["sessione_date_invertite"] += 1
        # Per edizione, non per giornata: con più giornate fuori intervallo ogni
        # riga caricherebbe la propria copia dell'edizione e l'ultimo salvataggio
        # cancellerebbe l'allargamento fatto dai precedenti.
        fuori = (TrainingLesson.objects
                 .filter(Q(data__lt=F("sessione__data_inizio")) | Q(data__gt=F("sessione__data_fine")))
                 .values_list("sessione_id", "data"))
        estremi: dict[int, list] = {}
        for sid, giorno in fuori:
            e = estremi.setdefault(sid, [giorno, giorno])
            e[0], e[1] = min(e[0], giorno), max(e[1], giorno)
            fatti["lezioni_fuori_intervallo"] += 1
        for s in TrainingSession.objects.filter(pk__in=estremi):
            primo, ultimo = estremi[s.pk]
            s.data_inizio = min(s.data_inizio, primo)
            s.data_fine = max(s.data_fine, ultimo)
            s.save(update_fields=["data_inizio", "data_fine"])
        for p in TrainingLessonAttendance.objects.filter(stato_presenza__startswith="ASSENTE", ore_effettive__gt=0) \
                .select_related("lezione"):
            p.ore_effettive = None
            p.save(update_fields=["ore_effettive"])
            da_ricalcolare.add((p.lezione.sessione_id, p.legacy_anagrafica_id))
            fatti["assenti_con_ore"] += 1
        for p in TrainingLessonAttendance.objects.filter(ore_effettive__isnull=False).select_related("lezione"):
            durata = p.lezione.durata_ore
            if durata > 0 and float(p.ore_effettive) > durata + 0.01:
                p.ore_effettive = Decimal(str(durata))
                p.save(update_fields=["ore_effettive"])
                da_ricalcolare.add((p.lezione.sessione_id, p.legacy_anagrafica_id))
                fatti["presenze_oltre_durata"] += 1
        for sid, lid in da_ricalcolare:
            enr = TrainingEnrollment.objects.filter(sessione_id=sid, legacy_anagrafica_id=lid).first()
            if enr is not None:
                _ricalcola_presenza_enrollment(enr)
                fatti["iscrizioni_ricalcolate"] += 1
    return fatti



# ── Date da correggere: nel futuro o alla fine di un'edizione lunga ─────────────
# Analisi 26/11/2026: 40 futuri da import. Analisi 10/12/2026: 23 futuri e 198 al 31/12 delle
# edizioni annuali (formazione NC): la data reale è l'ultima presenza della persona.

TIPO_FOTO_DATE = "DATE_REALI_COMPLETAMENTI"

MOTIVO_FUTURO = "nel futuro"
MOTIVO_FINE_LUNGA = "alla fine di un'edizione lunga"


def _perche_data_sbagliata(r, oggi) -> str:
    from .formazione_completamento import alla_fine_edizione_in_corso, edizione_lunga

    if r.data_completamento > oggi and not alla_fine_edizione_in_corso(r, oggi):
        return MOTIVO_FUTURO
    s = r.sessione
    if s is not None and edizione_lunga(s) and r.data_completamento == s.data_fine:
        return MOTIVO_FINE_LUNGA
    return ""


def proposta_data_reale(r, *, oggi=None) -> tuple:
    """``(data proposta, motivo per cui non si tocca)``. Regola unica per l'elenco, la prova a
    secco e l'esecuzione: la data è :func:`formazione_completamento.data_reale_edizione`; non si
    tocca un completamento con l'attestato già emesso (il protocollo firma la data) o in
    un'edizione approvata, né uno di cui non si conosce la data reale."""
    from .formazione_completamento import data_reale_edizione

    oggi = oggi or timezone.localdate()
    s = r.sessione
    if s is None:
        return None, "nessuna edizione: annullare con motivo o correggere a mano"
    if s.data_inizio and s.data_inizio > oggi:
        return None, "edizione ancora da fare: annullare con motivo"
    nuova = data_reale_edizione(s, r.legacy_anagrafica_id, oggi=oggi)
    if nuova is None:
        return None, "nessuna presenza nel registro: data da decidere a mano"
    if nuova == r.data_completamento:
        return None, "già alla data reale"
    if r.numero_protocollo:
        return nuova, f"attestato già emesso ({r.numero_protocollo}): correggere a mano"
    if s.is_approvata:
        return nuova, "edizione approvata: " + motivo_blocco_edizione(s)
    return nuova, ""


def record_date_da_correggere(oggi: date | None = None) -> list:
    """Completamenti con una data che non è quella reale: nel futuro, o alla fine di un'edizione
    lunga (es. 31/12 della formazione NC annuale). Ognuno con ``perche``, ``data_proposta`` e
    ``blocco`` (vuoto = si corregge con «Porta alla data reale»). ``confermabile`` = la data di
    fine corso si può tenere con «Va bene così» (:func:`conferma_date_fine`); quelle già
    confermate non tornano nell'elenco."""
    from ..models_formazione import TrainingEmployeeRecord

    oggi = oggi or timezone.localdate()
    qs = (TrainingEmployeeRecord.objects
          .filter(Q(data_completamento__gt=oggi)
                  | Q(sessione__isnull=False, data_completamento=F("sessione__data_fine")))
          .select_related("corso", "sessione").order_by("data_completamento", "pk"))
    out = []
    for r in qs:
        r.perche = _perche_data_sbagliata(r, oggi)
        if not r.perche:
            continue
        if r.perche == MOTIVO_FINE_LUNGA and r.data_fine_ok_il:
            continue
        r.data_proposta, r.blocco = proposta_data_reale(r, oggi=oggi)
        if r.blocco == "già alla data reale":
            continue
        r.confermabile = r.perche == MOTIVO_FINE_LUNGA and bool(r.blocco)
        r.edizione_futura = bool(r.sessione is not None and r.sessione.data_inizio and r.sessione.data_inizio > oggi)
        out.append(r)
    return out


def conferma_date_fine(ids, user, nota: str = "", oggi: date | None = None) -> dict:
    """«Va bene così» su «Date da correggere»: la data alla fine dell'edizione resta, perché una data
    reale non si conosce (nessuna presenza a registro) o è firmata da un attestato o da un'edizione
    approvata. Il completamento non torna più nel controllo; la data non cambia.

    Non si confermano le date nel futuro né quelle che «Porta alla data reale» sa correggere."""
    from ..models_formazione import TrainingEmployeeRecord

    ids = {int(x) for x in ids}
    adesso, giorno, chi = timezone.now(), timezone.localdate(), nome_utente(user)
    esito = {"confermati": 0, "persone": 0, "saltati": []}
    persone = set()
    for r in record_date_da_correggere(oggi):
        if r.pk not in ids:
            continue
        if r.perche != MOTIVO_FINE_LUNGA:
            esito["saltati"].append((r.pk, "data nel futuro: non si conferma, si corregge o si annulla"))
            continue
        if not r.blocco:
            esito["saltati"].append((r.pk, "la data reale si conosce: usa «Porta alla data reale»"))
            continue
        riga = (f"Data di fine corso confermata da {chi} il {giorno:%d-%m-%Y}" + (f": {nota}" if nota else "") + ".")
        TrainingEmployeeRecord.objects.filter(pk=r.pk).update(
            data_fine_ok_il=adesso, data_fine_ok_da=chi[:200], note=((r.note + "\n") if r.note else "") + riga)
        esito["confermati"] += 1
        persone.add(r.legacy_anagrafica_id)
    esito["persone"] = len(persone)
    return esito


def record_futuri(oggi: date | None = None) -> list:
    """Solo i completamenti nel futuro (vedi :func:`record_date_da_correggere`)."""
    return [r for r in record_date_da_correggere(oggi) if r.perche == MOTIVO_FUTURO]


def _scrivi_data_reale(record, nuova, user, oggi) -> None:
    from ..models_formazione import TrainingDeadline, TrainingEmployeeRecord, aggiungi_mesi

    mesi = record.validity_months_snapshot
    campi = {"data_completamento": nuova}
    if mesi:
        campi["data_scadenza"] = aggiungi_mesi(nuova, mesi)
    perche = "era nel futuro" if record.data_completamento > oggi else "era la fine dell'edizione"
    nota = (f"Data corretta dal {record.data_completamento:%d-%m-%Y} al {nuova:%d-%m-%Y} ({perche}; "
            f"ultima presenza) da {nome_utente(user)} il {oggi:%d-%m-%Y}.")
    campi["note"] = ((record.note + "\n") if record.note else "") + nota
    TrainingEmployeeRecord.objects.filter(pk=record.pk).update(**campi)
    TrainingDeadline.objects.filter(corso_id=record.corso_id, legacy_anagrafica_id=record.legacy_anagrafica_id
                                    ).update(needs_refresh=True)
    from .formazione_qualifiche import riallinea_da_record
    riallinea_da_record([record.pk])


def porta_alle_date_reali(records, user, *, commit: bool) -> dict:
    """Prova a secco (``commit=False``) ed esecuzione con lo stesso codice. Prima di scrivere salva
    una foto ripristinabile delle righe toccate (``TIPO_FOTO_DATE``, un giro per lancio)."""
    oggi = timezone.localdate()
    da_fare, saltati = [], []
    for r in records:
        if not _perche_data_sbagliata(r, oggi):
            saltati.append((r, "la data non è nel futuro né alla fine di un'edizione lunga"))
            continue
        nuova, blocco = proposta_data_reale(r, oggi=oggi)
        if blocco or nuova is None:
            saltati.append((r, blocco))
        else:
            da_fare.append((r, nuova))
    esito = {"da_correggere": len(da_fare), "corretti": 0, "saltati": [(r.pk, m) for r, m in saltati],
             "persone": len({r.legacy_anagrafica_id for r, _ in da_fare}), "foto": None}
    if not commit or not da_fare:
        return esito
    from . import formazione_foto as ff

    with transaction.atomic():
        foto = ff.crea_foto(TIPO_FOTO_DATE, [r for r, _ in da_fare], user=user, giro=ff.nuovo_giro(),
                            etichetta=f"Date all'ultima presenza: {len(da_fare)} completamenti",
                            persone=[r.legacy_anagrafica_id for r, _ in da_fare])
        for r, nuova in da_fare:
            _scrivi_data_reale(r, nuova, user, oggi)
    esito["corretti"], esito["foto"] = len(da_fare), foto.pk
    from .training_deadline_service import refresh_deadlines

    for lid, cid in sorted({(r.legacy_anagrafica_id, r.corso_id) for r, _ in da_fare}):
        try:
            refresh_deadlines(legacy_id=lid, corso_id=cid)
        except Exception:  # noqa: BLE001
            logger.exception("Ricalcolo scadenze dopo la correzione della data non riuscito (%s, %s)", lid, cid)
    return esito


def porta_alla_data_reale(record, user) -> bool:
    """Un solo completamento (vedi :func:`porta_alle_date_reali`). False se non si tocca; un'edizione
    approvata alza :class:`EdizioneChiusa`."""
    nuova, blocco = proposta_data_reale(record)
    if nuova is not None and blocco.startswith("edizione approvata") and record.sessione is not None:
        raise EdizioneChiusa(motivo_blocco_edizione(record.sessione))
    return bool(porta_alle_date_reali([record], user, commit=True)["corretti"])


# ── Completamenti prima dell'assunzione ──────────────────────────────────────

#: Sotto questa età un corso in azienda non può essere della persona: è registrato sulla
#: persona sbagliata oppure ha la data sbagliata.
ETA_MINIMA_CORSO = 15

#: Perché un completamento risulta «prima dell'assunzione», dalla causa più certa alla meno.
#: chiave → (titolo, spiegazione, cosa fare). Una sola causa per persona: la prima che vale.
CAUSE_PRIMA_ASSUNZIONE = {
    "eta": (
        "Persona o data sbagliata",
        f"Almeno un corso ha una data in cui la persona aveva meno di {ETA_MINIMA_CORSO} anni: non può "
        "essere suo. È stato registrato sulla persona sbagliata (omonimo, numero di anagrafica scambiato "
        "in un'importazione) oppure la data del corso è sbagliata.",
        "Confronta con l'attestato o con l'estrazione del vecchio gestionale; poi «Annulla con motivo» "
        "le righe che non sono sue.",
    ),
    "senza_prima": (
        "Manca la prima assunzione",
        "Nella scheda c'è solo l'assunzione corrente (rinnovo, trasformazione o riassunzione) e lo storico "
        "contratti non ha niente di più vecchio: il confronto usa quella data, che non è il vero ingresso "
        "in azienda. È la causa più frequente: i corsi sono giusti, manca un dato dell'anagrafica.",
        "Apri la scheda della persona e compila «Prima assunzione» (o carica il contratto più vecchio "
        "nello storico): le righe spariscono da sole da questo controllo.",
    ),
    "interne": (
        "Edizioni interne prima dell'ingresso",
        "La prima assunzione c'è, ma la persona risulta in edizioni fatte in azienda prima di quella data. "
        "O in azienda c'era già (somministrazione, stage, altra società del gruppo non registrati nello "
        "storico contratti), o la data di assunzione è sbagliata, o il corso è finito sulla persona sbagliata.",
        "Le righe «HR TOOLS conferma» sono corsi veri: correggi la data di ingresso nella scheda oppure "
        "«Va bene così». Si annullano solo quelle che HR TOOLS non ha, se la persona non poteva esserci.",
    ),
    "altrove": (
        "Formazione fatta prima, altrove",
        "Corsi senza un'edizione interna, con data precedente all'ingresso: di solito attestati portati da "
        "un lavoro precedente (formazione sicurezza, carrelli, primo soccorso).",
        "Se l'attestato è valido «Va bene così»: le righe non tornano più in questo controllo.",
    ),
}


def ingressi(ids=None) -> dict[int, dict]:
    """``legacy_anagrafica_id`` → da quando la persona è in azienda e da dove lo sappiamo.

    ``data`` è la più vecchia tra prima assunzione, assunzione corrente e primo contratto dello
    storico contratti (somministrazione, stage e tempi determinati precedenti compresi).
    ``certa`` è falso quando manca la prima assunzione e lo storico contratti non ha niente di più
    vecchio dell'assunzione corrente: in quel caso ``data`` è solo «non dopo il», non il vero ingresso.
    """
    from django.db.models import Min

    from ..models import DipendenteAnagraficaAziendale, DipendenteAnagraficaCivile, StoricoContratto

    qs = DipendenteAnagraficaAziendale.objects.exclude(legacy_anagrafica_id__isnull=True)
    contratti = StoricoContratto.objects.all()
    if ids is not None:
        ids = [int(x) for x in ids]
        qs = qs.filter(legacy_anagrafica_id__in=ids)
    righe = list(qs.values_list("legacy_anagrafica_id", "data_prima_assunzione", "data_assunzione_ultima"))
    voluti = {int(r[0]) for r in righe}

    # Primo contratto per persona: per numero di anagrafica e, dove manca, per codice fiscale.
    primo_contratto: dict[int, date] = {}
    per_lid = contratti.filter(legacy_anagrafica_id__isnull=False)
    if ids is not None:
        per_lid = per_lid.filter(legacy_anagrafica_id__in=ids)
    for riga in per_lid.values("legacy_anagrafica_id").annotate(primo=Min("data_inizio")).order_by():
        primo_contratto[int(riga["legacy_anagrafica_id"])] = riga["primo"]
    per_cf = {r["tax_code"].strip().upper(): r["primo"]
              for r in (contratti.filter(legacy_anagrafica_id__isnull=True).exclude(tax_code="")
                        .values("tax_code").annotate(primo=Min("data_inizio")).order_by())}
    if per_cf:
        civili = DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="")
        if ids is not None:
            civili = civili.filter(legacy_anagrafica_id__in=ids)
        for lid, cf in civili.values_list("legacy_anagrafica_id", "codice_fiscale"):
            d = per_cf.get((cf or "").strip().upper())
            if d and int(lid) in voluti:
                primo_contratto[int(lid)] = min(d, primo_contratto.get(int(lid), d))

    out: dict[int, dict] = {}
    for lid, prima, ultima in righe:
        lid = int(lid)
        contratto = primo_contratto.get(lid)
        note = [x for x in (prima, ultima, contratto) if x]
        if not note:
            continue
        d = min(note)
        if prima and d == prima:
            fonte = "prima assunzione"
        elif contratto and d == contratto:
            fonte = "primo contratto dello storico"
        else:
            fonte = "assunzione corrente"
        certa = bool(prima) or bool(contratto and ultima and contratto < ultima)
        out[lid] = {"data": d, "prima": prima, "ultima": ultima, "contratto": contratto,
                    "fonte": fonte, "certa": certa}
    return out


def date_ingresso(ids=None) -> dict[int, date]:
    """``legacy_anagrafica_id`` → primo ingresso in azienda noto (vedi :func:`ingressi`)."""
    return {lid: dati["data"] for lid, dati in ingressi(ids).items()}


def _eta_al(nascita: date, giorno: date) -> int:
    return giorno.year - nascita.year - ((giorno.month, giorno.day) < (nascita.month, nascita.day))


#: Prima dell'ingresso o dopo la cessazione, ma HR TOOLS ha la persona in quel corso: il corso è vero,
#: è la data nella scheda a essere incompleta. Non si annulla.
BLOCCO_HR_FUORI = ("HR TOOLS ha la persona in questo corso: il corso resta, va corretta la data di ingresso "
                   "o di cessazione nella scheda")


def confermato_da_hr(r, presenti) -> bool:
    """HR TOOLS ha la persona in questo corso (codice dell'edizione, o del corso se non c'è edizione)?
    ``presenti`` viene da :func:`hr_presenti`; senza un confronto caricato non si sa: ``False``."""
    if not presenti:
        return False
    codice = (codice_edizione_hr(r.sessione.codice_sessione) if r.sessione_id
              else (r.course_code_snapshot or "").strip())
    return bool(codice) and (r.legacy_anagrafica_id, codice) in presenti


def record_prima_assunzione(presenti=None) -> list[dict]:
    """Completamenti validi con la data prima dell'ingresso in azienda, raggruppati per persona
    (le persone con più righe in cima). Esclusi quelli già confermati «va bene così».

    Ogni riga porta ``in_hr``: HR TOOLS ha la persona in quel corso (dall'ultimo «Confronto HR TOOLS»,
    o da ``presenti``); il gruppo porta ``n_hr``. Quelle righe non si annullano.

    Ogni persona porta ``causa`` (chiave di :data:`CAUSE_PRIMA_ASSUNZIONE`) con titolo, spiegazione
    e cosa fare, e ``ingresso_fonte`` (da quale dato viene la data di ingresso usata).
    """
    from ..models import DipendenteAnagraficaCivile
    from ..models_formazione import TrainingEmployeeRecord

    ingresso = ingressi()
    if not ingresso:
        return []
    if presenti is None:
        presenti = hr_presenti()[0]
    persone: dict[int, dict] = {}
    for r in (TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id__in=list(ingresso),
                                                    prima_assunzione_ok_il__isnull=True)
              .select_related("corso", "sessione").order_by("data_completamento", "pk")):
        dati = ingresso[r.legacy_anagrafica_id]
        d = dati["data"]
        if not r.data_completamento or r.data_completamento >= d:
            continue
        r.giorni_prima = gg = (d - r.data_completamento).days
        r.prima_testo = (f"{gg // 365} ann{'o' if gg // 365 == 1 else 'i'}" if gg >= 365 else
                         f"{gg // 30} mes{'e' if gg // 30 == 1 else 'i'}" if gg >= 60 else
                         f"{gg} giorn{'o' if gg == 1 else 'i'}")
        g = persone.setdefault(r.legacy_anagrafica_id, {
            "legacy_id": r.legacy_anagrafica_id, "ingresso": d, "ingresso_fonte": dati["fonte"],
            "ingresso_certo": dati["certa"], "righe": [], "con_edizione": 0, "n_hr": 0})
        g["righe"].append(r)
        r.in_hr = confermato_da_hr(r, presenti)
        g["n_hr"] += r.in_hr
        if r.sessione_id:
            g["con_edizione"] += 1
    nascite = dict(DipendenteAnagraficaCivile.objects.filter(legacy_anagrafica_id__in=list(persone),
                                                             data_nascita__isnull=False)
                   .values_list("legacy_anagrafica_id", "data_nascita"))
    out = sorted(persone.values(), key=lambda g: (-len(g["righe"]), g["legacy_id"]))
    for g in out:
        g["n"] = len(g["righe"])
        g["prima_data"] = g["righe"][0].data_completamento
        nascita = nascite.get(g["legacy_id"])
        g["eta_minima"] = None
        if nascita:
            for r in g["righe"]:
                r.eta = _eta_al(nascita, r.data_completamento)
                r.troppo_giovane = r.eta < ETA_MINIMA_CORSO
            g["eta_minima"] = min(r.eta for r in g["righe"])
        if g["eta_minima"] is not None and g["eta_minima"] < ETA_MINIMA_CORSO:
            causa = "eta"
        elif not g["ingresso_certo"]:
            causa = "senza_prima"
        elif g["con_edizione"]:
            causa = "interne"
        else:
            causa = "altrove"
        g["causa"] = causa
        g["causa_titolo"], g["causa_testo"], g["causa_cosa_fare"] = CAUSE_PRIMA_ASSUNZIONE[causa]
        # Compatibilità con chi leggeva il vecchio indicatore.
        g["sospetta_assunzione"] = causa in ("senza_prima", "interne")
    return out


def cause_prima_assunzione(gruppi: list[dict]) -> list[dict]:
    """Riepilogo «perché succede»: per ogni causa presente, persone e completamenti (stesso ordine
    di :data:`CAUSE_PRIMA_ASSUNZIONE`). La somma delle persone è il totale del controllo."""
    out = []
    for chiave, (titolo, testo, cosa_fare) in CAUSE_PRIMA_ASSUNZIONE.items():
        suoi = [g for g in gruppi if g.get("causa") == chiave]
        if suoi:
            out.append({"chiave": chiave, "titolo": titolo, "testo": testo, "cosa_fare": cosa_fare,
                        "persone": len(suoi), "righe": sum(g["n"] for g in suoi)})
    return out


def conferma_prima_assunzione(ids, user, nota: str = "") -> int:
    """Segna i completamenti come «va bene così»: non tornano più nel controllo."""
    from ..models_formazione import TrainingEmployeeRecord

    oggi = timezone.localdate()
    chi = nome_utente(user)
    n = 0
    for r in TrainingEmployeeRecord.objects.filter(pk__in=list(ids), prima_assunzione_ok_il__isnull=True):
        riga = (f"Data prima dell'assunzione confermata da {chi} il {oggi:%d-%m-%Y}"
                + (f": {nota}" if nota else "") + ".")
        TrainingEmployeeRecord.objects.filter(pk=r.pk).update(
            prima_assunzione_ok_il=timezone.now(), prima_assunzione_ok_da=chi[:200],
            note=((r.note + "\n") if r.note else "") + riga)
        n += 1
    return n


# ── Completamenti fuori dal periodo di lavoro: dopo la cessazione, annullamento in blocco ────

TIPO_FOTO_FUORI = "COMPLETAMENTI_FUORI_RAPPORTO"


def cessazioni(ids=None) -> dict[int, date]:
    """``legacy_anagrafica_id`` → data di cessazione, solo per chi è già cessato."""
    from ..models import DipendenteAnagraficaAziendale

    qs = DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=False,
                                                      data_cessazione__lte=timezone.localdate())
    if ids is not None:
        qs = qs.filter(legacy_anagrafica_id__in=[int(x) for x in ids])
    return {int(lid): d for lid, d in qs.values_list("legacy_anagrafica_id", "data_cessazione") if lid}


def record_dopo_cessazione(presenti=None) -> list[dict]:
    """Completamenti validi con la data dopo la cessazione della persona, raggruppati per persona
    (le persone con più righe in cima). Esclusi quelli già confermati «va bene così».
    Ogni riga porta ``in_hr`` come in :func:`record_prima_assunzione`."""
    from ..models_formazione import TrainingEmployeeRecord

    fine = cessazioni()
    if not fine:
        return []
    if presenti is None:
        presenti = hr_presenti()[0]
    persone: dict[int, dict] = {}
    for r in (TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id__in=list(fine),
                                                    prima_assunzione_ok_il__isnull=True)
              .select_related("corso", "sessione").order_by("data_completamento", "pk")):
        d = fine[r.legacy_anagrafica_id]
        if not r.data_completamento or r.data_completamento <= d:
            continue
        gg = (r.data_completamento - d).days
        r.dopo_testo = (f"{gg // 365} ann{'o' if gg // 365 == 1 else 'i'}" if gg >= 365 else
                        f"{gg // 30} mes{'e' if gg // 30 == 1 else 'i'}" if gg >= 60 else
                        f"{gg} giorn{'o' if gg == 1 else 'i'}")
        g = persone.setdefault(r.legacy_anagrafica_id, {"legacy_id": r.legacy_anagrafica_id, "cessazione": d,
                                                        "righe": []})
        r.in_hr = confermato_da_hr(r, presenti)
        g["righe"].append(r)
    out = sorted(persone.values(), key=lambda g: (-len(g["righe"]), g["legacy_id"]))
    for g in out:
        g["n"] = len(g["righe"])
    return out


def perche_fuori_rapporto(r, ingresso: dict, fine: dict) -> str:
    """Perché il completamento è fuori dal periodo di lavoro della persona; vuoto se è dentro."""
    lid, d = r.legacy_anagrafica_id, r.data_completamento
    if not d:
        return ""
    if lid in ingresso and d < ingresso[lid]:
        return f"prima dell'ingresso in azienda ({ingresso[lid]:%d/%m/%Y})"
    if lid in fine and d > fine[lid]:
        return f"dopo la cessazione ({fine[lid]:%d/%m/%Y})"
    return ""


def _blocco_annullamento(r) -> str:
    if r.is_annullato:
        return "già annullato"
    if r.numero_protocollo:
        return "attestato già emesso: annullalo dalla scheda del completamento"
    if r.sessione_id and r.sessione.is_approvata:
        return motivo_blocco_edizione(r.sessione)
    return ""


def _righe_per_la_foto(records) -> list:
    """Tutto quello che l'annullamento può toccare: completamenti, iscrizioni, qualifiche che li
    hanno come prova, assegnazioni del corso, e-learning e valutazioni di efficacia da compilare."""
    from ..models import DipendenteQualifica
    from ..models_formazione import (
        TrainingAssignment,
        TrainingEfficacia,
        TrainingElearningEnrollment,
        TrainingEnrollment,
    )

    ids = [r.pk for r in records]
    righe = list(records)
    righe += list(TrainingEnrollment.objects.filter(pk__in=[r.enrollment_id for r in records if r.enrollment_id]))
    righe += list(DipendenteQualifica.objects.filter(record_formazione_id__in=ids))
    righe += list(TrainingElearningEnrollment.objects.filter(record_completamento_id__in=ids))
    righe += list(TrainingEfficacia.objects.filter(record_id__in=ids, valutata_il__isnull=True))
    for lid, cid in sorted({(r.legacy_anagrafica_id, r.corso_id) for r in records if r.corso_id}):
        ultima = (TrainingAssignment.objects.filter(corso_id=cid, legacy_anagrafica_id=lid)
                  .order_by("-ciclo", "-pk").first())
        if ultima is not None:
            righe.append(ultima)
    return righe


def annulla_fuori_rapporto(records, user, motivo: str = "", *, commit: bool, presenti=None) -> dict:
    """Annulla in blocco i completamenti datati prima dell'ingresso in azienda o dopo la cessazione:
    la persona non poteva esserci. Prova a secco (``commit=False``) ed esecuzione con lo stesso
    codice; prima di scrivere salva una foto ripristinabile (``TIPO_FOTO_FUORI``, un giro per lancio).

    L'iscrizione diventa «Ritirato» e l'edizione resta chiusa. Non si toccano: chi è dentro il
    periodo di lavoro, gli attestati già emessi, le edizioni approvate e le righe che HR TOOLS
    conferma (la persona è in quel corso nell'ultimo «Confronto HR TOOLS», o in ``presenti``):
    lì il corso è vero ed è la data nella scheda a essere incompleta."""
    records = list(records)
    lids = {r.legacy_anagrafica_id for r in records}
    ingresso, fine = date_ingresso(lids), cessazioni(lids)
    if presenti is None:
        presenti = hr_presenti()[0]
    da_fare, saltati = [], []
    for r in records:
        blocco = _blocco_annullamento(r)
        perche = perche_fuori_rapporto(r, ingresso, fine)
        if not blocco and not perche:
            blocco = "la data è dentro il periodo di lavoro della persona"
        if not blocco and confermato_da_hr(r, presenti):
            blocco = BLOCCO_HR_FUORI
        if blocco:
            saltati.append((r.pk, blocco))
        else:
            da_fare.append((r, perche))
    esito = {"da_annullare": len(da_fare), "annullati": 0, "saltati": saltati, "foto": None,
             "persone": len({r.legacy_anagrafica_id for r, _ in da_fare}),
             "prima": sum(1 for _, m in da_fare if m.startswith("prima")),
             "dopo": sum(1 for _, m in da_fare if m.startswith("dopo"))}
    if not commit or not da_fare:
        return esito
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Indica il motivo dell'annullamento.")
    from . import formazione_foto as ff

    with transaction.atomic():
        soli = [r for r, _ in da_fare]
        foto = ff.crea_foto(TIPO_FOTO_FUORI, _righe_per_la_foto(soli), user=user, giro=ff.nuovo_giro(),
                            etichetta=f"Annullati fuori dal periodo di lavoro: {len(soli)} completamenti",
                            persone=[r.legacy_anagrafica_id for r in soli])
        for r, perche in da_fare:
            annulla_record(r, user, f"{motivo} (data {perche})"[:300], non_era_presente=True)
    esito["annullati"], esito["foto"] = len(da_fare), foto.pk
    return esito


# ── Corsi copiati da un'altra persona (import su una scheda doppia, poi passata a un'altra persona) ──

TIPO_FOTO_COPIE = "COMPLETAMENTI_COPIA_PERSONA"
# Quante copie devono essere fuori dal periodo di lavoro perché la persona entri nell'elenco:
# sotto questa soglia sono normali compagni di corso (misura su produzione del 10/12/2026).
SOGLIA_COPIE_FUORI = 5
BLOCCO_ATTESTATO = "attestato già emesso: si annulla solo con la spunta «Anche con attestato già emesso»"


def codice_edizione_hr(codice_sessione: str) -> str:
    """«26043-20260807» → «26043»: il codice del corso in HR TOOLS."""
    return re.sub(r"-\d{8}(-\d+)?$", "", (codice_sessione or "").strip())


def hr_presenti():
    """``(insieme di (persona, codice corso HR), confronto)`` dall'ultimo «Confronto HR TOOLS» che li
    ha salvati; ``(None, None)`` se non ce n'è uno."""
    from ..models_formazione import HrtoolsConfronto

    for conf in HrtoolsConfronto.objects.order_by("-pk")[:5]:
        righe = (conf.conteggi or {}).get("presenti")
        if righe is None:
            continue
        coppie = set()
        for x in righe:
            lid, _, cod = str(x).partition("|")
            if lid.isdigit():
                coppie.add((int(lid), cod))
        return coppie, conf
    return None, None


def record_copie_altra_persona(presenti=None, confronto=None) -> list[dict]:
    """Completamenti che sono la copia di quelli di un'altra persona, un gruppo per coppia.

    Una riga di X è «copia» di Y quando Y ha lo stesso corso, nella stessa edizione, con la stessa
    data, registrato in un'importazione successiva, e nell'importazione di X Y in quell'edizione non
    c'era. Tra tutte le persone che hanno copie di Y conta solo quella che ne ha di più, e solo se
    almeno ``SOGLIA_COPIE_FUORI`` cadono fuori dal suo periodo di lavoro: così restano fuori i
    compagni di corso. La coppia si riconosce contando anche le copie già annullate: dopo una prima
    passata le righe rimaste (con attestato, o da verificare) restano in elenco invece di sparire
    perché sotto soglia.

    Per le coppie trovate entrano anche le righe di X in un'edizione dove Y non c'è, quando Y ha
    un completamento successivo con lo stesso codice di edizione HR e la stessa data (l'edizione
    gemella creata dall'importazione dopo): queste non si annullano, passano a Y con iscrizione e
    presenze (``copia_azione`` = ``"sposta"``), così non si perde il registro.

    Ogni riga porta ``copia_azione``, ``copia_perche`` e ``copia_blocco`` (vuoto = certa):
    - fuori dal periodo di lavoro: certa;
    - dentro il periodo di lavoro: certa solo se l'ultimo «Confronto HR TOOLS» non ha la persona in
      quel corso; senza confronto resta da verificare;
    - se HR TOOLS ha la persona in quel corso la riga resta (la persona l'ha fatto davvero);
    - con l'attestato già emesso serve la spunta esplicita (``copia_attestato``) e la riga si annulla,
      non passa: un numero di protocollo non cambia intestatario."""
    from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment

    if presenti is None:
        presenti, confronto = hr_presenti()
    per_ed = defaultdict(list)
    per_persona = defaultdict(list)
    data_di = {}
    validi = set()
    for pk, lid, sid, cid, d, creato, codice, annullato in (
            TrainingEmployeeRecord.tutti.filter(sessione__isnull=False, data_completamento__isnull=False)
            .values_list("pk", "legacy_anagrafica_id", "sessione_id", "corso_id", "data_completamento", "created_at",
                         "sessione__codice_sessione", "annullato_il")):
        giorno = timezone.localtime(creato).date() if timezone.is_aware(creato) else creato.date()
        per_ed[sid].append((pk, lid, cid, d, giorno, annullato is None))
        data_di[pk] = d
        if annullato is None:
            validi.add(pk)
            per_persona[lid].append((pk, sid, d, giorno, codice_edizione_hr(codice)))
    ingresso, fine = date_ingresso(set(per_persona)), cessazioni(set(per_persona))

    def fuori(lid, d):
        return (lid in ingresso and d < ingresso[lid]) or (lid in fine and d > fine[lid])

    coppie = defaultdict(list)  # (X, Y) → pk dei completamenti di X copia di quelli di Y
    for gruppo in per_ed.values():
        if len(gruppo) < 2:
            continue
        for pk, x, cid, d, giorno, _valido in gruppo:
            stesso_lotto = {o[1] for o in gruppo if o[4] == giorno}
            dopo = {o[1] for o in gruppo if o[5] and o[2] == cid and o[3] == d and o[4] > giorno}
            for y in dopo - stesso_lotto:
                coppie[(x, y)].append(pk)
    migliore: dict[int, tuple] = {}  # Y → (quante copie, quante fuori periodo, -X)
    for (x, y), pks in coppie.items():
        cand = (len(pks), sum(1 for pk in pks if fuori(x, data_di[pk])), -x)
        if cand > migliore.get(y, (0, 0, 0)):
            migliore[y] = cand
    scelte = sorted(((n, -mx, y) for y, (n, nf, mx) in migliore.items() if nf >= SOGLIA_COPIE_FUORI), reverse=True)
    origine: dict[int, int] = {}  # pk → Y (se X ha copie di più persone, vince la coppia più grande)
    azione: dict[int, str] = {}
    for _n, x, y in scelte:
        for pk in coppie[(x, y)]:
            if pk in validi and origine.setdefault(pk, y) == y:
                azione[pk] = "annulla"
    for _n, x, y in scelte:
        di_y = per_persona[y]
        ed_y = {o[1] for o in di_y} | set(TrainingEnrollment.objects.filter(legacy_anagrafica_id=y)
                                          .values_list("sessione_id", flat=True))
        for pk, sid, d, giorno, cod in per_persona[x]:
            if pk in origine or sid in ed_y or not cod:
                continue
            if any(o[4] == cod and o[2] == d and o[3] > giorno for o in di_y):
                origine[pk] = y
                azione[pk] = "sposta"
    if not origine:
        return []
    gruppi: dict[tuple, dict] = {}
    for r in (TrainingEmployeeRecord.objects.filter(pk__in=list(origine)).select_related("corso", "sessione")
              .order_by("data_completamento", "pk")):
        r.copia_di = origine[r.pk]
        r.copia_azione = azione[r.pk]
        perche = perche_fuori_rapporto(r, ingresso, fine)
        in_hr = presenti is not None and (r.legacy_anagrafica_id, codice_edizione_hr(r.sessione.codice_sessione)) in presenti
        blocco = _blocco_annullamento(r)
        r.copia_attestato = blocco.startswith("attestato già emesso")
        if r.copia_attestato:
            blocco = motivo_blocco_edizione(r.sessione) if r.sessione.is_approvata else ""
            r.copia_azione = "annulla"
        if in_hr:
            r.copia_perche = perche or "dentro il periodo di lavoro"
            blocco = blocco or "HR TOOLS ha la persona in questo corso: resta"
        elif perche:
            r.copia_perche = perche
        elif presenti is None:
            r.copia_perche = "dentro il periodo di lavoro"
            blocco = blocco or "da verificare: carica l'export in «Confronto HR TOOLS»"
        else:
            r.copia_perche = "HR TOOLS non ha la persona in questo corso"
        r.copia_attestato = r.copia_attestato and not blocco
        r.copia_blocco = blocco or (BLOCCO_ATTESTATO if r.copia_attestato else "")
        g = gruppi.setdefault((r.legacy_anagrafica_id, r.copia_di),
                              {"legacy_id": r.legacy_anagrafica_id, "origine_id": r.copia_di, "righe": []})
        g["righe"].append(r)
    out = sorted(gruppi.values(), key=lambda g: (-len(g["righe"]), g["legacy_id"]))
    for g in out:
        g["n"] = len(g["righe"])
        g["n_certe"] = sum(1 for r in g["righe"] if not r.copia_blocco)
        g["n_passano"] = sum(1 for r in g["righe"] if not r.copia_blocco and r.copia_azione == "sposta")
        g["n_attestato"] = sum(1 for r in g["righe"] if r.copia_attestato)
        g["confronto"] = confronto
        g["n_iscrizioni"] = len(_iscrizioni_copiate(g["legacy_id"], g["origine_id"], g["righe"], presenti, ingresso, fine))
    return out


def _giorno(quando):
    return timezone.localtime(quando).date() if timezone.is_aware(quando) else quando.date()


def _iscrizioni_copiate(x: int, y: int, righe, presenti, ingresso: dict, fine: dict) -> list:
    """Iscrizioni di X senza completamento valido, create negli stessi giorni delle copie, in
    edizioni dove è iscritta anche Y: sono copie anche loro (di solito «Assente»). Certe con la
    stessa regola dei completamenti: edizione fuori dal periodo di lavoro di X, oppure HR TOOLS
    non ha X in quel corso."""
    from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment

    giorni = {_giorno(r.created_at) for r in righe}
    con_record = set(TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=x, sessione__isnull=False)
                     .values_list("sessione_id", flat=True))
    di_y = set(TrainingEnrollment.objects.filter(legacy_anagrafica_id=y).values_list("sessione_id", flat=True))
    out = []
    for e in (TrainingEnrollment.objects.filter(legacy_anagrafica_id=x, sessione_id__in=list(di_y - con_record))
              .exclude(stato="RITIRATO").select_related("sessione").order_by("pk")):
        if _giorno(e.created_at) not in giorni or e.sessione.is_approvata:
            continue
        d = e.sessione.data_inizio
        fuori = (x in ingresso and d < ingresso[x]) or (x in fine and d > fine[x])
        in_hr = presenti is not None and (x, codice_edizione_hr(e.sessione.codice_sessione)) in presenti
        if not in_hr and (fuori or presenti is not None):
            out.append(e)
    return out


def _presenze_delle_copie(terne, via) -> list[tuple]:
    """Presenze a registro di X sulle edizioni ``(X, edizione, Y)``: ``(presenza, iscrizione della
    persona giusta oppure None)``. Con l'iscrizione la presenza passa alla persona giusta (se non ne
    ha già una in quella lezione), altrimenti si toglie. Le edizioni dove alla persona resta un
    altro completamento valido (non tra quelli in ``via``) non si toccano."""
    from ..models_formazione import TrainingEmployeeRecord, TrainingEnrollment, TrainingLessonAttendance

    out = []
    for x, sid, y in sorted(set(terne)):
        if TrainingEmployeeRecord.objects.filter(legacy_anagrafica_id=x, sessione_id=sid).exclude(pk__in=via).exists():
            continue
        iscr_y = TrainingEnrollment.objects.filter(sessione_id=sid, legacy_anagrafica_id=y).order_by("pk").first()
        gia = set(TrainingLessonAttendance.objects.filter(lezione__sessione_id=sid, legacy_anagrafica_id=y)
                  .values_list("lezione_id", flat=True))
        for a in TrainingLessonAttendance.objects.filter(lezione__sessione_id=sid, legacy_anagrafica_id=x):
            out.append((a, iscr_y if iscr_y is not None and a.lezione_id not in gia else None))
    return out


def _riporta_alla_persona_giusta(r, y: int, presenze, user, motivo: str) -> None:
    """Il completamento ``r``, la sua iscrizione e le sue presenze passano alla persona ``y``, che in
    quell'edizione non c'è. La qualifica che la persona sbagliata aveva con questo completamento
    come prova torna sul suo completamento valido precedente, oppure resta da verificare."""
    from ..models import DipendenteQualifica
    from ..models_formazione import TrainingAssignment, TrainingEmployeeRecord
    from .formazione_completamento import completamento_valido

    x = r.legacy_anagrafica_id
    for qual in DipendenteQualifica.objects.filter(record_formazione_id=r.pk, legacy_anagrafica_id=x):
        precedente = (TrainingEmployeeRecord.objects
                      .filter(corso_id=r.corso_id, legacy_anagrafica_id=x, idoneo=True).exclude(pk=r.pk)
                      .order_by("-data_completamento", "-id").first())
        if precedente is not None:
            qual.record_formazione = precedente
            qual.data_conseguimento = precedente.data_completamento
            qual.data_scadenza = precedente.data_scadenza
            qual.save(update_fields=["record_formazione", "data_conseguimento", "data_scadenza"])
        else:
            qual.record_formazione = None
            campi = ["record_formazione"]
            if hasattr(qual, "verificata"):
                qual.verificata = False
                campi.append("verificata")
            qual.save(update_fields=campi)
    enrollment = r.enrollment
    if enrollment is not None and enrollment.legacy_anagrafica_id == x:
        enrollment.legacy_anagrafica_id = y
        enrollment.assignment = None
        enrollment.save(update_fields=["legacy_anagrafica_id", "assignment", "updated_at"])
    for a in presenze:
        a.legacy_anagrafica_id = y
        a.save(update_fields=["legacy_anagrafica_id", "updated_at"])
    r.legacy_anagrafica_id = y
    r.note = "\n".join(filter(None, [r.note, f"Riportato dalla scheda n. {x} il {timezone.localdate():%d/%m/%Y} "
                                              f"da {nome_utente(user)}: {motivo}"]))
    r.save(update_fields=["legacy_anagrafica_id", "note"])
    if r.corso_id and completamento_valido(r.corso, x) is None:
        ultima = (TrainingAssignment.objects.filter(corso_id=r.corso_id, legacy_anagrafica_id=x)
                  .order_by("-ciclo", "-pk").first())
        if ultima is not None and ultima.stato == "COMPLETATO":
            TrainingAssignment.objects.filter(pk=ultima.pk).update(stato="ASSEGNATO")


def sistema_copie(records, user, motivo: str = "", *, commit: bool, presenti=None, con_attestato: bool = False) -> dict:
    """Sistema in blocco le copie certe dei corsi di un'altra persona (vedi
    :func:`record_copie_altra_persona`). Prova a secco ed esecuzione con lo stesso codice; prima di
    scrivere salva una foto ripristinabile (``TIPO_FOTO_COPIE``).

    - Se la persona giusta ha già il completamento in quell'edizione, la copia si annulla:
      l'iscrizione diventa «Ritirato», l'edizione resta chiusa, le presenze a registro passano alla
      persona giusta se in quella lezione non ne ha, altrimenti si tolgono.
    - Se in quell'edizione non c'è, il completamento passa a lei con iscrizione e presenze.
    - Con ``con_attestato`` si annullano anche le copie con l'attestato già emesso.
    - Le iscrizioni senza completamento delle stesse coppie (:func:`_iscrizioni_copiate`) diventano
      «Ritirato»."""
    from ..models_formazione import TrainingEfficacia, TrainingElearningEnrollment, TrainingLessonAttendance

    stato = {r.pk: r for g in record_copie_altra_persona(presenti) for r in g["righe"]}
    scelti = [stato[r.pk] for r in records if r.pk in stato]
    collegati = set(TrainingElearningEnrollment.objects.filter(record_completamento_id__in=[c.pk for c in scelti])
                    .values_list("record_completamento_id", flat=True))
    collegati |= set(TrainingEfficacia.objects.filter(record_id__in=[c.pk for c in scelti])
                     .values_list("record_id", flat=True))
    da_annullare, da_spostare, saltati = [], [], []
    for r in records:
        c = stato.get(r.pk)
        if c is None:
            saltati.append((r.pk, "già annullato" if r.is_annullato else "non è la copia di un corso di un'altra persona"))
        elif c.copia_blocco and not (c.copia_attestato and con_attestato):
            saltati.append((r.pk, c.copia_blocco))
        elif c.copia_azione == "sposta" and c.pk in collegati:
            saltati.append((r.pk, "ha un e-learning o una valutazione di efficacia collegati: a mano dalla scheda"))
        elif c.copia_azione == "sposta":
            da_spostare.append((c, c.copia_di))
        else:
            da_annullare.append((c, c.copia_di))
    via = {r.pk for r, _ in da_annullare + da_spostare}
    iscrizioni = []
    if da_annullare or da_spostare:
        ids = {r.legacy_anagrafica_id for r, _ in da_annullare + da_spostare}
        ingresso, fine = date_ingresso(ids), cessazioni(ids)
        if presenti is None:
            presenti = hr_presenti()[0]
        for x, y in sorted({(r.legacy_anagrafica_id, y) for r, y in da_annullare + da_spostare}):
            righe_xy = [c for c in stato.values() if c.legacy_anagrafica_id == x and c.copia_di == y]
            iscrizioni += [(e, y) for e in _iscrizioni_copiate(x, y, righe_xy, presenti, ingresso, fine)]
    presenze = _presenze_delle_copie([(r.legacy_anagrafica_id, r.sessione_id, y) for r, y in da_annullare]
                                     + [(e.legacy_anagrafica_id, e.sessione_id, y) for e, y in iscrizioni], via)
    seguono = {r.pk: list(TrainingLessonAttendance.objects.filter(lezione__sessione_id=r.sessione_id,
                                                                 legacy_anagrafica_id=r.legacy_anagrafica_id))
               for r, _ in da_spostare}
    tutti = da_annullare + da_spostare
    esito = {"da_annullare": len(da_annullare), "da_spostare": len(da_spostare), "annullati": 0, "spostati": 0,
             "attestati": sum(1 for r, _ in da_annullare if r.copia_attestato), "iscrizioni": len(iscrizioni),
             "saltati": saltati, "foto": None, "persone": len({r.legacy_anagrafica_id for r, _ in tutti}),
             "presenze_spostate": sum(1 for _, i in presenze if i is not None) + sum(len(v) for v in seguono.values()),
             "presenze_tolte": sum(1 for _, i in presenze if i is None)}
    if not commit or not tutti:
        return esito
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValueError("Indica il motivo.")
    from . import formazione_foto as ff

    with transaction.atomic():
        soli = [r for r, _ in tutti]
        righe_foto = {f"{o._meta.label_lower}:{o.pk}": o
                      for o in (_righe_per_la_foto(soli) + [e for e, _ in iscrizioni] + [a for a, _ in presenze]
                                + [a for v in seguono.values() for a in v])}
        foto = ff.crea_foto(TIPO_FOTO_COPIE, list(righe_foto.values()), user=user, giro=ff.nuovo_giro(),
                            etichetta=(f"Copie dei corsi di un'altra persona: {len(da_annullare)} annullate, "
                                       f"{len(da_spostare)} passate alla persona giusta"),
                            persone=[r.legacy_anagrafica_id for r in soli] + [y for _, y in tutti])
        for r, _y in da_annullare:
            annulla_record(r, user, f"{motivo} (copia dei corsi di un'altra persona: {r.copia_perche})"[:300],
                           non_era_presente=True)
        for e, _y in iscrizioni:
            e.stato = "RITIRATO"
            e.save(update_fields=["stato", "updated_at"])
        for a, iscr_y in presenze:
            if iscr_y is None:
                a.delete()
            else:
                a.legacy_anagrafica_id = iscr_y.legacy_anagrafica_id
                a.enrollment = iscr_y
                a.save(update_fields=["legacy_anagrafica_id", "enrollment", "updated_at"])
        ricalcola = set()
        for r, y in da_spostare:
            ricalcola |= {(r.legacy_anagrafica_id, r.corso_id), (y, r.corso_id)}
            _riporta_alla_persona_giusta(r, y, seguono[r.pk], user, motivo)
    esito["annullati"], esito["spostati"], esito["foto"] = len(da_annullare), len(da_spostare), foto.pk
    try:
        from .training_deadline_service import refresh_deadlines

        for lid, cid in sorted(ricalcola):
            refresh_deadlines(legacy_id=lid, corso_id=cid)
    except Exception:
        logger.exception("Ricalcolo scadenze dopo il passaggio dei completamenti fallito")
    return esito
