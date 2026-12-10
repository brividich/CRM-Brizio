GUIDA = {
    "slug": "ai_assistant",
    "titolo": "Assistente AI",
    "area": "Per tutti",
    "sintesi": "Domande in italiano sul portale e sulle procedure aziendali. Gira sui server dell'azienda.",
    "parole": "assistente ai chatbot chat domanda intelligenza artificiale",
    "url": "ai_assistant:chat",
    "prefissi": ("/assistente-ai/",),
    "dettaglio": [("Guida completa dell'Assistente AI", "ai_assistant:guida")],
    "uso": [
        {
            "id": "chiedere",
            "titolo": "Fare una domanda",
            "blocchi": [
                ("passi", [
                    "Clicca la stella in alto a destra (oppure premi Alt+A).",
                    "Scrivi la domanda come la diresti a un collega, per esempio «come chiedo un permesso di 2 ore?» o «cosa dice la procedura sui DPI?».",
                    "Leggi la risposta: quando usa un documento, ne indica la fonte. Aprila per controllare.",
                    "Se la risposta è sbagliata clicca 👎: aiuta a migliorarla.",
                ]),
                ("nota", "L'assistente può sbagliare: per le decisioni importanti controlla sempre la fonte. Non scrivere password o dati sanitari."),
            ],
        },
            {
            "id": "cosa-faccio-qui",
            "titolo": "«Cosa faccio qui?» in ogni pagina",
            "blocchi": [
                ("passi", [
                    "In qualunque pagina clicca il pulsante «Cosa faccio qui?» nella barra in alto (scorciatoia Alt+G): si apre un pannello a destra e la pagina resta visibile accanto.",
                    "Leggi «Da fare adesso»: i passi sono in ordine di urgenza e ognuno ha il pulsante vero della pagina.",
                    "Clicca il pulsante del passo: si apre il riquadro o il dialogo giusto.",
                    "Per capire uno stato o una soglia apri «Stati e soglie di questa pagina»: c'è anche il valore impostato adesso.",
                    "Se ti serve altro scrivi la domanda in fondo al pannello (Invio per mandare, Maiusc+Invio per andare a capo): la risposta dell'Assistente arriva lì, nel pannello, e sa da quale pagina arrivi. «Ferma» interrompe la risposta; «Apri nella chat completa» porta la stessa domanda nella pagina dell'Assistente.",
                ]),
                ("nota", "Vedi solo i passi che puoi fare con i tuoi permessi. Nelle pagine senza guida dinamica trovi i capitoli della guida del modulo."),
            ],
        },
        {
            "id": "come-faccio",
            "titolo": "Chiedere «come faccio a…»",
            "blocchi": [
                ("passi", [
                    "Apri l'assistente (stella in alto o Alt+A) e scrivi cosa vuoi fare, per esempio «come registro la lettura di un contatore?».",
                    "La risposta sono i passi della guida del modulo, al massimo 8, con i nomi dei pulsanti tra «» e il link «Guida completa».",
                    "Sotto la risposta trovi la pagina e il nome esatto del pulsante: clicca «Apri la pagina».",
                    "Se leggi «La guida non lo descrive», apri la guida indicata: l'assistente non inventa i passi che mancano.",
                    "Se compare «Non hai il permesso», chiedilo a chi è indicato nel riquadro.",
                    "Se sotto la risposta compare «Controllo la risposta sulle fonti…», aspetta: l'assistente la sta riscrivendo senza i nomi, i numeri o i codici che non ha trovato nelle fonti.",
                    "Se in fondo leggi «Controllo automatico», gli elementi elencati non sono nelle fonti del portale: verificali prima di usarli.",
                ]),
            ],
        },
    ],
    "admin": [
        {
            "id": "config",
            "titolo": "Dove gira e come si configura",
            "blocchi": [
                ("ul", [
                    "Il modello di linguaggio gira su un server interno (Ollama); l'indirizzo è in OLLAMA_BASE_URL nel .env.",
                    "Le procedure SGI vengono indicizzate di notte: le risposte sulle procedure dipendono da questo indice.",
                    "Anche le risorse della stanza Sapere (bacheca e self-help, compreso il testo di PDF, Word e file di testo fino a 25 MB) "
                    "i cataloghi e le dispense dei corsi entrano nell'indice: una risorsa nuova o modificata viene ripresa entro pochi minuti. "
                    "Ognuno vede nelle risposte solo le risorse aperte al suo ruolo. Si spegne con OLLAMA_RAG_RISORSE_ENABLED=False.",
                    "Indice e vettori dei documenti stanno in una cartella fuori dalla release, che un aggiornamento non cancella: "
                    "media_private\\rag accanto alla cartella media del portale (installazione standard: C:\\PortaleNovicrom\\prod\\media_private\\rag). "
                    "Dentro: indice_rag.bin, indice_rag.firma e vettori_<modello>.npz. Si scrivono alla prima ricostruzione dell'indice "
                    "(task «ai_indice_rag_file» del qcluster ogni 15 minuti, oppure «🧠 Re-index SGI» nella Centrale di comando). "
                    "Una cartella diversa si sceglie nel .env con OLLAMA_EMBED_STORE_DIR e OLLAMA_RAG_INDEX_FILE.",
                    "Le FAQ suggerite dai 👎 si approvano in Amministrazione → «FAQ & Knowledge AI».",
                    "«Cosa faccio qui?»: stato e passi di una pagina li dichiara il modulo in <app>/guida_dinamica.py (registro in core/guida_dinamica.py); "
                    "il server li rilegge con i permessi di chi chiede e nell'audit restano solo pagina e numero di passi. I moduli senza registro mostrano i capitoli del Centro guide.",
                    "In Gestione AI → Suggerimenti, «Pagine dove Cosa faccio qui? non è bastato» elenca le pagine con più «No»: «Crea bozza» prepara una FAQ spenta da completare e attivare.",
                    "Se il server degli embeddings non risponde, dopo 2 errori l'assistente lavora per 2 minuti solo con parole chiave e BM25 invece di aspettare a ogni domanda (OLLAMA_EMBED_BREAKER_FAILURES, OLLAMA_EMBED_BREAKER_SECONDS).",
                    "Prima di un rilascio: ai_eval --guida (pulsante atteso per pagina), --rag-guide (guida attesa per «come faccio a…»), --rag e --rag-sgi.",
                    "Qualità delle risposte: ai_eval --risposte interroga il modello vero sulle domande «come faccio a…» e conta i pulsanti citati che non esistono nella guida (--salva file.md per leggere le risposte). "
                    "Se una risposta inventa un pulsante, quasi sempre la guida del modulo non lo nomina: va scritto lì.",
                    "ai_eval --risposte --tipi dati,documenti,assente misura anche le risposte sui dati dei moduli, sui documenti SGI e sulle domande senza dati (casi sintetici in golden_risposte.jsonl). "
                    "Per confrontare un altro modello già scaricato su Ollama: variabile OLLAMA_CHAT_MODEL del processo prima del comando.",
                    "Controllo sulle fonti (OLLAMA_VERIFICA_RISPOSTA, acceso): pulsanti, numeri e codici di documento della risposta che non sono nel contesto la fanno riscrivere una volta; il resto è segnalato all'utente. Nell'audit restano solo i conteggi (verifica_difetti, verifica_riscritta, verifica_residui).",
                    "Ai copiloti dei moduli (triage ticket, anomalie, incidenti…) il testo dell'utente arriva intero fino a 12.000 caratteri (OLLAMA_COPILOTA_MAX_PROMPT_CHARS); ai_eval --risposte --tipi copiloti li prova con dati sintetici.",
                    "Il Setup Wizard (Server Dashboard → Assistente AI) ha la verifica completa e la modifica della configurazione AI.",
                    "Chi lo usa: con il sistema «Ruoli e permessi» acceso servono il permesso «vedere» su Assistente AI, che hanno "
                    "le posizioni dell'organigramma, la Direzione e l'Amministratore; il ruolo base Operatore non lo ha. "
                    "L'assistente risponde solo con i dati dei moduli che la persona vede, e alle domande «posso…?» dice "
                    "anche da quali ruoli arrivano i suoi permessi.",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "L'assistente non risponde o risponde «servizio non disponibile»",
            "fare": [
                "Controlla che il server AI sia acceso e raggiungibile dal server del portale.",
                "Setup Wizard → Server Dashboard → «Assistente AI»: lancia la verifica.",
                "Amministrazione → Monitoring → Centrale di comando: guarda lo stato del controllo AI.",
            ],
        },
        {
            "sintomo": "La prima risposta è lenta (decine di secondi)",
            "fare": [
                "Subito dopo un aggiornamento o un riavvio il portale prepara l'indice dei documenti: le prime risposte possono essere più lente, poi tornano normali. "
                "Dal 10/12/2026 indice e vettori restano fra un aggiornamento e l'altro (cartella media_private\\rag fuori dalla release): "
                "se la cartella non c'è ancora, compare alla prima ricostruzione.",
                "Dopo un aggiornamento che cambia l'indice lancia l'indicizzazione dal terminale del Setup Wizard (preset AI/RAG, index_sgi_documents).",
                "Se resta lenta: Centrale di comando → controllo AI (server AI spento o modello da ricaricare) e verifica che il qcluster giri (tiene caldo il modello).",
            ],
        },
        {
            "sintomo": "Il riquadro «Il tuo brief di oggi» resta su «Preparo il riepilogo del giorno…»",
            "fare": [
                "La prima volta del giorno il brief si prepara in background (circa mezzo minuto): intanto puoi usare la pagina, il riquadro si aggiorna da solo.",
                "Dopo circa due minuti senza risposta compare «Brief non disponibile al momento»: il server AI è lento o spento, controlla la Centrale di comando.",
                "Se l'AI non ha risposto il testo di riserva resta solo 10 minuti: poi il brief viene richiesto di nuovo.",
            ],
        },
        {
            "sintomo": "Scrivendo dal riquadro «Cosa faccio qui?» la chat rispondeva «errore 403»",
            "fare": [
                "Corretto: la domanda partiva prima che la pagina avesse il codice di sicurezza della sessione. Se ricapita ricarica la pagina (Ctrl+F5) e riprova.",
            ],
        },
        {
            "sintomo": "Nel pannello «Cosa faccio qui?» la chat dice «Non hai accesso all'Assistente»",
            "fare": [
                "Stato e passi della pagina li vedono tutti; la chat richiede l'accesso al modulo Assistente AI. Chiedilo a chi gestisce i permessi.",
                "Se la risposta non arriva, premi «Apri nella chat completa»: si apre la pagina dell'Assistente con la stessa domanda.",
            ],
        },
        {
            "sintomo": "Non conosce una procedura nuova",
            "fare": [
                "Controlla in Presa visione procedure → «Log sync» che il documento sia stato letto.",
                "Aspetta l'indicizzazione notturna, oppure lanciala a mano dal terminale del Setup Wizard (preset AI/RAG).",
            ],
        },
    ],
}
