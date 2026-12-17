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

## Limiti

- L'API Endpoint Security è in sola lettura: niente isolamento, scansioni o task dal portale.
- Il SOC lavora su report e letture periodiche, non sui log in tempo reale del Firebox.
