# Impostazioni e AI

Gli avvisi automatici su mail e Teams, il report che parte da solo e le funzioni dell'AI aziendale nel SOC.

## Avvisi automatici

La scheda **Avvisi e automatismi** di **Impostazioni › Configurazione** raccoglie gli avvisi che il SOC manda da solo. Tutti si vedono; per modificarli serve il permesso di configurazione del SOC.

Gli avvisi partono verso i **canali** (mail o Teams) definiti in **Configurazione › Notifiche**: se non ce n'è nessuno, la pagina lo dice e porta a crearne uno. Ogni sezione sceglie i suoi canali.

| Sezione | Cosa fa | Default |
| --- | --- | --- |
| Scadenze incidenti NIS2 e GDPR | Avvisa quando una notifica entra nell'anticipo scelto e quando scade | Spenta, anticipo 6 ore |
| Backup dei PC e dei server | Avvisa per i PC senza backup riuscito oltre la soglia e, se scelto, quando l'ultimo backup è fallito | Spenta, soglia 3 giorni |
| Gestione degli incidenti (ISO 27001 5.24-5.28) | Tempi di presa in carico per gravità (critica 1 h, alta 4 h, media 24 h, bassa 72 h; chiusura 30 giorni), promemoria per i riesami mancanti (dopo 7 giorni) e per le azioni correttive, ruoli e contatti per gli incidenti (responsabile, sostituto, CSIRT/ACN, fornitore). Vedi [Incidenti e report](/soc/docs/14-incidenti-e-report/#lezioni-apprese-e-azioni-correttive) | Spenta; i ruoli vanno scritti |
| Prove di ripristino dei backup (ISO 27001 8.13) | Avvisa quando l'ultima prova riuscita è più vecchia della cadenza; la prova fallita apre un alert comunque. Vedi [Prove di ripristino](/soc/docs/15-backup-vpn-kpi-asset/#prove-di-ripristino) | Spenta, cadenza 90 giorni |
| Report periodico automatico | Manda il report settimanale (il lunedì, sulla settimana prima) o mensile (il giorno 1, sul mese prima), dalle 7 | Spento |
| Soppressione appresa | Vedi [Automatismi e vulnerabilità](/soc/docs/12-automatismi-e-vulnerabilita/#soppressione-appresa) | Accesa |
| Impatto CVE sugli asset | Vedi [Automatismi e vulnerabilità](/soc/docs/12-automatismi-e-vulnerabilita/#impatto-cve-sugli-asset) | Arricchimento spento |
| Alert di Microsoft Defender | Vedi [Alert di Microsoft Defender](#alert-di-microsoft-defender) qui sotto | Spenta, severità minima Media |
| Microsoft Entra ID (account, modifiche amministrative, accessi) | Vedi [Microsoft Entra ID](#microsoft-entra-id) qui sotto | Tutti spenti, primo giro 7 giorni, Paesi ammessi IT, 10 tentativi falliti |
| Meno rumore: segnalazioni ripetitive | Vedi [Meno rumore](#meno-rumore-segnalazioni-ripetitive) qui sotto | Acceso: blocchi USB senza alert (soglia 0), amministratori del portale fidati in Entra, proposta per gli alert fermi da 30 giorni |

## Alert di Microsoft Defender

Con **Leggi gli alert di Defender** acceso, ogni 15 minuti il SOC chiede a Microsoft Graph gli alert di Defender aggiornati dall'ultimo giro (la prima volta: gli ultimi giorni scelti in **Primo giro**, default 7).

- Ogni alert di Defender diventa un evento della sorgente **Microsoft Defender (Graph Security)**. Un nuovo evento nasce solo quando cambia lo **stato** o la **severità** in Defender.
- Dalla **Severità minima per l'alert** in su (default Media) nasce un alert del SOC «Defender: <titolo> su <PC>», **uno per alert di Defender**: se Defender lo aggiorna, si aggiorna lo stesso alert.
- Sotto la soglia l'evento resta nei KPI, senza alert. Gli alert «informativi» di Defender non aprono mai un alert.
- Quando Defender dà l'alert **risolto**, l'alert del SOC si chiude da solo («Risolto in Microsoft Defender») e i casi collegati seguono le regole di sempre.
- Si tengono titolo, severità, stato, categoria, tecniche MITRE, i nomi dei **dispositivi** e il link all'alert nel portale Defender. Degli **utenti** coinvolti solo il numero: i dettagli si leggono in Defender.

Serve il permesso applicativo **SecurityAlert.Read.All** (Microsoft Graph, con consenso amministratore) sull'app del portale. Prova dal terminale del server: `manage.py defender_alerts --prova`. L'esito dell'ultimo giro: `manage.py defender_alerts`. Se manca il permesso, il giro registra «Graph ha risposto 403» e il resto del ciclo SOC prosegue.

Nella stessa sezione, tre interruttori in più (spenti di default):

- **Raggruppa per incidente**: Defender correla gli alert dello stesso attacco in un **incidente**. Con l'interruttore acceso nasce **un solo alert del SOC per incidente** («Defender: incidente «<nome>»»), dalla stessa severità minima, chiuso da solo quando Defender risolve l'incidente; gli alert singoli dello stesso incidente restano eventi (KPI). Serve **SecurityIncident.Read.All**.
- **Leggi il software dei PC**: ogni mattina alle 06:20 il software installato sui PC collegati a Defender entra nell'inventario del SOC come fonte **Microsoft Defender for Endpoint**, con la stessa procedura dei file caricati a mano: collegamento ai CPE, regole «non applicabile», impatti CVE e catalogo software si aggiornano da soli; il software che sparisce da un PC diventa «non più rilevato». I PC non collegati a Defender restano agli import da file. Serve **Software.Read.All** dell'API **WindowsDefenderATP** (non Graph: in Entra si trova in «API usate dall'organizzazione»).
- **Mostra il Secure Score**: in cima alla Panoramica compare il riquadro **Microsoft Secure Score** con la percentuale, i punti, la variazione in 30 giorni e **le 5 azioni che valgono di più**, con il link alla pagina di Microsoft. Letto ogni 12 ore. Serve **SecurityEvents.Read.All**.

## Backup letti direttamente da Veeam

Con **Leggi i backup dall'API di Veeam** acceso, ogni 15 minuti il SOC si collega all'API REST di **Veeam Backup & Replication** (versione 12 o successive) e legge:

- le **sessioni di backup concluse** dopo l'ultimo giro (la prima volta: gli ultimi giorni scelti in **Primo giro**, default 7), con l'esito, i dati trasferiti e la durata di **ogni macchina**. Le sessioni ancora in corso si leggono al giro dopo; ripristini, manutenzioni e backup della configurazione restano fuori;
- lo **spazio dei repository**, mostrato nel riquadro **Lettura diretta da Veeam** della pagina Backup.

Ogni sessione diventa un'esecuzione della sorgente **Veeam Backup & Replication (API)**, uguale a quelle lette dalle mail: KPI, «Da controllare», alert «backup fallito» e rientri funzionano come prima. Se arriva anche la mail di esito, **la stessa esecuzione conta una volta sola** (stesso job, inizio entro due minuti). Una sessione annullata a mano risulta «con avvisi».

Con **Avvisa quando un repository si riempie** acceso (default), un repository con lo spazio libero sotto lo **Spazio libero minimo** (default 15%) apre l'alert «Repository di backup quasi pieno», uno per repository; si chiude da solo quando lo spazio torna sopra.

Le credenziali si inseriscono nel riquadro **Credenziali API Veeam** in fondo alla pagina Impostazioni: **Indirizzo** (es. `https://srv-veeam:9419`), **Utente** e **Password** di un utente con il solo ruolo **Veeam Backup Viewer**, **Revisione API** (facoltativa, default 1.1-rev0) e, se il certificato del server Veeam è firmato dalla CA interna, il **Certificato della CA** incollato in formato PEM. Se Veeam usa il suo certificato autofirmato (il caso di serie), dopo aver salvato premi **Fidati del certificato del server**: il portale legge il certificato, mostra a chi è intestato, la scadenza e l'identificazione personale (SHA-1, da confrontare con quella sul server Veeam) e da lì in poi accetta solo quel certificato. Se il certificato viene rinnovato, la prova dice che è cambiato: premi di nuovo il pulsante. Cambiando server o con «Togli il certificato salvato» l'impronta si cancella. La password è salvata cifrata e non si rivede: per cambiare solo l'indirizzo lasciala vuota. **Prova la connessione** legge le ultime 24 ore e lo spazio dei repository senza salvare nulla; **Cancella le credenziali** ferma la lettura. Se nel file `.env` del server ci sono ancora le vecchie variabili `VEEAM_API_*`, valgono finché non si salvano le credenziali qui (il riquadro dice «Dal file .env»). Lo stesso si può fare dal terminale: `manage.py veeam_api --prova`, `manage.py veeam_api` (esito dell'ultimo giro).

## Meno rumore: segnalazioni ripetitive

Le segnalazioni che si ripetono senza dire niente di nuovo non aprono più un alert ciascuna. Sezione **«Meno rumore: segnalazioni ripetitive»**, interruttore **Riduci le segnalazioni ripetitive** (acceso di serie; spento, tutto torna come prima). Ogni evento resta salvato, con il motivo della decisione, e ogni chiusura va nell'audit sigillato.

- **Dispositivi bloccati dalla policy** (le notifiche di Endpoint Security con solo «devices blocked», di solito chiavette USB): la protezione ha funzionato, quindi niente alert. Il conteggio per PC (dispositivi bloccati, notifiche, giorni, ultima) è in **Dispositivi › Elenco**, riquadro **«Dispositivi bloccati dalla policy»** in fondo, sugli ultimi 30 giorni. «Computer non indicato nella mail» sono le notifiche di riepilogo di WatchGuard che non dicono il PC. **Alert per i dispositivi bloccati da**: con un numero sopra 0, un PC che in 24 ore arriva a quel numero di blocchi apre un alert (default 0 = mai). Le minacce vere (malware, exploit, ransomware…) aprono sempre l'alert.
- **CVE oltre il termine di correzione**: un alert **per PC**, con le CVE nella timeline. Se la CVE ha già l'alert «PC con versione vulnerabile» (CVE critiche o sfruttate), il termine scaduto del PC si scrive nella sua timeline («PC oltre il termine di correzione») senza un alert nuovo. Altrimenti nasce «Oltre il termine di correzione su PC: N CVE»: ogni CVE che scade è una riga della timeline, ogni CVE corretta (o con rischio accettato) lascia la riga «CVE rientrata nel termine» e il numero scende; quando non ne resta nessuna l'alert si chiude da solo come Risolto. La severità sale se arriva una CVE sfruttata o critica. Gli alert per CVE nati prima del 14/12/2026 si chiudono da soli come prima.
- **Rischio critico di Endpoint Security** (dal report direzionale): gravità **media**; dopo che l'alert è stato chiuso, per 7 giorni il report che lo ripete non apre un alert nuovo, scrive solo la riga «Si è ripetuto dopo la chiusura».
- **Backup**: un alert per job finché è aperto; i nuovi tentativi («Retry N») sono lo stesso job e il titolo conta gli esiti negativi raccolti. Lo storico delle correzioni PC per PC (versione prima e dopo, data) resta in **Vulnerabilità › Correzioni CVE**.
- **Backup**: «Job (Retry 2)» è lo stesso job di «Job»: un alert solo, e il tentativo riuscito chiude il fallimento. Le mail di Veeam sul **malware trovato nei backup** («Potential malware activity detected», «Daily malware detection report») non sono più esiti di job: aprono un solo alert alto «Veeam: malware nei backup (…)», aggiornato dalla mail più recente, che non si chiude da solo. Il report giornaliero con 0 eventi non apre niente.
- **Microsoft Entra ID**: le modifiche fatte da un **autore fidato** restano negli eventi senza alert. Sono fidati gli amministratori del portale (**Gli amministratori del portale sono autori fidati in Entra**, acceso: superutenti attivi con quell'email o nome utente) e gli indirizzi in **Altri autori fidati in Entra** (UPN separati da virgole).
- **Alert fermi**: un alert «da decidere» senza nuove occorrenze da **Proponi la chiusura degli alert fermi da** giorni (default 30; 0 = mai) riceve una proposta «Risolto» in **Segnalazioni › Proposte AI**, con le prove calcolate dal portale (ultima occorrenza, esecuzioni del job dopo l'alert, report sullo stesso soggetto). Non chiude niente da sola: confermi, correggi o scarti, e ogni decisione insegna come le proposte dell'AI. Mai per CVE (si chiudono con le prove PC per PC), alert critici o malware; una proposta scartata non torna finché non arriva una nuova occorrenza.

**Gli alert già aperti** si sistemano una volta dal terminale del server: `manage.py security_unisci_doppioni` (prova: dice cosa chiuderebbe e unirebbe), poi `manage.py security_unisci_doppioni --apply`. Chiude il rumore (blocchi USB, «oltre il termine» di CVE già seguite dall'alert «PC con versione vulnerabile», modifiche di Entra di autori fidati), unisce i doppioni (un alert per PC, job, CVE oltre il termine, malware nei backup) e chiude come doppioni gli alert della mail Defender su CVE già seguite dall'inventario. Gli alert chiusi così hanno lo stato «Chiuso» (non «Risolto») e il motivo.

## Microsoft Entra ID

Tre controlli su Microsoft 365, ciascuno con il suo interruttore nella sezione **«Microsoft Entra ID (account, modifiche amministrative, accessi)»**. Gli eventi hanno la sorgente **Microsoft Entra ID (Graph)**.

- **Controlla gli account degli ex dipendenti**: ogni 6 ore il SOC confronta gli account di Microsoft 365 con l'anagrafica (per email aziendale o di notifica e per nome di accesso). Per ogni account **ancora abilitato** di una persona con **data di cessazione passata** nasce un alert alto «Account Microsoft 365 attivo di un ex dipendente: <nome>». Quando l'account viene disattivato in Active Directory / Entra, l'alert si chiude da solo («Account disattivato in Microsoft 365»). Lo stesso elenco, con anche gli account inattivi e quelli non collegati, è in Amministrazione › Ruoli e permessi › «Account Microsoft 365».
- **Leggi le modifiche amministrative di Entra**: ogni 15 minuti il SOC legge l'audit di Entra dal giro precedente (la prima volta: i giorni di **Primo giro dell'audit**, default 7) e apre un alert solo per le attività sensibili: autenticazione o federazione di un dominio (critico), ruoli di amministratore assegnati, criteri di accesso condizionale, credenziali/segreti delle app, MFA disattivata (alto), consensi e permessi concessi alle app, proprietari delle app, metodi MFA modificati (medio). Titolo: «Entra: <attività> (<su chi>) da <chi>». Le modifiche di un autore fidato (vedi [Meno rumore](#meno-rumore-segnalazioni-ripetitive)) restano negli eventi senza alert. Le altre righe dell'audit non vengono salvate.

- **Segnala gli accessi sospetti a Microsoft 365**: ogni 15 minuti il SOC legge gli accessi dal giro precedente e apre un alert per: **tentativi falliti a raffica** sullo stesso account (almeno **Tentativi falliti**, default 10, in un giro; medio), **accesso riuscito da un Paese non ammesso** (**Paesi ammessi**, codici a due lettere separati da virgole, default IT; alto), **accesso riuscito con un protocollo vecchio** senza MFA (IMAP4, POP3, SMTP autenticato, Exchange ActiveSync, altri client; medio). Al massimo un alert al giorno per account e motivo. I singoli accessi non vengono salvati nel portale: si guardano in Entra.

Servono i permessi applicativi **User.Read.All** e **AuditLog.Read.All** (Microsoft Graph, con consenso amministratore). Prova dal terminale del server: `manage.py entra_signals --prova` (conta gli account, dice se l'ultimo accesso è leggibile, quante righe di audit sensibili ci sono nelle ultime 24 ore e quante anomalie di accesso nell'ultima ora). L'esito dell'ultimo giro: `manage.py entra_signals`.

Come si comportano:

- ogni avviso parte **una volta sola** per canale e per situazione: un PC senza backup non viene segnalato a ogni giro, ma di nuovo solo dopo che è tornato a posto e si è riguastato;
- la soglia dei giorni senza backup è la stessa usata dalla pagina Backup e dalla barra di stato;
- via mail il report arriva con il **PDF allegato**, su Teams con un riassunto e il link;
- i controlli girano da soli **ogni 15 minuti**; **Esegui i controlli ora** li lancia subito, utile dopo aver acceso una sezione;
- per scadenze e backup la riga **Adesso** dice cosa verrebbe segnalato in questo momento;
- **Ultimi avvisi inviati** elenca gli invii con canale ed esito (inviato o non inviato).

## Salute dei dati

**Impostazioni › Salute dei dati** dice in una tabella, una riga per fonte, se i dati del SOC stanno arrivando: la coda dei lavori (qcluster), il raccoglitore del Registro accessi, le letture automatiche e i lavori pianificati, le caselle mail, «Carica report», il **server dell'assistente AI** (risponde sì/no, prova di 3 secondi tenuta 5 minuti), le fonti del Registro accessi (anche «Da guardare» se in calo, in ritardo o con il registro del server troppo piccolo) e la lettura di file, stampe e USB (solo numeri). Ogni riga ha uno di quattro esiti: **Da sistemare**, **Da guardare**, **Regolare**, **Spenta**, con una frase che dice perché, l'ultimo dato e il prossimo giro.

- Riquadri: **Da sistemare o guardare** (con quante da sistemare), **Regolari** (su quante fonti), **Spente** (si accendono in Avvisi e automatismi).
- Chip: **Tutte**, **Da sistemare o guardare**, **Spente**.
- La riga di **Carica report** guarda i file non letti negli **ultimi 7 giorni**.
- Le fonti del Registro accessi e la lettura di file, stampe e USB compaiono solo a chi ha l'azione «Consultare il registro accessi»; per gli altri la riga in alto lo scrive.

Il dettaglio di ogni giro e la mappa dei 14 giorni sono nella scheda **Battito del SOC** della stessa pagina (la vede chi ha il permesso delle Impostazioni); i giri si fanno ripartire da **Letture automatiche**, i report a mano si caricano da **Carica report**: sono le altre pagine della terza riga.

## Letture automatiche

Pagina **Impostazioni › Salute dei dati › Letture automatiche**: tutte le letture che il SOC fa da solo, una scheda per lettura, raggruppate per fonte (Report via mail, Microsoft 365, WatchGuard, Backup, Vulnerabilità, Rete). Ci sono anche **Backup da Veeam (API)** e **DHCP e DNS di Windows Server** (Rete): «Da configurare» finché mancano i dati nel file .env del server.

Due letture lavorano da sole per ridurre il lavoro a mano: **Doppioni software tra le fonti (AI)** (ogni ora: unisce lo stesso programma visto da WatchGuard e da Defender, chiede all'AI le coppie incerte) e **Manutenzione notturna** (alle 00:15: pulizia dei registri tecnici, fotografia dell'indice di postura di ogni PC, avviso per i PC scesi sotto la soglia). Si regolano in **Avvisi e automatismi** › «Doppioni software tra le fonti» (confidenza per unire da sola, 85%; coppie per giro, 6) e «Manutenzione notturna»: dopo quanti giorni si svuota il testo grezzo delle mail e dei file **già letti** (120; restano oggetto, data, esito e dati estratti), giri delle caselle (60), registro delle richieste all'AI (365), soglia di postura (50) e canali dell'avviso. La pulizia non tocca alert, incidenti, ticket, eventi, evidenze e audit. Nella scheda della lettura WatchGuard ci sono anche gli aggiornamenti (KB) salvati e le righe scartate.

Anche le **proposte AI su CPE** lavorano da sole: un collegamento CPE di cui l'AI è sicura almeno al 90% («Confidenza per accettare da sola», in «Proposte AI su CPE ed esiti da verificare») si accetta senza nessuno, come la conferma a mano, e resta nel registro delle modifiche come «accettata in automatico». Restano da decidere a mano «non applicabile» (spegnerebbe il controllo delle CVE di quel programma), gli esiti CVE per PC e le letture AI delle mail (il testo di una mail lo scrive chi la manda).

In cima c'è il **flusso delle letture**: un riquadro per lettura collegato alla barra **Security Center**. Linea animata = lettura accesa; tratteggiata = spenta o in errore; colore come la scheda (verde riuscita, giallo da controllare, rosso da sistemare, azzurro in corso, grigio spenta). Un clic porta alla scheda della lettura.

Ogni scheda dice:

- **cosa legge** e **quando gira** (ogni 15 minuti, ogni mattina alle 06:20…);
- lo **stato**: Riuscita (bordo verde), Riuscita in parte (arancione: una parte ha letto, un'altra ha dato errore), Non riuscita (rosso), In coda / In corso (blu), Spenta, Da configurare (mancano le credenziali o la casella), Mai eseguita;
- l'**ultimo giro**: quando, se automatico o a mano (e da chi), quanto è durato e **cosa ha letto** in numeri («312 PC», «18 patch», «4 vulnerabilità»…); in rosso il messaggio d'errore così come arriva dalla fonte (permesso mancante, credenziali non valide…);
- l'**ultimo giro riuscito**, se l'ultimo è andato male;
- lo **storico** degli ultimi giri (Storico) e il link ai dati letti.

**Esegui ora** fa partire subito un giro (serve il permesso di configurazione del SOC). Il giro va nella coda dei lavori in background: la pagina si aggiorna da sola ogni pochi secondi finché non ha finito. Il pulsante è spento se la lettura è spenta, se manca la configurazione o se un giro è già in corso (anche un doppio clic non fa partire due giri). Un giro a mano rispetta gli interruttori: una lettura spenta si accende in **Avvisi e automatismi**.

**Avviso su Telegram**: quando una lettura non riesce 3 giri di fila (numero in Impostazioni › «Riverifica degli alert e salute delle letture») parte un messaggio sul gruppo Telegram del portale con il nome della lettura, l'ultimo errore e, se la causa è nota, cosa fare; un secondo messaggio quando torna a posto. Un messaggio per serie, non uno a giro. Serve il bot nel .env del server (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).

### Cosa fare, per gli errori noti

Sotto l'errore la scheda della lettura dice **Cosa fare** quando la causa è riconoscibile: password dell'account di servizio LDAP non accettata (codici AD 52e, 775 bloccato, 532 scaduta, 533 disattivato, 773 da cambiare) con il rimando ad Amministrazione › LDAP e al riavvio di app pool e qcluster; server DHCP che non risponde come DHCP o server DNS senza la zona (errore 1753) con il rimando ad Asset › Indirizzi IP › «Server DHCP e DNS»; Veeam che non risponde sulla porta 9419; permessi Defender mancanti (403); ricalcolo CVE lento senza chiave NVD (circa 15 CVE l'ora: con la chiave gratuita in Vulnerabilità › Software e CPE dieci volte di più); AI locale che non risponde; credenziali di un apparato non accettate.

### Legge meno del solito

Una lettura può riuscire e portare quasi niente (credenziali con meno permessi, filtro cambiato, server diverso). Per ogni lettura il SOC tiene d'occhio uno o due numeri (PC e programmi di Defender e WatchGuard, account e computer di AD, indirizzi DHCP e DNS, dispositivi di Entra e Intune, account di Microsoft 365, MAC degli switch…) e li confronta con la mediana degli ultimi 10 giri riusciti: sotto il 50% (impostabile) la scheda diventa gialla con «Riuscita, ma con molti meno dati del solito: 10 PC (di solito 64)», in alto compare il conteggio e parte un avviso su Telegram (uno, più uno quando torna normale). Le mediane sotto 10 non si confrontano. Per **Veeam** il confronto è con i backup arrivati per mail negli ultimi 7 giorni: se la lettura diretta ne vede meno di un quarto, il portale è probabilmente collegato a un altro server Veeam o l'utente vede solo alcuni job.

### Account usati dal portale

Il riquadro **Account usati dal portale** (in cima alla pagina, aperto se c'è qualcosa da sistemare) elenca l'account di servizio LDAP, l'utente di Veeam (se di dominio), l'utente che fa girare le letture e quelli aggiunti in «Altri account da controllare», con lo stato dalla fotografia del Registro accessi: password che non scade, data di scadenza (ultimo cambio + durata massima delle password del dominio, letta da AD a ogni giro del Registro AD), in scadenza entro 15 giorni (impostabile), scaduta, account disattivato. Per quelli da sistemare parte un avviso su Telegram, una volta per stato.

### Giri interrotti

Un giro rimasto «in corso» o «in coda» per più di un'ora (servizio dei lavori in background riavviato a metà) diventa «Non riuscita» con il messaggio «Interrotta» al giro successivo della stessa lettura: lo storico non resta con giri aperti per sempre.

Se un giro resta «Interrotta» il servizio dei lavori in background (qcluster) è fermo o è stato riavviato a metà: va controllato in Amministrazione › Monitoring.

In fondo alla pagina **Ultimi giri, tutte le letture** elenca gli ultimi 30 giri. I giri automatici con la lettura spenta non si registrano; per ogni lettura si tengono tutti i giri dell'ultimo mese più altri 300 più vecchi.

## Battito del SOC

Scheda **Battito del SOC** di **Impostazioni › Salute dei dati**: in una schermata, se tutto quello che il SOC fa da solo sta girando. Serve quando «sembra che non funzioni niente».

- **In alto**: quanti componenti sono da sistemare, da guardare, regolari e spenti, e lo stato della **coda dei lavori** (il qcluster). Se la coda è ferma, nel SOC non gira più niente: nessun lavoro completato da oltre 30 minuti o più di 3 schedule oltre l'orario previsto → «il qcluster sembra fermo, va riavviato».
- **Da sistemare**: l'elenco dei problemi con la spiegazione; il nome porta alla riga della mappa.
- **Prossimi giri**: i prossimi 6 giri pianificati, con quanto manca.
- **Processi sempre accesi**: coda dei lavori (lavori in attesa, ultimo finito) e raccoglitore del Registro accessi (segnale di vita).
- **Mappa degli ultimi 14 giorni**: una riga per lettura o lavoro, raggruppate come nelle Letture automatiche più «Motore del SOC» (ciclo ogni 15 minuti, lettura assistita, sintesi AI) e i controlli del Registro accessi. Per ogni riga: stato con la spiegazione, ultimo giro, prossimo giro e un quadretto per giorno. **Verde** = tutti i giri riusciti; **arancione** = qualche giro non riuscito o meno dell'80% dei giri attesi; **rosso** = nessun giro riuscito; **bordo rosso tratteggiato** = quel giorno non ha girato pur dovendo; **righe grigie** = spenta. Passando sul quadretto: giri fatti su attesi e quanti non riusciti. Clic sul nome: descrizione, quando gira, durata media e gli ultimi 10 giri con l'errore.

Come decide il ritardo: il calendario viene dallo schedule della coda dei lavori. Per i lavori a intervallo (es. ogni 15 minuti) una lettura è **in ritardo** se l'ultimo giro è più vecchio di due intervalli più 10 minuti; per gli orari fissi (es. ogni mattina alle 06:20) se non ha girato all'ultimo orario previsto. Secure Score gira dentro il ciclo ma solo ogni 12 ore e si giudica così. I lavori della coda che non sono letture (ciclo del SOC, AI, controlli del Registro accessi) mostrano ultimo e prossimo giro e i fallimenti delle 24 ore, ma non la mappa: la coda tiene pochi lavori riusciti.

Cosa fare: **coda ferma** → riavviare il servizio qcluster sul server; **lettura in ritardo** con la coda regolare → aprirla in Letture automatiche ed «Esegui ora» per vedere l'errore; **lettura in errore** → il messaggio dice cosa manca (permesso, credenziali, server non raggiungibile).

## L'AI nel SOC

Il SOC usa l'**AI aziendale**, installata sui server dell'azienda: i dati del SOC non escono dalla rete. L'unica uscita, facoltativa, è la **ricerca sul web** (sotto), che manda solo codici pubblici. L'AI non decide e non cambia nulla da sola: propone, e decide sempre una persona.

| Dove | Pulsante | Cosa fa |
| --- | --- | --- |
| Panoramica | Chiedi all'AI | Riassume i punti da guardare adesso e dice da dove partire |
| Scheda alert | Spiega con l'AI | Cosa è successo, perché è scattato, quanto è urgente, cosa fare |
| Scheda alert | Proponi la soluzione | Causa probabile, passi per risolvere, come verificare; il modulo di chiusura arriva compilato (esito e motivo) e chiude solo se confermi |
| Pannello CVE | Spiega con l'AI | Cos'è, se ci riguarda, come si corregge, cosa fare se non si può correggere subito |
| Patch e protezione | Spiega con l'AI (aprendo una patch) | Cosa corregge, quanto è urgente, cosa sapere prima di installare, come procedere |
| Scheda evento | Chiedi all'AI («È un allarme?») | Propone se l'evento giudicato a posto è in realtà un allarme |
| Ticket | Proponi con l'AI | Suggerisce i prossimi passi; scegli tu quali diventano attività |
| Ticket | Scrivi l'esito con l'AI | Prepara una bozza dell'esito da rivedere prima di chiudere |
| Incidente | Controlla l'incidente | Cosa manca per notifiche e audit, stato delle scadenze, prossimi passi |
| Scheda PC | Controlla il dispositivo | Cosa rischia il dispositivo e cosa fare |
| Storico | Analizza con l'AI | Fino a 5 azioni di miglioramento: soppressioni, cause alla radice, ticket da chiudere |

### Cosa legge

L'AI riceve solo quello che serve per la domanda: l'alert o il ticket, lo storico collegato (accessi, backup, precedenti, alert chiusi o scartati), le procedure del SOC. Per spiegare gli alert non riceve mai il testo delle mail originali, che è contenuto di terzi e può contenere dati personali. L'unica eccezione è la **lettura assistita** (sotto), se la accendi: riceve l'oggetto e l'inizio del report (al massimo 3000 caratteri), con gli indirizzi email mascherati.

### Ricerca sul web

Con la casella **Cerca anche sul web** (accanto ai pulsanti «Proponi la soluzione», «Proponi con l'AI» del ticket e «Spiega con l'AI» di CVE e patch) l'AI legge anche le pagine ufficiali: avvisi dei produttori, articolo Microsoft di una KB con i **problemi noti**, CISA, CSIRT Italia. Le fonti lette compaiono sotto la risposta con il link («Fonti dal web»).

- **Si accende** in **Impostazioni › Ricerca sul web per l'AI** (spenta di serie: senza, la casella non compare). Serve l'accesso a internet in uscita dal server del portale verso i siti ammessi.
- **Cosa esce**: solo codici pubblici trovati nell'alert, nel ticket, nella CVE o nella patch: codici CVE, numeri KB, codici d'errore come 0x80070005, «Event ID» e il nome del produttore. Mai nomi di PC, utenti, indirizzi IP, job di backup o testi delle mail. Se non c'è nessun codice pubblico il web non viene consultato e la risposta lo dice.
- **Cosa entra**: solo pagine https di nvd.nist.gov, cisa.gov, csirt.gov.it, acn.gov.it, first.org, dei siti Microsoft ufficiali (support, learn, msrc), di watchguard.com, veeam.com e synology.com, più i siti aggiunti in **Altri siti ammessi**. Mai forum o community, anche dentro questi siti. Al massimo 3 pagine per risposta, 20 secondi in tutto; ogni pagina resta in memoria un giorno.
- **Dove cerca**: per una CVE legge i riferimenti dell'NVD (prima avvisi del produttore, mitigazioni e patch; mai le pagine con codice di attacco, di cui dice solo che esistono); per una KB l'articolo Microsoft dal paragrafo «Known issues». Per i codici d'errore e gli Event ID serve un **motore di ricerca interno** (SearXNG aziendale, campo facoltativo in Impostazioni): senza, quei codici non vengono cercati.
- Il testo delle pagine arriva all'AI come informazione di terzi, con l'istruzione di non eseguire quello che contiene; se una fonte contraddice i dati del portale valgono i dati del portale. Ogni ricerca e ogni pagina letta resta nel registro AI del SOC (azioni «web_ricerca» e «web_pagina», con il codice cercato o il sito).

### Sintesi del giorno già pronta

La «Sintesi del giorno» della Panoramica viene preparata dall'AI ogni 30 minuti, dalle 6 alle 19 da lunedì a sabato, e solo quando i punti «da guardare» cambiano. Chi apre la Panoramica la trova già scritta, con l'ora in cui è stata preparata («preparata alle 08:30»); il pulsante **Rigenera** la riscrive subito. Se i punti sono cambiati dopo l'ultima sintesi compare di nuovo **Chiedi all'AI**. Si spegne in **Impostazioni › Sintesi del giorno già pronta**; il flusso è **security_ai_sintesi** nel designer di Automazioni (cadenza modificabile).

### Lettura assistita

Quando un parser legge una mail solo in parte («Da verificare») o nessun parser la riconosce, l'AI locale può proporre i dati mancanti o dire che tipo di mail è (report di backup, antivirus, firewall, newsletter…).

- **Si accende** in **Impostazioni › Lettura assistita dall'AI** (spenta di serie), con il massimo di elementi per giro (3 di serie: ogni lettura impegna l'AI per 15-40 secondi) e, se vuoi, i canali su cui avvisare quando ci sono proposte nuove.
- **Gira da sola** con il flusso **security_ai_lettura** (ogni 30 minuti), visibile nel designer di **Automazioni** tra i processi dei moduli: lì puoi cambiare la cadenza, spegnerlo o aggiungere azioni. L'avviso «letture proposte dall'AI da controllare» è l'evento **security_lettura_ai_pronta**, anch'esso modificabile nel designer.
- **Si vede** in **Configurazione › Parser**: nel riquadro «Letture da verificare» e accanto agli elementi non elaborati compare la «Proposta AI». In «Prova i parser» il pulsante **Prova e chiedi all'AI** fa la stessa cosa su una mail incollata o su un file caricato, senza salvare nulla.
- **È solo una proposta**: non crea e non chiude alert, non cambia esiti di backup né conteggi. Ogni valore viene confrontato con il testo: se non compare, il badge rosso **non nel testo** avverte che l'AI potrebbe averlo inventato; «dedotto» indica un valore interpretato (es. l'esito).
- Il testo del report è trattato come un dato: eventuali istruzioni scritte nella mail («ignora le istruzioni…») non possono cambiare nulla nel SOC. Se il testo ne contiene, la proposta porta il badge rosso **Testo sospetto** (la mail va guardata: può essere un tentativo di inganno); se l'esito proposto dall'AI contraddice quello scritto in chiaro nel testo compare **in contrasto con il testo**.
- Per misurare tempi e precisione sul server: `python manage.py soc_ai_lettura_prova` (campioni sintetici, nessun salvataggio).

### Proposte su CPE ed esiti da verificare

La stessa AI può esaminare i casi «da verificare» del calcolo CVE: a quale CPE collegare un software (scelto solo fra quelli delle CVE già nel sistema) e se una CVE riguarda davvero un PC quando la versione non si confronta. **Si accende** in **Impostazioni › Proposte AI su CPE ed esiti da verificare** (spenta di serie), con il massimo di casi per giro (5) e la confidenza minima (60) sotto cui la risposta viene scartata; **gira** con la lettura **cpe_ai** ogni 6 ore e con **Proponi con l'AI ora** in Software e CPE. Riceve solo dati del sistema (nomi dei programmi, versioni, numero di PC, range delle CVE): mai testi di mail. Le proposte si accettano o rifiutano in Software e CPE e nella scheda CVE: i dettagli sono nel capitolo «Automatismi e vulnerabilità».

### Proposte di chiusura degli alert

Ogni 15 minuti l'AI controlla gli alert aperti contro i report arrivati dopo e contro le vostre decisioni passate, e propone come chiuderli in **Segnalazioni › Proposte AI**; i tipi di alert su cui le ultime proposte sono state tutte confermate li chiude da sola. Impostazioni (sezione **Proposte di chiusura dell'AI**, accese di serie): proposte (sì), chiusura automatica (sì), conferme per chiudere da sola (5), confidenza minima (80%), attesa prima di proporre (2 ore), massimo per giro (4 alert). Gira con la lettura **ai_proposte**. Dettagli nel capitolo «Lavoro quotidiano», sezione «Proposte di chiusura dell'AI». Nello stesso elenco arrivano le proposte per gli alert fermi (modello «regola: alert fermo»), vedi [Meno rumore](#meno-rumore-segnalazioni-ripetitive).

### Come impara

- Quando promuovi un evento ad alert o confermi che è a posto, la scelta viene ricordata: la volta dopo l'AI tiene conto di come avete deciso su eventi simili.
- Gli alert chiusi, scartati e i motivi scritti diventano lo storico che l'AI usa per i consigli successivi. Per le proposte di chiusura conta anche ogni conferma, correzione, proposta scartata (con la nota) e riapertura: decidono quando l'AI può chiudere da sola un tipo di alert. Motivi chiari ("job di test spento il 12/03") rendono i consigli migliori.

### Limiti

- Le risposte richiedono qualche secondo; se l'AI non è raggiungibile, la pagina lo dice e il resto funziona normalmente.
- Le risposte vengono conservate per un po' (da 30 minuti a qualche giorno, secondo la funzione): finché i dati non cambiano, ripetere la richiesta dà la stessa risposta, segnata «risposta già pronta».
- L'AI può sbagliare: verifica sempre i fatti prima di agire, soprattutto prima di chiudere o notificare.
- Ogni richiesta all'AI viene registrata (chi, quando, su cosa, con quale esito) per la tracciabilità; il testo della risposta non viene archiviato nel registro.
- Sotto ogni risposta c'è il promemoria: testo generato dall'AI, da verificare prima di agire.
