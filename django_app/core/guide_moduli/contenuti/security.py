GUIDA = {
    "slug": "security",
    "titolo": "Security Center (SOC)",
    "area": "IT e sicurezza informatica",
    "sintesi": "Allarmi di sicurezza informatica, vulnerabilità, backup e incidenti NIS2, letti dai report che arrivano per mail.",
    "parole": "soc sicurezza informatica alert allarme vulnerabilita cve backup antivirus incidente nis2 "
              "registro accessi log amministratori di sistema garante 27001 esxi syslog active directory "
              "persone utenti account microsoft 365 entra mfa licenze gruppi mail liste di distribuzione exchange "
              "uscita ex dipendente licenze sprecate inoltro esterno casella piena onedrive report mensile gruppi "
              "sigillo hmac ricevuta flussi conservazione consulta report auditor conformita trattamento gdpr "
              "da correggere tempi di correzione analisi del periodo salute dei dati",
    "url": "security:dashboard",
    "prefissi": ("/soc/",),
    "dettaglio": [
        ("Inizia da qui", "/soc/docs/00-start-here/"),
        ("Lavoro quotidiano", "/soc/docs/13-lavoro-quotidiano/"),
        ("Risoluzione problemi", "/soc/docs/09-troubleshooting/"),
        ("Registro accessi", "/soc/docs/18-registro-accessi/"),
        ("Conformità ISO 27001", "/soc/docs/19-conformita-iso27001/"),
        ("Persone: utenti e gruppi", "/soc/docs/20-persone/"),
    ],
    "uso": [
        {
            "id": "giorno",
            "titolo": "Il controllo di ogni mattina",
            "blocchi": [
                ("passi", [
                    "Apri il Security Center: la «Panoramica IT» dice in una riga se va tutto bene.",
                    "Guarda «Cosa fare oggi», in cima alla Panoramica: un problema per riga, dal più urgente (gli alert di un ticket sono una riga sola), con perché, cosa fare, su quali PC e quanti alert chiude.",
                    "Apri un allarme: «Spiega con l'AI» lo spiega in parole semplici, «Cosa sappiamo» mostra lo storico.",
                    "«Proponi la soluzione» dà causa probabile, passi e verifica, e prepara il modulo di chiusura con esito e motivo: chiudi tu, dopo aver controllato.",
                    "Fonti dei dati: apri la fonte; sotto un errore noto c'è «Cosa fare» (password LDAP cambiata, DHCP/DNS spostato, Veeam fermo, chiave NVD); "
                    "una lettura che riesce ma legge molto meno del solito passa a «Da guardare» e avvisa su Telegram; il riquadro «Account usati dal portale» "
                    "avvisa 15 giorni prima che scada la password dell'account di servizio.",
                    "Da dove cominciare ad aggiornare: Dispositivi › Esposizione › Da correggere › «Per aggiornamento» mette una riga per programma "
                    "(cosa fare, quali PC, quanti alert chiude) e dice quanti aggiornamenti chiudono l'80% degli alert CVE; dalla riga «Riverifica gli alert» e «Apri un caso».",
                    "Per correggere una CVE: Dispositivi › Esposizione › «Da correggere» (una riga per PC con patch e CVE) › scheda della CVE › «Apri il lavoro di correzione» crea un caso con un'attività per PC, che si spunta e si chiude da solo quando l'inventario vede la correzione.",
                    "In Segnalazioni › «Da gestire» (chip rapidi Aperte, Urgenti, In scadenza, Alert, Ticket, Incidenti, Senza responsabile) seleziona più righe con le caselle (un tipo alla volta: alert, ticket o incidenti) e usa la barra in basso: «Azioni ▾» apre il pannello a tendina con prendi in carico, chiudi, falso positivo, accetta il rischio e chiudi (motivo di almeno 10 caratteri), rimanda fino a un giorno, apri un ticket (per i ticket assegna o cambia stato) e «Applica anche a» gli alert uguali (stesso titolo su altri PC o utenti) o simili (stesso tipo di evento), con il numero di alert che aggiunge. Dall'anteprima di un alert il riquadro «Alert simili» dice quanti altri alert aperti hanno la stessa CVE, lo stesso software o lo stesso PC, e come sono già stati chiusi gli altri (esito, chi, quando, motivo): con «Chiudi insieme» li chiudi tutti con un motivo solo.",
                    "Un problema, una riga: l'alert che sta in un ticket aperto è dentro la riga del ticket («N alert dentro»), salvo che sia più "
                    "grave; con «Alert» in alto si vedono tutti. «Altri filtri»: fonte, programmi da aggiornare, solo rete e asset critici, date, "
                    "ticket assegnati a me. Coda alert, Ticket e Avvisi di rete aprono questa pagina.",
                    "Le CVE aprono un alert per programma da aggiornare, non uno per CVE e senza un ticket gemello: si aggiorna a ogni ricalcolo e si "
                    "chiude da solo quando nessun PC è più impattato. Il ticket lo apri tu, se serve assegnare il lavoro o raggruppare più alert.",
                    "Chiudendo un alert si chiude anche il suo ticket, se non contiene altri alert aperti né attività da fare.",
                    "Chiudendo un alert che non è un problema scegli «Non avvisarmi più per questi»: per cosa vale, per quanto, e quanti alert avrebbe "
                    "evitato in 30 giorni. Mai per malware e CVE sfruttate. In Impostazioni › Soppressioni e silenzi il portale propone le regole "
                    "ricavate dalle vostre chiusure.",
                    "Alert «segnali diversi sullo stesso PC, persona o indirizzo»: il portale incrocia WatchGuard, Firebox, Entra, Registro accessi, "
                    "VPN e Defender e mette i fatti in ordine di tempo in un alert solo.",
                    "Apri Segnalazioni › «Proposte AI»: gli alert aperti sono raggruppati per tipo e per PC, job o utente, e con «Chiudi i N alert» decidi una volta per tutto il gruppo, con il motivo. Ogni 15 minuti l'AI confronta gli alert aperti con i report arrivati dopo e con le vostre decisioni, "
                    "e propone come chiuderli. «Conferma e chiudi» o «Scarta» (scrivendo perché): ogni decisione le insegna, e i tipi di alert "
                    "con 5 conferme di fila li chiude da sola (mai critici, minacce o CVE sfruttate). Se ne chiude uno per sbaglio, «Riapri».",
                    "Decidi: prendi in carico, chiudi come risolto o scarta come falso allarme (scrivendo il perché).",
                ]),
                ("p", "La guida completa del Security Center ha un capitolo per ogni pagina: i collegamenti sono in cima."),
            ],
        },
        {
            "id": "iso_incidenti",
            "titolo": "Incidenti secondo ISO 27001: tempi, riesame, prove, ripristini",
            "blocchi": [
                ("ul", [
                    "Ogni alert va preso in carico entro un tempo per gravità (critica 1 ora, alta 4, media 24, bassa 72): oltre, l'alert mostra «oltre il tempo di presa in carico» e, se acceso, parte un avviso.",
                    "Incidente risolto o chiuso: compila «Lezioni apprese» (causa, cosa ha funzionato, cosa migliorare) e le azioni correttive con responsabile e scadenza. Finché manca, l'incidente dice «Riesame mancante» e dopo 7 giorni arriva un promemoria; nessuna chiusura viene bloccata.",
                    "Evidenze di un alert: «Verifica integrità» ricalcola l'impronta SHA-256 e dice se sono integre o alterate; «Esporta» scarica tutto con la catena di custodia.",
                    "Backup › Da controllare: anche i job fermi (girava ogni giorno e non gira da più del doppio del solito), con avviso «Job di backup fermo». "
                    "Backup › Server: ogni server (Windows Server dall'inventario, asset Server/VM) con il backup che lo copre; «Correggi» abbina il nome della VM o segna «non serve backup» con il motivo. "
                    "Panoramica › Cosa fare oggi: l'elenco completo, uno solo: backup, programmi da aggiornare (uno per riga dal piano), alert da decidere, letture ferme, password in scadenza, chiave NVD; ogni riga dice perché, cosa fare, dove e quanti alert chiude, e sparisce da sola quando è a posto. "
                    "Backup › Prove di ripristino: registra ogni prova di ripristino; una fallita apre un alert, una in ritardo oltre i 90 giorni manda un promemoria. "
                    "L'allegato (facoltativo, max 10 MB) può essere PDF, PNG/JPG, TXT/LOG/CSV, Word o Excel e il contenuto deve corrispondere all'estensione.",
                    "Backup: clic su un PC o su un job apre il pannello laterale con gli alert di backup aperti, «Prendo in carico» e «Chiudi» (esito e motivo); "
                    "seleziona più PC, job o righe del Log per aprire un ticket, prendere in carico o chiudere insieme i loro alert.",
                    "Dispositivi e Installazioni non riuscite: seleziona più PC e «Apri un ticket per questi PC» (un'attività per PC). "
                    "Soppressioni e Rischi accettati: seleziona e revoca insieme con un motivo unico. Accessi VPN: clic su una riga = pannello dell'utente; "
                    "«Tutti i suoi accessi» filtra sul nome esatto.",
                    "Dispositivi: «Collega gli asset proposti» collega all'asset proposto solo i PC selezionati (serve il permesso di configurazione). "
                    "Tempi delle patch › Patch ferme e Da correggere: seleziona e «Apri un ticket per questi PC».",
                    "Scheda CVE, tabella «Esito per host»: clic sulla riga = pannello del PC; seleziona più PC per aprire un ticket, «Accetta il rischio» "
                    "(stessi campi e permesso dell'accettazione singola) o «Conferma le proposte dell'AI».",
                    "Alert: nella barra della selezione «Rimanda fino al…» rimanda gli alert al giorno scelto. Proposte AI › Chiusi dall'AI: "
                    "«Riapri le selezionate» con il perché obbligatorio. Da gestire: alert, ticket e incidenti per urgenza, clic sulla riga = pannello.",
                    "Pannelli: nel ticket «Cambia stato» (per chiudere serve l'esito), nell'incidente «Assegna a me», nel PC «Apri un ticket per questo PC». "
                    "Storico › Falsi positivi ricorrenti: «Crea soppressione» apre il modulo già compilato, da rivedere prima di salvare.",
                    "Antivirus nel ciclo di vita dei PC: «non attivo» (protezione spenta, in errore, senza licenza) = alert alto; "
                    "«motore non aggiornato» = medio e solo dopo 72 ore; «PC acceso che non si collega» = medio e solo se Intune "
                    "lo ha visto nelle ultime 24 ore.",
                    "Riverifica: c'è ancora? (scheda, pannello laterale, Azioni in Segnalazioni) rifà il controllo con i dati di adesso: "
                    "se il problema non c'è più l'alert si chiude da solo, altrimenti dice da quale dato e di quando, con «Rileggi» per la fonte. "
                    "Blocchi USB di WatchGuard: si chiudono da soli dopo 24 ore senza nuovi blocchi; avvisi di rete: si rileggono dagli switch. "
                    "Malware, accessi e modifiche in Entra restano eventi da valutare.",
                    "Chiudere un alert: si sceglie perché con un clic (Corretto con cosa hai fatto, Si è sistemato da solo, Normale, "
                    "Rischio accettato con il perché, Falso allarme, Doppione, PC spento o fuori rete); senza motivo non si chiude, anche in blocco.",
                    "Registro accessi nel SOC: criteri di audit = un alert per macchina e giorno (alto su DC/server, medio sui PC, "
                    "che si chiude da solo dopo 24 ore senza altri cambi; «instabile» con 3 giorni su 7); servizio installato = alert "
                    "solo su DC/server e se mai visto nel parco in 30 giorni; criteri del dominio = un alert unico con servizi, gruppi "
                    "e account dello stesso DC entro un'ora; raccolta interrotta = si chiude quando riprende.",
                    "Alert «accessi non riusciti»: nella scheda «Da dove arrivano i tentativi» (provenienza, motivo, sistema; serve "
                    "«Consultare il registro accessi») e «Vedi i tentativi», che apre Archivi su quell'account e quei 15 minuti. Più "
                    "eventi dalla stessa provenienza entro 10 secondi contano come un tentativo.",
                    "Soppressione appresa: dopo 3 disattivazioni della stessa impronta l'alert non nasce più. Valgono anche per ciclo di vita dei PC "
                    "(controllo e PC), Registro accessi (motivo, macchina, account), accessi e attività Entra, CVE oltre il termine e software nuovo. "
                    "Mai per le categorie del Registro accessi non silenziabili; le sole chiavette bloccate da WatchGuard non contano come minaccia.",
                    "«Scarica CSV» accanto ai filtri di Segnalazioni, Registro incidenti, Eventi, Accessi VPN, Dispositivi, Backup › Log "
                    "completo e Vulnerabilità (sul registro in Prove di ripristino): tutte le righe dei filtri scelti, anche oltre la pagina o il "
                    "taglio a video, colonne in italiano, celle protette dalle formule di Excel; ogni scarico resta nell'audit.",
                    "Soppressioni: 14 giorni prima della scadenza di una soppressione nasce un alert «Soppressione … in scadenza», uno per "
                    "regola e scadenza. I giorni (Impostazioni › «Soppressioni in scadenza») valgono anche per il filtro «In scadenza» della pagina.",
                ]),
                ("p", "Ruoli e contatti per gli incidenti (responsabile, sostituto, CSIRT/ACN, fornitore) si scrivono in Impostazioni › Gestione degli incidenti e compaiono nella scheda e nel PDF dell'incidente."),
            ],
        },
        {
            "id": "dispositivi",
            "titolo": "Un PC o server: fonti, backup, CVE e asset in una riga",
            "blocchi": [
                ("p", "«Dispositivi › Elenco» è l'elenco unico dei PC e dei server (prima erano due pagine, «PC e fonti» e «Asset»). "
                      "Ogni riga dice quali fonti vedono il dispositivo (Intune, WatchGuard, Defender), l'esito dell'ultimo backup, "
                      "quante CVE uniche lo colpiscono (inventario più Defender, ogni CVE una volta; e quante gravi) e a quale asset del registro è collegato. "
                      "Lo stesso numero di CVE compare nella scheda e nel pannello del PC; «Backup ko» guarda gli ultimi 90 giorni come il numero sul menu."),
                ("passi", [
                    "Usa i filtri «Backup ko», «Con CVE» e «Senza asset» per trovare cosa sistemare: il numero accanto è uguale alle righe.",
                    "«Nuovi (14 giorni)» mostra le macchine appena comparse: entrano anche i computer del dominio (colonna AD) e quelli che WatchGuard trova in rete «senza agente», quindi una VM appena installata si vede subito; dopo 24 ore senza WatchGuard, Defender né Intune il SOC riceve «Macchina nuova senza protezione».",
                    "Un PC rinominato resta una riga sola col nome nuovo e «era: nome vecchio»: Intune, WatchGuard e AD lo riconoscono dal loro codice, e asset collegato e dispositivo SOC prendono il nome nuovo da soli.",
                    "Rinomina che le fonti non hanno visto (nome già sovrascritto): con lo stesso seriale vale da sola; con solo un MAC in comune compare «N rinomine da verificare» e nella scheda del PC «Era …?» con «Conferma rinomina» / «È un altro PC». La scheda mostra anche i «Nomi precedenti».",
                    "La colonna «Sistema» dice la release di Windows (verde supportata, rosso fuori supporto, giallo in scadenza); la striscia gialla sotto i filtri «N PC con Windows da aggiornare» ha il pulsante «Apri il piano» e, a caso aperto, la barra «N su M PC aggiornati».",
                    "Se nella colonna «Asset del registro» c'è «Proposto», controlla e premi «Conferma» (serve il permesso di configurazione del SOC).",
                    "I doppioni tra WatchGuard e Defender si uniscono da soli ogni ora (l'AI locale decide le coppie incerte); quelle che restano incerte si decidono in «Dispositivi › Software» › Doppioni tra le fonti, dove si può anche annullare un'unione.",
                    "«Dispositivi › Software»: ogni programma installato sui PC con ricerca (senza badare a spazi e trattini), filtri Con CVE / Non autorizzati / Versioni vecchie / Nuovi e, con un clic sulla riga, i PC che lo hanno con versione e CVE.",
                    "In «Situazione › Panoramica» il riquadro «Postura dei PC» mostra l'indice di ogni PC (stesso numero della scheda), dal peggiore, con filtri A rischio / Da migliorare / Postura buona: un clic apre la scheda.",
                    "Il nome del dispositivo apre la sua scheda: in testa identità (seriale, IP, MAC), «Indice di postura» da 0 a 100 e sei riquadri "
                    "(Backup, Alert aperti, CVE, Patch mancanti, Protezione EDR, Conformità Intune); ogni riquadro apre la sua sezione. "
                    "Le sezioni sono Panoramica (flusso fonti → PC → esiti e «Cosa abbassa il punteggio»), Caratteristiche, Protezione, "
                    "Vulnerabilità e patch, Software, Backup, Timeline, «Accessi e rete» (Chi ha usato questo PC dal Registro accessi negli ultimi 7 giorni, solo con «Consultare il registro accessi»; rete DHCP/DNS e switch; ultima VPN dell'utente principale) e «Segnalazioni» (alert degli ultimi 180 giorni, ticket e incidenti collegati al PC, i 10 più recenti per tipo): tutto è cliccabile e filtrabile.",
                    "Sotto il nome c'è l'indirizzo IP letto dal DHCP/DNS e, se noto, lo switch e la porta: un clic apre «Rete e VPN › Indirizzi IP».",
                    "PC sostituito con lo stesso nome e IP: la striscia «N PC sembrano sostituiti con lo stesso nome» e, nella scheda, il riquadro "
                    "«Sembra un PC sostituito» con seriale prima e dopo e le prove (Intune: seriale diverso o seriale dell'asset con un altro nome; "
                    "WatchGuard e DHCP: MAC diversi, servono due indizi; Intune fermi da oltre 30 giorni non contano). «Sì, è stato sostituito…» sceglie "
                    "data, asset del PC nuovo (già nel registro col nuovo seriale, nuovo copiato dal vecchio, nessuno) e il suo nome, l'assegnatario "
                    "secondo Intune e cosa fare del vecchio («Rinominalo [nome]» libero, dismesso, com'è), poi ricollega scheda SOC, WatchGuard, Intune, IP, "
                    "programmi e CVE e archivia lo storico del vecchio; chiude le proposte sullo stesso cambio e, in uno scambio di nomi, conferma anche "
                    "quella al contrario. «No, è lo stesso PC» non la ripropone.",
                    "Com'è avvenuta: PC nuovo installato da zero, disco del PC vecchio montato nel PC nuovo (programmi e CVE seguono il disco con le "
                    "loro date) o PC usato prima da un'altra persona (data della "
                    "reinizializzazione, IDOR CN 02 §4.3). «Dismettilo» apre la dismissione del vecchio; il riquadro mostra la dotazione minima del PC "
                    "nuovo (cifrato, chiave BitLocker in Entra, WatchGuard EPDR, conforme in Intune, Windows supportato, nome standard, asset con "
                    "seriale e assegnatario). La scelta proposta viene da dati certi quando ci sono: lo stesso dispositivo Intune che cambia seriale, "
                    "o l'ID del dispositivo in Entra (cambia solo reinstallando Windows) uguale a quello del PC vecchio o di un altro asset; "
                    "altrimenti è una stima (Intune registrato più di 14 giorni prima della macchina nuova).",
                    "Dispositivi › Ciclo di vita: in cima il Riesame trimestrale, PC con qualcosa da fare, PC in regola e Restituzioni da fare; "
                    "sotto una riga per PC con un pallino per Consegna, Dotazione, Intune, Visto, Garanzia e Uscita e il «Prossimo passo» "
                    "(filtri Da fare, Tutti, In uscita, Fine vita). Il clic sulla riga apre a destra la checklist del PC, aggiornata dai dati, "
                    "con «Vai alla sezione» e le azioni Scheda PC · Sostituisci, Restituzione, Smarrito o rubato, Dismetti. Le sezioni di "
                    "prima, con le azioni di gruppo, il riesame e il registro, sono in fondo in «Tutte le sezioni».",
                    "Dispositivi › Ciclo di vita (ISO 27001): riesame dell'inventario ogni 92 giorni con esito scritto, impronta SHA-256 e "
                    "verbale PDF; restituzioni da fare (ex dipendenti con un PC assegnato o un dispositivo Intune attivo) con «Registra la "
                    "riconsegna» e verbale da firmare; smarriti o rubati (anche dal pulsante «Smarrito o rubato» della scheda PC) con incidente "
                    "del SOC, cifratura e chiave BitLocker fotografate e checklist di contenimento; nelle dismissioni il fornitore con contratto "
                    "valido, «Ho verificato» di una seconda persona per cancellazione e smaltimento e il formulario RAEE cercato in RENTRI; nella "
                    "dotazione minima LAPS e Windows aggiornato; telefoni e tablet di Intune con cifratura, conformità e asset.",
                    "Dispositivi › Ciclo di vita, secondo giro ISO 27001: «Consegne» con il verbale di consegna e la presa visione del regolamento "
                    "sull'uso degli strumenti informatici (titolo nelle impostazioni del SOC); «Non conformi in Intune» con la data da cui lo sono "
                    "(alert dopo 7 giorni); nella dotazione minima «Dati dell'utente su OneDrive» (file presenti e attività negli ultimi 14 giorni) "
                    "e «Nessun amministratore locale fuori elenco» (eventi 4732/4733 dei PC letti dal Registro accessi, ammessi nelle impostazioni); "
                    "riquadro «Chiavette e dischi esterni» con il criterio scelto, le chiavette cifrate in Entra, i blocchi di Endpoint Security e "
                    "il solo numero dei PC che hanno visto una chiavetta; «Conservazione»: le registrazioni chiuse si eliminano dopo 12 mesi con i "
                    "file allegati (restano le pratiche aperte, l'ultimo riesame e i pacchetti ISO). Controlli ISO 5.10, 7.10 e 8.2.",
                    "Dispositivi › Ciclo di vita, terzo giro ISO 27001: «Verbali da firmare» dentro Consegne (carica la scansione firmata, PDF o "
                    "foto, con l'impronta SHA-256; non si sostituisce); «PC assegnati fermi» da oltre 30 giorni per Intune, WatchGuard, Entra e "
                    "AD; «Fine vita e garanzia» (vita utile 5 anni dall'acquisto, garanzia scaduta, quanti per anno); nella dotazione minima "
                    "l'antivirus attivo e collegato negli ultimi 7 giorni e «Impostazioni di sicurezza di Intune applicate» (permesso Graph "
                    "facoltativo DeviceManagementConfiguration.Read.All). Controllo ISO 8.9; il 5.10 chiede anche il verbale firmato.",
                    "Dispositivi › Ciclo di vita: dismissioni aperte con la checklist (Intune, Entra, account computer AD ed EPDR si spuntano da soli; "
                    "cancellazione dei dati, riuso e smaltimento RAEE con formulario si registrano; «Allega» aggiunge certificato di cancellazione, "
                    "formulario RAEE, verbale o foto con l'impronta SHA-256, anche a dismissione chiusa), PC riassegnati da reinizializzare, PC senza "
                    "dotazione minima, «Assegna come in Intune» in blocco, persone con più PC, Intune fermi, dispositivi senza asset, PC in uso che "
                    "nessuna fonte vede (o fuori rete per scelta), account computer AD e dispositivi Entra inattivi, date di acquisto e garanzia da completare con dati "
                    "certi; Registro sostituzioni e dismissioni in Excel o PDF.",
                ]),
            ],
        },
        {
            "id": "rete-ip",
            "titolo": "Rete e VPN › Indirizzi IP: dispositivi non censiti e senza antivirus",
            "blocchi": [
                ("p", "Dispositivi › Rete e VPN › «Indirizzi IP» è la stessa vista di Asset › Indirizzi IP: ogni indirizzo del DHCP e del DNS di Windows "
                      "Server con switch e porta, fonti che lo vedono (DHCP, DNS, Switch, WatchGuard, Intune) e asset del registro."),
                ("passi", [
                    "Riquadro «Non censiti»: nessun asset ha quel MAC, IP o nome. «Crea asset» lo censisce con i dati già compilati.",
                    "Riquadro «Senza antivirus»: WatchGuard lo vede senza agente, o è un PC del registro assente da WatchGuard e Defender.",
                    "Riquadro «Da collegare»: premi «Conferma …» sotto il nome del dispositivo per collegare l'indirizzo all'asset proposto (serve il permesso di modificare l'asset).",
                ]),
                ("p", "Un MAC mai visto prima, senza asset né proposta, apre l'evento «Dispositivo sconosciuto nuovo in rete» "
                      "(esclusi i MAC privati dei telefoni, al massimo 10 per lettura, uno per MAC). L'alert si accende o spegne in "
                      "Impostazioni › Avvisi e automatismi. I server DHCP e DNS si configurano in Asset › Indirizzi IP."),
                ("p", "Colonna «Che cos'è»: tipo probabile dalla categoria dell'asset, da Intune/WatchGuard, dal produttore del MAC "
                      "(elenco IEEE tenuto nel portale, senza internet) o dal MAC privato. Filtro per tipo, riquadro «Tipo da riconoscere», "
                      "«Correggi» per cambiarlo a mano su quel MAC."),
            ],
        },
        {
            "id": "rete-adesso",
            "titolo": "Rete e VPN › In rete adesso, Avvisi, Macchine e IoT, VLAN, Spostamenti",
            "blocchi": [
                ("p", "Tre viste dalla tabella MAC degli switch, letta ogni 15 minuti dalle 6 alle 20 (lunedì-sabato), solo sulle porte "
                      "d'accesso (al massimo 3 MAC). Il portale vede e segnala, non blocca: per isolare un dispositivo serve un NAC (802.1X/RADIUS)."),
                ("passi", [
                    "«In rete adesso»: collegati ora, nuovi oggi, sconosciuti (nessun asset né nome), cambi di porta, stesso MAC su due porte, "
                    "spariti (solo dispositivi sempre accesi non visti da più di 2 ore: i PC non contano). Sotto «Cosa è cambiato oggi» e gli switch.",
                    "«Tabelle | Vista tecnica» in alto a destra (scelta salvata per persona): armadio di rete con le porte degli switch "
                    "(LED azzurro noto, rosso sconosciuto, arancione MAC doppio, giallo VLAN sbagliata, viola verso altri switch; barretta = VLAN; "
                    "clic = asset o Indirizzi IP), flusso SCAN/NEW/MOVE/DUP/LOST/VLAN e mappa VLAN a quadratini. Stessi dati delle tabelle. "
                    "La scelta vale anche per Macchine e IoT (schede per macchina con LED di stato) e VLAN (tabella Tipi per VLAN: bordo verde "
                    "= VLAN prevista, rosso = fuori posto; un riquadro per VLAN con composizione e fuori posto).",
                    "Avvisi sugli asset a ogni lettura: asset critico spostato, dismesso di nuovo in rete, VLAN o porta diversa da "
                    "quella dichiarata, sempre acceso sparito in orario (visto oggi, assente da più di 2 ore). Interruttori in "
                    "Impostazioni SOC; «Avvisa anche il capo reparto» e «Avvisi di rete in pausa fino a» in Apparati di rete.",
                    "«Esporta ▾»: PDF o Excel della pagina, «Come vedi ora» (con ricerca e numero cliccato) o «Tutto», generato al momento "
                    "dall'ultima lettura (Excel su più fogli con grafici); invio pianificato da Centro report › Rete e VPN. "
                    "PDF ed Excel della scheda asset mostrano switch, porta, VLAN e presenza 7 giorni. "
                    "Il report di In rete adesso ha anche i fogli «30 giorni» e «12 mesi» (collegati massimi e medi, sconosciuti, "
                    "dispositivi diversi, spostamenti): il riassunto giornaliero è tenuto 13 mesi, il filtro della pagina non si applica.",
                    "Accessi VPN: «PDF» ed «Excel» accanto a «Scarica CSV» scaricano il report con i filtri e il periodo scelti (anche il giorno "
                    "cliccato): numeri, accessi per giorno, segnali, utenti, IP di origine, accessi per ora e l'elenco (Excel 5000 più recenti, "
                    "PDF 1000; per tutti usa CSV). Indirizzi IP: «PDF» accanto a «Excel», con gli ambiti DHCP.",
                    "Vista Tabelle con info grafiche: andamento 24 ore dei collegati, barre per tipo (colori fissi: PC blu, macchina arancione, "
                    "telecamera verde acqua…), riquadri con icona, stato delle macchine, porte occupate per switch. "
                    "In tutte e tre: Cerca (tasto /) per nome, MAC, IP, produttore o porta; clic su un numero per evidenziare solo quelli; "
                    "clic su porta, scheda, quadratino o riga per la scheda laterale con storico 7 giorni (ora per ora, 6-21), fonte del nome "
                    "e Correggi «Che cos'è». La pagina si aggiorna da sola a ogni lettura degli switch; «Dati parziali» se uno switch non risponde.",
                    "«Macchine e IoT»: macchine di produzione, CMM, telecamere e lettori badge visti negli ultimi 30 giorni o dichiarati negli asset, "
                    "con stato (in rete, non vista, VLAN sbagliata, stesso MAC su due porte) e asset; «Crea asset» sui non censiti.",
                    "«VLAN»: cosa c'è in ogni VLAN e chi è fuori posto. In «Dove deve stare ogni tipo» chi configura il SOC scrive accanto "
                    "a ogni tipo il numero della VLAN in cui deve stare (casella «n. VLAN», più numeri separati da virgola; vuoto = nessun "
                    "controllo) e i nomi delle VLAN (24 = TVCC). Sopra ci sono le VLAN viste adesso sugli switch; dopo «Salva» il portale "
                    "avvisa se una VLAN scritta non ha nessun dispositivo nell'ultima lettura (numero sbagliato o switch non letto). "
                    "«Proposte dalla rete di adesso»: regole proposte dove almeno il 60% di un tipo è già in una VLAN e nomi letti dagli "
                    "switch; si spuntano e «Applica le spuntate» le salva.",
                    "«Spostamenti»: registro leggibile dei cambi di porta confermati da due letture (tenuto 2 anni): quando, chi, da dove a "
                    "dove, VLAN (in rosso se cambiata). Numeri in alto cliccabili (cambi di porta, ricomparsi altrove, con cambio di VLAN), "
                    "periodo da 7 giorni a 2 anni, Cerca, «Solo questo» per un MAC, Excel e PDF (anche dal Centro report).",
                ]),
                ("p", "Due eventi SOC, uno per situazione e al massimo 10 per lettura: «Stesso MAC su due porte degli switch» e "
                      "«Dispositivo nella VLAN sbagliata» (solo con le VLAN previste scritte). Interruttori in Impostazioni › Avvisi e automatismi."),
            ],
        },
        {
            "id": "cve-pannello",
            "titolo": "Le CVE di un programma o di un PC in un pannello",
            "blocchi": [
                ("p", "Nel Catalogo software e nella scheda di un PC (modulo Asset) il numero di CVE è un bottone: apre un pannello a destra "
                      "con le CVE dalla più pericolosa, quanti PC colpiscono e da quale versione sono corrette. Un clic su una CVE mostra "
                      "«Cosa fare» e i PC colpiti, senza lasciare la pagina. I numeri sono gli stessi del catalogo e contano solo i software "
                      "ancora presenti sui PC."),
                ("p", "Dopo un aggiornamento non si chiude niente a mano: al primo inventario con la versione nuova la CVE esce dal PC "
                      "e compare in «Risolte negli ultimi 90 giorni» con versione prima → dopo. «Programma aggiornato» e «disinstallato» "
                      "sono correzioni; «PC non più nell'inventario» e «Rivalutata» no."),
                ("p", "Ogni CVE ha una priorità: «Subito» se sfruttata (CISA KEV) o con probabilità di attacco alta (EPSS 10% o più), "
                      "«Presto» se CVSS 9 o più (o CVSS 7 con EPSS almeno 1%), altrimenti «Normale». Le CVE sono in quest'ordine."),
                ("p", "Dispositivi › «Patch e protezione»: cinque riquadri (patch mancanti, PC da aggiornare, protezione da sistemare, "
                      "in rete senza agente, installazioni fallite) e ognuno apre la sua tabella, con filtri, selezione multipla "
                      "(«Apri un ticket per questi PC») ed «Esporta CSV». Il clic su una patch apre il pannello laterale con CVE, PC, "
                      "«Spiega con l'AI» e il ticket. Le patch si installano dalla console WatchGuard; il pannello CVE dice su quali PC "
                      "la patch è pronta."),
                ("p", "La ricerca della tabella trova anche KB, CVE e PC che non sono colonne. Una patch Microsoft già compresa in un "
                      "aggiornamento più recente che manca sullo stesso PC dice «Compresa in KB…» e va in fondo; quella più recente "
                      "dice «Comprende anche» e quante CVE in più chiude. Si riconosce dal build di Windows nel nome e, con "
                      "l'interruttore «Cerca le patch comprese in una più recente (Microsoft)», dal Security Update Guide di Microsoft."),
                ("p", "Aprendo una patch e nel pannello di una CVE, «Spiega con l'AI» dice cosa corregge, quanto è urgente e come "
                      "procedere. Con «Cerca anche sul web» (Impostazioni › «Ricerca sul web per l'AI», spenta di serie) l'AI legge anche "
                      "l'articolo Microsoft della KB con i problemi noti e gli avvisi del produttore della CVE; escono solo codici pubblici "
                      "(CVE, KB, codici d'errore), mai nomi di PC o utenti, e le fonti lette compaiono sotto la risposta."),
                ("p", "Dispositivi › «Patch installate»: lo storico delle patch chiuse, con PC, CVE corrette e motivo "
                      "(«Installata» se lo dice un task WatchGuard, «Non più segnalata da WatchGuard», «PC non più in WatchGuard»). "
                      "Filtri per periodo, motivo e testo; «Scarica CSV» esporta tutte le righe del filtro."),
                ("p", "Con «Leggi i rilevamenti per PC» acceso (Impostazioni › «WatchGuard Endpoint Security (API)», spento di serie) "
                      "ogni 30 minuti arrivano dall'API i rilevamenti delle ultime 24 ore: un alert per PC (malware, exploit e "
                      "indicatori di attacco alti, phishing, URL malevoli, intrusioni e attacchi di rete medi, PUP bassi; connessioni e "
                      "dispositivi bloccati solo conteggi) e la mail «Threats detected» non fa più doppioni. Nella scheda PC › "
                      "Protezione: «Rilevamenti degli ultimi 30 giorni», «Cifratura (WatchGuard)», «Rischio WatchGuard» e «Seriale "
                      "BIOS». In Patch e protezione la riga «Licenze …» con usate, libere e scadenza; alert a 60 e 30 giorni."),
                ("p", "Alert accorpati e ticket automatici (Impostazioni › «WatchGuard: alert accorpati e ticket automatici», accesi di "
                      "serie). «Un solo alert per minaccia e PC»: quello che Endpoint Security, ThreatSync e Firebox dicono dello stesso PC "
                      "entro 24 ore sta in un alert solo, con una riga per PC e minaccia nella scheda; la stessa minaccia sullo "
                      "stesso PC si accorpa per 30 giorni. «Stessa minaccia su più PC»: malware, exploit, intrusioni o indicatori di "
                      "attacco uguali su almeno 3 PC in 10 minuti aprono un alert critico con i PC e l'account usato, e un messaggio "
                      "Telegram senza nomi. «Solo conteggio per ciò che il Firebox ha già bloccato»: gli incidenti bassi visti solo dal "
                      "Firebox restano in Segnalazioni › ThreatSync senza alert. «Ticket per l'agente vecchio o fermo»: dopo 7 giorni un "
                      "ticket per PC, che si chiude da solo; con più di un PC su cinque fermo (ferie, chiusura) non se ne aprono e i "
                      "giorni ripartono. Il SOC non fa azioni su WatchGuard."),
                ("p", "ThreatSync e Firebox (Impostazioni › «WatchGuard ThreatSync e report del Firebox (API)», spenti di serie, "
                      "sola lettura): «Leggi gli incidenti ThreatSync» apre un alert per incidente e lo chiude quando l'incidente è "
                      "chiuso su WatchGuard (pagina Segnalazioni › ThreatSync); «Leggi i report del Firebox» porta ogni mattina le "
                      "classifiche del giorno prima in Dispositivi › Rete e VPN › «Report del Firebox» e apre un alert per i PC che "
                      "hanno contattato botnet o malware."),
                ("p", "Dispositivi › «Installazioni da console»: lo storico dei task di installazione patch lanciati dalla console "
                      "WatchGuard, con PC, riuscite, errori e in attesa; aprendo un task, l'esito per PC. Si legge ogni ora dalle 07:40 "
                      "alle 19:40 (lun-ven) con l'interruttore «Patch»; i task restano nel SOC anche se cancellati dalla console. "
                      "Quando un task finisce si rileggono subito patch e software: le CVE si ricalcolano e gli alert si chiudono "
                      "con le solite prove. Aprendo il task, per ogni PC le CVE della patch: Corretta, Ancora vulnerabile, Da "
                      "verificare, Non nel calcolo del SOC. In alto il riquadro «Errori di installazione · ultimi 30 giorni», "
                      "«Per PC» o «Per patch» (errore di download, di installazione, di disinstallazione, di download manuale; conta "
                      "l'ultimo esito di ogni PC e patch per task) con «Ancora mancante»; la colonna «Programmato il» è la data di "
                      "pubblicazione del task in WatchGuard."),
                ("p", "Dispositivi › «Tempi delle patch»: ogni patch mancante ha un termine da «pubblicata il» secondo la classe "
                      "(corregge una CVE sfruttata 7 giorni, critica 14, importante 30, moderata e altre 90; si cambiano in Impostazioni › "
                      "«Patch: tempi di installazione»). La pagina mostra il tempo medio di installazione e quante entro il termine per "
                      "classe, l'andamento settimanale di installate e mancanti, e le patch ferme (oltre il termine o con l'installazione "
                      "fallita) con CSV. Con l'interruttore acceso (spento di default) ogni patch oltre il termine apre un alert che si chiude "
                      "da solo. Gli stessi numeri sono nel report periodico, nel controllo ISO 8.8 e nel riquadro «Patch» della scheda asset. "
                      "Una «pubblicata il» prima del 1990 (WatchGuard manda 1601-01-01 quando non la sa) è sconosciuta: la patch non ha "
                      "termine e non conta oltre il termine."),
                ("p", "Dispositivi › «Librerie del portale»: le vulnerabilità note nelle librerie Python del portale, confrontate ogni "
                      "mattina alle 06:50 con il database pubblico OSV (lo stesso di pip-audit). Per ogni libreria: versione installata, "
                      "gravità, vulnerabilità e «Aggiornare almeno a». Si chiudono da sole dopo l'aggiornamento nell'ambiente del portale "
                      "(pip install -r requirements.txt e riavvio); un alert per libreria, acceso di default. Se OSV non risponde la "
                      "lettura va in errore, mai «nessuna vulnerabilità»."),
            ],
        },
        {
            "id": "cve-chiusura",
            "titolo": "Quando l'aggiornamento ha corretto la CVE: l'alert si chiude con le prove",
            "blocchi": [
                ("p", "L'alert «PC con versione vulnerabile» di una CVE critica o sfruttata segue i PC a ogni ricalcolo: il titolo dice "
                      "«Prodotto: 3 PC su 5 ancora da aggiornare» e ogni PC che esce lascia una voce nella timeline (aggiornato da 1.2 a 1.4 "
                      "il tal giorno, con le prove). Il riquadro «Chiusura con prove» nella scheda dell'alert mostra lo stato di ogni PC."),
                ("p", "Si chiude da solo (regola «CVE critica corretta con prove», accesa) quando nessun PC è più impattato né da verificare "
                      "e ogni PC che era esposto ha due prove concordi tra: inventario recente con la versione corretta o il programma "
                      "rimosso; patch WatchGuard non più mancante o installata; Defender che non la segnala più. Con una prova sola il PC "
                      "è «in attesa di conferma» e l'alert resta aperto; un PC non più visto è «non verificabile» finché chi ha il permesso "
                      "di configurazione non lo esclude dalla verifica, con motivo scritto in timeline. Il ticket si chiude con l'alert."),
                ("p", "Se la versione vulnerabile ricompare entro 90 giorni, lo stesso alert si riapre come «Recidiva», con la sua storia. "
                      "La pagina Vulnerabilità mostra i numeri degli ultimi 90 giorni: PC corretti, giorni medi dall'esposizione alla "
                      "correzione, chiusure da sole e a mano, recidive."),
            ],
        },
        {
            "id": "windows-per-build",
            "titolo": "Windows: release riconosciuta dalla build",
            "blocchi": [
                ("p", "Le CVE di Windows sono descritte per release (Windows 10 21H2, Windows 11 24H2, Server 2022…). Con «Riconosci "
                      "la release di Windows dalla build» acceso (Impostazioni › Avvisi e automatismi › Impatto CVE sugli asset) ogni PC "
                      "Windows è confrontato solo con i criteri della sua release, letta dalla build (10.0.26200 = Windows 11 25H2; client "
                      "e server separati dal nome): impatta o non impatta come gli altri programmi; se la CVE non elenca la sua release, "
                      "non impatta; nel dubbio resta da verificare, con il motivo."),
                ("p", "Senza, ogni CVE di Windows lascia tutti i PC Windows «da verificare» e i PC con il nome lungo di WatchGuard non "
                      "vengono confrontati. Prima di accenderla: manage.py cve_windows_anteprima (non scrive niente) dice quanti esiti "
                      "cambiano e quante CVE apriranno un alert al primo ricalcolo."),
                ("p", ".NET Framework: l'inventario riporta la versione del componente (2.0.0.0, 4.0.0.0…), che non cambia con gli "
                      "aggiornamenti di Windows Update. Con «.NET Framework: decide Defender, non la versione» acceso (di serie) le CVE "
                      "di .NET non si abbinano per versione: un PC impatta solo se Defender vede la CVE su quel PC. Prima quasi tutti i "
                      "PC risultavano vulnerabili a CVE del 2012-2013 corrette da anni."),
            ],
        },
        {
            "id": "correzioni-cve",
            "titolo": "Correzioni CVE: cosa si è chiuso con gli aggiornamenti",
            "blocchi": [
                ("p", "Dispositivi › «Correzioni CVE» (o il pulsante in cima all'elenco delle Vulnerabilità) elenca ogni PC uscito da una "
                      "CVE: programma, versione prima → dopo, «Programma aggiornato» o «Programma disinstallato», da quando era esposto, "
                      "in quanti giorni e se nel termine. In cima: PC corretti, CVE chiuse su tutti i PC, CVE ancora aperte su altri PC, "
                      "giorni medi e percentuale nel termine."),
                ("p", "Conta l'ultima uscita di ogni PC; un PC di nuovo esposto alla stessa CVE non è corretto. Stato di oggi per CVE: "
                      "«Chiusa con gli aggiornamenti» (nessun PC esposto e ogni uscita è un aggiornamento o una disinstallazione), "
                      "«Nessun PC esposto» (qualche PC è uscito senza correzione verificata: da guardare), «Ancora aperta». Vista «PC per "
                      "PC», filtri per periodo, motivo e testo; «Scarica CSV» esporta tutte le righe e resta nell'audit."),
                ("p", "L'elenco delle Vulnerabilità ora mostra anche gravità, programmi coinvolti, «esposta dal», termine (PC oltre o in "
                      "scadenza, rischi accettati) e PC corretti negli ultimi 90 giorni, con filtri; clic sulla riga apre il pannello della CVE."),
            ],
        },
        {
            "id": "tempi-di-correzione",
            "titolo": "Tempi di correzione e accettazione del rischio (ISO 27001 8.8)",
            "blocchi": [
                ("p", "Ogni PC esposto a una CVE ha un termine di correzione che parte da «esposto dal»: sfruttata (CISA KEV) la data "
                      "chiesta da CISA o 14 giorni, critica 15, alta 30, media 90, bassa 180 (si cambiano in Impostazioni › «Vulnerabilità: "
                      "tempi di correzione»). Lo vedi nella scheda CVE (colonna «Termine»), nel pannello della CVE e nella pagina «Tempi di "
                      "correzione», con la percentuale di PC corretti nel termine per classe."),
                ("p", "Passato il termine nasce da solo un alert «Oltre il termine di correzione» (uno per CVE, PC e termine; alto per "
                      "sfruttate e critiche, medio per le altre), che si chiude da solo quando il PC non risulta più esposto."),
                ("p", "Se la correzione non si può fare nel termine, chi configura il SOC accetta il rischio dalla scheda CVE: PC o tutti i "
                      "PC, motivo (almeno 20 caratteri), misure compensative, scadenza entro 12 mesi. Finché è attiva l'alert non scatta; 30 "
                      "giorni prima arriva un promemoria e alla scadenza l'esposizione torna a contare. Elenco e revoca in Dispositivi › "
                      "«Rischi accettati». Tutto, comprese le decisioni a mano sugli alert, resta nel registro audit sigillato del portale."),
            ],
        },
        {
            "id": "menu-soc",
            "titolo": "Il menu del SOC: sette voci e le pagine accorpate",
            "blocchi": [
                ("p", "Situazione, Segnalazioni, Dispositivi, Persone e accessi, Registro accessi, Conformità e report, Impostazioni. "
                      "Le pagine di prima restano con lo stesso indirizzo e accendono la voce in cui sono finite."),
                ("passi", [
                    "«Segnalazioni › Da gestire»: alert, ticket e incidenti in un elenco con sette chip rapidi (Aperte, Urgenti, In scadenza, "
                    "Alert, Ticket, Incidenti, Senza responsabile); il vecchio «Tutto ciò che è aperto» porta qui con le aperte.",
                    "«Dispositivi › Esposizione › Da correggere»: una riga per PC con patch mancanti e CVE aperte; le CVE con rischio accettato "
                    "restano fuori; ordine: prima oltre il termine, poi CVE sfruttate (KEV), poi il termine più vicino.",
                    "«Dispositivi › Esposizione › Tempi di correzione»: tempi di patch e CVE nello stesso periodo (30 o 90 giorni, 12 mesi o tutto).",
                    "«Conformità e report › Analisi del periodo»: Report, KPI e Storico con lo stesso periodo: ultimi 7, 30 o 90 giorni "
                    "(anche «Fino al» una data passata), settimana o mese scorso, mese corrente, intervallo libero fino a un anno.",
                    "«Impostazioni › Fonti dei dati»: le fonti divise per sistema (WatchGuard, Microsoft 365, backup, mail, rete…), una riga ciascuna con quattro esiti (Da sistemare, Da guardare, Regolare, Spenta); "
                    "le fonti del registro solo per chi può consultarlo; la riga «Carica report» guarda gli errori degli ultimi 7 giorni. "
                    "La scheda «Battito del SOC» mostra i giri automatici.",
                    "«Impostazioni › Soppressioni e silenzi»: soppressioni del SOC (con «Nuova soppressione», Modifica, "
                    "Disattiva, Elimina e Revoca per chi configura) e silenzi del Registro accessi. "
                    "«Configurazione» è la vecchia Panoramica delle impostazioni.",
                ]),
            ],
        },
        {
            "id": "registro-accessi",
            "titolo": "Registro accessi: log dei server e amministratori di sistema",
            "blocchi": [
                ("p", "Menu del SOC › «Registro accessi», schede: Panoramica, Archivi, Indagini (solo chi configura il SOC), File degli amministratori, Report, Conformità. Raccoglie i log di server "
                      "Windows, controller di dominio, SQL Server, ESXi, switch, firewall, NAS, Microsoft 365 e le operazioni amministrative "
                      "del portale in un archivio sigillato che vale come registro degli accessi degli amministratori di sistema (Garante) "
                      "e come evidenza ISO 27001. Serve l'azione «Consultare il registro accessi»: senza, il menu non mostra la voce e le "
                      "pagine rispondono «accesso negato» (403)."),
                ("passi", [
                    "«Panoramica»: stato della raccolta, i sei numeri delle ultime 24 ore in una riga, «Da guardare» e in fondo «Il registro è a norma?» "
                    "con 8 controlli (i non valutabili contati a parte; si apre da solo se qualcosa è da sistemare). «Da guardare» (ultimi 7 giorni, primi 15 fatti, un fatto per riga: il numero apre "
                    "negli Archivi esattamente le volte contate).",
                    "«Archivi»: a sinistra gli eventi per tipo (Accessi, Accessi falliti, Cartelle negate, Amministratori, Account e gruppi, "
                    "Sistema e log, SQL Server, Firewall e VPN, Microsoft 365, Apparati), a destra ricerca ed elenco. Una casella per persona, "
                    "account, PC, IP o testo: se riconosce un account, un PC o un IP apre la giornata. Periodo anche con «Date a scelta»; "
                    "sotto «Altri filtri» Esito, Mostra (anche «Da guardare»), Tipo di evento, Fonte, «Anche i silenziati».",
                    "«Eventi significativi» raggruppati, uno per riga o per persona, sistema, provenienza e tipo; «Mostra tutto» legge le righe "
                    "originali di un giorno, con una ricerca di 12 secondi per volta che si può continuare.",
                    "Export del risultato: Excel e CSV fino a 20.000 righe, PDF al massimo 2000; in testa i filtri.",
                    "«Report»: periodo Mese, Trimestre, Anno o Personalizzato; nove report (al massimo 5000 righe ciascuno) in PDF ed Excel con "
                    "in fondo i sigilli del periodo per flusso e l'impronta SHA-256; il pacchetto per l'auditor è uno zip con INDICE.txt e "
                    "SHA256SUMS.txt (si controlla con «sha256sum -c SHA256SUMS.txt»). «Report prodotti» li fa riscaricare finché il file "
                    "è conservato (quanto il più breve dei flussi da cui legge i dati), poi resta l'impronta.",
                    "«Conformità › Requisiti»: R1-R17 con stato calcolato e prova, orologi delle fonti (soglia 60 secondi).",
                    "«Conformità › Archivio e sigilli»: un sigillo per giorno e flusso (Amministratori, Accessi, Riservati, Apparati, "
                    "Consultazioni; i file di prima sono lo «Storico»); riquadri «Sigilli nuovi» (con o senza chiave) e «Consultazioni da "
                    "archiviare»; ricevuta settimanale dei sigilli a chi non è amministratore; interruzioni di almeno 30 minuti da giustificare.",
                    "«Conformità › Verifica annuale»: lista di controllo con «Numeri dai riepiloghi mensili dell'archivio», PDF ed esito.",
                    "«Conformità › Conservazione e trattamento»: durata per flusso con base giuridica, scheda per il registro dei trattamenti "
                    "(PDF, Excel), backup e prove di ripristino (in regola con una prova riuscita negli ultimi 12 mesi).",
                    "«Conformità › Amministratori di sistema»: elenco con account, sistemi, nomina, revisione, revoca; la lettera di nomina "
                    "si scarica solo con il permesso di configurazione del SOC.",
                    "Silenzia… (solo chi configura) nasconde un evento ripetuto con motivo e scadenza; non si possono silenziare registri "
                    "cancellati o svuotati, audit modificato, aggiunte a gruppi di amministratori, criteri del dominio.",
                    "«Indagini» (anche da Archivi › File, Stampe, USB, dalla scheda di una persona o di un PC e dagli alert su file e USB): file, "
                    "stampe e chiavette USB si consultano solo aprendo un'indagine su una persona, un PC, un file o tutti, con motivo e periodo; "
                    "vanno nel flusso «Riservati» anche quando li fa un amministratore. Gli eventi spuntati con «Aggiungi alle prove» (massimo 200) "
                    "restano dopo la chiusura e vanno nel «Verbale PDF» con motivo, numeri, sigilli ed esito.",
                    "Ogni ricerca, evento aperto, export, report e download resta nell'audit e nel flusso sigillato «Consultazioni», "
                    "anche il riquadro del registro visto nella scheda PC o persona.",
                ]),
            ],
        },
        {
            "id": "persone",
            "titolo": "Persone: scheda utente e gruppi mail di Microsoft 365",
            "blocchi": [
                ("p", "Menu del SOC › «Persone e accessi». Tutto quello che il portale sa di un account Microsoft 365 in una scheda: "
                      "Entra ID, anagrafica, PC di Intune, Active Directory, accessi VPN, gruppi, asset, ticket. I dati si "
                      "rileggono da soli ogni mattina alle 06:35."),
                ("passi", [
                    "«Utenti»: filtri rapidi Ex dipendenti attivi, Uscite da completare, Inoltri verso l'esterno, Inattivi da 90 giorni, "
                    "Senza MFA, Amministratori, Esterni, Licenze sprecate, Casella piena oltre il 90%, PC con problemi, Da classificare; menu reparto, licenza, tipo ed etichetta; ricerca per nome, account, mail, telefono o PC. "
                    "«Tutti» esclude gli account eliminati da Microsoft 365 (filtro «Non più in Microsoft 365»).",
                    "Clic sulla riga = anteprima a lato; clic sul nome = scheda. Excel, PDF e CSV esportano le righe del filtro.",
                    "Caselle a sinistra: «Apri un ticket» per gli account scelti; chi configura il SOC imposta tipo e responsabile e aggiunge o toglie etichette.",
                    "Scheda utente: «Da controllare» (ex dipendente attivo, posta inoltrata fuori dall'azienda, amministratore senza MFA, "
                    "nessun accesso da oltre 90 giorni, licenze da liberare, casella piena oltre il 90%, password solo cloud ferma da oltre "
                    "un anno, account da classificare, PC non cifrati o non conformi), «Posta e spazio» (casella, OneDrive, regole di inoltro "
                    "all'esterno), poi le sezioni Gruppi (diretti, ereditati tramite gruppi annidati, di cui è proprietario), Dispositivi e "
                    "dotazioni, Accessi, Segnalazioni, Storico, Gestione. «Scarica PDF» ed «Excel» esportano la scheda.",
                    "Ex dipendente: sezione «Uscita» con nove controlli (account disabilitato, nessun accesso dopo la cessazione, licenze "
                    "liberate, tolto dai gruppi, nessun inoltro, Active Directory disabilitato, nessuna VPN dopo la cessazione, PC e asset "
                    "restituiti). «Fatto» si accende da solo dai dati; chi configura il SOC segna «Fatto» o «Non serve» per il resto.",
                    "«Gruppi mail»: il report dei gruppi (liste di distribuzione, gruppi Microsoft 365, sicurezza) con membri, esterni e proprietari; "
                    "«Report membri (Excel)» = una riga per gruppo e membro. Filtri «Con esterni» e «Senza proprietario».",
                    "Report dei gruppi per mail: Impostazioni › «Report mensile dei gruppi mail» (accendi e scegli i canali): "
                    "il giorno 1 del mese, dalle 7, arriva l'Excel dei membri con entrate e uscite del mese prima.",
                    "«Modifiche ai gruppi»: chi è entrato o uscito da un gruppo tra una lettura e l'altra, per 7, 30, 90 o 365 giorni.",
                    "Sezione «Accessi»: «Dove è entrato» (Registro accessi, ultimi 7 giorni, riquadri Accessi, Con privilegi, Fuori orario, Non riusciti; "
                    "cerca UPN, nome prima della @, mail, alias interi e account AD) e «Accessi a Microsoft 365» (ultimi 30 giorni: Ultimo "
                    "accesso, Accessi, Non riusciti, Paesi). «Dove è entrato» e l'elenco dei singoli accessi si vedono solo con «Consultare il "
                    "registro accessi» e chi li vede finisce nelle consultazioni del registro; gli accessi si salvano solo con «Segnala gli "
                    "accessi sospetti a Microsoft 365» acceso e si tengono 30 giorni.",
                    "Sezione «Segnalazioni che lo riguardano»: alert degli ultimi 180 giorni, ticket e incidenti collegati per account o UPN "
                    "(non più cercati nel testo), i 10 più recenti per tipo, contati fino a 200 per tipo.",
                    "«MOD.177»: il foglio «E-mail gruppi e liste distribuzione» pubblicato in PDF su SharePoint. Spunta gruppi, caselle "
                    "condivise (con «Chi la usa», scelto a mano) e alias, imposta la cartella con il link e accendi l'aggiornamento "
                    "automatico: dopo la lettura del mattino il file si sovrascrive solo se qualcosa è cambiato. La revisione si cambia a mano "
                    "solo quando cambia il modello; «Anteprima PDF», «Pubblica ora» e lo storico delle pubblicazioni sono nella pagina.",
                    "MOD.177, caselle e voci a mano: le caselle elencate sono quelle che non sono di una persona, con o senza licenza "
                    "(«Mostra anche quelle delle persone» per le altre); in «Voci scritte a mano» indirizzo, tipo e «Comprende» (membri, "
                    "uno per riga, o una frase come «TUTTI gli indirizzi aziendali»; per un alias l'indirizzo a cui arriva), per gli "
                    "indirizzi che Microsoft 365 non mostra, es. sgi@….",
                    "Rischio accettato: per MFA mancante, inoltri, nessun accesso, licenze, casella piena, password vecchia e account da "
                    "classificare chi configura il SOC può accettare il rischio (scheda: «Accetta il rischio…»; elenco: seleziona e "
                    "«Accetta il rischio…»), con motivo di almeno 10 caratteri e scadenza entro un anno. Il problema non conta più fino "
                    "alla scadenza; chi, quando, motivo e scadenza restano nella scheda, nel filtro «Rischio accettato» e in Soppressioni; "
                    "si revoca dalla scheda con motivo. Le sezioni «Accessi» e «Segnalazioni» della scheda si caricano dopo la pagina.",
                    "Alla scheda si arriva anche dal nome dell'utente nella scheda PC e in Dispositivi, dal pannello VPN, da Registro accessi › "
                    "Archivi (giornata di un account), dalla scheda del dipendente in Anagrafica e da «Cerca o vai a…» (Ctrl+K).",
                ]),
            ],
        },
        {
            "id": "account-e-titolari",
            "titolo": "Account e titolari: chi c'è dietro ogni account",
            "blocchi": [
                ("p", "Persone e accessi › «Account e titolari». Ogni notte alle 05:50 la lettura «Registro identità» mette in una tabella "
                      "gli account di Active Directory, Microsoft 365, VPN (entrati almeno una volta nell'ultimo anno, esclusi «Firewall» e hotspot Wi-Fi), portale e badge "
                      "(timbrature negli ultimi 120 giorni) e ne trova il titolare: un dipendente, un fornitore, un servizio o nessuno."),
                ("p", "La pagina si apre «Per persona»: una riga per persona con i suoi account sotto i sistemi (AD, Microsoft 365, VPN, "
                      "Portale, Badge), che sono account diversi della stessa persona e non doppioni. Semaforo con le regole della scheda "
                      "dipendente «Account e accessi»: rosso account usato o attivo dopo la cessazione o fornitore senza contratto; giallo "
                      "da disattivare all'uscita, disabilitato con la persona in forza, senza MFA, fermo da più di 60 giorni, titolare da "
                      "confermare, attivo senza titolare. Prima chi ha qualcosa da guardare; filtri Da guardare, Dipendenti, Fornitori, "
                      "Servizi e caselle, Senza titolare. «Per account» è la vista di prima, con le azioni in blocco. Il pannello della "
                      "persona mostra fase, account per sistema, cose da fare, «Conferma le proposte di questa persona» e gli accessi "
                      "(VPN degli ultimi 90 giorni e, con il permesso, «Dove è entrato» dal Registro accessi)."),
                ("def", [
                    ("Abbinato in automatico", "chiave certa: stesso indirizzo, login, email del tecnico, dominio della ditta, codice fiscale del badge."),
                    ("Proposta da confermare", "solo un indizio, con il motivo scritto: nome e cognome nel login, account «adm.», account di sistema, password che non scade, casella senza licenza, nome da ufficio, dominio simile a una ditta, nome del tecnico. Filtro «Proposte da confermare» e «Conferma il titolare proposto» in blocco."),
                    ("Conflitto", "la chiave porta a più persone: scegli a mano dal pannello."),
                ]),
                ("p", "I controlli in cima: ex dipendenti con account attivi o usati, account di fornitori con contratto scaduto o senza "
                      "contratto, utenti VPN senza titolare, conflitti, proposte, senza titolare. I primi tre aprono anche un alert "
                      "(si spengono in Impostazioni › Registro identità, con la finestra in giorni): uno per account, uno per ditta per i "
                      "fornitori; VPN senza titolare e fornitori solo se la condizione dura da almeno 40 ore. «Utenti del portale senza accessi» elenca gli attivi senza accessi da 90 giorni (o mai entrati), senza alert. "
                      "Excel, PDF e CSV della vista."),
                ("def", [
                    ("Alert chiuso a mano", "non si riapre finché il problema resta lo stesso; se sparisce e poi torna nasce un alert nuovo."),
                    ("Scelta a mano nel registro", "conferma, titolare, servizio, nessuno: gli alert che non valgono più si chiudono subito, con il motivo."),
                    ("Dentro un controllo", "in testa «Cosa significa» e «Cosa fare»; sotto ogni account Conferma, Scegli il titolare, "
                                            "È un servizio e «Non segnalare più…» per quella sola voce."),
                    ("Non segnalare più", "dentro un controllo, sulle righe scelte: motivo obbligatorio, data «Fino al» facoltativa. Toglie la voce dal "
                                          "controllo e chiude l'alert come «Rischio accettato»; per i fornitori vale per tutta la ditta. "
                                          "Le voci stanno in «Non segnalati» (e in Soppressioni) e tornano con «Segnala di nuovo», con motivo."),
                ]),
                ("passi", [
                    "Clic su una riga: pannello con il titolare, gli altri suoi account e, per chi configura il SOC, «Salva il titolare».",
                    "La scelta su un account AD o Microsoft 365 vale anche in Utenti e Account AD; «Torna automatico» la annulla.",
                    "Il nome di una persona o di un account VPN è cliccabile anche nella cronologia VPN, nel Registro accessi e nella scheda "
                    "del dipendente («Account e accessi»); lo trovi anche con Ctrl+K.",
                ]),
                ("p", "Scheda dell'alert: in testa «Cosa è successo» (il controllo scattato in parole e i dati dell'evento in chiaro), "
                      "poi «Il dispositivo»: il MAC, l'IP o il nome di computer dell'evento risolto con i dati di rete (nome, IP, "
                      "produttore, asset, dove era e dove è adesso, VLAN, presenza ora per ora negli ultimi 7 giorni). Le "
                      "sezioni vuote (occorrenze singole, evidenze, report) non compaiono; l'AI sta sotto i fatti."),
                ("p", "Alert WatchGuard: «Come rispondere» ha passi distinti per malware, exploit, siti pericolosi, programmi bloccati e "
                      "stessa minaccia su più computer; in quest'ultimo caso «Cosa sappiamo» dice cosa hanno in comune i PC e, per "
                      "ognuno, asset, utente principale, patch critiche mancanti e altri alert."),
                ("p", "Collegamenti: la scheda dell'alert mostra sotto la testata PC, asset, persona e fornitore; «Apri incidente» è fra le azioni a destra; "
                      "l'incidente elenca i PC coinvolti; la scheda PC confronta l'utente di Intune con l'assegnatario dell'asset "
                      "(«Fonti in disaccordo», «Assegna l'asset a …») e mostra i ticket dell'asset; il ticket SOC ha «Apri il ticket "
                      "per la ditta», che crea il ticket nel modulo Ticket delegato al fornitore e li collega."),
            ],
        },
        {
            "id": "iso27001",
            "titolo": "Conformità ISO 27001: controlli verificati dai dati e pacchetto mensile",
            "blocchi": [
                ("p", "Menu del SOC › Conformità e report › «ISO 27001». Una riga per ogni controllo dell'Annex A che il SOC copre, raggruppati per area, con esito, cosa risulta, cosa fare ed evidenze; i numeri in cima filtrano per esito e il clic sulla riga apre a destra il dettaglio "
                      "(5.7, 8.8, 8.7, 6.8, 5.24-5.28, 8.13, 5.30, 8.15, 8.16, 8.17, 9.1): cosa si aspetta l'audit, l'esito calcolato "
                      "dai dati del SOC, i numeri, cosa fare e i collegamenti alle pagine che fanno da evidenza. Un dato che manca "
                      "non vale mai come conforme."),
                ("passi", [
                    "Scegli il periodo in alto (mese corrente, mese scorso, 3 mesi, 12 mesi, libero).",
                    "«Da sistemare» elenca i controlli non conformi o da guardare, dal più grave: ogni riga dice cosa fare.",
                    "Il giorno 1 di ogni mese alle 06:30 il SOC archivia da solo il PDF «Evidenze SOC – ISO/IEC 27001» del mese "
                    "prima (controlli, CVE corrette con versione prima e dopo, esposizioni scadute, incidenti con lezioni apprese), "
                    "con impronta SHA-256 nell'audit; «Genera ora» lo fa subito per il periodo scelto (serve il permesso di configurazione).",
                    "«Scarica PDF» in fondo alla pagina: ogni download è registrato nell'audit.",
                ]),
            ],
        },
    ],
    "admin": [
        {
            "id": "fonti",
            "titolo": "Da dove arrivano i dati",
            "blocchi": [
                ("ul", [
                    "Le caselle di posta che ricevono i report (antivirus, firewall, backup) si configurano in «Caselle mail»: creazione, anteprima, lettura manuale, importazione dello storico. "
                    "La colonna «Report» dice se ogni casella manda i report nei tempi attesi; il riquadro «sorgenti in ritardo» apre l'elenco filtrato «In ritardo».",
                    "Un report arrivato per altra via si carica da Impostazioni › «Carica report».",
                    "Le caselle si leggono ogni 15 minuti con il lavoro «security_caselle». Defender, Entra, Veeam, regole, battito e "
                    "KPI girano nel lavoro «security_cycle», anch'esso ogni 15 minuti: se le letture esterne richiedono troppo "
                    "tempo vengono rimandate al giro dopo, ma regole, battito e notifiche girano comunque.",
                    "Chi apre la voce «Impostazioni» (Configurazione, Avvisi e automatismi, Battito, Letture, Soppressioni, "
                    "Caselle mail, Inventario software, Autoconfigurazione): in Ruoli e permessi la sotto-riga «↳ Impostazioni e "
                    "configurazione del SOC». «Chiudere / gestire» non la apre più: resta la gestione operativa (CVE, rischi "
                    "accettati, soppressioni dagli alert). La Guida resta visibile a tutti.",
                    "Regole, soglie e AI si configurano nelle Impostazioni del Security Center (capitolo «Impostazioni e AI» della guida completa).",
                    "SOC › Persone: la lettura «Utenti e gruppi Microsoft 365» (schedule «security_persone_m365», ogni mattina alle 06:35) "
                    "chiede a Graph User.Read.All, AuditLog.Read.All, GroupMember.Read.All, Reports.Read.All (spazio di casella e OneDrive) "
                    "e MailboxSettings.Read (regole di inoltro), in sola lettura. Tipo, responsabile, etichette, "
                    "note e abbinamento all'anagrafica degli account li cambia solo chi ha il permesso di configurazione del SOC; "
                    "aperture della scheda, modifiche ed export restano nell'audit.",
                    "Le mail di avviso del SOC mandate da un lavoro pianificato o da un flusso si personalizzano anche in Automazioni → «Pianificati» o «Notifiche di sistema» → «Modifica» (indirizzi in più in A o in CC, indirizzi da togliere, oggetto, testo, mail spenta). Chi le riceve di base resta deciso dalle Impostazioni del SOC.",
                    "Le mail dei canali email (alert, ticket, SLA, avvisi programmati) sono il flusso «SOC - avvisi di sicurezza per mail» in Automazioni → Notifiche di sistema: da «Modifica» si spengono o si cambiano destinatari e testo, e «Impostazioni del modulo» mostra i destinatari di ogni canale email, gli stessi delle Impostazioni del SOC. Con il flusso spento il registro del canale segna «Suppressed» con il motivo.",
                    "Alert di Microsoft Defender: Impostazioni › «Alert di Microsoft Defender». Serve il permesso Graph SecurityAlert.Read.All "
                    "con consenso amministratore sull'app del portale; prova con manage.py defender_alerts --prova.",
                    "Nella stessa sezione: «Raggruppa per incidente» (SecurityIncident.Read.All), «Leggi il software dei PC» "
                    "(Software.Read.All dell'API WindowsDefenderATP, ogni mattina alle 06:20 nell'inventario software; lo stesso software già importato da WatchGuard non si duplica: è una riga con due fonti) e «Mostra il "
                    "Secure Score» nella Panoramica (SecurityEvents.Read.All).",
                    "Microsoft Entra ID: Impostazioni › «Microsoft Entra ID». Tre interruttori: account degli ex dipendenti ancora attivi "
                    "(alert che si chiude quando l'account viene disattivato), modifiche amministrative sensibili e accessi sospetti (falliti a raffica, Paesi non ammessi, protocolli vecchi). Permessi User.Read.All e "
                    "AuditLog.Read.All; prova con manage.py entra_signals --prova.",
                    "«Confronta le CVE con Defender» (riquadro Microsoft Defender): ogni mattina alle 06:25 le CVE che Defender vede sui PC "
                    "vanno accanto al calcolo del SOC nel pannello CVE. Permessi Vulnerability.Read.All e Machine.Read.All dell'API "
                    "WindowsDefenderATP; a mano: manage.py soc_api_sync --solo defender.",
                    "WatchGuard Cloud (API): credenziali nel riquadro «Credenziali API WatchGuard» delle Impostazioni (da Managed Access: URL API, "
                    "Access ID e password di sola lettura, API Key; ID account da My Account), poi «Prova la connessione» e gli interruttori "
                    "«WatchGuard Endpoint Security (API)»: PC e protezione, software (al posto dell'export), patch. Girano alle 06:10 e 13:10; "
                    "a mano: manage.py soc_api_sync --solo watchguard.",
                    "Avvisi PSIRT di WatchGuard: interruttore «Leggi gli avvisi PSIRT di WatchGuard ogni mattina» in Impostazioni › "
                    "«Firebox WatchGuard» (spento di default; serve l'accesso a psirt.watchguard.com). Alle 07:05 ogni avviso nuovo viene "
                    "confrontato con il Fireware dei Firebox (Contatori IT) e con l'agente WatchGuard dei PC: alert solo se una versione "
                    "installata è colpita (gravità dal CVSS: da 9 critica, da 7 alta, da 4 media), chiuso da solo dopo l'aggiornamento. "
                    "Avvisi su EPDR o con la tabella delle versioni illeggibile restano «da verificare».",
                    "Firebox (Contatori IT): firme GAV/IPS ferme da più di 3 giorni, LiveSecurity che scade entro 60 giorni (alta entro 30), "
                    "tunnel IPsec scesi a zero per due controlli, CPU media 5 minuti sopra l'80% per 3 controlli, riavvio: un alert per "
                    "condizione, chiuso quando rientra. Soglie in Impostazioni › «Firebox WatchGuard».",
                    "Impostazioni › «Panoramica»: tutte le pagine di configurazione divise per compito (dati, alert, avvisi, controllo), "
                    "ognuna con il suo stato, e in cima «Da sistemare» con le cose da fare.",
                    "Impostazioni › «Fonti dei dati»: per ogni sistema dice se è collegato e dove si collega; apri una lettura (caselle, Defender, Entra, Secure Score, Intune, "
                    "licenze M365, WatchGuard, CVE, proposte AI, switch, PC sostituiti con lo stesso nome) per vedere cosa ha letto, l'errore e gli ultimi giri, accenderla o spegnerla ed «Esegui ora» "
                    "(serve il permesso di configurazione; la pagina si aggiorna da sola finché il giro è in corso).",
                    "Impostazioni › Fonti dei dati › scheda «Battito del SOC»: tutto quello che il SOC fa da solo in una schermata. Coda dei lavori "
                    "(qcluster) viva o ferma, letture in ritardo o in errore con la spiegazione, prossimi giri e mappa degli "
                    "ultimi 14 giorni (un quadretto per giorno: verde tutti i giri riusciti, arancione qualcuno no, rosso "
                    "nessuno, bordo tratteggiato non ha girato).",
                    "Proposte AI su CPE ed esiti da verificare: Impostazioni › «Proposte AI su CPE ed esiti da verificare» (spenta di serie; "
                    "massimo 5 casi per giro, confidenza minima 60). L'AI locale propone a quale CPE collegare un software (solo fra quelli "
                    "delle CVE già nel sistema) o l'esito di una CVE su un PC quando la versione non si confronta; si accetta o rifiuta in "
                    "Configurazione › Inventario software › Software e CPE (filtro «Proposte AI», pulsante «Proponi con l'AI ora») e nella "
                    "scheda CVE. Accettare equivale a una conferma a mano, con audit; nulla viene deciso dall'AI da solo.",
                    "Registro accessi: SOC › Impostazioni › Raccolta del registro › «Fonti». Server Windows letti senza agent (account del raccoglitore nel "
                    "gruppo «Event Log Readers», regola firewall «Gestione remota registro eventi»), oppure Windows Event Forwarding; "
                    "ESXi, switch, firewall e NAS via syslog verso il server del portale (porta 514, solo gli IP scritti nella fonte). "
                    "Il raccoglitore è un servizio di Windows: deployment/scripts/install-registro-log-task.ps1 (stesso account del "
                    "qcluster). Conservazione per flusso (vedi sotto), seconda copia su cartella di rete o SharePoint. Alert nel SOC: sezione "
                    "«Registro accessi» di Avvisi e automatismi. ESXi/vCenter e iLO/iDRAC in «Server e virtualizzazione».",
                    "Firewall WatchGuard Firebox: Fonti › «Aggiungi il firewall WatchGuard» (fonte syslog già compilata, IP del Firebox); "
                    "nella Web UI del Firebox System › Logging › Syslog Server: IP del server del portale, porta 514, formato Syslog, "
                    "spunte «The time stamp» e «The serial number of the device», categorie Alarm ed Event (Traffic solo se si vuole "
                    "l'archivio del traffico, Diagnostic no), «Send a log message» nelle policy con IPS, antivirus, APT, DNSWatch e "
                    "Botnet Detection. Il syslog di Fireware non è cifrato: solo sulla rete interna o di gestione. Le righe vanno nella "
                    "sezione «Firewall e VPN»; alert «Firewall: …» per PC e giorno (minacce), tunnel VPN giù oltre 15 minuti, interfacce "
                    "giù oltre 5, collegamenti, cluster e licenze (interruttori registro.alert.fw_* in Avvisi e automatismi); gli accessi "
                    "Mobile VPN SSL entrano subito nello storico VPN, senza doppioni con il report CSV del giorno dopo.",
                    "Registro accessi come BusinessLog: fonte «Tutti i PC del dominio» (elenco da Active Directory, ogni PC "
                    "acceso letto ogni 10 minuti, pagina «PC» per stato ed esclusioni), «Cartelle sorvegliate» sul file server "
                    "(percorso | letture, scritture, eliminazioni), file copiati su chiavetta con «Controlla Archivio rimovibile». "
                    "Valgono le voci di controllo già messe per BusinessLog. Durante il passaggio: in BusinessLog spegnere "
                    "«Cancella Registro» e scrivere il suo account in Fonti › Impostazioni › «Account dei raccoglitori di log».",
                    "Conformità ISO 27001: Impostazioni › Avvisi e automatismi › «Conformità ISO 27001» ha due voci che il SOC non può "
                    "decidere da solo: il canale con cui il personale segnala un sospetto (controllo 6.8; vuoto = «da definire») e "
                    "l'interruttore per copiare il pacchetto mensile nella cartella SharePoint dell'audit (sottocartella soc-iso27001, "
                    "spento di serie). Schedule security_pacchetto_iso (1° del mese, 06:30), lettura «pacchetto_iso».",
                    "Backup letti direttamente da Veeam: Impostazioni › riquadro «Credenziali API Veeam» (indirizzo https://<server>:9419, "
                    "utente con il solo ruolo «Veeam Backup Viewer», password cifrata, certificato della CA se serve; con il certificato autofirmato di Veeam «Fidati del certificato del server»), «Prova la connessione», "
                    "poi l'interruttore «Leggi i backup dall'API di Veeam». Le mail di esito possono restare: la stessa esecuzione conta una volta sola.",
                ]),
            ],
        },
        {
            "id": "registro-admin",
            "titolo": "Registro accessi: permesso, chiave dei sigilli, ricevuta, conservazione, invio dei report",
            "blocchi": [
                ("ul", [
                    "Permesso: azione «Consultare il registro accessi» del modulo Security Center in Ruoli e permessi (permesso di pagina "
                    "security.registro_accessi.view). Leggere il SOC non basta; chi configura il SOC la ha già. Dopo l'aggiornamento va "
                    "assegnata ai ruoli e poi «Sincronizza i permessi delle pagine».",
                    "Chiave dei sigilli: REGISTRO_LOG_CHIAVE_SIGILLO nel config/.env del server (una stringa casuale lunga, es. 64 caratteri "
                    "esadecimali), mai nel database né nei pacchetti; poi riavvio del portale e del raccoglitore. Con la chiave i sigilli "
                    "nuovi sono v2 (HMAC-SHA256), senza restano v1 (SHA-256) e «Il registro è a norma?» lo segna. Un sigillo v1 dopo un v2 "
                    "risulta non integro. La chiave va custodita anche fuori dal server: senza, i sigilli v2 non si verificano.",
                    "Ricevuta settimanale: Fonti › Impostazioni › «Ricevuta settimanale dei sigilli a» (direzione, DPO, RDD). Parte il lunedì "
                    "alle 07:00 (schedule registro_log_ricevuta) e comprende anche i sigilli nati in ritardo; gli indirizzi degli "
                    "amministratori di sistema, anche la loro casella personale, vengono rifiutati.",
                    "File degli amministratori (Registro accessi): accessi ai file di account privilegiati e amministratori di "
                    "sistema nominati, sempre consultabili (provvedimento AdS), con filtri, Excel/CSV e consultazioni tracciate; "
                    "i file delle altre persone restano solo nelle indagini. In testa «La lettura di file, stampe e USB funziona?»: "
                    "per fonte ultima lettura, ultima riga, righe 24 ore e 7 giorni (solo numeri); oltre 72 ore senza righe nasce un "
                    "promemoria di Conformità.",
                    "Registro accessi › Fonti › «Le letture funzionano?»: per fonte ultima lettura, righe ultime 2 ore contro "
                    "una settimana fa, ore coperte dal registro Security del server; «Da guardare» se in calo (sotto il 20%), in "
                    "ritardo (oltre 15 minuti), arretrata o con registro pieno sotto 72 ore. Diventano promemoria e righe di "
                    "Fonti dei dati, dove compare anche il server dell'assistente AI. Seconda copia ritentata ogni ora; "
                    "«Manda una ricevuta di prova»; «Prova connessione» per ESXi/iLO; File degli amministratori anche con stampe, "
                    "chiavette USB e cartelle sensibili (alert su eliminazioni e permessi); riepilogo settimanale il lunedì.",
                    "Promemoria di Conformità: i punti di «Il registro è a norma?» che restano rossi diventano un alert nel SOC (si chiude "
                    "da solo quando il punto torna verde), una mail ai canali di Impostazioni › Avvisi e automatismi › «Registro accessi: "
                    "promemoria di Conformità» e una voce in «Le mie attività» di chi configura il SOC. Partono dopo: "
                    "fonti che non rispondono 1 giorno, seconda copia ferma 1 giorno, amministratori senza nomina o con revisione scaduta 3 giorni; subito per sigilli senza chiave, ricevuta settimanale e verifica annuale; 30 giorni prima della revisione di una nomina. Controllo ogni ora.",
                    "Conservazione per flusso (Fonti › Impostazioni): Amministratori 12 mesi di serie, minimo 6 non riducibile; Accessi 6 "
                    "(minimo 1); Riservati 3 (minimo 1); Apparati 3 (minimo 1); Consultazioni 24 (minimo 12). Si conta in mesi di "
                    "calendario più un giorno. Al primo giro notturno dopo l'aggiornamento spariscono gli accessi degli utenti non "
                    "amministratori più vecchi di 6 mesi (prima erano 12). La seconda copia su NAS o SharePoint va ripulita lì.",
                    "Fonti nuove: «Microsoft 365 / Entra ID» e «NOVICROM HUB» (una per tipo, si creano in Fonti; per Microsoft 365 servono "
                    "«Leggi le modifiche amministrative di Entra» e/o «Segnala gli accessi sospetti a Microsoft 365»); sulle fonti Windows "
                    "«Server SQL: accessi a SQL Server» e «Biglietti Kerberos rifiutati (4769)».",
                    "GPO: sui file server «Condivisione file dettagliata: Errore»; sui controller di dominio «Modifiche al servizio directory» "
                    "con la SACL sul dominio e «Modifica criteri di autenticazione»; su SQL Server «Controllo accessi» almeno sui falliti "
                    "e SQL Server Audit verso il registro Application.",
                    "Alert nuovi in Avvisi e automatismi › Registro accessi: accessi negati a raffica sulla stessa cartella condivisa "
                    "(di serie oltre 5 in un'ora), accesso di un account privilegiato senza nomina, criteri del dominio cambiati, accesso "
                    "a Microsoft 365 da un Paese mai visto.",
                    "Invio programmato dei report (Report › «Invio programmato», spento di serie): ogni mattina alle 06:40 (schedule "
                    "registro_log_report) l'ultimo periodo chiuso, una volta sola, con la frequenza scelta. Per i report sugli "
                    "amministratori, privilegi, integrità, consultazioni, verifica e pacchetto gli indirizzi degli amministratori vengono rifiutati.",
                    "Riepiloghi mensili per la verifica annuale: ogni notte alle 05:10 (schedule registro_log_riepiloghi, al massimo due mesi "
                    "per notte); a mano manage.py registro_log_riepiloghi.",
                    "Accessi a Microsoft 365 nella scheda persona: tabella security_accessom365, 30 giorni, anche riusciti, con IP e città, "
                    "visibili solo con «Consultare il registro accessi». Va riportato nel registro dei trattamenti (scheda in Conformità).",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Registro accessi: da un server non arriva più nulla dopo che ha cambiato nome",
            "perche": "La fonte cerca ancora il nome vecchio. «Tutte le fonti rispondono» in Conformità dice quali fonti sono ferme.",
            "fare": [
                "In Raccolta del registro › Fonti apri la fonte che c'è già, cambia nome e server con quelli nuovi e salva.",
                "Premi «Prova». Non creare una fonte nuova: quella esistente riprende da dove era arrivata.",
            ],
        },
        {
            "sintomo": "Il SOC segnala una versione vecchia, ma sul PC o sul server il programma è aggiornato",
            "perche": "WatchGuard rende l'ultimo elenco programmi ricevuto dall'agente, anche se è di mesi fa. Il SOC riconosce il "
                      "caso quando l'agente nell'elenco è più vecchio di quello vero e da 14 giorni non arrivano novità: "
                      "le CVE diventano «da verificare» e si apre il ticket per l'agente.",
            "fare": [
                "Riavvia l'agente WatchGuard o il PC e controlla nella console WatchGuard che l'elenco dei programmi cambi.",
                "Se resta fermo, reinstalla l'agente.",
                "I giorni si cambiano in Impostazioni › «WatchGuard: alert accorpati e ticket automatici» › «Inventario fermo dopo».",
            ],
        },
        {
            "sintomo": "Nella scheda di una CVE la data accanto ai PC è più vecchia di quella dell'inventario",
            "perche": "L'inventario si legge più volte al giorno, ma gli esiti li scrive il ricalcolo degli impatti, che è un lavoro "
                      "a parte. «Esiti calcolati il…» dice a quando risalgono.",
            "fare": [
                "Aspetta il ricalcolo: parte dopo ogni import e a ogni giro orario delle CVE.",
                "Per farlo subito: «Ricalcola impatti» nella configurazione dei CPE.",
                "Se resta indietro di oltre un giorno (arriva anche un avviso Telegram), controlla il servizio dei lavori in background.",
            ],
        },
        {
            "sintomo": "La scheda di un alert di rete non mostra né IP né nome del dispositivo",
            "perche": "L'evento porta solo il MAC: il riquadro «Il dispositivo» lo cerca in switch, DHCP, Intune, WatchGuard e "
                      "punti rete degli asset. Se nessuna fonte conosce quel MAC (apparati con IP fisso, access point, "
                      "dispositivi mai passati dal DHCP) restano produttore, porta, VLAN e storico, con «non noto».",
            "fare": [
                "Guarda produttore e porta nel riquadro: spesso bastano per capire che apparato è.",
                "Censiscilo come asset con il MAC in un punto rete: da lì in poi nome e IP compaiono in tutte le schede.",
            ],
        },
        {
            "sintomo": "Un alert «Vulnerabilità critica esposta» non ha nessun PC collegato",
            "perche": "la mail di Defender dice solo quanti PC sono esposti; i nomi arrivano dalla lettura «CVE viste da Defender», "
                      "che senza i permessi dell'API WindowsDefenderATP risponde 403.",
            "fare": [
                "In Microsoft Entra, sull'app del portale: Autorizzazioni API › Aggiungi › API usate dall'organizzazione › WindowsDefenderATP › "
                "Autorizzazioni dell'applicazione › Vulnerability.Read.All e Machine.Read.All › Concedi consenso amministratore.",
                "Impostazioni › Fonti dei dati › «CVE viste da Defender» › «Esegui ora», poi «Riverifica» sull'alert.",
            ],
        },
        {
            "sintomo": "Ho rinominato un PC ma in Dispositivi compaiono due righe, o l'asset ha ancora il nome vecchio",
            "perche": "la rinomina si riconosce dal codice della fonte o dall'hardware: con solo un MAC in comune (docking, adattatori) il portale chiede conferma.",
            "fare": [
                "Apri la scheda del PC col nome nuovo: se c'è «Era …?», premi «Conferma rinomina».",
                "Se non c'è: il nome vecchio deve essere sparito da Intune, WatchGuard e AD (un PC vecchio rinominato «EX…» e uno nuovo col suo nome sono una sostituzione). "
                "Le letture girano dopo Intune, WatchGuard e AD (Impostazioni › Fonti dei dati › «Esegui ora»).",
                "Dopo 7 giorni senza nessuna fonte arriva l'avviso «PC non più visto da nessuna fonte» con le macchine dallo stesso hardware.",
            ],
        },
        {
            "sintomo": "Un PC nuovo ha preso la scheda, le CVE o l'asset di quello vecchio",
            "perche": "il portale riconosce i PC dal nome: il PC nuovo con lo stesso nome e IP eredita tutto finché la sostituzione non è confermata.",
            "fare": [
                "Apri la scheda del PC: se c'è «Sembra un PC sostituito», premi «Sì, è stato sostituito…» e scegli asset nuovo e destino del vecchio.",
                "Se il riquadro non c'è: la lettura «PC sostituiti con lo stesso nome» gira ogni ora (Impostazioni › Fonti dei dati › «Esegui ora»). "
                "Serve una prova (seriale diverso in Intune) o due indizi da fonti diverse (MAC in WatchGuard e DHCP); senza Intune né MAC noti dell'asset "
                "si sistema a mano dalla riconciliazione dispositivi IT.",
                "Hai premuto «No, è lo stesso PC» per errore: la proposta non torna per quel seriale o MAC; ricollega a mano dalla scheda dell'asset.",
            ],
        },
        {
            "sintomo": "Una dismissione del Ciclo di vita non si chiude",
            "perche": "manca una voce: Intune, account AD o WatchGuard vedono ancora il PC, oppure non sono registrate cancellazione dei dati e destino.",
            "fare": [
                "Apri la dismissione: accanto a ogni voce c'è cosa la blocca (es. «ancora in Intune: PC123»). Ritira il dispositivo in Intune/Entra, "
                "disabilita l'account computer in AD, rimuovi il PC dalla console WatchGuard: alla lettura successiva (ogni ora) si spunta da sola.",
                "L'account AD si controlla solo dopo la lettura «Account di Active Directory» (ogni 6 ore): prima usa «Fatto a mano».",
                "La voce Entra conta solo dopo la lettura «Dispositivi e chiavi BitLocker di Entra»: se la pagina dice che manca il permesso "
                "Device.Read.All, aggiungilo all'app Graph del portale con consenso amministratore, oppure usa «Fatto a mano».",
                "Lo smaltimento RAEE chiede prima una cancellazione sicura o la distruzione: la sola reinstallazione vale solo per il riuso interno.",
            ],
        },
        {
            "sintomo": "«Chiave BitLocker salvata in Entra» sempre «?» o alert «PC cifrato senza chiave BitLocker in Entra»",
            "perche": "«?»: l'elenco delle chiavi non è ancora letto o manca il permesso Graph BitlockerKey.ReadBasic.All, oppure Intune non dà "
                      "l'ID Entra del PC. Alert: Intune vede il disco cifrato ma in Entra non c'è la chiave del disco di sistema.",
            "fare": [
                "Impostazioni › Fonti dei dati › «Dispositivi e chiavi BitLocker di Entra»: l'esito dice quale permesso manca. Il permesso "
                "legge solo l'elenco delle chiavi, mai il contenuto.",
                "Per l'alert: sul PC, da amministratore, salva la chiave in Entra (es. BackupToAAD-BitLockerKeyProtector, o la policy BitLocker "
                "di Intune con il salvataggio obbligatorio). Alla lettura successiva l'alert si chiude da solo.",
            ],
        },
        {
            "sintomo": "Una dismissione cancellata o smaltita resta aperta con «Verifica di una seconda persona»",
            "perche": "quattro occhi (ISO 27001 A.5.3): chi ha registrato cancellazione o smaltimento non può anche verificarli.",
            "fare": [
                "Un'altra persona con il permesso di configurazione del SOC apre la dismissione, controlla certificato, formulario e checklist "
                "e preme «Ho verificato».",
                "Se in azienda c'è una sola persona che se ne occupa, l'interruttore «Quattro occhi su cancellazione e smaltimento» è in "
                "Impostazioni › Ciclo di vita dei PC.",
                "«Fornitore … nessun contratto registrato»: registra il contratto nella scheda del fornitore (contratto di assistenza o "
                "documento di tipo Contratto) prima di affidargli i dati.",
            ],
        },
        {
            "sintomo": "Restituzioni da fare: c'è una persona che ha già riconsegnato, o ne manca una",
            "perche": "l'elenco nasce dalla data di cessazione nell'anagrafica aziendale e dall'assegnatario dell'asset (utente o nome uguale) o "
                      "dall'utente principale di un dispositivo Intune attivo.",
            "fare": [
                "Già riconsegnato: «Registra la riconsegna» con la data vera; l'asset resta senza assegnatario.",
                "Manca: controlla la data di cessazione in anagrafica e l'assegnatario dell'asset (un nome scritto diversamente non si abbina).",
                "Dispositivo solo in Intune senza asset: collegalo prima all'asset dalla riconciliazione dispositivi IT.",
            ],
        },
        {
            "sintomo": "SOC › Persone vuoto, senza MFA o senza gruppi",
            "perche": "la lettura «Utenti e gruppi Microsoft 365» non è ancora girata o manca un permesso di Microsoft Graph.",
            "fare": [
                "Impostazioni › Fonti dei dati › «Utenti e gruppi Microsoft 365»: l'esito dice quale permesso manca.",
                "Account: User.Read.All. Ultimo accesso e MFA: AuditLog.Read.All (con Entra ID P1). Gruppi: GroupMember.Read.All. "
                "Si aggiungono all'app registrata in Entra con il consenso dell'amministratore.",
                "Le liste di distribuzione dinamiche di Exchange non sono esposte da Graph: non compaiono.",
            ],
        },
        {
            "sintomo": "SOC › Persone senza spazio di casella e OneDrive o senza inoltri",
            "perche": "manca il permesso Reports.Read.All o MailboxSettings.Read, oppure i report di Microsoft 365 nascondono i nomi.",
            "fare": [
                "Impostazioni › Fonti dei dati › «Utenti e gruppi Microsoft 365»: l'esito dice cosa manca.",
                "Spazio: permesso Reports.Read.All; se l'esito dice «i report nascondono i nomi», nell'interfaccia di amministrazione "
                "Microsoft 365 › Impostazioni › Impostazioni organizzazione › Report togli «Mostra nomi utente nascosti nei report».",
                "Inoltri: permesso MailboxSettings.Read. Si leggono solo gli account abilitati con licenza; l'inoltro impostato "
                "dall'amministratore sulla casella non è visibile da Graph.",
            ],
        },
        {
            "sintomo": "Un numero del SOC apre gli alert con date o con «Chiusi (non da gestire)»",
            "perche": "ogni numero apre l'elenco con il periodo e lo stato usati per contarlo.",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
                "Le accettazioni del rischio hanno il filtro «In scadenza (30 giorni)».",
            ],
        },
        {
            "sintomo": "Tanti alert uguali: stesso PC (Endpoint Security «devices blocked»), stesso backup, stessa CVE",
            "fare": [
                "Ora i report via mail aprono un alert solo per PC (Endpoint Security) o per job di backup: le mail successive aggiornano lo stesso alert, con il conteggio dell'ultima mail; nel dettaglio, «Occorrenze» elenca tutte le mail.",
                "Con Impostazioni › «Meno rumore» acceso (di serie) i dispositivi bloccati dalla policy (chiavette USB) non aprono alert: il conteggio per PC è in Dispositivi › Elenco, riquadro «Dispositivi bloccati dalla policy»; alert solo sopra la soglia scelta. Le minacce vere aprono sempre l'alert.",
                "CVE oltre il termine: un alert per PC con le CVE nella timeline, oppure una riga nella timeline dell'alert «PC con versione vulnerabile» se c'è già; ogni CVE corretta lascia «CVE rientrata nel termine» e l'alert si chiude da solo quando non ne resta nessuna. Backup: il titolo conta gli esiti negativi del job finché l'alert è aperto.",
                "Un backup completato dopo i fallimenti chiude l'alert del suo job da solo, anche se è un nuovo tentativo («Job (Retry 2)»). Le mail di Veeam sul malware nei backup aprono un solo alert alto «Veeam: malware nei backup», separato dai job.",
                "Modifiche di Entra fatte da amministratori del portale o dagli autori fidati scritti in «Meno rumore»: niente alert, restano negli eventi.",
                "Alert senza nuove occorrenze da 30 giorni (impostabile): proposta «Risolto» da confermare in Segnalazioni › Proposte AI.",
                "«Vulnerabilità critica esposta CVE-…» (mail di Defender) non si apre se la CVE è già seguita PC per PC dall'inventario («Oltre il termine di correzione», «PC con versione vulnerabile»); se era già aperta, il ciclo del SOC la chiude come doppione, con il rimando all'alert dell'inventario.",
                "Per i doppioni aperti prima di questa regola: python manage.py security_unisci_doppioni (prova, mostra cosa farebbe), poi con --apply. Chiude il rumore già aperto (blocchi USB, «oltre il termine» di CVE già seguite, Entra di autori fidati: stato «Chiuso» con il motivo), tiene l'alert più recente di ogni PC, job o CVE e chiude gli altri come «Unito all'alert #…». Con --rinomina-fonte \"VECCHIO\" \"NUOVO\" rinomina anche una fonte mail (es. una casella che si chiama come una persona).",
            ],
        },
        {
            "sintomo": "Accessi VPN: lo stesso accesso compare due volte, a un'ora di distanza",
            "fare": [
                "Succede quando WatchGuard Cloud manda due report programmati dello stesso giorno, uno in ora italiana e uno in UTC. Il portale ricava il fuso di ogni report dal periodo scritto nella mail («Reports for Fireboxes … from … to …») e salva l'accesso una volta sola, all'ora vera.",
                "Per lo storico salvato prima della correzione: python manage.py vpn_riallinea_fuso (prova a vuoto, mostra i doppioni) e poi con --apply; ricalcola anche i KPI VPN dei giorni toccati.",
                "Se basta un report solo, eliminare in WatchGuard Cloud il report programmato in più.",
            ],
        },
        {
            "sintomo": "Il numero sul filtro è più alto delle righe dell'elenco",
            "fare": [
                "L'elenco di Segnalazioni mostra le 300 più recenti per tipo (1500 se ne scegli uno solo) e, quando taglia, lo dice con l'avviso «Elenco tagliato: mostrate N di M»; i numeri dei filtri (calcolati con lo stato, la gravità e la ricerca scelti), «Solo urgenti» e la barra di stato contano tutto. Usa ricerca o gravità per restringere, o «Scarica CSV» per averle tutte. Alert, Ticket e Registro incidenti non tagliano: cento righe per pagina, con i numeri di pagina in fondo.",
                "Proposte AI conta gli alert «da decidere» (senza rimandati e silenziati): può essere più basso degli alert aperti di Segnalazioni.",
                '«PC con backup ko» guarda gli ultimi 90 giorni: un PC i cui backup si sono fermati da settimane resta tra i ko.',
                '«Scadenze NIS2/GDPR» comprende anche gli incidenti chiusi con una notifica di legge ancora dovuta.',
            ],
        },
        {
            "sintomo": "Librerie del portale: la lettura è in errore «OSV non raggiungibile»",
            "fare": [
                "Il server del portale deve poter aprire https://api.osv.dev (porta 443): verificare firewall e proxy (variabile HTTPS_PROXY dell'utente del qcluster).",
                "Poi Impostazioni › «Fonti dei dati» › «Librerie Python del portale (OSV)» › «Esegui ora».",
            ],
        },
        {
            "sintomo": "Librerie del portale: ho aggiornato requirements.txt ma la vulnerabilità resta aperta",
            "fare": [
                "Il controllo guarda le librerie installate, non il file: in produzione pip install -r requirements.txt nel venv del portale, poi riavvio di sito e qcluster.",
                "Al controllo successivo (06:50 o «Esegui ora») la vulnerabilità passa fra le risolte e l'alert si chiude.",
            ],
        },
        {
            "sintomo": "Patch e protezione: una patch .NET, SQL Server o Office non dice «Compresa in» anche se ce n'è una più recente",
            "fare": [
                "Per queste serve il Security Update Guide di Microsoft: Impostazioni › «WatchGuard Endpoint Security (API)», interruttore «Cerca le patch comprese in una più recente (Microsoft)» acceso.",
                "Il server deve poter uscire su HTTPS verso api.msrc.microsoft.com; l'esito è in «Fonti dei dati» › WatchGuard (voce «msrc»).",
                "La KB nel nome arriva alla lettura delle patch successiva (06:10 e 13:10). Gli aggiornamenti fuori ciclo non di sicurezza non sono nel Security Update Guide: per Windows vale il build nel nome.",
                "Si leggono al massimo 2 documenti mensili per giro (pesano decine di MB): alla prima accensione servono alcuni giri per l'ultimo anno; l'esito dice «documenti_rimandati».",
            ],
        },
        {
            "sintomo": "Fonti dei dati › WatchGuard: un passo è in errore «Lettura troncata» o «elenco … vuoto»",
            "fare": [
                "È voluto: se WatchGuard non restituisce tutte le pagine, o restituisce un elenco vuoto quando PC o patch sono già nel portale, il passo si salta e nessun PC viene segnato come sparito né alcuna patch chiusa. Al giro successivo (06:10 e 13:10) o con «Esegui ora» si riprova.",
                "Se l'errore parla del proxy (407, «il proxy del server ha rifiutato», «certificato HTTPS non attendibile») o dice «La risposta non arriva dall'API di WatchGuard»: il proxy del server blocca o ispeziona *.cloud.watchguard.com; serve un'eccezione sul proxy, le credenziali API non c'entrano.",
            ],
        },
        {
            "sintomo": "CVE: le letture NVD dicono «NVD ha risposto 404 (o 403) con l'API key impostata»",
            "fare": [
                "La API key NVD salvata non è valida o è stata revocata: nella pagina «Software e CPE», riquadro «API key NVD», incolla quella della mail di NVD (è un codice come 1a2b3c4d-1a2b-1a2b-1a2b-1a2b3c4d5e6f) oppure «Rimuovi la key» per leggere senza chiave, più lentamente.",
                "Una CVE la cui lettura va in errore si riprova dopo 24 ore, così non toglie posto alle altre a ogni giro.",
            ],
        },
        {
            "sintomo": "«Proposte AI» è vuota, oppure l'AI non chiude mai da sola un tipo di alert",
            "fare": [
                "Le proposte arrivano per gli alert aperti da almeno 2 ore (impostazione «Attesa prima di proporre»); un alert si riesamina solo quando arriva un report nuovo o una decisione nuova.",
                "In Impostazioni › Fonti dei dati › «Proposte di chiusura dell'AI» c'è l'esito di ogni giro: «AI locale non raggiungibile» vuol dire Ollama spento o modello non caricato.",
                "Chiude da sola solo dopo 5 conferme di fila per quel tipo di alert ed esito (tabella «Cosa ha imparato»), con confidenza almeno 80%, mai per alert critici, minacce o CVE sfruttate. Una proposta scartata o un alert riaperto azzerano il conteggio.",
            ],
        },
        {
            "sintomo": "La casella «Cerca anche sul web» non c'è, oppure la risposta dice «Nessuna pagina utile letta»",
            "fare": [
                "La casella compare solo con Impostazioni › «Ricerca sul web per l'AI» › «Permetti all'AI di consultare le fonti ufficiali sul web» acceso.",
                "«Nessuna pagina utile letta»: il server del portale deve poter uscire su HTTPS (porta 443) verso i siti ammessi (nvd.nist.gov, support.microsoft.com, cisa.gov…); verificare firewall e proxy. Il registro AI del SOC riporta l'errore per sito (azione «web_pagina»).",
                "«Nessun identificativo pubblico»: l'alert non contiene codici CVE, KB o d'errore, quindi il web non viene consultato. Per cercare codici d'errore ed Event ID serve il motore di ricerca interno (campo SearXNG in Impostazioni).",
            ],
        },
        {
            "sintomo": "Tempi delle patch: il grafico «Patch mancanti a fine settimana» è vuoto o parte da poco",
            "fare": [
                "La fotografia si scrive a ogni lettura delle patch WatchGuard (06:10 e 13:10): prima dell'installazione della funzione non c'è.",
                "Se resta vuoto: Impostazioni › «WatchGuard Endpoint Security (API)», interruttore «Leggi le patch mancanti» acceso, poi «Fonti dei dati» › WatchGuard › «Esegui ora».",
            ],
        },
        {
            "sintomo": "Un incidente mostra «Riesame mancante» o arrivano promemoria sul riesame",
            "fare": [
                "Apri la scheda dell'incidente e compila «Lezioni apprese»: basta la causa per togliere l'avviso.",
                "Aggiungi le azioni correttive con responsabile e scadenza e segnale fatte quando concluse: le scadute mandano un promemoria.",
            ],
        },
        {
            "sintomo": "Un'evidenza risulta «Alterata»",
            "fare": [
                "Il contenuto non corrisponde più all'impronta calcolata alla nascita: guarda la catena di custodia nell'esportazione per capire chi l'ha toccata.",
                "Non si ripara da sola: segnalala a chi gestisce il SOC; se le prove servono a un'indagine è un fatto da registrare come incidente.",
            ],
        },
        {
            "sintomo": "Sembra che il SOC non legga più niente (alert, backup, CVE fermi)",
            "fare": [
                "Apri Impostazioni › Fonti dei dati › «Battito del SOC»: in alto lo stato della coda dei lavori (qcluster).",
                "«Il qcluster sembra fermo»: riavvia il servizio dei lavori in background sul server del portale; dopo pochi minuti la mappa torna verde.",
                "Coda regolare ma una lettura «In ritardo» o rossa: aprila in «Fonti dei dati», premi «Esegui ora» e leggi l'errore.",
                "«Schedule non registrato»: dopo un aggiornamento manca setup_q_schedules sul server.",
            ],
        },
        {
            "sintomo": "Registro accessi: «Raccoglitore fermo» o una fonte in errore",
            "fare": [
                "Raccoglitore fermo: sul server del portale avvia il task «RegistroLog_<ambiente>» (cartella PortaleNovicrom dell'Utilità di pianificazione; log in logs/registro_log.log).",
                "«Accesso negato al registro eventi»: l'account del raccoglitore non è nel gruppo «Event Log Readers» del server. "
                "Se compare solo nella «Prova», guardare l'ultima riga: la prova usa l'account del portale (app pool di IIS), "
                "il raccoglitore quello del suo servizio; fa fede lo stato della fonte a raccolta accesa.",
                "«Server non raggiungibile per la lettura remota (RPC)»: regola firewall «Gestione remota registro eventi» sul server.",
                "Syslog muto: porta 514 non aperta nel firewall di Windows del server del portale o IP dell'apparato diverso da quello della fonte.",
                "Ogni periodo senza raccolta resta tra le interruzioni (Conformità › Archivio e sigilli): scrivi la giustificazione.",
            ],
        },
        {
            "sintomo": "Registro accessi: «accesso negato» o la voce non c'è nel menu",
            "perche": "manca l'azione «Consultare il registro accessi»: leggere il SOC non basta.",
            "fare": [
                "Ruoli e permessi › Security Center: accendere «Consultare il registro accessi» per il ruolo, poi «Sincronizza i permessi delle pagine».",
                "Le richieste AJAX senza permesso rispondono JSON 403. Indagini, archivio, impostazioni e lettera di nomina restano a chi configura il SOC.",
            ],
        },
        {
            "sintomo": "Registro accessi: «Sigilli nuovi: Senza chiave» o un giorno «non integro»",
            "fare": [
                "Senza chiave: scrivere REGISTRO_LOG_CHIAVE_SIGILLO nel config/.env del server e riavviare portale e raccoglitore.",
                "Non integro dopo un sigillo con chiave: la chiave è sparita o il giorno è stato rifatto senza; confrontare con la ricevuta "
                "settimanale e con la seconda copia prima di toccare qualcosa.",
            ],
        },
        {
            "sintomo": "Registro accessi: seconda copia «esiste già con un contenuto diverso: non sovrascritto»",
            "perche": "nella cartella di copia c'è già un file con lo stesso nome e contenuto diverso: il portale non lo sovrascrive mai.",
            "fare": [
                "Capire chi l'ha cambiato e confrontare l'impronta con il sigillo e la ricevuta settimanale.",
                "Solo dopo spostare a parte il file sbagliato e premere «Copia ora» in Spazio e manutenzione.",
            ],
        },
        {
            "sintomo": "Registro accessi: ricevuta o report «nessun destinatario valido», o report «file tolto»",
            "fare": [
                "«Non inviata/Non inviato: nessun destinatario valido»: indirizzi vuoti, non validi o di amministratori di sistema "
                "(anche la loro casella personale). Scegliere direzione, DPO o RDD.",
                "«file tolto» (o 404 sul download): il file è oltre la conservazione del flusso da cui nasce; resta l'impronta. Rifare il report.",
            ],
        },
        {
            "sintomo": "La lettura «Proposte AI su CPE ed esiti» non riesce o non propone nulla",
            "fare": [
                "«AI locale non raggiungibile» o «modello non caricato»: il server Ollama è spento o il modello non c'è. Setup Wizard › Assistente AI › verifica; Centrale di comando.",
                "«Risposte scartate» alte: l'AI ha proposto CPE fuori dai candidati o versioni non presenti nei dati; abbassa con cautela la «Confidenza minima» solo se le motivazioni che vedi sono buone.",
                "Nessun caso esaminato: i software in «Da decidere» hanno già una proposta aperta o rifiutata con gli stessi dati; decidi quelle aperte o aspetta nuove CVE/inventari.",
                "Un software senza CPE candidati o con inventario più vecchio di 30 giorni non viene chiesto all'AI: serve un inventario nuovo o una decisione a mano.",
            ],
        },
        {
            "sintomo": "Una lettura resta «In coda» o diventa «Interrotta»",
            "fare": [
                "Il giro aspetta il servizio dei lavori in background (qcluster): se resta in coda il servizio è fermo.",
                "Amministrazione › Monitoring: controlla qcluster e riavvialo; poi rilancia «Esegui ora» dalla scheda.",
            ],
        },
        {
            "sintomo": "«Prova la connessione» a WatchGuard non riesce",
            "fare": [
                "«Access ID o password non validi»: ricopiali da Managed Access (attenzione a quelli di sola lettura vs lettura/scrittura).",
                "401/403 sulle letture: l'API Key non è quella dell'account o l'account non ha Endpoint Security.",
                "404: l'ID account è sbagliato (My Account, formato ACC-… o WGC-…). L'URL API deve essere quello della regione dell'account.",
                "Errore di rete: il server del portale deve raggiungere https://api.<regione>.cloud.watchguard.com (porta 443).",
            ],
        },
        {
            "sintomo": "Il Security Center non mostra dati recenti",
            "fare": [
                "Nella Panoramica guarda la «freschezza» di ogni area: quale fonte è ferma?",
                "«Caselle mail»: prova l'anteprima della casella di quella fonte.",
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla «security_caselle» (caselle mail) e «security_cycle» (Defender, Entra, Veeam, regole).",
                "Se la lettura della casella dà 401/403 il segreto dell'app Graph è scaduto: rinnovalo su Entra ID e aggiornalo dal Setup Wizard.",
                "Altri casi: capitolo «Risoluzione problemi» della guida completa.",
            ],
        },
        {
            "sintomo": "Alert «Accesso al portale non riconosciuto»",
            "fare": [
                "La persona ha premuto «Non ero io» su un accesso da un dispositivo nuovo: la sessione di quel dispositivo è già chiusa.",
                "Verifica che abbia cambiato la password; se l'account è AD, controlla anche gli accessi in Entra (stesso IP).",
                "Gli accessi da dispositivi nuovi senza segnalazione restano eventi della sorgente «Portale · accessi» (KPI), senza alert.",
            ],
        },
        {
            "sintomo": "Alert dalla sorgente «Portale · accessi» (PIN bloccato, accesso bloccato, sessione da un altro PC, 2FA bloccata)",
            "fare": [
                "«PIN di una postazione condivisa bloccato»: cinque PIN sbagliati di fila sul PC condiviso. Chiedi alla persona se era lei; "
                "il PIN si sblocca solo con uno nuovo (dalla postazione con la sua password, o «Azzera PIN» in admin-portale → Postazioni condivise).",
                "«Sessione di una postazione condivisa usata da un altro PC»: la sessione è già chiusa. Nel titolo c'è l'IP da cui è arrivata: "
                "se non è un PC aziendale noto, tratta l'account del PC condiviso come compromesso (cambio password).",
                "«Accesso al portale bloccato per troppe password sbagliate»: blocco di un'ora per quel nome utente da quell'IP "
                "(si toglie da Amministrazione → «Accessi bloccati»). "
                "Tanti blocchi da IP diversi o su molti nomi = tentativo a tappeto.",
                "«Verifica in due passaggi bloccata»: la password era giusta, il codice no. Se non era la persona, la password è nota a qualcun altro.",
                "Ogni tipo si può lasciare solo come evento (KPI) spegnendo il suo interruttore in Impostazioni → «Eventi di sicurezza del portale».",
            ],
        },
        {
            "sintomo": "Alert «Accesso a Microsoft 365 da un Paese non ammesso»",
            "fare": [
                "Apri l'accesso in Entra (Utenti › Log di accesso) con l'IP indicato nell'alert e chiedi alla persona se era lei (viaggio, VPN).",
                "Se non era lei: cambia la password, revoca le sessioni e verifica i metodi MFA dell'account.",
                "Paesi frequenti e legittimi: aggiungili in Impostazioni › «Paesi ammessi» (es. IT, CH).",
            ],
        },
        {
            "sintomo": "Alert «Accesso con un protocollo vecchio (senza MFA)»",
            "fare": [
                "Un programma o un dispositivo usa IMAP, POP, SMTP autenticato o ActiveSync: questi protocolli non chiedono l'MFA.",
                "Individua il programma (stampante/scanner che manda mail, vecchio client di posta) e passalo a un metodo moderno.",
                "Quando non serve più, blocca l'autenticazione legacy con l'accesso condizionale in Entra.",
            ],
        },
        {
            "sintomo": "Alert «Account Microsoft 365 attivo di un ex dipendente»",
            "fare": [
                "La persona ha una data di cessazione passata in anagrafica ma il suo account Microsoft 365 è ancora abilitato.",
                "Disattiva l'account in Active Directory (o in Entra): al controllo successivo, entro 6 ore, l'alert si chiude da solo.",
                "Se la persona è ancora in forza, correggi la data di cessazione in Anagrafica: l'alert va chiuso a mano.",
                "Elenco completo: Amministrazione › Ruoli e permessi › «Account Microsoft 365».",
            ],
        },
        {
            "sintomo": "Gli alert di Microsoft Defender non arrivano nel SOC",
            "fare": [
                "Impostazioni › «Alert di Microsoft Defender»: «Leggi gli alert di Defender» deve essere acceso.",
                "Dal terminale: manage.py defender_alerts mostra l'esito dell'ultimo giro. «Graph ha risposto 403» = manca il permesso "
                "SecurityAlert.Read.All (o il consenso amministratore) sull'app del portale in Entra ID; «ha risposto 401» = token "
                "rifiutato: segreto dell'app scaduto o sbagliato, oppure l'orologio del server fuori sincronia.",
                "«alert_troncati» nell'esito: in un giro sono arrivati più alert del limite; il giro dopo riparte dall'ultimo letto, "
                "nessuno si perde.",
                "Software o vulnerabilità di Defender con «lettura troncata» nell'esito: Defender ha più pagine del limite e il giro "
                "non ha toccato i dati (niente «non più rilevato», niente CVE cancellate); succede solo con inventari molto grandi.",
                "Arriva l'evento ma non l'alert: la severità è sotto la «Severità minima per l'alert» (l'evento resta nei KPI).",
            ],
        },
        {
            "sintomo": "Il riquadro «Lettura diretta da Veeam» della pagina Backup dice «errore»",
            "fare": [
                "Il messaggio sotto il titolo dice cosa non va; Impostazioni › «Credenziali API Veeam» › «Prova la connessione» lo ripete.",
                "«Server Veeam non raggiungibile»: controlla l'indirizzo nelle credenziali e che dal server del portale la porta 9419 sia aperta.",
                "«Non c'è l'API REST di Veeam Backup & Replication (404)»: l'indirizzo risponde ma non è l'API giusta. Va scritto solo https://<server>:9419, senza /api o altri percorsi; la porta 9398 è Enterprise Manager, non va bene. Se il messaggio aggiunge «la risposta non arriva dall'API di Veeam», a quell'indirizzo risponde un altro servizio (per esempio IIS): l'indirizzo o la porta sono sbagliati. Se l'indirizzo è giusto, sul server Veeam controlla che il servizio «Veeam Backup Server RESTful API» sia avviato. Il portale chiama Veeam direttamente, senza passare dal proxy di HTTPS_PROXY.",
                "«Veeam non accetta la versione API»: nelle credenziali scrivi la versione che il server supporta (la mostra la pagina Swagger, https://<server>:9419/swagger).",
                "«Certificato del server Veeam non attendibile»: se Veeam usa il suo certificato autofirmato (il caso di serie) premi «Fidati del certificato del server» e confronta l'identificazione personale (SHA-1) mostrata con quella del certificato sul server Veeam; se è firmato dalla CA interna, incolla il certificato della CA (formato PEM). Il messaggio dice il motivo: nome diverso da quello dell'indirizzo, scaduto, non firmato dal certificato incollato. «Il certificato del server Veeam è cambiato»: rinnovato o sostituito in Veeam; se è normale, premi di nuovo «Fidati del certificato del server».",
                "«Veeam ha rifiutato l'accesso»: utente o password sbagliati, oppure l'utente non ha il ruolo «Veeam Backup Viewer».",
            ],
        },
        {
            "sintomo": "Alert «Repository di backup quasi pieno»",
            "fare": [
                "Lo spazio libero del repository Veeam è sotto la soglia scelta in Impostazioni (default 15%).",
                "Libera spazio (retention più corta, vecchi punti di ripristino, spostamento su un altro repository) o aumentalo.",
                "L'alert si chiude da solo al primo giro in cui lo spazio libero torna sopra la soglia.",
            ],
        },
        {
            "sintomo": "Un parser è segnato «Letture da verificare» o un report ha cifre a zero",
            "perche": "Il parser riconosce il report ma non trova più un dato necessario: di solito il fornitore ha cambiato il formato della mail o del PDF.",
            "fare": [
                "Configurazione › Parser › «Prova i parser»: incolla la mail o carica il file recente.",
                "Nel riquadro «Cosa ha letto» i campi con «Manca» sono quelli che non trova più: segnalali con un esempio (dati anonimizzati).",
                "Finché non è corretto, un dato illeggibile non chiude da solo nessun alert e non conta come «tutto ok».",
                "Con la «Lettura assistita dall'AI» accesa (Impostazioni del Security Center) accanto a queste letture compare "
                "la proposta dell'AI: utile per capire cosa è cambiato, ma va confrontata con il documento.",
            ],
        },
    ],
}
