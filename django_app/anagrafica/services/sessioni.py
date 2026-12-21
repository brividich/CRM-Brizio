"""Sessioni formative: aprire, valutare competenza per competenza, firmare, chiudere.

Specifica della Qualità v1.0 (23/11/2026):

- la sessione la apre la Qualità o HR («gestione») su una richiesta approvata che la prevede
  (assegnazione di mansione o acquisizione di competenza); una richiesta, una sessione;
- le righe nascono dalle competenze della mansione con il loro livello minimo; quelle che la
  persona ha già a quel livello entrano «già presenti» e non vanno rivalutate. La matrice C→M della
  specifica non esiste ancora: vale il livello minimo di ogni competenza;
- valuta il responsabile della persona, oppure la Qualità o HR;
- la modalità di una riga, una volta scelta, cambia solo verso C (corso), e il cambio resta scritto;
- si chiude quando ogni riga è fatta e ci sono le due firme: chi ha il ruolo che ha approvato (RDD
  per le mansioni, MSO per le competenze; con righe in apprendimento conferma di aver visto i
  MOD.040) e la persona, nel portale oppure su carta registrata da Qualità o HR;
- ogni riga ha la sua fine prevista: passata senza valutazione, riga e sessione sono «in ritardo»
  (solo a video, nessuna mail);
- una riga valutata positiva scrive subito il livello di quella competenza nella skill matrix
  (scelta del 10/12/2026): un corso di una settimana non aspetta un apprendimento di sei mesi;
- alla chiusura, in una transazione: livello della mansione (per le assegnazioni), competenze non
  ancora scritte, richiesta evasa, registro. Chiusa negativa: serve il motivo; la mansione non
  cambia, le competenze già acquisite restano.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ..models import (
    AbilitazioneMacchina,
    AbilitazioneMacchinaStorico,
    AbilitazioneMacchinaVoce,
    LivelloSkm,
    TrainingCourse,
    TrainingEnrollment,
    TrainingSession,
    ValutazioneCompetenzaStorico,
    ordinale_livello,
)
from ..models_richieste import ContatoreRichieste, RichiestaCompetenze
from ..models_skillmatrix import SkillMatrixConfig, ore_testo
from ..models_sessioni import ContatoreMatricola, SessioneEvento, SessioneFormativa, SessionePartecipante, SessioneRiga
from . import competenze_catalogo, struttura_vista
from . import mansionario_competenze as mc
from . import richieste as rq

S, Riga, R, Part = SessioneFormativa, SessioneRiga, RichiestaCompetenze, SessionePartecipante
LIVELLI = [c for c, _ in LivelloSkm.choices]


class SessioneNonValida(ValueError):
    """Errore da mostrare a chi sta lavorando sulla sessione."""


def _evento(sessione: S, a, azione: str, *, riga=None, prima: str = "", dopo: str = "", nota: str = "") -> None:
    SessioneEvento.objects.create(sessione=sessione, riga=riga, utente=a.user, utente_nome=(a.nome or "")[:160],
                                  azione=azione, prima=(prima or "")[:160], dopo=(dopo or "")[:160], nota=nota or "")


def _nuovo_codice() -> str:
    anno = timezone.localdate().year
    ContatoreRichieste.objects.get_or_create(prefisso="SF", anno=anno)
    contatore = ContatoreRichieste.objects.select_for_update().get(prefisso="SF", anno=anno)
    contatore.ultimo += 1
    contatore.save(update_fields=["ultimo"])
    return f"SF-{anno}-{contatore.ultimo:04d}"


def _basta(livello: str, richiesto: str) -> bool:
    return bool(livello) and ordinale_livello(livello) >= ordinale_livello(richiesto)


# ═══════════════════════════════════════════════════════════════════════════
# Aprire
# ═══════════════════════════════════════════════════════════════════════════

def mansioni_senza_competenze(richieste) -> set[int]:
    """Pk delle richieste di assegnazione la cui mansione non ha competenze richieste attive.

    Una sessione aperta su una di queste nasce senza righe da valutare: si chiude con le sole firme.
    """
    from ..models import VoceMacchinaCatalogo

    assegnazioni = [r for r in richieste if r.tipo == R.TIPO_AGGIUNTA and r.mansione_id]
    if not assegnazioni:
        return set()
    con = set(VoceMacchinaCatalogo.objects.filter(mansione_id__in={r.mansione_id for r in assegnazioni}, attiva=True)
              .values_list("mansione_id", flat=True))
    return {r.pk for r in assegnazioni if r.mansione_id not in con}


def avviso_apertura(richiesta: R) -> str:
    """Avviso prima di aprire la sessione; '' se la sessione avrà righe da valutare."""
    if richiesta.pk not in mansioni_senza_competenze([richiesta]):
        return ""
    return (f"La mansione «{richiesta.mansione.nome}» non ha competenze richieste: la sessione nascerebbe senza "
            "righe da valutare e si chiuderebbe con le sole firme. Aggiungile prima in Mansionario, "
            "scheda «Competenze richieste».")


def motivo_non_apre(a, richiesta: R) -> str:
    """Perché questo attore non può aprire la sessione; '' se può."""
    if richiesta.senza_sessione:
        return "Sospensione e rimozione non hanno sessione formativa."
    if richiesta.stato != R.STATO_APPROVATA:
        return "La sessione si apre su una richiesta approvata."
    if S.objects.filter(richiesta=richiesta).exists():
        return "La sessione di questa richiesta è già aperta."
    if not a.gestione:
        return "La sessione la aprono la Qualità o HR."
    return ""


def _righe_nuove(richiesta: R) -> list[dict]:
    persona = richiesta.legacy_anagrafica_id
    if richiesta.tipo == R.TIPO_COMPETENZA:
        # Una riga per ogni partecipante: le valutazioni restano per persona.
        c, out = richiesta.competenza, []
        for pid in richiesta.persone_ids:
            oggi = (competenze_catalogo.livelli_noti(pid).get(c.pk) or {}).get("livello", "")
            out.append({"persona": pid, "catalogo_id": c.pk, "competenza_nome": c.nome[:150],
                        "livello_richiesto": richiesta.livello, "livello_oggi": oggi, "area_id": None})
        return out
    mansione = richiesta.mansione
    voci = list(mc.competenze(mansione))
    out = []
    for persona in richiesta.persone_ids:  # in gruppo: le stesse competenze per ogni persona
        noti = competenze_catalogo.livelli_noti(persona)
        ab = rq.abilitazione(mansione, persona)
        suoi = {v.voce_id: v.livello for v in ab.voci.all()} if ab is not None else {}
        for voce in voci:
            oggi = suoi.get(voce.pk) or ""
            if not oggi and voce.catalogo_id:
                oggi = (noti.get(voce.catalogo_id) or {}).get("livello", "")
            out.append({"persona": persona, "voce": voce, "catalogo_id": voce.catalogo_id,
                        "competenza_nome": voce.nome[:150], "livello_richiesto": voce.livello_minimo,
                        "livello_oggi": oggi or "", "area_id": mansione.area_id})
    return out


@transaction.atomic
def apri(a, richiesta: R) -> S:
    richiesta = R.objects.select_for_update().get(pk=richiesta.pk)
    motivo = motivo_non_apre(a, richiesta)
    if motivo:
        raise SessioneNonValida(motivo)
    sessione = S.objects.create(codice=_nuovo_codice(), richiesta=richiesta, aperta_da=a.user,
                                aperta_da_nome=(a.nome or "")[:160])
    for pid in richiesta.persone_ids:
        Part.objects.create(sessione=sessione, legacy_anagrafica_id=pid)
    gia = col_percorso = 0
    for i, dati in enumerate(_righe_nuove(richiesta)):
        presente = _basta(dati["livello_oggi"], dati["livello_richiesto"])
        gia += presente
        riga = Riga.objects.create(
            sessione=sessione, legacy_anagrafica_id=dati["persona"], ordine=i,
            voce=dati.get("voce"), catalogo_id=dati.get("catalogo_id"),
            competenza_nome=dati["competenza_nome"], area_id=dati.get("area_id"),
            livello_richiesto=dati["livello_richiesto"], livello_oggi=dati["livello_oggi"],
            stato=Riga.STATO_GIA_PRESENTE if presente else Riga.STATO_DA_ASSEGNARE,
            livello_raggiunto=dati["livello_oggi"] if presente else "",
        )
        if not presente and riga.voce_id and riga.voce.corso_id:
            # Corso richiesto già completato dalla persona: l'edizione entra subito nella riga.
            _collega_edizione(riga, attore_nome=a.nome or "")
        if not presente and riga.voce_id and riga.voce.giorni_previsti and not riga.fatta and not riga.fine_prevista:
            # Percorso della mansione: la fine prevista nasce con la sessione (l'edizione, se c'è, ha già deciso).
            riga.fine_prevista = timezone.localdate() + timedelta(days=riga.voce.giorni_previsti)
            riga.save(update_fields=["fine_prevista"])
            col_percorso += 1
    _evento(sessione, a, "Sessione aperta", dopo=sessione.get_stato_display(),
            nota=f"Dalla richiesta {richiesta.codice}. Competenze già presenti: {gia}."
                 + (f" Fine prevista dal percorso della mansione: {col_percorso}." if col_percorso else ""))
    rq._evento(richiesta, a, "Sessione formativa aperta", dopo=sessione.codice)
    return sessione


# ═══════════════════════════════════════════════════════════════════════════
# Linea di partenza: l'esperienza di chi è già in azienda riconosciuta come pregressa
# ═══════════════════════════════════════════════════════════════════════════
DESCRIZIONE_LINEA = "Esperienza pregressa riconosciuta alla linea di partenza"


def _righe_linea(persona: int) -> list[dict]:
    """Le competenze delle mansioni attive della persona con il livello che ha oggi nel portale ('' se non c'è)."""
    noti = competenze_catalogo.livelli_noti(persona)
    out, viste = [], set()
    abilitazioni = (AbilitazioneMacchina.objects
                    .filter(legacy_anagrafica_id=persona, in_lista=True, competenza__isnull=False,
                            stato=AbilitazioneMacchina.STATO_ATTIVA)
                    .select_related("competenza").prefetch_related("voci").order_by("competenza__display"))
    for ab in abilitazioni:
        suoi = {v.voce_id: v.livello for v in ab.voci.all()}
        for voce in mc.competenze(ab.competenza):
            if voce.pk in viste:
                continue
            viste.add(voce.pk)
            oggi = suoi.get(voce.pk) or ""
            if not oggi and voce.catalogo_id:
                oggi = (noti.get(voce.catalogo_id) or {}).get("livello", "")
            out.append({"persona": persona, "voce": voce, "catalogo_id": voce.catalogo_id,
                        "competenza_nome": voce.nome[:150], "livello_richiesto": voce.livello_minimo,
                        "livello_oggi": oggi or "", "area_id": ab.competenza.area_id, "mansione": ab.competenza.nome})
    return out


def con_linea(persone) -> set[int]:
    """Chi ha già la sua linea di partenza (aperta o chiusa positiva): non se ne traccia un'altra."""
    return set(S.objects.filter(richiesta__tipo=R.TIPO_LINEA, richiesta__legacy_anagrafica_id__in=list(persone))
               .exclude(stato=S.STATO_NEGATIVA).values_list("richiesta__legacy_anagrafica_id", flat=True))


def anteprima_linea(persone) -> list[dict]:
    """Che cosa nascerebbe tracciando la linea per queste persone: una voce per persona, niente viene scritto."""
    persone = sorted(set(persone) & rq.in_forza())
    gia = con_linea(persone)
    nomi = struttura_vista._nomi(persone)
    out = []
    for pid in persone:
        righe_ = [] if pid in gia else _righe_linea(pid)
        out.append({"id": pid, "nome": nomi.get(pid) or f"#{pid}", "gia": pid in gia,
                    "mansioni": len({r["mansione"] for r in righe_}), "competenze": len(righe_),
                    "con_livello": sum(1 for r in righe_ if r["livello_oggi"]),
                    "senza_livello": sum(1 for r in righe_ if not r["livello_oggi"]),
                    "nasce": pid not in gia and bool(righe_)})
    out.sort(key=lambda x: x["nome"].casefold())
    return out


@transaction.atomic
def traccia_linea(a, persone) -> list[S]:
    """Apre per ogni persona la sessione «Esperienza pregressa» con le competenze di oggi, da confermare."""
    if not a.gestione:
        raise SessioneNonValida("La linea di partenza la tracciano la Qualità o HR.")
    oggi = timezone.localdate()
    aperte = []
    for voce in anteprima_linea(persone):
        if not voce["nasce"]:
            continue
        pid = voce["id"]
        richiesta = R.objects.create(
            codice=rq._nuovo_codice(R.TIPO_LINEA), tipo=R.TIPO_LINEA, stato=R.STATO_APPROVATA, legacy_anagrafica_id=pid,
            motivazione=f"Linea di partenza del {oggi:%d/%m/%Y}: l'esperienza maturata fin qui è riconosciuta come pregressa.",
            richiedente=a.user, richiedente_legacy_id=a.legacy_id, richiedente_nome=(a.nome or "")[:160],
            deciso_da=a.user, deciso_da_nome=(a.nome or "")[:160], decisa_il=timezone.now())
        sessione = S.objects.create(codice=_nuovo_codice(), richiesta=richiesta, aperta_da=a.user,
                                    aperta_da_nome=(a.nome or "")[:160])
        for i, dati in enumerate(_righe_linea(pid)):
            Riga.objects.create(
                sessione=sessione, legacy_anagrafica_id=pid, ordine=i, voce=dati["voce"], catalogo_id=dati["catalogo_id"],
                competenza_nome=dati["competenza_nome"], area_id=dati["area_id"],
                livello_richiesto=dati["livello_richiesto"], livello_oggi=dati["livello_oggi"],
                stato=Riga.STATO_DA_ASSEGNARE)
        _evento(sessione, a, "Sessione aperta", dopo=sessione.get_stato_display(),
                nota=f"Linea di partenza: {voce['competenze']} competenze, {voce['con_livello']} con un livello già nel portale.")
        aperte.append(sessione)
    return aperte


def da_confermare_linea(a, sessione: S) -> list[Riga]:
    """Le righe della linea che questo attore può confermare in un colpo: hanno già un livello nel portale."""
    if not e_linea(sessione) or not sessione.aperta or sessione.firma_approvatore_il:
        return []
    return [r for r in sessione.righe.all()
            if r.stato == Riga.STATO_DA_ASSEGNARE and r.livello_oggi and (a.gestione or r.legacy_anagrafica_id in a.team)]


def conferma_linea(a, sessione: S) -> tuple[int, list[str]]:
    """Conferma come pregressa, al livello di oggi, tutte le righe che ne hanno uno. Le altre le scrive il responsabile."""
    oggi = timezone.localdate()
    fatte, errori = 0, []
    for riga in da_confermare_linea(a, sessione):
        try:
            with transaction.atomic():
                valuta(a, riga, modalita=Riga.MODO_PREGRESSA, livello=riga.livello_oggi,
                       descrizione=DESCRIZIONE_LINEA, data_verifica=oggi)
            fatte += 1
        except SessioneNonValida as exc:
            errori.append(f"{riga.competenza_nome}: {exc}")
    return fatte, errori


# ═══════════════════════════════════════════════════════════════════════════
# Valutare
# ═══════════════════════════════════════════════════════════════════════════

def motivo_non_valuta(a, riga: Riga) -> str:
    if not riga.sessione.aperta:
        return "La sessione è chiusa."
    if riga.stato == Riga.STATO_GIA_PRESENTE:
        return "La competenza è già presente: non va rivalutata."
    if riga.sessione.firma_approvatore_il:
        return "La sessione è già firmata: le righe non cambiano più."
    if a.gestione or riga.legacy_anagrafica_id in a.team:
        return ""
    if riga.modalita == Riga.MODO_AFFIANCAMENTO and e_tutor(a, riga.sessione):
        return ""
    return "Valuta il responsabile della persona, la Qualità o HR."


def e_tutor(a, sessione: S) -> bool:
    p = getattr(sessione, "percorso", None)
    return bool(p and a.legacy_id and p.tutor_legacy_id == a.legacy_id)


def manca_rendiconto(sessione: S) -> bool:
    """Percorso di alcuni mesi con le ore ancora da rendicontare: fino ad allora non si firma."""
    p = getattr(sessione, "percorso", None)
    return bool(p) and not p.rendicontato


def edizioni_persona(persona_id: int) -> list[dict]:
    """Le edizioni dei corsi a cui la persona è iscritta, le più recenti prima, per la modalità «Corso»."""
    out = []
    for i in (TrainingEnrollment.objects.filter(legacy_anagrafica_id=persona_id)
              .select_related("sessione__corso").order_by("-sessione__data_inizio")[:50]):
        e = i.sessione
        esito = i.get_stato_display() + (" · idoneo" if i.idoneo else " · non idoneo" if i.idoneo is False else "")
        out.append({"id": e.pk, "testo": f"{e.corso.codice} · {e.corso.titolo} · {e.data_inizio:%d/%m/%Y} · {esito}"})
    return out


def edizioni_partecipanti(persone_ids) -> list[dict]:
    """Le edizioni di ogni persona della sessione: nel modale «Valuta» si vedono solo quelle della persona della riga."""
    return [{**e, "persona": pid} for pid in dict.fromkeys(i for i in persone_ids if i) for e in edizioni_persona(pid)]


def _da_edizione(riga: Riga, edizione_id) -> None:
    """Corso, data, docente ed esito presi dall'edizione a cui la persona è iscritta."""
    edizione = TrainingSession.objects.select_related("corso").filter(pk=edizione_id).first()
    iscrizione = TrainingEnrollment.objects.filter(sessione=edizione, legacy_anagrafica_id=riga.legacy_anagrafica_id).first()         if edizione else None
    if iscrizione is None:
        raise SessioneNonValida("La persona non è iscritta a questa edizione del corso.")
    from .formazione_completamento import completamento_valido

    # «Attestato» solo se il completamento valido (idoneo, non scaduto) viene da questa edizione.
    valido = completamento_valido(edizione.corso, riga.legacy_anagrafica_id)
    if valido is not None and valido.enrollment_id != iscrizione.pk and valido.sessione_id != edizione.pk:
        valido = None
    riga.edizione, riga.corso = edizione, edizione.corso
    riga.data_corso = (riga.data_corso or (valido.data_completamento if valido else None)
                       or iscrizione.data_completamento or edizione.data_fine)
    if not riga.docente_ente:
        riga.docente_ente = (getattr(edizione, "erogatore_display", "") or "")[:200]
    if not riga.verifica and valido is not None:
        riga.verifica = Riga.VERIFICA_ATTESTATO
    if not riga.fine_prevista:
        riga.fine_prevista = edizione.data_fine


# ═══════════════════════════════════════════════════════════════════════════
# Corso richiesto e requisito formale (stesse regole della matrice del Mansionario)
# ═══════════════════════════════════════════════════════════════════════════

# Senza il requisito formale della competenza (corso, qualifica, processo qualificato MOD.128)
# la persona non supera «I – in formazione»: vale nella matrice e quindi anche qui.
LIVELLO_TETTO = LivelloSkm.IN_FORMAZIONE


def corso_richiesto(riga: Riga):
    """Il «Corso richiesto» della competenza della mansione (``VoceMacchinaCatalogo.corso``), se c'è."""
    return riga.voce.corso if riga.voce_id and riga.voce.corso_id else None


def _iscrizione_completata(persona_id: int, corso_id: int):
    """L'iscrizione dell'edizione da cui viene il completamento valido della persona per il corso
    (regola unica ``completamento_valido``: idoneo e non scaduto); None se il completamento valido
    non viene da un'edizione o non c'è."""
    from .formazione_completamento import completamento_valido

    corso = TrainingCourse.objects.filter(pk=corso_id).first()
    rec = completamento_valido(corso, persona_id) if corso is not None else None
    if rec is None:
        return None
    qs = TrainingEnrollment.objects.filter(legacy_anagrafica_id=persona_id, sessione__corso_id=corso_id)
    if rec.enrollment_id:
        qs = qs.filter(pk=rec.enrollment_id)
    elif rec.sessione_id:
        qs = qs.filter(sessione_id=rec.sessione_id)
    else:
        return None
    return qs.select_related("sessione").first()


def iscrizione_proposta(persona_id: int, corso_id: int):
    """Iscrizione da proporre nella riga: l'edizione del completamento valido, altrimenti l'ultima
    edizione (non annullata) a cui è ancora iscritta."""
    return _iscrizione_completata(persona_id, corso_id) or (
        TrainingEnrollment.objects.filter(legacy_anagrafica_id=persona_id, sessione__corso_id=corso_id,
                                          stato__in=("ISCRITTO", "IN_CORSO"))
        .exclude(sessione__stato="ANNULLATA")
        .select_related("sessione").order_by("-sessione__data_inizio", "-pk").first())


def _da_record(riga: Riga, record) -> None:
    """Corso, data, docente ed esito presi dal completamento a libretto (anche senza edizione:
    e-learning, link aperto, completamento diretto, import)."""
    corso = record.corso
    riga.corso = corso
    if record.sessione_id:
        riga.edizione = record.sessione
    riga.data_corso = record.data_completamento
    if not riga.docente_ente:
        erogatore = getattr(record.sessione, "erogatore_display", "") if record.sessione_id else ""
        if not erogatore and getattr(corso, "ente_formativo_id", None):
            erogatore = str(corso.ente_formativo)
        riga.docente_ente = (erogatore or "")[:200]
    if not riga.verifica and record.idoneo:
        riga.verifica = Riga.VERIFICA_ATTESTATO


def _collega_edizione(riga: Riga, *, attore_nome: str = "", iscrizione=None, record=None) -> bool:
    """Collega alla riga il corso richiesto completato: corso, data, docente e verifica «Attestato».

    «Completato» è la regola unica ``completamento_valido``: un completamento idoneo e non scaduto,
    da qualunque strada (aula, lezione online, e-learning, link aperto, import). Se il completamento
    viene da un'edizione, si collega l'edizione; altrimenti i dati vengono dal completamento.
    Un'iscrizione passata esplicitamente (aula appena chiusa) vale come prima.

    Modalità e livello restano a chi valuta: la riga diventa solo pronta da valutare.
    """
    corso = corso_richiesto(riga)
    s = riga.sessione
    if (corso is None or riga.edizione_id or riga.fatta or riga.modalita not in ("", Riga.MODO_CORSO)
            or not s.aperta or s.firma_approvatore_il):
        return False
    if iscrizione is None:
        from .formazione_completamento import completamento_valido, record_valido
        if record is not None and record.corso_id == corso.pk:
            record = record if record_valido(record) else None
        else:
            record = completamento_valido(corso, riga.legacy_anagrafica_id)
        if record is None:
            return False
        if record.enrollment_id and TrainingEnrollment.objects.filter(
                pk=record.enrollment_id, sessione__corso_id=corso.pk).exists():
            iscrizione = record.enrollment
            riga.data_corso = record.data_completamento
    if iscrizione is not None:
        _da_edizione(riga, iscrizione.sessione_id)
    else:
        if riga.corso_id == corso.pk and riga.data_corso == record.data_completamento:
            return False  # già collegato a questo completamento
        _da_record(riga, record)
    riga.save()
    if riga.edizione_id:
        dopo = riga.edizione.codice_sessione
    else:
        dopo = f"completato il {riga.data_corso:%d/%m/%Y}" if riga.data_corso else ""
    SessioneEvento.objects.create(
        sessione=s, riga=riga, utente=None, utente_nome=(attore_nome or "Portale")[:160], azione="Edizione collegata",
        dopo=(dopo or "")[:160],
        nota=f"{riga.competenza_nome}: corso richiesto «{corso.titolo}» completato. Pronta da valutare.")
    return True


def collega_completamento(record) -> int:
    """Completamento a libretto idoneo (qualunque strada): entra nelle righe aperte che chiedono quel corso."""
    from .formazione_completamento import record_valido

    if not record_valido(record):
        return 0
    righe = (Riga.objects.filter(legacy_anagrafica_id=record.legacy_anagrafica_id, voce__corso_id=record.corso_id,
                                 edizione__isnull=True, sessione__stato__in=S.STATI_APERTI,
                                 sessione__firma_approvatore_il__isnull=True)
             .exclude(stato__in=Riga.STATI_FATTI).select_related("sessione", "voce__corso"))
    return sum(_collega_edizione(r, record=record) for r in righe)


def collega_edizioni_completate(iscrizione) -> int:
    """Iscrizione completata: l'edizione entra nelle righe aperte che chiedono quel corso. Quante righe."""
    if iscrizione.stato != "COMPLETATO" or iscrizione.idoneo is False:
        return 0
    corso_id = TrainingSession.objects.filter(pk=iscrizione.sessione_id).values_list("corso_id", flat=True).first()
    if not corso_id:
        return 0
    righe = (Riga.objects.filter(legacy_anagrafica_id=iscrizione.legacy_anagrafica_id, voce__corso_id=corso_id,
                                 edizione__isnull=True, sessione__stato__in=S.STATI_APERTI,
                                 sessione__firma_approvatore_il__isnull=True)
             .exclude(stato__in=Riga.STATI_FATTI).select_related("sessione", "voce__corso"))
    return sum(_collega_edizione(r, iscrizione=iscrizione) for r in righe)


def requisiti_mancanti(righe) -> dict[int, dict]:
    """``riga.pk`` → requisito formale che manca alla persona su quella competenza.

    ``{"testo": "corso «…»", "corso": TrainingCourse | None}``: ``corso`` c'è quando a mancare è il corso
    richiesto (serve a «Iscrivi a un'edizione»). Stessa classe ``Requisiti`` della matrice, quindi lo stesso esito.
    """
    con_voce = [r for r in righe if r.voce_id]
    if not con_voce:
        return {}
    req = mc.Requisiti({r.legacy_anagrafica_id for r in con_voce}, {r.voce for r in con_voce})
    out = {}
    for r in con_voce:
        testo = req.mancante(r.voce, r.legacy_anagrafica_id)
        if testo:
            corso_manca = bool(r.voce.corso_id) and (r.legacy_anagrafica_id, r.voce.corso_id) not in req.corsi_ok
            out[r.pk] = {"testo": testo, "corso": r.voce.corso if corso_manca else None}
    return out


def oltre_tetto(livello: str) -> bool:
    return bool(livello) and ordinale_livello(livello) > ordinale_livello(LIVELLO_TETTO)


def _testo_tetto(nome: str, requisito: str) -> str:
    return (f"«{nome}»: manca il requisito formale ({requisito}). Senza, la competenza resta al massimo a "
            "«I – in formazione»: scegli I oppure completa prima il requisito.")


def righe_senza_requisito(sessione: S) -> list[tuple[Riga, str]]:
    """Righe valutate positive oltre «I» a cui oggi manca il requisito formale (es. corso scaduto nel frattempo)."""
    righe = [r for r in sessione.righe.filter(stato=Riga.STATO_POSITIVA, voce__isnull=False)
             .select_related("voce__corso", "voce__qualifica", "voce__processo_mpq") if oltre_tetto(r.livello_raggiunto)]
    manca = requisiti_mancanti(righe)
    return [(r, manca[r.pk]["testo"]) for r in righe if r.pk in manca]


def _motivo_requisiti(sessione: S) -> str:
    bloccate = righe_senza_requisito(sessione)
    if not bloccate:
        return ""
    riga, testo = bloccate[0]
    altre = f" (e altre {len(bloccate) - 1})" if len(bloccate) > 1 else ""
    return f"«{riga.competenza_nome}»{altre}: manca il requisito formale ({testo}). Rivaluta a I o completa il requisito."


def in_corso_per_mansione(mansione_id: int) -> dict[int, list[dict]]:
    """Persona → richieste di assegnazione aperte e sessioni formative in corso per questa mansione."""
    from django.urls import reverse

    out: dict[int, list[dict]] = {}
    con_sessione = set()
    for s in (S.objects.filter(richiesta__mansione_id=mansione_id, richiesta__tipo=R.TIPO_AGGIUNTA,
                               stato__in=S.STATI_APERTI).select_related("richiesta").order_by("-aperta_il")):
        con_sessione.add(s.richiesta_id)
        out.setdefault(s.richiesta.legacy_anagrafica_id, []).append({
            "testo": f"Sessione formativa {s.codice}: {s.get_stato_display().lower()}",
            "url": reverse("anagrafica:sessione", args=[s.pk])})
    for r in (R.objects.filter(mansione_id=mansione_id, tipo=R.TIPO_AGGIUNTA, stato__in=R.STATI_APERTI)
              .exclude(pk__in=con_sessione).order_by("-pk")):
        testo = (f"Richiesta {r.codice} in approvazione" if r.stato == R.STATO_IN_APPROVAZIONE
                 else f"Richiesta {r.codice} approvata: sessione formativa da aprire")
        out.setdefault(r.legacy_anagrafica_id, []).append({"testo": testo,
                                                           "url": reverse("anagrafica:richiesta", args=[r.pk])})
    return out


def attese_corso_per_mansione(mansione_id: int) -> dict[int, list[int]]:
    """``corso_id`` → persone con una sessione formativa aperta su questa mansione che aspettano quel corso richiesto."""
    righe = list(Riga.objects.filter(sessione__richiesta__mansione_id=mansione_id, sessione__stato__in=S.STATI_APERTI,
                                     voce__corso__isnull=False).exclude(stato__in=Riga.STATI_FATTI)
                 .select_related("voce__corso", "voce__qualifica", "voce__processo_mpq"))
    manca = requisiti_mancanti(righe)
    out: dict[int, list[int]] = {}
    for r in righe:
        if (manca.get(r.pk) or {}).get("corso") is not None and r.legacy_anagrafica_id not in out.get(r.voce.corso_id, []):
            out.setdefault(r.voce.corso_id, []).append(r.legacy_anagrafica_id)
    return out


def _data(valore) -> date | None:
    if isinstance(valore, date):
        return valore
    testo = (valore or "").strip()
    if not testo:
        return None
    try:
        return date.fromisoformat(testo)
    except ValueError as exc:
        raise SessioneNonValida(f"Data non valida: {testo}.") from exc


def _ore(valore) -> Decimal | None:
    testo = str(valore or "").strip().replace(",", ".")
    if not testo:
        return None
    try:
        ore = Decimal(testo)
    except InvalidOperation as exc:
        raise SessioneNonValida("Ore non valide.") from exc
    if ore <= 0:
        raise SessioneNonValida("Le ore devono essere più di zero.")
    return ore.quantize(Decimal("0.1"))


@transaction.atomic
def valuta(a, riga: Riga, *, modalita: str, livello: str = "", nota: str = "", conferma_cambio: bool = False,
           descrizione: str = "", data_verifica=None, tutor_nome: str = "", dal=None, al=None, ore=None,
           registro=None, corso_id=None, docente_ente: str = "", data_corso=None, verifica: str = "",
           edizione_id=None, fine_prevista=None) -> Riga:
    """Scrive modalità ed evidenza della riga. Con un livello è una valutazione; senza, la riga resta in acquisizione."""
    riga = Riga.objects.select_for_update().select_related("sessione__richiesta").get(pk=riga.pk)
    motivo = motivo_non_valuta(a, riga)
    if motivo:
        raise SessioneNonValida(motivo)
    modalita = (modalita or "").strip().upper()
    livello = (livello or "").strip().upper()
    if modalita not in dict(Riga.MODO_CHOICES):
        raise SessioneNonValida("Scegli la modalità: pregressa, apprendimento o corso.")
    if livello and livello not in LIVELLI:
        raise SessioneNonValida("Livello non valido.")
    prima_modo = riga.modalita
    if prima_modo and modalita != prima_modo:
        if modalita != Riga.MODO_CORSO:
            raise SessioneNonValida("Una volta scelta, la modalità può cambiare solo verso «Corso».")
        if not conferma_cambio:
            raise SessioneNonValida("Per passare a «Corso» conferma il cambio: resta scritto nella storia.")

    if modalita == Riga.MODO_PREGRESSA:
        riga.descrizione = (descrizione or "").strip()
        riga.data_verifica = _data(data_verifica)
        if livello and not (riga.descrizione and riga.data_verifica):
            raise SessioneNonValida("Per la pregressa servono descrizione della verifica e data.")
    elif modalita == Riga.MODO_AFFIANCAMENTO:
        riga.tutor_nome = (tutor_nome or "").strip()[:160]
        riga.dal, riga.al, riga.ore = _data(dal), _data(al), _ore(ore)
        if riga.dal and riga.al and riga.al < riga.dal:
            raise SessioneNonValida("Il periodo finisce prima di cominciare.")
        if registro:
            riga.registro_mod040 = registro
        if getattr(riga.sessione, "percorso", None):
            # Percorso: tutor, ore e MOD.040 sono del rendiconto, non della singola competenza.
            if livello and manca_rendiconto(riga.sessione):
                raise SessioneNonValida("Prima rendiconta le ore del percorso: i livelli si assegnano lì.")
        elif livello and not (riga.tutor_nome and riga.dal and riga.ore and riga.registro_mod040):
            raise SessioneNonValida("Per l'apprendimento servono tutor, inizio, ore e il registro MOD.040 caricato.")
    else:
        riga.corso = TrainingCourse.objects.filter(pk=corso_id).first() if corso_id else None
        riga.docente_ente = (docente_ente or "").strip()[:200]
        riga.data_corso = _data(data_corso)
        riga.verifica = verifica if verifica in dict(Riga.VERIFICA_CHOICES) else ""
        riga.edizione = None
        if edizione_id:
            _da_edizione(riga, edizione_id)
        if livello and not ((riga.corso or riga.docente_ente) and riga.verifica):
            raise SessioneNonValida("Per il corso servono corso o docente/ente e una verifica: attestato, test o conferma.")

    if oltre_tetto(livello) and riga.voce_id:
        manca = requisiti_mancanti([riga]).get(riga.pk)
        if manca:
            raise SessioneNonValida(_testo_tetto(riga.competenza_nome, manca["testo"]))

    stato_prima = riga.get_stato_display()
    fine_prima = riga.fine_prevista
    # Livello già scritto in skill matrix da questa riga: serve se la valutazione viene corretta al ribasso.
    scritto = riga.livello_raggiunto if riga.in_matrice_il else ""
    nuova_fine = _data(fine_prevista)
    if modalita == Riga.MODO_AFFIANCAMENTO:
        riga.fine_prevista = riga.al  # «Al» è la fine prevista del periodo: spostarla resta nella storia
    elif modalita == Riga.MODO_PREGRESSA:
        riga.fine_prevista = None
    elif nuova_fine or not riga.edizione_id:
        riga.fine_prevista = nuova_fine  # con un'edizione e nessuna data scritta resta la fine dell'edizione
    riga.modalita = modalita
    riga.nota = (nota or "").strip()
    if livello:
        riga.livello_raggiunto = livello
        riga.valutato_da, riga.valutato_da_nome, riga.valutato_il = a.user, (a.nome or "")[:160], timezone.now()
        # Linea di partenza: si riconosce il livello che c'è, anche sotto quello richiesto dalla mansione.
        basta = _basta(livello, riga.livello_richiesto) or riga.sessione.richiesta.tipo == R.TIPO_LINEA
        riga.stato = Riga.STATO_POSITIVA if basta else Riga.STATO_IN_ACQUISIZIONE
    else:
        riga.stato = Riga.STATO_IN_ACQUISIZIONE
    riga.save()

    s = riga.sessione
    if s.stato == S.STATO_APERTA:
        s.stato = S.STATO_IN_CORSO
        s.save(update_fields=["stato"])
    if prima_modo and modalita != prima_modo:
        _evento(s, a, "Modalità cambiata", riga=riga, prima=prima_modo, dopo=modalita, nota=riga.nota)
    if fine_prima and riga.fine_prevista != fine_prima:
        _evento(s, a, "Fine prevista spostata", riga=riga, prima=f"{fine_prima:%d/%m/%Y}",
                dopo=f"{riga.fine_prevista:%d/%m/%Y}" if riga.fine_prevista else "nessuna", nota=riga.competenza_nome)
    _evento(s, a, "Competenza valutata" if livello else "Modalità scelta", riga=riga, prima=stato_prima,
            dopo=f"{riga.get_stato_display()}{f' · livello {livello}' if livello else ''}",
            nota=f"{riga.competenza_nome} · {riga.get_modalita_display()}")
    if livello and (riga.stato == Riga.STATO_POSITIVA or scritto):
        _scrivi_in_matrice(a, riga, corregge=scritto)
    return riga


def _scrivi_in_matrice(a, riga: Riga, *, corregge: str = "") -> None:
    """Il livello della riga entra subito nella skill matrix, senza aspettare la chiusura della sessione."""
    abilitazioni = list(AbilitazioneMacchina.objects.filter(legacy_anagrafica_id=riga.legacy_anagrafica_id, in_lista=True)
                        .select_related("competenza").prefetch_related("competenza__competenze"))
    note = _applica_competenza(a, riga, abilitazioni, corregge=corregge)
    riga.in_matrice_il = timezone.now()
    riga.save(update_fields=["in_matrice_il"])
    if note:
        _evento(riga.sessione, a, "Skill matrix: competenza aggiornata", riga=riga, dopo=riga.livello_raggiunto,
                nota="\n".join(note) + "\nSessione ancora aperta: la mansione cambia alla chiusura.")


# ═══════════════════════════════════════════════════════════════════════════
# Firmare e chiudere
# ═══════════════════════════════════════════════════════════════════════════

def sigla_firma(sessione: S) -> str:
    return rq.sigla_approva(sessione.richiesta)


def righe_mancanti(sessione: S) -> list[Riga]:
    return [r for r in sessione.righe.all() if not r.fatta]


def ha_affiancamento(sessione: S) -> bool:
    return any(r.modalita == Riga.MODO_AFFIANCAMENTO and r.stato == Riga.STATO_POSITIVA for r in sessione.righe.all())


def motivo_non_firma_approvatore(a, sessione: S) -> str:
    if not sessione.aperta:
        return "La sessione è chiusa."
    if sessione.firma_approvatore_il:
        return "Già firmata."
    sigla = sigla_firma(sessione)
    if not a.ha(sigla):
        return f"Firma chi ha il ruolo {sigla}."
    if manca_rendiconto(sessione):
        return "Mancano le ore del tutor."
    mancanti = righe_mancanti(sessione)
    if mancanti:
        return f"Mancano {len(mancanti)} competenz{'a' if len(mancanti) == 1 else 'e'} da valutare."
    return _motivo_requisiti(sessione)


@transaction.atomic
def firma_approvatore(a, sessione: S, *, visto_mod040: bool = False) -> S:
    sessione = S.objects.select_for_update().get(pk=sessione.pk)
    motivo = motivo_non_firma_approvatore(a, sessione)
    if motivo:
        raise SessioneNonValida(motivo)
    if ha_affiancamento(sessione) and not visto_mod040:
        raise SessioneNonValida("Ci sono righe in apprendimento: conferma di aver visto i registri MOD.040.")
    sessione.firma_approvatore_da, sessione.firma_approvatore_nome = a.user, (a.nome or "")[:160]
    sessione.firma_approvatore_il, sessione.benestare_mod040 = timezone.now(), bool(visto_mod040)
    sessione.save(update_fields=["firma_approvatore_da", "firma_approvatore_nome", "firma_approvatore_il",
                                 "benestare_mod040"])
    _evento(sessione, a, f"Firma {sigla_firma(sessione)}", dopo="Firmata",
            nota="Visti i registri MOD.040." if visto_mod040 else "")
    return sessione


def e_linea(sessione: S) -> bool:
    return sessione.richiesta.tipo == R.TIPO_LINEA


def da_firmare(sessione: S) -> list:
    """Le persone che devono ancora firmare. La linea di partenza è un riconoscimento: la persona non firma."""
    if e_linea(sessione):
        return []
    return [p for p in sessione.partecipanti.all() if not p.firmato]


def motivo_non_firma_persona(a, sessione: S, *, su_carta: bool, persona_id: int | None = None) -> str:
    """Perché questo attore non può firmare (o registrare la firma su carta) per la persona; '' se può."""
    if not sessione.aperta:
        return "La sessione è chiusa."
    if not sessione.firma_approvatore_il:
        return f"Prima firma {sigla_firma(sessione)}."
    mancano = {p.legacy_anagrafica_id for p in da_firmare(sessione)}
    if not mancano:
        return "Le persone hanno già firmato."
    if su_carta:
        if not a.gestione:
            return "La firma su carta la registrano la Qualità o HR."
        return "" if persona_id is None or persona_id in mancano else "Questa persona ha già firmato o non è nella sessione."
    if a.legacy_id and a.legacy_id in mancano:
        return ""
    return "Nel portale firma solo la persona della sessione."


@transaction.atomic
def firma_persona(a, sessione: S, *, su_carta: bool = False, data_firma=None, file=None, persona_id=None) -> S:
    sessione = S.objects.select_for_update().get(pk=sessione.pk)
    chi = persona_id if su_carta else a.legacy_id
    if su_carta and not chi:
        mancano = da_firmare(sessione)
        chi = mancano[0].legacy_anagrafica_id if len(mancano) == 1 else None
    motivo = motivo_non_firma_persona(a, sessione, su_carta=su_carta, persona_id=chi)
    if motivo:
        raise SessioneNonValida(motivo)
    if su_carta and not chi:
        raise SessioneNonValida("Scegli la persona che ha firmato su carta.")
    oggi = timezone.localdate()
    quando = _data(data_firma) if su_carta else oggi
    if quando is None:
        raise SessioneNonValida("Scrivi la data della firma su carta.")
    if quando > oggi:
        raise SessioneNonValida("La data della firma non può essere nel futuro.")
    p = Part.objects.select_for_update().get(sessione=sessione, legacy_anagrafica_id=chi)
    p.firma_modo = Part.FIRMA_CARTA if su_carta else Part.FIRMA_PORTALE
    p.firma_il, p.firma_registrata_il, p.firma_registrata_da = quando, timezone.now(), (a.nome or "")[:160]
    if file:
        p.firma_file = file
    p.save()
    nome = struttura_vista._nomi([chi]).get(chi) or f"#{chi}"
    _evento(sessione, a, "Firma della persona", dopo=p.get_firma_modo_display(),
            nota=f"{nome}: firmata il {quando:%d/%m/%Y}" + (" · foglio caricato" if file else ""))
    return sessione


def motivo_non_chiude(a, sessione: S) -> str:
    if not sessione.aperta:
        return "La sessione è già chiusa."
    percorso = getattr(sessione, "percorso", None)
    if not a.gestione and not (percorso and a.mod040):
        return "La sessione la chiudono la Qualità o HR."
    if manca_rendiconto(sessione):
        return "Mancano le ore del tutor."
    mancanti = righe_mancanti(sessione)
    if mancanti:
        return f"Mancano {len(mancanti)} competenz{'a' if len(mancanti) == 1 else 'e'} da valutare."
    if (motivo := _motivo_requisiti(sessione)):
        return motivo
    if not sessione.firma_approvatore_il:
        return f"Manca la firma di {sigla_firma(sessione)}."
    mancano = da_firmare(sessione)
    if mancano:
        return "Manca la firma della persona." if len(mancano) == 1 else f"Mancano le firme di {len(mancano)} persone."
    if percorso:
        from . import percorsi

        return percorsi.motivo_non_approva(a, sessione)
    return ""


def _applica_competenza(a, riga: Riga, abilitazioni, *, corregge: str = "") -> list[str]:
    """Scrive il livello raggiunto sulle competenze della persona; restituisce le righe di storia.

    Non abbassa mai un livello, tranne quando la riga stessa viene corretta: ``corregge`` è il livello
    che questa riga aveva già scritto, e solo le voci rimaste a quel livello scendono al nuovo.
    """
    note = []
    nuovo = riga.livello_raggiunto
    if not nuovo or (riga.stato != Riga.STATO_POSITIVA and not corregge):
        return note
    ribasso = bool(corregge) and ordinale_livello(nuovo) < ordinale_livello(corregge)
    trovate = 0
    for ab in abilitazioni:
        voci = [v for v in ab.competenza.competenze.all()
                if (riga.voce_id and v.pk == riga.voce_id) or (riga.catalogo_id and v.catalogo_id == riga.catalogo_id)] \
            if ab.competenza_id else []
        for voce in voci:
            trovate += 1
            esistente = AbilitazioneMacchinaVoce.objects.filter(abilitazione=ab, voce=voce).first()
            prima = esistente.livello if esistente else ""
            if _basta(prima, nuovo) and not (ribasso and prima == corregge):
                continue
            AbilitazioneMacchinaVoce.objects.update_or_create(abilitazione=ab, voce=voce, defaults={"livello": nuovo})
            competenze_catalogo.registra_storico(ab, voce, prima, nuovo, user=a.user)
            note.append(f"{voce.nome}: {prima or '—'} → {nuovo}" + (" (valutazione corretta)" if ribasso else ""))
    gia_a_storico = bool(riga.in_matrice_il) and not (corregge and corregge != nuovo)
    if not trovate and riga.catalogo_id and not gia_a_storico:
        # La competenza non è ancora richiesta da nessuna mansione della persona: resta nello storico.
        ValutazioneCompetenzaStorico.objects.create(
            legacy_anagrafica_id=riga.legacy_anagrafica_id, catalogo_id=riga.catalogo_id,
            competenza_nome=riga.competenza_nome, livello_prima=corregge or riga.livello_oggi, livello=nuovo,
            valutato_da=(a.nome or "")[:200])
        note.append(f"{riga.competenza_nome}: {corregge or riga.livello_oggi or '—'} → {nuovo} (solo storico)")
    return note


PREFISSO_MATRICOLA = {R.INQ_OPERATORE: "CNO", R.INQ_TECNICO: "T", R.INQ_AMMINISTRATIVO: "A"}


def matricola_di(legacy_id: int) -> str:
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT matricola FROM anagrafica_dipendenti WHERE id = %s", [legacy_id])
        riga = cursor.fetchone()
    return str((riga or [""])[0] or "").strip()


def _assegna_matricola(richiesta: R) -> str:
    """Matricola alla chiusura dell'ingresso: solo se manca e solo con il contatore del prefisso attivo."""
    from django.db import connection

    persona = richiesta.legacy_anagrafica_id
    if matricola_di(persona):
        return f"Matricola già presente ({matricola_di(persona)}): non cambia."
    prefisso = PREFISSO_MATRICOLA.get(richiesta.inquadramento, "")
    contatore = ContatoreMatricola.objects.select_for_update().filter(prefisso=prefisso).first() if prefisso else None
    if contatore is None or not contatore.attivo:
        return f"Matricola da assegnare: il contatore {prefisso or '—'} non è attivo."
    from core.matricole import matricola_canonica
    codice = matricola_canonica(contatore.prossima())
    with connection.cursor() as cursor:
        cursor.execute("UPDATE anagrafica_dipendenti SET matricola = %s WHERE id = %s AND (matricola IS NULL OR matricola = '')",
                       [codice, persona])
        if cursor.rowcount != 1:
            return "Matricola non scritta: la riga del dipendente è cambiata nel frattempo."
    contatore.ultimo += 1
    contatore.save(update_fields=["ultimo", "aggiornato_il"])
    return f"Matricola assegnata: {codice}."


@transaction.atomic
def chiudi(a, sessione: S) -> S:
    sessione = S.objects.select_for_update().select_related("richiesta__mansione").get(pk=sessione.pk)
    motivo = motivo_non_chiude(a, sessione)
    if motivo:
        raise SessioneNonValida(motivo)
    richiesta = sessione.richiesta
    persona = richiesta.legacy_anagrafica_id
    per_persona: dict[int, list] = {}
    for ab in (AbilitazioneMacchina.objects.filter(legacy_anagrafica_id__in=richiesta.persone_ids, in_lista=True)
               .select_related("competenza").prefetch_related("competenza__competenze")):
        per_persona.setdefault(ab.legacy_anagrafica_id, []).append(ab)
    storia = []
    for riga in sessione.righe.all():
        storia += _applica_competenza(a, riga, per_persona.get(riga.legacy_anagrafica_id, []))
    if richiesta.tipo == R.TIPO_AGGIUNTA:
        persone = richiesta.persone_ids
        nomi = struttura_vista._nomi(persone) if len(persone) > 1 else {}
        da_alzare = []
        for pid in persone:  # prima il controllo su tutti: una sessione di gruppo si chiude per tutti o per nessuno
            ab = rq.abilitazione(richiesta.mansione, pid)
            if ab is None:
                chi = nomi.get(pid) or "La persona"
                raise SessioneNonValida(f"{chi} non ha più la mansione in skill matrix: apri una nuova richiesta.")
            da_alzare.append((pid, ab))
        for pid, ab in da_alzare:
            prima = ab.livello
            if _basta(prima, richiesta.livello) and ab.stato == AbilitazioneMacchina.STATO_ATTIVA:
                continue
            ab.livello, ab.stato = richiesta.livello, AbilitazioneMacchina.STATO_ATTIVA
            ab.save(update_fields=["livello", "stato", "updated_at"])
            AbilitazioneMacchinaStorico.objects.create(
                legacy_anagrafica_id=pid, asset_id=ab.asset_id, competenza_id=ab.competenza_id,
                livello=ab.livello, data_rilevazione=timezone.localdate(),
                fonte=AbilitazioneMacchinaStorico.FONTE_MANUALE,
                note=f"Sessione {sessione.codice} chiusa (richiesta {richiesta.codice})"[:255])
            di_chi = f" ({nomi[pid]})" if nomi.get(pid) else ""
            storia.append(f"Mansione {richiesta.mansione.nome}{di_chi}: {prima or '—'} → {ab.livello}")
            rq._evento(richiesta, a, "Skill matrix: livello della mansione", prima=prima or "—", dopo=ab.livello,
                       nota=nomi.get(pid, ""))
    if richiesta.onboarding:
        storia.append(_assegna_matricola(richiesta))
    if getattr(sessione, "percorso", None):
        from . import percorsi

        percorsi.approva(a, sessione.percorso)
        storia += ["MOD.040 approvato.", percorsi.a_libretto(a, sessione)]
    adesso = timezone.now()
    sessione.stato, sessione.chiusa_il, sessione.chiusa_da_nome = S.STATO_POSITIVA, adesso, (a.nome or "")[:160]
    sessione.save(update_fields=["stato", "chiusa_il", "chiusa_da_nome"])
    richiesta.stato, richiesta.evasa_il = R.STATO_EVASA, adesso
    richiesta.save(update_fields=["stato", "evasa_il"])
    _evento(sessione, a, "Sessione chiusa positiva", dopo="Chiusa positiva", nota="\n".join(storia))
    rq._evento(richiesta, a, "Richiesta evasa", prima="Approvata", dopo="Evasa", nota=f"Sessione {sessione.codice}")
    return sessione


@transaction.atomic
def chiudi_negativa(a, sessione: S, *, motivo: str) -> S:
    sessione = S.objects.select_for_update().get(pk=sessione.pk)
    if not sessione.aperta:
        raise SessioneNonValida("La sessione è già chiusa.")
    if not a.gestione:
        raise SessioneNonValida("La sessione la chiudono la Qualità o HR.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise SessioneNonValida("Per chiudere come negativa scrivi il motivo.")
    adesso = timezone.now()
    sessione.stato, sessione.chiusa_il = S.STATO_NEGATIVA, adesso
    sessione.chiusa_da_nome, sessione.motivo_negativo = (a.nome or "")[:160], motivo
    sessione.save(update_fields=["stato", "chiusa_il", "chiusa_da_nome", "motivo_negativo"])
    richiesta = sessione.richiesta
    richiesta.stato, richiesta.evasa_il = R.STATO_EVASA, adesso
    richiesta.save(update_fields=["stato", "evasa_il"])
    _evento(sessione, a, "Sessione chiusa negativa", dopo="Chiusa negativa", nota=motivo)
    rq._evento(richiesta, a, "Richiesta evasa con esito negativo", prima="Approvata", dopo="Evasa", nota=motivo)
    return sessione


# ═══════════════════════════════════════════════════════════════════════════
# Vedere
# ═══════════════════════════════════════════════════════════════════════════

def puo_vedere(a, sessione: S) -> bool:
    return rq.puo_vedere(a, sessione.richiesta) or e_tutor(a, sessione)


def visibili(a):
    richieste = rq.visibili(a, con_linea=True)
    filtro = Q(richiesta__in=richieste.values("pk"))
    if a.legacy_id:
        filtro |= Q(percorso__tutor_legacy_id=a.legacy_id)
    return (S.objects.select_related("richiesta__mansione", "richiesta__competenza", "percorso")
            .prefetch_related("partecipanti").filter(filtro))


def fine_prevista(sessione: S):
    """La fine prevista più lontana fra le righe ancora da valutare; None se nessuna ne ha una."""
    date_ = [r.fine_prevista for r in sessione.righe.all() if r.fine_prevista and not r.fatta]
    if manca_rendiconto(sessione):
        date_.append(sessione.percorso.al)
    return max(date_) if date_ and sessione.aperta else None


def in_ritardo(sessione: S) -> bool:
    return sessione.aperta and (any(r.in_ritardo for r in sessione.righe.all())
                                or (manca_rendiconto(sessione) and sessione.percorso.al < timezone.localdate()))


def in_attesa(sessione: S) -> str:
    """Che cosa manca, in una frase: «Apprendimento Misure, fine prevista 15/06/2027»."""
    if not sessione.aperta:
        return ""
    pezzi = []
    percorso = manca_rendiconto(sessione)
    if percorso:
        pezzi.append(f"ore del tutor {sessione.percorso.tutor_nome}, fine prevista {sessione.percorso.al:%d/%m/%Y}")
    for r in sessione.righe.all():
        if r.fatta or (percorso and r.modalita == Riga.MODO_AFFIANCAMENTO):
            continue
        testo = f"{r.get_modalita_display() or 'Da assegnare'} {r.competenza_nome}"
        if r.fine_prevista:
            testo += f", fine prevista {r.fine_prevista:%d/%m/%Y}" + (" (in ritardo)" if r.in_ritardo else "")
        pezzi.append(testo)
    return "; ".join(pezzi[:4]) + (f" e altre {len(pezzi) - 4}" if len(pezzi) > 4 else "")


def tocca_a(sessione: S) -> str:
    if not sessione.aperta:
        from . import percorsi

        return "MSM o MSO: verifica NC a 6 mesi" if percorsi.nc_dovuta(sessione) else ""
    if manca_rendiconto(sessione):
        return "Tutor: rendicontare le ore" if sessione.percorso.al <= timezone.localdate() else "Tutor: percorso in corso"
    mancanti = [r for r in sessione.righe.all() if not r.fatta]
    if mancanti:
        return f"Responsabile: valutare {len(mancanti)} competenz{'a' if len(mancanti) == 1 else 'e'}"
    if not sessione.firma_approvatore_il:
        return f"{sigla_firma(sessione)}: firmare"
    mancano = da_firmare(sessione)
    if mancano:
        tutti = len(sessione.partecipanti.all())
        return "La persona: firmare" if tutti == 1 else f"Le persone: firmare ({tutti - len(mancano)} di {tutti})"
    return "MSM o MSO: approvare il MOD.040" if getattr(sessione, "percorso", None) else "Qualità o HR: chiudere"


def righe(sessioni) -> list[dict]:
    sessioni = list(sessioni)
    nomi = struttura_vista._nomi(sorted({p.legacy_anagrafica_id for s in sessioni for p in s.partecipanti.all()}
                                        | {s.richiesta.legacy_anagrafica_id for s in sessioni}))
    out = []
    for s in sessioni:
        tutte = list(s.righe.all())
        pid = s.richiesta.legacy_anagrafica_id
        persona = nomi.get(pid) or f"#{pid}"
        altri = len(s.partecipanti.all()) - 1
        if altri > 0:
            persona += f" e altre {altri}" if altri > 1 else " e un'altra persona"
        out.append({"sessione": s, "persona": persona, "nomi": nomi,
                    "fatte": sum(1 for r in tutte if r.fatta), "totale": len(tutte), "tocca_a": tocca_a(s),
                    "fine_prevista": fine_prevista(s), "in_ritardo": in_ritardo(s), "in_attesa": in_attesa(s)})
    return out


def _passo_firme_persone(sessione: S) -> tuple:
    tutti = list(sessione.partecipanti.all())
    firmati = sum(1 for p in tutti if p.firmato)
    if len(tutti) <= 1:
        sotto = tutti[0].get_firma_modo_display() if tutti and tutti[0].firmato else "Da firmare"
        return ("Firma della persona", sotto, firmati == len(tutti) and bool(tutti))
    return ("Firme delle persone", f"{firmati} di {len(tutti)}", firmati == len(tutti))


def passi(sessione: S) -> list[dict]:
    """Aperta → competenze valutate → firme → chiusa, con il passo corrente."""
    tutte = list(sessione.righe.all())
    fatte = sum(1 for r in tutte if r.fatta)
    sigla = sigla_firma(sessione)
    voci = [
        ("Aperta", f"{sessione.aperta_da_nome}, {timezone.localtime(sessione.aperta_il):%d/%m/%Y}", True),
        ("Competenze", f"{fatte} di {len(tutte)} valutate", fatte == len(tutte)),
        (f"Firma {sigla}", sessione.firma_approvatore_nome or "Da firmare", bool(sessione.firma_approvatore_il)),
        _passo_firme_persone(sessione),
        ("Chiusa", sessione.get_stato_display() if not sessione.aperta else "Livello della mansione", not sessione.aperta),
    ]
    if getattr(sessione, "percorso", None):
        p = sessione.percorso
        voci.insert(1, ("Ore del tutor", f"{ore_testo(p.ore_totali)} ore" if p.rendicontato else f"Entro il {p.al:%d/%m/%Y}", p.rendicontato))
        voci[-1] = ("MOD.040 e chiusura", sessione.get_stato_display() if not sessione.aperta else "MSM o MSO", not sessione.aperta)
    if e_linea(sessione):
        voci = voci[:3] + [("Chiusa", sessione.get_stato_display() if not sessione.aperta else "Livelli riconosciuti",
                            not sessione.aperta)]
    out, corrente = [], None
    for nome, sotto, fatto in voci:
        stato = "fatto" if fatto else ""
        if not fatto and corrente is None:
            corrente, stato = nome, "ora"
        out.append({"nome": nome, "sotto": sotto, "stato": stato})
    if sessione.stato == S.STATO_NEGATIVA:
        out[-1]["stato"] = "respinta"
    return out


def da_fare(a) -> dict:
    """Che cosa delle sessioni aspetta questo attore."""
    from . import percorsi

    out = {"da_aprire": [], "da_rendicontare": [], "da_valutare": [], "da_firmare": [], "da_firmare_io": [], "da_chiudere": [],
           "da_verificare_nc": []}
    if a.mod040:
        chiuse = (S.objects.select_related("richiesta__mansione", "richiesta__competenza", "percorso")
                  .prefetch_related("righe", "partecipanti")
                  .filter(stato=S.STATO_POSITIVA, percorso__fine_effettiva__isnull=False, percorso__verifica_nc_esito=""))
        out["da_verificare_nc"] = [s for s in chiuse if percorsi.nc_dovuta(s)]
    if a.gestione:
        out["da_aprire"] = rq.righe(R.objects.select_related("mansione", "competenza")
                                    .filter(stato=R.STATO_APPROVATA, tipo__in=(R.TIPO_AGGIUNTA, R.TIPO_COMPETENZA),
                                            sessione__isnull=True).order_by("decisa_il"))
        senza = mansioni_senza_competenze([x["richiesta"] for x in out["da_aprire"]])
        for x in out["da_aprire"]:
            x["senza_competenze"] = x["richiesta"].pk in senza
    aperte = list(S.objects.select_related("richiesta__mansione", "richiesta__competenza", "percorso")
                  .prefetch_related("righe", "partecipanti").filter(stato__in=S.STATI_APERTI).order_by("aperta_il"))
    fra_poco = timezone.localdate() + timedelta(days=percorsi.GIORNI_PREAVVISO)
    for s in aperte:
        mancanti = [r for r in s.righe.all() if not r.fatta]
        senza_firma = {p.legacy_anagrafica_id for p in da_firmare(s)}
        if manca_rendiconto(s):
            # Durante il percorso non c'è niente da fare: compare nell'ultimo mese.
            if s.percorso.al <= fra_poco and not percorsi.motivo_non_rendiconta(a, s):
                out["da_rendicontare"].append(s)
            mancanti = [r for r in mancanti if r.modalita != Riga.MODO_AFFIANCAMENTO]
            if not mancanti:
                continue
        if mancanti and (a.gestione or any(r.legacy_anagrafica_id in a.team for r in mancanti)):
            out["da_valutare"].append(s)
        elif not mancanti and not s.firma_approvatore_il and a.ha(sigla_firma(s)):
            out["da_firmare"].append(s)
        elif s.firma_approvatore_il and a.legacy_id and a.legacy_id in senza_firma:
            out["da_firmare_io"].append(s)
        elif s.firma_approvatore_il and not senza_firma and (a.mod040 if getattr(s, "percorso", None) else a.gestione):
            out["da_chiudere"].append(s)
    for chiave in ("da_rendicontare", "da_valutare", "da_firmare", "da_firmare_io", "da_chiudere", "da_verificare_nc"):
        out[chiave] = righe(out[chiave])
    return out


# --- Lezioni: una riga per data, con chi c'era -------------------------------------------------

def motivo_non_lezione(a, sessione: S) -> str:
    if e_linea(sessione):
        return "Un riconoscimento dell'esperienza pregressa non ha lezioni."
    if not sessione.aperta:
        return "La sessione è chiusa."
    if sessione.firma_approvatore_il:
        return "La sessione è già firmata: le lezioni non cambiano più."
    if a.gestione or any(p.legacy_anagrafica_id in a.team for p in sessione.partecipanti.all()):
        return ""
    return "Le lezioni le registra il responsabile della persona, la Qualità o HR."


def lezioni(sessione: S) -> list[dict]:
    """Le lezioni della sessione in ordine di data: quelle registrate qui e quelle delle edizioni dei corsi collegati.

    Le lezioni di un corso (riga in modalità «Corso» con la sua edizione) vengono dal registro della
    Formazione, con le presenze segnate lì: qui sono di sola lettura e non si ricopiano a mano.
    """
    from decimal import ROUND_HALF_UP

    from django.urls import reverse

    from ..models import TrainingLesson

    out = []
    for lez in sessione.lezioni.select_related("riga").prefetch_related("presenti"):
        out.append({"l": lez, "pk": lez.pk, "data": lez.data, "ore": lez.ore, "argomento": lez.argomento,
                    "docente": lez.docente_nome, "competenza": lez.riga.competenza_nome if lez.riga_id else "",
                    "presenti": [p.legacy_anagrafica_id for p in lez.presenti.all()], "fonte": "", "url": ""})
    per_edizione: dict[int, list] = {}
    for r in sessione.righe.all():
        if r.edizione_id:
            per_edizione.setdefault(r.edizione_id, []).append(r)
    if per_edizione:
        persone = {p.legacy_anagrafica_id for p in sessione.partecipanti.all()}
        for lz in (TrainingLesson.objects.filter(sessione_id__in=per_edizione).select_related("sessione", "docente")
                   .prefetch_related("presenze")):
            righe_ = per_edizione[lz.sessione_id]
            presenti = sorted({p.legacy_anagrafica_id for p in lz.presenze.all()
                               if p.stato_presenza in ("PRESENTE", "PARZIALE") and p.legacy_anagrafica_id in persone})
            docente = lz.docente_nome or (str(lz.docente) if lz.docente_id else "")
            out.append({"l": None, "pk": None, "data": lz.data,
                        "ore": Decimal(str(lz.durata_ore)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
                        "argomento": lz.argomento, "docente": docente,
                        "competenza": ", ".join(dict.fromkeys(r.competenza_nome for r in righe_)),
                        "presenti": presenti, "fonte": lz.sessione.codice_sessione,
                        "url": reverse("anagrafica:formazione_sessione_detail", args=[lz.sessione_id])})
    out.sort(key=lambda x: (x["data"], x["pk"] is None, x["pk"] or 0))
    return out


def ore_lezioni(sessione: S, elenco: list[dict] | None = None) -> Decimal:
    """Ore di tutte le lezioni, comprese quelle dei corsi collegati."""
    return sum((x["ore"] for x in (lezioni(sessione) if elenco is None else elenco)), Decimal("0"))


@transaction.atomic
def aggiungi_lezione(a, sessione: S, *, data, ore, argomento: str, docente: str = "", riga_id=None, presenti=()):
    from ..models_sessioni import SessioneLezione

    motivo = motivo_non_lezione(a, sessione)
    if motivo:
        raise SessioneNonValida(motivo)
    giorno = _data(data)
    if giorno is None:
        raise SessioneNonValida("Indica la data della lezione.")
    if giorno > timezone.localdate():
        raise SessioneNonValida("La lezione si registra quando è stata fatta: la data non può essere futura.")
    durata = _ore(ore)
    if durata is None:
        raise SessioneNonValida("Indica le ore della lezione.")
    if durata > 24:
        raise SessioneNonValida("Una lezione non può durare più di 24 ore: registra una riga per data.")
    argomento = (argomento or "").strip()
    if len(argomento) < 3:
        raise SessioneNonValida("Indica l'argomento della lezione.")
    riga = None
    if riga_id:
        riga = sessione.righe.filter(pk=riga_id).first()
        if riga is None:
            raise SessioneNonValida("La competenza scelta non è di questa sessione.")
    partecipanti = {p.legacy_anagrafica_id: p for p in sessione.partecipanti.all()}
    scelti = [partecipanti[i] for i in dict.fromkeys(int(x) for x in presenti if str(x).isdigit()) if i in partecipanti]
    if not scelti and len(partecipanti) == 1:
        scelti = list(partecipanti.values())
    if not scelti:
        raise SessioneNonValida("Indica chi era presente alla lezione.")
    # Doppio invio dello stesso modulo: stessa data, stesso argomento, stessa competenza.
    if sessione.lezioni.filter(data=giorno, argomento__iexact=argomento[:300], riga=riga).exists():
        raise SessioneNonValida("Questa lezione è già registrata: stessa data, stesso argomento, stessa competenza.")
    lez = SessioneLezione.objects.create(sessione=sessione, data=giorno, ore=durata, argomento=argomento[:300],
                                         docente_nome=(docente or "").strip()[:160], riga=riga,
                                         registrata_da_nome=(a.nome or "")[:160])
    lez.presenti.set(scelti)
    _evento(sessione, a, "Lezione registrata", riga=riga, dopo=f"{giorno:%d/%m/%Y} · {durata} ore",
            nota=f"{argomento} · presenti: {len(scelti)} di {len(partecipanti)}")
    return lez


@transaction.atomic
def togli_lezione(a, lezione) -> None:
    sessione = lezione.sessione
    motivo = motivo_non_lezione(a, sessione)
    if motivo:
        raise SessioneNonValida(motivo)
    _evento(sessione, a, "Lezione tolta", prima=f"{lezione.data:%d/%m/%Y} · {lezione.ore} ore", nota=lezione.argomento)
    lezione.delete()


# ═══════════════════════════════════════════════════════════════════════════
# Promemoria giornaliero: righe oltre la fine prevista e sessioni ferme
# ═══════════════════════════════════════════════════════════════════════════

def chi_tocca(sessione: S) -> set[int]:
    """Gli id anagrafica di chi deve fare la prossima mossa: stessi criteri di ``da_fare``."""
    from . import capo_team

    mancanti = [r for r in sessione.righe.all() if not r.fatta]
    tutor = sessione.percorso.tutor_legacy_id if manca_rendiconto(sessione) else None
    persone = {r.legacy_anagrafica_id for r in mancanti}
    if manca_rendiconto(sessione):
        persone |= {p.legacy_anagrafica_id for p in sessione.partecipanti.all()}
    if persone:
        capi = {tutor}
        for pid in persone:
            capo = capo_team.capo_di(pid)
            capi.add(getattr(capo, "legacy_id", None))
        return capi - {None}
    if not sessione.firma_approvatore_il:
        return set(rq.titolari(sigla_firma(sessione)))
    return {p.legacy_anagrafica_id for p in sessione.partecipanti.all() if not p.firmato}


def promemoria(oggi=None) -> list[dict]:
    """Che cosa ricordare oggi e a chi: una voce per sessione, niente viene inviato qui.

    - righe oltre la fine prevista: il giorno dopo e poi ogni 7 giorni, a chi valuta;
    - sessione senza movimenti da ``SkillMatrixConfig.sessione_ferma_giorni`` (0 = spento): quel giorno e
      poi ogni 7, a chi tocca la prossima mossa.
    """
    from django.db.models import Max

    from core.notifiche import giorno_di_promemoria

    from . import percorsi

    oggi = oggi or timezone.localdate()
    soglia = int(SkillMatrixConfig.get_instance().sessione_ferma_giorni or 0)
    aperte = list(S.objects.filter(stato__in=S.STATI_APERTI).select_related("richiesta__mansione", "richiesta__competenza", "percorso")
                  .prefetch_related("righe", "partecipanti").annotate(ultimo=Max("eventi__quando")))
    out = percorsi.promemoria_nc(oggi)
    for s in aperte:
        if manca_rendiconto(s):
            # Un percorso di mesi è fermo per natura: conta solo la sua fine.
            if voce := percorsi.promemoria(s, oggi):
                out.append(voce)
            continue
        tardi = [r for r in s.righe.all() if r.in_ritardo and giorno_di_promemoria((r.fine_prevista - oggi).days)]
        if tardi:
            nomi = ", ".join(r.competenza_nome for r in tardi[:3]) + (f" e altre {len(tardi) - 3}" if len(tardi) > 3 else "")
            out.append({"sessione": s, "a": chi_tocca(s), "tipo": "ritardo",
                        "testo": f"{s.codice}: {len(tardi)} competenz{'a' if len(tardi) == 1 else 'e'} oltre la fine "
                                 f"prevista ({nomi}). Valuta o sposta la data."})
            continue
        ultimo = timezone.localtime(s.ultimo).date() if s.ultimo else timezone.localtime(s.aperta_il).date()
        ferma = (oggi - ultimo).days
        if soglia and ferma >= soglia and (ferma - soglia) % 7 == 0:
            out.append({"sessione": s, "a": chi_tocca(s), "tipo": "ferma",
                        "testo": f"{s.codice}: sessione formativa ferma da {ferma} giorni. {tocca_a(s)}."})
    return out
