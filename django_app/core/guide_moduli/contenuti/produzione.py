"""Centro guide: Controllo dimensionale (OP e documenti di produzione)."""

GUIDA = {
    "slug": "produzione",
    "titolo": "Controllo dimensionale",
    "area": "Produzione e operations",
    "sintesi": "Ogni P/N con i suoi OP e i suoi FAI; ogni OP con documenti di produzione, programmi CAM e CMM e anomalie.",
    "parole": "ctrl+k cerca op ordine di produzione ordini documenti di produzione fai programmi cam cmm ciclo disegno dip "
              "piano di controllo certificato materiale collaudo conformità coc anomalie p/n part number articolo scheda p/n",
    "url": "produzione:elenco",
    "prefissi": ("/produzione/",),
    "dettaglio": [
        ("Guida Controllo dimensionale", "produzione:guida"),
    ],
    "uso": [
        {
            "id": "elenco",
            "titolo": "Elenco degli OP",
            "blocchi": [
                ("p", "«Controllo dimensionale» nel menu Produzione. Gli OP sono quelli di Gestione anomalie, letti e non "
                      "copiati, dal più recente. Per ogni OP: P/N, capocommessa, CAR, stato e quanti documenti, FAI e "
                      "anomalie aperte ha. Cerca per OP, P/N, capocommessa o CAR, filtra per stato."),
                ("p", "Sotto ci sono gli OP letti solo nei report CMM (dal 2016), con l'etichetta «da report CMM»: storico e informazioni "
                      "(pezzi, report, quote fuori), senza stato, documenti e anomalie. Restano solo qui: in Gestione anomalie ci sono "
                      "soltanto gli OP aperti dal portale. Filtri «Del portale» e «Solo da report CMM»."),
                ("p", "«+ Nuovo OP» apre un pannello a lato (causale, anno, numero, P/N, fase, capocommessa, CAR, collaudo "
                      "di benestare, note): stesse regole di Gestione anomalie, titolo causale/anno/numero non ripetibile. "
                      "Lo stesso pannello si apre dalla scheda FAI e mette l'OP creato nel campo OP."),
            ],
        },
        {
            "id": "pn",
            "titolo": "P/N",
            "blocchi": [
                ("p", "Il P/N è l'articolo principale: ha più OP e i FAI sono suoi, non del singolo OP. La pagina «P/N» "
                      "è l'ingresso: tre riquadri («P/N da guardare», «Quote da guardare», «Anomalie da aprire») e la tabella di tutti i "
                      "P/N (OP, KICK-OFF, cartelle Collaudo) con salute, ultime 12 settimane, rischio, OP, anomalie e FAI. Si apre su "
                      "«Da guardare»; «Tutti» per gli altri. «Cerca» trova anche per cliente, descrizione od OP. Clic sul P/N: quote e pezzo in 3D."),
                ("p", "Nella scheda del P/N «Anagrafica» apre il pannello con descrizione, cliente, disegno, revisione, "
                      "materiale, famiglia, stato e note (permesso «Anagrafica P/N»)."),
                ("p", "La scheda del P/N (indirizzo fisso /produzione/pn/<P/N>/) ha in alto la striscia del percorso "
                      "(KICK-OFF, programmi CAM e CMM, FAI, OP) e sotto le sezioni Panoramica («Da sistemare sul P/N», pezzi "
                      "misurati per mese, «Quote CMM da guardare, per programma» in matrice quota × programma, OP), OP, Report CMM, Programmi e FAI."),
            ],
        },
        {
            "id": "percorso",
            "titolo": "Il percorso dell'OP",
            "blocchi": [
                ("p", "La scheda segue cinque passi: KICK-OFF del P/N, programmi CAM e CMM, documenti di produzione, FAI, "
                      "anomalie. Ognuno è «Fatto», «Da fare», «In attesa» o «Da gestire» e ha un solo pulsante con l'azione "
                      "già compilata (Nuovo KICK-OFF col P/N, Aggiungi documento, Nuovo FAI con OP e P/N…). Il passo «FAI del P/N» guarda "
                      "il FAI più recente del P/N, anche se fatto su un altro OP. «Prossimo passo» "
                      "in cima dice da dove ripartire; a fine giro compare «Percorso completo»."),
                ("p", "Nell'elenco «Da sistemare» filtra gli OP con anomalie aperte, senza documenti o senza FAI, e «Manca» "
                      "nelle colonne porta al passo giusto della scheda."),
            ],
        },
        {
            "id": "scheda",
            "titolo": "La scheda dell'OP",
            "blocchi": [
                ("ul", [
                    "In alto i numeri dell'OP e la striscia del percorso (KICK-OFF, programmi, documenti, FAI, anomalie).",
                    "«Pezzi»: matrice pezzi × fasi (una riga per S/N, una colonna per programma CMM; OK, al limite, "
                    "fuori, non misurato, ↻ rimisurato; clic = report) e «Cosa è successo».",
                    "«Report CMM»: i report dell'OP, da spuntare per il confronto.",
                    "«Quote e segnalazioni»: tutte le quote dei report dell'OP pezzo per pezzo, sotto la descrizione scritta nel report (si cerca per quota o descrizione), con l'anomalia che le segnala "
                    "già o «Da segnalare»; colonna «ID» col simbolo della caratteristica; clic sulla riga = analisi della quota a "
                    "lato; spunte + «Segnala anomalia» nella barra in basso. Le stesse spunte sono nel report CMM.",
                    "«Documenti»: cicli, disegni, DIP, piani di controllo, certificati, rapporti di collaudo e "
                    "gli altri tipi decisi in Impostazioni, con revisione, data e cartella di rete. «Aggiungi documento», "
                    "«Modifica», «Elimina».",
                    "«FAI»: dal Registro FAI, gli ultimi dieci del P/N con il loro OP; «+ Nuovo FAI del P/N».",
                    "«Programmi»: dalle righe del KICK-OFF dello stesso P/N.",
                    "«SMO» (scheda P/N): le schede modifica lavorazione dell'articolo con «+ Nuova SMO»; in Analisi quote le SMO "
                    "eseguite sono linee sul grafico e «Apri una SMO su questa quota» ne crea una collegata.",
                ]),
                ("p", "Nel Registro FAI il campo OP propone gli OP dello stesso elenco e il nome dell'OP porta a questa scheda."),
            ],
        },
        {
            "id": "quote",
            "titolo": "Analisi quote dai report CMM",
            "blocchi": [
                ("p", "I report CMM in PDF della cartella Collaudo si leggono da soli ogni ora. Dalla scheda del P/N, "
                      "«Analisi quote»: filtri per programma, «Insieme a» (altri programmi dello stesso P/N, anche con «Unisci le quote uguali»), periodo, OP e S/N da evidenziare; elenco delle quote con "
                      "filtri (andate fuori, sotto obiettivo, vicine al limite, da verificare) e ordinamenti; quattro viste: "
                      "Quota (statistiche Cp/Cpk, grafico con zona di tolleranza, zoom, distribuzione, tabella), Mappa "
                      "(tutte le quote × tutti i report, colore = tolleranza usata), Confronto (fino a 6 quote in % "
                      "della tolleranza) e Pezzo (tutte le quote di un S/N, confrontabile con un altro). Menu «Esporta»: PDF "
                      "di capacità e CSV con i filtri attivi; in «Altri filtri» OP, report, misure ed esclusi; l'indirizzo conserva la vista. Anche i valori senza tolleranze del report "
                      "(coordinate di una posizione, «… Pos P5.Y») si registrano: «senza toll.», solo andamento, mai fuori. "
                      "Di una quota ricalcolata vale il valore stampato; restano fuori le righe con due valori visibili uno sopra l'altro."),
                ("p", "Il pulsante «Pezzo in 3D» apre il pezzo del P/N in una colonna accanto al grafico: insieme i programmi fatti sullo stesso modello, si parte da quello "
                      "dell'ultimo report; clic su un segno = grafico della quota; «Espandi» lo apre grande, «Riduci» torna alla colonna, «Chiudi» lo toglie. Il pulsante «Distribuzione» mostra l'istogramma al posto dell'andamento. Il modello del pezzo dal programma CALYPSO nella cartella Collaudo, con "
                      "un segno sulle quote CMM la cui caratteristica ha una posizione verificata sul modello (foro, faccia, "
                      "asse di un cilindro o piano di mezzo fra due facce presenti davvero), colorato dallo stato della quota; "
                      "le altre sono elencate a parte. Segue il filtro e la ricerca della pagina; i segni vicini si raggruppano "
                      "(«+N», clic per avvicinarsi); la casella «Ballon o quota…» trova un elemento; clic su uno stato della "
                      "legenda = nascondi/mostra; dalla scheda di una quota, «Vedi sul 3D» apre il suo elemento. I comandi sono "
                      "nella barra a icone dentro il 3D («?» = elenco dei comandi e dei tasti); il cubo in alto a destra cambia vista; «◀ fuori ▶» passa fra le quote fuori; "
                      "clic su un foro o una faccia = la sua quota, tasto destro = menu (taglia qui, misura da qui, segnala anomalia); doppio clic = avvicina quel punto; «Trasparente» mostra i segni dietro e dentro il pezzo. Clic su un segno: per ogni quota "
                      "l'ultimo valore con i limiti e il mini-andamento. Sotto, per ogni quota non sul modello, il motivo. "
                      "Il 3D usa tutta la larghezza; «Schermo intero» (Esc per uscire). Cercando un ballon la vista si mette "
                      "davanti al foro o alla faccia, un po' di sbieco. I modelli grandi si preparano in background; in P/N › «Altro» "
                      "la voce «Modelli 3D in background» mostra lo stato dei lavori. «Colori: pezzo» colora i segni col "
                      "valore di un S/N (dentro, oltre l'80% della tolleranza, fuori, non misurata); «Taglio» X/Y/Z apre il "
                      "pezzo con un piano; «Immagine» scarica la vista in PNG; l'elenco «Sul modello» a destra ordina i segni "
                      "dal più grave (passaci sopra = si accende, clic = ci vai). ◀ ▶ e «Scorri» passano da un pezzo "
                      "all'altro; «Misura» dà la distanza fra due punti o due ballon; «Link» copia l'indirizzo della vista. "
                      "«Colori: differenza fra due pezzi» (A → B) e «un OP contro gli altri» mostrano cosa è cambiato; "
                      "«Segnala anomalia» nella scheda dell'elemento apre la segnalazione con le quote già scelte. "
                      "Programma CALYPSO fatto senza CAD: «Schema degli elementi», cioè fori, facce e punti nelle posizioni "
                      "nominali del programma, senza il pezzo."),
                ("p", "Scheda «Disegno» (anteprima): il disegno ballonato del P/N con un cerchio sui numeri delle quote CMM, "
                      "colorato dallo stato della quota nel programma scelto; clic = le quote con quel numero. I ballon li mette "
                      "il portale da solo: testo del PDF dentro un cerchio, oppure sulle scansioni due letture uguali dell'AI "
                      "interna con il numero in un punto solo, o il lettore dei ballon Novicrom e l'AI d'accordo. I numeri non trovati sono in «Non sul disegno» e aprono la "
                      "quota sul 3D. Chi gestisce le quote CMM può solo correggere («Sposta», «Togli dal disegno»)."),
                ("p", "Filtri anche per misure (ultima per S/N o tutte), report scelti a mano ed esclusi. Segnali "
                      "di controllo (oltre 3σ, 9 dallo stesso "
                      "lato, 6 in salita/discesa), eventi (cambio revisione, note), bandierine delle anomalie, quote unite fra "
                      "programmi, «PDF di capacità». La pagina «P/N» ha la mappa (P/N × ultime 12 settimane, in ogni casella "
                      "report con quote fuori su report misurati, clic = i report di quella settimana) e le «Quote da guardare» "
                      "di tutti i P/N; Impostazioni › «Avvisi delle quote CMM» sceglie chi riceve gli avvisi."),
                ("p", "Pagina della quota (da Qualità CMM, da «Quote da guardare» e dal dettaglio di un report): indirizzo "
                      "stabile, l'analisi interattiva di Analisi quote su quella sola quota (filtri, zoom, note, unioni, PDF), "
                      "limiti di controllo fissi dalla base di 25 pezzi (rifatta da un pezzo scelto con «Limiti da …»), "
                      "stato del processo (stabile, media "
                      "spostata), barre per OP; se la tolleranza è cambiata gli indici contano solo i pezzi con "
                      "quella di oggi."),
                ("p", "Statistica di processo, uguale in tutte le pagine: Cpk (macchina, σ di breve periodo) e Ppk (processo, σ "
                      "totale), verdetto sul peggiore dei due contro 1,33 e 1,00 (sotto 25 pezzi «pochi dati»), finestra a scelta "
                      "(ultimi 30, 50 o 100 pezzi, predefinita 50), intervallo al 95% accanto al verdetto, pezzi in ordine di giorno "
                      "e ora del file, metodo dei "
                      "percentili per forma e posizione, rischio che il prossimo pezzo esca, limiti di controllo, regole di Nelson "
                      "ed EWMA, punto in cui il processo è cambiato, quote che si muovono insieme, confronto fra OP, quanta "
                      "tolleranza consuma la misura (dalle rimisure). Pagina «P/N»: «Salute» 0-100, «Anomalie da aprire» (solo report "
                      "degli ultimi 30 giorni), «Stessa caratteristica su P/N diversi»."),
                ("p", "Scheda del P/N, sezione «Qualità CMM»: programmi e quote dalla peggiore per Cpk, carta di controllo "
                      "degli ultimi 30 pezzi con distribuzione, Cpk, Cp, media, σ, fuori e una «Lettura» scritta dai "
                      "numeri; «Tabella Cpk» con tutte le quote."),
                ("p", "Il report di un S/N è un protocollo: timbro «Esito» (NOK, DA VERIFICARE, OK, ESCLUSO), quote per "
                      "gruppo a sinistra, tabella con deviazione, grafico (tolleranza, fascia all'80%, barra verde/gialla/rossa), "
                      "«Fuori di» e «Usata», dettaglio della quota a destra con l'andamento sugli ultimi 30 pezzi (frecce ↑ ↓ "
                      "per scorrere); ogni colonna si ordina (clic sul nome) e si filtra (imbuto: testo, tipo, «Da»/«A» per i "
                      "numeri), «Togli filtri e ordine» riporta al report; «Unisci altri programmi» mette in un solo protocollo gli altri programmi dello stesso S/N; filtri Fuori, Al limite, Cambiate dal pezzo prima; «‹ S/N / S/N ›», «Compatta», «PDF "
                      "originale», «Segnala anomalia» con il pannello «📄 Dal report CMM (PDF)» già pronto."),
                ("p", "Pagina del pezzo (clic sul S/N nel titolo del report o nella tabella «Pezzi e fasi» dell'OP): timbro "
                      "«Stato pezzo» dall'ultimo report di ogni fase (la rimisura sostituisce la misura fuori), «Multi-protocollo» "
                      "quote × report colorato dalla tolleranza usata (% / deviazione / valore, clic = report alla quota), "
                      "report, anomalie e altri pezzi dello stesso OP, «Confronta le fasi» e «Scheda pezzo (PDF)». Nelle pagine "
                      "di dettaglio niente schede del modulo: accanto al titolo la barra «P/N · OP · Pezzo · Report · Analisi quote», a "
                      "destra i comandi nello stesso ordine ovunque («Esporta», «Altro» con la guida, «Segnala anomalia»)."),
                ("p", "Confronto report: spunta da 2 a 6 righe negli elenchi dei report e premi «Confronta». Quote "
                      "allineate (anche quelle unite fra programmi), differenza fra ultimo e primo in % della tolleranza, "
                      "confronti pronti (stesso S/N in tutte le fasi, primo articolo e ultimi pezzi, pezzo prima e dopo), "
                      "export CSV."),
            ],
        },
    ],
    "admin": [
        {
            "id": "config",
            "titolo": "Configurazione",
            "blocchi": [
                ("def", [
                    ("Permessi", "«Elenco e scheda OP» a tutti i ruoli; «Documenti», «Impostazioni» e «Nuovo OP» solo admin "
                     "(Accessi › permessi del modulo Controllo dimensionale). FAI, programmi e KICK-OFF seguono i "
                     "permessi del KICK-OFF."),
                    ("Tipi di documento", "Controllo dimensionale › Impostazioni: nome, descrizione, ordine, attivo."),
                    ("Quote CMM", "permesso «Gestire le quote CMM» (escludere report, unire quote; di default solo admin); "
                     "avvisi in Impostazioni (destinatari, fuori tolleranza); finestra degli indici e giorni per dire "
                     "«attivo» un P/N (90) in Impostazioni › «Analisi delle quote CMM». Solo i P/N attivi e i programmi in uso "
                     "sono «da guardare». Con un'analisi non aggiornata le pagine mostrano «In aggiornamento» e il P/N si "
                     "ricalcola da solo in background (serve qcluster attivo)."),
                    ("Anagrafica P/N", "permesso «Controllo dimensionale - Anagrafica P/N» (di default solo admin) per "
                     "cambiare l'anagrafica e usare «Aggiorna il catalogo». Il catalogo si aggiorna da solo alla fine di ogni "
                     "giro dei report CMM; al primo uso, se è vuoto, si crea all'apertura della pagina."),
                    ("Report CMM", "cartella PRODUZIONE_REPORT_CMM_ROOT (di default \\\\novisrv\\Area Controllo\\Collaudo), "
                     "letta ogni ora dal lavoro pianificato «produzione_report_cmm_giro» per al massimo "
                     "PRODUZIONE_REPORT_CMM_MINUTI minuti (15). L'utente del portale e quello di qcluster devono poter "
                     "leggere la share. Primo caricamento lungo: «manage.py leggi_report_cmm --minuti 120». Legge anche il "
                     "formato vecchio (fino al 2024); i report già in elenco senza quote si rileggono da soli, prima le "
                     "cartelle che ne hanno. Avvisi solo per i report degli ultimi 30 giorni. Alla fine del giro calcola Cpk e "
                     "fuori dei P/N cambiati (li legge la pagina «P/N») e aggiorna il registro degli OP letti nei report (produzione_ordinereport): nuovi, cambiati e "
                     "tolti, senza scrivere in Gestione anomalie."),
                    ("Modelli 3D di notte", "lavoro pianificato «produzione_modelli3d_notte» (20-24 e 5-6, 12 minuti a giro): "
                     "prepara i programmi CALYPSO senza 3D, dal report più recente, leggendo soltanto la cartella Collaudo. "
                     "Modelli e posizioni sono file in media_private/produzione_3d (circa 2 MB a modello, 4-5 GB in tutto); "
                     "con meno di 20 GB liberi si ferma. Quanti ne restano: P/N › «Altro» › «Modelli 3D in background»."),
                    ("Database", "statistiche e indici delle tabelle del modulo li tratta la manutenzione notturna di tutto il "
                     "database (lavoro pianificato «db_maintenance», ogni notte alle 00:30, solo SQL Server; stato in Monitoring → "
                     "«Backup e ripristino» → «Manutenzione DB»): non parte durante un giro e, finché gira, il giro dei report salta. Le "
                     "misure CMM sono ordinate per report e compresse (migrazione produzione 0009)."),
                    ("Elenco OP", "tabella ordini_produzione, la stessa di Gestione anomalie; gli OP nuovi si creano qui, "
                     "dalla scheda FAI o da Gestione anomalie, con la stessa funzione. Gli OP «da report CMM» stanno in una tabella a parte "
                     "(produzione_ordinereport) e non entrano mai in Gestione anomalie."),
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "La scheda «3D» dice che non c'è un programma CALYPSO, oppure mostra lo «Schema degli elementi»",
            "perche": "nella cartella Collaudo del P/N non c'è la cartella del programma dell'ultimo report del programma "
                      "scelto. Lo schema compare quando manca il file del modello (model.fct): programma fatto senza CAD.",
            "fare": ["Controlla in Collaudo\\<P/N> che la cartella del programma CALYPSO abbia il nome del programma del report.",
                     "Molte quote «Non sul modello» è normale: si mostrano solo le posizioni verificate sulla geometria CAD.",
                     "«Scritta nell'allineamento «X»…»: il programma misura quella quota in un altro sistema e non è certo dove "
                     "sta rispetto al pezzo, quindi non si mostra.",
                     "Per avere il modello al posto dello schema, chi programma la CMM carica il CAD nel programma CALYPSO.",
                     "Se dice «troppi da leggere», il modello ha più di 1.500.000 triangoli; oltre 450.000 si vede semplificato.",
                     "I modelli grandi si preparano in background quando arriva un report nuovo, col giro dei report "
                     "(10 programmi recenti per volta), di notte o alla prima apertura; poi restano pronti finché il programma "
                     "CALYPSO non cambia. Se la coda dei lavori è ferma, dopo 90 secondi la pagina li calcola da sola.",
                     "Stato ed errori dei lavori: P/N › «Altro» › «Modelli 3D in background». Un errore resta finché il "
                     "programma non cambia: chi gestisce le quote CMM può premere «Riprova» o «Ricalcola»."],
        },
        {
            "sintomo": "La scheda «Disegno» dice «non c'è un disegno ballonato» o molti numeri sono in «Non sul disegno»",
            "perche": "nella cartella del P/N fra i disegni non c'è un PDF in una sottocartella con BALLON nel nome, oppure "
                      "l'utente del portale non legge la cartella dei disegni; sulle scansioni l'AI mette solo i numeri che "
                      "legge con sicurezza (due letture d'accordo, in un punto solo): gli altri restano sul 3D.",
            "fare": ["Pochi ballon e nel log «Lettore dedicato dei ballon non disponibile»: l'utente del portale deve poter leggere la "
                     "cartella PRODUZIONE_BALLON_LETTORE_DIR; poi «Rileggi i ballon con l'AI».",
                     "Scansione con «Lettura dell'AI ferma»: controlla il server AI (o che sul server sia installato OpenCV) e premi «Rileggi i ballon con l'AI».",
                     "Metti il ballonato in <P/N>\\BALLONATI e premi «Rileggi il disegno».",
                     "Un numero rimasto «da verificare»: «Riverifica con l'AI» quando il server AI risponde."],
        },
        {
            "sintomo": "Gli avvisi delle quote CMM non arrivano",
            "perche": "nessun destinatario scelto, interruttori spenti, oppure il report era già stato letto prima (avvisa solo i "
                      "report nuovi con data negli ultimi 30 giorni).",
            "fare": ["Controllo dimensionale › Impostazioni › «Avvisi delle quote CMM»: scegli chi riceve gli avvisi."],
        },
        {
            "sintomo": "«Analisi quote» non mostra report o dice «Cartella non leggibile»",
            "perche": "la cartella del P/N non è ancora stata letta, ha un nome diverso dal P/N, oppure l'utente del "
                      "portale non ha la lettura sulla share Collaudo.",
            "fare": ["Premi «Leggi i report» e ricarica dopo qualche minuto.",
                     "Controlla che la cartella in Collaudo si chiami come il P/N.",
                     "Dai la lettura sulla share all'utente del portale e di qcluster."],
        },
        {
            "sintomo": "Una quota compare due volte o l'andamento ha pochi punti",
            "perche": "fra le revisioni dello stesso programma una quota rinominata si riconosce da sola solo se tipo, "
                      "nominale e descrizione sono uguali e la candidata è una sola. Fori uguali, descrizioni riscritte, "
                      "nominale cambiato o un altro programma restano quote diverse.",
            "fare": ["Controlla il programma scelto, il nome e la descrizione della quota nei report.",
                     "Se è la stessa caratteristica, uniscila con «Unisci un'altra quota a questa» nella scheda della quota."],
        },
        {
            "sintomo": "Una quota ha la revisione nel nome, per esempio «004,01 (REV0)»",
            "perche": "in quella revisione del programma il ballon indicava un'altra caratteristica (tipo, lato o "
                      "descrizione diversi): i due storici restano separati per non falsare il Cpk.",
            "fare": ["Se invece è la stessa caratteristica, uniscila con «Unisci un'altra quota a questa»."],
        },
        {
            "sintomo": "«L'elenco degli OP non è disponibile»",
            "perche": "nel database manca la tabella ordini_produzione.",
            "fare": ["Controlla lo schema legacy con «manage.py ensure_legacy_schema»."],
        },
        {
            "sintomo": "Nella scheda dell'OP non compaiono FAI né programmi",
            "perche": "manca il permesso del KICK-OFF, oppure l'OP non ha P/N o il P/N del FAI è scritto diverso.",
            "fare": ["Controlla i permessi del modulo KICK-OFF.",
                     "Nella scheda FAI controlla che il P/N sia uguale a quello dell'OP (maiuscole e spazi non contano)."],
        },
    ],
}
