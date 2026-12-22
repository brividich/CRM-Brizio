"""Pratiche di onboarding: piano di inserimento a fasi con scadenze.

La pratica raccoglie tutto ciò che va fatto perché un nuovo assunto entri in
servizio in regola, diviso nelle fasi di un gestionale HR:

- **Prima dell'ingresso**: documenti, comunicazione UNILAV, visite della
  mansione (visita preventiva, D.Lgs. 81/2008 art. 41 c. 2 lett. a), account;
- **Primo giorno**: badge, accoglienza e tutor, DPI della mansione (art. 77);
- **Prima settimana**: presa visione delle schede di sicurezza;
- **Primi 60 giorni**: corsi obbligatori (formazione entro 60 giorni
  dall'assunzione, Accordo Stato-Regioni), colloquio di inserimento a 30 giorni;
- **Fine periodo di prova**: valutazione ed esito.

Le scadenze si calcolano dalla data di ingresso (e dalla fine prova, letta dal
contratto in anagrafica aziendale). Visite, corsi, DPI, schede di sicurezza e
account sono **voci puntuali che si chiudono da sole** quando il portale registra
visita, corso, consegna, presa visione o account (:func:`aggiorna_pratiche`,
stessa verifica del piano cambio mansione); le altre si chiudono a mano.

La pratica può nascere **prima** che il dipendente esista (offerta accettata in
Recruiting): resta in «pre-ingresso» senza ``legacy_anagrafica_id`` e si
collega al dipendente all'assunzione (:func:`collega_dipendente`). La chiusura
non tocca il record legacy/aziendale; con voci non completate la pratica si
chiude in ``CHIUSA_CON_ECCEZIONI``.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any, Iterable

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import mansionario
from ..models import OnboardingOffboardingCampo, OnboardingPratica, OnboardingTask

logger = logging.getLogger(__name__)

T = OnboardingTask

# Ordine delle fasi e scadenza standard di ogni fase rispetto all'ingresso.
FASI_ORDINE = [T.FASE_PRE, T.FASE_GIORNO1, T.FASE_SETTIMANA1, T.FASE_60GG, T.FASE_PROVA]
FASI_OFFSET_GIORNI = {
    T.FASE_PRE: -1,          # UNILAV entro il giorno precedente l'inizio
    T.FASE_GIORNO1: 0,
    T.FASE_SETTIMANA1: 7,
    T.FASE_60GG: 60,
}
# Voci con una scadenza propria dentro la fase.
OFFSET_PER_CODICE = {
    "responsabile_colloquio_30gg": 30,
}
GIORNI_PRIMA_FINE_PROVA = {
    "responsabile_valutazione_prova": 7,
    "hr_esito_prova": 0,
}

# Voci che il portale chiude da solo guardando mansioni e richieste (``_struttura_a_posto``).
VOCE_STRUTTURA = "responsabile_struttura_mansioni"
VOCE_FORMAZIONE = "responsabile_formazione_mansione"
VOCI_STRUTTURA = (VOCE_STRUTTURA, VOCE_FORMAZIONE)

# Voci manuali sempre presenti. Visite, DPI, corsi e SDS vengono dalla mansione
# (:func:`_voci_mansione`); se la mansione non è a catalogo restano i fallback.
TASK_BASE = [
    {"codice": "hr_documenti_assunzione", "fase": T.FASE_PRE, "categoria": T.CATEGORIA_HR,
     "titolo": "Raccogliere i documenti per l'assunzione",
     "descrizione": "Documento d'identità, codice fiscale, IBAN, permesso di soggiorno se dovuto, "
                    "consenso privacy e contratto firmato."},
    {"codice": "amm_unilav", "fase": T.FASE_PRE, "categoria": T.CATEGORIA_AMMINISTRAZIONE,
     "titolo": "Inviare la comunicazione obbligatoria di assunzione (UNILAV)",
     "descrizione": "Da trasmettere entro il giorno precedente l'inizio del rapporto di lavoro."},
    {"codice": "it_account_ad", "fase": T.FASE_PRE, "categoria": T.CATEGORIA_IT, "tipo": T.TIPO_ACCOUNT,
     "titolo": "Creare account AD, email e accessi applicativi",
     "descrizione": "Utenza Active Directory, casella email, gruppi e accesso al portale. "
                    "Si chiude da sola quando l'account del portale è collegato al dipendente."},
    {"codice": "hr_badge_accessi", "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_HR,
     "titolo": "Consegnare badge e accessi fisici",
     "descrizione": "Emettere badge, chiavi e abilitare i varchi necessari alla mansione."},
    {"codice": "responsabile_postazione_affiancamento", "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_RESPONSABILE,
     "titolo": "Accogliere in reparto, preparare la postazione e assegnare il tutor",
     "descrizione": "Presentazione del reparto, postazione e strumenti pronti, affiancamento iniziale."},
    {"codice": VOCE_STRUTTURA, "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_RESPONSABILE,
     "titolo": "Assegnare ruolo, area e mansioni della struttura",
     "descrizione": "Nella pratica (riquadro «Posizione nella struttura») o nella scheda dipendente: ruolo della "
                    "struttura, area e, una per una, le mansioni previste dal ruolo (all'ingresso di norma "
                    "livello I, in formazione). Da qui dipendono competenze richieste, formazione e rischio."},
    {"codice": VOCE_FORMAZIONE, "fase": T.FASE_SETTIMANA1, "categoria": T.CATEGORIA_RESPONSABILE,
     "titolo": "Avviare la formazione sulla mansione",
     "descrizione": "Dal riquadro «Posizione nella struttura», con «Chiedi formazione»: la richiesta approvata apre la "
                    "sessione con le competenze da formare."},
    {"codice": "hr_informativa_regolamento", "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_HR,
     "titolo": "Consegnare informativa privacy e regolamento aziendale",
     "descrizione": "Con firma per ricevuta."},
    {"codice": "responsabile_colloquio_30gg", "fase": T.FASE_60GG, "categoria": T.CATEGORIA_RESPONSABILE,
     "titolo": "Colloquio di inserimento a 30 giorni",
     "descrizione": "Verificare con il nuovo assunto e il tutor come procede l'inserimento."},
    {"codice": "responsabile_valutazione_prova", "fase": T.FASE_PROVA, "categoria": T.CATEGORIA_RESPONSABILE,
     "titolo": "Valutazione di fine periodo di prova",
     "descrizione": "Giudizio del responsabile, da dare almeno una settimana prima della fine della prova."},
    {"codice": "hr_esito_prova", "fase": T.FASE_PROVA, "categoria": T.CATEGORIA_HR,
     "titolo": "Registrare l'esito del periodo di prova",
     "descrizione": "Superamento o recesso, comunicato per iscritto entro la fine della prova."},
]

# Fallback quando la mansione non ha requisiti a catalogo.
TASK_FALLBACK = {
    "visita": {"codice": "visita_preassuntiva", "fase": T.FASE_PRE, "categoria": T.CATEGORIA_HR,
               "tipo": T.TIPO_VISITA,
               "titolo": "Programmare la visita medica preventiva",
               "descrizione": "Con il medico competente, prima dell'adibizione alla mansione. "
                              "Si chiude da sola quando la visita è registrata."},
    "dpi": {"codice": "dpi_consegna_iniziale", "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_DPI,
            "titolo": "Consegnare i DPI previsti dal mansionario",
            "descrizione": "Verificare e consegnare i DPI obbligatori per la mansione, con firma di consegna."},
    "corsi": {"codice": "formazione_corsi_obbligatori", "fase": T.FASE_60GG, "categoria": T.CATEGORIA_HR,
              "titolo": "Iscrivere ai corsi di formazione obbligatori",
              "descrizione": "Formazione generale e specifica entro 60 giorni dall'assunzione."},
}


def _workflow_task_code(field_key: str) -> str:
    safe = "".join(
        ch if ch.isalnum() else "_"
        for ch in (field_key or "").strip().lower()
    ).strip("_")
    return f"campo_{safe or 'configurato'}"[:60]


def _configured_field_tasks() -> list[dict[str, Any]]:
    """Task derivati dai campi configurati per la fase ONBOARDING (prima dell'ingresso)."""
    configured = OnboardingOffboardingCampo.objects.filter(
        fase=OnboardingOffboardingCampo.FASE_ONBOARDING,
        is_active=True,
    ).order_by("ordine", "campo_label")
    tasks: list[dict[str, Any]] = []
    for item in configured:
        parts = []
        if item.sezione:
            parts.append(f"Sezione + Nuovo dipendente: {item.sezione}.")
        if item.note:
            parts.append(item.note)
        if item.obbligatorio:
            parts.append("Campo marcato come obbligatorio nel workflow.")
        tasks.append({
            "codice": _workflow_task_code(item.campo_key),
            "fase": T.FASE_PRE,
            "categoria": item.categoria,
            "titolo": f"Verificare {item.campo_label}",
            "descrizione": " ".join(parts).strip(),
        })
    return tasks


def _categorie_dpi_obbligatorie() -> list[str]:
    """Nomi delle categorie DPI obbligatorie da mansionario (vuoto se modulo assente)."""
    try:
        from dpi.models import CategoriaDPI
    except Exception:
        return []
    return list(
        CategoriaDPI.objects
        .filter(is_active=True, obbligatoria_mansionario=True)
        .order_by("order_index", "nome")
        .values_list("nome", flat=True)
    )


def _corsi_obbligatori(
    legacy_id: int | None,
    mansione_nome: str,
    reparto_nome: str,
    ruolo_ids: Iterable[int] | None,
) -> list[str]:
    """Titoli dei corsi/piani obbligatori dalle ``TrainingRequirementRule`` (fallback).

    Match difensivo su regole attive e obbligatorie per mansione (nome), ruoli
    operativi o singolo dipendente. Se nulla matcha ritorna lista vuota.
    """
    from ..models_formazione import TrainingRequirementRule

    conds: list[Q] = []
    if legacy_id:
        conds.append(Q(legacy_anagrafica_id=legacy_id))
    if mansione_nome:
        mansione = mansionario.mansione_per_nome(mansione_nome)
        if mansione is not None:
            conds.append(Q(mansione=mansione))
    ruolo_ids = [int(r) for r in (ruolo_ids or []) if r]
    if ruolo_ids:
        conds.append(Q(ruolo_operativo_id__in=ruolo_ids))
        # Le mansioni lavorative del ruolo: chi entra le farà, la formazione va pianificata subito.
        conds.append(Q(competenza__ruoli__id__in=ruolo_ids, competenza__attiva=True))
    if not conds:
        return []

    query = conds[0]
    for cond in conds[1:]:
        query |= cond

    titoli: list[str] = []
    for rule in (
        TrainingRequirementRule.objects
        .filter(query, is_active=True, is_mandatory=True)
        .select_related("corso", "piano").distinct()
    ):
        if rule.corso_id and rule.corso:
            titoli.append(rule.corso.titolo)
        elif rule.piano_id and rule.piano:
            titoli.append(f"Piano: {rule.piano.nome}")

    seen: set[str] = set()
    out: list[str] = []
    for titolo in titoli:
        if titolo not in seen:
            seen.add(titolo)
            out.append(titolo)
    return out


def _corsi_richiesti(legacy_id, mansione: str, ruolo_ids, *, fallback=None) -> list:
    """Corsi obbligatori per chi entra con ``mansione`` (e ``ruolo_ids``), ordinati per titolo.

    Motore unico (``services.requisiti.requisiti_formazione``) su una persona simulata: la scheda
    del dipendente se esiste (area, anagrafiche doppie) con la mansione della pratica, altrimenti
    una persona nuova in forza. I ruoli scelti nella pratica non sono ancora assegnati: le loro
    regole (ruolo operativo e mansioni lavorative del ruolo) si aggiungono qui. Se il motore non
    risponde restano i corsi della mansione più quelli «Obbligatorio per tutti»."""
    from dataclasses import replace

    from ..models_formazione import TrainingCourse, TrainingRequirementRule
    from ..reportistica.dati import Dipendente
    from . import requisiti as motore

    oggi = timezone.localdate()
    ids: set[int] = set()
    try:
        ctx = motore.ambito(oggi)
        pid = int(legacy_id or 0)
        esistente = next((p for p in ctx._tutti() if pid and pid in p.tutti_gli_id), None) if pid else None
        if esistente is not None:
            persona = replace(esistente, mansione=(mansione or esistente.mansione or "").strip(),
                              data_cessazione=None, attivo_legacy=True, data_assunzione=None)
        else:
            persona = Dipendente(id=pid, nominativo="", mansione=(mansione or "").strip())
        ids |= set(motore.requisiti_formazione(ctx, {persona.id: persona}).get(persona.id, {}))
    except Exception:
        logger.warning("onboarding: requisiti di formazione dal motore non disponibili", exc_info=True)
        ids |= {c.pk for c in ((fallback or {}).get("corsi") or [])}
        ids |= set(TrainingCourse.objects.filter(obbligatorio=True, is_active=True).values_list("pk", flat=True))
    ruolo_ids = [int(r) for r in (ruolo_ids or []) if r]
    if ruolo_ids:
        regole = [r for r in TrainingRequirementRule.objects.filter(
            Q(ruolo_operativo_id__in=ruolo_ids) | Q(competenza__ruoli__id__in=ruolo_ids, competenza__attiva=True),
            is_active=True, is_mandatory=True).distinct() if motore._regola_in_vigore(r, oggi)]
        ids |= {r.corso_id for r in regole if r.corso_id}
        piani = {r.piano_id for r in regole if r.piano_id}
        if piani:
            ids |= set(TrainingCourse.objects.filter(piano_id__in=piani, is_active=True).values_list("pk", flat=True))
    if not ids:
        return []
    return list(TrainingCourse.objects.filter(pk__in=ids, is_active=True).order_by("titolo"))


def _sds_della_mansione(mansione: str) -> int:
    """Quante schede di sicurezza correnti sono dovute per la mansione (0 se nessuna)."""
    if not mansione:
        return 0
    try:
        from schede_sicurezza.services.assegnazioni import _mansione_per_nome, conteggio_sds_per_mansione
        m = _mansione_per_nome(mansione)
        return conteggio_sds_per_mansione([m.pk]).get(m.pk, 0) if m else 0
    except Exception:
        logger.debug("Conteggio SDS per mansione %s non disponibile", mansione, exc_info=True)
        return 0


def _voci_mansione(*, legacy_id, mansione: str, reparto: str, ruolo_ids) -> list[dict[str, Any]]:
    """Voci puntuali dalla mansione: una per visita, DPI, corso; più le SDS.

    Se la mansione non ha un requisito a catalogo resta la voce generica di
    fallback (con le regole formative o il flag DPI globale in descrizione).
    """
    requisiti = mansionario.requisiti_per_nome_mansione(mansione) if mansione else mansionario.requisiti_vuoti()
    voci: list[dict[str, Any]] = []

    visite = requisiti.get("visite") or []
    for tipo in visite:
        voci.append({"codice": f"visita_{tipo.pk}", "fase": T.FASE_PRE, "categoria": T.CATEGORIA_HR,
                     "tipo": T.TIPO_VISITA, "riferimento_id": tipo.pk,
                     "titolo": f"Visita medica: {tipo.nome}",
                     "descrizione": "Prima dell'adibizione alla mansione (visita preventiva). "
                                    "Si chiude da sola quando la visita è registrata."})
    if not visite:
        voci.append(dict(TASK_FALLBACK["visita"]))

    categorie = requisiti.get("dpi") or []
    for cat in categorie:
        voci.append({"codice": f"dpi_{cat.pk}", "fase": T.FASE_GIORNO1, "categoria": T.CATEGORIA_DPI,
                     "tipo": T.TIPO_DPI, "riferimento_id": cat.pk,
                     "titolo": f"Consegnare DPI: {cat.nome}",
                     "descrizione": "Si chiude da sola quando la consegna è registrata nel modulo DPI."})
    if not categorie:
        voce = dict(TASK_FALLBACK["dpi"])
        globali = _categorie_dpi_obbligatorie()
        if globali:
            voce["descrizione"] += " Categorie obbligatorie: " + ", ".join(globali) + "."
        voci.append(voce)

    # Corsi: dal motore dei requisiti con la persona simulata sulla mansione (mansione e fattori di
    # rischio, esposizioni, regole in vigore, piani espansi nei loro corsi, processi, «Obbligatorio
    # per tutti») più le regole dei ruoli scelti nella pratica. Prima: solo i corsi della mansione.
    corsi = _corsi_richiesti(legacy_id, mansione, ruolo_ids, fallback=requisiti)
    for corso in corsi:
        voci.append({"codice": f"corso_{corso.pk}", "fase": T.FASE_60GG, "categoria": T.CATEGORIA_HR,
                     "tipo": T.TIPO_FORMAZIONE, "riferimento_id": corso.pk,
                     "titolo": f"Corso: {corso.titolo}",
                     "descrizione": "Entro 60 giorni dall'assunzione. Si chiude da sola quando il corso "
                                    "risulta completato (anche formazione pregressa)."})
    if not corsi:
        voce = dict(TASK_FALLBACK["corsi"])
        regole = _corsi_obbligatori(legacy_id, mansione, reparto, ruolo_ids)
        if regole:
            voce["descrizione"] += " Corsi obbligatori applicabili: " + ", ".join(regole) + "."
        voci.append(voce)

    n_sds = _sds_della_mansione(mansione)
    if n_sds:
        voci.append({"codice": "sds_presa_visione", "fase": T.FASE_SETTIMANA1, "categoria": T.CATEGORIA_DPI,
                     "tipo": T.TIPO_SDS,
                     "titolo": f"Presa visione delle schede di sicurezza ({n_sds})",
                     "descrizione": "Prodotti chimici della mansione. Si chiude da sola quando "
                                    "tutte le schede risultano lette dal portale."})
    return voci


def task_definitions(
    *,
    legacy_id: int | None = None,
    mansione: str = "",
    reparto: str = "",
    ruolo_ids: Iterable[int] | None = None,
) -> list[dict[str, Any]]:
    """Voci della pratica, già ordinate per fase (dict pronti per ``OnboardingTask``)."""
    voci = [dict(t) for t in TASK_BASE]
    voci += _voci_mansione(legacy_id=legacy_id, mansione=mansione, reparto=reparto, ruolo_ids=ruolo_ids)
    codici = {v["codice"] for v in voci}
    for voce in _configured_field_tasks():
        if voce["codice"] not in codici:
            voci.append(voce)
            codici.add(voce["codice"])

    posizione = {fase: i for i, fase in enumerate(FASI_ORDINE)}
    for i, voce in enumerate(voci):
        voce.setdefault("tipo", T.TIPO_MANUALE)
        voce.setdefault("riferimento_id", None)
        voce["ordine"] = posizione[voce["fase"]] * 100 + i
    voci.sort(key=lambda v: v["ordine"])
    return voci


def scadenza_voce(fase: str, codice: str, ingresso: date | None, fine_prova: date | None) -> date | None:
    """Scadenza di una voce dalla data di ingresso (o dalla fine prova)."""
    if fase == T.FASE_PROVA:
        if not fine_prova:
            return None
        return fine_prova - timedelta(days=GIORNI_PRIMA_FINE_PROVA.get(codice, 0))
    if not ingresso:
        return None
    giorni = OFFSET_PER_CODICE.get(codice, FASI_OFFSET_GIORNI.get(fase, 0))
    return ingresso + timedelta(days=giorni)


def fine_prova_da_contratto(legacy_id: int | None) -> date | None:
    """Fine del periodo di prova registrata in anagrafica aziendale, se c'è."""
    if not legacy_id:
        return None
    from ..models import DipendenteAnagraficaAziendale
    return (
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=legacy_id)
        .values_list("prova_data_fine", flat=True).first()
    )


def genera_task_pratica(pratica: OnboardingPratica, *, ruolo_ids: Iterable[int] | None = None) -> int:
    """Crea le voci mancanti della pratica (idempotente per codice). Ritorna quante ne crea."""
    esistenti = set(pratica.tasks.values_list("codice", flat=True))
    nuove = [
        OnboardingTask(
            pratica=pratica,
            codice=voce["codice"],
            categoria=voce["categoria"],
            titolo=voce["titolo"][:200],
            descrizione=voce["descrizione"],
            fase=voce["fase"],
            ordine=voce["ordine"],
            tipo=voce["tipo"],
            riferimento_id=voce["riferimento_id"],
            scadenza=scadenza_voce(voce["fase"], voce["codice"], pratica.data_assunzione, pratica.fine_prova),
        )
        for voce in task_definitions(
            legacy_id=pratica.legacy_anagrafica_id,
            mansione=pratica.mansione,
            reparto=pratica.reparto,
            ruolo_ids=ruolo_ids,
        )
        if voce["codice"] not in esistenti
    ]
    # Uno per volta: su SQL Server un INSERT a lotti con un solo scarto
    # invaliderebbe l'intera transazione (vedi bulk + savepoint).
    for task in nuove:
        task.save()
    return len(nuove)


def ricalcola_scadenze(pratica: OnboardingPratica) -> int:
    """Riallinea le scadenze delle voci aperte a ingresso e fine prova correnti."""
    aggiornate = 0
    for task in pratica.tasks.filter(stato=OnboardingTask.STATO_DA_FARE):
        nuova = scadenza_voce(task.fase, task.codice, pratica.data_assunzione, pratica.fine_prova)
        if nuova != task.scadenza:
            task.scadenza = nuova
            task.save(update_fields=["scadenza", "updated_at"])
            aggiornate += 1
    return aggiornate


def _caporeparto_emails(reparto_nome: str) -> list[str]:
    """Email di notifica del caporeparto del reparto (CAR), se presente.

    NB responsabile effettivo: quando un'area aziendale ha un responsabile
    diverso dal caporeparto, la fonte preferenziale a valle è il denormalizzato
    ``DipendenteAnagraficaAziendale.caporeparto_legacy_id`` (già scritto dal
    responsabile effettivo in :func:`anagrafica.views._sync_aziendale_from_reparto`).
    Questo helper resta a livello di reparto: notifica il CAR del reparto, dato
    che riceve solo il nome reparto (nessuna area nel contesto).
    """
    if not reparto_nome:
        return []
    try:
        from core.legacy_models import AnagraficaDipendente
        from ..models import Reparto
        rep = Reparto.objects.filter(nome__iexact=reparto_nome.strip()).first()
        if not rep or not rep.caporeparto_legacy_id:
            return []
        # NB: in anagrafica_dipendenti `email` è il login legacy → usare email_notifica.
        email = (
            AnagraficaDipendente.objects
            .filter(id=rep.caporeparto_legacy_id)
            .values_list("email_notifica", flat=True)
            .first()
        ) or ""
        return [email.strip()] if email.strip() else []
    except Exception:
        logger.debug("Risoluzione email caporeparto fallita per reparto=%s", reparto_nome, exc_info=True)
        return []


def _preposti_emails(legacy_id: int | None) -> list[str]:
    """Email di chi approva le richieste DPI del dipendente (CAR/responsabile/preposto)."""
    if not legacy_id:
        return []
    try:
        from dpi.flusso import _email_persona, approvatori_di

        return sorted({e for e in (_email_persona(i) for i in approvatori_di(legacy_id)) if e}, key=str.lower)
    except Exception:
        logger.debug("Risoluzione preposti fallita per %s", legacy_id, exc_info=True)
        return []


from automazioni.managed_flows import event_flow


@event_flow("onboarding_dpi_rischio", skipped_result=None)
def notifica_assegnazione_mansione_rischio(
    *,
    dipendente_nome: str,
    mansione: str,
    reparto: str = "",
    requisiti: dict | None = None,
    legacy_id: int | None = None,
) -> None:
    """All'assegnazione di una mansione con requisiti DPI notifica via email il
    magazzino DPI (DPI da distribuire: Impostazioni DPI «Magazzino» + SiteConfig
    ``dpi_amm_emails``) e il preposto/CAR (controllo uso effettivo DPI: chi approva
    le richieste DPI del dipendente, ripiego caporeparto del reparto e ``dpi_car_emails``).

    Fail-open: nessuna eccezione propagata (l'onboarding non deve rompersi se
    la mail non parte). Non invia nulla se la mansione non richiede DPI.
    """
    try:
        from core.email_utils import send_hub_mail
        from .reminders import get_reminder_recipients

        if requisiti is None:
            requisiti = (
                mansionario.requisiti_per_nome_mansione(mansione)
                if mansione else mansionario.requisiti_vuoti()
            )
        categorie = [c.nome for c in requisiti.get("dpi", [])]
        if not categorie:
            return  # non è una mansione di rischio (nessun DPI richiesto)

        elenco = ", ".join(categorie)
        nome = dipendente_nome or "nuovo assunto"
        rep_txt = f" — reparto {reparto}" if reparto else ""

        from dpi.flusso import destinatari_magazzino

        amm = list(destinatari_magazzino())
        amm += [e for e in get_reminder_recipients("dpi_amm_emails") if e.lower() not in {a.lower() for a in amm}]
        if amm:
            send_hub_mail(
                subject=f"[DPI] Da distribuire — {nome} ({mansione})",
                body_text=(
                    f"Assegnata la mansione «{mansione}» a {nome}{rep_txt}.\n\n"
                    f"DPI da preparare e consegnare: {elenco}."
                ),
                recipients=amm,
                title="DPI da distribuire",
                email_type="Anagrafica HR",
                section_label="Onboarding",
                fail_silently=True,
            )

        car = _preposti_emails(legacy_id) or _caporeparto_emails(reparto) or get_reminder_recipients("dpi_car_emails")
        if car:
            send_hub_mail(
                subject=f"[DPI] Controllo uso — {nome} ({mansione})",
                body_text=(
                    f"{nome} è stato assegnato alla mansione «{mansione}»{rep_txt}.\n\n"
                    f"Verificare l'uso effettivo dei DPI previsti: {elenco}."
                ),
                recipients=car,
                title="Controllo uso DPI",
                email_type="Anagrafica HR",
                section_label="Onboarding",
                fail_silently=True,
            )
    except Exception:
        logger.warning("Notifica mansione di rischio fallita (mansione=%s)", mansione, exc_info=True)


def registra_formazione_pregressa(
    legacy_id: int,
    items: Iterable[dict[str, Any]],
    *,
    user=None,
) -> int:
    """Registra la formazione sicurezza pregressa dichiarata in preinserimento.

    ``items`` = iterabile di ``{"corso_id": int, "data": date}``. Per ogni corso
    crea un ``TrainingEmployeeRecord`` con gli snapshot storici e marca la
    scadenza formazione da ricalcolare. Ritorna il numero di record creati.
    Idempotente: salta i corsi già presenti nello storico del dipendente.
    """
    from ..models import _add_months
    from ..models_formazione import TrainingDeadline, TrainingEmployeeRecord

    items = [it for it in (items or []) if it.get("corso_id") and it.get("data")]
    if not items:
        return 0

    creati = 0
    for it in items:
        corso_id = int(it["corso_id"])
        data = it["data"]
        if isinstance(data, str):
            from django.utils.dateparse import parse_date
            data = parse_date(data)
        if data is None or data > timezone.localdate():
            # Mai un completamento nel futuro (analisi 10/12/2026).
            continue
        if TrainingEmployeeRecord.objects.filter(
            legacy_anagrafica_id=legacy_id, corso_id=corso_id
        ).exists():
            continue
        try:
            from ..models_formazione import TrainingCourse
            corso = TrainingCourse.objects.select_related("piano").filter(pk=corso_id).first()
            if corso is None:
                continue
            validita = corso.validita_mesi or 0
            scad = _add_months(data, validita) if validita > 0 else None
            TrainingEmployeeRecord.objects.create(
                corso=corso,
                legacy_anagrafica_id=legacy_id,
                data_completamento=data,
                idoneo=True,
                data_scadenza=scad,
                validato_da=user,
                validato_il=timezone.localdate(),
                note="Formazione pregressa dichiarata in preinserimento.",
                course_code_snapshot=corso.codice,
                course_title_snapshot=corso.titolo,
                course_version_snapshot=corso.versione,
                plan_code_snapshot=corso.piano.codice if corso.piano_id else "",
                plan_name_snapshot=corso.piano.nome if corso.piano_id else "",
                validity_months_snapshot=validita,
            )
            from .formazione_completamento import dopo_completamento
            dopo_completamento(TrainingEmployeeRecord.objects.filter(
                legacy_anagrafica_id=legacy_id, corso_id=corso_id).order_by("-pk").first(), user, storico=True)
            creati += 1
        except Exception:
            logger.warning("Registrazione formazione pregressa fallita (corso=%s)", corso_id, exc_info=True)
    return creati


def avvia_onboarding(
    *,
    legacy_id: int | None,
    dipendente_nome: str,
    reparto: str = "",
    mansione: str = "",
    data_assunzione=None,
    fine_prova=None,
    note_hr: str = "",
    user=None,
    ruolo_ids: Iterable[int] | None = None,
    notifica_dpi: bool = True,
) -> OnboardingPratica:
    """Crea una pratica onboarding con il piano a fasi, in transazione.

    ``legacy_id`` può mancare (pre-ingresso da offerta accettata): la pratica si
    collega al dipendente con :func:`collega_dipendente`. Se ``notifica_dpi`` e
    la mansione richiede DPI, avvisa AMM e caporeparto (fuori transazione).
    """
    with transaction.atomic():
        pratica = OnboardingPratica.objects.create(
            legacy_anagrafica_id=legacy_id or None,
            dipendente_nome=dipendente_nome,
            reparto=reparto,
            mansione=mansione,
            data_assunzione=data_assunzione,
            fine_prova=fine_prova or fine_prova_da_contratto(legacy_id),
            note_hr=note_hr,
            created_by=user,
            updated_by=user,
        )
        genera_task_pratica(pratica, ruolo_ids=ruolo_ids)
    if legacy_id:
        aggiorna_pratiche(pratiche=[pratica])
        _assegna_elearning(legacy_id)
    if notifica_dpi:
        notifica_assegnazione_mansione_rischio(
            dipendente_nome=dipendente_nome, mansione=mansione, reparto=reparto, legacy_id=legacy_id,
        )
    return pratica


def collega_dipendente(pratica: OnboardingPratica, legacy_id: int, *, user=None,
                       reparto: str = "", mansione: str = "", data_assunzione=None) -> OnboardingPratica:
    """Aggancia una pratica di pre-ingresso al dipendente appena creato.

    Aggiorna i dati che all'offerta potevano mancare, aggiunge le voci che
    dipendono dalla persona e verifica subito quelle già soddisfatte.
    """
    pratica.legacy_anagrafica_id = int(legacy_id)
    if reparto:
        pratica.reparto = reparto
    if mansione:
        pratica.mansione = mansione
    if data_assunzione:
        pratica.data_assunzione = data_assunzione
    pratica.fine_prova = pratica.fine_prova or fine_prova_da_contratto(legacy_id)
    pratica.updated_by = user
    pratica.save(update_fields=[
        "legacy_anagrafica_id", "reparto", "mansione", "data_assunzione", "fine_prova",
        "updated_by", "updated_at",
    ])
    genera_task_pratica(pratica)
    ricalcola_scadenze(pratica)
    aggiorna_pratiche(pratiche=[pratica])
    _assegna_elearning(legacy_id)
    return pratica


def _assegna_elearning(legacy_id: int) -> None:
    """Nuovo ingresso: assegna subito i corsi e-learning obbligatori (dopo il commit, fail-open)."""
    def _esegui():
        try:
            from .elearning_assegnazioni import sincronizza
            sincronizza([int(legacy_id)])
        except Exception:
            logger.warning("Assegnazione e-learning all'ingresso fallita per %s", legacy_id, exc_info=True)

    transaction.on_commit(_esegui)


def pratica_aperta(legacy_id: int) -> OnboardingPratica | None:
    return (
        OnboardingPratica.objects
        .filter(legacy_anagrafica_id=legacy_id, stato__in=OnboardingPratica.STATI_APERTI)
        .order_by("-created_at")
        .first()
    )


def chiudi_pratica(pratica: OnboardingPratica, *, user=None) -> str:
    """Chiude la pratica. CHIUSA se tutti i task sono completati, altrimenti
    CHIUSA_CON_ECCEZIONI (task ancora da fare o marcati eccezione). Non blocca.
    Ritorna lo stato finale.
    """
    tasks = list(pratica.tasks.all())
    ha_non_completati = any(t.stato != OnboardingTask.STATO_COMPLETATO for t in tasks)
    pratica.stato = (
        OnboardingPratica.STATO_CHIUSA_CON_ECCEZIONI if ha_non_completati
        else OnboardingPratica.STATO_CHIUSA
    )
    pratica.closed_at = timezone.now()
    pratica.closed_by = user
    pratica.updated_by = user
    pratica.save(update_fields=["stato", "closed_at", "closed_by", "updated_by", "updated_at"])
    return pratica.stato


def annulla_pratica(pratica: OnboardingPratica, *, user=None) -> None:
    pratica.stato = OnboardingPratica.STATO_ANNULLATA
    pratica.closed_at = timezone.now()
    pratica.closed_by = user
    pratica.updated_by = user
    pratica.save(update_fields=["stato", "closed_at", "closed_by", "updated_by", "updated_at"])


# ═══════════════════════════════════════════════════════════════════════════
# Chiusura automatica delle voci verificabili
# ═══════════════════════════════════════════════════════════════════════════

def _account_collegato(legacy_ids: Iterable[int]) -> bool:
    from core.legacy_models import AnagraficaDipendente
    return AnagraficaDipendente.objects.filter(pk__in=list(legacy_ids), utente_id__isnull=False).exists()


def _struttura_a_posto(codice: str, legacy_id: int) -> str:
    """Perché la voce su mansioni o formazione è fatta; '' se manca ancora qualcosa."""
    from ..models_richieste import RichiestaCompetenze as R
    from . import struttura_persona

    if codice == VOCE_STRUTTURA:
        p = struttura_persona.posizione(legacy_id)
        if p["senza_ruolo"] or p["senza_area"] or not p["abilitazioni"]:
            return ""
        return "Ruolo, area e mansioni assegnati"
    r = (R.objects.filter(Q(legacy_anagrafica_id=legacy_id) | Q(partecipanti__legacy_anagrafica_id=legacy_id),
                          tipo=R.TIPO_AGGIUNTA, stato__in=(R.STATO_APPROVATA, R.STATO_EVASA)).order_by("pk").first())
    return f"Richiesta {r.codice} approvata" if r else ""


def formazione_mansioni(legacy_id: int, abilitazioni, *, ritorno: str) -> None:
    """A ogni mansione assegnata la richiesta aperta, o il link per chiedere la formazione (chi è già operativo: niente)."""
    from . import richieste as rq
    from .sessioni import matricola_di

    aperte = rq.aperte_su_mansioni([legacy_id], [a.competenza_id for a in abilitazioni])
    ingresso = "" if matricola_di(legacy_id) else "1"   # la matricola si assegna alla chiusura
    for a in abilitazioni:
        a.richiesta_aperta = aperte.get((legacy_id, a.competenza_id))
        a.url_chiedi = "" if a.richiesta_aperta or a.semaforo != "addestramento" else rq.url_nuova(
            tipo="aggiunta", persona=legacy_id, mansione=a.competenza_id, onboarding=ingresso, da=ritorno,
            motivazione="Formazione in ingresso.")


def aggiorna_pratiche(*, pratiche: Iterable[OnboardingPratica] | None = None,
                      legacy_ids: Iterable[int] | None = None) -> dict[str, int]:
    """Chiude le voci aperte il cui requisito ora risulta soddisfatto.

    Gira ogni notte e alla consultazione di cruscotto e pratica. Le pratiche in
    pre-ingresso (senza dipendente) non hanno nulla da verificare.
    """
    from . import requisiti
    from .cambio_mansione import requisito_soddisfatto

    if pratiche is None:
        qs = OnboardingPratica.objects.filter(
            stato__in=OnboardingPratica.STATI_APERTI, legacy_anagrafica_id__isnull=False,
        )
        if legacy_ids is not None:
            qs = qs.filter(legacy_anagrafica_id__in=[int(i) for i in legacy_ids])
        pratiche = list(qs)
    pratiche = [p for p in pratiche if p.legacy_anagrafica_id and p.is_aperta]
    task_aperti = list(
        OnboardingTask.objects.filter(pratica__in=pratiche, stato=OnboardingTask.STATO_DA_FARE)
        .exclude(Q(tipo=OnboardingTask.TIPO_MANUALE) & ~Q(codice__in=VOCI_STRUTTURA)).select_related("pratica")
    )
    if not task_aperti:
        return {"controllati": 0, "chiusi": 0}

    ctx = requisiti.ambito()
    tutti = {d.id: d for d in ctx._tutti()}
    # Ultimi completamenti di tutte le persone del giro, una volta sola (prima una query per voce).
    coinvolte = {p.id: p for p in (tutti.get(ctx.canonico(t.pratica.legacy_anagrafica_id)) for t in task_aperti) if p}
    completamenti = requisiti.ultimi_completamenti(ctx, coinvolte) if coinvolte else {}
    chiusi = 0
    for task in task_aperti:
        pratica = task.pratica
        persona = tutti.get(ctx.canonico(pratica.legacy_anagrafica_id))
        if persona is None:
            continue
        try:
            if task.codice in VOCI_STRUTTURA:
                motivo = _struttura_a_posto(task.codice, persona.id)
            elif task.tipo == OnboardingTask.TIPO_ACCOUNT:
                motivo = "Account del portale collegato" if _account_collegato(persona.tutti_gli_id) else ""
            else:
                motivo = requisito_soddisfatto(
                    task.tipo, task.riferimento_id, ctx=ctx, persona=persona,
                    dal=pratica.created_at.date(), mansione=pratica.mansione,
                    completamenti=completamenti,
                )
        except Exception:
            logger.exception("verifica voce onboarding %s fallita", task.pk)
            continue
        if motivo:
            task.stato = OnboardingTask.STATO_COMPLETATO
            task.completed_at = timezone.now()
            task.completed_by = None
            task.chiusura_automatica = True
            task.chiusura_nota = motivo[:300]
            task.save(update_fields=[
                "stato", "completed_at", "completed_by", "chiusura_automatica", "chiusura_nota", "updated_at",
            ])
            chiusi += 1
    return {"controllati": len(task_aperti), "chiusi": chiusi}


# ═══════════════════════════════════════════════════════════════════════════
# Riepilogo per cruscotto e pratica
# ═══════════════════════════════════════════════════════════════════════════

def riepilogo(pratica: OnboardingPratica, tasks: list[OnboardingTask] | None = None) -> dict[str, Any]:
    """Avanzamento, fase corrente, prossima scadenza e ritardi della pratica."""
    tasks = list(pratica.tasks.all()) if tasks is None else tasks
    oggi = timezone.localdate()
    aperti = [t for t in tasks if t.stato == OnboardingTask.STATO_DA_FARE]
    completati = sum(1 for t in tasks if t.stato == OnboardingTask.STATO_COMPLETATO)
    eccezioni = sum(1 for t in tasks if t.stato == OnboardingTask.STATO_ECCEZIONE)
    fatti = completati + eccezioni
    in_ritardo = [t for t in aperti if t.scadenza and t.scadenza < oggi]
    con_scadenza = sorted((t for t in aperti if t.scadenza), key=lambda t: t.scadenza)
    fasi_aperte = [f for f in FASI_ORDINE if any(t.fase == f for t in aperti)]
    etichette = dict(OnboardingTask.FASE_CHOICES)
    return {
        "totale": len(tasks),
        "da_fare": len(aperti),
        "completati": completati,
        "eccezioni": eccezioni,
        "percentuale": round(fatti * 100 / len(tasks)) if tasks else 0,
        "in_ritardo": len(in_ritardo),
        "prossima": con_scadenza[0] if con_scadenza else None,
        "fase_corrente": etichette.get(fasi_aperte[0], "") if fasi_aperte else "",
        "responsabili": sorted({t.get_categoria_display() for t in aperti}),
    }


def fasi_con_voci(pratica: OnboardingPratica, tasks: list[OnboardingTask]) -> list[dict[str, Any]]:
    """Voci raggruppate per fase, con la data di riferimento di ciascuna fase."""
    etichette = dict(OnboardingTask.FASE_CHOICES)
    out = []
    for fase in FASI_ORDINE:
        voci = [t for t in tasks if t.fase == fase]
        if not voci:
            continue
        out.append({
            "codice": fase,
            "label": etichette[fase],
            "data": scadenza_voce(fase, "", pratica.data_assunzione, pratica.fine_prova),
            "voci": voci,
            "fatte": sum(1 for t in voci if t.stato != OnboardingTask.STATO_DA_FARE),
        })
    return out
