"""Sessioni in aula: presenze in un tocco, firma e test dal telefono, chiusura in un passo, efficacia.

Analisi del 25/11/2026 sui dati di produzione: le funzioni d'aula c'erano tutte ma
si usavano a metà (92 edizioni finite mai chiuse, 11 firme su 5.834 presenze, 0
valutazioni di efficacia, 0 approvazioni MOD.040). Qui le stesse cose con meno
passaggi; nessuna email ai partecipanti.

Riferimenti: MT CN 06 §9.2 (registrazione), §9.3 (approvazione MOD.040), §9.5 (efficacia).
"""
from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from ..models_formazione import (
    TrainingEfficacia,
    TrainingEnrollment,
    TrainingLesson,
    TrainingLessonAttendance,
    TrainingSession,
)
from .formazione_completamento import ultima_presenza

logger = logging.getLogger(__name__)

STATI_APERTI = ("ISCRITTO", "IN_CORSO")
STATI_FINALI = ("COMPLETATO", "NON_IDONEO", "ASSENTE", "RITIRATO")
MOTIVO_ONLINE_SCADUTA = "test non fatto entro la scadenza della lezione"
MARGINE_MINUTI = 30          # il QR vale da mezz'ora prima a mezz'ora dopo la lezione
USCITA_DOPO_MINUTI = 30      # una seconda firma prima di 30' dall'ingresso non è un'uscita
SOGLIA_PRESENZA_PREDEFINITA = 90
NOTA_EDIZIONE_ANNULLATA = "Ritirato: edizione annullata."


class AulaError(Exception):
    """Messaggio da mostrare così com'è."""


# ─────────────────────────────────────────────────────────────────────────────
# Token e lezione del giorno
# ─────────────────────────────────────────────────────────────────────────────

def token(sessione: TrainingSession) -> str:
    if not sessione.token_aula:
        sessione.token_aula = secrets.token_urlsafe(24)
        TrainingSession.objects.filter(pk=sessione.pk).update(token_aula=sessione.token_aula)
    return sessione.token_aula


def sessione_da_token(tok: str) -> TrainingSession | None:
    """La sessione del QR d'aula, solo se ancora aperta: chiusa, approvata o annullata il QR
    non vale più (firme e test non si aggiungono all'evidenza di un'edizione chiusa)."""
    if not tok or len(tok) < 20:
        return None
    return (TrainingSession.objects.select_related("corso").filter(token_aula=tok, approvata_il__isnull=True)
            .exclude(stato__in=("ANNULLATA", "COMPLETATA")).first())


def _verifica_aperta(sessione) -> None:
    if sessione.stato in ("ANNULLATA", "COMPLETATA") or sessione.is_approvata:
        raise AulaError("L'edizione è chiusa: firme e test non si registrano più.")


def _dt(data, ora) -> datetime:
    return timezone.make_aware(datetime.combine(data, ora))


def lezione_aperta(sessione, adesso=None) -> TrainingLesson | None:
    """La lezione di oggi il cui orario (± 30') comprende adesso."""
    adesso = timezone.localtime(adesso or timezone.now())
    margine = timedelta(minutes=MARGINE_MINUTI)
    for lz in sessione.lezioni.filter(data=adesso.date()).order_by("ora_inizio"):
        if _dt(lz.data, lz.ora_inizio) - margine <= adesso <= _dt(lz.data, lz.ora_fine) + margine:
            return lz
    return None


def lezione_di_oggi(sessione, adesso=None) -> TrainingLesson | None:
    adesso = timezone.localtime(adesso or timezone.now())
    return lezione_aperta(sessione, adesso) or sessione.lezioni.filter(data=adesso.date()).order_by("ora_inizio").first()


# ─────────────────────────────────────────────────────────────────────────────
# Chi firma: matricola + cognome, solo tra gli iscritti
# ─────────────────────────────────────────────────────────────────────────────

def identifica(sessione, matricola: str, cognome: str) -> TrainingEnrollment:
    from core.naming import chiave_testo

    from ..views import _helpers
    from .elearning_link_aperto import matricole_attive, norm_matricola

    mat = norm_matricola(matricola)
    ck = chiave_testo(cognome)
    if not mat or not ck:
        raise AulaError("Scrivi la matricola e il cognome come sul badge.")
    iscritti = list(sessione.iscrizioni.exclude(stato="RITIRATO"))
    per_id = {e.legacy_anagrafica_id: e for e in iscritti}
    trovati = [lid for lid, ms in matricole_attive(set(per_id)).items() if mat in ms]
    if not trovati:
        raise AulaError("Questa matricola non è tra gli iscritti all'edizione: avvisa il docente.")
    nomi = _helpers._build_nomi_map()
    for lid in trovati:
        if chiave_testo(nomi.get(lid, "")).startswith(ck) or ck in chiave_testo(nomi.get(lid, "")).split():
            return per_id[lid]
    raise AulaError("Matricola e cognome non corrispondono: controlla e riprova.")


# ─────────────────────────────────────────────────────────────────────────────
# Presenze
# ─────────────────────────────────────────────────────────────────────────────

def ore_da_orari(lezione, ingresso, uscita) -> Decimal:
    """Ore formative tra ingresso e uscita, dentro l'orario della lezione e mai oltre la sua durata."""
    if not ingresso or not uscita:
        return Decimal(str(lezione.durata_ore))
    inizio = max(datetime.combine(lezione.data, ingresso), datetime.combine(lezione.data, lezione.ora_inizio))
    fine = min(datetime.combine(lezione.data, uscita), datetime.combine(lezione.data, lezione.ora_fine))
    ore = max((fine - inizio).total_seconds() / 3600, 0)
    durata_lorda = (datetime.combine(lezione.data, lezione.ora_fine)
                    - datetime.combine(lezione.data, lezione.ora_inizio)).total_seconds() / 3600
    if lezione.pausa_minuti and durata_lorda and ore >= durata_lorda / 2:
        ore -= lezione.pausa_minuti / 60
    ore = min(max(ore, 0), float(lezione.durata_ore))
    return Decimal(str(ore)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _ricalcola(enrollment) -> None:
    from ..views.formazione import _ricalcola_presenza_enrollment
    try:
        _ricalcola_presenza_enrollment(enrollment)
    except Exception:
        logger.exception("Presenza dell'iscrizione %s non ricalcolata", enrollment.pk)


def firma_telefono(lezione, enrollment, adesso=None, ip: str = "") -> tuple[str, str]:
    """Firma d'ingresso o d'uscita dal telefono. Ritorna (cosa, "HH:MM")."""
    _verifica_aperta(lezione.sessione)
    adesso = timezone.localtime(adesso or timezone.now())
    ora = adesso.time().replace(second=0, microsecond=0)
    with transaction.atomic():
        p, _ = TrainingLessonAttendance.objects.select_for_update().get_or_create(
            lezione=lezione, legacy_anagrafica_id=enrollment.legacy_anagrafica_id,
            defaults={"enrollment": enrollment, "stato_presenza": "PRESENTE"})
        if p.firma_ingresso and p.firma_uscita:
            raise AulaError(f"Hai già firmato ingresso ({p.ora_ingresso:%H:%M}) e uscita ({p.ora_uscita:%H:%M}).")
        if not p.firma_ingresso:
            cosa = "ingresso"
            p.firma_ingresso, p.ora_ingresso = True, ora
            if p.stato_presenza not in ("PRESENTE", "PARZIALE"):
                p.stato_presenza = "PRESENTE"
        else:
            entrata = _dt(lezione.data, p.ora_ingresso or lezione.ora_inizio)
            if adesso < entrata + timedelta(minutes=USCITA_DOPO_MINUTI) and adesso < _dt(lezione.data, lezione.ora_fine) - timedelta(minutes=MARGINE_MINUTI):
                raise AulaError(f"Ingresso già firmato alle {p.ora_ingresso:%H:%M}. L'uscita si firma a fine lezione.")
            cosa = "uscita"
            p.firma_uscita, p.ora_uscita = True, ora
            p.ore_effettive = ore_da_orari(lezione, p.ora_ingresso, ora)
            p.stato_presenza = "PRESENTE" if p.ore_effettive >= Decimal(str(lezione.durata_ore)) - Decimal("0.25") else "PARZIALE"
        p.signature_method = "DIGITALE"
        p.signature_status = "FIRMATO" if p.firma_ingresso else "PENDENTE"
        p.signed_at = adesso
        p.enrollment = p.enrollment or enrollment
        riga = f"Firma {cosa} dal telefono alle {ora:%H:%M}" + (f" (IP {ip})" if ip else "")
        p.note = (p.note + "\n" if p.note else "") + riga
        p.save()
    _ricalcola(enrollment)
    return cosa, f"{ora:%H:%M}"


def tutti_presenti(lezione, user) -> int:
    """Presente per chi è atteso alla lezione e non ha ancora una presenza registrata."""
    from .formazione_presenze import segna_tutti
    return len(segna_tutti(lezione, user).fatti)


def segna(lezione, enrollment, stato: str, user, ingresso=None, uscita=None) -> TrainingLessonAttendance:
    """Presenza in un tocco: PRESENTE, ASSENTE_INGIUST, ASSENTE_GIUST o PARZIALE (con gli orari)."""
    from .formazione_presenze import segna_persone
    lid = enrollment.legacy_anagrafica_id
    esito = segna_persone(lezione, [lid], stato, user, ingresso, uscita)
    if lid in esito.saltati:
        raise AulaError(f"Presenza non registrata: la persona {esito.saltati[lid]}.")
    enrollment.refresh_from_db(fields=["ore_frequentate", "percentuale_presenza"])
    return TrainingLessonAttendance.objects.get(lezione=lezione, legacy_anagrafica_id=lid)


# ── Presenze per eccezione ─────────────────────────────────────────────────
# Le giornate passate senza nessuna presenza tengono ferma la chiusura («nessuna
# presenza registrata»). Qui la persona conferma la giornata in un colpo: tutti
# presenti tranne quelli che toglie. Resta un atto di una persona (registrato_da),
# mai una presunzione del portale.

@dataclass
class GiornataVuota:
    lezione: TrainingLesson
    attesi: list  # [TrainingEnrollment]
    foglio: object = None  # TrainingSignatureSheet acquisito, se c'è: è la prova della giornata


def giornate_senza_presenze(sessione, oggi=None) -> list[GiornataVuota]:
    """Giornate già svolte dell'edizione senza nessuna presenza registrata, con i loro attesi."""
    from ..models_formazione import TrainingSignatureSheet
    from .training_turni import iscritti_attesi_lezione

    oggi = oggi or timezone.localdate()
    lezioni = [l for l in sessione.lezioni.exclude(presenze__isnull=False).order_by("data", "ora_inizio", "numero")
               if not l.data or l.data <= oggi]
    if not lezioni:
        return []
    tutte = [e for e in sessione.iscrizioni.order_by("legacy_anagrafica_id") if e.stato not in STATI_FINALI]
    fogli = {}
    for f in (TrainingSignatureSheet.objects.filter(lezione__in=lezioni, stato="ACQUISITO")
              .order_by("-acquisito_il", "-pk")):
        fogli.setdefault(f.lezione_id, f)
    out = []
    for l in lezioni:
        attesi = iscritti_attesi_lezione(sessione, l, tutte)
        if attesi:
            out.append(GiornataVuota(l, attesi, fogli.get(l.pk)))
    return out


def presenze_per_eccezione(sessione, user, visti: set[tuple[int, int]], presenti: set[tuple[int, int]],
                           oggi=None) -> tuple[int, int]:
    """Registra le giornate vuote per le coppie ``(lezione_id, legacy_id)`` che la persona ha visto:
    PRESENTE se spuntata, ASSENTE_INGIUST se tolta. Chi non era a video, e le giornate che nel
    frattempo hanno avuto una presenza, non si toccano. Ritorna (presenti, assenti)."""
    _verifica_aperta(sessione)
    from .formazione_integrita import verifica_edizione_modificabile
    verifica_edizione_modificabile(sessione)
    n_pres = n_ass = 0
    toccati = {}
    with transaction.atomic():
        for g in giornate_senza_presenze(sessione, oggi):
            righe = []
            for e in g.attesi:
                coppia = (g.lezione.pk, e.legacy_anagrafica_id)
                if coppia not in visti:
                    continue
                assente = coppia not in presenti
                righe.append(TrainingLessonAttendance(
                    lezione=g.lezione, legacy_anagrafica_id=e.legacy_anagrafica_id, enrollment=e,
                    stato_presenza="ASSENTE_INGIUST" if assente else "PRESENTE",
                    ore_effettive=Decimal("0") if assente else None, registrato_da=user))
                n_ass += assente
                n_pres += not assente
                toccati[e.pk] = e
            TrainingLessonAttendance.objects.bulk_create(righe)
    if toccati:
        from ..views.formazione import _ricalcola_presenze_iscrizioni
        _ricalcola_presenze_iscrizioni(sessione, list(toccati.values()))
    return n_pres, n_ass


# ─────────────────────────────────────────────────────────────────────────────
# Test in aula (motore della lezione online, senza slide)
# ─────────────────────────────────────────────────────────────────────────────

def test_aperto(sessione) -> bool:
    from .sessione_online import config
    cfg = config(sessione)
    return bool(cfg and cfg.test_in_aula)


def apri_chiudi_test(sessione, aperto: bool):
    from .sessione_online import config, domande_valide
    cfg = config(sessione, crea=True)
    if aperto and not domande_valide(sessione):
        raise AulaError("Il test non ha domande: aggiungile in «Lezione online» o usa quelle del corso.")
    cfg.test_in_aula = aperto
    if aperto and not cfg.materiale_corso and not sessione.domande_online.exists():
        cfg.materiale_corso = True  # nessuna domanda propria: si usano quelle del corso
    cfg.save()
    return cfg


# ─────────────────────────────────────────────────────────────────────────────
# Chiusura dell'edizione
# ─────────────────────────────────────────────────────────────────────────────

ESITI_SCELTA = [
    ("COMPLETATO", "Completato"),
    ("NON_IDONEO", "Non idoneo"),
    ("ASSENTE", "Assente"),
    ("RITIRATO", "Ritirato"),
    ("", "Da decidere"),
]


@dataclass
class RigaChiusura:
    enrollment: TrainingEnrollment
    nome: str
    ore: float
    pct_presenza: float | None
    test_pct: Decimal | None
    test_ok: bool | None
    proposto: str
    motivo: str = ""
    finale: bool = False


def _soglie(sessione) -> tuple[int, bool, int]:
    """(soglia presenza %, esame richiesto, soglia test %)."""
    from .sessione_online import config
    from .formazione_regola import regola_effettiva
    regola = regola_effettiva(sessione.corso)
    soglia_pres, esame = regola.presenza_minima, regola.esame_finale
    cfg = config(sessione)
    return soglia_pres, esame, int(cfg.soglia_pct if cfg else 60)


def _completamenti_altra_strada(sessione, legacy_ids) -> dict:
    """{legacy_id: completamento valido} ottenuto fuori da questa edizione (altra edizione,
    e-learning, link aperto, registrazione diretta): stessa regola di ``completamento_valido``."""
    from django.db.models import Q

    from ..models_formazione import TrainingEmployeeRecord

    if not legacy_ids:
        return {}
    out = {}
    for rec in (TrainingEmployeeRecord.objects
                .filter(corso_id=sessione.corso_id, legacy_anagrafica_id__in=list(legacy_ids), idoneo=True)
                .filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gte=timezone.localdate()))
                .exclude(sessione_id=sessione.pk)
                .order_by("-data_completamento", "-pk")):
        out.setdefault(rec.legacy_anagrafica_id, rec)
    return out


def proposta(sessione) -> list[RigaChiusura]:
    from ..views import _helpers
    from .training_eligibility import _cessati_ids

    nomi = _helpers._build_nomi_map()
    soglia_pres, esame, _soglia_test = _soglie(sessione)
    ha_lezioni = sessione.lezioni.exists()
    # Lezione online scaduta: chi non ha superato il test non ha più tempo per farlo.
    online_scaduta = sessione.modalita == "ONLINE" and not ha_lezioni and online_finita(sessione)
    con_presenze = set(TrainingLessonAttendance.objects.filter(lezione__sessione=sessione)
                       .values_list("legacy_anagrafica_id", flat=True))
    iscrizioni = list(sessione.iscrizioni.order_by("legacy_anagrafica_id"))
    aperte = [e for e in iscrizioni if e.stato not in STATI_FINALI]
    # Presenza ricalcolata qui sulle giornate del turno di ciascuno (il dato salvato
    # può essere di prima dell'assegnazione dei turni).
    presenze = _helpers._presenze_calcolate(sessione, aperte) if ha_lezioni else {}
    cessati = _cessati_ids()
    altrove = _completamenti_altra_strada(sessione, {e.legacy_anagrafica_id for e in aperte})
    righe = []
    for e in iscrizioni:
        ore_e, pct_e = presenze.get(e.pk, (None, None))
        if pct_e is not None or ore_e is not None:
            pct = pct_e
            ore = float(ore_e or 0)
        else:
            pct = float(e.percentuale_presenza) if e.percentuale_presenza is not None else None
            ore = float(e.ore_frequentate or 0)
        test_ok = e.verifica_superata
        r = RigaChiusura(e, nomi.get(e.legacy_anagrafica_id, f"#{e.legacy_anagrafica_id}"),
                         ore, pct, e.punteggio, test_ok, "")
        rec_altrove = altrove.get(e.legacy_anagrafica_id)
        if e.stato in STATI_FINALI:
            r.proposto, r.finale = e.stato, True
        elif e.legacy_anagrafica_id in cessati:
            r.proposto, r.motivo = "RITIRATO", "non più in forza"
        elif rec_altrove is not None:
            r.proposto = "RITIRATO"
            r.motivo = f"già completato il {rec_altrove.data_completamento:%d/%m/%Y} (altra strada)"
        elif ha_lezioni and e.legacy_anagrafica_id not in con_presenze:
            r.motivo = "nessuna presenza registrata: conferma le giornate qui sopra"
        elif ha_lezioni and pct is not None and pct < soglia_pres:
            r.proposto, r.motivo = "ASSENTE", f"presenza {pct:.0f}% sotto il {soglia_pres}%"
        elif test_ok is False:
            r.proposto, r.motivo = "NON_IDONEO", "test non superato"
        elif online_scaduta and test_ok is not True:
            r.proposto, r.motivo = "ASSENTE", MOTIVO_ONLINE_SCADUTA
        elif esame and test_ok is not True:
            r.motivo = "il corso chiede la verifica finale: manca il test"
        elif not ha_lezioni and sessione.modalita == "ESTERNO":
            r.motivo = "carica l'attestato dell'ente: chiude l'esito della persona"
        elif not ha_lezioni and test_ok is not True:
            r.motivo = "nessuna giornata registrata: decidi tu"
        else:
            r.proposto = "COMPLETATO"
        righe.append(r)
    return righe


def registra_test_carta(enrollment, pct, soglia: int) -> None:
    pct = Decimal(str(pct)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if pct < 0 or pct > 100:
        raise AulaError("Il punteggio va da 0 a 100.")
    enrollment.punteggio = pct
    enrollment.punteggio_minimo = soglia
    enrollment.modalita_verifica = "TEST"
    enrollment.data_verifica = timezone.localdate()
    enrollment.verifica_superata = pct >= soglia
    enrollment.esito_esame = "Superato" if enrollment.verifica_superata else "Non superato"
    enrollment.save(update_fields=["punteggio", "punteggio_minimo", "modalita_verifica", "data_verifica",
                                   "verifica_superata", "esito_esame", "updated_at"])


@dataclass
class EsitoChiusura:
    completati: int = 0
    altri: int = 0
    aperti: int = 0
    bloccati: list[str] = field(default_factory=list)
    chiusa: bool = False


def chiudi(sessione, user, esiti: dict[int, str], carta: dict[int, str] | None = None,
           date: dict | None = None) -> EsitoChiusura:
    """Applica gli esiti scelti; se nessuno resta aperto la sessione diventa «Completata»."""
    from ..views.formazione import _crea_employee_record, _motivi_blocco_completamento
    from .formazione_integrita import nome_utente

    if sessione.is_approvata:
        raise AulaError("L'edizione è già approvata: per cambiarla va riaperta.")
    if sessione.stato == "ANNULLATA":
        raise AulaError("L'edizione è annullata: per chiuderla va prima riaperta indicando il motivo.")
    out = EsitoChiusura()
    if sessione.modalita == "ONLINE":
        # Chi ha superato il test va a libretto con la data del test, non con quella di chiusura.
        from .sessione_online import registra_completamenti
        try:
            n_reg, bloccati = registra_completamenti(sessione, user)
            out.completati += n_reg
            out.bloccati += bloccati
        except Exception:
            logger.exception("Completamenti online non registrati alla chiusura (sessione %s)", sessione.pk)
    _soglia_pres, _esame, soglia_test = _soglie(sessione)
    oggi = timezone.localdate()
    data_c = min(sessione.data_fine or oggi, oggi)
    iscr = {e.pk: e for e in sessione.iscrizioni.select_related("sessione", "sessione__corso")}
    for eid, testo in (carta or {}).items():
        e = iscr.get(int(eid))
        if e is not None and str(testo).strip() != "" and e.stato not in STATI_FINALI:
            try:
                registra_test_carta(e, str(testo).replace(",", "."), soglia_test)
            except Exception as exc:  # noqa: BLE001 - punteggio illeggibile: si segnala
                out.bloccati.append(f"{e.legacy_anagrafica_id}: punteggio «{testo}» non valido ({exc})")
    for eid, stato in esiti.items():
        e = iscr.get(int(eid))
        if e is None or e.stato in STATI_FINALI or not stato:
            continue
        if stato not in dict(ESITI_SCELTA):
            continue
        with transaction.atomic():
            if stato == "COMPLETATO":
                if motivi := _motivi_blocco_completamento(e):
                    out.bloccati.append(f"#{e.legacy_anagrafica_id}: " + "; ".join(motivi))
                    continue
                e.stato, e.idoneo = "COMPLETATO", True
                # L'ultima presenza della persona, non la fine dell'edizione: in un'edizione
                # annuale la fine (31/12) non dice quando ha fatto il corso (analisi 10/12/2026).
                e.data_completamento = (e.data_completamento
                                        or _data_scelta(sessione, (date or {}).get(e.pk), oggi)
                                        or ultima_presenza(sessione.pk, e.legacy_anagrafica_id, oggi=oggi)
                                        or data_c)
                e.save(update_fields=["stato", "idoneo", "data_completamento", "updated_at"])
                _crea_employee_record(e, user)
                out.completati += 1
            else:
                e.stato = stato
                campi = ["stato", "updated_at"]
                if stato == "NON_IDONEO":
                    e.idoneo = False
                    campi.append("idoneo")
                e.save(update_fields=campi)
                out.altri += 1
    out.aperti = sessione.iscrizioni.filter(stato__in=STATI_APERTI).count()
    if not out.aperti and sessione.stato != "COMPLETATA":
        sessione.stato = "COMPLETATA"
        sessione.chiusa_il = timezone.now()
        sessione.chiusa_da_nome = nome_utente(user)[:160]
        sessione.save(update_fields=["stato", "chiusa_il", "chiusa_da_nome", "updated_at"])
        out.chiusa = True
        _spegni_online(sessione)
    elif not out.aperti:
        out.chiusa = True
        if not sessione.chiusa_il:
            # Già «Completata» (es. dalla modifica della sessione) ma mai chiusa da qui: la data
            # di chiusura serve alla coda MOD.040 e al registro.
            sessione.chiusa_il = timezone.now()
            sessione.chiusa_da_nome = nome_utente(user)[:160]
            sessione.save(update_fields=["chiusa_il", "chiusa_da_nome", "updated_at"])
    return out


def _data_scelta(sessione, valore, oggi):
    """Data di completamento scritta a mano (edizione continua): solo fra inizio e oggi."""
    from datetime import date as _date
    try:
        d = valore if isinstance(valore, _date) else _date.fromisoformat(str(valore or "").strip())
    except ValueError:
        return None
    if d > oggi or (sessione.data_inizio and d < sessione.data_inizio):
        return None
    return d


def _spegni_online(sessione) -> None:
    """Edizione chiusa o annullata: test d'aula chiuso e lezione online sospesa."""
    from .sessione_online import config, sospendi
    cfg = config(sessione)
    if cfg is None:
        return
    if cfg.test_in_aula:
        cfg.test_in_aula = False
        cfg.save(update_fields=["test_in_aula", "updated_at"])
    if cfg.pubblicata_il:
        sospendi(cfg)


def chiudi_con_proposta(sessione, user) -> EsitoChiusura:
    """Chiusura in blocco: applica solo gli esiti che il portale sa proporre."""
    return chiudi(sessione, user, {r.enrollment.pk: r.proposto for r in proposta(sessione) if r.proposto and not r.finale})


def annulla(sessione) -> int:
    """Annulla l'edizione: chi era ancora iscritto o in corso diventa «Ritirato» con la nota
    «edizione annullata», la lezione online si sospende. Ritorna quante iscrizioni ha ritirato.

    Rifiuta se ci sono completamenti o verifiche superate non ancora registrate: lì l'edizione
    si chiude, non si annulla."""
    if sessione.is_approvata:
        raise AulaError(f"{sessione.codice_sessione}: è approvata, non si annulla.")
    if sessione.stato == "ANNULLATA":
        raise AulaError(f"{sessione.codice_sessione}: è già annullata.")
    if sessione.iscrizioni.filter(stato="COMPLETATO").exists() or sessione.record_completamenti.exists():
        raise AulaError(f"{sessione.codice_sessione}: ha già dei completamenti, non si annulla.")
    n_superati = sessione.iscrizioni.filter(verifica_superata=True).exclude(stato="RITIRATO").count()
    if n_superati:
        raise AulaError(f"{sessione.codice_sessione}: {n_superati} person{'a ha' if n_superati == 1 else 'e hanno'} "
                        "superato la verifica senza completamento registrato: chiudi l'edizione invece di annullarla.")
    with transaction.atomic():
        n = 0
        for e in sessione.iscrizioni.filter(stato__in=STATI_APERTI):
            e.stato = "RITIRATO"
            e.note = ((e.note + "\n") if e.note else "") + NOTA_EDIZIONE_ANNULLATA
            e.save(update_fields=["stato", "note", "updated_at"])
            n += 1
        sessione.stato = "ANNULLATA"
        sessione.save(update_fields=["stato", "updated_at"])
        _spegni_online(sessione)
    return n


STATI_NON_CHIUSI = ("PIANIFICATA", "IN_CORSO")


def q_finite(oggi):
    """Edizioni finite: l'ultima giornata è passata; per le online (slide + test) conta la
    scadenza della lezione, se c'è, al posto della data di fine."""
    from django.db.models import Q
    return (Q(data_fine__lt=oggi) & ~Q(modalita="ONLINE")
            | Q(modalita="ONLINE", lezione_online__scadenza__lt=oggi)
            | Q(modalita="ONLINE", lezione_online__scadenza__isnull=True, data_fine__lt=oggi))


def da_chiudere(oggi=None):
    """Edizioni finite e non ancora chiuse. Unica definizione: elenco «Da chiudere» e controllo
    «Edizioni finite e non chiuse» dell'Integrità dati contano le stesse."""
    oggi = oggi or timezone.localdate()
    return TrainingSession.objects.filter(q_finite(oggi), stato__in=STATI_NON_CHIUSI)


def aggiorna_stati(oggi=None) -> int:
    """Stato automatico: «Pianificata» diventa «In corso» il giorno in cui l'edizione inizia.

    Chiamata all'apertura dell'elenco e della pagina sessione e dal promemoria quotidiano;
    la fine non cambia lo stato: l'edizione finita compare in «Da chiudere» finché qualcuno
    non registra gli esiti. Ritorna quante edizioni ha aggiornato."""
    oggi = oggi or timezone.localdate()
    try:
        segna_non_in_tempo(oggi)
    except Exception:
        logger.exception("Iscritti alle lezioni online scadute non aggiornati")
    try:
        return TrainingSession.objects.filter(stato="PIANIFICATA", data_inizio__lte=oggi).update(stato="IN_CORSO")
    except Exception:
        logger.exception("Stato automatico delle edizioni non aggiornato")
        return 0


NOTA_NON_IN_TEMPO = "Non fatto in tempo: la lezione online scadeva il "


def segna_non_in_tempo(oggi=None) -> int:
    """Lezione online scaduta: chi non ha superato il test risulta subito «Non fatto in tempo»
    (stato ASSENTE), senza aspettare la chiusura dell'edizione. Nessuna notifica a nessuno.

    Le regole sono quelle della chiusura (``proposta``): ex dipendenti, chi ha completato per
    altra strada e chi ha un test non superato restano da decidere lì. Per farlo recuperare si
    iscrive la persona a un'altra edizione."""
    oggi = oggi or timezone.localdate()
    n = 0
    for s in (TrainingSession.objects
              .filter(modalita="ONLINE", stato__in=STATI_NON_CHIUSI, approvata_il__isnull=True,
                      lezione_online__pubblicata_il__isnull=False, lezione_online__scadenza__lt=oggi,
                      iscrizioni__stato__in=STATI_APERTI, iscrizioni__verifica_superata__isnull=True)
              .select_related("corso", "lezione_online").distinct()):
        ids = [r.enrollment.pk for r in proposta(s)
               if r.proposto == "ASSENTE" and not r.finale and r.motivo == MOTIVO_ONLINE_SCADUTA]
        nota = f"{NOTA_NON_IN_TEMPO}{s.lezione_online.scadenza:%d-%m-%Y}."
        for e in s.iscrizioni.filter(pk__in=ids):
            # Condizioni ripetute nella scrittura: un test consegnato nel frattempo vince.
            n += (TrainingEnrollment.objects
                  .filter(pk=e.pk, stato__in=STATI_APERTI, verifica_superata__isnull=True)
                  .update(stato="ASSENTE", note=((e.note + "\n") if e.note else "") + nota, updated_at=timezone.now()))
    return n


def riapri_non_in_tempo(sessione, cfg) -> int:
    """Scadenza spostata in avanti: chi era stato segnato in automatico torna «Iscritto»."""
    if sessione.is_chiusa or (cfg.scadenza and cfg.scadenza < timezone.localdate()):
        return 0
    n = 0
    for e in sessione.iscrizioni.filter(stato="ASSENTE", note__contains=NOTA_NON_IN_TEMPO):
        e.stato = "ISCRITTO"
        e.note = "\n".join(r for r in e.note.splitlines() if not r.startswith(NOTA_NON_IN_TEMPO))
        e.save(update_fields=["stato", "note", "updated_at"])
        n += 1
    return n


def scadenza_online(sessione):
    """Ultimo giorno della lezione online: la scadenza impostata, altrimenti la data di fine."""
    from .sessione_online import config
    cfg = config(sessione)
    return (cfg.scadenza if cfg and cfg.scadenza else None) or sessione.data_fine


def online_finita(sessione, oggi=None) -> bool:
    oggi = oggi or timezone.localdate()
    fine = scadenza_online(sessione)
    return bool(fine and fine < oggi)


def cosa_manca_breve(sessione) -> tuple[str, str]:
    """(testo, tono) per la colonna «Cosa manca» dell'elenco Da chiudere.

    Contano gli iscritti non ritirati; tra gli esiti aperti non contano gli ex dipendenti
    (la chiusura li propone «Ritirato»)."""
    n = getattr(sessione, "n_iscritti_tot", None)
    if n is None:
        n = sessione.iscrizioni.exclude(stato="RITIRATO").count()
    if not n:
        return "nessun iscritto: da annullare?", "grey"
    aperti = getattr(sessione, "n_aperti", None)
    if aperti is None:
        from .training_eligibility import _cessati_ids
        aperti = sessione.iscrizioni.filter(stato__in=STATI_APERTI).exclude(
            legacy_anagrafica_id__in=_cessati_ids()).count()
    if not aperti:
        return "esiti tutti dati: solo da chiudere", "ok"
    return f"esito di {aperti} person{'a' if aperti == 1 else 'e'}", "warn"


# ─────────────────────────────────────────────────────────────────────────────
# Fasi della pagina sessione
# ─────────────────────────────────────────────────────────────────────────────

def fase(sessione, oggi=None) -> str:
    """prima · durante · dopo (o «annullata»). Le online (slide + test) restano «durante» fino
    alla scadenza."""
    oggi = oggi or timezone.localdate()
    if sessione.stato == "ANNULLATA":
        return "annullata"
    if sessione.is_chiusa:
        return "dopo"
    if sessione.modalita == "ONLINE":
        if online_finita(sessione, oggi):
            return "dopo"
        from .sessione_online import config
        cfg = config(sessione)
        if cfg and cfg.pubblicata_il and (not sessione.data_inizio or sessione.data_inizio <= oggi):
            return "durante"
        return "prima"
    if sessione.data_fine and sessione.data_fine < oggi:
        return "dopo"
    if sessione.data_inizio and sessione.data_inizio <= oggi:
        return "durante"
    return "prima"


# ─────────────────────────────────────────────────────────────────────────────
# Efficacia (§9.5) e approvazioni (§9.3) per «Le mie attività»
# ─────────────────────────────────────────────────────────────────────────────

ANTICIPO_GIORNI_EFFICACIA = 15


def efficacie_da_valutare(capo_legacy_id: int | None = None, *, tutte: bool = False, oggi=None) -> list:
    """Valutazioni dovute o in arrivo entro 15 giorni: del capo indicato (le persone di cui è il
    capo) o tutte. Stessa regola di ``formazione_efficacia.valutazioni_da_fare`` (fonte unica)."""
    from .capo_team import mappa_capi
    from .formazione_efficacia import valutazioni_da_fare

    oggi = oggi or timezone.localdate()
    qs = list(valutazioni_da_fare(oggi=oggi, anticipo_giorni=ANTICIPO_GIORNI_EFFICACIA))
    if tutte or not qs:
        return qs
    if not capo_legacy_id:
        return []
    try:
        mappa = mappa_capi()
    except Exception:
        logger.exception("Mappa dei capi non calcolata")
        return []
    return [v for v in qs if getattr(mappa.get(v.legacy_anagrafica_id), "legacy_id", None) == int(capo_legacy_id)]


METODI_EFFICACIA = [("TEST", "Test teorico"), ("PRATICA", "Prova pratica supervisionata"),
                    ("CAMPO", "Verifica della prestazione sul campo")]


def salva_efficacia(valutazione, esito: str, user, metodo: str = "", azione: str = "", note: str = "") -> None:
    from .formazione_integrita import nome_utente

    if esito not in dict(TrainingEfficacia.ESITO_CHOICES):
        raise AulaError("Scegli un esito.")
    if esito != "EFFICACE" and not (azione or "").strip():
        raise AulaError("Se l'esito non è pieno scrivi cosa si fa (affiancamento, nuovo addestramento…).")
    metodo_txt = dict(METODI_EFFICACIA).get(metodo, "")
    valutazione.esito = esito
    valutazione.azione = (azione or "").strip()
    valutazione.note = "\n".join(x for x in (f"Verificata con: {metodo_txt}" if metodo_txt else "", (note or "").strip()) if x)
    valutazione.valutata_il = timezone.localdate()
    valutazione.valutata_da = user if getattr(user, "is_authenticated", False) else None
    valutazione.valutatore_nome = nome_utente(user)[:200]
    valutazione.save()


def q_da_approvare():
    """Coda MOD.040: edizioni «Completata» non ancora approvate, chiuse da qui o no."""
    from django.db.models import Q
    return Q(stato="COMPLETATA", approvata_il__isnull=True)


def edizioni_da_approvare():
    return (TrainingSession.objects.filter(q_da_approvare())
            .select_related("corso").order_by("-data_fine", "-id"))


def q_verifiche_nc_dovute(oggi=None):
    """Edizioni approvate senza verifica «assenza NC» e finite da almeno 6 mesi. Unica regola per
    le attività di MSM/MSO e per il controllo dell'Integrità dati (chiuse da qui o no)."""
    from django.db.models import Q

    from .formazione_efficacia import aggiungi_mesi
    oggi = oggi or timezone.localdate()
    limite = aggiungi_mesi(oggi, -TrainingSession.MESI_VERIFICA_NC)
    return Q(approvata_il__isnull=False, verifica_nc_esito="", data_fine__lte=limite)


def verifiche_nc_dovute(oggi=None) -> list:
    return list(TrainingSession.objects.filter(q_verifiche_nc_dovute(oggi)).select_related("corso").order_by("data_fine"))
