GUIDA = {
    "slug": "tickets",
    "titolo": "Ticket IT e manutenzione",
    "area": "Produzione e operations",
    "sintesi": "Per segnalare un guasto o chiedere aiuto all'IT o alla manutenzione, e seguire la risposta.",
    "parole": "ticket guasto pc stampante rete manutenzione macchina rotta assistenza mappa planimetria condizionatore",
    "url": "tickets:dashboard",
    "prefissi": ("/tickets/",),
    "uso": [
        {
            "id": "aprire",
            "titolo": "Aprire un ticket",
            "blocchi": [
                ("passi", [
                    "Clicca «+ Nuovo ticket». In alto i tre passi: «Cosa non va», «Sicurezza», «Descrivi».",
                    "«Cosa non va»: tocca la tessera più vicina al problema (per esempio «Stampante / Scanner» o «Macchina CNC»). "
                    "Sotto ogni tessera c'è dove va la richiesta («→ IT» o «→ Manutenzione»): non devi scegliere tu il tipo di ticket. "
                    "Da «I miei ticket» puoi anche partire da «+ Ticket IT» o «+ Ticket Manutenzione».",
                    "«Sicurezza»: «Il problema mette a rischio qualcuno?». «No» per un guasto o un fastidio; "
                    "«Sì, c'è un pericolo» rende il ticket urgente. Finché non rispondi il resto del modulo non compare.",
                    "Se hai già un ticket aperto nella stessa categoria compare l'avviso «Hai già un ticket aperto in questa categoria» "
                    "con il link: se è lo stesso problema scrivi lì invece di aprirne un altro.",
                    "Scrivi il «Titolo / oggetto» in poche parole, per esempio «Stampante ufficio tecnico non stampa».",
                    "La categoria è già quella della tessera: puoi cambiarla dall'elenco.",
                    "Se riguarda una macchina o un PC, scegli l'«Asset coinvolto»: «Da catalogo» cerca anche per n. interno o reparto e mostra n. interno, tag e reparto di ogni asset. "
                    "Cerca anche con le parole di tutti i giorni (per esempio «condizionatore» trova i «Chiller»).",
                    "Ticket di manutenzione: se non riconosci l'asset dal nome, clicca «Sulla mappa» (o «Cercalo sulla mappa»). "
                    "Scegli la planimetria in alto: i punti colorati sono gli asset del tuo reparto, quelli grigi degli altri reparti. "
                    "Tocca il punto giusto per sceglierlo; «Solo il mio reparto» nasconde gli altri, «+» e «−» ingrandiscono. "
                    "Finché non la clicchi, la pianta lascia scorrere la pagina (c'è la scritta «Clicca sulla mappa per "
                    "attivarla»): dopo il clic la rotella scorre la pianta ingrandita; uscendo con il mouse torna a scorrere la pagina.",
                    "Se scegli l'asset dalla lista, sotto compare la pianta con il punto rosso: «È questo?». Controlla che sia quello giusto.",
                    "Se l'asset non è sulla pianta, tocca il punto in cui si trova: il ticket parte con «Punto indicato sulla …» "
                    "e chi lo gestisce collega l'asset giusto.",
                    "Scegli la «Priorita» e descrivi il problema in «Descrizione»: cosa succede, da quando, cosa hai già provato.",
                    "«Aperto il»: lascialo vuoto e vale adesso. Se la segnalazione è arrivata prima (a voce, per mail) "
                    "scrivi la data vera, anche di giorni fa: il ticket risulta aperto da allora e i tempi di risposta "
                    "si contano da lì. Una data futura non è accettata.",
                    "Clicca «Invia richiesta». Si apre la scheda del ticket con il riquadro verde «Ticket … inviato» "
                    "e il pulsante «Vai a I miei ticket»: è lì che lo ritrovi sempre, con commenti e stato.",
                ]),
                ("p", "Puoi aprire un ticket anche inquadrando il QR attaccato alla macchina."),
                ("p", "Manutentori e IT: c'è «Per conto di». Scegli il collega che ha segnalato il problema: il "
                      "ticket risulta aperto da lui (lo trova in «I miei ticket» e riceve gli aggiornamenti) "
                      "e nella scheda compare «Compilato da» con il tuo nome. Tu continui a vederlo nei tuoi ticket. "
                      "Il campo c'è solo per chi gestisce quel tipo di ticket e, per la manutenzione, per chi è nel "
                      "ruolo della squadra manutenzione (Assets › Impostazioni › Configurazione)."),
                ("p", "Problema già sistemato al volo: spunta «Già risolto: registra l'intervento e chiudi il ticket», "
                      "scrivi «Cosa è stato fatto» (obbligatorio) e, se serve, «Concluso il» (vuoto = adesso) e «Ore "
                      "di lavoro», poi clicca «Registra e chiudi». Il ticket nasce «Chiuso» con l'intervento "
                      "registrato; per la manutenzione con asset entra nel registro. Il team non riceve l'avviso di "
                      "nuovo ticket, tranne quando incide sulla sicurezza. Vale anche senza «Per conto di». "
                      "Apertura e chiusura del ticket, intervento e registro manutenzione riportano le date del lavoro "
                      "(«Concluso il» meno le «Ore di lavoro»): l'ora in cui hai registrato resta nello storico."),
                ("p", "Allegati: clicca il riquadro, trascina i file o premi Ctrl+V in un punto qualsiasi del "
                      "modulo per incollare uno screenshot (Win+Maiusc+S) o un file copiato: diventa un allegato "
                      "«screenshot-…png». Il testo incollato nei campi resta testo. Massimo 10 file, la ✕ ne toglie uno."),
                ("p", "Miglioramenti o anomalie del portale: dal menu con il tuo nome (o dalla barra laterale) scegli "
                      "«Segnalazione NOVICROM HUB». Si apre il ticket IT con la categoria dell'HUB già scelta, l'asset «NOVICROM HUB», la sicurezza su «No» e la pagina "
                      "da cui sei partito scritta nella descrizione: aggiungi cosa non va e uno screenshot con Ctrl+V."),
                ("p", "Se l'invio torna con un errore i dati restano nei campi: correggi e invia di nuovo. "
                      "Gli allegati vanno riscelti (il browser non li conserva)."),
            ],
        },
        {
            "id": "seguire",
            "titolo": "Seguire il tuo ticket",
            "blocchi": [
                ("p", "«I miei ticket» ha tre parti. «Tocca a te»: i ticket che il tecnico ha segnato risolti; sulla scheda "
                      "premi «✓ Sì, funziona: chiudi» oppure «No, c'è ancora il problema» (si apre una finestra: scrivi cosa non va, "
                      "è obbligatorio, e il ticket torna al tecnico). «In corso»: una scheda per ticket con il percorso "
                      "Inviato → Preso in carico → In lavorazione (o In attesa) → Risolto → Chiuso e l'ultimo messaggio del tecnico. "
                      "«Conclusi»: gli ultimi 8 chiusi o annullati, «Mostra tutti →» li elenca tutti. "
                      "La casella di ricerca cerca per numero, titolo o luogo; le linguette in alto portano alle tre parti."),
                ("passi", [
                    "Apri il ticket: in alto il percorso con le date di ogni passaggio.",
                    "Al centro la «Conversazione»: la tua richiesta, i messaggi del tecnico, i passaggi di stato e le foto, in ordine di tempo.",
                    "Per rispondere scrivi nel riquadro in fondo e clicca «Invia».",
                    "Per aggiungere una foto o un file clicca la graffetta 📎 (o «Allegati» nei «Dettagli»): si apre la finestra degli allegati.",
                    "Finché nessuno l'ha presa in carico, in alto c'è «Annulla la richiesta» (motivo facoltativo).",
                    "Quando il tecnico la segna «Risolto» compare la fascia verde «Il tecnico ha risolto il problema»: "
                    "«✓ Sì, è risolto: chiudi il ticket» lo chiude, «No, non è risolto» lo riapre con la tua nota. "
                    "Ti arriva anche la mail «Risolto: confermi la chiusura?».",
                    "A destra «Chi se ne occupa» (il tecnico o la ditta) e i «Dettagli».",
                ]),
                ("def", [
                    ("Aperto", "ricevuto, nessuno l'ha ancora preso."),
                    ("In carico", "un tecnico ci sta lavorando."),
                    ("In attesa", "si aspetta qualcosa (un pezzo, una tua risposta)."),
                    ("Risolto", "il tecnico ha finito: tocca a te confermare o riaprire. Se non fai niente si chiude da solo dopo i giorni impostati (per la manutenzione 10)."),
                    ("Chiuso", "hai confermato che il problema è sistemato, oppure l'ha chiuso il gestore o la chiusura automatica."),
                    ("Ticket", "la voce accanto a «I miei ticket», per chi in base al ruolo vede anche i ticket di altri "
                               "(per esempio il caporeparto): tutti i ticket che puoi vedere, con le linguette «Aperti», «Conclusi», "
                               "«Tutti» e il filtro IT / Manutenzione, 50 per pagina dal più recente. Le colonne dicono chi l'ha "
                               "aperto e «Chi se ne occupa». Su quelli aperti da altri sei in sola lettura: niente commenti, "
                               "si agisce solo sui propri da «I miei ticket». Chi gestisce i ticket lavora da «Gestione ticket»."),
                ]),
            ],
        },
        {
            "id": "gestire",
            "titolo": "Lavorare i ticket (tecnici)",
            "blocchi": [
                ("passi", [
                    "Apri «Gestione ticket». In alto a destra scegli «▦ Bacheca» o «☰ Elenco»: il portale ricorda la scelta. I link filtrati che arrivano dai cruscotti aprono sempre l'elenco.",
                    "Bacheca: cinque colonne, «Da prendere», «In lavorazione · miei», «In lavorazione · altri», «In attesa», «Da confermare». "
                    "Ogni colonna è ordinata per scadenza, in alto quello che scade prima. L'etichetta ⏱ dice quanto manca alla presa in carico "
                    "(ticket liberi) o alla risoluzione (gli altri): rossa se è scaduta o mancano meno di 2 ore, arancione sotto le 8 ore. "
                    "Le scadenze contano solo l'orario di lavoro di Impostazioni ticket. Sopra le colonne: quante sono scadute o in scadenza, "
                    "quante da prendere, quante tue e il tempo medio di presa in carico degli ultimi 30 giorni. "
                    "Linguette «Tutti», «IT», «Manutenzione», «Sicurezza» e ricerca per numero, titolo o richiedente.",
                    "Elenco: parte da «Da fare», con prima gli urgenti. Ci sono anche «I miei», «Non assegnati» e «Chiusi». Puoi selezionare più ticket e usare «Assegna a…», «Cambia stato» o «Prendi in carico».",
                    "«Prendo io», sulla scheda della bacheca, sulla riga o nella scheda del ticket, assegna il ticket a te e lo mette «In carico» con un clic.",
                    "Ogni volta che lavori sul ticket clicca «+ Aggiungi intervento», scrivi tecnico, orari e «Cosa è stato fatto», poi «Registra intervento». Componente, procedura, costi e rapportino stanno sotto «Componente, procedura, costi e rapportino», da aprire solo se servono.",
                    "A lavoro finito clicca «Risolvi»: si apre una finestra al centro. Scrivi «Cosa è stato fatto» (è l'unico dato obbligatorio), controlla le «Ore di lavoro» e, se c'è stato, il fermo. Se il lavoro è stato fatto prima di oggi, indica giorno e ora in «Data intervento»: vale come data di risoluzione nel ticket e nei report (vuoto = adesso, mai futura; se è prima dell'apertura del ticket, la chiusura prende la data di apertura). I giorni della chiusura automatica partono comunque da quando segni il ticket risolto. Sotto «Allegati e screenshot» puoi aggiungere foto, screenshot o il rapportino (facoltativi, max 10 file): trascinali nel riquadro, clicca «sfoglia» o premi Ctrl+V per incollare uno screenshot (Win+Maiusc+S). Se è venuto un tecnico esterno, collega la sua visita: «Usa nel rapportino» riempie le ore. Componente, causa, costo materiali, n. rapportino e «Problema ricorrente» sono in «Altri dettagli», già compilati con quello che c'è. Poi «Segna risolto»: salva gli allegati (già validati) insieme all'intervento, porta il ticket a «Risolto» e propone il prossimo da fare; la mail a chi l'ha aperto dice quanti allegati trova nel ticket. Se un file non è accettato il ticket non viene risolto: toglilo con la × e riprova. Il ticket si chiude quando chi l'ha aperto conferma «Sì, è risolto» (o lo riapre). Se il ticket l'hai aperto tu il pulsante è «Chiudi ticket» e lo chiude subito. Un ticket già «Risolto» il gestore lo chiude con «Chiudi ticket» nella scheda, oppure in blocco: in Gestione filtra i risolti, selezionali e «Cambia stato» → Chiuso (gli altri selezionati passano a «Risolto»). Se nessuno lo chiude, si chiude da solo dopo i giorni di «Chiusura automatica dei ticket risolti». In «I miei» i ticket «Risolto · da confermare» restano in fondo finché chi li ha aperti non conferma.",
                    "Le azioni stanno tutte nella barra scura che resta in basso mentre scorri la pagina: «Prendo io» / «Risolvi», «Metti in attesa» (con nota e data prevista), «Chiudi ticket» quando è il caso, «Assegnato a: …» (clicca per scegliere «Tecnico interno» o «Fornitore esterno»: si salva appena scegli) e «⋯» con «Annulla ticket…», che chiede il motivo in una finestra al centro. Un ticket chiuso si riapre con «Riapri».",
                    "Dopo «Segna risolto» i dati di chiusura (componente, fermo, causa, ricorrente, registro manutenzione) si correggono in «Dati di chiusura e costi» → «Salva dati tecnici».",
                    "La scheda è una pagina sola: in alto il percorso Aperto → Preso in carico → In lavorazione → Risolto → Confermato con le date e l'etichetta ⏱ della scadenza. "
                    "Al centro la conversazione (richiesta, messaggi, note interne in giallo, passaggi di stato, interventi), con i filtri «Tutto», «Solo con il richiedente», «Note interne» e «Allegati». "
                    "Sotto si scrive, con le risposte rapide e la spunta «Nota interna»; poi «Allegati» e «Interventi» da aprire quando serve. "
                    "A destra «Scadenze» (presa in carico e risoluzione), «Stessa macchina» (altri ticket sullo stesso asset negli ultimi 12 mesi, con gli ultimi tre), «Asset collegato» (con «✕ Rimuovi» accanto all'asset per scollegarlo), l'eventuale manutenzione straordinaria con interventi, la planimetria e i «Dettagli». Il «Copilota AI» compare solo sui ticket appena aperti e non ancora assegnati.",
                    "Da smartphone «Prendo io» o «Risolvi» e «Foto» restano sempre in basso, sopra la barra del telefono.",
                    "Il lavoro si registra nel ticket, in «Interventi»: ore, manodopera, materiali e ricambi; il fermo nei dati di chiusura. Da risolto entrano nei costi dell'asset. Gli interventi già collegati restano visibili a destra; chiudendone uno con esito «Risolto» il ticket passa a «Risolto», se non ce ne sono altri aperti.",
                ]),
                ("ul", [
                    "Ticket di manutenzione fatto da una ditta esterna: nella scheda «Interventi» il riquadro «Presenze in azienda della ditta» propone gli ingressi della ditta delegata registrati al chiosco della reception; «Collega» li lega al ticket e confronta le ore registrate con la presenza in azienda (guida Fornitori, «Collegare l'ingresso della ditta»). Anche i ticket IT si collegano: da Fornitori → «Accessi esterni» → «Collega…» o dal referente della visita in «Annuncia una visita» → «Le tue visite»; poi il riquadro compare anche nel ticket IT.",
                    "Una manutenzione programmata non si registra qui: usa lo Scadenzario del modulo Asset.",
                    "Gli allegati caricati dal QR della macchina vanno controllati: «Valida» oppure «Rifiuta» con motivo.",
                    "Foto e documenti di un ticket (IT o manutenzione) collegato a un asset vengono copiati nei Documenti "
                    "dell'asset appena sono validati, senza aspettare la chiusura: cartella «Interventi», sottocartella "
                    "«Ticket <numero> - <titolo>». Restano anche nel ticket e nelle note interne compare «N allegati copiati "
                    "nei Documenti dell'asset …». Quelli da validare o rifiutati non si copiano. Se colleghi l'asset dopo, "
                    "la copia parte in quel momento; se lo cambi, i file passano al nuovo asset.",
                    "Per cambiare l'asset del ticket (riquadro «Asset collegato» → «Da catalogo») scrivi nome, n. interno, tag, modello o reparto: ogni risultato mostra n. interno, tag e il badge «Reparto …» per distinguere asset con lo stesso nome. Su un ticket già risolto o chiuso (es. aperto sulla macchina sbagliata) si sposta allo stesso modo, ma va scritto il motivo: lo storico registra «Asset spostato da … a … — motivo» e gli interventi nati dal ticket passano anche loro al nuovo asset. Dalla scheda asset (Manutenzione › Interventi straordinari) il numero del ticket apre direttamente la gestione.",
                    "Ticket di manutenzione, colonna a destra: il riquadro «Dove si trova» mostra l'asset sulla planimetria "
                    "(o il punto indicato dal richiedente). Tocca un altro punto per scegliere un asset diverso e premi «Salva»; "
                    "«Apri la mappa completa» porta alla mappa officina.",
                    "«Correggi» accanto alla data di apertura (sotto il titolo, nella riga «Aperto da …»): se la segnalazione era arrivata prima del ticket "
                    "sposti la data di apertura (mai futura, mai dopo la chiusura); resta una nota interna con la data precedente.",
                ]),
            ],
        },
        {
            "id": 'avvisi',
            "titolo": 'Chi viene avvisato (campanella e mail)',
            "blocchi": [
                ('def', [('Ticket nuovo', 'il team gestori del tipo (IT o MAN) riceve la campanella e la solita mail alla casella IT o Manutenzione; tu ricevi «Ticket … ricevuto».'), ('Preso in carico o assegnato', 'tu sai chi lo segue; il tecnico a cui lo assegna un altro riceve «Ticket assegnato a te».'), ('Risolto', 'ti arriva «Ticket risolto: confermi?»: apri il ticket e premi «Confermo», oppure riaprilo scrivendo cosa non va.'), ('In attesa o annullato dal gestore', "ti arriva l'avviso con la nota e, se c'è, la data prevista."), ('Chiuso', 'solo campanella: la mail di chiusura la manda già la regola delle Automazioni.'), ('Commenti', "un commento visibile va all'altra parte: dal tecnico a te, da te al tecnico (o al team, se nessuno lo segue). Le note interne non avvisano nessuno."), ('Riaperto o annullato da te', 'lo sa il tecnico che lo segue, o il team se non è assegnato.'), ('Allegato rifiutato', "lo sa chi l'ha caricato, con il motivo.")]),
                ('p', "Chi compie l'azione non riceve l'avviso. Un ticket registrato a lavoro già fatto non avvisa nessuno."),
            ],
        },
    ],
    "admin": [
        {
            "id": "impostazioni",
            "titolo": "Impostazioni dei ticket",
            "blocchi": [
                ("p", "Ticket → «Impostazioni». A sinistra il menu delle sezioni porta a ogni riquadro e segna quello che stai guardando. Ci sono due schede separate, IT e MAN: ognuna si salva con il suo pulsante («Salva IT», «Salva MAN»)."),
                ("ul", [
                    "Categorie: «Aggiungi», attiva/disattiva, «Elimina». Ogni categoria ha il suo tempo di risposta (SLA).",
                    "«Orario SLA»: le ore SLA contano solo in questo orario (di base dalle 8 alle 17), da lunedì a venerdì, "
                    "saltando festivi e chiusure del calendario aziendale. Un ticket aperto venerdì sera comincia a contare lunedì mattina.",
                    "Import dei ticket da file («Importa Ticket da CSV»): scegli IT o MAN, «Scarica template CSV», "
                    "poi «Scegli file CSV/Excel…» e «Importa». Il CSV va separato da virgole: dall'Excel italiano "
                    "conviene caricare direttamente il file .xlsx.",
                    "L'import non manda mail: le automazioni (avvisi «nuovo ticket», escalation) non partono per i ticket importati.",
                    "Un ticket importato risulta chiuso se la colonna «Chiuso» vale 1, Sì, Vero o x, oppure se ha una "
                    "«Data chiusura ticket» / «Data fine lavori». Per correggere ticket già importati come aperti, "
                    "reimporta lo stesso file con «Aggiorna ticket esistenti» spuntato (serve la colonna «ID»).",
                    "Escalation dei ticket urgenti: accesa o spenta, soglia in ore (predefinita 4) e ora del resoconto (predefinita 8). «Salva escalation».",
                    "«Chiusura automatica dei ticket risolti»: giorni per Manutenzione (MAN, di serie 10) e IT (di serie 0 = mai). Ogni mattina alle 7:15 i ticket «Risolti» da più giorni si chiudono con la nota «Chiuso in automatico» e chi li ha aperti riceve la mail di chiusura.",
                    "«Mappa asset nei ticket di manutenzione»: scegli come si riconosce il «tuo reparto» sulla pianta — "
                    "«Reparto scritto sull'asset» (predefinito, usa anche i collegamenti di Impostazioni asset → «Reparti e capi») "
                    "oppure «Aree dei reparti disegnate sulla planimetria» (una pianta senza aree usa comunque il reparto scritto). "
                    "Per ogni categoria di manutenzione puoi fissare la planimetria che si apre; «Automatica» apre quella con più asset del reparto. «Salva mappa».",
                    "Le parole comuni per la ricerca si scrivono in Impostazioni asset, sulla categoria: «Sinonimi per la ricerca».",
                ]),
            ],
        },
        {
            "id": "sharepoint-man",
            "titolo": "Ticket manutenzione sincronizzati con SharePoint",
            "blocchi": [
                ("p", "I ticket MAN possono vivere insieme sul portale e sulla lista «Ticket» del sito SharePoint "
                      "CNManutenzioni: chi apre, modifica o chiude da una parte lo ritrova dall'altra entro 5 minuti."),
                ("ul", [
                    "Si accende in Ticket → «Impostazioni», scheda Manutenzione: «List ID SharePoint», «Site ID SharePoint», "
                    "spunta «Sincronizza con SharePoint in entrambe le direzioni», poi «Salva MAN». «Test SP» controlla che la lista risponda.",
                    "Dal portale a SharePoint: titolo, descrizione, priorità, stato, tipologia, macchinario, note, impatto su sicurezza, "
                    "«Chiuso» e «Data chiusura ticket».",
                    "Da SharePoint al portale: gli stessi campi; un elemento nuovo della lista diventa un ticket MAN (richiedente = chi l'ha "
                    "creato su SharePoint) e se il «Macchinario» corrisponde a un asset viene collegato.",
                    "Chiudere su SharePoint («Chiuso» o «Data chiusura ticket») chiude il ticket sul portale: niente più promemoria SLA ed escalation.",
                    "Stati: Aperta = Nuovo, In carico = In corso, In attesa = Bloccato (anche «Da progettazione»), Risolto = Completato, "
                    "Chiuso = Completato con «Chiuso», Annullato = Non implementabile (anche «Duplica»).",
                    "Su SharePoint lo «Stato» resta quasi sempre «Nuovo»: per un ticket aperto sul portale «Nuovo» non cambia niente, "
                    "conta la spunta «Chiuso». Togliere «Chiuso» su SharePoint riapre il ticket.",
                    "Il primo giro dopo l'accensione porta sul portale solo gli elementi nuovi della lista: i ticket già collegati "
                    "(importati con l'ID SharePoint) restano come sono, e da lì in poi passano solo le modifiche.",
                    "Se lo stesso ticket viene cambiato su entrambi i lati prima del giro, vince la modifica del portale.",
                    "Commenti, allegati, interventi, SLA ed escalation restano solo sul portale. Le modifiche arrivate da SharePoint "
                    "non mandano mail; i cambi di stato finiscono nello storico del ticket con autore «SharePoint».",
                    "Un elemento eliminato su SharePoint non cancella il ticket: resta sul portale, scollegato dalla lista.",
                ]),
            ],
        },
        {
            "id": "permessi",
            "titolo": "Chi gestisce cosa",
            "blocchi": [
                ("ul", [
                    "Ticket IT e Ticket manutenzione sono due permessi separati: chi gestisce l'IT non gestisce la manutenzione.",
                    "Tutti vedono i propri ticket; i responsabili anche quelli del loro team; la Direzione tutti.",
                    "Con il sistema «Ruoli e permessi» acceso il ruolo base Operatore apre solo ticket di manutenzione; "
                    "i ticket IT li aprono le posizioni dell'organigramma (Direzione, Qualità, IT, Manutenzione, Ingegneria, "
                    "Amministrazione, Caporeparto, Controllo qualità).",
                    "I permessi si danno in Amministrazione → «Accessi» o «Ruoli e permessi».",
                ]),
            ],
        },
        {
            "id": "automatismi",
            "titolo": "Automatismi",
            "blocchi": [
                ("def", [
                    ("Escalation urgenti", "ogni ora: i ticket URGENTI aperti e senza assegnatario oltre la soglia generano un promemoria al team e al richiedente."),
                    ("Promemoria SLA", "ogni mattina alle 8:30 avvisa l'assegnatario dei ticket con SLA scaduto: il primo avviso alla scadenza, "
                                       "poi un richiamo ogni 3 giorni finché il ticket resta aperto (non più ogni giorno)."),
                    ("Sincronizzazione SharePoint MAN", "ogni 5 minuti (lavoro «tickets_man_sharepoint_sync»): manda le modifiche del portale alla lista e porta sul portale quelle fatte sulla lista."),
                    ("Registro manutenzione", "i ticket MAN collegati a un asset compaiono nel registro manutenzione dell'asset."),
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Apro Gestione ticket da un numero e vedo la riga «Elenco filtrato»",
            "perche": "il numero di un'altra pagina (cruscotto asset, scheda dipendente, home) apre l'elenco già filtrato sulle stesse righe.",
            "fare": [
                "Premi «✕ Togli» per tornare all'elenco completo.",
            ],
        },
        {
            "sintomo": "Chiudo un ticket e il richiedente non riceve la mail",
            "fare": [
                "La mail parte solo alla chiusura (stato «Chiuso»), non agli altri cambi di stato. La manda la regola "
                "«tickets-cambio-stato-email-richiedente» (Automazioni → Regole): deve essere attiva e non in bozza, "
                "e il ticket deve avere la mail del richiedente.",
                "Per rimandarla: nella scheda del ticket chiuso, riquadro dettagli, «Rimanda la mail» accanto a «Chiusura». "
                "Resta una nota interna e l'invio compare in Automazioni → Mail inviate.",
                "Non mandano mail, apposta: «Già risolto» in apertura (chiusura al volo), l'import da file e le modifiche arrivate da SharePoint.",
                "Fino al 17/11/2026 il trigger dei ticket sul database non passava lo stato precedente e la regola non partiva mai: "
                "per i ticket chiusi prima usa «Rimanda la mail».",
            ],
        },
        {
            "sintomo": "«List ID non valido» o «Site ID non valido» al salvataggio delle impostazioni",
            "fare": [
                "Il List ID è il GUID della lista (xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx), non il nome né l'indirizzo della pagina.",
                "Il Site ID ha la forma «tenant.sharepoint.com,guid-del-sito,guid-del-web»: lo si legge da Graph Explorer "
                "(sites/tenant.sharepoint.com:/sites/NomeSito).",
            ],
        },
        {
            "sintomo": 'I numeri in testa alla gestione ticket comprendono tipi che non gestisco',
            "fare": [
                'Ora contano solo i tipi che gestisci (IT, manutenzione o entrambi), come le liste sotto.',
            ],
        },
        {
            "sintomo": "Un asset non compare sulla mappa del ticket",
            "perche": "sulla mappa ci sono solo gli asset non IT collocati su una planimetria attiva, in servizio e non dismessi.",
            "fare": [
                "Apri la mappa officina (Asset → mappa) e collocalo dall'editor sulla planimetria giusta.",
                "I PC, le stampanti e gli altri apparati IT non vanno sulla mappa dei ticket.",
            ],
        },
        {
            "sintomo": "Sulla mappa gli asset del mio reparto sono grigi",
            "fare": [
                "Il reparto scritto sull'asset non è riconosciuto: collegalo in Impostazioni asset → «Reparti e capi».",
                "Se in Impostazioni ticket hai scelto «Aree dei reparti», controlla che le aree siano disegnate e abbiano il reparto.",
            ],
        },
        {
            "sintomo": "Il tecnico non vede i ticket in «Gestione ticket»",
            "fare": [
                "Controlla che abbia il permesso di gestione del tipo giusto (IT oppure MAN).",
                "Fagli ricaricare la pagina e togliere i filtri.",
            ],
        },
        {
            "sintomo": "Non arrivano i promemoria dell'escalation",
            "fare": [
                "Ticket → Impostazioni: controlla che l'escalation sia accesa e la soglia corretta.",
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla il lavoro di escalation dei ticket.",
                "Se il cluster è fermo segui «Le automazioni non partono» nel Manuale di emergenza.",
            ],
        },
        {
            "sintomo": "Un ticket manutenzione non compare su SharePoint (o viceversa)",
            "fare": [
                "Ticket → Impostazioni, scheda Manutenzione: controlla che la sincronizzazione sia spuntata e premi «Test SP».",
                "Sotto la spunta leggi «In coda verso SharePoint» e l'eventuale «Ultimo errore».",
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla «tickets_man_sharepoint_sync».",
                "Aspetta il giro successivo: la sincronizzazione passa ogni 5 minuti.",
            ],
        },
        {
            "sintomo": "Un allegato non si carica",
            "perche": "il portale controlla il contenuto vero del file, non solo l'estensione, e ha un limite di dimensione.",
            "fare": [
                "Prova a salvarlo come PDF o JPG.",
                "Controlla che sia sotto il limite di caricamento (100 MB).",
                "Da «Risolvi»: se un file è rifiutato il ticket resta aperto; toglilo con la × e premi di nuovo «Segna risolto».",
            ],
        },
    ],
}
