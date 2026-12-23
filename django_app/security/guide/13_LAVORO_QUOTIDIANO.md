# Lavoro quotidiano

Come si usa il SOC ogni giorno: da dove partire, come si lavorano alert, eventi e ticket, come si trova un PC. Le impostazioni e la configurazione sono in altri capitoli.

## Il menu del SOC

In cima a ogni pagina c'è l'intestazione blu con il nome della pagina, la casella **Cerca** e il «?» che apre la guida della pagina. Sotto, il menu ha sette voci con un'icona; un numero rosso o arancione accanto a una voce dice che lì c'è qualcosa da guardare (Segnalazioni: alert critici e alti più scadenze NIS2; Dispositivi: PC con backup ko; Impostazioni: sorgenti mute). La voce aperta mostra le sue pagine in una seconda riga; le pagine accorpate hanno una terza riga.

| Voce | Pagine (seconda riga) | Terza riga |
| --- | --- | --- |
| **Situazione** | Panoramica (pagina di partenza) | |
| **Segnalazioni** | Da gestire, Proposte AI, Eventi grezzi | |
| **Dispositivi** | Elenco, Esposizione, Backup, Software, Rete e VPN | Esposizione: Da correggere, Installate, Tempi di correzione, Rischi accettati, Console WatchGuard · Rete e VPN: Indirizzi IP, Accessi VPN |
| **Persone e accessi** | Utenti, Gruppi mail, Account AD, Accessi VPN | |
| **Registro accessi** | Panoramica, Archivi, Indagini, File degli amministratori, Report, Conformità | Conformità: Requisiti, Amministratori di sistema, Archivio e sigilli, Verifica annuale, Conservazione e trattamento |
| **Conformità e report** | Analisi del periodo, ISO 27001, Librerie del portale | |
| **Impostazioni** | Fonti dei dati, Avvisi e automatismi, Soppressioni e silenzi, Raccolta del registro, Configurazione, Guida | Fonti dei dati: Fonti (con il Battito del SOC), Caselle mail, Carica report · Raccolta del registro: Fonti, Server e virtualizzazione, Attività della raccolta, Spazio e manutenzione |

Le pagine di prima restano raggiungibili con lo stesso indirizzo e accendono la voce in cui sono finite: Alert, Ticket e Incidenti (dettagli e filtri avanzati) stanno sotto **Da gestire**; Patch e protezione, Vulnerabilità e la scheda CVE sotto **Da correggere**; i vecchi indirizzi di Report, KPI e Storico portano ad **Analisi del periodo**, «Cosa fare oggi» alla **Panoramica**, Battito e Letture automatiche a **Fonti dei dati**, la vecchia pagina delle regole di soppressione a **Soppressioni e silenzi**, sempre con i filtri che avevano. Il vecchio «Tutto ciò che è aperto» porta a **Da gestire** con le aperte. Il **Registro accessi**, **Account AD** e **Raccolta del registro** compaiono solo a chi ha l'azione «Consultare il registro accessi»; le voci di Impostazioni, tranne la Guida, solo a chi può aprire le impostazioni del SOC.

La scheda **Configurazione** di Impostazioni (la vecchia Panoramica delle impostazioni, solo con il permesso di configurazione) apre tutte le altre pagine, divise per compito: *Da dove arrivano i dati* (caselle mail, letture automatiche, sorgenti e parser, inventario software, software e CVE), *Cosa diventa un alert* (regole, soppressioni, automatismi di rientro, backup attesi), *Chi viene avvisato* (avvisi e automatismi, canali di notifica, ticket), *Controllo e manutenzione* (diagnostica, autoconfigurazione, elaborazione, registro modifiche, impostazioni tecniche). Ogni voce dice a cosa serve e com'è messa («2 caselle attive · ultima lettura oggi alle 12:10»; pallino verde, arancione o rosso). In cima **Da sistemare** elenca solo le cose concrete da fare (nessuna casella attiva, letture con errore, nessun canale di notifica, software da collegare alle CVE, sorgenti in ritardo, backup attesi non arrivati), ognuna con il link. Nelle pagine aperte dalla Panoramica, sotto il menu, «← Configurazione» riporta indietro.

## Da dove partire

1. Apri **Situazione › Panoramica**. In alto c'è il verdetto della giornata con il numero delle segnalazioni aperte (le urgenti sono nella barra di stato), sotto l'elenco completo di **Cosa fare oggi** (vedi sotto), dalla più urgente, ognuna con il pulsante che porta dove si fa. A destra la sintesi dell'AI e le **Fonti dati**, con l'ora dell'ultimo report di ogni casella.
2. Se ti serve un riassunto, in **Sintesi del giorno** premi **Chiedi all'AI**: l'AI aziendale riassume in poche frasi cosa è più urgente e da dove partire. Nessun dato esce dall'azienda.
3. Apri **Segnalazioni › Da gestire**: tutti gli incidenti, i ticket e gli alert ancora aperti, per tutto il team, dal più urgente. Non c'è un elenco «per persona»: chi è libero prende la voce in cima; il chip **Senza responsabile** mostra quelle che nessuno segue.
4. Guarda **Postura dei PC**: un riquadro per PC con il suo **indice di postura** (0-100, la stessa regola e lo stesso numero della scheda del dispositivo), dal peggiore. In alto l'indice medio e i filtri **A rischio** (sotto 50), **Da migliorare** (50-79), **Postura buona** (80 e oltre), più la ricerca per nome. Passando sopra a un riquadro si vede il motivo principale; un clic apre la scheda del PC. Accanto al numero una freccia dice di quanto è cambiato in 7 giorni (▼ rossa se peggiora, ▲ verde se migliora). Il calcolo resta in memoria 10 minuti: **Ricalcola** lo rifà subito.
5. Guarda **Le aree** della Panoramica (firewall, computer, backup, accessi VPN, vulnerabilità, Secure Score). Sotto ogni numero è scritto se è l'**ultimo valore letto**, il **totale degli ultimi 7 giorni** o lo stato di **adesso**. Le aree senza dati stanno in fondo. Se la data dell'ultimo dato è segnata come **dati vecchi**, quella fonte non sta arrivando e i suoi numeri vanno letti con prudenza. L'area **Vulnerabilità** conta le CVE che colpiscono i nostri PC secondo l'inventario software e la quota di software controllabili (collegati a un CPE). In fondo, **Andamento**: il grafico degli ultimi 7 giorni con i totali del periodo.

## La barra di stato

Sotto il menu ci sono quattro riquadri che si aggiornano da soli ogni minuto: verde se è tutto a posto, arancione o rosso se c'è da intervenire. Ogni riquadro è un link:

| Voce | Cosa conta |
| --- | --- |
| segnalazioni urgenti | Alert, ticket e incidenti aperti critici o alti, più gli incidenti con una notifica di legge scaduta o in scadenza. Apre **Segnalazioni › Solo urgenti** |
| scadenze NIS2/GDPR | Incidenti con una notifica scaduta o in scadenza entro 12 ore |
| PC con backup ko | PC e server con l'ultimo backup fallito o senza un backup riuscito oltre la soglia. Apre **Backup › Solo backup ko** |
| sorgenti in ritardo | Caselle che non mandano report nei tempi attesi. Apre **Impostazioni › Caselle mail** filtrato su **In ritardo**: la colonna **Report** dice «Nessun report» o «Lettura ferma», con l'ultimo report e la cadenza attesa |

Il colore dice la situazione: verde a posto, arancione da guardare, rosso urgente. A destra c'è l'ora dell'ultimo report arrivato.

### Un numero, un significato

Ogni numero del SOC ha una sola definizione e si legge allo stesso modo ovunque compaia: riquadri, numeri sul menu, Panoramica ed elenchi. Il numero rosso su **Segnalazioni** nel menu è lo stesso dei riquadri «segnalazioni urgenti» e del chip **Solo urgenti**; il numero su **Dispositivi** è quello dei PC con backup ko, uguale al riquadro della barra e al filtro **Backup ko** dell'elenco Dispositivi (tutti guardano gli ultimi 90 giorni di report). Il clic su un numero apre un elenco con esattamente quelle righe. I backup si contano sempre **per PC**: i singoli job falliti si vedono nella scheda del PC e nella pagina Backup.

## Cercare qualcosa

La casella **Cerca** in alto trova anche i **programmi installati** (con quanti PC li hanno: un clic apre Dispositivi › Software filtrato) e i PC per **indirizzo IP**, **MAC** o **seriale** (da DHCP/DNS, Intune e WatchGuard).

La casella **Cerca** nel menu del SOC trova incidenti, ticket, alert, PC e server, vulnerabilità. Basta un pezzo di nome: un nome PC, un codice `INC-…`, un numero di ticket, una CVE. Servono almeno due caratteri.

## Anteprime e selezione multipla

- **Anteprima**: nelle liste (alert, ticket, incidenti, eventi, PC, Da gestire, alert collegati a un ticket o a un incidente, chiusi dall'AI) un clic sulla riga (non sul link né sulla casella) apre il dettaglio in un pannello laterale, senza perdere la lista. Con le frecce **←** e **→** passi alla riga precedente o successiva, con **Esc** chiudi. Le azioni del pannello (prendere in carico, chiudere…) restano sulla lista. Nel pannello del **ticket** c'è anche **Cambia stato** (per chiudere scrivi l'esito, come nella scheda); in quello dell'**incidente** **Assegna a me**; in quello del **PC** **Apri un ticket per questo PC**. Nelle tabelle delle patch e nella scheda CVE il nome del PC apre il suo pannello (Ctrl+clic: la scheda PC).
- **Raggruppa**: sopra ogni tabella del SOC, **Raggruppa ▾** divide le righe per una colonna (per PC, per patch, per CVE, per stato, per responsabile…). Ogni gruppo mostra quante righe ha e si apre o chiude con un clic; la sua casella seleziona tutte le righe del gruppo per le azioni multiple. Una patch che corregge più CVE compare sotto ognuna (le copie sono più chiare e non selezionabili). La scelta resta salvata per te.
- **Dove si selezionano più righe**: Segnalazioni, Registro incidenti, Eventi, Backup (PC, job, log), **Dispositivi** (ticket per i PC scelti, e **Collega gli asset proposti** per chi configura il SOC), **Patch e protezione › Installazioni non riuscite**, **Tempi delle patch › Patch ferme** (un ticket con un'attività per ogni PC delle patch scelte), **Da correggere** (un ticket per i PC scelti) e la tabella **Esito per host** della scheda CVE (ticket, **Accetta il rischio** sui PC scelti, **Conferma le proposte dell'AI**), **Proposte AI › Chiusi dall'AI** (**Riapri le selezionate**, con il perché obbligatorio), **Soppressioni** e **Rischi accettati** (revoca insieme, con un motivo unico). In Rischi accettati un clic sulla riga apre il pannello della CVE.
- **Selezione multipla**: la casella in testa alla riga seleziona; la casella nell'intestazione seleziona tutte le righe della pagina. In fondo compare la barra con le azioni possibili e il conto dei selezionati. Le righe in uno stato non compatibile vengono saltate e il messaggio finale lo dice.

## Scaricare gli elenchi (CSV)

Accanto ai filtri di **Segnalazioni** (con **Alert** o **Ticket** scelti in alto escono le loro colonne), **Registro incidenti**, **Eventi**, **Accessi VPN**, **Dispositivi**, **Backup › Log completo**, **Vulnerabilità** (elenco CVE), **Correzioni CVE**, **Patch installate** e **Tempi delle patch** c'è **Scarica CSV**; in **Prove di ripristino** il pulsante sta sul registro. Il file contiene **tutte** le righe dei filtri scelti, non solo quelle a video: anche oltre la pagina, oltre il taglio delle 300 segnalazioni per tipo, delle 300 esecuzioni di backup e delle 500 CVE. Colonne in italiano, separatore «;» (si apre con Excel), date «gg/mm/aaaa hh:mm», stati e gravità come a video. Una cella che inizia con «=», «+», «-» o «@» viene protetta con un apice, così Excel non la esegue come formula. Lo scarico richiede l'accesso al SOC, come la pagina, e resta nell'audit del portale con il numero di righe e i filtri.

## Le segnalazioni

**Segnalazioni › Da gestire** mette in un elenco solo gli alert, i ticket e gli incidenti. L'ordine è quello di lavoro: prima le notifiche NIS2/GDPR scadute o in scadenza, poi la gravità (critico, alto, attenzione, medio, basso, info), poi le più vecchie. In alto sette chip rapidi, ognuno con il totale delle righe che apre: **Aperte**, **Urgenti** (critiche o alte, o con una notifica NIS2/GDPR scaduta o in scadenza: lo stesso numero del riquadro e del menu), **In scadenza** (incidenti con una notifica di legge scaduta o in scadenza), **Alert**, **Ticket**, **Incidenti** e **Senza responsabile** (aperte e non assegnate a nessuno). Sotto si filtra per **Stato** (anche solo prese in carico, rimandate o silenziate), **Gravità** (più di una insieme) e testo (titolo, PC, CVE, sorgente). L'elenco si ferma alle 300 più recenti per tipo (1500 se ne scegli uno solo): quando succede (capita soprattutto con «Chiuse» o «Tutte») un avviso giallo dice «Elenco tagliato: mostrate N di M» e **Scarica CSV** le contiene tutte.

Ogni riga dice il tipo, la gravità, che cosa è, dove (il PC o la sorgente), lo stato, da quanto tempo è aperta e chi se ne occupa. Un clic sulla riga apre l'anteprima laterale con le azioni; il titolo apre la pagina completa.

**Più righe insieme.** Ogni riga ha una casella: selezionane quante vuoi (Maiusc+clic per un intervallo, la casella in testa per tutte quelle visibili) e in basso compare la barra con il numero dei selezionati. **Azioni ▾** apre il pannello a tendina con le azioni del tipo scelto: per gli alert **Prendi in carico**, **Chiudi**, **Segna falso positivo** (il motivo è obbligatorio), **Apri un ticket con i selezionati** e **Aggiungi a un ticket aperto**; per i ticket **Assegna a me**, **Assegna a…** e **Cambia stato** (per chiudere serve l'esito); per gli incidenti **Diventa responsabile** e **Cambia stato**. Si lavora un tipo alla volta: appena selezioni un alert, le caselle dei ticket e degli incidenti si spengono finché non premi **Annulla selezione**.

**Accetta il rischio e chiudi**: chiude gli alert scelti con l'esito «Rischio accettato» e il motivo scritto (almeno 10 caratteri), visibile nella storia di ogni alert. **Rimanda fino al…**: gli alert escono dalla coda e tornano il giorno scelto.

**Un problema, una riga.** Un alert che sta in un ticket aperto non ha una riga sua: è dentro quella del ticket, in **N alert dentro** (si apre con un clic). Resta fuori solo se è più grave del ticket. Scegliendo **Alert** in alto si vedono tutti, con il numero del ticket accanto. I numeri di Aperte e Urgenti seguono la stessa regola; rimandati e silenziati non sono urgenti.

**Altri filtri**: fonte, argomento (programmi da aggiornare), solo rete e asset critici, date di creazione e di chiusura, ticket aperti dal portale o a mano, ticket assegnati a me. I filtri di un solo tipo mostrano solo quel tipo. Gli indirizzi della vecchia Coda alert, della lista Ticket e degli Avvisi di rete aprono questa pagina con gli stessi filtri.

**Programmi da aggiornare.** Le CVE critiche o sfruttate non aprono più un alert ciascuna: ce n'è uno per programma («Aggiorna Google Chrome su 31 PC»). Il ticket non nasce da solo: lo apri tu, se serve assegnare il lavoro o raggruppare più alert. Dentro ci sono PC, versione da installare e CVE; si aggiorna a ogni ricalcolo e si chiude da solo quando nessun PC è più impattato. Si spegne in Impostazioni › Avvisi e automatismi (torna un alert per CVE).

**Segnali sullo stesso PC, persona o indirizzo.** Ogni mezz'ora circa il portale incrocia le fonti (WatchGuard, Firebox, Entra, Registro accessi, VPN, Defender): se sullo stesso soggetto ci sono segnali di due tipi diversi (malware, contatti pericolosi, accessi anomali, cambi di privilegi), o un malware su un PC senza protezione, apre un alert solo con tutti i fatti in ordine di tempo.

**Non avvisarmi più per questi.** Chiudendo un alert che non è un problema (normale, falso allarme, rischio accettato) si può chiedere di non riceverlo più: si sceglie per cosa vale (questo caso, lo stesso problema per quel PC o quella persona, ovunque) e per quanto; accanto c'è quanti alert avrebbe evitato negli ultimi 30 giorni. Malware e CVE sfruttate non si possono silenziare. Le regole create sono in **Impostazioni › Soppressioni e silenzi**, dove il portale propone anche quelle che ricava dalle vostre chiusure: mai per i backup falliti e per modifiche o accessi degli amministratori.

**Applica anche a.** Per gli alert il pannello propone **Solo i selezionati**, **Anche gli alert uguali** (stessa sorgente, stesso tipo e stesso titolo su altri PC o utenti: lo stesso servizio installato su dieci PC) e **Anche gli alert simili** (stessa sorgente e stesso tipo di evento, qualunque titolo). Accanto a ogni voce c'è quanti alert aggiunge, contati fra gli ultimi 3000 alert attivi; un alert arrivato dopo il conteggio resta fuori.

**Alert simili dall'anteprima.** Nel pannello di un alert, sotto le azioni, il riquadro **Alert simili** dice quanti altri alert aperti riguardano la **stessa CVE** sugli altri PC, lo **stesso software** (tutte le CVE di quel programma) e lo **stesso PC**; per gli alert non legati a una CVE vale lo stesso problema sullo stesso PC, job o utente. Per ogni criterio vedi anche quanti sono **già stati chiusi e come**: l'esito (risolto, non rilevante, rischio accettato, falso positivo), chi ha deciso, quando e il motivo scritto; il nome del PC apre quell'alert nel pannello. Con **Chiudi insieme** scegli il criterio, l'esito e scrivi il motivo: chiude questo alert e tutti i simili aperti in un colpo, il motivo resta su ognuno e un alert arrivato dopo che avevi aperto il pannello resta aperto. **Chiudi solo questo** chiude il singolo alert come prima. Per gli alert CVE il pannello mostra anche CVE (con link alla scheda), CVSS, il segno **Sfruttata (KEV)**, il software e il termine di correzione con i giorni di ritardo; il dispositivo viene dai dati dell'alert anche quando non è collegato a un asset. Gli **Eventi** letti dai report non sono nell'elenco: sono molti e per lo più già giudicati a posto, quindi hanno la loro scheda.

## Alert

Gli **alert** sono ciò che il motore ha giudicato un problema. Si vedono tutti in **Segnalazioni › Da gestire** scegliendo **Alert**, cento per pagina; gli incidenti hanno anche il **Registro incidenti**.

### Leggere un alert

La scheda dell'alert va dall'alto in basso così:

- **Cosa è successo**: in testa gravità, stato, quando è nato e la presa in carico; sulla riga sotto PC, asset, persona, fornitore e incidente collegati, poi il **Controllo** che è scattato scritto in parole e i dati dell'evento in chiaro (MAC, switch, porta, VLAN, utente, computer, ora…), senza voci vuote né codici interni.
- **Il dispositivo**: se l'evento cita un MAC, un IP o il nome di un computer, il portale lo risolve con i dati di rete (switch, DHCP, Intune, WatchGuard, punti rete degli asset): nome e da dove viene, indirizzo IP, produttore e che cos'è, asset collegato (o «Crea asset»), dove era nell'alert e dove è adesso, VLAN, presenza ora per ora negli ultimi 7 giorni e i fatti salienti (prima volta in rete, cambi di porta). Se il lease DHCP di quell'IP è passato a un altro dispositivo, il riquadro resta sul MAC dell'evento. Un IP esterno (da internet) non ha riquadro: è già in «Cosa sappiamo» con gli accessi da quell'indirizzo.
- **Cosa sappiamo dagli altri dati del portale**: gli stessi indirizzi, utenti, PC o job incrociati con lo storico (accessi VPN, backup, asset), i precedenti e gli alert simili già chiusi o scartati.
- **Stessa minaccia su più PC**: «Cosa sappiamo» dice prima cosa hanno in comune (file, account, reparto, patch critiche che mancano su tutti), poi per ogni PC asset, utente principale, patch critiche mancanti e altri alert (primi 12 PC, gli altri per nome).
- **Come rispondere**: la procedura consigliata per quel tipo di alert; per WatchGuard ci sono passi distinti per malware, exploit, siti pericolosi, programmi bloccati e stessa minaccia su più computer. Nel riquadro **Ticket** qui a destra, **Con i passi di «Come rispondere» come attività** (già spuntato) li porta nel ticket.
- **Chiedi all'AI**: **Spiega con l'AI** dice cosa è successo, perché è scattato, quanto è urgente e cosa fare, tenendo conto dello storico della pagina. Se l'AI ha già esaminato l'alert, c'è la sua **Proposta automatica** (esito, motivo, prove) con **Conferma e chiudi** e **Scarta** (sezione «Proposte di chiusura dell'AI» qui sotto). **Proponi la soluzione** dà la causa probabile, i passi per risolvere e come verificare, con il modulo di chiusura già compilato (Risolto, Non rilevante, Rischio accettato o Falso positivo): correggilo se serve e chiudi solo dopo aver fatto i passi. Con **Cerca anche sul web** l'AI legge anche gli avvisi ufficiali sui codici CVE, KB o d'errore (capitolo «Impostazioni e AI»).

Più in basso: il ticket collegato e la timeline dell'alert. Le occorrenze compaiono solo se l'evento si è ripetuto; evidenze e report d'origine solo se ci sono.

### Le azioni

| Azione | Quando usarla |
| --- | --- |
| Prendi in carico | Te ne occupi tu: nell'alert resta scritto chi l'ha preso in carico |
| Posticipa (in coda: **Rimanda fino al…**) | Non si può fare nulla adesso: l'alert torna da gestire alla data scelta. Dalla coda si rimandano più alert insieme fino al giorno scelto |
| Chiudi | Si sceglie **perché**, con un clic: **Corretto** (si scrive cosa si è fatto), **Si è sistemato da solo**, **Normale, è voluto**, **Rischio accettato** (si scrive perché), **Falso allarme**, **Doppione**, **PC spento o fuori rete**. L'esito (risolto, non rilevante, rischio accettato, falso positivo) lo ricava il portale. Senza motivo l'alert non si chiude, anche in blocco: in Proposte AI, nel pannello dei backup e in «Chiudi insieme» lo stesso elenco è nella tendina «Perché lo chiudi?» |
| Silenzia | Rumore noto su questo alert |
| Riapri | Un alert chiuso va ripreso in mano |
| Riverifica | Prima di chiudere a mano: rifà il controllo con i dati di adesso (vedi sotto) |

### Riverifica: c'è ancora?

**Riverifica** (scheda dell'alert, pannello laterale e, per più alert, **Azioni › Riverifica** in Segnalazioni) rifà il controllo di quel tipo di alert con i dati che il portale ha adesso. Risponde in tre modi:

- **Non c'è più**: l'alert si chiude da solo con il motivo «Si è sistemato da solo» e la prova (es. «Backup completato correttamente il 14/12», «Defender non la vede più su nessun PC»).
- **C'è ancora**: dice da quale dato e di quando (es. «Google Chrome 129.0… letta da WatchGuard il 15/12 09:43»). Se hai appena aggiornato, il dato nuovo arriva con la prossima lettura: **Rileggi «…»** la fa partire subito, poi riverifica.
- **Non verificabile**: l'alert è un evento (un accesso, un blocco USB, una modifica in Entra) e non c'è uno stato da rileggere, oppure la fonte non risponde (es. la lettura delle CVE di Defender senza permesso).

Cosa rilegge, per tipo: ciclo di vita dei PC (Intune e WatchGuard), Registro identità, Registro accessi (raccolta ripresa, audit fermo da 24 ore), CVE oltre il termine e PC con versione vulnerabile (inventario software), CVE delle mail di Defender (PC letti da Defender), backup (un'esecuzione riuscita dopo il fallimento), programmi nuovi (decisione nel Catalogo o programma sparito), WatchGuard «devices blocked» (chiavetta bloccata: si chiude dopo 24 ore senza nuovi blocchi), avvisi di rete (stato attuale del MAC negli switch: di nuovo in rete, VLAN giusta, porta dichiarata, dispositivo collegato a un asset, MAC su una sola porta). Un dispositivo di rete spento è «non verificabile» finché non si ricollega. Malware, botnet e VPN restano eventi da valutare. Ogni riverifica resta nella timeline dell'alert.

Una volta l'ora il SOC fa la riverifica da solo sugli alert delle mail di Defender, dei backup, di WatchGuard «devices blocked» e della rete; gli altri tipi hanno già la loro chiusura automatica nel giro del modulo. Le ore per i blocchi USB (24) si cambiano nella stessa sezione. Interruttore in Impostazioni › «Riverifica degli alert e salute delle letture».

Falso allarme, Normale, Doppione, PC spento, Rischio accettato e Silenzia contano per la **soppressione appresa**: dopo tre volte lo stesso alert non viene più aperto. Vedi il capitolo [Automatismi e vulnerabilità](/soc/docs/12-automatismi-e-vulnerabilita/#soppressione-appresa). Le differenze tra gli stati sono spiegate in [Ciclo di vita degli alert](/soc/docs/07-alert-lifecycle/).

## Cosa fare oggi

**Cosa fare oggi**, in cima a **Situazione › Panoramica**, mette in un solo elenco quello che prima stava in cinque posti (Da guardare adesso, Da fare a mano, Proposte AI, Da correggere, Backup). Una riga per **problema reale**, non per alert, con:

- **urgenza**: *Subito* (backup fermi o falliti, vulnerabilità già usate dagli attaccanti o oltre il termine di correzione, alert critici, notifiche di legge), *In settimana*, *Quando puoi*;
- il **titolo** che dice il gesto: «Aggiorna Teamviewer su NBSGENTILE», «Fai ripartire il backup di 6 server», «Decidi: accesso insolito a Microsoft 365 su …»;
- **Perché**: il rischio in una frase; **Cosa fare**: i passi; **Dove**: i PC o i server;
- **chiude N alert**: quanti alert si chiudono da soli quando il problema è risolto;
- il pulsante che porta dove si fa (piano aggiornamenti, Backup › Server, la decisione in Proposte AI…).

Da dove arriva ogni riga, una volta sola: notifiche NIS2/GDPR in scadenza; backup (server fermi o falliti, server senza backup, job fermi, report attesi non arrivati, PC con backup ko); un programma del **piano aggiornamenti** per riga (i primi 12, poi «gli altri N programmi»); gli alert ancora **da decidere** che il piano non chiude, uno per gruppo, con la proposta dell'AI se c'è; le vulnerabilità di Defender che il portale non può verificare (senza programma né dati NVD), in una riga sola; le cose che solo una persona può sistemare (letture che non riescono o leggono poco, password degli account del portale in scadenza, chiave NVD mancante); gli altri punti della Situazione (protezione dei PC, licenze, firewall). Non c'è niente da spuntare: una voce sparisce quando il problema non c'è più. Calcolo ogni 5 minuti; «Ricalcola» lo rifà subito.

## Piano aggiornamenti

**Dispositivi › Esposizione › Da correggere › Per aggiornamento** mette in fila i gesti, non le CVE: una riga per programma da aggiornare, dal gesto che chiude più alert. In alto: quanti alert CVE sono aperti e **quanti aggiornamenti, presi dall'alto, ne chiudono 8 su 10**.

Ogni riga dice:

- **Cosa fare**: «Aggiorna alla versione X o successiva» (la versione da cui l'NVD dice corrette le CVE *di quel programma*, solo i range che contengono la versione installata), «Installa gli aggiornamenti di Windows (Windows Update) e riavvia» per Windows (con i KB che indica Defender, se li indica) oppure «Aggiorna all'ultima versione» quando l'NVD non lo dice;
- **PC**, **CVE** (con quante sfruttate, KEV, e quante oltre il termine) e **alert** aperti che seguono quelle CVE, con la percentuale cumulata («78% con i precedenti»).

Aprendo la riga: i PC con la versione installata (prima quelli oltre il termine), le CVE e due pulsanti: **Riverifica gli alert** (hai già aggiornato? rifà il controllo e chiude quelli rientrati) e **Apri un caso** (un caso con quegli alert, assegnato a te, per seguire il lavoro o passarlo a un collega). **Scarica CSV** dà il piano intero; **Ricalcola** lo rifà subito (altrimenti resta valido 5 minuti).

Le fonti sono le stesse della vista «Per PC»: le CVE con esito «Impatta» dell'inventario (senza rischio accettato), raggruppate come nel Catalogo software, e, per le CVE degli alert che l'inventario non collega a un programma (le mail di Defender), il programma che indica Defender. Windows è una riga per edizione (Windows 11, Windows Server 2019…). Un alert che riguarda due programmi (es. una CVE di Chromium su Chrome e Edge) si chiude quando sono aggiornati tutti e due.

## Proposte di chiusura dell'AI

**Segnalazioni › Proposte AI** è il punto da cui smaltire gli alert aperti: sono raggruppati, e l'AI locale lavora sui gruppi. In testa conta gli alert **da decidere**: gli aperti senza i rimandati e i silenziati, che hanno già una decisione a tempo; per questo il numero può essere più basso degli alert aperti di Segnalazioni.

**Gruppi.** Lo stesso problema sullo stesso PC, job di backup o utente è un gruppo; le CVE stanno tutte nel gruppo del loro tipo. La pagina mostra i tipi di alert dal più grave e, dentro, i gruppi: scegli l'esito, scrivi il motivo e premi **Chiudi i N alert**. **Chiudi tutti i N** fa lo stesso per tutto il tipo. Il motivo è obbligatorio e resta su ogni alert; un alert arrivato mentre avevi la pagina aperta resta aperto. Una chiusura di gruppo conta come una decisione sola, anche per quello che impara l'AI.

Ogni 15 minuti (lettura «ai_proposte»), per i gruppi dal più grande, l'AI esamina l'alert più recente, purché aperto da almeno 2 ore e non più vecchio di 60 giorni:

1. il portale raccoglie le **prove** dai report arrivati dopo l'alert: se lo stesso evento si è ripetuto o no, l'ultima esecuzione del job di backup, gli altri report sullo stesso PC, utente o IP;
2. aggiunge le **decisioni passate** su alert dello stesso tipo (stessa sorgente e stesso tipo di evento, prima quelli sullo stesso PC/job/utente): come li avete chiusi o riaperti e con quale motivo, e le proposte che avete scartato con la vostra nota;
3. l'AI propone l'esito (Risolto, Non rilevante, Rischio accettato, Falso positivo o «Lasciare aperto»), la confidenza, il motivo e le prove che lo dimostrano. Se non cita nessuna prova vera, la proposta diventa «Lasciare aperto».

Un alert viene riesaminato solo quando cambia qualcosa: un report nuovo, una decisione nuova sullo stesso soggetto, l'evento che non si ripete da 1, 3, 7, 14 o 30 giorni.

| Azione | Cosa succede |
| --- | --- |
| **Conferma e chiudi** | L'alert si chiude a tuo nome con l'esito proposto e il motivo (che puoi correggere). Conta come conferma |
| Chiudere l'alert in un altro modo | Dalla scheda dell'alert, con un altro esito: la proposta risulta «chiusa con un altro esito» e conta come errore |
| **Scarta** | L'alert resta aperto. Scrivi perché: la nota entra nelle decisioni passate dei prossimi alert dello stesso tipo |
| **Riapri** (tra i chiusi dall'AI) | L'alert torna aperto; anche la riapertura dalla scheda dell'alert vale. Conta come errore grave. Con **Riapri le selezionate** se ne riaprono più insieme: il perché è obbligatorio e resta su ognuno |

### Quando chiude da sola

Quando l'AI chiude da sola, chiude anche gli alert più vecchi dello stesso gruppo, ognuno con gli stessi limiti: un critico nel gruppo resta aperto.

Per ogni tipo di alert ed esito la tabella **Cosa ha imparato** conta le conferme di fila. Quando le ultime **5** (impostazione «Conferme per chiudere da sola») sono tutte conferme, le proposte successive con quell'esito chiudono l'alert da sole: nella timeline compare «Chiuso dall'AI (appreso da N conferme di fila)» con il motivo e le prove, attore `system:ai`. Non succede mai se:

- la confidenza è sotto l'**80%** (impostazione «Confidenza minima per chiudere da sola»);
- l'alert è critico, parla di minacce o malware, riguarda una CVE sfruttata attivamente (KEV) o un tipo escluso dalla soppressione appresa;
- l'AI non cita prove;
- la chiusura automatica è spenta.

Una correzione, una proposta scartata o un alert riaperto azzerano le conferme di quel tipo ed esito: l'AI torna a proporre soltanto finché non le riguadagna. Le chiusure fatte dall'AI non contano per la soppressione appresa. Le proposte di alert chiusi dalle regole di rientro, posticipati o silenziati diventano «superate».

Si regola in **Impostazioni › Avvisi e automatismi › Proposte di chiusura dell'AI**; tempi ed errori di ogni giro sono in **Fonti dei dati** («Esegui ora» fa un giro più lungo subito).

## Eventi

**Eventi** mostra **tutto** quello che è arrivato dai report, anche ciò che il motore ha giudicato a posto e non ha trasformato in alert. Serve a due cose: capire cosa succede davvero e trovare gli **allarmi mancati**.

- Il grafico **Eventi per giorno** distingue gli eventi con alert da quelli senza. Un clic su un giorno filtra il registro su quel giorno.
- La colonna **Decisione del motore** dice cosa è stato fatto: alert creato, soppresso da una regola, solo statistica, da valutare.

### Un evento che doveva essere un allarme

1. Apri l'evento. Se vuoi un parere, premi **Chiedi all'AI** in «È un allarme?»: l'AI guarda l'evento, lo storico e gli allarmi che avete già promosso a mano e propone un verdetto.
2. Se è un allarme, compila **Titolo dell'alert**, **Gravità** e **Perché è un allarme**, poi **Crea l'alert**.
3. Con la spunta **Impara** il sistema crea una **regola appresa**: d'ora in poi crea da solo l'alert per gli eventi simili. «Simili» vuol dire stesso tipo di evento e stessi valori nei campi spuntati: togli una spunta per allargare (più alert), aggiungine una per restringere.
4. Se invece è a posto, **È a posto, nessun alert**: l'evento viene segnato come confermato da te.

Dalla lista si può fare lo stesso su più eventi insieme: **Sono a posto** oppure **Sono allarmi: crea gli alert**.

Le regole apprese sono elencate in cima alla pagina Eventi, con quante volte sono scattate: **Disattiva** le spegne senza perdere lo storico. Se un evento è stato fermato da una soppressione, promuoverlo ad alert spegne anche la soppressione appresa che lo aveva fermato.

## Ticket

Il **ticket** è il caso su cui si lavora: raccoglie uno o più alert e porta responsabile, stato, attività e note.

- **Come nasce**: da solo per le CVE critiche (raggruppate per prodotto) e per i backup falliti; a mano dalla scheda di un alert («Apri ticket») o da Segnalazioni selezionando più alert.
- **Responsabile**: **Prendo io** oppure scegli una persona e **Assegna**. Assegnare un responsabile o aggiungere un'attività porta il ticket in lavorazione.
- **Attività**: i passi da fare per chiudere il ticket, da spuntare man mano. Se c'è una procedura consigliata per quel tipo di problema, la aggiungi con un clic. **Proponi con l'AI** in «Prossimi passi» suggerisce cosa fare dopo (con **Cerca anche sul web** anche dagli avvisi ufficiali su CVE, KB e codici d'errore del ticket); scegli tu quali passi diventano attività.
- **Note di lavoro**: tutto quello che serve a chi verrà dopo. Finisce nella timeline insieme alle azioni sugli alert collegati.
- **Chiusura**: in **Cambia stato** scegli l'esito (Risolto, Chiuso, Falso positivo) e scrivi il motivo; con la spunta chiudi insieme gli alert ancora aperti. **Scrivi l'esito con l'AI** prepara una bozza da rivedere.
- **Chiusura automatica**: quando tutti gli alert del ticket sono chiusi (da soli o da te), il ticket si chiude con loro, a meno che abbia attività ancora da fare.
- **Incidente**: se il problema ha avuto un impatto reale, **Apri incidente** dal ticket. Vedi [Incidenti e report](/soc/docs/14-incidenti-e-report/).

In Segnalazioni il chip **Senza responsabile** mostra anche i ticket che nessuno sta seguendo.

## Analisi dello storico

La sezione **Storico** di **Conformità e report › Analisi del periodo** guarda il periodo scelto in alto e mostra cosa migliorare:

- **Alert che si ripetono** e come sono finiti;
- **Falsi positivi ricorrenti**: candidati a una regola di soppressione; **Crea soppressione** (per chi configura il SOC) apre il modulo della soppressione manuale già compilato con nome, sorgente, tipo di evento e motivo, da rivedere prima di salvare;
- **Scartati dal motore** e **Allarmi mancati** (eventi promossi a mano);
- **Fermi** (stato di adesso, qualunque sia il periodo): alert aperti da più di 7 giorni, ticket fermi da più di 14;
- **Come sono stati chiusi**: i motivi scritti da chi li ha gestiti.

**Analizza con l'AI** propone fino a 5 azioni (soppressioni, cause da risolvere alla radice, ticket da chiudere o riassegnare). Non cambia nulla: decidi tu.

## Caricare un report a mano

Di solito i report arrivano da soli dalle caselle mail. Quando un report non è arrivato, oppure ne hai uno da un'altra fonte, lo carichi da **Impostazioni › Fonti dei dati › Carica report** ([apri](/soc/inbox/)).

1. In **Carica o incolla un report** scegli il **File del report** (PDF, CSV, TXT, EML o LOG), oppure incolla il contenuto in **Testo**.
2. Compila **Mittente** e **Oggetto** come nella mail originale: servono a riconoscere la sorgente.
3. In **Sorgente** lascia **Riconoscimento automatico**, oppure scegli tu la sorgente e il parser se sai da dove viene il report.
4. **Tipo di contenuto** si lascia vuoto, salvo casi particolari (per esempio `text/plain` per un testo incollato).
5. Premi **Elabora report**.

Il report viene elaborato subito, come se fosse arrivato per mail: gli alert e i ticket che ne nascono sono veri. In **Ultimo risultato** vedi l'esito (**Riuscita**, **Scartato** se il report non è stato elaborato, per esempio perché già arrivato, **Errore**), la sorgente riconosciuta, il parser usato e quante metriche, eventi, alert, evidenze e ticket ha prodotto, con gli avvisi e gli errori.

Se la sorgente risulta «Nessuna» o il parser è vuoto, il report non è stato letto: scegli la sorgente a mano e riprova, oppure verifica con la [Diagnostica](/soc/docs/17-moduli-diagnostica-documentazione/#provare-se-una-mail-viene-riconosciuta).

Sotto ci sono **Ultimi 10 report**, **Ultimi 10 messaggi ricevuti** e **Ultimi 10 file caricati**, con il loro stato, e l'elenco **Sorgenti e parser** configurati.

## Scheda PC e server

Dall'elenco Dispositivi, da un risultato di ricerca, dalla pagina Backup o Vulnerabilità o da un alert si apre la **scheda PC**. Mostra solo quello che sanno le fonti del SOC e le caratteristiche della macchina: niente manutenzione né altro del registro asset (per quello c'è il pulsante **Scheda asset**). Si apre anche per i PC visti solo da Intune o dall'inventario software.

- **Testata**: nome, produttore e modello, utente, verdetto, release di Windows (rossa se fuori supporto, gialla se in scadenza), quante fonti su 4 vedono il PC, seriale, IP, MAC, switch e porta, asset collegato. A destra l'**Indice di postura** e i pulsanti **Controlla con l'AI**, **Scheda asset**, **Patch e protezione**, **Log backup**.
- **Indice di postura (0-100)**: è lo stesso numero della mappa **Postura dei PC** in Panoramica. In Panoramica, sopra «Cosa abbassa il punteggio», la linea dell'**andamento** (una fotografia per notte, con minimo, massimo e differenza sugli ultimi 7 giorni). In testata c'è anche **Apri un ticket per questo PC**. Si parte da 100 e si toglie: ultimo backup fallito −25, non recente o assente −10; alert aperti −20 per i critici e −5 per gli altri (al massimo −30); CVE gravi (KEV o CVSS ≥ 9) −5 ciascuna (al massimo −25), altre CVE −1 ciascuna (al massimo −10); senza agente WatchGuard −15, protezione non attiva −20, agente che non si collega da più di 7 giorni −5; ogni problema Intune −10; Windows fuori supporto −20, in scadenza −5; patch mancanti −3 per le critiche più −1 ogni 5 altre (al massimo −15). Verde da 80, giallo da 50, rosso sotto. È una sintesi dei fatti in pagina: non cambia altri numeri del SOC.
- **Riquadri**: Backup (con le ultime 14 esecuzioni), Alert aperti, CVE (le **CVE uniche**: una CVE vista sia dall'inventario sia da Defender conta una volta, stesso numero del pannello laterale e dell'elenco Dispositivi), Patch mancanti, Protezione EDR, Conformità Intune. Un clic apre la sezione giusta.
- **Panoramica**: il **flusso dei dati** (a sinistra le fonti Intune, WatchGuard, Defender, Backup, DHCP/DNS; al centro il PC; a destra alert, vulnerabilità, patch, software, minacce), **Cosa abbassa il punteggio** (ogni riga apre la sua sezione), la tabella delle fonti con l'ultimo contatto e l'esito del controllo AI.
- **Caratteristiche**: produttore, modello, seriale, RAM, disco (barra gialla dall'80% usato, rossa dal 90%), sistema, versione, fine supporto, agente WatchGuard, utente e account, data di registrazione e ultima sincronizzazione Intune, indirizzi di rete dal DHCP/DNS.
- **Protezione**: stato WatchGuard (protezione, motore e firme, riavvio, isolamento, ultima connessione, agente), Intune (criteri, BitLocker, sincronizzazione, problemi aperti) e rilevamenti endpoint.
- **Vulnerabilità e patch**: anello per gravità (clic sulla legenda per filtrare: sfruttate KEV, critiche ≥ 9, alte 7-9, medie e basse; fino a 60 CVE), patch mancanti WatchGuard per criticità (le prime 25) e installazioni fallite degli ultimi 14 giorni.
- **Software**: in alto quattro riquadri che filtrano l'elenco (tutti i programmi con il numero di produttori, con vulnerabilità note, con CVE gravi, non visti da più di 7 giorni) e i conteggi per fonte (WatchGuard, Defender: un clic filtra). Sotto: ricerca (tasto **/** per andarci, **Esc** per svuotare), produttori a pulsante (clic di nuovo per togliere), **Togli i filtri**. I filtri si combinano. Ogni riga ha il produttore, la versione, le CVE che colpiscono quel programma (es. «2 CVE · 1 grave», un clic apre Vulnerabilità e patch; «✓ nessuna» se non ce ne sono), le fonti (WG, DEF) e quando è stato visto l'ultima volta (in giallo se più di 7 giorni fa). Clic sull'intestazione di Programma, Versione, CVE o Visto per ordinare.
  Sotto l'elenco: **Storico delle versioni** (ultimi 6 mesi, i programmi che hanno cambiato versione sul PC, con la data di ogni versione; «non più installato» se è stato tolto) e **Aggiornamenti installati (KB)** letti da WatchGuard, che non sono programmi e non contano nelle CVE.
- **Backup**: esito, ultimo riuscito, percentuale di riuscite, dati, striscia delle esecuzioni e ultime 15 righe.
- **Timeline**: gli ultimi 30 fatti da tutte le fonti (backup, alert, protezione, patch fallite, eventi), raggruppati per giorno (Oggi, Ieri, data) con icona e colore per gravità. Sopra c'è il grafico dell'attività degli ultimi 14 giorni: l'altezza è il numero di fatti, il colore il fatto più grave del giorno; un clic porta a quel giorno. I filtri per tipo mostrano quanti fatti ci sono e sono spenti se zero. Un evento che ha già il suo alert compare una volta sola, come alert.

- **Accessi e rete** (si chiama «Rete» per chi non può consultare il Registro accessi): **Chi ha usato questo PC** dal Registro accessi, ultimi 7 giorni, con i riquadri **Accessi**, **Con privilegi**, **Fuori orario**, **Non riusciti** (ogni numero apre l'elenco con le stesse righe) e le prime 10 righe per account (contati fino a 500), poi **Rete** (indirizzi IP e MAC dal DHCP/DNS di Windows, switch e porta, scadenza del lease) e **Ultima VPN dell'utente principale**. Il riquadro del registro si vede solo con l'azione «Consultare il registro accessi» e ogni apertura resta tra le consultazioni del registro.
- **Segnalazioni**: **Segnalazioni su questo PC**, con i riquadri **Alert** (ultimi 180 giorni), **Ticket** e **Incidenti** collegati al PC, i 10 più recenti per tipo (si contano fino a 200 per tipo).

La sezione aperta resta nell'indirizzo (es. `#software`): si può mandare il link già sulla sezione giusta.

## Software

Pagina **Dispositivi › Software**: tutti i programmi installati sui PC, una riga per programma. Le versioni e i nomi diversi dello stesso programma (es. «7-Zip 25.01 (x64)» e «7-Zip 26.05») sono una riga sola, come nel catalogo di Asset: stesse righe e stessi numeri. Le fonti sono WatchGuard (letto tre volte al giorno) e Microsoft Defender.

- **Riquadri in alto** (un clic filtra): programmi installati, con CVE (e quante in tutto), non autorizzati o da rimuovere, sotto la versione minima, comparsi di recente.
- **Ricerca**: scrivi una o più parole del nome o del produttore; trattini e spazi non contano («7zip» trova «7-Zip», «acro writer» trova «CutePDF Writer» di Acro Software). L'elenco si filtra mentre scrivi; con **Invio** la ricerca resta nell'indirizzo e si può mandare il link. Il tasto **/** porta alla ricerca.
- **Filtri**: Tutti, Con CVE, CVE non controllate (programma non collegato a un CPE), Nuovi, Da classificare, Non autorizzati, Da rimuovere, Versioni vecchie, A pagamento senza licenza. Il numero accanto è uguale alle righe.
- **Colonne**: programma e produttore, quanti PC lo hanno, quante versioni (e quante sotto la minima), CVE, decisione, licenza. Clic sull'intestazione di Programma, PC, Versioni o CVE per ordinare.
- **Clic su una riga**: si apre il pannello laterale con le versioni installate (quanti PC per versione) e i PC che hanno il programma, con versione, CVE di quella installazione, fonti (WG, DEF) e ultimo avvistamento. Il nome del PC apre la sua scheda sulla sezione Software. In fondo il link al catalogo di Asset per decisione, licenza e versione minima.

**Doppioni tra le fonti**: lo stesso programma visto da WatchGuard e da Defender con nomi diversi («onedrive» e «Microsoft OneDrive») diventa una riga sola. Ogni ora, senza nessuno: prima si uniscono le righe con stesso PC, stessa versione e nome equivalente; poi le coppie dal nome simile passano all'AI locale. Se l'AI è sicura almeno quanto la soglia (85% di base) e la versione coincide su almeno metà dei PC in comune, l'unione si fa da sola; altrimenti la coppia compare nel riquadro **Doppioni tra le fonti** in cima alla pagina, con le versioni delle due fonti, la confidenza e il motivo dell'AI: **Unisci** o **Sono diversi** (serve il permesso di configurazione del SOC). «Unite negli ultimi 30 giorni» elenca chi ha unito (una persona o «in automatico») con **Annulla**: al giro successivo delle due fonti le righe tornano separate. Ogni unione e annullamento resta nell'audit.

I programmi che WatchGuard elenca senza versione ora compaiono nell'inventario (prima venivano scartati), ma restano fuori dal confronto con le CVE: senza versione non c'è niente da confrontare. Gli aggiornamenti di sistema (KB) che WatchGuard elenca insieme ai programmi non sono programmi e non compaiono qui: le patch installate sono in **Dispositivi › Esposizione › Installate**.
