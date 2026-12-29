"""Guida d'uso del modulo Gestione anomalie.

Un solo contenuto per tre uscite:

* la pagina della guida, aperta con ``?guida=1`` da qualunque pagina del modulo
  (stessi permessi della pagina da cui si parte, nessuna rotta ACL nuova);
* il PDF scaricabile (``?guida=pdf``);
* il riquadro «Come funziona questa pagina» della pagina raggiunta dal link della
  mail, che e' pubblica e quindi non puo' rimandare a una pagina col login.

Ogni pagina ha il suo pulsante «?» che apre la guida sul paragrafo giusto
(:data:`PAGINE`).

Testo semplice, niente HTML: il template lo mostra con l'autoescape e il PDF lo
passa da ``escape()``. Blocchi di una sezione: ``("p", testo)`` paragrafo,
``("passi", [voci])`` passi numerati, ``("ul", [voci])`` elenco, ``("nota",
testo)`` riquadro di attenzione, ``("def", [(termine, spiegazione)])``
definizioni. Le etichette citate sono quelle visibili nelle pagine: se ne cambia
una, va aggiornata anche qui.
"""
from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

DOC_TITOLO = "Gestione anomalie"
DOC_SOTTOTITOLO = "Guida d'uso del modulo nel portale NOVICROM HUB"

SEZIONI: list[dict] = [
    {
        "id": "in-breve",
        "titolo": "Il modulo in breve",
        "blocchi": [
            ("p", "Il modulo registra le anomalie trovate sui pezzi durante i controlli di produzione e porta "
                  "ogni anomalia fino a una decisione del capocommessa."),
            ("passi", [
                "L'operatore apre un controllo sull'OP, indica la fase e registra le anomalie a blocchi di seriali, "
                "con foto e documenti.",
                "Il capocommessa riceve una mail con il link e decide anomalia per anomalia: avanzamento, RDC, "
                "segnalazione al cliente, note. Il CAR è in copia. Con il sistema «Ruoli e permessi» acceso chi ha "
                "aperto l'anomalia non ne decide note, segnalazione al cliente, RDC e chiusura: la decisione la "
                "prende un'altra persona (chi rileva non decide, EN 9100 §8.7). Fa eccezione il capocommessa (o il "
                "CAR) dell'OP: decide anche le anomalie che ha aperto lui, e lo storico lo registra.",
                "L'operatore che ha segnalato riceve una mail con la decisione e una notifica nel portale.",
                "Le anomalie chiuse restano consultabili; statistiche ed estrazioni raccolgono lo storico.",
            ]),
            ("def", [
                ("OP", "l'ordine di produzione, con P/N, capocommessa e CAR."),
                ("Controllo", "una sessione di verifica su un OP in una fase (per esempio «collaudo finale»)."),
                ("Blocco", "un gruppo di seriali con le stesse anomalie e lo stesso stato superficie."),
                ("Anomalia", "un difetto descritto su quei seriali, con i suoi allegati e la sua decisione."),
                ("CAR", "il caporeparto responsabile dell'OP."),
                ("RDC", "la richiesta di concessione/deroga da aprire quando il pezzo non è conforme."),
            ]),
        ],
    },
    {
        "id": "chi-fa-cosa",
        "titolo": "Chi fa cosa",
        "blocchi": [
            ("def", [
                ("Operatore / collaudatore", "apre i controlli e segnala le anomalie («Apertura Segnalazione»)."),
                ("Capocommessa dell'OP", "decide sulle anomalie dei propri OP, dal portale o dal link della mail."),
                ("CAR dell'OP", "riceve le mail in copia e, se abilitato, decide sugli OP di cui è incaricato. "
                 "Per i collaudi di benestare è il destinatario principale. Una fase di controllo può avere un caporeparto suo."),
                ("Capo del team", "con «modificare» sul team (ruolo Caporeparto) vede e decide sugli OP del suo team: "
                 "quelli dove lui o un membro del team è capocommessa o CAR e quelli con anomalie aperte dal team."),
                ("Chi gestisce tutti gli OP", "decide su qualunque OP (in «Ruoli e permessi»: anomalie, modificare = "
                 "«Tutti»; di serie solo il ruolo Qualità)."),
                ("Amministratori del modulo", "configurano liste, promemoria, accessi e vedono i log."),
            ]),
            ("p", "Con il sistema «Ruoli e permessi» acceso ognuno vede solo gli OP che lo riguardano: quelli di cui è "
                  "capocommessa o CAR, quelli dove ha aperto un'anomalia e quelli che l'ambito di «vedere» gli concede "
                  "(team o tutti). Ingegneria e Controllo qualità aprono segnalazioni su qualsiasi OP ma modificano "
                  "solo i propri. Chi può solo consultare trova i campi della decisione disattivati, con l'avviso "
                  "«Sola lettura». I pulsanti del menu compaiono solo a chi ha il permesso corrispondente."),
        ],
    },
    {
        "id": "menu",
        "titolo": "Il menu Anomalie",
        "blocchi": [
            ("def", [
                ("Apertura Segnalazione", "apre un nuovo controllo su un OP e registra le anomalie."),
                ("Segnalazioni Aperte", "apre Gestione anomalie sugli OP con anomalie aperte."),
                ("Segnalazioni in Carico", "apre Gestione anomalie sugli OP di cui sei capocommessa o CAR."),
                ("Configurazione liste", "in basso a destra, solo per gli amministratori."),
            ]),
        ],
    },
    {
        "id": "controllo",
        "titolo": "Segnalare: aprire un controllo",
        "blocchi": [
            ("passi", [
                "Dal menu premi «Apertura Segnalazione».",
                "Cerca l'OP per titolo, P/N, capocommessa o CAR e cliccalo. Se l'OP non esiste ancora, «+ Nuovo OP»: "
                "compila P/N, poi causale (dall'elenco), anno e numero (solo cifre, es. 1729: niente anno, P/N o codice "
                "cliente nel numero), infine capocommessa e CAR (i campi si sbloccano in ordine) e premi "
                "«Continua». L'OP si crea solo quando salvi il primo blocco di anomalie (in alto c'è «Nuovo · si crea "
                "al primo salvataggio»); quello che scrivi prima si salva comunque in bozza. Se l'OP esiste già la "
                "pagina lo dice: sceglilo dall'elenco.",
                "Scegli la «Fase del controllo» fra quelle proposte: prima quelle già usate sull'OP, poi l'elenco di "
                "Configurazione e le più usate; scrivendo l'elenco si filtra. Puoi anche scriverne una nuova; se è uguale a "
                "una proposta a parte maiuscole e spazi, si salva con la grafia proposta. "
                "Vale per tutti i blocchi e si può cambiare durante il controllo con «Cambia».",
                "Scegli il «Caporeparto di questa fase»: di serie è quello dell'OP; cambialo se la fase è di un altro "
                "reparto (elenco dei capi reparto di Configurazione). Vale solo per le anomalie di questa fase: è lui in "
                "copia nella mail (o destinatario, nei collaudi di benestare) e vede e gestisce l'OP come il CAR. Le altre fasi tengono il "
                "loro. Si cambia anche durante il controllo, nella barra in alto.",
                "Sotto «Mail al capocommessa: una sola, a fine controllo» vedi a chi andrà la mail: «A» il capocommessa "
                "(il CAR per i collaudi di benestare), «In copia» l'altro.",
                "Per mettere in copia un altro capocommessa premi «+ Aggiungi altro capocommessa» e sceglilo dall'elenco; "
                "per qualunque altro collega «+ Aggiungi persona» e cercalo per nome, cognome o email. La × lo toglie.",
                "Nelle righe «Riepilogo» e «Se RDC» vedi anche chi riceve il riepilogo senza link, dalle liste di "
                "Configurazione → Notifiche («Riepilogo modifiche» sempre, «RDC / segnalazione cliente» solo se "
                "un'anomalia è da aprire RDC o da segnalare al cliente). Chi è già in «A» o «In copia» non riceve "
                "anche il riepilogo. Lo stesso riquadro torna nel «Riepilogo del "
                "controllo», dove puoi ancora aggiungere o togliere persone prima di «Conferma e termina».",
                "Premi «Inizia controllo».",
            ]),
            ("p", "Si possono aggiungere solo persone dell'anagrafica con un'email di notifica (al massimo 10): ricevono la "
                  "stessa mail con il link di decisione, quindi non si accettano indirizzi esterni. I destinatari si "
                  "cambiano anche durante il controllo, dalla barra in alto, e valgono per le mail successive."),
            ("p", "Se sull'OP c'è già un controllo non terminato (tuo o di un collega), compare «Fasi già controllate su questo OP» "
                  "con fase, controllore, caporeparto e blocchi salvati: con «Riprendi» continui il tuo, con «Partecipa» lavori sullo "
                  "stesso controllo del collega insieme a lui (che riceve un avviso). Non c'è un limite di giorni. Compaiono anche i "
                  "controlli già terminati che hanno ancora anomalie aperte: con «Apri e modifica» e poi «Riapri e prosegui» il "
                  "turno dopo aggiunge i seriali rimasti allo stesso controllo, anche se l'aveva iniziato un collega; i "
                  "blocchi salvati restano com'erano e a «Termina controllo» la mail riporta solo le anomalie nuove. "
                  "Quando tutte le anomalie sono chiuse il controllo non si riapre più. Resta in elenco come «tutte le anomalie chiuse». "
                  "Se controlli una fase successiva non riaprire: compila «Nuova fase di controllo» qui sotto, le anomalie "
                  "sono nuove, con il loro codice. Quelle della fase prima, anche di un altro controllore, si correggono finché "
                  "il capocommessa non ha deciso. Le sezioni si aprono e si chiudono con un clic sul titolo. "
                  "I controlli rimasti vuoti (nessun blocco salvato e nessuna bozza) si chiudono da soli dopo 24 ore."),
            ("def", [
                ("Quando parte la mail", "una sola volta, quando premi «Termina controllo»."),
                ("Promemoria (15 minuti)", "se 15 minuti dopo l'ultimo blocco salvato la mail non è ancora partita, "
                 "ricevi una notifica nel portale e una mail con il riepilogo salvato e il collegamento per riprendere il "
                 "controllo e inviarla. Un nuovo salvataggio fa ripartire il conteggio."),
                ("Invio automatico (1 ora)", "se non termini il controllo, 1 ora dopo l'ultimo blocco salvato la mail al "
                 "capocommessa parte da sola: nessuna anomalia resta senza comunicazione."),
            ]),
            ("p", "I due tempi sono quelli predefiniti: chi gestisce il modulo li cambia in Configurazione → Notifiche → "
                  "«Orari e soglie» («Controllo OP: promemoria dopo minuti» e «Controllo OP: invio automatico dopo minuti»)."),
            ("p", "Salvataggio automatico: mentre scrivi un blocco, seriali, stato superficie e descrizioni si salvano da "
                  "soli pochi secondi dopo ogni modifica (sotto il titolo del blocco compare «salvato in automatico alle …»). "
                  "Se chiudi la pagina o si spegne il PC, rientrando nell'OP con «Riprendi» ritrovi il blocco com'era. "
                  "Vale anche per un OP nuovo non ancora creato e per i blocchi copiati con «Clona» ancora da caricare. "
                  "Gli allegati non si salvano in automatico: dopo il ripristino vanno ricaricati."),
            ("p", "OP sbagliato? Nella pagina di inserimento clicca sul numero dell'OP o sul P/N nella barra in alto (hanno la matita ✎), cerca l'OP giusto per numero, P/N, capocommessa o CAR e premi «Passa a …». Il controllo continua sul nuovo OP: le anomalie già salvate passano con lui (solo se nessuna è stata ancora gestita dal capocommessa) e il blocco che stai scrivendo resta com'è. Quelle già comunicate arrivano al capocommessa del nuovo OP nel riepilogo delle modifiche. A controllo terminato si spostano le singole anomalie con «✂ Taglia»."),
            ("p", "Anomalia salvata per sbaglio o sul S/N sbagliato? Riapri il blocco («Modifica o aggiungi anomalie»), "
                  "apri l'anomalia e usa «Elimina» (sparisce, con conferma) o «✂ Taglia» (sposta su un altro S/N: dello "
                  "stesso OP va nel blocco che ha già quel S/N o in uno nuovo, di un altro OP esce da questo controllo). "
                  "I pulsanti ci sono solo sulle anomalie che hai inserito tu e si può solo finché nessuno ci ha lavorato: niente decisione del capocommessa, niente presa in carico dal link della mail, niente risposte del cliente o azioni registrate. Gli allegati di un'anomalia "
                  "eliminata restano recuperabili dall'amministratore."),
            ("p", "Bozza dimenticata: se un blocco resta scritto e non salvato per 15 minuti (lo stesso tempo del "
                  "promemoria) e non ci sono anomalie salvate da inviare, ricevi una notifica nel portale e una mail con "
                  "quello che avevi scritto (seriali, descrizioni, blocchi copiati ancora da caricare) e il link che "
                  "riapre il controllo dove eri rimasto, anche su un OP nuovo. Un promemoria per ogni pausa: se riprendi "
                  "a scrivere e ti fermi di nuovo, arriva di nuovo. La bozza non parte mai da sola: va salvata."),
            ("p", "Controlli da riprendere: in cima ad «Apertura segnalazione», prima di scegliere l'OP, il riquadro "
                  "«Controlli da riprendere» elenca su tutti gli OP dove puoi aprire segnalazioni i controlli aperti (anche "
                  "con tutto già salvato) e quelli terminati negli ultimi 7 giorni con anomalie ancora aperte, di chiunque: "
                  "con chi ci lavora, blocchi salvati, cosa resta da salvare e l'ultimo aggiornamento. Il pulsante dice "
                  "«Riprendi» se è tuo o ci partecipi già, «Partecipa» se è di un collega, «Apri e modifica» se è terminato."),
            ("passi", [
                "Premi «Partecipa» accanto al controllo (oppure, entrando nell'OP, in «Fasi già controllate su questo OP»).",
                "Compare «Controllo di …» con fase, blocchi salvati e anomalie da salvare: premi «Partecipa e prosegui».",
                "Da qui lavorate sullo stesso controllo: ognuno scrive il suo blocco di S/N (la bozza è di ciascuno), i "
                "blocchi salvati compaiono a tutti entro pochi secondi con il nome di chi li ha scritti, e sotto la "
                "testata «Insieme a te» mostra chi c'è (pallino verde = pagina aperta adesso, «scrive» = ha un blocco in "
                "scrittura). Se scrivi un S/N che un collega ha nel blocco che sta scrivendo compare un avviso.",
                "«Termina controllo» lo può premere chiunque partecipi: chiude il controllo per tutti e manda la mail al "
                "capocommessa, una sola. Gli altri ricevono un avviso nel portale; chi aveva un blocco non salvato lo "
                "ritrova in bozza riaprendo il controllo dall'OP.",
            ]),
            ("p", "Finché non premi «Partecipa» il controllo del collega si guarda soltanto. Chi l'ha aperto non lo perde: "
                  "il passaggio resta registrato nel controllo e nel log."),
        ],
    },
    {
        "id": "blocchi",
        "titolo": "Segnalare: blocchi di seriali e anomalie",
        "blocchi": [
            ("passi", [
                "In «Seriali» scrivi un seriale, un range (LCN00005-LCN00010) o più seriali separati da virgola e premi "
                "Invio. Sotto compare il totale dei pezzi.",
                "Se richiesto, scegli lo «Stato superficie del blocco»: vale per tutti i pezzi del blocco.",
                "Scrivi «Dove sono i pezzi?» (es. area pezzi non conformi, reparto, carrello del collaudo): vale per "
                "tutti i pezzi del blocco e il capocommessa lo trova nella mail, nella pagina della mail e in Gestione "
                "anomalie.",
                "Descrivi l'anomalia: cosa hai rilevato, dove si trova sul pezzo, misura rilevata e tolleranza. Sopra la "
                "descrizione i pulsanti «Simboli» (Ø ± ° ⊥ ∥ ◎ ⌖ …) scrivono il simbolo dove si trova il cursore, anche "
                "nei campi delle misure; il controllo ortografico è quello del browser, in italiano.",
                "Se serve, in «Che cosa hai trovato?» scegli il caso (facoltativo): si aprono solo i campi di quel caso. "
                "«Misura fuori tolleranza»: una riga per misura con caratteristica, tolleranza (min/max, ± sul nominale "
                "o max per le tolleranze geometriche), rilevato e dove; il portale dice subito «Fuori tolleranza −0.015» "
                "e scrive la frase uniforme. «Difetto sul pezzo»: che difetto (bava, testimone di fusione, graffio…), "
                "dove e dimensioni. «Marcatura / documenti»: cosa c'è sul pezzo, cosa era atteso e i documenti coinvolti. "
                "Toccando di nuovo il caso scelto lo togli.",
                "Dal report ZEISS: nel riquadro «Misura fuori tolleranza» cattura le righe del protocollo (Win+Maiusc+S), "
                "clicca nel riquadro «Dal report ZEISS» e premi Ctrl+V (o «scegli l'immagine»). Il portale legge le righe e "
                "le propone con l'esito: quelle fuori tolleranza sono già spuntate, «da verificare» segnala un valore letto "
                "male. «Aggiungi N misure» le mette fra le misure, dove restano modificabili. L'immagine non viene allegata. "
                "Per una lettura migliore ingrandisci il PDF (almeno 125%) prima di catturare. Sotto le proposte, «Testo letto "
                "dall'immagine» mostra cosa ha letto il portale: se mancano righe, ricattura più grande o a pezzi.",
                "Dal report CMM completo (PDF): sotto le anomalie del blocco premi «📄 Dal report CMM (PDF)». Nel pannello a "
                "destra trascina i PDF esportati dalla CMM (uno per S/N, anche più insieme) o «scegli i file». Se i report "
                "dell'OP sono già nella cartella Collaudo, il pannello li elenca («Report di questo OP nella cartella "
                "Collaudo», S/N, data e quante quote fuori): un clic e si leggono senza caricare nulla. Le quote stanno sotto la "
                "descrizione scritta nel report; «Cerca quota o descrizione» cerca fra tutte le righe, anche con più parole. Da Controllo dimensionale "
                "› report CMM, «Apri segnalazione anomalia» apre l'OP e, avviato il controllo, il pannello già col report; con le quote "
                "spuntate là («Apri segnalazione con N quote») arrivano già scelte quelle righe. Le quote già segnalate non si possono spuntare: al posto della casella la freccia ↗ apre l'anomalia che le segnala. In Gestione anomalie, nel riquadro delle misure del controllore: «Analisi quota» accanto a ogni misura apre a lato i valori del pezzo e, accanto, la stessa analisi interattiva della pagina della quota (periodo, OP, report, zoom sul grafico, limiti di controllo, note, S/N evidenziato), senza lasciare l'anomalia: prima l'andamento, «Distribuzione» lo sostituisce con l'istogramma, «Pezzo in 3D» apre il pezzo accanto e «Espandi» in grande; una misura senza il pulsante porta la scritta «non collegata al report CMM» (non viene dal report: si collega da «Quote del pezzo» con «+ Aggiungi»); «Quote del pezzo» e «Quote dell'OP» aprono tutte le quote dei report CMM con l'anomalia che le segnala già. Sopra ogni gruppo di quote c'è la descrizione scritta nel report (es. «QUOTE PIANO DISTRIBUZIONE E SPINE»); se il report ne ha più d'una di fila si leggono tutte, separate da «›». «Cerca quota o descrizione» filtra per nome della quota o per descrizione. La descrizione compare anche nel pannello «Analisi quota». Su «Quote del pezzo», «+ Aggiungi» mette la misura in questa anomalia (chi può modificare l'OP; resta nel registro attività; non su un'anomalia chiusa). Servono il permesso di Controllo dimensionale e i report letti dalla cartella Collaudo. "
                "Il portale legge "
                "tutte le righe di tutte le pagine dal testo del PDF, senza riconoscimento dell'immagine, e le mostra per "
                "sezione con rilevato, nominale, tolleranza ed esito: le fuori tolleranza sono già spuntate. «Solo fuori "
                "tolleranza» / «Tutte le righe» cambia la vista; spunta o togli le righe (anche cliccando la riga) e premi "
                "«Inserisci N anomalie»: ogni riga diventa un'anomalia con la sua misura, sul S/N scritto nel report "
                "(aggiunto al blocco se manca). Se il report è di un altro ordine o di un altro P/N compare un avviso. Il PDF non viene allegato. "
                "Le sezioni seguono i titoli del report; un titolo secondario sotto quello principale compare come "
                "«Titolo › Sottotitolo». Gli angoli in gradi/primi/secondi diventano gradi decimali (24° 57' 32\" → 24.9589) e un "
                "rilevato stampato in radianti viene riportato in gradi. La tolleranza inferiore vale col suo segno: "
                "+0.034 / +0.025 è una zona tutta sopra il nominale. «da verificare» compare se l'esito calcolato non coincide "
                "con l'eccedenza («+/-») segnata dal report. "
                "Le anomalie inserite restano modificabili fino a «Salva blocco».",
                "«📝 Da elenco» (sotto le anomalie del blocco): trascina un file di testo (.txt), sceglilo o incolla le righe; "
                "ogni riga diventa un'anomalia (le righe vuote si saltano, trattini e numeri d'elenco in testa si tolgono). "
                "Togli la spunta alle righe da non inserire e premi «Inserisci N anomalie»: vanno su tutti i seriali del blocco, "
                "poi puoi sceglierne i S/N.",
                "«📋 Copia difetti da un S/N»: scegli il S/N da cui copiare (del blocco che stai scrivendo o di un blocco già "
                "salvato del controllo), lascia spuntate le sue anomalie da copiare e scrivi su quali S/N (anche range). Nel blocco "
                "che stai scrivendo i S/N si aggiungono alle stesse anomalie; da un blocco salvato si creano anomalie uguali. I S/N "
                "che non sono nel blocco vengono aggiunti (non se il blocco ha già anomalie gestite).",
                "«+ Riferimento» aggiunge disegno/revisione, sezione/vista e fase del ciclo/F.OP. Con un caso scelto "
                "compare anche il «Tipo di difetto» proposto dal portale (cambialo se non è giusto).",
                "«↓ Copia nella descrizione» porta le frasi delle misure nel testo; se lasci vuota la descrizione, al "
                "salvataggio si usano quelle frasi.",
                "Con più pezzi nel blocco, sotto la descrizione c'è la casella «Presente su tutti i N seriali del blocco», "
                "già spuntata. Se l'anomalia è solo su alcuni pezzi toglila e tocca i seriali interessati: un range "
                "compare pezzo per pezzo. Per sceglierne più di fila tieni premuto su un seriale e trascina sugli altri "
                "(se il primo era spento li accende, se era acceso li spegne). Ci sono anche «Seleziona tutti» e «Nessuno».",
                "Aggiungi foto e documenti: trascinali nel riquadro, sfogliali, oppure clicca nel riquadro e premi Ctrl+V "
                "per incollare uno screenshot o una foto copiata.",
                "Altre anomalie sugli stessi seriali: «+ Nuova anomalia su questi seriali». Le precedenti si comprimono.",
                "Le quote inserite dal report CMM non vanno riscritte a mano: se scrivi una riga su una quota già presa dal "
                "report, per gli stessi S/N, compare «Quota già inserita dal report CMM» e al salvataggio puoi scegliere «Togli "
                "le righe doppie e salva». A mano scrivi solo ciò che il report non contiene (corrosione, ammaccature…). "
                "Reinserendo lo stesso report, le quote già presenti si saltano.",
                "Una misura a mano su più pezzi vuole il valore di ognuno: con «Scrivi il valore di ogni pezzo» il portale "
                "aggiunge una riga per S/N da completare (es. «LCN00005: 0,035»).",
                "Premi «Salva blocco»: il blocco si congela e se ne apre uno nuovo.",
            ]),
            ("ul", [
                "Pezzi in stati superficie diversi vanno in blocchi separati. Anomalie diverse su pezzi diversi invece "
                "stanno nello stesso blocco: per ognuna scegli i seriali togliendo «Presente su tutti i seriali del "
                "blocco». Nel blocco salvato, nel riepilogo, nella mail e nella gestione compare «Solo …» con i seriali "
                "scelti.",
                "Ogni seriale del blocco deve avere almeno un'anomalia. Se togli «Presente su tutti…» e qualche seriale "
                "non è scelto in nessuna anomalia, compare l'avviso giallo «S/N senza nessuna anomalia» e al salvataggio "
                "ti viene chiesto cosa fare: «Annulla, correggo» per sceglierli in un'anomalia, «Togli dal blocco e "
                "salva» se sono pezzi buoni, oppure «Salva comunque». Se salvi comunque, il blocco salvato e il "
                "riepilogo lo ricordano.",
                "Gli avvisi gialli sui seriali (formato, prefisso diverso) non bloccano il salvataggio: servono a evitare "
                "errori di battitura.",
                "Se un seriale ha già un'anomalia aperta sull'OP, accanto al campo compaiono descrizione, stato e chi l'ha "
                "inserita: controlla che non sia un doppione.",
                "Lo stesso seriale in due blocchi è ammesso (altra fase o altro stato superficie) ma va confermato con "
                "«Sì, è voluto: salva». Per aggiungere anomalie a pezzi già registrati usa invece «Modifica o aggiungi "
                "anomalie» sul blocco esistente.",
                "«Suggerimento AI sul triage» propone stato superficie, avanzamento e una bozza di descrizione: non salva "
                "nulla, decidi tu cosa usare.",
                "Un blocco salvato si riapre con «Modifica o aggiungi anomalie» finché il capocommessa non ha deciso. Dopo "
                "la decisione seriali e anomalie già gestite restano bloccati, ma si possono aggiungere nuove anomalie.",
            ]),
        ],
    },
    {
        "id": "fine-controllo",
        "titolo": "Segnalare: terminare il controllo",
        "blocchi": [
            ("passi", [
                "Premi «Termina controllo…». Se il blocco in corso non è salvato, scegli «Salva e vai al riepilogo» o "
                "«Scarta il blocco».",
                "Controlla il «Riepilogo del controllo»: blocchi, pezzi, anomalie, allegati e a chi andrà la mail.",
                "Premi «Conferma e termina».",
            ]),
            ("p", "La pagina finale «Controllo terminato» dice se la mail con il link di decisione è partita e a chi. "
                  "Da qui puoi stampare il riepilogo, controllare un altro OP o aprire un nuovo controllo sullo stesso OP."),
            ("nota", "Se capocommessa e CAR dell'OP non hanno un indirizzo email, il riepilogo lo segnala in rosso: la mail "
                     "non può partire, avvisa l'ufficio. Se l'invio non riesce, il sistema riprova da solo."),
        ],
    },
    {
        "id": "gestione",
        "titolo": "Gestione anomalie: trovare l'OP e l'anomalia",
        "blocchi": [
            ("p", "La pagina ha tre colonne: ordini di produzione, anomalie dell'OP scelto, dettaglio dell'anomalia. "
                  "Da telefono e da tablet in verticale (schermo sotto i 1024 px) le tre colonne diventano le schede Ordini, Anomalie e Dettaglio in basso; "
                  "le tabelle diventano schede (la Tabella degli OP si ordina con «Ordina per»), «Pezzi» mostra una fase sotto l'altra e «Percorso» scorre di lato."),
            ("ul", [
                "Ordini: i filtri «Con aperte» (quello di partenza: gli OP con anomalie ancora aperte), «In carico a me» "
                "e «Tutti» (anche gli OP con sole anomalie chiuse), con i conteggi. «In carico a me» guarda ogni "
                "anomalia: compaiono solo gli OP con anomalie che toccano a te e, dentro l'OP, solo quelle (la casella "
                "«Mostra tutte» fa vedere le altre). Al capocommessa toccano quelle senza la sua decisione o rimandate "
                "con «In attesa di ulteriori informazioni»; alla qualità quelle già decise e ancora aperte; al CAR quelle "
                "che il capocommessa gli ha segnalato con «Segnala a CAR»; al controllore (o al capocommessa) quelle su "
                "cui la qualità ha chiesto informazioni; in attesa della risposta del cliente o del terzista, a chi ha "
                "fatto la segnalazione. Con «Mostra tutte» le tue hanno l'etichetta «Tocca a te»; la ricerca trova OP, P/N, capocommessa e CAR. Ogni riga mostra numero e P/N "
                "dell'OP: il numero arancione indica le anomalie aperte ancora da decidere, quello blu le aperte già "
                "decise e in corso, la spunta verde un OP con tutte le anomalie chiuse.",
                "In cima alla colonna Anomalie c'è la scheda dell'OP scelto: P/N, capocommessa, CAR, la barra "
                "arancio/blu/verde con quante sono da decidere, in corso e chiuse, e i pulsanti «Modifica OP» e «Clona».",
                "Anomalie: «Per S/N» le raggruppa per blocco di seriali (con fase, operatore e data; «Da decidere» "
                "mostra solo quelle senza decisione), «Per stato» le mette in «Da decidere», poi un gruppo per "
                "avanzamento (per esempio «In attesa risposta cliente») e le chiuse in «Chiuse». Ogni gruppo si apre e "
                "si chiude cliccando il titolo (le «Chiuse» partono chiuse); un gruppo chiuso mostra solo l'anomalia "
                "aperta a destra, se è sua. La scelta di raggruppamento e i gruppi chiusi restano memorizzati nel "
                "browser per tutti gli OP finché non li cambi.",
                "«Clona» (nella scheda dell'OP) copia anomalie su un nuovo OP: spunta nella colonna "
                "Anomalie quelle da copiare (anche le chiuse; la casella sul gruppo le prende tutte, «Tutte», «Aperte» e "
                "«Nessuna» fanno prima) e premi «Continua». Si apre «Nuova segnalazione» con il nuovo OP già compilato "
                "(P/N, capocommessa, CAR): scrivi il numero e premi «Continua», oppure scegli l'OP se esiste già; il nuovo "
                "OP si crea solo al primo «Salva blocco». Confermata la fase "
                "(proposta quella dell'OP di origine), i blocchi copiati si caricano uno alla volta con seriali, stato "
                "superficie e testi: cambia quello che serve e «Salva blocco» passa al successivo; «Salta questo blocco» "
                "lo scarta, «Carica ora» nell'elenco «Da copiare ancora» ne anticipa uno. Gli allegati dell'anomalia di "
                "origine si copiano solo spuntando «Copia anche … allegati». Con i testi si copiano anche misure, difetto, "
                "documenti e riferimento scritti dal controllore; «Dove sono i pezzi?» no (i pezzi del nuovo OP sono altri).",
                "Ogni anomalia ha un codice, per esempio «AN-00123»: lo stesso nell'elenco, nel dettaglio, nel link e "
                "in tutte le mail. La ricerca della colonna Anomalie lo trova anche scritto «an123» o «#123».",
                "Dettaglio: in alto OP, fase e se è un «Collaudo di benestare»; le frecce (o Alt+↑ / Alt+↓) "
                "passano all'anomalia precedente o successiva.",
                "Sotto il titolo, la fascia «Pezzi interessati» mostra i seriali dell'anomalia uno per chip (un "
                "intervallo appare come «LCN00060 → LCN00065») e il numero di pezzi. Se l'anomalia riguarda solo una "
                "parte del controllo, gli altri seriali compaiono barrati e sbiaditi, con «su N del controllo».",
                "«Nuova segnalazione» apre un controllo sull'OP. Il menu ⋯ contiene «Report OP», «Report OP in PDF», "
                "«Duplica anomalia come nuovo record» e, per gli amministratori, «Configurazione modulo».",
            ]),
        ],
    },
    {
        "id": "viste",
        "titolo": "Viste delle colonne",
        "blocchi": [
            ("p", "Il menu «Vista» in cima alle colonne Ordini e Anomalie cambia il modo di vederle; la scelta resta "
                  "nel browser. La linguetta «‹» sul bordo destro delle colonne Ordini e Anomalie le chiude in una "
                  "striscia verticale e il dettaglio si allarga; un clic sulla striscia le riapre (la scelta resta nel "
                  "browser)."),
            ("p", "La ricerca sopra gli ordini trova anche il nome del controllore, in qualunque ordine (cognome o nome prima): "
                  "con «Con aperte» conta solo chi ha anomalie aperte su quell'OP. Anche la ricerca della colonna Anomalie trova il "
                  "nome di chi le ha inserite."),
            ("ul", [
                "Ordini — «Elenco»: le righe compatte di sempre. «Coda di lavoro»: prima gli OP con anomalie in carico a te, "
                "dal più fermo (giorni dall'ultima modifica della più vecchia, in arancione da 3 giorni). «Per "
                "capocommessa»: gli OP raggruppati per capocommessa. «Per controllore»: chi ha inserito le anomalie, con quante "
                "ne ha aperte e da decidere; un clic sul nome apre i suoi OP, e aprendone uno vedi solo le sue anomalie («Solo di "
                "… ✕» le rimostra tutte). «Tabella»: OP, P/N, capocommessa, CAR, da "
                "decidere, in corso, chiuse, tue e «Ferma da», ordinabile cliccando l'intestazione.",
                "Anomalie — «Per S/N»: una sezione per fase di controllo, la più recente in alto («Nuova» finché ha anomalie da "
                "decidere), con controllore, data e caporeparto; «Senza fase» raccoglie le segnalazioni fatte fuori da un "
                "controllo. «Per stato» come prima; «Percorso»: le colonne Da decidere, Qualità, Attesa "
                "cliente / terzista, Chiarimenti, Chiuse; «Per ruolo»: a chi tocca (capocommessa, qualità, controllore, "
                "CAR segnalato); «Tabella»: codice, S/N, stato, qualità, «In carico a» con il nome e «Ferma da»; "
                "«Pezzi»: una riga per S/N e una colonna per fase di controllo, colorati da decidere / in corso / chiuse.",
                "Fasi, gruppi e colonne si chiudono e si riaprono con un clic sul titolo (la scelta resta).",
                "In tutte le viste un clic apre l'anomalia nel dettaglio a destra. Accanto a una misura, «in fase 60 era "
                "0.1184» è il valore della stessa quota sugli stessi S/N nella fase prima: un clic apre quell'anomalia.",
            ]),
        ],
    },
    {
        "id": "capocommessa-op",
        "titolo": "«Cambia capocommessa» di tutto l'OP",
        "blocchi": [
            ("p", "Nella scheda dell'OP, accanto a «Capocommessa», c'è «Cambia» (lo vedono capocommessa e CAR "
                  "dell'OP, chi ha già il capocommessa affidato su tutto l'OP e gli amministratori del modulo). "
                  "Si apre la stessa finestra anche da «Cambia incaricato» di un'anomalia in mano al capocommessa."),
            ("passi", [
                "In «Vale per» resta scelto «Tutto l'OP»: tutte le anomalie, anche quelle che si apriranno, e le "
                "mail dell'OP.",
                "Solo se serve, scegli «Solo alcune anomalie / S/N» e spunta le anomalie aperte (con «Tutte» e "
                "«Nessuna»).",
                "In «Affida a» scegli la persona, scrivi una nota se serve e premi «Affida tutto l'OP» (o «Affida "
                "le anomalie»).",
            ]),
            ("ul", [
                "Tutto l'OP: il nuovo capocommessa trova le anomalie in «In carico a me», vede e gestisce l'OP, "
                "decide al posto del capocommessa del gestionale e riceve notifica, mail con le anomalie aperte e "
                "tutte le mail dell'OP (decisioni del controllo, riepiloghi, resoconti). Nella scheda dell'OP "
                "compare «Capocommessa NOME · al posto di …». Le anomalie a cui era stato dato un capocommessa a "
                "parte tornano a seguire l'OP.",
                "Solo alcune anomalie: passano solo quelle spuntate; una scelta sulla singola anomalia prevale "
                "su quella dell'OP.",
                "«Torna di serie»: con «Tutto l'OP» l'OP torna al capocommessa del gestionale; con «Solo alcune» "
                "le anomalie spuntate tornano a seguire l'OP.",
                "Il dato dell'OP nel gestionale non cambia. Ogni cambio va nel registro attività («ha cambiato il "
                "capocommessa di tutto l'OP di», filtro «Incaricati») con prima e dopo.",
            ]),
        ],
    },
    {
        "id": "incaricato",
        "titolo": "In carico e «Cambia incaricato»",
        "blocchi": [
            ("p", "Sotto il titolo dell'anomalia la riga «In carico» dice a chi tocca adesso: il ruolo e la persona. "
                  "A chi passa in ogni momento (da decidere, attesa del cliente, avanzamento qualità, «Aprire RDC», "
                  "da segnalare / segnalato al cliente, al terzista, al CAR, ogni avanzamento…) lo decide la tabella «Chi ha "
                  "in carico l'anomalia» in Configurazione → Qualità: "
                  "per ogni riga un ruolo o una persona precisa, vale la prima riga che corrisponde dall'alto. Di serie: "
                  "da decidere → capocommessa, attesa della risposta → chi ha segnalato, il resto → qualità."),
            ("passi", [
                "Premi «Cambia incaricato» (lo vedono capocommessa e CAR dell'OP, i CAR segnalati e gli "
                "amministratori del modulo).",
                "La finestra mostra a chi è in carico ora; in «Affida a» scegli la persona: l'anomalia passa subito "
                "a lei, al posto di chi la aveva.",
                "Scrivi una nota se serve e premi «Affida».",
            ]),
            ("ul", [
                "Da quel momento l'anomalia è sua: la trova in «In carico a me», vede l'OP e può fare quello che "
                "faceva chi la aveva (decidere al posto del capocommessa, la decisione qualità al posto della "
                "qualità). Chi la aveva non la vede più fra le sue. Resta sua finché l'anomalia è in mano a quel "
                "ruolo; quando passa al passo successivo decide la tabella «Chi ha in carico l'anomalia».",
                "L'incaricato riceve subito una notifica nel portale; la mail con la nota e il link parte dopo 10 "
                "minuti senza nuove affidate, una sola per persona e OP con tutte le anomalie affidate nel frattempo "
                "(una riaffidata ad altri prima dell'invio non compare). Le richieste di "
                "informazioni della qualità al capocommessa o al controllore vanno a lui.",
                "Nella riga «In carico» l'incaricato ha il bordo viola; un incarico per un ruolo che oggi non ha "
                "l'anomalia compare tratteggiato con «· subentra quando tocca al …» (per esempio al controllore, se la "
                "qualità gli chiede informazioni).",
                "«Torna di serie» toglie l'incaricato. Ogni cambio va nel registro attività con prima e dopo.",
                "Se l'anomalia è in mano al capocommessa, «Cambia incaricato» apre «Cambia capocommessa» (vedi "
                "sotto): di serie il cambio vale per tutto l'OP.",
            ]),
        ],
    },
    {
        "id": "conversazione",
        "titolo": "Conversazione",
        "blocchi": [
            ("ul", [
                "La colonna «Conversazione», a destra del dettaglio, raccoglie messaggi, domande e passaggi dell'anomalia "
                "in ordine di tempo. Si apre e si chiude con la freccia; chiusa, la striscia mostra quanti messaggi non "
                "hai ancora letto sull'OP. Sul telefono è la scheda «Chat».",
                "Scrivi e premi «Invia» (o Ctrl+Invio). «Allega», trascina o Ctrl+V aggiungono file: finiscono anche fra "
                "gli allegati dell'anomalia. Un messaggio inviato non si modifica e non si cancella.",
                "Le righe grigie sono i passaggi registrati (segnalata, decisione, risposta, chiusa): un clic porta al "
                "punto del dettaglio.",
                "«Tutto l'OP» mostra tutte le conversazioni: «Elenco» una riga per anomalia più quella generale "
                "dell'OP, «Chat unica» tutto in un solo flusso diviso per codice AN (sotto scegli dove scrivere con «Scrivi in»).",
                "Legge e scrive chi vede l'OP. «Nota interna» la scrive e la legge solo la qualità.",
                "Sopra il testo scegli cosa scrivi: «Messaggio», «Domanda» (a capocommessa, controllore o qualità, con "
                "«entro il»: parte una mail e l'anomalia passa a chi deve rispondere), «Passo fatto» (per esempio «telefonato al "
                "cliente»: resta anche nella Storia) e, se hai una domanda aperta, «Risposta».",
                "«@» e il nome avvisano una persona: notifica subito nel portale e mail. Anche chi ha l'anomalia in carico "
                "riceve la mail: una sola per OP, 10 minuti dopo l'ultimo messaggio (al massimo un'ora), senza quelli che ha già "
                "letto. Chi non vede l'OP non viene avvisato, e la pagina te lo dice. Le note interne non avvisano nessuno.",
                "Accanto a «Invia» leggi a chi arriva la mail; i pulsanti «@Nome» sopra il testo propongono chi citare: capocommessa, chi ha segnalato l'anomalia, chi l'ha chiusa.",
                "Su un'anomalia chiusa la mail va a quelle stesse persone, ma il messaggio non la rimette in lavorazione: "
                "se c'è ancora da fare premi «Riapri anomalia», se c'è solo da correggere testo o note «Correggi (resta chiusa)».",
                "«Parlane», accanto a una quota del report CMM o al titolo di una sezione, la cita nel messaggio: chi legge "
                "apre da lì l'analisi della quota o il punto del dettaglio.",
                "«Affida come compito», accanto a un messaggio, lo passa a una persona con una scadenza: l'anomalia è in "
                "carico a lei finché non preme «Segna fatto…». Lo può fare chi gestisce l'OP o la qualità.",
                "I pulsanti sopra il testo sono i messaggi rapidi: un clic scrive la frase, poi premi «Invia». Le frasi si "
                "cambiano in Configurazione → «Messaggi rapidi».",
                "Con «@» si citano solo le persone abilitate a Gestione anomalie. La notifica arriva "
                "anche a chi le ha spente nelle sue preferenze; se la persona non vede l'OP, dopo l'invio la pagina te lo dice.",
                "«Azioni», sopra il messaggio: «Decidi» (capocommessa) e «Decisione qualità» aprono gli stessi comandi della "
                "scheda, con «Applica anche a»; «Cambia incaricato» e «Riapri anomalia» compaiono quando puoi usarli. Quello che "
                "scrivi lì o nella scheda è lo stesso: si salva una volta sola.",
                "«Rispondi», nella mail dei messaggi, apre la conversazione senza accesso al portale: scrivi, aggiungi i file "
                "e premi «Invia la risposta». «Avvisa…» manda la risposta anche a chi ti ha scritto. Il link è personale, vale "
                "14 giorni e una risposta sola; dopo si scrive da Gestione anomalie.",
                "Nell'elenco degli OP il fumetto arancione dice quanti messaggi non hai ancora letto.",
            ]),
        ],
    },
    {
        "id": "registro",
        "titolo": "Registro attività",
        "blocchi": [
            ("p", "«Registro attività», in alto in Gestione anomalie, elenca tutto quello che è stato fatto sulle "
                  "anomalie, in frasi. Lo vedono gli amministratori del modulo e le persone della lista «Supervisori» "
                  "delle notifiche."),
            ("ul", [
                "Ogni riga dice chi, cosa e su quale anomalia (codice, OP, S/N), da dove (portale, link della mail, "
                "sistema) e i campi cambiati, per esempio «Avanzamento: In attesa → In attesa risposta cliente».",
                "Ci sono inserimenti, clonazioni («ha clonato da AN-…»), modifiche e decisioni, chiusure, "
                "segnalazioni e risposte, richieste di informazioni, «Taglia», azioni effettuate, cambi di incaricato, "
                "allegati aggiunti, tolti o ripristinati (con i nomi dei file) ed eliminazioni.",
                "Filtri: codice AN, OP, persona, tipo di azione, provenienza e periodo (fino a un anno).",
                "Un'anomalia eliminata resta nel registro: la sua storia si ritrova cercando il codice.",
                "«Storia», accanto al titolo dell'anomalia, apre il registro già filtrato su quell'anomalia (la vede "
                "chiunque vede l'OP); un clic su una riga del registro torna all'anomalia.",
                "Nella Storia di un'anomalia: «Cambia incaricato» torna all'anomalia con la finestra aperta, «Aggiungi nota» sotto "
                "ogni evento aggiunge una nota o una correzione con nome e ora. Gli eventi registrati non si "
                "modificano: restano la traccia di chi ha fatto cosa. I passi fatti a mano si scrivono nella "
                "Conversazione, con «Passo fatto».",
            ]),
        ],
    },
    {
        "id": "decisione",
        "titolo": "Decidere su un'anomalia (capocommessa)",
        "blocchi": [
            ("passi", [
                "Apri l'OP e scegli l'anomalia (filtro «Da decidere» per vedere solo quelle aperte).",
                "Il dettaglio ha tre blocchi: «Controllore · segnalazione» (testo, «Dove sono i pezzi?», misure e "
                "riferimenti del controllore, allegati), «Capocommessa» e «Decisione qualità». Un clic sul titolo "
                "chiude o riapre il blocco (anche «Tempi ed esiti»); la scelta resta per tutte le anomalie, nel browser.",
                "In cima al blocco «Capocommessa» il percorso dell'anomalia mostra i passi con la loro data: "
                "Segnalata, Decisa (con la decisione presa), Risposta del cliente se è stata segnalata, Azione "
                "effettuata con «Azione di recupero», Chiusa; il passo arancione è quello in corso.",
                "Spunta i flag: «Aprire RDC», «Segnalare al cliente», «Segnala a terzista», «Segnala a CAR», «Pezzi "
                "precedenti al benestare». Spuntando «Segnalare al cliente» si spunta anche «Aprire RDC» (puoi toglierla).",
                "Con uno dei tre «Segnalare…» compare «Segnalato»: spuntalo se la segnalazione l'hai fatta tu (cliente, "
                "terzista). «Segnalato al CAR» si spunta da solo quando parte la mail del portale ai CAR scelti. Se non "
                "spunti «Segnalato», la segnalazione la fa la qualità.",
                "Con «Segnala a CAR» scegli in «A quale CAR?» uno o più capi reparto: nessuno è scelto di serie (il CAR "
                "dell'OP è indicato con «· CAR dell'OP», quello di una fase con «· CAR della fase», e riceve comunque il riepilogo delle modifiche; le altre scelte "
                "vengono dai capi reparto di Configurazione). Al salvataggio solo i CAR appena scelti ricevono la mail "
                "«Segnala a CAR» con l'anomalia, la decisione e il link, più una notifica nel portale.",
                "Se serve una modifica ad attrezzatura/utensili, programma o ciclo, «＋ Crea SMO» (accanto ai flag) apre la "
                "finestra «Nuova SMO» già compilata con P/N, OP e il testo dell'anomalia come motivazione: scegli cosa va "
                "modificato (sotto «Programma» i programmi già usati sul P/N), cosa cambiare, chi esegue (elenco con la "
                "ricerca per nome: sono le persone dei ruoli della casella Esecutore delle Impostazioni SMO, link «Cambia "
                "in Impostazioni SMO» per chi le gestisce), la priorità (con la scadenza proposta), il metodo di controllo e, "
                "se vale per altre anomalie aperte dello stesso OP, spuntale in «Vale anche per» («Tutte le aperte dell'OP» le "
                "prende tutte; con più di 6 anomalie l'elenco si apre con «Scegli una per una», e accanto c'è sempre per "
                "quante anomalie vale la SMO). Se sull'OP c'è già una SMO aperta per la stessa modifica, «SMO già aperte su questo OP» › "
                "«Collega» aggiunge l'anomalia a quella invece di crearne un'altra. «Salva in bozza» la lascia "
                "da firmare; «Crea e firma» apre la scheda SMO per la firma con il tuo timbro, che la manda all'esecutore. "
                "Il pulsante è attivo solo per chi ricopre un ruolo della casella Redattore (Impostazioni SMO).",
                "Le SMO dell'anomalia compaiono nel blocco «Capocommessa» con numero, stato e percorso (Emessa, Eseguita, "
                "Verificata CQU), e come etichetta nell'elenco. Quando il CQU la chiude conforme, negli esiti dell'anomalia "
                "si registra da sola l'azione effettuata («Modifica … · SMO-…»), ricevi la notifica «SMO chiusa: anomalia "
                "da chiudere» e compare «SMO chiusa conforme dal CQU: puoi chiudere l'anomalia». L'anomalia non si chiude "
                "da sola: la chiudi tu con «Chiudi l'anomalia».",
                "Se servono, carica documenti o foto in «Allegati della decisione» (trascina, «sfoglia» oppure clicca nel riquadro e premi Ctrl+V), anche la mail "
                "salvata (.msg o .eml): restano separati dagli allegati della segnalazione e da quelli della qualità.",
                "Scegli l'«Avanzamento» e, sotto, «Poi passa a»: un pulsante per chi prende l'anomalia dopo la tua "
                "decisione («Capocommessa», «CAR dell'OP», «Controllore», «Qualità», «Altra persona…») oppure "
                "«Chiudi l'anomalia» / «Segnala e chiudi l'anomalia». Il pulsante proposto è già acceso («Azione di "
                "recupero» propone il CAR dell'OP); un secondo clic lo spegne e decide la tabella «Chi ha in carico». "
                "Chi scegli riceve notifica e mail; la qualità resta informata dal riepilogo delle modifiche. "
                "Con «In attesa di ulteriori informazioni» il capocommessa deve scegliere a chi le chiede: senza una scelta "
                "la decisione non si salva («Capocommessa» = resta a te). Non serve se c'è già una domanda aperta.",
                "Scrivi la «Risposta / note per il reparto». Il «Numero RDC» lo scrive la qualità.",
                "Un riquadro dice cosa succede al salvataggio: «si chiude», «passa a …» o «resta in attesa "
                "della risposta».",
                "Premi «Salva» (Ctrl+S) oppure «Salva e prossima» per passare subito alla successiva.",
            ]),
            ("ul", [
                "Chiusura automatica: dopo «Segnalato al cliente» / «Segnalato al terzista» l'anomalia resta aperta e "
                "aspetta la risposta, anche con il numero RDC: la chiude «Registra risposta…» (o «Chiudi l'anomalia» a "
                "mano, quando non serve aspettare). Con «Aprire RDC» senza segnalazioni si chiude quando la qualità "
                "scrive il numero RDC. Una richiesta di informazioni aperta, un compito aperto o «In attesa di "
                "ulteriori informazioni» la tengono aperta. Senza spunte chiudono «Accetto lo stato», «Apertura ORE/RIPI» e «Accettato con riserva…», se "
                "in Configurazione «Il capocommessa può chiudere le anomalie» è acceso (di serie); con lo stesso "
                "interruttore in «Poi passa a» ci sono «Chiudi l'anomalia» e, con «Segnalare al cliente» o «Segnala a "
                "terzista» spuntati, «Segnala e chiudi l'anomalia» (registra la segnalazione come fatta e chiude in un "
                "solo salvataggio). Spento, chiude solo la qualità.",
                "«Chiudi l'anomalia» con una nota chiede lo stato di avanzamento: non si chiude «In attesa». Quando "
                "l'anomalia si chiude, le richieste di informazioni ancora aperte si chiudono con lei; se lo stato era "
                "«In attesa» riprende l'ultima decisione presa.",
                "Dopo «Segnalato» compare, in cima al blocco, la riga «In attesa della risposta del cliente» (o del "
                "terzista): lo stato passa da solo a «In attesa risposta cliente/terzista», l'anomalia resta in carico a "
                "chi ha fatto la segnalazione e le note già scritte restano ferme in «Note già inviate». In «attesa "
                "entro» indica la data in cui ti aspetti la risposta: passata quella, chi ha segnalato riceve un "
                "promemoria al giorno e la riga diventa «in ritardo».",
                "Quando la risposta arriva premi «Registra risposta…»: scrivi cosa hanno risposto, scegli l'esito "
                "(«Accetta così com'è», «Chiede una rilavorazione», «Non accetta: scarto», «Chiede altre informazioni», "
                "«Altro») e come prosegue. «Chiudi l'anomalia» la chiude subito; «Affida il passo successivo» chiede "
                "chi, entro quando e cosa deve fare: quella persona riceve notifica e mail e l'anomalia è in carico a "
                "lei («Tocca a …»). Senza una delle due scelte la risposta non si registra.",
                "Nelle finestre «Registra risposta…» e «Segna fatto…» c'è il campo «Allegati» (trascina i file nel riquadro, Ctrl+V oppure «Scegli file…»): la mail del cliente (.msg, .eml), foto, PDF, "
                "report. I file finiscono fra gli allegati dell'anomalia; chi ha un compito può allegare anche se non "
                "modifica l'OP.",
                "Chi ha il compito, a lavoro finito, preme «Segna fatto…» e scrive cosa è stato fatto: l'anomalia "
                "torna a chi gliel'ha affidato, che la chiude oppure usa «Affida un altro passo…». Un compito oltre la "
                "scadenza manda un sollecito al giorno.",
                "«Chiedi informazioni…» apre la Conversazione su «Domanda»: il capocommessa e il controllore "
                "possono chiedere alla qualità, e fra loro, come la qualità chiede a loro. Si può indicare «entro "
                "il». Quando rispondono l'anomalia torna a te con «Risposta di …»: «Ho letto» la "
                "toglie da quelle in carico per questo motivo.",
                "Se la qualità ti chiede informazioni, in cima al blocco del capocommessa compare «Domanda aperta a "
                "te»: premi «Rispondi», scrivi nella Conversazione "
                "e «Invia risposta»; la richiesta si chiude e l'anomalia torna alla qualità.",
                "Il referente RDC può ancora rispondere con lo stato «In attesa di ulteriori informazioni»: le spunte "
                "restano, l'anomalia torna in carico al capocommessa e quando lui sceglie un altro stato torna alla "
                "qualità.",
                "Se scrivi qualcosa nelle note, l'avanzamento non può restare «In attesa» (tranne con RDC, cliente o "
                "terzista da segnalare); scritta la risposta del cliente o del terzista serve lo stato definitivo.",
                "La pagina del link della mail fa le stesse cose: stesse scelte di «Nuovo avanzamento» (Configurazione → "
                "«Scelte Avanzamento»), flag (anche «Segnala a CAR» con «A quale CAR?» e «Pezzi precedenti al "
                "benestare»), «Segnalato…», "
                "risposta alle richieste della qualità, note ferme in attesa di risposta, «Chiudi l'anomalia» se "
                "permesso e allegati della decisione (anche .msg ed .eml); la decisione qualità si vede in sola lettura.",
                "Un'anomalia chiusa si riapre con «Riapri anomalia» nel riquadro verde in alto: il pulsante c'è per il "
                "capocommessa, il CAR, il controllore che l'ha segnalata e chi può modificare l'OP. Torna aperta e "
                "«In attesa»; la riapertura resta nella «Cronologia azioni».",
                "Per correggere un'anomalia chiusa senza riaprirla c'è «✎ Correggi (resta chiusa)» nello stesso riquadro: "
                "il controllore (chi l'ha inserita o ha fatto il controllo) corregge il testo della segnalazione, il "
                "capocommessa le note; serve il motivo. L'anomalia resta chiusa e nella «Cronologia azioni» restano "
                "prima → dopo, chi e il motivo. Gli allegati si aggiungono dal riquadro «Allegati».",
                "«Elimina» e «✂ Taglia» nella card «Segnalazione»: «Elimina» c'è solo per chi ha inserito l'anomalia, "
                "«Taglia» anche per chi può modificare l'OP. «Taglia» sposta l'anomalia su un altro S/N dello stesso OP "
                "o su un altro OP (scrivi OP e S/N; i S/N noti dell'OP vengono proposti). Su un altro OP "
                "il suo capocommessa la trova nel riepilogo delle modifiche. Entrambe le azioni si può solo finché nessuno ci ha lavorato: niente decisione del capocommessa, niente presa in carico dal link della mail, niente risposte del cliente o azioni registrate; "
                "lo spostamento resta nella «Cronologia azioni».",
                "«Modifica OP» nella scheda dell'OP in cima alla colonna Anomalie, accanto a «Clona»: c'è per gli OP "
                "creati dal portale («+ Nuovo OP»), non per quelli che arrivano dal gestionale. Lo vedono il "
                "controllore che ha creato l'OP, il capocommessa dell'OP (anche quello affidato con «Cambia "
                "capocommessa») e chi ha i permessi in Configurazione liste (chi la gestisce e gli «Utenti extra "
                "autorizzati modifica»). Corregge il numero (causale, anno, numero), P/N, fase, capocommessa, CAR, note "
                "e «Collaudo di benestare»; il «Motivo della modifica» è obbligatorio. Se il numero non segue lo schema "
                "(es. «OP/2026/1729/2026/AW5025») la finestra lo segnala e propone causale, anno e numero letti dal "
                "titolo. Con il numero nuovo passano anomalie, controlli, incarichi, link delle mail e cronologia; "
                "un numero già usato da un altro OP viene rifiutato. Se sono proprio anomalie finite sull'OP sbagliato "
                "usa «✂ Taglia». La modifica (prima → dopo e motivo) resta nella «Cronologia azioni» dell'OP.",
                "«Applica la stessa decisione anche a» copia la decisione (avanzamento, RDC, cliente, note) su altre "
                "anomalie aperte: «Solo questa» (di serie), «Stesso blocco di seriali», «Tutte le aperte dell'OP» o "
                "«Scelte a mano» (spunte raggruppate per S/N, con «Tutte» e «Nessuna»; ogni riga porta lo stato e le etichette RDC, cliente, terzista e qualità). Le anomalie già decise restano "
                "fuori, a meno di spuntare «Includi anche le … già decise». Al salvataggio un riepilogo mostra ogni "
                "anomalia con lo stato attuale e quello nuovo e quali si chiuderanno: «Conferma e salva» le salva tutte. "
                "Quelle in «Azione di recupero» senza azione effettuata ricevono la decisione ma restano aperte.",
                "Se cambi anomalia o OP senza salvare, la pagina chiede se salvare, scartare o restare.",
                "Puoi aggiungere allegati anche qui (trascina, sfoglia o Ctrl+V) e correggere il testo con «Modifica testo».",
                "Un clic su una foto la ingrandisce; le frecce (anche ← e → da tastiera) scorrono le foto e, dopo l'ultima, "
                "passano alla prima foto dell'anomalia successiva dell'elenco a video (prima della prima, all'ultima foto "
                "della precedente), saltando quelle senza foto. Il dettaglio dietro segue l'anomalia che stai guardando: "
                "chiusa la foto con «Chiudi» o Esc, decidi lì. Se hai modifiche non salvate, la foto si chiude e la pagina "
                "chiede prima se salvare.",
                "«Elimina» e poi «Conferma» sotto un allegato lo toglie senza cancellarlo: resta in «Allegati tolti», "
                "sotto la griglia, e «Ripristina» lo rimette. Caricare un file nuovo non sostituisce quelli già presenti.",
                "«Cronologia azioni», in fondo al dettaglio, mostra chi ha fatto cosa sull'OP, dal portale e dalla mail.",
            ]),
            ("p", "Dopo il salvataggio parte da sola la mail di riepilogo al segnalante, al capocommessa, al CAR e alla "
                  "lista configurata, con tutte le decisioni prese sull'OP; le anomalie con RDC o da segnalare al cliente "
                  "sono evidenziate in cima. Parte quando sull'OP non salvi niente per 5 minuti (ogni salvataggio fa "
                  "ripartire l'attesa), così chi decide una alla volta manda una mail sola. In cima al dettaglio la "
                  "barra «N decisioni in attesa di invio · il riepilogo parte fra … min» lo ricorda: «Invia ora» lo "
                  "manda subito. Dal link della mail invece le decisioni partono alla conferma."),
        ],
    },
    {
        "id": "qualita",
        "titolo": "Decisione qualità",
        "blocchi": [
            ("p", "Dopo la decisione del capocommessa l'anomalia passa alla qualità: le persone della lista «Qualità "
                  "(referenti RDC / segnalazione cliente)» di Configurazione. La trovano in «In carico a me»."),
            ("passi", [
                "Nel blocco «Decisione qualità» scrivi il «Numero RDC» (c'è solo con «Aprire RDC»).",
                "Scegli l'«Avanzamento qualità» (lista di Configurazione, di serie «In attesa» e «In attesa "
                "chiarimenti»; «— nessuno stato —» lascia vuoto) e scrivi le «Note della qualità».",
                "Se il capocommessa non ha fatto la segnalazione, spunta tu «Segnalato al cliente» / «Segnalato al "
                "terzista».",
                "Carica gli allegati della qualità (anche mail .msg ed .eml): trascinali nel riquadro, «sfoglia» oppure "
                "clicca nel riquadro e premi Ctrl+V.",
                "«Salva» registra la decisione; «Chiudi l'anomalia» la chiude subito.",
                "Più anomalie insieme: in «Applica anche a» scegli «Stesso S/N», «Tutte le aperte dell'OP» o «Scelte a "
                "mano». Con «Aprire RDC» scegli anche se applicare «Tutta la decisione» o «Solo il numero RDC». Prima di "
                "salvare un riepilogo mostra ogni anomalia, il numero RDC che riceve e quali si chiudono.",
            ]),
            ("ul", [
                "Nel salvataggio su più anomalie il numero RDC va solo a quelle con «Aprire RDC»; quelle già gestite dalla "
                "qualità, o con un altro numero, restano fuori finché non spunti «Includi anche…». I campi lasciati "
                "vuoti non cancellano quello che le altre hanno già.",
                "Dopo «Segnalato» l'anomalia aspetta la risposta del cliente (o del terzista) anche se scrivi il "
                "numero RDC: resta aperta, in carico a chi ha segnalato, finché non usi «Registra risposta…» nel blocco "
                "del capocommessa (esito, poi «Chiudi l'anomalia» oppure «Affida il passo successivo» a una persona con "
                "scadenza). Se non serve aspettare, «Chiudi l'anomalia» la chiude sul momento. Con «Aprire RDC» senza "
                "segnalazioni il numero RDC chiude come prima; la pagina avvisa «Al salvataggio l'anomalia si chiude».",
                "«Richiedi info aggiuntive…» apre la Conversazione su «Domanda»: scegli capocommessa e/o controllore, "
                "scrivi cosa serve e, se vuoi, «entro il». La mail porta la domanda nell'oggetto e nel titolo, chi chiede, entro quando e i "
                "dati dell'anomalia (P/N, S/N, misure fuori tolleranza, dove sono i pezzi), con il link per rispondere "
                "senza accesso. L'avanzamento qualità diventa «In attesa chiarimenti» e l'anomalia è in carico a loro "
                "finché non rispondono. La notifica nel portale arriva subito; la mail parte 10 minuti dopo l'ultima "
                "domanda sull'OP, una sola per persona con tutte le domande, e si risponde a tutte nella stessa "
                "pagina. Non ci sono solleciti automatici: la data «entro il» resta come promemoria. La risposta torna a te con notifica e mail e l'anomalia ricompare fra le "
                "tue con «Risposta di …». Anche capocommessa e controllore possono chiedere a te: la "
                "richiesta compare in cima con «Rispondi».",
                "La decisione qualità entra nel riepilogo delle modifiche dell'OP.",
            ]),
        ],
    },
    {
        "id": "tempi",
        "titolo": "Tempi ed esiti: risposta del cliente e azione effettuata",
        "blocchi": [
            ("p", "Nel dettaglio dell'anomalia, sotto la decisione, il riquadro «Tempi ed esiti» mostra da quanto "
                  "tempo è aperta e quanto hanno richiesto le fasi, in ore lavorate: contano solo le ore dentro "
                  "l'orario di lavoro (di serie 08:00–18:00) dei giorni lavorativi; sabati, domeniche, festivi "
                  "nazionali, notti e ore fuori orario non contano. Da un giorno in su si vedono anche i giorni "
                  "lavorativi (1 giorno = 10 ore con l'orario di serie), per esempio «24 h · 2,4 gg». Un tempo «in "
                  "corso» è ancora aperto; in rosso se ha superato l'obiettivo."),
            ("def", [
                ("Risposta del capocommessa", "dalla mail del controllo (o dalla creazione, se l'anomalia è nata fuori "
                 "da un controllo) alla prima decisione."),
                ("Attesa del cliente", "da quando l'anomalia è «In attesa risposta cliente» a quando registri la "
                 "risposta o cambi lo stato."),
                ("Esecuzione dell'azione", "dalla decisione «Azione di recupero» all'azione effettuata."),
                ("Risoluzione", "dalla creazione alla chiusura (dopo una riapertura conta l'ultima chiusura)."),
            ]),
            ("passi", [
                "Risposta del cliente o del terzista: si registra con «Registra risposta…» nel blocco del capocommessa "
                "(capocommessa dell'OP o qualità), con l'esito e il passo successivo. Qui restano le risposte "
                "registrate, con chi e quando.",
                "Azione effettuata: con la decisione «Azione di recupero» il riquadro è già aperto; per le altre "
                "anomalie aperte usa «+ Registra un'azione effettuata». Scegli l'azione (Rilavorato, Riparato, "
                "Scartato, Reso al fornitore, Accettato in deroga), scrivi le note, allega foto o documenti.",
                "Lascia «Chiudi l'anomalia» spuntato per chiuderla con l'azione. Dopo una rilavorazione o riparazione "
                "per chiudere serve anche «Pezzo riverificato conforme».",
                "Premi «Registra e chiudi» (o «Registra azione» se non la chiudi). L'azione e la chiusura arrivano "
                "nella mail di riepilogo dell'OP («Aggiornamento anomalie»), che segna le anomalie chiuse.",
            ]),
            ("ul", [
                "Se la prima decisione è «Azione di recupero», l'anomalia non si chiude dalla decisione (né dal link "
                "della mail, né con «Chiudi l'anomalia» nello stesso salvataggio) finché non registri l'azione "
                "effettuata; aprire un RDC resta possibile.",
                "Registrano risposta e azione il capocommessa, il CAR, il controllore che ha segnalato e chi può "
                "modificare l'OP.",
                "Gli allegati finiscono anche tra gli allegati dell'anomalia; mail e testi si scaricano, non si aprono "
                "nel browser.",
                "Risposte e azioni compaiono nella «Cronologia azioni».",
            ]),
        ],
    },
    {
        "id": "mail",
        "titolo": "Decidere dal link della mail",
        "blocchi": [
            ("p", "Il link della mail apre una pagina che non chiede il login: il link stesso è l'autorizzazione, "
                  "quindi non va inoltrato."),
            ("passi", [
                "Apri il link: in cima le anomalie della mail («Da decidere»), sotto le altre ancora aperte sull'OP.",
                "Espandi un'anomalia per vedere descrizione, foto e allegati. «Espandi tutte» le apre tutte.",
                "Nella «Decisione su questa anomalia» scegli «Aprire RDC?», «Segnalare a cliente?», il «Nuovo avanzamento» "
                "e scrivi la risposta. «Segnalare a cliente?» spunta anche «Aprire RDC?» (si può togliere). «Chiudere? "
                "(automatico)» si calcola da solo. Le scelte di «Nuovo avanzamento» sono le stesse di Gestione "
                "anomalie (Configurazione → «Scelte Avanzamento»). Con «Segnala a CAR?» scegli in «A quale CAR?» fra "
                "il CAR dell'OP e i capi reparto: la mail parte solo ai CAR aggiunti ora. C'è anche «Pezzi precedenti "
                "al benestare». Dove sono i pezzi si indica in Gestione anomalie. Con «In attesa di ulteriori informazioni» "
                "compare «A chi chiedi le informazioni?»: capocommessa, CAR dell'OP, controllore o qualità (per un'altra "
                "persona usa Gestione anomalie); senza la scelta la decisione non si salva.",
                "Per dare la stessa decisione ad altre anomalie scegli in «Applica la stessa decisione anche a» lo stesso "
                "blocco, tutte le aperte della pagina o quelle scelte a mano, poi «Salva»: un riepilogo le mostra tutte "
                "prima di confermare; avanzamento, RDC, cliente e note vengono copiati, come in Gestione anomalie.",
                "Premi «Conferma e invia aggiornamenti», controlla il riepilogo e conferma con «Conferma e invia».",
            ]),
            ("ul", [
                "Cambiano solo le anomalie che hai toccato: le altre restano com'erano.",
                "Dopo la conferma il link non si può più usare per un'altra decisione.",
                "Il link vale una settimana. Quando per lo stesso OP ti arriva una mail nuova, il link della mail "
                "precedente non usato smette di valere: usa sempre l'ultima mail.",
                "Foto e PDF si aprono nel browser; gli altri file si scaricano.",
            ]),
        ],
    },
    {
        "id": "avvisi",
        "titolo": "Mail, notifiche e promemoria automatici",
        "blocchi": [
            ("def", [
                ("Mail del controllo", "al capocommessa con il link di decisione, il CAR in copia (per i collaudi di "
                 "benestare il contrario)."),
                ("Riepilogo dopo una decisione", "al segnalante, al capocommessa, al CAR e alla lista configurata, dopo 5 "
                 "minuti senza salvataggi sull'OP (configurabile) oppure subito con «Invia ora». RDC e segnalazioni al "
                 "cliente vanno anche al destinatario dedicato."),
                ("Decisioni all'operatore", "chi ha segnalato riceve una mail con la decisione e una notifica nel portale "
                 "che apre l'OP."),
                ("Anomalie affidate", "chi riceve un'anomalia ha subito la notifica; la mail parte dopo 10 minuti senza "
                 "altre affidate ed è una sola per persona e OP."),
                ("Messaggi della conversazione", "a chi è citato con «@nome» e a chi ha l'anomalia in carico; se è chiusa, al "
                 "capocommessa, a chi l'ha segnalata e a chi l'ha chiusa. Accanto a «Invia» leggi a chi arriva: una mail sola "
                 "per OP, 10 minuti dopo l'ultimo messaggio, insieme alle anomalie affidate; i messaggi già letti non partono. «Rispondi» apre la conversazione senza accesso. Chi è citato riceve anche la notifica nel portale, pure se le ha spente nelle sue preferenze."),
                ("Richieste di informazioni e compiti", "mail subito a chi deve rispondere o fare il compito, e a chi ha "
                 "chiesto quando arriva la risposta o il compito è fatto."),
                ("Solleciti", "per richieste, compiti e risposte di cliente o terzista oltre la data: uno al giorno, dal "
                 "lunedì al venerdì nell'orario di lavoro impostato in Configurazione → Notifiche."),
                ("Promemoria", "a capocommessa e CAR, nella dashboard, per gli OP con anomalie «In attesa»; si chiudono da "
                 "soli quando l'OP è stato gestito."),
                ("Resoconto giornaliero", "nei giorni lavorativi, se attivato dagli amministratori."),
            ]),
            ("p", "La mail del controllo e il riepilogo hanno il pulsante «Apri nel portale» («Apri l'OP nel portale» "
                  "nel riepilogo): apre l'OP direttamente in Gestione anomalie, senza la pagina pubblica del link. Dai PC "
                  "aziendali entri in automatico con l'utente Windows; da telefono o fuori rete si apre il login e, dopo "
                  "l'accesso, arrivi comunque all'OP. Il pulsante non contiene credenziali: inoltrare la mail non dà "
                  "accesso a nessuno."),
            ("p", "Il riepilogo delle modifiche ha sempre lo stesso oggetto per l'OP («P/N … · OP … — Riepilogo "
                  "anomalie»): in Outlook i riepiloghi dello stesso OP stanno in una conversazione sola e la prima "
                  "riga dice cosa c'è (da aprire RDC, da segnalare al cliente, modifiche, chiuse). Non ricevi il "
                  "riepilogo delle modifiche fatte solo da te."),
            ("p", "«Non voglio più aggiornamenti su questo OP», in fondo alla mail di decisione e al riepilogo, apre "
                  "la pagina «Aggiornamenti per OP» con il tuo accesso: confermi lì e vale solo per te e solo per "
                  "quell'OP. Non ricevi più copia della mail di decisione, riepilogo, decisioni, OP completato e "
                  "resoconto giornaliero. Continuano ad arrivare la mail con il link di decisione se sei tu a dover "
                  "decidere, «Segnala a CAR», le mail su RDC e segnalazione cliente se sei nella lista dedicata e le "
                  "notifiche nel portale. «Riattiva» nella stessa pagina (dal Menu Anomalie, «Aggiornamenti per OP») "
                  "annulla la scelta."),
            ("p", "Le mail inviate dal modulo sono registrate e si possono rispedire dalla configurazione (Log attività). "
                  "Compaiono anche in Automazioni → «Mail inviate» (tipo «Anomalie · …», richiesta «OP #…»), insieme alle "
                  "altre mail del portale."),
        ],
    },
    {
        "id": "statistiche",
        "titolo": "Statistiche ed estrazioni",
        "blocchi": [
            ("passi", [
                "Imposta i filtri: periodo di creazione, avanzamento, nominativo OP, stato, RDC, segnalazione cliente e "
                "ricerca libera (seriale, descrizione, OP, RDC).",
                "Premi «Aggiorna»; «Azzera filtri» li toglie.",
                "Leggi i KPI in alto e le tabelle per avanzamento, per mese, per difetto, origine e decisione, e i top OP. "
                "Numeri, tabelle e ricerca contano solo le anomalie degli OP che vedi nell'elenco: con visibilità "
                "«assegnati» quelli in cui sei capocommessa o CAR, con «proprie anomalie» quelli su cui ne hai aperta una.",
                "In «Ricerca dettaglio» scorri le anomalie (25 per pagina) e scarica tutto con «Esporta CSV»: l'export "
                "rispetta i filtri ed è registrato.",
                "«Tempi di risposta e risoluzione»: mediana e media dei tempi conclusi, quanti sono ancora in corso, "
                "la percentuale entro l'obiettivo e le anomalie aperte oltre l'obiettivo, più le mediane per "
                "capocommessa. Tutto in ore lavorate (con i giorni lavorativi accanto) e con gli stessi filtri "
                "della pagina.",
            ]),
        ],
    },
    {
        "id": "configurazione",
        "titolo": "Configurazione (amministratori)",
        "blocchi": [
            ("def", [
                ("Riepilogo", "la distribuzione delle anomalie per avanzamento."),
                ("Configurazione", "logo del menu, modello del Report OP, liste (avanzamenti, stati superficie, causali, "
                 "destinatari), composizione di capicommessa e CAR dai ruoli operativi dell'Anagrafica (solo assegnazioni in corso e "
                 "dipendenti attivi: chi ha cambiato ruolo o ha lasciato l'azienda non compare)."),
                ("Notifiche", "tutte le mail del modulo in un posto: quando partono, chi le riceve, se sono attive "
                 "e l'ultimo invio. Qui si cambiano le liste di destinatari fissi (riepilogo modifiche, RDC / "
                 "segnalazione cliente, supervisori), l'indirizzo della mail «nuova anomalia fuori da un controllo», "
                 "gli interruttori e gli orari. È la stessa vista di Automazioni → Notifiche di sistema: quello che "
                 "cambi in una pagina lo trovi già cambiato nell'altra. In «Orari e soglie» ci sono anche «Riepilogo "
                 "decisioni: invio dopo minuti di pausa» (di serie 5) e gli "
                 "obiettivi dei tempi: «Tempi: obiettivo prima decisione» (di serie 2 giorni lavorativi) e «Tempi: "
                 "obiettivo chiusura» (di serie 10), più l'orario di lavoro con cui si contano le ore: «Tempi: "
                 "orario di lavoro, dalle ore» (di serie 8) e «alle ore» (di serie 18)."),
                ("Campi del blocco del controllore", "in cima alla scheda Configurazione: per ogni parte nuova di "
                 "«Apertura segnalazione» («Dove sono i pezzi?», simboli, «Che cosa hai trovato?» e i tre casi, riquadro "
                 "«Dal report ZEISS», riferimento, tipo di difetto, «Copia nella descrizione») scegli «Visibile: Sempre», "
                 "«Mai» o «Solo se…». In cima, «Chi fa cosa: gruppi di controllori» (di serie «Controllo CMM» e «Controllo "
                 "visivo», se ne aggiungono altri) mette ogni controllore nel suo gruppo. Con «Solo se…» compili una o più "
                 "condizioni: gruppi di controllori, persone, ruoli operativi, parole "
                 "contenute nella fase del controllo (es. CMM), tipo di difetto dell'anomalia (scelto o proposto). Devono "
                 "valere tutte quelle compilate; dentro ognuna basta una voce. A destra l'«Anteprima dal vivo» mostra la scheda "
                 "come la vedrebbe un controllore («Vedi come»: persona, fase del controllo, tipo di difetto) mentre cambi "
                 "le regole, anche prima di salvarle; passando su una regola si evidenzia la sua parte e sotto c'è "
                 "l'elenco delle parti nascoste. «Salva campi» vale subito: il controllore "
                 "ricarica la pagina. Nascondere una parte non cancella i dati già inseriti."),
                ("Qualità", "catalogo dei tipi difetto e chi ha in carico l'anomalia in ogni momento."),
                ("Permessi", "ruoli operativi (sola lettura, dall'Anagrafica) e regole di accesso per ruolo e per "
                 "singolo utente."),
                ("Record", "le ultime anomalie registrate, con ricerca."),
                ("Log attività", "audit del modulo e registro delle mail inviate, con «Reinvia»."),
            ]),
            ("nota", "Le automazioni di promemoria (difetto ricorrente, RDC senza numero, digest settimanale, OP completato) "
                     "sono spente di default: si accendono dalla scheda Notifiche."),
        ],
    },
    {
        "id": "faq",
        "titolo": "Domande frequenti",
        "blocchi": [
            ("def", [
                ("Non trovo l'OP.", "Cercalo per P/N o capocommessa. Se non esiste, crealo con «+ Nuovo OP» in Apertura "
                 "Segnalazione: compare negli elenchi dopo che hai salvato il primo blocco."),
                ("Ho salvato un blocco con un errore.", "«Modifica o aggiungi anomalie» lo riapre finché il capocommessa non "
                 "ha deciso."),
                ("Il capocommessa non ha ricevuto la mail.", "Controlla nel riepilogo del controllo a chi è andata; gli "
                 "amministratori la vedono e la possono reinviare da Configurazione → Log attività."),
                ("Vedo i campi della decisione grigi.", "Non sei capocommessa o CAR dell'OP e l'ambito di «modificare» "
                 "del tuo ruolo non lo copre: chiedilo a un amministratore."),
                ("Non vedo un OP.", "Vedi solo gli OP che ti riguardano (capocommessa, CAR, anomalie aperte da te o dal "
                 "tuo team). Controlla anche il filtro: «Con aperte» nasconde gli OP con sole anomalie chiuse, «Tutti» "
                 "li mostra."),
                ("Il link della mail dice che è scaduto o già usato.", "Apri l'OP dal portale in Gestione anomalie."),
                ("Il link della mail dice «Link non più valido».", "È arrivata una mail più recente per lo stesso OP: "
                 "usa il link di quella, oppure apri l'OP dal portale."),
                ("Non riesco a chiudere un'anomalia in «Azione di recupero».", "Va registrata prima l'azione "
                 "effettuata in «Tempi ed esiti»: con «Chiudi l'anomalia» la chiude direttamente."),
            ]),
        ],
    },
]

# Pagina del modulo -> paragrafo della guida aperto dal pulsante «?».
PAGINE = {
    "anomalie_menu": "menu",
    "apertura_segnalazione": "controllo",
    "gestione_anomalie_page": "gestione",
    "anomalie_statistiche_page": "statistiche",
    "anomalie_configurazione_page": "configurazione",
    "anomalie_mail_action": "mail",
    "anomalie_op_silenzia": "avvisi",
}

_SEZIONI_PER_ID = {sezione["id"]: sezione for sezione in SEZIONI}


def sezione(sezione_id: str) -> dict | None:
    return _SEZIONI_PER_ID.get(sezione_id)


def con_guida(view_func):
    """La view risponde con la guida a ``?guida=1`` (pagina) o ``?guida=pdf``.

    Si mette sotto i decoratori di accesso della view: la guida ha quindi gli
    stessi permessi della pagina da cui la si apre e non serve nessuna rotta
    (ne' binding ACL) nuova.
    """
    from functools import wraps

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        formato = str(request.GET.get("guida") or "").strip().lower()
        if request.method == "GET" and (formato in ("1", "pdf") or formato in _guide_ruoli()):
            return guida_response(request, formato)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _guide_ruoli() -> dict:
    from anomalie.guida_ruoli import GUIDE_RUOLI

    return GUIDE_RUOLI


def guida_response(request, formato: str) -> HttpResponse:
    """Guida completa (``?guida=1`` / ``?guida=pdf``) o guida rapida per ruolo
    (``?guida=controllore`` / ``?guida=pdf&per=controllore``, vedi ``guida_ruoli``)."""
    ruoli = _guide_ruoli()
    per = formato if formato in ruoli else str(request.GET.get("per") or "").strip().lower()
    guida_ruolo = ruoli.get(per)
    titolo = guida_ruolo["titolo"] if guida_ruolo else DOC_TITOLO
    sezioni = guida_ruolo["sezioni"] if guida_ruolo else SEZIONI
    if formato == "pdf":
        from core.guida_pdf import render_guida_pdf

        autore = (request.user.get_full_name() or request.user.get_username() or "").strip()
        pdf = render_guida_pdf(
            titolo=titolo,
            sottotitolo=guida_ruolo["sottotitolo"] if guida_ruolo else DOC_SOTTOTITOLO,
            sezioni=sezioni,
            generato_da=autore,
            generato_il=timezone.localdate().strftime("%d-%m-%Y"),
        )
        nome = guida_ruolo["file"] if guida_ruolo else "Guida_Gestione_Anomalie.pdf"
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{nome}"'
        return response
    return render(
        request,
        "anomalie/pages/guida.html",
        {
            "page_title": titolo if guida_ruolo else f"Guida · {titolo}",
            "doc_titolo": titolo,
            "sezioni": sezioni,
            "torna_url": request.path,
            "guida_per": per if guida_ruolo else "",
            "guide_ruoli": [{"chiave": k, "etichetta": g["etichetta"]} for k, g in ruoli.items()],
        },
    )
