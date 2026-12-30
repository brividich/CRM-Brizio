"""Pagina di gestione di un corso e-learning: stato chiaro, risultati unificati, persone assegnabili, export.

- ``stato_corso``: il corso è visibile ai dipendenti? con l'elenco dei controlli e lo stato del link aperto;
- ``righe_risultati``: una riga per persona, che sia assegnata, iscritta o tutte e due
  (chi è assegnato e non ha mai aperto il corso risulta «Da iniziare");
- ``persone_assegnabili``: dipendenti attivi con reparto, area, mansione e stato sul corso, per il pannello «Assegna»;
- ``domande_difficili``: domande sbagliate più spesso nei tentativi consegnati;
- righe per gli export (Excel/PDF): esiti, domande, risposte dal link aperto, registro dei completamenti.
"""
from __future__ import annotations

import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

DA_INIZIARE, IN_CORSO, COMPLETATO, NON_SUPERATO, ESONERATO = (
    "da_iniziare", "in_corso", "completato", "non_superato", "esonerato")
SCADUTO, DA_RIPETERE, DA_ABBINARE = "scaduto", "da_ripetere", "da_abbinare"
ETICHETTE = {DA_INIZIARE: "Da iniziare", IN_CORSO: "In corso", COMPLETATO: "Completato",
             NON_SUPERATO: "Non superato", SCADUTO: "Scaduto", DA_RIPETERE: "Da ripetere",
             ESONERATO: "Esonerato", DA_ABBINARE: "Da abbinare"}
TONI = {DA_INIZIARE: "amber", IN_CORSO: "cyan", COMPLETATO: "green", NON_SUPERATO: "orange", SCADUTO: "red",
        DA_RIPETERE: "violet", ESONERATO: "grey", DA_ABBINARE: "amber"}
ORDINE = [DA_ABBINARE, NON_SUPERATO, DA_RIPETERE, IN_CORSO, DA_INIZIARE, SCADUTO, COMPLETATO, ESONERATO]

# Da dove arriva il completamento (colonna «Come»): portale e link aperto sono entrambi «Online».
ONLINE, AULA, A_MANO, IMPORT = "online", "aula", "mano", "import"
COME = {ONLINE: "Online", AULA: "In aula", A_MANO: "Registrato a mano", IMPORT: "Import storico"}

# Nota con cui «Fai ripetere» apre la nuova assegnazione: la riconoscono stato, riuso e cronologia.
from .formazione_completamento import PREFISSO_RIPETERE  # noqa: E402


def _anagrafica(ids) -> dict[int, dict]:
    from core.legacy_anagrafica import fetch_anagrafica_rows
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    try:
        return {int(r["id"]): r for r in fetch_anagrafica_rows(ids=ids) if r.get("id")}
    except Exception:
        return {}


def _aziendale(ids) -> dict[int, dict]:
    from ..models import DipendenteAnagraficaAziendale
    out = {}
    for d in (DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=list(ids))
              .select_related("area_aziendale")):
        out[d.legacy_anagrafica_id] = {"reparto": d.area or "",
                                       "area": getattr(d.area_aziendale, "nome", "") if d.area_aziendale_id else ""}
    return out


def _nome(r: dict, legacy_id: int) -> str:
    nome = f"{(r.get('cognome') or '').strip().upper()} {(r.get('nome') or '').strip()}".strip()
    return nome or f"#{legacy_id}"


# ─────────────────────────────────────────────────────────────────────────────
# Stato del corso
# ─────────────────────────────────────────────────────────────────────────────

def stato_corso(corso, *, n_slide: int, n_domande: int, n_invalid: int, link) -> dict:
    pubblicato = bool(corso.is_elearning and corso.is_active and corso.stato == "ATTIVO")
    controlli = [
        {"ok": n_slide > 0, "testo": f"{n_slide} slide" if n_slide else "Nessuna slide",
         "aiuto": "" if n_slide else "Aggiungi almeno una slide da «Slide e quiz»."},
        {"ok": n_domande > 0 and not n_invalid,
         "testo": (f"{n_domande} domande nel quiz" if n_domande else "Quiz senza domande")
                  + (f", {n_invalid} da sistemare" if n_invalid else ""),
         "aiuto": "Ogni domanda deve avere la risposta giusta." if n_invalid else
                  ("Senza quiz il corso si completa guardando le slide." if not n_domande else "")},
        {"ok": pubblicato, "testo": "Pubblicato" if pubblicato else "Non pubblicato (bozza)",
         "aiuto": "" if pubblicato else "Premi «Pubblica» in alto."},
    ]
    if link is None or not link.attivo:
        link_stato, link_testo = "spento", "Link aperto spento"
    elif link.scade_il and timezone.localdate() > link.scade_il:
        link_stato, link_testo = "scaduto", f"Link aperto scaduto il {link.scade_il:%d-%m-%Y}"
    elif not pubblicato or not n_slide:
        link_stato, link_testo = "bloccato", ("Link aperto attivo, ma non funziona finché il corso è in bozza"
                                              if not pubblicato else "Link aperto attivo, ma il corso non ha slide")
    else:
        link_stato, link_testo = "ok", "Link aperto funzionante"
    pronto = n_slide > 0 and not n_invalid
    if pubblicato and not n_slide:
        frase = "Il corso è pubblicato ma senza slide non è visibile: aggiungile da «Slide e quiz»."
    elif pubblicato and pronto:
        frase = "Il corso è online: i dipendenti lo trovano in «Corsi online», gli assegnati anche tra le loro attività."
    elif pubblicato:
        frase = "Il corso è online ma ha qualcosa da sistemare."
    elif pronto:
        frase = "Il corso è pronto ma non è visibile: premi «Pubblica»."
    else:
        frase = "Il corso non è visibile ai dipendenti: completa i contenuti e pubblicalo."
    return {"visibile": pubblicato and n_slide > 0, "pronto": pronto, "controlli": controlli, "frase": frase,
            "link_stato": link_stato, "link_testo": link_testo}


# ─────────────────────────────────────────────────────────────────────────────
# Risultati per persona
# ─────────────────────────────────────────────────────────────────────────────

def tenuti_con_origini(corso) -> dict[int, list[str]]:
    """``{legacy_id: [origini]}`` delle persone in forza *tenute* al corso, dal motore dei requisiti
    (lo stesso di scadenzario, conformità e scheda corso: mansione, rischi, regole, processi MOD.128,
    «Obbligatorio per tutti»). Fail-safe: un errore del motore non blocca la pagina."""
    try:
        from . import requisiti
        from .training_eligibility import _dipendenti_attivi, _persone_motore
        oggi = timezone.localdate()
        ctx = requisiti.ambito(oggi)
        persone = _persone_motore(_dipendenti_attivi(), ctx, oggi)
        if not persone:
            return {}
        out = {}
        for pid, corsi in requisiti.requisiti_formazione(ctx, persone).items():
            if corso.pk in corsi:
                out[pid] = list(corsi[corso.pk] or [])
        return out
    except Exception:
        logger.exception("Tenuti al corso %s non calcolati", getattr(corso, "pk", None))
        return {}


def origine_record(rec, record_da_link: set[int] | None = None) -> tuple[str, str]:
    """Da dove arriva un completamento: (``tipo``, ``dettaglio``). ``tipo`` è una chiave di ``COME``.

    Portale e link aperto sono la stessa cosa per chi guarda («Online»): cambia solo il dettaglio."""
    calc = rec.completion_calculation_snapshot_json or {}
    if calc.get("modalita") == "ELEARNING":
        return ONLINE, ("link aperto" if record_da_link and rec.pk in record_da_link else "portale")
    if rec.sessione_id:
        codice = rec.session_code_snapshot or getattr(rec.sessione, "codice_sessione", "") or ""
        if getattr(rec.sessione, "modalita", "") in ("ONLINE", "REMOTO"):
            return ONLINE, f"edizione {codice}".strip()
        return AULA, codice
    origine = calc.get("origine") or ""
    if origine == "REGISTRAZIONE_DIRETTA":
        return A_MANO, rec.teacher_name_snapshot or "senza edizione"
    if origine == "CARTELLA":
        return IMPORT, "attestato da cartella"
    return IMPORT, "storico"


def _perche(a, origini, cfg_aperto: bool) -> tuple[str, str, str]:
    """(``tipo``, testo breve, dettaglio) del motivo per cui la persona deve fare il corso."""
    if a is not None and a.stato != "ESONERATO":
        if (a.note or "").startswith(PREFISSO_RIPETERE):
            motivo = "da ripetere: " + a.note[len(PREFISSO_RIPETERE):].strip()
            return ("tenuto", origini[0], motivo) if origini else ("assegnato", "Assegnato", motivo)
        chi = ""
        if a.assigned_by_id:
            u = a.assigned_by
            chi = (f"{(u.first_name or '')[:1]}. {u.last_name}".strip(". ") if u.last_name else u.username)
        quando = a.data_assegnazione.strftime("%d/%m") if a.data_assegnazione else ""
        return "assegnato", "Assegnato", " il ".join(x for x in (chi, quando) if x)
    if origini:
        return "tenuto", origini[0], "; ".join(origini[1:])
    return "facoltativo", "Facoltativo", "aperto a tutti" if cfg_aperto else ""


def righe_risultati(corso) -> list[dict]:
    """Una riga per persona: tenuti al corso (motore dei requisiti), assegnati, iscritti (e-learning,
    link aperto, edizioni), chi ha un completamento; più una riga per ogni quiz del link aperto ancora
    da abbinare. Stessa tabella per corsi e-learning e d'aula."""
    from ..models_elearning import TrainingElearningPartecipazioneAperta, TrainingElearningRispostaAperta
    from ..models_formazione import (
        TrainingAssignment,
        TrainingElearningEnrollment,
        TrainingEmployeeRecord,
        TrainingEnrollment,
    )
    from .elearning_quiz import tentativi_rimasti
    from .elearning_regole import regola_corso
    from .formazione_completamento import COMPLETATO as P_COMPLETATO
    from .formazione_completamento import DA_REGISTRARE as P_DA_REGISTRARE
    from .formazione_completamento import SCADUTO as P_SCADUTO
    from .formazione_completamento import stati_persona_corso

    assegnazioni = {}
    for a in TrainingAssignment.objects.filter(corso=corso).select_related("assigned_by").order_by("ciclo", "pk"):
        assegnazioni[a.legacy_anagrafica_id] = a  # vince l'ultimo ciclo
    iscrizioni = {}
    for e in TrainingElearningEnrollment.objects.filter(corso=corso).order_by("ciclo"):
        iscrizioni[e.legacy_anagrafica_id] = e  # vince l'ultimo ciclo
    edizioni = {}
    for en in (TrainingEnrollment.objects.filter(sessione__corso=corso).select_related("sessione")
               .order_by("sessione__data_inizio", "pk")):
        edizioni[en.legacy_anagrafica_id] = en  # vince l'ultima edizione
    record_validi = set(TrainingEmployeeRecord.objects.filter(corso=corso)
                        .values_list("legacy_anagrafica_id", flat=True))
    da_link_rec = set(TrainingElearningRispostaAperta.objects.filter(corso=corso, record__isnull=False)
                      .values_list("record_id", flat=True))
    aperte = {}
    for pa in (TrainingElearningPartecipazioneAperta.objects.filter(corso=corso, legacy_anagrafica_id__isnull=False)
               .order_by("registrato_il")):
        aperte[pa.legacy_anagrafica_id] = pa
    tenuti = tenuti_con_origini(corso)
    ids = set(assegnazioni) | set(iscrizioni) | set(edizioni) | record_validi | set(aperte) | set(tenuti)
    anag, azi = _anagrafica(ids), _aziendale(ids)
    regola = regola_corso(corso) if corso.is_elearning else None
    oggi = timezone.localdate()
    stati_p = stati_persona_corso(corso, ids, oggi=oggi)
    from .training_eligibility import _cessati_ids
    cessati = _cessati_ids() & ids
    cfg_aperto = bool(getattr(corso, "elearning_self_service", False))
    n_slide_corso = corso.slides.filter(is_active=True).count() if corso.is_elearning else 0
    righe = []
    for lid in ids:
        a, e, en = assegnazioni.get(lid), iscrizioni.get(lid), edizioni.get(lid)
        sp = stati_p.get(lid)
        rec = sp.record if sp is not None else None
        rec_valido = rec if sp is not None and sp.codice == P_COMPLETATO else None
        aperta = a is not None and a.stato not in ("COMPLETATO", "ESONERATO")
        ripetere = aperta and (a.note or "").startswith(PREFISSO_RIPETERE)
        e_ciclo = None if (e is not None and a is not None and e.ciclo < a.ciclo) else e
        etichetta = ""
        if a is not None and a.stato == "ESONERATO":
            stato = ESONERATO
        elif ripetere:
            stato = DA_RIPETERE
        elif rec_valido is not None and not aperta:
            stato = COMPLETATO
        elif e_ciclo is not None and e_ciclo.stato == "COMPLETATO" and rec_valido is not None:
            stato = COMPLETATO
        elif sp is not None and sp.codice == P_DA_REGISTRARE:
            stato, etichetta = IN_CORSO, "Da registrare"
        elif e_ciclo is None and lid in aperte and not aperte[lid].completata_il:
            stato = IN_CORSO
        elif e_ciclo is not None and e_ciclo.stato == "NON_SUPERATO":
            stato = NON_SUPERATO
        elif e_ciclo is not None and e_ciclo.stato != "COMPLETATO" and (
                e_ciclo.stato == "IN_CORSO" or e_ciclo.ultima_slide_ordine):
            stato = IN_CORSO
        elif en is not None and en.stato in ("ISCRITTO", "IN_CORSO") and not en.sessione.is_approvata:
            stato = IN_CORSO
        elif sp is not None and sp.codice == P_SCADUTO and not aperta:
            stato = SCADUTO
        else:
            stato = DA_INIZIARE
            if en is not None and en.stato == "ASSENTE" and not aperta:
                etichetta = en.esito_label  # «Non fatto in tempo» dalle edizioni online
        r = anag.get(lid, {})
        tot = (e.n_slide_totali if e else 0) or 0
        viste = (e.ultima_slide_ordine if e else 0) or 0
        pa = aperte.get(lid)
        if e is None and pa is not None:
            tot = n_slide_corso
            viste = len(pa.slide_viste or {})
        # Da dove: il completamento che conta; senza, la strada su cui la persona sta lavorando.
        come, come_det = "", ""
        if rec is not None and stato in (COMPLETATO, SCADUTO, DA_RIPETERE):
            come, come_det = origine_record(rec, da_link_rec)
        elif e is not None and (e.ultima_slide_ordine or e.n_tentativi):
            come, come_det = ONLINE, "portale"
        elif pa is not None:
            come, come_det = ONLINE, "link aperto"
        elif en is not None and stato == IN_CORSO:
            come, come_det = (ONLINE if en.sessione.modalita in ("ONLINE", "REMOTO") else AULA), \
                f"iscritto {en.sessione.codice_sessione}"
        perche_tipo, perche, perche_det = _perche(a, tenuti.get(lid), cfg_aperto)
        if a is not None and a.stato == "ESONERATO":
            perche_tipo, perche, perche_det = ("tenuto" if lid in tenuti else "facoltativo"), \
                (tenuti[lid][0] if lid in tenuti else "Esonerato"), a.note or ""
        # Tenuto ma senza nessun aggancio: nessuno gli ha chiesto niente, quindi niente promemoria.
        scoperto = (lid in tenuti and not aperta and stato in (DA_INIZIARE, SCADUTO)
                    and not (en is not None and en.stato in ("ISCRITTO", "IN_CORSO")) and lid not in cessati)
        scadenza = a.due_date if aperta else None
        righe.append({
            "legacy_id": lid,
            "nome": _nome(r, lid),
            "reparto": azi.get(lid, {}).get("reparto") or r.get("reparto") or "",
            "mansione": r.get("mansione") or "",
            "assegnato": a is not None,
            "assegnazione": a,
            "perche_tipo": perche_tipo, "perche": perche, "perche_det": perche_det,
            "tenuto": lid in tenuti,
            "scoperto": scoperto,
            "scadenza": scadenza,
            "in_ritardo": bool(scadenza and scadenza < oggi and stato not in (COMPLETATO, ESONERATO)
                               and lid not in cessati),
            "cessato": lid in cessati,
            "stato": stato, "etichetta": etichetta or ETICHETTE[stato], "tono": TONI[stato],
            "enrollment": e,
            "edizione": en,
            "slide": f"{viste}/{tot}" if tot else "—",
            "slide_pct": min(100, round(100 * viste / tot)) if tot else (100 if stato == COMPLETATO else 0),
            "best": e.best_punteggio_pct if e else None,
            "tentativi": e.n_tentativi if e else 0,
            "minuti": round((e.secondi_accreditati or 0) / 60) if e else (round((pa.secondi or 0) / 60) if pa else 0),
            "completato_il": rec.data_completamento if rec is not None and stato in (COMPLETATO, SCADUTO, DA_RIPETERE) else None,
            "valido_fino": rec.data_scadenza if rec is not None and stato in (COMPLETATO, SCADUTO, DA_RIPETERE) else None,
            "come": come, "come_label": COME.get(come, ""), "come_det": come_det,
            "da_link_aperto": come_det == "link aperto",
            "esauriti": bool(regola and e and e.stato != "COMPLETATO" and tentativi_rimasti(e, regola) == 0),
            "ha_utente": bool(r.get("utente_id")),
            "ripetibile": rec is not None and stato in (COMPLETATO, SCADUTO, NON_SUPERATO),
        })
    # Quiz arrivati dal link aperto con un nome che non porta a un solo dipendente.
    for ra in TrainingElearningRispostaAperta.objects.filter(
            corso=corso, stato=TrainingElearningRispostaAperta.DA_ABBINARE).order_by("-inviato_il")[:200]:
        righe.append({
            "legacy_id": None, "risposta_id": ra.pk,
            "nome": f"{ra.cognome.upper()} {ra.nome}".strip() + " (nome scritto)",
            "reparto": "", "mansione": "", "assegnato": False, "assegnazione": None,
            "perche_tipo": "link", "perche": "Link aperto", "perche_det": "", "tenuto": False, "scoperto": False,
            "scadenza": None, "in_ritardo": False, "cessato": False,
            "stato": DA_ABBINARE, "etichetta": ETICHETTE[DA_ABBINARE], "tono": TONI[DA_ABBINARE],
            "enrollment": None, "edizione": None, "slide": "—", "slide_pct": 100 if ra.superato else 0,
            "best": ra.punteggio_pct, "tentativi": 1, "minuti": 0, "completato_il": None, "valido_fino": None,
            "come": ONLINE, "come_label": COME[ONLINE], "come_det": "link aperto", "da_link_aperto": True,
            "esauriti": False, "ha_utente": False, "ripetibile": False,
        })
    righe.sort(key=lambda x: (ORDINE.index(x["stato"]), not x["in_ritardo"], x["nome"]))
    return righe


def numeri(righe: list[dict]) -> dict:
    """Numeri della pagina del corso: solo persone in forza (gli ex dipendenti non contano) e
    senza i quiz da abbinare (non sono ancora una persona)."""
    da_abbinare = sum(1 for r in righe if r["stato"] == DA_ABBINARE)
    righe = [r for r in righe if not r.get("cessato") and r["stato"] != DA_ABBINARE]
    conta = {k: 0 for k in ETICHETTE}
    for r in righe:
        conta[r["stato"]] += 1
    conta[DA_ABBINARE] = da_abbinare
    tot = len(righe) - conta[ESONERATO]
    iniziati = sum(1 for r in righe if r["stato"] in (IN_CORSO, COMPLETATO, NON_SUPERATO, DA_RIPETERE))
    punteggi = [float(r["best"]) for r in righe if r["best"] is not None]
    tentati = [r["tentativi"] for r in righe if r["tentativi"]]
    minuti = [r["minuti"] for r in righe if r["minuti"]]
    return {
        "persone": tot,
        "righe": len(righe) + da_abbinare,
        "assegnati": sum(1 for r in righe if r["assegnato"]),
        "tenuti": sum(1 for r in righe if r["tenuto"]),
        "scoperti": sum(1 for r in righe if r["scoperto"]),
        "conta": conta,
        "iniziati": iniziati,
        "completati_pct": round(100 * conta[COMPLETATO] / tot) if tot else 0,
        "media_punteggio": round(sum(punteggi) / len(punteggi)) if punteggi else None,
        "media_tentativi": round(sum(tentati) / len(tentati), 1) if tentati else None,
        "media_minuti": round(sum(minuti) / len(minuti)) if minuti else None,
        "in_ritardo": sum(1 for r in righe if r["in_ritardo"]),
    }


def domande_difficili(corso, limite: int = 6) -> list[dict]:
    from ..models_formazione import TrainingQuizAttempt
    stat: dict = {}
    for rj in (TrainingQuizAttempt.objects.filter(corso=corso, stato="INVIATO")
               .values_list("risposte_json", flat=True)):
        for v in (rj or {}).get("risposte", []) if isinstance(rj, dict) else []:
            testo = v.get("domanda") or ""
            s = stat.setdefault(testo, {"domanda": testo, "totale": 0, "errate": 0})
            s["totale"] += 1
            s["errate"] += 0 if v.get("giusta") else 1
    elenco = [dict(s, pct=round(100 * s["errate"] / s["totale"])) for s in stat.values() if s["totale"]]
    elenco.sort(key=lambda s: (-s["pct"], -s["errate"]))
    return elenco[:limite]


# ─────────────────────────────────────────────────────────────────────────────
# Persone assegnabili (pannello «Assegna»)
# ─────────────────────────────────────────────────────────────────────────────

def persone_assegnabili(corso) -> list[dict]:
    from ..models import DipendenteAnagraficaAziendale
    from ..models_formazione import TrainingAssignment

    from .esterni import togli_esterni
    attivi = togli_esterni(DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=True)
                           .values_list("legacy_anagrafica_id", flat=True))
    anag, azi = _anagrafica(attivi), _aziendale(attivi)
    # Escluso solo chi ha già un'assegnazione aperta: chi ha completato (o è stato esonerato) un ciclo
    # precedente resta assegnabile per il rinnovo.
    assegnati = set(TrainingAssignment.objects.filter(corso=corso).exclude(stato__in=("COMPLETATO", "ESONERATO"))
                    .values_list("legacy_anagrafica_id", flat=True))
    # Completato = ha un completamento valido del corso, da qualunque strada (aula, link aperto, sessione).
    from .formazione_completamento import ids_con_completamento_valido
    completati = ids_con_completamento_valido(corso, attivi)
    out = []
    for lid in attivi:
        r = anag.get(lid)
        if r is None or lid in assegnati:
            continue
        out.append({
            "legacy_id": lid, "nome": _nome(r, lid),
            "reparto": azi.get(lid, {}).get("reparto") or r.get("reparto") or "",
            "area": azi.get(lid, {}).get("area") or "",
            "mansione": r.get("mansione") or "",
            "ha_utente": bool(r.get("utente_id")),
            "completato": lid in completati,
        })
    out.sort(key=lambda x: x["nome"])
    return out


def persone_iscrivibili(sessione, *, con_iscritti: bool = False) -> list[dict]:
    """Dipendenti attivi non ancora iscritti alla sessione, con lo stato rispetto al corso.

    ``stato``: ``da_formare`` (nessun completamento valido), ``in_scadenza`` (scade entro
    ``GIORNI_PREAVVISO`` giorni), ``in_regola``. ``assegnato`` = ha un'assegnazione aperta del corso.
    ``manca`` = prerequisiti obbligatori non completati. ``con_iscritti``: anche chi è già iscritto, con
    ``iscritto`` vero (la pagina lo nasconde e lo rimostra se viene tolto)."""
    from datetime import timedelta

    from ..models import DipendenteAnagraficaAziendale
    from ..models_formazione import TrainingAssignment, TrainingEmployeeRecord, TrainingEnrollment

    corso = sessione.corso
    from .esterni import togli_esterni
    attivi = togli_esterni(DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=True)
                           .values_list("legacy_anagrafica_id", flat=True))
    anag, azi = _anagrafica(attivi), _aziendale(attivi)
    iscritti = set(TrainingEnrollment.objects.filter(sessione=sessione).values_list("legacy_anagrafica_id", flat=True))
    assegnati = set(TrainingAssignment.objects.filter(corso=corso).exclude(stato__in=("COMPLETATO", "ESONERATO"))
                    .values_list("legacy_anagrafica_id", flat=True))
    from ..scadenze_soglie import GIORNI_PREAVVISO
    from .training_eligibility import prerequisiti_mancanti_molti
    manca = prerequisiti_mancanti_molti(corso, attivi)
    oggi = timezone.localdate()
    tra90 = oggi + timedelta(days=GIORNI_PREAVVISO)
    migliore: dict[int, object] = {}
    for lid, scad in (TrainingEmployeeRecord.objects.filter(corso=corso, idoneo=True, data_completamento__lte=oggi)
                      .values_list("legacy_anagrafica_id", "data_scadenza")):
        attuale = migliore.get(lid, "assente")
        if scad is None or attuale is None:
            migliore[lid] = None  # una tantum o senza scadenza: in regola per sempre
        elif attuale == "assente" or scad > attuale:
            migliore[lid] = scad
    out = []
    for lid in attivi:
        r = anag.get(lid)
        if r is None or (lid in iscritti and not con_iscritti):
            continue
        scad = migliore.get(lid, "assente")
        if scad == "assente" or (scad is not None and scad < oggi):
            stato = "da_formare"
        elif scad is not None and scad <= tra90:
            stato = "in_scadenza"
        else:
            stato = "in_regola"
        out.append({
            "legacy_id": lid, "nome": _nome(r, lid),
            "reparto": azi.get(lid, {}).get("reparto") or r.get("reparto") or "",
            "area": azi.get(lid, {}).get("area") or "",
            "mansione": r.get("mansione") or "",
            "ha_utente": bool(r.get("utente_id")),
            "stato": stato, "scadenza": scad if scad not in ("assente", None) else None,
            "assegnato": lid in assegnati,
            "iscritto": lid in iscritti, "manca": ", ".join(manca.get(lid, [])),
        })
    out.sort(key=lambda x: x["nome"])
    return out


def opzioni(persone: list[dict], chiave: str) -> list[str]:
    return sorted({p[chiave] for p in persone if p[chiave]}, key=str.lower)


# ─────────────────────────────────────────────────────────────────────────────
# Export
# ─────────────────────────────────────────────────────────────────────────────

def _d(v):
    return v.strftime("%d-%m-%Y") if v else ""


def export_esiti(corso):
    righe = righe_risultati(corso)
    intest = ["Persona", "Reparto", "Perché", "Stato", "Come", "Slide", "Miglior punteggio %", "Tentativi", "Minuti",
              "Completato il", "Valido fino al", "Entro il"]
    dati = [[r["nome"], r["reparto"], " · ".join(x for x in (r["perche"], r["perche_det"]) if x)
             + (" (non assegnato)" if r["scoperto"] else ""),
             r["etichetta"] + (" (in ritardo)" if r["in_ritardo"] else ""),
             " · ".join(x for x in (r["come_label"], r["come_det"]) if x), r["slide"],
             r["best"] if r["best"] is not None else "", r["tentativi"], r["minuti"], _d(r["completato_il"]),
             _d(r["valido_fino"]), _d(r["scadenza"])]
            for r in righe]
    return "Esiti per persona", intest, dati


def export_domande(corso):
    elenco = domande_difficili(corso, limite=500)
    return ("Analisi delle domande", ["Domanda", "Risposte date", "Errate", "% errate"],
            [[d["domanda"], d["totale"], d["errate"], d["pct"]] for d in elenco])


def export_link(corso):
    from ..models_elearning import TrainingElearningRispostaAperta
    intest = ["Cognome", "Nome", "Inviato il", "Esito", "Giuste", "Totali", "Abbinamento", "Nota"]
    dati = []
    for r in TrainingElearningRispostaAperta.objects.filter(corso=corso).order_by("-inviato_il"):
        dati.append([r.cognome, r.nome, timezone.localtime(r.inviato_il).strftime("%d-%m-%Y %H:%M") if r.inviato_il else "",
                     "Superato" if r.superato else "Non superato", r.n_corrette, r.n_totali,
                     r.get_stato_display(), r.nota or ""])
    return "Risposte dal link aperto", intest, dati


def export_registro(corso):
    from .elearning_report import registro
    intest = ["Data", "Persona", "Versione", "Ciclo", "Minuti effettivi", "Slide", "Tentativi", "Punteggio %",
              "Protocollo", "Impronta"]
    dati = [[timezone.localtime(r["data"]).strftime("%d-%m-%Y %H:%M"), r["dipendente"], r["versione"], r["ciclo"],
             r["minuti_effettivi"], r["slide"], r["tentativi"], r["punteggio"], r["protocollo"], r["impronta"]]
            for r in registro(corso_id=corso.pk)]
    return "Registro dei completamenti", intest, dati


EXPORT = {"esiti": export_esiti, "domande": export_domande, "link": export_link, "registro": export_registro}
