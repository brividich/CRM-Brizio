GUIDA = {
    "slug": "amministrazione",
    "titolo": "Amministrazione del portale",
    "area": "Amministrazione del portale",
    "sintesi": "Utenti, permessi, menu, notifiche, monitoraggio e strumenti per chi amministra il portale.",
    "parole": "amministrazione admin utenti permessi accessi ruoli menu monitoring backup database",
    "url": "admin_portale:index",
    "prefissi": ("/admin-portale/",),
    "dettaglio": [
        ("Guida Accessi", "admin_portale:accessi", "?guida=1"),
        ("Guida Ruoli e permessi", "admin_portale:ruoli_portale", "?tab=guida"),
        ("Guida Centro report", "admin_portale:centro_report", "?tab=guida"),
        ("Guida Postazioni condivise", "admin_portale:postazioni_condivise", "?guida=1"),
        ("Guida Accessi bloccati", "admin_portale:accessi_bloccati", "?guida=1"),
    ],
    "uso": [
        {
            "id": "cosa",
            "titolo": "A cosa serve",
            "blocchi": [
                ("p", "L'Amministrazione è riservata a chi gestisce il portale. Chi usa solo i moduli non ne ha bisogno: "
                      "se vedi «Accesso negato» qui, è normale."),
            ],
        },
    ],
    "admin": [
        {
            "id": "mappa",
            "titolo": "Dove si trova cosa",
            "blocchi": [
                ("def", [
                    ("Utenti", "elenco account, disattivazione, impersonazione («vedi come»), import da Active Directory (Import Utenti LDAP). "
                               "Chi ha prove di lettura (procedure, quiz, schede di sicurezza) non si elimina: si disattiva, così le prove restano. "
                               "Con «Ruoli e permessi» acceso la colonna «Ruolo del portale» mostra i ruoli che decidono davvero (il primo comanda; «· organigramma» se arriva dall'organigramma): clic per assegnarli. Il vecchio ruolo («Ruolo storico») non decide più i permessi."),
                    ("Accessi", "i permessi di pagina per gruppo, ruolo o singola persona. Ha la sua guida."),
                    ("Ruoli e permessi", "un ruolo solo per persona, quello in azienda: i ruoli del portale sono gli accessi che concede e si vedono come «Ruolo in azienda · accessi» (a mano = eccezione). Il sistema unico: matrice ruolo × modulo × azione; le impostazioni di ogni modulo (configurazione, cataloghi) hanno una sotto-riga loro, «↳ Impostazioni del modulo», separata da «Chiudere / gestire»: chi gestisce un modulo non ne vede le impostazioni se non gliele dai; sotto ogni modulo «↳ Pagina per pagina» elenca ogni permesso di pagina del modulo, come nel vecchio elenco dei permessi, e per il ruolo lo lascia alla matrice («Segue la matrice») o lo forza («Sì, sempre» / «No, mai»), eccezione che resta anche ai salvataggi successivi; il campo «Cerca un modulo, una pagina o il suo percorso» sopra la matrice trova la riga del permesso: si scrive il percorso che segue l'indirizzo del portale (es. assenze/calendario, anche con l'id di una scheda o incollando l'indirizzo intero) e restano il modulo e le sue righe, con la pagina esatta e quelle che contengono quel percorso; in cima alla matrice «Chi ha il ruolo … oggi» elenca le persone che lo hanno, a mano (con nota e scadenza) o dall'organigramma (con il ruolo d'organigramma che lo dà). Un ruolo si può collegare ai ruoli dell'organigramma: chi li ricopre lo riceve da solo (si cambia anche dalla scheda del ruolo nella Struttura organizzativa) e ogni accesso ricevuto o perso così finisce nel registro della persona e nel foglio «Variazioni da organigramma» del riesame degli accessi. Eccezioni sulla persona (scheda «Persone», riquadro sotto i ruoli): a una sola persona si toglie un'azione («Negato») o la si restringe («Al massimo i propri» / «propri e del team») anche se il suo ruolo, pure dall'organigramma, la concede; motivo obbligatorio, solo in meno, mai in più; le pagine aperte solo da quell'azione le vengono chiuse; nel registro, in «Cosa vede questa persona» e nel foglio «Eccezioni sulla persona» del riesame. Scheda «Per modulo», «Chi può aprirla» sotto ogni pagina: le persone che la aprono oggi, perché e da dove (secondario e ad interim indicati). Ogni ruolo pronto concede già login, home/dashboard, profilo, notifiche e notizie. Il ruolo base «Operatore» vale solo per chi non ha altri ruoli: chi ne ha uno prende solo la colonna del suo ruolo, dove ogni ruolo nuovo trova già copiate le caselle «sì» di Operatore (nota «dal ruolo base», contano per ultime); per togliergliele si svuotano nella colonna del ruolo. Proprietà del ruolo «Nessun avviso di scadenza» (proprietà del ruolo, es. per la Direzione): chi ha il ruolo, anche dall'organigramma, vede le scadenze come dicono i permessi ma non riceve mail di promemoria e riepilogo (scadenze generiche, visite, formazione, DPI, manutenzioni, PART 145, RENTRI, certificazioni e audit esterni, specifiche, report settimanale), notifiche di scadenza nel portale, «Le mie scadenze» in home, riepilogo mattutino né calendario Outlook delle scadenze; se era l'unico destinatario la mail non parte e resta in «Mail inviate» come non inviata. Restano le scadenze che un collega gli assegna con «→ Assegna», le attività, le approvazioni, le prese visione e gli avvisi SOC. Ha la sua guida."),
                    ("Accessi negati", "ogni «Accesso negato» ricevuto dagli utenti, con «Consenti» / «Non consentire»."),
                    ("Accessi bloccati", "chi ha il login bloccato dopo 5 password sbagliate (per un'ora, stesso nome utente e IP), con «Sblocca» e «Azzera errori». "
                                         "Per ogni riga: persona, account AD o password del portale, ultimo accesso; «Account AD, mai entrato» = quasi sempre manca il gruppo AD ammesso al portale. Ha la sua guida."),
                    ("Menu del portale", "la barra in alto, le categorie (tendine), le voci e chi le vede (vecchio nome: Navigation Builder). Ha la sua sezione qui sotto."),
                    ("Branding", "logo, favicon, nome e colori."),
                    ("Documenti & Collegamenti", "le risorse della home (stanza «Sapere»): categorie, documenti, collegamenti e scorciatoie, "
                                                 "con immagine di copertina, ruoli che le vedono, revisione periodica, aperture e stato per l'Assistente AI. Ha la sua sezione qui sotto."),
                    ("Cataloghi Sapere", "raccolte di guide, risorse e collegamenti con copertina, mostrate nella stanza «Sapere». Ha la sua sezione qui sotto."),
                    ("Postazioni condivise", "PC usati a turno con un solo account (es. «zeiss»): un PC per riga (dal registro asset), chi può usarlo, PIN. L'operatore sceglie il proprio nome e digita il PIN. Ha la sua guida."),
                    ("Gestione notifiche / Log notifiche", "accendere o spegnere categorie di notifica e l'avviso per mail «Avvisa l'utente quando viene impersonato»; vedere cosa è partito e a chi."),
                    ("Centro report", "tutti i report del portale per modulo (catalogo), chi ha scaricato quale file e con quali filtri "
                                      "(registro, con impronta SHA-256, senza conservare il file) e i profili di layout dei PDF. Ha la sua guida."),
                    ("Audit / Attività utenti", "chi ha fatto cosa, con export. Il filtro «Chi» parte da «Persone»: "
                                                "«Processi automatici» mostra le righe scritte da task, raccoglitori e comandi "
                                                "(la gran parte del registro), «Tutte le voci» le unisce. Nella colonna Utente "
                                                "«Processo automatico» = nessuna persona dietro; «Non autenticato» = richiesta senza login "
                                                "(es. login fallito)."),
                    ("Monitoring", "Centrale di comando, salute degli schedule, segnalazioni degli utenti, «Backup e ripristino»."),
                    ("Hub", "moduli accesi/spenti, database (statistiche, backup), Schema DB, guide."),
                    ("Crea Release", "pacchetto di rilascio (per lo sviluppo). La console esegue solo i comandi dell'elenco, non testo libero."),
                ]),
            ],
        },
        {
            "id": "menu-portale",
            "titolo": "Menu del portale: la barra in alto, le tendine e chi vede cosa",
            "blocchi": [
                ("p", "Amministrazione → «Menu del portale». In alto la barra del portale com'è: le categorie (Per me, Produzione, Persone, Qualità, IT…) "
                      "sono le tendine, le altre voci stanno da sole. Sotto, a sinistra, cosa c'è in ogni tendina, con i sottogruppi "
                      "(es. «Da fare», «Richieste») e le sottovoci; a destra la scheda di quello che hai scelto. "
                      "Chi vede una voce non si sceglie qui: la vede chi può aprire la pagina a cui porta, e si cambia in «Ruoli e permessi». "
                      "Fanno eccezione i link esterni: vedi «Link esterni»."),
                ("p", "Quello che cambi qui vale anche per la stanza «Moduli» della home, che mostra le stesse voci nello stesso ordine: "
                      "non c'è un secondo elenco da aggiornare. Dalla home ci arrivi con «⚙ Gestisci menu e moduli»."),
                ("def", [
                    ("Guarda il menu come", "«Tutti (amministratore)» mostra tutte le voci; il ruolo base (es. «Operatore (senza altri ruoli)») e «Un altro ruolo…» "
                                            "mostrano il menu di una persona con quel ruolo; «una persona…» mostra il menu vero di quella persona. "
                                            "La barra in alto mostra solo le tendine che vede; a sinistra le voci che non vede diventano tratteggiate "
                                            "con «non la vede» e ogni categoria dice quante ne vede (es. «2 di 3»)."),
                    ("Categorie", "clicca una tendina nella barra (o il suo titolo a sinistra): la scheda dice chi la vede, mostra come si apre "
                                  "(«Così si apre la tendina»: colonne dei sottogruppi, icona e descrizione delle voci, colonne «Dentro …») "
                                  "e permette di cambiarle nome e icona. «+ Nuova categoria» la aggiunge in fondo alla barra; compare quando ci sposti "
                                  "almeno una voce. «Elimina la categoria» funziona solo se è vuota."),
                    ("Sottovoci", "sono la barra che compare dentro le pagine di una voce (es. Anagrafica → Dipendenti, Ex dipendenti). "
                                  "Se una sottovoce sta in pagine che nessuna voce del menu apre, finisce in «Sottovoci senza voce nel menu»."),
                    ("La scheda della voce", "in alto dice dove sta (es. «Nella tendina «Per me» › Richieste») e in una frase chi la vede e perché."),
                    ("Da sistemare", "le voci con un problema. «È rimasta legata al vecchio menu»: «Sistema da solo» la fa seguire la pagina. "
                                     "«Nessun ruolo può aprire la pagina»: la vedono solo gli amministratori, si dà l'accesso in «Ruoli e permessi». "
                                     "«Non è legata a una pagina protetta»: con «Ruoli e permessi» acceso la vedono solo gli amministratori."),
                    ("Cosa vuoi fare", "cambia il nome (per i moduli il nome si cambia in Branding); «In quale categoria» la sposta in un'altra tendina "
                                       "o da sola nella barra, con il «Sottogruppo nella tendina»; per una sottovoce «Sotto quale voce»; "
                                       "«Pagina a cui porta» (una pagina del portale dall'elenco o un indirizzo esterno https://…), «Apri in una nuova scheda», "
                                       "«Descrizione sotto il nome» (la riga piccola nella tendina; vuota = solo il nome), "
                                       "cambia l'icona, «Nascondila solo a …» (dopo aver scelto una persona in alto), «Apri la pagina». "
                                       "Sotto, «Anteprima della tendina» si aggiorna mentre scrivi (la voce in modifica è tratteggiata). Poi «Salva»."),
                    ("Scorciatoie «Dentro …»", "nella scheda di una voce della barra, «Scorciatoie nella tendina»: nome e pagina del portale "
                                               "(es. Anagrafica → Elenco dipendenti, Organigramma, Formazione, Scadenzario HR), con ↑ ↓ per l'ordine e il cestino per toglierle, "
                                               "al massimo 8. Compaiono nella colonna grigia «Dentro <voce>» a destra della tendina, solo se la voce sta in una tendina: "
                                               "la colonna è una sola e cambia con la voce su cui passi col mouse (all'apertura mostra quella della pagina in cui sei, "
                                               "altrimenti la prima che ne ha); una voce senza scorciatoie mostra solo «Apri <voce>». Ognuno vede solo quelle che può aprire, "
                                               "solo pagine del portale, niente indirizzi esterni."),
                    ("Proponi scorciatoie", "pulsante in alto: riempie le scorciatoie «Dentro …» delle voci che non ne hanno ancora "
                                            "(es. DPI → Il mio storico, Gestione richieste, Banco consegne, Magazzino, Report), con i nomi dei menu dei moduli. "
                                            "Le voci già compilate restano come sono; prima si salva da solo un'istantanea «Prima di «Proponi scorciatoie»». "
                                            "Poi le correggi nella scheda di ogni voce."),
                    ("Istantanee del menu", "riquadro sotto il titolo: «Salva istantanea» (con una nota) fa una foto di barra, tendine, categorie, "
                                            "scorciatoie e ruoli; l'elenco mostra le ultime 15. «Ripristina» riporta il menu com'era: prima salva da solo "
                                            "una foto di com'è adesso, quindi si torna sempre indietro. Le voci nate dopo la foto non si cancellano, si tolgono "
                                            "dal menu; le scelte personali sul menu restano."),
                    ("Da completare", "pallino vuoto a sinistra e riquadro tratteggiato nella scheda: la voce sta in una tendina ma le manca l'icona o la descrizione."),
                    ("Link esterni", "una voce che porta a un sito esterno (https://…) senza permesso la vedono tutti. Per limitarla, nella sua scheda "
                                     "«Chi vede il link esterno» scegli un permesso: la vede chi ha quel permesso in «Ruoli e permessi» "
                                     "(gli amministratori sempre). Si scelgono solo permessi che proteggono una pagina del portale."),
                    ("Nel menu / Tolta dal menu", "toglie o rimette la voce per tutti, subito."),
                    ("Riordinare", "nella barra in alto trascina una tendina o una voce per cambiare l'ordine della barra; a sinistra trascina una voce "
                                   "sopra un'altra della stessa tendina (o tra le sottovoci della stessa voce). L'ordine si salva da solo. "
                                   "I sottogruppi seguono l'ordine: voci vicine con lo stesso sottogruppo stanno insieme."),
                    ("Aggiungi una voce", "nome, descrizione, icona, categoria (o da sola nella barra) e pagina (scegli dall'elenco o scrivi un indirizzo https://…). "
                                          "I link a siti esterni li vedono tutti."),
                    ("Strumenti avanzati", "la vecchia pagina con i campi tecnici, gli snapshot, i redirect legacy e l'import dal vecchio menu."),
                ]),
                ("p", "Il menu delle persone si aggiorna entro 5 minuti."),
            ],
        },
        {
            "id": "permesso",
            "titolo": "Dare un permesso a una persona (il caso più frequente)",
            "blocchi": [
                ("passi", [
                    "Chiedi alla persona il nome della pagina bloccata, oppure apri «Accessi negati»: trovi la riga con persona, pagina e motivo.",
                    "Decidi se il permesso vale per tutto il suo ruolo o solo per lei. Con «Ruoli e permessi» attivo, «il ruolo» è il ruolo del portale che comanda per la persona (quello con ordine più alto), non il ruolo del gestionale. Se la persona ha solo il ruolo base, è proposta «Solo …»: consentire al ruolo base apre la pagina a tutti.",
                    "Clicca «Consenti» sulla scelta giusta. Il portale scrive il permesso, lo verifica e lascia traccia nell'audit.",
                    "Falle ricaricare la pagina.",
                ]),
                ("nota", "Per vedere il portale come lo vede la persona usa l'impersonazione da «Utenti». Ricordati di uscirne (banner in alto). La persona riceve una mail di avviso, salvo che in «Gestione notifiche» l'interruttore «Avvisa l'utente quando viene impersonato» sia spento: l'impersonazione resta comunque nell'audit."),
            ],
        },
        {
            "id": "postazioni-condivise",
            "titolo": "Postazioni condivise (un account del PC, più operatori con PIN)",
            "blocchi": [
                ("passi", [
                    "Fai entrare una volta l'account del PC (es. «zeiss») dal login normale con le sue credenziali di dominio: "
                    "deve essere in un gruppo AD ammesso al login. Così compare in «Account della postazione».",
                    "Scegli il ruolo del portale degli operatori (es. «Controllo qualità»): in «Operatori del PC» compaiono sia chi lo ha "
                    "a mano (in «Accessi») sia chi lo riceve dall'organigramma, come nella «Matrice dei ruoli».",
                    "admin-portale → «Postazioni condivise» (barra in alto, gruppo Accessi) → «Nuova postazione», una per PC: "
                    "«PC del registro asset» (PC e portatili non dismessi), account, gruppo, minuti di inattività (1–240, di base 120 = 2 ore), «Attiva». "
                    "Nome vuoto = nome dell'asset. Lo stesso account può servire più PC.",
                    "Dall'asset arrivano dati della macchina, MAC e IP: quelli dei punti rete dell'asset e quelli che il DHCP dà ai suoi MAC "
                    "(un PC con IP dinamico resta riconosciuto). Un IP dei punti rete che il DHCP ora dà a un altro PC compare barrato e non vale. "
                    "«IP a mano» solo se il PC non è nel registro asset o l'asset non ha IP (su quel PC «ipconfig»).",
                    "«Operatori del PC»: spunta chi può usare quel PC e «Salva operatori del PC». Chi non è spuntato non compare in «Chi sei?».",
                    "Gli operatori impostano da soli il PIN sul PC, con la propria password. La stessa tabella mostra chi l'ha impostato, "
                    "chi è bloccato e «Azzera PIN».",
                ]),
                ("ul", [
                    "Con il PIN giusto la sessione è dell'operatore: i suoi permessi, il suo 2FA (se la policy lo chiede), il suo nome nell'audit "
                    "(«postazione_operatore_entra» / «postazione_operatore_esce», con la postazione).",
                    "L'account del PC da solo apre soltanto «Chi sei?», e solo dal PC registrato: da un altro PC trova «PC non registrato» (con l'IP visto dal portale).",
                    "Se l'IP visto dal portale è 127.0.0.1 su ogni PC, nessuna postazione può funzionare: nel .env del server manca "
                    "TRUSTED_PROXY_IPS=127.0.0.1,::1 (dietro IIS l'IP vero del PC arriva in X-Forwarded-For). Si imposta e si riavvia il sito.",
                    "La sessione resta legata al PC: se la stessa sessione arriva da un altro IP si chiude («postazione_altro_pc» nell'audit).",
                    "Il PIN vale solo dentro una sessione aperta con l'account della postazione. Si salva solo l'hash, mai nell'audit.",
                    "Amministratori e superuser non compaiono fra gli operatori e non possono essere l'account di una postazione.",
                    "«Attiva» spenta o postazione eliminata: le sessioni aperte da lì si chiudono alla richiesta successiva.",
                    "«Registro d'uso» (in alto nella pagina, o «Registro» sulla riga del PC): chi ha usato quale PC, entrata, uscita, durata e "
                    "come è uscito, più PIN sbagliati, bloccati e sessioni da altri PC; periodo 7/30/90/365 giorni e «Scarica Excel».",
                    "PIN bloccati e sessioni da un altro PC arrivano anche al SOC come alert (sorgente «Portale · accessi»).",
                ]),
            ],
        },
        {
            "id": "monitoring",
            "titolo": "Controllare che il portale stia bene",
            "blocchi": [
                ("p", "Monitoring → «Centrale di comando». In alto il riepilogo: «Tutto regolare» oppure «N cose da guardare», con l'elenco "
                      "di ciò che è rosso o giallo; ogni riga apre il dettaglio. Sotto, sei riquadri: Portale, Lavori in background, "
                      "Raccoglitori e letture, Backup e ripristino, Spazio database e pulizia, Collegamenti esterni. Pallino verde = in regola, "
                      "giallo = da guardare, rosso = non funziona, grigio = spento o non configurato su questo server."),
                ("p", "«🖥️ Server Windows» mostra i servizi (IIS, SQL Server, SQL Server Agent), l'esito dell'ultimo giro di ogni attività "
                      "pianificata di Windows del portale e le righe di errore nei log delle ultime 24 ore. Si aggiorna da sola ogni 10 minuti; "
                      "«Aggiorna ora» la rilegge subito. «Invii in sospeso» segnala ticket non scritti su SharePoint, notifiche delle "
                      "anomalie bloccate e PC dell'officina che non mandano più i contatori."),
                ("p", "All'apertura la pagina legge solo dati già salvati, quindi è veloce. «🔌 Verifica collegamenti ora» prova davvero "
                      "Microsoft 365, Active Directory, server di posta e certificato https (qualche secondo). La stessa barra di pulsanti "
                      "(Centrale di comando, Backup, Attività pianificate, Server Windows, Manutenzione server, Errori aperti e azioni AI) "
                      "è in cima a tutte le pagine di Monitoring, con la pagina in cui sei sottolineata; dopo un'azione si torna alla stessa pagina."),
                ("ul", [
                    "Monitoring → «Salute degli schedule»: ogni lavoro pianificato con l'ultimo esito. Stati: In regola, In ritardo, Ultimo run fallito, Non registrato, Mai eseguito, Disabilitato. «▶ Esegui ora» lo lancia subito.",
                    "Monitoring → segnalazioni: i problemi inviati dagli utenti con «Segnala un problema».",
                    "Monitoring → «Errori aperti»: l'errore 500 di una pagina riporta il tipo di errore e la traccia con il punto del codice. "
                    "Resta «Risposta HTTP 500 restituita senza eccezione» solo quando la pagina risponde 500 di sua scelta.",
                ]),
            ],
        },
        {
            "id": "informazioni-brizware",
            "titolo": "Informazioni e firma BRIZWARE",
            "blocchi": [
                ("p", "In fondo a ogni pagina c'è una riga discreta «NOVICROM HUB <versione> · Informazioni · by BRIZWARE»; non si "
                      "stampa. «Informazioni» (anche dal menu utente) apre una finestra con versione, codice del pacchetto installato e "
                      "«Progettato e sviluppato da BRIZWARE». La stessa firma è sotto il login; nei PDF non compare."),
                ("p", "Il logo BRIZWARE è a colori sul tema chiaro e in negativo sul tema scuro. Il marchio e l'icona "
                      "delle pagine restano quelli di NOVICROM HUB."),
            ],
        },
        {
            "id": "avviso-aggiornamento",
            "titolo": "Avviso di aggiornamento agli utenti",
            "blocchi": [
                ("p", "Quando il Setup Wizard promuove una release o applica un hotfix, chi ha il portale aperto vede un popup con la "
                      "versione. Non c'è niente da accendere."),
                ("def", [
                    ("Tra poco il portale si aggiorna", "prima delle migrazioni, solo con Promuovi Release: si può continuare a lavorare, ma conviene salvare."),
                    ("Aggiornamento in corso", "durante il riavvio. Chi apre una pagina in quel momento trova una pagina di attesa, che "
                     "apre da sola quella chiesta appena il portale risponde."),
                    ("Portale aggiornato", "«Continua» lascia la pagina com'è, «Ricarica la pagina» passa alla versione nuova."),
                    ("Cosa cambia", "i titoli nuovi del CHANGELOG, al massimo 6. Restano fuori quelli su sicurezza, accessi e lavori interni."),
                ]),
                ("p", "Se il wizard si interrompe a metà, dopo 15 minuti l'avviso non blocca più nessuno. Per toglierlo subito si cancella "
                      "static\\core\\aggiornamento\\in_corso.html sul server."),
            ],
        },
        {
            "id": "controllo-dopo-deploy",
            "titolo": "Controllo dopo il deploy",
            "blocchi": [
                ("p", "Monitoring → «Centrale di comando» → «✅ Controllo dopo il deploy». Dopo ogni aggiornamento premi «Controlla tutto»: "
                      "in qualche secondo ogni punto ha il suo semaforo (Da sistemare, Da guardare, Da verificare a mano, In regola) e, "
                      "se non è verde, cosa fare e il link alla pagina giusta. L'esito resta salvato: riaprendo la pagina si vede l'ultimo "
                      "controllo, con un avviso se il portale è stato aggiornato dopo o se ha più di 24 ore."),
                ("def", [
                    ("Migrazioni applicate", "nessuna migrazione del codice ancora da applicare al database."),
                    ("File statici (collectstatic)", "ogni file statico del codice è presente e uguale nella cartella pubblicata; altrimenti "
                     "collectstatic --noinput (mai --clear)."),
                    ("Pianificazioni", "Server Windows ogni 10 minuti, Manutenzione server alle 05:40, Persone M365 alle 06:35, Formazione del "
                     "giorno alle 08:00 registrate con quell'orario; poi tutte le altre e il motore dei lavori (qcluster) acceso."),
                    ("Consensi di Microsoft Graph", "i permessi applicativi concessi all'app del portale, letti dal token, confrontati con "
                     "quelli che il portale usa (e quelli di Defender for Endpoint, se configurato)."),
                    ("Chiavi del .env", "BACKUP_OFFSITE_*, REGISTRO_LOG_CHIAVE_SIGILLO, SMO_ARCHIVIO_CARTACEO_ROOT: si vede solo se la "
                     "chiave c'è, mai il valore."),
                    ("Backup fuori sede", "l'ultima copia su Azure riuscita da meno di 8 giorni."),
                    ("Ola Hallengren", "le procedure IndexOptimize, CommandExecute e CommandLog nel database."),
                    ("sorveglianza_guardia", "l'attività di Windows della sorveglianza è passata negli ultimi 30 minuti."),
                    ("Raccoglitore RegistroLog", "segnale di vita negli ultimi 5 minuti e righe scritte oggi."),
                    ("Formazione del giorno", "almeno un destinatario per la mail delle 08:00."),
                    ("Da verificare a mano", "archivio RegistroLog a flussi con sigillo (da rivedere dopo la riattivazione delle GPO) e "
                     "«Prova l'allarme» degli asset critici."),
                ]),
                ("p", "«Assistente di configurazione» apre un pannello laterale con i punti da fare come passi in ordine, dal più "
                      "urgente: per ognuno cosa fare e il pulsante per aprire la pagina giusta. Fatto un passo, «Controlla di nuovo». "
                      "«Chiedi all'AI» usa l'AI locale del portale: riceve solo i nomi dei controlli e sì/no (mai valori delle chiavi, "
                      "indirizzi o nomi di persone); «Cosa riceve l'AI» mostra il testo esatto."),
            ],
        },
        {
            "id": "database",
            "titolo": "Database",
            "blocchi": [
                ("ul", [
                    "Hub → «Database»: dimensione delle tabelle, backup al volo, pulizia di log e sessioni. Il ripristino da qui è disattivato. Il riquadro «Manutenzione DB» mostra l'ultima manutenzione di indici e statistiche (data, durata, indici, statistiche, esito) e con «Accoda manutenzione» la fa partire sul cluster dei lavori pianificati: la pagina risponde subito.",
                    "Backup automatici e verificati: task PortaleNovicrom-Backup-<ENV>-* registrati con deployment\\scripts\\register-backup-tasks.ps1. "
                    "Ogni backup ha un manifest con le impronte dei file e viene verificato; lo stato si legge con manage.py hub_backup_doctor "
                    "(spazio, recovery model, età dell'ultimo backup, task presenti, nomi del portale) e in logs\\backup-status.json anche a database spento.",
                    "Hub → «Schema DB»: tutte le tabelle del portale con campi e collegamenti, e le connessioni verso l'esterno. "
                    "Si genera da solo dal codice, quindi è sempre aggiornato.",
                ]),
            ],
        },
        {
            "id": "manutenzione-server",
            "titolo": "Manutenzione server: log e release vecchie",
            "blocchi": [
                ("p", "Monitoring → «Centrale di comando» → «🧹 Manutenzione server». Mostra cosa la pulizia tiene e cosa cancella; "
                      "gira da sola ogni notte alle 05:40 e dopo ogni deploy riuscito, oppure con «Pulisci ora»."),
                ("def", [
                    ("Release", "restano l'attiva, le 3 precedenti (per il rollback), le congelate e quelle toccate nelle ultime 24 ore."),
                    ("Release congelate", "le release dei backup che un test di ripristino riuscito non ha ancora superato: quella del backup provato, "
                                          "dell'ultima fotografia della macchina prima di quel backup e di tutti i backup successivi. Senza test "
                                          "riusciti contano tutti i backup. Per congelarne una a mano: un file vuoto CONGELATA nella sua cartella sotto releases. "
                                          "Se i backup non si leggono, nessuna release viene cancellata."),
                    ("Copie di «current» e backup degli hotfix", "restano le ultime 3 copie e gli ultimi 5 backup. Le copie di «current» che puntano a una release eliminata si tolgono tutte."),
                    ("Log", "quelli creati a ogni avvio (nome con numero del processo) si cancellano dopo 30 giorni, ma gli ultimi 10 di ogni tipo restano; "
                            "i log attivi oltre 50 MB si copiano con la data e si svuotano, tenendo 14 copie."),
                ]),
                ("p", "Il Gestione Release copia anche il proprio log nella cartella logs dell'ambiente."),
            ],
        },
        {
            "id": "backup-ripristino",
            "titolo": "Backup e ripristino",
            "blocchi": [
                ("p", "Monitoring → «Centrale di comando» → «💾 Backup e ripristino». La pagina è solo per gli amministratori del portale "
                      "e non ripristina nulla: mostra lo stato, fa verificare i backup e prepara il piano di ripristino."),
                ("def", [
                    ("RPO attuale", "quanto tempo di lavoro si perderebbe se il server si rompesse adesso: minuti dall'ultimo punto ripristinabile. "
                                    "Con i backup orari del log resta sotto l'ora (07–21); senza, arriva fino a un giorno."),
                    ("Ultimo backup completo", "data dell'ultimo backup del database riuscito e verificato. Verde fino a 26 ore, giallo fino a 50, poi rosso."),
                    ("Catena dei log", "i backup orari del log devono essere continui: «Interrotta» vuol dire che serve subito un nuovo backup completo. "
                                       "Con il database in recovery SIMPLE il log non si salva: il task registra un solo esito «Saltato» al giorno, "
                                       "senza avvisi (il punto di ripristino è l'ultimo backup completo)."),
                    ("Copia fuori sede", "la terza copia, su un archivio a oggetti fuori dall'azienda con blocco di immutabilità: il portale scrive "
                                         "ma non può cancellare. Ogni domenica alle 06:30 salgono i backup completi già verificati (uno a settimana per 8 "
                                         "settimane, uno al mese per 12 mesi), l'ultimo dei file e l'ultima fotografia della macchina. La tessera mostra "
                                         "l'ultimo caricamento, i set remoti e la prossima scadenza di immutabilità. Verde fino a 8 giorni dall'ultimo "
                                         "caricamento riuscito, giallo fino a 14 (anche se un set è fermato dall'allarme dimensione o la copia è su "
                                         "una cartella), rosso oltre o se l'ultimo giro è fallito. Spenta finché non si impostano BACKUP_OFFSITE_* nel .env."),
                    ("Ultima prova di ripristino", "ogni domenica il portale ripristina l'ultimo backup su una copia (nome che finisce con _drill), "
                                                   "controlla integrità (CHECKDB logico completo), migrazioni, numero di righe e che i documenti cifrati "
                                                   "si aprano, poi cancella la copia. Verde se l'ultima prova riuscita ha meno di 8 giorni, giallo fino a 35. "
                                                   "Sotto ogni prova compaiono «Avviso:» e «Nota:»: le note (zip della release ricostruito, release con hotfix) "
                                                   "non cambiano l'esito, che resta «OK»."),
                    ("Integrità DB", "esito dei DBCC CHECKDB, fatti sulla copia della prova di ripristino e, se attivato, sul database vivo la prima "
                                     "domenica del mese alle 01:00. Verde con un controllo logico completo riuscito da non più di 8 giorni; giallo se "
                                     "c'è solo il controllo fisico (PHYSICAL_ONLY) o l'ultimo riuscito ha tra 8 e 35 giorni; rosso con CHECKDB con "
                                     "errori o nessun controllo riuscito da oltre 35 giorni. Gli ultimi 10 controlli sono in «Controlli di integrità»."),
                    ("Capacità database", "spazio usato rispetto al limite di SQL Server Express (10 GB fino al 2022, 50 GB con il 2025). Giallo dal 70%, rosso dall'85%."),
                    ("Recovery Kit", "il file cifrato con .env e chiavi, custodito fuori dal server. «Da rigenerare» se dopo l'ultima esportazione "
                                     "sono cambiati il .env o le chiavi."),
                ]),
                ("passi", [
                    "«Verifica ora l'ultimo backup»: ricontrolla le impronte dei file sul NAS e il backup con SQL Server. L'esito compare nella tabella «Esecuzioni» come «Verifica».",
                    "«📄 Report»: apre il report «Backup e integrità» (Report conformità) con indicatori, esecuzioni, prove di ripristino e anomalie del periodo, in PDF ed Excel. "
                    "Si può ricevere per mail ogni settimana o ogni mese da Centro report → «Pianificati».",
                    "«Scarica il piano di ripristino»: scegli data e ora (vuoto = il momento più recente) e scarichi restore-plan.json, che dice quali backup usare. Serve al tool di ripristino.",
                    "Clic su un set nella tabella: manifest leggibile, file con impronta SHA-256 e pulsante per verificare solo quel backup.",
                ]),
                ("ul", [
                    "Recovery Kit (dal terminale): manage.py hub_recovery_kit export --out <file.hubkit> crea il file cifrato con .env e certificato; "
                    "la passphrase (almeno 5 parole) si digita a mano e va custodita in busta in Direzione, separata dal file. "
                    "manage.py hub_recovery_kit verify <file> controlla che il kit apra i documenti, senza scrivere nulla.",
                    "Macchina nuova: SetupWizard.exe → «♻ Ripristina da backup» (oppure deployment\\scripts\\restore-host.ps1). "
                    "Si sceglie la cartella dei backup e il momento, si vede il piano, si fa prima la simulazione e poi il ripristino reale; "
                    "alla fine c'è il report con il tempo impiegato e le azioni manuali rimaste. Procedura completa nel runbook "
                    "(deployment\\RUNBOOK_RIPRISTINO.pdf, da tenere stampato).",
                    "Dati cancellati per errore: manage.py hub_restore_drill --stopat \"AAAA-MM-GG HH:MM\" --keep crea una copia del database "
                    "a quel momento (nome che finisce con _drill) da cui recuperare le righe; poi la copia si elimina.",
                    "NAS perso o cifrato: manage.py hub_offsite_fetch --latest --to <cartella> scarica dalla copia fuori sede l'ultimo backup "
                    "completo con file, fotografia della macchina e zip della release, verifica ogni impronta e ricrea una cartella dei backup "
                    "su cui si usano gli stessi strumenti (restore-host.ps1 -BackupTarget <cartella>). Serve il Recovery Kit: la copia è cifrata "
                    "con la chiave che sta nel .env.",
                    "Controllo di integrità sul database vivo: manage.py hub_db_checkdb (logico completo) o --physical; registra l'esito fra i "
                    "«Controlli di integrità» e come esecuzione «Controllo integrità».",
                ]),
                ("p", "Manutenzione DB: ogni notte alle 00:30 il lavoro «db_maintenance» riorganizza gli indici con almeno 1000 pagine "
                      "frammentati dal 5% e ricostruisce quelli dal 30%, e aggiorna le statistiche modificate, per al massimo 75 minuti "
                      "(finisce prima del backup completo delle 02:00). Lavora con le procedure di Ola Hallengren (IndexOptimize) installate "
                      "nel database del portale: se mancano, il riquadro mostra «Ola Hallengren non installata», il pulsante è spento e non "
                      "viene modificato nulla (l'esecuzione compare come «Saltato»). «Esegui ora la manutenzione» la accoda subito; l'esito "
                      "è nella tabella «Esecuzioni» con tipo «Manutenzione DB». Non parte mentre si leggono i report CMM né se un'altra è in corso. "
                      "Il controllo «db_maintenance» diventa giallo se l'ultima manutenzione riuscita ha più di 48 ore; non diventa mai rosso. "
                      "Dal terminale: manage.py hub_db_maintenance mostra l'anteprima senza modificare nulla, con --apply esegue."),
                ("nota", "I controlli girano da soli ogni 30 minuti: se uno diventa rosso si apre una segnalazione e parte una mail agli amministratori, "
                         "non di notte (dalle 18 alle 8). Quattro casi sono critici e la mail parte anche di notte, con un promemoria ogni 24 ore "
                         "e un messaggio sui canali Teams del Security Center: nessun FULL riuscito da oltre 50 ore, CHECKDB con errori, "
                         "copia fuori sede fallita o in ritardo, set fuori sede fermato dall'allarme dimensione. "
                         "Un controllo giallo da oltre 24 ore manda agli amministratori una notifica in-app «Backup e ripristino» al giorno "
                         "(anche push, se l'hai attivata). Quando un controllo torna verde arriva «tornato regolare», solo se per quel controllo "
                         "era partito un avviso. Il riepilogo delle 07:00 ha la sezione «Backup»: ultimo FULL e dimensione, LOG, FILES, HOST, "
                         "copia fuori sede, prova di ripristino e RTO, integrità, crescita in 7 giorni, manutenzione. "
                         "Il ripristino da Hub → «Database» è disattivato: si fa solo con il tool dedicato, dopo aver parlato con la Direzione."),
            ],
        },
        {
            "id": "sapere-risorse",
            "titolo": "Risorse della stanza «Sapere» (Documenti & Collegamenti)",
            "blocchi": [
                ("p", "Amministrazione → «Documenti & Collegamenti». Tutte le risorse stanno in un solo elenco; «Categorie…» apre la finestra "
                      "con nome, sezione della home (Documenti oppure Risorse self-help), colore delle copertine, Nascondi ed Elimina."),
                ("passi", [
                    "«+ Nuova risorsa» apre una finestra al centro: tipo (Documento, Collegamento esterno, Scorciatoia interna), categoria, titolo, "
                    "descrizione, file o indirizzo, copertina (800 × 600 px), «Da rivedere entro», responsabile e ruoli che la vedono (nessuno = tutti).",
                    "«Modifica» sulla riga apre la stessa finestra: puoi cambiare tutto, anche la categoria, e sostituire il file. "
                    "I cataloghi che la usano restano collegati. Nella finestra ci sono anche Nascondi, Copertina… ed Elimina.",
                    "«⇪ Carica più file»: scegli la categoria e trascina fino a 50 documenti; il titolo di ognuno è il nome del file "
                    "(trattini e trattini bassi diventano spazi), lo correggi poi con «Modifica». I file non ammessi sono elencati e saltati.",
                    "Cerca e filtra in alto: Self-help, Documenti, Da rivedere (revisione entro 30 giorni o scaduta), Mai aperte "
                    "(nessuna apertura negli ultimi 90 giorni, per risorse pubblicate da almeno 90 giorni), AI: solo titolo, Nascoste; e per categoria.",
                    "Spunta più righe per spostarle in un'altra categoria, cambiarne la visibilità o nasconderle/mostrarle tutte insieme.",
                    "Trascina ⠿ per cambiare l'ordine con cui le risorse compaiono nella home.",
                ]),
                ("def", [
                    ("In: …", "i Cataloghi Sapere che contengono la risorsa. Eliminandola sparisce anche da lì: la finestra di conferma li elenca."),
                    ("Aperture", "quante volte è stata aperta negli ultimi 90 giorni dalla home, dai cataloghi o scaricata dalla bacheca (contatore senza nomi)."),
                    ("AI: testo letto / solo titolo", "cosa leggono la ricerca e l'Assistente AI del file. «Solo titolo» vuol dire PDF scansionato, immagine "
                                                      "o file oltre 25 MB: carica un PDF con testo selezionabile oppure scrivi una descrizione chiara."),
                    ("Da rivedere entro", "la data compare come etichetta (gialla entro 30 giorni, rossa se scaduta) e nello Scadenzario, fonte "
                                          "«Sapere (revisione risorse)», per chi gestisce questa pagina; il responsabile ne è il soggetto."),
                    ("Cercato in Sapere senza risultati", "le parole cercate in «Cerca in Sapere» della home che non hanno trovato niente, con quante volte "
                                                          "(anonime, solo frasi di almeno 3 lettere ferme per un secondo e mezzo): cosa manca da pubblicare. "
                                                          "✕ la toglie dall'elenco quando l'hai pubblicata."),
                ]),
            ],
        },
        {
            "id": "sapere-cataloghi",
            "titolo": "Cataloghi e copertine della stanza «Sapere»",
            "blocchi": [
                ("p", "Amministrazione → «Cataloghi Sapere». Un catalogo raccoglie in un ordine scelto guide del Centro guide, "
                      "risorse della bacheca (Documenti & Collegamenti) e collegamenti liberi: per esempio «Primo giorno in azienda» "
                      "o «IT e accessi». Una stessa guida o risorsa può stare in più cataloghi."),
                ("passi", [
                    "In «Nuovo catalogo» scrivi titolo e descrizione, scegli il colore, carica se vuoi un'immagine di copertina e spunta "
                    "i ruoli che lo vedono (nessuno = tutti). «+ Crea catalogo» apre la pagina del catalogo.",
                    "In «Aggiungi» scegli «Guida del Centro guide», «Risorsa della bacheca» o «Collegamento». Per il collegamento servono "
                    "titolo e indirizzo: una pagina del portale che inizia con «/» oppure un indirizzo che inizia con https://.",
                    "Titolo e descrizione della voce sono facoltativi per guide e risorse: vuoti, si usano quelli originali.",
                    "«Aggiungi più risorse della bacheca»: filtra per titolo o categoria, spunta quelle che servono e «+ Aggiungi le risorse scelte»; "
                    "quelle già nel catalogo non si possono scegliere.",
                    "Trascina ⠿ (oppure usa ↑ e ↓) per cambiare l'ordine delle voci; ↑ e ↓ anche per i cataloghi. «Togli» toglie la voce dal catalogo "
                    "(la guida o la risorsa restano dove sono).",
                    "«Vedi come utente» apre la pagina del catalogo come la vedono gli altri.",
                ]),
                ("def", [
                    ("Copertine", "JPG, PNG o WEBP fino a 10 MB, a misura fissa: 800 × 600 px per risorse e voci, 1280 × 720 px per i cataloghi. "
                                  "Un'immagine di altre proporzioni viene ritagliata al centro; il portale la salva di nuovo in JPEG, senza i dati "
                                  "nascosti della foto (posizione GPS, modello del telefono). Senza immagine la copertina mostra il colore con un motivo "
                                  "e l'icona della categoria, senza scritte: titolo e descrizione stanno sotto."),
                    ("Copertina di una risorsa", "si carica in «Documenti & Collegamenti» (nella finestra «Nuova risorsa», oppure «Modifica» → «Copertina…») "
                                                 "e vale ovunque; la copertina di una voce di catalogo la sostituisce solo in quel catalogo."),
                    ("Chi vede cosa", "il catalogo segue i suoi ruoli; dentro, ogni voce segue i suoi permessi: una risorsa riservata ad altri ruoli, "
                                      "nascosta o una guida per soli amministratori non compare. Un catalogo senza voci visibili non compare nella home."),
                ]),
                ("nota", "Nelle copertine e negli screenshot usa solo immagini senza dati di persone o clienti reali."),
            ],
        },
        {
            "id": "home-azioni-rapide",
            "titolo": "Azioni rapide della home",
            "blocchi": [
                ("p", "Amministrazione → «Azioni rapide della home» (anche dal link in «⚙ Personalizza» della home). Le azioni rapide "
                      "sono le scorciatoie della colonna di sinistra della home: azioni (es. «Segnala anomalia», «Nuovo ticket») e "
                      "moduli da aprire («Apri un modulo»). Al massimo 12 per lista."),
                ("def", [
                    ("Predefinite per tutti", "la lista di chi non ha una lista del ruolo né personale. «Torna allo standard» "
                                              "rimette lo standard del portale: Le mie attività, Scadenzario e le altre azioni, al massimo 6."),
                    ("Predefinite per ruolo", "scegli il ruolo, componi la lista e «Salva per il ruolo». «Usa le predefinite per tutti» "
                                              "la toglie. Sotto, l'elenco dei ruoli con una lista propria."),
                    ("Per persona", "a sinistra componi la lista, a destra scegli le persone: cerca per nome, filtra per ruolo, "
                                    "«Seleziona le visibili» per sceglierle in blocco. «Imposta la lista alle selezionate» la dà a tutte; "
                                    "«Riporta alle predefinite» toglie la loro lista personale. Nella tabella «Persone con una lista "
                                    "personale», «Modifica» riapre la lista di quella persona."),
                ]),
                ("ul", [
                    "Vince la lista più specifica: persona → ruolo → tutti → standard.",
                    "Ognuno vede solo le voci che i suoi permessi gli fanno aprire, qualunque lista le contenga: la lista non dà permessi.",
                    "La persona può sempre cambiare la sua lista da «⚙ Personalizza»: in quel caso la lista diventa «Scelte da te».",
                    "Ogni salvataggio finisce nell'audit log (modulo «home_azioni_rapide»).",
                ]),
            ],
        },
        {
            "id": "centro-report",
            "titolo": "Report: catalogo, registro e layout",
            "blocchi": [
                ("p", "Amministrazione → «Centro report». I report si generano sempre dal loro modulo; qui si governano tutti insieme."),
                ("def", [
                    ("Catalogo", "i report per modulo con formati, veste grafica, etichetta «Dati personali» e scaricamenti degli ultimi 30 giorni. "
                                 "In fondo, «Route da catalogare»: file scaricati da pagine che il catalogo non conosce ancora."),
                    ("Registro emissioni", "ogni file di report scaricato: chi, quando, quale report, filtri, dimensione, impronta SHA-256 e IP. "
                                           "Il file non si conserva. «Cerca» accetta anche l'impronta: dice se un file in circolazione è uscito dal portale. "
                                           "Conservazione predefinita 730 giorni (0 = sempre), pulizia ogni notte alle 01:00."),
                    ("Pianificazioni", "report con l'etichetta «Pianificabile» generati da soli ogni settimana o ogni mese e inviati per mail "
                                       "come allegato (max 10 MB). Si generano con i permessi di chi crea la pianificazione; ogni destinatario "
                                       "li riceve solo se può aprire lo stesso report. «Invia ora», «Sospendi», esito dell'ultimo invio; controllo ogni ora."),
                    ("Layout", "profili con colori, logo, piè di pagina, filigrana, data e numero di pagina, assegnati a un modulo o a un singolo report "
                               "(il report vince sul modulo). Valgono per i PDF ed Excel costruiti con il template del portale; i modelli su misura non cambiano."),
                ]),
            ],
        },
        {
            "id": "log-center",
            "titolo": "Audit Log e Attività utenti: leggere il registro",
            "blocchi": [
                ("p", "Admin portale → «Audit Log» o «Attività utenti»: è la stessa pagina, le due voci cambiano solo il periodo di partenza "
                      "(7 giorni l'Audit Log, 30 giorni Attività utenti)."),
                ("def", [
                    ("Periodo", "Oggi, 7, 30, 90 giorni o 1 anno; «Giorno» apre un giorno solo. Il grafico copre fino a 90 giorni."),
                    ("Chi", "«Persone» (di partenza), «Processi automatici» (task, raccoglitori, comandi) o «Tutte le voci»."),
                    ("Tessere", "persone attive, accessi riusciti, accessi non riusciti (in rosso se ce ne sono), righe dei processi "
                                "automatici con la loro quota. Un clic sulla tessera filtra l'elenco."),
                    ("Attività per giorno", "barre blu = righe delle persone, grigie = processi automatici. Clic su una barra per aprire quel giorno."),
                    ("Persone più attive / Azioni più frequenti", "clic su un nome o su un'azione per filtrare."),
                    ("Eventi", "raggruppati per giorno, dal più recente: chi, cosa (Accesso, Creato, Modificato, Eliminato…), su quale record, "
                               "modulo, codice azione e IP. «N campi modificati» mostra ogni campo come prima → dopo; «Valori» i dati di un record "
                               "creato. «Processo automatico» = nessuna persona dietro; «Non autenticato» = richiesta senza login."),
                    ("CSV / Excel", "scaricano le righe con gli stessi filtri."),
                ]),
            ],
        },
        {
            "id": "audit-politica",
            "titolo": "Cosa registra l'audit automatico",
            "blocchi": [
                ("p", "Oltre alle azioni degli utenti, il portale registra da solo inserimenti, modifiche ed eliminazioni dei dati. "
                      "Quanto registra lo decide una politica scritta nel codice (core/audit_policy.py, documento docs/dr/AUDIT_POLICY.md)."),
                ("def", [
                    ("Dati di business", "anagrafica aziendale, formazione, asset, ticket, anomalie, assenze, permessi e menu: audit completo, come prima."),
                    ("Dati personali sensibili", "visite e referti, dati civili e familiari, retribuzioni e cedolini, candidati, "
                                                 "certificazioni di presenza, consegne DPI con firma, chat dell'AI: dal 21/10/2026 "
                                                 "l'audit dice chi, quando e quali campi, mai i valori (GDPR). Il valore resta solo nella scheda."),
                    ("Registri tecnici", "esecuzioni delle automazioni, job del Monitoraggio, letture SNMP, impatti CVE, letture dei collettori SOC, "
                                         "giri della casella, storia degli stati macchina, MAC sulle porte degli switch: non entrano nell'audit perché hanno già il loro registro."),
                    ("Letture automatiche dei report CMM e del SOC", "dal 29/11/2026 (politica v6) non scrivono righe: cartelle, report e misure CMM riletti dal giro orario, "
                                                                     "l'analisi delle quote, il diario del raccoglitore del Registro accessi, gli aggiornamenti letti da WatchGuard, "
                                                                     "le vulnerabilità lette da Defender, la postura giornaliera e la copia dei feed esterni. "
                                                                     "Del P/N restano in audit i dati compilati a mano; Cpk, salute e conteggi ricalcolati dal giro no. "
                                                                     "Escludere un report, unire quote e fissare la base dei limiti restano tracciati con il nome di chi l'ha fatto."),
                    ("Battiti e letture dei collettori", "dal 27/10/2026 (politica v3) non scrivono righe: l'ultima lettura delle macchine CNC, "
                                                         "«ultima vista» di IP e MAC, i cursori e gli «ultimo giro» di Entra, Defender e Veeam, il battito del collector CNC. "
                                                         "Chi cambia la configurazione resta in audit come prima."),
                    ("Contenuti di file e mail", "file e messaggi del Security Center, testi estratti dai documenti SGI: l'audit dice chi, quando e quali campi sono cambiati, mai il contenuto."),
                    ("Campi tecnici", "«ultima esecuzione» di una regola, «letta» di una notifica, stato SNMP di un dispositivo: da soli non generano righe."),
                ]),
                ("ul", [
                    "Un salvataggio senza modifiche reali non scrive nulla. I testi oltre 500 caratteri sono troncati: la riga riporta lunghezza e impronta del valore.",
                    "Terminale, solo lettura: hub_backup_doctor mostra spazio del database rispetto al limite di SQL Express, crescita dell'audit, previsione di saturazione e i modelli che scrivono di più.",
                    "audit_archive --plan mostra cosa si può archiviare e liberare. audit_archive --run archivia su NAS (file verificati) e poi pulisce: in produzione lo lancia solo il responsabile, dopo aver letto il --plan.",
                    "Con --modulo produzione,registro_log,security il comando guarda solo le righe di quei moduli: serve per togliere in fretta le righe scritte da un lavoro automatico senza rileggere tutto lo storico.",
                    "Ogni notte alle 01:05 il lavoro «pulizia_cache» cancella le righe scadute della cache su database (django_cache), a lotti di 5.000 e per al massimo 10 minuti. Le righe ancora valide non si toccano.",
                    "L'audit dei dati di business resta online 5 anni; gli archivi si conservano 10 anni.",
                    "Le righe scritte prima del 21/10/2026 con i valori dei dati sensibili si riducono a soli metadati con "
                    "audit_archive --run --category contenuti: non toccano il sigillo mensile, che non contiene le righe automatiche.",
                ]),
            ],
        },
        {
            "id": "conservazione-archivi",
            "titolo": "Conservazione dei dati negli archivi tecnici (GDPR)",
            "blocchi": [
                ("p", "Ogni notte alle 00:10 il lavoro «gdpr_retention» cancella, o svuota dove la riga serve ancora, i dati "
                      "personali degli archivi tecnici oltre il loro termine. Il registro attività riporta quante righe per archivio."),
                ("def", [
                    ("Monitoraggio", "occorrenze degli errori 90 giorni; segnalazioni degli utenti 12 mesi, solo con la segnalazione chiusa; "
                                     "esecuzioni dei job 30 giorni, tenendo sempre l'ultima di ogni job. "
                                     "Le segnalazioni «accesso negato» e «pagina lenta» che non si ripetono da 14 giorni vengono chiuse "
                                     "(non cancellate): solo quelle in stato «Nuova» e senza assegnatario; se il problema torna se ne apre una nuova."),
                    ("Assistente AI", "feedback della chat 90 giorni. Le conversazioni hanno già la loro pulizia a 90 giorni."),
                    ("Automazioni", "link e risposte di approvazione 6 mesi, solo per richieste già decise o scadute: chi ha deciso e quando resta."),
                    ("SOC", "dopo 12 mesi i messaggi della casella perdono mittente, corpo e originale (restano oggetto e collegamenti); "
                            "chat e log dell'AI del SOC cancellati."),
                    ("Accessi", "tentativi di accesso (blocco account) 90 giorni; sessioni scadute ogni notte."),
                ]),
                ("ul", [
                    "Ogni termine si cambia in SiteConfig con la chiave gdpr_ret_<archivio>_giorni (minimo 7, massimo 3650).",
                    "Dal terminale: gdpr_retention mostra quante righe toccherebbe, senza cambiare nulla; gdpr_retention --apply applica; "
                    "--solo <archivio> per uno solo.",
                    "I dati di dipendenti e candidati non si cancellano da soli: Anagrafica → Impostazioni → «Conservazione dei dati», con conferma.",
                    "L'elenco completo, con i termini, è in docs/audit/RETENTION_DATI_PERSONALI.md.",
                ]),
            ],
        },
        {
            "id": "protezione-dati",
            "titolo": "Protezione dei dati personali: cifratura, log, letture, invii esterni",
            "blocchi": [
                ("def", [
                    ("Campi cifrati", "IBAN, prescrizioni e note delle visite, giudizio letto dai referti e firma delle "
                                      "consegne DPI sono cifrati nel database con la chiave dei documenti (DOCUMENT_ENCRYPTION_KEY). "
                                      "Nel portale si vedono normalmente; non si possono cercare per valore. Dopo l'aggiornamento: "
                                      "cifra_campi_esistenti (anteprima), poi --apply; dopo un cambio di chiave --apply --ruota."),
                    ("Log", "codici fiscali e IBAN sono mascherati in ogni log (RSS***********01U) anche dentro gli errori."),
                    ("Letture", "aprire la scheda di un dipendente o di un candidato, i ratei e le retribuzioni va nel registro "
                                "attività, al più una riga all'ora per persona e pagina. Le visite erano già tracciate."),
                    ("Invii esterni", "l'azione «HTTP request» delle automazioni chiama solo i servizi Microsoft (Power Automate, "
                                      "webhook Teams, Outlook, Graph) e gli host aggiunti in SiteConfig «automazioni_http_host_esterni» "
                                      "(separati da virgola) o in AUTOMATION_HTTP_EXTERNAL_HOSTS. Prima di aggiungerne uno verifica "
                                      "che possa ricevere i dati del record. automazioni_http_host_report elenca le azioni e chi verrebbe bloccato."),
                    ("2FA da dispositivi nuovi", "in Configurazione › 2FA, «Quando richiesto» = «Da rete esterna e da dispositivi nuovi»: "
                                                 "da fuori il codice si chiede sempre; dalla rete interna solo su un browser in cui la "
                                                 "persona non l'ha inserito negli ultimi 90 giorni o che ha segnalato con «Non ero io». "
                                                 "Il browser si riconosce dal cookie del dispositivo: cancellare i cookie = dispositivo nuovo. "
                                                 "Per HR e amministratori spunta i loro ruoli in «Ruoli soggetti a 2FA»."),
                ]),
            ],
        },
        {
            "id": "allarmi-server",
            "titolo": "Allarmi del server",
            "blocchi": [
                ("p", "Ogni 30 minuti (lavoro «infra_health_alert») il portale controlla quattro cose e le mostra nella Centrale di comando:"),
                ("def", [
                    ("qcluster", "l'ultimo lavoro pianificato completato. Oltre 40 minuti senza niente = qcluster fermo: automazioni, mail e SOC non girano."),
                    ("qcluster_coda", "lavori in attesa (oltre 50 = avviso) e lavori falliti nelle ultime 24 ore, con il nome."),
                    ("disk_space", "spazio libero dei dischi con log, file caricati, archivi privati e area dei backup: sotto il 15% avviso, sotto il 5% guasto."),
                    ("tls_cert", "giorni alla scadenza del certificato https del portale: 30 avviso, 7 guasto."),
                    ("m365_servizi", "servizi Microsoft 365 da cui dipende il portale (Exchange, SharePoint, OneDrive, Teams, Entra, Intune, "
                                     "Defender): avviso se Microsoft segnala un disservizio in corso, mai guasto. Spiega perché caselle, "
                                     "SharePoint o calendari non rispondono. Permesso Graph ServiceHealth.Read.All; letto ogni 15 minuti."),
                ]),
                ("ul", [
                    "Avvisi e guasti aprono una segnalazione nella Centrale, che si chiude da sola quando torna tutto a posto.",
                    "Solo i guasti mandano una mail agli amministratori, una volta per problema, mai di notte (stesse regole degli allarmi dei backup).",
                    "Se il qcluster è fermo, l'allarme dal qcluster non parte: registra anche il comando infra_health_alert in Utilità di pianificazione "
                    "(register-backup-tasks.ps1 -IncludeInfraAlert). Dal terminale: infra_health_alert --solo-mostra mostra lo stato senza avvisare.",
                ]),
            ],
        },
        {
            "id": "audit-sigillo",
            "titolo": "Audit sigillato (non modificabile)",
            "blocchi": [
                ("p", "Il giorno 1 di ogni mese (alle 1:30, lavoro «audit_sigilli») il portale chiude il mese appena finito con un sigillo: "
                      "un'impronta (SHA-256) di tutte le azioni registrate quel mese, legata all'impronta del mese prima. Se qualcuno cambia, "
                      "aggiunge o toglie una riga di un mese chiuso, il sigillo non torna più e la catena si rompe da lì in avanti."),
                ("def", [
                    ("Cosa copre", "le azioni esplicite: accessi, approvazioni, permessi, impostazioni, attivazioni e revoche. Le righe tecniche "
                                   "automatiche (inserimenti/modifiche dei dati) restano fuori, perché l'archiviazione le riduce per politica."),
                    ("Verifica", "a ogni giro tutta la catena viene ricalcolata; se è rotta parte una mail agli amministratori."),
                    ("Export", "per ogni mese due file nella cartella SharePoint configurata: le righe (audit-AAAA-MM.jsonl.gz) e il sigillo "
                               "(audit-AAAA-MM.sigillo.json). Un file già presente non viene mai sovrascritto."),
                ]),
                ("passi", [
                    "Scegli la cartella SharePoint (meglio una raccolta con etichetta di conservazione o in sola lettura per le persone).",
                    "Dai all'app Graph del portale il permesso di scrittura su quel sito (Sites.Selected con «write», o Sites.ReadWrite.All).",
                    "Apri la cartella in SharePoint, copia l'indirizzo dalla barra del browser (o «Copia collegamento») e dal terminale lancia: "
                    "audit_sigilli --cartella-sharepoint \"<link>\". Il portale ricava raccolta e percorso, scrive nella cartella "
                    "il file LEGGIMI-portale-audit.txt (prova del permesso di scrittura) e solo allora salva la destinazione.",
                    "Dal terminale: audit_sigilli --esporta carica subito i mesi in attesa; audit_sigilli senza opzioni mostra lo stato di ogni mese.",
                ]),
                ("nota", "audit_sigilli --verifica ricalcola tutto e segnala i mesi alterati. I mesi oltre i 5 anni, tolti dal database "
                         "dall'archiviazione, risultano «in archivio»: si controllano sui file esportati."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "«Job falliti oggi» o «persone con ruolo» mostrano un numero diverso da prima",
            "perche": "«Job falliti oggi» conta i job distinti falliti dalla mezzanotte, non le singole esecuzioni; «persone con ruolo» conta le persone attive con almeno un ruolo valido.",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
            ],
        },
        {
            "sintomo": "Una persona vede «Troppi tentativi di accesso» (anche dalla postazione condivisa)",
            "fare": [
                "Amministrazione → «Accessi bloccati»: trova la riga del suo nome utente e del suo IP e premi «Sblocca». Può riprovare subito.",
                "Il blocco scatta dopo 5 password sbagliate e dura un'ora; ogni tentativo durante il blocco lo fa ripartire. Vale anche per «Imposta il PIN» della postazione, che chiede la stessa password.",
                "Se la riga dice «Account AD, mai entrato» e la persona è sicura della password: l'utente non è in un gruppo AD ammesso al portale. Aggiungilo al gruppo, poi sblocca.",
            ],
        },
        {
            "sintomo": "Mail «[SERVER CRITICO] qcluster»",
            "fare": [
                "Il qcluster non completa lavori da oltre 40 minuti: riavvialo (Manuale di emergenza → «qcluster»).",
                "Dopo il riavvio la segnalazione nella Centrale si chiude da sola al giro successivo.",
            ],
        },
        {
            "sintomo": "Mail «[SERVER CRITICO] disk_space» o «tls_cert»",
            "fare": [
                "disk_space: la mail dice quale disco e quali cartelle. Libera spazio (log vecchi, area di lavoro dei backup) o allarga il disco.",
                "tls_cert: il certificato https sta per scadere o è scaduto: rinnovalo e aggiornalo nel binding https di IIS.",
            ],
        },
        {
            "sintomo": "Mail «[AUDIT] Catena dei sigilli rotta»",
            "fare": [
                "Dal terminale: audit_sigilli --verifica dice quali mesi e perché (righe aggiunte o tolte, contenuto modificato, sigillo modificato).",
                "Confronta con i file esportati su SharePoint di quel mese (audit_sigilli --file AAAA-MM --out <cartella> ricrea quelli attuali).",
                "È un possibile evento di sicurezza: non correggere a mano le righe, apri un incidente nel Security Center e conserva le prove.",
            ],
        },
        {
            "sintomo": "«Accesso negato» per una persona che dovrebbe entrare",
            "fare": [
                "Apri «Accessi negati» e trova la riga: il motivo è scritto in chiaro.",
                "Clicca «Consenti» sul ruolo o sulla persona.",
                "Se dice «Salvato, ma … resta bloccato», leggi il motivo: prevale un'eccezione personale che nega o un ruolo di ordine più alto che nega. Usa «Solo …» oppure correggi quel ruolo in «Ruoli e permessi».",
                "Se la riga non c'è, impersona la persona e riproduci il problema.",
                "Per i casi difficili, dal terminale: acl_diagnose --user <email> --path </pagina/> spiega la decisione passo per passo.",
            ],
        },
        {
            "sintomo": "Dopo un aggiornamento manca una voce di menu o una pagina dà errore",
            "fare": [
                "Centrale di comando: ci sono migrazioni da applicare? Se sì, il rilascio non è completo (Manuale di emergenza → «Dopo un aggiornamento»).",
                "Svuota la cache del browser (Ctrl+F5).",
            ],
        },
        {
            "sintomo": "Una persona apre la pagina ma non trova la voce nel menu (o la voce porta ad «Accesso negato»)",
            "fare": [
                "Apri «Menu del portale» e in «Guarda il menu come» cerca la persona: la scheda della voce dice se la vede e perché.",
                "Se la voce è in «Da sistemare» con «È rimasta legata al vecchio menu», premi «Sistema da solo».",
                "Se non può aprire la pagina, dalle l'accesso in «Ruoli e permessi»: la voce compare da sola.",
                "Per sistemare tutte le voci in un colpo, dal terminale: riallinea_permessi_menu (elenco), poi --apply. Il menu si aggiorna entro 5 minuti.",
            ],
        },
        {
            "sintomo": "L'Audit Log sembra fermo o pieno di righe «senza utente»",
            "fare": [
                "Il filtro «Chi» deve essere su «Persone»: con «Tutte le voci» le azioni delle persone si perdono fra migliaia di righe dei processi automatici.",
                "Le righe di login, logout e 2FA scritte prima del 27/10/2026 non hanno l'utente collegato (solo il nome): "
                "per cercarle usa «Cerca» col nome o l'azione login_ok.",
            ],
        },
        {
            "sintomo": "Il database cresce troppo o il Monitoraggio segnala «audit_growth»",
            "fare": [
                "Dal terminale: hub_backup_doctor. Guarda «Top modelli»: un modello tecnico con molte righe va proposto per l'esclusione (modifica di core/audit_policy.py tramite PR).",
                "audit_archive --plan per vedere quanto spazio si libera; il --run lo lancia il responsabile.",
                "Non fare SHRINK del database: lo spazio liberato viene riusato.",
            ],
        },
        {
            "sintomo": "Un link «Apri…» in una mail del portale apre il login invece di entrare da solo",
            "fare": [
                "I link delle mail (anomalie, assenze, formazione, checklist, scadenze, specifiche, procedure, SOC, Suggestion Corner, KICK-OFF, avviso IT, automazioni) passano dall'accesso Windows quando LDAP è attivo e in «Login» il pulsante «Accedi con credenziali Windows» è «Visibile»: dai PC del dominio si entra da soli e si arriva alla pagina.",
                "Da telefono o da PC fuori dominio si apre il login normale, che dopo l'accesso porta comunque alla pagina: è il comportamento previsto.",
                "Se succede da un PC del dominio: il portale deve stare tra i siti intranet del browser (criterio di gruppo, IT). Con il pulsante Windows «Nascosto» i link restano diretti senza accesso automatico.",
                "I link di approvazione a token e le etichette QR non cambiano: restano diretti.",
            ],
        },
    ],
}
