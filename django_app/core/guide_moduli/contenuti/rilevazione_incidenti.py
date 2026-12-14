GUIDA = {
    "slug": "rilevazione_incidenti",
    "titolo": "Rilevazione incidenti",
    "area": "Sicurezza sul lavoro",
    "sintesi": "Segnalare incidenti, quasi incidenti (near miss) e situazioni pericolose, e analizzarli con l'RSPP.",
    "parole": "incidente infortunio near miss quasi incidente unsafe pericolo heatmap rspp",
    "url": "rilevazione_incidenti:lista",
    "prefissi": ("/rilevazione-incidenti/",),
    "uso": [
        {
            "id": "tipi",
            "titolo": "Che cosa si segnala",
            "blocchi": [
                ("def", [
                    ("Unsafe condition / atto non sicuro", "una situazione pericolosa in cui non è successo niente (per esempio olio a terra)."),
                    ("Near miss", "un quasi incidente: poteva farsi male qualcuno, ma non è successo."),
                    ("Incidente", "qualcuno si è fatto male o c'è stato un danno."),
                ]),
                ("nota", "In caso di infortunio prima si soccorre e si avvisa il preposto. La segnalazione si fa dopo."),
            ],
        },
        {
            "id": "segnalare",
            "titolo": "Fare una segnalazione",
            "blocchi": [
                ("passi", [
                    "Apri Rilevazione incidenti e clicca «+ Nuova rilevazione».",
                    "Scegli il tipo di evento, la «Data e ora rilevazione» e il «Reparto».",
                    "In «Descrizione avvenimento» racconta cosa è successo, con parole semplici.",
                    "Indica le «Persone coinvolte» e, se c'entra una macchina, il suo nome.",
                    "Se puoi, in «Dove è successo» scegli la pianta e clicca il punto (oppure scegli l'«Area planimetria»).",
                    "Clicca «Salva rilevazione».",
                ]),
                ("p", "Al salvataggio parte una mail di avviso a RSPP, preposti e RLS (senza nome della persona né descrizione). "
                      "Poi il RLS riceve la richiesta di approvazione; se approva, la riceve il RSPP. "
                      "Le decisioni si vedono nella rilevazione: «Approvazione RLS» con la data, poi la chiusura RSPP."),
            ],
        },
        {
            "id": "consultare",
            "titolo": "Consultare e analizzare",
            "blocchi": [
                ("ul", [
                    "La lista si filtra per tipo, reparto e periodo con «Filtra».",
                    "«Statistiche» mostra i numeri per reparto, causa e gravità; «Heatmap» mostra sulla piantina dove succedono più eventi.",
                    "La heatmap prende la posizione dal punto indicato, poi dalla macchina coinvolta, poi dal riquadro del reparto, "
                    "poi dalla zona delle macchine dello stesso reparto; sotto la pianta dice quante rilevazioni vengono da ogni fonte "
                    "e quante restano fuori (altre piante o senza indizi). Passando sul cerchio: reparti e tipi di evento.",
                    "Nel dettaglio: «Modifica», «Apri PDF», «Gestisci RSPP» (analisi delle cause e misure da adottare, per l'RSPP), «Richiedi formazione» (apre una richiesta di competenze già compilata con il riferimento alla segnalazione e, se noto, il segnalante: scegli persona e competenza).",
                    "In cima al dettaglio «Situazione della rilevazione»: giorni dal fatto, giorni per registrarla, perché del 5WHY "
                    "compilati, azioni correttive, modifiche e notifiche; il percorso Fatto → Registrata → Notificata → Valutata RLS → "
                    "Chiusa; i «Controlli» (registrata entro 2 giorni, dati completi, 5WHY, misure, notifiche, valutazione RLS, "
                    "chiusura entro 30 giorni dal fatto, azioni correttive concluse) e «Il reparto» con le rilevazioni degli "
                    "ultimi 12 mesi e i link a precedente e successiva.",
                    "A destra «Storia della rilevazione»: inserimento, modifiche campo per campo, valutazione RLS, chiusura, "
                    "azioni correttive e mail. Con i dati su SharePoint modifiche e mail non ci sono.",
                    "«Export CSV» scarica l'elenco.",
                    "TRIR (in «Statistiche»): incidenti dell'anno × 200.000 diviso le ore lavorate stimate finora, cioè organico × "
                    "2.000 ore × giorni trascorsi dell'anno; sotto il numero c'è il calcolo con i valori usati. Se l'anagrafica non "
                    "risponde compare «Organico non disponibile» e l'indice non si calcola.",
                    "«Elimina» (RSPP/ASPP) chiede il motivo e non cancella: la rilevazione sparisce da elenco, indici ed export e "
                    "finisce in «Eliminate (N)» accanto a «Reset». Dal dettaglio di una eliminata «Ripristina» la riporta com'era. "
                    "Con i dati su SharePoint l'elemento si cancella davvero dalla lista e il motivo resta nel registro azioni.",
                    "Il dipendente vede le proprie segnalazioni, preposto e responsabile quelle del team, la Sicurezza tutte.",
                ]),
            ],
        },
    ],
    "admin": [
        {
            "id": "fonte",
            "titolo": "Dove stanno i dati",
            "blocchi": [
                ("p", "Rilevazione incidenti → «Impostazioni» → «SharePoint». Se sono compilati sia l'ID del sito sia l'ID della "
                      "lista SharePoint, i dati stanno sulla lista SharePoint; se uno dei due è vuoto, stanno nel database del portale. "
                      "«Stato modulo» dice quale modalità è attiva."),
                ("ul", [
                    "Con SharePoint il portale legge e scrive sulla lista tramite Microsoft Graph e tiene una copia locale per 60 secondi.",
                    "Credenziali Graph e ID della lista: Setup Wizard → Microsoft Graph / SharePoint.",
                    "«Liste personalizzate» definisce i valori dei menu a tendina (reparti, cause…).",
                    "«Info & Database» mostra lo stato delle tabelle.",
                ]),
            ],
        },
        {
            "id": "mail",
            "titolo": "Mail e approvazioni automatiche",
            "blocchi": [
                ("p", "Partono dalla regola AU3 delle Automazioni (Amministrazione → Automazioni → Regole), "
                      "solo con i dati nel database del portale: con la lista SharePoint la regola non scatta."),
                ("passi", [
                    "Nuova rilevazione: mail di avviso a rspp@, preposti@ e rls@costruzioninovicrom.it.",
                    "Richiesta di approvazione a rls@ (scade dopo 7 giorni). «Non approvo»: la rilevazione segna «Non approvato» e l'iter si ferma.",
                    "Se il RLS approva: «Approvazione RLS» = Approvato con la data, e richiesta di approvazione a rspp@.",
                    "Se il RSPP approva: la rilevazione risulta chiusa con la data di chiusura.",
                    "In più, flusso «Segnalazione di sicurezza - scheda completa» (Automazioni → Notifiche di sistema): la scheda con tutti i campi, di base a rspp@. Destinatari e spegnimento da «Modifica»; campo vuoto = non parte.",
                ]),
                ("nota", "Nome della persona e descrizione dell'avvenimento compaiono solo nelle mail di approvazione a RLS e RSPP."),
            ],
        },
        {
            "id": "mail_scheda",
            "titolo": "Rimandare a mano la scheda di una segnalazione",
            "blocchi": [
                ("passi", [
                    "Apri la segnalazione e clicca «Rimanda la scheda» in fondo alla pagina (lo vede l'RSPP), poi conferma.",
                    "La scheda riparte come alla creazione, dal flusso «Segnalazione di sicurezza - scheda completa»: "
                    "stessi destinatari (Automazioni → Notifiche di sistema → «Modifica» → Impostazioni del modulo, di "
                    "base rspp@) e stesse regole del passaggio «Invia un messaggio di posta».",
                    "Un messaggio dice a chi è partita; se il flusso è spento o senza destinatari lo dice e non manda niente. "
                    "Il pulsante c'è solo con i dati nel database del portale.",
                ]),
                ("p", "Per mandarla a indirizzi scelti a mano resta il comando dal server. Se una mail non è arrivata, dal server si manda la scheda completa (tutti i campi, i 5 perché, "
                      "le note e il link «Apri la segnalazione») nel formato delle mail NOVICROM HUB:"),
                ("passi", [
                    "Prova senza inviare: python manage.py invia_mail_segnalazione 40 --to rls@costruzioninovicrom.it --dry-run",
                    "Invio: lo stesso comando senza --dry-run; --cc per la copia, più numeri per più segnalazioni.",
                    "Con --senza-nominativo la mail non contiene nome e descrizione dell'avvenimento, come l'informativa a preposti e RLS.",
                ]),
                ("nota", "Funziona con i dati nel database del portale. La mail compare in Automazioni → «Mail inviate»."),
            ],
        },
        {
            "id": "permessi",
            "titolo": "Permessi",
            "blocchi": [
                ("ul", [
                    "«Permessi ACL» nelle impostazioni porta alla pagina Accessi del modulo.",
                    "L'RSPP vede e chiude tutte le rilevazioni, l'RLS le legge tutte; le liste «preposti / RSPP» delle impostazioni valgono solo se il sistema «Ruoli e permessi» è spento.",
                    "Le rilevazioni storiche lette da SharePoint non hanno un autore sicuro: le vede solo chi ha visibilità su tutto.",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Dalla home o dall'anteprima si apre l'elenco con «filtrato · anno»",
            "perche": "i numeri dell'anno aprono l'elenco delle sole rilevazioni di quell'anno; «in analisi» apre lo stato «In analisi (non chiuse)».",
            "fare": [
                "Togli il filtro dai campi in alto per rivedere tutto.",
                "TRIR, giorni senza infortuni e headcount sono indici: non aprono un elenco.",
            ],
        },
        {
            "sintomo": "La lista è vuota o lentissima",
            "perche": "in modalità SharePoint i dati arrivano da Microsoft Graph.",
            "fare": [
                "Attendi un minuto e ricarica: la copia locale dura 60 secondi.",
                "Impostazioni → «SharePoint»: controlla l'ID della lista.",
                "Se l'errore parla di autorizzazione (401/403) il segreto dell'app Graph è scaduto: rinnovalo su Entra ID e aggiornalo dal Setup Wizard, poi riavvia il portale.",
            ],
        },
        {
            "sintomo": "Il RLS o il RSPP non ricevono la richiesta di approvazione",
            "fare": [
                "Automazioni → Regole: la regola AU3 deve essere attiva e non in bozza (e una sola: le vecchie copie vanno eliminate).",
                "Nello storico esecuzioni della regola AU3 controlla l'esito: in attesa di approvazione, scaduta (7 giorni) o già decisa.",
            ],
        },
        {
            "sintomo": "Un dipendente non vede la segnalazione che ha fatto",
            "fare": [
                "Le segnalazioni nuove registrano l'autore: controlla che abbia fatto l'accesso con il suo account.",
                "Se è una segnalazione storica (da SharePoint) la vede solo chi ha visibilità su tutto.",
            ],
        },
    ],
}
