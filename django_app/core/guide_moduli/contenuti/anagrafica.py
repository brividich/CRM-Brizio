GUIDA = {
    "slug": "anagrafica",
    "titolo": "Anagrafica HR",
    "area": "Persone e HR",
    "sintesi": "Dipendenti, organigramma, formazione, visite mediche, documenti e skill matrix.",
    "parole": "anagrafica dipendente dipendenti organigramma reparto area mansione formazione corso visita medica skill matrix",
    "url": "anagrafica:index",
    "prefissi": ("/anagrafica/", "/organigramma", "/rubrica"),
    "dettaglio": [
        ("Persone e account", "anagrafica:guida_persone_account"),
        ("Formazione d'aula", "anagrafica:formazione_guida"),
        ("Formazione online", "anagrafica:formazione_online_guida"),
    ],
    "uso": [
        {
            "id": "lezione-online-partecipante",
            "titolo": "Lezione online di un'edizione: slide e test",
            "blocchi": [
                ("p", "Se sei iscritto a un'edizione con lezione online ricevi una notifica nel portale (il portale non "
                      "manda email: l'eventuale mail arriva dall'azienda). La trovi anche in «Le mie attività» e in "
                      "Formazione → I miei corsi online."),
                ("ul", [
                    "Le slide si guardano in ordine; «Avanti» vale subito, senza tempo minimo sulla slide.",
                    "Puoi interrompere quando vuoi: riaprendo il link riparti dalla slide a cui eri arrivato.",
                    "Dopo l'ultima slide si apre il test: rispondi a tutte le domande e premi «Consegna il test». "
                    "Quando una domanda ha più risposte giuste lo dice sotto il testo: vanno scelte tutte.",
                    "Superi il test con la percentuale indicata (di solito 70%). Se non lo superi puoi riprovare finché "
                    "hai tentativi; finiti quelli, il responsabile della formazione può concedertene un altro.",
                    "Passata la scadenza la lezione si blocca e risulti «Non fatto in tempo»: per recuperare serve "
                    "l'iscrizione a un'altra edizione.",
                ]),
                ("nota", "Superato il test, presenza ed esito sono registrati sull'edizione; il corso entra nel tuo "
                         "libretto quando il responsabile registra il completamento."),
            ],
        },
        {
            "id": "menu",
            "titolo": "Come è organizzato il menu",
            "blocchi": [
                ("def", [
                    ("Due righe", "la prima riga ha le grandi sezioni: un clic apre la sezione. La seconda riga mostra "
                                  "le sue parti a sinistra e le pagine della parte scelta a destra. Il numero arancione "
                                  "indica le cose da gestire. Se lo schermo è stretto, le righe si adattano da sole."),
                    ("Persone", "Dipendenti (elenco, il mio team, nuovo dipendente, ex dipendenti, documenti) e Ingressi "
                                "(recruiting, posizioni aperte, onboarding)."),
                    ("Organizzazione", "Struttura (struttura organizzativa, esplora la struttura, organigramma, prospetto "
                                       "dei cambiamenti, mansionario) e Reparti e costi (reparti, centri di costo)."),
                    ("Competenze", "Formazione (corsi, sessioni, e-learning, copertura); Qualifiche e certificati "
                                   "(Cruscotto, Matrice, Scadenzario, Sessioni di rinnovo, Per reparto, Catalogo); "
                                   "Skill Matrix (Skill Matrix MOD.187, Verifiche semestrali, Refresh del CAR, "
                                   "Copertura minima); Processi MOD.128 (processi qualificati, matrice processi, MOD.176). "
                                   "Qualifica = patentino o attestato con scadenza (carrellista, antincendio…); abilitazione "
                                   "macchina = livello I/L/U/O della Skill Matrix; certificazione MOD.128 = certificato "
                                   "individuale di un processo qualificato."),
                    ("Salute e sicurezza", "sette sezioni: Cruscotto (numeri che portano dove si lavora, conformità per mansione di "
                                           "rischio, «Da configurare»), Scadenzario, Conformità (schede Per persona, Per obbligo, "
                                           "Qualifiche), Sorveglianza sanitaria (Visite in scadenza, Sessioni, Referti), Cambi "
                                           "mansione, Rischi e mansioni (Mansioni di rischio, Fattori ed esposizioni, Categorie, "
                                           "Organigramma rischi), DPI. Le schede della sezione accesa stanno a destra delle sezioni. "
                                           "Il numero sulla sezione somma adempimenti aperti, scadenze scadute e referti "
                                           "da rivedere; le visite scadute sono già tra le scadenze."),
                    ("Numeri della dashboard", "dashboard HR, «In elenco» dei Dipendenti e cruscotto qualifiche contano solo "
                                               "le persone che il tuo ruolo vede (propri, team o tutti); la formazione "
                                               "compare solo a chi ha il permesso formazione. Le qualifiche contano solo "
                                               "l'ultima per persona e tipo, senza gli ex dipendenti."),
                    ("Amministrazione", "tre pagine: «Cedolini» (voci retributive del mese, con l'importazione del CSV "
                                        "dello studio paghe in fondo), «Ferie e permessi» (saldi ferie, ROL ed ex festività, "
                                        "con l'importazione del file cedolini, anche da SharePoint, in fondo) e «Anzianità di "
                                        "servizio» (prima assunzione e anno dei premi di anzianità). L'import dei "
                                        "contratti è in Impostazioni → Amministrazione e import."),
                    ("Report", "reportistica componibile ed export."),
                    ("Impostazioni", "cataloghi (ruoli, mansioni di rischio, aree, reparti) e permessi HR."),
                ]),
                ("p", "Vedi solo le voci per cui hai il permesso. Le voci con un codice di modulo (es. «Processi "
                      "qualificati» = MOD.128, «Skill Matrix» = MOD.187) lo spiegano al passaggio del mouse."),
                ("p", "Sul telefono il menu è un pulsante sotto la barra in alto che mostra la pagina aperta: "
                      "toccandolo si apre dal basso l'elenco di tutte le voci, divise per sezione "
                      "(Persone, Salute e sicurezza…), con «Filtra le voci» in cima."),
                ("p", "Prima di eliminare, togliere o chiudere qualcosa il portale chiede conferma in una finestra al "
                      "centro della pagina: il titolo dice cosa succede, sotto c'è cosa resta. Il pulsante rosso "
                      "(es. «Elimina», «Togli») esegue; «Annulla», Esc o un clic fuori la chiudono senza fare nulla. "
                      "Sulle azioni che cancellano il cursore parte su «Annulla», così Invio non conferma per sbaglio."),
            ],
        },
        {
            "id": "scheda",
            "titolo": "La scheda del dipendente",
            "blocchi": [
                ("p", "In alto trovi lo stato della persona: «In forza», «Uscita in corso» o «Cessato il …», e il semaforo "
                      "di conformità alla mansione (In regola con la mansione / Da completare / In scadenza / Non "
                      "conforme — verificare): un clic porta al riquadro «Idoneità e scadenze» del Riepilogo."),
                ("p", "Riepilogo › «✅ Idoneità e scadenze»: un giudizio solo e, sotto, l'elenco «Da fare» con una riga "
                      "per cosa (corso, visita, qualifica, DPI) anche se la richiedono più regole. Ogni riga dice lo "
                      "stato — «Mai fatto» (mai registrato), «Scade il …» (entro 90 giorni per corsi e qualifiche, 60 per "
                      "visite e DPI), «Scaduto il …», «Sospesa»/«Revocata» — e «Richiesto da» (es. «Corso obbligatorio "
                      "per tutti», «Mansione «X»», «Ruolo «Y»»). «Da completare» vuol dire che c'è solo roba mai fatta o in "
                      "scadenza; «Non conforme» che qualcosa è scaduto, sospeso o revocato. I bollini Formazione, Visite "
                      "mediche, Qualifiche e DPI aprono la scheda giusta. Sopra compare un avviso solo se manca la visita "
                      "del cambio mansione, c'è un giudizio di non idoneità o una deroga; sotto ci sono le «Scadenze di "
                      "questa scheda» con «Me ne occupo io»."),
                ("p", "In fondo al riquadro, «🛡 Mansione di rischio e profilo» si apre al clic: mansioni di rischio e "
                      "da dove vengono, aggiunte ed esclusioni individuali, profilo di rischio (fattori, DPI, visite, "
                      "esposizioni dirette), visite facoltative, segnalazioni del diario preposto e timeline sicurezza. "
                      "Le parti vuote non compaiono; dopo «Registra» o «Revoca» la sezione resta aperta."),
                ("p", "«🔀 Cambia mansione» apre il modulo «Nuovo spostamento» nella scheda Anagrafica, con il cursore "
                      "sulla mansione. Le azioni che chiudono o sospendono il rapporto (Avvia uscita dipendente…, "
                      "Disattiva account, Rimetti in forza) sono nel menu «Azioni ▾»: l'uscita si compila in una finestra "
                      "con motivo, data e restituzioni."),
                ("p", "Nella scheda Anagrafica, riquadro «Anagrafica aziendale», chi amministra l'anagrafica preme "
                      "«✏ Modifica»: si apre un pannello sulla destra con le schede Identità (nome, cognome, matricola, "
                      "username, email per le notifiche), Badge e contatti, Rapporto di lavoro, Organico e privacy, "
                      "Taglie. «Salva» registra tutte le schede insieme; «Annulla», ✕ o Esc chiudono senza salvare. "
                      "Nome e cognome si salvano in maiuscolo e passano sull'account portale, lo username anche. Ogni "
                      "correzione resta nel registro attività."),
                ("p", "Titolo di studio: nell'Anagrafica civile («✏ Modifica») si sceglie dall'elenco unico dei titoli "
                      "(campo «Titolo di studio», raggruppato per livello: Licenza media, Qualifica professionale (3 anni), "
                      "Diploma di scuola superiore (5 anni), Laurea (tipo da precisare), Laurea triennale, Laurea "
                      "magistrale / specialistica, Laurea magistrale a ciclo unico). Niente più testo libero: livello e "
                      "indirizzo seguono la voce scelta, un titolo per persona (il più alto). Se la scheda aveva un testo "
                      "che non è in elenco, il campo dice «oggi scritto: …, scegli la voce». Il titolo compare anche in "
                      "«In sintesi» del Riepilogo, nella stampa della scheda, nell'elenco (colonne «Titolo di studio» e "
                      "«Indirizzo di studio») e nel report «Titoli di studio del personale». L'elenco si gestisce da "
                      "Impostazioni › «Titoli di studio»."),
                ("p", "Reparto, area, mansione di rischio e ruolo si cambiano da «Spostamenti organizzativi»; un capo "
                      "diverso da quello dell'organigramma si indica da «Coerenza capi». La data di cessazione non si "
                      "scrive a mano: la registra «Avvia uscita dipendente…». Contratto e livello si cambiano dallo "
                      "storico contratti."),
                ("p", "«Escludi dai conteggi dell'organico» (pannello «✏ Modifica», scheda «Organico e privacy», con un motivo) serve "
                      "per chi ha una matricola ma non è organico. La "
                      "persona resta negli elenchi e in formazione, visite, DPI e scadenze (chi non ha matricola invece "
                      "ne è fuori, vedi sotto), ma non conta in: persone in "
                      "forza (home e cruscotto), «Attivi» e organico per reparto dell'elenco, report Organico e "
                      "turnover, Assunzioni e cessazioni, Parità di genere, indici infortuni. L'elenco mostra il riquadro "
                      "«Fuori conteggio»; la scheda dice «Escluso» o «Conteggiato»."),
                ("p", "«Persone › Dipendenti» elenca solo i dipendenti Novicrom: chi ha una matricola (operatori, "
                      "impiegati tecnici «T», amministrativi «A», direzione «DIR», somministrati). Chi non ha matricola "
                      "(amministratore delegato, RSPP esterno, consulenti) è un collaboratore esterno: sta nella pagina "
                      "«Collaboratori esterni» (riquadro nell'elenco e voce di menu in Persone), si trova con la ricerca, "
                      "ha scheda, documenti e storico, ma è solo una figura di riferimento: non compare mai tra i "
                      "candidati a corsi, qualifiche, visite, DPI, competenze e letture di procedure, non ha obblighi "
                      "né scadenze da seguire e non riceve solleciti. È sempre fuori da organico, report del "
                      "personale (Reportistica), conteggi per mansione, carico mansioni, monte ore CCNL ed elenchi delle "
                      "assenze; l'assistente AI li conta solo se glieli chiedi. Per riportarlo tra i dipendenti basta "
                      "scrivere la matricola nella scheda."),
                ("p", "La matricola si salva sempre come sul badge: «CNO» + numero senza zeri (CNO2051, CNOT123, "
                      "CNODIR001), comunque la scrivi. Nei confronti (timbrature, link aperto, QR d'aula) «CNO», spazi e "
                      "zeri iniziali non contano: «CNO 2051», «2051» e «0000002051» sono la stessa persona."),
                ("p", "«Non inviare mail del portale» (pannello «✏ Modifica», scheda «Mail», con un motivo) serve per "
                      "chi ha chiesto di non ricevere comunicazioni via email: nessuna mail del portale, da qualunque "
                      "modulo (assenze, formazione, DPI, avvisi…), parte verso i suoi indirizzi (email di notifica, "
                      "email account, email aziendale, login dell'account). La scheda «Mail» elenca gli indirizzi "
                      "interessati. Campanella e notifiche nel portale restano; parte solo il codice di accesso 2FA. "
                      "Se la mail era anche per altri, gli altri la ricevono. Una casella usata come email di notifica "
                      "anche da altre persone non viene fermata. Le mail fermate sono in Automazioni › «Mail inviate» "
                      "con esito «Non inviata». Nella scheda la riga «Mail del portale» dice «Non inviate» o «Inviate»."),
                ("p", "Nell'elenco dipendenti «Tipo contratto» e «Livello inquadramento» (solo con permesso HR) sono "
                      "quelli del contratto in corso nel riquadro «Contratto & Inquadramento» della scheda: si "
                      "correggono lì. Se i contratti sono tutti finiti vale l'ultimo."),
                ("p", "Il codice fiscale inserito o corretto nella scheda si aggiorna da solo anche sui contratti "
                      "già registrati della persona; se è vuoto o incompleto i contratti restano come sono."),
                ("p", "«Contratti da sistemare» (tessera e filtro dell'elenco dipendenti, solo con permesso HR) trova chi è "
                      "nell'organico e non ha un contratto in vigore, oppure ne ha uno a termine senza data di fine, "
                      "senza livello o senza CCNL; sotto il nome compare cosa manca. Si corregge dalla scheda, in "
                      "«Contratto & Inquadramento». Un contratto a termine senza data di fine si salva lo stesso, con un "
                      "avviso: senza quella data la scadenza non viene segnalata."),
                ("p", "«Fine periodo di prova» si indica quando si aggiunge il contratto («+ Aggiungi riga manualmente»): la "
                      "prova parte con il contratto, deve finire entro la sua durata e la scadenza compare nello "
                      "scadenzario e nei promemoria. Nei rinnovi si lascia vuota."),
                ("p", "«Modifica insieme» (elenco dipendenti): spunta le persone, scegli CCNL, Reparto o Responsabile, "
                      "premi «Anteprima» e poi «Registra»; prima non si salva niente. Il CCNL (permesso HR) va sul contratto "
                      "in vigore, chi non ne ha uno si salta. Reparto e Responsabile sono degli amministratori "
                      "dell'anagrafica: il reparto registra uno spostamento dalla data scelta, il responsabile è "
                      "un'eccezione e chiede il motivo; lasciato vuoto torna la regola."),
                ("p", "«Uscite previste» (Amministrazione, solo permesso HR): chi esce entro 1, 3, 5 o 10 anni e quali "
                      "mansioni in autonomia (U, O) e ruoli resterebbero scoperti o a una sola persona. La data è la "
                      "cessazione registrata, quella indicata da HR o la stima al compimento dell'età (67 anni, "
                      "modificabile): contributi, pensione anticipata e lavori usuranti non sono nel portale. Con ✎ si "
                      "indicano data vera, «Consegne a» e nota. Sotto ogni mansione scoperta «Chiedi formazione» apre la "
                      "richiesta già compilata per chi prende le consegne; se è già stata fatta c'è il suo codice."),
                ("p", "«Dati incompleti» (riquadro dell'elenco dipendenti, solo con permesso HR) conta le schede in "
                      "elenco senza titolo di studio o senza patente indicata; un clic, o il menu «Dati incompleti» "
                      "accanto a «Filtra», filtra l'elenco e l'export, e sotto ogni nome compare cosa manca. La patente "
                      "ha tre valori, Sì / No / Non indicato: solo «Non indicato» è un dato mancante. All'assunzione da "
                      "Recruiting il titolo di studio del candidato passa nella scheda se si riconosce il livello "
                      "(licenza media, diploma/perito, laurea triennale, magistrale, ciclo unico); un testo ambiguo come "
                      "«Laurea» senza tipo resta da indicare a mano."),
                ("p", "Le schede sono nove: Riepilogo, Anagrafica, Ruolo e competenze, Contratto e retribuzione "
                      "(con l'Onboarding in fondo), Ferie e assenze (ratei dall'ultimo cedolino e storico assenze), "
                      "Formazione, Visite mediche, Documenti e Dotazioni (DPI, asset, licenze software e timbri; i "
                      "timbri si caricano quando arrivi al loro riquadro). Vedi solo quelle per cui hai il permesso. "
                      "Visite mediche, Documenti e Dotazioni mostrano accanto al nome quante voci contengono "
                      "(Dotazioni: DPI e asset in dotazione)."),
                ("p", "La scheda aperta resta nell'indirizzo (…/#scheda-documenti): ricaricando la pagina o tornando "
                      "indietro si riapre la stessa. I campi senza valore («—») sono raccolti sotto «Mostra i N campi "
                      "vuoti»; le aggiunte (mansione di rischio individuale, visita facoltativa, esposizione diretta) e "
                      "«Collega un account…» si aprono con il loro link. In «Statistiche attività» i contatori a zero "
                      "sono una riga piccola. La «Storia in azienda» è in Anagrafica sotto gli Spostamenti: assunzione, contratti e livelli, reparto, ruolo e mansione, voci fisse della retribuzione, con i filtri in alto (contratti e retribuzione solo con permesso HR). "
                      "Senza una pratica di onboarding in corso, «+ Avvia l'onboarding» si apre con il suo link. I "
                      "vecchi indirizzi (…/#scheda-ferie, #scheda-dpi, #scheda-timbri, #scheda-onboarding) aprono la "
                      "scheda che ora li contiene."),
            ],
        },
        {
            "id": "la-mia-scheda",
            "titolo": "La mia scheda (per ogni dipendente)",
            "blocchi": [
                ("p", "Dal menu utente in alto (o da «Il mio profilo») «La mia scheda» mostra solo i tuoi dati: ferie, ROL, "
                      "ex festività e permessi dall'ultimo cedolino; le tue visite mediche con scadenza e giudizio di "
                      "idoneità (il referto e le prescrizioni restano all'ufficio HR); i corsi completati con il PDF "
                      "dell'«Attestato»; le voci del cedolino (ultimi sei mesi importati); le ultime richieste DPI, con "
                      "«Tutti i miei DPI»."),
                ("p", "Formazione: «Da fare» elenca i corsi obbligatori per te mai fatti, scaduti o in scadenza, con il "
                      "perché (ruolo, mansione…); «Prossime edizioni» quelle a cui sei iscritto; «I miei corsi» per ogni "
                      "corso l'ultimo completamento superato con lo stato (Valido, In scadenza, Scaduto): un corso "
                      "rinnovato non compare più come scaduto. «Attestato» apre l'attestato archiviato dell'ente se c'è, "
                      "altrimenti il PDF del portale; i completamenti vecchi o non superati sono sotto «Storico» (per un "
                      "corso non superato non c'è attestato). All'assistente puoi chiedere «quali corsi devo fare?»: "
                      "risponde solo con i tuoi."),
                ("p", "In fondo, «I tuoi dati personali»: «⬇ Scarica i miei dati» scarica un file ZIP con tutto quello che "
                      "il portale ha su di te (dati.json, una tabella CSV per sezione da aprire con Excel e LEGGIMI.txt): "
                      "dati anagrafici e bancari, rapporto di lavoro, figli a carico, visite (tipo, date, giudizio), "
                      "formazione, voci del cedolino, saldi, assenze confermate, elenco dei documenti, DPI e le tue "
                      "segnalazioni. Non contiene i file dei documenti né prescrizioni e note del medico: si chiedono all'ufficio HR."),
                ("p", "«Segnala un dato errato»: scegli che dato riguarda, scrivi cosa è sbagliato e come dovrebbe essere, "
                      "invia. L'ufficio HR risponde entro un mese; la risposta arriva come notifica e resta nella tabella "
                      "sotto il modulo («In lavorazione» / «Chiusa»)."),
                ("nota", "Se dice «Account non collegato», chiedi all'ufficio HR di collegare il tuo utente alla tua scheda."),
            ],
        },
        {
            "id": "rettifiche",
            "titolo": "Richieste di rettifica (ufficio HR)",
            "blocchi": [
                ("p", "Impostazioni → «Richieste di rettifica» (HR e amministratori dell'anagrafica) elenca le segnalazioni "
                      "dei dipendenti fatte da «La mia scheda», con la data entro cui rispondere (un mese, in rosso se "
                      "scaduta). Correggi il dato nella scheda del dipendente (il nome è un link), poi scrivi la risposta "
                      "e «Chiudi e rispondi»: il dipendente riceve la notifica. Apertura e chiusura vanno nel registro attività."),
                ("p", "Per ricevere una mail a ogni nuova richiesta, imposta la casella dell'ufficio HR nella SiteConfig "
                      "«anagrafica_rettifiche_email». La mail non contiene il testo della segnalazione."),
            ],
        },
        {
            "id": "organizzazione-panoramica",
            "titolo": "Organizzazione: la pagina d'ingresso",
            "blocchi": [
                ("p", "Anagrafica → Organizzazione si apre su «Panoramica»: da qui si arriva a tutte le pagine della "
                      "sezione senza passare dal menu."),
                ("ul", [
                    "In alto i numeri della struttura: «Persone», «Processi», «Reparti», «Centri di costo», «Mansioni», "
                    "«Competenze». Sono gli stessi dei riquadri di «Esplora la struttura» e ognuno apre il suo elenco; li "
                    "vede chi vede la Struttura organizzativa.",
                    "«Collegamenti diretti»: una tessera per pagina, con una riga che dice a che cosa serve: «Esplora "
                    "la struttura», «Processi aziendali», «Mansioni», «Richieste», «Reparti e capi», «Centri di costo», "
                    "«Skill Matrix», «Organigramma», «Prova un cambiamento», «Struttura e revisioni». Compaiono solo le "
                    "pagine che puoi aprire. Il pallino arancione su «Richieste» conta quelle che aspettano te.",
                    "«Da fare»: solo ciò che aspetta in questa sezione, con il numero e il pulsante. «Richieste da "
                    "approvare», «Le mie richieste in attesa di altri», «Mansioni senza competenze», «Reparti senza "
                    "responsabile», «Rischi da confermare», «Altro da completare nella struttura». Una riga a zero "
                    "non compare.",
                    "Sotto «Da fare» una riga dice se la struttura è ancora una bozza, qual è la revisione in vigore e "
                    "quante modifiche non sono ancora emesse.",
                    "«Nuova richiesta», in alto a destra, compare a chi può aprirne una.",
                ]),
            ],
        },
        {
            "id": "scheda-professionale",
            "titolo": "Scheda professionale del dipendente",
            "blocchi": [
                ("p", "Formazione → Richieste e percorsi → «Schede professionali». L'elenco ha una riga per persona con "
                      "ruolo, reparto, responsabile e mansioni (accanto alla mansione il livello). Qualità e HR "
                      "vedono tutti, il responsabile il suo team, ognuno sé stesso. La scheda di una persona si "
                      "apre anche da «Il mio team» («Scheda professionale») e da «La mia scheda»."),
                ("def", [
                    ("La scheda", "sei righe: Ruolo, Reparto, Responsabile, Mansioni, Competenze, Sessioni formative. "
                                  "Ogni voce si clicca e apre a destra la sua scheda laterale."),
                    ("Le tabelle sotto", "«Mansionario» (livello, quante competenze sono al livello richiesto, sessione "
                                         "formativa che ha dato la mansione, data di chiusura, stato), «Competenze» "
                                         "(ogni competenza una volta sola: livello, tacche rispetto al richiesto con il "
                                         "bordo scuro sul livello richiesto, modalità di acquisizione, ultima "
                                         "valutazione, sessione formativa), «Qualifiche» (durata, rilascio, scadenza, "
                                         "stato: le scadute in rosso e per prime), «Sessioni formative» (una riga per "
                                         "sessione) e «Richieste». Nelle Competenze «Manca il requisito» dice quale "
                                         "corso o qualifica tiene il livello a I; nelle Qualifiche «Serve per» elenca "
                                         "le competenze che la richiedono e «Mancante» segna una qualifica richiesta "
                                         "dalle mansioni che la persona non ha. Nel Mansionario «Mostra anche le sospese, le "
                                         "revocate e le attivabili» scopre anche le mansioni «Revocate»: tolte con "
                                         "una richiesta di rimozione approvata, con la richiesta e la data. «MOD.053 PDF» in alto stampa lo storico della "
                                         "persona con le stesse sezioni. Le righe con lo sfondo "
                                         "giallo sono in formazione o in approvazione. Non si vedono subito le mansioni "
                                         "sospese, le competenze da acquisire e le richieste respinte: le scopre il "
                                         "pulsante «Mostra anche le…» nella testata. Ordinamento e filtro dalle "
                                         "intestazioni di colonna. Lo stesso pulsante del Mansionario scopre le "
                                         "mansioni «Attivabili»: non assegnate, ma la persona ha già tutte le "
                                         "competenze richieste; per assegnarle serve una richiesta approvata. "
                                         "I corsi frequentati senza una sessione formativa "
                                         "stanno nel collegamento «Corsi e completamenti senza sessione formativa»."),
                    ("Scheda laterale", "si naviga come una seconda pagina: dalla mansione alle sue competenze, dalla "
                                        "competenza alle sessioni formative e allo «Storico dei livelli». In alto il "
                                        "percorso e «← Indietro»; Esc o × la chiudono."),
                    ("Sessioni formative", "tutti i fatti formativi della persona in un elenco solo: le righe delle "
                                           "sessioni formative (Pregressa, Affiancamento, Corso), le edizioni dei corsi "
                                           "frequentate senza una richiesta e i completamenti a libretto. Filtri: "
                                           "«Corsi», «Affiancamento», «Pregresse», «In corso», «In ritardo»."),
                    ("Intervenire", "«Chiedi un livello più alto» sulla mansione e «Chiedi l'aggiornamento della "
                                    "competenza» aprono la richiesta già compilata; compaiono a chi può aprirla. Il "
                                    "livello cambia solo attraverso la sessione formativa."),
                    ("Esportare", "«Esporta PDF» ed «Esporta Excel»: nell'elenco le persone che vedi con i filtri "
                                  "scelti, nella scheda le sessioni formative della persona."),
                ]),
            ],
        },
        {
            "id": "linea-di-partenza",
            "titolo": "Linea di partenza (esperienza pregressa)",
            "blocchi": [
                ("p", "Per chi è già in azienda si traccia una linea: quello che sa oggi viene riconosciuto come "
                      "esperienza pregressa, in una sessione formativa senza richiesta. Formazione → Richieste e percorsi → "
                      "«Sessioni formative» → «Linea di partenza» (Qualità e HR)."),
                ("def", [
                    ("Tracciare", "scegli un reparto: la tabella mostra, persona per persona, quante competenze "
                                  "entrano, quante hanno già un livello nel portale e quante sono da scrivere. Niente "
                                  "viene scritto finché non premi «Traccia la linea per…». Chi ha già la linea non "
                                  "ne riceve un'altra; chi non ha mansioni con competenze resta fuori."),
                    ("Confermare", "il responsabile apre la sessione: «Conferma i livelli di oggi» registra come "
                                   "pregressa tutte le righe che hanno un livello nella colonna «Livello oggi». Dove "
                                   "il livello manca o è sbagliato usa «Valuta» sulla riga. Qui un livello sotto "
                                   "quello richiesto dalla mansione è accettato: si riconosce quello che c'è."),
                    ("Firme", "firma RDD, poi Qualità o HR chiudono. La persona non firma: è un riconoscimento, "
                              "non una formazione."),
                    ("Dove si vede", "nella scheda professionale la sessione ha causale «Esperienza pregressa» e "
                                     "la colonna «Richiesta» vuota; non compare nell'elenco delle richieste."),
                ]),
            ],
        },
        {
            "id": "percorsi-formativi",
            "titolo": "Percorsi formativi: alcuni mesi con un tutor, ore rendicontate alla fine",
            "blocchi": [
                ("p", "Per la formazione su una mansione che dura mesi (di norma sei): niente giornate né presenze, le "
                      "ore si scrivono alla fine e il portale prepara il MOD.040. È una sessione formativa con periodo, "
                      "tutor e ore: si trova in «Sessioni formative»."),
                ("def", [
                    ("Avviare", "la Qualità o HR con «+ Nuovo percorso formativo»: persona, mansione (o una sola "
                                "competenza), livello, date, tutor e corso del registro. La richiesta nasce da sola, già "
                                "approvata. In alternativa, da una richiesta approvata: apri la sessione e usa «Imposta "
                                "come percorso»."),
                    ("Fine prevista", "sei mesi dopo l'inizio, si può cambiare con «Modifica periodo e tutor». Se le ore "
                                      "erano già rendicontate vanno confermate di nuovo."),
                    ("Avvisi", "il tutor e il responsabile ricevono una notifica 30, 14, 7 e 1 giorno prima della fine, "
                               "il giorno stesso e poi ogni settimana finché mancano le ore. Durante il percorso nessun "
                               "avviso."),
                    ("Rendicontare", "«Rendiconta le ore»: lo fanno il tutor, il responsabile, la Qualità o HR, mai chi è "
                                     "in formazione. Ore «Per mese» o «Solo il totale», attività svolte e livello "
                                     "raggiunto per ogni competenza."),
                    ("Firme", "come nelle altre sessioni: chi ha approvato la richiesta, poi la persona."),
                    ("Chiudere", "MSM o MSO con «Approva il MOD.040 e chiudi». I livelli si aggiornano e le ore vanno a "
                                 "libretto sul corso indicato; senza corso non ci vanno, e la scheda lo dice."),
                    ("Verifica NC", "sei mesi dopo la fine la scheda chiede a MSM o MSO se ci sono state NC "
                                    "riconducibili alla formazione: l'esito si sceglie a mano."),
                    ("Edizioni da convertire", "in fondo a «Sessioni formative», per la Qualità e HR: edizioni in sede con "
                                               "una o due persone, senza presenze né ore. «Converti» apre il modulo già "
                                               "compilato con quello che si sa. L'edizione resta e porta al percorso."),
                ]),
                ("nota", "Un corso con giornate, docente e presenze resta un'edizione: i percorsi sono per "
                         "l'affiancamento sul lavoro."),
            ],
        },
        {
            "id": "sessioni-formative",
            "titolo": "Sessioni formative: dalla richiesta approvata al nuovo livello",
            "blocchi": [
                ("p", "Formazione → Richieste e percorsi → «Sessioni formative». Una richiesta approvata di assegnazione di mansione o di acquisizione di competenza "
                      "diventa una sessione formativa (SF-anno-numero): le competenze da acquisire, come, chi le "
                      "valuta e le firme di chiusura. Ogni competenza valutata positiva entra subito nella skill matrix; "
                      "il livello della mansione si ricalcola a ogni valutazione. In alto «Nuova edizione di un corso» (per chi gestisce la formazione) apre "
                      "la creazione di un'edizione con giornate e presenze."),
                ("p", "Il percorso di ogni competenza si definisce una volta in Mansionario → scheda della mansione → "
                      "«Competenze richieste» → «Modifica»: modalità (P · Pregressa, A · Affiancamento, C · Corso), "
                      "ore previste, «Da valutare entro (giorni)» e tutor proposto. «Nuova richiesta» lo mostra nel "
                      "pannello «Che cosa manca» con le ore totali e la fine prevista; la sessione lo propone in «Valuta» "
                      "e scrive la fine prevista sulla riga. Il responsabile può sempre cambiarlo. Si legge anche "
                      "nell'elenco Mansioni e in «Esplora la struttura», nel riquadro «Competenze richieste», "
                      "sotto il nome della competenza."),
                ("p", "Più persone insieme: in «Nuova richiesta» si scelgono tutte al punto 1, per l'assegnazione di "
                      "mansione e per la competenza. Nasce una sola richiesta e una sola sessione; righe, firme e "
                      "livelli restano per persona. La formazione in ingresso si chiede per una persona alla volta."),
                ("p", "Promemoria: ogni mattina chi deve valutare riceve una notifica per le competenze oltre la fine "
                      "prevista (il giorno dopo, poi ogni 7 giorni) e chi deve fare la prossima mossa per le sessioni "
                      "ferme da «Sessione formativa ferma (giorni)» (impostazioni Skill Matrix, 30 giorni; 0 spegne). "
                      "Le stesse voci sono in «Le mie attività» → «Approvazioni e richieste»."),
                ("def", [
                    ("Aprire", "si apre da sola quando la richiesta è approvata. Nasce una riga per ogni competenza sotto "
                               "l'obiettivo (L = 1, U = 2, O = 3) e per ogni persona; quelle già a posto restano "
                               "fuori. Se la mansione non aveva competenze, o per le richieste approvate prima, la "
                               "aprono la Qualità o HR con «Apri la sessione formativa»."),
                    ("Valutare", "il responsabile della persona, il CAR (chi ha la «Responsabilità del reparto» della "
                                 "mansione), il tutor scelto sulla riga, la Qualità o HR; tutor e CAR mai sé stessi. "
                                 "«Valuta» sulla riga, scegli la modalità e il livello raggiunto. «Non ancora» lascia la "
                                 "riga «In acquisizione»."),
                    ("P · Pregressa", "esperienza già maturata: la dichiarazione (per esempio l'esperienza di anni in un "
                                      "lavoro precedente) e la data della verifica."),
                    ("A · Affiancamento", "tutor e registro MOD.040. Le attività si scrivono in «Registro attività e "
                                          "lezioni» con data e ore: periodo e ore della riga arrivano da lì. In "
                                          "alternativa si carica il foglio firmato (PDF o foto), con inizio e ore. Il "
                                          "tutor è una persona dell'elenco oppure un esterno, col solo nome."),
                    ("Tempi diversi", "ogni riga ha la sua «Fine prevista»: per un corso la fine dell'edizione (o la "
                                      "data che scrivi), per un affiancamento la fine del periodo. Un corso di una "
                                      "settimana valutato positivo vale subito nella skill matrix («Nella skill matrix "
                                      "dal…»), anche se nella stessa sessione c'è un affiancamento di sei mesi."),
                    ("In ritardo", "passata la fine prevista senza valutazione, riga e sessione mostrano «In ritardo» "
                                   "(filtro «In ritardo» nell'elenco). Nessuna mail: si valuta oppure si sposta la data, "
                                   "e lo spostamento resta nella storia."),
                    ("C · Corso", "il corso si sceglie dal catalogo (o da un'edizione a cui la persona è iscritta) e "
                                  "serve almeno una verifica, a scelta: presenza, attestato o test."),
                    ("Corso non a catalogo", "sulla riga, «Corso non a catalogo»: titolo, date, ore, docente o ente. "
                                             "Se a catalogo ci sono corsi simili il portale li elenca: scegline uno "
                                             "da «Modifica», oppure spunta «È un corso nuovo». Nascono il corso, «da "
                                             "verificare», e la sua edizione (presso ente esterno) con la persona "
                                             "iscritta: attestato ed esito si registrano nell'edizione."),
                    ("Corsi da verificare", "per la Qualità o HR, in fondo all'elenco delle sessioni: «Verificato» "
                                            "conferma il corso; se è il doppione di un corso esistente si accorpa da "
                                            "«Corsi doppi». I corsi nascono nel piano «Corsi da verificare»."),
                    ("Cambio di modalità", "una volta scelta, la modalità cambia solo verso «Corso», con la conferma: "
                                           "il cambio resta nella storia."),
                    ("Registro attività e lezioni", "«+ Attività»: una riga per data con ore, attività o argomento, docente "
                                "o tutor, competenza (o «Tutta la sessione») e, nelle sessioni di gruppo, chi era "
                                "presente. La data non può essere futura. Le registrano chi può valutare la "
                                "riga finché la sessione non è firmata; «Togli» resta scritto nella storia. Le "
                                "lezioni entrano nel PDF della sessione. Se una riga è in modalità «Corso» con la "
                                "sua edizione, le lezioni e le presenze del registro del corso compaiono qui da "
                                "sole («Dal registro del corso»), in sola lettura: non vanno ricopiate. La stessa "
                                "lezione (data, argomento, competenza) non si registra due volte."),
                    ("Firme", "quando ogni riga è valutata firma chi ha il ruolo che ha approvato: RDD per le "
                              "mansioni, MSO per le competenze. Con righe in affiancamento conferma di aver visto i "
                              "registri MOD.040. Poi firma la persona dal portale («Firmo: ho ricevuto questa "
                              "formazione»); se ha firmato su carta, la Qualità o HR registrano data e foglio."),
                    ("Chiudere", "la Qualità o HR. In un solo passo: livello della mansione, "
                                 "competenze non ancora scritte, richiesta «Evasa», storia."),
                    ("Chiusa negativa", "con il motivo obbligatorio (per esempio contratto non confermato). Le "
                                        "competenze già valutate positive restano nella skill matrix; la mansione non "
                                        "cambia: una mansione in formazione resta I finché una richiesta di "
                                        "rimozione non la toglie."),
                ]),
                ("def", [
                    ("Verbale PDF", "«Verbale PDF» nella sessione: persona, richiesta, competenze con modalità, evidenze "
                                    "e valutatori, firme ed esito. Una sessione aperta esce con le firme mancanti in bianco."),
                    ("Corso da un'edizione", "nella modalità «Corso» si può scegliere un'edizione a cui la persona è "
                                             "iscritta: corso, data e docente arrivano da lì; se l'ha completata da idonea "
                                             "la verifica è «Attestato»."),
                    ("Corso richiesto", "se la competenza della mansione ha un «Corso richiesto» (Mansionario, scheda "
                                        "«Competenze richieste»), la riga lo mostra con «valido» o «mancante» e «Valuta» "
                                        "propone già «C · Corso» con quel corso e l'edizione della persona (si può "
                                        "cambiare). Se la persona l'ha già completato, all'apertura l'edizione entra "
                                        "nella riga; se lo completa dopo, entra da sola e la riga dice «Corso completato: "
                                        "pronta da valutare». Con il corso mancante, «Iscrivi a un'edizione» porta a "
                                        "scegliere un'edizione del corso e poi torna alla sessione. Lo stesso pulsante c'è già in "
                                        "«Nuova richiesta», nel pannello «Che cosa manca», sotto la competenza con il corso "
                                        "mancante (per chi gestisce la formazione): si iscrive la persona senza aspettare "
                                        "la sessione. In una sessione di gruppo «Valuta» propone le edizioni della "
                                        "persona della riga."),
                    ("Requisito formale", "come nella matrice del Mansionario: senza il corso, la qualifica o il "
                                          "processo qualificato MOD.128 richiesti dalla competenza il livello resta "
                                          "a 0, con qualsiasi modalità. Se il requisito scade dopo la "
                                          "valutazione, firma e chiusura si fermano finché la riga non è rivalutata a 0 o "
                                          "il requisito torna valido."),
                    ("Mansione senza competenze", "se la mansione non ha competenze richieste la sessione nascerebbe "
                                                  "senza righe da valutare: la richiesta lo dice prima di aprirla, con il "
                                                  "link alle competenze della mansione, e «Apri» chiede conferma."),
                    ("Livello della mansione", "nella sessione: livello prima, livello di adesso e obiettivo di ogni persona. "
                                               "Sotto, «Altre mansioni aggiornate»: quelle che usano le stesse competenze e "
                                               "hanno cambiato livello."),
                    ("Nella scheda della mansione", "scheda Persone: sotto il nome, la sessione formativa in corso o la "
                                                    "richiesta di assegnazione aperta, con il link. Scheda Formazione: "
                                                    "quante persone in sessione formativa aspettano quel corso."),
                    ("Più persone", "una richiesta di competenza può comprendere altre persone (corso collettivo: FOD, "
                                    "procedure, SGI): una sessione sola, con una riga per competenza e una firma per ogni persona."),
                    ("Formazione in ingresso", "HR, nella richiesta di assegnazione, spunta «Formazione in ingresso di un "
                                               "nuovo assunto» e sceglie l'inquadramento. Alla chiusura della sessione la "
                                               "persona riceve la matricola (CNO operatori, T impiegati tecnici, A "
                                               "amministrativi) se non ne ha già una e se il contatore è acceso. I "
                                               "contatori stanno in fondo all'elenco delle sessioni («Matricole dei nuovi "
                                               "assunti»), per chi amministra l'anagrafica: spenti finché la Qualità non "
                                               "decide il numero di partenza. Una matricola presente non si cambia."),
                    ("Storico della persona", "in «Il mio team», sulla persona scelta: le sue sessioni formative e "
                                              "«Storico (PDF)», con mansioni, competenze, sessioni e storia delle "
                                              "valutazioni (MOD.053 dinamico, formato da approvare)."),
                    ("Avvisi", "si avvisano la persona e il suo responsabile all'apertura e alla chiusura; il "
                               "responsabile quando un altro valuta; chi ha il ruolo RDD o MSO quando tutto è valutato; "
                               "la persona quando tocca a lei firmare."),
                ]),
                ("p", "Nel refresh delle abilitazioni ogni riga ha «Chiedi un livello più alto» e «Chiedi la "
                      "sospensione», che aprono la richiesta già compilata; le mansioni sospese non compaiono più nel "
                      "refresh. Nel menu Formazione «Sessioni formative» sta in "
                      "«Richieste e percorsi», «Sessioni» (le edizioni dei corsi) in «Corsi»."),
                ("p", "«Da fare» e la Dashboard mostrano a ognuno il suo passo: sessioni da aprire (Qualità, HR), "
                      "competenze da valutare (responsabile, CAR, tutor), sessioni da firmare (RDD, MSO), la propria formazione da "
                      "firmare (la persona), sessioni da chiudere (Qualità, HR)."),
                ("nota", "La competenza valutata vale subito su tutte le mansioni della persona che la chiedono, e i "
                         "loro livelli si ricalcolano. Il registro della sessione è di sola aggiunta."),
            ],
        },
        {
            "id": "richieste-competenze",
            "titolo": "Richieste su mansioni e competenze",
            "blocchi": [
                ("p", "Anagrafica → Organizzazione → «Da fare» e «Richieste». Ogni cambio su una mansione o su una "
                      "competenza parte da una richiesta approvata: resta scritto chi ha chiesto, perché e chi ha "
                      "approvato."),
                ("ul", [
                    "«Nuova richiesta» (anche da «Il mio team», dalla mansione in «Esplora la struttura» e dalla scheda "
                    "della persona, «Nuova richiesta per questa persona»): scegli le persone, il tipo, la mansione o le "
                    "competenze (anche più di una insieme, allo stesso livello), il livello da raggiungere e il motivo. Da Esplora la struttura, con una sola persona sulla "
                    "mansione, la persona è già scelta; con più persone ogni riga ha il suo «Nuova richiesta».",
                    "«Che cosa manca», accanto al modulo: una riga per competenza e una colonna per persona, con il livello "
                    "di oggi; in arancio le celle da formare. Sotto, il livello di ognuno sulla mansione e quante righe avrà "
                    "la sessione. Prima compaiono gli avvisi: «ha già questa mansione», «al livello massimo», «mansione "
                    "sospesa», «c'è già una richiesta aperta». Con una persona sola ci sono anche le sue mansioni: un clic ne "
                    "sceglie una. "
                    "Dall'avviso: «Chiedi la sospensione», «Chiedi la rimozione» e, per l'amministrazione dell'anagrafica, "
                    "«Cambia il livello registrato»: apre «Ruoli e mansioni in blocco» → Mansioni già compilato con mansione, "
                    "persona e livello di oggi; scegli il livello giusto, guarda l'anteprima e conferma. Per più persone insieme "
                    "(es. allineamento nuovo gestionale) usa «Cambia il livello in blocco» nella scheda Persone della mansione. "
                    "Il livello da raggiungere parte da quello appena sopra l'attuale.",
                    "Dopo l'invio la richiesta mostra «← Torna a Esplora la struttura» (o «alla scheda della persona») "
                    "se eri partito da lì.",
                    "Tipi: «Assegnazione di mansione», «Sospensione di mansione», «Rimozione di mansione», "
                    "«Acquisizione di competenza». Per sospendere o rimuovere il motivo è obbligatorio.",
                    "Chi può chiedere: il responsabile per le persone del suo team; HR e Direzione per assegnazioni e "
                    "competenze; chi ha il ruolo MSO per sospensioni, rimozioni e competenze.",
                    "Chi approva: chi ha il ruolo RDD le richieste su mansioni, chi ha il ruolo MSO quelle su "
                    "competenze. Nessuno approva la propria richiesta. Per respingere serve una nota.",
                    "Le stesse due righe compaiono in cima a «Cose da gestire» nella Dashboard di Anagrafica. "
                    "«Da fare» mostra «Da approvare» (ciò che aspetta te) e «Le mie richieste in attesa di altri», "
                    "con la colonna «Tocca a».",
                    "Nella richiesta: i passi in fila, «Che cosa si chiede» con ogni dato etichettato, «Che cosa "
                    "manca» (le stesse competenze e persone, con il livello che serve) e la «Storia» con chi ha fatto cosa.",
                    "Stati: «In approvazione», «Approvata», «Respinta», «Evasa».",
                    "Da «Esplora la struttura» → «Richieste su questa mansione» l'elenco si apre già ristretto a quella "
                    "mansione; «mostra tutte le richieste» toglie il filtro.",
                    "Nell'elenco «Richieste» clicca una riga: a destra compaiono «Richiesta scelta» (numero, tipo, "
                    "persona, mansione o competenza, livello da raggiungere, stato, chi l'ha chiesta, motivo, «Tocca a») "
                    "e le «Pagine collegate» (la richiesta, la scheda della persona, «Esplora la struttura» sulla "
                    "mansione, le richieste della stessa mansione). Il campo di ricerca filtra per persona, mansione o "
                    "numero; «Da fare» ricorda ciò che aspetta te.",
                ]),
                ("p", "Che cosa cambia all'approvazione. Assegnazione: se la persona non ha ancora la mansione, entra "
                      "nella skill matrix in formazione; il livello segue le competenze man mano che sono valutate "
                      "nella sessione, che si apre da sola. Sospensione e rimozione: la skill matrix si aggiorna subito e la "
                      "richiesta è «Evasa». Competenza: si apre la sessione e la richiesta resta «Approvata» fino alla chiusura."),
                ("p", "«Nuova richiesta» è in tre passi. «Per chi»: una o più persone, ognuna una volta sola. «Che cosa»: "
                      "tipo, poi Ruolo → Reparto → Mansione (ogni scelta restringe la successiva; si può partire anche "
                      "dalla mansione), oppure la competenza, e il livello: L, U, O per la mansione, 1, 2, 3 per la "
                      "competenza. «Motivo e invio». Il percorso previsto della mansione dà le ore totali e la fine "
                      "prevista. Se manca il corso richiesto lo dice nella cella, con l'edizione a cui la persona è già "
                      "iscritta; chi gestisce la formazione ha «Iscrivi a un'edizione»."),
                ("nota", "Una richiesta approvata di assegnazione o di competenza diventa una sessione formativa (vedi "
                         "«Sessioni formative»). Se non compare «Approva», controlla di avere il ruolo RDD o MSO nel "
                         "catalogo dei ruoli e di non essere tu il richiedente."),
            ],
        },
        {
            "id": "copertura-reparti",
            "titolo": "Completamento dei corsi per reparto e sollecito ai capi",
            "blocchi": [
                ("p", "Anagrafica → Formazione → Pianificazione → «Copertura / gap»: la griglia ha un corso per riga e un "
                      "reparto per colonna, con i reparti più indietro per primi. La percentuale conta solo le persone a "
                      "cui il corso è richiesto; chi è in scadenza entro 90 giorni non è contato in regola."),
                ("def", [
                    ("Obbligatori", "i corsi richiesti da mansione, rischi, regole e processi, come nello scadenzario."),
                    ("Online", "i corsi e le lezioni online pubblicati, obbligatori, assegnati o con iscrizione."),
                    ("Tutti", "gli obbligatori più i corsi assegnati e le lezioni online."),
                    ("Iscritti ai corsi", "qualsiasi corso, anche non obbligatorio: conta solo chi è iscritto, assegnato "
                                          "o l'ha già fatto. La griglia tiene i corsi con qualcuno da completare; gli "
                                          "altri si aprono con «Cerca un corso»."),
                ]),
                ("p", "Il clic su una cella mostra sotto i nomi di chi manca; con «Chi è in regola» o «Tutti» vedi anche "
                      "chi l'ha fatto e quando. Il clic sul nome di un reparto mostra le sue persone in riga e i corsi "
                      "in colonna."),
                ("p", "Spunta le persone nell'elenco e premi «Iscrivi a un'edizione» (un corso alla volta) o «Assegna il "
                      "corso». Chi è già in regola o già assegnato non viene toccato."),
                ("p", "«Scarica report» usa la vista e i filtri della pagina:"),
                ("def", [
                    ("Riepilogo direzione (PDF)", "indicatori, reparti dal più indietro e griglia corso per reparto."),
                    ("Schede dei reparti (PDF)", "un foglio per reparto con chi manca, chi è in regola e la firma del "
                                                 "responsabile. Con un reparto scelto esce solo la sua."),
                    ("PDF di questo corso", "compare quando hai scelto un corso: persone per reparto con data e attestato."),
                    ("Excel completo", "riepilogo, corso per reparto, chi manca e chi è in regola."),
                ]),
                ("p", "«Andamento per mese» confronta la percentuale in regola degli ultimi 12 mesi, per Obbligatori e "
                      "Iscritti ai corsi. Il mese in corso si aggiorna ogni notte; i mesi prima dell'attivazione non ci sono."),
                ("p", "«Sollecita i capi» (per chi può modificare la formazione) riguarda i reparti spuntati, o tutti se "
                      "non ne spunti nessuno, e il corso filtrato se ce n'è uno. Prima dell'invio vedi capi, persone e "
                      "corsi. Ogni capo riceve un solo messaggio, nel portale e per email, che apre «Il mio team»."),
                ("nota", "Chi è già stato sollecitato negli ultimi 7 giorni parte senza spunta, con data e nome di chi "
                         "l'ha fatto. «Senza capo» elenca le persone per cui nessuno riceve il sollecito."),
            ],
        },
        {
            "id": "il-mio-team",
            "titolo": "Il mio team (capo reparto)",
            "blocchi": [
                ("p", "Anagrafica → Persone → «Il mio team» (anche dalla Dashboard reparto delle Assenze) elenca le persone "
                      "di cui sei responsabile: quelle della tua area aziendale, o del tuo reparto se l'area non ha un "
                      "responsabile. È la stessa regola che decide a chi arrivano le richieste di ferie."),
                ("p", "Per ognuno vedi anche il centro di costo e i segnali di carico: unico operativo su una mansione, "
                      "troppe mansioni, carico concentrato."),
                ("p", "Per ognuno vedi area, mansione e il semaforo di conformità alla mansione; prima chi non è conforme, "
                      "poi chi ha adempimenti in scadenza. Nessun dato sanitario."),
                ("p", "L'elenco sta a sinistra: cliccando un nome, a destra compare «Persona scelta» con ogni dato "
                      "etichettato (persona, reparto, ruolo, centro di costo, obblighi della mansione), le sue «Mansioni» "
                      "con livello e stato e le sue «Competenze» con il livello raggiunto accanto al livello richiesto; "
                      "«Sotto il livello richiesto» segnala dove serve formazione. Mansioni: I in formazione, L intermedio, "
                      "U autonomo, O formatore/esperto; competenze: 0 non la possiede, 1 base, 2 autonomo, 3 esperto. «Apri la scheda» compare solo se hai il permesso di vederla."),
                ("p", "«Corsi da fare» elenca le persone del team con corsi scaduti, mai fatti o in scadenza entro 30 "
                      "giorni. «Ricorda a tutti» manda a ognuno una notifica nel portale con i suoi corsi, una volta al "
                      "giorno; chi non ha un utente del portale viene elencato, da avvisare a voce."),
                ("nota", "Se l'elenco è vuoto ma sei capo, chiedi all'HR di indicarti come responsabile dell'area o "
                         "caporeparto nel catalogo Reparti; se dice «Account non collegato», il tuo utente va collegato "
                         "alla tua scheda."),
            ],
        },
        {
            "id": "organigramma-viste",
            "titolo": "Organigramma: una pagina, cinque viste",
            "blocchi": [
                ("def", [
                    ("Elenco", "reparti, aree, capi e persone in forza."),
                    ("Albero", "la gerarchia dei ruoli operativi («riporta a»)."),
                    ("Diagramma", "una tessera per posizione, da stampare."),
                    ("Ufficiale", "gli organigrammi disegnati a mano e pubblicati con revisione (vedi sotto)."),
                    ("Rischi", "i gruppi omogenei del DVR per mansione di rischio."),
                ]),
                ("p", "Il selettore in alto passa da una vista all'altra; i collegamenti salvati continuano a funzionare."),
                ("p", "Nella vista «Elenco» clicca il riquadro di un reparto: a destra compaiono «Reparto scelto» "
                      "(«Responsabile», «Ruolo responsabile», «Riporta a», «Persone», «Aree»), il pulsante per la scheda "
                      "del responsabile e le «Pagine collegate». Il riquadro scelto ha il bordo arancione. Il campo di "
                      "ricerca tiene i reparti che contengono il testo, anche nel nome di una persona; «Da fare» conta "
                      "i reparti senza responsabile e le persone con un reparto non a catalogo. In stampa escono solo i "
                      "riquadri dei reparti."),
                ("p", "Il «Diagramma» disegna un organigramma alla volta: il menu a sinistra della barra sceglie l'ambito "
                      "(Produttivo, ISO 45001, …). Si apre sull'ambito della scheda, che comprende anche i ruoli senza "
                      "ambito, e poi ricorda l'ultimo scelto. Zoom, rami chiusi e posizione della tela restano come li "
                      "lasci, per ogni ambito."),
                ("p", "«Cerca persona o ruolo…» evidenzia le tessere che contengono il testo (bastano 2 lettere): Invio o "
                      "› va alla successiva, apre i rami chiusi e centra la tela; Maiusc+Invio o ‹ torna indietro, Esc "
                      "svuota la ricerca."),
            ],
        },
        {
            "id": "formazione-hrtools",
            "titolo": "Confronto HR TOOLS (archivio storico): prova a secco, foto, applica, ripristina, elenco «Da sistemare»",
            "blocchi": [
                ("p", "HR TOOLS non si usa più: l'export del 12/11/2026 è una foto ferma dei dati di allora, utile solo "
                      "per controllare e recuperare lo storico. Il dato vivo è il portale: i corsi nuovi, le correzioni "
                      "e gli attestati si registrano qui, mai in HR TOOLS."),
                ("p", "Formazione › Integrità dati › «Confronto HR TOOLS» (chi gestisce la formazione). Carica il file "
                      "courses-person.xlsx dell'export e premi «Leggi e confronta»: ogni riga è confrontata con il portale "
                      "(persona per codice fiscale, corso, edizione con la stessa data di inizio, iscrizione, completamento). "
                      "Leggere non cambia niente."),
                ("p", "Riquadri: «righe già a posto», «in automatico: edizione mancante» (persona e corso trovati, corso "
                      "superato, fine entro la data di estrazione), «in automatico: fine dopo l'estrazione» (un solo "
                      "completamento con un'altra data: va alla data di estrazione, come nell'import di dicembre), «da "
                      "sistemare a mano» (tutto il resto: persona non trovata, nome e codice fiscale di due persone "
                      "diverse, riga senza inizio, iscrizione doppia, completamento con altra data, non superato, "
                      "completamento già nel corso gemello…). «Completamento già nel corso gemello»: la persona ha già "
                      "il corso, nello stesso anno, sull'altro corso della coppia di «Corsi doppi»; non si crea un "
                      "secondo completamento, si decide la coppia in «Corsi doppi»."),
                ("p", "Non contano come differenze le correzioni fatte in «Integrità dati»: l'edizione doppia "
                      "annullata da «Corsi doppi» con la sua iscrizione ritirata (non è una «iscrizione doppia»); due "
                      "edizioni lo stesso giorno nel corso accorpato (vale quella col codice corso di HR TOOLS); il "
                      "completamento della stessa edizione portato alla data reale, tra inizio e fine corso (non è un "
                      "«completamento con altra data»). Dopo aver lavorato in «Corsi doppi» o «Date da correggere» "
                      "ricarica il file: il confronto fotografa il portale al momento del caricamento."),
                ("p", "«Prova a secco» dice quante edizioni, iscrizioni e completamenti verranno creati e quante date "
                      "allineate. «Applica (foto prima)» salva prima la foto (date di prima ed elenco di ciò che crea), "
                      "poi corregge solo i due gruppi automatici; niente si cancella. «Ripristina com'era» "
                      "rimette le date di prima e annulla edizioni, iscrizioni e completamenti creati. Ogni confronto si "
                      "applica una volta sola; per riprovare dopo un ripristino ricarica il file."),
                ("p", "L'elenco sotto si filtra per gruppo e motivo e si cerca per persona, codice, corso o codice fiscale; "
                      "la persona e il corso nel portale sono link. Ordine consigliato: prova a secco, applica, poi "
                      "controlla in Integrità dati e nella scheda del corso."),
            ],
        },
        {
            "id": "formazione-edizioni-copia",
            "titolo": "Edizioni copia: togliere le edizioni doppie (prova a secco, foto, annulla, ripristina)",
            "blocchi": [
                ("p", "Formazione › Integrità dati › «Edizioni copia» (chi gestisce la formazione). Elenca le "
                      "edizioni doppie rimaste da import e accorpamenti: stesso corso e stesso codice di un'edizione "
                      "con completamenti (l'«Edizione vera»), nessun completamento loro, e il codice dell'edizione vera "
                      "più «-1», «-2» oppure lo stesso giorno d'inizio. Un'edizione che non le assomiglia, come la "
                      "ripetizione dell'anno dopo, non compare. Aprire la pagina non cambia niente."),
                ("p", "«Copie certe»: nel gruppo c'è una sola edizione con completamenti; la copia non ne ha "
                      "nessuno, nemmeno annullato; non è approvata; non ha una lezione online o un test d'aula aperti; "
                      "nessuno vi ha superato la verifica; chi è iscritto alla copia è anche nell'edizione vera. "
                      "Le altre sono «Da guardare», con il motivo, e si sistemano a mano."),
                ("p", "«Annulla le N copie certe (foto prima)»: salva la foto di edizioni e iscrizioni, mette le "
                      "copie «Annullata» e i loro iscritti «Ritirato» con la nota «edizione copia annullata», "
                      "ricalcola le scadenze delle persone toccate. Edizione vera, completamenti, attestati e giornate "
                      "non cambiano. In «Annullamenti fatti» il pulsante «Ripristina» riporta tutto com'era."),
                ("p", "Problemi: una copia resta «Da guardare» per «completamenti annullati» quando qualcuno ha già "
                      "annullato un completamento lì; controlla l'edizione e, se è davvero una copia, eliminala o "
                      "annullala a mano."),
            ],
        },
        {
            "id": "formazione-registro-corsi",
            "titolo": "Registro corsi: allineare il portale all'Excel del registro (prova a secco, foto, applica, ripristina)",
            "blocchi": [
                ("p", "Formazione › Integrità dati › «Registro corsi» (chi gestisce la formazione). Carica l'Excel del "
                      "registro corsi («Estrazioni Corsi») e premi «Leggi e confronta»: la pagina sceglie da sola il "
                      "foglio con le colonne del registro e più corsi dentro, e confronta ogni corso con il portale. "
                      "Dove sono diversi vale il registro. Leggere non cambia niente."),
                ("p", "Come si abbina: l'edizione è quella con il codice del corso e la data di inizio del registro, "
                      "non annullata; il corso è quello con lo stesso codice e lo stesso titolo. Se nel portale quel "
                      "codice ha un altro titolo, ore e piano non si confrontano."),
                ("p", "Codici («Codice del corso o dell'edizione», fra i casi certi). Il registro dà un numero nuovo a "
                      "ogni ripetizione di un corso; il portale la tiene come edizione del corso che c'era già. Per un "
                      "codice del registro che il portale non conosce la pagina cerca l'edizione di un corso con lo "
                      "stesso titolo che inizia lo stesso giorno (oppure finisce lo stesso giorno e inizia entro una "
                      "settimana): se è una sola, prende il numero del registro come codice edizione e il corso resta "
                      "lo stesso. Se invece quel corso ha solo quell'edizione e il suo codice nel registro è di un "
                      "altro corso, è il corso ad avere il numero sbagliato: cambia codice il corso, anche sui "
                      "completamenti e quindi sugli attestati. Due corsi possono scambiarsi il numero nello stesso "
                      "«Applica». Il codice di prima resta accanto a quello nuovo come «ex …» nelle pagine di corso "
                      "ed edizione e negli elenchi, e si può cercare (anche da Ctrl+K)."),
                ("p", "Contatore: se il registro ha già usato numeri di quest'anno più alti dell'ultimo dato dal "
                      "portale, la prova a secco mostra «Prossimo codice corso libero» e «Applica» sposta avanti il "
                      "contatore, così un corso nuovo creato nel portale non prende un numero già del registro. Il "
                      "contatore non torna indietro con «Ripristina com'era»."),
                ("p", "Riquadri: «Già uguali»; «In automatico» (casi certi: docente mancante, «presso ente esterno» "
                      "su un'edizione chiusa segnata in sede, data di fine diversa quando nessuna giornata e nessun "
                      "completamento resta fuori dalle date del registro, «Completata» su un'edizione chiusa nel "
                      "registro senza iscritti in attesa di esito, ore a zero o arrotondate); «A tua scelta» (si "
                      "possono scrivere ma decidi tu riga per riga: ore molto diverse, titolo che cambia solo per "
                      "maiuscole o punteggiatura, piano formativo, docente diverso, fine con giornate o completamenti "
                      "fuori dalle nuove date); «A mano» (da qui non si scrivono: codice non presente nel portale, "
                      "più edizioni con lo stesso codice, titolo diverso, edizione con iscritti senza esito, da "
                      "chiudere dalla sua pagina)."),
                ("p", "«Prova a secco» dice quanti valori verranno scritti, per tipo. «Applica i casi certi (foto "
                      "prima)» salva la foto delle edizioni e dei corsi toccati e scrive solo il gruppo «In "
                      "automatico». Per le righe «A tua scelta» filtra il gruppo, spunta quelle che vuoi e premi "
                      "«Applica le righe spuntate (foto prima)». Niente viene creato o cancellato; una riga cambiata "
                      "nel frattempo si salta. «Ripristina com'era» riporta indietro tutto ciò che il confronto ha scritto."),
                ("p", "I corsi senza data nel registro e senza edizione nel portale non compaiono: non c'è niente da "
                      "allineare. L'elenco si filtra per gruppo e per «Cosa cambia» e si cerca per codice, corso, "
                      "docente o nota; corso ed edizione sono link."),
            ],
        },
        {
            "id": "organigramma-controllo",
            "titolo": "Controllo organigramma: cosa non torna, com'era al…, registro delle modifiche",
            "blocchi": [
                ("p", "Organigramma › «Controllo organigramma» (amministratori dell'anagrafica, solo lettura). In alto cinque "
                      "riquadri, ognuno porta alla sua tabella: «Persone senza capo» (con la regola di «Capo di ogni persona»), "
                      "«Reparti e aree senza responsabile» (solo quelli con persone in forza), «Cicli nel «riporta a»» (ruoli "
                      "che si riportano a vicenda, o capi in cerchio), «Responsabili cessati o in uscita» (pratica di uscita "
                      "aperta o cessazione futura), «Da confermare: responsabili in più reparti» (segnalazione, non errore: può andare bene, basta verificarlo)."),
                ("p", "«Com'era al…»: scegli un giorno (o un fine mese) e la pagina mostra l'ultima foto fino a quel giorno: "
                      "reparti con responsabili e numero di persone, e per ogni persona reparto, area, capo e ruoli, con "
                      "«Cambiato» se oggi è diverso. Le foto si salvano ogni notte alle 23:45, solo se qualcosa è cambiato: "
                      "la prima la notte dopo l'aggiornamento."),
                ("p", "«Registro delle modifiche»: da una foto alla successiva (e dall'ultima a oggi) chi è entrato o uscito, "
                      "chi ha cambiato capo, reparto, area o ruoli, i responsabili di reparti e aree, le rinomine e i "
                      "«riporta a» dei ruoli, con prima e dopo. Niente PDF."),
            ],
        },
        {
            "id": "organigramma-ufficiale",
            "titolo": "Organigramma ufficiale: disegnarlo, pubblicarlo, stamparlo",
            "blocchi": [
                ("p", "Il «Diagramma» è calcolato dai dati; l'organigramma «Ufficiale» invece lo disegni tu, come in Word, "
                      "oppure lo fai costruire dai ruoli con «⚙ Dai dati», e lo pubblichi con numero di revisione. Il "
                      "disegno non cambia ruoli, «Riporta a», assegnazioni, capi né permessi: li legge soltanto per "
                      "nomi, foto e avvisi."),
                ("ul", [
                    "«＋ Nuovo organigramma»: nome, descrizione e, se vuoi, l'ambito dei ruoli (Produttivo, ISO 45001…). "
                    "Puoi averne più di uno.",
                    "«✎ Disegna» apre la tela sulla bozza. A sinistra le schede Ruoli, Persone, Mansioni e Testo libero: "
                    "trascina un elemento sulla tela (o cliccalo per metterlo al centro). Un ruolo con una sola persona "
                    "porta anche il suo nome; un ruolo con più persone mostra quante sono.",
                    "Riquadri: si spostano trascinandoli, si ridimensionano col quadratino in basso a destra. A destra "
                    "scegli ruolo, persona, mansione, testo mostrato, colore e stile (Pieno, Bordo, Tratteggio).",
                    "Collegamenti: seleziona il riquadro, «🔗 Collega», poi clicca quello superiore; oppure scegli «Sotto» "
                    "a destra. «Linea di staff» la rende tratteggiata e di fianco (RSPP, medico, consulenti).",
                    "Gruppi («team»): «⬚ Nuovo gruppo» e trascinaci dentro i riquadri; spostando il gruppo si sposta tutto.",
                    "Ogni modifica si salva da sola in bozza («Salvato in bozza alle …»). Ctrl+Z annulla, Ctrl+Y ripete, "
                    "Canc toglie il riquadro scelto, le frecce lo spostano di 10 px, Ctrl+rotella fa lo zoom.",
                ]),
                ("p", "«⚙ Dai dati» (nella barra della tela, o «Parti da: Dai ruoli del portale» in «＋ Nuovo "
                      "organigramma») costruisce il disegno dall'albero dei ruoli («Riporta a»): scegli il ruolo di "
                      "partenza (di serie quello con più ruoli sotto, di solito il CEO) e «Fino al livello» (di serie "
                      "tutti). Ogni riquadro è «ruolo + tutti i titolari», quindi quando una persona cambia ruolo il nome "
                      "si sposta da solo. Con «Chi sta sotto l'ultimo livello va nell'elenco» i ruoli più in basso "
                      "finiscono nell'elenco collaboratori dell'ultimo riquadro (come l'Allegato C a tre livelli). I ruoli "
                      "senza superiore e senza sottoposti restano fuori: la finestra li elenca, si collegano con «Riporta "
                      "a» in Ruoli."),
                ("ul", [
                    "«Aggiorna dai dati»: tiene posizioni, colori, testi, linee spostate e riquadri a testo libero, e "
                    "cambia solo quali ruoli ci sono e sotto chi stanno. I ruoli nuovi entrano in colonna sotto il "
                    "loro superiore. «Genera di nuovo» rifà il disegno da capo; Ctrl+Z annulla entrambi.",
                    "«Aggiorna la bozza da sola quando cambiano i ruoli» (di serie acceso): se un ruolo nasce, viene "
                    "tolto o disattivato, cambia ambito o «Riporta a», la bozza si riallinea da sola e nell'elenco "
                    "compare «aggiornata dai ruoli del portale». Non pubblica niente: la nuova revisione la pubblichi "
                    "o la mandi in firma tu. Un organigramma in firma non viene toccato.",
                ]),
                ("p", "«☰ Riepilogo modifiche» elenca cosa cambia rispetto alla revisione in vigore: aggiunto, spostato, "
                      "rinominato, modificato, tolto e «solo grafica». Con la firma su portale accesa (di serie) il "
                      "pulsante è «✍ Invia in firma…»: vedi la sezione sulla firma. Se un amministratore la spegne, "
                      "«Pubblica…» chiede nota di revisione, «Approvato da» e data di emissione e crea subito la "
                      "revisione successiva. Le revisioni vecchie restano nello «Storico revisioni», con «Confronta»."),
                ("p", "«⚠ avvisi» segnala dove il disegno non corrisponde più al portale: persona cessata, persona che "
                      "nella scheda non ha il ruolo del riquadro, ruolo o mansione eliminati o disattivati, e, se hai "
                      "scelto un ambito, i ruoli di quell'ambito con persone ma non disegnati. Gli avvisi non bloccano la "
                      "pubblicazione e non correggono niente."),
                ("p", "Due stili, scelti nella barra della tela: «Stile HUB» (colori del portale, sigle in etichette, "
                      "iniziali delle persone) e «Stile Documento» (bianco e nero con ruoli in blu, come l'allegato in "
                      "Word). Il disegno è lo stesso: cambia solo l'aspetto, a video e in stampa."),
                ("ul", [
                    "«Reparto»: nome del reparto in testa al riquadro (es. SALES DEPT). Dalla scheda «Testo libero» "
                    "c'è il riquadro «Reparto» già pronto.",
                    "«＋ altro ruolo dello stesso responsabile»: più ruoli sullo stesso riquadro (es. MSM e BDO).",
                    "«Responsabili: tutti i titolari del ruolo»: mostra tutte le persone che hanno il ruolo (es. capi reparto).",
                    "«Elenco collaboratori» → «＋ elenca i titolari di un ruolo»: sotto il responsabile compaiono le "
                    "persone con quei ruoli, nella forma «Cognome Nome – SIGLA», e l'elenco si aggiorna da solo quando "
                    "cambiano le assegnazioni. «×» toglie una persona da quell'elenco, «↺» la rimette; «Sigla del ruolo "
                    "accanto ai nomi» si può spegnere (Preposti, squadre). «Righe scritte a mano» aggiunge voci libere; "
                    "una riga vuota fa spazio.",
                    "«Icona»: datore di lavoro, medico, RSPP/ASPP, preposto, antincendio, primo soccorso, RLS, lavoratori e altre.",
                    "Collegamento «Dall'alto», «Di lato» (la linea scende lungo il superiore ed entra dal fianco, per i "
                    "sotto-reparti in colonna) o «Staff» (tratteggiata). «Linea verso i sottoposti» la fa partire da "
                    "sinistra, dal centro o da destra del superiore.",
                    "Le linee si trascinano sulla tela: il tronco e le discese verso un riquadro di lato, le barre "
                    "comuni e le linee che entrano dal fianco in su e in giù (la linea si colora di azzurro sotto il "
                    "mouse). Doppio clic su una linea la rimette dove la mette il disegno automatico; «Rimetti "
                    "automatiche» nel pannello del riquadro lo fa per tutte le sue linee. Lo spostamento resta anche "
                    "in stampa e nella revisione pubblicata, e nel riepilogo conta come modifica grafica.",
                    "«⛶ Schermo intero» (o il tasto F) porta la tela a tutto schermo con la barra dei comandi; "
                    "si esce con «✕ Esci» o con Esc.",
                    "Se un riquadro si allunga (elenco più lungo, stile più alto) i riquadri sotto nella stessa colonna "
                    "scendono da soli e non vengono coperti.",
                ]),
                ("p", "«📄 Foglio»: titolo e sottotitolo, intestazione del riquadro in alto, azienda, logo e piè di pagina "
                      "della stampa. Nel piè di pagina «{rev}» diventa il numero di revisione (es. «Allegato C {rev} – "
                      "Organigramma» → «Allegato C Rev.20 – Organigramma»). Il logo è quello caricato nelle impostazioni "
                      "grafiche del portale. Anche il foglio va nella revisione pubblicata."),
                ("p", "«⬇ Stampa / PDF» apre la pagina di stampa: formato A3, A4 orizzontale o A4 verticale (lo stile "
                      "Documento parte in A4 verticale), poi «Stampa / Salva PDF» → «Salva come PDF». Dall'elenco, "
                      "«⬇ Stampa insieme» mette più organigrammi pubblicati in un solo PDF, una pagina ciascuno "
                      "(es. aziendale e sicurezza dell'Allegato C). Dalla tela, «Anteprima PDF» stampa la bozza con la "
                      "scritta «BOZZA NON PUBBLICATA»."),
                ("nota", "Vedere gli organigrammi ufficiali segue il permesso del Diagramma; disegnare e pubblicare spetta a "
                         "chi gestisce l'anagrafica (stesso permesso della modifica dei ruoli). «Scarta bozza» torna alla "
                         "revisione in vigore; «⚙ Dati» → «Archivia» toglie l'organigramma dall'elenco."),
            ],
        },
        {
            "id": "organigramma-ufficiale-firma",
            "titolo": "Organigramma ufficiale: firma su portale (MT CN 08)",
            "blocchi": [
                ("p", "Come prevede la MT CN 08 §7.2.1, la revisione la redige chi disegna e la approva RDD, delegato del "
                      "CEO. Nel portale entrambi firmano con le proprie immagini del Registro timbri (MOD.130): la "
                      "revisione entra in vigore solo dopo l'ultima firma."),
                ("ul", [
                    "Sulla tela, «✍ Invia in firma…»: nota di revisione, data di emissione e le caselle richieste. La "
                    "casella «Redazione» la firmi subito tu: scegli Firma (o Sigla), inserisci il codice dell'app di "
                    "autenticazione (se usi la 2FA con app) o la password del portale, spunta «Ho verificato…» e premi "
                    "«✍ Firma e invia».",
                    "Da quel momento la bozza è congelata: non si modifica finché è in firma. Chi ricopre oggi il ruolo "
                    "RDD riceve la notifica «Documento da firmare»; nell'elenco l'organigramma mostra «Rev.N in firma» "
                    "e a RDD il pulsante «✍ Apri e firma».",
                    "RDD apre il documento: vede il disegno congelato, «Cosa cambia» rispetto alla revisione in vigore e le "
                    "firme già apposte. «✍ Firma come Approvazione» permette di scegliere Firma, Timbro o Timbro + firma "
                    "fra le proprie immagini; dopo la conferma la revisione entra in vigore con «Approvato da» compilato "
                    "dal portale (nome e sigla del ruolo).",
                    "«Respingi…» chiede un motivo, avvisa chi ha inviato e rende di nuovo modificabile la bozza. «Ritira» "
                    "(chi ha inviato o chi disegna) annulla la richiesta: le firme già apposte decadono.",
                ]),
                ("p", "Stampa e pagina della revisione mostrano le caselle con le immagini, la data e ora di ogni firma, "
                      "il modo di conferma, il codice di verifica (es. «7F3A-91C2») e l'impronta SHA-256 del contenuto "
                      "firmato. Durante la firma «⬇ Anteprima PDF» stampa il documento con la scritta «IN FIRMA · NON IN "
                      "VIGORE»."),
                ("ul", [
                    "Ognuno firma solo con le proprie immagini: quelle degli altri non sono mai selezionabili. Valgono "
                    "solo i record attivi del Registro timbri, non sospesi, non archiviati e non ritirati.",
                    "La stessa persona non firma due caselle dello stesso documento.",
                    "Se nessun utente del portale ricopre il ruolo RDD (o il ruolo manca nel catalogo), l'invio viene "
                    "bloccato con un avviso.",
                    "Le immagini usate vengono copiate nella casella: sostituire o ritirare il timbro dopo non cambia "
                    "i documenti già firmati.",
                ]),
                ("p", "«✍ Firme richieste» nell'elenco (solo amministratori del portale): accende o spegne la firma su "
                      "portale e definisce fino a quattro caselle in ordine di firma, ognuna con «Chi firma» (chi invia "
                      "in firma oppure un ruolo del catalogo) e le immagini ammesse (Firma, Timbro, Sigla)."),
                ("nota", "È una firma interna con traccia nel portale (chi, quando, come ha confermato, impronta del "
                         "contenuto), non una firma digitale qualificata. Firmare segue il permesso di vedere "
                         "l'organigramma: decide la casella, non il menu."),
            ],
        },
        {
            "id": "scadenzario",
            "titolo": "Scadenzario: filtrare per periodo e agire dalla riga",
            "blocchi": [
                ("p", "Oltre a tipo, stato e reparto, il menu «Periodo» mostra solo le scadenze di «Questo mese», del "
                      "«Prossimo mese» o di un «Intervallo…» (dal / al, anche una sola data). Con un periodo scelto il "
                      "filtro di stato non conta; l'export Excel/PDF dei risultati filtrati usa lo stesso periodo."),
                ("p", "Ogni riga ha, a destra, un solo pulsante «↻ Rinnova», uguale in tutte le viste (Gruppi, Elenco, Affiancata):"),
                ("ul", [
                    "Visita medica → apre «Nuova giornata di visite» già sul tipo giusto (chi ha visita scaduta o mancante è proposto come candidato).",
                    "Qualifica → apre «Nuova sessione di rinnovo» del tipo (solo per chi gestisce le qualifiche).",
                    "Formazione → porta nella creazione dell'edizione del corso con la persona già iscritta (serve il permesso di modifica della formazione). In fondo alla pagina resta la selezione multipla per corso.",
                    "Contratto → apre una finestra già compilata dall'ultimo contratto: inizio il giorno dopo la scadenza, stessa tipologia, livello e qualifica; la data di fine vuota vuol dire tempo indeterminato. Al salvataggio il contratto precedente resta nello storico della scheda e si torna allo scadenzario (solo utenti HR).",
                    "Sessione formativa → «Apri sessione»: la data è la prima fine prevista ancora aperta della persona; compaiono solo le sessioni che puoi aprire.",
                    "Fine periodo di prova → «Apri scheda» sulla sezione Contratto: la prova non si rinnova, si conferma o si trasforma da lì.",
                ]),
                ("p", "Lo stesso pulsante compare nelle altre pagine del modulo accanto a ogni stato «scaduto», «mancante» o «senza»: porta sempre all'azione già precompilata, senza cercarla altrove."),
            ],
        },
        {
            "id": "passaggi",
            "titolo": "Dopo un'azione: si torna da dove si era, o si va al passo dopo",
            "blocchi": [
                ("ul", [
                    "«↻ Iscrivi» / «↻ Rinnova» di un corso (da mansione, lacune, libretto, scadenzari, piano del "
                    "cambio mansione, onboarding): se il corso ha già un'edizione pianificata o in corso, la pagina "
                    "propone «Iscrivi qui»; altrimenti si compila la nuova edizione. Dopo, sugli iscritti compare "
                    "«← Torna a dove eri»; «Annulla» riporta alla pagina di partenza.",
                    "«+ Visita» e «↻ Rinnova» delle visite: dopo aver registrato la giornata, «← Torna a dove eri».",
                    "«↻ Rinnova» di una qualifica (da scadenzario, matrice, libretto, cruscotto, scheda qualifica): "
                    "salvato il rinnovo nella scheda si torna alla pagina di partenza.",
                    "Spostamento o cambio mansione: si torna sul riquadro «Spostamenti organizzativi» con il numero "
                    "delle cose da fare; ogni voce del piano di adeguamento ha il suo pulsante («↻ Iscrivi» per un "
                    "corso, «+ Visita», «Consegna DPI»). Se il piano non si genera compare un avviso. Gli stessi "
                    "pulsanti sono nella pagina «Cambi mansione».",
                    "Nuovo dipendente con «Avvia onboarding»: dopo il salvataggio si apre direttamente la pratica; se "
                    "la pratica non parte compare un avviso.",
                    "Onboarding: le voci automatiche (visita, corso, DPI, account) hanno il pulsante per farle; quando "
                    "non resta niente da spuntare compare «✓ Chiudi la pratica».",
                    "Registro presenze: in alto «Lezione N →» per la successiva; all'ultima, «Esiti e completamenti →».",
                    "Foglio firme: a chi ha già una presenza si aggiungono solo le firme mancanti; chi risulta assente viene "
                    "segnalato. Presenza parziale: valgono le ore scritte, senza ore metà giornata.",
                    "Documenti: nell'edizione si vedono tutti, giornata per giornata, con «Manca: …» dove serve; nella pagina "
                    "della giornata i suoi. Si trascinano sulla giornata; «Scarica tutto» fa uno ZIP. I tipi e quelli "
                    "obbligatori si scelgono in «⚙ Configura». Un registro può valere per «Più giornate…» o essere «È su "
                    "carta», con scritto dove si trova.",
                    "Presenze a mano di tutto il corso: «▦ Presenze di tutte le giornate» nel dettaglio dell'edizione, "
                    "persone in riga e giornate in colonna; «Riempi le vuote» segna solo le caselle senza presenza.",
                ]),
            ],
        },
        {
            "id": "conformita-abilitazioni",
            "titolo": "Abilitazioni: carrellista, PLE, BLS-D, primo soccorso, antincendio",
            "blocchi": [
                ("p", "Un'abilitazione è una voce del catalogo Qualifiche. Il corso la rilascia o la rinnova, la "
                      "persona la possiede con la sua scadenza e l'attestato, e la pagina dell'abilitazione dice a chi serve."),
                ("ul", [
                    "Pagina dell'abilitazione, riquadro «Serve a»: si scelgono il «Ruolo» (es. Squadra Antincendio), la "
                    "«Mansione di rischio» (es. CARRELLISTA) e il «Mezzo (categoria)» (es. Carrelli elevatori), poi «Salva». "
                    "Con «Presenti in azienda» spuntato chi ce l'ha valida porta il bollino nella lista dei presenti.",
                    "I quattro numeri in alto sono «Valide», «In scadenza» (entro 90 giorni), «Scadute» e «Mancanti»: "
                    "gli stessi delle tabelle «Dipendenti che la possiedono» e «Richiesta a, ma mancante».",
                    "Corsi collegati: ogni corso è «Corso base» o «Aggiornamento» (campo «Tipo di corso per "
                    "l'abilitazione» nella scheda del corso). A chi manca l'abilitazione si propone il corso base, a "
                    "chi scade l'aggiornamento.",
                    "«Qualifiche per reparto» (menu Qualifiche › Qualifiche e certificati › Per reparto): una riga per persona con le abilitazioni "
                    "che ha e quelle che le servono; filtri «Reparto», «Abilitazione», «Stato»; «Stampa» fa un foglio "
                    "per reparto, «Esporta» scarica Excel o PDF.",
                    "Scheda dipendente, riquadro «Abilitazioni e qualifiche»: in alto «Le servono e non le ha», con il "
                    "motivo e il corso da fare; accanto a quelle possedute «Serve per».",
                    "«Il mio team»: riquadro «Abilitazioni» della persona scelta, con scadenza e stato.",
                    "Scheda del mezzo (Asset): riquadro «Chi può usarlo» con le persone abilitate e la scadenza; chi ha "
                    "l'abilitazione scaduta è segnato.",
                    "Presenti in azienda: l'incarico (Primo Soccorso, Antincendio…) diventa grigio con «scaduta» se il "
                    "ruolo chiede un'abilitazione che la persona non ha valida.",
                ]),
            ],
        },
        {
            "id": "conformita-quadro",
            "titolo": "Qualifiche e abilitazioni: le tre fonti di una persona affiancate",
            "blocchi": [
                ("p", "Menu Qualifiche › Qualifiche e certificati › «Qualifiche e abilitazioni» (anche «Quadro completo» "
                      "nel riquadro «Abilitazioni e qualifiche» della scheda dipendente). Una riga per persona in forza, "
                      "nell'ambito del tuo ruolo, con tre colonne."),
                ("ul", [
                    "«Qualifiche possedute»: la registrazione più recente per tipo (patentini, nomine, abilitazioni), "
                    "con stato e scadenza. Il nome apre la scheda della qualifica.",
                    "«Processi MOD.128»: i processi qualificati a cui la persona è abilitata, con l'esito dei requisiti "
                    "del processo, i ruoli e la scadenza. Non è una qualifica: è una certificazione di processo.",
                    "«Requisiti di oggi»: le qualifiche che oggi chiedono alla persona il ruolo operativo, il Mansionario, "
                    "i processi MOD.128 e la mansione di rischio, con chi le chiede e se ci sono («Manca», «Scaduta»…).",
                    "Riquadri in alto (si cliccano e filtrano): «Persone», «Da sistemare» (richiesta mancante o scaduta), "
                    "«In scadenza» (entro 90 giorni), «MOD.128 non in regola», «Non richieste oggi» con i motivi.",
                    "Filtri «Reparto» e «Persona» (nome o cognome); «Esporta» scarica Excel o PDF con una riga per voce e la colonna «Fonte».",
                    "«Non richiesta oggi» = scaduta o in scadenza ma nessuna regola la chiede. Il motivo è scritto sotto: "
                    "«Persona cessata»; «Nessuna regola «Serve a»» (il tipo non è collegato a nessun ruolo, mansione, "
                    "processo o mansione di rischio: se serve, collegalo da «Serve a» nella scheda della qualifica); "
                    "«Ruolo lasciato» (con il ruolo chiuso e la data, o il processo non più attivo). Lo stesso motivo "
                    "compare nello scadenzario (anche nell'export, colonna «Perché non richiesta»), nella scheda della "
                    "qualifica e nella scheda dipendente.",
                    "Riquadro giallo «N tipi di qualifica non hanno nessuna regola «Serve a»» (nel quadro e nello scadenzario, "
                    "quando ci sono non richieste): elenca i tipi che qualcuno possiede ma che nessuna regola chiede, con il "
                    "numero di persone; il nome apre «Serve a» nella scheda della qualifica. Finché non è compilato, le loro "
                    "scadenze non danno allarmi.",
                    "«Applica le regole consigliate…» (amministratori dell'anagrafica) apre un'anteprima: per ogni tipo "
                    "riconosciuto dal nome dice a chi servirà (formazione lavoratori a tutti i ruoli aziendali; BLS-D, primo "
                    "soccorso e antincendio ai ruoli degli addetti; preposti, RLS e ASPP ai ruoli con quel nome; carrelli alle "
                    "mansioni di rischio con carrello), quante persone la devono avere oggi e dopo e quante di queste l'hanno "
                    "mancante o scaduta. Se nel portale manca il ruolo o la mansione la riga è «Da completare a mano». "
                    "Niente cambia finché non premi «Applica le regole consigliate»; le regole si tolgono da «Serve a».",
                ]),
            ],
        },
        {
            "id": "conformita-qualifiche",
            "titolo": "Conformità, libretto, qualifiche e onboarding: dal numero all'azione",
            "blocchi": [
                ("p", "Ogni numero si clicca e porta all'elenco già filtrato; ogni riga da sistemare ha il suo pulsante."),
                ("ul", [
                    "Dashboard HR: «Persone con formazione o visite scadute» apre la Conformità con solo i non conformi; "
                    "nelle barre «Obblighi del personale» le voci «In scadenza», «Scaduti» e «Da acquisire» aprono il "
                    "Libretto sanitario nella vista per requisito; «Mansioni da guardare» porta al Mansionario già "
                    "filtrato (scoperte, uomo solo, concentrate).",
                    "Libretto sanitario, vista per requisito: colonna «Azione» con «↻ Rinnova» per i corsi (edizione "
                    "con la persona già iscritta), «+ Visita» per le visite (giornata di visite sul tipo giusto), "
                    "«↻ Rinnova» per le qualifiche e «Apri DPI» per i DPI. Il pulsante compare solo a chi ha il permesso.",
                    "Conformità alla mansione: i badge Formazione, Visite, Qualifiche e DPI aprono la scheda della "
                    "persona sulla sezione giusta. Conta le stesse persone della dashboard: senza i cessati e solo le "
                    "schede che il ruolo può vedere. Dalla pagina di una mansione di rischio, «Conformità / Idoneità» "
                    "mostra solo chi ha quella mansione (in alto «mostra tutti» per togliere il filtro).",
                    "Scheda dipendente, riquadro «Idoneità e scadenze»: i bollini Formazione, Visite mediche, "
                    "Qualifiche e DPI (con quante cose ci sono da sistemare) aprono la scheda giusta.",
                    "Qualifiche: la scheda del tipo, l'elenco e la «Matrice qualifiche» contano solo la qualifica "
                    "corrente di ogni persona (un rinnovo registrato a parte non lascia la vecchia «scaduta») e "
                    "niente cessati: gli stessi numeri del cruscotto e dello scadenzario. I corsi della qualifica si "
                    "aprono con un clic; dalla sessione di rinnovo il nome porta alla qualifica.",
                    "Visite mediche: «Scadute» e «In scadenza» non contano i cessati, come lo scadenzario a cui "
                    "portano. «Senza visita (da ruolo)» parte dai ruoli operativi del tipo di visita.",
                    "Onboarding: «Ingressi a 30 giorni», «Fine prova a 30 giorni» e «Pre-ingresso» aprono l'elenco "
                    "con solo quelle pratiche («mostra tutte» per tornare).",
                    "Cruscotto MOD.128: «Processi in scadenza» e «Processi scaduti» portano alla tabella dei processi in scadenza.",
                    "Scheda dipendente, riquadro Qualifiche: il blocco «Processi qualificati (MOD.128)» elenca i processi "
                    "della persona con ruolo, stato (Qualificata, In scadenza, Incompleta, Non qualificata) e scadenza; "
                    "il nome del processo apre il suo dettaglio.",
                ]),
            ],
        },
        {
            "id": "leggi-attestato",
            "titolo": "Registrare l'attestato di un ente esterno",
            "blocchi": [
                ("p", "Formazione → «Leggi un attestato» (serve il permesso di modifica della formazione): carichi il PDF o la foto, "
                      "«Leggi il documento» propone dipendente, corso, date, ore, ente e numero; controlli e premi «Registra il completamento». "
                      "Il corso va a libretto e nello scadenzario, il file nel box documenti. Passi e limiti nella guida «Formazione d'aula»."),
            ],
        },
        {
            "id": "stato-operativo",
            "titolo": "Stato operativo della persona (scheda › Sicurezza)",
            "blocchi": [
                ("p", "Il riquadro in cima alla sezione Sicurezza della scheda dice se la persona può operare nella "
                      "mansione. «Non idoneo a operare» viene solo dalla visita medica (giudizio di non idoneità, o "
                      "visita del cambio mansione mancante secondo la regola scelta). «Formazione obbligatoria da "
                      "completare» è un avviso, mai un blocco: un corso obbligatorio scaduto o mai fatto, o una "
                      "qualifica richiesta mancante, scaduta, sospesa o revocata; l'elenco sotto dice quali. La "
                      "formazione la vede anche chi non ha il permesso visite. Sotto compaiono le segnalazioni del "
                      "diario preposto che riguardano la persona."),
            ],
        },
        {
            "id": "attestati-sicurezza",
            "titolo": "Attestati sicurezza (ISO 45001)",
            "blocchi": [
                ("p", "Salute e sicurezza → sezione «Attestati» (anche dal Cruscotto sicurezza): una riga per dipendente e corso di "
                      "sicurezza con l'ultimo completamento idoneo, la scadenza («Valido», «In scadenza» entro 90 giorni, «Scaduto», "
                      "«Senza scadenza», «Mancante» = corso obbligatorio per la persona mai frequentato), l'ente e l'attestato: "
                      "«Apri» se il file è archiviato, «Manca» se non c'è (con il link all'attestato generato dal portale), "
                      "«Da frequentare» per i mancanti. Lo stato è lo stesso di scadenzario, cruscotto e report 45001: vale "
                      "solo l'ultimo completamento, anche se uno più vecchio non aveva scadenza. Serve il permesso di vista della formazione."),
                ("def", [
                    ("Corsi di sicurezza", "tipo del corso o piano formativo «Sicurezza», corso legato a un rischio della mansione, "
                                           "abilitazione di categoria Sicurezza, obbligo di legge o da Accordo Stato-Regioni. "
                                           "La regola è scritta anche in pagina."),
                    ("Filtri", "dipendente, corso, reparto, scadenza, «Solo senza attestato», «Anche ex dipendenti» (esclusi di base)."),
                    ("Esporta", "Excel o PDF delle righe filtrate o di tutto."),
                    ("ZIP attestati", "i file delle righe filtrate in un unico ZIP, una cartella per corso (al massimo 500 file): "
                                      "pronto per un audit."),
                ]),
                ("p", "I file mancanti si caricano da Formazione → «Leggi un attestato» (uno alla volta) o da Impostazioni → «Attestati da cartella» (in blocco)."),
            ],
        },
        {
            "id": "attestati-cartella",
            "titolo": "Caricare in blocco gli attestati di una cartella",
            "blocchi": [
                ("p", "Impostazioni anagrafica → Altre pagine → «Attestati da cartella» (serve il permesso di modifica della formazione; "
                      "non è nel menu): scrivi la cartella di rete e "
                      "premi «Leggi la cartella». Il portale legge PDF e immagini, anche le scansioni, e per ogni file propone dipendente, "
                      "corso e data con l'esito: «Si collega a un completamento», «Crea il completamento», «Da completare», «Già nel portale», "
                      "«Escluso». Abbini ogni sottocartella a un corso («Salva i corsi»), correggi le righe da completare e premi "
                      "«Carica N attestati». Prima di caricare il riquadro «Controllo prima di caricare» dice cosa succederà e "
                      "quali righe hanno un avviso (corso archiviato, data nel futuro, stesso file due volte, due file per lo "
                      "stesso completamento, persona sotto i 15 anni, data dopo la cessazione, a meno di 180 giorni da un "
                      "completamento già registrato): quelle non si caricano e passano in «Da completare» con il motivo. "
                      "I file della cartella non vengono toccati."),
                ("ul", [
                    "Collegamento: stessa persona e stesso corso entro 15 giorni; se il completamento ha già il file, la riga è «Già nel portale».",
                    "Se c'è solo l'anno nel nome del file, vale la data del completamento già registrato in quell'anno; altrimenti la data va indicata.",
                    "«Completamenti senza attestato» (pagina principale) e la colonna «Attestato» nella scheda del corso mostrano i file che mancano.",
                    "In blocco: filtra per esito, tipo, sottocartella o ricerca, spunta i file (o «tutti i N file di questo filtro») e in "
                    "«Sui file selezionati» assegna Dipendente, Corso, Data del corso e/o Tipo; i campi vuoti non cambiano, un tipo diverso da "
                    "Attestato toglie il file dal caricamento.",
                    "File «Altro» (il percorso non dice cosa sono): il portale li apre e li considera attestati solo se nel testo "
                    "c'è «attestato», «si attesta», «certifica che», «ha frequentato» o «ha partecipato» e non c'è «registro presenze», "
                    "«foglio firme», «questionario», «test di verifica» o «verbale»; filtro «Riconosciuti dal testo»: restano «Da completare» "
                    "finché non li confermi. Filtro «Cartella ≠ corso»: la cartella parla di un tema (antincendio, primo soccorso, "
                    "RSPP, carrelli, sicurezza lavoratori…) che non c'entra col corso; «Ricontrolla i file» manda in «Da completare» "
                    "quelli già pronti; i già caricati nel corso sbagliato si spostano con «Sposta nel corso della regola» (foto per attestato, ripristinabile da «Foto dei dati»). Per le letture "
                    "vecchie: «Leggi i file «Altro»» nel riquadro sopra i filtri.",
                    "«Regole da controllare» (sopra le sottocartelle): regole salvate con un corso che non c'entra col nome della "
                    "sottocartella (es. «_PES_PEI» su un corso ESRS) o su un corso archiviato, con il corso proposto; «Correggi» "
                    "cambia la regola (vale per tutte le letture) e rivaluta i file della lettura; i già caricati si spostano poi "
                    "con «Sposta nel corso della regola».",
                    "«Nomine» (nella lettura, se ci sono file «Nomina»): «Leggi i file «Nomina»» propone per ogni file persona, "
                    "incarico (ruolo dell'organigramma della sicurezza: Squadra antincendio, Preposto, RLS…) e data. «Pronta» solo "
                    "con dati certi: persona dal nome del file o dal codice fiscale, un solo incarico dalla cartella, data nel nome "
                    "del file; nome trovato solo nel testo (può essere chi firma), più persone, data letta nel documento o persona "
                    "cessata = «Da controllare» con il motivo. «Conferma» (con persona, incarico o data corretti) la rende pronta. "
                    "La tabella è la prova a secco: «Registra N nomine pronte» crea gli incarichi (dalla data della nomina), "
                    "«Annulla le nomine registrate» toglie solo quelli creati da questa lettura. «Già nel portale» = l'incarico c'è già.",
                    "Rilettura di una cartella già letta: «Solo file nuovi o cambiati» (spuntato) salta i file con lo stesso "
                    "percorso, dimensione e data di una lettura precedente; nell'elenco delle letture «(N già letti)», nella "
                    "lettura il riquadro «Già letti, saltati». Togliendo la spunta si rilegge tutto.",
                    "«Persone non riconosciute»: file raggruppati per nome letto nel file; per ogni gruppo «È un dipendente», "
                    "«Ex dipendente» (cognome, nome, data di cessazione: entra in anagrafica come cessato, senza account; serve "
                    "l'amministrazione dell'anagrafica) o «Non è un dipendente» (esclusi). Nelle righe, proposte da confermare: "
                    "«È COGNOME NOME?» (cognome nel nome del file) e «Il gg/mm/aaaa?» (solo l'anno: date in cui il corso risulta fatto).",
                    "Sottocartella senza corso nel catalogo: «+ Crea il corso» apre il nuovo corso con il nome della cartella.",
                ]),
            ],
        },
        {
            "id": "corsi-tipi-modalita",
            "titolo": "Corsi, tipi e modi di farli",
            "blocchi": [
                ("p", "Il corso dice cosa si impara; come si fa lo dice il riquadro «Come si fa questo corso» nella sua scheda: "
                      "«Online quando si vuole» (sempre aperto: Accendi/Spegni; visibile quando è pubblicato e ha almeno una slide) "
                      "e «Con edizioni». Slide e test del corso valgono per entrambi."),
                ("def", [
                    ("Modalità delle edizioni", "In aula, in azienda · Presso ente esterno · Online in diretta · Online: slide + "
                                                "test · Misto: aula + test online."),
                    ("Elenco Corsi", "filtri «Come si fa» con i conteggi e «Tipo» (anche «Senza tipo»)."),
                    ("Cerca nei corsi", "guarda codice, titolo, ente, piano e, dalle edizioni, codice edizione, docente ed ente "
                                        "docente; i risultati si aggiornano mentre scrivi. In cima codice uguale, poi titolo, "
                                        "poi gli altri campi; se la frase non trova niente cerca le parole in qualsiasi ordine "
                                        "e lo dice. Stessa precedenza in Ctrl+K. La ricerca cerca dentro i «Filtri "
                                        "attivi»: la × toglie un filtro, ««testo» in tutti i corsi» cerca in tutto il catalogo. "
                                        "Con il codice esatto di un corso o di un'edizione, Invio o «Cerca» apre la scheda."),
                    ("Tipi di corso", "Formazione → Tipi di corso: tipi e colori, «Tipo per piano» per dare il tipo a tutti i corsi "
                                      "di un piano, «Piani da rivedere» per accorpare i piani doppi (corsi, regole e assegnazioni "
                                      "passano al piano scelto, il vecchio si disattiva) o segnarli «Non sono doppi». "
                                      "Colonna «Per superarlo»: presenza minima e verifica finale che valgono per i corsi "
                                      "del tipo senza regola propria (Modifica sul tipo; vuoto = presenza minima generale)."),
                    ("I miei corsi online", "per il dipendente: Da fare per scadenza, Altri corsi disponibili, Completati."),
                    ("Corso solo online", "Formazione → E-learning → «Nuovo corso e-learning»: il corso nasce online, senza "
                                          "edizioni d'aula, e dopo il salvataggio si apre subito la pagina di slide e test."),
                ]),
            ],
        },
        {
            "id": "corsi-prova-archiviare",
            "titolo": "Togliere un corso di prova o non più usato",
            "blocchi": [
                ("p", "Nella scheda del corso «Elimina». Se il corso ha edizioni, assegnazioni o iscrizioni si apre una finestra "
                      "con quello che verrebbe cancellato (edizioni, iscritti, assegnazioni, iscrizioni e-learning, slide, "
                      "domande) e il pulsante «Elimina corso di prova». Resta nel registro attività."),
                ("p", "Con completamenti registrati (attestati, anche annullati: restano per tracciabilità), edizioni completate o uso come modulo di un altro corso "
                      "non si elimina: Modifica corso › Stato «Archiviato». Archiviato spegne il corso (non più attivo): "
                      "esce da dashboard, copertura e scadenzario, che si ricalcolano subito; lo storico resta."),
                ("p", "Corso di aggiornamento: in Modifica corso › Classificazione, «Aggiornamento del corso» = il corso base che "
                      "rinnova (es. «Aggiornamento carrellisti» → «Carrellisti»). Il completamento dell'uno vale come ultimo "
                      "completamento dell'altro e l'obbligo è uno solo, sul corso base: fare l'aggiornamento chiude il base "
                      "scaduto in scadenzario, cruscotto, Skill Matrix e Attestati sicurezza. Un'assegnazione «Esonerato» "
                      "toglie l'obbligo del corso alla persona."),
            ],
        },
        {
            "id": "elearning-pagina-corso",
            "titolo": "Pagina di un corso online: stato, risultati, cronologia, «Fai ripetere»",
            "blocchi": [
                ("p", "Gestione e-learning → corso. In alto «Visibile ai dipendenti» o «Non visibile ai dipendenti» con i controlli: "
                      "slide, quiz (domande con la risposta giusta), pubblicazione e link aperto («funzionante» o perché no). Basta "
                      "«Pubblica»: la conferma RSPP delle regole FAD è facoltativa."),
                ("def", [
                    ("Risultati", "una riga compatta per persona: chi è tenuto al corso (mansione, rischi, regole, «Obbligatorio "
                                  "per tutti»), chi è assegnato o iscritto, chi l'ha fatto da qualunque strada e i quiz del link "
                                  "aperto «Da abbinare». Colonne: «Perché» (requisito, «Assegnato» con chi e quando, «Da ripetere», "
                                  "«Facoltativo»; «non assegnato» in arancio = tenuto ma nessuno gliel'ha chiesto, niente promemoria), "
                                  "Stato (Da iniziare, In corso, Completato, Scaduto, Non superato, Da ripetere, Esonerato, Da abbinare), "
                                  "«Come» (Online · portale o link aperto, In aula · edizione, Registrato a mano, Import storico), "
                                  "«Completato il», «Valido fino al», «Entro il» (termine dell'assegnazione; in arancio se in ritardo). "
                                  "Filtri per stato e per motivo, ricerca, «Esporta» (Excel o PDF)."),
                    ("Cronologia", "clic su una riga: riquadro laterale con i fatti per ciclo (assegnazione, primo e ultimo accesso, "
                                   "tentativi del quiz, edizioni, completamento con attestato e versione, annullamenti) e le azioni "
                                   "«Fai ripetere», «Assegna» (tenuti non assegnati), «Sblocca tentativi», «Scheda persona»."),
                    ("Assegnazioni", "righe compatte con lo stato dei Risultati, chi ha assegnato e quando, «Entro il» in arancione se superato, "
                                     "nota «da ripetere» con motivo e ciclo; filtri Da fare, In ritardo, Da ripetere, Chiuse e ricerca; clic = cronologia."),
                    ("Fai ripetere", "per chi ha già fatto il corso (anche più persone selezionate): motivo obbligatorio, «Entro il» "
                                     "facoltativo e la scelta «Resta valido fino al nuovo» oppure «Non vale più da oggi» (annullato con "
                                     "il motivo). Si apre un nuovo ciclo: la persona rifà il corso da capo, quiz compreso; il completamento "
                                     "di prima resta nella cronologia."),
                    ("Assegnazioni", "«Assegna dipendenti» apre il pannello laterale con filtri per reparto, area, mansione, "
                                     "«Seleziona tutti» i filtrati, contatore e scadenza."),
                    ("Link aperto", "indirizzo e QR per chi non ha l'utente; quiz da abbinare."),
                    ("Versioni", "storico delle versioni fissate alla pubblicazione."),
                ]),
            ],
        },
        {
            "id": "formazione-dispense",
            "titolo": "Dispense dei corsi per i dipendenti",
            "blocchi": [
                ("ul", [
                    "Scheda corso → «Materiale del corso»: «Visibile ai dipendenti», «Solo a chi ha il corso», «Chiedi «Ho letto»», titolo.",
                    "I dipendenti le leggono in Sapere → «Corsi e dispense» (anche dal menu Formazione), nel corso online e nella lezione online.",
                    "Ricerca anche dentro i PDF; scaffali per tipo di corso; «Nuove dispense» 30 giorni, «Più consultate» 90 giorni.",
                    "«Ho letto la dispensa» va nel libretto formativo («Dispense lette»). I registri firme non sono mai visibili.",
                    "La propria scadenza di formazione (scadenzario, «Le mie attività» → «Formazione in scadenza», «La mia scheda») apre la pagina del corso.",
                ]),
            ],
        },
        {
            "id": "formazione-remediation",
            "titolo": "Edizioni, rinnovi e numeri: come funzionano ora",
            "blocchi": [
                ("ul", [
                    "Stato edizione non modificabile a mano: «Chiudi l'edizione», «Annulla», «Riapri» con motivo.",
                    "Annulla: iscritti «Ritirato»; rifiutato con completamenti o verifiche superate.",
                    "Chiusura: proposti «Ritirato» ex dipendenti e chi ha già il corso; presenza sul turno della persona.",
                    "Un completamento chiude rinnovi solo se valido; «Iscrivi al corso» (canale: in un'edizione / online sempre aperto o da pianificare) salta chi è in regola; rinnovo a 90 giorni.",
                    "Assegnazione automatica: chi è iscritto a un'edizione aperta del corso non riceve anche l'assegnazione.",
                    "Link aperto: tentativi e tempo del quiz rispettati; «Quiz superati da abbinare» in Corsi online.",
                    "«Obbligatorio»: «Sì · per tutti» o «Sì · per mansione/ruolo/processo»; Scadenzario → «Ricalcola scadenze».",
                    "Conformità: corso obbligatorio mai fatto e qualifica richiesta mancante = avviso; soglie 90/60.",
                    "Libretto formativo e pagine per persona solo entro l'ambito del ruolo.",
                ]),
            ],
        },
        {
            "id": "formazione-una-regola",
            "titolo": "Stati, soglie e obblighi: una regola sola",
            "blocchi": [
                ("ul", [
                    "Stato persona × corso uguale ovunque: Completato (valido), Scaduto, Da registrare, In corso, Da fare.",
                    "In scadenza entro 90 giorni, urgente entro 30 (formazione e qualifiche); visite mediche a 60.",
                    "«Obbligatorio per tutti i dipendenti» sul corso = obbligo per ogni persona in forza; senza obblighi la "
                    "Copertura dice «Nessun obbligo configurato».",
                    "Edizioni: «In corso» da sole il giorno d'inizio; online con fasi e «Chiudi l'edizione» dopo la scadenza; "
                    "«Da approvare» in Edizioni per il MOD.040.",
                    "Matrice qualifiche: «mancante» solo se richiesta; scheda qualifica: «Richiesta a, ma mancante».",
                    "Libretto con qualifiche correnti e processi MOD.128; «Spegni online» non tocca l'aula.",
                ]),
            ],
        },
        {
            "id": "corso-un-completamento",
            "titolo": "Un corso, un completamento; tipo, validità, qualifiche e date",
            "blocchi": [
                ("ul", [
                    "Ogni strada (aula, online, diretto, e-learning, link aperto, import) chiude il corso nello stesso modo: "
                    "scadenze, qualifica, assegnazioni ed edizioni online dello stesso corso chiuse.",
                    "Elenco Corsi: «Assegna tipo» e «Imposta validità» in blocco; filtro «Una tantum da rivedere».",
                    "Corsi senza tipo: efficacia dopo 3 mesi (modificabile in Tipi di corso).",
                    "Regola di superamento, una sola per tutto il portale (chiusura d'aula, completamento a mano, lezione "
                    "online, attestato, MOD.040): vale quella del corso se attiva, altrimenti quella del tipo di corso, "
                    "altrimenti la «Presenza minima generale» (90% di base, in Tipi di corso). La scheda corso › Regola "
                    "di superamento dice «Si applica: …» e da dove viene. Sotto soglia il completamento si blocca con "
                    "il motivo e si può forzare (resta nel registro attività); un corso senza giornate a registro "
                    "(es. ente esterno con attestato) non si blocca per la presenza.",
                    "Qualifiche → «Allinea dai corsi fatti»: qualifiche dei completamenti precedenti al collegamento.",
                    "Integrità dati → «Date da correggere»: completamenti nel futuro o alla fine di un'edizione lunga "
                    "(es. 31/12 della formazione NC annuale). Seleziona, «Prova a secco» (dice cosa farebbe, non cambia "
                    "niente), poi «Porta alla data reale (foto prima)» o «Annulla con motivo»; la foto si ripristina da "
                    "«Foto dei dati». Non tocca le righe con l'attestato già emesso, in un'edizione approvata o senza "
                    "presenze: la colonna «Data reale proposta» dice perché. Se la fine del corso è l'unica data nota (nessuna "
                    "presenza a registro, nemmeno in HR TOOLS): «Seleziona quelle senza data reale» e «Va bene così» tengono la "
                    "data e tolgono la riga dall'elenco. "
                    "Un completamento datato alla fine di un'edizione lunga già iniziata (es. 31/12 di un corso annuale) non è «nel futuro»: è «alla fine di un'edizione lunga» e, se ha l'attestato emesso, si tiene con «Va bene così». "
                    "La data reale è l'ultima presenza della persona nel registro; senza presenze, la fine dell'edizione "
                    "se è già passata e l'edizione dura al massimo 31 giorni. Un'edizione lunga (es. formazione NC "
                    "annuale 01/01-31/12) senza presenze resta «sconosciuta»: la data si decide a mano.",
                    "Un completamento non si salva mai con una data futura, da nessuna strada (aula, «Leggi un "
                    "attestato», preinserimento, import). «Chiudi l'edizione» e gli import usano l'ultima presenza della "
                    "persona, non la fine dell'edizione; se nel gestionale la fine è prima dell'inizio, il completamento "
                    "prende la data dell'edizione corretta.",
                    "Una qualifica non torna indietro: un completamento più vecchio di quella già registrata (import "
                    "storico, attestato dalla cartella, import ASR, sessione di qualifica con una data passata) non cambia la "
                    "data di conseguimento; la sessione dice quante persone avevano già un rinnovo più recente. Resta "
                    "libera solo la correzione a mano dalla scheda persona.",
                    "Integrità dati → «Dopo la cessazione» (dentro «Completamenti prima dell'assunzione»): corsi datati dopo la "
                    "fine del rapporto. Per i corsi fuori dal periodo di lavoro: «Seleziona quelli in edizioni interne», "
                    "«Prova a secco» (dice quanti verrebbero annullati, non scrive niente), «Annulla con motivo (foto prima)»: "
                    "l'iscrizione diventa «Ritirato», l'edizione resta chiusa, la foto si ripristina da «Foto dei dati». "
                    "Non si toccano gli attestati già emessi e le edizioni approvate.",
                    "Integrità dati: l'esito di «Prova a secco» e delle esecuzioni resta scritto nel riquadro «Esito della "
                    "prova a secco» / «Esito dell'operazione» dentro la sezione (l'avviso a comparsa sparisce in pochi "
                    "secondi); dopo una prova le righe tornano spuntate, pronte per l'esecuzione.",
                    "Integrità dati → «Corsi copiati da un'altra persona»: stessi corsi, stesse edizioni e stesse date di "
                    "un'altra persona, che li ha ricevuti in un'importazione successiva, con almeno 5 fuori dal periodo di "
                    "lavoro. La colonna «Cosa succede» dice l'esito: «Si annulla» se la persona giusta ha già il corso in "
                    "quell'edizione (iscrizione «Ritirato», presenze doppie tolte), «Passa a …» se in quell'edizione non c'è "
                    "(completamento, iscrizione e presenze passano a lei). Sono certe le righe fuori dal periodo di lavoro e "
                    "quelle per cui HR TOOLS non ha la persona nel corso (serve aver caricato l'export in «Confronto HR "
                    "TOOLS»); se HR TOOLS ce l'ha, la riga resta. Con attestato già emesso serve la spunta «Anche con "
                    "attestato già emesso». «Seleziona le certe», «Prova a secco», «Sistema con motivo (foto prima)»; la "
                    "foto si ripristina da «Foto dei dati».",
                    "Integrità dati → «Completamenti prima dell'assunzione» e «Dopo la cessazione»: le righe con l'etichetta "
                    "«HR TOOLS conferma» sono corsi veri (la persona è in quel corso nell'ultimo «Confronto HR TOOLS»), è la "
                    "data di ingresso nella scheda a essere incompleta. Non si annullano: correggi la data nella scheda oppure "
                    "«Seleziona i confermati da HR TOOLS» e «Va bene così». Per annullare: «Seleziona le interne che HR TOOLS "
                    "non ha». Senza un confronto caricato, carica prima l'export in «Confronto HR TOOLS» (senza «Applica»).",
                    "Integrità dati → «Completamenti prima dell'assunzione»: corsi datati prima dell'ingresso in azienda (la più "
                    "vecchia tra prima assunzione, assunzione corrente e primo contratto dello storico contratti). «Perché "
                    "succede» divide le persone per causa, una per persona: Persona o data sbagliata (meno di 15 anni alla data "
                    "del corso), Manca la prima assunzione (compilala nella scheda: le righe spariscono), Edizioni interne prima "
                    "dell'ingresso, Formazione fatta prima, altrove; ognuna con «Cosa fare» e filtro. Poi «Va bene così» o "
                    "«Annulla con motivo».",
                    "Integrità dati → «Qualifiche doppie»: stessa qualifica più volte con la stessa data = copie. La tabella "
                    "«cosa fa «Unisci», riga per riga» mostra per gruppo le righe di oggi, quale resta e perché, cosa riceve "
                    "e com'è dopo (stessa regola dell'esecuzione); «Un esempio» spiega il caso. Date diverse non si toccano.",
                    "Integrità dati → «Corsi doppi» apre la pagina Corsi doppi: per ogni corso ricreato col codice del "
                    "gestionale si decide riga per riga «Accorpa» (entra nel corso raggruppato, che lo archivia) o «Tieni "
                    "separato» (le copie tornano nel suo corso); i completamenti doppi si annullano con il motivo. «Accorpa» porta "
                    "le edizioni con lezioni, presenze, fogli firme e documenti, unisce le edizioni dello stesso giorno e sposta "
                    "i contenuti del corso (programma, quiz, regole, assegnazioni…); date a più di 180 giorni = rinnovi veri. Proposta "
                    "dai titoli con il motivo, scheda laterale con prima e dopo per le due scelte e «Effetti sugli iscritti, persona "
                    "per persona» (completamenti oggi → dopo e cosa cambia per la persona), «Prova le N decise», "
                    "«Esegui le N decisioni» con una foto per coppia: da «Foto dei dati» si ripristina qualsiasi coppia o giro "
                    "(con le foto successive che toccano le stesse righe). Le righe degli attestati da cartella "
                    "passano al corso giusto.",
                    "Copertura: definizione unica di obbligo e schede delle pagine di copertura; soglie 30/90 giorni.",
                ]),
            ],
        },
        {
            "id": "sessione-prepara",
            "titolo": "Nuova edizione passo passo: giornate, sala, iscritti, gruppi, pronta",
            "blocchi": [
                ("ul", [
                    "Nel form di creazione «↺ Come l'ultima edizione» riprende modalità, sede, sala e docente.",
                    "Dopo «Crea edizione» si apre «Prepara l'edizione» con i passi Dati · Giornate · Iscritti · Gruppi (se serve) · Pronta (ente esterno: Dati · Iscritti · Pronta).",
                    "Giornate: sala aziendale con i posti (si gestiscono in Reception → Configurazione → Sale) e «Prenota la sala» in Outlook giornata per giornata; avvisi se sala o docente sono già occupati; «Copia le giornate» dall'edizione precedente; «Programma per giornata».",
                    "Iscritti: avvisi di ferie/assenze e di altri corsi nelle stesse ore; avviso se gli iscritti superano i posti della sala.",
                    "Gruppi: quanti (2–8), proposta a rotazione / per reparto / per mansione, calendario «stesso giorno orari diversi», «giorni diversi stesso orario» o «libero»; persone spostate trascinandole nella lavagna o in blocco dalla tabella. L'edizione resta una: giornate per gruppo («Gruppo N»), ognuno atteso solo alle sue; registro, chiusura e MOD.040 unici; chi si iscrive dopo va nel Gruppo 1.",
                    "Giornate, dalla pagina dell'edizione o da «Prepara l'edizione»: «+ Aggiungi lezioni» → clic sui giorni del calendario (o «Ogni lun, mer…» dal/al → «Metti in elenco»), orario e argomento una volta sola, ritocchi riga per riga, poi «Aggiungi N lezioni». I giorni fuori dal periodo lo allargano; gli avvisi su festivi, sala e docente non bloccano. La stessa finestra è in «Nuovo corso» › Programmazione: lì le lezioni si salvano con «Crea corso».",
                    "Nella finestra delle lezioni: numerino arancio = iscritti assenti o a un altro corso in quelle ore; riga arancio = sala occupata (portale e Outlook); «Sala» e «Prenota in Outlook»; «☰» = argomenti del programma svolti in quella lezione.",
                    "«Modifica lezioni» nella pagina dell'edizione: orario, argomento o docente uguali per tutte dalla riga in alto, «Sposta tutte di N giorni», ✕ per lasciarne una com'è. Spostare una lezione prenotata in Outlook chiede conferma.",
                    "In «Prepara l'edizione» → Giornate: «Modifica» nella riga o, con le caselle, «Modifica N giornate» (non con presenze registrate); «Togli N giornate» per toglierne più insieme; confronto con le ore del corso. Tutto si salva senza ricaricare la pagina, anche ogni spunta di «Programma per giornata»; togliere, spostare o cambiare sala cancella la prenotazione Outlook, dopo conferma.",
                    "Iscritti: due elenchi, «Da iscrivere» (Da formare, Da rinnovare, Tutti) e «Iscritti». Clic per scegliere, Maiusc+clic per un intervallo, poi «Iscrivi N» o «Togli N»: si salva senza ricaricare la pagina e «Annulla» rimette com'era.",
                    "Pagina Iscritti dell'edizione: clic sulle righe per sceglierle, Maiusc+clic per un intervallo, poi «Imposta stato o esito…» o «Togli N», senza ricaricare. Prima di portare più persone a «Completato» si vede chi va a libretto e chi resta com'era, col motivo; «Completa comunque…» e «Iscrivi comunque…» forzano solo chi spunti, con traccia nel registro attività.",
                    "Pronta: cosa manca e, in aula, foglio firme, QR d'aula e locandina.",
                    "«Salta per ora» non perde niente; finché mancano giornate o iscritti l'edizione mostra «Riprendi la preparazione».",
                    "Le edizioni «Online: slide + test» usano il loro percorso: slide, test, invio.",
                ]),
            ],
        },
        {
            "id": "qualifiche-certificati",
            "titolo": "Qualifiche e certificati: rinnovo, scadenzario, sessioni",
            "blocchi": [
                ("ul", [
                    "«↻ Rinnova» (Scadenzario), «Rinnova» / «Registra la qualifica» (scheda della cella nella Matrice) e le voci non valide di «Per reparto» aprono il pannello a destra: Conseguita il, Scade il (calcolata dalla validità del catalogo, si può cambiare), Ente o docente, Numero, Livello, attestato (PDF o immagine) e Note. «Salva e resta qui» registra il rinnovo con lo storico della scheda persona e torna alla stessa pagina. Serve il permesso di modifica dell'anagrafica; senza, il link apre la scheda della persona.",
                    "Chi deve avere una qualifica: una sola regola per Matrice, Per reparto e scheda della qualifica: ruolo operativo, mansione del Mansionario, processo MOD.128 e mansione di rischio. La scheda della cella mostra «Richiesta da».",
                    "Qualifica scaduta di un ruolo lasciato: conta tra «scadute» e «in scadenza» (home, cruscotto HR e Qualifiche, scadenzario, export, report di conformità, scheda e libretto) solo se oggi la persona la deve avere: ruolo operativo in essere che la richiede, mansione del Mansionario, processo MOD.128 o mansione di rischio. Le altre restano nello storico in grigio, «Non richiesta oggi», senza «Rinnova»; lo scadenzario le mostra con il filtro «Non richieste oggi (cessati, senza regola, ruolo lasciato)», con il motivo sotto ogni riga. Perché un ruolo conti, collegalo alla qualifica dalla scheda della qualifica («Serve a») o dalla card del ruolo.",
                    "«Non più da rinnovare» (scheda della persona › Qualifiche, es. RLS non rinnovato): scrivi il motivo e conferma. La qualifica resta nello storico con date e documenti, ma non è più richiesta alla persona: esce da scadenzario, promemoria, conformità e abilitazioni, con l'etichetta «Non più da rinnovare dal …». Se un ruolo, una mansione o un processo la richiedono ancora compare un avviso: chiudi anche quello. «Riattiva» la rimette da seguire; un rinnovo registrato dopo la riattiva da solo.",
                    "Promemoria delle scadenze: chi gestisce la formazione riceve la mail il lunedì con l'elenco completo (corsi obbligatori e qualifiche da seguire) e gli altri giorni solo se una scadenza è a 90, 14, 7, 1 giorni o è appena passata; ogni riga ha il nome e il link «Apri nel portale». La persona riceve la notifica in campanella che apre «La mia scheda». Il capo trova «Scadenze del team» nel riepilogo del mattino (scadute o entro 30 giorni; le visite solo come «Visita medica») e una notifica che apre «Il mio team». Destinatari: Automazioni › Pianificati › Modifica.",
                    "«Sospendi / Revoca» (scheda della persona › Qualifiche, motivo obbligatorio). «Sospendi»: la qualifica non vale dal giorno «Dal» (vuoto = oggi) fino a «Fino al» compreso (vuoto = fino a «Riattiva»), poi torna valida da sola senza rifare il corso (es. limitazione medica, mancato esercizio). «Revoca»: non vale più da oggi, in modo definitivo; per riaverla registra un nuovo conseguimento. In entrambi i casi conformità, abilitazioni, Skill Matrix, MOD.128 e cruscotto HR la contano come non valida, con l'etichetta «Sospesa» o «Revocata»; se un ruolo o una mansione la richiedono compare un avviso, ma nulla viene bloccato in automatico. «Riattiva» toglie sospensione o revoca.",
                    "Scadenzario qualifiche e certificati: oltre alle qualifiche, le certificazioni individuali dei processi MOD.128 («Apri il processo →») e le rivalutazioni della Skill Matrix MOD.187 («Rivaluta →», apre la cella). Filtri «Tutto · Qualifica · Certificazione MOD.128 · Rivalutazione MOD.187»; filtrando per categoria o tipo restano solo le qualifiche. Il CSV ha la colonna Fonte.",
                    "Rinnovo di una qualifica che un corso rilascia (es. RLS, carrellisti): «Rinnova» / «Sessione di rinnovo» porta le persone scelte in un'edizione del corso (aggiornamento a chi ha già la qualifica, corso base agli altri), già pianificata o nuova; la qualifica si rinnova da sola alla chiusura dell'edizione, con presenze e attestato. La sessione di sole qualifiche resta per le qualifiche che nessun corso rilascia. Una sessione vecchia che è lo stesso evento di un'edizione mostra «Collega a questa edizione»: la lega e iscrive all'edizione chi manca (se l'edizione è chiusa lo segnala).",
                    "Sessione di rinnovo: nella pagina della sessione «Trascina qui gli attestati, anche tutti insieme» abbina ogni file alla persona dal cognome nel nome del file (a parità di cognome anche dal nome); quelli che non si abbinano si caricano con «Carica» sulla riga. Accanto al titolo: quante persone sono ancora senza attestato. Ogni attestato resta «da verificare» dall'HR come quelli della scheda persona.",
                ]),
            ],
        },
        {
            "id": "matrice-qualifiche",
            "titolo": "Matrice qualifiche (Salute e sicurezza)",
            "blocchi": [
                ("ul", [
                    "Salute e sicurezza → Matrice qualifiche (/anagrafica/sicurezza/matrice/): persone in forza raggruppate per reparto × qualifiche raggruppate per categoria. Colonne = qualifiche richieste da ruolo, mansione o processi MOD.128 più quelle possedute; il clic sul nome della colonna apre la qualifica.",
                    "Celle: ✓ verde valida, ⚠ gialla in scadenza (entro 90 giorni), ✗ rossa scaduta, ! bordata mancante (richiesta e non posseduta), bordo tratteggiato = posseduta ma non richiesta, · non richiesta.",
                    "In testa: conformità (qualifiche richieste valide su quelle richieste), «persone da sistemare» (almeno una scaduta o mancante) e «con scadenze vicine»: un clic mostra solo quelle persone. Sotto: reparti, categorie, «Cerca persona o qualifica», legenda.",
                    "Clic su una cella: scheda a destra con stato, scadenza e chi la richiede; «Rinnova» o «Registra la qualifica» aprono la scheda della persona con il rinnovo già compilato.",
                    "«⛶ Tutta pagina» (tasto F, Esc per uscire) e «🖨 Stampa A3» (un foglio A3 orizzontale, come a schermo) come nella Skill Matrix; «⬇ CSV» la matrice come a schermo, «Esporta» Excel/PDF una riga per persona.",
                ]),
            ],
        },
        {
            "id": "skill-matrix",
            "titolo": "Skill Matrix: gestione dalla matrice e PDF MOD.187",
            "blocchi": [
                ("ul", [
                    "Qualifiche → Skill Matrix → «Skill Matrix MOD.187» (/anagrafica/skill-matrix/): colonne = mansioni (le macchine e i processi), raggruppate per reparto con il capo reparto (CAR) sopra; persone raggruppate per reparto, il CAR per primo con il segno «CAR», l'orario (N, T1, T2) accanto al nome.",
                    "Con un reparto scelto si vedono tutte le sue mansioni, anche senza persone. Su «Tutti i reparti» quelle senza nessuno in lista (macchine escluse) non sono mostrate: «N senza persone non mostrate» ne apre l'elenco. Filtri: reparto, «Cerca persona o mansione», «Solo da rivalutare», «Solo sospese», «Solo macchine», «Disponibili il» (assenze del giorno). Le tessere «Macchine scoperte», «Rischio uomo-solo» e «Da rivalutare» aprono la matrice filtrata.",
                    "Skill Matrix di una sola macchina o processo: clic sul nome della colonna (oppure, dalla scheda della macchina in Asset, riquadro «Operatori abilitati», «Apri la Skill Matrix della macchina →»). Restano solo quella colonna e le persone in lista, con accanto al livello «Stato» (Operativo, In addestramento, Sospesa, Da sospendere con il requisito che manca), «Richiesto» e «Prossima rivalutazione»; in testa in lista, operativi, livelli, «scoperta» o «rischio uomo-solo» e i link alla scheda della mansione e della macchina. «mostra tutta la matrice» torna alla vista intera; Esporta esce con la sola colonna. Una macchina senza mansione attiva abbinata lo dice in cima, con il link «Abbina le macchine». Il riquadro «Operatori abilitati» della macchina conta come la matrice: anche chi è in lista sulla sola mansione della macchina, senza i cessati.",
                    "Clic su una cella: scheda a destra con livello, livello richiesto, stato, prossima rivalutazione e storico. Con il permesso «Skill Matrix - Gestisci»: «Cambia livello» (motivo obbligatorio), «Sospendi» / «Riattiva», «Togli dalla lista» (motivo obbligatorio), «Rivalutazione al», «Orario della persona». Dalla tastiera le frecce spostano fra le caselle e Invio apre la scheda. Su una cella vuota «Chiedi l'abilitazione» e, su chi è già in lista sotto O, «Chiedi il livello più alto»: aprono la richiesta RAM già compilata con persona e mansione, che segue il flusso di sempre (approvazione RDD, sessione formativa con valutazione P/A/C, livello registrato alla chiusura); dalla matrice non si abilita più direttamente. Se una richiesta è già aperta la scheda la mostra con il suo stato. Ogni modifica scrive uno scatto nello storico con il motivo. Se la mansione ha le competenze definite il livello si cambia solo da «Valuta» nel Mansionario.",
                    "Spunta più persone: «Prossima rivalutazione al … Sposta» per tutte le loro abilitazioni, oppure «Esporta solo loro» in Excel, PDF HUB o PDF MOD.187.",
                    "Requisiti formali (scheda della cella, «Requisiti formali»): corso qualificante della colonna (serve da L in su) e, per le competenze della mansione, corso, qualifica o patentino, qualifica MOD.128 (comprese le approvazioni CND), con stato «fino al», «scade il» (entro 90 giorni), «scaduto il» o «mancante» e il link alla pagina dove si rinnova. Una cella attiva da L in su con un requisito scaduto o mancante è rossa con «!» = «Da sospendere» (MT CN 06 §10.2-10.3; CND MT CN 65 §3.7): la tessera e il filtro «Da sospendere» le elencano, la sospensione la fa chi gestisce con «Sospendi» e il motivo. Pallino giallo = requisito in scadenza.",
                    "Emissioni MOD.187 (MT CN 06 §8.4-8.5): ogni reparto nell'intestazione mostra «verifica entro gg/mm» (o «verifica scaduta»: refresh semestrale del CAR, link a Scadenzario abilitazioni) e «emessa gg/mm/aa», «da emettere» (matrice cambiata dopo l'ultima emissione approvata, o mai emessa) o «in firma». «✍ Emetti MOD.187» (permesso «Skill Matrix - Gestisci»): scegli tutti i reparti o uno, data e motivo; la matrice si congela, firmi la Redazione con la tua immagine del Registro timbri e il codice dell'app o la password, poi RDD firma l'Approvazione dalla notifica (o respinge con il motivo). Vale come emissione solo dopo l'ultima firma. «Emissioni MOD.187» elenca reparti ed emissioni; ogni emissione mostra cosa cambia dalla precedente e il PDF con la firma di Approvazione nella casella «Firma CEO» e il codice di verifica. Il PDF «MOD.187» dell'Esporta resta una copia di lavoro e lo dice in fondo alla pagina.",
                    "Scadenzario generale (/scadenze, fonte «Qualifiche di processo»): «Verifica semestrale MOD.187» per reparto (prima rivalutazione del reparto), «Emissione MOD.187 da approvare» (reparto da emettere o emissione in firma), «Abilitazione da sospendere» (persona e colonna, alla data in cui il requisito è scaduto; il clic apre la cella). Le scadenze dei requisiti stessi (corsi, qualifiche, certificazioni e persone MOD.128) restano nelle loro voci.",
                    "Efficacia della formazione: accanto al corso compare «livello nella Skill Matrix →» quando la persona è in lista; se il corso è il corso qualificante o un requisito di una sua mansione apre quella cella, per confermare o aggiornare il livello (MT CN 06 §9.5).",
                    "«⬇ Esporta»: Excel (matrice con totali per livello), PDF · Report HUB (numeri chiave, celle a colori, operativi per colonna e per persona), PDF · MOD.187 (il modulo del sistema di gestione: CAR e reparto sopra le colonne, totali I/L/U/O, Ruolo · Orario · Nome Operatore, casella Firma CEO da firmare a mano), CSV. Tutti seguono i filtri a schermo. I due PDF sono un solo foglio A3 orizzontale: con poche colonne o righe si allargano, con tante il disegno si rimpicciolisce fino a starci.",
                    "«⛶ Tutta pagina» (o il tasto F): la matrice copre il portale e il browser va a schermo intero; di nuovo, o Esc, per tornare. La scelta resta per le volte successive. «🖨 Stampa A3» (anche Ctrl+P): un foglio A3 orizzontale con la matrice come a schermo, filtri e ricerca compresi, intestazione con i filtri e la data, legenda in fondo; le colonne si allargano fino al bordo del foglio.",
                ]),
            ],
        },
        {
            "id": "sessioni-aula",
            "titolo": "Edizioni in aula: presenze, QR d'aula, chiusura, efficacia",
            "blocchi": [
                ("ul", [
                    "L'edizione è divisa in Prima · Durante · Dopo, con le azioni di ogni fase in cima alla pagina.",
                    "«Tutti presenti» e poi Presente / Ritardo-uscita / Assente su ogni riga: si salva subito, senza ricaricare. "
                    "✎ per ore, firme e note.",
                    "Più persone insieme: clic, Maiusc+clic o «Seleziona i visibili», poi lo stato in basso (per i ritardi gli "
                    "stessi orari). Se ci sono presenze già firmate chiede conferma con il numero; «Annulla» torna a prima "
                    "dell'ultima azione.",
                    "QR d'aula: firma d'ingresso e uscita dal telefono con matricola e cognome, da 30' prima a 30' dopo la lezione.",
                    "«Apri il test ora»: test finale dal telefono con lo stesso QR (domande dell'edizione o del corso).",
                    "«Chiudi l'edizione»: esiti proposti da presenze e test, test su carta in percentuale, completamenti e attestati.",
                    "Elenco Edizioni → «Da chiudere»: edizioni finite ancora aperte, chiusura o annullamento in blocco.",
                    "«Le mie attività»: «Edizioni da chiudere» per chi gestisce la formazione; verifica NC a 6 mesi per chi approva il MOD.040, con l'esito scelto a mano.",
                    "Edizione continua (oltre 60 giorni, es. annuale): «Registra chi ha finito» con la data di ognuno, l'edizione resta aperta. Presso ente esterno senza giornate: «Carica attestato» riga per riga in «Chiudi l'edizione».",
                    "«Chiudi l'edizione» → «Giornate senza presenze»: tutti gli attesi già spuntati, togli solo chi mancava e «Registra le presenze» (Presente / Assente ingiustificato, esiti ricalcolati).",
                    "Efficacia: dopo i mesi del tipo di corso (predefinito 3) il capo valuta in Formazione → Efficacia o da «Le mie attività».",
                    "Nessuna email ai partecipanti.",
                ]),
            ],
        },
        {
            "id": "elearning-materiali-video",
            "titolo": "Corsi online: moduli, video grandi, materiale da consultare",
            "blocchi": [
                ("ul", [
                    "Moduli «Nel percorso» (vanno seguiti per il quiz) o solo da consultare.",
                    "«Aggiungi un video» carica a pezzi da 8 MB con barra di avanzamento; con ffmpeg sul server il video viene "
                    "compresso in background.",
                    "«Da guardare fino in fondo»: serve almeno il 90% del video, contano i secondi guardati davvero.",
                    "«Consulta il materiale»: indice di presentazioni e video da leggere liberamente, con login o dal link aperto.",
                    "Locandina con QR (A4, da stampare): dal link pubblico del corso o dell'edizione, dalla lezione online o "
                    "dalle fasi dell'edizione in aula; QR del link aperto, della firma in aula o della lezione nel portale.",
                    "Video o slide a scelta: riquadro «Moduli», un modulo «Solo percorso video» e uno «Solo percorso slide»; "
                    "all'inizio il discente sceglie «Guarda il video» o «Segui le slide», stesso quiz.",
                    "Lezione online di edizione: «Usa il materiale del corso» usa slide, video e domande del corso senza copie.",
                    "Link aperto: la partecipazione si vede nella scheda «Link aperto» (avanzamento, minuti, abbinamento); "
                    "codice per riprendere da un altro telefono; QR per reparto; «Chiedi il PIN a chi ce l'ha».",
                ]),
            ],
        },
        {
            "id": "qualifiche-verifica",
            "titolo": "Verificare più qualifiche insieme",
            "blocchi": [
                ("p", "Qualifiche → «Qualifiche da verificare» (HR e amministratori): tutte le qualifiche correnti non ancora "
                      "verificate, con la prova accanto. Ci porta anche la tessera «Da verificare (HR)» del cruscotto."),
                ("ul", [
                    "«Con documento»: si apre il documento della qualifica o l'attestato archiviato del corso che l'ha rilasciata.",
                    "«Solo corso registrato»: il completamento c'è, il file no; il collegamento apre il libretto formativo.",
                    "«Senza prova»: né corso né file.",
                    "Spunta le righe e premi «Segna verificate». Se tra le scelte qualcuna non ha un documento, conferma "
                    "di averla controllata altrove: resta scritto nel registro attività.",
                    "Per tornare indietro: scheda della persona, «Rimuovi verifica HR».",
                ]),
            ],
        },
        {
            "id": "corsi-senza-accesso",
            "titolo": "Corsi per chi non entra nel portale",
            "blocchi": [
                ("p", "Formazione → Corsi → «Corsi per chi non entra» (serve il permesso di modifica della formazione): chi non è "
                      "mai entrato nel portale e i corsi online che deve ancora fare."),
                ("passi", [
                    "«Attiva il link» per i corsi con «Da attivare» o «Scaduto».",
                    "«Fogli con QR»: un foglio A4 per reparto, senza nomi, da appendere.",
                    "«Fogli con elenco per il capo»: in più le persone da avvisare, da consegnare al capo.",
                ]),
                ("p", "«Assegnazioni ferme»: corsi assegnati con l'online spento. Nessuno può farli e non partono promemoria; "
                      "l'online si riaccende dalla scheda del corso."),
            ],
        },
        {
            "id": "corso-link-aperto",
            "titolo": "Corso online per chi non ha un utente (link aperto)",
            "blocchi": [
                ("p", "Gestione e-learning → pagina del corso → riquadro «Link aperto» (serve il permesso di modifica della formazione): "
                      "«Attiva il link aperto» crea un indirizzo e un QR da stampare o mandare all'officina. Il link si apre anche da "
                      "internet senza login, solo con il corso pubblicato. Prima la persona si registra con «Nome», «Cognome» e "
                      "«Matricola» (il tempo parte da lì), poi slide e video in ordine e il quiz; «consulta il materiale» apre "
                      "liberamente presentazioni e video, senza sbloccare il quiz. Il link è in evidenza nella scheda del corso e "
                      "nelle sue edizioni."),
                ("p", "Se matricola e cognome indicano lo stesso dipendente attivo (maiuscole, spazi, «CNO» e zeri iniziali della "
                      "matricola non contano: «CNO 2051» = «2051») il quiz si abbina da solo; con la matricola di un'altra persona resta «Da abbinare» con il motivo. "
                      "Senza matricola riconosciuta vale nome e cognome solo per chi non ha matricole registrate. Il quiz si "
                      "abbina da solo e, se superato, il corso va sulla scheda come un e-learning con login. Altrimenti la riga resta "
                      "«Da abbinare»: «Abbina» sceglie la persona; «Correggi» sposta un abbinamento sbagliato (il completamento "
                      "precedente viene annullato con motivo); «Scarta» butta una risposta non valida."),
                ("p", "Dopo la registrazione il codice per riprendere compare in grande e, se la persona ha un'email, arriva anche "
                      "per email. Dallo stesso telefono il corso riprende da solo per 30 giorni dalla prima slide non vista; chi si "
                      "registra di nuovo con la stessa matricola riprende invece di ricominciare; da un altro telefono codice e cognome."),
                ("p", "Un corso, un completamento: chi lo completa dal link aperto o dal portale risulta completato anche nella "
                      "edizione online dello stesso corso a cui è iscritto; in «I miei corsi online» il corso compare una volta sola."),
                ("p", "«Nuovo link» cambia l'indirizzo (quello vecchio e il QR stampato smettono di funzionare), «Spegni» lo chiude, "
                      "«Valido fino al» gli dà una scadenza."),
            ],
        },
        {
            "id": "cercare",
            "titolo": "Trovare un dipendente",
            "blocchi": [
                ("passi", [
                    "Apri Anagrafica → «Persone».",
                    "Scrivi cognome o nome nella ricerca: l'elenco si filtra mentre scrivi.",
                    "Clicca la riga per aprire la scheda.",
                ]),
                ("p", "I nomi sono scritti COGNOME NOME in maiuscolo. Sotto il nome vedi i ruoli che la persona ricopre."),
                ("p", "Ricerca: la casella della dashboard di Anagrafica cerca in tutto il modulo (persone, posizioni e "
                      "candidati, corsi, tipi di qualifica, mansioni di rischio, tipi di visita, modelli di report). Ogni "
                      "sezione ha la sua casella, che cerca solo lì: in Qualifiche e Visite, scrivendo un nome, vedi le "
                      "qualifiche o le scadenze delle visite di quella persona (mai l'esito). Mentre scrivi compare una "
                      "tendina; Invio apre tutti i risultati, dove puoi cambiare dove cercare. Vedi solo i risultati delle "
                      "sezioni che puoi aprire. Servono almeno due caratteri."),
            ],
        },
        {
            "id": "pagine-sezione",
            "titolo": "Le pagine d'ingresso delle sezioni",
            "blocchi": [
                ("p", "Ogni sezione si apre con lo stesso schema: in alto i numeri di oggi (quelli cliccabili aprono "
                      "l'elenco già filtrato), poi una scheda per ogni «oggetto» della sezione con una barra colorata, "
                      "in basso l'elenco di lavoro e a destra le altre pagine della sezione. La testata scura è bassa: "
                      "titolo, una frase e le azioni; i numeri stanno una volta sola, nella riga sotto la ricerca. Quando "
                      "un riquadro non ha dati lo dice in una riga. Nella Dashboard, se formazione, visite, qualifiche, "
                      "cambi mansione e movimenti di personale non hanno niente da segnalare, i cinque riquadri «In "
                      "evidenza» diventano una riga sola «Niente da sistemare»."),
                ("def", [
                    ("Persone", "prima l'elenco dei dipendenti, subito sotto i numeri; poi una scheda per reparto con l'organico per tipo di contratto (il clic filtra l'elenco)."),
                    ("Ingressi (Cruscotto recruiting)", "una scheda per posizione aperta con i candidati per fase dell'iter; sotto, gli onboarding aperti."),
                    ("Formazione", "una scheda per corso obbligatorio con la copertura e la prossima edizione."),
                    ("Qualifiche", "si filtra anche per centro di costo, come Formazione e Visite; una scheda per tipo di qualifica: valide, entro 60 e 30 giorni, scadute; il clic apre lo scadenzario del tipo."),
                    ("Salute e sicurezza", "una scheda per mansione di rischio; con il permesso HR la barra dice quante persone sono in regola con tutti gli obblighi."),
                    ("Visite mediche", "una scheda per tipo di visita: in regola, entro 60 giorni, scadute, senza visita. Mai esiti o giudizi."),
                    ("Cedolini", "solo i cedolini: ultima mensilità, mensilità in archivio, dipendenti, righe e le righe dell'ultimo import (arancione se ne ha scartate; il clic porta alla sezione «Importazione»), poi la vista globale: ogni cella cambiata rispetto al mese precedente dello stesso dipendente è colorata (verde aumentata, rossa diminuita, blu voce nuova, grigia voce sparita; passando sopra si vede il valore di prima) e accanto al periodo c'è il numero di voci cambiate. Contratti e scadenze stanno nello Scadenzario, i saldi in «Ferie e permessi»."),
                    ("Anzianità di servizio", "una riga per dipendente CN in forza con la prima assunzione in Novicrom e l'anno dei premi: 15° anno (€ 150), 20° anno (€ 200) e 25° anno a Natale, per tutti (operai e impiegati). La prima assunzione è il primo contratto dello storico che conta per l'anzianità; la «data prima assunzione» della scheda vale solo se è più vecchia dello storico. Quali contratti contano lo decide «⚙ Regole contratti» (in alto): un elenco dei tipi presenti nello storico (determinato, indeterminato, apprendistato, somministrazione, tirocinio, stage, collaborazione, formazione…) con il numero di contratti e la spunta «Conta»; il tipo viene dalla tipologia del contratto o, se è vuota, dalla qualifica (tirocinante, collaboratore, apprendista). All'inizio non contano somministrazione, tirocinio, stage, collaborazione e formazione; salvando, la pagina si ricalcola per tutti. Per una sola persona, la matita ✎ accanto alla data apre «Correggi anzianità»: i suoi contratti (con «conta» o «non conta»), «Parti da qui» per partire da uno di essi oppure una data scritta a mano, e una nota obbligatoria; la riga mostra «manuale» (passa sopra per nota e data calcolata) e «Togli la correzione» riporta la data calcolata. Regole e correzioni finiscono nel registro attività. Il punto esclamativo accanto alla data dice che è diversa da quella della scheda o che prima c'erano contratti esclusi (passa sopra per vederli). Colonna «Dipendente» nel formato COGNOME NOME. Filtri: anno (i traguardi di quell'anno sono in blu, quelli già passati in grigio), «Anniversario» (chi compie 5, 10, 15… anni di servizio nell'anno scelto), «Traguardo nel <anno>» (solo chi raggiunge il 15°, il 20°, il 25° anno o un traguardo con premio nell'anno scelto), qualifica, sesso, ricerca, «Solo con traguardo nell'anno», «Mostra cessati» (barrati). I numeri in alto contano solo chi è in forza (traguardi dell'anno e totale dei premi in euro) e sono tutti cliccabili: ognuno apre l'elenco con il filtro corrispondente, tenendo gli altri filtri attivi e togliendo «Mostra cessati», così l'elenco ha lo stesso numero della tessera. Esclusi i collaboratori esterni e chi oggi è in somministrazione (lo dice il contratto in vigore nello storico contratti). «Esporta» scarica Excel o PDF con gli stessi filtri; «Report PDF» apre il report impaginato (riquadri di sintesi dell'anno, premi dell'anno per traguardo con i totali in euro, traguardi e premi dei prossimi sei anni, elenco completo con i traguardi dell'anno evidenziati, criteri di calcolo), anche lui con i filtri attivi."),
                    ("Report", "una scheda per modello con le generazioni degli ultimi 30 giorni e i pulsanti Genera, Modifica, Duplica."),
                ]),
                ("p", "Sopra le schede, i pulsanti filtrano (per categoria, livello di rischio, norma…) e cambiano l'ordine. "
                      "Le schede contano solo i dati che il tuo profilo può vedere."),
            ],
        },
        {
            "id": "dettaglio",
            "titolo": "Le guide di dettaglio",
            "blocchi": [
                ("p", "Per nuovo dipendente, account, uscita dall'azienda e formazione ci sono guide passo passo dedicate: "
                      "i collegamenti sono in cima a questa pagina."),
            ],
        },
    ],
    "admin": [
        {
            "id": "titoli-studio",
            "titolo": "Titoli di studio: elenco unico e abbinamento dei testi di prima (amministrazione)",
            "blocchi": [
                ("p", "Impostazioni dell'anagrafica › «Titoli di studio» (solo amministratori). Aprire la pagina non "
                      "cambia niente: è la prova a secco."),
                ("ul", [
                    "Riquadri: «Da collegare, certi» (livello e indirizzo uguali a una voce dell'elenco, a parte "
                    "maiuscole, accenti, punteggiatura o un sinonimo della voce), «Da sistemare a mano», «Già "
                    "dall'elenco», «Senza titolo», «Voci in elenco». «Excel della prova» scarica i tre fogli.",
                    "«Collega i N certi»: collega solo i certi, dopo aver salvato una foto. «Foto» › «Ripristina» "
                    "rimette voce, livello e indirizzo com'erano.",
                    "«Da sistemare a mano»: una riga per persona con il testo di oggi, il perché (manca il livello, "
                    "indirizzo scritto in un altro modo, indirizzo non in elenco) e un menu con la «Proposta» e tutte "
                    "le voci. La proposta non si applica da sola: «Salva le scelte» salva solo le righe con una voce "
                    "scelta (anche qui con la foto).",
                    "Elenco: «+ Aggiungi voce» (livello + indirizzo; un doppione non si crea), «Modifica» (indirizzo, "
                    "sinonimi, attiva/disattivata: chi ha la voce prende il nuovo nome), «Unisci a…» (le persone "
                    "passano alla voce che resta, il doppione si disattiva e diventa un sinonimo).",
                    "Un salvataggio della scheda o un import con livello e indirizzo uguali a una voce la collega da "
                    "solo; tutto il resto resta in «Da sistemare a mano».",
                ]),
            ],
        },
        {
            "id": "formazione-del-giorno",
            "titolo": "Formazione del giorno: chi ha fatto un corso ieri (amministrazione)",
            "blocchi": [
                ("p", "Formazione › «Formazione del giorno» mostra chi ha partecipato a un corso dall'ultimo giorno "
                      "lavorativo a ieri (il lunedì anche sabato e domenica; festivi e chiusure dal calendario di "
                      "Assenze). Periodi pronti, filtri per date (massimo 62 giorni), esito, persona, reparto, corso e «Come»; "
                      "«Esporta» in Excel o PDF con punteggio e tentativi."),
                ("ul", [
                    "Il corso è uno solo: una riga per persona, corso e giorno, dal portale (con utente), dal link "
                    "pubblico (senza utente) o dalla lezione online; «Come» elenca le strade usate. L'aula solo per i "
                    "corsi con «Presenze in aula nel riepilogo per l'amministrazione» (scheda del corso, sezione obbligo).",
                    "Esito: Superato col punteggio, Completato (senza test quel giorno), Non superato, Presente in "
                    "aula, Presenza parziale, Iniziato. Ogni giorno è diviso in superati, non superati, iniziati; chi "
                    "riapre un corso già completato non compare. Chi dal link pubblico non è riconosciuto ha il "
                    "pulsante «Abbina».",
                    "«Da richiamare»: test non superato nei 7 giorni prima del periodo e non ancora ripassato, con tentativi "
                    "e miglior punteggio; in pagina e nella mail.",
                    "Orario e minuti solo se registrati per quel giorno: sempre per il corso online; per link aperto e "
                    "lezione online solo se la persona ha iniziato e finito nello stesso giorno; per l'aula dal registro.",
                    "Mail alle 8:00 dei giorni lavorativi divisa per esito, con «Da richiamare» e l'Excel allegato; "
                    "l'oggetto dice quanti hanno superato. Parte anche senza partecipazioni («Nessuna formazione»). Destinatari: flusso «Formazione del giorno» in Automazioni › Task pianificati; con "
                    "l'elenco vuoto la mail non parte.",
                    "Riquadro «Formazione del giorno» in home (nascondibile da «Personalizza») e nella scheda dashboard, "
                    "aggiornato ogni 10 minuti.",
                    "Permesso «Formazione - Formazione del giorno» nel pannello Accessi: si assegna all'amministrazione "
                    "senza aprire il resto della formazione. Chi vedeva la Dashboard formazione lo ha già.",
                ]),
            ],
        },
        {
            "id": "lezione-online-sessione",
            "titolo": "Lezione online di un'edizione (slide + test), senza corso nuovo",
            "blocchi": [
                ("p", "Un'edizione di un corso che esiste già può avere una lezione online: slide e test valgono solo "
                      "per quell'edizione e gli iscritti la seguono quando possono. Si crea l'edizione con modalità "
                      "«Online: slide + test» (il portale apre subito la preparazione), oppure dalla pagina di "
                      "qualsiasi edizione con il pulsante «Lezione online»."),
                ("def", [
                    ("1 · Slide", "carica un PowerPoint o un PDF (ogni pagina diventa una slide) o «Copia le slide del "
                                  "corso»; riordina con le frecce. Nessun tempo minimo sulla slide."),
                    ("2 · Test finale", "scrivi le domande con le risposte e spunta «Giusta»; più giuste = vanno scelte "
                                        "tutte. «Aggiungi più domande insieme»: dal corso, incollate da Word (riga vuota "
                                        "tra le domande, * davanti alla giusta) o da Excel. Soglia proposta: il punteggio "
                                        "minimo del corso (70% se non c'è); tentativi: 2 (0 = senza limite)."),
                    ("3 · Iscritti e scadenza", "date di apertura e scadenza (proposte: inizio e fine dell'edizione), "
                                                "notifica di promemoria facoltativa (0 giorni = spenta, è il valore proposto). "
                                                "«Pubblica e avvisa nel portale» manda solo la notifica nel portale: "
                                                "nessuna email, la mail ai partecipanti la mandate voi copiando il link; "
                                                "ripubblicando, la notifica va solo a chi non l'ha ancora ricevuta."),
                ]),
                ("p", "Nella pagina dell'edizione il riquadro «Lezione online» mostra: chi ha finito, chi ha iniziato, "
                      "punteggio medio, superati al primo tentativo, tempo medio sulle slide contro il minimo previsto, "
                      "quanti sono da registrare a libretto e quanti hanno finito i tentativi; per ogni persona slide "
                      "viste, minuti, tentativi e miglior punteggio, ultimo accesso («fermo da N giorni» dopo 3 giorni), "
                      "link e solleciti. «Domande sbagliate più spesso» indica cosa spiegare meglio."),
                ("ul", [
                    "Iscritti: «+ Aggiungi iscritti» (pagina Iscritti, o dal passo 3) apre il pannello per iscrivere più "
                    "persone insieme: «Da formare», «In scadenza entro 90 gg», «Assegnati al corso», filtri per reparto, "
                    "area e mansione, «Seleziona tutti» i filtrati.",
                    "Il giorno dopo la scadenza chi non ha superato il test risulta da solo «Non fatto in tempo»: nessun "
                    "sollecito e nessuna riassegnazione automatica. Per il recupero crea un'altra edizione e iscrivi "
                    "quelle persone. Se invece sposti in avanti la scadenza, tornano «Iscritto».",
                    "Azioni sulla riga: «Risposte» (pannello con ogni tentativo), «Sollecita», «Manda link», "
                    "«Tentativo in più», «Registra», «Azzera» (riparte dalla prima slide; i tentativi restano a registro).",
                    "Chi supera il test va a libretto da solo. Azioni in blocco sopra la tabella: «Sollecita chi non ha finito» e «Registra completamenti» (per chi era bloccato); valgono "
                    "per i selezionati o, se non selezioni nessuno, per tutti quelli interessati.",
                    "Chi supera il test ha presenza 100%, ore del corso e verifica «Test scritto» col punteggio "
                    "sull'iscrizione. «Registra» porta il completamento a libretto con le regole del corso, come "
                    "dalla pagina Iscritti (scadenza, attestato, skill matrix).",
                    "«Prova come partecipante» apre la lezione in anteprima: si scorre liberamente e non si registra "
                    "nulla. «Avanzamento CSV» scarica la tabella con «Esito», «Completato con» (lezione online, corso "
                    "online, link aperto, registro), «Data completamento» e «Note». «Sospendi» la nasconde agli iscritti.",
                    "Chi ha completato dal corso online o dal link aperto risulta «Completata a libretto» con slide, minuti, "
                    "tentativi e punteggio di quel percorso; «con il link aperto» apre la sua risposta al quiz, «con il "
                    "corso online» il registro e-learning del corso, il nome la scheda della persona. «Senza dettaglio del "
                    "percorso» indica un completamento a libretto di cui il portale non ha slide e tempo (link aperto prima "
                    "del 26-11, import o registrazione a mano).",
                ]),
                ("nota", "Un'edizione approvata (MOD.040) non si modifica più: anche la lezione online resta com'è."),
            ],
        },
        {
            "id": "organizzazione",
            "titolo": "Reparti, aree aziendali e responsabili",
            "blocchi": [
                ("ul", [
                    "Ogni dipendente sta in un'area aziendale; ogni area sta in un reparto.",
                    "Il responsabile dell'area è chi approva ferie e permessi dei suoi dipendenti; se manca, li approva il caporeparto.",
                    "Lo stesso collegamento decide chi vede i dati del proprio team in Assenze, DPI, Ticket e negli altri moduli.",
                    "Il «Caporeparto» nella scheda del dipendente si aggiorna da solo quando si salva il reparto o l'area "
                    "o cambia chi ha la «Responsabilità» nel Mansionario: "
                    "il responsabile dell'area vince sul caporeparto, e il caporeparto non risulta mai capo di sé stesso.",
                    "Uno spostamento che cambia il ruolo (senza «Ruolo in parallelo») chiude il ruolo di prima il giorno "
                    "prima della decorrenza: resta nello storico dei ruoli come concluso, ma non dà più permessi né posto nel team.",
                    "Dopo uno spostamento, se la persona è ancora in lista su mansioni del Mansionario di un altro reparto o "
                    "previste per ruoli che non ricopre più, la card «Spostamenti organizzativi» le elenca in «Mansioni "
                    "lavorative da rivedere»: «Togli dalla lista» la toglie (lo storico resta). Finché resta in lista, "
                    "restano attive anche le mansioni di rischio che ne derivano.",
                ]),
                ("nota", "Prima di cambiare responsabile o area di un gruppo di persone, avvisa: le richieste già inviate restano al vecchio responsabile."),
            ],
        },
        {
            "id": "cataloghi",
            "titolo": "Cataloghi e impostazioni",
            "blocchi": [
                ("p", "Anagrafica → «Impostazioni» raccoglie in un'unica pagina: ruoli (catalogo unico, con «riporta a»), "
                      "mansioni di rischio, aree, reparti, tipi documento, campi di ingresso e uscita, permessi HR."),
                ("p", "La barra a sinistra raggruppa le sezioni: Organizzazione (mansioni, ruoli, reparti, aree aziendali), "
                      "Competenze e sicurezza (qualifiche, visite mediche, DPI), Contratti (livelli CCNL, tipologie), Documenti e "
                      "flussi (cartelle documenti, onboarding e offboarding), Accessi e menu (permessi, menu del modulo). "
                      "«Cerca una sezione» la trova per nome o argomento (es. «rspp», «retention»); Invio apre la prima. Le voci "
                      "di «Altre pagine» (E-learning, Viste elenco dipendenti, Amministrazione e import, Conservazione dei dati, "
                      "Richieste di rettifica) hanno la freccia ↗ e aprono un'altra pagina; le rettifiche aperte compaiono in rosso."),
                ("p", "Ogni sezione sta in un solo riquadro con l'elenco compatto, una riga per voce. In testata ci sono "
                      "«Filtra…» (negli elenchi lunghi) e il bottone verde «+ Nuova …» (es. «+ Nuova mansione», «+ Nuovo "
                      "pilastro»): apre il form subito sotto, che si richiude con lo stesso bottone; se la sezione è vuota il "
                      "form è già aperto. «Modifica» apre una finestra (Esc o «Annulla» la chiudono senza salvare). Qualifiche, "
                      "ruoli e cartelle documenti già in uso non si eliminano: si disattivano e lo storico resta."),
                ("p", "Le pagine dei cataloghi seguono lo stesso schema: in «Catalogo qualifiche» il bottone «+ Nuovo "
                      "tipo» in alto apre il form «Nuovo tipo di qualifica» in fondo alla pagina (chiuso finché non serve, "
                      "aperto se il catalogo è vuoto); in «Mansioni di rischio» lo stesso fa «+ Nuova mansione di rischio» "
                      "nella testata. In «Aree & Reparti» Modifica ed Elimina stanno sulla stessa riga; «Elimina» diventa "
                      "rosso solo al passaggio del mouse e chiede sempre conferma."),
                ("p", "In «Visite mediche» la barra «Seleziona tutti» mostra i campi della modifica in blocco solo dopo aver "
                      "spuntato almeno un tipo. In «Ruoli» il form «+ Nuovo ruolo» e gli «Ambiti dei ruoli» sono richiudibili, e "
                      "ogni ruolo aggiunge una qualifica da «+ Aggiungi qualifica». In «Permessi» ogni sezione riservata ha una "
                      "riga con il selettore Tutti / Solo amministratori / Ruoli scelti; gli «Utenti sempre abilitati» (col loro "
                      "numero) si aprono a parte."),
                ("p", "La scheda «Mansioni» mostra le mansioni di rischio (con «Catalogo completo →» per livello di rischio "
                      "e requisiti) e il numero di mansioni lavorative, con «Apri il Mansionario →»: le mansioni lavorative "
                      "(macchine e processi della skill matrix) si gestiscono lì."),
                ("p", "«Menu del modulo» (scheda Navigazione) mostra la barra di Anagrafica com'è: i «pilastri» sono i menu a "
                      "tendina (Persone, Competenze…), le «voci» i collegamenti, raggruppati in sottogruppi (le colonne della "
                      "tendina). Si trascinano pilastri e voci per cambiare l'ordine; un clic apre a destra la scheda con nome, "
                      "icona, pilastro, sottogruppo, pagina e l'anteprima della tendina, e «Salva» la rende vera. «Nel menu» / "
                      "«Tolta dal menu» nasconde una voce senza eliminarla; le voci di sistema (🔒) non si eliminano e non "
                      "cambiano pagina."),
                ("p", "In alto «Da sistemare» elenca cosa rende il menu confuso: pagine che non esistono più, due voci che "
                      "portano alla stessa pagina, sottogruppi con una voce sola o spezzati in due colonne, pilastri vuoti o "
                      "spenti. Un clic sul nome apre la scheda da correggere. Chi vede una voce lo decide la pagina: compare "
                      "solo a chi può aprirla."),
                ("p", "Un ruolo del catalogo può essere collegato a ruoli del portale (Amministrazione → «Ruoli e permessi», "
                      "matrice, «Dall'organigramma»): chi ricopre il ruolo riceve quei permessi da solo e li perde quando "
                      "lascia il ruolo. Assegnare o togliere un ruolo qui cambia quindi anche cosa la persona può fare nel portale."),
                ("p", "Fra gli ambiti dei ruoli c'è «Incarichi»: gestione del personale, gestione della formazione, auditor "
                      "interni, docenti. Sono ruoli che si aggiungono alla posizione della persona."),
                ("p", "Referti clinici: con i ruoli del portale attivi li apre solo chi ha l'azione «Referti clinici» delle "
                      "visite mediche (nei ruoli pronti, Gestione personale). Capi reparto e preposti vedono idoneità, "
                      "limitazioni e scadenze del loro team, non il referto."),
            ],
        },
        {
            "id": "storico-cataloghi",
            "titolo": "Storico modifiche di mansioni e ruoli",
            "blocchi": [
                ("p", "Chi gestisce i cataloghi vede chi ha creato, modificato o eliminato una mansione di rischio o un "
                      "ruolo, e quando. «🕘 Storico modifiche» in testata (Mansioni di rischio, Ruoli, e la scheda "
                      "«Mansioni» di Impostazioni) apre le ultime 200 modifiche dell'intero catalogo, comprese le voci "
                      "eliminate; il nome della voce apre il suo storico. «Storico» sulla singola mansione o «🕘 Storico» "
                      "sul singolo ruolo mostra le ultime 100 modifiche di quella voce."),
                ("p", "Ogni riga dice l'azione (Creazione, Modifica, Eliminazione), la data, chi l'ha fatta e i campi "
                      "toccati nella forma «campo: prima → dopo», con i nomi veri al posto dei codici (livello di "
                      "rischio, ambito, «riporta a»). Per la mansione ci sono anche le «Visite richieste» e i «DPI "
                      "richiesti» cambiati da «Requisiti · DPI · visite»; per il ruolo le qualifiche aggiunte o tolte "
                      "(«Ruolo qualifica aggiunta» / «Ruolo qualifica tolta»). Lo storico dei ruoli comprende anche gli "
                      "ambiti."),
                ("p", "Le modifiche dei singoli dipendenti (chi faceva quale mansione e ruolo, da quando) restano nella "
                      "scheda: Anagrafica → Spostamenti e «Storia in azienda». Le modifiche fatte da un "
                      "comando o da un task compaiono senza nome utente."),
            ],
        },
        {
            "id": "mod128-persone-macchine",
            "titolo": "MOD.128: persone qualificate e macchine qualificate",
            "blocchi": [
                ("p", "Ogni processo ha tre scadenze indipendenti: quella del processo (approvazione del cliente o "
                      "dell'ente, in testata), quella di ogni persona e quella di ogni macchina. I due riquadri in "
                      "testata contano chi oggi può lavorare il processo: «Persone qualificate» e «Macchine qualificate»."),
                ("p", "Tutto ciò che serve alla singola persona sta in un solo elenco, «Cosa serve a una persona»: "
                      "prima i ruoli del processo («＋ Ruoli», più nomi separati da ;), poi «+ Aggiungi requisito "
                      "persona»: corso, visita, qualifica del catalogo, DPI consegnato, test visivo, esame, ore di "
                      "esperienza, affiancamento, certificato. Ogni requisito vale per alcuni ruoli (vuoto = tutti), è "
                      "«Una tantum» o «Ricorrente» ogni N mesi («Scade a fine mese» come le qualifiche CND) ed è "
                      "bloccante o no. I ruoli della persona si spuntano in «Modifica» dell'abilitazione. Le righe "
                      "sono quante servono (più corsi, più qualifiche…) e le bloccanti valgono tutte insieme; per dire "
                      "«basta una fra queste» (es. Livello 2 UT oppure Livello 3 UT) scrivi lo stesso nome in "
                      "«Alternativa (basta una fra…)» su quelle righe: compare «oppure · UT» e vale la migliore della "
                      "persona. Le alternative non diventano obblighi in Formazione e Visite: chi manca si vede nel processo."),
                ("p", "Corsi, visite, qualifiche e DPI si leggono dal loro modulo (Formazione, Visite mediche, "
                      "Qualifiche della persona, DPI): non si registrano due volte. Per corsi, visite e qualifiche "
                      "senza frequenza la scadenza è la loro («Segue la sua scadenza»); con una frequenza vale la più "
                      "vicina fra le due, e la stessa data compare nello scadenzario della Formazione. Un corso, una "
                      "visita o un DPI bloccante diventa un obbligo vero in Formazione, Visite e semaforo idoneità, "
                      "solo per i ruoli indicati. Test visivi, esami, ore e affiancamenti si registrano dal pulsante "
                      "della riga («Registra test visivo»…), con il documento."),
                ("p", "«Requisiti del processo» contiene solo ciò che vale per tutto il processo, uguale per tutti: "
                      "contratto o accordo, audit, certificato del processo, riferimento normativo. Un requisito per "
                      "persona registrato lì prima (esame, test visivo, esperienza, corso, DPI) mostra «È per persona» e "
                      "il pulsante «Sposta», che lo porta in «Cosa serve a una persona» e apre il requisito per "
                      "completarlo (ruoli, corso…): lo stato uguale per tutti non si copia, ogni persona va verificata."),
                ("p", "I corsi e le visite che prima si sceglievano nel form del processo («Requisiti (corsi · DPI · "
                      "visite)») sono già diventati righe di «Cosa serve a una persona» per tutti i ruoli, con la nota "
                      "«Da «Requisiti del processo» (aggiornamento 0225)»: lo stato delle persone non cambia. Dal form "
                      "del corso, «Processi qualificati che lo richiedono» aggiunge o toglie la stessa riga; la scheda "
                      "del corso e quella della qualifica elencano i processi che le chiedono."),
                ("p", "In «Persone qualificate» la colonna «Qualifica» dice Qualificata, In scadenza, Incompleta o Non "
                      "qualificata; «Scade» è la prima scadenza fra i requisiti bloccanti e le certificazioni "
                      "individuali. Il pulsante della riga porta alla cosa da fare: «↻ Iscrivi», «+ Visita» o «Registra…»."),
                ("p", "«Cosa serve a una macchina»: manutenzioni, tarature e controlli collegati a un piano di "
                      "manutenzione dell'asset (lo stato si legge dalle sue scadenze) e le voci della verifica di "
                      "qualifica: misura con tolleranza ± % (es. giri mandrino 10%, avanzamento 15%), misura con valore "
                      "minimo (es. pressione 4,1 bar) o prova conforme / non conforme (es. blocco per mancanza "
                      "refrigerante). «Ripeti la qualifica macchine ogni (mesi)» nel form del processo è la frequenza "
                      "proposta alle macchine nuove."),
                ("p", "Ogni macchina ha la sua scheda (clic sullo stato): «Registra verifica» chiede nominale e "
                      "misurato per ogni voce e calcola lo scostamento. Conforme = «Qualificata» fino a data + "
                      "frequenza; una sola voce fuori criterio = «Sospesa», con il periodo delle parti lavorate da "
                      "riesaminare (dall'ultima verifica conforme) e il pulsante «+ Non conformità»."),
                ("p", "Una macchina qualificata passa da sola a «Da valutare» quando si chiude un intervento correttivo o da "
                      "ticket (non le tarature) o quando l'asset va «In riparazione»; dismessa diventa «Non più usata "
                      "nel processo». Qualità riceve una mail e decide nella scheda: «Non incide» (torna qualificata "
                      "con la scadenza di prima) o «Serve la riqualifica» (sospesa fino a una verifica conforme)."),
                ("p", "«Elenco qualificati» in testata stampa il personale per ruolo e le macchine con qualifica e "
                      "scadenza: sostituisce gli allegati compilati a mano nelle procedure."),
                ("p", "Inattività: nel form del processo «Riesame dopo mesi senza attività» (es. 6). Chi non ha "
                      "un'attività registrata negli ultimi N mesi (si parte dall'ultima attività, altrimenti dalla "
                      "data di ingresso) non è più qualificato: compare la voce «Attività sul processo» scaduta e "
                      "«Scade» mostra la data del prossimo riesame. Il pulsante «✓ Attività» sulla riga della persona "
                      "registra che oggi ha lavorato il processo (o il riesame fatto); vuoto = nessun controllo."),
                ("p", "Mansioni e livelli: sotto i ruoli, «Collega il ruolo … alla mansione» lega un ruolo del processo "
                      "a una mansione della skill matrix (il ruolo mostra «→ mansione»). Chi ha quel ruolo viene messo in "
                      "lista sulla mansione (livello «I» se non è ancora qualificato, livello operativo minimo se lo è); "
                      "se è qualificato e il livello è sotto la soglia operativa sale alla soglia, se perde la qualifica "
                      "scende sotto la soglia. Sulle mansioni con competenze nel Mansionario il livello resta quello "
                      "calcolato dalle valutazioni: lì si fa solo l'assegnazione. Succede da solo dopo ogni salvataggio "
                      "e la notte; «↻ Aggiorna mansioni e livelli» lo fa subito. Ogni cambio è nello storico delle "
                      "abilitazioni con la fonte «Ricalcolo automatico» e il nome del processo. Una competenza del "
                      "Mansionario che chiede un processo MOD.128 ora richiede la persona qualificata (colonna "
                      "«Qualifica»), non solo abilitata."),
                ("p", "Accanto a ogni corso di «Cosa serve a una persona» il pulsante «↻ Iscrivi tutti (N)» apre una "
                      "sola edizione del corso con dentro tutte le persone abilitate (attive) scadute, mancanti o in "
                      "scadenza: compare a chi può gestire la Formazione."),
                ("p", "«Matrice processi qualificati» (menu Qualifiche › Processi MOD.128, o dal cruscotto MOD.128) mostra "
                      "chi può lavorare quale processo: una riga per persona, una colonna per processo attivo, con ✓ "
                      "qualificata, ! in scadenza entro 30 giorni, ✗ non qualificata o incompleta, – abilitazione "
                      "sospesa e il mese di scadenza. Filtri per cliente/ente e «Solo chi ha qualcosa da sistemare»; "
                      "«↓ Excel (CSV)» scarica la stessa tabella. È lo stesso calcolo della colonna «Qualifica» del processo."),
            ],
        },
        {
            "id": "mod128-configurare",
            "titolo": "MOD.128: configurare un processo passo per passo",
            "blocchi": [
                ("passi", [
                    "Apri il processo (Anagrafica → MOD.128) e in «Modifica» controlla scadenza del processo e "
                    "«Ripeti la qualifica macchine ogni (mesi)» (es. 12).",
                    "In «Cosa serve a una persona» premi «＋ Ruoli» e scrivi i ruoli separati da ; (es. Operatore; "
                    "Ispettore; Responsabile). A ogni ruolo puoi collegare una competenza della skill matrix.",
                    "«+ Aggiungi requisito persona» per ogni cosa richiesta dalla procedura: tipo, ruoli a cui vale "
                    "(vuoto = tutti), «Una tantum» o «Ricorrente» con i mesi, bloccante sì/no. Per i corsi scegli il "
                    "corso del catalogo Formazione; per le visite il tipo di visita.",
                    "In «Persone qualificate» apri «Modifica» su ogni abilitazione e spunta i ruoli della persona: "
                    "Qualificato, Addetto, Controllore e Part 145 (le colonne del modulo cartaceo) sono nello stesso "
                    "elenco dei ruoli propri del processo e valgono allo stesso modo per i requisiti.",
                    "In «Cosa serve a una macchina» aggiungi i requisiti macchina (manutenzione, taratura, controllo) "
                    "collegandoli al piano di manutenzione dell'asset, e le voci della verifica: tolleranza ± %, "
                    "valore minimo o prova conforme / non conforme.",
                    "In «Macchine qualificate» collega le macchine con tag o numero interno, apri la scheda di ognuna e "
                    "premi «Registra verifica» con i valori misurati: conforme = Qualificata.",
                    "Controlla i due riquadri in testata e stampa «Elenco qualificati» per la procedura.",
                ]),
                ("p", "Permessi: consultare processo, scheda macchina, documenti ed elenco chiede «Processi qualificati "
                      "MOD.128 - Visualizza»; aggiungere ruoli, requisiti, evidenze, verifiche e cambiare stato chiede "
                      "«Processi qualificati MOD.128 - Gestisci». Dopo l'aggiornamento del portale serve «Sincronizza permessi»."),
                ("p", "Mail: «[MOD.128] Persone e macchine qualificate da sistemare» ogni lunedì alle 07:40 "
                      "(Automazioni › Pianificati, «mpq_qualifiche_scadenze»; dopo l'aggiornamento va installata con "
                      "setup_q_schedules) e l'avviso «Macchine qualificate MOD.128 da valutare o sospese» quando un intervento o un cambio di "
                      "stato dell'asset la rimette in discussione (Automazioni › Notifiche). Destinatari: quelli MOD.128 "
                      "dei timbri sospesi, modificabili da «Modifica» del flusso."),
            ],
        },
        {
            "id": "mod128-utensili-technical-plan",
            "titolo": "MOD.128: utensili critici, Technical Plan e MOD.176",
            "blocchi": [
                ("p", "Dal processo, «Utensili e Technical Plan» apre una pagina con tre parti (MT CN 69 §8). Il «Documento firmato» "
                      "dell'approvazione può essere PDF, JPG, PNG o Word."),
                ("passi", [
                    "«+ Nuovo utensile critico»: codice costruttore o interno, descrizione, commerciale o speciale, "
                    "materiale, diametro, taglienti, fornitore certificato. «Riaffilabile» solo se il disegno indica "
                    "quante riaffilature ammette (e l'ente che le fa); altrimenti è monouso.",
                    "«+ Nuovo Technical Plan»: P/N e tipologia di foro. Nasce la rev. 1 «in attesa di approvazione»: "
                    "con «+ Aggiungi passo» si inseriscono foratura, arrotondatura, svasatura, lamatura o banco con "
                    "utensile, velocità, avanzamento, refrigerante, pressione minima e TCP (fori, pezzi o minuti).",
                    "«Registra approvazione» con il nome del Certify Agent del cliente, la data e il documento firmato: "
                    "la revisione diventa quella valida. Per cambiare il processo «Nuova revisione» (scrivi cosa cambia): "
                    "parte dai passi di quella valida, che resta in uso finché la nuova non è approvata e poi diventa «Superata».",
                    "Sulla revisione valida, accanto a ogni passo, scrivi la marcatura dell'utensile o del kit e premi "
                    "«Apri MOD.176». Nel registro si segnano data, P/N, OP, seriale e quantità: la barra mostra l'uso "
                    "sul TCP. Al TCP il registro passa a «TCP raggiunto», non accetta altre righe e si chiude con "
                    "«Chiudi e consegna a IN1»; se una riga supera il TCP compare l'avviso da segnalare a Qualità.",
                ]),
                ("p", "Consultare chiede il permesso visualizza MOD.128, modificare il permesso gestisci MOD.128."),
            ],
        },
        {
            "id": "sezione-dedicata",
            "titolo": "Sezione dedicata di un processo (es. P11TF12)",
            "blocchi": [
                ("p", "Un processo qualificato può avere una pagina sua con la voce di menu. Nella modifica del "
                      "processo, riquadro «Sezione dedicata», spunta «Crea sezione dedicata» e scrivi la sigla (es. "
                      "P11TF12: è il nome della voce di menu), il titolo della pagina (es. «Foratura su particolari "
                      "critici») e dove compare: Qualifiche e Asset, solo Qualifiche o solo Asset. Al salvataggio "
                      "nascono le voci in Qualifiche › Processi MOD.128 (accanto a «Processi qualificati») e/o nel menu "
                      "Asset (accanto a «PART 145»). Togliendo la spunta le voci spariscono, i dati restano. "
                      "Cambiando il titolo cambia anche la voce in Qualifiche, salvo che sia stata rinominata a mano "
                      "dal menu. Nel registro dei processi del cruscotto MOD.128 la sigla accanto al nome apre la "
                      "sezione; se il processo non ha riferimenti, la sua pagina lo segnala."),
                ("def", [
                    ("Stessa sigla", "più processi con la stessa sigla (es. uno per cliente) finiscono nella stessa "
                                     "pagina; il titolo è quello del primo processo che lo ha."),
                    ("Riquadri", "Da sistemare, Scadenze 90 giorni, Persone abilitate e, se il processo li usa, "
                                 "Macchine, Utensili critici e Technical Plan. Rosso o arancio = qualcosa ferma il "
                                 "processo, giallo o ambra = da guardare, verde = in regola. Un clic porta alla sezione."),
                    ("Cerca", "la barra sotto i riquadri filtra tutte le parti insieme (persona, macchina, utensile, P/N, documento); la ricerca in alto (Ctrl+K) trova la sezione scrivendo la sigla o il titolo."),
                    ("Scadenze", "in rosso le righe già scadute, in giallo quelle entro 30 giorni; il riquadro "
                                 "«Scadenze 90 giorni» le conta. La mail settimanale MOD.128 alla Qualità porta "
                                 "anche alla sezione del processo."),
                    ("Solo le parti usate", "Utensili critici, Technical Plan e Utensili in uso (MOD.176) compaiono "
                                            "solo se ce ne sono; le macchine se ce ne sono o se il processo ha "
                                            "«Ripeti la qualifica macchine ogni (mesi)»."),
                    ("Da sistemare", "a priorità alta: processo scaduto o non attivo, macchina scaduta, da valutare "
                                     "o sospesa, requisito macchina bloccante scaduto, utensile al TCP, Technical Plan "
                                     "senza revisione approvata, persona non qualificata, formazione scaduta."),
                    ("Documenti di riferimento", "il MOD.128 e i «Riferimenti» del processo, con la revisione "
                                                 "corrente del registro SGI quando il codice c'è: per P11TF12 aggiungi "
                                                 "fra i riferimenti MT CN 69, MOD.161, MOD.176."),
                    ("Scarica PDF / Scarica Excel", "la pagina in PDF (pronta per l'audit) o in Excel (riepilogo e un "
                                                    "foglio per parte); in Asset sono nel menu «↓ Scarica». Con una ricerca in corso compaiono "
                                                    "anche «PDF righe trovate» ed «Excel righe trovate», con le sole "
                                                    "righe che la ricerca mostra."),
                ]),
                ("p", "Le pagine sono in sola lettura: macchine, utensili, Technical Plan e persone si gestiscono dalla "
                      "pagina del processo («Apri il processo»). Persone e formazione si vedono con il permesso "
                      "«Processi qualificati MOD.128 - Visualizza»; senza, la pagina Asset mostra solo macchine, utensili "
                      "e Technical Plan. I vecchi indirizzi della pagina P11TF12 portano alla sua sezione."),
            ],
        },
        {
            "id": "configurazione-processo",
            "titolo": "Configurare un processo qualificato (lista «Configurazione»)",
            "blocchi": [
                ("p", "In cima alla pagina del processo il riquadro «Configurazione del processo» dice cosa è già "
                      "inserito (✓) e cosa manca (✗), con il pulsante che porta dove si sistema: processo attivo, "
                      "documenti di riferimento, persone qualificate, «Cosa serve a una persona» e, se il processo li "
                      "usa, macchine con verifica MOD.161 e utensili critici con Technical Plan approvati. Sparisce "
                      "quando è tutto a posto. Lo stesso elenco compare nelle sezioni dedicate («Da completare»)."),
                ("def", [
                    ("Completa con i dati proposti", "nel riquadro, per P11TF12 e PART 145: il portale propone quello "
                                                     "che manca. Le voci certe sono già spuntate; contratto, persone, "
                                                     "processi speciali e tarature li confermi tu."),
                    ("Guida PDF", "«Guida passo passo (PDF)» nel riquadro, nel cruscotto MOD.128 e nelle sezioni "
                                  "dedicate: tutti i passi con le etichette delle pagine."),
                    ("Nuovo processo", "se esiste già un processo con lo stesso nome (o simile, per lo stesso "
                                       "cliente) o con la stessa sigla di sezione, il portale non salva e lo mostra "
                                       "con il link; «Salva comunque» se è davvero un altro processo."),
                    ("Scarica PDF / Excel", "nella pagina del processo e in «Utensili e Technical Plan»: persone, "
                                            "macchine, utensili, Technical Plan, MOD.176 e documenti del processo, "
                                            "anche senza sezione dedicata."),
                    ("Esporta", "menu «Esporta» (Excel o PDF, filtrati o tutto) nel registro processi del "
                                "cruscotto, nella matrice persone × processi, nell'elenco qualificati e nelle parti "
                                "lavorate di un registro MOD.176."),
                    ("Riferimenti e registro SGI", "nel campo «Nuovo codice» scrivi parte del codice o del titolo "
                                                   "e scegli il documento dal registro SGI (con la revisione). "
                                                   "Accanto a ogni riferimento c'è la revisione in vigore, oppure «non "
                                                   "nel registro SGI» (va bene per un'approvazione del cliente). "
                                                   "«Citati nei documenti di riferimento» propone con un clic i moduli "
                                                   "citati nel testo, per esempio MOD.161 e MOD.176 citati dalla MT CN 69."),
                    ("Nuova revisione", "se un documento di riferimento passa a una revisione nuova, accanto al "
                                        "codice compare «nuova rev. … (verificata …)», la sezione dedicata lo mette "
                                        "in «Da sistemare» e la mail settimanale MOD.128 alla Qualità lo elenca. "
                                        "Ricontrollati persone e Technical Plan, premi «Verificata»."),
                    ("Procedure in alto", "sulle pagine dei processi qualificati e delle sezioni dedicate in Asset "
                                          "compaiono le procedure SGI collegate al modulo «Processi qualificati "
                                          "(MOD.128)»: si collegano in Procedure › «Collegamenti ai moduli», dove i "
                                          "documenti usati come riferimento di un processo sono già proposti."),
                    ("MOD.176 in officina", "voce in Qualifiche › Processi MOD.128: i registri utensili aperti a schede "
                                            "grandi, adatte al tablet. Cerca il kit, l'utensile o il P/N, scrivi P/N, "
                                            "quantità, OP e matricola e premi «Registra». Con il TCP raggiunto la "
                                            "scheda diventa rossa e porta al registro per chiuderlo. Registrare "
                                            "richiede «Processi qualificati MOD.128 - Gestisci»."),
                ]),
            ],
        },
        {
            "id": "mod128-attrezzature",
            "titolo": "MOD.128: attrezzature dei processi qualificati",
            "blocchi": [
                ("p", "Nel dettaglio di un processo qualificato la sezione «Macchine qualificate» elenca gli asset "
                      "usati nel processo. Per collegarne uno scrivi il tag o il numero interno e premi «＋ Collega "
                      "attrezzatura»: entra «Da qualificare». «Scollega» lo toglie e la sua qualifica resta nello "
                      "storico. Serve il permesso di gestione MOD.128. Per un processo PART 145 compaiono anche gli "
                      "asset con «Rientra in PART 145» (si tolgono dal form dell'asset): «Qualifica» apre la loro scheda."),
                ("p", "Quando un'attrezzatura del processo cambia stato arriva una mail agli stessi destinatari dei "
                      "timbri sospesi. Ogni lunedì la mail «[MOD.128] Persone e macchine qualificate da sistemare» "
                      "elenca chi e cosa non è in regola o scade entro 60 giorni. Il riepilogo per l'audit è il "
                      "Dossier PART 145 del modulo Asset."),
                ("p", "Un processo speciale autorizzato per le attività Part 145 (es. i processi con DQP "
                      "dell'Annesso 2 dell'accordo con l'organizzazione di manutenzione) va marcato con la casella "
                      "«Rientra nel perimetro Part 145» nel form del processo: così entra nel Dossier PART 145 con "
                      "persone, attrezzature e scadenze. Il contratto quadro si registra come requisito del processo "
                      "PART 145 di tipo «Contratto / accordo», con la sua scadenza: compare nelle scadenze del "
                      "Dossier e nella mail settimanale «[PART 145] Scadenze entro 90 giorni»."),
            ],
        },
        {
            "id": "visite-richiamo",
            "titolo": "Visite: il richiamo scritto dal medico",
            "blocchi": [
                ("p", "Nella registrazione o modifica di una visita, «Richiamo indicato dal medico» è la data entro cui il "
                      "medico competente vuole rivedere la persona. Se c'è, la scadenza della visita è quella (con la nota "
                      "«Scadenza indicata dal medico competente.») e il ricalcolo notturno non la cambia più; vuoto = "
                      "data della visita + periodicità del tipo, anticipata se la mansione chiede di più. Il richiamo deve "
                      "essere dopo la data della visita. L'import da Excel con una «data richiamo» diversa dalla durata "
                      "del tipo la scrive qui."),
                ("p", "L'export Excel dello scadenzario visite contiene la colonna «Prescrizioni» solo per chi può aprire "
                      "i referti clinici."),
            ],
        },
        {
            "id": "visite-a-richiesta",
            "titolo": "Visite a richiesta: nessuna scadenza, non sono un rinnovo",
            "blocchi": [
                ("p", "Una visita chiesta dal lavoratore o fatta fuori periodicità (es. un'audiometria «a richiesta») si "
                      "registra con la spunta «A richiesta (non è un rinnovo)». Non ha scadenza, non compare tra le scadute "
                      "o in scadenza e non prende il posto della visita periodica: se la mansione richiede quella visita, "
                      "resta valida la periodica precedente con la sua scadenza. Nello storico e nel dettaglio appare "
                      "«A richiesta». Con la spunta non si può indicare il «Richiamo indicato dal medico»."),
                ("p", "Per sistemare visite già registrate: apri «Giornata visite» (Visite mediche → «↻ Rinnova», oppure "
                      "Sessioni & proposte) sul tipo di visita, lascia spuntate solo le righe fatte a richiesta e premi "
                      "«Segna come a richiesta (N)» in fondo, accanto a «Registra giornata». Dopo la conferma l'ultima visita "
                      "di ogni riga perde la scadenza (e l'eventuale richiamo) e la riga sparisce; non si registra nessuna "
                      "visita nuova. Resta traccia nel registro attività. Per togliere la spunta: «Modifica» nel dettaglio."),

            ],
        },
        {
            "id": "omonimi",
            "titolo": "Anagrafiche doppie e omonimi",
            "blocchi": [
                ("p", "Due righe con lo stesso nome e cognome vengono considerate la stessa persona (in elenchi, report e "
                      "scadenze) solo se codice fiscale e matricola non dicono il contrario: con CF o matricola diversi "
                      "restano due persone. Una riga senza CF né matricola si unisce alla prima compatibile."),
                ("p", "Negli import vale la stessa regola. L'import dipendenti crea una scheda nuova per un omonimo con "
                      "un codice fiscale diverso (prima aggiornava la scheda del collega). Gli import di retribuzioni e "
                      "contratti abbinano per codice fiscale; per nome solo se il nome è unico in anagrafica e quella "
                      "persona non ha già un codice fiscale: altrimenti la riga resta «non abbinata» negli scarti, da "
                      "sistemare inserendo il codice fiscale nella scheda giusta."),
            ],
        },
        {
            "id": "retention",
            "titolo": "Conservazione dei dati (retention)",
            "blocchi": [
                ("p", "Ogni lunedì alle 06:30 il portale conta, senza cancellare nulla, i documenti dei dipendenti cessati "
                      "oltre gli anni di conservazione, i dipendenti cessati da oltre 10 anni che hanno ancora dati "
                      "personali da togliere e i candidati chiusi (non idonei, rinunce, annullati) o tenuti «in database» "
                      "fermi da oltre 24 mesi. Se ce ne sono apre in Monitoraggio la segnalazione «Retention HR» con i "
                      "soli numeri; quando non ce ne sono più la chiude."),
                ("p", "Per cancellare: Impostazioni → «Conservazione dei dati» (solo amministratori dell'anagrafica). "
                      "Scegli le righe, scrivi ELIMINA e conferma. Ogni riga è ricontrollata al momento e va nel "
                      "registro attività, senza i dati tolti. Un dipendente in forza non perde mai nulla."),
                ("ul", [
                    "Documenti dei dipendenti cessati: eliminati, file compreso.",
                    "Dipendenti cessati da oltre 10 anni, «Ripulisci»: si tolgono dati civili e bancari, recapiti "
                    "privati, foto, figli a carico, taglie e telefono, voci retributive e saldi del cedolino, "
                    "prescrizioni e note delle visite. Restano nome, rapporto di lavoro, formazione, DPI e visite con "
                    "date ed esito: è lo storico. Chi è stato riassunto dopo la cessazione non compare.",
                    "Candidati: resi anonimi. Spariscono nome, contatti, note e storico delle modifiche; restano "
                    "stato, date ed esiti per le statistiche del recruiting. Gli assunti non compaiono mai.",
                ]),
                ("p", "I termini (10 anni per i cessati, 24 mesi per i candidati) sono la proposta del 21/10/2026, da "
                      "confermare con il DPO."),
            ],
        },
        {
            "id": "capo-team",
            "titolo": "Capo e team: le «Responsabilità», «Reparti, aree e capi» e «Capo di ogni persona»",
            "blocchi": [
                ("p", "Un criterio per tutti, quello della struttura della Qualità (MEGA SKILL MATRIX: ogni unità ha "
                      "una sola «Responsabilità»): il capo del reparto è chi ha la «Responsabilità del reparto», il "
                      "responsabile dell'area chi ha la «Responsabilità dell'area». Le due mansioni nascono dal «Ruolo "
                      "responsabile» del reparto o dell'area; un'area senza ruolo responsabile (o senza nessuno sulla "
                      "mansione) segue il reparto, un'area con lo stesso nome del reparto usa quella del reparto. La "
                      "mansione si assegna come nel Mansionario."),
                ("p", "Il capo di una persona si cerca in quest'ordine: 1) eccezione indicata a mano sulla persona; "
                      "2) chi ha la «Responsabilità dell'area» della sua area; 3) chi ha la «Responsabilità del reparto» "
                      "del suo reparto; 4) organigramma produttivo: chi ricopre il ruolo a cui riporta il ruolo della persona "
                      "(«riporta a»), anche in un altro reparto (Caporeparto → Operations Manager); contano solo i ruoli "
                      "dell'assetto produttivo, non Preposto, Privacy Manager o gli altri organigrammi (45001, 27001…); "
                      "fra più titolari stessa area, poi stesso reparto, poi chi non ha reparto, e il capo di un altro "
                      "reparto non diventa mai il capo (si sale). L'eccezione sulla persona (pagina «Coerenza capi») "
                      "cambia il capo a mano e vince su tutto. Nessuno è capo di sé stesso. "
                      "Più persone con la stessa mansione sono co-capo: le assenze le approva la prima, le richieste DPI "
                      "tutte. Il team è l'inverso: le persone di cui sei il capo, e i loro team."),
                ("p", "Organizzazione → Reparti apre «Reparti e capi»: un elenco con «Reparto», «Centro di costo», "
                      "«Responsabile», «Persone» e «Stato» («Completo», «Da sistemare», «Non attivo»). Il campo di ricerca "
                      "cerca anche aree e persone; «Tutti», «Attivi», «Con il capo» e «Da sistemare» filtrano. Aprendo un "
                      "reparto compaiono a destra «Reparto scelto» con i suoi dati e le «Pagine collegate»; a fianco «Da "
                      "fare» (reparti da sistemare, persone senza capo, aree senza reparto) e «Capi delle persone». «Nuovo "
                      "reparto» e «Nuova area» sono in alto."),
                ("p", "Quando ogni area coincide col suo reparto (dopo «Carica il catalogo») c'è un livello solo: le aree "
                      "non si vedono e non si scelgono più, il centro di costo si mette nel reparto e l'area della scheda "
                      "persona segue il reparto."),
                ("p", "Dentro il reparto aperto: «Ruolo responsabile», "
                      "«Capo», le aree con il «Responsabile» e gli avvisi («Scegli il ruolo responsabile», «Nessuno ha "
                      "la «Responsabilità del reparto»: vale l'organigramma dei ruoli», «Senza ruolo responsabile: segue "
                      "il reparto», persone senza capo). «Assegna la mansione a…» + «Assegna» cambia il capo, la × lo "
                      "toglie; «Modifica» su reparto o area sceglie il ruolo responsabile; «Dai il ruolo del reparto "
                      "alle aree spuntate» lo dà a tutte le aree che non ce l'hanno (es. Caporeparto alle aree di "
                      "produzione)."),
                ("p", "«Modifica» su un'area apre «Modifica area aziendale»: sotto il «Ruolo responsabile» il riquadro "
                      "«Responsabilità dell'area» mostra la mansione (link al Mansionario) e chi la ha, con la × per "
                      "toglierla; senza ruolo responsabile dice quale capo vale («segue il reparto»), per un'area con lo "
                      "stesso nome del reparto rimanda alla «Responsabilità del reparto». «Assegna la Responsabilità "
                      "dell'area a» sceglie una persona che la riceve con «Salva» e si aggiunge a chi la ha già; si attiva "
                      "solo con reparto e ruolo responsabile. Lo stesso campo c'è in «Nuova area»."),
                ("p", "Passaggio (una volta, dopo l'aggiornamento): il riquadro «Passaggio ai capi decisi dalla mansione» "
                      "assegna le «Responsabilità» a chi oggi è capo o responsabile (e agli «altri responsabili» indicati "
                      "prima), elenca i reparti senza ruolo responsabile (vanno sistemati prima), le aree con un "
                      "responsabile diverso dal capo del reparto e le aree senza ruolo responsabile. «Ho controllato reparti e aree» + «Fai il passaggio»: nessuno cambia "
                      "capo; da lì in poi team dei permessi, assenze, DPI, solleciti, digest, la tabella reparto → capo "
                      "delle assenze e il «Caporeparto» delle schede seguono le mansioni."),
                ("p", "Mansione e capo sono sempre la stessa persona, anche prima del passaggio: assegnare la "
                      "«Responsabilità del reparto» (o dell'area) nel Mansionario la rende capo del reparto (o "
                      "responsabile dell'area) e da lì il «Caporeparto» delle schede e il menu «Capo reparto» delle "
                      "assenze; toglierla la toglie. Al contrario, il Caporeparto o il Responsabile scelto in "
                      "Impostazioni → Reparti / Aree aziendali riceve la «Responsabilità» e chi la aveva la perde; "
                      "gli «Altri responsabili» la ricevono come co-capo. Con più persone sulla mansione approva quella "
                      "scelta come Caporeparto, le altre sono co-capo. Prima del passaggio chi era capo scelto a mano "
                      "senza la mansione non sparisce: resta capo se nessuno la ha, altrimenti passa fra gli «Altri responsabili»."),
                ("p", "«Capo di ogni persona» (da «Reparti, aree e capi» o dall'Organigramma) mostra per ogni persona il "
                      "capo, da dove viene e chi la ha nel team dei permessi. Filtri: «Il capo cambia», «Senza capo», "
                      "«Più candidati», «Eccezioni». L'eccezione fissa il capo di una persona (distacco, interim…): "
                      "serve il motivo, la modifica va nel registro attività."),
                ("nota", "Chi resta senza capo non ha nessuno che gli approvi le assenze: guarda il filtro «Senza capo» "
                         "dopo ogni modifica."),
            ],
        },
        {
            "id": "prospetto",
            "titolo": "Prospetto dei cambiamenti",
            "blocchi": [
                ("p", "Organizzazione → Prospetto dei cambiamenti apre «Prova un cambiamento»: confronta «Oggi» e «Dopo» "
                      "prima di cambiare la struttura. Finché non premi «Applica» non cambia niente."),
                ("p", "L'elenco «Prove» mostra «Stato» («In preparazione», «Applicato», «Archiviato»), «Cambiamenti», "
                      "«Preparata da» e «Aggiornata». Clicca una riga: a destra compaiono «Prova scelta» con «Apri la "
                      "prova» e «Vai al confronto». «Nuova prova» apre una finestra con il nome. La prova è una pagina "
                      "sola; i quattro passi in cima («Che cosa cambia», «Confronto», «Competenze e formazione», "
                      "«Conferma») portano alle sue parti. «+ Aggiungi cambiamento» apre il pannello a destra: scegli "
                      "che cosa, chi (cerca, «Tutto il reparto», le persone scelte restano in alto) e dove."),
                ("p", "«Competenze e formazione»: per chi entra in una mansione, o se la vede prevista dal ruolo nel "
                      "reparto nuovo, ogni competenza con il livello che ha oggi, quello che serve, il requisito formale "
                      "(corso, qualifica, MOD.128) e l'esito: «già presente», «da acquisire», «manca il requisito». "
                      "«Già presente» segue la regola delle sessioni formative: il livello sulla competenza è uno solo e "
                      "vale per tutte le mansioni. In cima i totali: competenze da "
                      "acquisire, sessioni formative da aprire, non abilitati dopo, mansioni senza competenze definite."),
                ("def", [
                    ("Si prova", "reparto in un altro centro di costo; persona in un altro reparto (lascia o tiene le "
                                 "mansioni); ruolo di una persona; persona su una mansione; mansione in un altro reparto."),
                    ("Si confronta", "persone, RML e costo orario medio per centro e reparto; per mansione in lista, "
                                     "operativi, teste equivalenti, carico e costo pesato; capi, ruoli scoperti e requisiti "
                                     "delle persone spostate. RML e costo solo con il permesso sui dati HR riservati."),
                    ("I segnali", "«Scoperta» = nessun operativo; «Uomo solo» = meno operativi della soglia della skill "
                                  "matrix; «Carico concentrato» e «Su troppe mansioni» dalle soglie in Impostazioni Skill Matrix (di serie 80% e 8); «Persona "
                                  "chiave» = unico operativo su una mansione."),
                ]),
                ("nota", "Il carico è un segnale dai coefficienti, non una misura di ore: il portale non conosce le ore "
                         "richieste da una mansione. RML e costo seguono la persona: spostarla cambia dove finisce il "
                         "costo, non quanto vale. «Applica» passa dai percorsi normali e tiene l'esito di ogni riga."),
            ],
        },
        {
            "id": "esplora-struttura",
            "titolo": "Esplora la struttura",
            "blocchi": [
                ("p", "Organizzazione → Esplora la struttura: processi, reparti, centri di costo, mansioni e competenze "
                      "collegati fra loro. Sola lettura, per chi vede la Struttura organizzativa."),
                ("ul", [
                    "Si apre con cinque riquadri già pieni: «Processi», «Reparti», «Centri di costo», «Mansioni», "
                    "«Competenze». Scegli una voce in uno qualsiasi e gli altri mostrano solo ciò che è collegato. Il "
                    "numero accanto a ogni voce sono le mansioni.",
                    "«Cerca…» in un riquadro fa lo stesso: scrivi «tolleranze» fra le competenze e vedi quali reparti e "
                    "mansioni le chiedono. Puoi combinare più scelte e più ricerche.",
                    "Sopra i riquadri ci sono le scelte attive: clicca una di loro (o di nuovo la voce) per toglierla.",
                    "«Mansioni trovate» elenca le mansioni che rispettano tutte le scelte, con reparto, centro di costo, "
                    "processo, competenze e persone in forza.",
                    "Scelta una mansione, sotto compare la sua scheda: «Mansione scelta», «Competenze richieste dalla "
                    "mansione», «Persone con questa mansione», «Altre informazioni» («Persone abilitate», «Abilitazione "
                    "con scadenza», «Richieste aperte») e «Pagine collegate». Anche reparto e centro di costo hanno la "
                    "loro scheda; con un processo o una competenza scelti c'è il link per aprirli.",
                    "Le frecce della tastiera spostano fra le voci e fra i riquadri; Invio sceglie. L'indirizzo contiene "
                    "le scelte: il link si può mandare.",
                    "«Vista completa», in fondo alla pagina: colonne centro di costo → reparto → ruolo → mansione → "
                    "competenza con numeri, costi, carichi e «Altre strade»; la scelta resta finché non clicchi «Torna "
                    "alla vista semplice». I punti che seguono valgono per la vista completa.",
                    "Per scendere scegli una voce in una colonna; per risalire clicca un punto del percorso in alto.",
                    "«Altre strade»: stesso ruolo in altri reparti, «riporta a» e «gli riporta», stessa mansione sotto "
                    "un altro ruolo, stessa competenza su un'altra mansione, pagine già filtrate.",
                    "«Cerca in tutta la struttura» trova ogni livello dal nome e ci salta sopra.",
                    "Passare da un reparto o da un ruolo all'altro è immediato: la pagina non si ricarica e il ruolo e "
                    "la mansione scelti restano, se esistono anche nella nuova voce. Si usano anche ‹ e › sopra il "
                    "dettaglio, le frecce della tastiera (Invio sceglie) e, nelle liste lunghe, la casella «Filtra».",
                    "La tabella delle persone cambia col punto scelto: capo, reparto, ruolo, livello, mansioni e segnali "
                    "di carico, semaforo di conformità; a chi lavora sui dati HR anche contratto e costo orario del mese.",
                    "Sul centro di costo trovi i suoi reparti con responsabile, persone e mansioni da guardare; sul "
                    "reparto il responsabile e le mansioni da guardare.",
                    "«Senza processo», «Senza centro di costo», «Senza reparto» e «Senza ruolo» raccolgono quello che non è collegato.",
                ]),
                ("nota", "Un ruolo compare in un reparto se è previsto dall'elenco aziendale, se lo ricopre una persona "
                         "del reparto o se una mansione del reparto sta sotto quel ruolo. Il numero a destra sono le "
                         "persone in forza, come in «Reparti, aree e capi»."),
            ],
        },
        {
            "id": "centri-costo",
            "titolo": "Centri di costo",
            "blocchi": [
                ("p", "Organizzazione → Centri di costo: l'elenco dei centri, ognuno con il suo albero. Un centro di costo "
                      "può includere più reparti; un reparto sta in un solo centro. Qui «reparto» è l'area aziendale del "
                      "portale, l'unità in cui lavorano le persone."),
                ("ul", [
                    "Clicca un centro per aprire il suo albero: reparti, poi ruoli, poi mansioni, ognuno con la sua "
                    "etichetta e il numero di persone. «Apri tutto» e «Chiudi tutto» valgono per ogni livello; il "
                    "campo di ricerca tiene solo i centri che contengono il testo.",
                    "Aprendo un centro, a destra compaiono «Centro scelto» con i suoi dati (RML e costo orario medio "
                    "solo a chi vede i costi) e le «Pagine collegate» già aperte su quel centro. «Da fare» elenca i "
                    "reparti senza centro di costo e le mansioni da guardare.",
                    "«Nuovo centro di costo» è il pulsante in alto a destra.",
                    "«Modifica» sulla riga del reparto: «Centro di costo» (scegliere un altro centro lo toglie dal "
                    "precedente) e «Ruoli del reparto». Il centro si sceglie anche in «Reparti, aree e capi», nella "
                    "modifica dell'area.",
                    "I «Ruoli del reparto» sono un'indicazione: non assegnano ruoli alle persone e non danno permessi.",
                    "«Reparti senza centro di costo» elenca quelli da collegare; la Direzione può restare lì.",
                    "«+ Nuovo centro di costo» crea un centro; «Modifica» sulla scheda cambia nome e descrizione o lo "
                    "rende non attivo; «Elimina il centro di costo» funziona solo se non ha più reparti.",
                ]),
                ("nota", "Cambiare il centro di costo non sposta nessuno e non cambia i capi. Esporta dà una riga per "
                         "reparto; anche l'export delle Aree aziendali ha la colonna «Centro di costo»."),
                ("p", "Dove compare: scheda del dipendente, elenco Dipendenti (colonna da aggiungere alla vista), Report "
                      "dipendenti (colonna e filtro), Costo orario e Storico (filtro ed export)."),
                ("def", [
                    ("Reportistica, filtro", "«Filtri sulle persone» → «Centri di costo» vale per tutte le sezioni del "
                                             "documento."),
                    ("Report «Carico sulle persone»", "chi è su troppe mansioni, unico operativo o su mansioni a carico "
                                                      "concentrato, con le soglie di Impostazioni Skill Matrix. "
                                                      "«Copertura delle mansioni» ora conta solo le persone in forza."),
                    ("Modello pronto", "«Centri di costo: organico e costo orario» (Excel): organico, RML e andamento "
                                       "per centro; le parti sul costo sono solo per chi ha il permesso sui dati HR "
                                       "riservati."),
                    ("Organico per centro di costo", "per centro i reparti, i «Ruoli del reparto», le persone e la %; "
                                                     "chi non ha un centro va in «Senza centro di costo». La somma "
                                                     "delle righe «Centro di costo» è il totale delle persone."),
                    ("Altre sezioni", "colonna «Centro di costo» a scelta nelle sezioni con le persone; «Centro di "
                                      "costo» anche in «Distribuzioni da mostrare», in «Dettaglio per» della formazione "
                                      "erogata, in «Una riga per» e «Raggruppa i mesi per» del costo orario."),
                ]),
                ("nota", "Il centro di costo non ha uno storico: è quello di oggi dell'area della persona, anche per i "
                         "mesi passati del costo orario."),
            ],
        },
        {
            "id": "competenze-da-excel",
            "titolo": "Carica le competenze delle mansioni",
            "blocchi": [
                ("p", "Catalogo competenze → «Corsi come obbligo»: il corso chiesto da una competenza oggi abbassa il livello di "
                      "chi non lo ha, ma non entra nello scadenzario. La vista conta, corso per corso, quante persone in lista lo "
                      "avrebbero in più se diventasse obbligatorio e quante lo devono ancora fare; un clic sul numero mostra i nomi. "
                      "Non cambia niente: si rende obbligatorio dalla mansione, scheda «Formazione»."),
                ("p", "Mansioni → Catalogo competenze → «Carica le competenze» (amministratori dell'anagrafica): dall'Excel "
                      "della Qualità con i fogli «MX_…» dice quali competenze servono a ogni mansione. Prima va caricato il "
                      "catalogo delle mansioni."),
                ("passi", [
                    "Scegli il file .xlsx e premi «Fai la prova»: non si salva niente.",
                    "Per le mansioni e le competenze con un nome simile a una di oggi scegli se è la stessa.",
                    "Guarda «Che cosa cambia» e, se c'è, «Persone a cui cambia il livello sulla mansione»: vale la competenza "
                    "più bassa, e una competenza non ancora valutata conta 0.",
                    "«Aggiorna la prova» rifà il conto; «Carica» si accende quando non manca nessuna scelta.",
                ]),
                ("ul", [
                    "«Sì» aggiunge la competenza. «No» non toglie niente da solo: le competenze che il portale chiede già si "
                    "tolgono solo con la spunta «Toglile da queste mansioni».",
                    "Una riga senza «Sì» né «No» non è compilata e non si tocca. In una riga compilata le caselle vuote o con "
                    "«?» restano in «Resta da guardare».",
                    "Si può ricaricare il file man mano che la Qualità compila altri fogli: quello che c'è già resta com'è.",
                    "Corsi, qualifiche e percorso della competenza si scelgono dalla scheda della mansione: il file non li tocca.",
                ]),
            ],
        },
        {
            "id": "catalogo-struttura",
            "titolo": "Carica il catalogo delle mansioni",
            "blocchi": [
                ("p", "Organizzazione → Reparti → «Carica il catalogo» (amministratori dell'anagrafica): dall'Excel della "
                      "Qualità, foglio «MEGA MANSIONI», aggiorna reparti, responsabili, centri di costo e mansioni. Ogni "
                      "reparto del file diventa un reparto vero, senza aree sotto."),
                ("passi", [
                    "Scegli il file .xlsx e premi «Fai la prova»: non si salva niente.",
                    "«Quale reparto di oggi diventa»: per ogni reparto con un nome diverso conferma quello di oggi (tiene "
                    "persone e storico) oppure «È nuovo». La proposta guarda il nome e le mansioni in comune.",
                    "«Mansioni con un nome simile a una di oggi»: scegli se è la stessa (tiene persone e livelli) o «È una "
                    "mansione nuova».",
                    "«Aggiorna la prova» rifà il conto; «Carica» si accende quando non manca nessuna scelta.",
                ]),
                ("ul", [
                    "Il capo di oggi resta capo del reparto nuovo; il ruolo responsabile arriva dalla riga con RESPONSABILE = Y.",
                    "Le persone seguono il reparto. Se un reparto si divide, si spostano da sole solo quelle con tutte le "
                    "mansioni in uno dei nuovi; le altre sono in «Resta da guardare».",
                    "Niente si cancella: una mansione che non è nel file resta com'è, un reparto vuoto si spegne, uno ancora "
                    "usato resta attivo e la riga dice da che cosa.",
                    "Documenti, specifiche e processi condivisi con il reparto di prima passano anche a quelli nati da lui.",
                    "Lo stesso file caricato due volte non cambia niente.",
                ]),
            ],
        },
        {
            "id": "struttura-mansionario",
            "titolo": "Struttura ruoli → mansioni → competenze: editor, Excel, ruoli e mansioni in blocco",
            "blocchi": [
                ("p", "Mansionario → «Struttura e import» (amministratori dell'anagrafica) mostra ogni ruolo con le sue "
                      "mansioni. Clic su una mansione: si apre l'editor con le pastiglie di completezza (ruolo, reparto, "
                      "mansione di rischio, competenze, persone), nome, ruoli e mansioni di rischio (elenchi con ricerca: "
                      "si spunta, niente Ctrl+clic), reparto (solo per i processi; per le macchine vale quello della "
                      "macchina), «Mansione attiva» e la tabella delle competenze ("
                      "corso, qualifica, abilitazione MOD.128, ordine). «Aggiungi competenza» aggiunge una riga, «Togli» "
                      "spegne. Finché non salvi compare «● modifiche non salvate». «Salva la mansione» registra tutto "
                      "insieme: se una riga è sbagliata non si salva niente e il messaggio dice quale."),
                ("passi", [
                    "«Nuova mansione» (dalla Struttura o dalla home del Mansionario) apre la procedura guidata in cinque "
                    "passi: 1 Nome (avvisa se esiste già) · 2 Ruoli e reparto · 3 Mansioni di rischio · 4 Competenze "
                    "(nome e un requisito formale: corso, qualifica o MOD.128; «Aggiungi "
                    "competenza» per altre righe) · 5 Riepilogo, con l'elenco di cosa manca.",
                    "«Avanti»/«Indietro» o il clic sul numero del passo spostano tra i passi; si va avanti solo con un "
                    "nome valido. Si crea tutto insieme con «Crea la mansione»: se qualcosa non va non si crea niente e "
                    "si torna al passo da correggere con i dati già scritti.",
                    "Dopo la creazione si apre la scheda della mansione per aggiungere le persone. Il wizard crea "
                    "processi: le macchine nascono dalla skill matrix.",
                ]),
                ("p", "Rinominare una mansione è sicuro: persone, competenze, mansioni di rischio, ruoli e permessi sono "
                      "legati alla mansione, non al nome, e la «Chiave» non cambia. Il vecchio nome resta tra i «Nomi "
                      "precedenti» (scheda → «Impostazioni»): un file Excel preparato prima, senza chiave, si abbina "
                      "ancora; un nome attuale vince sempre su un vecchio nome. Due mansioni non possono avere lo stesso "
                      "nome. Si rinomina dall'editor, da «Impostazioni» o in blocco con l'Excel (cambia la colonna "
                      "«Mansione» e lascia la «Chiave»). Il caricamento del catalogo MOD.187 non rimette più i nomi di "
                      "partenza."),
                ("passi", [
                    "«Scarica Excel»: fogli Ruoli, Mansioni e Competenze con i dati di oggi, più le istruzioni.",
                    "Correggi o completa il file. Cella vuota = il dato non cambia; NO in «Attiva»/«Attivo» spegne. "
                    "Più ruoli o rischi nella stessa cella si separano con ; e sostituiscono l'elenco di oggi.",
                    "Caricalo in «Importa ed esporta in Excel» e premi «Prova»: vedi per foglio le righe nuove, "
                    "modificate, invariate e scartate con il motivo. Non si salva niente.",
                    "«Applica» registra le righe buone; quelle scartate si correggono nel file e si ricaricano.",
                ]),
                ("p", "L'import non cancella mai e non crea mansioni di rischio, reparti, ambiti, corsi, qualifiche, "
                      "processi MOD.128 o macchine: un nome che non esiste è un errore della riga. La colonna «Chiave» "
                      "identifica la mansione; una riga senza chiave si abbina per nome, e un nome nuovo crea un processo. "
                      "Un «Riporta a» che creerebbe un giro nella gerarchia non si applica e compare negli avvisi. Una "
                      "competenza tolta e poi riaggiunta con lo stesso nome riprende i livelli già registrati."),
                ("p", "Ruoli → «Cambio ruoli in blocco»: filtra le persone (reparto, ruolo che hanno, nome), spuntale e "
                      "scegli: «Aggiungi il ruolo» (si somma; diventa principale solo se la persona non ne ha uno), "
                      "«Sostituisci il ruolo principale» (registra uno spostamento con la data: il ruolo di prima si chiude "
                      "il giorno precedente, reparto e mansione restano) o «Chiudi il ruolo» (la data è l'ultimo giorno, "
                      "di oggi o passata; se era il principale subentra il primo ruolo rimasto). «Anteprima» mostra cosa "
                      "succede a ciascuno senza salvare; «Registra» lo fa, al massimo 300 persone alla volta. Ogni "
                      "operazione va nel registro attività. Filtri: reparto, area, ruolo, mansione, nome. Sostituendo o "
                      "chiudendo un ruolo l'anteprima elenca le mansioni che restano senza ruolo: con «Togli anche le "
                      "mansioni che restano senza ruolo» escono dalla lista insieme al ruolo (lo storico resta). Anche la × "
                      "accanto al ruolo nella scheda della persona chiede quali togliere."),
                ("p", "«Da collegare» (stessa pagina, anche da Organizzazione → Panoramica → «Persone da collegare»): chi è "
                      "senza reparto, senza ruolo o senza mansioni, chi ha una mansione senza il suo ruolo e chi ha tutte le "
                      "mansioni di un altro reparto. La colonna «Che cosa manca» dice il motivo. Se un solo ruolo copre le "
                      "mansioni scoperte compare «Proposta»: spunta le persone, scegli «Il ruolo proposto», poi «Anteprima» "
                      "e «Registra»."),
                ("p", "Nella stessa pagina («Ruoli e mansioni in blocco») «Una mansione» assegna una mansione con il "
                      "livello (I, L, U, O; a chi ce l'ha già il livello cambia) o la toglie (lo storico resta) per le "
                      "persone spuntate."),
                ("passi", [
                    "Inserimento massivo da Excel: «Scarica le assegnazioni di oggi» o «Scarica il modello vuoto».",
                    "Foglio «Ruoli persone»: ID persona (o nome), Ruolo, Dal, Azione (vuota/AGGIUNGI o CHIUDI). Foglio "
                    "«Mansioni persone»: ID persona (o nome), Chiave mansione (o nome), Livello, Classificazione "
                    "(D1T, D2T, I1T, I2T), Coefficiente, Azione (vuota/ASSEGNA o TOGLI). Classificazione e "
                    "coefficiente vuoti non si cambiano; i coefficienti di una persona devono sommare 1, se no le sue "
                    "righe si scartano.",
                    "«Carica e prova»: righe nuove, modificate, invariate e scartate con il motivo, senza salvare. "
                    "«Applica» registra le buone. Ruoli e mansioni devono già esistere; un file ricaricato tale e quale "
                    "non cambia niente.",
                ]),
                ("nota", "Un ruolo di un altro organigramma (per esempio ISO 45001) non diventa il ruolo principale: "
                         "si aggiunge con «Aggiungi il ruolo»."),
            ],
        },
        {
            "id": "coefficienti",
            "titolo": "Classificazione e coefficienti delle mansioni",
            "blocchi": [
                ("p", "Su ogni mansione svolta da una persona: classificazione «Diretto 1T», «Diretto 2T», «Indiretto "
                      "1T», «Indiretto 2T» (1T = un turno, 2T = due turni) e coefficiente, cioè quanto pesa sul suo "
                      "tempo. Le mansioni in lista e attive di una persona sommano sempre 1; le sospese non contano."),
                ("passi", [
                    "Scheda del dipendente → «Ruolo e competenze» → «Classificazione e coefficienti →».",
                    "«Classificazione prevalente» (con «Usala su tutte» la copi su ogni riga): si propone da sola "
                    "sulle mansioni nuove.",
                    "Coefficienti come 0,25 o 25%: il totale si vede sotto la tabella. «Salva» solo se la somma fa 1 "
                    "(tolleranza 0,001); «Ripartisci in parti uguali» divide 1 per il numero di mansioni.",
                ]),
                ("nota", "Mansione aggiunta o tolta: i coefficienti si ripartiscono da soli (la nuova 1/n, le altre "
                         "in proporzione) e la persona è «da rivedere» finché qualcuno non salva. 1T e 2T sulla "
                         "stessa persona = «turni misti» (avviso). Si vede anche nel riepilogo della scheda, nel Mansionario "
                         "della persona e nell'elenco dipendenti (vista «Mansioni e costi», colonne «Mansioni svolte», "
                         "«Classificazione», «Coefficienti»). Nel Mansionario il filtro «Tutte le classificazioni»; "
                         "in blocco ed Excel la colonna «Classificazione» e «Coefficiente»."),
            ],
        },
        {
            "id": "costo-orario",
            "titolo": "Costo orario",
            "blocchi": [
                ("p", "Per dipendente e mese: RML ÷ 26 ÷ 6,66 (= RML ÷ 173,16). L'RML è la voce «RML» dei cedolini "
                      "dello studio paghe: per ogni mese vale l'import più recente, la correzione manuale di HR vince."),
                ("passi", [
                    "Amministrazione → «Costo orario» (voce di menu): clic sul nome = andamento di 12 mesi sotto la "
                    "riga; colonne «Sul mese prima» (€ e %), «Scostamento» (% dalla media dei mostrati: cambia con i "
                    "filtri), «Andamento» (mini-grafico); filtro «Mostra»: sopra/sotto la media, oltre ±10%, "
                    "aumentati, diminuiti.",
                    "Cedolini → «Costo orario»: costo medio, minimo e massimo; filtri mese, reparto, centro di costo, ricerca; «Esporta ▾» "
                    "(Excel o PDF; «tutto» = tutti i mesi).",
                    "«Storico»: una riga per dipendente e una colonna per mese (di serie gli ultimi 12), filtri Dal, "
                    "Al, reparto, centro di costo e nome; ▲ ▼ rispetto al mese prima, «Variazione» in € e % nel periodo, «Media» di "
                    "ogni mese; «Esporta ▾» con una colonna per mese.",
                    "Scheda del dipendente: ultimo valore nel riepilogo, ultimi 12 mesi con il calcolo tra le "
                    "retribuzioni e «Storico completo →».",
                    "Elenco dipendenti: colonne «Costo orario (€/h)» e «Costo orario: mese» (vista «Mansioni e costi»), "
                    "solo per chi ha il permesso HR.",
                    "In fondo alla pagina «Divisori»: «Salva e ricalcola» rifà tutti i mesi; «Ricalcola tutto» senza "
                    "cambiarli.",
                    "«Report» (o Reportistica → modello pronto «Costo orario del personale», Excel o PDF): andamento "
                    "nel periodo, anche per reparto; ripartizione per classificazione e per mansione; costo per persona.",
                ]),
                ("def", [
                    ("Costo orario per persona", "mese a scelta, RML, giorni, ore, costo, mese prima e variazione € e %, "
                                                 "«RML da» cedolino o a mano; opzione «Anche chi è in forza senza RML "
                                                 "nel mese»."),
                    ("Costo orario per mansione e classificazione", "una riga per classificazione, mansione, reparto o "
                                                                    "area; ogni persona pesa 1 divisa con i "
                                                                    "coefficienti: «Teste equivalenti», costo medio "
                                                                    "pesato, «RML ripartita», «Quota RML»; chi non ha "
                                                                    "coefficienti va in «Senza mansioni»."),
                    ("Andamento del costo orario", "una riga per mese del periodo (tutta l'azienda, reparto, area o "
                                                   "classificazione prevalente): media, minimo, massimo, variazione sul "
                                                   "mese prima, RML totale; arancione oltre la soglia (di serie 3%)."),
                ]),
                ("nota", "Si aggiorna da solo a ogni import dei cedolini e quando si corregge la voce RML. Dato "
                         "retributivo: solo con il permesso sui dati HR riservati (senza, le sezioni del report "
                         "risultano «Sezione omessa»; mai in «Chiedi un report»); consultazioni ed esportazioni "
                         "vanno nel registro attività."),
            ],
        },
        {
            "id": "recruiting-l68",
            "titolo": "Recruiting: categorie protette L.68/99, diario, mail e documenti",
            "blocchi": [
                ("p", "Recruiting → scheda «L.68/99»: il registro dei candidati delle categorie protette per anno "
                      "(le colonne del vecchio Excel: Rif, Valutazione, Colloquio, Provenienza CV, Candidato, Mansione, "
                      "ultimo aggiornamento del diario, Nulla osta, Assunzione), il quadro dell'obbligo dell'anno e il "
                      "diario con i documenti dell'azienda (PEC, prospetto, convenzioni). Le righe vanno dalla più recente "
                      "alla più lontana (data CV, altrimenti 1° colloquio); il Rif resta il numero d'arrivo, 1 = il più "
                      "vecchio; le righe importate senza date stanno in fondo. Tutto è facoltativo."),
                ("passi", [
                    "«Nuovo candidato L.68/99» apre la scheda con categoria «Iscritto L.68/99», canale «Collocamento "
                    "mirato» e la data di oggi in «CV ricevuto / valutato il» (da quella data viene l'anno del registro; "
                    "senza, il 1° colloquio, poi la data di inserimento).",
                    "Nella scheda, sezione «Categoria protetta L.68/99»: categoria (Art. 1 · persona con disabilità, "
                    "Art. 18 · altre categorie protette, oppure articolo da indicare), «Percentuale di invalidità», "
                    "«Limitazioni / indicazioni per la mansione», «Rif. offerta collocamento mirato» (es. PI-275457), "
                    "«Nulla osta richiesto il (PEC)» e «Nulla osta rilasciato il».",
                    "«Società / ente che invia il candidato» è un campo libero (agenzia, collocamento mirato, ANMIC…): "
                    "compare in elenco sotto il canale e nel registro come «Provenienza CV».",
                    "«Diario»: data, tipo (Nota, Mail, PEC, Telefonata, Colloquio) e testo; resta scrivibile anche a "
                    "iter chiuso.",
                    "«Documenti e mail»: trascina i file nel riquadro (o clicca). Una mail .msg di Outlook o .eml porta "
                    "da sola oggetto, mittente, destinatari e data, e crea la voce di diario (PEC se è posta "
                    "certificata). Ammessi anche PDF, Word, Excel, immagini, testo.",
                    "Quadro dell'obbligo, «Compila/Modifica»: base di computo, posti dovuti (calcolati: 15-35 "
                    "computabili 1, 36-50 2, oltre 50 il 7% per l'art. 1; art. 18 da 51 a 150 uno, oltre l'1%; i "
                    "numeri del prospetto, se scritti, prevalgono), coperti, posti in esonero, convenzione, data del "
                    "prospetto informativo. «Posti scoperti» = dovuti − coperti − esonero.",
                    "«Esporta ▾»: Excel o PDF del registro dell'anno («tutto» = tutti gli anni), con il diario completo "
                    "nella colonna «Feedback».",
                ]),
                ("nota", "Dati particolari (salute): li vede solo chi ha il permesso «Recruiting - Categorie protette "
                         "L.68/99» oltre al Recruiting. Senza, la sezione e il filtro «Categorie protette» non compaiono "
                         "e diario e documenti delle schede L.68/99 restano nascosti. Consultazioni, scaricamenti e "
                         "modifiche vanno nel registro attività."),
            ],
        },
        {
            "id": "report-struttura",
            "titolo": "Report su ruoli, mansioni e capi",
            "blocchi": [
                ("p", "In Reportistica il modello pronto «Struttura: ruoli, mansioni e capi» (Excel) mette insieme "
                      "quattro sezioni, che si possono usare anche da sole in qualsiasi modello e rispettano il "
                      "perimetro di persone:"),
                ("def", [
                    ("Capi e responsabilità", "per reparto e area: ruolo responsabile, chi ha la «Responsabilità» "
                                              "(capo o responsabile), persone, persone senza capo e stato. Opzioni: "
                                              "«Mostra anche le aree», «Solo righe da sistemare»."),
                    ("Chi ricopre ogni ruolo", "per ruolo le persone che lo ricoprono, con le mansioni del ruolo che "
                                               "hanno in lista; in rosso «nessuna mansione del ruolo». Opzioni: solo "
                                               "alcuni ruoli, solo chi non ha mansioni del ruolo, ruoli senza persone."),
                    ("Copertura delle mansioni", "per mansione persone in lista, operativi, livelli O/U/L/I, nomi, "
                                                 "mansione di rischio e stato («nessun operativo», «uomo solo», "
                                                 "«nessun titolare» per le responsabilità). Opzioni: tipo (macchine, "
                                                 "processi, solo responsabilità), ruoli, nomi sì/no."),
                    ("Ruoli e mansioni per persona", "una riga per persona (o per persona e mansione) con ruoli, "
                                                     "mansioni e livello, classificazione e coefficiente, capo e cosa "
                                                     "non torna: senza ruolo, senza mansioni, mansioni non previste "
                                                     "dai suoi ruoli. Opzione «Solo chi ha qualcosa da sistemare»."),
                    ("Classificazione e coefficienti delle mansioni", "per persona (o persona e mansione) Diretto/"
                                                                      "Indiretto 1T/2T, coefficiente e somma; avvisi "
                                                                      "«la somma non fa 1», «da rivedere», «turni "
                                                                      "misti». Opzioni: classificazione, solo chi ha "
                                                                      "qualcosa da sistemare."),
                ]),
                ("nota", "Stessa regola di «Reparti, aree e capi» e del Mansionario: i numeri del report e delle "
                         "pagine coincidono."),
            ],
        },
        {
            "id": "report-archivio",
            "titolo": "Reportistica: anteprima, archivio e «Rigenera»",
            "blocchi": [
                ("def", [
                    ("Anteprima dal vivo", "in «Genera» l'anteprima si aggiorna da sola a ogni modifica di periodo, "
                                           "filtri, blocchi o testi (non salva e non scarica niente). In cima, il "
                                           "riepilogo: persone, sezioni dati, righe in tabella, destinatario, colonne "
                                           "riservate presenti e sezioni omesse per permessi."),
                    ("Archivio", "filtri rapidi «Tutti», «Generati negli ultimi 30 giorni», «Con dati personali», "
                                 "«Generati da me»; filtri per testo, modello, formato, autore e date; 25 documenti per "
                                 "pagina."),
                    ("Chi vede cosa", "chi gestisce i modelli vede l'archivio di tutti; gli altri solo i documenti "
                                      "che hanno generato. Un documento si riscarica solo se oggi si potrebbe "
                                      "rigenerarlo (sezioni e colonne riservate ricontrollate): altrimenti «riservato»."),
                    ("«Rigenera»", "rifà il documento con i dati di oggi e gli stessi parametri (titolo, destinatario, "
                                   "filtri, blocchi); un periodo relativo si ricalcola a oggi, le date personalizzate "
                                   "restano. I report da «Chiedi un report» si riaprono nella chat."),
                    ("Conservazione", "i file con dati personali si cancellano dopo 12 mesi (impostazione "
                                      "REPORTISTICA_ARCHIVIO_MESI, 0 = mai): resta la riga con chi, quando, per chi e "
                                      "l'impronta, con la dicitura «file cancellato il …»; si usa «Rigenera»."),
                    ("Sezioni dati disponibili", "in fondo alla pagina ogni sezione è cliccabile: apre «Chiedi un "
                                                 "report» già impostato su quella sezione, da rifinire a parole."),
                    ("Domande della chat", "se una persona, un reparto, una colonna o le date non tornano, la chat lo "
                                           "chiede con risposte pronte da cliccare (es. «Reparto Produzione»)."),
                ]),
            ],
        },
        {
            "id": "report-codice-fiscale",
            "titolo": "Codice fiscale nell'«Elenco del personale»",
            "blocchi": [
                ("p", "La sezione «Elenco del personale» ha la colonna «Codice fiscale», letta dall'anagrafica "
                      "civile della persona (per le anagrafiche doppie vale la scheda che ce l'ha). Si sceglie fra le "
                      "colonne del blocco o si chiede a parole in «Chiedi un report» (es. «lista dipendenti con "
                      "codice fiscale»)."),
                ("nota", "Solo con il permesso sui dati HR riservati, lo stesso della colonna «Codice fiscale» "
                         "dell'elenco dipendenti. Senza, la colonna non compare fra le scelte, non entra nel documento "
                         "né nell'Excel anche se un modello salvato da altri la contiene, e «Chiedi un report» "
                         "avvisa «Colonne … riservate ai dati HR»."),
            ],
        },
        {
            "id": "struttura-organizzativa",
            "titolo": "Struttura organizzativa (struttura della Qualità)",
            "blocchi": [
                ("p", "Persone → «Struttura organizzativa» mette in una pagina la struttura voluta dalla Qualità: "
                      "processi → reparti → aree → ruoli → mansioni. Le aree sono i «reparti» del file della Qualità "
                      "(MEGA SKILL MATRIX): per esempio il reparto AGG/MONT ha le aree AGGIUSTAGGIO, MONTAGGIO, "
                      "MASCHERATURA…; il reparto UT ha le aree DIREZIONE, COMMERCIALE, UFFICIO TECNICO, OPERATIONS, "
                      "ACQUISTI, QUALITA, RISORSE UMANE, HSE e IT."),
                ("def", [
                    ("Reparti e aree", "un blocco per reparto con il ruolo responsabile (es. CAR), il capo, le "
                                       "aree e, per ogni area, i ruoli con le loro mansioni. Gli amministratori "
                                       "dell'anagrafica cambiano qui il ruolo responsabile del reparto e dell'area "
                                       "(vuoto = come il reparto). Il capo (la persona) si assegna in «Reparti, aree e capi»."),
                    ("Responsabilità del reparto", "ogni reparto con un ruolo responsabile ha la sua mansione "
                                                   "«Responsabilità del reparto <nome>», creata e aggiornata da sola: "
                                                   "serve per scrivere le competenze del responsabile. Chi la ha assegnata è "
                                                   "il capo del reparto (salvo una «mansione del capo» diversa); se togli "
                                                   "il ruolo responsabile la mansione si spegne."),
                    ("Processi", "i processi del Sistema di Gestione con tipo (principale/ausiliario), owner (un ruolo), "
                                 "numero di mansioni e ruoli coinvolti. «Cambia» modifica tipo e owner: serve il motivo e "
                                 "si salva come nuova revisione della scheda processo, la stessa che si vede in Sistema di "
                                 "Gestione → Catalogo processi."),
                    ("Ruoli", "sigla (ACO, IN1, MSM, CAR…, unica), diretto/indiretto, organigramma, persone e mansioni. "
                              "Sigla e diretto/indiretto si cambiano in linea. «accorpa N» indica i ruoli di prima "
                              "confluiti in questo (passa col mouse per vederli)."),
                    ("Da completare", "mansioni senza area, senza processo, senza ruolo o senza mansione di rischio "
                                      "confermata; reparti senza caporeparto o senza ruolo responsabile; ruoli della "
                                      "struttura senza nessuno assegnato."),
                ]),
                ("p", "Nell'editor della mansione (Mansionario → Struttura) ci sono anche «Area» (il reparto segue "
                      "l'area e vince sul reparto scritto sulla macchina), «Processo SGI» e «Abilitazione con validità o "
                      "scadenza». Una mansione nata dalla divisione di un'altra (es. Marcatura → laser, manuale, a "
                      "punti, elettrolitica) lo dice: il livello registrato sulla vecchia è solo un suggerimento, le "
                      "persone si valutano di nuovo."),
                ("p", "Scheda dipendente → scheda «🧭 Ruolo e competenze» (con il numero delle mansioni da assegnare): "
                      "riunisce in un posto solo posizione nella struttura, ruoli operativi e qualifiche professionali "
                      "(prima sparse fra Anagrafica e Formazione). Ruolo e reparto aprono la loro scheda nella Struttura "
                      "organizzativa; ogni mansione ha il semaforo operativa / in addestramento / sospesa; «Competenze e "
                      "lacune» apre la scheda competenze della persona; l'amministrazione vede anche gli «Accessi al "
                      "portale ricevuti dal ruolo». Nel Riepilogo la riga «Ruolo e competenze» riassume ruolo, mansioni, "
                      "operative e da assegnare e porta alla scheda. La vede chi vede il Mansionario e chi gestisce la "
                      "skill matrix. Report: «Excel per persona» nella Struttura organizzativa (o dalla scheda di un "
                      "reparto, solo quel reparto), anche nel Centro report."),
                ("p", "Formazione per mansione lavorativa: dalla scheda della mansione, scheda «Formazione» → «Collega un corso», "
                      "oppure dalla scheda di un corso, «A chi serve questo corso». Si sceglie «Obbligatorio» o «Consigliato» "
                      "(il consigliato resta come proposta, senza scadenze; si cambia con «Rendi obbligatorio/consigliato»). "
                      "La scheda Formazione mostra per ogni corso chi in lista è in regola, quante persone in sessione formativa aspettano quel corso e «↻ Iscrivi chi manca»; nella scheda Persone, sotto il nome, la sessione formativa in corso o la richiesta di assegnazione aperta; in «Cosa manca» (scheda Persone della mansione e scheda persona del Mansionario) "
                      "compaiono i corsi obbligatori non fatti con «↻ Iscrivi», e nella scheda persona anche i consigliati come proposta. Da obbligatorio vale per chi è in lista "
                      "sulla mansione nella skill matrix (anche in addestramento): scadenzario, fabbisogni, candidati del "
                      "corso, onboarding di chi riceve un ruolo con quella mansione e scheda della mansione («Formazione "
                      "obbligatoria per chi fa questa mansione»). Gli altri moduli leggono la struttura: scheda macchina "
                      "(operatori abilitati e copertura), scheda processo del Sistema di gestione (owner ed esecutori), "
                      "piano di audit (proposte di auditati)."),
                ("p", "Accessi dal ruolo: nella scheda laterale di un ruolo d'organigramma l'amministrazione del portale "
                      "usa «Cambia gli accessi che concede» → «Salva accessi» (stesse regole di «Ruoli e permessi»: mai "
                      "ruoli amministratore, mai il ruolo base). Ogni variazione reale degli accessi di una persona "
                      "(assegnazione, chiusura, disattivazione del ruolo, collegamento) è registrata con causa e autore: "
                      "scheda del dipendente → «Variazioni degli accessi dal ruolo», riesame degli accessi → foglio "
                      "«Variazioni da organigramma»."),
                ("p", "Scheda dipendente → «Posizione nella struttura»: ruolo (sigla, diretto/indiretto, principale), "
                      "reparto e area, ruolo responsabile, processi, mansioni svolte con livello e «Mansioni previste dal "
                      "ruolo, non ancora assegnate»: si assegnano una per una scegliendo il livello e «Assegna». Lo stesso "
                      "riquadro c'è nella pratica di onboarding («Assegna (I)», livello in formazione) e la checklist ha "
                      "la voce «Assegnare ruolo, area e mansioni della struttura», che si chiude da sola quando ci sono tutti "
                      "e tre. Accanto a ogni mansione in formazione «Chiedi formazione» apre la richiesta d'ingresso già "
                      "compilata; approvata, chiude la voce «Avviare la formazione sulla mansione»."),
                ("p", "Schede laterali: un clic sul nome di un ruolo, di una mansione o sul pulsante «Scheda» di un "
                      "reparto apre a destra la sua scheda, senza lasciare la pagina. Ruolo: chi lo ricopre (link alla "
                      "scheda del dipendente), mansioni previste, processi di cui è owner, reparti e aree di cui è "
                      "responsabile, chi gli riporta, «Accessi al portale che concede» (i ruoli del portale collegati) e "
                      "nomi precedenti; l'amministrazione ne cambia nome, sigla, diretto/indiretto e «Riporta a» (un giro "
                      "nella gerarchia viene rifiutato). Mansione: ruoli, mansione di rischio (o la proposta da "
                      "confermare), persone con il livello, storia (divisa da, nomi precedenti), link a valutazioni ed "
                      "editor. Reparto: aree con persone e responsabili, macchine, co-responsabili; l'amministrazione lo "
                      "rinomina da qui (aggiorna anche schede, anagrafica, macchine, timbri, pratiche aperte). Esc o un "
                      "clic fuori chiude la scheda; l'indirizzo #scheda-ruolo-N si può condividere."),
                ("p", "Reparto fisico del ruolo: la sezione «Reparto fisico» della scheda di un ruolo dice dove lavora "
                      "chi lo ricopre, che può essere diverso da dove il ruolo riporta (FAIM e FAIO riportano alla Qualità "
                      "ma lavorano nel Controllo). Si sceglie in «Modifica» → «Reparto fisico», fra le aree dei reparti. "
                      "Al salvataggio chi ha il ruolo come principale viene spostato in quell'area, con lo spostamento "
                      "nello storico della scheda; lo stesso succede quando il ruolo diventa il principale di qualcuno "
                      "(scheda dipendente, «Cambio ruolo in blocco»). Le liste e le stampe per reparto leggono la scheda, "
                      "quindi seguono. Chi ha il ruolo solo come secondario resta nel suo reparto. Se qualcuno è stato "
                      "spostato altrove dopo, la sezione lo elenca e il pulsante «Sposta N persone in …» lo riporta lì."),
                ("nota", "Rinominare un ruolo dal catalogo dei ruoli ora riscrive anche il «Ruolo aziendale» delle schede "
                         "e tiene il nome di prima fra i nomi precedenti."),
                ("nota", "Rinominare una mansione di rischio (Impostazioni → Mansioni) è sicuro: il nome di prima resta fra "
                         "i «nomi precedenti» e DPI, visite, schede di sicurezza, formazione e onboarding delle persone "
                         "continuano a trovarla. Rinominare un reparto aggiorna anche macchine, operatori timbri, reparto "
                         "degli utenti, pratiche di onboarding e posizioni aperte. L'approvazione DPI del preposto "
                         "riconosce il ruolo anche se viene rinominato."),
                ("p", "«Da completare» porta dove si risolve: le mansioni si aprono nell'editor (area, processo, ruoli), "
                      "quelle senza mansione di rischio vanno a «Rischi da confermare», i ruoli senza nessuno al "
                      "«Cambio ruoli in blocco» con il ruolo già scelto. Chi gestisce la skill matrix (es. il "
                      "caporeparto) dalla scheda di una mansione può assegnare più persone insieme, cambiarne il "
                      "livello in riga, valutarle e toglierle; dalla scheda di una persona può darle più mansioni "
                      "insieme."),
            ],
        },
        {
            "id": "struttura-revisioni",
            "titolo": "Revisioni della struttura (solo MSM)",
            "blocchi": [
                ("p", "La struttura che si modifica nelle pagine è la bozza. Quando la Qualità la approva, chi ricopre il "
                      "ruolo MSM (Management System Manager) apre «Revisioni», legge le modifiche rispetto alla revisione "
                      "in vigore, scrive il motivo e preme «Emetti la Rev. N». Nessun altro può emetterla, nemmeno "
                      "l'amministratore del portale. Se non è cambiato niente il portale non emette."),
                ("p", "La pagina si chiama «Struttura e revisioni». In alto i dati della revisione in vigore: «Revisione in "
                      "vigore», «Emessa il», «Emessa da», «Modifiche non emesse», «Chi può emettere» e «Stato» («Nessuna "
                      "revisione emessa», «Bozza diversa dalla revisione», «Bozza uguale alla revisione»). Sotto: le "
                      "modifiche non ancora emesse con il modulo per emettere (solo MSM; il pulsante «Emetti la "
                      "revisione» in alto porta lì), «Da completare prima di emettere» con il numero di voci e il link "
                      "alla struttura, le «Pagine collegate» (anche il PDF della revisione in vigore) e l'elenco delle "
                      "revisioni emesse."),
                ("p", "Ogni revisione è una fotografia non modificabile: processi, reparti, aree, ruoli, mansioni con "
                      "competenze richieste e mansioni di rischio. Non contiene nominativi né livelli delle persone. "
                      "Dalla revisione: confronto con un'altra («Confronta con») e «Scarica PDF», il mansionario "
                      "ufficiale da conservare come documento controllato. La pagina della struttura dice in alto quale "
                      "revisione è in vigore e quante modifiche la bozza ha in più."),
            ],
        },
        {
            "id": "struttura-rischi",
            "titolo": "Mansioni di rischio da confermare (HSE)",
            "blocchi": [
                ("p", "Per le mansioni nuove il portale propone la mansione di rischio: impiegati → ADDETTO UFFICI, "
                      "macchine → ADDETTO MACCHINE UTENSILI, magazzino, pulizie, manutenzione, lavaggio, verniciatura, "
                      "prova pressione, liquidi penetranti, ritocchi dal nome, il resto dall'area. La proposta non vale "
                      "per DPI, visite e schede di sicurezza finché HSE (ruoli ESM/ESO, o chi gestisce i requisiti delle "
                      "mansioni di rischio) non la conferma in «Rischi da confermare»."),
                ("passi", [
                    "Cerca per mansione, area o mansione di rischio; spunta le righe giuste (o «seleziona tutte quelle "
                    "visibili») e premi «Conferma le selezionate»: valgono le proposte così come sono.",
                    "Per una riga diversa apri «Correggi»: scegli le mansioni di rischio giuste (anche più d'una) e "
                    "premi «Conferma»; valgono da subito e la proposta si chiude.",
                    "«Scarta la proposta»: non si conferma niente; la mansione resta senza mansione di rischio e "
                    "compare in «Da completare».",
                ]),
                ("nota", "La «Responsabilità del reparto» non riceve proposte: il rischio del caporeparto viene dalle "
                         "mansioni che svolge davvero."),
            ],
        },
        {
            "id": "mansioni-rischio",
            "titolo": "Mansioni di rischio",
            "blocchi": [
                ("p", "Il catalogo «Mansioni di rischio» (Salute e sicurezza → Mansioni e conformità) contiene i gruppi omogenei del "
                      "DVR, con gli stessi nomi usati dal medico competente nell'elenco idoneità (es. «ADDETTO MACCHINE UTENSILI»)."),
                ("def", [
                    ("Requisiti", "per ogni mansione di rischio: DPI, visite del protocollo sanitario, livello di rischio ASR "
                                  "(8, 12 o 16 ore di formazione), revisione e data del DVR. Le schede di sicurezza si collegano "
                                  "dalla scheda del prodotto chimico."),
                    ("Persone", "la mansione di rischio della persona è il campo «Mansione di rischio» della sua scheda. "
                                "Chi l'ha vuota non compare nell'organigramma rischi e non riceve DPI, visite e SDS dovute."),
                    ("Organigramma rischi", "persone raggruppate per mansione di rischio, per RSPP e medico; in testa il numero "
                                            "di dipendenti ancora senza mansione."),
                    ("Visita mancante", "in fondo al catalogo si sceglie cosa succede se alla decorrenza di uno spostamento "
                                        "manca la visita del cambio mansione."),
                ]),
                ("nota", "La mansione lavorativa (la macchina o il processo su cui si lavora) è un'altra cosa: "
                         "si gestisce nel Mansionario."),
            ],
        },
        {
            "id": "mansionario",
            "titolo": "Mansionario",
            "blocchi": [
                ("p", "Organizzazione → Struttura → «Mansionario». La struttura è ruolo → mansione → persone. Una mansione "
                      "è una macchina o un processo: sono le colonne della skill matrix MOD.187."),
                ("p", "La pagina si apre in vista semplice, «Mansioni»: un elenco con «Mansione», «Reparto», «Ruolo», "
                      "«Competenze», «Persone» e «Stato» («Completa», «Senza competenze», «Senza persone», «Da "
                      "guardare»). Clicca una riga: a destra compaiono «Mansione scelta» con i suoi dati, compresi "
                      "«Centro di costo» e «Processo», e «Apri la mansione», le «Competenze richieste» (un clic apre la "
                      "scheda della competenza; il riquadro ha un'altezza fissa e scorre, "
                      "anche con molte competenze) e le «Pagine collegate». Il campo di ricerca cerca mansione, reparto "
                      "o ruolo; i filtri accanto contano le mansioni di ogni stato. «Vista completa», in fondo, apre la "
                      "pagina descritta qui sotto; «Torna alla vista semplice» la richiude. La scelta resta finché non "
                      "esci dal portale. Dai link di un ruolo l'elenco si apre già ristretto alle sue mansioni."),
                ("def", [
                    ("Elenco per ruolo", "la pagina mostra un blocco per ruolo con le sue mansioni; si apre e si chiude "
                                         "cliccando il nome del ruolo («Apri tutti» / «Chiudi tutti» per tutti insieme). "
                                         "Una mansione che serve a più ruoli compare sotto ciascuno. In fondo, in "
                                         "arancione, «Da collegare a un ruolo» raccoglie le mansioni senza ruolo."),
                    ("Cerca e filtri", "la casella «Cerca» trova per nome della mansione, persona, reparto, area, "
                                       "ruolo o mansione di rischio; le tendine filtrano per centro di costo, reparto, area e persona; "
                                       "«Macchine» e «Processi» per tipo. Operativi, «Scoperte», «Uomo solo» e «Carico "
                                       "concentrato» contano solo chi è in forza, come Prospetto e report; «Liste da "
                                       "ripulire» indica le mansioni con persone non più in forza da togliere. I riquadri "
                                       "«Scoperte», «Senza ruolo», "
                                       "«Senza mansione di rischio», «Responsabilità senza titolare», «Uomo solo» e «Con "
                                       "il ruolo, senza mansioni» filtrano (clic di nuovo o «Mostra tutto» per togliere "
                                       "il filtro); «Persone non abilitate» e «In addestramento» aprono le Lacune di "
                                       "competenza. I filtri restano nell'indirizzo: il link si può mandare."),
                    ("Chi ha questo ruolo", "in ogni ruolo, le persone che lo ricoprono (con reparto e area), "
                                            "indipendentemente dalle mansioni. In rosso «nessuna mansione»: hanno il "
                                            "ruolo ma nessuna delle sue mansioni; sotto, in arancione, chi è in lista "
                                            "sulle mansioni del ruolo senza avere il ruolo."),
                    ("Responsabilità", "le «Responsabilità del reparto/dell'area» mostrano il titolare (il capo) "
                                       "invece di operativi e «uomo solo»; «nessun titolare» in rosso se manca."),
                    ("Scheda della mansione", "la barra conta le persone in lista per livello: verde autonomo o esperto, "
                                              "giallo intermedio, grigio in formazione. Il numero grande sono gli operativi "
                                              "(livello pari o sopra la soglia della skill matrix). Dentro un ruolo, prima "
                                              "le mansioni meno coperte."),
                    ("Pagina della mansione", "in testa tipo, reparto, ruoli e mansioni di rischio, poi i contatori "
                                              "abilitati · in addestramento · non abilitati · da valutare. Sotto, tre "
                                              "schede: «Persone», «Competenze richieste» e «Impostazioni» (il pulsante "
                                              "«Modifica» porta a quest'ultima)."),
                    ("Impostazioni", "in testa le pastiglie di completezza (verde = a posto, arancio = manca, con il "
                                     "perché). Sotto quattro sezioni: 1 Identità (nome, tipo e chiave, nomi "
                                     "precedenti), 2 Dove sta nell'organizzazione (ruoli e reparto), 3 Sicurezza "
                                     "(mansioni di rischio), 4 Stato e regole («Mansione attiva» e le regole di calcolo "
                                     "in vigore). Cambiando il nome o spegnendo una mansione con persone in lista compare "
                                     "un avviso prima di salvare."),
                    ("Ruoli", "ruoli sotto cui sta la mansione: di norma uno. Si scelgono in «Impostazioni»."),
                    ("Reparto", "per una macchina è quello dell'asset; per un processo si sceglie in «Impostazioni»."),
                    ("Mansioni di rischio", "quelle che comporta chi la svolge: da lì vengono DPI, visite e schede di "
                                            "sicurezza. Una mansione senza mansione di rischio è segnalata."),
                    ("Persone", "nella scheda «Persone», riquadro «Aggiungi persone alla mansione»: si spuntano una "
                                "o più persone (la ricerca trova anche reparto e area: scritto il reparto, «Seleziona "
                                "tutti» spunta solo quelle visibili), si sceglie il «Livello di partenza» e «Assegna a N "
                                "persone». «Togli» chiede conferma. Ogni modifica resta nello storico delle abilitazioni."),
                    ("Solo chi ha il ruolo", "una mansione si assegna solo a chi ricopre oggi uno dei suoi ruoli: "
                                             "l'elenco «Persone con «ruolo»» mostra solo loro, e la scheda persona "
                                             "offre solo le mansioni dei suoi ruoli. Mansione senza ruolo: «Collega "
                                             "prima un ruolo» (in «Impostazioni»). Persona senza ruolo: prima le si "
                                             "dà il ruolo («Ruoli e mansioni in blocco» o scheda dipendente). Chi è "
                                             "già in lista senza il ruolo resta e si vede in «senza il ruolo»."),
                    ("Livello in riga", "nella tabella delle persone il livello è una tendina: cambiandolo si salva "
                                        "subito, con prima → dopo e autore nello storico delle abilitazioni e nel "
                                        "registro attività. Sulle mansioni con competenze definite il livello sulla "
                                        "mansione si calcola e la tendina non c'è: si cambiano i livelli per competenza."),
                    ("Livelli per competenza", "sulle mansioni con competenze, sotto la tabella delle persone c'è "
                                               "la matrice persone × competenze: ogni cella è una tendina (— = non "
                                               "valutata) che si salva al cambio, con storico della competenza e "
                                               "ricalcolo immediato del livello sulla mansione. Cella gialla = sotto "
                                               "il livello operativo; rossa con «!» = manca il requisito formale (corso, "
                                               "qualifica, MOD.128) e la competenza resta a 0. Il livello è uno solo "
                                               "per persona e competenza: cambia anche sulle altre mansioni."),
                    ("Ricalcolo automatico", "il livello sulla mansione si riallinea da solo quando cambia qualcosa "
                                             "da cui dipende: corso completato o scaduto, qualifica aggiunta, tolta o "
                                             "scaduta, abilitazione MOD.128, competenze richieste (nuova, tolta, "
                                             "requisito), regola di calcolo o soglia. Gira dopo ogni "
                                             "salvataggio e ogni notte (per le scadenze che passano da sole). Ogni "
                                             "cambio è nello storico con fonte «Ricalcolo automatico» e il motivo. "
                                             "Chi è ancora da valutare tiene il livello di partenza, ma se non è "
                                             "abilitato scende sotto la soglia operativa. A mano: comando "
                                             "«ricalcola_livelli_competenze» (prova, poi --applica)."),
                    ("Scheda persona", "dal nome della persona, oppure dal Mansionario con «Mansioni di una "
                                       "persona»: scelta la persona nel filtro, «Apri la persona: mansioni e "
                                       "livelli →». Lì il riquadro «Aggiungi mansioni a …» per dare più "
                                       "mansioni insieme (le responsabilità si danno da «Reparti, aree e capi»), "
                                       "livello in riga, «Togli» e «Storico delle mansioni» (assegnazioni, cambi di "
                                       "livello con chi li ha fatti, rimozioni)."),
                    ("Da valutare", "chi è in lista su una mansione con competenze ma non ha ancora un livello su "
                                    "nessuna di esse: il pulsante «Valuta» è evidenziato. Finché non è valutato non "
                                    "risulta abilitato."),
                    ("Competenze", "ogni mansione ha le sue competenze (es. set-up, programmazione), ciascuna con, "
                                   "se serve, un requisito formale: corso "
                                   "valido, qualifica o patentino valido, abilitazione MOD.128 operativa. Senza il "
                                   "requisito la competenza resta a 0. Nella "
                                   "scheda «Competenze richieste»: «Aggiungi competenza», «Modifica» (si corregge sulla "
                                   "riga, poi «Salva modifiche») e «Togli» (i livelli già registrati restano)."),
                    ("Valuta", "per ogni persona si indica il livello su ogni competenza: 0 non la possiede, 1 base, "
                               "2 autonomo, 3 esperto («—» = non ancora valutata, conta come 0). Vale per tutte le "
                               "mansioni della persona. Sulla mansione conta la competenza più bassa: almeno una a 0 = I, "
                               "a 1 = L, a 2 = U, tutte a 3 = O; si aggiorna da solo anche nella skill matrix."),
                    ("Regole", "Mansionario → «Regole» (amministrazione anagrafica o gestione skill matrix): «Da che "
                               "livello si è operativi» (di base L), «Come si calcola il livello dalle "
                               "competenze» (vale la più bassa) e "
                               "«Operativi minimi per mansione» per il rischio uomo solo (di base 2). «Prova il calcolo» "
                               "mostra l'effetto su un esempio. «Prova» calcola senza salvare cosa cambierebbe: persone "
                               "operative, mansioni senza operativi o a rischio uomo solo, e chi cambia livello o esito. "
                               "«Applica le regole» salva e ricalcola i livelli, con una riga nello storico delle "
                               "abilitazioni. Sono gli stessi valori delle impostazioni della skill matrix. "
                               "Se compare «Regola nuova da applicare» sono ancora in uso le regole di prima (media con "
                               "tetto, operativi da U): guarda la prova e applica."),
                    ("Esito", "Abilitato (livello pari o sopra la soglia, nessuna competenza sotto, requisiti "
                              "presenti) · In addestramento (manca solo livello) · Non abilitato (manca un requisito "
                              "formale: il livello sulla mansione resta "
                              "sotto la soglia, quindi la persona non conta tra gli operativi). Una mansione senza "
                              "competenze usa il livello assegnato a mano."),
                    ("Persona", "cliccando il nome si apre la scheda della persona nel Mansionario: mansioni con esito "
                                "e cosa manca, reparto principale (mansione con il livello più alto, poi la più vecchia) "
                                "e le mansioni di rischio che ne derivano."),
                    ("Lacune di competenza", "elenco di chi non è abilitato e cosa manca, filtrabile ed esportabile in "
                                             "CSV: base per il piano formativo e per il refresh dei caporeparto."),
                    ("Catalogo competenze", "Mansionario → «Catalogo competenze»: ogni competenza una volta sola, con le "
                                            "mansioni che la chiedono e quante persone sono valutate. Stesso nome (senza "
                                            "badare a maiuscole e spazi) = stessa competenza; nel form della mansione il "
                                            "nome si sceglie dai suggerimenti del catalogo. L'amministrazione usa «Rinomina "
                                            "in tutte» (un nome già esistente va unito, non rinominato) e «Unisci» (non "
                                            "se una mansione ha già entrambe le competenze attive: prima togline una). "
                                            "I requisiti formali restano della singola mansione."),
                    ("Scheda della competenza", "clic sul nome di una competenza (nel Catalogo, nella Matrice o nella "
                                                "scheda «Competenze richieste» di una mansione). In alto quattro "
                                                "riquadri dicono dove serve: «Processi», «Reparti», «Centri di costo» "
                                                "(un clic apre «Esplora la struttura» già ristretta) e «Mansioni». "
                                                "«Persone e livello»: quante persone a ogni livello da 0 a 3 (un clic "
                                                "filtra l'elenco), lo stato (La sa fare, Da formare, Da valutare, "
                                                "Manca il requisito) e la data; «Valuta» o «Rivaluta» apre la mansione "
                                                "giusta. «Come si acquisisce»: corso, qualifica o MOD.128 richiesti, "
                                                "chi ne è senza, con «Iscrivi chi manca», e il percorso previsto. "
                                                "«Ultime variazioni»: le ultime 25 valutazioni. I numeri sono gli "
                                                "stessi della "
                                                "scheda mansione: senza requisito il livello resta 0."),
                    ("Cosa manca, cliccabile", "nella scheda persona del Mansionario e nelle «Lacune di "
                                               "competenza» ogni competenza in «Cosa manca» apre la sua scheda. Le "
                                               "Lacune hanno anche «Cosa fare»: «↻ Iscrivi a …» quando manca un corso "
                                               "(crea l'edizione con la persona già iscritta) e «Valuta», che apre la "
                                               "mansione. Nella scheda corso le competenze che lo chiedono portano "
                                               "alla loro scheda."),
                    ("Mansione di rischio ↔ mansioni", "la pagina dei requisiti di una mansione di rischio mostra "
                                                       "«Mansioni che la comportano»: le mansioni del Mansionario che "
                                                       "la indicano, con il loro ruolo. I corsi richiesti si aprono "
                                                       "con un clic."),
                    ("Ruolo ↔ Mansionario", "nel Mansionario ogni ruolo ha «ruolo →» verso il catalogo dei Ruoli; nel "
                                            "catalogo dei Ruoli ogni ruolo elenca le sue mansioni (clic = scheda "
                                            "mansione) e «Mansionario →» riporta al suo gruppo. Anche i ruoli nella "
                                            "testata della mansione e nella scheda competenza portano al gruppo del "
                                            "ruolo nel Mansionario."),
                    ("Livelli già valutati", "una competenza valutata su una mansione compare già con il suo livello "
                                             "sulle altre: non si ricopia niente."),
                    ("Storico delle valutazioni", "ogni cambio di livello su una competenza resta registrato (prima, "
                                                  "dopo, chi, quando): sotto la competenza nella valutazione («Ultima "
                                                  "modifica») e nella scheda della persona nel Mansionario («Storico "
                                                  "delle valutazioni», ultime 40)."),
                    ("Matrice delle competenze", "dal Catalogo, «Matrice delle competenze»: persone in lista × "
                                                 "competenze, il livello di ognuno da 0 a 3, filtro per "
                                                 "reparto ed export Excel. «?» = competenza chiesta da una mansione della "
                                                 "persona e non ancora valutata; «Solo da valutare» mostra solo quelle. "
                                                 "Chi può valutare fa clic sulla casella e sceglie il livello (da "
                                                 "tastiera: frecce e 0, 1, 2, 3); il numero sotto il nome della "
                                                 "competenza valuta insieme tutti quelli che mancano. Il livello sulle "
                                                 "mansioni si ricalcola subito e la riga sopra la tabella dice dove è "
                                                 "cambiato. Una sessione formativa aperta segue il livello nuovo. "
                                                 "«Chiedi formazione», nella finestra della casella o dopo aver "
                                                 "scritto 0, apre la richiesta già compilata; lo stesso collegamento è "
                                                 "nella valutazione e nella scheda della persona nel Mansionario, dove "
                                                 "il livello è sotto quello che serve."),
                    ("Refresh caporeparto", "la qualità, da «Refresh caporeparto» (Scadenzario refresh), avvia il "
                                            "refresh di un reparto con «Avvia refresh»: il caporeparto riceve notifica "
                                            "ed email. Con la campagna aperta compare «Sollecita», che gli manda un "
                                            "promemoria. Le note del caporeparto si leggono sotto la data della campagna."),
                    ("Pagina del refresh", "il caporeparto vede tutte le persone in lista sulle mansioni del reparto, "
                                           "macchine e processi. Per ognuna conferma o cambia il livello, oppure la "
                                           "toglie; dove la mansione ha competenze usa «Valuta competenze» e torna al "
                                           "refresh. Può aggiungere una persona a una mansione del reparto, lasciare una "
                                           "nota per la qualità e chiudere la campagna con «Ho finito»."),
                    ("Coerenza con la mansione di rischio", "in fondo alla pagina del refresh: chi ha in anagrafica "
                                                            "una mansione di rischio diversa da quelle delle mansioni "
                                                            "che svolge, o non ne ha, e le mansioni del reparto senza "
                                                            "mansione di rischio. Serve all'RSPP; si corregge "
                                                            "dall'anagrafica o dalla scheda della mansione."),
                ]),
                ("nota", "Le mansioni di rischio di una persona sono quella scritta in anagrafica (del medico competente) "
                         "più quelle delle mansioni che svolge, più le aggiunte individuali e meno le esclusioni. "
                         "Contano tutte per DPI, visite, formazione e schede di sicurezza: assegnare una persona a una "
                         "mansione le porta subito i suoi obblighi; nessuna mansione toglie quella in anagrafica."),
            ],
        },
        {
            "id": "account",
            "titolo": "Dipendente e account non sono la stessa cosa",
            "blocchi": [
                ("ul", [
                    "Il dipendente è la scheda HR (anagrafica). L'account è l'utente con cui si entra nel portale.",
                    "I due vanno collegati: senza collegamento la persona non vede i propri dati (ferie, DPI, formazione).",
                    "L'email di notifica in anagrafica è quella a cui arrivano le mail del portale: può essere diversa dall'email di accesso.",
                    "Scheda › tab Anagrafica › «Account e accessi»: fase della persona (In ingresso, In uscita, Cessato, In forza), "
                    "un pallino per sistema (Portale HUB, Microsoft 365, Active Directory, VPN, Badge presenze) e «Da fare "
                    "all'ingresso» / «Da fare all'uscita». Rosso = attivo dopo la cessazione; giallo = da disattivare all'uscita, "
                    "disabilitato con la persona in forza, senza MFA, fermo da più di 60 giorni o titolare da confermare; "
                    "grigio = nessun account. I sistemi del SOC li vede solo chi vede il Security Center.",
                ]),
            ],
        },
        {
            "id": "comandi",
            "titolo": "Comandi utili (sul server)",
            "blocchi": [
                ("def", [
                    ("normalizza_nomi_dipendenti", "riscrive i nomi nel formato COGNOME NOME maiuscolo."),
                    ("allinea_mansioni_mpq", "assegnazione e livello sulle mansioni collegate ai ruoli dei processi "
                                             "MOD.128 (gira già dopo i salvataggi e la notte). --dry-run elenca i "
                                             "cambi senza scrivere."),
                    ("mpq_avviso_qualifiche", "manda subito la mail MOD.128 delle persone e macchine da sistemare "
                                              "(la stessa del lunedì). --dry-run per vedere l'elenco senza mandare, "
                                              "--recipients a@x.it b@x.it per provarla su altri indirizzi."),
                    ("pulisci_scadenze_hr", "ricalcola le scadenze di formazione e visite."),
                    ("report_mansioni_catalogo", "sola lettura: per ogni mansione scritta nelle schede dice se "
                                                 "corrisponde al catalogo (esatta, per nome, simile, assente). "
                                                 "--report file.csv per l'elenco. Da guardare prima di collegare "
                                                 "le mansioni al catalogo."),
                    ("cleanup_expired_documents", "documenti dei cessati oltre la conservazione: in prova di default, "
                                                  "--apply per cancellare. Il report settimanale in Monitoraggio dice "
                                                  "quanti sono."),
                    ("report_ruoli_disallineati", "elenca i ruoli diversi tra anagrafica e account."),
                    ("collega_audit_oggetti", "aggancia al record le modifiche automatiche registrate prima del "
                                              "27/10/2026, così compaiono negli storici di mansioni, ruoli e asset. "
                                              "--dry-run per contarle, --app anagrafica per limitarlo a un modulo. Si "
                                              "lancia una volta dopo il deploy; i sigilli dell'audit restano validi."),
                    ("importa_mansioni_idoneita", "assegna la mansione di rischio ai dipendenti che non l'hanno, dall'elenco "
                                                  "idoneità del medico (codice fiscale e «MANSIONE DI RISCHIO»). In prova di "
                                                  "default, --commit per scrivere."),
                    ("ricalcola_livelli_competenze", "riallinea il livello sulle mansioni con competenze (requisiti, "
                                                     "regole, scadenze). Gira già da solo dopo ogni salvataggio e "
                                                     "ogni notte; a mano serve dopo il deploy o per controllo. In "
                                                     "prova elenca i cambi, --applica per scrivere, --legacy-id per "
                                                     "una persona."),
                    ("proponi_mansioni_rischio", "collega a ogni mansione del Mansionario ancora senza mansione di "
                                                 "rischio quella più frequente tra le persone in lista (almeno metà di "
                                                 "loro, a pari merito niente). Da lanciare dopo importa_mansioni_idoneita. "
                                                 "In prova di default, --commit per scrivere, --report file.csv per "
                                                 "l'elenco completo; le mansioni rimaste senza si collegano a mano."),
                    ("carica_struttura_v8", "carica la struttura della Qualità (MEGA SKILL MATRIX v8): reparti e aree "
                                            "(rinomine, aree che confluiscono con le persone), area delle persone che "
                                            "non ce l'hanno ricavata dal ruolo di oggi, ruoli con sigla (rinomine e "
                                            "accorpamenti: storico chiuso ieri, permessi e collegamenti al ruolo nuovo, "
                                            "nessuno perde accessi), processi con owner, mansioni (rinomine, nuove, "
                                            "divisioni), responsabilità di reparto, rischi proposti. In prova di "
                                            "default (rapporto riga per riga, nulla salvato), --applica per scrivere, "
                                            "--solo-da-decidere per i soli punti da guardare, --senza-aree-persone. "
                                            "Si può rilanciare: un secondo giro non cambia niente."),
                ]),
                ("p", "Prima di ogni comando che scrive, lancialo in prova (--dry-run) se l'opzione esiste."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Nella lista per reparto una persona esce nel reparto a cui riporta il suo ruolo e non dove lavora",
            "perche": "le liste per reparto leggono il reparto della scheda del dipendente. Se il ruolo riporta a un "
                      "altro reparto (es. FAIM sotto la Qualità) e la scheda è stata compilata da lì, la persona esce lì.",
            "fare": [
                "Struttura organizzativa → apri la scheda del ruolo → «Modifica» → «Reparto fisico»: scegli dove lavora davvero e «Salva».",
                "Chi ha il ruolo come principale viene spostato; se la sezione «Reparto fisico» elenca ancora qualcuno, premi «Sposta N persone in …».",
            ],
        },
        {
            "sintomo": "Ho registrato un completamento senza edizione sulla persona sbagliata",
            "perche": "con «Registra completamento senza edizione» il completamento non ha un'edizione, quindi non "
                      "compare tra gli iscritti di nessuna edizione.",
            "fare": [
                "Apri il corso: nella tabella delle persone premi «Annulla compl.» sulla riga sbagliata e scrivi il motivo.",
                "Poi registra il completamento sulla persona giusta con «Registra completamento senza sessione».",
            ],
        },
        {
            "sintomo": "Una persona ha due completamenti dello stesso corso nella stessa data",
            "perche": "il corso è stato registrato con «Registra completamento senza edizione» e poi anche chiudendo "
                      "un'edizione. Ora, a parità di data, la chiusura collega all'edizione il completamento già "
                      "registrato; restano solo i doppioni nati prima.",
            "fare": [
                "Apri il corso: nella tabella delle persone premi «Annulla doppione» sulla riga e scrivi il motivo.",
                "Resta valido il completamento dell'edizione, con ore e presenze.",
            ],
        },
        {
            "sintomo": "Trascinando una mail da Outlook nel riquadro «Documenti e mail» non succede nulla",
            "perche": "alcune versioni di Outlook (il nuovo Outlook, Outlook sul web) non passano la mail al browser "
                      "come file.",
            "fare": [
                "In Outlook: File › Salva con nome (formato .msg), poi trascina il file salvato nel riquadro.",
                "Oppure trascina la mail sul desktop e da lì nel riquadro.",
            ],
        },
        {
            "sintomo": "Non vedo la scheda «L.68/99» né la categoria protetta del candidato",
            "perche": "servono sia il Recruiting sia il permesso «Recruiting - Categorie protette L.68/99».",
            "fare": [
                "Chiedi all'amministratore di abilitare il permesso al tuo ruolo in Admin portale › ACL canonico.",
            ],
        },
        {
            "sintomo": "Non arrivano i promemoria delle sessioni formative",
            "perche": "il promemoria parte ogni mattina alle 07:35 solo se la sua pianificazione esiste, e avvisa solo "
                      "per competenze oltre la fine prevista o sessioni ferme oltre la soglia.",
            "fare": [
                "Impostazioni Skill Matrix: «Sessione formativa ferma (giorni)» non deve essere 0 (0 lo spegne).",
                "Controlla che la riga abbia una «Fine prevista»: senza, la competenza non risulta in ritardo.",
                "Chiedi all'amministratore di verificare la pianificazione «sessioni_formative_promemoria» (dopo un "
                "aggiornamento si ricrea con setup_q_schedules).",
            ],
        },
        {
            "sintomo": "Non trovo un corso cercando il codice",
            "perche": "ci sono filtri attivi (Tipo, Come si fa, Piano…) e la ricerca cerca solo dentro quei filtri.",
            "fare": [
                "Nella riga «Filtri attivi» usa la pastiglia «… in tutti i corsi» oppure la × sui filtri.",
                "Con il codice esatto del corso o dell'edizione premi Invio: si apre direttamente la scheda del corso.",
            ],
        },
        {
            "sintomo": "Dopo l'import dei dipendenti mancano titolo di studio o patente",
            "perche": "l'import da Excel (import_dipendenti_xlsx) legge il titolo dalle colonne «Titolo di studio» o «grado-di-istruzione» (una laurea senza tipo diventa «Laurea (tipo da precisare)») e la patente solo dalla colonna «Patente di guida B» (conta il Sì). Il report finale, anche in prova (--dry-run), elenca le colonne del file non lette e i valori non riconosciuti. Le schede da completare si trovano col riquadro «Dati incompleti» dell'elenco dipendenti.",
            "fare": [
                "Riquadro «Dati incompleti» dell'elenco dipendenti: completa a mano titolo, indirizzo o patente nella scheda.",
                "Per le lauree «tipo da precisare» scegli triennale o magistrale nella scheda della persona.",
            ],
        },
        {
            "sintomo": "La mail «Formazione del giorno» non arriva",
            "perche": "nei giorni non lavorativi (calendario di Assenze) non parte, e il lunedì riassume dal venerdì; con l'elenco destinatari del flusso vuoto non parte mai (nessun ripiego sugli amministratori).",
            "fare": [
                "Automazioni › Task pianificati › «Formazione del giorno» › Modifica: aggiungi i destinatari dell'amministrazione.",
                "Se manca una persona dell'aula: il corso deve avere «Presenze in aula nel riepilogo per l'amministrazione» e la presenza segnata nel registro.",
            ],
        },
        {
            "sintomo": "«Pubblica e invia» è spento nella lezione online della sessione",
            "perche": "manca qualcosa: slide, domande, una domanda senza risposta giusta o con meno di due risposte, iscritti, oppure la scadenza è prima della data di apertura. L'elenco è nel riquadro giallo.",
            "fare": ["Sistema quanto indicato nel passo «Slide» o «Test finale», poi torna a «Iscritti e scadenza»."],
        },
        {
            "sintomo": "Un iscritto dice che la lezione online «non si apre»",
            "perche": "la lezione non è pubblicata o è sospesa, non è ancora la data di apertura, la scadenza è passata, oppure il suo utente non è collegato alla sua scheda (il portale non sa chi è).",
            "fare": [
                "Pagina della sessione → riquadro «Lezione online»: controlla stato e date; sposta la scadenza da «Date e iscritti».",
                "Se il riquadro dice «nessun contatto» per quella persona, collega l'utente alla scheda o dagli il link a voce.",
            ],
        },
        {
            "sintomo": "Un quiz dal link aperto resta «Da abbinare»",
            "perche": "il nome scritto non corrisponde a nessun dipendente attivo, oppure a più di uno (omonimi). Si abbina a mano dal riquadro «Link aperto» della pagina del corso; finché non è abbinato il corso non va sulla scheda.",
            "fare": ["Pagina del corso → «Link aperto» → «Abbina» sulla riga, scegli il dipendente e conferma."],
        },
        {
            "sintomo": "Il link aperto risponde «pagina non trovata»",
            "perche": "il link è spento, scaduto o rigenerato (vale solo l'ultimo), oppure il corso è tornato in bozza. Controlla il riquadro «Link aperto» nella pagina del corso.",
            "fare": ["Pubblica il corso o premi «Attiva il link aperto»; dopo «Nuovo link» ristampa il QR."],
        },
        {
            "sintomo": "Nella scheda dipendente «Ticket aperti» o «Ticket totali» sono cambiati",
            "perche": "prima erano cercati con l'identificativo sbagliato e potevano essere quelli di un'altra persona; ora sono i ticket chiesti da quella persona.",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
                "Il link compare solo a chi può aprire Gestione ticket (IT e manutenzione) o l'inventario asset.",
            ],
        },
        {
            "sintomo": "Una persona risulta «Incompleta» sul processo ma il corso l'ha fatto",
            "perche": "il requisito persona legge l'ultima frequenza registrata in Formazione per quel corso; se il "
                      "corso è un altro (o non è stato chiuso con presenze) non la trova. Con una frequenza del "
                      "processo più corta della validità del corso la scadenza è anticipata, qui e nello scadenzario "
                      "della Formazione.",
            "fare": [
                "Controlla in Formazione che la frequenza sia registrata sul corso indicato nel requisito.",
                "Verifica che il requisito valga per i ruoli della persona (Modifica abilitazione → Ruoli del processo).",
            ],
        },
        {
            "sintomo": "Una macchina qualificata è passata a «Da valutare» senza che nessuno l'abbia toccata in MOD.128",
            "perche": "è stato chiuso un intervento correttivo o da ticket su quell'asset, oppure l'asset è stato messo in "
                      "riparazione (MT CN 07 §6, MT CN 69 §9).",
            "fare": [
                "Apri la scheda della macchina: il motivo dice quale intervento. «Non incide» la riporta qualificata, "
                "«Serve la riqualifica» la sospende fino a una verifica conforme.",
            ],
        },
        {
            "sintomo": "«Prova adesso» (acquisizione scansioni o referti) dice «Lettura avviata» ma non si vede subito l'esito",
            "perche": "la lettura della cartella gira in background, non nella pagina: con molti file o una cartella di rete lenta "
                      "terrebbe ferma la pagina per minuti.",
            "fare": [
                "Ricarica la pagina dopo qualche secondo: l'esito compare in «Ultimo passaggio».",
                "«Un passaggio sulla cartella è già in corso» vuol dire che il giro automatico stava già leggendo: aspetta il suo esito.",
                "«rimandati al prossimo giro»: un giro dura al massimo un minuto e mezzo, i file restanti li legge il giro dopo. "
                "Un file già letto non si rilegge; un PDF di referti letto a metà resta nella cartella finché non sono lette tutte le pagine.",
                "Se l'esito non cambia mai, controlla che il servizio django-q (qcluster) sia attivo.",
            ],
        },
        {
            "sintomo": 'Lo scadenzario o la dashboard mostrano meno persone a un capo',
            "fare": [
                "Scadenzario, «Cose da gestire», badge della subnav e riquadri formazione contano solo le persone che il ruolo vede (propri, team o tutti), come l'elenco dipendenti.",
                'I badge si aggiornano appena si salva un dato; gli adempimenti del cambio mansione si chiudono appena il requisito è soddisfatto, senza aspettare la notte.',
                '«Senza visita» conta solo chi ricopre oggi un ruolo che richiede la visita.',
            ],
        },
        {
            "sintomo": "Lo storico di una mansione o di un ruolo è vuoto, ma la voce è stata modificata",
            "perche": "le modifiche registrate prima del 27/10/2026 non erano agganciate al record, oppure il cambio è "
                      "avvenuto fuori dal portale (import, scrittura diretta in tabella).",
            "fare": [
                "Sul server: python manage.py collega_audit_oggetti --app anagrafica (prima con --dry-run).",
                "Se ancora vuoto, cerca nel registro generale: Amministrazione → Audit, modulo anagrafica.",
            ],
        },
        {
            "sintomo": "«Emetti la revisione» non c'è o dice che solo l'MSM può emetterla",
            "perche": "la revisione della struttura la emette solo chi ricopre oggi il ruolo con sigla MSM.",
            "fare": [
                "Struttura organizzativa → «Ruoli»: controlla che il ruolo MSM abbia la sigla MSM e la persona giusta.",
                "Assegna il ruolo alla persona dalla sua scheda (o con «Cambio ruoli in blocco»), poi riprova.",
            ],
        },
        {
            "sintomo": "Nella scheda dipendente non compaiono «Mansioni previste dal ruolo»",
            "perche": "la persona non ha un ruolo della struttura, oppure le mansioni del suo ruolo sono di un'altra "
                      "area, oppure le ha già tutte.",
            "fare": [
                "Controlla in «Posizione nella struttura» ruolo e area (se c'è «area da indicare», assegnala con uno "
                "spostamento).",
                "In Struttura organizzativa verifica che le mansioni dell'area abbiano quel ruolo.",
            ],
        },
        {
            "sintomo": "Una persona entra nel portale ma non vede i suoi dati",
            "perche": "il suo account non è collegato alla sua scheda anagrafica.",
            "fare": [
                "Apri la scheda del dipendente in Anagrafica.",
                "Nella parte account collega l'utente del portale (cerca per nome utente o email).",
                "Fai uscire e rientrare la persona.",
            ],
        },
        {
            "sintomo": "Le mail del portale non arrivano a una persona",
            "fare": [
                "Controlla nella scheda l'«email di notifica».",
                "Amministrazione → «Log notifiche»: verifica se la notifica è partita e a quale indirizzo.",
            ],
        },
        {
            "sintomo": "Una persona non riceve le schede di sicurezza o non compare nell'organigramma rischi",
            "perche": "la sua scheda non ha la mansione di rischio, o il nome non coincide con una voce del catalogo.",
            "fare": [
                "Apri la scheda: il campo «Mansione di rischio» deve avere un valore del catalogo «Mansioni di rischio».",
                "Per molti dipendenti insieme usa il comando importa_mansioni_idoneita (prima in prova).",
            ],
        },
        {
            "sintomo": "Due colleghi con lo stesso nome compaiono come una persona sola",
            "perche": "nessuna delle due schede ha codice fiscale o matricola, quindi il portale non li distingue.",
            "fare": [
                "Inserisci il codice fiscale (scheda → Anagrafica civile) o la matricola in entrambe le schede.",
                "Ricarica la pagina: con codici diversi restano due persone.",
            ],
        },
        {
            "sintomo": "Nella scheda il codice fiscale è coperto da asterischi o non si può modificare",
            "perche": "il codice fiscale è un dato HR riservato: per intero e modificabile solo con il permesso sui dati HR riservati.",
            "fare": [
                "Il codice fiscale è nella card «🪪 Anagrafica civile» (scheda Anagrafica), primo campo; senza permesso HR "
                "si vedono solo i primi 4 caratteri.",
                "Chi ha il permesso HR lo modifica da «✏ Modifica» della stessa card; banca, IBAN e categorie protette "
                "restano in «🔒 Dati riservati HR» (scheda Contratto). I due moduli salvano solo i propri campi.",
            ],
        },
        {
            "sintomo": "La scadenza di una visita non è quella scritta dal medico",
            "fare": [
                "Apri la visita → «Modifica visita» e scrivi la data in «Richiamo indicato dal medico».",
                "Salva: da quel momento la scadenza è quella, anche dopo il ricalcolo notturno.",
            ],
        },
        {
            "sintomo": "Scadenze di formazione o visite sbagliate",
            "fare": [
                "Controlla la mansione di rischio e i ruoli della persona: le scadenze dovute dipendono da lì.",
                "Lancia pulisci_scadenze_hr dal terminale del Setup Wizard.",
            ],
        },
    ],
}
