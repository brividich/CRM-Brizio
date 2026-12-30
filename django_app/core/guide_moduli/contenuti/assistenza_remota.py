GUIDA = {
    "slug": "assistenza_remota",
    "titolo": "Assistenza remota",
    "area": "IT e sicurezza informatica",
    "sintesi": "Chiedere aiuto con un clic e far collegare un tecnico IT al proprio PC.",
    "parole": "assistenza remota aiuto supporto tecnico pc collegamento msra teams vpn",
    "url": "assistenza_remota:lista",
    "prefissi": ("/assistenza-remota/",),
    "dettaglio": [],
    "uso": [
        {
            "id": "chiedere",
            "titolo": "Chiedere assistenza",
            "blocchi": [
                ("passi", [
                    "Premi «Richiedi assistenza»: è l'icona con le cuffie in alto a destra, oppure il pulsante nella pagina di login.",
                    "Se il browser chiede di aprire «CNHub Assistenza», premi «Apri».",
                    "Lascia aperta la finestra «Assistenza remota di Windows». L'ufficio IT riceve l'avviso.",
                    "Quando Windows chiede se consentire il collegamento, controlla il nome e premi «Sì». Senza il tuo «Sì» nessuno vede il PC.",
                ]),
                ("p", "La finestra del portale mostra a che punto è: «In preparazione», «In attesa del tecnico», «Presa in carico», «Chiusa». Puoi cambiare pagina: un pallino verde sulle cuffie ricorda che la richiesta è aperta."),
                ("nota", "Funziona in azienda o con la VPN collegata. L'invito vale un'ora."),
            ],
        },
        {
            "id": "collegarsi",
            "titolo": "Per i tecnici: collegarsi",
            "blocchi": [
                ("passi", [
                    "Apri la richiesta dalla notifica del portale o da Teams, oppure da IT › Assistenza remota.",
                    "Premi «Collegati». La richiesta diventa tua: se un collega ha premuto prima, vedi il suo nome.",
                    "Aspetta il «Sì» del dipendente. Finito il lavoro premi «Chiudi».",
                ]),
                ("nota", "«Non verificato (senza login)» vuol dire che nome e PC li dichiara il computer: prima di collegarti senti la persona."),
                ("p", "Il codice si usa una volta sola. Se il collegamento cade, chiudi la richiesta e fanne fare una nuova."),
            ],
        },
    ],
    "admin": [
        {
            "id": "tecnici",
            "titolo": "Decidere chi può collegarsi",
            "blocchi": [
                ("passi", [
                    "Apri Amministrazione › ACL canonico › «User Override» e cerca la persona.",
                    "Nel modulo «Assistenza remota» metti ALLOW su «Collegarsi ai PC».",
                ]),
                ("nota", "Vale solo il permesso dato alla persona: ruoli, amministratori e superuser non lo ereditano. Le stesse persone ricevono le notifiche; i membri della chat Teams si gestiscono in Teams."),
            ],
        },
        {
            "id": "accendere",
            "titolo": "Accendere il servizio",
            "blocchi": [
                ("def", [
                    ("ASSISTENZA_REMOTA_ATTIVA", "1 = il pulsante compare. Accendilo dopo aver installato gli script sui PC."),
                    ("ASSISTENZA_REMOTA_RETI", "reti dei PC e della VPN, separate da virgola."),
                    ("ASSISTENZA_REMOTA_PROXY_IPS", "IP di tutti i connettori Entra Application Proxy e del server del portale. Vuoto = servizio chiuso."),
                    ("ASSISTENZA_REMOTA_SHARE", "cartella condivisa degli inviti, per la pulizia."),
                    ("ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL", "indirizzo del flusso Teams: è un segreto."),
                ]),
                ("p", "Script, GPO, permessi della cartella e flusso Teams sono descritti in docs/assistenza_remota/GUIDA_GPO.md."),
                ("nota", "Se si installa un connettore Entra su un altro server, aggiungi subito il suo IP: altrimenti da internet si potrebbe chiedere assistenza senza login."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Il pulsante non compare nella pagina di login",
            "fare": [
                "Controlla che ASSISTENZA_REMOTA_ATTIVA valga 1 e che il PC sia in una rete di ASSISTENZA_REMOTA_RETI.",
                "Se l'audit mostra 127.0.0.1 per tutti, IIS non passa l'IP vero: ripristina la regola IpClientReale in web.config.",
            ],
        },
        {
            "sintomo": "Dopo un minuto dice che il programma non ha risposto",
            "fare": [
                "Sul PC deve esistere C:\\Program Files\\CNHub\\cnassist.ps1 e il protocollo cnassist.",
                "Il PC deve raggiungere la cartella condivisa e la persona deve poterci creare file.",
            ],
        },
        {
            "sintomo": "Arriva la notifica nel portale ma non su Teams",
            "fare": [
                "Controlla in Power Automate che il flusso sia acceso e che il suo proprietario sia ancora attivo.",
                "Il portale riprova per circa mezz'ora; nei log c'è solo il tipo di errore, mai l'indirizzo.",
            ],
        },
        {
            "sintomo": "Nella cartella condivisa restano file",
            "fare": [
                "Controlla che la pianificazione assistenza_remota_pulizia giri e che l'account del servizio django-q possa eliminare nella cartella.",
            ],
        },
    ],
}
