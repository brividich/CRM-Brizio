# Backup, VPN, KPI e asset

Le pagine del gruppo **Analisi** del menu SOC: cosa mostrano e come si leggono. Le vulnerabilità hanno un capitolo a parte: [Automatismi e vulnerabilità](/soc/docs/12-automatismi-e-vulnerabilita/#impatto-cve-sugli-asset).

## Backup

La pagina **Backup** legge i report dei backup già arrivati (Synology Active Backup, Veeam). Scegli il periodo: 7, 30 o 90 giorni.

### In alto

- **Esecuzioni riuscite**: percentuale e conteggio di riuscite, con avvisi e fallite.
- **PC e server protetti**: quanti dispositivi compaiono nei report e quanti sono **senza backup riuscito** oltre la soglia (3 giorni di default, si cambia in Impostazioni).
- **Job**: quanti job e quanti **job attesi non arrivati**. I job attesi si definiscono in Configurazione › Backup.
- **Dati trasferiti** e **durata media**.

### Da controllare

L'elenco delle cose da sistemare: job attesi mancanti, **job fermi**, PC con l'ultimo backup fallito, PC senza un backup riuscito recente. Se è vuoto, tutti i PC hanno un backup riuscito recente e tutti i job girano.

**Job fermo**: un job che girava con regolarità (almeno 3 esecuzioni negli ultimi 30 giorni) e non gira da più del doppio del suo intervallo abituale, e comunque da più dei giorni impostati in Impostazioni per i backup. Esempio: «Job «Replication ERP»: nessuna esecuzione da 12 giorni · di solito ogni 12 ore». Vale per i job i cui report non elencano i PC (i report per job di Veeam): per gli altri c'è già il controllo per PC. Non contano i tentativi «(Retry N)», i job una tantum e i messaggi senza oggetti protetti (eventi di connessione, riepiloghi). Con gli avvisi dei backup accesi parte anche un avviso «[SOC] Job di backup fermo», una volta per job e ultima esecuzione.

### Per PC e server

Una riga per dispositivo, con in cima i casi peggiori. La **striscia** mostra le ultime esecuzioni, dalla più vecchia a sinistra alla più recente a destra, con i colori della legenda (riuscito, con avvisi, fallito). Un clic su una riga apre il **pannello laterale** del PC con i suoi alert di backup aperti.

### Per job

Una riga per job di backup. Un clic su una riga apre il **pannello laterale** del job: esecuzioni, dispositivi, alert aperti e ticket. Dal pannello si lavora senza lasciare la pagina: **Prendo in carico** gli alert del job, oppure **Chiudi** scegliendo come (Risolto, Non rilevante, Rischio accettato, Falso positivo) e scrivendo il motivo, che resta su ogni alert. **Apri un ticket** crea il ticket del job con dentro i suoi alert.

### Server e backup

**Backup › Server** risponde a «ogni server è in un backup recente?». I server sono quelli con sistema operativo Windows Server nell'inventario del software (WatchGuard o Defender) e gli asset di tipo Server o Macchina virtuale; i backup sono le macchine elencate nei report degli ultimi 30 giorni. In alto i conteggi: **senza backup**, **backup fallito o fermo** (nessun backup riuscito da più dei giorni impostati), **con backup recente**, **senza backup per scelta**.

Nei report c'è il nome della VM, non sempre quello del server: l'abbinamento automatico prova il nome uguale, il nome tra parentesi delle repliche (es. «_15_10.0.0.10 (novisrv2018)») e poi un nome che contiene l'altro, di almeno 5 lettere (es. MATRIX → SRVMATRIX, segnato «simile»: controllalo). Con il permesso di configurazione del SOC, **Correggi** sulla riga: «È nel backup come…» sceglie la macchina giusta dall'elenco, «Non serve backup perché…» toglie il server dal conteggio con il motivo (resta scritto), «Torna automatico» annulla la scelta. Le scelte finiscono nel registro delle modifiche alla configurazione. In fondo, chiuso, l'elenco delle macchine dei backup non abbinate a nessun server.

I server senza backup o con il backup fermo compaiono anche in **Cosa fare oggi**, in cima alla Panoramica.

Fino al 16/12/2026 la tabella delle macchine delle mail di Veeam non veniva letta (colonne allineate con spazi invece che con tabulazioni): i server Veeam non comparivano in «Per PC e server». La correzione rilegge anche i report già arrivati (migrazione del deploy).

### Più righe insieme

Nelle tabelle **Per PC e server**, **Per job** e nel **Log esecuzioni** si selezionano più righe con le caselle. La barra in alto offre:

- **Apri un ticket**: un ticket solo, con un'attività per PC o job e gli alert aperti collegati;
- **Prendi in carico gli alert**: gli alert nuovi passano a «preso in carico»;
- **Chiudi gli alert**: con esito e motivo obbligatorio. I ticket di backup rimasti senza alert aperti si risolvono da soli.

Gli alert di backup nascono per job: dai PC si agisce sugli alert dei job che li hanno protetti negli ultimi 90 giorni. Un job condiviso da più server ha un alert solo, che vale per tutti i suoi dispositivi. Nel Log le azioni valgono per il job di ogni esecuzione selezionata.

Un clic sul nome apre la **scheda PC** (backup, alert, vulnerabilità e protezione di quel dispositivo). **Log completo** elenca ogni esecuzione con filtri per esito, job, periodo e PC: a video le prime 300, **Scarica CSV** tutte quelle del filtro.

### Una cosa da sapere

- **Veeam** dà l'esito di ogni singola macchina.
- **Synology Active Backup** dà solo l'esito del job intero: tutti i PC del job ne ereditano l'esito e la pagina lo segnala con «esito del job». Un job fallito per un solo PC fa risultare fallito anche gli altri.

Se un PC non compare, il report del job non lo elenca: controlla la configurazione del job sul NAS o su Veeam.

- Un nuovo tentativo di Veeam («Job (Retry 2)») conta come lo stesso job: un alert solo, e il tentativo riuscito chiude il fallimento.
- Le mail di Veeam sul **malware trovato nei backup** non sono esiti di job: non entrano nei conteggi dei backup e aprono un solo alert alto «Veeam: malware nei backup (…)».

### Lettura diretta da Veeam

Con la lettura dall'API di Veeam accesa ([Impostazioni](/soc/docs/16-impostazioni-e-ai/#backup-letti-direttamente-da-veeam)) compare il riquadro **Lettura diretta da Veeam**: stato del collegamento («collegata», «errore» con il motivo), esito dell'ultimo giro e lo **spazio libero di ogni repository**, dal più pieno. Le righe sotto la soglia sono evidenziate e hanno un alert «Repository di backup quasi pieno».

### Prove di ripristino

Un backup vale solo se si riesce a ripristinare (ISO 27001 8.13). In **Backup › Prove di ripristino** si registra ogni prova: data, sistema, job, cosa è stato ripristinato (file, cartella, macchina intera, database), esito **Riuscita** o **Fallita**, durata, chi l'ha fatta, note e un allegato facoltativo (verbale, schermata). Il registro si legge a pagine (si caricano scorrendo); **Scarica CSV** sul registro dà l'elenco completo per l'audit (data, esito, sistema, job, cosa, durata, eseguita da, note, allegato sì/no, alert). In alto: ultima prova riuscita, entro quando serve la prossima (cadenza di **90 giorni** di default, in Impostazioni) e se siamo **in ritardo**.

- Prova **fallita**: il SOC apre da solo un alert alto «Prova di ripristino fallita» collegato alla prova.
- Prova **in ritardo** (o mai fatta): con l'avviso acceso in [Impostazioni](/soc/docs/16-impostazioni-e-ai/#avvisi-automatici) parte un promemoria, uno per scadenza.

## Accessi VPN

**Accessi VPN** raccoglie ogni accesso consentito o negato letto dai report di autenticazione del firewall. Il tipo distingue VPN, accessi al firewall e rete Guest.

- I numeri in alto sono confrontati con il periodo precedente (▲ in aumento, ▼ in calo).
- **Accessi per giorno**: un clic su un giorno lo seleziona e confronta con il giorno prima.
- **Accessi per ora**: le ore notturne sono evidenziate.
- **Utenti più attivi** e **IP di origine**: un clic filtra il registro.
- **Registro accessi**: utente, IP, accesso, uscita, durata, tipo. Filtri per utente, IP, esito, tipo e date. Un clic su una riga apre il **pannello dell'utente**: accessi e negati del periodo, IP diversi, sessione media, segnali da controllare, IP più usati e ultimi accessi. **Tutti i suoi accessi** filtra il registro sul nome esatto dell'utente (campo «Utente (nome esatto)»): il campo «Utente» normale cerca invece una parte del nome.

Gli orari sono in ora italiana. I report di WatchGuard Cloud possono essere in UTC o in ora italiana: il portale ricava il fuso dal periodo scritto nella mail del report, così lo stesso accesso arrivato da due report diversi resta una riga sola. Per ripulire lo storico salvato prima: `manage.py vpn_riallinea_fuso` (prova a vuoto) e poi `--apply`.

### I segnali «Da controllare»

| Segnale | Quando compare | Cosa fare |
| --- | --- | --- |
| Accesso riuscito dopo molti rifiuti | Almeno 10 accessi negati da un IP che poi ottiene un accesso | Verificare subito che l'utente sia legittimo |
| Accessi negati da un IP | Almeno 10 rifiuti dallo stesso IP | Possibile tentativo di forza bruta: valutare il blocco dell'IP |
| Accessi in orario notturno | Accessi riusciti tra le 22 e le 6 | Normale per reperibilità o account di servizio, altrimenti da verificare |
| Utente da molti indirizzi | Lo stesso utente da 5 o più IP diversi | Possibili credenziali condivise o in uso da altri |
| Sessioni oltre 8 ore | Sessioni rimaste aperte a lungo | Capire se gli utenti si disconnettono |

Ogni segnale ha un link che filtra il registro sugli accessi interessati.

## KPI e trend

La sezione **KPI** di **Conformità e report › Analisi del periodo** mostra gli indicatori ricavati dai report (malware bloccati, PC protetti, backup, accessi VPN, vulnerabilità…) per il periodo scelto, confrontati con il periodo precedente. Con **Fino al** guardi un periodo passato.

Un clic su un indicatore apre il **dettaglio**: andamento giorno per giorno e **Da dove arriva il numero**, cioè i report usati, con l'indicazione di quelli scartati perché doppioni.

Come si contano:

- gli indicatori di **stato** (per esempio «computer senza protezione») mostrano l'**ultimo valore**, mai la somma dei giorni;
- gli indicatori di **quantità** (malware bloccati, accessi) mostrano il **totale del periodo**;
- se lo stesso report arriva due volte, o due report coprono gli stessi giorni, vengono contati una volta sola.

Su tutti i grafici del SOC, passando sopra a un giorno compare il dettaglio; un clic porta all'elenco di quel giorno.

## Dispositivi

**Dispositivi › Elenco** è l'elenco unico dei PC e dei server: una riga per dispositivo con **tutto ciò che lo riguarda**. Prima erano due pagine separate («PC e fonti» e «Asset»): ora sono una sola, e il vecchio indirizzo `/soc/assets/` porta qui. Backup e vulnerabilità sono attività del dispositivo: si vedono sulla sua riga, il dettaglio sta nella sua scheda.

Le colonne:

- **Intune**, **AD**, **WatchGuard**, **Defender**: ✓ la fonte vede il dispositivo, ✕ non lo vede. **AD** è l'account computer del dominio in Active Directory. WatchGuard è ✓ se l'agente è installato o il PC è nell'inventario; **senza agente** vuol dire che WatchGuard l'ha trovato in rete ma l'agente non c'è. Defender si ricava dall'inventario software.
- **Backup**: l'esito dell'ultimo backup negli ultimi 90 giorni (la stessa finestra del numero sul menu e del riquadro «PC con backup ko») («Riuscito», «Con avvisi», «Fallito»); in rosso se è fallito o se non c'è un backup riuscito da troppi giorni (la soglia è in Impostazioni). «nessuno» se il dispositivo non compare nei report di backup.
- **Vulnerabilità**: quante CVE uniche lo colpiscono (inventario software più vulnerabilità aperte di Defender, ogni CVE una volta: lo stesso numero della scheda e del pannello del PC), e quante sono **gravi** (già sfruttate, KEV, o CVSS 9 e oltre). Se il dispositivo è collegato a un asset, il clic apre il pannello con le CVE raggruppate per software.
- **Stato Intune**: «Conforme», oppure i problemi aperti (disco non cifrato, non conforme ai criteri, non si sincronizza).
- **Asset del registro**: il codice dell'asset del portale collegato. **Proposto** vuol dire che c'è un asset con lo stesso IP o lo stesso nome: lo confermi con **Conferma**, oppure tutti insieme con **Conferma le N proposte**, o solo quelli selezionati con **Collega gli asset proposti** nella barra della selezione; **scollega** se il collegamento è sbagliato. Per i PC di Intune «da collegare» porta alla **riconciliazione dispositivi** del modulo Asset. Collegare e scollegare richiede il permesso di configurazione del SOC.

I filtri **Nuovi (14 giorni)** (una fonte lo vede da meno di 14 giorni: iscrizione a Intune, creazione in AD o prima lettura di WatchGuard; sulla riga il badge «nuovo»), **Senza asset**, **Backup ko**, **Con CVE**, **Problemi Intune**, **Non in Intune**, **Senza WatchGuard**, **Senza backup**, **Sistema fuori supporto** e **Supporto in scadenza** mostrano accanto quanti dispositivi trovano; il numero è sempre uguale alle righe che si aprono. Il link «N collegati a un asset del registro» nel testo in testa apre i soli dispositivi collegati. «Senza backup» non è un errore: non tutti i PC devono avere un backup, è un elenco da controllare.

**Piano di aggiornamento Windows.** La colonna **Sistema** dice la release di Windows letta dall'inventario: verde se supportata, «fuori supporto» (rosso) se non riceve più aggiornamenti di sicurezza, «fino al gg/mm/aa» (giallo) se smette entro 90 giorni. La data tiene conto dell'edizione: Home e Pro finiscono prima di Enterprise e LTSC. Sotto i filtri, una striscia gialla dice «N PC con Windows da aggiornare» con i contatori fuori supporto / in scadenza (cliccabili, aprono il filtro); chi ha il permesso di configurazione preme **Apri il piano**: nasce un caso del SOC con un'attività per PC («PC-01: Windows 11 24H2 Pro fuori supporto, fine supporto 13/10/2026»). Quasi sempre basta passare alla release corrente della stessa edizione (da 24H2 a 25H2), senza cambiare PC. A ogni ricalcolo dell'inventario l'attività del PC passato a una release supportata si spunta da sola, un PC nuovo fuori supporto aggiunge un'attività, e quando non ne resta nessuno il caso si chiude; le attività aggiunte a mano restano da fare. Finché il caso è aperto, la striscia mostra «N su M PC aggiornati» con la barra di avanzamento e il pulsante **Vai al caso**; diventa verde quando tutti sono aggiornati.

In cima ci sono i dispositivi con backup ko, poi quelli con problemi Intune, poi quelli con CVE gravi, poi quelli visti da meno fonti. Il dispositivo si riconosce dal nome, senza dominio e senza maiuscole: «PC-01.dominio.local» e «pc-01» sono lo stesso.

**Macchine nuove.** Nell'elenco entrano anche i computer del dominio (Active Directory) con un accesso o creati negli ultimi 60 giorni e i PC che WatchGuard trova in rete senza agente: una VM o un PC appena installati compaiono subito, anche prima di agente, Intune e backup. Se dopo 24 ore una macchina comparsa negli ultimi 14 giorni non ha ancora né l'agente WatchGuard né Defender né Intune, il SOC riceve l'avviso **Macchina nuova senza protezione** (uno per macchina; si spegne in Impostazioni › Eventi di sicurezza del portale).

**PC rinominati.** Intune, WatchGuard e Active Directory riconoscono il PC con un loro codice che non cambia col nome. Quando lo stesso codice arriva con un nome nuovo, il portale lo segna come rinominato: per 60 giorni quello che arriva ancora col nome vecchio (report di backup, inventario non ancora riletto) va sulla riga del nome nuovo, che mostra «era: nome vecchio»; il dispositivo del SOC, l'impronta del PC e l'asset del registro collegato che si chiamava come il nome vecchio prendono il nome nuovo; nel registro eventi del SOC resta «PC rinominato: vecchio → nuovo». Se invece il nome vecchio è ancora usato da una macchina accesa (il PC vecchio rinominato «EX…» e quello nuovo che prende il suo nome) non è una rinomina ma una sostituzione: vedi sotto. Gli apparati di rete letti via SNMP non compaiono, e nemmeno i dispositivi non più presenti in Intune.

**Rinomine che le fonti non hanno visto.** Se il nome è stato cambiato prima che il portale lo leggesse, il nome vecchio sparisce da Intune, WatchGuard e Active Directory e la stessa macchina compare con un altro nome. Il portale lo riconosce dall'hardware (seriale, installazione di Windows, MAC), confrontando l'impronta del PC e lo **storico dei nomi** che tiene per ogni fonte: con lo **stesso seriale** o la stessa installazione di Windows la rinomina vale da sola, come sopra; con **solo un MAC in comune** (può essere una docking o un adattatore USB), o se la macchina è già collegata a un altro asset, compare la striscia «N rinomine da verificare» e nella scheda del PC il riquadro **Era …?** con **Conferma rinomina** ed **È un altro PC** (serve il permesso di configurazione del SOC; «È un altro PC» non la ripropone). Seriali diversi non sono mai una rinomina. Nella scheda del PC il riquadro **Nomi precedenti** elenca i nomi avuti, chi li ha visti e fino a quando.

**PC non più visto da nessuna fonte.** Se il nome di un PC con un asset «In uso» non è visto da Intune, WatchGuard né Active Directory da **7 giorni** e nessuna rinomina lo spiega, il SOC riceve l'avviso «PC non più visto da nessuna fonte» con le macchine che hanno lo stesso hardware (una rinomina sfuggita, un PC spento da tempo o sparito). Non vale per gli asset segnati «fuori rete per scelta».

### PC sostituito con lo stesso nome

Il dispositivo si riconosce dal nome: se un PC nuovo prende **nome e IP** di quello vecchio, eredita la sua scheda, lo storico, le CVE e l'asset del registro, e il vecchio (rinominato) compare come un PC nuovo senza asset. Ogni ora la lettura **PC sostituiti con lo stesso nome** confronta ciò che le fonti vedono oggi con l'asset collegato:

- **prova** (basta da sola): Intune vede il PC con un **seriale diverso** da quello scritto sull'asset, oppure il dispositivo Intune con il seriale dell'asset **ora ha un altro nome**. Contano solo i dispositivi Intune sincronizzati negli ultimi 30 giorni e, se più dispositivi hanno lo stesso nome, il più recente; una reinstallazione con lo stesso seriale non è una sostituzione;
- **indizio** (ne servono due da fonti diverse, perché un MAC può essere di una docking o di un adattatore USB): WatchGuard vede il PC con **MAC diversi** da quelli noti dell'asset, il MAC dell'asset ora è su un PC con un altro nome (WatchGuard o DHCP), l'IP dell'asset risponde con un MAC sconosciuto.

Un PC solo rinominato (nessuna macchina usa più il nome vecchio) non è una sostituzione. Se ci sono proposte, in **Dispositivi › Elenco** compare la striscia «N PC sembrano sostituiti con lo stesso nome» con i nomi; nella scheda del PC il riquadro **Sembra un PC sostituito** mostra seriale prima e dopo, come si chiama ora il vecchio e le prove. Il portale non cambia niente da solo:

- **Sì, è stato sostituito…** apre la finestra con la data da cui c'è il PC nuovo (proposta: la registrazione in Intune), l'**asset del PC nuovo** (quello già nel registro con il nuovo seriale, uno nuovo creato copiando tipo, categoria, reparto e assegnatario, oppure nessuno per ora), il **Nome dell'asset del PC nuovo** (già compilato con il nome del PC: se l'asset già nel registro si chiama in un altro modo, per esempio il PC passato da un collega, prende questo nome), la casella **Assegna a …** con l'utente principale in Intune (se il Registro identità lo abbina a una persona) e cosa fare dell'**asset vecchio**: **Rinominalo [nome]** (già compilato con il nome che il PC vecchio ha ora, se una fonte lo vede; scrivendo nel campo si sceglie questa opzione; non può avere il nome del PC nuovo), segnarlo dismesso, lasciarlo com'è. L'asset del PC nuovo deve essere modificabile, non dismesso e non già collegato a un altro PC in uso. Se c'è un'altra proposta sullo stesso cambio (es. il PC del collega che ora ha il tuo nome) si chiude insieme e le sue righe rimaste sull'asset del PC nuovo tornano da collegare; in uno **scambio di nomi** (A prende il nome di B e B quello di A) viene confermata anche la sostituzione al contrario. La conferma ricollega all'asset nuovo scheda SOC, WatchGuard, dispositivo Intune e indirizzo IP; i programmi che il PC nuovo non ha, visti prima della data, restano nello storico dell'asset vecchio; le CVE ripartono dalla data di sostituzione e quelle sparite con il cambio di macchina diventano «PC non più nell'inventario», non correzioni. Il PC vecchio, se una fonte lo vede col nome nuovo, viene collegato al suo asset. Dopo, il riquadro diventa **PC sostituito il …** con «Cosa ha cambiato la conferma».
- **No, è lo stesso PC** toglie la proposta e non la ripropone per la stessa macchina (seriale o dispositivo Intune; se ci sono solo MAC, per quel PC e quell'asset). Una proposta che non regge più sparisce dopo 6 ore, così una lettura saltata non la toglie. Dopo la conferma l'inventario software non ricollega più per nome i programmi all'asset del PC vecchio.

Servono il permesso di configurazione del SOC e quello di modifica dell'asset (per «Crea un asset nuovo» anche quello di creazione degli asset). Tutto resta nel registro delle attività. Un asset **dismesso** non riceve più, per nome, i programmi di un PC che si chiama come lui.

**Com'è avvenuta.** Nella finestra di conferma si sceglie il tipo; il portale propone **Disco del PC vecchio montato nel PC nuovo** quando Intune conosce il PC da più di 14 giorni prima che comparisse la macchina nuova (l'installazione è quella di prima), altrimenti **PC nuovo installato da zero**.
- **PC nuovo installato da zero**: programmi del vecchio nello storico dell'asset vecchio, CVE dalla data di sostituzione (come sopra).
- **Disco spostato**: programmi (anche lo storico) e CVE seguono il disco sull'asset del PC nuovo con le loro date, nessuna CVE conta come corretta. Il PC vecchio è un **telaio senza dati**: se lo dismetti la sua dismissione non chiede cancellazione né Intune/AD/EPDR (l'identità è passata con il disco). La casella «Il disco originale del PC nuovo è stato tolto» apre la dismissione di quel disco, che va cancellato.
- **PC usato prima da un'altra persona**: va reinizializzato prima di passare a un altro (IDOR CN 02 §4.3). Si scrive la data della reinstallazione; senza data il PC resta in **Ciclo di vita › PC riassegnati da reinizializzare**, con l'avviso «non reinstallato» se Intune lo conosce da prima della sostituzione o se l'ID Entra è ancora quello di un altro asset.

La scelta proposta arriva prima dai **dati certi**, scritti «Dato certo di Intune/Entra»:

- lo **stesso dispositivo Intune ha cambiato seriale** passando da quello del PC vecchio a quello nuovo (la lettura Intune tiene il seriale di prima e la data del cambio) → disco spostato;
- l'**ID del dispositivo in Entra** (cambia solo reinstallando Windows) è quello fotografato sul PC vecchio → disco spostato; è quello di un altro asset → PC (o disco) di un altro non reinstallato; è diverso → Windows installato da capo.

Solo se mancano (PC senza ID Entra o senza impronta) resta la **stima**: Intune registrato più di 14 giorni prima della macchina nuova.

**Dismettilo** apre la dismissione del PC vecchio (in CED in attesa di cancellazione, oppure da riassegnare previa reinizializzazione) in **Dispositivi › Ciclo di vita**. Il riquadro mostra anche la **Dotazione minima del PC nuovo**: disco cifrato, WatchGuard EPDR, conforme in Intune, Windows supportato, nome secondo la regola aziendale (non DESKTOP-…, NEW-PC…, WIN-…), asset con seriale e assegnatario. ✓ a posto, ✕ da sistemare, ? non verificabile.

Il riconoscimento usa anche l'**impronta hardware**: la prima volta che un asset è collegato a un PC si fotografano MAC (Intune, WatchGuard), modello e seriale. Se sull'asset non sono scritti MAC, valgono quelli fotografati; un **modello diverso** (Intune vede un altro modello rispetto all'asset) è un indizio. Dopo una conferma l'impronta dell'asset del PC nuovo è rifatta sulla macchina nuova.

### Ciclo di vita dei PC

**Dispositivi › Ciclo di vita** raccoglie ciò che serve per IDOR CN 02 «Dismissione e acquisizione nuovo Hardware». In cima il **Riesame trimestrale** e tre numeri: **PC con qualcosa da fare**, **PC in regola**, **Restituzioni da fare** (dal 10/12/2026). Sotto, **una riga per PC** con un pallino per colonna: **Consegna** (verbale firmato), **Dotazione** (BitLocker, Windows, antivirus, profili, admin locali), **Intune** (conforme, in sincronizzazione, con asset), **Visto** (da almeno una fonte di recente, account AD ed Entra non fermi), **Garanzia** (vita utile, garanzia, date), **Uscita** (restituzione, smarrito, dismissione, riassegnato da reinizializzare, assegnatario, più PC per persona); verde a posto, giallo da fare, rosso urgente, vuoto non si applica. «Prossimo passo» è la voce più grave. Filtri **Da fare**, **Tutti**, **In uscita**, **Fine vita** e ricerca per PC, asset o persona. Il clic su una riga apre a destra la **checklist del PC**: ogni voce con la colonna, il testo e «Vai alla sezione»; le voci verdi si spuntano da sole dai dati. In fondo al pannello **Scheda PC · Sostituisci**, **Scheda asset**, **Restituzione** (se la persona ha lasciato l'azienda), **Smarrito o rubato**, **Dismetti**. Le regole sono quelle delle sezioni, che restano in fondo in **Tutte le sezioni** (apribile) con le azioni di gruppo, il riesame e le pratiche aperte; lì c'è anche il **Registro sostituzioni e dismissioni** da scaricare in Excel o PDF, con un periodo facoltativo: sostituzioni confermate (tipo, seriali, reinizializzazione) e dismissioni (destino, cancellazione, formulario RAEE). Integra il MOD.167 Asset Inventory.

- **Dismissioni aperte**: per ogni PC o disco che esce dall'uso la checklist. **Ritirato da Intune**, **Dispositivo di Entra ID disabilitato o rimosso**, **Account computer di AD disabilitato** e **Licenza WatchGuard EPDR liberata** si spuntano da sole ogni ora quando le fonti non vedono più il PC (con il nome o il seriale dell'asset; non quello passato al PC nuovo); l'account AD si controlla solo dopo che la lettura «Account di Active Directory» ha letto gli account computer, prima si spunta a mano con **Fatto a mano**; la voce Entra non conta finché i dispositivi di Entra non sono stati letti (permesso Graph `Device.Read.All`). **Cancellazione** registra come (sovrascrittura, cancellazione crittografica, distruzione fisica, oppure reinstallazione completa: vale solo per il riuso interno) e quando; **Da riassegnare** segna il riuso; **Smaltito RAEE** chiede numero del formulario e data, ed è possibile solo dopo una cancellazione sicura o la distruzione. Quando tutto è a posto la dismissione si chiude da sola: smaltito o cancellato → asset dismesso; riuso → asset in magazzino. **Allega** aggiunge le prove (certificato di cancellazione, formulario RAEE, verbale, foto del supporto distrutto; PDF o PNG/JPG fino a 15 MB), anche a dismissione chiusa: il portale tiene l'impronta SHA-256 del file, la mostra accanto al nome e la scrive nel registro, così il file conservato si può confrontare con quello caricato. Lo stesso file due volte è rifiutato; ogni caricamento e download resta nel registro delle attività.
- **PC riassegnati da reinizializzare**: si registra la data della reinstallazione.
- **PC senza dotazione minima**: i PC e portatili con almeno un controllo ✕ (gli stessi della scheda). Per i PC che Intune vede cifrati c'è anche **Chiave BitLocker salvata in Entra**: ✕ se in Entra non c'è la chiave di ripristino del disco di sistema (se il disco passa su un'altra macchina o cambia la scheda madre, Windows la chiede e senza copia i dati sono persi); ? finché l'elenco delle chiavi non è letto.
- **Asset senza assegnatario**: con la persona che Intune indica; si spuntano e **Assegna come in Intune** li assegna tutti insieme (servono i permessi di modifica di ogni asset).
- **Persone con più PC Windows attivi**, **Dispositivi Intune fermi** (presenti ma senza sincronizzazione da oltre 30 giorni; quanti da oltre 90), **Dispositivi senza asset del registro** (Intune, WatchGuard, solo report SOC).
- **PC «in uso» che nessuna fonte vede**: **Segna** con un motivo li toglie dall'elenco come fuori rete per scelta (es. PC OT isolati, MT CN 2716); **Apri** apre la loro dismissione.
- **Account computer di AD inattivi**: abilitati ma senza accessi da oltre 90 giorni.
- **Dispositivi di Entra ID inattivi**: abilitati ma senza accessi da oltre 90 giorni, da disabilitare in Entra se il PC non c'è più.
- **Data di acquisto e fine garanzia da completare**: si scrivono solo dati certi (fattura, contratto, portale del produttore).

**Verso ISO 27001** la stessa pagina (ora «Ciclo di vita dei dispositivi») ha tre sezioni in cima:

- **Riesame dell'inventario** (A.5.9): ogni 92 giorni chi è responsabile dei dispositivi guarda le anomalie della pagina, scrive l'esito e le azioni decise (almeno una frase) e preme **Salva e firma il verbale**. Il portale fotografa i numeri di tutte le sezioni con l'impronta SHA-256; **Verbale PDF** scarica il verbale da firmare. Senza riesame da oltre 92 giorni la sezione è rossa e parte l'alert «Riesame dell'inventario dei dispositivi scaduto».
- **Restituzioni da fare** (A.5.11): chi ha la data di cessazione passata nell'anagrafica aziendale e ha ancora un PC o portatile assegnato nel registro (per utente o per nome), o un dispositivo Intune attivo a suo nome. **Registra la riconsegna** chiede data, chi lo riceve, stato e accessori e dove va: in magazzino, da riassegnare previa reinizializzazione o in dismissione (si apre la dismissione). L'asset resta senza assegnatario; dalle **Ultime riconsegne** si scarica il **Verbale PDF** da firmare. Oltre 7 giorni dalla cessazione il badge è rosso e il controllo ISO 5.11 è non conforme.
- **Smarriti o rubati** (A.8.1, A.5.24-26): **Segnala un dispositivo smarrito o rubato** (qui o dal pulsante **Smarrito o rubato** della scheda PC) apre un **incidente del SOC** (evento fisico) e fotografa se il disco era cifrato e se la chiave BitLocker era in Entra: con i dati forse leggibili l'incidente nasce con gravità alta, da valutare come violazione di dati personali. La checklist di contenimento (**Entra disabilitato**, **account computer AD disabilitato**, **cancellazione remota o ritiro da Intune**, **password dell'utente cambiata**) si spunta da sola dalle letture o con **Fatto a mano**. **Chiudi: ritrovato** lascia l'asset com'è; **Chiudi: non ritrovato** chiede la checklist completa e mette l'asset dismesso. L'esito finisce nelle note dell'incidente.

Nelle **dismissioni**: cancellazione e smaltimento hanno il campo **da** (noi o un fornitore): un fornitore senza contratto valido (contratti di assistenza o documento «Contratto» nella scheda fornitore) è rifiutato. Una dismissione con i dati cancellati per l'uscita o smaltita si chiude solo dopo **Ho verificato** di una seconda persona, diversa da chi ha registrato cancellazione e smaltimento (quattro occhi, interruttore «Quattro occhi su cancellazione e smaltimento», acceso). Il numero del formulario RAEE si cerca nel registro **RENTRI**: ✓ con tipo, data e codice EER se c'è, altrimenti un collegamento all'elenco RENTRI (non blocca la chiusura).

Nella **dotazione minima** si aggiungono **Password dell'amministratore locale gestita da LAPS** (solo se LAPS è in uso, cioè almeno un PC salva la password in Entra) e **Windows aggiornato** (✕ se il PC è indietro di più di un aggiornamento cumulativo rispetto agli altri PC con la stessa versione). I **telefoni e tablet** di Intune (iOS, iPadOS, Android) entrano con i soli controlli che valgono per loro: dispositivo cifrato, gestito e conforme in Intune, asset con seriale e assegnatario.

**Secondo giro ISO 27001.**

- **Consegne** (A.5.10, A.6.2): i PC in uso assegnati a una persona senza il verbale di consegna a suo nome (o con una riconsegna dopo l'ultima consegna). **Registra la consegna** (o **Consegna un dispositivo**) chiede dispositivo, persona dell'anagrafica (proposta dall'assegnatario), data, chi consegna, stato e accessori e la spunta «ha letto e accettato il regolamento»: l'asset passa in uso con quella persona. Dalle **Ultime consegne** si scarica il **Verbale PDF** con gli impegni d'uso da firmare. Il titolo del regolamento si scrive in Impostazioni › «Ciclo di vita dei PC» › **Regolamento sull'uso degli strumenti informatici** (vuoto: «Regolamento per l'uso degli strumenti informatici aziendali»).
- **Non conformi in Intune** (A.8.1): i dispositivi che Intune vede non conformi ai criteri, con la data da cui lo sono; badge rosso oltre la soglia **Non conforme in Intune dopo** (7 giorni).
- **Amministratori locali, chiavette e conservazione**:
  - **Amministratori locali** (A.8.2): chi è stato aggiunto al gruppo Administrators di un PC e non ne è stato tolto (eventi 4732/4733 degli ultimi 12 mesi raccolti dalla fonte «Tutti i PC del dominio» del Registro accessi), esclusi gli **Amministratori locali ammessi** delle impostazioni (es. l'account LAPS, il gruppo IT). Vede solo i cambi raccolti, non chi era già nel gruppo prima. Senza la fonte il riquadro lo dice e il controllo ISO 8.2 è «dato non disponibile».
  - **Chiavette e dischi esterni** (A.7.10): il criterio scelto in **Chiavette USB e dischi esterni** (non ancora deciso, bloccati, ammessi solo se cifrati, ammessi senza vincoli), le chiavette cifrate con la chiave in Entra, i blocchi di WatchGuard Endpoint Security degli ultimi 30 giorni e il **numero** dei PC che hanno visto una chiavetta. Quali PC e chi si vedono solo in un'indagine del Registro accessi: gli eventi USB sono dati riservati (art. 4 L. 300/1970).
  - **Conservazione**: dismissioni e smarriti chiusi, restituzioni, consegne superate (seguite da un'altra consegna o da una riconsegna, o asset dismesso) e riesami vecchi si eliminano dopo **Conservazione delle registrazioni chiuse** (12 mesi, minimo 12), con i file allegati; ogni cancellazione resta nel registro delle attività. Restano sempre le pratiche aperte, l'ultimo riesame e i pacchetti ISO mensili già emessi. Il riquadro dice cosa si eliminerà al prossimo giro.

Nella **dotazione minima** dei PC Windows si aggiungono **Dati dell'utente su OneDrive** (✕ se l'utente principale del PC in Intune ha OneDrive vuoto o senza attività da oltre 14 giorni nel report di utilizzo di Microsoft 365; ? se non compare nel report) e, per i PC letti dal Registro accessi, **Nessun amministratore locale fuori elenco**. Il registro Excel/PDF riporta anche le consegne.

**Terzo giro ISO 27001.**

- **Verbali da firmare** (A.5.10), dentro **Consegne**: le consegne valide (nessuna riconsegna dopo, asset non dismesso) senza la scansione del verbale firmato, con il badge «da N giorni» oltre i 14. Stampa il **Verbale PDF**, fallo firmare e **Carica** la scansione (PDF o foto PNG/JPG, fino a 15 MB): resta l'impronta SHA-256 e il primo file caricato fa fede, non si sostituisce. Nelle **Ultime consegne** la colonna **Firmato** scarica la scansione; il registro Excel/PDF riporta «verbale firmato (SHA-256 …)» o «da caricare». Le scansioni si eliminano con la consegna allo scadere della conservazione.
- **PC assegnati fermi da oltre 30 giorni**: PC in uso con un assegnatario che né Intune, né WatchGuard, né Entra, né AD vedono da più della soglia **PC fermo dopo** (30 giorni), con l'ultimo contatto per fonte. Fuori quelli fuori rete per scelta, già segnalati smarriti o in dismissione; quelli mai visti restano in «PC "in uso" che nessuna fonte vede».
- **Fine vita e garanzia**: PC in uso oltre la **Vita utile di un PC** (5 anni dalla data di acquisto), che ci arrivano nei prossimi 12 mesi o con la garanzia scaduta, con i totali e quanti arrivano a fine vita anno per anno (nell'anno in corso anche quelli già oltre). Usa solo le date dell'asset: chi non le ha è in «Data di acquisto e fine garanzia da completare».

Nella **dotazione minima** dei PC Windows:

- **Antivirus WatchGuard EPDR attivo** ora guarda la console WatchGuard: ✕ se la protezione è disattivata, in errore o senza licenza, se il motore non è aggiornato o se il PC non si collega da più di **Antivirus che non si collega dopo** (7 giorni). Senza l'elenco dei PC dell'API WatchGuard vale come prima la sola presenza.
- **Impostazioni di sicurezza di Intune applicate** (A.8.9): ✕ se un profilo di configurazione di Intune è in errore, in conflitto o non applicato sul PC. Serve il permesso Graph facoltativo `DeviceManagementConfiguration.Read.All`; senza, la voce non compare e la pagina dice quale permesso manca. Graph v1.0 dà solo i profili di configurazione classici: i profili del catalogo impostazioni e le baseline di sicurezza restano fuori.

Le azioni chiedono il permesso di configurazione del SOC e quello di modifica dell'asset; tutto resta nel registro delle attività.

**Dispositivi e chiavi BitLocker di Entra.** La lettura (ora «Dispositivi, chiavi BitLocker e LAPS di Entra» nella descrizione) (alle 6:05, 12:05 e 18:05, anche con «Esegui ora» in Impostazioni › Letture automatiche) legge i dispositivi registrati in Entra ID e l'**elenco** delle chiavi di ripristino BitLocker salvate: id, dispositivo, tipo di volume e data, **mai il contenuto della chiave**. Servono due permessi Graph applicativi con consenso amministratore: `Device.Read.All` e `BitlockerKey.ReadBasic.All`. Senza uno dei due l'altra parte si legge lo stesso e la pagina dice quale permesso manca. Con il terzo permesso `DeviceLocalCredential.ReadBasic.All` legge anche l'elenco dei PC con la password LAPS salvata e la data dell'ultimo salvataggio, mai la password. Con il permesso facoltativo `DeviceManagementConfiguration.Read.All` legge anche, per ogni profilo di configurazione di Intune, lo stato sui PC. Una lettura incompleta non segna niente come sparito.

**Alert.** In Impostazioni › «Ciclo di vita dei PC» gli interruttori: **PC gestito da Intune senza WatchGuard EPDR** (acceso), **PC con il disco non cifrato** (spento di serie), **PC cifrato senza chiave BitLocker in Entra** (acceso), **PC con Windows fuori supporto** (acceso), **Dismissione ferma** dopo 30 giorni (acceso, soglia modificabile). Poi **PC senza password LAPS in Entra** (acceso, solo se LAPS è in uso), **PC con Windows non aggiornato** (spento di serie), **Ex dipendente con un dispositivo assegnato** (acceso), **Riesame dell'inventario scaduto** (acceso), **Dispositivo non conforme in Intune da giorni** (acceso, soglia 7 giorni), **Amministratore locale aggiunto a un PC** (acceso), **PC con i dati dell'utente fuori da OneDrive** (spento di serie), **Dispositivo assegnato senza verbale di consegna** (spento di serie), **Chiavette USB collegate dove sono bloccate** (acceso, solo con il criterio «bloccati»: un alert unico con il numero dei PC, senza nomi), **PC con l'antivirus non attivo** (acceso, gravità alta: protezione disattivata, in errore, senza licenza o non installata), **PC con il motore antivirus non aggiornato** (acceso, gravità media, solo se il PC resta indietro più di 72 ore: i rilasci di WatchGuard arrivano a ondate e rientrano da soli), **PC acceso che non si collega a WatchGuard** (acceso, gravità media, soglia 7 giorni, solo se Intune lo ha visto nelle ultime 24 ore; altrimenti è spento e lo segue «PC assegnato che nessuna fonte vede»), **PC con impostazioni di sicurezza di Intune in errore** (acceso), **PC assegnato che nessuna fonte vede da giorni** (acceso, soglia 30 giorni), **Consegna senza il verbale firmato** (spento di serie, dopo 14 giorni). Un alert per PC e controllo, che si chiude da solo quando il problema sparisce; uno chiuso a mano non si riapre finché il problema resta. Se nello stesso giro **10 o più PC** entrano nello stesso controllo (accensione di un interruttore, aggiornamento di massa), nasce **un solo alert riepilogativo** con l'elenco dei PC: il titolo dice quanti restano da sistemare e si chiude da solo quando sono tutti a posto. Un PC nuovo nei giorni dopo ha il suo alert.

Un clic sulla riga apre l'anteprima; il nome apre la scheda completa del dispositivo. Le pagine **Backup** e **Vulnerabilità** restano per il lavoro trasversale (job di backup e log, CVE per programma), e ogni dispositivo lì porta alla stessa scheda.

**Dispositivi bloccati dalla policy.** In fondo alla pagina, il riquadro (chiuso, si apre col clic) elenca per PC le chiavette USB e gli altri dispositivi fermati da Endpoint Security negli ultimi 30 giorni: dispositivi bloccati, notifiche, giorni con blocchi, ultima. Non aprono alert, salvo la soglia di Impostazioni › «Meno rumore».

Sotto il nome compare l'**indirizzo IP** letto dal DHCP o dal DNS di Windows Server (prima quello collegato all'asset, poi quello con lo stesso nome) e, se uno switch monitorato vede il suo MAC, **switch e porta**. Il clic sull'IP apre **Rete (IP)** filtrata su quel dispositivo; la ricerca dell'elenco trova anche IP e MAC. Lo stesso dato è in cima alla scheda del dispositivo.

## Rete (IP)

**Dispositivi › Rete e VPN › Indirizzi IP** è la stessa vista di **Asset › Indirizzi IP**: gli indirizzi della rete letti ogni ora dal DHCP e dal DNS di Windows Server, una riga per IP, incrociati con switch, WatchGuard e Intune. I server DHCP e DNS si configurano solo nella pagina Asset.

La spiegazione della pagina è ripiegata in **Cosa mostra questa pagina**, la legenda delle colonne in **Legenda delle colonne** in fondo alla tabella. I riquadri in testa sono anche filtri (passandoci sopra si legge la spiegazione intera):

- **Indirizzi attivi**: visti nell'ultima lettura.
- **Non censiti**: nessun asset del registro ha quel MAC, IP o nome. Contano i lease DHCP e gli **IP fissi** presenti solo nel DNS; non contano i record DNS vecchi.
- **Da collegare**: c'è un asset proposto (con il motivo: MAC, IP, nome, nome già collegato in un altro modulo).
- **Senza antivirus**: WatchGuard vede il dispositivo **in rete senza agente**, oppure è un PC del registro (PC, portatile, server, macchina virtuale) che non compare né in WatchGuard né nell'inventario Defender. Senza nessun dato antivirus nel SOC la pagina non giudica.
- **DNS da pulire**: record dinamici fermi da oltre 30 giorni senza lease DHCP.

Ogni riga dice **switch, porta e VLAN** dove si vede il MAC (dalla tabella MAC degli switch letta via SNMP) e **Visto da**: DHCP, DNS, Switch, WatchGuard (rosso se senza agente), Intune. Le azioni sulla riga stanno **sotto il nome del dispositivo** (righe più basse, nessuna colonna di pulsanti): **Conferma <asset>** (collega all'asset proposto), **Scollega da <asset>** e, sui non censiti, **Crea asset** (modulo del nuovo asset già compilato con nome, IP, MAC, switch e porta). Richiedono i permessi degli asset, non quelli del SOC, e restano nell'audit. **Excel** scarica le righe mostrate.

Gli ambiti DHCP mostrano l'occupazione: **Quasi pieno** dal 90%, **Disattivato** se l'ambito non assegna indirizzi.

### Dispositivo sconosciuto nuovo in rete

Quando un MAC **mai visto prima** prende un indirizzo dal DHCP e nessun asset lo spiega, arriva l'evento **Dispositivo sconosciuto nuovo in rete** (sorgente «Portale · accessi», gravità avviso) con IP, MAC, nome, ambito, switch e porta. Regole:

- la prima lettura in assoluto non segnala niente (tutti i MAC sarebbero «nuovi»);
- i MAC **privati** dei telefoni e dei tablet (seconda cifra 2, 6, A o E) non si segnalano: cambiano da soli;
- al massimo **10** per lettura e mai due volte lo stesso MAC.

L'alert si accende o spegne in **Impostazioni › Avvisi e automatismi**, sezione «Eventi di sicurezza del portale».

### Che cos'è

La colonna **Che cos'è** dice il tipo probabile di ogni dispositivo e da dove viene, in quest'ordine:

1. **corretto a mano** con «Correggi» (vale per quel MAC in tutto il portale; «automatico» lo riporta al calcolo);
2. **categoria dell'asset** collegato (PC, server, stampante, CNC, macchina di lavoro, TVCC, fonia); una macchina di un produttore di strumenti di misura diventa **Macchina di misura (CMM)**;
3. **Intune** o **agente WatchGuard**: è un PC;
4. **produttore del MAC**, dall'elenco IEEE tenuto nel portale (nessuna richiesta su internet): telecamere, macchine e PLC, CMM, lettori badge, telefoni IP, stampanti, apparati di rete, server e NAS, PC. HP e Apple non danno un tipo: fanno sia PC sia altro;
5. **MAC privato**: telefono o tablet;
6. altrimenti **Da riconoscere**.

Sotto la ricerca, i pulsanti **Che cos'è** filtrano per tipo; il riquadro **Tipo da riconoscere** conta i dispositivi attivi senza indizi. «Correggi» lo può usare chi modifica gli asset o configura il SOC.

## In rete adesso

**Dispositivi › Rete e VPN › In rete adesso** dice chi è collegato alle porte degli switch e cosa è cambiato oggi. La fonte è la tabella MAC degli switch, letta **ogni 15 minuti dalle 6 alle 20, dal lunedì al sabato**; contano solo le **porte d'accesso** (al massimo 3 MAC), perché quelle verso altri switch o access point non dicono dove sta un dispositivo.

- **Collegati ora**: dispositivi sulle porte d'accesso nell'ultima lettura di ogni switch.
- **Nuovi oggi**: MAC mai visti prima di oggi (dal DHCP o dagli switch). Il giorno della prima lettura degli switch non si contano.
- **Sconosciuti**: in rete ora, senza asset e senza nome DHCP o DNS.
- **Hanno cambiato porta**: stesso dispositivo su una porta diversa dalla lettura precedente (non vale per i MAC doppi).
- **Stesso MAC su due porte**: lo stesso MAC su due porte d'accesso nella stessa lettura, cioè MAC copiato o cavo doppio. Diventa l'evento SOC **Stesso MAC su due porte degli switch**, uno per MAC.
- **Spariti**: dispositivi **sempre accesi** (macchine, CMM, telecamere, lettori, stampanti, telefoni IP, server, apparati di rete) non visti da più di **2 ore** e visti nell'ultima settimana. I PC e i telefoni non contano: la sera si spengono.

Nella vista **Tabelle** il numero grande **Collegati ora** ha sotto l'**andamento delle ultime 24 ore** (una linea, una lettura ogni 15 minuti; passa sopra per il numero e l'ora; la fascia grigia = niente letture fuori orario, la tacca rossa in cima = c'erano sconosciuti) e la barra **Che cosa è collegato** (quanti per tipo). Gli altri numeri sono riquadri con un'icona e un LED in alto a destra (lampeggia se c'è qualcosa di rosso): un clic evidenzia solo quei dispositivi. Il punto che pulsa a destra del grafico è l'ultima lettura.

Sotto ci sono **Cosa è cambiato oggi** (le 100 voci più recenti, un'icona per tipo di evento: clic per la scheda) e gli **Switch**: porte occupate su porte totali (dalla scheda dello switch) con una barra colorata per tipo (grigio = porte libere), VLAN viste e sconosciuti. Uno switch che non risponde è bordato di arancione.

**Colori per tipo**, uguali in tutte le pagine: PC blu, macchina di produzione arancione, telecamera verde acqua, stampante giallo, macchina di misura rosa, telefono IP verde, server viola, Altro grigio, Da riconoscere rosso. Ogni colore ha accanto il nome e il numero, mai da solo.


### Vista tecnica

**Esporta ▾** (accanto a Cerca) scarica la pagina in **PDF** o **Excel**: «Come vedi ora» tiene la ricerca e il numero cliccato, «Tutto» prende tutti i dispositivi. Il file si genera al momento dall'ultima lettura degli switch: numeri, grafici (andamento 24 ore, per tipo, stati, VLAN) e tabelle; l'Excel ha un foglio per tabella con i filtri. Per riceverlo ogni giorno o settimana per mail: **Centro report › Rete e VPN › Pianifica**. Anche il PDF e l'Excel della scheda di un asset ora riportano dove è collegato (switch, porta, VLAN), la presenza degli ultimi 7 giorni e cosa è successo in rete.

Il report di **In rete adesso** ha anche i fogli **30 giorni** e **12 mesi**: collegati massimi e medi, sconosciuti massimi, dispositivi diversi e spostamenti per giorno e per mese, con grafico. Vengono da un riassunto giornaliero tenuto **13 mesi** (le letture e le presenze per dispositivo restano 30 giorni) e contano tutta la rete: la ricerca della pagina non si applica. L'avviso **Asset dismesso di nuovo in rete** riporta la data di dismissione, presa dallo storico dello stato dell'asset o dalla dismissione del ciclo di vita.

In **Accessi VPN** i pulsanti **PDF** ed **Excel** accanto a «Scarica CSV» scaricano il report con i filtri e il periodo scelti (anche il giorno cliccato sul grafico): numeri, esito, utenti con più accessi, accessi per giorno, segnali da verificare, utenti, IP di origine, accessi per ora e l'elenco degli accessi (Excel i 5000 più recenti, PDF i 1000 più recenti; per tutti usa CSV). In **Indirizzi IP** c'è anche il **PDF**, con i numeri in cima e gli ambiti DHCP in fondo.

**Avvisi sugli asset** (a ogni lettura degli switch, uno per situazione, al massimo 10 per tipo): **Asset critico spostato** (un asset in sorveglianza cambia porta, confermato da due letture), **Asset dismesso di nuovo in rete**, **VLAN diversa da quella dichiarata** nei punti rete, **Non collegato alla porta dichiarata** (solo se nessuno l'ha cambiata a mano negli ultimi 3 giorni), **Sparito in orario di lavoro** (macchine, telecamere e apparati visti oggi e poi spariti da più di 2 ore; non quelli spenti la sera prima). Ognuno ha il suo interruttore «Alert» in Impostazioni SOC › Eventi di sicurezza del portale. In Impostazioni SOC › Apparati di rete: **Avvisa anche il capo reparto** (notifica nel portale a capo e co-capi per macchine e impianti) e **Avvisi di rete in pausa fino a** («AAAA-MM-GG HH:MM», per manutenzioni e traslochi).

In alto a destra **Tabelle | Vista tecnica** cambia il modo di vedere la pagina; la scelta resta salvata per te e vale per In rete adesso, Macchine e IoT e VLAN. Dati, numeri e regole sono gli stessi; ogni VLAN ha lo stesso colore in tutte e tre.

- **Armadio di rete**: ogni switch disegnato con le sue porte (dispari sopra, pari sotto; negli stack un pannello per membro). Il LED dice lo stato: azzurro = dispositivo noto, rosso lampeggiante = sconosciuto, arancione = stesso MAC su due porte, giallo = VLAN sbagliata, viola = porta verso altri switch o access point (più di 3 MAC), spento = libera. La barretta sotto la porta ha il colore della VLAN. Passa sopra una porta per vedere chi c'è; il clic apre l'asset oppure Indirizzi IP filtrato su quel MAC.
- **Flusso**: l'ultima lettura degli switch (SCAN) e i cambiamenti di oggi, dal più recente: NEW = nuovo, MOVE = cambiato porta, DUP = stesso MAC su due porte, LOST = sparito, VLAN = nella VLAN sbagliata. Sono gli stessi della tabella «Cosa è cambiato oggi» (al massimo 100).
- **Mappa VLAN**: un quadratino per ogni dispositivo collegato, colorato per tipo; lampeggiano gli sconosciuti, i doppi e i fuori VLAN.
- **Macchine e IoT** (Tabelle): il numero delle macchine con la barra **Come stanno** (verde in rete, giallo non viste da più di 2 ore, rosso da guardare subito, grigio ferme da più di una settimana o mai viste) e la barra **Che cosa sono**; nella tabella pallino del tipo, stato con il pallino colorato, IP e VLAN, porta. «Correggi Che cos'è» è nella scheda laterale (clic sulla riga).
- **VLAN** (Tabelle): un riquadro per VLAN con numero, nome, collegati, barra per tipo e i fuori posto («va in VLAN …», clic per la scheda); «Dove deve stare ogni tipo» è una griglia di caselle, bordata di rosso dove ci sono fuori posto.
- **Macchine e IoT** (Vista tecnica): una scheda per macchina, raggruppate per tipo, con IP, MAC, porta, VLAN e ultima volta vista. La striscia e il LED dicono lo stato: verde = in rete, arancione = non vista da più di 2 ore (entro una settimana), rosso = VLAN sbagliata o stesso MAC su due porte, grigio = non vista da più tempo o mai vista. Filtri e «Crea asset» come nella tabella.
- **VLAN** (Vista tecnica): la tabella **Tipi per VLAN** (quanti dispositivi di ogni tipo in ogni VLAN; bordo verde = VLAN prevista per quel tipo, rosso = fuori posto) e un riquadro per VLAN con la barra della composizione, i quadratini dei dispositivi e i fuori posto. «Dove deve stare ogni tipo» resta sotto in tutte e due le viste.


### Cercare, filtrare, aprire un dispositivo

Valgono in tutte e tre le pagine, nelle tabelle e nella vista tecnica.

- **Cerca** (tasto **/**): scrivi un pezzo di nome, MAC, IP, produttore, switch o porta (anche «vlan 13»). Restano accesi solo i dispositivi che corrispondono; accanto vedi quanti sono. **Esc** o **Mostra tutti** azzera.
- **Clic su un numero** (Sconosciuti, Nuovi oggi, Nella VLAN sbagliata…): evidenzia solo quei dispositivi. Un secondo clic toglie il filtro.
- **Clic su una porta, una scheda, un quadratino o una riga**: si apre di lato la **scheda del dispositivo** (← → passano al successivo, Esc chiude). Ci sono dove sta, la VLAN prevista, da dove viene il nome (asset, DHCP/DNS, Intune, WatchGuard), lo **storico 7 giorni** (un quadratino per ora dalle 6 alle 21: pieno = visto sugli switch in quell'ora; le porte e le VLAN nuove rispetto al giorno prima sono scritte in arancione), cosa è successo e, per chi può, **Correggi «Che cos'è»**. Ctrl+clic apre invece la pagina dell'asset o di Indirizzi IP.
- **In diretta**: la pagina controlla ogni minuto se è arrivata una lettura nuova degli switch e si aggiorna da sola; i dispositivi cambiati lampeggiano per qualche secondo. Con la scheda laterale aperta o la finestra nascosta il controllo aspetta.
- **Collegati nelle ultime 24 ore** (vista tecnica di In rete adesso): una barra per lettura; la riga rossa in cima = c'erano sconosciuti.
- **Dati parziali**: se uno switch non ha dato la tabella MAC (non risponde o lettura vecchia di oltre un'ora), la pagina lo scrive in alto con il nome dello switch: i dispositivi collegati lì non compaiono.

Dati più puliti: i nomi si mostrano senza dominio (il nome intero è nella scheda); nome e IP arrivano anche da Intune e WatchGuard dove il DHCP non li ha; le porte aggregate verso altri switch (Trk, Po, ae, LAG) non contano come porte d'accesso.

## Macchine e IoT

**Dispositivi › Rete e VPN › Macchine e IoT** elenca macchine di produzione, macchine di misura (CMM), telecamere e lettori badge visti sugli switch negli ultimi **30 giorni** o dichiarati negli asset (punto rete o indirizzo collegato). Il tipo viene da «Che cos'è».

Lo **Stato** dice, in ordine di gravità: **Stesso MAC su due porte**, **VLAN sbagliata** (con la VLAN prevista), **Non vista da …** (arancione se entro una settimana), **Mai vista sugli switch**, **In rete**. Le righe da guardare stanno in cima; il filtro **Da guardare** comprende anche le macchine **non censite**, che hanno il pulsante **Crea asset**.

## VLAN

**Dispositivi › Rete e VPN › VLAN** mostra ogni VLAN con i dispositivi collegati adesso, divisi per tipo, e quelli **fuori posto**: di un tipo che dovrebbe stare in un'altra VLAN, per esempio un PC nella rete delle macchine.

In **Dove deve stare ogni tipo** chi configura il SOC scrive, accanto a ogni tipo di dispositivo, il **numero della VLAN in cui deve stare** (casella «n. VLAN»; più numeri separati da virgola; vuoto = quel tipo non si controlla): per esempio Telecamera → `24`. Chi di quel tipo è collegato in un'altra VLAN diventa «fuori posto». Sotto ci sono i **nomi delle VLAN** (una riga per VLAN, `24 = TVCC`): il nome compare nelle schede delle VLAN, nella Vista tecnica e nell'armadio di rete. Sopra le caselle c'è l'elenco **VLAN viste adesso sugli switch** con i loro colori. Senza regole la pagina non giudica. Un dispositivo fuori posto diventa l'evento SOC **Dispositivo nella VLAN sbagliata** alla lettura degli switch, uno per dispositivo e VLAN e al massimo 10 per lettura.

**Proposte dalla rete di adesso** (solo per chi configura il SOC, sopra le caselle): il portale guarda chi è collegato adesso e propone le regole che mancano. Un tipo si propone in una VLAN se almeno il 60% dei suoi dispositivi (e almeno 2) è già lì, per esempio «Telecamera → VLAN 24: 6 su 7 già lì · 1 resterebbe fuori posto». Propone anche i nomi delle VLAN scritti sugli switch (letti a ogni giro della tabella MAC). Sono già spuntate le regole dei tipi sempre accesi (macchine, telecamere, stampanti…) e i nomi veri; PC, telefoni e nomi messi dallo switch («VLAN0013») restano da spuntare a mano. **Applica le spuntate** le salva subito e le trovi nelle caselle, dove puoi correggerle; ogni applicazione resta nell'audit.

**Il nome non compare?** Dopo «Salva» il portale avvisa se una VLAN scritta (nel nome o nelle regole) non ha nessun dispositivo nell'ultima lettura degli switch: di solito il numero è sbagliato oppure lo switch di quella VLAN non viene letto (vedi «Dati parziali» in cima alla pagina). Il numero della VLAN arriva dagli switch: se uno switch numera internamente le tabelle MAC in modo diverso dal numero della VLAN, il portale lo traduce leggendo anche la tabella delle VLAN dello switch (Q-BRIDGE-MIB).

Il portale **vede e segnala, non blocca**: per spostare o isolare un dispositivo in automatico serve un NAC con 802.1X/RADIUS sugli switch.

## Avvisi

**Dispositivi › Rete e VPN › Avvisi** raccoglie in una lista gli alert del SOC nati dalla lettura degli switch (stesso MAC su due porte, VLAN sbagliata, asset critico spostato, dismesso di nuovo in rete, porta o VLAN diversa da quella dichiarata, sparito in orario) e dalla sorveglianza degli asset critici (non raggiungibile, di nuovo raggiungibile, prova).

- In alto i numeri degli avvisi aperti: **Aperti**, **Gravità alta** (critica o alta), **Rete**, **Asset critici**. Il clic filtra la lista.
- All'apertura si vedono solo quelli da gestire; **Stato**, **Fonte**, gravità e data come nella Coda alert.
- Si selezionano più righe e si agisce su tutte insieme con le azioni della Coda alert: **Prendi in carico**, **Apri un ticket con i selezionati**, **Aggiungi a un ticket aperto**, **Chiudi**, **Segna falso positivo**, **Rimanda fino al…**.
- Gli stessi alert sono nella **Coda alert** con **Ambito › Asset e rete**: stessa fonte e stesso conteggio.

## Spostamenti

**Dispositivi › Rete e VPN › Spostamenti** è il registro leggibile di ogni cambio di porta confermato dagli switch: due letture di fila (ogni 15 minuti) vedono il dispositivo su una porta d'accesso diversa. Chi torna subito dov'era non lascia traccia; le porte verso altri switch (Trk1, Po1) non contano. Il registro resta **2 anni**.

- In alto i numeri del periodo: **Spostamenti**, **Cambi di porta**, **Ricomparsi altrove** (tornato in rete dopo più di una settimana su un'altra porta) e **Con cambio di VLAN** (in rosso: di solito il dispositivo è finito in una presa di un altro reparto). Il clic su un numero filtra la tabella.
- Periodo: 7 giorni, 30 giorni, 90 giorni, 1 anno, 2 anni; **Cerca** trova nome, MAC, codice asset, switch o porta.
- Ogni riga dice quando, chi (nome dell'asset o del DHCP, altrimenti il MAC), da dove a dove e la VLAN. Sotto il nome: **Scheda asset**, **Indirizzi IP** e **Solo questo** (tutti gli spostamenti di quel MAC).
- Sono mostrati i 1000 più recenti; **Excel** e **PDF** scaricano le righe con gli stessi filtri (anche dal Centro report).

Gli spostamenti degli asset finiscono anche nella scheda dell'asset (riquadro «In rete» e storico).

## Stato elaborazione

**Elaborazione** (voce **Impostazioni**) dice se i dati stanno arrivando. Il SOC lavora da solo: ogni 15 minuti legge le caselle mail, riconosce i report, applica le regole e calcola i KPI. Di solito non c'è niente da premere.

- **Lettura automatica attiva** con l'ora del prossimo giro: tutto in ordine. Se compare **Lettura automatica NON registrata**, va registrato lo schedule `security_cycle` dalla Centrale di comando.
- **Da guardare**: mail o allegati che non sono stati elaborati, con il motivo. Dopo aver corretto un parser o una configurazione, **Configurazione › Parser › Rielabora** li ripropone.
- **Esegui a mano**: solo per verifiche. Per leggere subito le caselle usa **Leggi ora** in Caselle mail.
