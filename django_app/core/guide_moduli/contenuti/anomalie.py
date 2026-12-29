GUIDA = {
    "slug": "anomalie",
    "titolo": "Gestione anomalie",
    "area": "Produzione e operations",
    "sintesi": "Controllo degli ordini di produzione per blocchi di seriali, anomalie con foto e decisione del capocommessa.",
    "parole": "anomalia anomalie seriale seriali op ordine produzione capocommessa collaudo",
    "url": "gestione_anomalie_page",
    "prefissi": ("/gestione-anomalie", "/api/anomalie/"),
    "dettaglio": [("Guida completa Gestione anomalie", "/gestione-anomalie", "?guida=1")],
    "uso": [
        {
            "id": "flusso",
            "titolo": "Il percorso in breve",
            "blocchi": [
                ("passi", [
                    "Apri Gestione anomalie e cerca l'ordine di produzione (OP).",
                    "Crea un blocco di seriali da controllare (singoli, elenco o intervallo).",
                    "Per ogni problema trovato aggiungi un'anomalia: descrizione e foto (trascina il file o incollalo con Ctrl+V).",
                    "Indica se l'anomalia riguarda tutti i seriali del blocco o solo alcuni.",
                    "All'avvio del controllo vedi a chi andrà la mail; con «+ Aggiungi altro capocommessa» o «+ Aggiungi "
                    "persona» metti in copia altri colleghi presenti in anagrafica; nello stesso riquadro compaiono le "
                    "liste di Configurazione → Notifiche che ricevono il riepilogo, e il riquadro torna nel riepilogo "
                    "finale.",
                    "Invia: il capocommessa riceve la mail e decide dal portale o dal collegamento nella mail.",
                    "Nella mail del controllo e nel riepilogo «Apri nel portale» apre l'OP in Gestione anomalie: dai PC "
                    "aziendali entri in automatico con l'utente Windows, altrove si apre il login e poi l'OP.",
                    "Nel portale e nella pagina della mail «Applica la stessa decisione anche a» copia la decisione sullo "
                    "stesso blocco, su tutte le anomalie aperte o su quelle scelte a mano (le già decise solo se "
                    "spuntate), con un riepilogo da confermare prima del salvataggio.",
                ]),
                ("p", "Stesse anomalie su un altro OP? In Gestione anomalie premi «Clona» nella scheda dell'OP, spunta "
                      "le anomalie da copiare e «Continua»: il nuovo OP arriva con P/N, capocommessa e CAR già scritti "
                      "(manca il numero) e i blocchi copiati si caricano uno alla volta, da controllare e salvare. Gli "
                      "allegati si copiano solo se lo scegli sull'anomalia. Foto e PDF allegati si aprono nel browser solo se il "
                      "contenuto è davvero un'immagine o un PDF; ogni altro file (o un file con l'estensione sbagliata) si scarica."),
                ("p", "OP sbagliato? Nella pagina di inserimento clicca sul numero dell'OP o sul P/N nella barra in alto (hanno la matita ✎), cerca l'OP giusto per numero, P/N, capocommessa o CAR e premi «Passa a …». Il controllo continua sul nuovo OP: le anomalie già salvate passano con lui (solo se nessuna è stata ancora gestita dal capocommessa) e il blocco che stai scrivendo resta com'è. Quelle già comunicate arrivano al capocommessa del nuovo OP nel riepilogo delle modifiche. A controllo terminato si spostano le singole anomalie con «✂ Taglia»."),
                ("p", "Un'anomalia inserita per sbaglio la elimina solo chi l'ha inserita («Elimina»); «✂ Taglia» "
                      "la sposta su un altro S/N dello stesso OP o di un altro OP (anche chi può modificare l'OP). "
                      "Si fanno dal controllo (anomalia aperta nel blocco) o dalla card «Segnalazione» di Gestione "
                      "anomalie, e si può solo finché nessuno ci ha lavorato: niente decisione del capocommessa, niente presa in carico dal link della mail, niente risposte del cliente o azioni registrate."),
                ("p", "Numero o dati dell'OP scritti male (numero, P/N, fase, capocommessa, CAR, note, collaudo di "
                      "benestare)? In Gestione anomalie, nella scheda dell'OP in cima alla colonna Anomalie, «Modifica OP» "
                      "apre una finestra per correggerli. C'è per gli OP creati dal portale e la vedono il controllore che "
                      "l'ha creato, il capocommessa dell'OP e chi ha i permessi in Configurazione liste; chiede il «Motivo "
                      "della modifica». Con il numero nuovo passano anomalie, controlli e cronologia; la modifica "
                      "resta nella «Cronologia azioni» dell'OP."),
                ("p", "Guide rapide con le immagini delle pagine, da scaricare in PDF: dal pulsante «? Guida» di "
                      "qualunque pagina Anomalie scegli «Guida del controllore» o «Guida del capocommessa / CAR»."),
                ("p", "Un OP nuovo (da «+ Nuovo OP» o da «Clona») si crea solo quando salvi il primo blocco di "
                      "anomalie: chi esce prima non lascia OP vuoti. Se il numero è già usato la pagina lo dice prima "
                      "di andare avanti. Quello che scrivi si salva comunque in bozza, e una bozza ferma da 15 minuti "
                      "manda al controllore una mail con il contenuto e il link per riprendere."),
                ("p", "Gestione anomalie mostra solo gli OP che ti riguardano: quelli di cui sei capocommessa o CAR, "
                      "quelli dove hai aperto un'anomalia e quelli che il tuo ruolo ti fa vedere (team o tutti). Di "
                      "partenza il filtro è «Con aperte»; «In carico a me» tiene gli OP di cui sei capocommessa o CAR "
                      "(e, per i referenti RDC di Configurazione, quelli con anomalie aperte da aprire RDC o da "
                      "segnalare al cliente), "
                      "«Tutti» mostra anche quelli con sole anomalie chiuse."),
                ("p", "Se scrivi una nota nella decisione, l'avanzamento non può restare «In attesa»: va scelto uno "
                      "stato diverso, nel portale come nella pagina della mail."),
                ("p", "«Tempi ed esiti», nel dettaglio dell'anomalia, mostra i tempi in ore lavorate, 08:00–18:00 dei giorni "
                      "lavorativi (risposta "
                      "del capocommessa, attesa del cliente, esecuzione, risoluzione) e serve a registrare la risposta "
                      "del cliente e l'azione effettuata (rilavorazione, scarto…) con mail, foto e documenti allegati. "
                      "Con «Azione di recupero» l'anomalia si chiude solo registrando l'azione effettuata; dopo una "
                      "rilavorazione o riparazione serve «Pezzo riverificato conforme». In Statistiche i tempi per "
                      "capocommessa."),
                ("p", "«Non voglio più aggiornamenti su questo OP», in fondo alla mail di decisione e al riepilogo, "
                      "chiede conferma nel portale e vale solo per chi è collegato e solo per quell'OP. La mail con il "
                      "link di decisione continua ad arrivare a chi deve decidere. «Aggiornamenti per OP» nel Menu "
                      "Anomalie elenca gli OP silenziati e permette di riattivarli."),
                ("p", "Le decisioni prese nel portale (anche l'azione effettuata di «Tempi ed esiti») partono in "
                      "un'unica mail di riepilogo dopo 5 minuti senza salvataggi sull'OP (Configurazione → Notifiche), "
                      "con lo stato attuale di ogni anomalia e «chiusa» nell'oggetto quando lo è; la barra «N decisioni in attesa di invio» in "
                      "Gestione anomalie permette di mandarle subito con «Invia ora»."),
                ("p", "Il dettaglio dell'anomalia ha tre blocchi: «Controllore · segnalazione» (con «Dove sono i "
                      "pezzi?»), «Capocommessa» (flag RDC, cliente, terzista, CAR, pezzi precedenti; «Segnalato» se la "
                      "segnalazione l'ha fatta lui, automatico per il CAR; avanzamento, note, allegati) e «Decisione "
                      "qualità» (numero RDC, «Avanzamento qualità» configurabile, note, allegati, «Segnalato» se il "
                      "capocommessa non l'ha fatto, «Chiudi l'anomalia», «Richiedi info aggiuntive»; «Applica anche a» la porta su stesso S/N, tutto l'OP o scelte a mano, anche solo per il numero RDC). Dopo "
                      "«Segnalato» l'anomalia aspetta la risposta (anche con il numero RDC), in carico a chi ha segnalato: "
                      "«Registra risposta…» chiede l'esito e poi chiude oppure affida il passo successivo a una persona "
                      "con scadenza («Tocca a …», «Segna fatto…»). Le richieste di informazioni vanno nei due sensi "
                      "(«Chiedi informazioni…»), con «Risposta entro il» (riepilogo modifiche: una conversazione per OP in Outlook, non a chi ha fatto le modifiche; nessun sollecito automatico; una mail per persona e OP con tutte le domande); ogni finestra del giro ha "
                      "il campo «Allegati» (mail, foto, report), che finiscono fra gli allegati dell'anomalia. Ogni riquadro allegati (segnalazione, decisione, qualità, finestre, pagine dal link della mail) accetta i file trascinati e quelli incollati con Ctrl+V dopo un clic nel riquadro. «In carico a me» mostra "
                      "solo gli OP e le anomalie che toccano a te (capocommessa, qualità, CAR segnalato, controllore a "
                      "cui sono chieste informazioni). Il link della mail fa lo stesso, con le stesse scelte (avanzamenti di "
                      "Configurazione, «A quale CAR?», «A chi chiedi le informazioni?», «Pezzi precedenti al benestare») e accetta allegati, anche .msg ed "
                      ".eml; un secondo link permette di rispondere alle richieste della qualità senza accesso."),
                ("p", "La riga «In carico» del dettaglio dice a chi tocca l'anomalia. Capocommessa e CAR dell'OP, i CAR "
                      "segnalati e gli amministratori possono «Cambia incaricato»: scelgono la persona e l'anomalia "
                      "passa subito a lei al posto di chi la aveva (notifica subito; la mail parte dopo 10 minuti senza "
                      "nuove affidate, una sola per persona e OP; «In carico a me», può fare quello "
                      "che faceva lui, compresa la decisione qualità); «Torna di serie» lo toglie. Il "
                      "capocommessa si cambia da «Cambia» nella scheda dell'OP (o da «Cambia incaricato» quando "
                      "l'anomalia è in mano al capocommessa): di serie vale per tutto l'OP, anche per le anomalie "
                      "che si apriranno e per le mail dell'OP; «Solo alcune anomalie / S/N» lo limita a quelle "
                      "spuntate. A chi passa "
                      "l'anomalia in ogni momento lo decide la tabella «Chi ha in carico l'anomalia» (Configurazione → "
                      "Qualità): per fase, avanzamento qualità, «Aprire RDC», da segnalare / segnalato (cliente, "
                      "terzista, CAR) e avanzamento (le voci della lista «Avanzamenti», anche quelle aggiunte dopo, più «Azione di recupero» e «Apertura ORE/RIPI») si sceglie un ruolo "
                      "o una persona; vale la prima riga che corrisponde. Prima della tabella vale «Poi passa a» "
                      "della decisione del capocommessa (pulsanti sotto «Avanzamento»: capocommessa, CAR dell'OP, "
                      "controllore, qualità o una persona; «Azione di recupero» propone il CAR dell'OP), finché "
                      "l'avanzamento resta quello: chi viene scelto riceve notifica e mail."),
                ("p", "La «Storia» di un'anomalia la vede chi vede l'OP: oltre agli eventi permette "
                      "«Aggiungi nota» sotto un evento e «Cambia incaricato». Gli eventi "
                      "registrati non cambiano."),
                ("p", "La colonna «Conversazione», a destra in Gestione anomalie, è la chat dell'anomalia: messaggi, file, "
                      "domande e passaggi in ordine di tempo, con i non letti. «Tutto l'OP» mostra tutte le conversazioni "
                      "dell'ordine, in «Elenco» o in «Chat unica» divisa per codice AN, più una generale. Scrive chi vede "
                      "l'OP; le «Note interne» le vede solo la qualità. Con «@» si citano solo le persone abilitate a Gestione anomalie: la notifica arriva anche a chi le ha spente nelle sue preferenze. Chi è citato e chi ha l'anomalia "
                      "in carico ricevono una mail sola per OP, 10 minuti dopo l'ultimo messaggio, senza quelli già letti. "
                      "Su un'anomalia chiusa la mail va al capocommessa, a chi l'ha segnalata e a chi l'ha chiusa. Accanto a "
                      "«Invia» leggi chi la riceve; i pulsanti «@Nome» propongono chi citare. Un messaggio non riapre "
                      "l'anomalia: se c'è ancora da lavorarci serve «Riapri anomalia». "
                      "Le «Azioni» sopra il messaggio («Decidi», «Decisione qualità», «Cambia incaricato», «Riapri anomalia», «Correggi (resta chiusa)») sono "
                      "gli stessi comandi della scheda. "
                      "Da qui si scrivono anche «Domanda», «Risposta» e «Passo fatto»; «Affida come compito» trasforma un "
                      "messaggio in un compito con scadenza; «Parlane» cita una quota CMM o una sezione. I «Messaggi rapidi» "
                      "scrivono una frase pronta; «Rispondi» nella mail apre la conversazione senza accesso (link personale, "
                      "14 giorni, una risposta)."),
                ("p", "Il menu «Vista» delle colonne Ordini (Elenco, Coda di lavoro, Per capocommessa, Per controllore, Tabella) e "
                      "Anomalie (Per S/N, Per stato, Percorso, Per ruolo, Tabella, Pezzi) cambia il modo di vederle. "
                      "«Per controllore» raggruppa per chi ha inserito le anomalie, con quante ne ha aperte: aprendo un OP da lì "
                      "si vedono solo le sue («Solo di … ✕» toglie il filtro). Il nome del controllore si trova anche dalla ricerca. "
                      "«Per S/N» divide l'OP per fase di controllo, la più recente in alto, con controllore e caporeparto; "
                      "«Pezzi» ha una riga per S/N e una colonna per fase. Le sezioni si chiudono con un clic sul titolo. "
                      "«Registro attività» (amministratori e «Supervisori») elenca in frasi chi ha fatto cosa: "
                      "inserimenti, clonazioni, modifiche con i campi cambiati, chiusure, allegati, cambi di incaricato "
                      "ed eliminazioni, con filtri; «Storia» nel dettaglio lo apre sull'anomalia."),
                ("p", "Un allegato tolto con «Elimina» non viene cancellato: resta in «Allegati tolti», sotto gli "
                      "allegati della segnalazione, e chi può toglierlo lo rimette con «Ripristina». Gli allegati "
                      "tolti non compaiono in mail, report e copie."),
                ("p", "Le foto ingrandite in Gestione anomalie si scorrono in sequenza su tutto l'elenco a video: "
                      "dopo l'ultima foto di un'anomalia si passa alla prima della successiva (anche con ← e →), "
                      "le anomalie senza foto si saltano e il dettaglio segue l'anomalia mostrata."),
                ("p", "Il controllore, per ogni blocco, indica «Dove sono i pezzi?» e, per ogni anomalia, può scegliere "
                      "«Che cosa hai trovato?» (misura fuori tolleranza, difetto sul pezzo, marcatura/documenti): si "
                      "aprono solo i campi di quel caso, con l'esito della misura calcolato subito, i pulsanti dei "
                      "simboli e il riferimento a disegno, sezione e fase. Le misure si possono anche "
                      "proporre da uno screenshot delle righe del protocollo ZEISS incollato con Ctrl+V nel riquadro "
                      "«Dal report ZEISS» (l'immagine non viene allegata; le righe proposte si confermano a mano). Con «📄 Dal report CMM (PDF)» "
                      "si caricano invece i report completi in PDF (uno per S/N), oppure si sceglie uno dei report dell'OP già letti "
                      "dalla cartella Collaudo (elencati nel pannello; da Controllo dimensionale «Apri segnalazione anomalia» lo apre "
                      "già pronto, anche con le sole quote spuntate là): un pannello laterale mostra, sotto la loro descrizione e con «Cerca quota o descrizione», tutte le righe lette "
                      "dal testo del PDF, con le fuori tolleranza già spuntate, e «Inserisci N anomalie» crea un'anomalia per riga sul "
                      "S/N del report; se il report è di un altro OP o di un altro P/N compare un avviso. Le righe sono raggruppate per "
                      "titolo del report («Titolo › Sottotitolo»), gli angoli in gradi/primi/secondi sono letti in gradi decimali, e "
                      "«da verificare» segnala le righe in cui l'esito calcolato non coincide con l'eccedenza scritta nel report. «📝 Da elenco» trasforma ogni riga di un file di testo (o incollata) in un'anomalia; "
                      "«📋 Copia difetti da un S/N» porta le anomalie di un S/N, anche di un blocco già salvato, su altri S/N. "
                      "Un caso già scelto in «Che cosa hai trovato?» non sparisce più mentre si scrive. Il capocommessa li vede nella mail e nel "
                      "riquadro «Dal controllore». Se sull'OP c'è già un controllo aperto il portale propone di "
                      "riprenderlo; i controlli vuoti si chiudono da soli dopo 24 ore."),
                ("p", "Nella decisione ci sono anche «Segnala a terzista», gli «Allegati della "
                      "decisione» e «Segnala a CAR»: scelti uno o più CAR in «A quale CAR?», al salvataggio ricevono "
                      "una mail con l'anomalia e il link (Configurazione → Notifiche → «Segnala a CAR»). Data e "
                      "nome di «Segnalato…» li riporta il riepilogo successivo. In «A quale CAR?» nessun CAR è scelto di serie: la mail va "
                      "solo a quelli spuntati, il CAR dell'OP riceve già il riepilogo. Gli "
                      "allegati della decisione si caricano anche ad anomalia chiusa."),
                ("p", "Un'anomalia chiusa la riapre chi ne è incaricato (capocommessa, CAR, controllore che l'ha "
                      "segnalata, chi può modificare l'OP) con «Riapri anomalia»: torna «In attesa». Senza riaprirla, "
                      "«✎ Correggi (resta chiusa)» permette al controllore di correggere il testo e al capocommessa le "
                      "note, con il motivo, che resta nella Cronologia. Accanto al "
                      "numero dell'OP, in cima al dettaglio, c'è il P/N."),
                ("p", "La guida completa, con ogni schermata, è nel collegamento in cima."),
            ],
        },
    ],
    "admin": [
        {
            "id": "config",
            "titolo": "Configurazione",
            "blocchi": [
                ("ul", [
                    "Chi è capocommessa e chi riceve le mail si decide con i ruoli del modulo e in Anagrafica.",
                    "I nominativi (capi commessa, capi reparto, referenti, persone aggiunte o escluse, CAR scelti) sono "
                    "nel formato COGNOME NOME, come nel resto del portale. Per il modulo un nome scritto in un altro "
                    "ordine è la stessa persona: «Mario Rossi» aggiunto a mano o arrivato da un OP vale come «ROSSI MARIO» "
                    "(esclusioni, «In carico a me», mail «Segnala a CAR» senza doppioni).",
                    "«Campi del blocco del controllore» (Configurazione, in cima): per ogni parte nuova di Apertura "
                    "segnalazione «Visibile: Sempre / Mai / Solo se…» con gruppi di controllori («Chi fa cosa»: CMM, visivo…), "
                    "persone, ruoli operativi, parole della fase "
                    "(es. CMM) e tipo di difetto dell'anomalia; l'«Anteprima dal vivo» mostra la scheda come la vedrebbe un "
                    "controllore scelto in «Vedi come»; vale subito, senza rilasci.",
                    "«Fasi del controllo proposte» (Configurazione, una per riga): il controllore le vede in «Fase del "
                    "controllo» insieme a quelle già usate sull'OP e alle più usate negli ultimi controlli; può sempre "
                    "scriverne una nuova.",
                    "«Messaggi rapidi» (Configurazione, uno per riga): i pulsanti sopra il testo della Conversazione e della "
                    "pagina «Rispondi» aperta dalla mail. Lista vuota: nessun pulsante.",
                    "«Referenti RDC / segnalazione cliente» (Configurazione, un nome o email per riga, con «Aggiungi» "
                    "dall'anagrafica): queste persone vedono in «In carico a me» gli OP con anomalie aperte da aprire "
                    "RDC o da segnalare al cliente e possono modificarne le anomalie (decisione, numero RDC, allegati). "
                    "Sono la «Qualità»: prendono la decisione qualità e chiudono. «Avanzamento qualità» e «Il "
                    "capocommessa può chiudere le anomalie» si impostano nella stessa pagina. Con lo "
                    "stato «In attesa di ulteriori informazioni» il referente la rimanda al capocommessa, spunte comprese.",
                    "La mail «Segnala a CAR» va al CAR solo se il nominativo corrisponde a un solo utente e ha l'email "
                    "di notifica in anagrafica; si spegne in Configurazione → Notifiche.",
                    "Con «Ruoli e permessi» acceso l'ambito delle celle anomalie decide chi vede e modifica: «Tutti» "
                    "ogni OP, «Team» gli OP del team (capocommessa, CAR o autori delle anomalie nel team), «Propri» "
                    "solo i suoi. Capocommessa e CAR modificano sempre i propri OP (regole CC/CAR del modulo). Di "
                    "serie: Qualità modifica tutto, Caporeparto il suo team, Ingegneria e Controllo qualità aprono "
                    "segnalazioni ovunque ma modificano solo i propri OP (migrazione core 0106 del 02/11/2026).",
                    "Configurazione → Notifiche → «OP silenziati dalle persone» elenca chi ha chiesto di non ricevere "
                    "più gli aggiornamenti di un OP, con «Riattiva». Il silenzio non ferma la mail di decisione a chi "
                    "deve decidere, la lista RDC e «Segnala a CAR». Un indirizzo delle liste senza utente nel portale "
                    "non può silenziarsi da solo: si toglie dalla lista.",
                    "La mail al capocommessa parte una sola volta, a fine controllo; se il controllo resta fermo il "
                    "controllore riceve un promemoria (notifica + mail con riepilogo, default 15 minuti) e la mail parte "
                    "da sola dopo il tempo di invio automatico (default 1 ora). I due tempi si cambiano in "
                    "Configurazione → Notifiche → «Orari e soglie».",
                    "Il blocco che il controllore sta scrivendo si salva da solo come bozza e torna con «Riprendi» "
                    "(senza gli allegati).",
                    "Controllo condiviso: in cima ad «Apertura segnalazione» il riquadro «Controlli da riprendere» elenca, "
                    "su tutti gli OP dove la persona può aprire segnalazioni, i controlli aperti (anche già salvati) e i "
                    "terminati da meno di 7 giorni con anomalie aperte. Con «Partecipa» più persone lavorano sullo stesso "
                    "controllo (anche su un OP ancora in creazione): ognuno scrive il suo blocco, i blocchi salvati "
                    "compaiono a tutti entro pochi secondi, «Insieme a te» mostra chi c'è e chi sta scrivendo. Chi l'ha "
                    "aperto non lo perde e riceve un avviso; il passaggio resta nel controllo e nel log "
                    "(anomalie_controllo_partecipa). «Termina controllo» lo preme chiunque: chiude per tutti, gli altri "
                    "ricevono un avviso, i blocchi non salvati restano in bozza.",
                    "Controllo terminato con anomalie ancora aperte: chi può aprire segnalazioni sull'OP lo ritrova in "
                    "«Fasi già controllate su questo OP» e con «Apri e modifica» aggiunge i seriali rimasti (es. turno dopo). "
                    "Il controllo torna in corso e chi lo riapre partecipa; chi l'aveva aperto riceve un avviso, la riapertura "
                    "resta nei passaggi e nel log (anomalie_controllo_riaperto). A «Termina controllo» la mail riporta "
                    "solo le anomalie nuove. Con tutte le anomalie chiuse non si riapre più.",
                    "Nuova fase sullo stesso OP: un altro controllore apre «Nuova fase di controllo», le anomalie sono nuove. "
                    "Il «Caporeparto di questa fase» (dai «Capi reparto» di Configurazione collegati a un utente del portale) "
                    "sostituisce il CAR dell'OP solo per le anomalie di quella fase: mail, «In carico», accesso all'OP. "
                    "L'incaricato scelto a mano prevale. Il cambio è nel log (anomalie_controllo_car).",
                    "La mail del controllo la spedisce il modulo stesso: al capocommessa dell'OP, con il CAR in copia "
                    "più le persone che l'operatore aggiunge (solo dall'anagrafica, con email di notifica, max 10). "
                    "Tutte le mail del modulo stanno in Configurazione → Notifiche: quando partono, chi le riceve, "
                    "interruttori, orari, liste di destinatari fissi e indirizzo della mail «nuova anomalia fuori da "
                    "un controllo». La stessa vista è in Automazioni → Notifiche di sistema: un dato solo, due pagine.",
                    "Ogni tipo di mail del modulo è anche un flusso in Automazioni → Notifiche di sistema (voci "
                    "«Anomalie - …»): da «Modifica» la spegni, aggiungi o togli destinatari e CC, cambi oggetto e testo. "
                    "Per riepilogo modifiche, resoconto, difetto ricorrente e digest il blocco «Impostazioni del modulo» "
                    "mostra le liste di Configurazione → Notifiche: cambiarle da una parte le cambia anche dall'altra. "
                    "Una mail fermata dal flusso non viene ritentata; «Reinvia» dal log la rispedisce comunque.",
                    "La vecchia regola Automazioni «AU-MAIL-ANOMALIE anomalia modificata» è spenta: il riepilogo "
                    "delle modifiche lo manda il modulo, 5 minuti dopo l'ultima modifica sull'OP.",
                    "I pulsanti «Apri nel portale» delle mail puntano all'indirizzo del portale (SITE_URL) passando "
                    "dall'accesso Windows (/login/windows/) quando LDAP è attivo e il pulsante «Accedi con credenziali "
                    "Windows» è visibile nel login; altrimenti puntano direttamente alla pagina, che chiede il login.",
                ]),
            ],
        },
        {
            "id": "svuota",
            "titolo": "Svuotare i dati di collaudo",
            "blocchi": [
                ("ul", [
                    "Dal portale chi ha inserito un'anomalia la elimina solo finché nessuno l'ha gestita (resta nel "
                    "registro attività); per togliere i dati di prova si usa, sul server, il "
                    "comando «manage.py svuota_anomalie». Da solo conta quante righe toccherebbe; con «--esegui» "
                    "cancella davvero.",
                    "Cancella tutte le anomalie e gli OP, le NC con azioni e allegati, i controlli, le schede "
                    "qualità, le richieste di informazioni, gli incaricati, il registro delle mail e delle azioni e "
                    "le cartelle degli allegati. Con "
                    "«--mantieni-op» gli OP restano.",
                    "Non tocca la configurazione: tipi difetto, ruoli, regole di accesso e impostazioni delle "
                    "notifiche restano come sono.",
                    "Non si torna indietro: fai prima il backup del database.",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "L'anomalia non si chiude da sola (o «Chiudi» dà errore)",
            "fare": [
                "Con «Aprire RDC» serve il numero RDC e, se spuntati, «Segnalato al cliente/terzista».",
                "Dopo «Segnalato» si aspetta la risposta: usa «Registra risposta…» (o «Chiudi l'anomalia» a mano). "
                "Un compito ancora aperto («Tocca a …») la tiene aperta finché non è «Fatto».",
                "Una richiesta di informazioni ancora aperta o lo stato «In attesa di ulteriori informazioni» tengono "
                "aperta l'anomalia: prima si risponde.",
                "Se il capocommessa sceglie «In attesa di ulteriori informazioni» e non si salva: manca, in «Poi passa a», "
                "la persona a cui chiedere le informazioni.",
                "Senza RDC, «In attesa risposta cliente/terzista» la tiene aperta finché non scegli lo stato definitivo.",
                "Prima decisione «Azione di recupero»: si chiude solo registrando l'azione effettuata in «Tempi ed esiti».",
                "«Chiudi l'anomalia» con una nota chiede lo stato di avanzamento: non si chiude «In attesa».",
                "«Chiudi l'anomalia» e «Segnala e chiudi l'anomalia» sono in «Poi passa a» e ci sono solo se in "
                "Configurazione il capocommessa può chiudere.",
            ],
        },
        {
            "sintomo": "«＋ Crea SMO» è grigio o non c'è",
            "perche": "lo usa solo chi ricopre un ruolo della casella Redattore (Impostazioni SMO) e può modificare l'OP; "
                      "non c'è sulle anomalie chiuse.",
            "fare": [
                "Impostazioni SMO › Redattore: spunta il ruolo che la persona ricopre in anagrafica (es. Capocommessa).",
                "Un'anomalia chiusa va riaperta prima di collegarla a una SMO.",
            ],
        },
        {
            "sintomo": "In «Nuova SMO» manca una persona in «Chi esegue»",
            "perche": "l'elenco sono le persone che ricoprono oggi un ruolo della casella Esecutore delle Impostazioni SMO.",
            "fare": [
                "Impostazioni SMO › «Chi firma le caselle del MOD.003» › Esecutore: «Chi compare oggi» mostra chi c'è.",
                "Per aggiungere qualcuno spunta il suo ruolo e salva, oppure assegnagli il ruolo in Anagrafica › Ruoli.",
            ],
        },
        {
            "sintomo": "In Gestione non vedo «Analisi quota» o «Quote del pezzo», o il pannello dice che serve un permesso",
            "fare": [
                "I pulsanti compaiono solo se l'OP ha report CMM letti dalla cartella Collaudo e l'anomalia ha delle misure.",
                "«non collegata al report CMM» accanto a una misura: è stata scritta a mano, non presa dal report. "
                "Si collega da «Quote del pezzo» con «+ Aggiungi».",
                "Il pannello di «Analisi quota» mostra l'analisi interattiva (filtri, zoom, note) solo per le quote "
                "che hanno già un'analisi; per le altre restano i valori del pezzo e l'andamento.",
                "Il pannello chiede il permesso di Controllo dimensionale: va dato al ruolo dei capocommessa.",
                "«~» accanto a «Anomalia N» = anomalia nata prima del collegamento, riconosciuta dal nome della caratteristica e dal S/N.",
                "«+ Aggiungi» non c'è sulle quote già in un'anomalia e non funziona su un'anomalia chiusa o che descrive un difetto.",
            ],
        },
        {
            "sintomo": "Dal report CMM (PDF) una riga è nel gruppo sbagliato o ha «da verificare»",
            "fare": [
                "Confronta la riga con il PDF: il portale usa i titoli del report, e un testo senza misure allineato ai "
                "nomi diventa sottotitolo solo se la misura sotto ha un nome suo.",
                "«da verificare» vuol dire che l'esito calcolato e l'eccedenza («+/-») del report non coincidono: vale il report.",
                "Le anomalie già inserite tengono il gruppo letto allora: per correggere elimina le righe e ricarica il PDF.",
            ],
        },
        {
            "sintomo": "Nella scheda dell'OP non compare «Modifica OP»",
            "fare": [
                "Il pulsante c'è per gli OP creati dal portale («+ Nuovo OP») e lo vedono il controllore che l'ha "
                "creato, il capocommessa dell'OP e chi ha i permessi in Configurazione liste (anche gli «Utenti extra "
                "autorizzati modifica»). Gli OP del gestionale non si modificano da qui, li corregge chi gestisce il "
                "gestionale.",
                "Il pulsante è nella scheda dell'OP in cima alla colonna Anomalie, accanto a «Clona», non sulla riga a sinistra.",
                "Per anomalie finite sull'OP sbagliato usa «✂ Taglia»; «Modifica OP» serve se è sbagliato il numero "
                "dell'OP stesso.",
            ],
        },
        {
            "sintomo": "Salvando il blocco esce «righe scritte a mano ripetono quote già inserite dal report CMM» o «Una sola misura per più pezzi»",
            "perche": "lo stesso difetto scritto due volte obbliga il capocommessa a decidere più volte; un valore unico per "
                      "più pezzi non dice quanto misura ogni S/N.",
            "fare": [
                "Righe doppie: «Togli le righe doppie e salva» tiene quelle del report. Le righe con allegati non si tolgono "
                "da sole: sposta prima l'allegato sulla riga del report.",
                "Misura unica: «Scrivi il valore di ogni pezzo» aggiunge una riga per S/N da completare.",
                "Se sono davvero difetti diversi, «Va bene così: salva».",
            ],
        },
        {
            "sintomo": "«+ Nuovo OP» rifiuta il numero",
            "perche": "dal 04/12/2026 il numero segue lo schema causale/anno/numero: causale fra quelle della "
                      "Configurazione liste («Causali doc.»), anno a quattro cifre, numero solo cifre. Prima passava "
                      "qualsiasi testo e sono nati OP come «OP/2026/1729/2026/AW5025».",
            "fare": [
                "Nel campo Numero scrivi solo il numero dell'OP (es. 1729): niente anno, P/N o codice cliente.",
                "Una causale nuova la aggiunge chi gestisce la Configurazione liste.",
            ],
        },
        {
            "sintomo": "Salvando esce «Hai aperto tu questa anomalia: la decisione la prende il capocommessa dell'OP o un'altra persona»",
            "fare": [
                "Con «Ruoli e permessi» acceso chi apre un'anomalia non ne decide note, segnalazione al cliente, RDC e "
                "chiusura (chi rileva non decide, EN 9100 §8.7). Testo, S/N e avanzamento si correggono lo stesso.",
                "Il capocommessa o il CAR dell'OP decide anche le anomalie che ha aperto lui: se l'errore esce a un "
                "capocommessa, controlla che sia scritto come capocommessa (o CAR) di quell'OP con lo stesso nome dell'Anagrafica.",
                "Negli altri casi la decisione la prende il capocommessa dell'OP: usa «Poi passa a» per affidargliela.",
            ],
        },
        {
            "sintomo": "Il capocommessa non riceve la mail",
            "fare": [
                "Configurazione → Notifiche: guarda «Ultimo invio» della mail e se il processo risulta spento.",
                "Configurazione → Log attività: cerca la mail, leggi l'errore e usa «Reinvia».",
                "Controlla l'email di notifica del capocommessa in Anagrafica.",
                "Se nessuna mail del portale parte, Manuale di emergenza → «Le mail non partono».",
            ],
        },
        {
            "sintomo": "Una persona in copia non riceve più le mail di un OP",
            "fare": [
                "Configurazione → Notifiche → «OP silenziati dalle persone»: se c'è, l'ha chiesto lei dalla mail.",
                "«Riattiva» sulla sua riga, oppure lo fa da sé da Menu Anomalie → «Aggiornamenti per OP».",
            ],
        },
        {
            "sintomo": "«Apri nel portale» apre il login invece di entrare da solo",
            "perche": "l'accesso Windows automatico funziona solo dai PC del dominio con il portale tra i siti "
                      "intranet del browser; da telefono o fuori rete serve il login.",
            "fare": [
                "Accedi con nome utente e password: dopo l'accesso si apre comunque l'OP.",
                "Se succede da un PC aziendale, prova «Accedi con credenziali Windows» nella pagina di login: se "
                "fallisce anche lì il problema è l'accesso Windows (IT), non la mail.",
            ],
        },
        {
            "sintomo": "Il collegamento nella mail dice che non è più valido",
            "perche": "i collegamenti sono monouso, valgono una settimana e vengono sostituiti dalla mail più "
                      "recente sullo stesso OP.",
            "fare": [
                "Usa il link dell'ultima mail ricevuta per quell'OP.",
                "Il capocommessa può decidere dal portale, aprendo l'OP in Gestione anomalie.",
            ],
        },
        {
            "sintomo": "Salvando la pagina della mail compare «Token di sessione non valido» (HTTP 403, Origin null)",
            "perche": "difetto del portale corretto il 17/10/2026: la pagina pubblica bloccava l'invio del modulo.",
            "fare": [
                "Dopo l'aggiornamento basta riaprire il link della mail e salvare di nuovo.",
                "Nel frattempo la decisione si può prendere dal portale, aprendo l'OP in Gestione anomalie.",
            ],
        },
        {
            "sintomo": "Dopo un aggiornamento del portale capi reparto, capi commessa, liste, logo o modello del Report OP sono tornati vuoti",
            "perche": "fino a ottobre 2026 la configurazione stava in un file dentro la cartella del programma, "
                      "che ogni aggiornamento sostituisce. Ora è salvata nel database e resta.",
            "fare": [
                "Apri Configurazione: al primo accesso il portale recupera da solo l'ultima copia salvata.",
                "Se manca ancora qualcosa, chiedi all'amministratore di sistema di ripristinare la copia del "
                "file della versione precedente.",
            ],
        },
    ],
}
