GUIDA = {
    "slug": "home",
    "titolo": "Primi passi nel portale",
    "area": "Per tutti",
    "sintesi": "Come entrare, muoversi tra i moduli, trovare le cose e chiedere aiuto.",
    "parole": "errore campi svuotati dati persi bozza accesso login password home menu notifiche push telefono conferma elimina annulla cerca profilo scadenzario calendario outlook ics preferiti personalizza azioni rapide scorciatoie tour cataloghi sapere copertine guide tabelle viste colonne filtri schede scorrere lato",
    "url": "dashboard_home",
    "prefissi": ("/dashboard", "/hub/home/", "/profilo", "/notifiche/", "/bacheca/", "/sapere/", "/scadenze", "/report/"),
    "dettaglio": [("Guida della home a stanze", "home_portale:guida"), ("Guida I miei report", "miei_report", "?guida=1")],
    "uso": [
        {
            "id": "entrare",
            "titolo": "Entrare nel portale",
            "blocchi": [
                ("passi", [
                    "Apri il browser (Chrome o Edge) e vai all'indirizzo del portale.",
                    "Scrivi il tuo nome utente aziendale (lo stesso del PC) e la password del PC.",
                    "Se ti viene chiesto un codice, inserisci quello che ti arriva per mail o sull'app (verifica in due passaggi).",
                ]),
                ("nota", "Dopo 5 tentativi sbagliati l'accesso si blocca per un'ora: aspetta e riprova, oppure chiedi all'amministratore di sbloccarti."),
            ],
        },
        {
            "id": "postazione-condivisa",
            "titolo": "Entrare da un PC condiviso (es. «zeiss») con il PIN",
            "blocchi": [
                ("p", "Su alcuni PC si lavora a turno con un solo account del PC. Il portale lì mostra «Chi sei?»: "
                      "ognuno entra con il proprio nome e un PIN personale, e quello che fa resta registrato a sé."),
                ("passi", [
                    "Tocca il tuo nome nell'elenco «Chi sei?».",
                    "La prima volta premi «Imposta il PIN»: scrivi nome utente e password del tuo account (gli stessi di Windows / "
                    "Microsoft 365) e un PIN da 4 a 8 cifre, due volte. «Salva il PIN ed entra».",
                    "Le volte dopo digita il PIN sul tastierino e premi «Entra».",
                    "Quando hai finito premi «Cambio operatore» nella fascia blu in alto (anche «Esci» riporta lì). Dopo i minuti di inattività "
                    "della postazione (di solito 10) si torna comunque a «Chi sei?».",
                ]),
                ("nota", "Niente cifre tutte uguali né sequenze come 1234. Dopo 5 PIN sbagliati il PIN si blocca e ti arriva una mail: "
                         "impostane uno nuovo con «Imposta un nuovo PIN» (serve la password) o chiedi all'amministratore. "
                         "Se il tuo nome non c'è, chiedi all'amministratore di abilitarti su quel PC."),
            ],
        },
        {
            "id": "muoversi",
            "titolo": "Muoversi tra i moduli",
            "blocchi": [
                ("ul", [
                    "La barra in alto contiene i moduli divisi per area. Vedi solo quelli che puoi usare.",
                    "«Moduli» apre l'elenco completo. La stella accanto a un modulo lo aggiunge a «Preferiti», la tendina "
                    "subito a fianco; le stelle della home sono le stesse.",
                    "La stanza «Moduli» della home mostra lo stesso elenco del menu: stesse aree, voci, nomi e ordine.",
                    "In «Moduli» c'è sempre anche la colonna «Sapere»: Home Sapere, Tutti i cataloghi, CN-SGI · Procedure, "
                    "Corsi e dispense, i cataloghi che puoi vedere e Documenti e collegamenti.",
                    "Se la barra non entra nello schermo si adatta da sola: testi un po' più piccoli, ricerca e strumenti "
                    "solo con l'icona e, se serve, le ultime voci in «Altro».",
                    "La lampadina in alto a destra apre il Suggestion Corner.",
                    "Sotto la barra c'è il menu del modulo in cui ti trovi.",
                    "Sotto il menu del modulo c'è il percorso (es. «Home › Anagrafica HR › Formazione aziendale › Corsi»): "
                    "le pagine che hai aperto in questa scheda, nell'ordine. Clic su una tappa per tornarci senza la freccia "
                    "«Indietro»; tasto destro → «Apri link in un'altra scheda» (o clic con la rotella) per aprirla a parte. "
                    "Tornando su una tappa, quelle dopo spariscono; la stessa pagina con altri filtri resta una sola tappa. "
                    "Se arrivi da una mail o da un link, il percorso parte da «Home» e dalla sezione del modulo. "
                    "Ogni scheda del browser ha il suo percorso; tiene al massimo 8 tappe.",
                    "La casetta all'inizio del percorso è la Home. Con più di 5 tappe si vedono la Home, i «…» e le ultime 3: "
                    "clic sui «…» per vedere tutto il percorso in una finestra. Le pagine con un nome generico "
                    "(«Guida», «Impostazioni»…) mostrano accanto il modulo, es. «Guida · Gestione Specifiche». "
                    "Sullo smartphone si vede solo la pagina precedente («‹ Corsi») e i «…» per le altre.",
                    "Il logo in alto a sinistra riporta sempre alla home.",
                    "«Cerca o vai a…» (oppure Ctrl+K) trova una pagina, una persona, un documento, un OP, un FAI, qualunque report del portale, un corso o un'edizione, una mansione, un reparto, un ruolo, una qualifica, un fornitore, una specifica, una scheda di sicurezza, un termine del glossario, un'attrezzatura, un P/N, un audit, una CAR, un riesame, una certificazione, una notizia, una scadenza, una segnalazione, un codice EER o un movimento del registro rifiuti, una competenza o una posizione aperta (solo quelli che puoi aprire) o un processo qualificato (anche per sigla, es. P11TF12) scrivendo il nome. In «Vai a…» compaiono anche le pagine interne dei moduli (es. «Recruiting» di Anagrafica, «Banco consegne» dei DPI) da qualunque pagina, solo quelle che puoi aprire.",
                    "Sotto i risultati di Ctrl+K una riga dice in quante fonti hai cercato e che si vedono al massimo 5 risultati per gruppo "
                    "(per tutti apri il modulo). Le fonti più lente arrivano dopo: «3 fonti in arrivo…» con il cerchio che gira, e i loro "
                    "gruppi si aggiungono da soli, senza rifare la ricerca. Se una fonte non risponde nemmeno così, la riga dice "
                    "«1 fonte non ha risposto». «Dettagli» mostra quali fonti, i tempi e le più lente. Con una frase di più di 6 "
                    "parole, nei dati (persone, asset, corsi, attrezzature…) si cercano le 6 parole più lunghe: la riga dice "
                    "«frase lunga: cercate 6 parole su N» e «Dettagli» elenca quali. Guide e documenti usano tutta la frase.",
                ]),
                ("p", "Dal telefono:"),
                ("ul", [
                    "In fondo allo schermo c'è una barra con quattro pulsanti: «Home», «Cerca» (cerca una pagina, "
                    "una persona, un asset…), «Notifiche» (con il numero di quelle non lette) e «Menu».",
                    "«Menu» apre i moduli. In cima c'è «Cerca nel menu»: "
                    "scrivi parte del nome e restano solo le voci che corrispondono. L'area del modulo in cui sei è già aperta.",
                    "Il menu del modulo è un pulsante sotto la barra: mostra dove sei (es. «Anagrafica · Dashboard»). "
                    "Toccandolo si apre dal basso l'elenco di tutte le voci del modulo, divise per gruppo; "
                    "con più di 8 voci c'è anche «Filtra le voci».",
                    "Il pannello si chiude con la X, toccando fuori o trascinandolo verso il basso.",
                    "Le schede dentro una pagina (per esempio quelle della scheda dipendente o della scheda asset) "
                    "funzionano allo stesso modo: un pulsante con la scheda aperta, che mostra l'elenco delle altre.",
                    "Le tabelle troppo larghe per lo schermo mostrano ogni riga come un riquadro: in alto il nome, "
                    "sotto gli altri dati con il titolo della colonna. I campi vuoti non compaiono; se un campo ha più righe "
                    "(es. le colonne di un profilo SNMP) stanno una sotto l'altra a destra del titolo.",
                    "Le pagine non scorrono di lato: i pulsanti delle testate e i filtri vanno a capo. Solo i grafici e le "
                    "griglie larghe (es. la matrice di Carichi macchina) scorrono di lato dentro il loro riquadro, come le "
                    "tabelle con intestazioni su più righe che non si possono mostrare a riquadri.",
                    "Nei moduli e nei form le colonne affiancate vanno una sotto l'altra: impostazioni, filtri e schede "
                    "si compilano dall'alto in basso, senza campi schiacciati.",
                    "Toccando un campo la pagina non si ingrandisce: i campi sul telefono hanno il testo più grande apposta.",
                    "Pulsanti, filtri a pastiglia, briciole di pane, indici delle guide e sezioni da aprire sono alti "
                    "almeno quanto un dito: si toccano senza prendere la voce accanto.",
                ]),
                ("p", "Prima di eliminare, togliere o fare un'azione che non si annulla, in tutti i moduli il portale "
                      "chiede conferma in una finestra al centro della pagina: il titolo dice cosa succede, sotto "
                      "c'è cosa resta. Il pulsante col verbo (es. «Elimina», rosso se cancella qualcosa) esegue; "
                      "«Annulla», Esc o un clic fuori la chiudono senza fare nulla. Sulle azioni che cancellano "
                      "il cursore parte su «Annulla», così Invio non conferma per sbaglio."),
            ],
        },
        {
            "id": "cerca-domande",
            "titolo": "Cercare scrivendo una domanda",
            "blocchi": [
                ("p", "In «Cerca o vai a…» puoi scrivere anche una frase intera, per esempio «come chiedo un DPI?» o «chi ha la visita in scadenza?»."),
                ("p", "Se nomini un report della Reportistica (per esempio «quanti diplomati ci sono nel report titoli di studio?») l'Assistente lo calcola con i tuoi permessi e risponde con i numeri e il link; i dati retributivi, sanitari e le colonne riservate restano solo nel report."),
                ("def", [
                    ("Sapere", "le risorse della stanza Sapere (documenti, collegamenti, risorse self-help) e i cataloghi il cui titolo, descrizione, "
                               "nome del file o categoria contiene quello che hai scritto. Vedi solo quelli aperti al tuo ruolo."),
                    ("Dalle guide e dai documenti", "i capitoli delle guide, delle procedure, delle schede di sicurezza e il testo dei documenti di Sapere "
                                                    "(PDF, Word, testo) e delle dispense dei corsi che parlano di quello che hai scritto. "
                                                    "Vedi solo quelli che puoi aprire; la guida si apre al suo capitolo, il documento di Sapere si scarica."),
                    ("Chiedi all'Assistente", "apre l'Assistente AI con la tua frase già inviata: risponde con i dati del portale che puoi vedere. "
                                              "Compare in cima quando la frase sembra una domanda (comincia con chi, come, dove, quando… o finisce con «?»)."),
                ]),
                ("nota", "Sotto i risultati una riga dice in quante fonti hai cercato e in quanto tempo, che per ogni gruppo vedi al massimo 5 risultati "
                         "(per vederli tutti apri il modulo) e quali fonti non hanno risposto entro 3 secondi e quindi non sono incluse: riprova tra poco."),
                ("nota", "Subito dopo un riavvio del portale «Dalle guide e dai documenti» può non comparire: l'indice dei documenti si sta caricando, riprova tra poco."),
            ],
        },
        {
            "id": "icone",
            "titolo": "Le icone in alto a destra",
            "blocchi": [
                ("def", [
                    ("?", "apre la guida del modulo in cui ti trovi (questa pagina)."),
                    ("Stella", "l'Assistente AI: fai una domanda in italiano, per esempio «come chiedo un permesso?»."),
                    ("Campanella", "le notifiche. Il numero rosso dice quante non hai ancora letto. In alto le non lette, sotto «Già lette»: "
                     "tocca la riga per aprire la pagina (diventa letta), ✓ la segna letta, 🗄 la archivia. «Tutte» apre la pagina Notifiche, con il filtro «Modulo»."),
                    ("N da approvare", "compare quando qualcosa aspetta una tua decisione: assenze della squadra, DPI, approvazioni dei flussi, richieste di visita, "
                     "spostamenti date, modifiche SGI, segnalazioni di modifica, rilevazioni di sicurezza. Passandoci sopra vedi quante per tipo; "
                     "se è un tipo solo apre quella pagina, altrimenti «Le mie attività»."),
                    ("Il tuo nome", "profilo, preferenze, tema chiaro/scuro, «Segnala un problema» ed «Esci»."),
                ]),
            ],
        },
        {
            "id": "notifiche",
            "titolo": "Scegliere le notifiche (portale, telefono, mail)",
            "blocchi": [
                ("p", "Campanella → «Impostazioni» (indirizzo /notifiche/impostazioni/). Per ogni categoria scegli dove riceverla."),
                ("def", [
                    ("Portale", "la notifica nella campanella. Se la spegni, la categoria non ti arriva da nessuna parte."),
                    ("Push", "la notifica compare anche sul telefono o sul PC, a portale chiuso. Si spunta solo se «Portale» è acceso."),
                ]),
                ("passi", [
                    "Apri le Impostazioni notifiche dal telefono o dal PC su cui vuoi le push.",
                    "In «Notifiche push su telefono e PC» premi «Attiva su questo dispositivo» e consenti le notifiche quando il browser lo chiede.",
                    "Spunta «Push» sulle categorie che ti interessano e premi «Salva preferenze».",
                    "Premi «Invia una prova»: entro qualche secondo arriva «NOVICROM HUB · prova».",
                ]),
                ("ul", [
                    "Ogni dispositivo si attiva a parte; l'elenco «Dispositivi attivi» mostra dove sono attive, «Togli» le spegne.",
                    "Le push si possono attivare già nel primo accesso al portale (passo «Preferenze notifiche»): "
                    "«Attiva su questo dispositivo» e, per ogni categoria, «anche come notifica sul telefono o sul PC».",
                    "«Sicurezza dell'account»: quando entri da un browser o da un PC che non avevi mai usato ti arriva l'avviso "
                    "«🔐 Accesso da un nuovo dispositivo» (campanella, push se la scegli, mail se «Avvisami anche per mail» è acceso). "
                    "Il primo dispositivo che usi non fa scattare avvisi.",
                    "«I miei accessi» (in fondo alla pagina): browser e PC da cui sei entrato, con primo e ultimo accesso e IP. "
                    "Su un accesso che non è tuo premi «Non ero io»: la sessione di quel dispositivo viene chiusa, la sicurezza IT "
                    "riceve un allarme e tu devi cambiare subito la password.",
                    "Su iPhone serve prima «Condividi → Aggiungi alla schermata Home» e aprire il portale da lì (iOS 16.4 o successivo).",
                    "Fuori dalla rete aziendale la push arriva lo stesso ma mostra un testo generico: il dettaglio si legge aprendo il portale.",
                    "«Le mie scadenze nel calendario Outlook»: ogni mattina alle 6:30 il portale aggiorna nel tuo Outlook il calendario "
                    "«Scadenze NOVICROM HUB» (scadute e prossimi 90 giorni). Se cancelli un evento in Outlook non viene rimesso, "
                    "a meno che la scadenza cambi data; togliendo la spunta il calendario si svuota la mattina dopo.",
                    "«Riepilogo scadenze via mail»: ogni mattina dei giorni feriali alle 7:30 le scadenze dello Scadenzario globale che puoi vedere "
                    "(scadute e prossimi 7 o 30 giorni). Se non c'è niente non parte; al massimo una al giorno.",
                ]),
            ],
        },
        {
            "id": "home",
            "titolo": "La home",
            "blocchi": [
                ("p", "La home ti mostra cosa devi fare oggi (richieste da approvare, scadenze, letture), i documenti utili e i collegamenti ai moduli. "
                      "La guida completa della home è nel collegamento qui sopra."),
                ("ul", [
                    "«⚙ Personalizza»: stanza di apertura, riquadri da mostrare (Azioni rapide, Il tuo brief di oggi, News aziendali e, per chi gestisce le consegne DPI, Banco consegne DPI; per chi ha il permesso, Formazione del giorno) e «Rifai il tour».",
                    "«Le mie attività» (stanza «Oggi» e pagina dedicata): tutto quello che è assegnato a te nei moduli, anche senza scadenza (tra le sezioni «SMO da gestire»: schede modifica lavorazione da eseguire, verificare o emettere; per chi configura il SOC «Registro accessi da mettere a norma»: i punti di Conformità rimasti rossi). "
                    "Oltre a KICK-OFF (attività anche senza commessa e sotto-attività), ticket, anomalie, assenze della squadra (da accettare e già accettate), procedure, DPI (le tue richieste e «DPI da gestire»: da approvare, scarpe da ordinare, consegne da preparare) e corsi ci sono «Interventi», "
                    "«Approvazioni e richieste» (modifiche SGI, approvazioni dei flussi, richieste di visita) e «Altre voci assegnate a te» "
                    "(MOD.133 e specifiche, registro OFI, CAR, obiettivi del riesame, Suggestion Corner, attrezzature, checklist chiusure).",
                    "Preferiti: nella stanza «Moduli» tocca ☆ su una tessera; il modulo compare in «I miei preferiti» nella colonna di sinistra (massimo 12).",
                    "Azioni rapide: in «⚙ Personalizza» scegli le tue (azioni come Segnala anomalia o moduli da aprire), le riordini con ↑ ↓ e le togli con ✕, fino a 12; «Torna alle predefinite» rimette quelle del tuo ruolo o del portale. Compaiono solo le pagine che i tuoi permessi ti fanno aprire. Senza scelte vedi lo standard: Le mie attività, Scadenzario e poi anomalie, ticket, assenze, near miss, diario, task, DPI, assistente (al massimo 6).",
                    "La prima volta che entri parte un giro di benvenuto: barra di ricerca, notifiche, assistente, guida, stanze e preferiti.",
                    "Stanza «Sapere»: «Cerca in Sapere» in alto (risorse, procedure, guide e testo dei documenti, più «Chiedi all'Assistente»), poi «Per te» (letture da fare e novità), «Percorsi» (cataloghi, libreria CN-SGI, corsi e dispense) e «Consultazione» (risorse self-help e documenti in un solo scaffale con i filtri per categoria). Vedi solo quello che è aperto al tuo ruolo.",
                ]),
            ],
        },
        {
            "id": "tabelle-viste",
            "titolo": "Tabelle: ordinare, filtrare, allargare, schermo intero",
            "blocchi": [
                ("p", "Le tabelle del portale funzionano tutte allo stesso modo. Sopra, a sinistra, il numero di righe "
                      "(«45 / 1.340 righe» = righe trovate / righe totali); a destra «Colonne ▾», «Viste ▾» e l'icona ⛶ "
                      "dello schermo intero. Le frecce per ordinare e l'imbuto per filtrare compaiono passando con il mouse "
                      "sull'intestazione (restano sempre visibili se attivi). In Anagrafica la casella di ricerca è quella della pagina."),
                ("def", [
                    ("↕ o nome della colonna", "ordina la colonna: primo clic crescente, secondo decrescente, terzo torna "
                     "all'ordine originale. Numeri («1.234,50 €», «35%»), date («26/10/2026», «26 ott 2026») e testi si "
                     "ordinano per quello che sono; le celle vuote («—», «n/d») restano sempre in fondo. Con Maiusc+clic "
                     "ordini su più colonne (il numerino accanto alla freccia dice la precedenza). Su smartphone, dove le "
                     "tabelle diventano schede, usa «Ordina per…» sopra l'elenco."),
                    ("Imbuto nell'intestazione", "filtra la colonna: testo contenuto, un valore dall'elenco, una data, oppure «≥ valore» per i numeri. "
                     "L'imbuto pieno indica un filtro attivo; «Pulisci» lo toglie."),
                    ("Bordo destro dell'intestazione", "trascinalo per allargare o stringere la colonna; doppio clic la adatta al contenuto. "
                     "Da tastiera: Tab fino al bordo, poi frecce ← →. Le larghezze restano salvate per te."),
                    ("Colonne ▾", "scegli le colonne da vedere e trascinale per cambiarne l'ordine. Il portale lo ricorda da solo. "
                     "In fondo al menu «Ripristina colonne predefinite» torna alle colonne e alle larghezze di partenza, "
                     "cioè alla vista comune predefinita se un amministratore l'ha scelta (le viste salvate restano)."),
                    ("Raggruppa ▾ (Security Center)", "divide le righe per il valore di una colonna (es. per PC, per patch, per CVE, per stato): "
                     "ogni gruppo ha una riga con il nome, quante righe contiene e la freccia per aprirlo o chiuderlo; «Apri tutti» e «Chiudi tutti» "
                     "sono in fondo al menu. Dove c'è la selezione multipla, la casella del gruppo seleziona tutte le sue righe. "
                     "Una riga con più valori (es. una patch che corregge due CVE) compare in ogni gruppo: le copie sono più chiare e non selezionabili. "
                     "La scelta resta salvata ed entra nelle viste. Il menu propone solo le colonne che hanno valori ripetuti."),
                    ("Viste ▾", "due elenchi. «Viste comuni · per tutti»: uguali per ogni utente, le salvano gli amministratori; "
                     "quella con ★ è la predefinita, cioè come si apre la tabella per chi non ha cambiato colonne. "
                     "«Le mie viste · solo per me»: le tue, fino a 12 per tabella. "
                     "«＋ Salva la vista attuale…» apre un piccolo modulo: scrivi il nome e premi Salva; colonne, filtri, ricerca "
                     "e ordinamento di adesso entrano nella vista. Gli amministratori scelgono anche «Solo per me» o "
                     "«Per tutti (vista comune)» e, per tutti, «Apri la tabella così per tutti (predefinita)». "
                     "Un clic sul nome la richiama, × la elimina, ☆/★ (solo amministratori) sceglie la predefinita. "
                     "Quando una vista è attiva il pulsante dice «Vista: nome»."),
                    ("⛶ Schermo intero", "porta la tabella a tutto lo schermo, con la sua barra. Esc o «Esci (Esc)» per tornare alla pagina."),
                ]),
                ("p", "Larghezza delle colonne: le tabelle si adattano da sole allo schermo. Le colonne corte (numeri, "
                      "date, importi, codici, pulsanti) si stringono sul loro contenuto, quelle di testo prendono lo spazio "
                      "che serve e il resto si divide in parti uguali, senza buchi. Le intestazioni vanno a capo tra le "
                      "parole, mai a metà. Le pagine con una tabella usano sempre tutta la larghezza dello schermo e la "
                      "tabella non scorre mai di lato: se non entra le celle si compattano, poi il testo va a capo, infine "
                      "le ultime colonne si piegano. Sull'intestazione della prima colonna «+3» dice quante sono piegate e "
                      "il pulsante ▸ all'inizio di ogni riga apre sotto la riga le colonne piegate («etichetta: valore»); "
                      "▾ la richiude. Allargando la finestra o a schermo intero le colonne tornano al loro posto. "
                      "Sulle colonne strette ↕ e imbuto compaiono passando con il mouse sull'intestazione. Se allarghi "
                      "o stringi una colonna a mano, da lì valgono le tue larghezze («Colonne ▾ → Ripristina colonne predefinite» torna all'adattamento automatico)."),
                ("p", "Tabelle lunghe: quando la tabella è più alta dello schermo scorre dentro il suo riquadro e "
                      "l'intestazione resta sempre in vista. Oltre 150 righe circa se ne mostrano 100 alla volta: "
                      "in fondo alla tabella il piede dice «Visualizzate 100 di 1.340 righe»; scorrendo fino in fondo "
                      "arrivano le successive, oppure usa «Mostra altre 100» o «Mostra tutte». Gli elenchi divisi in pagine "
                      "caricano la pagina successiva allo stesso modo."),
                ("p", "La ricerca della tabella non è parola per parola: «dixi 80» trova anche «DIXI80» e «Dixi-80» "
                      "(spazi, trattini, punti e barre non contano) e più parole valgono in qualunque ordine."),
                ("nota", "Ricerca, filtri e ordinamento valgono sempre su tutte le righe, anche quelle non ancora "
                         "disegnate: alla prima ricerca il portale carica l'elenco completo (fino a 5.000 righe). "
                         "Senza una vista, filtri e ricerca valgono solo finché resti sulla pagina: ricaricando la tabella torna completa."),
            ],
        },
        {
            "id": "tendine",
            "titolo": "Tendine: cercare scrivendo e ordinare",
            "blocchi": [
                ("p", "Ogni menu a tendina con almeno due voci si cerca scrivendo: apri la tendina e digita nella casella "
                      "«Scrivi per cercare…» in cima alla lista, che si restringe mentre scrivi (più parole valgono in "
                      "qualunque ordine, gli accenti non contano) ed evidenzia il testo trovato. Invio o clic sceglie la "
                      "voce, Esc chiude. La lista è larga almeno 480 px anche se il campo è stretto."),
                ("def", [
                    ("Come arriva · A→Z · Z→A", "pulsante accanto alla ricerca nelle tendine con almeno 6 voci. «Come arriva» è "
                     "l'ordine della pagina (stati, priorità e mesi hanno un ordine voluto), «A→Z» e «Z→A» l'ordine "
                     "alfabetico. Il portale ricorda la scelta per quella tendina di quella pagina. La voce vuota "
                     "(«— scegli —») resta sempre in cima; mentre cerchi vengono prima le voci più pertinenti."),
                    ("«11 voci» / «2 su 11 voci»", "sotto la ricerca: quante voci ha la tendina e quante ne trova quello che hai scritto."),
                    ("Codice in colonna", "le voci «[codice] titolo» (corsi, articoli) mostrano il codice in una colonna a sinistra; "
                     "nelle voci «Nome — reparto» il reparto sta a destra."),
                    ("×", "nelle tendine non obbligatorie la × accanto alla freccia svuota la scelta e torna alla voce vuota."),
                    ("Gruppi", "dove le voci hanno una categoria (es. i corsi in «Collega un corso», per tipo) la lista mostra il "
                     "titolo del gruppo, che resta in vista mentre scorri."),
                    ("Smartphone", "sotto i 640 px la lista si apre dal basso a tutto schermo; tocca fuori per chiuderla."),
                    ("Più voci", "dove si sceglie più di una voce ogni riga ha la sua casella; le voci scelte restano sotto il campo "
                     "come etichette, con la × per toglierle. In fondo alla lista «Seleziona i trovati» spunta tutte le voci "
                     "trovate dalla ricerca, «Togli tutti» le toglie."),
                    ("Persone", "nelle tendine di persone il nominativo è sempre COGNOME NOME, in ordine di cognome, e "
                     "compare solo chi è in forza: account attivo e nessuna data di cessazione in Anagrafica. "
                     "Chi è già scelto su un record resta visibile anche se nel frattempo ha lasciato l'azienda."),
                ]),
                ("nota", "Restano tendine normali quelle con una voce sola e le liste a più righe che hanno già una "
                         "casella «Filtra» propria."),
            ],
        },
        {
            "id": "scadenzario",
            "titolo": "Lo Scadenzario globale",
            "blocchi": [
                ("p", "Dalla home, pulsante «Scadenzario» (indirizzo /scadenze): tutte le scadenze del portale in un posto solo. "
                      "In alto i contatori (Scadute, Entro 30 giorni, 31–60, 61–90, Totale: contano le scadute e i prossimi 90 giorni; "
                      "un clic aggiunge quella fascia al filtro, anche più di una insieme, un secondo clic la toglie; «Totale» le toglie tutte), sotto tre viste da scegliere con i pulsanti Calendario, Agenda ed Elenco."),
                ("def", [
                    ("Calendario", "si apre qui: il mese con lunedì come primo giorno, oggi nel cerchio blu. In ogni giorno le scadenze che ci stanno "
                                   "(colore = fonte, sfondo rosso = scaduta) e «+N altre» per le restanti; il numero in alto a destra è rosso se c'è una scaduta, "
                                   "arancio se scade entro 30 giorni. Clicca un giorno: a destra (sotto, da telefono) l'elenco completo di quel giorno; "
                                   "«✕ chiudi» torna a «Oggi e i prossimi 7 giorni». Il riquadro «⚠ Scadute» mostra le 6 più vecchie e «Vedi tutte» apre l'elenco. "
                                   "Con ‹ › o con le frecce ← → della tastiera cambi mese (fino a 24 mesi avanti o indietro), «Oggi» torna al mese corrente. Il calendario mostra anche le scadenze oltre i 90 giorni."),
                    ("⛶ Schermo intero", "lo scadenzario copre tutta la finestra e il calendario riempie l'altezza: più grande è lo schermo, più scadenze si vedono in ogni giorno. "
                                         "Resta attivo cambiando filtri, mese o vista; si esce con «✕ Esci dallo schermo intero» o con Esc. Per togliere anche le barre del browser, F11."),
                    ("Agenda", "le settimane in fila: prima le Scadute, poi «Questa settimana», «La prossima settimana» e le seguenti, giorno per giorno."),
                    ("Anno", "i 12 mesi affiancati: ogni giorno colorato per numero di scadenze (più scuro = più scadenze, bordo rosso = ci sono scadute), "
                             "festivi in rosso. Per programmare audit, rinnovi e ferie. Clic su un giorno: apre il mese con quel giorno già aperto; clic sul nome del mese: il mese."),
                    ("Elenco", "la tabella di sempre, 50 righe per pagina."),
                    ("Andamento", "solo per chi gestisce lo scadenzario: le scadute e quelle entro 30 giorni nel tempo, da tutte le fonti (ogni mattina il portale ne fa una fotografia), "
                                  "e per ogni fonte il numero di oggi, di 30 e di 90 giorni prima. Per il riesame della direzione."),
                ]),
                ("def", [
                    ("Personale (HR)", "qualifiche, visite mediche, corsi obbligatori, contratti a termine e periodi di prova. Le stesse voci dello Scadenzario di Anagrafica."),
                    ("Asset", "scadenze amministrative (revisioni, certificati), licenze software e contratti di assistenza."),
                    ("Verifiche impianti", "la prossima verifica di ogni tipo attivo (estintori, luci di emergenza, quadri…)."),
                    ("DPI", "i DPI consegnati e non ancora sostituiti, alla data di fine vita utile."),
                    ("RENTRI", "FIR mancanti e depositi temporanei vicini al limite."),
                    ("Azioni CAPA", "le azioni aperte con una scadenza; chi non gestisce le CAPA vede solo le proprie."),
                    ("Altre fonti", "sistema di gestione (certificazioni, audit, CAR, efficacia, auditor, SoA, rischi OT), qualifiche di processo MOD.128 (processi, persone e macchine qualificate, ognuno con la sua scadenza) e abilitazioni macchina, documenti di enti e docenti e verifica NC a 6 mesi, SOC (azioni correttive, accettazioni del rischio), revisione degli amministratori di sistema, prese visione (guida «Scadenzario»)."),
                    ("Scadenze generiche", "certificati, contratti e altre attività fuori dagli altri moduli, con avvisi per mail e rinnovi (guida «Scadenzario»)."),
                ]),
                ("ul", [
                    "Vedi le fonti che puoi aprire più quello che il pannello «⚙ Gestione» ti concede (per ruolo, ruolo aziendale o persona); il pannello può anche togliere voci a tutti.",
                    "Filtri, tutti a scelta multipla e validi in tutte le viste: le fasce dai contatori; le fonti dalle etichette colorate (un clic aggiunge o toglie una fonte, ✕ sulle scelte) "
                    "o dalla tendina «Fonti»; i reparti dalla tendina «Reparti» (spunta, poi «Applica» o chiudi la tendina); «Cerca» trova persona, asset, attività o reparto (Invio). "
                    "Ogni contatore conta con gli altri filtri ma non con il proprio, così vedi quante scadenze aggiungeresti. «✕ Togli tutti i filtri» riparte da zero. «⬇ CSV» scarica le righe filtrate.",
                    "«⬇ Outlook (.ics)» scarica le stesse righe come file di calendario: aprilo con Outlook (o un altro calendario) "
                    "e ogni scadenza diventa un evento di un giorno con promemoria il giorno prima alle 9. È una copia: non si aggiorna da sola.",
                    "Per averle sempre aggiornate in Outlook: Impostazioni notifiche → «Le mie scadenze nel calendario Outlook».",
                    "Una scadenza (nel pannello del giorno, nell'agenda o il nome nella colonna Soggetto dell'elenco) apre la pagina dove si gestisce.",
                    "«👤 Me ne occupo io» (sotto la scadenza, nel pannello del giorno e nell'agenda): la scadenza compare a tutti con il tuo nome e la nota (＋ nota); «✕ Lascia» la libera. "
                    "Chi gestisce lo scadenzario può liberare quelle degli altri; «Subentro io» prende il posto di chi l'aveva. Se la scadenza cambia data (rinnovo) la presa in carico decade da sola.",
                    "«✓ Rinnovato oggi» (solo scadenze generiche, per chi gestisce la categoria): registra il rinnovo con la data di oggi e calcola la prossima scadenza; per un'altra data o un allegato si usa la scheda.",
                    "«→ Assegna» (per chi ha la scadenza o gestisce lo scadenzario): affida la scadenza a un collega, che riceve una notifica. In Home, «Le mie attività» mostra «Le mie scadenze»: scadute ed entro 30 giorni, senza quelle sanitarie e senza ripetere le voci già in un'altra sezione.",
                    "«👤 Solo le mie»: le scadenze col tuo nome, di cui sei responsabile o che hai preso in carico.",
                    "«★ Viste»: salva i filtri e la vista attuali con un nome e li richiami con un clic; con ☆ una vista diventa quella che si apre entrando nello scadenzario (★ = attiva).",
                    "Festivi (nazionali, Pasqua e Pasquetta, santo patrono se impostato) in rosso nel calendario; una scadenza che cade di sabato, domenica o festivo mostra «⚠ domenica», «⚠ Natale»…",
                    "«🖨 Stampa»: stampa o salva in PDF la vista (dal dialogo di stampa «Salva come PDF»), in orizzontale, con i filtri attivi in testa; il mese aggiunge l'elenco delle sue scadenze su una seconda pagina.",
                    "In schermo intero, «⟳ Aggiorna No / 5 / 10 / 15 min» ricarica da sola la pagina: per un monitor d'ufficio (non ricarica mentre stai scrivendo o una tendina è aperta).",
                ]),
            ],
        },
        {
            "id": "miei-report",
            "titolo": "I miei report",
            "blocchi": [
                ("p", "Menu con il tuo nome → «I miei report»: tutti i report che puoi generare, raccolti dai vari moduli. "
                      "Vedi solo quelli dei moduli che puoi già aprire; «Apri» porta alla pagina da cui si scaricano."),
                ("ul", [
                    "«Cerca tra i tuoi report» filtra mentre scrivi.",
                    "L'etichetta «Dati personali» segna i report con dati di colleghi: usali solo per lavoro e non inoltrarli fuori dall'azienda.",
                    "«Ricevi per mail»: i report pianificati che ti arrivano da soli, con frequenza e prossimo invio.",
                    "In fondo, «I miei scaricamenti»: i tuoi ultimi 30 file di report degli ultimi 90 giorni. Il file non viene conservato.",
                ]),
            ],
        },
        {
            "id": "numeri-cliccabili",
            "titolo": "I numeri si cliccano",
            "blocchi": [
                ("p", "In tutto il portale i numeri nelle tessere (ticket aperti, scadenze, richieste in attesa…) sono link: "
                      "cliccandoli si apre l'elenco che contiene esattamente quelle righe, già filtrato."),
                ("nota", "Un numero senza link è un indice o una media (per esempio una percentuale o dei giorni medi), "
                         "oppure riguarda dati che il tuo ruolo non può aprire in elenco."),
            ],
        },
    ],
    "admin": [
        {
            "id": "home-admin",
            "titolo": "Personalizzare la home e il menu",
            "blocchi": [
                ("ul", [
                    "Moduli visibili: Amministrazione → Hub → «Moduli» (accendi o spegni un modulo per tutti).",
                    "Voci del menu: Amministrazione → «Navigation Builder».",
                    "Azioni rapide della home: Amministrazione → «Azioni rapide della home». Imposti la lista «Predefinite per tutti», "
                    "una lista per ruolo («Predefinite per ruolo») e la lista di singole persone o di tante insieme («Per persona»: "
                    "cerca o filtra per ruolo, «Seleziona le visibili», poi «Imposta la lista alle selezionate»). Vince la più "
                    "specifica: persona → ruolo → tutti → standard. «Riporta alle predefinite» toglie la lista personale. "
                    "Ognuno vede solo le voci che i suoi permessi gli fanno aprire e può sempre cambiarle da «⚙ Personalizza».",
                    "Logo, nomi e colori: Amministrazione → «Branding portale».",
                    "Cosa vede ogni persona dipende dai permessi: vedi la guida «Amministrazione del portale».",
                ]),
            ],
        },
        {
            "id": "push-admin",
            "titolo": "Attivare le notifiche push sul server",
            "blocchi": [
                ("passi", [
                    "Dal terminale del server: manage.py genera_chiavi_vapid. Stampa due righe, VAPID_PRIVATE_KEY e VAPID_SUBJECT.",
                    "Copiale nel .env del server (è un segreto come gli altri: niente mail o ticket) e riavvia il sito e il qcluster.",
                    "Controllo: manage.py genera_chiavi_vapid --verifica deve dire «VAPID_PRIVATE_KEY valida».",
                ]),
                ("ul", [
                    "Il portale deve essere in https (le push non funzionano in http).",
                    "Il server deve poter uscire su internet in https (porta 443) verso fcm.googleapis.com, *.push.services.mozilla.com, "
                    "*.notify.windows.com e *.push.apple.com. Il traffico contiene solo il segnale, mai il testo della notifica.",
                    "Gli invii partono dal qcluster (django-q): senza qcluster attivo le push non partono, la campanella sì.",
                    "Il riepilogo scadenze è il task «scadenze_digest_personale» (lun-ven 7:30): si sospende fino a una data o si disattiva da Automazioni → Pianificati → «Digest e promemoria».",
                    "Il calendario Outlook delle scadenze è il task «scadenze_outlook_sync» (ogni giorno 6:30): scrive nelle caselle con il "
                    "permesso Graph Calendars.ReadWrite (applicazione), lo stesso degli incontri KICK-OFF. L'ultimo errore di ogni persona "
                    "compare nella sua pagina Impostazioni notifiche.",
                    "Cambiare la chiave spegne le push già attivate: ogni utente deve riattivarle.",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Premo un pulsante e compare «La sessione è scaduta» oppure «Ora è collegata un'altra persona»",
            "perche": "la pagina era aperta da prima e nel frattempo l'accesso è finito o su quel browser è entrato qualcun altro: "
                      "il portale non invia niente, per non perdere i dati e non registrarli a nome di un'altra persona.",
            "fare": [
                "Non chiudere la pagina: quello che hai scritto è ancora lì.",
                "Premi «Accedi in un'altra scheda» (o apri il portale in un'altra scheda) ed entra con il tuo accesso.",
                "Torna alla pagina di prima e premi di nuovo il pulsante.",
            ],
        },
        {
            "sintomo": "In Ctrl+K compare «N fonti in arrivo…» oppure «N fonti non hanno risposto»",
            "perche": "la prima risposta parte dopo al massimo mezzo secondo con le fonti già pronte; le altre si chiedono di nuovo da sole (fino a due volte: "
                      "circa 3 secondi la prima, 6 la seconda) e i loro gruppi si aggiungono quando arrivano. «Non hanno risposto» vuol dire che anche dopo "
                      "quell'attesa mancano: i loro risultati non sono nell'elenco.",
            "fare": [
                "Apri «Dettagli» sotto i risultati per vedere quali fonti mancano.",
                "Riprova tra poco o cerca direttamente nel modulo (es. Report CMM in Produzione).",
                "Se succede spesso con la stessa fonte, segnalalo: nel log del server c'è la riga «ricerca globale lenta» con i nomi delle fonti e i tempi (mai il testo cercato).",
            ],
        },
        {
            "sintomo": "«Il tuo brief di oggi» riporta dati di stamattina presto",
            "perche": "per chi lo usa abitualmente (aperto negli ultimi 14 giorni) il brief si prepara alle 6:10, così alla prima apertura non si aspetta l'assistente AI: riflette le attività e le scadenze di quell'ora.",
            "fare": [
                "Premi ↻ sul riquadro per rigenerarlo con i dati di adesso.",
            ],
        },
        {
            "sintomo": "«Le mie attività» compare un attimo dopo il resto della home",
            "perche": "per aprire subito la pagina il riquadro si carica appena dopo: mentre arriva vedi «Carico le tue attività…», poi compaiono le voci e il numero sulla linguetta «Oggi». I documenti della bacheca si aggiornano entro 5 minuti dalla modifica (subito se cambiano documenti o categorie); i numeri delle tessere entro 90 secondi.",
            "fare": [
                "Se resta su «Carico le tue attività…», ricarica la pagina; se non cambia, apri «Le mie attività» dal menu e segnala il problema.",
            ],
        },
        {
            "sintomo": "Sono amministratore e in «Le mie attività» non vedo più le anomalie o le rilevazioni di tutti",
            "perche": "«Le mie attività» e il pulsante «N da approvare» mostrano solo ciò che è assegnato a te o aspetta te. Essere amministratore, superuser o avere un ruolo che vede tutto (IT, Direzione) non aggiunge voci: i permessi delle pagine non cambiano.",
            "fare": [
                "Per l'elenco completo apri il modulo (Gestione anomalie, Rilevazione incidenti, KICK-OFF…): lì vedi tutto quello che i tuoi permessi ti fanno vedere.",
            ],
        },
        {
            "sintomo": "Un numero della home è diverso da prima",
            "perche": "i numeri delle tessere ora si contano come l'elenco che aprono: «Ticket attivi» sono aperti più in carico, il Diario mostra «ultimi 7 giorni» e «ultimi 30 giorni», le notizie sono solo quelle del tuo ruolo.",
            "fare": [
                "Clicca il numero: si apre l'elenco con esattamente quelle righe.",
                "Se il numero non è un link, nessun elenco lo riproduce con il tuo ambito: apri il modulo con «Vai al modulo».",
            ],
        },
        {
            "sintomo": "Un'azione rapida impostata dall'amministratore non compare nella mia home",
            "fare": [
                "Le azioni rapide mostrano solo le pagine che i tuoi permessi ti fanno aprire: se non hai il permesso, la voce resta nascosta.",
                "Se hai scelto tu le tue azioni rapide (in «⚙ Personalizza» c'è scritto «Scelte da te»), le liste dell'amministratore "
                "non ti toccano: «Torna alle predefinite» ti rimette quelle del ruolo o del portale.",
                "Controlla che il riquadro «Azioni rapide» sia spuntato in «Riquadri da mostrare».",
            ],
        },
        {
            "sintomo": "Ho salvato un modulo, è comparso un errore e i campi si sono svuotati",
            "fare": [
                "Il portale ricorda quello che hai scritto: se dopo «Salva» compare un messaggio di errore, i campi vengono "
                "riempiti di nuovo e compare «Ho rimesso nei campi i dati che avevi inserito». Correggi il valore indicato e salva.",
                "Vale anche tornando indietro con il pulsante «Indietro» del browser subito dopo l'errore o da una "
                "pagina «Accesso negato», e quando la pagina rifiuta il modulo senza un messaggio riconoscibile.",
                "Se l'errore ti porta su un'altra pagina (per esempio «carica prima il documento»), i dati tornano nei campi "
                "quando riapri il modulo, entro 30 minuti.",
                "Non vengono ricordati i file allegati, le password e i PIN: quelli vanno scelti di nuovo.",
                "I dati restano solo in quella scheda del browser e per 30 minuti: chiudendo la scheda si perdono.",
            ],
        },
        {
            "sintomo": "Mi arriva «Accesso da un nuovo dispositivo» ma ero io",
            "fare": [
                "Capita quando entri da un browser nuovo, dopo aver cancellato i cookie o in navigazione anonima: va bene così.",
                "Se non eri tu: Impostazioni notifiche → «I miei accessi» → «Non ero io» su quell'accesso, poi cambia la password.",
            ],
        },
        {
            "sintomo": "Una vista salvata non mostra quello che mi aspettavo",
            "fare": [
                "Le viste sono legate a quella tabella di quella pagina: su un'altra pagina non compaiono.",
                "Se la tabella ha cambiato colonne, le colonne nuove compaiono comunque e quelle tolte vengono ignorate: risalva la vista.",
                "«Vista non salvata»: troppi filtri lunghi o connessione assente. Riprova con meno filtri.",
                "Non vedi «Per tutti (vista comune)» o la ☆: le viste comuni le gestiscono solo gli amministratori.",
                "La tabella si apre diversa dalla vista comune predefinita: hai già colonne tue. «Colonne ▾ → Ripristina "
                "colonne predefinite» torna alla predefinita.",
            ],
        },
        {
            "sintomo": "In una tabella mancano righe o il testo è tagliato con «…»",
            "fare": [
                "Guarda il piede della tabella: «Visualizzate 100 di 1.340 righe» vuol dire che le altre arrivano scorrendo "
                "fino in fondo o con «Mostra tutte».",
                "Il numero sulla barra («45 / 1.340 righe») dice quante righe passano ricerca e filtri: un imbuto pieno "
                "nell'intestazione è un filtro ancora attivo.",
                "Testo tagliato: la colonna è stata stretta. Doppio clic sul bordo destro dell'intestazione la riadatta al "
                "contenuto; «Colonne ▾ → Ripristina colonne predefinite» riporta tutte le larghezze di partenza.",
                "Oltre 5.000 righe la barra mostra «Limite 5000 righe raggiunto»: restringi con i filtri della pagina.",
            ],
        },
        {
            "sintomo": "La home non si apre sulla stanza scelta",
            "fare": [
                "Un indirizzo che finisce con #oggi, #sapere, #persone o #moduli ha la precedenza: apri la home dal logo o dal menu.",
                "Controlla in «⚙ Personalizza» la voce «Stanza di apertura» e premi «Salva».",
            ],
        },
        {
            "sintomo": "Una persona non riesce a entrare",
            "fare": [
                "Chiedi il messaggio esatto che vede.",
                "«Credenziali non valide»: la password è quella del PC; se l'ha appena cambiata, attenda qualche minuto.",
                "Accesso bloccato dopo 5 tentativi sbagliati: il blocco dura un'ora. Per sbloccare subito: Amministrazione → «Accessi bloccati» → «Sblocca» (o, dal terminale del Setup Wizard, axes_reset_username <nome utente>).",
                "L'utente non esiste: va creato o importato da Active Directory (Amministrazione → Import Utenti LDAP).",
                "Se nessuno riesce a entrare, apri il Manuale di emergenza → «Nessuno riesce a entrare».",
            ],
        },
        {
            "sintomo": "Le notifiche push non arrivano sul telefono",
            "fare": [
                "In Impostazioni notifiche, dal telefono: «Questo dispositivo» deve dire «attive», e la categoria deve avere «Push» spuntato.",
                "«bloccate nelle impostazioni del browser»: sblocca le notifiche per il sito del portale dalle impostazioni del browser.",
                "«Invia una prova»: se risponde «servizio push non raggiungibile», il server non esce su internet verso i servizi push (vedi «Attivare le notifiche push sul server»).",
                "«non sono ancora attive sul server»: manca VAPID_PRIVATE_KEY nel .env.",
                "Arriva la prova ma non le notifiche vere: controlla che il qcluster sia attivo (Centrale di comando).",
                "Dopo 5 invii falliti di fila o se il browser revoca il permesso, il dispositivo si toglie da solo: va riattivato.",
            ],
        },
        {
            "sintomo": "Nello Scadenzario globale manca una scadenza (o una fonte intera)",
            "fare": [
                "Controlla che la persona possa aprire la pagina del modulo da cui arriva la scadenza: ogni fonte compare solo con quel permesso.",
                "Verifiche impianti: il tipo di verifica deve essere attivo e avere una «Prossima scadenza».",
                "DPI: compare solo la consegna in essere (richiesta «Consegnata», non sostituita da una consegna successiva).",
                "Personale: valgono le regole dello Scadenzario di Anagrafica (solo la qualifica e la visita in vigore, ex dipendenti esclusi).",
                "Se una fonte intera manca anche per un amministratore, cerca nel log «Scadenzario globale: provider … fallito».",
            ],
        },
        {
            "sintomo": "Una persona non vede un modulo nel menu",
            "fare": [
                "Controlla che il modulo sia acceso (Amministrazione → Hub → «Moduli»).",
                "La stanza «Moduli» della home segue il menu in alto: se una voce manca, manca in tutti e due. Controlla che sia "
                "visibile in Admin portale → «Menu del portale» e che la persona abbia il permesso della pagina "
                "(«Cosa vede questa persona»); dai il ruolo giusto lì, non il ruolo storico della scheda utente.",
                "I numeri delle tessere e della Hub Preview contano solo i dati che la persona vede nel modulo "
                "(es. «Anomalie aperte» con la stessa visibilità dell'elenco anomalie, «Approvazioni» come il badge in alto): "
                "se due persone leggono numeri diversi è per l'ambito del loro ruolo, non un errore.",
                "Controlla i suoi permessi: Amministrazione → «Accessi negati» mostra ogni pagina bloccata con il motivo e i pulsanti «Consenti» / «Non consentire».",
            ],
        },
    ],
}
