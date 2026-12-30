# Registro accessi (log dei server e amministratori di sistema)

Il Registro accessi raccoglie i log dei server Windows, dei controller di dominio, di SQL Server, di ESXi e vCenter, degli switch, del firewall, del NAS, di Microsoft 365 e delle operazioni amministrative del portale. Tutto finisce in un **archivio sigillato** che vale come registro degli accessi degli amministratori di sistema (provvedimento del Garante del 27/11/2008) e come evidenza per la ISO/IEC 27001 (controlli 5.18, 5.28, 8.2, 8.15, 8.16, 8.17). Sostituisce un prodotto di log management esterno.

## Dove si trova e chi lo vede

Menu del SOC › **Registro accessi**, quattro schede:

| Scheda | A cosa serve |
| --- | --- |
| **Panoramica** | stato della raccolta, riga dei sei numeri delle ultime 24 ore, «Da guardare», «Il registro è a norma?» (si apre da solo se qualcosa è da sistemare, altrimenti clic sul titolo) |
| **Archivi** | ricerca di una persona, un PC o un IP, eventi per tipo, righe originali, filtri ed export |
| **Indagini** | file, stampe e USB per un fatto da chiarire, con motivo, prove e verbale (solo chi configura) |
| **Report** | nove report su un periodo, in PDF, Excel o zip, con i report già prodotti e l'invio programmato |
| **Conformità** | terza riga: Requisiti, Amministratori di sistema, Archivio e sigilli, Verifica annuale, Conservazione e trattamento |

Gli strumenti tecnici stanno in **Impostazioni › Raccolta del registro** (terza riga: Fonti, Server e virtualizzazione, Attività della raccolta, Spazio e manutenzione). Gli account di Active Directory stanno in **Persone e accessi › Account AD**. Senza il permesso qui sotto anche Account AD e Raccolta del registro spariscono dal menu.

**Permesso.** Leggere il SOC non basta: serve l'azione **«Consultare il registro accessi»** (Ruoli e permessi › Security Center), che accende solo il permesso di pagina `security.registro_accessi.view`. Chi configura il SOC la ha già. Senza il permesso le voci del registro non compaiono nel menu e gli indirizzi rispondono con una pagina «accesso negato» (403; per le richieste AJAX un JSON 403). Indagini, download dell'archivio, impostazioni e lettera di nomina restano solo a chi configura il SOC. Dopo l'aggiornamento il permesso va assegnato ai ruoli e poi si preme **Sincronizza i permessi delle pagine**.

**Ogni consultazione resta.** Ricerche, eventi aperti, export, report, download, indagini e modifiche finiscono nell'audit del portale e nel flusso **Consultazioni** dell'archivio sigillato (vedi «Archivio e sigilli»).

## Panoramica

In alto una riga di stato:

- **Raccolta attiva** (pallino verde): il raccoglitore ha dato un segnale negli ultimi 5 minuti; accanto l'ora e le righe archiviate oggi.
- **Raccoglitore fermo** (rosso): nessun segnale da oltre 5 minuti; i log non vengono raccolti e il periodo diventa un'interruzione.
- **Raccoglitore mai partito** (giallo): va installato come servizio (vedi «Raccolta del registro»).
- **Raccolta spenta**: l'interruttore «Raccolta accesa» in Fonti › Impostazioni è spento.
- Poi **Archivio** (ultimo giorno sigillato) e **Ricevuta** (data dell'ultima ricevuta settimanale o «mai inviata»).

**Come iniziare** elenca i passi che mancano (accendere la raccolta, controller di dominio, raccoglitore come servizio, seconda copia, amministratori con nomina, syslog), ognuno con «Vai» per chi configura. Sparisce quando sono tutti fatti.

### Il registro è a norma?

Otto controlli calcolati adesso, ognuno con il titolo che porta alla prova. Il badge dice «N su 8 a posto»; i controlli non ancora valutabili (segno «–») sono contati a parte, con un secondo badge «N non valutabili».

| Controllo | A posto quando |
| --- | --- |
| Raccolta attiva e continua | raccolta accesa, raccoglitore vivo, nessuna interruzione in corso |
| Tutte le fonti rispondono | ogni fonte attiva ha mandato dati nei tempi (la nota dice quali sono ferme) |
| Archivio integro | nessun giorno «non integro» e controllo giornaliero dell'archivio finito negli ultimi 2 giorni (non valutabile finché non c'è un sigillo) |
| Sigilli con chiave (HMAC) | `REGISTRO_LOG_CHIAVE_SIGILLO` è nel config/.env del server |
| Seconda copia aggiornata | NAS o SharePoint impostati e nessun sigillo di più di un giorno fa da copiare |
| Ricevuta dei sigilli a chi non è amministratore | ricevuta inviata negli ultimi **8 giorni** e riuscita |
| Amministratori nominati e rivisti | almeno un amministratore, nomina allegata, revisione non scaduta, nessun account privilegiato senza nomina |
| Verifica annuale degli amministratori | verifica dell'anno registrata (non valutabile se la raccolta è partita dopo) |

**Promemoria dei punti rossi.** Un punto che resta rosso non si dimentica: diventa un **alert nel SOC** (Segnalazioni), una **mail** ai canali scelti in Impostazioni › Avvisi e automatismi › **«Registro accessi: promemoria di Conformità»** (una volta per episodio) e una voce in **«Le mie attività»** › «Registro accessi da mettere a norma» di chi configura il SOC. Partono dopo: fonti che non rispondono 1 giorno, seconda copia ferma 1 giorno, amministratori senza nomina o con revisione scaduta 3 giorni; subito per sigilli senza chiave, ricevuta settimanale e verifica annuale; 30 giorni prima della revisione di una nomina; subito per le letture ferme («La lettura di file, stampe e USB funziona?») e per le fonti «Da guardare» in «Le letture funzionano?». Il controllo gira ogni ora; l'alert si chiude da solo quando il punto torna verde. «Raccolta attiva» e «Archivio integro» hanno già i loro alert (interruttore «Raccolta interrotta o archivio non integro»). Senza canali restano l'alert e la voce in «Le mie attività»; l'interruttore «Ricorda i punti di Conformità da sistemare» li spegne.

**Riepilogo settimanale.** Il lunedì dalle 07:00, ai canali dei promemoria, una mail con: controlli a posto su 8 e quelli da sistemare, letture da sistemare, nomine in scadenza, interruzioni degli ultimi 7 giorni, indagini aperte e sigilli ancora da copiare. Si spegne con «Riepilogo settimanale il lunedì».

### Riquadri e «Da guardare»

Sei riquadri sulle **ultime 24 ore**: **Accessi falliti**, **Cartelle negate**, **Attività degli amministratori**, **Gruppi privilegiati modificati**, **Eventi critici**, **Accessi fuori orario**. Ogni numero si calcola con lo stesso filtro degli Archivi e il clic apre esattamente quelle righe.

**Da guardare**: ultimi **7 giorni**, eventi critici, da guardare e accessi di amministratori fuori orario, silenziati esclusi. Una riga per fatto (stesso tipo, stesso account, stesso sistema), con quante volte e l'ultima ora; la spiegazione si apre sul nome. Si vedono i primi **15** fatti: quando sono di più la riga in alto lo scrive. Il numero «Volte» apre gli Archivi con **Mostra: Da guardare**, account e sistema esatti: le righe sono proprio quelle contate.

## Archivi

Una pagina sola per cercare ed esaminare gli eventi (ha preso il posto di «Consulta»: i vecchi indirizzi aprono questa). A sinistra gli archivi col numero di eventi, a destra ricerca ed elenco.

**Archivi**: **Tutti**, **Accessi**, **Accessi falliti**, **Cartelle negate**, **Amministratori**, **Account e gruppi**, **Sistema e log**, **SQL Server**, **Firewall e VPN**, **Microsoft 365**, **Apparati**. «Amministratori» mostra tutto ciò che hanno fatto gli account privilegiati o con nomina, qualunque cosa sia. «Microsoft 365» e «Apparati» mostrano tutto ciò che arriva da quelle fonti.

**Cercare**: una casella per **persona, PC, indirizzo IP o testo** (es. `mrossi`, `DOMINIO\mrossi`, `PC-UFF12`, `10.0.0.51`) e il **Periodo** (Ultime 24 ore, 7 giorni, 30 giorni, 90 giorni, Un anno, **Date a scelta**). Sotto **Altri filtri**: **Esito**, **Mostra** (Solo amministratori, Fuori orario, Critici, Da guardare), **Tipo di evento**, **Fonte**, **Anche i silenziati**. Il pulsante dice quanti sono attivi. Una riga ripete in parole i filtri in vigore; gli stessi valgono per i file scaricati.

**La giornata.** Se la ricerca riconosce un account, un PC o un IP si apre la scheda scura (per un account: nome dall'anagrafica, «Amministratore», account disabilitato, persona cessata, gruppi privilegiati) con **Primo accesso del giorno**, **Sistemi usati · 7 giorni** (per un PC o un IP: **Persone**) e **Non riusciti · 7 giorni**. Sotto la giornata in ordine di ora, con frecce e calendario, e a lato **PC e sistemi usati** (o **Chi ha fatto accesso**). Pulsanti **Scheda utente** e **Account AD**.

**Come mostrare gli eventi significativi**: **Raggruppati** (di serie: lo stesso evento della stessa persona sullo stesso sistema è una riga; **Vedi tutti** apre le singole volte), **Uno per riga**, **Per persona**, **Per sistema**, **Per provenienza**, **Per tipo di evento** (un clic sul nome filtra). L'ora apre il dettaglio, il nome dell'account la sua giornata.

**Mostra tutto** (senza i numeri a sinistra, che valgono per il periodo): le righe originali di **un giorno**, dal file dell'archivio, nell'ordine di arrivo e 200 alla volta (**Altre righe**). Si filtra per testo, ora di arrivo («Ricevute dalle») e ID evento; ogni riga si apre coi campi originali. La ricerca si ferma dopo **12 secondi** e lo dice: **Continua la ricerca** riparte da lì. Si leggono i giorni ancora conservati.

**Scaricare**: **Excel** e **CSV** fino a **20.000** righe, **PDF** le prime **2000** (non in «Mostra tutto»). In testa periodo, filtri e limite; se il file non è completo c'è scritto. Ogni file scaricato resta tra le consultazioni.

**Solo da un'indagine** (**File**, **Stampe**, **USB**): si vede solo quanti eventi ci sono nel periodo, per tutte le persone insieme anche se è attiva una ricerca. Per aprirli si continua un'indagine aperta o se ne apre una. Quelli degli amministratori sono in **File degli amministratori**.

### Il dettaglio di un evento

Clic sull'ora: l'evento in una frase (es. «Accesso al dominio di mrossi dal PC 10.0.0.51»), **cosa vuol dire**, **quando è normale** e **cosa fare**; sotto i dati dell'evento originale con le etichette in italiano, il giorno, il **flusso** e la riga dell'archivio. I campi tecnici di Windows restano in «Tutti i campi tecnici di Windows». Accanto, gli altri eventi dello stesso account. Ogni apertura resta tra le consultazioni.

### Cosa entra nell'elenco

Il resto resta solo nell'archivio sigillato.

- Accessi veri delle persone: **accesso al dominio** (visto dal controller di dominio, si ripete quando il biglietto Kerberos scade, ogni 10 ore), console, desktop remoto, sblocchi. Gli accessi di rete (cartelle, criteri di gruppo, posta) solo per gli amministratori. Esclusi account dei computer (`$`), account di sistema (anche «SERVIZIO LOCALE», «SERVIZIO DI RETE»), IIS e servizi.
- Accessi non riusciti con il motivo (password sbagliata, utente inesistente, account bloccato…), anche Kerberos e NTLM; **biglietti Kerberos rifiutati (4769)** solo se acceso sulla fonte.
- **Accesso a una cartella condivisa negato** (5145 con esito Errore), archivio Cartelle negate.
- Account creati, eliminati, abilitati, disabilitati, bloccati, password reimpostate; aggiunte e rimozioni dai gruppi (critico se è un gruppo di amministratori).
- **Oggetto di Active Directory creato, modificato o eliminato** (5136, 5137, 5141), **Criterio di gruppo (GPO)** cambiato, **Criteri del dominio cambiati** (4739: password, blocco, Kerberos; critico).
- **Credenziali di un amministratore usate esplicitamente** (4648, solo se l'account usato è privilegiato).
- SQL Server: accessi non riusciti (18456 con il motivo), accessi di `sa` e degli amministratori, SQL Server Audit (33205), se acceso sulla fonte.
- Registro eventi cancellato, criteri di audit modificati, servizi installati, attività pianificate, orologio cambiato, avvii e arresti (solo quando li fa una persona, non Windows da sé).
- Syslog: accessi SSH e alla console di gestione (ESXi, vCenter, switch Cisco e Aruba, WatchGuard Firebox, Synology DSM, iLO, iDRAC), accessi rifiutati, SSH o shell abilitati, `sudo`, configurazioni cambiate.
- Firewall WatchGuard Firebox (sezione **Firewall e VPN**, riconosciuti dal Message ID di Fireware o, se manca, dal testo): **intrusioni IPS**, **virus** del Gateway AntiVirus, **minacce APT**, **traffico verso una botnet**, **domini pericolosi** (DNSWatch), **siti con cattiva reputazione**, **attacchi di rete respinti** (flood, scansioni, spoofing), **indirizzi bloccati temporaneamente**, **tunnel VPN tra sedi** su/giù ed errori IKEv2, **interfacce e collegamenti internet** (link, controllo del link, SD-WAN), **cluster**, **licenze e certificati** scaduti o in scadenza, configurazione cambiata, autenticazioni degli utenti (anche VPN) e accessi **Mobile VPN with SSL**. Per le minacce l'indirizzo è quello del PC interno. Il traffico normale (consentito e negato) resta solo nell'archivio.
- Microsoft 365: modifiche amministrative (ruoli, utenti, gruppi, criteri, app), accessi non riusciti, accessi degli amministratori, **accesso da un Paese mai visto per l'account**.
- NOVICROM HUB: operazioni amministrative del portale (permessi, utenti, gruppi, impostazioni, impersonazioni, accessi degli amministratori e accessi non riusciti).

Lo stesso accesso (stessa persona, stesso tipo, stesso PC) entro 10 minuti compare una volta; nell'archivio restano tutti. Etichette: **admin** = account privilegiato o amministratore di sistema; **fuori orario** = fuori dall'orario di lavoro impostato o nel fine settimana. Quando cambiano le regole, al riavvio il raccoglitore rifà l'elenco degli ultimi 31 giorni rileggendo l'archivio (che non cambia) senza mandare alert.

### Silenziare un evento che si ripete

**Silenzia…** su una riga (solo chi configura il SOC): vale per quell'account, quel sistema e, se si vuole, quella descrizione; **motivo** obbligatorio; durata **Sempre**, 7, 30 o 90 giorni. Gli eventi silenziati non compaiono nell'elenco, in «Da guardare», nei riquadri e negli alert; restano nell'archivio, nei report e nella giornata, e si rivedono con «Anche i silenziati». Le regole sono in **Regole di silenzio** e in Impostazioni › **Soppressioni e silenzi**: **Spegni**, **Riaccendi**, **Elimina** rimettono subito in vista anche gli eventi passati.

Non si possono silenziare: **registro eventi cancellato**, **registro svuotato**, **criteri di audit modificati**, **aggiunta a un gruppo di amministratori**, **criteri del dominio cambiati**. Il messaggio dice: «… non si può silenziare: è un evento critico che resta sempre in vista». Account creati o eliminati si silenziano solo per un account preciso e mai se l'account è di un amministratore di sistema.

### Come diventano alert nel SOC

Gli eventi importanti diventano alert secondo gli interruttori di Impostazioni › Avvisi e automatismi. Alcune categorie sono raggruppate, per non riempire le Segnalazioni:

- **Criteri di audit modificati**: un alert per macchina e giorno, con il numero di eventi nel titolo. È **alto** su controller di dominio e server (ruolo della fonte), **medio** sui PC. Sui PC si chiude da solo dopo 24 ore senza altri cambi; su DC e server resta aperto finché qualcuno lo guarda. Se la stessa macchina li cambia in almeno 3 giorni negli ultimi 7, il titolo dice **«instabile»**.
- **Servizio installato**: alert solo su controller di dominio e server, e solo per un servizio che nel parco non si è visto installare negli ultimi 30 giorni. Gli altri restano qui nel registro e nei report.
- **Criteri del dominio cambiati**: servizi installati, aggiunte a gruppi di amministratori e account creati sullo stesso controller di dominio entro un'ora finiscono nello **stesso alert** dei criteri.
- **Raccolta interrotta**: l'alert si chiude da solo quando la raccolta riprende.
- **Firewall** (titoli che iniziano con «Firewall:»): minacce **un alert per PC, tipo e giorno** con il numero di rilevamenti e il nome del PC (da WatchGuard Endpoint Security o dal DHCP); **tunnel VPN giù** da più di 15 minuti e **interfaccia giù** da più di 5 (si chiudono da soli quando il Firebox scrive che sono tornati su); controllo del link e SD-WAN, e cluster, un alert al giorno (chiuso dopo 24 ore senza nuovi problemi); **licenze** scadute (alto) o in scadenza entro 30 giorni (medio), un alert per licenza al mese.

## Report

Si sceglie il periodo con i chip **Mese**, **Trimestre**, **Anno** o **Personalizzato** (dal / al), poi **Applica**. Di serie il mese in corso; la fine non va mai oltre oggi. La riga sotto dice il periodo, il limite di **5000** righe per report e quanti giorni sono sigillati su quelli attesi.

| Report | Contenuto |
| --- | --- |
| Accessi non riusciti | tentativi falliti e account bloccati su dispositivi, server, apparati, SQL Server e Microsoft 365 |
| Attività degli amministratori | tutto ciò che hanno fatto gli account privilegiati e gli amministratori nominati |
| Modifiche ad account e gruppi privilegiati | account, gruppi di amministratori, GPO, criteri del dominio |
| Cartelle negate | accessi negati alle cartelle condivise, per persona e cartella |
| Integrità e continuità dell'archivio | sigilli per giorno e flusso, verifiche, copie, interruzioni |
| Chi ha consultato il registro | ricerche, eventi aperti, export, download, modifiche (solo chi configura) |
| Conservazione e cancellazioni | durata per flusso, giorni eliminati, manutenzione |
| Verifica annuale degli amministratori | verbale dell'anno in cui finisce il periodo, dai riepiloghi mensili |
| Pacchetto per l'auditor (zip) | tutti i report in PDF ed Excel, i sigilli, `INDICE.txt` e `SHA256SUMS.txt` (solo chi configura) |

In testa a ogni PDF ed Excel periodo e filtri; in fondo i **sigilli del periodo per flusso** e l'**impronta SHA-256** del contenuto. I report leggono anche gli eventi silenziati (completezza) e mai file, stampe e USB. Il pannello **Sigilli del periodo per flusso** (si apre da solo se qualcosa non va) dice per ogni flusso sigillati, attesi, integri, non integri, da verificare, file eliminati e sigilli con chiave.

**Controllare il pacchetto**: estratto lo zip, nella cartella `sha256sum -c SHA256SUMS.txt` (o `Get-FileHash` su Windows) conferma che nessun file è cambiato.

**Report prodotti**: gli ultimi 30, con periodo, righe, chi li ha prodotti (o a chi sono stati mandati) e impronta. **Scarica** riprende lo stesso file. Il file si tiene, cifrato, quanto **il più breve dei flussi da cui legge i dati** (es. «Accessi non riusciti» quanto gli accessi): poi compare «file tolto» e resta solo l'impronta. Un report tolto risponde 404.

**Invio programmato** (solo chi configura, spento di serie): per ogni report **Acceso**, frequenza (Ogni settimana, mese, trimestre, anno), formato e destinatari. Ogni mattina alle **06:40** parte l'ultimo periodo chiuso, una volta sola. Per i report che controllano gli amministratori (Attività degli amministratori, Modifiche ad account e gruppi privilegiati, Integrità, Chi ha consultato, Verifica annuale, Pacchetto) gli indirizzi degli amministratori di sistema vengono rifiutati, anche quando sono la loro casella personale (stessa persona in anagrafica). L'esito dell'ultimo invio è nella colonna «Ultimo invio».

## Conformità

Terza riga: **Requisiti**, **Amministratori di sistema**, **Archivio e sigilli**, **Verifica annuale**, **Conservazione e trattamento**.

### Requisiti

La tabella R1-R17 (Garante, GDPR e ISO 27001) con lo stato calcolato adesso: **A posto**, **Da guardare**, **Da sistemare**, **Non valutabile**; O = obbligo di legge, BP = buona pratica. Ogni riga dice perché e porta alla prova.

**Orologi delle fonti**: scarto tra ora di ricezione e ora dell'evento, soglia **60 secondi**. Per i server Windows si usa la mediana delle ultime 15 letture; per il syslog lo scarto di ogni messaggio. PC del dominio ed eventi inoltrati (WEF) sono esclusi perché letti in differita. Oltre la soglia, in Fonti compare «orologio sfasato di N s»: va sistemato NTP o il fuso orario.

### Amministratori di sistema

L'elenco richiesto dal Garante: nome, dipendente o fornitore esterno, **account usati** (separati da virgola), sistemi, data di nomina, **lettera di nomina in PDF**, prossima revisione, revoca. Un amministratore non si cancella: si mette la data di revoca. La lettera di nomina si scarica solo con il permesso di configurazione del SOC (altrimenti 403) e ogni download resta tra le consultazioni. Gli account scritti qui e le caselle della stessa persona in anagrafica servono a riconoscere i loro eventi e a rifiutarli come destinatari di ricevute e report di controllo.

### Archivio e sigilli

**Flussi.** Il raccoglitore classifica ogni riga prima di scriverla, in quest'ordine:

1. **Consultazioni**: chi ha consultato, esportato o configurato il registro;
2. **Riservati**: file, stampe e USB, anche se li fa un amministratore;
3. **Amministratori**: ogni evento di un account privilegiato o con nomina e gli accessi amministrativi per natura (console di un apparato, `sa` di SQL Server, amministratore del portale);
4. **Amministratori**: operazioni amministrative di chiunque (account, gruppi, GPO, criteri, servizi, audit, registro cancellato, configurazioni);
5. **Apparati**: syslog senza un account riconosciuto;
6. **Accessi**: tutto il resto (accessi, uscite, tentativi falliti degli utenti).

Ogni flusso ha un file per giorno, `AAAA/MM/<flusso>/registro-AAAA-MM-GG.jsonl` (compresso a fine giornata), con la sua catena e il suo sigillo. I file di prima dei flussi restano come **Storico (prima dei flussi)**, leggibili e verificabili. Una riga che arriva in ritardo (Microsoft 365, portale, a cavallo della mezzanotte) va nel file del giorno in corso, mai in un giorno già sigillato; l'ora vera dell'evento resta nella riga.

**Riquadri in alto**: **Giorni sigillati** e **Giorni non integri** (giorni distinti, qualunque flusso), **Sigilli da copiare** nella seconda copia, **Sigilli nuovi** («Con chiave», HMAC-SHA256 v2, oppure «Senza chiave» in rosso), **Consultazioni da archiviare** (consultazioni già nell'audit in attesa che il raccoglitore le scriva: le scrive ogni minuto; gialla oltre 500).

**Giorni**: un sigillo per giorno e flusso, legato al sigillo del giorno prima dello stesso flusso; chip per flusso, colonna **Flusso**, righe, dimensione, **Integro** / **Non integro** / **Da verificare** / «File eliminato a fine conservazione», seconda copia. Ogni giorno vengono ricontrollati i 7 giorni verificati da più tempo, un po' alla volta: circa 2 minuti a ogni giro del controllo (ogni 5 minuti), poi si riprende da dove si era. Un file la cui verifica si interrompe a metà si salta fino al giorno dopo e resta scritto in Attività; **Verifica gli ultimi 2 mesi adesso** lo fa su richiesta. **File** e **Sigillo** (solo chi configura) scaricano `registro-<flusso>-AAAA-MM-GG.jsonl.gz` e il suo `.sigillo.json`.

**Sigilli con e senza chiave.** Con `REGISTRO_LOG_CHIAVE_SIGILLO` nel config/.env del server i sigilli nuovi sono **v2** (HMAC-SHA256): senza la chiave nessuno può rifare un sigillo valido. Senza chiave restano **v1** (SHA-256) e il controllo «Sigilli con chiave» è rosso. I sigilli v1 di prima restano verificabili. Un sigillo v1 nato dopo un sigillo v2 dello stesso flusso, o che l'audit ricorda come v2, risulta **non integro**: è il segno di qualcuno che ha rifatto un giorno senza la chiave.

**Ricevuta settimanale.** Ogni lunedì alle 07:00 l'elenco dei sigilli (giorno, flusso, righe, versione, sigillo) va per mail ai destinatari di Fonti › Impostazioni › **«Ricevuta settimanale dei sigilli a»** (direzione, DPO, RDD). Gli indirizzi degli amministratori di sistema, anche personali, vengono rifiutati sia al salvataggio sia all'invio. La ricevuta comprende anche i sigilli nati in ritardo per giorni già coperti da una ricevuta precedente. È la copia fuori dal server con cui confrontare i sigilli: chi ha la chiave e il server potrebbe rifare tutto, chi riceve la mail no.

**Seconda copia** su cartella di rete (`AAAA/MM/<flusso>/`) e/o SharePoint (cartella dell'audit, `registro-log/AAAA/<flusso>`). Un file già presente con contenuto diverso non viene sovrascritto: il giorno resta da copiare con il messaggio «esiste già con un contenuto diverso: non sovrascritto, controllare chi l'ha cambiato».

**Come si verifica senza il portale** (dettaglio apribile): le regole per rifare catena e sigillo. In breve: ogni riga porta `x = SHA-256(x della riga prima + riga senza x)`; la prima parte da `SHA-256('registro_log|<flusso>|AAAA-MM-GG')` (per lo storico `registro_log|AAAA-MM-GG`); il sigillo è `SHA-256` (v1) o `HMAC-SHA256(chiave, …)` (v2) del testo `vN|AAAA-MM-GG|<flusso>|righe|hash_ultima_riga|sha256_file|hash_precedente`. Lo stesso testo è nel campo «come verificare» di ogni `.sigillo.json`, che ha anche il campo «flusso». Ogni sigillo è scritto anche nell'audit del portale: per alterare un giorno senza farsi scoprire bisognerebbe alterare due catene, la seconda copia e le ricevute.

**Interruzioni della raccolta**: raccoglitore fermo, fonte senza messaggi oltre la soglia, lettura non riuscita, eventi sovrascritti prima della lettura, messaggi scartati, scrittura dell'archivio non riuscita, file riparato. Quelle di almeno **30 minuti** vanno giustificate con una frase: entrano nella verifica annuale.

### Verifica annuale

Una volta l'anno il titolare verifica l'operato degli amministratori (Garante, punto 4.4). Si sceglie l'anno; la **lista di controllo**:

- elenco degli amministratori presente e ogni nomina allegata;
- nessun account con privilegi senza nomina;
- registro completo per l'anno (giorni sigillati su attesi) e archivio integro;
- seconda copia dell'archivio;
- interruzioni di almeno 30 minuti giustificate;
- **Numeri dai riepiloghi mensili dell'archivio**: i numeri dei mesi chiusi vengono dai riepiloghi calcolati sull'archivio sigillato, quindi «Alleggerisci il catalogo» non li cambia; la voce dice quali mesi sono ancora contati dal catalogo e se mancano file;
- nessuna cancellazione dei registri né modifica dell'audit.

Sotto, per ogni amministratore accessi, fuori orario, non riusciti, modifiche sensibili e sistemi più usati. **Scarica il PDF** produce il verbale con l'impronta SHA-256 (anche in Excel dalla scheda Report). Chi verifica scrive data, nome, esito (Conforme, Conforme con rilievi, Non conforme), rilievi e azioni e preme **Registra la verifica**. I riepiloghi dei mesi chiusi si calcolano di notte alle 03:20, al massimo due mesi per notte.

### Conservazione e trattamento

**Flussi e conservazione**: per ogni flusso contenuto, finalità, base giuridica, mesi di conservazione con il minimo, sigilli (con i non integri) e quanti giorni sono oltre la durata («eliminati al prossimo giro notturno»).

| Flusso | Di serie | Minimo |
| --- | --- | --- |
| Amministratori | 12 mesi | 6 mesi, non riducibile (Garante) |
| Accessi | 6 mesi | 1 mese |
| Riservati (file, stampe, USB) | 3 mesi | 1 mese |
| Apparati | 3 mesi | 1 mese |
| Consultazioni | 24 mesi | 12 mesi |

Le durate si cambiano in Raccolta del registro › Fonti › Impostazioni, **Conservazione per flusso**; sotto il minimo il modulo rifiuta («Il provvedimento del Garante chiede almeno 6 mesi»). La durata si conta in mesi di calendario più un giorno di margine. Lo storico di prima dei flussi tiene la durata più lunga dei flussi di dati; le sue voci nell'elenco seguono il flusso in cui finirebbero oggi. Oltre la durata il file viene eliminato e il sigillo resta con la data di eliminazione. La seconda copia sul NAS o su SharePoint non viene ripulita dal portale: va impostata la stessa conservazione lì.

**Scheda per il registro dei trattamenti** (art. 30 GDPR): finalità, categorie di interessati e di dati, destinatari, misure, durate; **PDF** ed **Excel**. È una proposta: il registro vero resta del titolare. Comprende anche gli accessi a Microsoft 365 che il SOC tiene 30 giorni (vedi sotto).

**Backup e ripristino**: ultimo backup del database del registro, ultima copia dell'archivio, ultima prova di ripristino. «In regola» quando c'è una prova riuscita negli ultimi **12 mesi** e copia e backup sono recenti. **Registra una prova di ripristino** (solo chi configura): data, cosa (file dell'archivio dalla seconda copia, database del registro dal backup, entrambi), esito, come è andata.

## Raccolta del registro

Impostazioni › **Raccolta del registro**, terza riga: Fonti, Server e virtualizzazione, Attività della raccolta, Spazio e manutenzione.

### Fonti

**Le letture funzionano?** In testa alla pagina, una riga per fonte attiva, solo numeri:

- **Ultima lettura** e minuti trascorsi (i server Windows si rileggono ogni minuto);
- **Righe ultime 2 ore** e **una settimana fa** nelle stesse ore (servono 7 giorni di dati);
- **Registro Security del server**: quante ore copre, MB usati su massimi, misurato dal raccoglitore ogni 6 ore;
- **Stato**: **Funziona**, **Da guardare** o **Non risponde**. Da guardare quando: righe sotto il **20%** della settimana prima (con almeno 100 righe di base), ultima lettura oltre **15 minuti** fa, tre letture di fila che lasciano «ancora righe da leggere» (arretrato), registro pieno che copre meno di **72 ore** (con la dimensione consigliata per 7 giorni) o che non sovrascrive.

Con il raccoglitore fermo calo e ritardo non si segnalano: c'è già l'interruzione «Raccoglitore fermo». Le fonti da guardare diventano promemoria di Conformità e righe di Impostazioni › Fonti dei dati.

- **Server Windows (lettura diretta)**: il server del portale legge i registri del server indicato, senza agent. Serve l'account del raccoglitore nel gruppo **Event Log Readers** e la regola firewall «Gestione remota registro eventi (RPC)». «Cosa leggere»: **Accessi e amministrazione** (consigliato) o **Tutto il registro**. Due interruttori in più: **Server SQL: accessi a SQL Server** (legge anche il registro Application) e **Biglietti Kerberos rifiutati (4769)** (solo controller di dominio, spento di serie perché rumoroso).
- **Tutti i PC del dominio**: come BusinessLog, il raccoglitore legge ogni PC (vedi «PC del dominio»).
- **Eventi inoltrati (WEF)**: una sola fonte per tutti i server che inoltrano a questo.
- **Syslog**: ESXi, switch, firewall, NAS, iLO/iDRAC e Linux mandano i messaggi al server del portale; solo dagli indirizzi IP scritti nella fonte. Per il firewall c'è **Aggiungi il firewall WatchGuard** (fonte syslog già compilata con «Che cos'è» = Firewall); gli indirizzi che mandano syslog senza essere in una fonte hanno **Aggiungi come firewall** e **come altro apparato**.

**Firewall WatchGuard Firebox (Fireware 12.x), passo per passo:**

1. Qui: **Aggiungi il firewall WatchGuard**, scrivere l'indirizzo IP da cui il Firebox manda i log e salvare; in Impostazioni deve essere acceso **Ricevi syslog** (porta 514).
2. Nella Web UI del Firebox: **System › Logging › Syslog Server**, spuntare «Send log messages to these syslog servers», **Add**: IP del server del portale, porta **514**, formato **Syslog** (non IBM LEEF), spunte **The time stamp** e **The serial number of the device**.
3. Categorie (facility): **Alarm** (Local0) ed **Event** (Local2) sempre; **Traffic** (Local1) solo se si vuole l'archivio del traffico (molte righe, restano solo nell'archivio); **Diagnostic** (Local3) e **Performance** (Local4) no.
4. Nelle policy verso internet e nei proxy HTTP/HTTPS/SMTP attivare **Send a log message** per IPS, Gateway AntiVirus, APT Blocker, DNSWatch e Botnet Detection.
5. Salvare la configurazione del Firebox: entro pochi minuti la fonte passa a «Riceve» e la sezione **Firewall e VPN** si riempie. Gli accessi Mobile VPN SSL entrano anche nello **storico VPN** del SOC in tempo reale; il report CSV del giorno dopo non li duplica (stesso utente, IP e ora entro 5 minuti) e completa la fine della sessione se manca.

**Il syslog di Fireware non è cifrato**: mandarlo solo sulla rete interna o di gestione, mai attraverso internet. Il Firebox accetta fino a 3 server syslog, quindi questo convive con WatchGuard Cloud.
- **Microsoft 365 / Entra ID**: nessuna lettura in più, prende le righe che il SOC legge già da Entra. Si crea come le altre (basta una); servono, in Impostazioni › Avvisi e automatismi, **«Leggi le modifiche amministrative di Entra»** e/o **«Segnala gli accessi sospetti a Microsoft 365»**.
- **NOVICROM HUB**: le operazioni amministrative dell'audit del portale. Si crea come le altre (basta una).

Le righe di Microsoft 365 e del portale aspettano in una coda finché il raccoglitore non le scrive: se il raccoglitore è fermo non si perdono.

**Prova** legge l'ultimo evento di ogni registro senza archiviare nulla. Parte con l'account del portale (app pool di IIS), mentre il raccoglitore usa quello del suo servizio: l'ultima riga della prova dice quali sono. Sotto «Ultimo messaggio»: **nuovo tentativo alle …** (riprova dopo 1, 2, 4, 8, 16 e poi ogni 30 minuti) e **orologio sfasato di N s** (oltre 60 secondi). **Avvisa se muta per più di (ore)**: oltre la soglia nasce l'interruzione «Fonte senza messaggi».

**Impostazioni**: raccolta accesa, **Conservazione per flusso** (Amministratori, Accessi, Riservati, Apparati, Consultazioni del registro, in mesi), cartella dell'archivio, seconda copia (cartella di rete, SharePoint), conferma dei controlli sui lavoratori, account dei raccoglitori di log, **Ricevuta settimanale dei sigilli a** (con **Manda una ricevuta di prova**: una mail di prova agli indirizzi già salvati, nessun sigillo segnato come mandato), syslog, orario di lavoro. Le modifiche arrivano al raccoglitore entro 5 minuti. Se cambia la cartella dell'archivio il raccoglitore sposta lui i file.

**Account dei raccoglitori di log**: gli account dei programmi che leggono i registri di tutti i server (es. BusinessLog durante il passaggio). I loro accessi restano nell'archivio ma non riempiono «Attività degli amministratori»; se svuotano un registro compare «Registro svuotato da un raccoglitore autorizzato».

**Insieme a BusinessLog durante il passaggio**: in BusinessLog spegnere **«Cancella Registro»**, scriverne l'account in «Account dei raccoglitori di log», tenere i due sistemi insieme almeno un mese confrontando le stesse giornate.

**Impostazioni del dominio da preparare (GPO)**:

- file server: «Condivisione file dettagliata» con **Errore** (per le share negate);
- controller di dominio: «Modifiche al servizio directory» con la voce di controllo (SACL) sul dominio, e «Modifica criteri di autenticazione» (per il 4739);
- SQL Server: «Controllo accessi» almeno sugli accessi non riusciti; per l'audit, SQL Server Audit verso il registro Application.

### PC del dominio

Pagina aperta dal pulsante **PC** di una fonte «Tutti i PC del dominio». L'elenco arriva da Active Directory (computer abilitati dell'unità organizzativa scelta, usati negli ultimi 60 giorni, senza i server già fonte a sé), ogni 6 ore o con **Aggiorna l'elenco da Active Directory**.

- Ogni PC acceso si rilegge ogni 10 minuti, 8 alla volta; un PC **spento** si riprova dopo 15 minuti e non è un errore.
- **Errore** (accesso negato, firewall): nuovo tentativo dopo 1, 2, 4… fino a 30 minuti.
- **Escludi** / **Includi** toglie o rimette un PC.

Sui PC servono le regole del firewall «Gestione remota registro eventi» e un account che legga il registro Security.

**Il raccoglitore come servizio di Windows**: processo sempre acceso come il qcluster (task `\PortaleNovicrom\RegistroLog_<ambiente>`, stesso account), riparte da solo dopo riavvii e aggiornamenti. Installazione: `deployment\scripts\install-registro-log-task.ps1`. Il controllo dell'infrastruttura `registro_log` (Centrale di comando) avvisa se si ferma o se l'archivio non è integro.

### Server e virtualizzazione

**Prova connessione** (nella scheda dell'apparato) prova indirizzo, utente e password scritti nel modulo, senza salvarli, in al massimo 20 secondi: dice se le credenziali sono accettate o perché no. Senza password nel modulo usa quella salvata. L'errore «InvalidLogin» di vSphere compare come «Utente o password non accettati».

vCenter (o i singoli ESXi) e iLO/iDRAC letti ogni ora in sola lettura: host non connessi o con allarmi, **SSH o ESXi Shell accesi**, NTP non configurato, lockdown disattivato, datastore sotto il 15% libero, **snapshot più vecchi di 3 giorni**; salute dell'hardware diversa da «OK», server spento. Le versioni entrano nell'inventario software del SOC e nel calcolo delle CVE.

### Attività della raccolta

- **Raccolta ed elaborazione**: ogni lettura che ha portato righe o un errore, avvii e arresti del raccoglitore, elenco rifatto, giorni sigillati, lavori notturni. Si tiene 30 giorni.
- **Consultazioni** (solo chi configura): chi ha cercato o letto cosa: ricerche, eventi aperti, risultati scaricati, indagini, file e sigilli dell'archivio, verbali, lettere di nomina, report, scheda del trattamento, e **«Riquadro del registro visto nella scheda PC o persona»**.
- **Modifiche alla configurazione** (solo chi configura).

### Spazio e manutenzione

**Seconda copia**: se ci sono sigilli da copiare il ciclo ci riprova **ogni ora** (oltre al giro notturno); la riga dice l'ultimo tentativo automatico, quanti sigilli ha copiato e l'eventuale errore. Dimensione del database e dell'archivio, voci nell'elenco, spazio libero (giallo sotto 10 GB, rosso sotto 2 GB), ultimo backup, archivio per mese e per flusso con le durate di ogni flusso. **Interventi** (solo chi configura, uno per tipo alla volta): **Backup del database**, **Copia ora**, **Conservazione** subito, **Alleggerisci il catalogo** (toglie dal database le voci vecchie: restano nell'archivio e i riepiloghi mensili non cambiano), **Rifai il catalogo** degli ultimi giorni (fino a 31). Ogni operazione resta tra le consultazioni.

## Account AD

In **Persone e accessi › Account AD**: gli account di Active Directory letti via LDAP ogni 6 ore, in sola lettura, abbinati alla persona dell'anagrafica. **Da sistemare**: ex dipendenti con l'account attivo (critico), amministratori senza nomina (anche tramite gruppi annidati), account senza una persona, account di servizio senza responsabile, account non usati da oltre 90 giorni, password che non scadono, password di krbtgt più vecchia di 180 giorni. Chi configura il SOC cambia il tipo e il responsabile; **Aggiungi la nomina** apre la scheda dell'amministratore già compilata.

## File degli amministratori

Scheda **File degli amministratori** (Registro accessi): cosa hanno fatto su file, stampe e chiavette USB gli **account privilegiati** (gruppi di amministratori in Active Directory) e gli **amministratori di sistema nominati**. È sempre consultabile da chi ha «Consultare il registro accessi», perché il provvedimento del Garante chiede di registrare e verificare proprio la loro attività; i file delle altre persone restano nel flusso Riservati e si vedono solo in un'indagine. 

- **La lettura di file, stampe e USB funziona?** Una riga per fonte con file, stampe o USB accesi: cosa raccoglie, ultima lettura, ultima riga arrivata, righe nelle ultime 24 ore (per tipo) e 7 giorni, stato **Funziona** / **Ferma** (nessuna riga da oltre **72 ore**) / **Mai arrivate righe** (GPO di audit o voci di controllo SACL mancanti) / **Fonte non letta**. Solo numeri di tutte le persone, mai nomi né file. Una fonte Ferma o senza righe diventa un promemoria di Conformità (alert nel SOC, mail, «Le mie attività»). Lo stesso riepilogo è in testa alla pagina Indagini.
- **Riquadri** Aperti, Modificati o salvati, Eliminati, Permessi cambiati, Stampati, Chiavette USB: il clic filtra la tabella, un secondo clic toglie il filtro.
- **Filtri**: file, cartella, stampante o sistema; amministratore; operazione; fonte; periodo (24 ore, 7, 30, 90 giorni: il flusso Riservati si tiene 3 mesi di serie).
- **Tabella**: quando (apre l'evento sigillato), amministratore (filtra), operazione, file o cartella, programma, sistema, PC di provenienza; 100 righe per pagina. **Excel** e **CSV** fino a 20.000 righe con i filtri in testa.
- **Cartelle sensibili** (riquadro in fondo, le scrive chi configura): una per riga, basta una parte del percorso (es. `\Amministrazione\`). Le righe che le toccano sono evidenziate («cartella sensibile»), si filtrano con **Solo cartelle sensibili** e sono una colonna dell'export. Se un amministratore vi **elimina un file o ne cambia i permessi** nasce un alert nel SOC (interruttore «Un amministratore elimina file o cambia permessi in una cartella sensibile»).
- Ogni apertura della pagina e ogni file scaricato restano tra le **consultazioni** («File degli amministratori consultati», «… scaricati»).

## Indagini: file, stampe e USB

Accessi ai file, stampe e dispositivi USB sono **controlli sull'attività delle persone** (art. 4 dello Statuto dei lavoratori, GDPR):

- si accendono sulle fonti solo dopo la conferma **«Informativa ai dipendenti e accordi verificati»** in Fonti › Impostazioni;
- vanno nel flusso **Riservati** (3 mesi di serie), anche quando li fa un amministratore, e **non compaiono** in Panoramica, Archivi, dettagli, report o verifica annuale;
- si consultano **solo dentro un'indagine** (scheda **Indagini**, solo chi configura il SOC), da aprire quando è stato rilevato un problema.

**Quando**: c'è un fatto da chiarire (file spariti, sospetto che dei disegni siano usciti). Non serve a controllare come lavora una persona.

**Aprire un'indagine**: dalla scheda **Indagini**, da Archivi › File, Stampe o USB, oppure con **Apri un'indagine** nella scheda di una persona, nella scheda di un PC e negli alert su file a raffica e USB collegata a un server (persona o PC, giorno e numero dell'alert sono già scritti: resta il motivo). **Cosa si compila**: **Su cosa indaghi** (*Una persona*: account; *Un PC o un server*: nome o IP; *Un file, una cartella, una stampante o una chiavetta*: parte del nome; *Tutti, nel periodo*), date, riferimento e motivo.

**Dentro**: riquadri **File**, **Stampe**, **USB** e, se ci sono persone indicate, **Accessi** (dove sono entrate nel periodo, anche i non riusciti). Per ogni riquadro i primi 5 nomi per persone, sistemi e file; filtri **Cerca**, **Giorno**, **Operazione**; ogni riga apre l'evento sigillato; **Excel** (20.000 righe) e **CSV** (100.000). Se il periodo parte prima di quanto si conservano i dati riservati, un avviso dice da quando ci sono.

**Prove e verbale**: si spuntano gli eventi che contano e si preme **Aggiungi alle prove** (al massimo 200). Restano scritti nell'indagine con giorno, flusso e riga dell'archivio, anche dopo la chiusura e la scadenza dei dati; **Togli** solo finché è aperta. **Verbale PDF** riporta motivo, periodo, numeri, prove, sigilli dei giorni citati ed esito; se l'indagine è aperta c'è scritto «verbale provvisorio».

**Chiudi l'indagine** con l'esito: da quel momento restano solo le prove scelte e il verbale, gli altri dati non si consultano più da lì; per riguardarli se ne apre un'altra.

Cosa si raccoglie: **Accessi ai file** (*Modifiche, eliminazioni e permessi* oppure *Anche le letture*; le «eliminazioni» fatte da Office e dai CAD sono salvataggi e compaiono come **Salvato**), **Cartelle sorvegliate** (`D:\Dati\Progetti | letture, scritture, eliminazioni`), **Stampe** (evento 307; il nome del documento solo con «Registra anche il nome del documento»), **Dispositivi USB** (chiavette collegate e file copiati, aperti o eliminati su un'unità rimovibile).

Alert nel SOC, senza nomi di file: file eliminati, modificati o copiati su chiavetta a raffica (soglia in 10 minuti, di serie 200) e dispositivo USB collegato a un server. Nella scheda persona del SOC questi alert si vedono solo con «Consultare il registro accessi».

## Nelle schede PC e persona del SOC

Con l'azione «Consultare il registro accessi» la scheda PC ha il riquadro **Chi ha usato questo PC** (scheda «Accessi e rete») e la scheda persona **Dove è entrato** (scheda «Accessi»): ultimi **7 giorni**, riquadri **Accessi**, **Con privilegi**, **Fuori orario**, **Non riusciti**, le prime **10** righe per account o sistema (contati fino a 500), «Apri nel registro». Per la persona si cercano tutti i suoi account: UPN, nome prima della @, mail, alias interi, account AD. Ogni apertura del riquadro resta tra le consultazioni. Chi non ha l'azione non vede i riquadri.

## Alert nel SOC

Impostazioni › Avvisi e automatismi, sezione **Registro accessi**: interruttore generale (spento all'inizio) e uno per tipo: registro cancellato, audit modificato, aggiunta a un gruppo di amministratori, account AD attivo di un ex dipendente, account creato, account bloccato, servizio installato, configurazione di un apparato modificata, accesso di un amministratore fuori orario, accessi non riusciti a raffica (soglia in 15 minuti), raccolta interrotta o archivio non integro, e in più:

- **Accessi negati a raffica sulla stessa cartella condivisa**, con **Accessi negati in un'ora** (di serie 5);
- **Accesso di un account privilegiato senza nomina** (un alert al giorno per account; esclusi account di servizio e raccoglitori);
- **Criteri del dominio cambiati (password, blocco account, Kerberos)**;
- **Accesso a Microsoft 365 da un Paese mai visto per l'account** (serve la fonte «Microsoft 365» e la lettura degli accessi di Entra);
- **Firewall**: **minacce per PC** (IPS, antivirus, APT, botnet, DNSWatch; acceso) con **Rilevamenti per PC in un giorno** (di serie 1); **anche i siti con cattiva reputazione** (spento); **tunnel VPN tra sedi giù** (acceso) con **Tunnel giù da almeno** (15 minuti); **interfacce scollegate e collegamenti internet con problemi** (acceso) con **Interfaccia giù da almeno** (5 minuti); **cambio di ruolo o failover del cluster** (acceso); **licenze e certificati scaduti o in scadenza entro 30 giorni** (acceso); **attacchi di rete respinti** (spento) con **Attacchi respinti in un giorno** (di serie 100). La **configurazione del firewall modificata** segue l'interruttore «Configurazione modificata su un apparato».

Il controllo gira ogni 5 minuti; ogni evento apre al massimo un alert.

**Accessi non riusciti a raffica: tentativi, non eventi.** Con una password sbagliata Windows riprova da solo e ogni controller di dominio registra il suo evento: più eventi dello stesso account dalla stessa provenienza entro **10 secondi** contano come **un tentativo**. L'alert parte alla soglia di tentativi, o al triplo di eventi (password provate da un programma in pochi secondi). Nella scheda dell'alert, con «Consultare il registro accessi», **Da dove arrivano i tentativi** mostra provenienza, motivo e sistema; **Vedi i tentativi** apre Archivi su quell'account e quei 15 minuti, **Tutta la giornata per provenienza** l'intero giorno. Un solo PC a intervalli regolari di solito è una vecchia password salvata.

## Problemi frequenti

- **Un server ha cambiato nome** (es. un controller di dominio sostituito con lo stesso IP): la fonte resta sul nome vecchio e non arriva più nulla. In Fonti aprire la fonte **esistente**, cambiare nome e server, salvare e premere **Prova**. Non creare una fonte nuova: quella esistente riprende da dove era arrivata.
- **«Controllo giornaliero dell'archivio fermo»**: verifica, seconda copia e conservazione non finiscono da più di 2 giorni. Nel log del qcluster cercare «Registro accessi: giro giornaliero, passo …»: l'ultimo passo avviato è quello che non finisce.
- **Pagina «accesso negato» sul Registro accessi** (o JSON 403): manca l'azione «Consultare il registro accessi». Assegnarla al ruolo in Ruoli e permessi › Security Center e premere **Sincronizza i permessi delle pagine**.
- **«Sigilli con chiave» rosso**: manca `REGISTRO_LOG_CHIAVE_SIGILLO` nel config/.env del server; dopo averla scritta riavviare il portale e il raccoglitore. I sigilli vecchi restano v1 e validi.
- **Un giorno «non integro» con «sigillo senza chiave dopo uno con chiave»**: la chiave è sparita dal server o qualcuno ha rifatto il giorno senza chiave. Rimettere la chiave e confrontare il sigillo con la ricevuta settimanale e con la seconda copia.
- **Seconda copia: «esiste già con un contenuto diverso: non sovrascritto»**: nella cartella di copia c'è un file con lo stesso nome ma diverso. Non va sovrascritto: capire chi l'ha cambiato, confrontare le impronte con il sigillo e le ricevute; solo dopo spostare a parte il file sbagliato e premere **Copia ora**.
- **Ricevuta o report «Non inviata/Non inviato: nessun destinatario valido»**: gli indirizzi sono vuoti, non validi o di amministratori di sistema (anche personali). Scegliere persone che non amministrano i server.
- **Un report prodotto con «file tolto» o 404 sul download**: il file è oltre la conservazione del flusso da cui nasce; resta l'impronta. Rifarlo con lo stesso periodo, se i dati ci sono ancora.
- **«Consultazioni da archiviare» che crescono**: il raccoglitore è fermo; le consultazioni aspettano in coda e vengono scritte alla ripartenza.
- **Fonte Microsoft 365 senza righe**: in Avvisi e automatismi sono spente sia «Leggi le modifiche amministrative di Entra» sia «Segnala gli accessi sospetti a Microsoft 365», o manca il permesso Graph `AuditLog.Read.All`.
- **«Registro non trovato» nella Prova**: nel campo vanno i nomi dei registri di Windows (di solito `Security,System`).
- **«Accesso negato al registro eventi»**: l'account del raccoglitore non è in «Event Log Readers» (in italiano «Lettori registri eventi»). Se compare solo nella Prova, guardare l'ultima riga: la prova usa l'account del portale.
- **«Server non raggiungibile per la lettura remota (RPC)»**: nome sbagliato o firewall senza «Gestione remota registro eventi».
- **Interruzione «Eventi sovrascritti prima della lettura»**: registro Security troppo piccolo (almeno 1 GB) o BusinessLog con «Cancella Registro» acceso.
- **Nessuna share negata**: sui file server manca «Condivisione file dettagliata: Errore».
- **Nessun criterio del dominio o GPO**: sui controller di dominio mancano «Modifiche al servizio directory» con la SACL o «Modifica criteri di autenticazione».
- **PC sempre «Mai letti» o «Errore»**: regole del firewall non attive sui PC o account senza permesso sul registro Security.
- **Alert, promemoria o sigilli del Registro fermi**: nel log del qcluster cercare «Registro accessi: passo …»: i passi lunghi scrivono quando partono e quanto durano. Quelli veloci (alert, VPN, promemoria) girano per primi, quelli sull'archivio per ultimi; il giro giornaliero interrotto riprende dal passo che manca.
- **Syslog: nessun messaggio**: porta non aperta nel firewall del server del portale o indirizzo dell'apparato diverso da quello della fonte.
- **Firewall che «Riceve» ma la sezione Firewall e VPN resta vuota**: nel Firebox mancano le categorie Alarm ed Event, o le policy non hanno «Send a log message» per i servizi di sicurezza. Il traffico da solo non entra nel catalogo.
- **Minacce con l'IP ma senza il nome del PC**: l'IP non è tra i PC letti da WatchGuard Endpoint Security né nel DHCP/DNS.
- **Account AD vuoti**: connessione LDAP del portale non configurata nel Setup Wizard.
