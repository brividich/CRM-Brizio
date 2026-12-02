"""Flussi dell'archivio: in quale file finisce ogni riga e quanto ci resta (Garante AdS §4.5, GDPR art. 5).

Il raccoglitore classifica ogni riga **prima** di scriverla (:func:`classifica`) e la scrive nel file del
giorno del suo flusso, con catena e sigillo propri. L'ordine delle regole conta:

1. consultazioni del registro (righe scritte dal portale) → ``consultazioni``;
2. file, stampe, USB → ``riservati``, anche se li fa un amministratore (R12);
3. un account privilegiato in AD o nell'elenco degli amministratori di sistema, o un accesso amministrativo
   per natura (console di un apparato, ``sa`` di SQL Server, amministratore del portale) → ``ads``;
4. operazioni amministrative (account, gruppi, servizi, audit, registro cancellato, configurazioni) → ``ads``;
5. syslog senza un account riconosciuto → ``apparati``;
6. tutto il resto (accessi, uscite, tentativi falliti degli utenti) → ``accessi``.

I file scritti prima dei flussi (senza cartella del flusso) sono il flusso storico ``tutto``: restano
leggibili e verificabili e si cancellano con la conservazione più lunga dei flussi di dati.

La conservazione di ogni flusso si sceglie in Impostazioni, mai sotto il suo minimo: per ``ads`` il
minimo di 6 mesi è quello del Garante e non si può ridurre.
"""
from __future__ import annotations

from dataclasses import dataclass

TUTTO = "tutto"
ADS = "ads"
ACCESSI = "accessi"
RISERVATI = "riservati"
APPARATI = "apparati"
CONSULTAZIONI = "consultazioni"


@dataclass(frozen=True)
class Flusso:
    codice: str
    etichetta: str
    contenuto: str
    finalita: str
    campo: str  # campo di Impostazioni con i mesi di conservazione
    predefinito: int
    minimo: int
    base: str = ""  # base giuridica proposta, per la scheda del registro dei trattamenti (R16)


FLUSSI: dict[str, Flusso] = {f.codice: f for f in (
    Flusso(ADS, "Amministratori", "eventi degli account privilegiati o con nomina AdS, operazioni amministrative",
           "Garante AdS, sicurezza", "conservazione_mesi", 12, 6,
           "Obbligo legale: provvedimento del Garante 27/11/2008 (art. 6.1.c GDPR); sicurezza (art. 32)"),
    Flusso(ACCESSI, "Accessi", "accessi, uscite e tentativi falliti degli utenti non AdS",
           "Sicurezza (ISO 27001 A.8.15/16)", "conservazione_accessi_mesi", 6, 1,
           "Legittimo interesse alla sicurezza dei sistemi (art. 6.1.f e art. 32 GDPR)"),
    Flusso(RISERVATI, "Riservati", "file, stampe, USB (solo dopo la conferma art. 4 L. 300/1970)",
           "Indagine su un furto rilevato", "conservazione_riservati_mesi", 3, 1,
           "Legittimo interesse (art. 6.1.f GDPR), con accordo o autorizzazione ex art. 4 L. 300/1970"),
    Flusso(APPARATI, "Apparati", "syslog di apparati senza un account riconosciuto",
           "Sicurezza", "conservazione_apparati_mesi", 3, 1,
           "Legittimo interesse alla sicurezza dei sistemi (art. 32 GDPR)"),
    Flusso(CONSULTAZIONI, "Consultazioni", "chi ha consultato, esportato o configurato il registro",
           "Controllo sui controllori", "conservazione_consultazioni_mesi", 24, 12,
           "Responsabilizzazione del titolare (artt. 5.2 e 24 GDPR)"),
)}
CODICI = tuple(FLUSSI)  # i flussi in cui si scrive oggi
TUTTI = (TUTTO,) + CODICI  # anche lo storico, per leggere, verificare, copiare, conservare
DI_DATI = (ADS, ACCESSI, RISERVATI, APPARATI)  # i flussi che lo storico «tutto» conteneva
MASSIMO_MESI = 120

ETICHETTE = {TUTTO: "Storico (prima dei flussi)", **{c: f.etichetta for c, f in FLUSSI.items()}}

# Operazioni amministrative: vanno nel flusso degli amministratori chiunque le faccia.
CATEGORIE_ADS = frozenset({
    "accesso_privilegiato", "account_creato", "account_eliminato", "account_modificato", "gruppo_privilegiato",
    "gruppo_modificato", "registro_cancellato", "registro_svuotato", "audit_modificato", "servizio_installato",
    "attivita_pianificata", "ora_modificata", "avvio_arresto", "configurazione", "comando_privilegiato",
    # PROGETTO §4: Active Directory, GPO, criteri del dominio, credenziali di un amministratore, Microsoft 365, portale
    "oggetto_ad", "gpo_modificata", "criteri_dominio", "credenziali_esplicite", "m365_criteri", "m365_amministrazione",
    "hub_amministrazione",
})
# Campi degli eventi Windows che portano un account (anche se la riga non entra nel catalogo).
CAMPI_ACCOUNT = ("TargetUserName", "SubjectUserName", "AccountName", "TargetOutboundUserName")
# Eventi grezzi su file, stampe e USB (anche quando il catalogo non li indicizza).
_EVENTI_FILE = (4663, 4670)


def nome_breve(account: str) -> str:
    return (account or "").split("\\")[-1].split("@")[0].strip().lower()


def _riservato_grezzo(dati: dict) -> bool:
    eid, prov = dati.get("id"), (dati.get("prov") or "").lower()
    return eid in _EVENTI_FILE or eid == 6416 or (eid == 307 and "printservice" in prov) or (eid == 1006 and "partition" in prov)


def classifica(dati: dict, idx, privilegiati, *, syslog: bool) -> str:
    """Il flusso di una riga. ``idx`` = voce del catalogo (``regole.Indice``) o None se la riga resta solo in archivio.

    ``privilegiati``: nomi brevi minuscoli degli account privilegiati e degli account degli AdS nominati.
    """
    from . import regole

    if dati.get("flusso") == CONSULTAZIONI:
        return CONSULTAZIONI
    nomi = set()
    if idx is not None:
        nomi.update((idx.account, idx.account_target))
    if not syslog:
        x = dati.get("dati") or {}
        nomi.update(str(x.get(c) or "") for c in CAMPI_ACCOUNT)
    nomi = {nome_breve(n) for n in nomi} - {"", "-"}
    categoria = idx.categoria if idx is not None else ""
    # File, stampe e USB vanno nei «riservati» anche se li fa un amministratore (R12): durata e accesso
    # sono quelli dei dati riservati, non quelli delle attività amministrative.
    if categoria in regole.CATEGORIE_RISERVATE or (not syslog and _riservato_grezzo(dati)):
        return RISERVATI
    if privilegiati and nomi & set(privilegiati):
        return ADS
    if idx is not None and getattr(idx, "amministrativo", False):
        return ADS  # console di un apparato, sa di SQL Server, amministratore del portale
    if categoria in CATEGORIE_ADS:
        return ADS
    if syslog and not (idx is not None and idx.account):
        return APPARATI
    return ACCESSI


def mesi(flusso: str, imp=None) -> int:
    """Mesi di conservazione del flusso, mai sotto il minimo. Lo storico tiene la durata più lunga dei flussi di dati."""
    if imp is None:
        from .models import Impostazioni

        imp = Impostazioni.corrente()
    if flusso == TUTTO:
        return max(mesi(c, imp) for c in DI_DATI)
    f = FLUSSI[flusso]
    try:
        valore = int(getattr(imp, f.campo, None) or f.predefinito)
    except (TypeError, ValueError):
        valore = f.predefinito
    return min(MASSIMO_MESI, max(f.minimo, valore))


def limite(flusso: str, oggi, imp=None):
    """Primo giorno da tenere: i giorni prima sono oltre la conservazione del flusso."""
    from datetime import timedelta

    from dateutil.relativedelta import relativedelta

    # Mesi di calendario e un giorno di margine: il giorno più vecchio tenuto ha sempre compiuto
    # tutti i mesi scelti anche nelle sue ultime ore (Garante: «non inferiore a sei mesi»).
    return oggi - relativedelta(months=mesi(flusso, imp)) - timedelta(days=1)


def tabella(imp=None) -> list[dict]:
    """Flussi con contenuto, finalità e conservazione (per la pagina dell'archivio e Conformità)."""
    if imp is None:
        from .models import Impostazioni

        imp = Impostazioni.corrente()
    return [{"codice": c, "etichetta": f.etichetta, "contenuto": f.contenuto, "finalita": f.finalita,
             "mesi": mesi(c, imp), "minimo": f.minimo, "predefinito": f.predefinito,
             "base": f.base} for c, f in FLUSSI.items()]
