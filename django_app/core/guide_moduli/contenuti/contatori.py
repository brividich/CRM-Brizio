GUIDA = {
    "slug": "contatori",
    "titolo": "Contatori IT",
    "area": "IT e sicurezza informatica",
    "sintesi": "Contatori delle stampanti multifunzione, fatture del fornitore e monitoraggio di rete, UPS e apparati via SNMP.",
    "parole": "contatori mfc stampante stampanti copie toner snmp ups switch fattura copylab canon mappa telecamere planimetria",
    "url": "contatori:dashboard",
    "prefissi": ("/contatori/",),
    "dettaglio": [("Guida di Contatori IT", "contatori:guida")],
    "uso": [
        {
            "id": "consultare",
            "titolo": "Consultare contatori e apparati",
            "blocchi": [
                ("ul", [
                    "Il cruscotto mostra le multifunzione (MFC) con le ultime letture, i toner e lo stato degli apparati monitorati.",
                    "Clicca una MFC per la scheda: letture trimestrali con le copie e i trimestri mancanti, letture mensili, fatture del contratto, consumabili, asset collegato; «Esporta storico» scarica tutto in Excel.",
                    "«Letture» → Registro letture: tutte le MFC per trimestre, con le letture mancanti e i cali in evidenza; nel trimestre in corso senza lettura compare in grigio l'ultima lettura mensile, provvisoria. «Nuova lettura» precompila i contatori dalla lettura mensile SNMP (per un trimestre chiuso quella del primo giorno del trimestre dopo). «Tutte le MFC di un trimestre» inserisce le letture di più stampanti in una pagina.",
                    "Scheda di un dispositivo SNMP: uptime e «Risposte ultime 24 ore / 7 giorni», cioè quante interrogazioni hanno avuto risposta (sotto il 95% in rosso).",
                    "Le letture si fanno da sole ogni mese il giorno 1 a mezzanotte; le macchine spente vengono riprovate ogni 15 minuti fino al giorno 7.",
                    "«Consumabili»: «Da ordinare» conta le MFC con un consumabile al 15% o meno, «Finiscono entro 30 giorni» quelle con un consumabile che si esaurisce a breve (stima), «Senza lettura recente» quelle mai lette o non lette da oltre 7 giorni; un clic sul riquadro mostra solo quelle.",
                    "«Fabbisogno»: per ogni consumabile quante MFC lo usano, la durata media tra due sostituzioni, i pezzi stimati all'anno e quanti finiscono entro 30 e 60 giorni.",
                    "«Mensili»: le letture mensili per mese (MFC × 12 mesi, o l'anno scelto), con i mesi mancanti in giallo, le copie del mese in fondo e, sotto ogni mese, l'Excel della mail mensile.",
                    "«Scarica Excel» in Consumabili, Fabbisogno, Registro letture, Gestisci letture, Stampanti MFC, Monitor SNMP e Archivio fatture scarica tutte le righe con i filtri della pagina.",
                    "«Apri ticket» nella scheda MFC e nel pannello laterale apre il form del nuovo ticket IT già compilato (MFC, asset, avviso critico, consumabili sotto soglia, stato SNMP): controlli e invii tu.",
                    "Monitor SNMP: i riquadri Operativi, Attenzione, Errori e Non interrogati sono gli stessi numeri di «Stato flotta» della Centrale e un clic mostra quegli apparati; il filtro «Stato» ha le stesse voci.",
                    "Un clic su una riga di Stampanti MFC, Monitor SNMP, Consumabili o «Parco MFC» apre il pannello laterale con stato, ultima lettura, consumabili, avvisi aperti e asset; ← → scorrono le righe, Esc chiude. «Raggruppa ▾» divide le righe per colonna.",
                    "Azioni su più righe (caselle a sinistra, nessuna spuntata all'apertura): Consumabili «Leggi ora le selezionate» e «Prepara richiesta ordine» (CSV), Stampanti MFC «Collega gli asset proposti» (prima l'anteprima, poi «Conferma i collegamenti»), Discovery «Correggi gli IP selezionati», letture da confermare e «Elimina selezionate» in Gestisci letture.",
                    "Nella Centrale il flusso dei dati (famiglie di apparati → risultati) e la mappa della flotta: un riquadro per apparato colorato per stato, con filtri, ricerca per nome o IP e pannello laterale al clic.",
                    "La scheda di un dispositivo ha il quadro del suo tipo (UPS, firewall, switch, server, NAS, videosorveglianza, sensori): gli indicatori che contano per quell'apparato e i collegamenti alle pagine giuste, dai dati già salvati. La scheda MFC ha la barra «MFC · vai a».",
                    "Ogni scheda mostra l'apparato disegnato (MFC con toner e cassetti, pannello delle porte di firewall e switch, UPS, NAS, server). «Modifica porte» descrive cosa c'è collegato a ogni porta, con proposte dalla tabella MAC; «Topologia» nella barra mostra l'albero della rete da Internet agli apparati. Pannello, elenchi e albero si adattano al numero di porte e allo schermo; sul telefono «Modifica porte» mostra una scheda per porta.",
                    "«? Guida» nella barra del modulo apre la guida completa da qualunque pagina.",
                ]),
            ],
        },
        {
            "id": "asset-soc",
            "titolo": "Asset e sicurezza di un apparato",
            "blocchi": [
                ("ul", [
                    "Nella scheda di un apparato, «Asset collegato» mostra l'asset dell'inventario; se apparato e asset hanno seriale, modello, IP o posizione diversi compare «Apparato e inventario non dicono la stessa cosa»: «Allinea dalla scheda asset» porta dove si applica la correzione.",
                    "Apparato senza asset: «Collega» (asset proposto) o «Crea l'asset», che lo crea con i dati letti e il punto rete con l'IP.",
                    "Riquadro «Sicurezza»: SNMP senza cifratura o community predefinita; con accesso al SOC anche firmware, CVE e alert aperti.",
                    "Firewall, switch, server, storage, UPS e videoregistratori che non rispondono per due controlli aprono un alert nel SOC, che si chiude da solo quando tornano raggiungibili.",
                    "Firebox WatchGuard: riquadro «Firebox WatchGuard» con Fireware attivo e di backup, firme GAV/IPS, scadenza LiveSecurity, tunnel IPsec, CPU 1/5/15 minuti e avvisi PSIRT che lo colpiscono; firme ferme, LiveSecurity in scadenza, tunnel scesi, CPU alta e riavvio vanno al SOC (soglie in SOC › Impostazioni › «Firebox WatchGuard»).",
                ]),
            ],
        },
        {
            "id": "lettura",
            "titolo": "Inserire una lettura a mano",
            "blocchi": [
                ("passi", [
                    "Apri la scheda della MFC e scegli il trimestre.",
                    "Scrivi i contatori letti sul display della macchina e salva.",
                    "Se un contatore è più basso del precedente il portale si ferma e chiede conferma (azzeramento o sostituzione macchina).",
                    "Il calo resta nei «Cali di lettura» della Centrale finché non lo segni: «Azzeramento o sostituzione? Segna come spiegato», scrivi il motivo e conferma.",
                ]),
            ],
        },
        {
            "id": "stampanti-avvisi",
            "titolo": "Una stampante: avvisi, cassetti e quando finisce il toner",
            "blocchi": [
                ("passi", [
                    "Apri la scheda della MFC (o la stampante dal Monitor SNMP): il pannello è lo stesso.",
                    "«La stampante adesso» dice lo stato, cosa c'è scritto sul display e cosa va sistemato (carta inceppata, sportello aperto, cassetto vuoto).",
                    "«Registro avvisi» elenca gli avvisi con quando sono comparsi, quando sono spariti e quanto sono durati.",
                    "Sotto ogni toner «Finisce verso il» dice la data prevista di esaurimento, calcolata sul consumo dall'ultima sostituzione.",
                    "«Sostituzioni consumabili» elenca i cambi di toner e degli altri consumabili (riconosciuti quando il livello risale di più di 5 punti), con quanto è durato il precedente e quanti cambi negli ultimi 12 mesi.",
                ]),
            ],
        },
        {
            "id": "asset-critici",
            "titolo": "Sapere subito se una telecamera o un asset critico sparisce dalla rete",
            "blocchi": [
                ("passi", [
                    "Contatori IT → «Asset critici». In alto «Da fare adesso» dice cosa serve, dalla cosa più urgente, ognuna con "
                    "il suo pulsante; con la barra «Messa a punto N di 7» e «Tutti i passi della messa a punto» segui la configurazione.",
                    "In «Da mettere sotto sorveglianza» spunta gli asset (IP, switch e porta arrivano dal punto rete o dalla tabella "
                    "MAC degli switch), se vuoi indica la porta TCP 554 e premi «Metti sotto sorveglianza». Altri tipi: Impostazioni › "
                    "«Tipi di asset da proporre» o il codice asset.",
                    "Se compare «Switch non nel Monitor SNMP», premi «Aggiungi al Monitor»: senza, la porta dello switch non si controlla.",
                    "In «Impostazioni» scrivi chi deve ricevere le email, salva e premi «Prova l'allarme» (sotto i destinatari, o in alto "
                    "a destra): deve arrivare l'email «[PROVA]» con la fascia colorata, i dati in tabella e i controlli col bollino. "
                    "Accanto al pulsante c'è l'esito dell'ultima prova. Il pulsante serve il permesso «Contatori - Gestione»: senza, è grigio.",
                    "Quando arriva un avviso: «Cosa controllare» (o «Perché?» per un asset in attenzione) sulla riga apre la lista "
                    "di verifiche presa dai controlli falliti; spunta quello che hai visto, scrivi cosa hai trovato e scegli «Salva e me ne "
                    "occupo», «Salva e apri il ticket» o «Salva e ricontrolla ora». Le spunte restano nello storico («Verifiche sul posto»).",
                    "Il pulsante a destra di ogni riga cambia con lo stato: «Termina ora» per una manutenzione, «Completa l'IP» o «Indica "
                    "lo switch» se mancano. Il «?» accanto a colonne e campi spiega con un esempio cosa vuol dire o cosa scrivere.",
                ]),
                ("nota", "Ogni 2 minuti: ping, porta TCP, SNMP, porta dello switch e, se indicati, controlli SNMP in più (dischi, "
                         "giorni di archivio dell'NVR), immagine ferma o nera della telecamera e UPS a batteria (causa «mancanza "
                         "corrente»). Senza «Me ne occupo» entro 30 minuti l'avviso va al secondo livello, anche su Teams; il primo "
                         "giorno feriale del mese parte la prova dell'allarme da confermare con «Ho ricevuto». Dopo 3 giri di fila andati male (circa 6 minuti) partono email e Telegram (uno solo per tutti gli "
                         "asset caduti insieme, come il ticket), notifica e alert SOC, a qualsiasi ora; senza presa in carico l'avviso si ripete ogni 4 ore. "
                         "Al ritorno l'alert si chiude da solo e l'eventuale ticket passa a «Risolto». Il primo del mese arriva il "
                         "rapporto PDF; reception e sicurezza vedono il «Semaforo asset critici»."),
            ],
        },
    ],
    "admin": [
        {
            "id": "storico-rilevazioni",
            "titolo": "Quanto storico SNMP conservare",
            "blocchi": [
                ("passi", [
                    "Configurazione → «Impostazioni», riquadro dei parametri SNMP.",
                    "«TVCC - Storico rilevazioni (giorni)»: NVR e telecamere (predefinito 14).",
                    "«Altri apparati - Storico rilevazioni (giorni)»: stampanti, switch, server e gli altri apparati. "
                    "0 = conserva tutto (di serie); altrimenti minimo 60 giorni.",
                ]),
                ("nota", "La pulizia gira ogni notte alle 00:35 e tiene sempre l'ultima rilevazione di ogni apparato. "
                         "I dati di una stampante si salvano solo quando cambiano: le interrogazioni uguali compaiono come «Invariati»."),
            ],
        },
        {
            "id": "dispositivo",
            "titolo": "Aggiungere un apparato (MFC o dispositivo SNMP)",
            "blocchi": [
                ("passi", [
                    "Clicca «+ Nuovo» → «+ Apparato». In alternativa, dalla scheda di un asset IT non monitorato: «Monitora via SNMP».",
                    "Apparato: scegli l'asset del registro; nome, matricola, modello, reparto e IP vengono presi da lì. "
                    "Il tipo «Stampante MFC a contratto» crea una MFC, gli altri un dispositivo del Monitor SNMP.",
                    "Connessione: indirizzo, versione SNMP e credenziali (con SNMPv3 la community non serve).",
                    "Verifica: un solo pulsante legge identità, modello e valori. Scegli qui il modello.",
                    "Riepilogo: se viene proposto l'asset trovato per matricola o IP, clicca «Collega questo asset», poi conferma.",
                ]),
                ("nota", "La community SNMP non è scritta nel codice: si imposta in «Configurazione» → «Impostazioni» o per apparato e resta cifrata."),
            ],
        },
        {
            "id": "fatture",
            "titolo": "Fatture del fornitore",
            "blocchi": [
                ("p", "«Fatture» → nuova fattura: si può caricare la fattura elettronica (XML o PDF di stampa) e il portale compila le righe. "
                      "La «Riconciliazione» confronta per trimestre le letture fatturate con quelle interne. I dettagli sono nella guida della riconciliazione."),
                ("passi", [
                    "Più fatture insieme (es. i trimestri passati): «Fatture» → «Importa più fatture», scegli tutti i file e premi «Leggi le fatture».",
                    "Controlla l'anteprima: le «pronte» sono già selezionate, le «da verificare» si aprono una alla volta.",
                    "«Salva le fatture selezionate»: ognuna passa gli stessi controlli della pagina singola.",
                ]),
            ],
        },
        {
            "id": "mail-letture-mensili",
            "titolo": "Mail delle letture mensili",
            "blocchi": [
                ("p", "Quando tutte le MFC attive con IP hanno la lettura del mese parte una mail con i quattro contatori, "
                      "le copie del mese di ogni MFC, l'Excel allegato e il link alle letture mensili. Se il giorno 7 "
                      "dalle 23:00 ne manca ancora qualcuna parte una mail con le mancanti e il motivo; se poi l'ultima "
                      "rientra arriva anche quella completa."),
                ("passi", [
                    "Amministrazione → Automazioni → «Pianificati» → «contatori letture mensili» → «Modifica».",
                    "Scrivi i destinatari (virgola, punto e virgola o a capo) e salva. Oggetto, introduzione e nota sono facoltativi.",
                ]),
                ("nota", "Senza destinatari la mail non parte: non va agli amministratori di sistema. Flusso spento, "
                         "«mail disattivata» e destinatari aggiunti o tolti valgono anche per la mail che parte "
                         "quando l'ultima MFC viene letta in ritardo."),
            ],
        },
        {
            "id": "sorveglianza-guardia",
            "titolo": "Sorveglianza degli asset critici: attivazione e guardia",
            "blocchi": [
                ("passi", [
                    "Dopo il deploy: migrazioni e «Sincronizza schedule» (nuova schedule contatori_sorveglianza, ogni 2 minuti).",
                    "Utilità di pianificazione di Windows, ogni 10 minuti, con l'utente del servizio: "
                    "python django_app\\manage.py sorveglianza_guardia — avvisa se i giri si fermano anche quando il qcluster è spento.",
                    "In «Asset critici» → «Impostazioni»: destinatari, giri prima dell'avviso, ripetizione, ticket automatico, "
                    "tipi proposti, nuovi asset in automatico, rapporto mensile, secondo livello e minuti dell'escalation, flusso "
                    "Teams (da Automazioni), Telegram (spento di default; token e chat nel .env: TELEGRAM_BOT_TOKEN, "
                    "TELEGRAM_CHAT_ID; «Prova invio»; «Risposte alle domande nel gruppo» = /menu nel gruppo con le "
                    "domande preimpostate, risposta entro un minuto con le voci fatte e da fare, le cadute del giorno, gli alert e i backup per nome, schedule core_telegram_domande), fotogrammi, prova mensile; poi «Prova l'allarme».",
                    "Mappa degli asset critici («Mappa telecamere»: voce nel menu di Contatori IT accanto ad «Asset critici», voce del "
                    "menu principale accanto al Semaforo, pulsante in Asset critici, Ctrl+K «mappa»; permesso del Semaforo): "
                    "clic sul punto = scheda a lato; filtri Tutti / Non funzionano / Attenzione / "
                    "Zone scoperte / piano; livelli «Coni di visuale» (acceso) e «Collegamenti agli switch» (acceso da solo se uno "
                    "switch è la causa comune); «Disegna i coni» con «Contatori - Gestione». I punti si collocano da Asset › Planimetrie.",
                    "Switch per SOC › Rete e VPN: «+ Aggiungi uno switch» (In rete adesso) o «Usa per la rete» nella scheda di un "
                    "apparato del Monitor SNMP: dati, «Prova la lettura» con OK/NO per ogni tabella, poi «Salva lo switch».",
                    "Per l'immagine delle telecamere: in «Modifica» l'indirizzo del fotogramma JPEG (dal manuale della telecamera) con "
                    "un utente di sola visione; il server del portale deve raggiungere la telecamera in HTTP. «Fotogramma» sulla riga "
                    "lo mostra a richiesta (non si salva) e registra chi guarda e quando (registro nella pagina e storico).",
                    "Switch e porta si compilano da soli quando due letture di fila della tabella MAC vedono l'asset sulla stessa porta "
                    "d'accesso (riga «compilati da soli» nello storico, autore «portale (automatico)»); chi li ha già non si tocca.",
                    "Monitor in reception: apri «Semaforo» › «Modalità monitor», poi «Schermo intero» e «Attiva il suono». In "
                    "Impostazioni › «Frase per chi guarda il Semaforo» scrivi cosa deve fare chi vede un rosso (chi chiamare, a che numero).",
                    "Reception e sicurezza: assegna il permesso «Contatori - Semaforo asset critici» (voce di menu «Semaforo asset "
                    "critici», sola lettura, senza IP). All'installazione lo ricevono solo i ruoli che hanno già la consultazione di Contatori.",
                ]),
                ("nota", "Il server del portale deve poter fare ping e aprire la porta TCP verso le telecamere; la porta dello switch "
                         "si legge con le credenziali SNMP dello switch già nel Monitor SNMP."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "«Fattura non importata: … formato non riconosciuto» con un PDF che a video sembra giusto",
            "perche": "il PDF è una ristampa («Microsoft Print to PDF») o una scansione: dentro ci sono disegni, non testo. Il portale lo legge con il riconoscimento del testo; se il server non lo ha installato, o la stampa è sbiadita, la lettura non riesce.",
            "fare": [
                "Carica l'XML della fattura elettronica (consigliato) o il PDF originale scaricato dal gestionale, non la sua ristampa.",
                "Se il PDF letto con il riconoscimento passa, controlla numero, matricole e letture prima di «Salva fattura»: compare l'avviso giallo «Il PDF non conteneva testo».",
            ],
        },
        {
            "sintomo": "Una telecamera è in «Attenzione» con «immagine ferma» ma sembra funzionare",
            "perche": "il fotogramma è identico da più del tempo impostato: telecamera bloccata, oppure inquadra una scena davvero immobile (es. di notte con poca luce).",
            "fare": [
                "Apri la telecamera e guarda se l'orologio sull'immagine avanza: se è fermo, riavviala.",
                "Se la scena è immobile per natura, alza Impostazioni › «Immagine ferma dopo» o togli l'indirizzo del fotogramma.",
            ],
        },
        {
            "sintomo": "«Da fare adesso» dice «Pianifica la guardia in Windows» o «La guardia di Windows non si vede da…»",
            "perche": "il comando sorveglianza_guardia non è passato negli ultimi 30 minuti: attività non pianificata, disattivata o che fallisce (utente, cartella o Python sbagliati).",
            "fare": [
                "Sul server apri l'Utilità di pianificazione e controlla l'attività ogni 10 minuti con il comando python django_app\\manage.py sorveglianza_guardia: ultima esecuzione e risultato (0 = riuscita).",
                "Dopo la prossima esecuzione riuscita la voce sparisce da sola.",
            ],
        },
        {
            "sintomo": "Non trovo il pulsante «Prova l'allarme»",
            "perche": "è in alto a destra e in «Impostazioni» sotto i destinatari; è grigio se manca il permesso «Contatori - Gestione».",
            "fare": [
                "Apri Contatori IT › Asset critici: «Prova l'allarme» accanto a Semaforo, Mappa e Rapporto, oppure in «Impostazioni».",
                "Se è grigio, chiedi il permesso «Contatori - Gestione» a chi gestisce gli accessi.",
                "Una prova già inviata ma non confermata si può rifare: nella messa a punto il passo diventa «Rifai la prova».",
            ],
        },
        {
            "sintomo": "La prova dell'allarme risulta «non confermata»",
            "perche": "nessuno ha premuto «Ho ricevuto la prova» nell'email: l'email non è arrivata, è finita nella posta indesiderata o nessuno l'ha letta.",
            "fare": [
                "Controlla i destinatari in Impostazioni e la posta indesiderata, poi rifai «Prova l'allarme».",
                "Chi riceve l'email deve avere il permesso «Contatori - Semaforo asset critici» per aprire la pagina di conferma.",
            ],
        },
        {
            "sintomo": "Una telecamera è spenta ma non è arrivato nessun avviso",
            "perche": "solo gli asset in «Asset critici» sono sorvegliati; senza IP né porta dello switch non si possono controllare, e in manutenzione gli avvisi tacciono.",
            "fare": [
                "Controlla che sia nell'elenco, «Sorveglianza attiva», con IP o switch e porta, e non in manutenzione.",
                "Guarda il banner in alto: se la sorveglianza è ferma, va riacceso il servizio delle attività pianificate.",
                "Premi «Prova l'allarme» e verifica che l'email arrivi ai destinatari indicati.",
            ],
        },
        {
            "sintomo": "Nella riga dell'asset compare «switch non indicato» o la porta dello switch non viene mai controllata",
            "perche": "lo switch non è nel Monitor SNMP, oppure il punto rete dell'asset non dice a quale switch e porta è collegato.",
            "fare": [
                "In «Switch non nel Monitor SNMP» premi «Aggiungi al Monitor» (serve l'IP nella scheda dello switch).",
                "Se sotto il nome compare «Dal tabella MAC: …» premi «Usa»; altrimenti indica switch e porta in «Modifica»: finiscono anche nella scheda asset.",
            ],
        },
        {
            "sintomo": "«Licenze degli apparati» apriva un elenco più lungo del numero",
            "perche": "l'elenco licenze ora si apre con «Solo licenze degli asset collegati ad apparati attivi», la stessa regola del numero.",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
                "Stampanti e archivio fatture si possono filtrare per fornitore: arrivandoci dalla scheda del fornitore il filtro è già messo.",
            ],
        },
        {
            "sintomo": "Un calo di lettura resta sempre in «Da fare»",
            "perche": "un contatore più basso della lettura prima può essere un refuso o un azzeramento vero. La lettura mensile automatica del giorno 1 viene salvata anche se un contatore è sceso, e compare qui.",
            "fare": [
                "Clicca la MFC nei «Cali di lettura» della Centrale: si apre «Gestisci letture» filtrato sulla stampante; se è un refuso correggi la lettura.",
                "Se il contatore è stato davvero azzerato o la macchina sostituita: «Azzeramento o sostituzione? Segna come spiegato», scrivi il motivo e premi «Segna come spiegato» (serve «Contatori - Gestione»).",
            ],
        },
        {
            "sintomo": 'Nella Centrale «ok» e «Operativi» danno numeri diversi',
            "fare": [
                "Ora sono lo stesso numero: un apparato non interrogato da oltre i giorni di soglia conta tra i «Non interrogati», anche se l'ultimo controllo era riuscito.",
            ],
        },
        {
            "sintomo": "Un apparato è in errore SNMP",
            "perche": "il codice dell'errore dice la causa.",
            "fare": [
                "Leggi il codice nella scheda: SNMP-001 indirizzo non valido, 002 nome non risolto, 003 nessuna risposta (spesso community sbagliata), "
                "004 credenziali v3 rifiutate, 005 dato non disponibile, 006 valore non valido, 007 permessi/gestori ammessi sull'apparato, 008 credenziali mancanti, "
                "009 SNMPv3: apparato raggiungibile ma credenziali scartate (protocollo o chiave di cifratura), 010 nessuna risposta SNMPv3 (rete, firewall, SNMPv3 non attivo).",
                "Per 003: controlla che l'apparato sia acceso e raggiungibile (ping) e che la community sia quella giusta.",
                "Per 007: sull'apparato va autorizzato l'indirizzo del server del portale come gestore SNMP.",
            ],
        },
        {
            "sintomo": "La scheda dello switch non dice chi è collegato alle porte",
            "perche": "la tabella MAC si legge ogni 15 minuti dalle 6 alle 20 (lunedì-sabato) solo dagli apparati di categoria «Rete» attivi e raggiungibili.",
            "fare": [
                "Controlla che lo switch sia di categoria «Rete» e risponda via SNMP.",
                "L'interruttore è nel SOC: «Impostazioni» → «Apparati di rete» → «Leggi la tabella MAC degli switch». A mano: manage.py soc_api_sync --solo switch.",
                "Un PC «non riconosciuto» ha un MAC che il portale non conosce: arriva da Intune, da WatchGuard o dal punto rete dell'asset.",
                "Gli switch Cisco con tabella MAC separata per VLAN (community@vlan) non sono coperti.",
                "Esito «lettura parziale»: lo switch ha smesso di rispondere a metà; restano le porte della lettura precedente e si riprova alla lettura dopo.",
            ],
        },
        {
            "sintomo": "Il SOC segnala «Apparato non raggiungibile»",
            "perche": "un apparato di rete non ha risposto per più controlli di fila.",
            "fare": [
                "Apri la scheda dell'apparato da Contatori IT: l'errore SNMP dice se è rete, credenziali o apparato spento.",
                "Quando l'apparato risponde di nuovo l'alert si chiude da solo; se è stato tolto, disattivalo dalla sua scheda.",
                "Il numero di controlli o l'interruttore si cambiano nel SOC: «Impostazioni» → «Apparati di rete (Contatori IT)».",
            ],
        },
        {
            "sintomo": "Le letture mensili non sono arrivate",
            "fare": [
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla i lavori dei contatori.",
                "Se il cluster è fermo segui «Le automazioni non partono» nel Manuale di emergenza.",
                "Stampanti MFC → filtro «Lettura» = «Mensile mm/aaaa mancante» elenca le MFC ancora senza la lettura del mese; «Mensili» mostra in giallo i mesi mancanti di ogni MFC.",
                "Inserisci la lettura a mano dalla scheda MFC.",
            ],
        },
        {
            "sintomo": "La mail delle letture mensili non è arrivata",
            "fare": [
                "Controlla i destinatari in Automazioni → «Pianificati» → «contatori letture mensili» → «Modifica»: vuoti = nessun invio.",
                "La mail parte solo quando tutte le MFC attive con IP sono lette, oppure il giorno 7 dalle 23:00 con le mancanti.",
                "Se i destinatari sono stati aggiunti dopo, la mail parte al giro successivo del recupero (ogni 15 minuti fino al giorno 7).",
            ],
        },
    ],
}
