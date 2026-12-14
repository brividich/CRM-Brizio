GUIDA = {
    "slug": "tasks",
    "titolo": "KICK-OFF",
    "area": "Produzione e operations",
    "sintesi": "L'avvio delle commesse: VRF, team, incontri con convocazione e minuta, attività e Gantt.",
    "parole": "kickoff kick-off commessa progetto vrf incontro riunione minuta convocazione attivita task gantt",
    "url": "tasks:project_list",
    "prefissi": ("/tasks/",),
    "uso": [
        {
            "id": "guida-completa",
            "titolo": "La guida completa del modulo",
            "blocchi": [
                ("p", "Dentro il modulo, «? Guida» apre la guida completa con le immagini, sulla pagina in cui ti trovi. Da lì ci sono le due guide rapide (chi gestisce la commessa, chi partecipa) e «Scarica PDF»."),
            ],
        },
        {
            "id": "creare",
            "titolo": "Creare un KICK-OFF",
            "blocchi": [
                ("passi", [
                    "Apri KICK-OFF e clicca «+ Nuovo kickoff».",
                    "Compila «Di che pezzo si tratta»: cliente, P/N, «Descrizione pezzo», revisione. Ogni campo propone i valori già usati. L'oggetto si compone da solo come «Cliente · P/N rev. X · Descrizione pezzo», senza più il numero «KICK-OFF n».",
                    "Scegli il team: in ogni ruolo cerca la persona e sceglila (o «+ Io»). Basta un referente per creare, ma per risultare pronta la commessa vuole capocommessa e programmatore (Project manager e capocommessa sono un ruolo solo). Preventivo e dati di commessa sono facoltativi.",
                    "Il riepilogo a destra e la barra in fondo dicono cosa manca; se P/N, revisione e versione esistono già lo vedi subito, con «Apri il kickoff».",
                    "«Crea kickoff e passa alla VRF»: compili la scheda VRF o la rimandi, come prima.",
                    "«Attività e incontro»: scrivi le attività (responsabile, scadenza e nota facoltativi), collegale trascinando l'anello di quella che viene dopo su quella che viene prima, convoca l'incontro e componi l'ordine del giorno; «All'ODG» porta un'attività in riunione, da confermare.",
                    "«Continua: come avvisare»: «Invia subito le attività» oppure «Aspetta la minuta dell'incontro», che riporta le attività assegnate con le note. «Conferma» salva tutto.",
                    "Dati e team si correggono poi da «Modifica kickoff» nella Panoramica. Chi entra nel team riceve la campanella.",
                ]),
                ("ul", [
                    "Se mentre compili kickoff, convocazione o esito qualcun altro salva la stessa scheda (anche una nota in «Conduci incontro»), il portale non salva: «Ricarica la versione attuale» o «Salva comunque le mie modifiche» (resta nel registro).",
                    "Uscendo da quei form, o dalla VRF online, con modifiche non salvate il browser chiede conferma.",
                    "In fondo a Panoramica e dettaglio incontro, «Modifiche» mostra le ultime correzioni con «prima → dopo».",
                ]),
            ],
        },
        {
            "id": "pronto",
            "titolo": "Quando una commessa è pronta a partire",
            "blocchi": [
                ("p", "Il semaforo nella testata della commessa controlla quattro cose:"),
                ("ul", [
                    "VRF (MOD.073) caricato, o segnato come non richiesto;",
                    "incontro di kickoff svolto (non solo pianificato);",
                    "team assegnato: almeno un capocommessa e un programmatore;",
                    "piano attività con le scadenze.",
                ]),
                ("p", "Il link «Correggi» accanto a ogni voce porta a dove si sistema; il team si cambia da «Modifica kickoff»."),
                ("p", "Il file VRF già pronto si carica con «Carica file esistente»: il portale legge da solo P/N, descrizione, cliente, preventivo e versione."),
                ("p", "In alternativa «Compila VRF online»: per i 9 rischi scegli la Probabilità (1-3 o N/A), la Gravità è quella del modulo; "
                      "R = P × D e il Totale Rischio è la somma (Basso fino a 35, Medio tra 35 e 50, Alto da 50: coinvolgimento CEO). "
                      "Si aggiungono fino a 4 azioni correttive e le firme IN1 / EM; «Conferma e genera xlsx» crea il file."),
                ("nota", "Dopo 7 giorni senza VRF compare un avviso; dopo 30 giorni non si possono più creare o modificare attività finché non lo carichi."),
            ],
        },
        {
            "id": "attivita-rapide",
            "titolo": "Creare attività al volo",
            "blocchi": [
                ("def", [
                    ("Nel Piano", "la riga sopra il Gantt: titolo, responsabile, Inizio, Fine, «Aggiungi»."),
                    ("Dettaglio ed esito dell'incontro", "«Attività di questo incontro»: scrivi il titolo e premi Invio; la pagina non si ricarica."),
                    ("Conduci incontro", "«Registro dell'incontro», a destra, con tipo Attività (con un punto scelto senza attività, il punto la prende); o «+ Nuova attività» sul punto. Sui punti del Percorso «Assegna la tappa» chiede titolo, responsabile e date e apre l'attività nel pannello laterale sul riquadro «Collegamenti» (macchina, attrezzatura, programmi…), senza lasciare la riunione. Le attività entrano nel Piano, attività d'incontro e problemi rientrano nell'ordine del giorno del prossimo incontro, le decisioni nel registro di commessa."),
                ]),
                ("p", "L'inizio proposto è il giorno dopo l'ultima fine in piano. «Più opzioni» apre tipo e priorità. Macchina, attrezzatura, utensili, programmi, FAI e incontro si collegano dal riquadro «Collegamenti» della scheda o del form completo («+ Attività»)."),
            ],
        },
        {
            "id": "incontri",
            "titolo": "Gli incontri: prima la convocazione, poi l'esito",
            "blocchi": [
                ("passi", [
                    "«+ Nuovo incontro»: data, ora, sala, partecipanti e ordine del giorno. L'ordine del giorno si precompila con i problemi aperti.",
                    "Prima dell'incontro il dettaglio ha l'ordine del giorno a sinistra e, a destra, «Convocazione» e «Dagli incontri precedenti». "
                    "L'ordine del giorno si cambia lì, senza ricaricare: «+ Punto» (o Invio), «Sposta su», «Sposta giù», «Togli»; le proposte dei convocati si decidono dalla stessa lista con «Accetta» e «Rifiuta». "
                    "«Aggiungi all'ordine del giorno», in «Dagli incontri precedenti», porta fra i punti un problema o un'attività d'incontro rimasti aperti, una volta sola. "
                    "«Modifica data, sala, convocati» apre la pagina di convocazione.",
                    "Nel riquadro «Convocazione» clicca «Invia convocazione per mail» o «Invia invito Outlook» (o spunta l'invio nel form prima di salvare): parte la mail con l'invito da aggiungere al calendario. "
                    "Il riquadro dice quando è partita; se dopo cambi data, luogo, convocati o ordine del giorno compare subito «Convocazione da reinviare», con l'elenco di cosa è cambiato. "
                    "Chi è in copia riceve anche l'invito Outlook, come partecipante facoltativo. "
                    "L'evento in calendario dura quanto la «Durata» scelta (un'ora con «Predefinita»). I punti dell'ordine del giorno non hanno tempi.",
                    "Durante la riunione premi «Inizia l'incontro» (fase «Durante»): presenti, un punto alla volta con le note. Nel «Registro dell'incontro» "
                    "scrivi problemi trovati, attività d'incontro, decisioni e attività legati al punto in discussione (o con «+ Problema», «+ Attività d'incontro», «+ Decisione» sul punto); "
                    "problemi e attività d'incontro riportati dagli incontri prima si chiudono lì con «Risolto» o «Fatta».",
                    "Dopo la riunione registra l'esito: presenti, note per ogni punto, problemi trovati, decisioni e attività (chi fa cosa entro quando), ognuno con il suo punto.",
                    "La barra delle tre fasi (Prima, Durante, Dopo) in testa alle pagine dell'incontro dice cosa è fatto e porta alla fase; il pulsante arancione della testata fa il passo successivo («Inizia l'incontro», «Termina l'incontro», «Approva la minuta», «Invia la minuta», «Pianifica il prossimo incontro»). Se la data è passata e l'incontro non è stato condotto, accanto a «Registra l'esito» c'è «Conduci incontro». I punti dell'ordine del giorno legati a un'attività ne mostrano stato, responsabile, scadenza e macchine com'è adesso, e si segnano «Trattato» da soli quando le attività sono completate. Dal punto, «Attività» apre l'attività nel pannello laterale e «+ Attività» la crea già legata al punto; nel form della convocazione c'è «Apri l'attività».",
                    "Clicca «Invia minuta» (o «Scarica minuta PDF»).",
                    "Quando è tutto giusto: «Approva e chiudi minuta». Dopo, il capocommessa può «Correggi minuta» (resta approvata) o «Riapri minuta»: entrambe chiedono un motivo, che resta nelle Modifiche dell'incontro.",
                    "«Pianifica prossimo incontro» crea il successivo con gli stessi convocati, persone in copia, luogo e ora.",
                ]),
                ("nota", "Un incontro che non si tiene si annulla con «Annulla incontro»: serve il motivo, l'evento Outlook viene tolto e i convocati avvisati. "
                         "Si eliminano solo gli incontri mai svolti e senza decisioni."),
            ],
        },
        {
            "id": "viste",
            "titolo": "Dove guardare",
            "blocchi": [
                ("def", [
                    ("Portfolio", "le commesse in elenco (una riga per commessa), board per fase (Bozza, VRF, In esecuzione, Completata) o timeline. Una sola ricerca in alto, filtri rapidi per fase con il conteggio e «Con problemi»; la riga di stato rossa apre le voci scadute. La Board usa lo stesso schema. Le mie commesse e Programmi hanno la stessa barra; cliente, VRF, ordine (e in Programmi tipo e macchina) stanno in «Filtri ▾». Menu del modulo: Dashboard, Le mie attività, Le mie commesse, Da gestire, Kickoff, Programmi e FAI, Impostazioni (il calendario si apre dalla Dashboard). Ogni riga mostra l'avanzamento (attività completate sul totale, annullate escluse, come in Panoramica e nel Gantt) e una riga di stato: attività e altre voci scadute, prontezza o prossima scadenza fra le attività aperte."),
                    ("Da gestire", "una riga per commessa, le più urgenti in cima, con i conteggi di quello che non va (scadute, problemi aperti, non assegnate, cosa manca per l'avvio); «Vedi N» apre le voci. «Le mie» filtra su di te."),
                    ("Calendario / Incontri", "tutti gli incontri del mese o in elenco, con i filtri per commessa, esito/minuta e prossimi 7 giorni."),
                    ("Percorso del kickoff", "in Panoramica e nell'incontro: Arrivo materiali, Programma CAM, Programma CMM, Macchina, Terzista, Processi speciali, FAI. È l'indice delle tappe, senza campi propri: «Assegna» crea l'attività del tipo giusto e la apre nel pannello laterale sul collegamento atteso; sotto la tappa si leggono i collegamenti dell'attività e lo stato dice «Manca: …» finché non ci sono. «Non serve» la toglie dal conteggio. Abilitati, assenze e impegni della macchina si leggono nella scheda dell'attività."),
                    ("Commessa", "testata unica su tutte le pagine: dati del kickoff, un pulsante arancione con l'azione che serve adesso (conduci l'incontro di oggi, compila la VRF, prossimo incontro), «+ Attività» nel pannello laterale e il menu «Altro». Sotto, quattro sezioni: Panoramica, Piano (Elenco, Gantt, Board), Incontri (Incontri, Decisioni), Documenti (VRF, Programmi e FAI)."),
                    ("Cosa manca", "in Panoramica, un solo elenco di quello che resta da fare (incontri, tappe del Percorso, VRF, team, piano, attività in ritardo, consegna a rischio), dal più urgente; ogni riga porta dove si risolve. Ha preso il posto di «Prossimi passi», «Prontezza all'avvio» e «Prossime attività». Il Percorso sta sotto, chiuso finché non serve."),
                    ("Collegamenti dell'attività", "nella scheda e nel form di ogni attività, un riquadro solo: Macchina, Attrezzatura, Utensile, Programma CAM, Programma CMM, FAI, Incontro. «+ tipo», cerchi per codice o nome, «Collega»; se il codice è nuovo «Aggiungi e collega» lo mette in catalogo. Utensili e attrezzature sono solo codici (niente stati né quantità) e accanto al codice leggi in quante commesse è servito. «+ Incontro» → «Porta all'ordine del giorno» crea il punto dell'incontro pianificato collegato all'attività. «Manca: …» dice cosa si aspetta il tipo dell'attività. Un'attività può avere più macchine, una per operazione (Op. 10, 20… con la lavorazione), e più programmi (il FAI è uno solo); si chiude quando tutti i suoi programmi sono «Validato». Il programma mostra le quattro fasi a passi, il pulsante del passo successivo e le ultime fasi; il FAI da compilare ha «Compila la scheda FAI». Form dinamici: «+ Programma CAM/CMM» chiede codice, descrizione, responsabile, entro il e fase di partenza; «Collega» su una macchina chiede operazione, lavorazione, periodo, programma che ci gira e note per l'operatore (tutto facoltativo, «Dettagli» per correggerli). Una macchina già impegnata o in manutenzione nel periodo si collega lo stesso: resta l'«Avviso» sulla riga e nel registro."),
                    ("Programmi e FAI", "vista della sezione «Documenti» della commessa: il registro costruito dalle attività, una riga per collegamento (programmi, FAI, macchine, attrezzature, utensili) con filtri per tipo; un clic apre l'attività. Chi gestisce la commessa cambia la fase del programma, toglie con la ×, aggiunge con «+ Collegamento» scegliendo l'attività e lega a un'attività una voce rimasta senza («Collega a un'attività…»); gli altri vedono senza comandi. Lo stesso registro è nella scheda dell'incontro e in «Registra esito», nel riquadro «Codici, cartelle e schede FAI». Una riga con responsabile diventa un'attività del kickoff (tipo «Programmazione CAM», «Programmazione CMM» o «Esecuzione FAI»): chi la riceve ha notifica e mail e la porta avanti dalla scheda dell'attività."),
                    ("Programmi", "tutti i programmi CAM e CMM delle commesse, con cartella, responsabile e stato. L'attività di programmazione CAM o CMM chiede il suo programma e la riga nasce da sola; il legame si imposta nel tipo attività, campo «Richiede»."),
                    ("Report FAI", "articoli per situazione e per cliente, FAI per stato e per anno; file Excel e PDF di scadenze, controllo trimestrale, situazione, riepilogo per cliente e tutti i FAI (solo Excel)."),
                    ("Registro FAI", "qui si gestiscono tutti i FAI, importati dal file Situazione FAI-ISIR con «importa_situazione_fai»: la scheda «Tutti i FAI» ha una riga per FAI, l'altra una riga per articolo con il FAI più recente: propone FAI completo o Delta FAI secondo la MT CN 15 e segnala gli articoli da ripetere e quelli da segnalare. La proposta non è un obbligo: in «Programmi e FAI» chi gestisce il kickoff può segnarlo «Non richiesto per questo kickoff». Motivi, piani, stati e mesi si configurano in Impostazioni, scheda «FAI». Il campo OP della scheda propone gli OP dell'elenco unico di Gestione anomalie e mostra le anomalie dell'OP scelto."),
                    ("Le mie attività", "tutto quello assegnato a te: attività del piano, attività d'incontro, problemi, programmi e FAI. Un'attività la porti «In corso» e la chiudi con «Completata» dalla tendina dello stato; attività d'incontro e problemi si chiudono con «Fatta» o «Risolto». Chi riceve un'attività ha la notifica nel portale e una mail che porta qui; il lunedì la mail «Scadenze KICK-OFF» elenca anche le attività scadute e quelle in scadenza."),
                    ("Registro attività", "dalla commessa (sezione «Piano», vista «Elenco»): problemi, attività d'incontro, attività e sotto-attività; in testa la linea del tempo e la riga per aggiungere un'attività. Pulsanti «Tutte», «Le mie», «In ritardo», «Da confermare», «Senza responsabile»; «Raggruppa» per stato o responsabile; pagine da 40. Dalla riga si cambiano stato e scadenza e, per chi gestisce la commessa, nota e collegamenti («↳ Collega»). Le stesse righe sono in «Le mie attività» e nella dashboard."),
                    ("Scheda dell'attività", "in alto la linea del tempo della commessa con l'attività evidenziata; stato in una tendina più «Segna completata»; «Nota» correggibile da chi gestisce la commessa; «Collegamenti» («Viene dopo» / «Prima di», si aggiungono con un clic o trascinando); «Sposta la scadenza» in «Dettagli» (nuova data e motivo, obbligatorio per il responsabile che chiede al capocommessa); «Cronologia» unica con commenti, cambi di stato e spostamenti."),
                    ("Gantt", "le attività come barre: trascina il centro per spostarle, i bordi per allungarle (con il mouse o con il dito, anche da tablet e telefono); clic sulla riga per cambiare date, stato e avanzamento. Con «Sposta anche chi dipende» le barre collegate si muovono in anteprima già mentre trascini; al rilascio la pagina non si ricarica e l'esito arriva in un messaggio a comparsa. Il responsabile senza pieni poteri che trascina la sua barra manda una richiesta al capocommessa e la barra torna al suo posto. Sotto ogni nome: responsabile, date, assenze e scostamento dalla baseline. Sul piano compaiono anche gli incontri (riga «Incontri», cerchi viola) e le scadenze aperte di attività d'incontro, problemi, programmi e FAI: sulla riga dell'attività collegata o in fondo, con un rombo sulla data. Le attività possono sovrapporsi: seguono solo le dipendenze dichiarate («dopo 2»); «insieme a 3» segnala la stessa persona nello stesso periodo. Le frecce ▲▼ cambiano l'ordine delle righe, «Alta»/«Bassa» mostra la priorità."),
                    ("Chi può modificare cosa", "pannello sotto il Gantt, dall'alto in basso: amministratore del modulo; responsabile del kickoff (ordine, dipendenze, baseline, priorità e date di tutte le attività); chi ha creato l'attività (date e priorità delle sue); ruolo con permesso di modifica (date e stato, non la priorità); responsabile dell'attività (solo lo stato della propria); chi vede il kickoff (legge e commenta). Con più ruoli vale il più alto."),
                ]),
            ],
        },
        {
            "id": 'avvisi-spostamenti',
            "titolo": 'Spostamento date: chi viene avvisato',
            "blocchi": [
                ('ul', ["Chi non ha pieni poteri scrive il motivo: nella scheda («Sposta la scadenza») è obbligatorio, dalla scadenza sul posto nel registro attività è facoltativo.", "Chi chiede lo spostamento riceve l'esito anche per mail, oltre che in campanella.", 'Se ritira la richiesta, chi doveva decidere riceve campanella e mail: non serve più decidere.', "Approvando, le attività collegate che vengono dopo si spostano in avanti (mai indietro, chiuse escluse) e i loro responsabili sono avvisati. Chi decide lo vede prima in «Approvando si spostano in avanti anche:», nella scheda attività e in «Spostamenti da decidere»."]),
            ],
        },
    ],
    "admin": [
        {
            "id": "impostazioni",
            "titolo": "Impostazioni del modulo",
            "blocchi": [
                ("p", "KICK-OFF → «Impostazioni», con le schede:"),
                ("def", [
                    ("Configurazione", "giorni di avviso e di blocco del VRF (predefiniti 7 e 30), sale riunioni."),
                    ("Modelli", "modelli di ordine del giorno: un punto per riga. Ogni modello è una scheda chiusa (nome, descrizione, numero di punti, «Spento»); aperta, mostra il form con l'anteprima dei punti mentre si scrive; «Salva» compare solo se qualcosa è cambiato e salva senza ricaricare; «Duplica» crea una copia spenta; ricerca e «Mostra anche gli spenti» in alto."),
                    ("Ruoli operativi e Accessi", "chi vede tutto, chi modifica solo le proprie attività, chi modifica tutto."),
                    ("Promemoria", "i promemoria automatici."),
                    ("Catalogo", "scheda «Catalogo»: le voci ricorrenti (punti ODG, attività d'incontro, attività del piano, problemi) raccolte da sole da quello che si scrive, con quante volte sono state usate. Si rinominano (rinominare in una voce già esistente le unisce), si uniscono i doppioni, si nascondono quelle da non suggerire; per i punti ODG anche la nota predefinita."),
                    ("Poteri e avvisi", "Configurazione → «Poteri e avvisi»: ruoli del team con pieni poteri (di base capocommessa), altre persone con pieni poteri, spostamenti di date con approvazione (decide il primo capocommessa che risponde), chi riceve gli avvisi sui cambiamenti (di base incaricato e capocommessa). La mail degli avvisi è il flusso «KICK-OFF — mail quando cambia un incarico» in Automazioni."),
                    ("Menu delle impostazioni", "a sinistra, per argomento: Commesse (Generale, Modelli di commessa, Sale riunioni), Incontri (Modelli ordine del giorno, Catalogo voci), Persone e permessi (Poteri e avvisi, Ruoli operativi, Accessi), Attività (Tipi, Promemoria, FAI), Controllo (Riepilogo, Eliminazioni, Registro modifiche)."),
                    ("Modelli di commessa", "un modello per tipo di lavoro: tappe che servono e giorni prima della consegna per ciascuna. Nel nuovo kickoff il modello spunta le tappe e, con la consegna, propone le scadenze. Accanto a ogni tappa c'è la media reale delle commesse fatte con quel modello; «Usa i valori reali» la copia nei giorni."),
                    ("Sale riunioni", "«Sale riunioni»: nome, casella Microsoft 365 della sala, posti, attiva. Con la casella l'invito Outlook dell'incontro prenota la sala e il form ne mostra la disponibilità; servono una casella «sala» con accettazione automatica in Exchange e il permesso applicativo Graph Calendars.ReadWrite. Una sala con incontri si disattiva invece di eliminarsi."),
                    ("Flussi del Percorso del kickoff", "Automazioni → Eventi applicativi: «KICK-OFF — promemoria prima della scadenza delle tappe» e «KICK-OFF — evento nel calendario Outlook del responsabile». Nascono spenti: si accendono dal designer della regola dopo l'installazione dei flussi (install_managed_flows). Il promemoria usa i giorni di preavviso della scheda Promemoria."),
                    ("Record", "eliminare un kickoff o un'attività: la motivazione è obbligatoria e resta nell'audit."),
                    ("FAI", "scheda «FAI» a sezioni: Scadenze, poi un gruppo di opzioni per sezione (motivi, piani, chiusura, versione, cross-correlation, stati) con il numero di voci; ricerca e «Mostra le disattivate» per gruppo; ogni riga si salva da sola senza ricaricare («Salva» compare solo se la riga è cambiata, «Salvato» in riga)."),
                    ("Registro modifiche", "chi ha fatto cosa. Tre viste: «Essenziali» (senza la routine), «Critico» (eliminazioni, permessi, forzature), «Tutto»; ricerca nel testo, filtri per azione, utente e date; livello su ogni riga e dettaglio leggibile; «Kickoff modificato», «Incontro modificato» ed «Esito incontro registrato» mostrano ogni campo cambiato come «prima → dopo» (team, tappe, consegna, punti dell'ordine del giorno aggiunti e tolti); 100 voci per pagina."),
                ]),
            ],
        },
        {
            "id": "mail",
            "titolo": "Mail automatiche",
            "blocchi": [
                ("p", "Convocazione e minuta si possono mandare anche in automatico con le regole AU53 e AU52 del modulo Automazioni; "
                      "AU54 avvisa dei progetti con impatto sulla sicurezza, AU55 del VRF non caricato."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "La disponibilità delle sale non combacia con il calendario Outlook",
            "fare": [
                "Con Outlook raggiungibile la griglia segue il calendario vero della sala: le prenotazioni del portale cancellate o rifiutate in Outlook non contano, e il messaggio sotto la griglia le conta.",
                "Se il messaggio dice «Outlook non legge il calendario di …», controlla in Impostazioni → «Sale riunioni» che la casella della sala sia giusta e che il permesso Graph Calendars.ReadWrite sia concesso.",
                "Una sala senza casella Microsoft 365 vale solo nel portale: Outlook non la conosce.",
                "Lo stato delle prenotazioni (confermata, rifiutata, cancellata in Outlook) si rilegge da solo ogni 2 ore con il flusso «sale_controllo_outlook» (Automazioni); «Verifica» lo rilegge subito.",
            ],
        },
        {
            "sintomo": "Una persona non vede un KICK-OFF",
            "fare": [
                "Controlla che sia nel team della commessa, oppure convocata a un suo incontro.",
                "Controlla i suoi permessi in KICK-OFF → Impostazioni → «Accessi» (o nella matrice «Ruoli e permessi»).",
            ],
        },
        {
            "sintomo": "Non si possono creare attività: «VRF mancante»",
            "fare": [
                "Compila la scheda dalla voce VRF della commessa, oppure caricane il file: resta possibile anche a kickoff bloccato.",
                "Se il VRF non serve, segnalo come «non richiesto».",
            ],
        },
        {
            "sintomo": "«Conferma e genera xlsx» non crea il file VRF",
            "fare": [
                "Il messaggio elenca i rischi senza Probabilità («Mancano: R…»): sceglila per tutti i 9, N/A se il rischio non si applica.",
                "La bozza resta salvata: non si perde niente.",
            ],
        },
        {
            "sintomo": "«Elimina» non compare su un incontro",
            "fare": [
                "Un incontro svolto, o con decisioni registrate, non si elimina: verbale e decisioni sparirebbero.",
                "Se non si è tenuto davvero, riapri la minuta e correggi l'esito; se non si terrà, usa «Annulla incontro».",
            ],
        },
        {
            "sintomo": "L'invito non compare in Outlook",
            "fare": [
                "Controlla che i partecipanti abbiano un'email in Anagrafica.",
                "La casella organizzatrice usata per il calendario deve avere una licenza Exchange: vedi la configurazione Outlook nelle Impostazioni.",
            ],
        },
    ],
}
