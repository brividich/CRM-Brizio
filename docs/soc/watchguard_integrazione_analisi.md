# SOC ↔ WatchGuard: analisi dell'integrazione (17/12/2026)

Le fonti sono quattro:
- il codice di `origin/main`;
- la documentazione ufficiale WatchGuard (API Endpoint Security 1.5.2, ThreatSync 1.1.8, Firebox Management/Reports, Fireware Log Catalog 12.12, MIB SNMP, PSIRT);
- una lettura in sola lettura della produzione;
- la raggiungibilità dell'M270 dalla LAN.

Qui ci sono solo numeri aggregati: niente nomi di PC, IP o persone.

## 1. Situazione oggi

| Canale | Cosa arriva | Stato in produzione |
|---|---|---|
| API Endpoint Security | PC, stato della protezione, non gestiti, software, patch disponibili, task di patch con esiti | Funziona. Dispositivi letti alle 06:10 e alle 13:10, task ogni ora. 93 PC gestiti, 6 senza agente, 429 patch mancanti su 92 PC, 289 task, 2.063 esiti |
| Mail con i report di WatchGuard Cloud | EPDR «Threats detected», Executive Summary Dimension/Firebox, autenticazioni Allowed/Denied (VPN), Zero-Day/APT, SD-WAN, interfacce | 531 riepiloghi e 230 candidati in 30 giorni, che hanno dato **16 alert**. La sorgente porta ancora il nome del mittente |
| Syslog del Firebox verso il Registro accessi | Il ricevitore e le regole esistono (login di gestione, configurazione salvata, autenticazione utenti) | **Non attivo**: l'unica fonte del Registro è il controller di dominio |
| SNMP del Firebox (Contatori) | Versione Fireware, CPU, connessioni attive | Funziona (SNMPv3). Versione `12.12.5.B754149`, circa 3.600 connessioni. La CPU usa l'OID deprecato `.6.3.4` e risulta sempre 0. Il campo firmware della scheda è vuoto |
| ThreatSync, AuthPoint, Firebox Cloud API | — | Non usati. Il parser delle mail ThreatSync indovina le colonne e non è mai stato provato con dati reali |

Dall'M270 rispondono Web UI (8080) e gestione (4117/4118); SSH (22) e 443 no. Il sysName è `Nodo1`: forse c'è un FireCluster, da verificare.

## 2. Difetti trovati (correzioni, nessuna funzione nuova)

1. **Data dei task di patch sempre vuota**: `creato_il` è nullo in tutti i 289 task. Il nome del campo è indovinato con `_primo` e nessun candidato corrisponde.
2. **Patch con data di rilascio `1601-01-01`**: sono 16 patch di Office 2007. La data è lo «zero» di Windows, ma il portale la tratta come una patch vecchissima, che finisce oltre il termine e gonfia la metrica `oltre_termine` (126). Vanno trattate come «data sconosciuta».
3. **CPU del Firebox sempre 0**: la sonda usa `wgSystemCpuUtil` (`.6.3.4`), deprecato. Vanno usati `.6.3.77`, `.6.3.78` e `.6.3.79` (CPU a 1, 5 e 15 minuti, in centesimi di %).
4. **Firmware del Firebox non registrato**: la versione è letta ma `firmware` resta vuoto, per cui il confronto con le vulnerabilità non parte.
5. **Gravità sbagliata per i candidati mail senza una regola propria**: prendono «high» dalla regola botnet (`rule_engine.py`, fallback `watchguard_botnet_detected_gt_baseline`).
6. **Regole di autoconfig su metriche che nessun parser produce** (`vpn_denied_count`, `new_ip_detected`, `packet_loss_percent`), e handler `vpn_auth_denied/allowed` senza nessuno che li alimenti.
7. **API**: nessuna gestione di `429`/`Retry-After`, il limite è 200.000 chiamate al giorno per API key; esecuzioni dei task non paginate. Tutti i campi dei task sono stati indovinati, mentre la specifica OpenAPI ufficiale (`management-1.5.2.yaml`) è pubblica e permetterebbe di allinearli.
8. La guida `security/guide/04_WATCHGUARD_ADDON.md` è obsoleta: cita metriche che non esistono.

Gli esiti delle patch (1 installata, 2 in attesa di riavvio, 3 errore di download, 4 errore di installazione, 5 già presente…) sono decodificati correttamente. In 30 giorni ci sono **311 errori di installazione** (esito 4) su 2.063 esiti: è un dato che oggi la pagina dei task non mette in evidenza.

## 3. Cosa offre WatchGuard e oggi non usiamo

### Endpoint Security API (stesse credenziali di oggi, sola lettura)
- **`/securityevents/{tipo}/export/1`**: rilevamenti per PC per 19 tipi (malware, PUP, exploit, programmi bloccati, URL malevoli, intrusioni, dispositivi bloccati, IOA, attacchi di rete…). Sostituirebbe la mail «Threats detected», che oggi dà circa 163 eventi al mese con categoria, PC e IP estratti dal testo.
- **`/licenses`**: licenze EPDR usate e disponibili, con scadenza.
- **`/devices/{id}/hardwareinventory`**: seriale del BIOS, utile per collegare il PC all'asset con un dato certo invece che col nome.
- **`/devices` → `encryption`**: stato della cifratura del disco (ISO 27001 8.24, NIS2).
- **`/riskassessment/devicesrisk`**: rischio per PC, da portare nella postura.
- **`/taskdetails/{tipo}/{id}`**: dati completi del task, che correggono il difetto 1.

### Azioni (servono le credenziali di lettura-scrittura)
- Isolare un PC e togliere l'isolamento.
- Avviare una scansione immediata.
- Riavviare con conto alla rovescia da 0 a 8 ore, utile per le patch «in attesa di riavvio».

**La creazione di task di patch via API non esiste**: dal portale si può solo aprire la console WatchGuard.

### ThreatSync API (XDR)
- Incidenti con riepilogo AI, cambio di stato `new/read/closed` sincronizzabile nei due sensi, azioni `blockAddress`, `isolate`, `killProcess`, `quarantineFile`.
- Niente webhook: si legge a intervalli.

### Firebox M270 (gestito localmente, Fireware 12.12.5)
- **Syslog** (formato Syslog o LEEF, senza TLS, fino a 3 server). Message ID utili:
  - IPS: `3000-0150`, `1AFF-0025/26`;
  - antivirus: `1AFF-0028`;
  - APT: `1AFF-0034`, `0F01-0015`;
  - DNSWatch;
  - blocchi host: `3001-100x`;
  - flood e scan: `3000-0152…0158`;
  - tunnel BOVPN/IKEv2: `020B-0001`, `021A-*`;
  - link e failover WAN: `3100-002C`, `4900-000x`, `3000-0174`;
  - cluster: `3100-003E/3F`;
  - funzioni o licenze scadute e in scadenza: `0102-0003/0005`, `5501-0016`;
  - login e logout Mobile VPN SSL: `2500-0000/0001`;
  - autenticazione utenti: `1100-0004/5/7`.
- **SNMP**:
  - numero di tunnel IPsec e tabella dei tunnel (`.5.1.1/.5.1.2`);
  - versione e aggiornamento di GAV e IPS (`.6.1.3/.6.1.4`);
  - scadenza LiveSecurity (`.6.1.5`);
  - stato del cluster (`.6.6`);
  - stato delle interfacce da IF-MIB;
  - trap `wgAlarmTrap`.
- **Firebox Reports API** (executive/security, top attacchi, malware, botnet, APT, paesi, client): vale per i Firebox registrati in WatchGuard Cloud. Per un Firebox gestito localmente che manda i log al cloud non è verificato.
- **PSIRT**:
  - feed RSS `psirt.watchguard.com/feeds/rss.xml`. Le versioni colpite non sono in forma strutturata: vanno lette dalla pagina dell'advisory.
  - Advisory Fireware dell'08/12/2026 (tra cui IKEv2 pre-auth con CVSS 9.3): colpite le versioni <12.12.5, corretta la 12.12.5. **L'M270 ha 12.12.5 sulla partizione attiva**; la partizione di backup ha 12.5.3, che non è in esecuzione.
  - Il 16/12 sono usciti 3 advisory su WatchGuard Agent: da confrontare con la versione dell'agente sui PC (91 su 1.25.15, 2 su 1.25.14).

### AuthPoint
L'API serve solo ad avviare autenticazioni e non dà i log. La correlazione si fa dal syslog del Firebox o da ThreatSync.

## 4. Piano proposto

| Fase | Contenuto | Prerequisiti |
|---|---|---|
| **0. Correzioni** | Difetti 1-8 della sezione 2, campi allineati allo YAML ufficiale, errori di installazione in evidenza nei task | Nessuno |
| **1. Endpoint, più dati** | Rilevamenti via API al posto della mail; licenze con scadenza; seriale BIOS nell'identità; cifratura per PC; rischio per PC | Nessuno (credenziali attuali) |
| **2. Firebox via SNMP** | Sonde corrette e nuove (tunnel, firme GAV/IPS ferme, scadenza LiveSecurity, cluster, WAN); firmware registrato; confronto con PSIRT tramite RSS e avviso su advisory nuovi (Fireware, EPDR, Agent) | Nessuno; per il walk completo servono SNMPv3 o «Verifica OID» lanciata in prod |
| **3. Firebox via syslog** | Fonte firewall nel Registro; regole per IPS, AV, APT, blocchi host, tunnel, WAN, cluster, licenze; login VPN SSL in tempo reale verso lo storico VPN; correlazione IP → PC EPDR → utente | Configurare il syslog sull'M270 (Alarm + Event, Traffic solo per i deny o niente) verso il server del portale |
| **4. Azioni dal portale** | Isola o togli isolamento, scansione, riavvio programmato; pulsanti nella scheda PC e nell'alert, con permesso ACL dedicato e audit | Credenziali API di lettura-scrittura |
| **5. ThreatSync** | Incidenti via API con stato sincronizzato e azioni; il parser mail ThreatSync va in pensione | ThreatSync attivo sull'account |
