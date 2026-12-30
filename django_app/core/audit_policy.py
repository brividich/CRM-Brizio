"""Politica dell'audit automatico: unica fonte di verità, dichiarativa e versionata.

L'audit automatico (``core/audit_signals.py``) registra insert/update/delete dei
modelli. Questa politica decide **quanto** registrare per ciascun modello:

- classe **A** (default, ``"full"``): audit completo. Ogni modello non elencato
  qui sotto resta in classe A (fail-safe: si riduce solo ciò che è elencato);
- classe **B** (``"excluded"``): modelli tecnici ad alto volume che sono già log
  o dati derivati con tabelle proprie → nessuna riga e nessun listener;
- classe **C** (``"metadata_only"``): contenuti voluminosi o personali (file,
  corpi email, testi estratti) → solo chi/cosa/quando/quale record e i **nomi**
  dei campi, mai i valori (minimizzazione GDPR);
- classe **D** (``IGNORED_FIELDS``): audit completo, ma un update che tocca
  solo campi tecnici di stato non produce righe. Stessa logica, per chiave, per le
  impostazioni che i task usano come battito o cursore (``IGNORED_CONFIG_KEYS``).

Per le app con gli scrittori automatici più pesanti (``APPS_DA_CLASSIFICARE``) la classe A va **dichiarata**
(``BUSINESS_FULL_MODELS``, in ``audit_policy_classe_a.py``): un modello nuovo non classificato produce il warning
``core.W004`` e fa fallire il test di copertura.

Le chiamate esplicite ``log_action(...)`` e ``login_fallito`` non passano da qui
e restano invariate. Modificare questa politica è una modifica della politica di
logging (ISO/IEC 27001): passa da PR + CHANGELOG e incrementa
``AUDIT_POLICY_VERSION``. Dettaglio e motivazioni: ``docs/dr/AUDIT_POLICY.md``.
"""
from __future__ import annotations

from typing import Literal

from .audit_policy_classe_a import APPS_DA_CLASSIFICARE, BUSINESS_FULL_MODELS  # noqa: F401 - parte della politica

AUDIT_POLICY_VERSION = 9

# Modelli usciti dall'audit le cui voci GIÀ scritte restano dove sono: ``audit_archive`` non le sposta.
# Registro accessi (scelta del 22/12/2026): cambia solo ciò che si scrive da lì in avanti.
STORICO_DA_TENERE: frozenset[str] = frozenset({"registro_log.eventoregistro"})

# Esclusioni storiche (precedenti alla politica): ricorsione, cache, log già dedicati.
_LEGACY_EXCLUDED_MODELS: frozenset[str] = frozenset({
    "core.auditlog",                      # evita ricorsione infinita
    "core.djangocachestore",              # tabella cache SQL (se presente)
    "anomalie.anomalieemaillog",          # è già una traccia con corpo e destinatari
    "anomalie.anomalieautomazionemarker", # marcatori tecnici di idempotenza
    # v9: contiene hash dei token e codice cifrato, che devono sparire dopo l'uso. Ogni passaggio ha già
    # la sua voce esplicita, senza segreti (assistenza_remota/servizio.py).
    "assistenza_remota.richiestaassistenza",
})

# Chiavi ammesse anche se il modello non è installato (nessun warning dal check).
OPTIONAL_KEYS: frozenset[str] = frozenset({"core.djangocachestore"})

# Classe B — tecnici ad alto volume, con tabella di log propria.
TECHNICAL_EXCLUDED_MODELS: frozenset[str] = frozenset({
    "automazioni.automationrunlog",
    "automazioni.automationactionlog",
    "automazioni.clusterheartbeat",
    "automazioni.brokerrecoveryentry",
    "monitoring.automationexecution",
    "monitoring.issueoccurrence",
    "security.securitycveimpact",
    "security.securitykpisnapshot",
    "security.securityreportmetric",
    "contatori.rilevazionesnmp",
    # v3 (27/10/2026): misurati in produzione, ~20k righe a settimana senza alcuna persona dietro.
    "automazioni.clusterwatchdogstate",   # stato del watchdog, riscritto a ogni controllo
    "security.securityletturalog",        # è già il registro delle letture dei collettori
    "security.securitymailboxingestionrun",  # è già il registro dei giri della casella
    "anagrafica.attestaticartellariga",   # anteprima di lettura di una cartella: l'esito vero è il completamento (classe A)
    "anagrafica.coperturamese",   # 21/12/2026: conteggi mensili della copertura riscritti ogni notte, nessun nome
    "assets.periodostatomacchina",        # derivato dalle letture MTConnect
    "contatori.macportaswitch",           # ricalcolato a ogni lettura degli switch
    "contatori.eventosorveglianza",       # è già lo storico della sorveglianza degli asset critici (cadute, prove)
    # v4 (12/11/2026): misurati in produzione nell'ultima settimana, nessuna persona dietro.
    "registro_log.statoraccoglitore",     # battito del raccoglitore (10.000 righe a settimana)
    "contatori.valoresnmp",               # letture SNMP, cancellate a ogni giro (7.700 a settimana)
    "contatori.advisorywatchguard",       # avvisi PSIRT WatchGuard letti dal feed (task); il giro sta in SecurityLetturaLog
    "security.securityalertactionlog",    # è già il registro delle azioni sugli alert
    # v5 (29/11/2026): lettura dei report CMM, misurati in produzione negli ultimi 3 giorni: 510.000 «Modifica» e
    # 80.000 «Eliminazione» (circa 120 MB al giorno) dal giro orario, nessuna persona dietro. Le azioni delle persone
    # (escludere un report, unire quote, base dei limiti) restano nell'audit con log_action.
    "produzione.cartellareportcmm",       # stato della lettura di ogni cartella, riscritto a ogni giro
    "produzione.reportcmm",               # riletto dalla share (l'esclusione a mano ha la sua voce)
    "produzione.misuracmm",               # misure del report, ricreate a ogni rilettura
    "produzione.ordinereport",            # OP ricavati dai report CMM dal giro
    "produzione.quotacapacita",           # analisi calcolata dal giro
    "produzione.modello3d",               # 3D preparato in background dal programma CALYPSO (rifatto se cambia)
    # v6 (29/11/2026): gli altri scrittori automatici misurati in produzione dal 25/11, nessuna persona dietro.
    "registro_log.attivitaraccolta",      # è già il diario del raccoglitore (62.000 righe in quattro giorni)
    "security.watchguardaggiornamento",   # riletto da WatchGuard: cancellato e riscritto per ogni PC a ogni giro
    "security.defendervulnerabilita",     # riletto da Defender: cancellato e ricreato a ogni importazione
    "security.posturagiorno",             # fotografia giornaliera calcolata dalla manutenzione del SOC
    "security.securityexternalfeedcache", # copia locale dei feed esterni (KEV, EPSS…), rinnovata dai task
    "security.membrogruppom365",          # membri dei gruppi Microsoft 365, riletti da Graph a ogni giro
    "security.modificagruppom365",        # è già il registro di chi entra ed esce dai gruppi
    "security.accessom365",               # accessi a Microsoft 365 letti da Graph (signIns), tenuti 30 giorni
    # v7 (02/12/2026): Registro accessi.
    "registro_log.consultazionedaarchiviare",  # coda verso l'archivio: ogni voce è già nell'audit (log_action)
    "registro_log.riepilogomese",         # calcolato di notte dall'archivio, con la sua impronta
    "registro_log.rigaesterna",           # coda verso l'archivio: righe di Microsoft 365 e dell'audit stesso del portale
    "registro_log.paeseaccesso",          # memoria dei Paesi di accesso a Microsoft 365, riscritta a ogni lettura
    "registro_log.reportprodotto",        # ogni download è già nell'audit e nell'archivio (consultazioni.registra)
    # v8 (22/12/2026, decisione D5 rivista): indice dell'archivio sigillato, tolto e rifatto da conservazione, alleggerimento
    # e ricatalogo. Ogni voce tolta era copiata nell'audit con account e PC (130.842 righe), oltre la durata del registro.
    # Al suo posto una voce per pulizia: ``registro_log.archivio.traccia_pulizia``.
    "registro_log.eventoregistro",
    "security.pubblicazionemod177",       # è già lo storico delle pubblicazioni del MOD.177
    # 03/12/2026: storico di Rete e VPN, scritto a ogni lettura degli switch (ogni 15 minuti), tenuto 30 giorni.
    "assets.macpresenzagiorno",           # ore, porte e VLAN di ogni MAC per giorno
    "assets.letturarete",                 # una riga per lettura degli switch (andamento dei collegati)
    # 07/12/2026: registro degli spostamenti visti dagli switch (2 anni); scritto dal giro, già nello storico dell'asset.
    "assets.spostamentorete", "assets.retegiorno",
    # 10/12/2026: storico dei nomi dei PC, riscritto dopo ogni lettura di Intune, WatchGuard e AD; è già uno storico.
    "security.nomepc",
    # 18/12/2026: fin dove ognuno ha letto le conversazioni delle anomalie, riscritto a ogni apertura.
    "anomalie.anomalialettura",
    # 17/12/2026: letture dell'API WatchGuard Cloud, scritte dai giri pianificati, nessuna persona dietro.
    "security.watchguardrilevamento",     # rilevamenti per PC (securityevents), ognuno è anche un evento del SOC
    "security.watchguardlicenza",         # licenze dell'account, rilette a ogni giro
    "security.threatsyncincidente",       # incidenti ThreatSync riletti dall'API (lo storico è negli eventi)
    "security.fireboxreportriga",         # classifiche giornaliere del Firebox
})

EXCLUDED_MODELS: frozenset[str] = _LEGACY_EXCLUDED_MODELS | TECHNICAL_EXCLUDED_MODELS

# Classe C — solo metadati, mai i valori.
METADATA_ONLY_MODELS: frozenset[str] = frozenset({
    "anagrafica.trainingsnapshot",
    "security.securitysourcefile",
    "security.securitymailboxmessage",
    "security.securityreport",
    "procedure_refresh.sgitestoestratto",
    "procedure_refresh.sgibozza",          # testo estratto della bozza: solo metadati nell'audit
    # GDPR 21/10/2026 (versione 2): dati sanitari, economici, familiari, di
    # selezione e testi della chat AI. Il valore resta solo nel record: copiarlo
    # nell'audit per 5+10 anni vanificava la conservazione e l'anonimizzazione.
    "anagrafica.visitamedica",
    "anagrafica.dipendentevisitafacoltativa",
    "anagrafica.derogaoperativavisita",
    "anagrafica.refertointakeriga",
    "anagrafica.requisitovisitadipendente",
    "anagrafica.dipendenteanagraficacivile",
    "anagrafica.titolistudiofoto",  # 10/12/2026: foto dei titoli di studio prima di un abbinamento
    "anagrafica.organigrammafoto",  # 10/12/2026: foto notturna dell organigramma (capi, reparti, responsabili)
    "anagrafica.attestaticartellanomina",  # 10/12/2026: nomine lette dalla cartella attestati (persona, incarico, data)
    "anagrafica.hrtoolsconfronto",  # 10/12/2026: confronto export HR TOOLS (conteggi)
    "anagrafica.hrtoolsconfrontoriga",  # 10/12/2026: righe export HR TOOLS da sistemare (nome e codice fiscale)
    "anagrafica.registrocorsiconfronto",  # 14/12/2026: confronto registro corsi (conteggi)
    "anagrafica.registrocorsiriga",  # 14/12/2026: differenze registro corsi/portale (codici, date, docente)
    "anagrafica.figlioacarico",
    "anagrafica.importazioneretributiva",
    "anagrafica.voceretributiva",
    "anagrafica.importazionecedolini",
    "anagrafica.saldocedolino",
    "anagrafica.costoorariomensile",  # 27/10/2026: costo orario = RML ÷ 26 ÷ 6,66, dato economico
    "anagrafica.candidato",
    "anagrafica.candidatopunteggio",
    "anagrafica.candidatolog",
    "anagrafica.recruitingallegato",  # 14/12/2026: documenti e mail del recruiting (L.68/99)
    "anagrafica.recruitingevento",  # 14/12/2026: diario datato del recruiting (L.68/99)
    "anagrafica.obbligol68anno",  # 14/12/2026: quadro obbligo L.68/99 per anno
    "assenze.certificazionepresenza",
    "dpi.consegnadpi",
    "anomalie.anomaliamessaggio",  # 18/12/2026: testi della conversazione, anche note interne della qualità
    "ai_assistant.aiconversationmessage",
    "ai_assistant.aichatfeedback",
    "security.aiconversationmessage",
    "security.securityaiinteractionlog",
})

# Classe D — campi tecnici di stato (attname) che da soli non generano audit.
IGNORED_FIELDS: dict[str, frozenset[str]] = {
    "automazioni.automationrule": frozenset({"last_run_at", "last_test_at", "updated_at"}),
    "automazioni.managedflow": frozenset({"queued_task_id", "running_until", "lease_token"}),
    "contatori.sorveglianzaasset": frozenset({
        # scritti a ogni giro della sorveglianza (contatori/sorveglianza.py)
        "stato", "stato_dal", "esito_in_corso", "giri_esito", "ultimo_controllo", "ultimo_esito", "porta_if_index",
        "aggiornato_il", "ultimo_promemoria", "immagine_hash", "immagine_hash_dal", "immagine_controllata_il", "escalato_il",
    }),
    "contatori.impostazionisorveglianza": frozenset({
        "ultimo_giro", "durata_giro_ms", "controllati_ultimo_giro", "guardia_avvisata_il", "rapporto_inviato", "nuovi_dal", "guardia_vista_il",
    }),
    "contatori.dispositivosnmp": frozenset({
        # scritti a ogni interrogazione SNMP (contatori/services.py)
        "snmp_stato", "snmp_ultimo_controllo", "snmp_tempo_risposta_ms",
        "snmp_ultimo_errore", "sys_name", "sys_description", "sys_object_id",
        "sys_uptime_seconds", "firmware_rilevato_il", "avvisi_soc",
    }),
    "security.securitycverecord": frozenset({
        "nvd_fetched_at", "impact_computed_at", "epss", "epss_percentile", "nvd_error",
    }),
    # v4: «messaggio» lo riscrive il promemoria SLA ogni pochi minuti (5.500 righe a settimana).
    "core.notifica": frozenset({"popup_shown", "letta", "letta_il", "messaggio"}),
    # v3 (27/10/2026): campi riscritti dai collettori a ogni giro. Chi cambia la
    # configurazione (indirizzo, macchina, spunte…) resta in audit.
    "assets.collegamentomtconnect": frozenset({
        # lettura del collector CNC ogni pochi secondi; i cambi di stato restano
        # nella storia di PeriodoStatoMacchina
        "controllato_il", "letto_il", "ore_grezzo", "stato", "stato_dal",
        "esecuzione", "allarmi", "programma", "modalita",
        # v4: riscritti dal collector a ogni evento (13.200 righe a settimana)
        "ultimo_evento", "pezzi_grezzo", "errore",
    }),
    # v4: dati riletti dai collettori a ogni giro; un cambio d'esito o di configurazione resta in audit.
    "registro_log.accountad": frozenset({"visto_il", "ultimo_accesso"}),
    # Account e gruppi Microsoft 365 (security.services.persone_m365): riletti ogni mattina da Graph.
    # Tipo, responsabile, etichette, note e abbinamento scelti dal SOC restano in audit.
    "security.utentem365": frozenset({"visto_il", "ultimo_accesso", "mfa_metodi", "licenze", "alias_mail", "onedrive_attivita_il"}),
    "security.gruppom365": frozenset({"visto_il", "membri_n", "esterni_n", "proprietari", "alias_mail"}),
    # Registro identità (security.services.identita): presenza e ultimo accesso riletti a ogni giro;
    # titolare, stato e conferme restano in audit.
    "security.identitaaccount": frozenset({"visto_il", "ultimo_accesso", "abilitato", "presente", "nome"}),
    # Sostituzioni di PC (security.services.sostituzione_pc): prove e ultima vista riscritte a ogni giro; la decisione resta in audit.
    "security.sostituzionepc": frozenset({"vista_il", "prove"}),
    # Ciclo di vita dei PC (security.services.ciclo_vita_pc): account computer AD riletti ogni 6 ore.
    "security.computerad": frozenset({"visto_il", "ultimo_accesso"}),
    "security.improntapc": frozenset(),
    # Rinomine riconosciute dall'hardware (security.services.identita_pc): la decisione resta in audit.
    "security.rinominapc": frozenset(),
    "security.dispositivoentra": frozenset({"visto_il", "ultimo_accesso"}),
    "security.chiavebitlocker": frozenset({"visto_il"}),
    "security.credenzialelaps": frozenset({"visto_il", "ultimo_backup"}),
    # Stato dei profili di configurazione di Intune per PC: riletto tre volte al giorno, cambia a ogni segnalazione.
    "security.configurazioneintunepc": frozenset({"visto_il", "segnalato_il", "stato", "profilo_nome", "dispositivo_display", "utente_upn"}),
    "security.watchguardtaskesito": frozenset({"letto_il"}),
    "security.watchguardtask": frozenset({"letto_il"}),
    "assets.indirizzorete": frozenset({"ultima_vista"}),
    "assets.macrete": frozenset({"ultima_vista"}),
    # Proposte dalle fonti (assets.services.proposte_fonti): vista e prova riscritte a ogni lettura; la decisione resta in audit.
    "assets.propostafonte": frozenset({"vista_il", "prova", "valore_attuale"}),
    "monitoring.issue": frozenset({"last_seen_at", "occurrences_count"}),
    "anagrafica.trainingscanintakeconfig": frozenset({"ultima_esecuzione"}),
    "anagrafica.refertointakeconfig": frozenset({"ultima_esecuzione"}),
    "security.watchguardpatch": frozenset({"vista_il"}),
    "security.watchguarddispositivo": frozenset({"letto_il", "ultima_connessione", "hardware_letto_il", "rischio_letto_il",
                                                 "rischi"}),
    "security.securitymailboxsource": frozenset({"last_run_at"}),
    "contatori.macchina": frozenset({"snmp_ultimo_controllo", "dati_stampante_il", "dati_stampante"}),
    # v6: riepilogo del P/N ricalcolato dal giro dei report CMM e dalla sincronizzazione del catalogo
    # (produzione/articoli.py). L'anagrafica compilata a mano (descrizione, cliente, disegno, stato, note…) resta in audit.
    "produzione.articolopn": frozenset({
        "n_op", "op_aperti", "n_report", "n_report_12m", "fuori_30g", "ultimo_report", "andamento", "riepilogo_il",
        "cpk_peggiore", "quote_non_capaci", "quote_deriva", "quote_fuori_ultimo", "rischio_max", "salute",
        "analisi_il", "analisi_finestra", "da_rifare",
    }),
}

# Chiavi di configurazione usate dai task come battito o cursore (v3): una loro
# modifica non è una modifica di configurazione. Modello → (campo chiave, modelli
# fnmatch). Le altre chiavi degli stessi modelli restano in audit completo.
IGNORED_CONFIG_KEYS: dict[str, tuple[str, tuple[str, ...]]] = {
    # v4: cursori di sincronizzazione e «ultimo controllo» scritti dai task (assenze:sp_delta_link, gs_sync_cartelle_ultimo…)
    "core.siteconfig": ("chiave", ("*.battito", "*.ultimo_giro", "*:sp_delta_link", "*_ultimo_controllo", "*_ultimo",
                                   "*_last_sync")),
    "security.securitycentersetting": ("key", (
        "*.ultimo_giro", "*.cursore", "*.cursore_*", "entra.ultimo_controllo_account",
    )),
}

# Campi «di servizio» mai considerati una modifica reale (oltre ai campi auto_now=True).
ALWAYS_IGNORED_FOR_CHANGE_DETECTION: frozenset[str] = frozenset({
    "updated_at", "modified_at", "aggiornato_il",
})

MAX_VALUE_CHARS = 500

# Conservazione (decisione 16/10/2026): classe A 60 mesi online, poi archivio;
# archivi conservati 120 mesi.
AUDIT_RETENTION_POLICY: dict = {
    "A": {"online_months": 60},
    "archive_months": 120,
}

Classe = Literal["full", "metadata_only", "excluded"]


def model_key(model) -> str:
    meta = model._meta
    return f"{meta.app_label.lower()}.{meta.model_name.lower()}"


def classify_key(key: str) -> Classe:
    key = (key or "").lower()
    if key in EXCLUDED_MODELS:
        return "excluded"
    if key in METADATA_ONLY_MODELS:
        return "metadata_only"
    return "full"


def classify(model) -> Classe:
    # I proxy ereditano la classe del modello concreto.
    concrete = getattr(model._meta, "concrete_model", None) or model
    return classify_key(model_key(concrete))


def ignored_fields(model) -> frozenset[str]:
    """Attname che non contano come modifica reale per ``model``."""
    concrete = getattr(model._meta, "concrete_model", None) or model
    names = set(IGNORED_FIELDS.get(model_key(concrete), ()))
    for f in model._meta.concrete_fields:
        if f.attname in ALWAYS_IGNORED_FOR_CHANGE_DETECTION or getattr(f, "auto_now", False):
            names.add(f.attname)
    return frozenset(names)


def chiave_tecnica(model, instance) -> bool:
    """True se ``instance`` è una chiave di configurazione usata come battito o cursore."""
    from fnmatch import fnmatchcase

    concrete = getattr(model._meta, "concrete_model", None) or model
    regola = IGNORED_CONFIG_KEYS.get(model_key(concrete))
    if regola is None:
        return False
    campo, modelli = regola
    chiave = str(getattr(instance, campo, "") or "")
    return any(fnmatchcase(chiave, modello) for modello in modelli)


def configured_keys() -> frozenset[str]:
    """Tutte le chiavi dichiarate, classe A dichiarata compresa (per la verifica dei refusi)."""
    return (EXCLUDED_MODELS | METADATA_ONLY_MODELS | frozenset(IGNORED_FIELDS) | frozenset(IGNORED_CONFIG_KEYS)
            | BUSINESS_FULL_MODELS)


def non_classificati() -> list[str]:
    """Modelli installati delle app in ``APPS_DA_CLASSIFICARE`` che nessuna classe dichiara (``label_lower``).

    Restano in classe A per il default, ma nessuno l'ha deciso: un modello tecnico nuovo scritto da un task
    riempirebbe l'audit senza che la politica lo sappia (29/11/2026: 480.000 righe in quattro giorni)."""
    from django.apps import apps

    dichiarati = configured_keys()
    mancanti = []
    for app in APPS_DA_CLASSIFICARE:
        try:
            modelli = apps.get_app_config(app).get_models()
        except LookupError:
            continue
        mancanti += [m._meta.label_lower for m in modelli if m._meta.label_lower not in dichiarati]
    return sorted(mancanti)


def summary() -> dict:
    """Riepilogo leggibile (doctor / Centrale di comando)."""
    return {
        "version": AUDIT_POLICY_VERSION,
        "excluded": sorted(TECHNICAL_EXCLUDED_MODELS),
        "metadata_only": sorted(METADATA_ONLY_MODELS),
        "ignored_fields": {k: sorted(v) for k, v in sorted(IGNORED_FIELDS.items())},
        "max_value_chars": MAX_VALUE_CHARS,
        "retention": AUDIT_RETENTION_POLICY,
    }
