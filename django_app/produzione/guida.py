"""Guida d'uso della sezione Controllo dimensionale (pulsante «? Guida» e PDF).

Le etichette sono quelle dei template ``produzione/elenco.html`` e ``produzione/scheda.html``;
se cambiano, va aggiornata anche ``core/guide_moduli/contenuti/produzione.py``.
"""
from __future__ import annotations

TITOLO = "Controllo dimensionale"
SOTTOTITOLO = "Ogni P/N con i suoi OP e i suoi FAI; ogni OP con i documenti di produzione, i programmi CAM e CMM e le anomalie."

SEZIONI: list[dict] = [
    {
        "id": "cosa",
        "titolo": "A cosa serve",
        "blocchi": [
            ("p", "Gli OP sono un elenco unico, lo stesso di Gestione anomalie: la sezione non li copia, li legge. "
                  "Per ogni OP la scheda raccoglie quello che gli altri moduli sanno di quell'OP, così non serve "
                  "cercarlo modulo per modulo."),
            ("def", [
                ("Documenti registrati", "cicli, disegni, DIP, piani di controllo, certificati, rapporti di collaudo e "
                 "gli altri tipi decisi in Impostazioni, con revisione, data e cartella di rete."),
                ("FAI", "dal Registro FAI. Il FAI è del P/N, non del singolo OP: tutti gli OP dello stesso P/N "
                 "condividono gli stessi FAI e la stessa situazione (in regola, da verificare, da ripetere)."),
                ("Programmi CAM e CMM", "dalle righe del KICK-OFF dello stesso P/N, con codice, cartella e stato."),
                ("Anomalie", "quante sono e quante aperte, con il link a Gestione anomalie già filtrata sull'OP."),
            ]),
            ("p", "FAI, programmi e KICK-OFF seguono i permessi del modulo KICK-OFF: chi non li ha non li vede."),
        ],
    },
    {
        "id": "elenco",
        "titolo": "Elenco degli OP",
        "blocchi": [
            ("p", "«Controllo dimensionale» nel menu Produzione. La tabella mostra gli OP dal più recente, con P/N, "
                  "capocommessa, CAR, stato e quanti documenti, FAI e anomalie aperte hanno. Cerca per OP, P/N, "
                  "capocommessa o CAR e filtra per stato; un clic sull'OP apre la sua scheda."),
            ("p", "Dopo gli OP del portale ci sono quelli letti solo nei report CMM (dal 2016), con l'etichetta «da report CMM»: P/N, "
                  "numero di report, quanti con quote fuori, ultimo report. Sono storico: niente stato, documenti o anomalie, e in "
                  "Gestione anomalie non compaiono. La loro scheda ha Pezzi, Report CMM, FAI e Programmi. Filtri: «Tutti», «Del portale», "
                  "«Solo da report CMM»; lo stato e «Da sistemare» valgono solo per gli OP del portale. Se poi l'OP si crea nel "
                  "portale, vale quello."),
            ("p", "«+ Nuovo OP» apre un pannello a lato: causale (OP, OG…), anno, numero, P/N, fase, capocommessa, CAR, "
                  "collaudo di benestare e note. Il titolo è causale/anno/numero e non può esistere già. Creato l'OP, si apre "
                  "la sua scheda. Le regole e le liste di capicommessa e CAR sono quelle di Gestione anomalie, che crea "
                  "nello stesso elenco. Serve il permesso «Controllo dimensionale - Nuovo OP» (di default solo admin)."),
        ],
    },
    {
        "id": "pn",
        "titolo": "P/N",
        "blocchi": [
            ("p", "La pagina «P/N» elenca tutti i P/N: quelli degli OP, dei KICK-OFF e delle cartelle della share Collaudo, anche "
                  "senza OP nel portale. Filtri, mappa delle settimane e riquadri sono spiegati in «Analisi quote dai report CMM». I "
                  "numeri dei report si aggiornano ogni ora con il giro dei report CMM; OP, anomalie e FAI sono sempre attuali."),
            ("p", "Stato: «Attivo» con report o OP aperti negli ultimi 12 mesi, «Fermo» senza attività recente, «Solo archivio» "
                  "se c'è solo la cartella Collaudo; si può fissare a mano (anche «Obsoleto») nell'anagrafica."),
            ("p", "«Altro» › «Aggiorna il catalogo» (con il permesso «Anagrafica P/N») crea subito gli articoli nuovi e ricalcola i "
                  "numeri, senza aspettare il giro."),
            ("p", "Anagrafica: nella scheda del P/N il pulsante «Anagrafica» apre il pannello con descrizione, cliente, "
                  "disegno, revisione, materiale, famiglia, stato e note. Descrizione, cliente e revisione vuoti si completano "
                  "da soli dal KICK-OFF e il cliente anche dal Registro FAI; quello scritto a mano non viene mai sovrascritto. "
                  "Ogni modifica finisce nel registro delle azioni."),
            ("p", "La scheda del P/N ha un indirizzo fisso, /produzione/pn/<P/N>/, che si può salvare o mandare. In alto la "
                  "striscia del percorso (KICK-OFF del P/N, Programmi CAM e CMM, FAI del P/N, OP del P/N) con lo stato di ogni "
                  "passo: ✓ fatto, numero arancione da fare, giallo in attesa, rosso da sistemare; il titolo apre il passo. "
                  "Sotto, le sezioni:"),
            ("def", [
                ("Panoramica", "«Da sistemare sul P/N»: anomalie aperte e OP senza documenti di produzione, ognuna col suo "
                 "pulsante; «Pezzi misurati per mese» (report CMM validi degli ultimi 6 mesi, in rosso quelli con quote "
                 "fuori); «Quote CMM da guardare, per programma»: una matrice con una riga per quota e una colonna per "
                 "ogni programma CMM in uso (report negli ultimi 90 giorni dall'ultimo del P/N); in testa alla colonna "
                 "l'ultimo report, le quote fuori e quante da guardare. Ogni casella dice lo stato della quota in quel "
                 "programma: «fuori 9/9» (fuori nell'ultimo report, in 9 report su 9 della finestra) con il Cpk, «deriva» "
                 "(verso il limite), «Cpk 0,80» (sotto 1,33) o «—» (a posto o non misurata lì). Così si vede se la stessa "
                 "quota va male in più programmi. Quote dalla più grave; se ne vedono 12, «Mostra tutte» apre le altre. "
                 "Clic sulla casella = andamento, sul programma = sua analisi. Sotto, gli OP."),
                ("OP", "gli OP del portale con CAR, stato, documenti e anomalie aperte, poi quelli letti nei report CMM (i 100 più recenti); «Manca» e il numero delle anomalie portano "
                 "alla scheda dell'OP."),
                ("Report CMM", "i programmi CMM letti (con «Analisi quote») e gli ultimi 60 report, da spuntare per il "
                 "confronto; arrivando dalla mappa della pagina «P/N» solo i report di quella settimana («tutti» li rimostra)."),
                ("Qualità CMM", "a sinistra i programmi e le loro quote, dalla peggiore (icona rossa = fuori nell'ultimo "
                 "report, gialla = al limite, non capace o in deriva, verde = capace, grigia = pochi pezzi per il Cpk) con il Cpk "
                 "accanto. Al centro la quota scelta: carta di controllo dei singoli valori sui pezzi della finestra "
                 "(fascia di tolleranza, LS e LI, media x̄, punti rossi = fuori, cerchiato l'ultimo pezzo), «Distribuzione», "
                 "Cpk, Cp, Media, σ, Fuori e Deriva, e una «Lettura» scritta dai numeri (dove lavora la media, la deriva, il "
                 "Cpk). «Tabella Cpk» elenca tutte le quote dal Cpk più basso; «Apri in Analisi quote» porta allo strumento completo."),
                ("Programmi", "i programmi CAM e CMM del KICK-OFF."),
                ("FAI", "la situazione per cliente (con la data «entro» cui ripeterlo), tutti i FAI del P/N con il loro OP e "
                 "il report CMM del primo articolo; «+ Nuovo FAI» apre la scheda FAI col P/N già scritto."),
            ]),
            ("p", "Il P/N nell'elenco degli OP e nella scheda dell'OP porta alla scheda del P/N."),
        ],
    },
    {
        "id": "percorso",
        "titolo": "Il percorso dell'OP",
        "blocchi": [
            ("p", "La scheda dell'OP è un percorso in cinque passi, nell'ordine in cui si lavora. Ogni passo dice "
                  "se è «Fatto», «Da fare», «In attesa» (tocca ad altri) o «Da gestire», e ha un solo pulsante che "
                  "porta all'azione già compilata."),
            ("def", [
                ("1 · KICK-OFF del P/N", "fatto se c'è un KICK-OFF dello stesso P/N; altrimenti «Nuovo KICK-OFF» con il P/N già scritto."),
                ("2 · Programmi CAM e CMM", "fatto quando tutte le righe CAM/CMM del KICK-OFF sono «Fatto»; in attesa se qualcuna è «Da fare»."),
                ("3 · Documenti di produzione", "fatto con almeno un documento registrato; «Aggiungi documento» apre il modulo."),
                ("4 · FAI del P/N", "conta il FAI più recente del P/N, anche se fatto su un altro OP: fatto se è a esito "
                 "positivo; in attesa se è eseguito e aspetta l'esito; «Da gestire» se l'articolo è da ripetere o, dopo un "
                 "FAI positivo, da verificare; senza FAI, «Nuovo FAI» con OP e P/N compilati. I FAI annullati non contano."),
                ("5 · Anomalie", "da gestire finché ci sono anomalie aperte sull'OP."),
            ]),
            ("p", "I passi stanno nella striscia in alto della scheda: ✓ fatto, numero arancione da fare, giallo in attesa, "
                  "rosso da gestire; il titolo apre l'azione. FAI, programmi e KICK-OFF compaiono solo a chi ha i permessi "
                  "del KICK-OFF."),
            ("p", "Nell'elenco, «Da sistemare» filtra gli OP con anomalie aperte, senza documenti o il cui P/N è senza FAI; nelle colonne "
                  "«Manca» porta alla sezione Documenti della scheda o alla sezione FAI del P/N."),
        ],
    },
    {
        "id": "scheda",
        "titolo": "La scheda dell'OP",
        "blocchi": [
            ("passi", [
                "In alto: capocommessa, CAR e stato; i numeri dell'OP (P/N, pezzi misurati, pezzi arrivati all'ultima fase "
                "senza quote fuori, pezzi con quote fuori, anomalie aperte, report CMM) e la striscia del percorso.",
                "Sezione «Pezzi»: la tabella «Pezzi e fasi» ha una riga per S/N e una colonna per fase di controllo (il "
                "programma CMM senza revisione, nell'ordine in cui compare la prima volta). Ogni cella è l'ultimo report "
                "di quel pezzo in quella fase: «OK», «al limite» (una quota oltre l'80% della tolleranza), «N fuori», «—» "
                "non misurato; ↻ vuol dire rimisurato. Un clic apre il report. Accanto al S/N le anomalie aperte. I report "
                "esclusi dall'analisi non contano. A destra «Cosa è successo» (report e documenti dal più recente) e gli "
                "altri OP dello stesso P/N.",
                "Sezione «Report CMM»: tutti i report dell'OP, da spuntare per il confronto.",
                "Sezione «Quote e segnalazioni»: tutte le quote dei report dell'OP, pezzo per pezzo (di ogni pezzo e fase l'ultimo report valido), prima i gruppi con quote fuori. Sopra ogni gruppo di quote c'è la descrizione scritta nel report (es. «QUOTE PIANO DISTRIBUZIONE E SPINE»); se il report ne ha più d'una di fila si leggono tutte, separate da «›». «Cerca quota o descrizione» filtra per nome della quota o per descrizione. Colonna «ID» = simbolo della caratteristica (il nome compare passando sopra); «Segnalazione» dice l'anomalia che la segnala già («~» = collegata dal nome della caratteristica) oppure «Da segnalare». Filtri «Tutte», «Fuori», «Da segnalare», «Segnalate»; un clic sulla riga apre a lato l'analisi della quota; spunta le quote e nella barra in basso premi «Segnala anomalia» per aprire la segnalazione con quelle righe già scelte.",
                "Nel report CMM le stesse cose riga per riga: colonna «ID», «Anomalia N» o «Da segnalare» accanto alla quota, "
                "filtri «Da segnalare» e «Segnalate», spunte e «Segnala anomalia» nella barra in basso.",
                "Sezione «Documenti»: premi «Aggiungi documento» (anche da «Altro» in alto), scegli il tipo e indica titolo o numero, revisione, "
                "data e cartella o file di rete (\\\\server\\cartella). «Modifica» e «Elimina» su ogni riga.",
                "Sezione «FAI»: gli ultimi dieci FAI del P/N con l'OP su cui sono stati fatti; «+ Nuovo FAI del P/N» apre "
                "la scheda FAI con OP e P/N già compilati. Nella scheda FAI, «+ Nuovo OP» accanto al campo OP apre lo "
                "stesso pannello col P/N del FAI e mette l'OP creato nel campo.",
                "Sezione «Programmi»: i programmi CAM e CMM del KICK-OFF, che si cambiano dal KICK-OFF.",
                "Sezione «SMO» della scheda P/N (col numero delle SMO aperte): le schede modifica lavorazione (MOD.003) "
                "dell'articolo, dalla più recente, con «+ Nuova SMO» e «Elenco SMO». Compare a chi ha «SMO - Consultare».",
            ]),
            ("p", "Aggiungere, cambiare ed eliminare i documenti richiede il permesso «Controllo dimensionale - Documenti» "
                  "(di default solo admin, si assegna in Admin › ACL). Ogni modifica finisce nel registro delle azioni."),
        ],
    },
    {
        "id": "quote",
        "titolo": "Analisi quote dai report CMM",
        "blocchi": [
            ("p", "Il portale legge da solo i report CMM in PDF della cartella Collaudo (una cartella per P/N, dentro una "
                  "per OP) e ne tiene le misure: ogni ora i PDF nuovi o cambiati, senza toccare i file. Nella scheda del "
                  "P/N la Panoramica mostra «Quote CMM da guardare, per programma» (sui pezzi della finestra di "
                  "ogni programma in uso: fuori nell'ultimo report, in deriva o sotto obiettivo, divise per programma) e gli ultimi report; nella scheda dell'OP "
                  "ci sono i report di quell'OP."),
            ("p", "Si leggono sia i report di oggi sia quelli del formato vecchio (CALYPSO stampato con novaPDF, colonne "
                  "«Aktual», «pos Tol», «neg Tol», «<--|-->», fino al 2024, anche con la testata in italiano «Nome piano», "
                  "«No. di disegno»). I report vecchi già in elenco senza quote si rileggono da soli nei giri successivi: "
                  "finché non tocca a loro, la pagina del report dice «Report non ancora riletto con il lettore aggiornato». "
                  "Gli avvisi partono solo per i report degli ultimi 30 giorni, mai per quelli vecchi."),
            ("p", "«Analisi quote» (dalla scheda del P/N). In alto i filtri, che valgono per tutto quello che c'è sotto: "
                  "Programma (il «Part Program Name» senza revisione), Periodo (Tutto, 12 mesi, 90 giorni, 30 giorni, "
                  "«Dal… al…»), OP (uno o più, «Solo l'ultimo») ed «Evidenzia S/N», che segna un pezzo in tutte le viste. "
                  "Sotto, i numeri del programma: report, quote, misure fuori, quote andate fuori, quote sotto "
                  "obiettivo (un clic filtra l'elenco), ultimo report. Il periodo parte da «Ultimi N pezzi» (la finestra delle "
                  "Impostazioni, la stessa delle altre pagine); «Tutto» mostra al massimo gli ultimi 800 "
                  "report."),
            ("p", "Più programmi insieme: da «Programmi» si scelgono quelli da vedere. Le quote "
                  "stanno in un solo elenco, ognuna col suo programma e il suo Cpk; «Ultimi N pezzi» e «Ultima per S/N» valgono "
                  "per ogni programma. «Unisci le quote uguali» mette in un solo grafico le quote con stesso nome, nominale e "
                  "tolleranze, con un colore e un Cpk per programma. Il Cpk complessivo c'è solo se i programmi sono «Allineati»: "
                  "scarto fino al 10% della tolleranza, misurato sui pezzi in comune (almeno 5) o, se mancano, fra le medie. "
                  "Altrimenti si legge lo scarto e in elenco vale il programma peggiore. È solo una vista: avvisi, catalogo e Cpk "
                  "salvati non cambiano. L'indirizzo la conserva. Senza un programma scelto il P/N si apre con tutti i suoi programmi (oltre 8, con gli 8 "
                  "dal report più recente: gli altri si aggiungono da «Programmi»)."),
            ("p", "A sinistra l'elenco delle quote, raggruppate per titolo del report, con una mini linea degli ultimi 30 "
                  "valori e quante volte sono andate fuori (o il Cpk). Filtri: Tutte, Andate fuori, Sotto obiettivo, Vicine al "
                  "limite (ultima misura dentro ma oltre l'80% della tolleranza), Da verificare; «Cerca» per nome o "
                  "descrizione del report (anche più parole, in qualsiasi ordine); «Ordina» come nel report, per volte fuori, Cpk peggiore, vicinanza al limite o nome. La "
                  "casella accanto a una quota la mette nel Confronto (fino a 6). «senza toll.» = valore che il report "
                  "stampa senza tolleranze (es. le coordinate Y e Z di una posizione): se ne segue l'andamento, ma non va "
                  "mai fuori e non ha Cpk. Se il programma ha ricalcolato una quota vale il valore stampato. Non si registrano le righe con due valori visibili uno sopra "
                  "l'altro, perché il dato non è certo: per quelle vale il PDF."),
            ("def", [
                ("Quota", "sopra il grafico misure, fuori, media con lo scarto dal nominale e ultima misura; nella «Pagina della quota» anche il resto (deviazione standard σ, Cpk e Ppk con "
                 "Capace ≥ 1,33 / Al limite 1–1,33 / Non capace < 1, min÷max, ultima misura) e grafico con zona di "
                 "tolleranza, limiti, nominale e media; opzioni «% tolleranza», «±3σ», «Colori per OP» (i 3 OP più "
                 "recenti). Passando sul grafico si leggono S/N, OP, data e valore; clic evidenzia il S/N, doppio clic apre "
                 "il report, trascinare ingrandisce («Reimposta zoom»). «Distribuzione» mostra, al posto dell'andamento, quante misure cadono su ogni valore; di nuovo = andamento. Sotto la "
                 "tabella delle misure."),
                ("Mappa", "tutte le quote (con i filtri dell'elenco) per tutti i report: ogni casella è una misura, dal "
                 "grigio (centro della tolleranza) al blu (sotto) o al rosso (sopra) man mano che si avvicina al limite; "
                 "rosso pieno = fuori tolleranza. Clic su una casella: quella quota con quel S/N evidenziato."),
                ("Confronto", "le quote scelte sullo stesso grafico in % della loro tolleranza (0 = centro, ±100% = "
                 "limite), per vedere se si muovono insieme. «Le 4 più critiche» le sceglie da sé."),
                ("Pezzo", "tutte le quote di un S/N come barre in % della tolleranza, rosse se fuori; «Confronta con» "
                 "aggiunge un secondo S/N (rombo). Clic su una riga: l'andamento di quella quota."),
                ("Pezzo in 3D", "si apre col pulsante «Pezzo in 3D» in alto a destra, in una colonna accanto al grafico; di nuovo, o «×», lo chiude. È il pezzo del P/N, non di un programma solo. I programmi CALYPSO fatti sullo "
                 "stesso modello stanno insieme, con le quote di tutti; se il P/N ha più modelli si scelgono dalla tendina e si parte da "
                 "quello dell'ultimo report, scritto sopra il pezzo con S/N, data e quote fuori. «Ultimo pezzo» colora con le misure "
                 "dell'ultimo report, «Storico (Cpk)» con la capacità. Clic su un segno = il grafico di quella quota, e viceversa. "
                 "«◀ 1 di 3 fuori ▶» passa da una quota fuori all'altra e la inquadra. La rotella fa scorrere la pagina finché non fai clic sul pezzo (oppure Ctrl + rotella). "
                 "«Espandi» lo apre grande con tutti i comandi, «Riduci» torna alla colonna, «Chiudi» al solo grafico. I modelli "
                 "ancora da preparare sono elencati: arrivano da soli."),
                ("Comandi del 3D", "la barra a icone a sinistra nel riquadro; il nome compare passandoci sopra. Vista: tutto il pezzo, vista precedente, "
                 "trasparente, schermo intero. Quote (solo in grande): cerca, colori, elenco dei segni. Strumenti (solo in grande): taglio, misura, link, immagine. "
                 "«?» = tutti i comandi e i tasti. Trascina = ruota attorno al punto toccato; tasto destro o Maiusc + trascina = sposta; doppio clic = avvicina. "
                 "Cubo in alto a destra: clic su una faccia, uno spigolo o un angolo = quella vista. Passa su un segno, un foro o una faccia: quota, valore, limiti e Cpk. "
                 "Clic sul foro o sulla faccia = la sua quota; se sono più d'una si sceglie dal menu. Tasto destro (sul tablet: tieni premuto) = apri la quota, inquadra, "
                 "taglia qui, misura da qui, segnala anomalia (con il permesso). Tasti, dopo un clic sul pezzo: frecce, + e −, F tutto il pezzo, 1 davanti, 2 sopra, 3 lato, "
                 "0 isometrica, Backspace vista precedente, N e Maiusc+N quota fuori successiva e precedente."),
                ("3D in grande", "un segno su ogni quota CMM che ha una "
                 "caratteristica con lo stesso nome nel programma e una posizione verificata sul modello: il foro, la "
                 "faccia, l'asse di un cilindro o il piano di mezzo (due facce parallele alla stessa distanza) della geometria "
                 "CAD devono esistere davvero lì. Le altre sono elencate sotto («Non sul modello»). Vale il filtro della "
                 "pagina (es. «Andate fuori»). Colori come nella Mappa; clic su uno stato della legenda = nascondi/mostra quei "
                 "segni. Segni vicini a video = uno solo con «+N»: clic per avvicinarsi. «Ballon o quota…» = cerca, Invio = "
                 "il successivo. Clic su un segno = le quote di quell'elemento e «Apri»; dalla scheda di una quota «Vedi sul "
                 "3D» apre il suo elemento. "
                 "La rotella ingrandisce verso il puntatore, sul tablet un dito ruota e due dita spostano e ingrandiscono. "
                 "Gli spigoli del pezzo sono disegnati; sul cubo gli assi X, Y, Z del programma. «Trasparente» = si vedono i segni "
                 "dietro e dentro. Nella scheda di un segno: ultimo valore di ogni quota con i limiti (rosso se fuori) e "
                 "mini-andamento. In «Non sul modello» c'è il motivo di ogni quota (es. «Sul modello il foro è Ø 4,20 mm, "
                 "nel programma Ø 3,20 mm»; «Scritta nell'allineamento «X»…» = non è certo dove sta rispetto al pezzo). "
                 "Se il programma CALYPSO è stato fatto senza CAD si vede lo «Schema degli elementi»: non è il pezzo, ma "
                 "fori (anelli), facce (quadratini) e punti nelle posizioni nominali del programma. Il 3D usa tutta la larghezza della pagina; «Schermo intero» lo porta su tutto "
                 "lo schermo (Esc per uscire). Cercando un ballon o con «Vedi sul 3D» la vista si mette davanti al foro "
                 "o alla faccia, un po' di sbieco per riconoscere il pezzo. I modelli grandi (model.fct oltre 12 MB) "
                 "si preparano in background: compare «Modello grande, preparato in background: in coda / in calcolo da N s». "
                 "Sotto il titolo: quando è stato preparato e in quanti secondi; chi gestisce le quote CMM ha «Ricalcola» "
                 "(dopo una modifica al programma CALYPSO). In P/N, «Altro» › «Modelli 3D in background»: stato degli "
                 "ultimi lavori ed eventuali errori, e «Prepara i programmi recenti». Gli altri programmi si preparano da soli di notte (20-24 e 5-6), dal report più recente: "
                 "lì si legge quanti ne restano. «Colori» = stato della "
                 "quota (Cpk) oppure un pezzo (S/N): verde dentro, arancio oltre l'80% della tolleranza, rosso fuori, grigio "
                 "non misurata, e nella scheda il valore di quel pezzo; «Taglio» X/Y/Z con il cursore taglia il pezzo con un "
                 "piano (si vedono fori e facce interne; «Inverti» tiene l'altra metà, i segni tagliati via spariscono); "
                 "«Immagine» scarica un PNG della vista con i ballon, P/N, programma, colori e data. A destra «Sul modello»: "
                 "i segni dal più grave, passandoci sopra si accende il segno, clic = ci si va. «Colori: tendenza fra i pezzi» "
                 "usa la deriva degli ultimi 20 valori (come il grafico della quota): rosso al limite entro 10 pezzi, arancio "
                 "in deriva verso un limite, verde stabile, grigio meno di 10 misure; la scheda dice verso quale limite e tra "
                 "quanti pezzi. ◀ ▶ passano al pezzo precedente/successivo, «Scorri» va da un pezzo al successivo fino al più "
                 "recente (o «Ferma»). «Misura»: clic su due punti del modello o su due ballon, distanza in mm con ΔX ΔY ΔZ "
                 "(fra due ballon è la distanza fra i centri degli elementi; sulla superficie è indicativa); Esc ricomincia. "
                 "«Link» copia un indirizzo che riapre la stessa vista (inquadratura, taglio, colori, pezzo, elemento "
                 "scelto). Una quota misurata su una boccola o un filetto (diametro diverso dal foro del modello, stesso "
                 "asse) ora è sul modello, e la scheda dice i due diametri. «Colori: differenza fra due pezzi»: scegli A e "
                 "B, rosso se la quota è cambiata più di metà tolleranza, arancio più di un quarto, verde simile, grigio "
                 "non misurata in uno dei due; la scheda mostra A → B e la differenza in % della tolleranza. «Colori: un OP "
                 "contro gli altri»: la media dei pezzi dell'OP scelto contro la media degli altri (almeno 3 pezzi per "
                 "parte), rosso oltre un quarto di tolleranza, arancio oltre un decimo. Nella scheda dell'elemento «Segnala "
                 "anomalia · S/N» apre la segnalazione sull'OP di quel pezzo con le quote dell'elemento già spuntate (solo "
                 "quelle fuori, se ce ne sono) e mette negli appunti il link alla vista, da incollare nella descrizione; se "
                 "l'OP non è nell'elenco degli ordini porta al report. Intersezioni, simmetrie, perpendicolari e proiezioni "
                 "costruite nel programma sono sul modello quando si calcolano in modo esatto dagli elementi verificati."),
                ("Disegno (anteprima)", "il disegno ballonato del P/N (cartella dei disegni, sottocartella con BALLON nel "
                 "nome) con un cerchio su ogni numero delle quote CMM dei programmi in uso, colorato dallo stato della quota "
                 "nel programma scelto in alto (verde capace, arancio al limite, rosso non capace o fuori, blu pochi dati, "
                 "grigio quota di un altro programma). Clic su un ballon: le quote con quel numero e «Apri» la quota. "
                 "Rotella = zoom, trascina = sposta, menu dei fogli se sono più di uno."),
            ]),
            ("p", "Disegno, come nasce (anteprima): i ballon li mette il portale da solo, nessuno deve posizionarli. Sui "
                  "PDF con testo valgono i numeri scritti dentro un cerchio, una volta sola. Sulle scansioni l'AI interna, in "
                  "background alla prima apertura, trova i cerchi e legge ogni numero due volte (ritaglio largo e stretto, "
                  "centrati e con il bianco attorno): il ballon va sul disegno solo se le due letture danno lo stesso numero "
                  "CMM e quel numero compare in un punto solo del disegno. Poi un secondo lettore, addestrato sui ballon "
                  "Novicrom, cerca i numeri CMM che mancano: il ballon si aggiunge solo se l'AI, rileggendo lì, dà lo stesso numero "
                  "e vicino c'è già un ballon col numero prossimo (fino a 2 prima o dopo). Su due scansioni vere con 357 ballon "
                  "confermati: 194 messi, nessuno sbagliato. Gli altri numeri sono in «Non sul disegno», sotto il disegno: clic sul "
                  "numero = la sua quota sul 3D. Il disegno si vede subito, con quello che il portale ricava da solo."),
            ("p", "Correzione (facoltativa, chi ha il permesso «Gestire le quote CMM»): clic su un ballon sbagliato › «Sposta» "
                  "(clic sul punto giusto, l'AI rilegge il numero lì) o «Togli dal disegno». La correzione vince: una rilettura "
                  "dell'AI non rimette un ballon tolto a mano. «Rileggi i ballon con l'AI» rifà la lettura della scansione; un "
                  "ballonato nuovo nella cartella la rifà da sé. In caso di dubbio fa fede il disegno originale."),
            ("p", "Tolleranza usata: per le quote con nominale 0 e solo limite superiore (planarità, rotondità, "
                  "posizione, concentricità…) conta da 0 al limite, e il Cpk è (limite − media) / 3σ; per le altre conta "
                  "dal centro della zona di tolleranza. Una quota è il nome scritto nel report col suo nominale: se il "
                  "programma riusa lo stesso nome con un altro nominale sono due quote."),
            ("def", [
                ("Misure: Ultima per S/N / Tutte", "un S/N rimisurato (es. dopo una rilavorazione) conta una volta sola, con "
                 "l'ultima misura; «Tutte» le mostra tutte. Il riquadro «Rimisurati» dice quanti S/N sono stati misurati più volte."),
                ("Report", "spunta a mano i report da usare (o «Ultimi 10», «Ultimi 30», «Solo l'ultimo OP»); vale per tutte le viste."),
                ("Esclusi", "i report esclusi non contano; «Esclusi nascosti/mostrati» li fa rivedere (nel grafico il riquadro lo dice)."),
                ("In deriva", "retta sugli ultimi 20 pezzi: se si sposta di almeno il 20% della tolleranza, è oltre metà "
                 "tolleranza verso un limite e al ritmo attuale ci arriva entro 50 pezzi, la quota è «in deriva». Avviso giallo con "
                 "la stima dei pezzi, linea tratteggiata arancione sul grafico, filtro e riquadro «In deriva»."),
                ("Segnali", "regole di controllo statistico: punto oltre 3σ (cerchio), 9 punti di fila dallo stesso lato della media, 6 "
                 "di fila in salita o discesa (fascia gialla sotto l'asse). Sotto il grafico la tabella «Segnale / Dove / Cosa vuol dire»; "
                 "filtro «Con segnali», interruttore «Segnali»."),
                ("Eventi", "linee verticali sul grafico: il cambio di revisione del programma (dal report, tratteggiata grigia) e le note "
                 "scritte a mano (verde). «Note sulla quota»: scegli il S/N da cui vale, scrivi la nota (es. «cambiato inserto T12»), "
                 "«vale per tutte le quote» la mette su tutto il programma; la × la toglie (chi l'ha scritta). Le SMO eseguite sul P/N "
                 "compaiono come linea arancione dal primo report misurato dal giorno dell'esecuzione; la nota apre la SMO. "
                 "«Apri una SMO su questa quota» (a chi può redigere SMO) crea la SMO collegata alla quota."),
                ("Anomalie", "una bandierina rossa sui pezzi che hanno una segnalazione in Gestione anomalie (stesso OP e S/N), "
                 "sbiadita se chiusa: passando sopra si leggono numero, stato e descrizione, clic apre Gestione anomalie su quell'OP."),
                ("Unisci un'altra quota a questa", "se la stessa caratteristica ha un altro nome (rinominata fra revisioni o misurata "
                 "in un altro programma del P/N) si unisce qui; ★ segna le quote con stesso nominale e tolleranze. «Unite qui» "
                 "elenca le unite, la × le separa. Serve il permesso «Gestire le quote CMM»."),
                ("PDF di capacità", "tabella Cp/Cpk e un grafico per quota con i filtri attivi: le quote spuntate per il Confronto, "
                 "altrimenti la quota aperta nella vista Quota, altrimenti quelle dell'elenco."),
            ]),
            ("p", "Menu «Esporta»: «PDF di capacità» ed «Esporta CSV», che scarica le misure con i filtri attivi (la quota scelta nella vista Quota, altrimenti le "
                  "quote dell'elenco). L'indirizzo della pagina conserva filtri e vista: si può copiare e mandare. "
                  "«Altro» › «Leggi i report» rilegge subito la cartella del P/N (in background: ricarica dopo qualche minuto)."),
            ("p", "Filtri su una riga: «Programmi», «Periodo», «Evidenzia S/N». In «Altri filtri» ci sono OP, "
                  "Report, Misure ed Esclusi: quelli in uso restano scritti sulla riga e si tolgono con la ×; «Azzera filtri» li "
                  "toglie tutti. «Segnala anomalia» apre la segnalazione sul pezzo evidenziato (altrimenti sull'ultimo report) "
                  "con le quote spuntate per il Confronto, oppure con la quota aperta se su quel pezzo è fuori."),
            ("p", "Pagina «P/N», l'ingresso del modulo: tre riquadri dicono cosa guardare. «P/N da guardare», «Quote da guardare» (le 15 "
                  "più gravi: fuori nell'ultimo report, in deriva o sotto obiettivo) e «Anomalie da aprire» (report degli ultimi 30 giorni "
                  "con quote fuori e senza segnalazione)."),
            ("p", "La tabella dei P/N si apre su «Da guardare»: P/N attivi con quote fuori, in deriva o sotto obiettivo nei programmi in "
                  "uso, anomalie aperte, FAI da ripetere o verificare. Gli altri filtri: «Attivi» (report negli ultimi 90 giorni, si cambia in "
                  "Impostazioni), «Fermi», «Con OP del portale», «Con OP senza FAI», «Senza report né OP», «Tutti»; più «Cliente» e «Ordina». "
                  "«Cerca» trova P/N, descrizione, cliente o un suo OP, anche fra quelli letti nei report. Una colonna per settimana (ultime "
                  "12): i report con quote fuori su quelli misurati, verde senza fuori, giallo fino al 12%, rosa fino al 25%, rosso oltre; "
                  "clic su una casella = i report di quella settimana, clic sul P/N = le sue quote e il 3D. «In calcolo»: il giro orario "
                  "dei report non è ancora arrivato a quel P/N."),
            ("p", "Menu «Altro» della pagina P/N: «Stessa caratteristica su P/N diversi», «Modelli 3D in background» e «Aggiorna il "
                  "catalogo». I vecchi link a «Quote CMM» portano qui."),
            ("p", "Elenchi limitati: quando una pagina mostra solo una parte (le più recenti, le più gravi, i P/N attivi, i "
                  "programmi in uso) sotto l'elenco c'è scritto quante sono in tutto e dove vedere le altre."),
            ("p", "«In aggiornamento»: dopo un report nuovo o escluso, quote unite, limiti rifatti o impostazioni cambiate le "
                  "pagine mostrano subito i numeri dell'ultima analisi con la riga «In aggiornamento» e il ricalcolo del P/N parte "
                  "da solo in background: ricarica dopo qualche secondo."),
            ("p", "Escludere un report (prova, rilavorazione, doppione): nella pagina del report «Altro» › «Escludi dall'analisi», con motivo "
                  "e nota. Resta scritto chi e quando; «Riammetti» lo rimette. Il PDF non si tocca. Serve il permesso «Gestire le "
                  "quote CMM» (di default solo admin)."),
            ("p", "Avvisi: in Impostazioni › «Avvisi delle quote CMM» si sceglie chi li riceve (campanella del portale) e se "
                  "avvisare per i report nuovi con quote fuori e per le quote che vanno in deriva (al massimo un avviso al mese per "
                  "quota). Il FAI mostra il «Report CMM del primo articolo» del suo OP con il Cpk sui pezzi dopo."),
            ("p", "Il report (clic su un S/N) è un protocollo come quello della CMM. In alto il timbro «Esito»: NOK con "
                  "quote fuori, DA VERIFICARE se il calcolo e l'eccedenza stampata non coincidono, OK, ESCLUSO se tolto "
                  "dall'analisi; accanto P/N, S/N, OP, programma, data e quote (fuori, al limite, totale)."),
            ("p", "«Unisci altri programmi» compare se lo stesso S/N è stato misurato anche con altri programmi: li scegli e il "
                  "protocollo diventa uno solo, con la colonna «Programma» (si ordina e si filtra), conteggi ed esito complessivi. "
                  "Di ogni programma aggiunto si prende l'ultimo report valido; un report di un altro OP è segnalato e non proposto. Una quota "
                  "misurata in più programmi resta una riga per ciascuno, mai una media. La × toglie un programma, «‹ S/N» e "
                  "«S/N ›» tengono l'unione. Le segnalazioni restano per report: un pulsante per ogni programma."),
            ("p", "Sotto, il «Protocollo» in tre parti. A sinistra «Quote» per gruppo del report, con l'icona di ognuna (✓ "
                  "dentro, ! al limite oltre l'80% della tolleranza, ✕ fuori, ? da verificare): un clic porta alla quota; «Cerca "
                  "quota» nella barra filtra per nome o descrizione (Esc la svuota). Al "
                  "centro la tabella nell'ordine del report: Nominale, Toll. sup, Toll. inf, Misurato, Deviazione (misurato − "
                  "nominale), «Grafico», «Fuori di» (di quanto supera il limite) e «Usata» (quanto della metà tolleranza è "
                  "consumato: 100% = al limite). Il grafico mostra la zona di tolleranza fra i due limiti, la fascia fino "
                  "all'80%, il nominale tratteggiato e la barra dal centro della tolleranza alla misura: verde dentro, gialla "
                  "al limite, rossa fuori; per forma e posizione parte da zero. Accanto alla quota «deriva» se va verso un limite."),
            ("p", "Ogni colonna della tabella (tranne «Grafico») si ordina e si filtra. Clic sul nome della colonna o su ↕: "
                  "crescente, decrescente, poi di nuovo l'ordine del report; Maiusc+clic aggiunge una seconda colonna. L'imbuto "
                  "apre il filtro: testo per «Quota», tipo per «ID», «Da» e «A» (estremi compresi, anche uno solo, anche "
                  "negativi) per i numeri. Le deviazioni si confrontano con il segno; per la gravità ordina per «Usata». Le celle vuote "
                  "stanno sempre in fondo. Con un ordinamento i gruppi spariscono e il nome del gruppo passa sotto la "
                  "quota. Nella barra compare «N di M quote» con «Togli filtri e ordine». L'ordinamento resta per i prossimi "
                  "report, i filtri no."),
            ("p", "A destra il dettaglio della quota scelta (all'apertura la prima fuori): valori, «Pezzo prima», l'andamento "
                  "sugli ultimi 30 pezzi dello stesso programma con questo pezzo cerchiato, Cpk, Deriva e Fuori, «Analisi "
                  "quote» e «Segnala anomalia». Si sceglie con un clic sulla riga o con le frecce ↑ ↓. I filtri «Tutte», "
                  "«Fuori», «Al limite» e «Cambiate dal pezzo prima» (oltre il 20% della tolleranza) restringono le righe; "
                  "«‹ S/N» e «S/N ›» passano al pezzo prima o dopo con lo stesso filtro; «Compatta» stringe le righe e il "
                  "browser lo ricorda. In alto «Confronta», «PDF originale» e «Segnala anomalia», che apre Gestione "
                  "anomalie sull'OP con il pannello «📄 Dal report CMM (PDF)» già pronto."),
            ("p", "Nelle pagine di dettaglio (report, pezzo, P/N, OP, confronto, Analisi quote) non ci sono le schede del "
                  "modulo. Accanto al titolo la barra «P/N · OP · Pezzo · Report · Analisi quote» passa da una pagina all'altra "
                  "dello stesso pezzo. A destra i comandi, sempre nello stesso ordine: quelli più usati, «Esporta», «Altro» (con "
                  "«Catalogo P/N» e «? Guida») e «Segnala anomalia». La pagina del P/N ha invece le schede: a sinistra le viste delle quote, a "
                  "destra «Report», «OP» e «Dati del P/N»."),
            ("p", "Spunta una o più quote: in basso compare la barra «N quote scelte» con «Analisi quote» (una quota = la sua "
                  "vista, più d'una = il Confronto, al massimo sei), «Segnala anomalia» con quelle quote già scelte e «Togli»."),
        ],
    },
    {
        "id": "statistica",
        "titolo": "Statistica di processo (Cpk, Ppk, rischio, segnali)",
        "blocchi": [
            ("p", "Ogni quota ha la sua pagina con indirizzo stabile («Pagina della quota», anche da «Quote da guardare» in Quote "
                  "CMM, dal dettaglio di un report e da Analisi quote). In alto «processo»: stabile, media spostata (dal pezzo "
                  "indicato), in deriva, segnali sulla carta, pochi pezzi. In mezzo la stessa analisi di Analisi quote, ma su "
                  "questa sola quota: periodo, OP, report, misure, zoom, note sul grafico, «Unisci un'altra quota», tabella "
                  "delle misure, PDF di capacità ed Esporta CSV; i filtri scelti restano nell'indirizzo. Sotto: quando il "
                  "processo è cambiato, le quote che si muovono insieme, il confronto fra OP e la lettura. «Tutte le quote "
                  "del programma» apre Analisi quote con mappa, confronto e pezzo."),
            ("def", [
                ("Limiti di controllo (LCS, LCI)", "fissi dalla «base»: i primi 25 pezzi con la tolleranza di oggi (tolti quelli "
                 "oltre 3σ). La base si salva e resta finché la tolleranza non cambia: uno spostamento recente non allarga i "
                 "limiti e quindi si vede. Nel grafico la base è la fascia chiara; «LCS provv.» finché non ci sono 25 pezzi. "
                 "Nella pagina della quota, con il permesso «Gestire le quote CMM»: clic su un punto e «Limiti da …» rifà la "
                 "base dai 25 pezzi da lì in poi (dopo una correzione voluta del processo); «Torna alla base automatica» la "
                 "annulla. Resta scritto chi e quando."),
                ("Tolleranza cambiata", "se il programma cambia la tolleranza di una quota, Cpk, Ppk, segnali e limiti contano "
                 "solo i pezzi misurati con la tolleranza di oggi; il grafico mostra anche quelli prima, con la riga «tolleranza "
                 "cambiata»."),
                ("Gli OP sono diversi?", "confronto sugli ultimi pezzi caricati (fino al doppio della finestra), con una barra per "
                 "OP: dal minimo al massimo dentro la tolleranza, il segno è la media."),
            ]),
            ("p", "Le stesse formule valgono in tutte le pagine (report, scheda P/N, Analisi quote, pagina «P/N»), sugli "
                  "ultimi pezzi validi di ogni programma: 30, 50 o 100, da Impostazioni (Analisi quote parte dalla stessa finestra, «Ultimi N pezzi», e la cambia solo se scegli un altro periodo)."),
            ("def", [
                ("Cpk e Ppk", "Cpk = capacità della macchina, con la σ di breve periodo (differenze fra pezzi consecutivi, "
                 "«Sigma breve»); Ppk = quello che il processo ha fatto nel tempo, con la σ di tutti i pezzi. Se il Ppk è molto "
                 "più basso del Cpk la macchina è capace ma il processo si sposta (utensile, lotti, temperatura). Classifiche, "
                 "conteggi «non capaci» e «da guardare» usano il peggiore dei due."),
                ("Verdetto", "capace (almeno 1,33), al limite (da 1 a 1,33), non capace (sotto 1): si guarda il peggiore fra Cpk e Ppk. "
                 "L'intervallo di confidenza al 95% è scritto accanto al verdetto in tutte le tabelle (es. «0,65–1,18»): con "
                 "pochi pezzi è largo e il verdetto va letto con prudenza. Sotto 25 pezzi «pochi dati». Finestra predefinita: "
                 "ultimi 50 pezzi."),
                ("Forma e posizione", "planarità, rotondità, posizione, concentricità (nominale 0, solo limite superiore) non "
                 "hanno una distribuzione normale: indice col metodo dei percentili (ISO 22514-2), segnato «percentili»."),
                ("Rischio", "probabilità che il prossimo pezzo esca, dal livello attuale della quota (media mobile EWMA, più la "
                 "deriva) e dalla sua dispersione. Rosso dal 10%, giallo dall'1%."),
                ("Limiti di controllo", "LCS e LCI = centro ± 3σ di breve periodo della base: dove il processo resta se nulla "
                 "cambia; sono diversi dai limiti di tolleranza LS e LI del disegno. In Analisi quote l'interruttore «Limiti di "
                 "controllo» e la riga «Limiti fissi» / «Limiti provvisori» che dice da dove vengono."),
                ("Segnali", "regole di Nelson: oltre 3σ; 9 punti dallo stesso lato; 6 in salita o discesa; 14 a zig-zag; 2 su 3 "
                 "oltre 2σ; 4 su 5 oltre 1σ; 15 vicini alla media; 8 lontani dalla media; e «Spostamento (EWMA)» per gli "
                 "spostamenti piccoli. Ognuno dice cosa vuol dire."),
                ("Il processo è cambiato", "il punto dove la media è cambiata di almeno 1σ (linea arancione tratteggiata sulla "
                 "carta), con la media prima e dopo e il pezzo da cui parte."),
                ("Deriva", "retta sugli ultimi 20 pezzi; ora con la forchetta al 95% dei pezzi al limite (es. «12 – 59 pezzi»)."),
                ("Si muove insieme a", "quote dello stesso programma che salgono e scendono insieme (correlazione almeno 0,7 su "
                 "almeno 15 pezzi in comune): probabilmente una causa sola."),
                ("Gli OP sono diversi?", "test di Kruskal-Wallis fra gli OP con almeno 5 pezzi: «Sì» se p < 0,05, con l'indice di "
                 "ogni OP dal peggiore."),
                ("Quanto sbaglia la misura", "dalle rimisure dello stesso pezzo entro 2 giorni, quando la prima misura non aveva "
                 "quote fuori: quanta tolleranza consuma la sola misura (6σ / tolleranza). Oltre il 30% il problema è il "
                 "metodo di misura, non il pezzo. Servono almeno 5 coppie."),
            ]),
            ("p", "Pagina «P/N»: «Salute» del P/N da 0 a 100 (si parte da 100 e si toglie fino a 40 per il rischio, 10 per ogni quota "
                  "fuori nell'ultimo report fino a 20, 5 per ogni quota non capace fino a 25, 2 per ogni quota al limite fino a 10, "
                  "5 per ogni quota in deriva fino a 15; verde da 80, giallo da 50); la tabella parte dalla salute più bassa. "
                  "«Anomalie da aprire»: report degli ultimi 30 giorni con quote fuori, non esclusi, senza una segnalazione aperta "
                  "per lo stesso S/N, con «Segnala anomalia» già compilata; i report vecchi riletti non compaiono. Lo stesso link "
                  "arriva nell'avviso «Anomalia da aprire». «Stessa caratteristica su P/N diversi»: scrivi «Ø40 H7» o "
                  "«planarità» e confronta Cpk, Ppk e rischio della stessa quota su tutti i P/N."),
        ],
    },
    {
        "id": "pezzo",
        "titolo": "Pagina del pezzo (S/N)",
        "blocchi": [
            ("p", "Tutto quello che è successo a un pezzo. Si apre con un clic sul S/N nel titolo del report, da «Pagina del "
                  "pezzo» in «Altri report dello stesso S/N» e dal S/N nella tabella «Pezzi e fasi» della scheda dell'OP. Lo "
                  "stesso pezzo scritto in modi diversi (SN-7, SN7, sn 7) è riconosciuto come uno solo."),
            ("p", "In alto il timbro «Stato pezzo»: NOK se l'ultimo report di almeno una fase ha quote fuori (una rimisura "
                  "in tolleranza sostituisce la misura fuori, e la riga sotto dice quali fasi sono NOK), altrimenti OK; poi "
                  "P/N, OP, fasi misurate e report, ultimo report, quote fuori almeno una volta, anomalie e se è il primo "
                  "articolo del FAI."),
            ("p", "Il «Multi-protocollo» è una matrice: una riga per quota (per gruppo del report), una colonna per report dal "
                  "più vecchio (al massimo gli ultimi 12; «R» = rimisura della stessa fase) e «Δ ultimo − primo». Ogni "
                  "casella è colorata dalla tolleranza usata: fino al 50%, 50-80%, oltre l'80% (al limite), fuori; «% "
                  "tolleranza usata», «Deviazione» e «Valore misurato» cambiano il numero scritto (il browser ricorda la "
                  "scelta). Clic su una casella: il report a quella quota. Filtri «Fuori almeno una volta» e «Cambiate fra i "
                  "report» (oltre il 20% della tolleranza). A sinistra «Report del pezzo» (tutti, con rimisure ed esclusi), "
                  "«Anomalie» che citano il S/N e «Stesso OP», gli altri pezzi dell'OP con il loro esito."),
            ("p", "«Confronta le fasi» apre il Confronto report sugli ultimi 6 report del pezzo. «Scheda pezzo (PDF)» "
                  "scarica la scheda con l'elenco dei report e le quote degli ultimi 6, da allegare o mandare al cliente."),
        ],
    },
    {
        "id": "confronto",
        "titolo": "Confronto report",
        "blocchi": [
            ("p", "Affianca da 2 a 6 report, quota per quota. Negli elenchi dei report (scheda del P/N, scheda dell'OP, «Altri "
                  "report dello stesso S/N») spunta le righe: compare la barra «N report scelti» con «Confronta». Dal report "
                  "ci sono anche «Confronta» (pezzo prima e dopo) e «Confronta le fasi» (stesso S/N in tutti i programmi)."),
            ("p", "Ogni colonna è un report, con il suo colore; le quote si allineano per nome e nominale e quelle unite in "
                  "Analisi quote stanno sulla stessa riga anche fra programmi diversi. «Δ ultimo − primo» è la differenza fra "
                  "l'ultimo e il primo report che misurano la quota, anche in % della tolleranza; la barra mostra dove cade "
                  "ogni report. Prima le quote fuori, poi quelle che cambiano più del 20% della tolleranza."),
            ("p", "«Confronti pronti»: «Stesso S/N, tutte le fasi», «Primo articolo e ultimi pezzi» (il primo report dell'OP "
                  "con gli ultimi tre dello stesso programma), «Pezzo prima e dopo». «Che cambiano o fuori» nasconde il resto; "
                  "«Esporta CSV» scarica la tabella per Excel."),
        ],
    },
    {
        "id": "impostazioni",
        "titolo": "Impostazioni",
        "blocchi": [
            ("p", "Scheda «Impostazioni» (permesso «Controllo dimensionale - Impostazioni»): i tipi di documento, con nome, "
                  "descrizione e ordine. Un tipo spento non si propone più, ma i documenti già registrati lo tengono."),
            ("p", "«Avvisi delle quote CMM»: report nuovi con quote fuori tolleranza, quote in deriva, e chi riceve gli avvisi. "
                  "Nessuno scelto = nessun avviso."),
            ("p", "«Analisi delle quote CMM»: su quanti pezzi si calcolano Cpk e Ppk (ultimi 30, 50 o 100). Vale in tutte le "
                  "pagine e nel PDF di capacità; dopo il cambio i numeri si aggiornano al prossimo giro dei report."),
        ],
    },
]
