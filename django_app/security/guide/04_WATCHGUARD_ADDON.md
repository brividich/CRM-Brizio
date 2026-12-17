# WatchGuard nel SOC

WatchGuard arriva nel SOC da tre canali: l'**API di WatchGuard Cloud**, le **mail dei report** e l'**SNMP del Firebox** (modulo Contatori). Gli esempi di questa guida sono sintetici.

## API di WatchGuard Cloud (Endpoint Security)

Credenziali in **Impostazioni › Avvisi e automatismi**, riquadro «Credenziali API WatchGuard»: URL API della regione, ID account, Access ID, password e API Key (pagina «Managed Access» di WatchGuard Cloud). Meglio un Access ID di **sola lettura**: il SOC non scrive niente su WatchGuard.

Ogni lettura ha il suo interruttore nella sezione «WatchGuard Endpoint Security (API)», tutti spenti finché non li accendi:

| Interruttore | Cosa legge | Dove si vede |
| --- | --- | --- |
| Leggi i PC e lo stato della protezione | PC con agente, protezione, motore aggiornato, isolamento, ultima connessione, MAC; i PC in rete senza agente | Dispositivi › Elenco, scheda PC |
| Leggi il software dei PC | Inventario software, al posto dell'export a mano | Dispositivi › Software, CVE |
| Leggi le patch mancanti | Patch pubblicate e non installate con le CVE che correggono; task di installazione lanciati dalla console con l'esito per PC | Dispositivi › Esposizione |
| Cerca le patch comprese in una più recente | Sostituzioni fra KB dal Security Update Guide di Microsoft | Esposizione |
| Leggi i rilevamenti per PC (al posto della mail «Threats detected») | Ogni 30 minuti i rilevamenti delle ultime 24 ore, PC per PC | Alert, scheda PC › Protezione |
| Leggi il seriale del BIOS dei PC (acceso) | Seriale del BIOS, una volta a settimana per PC | Collegamento PC → asset, scheda PC |
| Leggi il rischio per PC (acceso) | Livello di rischio di WatchGuard | Scheda PC, indice di postura |
| Leggi le licenze (acceso) | Licenze usate, libere e scadenza | Patch e protezione (riga sotto i riquadri) |
| Avvisa quando le licenze stanno per scadere (acceso) | Alert a 60 e 30 giorni e alla scadenza | Alert |

Gli interruttori accesi di serie non accendono niente da soli: seriale del BIOS e rischio girano insieme a «PC e protezione», le licenze nel giro di una qualsiasi lettura WatchGuard accesa.

### Rilevamenti per PC

Con «Leggi i rilevamenti per PC» acceso, ogni 30 minuti il SOC legge dall'API i rilevamenti delle ultime 24 ore: malware, PUP, programmi bloccati, exploit, phishing, URL malevoli, tentativi di intrusione, connessioni bloccate, dispositivi bloccati, indicatori di attacco (IOA) e attacchi di rete. Ogni rilevamento nuovo diventa un evento; il SOC apre **un alert per tipo e PC** («Endpoint Security: Malware su PC-…») e lo aggiorna ai rilevamenti successivi.

| Tipo | Gravità dell'alert |
| --- | --- |
| Malware, exploit, indicatori di attacco | Alta (malware fermato dalla protezione: media) |
| Phishing, URL malevoli, intrusioni, attacchi di rete | Media |
| PUP, programmi bloccati | Bassa (PUP fermato: bassa) |
| Connessioni bloccate, dispositivi bloccati | Nessun alert: solo conteggio |

Finché la lettura riesce (un giro riuscito nelle ultime 6 ore), la mail «Threats detected» non apre alert: niente doppioni. Se la lettura si ferma, la mail torna a contare da sola. Il SOC non salva i nomi degli utenti dei rilevamenti: solo PC, minaccia, percorso e cosa ha fatto la protezione.

### Seriale del BIOS, cifratura e rischio

- **Seriale del BIOS**: se un solo asset attivo ha quel seriale, il PC si collega a lui anche con un nome diverso, e le proposte «PC da registrare» non lo propongono più. Seriali segnaposto («To be filled by O.E.M.») scartati.
- **Cifratura (WatchGuard)**: stato dell'attributo `encryption` (cifrato, non cifrato, in errore, senza licenza…). Ha un valore solo con il modulo WatchGuard Full Encryption; altrimenti vale BitLocker da Intune. Il controllo ISO 27001 8.1 mostra anche la quota di PC cifrati secondo WatchGuard, solo come informazione.
- **Rischio WatchGuard**: medio, alto, critico. Alto toglie 5 punti all'indice di postura, critico 10.

### Licenze

Riga «Licenze …» sotto i riquadri di **Patch e protezione**: usate, libere, PC senza licenza e scadenza. Con l'avviso acceso, un alert a 60 giorni (media), a 30 (alta) e alla scadenza (critica), uno per prodotto e scadenza; quando la scadenza si sposta (rinnovo) l'alert si chiude da solo.

PC, software e patch si leggono alle 06:10 e alle 13:10; i task di installazione ogni ora dalle 07:40 alle 19:40 (lun-ven). Il giro e il suo esito sono in **Impostazioni › Salute dei dati › Letture automatiche**.

### Campi letti

I nomi dei campi sono quelli della specifica ufficiale «Endpoint Security Management API» 1.5.2:

- **Motore aggiornato** (`protection_engine_update_status`): 1 = non aggiornato, 2 = aggiornato, 3 = attende il riavvio (conta come aggiornato), 0 = non noto.
- **Isolato** (`isolation_state`): 1 = isolato, 2 = isolamento in corso; 3 (isolamento in rimozione) non conta come isolato.
- **Task di installazione**: WatchGuard non dà una data di creazione. «Programmato il» è la data di pubblicazione del task (`schedule.publish_date`) o, se manca, l'inizio della programmazione (`schedule.start_date`). I task già nello storico senza data la ricevono al primo giro orario.
- **Pubblicata il** delle patch: una data prima del 1990 (WatchGuard manda 1601-01-01 quando non la sa, per esempio per Office 2007) vale «sconosciuta». Una patch senza data non ha termine e non conta mai «oltre il termine».

### Errori di installazione

**Dispositivi › Esposizione › Console WatchGuard** mostra in alto gli errori degli ultimi 30 giorni, **Per PC** o **Per patch**: errore di download (3), errore di installazione (4), errore di disinstallazione (7), errore di download manuale (8). Conta l'ultimo esito di ogni PC e patch per task: un PC riprovato con successo nello stesso task non è un errore. «Ancora mancante» dice se la patch è ancora fra quelle da installare sul PC. L'API non crea task: gli errori si risolvono dalla console WatchGuard.

### Limite di chiamate

WatchGuard ammette 200.000 chiamate al giorno per API Key. Se risponde `429`, il SOC aspetta il tempo indicato (fino a 30 secondi) e riprova una volta; se l'attesa è più lunga, le letture si fermano fino ad allora e il giro lo scrive nell'esito.

## ThreatSync (API)

Con «Leggi gli incidenti ThreatSync» acceso (Impostazioni › Avvisi e automatismi › «WatchGuard ThreatSync e report del Firebox (API)», spento di serie) ogni 15 minuti il SOC legge gli incidenti di ThreatSync degli ultimi 30 giorni («Finestra di lettura») con le stesse credenziali API di WatchGuard.

- **Un alert per incidente** («ThreatSync: <tipo> su <PC>»), con la gravità di ThreatSync (bassa, media, alta, critica). Quando l'incidente cambia su WatchGuard l'alert si aggiorna; quando è **chiuso** su WatchGuard l'alert si chiude da solo.
- Pagina **Segnalazioni › ThreatSync**: elenco con filtri Stato (Aperti, Tutti, Nuovo, Letto, Chiuso), Gravità e Cerca; il dettaglio mostra entità coinvolte, azioni di WatchGuard, l'alert del SOC e il pulsante «Apri la console WatchGuard Cloud».
- **Sola lettura**: il SOC non cambia lo stato degli incidenti e non lancia azioni (isolamento, blocchi): si fanno dalla console, il SOC rilegge.
- «Leggi la sintesi AI di ThreatSync» (spento): riassunto e azioni consigliate dell'AI di WatchGuard. WatchGuard la dà solo a un Access ID di lettura-scrittura; con uno di sola lettura il giro scrive «risponde 403» e continua.
- Finché la lettura riesce (un giro riuscito nelle ultime 2 ore) le mail di ThreatSync restano conteggi: niente doppioni.
- Non verificato su dati reali: il nome del PC dentro le entità non ha un campo documentato; se manca resta l'IP o «—».

## Report del Firebox (API)

Con «Leggi i report del Firebox» acceso (stesso riquadro, spento di serie) ogni mattina alle 07:20 il SOC legge dal Security Dashboard di WatchGuard Cloud le classifiche del giorno prima (e dei giorni mancanti degli ultimi 3): attacchi, malware, siti botnet, malware avanzato (APT), Paesi e client bloccati, prime 50 voci.

- Pagina **Dispositivi › Rete e VPN › Report del Firebox**: una tabella per classifica, giorno a scelta.
- Per le prime 5 voci di botnet, malware e APT il SOC chiede quali client le hanno contattate e li collega al PC: prima l'IP visto da WatchGuard Endpoint, poi il DHCP. Con «Alert per i PC che contattano botnet o malware» (acceso, vale solo a lettura accesa) apre **un alert per PC e categoria** (botnet e APT alta, malware media).
- Il traffico è già **bloccato** dal Firebox: l'alert dice che sul PC c'è qualcosa che prova a uscire, da controllare.
- Limiti: serve un Firebox registrato in WatchGuard Cloud che manda lì i log; il formato delle date dell'API non è documentato (il SOC manda le date in UTC); l'IP è collegato al PC che lo ha adesso.

## Mail dei report

Le mail di WatchGuard Cloud (EPDR «Threats detected», Executive Summary Dimension/Firebox, autenticazioni Allowed/Denied, Zero-Day/APT, SD-WAN, interfacce, ThreatSync) passano dai parser in `security/parsers/watchguard/`. Ogni report diventa un riepilogo con le cifre lette; i fatti da guardare diventano **candidati di alert**.

### Gravità dei candidati

- Un candidato con una regola propria (Configurazione › Regole di alert, codice uguale al tipo del candidato) prende la gravità della regola.
- Senza regola propria prende la gravità proposta dal parser (per esempio «alta» per malware o exploit nella mail EPDR, «warning» per i dispositivi bloccati); se il parser non la indica, **media**. Fino al 17/12/2026 prendevano tutti «alta» dalla regola botnet.
- La regola «WatchGuard botnet above baseline» resta l'interruttore generale: se la spegni, i candidati senza regola propria restano solo KPI.

### Regole di serie

| Regola | Metrica |
| --- | --- |
| WatchGuard VPN denied > 0 | `watchguard_sslvpn_denied_count` (report delle autenticazioni negate) |
| WatchGuard botnet above baseline | `watchguard_botnet_detected_count` (Executive Summary) |
| WatchGuard SD-WAN loss threshold | `watchguard_sdwan_loss_avg` (report SD-WAN) |

Tutte spente di serie. Gli accessi VPN dei report vanno nello storico VPN (Dispositivi › Rete e VPN › Accessi VPN), non in eventi singoli.

## Riduzione del rumore

- I dispositivi bloccati dalla policy (chiavette USB) contano per PC e aprono un alert solo sopra la soglia di **Rumore**.
- Il rischio critico EPDR è di gravità media e, dopo una chiusura, non riapre per 7 giorni.
- Un alert per tipo e PC: le mail successive aggiornano lo stesso alert.

## Firebox via SNMP e avvisi PSIRT

- I Firebox monitorati in **Contatori IT** mandano al SOC (fonte «Contatori IT · apparati di rete») un evento quando una condizione si apre e uno quando rientra, che chiude l'alert: firme antivirus (GAV) o IPS non aggiornate da più di **3 giorni**, LiveSecurity in scadenza entro **60 giorni** (gravità alta entro **30**), tunnel IPsec scesi a **0** per due controlli (o sotto il «minimo atteso»), CPU media 5 minuti sopra l'**80%** per **3** controlli di fila, riavvio. Il cambio di versione Fireware resta un evento informativo. Soglie in Impostazioni › «Firebox WatchGuard».
- **Avvisi PSIRT**: con «Leggi gli avvisi PSIRT di WatchGuard ogni mattina» acceso (spento di default) il SOC legge psirt.watchguard.com alle 07:05 e apre un alert solo se l'avviso colpisce il Fireware attivo di un Firebox o la versione dell'agente WatchGuard di qualche PC (gravità dal CVSS). Si chiude da solo dopo l'aggiornamento. La partizione di backup del Firebox non conta: non è in esecuzione.

## Limiti

- L'API Endpoint Security è in sola lettura: niente isolamento, scansioni o task dal portale.
- Il SOC lavora su report e letture periodiche, non sui log in tempo reale del Firebox.
- ThreatSync e report del Firebox sono in sola lettura: nessuna azione né cambio di stato verso WatchGuard.
