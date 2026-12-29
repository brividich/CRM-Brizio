GUIDA = {
    "slug": "fornitori",
    "titolo": "Fornitori",
    "area": "Produzione e operations",
    "sintesi": "Anagrafica fornitori con documenti a scadenza, requisiti di sicurezza per chi lavora in sede, ordini, valutazioni, asset, e per ogni ditta manutenzione, copie delle multifunzioni, scadenze e tecnici.",
    "parole": "durc duvri visura idoneità tecnico professionale polizza rct art 26 appalto requisiti fornitore fornitori ordine ordini valutazione albo partita iva accessi esterni visitatori ospiti consulenti guestportal reception badge tecnici tecnico ditta manutenzione ordinaria scadenza amministrativa odl ticket contratto assistenza ricambi fattura fatture copie mfc multifunzione stampanti scadenze esporta csv",
    "url": "fornitori:index",
    "prefissi": ("/fornitori/",),
    "uso": [
        {
            "id": "cercare",
            "titolo": "Cercare un fornitore",
            "blocchi": [
                ("passi", [
                    "Apri Fornitori e clicca «📋 Elenco fornitori».",
                    "Cerca per ragione sociale, partita IVA o città e clicca «Filtra».",
                    "Clicca «Apri →» per la scheda.",
                ]),
            ],
        },
        {
            "id": "requisiti",
            "titolo": "Requisiti per lavorare in sede (art. 26 D.Lgs. 81/2008)",
            "blocchi": [
                ("p", "In «Modifica» spunta «Lavora nei nostri locali» per appalti, manutenzioni e servizi in azienda. "
                      "Servono visura camerale, idoneità tecnico-professionale, DURC e DUVRI (obbligatori) e la polizza "
                      "RCT/RCO (consigliata), caricati in «Documenti» con la scadenza."),
                ("def", [
                    ("Documenti in regola", "tutti gli obbligatori validi."),
                    ("Documenti in scadenza", "un obbligatorio scade entro 30 giorni."),
                    ("Documenti non in regola", "un obbligatorio manca o è scaduto."),
                ]),
                ("p", "Se una ditta non in regola entra dal GuestPortal compare l'avviso in «Accessi esterni» e nella lista "
                      "«Presenti in azienda»; RSPP e ASPP dell'organigramma ricevono una notifica (mai una mail), una "
                      "volta per ingresso. Le scadenze sono anche nello Scadenzario."),
            ],
        },
        {
            "id": "scheda",
            "titolo": "La scheda del fornitore",
            "blocchi": [
                ("def", [
                    ("Documenti", "certificati e contratti con tipo e scadenza (DURC, visura, DUVRI, polizza…): «Carica» per aggiungerne (PDF, Office o immagini, massimo 15 MB)."),
                    ("Ordini", "con stato e importo: la somma è la spesa totale. «Salva ordine»."),
                    ("Valutazioni", "qualità, puntualità e comunicazione da 1 a 5 stelle. «Salva valutazione»."),
                    ("Asset", "macchine o contratti assegnati al fornitore. «Assegna» / «Rimuovi»."),
                ]),
            ],
        },
        {
            "id": "scheda-collegamenti",
            "titolo": "Manutenzione, copie, scadenze, tecnici e riepilogo della ditta",
            "blocchi": [
                ("p", "«Riepilogo annuale» conta un anno con la ditta (scegli tra gli ultimi 5): interventi chiusi e costo, ordinarie "
                      "eseguite e in ritardo, ticket delegati, verifiche, ingressi e ore in azienda, ordini, fatture copie, medie "
                      "delle valutazioni. Si guarda solo nel portale, non si esporta, e non dà giudizi. Ogni blocco segue il permesso del suo modulo."),
                ("p", "Nella scheda del fornitore queste schede mostrano ciò che esiste già negli altri moduli: non c'è niente da compilare e una scheda vuota lo dice senza errori."),
                ("def", [
                    ("Manutenzione", "interventi, ticket delegati, contratti di assistenza, verifiche impianti, ricambi e rinnovi di licenze. «Scheda manutenzione completa →» apre la pagina di Asset, con gli stessi numeri."),
                    ("Copie MFC", "macchine e fatture delle copie, con l'esito della Riconciliazione e i trimestri senza fattura della ditta."),
                    ("Scadenze", "documenti, contratti, verifiche periodiche e attività dello Scadenzario della ditta, in ordine di data; «In scadenza» = entro 30 giorni."),
                    ("Tecnici", "il registro dei tecnici della ditta: si registrano da soli quando entrano dal GuestPortal o quando un ingresso viene collegato a un intervento, oppure con «+ Nuovo tecnico». Se la ditta non è ancora tra i fornitori, in «Accessi esterni» il pulsante «+ Crea fornitore» crea il fornitore dal nome scritto nel GuestPortal e ci registra la persona. Il tecnico non riceve accesso al portale. «Modifica» per qualifica, contatti e attestati (facoltativi). Con il permesso di «Accessi esterni» si vedono anche ingressi, ore e chi è dentro ora."),
                ]),
                ("p", "«Copie MFC» compare da sola se il nome del fornitore è quello di Contatori; altrimenti collega il fornitore dal riquadro «Multifunzioni» della scheda con «Collega»."),
            ],
        },
        {
            "id": "elenco-filtri",
            "titolo": "Elenco: documenti ed esportazione",
            "blocchi": [
                ("ul", [
                    "Nell'elenco il filtro «Documenti di sicurezza» mostra le ditte in sede in regola, in scadenza o non in regola.",
                    "«Esporta CSV» scarica tutte le righe filtrate, non solo la pagina che vedi.",
                    "Nella pagina iniziale «Da guardare» elenca ditte non in regola, documenti e contratti in scadenza, interventi aperti affidati a una ditta: compare solo se c'è qualcosa.",
                ]),
            ],
        },
        {
            "id": "accessi-esterni",
            "titolo": "Accessi esterni (GuestPortal)",
            "blocchi": [
                ("p", "Visitatori, fornitori e consulenti che si registrano al chiosco della reception (GuestPortal). "
                      "Apri Fornitori → «Accessi esterni»."),
                ("def", [
                    ("Presenti ora", "chi ha fatto il check-in e non ancora il check-out, dal più vecchio: con badge, referente e da quanto tempo è in azienda."),
                    ("Storico", "le visite con ingresso nel periodo «Dal» / «Al» (di base gli ultimi 7 giorni), filtrabili per «Tipo» e con «Cerca» su nome, azienda, referente e motivo. Si vedono al massimo 500 visite: se sono di più la pagina lo dice e va ristretto il periodo."),
                    ("Azienda in blu", "la ditta è abbinata, oppure ha lo stesso nome di un fornitore attivo dell'HUB a meno di maiuscole, punteggiatura e forma giuridica (S.r.l., S.p.A., Snc…): il link apre la sua scheda."),
                    ("Ospite anonimizzato", "il GuestPortal ha già anonimizzato l'ospite per il GDPR: nome e azienda non si vedono più."),
                ]),
                ("p", "«Apri GuestPortal ↗» (e la voce di menu «Accessi azienda») apre il pannello del GuestPortal già "
                      "collegato con il tuo utente, senza ridigitare la password, se sei abilitato nel pannello."),
                ("nota", "I dati si leggono dal GuestPortal ogni volta che apri la pagina e non vengono copiati nell'HUB: "
                         "quando il GuestPortal cancella le visite vecchie (pulizia GDPR) spariscono anche qui."),
                ("p", "La colonna «Incaricato per» mostra i ticket, gli interventi, le manutenzioni, le scadenze e le "
                      "verifiche impianti a cui l'ingresso è stato collegato; «Collega…» (o «+ altro») apre la scelta "
                      "dell'intervento, con la ricerca che si aggiorna mentre scrivi e il filtro «Verifiche impianti»."),
            ],
        },
        {
            "id": "accessi-it",
            "titolo": "Accessi IT della ditta: account, contratto, software",
            "blocchi": [
                ("p", "Scheda «Accessi IT» del fornitore, visibile a chi vede il Security Center. Elenca gli account della ditta "
                      "nei nostri sistemi (Active Directory, Microsoft 365, VPN, portale, badge) presi dal Registro identità del SOC, "
                      "con tecnico, stato, ultimo accesso e accessi VPN degli ultimi 30 giorni; il clic su una riga apre il dettaglio a lato. "
                      "Sotto i pulsanti, il riquadro «Accessi» del SOC (VPN e Registro accessi della ditta), lo stesso del pannello "
                      "identità: si carica dopo la scheda e compare solo a chi ha il permesso del Security Center."),
                ("p", "In cima, «Controllo degli accessi IT»: Tutto a posto (verde), Da guardare (giallo) o Da sistemare (rosso), "
                      "con cosa fare per ogni voce: nessun dominio, dominio di posta pubblica (gmail.com, outlook.com…), dominio "
                      "scritto anche su un'altra ditta, domini senza account, account con più titolari o da confermare, account "
                      "attivi senza contratto valido, contratto che scade entro 30 giorni, alert aperti, VPN abilitate senza accessi "
                      "da 30 giorni, Registro identità non letto da più di 2 giorni."),
                ("def", [
                    ("Domini email", "in «Modifica», separati da virgola (es. ditta.it): ogni account con un indirizzo di quel dominio "
                                     "viene attribuito alla ditta dalla lettura notturna delle 05:50. Anche l'email dei tecnici vale."),
                    ("Contratto", "valido, scaduto o nessuno: dai contratti di assistenza attivi degli asset e dai documenti di tipo "
                                  "Contratto con la scadenza."),
                    ("Segnalazioni", "un account della ditta usato dopo la scadenza del contratto, con la ditta disattivata o senza "
                                     "nessun contratto apre un alert nel SOC (Impostazioni del SOC › Registro identità)."),
                    ("Software di cui applica gli aggiornamenti", "i programmi del Catalogo software in cui è scelta questa ditta in "
                                     "«Chi applica gli aggiornamenti», con le CVE che oggi colpiscono i PC (in rosso se ce n'è una sfruttata)."),
                ]),
                ("p", "Il riepilogo annuale conta anche gli eventi di sicurezza sul lavoro (Rilevazione incidenti) con la ditta coinvolta; "
                      "la scheda Scadenze mostra le scadenze degli asset con questa ditta in «Ditta che se ne occupa»; la Manutenzione i "
                      "ticket delegati, anche quelli aperti dal Security Center con «Apri il ticket per la ditta»."),
            ],
        },
        {
            "id": "reception",
            "titolo": "Pannello Reception",
            "blocchi": [
                ("p", "Fornitori → «Reception» è il pannello che prende il posto di quello del GuestPortal; finché non è attivo mostra un avviso giallo. Il menu ha quattro voci: Oggi (con quanti sono dentro), Inviti (con le richieste da decidere in rosso), Storico, Configurazione; le sottovoci della sezione aperta compaiono nella stessa barra dopo «›». A destra «+ Invito» e «+ Ingresso» sono sempre a portata di mano; da cellulare stanno in cima alla pagina."),
                ("def", [
                    ("Oggi", "in alto i numeri del giorno (dentro adesso, ingressi, attesi, cartellini liberi, richieste da decidere); a sinistra «Dentro adesso» con «Uscita», a destra «Attesi oggi» (gli inviti con il giorno di oggi). «+ Ingresso» apre al centro il modulo per chi non passa dal chiosco: cerca tra chi è già venuto (nome, azienda o email) e i dati si compilano da soli; email e telefono sono sotto «+ Email e telefono»; il referente si cerca per nome o reparto; il cartellino proposto è il primo libero. «+ Invito» apre il nuovo invito."),
                    ("Sale", "Configurazione → Sale: le sale riunioni proposte negli inviti. «Aggiungi la sala» con nome, casella Microsoft 365 e posti; «Modifica» per correggerle; «Proponi» / «Togli» per sceglierle. Sono le stesse sale del KICK-OFF."),
                    ("Inviti", "scheda «Inviti»: i codici validi e usati, con giorno, ora e sala; «+ Invito» apre al centro il modulo, l'ospite riceve codice e QR e, se indichi il giorno, ospite e referente ricevono anche l'invito in calendario. Il giorno va da oggi a un anno, come in «Annuncia una visita»; sotto «Validità del codice», «Valido fino al» vuoto = fino alla fine del giorno della visita (senza giorno, 7 giorni); una data prima della visita non è accettata. «Prenota una sala» prenota una sala riunioni dal calendario del referente (come in «Annuncia una visita»); «Elimina» su un invito con sala cancella anche l'evento Outlook e libera la sala. Scheda «Richieste»: le richieste di appuntamento dal modulo pubblico dopo la conferma dell'email; «Accetta» (con «Dalle», «Alle» e sala facoltativa) manda codice e QR (se la persona indicata non è riconosciuta scegli prima il referente), «Rifiuta» manda una mail con la nota. Le decise restano visibili 30 giorni."),
                    ("Invito per più persone", "nel modulo «+ Invito» (e in «Annuncia una visita» per i dipendenti) «+ Aggiungi una persona» aggiunge nome, email e azienda di chi viene insieme (fino a 20 persone, una email diversa per ognuno). Ognuno riceve il suo codice e QR; giorno, ora, referente e motivo valgono per tutti, la sala resta sul primo. Il referente riceve una mail sola con tutti i nomi e i codici. Al chiosco chi arriva per primo (con il codice, il QR o scrivendo il nome) vede «Sei insieme a…?» con gli altri già spuntati: toglie la spunta a chi non c'è e tocca «Registra anche loro». Entrano tutti, ognuno con il suo cartellino; se i cartellini finiscono, chi resta senza passa dalla reception. Chi conferma accetta l'informativa anche per gli altri (resta scritto nella loro visita). Chi non viene spuntato entra più tardi con il suo codice. All'uscita, con il cartellino di uno compare «Escono con te» con gli altri ancora dentro già spuntati. Al referente arriva un solo avviso di arrivo con tutti i nomi e i cartellini (aspetta al massimo 2 minuti la conferma degli altri). In Inviti e in Oggi «con …» mostra chi viene insieme e, quando qualcuno è già entrato, «Arrivati 2 di 4»; in Oggi «Uscita di tutti (N)» fa uscire tutto il gruppo dal pannello."),
                    ("Gruppi", "Oggi → «Importa elenco»: per una classe o una delegazione scarica il modello Excel (Cognome, Nome, Azienda / scuola, Email, Telefono; obbligatori cognome e nome, al massimo 500 righe), compilalo e collegalo a «Nuovo invito» (capogruppo, referente, giorno; se metti l'email riceve codice e QR), a «Invito già fatto» o a «Chi è già dentro». I partecipanti entrano quando il capogruppo usa il codice o si registra al chiosco con lo stesso nome o email nel giorno dell'invito, ed escono con la sua «Uscita». Di base senza cartellino; «Assegna i cartellini» li dà a tutti. Se una riga ha un errore (cognome o nome mancanti, email non valida o già di un'altra persona) non viene aggiunto nessuno e la pagina elenca le righe da correggere; ricaricando l'elenco aggiornato chi c'è già si salta. In Inviti «+N nel gruppo» e in Oggi «+N con lui» aprono l'elenco; «Togli» toglie una persona (se è dentro registra l'uscita)."),
                    ("Allegati", "nella scheda di una visita (da Storico o da Oggi) «Allegati» → «Allega»: PDF, Excel, Word o immagini fino a 10 MB, per esempio l'elenco di un gruppo. Si scaricano solo dal pannello e si cancellano con la visita alla scadenza della conservazione."),
                    ("Storico", "le visite con i filtri; aprendone una correggi l'uscita, oppure «Riapri» entro 7 giorni. Le correzioni restano scritte nella visita."),
                    ("Configurazione", "schede Referenti (i dipendenti scelti al chiosco, presi dall'anagrafica Novicrom con «Cerca un dipendente»; «Aggiorna dall'anagrafica» riallinea e disattiva chi non è più in forza), Ditte accreditate (ditte e nominativi del chiosco), Cartellini (stato, «Aggiungi», «Etichette con QR») e Impostazioni (logo del chiosco, «Motivi di visita collegabili a ticket e interventi» per «Le tue visite», avviso «Passa dalla reception» per le ditte non in regola, cancellazione dei dati oltre il termine). Nella scheda di una visita collegata compare «Per» con il numero del ticket o dell'intervento."),
                ]),
                ("p", "A fine giornata, dal lunedì al venerdì alle 19, chi ha il ruolo indicato in «reception_usciti_ruoli» (per ora l'Information Technology Manager) riceve una notifica con chi risulta ancora dentro."),
            ],
        },
        {
            "id": "annuncia",
            "titolo": "Annuncia una visita",
            "blocchi": [
                ("p", "«Annuncia una visita», nella barra in alto, è per tutti i dipendenti: scrivi nome, email dell'ospite e giorno e premi «Annuncia e invia». "
                      "Se vengono in più persone, «+ Aggiungi una persona» aggiunge nome, email e azienda di ognuno (fino a 20, email diverse): ognuno riceve il suo codice, tu un solo invito in calendario, e al chiosco chi arriva per primo conferma anche gli altri («Sei insieme a…?»); in «Le tue visite» compare «con …». "
                      "L'ospite riceve una mail con il codice e il QR per entrare dal chiosco, valido fino alla fine di quel giorno; tu ricevi l'invito in calendario "
                      "e, quando arriva, la mail di avviso. Al primo annuncio entri nell'elenco dei referenti scelti al chiosco."),
                ("p", "Sui tuoi ospiti attesi «Cambia o annulla» apre una finestra: «Cambia giorno» (con «Dalle» e «Alle») rimanda la mail con lo stesso codice e a te l'invito in calendario aggiornato; la sala si riprenota per il nuovo giorno se è libera, altrimenti un avviso dice di sceglierne un'altra. «Annulla la visita» manda all'ospite la mail «Visita annullata» e il codice non vale più. Con un invito per più persone «Vale anche per …» (spuntato) cambia o annulla tutto il gruppo; senza spunta vale solo per quell'ospite, che esce dal gruppo. Sulle visite passate «Invita di nuovo» riapre il modulo con le stesse persone (anche gli altri del gruppo) e lo stesso motivo: scegli solo il nuovo giorno. Per gli inviti di gruppo «Arrivati 2 di 4» dice quanti sono già entrati."),
                ("p", "«Prenota una sala» (sotto «Dalle» e «Alle») mostra le sale riunioni del giorno scelte in Reception → Configurazione → Sale: in arancione quelle già prenotate "
                      "nel portale (incontri KICK-OFF e altre visite), in rosso quelle occupate in Outlook. Tocca un orario libero su una sala: si compilano sala, «Dalle» e «Alle» "
                      "(la durata resta quella scritta, un'ora se manca). La sala si prenota in Outlook dal tuo calendario, con la sala invitata come risorsa: "
                      "se in Outlook è già occupata rifiuta e ricevi la risposta. Una sala già prenotata nel portale in quell'orario blocca l'annuncio con un messaggio, salvo che quella prenotazione sia stata cancellata o rifiutata in Outlook. Nei blocchi della griglia c'è scritto chi occupa la sala (per Outlook il nome di chi l'ha prenotata). Accanto alla sala delle visite attese c'è lo stato della prenotazione in Outlook: «Sala confermata», «In attesa della risposta della sala», «Sala rifiutata: è già occupata», «Prenotazione cancellata in Outlook: la sala è libera» o «Solo nel portale». «Verifica sala» lo chiede subito a Outlook; comunque il portale lo rilegge ogni 2 ore (dalle 7 alle 19, lunedì-venerdì) e, se la sala è stata rifiutata o cancellata, ti manda una mail una volta sola."),
                ("p", "In «Richieste per te» trovi le richieste di appuntamento degli esterni che hanno indicato te: «Accetta» (puoi cambiare «Dalle», mettere «Alle», prenotare una sala e aggiungere una nota) "
                      "manda codice e QR, «Rifiuta» manda una mail con la nota. Puoi decidere solo le richieste rivolte a te; le altre le assegna la reception."),
                ("p", "«Le tue visite» elenca gli ospiti di cui sei il referente: attesi (con il codice), presenti e passati negli ultimi 30 giorni. "
                      "Le visite di lavoro (motivi accesi in Reception → Impostazioni → «Motivi di visita collegabili a ticket e interventi», e le ditte accreditate) "
                      "hanno «Collega»: scegli un ticket IT, un ticket manutenzione o un intervento dall'elenco, oppure scrivi il numero "
                      "(MAN-2026-0012, IT-2026-0003, 342), e premi «Collega». È lo stesso collegamento del riquadro «Presenze in azienda della ditta»: "
                      "lo vedi nel ticket o intervento, conta nelle ore in azienda e nel rapportino e resta anche dopo la cancellazione della visita. "
                      "«×» accanto al numero toglie un collegamento fatto da te."),
                ("p", "Nell'elenco trovi i ticket aperti da te o assegnati a te, quelli delegati alla ditta dell'ospite se li gestisci, e gli interventi assegnati a te, "
                      "dei tuoi ticket o della ditta se esegui le manutenzioni. Un ticket che hai solo aperto si collega ma non passa alla ditta: "
                      "la delega la decide chi lo gestisce. Annunciando un ospite con un motivo di lavoro compare «Ticket o intervento»: "
                      "il collegamento si crea quando l'ospite entra con il codice; fino ad allora lo cambi o lo togli dalla riga dell'ospite atteso."),
                ("p", "Il modulo pubblico per gli esterni è all'indirizzo https://hub.costruzioninovicrom.it/richiesta-visita/: chiede nome, email, chi vogliono incontrare, giorno (da domani a 90 giorni) e motivo. "
                      "La richiesta arriva solo dopo che l'esterno ha confermato l'email entro 48 ore."),
                ("nota", "Funziona dopo il passaggio della reception all'HUB: prima la pagina mostra un avviso giallo e i pulsanti sono spenti, perché il codice non varrebbe al chiosco."),
            ],
        },
        {
            "id": "chiosco",
            "titolo": "Chiosco della reception nell'HUB",
            "blocchi": [
                ("p", "All'indirizzo /chiosco/ dell'HUB il visitatore registra ingresso e uscita senza login, con la tastiera a schermo. "
                      "Il pulsante «Chiosco» in Accessi esterni lo apre. "
                      "Si apre solo dalle postazioni abilitate: dalle altre dice «Chiosco non abilitato». Ingressi, cartellini e mail al referente "
                      "restano quelli del GuestPortal, quindi le visite compaiono in Accessi esterni come sempre. "
                      "Tutti, fornitori accreditati compresi, devono confermare di aver letto l'informativa privacy prima di entrare."),
                ("passi", [
                    "«Tocca per entrare», poi «Come ti chiami?»: prima il cognome, poi il nome, «Avanti». Dalla terza lettera compaiono fino a 6 cognomi già presenti (visitatori recenti e nominativi delle ditte accreditate); per il nome, solo i nomi di chi ha quel cognome. Nessuna azienda nei suggerimenti.",
                    "Se qualcuno con esattamente quel nome è già venuto (negli ultimi 12 mesi, o è un nominativo di una ditta accreditata), il totem mostra solo la sua azienda: si tocca la propria. Più righe = omonimi. «No, non sono io: prima visita» se nessuna è giusta.",
                    "Prima visita: «Per quale azienda?» (si scrive, nessun suggerimento), email e telefono facoltativi.",
                    "«Chi vieni a trovare?»: i referenti in azienda adesso (secondo le timbrature, come «Presenti in azienda») sono già a pulsanti, in ordine di cognome; si tocca il nome. Con molti nomi compaiono le iniziali («Tutti», A, B, …) per restringere, oppure si scrive nel campo in alto. Chi torna trova in testa, evidenziato, il referente dell'ultima volta («Come l'ultima volta»). Sotto il nome di ogni referente c'è il reparto; se in anagrafica c'è la foto del dipendente compare al posto delle iniziali. Nome, reparto e foto si ripetono sul pass a destra dopo la scelta. I nomi con simboli (es. «!! NESSUN REFERENTE !!» importato dal GuestPortal) vanno in fondo e non sono mai proposti come ultima volta.",
                    "«Perché sei qui oggi?»: si tocca il motivo (i fornitori accreditati saltano questa domanda).",
                    "«Informativa privacy»: va spuntata «Ho letto e accetto»; solo allora si accende «Confermo l'ingresso». Chi l'ha già accettata (riconosciuto da nome e cognome o dal codice d'invito) vede «Informativa già accettata» e conferma soltanto; se il testo dell'informativa cambia, tutti la rileggono e la spuntano al primo ingresso successivo. Prima visita spunta sempre.",
                    "«Sono già stato qui» (il cerchio verde accanto a «Tocca per entrare», e anche sotto «Come ti chiami?») è l'ingresso rapido dei tecnici delle ditte accreditate: «Di quale ditta sei?» mostra le ditte attive con almeno un tecnico attivo, in ordine di ingressi (le più frequenti in alto; con più di 12 ditte compaiono le iniziali); poi «Chi sei?» con i tecnici della ditta come cognome e iniziale, anche loro dai più frequenti. Chi risulta già dentro è spento («Già entrato: prima registra l'uscita»). Niente referente né motivo: l'avviso va all'email impostata sulla ditta, altrimenti a quella delle Impostazioni; se non c'è nessuna email il totem dice «Passa dalla reception prima di entrare». L'informativa si spunta solo se il tecnico non ha già accettato la versione in vigore. «La mia ditta non c'è: prima volta» torna al percorso normale.",
                    "«Esco»: si tocca il numero del proprio cartellino tra quelli in uso, oppure lo si scrive o si mostra il QR.",
                    "Salvaschermo: dopo 2 minuti senza tocchi il totem torna all'inizio, dopo 3 lo schermo diventa nero con l'ora (grigio scuro) che cambia posto ogni 20 secondi, così lo schermo sempre acceso non si segna. Si riaccende con un tocco ovunque o con il lettore di badge; il tocco che lo riaccende non preme il pulsante che c'è sotto.",
                ]),
                ("p", "A destra il pass si compila man mano: toccando una riga si torna a quella domanda. Il totem non mostra mai elenchi di visitatori o di aziende."),
                ("nota", "Dopo 2 minuti senza tocchi torna alla schermata iniziale e cancella i dati scritti. La scansione del QR compare solo se l'HUB è in HTTPS: "
                         "altrimenti il browser non dà accesso alla fotocamera e si usano numero del cartellino e codice a mano."),
            ],
        },
        {
            "id": "da-collegare",
            "titolo": "Ingressi da collegare",
            "blocchi": [
                ("p", "In «Accessi esterni» una riga dice quanti ingressi di ditte degli ultimi 30 giorni non hanno un intervento. "
                      "«Da collegare» mostra solo quelli: da ognuno «Collega…», oppure «Non serve» se la persona è venuta per una riunione o una consegna. "
                      "«annulla» sulla riga, nell'elenco completo, lo rimette. È un promemoria: non blocca niente e i visitatori non contano."),
            ],
        },
        {
            "id": "presenze-interventi",
            "titolo": "Collegare l'ingresso della ditta a ticket, interventi, manutenzione o scadenza",
            "blocchi": [
                ("p", "Si può partire da due parti: dall'ingresso (Fornitori → «Accessi esterni» → «Collega…» sulla riga "
                      "dell'esterno: si sceglie il ticket, la manutenzione straordinaria o l'intervento, la manutenzione ordinaria o la scadenza e si clicca «Collega»; "
                      "i filtri in alto mostrano un tipo solo e valgono anche per ticket e interventi già chiusi) oppure dall'intervento, "
                      "oppure dalla visita, da parte del referente («Annuncia una visita» → «Le tue visite» → «Collega»), "
                      "oppure con il riquadro «Presenze in azienda della ditta» nei ticket di manutenzione o delegati, e nei ticket IT con ingressi già collegati (scheda «Interventi» "
                      "della gestione), negli interventi aperti o chiusi, in «Chiudi intervento», in «Registra l'esecuzione» delle manutenzioni ordinarie, "
                      "nella pagina di modifica delle scadenze degli asset e nella scheda delle attività dello Scadenzario."),
                ("p", "Il collegamento è una prova di presenza: non registra la manutenzione e non rinnova la scadenza. "
                      "Se la manutenzione, la scadenza o l'attività non ha ancora una ditta, prende quella dell'ingresso; "
                      "un ente già scritto a mano su una scadenza dell'asset non viene cambiato. "
                      "Una manutenzione eseguita, un ticket o un intervento chiusi si possono collegare anche dopo: "
                      "non si collega solo ciò che è annullato, e un ticket o un intervento chiuso non cambia ditta."),
                ("p", "Una visita può valere per più voci, per esempio più scadenze amministrative controllate lo stesso giorno: in «Collega…» "
                      "spuntale, oppure «Spunta tutte», e premi «Collega le selezionate». Dal riquadro ci arrivi con «Anche su altre…» sulla riga dell'ingresso. "
                      "Le ore in azienda di quella visita valgono per ogni voce; nel «Riepilogo annuale» contano una volta sola."),
                ("p", "«Usa nel rapportino» compare nel riquadro quando c'è un ingresso collegato con l'uscita: le ore in "
                      "azienda bastano per chiudere. In «Chiudi intervento» riempie «Tempo impiegato» e la data di chiusura; "
                      "nel ticket apre «Registra intervento» con tecnico, inizio, fine e ore; in «Registra l'esecuzione» "
                      "riempie «Eseguita il» e aggiunge tecnici e orari alle note. Non salva niente: controlli e salvi tu."),
                ("p", "Se il ticket o l'intervento non ha ancora una ditta e quella dell'ingresso si riconosce, collegando la si "
                      "imposta: il ticket diventa «Delegato a fornitore» (con un commento interno), l'intervento passa a esecuzione "
                      "«Esterna» con quella ditta (scritto nel registro dell'intervento). Una ditta già impostata non viene cambiata. "
                      "Se la ditta non era ancora tra i fornitori dell'HUB il riquadro lo dice: crea il fornitore (o abbina la ditta in «Ditte GuestPortal»), "
                      "riapri il ticket o intervento e clicca «Imposta come ditta» nel riquadro, senza ricollegare l'ingresso."),
                ("passi", [
                    "Imposta la ditta: «Delegato a fornitore» nel ticket, il fornitore nell'intervento.",
                    "Il riquadro propone gli ingressi della ditta dal giorno prima dell'apertura fino alla chiusura (al massimo 90 giorni): sotto «Ingressi della ditta da collegare» clicca «Collega» su quelli giusti.",
                    "Se la ditta non compare (azienda scritta in modo diverso al chiosco), usa «Collega a mano un ingresso del giorno»: scegli il giorno, «Mostra ingressi», poi «Collega».",
                    "«Togli» annulla un collegamento sbagliato, finché l'intervento non è annullato.",
                ]),
                ("def", [
                    ("Totale in azienda", "somma del tempo tra entrata e uscita degli ingressi collegati."),
                    ("Avviso giallo sulle ore", "nei ticket e negli interventi: le ore registrate negli interventi superano di oltre 15 minuti la presenza in azienda. Controlla il rapportino prima di approvare la fattura."),
                    ("Ancora dentro", "il tecnico non ha ancora fatto il check-out: l'uscita si completa da sola alla prossima apertura del riquadro."),
                ]),
                ("nota", "Al collegamento l'HUB salva giorno, entrata, uscita e nome del tecnico: restano nel ticket o intervento come prova "
                         "dell'intervento anche dopo la pulizia GDPR del GuestPortal. Il riquadro lo usano i gestori del ticket e chi "
                         "esegue le manutenzioni."),
            ],
        },
        {
            "id": "presenze-docenti",
            "titolo": "Collegare l'ingresso del docente esterno alla sessione formativa",
            "blocchi": [
                ("p", "Lo stesso collegamento vale per la formazione: nel dettaglio di un'edizione (Anagrafica → Formazione → "
                      "sessione) il riquadro «Presenze in azienda del docente» propone gli ingressi con il nome del docente "
                      "(anche in ordine inverso) o con l'azienda dell'ente di formazione, dal giorno prima dell'inizio alla fine. "
                      "Da Accessi esterni, «Collega…» elenca anche le sessioni in corso il giorno dell'ingresso, prima quelle del docente."),
                ("def", [
                    ("Anche dopo", "si collega anche a edizione completata o approvata; non a un'edizione annullata."),
                    ("Ore in aula a registro", "somma delle giornate dell'edizione con la pausa: se superano di oltre 15 minuti la presenza in azienda compare l'avviso giallo."),
                    ("Chi lo usa", "chi può modificare la formazione; nessuna ditta viene impostata."),
                ]),
            ],
        },
        {
            "id": 'avvisi-reception',
            "titolo": 'Avvisi della reception',
            "blocchi": [
                ('ul', ["Richiesta di visita rimasta senza risposta: quando viene tolta (7 giorni dopo il giorno chiesto) chi l'ha mandata riceve una mail che non è più valida.", "Invito cancellato dall'elenco Inviti prima della visita: l'ospite riceve una mail che la visita è annullata e il codice non vale più.", 'Se la reception approva o rifiuta una richiesta al posto del referente, il referente lo trova in campanella e per mail.']),
            ],
        },
    ],
    "admin": [
        {
            "id": "gestire",
            "titolo": "Creare e disattivare",
            "blocchi": [
                ("ul", [
                    "«+ Nuovo fornitore», compila i dati e clicca «Salva fornitore».",
                    "Un fornitore che non si usa più si disattiva («Disattiva»), non si elimina: i suoi ordini e le manutenzioni restano collegati.",
                    "I permessi del modulo Fornitori sono separati da quelli di Anagrafica HR (Amministrazione → Accessi).",
                ]),
            ],
        },
        {
            "id": "chiosco-admin",
            "titolo": "Abilitare il chiosco su una postazione",
            "blocchi": [
                ("passi", [
                    "Nel file .env dell'HUB scrivi l'IP del PC della reception in CHIOSCO_ALLOWED_IPS (più valori separati da virgola, anche reti come 10.0.5.0/24).",
                    "Se serve, imposta GUESTPORTAL_CHIOSCO_API_URL con l'indirizzo delle API del GuestPortal.",
                    "Riavvia l'HUB e apri /chiosco/ dalla postazione. Più totem: tutti gli IP nella stessa riga, separati da virgola.",
                    "Logo: Reception → Configurazione → Impostazioni → «Logo del chiosco», PNG, JPG o WEBP fino a 1 MB (meglio chiaro o trasparente: il totem è scuro). «Togli il logo» rimette la scritta.",
                ]),
                ("passi", [
                    "Passaggio dal GuestPortal: dai all'utente MySQL il permesso di lettura su tutte le tabelle (docs/integrazioni/guestportal/README.md).",
                    "Lancia manage.py importa_guestportal: è una prova e mostra solo i conteggi. Poi, a chiosco fermo, manage.py importa_guestportal --apply.",
                    "Imposta RECEPTION_NATIVA=1 nel .env e riavvia HUB e qcluster.",
                ]),
                ("passi", [
                    "Richieste di appuntamento dagli esterni: RECEPTION_RICHIESTE_PUBBLICHE=1 nel .env (serve anche RECEPTION_NATIVA=1) e riavvio. Spento, /richiesta-visita/ risponde «pagina non trovata».",
                    "Da internet il link è https://hub.costruzioninovicrom.it/richiesta-visita/: il portale è già pubblicato su Entra Application Proxy (app «Approvazioni»). Gli esterni senza account aziendale lo aprono solo se la preautenticazione dell'app è «Passthrough»: con «Microsoft Entra ID» si fermano al login Microsoft. Se il link nella mail di conferma porta all'indirizzo interno, scrivi quello pubblico in RECEPTION_RICHIESTE_URL_PUBBLICO.",
                    "Sale per le visite: Reception → Configurazione → Sale. Le sale sono le stesse degli incontri KICK-OFF (una casella Microsoft 365 per sala): da lì si aggiungono, si correggono nome, casella e posti, e con «Proponi» / «Togli» si sceglie quali compaiono in «Prenota una sala». Le visite non compaiono nel KICK-OFF: lì la sala risulta occupata solo da Outlook. Senza casella la sala resta segnata solo nel portale. Per prenotarla in Outlook servono le credenziali Graph già usate dal KICK-OFF (permesso Calendars.ReadWrite sulle caselle dei referenti). Senza sale configurate «Prenota una sala» non compare.",
                    "Chi avvisare per «Sono già stato qui»: Reception → Configurazione → Impostazioni → «Chiosco «Sono già stato qui»: chi avvisare» (email predefinita, si propongono quelle dei referenti) e, per ogni ditta, «Chi avvisare quando entra con «Sono già stato qui»» in Configurazione → Ditte accreditate, che vince sull'impostazione. Per ora ogni ditta accreditata attiva vale «in regola»: per toglierla dal pulsante «Disattiva» la ditta o il tecnico.",
                    "Referenti al chiosco: compaiono solo quelli in azienda secondo le timbrature Solari, aggiornati a ogni «Chi vieni a trovare?». Servono il collegamento all'anagrafica («Aggiorna dall'anagrafica» in Configurazione → Referenti) e il codice fiscale in anagrafica; chi non è collegato non compare. Se Solari non risponde o nessun referente risulta presente, il totem li mostra tutti.",
                    "Pagina pubblica e mail: Reception → Configurazione → Impostazioni. «Pagina pubblica «Richiesta di visita»»: titolo, testo sotto il titolo e colore principale; la grafica è quella NOVICROM HUB delle mail (logo su fascia bianca con riga arancione, blu #002b5c). «Testi delle mail agli esterni»: oggetto e testo della mail con il codice d'invito (il QR con il codice compare da solo sotto il testo, dentro la mail), della conferma della richiesta e del rifiuto. Le parole tra graffe ({nome}, {codice}, {link}…) diventano i dati veri; {codice} nell'invito e {link} nella conferma sono obbligatori. Campo vuoto o «Ripristina il predefinito» = testo standard. «Mandami una prova» manda la mail con dati d'esempio al tuo indirizzo. Le mail usano il modello NOVICROM HUB con un piè di pagina per gli esterni («Messaggio automatico di Costruzioni Novicrom Srl…»).",
                    "Foto dei referenti al chiosco: è la foto della scheda del dipendente in anagrafica (miniatura), solo per i referenti collegati all'anagrafica («Aggiorna dall'anagrafica» in Configurazione → Referenti) e solo con RECEPTION_NATIVA=1. La serve /chiosco/foto/ alle sole postazioni in CHIOSCO_ALLOWED_IPS. È un dato personale mostrato ai visitatori: i dipendenti vanno informati (informativa interna).",
                    "Chi riceve nell'HUB la notifica delle richieste confermate: i ruoli nell'impostazione reception_richieste_ruoli (per ora l'Information Technology Manager). Il referente riconosciuto riceve anche la mail.",
                    "«Annuncia una visita» si apre con il permesso reception.annuncia.view, nella dotazione base di ogni ruolo: dopo il deploy premi «Sincronizza i permessi delle pagine».",
                ]),
                ("nota", "Con CHIOSCO_ALLOWED_IPS vuoto il chiosco resta chiuso per tutti. Serve anche l'IP vero del client: se l'HUB vede 127.0.0.1, controlla il proxy fidato di Waitress. Non pubblicare /chiosco/ su Entra Application Proxy."),
            ],
        },
        {
            "id": "guestportal",
            "titolo": "Collegare il GuestPortal",
            "blocchi": [
                ("ul", [
                    "Permessi: in Amministrazione → «Ruoli e permessi», riga «Reception e visitatori» (area Persone). «Vedere» apre Accessi esterni, Oggi, Storico, scheda della visita e Richieste; «Creare» / «Modificare» / «Cancellare» registrano ingressi e uscite, inviti, richieste, referenti, ditte e cartellini; «Impostazioni» apre Reception → Configurazione → Impostazioni. Il menu del pannello mostra solo le voci che la persona può aprire. Mostra dati personali dei visitatori: darlo solo a reception, sicurezza e responsabili. Dopo una modifica premi «Sincronizza i permessi delle pagine».",
                    "Il link «Apri GuestPortal» / «Accessi azienda» è aperto a chi ha fatto l'accesso all'HUB, come il vecchio link diretto: chi entra nel pannello lo decide il GuestPortal (Utenti admin del pannello).",
                    "Database: sul MySQL del GuestPortal crea un utente con solo SELECT su Visits, Guests e Suppliers e metti host, nome database, utente e password in GUESTPORTAL_DB_* del .env dell'HUB (vedi docs/integrazioni/guestportal/README.md). Dal server HUB deve essere aperta la porta 3306.",
                    "Accesso automatico: GUESTPORTAL_SSO_SECRET nel .env dell'HUB deve essere uguale a GP_SSO_SECRET in config/sso.php del GuestPortal. Senza segreto il link apre il login normale del pannello.",
                    "Dopo aver cambiato il .env riavvia il portale (sito IIS).",
                    "Ditte: in Fornitori → «Ditte GuestPortal» scegli per ogni fornitore del GuestPortal il fornitore dell'HUB e clicca «Salva» (con lo stesso nome a meno di maiuscole, punteggiatura e forma giuridica è già proposto: «Rossi Impianti» = «ROSSI IMPIANTI S.R.L.»). Senza abbinamento l'ingresso si riconosce solo con lo stesso nome a meno di quelle differenze, e solo se un unico fornitore HUB ha quel nome; con nomi davvero diversi (sigle, nomi commerciali) serve l'abbinamento. La pagina usa il permesso di «Modifica fornitore».",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "La scheda «Tecnici» è vuota o non elenca tutti",
            "fare": [
                "Se nel GuestPortal la ditta ha un altro nome, abbinala in Fornitori → «Ditte GuestPortal».",
                "Chi è già uscito prima del controllo ogni 10 minuti si registra da «Entrati ma non ancora registrati» («Registra» / «Registra tutti»).",
                "Il registro resta anche dopo la pulizia GDPR del GuestPortal; ingressi e ore delle visite cancellate non si vedono più.",
            ],
        },
        {
            "sintomo": "Non vedo la scheda «Copie MFC» o «Tecnici»",
            "fare": [
                "«Copie MFC»: collega il fornitore dal riquadro «Multifunzioni» della scheda; serve il permesso delle fatture di Contatori.",
                "Nei «Tecnici» ingressi e ore richiedono il permesso di «Accessi esterni»; aggiungere e modificare richiedono quello di modifica del fornitore.",
            ],
        },
        {
            "sintomo": "Il fornitore non compare nelle manutenzioni degli asset",
            "fare": ["Controlla che il fornitore sia attivo.", "Nella scheda fornitore assegna l'asset o il contratto."],
        },
        {
            "sintomo": "Accessi esterni: avviso giallo «Collegamento al database del GuestPortal non configurato»",
            "perche": "Mancano GUESTPORTAL_DB_HOST, GUESTPORTAL_DB_USER o GUESTPORTAL_DB_PASSWORD nel .env.",
            "fare": ["Compila le chiavi GUESTPORTAL_DB_* nel .env persistente e riavvia il portale."],
        },
        {
            "sintomo": "Accessi esterni: «Il database del GuestPortal non risponde»",
            "perche": "MySQL fermo, porta 3306 chiusa dal server HUB, password cambiata o utente senza SELECT.",
            "fare": [
                "Dal server HUB prova la porta: Test-NetConnection <host MySQL> -Port 3306.",
                "Controlla che l'utente MySQL esista e abbia SELECT su Visits, Guests, Suppliers.",
            ],
        },
        {
            "sintomo": "Il riquadro «Presenze in azienda» non propone gli ingressi della ditta",
            "perche": "Ditta non impostata nel ticket o intervento, fornitore del GuestPortal non abbinato e azienda scritta diversamente al chiosco, oppure ingresso fuori dal periodo dell'intervento.",
            "fare": [
                "Imposta «Delegato a fornitore» (ticket) o il fornitore (Interventi).",
                "Abbina la ditta in Fornitori → «Ditte GuestPortal».",
                "In alternativa usa «Collega a mano un ingresso del giorno».",
            ],
        },
        {
            "sintomo": "«Apri GuestPortal» porta alla pagina di login invece che dentro il pannello",
            "perche": "Segreto SSO assente o diverso tra HUB e GuestPortal, utente non presente o disattivato fra gli utenti admin del pannello, oppure orologi dei due server sfasati di oltre 30 secondi.",
            "fare": [
                "Sul server GuestPortal leggi le righe «[SSO] accesso rifiutato: …» in C:\\Windows\\Temp\\guestportal.log: il motivo è scritto lì.",
                "«firma non valida» = segreti diversi; «utente non abilitato in AdminUsers» = aggiungi l'utente nel pannello; «token scaduto o orologi non allineati» = sincronizza l'ora dei server.",
            ],
        },
    ],
}
