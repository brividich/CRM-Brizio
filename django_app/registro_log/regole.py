"""Riconoscimento degli eventi importanti: registro eventi di Windows e syslog.

Tutto ciò che arriva finisce nell'archivio; qui si decide cosa entra anche nell'indice
(:class:`~registro_log.models.EventoRegistro`) e con quale etichetta in italiano.
Le funzioni sono pure (niente database) per poterle provare con esempi sintetici.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from datetime import timezone as dt_timezone

from django.utils import timezone
from django.utils.dateparse import parse_datetime

# (etichetta per le persone, gravità di partenza)
CATEGORIE: dict[str, tuple[str, str]] = {
    "accesso": ("Accesso", "info"),
    "accesso_privilegiato": ("Accesso con privilegi di amministratore", "info"),
    "accesso_fallito": ("Accesso non riuscito", "warning"),
    "uscita": ("Uscita", "info"),
    "account_bloccato": ("Account bloccato per troppi tentativi", "warning"),
    "account_creato": ("Account creato", "warning"),
    "account_eliminato": ("Account eliminato", "warning"),
    "account_modificato": ("Account modificato", "info"),
    "gruppo_privilegiato": ("Aggiunta a un gruppo di amministratori", "high"),
    "gruppo_modificato": ("Modifica di un gruppo", "info"),
    "registro_cancellato": ("Registro eventi cancellato", "high"),
    "audit_modificato": ("Criteri di registrazione (audit) modificati", "high"),
    "servizio_installato": ("Servizio installato", "warning"),
    "attivita_pianificata": ("Attività pianificata creata", "warning"),
    "ora_modificata": ("Orologio di sistema cambiato", "warning"),
    "avvio_arresto": ("Avvio o arresto del sistema", "info"),
    "configurazione": ("Configurazione dell'apparato modificata", "warning"),
    "comando_privilegiato": ("Comando eseguito come amministratore", "info"),
    "file_letto": ("File aperto", "info"),
    "file_modificato": ("File modificato", "info"),
    "file_eliminato": ("File eliminato", "info"),
    "file_permessi": ("Permessi di un file o di una cartella cambiati", "info"),
    "stampa": ("Documento stampato", "info"),
    "usb_collegato": ("Dispositivo USB collegato", "info"),
    "usb_file_scritto": ("File copiato o scritto su un'unità rimovibile", "info"),
    "usb_file_letto": ("File aperto da un'unità rimovibile", "info"),
    "usb_file_eliminato": ("File eliminato da un'unità rimovibile", "info"),
    "registro_svuotato": ("Registro svuotato da un raccoglitore autorizzato", "info"),
    # PROGETTO §4: fonti ed eventi nuovi
    "share_negata": ("Accesso a una cartella condivisa negato", "warning"),
    "oggetto_ad": ("Oggetto di Active Directory creato, modificato o eliminato", "info"),
    "gpo_modificata": ("Criterio di gruppo (GPO) creato, modificato o eliminato", "warning"),
    "criteri_dominio": ("Criteri del dominio cambiati (password, blocco, Kerberos)", "high"),
    "credenziali_esplicite": ("Credenziali di un amministratore usate esplicitamente", "warning"),
    "accesso_insolito": ("Accesso da un Paese mai visto per l'account", "warning"),
    "m365_criteri": ("Criteri di Microsoft 365 modificati", "warning"),
    "m365_amministrazione": ("Operazione amministrativa in Microsoft 365", "info"),
    "hub_amministrazione": ("Operazione amministrativa nel portale NOVICROM HUB", "info"),
    # Firewall WatchGuard Firebox (regole_firebox.py): sicurezza della rete, VPN, collegamenti, licenze
    "fw_intrusione": ("Intrusione rilevata dall'IPS del firewall", "warning"),
    "fw_virus": ("Virus o malware fermato dal firewall", "high"),
    "fw_apt": ("Minaccia avanzata rilevata da APT Blocker", "high"),
    "fw_botnet": ("Traffico verso una botnet bloccato dal firewall", "high"),
    "fw_reputazione": ("Sito con cattiva reputazione bloccato dal firewall", "info"),
    "fw_dnswatch": ("Dominio pericoloso bloccato da DNSWatch", "warning"),
    "fw_attacco": ("Attacco di rete respinto dal firewall (flood, scansione, spoofing)", "warning"),
    "fw_host_bloccato": ("Indirizzo bloccato temporaneamente dal firewall", "info"),
    "vpn_tunnel": ("Tunnel VPN tra sedi: cambio di stato o errore", "warning"),
    "fw_wan": ("Collegamento internet o interfaccia del firewall: cambio di stato", "warning"),
    "fw_cluster": ("Cluster del firewall: cambio di ruolo o failover", "warning"),
    "fw_licenza": ("Licenza o certificato del firewall scaduto o in scadenza", "warning"),
}
# Le categorie del firewall, nell'ordine in cui le mostra la sezione «Firewall e VPN».
CATEGORIE_FIREWALL = ("fw_intrusione", "fw_virus", "fw_apt", "fw_botnet", "fw_dnswatch", "fw_reputazione", "fw_attacco",
                      "fw_host_bloccato", "vpn_tunnel", "fw_wan", "fw_cluster", "fw_licenza")
# Eventi sull'attività delle persone: archiviati e indicizzati, ma visibili solo dentro un'indagine motivata.
CATEGORIE_RISERVATE = ("file_letto", "file_modificato", "file_eliminato", "file_permessi", "stampa", "usb_collegato",
                       "usb_file_scritto", "usb_file_letto", "usb_file_eliminato")

# Gruppi i cui membri sono amministratori (nomi in inglese e italiano dei gruppi predefiniti).
GRUPPI_PRIVILEGIATI = {
    "domain admins", "enterprise admins", "schema admins", "administrators", "account operators",
    "backup operators", "server operators", "print operators", "dnsadmins", "group policy creator owners",
    "key admins", "enterprise key admins", "hyper-v administrators", "esx admins",
    "admins. del dominio", "administrators dell'organizzazione", "admins. schema",
    "operatori account", "operatori di backup", "operatori server", "operatori di stampa",
    "proprietari autori criteri di gruppo",
}

ACCOUNT_DI_SISTEMA = {"system", "sistema", "local service", "network service", "anonymous logon", "-", "",
                      "servizio locale", "servizio di rete", "accesso anonimo", "iusr", "defaultapppool"}
# Domini degli account di Windows e di IIS che non sono persone (anche nella versione italiana di Windows).
DOMINI_DI_SISTEMA = {"nt authority", "autorità nt", "autorita nt", "iis apppool", "nt service", "window manager",
                     "font driver host"}

TIPI_ACCESSO = {
    "2": "Interattivo (alla console)", "3": "Di rete", "4": "Processo pianificato", "5": "Servizio",
    "7": "Sblocco della sessione", "8": "Di rete (password in chiaro)", "9": "Nuove credenziali",
    "10": "Desktop remoto", "11": "Interattivo (credenziali in cache)",
}
ACCESSI_INTERATTIVI = {"2", "7", "10", "11"}
# Servizi che Windows 10/11 crea per ogni utente al primo accesso: nome del modello + «_» + un codice esadecimale.
SERVIZIO_PER_UTENTE = re.compile(r"_[0-9a-f]{4,8}$", re.I)
# Attività pianificate che Windows o Office creano da sé nel profilo di chi accede.
ATTIVITA_DI_WINDOWS = re.compile(r"^\\(Microsoft|SoftLanding|OneDrive|MicrosoftEdgeUpdate)|S-1-5-21-", re.I)

# Kerberos (4768, 4771): codici di errore del controller di dominio.
MOTIVI_KERBEROS = {
    "0x6": "utente inesistente", "0x12": "account disabilitato, bloccato o scaduto", "0x17": "password scaduta",
    "0x18": "password sbagliata", "0x25": "orologio del PC sfasato",
}

# Si alza quando cambia cosa entra nell'elenco: all'avvio il raccoglitore ricataloga dall'archivio
# gli ultimi giorni (vedi ``Raccoglitore.ricataloga_se_serve``).
VERSIONE_REGOLE = 8
GIORNI_RICATALOGO = 31

# Sezioni dell'elenco (PROGETTO §4): codice → (etichetta, categorie). Le sezioni senza categorie sono
# viste trasversali: «amministratori» = account privilegiati o con nomina AdS, qualunque categoria
# (``privilegiato``); «m365» e «apparati» = tutto ciò che arriva da quelle fonti. Il filtro vero è
# in :func:`registro_log.views._filtra_sezione`.
SEZIONI = {
    "accessi": ("Accessi", ("accesso", "accesso_privilegiato", "uscita", "accesso_insolito")),
    "falliti": ("Accessi falliti", ("accesso_fallito", "account_bloccato")),
    "share": ("Cartelle negate", ("share_negata",)),
    "amministratori": ("Amministratori", ()),
    "account": ("Account e gruppi", ("account_creato", "account_eliminato", "account_modificato", "gruppo_privilegiato",
                                     "gruppo_modificato", "oggetto_ad", "gpo_modificata", "criteri_dominio",
                                     "credenziali_esplicite", "m365_criteri", "m365_amministrazione",
                                     "hub_amministrazione")),
    "sistema": ("Sistema e log", ("registro_cancellato", "registro_svuotato", "audit_modificato", "servizio_installato",
                                  "attivita_pianificata", "ora_modificata", "avvio_arresto", "configurazione",
                                  "comando_privilegiato")),
    "sql": ("SQL Server", ()),
    "firewall": ("Firewall e VPN", CATEGORIE_FIREWALL),
    "m365": ("Microsoft 365", ()),
    "apparati": ("Apparati", ()),
}
# Indirizzi vecchi del catalogo (?sezione=syslog) → sezione di oggi.
SEZIONI_ALIAS = {"syslog": "apparati"}

# Event ID letti in modalità «Accessi e amministrazione», come intervalli per la query XPath
# di wevtutil (Windows accetta poche condizioni in OR: gli intervalli le tengono sotto il limite).
# Negli intervalli uniti entrano anche Event ID vicini (4617-4623, 4721, 4730-4731, 4739): Windows
# non li scrive quasi mai e finiscono solo nell'archivio, tranne quelli che il catalogo riconosce.
EVENTI_SECURITY = [
    (1102, 1102), (4616, 4625), (4634, 4634), (4647, 4648), (4672, 4672), (4697, 4698), (4719, 4726),
    (4728, 4733), (4738, 4740), (4756, 4757), (4767, 4768), (4771, 4771), (4776, 4776),
    (5136, 5137), (5141, 5141),
]
# Solo con esito «Errore» (keyword Audit Failure): 5145 = accesso negato a una cartella condivisa,
# 4769 = biglietto per un servizio rifiutato (solo se acceso sulla fonte, spento di serie).
KEYWORD_ERRORE = 0x10000000000000
EVENTI_SOLO_ERRORI = [5145]
EVENTI_KERBEROS_SERVIZI = [4769]
EVENTI_SYSTEM = [(104, 104), (6005, 6006), (6008, 6008), (7045, 7045)]
EVENTI_FILE = [(4663, 4663), (4670, 4670)]
EVENTI_USB_SECURITY = [(6416, 6416)]
# SQL Server nel registro Application: 18453/18454 accesso riuscito, 18456 accesso fallito, 33205 SQL Server Audit.
EVENTI_SQL = [(18453, 18454), (18456, 18456), (33205, 33205)]
EVENTI_ALTRI_CANALI = {
    "microsoft-windows-printservice/operational": [(307, 307)],
    "microsoft-windows-partition/diagnostic": [(1006, 1006)],
    "application": EVENTI_SQL,
}


def intervalli(canale: str, *, file: bool = False, usb: bool = False) -> list[tuple[int, int]]:
    c = canale.lower()
    if c == "security":
        # USB: anche il 4663 sulle unità rimovibili (sottocategoria «Archivio rimovibile»), come BusinessLog.
        extra = (EVENTI_FILE if file else [(4663, 4663)] if usb else []) + (EVENTI_USB_SECURITY if usb else [])
        return EVENTI_SECURITY + extra
    if c == "system":
        return EVENTI_SYSTEM
    return EVENTI_ALTRI_CANALI.get(c, [])


def solo_errori(canale: str, *, kerberos: bool = False) -> list[int]:
    """Event ID da leggere solo con esito «Errore» (keyword Audit Failure)."""
    if canale.lower() != "security":
        return []
    return EVENTI_SOLO_ERRORI + (EVENTI_KERBEROS_SERVIZI if kerberos else [])


def xpath(canale: str, dopo_record: int | None, *, tutto: bool, prima_volta_ms: int = 0,
          fino_a: int | None = None, file: bool = False, usb: bool = False, kerberos: bool = False) -> str:
    """Filtro XPath per ``wevtutil qe``: solo i record dopo il segnalibro, solo gli Event ID utili."""
    condizioni = []
    if fino_a is not None:
        condizioni.append(f"EventRecordID <= {int(fino_a)}")
    if dopo_record is not None:
        condizioni.append(f"EventRecordID > {int(dopo_record)}")
    elif prima_volta_ms:
        condizioni.append(f"TimeCreated[timediff(@SystemTime) <= {int(prima_volta_ms)}]")
    if not tutto:
        scelti = intervalli(canale, file=file, usb=usb)
        if scelti:
            parti = [f"EventID={a}" if a == b else f"(EventID >= {a} and EventID <= {b})" for a, b in scelti]
            parti += [f"(EventID={e} and band(Keywords,{KEYWORD_ERRORE}))" for e in solo_errori(canale, kerberos=kerberos)]
            condizioni.append("(" + " or ".join(parti) + ")")
    return "*[System[" + " and ".join(condizioni) + "]]" if condizioni else "*"


def esito_errore(d: dict) -> bool:
    """La riga Windows ha la keyword «Audit Failure»?"""
    try:
        return bool(int(str(d.get("kw") or "0"), 16) & KEYWORD_ERRORE)
    except ValueError:
        return False


# ── Windows ───────────────────────────────────────────────────────────────────

NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def normalizza_windows(ev) -> dict:
    """Un ``<Event>`` (ElementTree) → dati da archiviare (tutti i campi, niente testo tradotto)."""
    s = ev.find(f"{NS}System")

    def testo(tag):
        el = s.find(f"{NS}{tag}") if s is not None else None
        return (el.text or "").strip() if el is not None and el.text else ""

    def attr(tag, nome):
        el = s.find(f"{NS}{tag}") if s is not None else None
        return el.get(nome, "") if el is not None else ""

    dati: dict[str, str] = {}
    ed = ev.find(f"{NS}EventData")
    if ed is not None:
        for i, d in enumerate(ed.findall(f"{NS}Data")):
            dati[d.get("Name") or f"_{i}"] = (d.text or "").strip()
    ud = ev.find(f"{NS}UserData")
    if ud is not None:
        for figlio in ud.iter():
            if figlio is not ud and len(figlio) == 0 and figlio.text and figlio.text.strip():
                dati[figlio.tag.split("}")[-1]] = figlio.text.strip()
    try:
        event_id = int(testo("EventID") or 0)
    except ValueError:
        event_id = 0
    try:
        record = int(testo("EventRecordID") or 0)
    except ValueError:
        record = 0
    return {
        "id": event_id, "rec": record, "t": attr("TimeCreated", "SystemTime"), "canale": testo("Channel"),
        "pc": testo("Computer"), "prov": attr("Provider", "Name"), "kw": testo("Keywords"), "dati": dati,
    }


@dataclass
class Indice:
    categoria: str
    descrizione: str
    account: str = ""
    dominio: str = ""
    account_target: str = ""
    ip_origine: str = ""
    tipo_accesso: str = ""
    esito: str = ""
    gravita: str = ""
    dedup: str = ""
    oggetto: str = ""
    quantita: int | None = None
    # Accesso o operazione amministrativa per natura (console di un apparato, «sa» di SQL Server,
    # amministratore del portale): va nel flusso degli amministratori anche se l'account non è in AD.
    amministrativo: bool = False

    def campi(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k not in ("dedup", "amministrativo")}


def _account_reale(nome: str, dominio: str = "") -> bool:
    n = (nome or "").strip().lower()
    return bool(n) and n not in ACCOUNT_DI_SISTEMA and not n.endswith("$") and not n.startswith(("dwm-", "umfd-")) \
        and (dominio or "").strip().lower() not in DOMINI_DI_SISTEMA


def _ip(v: str) -> str:
    v = (v or "").strip()
    return "" if v in ("-", "::1", "127.0.0.1") else v.removeprefix("::ffff:")


def classifica_windows(d: dict, privilegiati: set[str] | frozenset = frozenset(), *, livello_file: str = "",
                       usb: bool = False, cartelle: list | None = None,
                       raccoglitori: set[str] | frozenset = frozenset(), kerberos_servizi: bool = False) -> Indice | None:
    """Dati di un evento Windows → voce d'indice, oppure None se basta l'archivio.

    ``livello_file``: "" = accessi ai file non indicizzati, "modifiche", "tutto" (anche le letture).
    ``usb``: file scritti, letti o eliminati sulle unità rimovibili (4663 su ``\\Device\\HarddiskVolumeN``).
    ``cartelle``: cartelle sorvegliate (vedi :func:`leggi_cartelle`); vuoto = tutte quelle con la voce di controllo.
    ``raccoglitori``: account dei programmi che leggono i registri (questo, BusinessLog): i loro accessi
    restano solo nell'archivio e lo svuotamento del registro fatto da loro non è un allarme.
    ``kerberos_servizi``: 4769 non riusciti nel catalogo (interruttore della fonte, spento di serie).
    """
    eid, x = d.get("id"), d.get("dati") or {}
    prov = (d.get("prov") or "").lower()
    if (d.get("canale") or "").lower() == "application" or prov.startswith("mssql"):
        return _sql_server(eid, x, prov, privilegiati)
    if eid == 5145:
        return _share_negata(d, x)
    if eid in (5136, 5137, 5141):
        return _oggetto_ad(eid, x)
    if eid == 4739:
        return _criteri_dominio(x)
    if eid == 4648:
        return _credenziali_esplicite(x, privilegiati)
    if eid == 4769:
        return _kerberos_servizio(x) if kerberos_servizi else None
    if eid == 307 and "printservice" in prov:
        return _stampa(x)
    if eid == 1006 and "partition" in prov:
        return _usb_partizione(x)
    if eid in (4663, 4670):
        if (x.get("ObjectName") or "").lower().startswith("\\device\\"):
            return _usb_file(x) if usb and eid == 4663 else None
        return _file(eid, x, livello_file, cartelle) if livello_file else None
    if eid == 6416:
        return _usb_pnp(x)
    utente, dominio = x.get("TargetUserName", ""), x.get("TargetDomainName", "")
    soggetto, dom_sogg = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    if raccoglitori and eid in (4624, 4634, 4647, 4672, 4768) and (soggetto if eid == 4672 else utente).lower() in raccoglitori:
        return None
    ip = _ip(x.get("IpAddress", "") or x.get("Workstation", ""))
    tipo = x.get("LogonType", "")
    tipo_txt = TIPI_ACCESSO.get(tipo, f"Tipo {tipo}" if tipo else "")
    priv = (utente or "").lower() in privilegiati

    if eid == 4624:
        # Accessi veri: console, desktop remoto, sblocco. Gli accessi di rete (cartelle, GPO, posta: decine
        # all'ora per persona sui DC) restano nell'archivio, tranne quelli degli amministratori.
        if not _account_reale(utente) or not (tipo in ACCESSI_INTERATTIVI or (tipo in ("3", "8") and priv)):
            return None
        return Indice("accesso", f"Accesso {tipo_txt.lower()}", utente, dominio, ip_origine=ip,
                      tipo_accesso=tipo_txt, esito="ok", dedup=f"4624|{utente}|{tipo}|{ip}")
    if eid == 4625:
        if not _account_reale(utente) and utente.lower() not in ("", "-"):
            return None
        motivo = MOTIVI_FALLIMENTO.get((x.get("SubStatus") or x.get("Status") or "").lower(), "")
        return Indice("accesso_fallito", "Accesso non riuscito" + (f": {motivo}" if motivo else ""), utente, dominio,
                      ip_origine=ip, tipo_accesso=tipo_txt, esito="ko")
    if eid == 4768:
        # Il controller di dominio dà il «biglietto» Kerberos quando una persona entra in un PC del dominio
        # (e quando il biglietto scade, ogni 10 ore): è l'accesso al dominio visto dal DC.
        nome = x.get("TargetUserName", "")
        if not _account_reale(nome) or "/" in nome:
            return None
        stato = (x.get("Status") or "0x0").lower()
        da = _ip(x.get("IpAddress", ""))
        if stato in ("0x0", "0"):
            return Indice("accesso", "Accesso al dominio", nome, x.get("TargetDomainName", ""), ip_origine=da,
                          tipo_accesso="Accesso al dominio (Kerberos)", esito="ok", dedup=f"4768|{nome}|{da}")
        motivo = MOTIVI_KERBEROS.get(stato, f"codice {stato}")
        return Indice("accesso_fallito", f"Accesso al dominio non riuscito: {motivo}", nome, x.get("TargetDomainName", ""),
                      ip_origine=da, tipo_accesso="Accesso al dominio (Kerberos)", esito="ko")
    if eid == 4771:
        nome = x.get("TargetUserName", "")
        if not _account_reale(nome):
            return None
        stato = (x.get("Status") or "").lower()
        motivo = MOTIVI_KERBEROS.get(stato, f"codice {stato}" if stato else "")
        return Indice("accesso_fallito", "Accesso al dominio non riuscito (Kerberos)" + (f": {motivo}" if motivo else ""), nome,
                      ip_origine=_ip(x.get("IpAddress", "")), esito="ko")
    if eid == 4776:
        if (x.get("Status") or "0x0").lower() in ("0x0", "0"):
            return None
        nome = x.get("TargetUserName", "")
        motivo = MOTIVI_FALLIMENTO.get((x.get("Status") or "").lower(), "")
        if not _account_reale(nome):
            return None
        return Indice("accesso_fallito", "Accesso al dominio non riuscito (NTLM)" + (f": {motivo}" if motivo else ""),
                      nome, ip_origine=_ip(x.get("Workstation", "")), esito="ko")
    if eid in (4634, 4647):
        if not _account_reale(utente) or (eid == 4634 and tipo not in ACCESSI_INTERATTIVI):
            return None
        return Indice("uscita", "Uscita dalla sessione", utente, dominio, tipo_accesso=tipo_txt,
                      dedup=f"{eid}|{utente}|{tipo}")
    if eid == 4672:
        if not _account_reale(soggetto, dom_sogg):
            return None
        return Indice("accesso_privilegiato", "Accesso con privilegi di amministratore", soggetto, dom_sogg,
                      esito="ok", dedup=f"4672|{soggetto}")
    if eid == 4740:
        # Nel 4740 TargetDomainName è il PC da cui arrivavano i tentativi.
        pc = x.get("TargetDomainName", "")
        return Indice("account_bloccato", "Account bloccato per troppi tentativi" + (f" (da {pc})" if pc else ""),
                      utente, ip_origine=pc, esito="ko")
    if eid == 4720:
        return Indice("account_creato", f"Account {utente} creato da {soggetto}", soggetto, dom_sogg, account_target=utente)
    if eid == 4726:
        return Indice("account_eliminato", f"Account {utente} eliminato da {soggetto}", soggetto, dom_sogg, account_target=utente)
    if eid in (4722, 4725, 4767, 4723, 4724):
        azione = {4722: "abilitato", 4725: "disabilitato", 4767: "sbloccato", 4723: "password cambiata",
                  4724: "password reimpostata"}[eid]
        return Indice("account_modificato", f"Account {utente}: {azione}" + (f" da {soggetto}" if eid != 4723 else ""),
                      soggetto, dom_sogg, account_target=utente)
    if eid in (4728, 4732, 4756, 4729, 4733, 4757):
        gruppo = x.get("TargetUserName", "")
        membro = x.get("MemberName", "") or x.get("MemberSid", "")
        membro_breve = membro.split(",")[0].removeprefix("CN=") if membro.startswith("CN=") else membro
        aggiunta = eid in (4728, 4732, 4756)
        privil = gruppo.lower() in GRUPPI_PRIVILEGIATI
        if aggiunta and privil:
            return Indice("gruppo_privilegiato", f"{membro_breve} aggiunto al gruppo «{gruppo}» da {soggetto}",
                          soggetto, dom_sogg, account_target=membro_breve, gravita="high")
        verbo = "aggiunto al" if aggiunta else "tolto dal"
        return Indice("gruppo_modificato", f"{membro_breve} {verbo} gruppo «{gruppo}» da {soggetto}", soggetto, dom_sogg,
                      account_target=membro_breve, gravita="warning" if privil else "info")
    if eid == 4738:
        if not _account_reale(soggetto):
            return None
        return Indice("account_modificato", f"Account {utente} modificato da {soggetto}", soggetto, dom_sogg,
                      account_target=utente, dedup=f"4738|{utente}|{soggetto}")
    if eid == 1102 or (eid == 104 and "eventlog" in (d.get("prov") or "").lower()):
        chi = x.get("SubjectUserName", "") or soggetto
        canale = x.get("Channel", "") or ("Security" if eid == 1102 else "")
        if chi and chi.lower() in raccoglitori:
            return Indice("registro_svuotato", f"Registro {canale or 'eventi'} svuotato da {chi} (raccoglitore autorizzato)",
                          chi, x.get("SubjectDomainName", ""), dedup=f"svuotato|{canale}|{chi}")
        return Indice("registro_cancellato", f"Registro {canale or 'eventi'} cancellato" + (f" da {chi}" if chi else ""), chi,
                      x.get("SubjectDomainName", ""))
    if eid == 4719:
        if not _account_reale(soggetto, dom_sogg):
            return None  # il computer che riapplica la GPO di audit a ogni aggiornamento dei criteri
        return Indice("audit_modificato", f"Criteri di audit modificati da {soggetto}", soggetto, dom_sogg)
    if eid in (4697, 7045):
        servizio = x.get("ServiceName", "") or x.get("_0", "")
        file_ = x.get("ServiceFileName", "") or x.get("ImagePath", "") or x.get("_1", "")
        if SERVIZIO_PER_UTENTE.search(servizio or "") and "svchost.exe" in (file_ or "").lower():
            return None  # servizi «per utente» che Windows 10/11 crea a ogni accesso (cbdhsvc_1a2b3c…)
        chi = soggetto if eid == 4697 else x.get("AccountName", "")
        return Indice("servizio_installato", f"Servizio «{servizio}» installato" + (f" ({file_[:150]})" if file_ else ""),
                      chi, dom_sogg, dedup=f"svc|{servizio}")
    if eid == 4698:
        if not _account_reale(soggetto, dom_sogg) or ATTIVITA_DI_WINDOWS.search(x.get("TaskName", "") or ""):
            return None  # attività create da Windows stesso (Defender, aggiornamenti, SoftLanding…)
        return Indice("attivita_pianificata", f"Attività pianificata «{x.get('TaskName', '')}» creata da {soggetto}",
                      soggetto, dom_sogg)
    if eid == 4616:
        if not _account_reale(soggetto, dom_sogg):
            return None
        return Indice("ora_modificata", f"Orologio cambiato da {soggetto}", soggetto, dom_sogg)
    if eid in (6005, 6006, 6008):
        testo = {6005: "Sistema avviato (registro eventi partito)", 6006: "Sistema arrestato correttamente",
                 6008: "Arresto imprevisto del sistema"}[eid]
        return Indice("avvio_arresto", testo, gravita="warning" if eid == 6008 else "info")
    return None


# ── Eventi nuovi (PROGETTO §4): share negate, Active Directory, credenziali, Kerberos, SQL Server ──

# AccessMask del 5145 → cosa si voleva fare (la prima che corrisponde).
_ACCESSO_RICHIESTO = ((0x10000, "eliminare"), (0x40000 | 0x80000, "cambiare i permessi"), (0x2 | 0x4, "scrivere"),
                      (0x1 | 0x20, "leggere"), (0x100, "cambiare gli attributi"), (0x80 | 0x20000, "leggere gli attributi"))


def accesso_richiesto(maschera) -> str:
    m = _maschera(maschera)
    for bit, testo in _ACCESSO_RICHIESTO:
        if m & bit:
            return testo
    return f"accesso {maschera}" if maschera else ""


def _share_negata(d: dict, x: dict) -> Indice | None:
    """5145 con esito Errore: accesso negato a una cartella condivisa (file server)."""
    if not esito_errore(d):
        return None  # le aperture riuscite non si catalogano (minimizzazione, PROGETTO §8)
    utente, dominio = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    if not _account_reale(utente, dominio):
        return None
    share = (x.get("ShareName") or "").strip()
    relativo = (x.get("RelativeTargetName") or "").strip().strip("\\")
    if not share:
        return None
    vuole = accesso_richiesto(x.get("AccessMask"))
    dove = f"{relativo} in {share}" if relativo else share
    idx = Indice("share_negata", f"Accesso negato a {dove}" + (f" (voleva {vuole})" if vuole else ""), utente, dominio,
                 ip_origine=_ip(x.get("IpAddress", "")), tipo_accesso=vuole[:40], esito="ko",
                 dedup=f"5145|{utente}|{share}|{relativo}")
    idx.oggetto = share[:500]  # la share: serve a raggruppare per persona e share e all'alert a raffica
    return idx


CLASSI_GPO = {"grouppolicycontainer"}
_OPERAZIONE_AD = {5136: "modificato", 5137: "creato", 5141: "eliminato"}


def _oggetto_ad(eid: int, x: dict) -> Indice | None:
    """5136/5137/5141: oggetto di Active Directory modificato, creato o eliminato (serve la SACL sul dominio)."""
    soggetto, dominio = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    if not _account_reale(soggetto, dominio):
        return None  # il DC stesso, replica e servizi
    dn = (x.get("ObjectDN") or "").strip()
    classe = (x.get("ObjectClass") or "").strip()
    nome = dn.split(",")[0].split("=", 1)[-1] if dn else classe
    gpo = classe.lower() in CLASSI_GPO
    attributo = (x.get("AttributeLDAPDisplayName") or "").strip()
    verbo = _OPERAZIONE_AD[eid]
    if gpo:
        testo = f"Criterio di gruppo {nome} {verbo} da {soggetto}"
    else:
        testo = f"Oggetto {classe or 'di Active Directory'} «{nome}» {verbo} da {soggetto}"
    if eid == 5136 and attributo:
        testo += f" (attributo {attributo})"
    idx = Indice("gpo_modificata" if gpo else "oggetto_ad", testo, soggetto, dominio, account_target=nome[:255],
                 dedup=f"{eid}|{soggetto}|{dn}|{attributo}" if eid == 5136 else "")
    idx.oggetto = dn[:500]
    return idx


def _criteri_dominio(x: dict) -> Indice | None:
    """4739: criteri del dominio cambiati (password, blocco account, Kerberos)."""
    soggetto, dominio = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    if not _account_reale(soggetto, dominio):
        return None  # il DC che riapplica i criteri
    quali = (x.get("DomainPolicyChanged") or "").strip()
    cambiati = [k for k, v in x.items() if k not in ("DomainPolicyChanged", "DomainName", "DomainSid", "SubjectUserSid",
                                                      "SubjectUserName", "SubjectDomainName", "SubjectLogonId",
                                                      "PrivilegeList") and v not in ("", "-")]
    testo = f"Criteri del dominio cambiati da {soggetto}" + (f": {quali}" if quali else "")
    if cambiati:
        testo += f" ({', '.join(sorted(cambiati)[:6])})"
    return Indice("criteri_dominio", testo, soggetto, dominio, gravita="high")


def _credenziali_esplicite(x: dict, privilegiati) -> Indice | None:
    """4648 solo se le credenziali usate sono di un account privilegiato (runas, mappature, script)."""
    target = (x.get("TargetUserName") or "").strip()
    soggetto = (x.get("SubjectUserName") or "").strip()
    nome = target.split("\\")[-1].split("@")[0].lower()
    if not target or nome not in privilegiati or not _account_reale(target, x.get("TargetDomainName", "")):
        return None
    if not _account_reale(soggetto, x.get("SubjectDomainName", "")) or soggetto.lower() == nome:
        return None  # servizi e attività del sistema, o la persona che usa le sue stesse credenziali
    server = (x.get("TargetServerName") or "").strip()
    programma = _programma(x)
    testo = f"Credenziali di {target} usate da {soggetto}" + (f" verso {server}" if server and server != "localhost" else "")
    if programma:
        testo += f" ({programma})"
    return Indice("credenziali_esplicite", testo, target, x.get("TargetDomainName", ""), account_target=soggetto,
                  ip_origine=_ip(x.get("IpAddress", "")), tipo_accesso="Credenziali esplicite", esito="ok",
                  dedup=f"4648|{target}|{soggetto}|{server}", amministrativo=True)


# 4769: codici che non sono un problema (biglietto scaduto, rinnovo) restano solo nell'archivio.
KERBEROS_NORMALI = {"0x0", "0", "0x20"}
MOTIVI_KERBEROS_SERVIZI = {**MOTIVI_KERBEROS, "0x7": "servizio inesistente", "0xd": "opzione non ammessa",
                           "0xe": "cifratura non supportata", "0x1f": "integrità del biglietto non verificata"}


def _kerberos_servizio(x: dict) -> Indice | None:
    """4769 non riuscito: il DC ha rifiutato il biglietto per un servizio."""
    stato = (x.get("Status") or "0x0").lower()
    if stato in KERBEROS_NORMALI:
        return None
    nome = x.get("TargetUserName", "")
    if not _account_reale(nome.split("@")[0]):
        return None
    servizio = x.get("ServiceName", "")
    motivo = MOTIVI_KERBEROS_SERVIZI.get(stato, f"codice {stato}")
    return Indice("accesso_fallito", f"Accesso al servizio {servizio or '?'} rifiutato (Kerberos): {motivo}", nome,
                  x.get("TargetDomainName", ""), ip_origine=_ip(x.get("IpAddress", "")),
                  tipo_accesso="Biglietto di servizio (Kerberos)", esito="ko")


# SQL Server (registro Application, provider MSSQLSERVER o MSSQL$ISTANZA)
MOTIVI_SQL = (
    ("password did not match", "password sbagliata"),
    ("could not find a login", "utente inesistente"),
    ("login is disabled", "account disabilitato"),
    ("password has expired", "password scaduta"),
    ("must be changed", "password da cambiare"),
    ("failed to open the explicitly specified database", "database non accessibile"),
    ("login-based server access validation failed", "accesso al server non concesso"),
    ("attempting to use an nt account name with sql server authentication", "account di Windows usato come utente SQL"),
    ("login is valid, but server access failed", "accesso al server non concesso"),
)
AZIONI_SQL = {
    "LGIS": ("accesso", "Accesso a SQL Server", "ok"),
    "LGIF": ("accesso_fallito", "Accesso a SQL Server non riuscito", "ko"),
    "APRL": ("gruppo_modificato", "Membro aggiunto a un ruolo di SQL Server", ""),
    "DPRL": ("gruppo_modificato", "Membro tolto da un ruolo di SQL Server", ""),
    "CR": ("configurazione", "Oggetto creato su SQL Server", ""),
    "AL": ("configurazione", "Oggetto modificato su SQL Server", ""),
    "DR": ("configurazione", "Oggetto eliminato da SQL Server", ""),
    "AUSC": ("audit_modificato", "Audit di SQL Server cambiato", ""),
    "AUSF": ("audit_modificato", "Audit di SQL Server non riuscito", ""),
}
RUOLI_SQL_ADMIN = {"sysadmin", "securityadmin", "serveradmin"}
_CLIENT_SQL = re.compile(r"\[CLIENT:\s*([^\]]+)\]", re.I)
_UTENTE_SQL = re.compile(r"for user '([^']*)'", re.I)


def _sql_admin(nome: str, privilegiati) -> bool:
    breve = (nome or "").split("\\")[-1].split("@")[0].lower()
    return breve == "sa" or breve in privilegiati


def _sql_testi(x: dict) -> str:
    return " ".join(str(v) for k, v in sorted(x.items()) if v)


def _sql_server(eid, x: dict, prov: str, privilegiati) -> Indice | None:
    """18453/18454/18456 (accessi) e 33205 (SQL Server Audit). Gli accessi riusciti solo per sa e amministratori."""
    if not prov.startswith("mssql") and eid not in (18453, 18454, 18456, 33205):
        return None
    testi = _sql_testi(x)
    if eid in (18453, 18454, 18456):
        utente = (x.get("_0") or "").strip()
        if not utente:
            m = _UTENTE_SQL.search(testi)
            utente = m.group(1) if m else ""
        m = _CLIENT_SQL.search(testi)
        ip = _ip(m.group(1).strip()) if m else ""
        admin = _sql_admin(utente, privilegiati)
        if eid == 18456:
            basso = testi.lower()
            motivo = next((t for frammento, t in MOTIVI_SQL if frammento in basso), "")
            if not motivo:
                grezzo = (x.get("_1") or "").strip().removeprefix("Reason:").strip()
                motivo = grezzo[:120]
            return Indice("accesso_fallito", "Accesso a SQL Server non riuscito" + (f": {motivo}" if motivo else ""),
                          utente, ip_origine=ip, tipo_accesso="SQL Server", esito="ko", amministrativo=admin)
        if not admin:
            return None  # gli accessi riusciti degli utenti delle applicazioni restano nell'archivio
        return Indice("accesso", "Accesso a SQL Server con privilegi di amministratore", utente, ip_origine=ip,
                      tipo_accesso="SQL Server", esito="ok", dedup=f"sql|{utente}|{ip}", amministrativo=True)
    # 33205: «Audit event: chiave:valore» su più righe
    campi = {}
    for riga in re.split(r"[\r\n]+", testi):
        chiave, sep, valore = riga.partition(":")
        if sep:
            campi[chiave.strip().lower().replace("audit event", "").strip() or chiave.strip().lower()] = valore.strip()
    azione = (campi.get("action_id") or "").strip().upper()
    if azione not in AZIONI_SQL:
        return None
    categoria, testo, esito = AZIONI_SQL[azione]
    utente = campi.get("server_principal_name") or campi.get("session_server_principal_name") or ""
    oggetto = campi.get("object_name") or ""
    admin = _sql_admin(utente, privilegiati)
    if categoria == "accesso" and not admin:
        return None
    if azione == "APRL" and oggetto.lower() in RUOLI_SQL_ADMIN:
        categoria, gravita = "gruppo_privilegiato", "high"
    else:
        gravita = ""
    destinatario = campi.get("target_server_principal_name") or campi.get("target_database_principal_name") or ""
    descr = testo + (f": {oggetto}" if oggetto else "") + (f" ({destinatario})" if destinatario else "")
    if categoria in ("configurazione", "audit_modificato") and campi.get("statement"):
        descr += f" · {campi['statement'][:150]}"
    m = _CLIENT_SQL.search(testi)
    ip = _ip(campi.get("client_ip") or (m.group(1) if m else ""))
    return Indice(categoria, descr[:400], utente, account_target=destinatario[:255], ip_origine=ip,
                  tipo_accesso="SQL Server", esito=esito, gravita=gravita,
                  dedup=f"sql|{utente}|{ip}" if categoria == "accesso" else "", amministrativo=admin or categoria != "accesso_fallito")


# ── File, stampe, USB ──────────────────────────────────────────────────────────

FILE_IGNORATI = re.compile(r"(\\~\$[^\\]*$|\.tmp$|\\thumbs\.db$|\\desktop\.ini$|\\\$recycle\.bin\\|\.lnk$|~$)", re.I)
# 0x20000 = «Autorizzazioni di lettura» (READ_CONTROL): è la voce che BusinessLog fa mettere nel controllo delle
# cartelle e che Windows registra a ogni apertura del file; 0x1 = «Leggi dati», se qualcuno l'ha messa.
MASCHERA_LETTURA = 0x1 | 0x20000
# Scrittura dati e aggiunta dati. Non 0x100 («Scrittura attributi»): lo fanno Esplora risorse, l'antivirus e
# l'anteprima anche senza cambiare il contenuto, e riempiva l'elenco di «Modificato» finti.
MASCHERA_SCRITTURA = 0x2 | 0x4
MASCHERA_ELIMINA = 0x10000
MASCHERA_PERMESSI = 0x40000 | 0x80000
LETTURE, SCRITTURE, ELIMINAZIONI = "letture", "scritture", "eliminazioni"
_SINONIMI = {"lettura": LETTURE, "letture": LETTURE, "scrittura": SCRITTURE, "scritture": SCRITTURE,
             "modifica": SCRITTURE, "modifiche": SCRITTURE, "eliminazione": ELIMINAZIONI, "eliminazioni": ELIMINAZIONI}
_PERCORSO_SERVER = re.compile(r'^"?([a-z]:\\|\\\\)', re.I)


def _voci_cartella(cosa: str) -> list[str]:
    return [v for v in re.split(r"[,;\s]+", (cosa or "").strip().lower()) if v]


def leggi_cartelle(testo: str) -> list[tuple[str, frozenset]]:
    """Cartelle sorvegliate, una per riga: ``D:\\Dati\\Progetti`` oppure ``D:\\Dati\\Progetti | letture, eliminazioni``.

    Come la tabella «Controllo files» di BusinessLog: percorso sul file server e cosa registrare
    (letture, scritture, eliminazioni). Senza indicazioni vale il livello della fonte.
    """
    righe = []
    for riga in (testo or "").splitlines():
        percorso, _, cosa = riga.partition("|")
        percorso = percorso.strip().strip('"').rstrip("\\").lower()
        if percorso:
            righe.append((percorso, frozenset(_SINONIMI[v] for v in _voci_cartella(cosa) if v in _SINONIMI)))
    return sorted(righe, key=lambda r: -len(r[0]))  # la cartella più interna vince


def errori_cartelle(testo: str) -> list[str]:
    errori = []
    for riga in (testo or "").splitlines():
        percorso, _, cosa = riga.partition("|")
        if not percorso.strip():
            continue
        if not _PERCORSO_SERVER.match(percorso.strip()):
            errori.append(f"«{percorso.strip()}»: serve il percorso sul file server, es. D:\\Dati\\Progetti.")
        sconosciute = [v for v in _voci_cartella(cosa) if v not in _SINONIMI]
        if sconosciute:
            errori.append(f"«{', '.join(sconosciute)}»: dopo la barra si può scrivere letture, scritture, eliminazioni.")
    return errori


def _maschera(v) -> int:
    try:
        return int(str(v or "0"), 16)
    except ValueError:
        return 0


def _tipo_accesso_file(eid: int, x: dict) -> str:
    """Categoria di un 4663/4670 secondo la maschera: eliminato, permessi, modificato, letto (o vuoto)."""
    if eid == 4670:
        return "file_permessi"
    m = _maschera(x.get("AccessMask"))
    if m & MASCHERA_ELIMINA:
        return "file_eliminato"
    if m & MASCHERA_PERMESSI:
        return "file_permessi"
    if m & MASCHERA_SCRITTURA:
        return "file_modificato"
    if m & MASCHERA_LETTURA:
        return "file_letto"
    return ""


_VOCE_DEL_TIPO = {"file_eliminato": ELIMINAZIONI, "file_permessi": SCRITTURE, "file_modificato": SCRITTURE,
                  "file_letto": LETTURE}
_VERBO_FILE = {"file_eliminato": "Eliminato", "file_permessi": "Permessi cambiati su", "file_modificato": "Modificato",
               "file_letto": "Aperto"}


# Programmi che salvano rinominando il file originale (Windows registra la rinomina come eliminazione):
# un'«eliminazione» fatta da loro è un salvataggio. Le cancellazioni vere passano da explorer.exe o simili.
PROGRAMMI_SALVA_RINOMINANDO = {
    "winword.exe", "excel.exe", "powerpnt.exe", "msaccess.exe", "visio.exe", "winproj.exe", "mspub.exe",
    "acad.exe", "sldworks.exe", "inventor.exe",
}


def _programma(x: dict) -> str:
    """Il programma che ha aperto il file (explorer.exe, robocopy.exe…): in BusinessLog la colonna «Eseguibile»."""
    return (x.get("ProcessName") or "").replace("/", "\\").split("\\")[-1][:40]


def _file(eid: int, x: dict, livello: str, cartelle: list | None = None) -> Indice | None:
    """4663 (accesso a un oggetto, serve la voce di controllo sulla cartella) e 4670 (permessi cambiati)."""
    utente, dominio = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    nome = x.get("ObjectName", "")
    if not _account_reale(utente) or (x.get("ObjectType") or "File") != "File" or not nome or FILE_IGNORATI.search(nome):
        return None
    tipo = _tipo_accesso_file(eid, x)
    if not tipo:
        return None
    verbo = _VERBO_FILE[tipo]
    if tipo == "file_eliminato" and _programma(x).lower() in PROGRAMMI_SALVA_RINOMINANDO:
        tipo, verbo = "file_modificato", "Salvato"
    voci = frozenset({SCRITTURE, ELIMINAZIONI} | ({LETTURE} if livello == "tutto" else set()))
    if cartelle:
        basso = nome.lower()
        trovata = next((v for p, v in cartelle if basso == p or basso.startswith(p + "\\")), None)
        if trovata is None:
            return None  # fuori dalle cartelle sorvegliate: resta solo nell'archivio
        voci = trovata or voci
    if _VOCE_DEL_TIPO[tipo] not in voci:
        return None
    idx = Indice(tipo, f"{verbo} {nome}", utente, dominio, tipo_accesso=_programma(x),
                 dedup="" if tipo == "file_eliminato" else f"{tipo}|{utente}|{nome}")
    idx.oggetto = nome[:500]
    return idx


_VOLUME = re.compile(r"^\\device\\harddiskvolume(\d+)", re.I)
_USB_DA_FILE = {"file_eliminato": ("usb_file_eliminato", "Eliminato da"),
                "file_modificato": ("usb_file_scritto", "Copiato o scritto su"),
                "file_letto": ("usb_file_letto", "Aperto da")}


def _usb_file(x: dict) -> Indice | None:
    """4663 su un'unità rimovibile (chiavetta, disco esterno, SD): «Controlla Archivio rimovibile» sui PC."""
    utente, dominio = x.get("SubjectUserName", ""), x.get("SubjectDomainName", "")
    nome = x.get("ObjectName", "")
    if not _account_reale(utente) or FILE_IGNORATI.search(nome):
        return None
    tipo = _tipo_accesso_file(4663, x)
    if tipo not in _USB_DA_FILE:
        return None
    m = _VOLUME.match(nome)
    resto = nome[m.end():] if m else nome
    if not resto.strip("\\"):
        return None  # la radice dell'unità, non un file
    categoria, verbo = _USB_DA_FILE[tipo]
    unita = f"unità rimovibile {m.group(1)}" if m else "unità rimovibile"
    idx = Indice(categoria, f"{verbo} {unita}: {resto}", utente, dominio, tipo_accesso=_programma(x),
                 dedup="" if categoria == "usb_file_eliminato" else f"{categoria}|{utente}|{nome}")
    idx.oggetto = nome[:500]
    return idx


DOCUMENTO_NASCOSTO = "(nome non registrato)"


def _stampa(x: dict) -> Indice:
    """Evento 307 di PrintService: Param2 documento, Param3 utente, Param4 PC, Param5 stampante, Param8 pagine."""
    documento = x.get("Param2", "") or DOCUMENTO_NASCOSTO
    stampante = x.get("Param5", "")
    try:
        pagine = int(x.get("Param8") or 0)
    except ValueError:
        pagine = 0
    testo = f"Stampate {pagine} pagin{'a' if pagine == 1 else 'e'} su {stampante}"
    if documento != DOCUMENTO_NASCOSTO:
        testo += f": «{documento[:150]}»"
    idx = Indice("stampa", testo, x.get("Param3", ""), ip_origine=(x.get("Param4", "") or "").lstrip("\\"))
    idx.oggetto, idx.quantita = stampante[:500], pagine
    return idx


def _usb_pnp(x: dict) -> Indice | None:
    """6416 (Audit PNP Activity): solo dischi e dispositivi portatili, non tastiere e mouse."""
    classe = (x.get("ClassName") or "").lower()
    dev_id = (x.get("DeviceId") or "").upper()
    if classe not in ("diskdrive", "wpd", "cdrom") and not dev_id.startswith(("USBSTOR", "SWD\\WPDBUSENUM")):
        return None
    descr = x.get("DeviceDescription") or x.get("ClassName") or "dispositivo"
    utente = x.get("SubjectUserName", "")
    idx = Indice("usb_collegato", f"Collegato {descr}", utente if _account_reale(utente) else "",
                 x.get("SubjectDomainName", ""), dedup=f"6416|{dev_id}")
    idx.oggetto = (dev_id or descr)[:500]
    return idx


def _usb_partizione(x: dict) -> Indice | None:
    """Partition/Diagnostic 1006: disco collegato (BusType 7 = USB, Capacity 0 = scollegato)."""
    if str(x.get("BusType", "")) != "7":
        return None
    try:
        capacita = int(x.get("Capacity") or 0)
    except ValueError:
        capacita = 0
    if capacita <= 0:
        return None
    marca = " ".join(v for v in ((x.get("Manufacturer") or "").strip(), (x.get("Model") or "").strip()) if v) or "chiavetta USB"
    seriale = (x.get("SerialNumber") or "").strip()
    idx = Indice("usb_collegato", f"Collegata {marca} ({round(capacita / 1e9)} GB)" + (f", s/n {seriale}" if seriale else ""),
                 dedup=f"1006|{seriale or marca}")
    idx.oggetto = f"{marca} {seriale}".strip()[:500]
    return idx


MOTIVI_FALLIMENTO = {
    "0xc000006a": "password sbagliata", "0xc0000064": "utente inesistente", "0xc0000234": "account bloccato",
    "0xc0000072": "account disabilitato", "0xc000006f": "fuori dall'orario consentito",
    "0xc0000070": "postazione non consentita", "0xc0000071": "password scaduta", "0xc0000193": "account scaduto",
    "0xc0000224": "password da cambiare", "0xc000015b": "tipo di accesso non concesso",
}


def quando_windows(d: dict) -> datetime | None:
    t = (d.get("t") or "").strip()
    if not t:
        return None
    t = re.sub(r"(\.\d{6})\d+", r"\1", t)  # Windows dà 7-9 decimali, Python ne vuole 6
    dt = parse_datetime(t)
    if dt and timezone.is_naive(dt):
        dt = dt.replace(tzinfo=dt_timezone.utc)
    return dt


# ── Syslog ────────────────────────────────────────────────────────────────────

_PRI = re.compile(rb"^<(\d{1,3})>")
_RFC5424 = re.compile(r"^1 (\S+) (\S+) (\S+) (\S+) (\S+) (?:-|(?:\[.*?\])+) ?(.*)$", re.S)
_RFC3164 = re.compile(r"^([A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d) (\S+) ([^:\[\s]+)(?:\[\d+\])?: ?(.*)$", re.S)
# ESXi e molti apparati: come RFC 3164 ma con l'ora ISO 8601 (senza il «1» di RFC 5424).
_ISO3164 = re.compile(r"^(\d{4}-\d\d-\d\dT\S+) (\S+) ([^:\[\s]+)(?:\[\d+\])?: ?(.*)$", re.S)
# WatchGuard Firebox: «Dec 17 10:15:02 M270 80BA0000000AA (2026-12-17T09:15:02) firewall: msg_id=…». Il numero di
# serie e l'ora tra parentesi (UTC) ci sono se nel Firebox sono accese le due opzioni del syslog.
_FIREBOX = re.compile(r"^([A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d) (\S+) (?:([0-9A-F]{10,16}) )?"
                      r"(?:\((\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)\) )?([\w.-]+)(?:\[\d+\])?: ?(.*)$", re.S)


def parse_syslog(raw: bytes, ip: str) -> dict:
    """Un messaggio syslog (RFC 5424 o 3164) → dati da archiviare. Il testo originale resta in ``raw``."""
    testo = raw.decode("utf-8", errors="replace").strip("\x00\r\n ")
    d: dict = {"ip": ip, "raw": testo[:8000]}
    m = _PRI.match(raw)
    corpo = testo
    if m:
        pri = int(m.group(1))
        d.update(pri=pri, fac=pri >> 3, sev=pri & 7)
        corpo = testo[m.end():]
    r = _RFC5424.match(corpo)
    if r:
        d.update(t=r.group(1), host=r.group(2) if r.group(2) != "-" else "", app=r.group(3) if r.group(3) != "-" else "",
                 msg=r.group(6))
        return d
    r = _FIREBOX.match(corpo) if "msg_id=" in corpo else None
    if r:
        d.update(t=f"{r.group(4)}Z" if r.group(4) else r.group(1), host=r.group(2), app=r.group(5), msg=r.group(6))
        if r.group(3):
            d["seriale"] = r.group(3)
        return d
    r = _RFC3164.match(corpo) or _ISO3164.match(corpo)
    if r:
        d.update(t=r.group(1), host=r.group(2), app=r.group(3), msg=r.group(4))
        return d
    d["msg"] = corpo
    return d


@dataclass(frozen=True)
class RegolaSyslog:
    regex: re.Pattern
    categoria: str
    descrizione: str
    esito: str = ""
    # Console di gestione di un apparato (NAS, firewall, vCenter, iLO, iDRAC, switch): accesso amministrativo
    # per natura, va nel flusso degli amministratori (PROGETTO §4).
    amministrativo: bool = False


def _r(pattern):
    return re.compile(pattern, re.I)


_IP = r"(?P<ip>[\da-f]+(?:[.:]+[\da-f]+)+)"  # finisce con una cifra: niente punto o due punti finali

# Gruppi con nome: utente, ip, cosa (aggiunto alla descrizione), comando. L'ordine conta: la prima che
# corrisponde vince, quindi le regole dedicate stanno prima di quelle generiche.
REGOLE_SYSLOG: tuple[RegolaSyslog, ...] = (
    # VMware vCenter: Single Sign-On (eventi di audit in JSON) e vpxd
    RegolaSyslog(_r(r'^(?=.*"type"\s*:\s*"com\.vmware\.sso\.LoginSuccess")(?=.*"user"\s*:\s*"(?P<utente>[^"]+)")(?=.*"client"\s*:\s*"(?P<ip>[^"]+)")'),
                 "accesso", "Accesso a vCenter", "ok", True),
    RegolaSyslog(_r(r'^(?=.*"type"\s*:\s*"com\.vmware\.sso\.LoginFailure")(?=.*"user"\s*:\s*"(?P<utente>[^"]*)")(?=.*"client"\s*:\s*"(?P<ip>[^"]+)")'),
                 "accesso_fallito", "Accesso a vCenter non riuscito", "ko", True),
    RegolaSyslog(_r(r'^(?=.*"type"\s*:\s*"com\.vmware\.sso\.Logout")(?=.*"user"\s*:\s*"(?P<utente>[^"]+)")'),
                 "uscita", "Uscita da vCenter", "", True),
    RegolaSyslog(_r(r"(?:Failed to login|Cannot login) user (?P<utente>\S+?)@" + _IP), "accesso_fallito",
                 "Accesso a vCenter non riuscito", "ko", True),
    RegolaSyslog(_r(r"\[vim\.event\.(?P<cosa>(?:Permission|Role)(?:Added|Removed|Updated)|VmReconfigured|VmRemoved|HostRemoved|"
                    r"EnteredMaintenanceMode|ExitMaintenanceMode|AlarmCreated|AlarmRemoved)Event\] \[\w+\] \[(?P<utente>[^\]]*)\]"),
                 "configurazione", "Modifica su vCenter", "", True),
    # ESXi / vCenter (hostd, vpxa, sshd)
    RegolaSyslog(_r(r"Accepted (?:password|keyboard-interactive/pam|publickey) for (?:user )?(?P<utente>\S+) from (?P<ip>[\d.:a-f]+)"), "accesso", "Accesso SSH", "ok"),
    RegolaSyslog(_r(r"User (?P<utente>\S+?)@(?P<ip>[\d.:a-f]+) logged in"), "accesso", "Accesso alla console di gestione", "ok", True),
    RegolaSyslog(_r(r"User (?P<utente>\S+?)@(?P<ip>[\d.:a-f]+) logged out"), "uscita", "Uscita dalla console di gestione", "", True),
    RegolaSyslog(_r(r"Rejected password for user (?P<utente>\S+) from (?P<ip>[\d.:a-f]+)"), "accesso_fallito", "Password rifiutata", "ko", True),
    RegolaSyslog(_r(r"Failed (?:password|keyboard-interactive/pam|publickey) for (?:invalid user )?(?P<utente>\S+) from (?P<ip>[\d.:a-f]+)"), "accesso_fallito", "Accesso SSH non riuscito", "ko"),
    RegolaSyslog(_r(r"Invalid user (?P<utente>\S+) from (?P<ip>[\d.:a-f]+)"), "accesso_fallito", "Accesso SSH con utente inesistente", "ko"),
    RegolaSyslog(_r(r"(?:SSH|ESXi Shell)(?: access| login)? (?:has been |is )?enabled"), "configurazione", "Accesso SSH o shell abilitato sull'host"),
    RegolaSyslog(_r(r"lockdown mode (?:disabled|has been disabled)"), "configurazione", "Modalità lockdown disattivata"),
    # HPE iLO (registro eventi dell'iLO)
    RegolaSyslog(_r(r"(?P<cosa>Browser|SSH|Remote Console|XML|RIBCL|Redfish|IPMI|Serial) login: (?P<utente>[^\s-][^\s]*) - " + _IP),
                 "accesso", "Accesso all'iLO", "ok", True),
    RegolaSyslog(_r(r"(?P<cosa>Browser|SSH|Remote Console|XML|RIBCL|Redfish|IPMI|Serial) logout: (?P<utente>[^\s-][^\s]*) - " + _IP),
                 "uscita", "Uscita dall'iLO", "", True),
    RegolaSyslog(_r(r"(?:Failed|Unsuccessful) (?P<cosa>Browser|SSH|Remote Console|XML|RIBCL|Redfish|IPMI|Serial) login(?: attempt)?"
                    r"(?:.*?user(?:name)?:? (?P<utente>[^\s,.]+))?(?:.*?IP [Aa]ddress:? " + _IP + r")?"),
                 "accesso_fallito", "Accesso all'iLO non riuscito", "ko", True),
    # Esclusi i messaggi del NAS («User [admin] deleted user [bob].»): li prende la regola Synology con l'account.
    RegolaSyslog(_r(r"^(?!.*\bUser \[[^\]]+\] ).*?(?P<cosa>(?:Added|Modified|Deleted|Removed) (?:user|local user|directory group)[^.]{0,80}?)(?: by (?P<utente>[^\s.]+))?\.?$"),
                 "account_modificato", "Utenti dell'iLO cambiati", "", True),
    # Dell iDRAC (Lifecycle Log, USR0030/USR0031/USR0032)
    RegolaSyslog(_r(r"Successfully logged in using (?P<utente>[^,\s]+), from " + _IP + r" and (?P<cosa>[\w-]+)"),
                 "accesso", "Accesso all'iDRAC", "ok", True),
    RegolaSyslog(_r(r"Unable to log in for (?P<utente>\S+) from " + _IP + r"(?: using (?P<cosa>[\w-]+))?"),
                 "accesso_fallito", "Accesso all'iDRAC non riuscito", "ko", True),
    RegolaSyslog(_r(r"The session for (?P<utente>\S+) from " + _IP + r" using (?P<cosa>[\w-]+) is logged off"),
                 "uscita", "Uscita dall'iDRAC", "", True),
    RegolaSyslog(_r(r"(?P<cosa>(?:iDRAC|BIOS|RAID|NIC|System) (?:configuration|settings?|attributes?) (?:was |were |has been |have been )?"
                    r"(?:changed|modified|updated|applied))(?:.*?by (?P<utente>[^\s.]+))?"),
                 "configurazione", "Configurazione dell'iDRAC modificata", "", True),
    # Cisco IOS / Catalyst
    RegolaSyslog(_r(r"LOGIN_SUCCESS: Login Success \[user: (?P<utente>[^\]]+)\] \[Source: (?P<ip>[^\]]+)\]"), "accesso", "Accesso all'apparato", "ok", True),
    RegolaSyslog(_r(r"LOGIN_FAILED: Login failed \[user: (?P<utente>[^\]]*)\] \[Source: (?P<ip>[^\]]+)\]"), "accesso_fallito", "Accesso all'apparato non riuscito", "ko", True),
    RegolaSyslog(_r(r"CONFIG_I: Configured from \S+ by (?P<utente>\S+?)(?: on \S+)?(?: \((?P<ip>[\d.:a-f]+)\))?$"), "configurazione", "Configurazione dell'apparato modificata", "", True),
    # HPE Aruba / ProCurve
    RegolaSyslog(_r(r"(?:User|Operator|Manager) (?P<utente>\S+)? ?logged in (?:via|from) (?P<ip>\S+)"), "accesso", "Accesso all'apparato", "ok", True),
    RegolaSyslog(_r(r"Invalid (?:user name|username)/password on (?P<ip>\S+)"), "accesso_fallito", "Accesso all'apparato non riuscito", "ko", True),
    # WatchGuard Firebox: gestione (Web UI, CLI, WSM) e utenti autenticati
    RegolaSyslog(_r(r"Management user (?P<utente>[^@\s]+)(?:@\S+)? from (?P<ip>[\d.]+) log(?:ged)? ?in attempt (?:was )?rejected"),
                 "accesso_fallito", "Accesso alla gestione del firewall rifiutato", "ko", True),
    RegolaSyslog(_r(r"Management user (?P<utente>[^@\s]+)(?:@\S+)? from (?P<ip>[\d.]+) logged out"),
                 "uscita", "Uscita dalla gestione del firewall", "", True),
    RegolaSyslog(_r(r"Management user (?P<utente>[^@\s]+)(?:@\S+)? from (?P<ip>[\d.]+) log(?:ged)? ?in(?:.*?\b(?P<cosa>Web ?UI|CLI|WSM)\b)?"),
                 "accesso", "Accesso alla gestione del firewall", "ok", True),
    RegolaSyslog(_r(r"(?P<cosa>(?:Configuration|Policy|Policies|Config file)[^.]{0,40}?(?:saved|changed|modified|updated|uploaded|deleted))"
                    r" by (?P<utente>[^@\s]+)(?:@\S+)?(?: from (?P<ip>[\d.]+))?"),
                 "configurazione", "Configurazione del firewall modificata", "", True),
    RegolaSyslog(_r(r"Authentication of \S+ user \[(?P<utente>[^@\]]+)(?:@[^\]]*)?\] from (?P<ip>[\d.]+) was accepted"), "accesso", "Accesso autenticato sul firewall", "ok"),
    RegolaSyslog(_r(r"Authentication of \S+ user \[(?P<utente>[^@\]]+)(?:@[^\]]*)?\] from (?P<ip>[\d.]+) was rejected"), "accesso_fallito", "Accesso al firewall rifiutato", "ko"),
    # Synology DSM (Log Center) / QNAP
    RegolaSyslog(_r(r"User \[(?P<utente>[^\]]+)\] from \[(?P<ip>[^\]]+)\] signed in to \[(?P<cosa>[^\]]+)\] successfully"), "accesso", "Accesso al NAS", "ok", True),
    RegolaSyslog(_r(r"User \[(?P<utente>[^\]]+)\] from \[(?P<ip>[^\]]+)\] failed to sign in(?: to \[(?P<cosa>[^\]]+)\])?"), "accesso_fallito", "Accesso al NAS non riuscito", "ko", True),
    RegolaSyslog(_r(r"User \[(?P<utente>[^\]]+)\] from \[(?P<ip>[^\]]+)\] (?:logged out|signed out)"), "uscita", "Uscita dal NAS", "", True),
    RegolaSyslog(_r(r"Host \[(?P<ip>[^\]]+)\] was blocked via \[(?P<cosa>[^\]]+)\]"), "accesso_fallito",
                 "Indirizzo bloccato dal NAS dopo troppi tentativi", "ko", True),
    RegolaSyslog(_r(r"User \[(?P<utente>[^\]]+)\] (?P<cosa>(?:created|deleted|changed|modified|set|enabled|disabled|updated|added|removed|"
                    r"applied|restored|installed|uninstalled)\b.{1,150}?)\.?$"),
                 "configurazione", "Configurazione del NAS modificata", "", True),
    # Linux
    RegolaSyslog(_r(r"^\s*(?P<utente>\S+) : .*COMMAND=(?P<comando>.+)$"), "comando_privilegiato", "Comando eseguito con sudo"),
    RegolaSyslog(_r(r"session opened for user root by (?P<utente>\S+?)\(?"), "accesso_privilegiato", "Sessione da root aperta"),
    # Generiche, per gli apparati senza una regola dedicata
    RegolaSyslog(_r(r"(?:login|log-in|authentication|sign-in)\s+(?:failed|failure|rejected|denied)(?:.*?user[\s:=\[\"']+(?P<utente>[\w.@\\-]+))?(?:.*?from\s+(?P<ip>[\d.:a-f]{7,}))?"), "accesso_fallito", "Accesso non riuscito", "ko"),
    RegolaSyslog(_r(r"(?:user[\s:=\[\"']+(?P<utente>[\w.@\\-]+).{0,40})?(?:logged in|login success(?:ful)?|logon success)(?:.*?from\s+(?P<ip>[\d.:a-f]{7,}))?"), "accesso", "Accesso", "ok"),
)


def classifica_syslog(d: dict) -> Indice | None:
    from . import regole_firebox

    msg = (d.get("msg") or d.get("raw") or "")[:2000]
    firebox = regole_firebox.classifica(msg)
    if firebox is regole_firebox.SOLO_ARCHIVIO:
        return None
    if firebox is not None:
        return firebox
    for regola in REGOLE_SYSLOG:
        m = regola.regex.search(msg)
        if not m:
            continue
        g = m.groupdict()
        utente = (g.get("utente") or "").strip("'\"[] ")
        descr = regola.descrizione
        if g.get("comando"):
            descr += f": {g['comando'].strip()[:200]}"
        elif g.get("cosa"):
            descr += f" ({g['cosa'].strip()[:200]})"
        return Indice(regola.categoria, descr, utente, ip_origine=_ip(g.get("ip") or ""), esito=regola.esito,
                      dedup=f"sys|{regola.categoria}|{utente}|{g.get('ip') or ''}" if regola.categoria in ("accesso", "uscita") else "",
                      amministrativo=regola.amministrativo)
    return None


_MESI = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def quando_syslog(d: dict, ricevuto: datetime) -> datetime:
    """Ora del messaggio; se manca o non si legge, l'ora di ricezione (gli apparati spesso non hanno l'anno)."""
    t = (d.get("t") or "").strip()
    if not t:
        return ricevuto
    dt = parse_datetime(t) if "T" in t else None
    if dt:
        return dt if timezone.is_aware(dt) else timezone.make_aware(dt)
    m = re.match(r"([A-Za-z]{3}) +(\d{1,2}) (\d\d):(\d\d):(\d\d)", t)
    if m and m.group(1).lower() in _MESI:
        locale = timezone.localtime(ricevuto)
        try:
            dt = locale.replace(month=_MESI[m.group(1).lower()], day=int(m.group(2)), hour=int(m.group(3)),
                                minute=int(m.group(4)), second=int(m.group(5)), microsecond=0)
        except ValueError:
            return ricevuto
        if dt - locale > timedelta(days=2):  # dicembre letto a gennaio
            dt = dt.replace(year=dt.year - 1)
        return dt
    return ricevuto


# ── Orario di lavoro ──────────────────────────────────────────────────────────


def fuori_orario(quando: datetime, inizio: time, fine: time) -> bool:
    locale = timezone.localtime(quando)
    if locale.weekday() >= 5:
        return True
    return not (inizio <= locale.time() < fine)


# ── Microsoft 365 / Entra ID e portale NOVICROM HUB (righe portate dal portale, vedi esterni.py) ──

ERRORI_ENTRA = {
    50126: "password sbagliata", 50053: "account bloccato", 50057: "account disabilitato", 50055: "password scaduta",
    50034: "utente inesistente", 53003: "bloccato dall'accesso condizionale", 500121: "verifica MFA non riuscita",
    50173: "credenziali non più valide", 50056: "password mancante o non valida", 50144: "password di dominio scaduta",
}
# (frammento dell'attività in minuscolo, categoria): la prima che corrisponde vince.
ATTIVITA_M365 = (
    ("remove member from role", "gruppo_modificato"), ("remove eligible member from role", "gruppo_modificato"),
    ("member to role", "gruppo_privilegiato"),
    ("hard delete user", "account_eliminato"), ("delete user", "account_eliminato"), ("add user", "account_creato"),
    ("restore user", "account_modificato"), ("reset user password", "account_modificato"),
    ("change user password", "account_modificato"), ("disable account", "account_modificato"),
    ("enable account", "account_modificato"), ("update user", "account_modificato"),
    ("member to group", "gruppo_modificato"), ("member from group", "gruppo_modificato"),
    ("add group", "gruppo_modificato"), ("delete group", "gruppo_modificato"), ("update group", "gruppo_modificato"),
    ("conditional access", "m365_criteri"), ("policy", "m365_criteri"),
)


def classifica_m365(d: dict) -> Indice | None:
    """Riga ``{"m365": "audit"|"signin", ...}`` scritta da :mod:`registro_log.esterni` → voce del catalogo."""
    tipo = d.get("m365")
    if tipo == "audit":
        attivita = str(d.get("attivita") or "")
        basso = attivita.lower()
        categoria = next((c for frammento, c in ATTIVITA_M365 if frammento in basso), "")
        if not categoria:
            categoria = "m365_criteri" if (d.get("categoria") or "").lower() == "policy" else "m365_amministrazione"
        target = ", ".join(str(t) for t in (d.get("target") or [])[:3])
        autore = str(d.get("autore") or "")
        testo = f"{attivita}" + (f": {target}" if target else "") + (f" (da {autore})" if autore else "")
        ok = (d.get("esito") or "success").lower() == "success"
        gravita = "high" if categoria == "gruppo_privilegiato" or d.get("sensibile") else ""
        return Indice(categoria, testo[:400], autore[:150], account_target=target[:255], tipo_accesso="Microsoft 365",
                      esito="" if ok else "ko", gravita=gravita, amministrativo=True,
                      dedup="" if categoria in ("gruppo_privilegiato", "account_creato", "account_eliminato")
                      else f"m365|{attivita}|{target}|{autore}")
    if tipo == "signin":
        upn = str(d.get("upn") or "")
        app = str(d.get("app") or "")
        paese = str(d.get("paese") or "")
        ip = _ip(str(d.get("ip") or ""))
        admin = bool(d.get("admin"))
        try:
            errore = int(d.get("errore") or 0)
        except (TypeError, ValueError):
            errore = 0
        dove = f" da {paese}" if paese else ""
        if errore:
            motivo = ERRORI_ENTRA.get(errore) or str(d.get("motivo") or f"codice {errore}")[:120]
            idx = Indice("accesso_fallito", f"Accesso a Microsoft 365{' (' + app + ')' if app else ''} non riuscito{dove}: {motivo}",
                         upn, ip_origine=ip, tipo_accesso="Microsoft 365", esito="ko", amministrativo=admin)
        elif d.get("paese_nuovo"):
            idx = Indice("accesso_insolito", f"Accesso a Microsoft 365{' (' + app + ')' if app else ''} da un Paese mai visto "
                         f"per questo account: {paese}" + (f" ({d['citta']})" if d.get("citta") else ""), upn, ip_origine=ip,
                         tipo_accesso="Microsoft 365", esito="ok", gravita="warning", amministrativo=admin)
        elif admin:
            idx = Indice("accesso", f"Accesso a Microsoft 365{' (' + app + ')' if app else ''}{dove}", upn, ip_origine=ip,
                         tipo_accesso="Microsoft 365", esito="ok", dedup=f"m365|{upn}|{app}|{ip}", amministrativo=True)
        else:
            return None
        idx.oggetto = paese[:500]
        return idx
    return None


def classifica_hub(d: dict) -> Indice | None:
    """Riga ``{"hub": azione, ...}`` dall'audit del portale (solo operazioni amministrative) → voce del catalogo."""
    azione = str(d.get("hub") or "")
    utente = str(d.get("utente") or "")[:150]
    ip = _ip(str(d.get("ip") or ""))
    if azione == "login_ok":
        return Indice("accesso", "Accesso al portale NOVICROM HUB", utente, ip_origine=ip, tipo_accesso="NOVICROM HUB",
                      esito="ok", dedup=f"hub|{utente}|{ip}", amministrativo=True)
    if azione == "login_fallito":
        return Indice("accesso_fallito", "Accesso al portale NOVICROM HUB non riuscito", utente, ip_origine=ip,
                      tipo_accesso="NOVICROM HUB", esito="ko", amministrativo=bool(d.get("admin")))
    if azione == "logout":
        return None
    verbo = {"auto_insert": "creato", "auto_update": "modificato", "auto_delete": "eliminato"}.get(azione)
    modello = str(d.get("modello") or "")
    oggetto = str(d.get("oggetto") or "")
    if verbo:
        testo = f"{modello or 'Dato'} {verbo}" + (f": {oggetto}" if oggetto else "")
        if d.get("campi"):
            testo += f" (campi {', '.join(str(c) for c in d['campi'][:6])})"
    else:
        testo = azione.replace("_", " ").capitalize() + (f": {oggetto}" if oggetto else "")
    testo += f" · modulo {d.get('modulo')}" if d.get("modulo") else ""
    return Indice("hub_amministrazione", testo[:400], utente, ip_origine=ip, tipo_accesso="NOVICROM HUB",
                  account_target=oggetto[:255], amministrativo=True)
