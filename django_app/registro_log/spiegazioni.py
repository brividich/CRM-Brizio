"""Gli eventi del registro spiegati a chi non è un tecnico.

Per ogni tipo di evento: cosa vuol dire, quando è normale e cosa fare; una frase che racconta il
singolo evento (chi, cosa, da dove, su quale sistema) e le etichette in italiano dei campi
originali di Windows. Testi brevi, senza sigle: li leggono anche il titolare e l'auditor.
"""
from __future__ import annotations

from . import regole

# categoria → (cosa vuol dire, quando è normale, cosa fare)
SPIEGAZIONI: dict[str, tuple[str, str, str]] = {
    # Firewall WatchGuard Firebox
    "fw_intrusione": (
        "Il servizio IPS del firewall ha riconosciuto nel traffico la firma di un attacco (sfruttamento di una "
        "vulnerabilità, comando malevolo, scansione) e di solito l'ha bloccato.",
        "Qualche rilevamento verso i siti pubblicati da internet è normale: c'è chi prova sempre. Da un PC interno verso "
        "internet è raro.",
        "Se l'indirizzo è un PC interno, controllarlo con l'antivirus (scansione completa) e chiedere alla persona cosa "
        "stava facendo. Se l'esito è «lasciata passare», verificare subito il PC.",
    ),
    "fw_virus": (
        "Il Gateway AntiVirus del firewall ha trovato un virus o un malware in un file scaricato o in una mail.",
        "Il firewall l'ha fermato prima che arrivasse al PC: è il suo lavoro. Capita con siti compromessi o mail di phishing.",
        "Guardare quale PC e quale sito: se lo stesso PC ne prende spesso, fare una scansione completa e controllare "
        "le estensioni del browser e i programmi installati.",
    ),
    "fw_apt": (
        "APT Blocker ha analizzato un file nella sandbox di WatchGuard e lo ha giudicato una minaccia avanzata "
        "(malware nuovo, non ancora nelle firme dell'antivirus).",
        "Raro. Un livello basso può essere un programma sospetto ma innocuo.",
        "Livello alto o file lasciato passare: isolare il PC dalla console di WatchGuard Endpoint Security, fare una "
        "scansione e cercare il file sugli altri PC.",
    ),
    "fw_botnet": (
        "Un PC ha provato a parlare con un indirizzo che WatchGuard conosce come server di comando di una botnet: il "
        "firewall ha bloccato la connessione.",
        "Non è normale: di solito vuol dire che sul PC gira qualcosa di infetto.",
        "Isolare il PC, fare una scansione completa con l'antivirus e cambiare le password usate su quel PC.",
    ),
    "fw_reputazione": (
        "Il firewall ha bloccato un sito con un punteggio di reputazione pessimo (Reputation Enabled Defense).",
        "Capita navigando: pubblicità e siti compromessi.",
        "Nulla, salvo che lo stesso PC ne accumuli tanti: allora va controllato.",
    ),
    "fw_dnswatch": (
        "Il PC ha cercato un dominio che DNSWatch conosce come pericoloso (phishing, malware, botnet): il firewall lo ha "
        "dirottato su una pagina di blocco.",
        "Capita a chi clicca un link in una mail di phishing; più volte dallo stesso PC senza che nessuno navighi vuol "
        "dire che un programma sul PC cerca quel dominio.",
        "Chiedere alla persona se ha cliccato un link; se no, fare una scansione completa del PC.",
    ),
    "fw_attacco": (
        "Il firewall ha respinto un attacco di rete dall'esterno: flood (tanti pacchetti per saturare la linea), "
        "scansione di indirizzi o porte, indirizzi falsificati.",
        "Normale per chi è su internet: scansioni automatiche arrivano ogni giorno.",
        "Nulla se il firewall le ha respinte. Un flood che dura molto o una scansione dall'interno vanno guardati.",
    ),
    "fw_host_bloccato": (
        "Il firewall ha messo temporaneamente un indirizzo nella lista nera (o lo ha tolto alla scadenza), per esempio "
        "dopo un attacco o troppi accessi sbagliati.",
        "Normale per gli indirizzi di internet che fanno scansioni.",
        "Guardare i blocchi per accessi sbagliati al firewall e la lista piena: vuol dire che qualcuno insiste.",
    ),
    "vpn_tunnel": (
        "Un tunnel VPN tra le sedi (BOVPN) è caduto o è tornato su, oppure la negoziazione con l'altra parte non è riuscita.",
        "Brevi cadute di notte o durante la manutenzione della linea capitano; gli errori di negoziazione da indirizzi "
        "sconosciuti sono tentativi da internet.",
        "Un tunnel giù per più di qualche minuto ferma il lavoro tra le sedi: controllare la linea e il firewall dall'altra parte.",
    ),
    "fw_wan": (
        "È cambiato lo stato di un collegamento del firewall: interfaccia scollegata o ricollegata, linea internet che "
        "non risponde ai controlli, passaggio su un'altra linea (SD-WAN).",
        "Capita con i lavori sulla linea o sul cablaggio.",
        "Una linea internet giù va segnalata all'operatore; un'interfaccia interna scollegata va controllata sul posto.",
    ),
    "fw_cluster": (
        "I due firewall del cluster si sono scambiati il ruolo: quello attivo è cambiato.",
        "Normale se lo ha chiesto un amministratore o durante un aggiornamento.",
        "Se nessuno lo ha chiesto, il firewall attivo ha avuto un problema: controllarlo e guardare i log di sistema.",
    ),
    "fw_licenza": (
        "Una licenza del firewall (LiveSecurity, IPS, antivirus, APT, DNSWatch…) o un suo certificato è scaduto o sta "
        "per scadere.",
        "Il promemoria arriva per tempo, mesi prima della scadenza.",
        "Rinnovare la licenza: quando scade, il servizio smette di aggiornarsi e la protezione cala senza avvisi.",
    ),

    "share_negata": (
        "Qualcuno ha provato ad aprire o modificare una cartella condivisa del file server senza averne il permesso.",
        "Capita qualche volta: un collegamento vecchio, un programma che cerca un file, una cartella appena spostata.",
        "Molti tentativi sulla stessa cartella in poco tempo vanno guardati: permessi sbagliati da sistemare o "
        "qualcuno che cerca dati che non gli spettano.",
    ),
    "oggetto_ad": (
        "È stato creato, modificato o eliminato un oggetto di Active Directory (utente, gruppo, unità organizzativa, "
        "computer).",
        "Normale quando gli amministratori lavorano sul dominio.",
        "Controllare che chi l'ha fatto sia un amministratore nominato e che la modifica fosse prevista.",
    ),
    "gpo_modificata": (
        "È stato creato, modificato o eliminato un criterio di gruppo (GPO): regole che valgono per tanti PC o utenti.",
        "Raro: si fa per cambi programmati.",
        "Chiedere all'amministratore cosa ha cambiato e perché: una GPO cambiata può spegnere protezioni su tutto il dominio.",
    ),
    "criteri_dominio": (
        "Sono cambiati i criteri del dominio: regole delle password, blocco degli account, biglietti Kerberos.",
        "Molto raro.",
        "Verificare subito con l'amministratore: criteri più deboli rendono più facile entrare con password rubate.",
    ),
    "credenziali_esplicite": (
        "Qualcuno ha usato le credenziali di un amministratore scrivendole a mano (esegui come, mappatura di una "
        "cartella, script).",
        "Normale per gli amministratori che usano un account separato per le operazioni delicate.",
        "Se chi l'ha fatto non è l'amministratore titolare dell'account, le credenziali potrebbero essere condivise o rubate.",
    ),
    "accesso_insolito": (
        "Un account ha fatto accesso a Microsoft 365 da un Paese da cui non era mai entrato.",
        "Può capitare in viaggio o con una connessione mobile che esce da un altro Paese.",
        "Chiedere alla persona se era lei. Se no, cambiare subito la password e chiudere le sessioni aperte.",
    ),
    "m365_criteri": (
        "È stato cambiato un criterio di Microsoft 365 (accesso condizionale, autenticazione, sicurezza).",
        "Raro.",
        "Controllare chi l'ha fatto e cosa cambia: un criterio tolto può lasciare entrare senza verifica in due passaggi.",
    ),
    "m365_amministrazione": (
        "Un'operazione amministrativa in Microsoft 365 (app, dispositivi, impostazioni della directory).",
        "Normale quando gli amministratori lavorano.",
        "Guardare le operazioni fatte fuori orario o da account che non amministrano Microsoft 365.",
    ),
    "hub_amministrazione": (
        "Un'operazione amministrativa nel portale NOVICROM HUB: permessi, ruoli, utenti, impostazioni.",
        "Normale quando gli amministratori del portale lavorano.",
        "Controllare i cambi di permessi non richiesti o fatti da chi non amministra il portale.",
    ),
    "accesso": (
        "Una persona è entrata: in un PC del dominio, in un server o in desktop remoto. «Accesso al dominio» è il "
        "controller di dominio che riconosce la persona quando accende o sblocca il PC.",
        "Normale durante l'orario di lavoro e dai PC che la persona usa di solito.",
        "Guardare gli accessi fuori orario, da PC o indirizzi insoliti, o di account di persone assenti o cessate. "
        "Cercando l'account in «Archivi» si vede la giornata della persona.",
    ),
    "accesso_privilegiato": (
        "Un account con poteri di amministratore ha iniziato una sessione: può cambiare configurazioni, account e dati.",
        "Normale per gli amministratori di sistema nominati, quando lavorano.",
        "Se l'account non è tra gli amministratori nominati, o l'orario è insolito, chiedere all'amministratore cosa "
        "stava facendo. Gli account con privilegi senza nomina compaiono in «Elenchi › Account AD».",
    ),
    "uscita": (
        "Una persona è uscita dalla sessione (disconnessione o chiusura del desktop remoto).",
        "Sempre normale: serve a sapere quanto è durata una sessione.",
        "Nulla, salvo ricostruire una sessione durante un controllo.",
    ),
    "accesso_fallito": (
        "Qualcuno ha provato a entrare e non ci è riuscito; il motivo è scritto accanto (password sbagliata, "
        "utente inesistente, account disabilitato…).",
        "Qualche tentativo isolato è normale: una password digitata male, una password scaduta, un PC con "
        "credenziali vecchie salvate.",
        "Preoccuparsi per molti tentativi in pochi minuti, per account che non esistono o sono disabilitati, o per "
        "tentativi da internet: possono essere qualcuno che prova a indovinare la password. Se è sempre lo stesso "
        "PC, di solito ha una password vecchia salvata (unità di rete, Outlook, telefono).",
    ),
    "account_bloccato": (
        "Dopo troppi tentativi sbagliati Windows ha bloccato l'account: la persona non può entrare finché non "
        "si sblocca o passa il tempo di blocco.",
        "Capita quando qualcuno dimentica la password o ha una password vecchia salvata su un dispositivo.",
        "Chiedere alla persona; se non ne sa nulla, guardare da quale PC arrivavano i tentativi (indicato "
        "nell'evento) e controllarlo.",
    ),
    "account_creato": (
        "È stato creato un nuovo account in Active Directory.",
        "Normale per un nuovo assunto, un consulente o un nuovo servizio.",
        "Verificare che ci sia una richiesta (assunzione, ticket). Un account creato senza motivo è un segnale "
        "di allarme.",
    ),
    "account_eliminato": (
        "Un account è stato eliminato da Active Directory.",
        "Normale quando una persona lascia l'azienda.",
        "Verificare che corrisponda a una cessazione o a una richiesta.",
    ),
    "account_modificato": (
        "Un account è stato cambiato: abilitato, disabilitato, sbloccato, password cambiata o reimpostata.",
        "Normale quando l'IT sblocca o reimposta una password su richiesta.",
        "Una password reimpostata senza richiesta della persona merita una domanda all'IT.",
    ),
    "gruppo_privilegiato": (
        "Un account è stato aggiunto a un gruppo di amministratori (es. Domain Admins): da quel momento ha il "
        "controllo del dominio o del server.",
        "Raro. Va fatto solo per un nuovo amministratore di sistema, con lettera di nomina.",
        "Verificare subito chi l'ha fatto e perché. Senza una nomina va tolto e trattato come incidente.",
    ),
    "gruppo_modificato": (
        "Un account è stato aggiunto o tolto da un gruppo (permessi su cartelle, programmi, posta).",
        "Normale quando una persona cambia ruolo o ufficio.",
        "Controllare solo se il gruppo dà accesso a dati riservati o se nessuno ha chiesto la modifica.",
    ),
    "registro_cancellato": (
        "Il registro degli eventi di un server è stato svuotato a mano: le tracce precedenti su quel server sono "
        "sparite (qui restano nell'archivio sigillato fino all'ultima lettura).",
        "Quasi mai normale.",
        "Trattarlo come possibile tentativo di nascondere qualcosa: chiedere all'account indicato e aprire un "
        "incidente se non c'è una spiegazione.",
    ),
    "registro_svuotato": (
        "Il registro è stato svuotato da un programma di raccolta autorizzato (per esempio BusinessLog con "
        "«Cancella Registro»).",
        "Normale finché quel programma resta acceso con quell'opzione.",
        "Nulla; se compare spesso, spegnere «Cancella Registro» nel programma.",
    ),
    "audit_modificato": (
        "Qualcuno ha cambiato cosa Windows registra: si può spegnere la registrazione di accessi o modifiche.",
        "Raro, solo durante interventi pianificati sui criteri di gruppo.",
        "Chiedere all'account indicato: spegnere i registri è un modo per non lasciare tracce.",
    ),
    "servizio_installato": (
        "Su un server è stato installato un nuovo servizio (un programma che parte da solo con Windows).",
        "Normale durante installazioni e aggiornamenti di programmi.",
        "Se nessuno stava installando nulla, controllare il nome e il percorso del programma: è un metodo "
        "usato anche dai virus.",
    ),
    "attivita_pianificata": (
        "Una persona ha creato un'attività pianificata (un comando che parte da solo a orari stabiliti).",
        "Normale quando l'IT automatizza un lavoro.",
        "Se nessuno l'ha creata apposta, controllare cosa esegue.",
    ),
    "ora_modificata": (
        "Qualcuno ha cambiato l'orologio del sistema.",
        "Raro: di solito l'ora si regola da sola.",
        "Un orologio sbagliato rende meno affidabili tutti i registri: verificare chi e perché.",
    ),
    "avvio_arresto": (
        "Il sistema è stato acceso o spento; «arresto imprevisto» vuol dire che si è spento senza chiudere "
        "(mancanza di corrente, blocco, spegnimento forzato).",
        "Normale durante aggiornamenti e manutenzioni programmate.",
        "Un arresto imprevisto o un riavvio fuori dalle manutenzioni va capito.",
    ),
    "configurazione": (
        "La configurazione di un apparato (firewall, switch, ESXi, NAS) è stata cambiata.",
        "Normale durante interventi dell'IT o del fornitore.",
        "Se nessuno stava intervenendo, chiedere all'account indicato.",
    ),
    "comando_privilegiato": (
        "Su un server Linux o un apparato è stato eseguito un comando come amministratore.",
        "Normale durante la manutenzione.",
        "Controllare i comandi fuori orario o di account sconosciuti.",
    ),
    "file_letto": ("Un file è stato aperto.", "Normale nel lavoro di tutti i giorni.", "Si guarda solo dentro un'indagine."),
    "file_modificato": ("Un file è stato salvato o modificato.", "Normale nel lavoro di tutti i giorni.",
                        "Si guarda dentro un'indagine; molte modifiche in pochi minuti possono essere un ransomware."),
    "file_eliminato": ("Un file è stato cancellato.", "Normale ogni tanto.",
                       "Molte cancellazioni in pochi minuti dallo stesso account vanno capite subito."),
    "file_permessi": ("Sono stati cambiati i permessi di un file o di una cartella.", "Normale quando l'IT sistema gli accessi.",
                      "Verificare se riguarda cartelle riservate."),
    "stampa": ("È stato stampato un documento.", "Normale.", "Si guarda solo dentro un'indagine."),
    "usb_collegato": ("È stata collegata una chiavetta o un disco esterno.", "Normale sui PC, raro sui server.",
                      "Su un server chiedere chi l'ha collegata e perché."),
    "usb_file_scritto": ("Un file è stato copiato su una chiavetta o un disco esterno.", "Capita.",
                         "Molti file copiati su chiavetta in pochi minuti possono essere una fuga di dati."),
    "usb_file_letto": ("Un file è stato aperto da una chiavetta.", "Capita.", "Si guarda dentro un'indagine."),
    "usb_file_eliminato": ("Un file è stato cancellato da una chiavetta.", "Capita.", "Si guarda dentro un'indagine."),
}

# Una riga per sezione del catalogo, mostrata sopra l'elenco.
SEZIONI_TESTO = {
    "": "Tutto quello che il registro ha catalogato: accessi, accessi non riusciti, modifiche agli account, eventi dei "
        "server, degli apparati, di Microsoft 365 e del portale.",
    "accessi": "Chi è entrato, dove e da dove: accessi al dominio dai PC, accessi ai server e in desktop remoto, sblocchi.",
    "falliti": "Tentativi di entrare non riusciti e account bloccati su PC, server, apparati, SQL Server e Microsoft 365, "
               "con il motivo. Molti tentativi ravvicinati vanno guardati.",
    "account": "Account, gruppi, oggetti di Active Directory, GPO e criteri del dominio, operazioni amministrative di "
               "Microsoft 365 e del portale. Le aggiunte ai gruppi di amministratori sono segnate come critiche.",
    "sistema": "Cosa è successo ai server e agli apparati: registri cancellati, criteri di registrazione cambiati, "
               "servizi installati, accensioni e spegnimenti, configurazioni modificate.",
    "share": "Accessi negati alle cartelle condivise del file server: chi, quale cartella, cosa voleva fare, da quale PC.",
    "amministratori": "Tutto ciò che hanno fatto gli account privilegiati e gli amministratori di sistema nominati, "
                      "qualunque sistema e tipo di evento.",
    "sql": "Accessi a SQL Server riusciti e falliti, e ciò che registra SQL Server Audit.",
    "firewall": "Cosa ha visto il firewall WatchGuard: intrusioni, virus e minacce bloccate per PC, attacchi dall'esterno, "
                "tunnel VPN tra sedi, collegamenti internet, cluster e licenze in scadenza. Il traffico normale resta "
                "solo nell'archivio.",
    "m365": "Modifiche amministrative di Microsoft 365 e accessi non riusciti, degli amministratori o da un Paese nuovo.",
    "apparati": "Gli eventi riconosciuti dagli apparati di rete e dai server non Windows (vCenter, ESXi, iLO, iDRAC, "
                "firewall, switch, NAS, Linux).",
}

# Campi originali di Windows → etichetta in italiano (gli altri restano solo tra i dati tecnici).
CAMPI = {
    "TargetUserName": "Account", "TargetDomainName": "Dominio dell'account", "SubjectUserName": "Fatto da",
    "SubjectDomainName": "Dominio di chi l'ha fatto", "LogonType": "Tipo di accesso", "IpAddress": "Indirizzo di provenienza",
    "IpPort": "Porta di provenienza", "WorkstationName": "PC di provenienza", "Workstation": "PC di provenienza",
    "Status": "Esito", "SubStatus": "Motivo", "FailureReason": "Motivo (Windows)", "ProcessName": "Programma",
    "AuthenticationPackageName": "Metodo di verifica", "LogonProcessName": "Componente che ha gestito l'accesso",
    "ElevatedToken": "Con privilegi di amministratore", "MemberName": "Membro", "ServiceName": "Servizio",
    "ServiceFileName": "Programma del servizio", "TaskName": "Attività", "ObjectName": "File o oggetto",
    "AccessMask": "Operazione (codice)", "PrivilegeList": "Privilegi", "TicketEncryptionType": "Cifratura del biglietto",
    "TargetLogonId": "Numero della sessione", "SubjectLogonId": "Numero della sessione di chi l'ha fatto",
    "ShareName": "Cartella condivisa", "RelativeTargetName": "Percorso nella cartella", "ObjectDN": "Oggetto di Active Directory",
    "ObjectClass": "Tipo di oggetto", "AttributeLDAPDisplayName": "Attributo cambiato", "TargetServerName": "Server di destinazione",
    "DomainPolicyChanged": "Criteri cambiati",
}
VALORI_SI_NO = {"%%1842": "Sì", "%%1843": "No"}
CODICI_KERBEROS = {"0x0": "riuscito", **regole.MOTIVI_KERBEROS}


def spiegazione(categoria: str) -> dict:
    cosa, normale, fare = SPIEGAZIONI.get(categoria, ("", "", ""))
    return {"cosa": cosa, "normale": normale, "fare": fare, "c_e": bool(cosa)}


def _valore(campo: str, valore: str, evento_id) -> str:
    v = (valore or "").strip()
    if campo == "LogonType":
        return regole.TIPI_ACCESSO.get(v, v)
    if campo in ("Status", "SubStatus"):
        basso = v.lower()
        if evento_id in (4768, 4771):
            return CODICI_KERBEROS.get(basso, v)
        if basso in ("0x0", "0"):
            return "riuscito"
        return regole.MOTIVI_FALLIMENTO.get(basso, v)
    if campo == "IpAddress":
        return regole._ip(v) or "—"
    if campo == "ElevatedToken":
        return VALORI_SI_NO.get(v, v)
    if campo == "ProcessName":
        return v.replace("/", "\\").split("\\")[-1] or v
    return v


def campi_leggibili(dati: dict) -> list[dict]:
    """I campi originali che hanno un'etichetta, tradotti, nell'ordine di :data:`CAMPI`."""
    interni = (dati or {}).get("dati") or {}
    eid = (dati or {}).get("id")
    out = []
    for campo, etichetta in CAMPI.items():
        v = interni.get(campo)
        if v in (None, "", "-"):
            continue
        out.append({"etichetta": etichetta, "valore": _valore(campo, str(v), eid), "tecnico": campo})
    return out


def frase(ev) -> str:
    """Il singolo evento in una frase: chi ha fatto cosa, da dove, su quale sistema."""
    chi = ev.account or "un account non indicato"
    sistema = (ev.host or ev.fonte_nome or "").split(".")[0]
    da = f" da {ev.ip_origine}" if ev.ip_origine else ""
    su = f" (registrato da {sistema})" if sistema else ""
    c = ev.categoria
    if c == "accesso":
        if (ev.tipo_accesso or "").startswith("Accesso al dominio"):
            return f"Accesso al dominio di {chi}{' dal PC ' + ev.ip_origine if ev.ip_origine else ''}{su}."
        return f"Accesso di {chi} a {sistema or 'un sistema'}{da}" + (f" ({ev.tipo_accesso.lower()})" if ev.tipo_accesso else "") + "."
    if c == "accesso_privilegiato":
        return f"Sessione con privilegi di amministratore aperta da {chi} su {sistema or 'un sistema'}."
    if c == "uscita":
        return f"Fine della sessione di {chi} su {sistema or 'un sistema'}."
    if c == "accesso_fallito":
        motivo = ev.descrizione.split(":", 1)[1].strip() if ":" in (ev.descrizione or "") else ""
        return f"Tentativo di accesso non riuscito per {chi}{da}{su}" + (f": {motivo}." if motivo else ".")
    if c == "account_bloccato":
        return f"L'account {chi} è stato bloccato dopo troppi tentativi sbagliati" + (f", arrivati da {ev.ip_origine}" if ev.ip_origine else "") + "."
    if c in ("account_creato", "account_eliminato", "account_modificato", "gruppo_privilegiato", "gruppo_modificato",
             "audit_modificato", "attivita_pianificata", "ora_modificata", "servizio_installato", "registro_cancellato",
             "registro_svuotato", "oggetto_ad", "gpo_modificata", "criteri_dominio", "credenziali_esplicite",
             "m365_criteri", "m365_amministrazione", "hub_amministrazione", "share_negata", "accesso_insolito") \
            or c in regole.CATEGORIE_FIREWALL:
        return f"{ev.descrizione} (su {sistema})." if sistema else f"{ev.descrizione}."
    if c == "avvio_arresto":
        return f"{sistema or 'Il sistema'}: {(ev.descrizione or '').lower()}."
    return ev.descrizione or ""
