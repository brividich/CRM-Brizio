"""Percorsi formativi di alcuni mesi: avviare, rendicontare le ore, approvare il MOD.040, verificare le NC.

Regole (scelte dell'utente del 21/12/2026):

- si avvia da una richiesta approvata, oppure in un passo solo dalla Qualità o HR: la richiesta nasce
  da sola, già approvata, così la traccia resta la stessa;
- dura sei mesi, salvo una fine diversa; durante il percorso non si registrano presenze;
- alla fine il tutor (o il responsabile, la Qualità, HR) rendiconta le ore, per mese o solo il totale,
  e assegna i livelli. Chi è in formazione non rendiconta le proprie ore;
- alla chiusura MSM/MSO approva il MOD.040 e le ore vanno a libretto sul corso indicato;
- sei mesi dopo la fine si registra la verifica di assenza NC;
- le edizioni registrate come corsi d'aula senza ore si convertono una per una: l'edizione resta e
  porta al percorso. Il portale non inventa ore: le scrive il tutor.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from ..models import (
    CompetenzaSkm,
    LivelloSkm,
    TrainingCourse,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingLessonAttendance,
)
from ..models_percorsi import PercorsoFormativo as P, PercorsoMese
from ..models_richieste import RichiestaCompetenze as R
from ..models_skillmatrix import ore_testo
from ..models_sessioni import SessioneFormativa as S, SessioneRiga as Riga
from . import mansionario_struttura as mstr
from . import richieste as rq
from . import sessioni as svc
from . import struttura_vista
from .formazione_efficacia import aggiungi_mesi

Errore = svc.SessioneNonValida
GIORNI_PREAVVISO = 30
ORE_MESE_MASSIME = 300


def di(sessione):
    """Il percorso della sessione, o None."""
    return getattr(sessione, "percorso", None)


def nome_di(legacy_id: int) -> str:
    return struttura_vista._nomi([legacy_id]).get(legacy_id) or f"#{legacy_id}"


def _persone(sessione) -> set[int]:
    return {p.legacy_anagrafica_id for p in sessione.partecipanti.all()}


# ── Avviare ─────────────────────────────────────────────────────────────────

def _tutor(persone: set[int], tutor_id, tutor_nome: str) -> tuple[int | None, str]:
    if tutor_id:
        if tutor_id in persone:
            raise Errore("Il tutor non può essere la persona in formazione.")
        if tutor_id not in rq.in_forza():
            raise Errore("Il tutor scelto non è in forza.")
        return tutor_id, nome_di(tutor_id)[:160]
    nome = (tutor_nome or "").strip()[:160]
    if len(nome) < 3:
        raise Errore("Indica il tutor.")
    return None, nome


def _periodo(dal, al) -> tuple[date, date]:
    inizio = svc._data(dal)
    if inizio is None:
        raise Errore("Indica la data di inizio.")
    fine = svc._data(al) or aggiungi_mesi(inizio, P.MESI_DURATA)
    if fine < inizio:
        raise Errore("Il percorso finisce prima di cominciare.")
    return inizio, fine


def motivo_non_imposta(a, sessione) -> str:
    if not a.gestione:
        return "Periodo e tutor li decidono la Qualità o HR."
    if not sessione.aperta:
        return "La sessione è chiusa."
    if sessione.firma_approvatore_il:
        return "La sessione è già firmata."
    if svc.e_linea(sessione):
        return "Un riconoscimento dell'esperienza pregressa non è un percorso."
    return ""


@transaction.atomic
def imposta(a, sessione, *, dal, al=None, tutor_id=None, tutor_nome: str = "", corso_id=None) -> P:
    """Periodo, tutor e corso: crea il percorso o lo cambia. Cambiarlo dopo il rendiconto lo riapre."""
    sessione = S.objects.select_for_update().get(pk=sessione.pk)
    if motivo := motivo_non_imposta(a, sessione):
        raise Errore(motivo)
    inizio, fine = _periodo(dal, al)
    tid, tnome = _tutor(_persone(sessione), tutor_id, tutor_nome)
    corso = TrainingCourse.objects.filter(pk=corso_id).first() if corso_id else None
    p = di(sessione)
    prima = f"{p.dal:%d/%m/%Y} - {p.al:%d/%m/%Y}, tutor {p.tutor_nome}" if p else ""
    riaperto = bool(p and p.rendicontato)
    if p is None:
        p = P(sessione=sessione)
    p.dal, p.al, p.tutor_legacy_id, p.tutor_nome, p.corso = inizio, fine, tid, tnome, corso
    if riaperto:
        p.rendicontato_il, p.rendicontato_da_nome = None, ""
    p.save()
    # Le competenze senza un'altra strada si acquisiscono in affiancamento, nel periodo del percorso.
    for riga in sessione.righe.all():
        if riga.fatta or riga.modalita not in ("", Riga.MODO_AFFIANCAMENTO):
            continue
        riga.modalita, riga.stato = Riga.MODO_AFFIANCAMENTO, Riga.STATO_IN_ACQUISIZIONE
        riga.tutor_nome, riga.dal, riga.al, riga.fine_prevista = tnome, inizio, fine, fine
        riga.save(update_fields=["modalita", "stato", "tutor_nome", "dal", "al", "fine_prevista"])
    if sessione.stato == S.STATO_APERTA:
        sessione.stato = S.STATO_IN_CORSO
        sessione.save(update_fields=["stato"])
    svc._evento(sessione, a, "Percorso modificato" if prima else "Percorso avviato", prima=prima,
                dopo=f"{inizio:%d/%m/%Y} - {fine:%d/%m/%Y}, tutor {tnome}",
                nota=(f"Corso {corso.codice} {corso.titolo}." if corso else "Nessun corso: le ore non andranno a libretto.")
                + (" Il rendiconto va rifatto." if riaperto else ""))
    return p


@transaction.atomic
def avvia(a, *, tipo: str, persona_id, mansione_id=None, competenza_id=None, livello: str = "", motivazione: str = "",
          iscrizione_id=None, **percorso) -> S:
    """Avvio diretto di Qualità o HR: richiesta già approvata, sessione e percorso in un passo solo."""
    if not a.gestione:
        raise Errore("L'avvio diretto è della Qualità e di HR: gli altri passano da «Nuova richiesta».")
    if tipo not in (R.TIPO_AGGIUNTA, R.TIPO_COMPETENZA):
        raise Errore("Scegli mansione o competenza.")
    if a.legacy_id and persona_id == a.legacy_id:
        raise Errore("Nessuno avvia il proprio percorso: serve un'altra persona della Qualità o di HR.")
    iscrizione = None
    if iscrizione_id:
        iscrizione = candidate().filter(pk=iscrizione_id).first()
        if iscrizione is None or iscrizione.legacy_anagrafica_id != persona_id:
            raise Errore("Questa iscrizione non è più da convertire.")
    try:
        richiesta = rq.crea(a, tipo=tipo, persona_id=persona_id, mansione_id=mansione_id, competenza_id=competenza_id,
                            livello=livello, motivazione=motivazione)
        prima = richiesta.get_stato_display()
        nota = "Avvio diretto di un percorso formativo" + (
            f" dall'edizione {iscrizione.sessione.codice_sessione}." if iscrizione else ".")
        richiesta.stato, richiesta.decisa_il, richiesta.nota_decisione = R.STATO_APPROVATA, timezone.now(), nota
        richiesta.deciso_da, richiesta.deciso_da_nome = a.user, (a.nome or "")[:160]
        rq._applica(richiesta, a)
        richiesta.save()
        rq._evento(richiesta, a, "Avvio diretto", prima=prima, dopo=richiesta.get_stato_display(), nota=nota)
    except rq.RichiestaNonValida as exc:
        raise Errore(str(exc)) from exc
    sessione = svc.apri(a, richiesta)
    p = imposta(a, sessione, **percorso)
    if iscrizione is not None:
        p.iscrizione_origine, p.edizione_origine = iscrizione, iscrizione.sessione
        p.save(update_fields=["iscrizione_origine", "edizione_origine"])
        iscrizione.note = f"{iscrizione.note or ''}\nProsegue come percorso formativo {sessione.codice}.".strip()
        campi = ["note", "updated_at"]
        if iscrizione.stato in ("ISCRITTO", "IN_CORSO"):
            iscrizione.stato = "RITIRATO"  # non resta fra le edizioni da chiudere
            campi.append("stato")
        iscrizione.save(update_fields=campi)
        svc._evento(sessione, a, "Convertita da un'edizione", prima=iscrizione.sessione.codice_sessione, dopo=sessione.codice)
    return S.objects.get(pk=sessione.pk)


# ── Rendicontare ────────────────────────────────────────────────────────────

def motivo_non_rendiconta(a, sessione) -> str:
    p = di(sessione)
    if p is None:
        return "La sessione non è un percorso."
    if not sessione.aperta:
        return "La sessione è chiusa."
    if sessione.firma_approvatore_il:
        return "La sessione è già firmata: il rendiconto non cambia più."
    persone = _persone(sessione)
    if a.legacy_id and a.legacy_id in persone:
        return "Le ore non le rendiconta chi è in formazione."
    if a.gestione or persone & set(a.team) or (a.legacy_id and a.legacy_id == p.tutor_legacy_id):
        return ""
    return "Rendicontano il tutor, il responsabile, la Qualità o HR."


def mesi_fra(dal: date, al: date) -> list[date]:
    out, corrente = [], dal.replace(day=1)
    while corrente <= al:
        out.append(corrente)
        corrente = aggiungi_mesi(corrente, 1)
    return out


@transaction.atomic
def rendiconta(a, sessione, *, modo: str, fine, mesi: dict | None = None, ore_totali=None, attivita: str = "",
               livelli: dict | None = None) -> S:
    """Ore, attività e livelli raggiunti. ``mesi``: {«2027-03»: (ore, attività)}; ``livelli``: {riga: livello}."""
    sessione = S.objects.select_for_update().get(pk=sessione.pk)
    if motivo := motivo_non_rendiconta(a, sessione):
        raise Errore(motivo)
    p = di(sessione)
    fine = svc._data(fine)
    if fine is None:
        raise Errore("Indica quando è finito il percorso.")
    if fine < p.dal:
        raise Errore("La fine è prima dell'inizio del percorso.")
    if fine > timezone.localdate():
        raise Errore("Il rendiconto si fa a percorso finito: la data di fine non può essere futura.")
    if modo not in dict(P.MODO_CHOICES):
        raise Errore("Scegli se rendicontare le ore per mese o solo il totale.")
    attivita = (attivita or "").strip()
    righe_mesi = []
    if modo == P.MODO_MESE:
        for primo in mesi_fra(p.dal, fine):
            ore, testo = (mesi or {}).get(f"{primo:%Y-%m}", ("", ""))
            valore = svc._ore(ore) if str(ore or "").strip() not in ("", "0", "0.0", "0,0") else Decimal("0")
            if valore is None or valore < 0:
                raise Errore(f"Ore non valide per {primo:%m/%Y}.")
            if valore > ORE_MESE_MASSIME:
                raise Errore(f"{ore_testo(valore)} ore in {primo:%m/%Y} sono troppe: controlla il numero.")
            righe_mesi.append(PercorsoMese(percorso=p, mese=primo, ore=valore, attivita=(testo or "").strip()[:300]))
        totale = sum((m.ore for m in righe_mesi), Decimal("0"))
        descritto = bool(attivita) or any(m.attivita for m in righe_mesi)
    else:
        totale, descritto = svc._ore(ore_totali) or Decimal("0"), bool(attivita)
        if totale > ORE_MESE_MASSIME * len(mesi_fra(p.dal, fine)):
            raise Errore(f"{ore_testo(totale)} ore sono troppe per il periodo: controlla il numero.")
    if totale <= 0:
        raise Errore("Scrivi le ore svolte.")
    if not descritto:
        raise Errore("Descrivi le attività svolte: vanno nel MOD.040.")

    prima = f"{ore_testo(p.ore_totali)} ore" if p.ore_totali else ""
    p.mesi.all().delete()
    PercorsoMese.objects.bulk_create(righe_mesi)
    p.modo_ore, p.ore_totali, p.attivita, p.fine_effettiva = modo, totale, attivita, fine
    p.rendicontato_il, p.rendicontato_da_nome = timezone.now(), (a.nome or "")[:160]
    p.save()
    svc._evento(sessione, a, "Ore rendicontate", prima=prima, dopo=f"{ore_testo(totale)} ore",
                nota=f"Fino al {fine:%d/%m/%Y}, {p.get_modo_ore_display().lower()}.")

    da_valutare = [r for r in sessione.righe.all()
                   if r.modalita == Riga.MODO_AFFIANCAMENTO and r.stato != Riga.STATO_GIA_PRESENTE]
    for riga in da_valutare:
        livello = (livelli or {}).get(riga.pk) or ""
        if not livello and riga.fatta:
            continue
        svc.valuta(a, riga, modalita=Riga.MODO_AFFIANCAMENTO, livello=livello, nota=riga.nota, tutor_nome=p.tutor_nome,
                   dal=p.dal, al=fine, ore=totale if len(da_valutare) == 1 else None)
    return S.objects.get(pk=sessione.pk)


def righe_ore(p) -> list[dict]:
    """Le ore come le stampa il MOD.040: una riga per mese con ore, o una riga sola."""
    if p.modo_ore == P.MODO_MESE:
        return [{"periodo": f"{m.mese:%m/%Y}", "ore": m.ore, "attivita": m.attivita or p.attivita}
                for m in p.mesi.all() if m.ore]
    if not p.ore_totali:
        return []
    return [{"periodo": f"{p.dal:%d/%m/%Y} - {p.fine_effettiva:%d/%m/%Y}", "ore": p.ore_totali, "attivita": p.attivita}]


# ── MOD.040 e libretto ──────────────────────────────────────────────────────

def motivo_non_approva(a, sessione) -> str:
    """Il MOD.040 del percorso si approva alla chiusura, da MSM/MSO: mai da chi è in formazione."""
    if not a.mod040:
        return "Il MOD.040 lo approva MSM o MSO: approvandolo la sessione si chiude."
    if a.legacy_id and a.legacy_id in _persone(sessione):
        return "Il MOD.040 non lo approva la persona in formazione."
    return ""


def approva(a, p) -> None:
    p.approvato_da, p.approvato_da_nome, p.approvato_il = a.user, (a.nome or "")[:160], timezone.now()
    p.save(update_fields=["approvato_da", "approvato_da_nome", "approvato_il"])


def a_libretto(a, sessione) -> str:
    """Un completamento per persona, con le ore rendicontate. Restituisce la riga di storia."""
    from .formazione_completamento import dopo_completamento

    p = di(sessione)
    corso = p.corso
    if corso is None:
        return "Ore non a libretto: nel percorso non è indicato il corso."
    fatti = 0
    for pid in sorted(_persone(sessione)):
        if TrainingEmployeeRecord.objects.filter(corso=corso, legacy_anagrafica_id=pid,
                                                 data_completamento=p.fine_effettiva).exists():
            continue
        record = TrainingEmployeeRecord.objects.create(
            corso=corso, legacy_anagrafica_id=pid, data_completamento=p.fine_effettiva,
            ore_frequentate=p.ore_totali, idoneo=True, validato_da=a.user, validato_il=timezone.localdate(),
            data_scadenza=aggiungi_mesi(p.fine_effettiva, corso.validita_mesi) if corso.validita_mesi else None,
            note=f"Percorso formativo {sessione.codice}, MOD.040 approvato.",
            course_code_snapshot=corso.codice, course_title_snapshot=corso.titolo, course_version_snapshot=corso.versione,
            plan_code_snapshot=corso.piano.codice if corso.piano_id else "",
            plan_name_snapshot=corso.piano.nome if corso.piano_id else "",
            duration_hours_snapshot=corso.durata_ore_teorica, validity_months_snapshot=corso.validita_mesi,
            session_code_snapshot=sessione.codice, teacher_name_snapshot=p.tutor_nome,
            completion_calculation_snapshot_json={"ore_frequentate": str(p.ore_totali), "rendiconto": p.modo_ore},
        )
        dopo_completamento(record, a.user)
        fatti += 1
    return f"A libretto: {corso.codice} {corso.titolo}, {ore_testo(p.ore_totali)} ore, {fatti} person{'a' if fatti == 1 else 'e'}."


# ── Verifica NC a sei mesi ──────────────────────────────────────────────────

def nc_dovuta(sessione, oggi=None) -> bool:
    p = di(sessione)
    dovuta = p.verifica_nc_dovuta_dal if p else None
    return bool(sessione.stato == S.STATO_POSITIVA and dovuta and not p.verifica_nc_esito
                and dovuta <= (oggi or timezone.localdate()))


def nc_del_periodo(sessione) -> list:
    from .formazione_verifica_nc import nc_nel_periodo

    p = di(sessione)
    return nc_nel_periodo(SimpleNamespace(pk=sessione.pk, data_fine=p.fine_effettiva, MESI_VERIFICA_NC=p.MESI_VERIFICA_NC,
                                          corso=SimpleNamespace(codice=p.corso.codice if p.corso_id else "")))


@transaction.atomic
def verifica_nc(a, sessione, *, esito: str, note: str = "") -> S:
    p = di(S.objects.select_for_update().get(pk=sessione.pk))
    if p is None or not nc_dovuta(p.sessione):
        raise Errore("La verifica NC non è ancora da fare, o è già registrata.")
    if motivo := motivo_non_approva(a, p.sessione):
        raise Errore(motivo if a.mod040 else "La verifica NC del MOD.040 la registra MSM o MSO.")
    note = (note or "").strip()
    if esito not in dict(P.VERIFICA_NC_CHOICES):
        raise Errore("Scegli l'esito della verifica NC.")
    if esito == "NO" and not note:
        raise Errore("Con NC riconducibili alla formazione descrivi l'esito e l'azione decisa.")
    p.verifica_nc_esito, p.verifica_nc_note = esito, note
    p.verifica_nc_il, p.verifica_nc_da_nome = timezone.localdate(), (a.nome or "")[:160]
    p.save(update_fields=["verifica_nc_esito", "verifica_nc_note", "verifica_nc_il", "verifica_nc_da_nome"])
    svc._evento(p.sessione, a, "Verifica NC a 6 mesi", dopo=p.get_verifica_nc_esito_display(), nota=note)
    return p.sessione


# ── Edizioni da convertire ──────────────────────────────────────────────────

def candidate():
    """Iscrizioni senza ore né completamento in edizioni di una o due persone: percorsi registrati come aula."""
    piccole = (TrainingEnrollment.objects.values("sessione_id").annotate(n=Count("pk")).filter(n__lte=2)
               .values("sessione_id"))
    con_presenze = TrainingLessonAttendance.objects.filter(
        lezione__sessione_id__in=piccole).values("lezione__sessione_id")
    return (TrainingEnrollment.objects.select_related("sessione__corso", "sessione__docente", "sessione__docente_ente")
            .filter(sessione_id__in=piccole, sessione__modalita="IN_SEDE", sessione__data_inizio__lte=timezone.localdate(),
                    ore_frequentate=0, record_completamento__isnull=True, percorsi__isnull=True)
            .filter(Q(stato="ASSENTE") | Q(stato__in=("ISCRITTO", "IN_CORSO"), sessione__lezioni__isnull=True))
            .exclude(sessione__stato="ANNULLATA").exclude(sessione_id__in=con_presenze)
            .order_by("-sessione__data_inizio", "pk"))


_PAROLE_CORSO = re.compile(r"\b(corso|formazione|affiancamento|passaggio|addetto|addetta)\b", re.I)


def _mansione_proposta(titolo: str, mansioni) -> int | None:
    """La mansione il cui nome coincide col titolo del corso senza «Formazione…»; None se non è una sola."""
    chiave = " ".join(re.sub(r"[^\w ]", " ", _PAROLE_CORSO.sub(" ", titolo or "")).casefold().split())
    if len(chiave) < 3:
        return None
    trovate = [m for m in mansioni if chiave in " ".join(re.sub(r"[^\w ]", " ", m.nome).casefold().split())]
    return trovate[0].pk if len(trovate) == 1 else None


def mansioni_attive() -> list:
    return sorted(CompetenzaSkm.objects.filter(tipo__in=mstr.TIPI_MANSIONE, attiva=True), key=lambda m: m.nome.casefold())


def da_convertire(mansioni=None) -> list[dict]:
    """Le candidate di chi è in forza, con i valori proposti per il modulo «Nuovo percorso formativo»."""
    mansioni = mansioni_attive() if mansioni is None else mansioni
    forza = rq.in_forza()
    elenco = [i for i in candidate() if i.legacy_anagrafica_id in forza]
    nomi = struttura_vista._nomi(sorted({i.legacy_anagrafica_id for i in elenco}))
    out = []
    for i in elenco:
        e = i.sessione
        lunga = (e.data_fine - e.data_inizio).days > 31
        out.append({
            "i": i, "e": e, "persona": nomi.get(i.legacy_anagrafica_id) or f"#{i.legacy_anagrafica_id}", "lunga": lunga,
            "dati": {"iscrizione": i.pk, "persona": i.legacy_anagrafica_id, "corso": e.corso_id,
                     "mansione": _mansione_proposta(e.corso.titolo, mansioni) or "",
                     "dal": f"{e.data_inizio:%Y-%m-%d}",
                     "al": f"{e.data_fine if lunga else aggiungi_mesi(e.data_inizio, P.MESI_DURATA):%Y-%m-%d}",
                     "tutor_nome": e.docente_nome or (e.docente.nome if e.docente_id else ""),
                     "titolo": f"{e.codice_sessione} · {e.corso.titolo}"},
        })
    return out


def livelli() -> list[tuple[str, str]]:
    return list(LivelloSkm.choices)


# ── Promemoria ──────────────────────────────────────────────────────────────

def promemoria(sessione, oggi: date) -> dict | None:
    """Fine vicina o passata senza rendiconto: 30, 14, 7, 1 giorni prima, il giorno stesso, poi ogni settimana."""
    from core.notifiche import giorno_di_promemoria

    p = di(sessione)
    giorni = (p.al - oggi).days
    if not giorno_di_promemoria(giorni, GIORNI_PREAVVISO):
        return None
    quando = f"finisce il {p.al:%d/%m/%Y}" if giorni >= 0 else f"doveva finire il {p.al:%d/%m/%Y}"
    return {"sessione": sessione, "a": svc.chi_tocca(sessione), "tipo": "rendiconto",
            "testo": f"{sessione.codice}: il percorso formativo {quando}. Rendiconta le ore e i livelli, oppure chiedi "
                     "alla Qualità di spostare la fine."}


def promemoria_nc(oggi: date) -> list[dict]:
    """Verifiche NC arrivate a scadenza: il primo giorno e poi ogni 30, a chi ha il ruolo MSO."""
    out = []
    chiusi = (S.objects.filter(stato=S.STATO_POSITIVA, percorso__fine_effettiva__isnull=False, percorso__verifica_nc_esito="")
              .select_related("percorso", "richiesta"))
    for s in chiusi:
        if nc_dovuta(s, oggi) and (oggi - s.percorso.verifica_nc_dovuta_dal).days % 30 == 0:
            out.append({"sessione": s, "a": set(rq.titolari(rq.SIGLA_COMPETENZE)), "tipo": "nc",
                        "testo": f"{s.codice}: sono passati 6 mesi, registra la verifica di assenza NC del MOD.040."})
    return out
