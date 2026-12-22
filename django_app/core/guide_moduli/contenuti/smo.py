"""Centro guide: SMO - Schede modifica lavorazione (MOD.003). Le sezioni d'uso sono quelle di ``smo/guida.py``."""

from smo.guida import SEZIONI as _SEZIONI

GUIDA = {
    "slug": "smo",
    "titolo": "SMO - Schede modifica lavorazione",
    "area": "Produzione e operations",
    "sintesi": "Il MOD.003 nel portale: richiesta, esecuzione (CAM specialist) e verifica CQU delle modifiche ad attrezzatura, "
               "programma o ciclo, collegate ad anomalie e quote CMM.",
    "parole": "smo mod003 mod.003 scheda modifica lavorazione modifica programma cam specialist attrezzatura utensili ciclo "
              "fasi revisione programma cqu verifica da gestire esecutore redattore archivio cartaceo scansioni smo cartacee "
              "disegni trascrivi trascrizione scrittura a mano ai visione proposta chi ha fatto firmata da firme capocommessa "
              "nome persona più programmi altri programmi aggiungi programma allegato pagina 2",
    "url": "smo:da_gestire",
    "prefissi": ("/smo/",),
    "dettaglio": [
        ("Guida SMO", "smo:guida"),
    ],
    "uso": [s for s in _SEZIONI if s["id"] != "admin"],
    "admin": [s for s in _SEZIONI if s["id"] == "admin"],
    "problemi": [
        {
            "sintomo": "Non riesco a firmare l'esecuzione di una SMO con più programmi",
            "perche": "con la modifica al programma ogni programma della SMO vuole la sua nuova revisione: se una riga della "
                      "tabella «Nuova revisione di ogni programma» è vuota la firma non passa.",
            "fare": [
                "Scrivi la nuova revisione in ogni riga (anche se è uguale per tutti) e firma di nuovo.",
                "Un programma in più per errore: il redattore lo toglie con «Modifica» (× sulla riga) finché la SMO non è "
                "eseguita.",
            ],
        },
        {
            "sintomo": "Cerco chi ha fatto una SMO trascritta e non trovo il suo nome tra le persone",
            "perche": "il nome resta come scritto sulla scheda e si collega alla persona del portale solo se è nome e "
                      "cognome di una sola persona: sigle, timbri o cognomi da soli non si collegano.",
            "fare": [
                "Elenco SMO › «Firmata da»: cerca anche solo il cognome, trova i nomi come scritti sulla carta.",
                "Per collegarla: «Correggi la trascrizione», scegli il nome tra quelli proposti nel campo e salva.",
            ],
        },
        {
            "sintomo": "Non compare «+ Nuova SMO»",
            "perche": "scrivere una SMO non è un permesso dei ruoli del portale: serve un ruolo dell'anagrafica scelto nella "
                      "casella Redattore delle Impostazioni SMO.",
            "fare": [
                "Impostazioni SMO › Redattore: spunta il ruolo che la persona ricopre in anagrafica.",
                "Controlla che la scheda dell'anagrafica abbia quel ruolo e sia collegata all'utente con cui la persona entra "
                "(se esistono due account, solo quello collegato vede il pulsante).",
            ],
        },
        {
            "sintomo": "La SMO creata dall'anomalia è chiusa ma l'anomalia è ancora aperta",
            "perche": "è voluto: alla chiusura conforme si registra l'azione effettuata e il capocommessa riceve la notifica, "
                      "ma l'anomalia la chiude lui.",
            "fare": ["Gestione anomalie › anomalia › «Poi passa a» › «Chiudi l'anomalia» e salva."],
        },
        {
            "sintomo": "Archivio cartaceo vuoto o «Cartella dell'archivio non raggiungibile»",
            "fare": [
                "Impostazioni SMO › Archivio cartaceo › «Leggi l'archivio» (dura alcuni minuti; l'esito compare lì).",
                "L'utente del portale e quello di qcluster devono poter leggere la cartella dei disegni "
                "(SMO_ARCHIVIO_CARTACEO_ROOT).",
            ],
        },
        {
            "sintomo": "Aprendo un PDF dell'archivio: «Il portale non ha il permesso di leggere la cartella»",
            "perche": "la lettura gira in qcluster, l'apertura del file nel portale web: in produzione il web gira come hubcn.",
            "fare": ["Dare a hubcn la lettura sulla cartella dei disegni (Sicurezza e, se c'è, Condivisione); non serve riavviare."],
        },
        {
            "sintomo": "Non vedo «Trascrivi» nell'archivio cartaceo",
            "perche": "trascrive chi ricopre un ruolo della casella Redattore o ha «SMO - Impostazioni».",
            "fare": ["Impostazioni SMO › Redattore: spunta il ruolo della persona (vedi «Non compare + Nuova SMO»)."],
        },
        {
            "sintomo": "Nel modulo «Trascrivi» non c'è la proposta dell'AI",
            "perche": "la scheda non è ancora stata letta, o il server AI non risponde.",
            "fare": [
                "Impostazioni SMO › «Leggi con l'AI» (l'esito dice se il server AI non è raggiungibile), oppure «Leggi ora "
                "con l'AI» nel modulo per quella scheda.",
                "Senza proposta si trascrive lo stesso, leggendo il PDF.",
            ],
        },
        {
            "sintomo": "Nella proposta dell'AI manca un simbolo (Ø, ⊥, ∥, ⌖…)",
            "perche": "l'AI può non riconoscere un simbolo scritto a mano, soprattutto nelle schede lette prima del 03/12.",
            "fare": [
                "Aggiungilo dalla barra «Simboli» del modulo «Trascrivi»: il clic lo inserisce dove stai scrivendo.",
                "Oppure «Rileggi con l'AI» su quella scheda: dal 03/12 l'AI riporta anche i simboli di tolleranza geometrica.",
            ],
        },
        {
            "sintomo": "Da quali schede cartacee comincio a trascrivere?",
            "perche": "sono più di 400: conviene partire da quelle che, trascritte, entrano nelle code del portale.",
            "fare": [
                "Archivio cartaceo › «Da trascrivere»: in cima le «aperte sulla carta» (Rev. 3 senza firma del CQU secondo "
                "l'AI); il filtro «Solo aperte sulla carta» mostra solo quelle.",
                "Le altre restano comunque ricercabili con il testo letto dall'AI.",
                "«Possibile doppione»: apri gli altri file con lo stesso P/N e programma e segna «Non da trascrivere» la "
                "seconda scansione o il retro.",
            ],
        },
        {
            "sintomo": "La lettura con l'AI non va avanti",
            "perche": "un giro è stato interrotto (riavvio del server dei lavori in background) o il server AI non risponde.",
            "fare": [
                "Aspetta 15 minuti: la ripresa automatica fa ripartire la lettura avviata finché restano schede.",
                "Se l'esito in Impostazioni SMO dice «server AI non raggiungibile», controlla il server AI; poi riparte da sola.",
                "Se dice «il server AI non ha risposto in tempo», il modello è lento o bloccato: la ripresa riprova dopo; "
                "una scheda che va oltre i 5 minuti due volte resta «non riuscita» e si trascrive leggendo il PDF.",
                "Se non riparte, controlla che lo schedule «smo_lettura_ai_ripresa» sia attivo (Sincronizza schedule).",
            ],
        },
        {
            "sintomo": "Cercando una parola nell'archivio esce una scheda che non la contiene",
            "perche": "per le schede non trascritte la ricerca usa il testo letto dall'AI («letto dall'AI, non controllato»), "
                      "che può sbagliare lettere e cifre.",
            "fare": ["Apri il PDF per controllare; trascrivendo la scheda la ricerca usa il testo controllato."],
        },
        {
            "sintomo": "Una SMO cartacea non ha il programma",
            "perche": "il programma si prende solo dal nome del file e solo se segue lo schema (es. DM3-0112-R0-2).",
            "fare": ["La trovi in «Da controllare» con il motivo: rinomina il file sulla share e rileggi l'archivio."],
        },
        {
            "sintomo": "Il CAM specialist non vede la SMO in «Da gestire»",
            "fare": [
                "Controlla che ricopra in anagrafica uno dei ruoli della casella Esecutore (Impostazioni SMO).",
                "La SMO deve essere emessa («Da eseguire»): le bozze le vede solo chi le ha scritte.",
                "Se è assegnata a un altro esecutore compare solo a quello; senza esecutore compare a tutti in «senza esecutore».",
            ],
        },
        {
            "sintomo": "Il CQU non riesce a verificare una SMO",
            "perche": "chi ha eseguito la modifica non può verificarla.",
            "fare": ["Serve un'altra persona che ricopra un ruolo della casella CQU (Impostazioni SMO)."],
        },
        {
            "sintomo": "Nel riquadro «Tocca a te» non compare nessun timbro",
            "perche": "si firma solo con i propri timbri validi del Registro timbri (attivi, non sospesi, non ritirati).",
            "fare": ["Chi gestisce il Registro timbri controlla che la persona abbia un timbro attivo con le immagini "
                     "(firma e/o timbro) e che l'operatore sia collegato alla sua scheda dell'anagrafica."],
        },
        {
            "sintomo": "Non arrivano gli avvisi",
            "fare": [
                "Impostazioni SMO: la persona deve ricoprire uno dei ruoli della casella (Esecutore o CQU).",
                "Notifiche nel portale: l'utente deve essere collegato a un utente del portale; l'email parte solo se "
                "«Manda anche l'email» è acceso e la persona ha un indirizzo.",
            ],
        },
        {
            "sintomo": "Il confronto prima/dopo della quota è vuoto",
            "fare": [
                "La SMO deve essere eseguita e collegata a una quota (si crea da «Apri una SMO su questa quota» in Analisi quote).",
                "Servono report CMM letti dopo il giorno dell'esecuzione; l'indice compare con almeno 5 pezzi per lato.",
            ],
        },
    ],
}
