from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from core.legacy_utils import extract_identity_alias, get_legacy_user


@dataclass(frozen=True)
class RuntimeContext:
    text: str = ""
    sources: tuple[str, ...] = ()
    audit: dict[str, Any] | None = None


RuntimeTool = Callable[[Any, str], RuntimeContext]
RUNTIME_CONTEXT_MAX_CHARS = 30000
RUNTIME_CONTEXT_MAX_LINES = 350


@dataclass(frozen=True)
class RuntimeToolSpec:
    key: str
    label: str
    domain: str
    audit_tool: str
    source_prefix: str
    status: str
    sample_prompt: str
    privacy_note: str


RUNTIME_TOOL_CATALOG: tuple[RuntimeToolSpec, ...] = (
    RuntimeToolSpec(
        key="mia_formazione",
        label="La mia formazione",
        domain="Formazione",
        audit_tool="mia_formazione",
        source_prefix="tool:formazione:mia",
        status="enabled",
        sample_prompt="quali corsi devo fare e quando mi scadono?",
        privacy_note="Solo i corsi della persona collegata all'utente (come «La mia scheda»): mai quelli di altri.",
    ),
    RuntimeToolSpec(
        key="runtime_router",
        label="Router cross-dominio",
        domain="Brief operativo",
        audit_tool="runtime_router",
        source_prefix="tool:runtime:router",
        status="enabled",
        sample_prompt="cosa devo fare oggi?",
        privacy_note="Combina solo i tool live gia autorizzati per l'utente simulato.",
    ),
    RuntimeToolSpec(
        key="spiega_stato",
        label="Stati e soglie delle pagine",
        domain="Guida dinamica",
        audit_tool="spiega_stato",
        source_prefix="tool:portale:spiegazioni",
        status="enabled",
        sample_prompt="cosa significa lo stato Da verificare negli asset critici?",
        privacy_note="Significato di stati e soglie con i valori di configurazione; solo pagine che l'utente puo' aprire, nessun dato personale.",
    ),
    RuntimeToolSpec(
        key="module_catalog",
        label="Catalogo moduli",
        domain="Navigazione",
        audit_tool="module_catalog",
        source_prefix="tool:moduli",
        status="enabled",
        sample_prompt="quali moduli posso usare nel portale?",
        privacy_note="Espone soltanto voci di navigazione visibili, non contenuti dei moduli.",
    ),
    RuntimeToolSpec(
        key="permessi_utente",
        label="Permessi dell'utente",
        domain="Navigazione",
        audit_tool="permessi_utente",
        source_prefix="tool:portale:permessi",
        status="enabled",
        sample_prompt="posso inserire un nuovo timbro?",
        privacy_note="Solo i permessi dell'utente stesso sul modulo nominato (SI/NO), nessun dato di altri.",
    ),
    RuntimeToolSpec(
        key="assenze_periodo",
        label="Assenze",
        domain="Calendario",
        audit_tool="assenze_periodo",
        source_prefix="tool:assenze",
        status="enabled",
        sample_prompt="chi e' assente domani?",
        privacy_note="Rispetta i permessi calendario e limita il periodo richiesto.",
    ),
    RuntimeToolSpec(
        key="tickets_summary",
        label="Ticket",
        domain="Ticket",
        audit_tool="tickets_summary",
        source_prefix="tool:tickets",
        status="enabled",
        sample_prompt="quali ticket aperti ho?",
        privacy_note="Scope personale o gestionale calcolato dai permessi reali.",
    ),
    RuntimeToolSpec(
        key="tasks_summary",
        label="Task",
        domain="Attivita",
        audit_tool="tasks_summary",
        source_prefix="tool:tasks",
        status="enabled",
        sample_prompt="mostra i miei task in scadenza",
        privacy_note="Mostra solo task assegnati o visibili in base al ruolo.",
    ),
    RuntimeToolSpec(
        key="assets_summary",
        label="Asset",
        domain="Asset",
        audit_tool="assets_summary",
        source_prefix="tool:assets",
        status="enabled",
        sample_prompt="riepilogo asset e manutenzioni in scadenza",
        privacy_note="Filtra per asset personali o ambiti autorizzati.",
    ),
    RuntimeToolSpec(
        key="carichi_macchina",
        label="Carichi macchina",
        domain="Produzione",
        audit_tool="carichi_macchina",
        source_prefix="tool:carichi",
        status="enabled",
        sample_prompt="quanto e' satura la macchina MZ5 questa settimana?",
        privacy_note=(
            "Espone solo aggregati di saturazione della settimana corrente "
            "(macchina, % saturazione, ore carico/capacita, n. lavori). "
            "Nessun dettaglio commessa, cliente o pezzo."
        ),
    ),
    RuntimeToolSpec(
        key="contatori_summary",
        label="Contatori MFC",
        domain="SOC IT - CN",
        audit_tool="contatori_summary",
        source_prefix="tool:contatori",
        status="enabled",
        sample_prompt="qual e' il consumo stampe per reparto?",
        privacy_note=(
            "Espone solo AGGREGATI dei contatori multifunzione (consumo copie per trimestre, "
            "classifica reparti, ripartizione BN/colore e A4/A3, stato delle rilevazioni). "
            "Nessun dato personale: le macchine sono identificate da reparto e matricola. "
            "Gated dal permesso canonico ACL v2 'contatori.dashboard.view'."
        ),
    ),
    RuntimeToolSpec(
        key="soc_summary",
        label="Security Center",
        domain="SOC IT - CN",
        audit_tool="soc_summary",
        source_prefix="tool:soc",
        status="enabled",
        sample_prompt="quanti alert di sicurezza aperti ci sono e quanti critici?",
        privacy_note=(
            "Espone solo AGGREGATI del Security Center IT (conteggi di alert aperti/critici/alti, "
            "ticket di remediation aperti, CVE critiche aperte, report ingeriti oggi). "
            "NESSUN titolo di alert, hostname, IP o nome di asset. "
            "Gated dal permesso canonico ACL v2 'security.dashboard.view'."
        ),
    ),
    RuntimeToolSpec(
        key="suggestion_summary",
        label="Suggestion Corner (SMS)",
        domain="Miglioramento",
        audit_tool="suggestion_summary",
        source_prefix="tool:suggestioni",
        status="enabled",
        sample_prompt="a che punto sono le segnalazioni SMS del reparto montaggio?",
        privacy_note=(
            "Espone solo AGGREGATI del ciclo PDCA (conteggi per fase e classificazione SMS, "
            "DO/CHECK scaduti, distribuzione per reparto). Scope reale del modulo "
            "(visible_segnalazioni: il team SMS vede tutto, gli altri solo le proprie/assegnate). "
            "MAI nomi (segnalatore/incaricato/controllore), MAI il testo della segnalazione, "
            "MAI dati cliente; le segnalazioni anonime restano indistinguibili."
        ),
    ),
    RuntimeToolSpec(
        key="schede_sicurezza_summary",
        label="Schede di Sicurezza (SDS)",
        domain="Sicurezza",
        audit_tool="schede_sicurezza_summary",
        source_prefix="tool:schede_sicurezza",
        status="enabled",
        sample_prompt="qual e' la scheda di sicurezza corrente dell'acetone e quante prese visione ha?",
        privacy_note=(
            "STATO/metadati delle schede di sicurezza correnti (prodotto, mansioni di rischio, versione, "
            "scadenza >36 mesi, classificazione CLP, DPI, CONTEGGIO prese visione). Gated dal "
            "permesso canonico ACL v2 'schede_sicurezza.prodotto.view'. Le prese visione sono "
            "esposte SOLO come conteggio: MAI i nomi degli operatori (il named list resta nel modulo)."
        ),
    ),
    RuntimeToolSpec(
        key="dpi_summary",
        label="DPI",
        domain="DPI",
        audit_tool="dpi_summary",
        source_prefix="tool:dpi",
        status="enabled",
        sample_prompt="mostra richieste dpi e scadenze",
        privacy_note="Limita l'output a richieste e scadenze pertinenti all'utente.",
    ),
    RuntimeToolSpec(
        key="anomalie_summary",
        label="Anomalie",
        domain="Anomalie",
        audit_tool="anomalie_summary",
        source_prefix="tool:anomalie",
        status="enabled",
        sample_prompt="riepilogo anomalie aperte",
        privacy_note="Usa solo dati operativi necessari e conteggi filtrati.",
    ),
    RuntimeToolSpec(
        key="procedure_refresh_summary",
        label="Procedure Refresh",
        domain="Procedure",
        audit_tool="procedure_refresh_summary",
        source_prefix="tool:procedure_refresh",
        status="enabled",
        sample_prompt="mostra le mie procedure e quiz",
        privacy_note="Utenti standard vedono solo assegnazioni personali; manager aggregati.",
    ),
    RuntimeToolSpec(
        key="notizie_summary",
        label="Notizie",
        domain="Comunicazioni",
        audit_tool="notizie_summary",
        source_prefix="tool:notizie",
        status="enabled",
        sample_prompt="mostra notizie obbligatorie da confermare",
        privacy_note="Non include corpo esteso o allegati.",
    ),
    RuntimeToolSpec(
        key="sicurezza_summary",
        label="Sicurezza",
        domain="Sicurezza",
        audit_tool="sicurezza_summary",
        source_prefix="tool:sicurezza",
        status="enabled",
        sample_prompt="mostra kpi sicurezza diario preposto e incidenti",
        privacy_note="Restituisce indicatori aggregati, non note sensibili.",
    ),
    RuntimeToolSpec(
        key="rischi_mansione",
        label="Rischi & requisiti mansione",
        domain="Sicurezza",
        audit_tool="rischi_mansione",
        source_prefix="tool:rischi",
        status="enabled",
        sample_prompt="a quali rischi e' esposta la mansione saldatore e quali DPI servono?",
        privacy_note=(
            "Dati ORGANIZZATIVI (mansione -> fattori di rischio -> DPI / visite / formazione, D.Lgs. 81/08), "
            "nessun dato personale. Gated come la sezione Formazione/Sicurezza HR (_can_view_formazione)."
        ),
    ),
    RuntimeToolSpec(
        key="report_dati",
        label="Dati dei report (Reportistica)",
        domain="HR",
        audit_tool="report_dati",
        source_prefix="tool:report",
        status="enabled",
        sample_prompt="cosa dice il report titoli di studio?",
        privacy_note=(
            "Gira quando la domanda nomina per intero un modello di report salvato. Lo compone con il motore "
            "della pagina Genera e i permessi di chi chiede (anagrafica.reportistica.view + permessi di sezione). "
            "Fuori dall'AI: sezioni retributive, sezioni con permesso ulteriore (es. sanitari) e colonne "
            "riservate. Massimo 150 righe per sezione, scritto nel testo. Audit solo metadati."
        ),
    ),
    RuntimeToolSpec(
        key="anagrafica_summary",
        label="Anagrafica HR",
        domain="HR",
        audit_tool="anagrafica_summary",
        source_prefix="tool:anagrafica",
        status="enabled",
        sample_prompt="elenco dipendenti che hanno fornito il consenso privacy",
        privacy_note=(
            "Read-only per superuser, admin legacy o ruoli HR autorizzati; espone solo campi aziendali minimi "
            "e non include CF, IBAN, dati sanitari, retributivi, privati o documenti."
        ),
    ),
    RuntimeToolSpec(
        key="skill_matrix",
        label="Skill Matrix MOD.187",
        domain="HR",
        audit_tool="skillmatrix",
        source_prefix="tool:skillmatrix",
        status="deferred",
        sample_prompt="chi e' abilitato a usare la macchina DM11?",
        privacy_note=(
            "Costruito ma non abilitato in prod (safe-by-default). Espone dati solo con permesso ACL "
            "'anagrafica.skillmatrix.view' E una revisione privacy approvata; minimizza a nome operatore, "
            "livello I/L/U/O, macchina, stato e prossima revisione. Mai note, CF, idoneita', retribuzioni o documenti."
        ),
    ),
    RuntimeToolSpec(
        key="timbri_presenze",
        label="Timbri / Presenze",
        domain="HR",
        audit_tool="runtime_unavailable",
        source_prefix="tool:runtime:non-disponibile",
        status="deferred",
        sample_prompt="mostra timbrature e cartellini",
        privacy_note="Disabilitato: richiede revisione privacy dedicata prima del live.",
    ),
)


def get_runtime_tool_catalog() -> tuple[RuntimeToolSpec, ...]:
    return RUNTIME_TOOL_CATALOG


_ABSENCE_KEYWORDS = {
    "assente",
    "assenti",
    "assenza",
    "assenze",
    "ferie",
    "permesso",
    "permessi",
    "malattia",
    "malattie",
}
_MODULE_KEYWORDS = {
    "moduli",
    "modulo",
    "funzioni",
    "funzionalita",
    "funzionalità",
    "menu",
    "portale",
    "accessi",
    "posso fare",
    "dove trovo",
}
_TICKET_KEYWORDS = {
    "ticket",
    "tickets",
    "segnalazione",
    "segnalazioni",
    "richiesta assistenza",
    "richieste assistenza",
    "richiesta di assistenza",
    "richieste di assistenza",
    "guasto",
    "guasti",
}
# Ticket richiesti dall'utente stesso (non la coda che gestisce).
_TICKET_SELF_RE = re.compile(
    r"\b(miei|mie|mio|personali|da me)\b"
    r"|\bho\s+(aperto|aperti|creato|creati|inviato|inviati|segnalato|fatto|chiesto)\b"
    r"|\b(aperti|creati|inviati)\s+da\s+me\b"
)
_TICKET_MAX_ROWS = 200
# Domande di conteggio («quanti ticket…», «quante anomalie…»): i tool aggiungono una
# RISPOSTA DIRETTA con il totale, cosi' il modello non deve contare le righe.
_COUNT_INTENT_RE = re.compile(r"\b(quanti|quante|numero|conta|contare|totale)\b")
_COUNT_MAX_ROWS = 200
_TASK_KEYWORDS = {
    "task",
    "tasks",
    "attivit",
    "attivita",
    "attivita'",
    "kick-off",
    "kickoff",
    "progetto",
    "progetti",
    "gantt",
    "scadenza",
    "scadenze",
    "assegnazione",
    "assegnazioni",
    "assegnato",
    "assegnati",
    "ritardo",
    "ritardi",
    "scaduto",
    "scaduti",
}
_ASSET_KEYWORDS = {
    "asset",
    "assets",
    "bene",
    "beni",
    "macchina",
    "macchine",
    "macchinario",
    "macchinari",
    "dispositivo",
    "dispositivi",
    "pc",
    "notebook",
    "stampante",
    "server",
    "cnc",
    "carroponte",
    "carroponti",
    "manutenzione",
    "manutenzioni",
    "scadenza",
    "scadenze",
    "verifica",
    "verifiche",
    "work order",
    "workorder",
    "odl",
    "ordine di lavoro",
    "ordini di lavoro",
    "riparazione",
    "assegnati",
    "assegnato",
}
# Sottoinsieme "specifico" degli asset (esclude parole generiche come scadenza/
# verifica/manutenzione/assegnat che compaiono anche in domini non-asset).
_ASSET_SPECIFIC_KEYWORDS = {
    "asset", "assets", "bene", "beni", "macchina", "macchine", "macchinario",
    "macchinari", "dispositivo", "dispositivi", "pc", "notebook", "stampante",
    "server", "cnc", "carroponte", "carroponti", "work order", "workorder",
    "odl", "ordine di lavoro", "ordini di lavoro", "riparazione",
}
_DPI_KEYWORDS = {
    "dpi",
    "dispositivo di protezione",
    "dispositivi di protezione",
    "protezione individuale",
    "guanti",
    "guanto",
    "elmetto",
    "elmetti",
    "occhiali",
    "scarpe antinfortunistiche",
    "richiesta dpi",
    "richieste dpi",
    "consegna dpi",
    "consegne dpi",
}
# Segnali "forti" di una domanda sui carichi: bastano da soli a qualificare
# l'intento. "macchina/macchine" NON e' qui perche' compare anche in asset,
# anomalie e manutenzioni: da solo non deve attivare il tool carichi.
_CARICO_SIGNAL_KEYWORDS = {
    "carico", "carichi", "saturazione", "saturo", "satura", "sature", "saturi",
    "capacita", "capacità", "occupazione", "occupata", "occupate",
    "carico di lavoro", "carico macchina", "carico macchine", "carichi macchina",
    "sovraccaric", "scariche",
}
_ANOMALIE_KEYWORDS = {
    "anomalia",
    "anomalie",
    "non conformita",
    "non conformita'",
    "non conformità",
    "rdc",
    "pezzo recuperato",
    "pezzi recuperati",
    "segnalazione produzione",
    "segnalazioni produzione",
}
_PROCEDURE_KEYWORDS = {
    "procedure refresh",
    "procedura",
    "procedure",
    "presa visione",
    "prese visione",
    "documenti da leggere",
    "documento da leggere",
    "quiz procedura",
    "quiz procedure",
    "formazione procedura",
    "formazione procedure",
    "campagna procedure",
    "campagne procedure",
}
_NOTIZIE_KEYWORDS = {
    "notizia",
    "notizie",
    "comunicazione",
    "comunicazioni",
    "avviso",
    "avvisi",
    "news",
    "obbligatorie",
    "obbligatoria",
}
_SICUREZZA_KEYWORDS = {
    "sicurezza",
    "diario preposto",
    "preposto",
    "segnalazioni sicurezza",
    "segnalazione sicurezza",
    "incidenti",
    "incidente",
    "infortunio",
    "infortuni",
    "near miss",
    "unsafe condition",
    "unsafe act",
    "rilevazione incidenti",
    "rilevazioni incidenti",
    "kpi sicurezza",
}
_ANAGRAFICA_KEYWORDS = {
    "anagrafica",
    "anagrafiche",
    "dipendente",
    "dipendenti",
    "consenso privacy",
    "consenso",
    "matricola",
    "matricole",
    "badge",
    "reparto",
    "reparti",
    "area",
    "aree",
    "mansione",
    "mansioni",
    "ruolo aziendale",
    "ruoli aziendali",
    "ferie",
    "ratei",
    "residui",
    "residue",
    "rol",
    "ex fest",
    "ex-fest",
}
_ANAGRAFICA_FORBIDDEN_KEYWORDS = {
    "codice fiscale",
    "iban",
    "banca",
    "conto",
    "intestatario",
    "categoria protetta",
    "categorie protette",
    "disabilita",
    "disabilit",
    "disabilitÃ ",
    "invalidita",
    "invalidit",
    "invaliditÃ ",
    "visita medica",
    "visite mediche",
    "referto",
    "idoneita",
    "idoneit",
    "idoneitÃ ",
    "prescrizione",
    "prescrizioni",
    "stipendio",
    "stipendi",
    "retribuzione",
    "retribuzioni",
    "ral",
    "cedolino",
    "cedolini",
    "indirizzo",
    "residenza",
    "domicilio",
    "telefono privato",
    "email privata",
    "documento",
    "documenti",
}
_ANAGRAFICA_FORBIDDEN_TOKEN_PATTERN = re.compile(r"\bcf\b")
# «timbri» NON e' qui: nel portale e' il Registro Timbri (timbri/firme/sigle,
# MOD.130), che ha guida e controllo permessi. Il dominio bloccato e' quello delle
# timbrature/presenze (orari di ingresso e uscita).
_UNAVAILABLE_DOMAIN_KEYWORDS = {
    "timbrature",
    "cartellino",
    "cartellini",
    "presenze",
}
# Segnali "forti" del dominio Skill Matrix MOD.187 (abilitazioni macchina I/L/U/O):
# vocabolario specifico delle abilitazioni. Da sola "macchina" NON basta (collide
# con asset/carichi/anomalie): serve il lessico dell'abilitazione o un'intenzione
# "chi puo' usare/operare/sostituire".
_SKILLMATRIX_SIGNAL_KEYWORDS = {
    "abilitat",  # abilitato / abilitati / abilitazione / abilitata
    "skill matrix", "skillmatrix", "skill-matrix",
    "matrice competenze", "matrice delle competenze",
    "mod.187", "mod 187", "mod187",
    "operatori abilitati", "operatore abilitato",
    "macchine scoperte", "macchina scoperta",
    "prontezza", "prontezza squadra",
    "uomo solo", "uomo-solo",
    "livello operatore", "livello di abilitazione",
}
# Codice-macchina tipo DM11, MZ5, BM02: lettere seguite da cifre (suffisso opzionale).
_SKILLMATRIX_CODE_RE = re.compile(r"\b([a-z]{1,6}\d{1,4}[a-z]?)\b", re.IGNORECASE)
# "persona che opera la macchina": modale + verbo operativo (es. "puo' lavorare",
# "sa usare", "riesce a condurre"). Non include "avviare/manutenzione" (procedura/config
# = dominio RAG) ne' "carico di lavoro" (nessun modale davanti -> dominio carichi).
_SKILLMATRIX_OPERATE_RE = re.compile(
    r"\b(puo|puo'|può|puoi|sa|sanno|riesc\w+|in grado|capac\w+)\b.{0,30}"
    r"\b(usar\w*|utilizz\w*|operar\w*|condurr\w*|guidar\w*|manovr\w*|lavorar\w*|lavorarci|stare|starci)\b",
    re.IGNORECASE,
)
# Lessico esplicito "abilitazione/idoneita'/licenza operatore" (topic MOD.187).
_SKILLMATRIX_ABIL_TOPIC_RE = re.compile(
    r"\b(idone\w+|abilitat\w+|licenz\w+|licensed operator)\b", re.IGNORECASE)
# Indicatori "macchina" per la barriera di dominio (oltre al codice tipo DM11).
_SKILLMATRIX_MACHINE_WORD_RE = re.compile(
    r"\b(macchin\w+|macchinari\w*|fres\w+|tornio|torni|alesatric\w+|rettific\w+|"
    r"pressa|presse|mandrin\w+|centro di lavoro|dmg|dmc)\b",
    re.IGNORECASE,
)
# Reverse lookup "persona -> macchine": "dove PUO' lavorare NOME", "su quali macchine
# e' abilitato/sa usare NOME", "quali abilitazioni ha NOME". Il MODALE distingue dalla
# domanda HR "dove lavora NOME" (indicativo = reparto/assegnazione, non capacita').
_SKILLMATRIX_PERSONA_MACCHINE_RE = re.compile(
    r"\bdove\b.{0,30}\b(puo|puo'|può|sa|sanno|riesc\w+|in grado)\b.{0,25}"
    r"\b(lavor\w*|operar\w*|usar\w*|utilizz\w*|condurr\w*|manovr\w*|guidar\w*|stare|starci)\b"
    r"|\b(su\s+)?quali\s+macchin\w+.{0,40}\b(puo|puo'|può|sa|sanno|abilitat\w+|lavor\w*|operar\w*|usar\w*)\b"
    r"|\bquali\s+abilitazion\w+\b",
    re.IGNORECASE,
)
_RUNTIME_PRIORITY_BY_TOOL = {
    "runtime_router": 0,
    "sicurezza_summary": 10,
    "rischi_mansione": 12,
    "schede_sicurezza_summary": 14,
    "notizie_summary": 20,
    "procedure_refresh_summary": 30,
    "dpi_summary": 40,
    "assets_summary": 50,
    "carichi_macchina": 55,
    "contatori_summary": 57,
    "soc_summary": 58,
    "tickets_summary": 60,
    "tasks_summary": 70,
    "anomalie_summary": 80,
    "suggestion_summary": 82,
    "report_dati": 5,
    "anagrafica_summary": 85,
    "skillmatrix": 86,
    "assenze_periodo": 90,
    "permessi_utente": 95,
    "spiega_stato": 96,
    "module_catalog": 100,
    "runtime_unavailable": 110,
}


def _norm_text(value: str) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _wants_absence_list(prompt: str) -> bool:
    text = _norm_text(prompt)
    if any(marker in text for marker in ("ferie resid", "ratei", "rol resid", "permessi resid", "ex fest", "ex-fest")):
        return False
    # Una domanda con un nome proprio + parola chiave assenza vale come richiesta
    has_name_hint = bool(re.search(r"\b(dipendente|dipendenti|persona|collega)\b", text))
    if not any(keyword in text for keyword in _ABSENCE_KEYWORDS) and not has_name_hint:
        return False
    return bool(
        re.search(r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|scarica|dammi|fammi|quanti|giorni|fatti|effettuati?|registrati?)\b", text)
        or "assenti" in text
        or "assenze" in text
        or has_name_hint
    )


_NAME_STOPWORDS = {
    "assente", "assenti", "assenza", "assenze", "ferie", "permesso", "permessi",
    "malattia", "malattie", "dipendente", "dipendenti", "persona", "collega",
    "mese", "questo", "corrente", "gennaio", "febbraio", "marzo", "aprile",
    "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre",
    "dicembre", "oggi", "domani", "settimana", "anno", "reparto", "ufficio",
    "team", "sezione", "area", "effettuati", "registrati", "fatti", "fatto",
    "ancora", "ore", "giorno", "giorni", "residuo", "residui", "residua",
    "residue", "rimasto", "rimasti", "rimasta", "rimaste",
    "produzione", "magazzino", "amministrazione", "contabilita", "acquisti",
    # preposizioni e articoli che chiudono il nome
    "a", "al", "nel", "nella", "di", "da", "per", "in", "con", "su", "tra", "fra",
    "del", "della", "degli", "delle", "dei",
    # comparativi / quantificatori / parole di classifica: non sono mai nomi
    # ("chi ha piu ferie" e' una classifica, non il dipendente "piu").
    "chi", "piu", "più", "meno", "maggiore", "maggiori", "minore", "minori",
    "alto", "alti", "alta", "alte", "basso", "bassi", "bassa", "basse",
    "elevato", "elevati", "elevata", "elevate", "tanto", "tanti", "tanta", "tante",
    "molto", "molti", "molta", "molte", "poco", "pochi", "poca", "poche",
    "quanti", "quante", "quanto", "primi", "prime", "classifica", "graduatoria",
    "top", "elenco", "lista", "ordine",
    # metriche/termini ratei: non sono nomi di dipendente (il fallback maiuscolo
    # catturava "ROL" come nominativo).
    "rol", "ratei", "rateo", "saldo", "saldi", "ex", "fest", "festivita",
    "festività", "rimanenti", "rimanente", "accumulate", "accumulati", "maturate",
    "maturati", "spettanti", "godute", "disponibili", "disponibile",
}


def _extract_name_filter(prompt: str) -> str:
    """Estrae un nome proprio dal prompt da usare come filtro dipendente (parziale, case-insensitive)."""
    for pattern in (
        r"(?:da|del dipendente|della dipendente|per il dipendente|per la dipendente)\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
        r"(?:assenze|assenza|ferie|permessi?|malattia)\s+di\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
        r"(?:ha fatto|effettuati?\s+da|registrati?\s+da|fatti\s+da)\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
    ):
        m = re.search(pattern, prompt, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            # tronca appena incontra una stopword
            clean_words: list[str] = []
            for word in candidate.split():
                if word.lower() in _NAME_STOPWORDS:
                    break
                clean_words.append(word)
            candidate = " ".join(clean_words).strip()
            if candidate and len(candidate) >= 3:
                return candidate
    return ""


def _extract_ratei_name_filter(prompt: str) -> str:
    """Estrae il nominativo per domande sui ratei, incluso il formato "ha COGNOME?"."""
    candidate = _extract_name_filter(prompt)
    if candidate:
        return candidate
    for pattern in (
        r"(?:ferie|permessi|rol|ex[- ]fest(?:ivita)?)\s+(?:residue?|residui|rimast[ie])?\s+(?:di|per)\s+([A-Za-zÀ-ÿ'\-]+(?:\s+[A-Za-zÀ-ÿ'\-]+){0,3})",
        r"\bha\s+([A-Za-zÀ-ÿ'\-]+(?:\s+[A-Za-zÀ-ÿ'\-]+){0,3})(?:\s*\?|\s*\.|$)",
    ):
        m = re.search(pattern, prompt, re.IGNORECASE)
        if not m:
            continue
        clean_words: list[str] = []
        for word in m.group(1).strip().split():
            if word.lower() in _NAME_STOPWORDS:
                break
            clean_words.append(word)
        candidate = " ".join(clean_words).strip()
        if candidate and len(candidate) >= 3:
            return candidate
    # I cognomi in maiuscolo sono frequenti nelle richieste HR rapide.
    uppercase_tokens = re.findall(r"\b[A-ZÀ-Ý]{3,}(?:\s+[A-ZÀ-Ý]{3,}){0,2}\b", prompt)
    for candidate in uppercase_tokens:
        if candidate.lower() not in _NAME_STOPWORDS:
            return candidate.strip()
    return ""


def _extract_reparto_filter(prompt: str) -> str:
    """Estrae il nome del reparto/team dal prompt."""
    text = _norm_text(prompt)
    m = re.search(
        r"(?:reparto|ufficio|team|sezione|area|settore|del reparto|del team|dell[ao] sezione|nell[ao] sezione|nel reparto)\s+([A-Za-zÀ-ÿ0-9 /\-]{2,40}?)(?:\s*\?|\s*\.|$|\s+(?:a|di|nel|per|del|in)\b)",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    return ""


def _extract_mansione_filter(prompt: str) -> str:
    """«con mansione addetto uffici», «la mansione di saldatore» -> testo della mansione."""
    m = re.search(
        r"\bmansion[ei]\s+(?:di\s+|da\s+|come\s+|=\s*|:\s*)?([A-Za-zÀ-ÿ0-9 /\-'.]{2,40}?)"
        r"(?:\s*[?.,;]|$|\s+(?:nel|nella|del|della|in|attiv\w*|cessat\w*|e|con|che)\b)",
        _norm_text(prompt),
    )
    return m.group(1).strip() if m else ""


def _extract_part_number_filter(prompt: str) -> str:
    """Estrae un part number dal prompt da usare come filtro anomalie/OP (parziale, case-insensitive)."""
    m = re.search(
        r"(?:part\s*number|codice\s*pezzo|pn|p/n|codice)\s*[:\s]+([A-Za-z0-9\-/\.]{3,30})",
        prompt,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    m = re.search(
        r"(?:sul|del|per il|per la|riguardanti il|riguardante il|relativ[io] al|con part number)\s+([A-Za-z0-9\-/\.]{3,30})",
        prompt,
        re.IGNORECASE,
    )
    if m:
        candidate = m.group(1).strip()
        if len(candidate) >= 3:
            return candidate
    return ""


def _extract_incaricato_filter(prompt: str) -> str:
    """Estrae il nome di un incaricato/capocommessa dal prompt (anomalie, tasks)."""
    for pattern in (
        r"(?:incaricato|assegnate?\s+a|in\s+carico\s+a|capocomessa|capocommessa)\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
        r"(?:di|per)\s+([A-Z][a-zÀ-ÿ]+(?:\s+[A-Z][a-zÀ-ÿ]+){0,2})\b",
    ):
        m = re.search(pattern, prompt, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            clean_words: list[str] = []
            for word in candidate.split():
                if word.lower() in _NAME_STOPWORDS:
                    break
                clean_words.append(word)
            candidate = " ".join(clean_words).strip()
            if candidate and len(candidate) >= 3:
                return candidate
    return ""


def _extract_assegnatario_filter(prompt: str) -> str:
    """Estrae il nome dell'assegnatario dal prompt (ticket, tasks, asset)."""
    for pattern in (
        r"(?:assegnat[aeio]\s+a|in\s+carico\s+a|gestit[aeio]\s+da|responsabile)\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
        r"(?:ticket|task)\s+di\s+([A-Za-zÀ-ÿ]+(?:\s+[A-Za-zÀ-ÿ]+){0,2})",
    ):
        m = re.search(pattern, prompt, re.IGNORECASE)
        if m:
            candidate = m.group(1).strip()
            clean_words: list[str] = []
            for word in candidate.split():
                if word.lower() in _NAME_STOPWORDS:
                    break
                clean_words.append(word)
            candidate = " ".join(clean_words).strip()
            if candidate and len(candidate) >= 3:
                return candidate
    return ""


def _apply_row_filters(rows: list[dict], filters_map: dict[str, list[str]]) -> tuple[list[dict], list[str]]:
    """Applica filtri post-ACL su una lista di dizionari.

    filters_map: {valore_da_cercare: [campo1, campo2, ...]}
    Restituisce (righe_filtrate, etichette_filtri_applicati).
    """
    applied: list[str] = []
    for value, fields in filters_map.items():
        if not value:
            continue
        val_lower = value.lower()
        rows = [
            r for r in rows
            if any(val_lower in str(r.get(f) or "").lower() for f in fields)
        ]
        applied.append(f"'{value}' in {'/'.join(fields)}")
    return rows, applied


def _wants_module_catalog(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _MODULE_KEYWORDS):
        return False
    return bool(
        re.search(r"\b(che|quali|cosa|dove|elenco|lista|mostra|vedere|accedere|trovo|posso)\b", text)
        or "posso fare" in text
    )


def _wants_ticket_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _TICKET_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|quanti|quante|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|miei|mie|personali|aperti|aperte|urgenti|sospes[oaie])\b",
            text,
        )
        or re.search(r"\b(chiusi|chiuse|risolti|risolte|storico)\b", text)
    )


def _wants_task_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword.lower() in text for keyword in _TASK_KEYWORDS):
        return False
    explicit_task_domain = any(
        keyword in text
        for keyword in ("task", "tasks", "attivit", "kick-off", "kickoff", "progetto", "progetti", "gantt")
    )
    if any(keyword in text for keyword in _ASSET_KEYWORDS) and not explicit_task_domain:
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|miei|mie|personali|aperti|aperte|in corso|ritardo|scadenz[ae]|assegnat[ioe]|progetti?)\b",
            text,
        )
        or "kick-off" in text
        or "kickoff" in text
    )


def _wants_asset_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _ASSET_KEYWORDS):
        return False
    # Guardia falsi positivi: parole generiche come "scadenza"/"verifica"/"manutenzione"
    # sono in _ASSET_KEYWORDS ma compaiono anche in domande HR ("ferie in scadenza").
    # Se la domanda riguarda una metrica HR (ferie/permessi/ROL) e non cita un asset
    # specifico (macchina, PC, attrezzatura...), non e' una domanda sugli asset.
    hr_metric = any(k in text for k in ("ferie", "permessi", "rol", "ratei", "ex fest", "ex-fest"))
    asset_specific = any(k in text for k in _ASSET_SPECIFIC_KEYWORDS)
    if hr_metric and not asset_specific:
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|miei|mie|assegnat[ioe]|scadenz[ae]|manutenzion[ei]|riparazion[ei]|apert[ioe]|stato|operativ[ao])\b",
            text,
        )
        or "work order" in text
        or "ordine di lavoro" in text
    )


def _wants_carico_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    has_signal = any(keyword in text for keyword in _CARICO_SIGNAL_KEYWORDS)
    # "macchine libere/disponibili/scariche/sovraccariche" = domanda di carico
    # anche senza la parola "saturazione"/"carico".
    if not has_signal and re.search(r"\bmacchin[ae]\b", text) and re.search(
        r"\b(liber[ae]|disponibil[ei]|scarich[ae]|scarica|sovraccaric\w*)", text
    ):
        has_signal = True
    # Precisione: serve un segnale forte di "carico/saturazione/capacita".
    # "macchina" da sola NON basta (e' anche un asset/anomalia).
    if not has_signal:
        return False
    return bool(
        re.search(
            r"\b(carico|carichi|saturazione|satur[aoie]|capacita|capacità|"
            r"occupazione|occupat[ae]|quanto|quanta|quante|qual[ei]|com'?e|come|"
            r"mostra|dimmi|stato|settimana|macchin[ae]|reparto|reparti|officina)\b",
            text,
        )
    )


# Contatori MFC: segnali "forti" (dominio inequivocabile da soli) e "deboli" (una
# parola sui documenti stampati che qualifica solo con un'intenzione di volume/consumo,
# cosi' "la stampante e' rotta" -> ticket, non contatori).
_CONTATORI_STRONG_KEYWORDS = {
    "contatori", "contatore", "multifunzione", "multifunzioni",
    "fotocopiatrice", "fotocopiatrici", "fotocopie", "mfc",
}
_CONTATORI_WEAK_KEYWORDS = ("stampant", "copie", "stampe", "stampat", "toner", "consumabil")
_CONTATORI_INTENT_RE = re.compile(
    r"\b(consum\w*|volum\w*|quant[eio]|classific\w*|andament\w*|trimestr\w*|"
    r"repart[oi]|lettur\w*|rilevazion\w*|ripartizion\w*|bn|colore|a4|a3|totale|prodott\w*)\b"
)


def _wants_contatori_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if any(keyword in text for keyword in _CONTATORI_STRONG_KEYWORDS):
        return True
    # Parola "debole" (stampe/copie/stampante...) solo con un'intenzione di volume/consumo.
    if any(keyword in text for keyword in _CONTATORI_WEAK_KEYWORDS) and _CONTATORI_INTENT_RE.search(text):
        return True
    return False


# Security Center IT (SOC): keyword di security INFORMATICA inequivocabili. NB: NON usare
# il bare "sicurezza" (e' il dominio sicurezza-sul-lavoro _sicurezza_context); qui solo
# termini di cyber/IT-security (SOC, alert di sicurezza, minacce, vulnerabilita, CVE,
# vendor EDR/firewall, ransomware/phishing).
_SOC_STRONG_KEYWORDS = (
    "soc", "security center", "cybersecurity", "cyber", "minacc", "vulnerabilit",
    "cve", "ransomware", "phishing", "malware", "watchguard", "defender",
    "antivirus", "endpoint", "firewall", "alert di sicurezza",
    "mfa", "autenticazione a due fattori", "gruppi mail", "liste di distribuzione", "account microsoft",
)


def _wants_soc_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    return any(keyword in text for keyword in _SOC_STRONG_KEYWORDS)


# Suggestion Corner (SMS): "suggestion"/"pdca"/"suggeriment" sono inequivocabili;
# "segnalazione"/"sms"/"miglioramento" qualificano solo con un'intenzione di
# stato/conteggio (evita collisione con anomalie/incidenti che pure "segnalano").
_SUGGESTION_STRONG_KEYWORDS = ("suggestion", "pdca", "suggeriment")
_SUGGESTION_WEAK_KEYWORDS = ("segnalazion", "miglioram", "opportunit", "sms")
_SUGGESTION_INTENT_RE = re.compile(
    r"\b(stato|stati|fase|fasi|a che punto|quant[eio]|apert[ae]|chius[ae]|scadut[ae]|"
    r"in ritardo|classific\w*|da gestire|plan|do|check|act|reparto|reparti)\b"
)


def _wants_schede_sicurezza_context(prompt: str) -> bool:
    """Domande su STATO/metadati delle schede di sicurezza (SDS) dei prodotti chimici.

    NB: e' complementare al RAG SDS (6.2, che risponde sul CONTENUTO della scheda):
    qui rispondiamo su versione corrente, scadenza e conteggio prese visione.
    """
    text = _norm_text(prompt)
    if "sds" in text or "prodotto chimico" in text or "prodotti chimici" in text:
        return True
    if "chimic" in text and ("sostanz" in text or "prodott" in text):
        return True
    # "scheda/e di sicurezza": serve sia "scheda" sia "sicurezza"/"chimic".
    if ("scheda" in text or "schede" in text) and ("sicurezza" in text or "chimic" in text):
        return True
    # prese visione / scadenza NEL contesto schede.
    if ("presa visione" in text or "prese visione" in text or "scadut" in text) and (
        "scheda" in text or "schede" in text or "sds" in text or "chimic" in text
    ):
        return True
    return False


def _wants_suggestion_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if any(keyword in text for keyword in _SUGGESTION_STRONG_KEYWORDS):
        return True
    if any(keyword in text for keyword in _SUGGESTION_WEAK_KEYWORDS) and _SUGGESTION_INTENT_RE.search(text):
        return True
    return False


def _wants_skillmatrix_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    # Segnale forte: lessico delle abilitazioni / skill matrix.
    if any(keyword in text for keyword in _SKILLMATRIX_SIGNAL_KEYWORDS):
        return True
    # "chi puo' usare/operare/sostituire/condurre (una macchina)" e' una domanda di
    # abilitazione anche senza la parola "abilitato".
    if re.search(
        r"\bchi\b.{0,40}\b(puo|puo'|può|sa|sanno|riesce|riescono|in grado)\b.{0,40}"
        r"\b(usar\w*|operar\w*|sostitu\w*|condurr\w*|guidar\w*|lavorar\w*|stare)\b",
        text,
    ):
        return True
    # "chi sostituisce X sulla <codice-macchina>" con un codice esplicito citato.
    if "chi" in text and "sostitu" in text and _SKILLMATRIX_CODE_RE.search(text):
        return True
    # Persona/idoneita' + codice-macchina citato, ANCHE senza "chi":
    # "<nome> puo' lavorare alla DM11?", "e' idoneo/abilitato alla DM11?", "sa usare la MZ5?".
    # Il codice esplicito tiene la regola precisa (niente collisioni con carichi/asset/
    # procedure che nominano la macchina senza chiedere l'abilitazione dell'operatore).
    if _SKILLMATRIX_CODE_RE.search(text) and (
        _SKILLMATRIX_ABIL_TOPIC_RE.search(text) or _SKILLMATRIX_OPERATE_RE.search(text)
    ):
        return True
    # Reverse lookup "dove puo' lavorare NOME" / "su quali macchine ... NOME": la persona
    # e' il soggetto, non serve un codice-macchina citato.
    if _SKILLMATRIX_PERSONA_MACCHINE_RE.search(text):
        return True
    return False


def _skillmatrix_domain_guard(prompt: str) -> bool:
    """Barriera di dominio Skill Matrix: True se la domanda riguarda l'abilitazione,
    l'idoneita' o la licenza di una PERSONA su una MACCHINA.

    Serve a impedire che il RAG risponda a domande di abilitazione operatore leggendo i
    documenti indicizzati: quello e' un percorso non governato (allucinazioni + bypass di
    ACL canonico e revisione privacy del tool live). Quando questa guardia scatta e il tool
    live governato non ha prodotto dati, ``build_runtime_context`` inietta un contesto-barriera
    che sopprime il RAG e rimanda al modulo Skill Matrix. E' volutamente piu' ampia di
    ``_wants_skillmatrix_context`` (non richiede un codice risolvibile): copre anche
    "e' idoneo Tizio alla fresa grande?" dove non c'e' un codice macchina.
    """
    text = _norm_text(prompt)
    has_topic = bool(
        _SKILLMATRIX_ABIL_TOPIC_RE.search(text) or _SKILLMATRIX_OPERATE_RE.search(text)
    )
    if not has_topic:
        return False
    return bool(_SKILLMATRIX_CODE_RE.search(text) or _SKILLMATRIX_MACHINE_WORD_RE.search(text))


def _skillmatrix_guardrail_context() -> RuntimeContext:
    """Contesto-barriera: nega esplicitamente al modello di dedurre abilitazioni/idoneita'
    operatore dai documenti quando non c'e' dato live autorizzato. Sopprime il RAG a valle
    (has_runtime_context) e rimanda al modulo governato."""
    header = "DATI LIVE PORTALE - SKILL MATRIX (MOD.187)"
    return RuntimeContext(
        text=(
            f"{header}\n"
            "Esito: la domanda riguarda l'abilitazione, l'idoneita', la licenza o la disponibilita' "
            "di una persona su una macchina, ma non e' disponibile alcun dato live autorizzato. "
            "NON dedurre, affermare o negare l'abilitazione, l'idoneita' o la licenza di una singola "
            "persona su una macchina a partire dai documenti indicizzati o da conoscenze generali: "
            "questi dati provengono ESCLUSIVAMENTE dal modulo Skill Matrix (MOD.187), con i relativi "
            "permessi. Rispondi invitando ad aprire il modulo Skill Matrix e, se utile, a citare il "
            "codice macchina (es. DM11); non citare documenti come fonte di abilitazioni operatore."
        ),
        sources=("tool:skillmatrix:guardrail",),
        audit={"tool": "skillmatrix", "allowed": False, "reason": "domain_guardrail_no_live_data"},
    )


def _wants_dpi_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _DPI_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|miei|mie|personali|richiest[ae]|consegn[ae]|scadenz[ae]|scadut[ioe]|apert[ae]|approvat[ae]|rifiutat[ae]|conformit[ae])\b",
            text,
        )
        or "dpi" in text
    )


def _wants_anagrafica_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    # «quante ore di permessi ho ancora?»: i saldi si leggono nel tool anagrafica (ratei),
    # che senza questo controllo non veniva raggiunto se mancava una parola di anagrafica.
    if _wants_anagrafica_ratei_context(prompt):
        return True
    if not any(keyword in text for keyword in _ANAGRAFICA_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|elencami|lista|riepilogo|mostra|dimmi|vedere|sono|cercare|consultare|quanti|dipendenti?|anagrafica|privacy|consenso|reparti?|aree?|mansioni?|ruoli?|matricol[ae]|badge|attivi|cessati|top|primi|prime|maggior[ei]|residu[ei]|ratei|ferie|rol)\b",
            text,
        )
    )


def _wants_anagrafica_ratei_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in ("ferie", "rol", "permessi", "ex fest", "ex-fest")):
        return False
    # Indicatori espliciti di saldo/quantita residua o maturata (substring, accent-safe).
    explicit_markers = (
        "ratei", "residu", "saldo", "saldi", "ancora", "rimast", "rimanent",
        "disponibil", "accumulat", "maturat", "spettant", "godut",
    )
    if any(marker in text for marker in explicit_markers):
        return True
    # Intento di classifica/quantita sui ratei: "primi 5 per ferie piu alte",
    # "chi ha piu ferie", "ferie in ordine decrescente", "quante ferie ha Rossi",
    # "ferie piu elevate / accumulate". Gate-1 garantisce gia la metrica ferie/rol/permessi,
    # e il contesto base dipendenti non puo' rispondere a domande quantitative sulle ferie.
    ranking_intent = re.search(
        r"\b(quant[ioe]|primi|prime|top|classifica|graduatoria|ordin[ae]|"
        r"maggior[ei]|minor[ei]|elevat[ei]|alt[ei]|bass[ei]|piu)\b",
        text,
    )
    return bool(ranking_intent)


def _wants_anomalie_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _ANOMALIE_KEYWORDS):
        return False
    dati = re.search(
        r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|mie|miei|aperte|aperti|chiuse|chiusi|stato|rdc|produzione)\b",
        text,
    )
    # «come segnalo un'anomalia?» chiede come si usa il portale: risponde la guida d'uso, non l'elenco.
    if not dati and re.match(r"\s*(come|dove)\b", text):
        return False
    return bool(dati or "anomali" in text)


def _wants_procedure_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _PROCEDURE_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|miei|mie|personali|assegnat[aeio]|scadenz[ae]|scadut[aeio]|lett[ioe]|leggere|confermat[aeio]|quiz|formazione|campagn[ae])\b",
            text,
        )
        or "presa visione" in text
        or "prese visione" in text
    )


def _wants_notizie_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _NOTIZIE_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|mie|miei|pubblicat[aeio]|leggere|lette|non lette|confermare|obbligatorie|obbligatoria|compliance)\b",
            text,
        )
        or "notizi" in text
        or "comunicazion" in text
    )


def _wants_sicurezza_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _SICUREZZA_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|kpi|trend|conteggi|statistiche|anno|mese|incidenti|infortuni|preposto|segnalazioni)\b",
            text,
        )
        or "near miss" in text
        or "diario preposto" in text
    )


def _wants_cross_domain_brief(prompt: str) -> bool:
    text = _norm_text(prompt)
    if re.search(
        r"\b(sui|sulle|sugli|sulla|sul|nei|nelle|negli|nella|nel|per i|per le|per gli|solo)\s+"
        r"(task|tasks|ticket|assets?|asset|dpi|procedure|notizie|sicurezza|anomalie|assenze)\b",
        text,
    ):
        return False
    return bool(
        "cosa devo fare" in text
        or "che devo fare" in text
        or "cose da fare" in text
        or "da fare oggi" in text
        or "priorita oggi" in text
        or "prioritÃ  oggi" in text
        or "priorita della giornata" in text
        or "riepilogo operativo" in text
        or "situazione operativa" in text
        or "scadenze di oggi" in text
    )


def _wants_unavailable_domain_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if not any(keyword in text for keyword in _UNAVAILABLE_DOMAIN_KEYWORDS):
        return False
    return bool(
        re.search(
            r"\b(chi|quali|elenco|lista|riepilogo|mostra|dimmi|vedere|sono|ho|leggere|cercare|consultare|presenze|timbrature|cartellin[io]|dipendenti?)\b",
            text,
        )
    )


_MONTH_NAMES: dict[str, int] = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4,
    "maggio": 5, "giugno": 6, "luglio": 7, "agosto": 8,
    "settembre": 9, "ottobre": 10, "novembre": 11, "dicembre": 12,
}


def _target_period(prompt: str) -> tuple[str, datetime, datetime] | None:
    import calendar as _cal
    text = _norm_text(prompt)
    today = timezone.localdate()
    if "domani" in text:
        day = today + timedelta(days=1)
        label = f"domani ({day.strftime('%d-%m-%Y')})"
        start = datetime.combine(day, datetime.min.time())
        return label, start, start + timedelta(days=1)
    if "oggi" in text:
        day = today
        label = f"oggi ({day.strftime('%d-%m-%Y')})"
        start = datetime.combine(day, datetime.min.time())
        return label, start, start + timedelta(days=1)
    if "settimana" in text:
        start_day = today - timedelta(days=today.weekday())
        end_day = start_day + timedelta(days=7)
        label = f"questa settimana ({start_day.strftime('%d-%m-%Y')}-{(end_day - timedelta(days=1)).strftime('%d-%m-%Y')})"
        return label, datetime.combine(start_day, datetime.min.time()), datetime.combine(end_day, datetime.min.time())
    if "questo mese" in text or "mese corrente" in text:
        first = today.replace(day=1)
        last_day = _cal.monthrange(first.year, first.month)[1]
        last = first.replace(day=last_day)
        label = f"questo mese ({first.strftime('%B %Y')})"
        return label, datetime.combine(first, datetime.min.time()), datetime.combine(last + timedelta(days=1), datetime.min.time())
    # riconosce "gennaio 2026", "gennaio", "mese di gennaio 2026", ecc.
    for month_name, month_num in _MONTH_NAMES.items():
        if month_name in text:
            year_match = re.search(r"\b(20\d{2})\b", text)
            year = int(year_match.group(1)) if year_match else today.year
            first = date(year, month_num, 1)
            last_day = _cal.monthrange(year, month_num)[1]
            last = date(year, month_num, last_day)
            label = f"{month_name.capitalize()} {year}"
            return label, datetime.combine(first, datetime.min.time()), datetime.combine(last + timedelta(days=1), datetime.min.time())
    return None


def _aware_period(prompt: str) -> tuple[str, datetime, datetime] | None:
    """``_target_period`` con datetime aware, pronto per filtrare un DateTimeField."""
    period = _target_period(prompt)
    if not period:
        return None
    label, start, end = period
    if timezone.is_naive(start):
        start, end = timezone.make_aware(start), timezone.make_aware(end)
    return label, start, end


def _direct_count_line(
    text: str, *, total: int, capped: bool, soggetto: str, oggetto: str, period_label: str = "",
    filters: list[str] | None = None,
) -> str:
    """Riga «RISPOSTA DIRETTA: <soggetto> N <oggetto> in <periodo>» per le domande «quanti»."""
    if not _COUNT_INTENT_RE.search(text):
        return ""
    numero = f"almeno {total}" if capped else str(total)
    when = f" in {period_label}" if period_label else ""
    detail = f" (filtri: {', '.join(filters)})" if filters else ""
    return f"RISPOSTA DIRETTA: {soggetto} {numero} {oggetto}{when}{detail}.\n"


def _target_date_window(prompt: str) -> tuple[str, date, date] | None:
    import calendar as _cal
    text = _norm_text(prompt)
    today = timezone.localdate()
    if "domani" in text:
        day = today + timedelta(days=1)
        return f"domani ({day.strftime('%d-%m-%Y')})", day, day
    if "oggi" in text:
        return f"oggi ({today.strftime('%d-%m-%Y')})", today, today
    if "settimana" in text:
        start_day = today - timedelta(days=today.weekday())
        end_day = start_day + timedelta(days=6)
        return f"questa settimana ({start_day.strftime('%d-%m-%Y')}-{end_day.strftime('%d-%m-%Y')})", start_day, end_day
    if "questo mese" in text or "mese corrente" in text:
        first = today.replace(day=1)
        last_day = _cal.monthrange(first.year, first.month)[1]
        return f"questo mese ({first.strftime('%B %Y')})", first, first.replace(day=last_day)
    for month_name, month_num in _MONTH_NAMES.items():
        if month_name in text:
            year_match = re.search(r"\b(20\d{2})\b", text)
            year = int(year_match.group(1)) if year_match else today.year
            first = date(year, month_num, 1)
            last_day = _cal.monthrange(year, month_num)[1]
            return f"{month_name.capitalize()} {year}", first, date(year, month_num, last_day)
    return None


def _short_datetime(value) -> str:
    if not value:
        return "N/D"
    try:
        return timezone.localtime(value).strftime("%d-%m-%Y %H:%M")
    except (AttributeError, ValueError):
        return str(value)


def _short_date(value) -> str:
    if not value:
        return "N/D"
    try:
        return value.strftime("%d-%m-%Y")
    except AttributeError:
        return str(value)


def _display_user(user) -> str:
    if not user:
        return "non assegnato"
    full_name = ""
    try:
        full_name = user.get_full_name()
    except AttributeError:
        full_name = ""
    return (full_name or getattr(user, "username", "") or str(user)).strip() or "non assegnato"


def _row_line(row: dict[str, Any]) -> str:
    dipendente = str(row.get("dipendente") or "N/D").strip()
    tipo = str(row.get("tipo") or "Assenza").strip()
    stato = str(row.get("consenso") or "N/D").strip()
    inizio = str(row.get("inizio_label") or "").strip()
    fine = str(row.get("fine_label") or "").strip()
    dates = f" ({inizio} - {fine})" if inizio or fine else ""
    return f"- {dipendente}: {tipo}, stato {stato}{dates}"


def _ticket_line(ticket) -> str:
    assigned = (ticket.assegnato_a or "").strip() or "non assegnato"
    requester = (ticket.richiedente_nome or "").strip() or "N/D"
    return (
        f"- {ticket.numero_ticket}: {ticket.titolo}, {ticket.label_tipo}, stato {ticket.label_stato}, "
        f"priorita {ticket.label_priorita}, richiedente {requester}, assegnato a {assigned}, "
        f"aperto {_short_datetime(ticket.created_at)}"
    )


def _task_line(task, today: date) -> str:
    project = getattr(task, "project", None)
    project_name = getattr(project, "name", "") or "senza progetto"
    status = task.get_status_display() if hasattr(task, "get_status_display") else str(getattr(task, "status", "N/D"))
    assigned = _display_user(getattr(task, "assigned_to", None))
    due_date = getattr(task, "due_date", None)
    start_date = getattr(task, "next_step_due", None)
    overdue = bool(due_date and due_date < today and getattr(task, "status", "") not in {"DONE", "CANCELED"})
    late_label = ", in ritardo" if overdue else ""
    return (
        f"- {project_name}: {task.title}, stato {status}, assegnato a {assigned}, "
        f"inizio {_short_date(start_date)}, scadenza {_short_date(due_date)}{late_label}"
    )


def _project_line(project) -> str:
    number = getattr(project, "kickoff_number", None)
    prefix = f"KICK-OFF {number}" if number else str(getattr(project, "name", "") or "KICK-OFF")
    cc = project.team_display("capi_commessa") or "-"
    programmer = project.team_display("programmers") or "-"
    caporeparto = project.team_display("caporeparti") or "-"
    return (
        f"- {prefix}: capocommessa {cc}, "
        f"programmatore {programmer}, caporeparto {caporeparto}"
    )


def _asset_line(asset) -> str:
    status = asset.get_status_display() if hasattr(asset, "get_status_display") else str(getattr(asset, "status", "N/D"))
    asset_type = asset.get_asset_type_display() if hasattr(asset, "get_asset_type_display") else str(getattr(asset, "asset_type", "N/D"))
    category = getattr(getattr(asset, "asset_category", None), "label", "") or asset_type
    assigned = str(getattr(asset, "assignment_to", "") or "").strip() or "non assegnato"
    reparto = str(getattr(asset, "assignment_reparto", "") or getattr(asset, "reparto", "") or "").strip() or "N/D"
    location = str(getattr(asset, "assignment_location", "") or "").strip()
    location_text = f", collocazione {location}" if location else ""
    return (
        f"- {asset.asset_tag}: {asset.name}, {category}, stato {status}, "
        f"responsabile {assigned}, reparto {reparto}{location_text}"
    )


def _deadline_line(deadline, today: date) -> str:
    asset = getattr(deadline, "asset", None)
    asset_label = f"{getattr(asset, 'asset_tag', 'N/D')} {getattr(asset, 'name', '')}".strip()
    kind = deadline.get_deadline_type_display() if hasattr(deadline, "get_deadline_type_display") else "Scadenza"
    days = deadline.days_until_due(today) if hasattr(deadline, "days_until_due") else None
    timing = "scaduta" if days is not None and days < 0 else f"tra {days} giorni" if days is not None else "N/D"
    return f"- {asset_label}: {deadline.title}, {kind}, scadenza {_short_date(deadline.due_date)} ({timing})"


def _workorder_line(workorder) -> str:
    asset = getattr(workorder, "asset", None)
    asset_label = f"{getattr(asset, 'asset_tag', 'N/D')} {getattr(asset, 'name', '')}".strip()
    status = workorder.get_status_display() if hasattr(workorder, "get_status_display") else str(getattr(workorder, "status", "N/D"))
    kind = workorder.get_kind_display() if hasattr(workorder, "get_kind_display") else str(getattr(workorder, "kind", "N/D"))
    # Interna/esterna (overhaul manutenzione): un OdL con fornitore = eseguito da ditta terza.
    if getattr(workorder, "supplier_id", None):
        forn = getattr(workorder.supplier, "ragione_sociale", "") or str(workorder.supplier)
        esecuzione = f"esterna (Fornitore: {forn})"
    else:
        esecuzione = "interna"
    origine = workorder.get_origin_display() if hasattr(workorder, "get_origin_display") else ""
    origine_part = f", origine {origine}" if origine else ""
    return (
        f"- {asset_label}: {workorder.title}, {kind}, stato {status}, {esecuzione}{origine_part}, "
        f"aperto {_short_datetime(workorder.opened_at)}"
    )


def _maintenance_line(row, today: date) -> str:
    """Manutenzione dei piani o verifica di impianto, dalla fonte comune delle scadenze."""
    dove = f"{row.asset_tag} {row.asset_name}".strip() or row.target_label or "asset non specificato"
    giorni = row.days_until(today)
    quando = f"scaduta da {-giorni} giorni" if giorni < 0 else f"tra {giorni} giorni"
    ditta = f", ditta {row.supplier}" if row.supplier else ""
    return f"- {dove}: {row.title}, {row.kind_label}, prevista {_short_date(row.due_date)} ({quando}){ditta}"


def _maintenance_done_line(occorrenza) -> str:
    asset = occorrenza.asset
    return f"- {asset.asset_tag} {asset.name}: {occorrenza.plan.label}, fatta il {_short_date(occorrenza.completed_on)}"


def _repair_ticket_line(ticket) -> str:
    asset = ticket.asset
    ditta = f", ditta {ticket.delegato_fornitore}" if ticket.delegato_fornitore_id else ""
    return (f"- {asset.asset_tag} {asset.name}: {ticket.numero_ticket} {ticket.titolo}, stato "
            f"{ticket.get_stato_display()}{ditta}, aperto {_short_datetime(ticket.created_at)}")


def _verification_line(verification) -> str:
    try:
        assets = list(verification.assets.all()[:3])
    except Exception:
        assets = []
    labels = ", ".join(f"{asset.asset_tag} {asset.name}".strip() for asset in assets) if assets else "asset non specificati"
    return f"- {verification.name}: prossima verifica {_short_date(verification.next_verification_date)}, asset {labels}"


def _dpi_item_label(richiesta) -> str:
    pieces = [getattr(richiesta.categoria, "nome", "") or "DPI"]
    if getattr(richiesta, "tipo_dpi", None):
        pieces.append(richiesta.tipo_dpi.nome)
    if getattr(richiesta, "modello_dpi", None):
        pieces.append(richiesta.modello_dpi.nome)
    if getattr(richiesta, "taglia_dpi", None):
        pieces.append(f"taglia {richiesta.taglia_dpi.valore}")
    return " / ".join(piece for piece in pieces if piece)


def _dpi_line(richiesta, *, include_requester: bool) -> str:
    consegna = getattr(richiesta, "consegna", None)
    requester = f", richiedente {richiesta.richiedente_nome}" if include_requester else ""
    delivery = ""
    if consegna:
        delivery = f", consegnato {_short_date(consegna.data_consegna)}"
        if consegna.data_scadenza_stimata:
            delivery += f", scadenza {_short_date(consegna.data_scadenza_stimata)}"
    return (
        f"- {richiesta.numero}: {_dpi_item_label(richiesta)}, quantita {richiesta.quantita}, "
        f"stato {richiesta.label_stato}{requester}{delivery}, aperta {_short_datetime(richiesta.created_at)}"
    )


def _bool_label(value) -> str:
    if value in (True, 1, "1", "true", "True", "SI", "Si", "si", "Sì", "sì"):
        return "si"
    if value in (False, 0, "0", "false", "False", "NO", "No", "no"):
        return "no"
    return "N/D" if value in (None, "") else str(value)


def _anomalie_line(row: dict[str, Any]) -> str:
    identifier = row.get("id") or row.get("local_id") or row.get("sharepoint_item_id") or "N/D"
    op = row.get("ex_op_nominativo") or row.get("title") or "OP non specificata"
    part_number = row.get("part_number") or ""
    op_suffix = f" ({part_number})" if part_number else ""
    seriale = row.get("seriale") or "N/D"
    status = "chiusa" if _bool_label(row.get("chiudere")) == "si" else "aperta"
    avanzamento = row.get("avanzamento") or "N/D"
    rdc = row.get("numero_rdc") or ("da aprire" if _bool_label(row.get("aprire_rdc")) == "si" else "no")
    recuperato = _bool_label(row.get("pezzo_recuperato"))
    cliente = _bool_label(row.get("segnalare_cliente"))
    modified = _short_datetime(row.get("modified_datetime"))
    return (
        f"- Anomalia {identifier}: OP {op}{op_suffix}, seriale {seriale}, stato {status}, "
        f"avanzamento {avanzamento}, pezzo recuperato {recuperato}, RDC {rdc}, "
        f"cliente da segnalare {cliente}, aggiornata {modified}"
    )


def _procedure_assignment_line(assignment) -> str:
    campaign = assignment.campaign
    revision = assignment.revision
    document = revision.document
    status = assignment.get_status_display() if hasattr(assignment, "get_status_display") else str(assignment.status)
    confirmed = _short_datetime(assignment.read_confirmed_at) if assignment.read_confirmed_flag else "non confermata"
    return (
        f"- {campaign.name}: {document.code} {document.title}, tipo {document.document_type}, "
        f"rev. {revision.revision_code}, stato {status}, scadenza {_short_date(assignment.due_date)}, "
        f"presa visione {confirmed}"
    )


def _procedure_campaign_line(campaign) -> str:
    status = campaign.get_status_display() if hasattr(campaign, "get_status_display") else str(campaign.status)
    total = getattr(campaign, "assignment_count", 0) or 0
    confirmed = getattr(campaign, "confirmed_count", 0) or 0
    pending = getattr(campaign, "pending_count", 0) or 0
    overdue = getattr(campaign, "overdue_count", 0) or 0
    documents = getattr(campaign, "document_count", 0) or 0
    percent = round((confirmed / total) * 100) if total else 0
    return (
        f"- {campaign.name}: stato {status}, inizio {_short_date(campaign.start_date)}, "
        f"scadenza {_short_date(campaign.due_date)}, documenti {documents}, assegnazioni {total}, "
        f"confermate {confirmed} ({percent}%), pendenti {pending}, scadute {overdue}"
    )


def _notizia_line(notizia, compliance: str) -> str:
    mandatory = "obbligatoria" if getattr(notizia, "obbligatoria", False) else "informativa"
    attachment_count = getattr(notizia, "attachment_count", 0) or 0
    attachments = f", allegati {attachment_count}" if attachment_count else ", nessun allegato registrato"
    return (
        f"- {notizia.titolo}: {mandatory}, versione {notizia.versione}, "
        f"pubblicata {_short_datetime(notizia.pubblicato_il)}, compliance utente {compliance}{attachments}"
    )


def _safety_trend_line(item: dict[str, Any]) -> str:
    return f"{item.get('label')}: {item.get('count', 0)}"


def _legacy_identity(request) -> tuple[str, str, int | None]:
    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    name = str(getattr(legacy_user, "nome", "") or "").strip()
    email = str(getattr(legacy_user, "email", "") or "").strip()
    if not name:
        name = (request.user.get_full_name() or request.user.get_username() or "").strip()
    if not email:
        email = str(getattr(request.user, "email", "") or "").strip()
    legacy_id = getattr(legacy_user, "id", None)
    try:
        legacy_id = int(legacy_id) if legacy_id is not None else None
    except (TypeError, ValueError):
        legacy_id = None
    return name, email, legacy_id


def _row_line_extended(row: dict) -> str:
    """Versione estesa di _row_line che include il reparto se disponibile."""
    dipendente = str(row.get("dipendente") or "N/D")
    tipo = str(row.get("tipo") or row.get("tipo_assenza") or "N/D")
    stato = str(row.get("consenso") or "N/D")
    inizio = str(row.get("inizio_label") or "N/D")
    fine = str(row.get("fine_label") or "N/D")
    capo = str(row.get("capo") or "").strip()
    reparto_part = f", reparto: {capo}" if capo else ""
    return f"- {dipendente}{reparto_part}: {tipo}, dal {inizio} al {fine}, stato: {stato}"


def _full_name_from_anagrafica_row(row: dict) -> str:
    nome = str(row.get("nome") or "").strip()
    cognome = str(row.get("cognome") or "").strip()
    full_name = " ".join(part for part in (nome, cognome) if part).strip()
    if full_name:
        return full_name
    alias = str(row.get("aliasusername") or "").strip()
    return alias or f"ID {row.get('id') or 'N/D'}"


def _is_anagrafica_row_active(row: dict, aziendale: Any | None) -> bool:
    if getattr(aziendale, "data_cessazione", None):
        return False
    raw_attivo = row.get("attivo")
    return raw_attivo not in {0, False, "0"}


def _anagrafica_dipendente_line(row: dict, aziendale: Any | None, *, include_privacy: bool) -> str:
    parts: list[str] = []
    matricola = str(row.get("matricola") or "").strip()
    reparto = str(row.get("reparto") or "").strip()
    mansione = str(row.get("mansione") or "").strip()
    area = str(getattr(aziendale, "area", "") or "").strip() if aziendale else ""
    ruolo = str(getattr(aziendale, "ruolo_aziendale", "") or "").strip() if aziendale else ""
    status = "attivo" if _is_anagrafica_row_active(row, aziendale) else "cessato/non attivo"

    if matricola:
        parts.append(f"matricola {matricola}")
    if reparto:
        parts.append(f"reparto {reparto}")
    if area:
        parts.append(f"area {area}")
    if mansione:
        parts.append(f"mansione {mansione}")
    if ruolo:
        parts.append(f"ruolo aziendale {ruolo}")
    parts.append(f"stato {status}")
    if include_privacy:
        consenso = "si" if bool(getattr(aziendale, "consenso_privacy", False)) else "no"
        data_consenso = _short_date(getattr(aziendale, "data_consenso_privacy", None))
        suffix = f" ({data_consenso})" if data_consenso != "N/D" else ""
        parts.append(f"consenso privacy: {consenso}{suffix}")
    return f"- {_full_name_from_anagrafica_row(row)}: {', '.join(parts)}"


def _extract_top_limit(prompt: str, *, default: int = 5, max_limit: int = 30) -> int:
    text = _norm_text(prompt)
    match = re.search(r"\b(?:top|primi|prime)\s+(\d{1,2})\b", text)
    if not match:
        match = re.search(r"\b(\d{1,2})\s+(?:dipendenti|persone|righe|risultati)\b", text)
    if not match:
        return default
    try:
        return max(1, min(int(match.group(1)), max_limit))
    except (TypeError, ValueError):
        return default


_HOURS_THRESHOLD_RE = re.compile(
    r"\b(pi[uù] di|oltre|sopra|superiore a|superiori a|maggiore di|maggiori di|almeno|meno di|sotto|inferiore a|inferiori a|minore di|minori di)"
    r"\s+(?:le\s+|i\s+)?(\d+(?:[.,]\d+)?)\s*(ore|ora|h|giorni|giorno|gg)?\b"
)
_LIST_ALL_RE = re.compile(r"\b(tutti|tutte|elenco|elencami|elenca|lista)\b")


def _extract_hours_threshold(prompt: str) -> tuple[str, Decimal, str] | None:
    """«più di 100 ore», «almeno 10 giorni», «meno di 8 ore» -> (lookup, ore, etichetta).

    Senza la soglia, «elencami i dipendenti con più di 100 ore di ferie» diventava la classifica
    dei primi 5 e l'assistente la presentava come elenco completo (feedback negativo 21/07).
    """
    match = _HOURS_THRESHOLD_RE.search(_norm_text(prompt))
    if not match:
        return None
    word, number, unit = match.group(1), match.group(2), match.group(3) or "ore"
    try:
        value = Decimal(number.replace(",", "."))
    except InvalidOperation:
        return None
    hours = value * Decimal("7.5") if unit.startswith("g") else value
    if word == "almeno":
        lookup = "gte"
    elif word.startswith(("meno", "sotto", "inferior", "minor")):
        lookup = "lt"
    else:
        lookup = "gt"
    symbol = {"gt": ">", "gte": ">=", "lt": "<"}[lookup]
    unit_label = "giorni" if unit.startswith("g") else "ore"
    label = f"{symbol} {number} {unit_label}" + (f" ({_format_hours(hours)} ore)" if unit_label == "giorni" else "")
    return lookup, hours, label


def _ratei_field_from_prompt(prompt: str) -> tuple[str, str]:
    text = _norm_text(prompt)
    if "rol" in text:
        return "rol_residui", "ROL residui"
    if "permessi" in text:
        return "permessi_residui", "Permessi residui"
    if "ex fest" in text or "ex-fest" in text:
        return "ex_fest_residui", "Ex festivita residue"
    return "ferie_residui", "Ferie residue"


def _format_hours(value: Any) -> str:
    try:
        amount = Decimal(str(value or "0"))
    except (InvalidOperation, ValueError):
        amount = Decimal("0")
    return f"{amount:.2f}"


def _format_days_from_hours(value: Any) -> str:
    try:
        amount = Decimal(str(value or "0"))
    except (InvalidOperation, ValueError):
        amount = Decimal("0")
    if amount == 0:
        return "0.00"
    return f"{(amount / Decimal('7.5')):.2f}"


def _wants_days_ratei(prompt: str) -> bool:
    return bool(re.search(r"\bgiorn[io]\b", _norm_text(prompt)))


def _anagrafica_ratei_line(saldo: Any, name_by_id: dict[int, str], reparto_by_id: dict[int, str], field_name: str) -> str:
    legacy_id = int(getattr(saldo, "legacy_anagrafica_id", 0) or 0)
    name = name_by_id.get(legacy_id) or f"Dipendente ID {legacy_id or 'non risolto'}"
    reparto = reparto_by_id.get(legacy_id, "")
    reparto_part = f", reparto {reparto}" if reparto else ""
    return (
        f"- {name}{reparto_part}: {_format_hours(getattr(saldo, field_name, 0))} ore, "
        f"periodo {_short_date(getattr(saldo, 'data_competenza', None))}"
    )


def _ratei_value_label(value: Any, *, include_days: bool) -> str:
    label = f"{_format_hours(value)} ore"
    if include_days:
        label += f" ({_format_days_from_hours(value)} giorni a 7.5 ore/giorno)"
    return label


def _aggregate_absences(rows: list[dict]) -> str:
    """Aggrega le righe assenze per dipendente per ridurre il testo inviato al modello.

    Produce una riga per dipendente con tutti i tipi di assenza e il numero di eventi,
    mantenendo tutte le informazioni senza troncamenti.
    """
    from collections import defaultdict
    by_person: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        key = str(row.get("dipendente") or "N/D").strip()
        by_person[key].append(row)

    out_lines: list[str] = []
    for dipendente in sorted(by_person):
        person_rows = by_person[dipendente]
        display_name = dipendente.title()
        capo = str(person_rows[0].get("capo") or "").strip()
        reparto_part = f" [{capo.title()}]" if capo else ""
        eventi: list[str] = []
        for r in person_rows:
            tipo = str(r.get("tipo") or "Assenza").strip()
            inizio = str(r.get("inizio_label") or "").strip()
            fine = str(r.get("fine_label") or "").strip()
            stato = str(r.get("consenso") or "").strip()
            # rimuove ore e anno (rumore): mostra solo gg/mm
            inizio_d = inizio.split(" ")[0] if " " in inizio else inizio
            fine_d = fine.split(" ")[0] if " " in fine else fine
            inizio_d = "/".join(inizio_d.split("/")[:2]) if inizio_d.count("/") == 2 else inizio_d
            fine_d = "/".join(fine_d.split("/")[:2]) if fine_d.count("/") == 2 else fine_d
            date_part = inizio_d + (f"-{fine_d}" if fine_d and fine_d != inizio_d else "")
            eventi.append(f"{tipo} {date_part}" + (f" [{stato}]" if stato and stato.lower() != "approvato" else ""))
        out_lines.append(f"- {display_name}{reparto_part}: {', '.join(eventi)}")
    return "\n".join(out_lines)


def _absence_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "absence", _wants_absence_list(prompt)):
        return RuntimeContext()
    period = _target_period(prompt)
    if period is None:
        return RuntimeContext()

    from assenze.views import (
        _assenze_permissions,
        _load_all_assenze_periodo,
        _load_assenze_car_periodo,
    )

    label, start, end = period
    name_filter = _extract_name_filter(prompt)
    reparto_filter = _extract_reparto_filter(prompt)
    perms = _assenze_permissions(request)
    group = str(perms.get("group") or "UTENTI")

    if not perms.get("can_view_calendar"):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ASSENZE\n"
                f"Richiesta: elenco assenti per {label}.\n"
                "Esito autorizzazione: negato. L'utente corrente non ha permessi calendario assenze; "
                "non fornire nomi o dettagli di altri dipendenti. Indica di usare il modulo Assenze o chiedere "
                "a CAR/Amministrazione."
            ),
            sources=("tool:assenze:accesso-negato",),
            audit={"tool": "assenze_periodo", "allowed": False, "period": label, "group": group},
        )

    if perms.get("can_update_any"):
        rows = _load_all_assenze_periodo(start, end, limit=300)
        scope = "tutte le assenze visibili ad Amministrazione"
    else:
        manager_name, manager_email, legacy_id = _legacy_identity(request)
        rows = _load_assenze_car_periodo(
            legacy_id,
            start,
            end,
            limit=200,
            manager_name=manager_name,
            manager_email=manager_email,
        )
        scope = "assenze del reparto/team gestito dal CAR"

    # applica filtri estratti dal prompt
    filters_applied: list[str] = []
    if name_filter:
        name_lower = name_filter.lower()
        rows = [r for r in rows if name_lower in str(r.get("dipendente") or "").lower()]
        filters_applied.append(f"dipendente contiene '{name_filter}'")
    if reparto_filter:
        reparto_lower = reparto_filter.lower()
        rows = [
            r for r in rows
            if reparto_lower in str(r.get("capo") or "").lower()
            or reparto_lower in str(r.get("dipendente") or "").lower()
        ]
        filters_applied.append(f"reparto contiene '{reparto_filter}'")

    filter_note = f"Filtri applicati: {', '.join(filters_applied)}.\n" if filters_applied else ""

    if rows:
        lines = _aggregate_absences(rows)
        dipendenti_count = len({str(r.get("dipendente") or "") for r in rows})
    else:
        lines = "Nessuna assenza trovata con i criteri indicati."
        dipendenti_count = 0

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ASSENZE\n"
            f"Periodo richiesto: {label}.\n"
            f"Ambito autorizzato: {scope}.\n"
            f"{filter_note}"
            f"Dipendenti assenti: {dipendenti_count} (eventi totali: {len(rows)}).\n"
            "ISTRUZIONE RISPOSTA: elenca ogni dipendente UNA SOLA VOLTA esattamente come appare "
            "qui sotto. Non raggruppare per tipo di assenza. Non inventare dati. "
            "Non dire che non ci sono dati: ci sono esattamente "
            f"{dipendenti_count} dipendenti assenti elencati di seguito.\n"
            f"{lines}"
        ),
        sources=("tool:assenze:periodo",),
        audit={
            "tool": "assenze_periodo",
            "allowed": True,
            "period": label,
            "group": group,
            "row_count": len(rows),
            "filters": filters_applied or None,
        },
    )


def _module_catalog_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "modules", _wants_module_catalog(prompt)):
        return RuntimeContext()

    from core.context_processors import legacy_nav

    nav_context = legacy_nav(request) or {}
    items = list(nav_context.get("nav_items") or [])
    visible: list[str] = []
    for item in items[:40]:
        label = str(getattr(item, "label", "") or "").strip()
        href = str(getattr(item, "href", "") or getattr(item, "legacy_url", "") or "").strip()
        coming = bool(getattr(item, "coming", False))
        if not label:
            continue
        suffix = " (in arrivo)" if coming else ""
        visible.append(f"- {label}{suffix}: {href or 'URL non disponibile'}")

    if not visible:
        visible_text = "Nessun modulo visibile nella navigazione per l'utente corrente."
    else:
        visible_text = "\n".join(visible)

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - MODULI DISPONIBILI\n"
            "Ambito autorizzato: voci di navigazione visibili all'utente corrente.\n"
            "Regole risposta: usa solo i moduli elencati qui sotto; se l'utente chiede dati operativi di un modulo "
            "che non ha un tool runtime dedicato, spiega che puoi indicare dove aprire il modulo ma non leggere "
            "automaticamente quei dati live.\n"
            f"Moduli visibili: {len(visible)}.\n"
            f"{visible_text}"
        ),
        sources=("tool:portale:moduli",),
        audit={"tool": "module_catalog", "allowed": True, "row_count": len(visible)},
    )


def _ruoli_utente_testo(request) -> str:
    """I ruoli del portale dell'utente e da dove arrivano, solo col sistema dei ruoli acceso."""
    try:
        from core.permessi import sistema_ruoli_attivo
        from core.permessi.motore import contesto_per
        from core.permessi.organigramma import ruoli_spiegati

        if not sistema_ruoli_attivo():
            return ""
        voci = ruoli_spiegati(contesto_per(request).legacy_user_id)
    except Exception:
        return ""  # senza ruoli il contesto resta quello dei permessi: nessun dato in piu'
    if not voci:
        return ""
    righe = ["Ruoli del portale dell'utente (dal piu' alto in ordine):"]
    for v in voci:
        if v["fonte"] == "organigramma":
            origine = "dall'organigramma: " + ", ".join(v["da"])
        elif v["fonte"] == "base":
            origine = "ruolo base (chi non ha altri ruoli)"
        else:
            origine = "assegnato a mano" + (f", valido fino al {v['scade_il']:%d/%m/%Y}" if v["scade_il"] else "")
        righe.append(f"- {v['nome']} ({origine})")
    return "\n".join(righe)


def _permessi_context(request, prompt: str) -> RuntimeContext:
    """Permessi reali dell'utente sul modulo nominato («posso inserire un timbro?»)."""
    from . import permessi_utente

    raw_prompt = getattr(request, "ai_prompt_raw", None) or prompt
    if not permessi_utente.vuole_permessi(raw_prompt):
        return RuntimeContext()
    moduli = permessi_utente.moduli_citati(raw_prompt)
    if not moduli:
        return RuntimeContext()
    if not getattr(getattr(request, "user", None), "is_authenticated", False):
        return RuntimeContext()

    blocchi: list[str] = []
    audit_moduli: list[dict[str, Any]] = []
    for modulo in moduli:
        accesso = permessi_utente.accesso_modulo(request, modulo)
        azioni, totale = permessi_utente.azioni_modulo(request, modulo, raw_prompt) if accesso else ([], 0)
        righe = [f"Modulo: {modulo.nome} ({modulo.path})", f"Accesso al modulo: {'SI' if accesso else 'NO'}"]
        if azioni:
            righe.append("Azioni:")
            righe.extend(f"- {etichetta}: {'SI' if ok else 'NO'}" for etichetta, ok in azioni)
            if totale > len(azioni):
                righe.append(f"(mostrate {len(azioni)} azioni su {totale}, quelle piu' vicine alla domanda)")
        elif accesso:
            righe.append("Azioni: il modulo non ha permessi di dettaglio registrati; vale l'accesso al modulo.")
        blocchi.append("\n".join(righe))
        audit_moduli.append({"modulo": modulo.slug, "accesso": accesso, "azioni": len(azioni)})

    ruoli_testo = _ruoli_utente_testo(request)
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - PERMESSI DELL'UTENTE CORRENTE\n"
            + "\n\n".join(blocchi)
            + (f"\n\n{ruoli_testo}" if ruoli_testo else "")
            + "\nISTRUZIONE RISPOSTA: sono i permessi reali dell'utente che sta scrivendo. A «posso…?» rispondi "
            "SI o NO usando questo elenco. Se un'azione e' NO, spiega che il pulsante non gli compare e che il "
            "permesso si chiede a un amministratore del portale. Se l'accesso al modulo e' NO, non descrivere "
            "dati del modulo. Non citare permessi che non sono in elenco. Se l'utente chiede perche' ha o non ha "
            "un permesso, usa i suoi ruoli: quelli «dall'organigramma» arrivano dal ruolo che ricopre in "
            "Anagrafica e cambiano se cambia quel ruolo; quelli «a mano» li assegna un amministratore del "
            "portale (con la data di scadenza, se c'e')."
        ),
        sources=("tool:portale:permessi",),
        audit={"tool": "permessi_utente", "allowed": True, "moduli": audit_moduli},
    )


_SPIEGA_INTENT_RE = re.compile(
    r"\b(che )?cosa (significa|vuol dire|vuole dire|indica|sono|e'|è)\b|\bcos['’]? ?(e'|è)\b|\bche (significa|vuol dire)\b|"
    r"\bspiega\w*\b|\bsignificato\b|\bperch[eé'] .* (stato|soglia)\b",
    re.IGNORECASE,
)


def _spiega_stato_context(request, prompt: str) -> RuntimeContext:
    """«Cosa significa lo stato X?»: significato e valore reale dalla guida dinamica dei moduli."""
    from core import guida_dinamica

    raw_prompt = getattr(request, "ai_prompt_raw", None) or prompt
    if not _SPIEGA_INTENT_RE.search(raw_prompt or ""):
        return RuntimeContext()
    try:
        voci = guida_dinamica.spiegazioni_per(request, raw_prompt)
    except Exception:
        return RuntimeContext()
    if not voci:
        return RuntimeContext()
    righe = []
    for v in voci:
        valore = f" Valore attuale nella configurazione: {v['valore']}." if v.get("valore") else ""
        righe.append(f"- «{v['termine']}» ({v['modulo']} › {v['pagina']}): {v['significato']}{valore} Apri nel portale: {v['url']}")
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - STATI E SOGLIE (significato e valori attuali della configurazione)\n"
            + "\n".join(righe)
            + "\nISTRUZIONE RISPOSTA: spiega il termine con queste parole e riporta il valore attuale cosi' com'e'. "
            "Se la domanda nomina un modulo usa la voce di quel modulo. Non aggiungere soglie o valori non in elenco."
        ),
        sources=("tool:portale:spiegazioni",),
        audit={"tool": "spiega_stato", "allowed": True, "row_count": len(voci)},
    )


def _ticket_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "tickets", _wants_ticket_context(prompt)):
        return RuntimeContext()

    from tickets import views as ticket_views
    from tickets.models import PrioritaTicket, StatoTicket, Ticket, TipoTicket

    text = _norm_text(prompt)
    manager_types = [
        ticket_type
        for ticket_type in (TipoTicket.IT, TipoTicket.MAN)
        if ticket_views._can_manage_tickets(request, ticket_type)
    ]
    # «ho aperto», «creati da me»: i ticket richiesti dall'utente, anche se gestisce la coda.
    self_request = bool(_TICKET_SELF_RE.search(text))
    manager_scope = bool(manager_types) and not self_request

    filters: list[str] = []
    if manager_scope:
        qs = Ticket.objects.filter(tipo__in=manager_types)
        if len(manager_types) == 2:
            scope = "gestione:IT+MAN"
            scope_label = "ticket gestibili IT e Manutenzione"
        else:
            scope = f"gestione:{manager_types[0]}"
            scope_label = f"ticket gestibili {dict(TipoTicket.choices).get(manager_types[0], manager_types[0])}"
    else:
        name, email, legacy_id = _legacy_identity(request)
        # Solo identificativi stabili: il nome non identifica (omonimi).
        identity_q = Q(richiedente_user_id=request.user.id)
        if legacy_id is not None:
            identity_q |= Q(richiedente_legacy_user_id=legacy_id)
        if email:
            identity_q |= Q(richiedente_email__iexact=email)
        if not getattr(request.user, "is_authenticated", False):
            return RuntimeContext(
                text=(
                    "DATI LIVE PORTALE - TICKET\n"
                    "Esito autorizzazione: negato. Non e' stato possibile identificare l'utente corrente; "
                    "non fornire dati ticket e invita ad aprire il modulo Ticket."
                ),
                sources=("tool:tickets:accesso-negato",),
                audit={"tool": "tickets_summary", "allowed": False, "reason": "missing_identity"},
            )
        qs = Ticket.objects.filter(identity_q)
        scope = "personale"
        scope_label = "ticket aperti o richiesti dall'utente corrente"

    # Periodo di apertura («questo mese», «oggi», «settembre»): filtra su created_at.
    period = _aware_period(prompt)
    period_label = ""
    if period:
        period_label, period_start, period_end = period
        qs = qs.filter(created_at__gte=period_start, created_at__lt=period_end)
        filters.append(f"aperti in {period_label}")

    open_statuses = (StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA)
    if re.search(r"\b(urgente|urgenti|critico|critici)\b", text):
        qs = qs.filter(priorita=PrioritaTicket.URGENTE, stato__in=open_statuses)
        filters.extend(["priorita=urgente", "stato=aperto"])
    elif re.search(r"\b(chiusi|chiuse|chiuso|risolti|risolte|risolto)\b", text):
        qs = qs.filter(stato__in=(StatoTicket.RISOLTO, StatoTicket.CHIUSO))
        filters.append("stato=risolto/chiuso")
    elif re.search(r"\b(tutti|tutte|storico)\b", text) or period or self_request:
        # «quanti ticket ho aperto questo mese»: «aperto» è l'azione, non lo stato.
        filters.append("stato=tutti")
    else:
        qs = qs.filter(stato__in=open_statuses)
        filters.append("stato=aperto")

    rows = list(qs.order_by("-created_at")[:_TICKET_MAX_ROWS])

    # filtri post-ACL estratti dal prompt
    richiedente_filter = _extract_name_filter(prompt)
    assegnatario_filter = _extract_assegnatario_filter(prompt)
    reparto_filter = _extract_reparto_filter(prompt)
    extra_filters: list[str] = []
    if richiedente_filter:
        rn_lower = richiedente_filter.lower()
        rows = [r for r in rows if rn_lower in str(r.richiedente_nome or "").lower()]
        extra_filters.append(f"richiedente contiene '{richiedente_filter}'")
    if assegnatario_filter:
        an_lower = assegnatario_filter.lower()
        rows = [r for r in rows if an_lower in str(r.assegnato_a or "").lower()]
        extra_filters.append(f"assegnatario contiene '{assegnatario_filter}'")
    if reparto_filter:
        rp_lower = reparto_filter.lower()
        rows = [
            r for r in rows
            if rp_lower in str(r.richiedente_nome or "").lower()
            or rp_lower in str(r.assegnato_a or "").lower()
        ]
        extra_filters.append(f"reparto/area contiene '{reparto_filter}'")
    filters.extend(extra_filters)
    total = len(rows)
    total_label = f"almeno {total}" if total >= _TICKET_MAX_ROWS else str(total)
    rows = rows[:30]

    lines = "\n".join(_ticket_line(ticket) for ticket in rows) if rows else "Nessun ticket trovato per i filtri richiesti."
    shown_note = f" (mostrati i {len(rows)} più recenti)" if total > len(rows) else ""

    direct = _direct_count_line(
        text, total=total, capped=total >= _TICKET_MAX_ROWS,
        soggetto="Hai aperto" if scope == "personale" else "Risultano", oggetto="ticket",
        period_label=period_label, filters=filters,
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - TICKET\n"
            f"Ambito autorizzato: {scope_label}.\n"
            f"Filtri applicati: {', '.join(filters) if filters else 'nessuno'}.\n"
            f"Ticket trovati: {total_label}{shown_note}.\n"
            f"{direct}"
            "ISTRUZIONE RISPOSTA: questi sono dati reali del modulo Ticket letti per l'utente. "
            "Se e' presente la RISPOSTA DIRETTA, parti da quella. Poi elenca i ticket qui sotto uno per uno. "
            "Non sintetizzare, non raggruppare, non inventare dati non presenti. "
            "Riporta numero, titolo, tipo, stato, priorita, richiedente, assegnatario e data apertura.\n"
            f"{lines}"
        ),
        sources=("tool:tickets:riepilogo",),
        audit={
            "tool": "tickets_summary",
            "allowed": True,
            "scope": scope,
            "filters": filters,
            "row_count": len(rows),
            "total": total,
        },
    )


def _tasks_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "tasks", _wants_task_context(prompt)):
        return RuntimeContext()

    from tasks import access as task_access
    from tasks.models import TaskStatus

    if not task_access.has_task_permission(request, "tasks_view"):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - KICK-OFF / TASKS\n"
                "Esito autorizzazione: negato. L'utente corrente non ha accesso al modulo KICK-OFF; "
                "non fornire progetti, attivita', scadenze o assegnazioni."
            ),
            sources=("tool:tasks:accesso-negato",),
            audit={"tool": "tasks_summary", "allowed": False, "reason": "missing_tasks_view"},
        )

    text = _norm_text(prompt)
    today = timezone.localdate()
    active_statuses = (TaskStatus.TODO, TaskStatus.IN_PROGRESS)
    qs = task_access.scoped_tasks_queryset(request)
    filters: list[str] = []

    if re.search(r"\b(ritardo|ritardi|scadut[ioa]?)\b", text):
        qs = qs.filter(status__in=active_statuses, due_date__lt=today)
        filters.append("solo task attivi in ritardo")
    elif re.search(r"\b(completat[ioa]?|finit[ioa]?|chius[ioa]?|done)\b", text):
        qs = qs.filter(status=TaskStatus.DONE)
        filters.append("stato=done")
    else:
        qs = qs.filter(status__in=active_statuses)
        filters.append("stato=aperto")

    window = _target_date_window(prompt)
    task_period_label = ""
    if window is not None:
        label, start_day, end_day = window
        task_period_label = label
        qs = qs.filter(Q(due_date__range=(start_day, end_day)) | Q(next_step_due__range=(start_day, end_day)))
        filters.append(f"periodo={label}")
    if re.search(r"\b(miei|mie|assegnat[aeio] a me)\b", text):
        qs = qs.filter(assigned_to=request.user)
        filters.append("assegnati all'utente")

    _raw_task_rows = list(qs.order_by("due_date", "next_step_due", "-updated_at")[:_COUNT_MAX_ROWS])

    # filtri post-ACL estratti dal prompt
    task_assegnatario_filter = _extract_assegnatario_filter(prompt)
    task_progetto_filter = ""
    _prog_m = re.search(r"(?:progetto|kick-off|kickoff)\s+([A-Za-zÀ-ÿ0-9 /\-\.]{2,40}?)(?:\s*[?.]|$)", text, re.IGNORECASE)
    if _prog_m:
        task_progetto_filter = _prog_m.group(1).strip()
    task_extra_filters: list[str] = []
    if task_assegnatario_filter:
        an_lower = task_assegnatario_filter.lower()
        _raw_task_rows = [
            t for t in _raw_task_rows
            if an_lower in _display_user(getattr(t, "assigned_to", None)).lower()
        ]
        task_extra_filters.append(f"assegnatario contiene '{task_assegnatario_filter}'")
    if task_progetto_filter:
        pg_lower = task_progetto_filter.lower()
        _raw_task_rows = [
            t for t in _raw_task_rows
            if pg_lower in str(getattr(getattr(t, "project", None), "name", "") or "").lower()
        ]
        task_extra_filters.append(f"progetto contiene '{task_progetto_filter}'")
    if task_extra_filters:
        filters.extend(task_extra_filters)
    task_total = len(_raw_task_rows)
    rows = _raw_task_rows[:30]
    task_direct = _direct_count_line(
        text, total=task_total, capped=task_total >= _COUNT_MAX_ROWS, soggetto="Risultano",
        oggetto="task", period_label=task_period_label, filters=filters,
    )

    task_lines = "\n".join(_task_line(task, today) for task in rows) if rows else "Nessun task trovato per i filtri richiesti."

    project_lines = ""
    project_count = 0
    if re.search(r"\b(progetto|progetti|kick-off|kickoff|portfolio)\b", text):
        projects = list(task_access.scoped_projects_queryset(request).order_by("-updated_at")[:10])
        project_count = len(projects)
        project_lines = "\n\nProgetti visibili:\n" + (
            "\n".join(_project_line(project) for project in projects)
            if projects
            else "Nessun progetto visibile per l'utente corrente."
        )

    scope = "tutti i KICK-OFF/task autorizzati dal modulo" if task_access.has_task_permission(request, "tasks_admin") else "KICK-OFF/task visibili all'utente corrente"
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - KICK-OFF / TASKS\n"
            f"Ambito autorizzato: {scope}.\n"
            f"Filtri applicati: {', '.join(filters) if filters else 'nessuno'}.\n"
            f"Task trovati: {task_total}" + (f" (mostrati i primi {len(rows)})" if task_total > len(rows) else "") + ".\n"
            f"{task_direct}"
            "ISTRUZIONE RISPOSTA: se e' presente la RISPOSTA DIRETTA, parti da quella. "
            "Poi elenca tutti i task qui sotto uno per uno. "
            "Non sintetizzare, non raggruppare, non inventare. "
            "Riporta progetto, titolo, stato, assegnatario, scadenza e ritardo.\n"
            f"{task_lines}"
            f"{project_lines}"
        ),
        sources=("tool:tasks:riepilogo",),
        audit={
            "tool": "tasks_summary",
            "allowed": True,
            "scope": "admin" if task_access.has_task_permission(request, "tasks_admin") else "scoped",
            "filters": filters,
            "row_count": len(rows),
            "project_count": project_count,
        },
    )


def _assets_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "assets", _wants_asset_context(prompt)):
        return RuntimeContext()

    from assets.models import Asset, MaintenanceOccurrence, PeriodicVerification, WorkOrder
    from assets.registro_permessi import MODULO_ODL
    from assets.views import _is_assets_admin
    from core.acl import user_can_modulo_action

    is_admin = _is_assets_admin(request)
    has_list_access = is_admin or user_can_modulo_action(request, "assets", "assets_list")
    if not has_list_access:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ASSETS\n"
                "Esito autorizzazione: negato. L'utente corrente non ha accesso all'inventario Assets; "
                "non fornire asset, scadenze, manutenzioni o assegnazioni."
            ),
            sources=("tool:assets:accesso-negato",),
            audit={"tool": "assets_summary", "allowed": False, "reason": "missing_assets_list"},
        )

    text = _norm_text(prompt)
    today = timezone.localdate()
    horizon = today + timedelta(days=30)
    personal_scope = bool(re.search(r"\b(miei|mie|mio|personali|assegnati a me|assegnate a me)\b", text))
    filters: list[str] = []

    from assets.services.visibilita import filtra as filtra_visibili, filtra_per_asset

    # Ambito «Propri / team» del ruolo: l'assistente vede gli stessi asset dell'elenco.
    assets_qs = filtra_visibili(request, Asset.objects.select_related("asset_category"))
    if personal_scope:
        name, email, legacy_id = _legacy_identity(request)
        identity_q = Q()
        if legacy_id is not None:
            identity_q |= Q(assigned_legacy_user_id=legacy_id)
        if name:
            identity_q |= Q(assignment_to__iexact=name)
        if email:
            identity_q |= Q(assignment_to__iexact=email)
        if not identity_q:
            return RuntimeContext(
                text=(
                    "DATI LIVE PORTALE - ASSETS\n"
                    "Esito autorizzazione: negato. Non e' stato possibile identificare l'utente corrente "
                    "per filtrare gli asset personali; non fornire dati asset."
                ),
                sources=("tool:assets:accesso-negato",),
                audit={"tool": "assets_summary", "allowed": False, "reason": "missing_identity"},
            )
        assets_qs = assets_qs.filter(identity_q)
        filters.append("scope=personale")
    else:
        assets_qs = assets_qs.exclude(status=Asset.STATUS_RETIRED)
        filters.append("scope=modulo")

    if re.search(r"\b(riparazione|guast[ioe]|ferme?|fermi)\b", text):
        assets_qs = assets_qs.filter(status=Asset.STATUS_IN_REPAIR)
        filters.append("stato=in riparazione")
    elif re.search(r"\b(magazzino|stock)\b", text):
        assets_qs = assets_qs.filter(status=Asset.STATUS_IN_STOCK)
        filters.append("stato=in magazzino")
    elif re.search(r"\b(in uso|operativ[ioe])\b", text):
        assets_qs = assets_qs.filter(status=Asset.STATUS_IN_USE)
        filters.append("stato=in uso")

    # filtri post-ACL estratti dal prompt (applicati dopo il caricamento)
    _asset_reparto_filter = _extract_reparto_filter(prompt)
    _asset_responsabile_filter = _extract_assegnatario_filter(prompt)
    _asset_categoria_filter = ""
    _cat_m = re.search(r"(?:categoria|tipo)\s+([A-Za-zÀ-ÿ0-9 /\-]{2,30}?)(?:\s*[?.]|$)", _norm_text(prompt), re.IGNORECASE)
    if _cat_m:
        _asset_categoria_filter = _cat_m.group(1).strip()

    asset_ids_qs = assets_qs.values("id")
    _raw_asset_rows = list(assets_qs.order_by("status", "asset_tag", "name")[:60])

    _asset_extra_filters: list[str] = []
    if _asset_reparto_filter:
        rp_lower = _asset_reparto_filter.lower()
        _raw_asset_rows = [
            a for a in _raw_asset_rows
            if rp_lower in str(getattr(a, "assignment_reparto", "") or getattr(a, "reparto", "") or "").lower()
        ]
        _asset_extra_filters.append(f"reparto contiene '{_asset_reparto_filter}'")
    if _asset_responsabile_filter:
        rs_lower = _asset_responsabile_filter.lower()
        _raw_asset_rows = [
            a for a in _raw_asset_rows
            if rs_lower in str(getattr(a, "assignment_to", "") or "").lower()
        ]
        _asset_extra_filters.append(f"responsabile contiene '{_asset_responsabile_filter}'")
    if _asset_categoria_filter:
        ct_lower = _asset_categoria_filter.lower()
        _raw_asset_rows = [
            a for a in _raw_asset_rows
            if ct_lower in str(getattr(getattr(a, "asset_category", None), "label", "") or "").lower()
            or ct_lower in str(a.get_asset_type_display() if hasattr(a, "get_asset_type_display") else "").lower()
        ]
        _asset_extra_filters.append(f"categoria contiene '{_asset_categoria_filter}'")
    if _asset_extra_filters:
        filters.extend(_asset_extra_filters)
    asset_rows = _raw_asset_rows[:20]

    # Scadenze amministrative (registro separato dai piani), senza doppioni
    # (stessa fonte delle pagine manutenzione).
    from assets.services import deadline_feed

    _solo_scadute = bool(re.search(r"\b(scadut[aeio]|arretrat[aeio])\b", text))
    if _solo_scadute:
        deadline_rows = deadline_feed.administrative_dues(
            asset_filter={"id__in": asset_ids_qs}, due_to=today - timedelta(days=1), exclude_retired=False
        )
        filters.append("scadenze=scadute")
    else:
        deadline_rows = deadline_feed.administrative_dues(
            asset_filter={"id__in": asset_ids_qs}, due_to=horizon, exclude_retired=False
        )
        filters.append("scadenze<=30gg")
    deadline_rows = deadline_rows[:15]

    # Il lavoro di manutenzione sta nei piani (ordinaria), nelle verifiche degli impianti e nei
    # ticket (straordinaria). Gli ordini di lavoro sono dismessi: solo quelli rimasti aperti.
    from assets.services.lavori_ticket import ticket_straordinari

    conclusi = bool(re.search(r"\b(chius[ieoa]|completat[ieoa]|fatt[ieoa]|eseguit[ieoa]|conclus[ieoa])\b", text))
    repair_qs = ticket_straordinari(conclusi=conclusi, request=request).filter(
        asset_id__in=asset_ids_qs).select_related("asset", "delegato_fornitore")
    workorder_rows = []
    if conclusi:
        filters.append("manutenzioni=concluse")
        fatte = MaintenanceOccurrence.objects.filter(
            status=MaintenanceOccurrence.STATUS_DONE, asset_id__in=asset_ids_qs).select_related("asset", "plan")
        maintenance_total = fatte.count()
        maintenance_text = [_maintenance_done_line(o) for o in fatte.order_by("-completed_on", "-id")[:15]]
        repair_qs = repair_qs.order_by("-closed_at", "-pk")
    else:
        kinds = {deadline_feed.KIND_ORDINARY}
        if deadline_feed.KIND_CHECK in deadline_feed.allowed_kinds(request):
            kinds.add(deadline_feed.KIND_CHECK)
        filters.append("manutenzioni=aperte" + ("" if _solo_scadute else "<=30gg"))
        visibili = set(asset_ids_qs.values_list("id", flat=True))
        righe = [
            r for r in deadline_feed.collect(
                start=None, end=today - timedelta(days=1) if _solo_scadute else horizon,
                filters=deadline_feed.FeedFilters(kinds=frozenset(kinds)), today=today)
            # Le verifiche senza asset (impianti generali) non sono «mie»: solo nell'ambito del modulo.
            if (r.asset_id in visibili if r.asset_id else not personal_scope)
        ]
        maintenance_total = len(righe)
        maintenance_text = [_maintenance_line(r, today) for r in righe[:15]]
        repair_qs = repair_qs.order_by("created_at", "pk")
        workorder_rows = list(
            filtra_per_asset(request, WorkOrder.objects.filter(status=WorkOrder.STATUS_OPEN), MODULO_ODL)
            .filter(asset_id__in=asset_ids_qs).select_related("asset", "supplier").order_by("opened_at", "id")[:15])
    repair_total = repair_qs.count()
    repair_rows = list(repair_qs[:15])

    verification_qs = (
        PeriodicVerification.objects.filter(
            is_active=True, is_legacy=False, next_verification_date__lte=horizon, assets__id__in=asset_ids_qs)
        .prefetch_related("assets")
        .distinct()
    )
    verification_rows = list(verification_qs.order_by("next_verification_date", "name")[:10])

    asset_lines = "\n".join(_asset_line(asset) for asset in asset_rows) if asset_rows else "Nessun asset trovato per i filtri richiesti."
    deadline_lines = (
        "\n".join(_deadline_line(deadline, today) for deadline in deadline_rows)
        if deadline_rows
        else "Nessuna scadenza asset trovata nel periodo richiesto."
    )
    maintenance_lines = "\n".join(maintenance_text) or "Nessuna manutenzione trovata per i filtri richiesti."
    repair_lines = "\n".join(_repair_ticket_line(t) for t in repair_rows) or "Nessun ticket di manutenzione trovato."
    # Vecchi ordini di lavoro: compaiono solo se ne resta qualcuno aperto.
    workorder_block = (
        f"Vecchi ordini di lavoro ancora aperti: {len(workorder_rows)}.\n"
        + "\n".join(_workorder_line(workorder) for workorder in workorder_rows) + "\n\n"
        if workorder_rows else ""
    )
    verification_lines = (
        "\n".join(_verification_line(verification) for verification in verification_rows)
        if verification_rows
        else "Nessuna verifica periodica trovata nei prossimi 30 giorni."
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ASSETS\n"
            f"Ambito autorizzato: {'asset assegnati all utente corrente' if personal_scope else 'inventario visibile dal modulo'}.\n"
            f"Filtri applicati: {', '.join(filters)}.\n"
            f"Asset trovati: {len(asset_rows)}.\n"
            "ISTRUZIONE RISPOSTA: elenca tutti gli asset, scadenze, manutenzioni, ticket e verifiche qui sotto uno per uno. "
            "Se le righe mostrate sono meno del totale, dillo. "
            "Non sintetizzare, non raggruppare, non inventare. "
            "Riporta codice, nome, categoria, stato, responsabile, reparto e collocazione.\n"
            f"{asset_lines}\n\n"
            f"Scadenze trovate: {len(deadline_rows)}.\n{deadline_lines}\n\n"
            f"Manutenzioni ordinarie e verifiche impianti: {maintenance_total} (mostrate {len(maintenance_text)}).\n"
            f"{maintenance_lines}\n\n"
            f"Manutenzioni straordinarie (ticket): {repair_total} (mostrate {len(repair_rows)}).\n{repair_lines}\n\n"
            f"{workorder_block}"
            f"Verifiche trovate: {len(verification_rows)}.\n{verification_lines}"
        ),
        sources=("tool:assets:riepilogo",),
        audit={
            "tool": "assets_summary",
            "allowed": True,
            "scope": "personal" if personal_scope else "module",
            "filters": filters,
            "asset_count": len(asset_rows),
            "deadline_count": len(deadline_rows),
            "maintenance_count": maintenance_total,
            "repair_ticket_count": repair_total,
            "workorder_count": len(workorder_rows),
            "verification_count": len(verification_rows),
        },
    )


def _carichi_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "carichi", _wants_carico_context(prompt)):
        return RuntimeContext()

    # Stesso confine della pagina: il permesso di consultazione del piano carichi
    # (binding canonico del modulo). Prima bastava essere autenticati e chiunque
    # otteneva carichi e saturazione dal chatbot senza poter aprire il modulo.
    from core.acl_v2 import request_has_permission_code

    anonimo = not getattr(request.user, "is_authenticated", False)
    if anonimo or not request_has_permission_code(request, "gestione_carichi_macchina.piano.view"):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - CARICHI MACCHINA\n"
                "Esito autorizzazione: negato. L'utente corrente non ha accesso al modulo Carichi macchina; "
                "non fornire dati su carichi o saturazione delle macchine."
            ),
            sources=("tool:carichi:accesso-negato",),
            audit={
                "tool": "carichi_macchina",
                "allowed": False,
                "reason": "anonymous" if anonimo else "missing_piano_view",
            },
        )

    from gestione_carichi_macchina.models import Macchina, MacchinaAlias, Pianificazione
    from gestione_carichi_macchina.saturazione import calcola_saturazione
    from gestione_carichi_macchina.views import _giorni_lavorativi, _lunedi

    oggi = timezone.localdate()
    giorni = _giorni_lavorativi(_lunedi(oggi), 5)  # settimana lavorativa corrente (lun-ven)
    start, fine = giorni[0], giorni[-1]

    macchine = list(
        Macchina.objects.filter(attivo=True)
        .select_related("asset")
        .order_by("categoria", "ordine_sezione", "id")
    )
    if not macchine:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - CARICHI MACCHINA\n"
                f"Settimana lavorativa: {start.strftime('%d-%m-%Y')} - {fine.strftime('%d-%m-%Y')} (lun-ven).\n"
                "Nessuna macchina attiva configurata nel modulo carichi."
            ),
            sources=("tool:carichi:riepilogo",),
            audit={"tool": "carichi_macchina", "allowed": True, "scope": "settimana_corrente",
                   "filtro": "nessuna_macchina", "row_count": 0},
        )

    pians = list(
        Pianificazione.objects.filter(data__range=(start, fine), macchina__in=macchine)
    )
    n_job: dict[int, int] = {}
    for p in pians:
        n_job[p.macchina_id] = n_job.get(p.macchina_id, 0) + 1

    sat = calcola_saturazione(macchine, pians, giorni)
    per_macchina = sat["per_macchina"]

    cat_label = dict(Macchina.CATEGORIA_CHOICES)
    text = _norm_text(prompt)

    def _perc(m) -> float:
        return per_macchina.get(m.id, {}).get("perc", 0.0)

    def _sat_label(perc: float) -> str:
        if perc >= 100:
            return "SOVRACCARICA"
        if perc >= 85:
            return "quasi piena"
        if perc < 1:
            return "libera"
        if perc < 40:
            return "scarica"
        return "ok"

    # Filtro opzionale per reparto/categoria (la sigla piu' specifica vince).
    cat_filter = ""
    _cat_aliases = [
        ("torni fresa", Macchina.CAT_TORNI_FRESA), ("torni-fresa", Macchina.CAT_TORNI_FRESA),
        ("tornio fresa", Macchina.CAT_TORNI_FRESA), ("alesatric", Macchina.CAT_ALESATRICI),
        ("5 assi", Macchina.CAT_5AXIS), ("cinque assi", Macchina.CAT_5AXIS),
        ("4 assi", Macchina.CAT_4AXIS), ("quattro assi", Macchina.CAT_4AXIS),
        ("torni", Macchina.CAT_TORNI), ("tornio", Macchina.CAT_TORNI),
    ]
    for alias, cat in _cat_aliases:
        if alias in text:
            cat_filter = cat
            break

    # Intento: macchine con piu' capacita' LIBERA vs colli di bottiglia (piu' sature).
    vuole_libere = bool(re.search(
        r"\b(liber[ae]|disponibil[ei]|scarich[ae]|scarica|meno carich[ae]|"
        r"meno satur\w*|capacita libera|piu capacita|dove (posso|metto|c'?e spazio))\b", text))
    vuole_sovraccarico = bool(re.search(
        r"\b(sovraccaric\w*|piu carich[ae]|piu satur\w*|pien[ae]|colli di bottiglia|critich[ae])\b", text))

    # Filtro per macchina citata: codice asset (codice) o codice-officina (alias).
    cited_ids: set[int] = set()
    for m in macchine:
        code = (m.codice or "").strip().lower()
        if code and re.search(r"\b" + re.escape(code) + r"\b", text):
            cited_ids.add(m.id)
    for foglio, mid in MacchinaAlias.objects.values_list("codice_foglio", "macchina_id"):
        f = (foglio or "").strip().lower()
        if f and re.search(r"\b" + re.escape(f) + r"\b", text):
            cited_ids.add(mid)

    base = [m for m in macchine if not cat_filter or m.categoria == cat_filter]
    filtro_parts: list[str] = []
    if cat_filter:
        filtro_parts.append(f"reparto={cat_filter}")

    if cited_ids:
        sel = [m for m in base if m.id in cited_ids]
        scope_label = "macchine citate nella domanda"
        filtro_parts.insert(0, "codice")
    elif vuole_libere and not vuole_sovraccarico:
        sel = sorted(base, key=_perc)[:8]  # meno sature prima = piu' capacita' libera
        scope_label = "8 macchine con piu' capacita' libera"
        filtro_parts.insert(0, "libere")
    else:
        sel = sorted(base, key=_perc, reverse=True)[:8]
        scope_label = "8 macchine piu' sature"
        filtro_parts.insert(0, "sovraccarico" if vuole_sovraccarico else "top8")
    filtro = "+".join(filtro_parts)

    # Sintesi sull'intero parco (o sul reparto filtrato), per dare subito il quadro.
    n_sovra = sum(1 for m in base if _perc(m) >= 100)
    n_alta = sum(1 for m in base if 85 <= _perc(m) < 100)
    n_scarica = sum(1 for m in base if _perc(m) < 40)

    def _riga(m) -> str:
        s = per_macchina.get(m.id, {"carico": 0.0, "capacita": 0.0, "perc": 0.0})
        codice = m.codice or f"#{m.id}"
        ore_libere = round(s["capacita"] - s["carico"], 1)
        return (
            f"- {codice} [{cat_label.get(m.categoria, m.categoria)}]: "
            f"saturazione {s['perc']}% [{_sat_label(s['perc'])}] "
            f"(carico {s['carico']}h / capacita {s['capacita']}h, {ore_libere}h libere), "
            f"{n_job.get(m.id, 0)} lavori pianificati"
        )

    righe = "\n".join(_riga(m) for m in sel) if sel else "Nessuna macchina corrispondente ai filtri."
    rep_lines = "\n".join(
        f"- {cat_label.get(cat, cat)}: {v['perc']}% (carico {v['carico']}h / capacita {v['capacita']}h)"
        for cat, v in sat["per_reparto"].items()
    ) or "Nessun reparto."
    tot = sat["totale"]
    ambito_parco = f" nel reparto {cat_label.get(cat_filter, cat_filter)}" if cat_filter else ""

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - CARICHI MACCHINA\n"
            f"Settimana lavorativa: {start.strftime('%d-%m-%Y')} - {fine.strftime('%d-%m-%Y')} (lun-ven).\n"
            f"Sintesi{ambito_parco}: {n_sovra} sovraccariche (>=100%), {n_alta} quasi piene (85-99%), "
            f"{n_scarica} scariche (<40%) su {len(base)} macchine attive.\n"
            f"Ambito elenco: {scope_label}. Macchine mostrate: {len(sel)}.\n"
            "ISTRUZIONE RISPOSTA: riporta per ciascuna macchina la % di saturazione, lo stato tra parentesi quadre, "
            "il carico/capacita in ore (con le ore ancora libere) e il numero di lavori pianificati; quando utile "
            "evidenzia le macchine sovraccariche o quelle con piu' capacita' libera. Non citare commesse, clienti o "
            "dettagli dei pezzi (non disponibili in questa vista). Non inventare dati.\n"
            f"{righe}\n\n"
            f"Totale officina: {tot['perc']}% (carico {tot['carico']}h / capacita {tot['capacita']}h).\n"
            f"Saturazione per reparto:\n{rep_lines}"
        ),
        sources=("tool:carichi:riepilogo",),
        audit={
            "tool": "carichi_macchina",
            "allowed": True,
            "scope": "settimana_corrente",
            "filtro": filtro,
            "row_count": len(sel),
        },
    )


_CONTATORI_PERM_VIEW = "contatori.dashboard.view"


def _can_use_contatori_runtime(request) -> tuple[bool, str]:
    """Gate ACL del tool Contatori MFC: permesso canonico ``contatori.dashboard.view``,
    con bypass SOLO per superuser e admin legacy.

    Il modulo contatori nasce gia' canonico (ACL v2, binding sulla dashboard), quindi
    si valuta direttamente il permission code con evaluate_permission_code_access,
    rispecchiando il confine reale applicato dall'ACLMiddleware sulle sue viste.
    """
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    decision = evaluate_permission_code_access(
        permission_code=_CONTATORI_PERM_VIEW,
        legacy_user=legacy_user,
        django_user=user,
        allow_superuser=True,
        allow_legacy_admin=True,
    )
    if bool(decision.get("allowed")):
        return True, "contatori_view"
    return False, "missing_contatori_view"


def _contatori_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "contatori", _wants_contatori_context(prompt)):
        return RuntimeContext()

    allowed, reason = _can_use_contatori_runtime(request)
    if not allowed:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - CONTATORI MFC\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autorizzato a "
                "vedere i contatori multifunzione; non fornire dati su consumi, copie o reparti."
            ),
            sources=("tool:contatori:accesso-negato",),
            audit={"tool": "contatori_summary", "allowed": False, "reason": reason},
        )

    from contatori import services as contatori_services

    consumo, anomalie_delta = contatori_services.consumo_per_trimestre()
    classifica = contatori_services.classifica_reparti()
    rip = contatori_services.ripartizione()
    ultime = contatori_services.ultime_rilevazioni()

    if not consumo and not classifica and not ultime:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - CONTATORI MFC\n"
                "Nessuna lettura contatori registrata: non ci sono ancora dati di consumo."
            ),
            sources=("tool:contatori:riepilogo",),
            audit={"tool": "contatori_summary", "allowed": True, "scope": "flotta",
                   "filtro": "nessun_dato", "row_count": 0},
        )

    # Stato rilevazioni: solo conteggi aggregati, mai il dettaglio nominativo.
    n_agg = sum(1 for v in ultime.values() if v["stato"] == "aggiornata")
    n_stale = sum(1 for v in ultime.values() if v["stato"] == "da_aggiornare")
    n_mai = sum(1 for v in ultime.values() if v["stato"] == "mai")

    # Ripartizione ultimo trimestre: le chiavi *_pct esistono solo quando c'e' un dato.
    if rip.get("trimestre"):
        rip_line = (
            f"Ripartizione ultimo trimestre ({rip['trimestre']}, {rip['totale']} copie cumulate): "
            f"BN {rip['bn_pct']}% / Colore {rip['col_pct']}%, A4 {rip['a4_pct']}% / A3 {rip['a3_pct']}%."
        )
    else:
        rip_line = "Ripartizione: non disponibile (serve almeno un trimestre con letture)."

    # Consumo per trimestre = copie effettivamente prodotte (delta tra letture consecutive).
    consumo_lines = "\n".join(
        f"- {r['trimestre']}: {r['totale']} copie (BN {r['bn']} / Colore {r['col']})"
        for r in consumo[-6:]
    ) or "Nessun consumo calcolabile (serve almeno un secondo trimestre di letture)."

    # Classifica reparti per volume complessivo (aggregato, macchina = reparto/matricola).
    classifica_lines = "\n".join(
        f"- {r['reparto']} [{r['matricola']}]: {r['totale']} copie "
        f"(BN {r['bn']} / Colore {r['col']}, quota colore {r['quota_col']}%)"
        for r in classifica[:10]
    ) or "Nessun reparto con consumo."

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - CONTATORI MFC\n"
            f"Flotta: {len(ultime)} multifunzione attive "
            f"(letture: {n_agg} aggiornate, {n_stale} da aggiornare, {n_mai} mai rilevate).\n"
            f"{rip_line}\n"
            "ISTRUZIONE RISPOSTA: usa SOLO questi aggregati (consumo per trimestre, classifica "
            "reparti, ripartizione, stato letture). Le macchine sono identificate da reparto e "
            "matricola: non sono dati personali. Non inventare numeri non presenti.\n"
            f"Consumo copie per trimestre (ultimi disponibili):\n{consumo_lines}\n\n"
            f"Classifica reparti per volume (top 10):\n{classifica_lines}\n\n"
            f"Anomalie di monotonia rilevate nei delta (cali azzerati): {anomalie_delta}."
        ),
        sources=("tool:contatori:riepilogo",),
        audit={
            "tool": "contatori_summary",
            "allowed": True,
            "scope": "flotta",
            "filtro": "aggregato",
            "row_count": len(classifica),
        },
    )


_SOC_PERM_VIEW = "security.dashboard.view"


def _can_use_soc_runtime(request) -> tuple[bool, str]:
    """Gate ACL del tool Security Center: permesso canonico ``security.dashboard.view``,
    con bypass SOLO per superuser e admin legacy (stesso confine delle viste /soc/)."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    decision = evaluate_permission_code_access(
        permission_code=_SOC_PERM_VIEW,
        legacy_user=legacy_user,
        django_user=user,
        allow_superuser=True,
        allow_legacy_admin=True,
    )
    if bool(decision.get("allowed")):
        return True, "security_view"
    return False, "missing_security_view"


def _soc_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "soc", _wants_soc_context(prompt)):
        return RuntimeContext()

    allowed, reason = _can_use_soc_runtime(request)
    if not allowed:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SECURITY CENTER (SOC IT - CN)\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autorizzato a vedere il "
                "Security Center; non fornire dati su alert, vulnerabilita o ticket di sicurezza IT."
            ),
            sources=("tool:soc:accesso-negato",),
            audit={"tool": "soc_summary", "allowed": False, "reason": reason},
        )

    from django.utils import timezone as _tz
    from security.models import (
        SecurityAlert,
        SecurityRemediationTicket,
        SecurityReport,
        SecurityVulnerabilityFinding,
        Severity,
        Status,
    )
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

    today = _tz.localdate()
    open_alerts = SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES)
    open_count = open_alerts.count()
    crit_count = open_alerts.filter(severity=Severity.CRITICAL).count()
    high_count = open_alerts.filter(severity=Severity.HIGH).count()
    open_tickets = SecurityRemediationTicket.objects.filter(
        status__in=[Status.NEW, Status.OPEN, Status.IN_PROGRESS]
    ).count()
    crit_cves = SecurityVulnerabilityFinding.objects.filter(severity=Severity.CRITICAL).count()
    reports_today = SecurityReport.objects.filter(created_at__date=today).count()

    if open_count == 0 and open_tickets == 0 and crit_cves == 0 and reports_today == 0:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SECURITY CENTER (SOC IT - CN)\n"
                "Nessun alert aperto, ticket di remediation o CVE critica al momento, e nessun "
                "report di sicurezza ingerito oggi."
            ),
            sources=("tool:soc:riepilogo",),
            audit={"tool": "soc_summary", "allowed": True, "scope": "globale",
                   "filtro": "nessun_dato", "row_count": 0},
        )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - SECURITY CENTER (SOC IT - CN)\n"
            f"Alert di sicurezza aperti: {open_count} (di cui {crit_count} critici, {high_count} alti).\n"
            f"Ticket di remediation aperti: {open_tickets}.\n"
            f"CVE/vulnerabilita critiche aperte: {crit_cves}.\n"
            f"Report di sicurezza ingeriti oggi: {reports_today}.\n"
            f"{_soc_persone_conteggi()}"
            "ISTRUZIONE RISPOSTA: usa SOLO questi CONTEGGI aggregati. NON disponi di titoli di "
            "alert, hostname, IP o nomi di asset (non esposti per privacy): se richiesti, indirizza "
            "al Security Center (/soc/). Non inventare numeri non presenti."
        ),
        sources=("tool:soc:riepilogo",),
        audit={"tool": "soc_summary", "allowed": True, "scope": "globale",
               "filtro": "aggregato", "open_alerts": open_count, "critical": crit_count},
    )


def _soc_persone_conteggi() -> str:
    """Conteggi aggregati di SOC › Persone (account e gruppi Microsoft 365): mai nomi o indirizzi."""
    try:
        from security.models import GruppoM365, UtenteM365
        from security.services import persone

        utenti = list(UtenteM365.objects.filter(presente=True))
        if not utenti:
            return ""
        gruppi = list(GruppoM365.objects.filter(presente=True))
        return (
            f"Account Microsoft 365: {len(utenti)} ({sum(1 for u in utenti if u.abilitato)} abilitati); "
            f"ex dipendenti con account attivo: {sum(1 for u in utenti if persone.cessato_attivo(u))}; "
            f"senza MFA: {sum(1 for u in utenti if persone.senza_mfa(u))}; "
            f"amministratori: {sum(1 for u in utenti if u.amministratore)}; "
            f"inattivi da {persone.INATTIVO_GIORNI} giorni: {sum(1 for u in utenti if persone.inattivo(u))}; "
            f"esterni: {sum(1 for u in utenti if u.ospite)}.\n"
            f"Gruppi mail/Microsoft 365: {len(gruppi)}; con esterni: {sum(1 for g in gruppi if g.esterni_n)}; "
            f"senza proprietario: {sum(1 for g in gruppi if not g.proprietari and not g.da_ad and g.tipo != g.TIPO_SICUREZZA)}. "
            "Dettaglio per persona in SOC > Persone (/soc/persone/).\n"
        )
    except Exception:  # noqa: BLE001 - tabella non migrata o SOC non installato
        return ""


_SUGGESTION_PERM_VIEW = "suggestion_corner.segnalazione.view"


def _can_use_suggestion_runtime(request) -> tuple[bool, str]:
    """Gate ACL del tool Suggestion Corner: permesso canonico
    ``suggestion_corner.segnalazione.view``, bypass solo superuser/admin legacy.
    Lo *scope dei dati* e' poi ristretto da ``visible_segnalazioni`` (team vs proprie).
    """
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    decision = evaluate_permission_code_access(
        permission_code=_SUGGESTION_PERM_VIEW,
        legacy_user=legacy_user,
        django_user=user,
        allow_superuser=True,
        allow_legacy_admin=True,
    )
    if bool(decision.get("allowed")):
        return True, "suggestion_view"
    return False, "missing_suggestion_view"


# Mappa stato PDCA -> macro-fase per il riepilogo aggregato.
_SUGGESTION_PHASE_BUCKETS = (
    ("Da classificare", ("INSERITA", "DA_CLASSIFICARE")),
    ("Classificate", ("CLASSIFICATA",)),
    ("Plan", ("PLAN_DEFINITO",)),
    ("Do", ("DO_IN_CORSO", "DO_COMPLETATO")),
    ("Check", ("CHECK_IN_CORSO", "CHECK_COMPLETATO")),
    ("Act", ("ACT_INSERITO",)),
    ("Chiuse", ("CHIUSA",)),
)


def _suggestion_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "suggestioni", _wants_suggestion_context(prompt)):
        return RuntimeContext()

    allowed, reason = _can_use_suggestion_runtime(request)
    if not allowed:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SUGGESTION CORNER (SMS)\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autorizzato al modulo "
                "Suggestion Corner; non fornire dati su segnalazioni, stato PDCA o reparti."
            ),
            sources=("tool:suggestioni:accesso-negato",),
            audit={"tool": "suggestion_summary", "allowed": False, "reason": reason},
        )

    from django.db.models import Count

    from suggestion_corner.models import SuggestionCorner
    from suggestion_corner.permissions import is_sms_team, visible_segnalazioni

    qs = visible_segnalazioni(request.user)

    # Filtro opzionale per reparto citato (provenienza O destinazione).
    reparto_filter = _extract_reparto_filter(prompt)
    filtro_label = "nessuno"
    if reparto_filter:
        qs = qs.filter(
            Q(reparto_destinazione__nome__icontains=reparto_filter)
            | Q(reparto_provenienza__nome__icontains=reparto_filter)
            | Q(area_destinazione__nome__icontains=reparto_filter)
            | Q(area_provenienza__nome__icontains=reparto_filter)
        )
        filtro_label = f"reparto/area contiene '{reparto_filter}'"

    today = timezone.localdate()
    total = qs.count()
    if not total:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SUGGESTION CORNER (SMS)\n"
                f"Filtro: {filtro_label}. Nessuna segnalazione nell'ambito visibile."
            ),
            sources=("tool:suggestioni:riepilogo",),
            audit={"tool": "suggestion_summary", "allowed": True,
                   "scope": "team" if is_sms_team(request.user) else "personale",
                   "filtro": filtro_label, "row_count": 0},
        )

    # Conteggi per stato PDCA (aggregati, nessun dato personale ne' testo segnalazione).
    stato_counts = {row["stato"]: row["n"] for row in qs.values("stato").annotate(n=Count("id"))}
    phase_lines = []
    for label, stati in _SUGGESTION_PHASE_BUCKETS:
        n = sum(stato_counts.get(s, 0) for s in stati)
        if n:
            phase_lines.append(f"- {label}: {n}")
    phase_block = "\n".join(phase_lines) or "- (nessuna fase valorizzata)"

    # Classificazione SMS.
    sms_counts = {row["stato_sms"]: row["n"] for row in qs.values("stato_sms").annotate(n=Count("id"))}
    sms_labels = dict(SuggestionCorner.StatoSMS.choices)
    sms_block = "\n".join(
        f"- {sms_labels.get(k, k)}: {v}" for k, v in sms_counts.items()
    ) or "- (nessuna)"

    # Scaduti (aggregati).
    do_scaduti = qs.filter(data_limite_esecuzione__lt=today, do_eseguito=False).count()
    check_scaduti = qs.filter(data_limite_controllo__lt=today, check_eseguito=False).count()

    # Distribuzione per reparto di destinazione (top, solo nomi reparto = organizzativo).
    rep_rows = (
        qs.values("reparto_destinazione__nome")
        .annotate(n=Count("id"))
        .order_by("-n")[:8]
    )
    rep_block = "\n".join(
        f"- {r['reparto_destinazione__nome'] or '(non assegnato)'}: {r['n']}" for r in rep_rows
    ) or "- (nessuna destinazione)"

    aperte = total - stato_counts.get("CHIUSA", 0)

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - SUGGESTION CORNER (SMS)\n"
            f"Filtro: {filtro_label}. Segnalazioni visibili: {total} (di cui {aperte} non chiuse).\n"
            "ISTRUZIONE RISPOSTA: usa SOLO questi aggregati. NON citare nomi di persone "
            "(segnalatore, incaricato, controllore), NON riportare il testo delle segnalazioni "
            "ne' dati cliente: sono esclusi apposta (privacy/anonimato). Non inventare numeri.\n"
            f"Stato PDCA:\n{phase_block}\n\n"
            f"Classificazione SMS:\n{sms_block}\n\n"
            f"In ritardo: DO scaduti {do_scaduti}, CHECK scaduti {check_scaduti}.\n\n"
            f"Distribuzione per reparto di destinazione (top 8):\n{rep_block}"
        ),
        sources=("tool:suggestioni:riepilogo",),
        audit={
            "tool": "suggestion_summary",
            "allowed": True,
            "scope": "team" if is_sms_team(request.user) else "personale",
            "filtro": filtro_label,
            "row_count": total,
        },
    )


_SCHEDE_PERM_VIEW = "schede_sicurezza.prodotto.view"


def _can_use_schede_sicurezza_runtime(request) -> tuple[bool, str]:
    """Gate ACL del tool Schede di Sicurezza: permesso canonico
    ``schede_sicurezza.prodotto.view``, bypass solo superuser/admin legacy."""
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    decision = evaluate_permission_code_access(
        permission_code=_SCHEDE_PERM_VIEW,
        legacy_user=legacy_user,
        django_user=user,
        allow_superuser=True,
        allow_legacy_admin=True,
    )
    if bool(decision.get("allowed")):
        return True, "schede_view"
    return False, "missing_schede_view"


def _schede_sicurezza_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "schede_sicurezza", _wants_schede_sicurezza_context(prompt)):
        return RuntimeContext()

    allowed, reason = _can_use_schede_sicurezza_runtime(request)
    if not allowed:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SCHEDE DI SICUREZZA\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autorizzato al modulo "
                "Schede di Sicurezza; non fornire dati su schede, prodotti chimici o prese visione."
            ),
            sources=("tool:schede_sicurezza:accesso-negato",),
            audit={"tool": "schede_sicurezza_summary", "allowed": False, "reason": reason},
        )

    from django.db.models import Count

    from schede_sicurezza.models import SchedaSicurezza

    text = _norm_text(prompt)

    base_qs = (
        SchedaSicurezza.objects.filter(is_corrente=True)
        .select_related("prodotto")
        .prefetch_related("prodotto__mansioni")
        .annotate(n_visioni=Count("prese_visione"))
    )
    tot_correnti = base_qs.count()
    if not tot_correnti:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SCHEDE DI SICUREZZA\n"
                "Nessuna scheda di sicurezza corrente registrata."
            ),
            sources=("tool:schede_sicurezza:riepilogo",),
            audit={"tool": "schede_sicurezza_summary", "allowed": True, "scope": "modulo",
                   "filtro": "nessun_dato", "row_count": 0},
        )

    n_scadute = base_qs.filter(SchedaSicurezza.q_da_rivedere()).count()
    n_senza_visioni = base_qs.filter(n_visioni=0).count()

    schede = list(base_qs.order_by("prodotto__nome"))
    filtro_parts: list[str] = []

    # Filtro per prodotto citato nel prompt (nome prodotto contenuto nella domanda).
    cited = [
        s for s in schede
        if len(_norm_text(s.prodotto.nome)) >= 3 and _norm_text(s.prodotto.nome) in text
    ]
    if cited:
        schede = cited
        filtro_parts.append("prodotto citato")

    # Filtro "solo scadute / da rivedere".
    if re.search(r"\b(scadut\w*|da rivedere|da aggiornare|vecchi\w*)\b", text):
        schede = [s for s in schede if s.scaduta]
        filtro_parts.append("solo scadute")

    schede = schede[:20]
    filtro = "+".join(filtro_parts) or "tutte"

    def _riga(s) -> str:
        mansioni = s.prodotto.mansioni_label()
        ver = (s.versione or "?").strip()
        is_scaduta = s.scaduta
        scad = "SCADUTA (>36 mesi)" if is_scaduta else "valida"
        clp = (s.classificazione_clp or "").strip()[:120]
        dpi = (s.dpi_testo or "").strip()[:160]
        extra = ""
        if clp:
            extra += f"; CLP: {clp}"
        if dpi:
            extra += f"; DPI: {dpi}"
        return f"- {s.prodotto.nome} [{mansioni}]: v.{ver}, {scad}, {s.n_visioni} prese visione{extra}"

    righe = "\n".join(_riga(s) for s in schede) if schede else "Nessuna scheda corrispondente ai filtri."

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - SCHEDE DI SICUREZZA\n"
            f"Schede correnti: {tot_correnti} (di cui {n_scadute} scadute >36 mesi, "
            f"{n_senza_visioni} senza alcuna presa visione).\n"
            f"Filtro: {filtro}. Schede mostrate: {len(schede)}.\n"
            "ISTRUZIONE RISPOSTA: usa SOLO questi dati (prodotto, mansioni di rischio, versione, scadenza, "
            "classificazione CLP, DPI, NUMERO di prese visione). Le prese visione sono un CONTEGGIO: "
            "NON esistono qui i nomi degli operatori, non inventarli e non dedurli. Non inventare dati.\n"
            f"{righe}"
        ),
        sources=("tool:schede_sicurezza:riepilogo",),
        audit={
            "tool": "schede_sicurezza_summary",
            "allowed": True,
            "scope": "modulo",
            "filtro": filtro,
            "row_count": len(schede),
        },
    )


def _dpi_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "dpi", _wants_dpi_context(prompt)):
        return RuntimeContext()

    from dpi.models import RichiestaDPI, StatoRichiesta
    from dpi.views import _is_gestore

    if not getattr(request.user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - DPI\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; non fornire dati DPI."
            ),
            sources=("tool:dpi:accesso-negato",),
            audit={"tool": "dpi_summary", "allowed": False, "reason": "anonymous"},
        )

    text = _norm_text(prompt)
    manager_scope = _is_gestore(request) and not re.search(r"\b(miei|mie|mio|personali)\b", text)
    filters: list[str] = []
    qs = RichiestaDPI.objects.select_related(
        "categoria",
        "tipo_dpi",
        "modello_dpi",
        "taglia_dpi",
        "consegna",
    )
    if manager_scope:
        scope = "gestione"
        scope_label = "richieste e consegne DPI visibili al gestore"
    else:
        qs = qs.filter(created_by=request.user)
        scope = "personale"
        scope_label = "richieste e consegne DPI dell'utente corrente"

    today = timezone.localdate()
    if re.search(r"\b(scadut[ioe]|scadenz[ae])\b", text):
        qs = qs.filter(stato=StatoRichiesta.CONSEGNATA, consegna__data_scadenza_stimata__lte=today + timedelta(days=30))
        filters.append("consegne scadute/in scadenza<=30gg")
    elif re.search(r"\b(consegnat[aeio]|consegne)\b", text):
        qs = qs.filter(stato=StatoRichiesta.CONSEGNATA)
        filters.append("stato=consegnata")
    elif re.search(r"\b(approvat[aeio])\b", text):
        qs = qs.filter(stato=StatoRichiesta.APPROVATA)
        filters.append("stato=approvata")
    elif re.search(r"\b(rifiutat[aeio])\b", text):
        qs = qs.filter(stato=StatoRichiesta.RIFIUTATA)
        filters.append("stato=rifiutata")
    elif re.search(r"\b(apert[aeio]|pendenti|inviat[aeio])\b", text):
        qs = qs.filter(stato__in=(StatoRichiesta.INVIATA, StatoRichiesta.APPROVATA))
        filters.append("stato=aperta")
    else:
        filters.append("stato=tutti")

    dpi_period = _aware_period(prompt)
    dpi_period_label = ""
    if dpi_period:
        dpi_period_label, dpi_start, dpi_end = dpi_period
        qs = qs.filter(created_at__gte=dpi_start, created_at__lt=dpi_end)
        filters.append(f"richieste in {dpi_period_label}")

    rows = list(qs.order_by("-created_at")[:_COUNT_MAX_ROWS])

    # filtri post-ACL estratti dal prompt
    dpi_name_filter = _extract_name_filter(prompt)
    dpi_reparto_filter = _extract_reparto_filter(prompt)
    dpi_extra_filters: list[str] = []
    if dpi_name_filter:
        nm_lower = dpi_name_filter.lower()
        rows = [r for r in rows if nm_lower in str(getattr(r, "richiedente_nome", "") or "").lower()]
        dpi_extra_filters.append(f"dipendente contiene '{dpi_name_filter}'")
    if dpi_reparto_filter:
        rp_lower = dpi_reparto_filter.lower()
        rows = [
            r for r in rows
            if rp_lower in str(getattr(r, "richiedente_nome", "") or "").lower()
            or rp_lower in str(getattr(r, "reparto", "") or "").lower()
        ]
        dpi_extra_filters.append(f"reparto contiene '{dpi_reparto_filter}'")
    filters.extend(dpi_extra_filters)
    dpi_total = len(rows)
    rows = rows[:30]
    dpi_direct = _direct_count_line(
        text, total=dpi_total, capped=dpi_total >= _COUNT_MAX_ROWS,
        soggetto="Hai fatto" if scope == "personale" else "Risultano", oggetto="richieste DPI",
        period_label=dpi_period_label, filters=filters,
    )

    lines = (
        "\n".join(_dpi_line(row, include_requester=manager_scope) for row in rows)
        if rows
        else "Nessuna richiesta DPI trovata per i filtri richiesti."
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - DPI\n"
            f"Ambito autorizzato: {scope_label}.\n"
            f"Filtri applicati: {', '.join(filters)}.\n"
            f"Richieste DPI trovate: {dpi_total}" + (f" (mostrate le {len(rows)} piu' recenti)" if dpi_total > len(rows) else "") + ".\n"
            f"{dpi_direct}"
            "ISTRUZIONE RISPOSTA: se e' presente la RISPOSTA DIRETTA, parti da quella. "
            "Poi elenca tutte le richieste DPI qui sotto una per una. "
            "Non sintetizzare, non raggruppare, non inventare. "
            "Riporta numero, tipo DPI, quantita, stato, consegna e scadenza.\n"
            f"{lines}"
        ),
        sources=("tool:dpi:riepilogo",),
        audit={
            "tool": "dpi_summary",
            "allowed": True,
            "scope": scope,
            "filters": filters,
            "row_count": len(rows),
        },
    )


def _can_use_anagrafica_runtime(request) -> tuple[bool, str]:
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    # Sistema ruoli attivo: decide lui, come la pagina (dati riservati su «tutti»).
    # Il vecchio permesso singleton vale solo come fallback a ruoli spenti.
    from core.permessi import decisione, sistema_ruoli_attivo

    if sistema_ruoli_attivo():
        esito = decisione(request, "anagrafica", "dati_riservati")
        if esito.consentito and esito.ambito == "tutti":
            return True, "ruoli_dati_riservati"
        return False, "missing_ruoli_dati_riservati"

    from anagrafica.models import AnagraficaHRPermission
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    perm = AnagraficaHRPermission.get_instance()
    if perm.accesso == AnagraficaHRPermission.ACCESSO_TUTTI:
        return True, "hr_permission_all"
    if perm.accesso == AnagraficaHRPermission.ACCESSO_RUOLI and legacy_user and legacy_user.ruolo_id is not None:
        allowed_roles = {int(role_id) for role_id in (perm.ruolo_ids or [])}
        if int(legacy_user.ruolo_id) in allowed_roles:
            return True, "hr_permission_role"
    return False, "missing_anagrafica_hr_permission"


def _anagrafica_ratei_context(request, prompt: str, scope: str) -> RuntimeContext:
    from anagrafica.models import SaldoCedolino
    from core.legacy_anagrafica import fetch_anagrafica_rows

    field_name, field_label = _ratei_field_from_prompt(prompt)
    text = _norm_text(prompt)
    threshold = _extract_hours_threshold(prompt)
    # Con una soglia o un «elencami/tutti» l'utente vuole l'elenco, non la top 5.
    wants_list = threshold is not None or bool(_LIST_ALL_RE.search(text))
    limit = _extract_top_limit(prompt, default=30 if wants_list else 5, max_limit=30)
    ascending = bool(re.search(r"\b(minor[ei]|piu bass[ioe]|piÃ¹ bass[ioe])\b", text))

    include_days = _wants_days_ratei(prompt)
    name_filter = _extract_ratei_name_filter(prompt)
    self_request = not name_filter and bool(re.search(r"\b(io|me|mio|mia|miei|mie|ho)\b", text))

    qs = SaldoCedolino.objects.all()
    period = _target_period(prompt)
    if period is not None:
        _, period_start, period_end = period
        qs = qs.filter(data_competenza__gte=period_start, data_competenza__lte=period_end)

    target_rows: list[dict[str, Any]] = []
    target_label = ""
    if name_filter or self_request:
        all_rows = fetch_anagrafica_rows(deduplicate=True)
        if name_filter:
            tokens = [token for token in _norm_text(name_filter).split() if token and token not in _NAME_STOPWORDS]
            for row in all_rows:
                searchable = _norm_text(
                    " ".join(
                        str(value or "")
                        for value in (
                            _full_name_from_anagrafica_row(row),
                            row.get("aliasusername"),
                            row.get("matricola"),
                        )
                    )
                )
                if tokens and all(token in searchable for token in tokens):
                    target_rows.append(row)
            target_label = name_filter
        else:
            user = getattr(request, "user", None)
            legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
            request.legacy_user = legacy_user
            legacy_user_id = int(getattr(legacy_user, "id", 0) or 0)
            username_alias = _norm_text(extract_identity_alias(getattr(user, "username", "") or ""))
            for row in all_rows:
                row_user_id = int(row.get("utente_id") or 0)
                row_alias = _norm_text(str(row.get("aliasusername") or ""))
                if (legacy_user_id and row_user_id == legacy_user_id) or (username_alias and row_alias == username_alias):
                    target_rows.append(row)
            target_label = "utente corrente"

        target_ids = [int(row.get("id") or 0) for row in target_rows if int(row.get("id") or 0) > 0]
        if not target_ids:
            return RuntimeContext(
                text=(
                    "DATI LIVE PORTALE - ANAGRAFICA HR / RATEI\n"
                    f"Esito: nessun dipendente trovato per '{target_label}'. "
                    "Non inventare ore residue; chiedi di verificare il nominativo in Anagrafica > Dipendenti."
                ),
                sources=("tool:anagrafica:ratei",),
                audit={
                    "tool": "anagrafica_summary",
                    "allowed": True,
                    "scope": scope,
                    "ratei_metric": field_name,
                    "name_filter": target_label,
                    "row_count": 0,
                    "shown_count": 0,
                },
            )
        qs = qs.filter(legacy_anagrafica_id__in=target_ids)

    latest_period = qs.order_by("-data_competenza").values_list("data_competenza", flat=True).first()
    if latest_period is None:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANAGRAFICA HR / RATEI\n"
                f"Esito: nessun saldo ratei disponibile per {target_label or 'il periodo richiesto'}. "
                "Invita ad aprire Anagrafica > Ratei Ferie/Permessi o a importare i saldi aggiornati."
            ),
            sources=("tool:anagrafica:ratei",),
            audit={
                "tool": "anagrafica_summary",
                "allowed": True,
                "scope": scope,
                "ratei_metric": field_name,
                "name_filter": target_label,
                "row_count": 0,
                "shown_count": 0,
            },
        )

    if target_rows:
        saldi_qs = qs.filter(data_competenza=latest_period).order_by("tax_code")
        saldi = list(saldi_qs[:limit])
        total_rows = saldi_qs.count()
    else:
        order_field = field_name if ascending else f"-{field_name}"
        saldi_qs = qs.filter(data_competenza=latest_period)
        if threshold is not None:
            saldi_qs = saldi_qs.filter(**{f"{field_name}__{threshold[0]}": threshold[1]})
        saldi_qs = saldi_qs.order_by(order_field, "tax_code")
        saldi = list(saldi_qs[:limit])
        total_rows = saldi_qs.count()
    legacy_ids = [int(getattr(saldo, "legacy_anagrafica_id", 0) or 0) for saldo in saldi]
    legacy_ids = [legacy_id for legacy_id in legacy_ids if legacy_id > 0]
    legacy_rows = target_rows if target_rows else fetch_anagrafica_rows(ids=legacy_ids, deduplicate=True) if legacy_ids else []
    name_by_id = {
        int(row.get("id") or 0): _full_name_from_anagrafica_row(row)
        for row in legacy_rows
        if int(row.get("id") or 0) > 0
    }
    reparto_by_id = {
        int(row.get("id") or 0): str(row.get("reparto") or "").strip()
        for row in legacy_rows
        if int(row.get("id") or 0) > 0
    }
    lines = (
        "\n".join(_anagrafica_ratei_line(saldo, name_by_id, reparto_by_id, field_name) for saldo in saldi)
        if saldi
        else "Nessun saldo ratei disponibile per il periodo richiesto."
    )

    direction_label = "minore" if ascending else "maggiore"
    if target_rows and len(saldi) == 1:
        saldo = saldi[0]
        legacy_id = int(getattr(saldo, "legacy_anagrafica_id", 0) or 0)
        name = name_by_id.get(legacy_id) or target_label or f"Dipendente ID {legacy_id or 'non risolto'}"
        direct_answer = (
            f"{name} ha {_ratei_value_label(getattr(saldo, field_name, 0), include_days=include_days)} "
            f"di {field_label.lower()} al {_short_date(latest_period)}."
        )
    elif target_rows:
        direct_answer = (
            f"Ho trovato {len(saldi)} saldi per '{target_label}' al {_short_date(latest_period)}:\n"
            f"{lines}"
        )
    elif threshold is not None:
        partial = (
            f" Ne mostro {len(saldi)}: l'elenco completo è in Anagrafica > Ratei Ferie/Permessi."
            if total_rows > len(saldi) else ""
        )
        direct_answer = (
            f"{total_rows} dipendenti hanno {field_label.lower()} {threshold[2]} al {_short_date(latest_period)}.{partial}\n"
            f"{lines}"
        )
    else:
        partial = (
            f"\nSono i primi {len(saldi)} di {total_rows}: non è l'elenco completo." if total_rows > len(saldi) else ""
        )
        direct_answer = (
            f"Classifica {field_label.lower()} per {direction_label} valore al {_short_date(latest_period)}:\n"
            f"{lines}{partial}"
        )
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ANAGRAFICA HR / RATEI\n"
            "Ambito autorizzato: classifica ratei ferie/permessi per utente HR/admin autorizzato.\n"
            "Regole risposta: puoi riportare solo dipendente, reparto, periodo e ore residue della metrica richiesta. "
            "Non riportare codice fiscale, dati retributivi, importi, dettagli cedolino, documenti, allegati o path.\n"
            f"Metrica: {field_label}. Ordinamento: {direction_label} valore. Periodo usato: {_short_date(latest_period)}. "
            f"Filtro nominativo: {target_label or 'nessuno'}. "
            f"Soglia: {threshold[2] if threshold else 'nessuna'}. "
            f"Righe totali: {total_rows}; righe mostrate: {len(saldi)}.\n"
            "ISTRUZIONE RISPOSTA: se e' presente una RISPOSTA DIRETTA, riportala all'utente. "
            "Non rispondere che non hai accesso se questa fonte contiene il dato richiesto. "
            "Se le righe totali sono piu' di quelle mostrate, scrivi chiaramente che l'elenco e' parziale "
            "e quante sono in totale: non dire mai «tutti» o «ecco l'elenco» per un elenco parziale.\n"
            f"RISPOSTA DIRETTA:\n{direct_answer}\nFonte: tool:anagrafica:ratei.\n"
            "Righe live disponibili:\n"
            f"{lines}"
        ),
        sources=("tool:anagrafica:ratei",),
        audit={
            "tool": "anagrafica_summary",
            "allowed": True,
            "scope": scope,
            "ratei_metric": field_name,
            "name_filter": target_label,
            "threshold": threshold[2] if threshold else "",
            "period": latest_period.isoformat(),
            "order": "asc" if ascending else "desc",
            "row_count": total_rows,
            "shown_count": len(saldi),
        },
    )


def _anagrafica_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "anagrafica", _wants_anagrafica_context(prompt)):
        return RuntimeContext()

    text = _norm_text(prompt)
    if any(keyword in text for keyword in _ANAGRAFICA_FORBIDDEN_KEYWORDS) or _ANAGRAFICA_FORBIDDEN_TOKEN_PATTERN.search(text):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANAGRAFICA HR\n"
                "Esito autorizzazione: limitato. Il tool AI Anagrafica non espone dati HR riservati, sanitari, "
                "retributivi, privati o documentali. Invita l'utente ad aprire la scheda dipendente nel modulo "
                "Anagrafica e a usare i permessi server-side del portale."
            ),
            sources=("tool:anagrafica:accesso-limitato",),
            audit={"tool": "anagrafica_summary", "allowed": False, "reason": "forbidden_field_request"},
        )

    allowed, scope = _can_use_anagrafica_runtime(request)
    if not allowed:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANAGRAFICA HR\n"
                "Esito autorizzazione: negato. L'utente corrente non ha permessi Anagrafica HR sufficienti "
                "per interrogare dati dipendente tramite AI; invita ad aprire il modulo dedicato o chiedere "
                "abilitazione ad amministratore/HR."
            ),
            sources=("tool:anagrafica:accesso-negato",),
            audit={"tool": "anagrafica_summary", "allowed": False, "reason": scope},
        )

    if _wants_anagrafica_ratei_context(prompt):
        return _anagrafica_ratei_context(request, prompt, scope)

    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_anagrafica import fetch_anagrafica_rows

    from anagrafica.services.esterni import attivo as esterni_attivi, solo_dipendenti, solo_esterni

    rows = fetch_anagrafica_rows(deduplicate=True)
    # Dipendenti CN = con matricola; i collaboratori esterni solo se chiesti.
    chiede_esterni = bool(re.search(r"\b(estern[ioe]|collaborator[ei]|consulent[ei])\b", text))
    if esterni_attivi():
        rows = solo_esterni(rows) if chiede_esterni else solo_dipendenti(rows)
    legacy_ids = [int(row.get("id") or 0) for row in rows if int(row.get("id") or 0) > 0]
    aziendale_by_id = {
        item.legacy_anagrafica_id: item
        for item in DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=legacy_ids)
    }

    filters_for_context: list[str] = [
        "solo collaboratori esterni (senza matricola)" if chiede_esterni
        else "solo dipendenti CN (con matricola), esclusi i collaboratori esterni"
    ] if esterni_attivi() else []
    audit_filters: list[str] = (["esterni" if chiede_esterni else "dipendenti_cn"] if esterni_attivi() else [])

    wants_privacy = "consenso" in text or "privacy" in text
    consent_filter: bool | None = None
    if wants_privacy:
        if re.search(r"\b(no|non|senza|mancant[ei]|assent[ei]|negat[ioe])\b", text):
            consent_filter = False
            filters_for_context.append("consenso privacy=no")
            audit_filters.append("consenso_privacy=no")
        elif re.search(r"\b(si|sÃ¬|con|fornit[aoie]|rilasciat[aoie]|firmat[aoie]|presente)\b", text):
            consent_filter = True
            filters_for_context.append("consenso privacy=si")
            audit_filters.append("consenso_privacy=yes")
        else:
            filters_for_context.append("consenso privacy=tutti")
            audit_filters.append("consenso_privacy=all")

    if consent_filter is not None:
        rows = [
            row for row in rows
            if bool(getattr(aziendale_by_id.get(int(row.get("id") or 0)), "consenso_privacy", False)) is consent_filter
        ]

    reparto_filter = _extract_reparto_filter(prompt)
    if reparto_filter:
        rf = reparto_filter.casefold()
        rows = [
            row for row in rows
            if rf in str(row.get("reparto") or "").casefold()
            or rf in str(getattr(aziendale_by_id.get(int(row.get("id") or 0)), "area", "") or "").casefold()
        ]
        filters_for_context.append(f"reparto/area contiene '{reparto_filter}'")
        audit_filters.append("reparto_area")

    mansione_filter = _extract_mansione_filter(prompt)
    if mansione_filter:
        # Prima la mansione non filtrava: il modello vedeva i primi 30 dipendenti in ordine
        # alfabetico e rispondeva «c'è solo lui» (feedback negativo 12/10).
        mf = mansione_filter.casefold()
        rows = [row for row in rows if mf in str(row.get("mansione") or "").casefold()]
        filters_for_context.append(f"mansione contiene '{mansione_filter}'")
        audit_filters.append("mansione")

    if re.search(r"\b(cessat[ioe]|inattiv[ioe]|non attiv[ioe]|disattivat[ioe])\b", text):
        rows = [row for row in rows if not _is_anagrafica_row_active(row, aziendale_by_id.get(int(row.get("id") or 0)))]
        filters_for_context.append("stato=cessato/non attivo")
        audit_filters.append("stato=inactive")
    elif re.search(r"\b(attiv[ioe]|in forza)\b", text):
        rows = [row for row in rows if _is_anagrafica_row_active(row, aziendale_by_id.get(int(row.get("id") or 0)))]
        filters_for_context.append("stato=attivo")
        audit_filters.append("stato=active")

    rows = sorted(rows, key=lambda row: _full_name_from_anagrafica_row(row).casefold())
    shown_rows = rows[:30]
    consent_yes = sum(
        1 for row in rows
        if bool(getattr(aziendale_by_id.get(int(row.get("id") or 0)), "consenso_privacy", False))
    )
    active_count = sum(
        1 for row in rows
        if _is_anagrafica_row_active(row, aziendale_by_id.get(int(row.get("id") or 0)))
    )
    include_privacy = wants_privacy
    lines = (
        "\n".join(
            _anagrafica_dipendente_line(
                row,
                aziendale_by_id.get(int(row.get("id") or 0)),
                include_privacy=include_privacy,
            )
            for row in shown_rows
        )
        if shown_rows
        else "Nessun dipendente trovato per i filtri richiesti."
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ANAGRAFICA HR\n"
            "Ambito autorizzato: elenco dipendenti e campi aziendali minimi per utente HR/admin autorizzato.\n"
            "Regole risposta: puoi riportare solo nome, matricola, reparto, mansione, area, ruolo aziendale, "
            "stato attivo/cessato e, se richiesto, consenso privacy. Non riportare codice fiscale, IBAN, banca, "
            "indirizzi, contatti privati, categorie protette, disabilita, dati sanitari, retribuzioni, documenti, "
            "allegati o path; se l'utente chiede quei dati, indica di aprire la scheda nel modulo.\n"
            f"Filtri applicati: {', '.join(filters_for_context) if filters_for_context else 'nessuno'}.\n"
            f"Dipendenti trovati: {len(rows)}; mostrati: {len(shown_rows)}.\n"
            f"Conteggi filtro: attivi {active_count}, cessati/non attivi {len(rows) - active_count}, "
            f"consenso privacy si {consent_yes}, consenso privacy no {len(rows) - consent_yes}.\n"
            "ISTRUZIONE RISPOSTA: se ci sono righe, elenca i dipendenti uno per uno usando solo i campi sotto; "
            "non sintetizzare con nomi non presenti e non inventare valori mancanti. "
            "Se i dipendenti trovati sono piu' di quelli mostrati, dillo («ne mostro X su Y») e non affermare "
            "che sono gli unici: chi non e' nelle righe sotto puo' comunque rispettare i filtri.\n"
            f"{lines}"
        ),
        sources=("tool:anagrafica:dipendenti",),
        audit={
            "tool": "anagrafica_summary",
            "allowed": True,
            "scope": scope,
            "filters": audit_filters,
            "row_count": len(rows),
            "shown_count": len(shown_rows),
            "consent_yes_count": consent_yes,
            "active_count": active_count,
        },
    )


def _anomalie_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "anomalie", _wants_anomalie_context(prompt)):
        return RuntimeContext()

    from anomalie import views as anomalie_views
    from anomalie.models import AnomalieAccessLevel

    if not getattr(request.user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANOMALIE\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; non fornire dati anomalie."
            ),
            sources=("tool:anomalie:accesso-negato",),
            audit={"tool": "anomalie_summary", "allowed": False, "reason": "anonymous"},
        )

    if not anomalie_views._has_table("anomalie"):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANOMALIE\n"
                "Archivio anomalie non disponibile nel database corrente. Non sono stati letti dati live."
            ),
            sources=("tool:anomalie:non-disponibile",),
            audit={"tool": "anomalie_summary", "allowed": True, "reason": "missing_table", "row_count": 0},
        )

    text = _norm_text(prompt)
    global_level = anomalie_views._request_anomalie_global_access_level(request)
    can_read_all = anomalie_views._access_level_at_least(global_level, AnomalieAccessLevel.READ_ALL)
    only_closed = bool(re.search(r"\b(chius[aeio]|storico|tutte|tutti)\b", text))
    where = [] if only_closed else ["COALESCE(a.chiudere, 0) = 0"]
    filters = ["stato=tutti" if only_closed else "stato=aperta"]
    sql_params: list = []
    anomalie_period = _aware_period(prompt)
    anomalie_period_label = ""
    if anomalie_period:
        anomalie_period_label, an_start, an_end = anomalie_period
        where.append("a.modified_datetime >= %s AND a.modified_datetime < %s")
        sql_params.extend([an_start, an_end])
        filters.append(f"aggiornate in {anomalie_period_label}")
    status_filter = ("WHERE " + " AND ".join(where)) if where else ""

    has_op_table = anomalie_views._has_table("ordini_produzione")
    if has_op_table:
        sql = f"""
            SELECT TOP 80
                a.id,
                a.sharepoint_item_id,
                a.ex_op_nominativo,
                a.op_lookup_id,
                a.seriale,
                a.pezzo_recuperato,
                a.aprire_rdc,
                a.numero_rdc,
                a.segnalare_cliente,
                a.chiudere,
                a.avanzamento,
                a.modified_datetime,
                op.title,
                op.part_number,
                op.stato,
                op.capocomessa,
                op.incaricato
            FROM anomalie a
            LEFT JOIN ordini_produzione op
                ON a.op_lookup_id = TRY_CAST(op.sharepoint_item_id AS INT)
            {status_filter}
            ORDER BY a.modified_datetime DESC, a.id DESC
        """
    else:
        sql = f"""
            SELECT TOP 80
                a.id,
                a.sharepoint_item_id,
                a.ex_op_nominativo,
                a.op_lookup_id,
                a.seriale,
                a.pezzo_recuperato,
                a.aprire_rdc,
                a.numero_rdc,
                a.segnalare_cliente,
                a.chiudere,
                a.avanzamento,
                a.modified_datetime
            FROM anomalie a
            {status_filter}
            ORDER BY a.modified_datetime DESC, a.id DESC
        """

    try:
        rows = list(anomalie_views._fetch_all_dict(sql, sql_params))
    except Exception:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - ANOMALIE\n"
                "Errore sintetico: non e' stato possibile leggere il riepilogo anomalie. Non fornire dati live."
            ),
            sources=("tool:anomalie:errore",),
            audit={"tool": "anomalie_summary", "allowed": False, "reason": "loader_error"},
        )

    if can_read_all:
        scope = "gestione"
        allowed_rows = rows
    else:
        current_name_norms = anomalie_views._current_user_name_norms(request)
        identity = anomalie_views._current_user_identity(request)
        if not current_name_norms and identity.get("name_norm"):
            current_name_norms = {identity["name_norm"]}
        if not current_name_norms:
            return RuntimeContext(
                text=(
                    "DATI LIVE PORTALE - ANOMALIE\n"
                    "Esito autorizzazione: negato. Non e' stato possibile identificare l'utente corrente "
                    "per filtrare le anomalie in carico."
                ),
                sources=("tool:anomalie:accesso-negato",),
                audit={"tool": "anomalie_summary", "allowed": False, "reason": "missing_identity"},
            )

        allowed_rows = []
        for row in rows:
            people = anomalie_views._split_people_tokens(row.get("capocomessa")) + anomalie_views._split_people_tokens(
                row.get("incaricato")
            )
            people_norms = {anomalie_views._normalize_identity_text(person) for person in people}
            if current_name_norms.intersection(people_norms):
                allowed_rows.append(row)
        scope = "in_carico"
        filters.append("scope=in_carico")

    # filtri post-ACL estratti dal prompt
    part_number_filter = _extract_part_number_filter(prompt)
    reparto_filter = _extract_reparto_filter(prompt)
    incaricato_filter = _extract_incaricato_filter(prompt)

    extra_filters_map: dict[str, list[str]] = {}
    if part_number_filter:
        extra_filters_map[part_number_filter] = ["part_number", "ex_op_nominativo", "title"]
    if reparto_filter:
        extra_filters_map[reparto_filter] = ["capocomessa", "incaricato", "ex_op_nominativo"]
    if incaricato_filter:
        extra_filters_map[incaricato_filter] = ["capocomessa", "incaricato"]

    if extra_filters_map:
        allowed_rows, extra_labels = _apply_row_filters(allowed_rows, extra_filters_map)
        filters.extend(extra_labels)

    anomalie_total = len(allowed_rows)
    visible_rows = allowed_rows[:30]
    anomalie_direct = _direct_count_line(
        text, total=anomalie_total, capped=len(rows) >= 80, soggetto="Risultano",
        oggetto="anomalie", period_label=anomalie_period_label, filters=filters,
    )
    lines = (
        "\n".join(_anomalie_line(row) for row in visible_rows)
        if visible_rows
        else "Nessuna anomalia trovata per l'ambito autorizzato e i filtri richiesti."
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ANOMALIE\n"
            f"Ambito autorizzato: {'tutte le anomalie autorizzate al gestore' if scope == 'gestione' else 'anomalie in carico all utente corrente'}.\n"
            f"Filtri applicati: {', '.join(filters)}.\n"
            f"Anomalie trovate: {anomalie_total}" + (f" (mostrate le {len(visible_rows)} piu' recenti)" if anomalie_total > len(visible_rows) else "") + ".\n"
            f"{anomalie_direct}"
            "ISTRUZIONE RISPOSTA: se e' presente la RISPOSTA DIRETTA, parti da quella. "
            "Poi elenca tutte le anomalie qui sotto una per una. "
            "Non sintetizzare, non raggruppare, non inventare. "
            "Riporta ID, OP, part number, seriale, stato, avanzamento, RDC e data aggiornamento.\n"
            f"{lines}"
        ),
        sources=("tool:anomalie:riepilogo",),
        audit={
            "tool": "anomalie_summary",
            "allowed": True,
            "scope": scope,
            "filters": filters,
            "row_count": len(visible_rows),
        },
    )


def _procedure_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "procedure", _wants_procedure_context(prompt)):
        return RuntimeContext()

    from django.db.models import Count

    from procedure_refresh import views as procedure_views
    from procedure_refresh.models import (
        AssignmentStatus,
        CampaignStatus,
        ProcedureAssignment,
        ProcedureCampaign,
    )

    if not getattr(request.user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - PROCEDURE REFRESH\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; "
                "non fornire campagne, prese visione o quiz."
            ),
            sources=("tool:procedure_refresh:accesso-negato",),
            audit={"tool": "procedure_refresh_summary", "allowed": False, "reason": "anonymous"},
        )

    text = _norm_text(prompt)
    personal_scope = bool(re.search(r"\b(miei|mie|mio|personali|da leggere|assegnat[aeio] a me)\b", text))
    manager_scope = procedure_views._is_manager(request) and not personal_scope
    filters: list[str] = []
    today = timezone.localdate()

    if manager_scope:
        campaigns_qs = (
            ProcedureCampaign.objects.only("name", "status", "start_date", "due_date", "published_at", "closed_at")
            .annotate(
                document_count=Count("campaign_documents", distinct=True),
                assignment_count=Count("assignments", filter=~Q(assignments__status=AssignmentStatus.CANCELLED)),
                confirmed_count=Count(
                    "assignments",
                    filter=Q(assignments__status=AssignmentStatus.READ_CONFIRMED)
                    | Q(assignments__read_confirmed_flag=True),
                ),
                pending_count=Count(
                    "assignments",
                    filter=Q(assignments__status__in=(AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED)),
                ),
                overdue_count=Count(
                    "assignments",
                    filter=Q(assignments__status=AssignmentStatus.OVERDUE)
                    | (
                        Q(assignments__due_date__lt=today)
                        & ~Q(assignments__status__in=(AssignmentStatus.READ_CONFIRMED, AssignmentStatus.CANCELLED))
                    ),
                ),
            )
        )
        if re.search(r"\b(bozz[ae]|draft)\b", text):
            campaigns_qs = campaigns_qs.filter(status=CampaignStatus.DRAFT)
            filters.append("stato=bozza")
        elif re.search(r"\b(chius[aeio]|closed)\b", text):
            campaigns_qs = campaigns_qs.filter(status=CampaignStatus.CLOSED)
            filters.append("stato=chiusa")
        elif re.search(r"\b(archiviat[aeio])\b", text):
            campaigns_qs = campaigns_qs.filter(status=CampaignStatus.ARCHIVED)
            filters.append("stato=archiviata")
        else:
            campaigns_qs = campaigns_qs.exclude(status=CampaignStatus.ARCHIVED)
            filters.append("stato=attiva/non archiviata")
        if re.search(r"\b(scadut[aeio]|scadenz[ae])\b", text):
            campaigns_qs = campaigns_qs.filter(due_date__lte=today + timedelta(days=30))
            filters.append("scadenza<=30gg")

        rows = list(campaigns_qs.order_by("due_date", "-published_at", "-id")[:20])
        lines = (
            "\n".join(_procedure_campaign_line(campaign) for campaign in rows)
            if rows
            else "Nessuna campagna Procedure Refresh trovata per i filtri richiesti."
        )
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - PROCEDURE REFRESH\n"
                "Ambito autorizzato: riepilogo manager delle campagne e dello stato formazione.\n"
                f"Filtri applicati: {', '.join(filters)}.\n"
                f"Campagne trovate: {len(rows)}.\n"
                "ISTRUZIONE RISPOSTA: elenca tutte le campagne qui sotto una per una. "
                "Non sintetizzare, non raggruppare, non inventare.\n"
                f"{lines}"
            ),
            sources=("tool:procedure_refresh:riepilogo",),
            audit={
                "tool": "procedure_refresh_summary",
                "allowed": True,
                "scope": "manager",
                "filters": filters,
                "campaign_count": len(rows),
            },
        )

    qs = (
        ProcedureAssignment.objects.filter(user=request.user)
        .exclude(status=AssignmentStatus.CANCELLED)
        .exclude(campaign__status="draft")  # i refresh in bozza non sono ancora stati chiesti
        .select_related("campaign", "revision__document")
        .only(
            "id",
            "campaign_id",
            "campaign__name",
            "campaign__status",
            "revision_id",
            "revision__revision_code",
            "revision__document_id",
            "revision__document__code",
            "revision__document__title",
            "revision__document__document_type",
            "status",
            "due_date",
            "assigned_at",
            "read_confirmed_at",
            "read_confirmed_flag",
            "user_id",
        )
    )
    if re.search(r"\b(scadut[aeio]|scadenz[ae])\b", text):
        qs = qs.filter(Q(status=AssignmentStatus.OVERDUE) | Q(due_date__lte=today + timedelta(days=30)))
        filters.append("scadenza<=30gg/scadute")
    elif re.search(r"\b(confermat[aeio]|completat[aeio]|prese visione)\b", text):
        qs = qs.filter(Q(status=AssignmentStatus.READ_CONFIRMED) | Q(read_confirmed_flag=True))
        filters.append("stato=confermata")
    elif re.search(r"\b(apert[aeio]|pendenti|leggere|da leggere)\b", text):
        qs = qs.filter(status__in=(AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED, AssignmentStatus.OVERDUE))
        filters.append("stato=da leggere")
    else:
        filters.append("stato=tutte non annullate")

    assignments = list(qs.order_by("due_date", "-assigned_at")[:30])
    lines = (
        "\n".join(_procedure_assignment_line(assignment) for assignment in assignments)
        if assignments
        else "Nessuna assegnazione Procedure Refresh trovata per i filtri richiesti."
    )

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - PROCEDURE REFRESH\n"
            "Ambito autorizzato: assegnazioni Procedure Refresh dell'utente corrente.\n"
            f"Filtri applicati: {', '.join(filters)}.\n"
            f"Assegnazioni trovate: {len(assignments)}.\n"
            "ISTRUZIONE RISPOSTA: elenca tutte le assegnazioni qui sotto una per una. "
            "Non sintetizzare, non raggruppare, non inventare.\n"
            f"{lines}"
        ),
        sources=("tool:procedure_refresh:riepilogo",),
        audit={
            "tool": "procedure_refresh_summary",
            "allowed": True,
            "scope": "personal",
            "filters": filters,
            "assignment_count": len(assignments),
        },
    )


_MIA_FORMAZIONE_RE = re.compile(
    r"\b(miei corsi|mia formazione|mie scadenze|mio attestato|miei attestati|corsi (che )?devo|"
    r"devo (fare|rifare|frequentare)|(mi )?scad[eo]n?o? .*cors|cors[oi] .*(mi )?scad)", re.I)


def _mia_formazione_context(request, prompt: str) -> RuntimeContext:
    """«La mia formazione» (14/12/2026): corsi da fare, in scadenza, validi e prossime edizioni della persona
    collegata all'utente, con le stesse regole di «La mia scheda» (ultimo completamento, famiglie di
    rinnovo, obblighi dal motore unico). Mai i dati di un'altra persona."""
    if not _MIA_FORMAZIONE_RE.search(_norm_text(prompt)):
        return RuntimeContext()
    from anagrafica.views_mia_scheda import _formazione, _io

    lid = _io(request) if getattr(request.user, "is_authenticated", False) else None
    if lid is None:
        return RuntimeContext(
            text="DATI LIVE PORTALE - LA MIA FORMAZIONE\nL'utente non è collegato a una persona dell'anagrafica: "
                 "non ci sono corsi suoi da mostrare.",
            sources=("tool:formazione:mia:nessuna-persona",),
            audit={"tool": "mia_formazione", "allowed": True, "reason": "no_persona"})
    dati = _formazione(lid)
    righe = ["DATI LIVE PORTALE - LA MIA FORMAZIONE (solo i corsi dell'utente; pagina «La mia scheda»)"]
    if dati["da_fare"]:
        righe.append("Corsi obbligatori da fare:")
        righe += [f"- {v.corso.titolo}: {v.stato_label}"
                  + (f", scadenza {v.scadenza:%d/%m/%Y}" if v.scadenza else "")
                  + (f" (perché: {', '.join(v.origini)})" if v.origini else "") for v in dati["da_fare"]]
    else:
        righe.append("Nessun corso obbligatorio da fare o in scadenza.")
    if dati["prossime"]:
        righe.append("Prossime edizioni a cui è iscritto:")
        righe += [f"- {e.sessione.corso.titolo}: dal {e.sessione.data_inizio:%d/%m/%Y} al {e.sessione.data_fine:%d/%m/%Y}"
                  for e in dati["prossime"]]
    if dati["correnti"]:
        righe.append("Corsi fatti (ultimo completamento per corso):")
        righe += [f"- {r.corso.titolo}: completato il {r.data_completamento:%d/%m/%Y}, "
                  + (f"valido fino al {r.data_scadenza:%d/%m/%Y}" if r.data_scadenza else "senza scadenza")
                  + (f" ({r.stato_label})" if r.stato_label else "") for r in dati["correnti"][:60]]
    righe.append("Dettagli e attestati: /anagrafica/la-mia-scheda/")
    return RuntimeContext(text="\n".join(righe), sources=("tool:formazione:mia",),
                          audit={"tool": "mia_formazione", "allowed": True, "n_da_fare": len(dati["da_fare"])})


def _notizie_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "notizie", _wants_notizie_context(prompt)):
        return RuntimeContext()

    from django.db.models import Count

    from notizie import views as notizie_views
    from notizie.models import (
        COMPLIANCE_CONFORME,
        COMPLIANCE_NON_LETTO,
        STATO_PUBBLICATA,
        Notizia,
        get_compliance_status,
        is_visible_to_user,
    )

    if not getattr(request.user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - NOTIZIE\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; "
                "non fornire notizie, prese visione o report letture."
            ),
            sources=("tool:notizie:accesso-negato",),
            audit={"tool": "notizie_summary", "allowed": False, "reason": "anonymous"},
        )

    text = _norm_text(prompt)
    legacy_role_id = notizie_views._get_legacy_role_id(request)
    legacy_user_id = notizie_views._get_legacy_user_id(request)
    is_admin_hr = notizie_views._is_admin_or_hr(request)
    filters: list[str] = ["stato=pubblicata", "scope=visibili_utente"]

    qs = (
        Notizia.objects.filter(stato=STATO_PUBBLICATA)
        .only("id", "titolo", "stato", "versione", "obbligatoria", "pubblicato_il")
        .prefetch_related("audience")
        .annotate(attachment_count=Count("allegati", distinct=True))
        .order_by("-pubblicato_il", "-created_at")
    )
    if re.search(r"\b(obbligatorie|obbligatoria)\b", text):
        qs = qs.filter(obbligatoria=True)
        filters.append("solo obbligatorie")

    visible_rows = []
    for notizia in qs[:80]:
        if not is_visible_to_user(notizia, legacy_role_id):
            continue
        compliance = get_compliance_status(notizia, legacy_user_id) if legacy_user_id else COMPLIANCE_NON_LETTO
        if re.search(r"\b(da confermare|non lette|non letti|pendenti|leggere)\b", text) and compliance == COMPLIANCE_CONFORME:
            continue
        visible_rows.append((notizia, compliance))
        if len(visible_rows) >= 30:
            break

    if re.search(r"\b(da confermare|non lette|non letti|pendenti|leggere)\b", text):
        filters.append("compliance!=conforme")

    lines = (
        "\n".join(_notizia_line(notizia, compliance) for notizia, compliance in visible_rows)
        if visible_rows
        else "Nessuna notizia pubblicata trovata per l'ambito autorizzato e i filtri richiesti."
    )

    scope_label = (
        "notizie pubblicate visibili all'utente corrente; profilo admin/HR senza report nominativi"
        if is_admin_hr
        else "notizie pubblicate visibili all'utente corrente"
    )
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - NOTIZIE\n"
            f"Ambito autorizzato: {scope_label}.\n"
            f"Filtri applicati: {', '.join(filters)}.\n"
            f"Notizie trovate: {len(visible_rows)}.\n"
            "ISTRUZIONE RISPOSTA: elenca tutte le notizie qui sotto una per una. "
            "Non sintetizzare, non raggruppare, non inventare.\n"
            f"{lines}"
        ),
        sources=("tool:notizie:riepilogo",),
        audit={
            "tool": "notizie_summary",
            "allowed": True,
            "scope": "admin_hr" if is_admin_hr else "visible",
            "filters": filters,
            "row_count": len(visible_rows),
            "legacy_role_present": legacy_role_id is not None,
            "legacy_user_present": legacy_user_id is not None,
        },
    )


def _sicurezza_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "sicurezza", _wants_sicurezza_context(prompt)):
        return RuntimeContext()

    from django.db.models import Count

    from diario_preposto import views as diario_views
    from diario_preposto.models import SegnalazionePreposto
    from rilevazione_incidenti import views as incidenti_views
    from rilevazione_incidenti.models import RilevazioneIncidente
    from rilevazione_incidenti.services import get_safety_kpis

    if not getattr(request.user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SICUREZZA\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; "
                "non fornire riepiloghi Diario Preposto o Rilevazione Incidenti."
            ),
            sources=("tool:sicurezza:accesso-negato",),
            audit={"tool": "sicurezza_summary", "allowed": False, "reason": "anonymous"},
        )

    can_diario = diario_views._can_write(request) or diario_views._can_manage_settings(request)
    can_incidenti = (
        incidenti_views._can_create(request)
        or incidenti_views._can_manage_rspp(request)
        or incidenti_views._can_manage_settings(request)
    )
    if not can_diario and not can_incidenti:
        return RuntimeContext(
            text=(
                "DATI LIVE PORTALE - SICUREZZA\n"
                "Esito autorizzazione: negato. L'utente corrente non ha permessi sui riepiloghi sicurezza; "
                "non fornire dati di Diario Preposto o Rilevazione Incidenti."
            ),
            sources=("tool:sicurezza:accesso-negato",),
            audit={"tool": "sicurezza_summary", "allowed": False, "reason": "missing_safety_permissions"},
        )

    today = timezone.localdate()
    year_start = date(today.year, 1, 1)
    last_30 = timezone.now() - timedelta(days=30)
    sections: list[str] = []
    audit: dict[str, Any] = {
        "tool": "sicurezza_summary",
        "allowed": True,
        "scope": [],
        "year": today.year,
    }

    if can_diario:
        diario_qs = SegnalazionePreposto.objects.attive().filter(data_segnalazione__date__gte=year_start)
        diario_year_count = diario_qs.count()
        diario_last30_count = diario_qs.filter(data_segnalazione__gte=last_30).count()
        diario_with_attachments = diario_qs.filter(allegati__isnull=False, allegati__rimosso_il__isnull=True).distinct().count()
        latest_diario = diario_qs.order_by("-data_segnalazione").values_list("data_segnalazione", flat=True).first()
        sections.append(
            "Diario Preposto:\n"
            f"- Segnalazioni anno corrente: {diario_year_count}.\n"
            f"- Segnalazioni ultimi 30 giorni: {diario_last30_count}.\n"
            f"- Segnalazioni con almeno un allegato: {diario_with_attachments}.\n"
            f"- Ultima segnalazione registrata: {_short_datetime(latest_diario)}."
        )
        audit["scope"].append("diario_preposto")
        audit["diario_year_count"] = diario_year_count
        audit["diario_last30_count"] = diario_last30_count

    if can_incidenti:
        kpis = get_safety_kpis(today)
        reparto_rows = list(
            RilevazioneIncidente.objects.filter(data_segnalazione__date__gte=year_start)
            .exclude(reparto="")
            .values("reparto")
            .annotate(total=Count("id"))
            .order_by("-total", "reparto")[:5]
        )
        reparti = (
            "; ".join(f"{row['reparto']}: {row['total']}" for row in reparto_rows)
            if reparto_rows
            else "nessun reparto aggregato disponibile"
        )
        trend = "; ".join(_safety_trend_line(item) for item in list(kpis.get("trend") or [])[-6:])
        sections.append(
            "Rilevazione Incidenti:\n"
            f"- Totale eventi anno {kpis.get('year')}: {kpis.get('totale', 0)}.\n"
            f"- Unsafe condition/act: {kpis.get('unsafe_condition', 0)}; near miss: {kpis.get('near_miss', 0)}; incidenti: {kpis.get('incidenti', 0)}.\n"
            f"- Giorni senza infortuni: {kpis.get('giorni_senza_infortuni') if kpis.get('giorni_senza_infortuni') is not None else 'N/D'}.\n"
            f"- TRIR: {kpis.get('trir') if kpis.get('trir') is not None else 'N/D'} ({kpis.get('trir_base', '')}).\n"
            f"- Trend ultimi 6 mesi: {trend or 'N/D'}.\n"
            f"- Reparti aggregati principali: {reparti}."
        )
        audit["scope"].append("rilevazione_incidenti")
        audit["incidenti_total"] = kpis.get("totale", 0)
        audit["incidenti_count"] = kpis.get("incidenti", 0)
        audit["near_miss_count"] = kpis.get("near_miss", 0)

    sections_text = "\n\n".join(sections)
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - SICUREZZA\n"
            "Ambito autorizzato: KPI e riepiloghi aggregati dei moduli sicurezza consentiti all'utente corrente.\n"
            "Regole risposta: puoi riportare solo conteggi, trend, KPI e aggregazioni per reparto presenti qui sotto. "
            "Non riportare nominativi, titoli o descrizioni di segnalazioni, testimonianze, persone coinvolte, cause libere, "
            "misure, note preposto/RSPP, 5WHY, partecipanti, nomi file, allegati, path, URL o dati sanitari; se mancano dati, "
            "dillo senza inventare.\n"
            f"{sections_text}"
        ),
        sources=("tool:sicurezza:riepilogo",),
        audit=audit,
    )


def _unavailable_domain_context(request, prompt: str) -> RuntimeContext:
    if not _wants_unavailable_domain_context(prompt):
        return RuntimeContext()

    text = _norm_text(prompt)
    domains: list[str] = []
    if any(keyword in text for keyword in ("timbrature", "cartellino", "cartellini", "presenze")):
        domains.append("Timbrature/Presenze")
    if not domains:
        domains.append("dominio richiesto")

    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - TOOL NON DISPONIBILE\n"
            f"Dominio richiesto: {', '.join(domains)}.\n"
            "Esito: nessun tool live AI e' abilitato per questo dominio. Per privacy HR, non leggere o inventare "
            "dati di timbrature, cartellini o presenze; indica di usare il modulo dedicato o chiedere "
            "una revisione privacy prima di abilitare un provider AI."
        ),
        sources=("tool:runtime:non-disponibile",),
        audit={
            "tool": "runtime_unavailable",
            "allowed": False,
            "domains": domains,
            "reason": "missing_live_tool_privacy_review",
        },
    )


# ── Tool live Skill Matrix MOD.187 (abilitazioni macchina) ─────────────────────
# COSTRUITO ma GATED e SAFE-BY-DEFAULT: nessun dato personale esposto finche'
# (a) l'utente ha il permesso canonico anagrafica.skillmatrix.view E
# (b) esiste una AiToolPrivacyReview APPROVATA per il tool_key dedicato.
# Oggi la matrice e' vuota (import MOD.187 in gate F2b): il tool risponde con
# onesta' "non popolata" invece di inventare nominativi o livelli.
_SKILLMATRIX_PRIVACY_TOOL_KEY = "skill_matrix"  # == RuntimeToolSpec.key (governance privacy)
_SKILLMATRIX_MAX_ROWS = 30
_SKILLMATRIX_LIVELLO_LABEL = {
    "I": "In formazione (I)",
    "L": "Intermedio (L)",
    "U": "Autonomo (U)",
    "O": "Formatore/Esperto (O)",
}


def _can_use_skillmatrix_runtime(request) -> tuple[bool, str]:
    """Gate ACL del tool Skill Matrix: permesso canonico anagrafica.skillmatrix.view,
    con bypass SOLO per superuser e admin legacy.

    Nessun fallback legacy modulo/azione: la Skill Matrix nasce gia' canonica
    (anagrafica/acl_bootstrap.py), quindi si valuta direttamente il codice canonico
    PERM_SKM_VIEW. user_can_modulo_action normalizzerebbe verso
    ``legacy.<modulo>.<azione>``, che NON coincide con ``anagrafica.skillmatrix.view``
    e renderebbe inefficace il binding: per questo si usa evaluate_permission_code_access.
    """
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False, "anonymous"
    if getattr(user, "is_superuser", False):
        return True, "superuser"

    from anagrafica.acl_bootstrap import PERM_SKM_VIEW
    from core.acl_v2 import evaluate_permission_code_access
    from core.legacy_utils import is_legacy_admin

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(user)
    if legacy_user is not None:
        request.legacy_user = legacy_user
    if is_legacy_admin(legacy_user):
        return True, "legacy_admin"

    decision = evaluate_permission_code_access(
        permission_code=PERM_SKM_VIEW,
        legacy_user=legacy_user,
        django_user=user,
        allow_superuser=True,
        allow_legacy_admin=True,
    )
    if bool(decision.get("allowed")):
        return True, "skillmatrix_view"
    return False, "missing_skillmatrix_view"


def _skillmatrix_privacy_approved() -> bool:
    """True se esiste una revisione privacy APPROVATA (approved/restricted) per il tool."""
    from .models import AiToolPrivacyReview

    return AiToolPrivacyReview.objects.filter(
        tool_key=_SKILLMATRIX_PRIVACY_TOOL_KEY,
        privacy_status__in=("approved", "restricted"),
    ).exists()


def _skillmatrix_cited_codes(text: str) -> list[str]:
    """Codici-macchina citati nel prompt (token lettere+cifre), dedup, max 5.

    Esclude i falsi positivi noti come 'mod187' (riferimento al modulo, non a una macchina).
    """
    seen: list[str] = []
    for token in _SKILLMATRIX_CODE_RE.findall(text):
        code = str(token).strip().upper()
        if not code or code in seen:
            continue
        if re.fullmatch(r"MOD\d+", code):  # "mod187" e' il modulo, non una macchina
            continue
        seen.append(code)
    return seen[:5]


def _skillmatrix_wants_persona_macchine(text: str) -> bool:
    """True se la domanda e' un reverse lookup "persona -> macchine"."""
    return bool(_SKILLMATRIX_PERSONA_MACCHINE_RE.search(text or ""))


_SKILLMATRIX_NAME_STOPWORDS = frozenset({
    "dove", "può", "puo", "puo'", "sa", "sanno", "riesce", "riescono", "quali",
    "macchina", "macchine", "abilitato", "abilitata", "abilitazioni", "abilitazione",
    "lavorare", "lavora", "operare", "opera", "usare", "usa", "condurre", "guidare",
    "manovrare", "stare", "starci", "sulla", "sullo", "sul", "sui", "alla", "allo",
    "agli", "alle", "della", "dello", "degli", "delle", "con", "che", "una", "uno",
    "grado", "invece", "secondo", "skillmatrix", "skill", "matrix", "mod", "operatore",
    "cosa", "come", "quando", "chi", "per", "del", "dei", "gli", "le", "la", "il", "lo",
})


def _skillmatrix_resolve_person(text: str):
    """Risolve un operatore citato nel prompt CORRENTE -> ``(legacy_id, nome completo)``.

    Match su nome+cognome presenti come token nel testo (read-only su anagrafica,
    tramite ``fetch_anagrafica_rows``). Ritorna ``None`` se nessun operatore e'
    risolvibile: in quel caso il tool risponde onestamente senza inventare nomi.
    """
    from core.legacy_anagrafica import fetch_anagrafica_rows

    tokens = {
        tok for tok in re.findall(r"[0-9a-zà-ù']+", _norm_text(text))
        if len(tok) >= 2 and tok not in _SKILLMATRIX_NAME_STOPWORDS
    }
    if len(tokens) < 2:
        return None
    try:
        rows = fetch_anagrafica_rows(deduplicate=True)
    except Exception:
        return None

    best = None
    best_score = 0
    for row in rows:
        nome_toks = set(_norm_text(str(row.get("nome") or "")).split())
        cognome_toks = set(_norm_text(str(row.get("cognome") or "")).split())
        if not nome_toks or not cognome_toks:
            continue
        # richiede almeno un token di nome E uno di cognome presenti nel testo
        if not (nome_toks & tokens) or not (cognome_toks & tokens):
            continue
        score = len((nome_toks | cognome_toks) & tokens)
        if row.get("attivo"):
            score += 1
        if score > best_score:
            best_score = score
            best = row
    if best is None:
        return None
    lid = int(best.get("id") or 0)
    if lid <= 0:
        return None
    return lid, _full_name_from_anagrafica_row(best)


def _skillmatrix_names_by_id(legacy_ids) -> dict[int, str]:
    """Risolve legacy_anagrafica_id -> nome (la matrice non memorizza i nominativi)."""
    ids = [int(value) for value in legacy_ids if int(value or 0) > 0]
    if not ids:
        return {}
    from core.legacy_anagrafica import fetch_anagrafica_rows

    rows = fetch_anagrafica_rows(ids=ids, deduplicate=True)
    return {
        int(row.get("id") or 0): _full_name_from_anagrafica_row(row)
        for row in rows
        if int(row.get("id") or 0) > 0
    }


def _skillmatrix_target_date(text: str, today):
    """Data bersaglio della disponibilità dal prompt (default ``today``).

    Riconosce "oggi"/"domani"/"dopodomani" e date esplicite (gg/mm[/aaaa] o
    aaaa-mm-gg). Fail-safe: qualsiasi formato non valido → ``today``.
    """
    import datetime as _dt
    import re as _re

    def _accetta(d):
        # scarta date fuori da una finestra plausibile (token numerici spuri)
        return d if (today.year - 1) <= d.year <= (today.year + 5) else today

    t = text or ""
    if "dopodomani" in t:
        return today + _dt.timedelta(days=2)
    if "domani" in t:
        return today + _dt.timedelta(days=1)
    # aaaa-mm-gg
    m = _re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        try:
            return _accetta(_dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            return today
    # gg/mm[/aaaa] o gg-mm[-aaaa]
    m = _re.search(r"\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?\b", t)
    if m:
        try:
            day, month = int(m.group(1)), int(m.group(2))
            year = int(m.group(3)) if m.group(3) else today.year
            if year < 100:
                year += 2000
            return _accetta(_dt.date(year, month, day))
        except ValueError:
            return today
    return today


# L'incrocio con le assenze scatta SOLO su domande di disponibilità/presenza/data
# (minimizzazione GDPR art. 5): "chi è abilitato su X" da solo NON tira dentro le
# assenze né la categoria (malattia inclusa) degli operatori.
_SKILLMATRIX_DISP_INTENT_RE = re.compile(
    r"\b(disponibil\w*|present\w*|assent\w*|coprir\w*|sostitu\w*|lavor\w*|"
    r"turno|oggi|domani|dopodomani)\b", re.IGNORECASE)


def _skillmatrix_wants_disponibilita(text: str) -> bool:
    """True se la domanda riguarda la disponibilità del giorno.

    Scatta su una keyword di presenza/turno o su una data esplicita **completa**
    (con anno): una data parziale tipo "6/8" (frazioni/lotti) NON basta, per non
    incrociare le assenze quando non è richiesto.
    """
    t = text or ""
    if _SKILLMATRIX_DISP_INTENT_RE.search(t):
        return True
    return bool(
        re.search(r"\b\d{4}-\d{1,2}-\d{1,2}\b", t)
        or re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", t)
    )


# Etichette disponibilità per la CHAT. La causale è limitata alla CATEGORIA
# (ferie/malattia/permesso) presa dai dati; nessun dettaglio sanitario ulteriore
# (diagnosi/certificati/idoneità) viene mai passato. Tipi fuori mappa → "assenza".
_SKILLMATRIX_DISP_LABEL_CHAT = {"FERIE": "ferie", "MALATTIA": "malattia", "PERMESSO": "permesso"}


def _skillmatrix_disp_chat(assenze) -> str:
    """Frase disponibilità privacy-safe per una persona (lista assenze del giorno).

    Ritorna "" se presente; altrimenti "non disponibile (...)" per le confermate
    o "operativo, assenza in attesa di conferma" per le sole pendenti.
    """
    confermate = [a for a in assenze if a.get("stato") == "confermata"]
    pendenti = [a for a in assenze if a.get("stato") == "pendente"]
    if confermate:
        motivi = []
        for a in confermate:
            parole = str(a.get("tipo") or "").strip().upper().split()
            chiave = parole[0] if parole else ""
            lbl = _SKILLMATRIX_DISP_LABEL_CHAT.get(chiave, "assenza")
            if lbl == "permesso" and a.get("parziale"):
                lbl = "permesso (parziale)"
            if lbl not in motivi:
                motivi.append(lbl)
        return "NON disponibile (%s)" % ", ".join(motivi)
    if pendenti:
        return "operativo, ma assenza in attesa di conferma"
    return ""


def _skillmatrix_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "skillmatrix", _wants_skillmatrix_context(prompt)):
        return RuntimeContext()

    header = "DATI LIVE PORTALE - SKILL MATRIX (MOD.187)"

    # GATE 1 — autenticazione.
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return RuntimeContext(
            text=(
                f"{header}\n"
                "Esito autorizzazione: negato. L'utente corrente non e' autenticato; "
                "non fornire nominativi, livelli o abilitazioni macchina."
            ),
            sources=("tool:skillmatrix:accesso-negato",),
            audit={"tool": "skillmatrix", "allowed": False, "reason": "anonymous"},
        )

    # GATE 2 — ACL canonico (anagrafica.skillmatrix.view), bypass superuser/legacy_admin.
    allowed_acl, acl_reason = _can_use_skillmatrix_runtime(request)
    if not allowed_acl:
        return RuntimeContext(
            text=(
                f"{header}\n"
                "Esito autorizzazione: negato. L'utente corrente non ha il permesso "
                "'anagrafica.skillmatrix.view' per consultare le abilitazioni macchina (MOD.187) "
                "tramite AI; invita ad aprire il modulo Skill Matrix o a chiedere l'abilitazione."
            ),
            sources=("tool:skillmatrix:accesso-negato",),
            audit={"tool": "skillmatrix", "allowed": False, "reason": acl_reason},
        )

    # GATE 3 — revisione privacy runtime: safe-by-default, accesa solo se un admin approva.
    if not _skillmatrix_privacy_approved():
        return RuntimeContext(
            text=(
                f"{header}\n"
                "Esito: tool in attesa di approvazione privacy. La consultazione AI delle abilitazioni macchina "
                "(MOD.187) e' costruita ma non ancora abilitata: nessun nominativo, livello o macchina viene "
                "esposto finche' un amministratore non approva la revisione privacy dedicata. "
                "Invita a usare il modulo Skill Matrix."
            ),
            sources=("tool:skillmatrix:in-revisione",),
            audit={"tool": "skillmatrix", "allowed": False, "reason": "privacy_review_pending"},
        )

    # GATE 4 — minimizzazione campi GDPR: richieste di campi vietati -> contesto limitato.
    text = _norm_text(prompt)
    if (
        any(keyword in text for keyword in _ANAGRAFICA_FORBIDDEN_KEYWORDS)
        or _ANAGRAFICA_FORBIDDEN_TOKEN_PATTERN.search(text)
        or re.search(r"\bnot[ae]\b", text)
    ):
        return RuntimeContext(
            text=(
                f"{header}\n"
                "Esito autorizzazione: limitato. Il tool AI Skill Matrix espone solo nome operatore, livello "
                "I/L/U/O, macchina, stato e prossima revisione: non fornisce note, dati sanitari/idoneita', "
                "retributivi, privati o documentali. Invita ad aprire la scheda nel modulo Skill Matrix."
            ),
            sources=("tool:skillmatrix:accesso-limitato",),
            audit={"tool": "skillmatrix", "allowed": False, "reason": "forbidden_field_request"},
        )

    return _skillmatrix_build_context(request, prompt, scope=acl_reason)


def _skillmatrix_build_context(request, prompt: str, *, scope: str) -> RuntimeContext:
    from django.db.models import Q

    from anagrafica.models import AbilitazioneMacchina, CompetenzaSkm, SkillMatrixConfig
    from anagrafica.services import skillmatrix_resolver as resolver

    header = "DATI LIVE PORTALE - SKILL MATRIX (MOD.187)"
    instruction = (
        "ISTRUZIONE RISPOSTA: usa esclusivamente i dati elencati qui sotto. Esponi solo nome operatore, "
        "livello I/L/U/O, macchina, stato, prossima revisione e, se presente, la disponibilita' indicata per "
        "la data (presente / non disponibile / assenza in attesa di conferma). Riporta la causale dell'assenza "
        "SOLO se gia' scritta qui sotto (ferie/malattia/permesso): non aggiungere alcun dettaglio sanitario "
        "ulteriore (diagnosi, certificati, idoneita'). Non inventare nominativi, livelli, macchine o assenze; "
        "se non risultano abilitazioni registrate dillo "
        "chiaramente e invita ad aprire il modulo Skill Matrix. "
        "Se una persona citata nella domanda NON compare tra gli abilitati elencati qui sotto, dichiara che "
        "NON risulta abilitata su quella macchina: non dedurre la sua abilitazione da altri documenti o "
        "conoscenze. Non citare note, dati sanitari/idoneita', "
        "retributivi o documentali."
    )
    text = _norm_text(prompt)
    # Estrazione entita' (codici, nome operatore) dal prompt CORRENTE grezzo: evita
    # che un codice-macchina di un turno precedente (in ``text`` via history) dirotti
    # la domanda. Lo storico resta utile solo come fallback per i codici (follow-up
    # "e domani?" senza codice esplicito).
    raw = getattr(request, "ai_prompt_raw", None) or prompt
    raw_norm = _norm_text(raw)

    def _ctx(body: str, source: str, audit_extra: dict) -> RuntimeContext:
        audit = {"tool": "skillmatrix", "allowed": True, "scope": scope}
        audit.update(audit_extra)
        return RuntimeContext(text=f"{header}\n{instruction}\n{body}", sources=(source,), audit=audit)

    # --- intent: prontezza squadra (aggregato, nessun PII) ---
    if "prontezza" in text:
        reparto = _extract_reparto_filter(prompt) or None
        kpi = resolver.prontezza_squadra(reparto)
        rep_label = f"reparto '{reparto}'" if reparto else "tutti i reparti"
        body = (
            f"Prontezza squadra ({rep_label}): {kpi['operativi']} operativi su {kpi['totale_in_lista']} "
            f"abilitazioni in lista ({kpi['percentuale']}%), su {kpi['n_macchine']} macchine MOD.187."
        )
        if kpi["totale_in_lista"] == 0:
            body += " Nessuna abilitazione registrata (matrice skill non ancora popolata)."
        return _ctx(
            body,
            "tool:skillmatrix:prontezza",
            {"intent": "prontezza", "reparto": reparto or "", "n_macchine": kpi["n_macchine"],
             "row_count": kpi["totale_in_lista"]},
        )

    # --- intent: macchine scoperte (aggregato + nomi asset, nessun PII) ---
    if "scopert" in text:
        reparto = _extract_reparto_filter(prompt) or None
        asset_ids = resolver.macchine_scoperte(reparto)
        rep_label = f"reparto '{reparto}'" if reparto else "tutti i reparti"
        if not asset_ids:
            body = (
                f"Macchine scoperte ({rep_label}): nessuna. "
                "Nota: la matrice skill potrebbe non essere ancora popolata (import MOD.187 in gate)."
            )
            return _ctx(
                body,
                "tool:skillmatrix:macchine-scoperte",
                {"intent": "macchine_scoperte", "reparto": reparto or "", "row_count": 0},
            )
        from assets.models import Asset

        names = list(
            Asset.objects.filter(id__in=asset_ids[:_SKILLMATRIX_MAX_ROWS])
            .order_by("asset_tag", "name")
            .values_list("asset_tag", "name")
        )
        righe = "\n".join(f"- {tag or '(senza codice)'}: {name}" for tag, name in names) or "- (asset non risolti)"
        body = (
            f"Macchine scoperte ({rep_label}): {len(asset_ids)} senza alcun operatore abilitato in lista.\n{righe}"
        )
        return _ctx(
            body,
            "tool:skillmatrix:macchine-scoperte",
            {"intent": "macchine_scoperte", "reparto": reparto or "", "row_count": len(asset_ids)},
        )

    # --- intent: reverse lookup "persona -> macchine" (dal prompt CORRENTE) ---
    # Precede il ramo codici: "dove puo' lavorare NOME" ha la persona come soggetto e
    # NON deve essere dirottata da un codice-macchina ereditato dallo storico.
    if _skillmatrix_wants_persona_macchine(raw_norm):
        persona = _skillmatrix_resolve_person(raw)
        if persona is None:
            body = (
                "Domanda su dove puo' lavorare un operatore, ma non ho riconosciuto un "
                "nominativo (nome e cognome) nel testo, oppure la persona non e' in "
                "anagrafica. Indica nome e cognome dell'operatore, o apri il modulo Skill "
                "Matrix (MOD.187) per la ricerca."
            )
            return _ctx(
                body,
                "tool:skillmatrix:operatore",
                {"intent": "operatore_macchine", "row_count": 0, "risolto": False},
            )
        legacy_id, full_name = persona
        righe_op = resolver.macchine_operatore(legacy_id)
        if not righe_op:
            body = (
                f"{full_name}: nessuna abilitazione macchina in lista risulta registrata "
                "nella Skill Matrix (MOD.187). Apri il modulo per verificare o registrare "
                "le abilitazioni."
            )
            return _ctx(
                body,
                "tool:skillmatrix:operatore",
                {"intent": "operatore_macchine", "row_count": 0, "risolto": True},
            )
        from assets.models import Asset

        asset_map = {
            a.id: a for a in Asset.objects.filter(
                id__in=[r["asset_id"] for r in righe_op][:_SKILLMATRIX_MAX_ROWS]
            )
        }
        righe = []
        for r in righe_op[:_SKILLMATRIX_MAX_ROWS]:
            asset = asset_map.get(r["asset_id"])
            if asset is None:
                continue
            macchina_label = (asset.asset_tag or asset.name or f"asset {r['asset_id']}").strip()
            livello = _SKILLMATRIX_LIVELLO_LABEL.get(r["livello"], r["livello"] or "n/d")
            stato = "attiva" if r["stato"] == AbilitazioneMacchina.STATO_ATTIVA else "sospesa"
            operativo = "si" if r["operativa"] else "no"
            revisione = r["prossima_revisione"].strftime("%d-%m-%Y") if r["prossima_revisione"] else "n/d"
            righe.append(
                f"  - {macchina_label} ({asset.name}): livello {livello}, stato {stato}, "
                f"operativo {operativo}, prossima revisione {revisione}"
            )
        body = (
            f"{full_name} e' abilitato/a su {len(righe)} macchine MOD.187 (in lista):\n"
            + "\n".join(righe)
        )
        return _ctx(
            body,
            "tool:skillmatrix:operatore",
            {"intent": "operatore_macchine", "row_count": len(righe), "risolto": True},
        )

    # --- intent: codici macchina citati -> pool abilitati (+ eventuale uomo-solo) ---
    # Codici dal prompt CORRENTE; fallback allo storico solo se la domanda corrente
    # non cita alcun codice (follow-up tipo "e domani?").
    codes = _skillmatrix_cited_codes(raw_norm) or _skillmatrix_cited_codes(text)
    if codes:
        comp_qs = CompetenzaSkm.objects.filter(tipo=CompetenzaSkm.TIPO_MACCHINA, asset__isnull=False)
        code_q = Q()
        for code in codes:
            code_q |= (
                Q(competenza_key__iexact=code)
                | Q(display__icontains=code)
                | Q(alias_storici__icontains=code)
            )
        comps = list(comp_qs.filter(code_q).select_related("asset")[:5])
        if not comps:
            body = (
                f"Macchine citate: {', '.join(codes)}. Nessuna macchina MOD.187 corrispondente nel catalogo skill "
                "matrix (match asset non confermato o codice inesistente). Verifica il codice nel modulo Skill Matrix."
            )
            return _ctx(
                body,
                "tool:skillmatrix:abilitati",
                {"intent": "pool_abilitati", "codici": codes, "row_count": 0},
            )

        soglia = SkillMatrixConfig.get_instance().soglia_operativa_ordinale
        wants_uomo_solo = "uomo solo" in text or "uomo-solo" in text

        # Incrocio assenze SOLO su intento di disponibilità (minimizzazione GDPR):
        # "chi è abilitato su X" da solo non tira dentro le assenze né la categoria.
        wants_disp = _skillmatrix_wants_disponibilita(text)
        target_date = None
        data_lbl = None
        disponibilita_per_anagrafica = None
        disp_ok = False
        if wants_disp:
            from django.utils import timezone as _tz
            target_date = _skillmatrix_target_date(text, _tz.localdate())
            data_lbl = target_date.strftime("%d-%m-%Y")
            try:
                from assenze.availability import disponibilita_per_anagrafica
                disp_ok = True
            except Exception:
                disponibilita_per_anagrafica = None
                disp_ok = False

        sezioni: list[str] = []
        total_rows = 0
        for comp in comps:
            asset = comp.asset
            macchina_label = (asset.asset_tag or comp.competenza_key or str(comp)).strip()
            abil = list(
                AbilitazioneMacchina.objects.filter(asset_id=asset.id, in_lista=True)
                .order_by("-livello", "legacy_anagrafica_id")[:_SKILLMATRIX_MAX_ROWS]
            )
            if not abil:
                sezioni.append(
                    f"Macchina {macchina_label} ({asset.name}): nessuna abilitazione registrata "
                    "(matrice skill non ancora popolata)."
                )
                continue
            names = _skillmatrix_names_by_id([a.legacy_anagrafica_id for a in abil])

            # Disponibilità del giorno (ferie/malattia/permesso) solo se richiesta.
            # Privacy: in chat la causale è limitata alla categoria (_skillmatrix_disp_chat).
            disp_map: dict = {}
            if wants_disp and disponibilita_per_anagrafica is not None:
                try:
                    disp_map = disponibilita_per_anagrafica(
                        [a.legacy_anagrafica_id for a in abil], target_date, target_date)
                except Exception:
                    disp_map = {}
                    disp_ok = False

            righe = []
            n_op = n_assenti = n_dubbi = 0
            for a in abil:
                nome = names.get(int(a.legacy_anagrafica_id)) or f"ID {a.legacy_anagrafica_id}"
                livello = _SKILLMATRIX_LIVELLO_LABEL.get(a.livello, a.livello or "n/d")
                stato = "attiva" if a.stato == AbilitazioneMacchina.STATO_ATTIVA else "sospesa"
                operativa = a.is_operativa(soglia)
                operativo = "si" if operativa else "no"
                revisione = a.prossima_revisione.strftime("%d-%m-%Y") if a.prossima_revisione else "n/d"
                riga = (
                    f"  - {nome}: livello {livello}, stato {stato}, operativo {operativo}, "
                    f"prossima revisione {revisione}"
                )
                if wants_disp:
                    ass = disp_map.get(int(a.legacy_anagrafica_id), [])
                    disp_txt = _skillmatrix_disp_chat(ass)
                    if disp_txt:
                        riga += f" — {disp_txt} il {data_lbl}"
                    if operativa:
                        n_op += 1
                        if any(x.get("stato") == "confermata" for x in ass):
                            n_assenti += 1
                        elif any(x.get("stato") == "pendente" for x in ass):
                            n_dubbi += 1
                righe.append(riga)
                total_rows += 1
            blocco = (
                f"Macchina {macchina_label} ({asset.name}): {len(abil)} abilitati in lista.\n" + "\n".join(righe)
            )
            if wants_disp and disp_ok:
                # Riepilogo in termini di ASSENZE REGISTRATE (non "tutti presenti"):
                # se la fonte assenze non risponde vale il ramo else qui sotto.
                riepilogo = (
                    f"\n  Operativi: {n_op}; assenti (assenze registrate) il {data_lbl}: {n_assenti}"
                )
                if n_dubbi:
                    riepilogo += f" (+{n_dubbi} con richiesta assenza in attesa)"
                blocco += riepilogo + "."
            elif wants_disp:
                blocco += (
                    f"\n  Operativi: {n_op}. Incrocio assenze NON disponibile per il {data_lbl}: "
                    "verifica manualmente le presenze."
                )
            if wants_uomo_solo:
                k = resolver.kpi_uomo_solo(asset)
                blocco += (
                    f"\n  Rischio uomo-solo: {'SI' if k['a_rischio'] else 'no'} "
                    f"({k['n_operativi']} operativi, soglia {k['soglia']})."
                )
            sezioni.append(blocco)
        audit_extra = {"intent": "pool_abilitati", "codici": codes, "row_count": total_rows}
        if wants_disp:
            audit_extra["data"] = data_lbl
        return _ctx("\n".join(sezioni), "tool:skillmatrix:abilitati", audit_extra)

    # --- fallback: spiega cosa si puo' chiedere ---
    body = (
        "Nessun elemento risolvibile nella domanda. Per la Skill Matrix MOD.187 posso indicare: chi e' "
        "abilitato/operativo su una macchina (cita il codice, es. DM11), le macchine scoperte senza operatori "
        "(eventualmente per reparto), la prontezza squadra e il rischio uomo-solo. "
        "Nota: oggi la matrice potrebbe non essere ancora popolata (import in gate)."
    )
    return _ctx(body, "tool:skillmatrix:guida", {"intent": "guida", "row_count": 0})


def _cross_domain_router_context(prompt: str) -> RuntimeContext:
    today = timezone.localdate()
    return RuntimeContext(
        text=(
            "DATI LIVE PORTALE - ROUTER CROSS-DOMINIO\n"
            f"Richiesta trasversale riconosciuta per oggi ({today.strftime('%d-%m-%Y')}).\n"
            "Priorita risposta: 1) sicurezza e compliance personale, incluse notizie obbligatorie, procedure e DPI; "
            "2) scadenze operative; 3) ticket urgenti o aperti; 4) task in ritardo o in scadenza. "
            "Usa solo le sezioni live autorizzate qui sotto, cita le fonti tool:* disponibili e segnala chiaramente "
            "eventuali domini non disponibili invece di inventare dati."
        ),
        sources=("tool:runtime:router",),
        audit={
            "tool": "runtime_router",
            "allowed": True,
            "route": "daily_brief",
            "date": today.isoformat(),
        },
    )


def _cross_domain_contexts(request, prompt: str) -> list[RuntimeContext] | None:
    if not _wants_cross_domain_brief(prompt):
        return None

    today_label = "oggi"
    specs: tuple[tuple[RuntimeTool, str], ...] = (
        (_notizie_context, f"notizie obbligatorie da confermare {today_label}"),
        (_procedure_context, f"mie procedure da leggere scadenze {today_label}"),
        (_dpi_context, f"mie richieste dpi scadenze {today_label}"),
        (_assets_context, f"asset miei scadenze manutenzioni {today_label}"),
        (_ticket_context, f"miei ticket urgenti aperti {today_label}"),
        (_tasks_context, f"task in ritardo scadenze {today_label}"),
    )
    contexts = [_cross_domain_router_context(prompt)]
    for tool, routed_prompt in specs:
        if not tool_consentito(request, tool):
            continue
        context = tool(request, routed_prompt)
        if context.text.strip():
            contexts.append(context)
    return contexts


# ── Tool live Rischi & requisiti per mansione (D.Lgs. 81/08) ──────────────────
# Il "rischio" qui e' DATO STRUTTURATO (FattoreRischio/EsposizioneRischio ->
# DPI/visite/formazione via anagrafica.services.mansionario), NON un PDF DVR.
# Dati ORGANIZZATIVI, nessun dato personale: gating = autenticazione + la stessa
# autorita' della sezione Formazione/Sicurezza HR (_can_view_formazione). Read-only.
_RISCHI_SIGNAL_KEYWORDS = (
    "fattore di rischio", "fattori di rischio", "valutazione dei rischi",
    "valutazione rischi", "esposizione a rischio", "esposizione ai rischi",
    "mansione di rischio", "esposto a rischi", "esposti a rischi", "dvr",
)
_RISCHI_MANSIONE_STOPWORDS = {
    "addetto", "addetta", "operaio", "operaia", "tecnico", "tecnica",
    "responsabile", "generico", "generica", "altro", "altra",
}


def _wants_rischi_context(prompt: str) -> bool:
    text = _norm_text(prompt)
    if any(keyword in text for keyword in _RISCHI_SIGNAL_KEYWORDS):
        return True
    # "a quali rischi e' esposta la mansione X", "che rischi corre il saldatore",
    # "quali DPI/visite/formazione servono per la mansione X".
    if re.search(r"\brisch\w+\b", text) and re.search(
        r"\b(mansion\w*|esposiz\w*|esposto|esposta|saldator\w*|tornitor\w*|manutentor\w*)\b", text
    ):
        return True
    return False


def _match_mansioni(prompt: str) -> list[tuple[str, dict]]:
    """Mansioni attive il cui nome (o un token distintivo >=6) compare nel prompt.

    Ritorna [(nome, requisiti)] risolvendo i requisiti (diretti + ereditati dai
    fattori di rischio) con anagrafica.services.mansionario.
    """
    from anagrafica.models import Mansione
    from anagrafica.services import mansionario

    norm = _norm_text(prompt)
    nomi_match: list[str] = []
    for nome in Mansione.objects.filter(is_active=True).values_list("nome", flat=True):
        n = _norm_text(nome)
        if not n:
            continue
        if n in norm:
            nomi_match.append(nome)
            continue
        toks = [
            t for t in re.split(r"[^a-zà-ÿ0-9]+", n)
            if len(t) >= 6 and t not in _RISCHI_MANSIONE_STOPWORDS
        ]
        if any(re.search(rf"\b{re.escape(t)}", norm) for t in toks):
            nomi_match.append(nome)
        if len(nomi_match) >= 8:
            break
    if not nomi_match:
        return []
    reqs = mansionario.requisiti_per_nome(nomi_match)
    return [
        (nome, reqs.get(nome.strip().casefold(), mansionario.requisiti_vuoti()))
        for nome in nomi_match
    ]


def _rischi_build_context(prompt: str) -> RuntimeContext:
    from anagrafica.models import Mansione

    header = "DATI LIVE PORTALE - RISCHI & REQUISITI PER MANSIONE (D.Lgs. 81/08)"
    instruction = (
        "ISTRUZIONE RISPOSTA: usa esclusivamente i dati elencati. Sono dati ORGANIZZATIVI "
        "(mansione -> fattori di rischio -> DPI / visite mediche / formazione), NON dati "
        "personali: non citare nominativi. Se la mansione non risulta o non ha esposizioni "
        "registrate, dillo e invita ad aprire la sezione Formazione/Rischi."
    )

    def _ctx(body: str, source: str, audit_extra: dict) -> RuntimeContext:
        audit = {"tool": "rischi_mansione", "allowed": True}
        audit.update(audit_extra)
        return RuntimeContext(text=f"{header}\n{instruction}\n{body}", sources=(source,), audit=audit)

    matched = _match_mansioni(prompt)
    if not matched:
        nomi = list(
            Mansione.objects.filter(is_active=True).order_by("nome").values_list("nome", flat=True)[:40]
        )
        if not nomi:
            return _ctx("Nessuna mansione attiva configurata in anagrafica.", "tool:rischi:vuoto", {"rows": 0})
        body = (
            "Mansione non riconosciuta nella domanda. Mansioni disponibili: "
            + ", ".join(nomi)
            + ". Chiedi indicandone una."
        )
        return _ctx(body, "tool:rischi:mansione-non-trovata", {"rows": 0, "available": len(nomi)})

    lines: list[str] = []
    for nome, req in matched[:5]:
        fattori = req.get("fattori") or []
        dpi = req.get("dpi") or []
        visite = req.get("visite") or []
        corsi = req.get("corsi") or []
        if not (fattori or dpi or visite or corsi):
            lines.append(f"- Mansione '{nome}': nessuna esposizione o requisito registrato.")
            continue
        fatt_txt = "; ".join(
            f"{f.codice} {f.nome} ({f.get_categoria_display()})" for f in fattori
        ) or "nessuno"
        dpi_txt = ", ".join(str(d) for d in dpi) or "nessuno"
        vis_txt = ", ".join(str(v) for v in visite) or "nessuna"
        cor_txt = ", ".join(str(c) for c in corsi) or "nessuna"
        lines.append(
            f"- Mansione '{nome}':\n"
            f"    fattori di rischio: {fatt_txt}\n"
            f"    DPI richiesti: {dpi_txt}\n"
            f"    visite mediche: {vis_txt}\n"
            f"    formazione: {cor_txt}"
        )
    body = "Rischi e requisiti per mansione (D.Lgs. 81/08):\n" + "\n".join(lines)
    return _ctx(body, "tool:rischi:mansione", {"rows": len(matched)})


def _rischi_mansione_context(request, prompt: str) -> RuntimeContext:
    if not _should_run(request, "rischi_mansione", _wants_rischi_context(prompt)):
        return RuntimeContext()

    header = "DATI LIVE PORTALE - RISCHI & REQUISITI PER MANSIONE (D.Lgs. 81/08)"

    # GATE 1 — autenticazione.
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return RuntimeContext(
            text=f"{header}\nEsito autorizzazione: negato (utente non autenticato).",
            sources=("tool:rischi:accesso-negato",),
            audit={"tool": "rischi_mansione", "allowed": False, "reason": "anonymous"},
        )

    # GATE 2 — ACL: stessa autorita' della sezione Formazione/Sicurezza HR.
    try:
        from anagrafica.views import _can_view_formazione
    except Exception:
        return RuntimeContext(
            text=f"{header}\nEsito: tool non disponibile (modulo Formazione assente).",
            sources=("tool:rischi:non-disponibile",),
            audit={"tool": "rischi_mansione", "allowed": False, "reason": "module_unavailable"},
        )
    if not _can_view_formazione(request):
        return RuntimeContext(
            text=(
                f"{header}\nEsito autorizzazione: negato. Manca il permesso di visualizzazione "
                "della sezione Formazione/Sicurezza HR; invita ad aprire il modulo o a chiedere l'abilitazione."
            ),
            sources=("tool:rischi:accesso-negato",),
            audit={"tool": "rischi_mansione", "allowed": False, "reason": "missing_formazione_view"},
        )

    return _rischi_build_context(prompt)


from .tool_report import report_dati_context as _report_dati_context  # noqa: E402

RUNTIME_TOOLS: tuple[RuntimeTool, ...] = (
    _absence_context,
    _module_catalog_context,
    _permessi_context,
    _spiega_stato_context,
    _ticket_context,
    _tasks_context,
    _assets_context,
    _carichi_context,
    _contatori_context,
    _soc_context,
    _dpi_context,
    _anagrafica_context,
    _skillmatrix_context,
    _anomalie_context,
    _suggestion_context,
    _schede_sicurezza_context,
    _procedure_context,
    _notizie_context,
    _sicurezza_context,
    _rischi_mansione_context,
    _report_dati_context,
    _mia_formazione_context,
    _unavailable_domain_context,
)

# Tool di dati -> moduli del sistema dei permessi (core.permessi). Con i ruoli
# attivi un tool gira solo se la persona puo' «vedere» almeno uno dei suoi
# moduli: il chatbot non legge dati di moduli che l'utente non vede. I tool
# senza voce (catalogo moduli, permessi, dominio non disponibile) non leggono
# dati di modulo. Il test core.tests_permessi controlla che la mappa copra
# tutti i tool di RUNTIME_TOOLS.
TOOL_MODULI: dict[RuntimeTool, tuple[str, ...]] = {
    _absence_context: ("assenze",),
    _ticket_context: ("ticket_it", "ticket_manutenzione"),
    _tasks_context: ("kickoff",),
    _assets_context: ("assets",),
    _carichi_context: ("carichi_macchina",),
    _contatori_context: ("contatori",),
    _soc_context: ("soc",),
    _dpi_context: ("dpi",),
    _anagrafica_context: ("anagrafica",),
    _skillmatrix_context: ("anagrafica",),
    _anomalie_context: ("anomalie",),
    _suggestion_context: ("suggestion_corner",),
    _schede_sicurezza_context: ("schede_sicurezza",),
    _procedure_context: ("procedure",),
    _notizie_context: ("notizie",),
    _sicurezza_context: ("diario_preposto", "rilevazione_incidenti"),
    _rischi_mansione_context: ("formazione",),
    _report_dati_context: ("anagrafica",),
}
TOOL_SENZA_DATI_DI_MODULO = (
    _module_catalog_context, _permessi_context, _spiega_stato_context, _unavailable_domain_context,
    _mia_formazione_context,  # solo i dati della persona stessa, come «La mia scheda»
)


def tool_consentito(request, tool: RuntimeTool) -> bool:
    """Il tool puo' leggere dati per questa persona? Regole storiche se i ruoli sono spenti."""
    from core.permessi import puo_fare, sistema_ruoli_attivo

    if not sistema_ruoli_attivo():
        return True
    moduli = TOOL_MODULI.get(tool)
    if not moduli:
        return True
    return any(puo_fare(request, modulo, "vedere") for modulo in moduli)


def _runtime_context_priority(context: RuntimeContext) -> int:
    tool = str((context.audit or {}).get("tool") or "")
    if tool in _RUNTIME_PRIORITY_BY_TOOL:
        return _RUNTIME_PRIORITY_BY_TOOL[tool]
    for source in context.sources:
        if source.startswith("tool:sicurezza"):
            return 10
        if source.startswith("tool:notizie"):
            return 20
        if source.startswith("tool:procedure_refresh"):
            return 30
        if source.startswith("tool:dpi"):
            return 40
        if source.startswith("tool:assets"):
            return 50
        if source.startswith("tool:tickets"):
            return 60
        if source.startswith("tool:tasks"):
            return 70
    return 999


def _limit_runtime_text(
    text: str,
    max_chars: int = RUNTIME_CONTEXT_MAX_CHARS,
    max_lines: int = RUNTIME_CONTEXT_MAX_LINES,
) -> tuple[str, bool]:
    lines = text.splitlines()
    truncated = len(text) > max_chars or len(lines) > max_lines
    if not truncated:
        return text, False
    text = "\n".join(lines[:max_lines])
    marker = "\n\n[Contesto runtime troncato: aprire il modulo specifico per il dettaglio completo.]"
    if max_chars <= len(marker):
        return marker[-max_chars:], True
    return text[: max_chars - len(marker)].rstrip() + marker, True


def _merge_contexts(contexts: list[RuntimeContext]) -> RuntimeContext:
    active = [context for context in contexts if context.text.strip()]
    if not active:
        return RuntimeContext()
    active = sorted(active, key=_runtime_context_priority)
    sources: list[str] = []
    audit_tools: list[dict[str, Any]] = []
    for context in active:
        for source in context.sources:
            if source not in sources:
                sources.append(source)
        if context.audit:
            audit_tools.append(context.audit)
    raw_text = "\n\n---\n\n".join(context.text.strip() for context in active)
    max_chars = int(getattr(settings, "AI_RUNTIME_CONTEXT_MAX_CHARS", RUNTIME_CONTEXT_MAX_CHARS) or RUNTIME_CONTEXT_MAX_CHARS)
    max_lines = int(getattr(settings, "AI_RUNTIME_CONTEXT_MAX_LINES", RUNTIME_CONTEXT_MAX_LINES) or RUNTIME_CONTEXT_MAX_LINES)
    text, truncated = _limit_runtime_text(raw_text, max_chars, max_lines)
    return RuntimeContext(
        text=text,
        sources=tuple(sources),
        audit={
            "tools": audit_tools,
            "tool_count": len(audit_tools),
            "context_chars": len(text),
            "context_lines": len(text.splitlines()),
            "truncated": truncated,
            "max_chars": max_chars,
            "max_lines": max_lines,
        },
    )


def _enrich_prompt_with_history(prompt: str, history: Any) -> str:
    """Arricchisce il prompt con gli ultimi messaggi utente della history.

    Serve a rilevare il dominio della conversazione anche per follow-up brevi
    come "sono molti di più!" che non contengono keyword operative.
    """
    if not isinstance(history, list) or not history:
        return prompt
    recent_user: list[str] = []
    for item in history[-4:]:
        if not isinstance(item, dict):
            continue
        if str(item.get("role") or "").strip().lower() != "user":
            continue
        content = str(item.get("content") or "").strip()
        if content:
            recent_user.append(content)
    if not recent_user:
        return prompt
    context_text = " ".join(recent_user[-2:])
    return f"{context_text} {prompt}"


# ── Routing semantico dei tool (embeddings) ────────────────────────────────
# Additivo alle keyword: un dominio si attiva se il suo gate keyword scatta
# (precisione) OPPURE se e' semanticamente vicino alla domanda (recall su frasi
# fuori vocabolario). Fail-safe: se gli embeddings non sono disponibili il
# comportamento e' identico a oggi (solo keyword). Soglia/margine calibrati su
# nomic-embed-text (vedi AI_TOOL_ROUTING_*); con un altro modello vanno ritarati.
_DOMAIN_ROUTING_SEEDS: dict[str, tuple[str, ...]] = {
    "absence": (
        "chi e' assente oggi o domani",
        "elenco delle assenze della settimana",
        "chi e' in ferie o malattia in questo periodo",
        "chi non e' al lavoro questa settimana",
    ),
    "modules": (
        "quali moduli e funzioni posso usare nel portale",
        "cosa posso fare nel portale",
        "dove trovo una sezione o una funzione",
    ),
    "tickets": (
        "ticket di assistenza aperti o urgenti",
        "richieste di supporto IT o manutenzione",
        "guasti e problemi segnalati",
        "stato delle mie richieste di assistenza",
    ),
    "tasks": (
        "task e attivita' in ritardo o in scadenza",
        "scadenze dei progetti e kick-off",
        "attivita' assegnate da completare",
    ),
    "assets": (
        "stato degli asset e delle attrezzature aziendali",
        "manutenzioni e verifiche periodiche dei macchinari",
        "attrezzature in riparazione o fuori servizio",
        "asset assegnati a una persona o reparto",
    ),
    "carichi": (
        "carico e saturazione delle macchine in officina",
        "quanto e' satura una macchina questa settimana",
        "capacita e occupazione dei centri di lavoro",
        "carico di lavoro per reparto di produzione",
        "quali macchine sono libere o hanno capacita disponibile",
        "quali macchine sono sovraccariche o sono colli di bottiglia",
    ),
    "contatori": (
        "consumo di stampe e copie delle multifunzione",
        "classifica dei reparti per volume di stampa",
        "andamento dei contatori delle stampanti per trimestre",
        "ripartizione bianco e nero e colore delle fotocopie",
        "stato delle rilevazioni dei contatori mfc",
    ),
    "soc": (
        "quanti alert di sicurezza aperti o critici ci sono",
        "stato del security center e delle minacce informatiche",
        "vulnerabilita e CVE critiche aperte da rimediare",
        "ticket di remediation di sicurezza IT aperti",
        "report di sicurezza WatchGuard Defender endpoint ingeriti",
    ),
    "dpi": (
        "dispositivi di protezione individuale in scadenza",
        "consegne e richieste di DPI",
        "guanti elmetti scarpe antinfortunistiche da consegnare",
    ),
    "anagrafica": (
        "elenco dei dipendenti e dati anagrafici aziendali",
        "ferie residue accumulate o rimanenti dei dipendenti",
        "quante ore di ferie permessi o ROL ha un dipendente",
        "classifica dei dipendenti per ferie o permessi maturati",
        "saldo ratei ferie permessi ex festivita",
        "quanto tempo libero o quante ferie mi restano da prendere",
        "giorni di ferie o permessi ancora da godere quest'anno",
    ),
    "skillmatrix": (
        "chi e' abilitato a usare una macchina",
        "chi puo' operare o sostituire su un asset o macchina",
        "operatori abilitati per reparto nella skill matrix",
        "livello di abilitazione di un operatore skill matrix MOD.187",
        "macchine scoperte senza operatori abilitati",
    ),
    "rischi_mansione": (
        "a quali rischi e' esposta una mansione",
        "fattori di rischio della mansione (chimico, fisico, rumore, MMC)",
        "quali DPI servono per una mansione",
        "valutazione dei rischi e requisiti di una mansione",
        "sorveglianza sanitaria e formazione obbligatoria per mansione",
    ),
    "anomalie": (
        "anomalie e non conformita' di produzione aperte",
        "segnalazioni RDC e pezzi recuperati",
        "stato delle anomalie in lavorazione",
    ),
    "suggestioni": (
        "stato delle segnalazioni suggestion corner SMS",
        "a che punto e' il ciclo PDCA dei suggerimenti di miglioramento",
        "quante segnalazioni SMS aperte o chiuse per reparto",
        "suggerimenti con DO o CHECK scaduti o in ritardo",
    ),
    "schede_sicurezza": (
        "scheda di sicurezza corrente di un prodotto chimico",
        "quali schede di sicurezza sono scadute o da rivedere",
        "versione e classificazione CLP della scheda di un prodotto",
        "quante prese visione ha la scheda di sicurezza di un prodotto",
    ),
    "procedure": (
        "procedure e documenti da leggere e confermare",
        "quiz e campagne di formazione da completare",
        "prese visione delle procedure",
    ),
    "notizie": (
        "notizie e comunicazioni aziendali da leggere",
        "comunicazioni obbligatorie da confermare",
    ),
    "sicurezza": (
        "indicatori di sicurezza near miss e incidenti",
        "diario del preposto e rilevazione incidenti",
        "infortuni e quasi infortuni segnalati",
    ),
}

_ROUTING_SEED_CACHE: dict[str, Any] = {"model": "", "vectors": None}


def _domain_seed_vectors() -> dict[str, list[list[float]]] | None:
    """Embeddings (cache di processo) delle frasi-seme per ogni dominio."""
    from . import services

    # Guard sul retrieval semantico REALE, non sul solo OLLAMA_EMBED_MODEL: con backend
    # "openai" (TEI) o "fastembed" il modello vive in RAG_EMBED_OPENAI_MODEL /
    # RAG_EMBED_FASTEMBED_MODEL e OLLAMA_EMBED_MODEL puo' essere vuoto -> col vecchio
    # check il routing semantico si spegneva in silenzio. La chiave di cache usa il
    # modello EFFETTIVO cosi' un cambio modello (es. nomic -> bge-m3) la invalida.
    if not services.embeddings_enabled():
        return None
    model = services._effective_embed_model()
    if not model:
        return None
    cached = _ROUTING_SEED_CACHE.get("vectors")
    if cached is not None and _ROUTING_SEED_CACHE.get("model") == model:
        return cached

    flat: list[str] = []
    domains: list[str] = []
    for domain, phrases in _DOMAIN_ROUTING_SEEDS.items():
        for phrase in phrases:
            domains.append(domain)
            flat.append(phrase)
    vectors = services.embed_texts(flat)
    if not vectors or len(vectors) != len(flat):
        return None
    by_domain: dict[str, list[list[float]]] = {}
    for domain, vector in zip(domains, vectors):
        by_domain.setdefault(domain, []).append(vector)
    _ROUTING_SEED_CACHE.update({"model": model, "vectors": by_domain})
    return by_domain


def _rank_domains(prompt: str) -> list[tuple[str, float]]:
    """Domini ordinati per similarita' semantica con la domanda.

    Lista vuota se il routing e' disabilitato o gli embeddings non sono
    disponibili (-> si usa solo il gate keyword).
    """
    if not bool(getattr(settings, "AI_TOOL_ROUTING_ENABLED", True)):
        return []
    from . import services

    if not services.embeddings_enabled():
        return []
    text = (prompt or "").strip()
    if len(text) < 4:
        return []
    seeds = _domain_seed_vectors()
    if not seeds:
        return []
    # Timeout breve: il routing non deve sommare il timeout pieno degli embeddings
    # alla latenza della chat se l'endpoint e' lento/giu' (degrada a keyword-only).
    routing_timeout = int(getattr(settings, "AI_TOOL_ROUTING_EMBED_TIMEOUT_SECONDS", 6) or 6)
    query_vec = services.embed_query(text, timeout=routing_timeout)
    if not query_vec:
        return []
    return sorted(
        (
            (domain, max((services.cosine_similarity(query_vec, vec) for vec in vectors), default=0.0))
            for domain, vectors in seeds.items()
        ),
        key=lambda kv: kv[1],
        reverse=True,
    )


def _active_from_ranked(ranked: list[tuple[str, float]]) -> set[str]:
    """Applica soglia + margine dal top + top-K al ranking dei domini."""
    if not ranked:
        return set()
    threshold = float(getattr(settings, "AI_TOOL_ROUTING_THRESHOLD", 0.70) or 0.70)
    margin = float(getattr(settings, "AI_TOOL_ROUTING_MARGIN", 0.04) or 0.0)
    top_k = max(1, int(getattr(settings, "AI_TOOL_ROUTING_TOP_K", 2) or 2))
    top_score = ranked[0][1]
    if top_score < threshold:
        return set()
    return {
        domain
        for domain, score in ranked[:top_k]
        if score >= threshold and score >= top_score - margin
    }


def _semantic_active_domains(prompt: str) -> set[str]:
    """Domini semanticamente pertinenti alla domanda (soglia + margine dal top)."""
    return _active_from_ranked(_rank_domains(prompt))


def _should_run(request, domain_key: str, keyword_hit: bool) -> bool:
    """Un tool gira se il suo gate keyword scatta o se il dominio e' semanticamente attivo."""
    if keyword_hit:
        return True
    active = getattr(request, "ai_active_domains", None)
    return bool(active) and domain_key in active


def build_runtime_context(request, prompt: str, history: Any = None) -> RuntimeContext:
    enriched = _enrich_prompt_with_history(prompt, history)
    # Il prompt GREZZO (senza history) serve ai tool per estrarre le entita' della
    # domanda CORRENTE senza ereditare codici/nomi dai turni precedenti: lo storico
    # alimenta solo il gate di dominio, non la selezione dell'intento operativo.
    try:
        request.ai_prompt_raw = prompt
    except Exception:
        pass
    try:
        ranked = _rank_domains(enriched)
        active = _active_from_ranked(ranked)
    except Exception:
        ranked, active = [], set()
    request.ai_active_domains = active

    contexts = _cross_domain_contexts(request, enriched)
    if contexts is None:
        contexts = []
        for tool in RUNTIME_TOOLS:
            if not tool_consentito(request, tool):
                continue
            context = tool(request, enriched)
            if context.text.strip():
                contexts.append(context)
    else:
        unavailable_context = _unavailable_domain_context(request, enriched)
        if unavailable_context.text.strip():
            contexts.append(unavailable_context)

    # Barriera di dominio Skill Matrix: se la domanda riguarda l'abilitazione/idoneita'
    # di una persona su una macchina ma NESSUN tool live governato ha prodotto un contesto
    # skillmatrix, non lasciare che il RAG risponda dai documenti (allucinazione + bypass
    # ACL/privacy). Un ramo gated del tool (accesso-negato/in-revisione) conta come risposta
    # e sopprime gia' il RAG: in quel caso la barriera non serve.
    if _skillmatrix_domain_guard(enriched) and not any(
        source.startswith("tool:skillmatrix") for ctx in contexts for source in ctx.sources
    ):
        contexts.append(_skillmatrix_guardrail_context())

    result = _merge_contexts(contexts)
    routing_audit = {
        "enabled": bool(ranked),
        "active": sorted(active),
        "scores": {domain: round(score, 3) for domain, score in ranked[:5]},
    }
    return replace(result, audit={**(result.audit or {}), "routing": routing_audit})
