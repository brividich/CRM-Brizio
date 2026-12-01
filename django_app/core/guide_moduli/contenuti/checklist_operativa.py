GUIDA = {
    "slug": "checklist_operativa",
    "titolo": "Checklist operativa",
    "area": "Produzione e operations",
    "sintesi": "La checklist di chiusura aziendale (ferie, Natale): ognuno conferma i compiti che gli sono assegnati.",
    "parole": "checklist chiusura ferie natale compiti conferma mansioni vice sollecito archiviazione automatica completata pdf invito mail link smartphone telefono avanzamento per conto le mie attività l'ho fatta io non serve questa volta non necessaria eccezione collega",
    "url": "checklist_operativa:gestione",
    "prefissi": ("/checklist-operativa/",),
    "uso": [
        {
            "id": "confermare",
            "titolo": "Confermare i tuoi compiti",
            "blocchi": [
                ("p", "I compiti della chiusura compaiono in «Le mie attività», nella sezione «Chiusura aziendale»: "
                      "clicca «Confermo» direttamente sulla riga. Se hai sbagliato, «Annulla» nell'avviso in basso la riapre."),
                ("passi", [
                    "In alternativa apri Checklist chiusura: in alto vedi quanti giorni mancano e quante voci hai da confermare.",
                    "Nella colonna «Da confermare» scrivi una nota se serve e clicca «Confermo»: la voce passa in «Confermate».",
                    "Per riaprirla clicca «Annulla conferma».",
                    "Se manca un compito clicca «+ Proponi una voce»: lo valuta chi gestisce la checklist.",
                ]),
                ("p", "In fondo alla pagina «Le altre voci della chiusura» mostra le voci dei colleghi "
                      "con responsabile e stato: le vedi per precauzione, così se noti qualcosa rimasto indietro puoi avvisare chi se ne occupa. Chi gestisce la checklist "
                      "trova sulle stesse righe «Conferma per conto», «Non serve», «Annulla conferma» e «Modifica»."),
                ("p", "Hai fatto tu la voce di un collega? Premi «L'ho fatta io» sulla sua riga e scrivi cosa hai fatto (obbligatorio): "
                      "la voce risulta «fatta da te al posto di» il responsabile, che riceve una notifica. Se ti sei sbagliato, «Annulla» sulla stessa riga."),
                ("p", "Una tua voce non serve per questa chiusura? Premi «Non serve» e scrivi il motivo (obbligatorio): la voce si chiude "
                      "senza risultare fatta, chi ha creato la chiusura riceve una notifica e nel PDF finisce in fondo come «Non serve questa volta». "
                      "«Rimetti da fare» la riapre."),
                ("p", "Le voci di cui sei vice sono segnate «Come vice»: puoi confermarle tu se il titolare è assente. "
                      "Resta scritto chi ha confermato davvero."),
                ("p", "Quando si apre una chiusura ricevi una mail «la tua checklist» con le tue voci e il pulsante "
                      "«Apri la mia checklist». Dai PC aziendali entri in automatico; dal telefono si apre il login e poi "
                      "arrivi direttamente alle tue voci. Sul telefono «Confermo» occupa tutta la riga: un tocco e la voce è fatta."),
                ("nota", "Riceverai promemoria 7, 3, 1 giorno prima e il giorno stesso dell'inizio della chiusura finché ci sono compiti non confermati. "
                         "Chi gestisce può mandarti un sollecito in qualsiasi momento."),
            ],
        },
    ],
    "admin": [
        {
            "id": "mansioni",
            "titolo": "Preparare i compiti tipo (mansioni template)",
            "blocchi": [
                ("passi", [
                    "Apri «Configurazione» e clicca «+ Nuova mansione».",
                    "Scrivi il compito, scegli il reparto dal catalogo, il responsabile ed eventuali vice.",
                    "Salva. Il compito sarà copiato in ogni nuova chiusura.",
                ]),
            ],
        },
        {
            "id": "evento",
            "titolo": "Aprire una chiusura (evento)",
            "blocchi": [
                ("passi", [
                    "In «Configurazione» clicca «+ Nuovo evento», indica nome e date.",
                    "Clicca «Crea evento e genera checklist»: i compiti attivi vengono creati subito.",
                    "Per un compito in più usa «+ Aggiungi voce» nella scheda dell'evento.",
                    "A chiusura finita clicca «Chiudi e archivia»: diventa archivio. Si può riaprire con «Riapri».",
                ]),
            ],
        },
        {
            "id": "avanzamento",
            "titolo": "Seguire l'avanzamento e sollecitare",
            "blocchi": [
                ("p", "La scheda dell'evento (da Configurazione, o «Avanzamento di tutti» nella pagina dei compiti) mostra "
                      "la percentuale completata e le voci raggruppate per responsabile: chi ha più voci da confermare sta in cima."),
                ("ul", [
                    "I filtri «Tutte / Da confermare / Confermate» e la ricerca (voce, responsabile o vice) restringono l'elenco; "
                    "sopra le voci è scritto quante ne stai vedendo su quante.",
                    "«Sollecita» sulla riga di una persona le manda subito una notifica nel portale per ogni voce e una sola email "
                    "con l'elenco delle voci mancanti (all'email di notifica dell'anagrafica).",
                    "«Sollecita tutti i mancanti» fa lo stesso per tutte le persone indietro.",
                    "Quando l'ultima voce viene confermata (anche con «Conferma per conto») la chiusura si archivia da sola "
                    "e parte una mail «checklist completata» con il riepilogo in PDF allegato. I destinatari si scelgono "
                    "creando la chiusura o nella scheda, riquadro «A checklist completa»: chi l'ha creata e/o tutti i "
                    "responsabili e i vice. Se serve correggere qualcosa, «Riapri».",
                    "«✉ Manda il link a tutti (N)» manda a ogni responsabile e vice con voci da confermare una mail con le sue voci "
                    "e il link per confermarle, anche dal telefono, più una notifica nel portale. N è il numero di persone che la "
                    "ricevono; chi non ha l'email di notifica in anagrafica riceve solo la notifica ed è elencato nel messaggio.",
                    "Creando una chiusura, la casella «Manda subito a responsabili e vice la mail con il link» (già spuntata) "
                    "fa lo stesso invio appena generate le voci.",
                    "«Conferma per conto» registra la voce come confermata da te, con la nota «per conto di» il responsabile: "
                    "serve quando te lo ha detto a voce. Resta nel registro attività.",
                    "«Non serve» (motivo obbligatorio) chiude una voce che per questa chiusura non è necessaria: conta per "
                    "l'archiviazione automatica ma nel PDF resta separata. «Rimetti da fare» la riapre.",
                    "Le voci senza responsabile sono segnalate in rosso: nessuno le riceve, assegnale con «Modifica».",
                ]),
                ("p", "«Proposte in attesa» raccoglie i compiti proposti dai dipendenti: «Conferma decisione» li accetta o li scarta."),
                ("p", "«Storico» mostra le chiusure con la percentuale completata e il PDF da archiviare."),
            ],
        },
        {
            "id": "permessi",
            "titolo": "Permessi",
            "blocchi": [
                ("p", "Configurazione, scheda evento, solleciti, conferma per conto e storico richiedono il permesso "
                      "«checklist_operativa.configurazione.manage» (con il sistema dei ruoli: l'azione «Impostazioni» del modulo). "
                      "La pagina dei compiti è aperta a tutti quelli che hanno fatto l'accesso, e mostra a tutti l'intera checklist, ma ognuno conferma solo le voci di cui è titolare o vice."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Una persona non vede il suo compito",
            "fare": [
                "Controlla che il suo account sia collegato alla scheda dipendente in Anagrafica: senza, la pagina lo dice e non mostra voci.",
                "Apri l'evento in Configurazione e controlla responsabile e vice della voce.",
                "Se il compito tipo è stato aggiunto dopo la creazione dell'evento, aggiungilo con «+ Aggiungi voce».",
            ],
        },
        {
            "sintomo": "Non partono i promemoria",
            "fare": [
                "Controlla che l'evento sia aperto (non chiuso).",
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla il promemoria della checklist.",
                "Controlla in Anagrafica l'email di notifica del responsabile.",
            ],
        },
    ],
}
