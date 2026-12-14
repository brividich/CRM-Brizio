"""Guida d'uso del modulo KICK-OFF (pulsante «? Guida» in testa alle pagine).

Guida completa: stessa forma della guida del modulo Anomalie. Le guide rapide per
ruolo stanno in ``tasks/guida_ruoli.py``. Si apre su ``/tasks/guida/``; ``?per=<ruolo>``
apre una guida rapida, ``?pdf=1`` (con o senza ``per``) scarica il PDF.

Testo semplice, niente HTML: il template lo mostra con l'autoescape e il PDF lo passa
da ``escape()``. Blocchi di una sezione: ("p", testo) paragrafo, ("passi", [voci])
passi numerati, ("ul", [voci]) elenco, ("nota", testo) riquadro di attenzione,
("def", [(termine, spiegazione)]) definizioni, ("img", (percorso static, didascalia)).
Le immagini sono in ``tasks/static/tasks/guida/`` e mostrano dati di esempio.
Le etichette citate sono quelle visibili nelle pagine: se ne cambia una, va
aggiornata anche qui. Il testo alimenta anche l'assistente AI del portale.
"""
from __future__ import annotations

DOC_TITOLO = "KICK-OFF"
DOC_SOTTOTITOLO = "Guida completa del modulo nel portale NOVICROM HUB"

_IMG = "tasks/guida/"

SEZIONI: list[dict] = [
    {
        "id": "scopo",
        "titolo": "A cosa serve il KICK-OFF",
        "blocchi": [
            ("p", "Il modulo KICK-OFF segue una commessa dall'avvio all'esecuzione: la scheda di commessa con "
                  "il documento VRF, il team, le attività pianificate sul Gantt e gli incontri con il loro esito."),
            ("def", [
                ("Commessa (kickoff)", "la scheda con oggetto «Cliente · P/N rev. · Descrizione pezzo», team, attività, fase e VRF. Il catalogo delle nuove industrializzazioni."),
                ("Scheda VRF", "il modulo MOD.073 «Scheda valutazione rischi e fornitura»: 9 rischi con probabilità, gravità e Totale Rischio."),
                ("Attività", "lavoro pianificato con data inizio, data fine, responsabile e avanzamento. Compare sul Gantt."),
                ("Incontro", "riunione di commessa: convocazione, conduzione, esito e minuta."),
                ("Attività d'incontro", "impegno deciso in un incontro: chi fa cosa entro quando."),
                ("Problema", "criticità emersa in un incontro, seguita finché non è risolta."),
                ("Decisione", "scelta presa in un incontro, conservata nel registro decisioni della commessa."),
            ]),
            ("p", "In alto, le voci del modulo: «Dashboard» (il tuo quadro; da qui «Calendario incontri»), «Le mie attività», «Le mie commesse», "
                  "«Da gestire» (cosa richiede intervento), «Kickoff» (l'elenco delle commesse), «Programmi e FAI» (con le schede Programmi, Registro FAI e Report FAI) "
                  "e, per chi le gestisce, «Impostazioni». Elenco kickoff, Le mie commesse e Programmi hanno la stessa barra: una sola ricerca e i filtri rapidi col conteggio. "
                  "Dentro una commessa le schede sono «Panoramica», «Attività», «Incontri», «Piano» e «VRF»."),
            ("nota", "Non vedi un pulsante descritto qui? Dipende dai permessi: vedi «Chi può fare cosa»."),
        ],
    },
    {
        "id": "percorso",
        "titolo": "Il percorso di una commessa",
        "blocchi": [
            ("p", "Il giro completo, dall'inizio alla fine. Ogni passo ha il suo capitolo più avanti."),
            ("passi", [
                "Crea la commessa con «+ Nuovo kickoff»: cliente, P/N e team. Nasce da sola l'incontro 1.",
                "Si apre la convocazione dell'incontro 1: data, luogo, partecipanti e ordine del giorno. Salva e premi «Invia convocazione».",
                "Compila la scheda VRF dalla sezione «Documenti» della commessa (vista «VRF»), oppure carica il file Excel del modulo.",
                "Scrivi il piano nella sezione «Piano», vista «Gantt», con la riga rapida sopra il diagramma.",
                "Il giorno dell'incontro premi «Inizia l'incontro» (o la fase «Durante»); alla fine «Termina l'incontro», registra l'esito, approva la minuta e inviala.",
                "Quando il semaforo di prontezza è verde («Pronto»), porta la commessa «In esecuzione».",
                "Durante il lavoro aggiorna le attività e tieni i successivi incontri: problemi e attività d'incontro aperti tornano da soli nell'ordine del giorno.",
                "A lavoro finito porta la commessa in «Completata».",
            ]),
        ],
    },
    {
        "id": "dashboard",
        "titolo": "Dashboard: il tuo quadro",
        "blocchi": [
            ("p", "«Dashboard» è la pagina «Control room KICK-OFF». Si legge dall'alto verso il basso."),
            ("ul", [
                "I riquadri in alto contano le attività nel tuo perimetro: In scope, In corso, Da fare, Overdue (scadute e ancora aperte), Completate, Annullate.",
                "«Prossimi incontri»: data, commessa e quanto manca.",
                "«Incontri da gestire»: esito mai registrato per un incontro passato, minuta da approvare, problemi rimasti aperti, con il pulsante per farlo subito.",
                "«Le mie attività»: le attività d'incontro e i problemi a tuo nome, scaduti in testa.",
                "«Alert operativi»: attività non assegnate, senza data fine, in scadenza a 7 giorni, ferme da oltre 7 giorni; quante commesse sono Pronte, Quasi pronte, Non pronte.",
                "«Le tue attività»: l'elenco, con «Le mie» o «Tutte» e i filtri «In corso» e «Scadute». Le righe sono le stesse del registro della commessa (stato e scadenza sul posto, nota, «↳ dopo …», menu «⋯»), con la colonna «Commessa», «Raggruppa» per stato o responsabile e le pagine da 40.",
            ]),
            ("img", (_IMG + "dashboard.jpg", "La dashboard del modulo")),
        ],
    },
    {
        "id": "portfolio",
        "titolo": "Kickoff: l'elenco delle commesse",
        "blocchi": [
            ("p", "La voce «Kickoff» apre il «Portfolio kickoff», con tutte le commesse che puoi vedere."),
            ("ul", [
                "Una sola ricerca in alto (nome, P/N, cliente, descrizione pezzo): nell'Elenco filtra le righe mentre scrivi; con Invio vale anche per Board e Timeline.",
                "Filtri rapidi col conteggio: «Tutti», «Bozza», «VRF», «In esecuzione», «Completata» e «Con problemi» (attività o altre voci scadute: problemi aperti, attività d'incontro, sotto-attività).",
                "«Filtri ▾» apre Cliente, Documento VRF (caricato, in attesa, bloccato, da caricare, N/A) e Ordina per (nome, scadenza, avanzamento, criticità): si applicano appena scegli; il numero sul pulsante dice quanti filtri sono attivi, «Togli i filtri» li azzera. Clic sull'intestazione di una colonna per ordinare.",
                "Ogni riga: P/N, nome, cliente, fase, una riga di stato (rossa se ci sono scadute, arancio se non è pronta, verde «In regola» con la prossima scadenza), avanzamento e capocommessa.",
                "«Apri» porta alla commessa; «···» ha Attività, Gantt, Incontri, Documento VRF, «Copia VRF» e «Copia senza P/N». La riga di stato rossa è un link: apre le voci scadute della commessa.",
            ]),
            ("img", (_IMG + "portfolio.jpg", "Il portfolio nella vista Elenco")),
            ("p", "«Vista» cambia il modo di leggere le stesse commesse:"),
            ("def", [
                ("Elenco", "una riga per commessa, la vista predefinita."),
                ("Board", "una colonna per fase: Bozza, VRF, In esecuzione, Completata. Ogni card ha lo schema della riga dell'Elenco (P/N, riga di stato, avanzamento, capocommessa, «···»). Chi può modificare trascina la card, o usa la tendina della fase, per cambiarla."),
                ("Timeline", "una barra per commessa sul calendario, colorata in base alla prontezza, con il segno di oggi."),
            ]),
            ("img", (_IMG + "board.jpg", "La vista Board: le commesse per fase")),
        ],
    },
    {
        "id": "nuovo-kickoff",
        "titolo": "Creare una commessa",
        "blocchi": [
            ("p", "Il KICK-OFF è il catalogo delle nuove commesse e prende il posto della mail che si mandava al team "
                  "prima o dopo l'incontro. Il filo: dati della commessa → scheda VRF (compilata o rimandata) → "
                  "attività e incontro."),
            ("passi", [
                "Premi «+ Nuovo kickoff».",
                "«Di che pezzo si tratta»: «Cliente» è l'unico campo obbligatorio. Aggiungi P/N, «Descrizione pezzo» (il nome del pezzo), revisione e versione. Ogni campo propone i valori già usati negli altri kickoff: scrivi qualche lettera o clicca nel campo e scegli.",
                "«Oggetto» (sotto i campi del pezzo): si compone da solo come «Cliente · P/N rev. X · Descrizione pezzo» (non c'è più il numero «KICK-OFF n»). Scrivilo solo se quella formula non basta.",
                "«Team»: un riquadro per ruolo. Clicca in «Cerca…», scrivi qualche lettera e scegli (frecce e Invio, o un clic); la persona diventa un'etichetta e × la toglie. «+ Io» aggiunge te. Ogni ruolo può avere più persone.",
                "«Preventivo e dati di commessa»: preventivo, Esp, metodo di controllo, note (finiscono anche nella scheda VRF), impatto sulla sicurezza. Tutti facoltativi.",
                "«Cosa serve a questa commessa» (chiuso, facoltativo): tipo di commessa, consegna al cliente e tappe che servono.",
                "A destra il riepilogo segue quello che scrivi: «Anteprima» dell'oggetto, «Per creare il kickoff» (Cliente, Almeno una persona del team) e «Per risultare pronto all'avvio» (Capocommessa, Programmatore). La barra in fondo, sempre in vista, dice cosa manca.",
                "Premi «Crea kickoff e passa alla VRF»: si apre la scheda VRF. La compili («Conferma e genera xlsx») o la rimandi («Prosegui e ricordami VRF»); anche qui i pulsanti restano in vista con il Totale Rischio.",
                "Si apre «Attività e incontro»: attività, incontro e ordine del giorno in una pagina, poi la scelta di quando avvisare.",
            ]),
            ("img", (_IMG + "nuovo_kickoff.jpg", "Il form «Nuovo kickoff»")),
            ("ul", [
                "Basta un referente del team per creare la commessa; per risultare pronta all'avvio servono Capocommessa e Programmatore. Project manager e capocommessa sono un ruolo solo: «Capocommessa».",
                "Revisione e versione valgono solo con un P/N.",
            ]),
            ("nota", "Se P/N, revisione e versione corrispondono a un kickoff che esiste già, non ne nasce uno doppio: il portale lo dice mentre scrivi (riquadro giallo con «Apri il kickoff»; il pulsante diventa «Riapri il kickoff esistente») e, proseguendo, apre quello esistente."),
            ("p", "In alto i tre passi del percorso (Dati commessa e team → Scheda VRF → Attività o incontro): quelli già fatti sono link per tornare indietro."),
        ],
    },
    {
        "id": "come-procedi",
        "titolo": "Attività e incontro",
        "blocchi": [
            ("p", "Dopo la VRF si apre «Attività e incontro»: una pagina sola per scrivere chi fa cosa, convocare l'incontro e comporre l'ordine del giorno. Niente viene salvato o inviato prima di «Conferma»."),
            ("passi", [
                "«Attività»: una riga per attività, con «Responsabile» ed «Entro il» facoltativi. Invio sul titolo aggiunge una riga; «+ Altra attività» fa lo stesso.",
                "Nota: il pulsante con il fumetto apre la nota della riga. Chi riceve l'attività la legge nella mail di assegnazione e nella minuta.",
                "Collegare due attività: trascina l'anello dell'attività che viene dopo sopra quella che viene prima. In alternativa clicca l'anello e poi la riga che viene prima (Esc annulla). Sotto la riga compare «dopo …»; la × toglie il collegamento. È lo stesso legame del Piano.",
                "«All'ODG»: acceso, l'attività entra nell'ordine del giorno dell'incontro, da confermare in riunione; spento, resta una semplice attività.",
                "«Incontro»: «Con incontro» o «Senza incontro». Con l'incontro scegli data (obbligatoria), ora, durata, sala e partecipanti: il team è già dentro e chi riceve un'attività viene convocato da solo.",
                "«Ordine del giorno»: contiene le attività «All'ODG» e le tappe del Percorso già impostate (assegnate, in corso o in ritardo). Le tappe ancora da assegnare sono facoltative: «+ Tappe del Percorso» le aggiunge. Aggiungi altri punti con «Aggiungi punto» o «Carica un modello…», ordinali trascinandoli o con le frecce, toglili con ×.",
                "«Continua: come avvisare»: scegli «Invia subito le attività» (notifica e mail a ogni responsabile, con le note) oppure «Aspetta la minuta dell'incontro» (nessun avviso adesso: le attività partono con la minuta, nella sezione «Attività»). «Chi riceve cosa» mostra, persona per persona, cosa arriva adesso e cosa dopo l'incontro.",
                "«Invia ora la convocazione ai partecipanti» manda subito la convocazione con data, sala e ordine del giorno; senza la spunta la invii dal dettaglio dell'incontro.",
                "«Conferma»: nascono le attività e, se previsto, l'incontro. Con l'incontro si apre il suo dettaglio, altrimenti la Panoramica.",
            ]),
            ("ul", [
                "«Aspetta la minuta» è disponibile solo con un incontro.",
                "Un'attività senza responsabile non avvisa nessuno: si assegna in riunione o dalla scheda.",
                "Persone in copia, partecipanti esterni e invito Outlook si completano da «Modifica incontro».",
                "«Decido dopo» porta alla Panoramica senza salvare; la pagina si riapre all'indirizzo /tasks/projects/<id>/come-procedi/. Per aggiungere attività a un kickoff già avviato c'è «Pianifica più attività» nel menu «Altro» della commessa.",
            ]),
        ],
    },
    {
        "id": "testata-commessa",
        "titolo": "La commessa: testata e sezioni",
        "blocchi": [
            ("p", "Dentro una commessa la parte alta della pagina è sempre la stessa: nome, cliente, P/N e revisione, la fase, la data di consegna (con «a rischio» se un'attività aperta finisce dopo) e i comandi."),
            ("def", [
                ("Pulsante arancione", "una sola azione, quella che serve adesso: «Conduci incontro n. …» se c'è un incontro oggi, «Compila la VRF» se manca, altrimenti il prossimo incontro pianificato o «Nuovo incontro». Dentro un incontro segue la sua fase: «Inizia l'incontro», «Termina l'incontro», «Approva la minuta», «Invia la minuta», «Pianifica il prossimo incontro»."),
                ("+ Attività", "apre il form nel pannello laterale; al salvataggio resti nella pagina."),
                ("Altro", "«Nuovo incontro», «Pianifica più attività», «Modifica kickoff», «Copia kickoff con la VRF», «Copia senza P/N», «Calendario incontri», «Tutti i kickoff». Ogni voce compare solo a chi può usarla."),
            ]),
            ("p", "Sotto la testata ci sono quattro sezioni, ognuna con le sue viste:"),
            ("def", [
                ("Panoramica", "«Cosa manca», linea del tempo, avanzamento, team, incontri e Percorso."),
                ("Piano", "«Elenco» (registro attività), «Gantt», «Board». Il numero accanto conta le voci aperte."),
                ("Incontri", "«Incontri» e «Decisioni»."),
                ("Documenti", "«VRF» e «Programmi e FAI»."),
            ]),
        ],
    },
    {
        "id": "pianifica-attivita",
        "titolo": "Pianificare le attività",
        "blocchi": [
            ("passi", [
                "Una riga per attività: «Attività» (propone le attività già usate), «Responsabile» (si cerca per nome), «Entro il» (facoltativo: la scadenza si mette quando si sa).",
                "Invio sul titolo aggiunge una riga con lo stesso responsabile della riga sopra; «+ Altra attività» fa lo stesso; «×» toglie la riga.",
                "«Salva»: le attività entrano nel piano e ogni responsabile riceve l'avviso di assegnazione. «Salva e pianifica l'incontro»: si apre la convocazione con queste attività nell'ordine del giorno, da confermare, e i responsabili fra i convocati.",
            ]),
            ("ul", [
                "«Già pianificate» elenca le attività aperte del kickoff, per non scriverle due volte.",
                "Con il kickoff bloccato per VRF mancante la pagina rimanda alla scheda VRF.",
            ]),
        ],
    },
    {
        "id": "modifica-kickoff",
        "titolo": "Correggere dati e team",
        "blocchi": [
            ("passi", [
                "Apri la commessa e premi «Altro» e poi «Modifica kickoff». La voce c'è se hai il permesso di modifica e gestisci la commessa.",
                "Correggi i dati o il team.",
                "Premi «Salva modifiche»: torni alla Panoramica.",
            ]),
            ("img", (_IMG + "modifica_kickoff.jpg", "«Modifica kickoff»: gli stessi campi della creazione")),
            ("ul", [
                "Il portale rifiuta un P/N, revisione e versione già usati da un altro kickoff.",
                "L'oggetto proposto si ricompone da solo se cambi cliente, P/N o descrizione pezzo; uno scritto a mano resta com'è.",
                "Il file VRF già generato non si aggiorna: se cambiano i dati, riapri la scheda e conferma di nuovo.",
                "Chi aggiungi al team riceve la campanella «Sei nel team del kickoff … come …» (anche dalla creazione); tu no.",
                "Se mentre compili qualcun altro salva lo stesso kickoff, il portale non salva e lo dice: «Ricarica la versione attuale» (perdi quello che hai scritto) o «Salva comunque le mie modifiche» (sovrascrivi; resta nel registro).",
                "Uscendo dalla pagina con modifiche non salvate il browser chiede conferma. Vale anche per convocazione, esito e VRF online.",
                "In fondo alla Panoramica, «Modifiche» elenca le ultime correzioni: chi, quando e ogni campo come «prima → dopo».",
            ]),
        ],
    },
    {
        "id": "panoramica",
        "titolo": "Panoramica: cosa manca",
        "blocchi": [
            ("p", "Cliccando una commessa arrivi alla «Panoramica». A sinistra «Cosa manca» e la linea del tempo; a destra avanzamento, team e incontri; sotto, il Percorso del kickoff."),
            ("p", "«Cosa manca» è un solo elenco di quello che resta da fare, dal più urgente (pallino rosso) al meno urgente. Ogni riga dice cosa manca e ha il pulsante che porta dove si risolve. In alto «N a posto su M» e la barra; in fondo «N voci a posto» apre l'elenco di quello che è già sistemato."),
            ("def", [
                ("Incontri", "pianificare il primo incontro, convocarlo, condurlo se è oggi, registrarne l'esito se è passato, approvare e inviare la minuta, pianificare il successivo."),
                ("Tappe del Percorso", "una riga per ogni tappa da assegnare, in corso o in ritardo; con più di tre tappe da assegnare c'è una riga sola che le elenca. «Assegna» apre il Percorso, «Apri» apre l'attività nel pannello laterale."),
                ("VRF da compilare", "finché la scheda non è confermata, caricata o segnata come non richiesta."),
                ("Team incompleto", "serve almeno un Capocommessa e un Programmatore."),
                ("Nessuna attività con scadenza", "il piano non ha ancora date."),
                ("Attività in ritardo", "le prime cinque fuori dal Percorso; le altre si aprono nel Piano con il filtro «In ritardo»."),
                ("Consegna a rischio", "un'attività aperta finisce dopo la data di consegna."),
            ]),
            ("p", "Chi non gestisce la commessa vede le righe senza i pulsanti che non può usare. Quando non manca niente compare «Tutto a posto» con «Chiudi il kickoff»: il capocommessa scrive una nota (facoltativa) e la commessa passa a «Completata»; si può riaprire."),
            ("p", "«Percorso del kickoff» è chiuso finché non serve: lo apre «Assegna» o un clic sul titolo. In testa ci sono i filtri «Tutte», «Le mie», «In ritardo», «Da assegnare» (solo a video) e «Fissa il piano», che fotografa le date di adesso. Da lì ogni tappa mostra «+N gg sul piano» e il Percorso il ritardo complessivo; lo stesso piano vale nel Gantt (baseline). Dopo ogni modifica al Percorso, «Cosa manca» e la linea del tempo si aggiornano da soli."),
            ("p", "Nell'anteprima della tappa e nel pannello «⋯», accanto al responsabile si vede quante attività aperte ha già nello stesso periodo: aiuta a non caricare sempre la stessa persona."),
            ("img", (_IMG + "panoramica.jpg", "La Panoramica di una commessa")),
        ],
    },
    {
        "id": "vrf",
        "titolo": "La scheda VRF (MOD.073)",
        "blocchi": [
            ("p", "La «Scheda valutazione rischi e fornitura» si apre dalla sezione «Documenti» della commessa (vista «VRF») e si compila online; "
                  "in alternativa «Carica file esistente» prende il file Excel del modulo, da cui il portale legge preventivo, "
                  "versione, P/N, descrizione, Esp. e cliente."),
            ("passi", [
                "Apri la sezione «Documenti» della commessa: la vista «VRF» è la prima.",
                "Per ognuno dei 9 rischi (R1-R9) apri «Checklist» se ti serve e scegli la Probabilità P: 1 Bassa, 2 Media, 3 Alta, oppure N/A se il rischio non riguarda la fornitura.",
                "Guarda il Totale Rischio in fondo alla tabella: si aggiorna mentre scegli.",
                "Scrivi le azioni correttive (fino a 4) e nome e data di IN1 e EM.",
                "Premi «Conferma e genera xlsx»: nasce il file del modulo e il VRF risulta a posto.",
            ]),
            ("img", (_IMG + "vrf_scheda.jpg", "La scheda VRF: probabilità, gravità, Totale Rischio, azioni e firme")),
            ("ul", [
                "La Gravità D è fissata dal modulo: 3 per R1, R2, R3, R8 e R9; 2 per R4, R5, R6 e R7.",
                "Il rischio R = P × D è verde da 1 a 3, giallo a 4, rosso da 6 a 9.",
                "Il Totale Rischio (TR) è la somma delle R, al massimo 69: Basso fino a 35, Medio tra 35 e 50, Alto da 50 in su. Con TR Alto serve il coinvolgimento del CEO: il portale lo segnala a video.",
                "«Salva bozza» conserva i valori. «Prosegui e ricordami VRF» salva e torna al Piano lasciando il VRF da fare.",
                "«Conferma e genera xlsx» vuole la Probabilità di tutti i 9 rischi: se ne manca una, il messaggio dice quali e la bozza resta salvata.",
                "Una bozza salvata si vede nel Piano, con Totale Rischio e rischi mancanti: «Riprendi la scheda VRF» la riapre.",
            ]),
            ("p", "La pagina «Carica file esistente» serve anche a scaricare il documento, a sostituirlo («Sostituisci documento VRF»), a rimandare («Carica in seguito») o a segnare «Non richiesto per questo kickoff». Il file caricato viene mostrato in anteprima prima di confermare."),
            ("img", (_IMG + "vrf_carica.jpg", "Caricare il file Excel del modulo, oppure segnarlo come non richiesto")),
        ],
    },
    {
        "id": "blocco-vrf",
        "titolo": "Avviso e blocco per VRF mancante",
        "blocchi": [
            ("p", "Finché il VRF non è a posto, il portale conta i giorni dalla creazione della commessa."),
            ("ul", [
                "Dopo 7 giorni compare l'avviso nel Piano e sul portfolio.",
                "Dopo 30 giorni il kickoff è bloccato: non si creano né si modificano attività, nemmeno dalle scorciatoie degli incontri.",
                "La scheda VRF resta compilabile anche a kickoff bloccato: è proprio quello che lo sblocca.",
                "Se il VRF non serve, «Non richiesto per questo kickoff» toglie avviso e blocco.",
            ]),
            ("nota", "7 e 30 giorni sono i valori predefiniti: chi gestisce il modulo può cambiarli in Impostazioni › Configurazione."),
        ],
    },
    {
        "id": "piano",
        "titolo": "Il Piano e il Gantt",
        "blocchi": [
            ("p", "La sezione «Piano» è il posto dove si scrive e si aggiorna il lavoro della commessa. Ha tre viste: «Elenco» (il registro attività), «Gantt» e «Board»."),
            ("passi", [
                "Nella riga sopra il Gantt scrivi il titolo dell'attività.",
                "Scegli il responsabile (prima il team della commessa, poi gli altri), controlla «Inizio» e indica «Fine».",
                "Premi «Aggiungi». La barra compare nel Gantt e sei pronto per la riga dopo, con lo stesso responsabile.",
            ]),
            ("img", (_IMG + "piano.jpg", "Il Piano: numeri, riga rapida e Gantt")),
            ("p", "L'inizio proposto è il giorno dopo l'ultima fine già in piano. Sul Gantt:"),
            ("ul", [
                "Trascina il centro di una barra per spostare inizio e fine insieme.",
                "Trascina un bordo per allungare o accorciare.",
                "Il trascinamento funziona con il mouse e con il dito (tablet e telefono): mentre trascini una barra la pagina non scorre. Su telefono scorre di lato solo il diagramma, con la colonna dei nomi ferma. Esc annulla il trascinamento.",
                "Al rilascio la pagina non si ricarica: barre, date sotto il nome, «Modifica rapida» e i riquadri «Scadute», «In 7 giorni» e «Da controllare» si aggiornano sul posto. L'esito compare in un messaggio a comparsa.",
                "Le attività possono sovrapporsi: due lavori in parallelo sono normali. L'unico vincolo è una dipendenza dichiarata.",
                "Clicca una riga (in qualsiasi punto) per aprire «Modifica rapida»: date, stato, avanzamento e priorità, secondo quello che il tuo ruolo consente. «Responsabile e dettagli» apre il form completo.",
                "«Sposta anche chi dipende» acceso: spostando o allungando un'attività si spostano in avanti solo quelle legate a lei da una dipendenza; le altre restano dove sono. Lo stesso vale quando cambi le date in «Modifica rapida». Già mentre trascini, le barre che verranno spinte si muovono in anteprima con il bordo tratteggiato; con la spunta spenta restano ferme.",
                "Se sei il responsabile dell'attività ma le date le decide il capocommessa, puoi comunque trascinare la tua barra: al rilascio torna al suo posto e parte la richiesta di spostamento (messaggio «Spostamento di … inviato al capocommessa: le date cambiano quando lo approva»). Le attività collegate si muovono solo quando la richiesta viene approvata.",
                "Frecce ▲▼ a destra del nome (solo il responsabile del kickoff): cambiano l'ordine delle righe e quindi il numero (WBS). Le nuove attività vanno in fondo.",
                "«Alta» in rosso o «Bassa» in grigio prima del responsabile: la priorità dell'attività (Media non si mostra).",
                "«dopo 2» sotto il nome: l'attività parte dopo la 2 (FS se non è indicato altro). Non puoi trascinarla prima di quel vincolo: la barra si ferma e compare un avviso.",
                "«insieme a 3» in arancio: stessa persona, stesso periodo. È ammesso, serve a vedere chi ha troppo lavoro insieme.",
                "Una sola barra sopra il Gantt: «Finestra» cambia il periodo mostrato, «Zoom» la larghezza dei giorni.",
                "Sotto il nome di ogni attività: responsabile («da assegnare» in rosso se manca), date, giorni di assenza del responsabile nel periodo e, con la baseline, lo scostamento della data fine.",
                "Riga «Incontri» sotto i giorni: un cerchio viola per ogni incontro della commessa (pieno se pianificato, vuoto se svolto) e una linea tratteggiata che attraversa il piano; cliccando si apre l'incontro. Gli incontri annullati non compaiono.",
                "Attività d'incontro, problemi, programmi CAM/CMM e FAI aperti collegati a un'attività ancora aperta compaiono come etichetta sotto il nome di quell'attività (rossa se scaduta).",
                "Quelli non collegati, o collegati a un'attività già chiusa, stanno in fondo in «Scadenze da incontri, programmi e FAI», una riga ciascuno con un rombo sulla data: azzurro per le attività d'incontro, arancio per i problemi, verde per programmi e FAI, rosso se scaduti. Il pulsante «N scadenze … ↓» nella barra porta lì.",
                "Il periodo mostrato si allarga da solo per comprendere incontri e scadenze.",
            ]),
            ("def", [
                ("Dipendenze tra attività", "pannello richiudibile sotto il Gantt: scegli predecessore e successore per numero (WBS), il tipo e l'eventuale ritardo «Lag (gg)» (negativo = anticipo). Tipi: Fine → Inizio (FS, parte quando la precedente finisce), Inizio → Inizio (SS, partono insieme), Fine → Fine (FF, finiscono insieme), Inizio → Fine (SF). Se la successiva è già troppo presto viene spostata subito in avanti. Una dipendenza che chiude un giro (A aspetta B che aspetta A) viene rifiutata."),
                ("Chi può modificare cosa", "pannello sotto il Gantt con la scala dei permessi, dall'alto in basso: Amministratore del modulo (tutto); Responsabile del kickoff (struttura del piano: nuove attività, ordine delle righe, dipendenze, baseline; date, priorità e stato di tutte le attività); Chi ha creato l'attività (date, priorità, stato e avanzamento delle sue); Ruolo con permesso di modifica (date, stato e avanzamento, la priorità no); Responsabile dell'attività (lo stato della propria: Inizia, Fatta, Riapri); Chi vede il kickoff (legge e commenta). Con più ruoli vale il più alto; «Tu: …» indica il tuo. Il server applica le stesse regole: la priorità è bloccata anche nel form completo."),
                ("Fissa baseline", "salva le date di oggi come riferimento. Da quel momento sotto ogni riga compare di quanti giorni si è spostata la data fine (+N gg in rosso se in ritardo)."),
                ("Commenti kickoff", "note di coordinamento della commessa, con notifica a una persona se serve."),
            ]),
            ("p", "I riquadri in alto contano Attività, Avanzamento, Scadute, In 7 giorni, Senza responsabile e Da controllare (conflitti con assenze e date non valide). Con un piano vuoto non compaiono."),
        ],
    },
    {
        "id": "attivita",
        "titolo": "Le attività",
        "blocchi": [
            ("p", "Un'attività si crea in quattro modi. Scegli il più corto che basta."),
            ("def", [
                ("Riga del Piano", "titolo, responsabile, Inizio, Fine. Per scrivere un piano intero."),
                ("«Attività di questo incontro»", "nel dettaglio e nell'esito dell'incontro: Invio salva senza ricaricare la pagina."),
                ("Conduci incontro", "«Registro dell'incontro» con tipo Attività (scelto un punto senza attività, il punto la prende), o «+ Nuova attività» sul punto. «Apri» sull'attività collegata e «Form completo» aprono scheda e form nel pannello laterale: si resta in riunione, i salvataggi restano nel pannello e «Pagina intera» porta alla pagina normale. Su una tappa «da assegnare» che in questa riunione non si discute, «Elimina» (due clic) la toglie dall'ordine del giorno; la tappa resta nel percorso."),
                ("Form completo", "«+ Attività» nella testata della commessa, da qualunque sezione: si apre nel pannello laterale, senza lasciare la pagina. Scrivendo in «Cosa va fatto» compaiono le attività già usate (del piano, nate negli incontri e i tipi di attività). A sinistra «Cosa va fatto», Responsabile, Priorità, Stato, Inizio → Fine (con i giorni calcolati), «Note per il responsabile» e Tipo; a destra il kickoff, le «Persone in copia» da spuntare (con ricerca) e il pulsante di salvataggio. Sotto, il riquadro «Collegamenti» (macchina, attrezzatura, utensili, programmi, FAI, incontro): su un'attività nuova le scelte si applicano quando premi «Crea attività». Etichette, prossimo passo, impegni sovrapposti, Outlook e promemoria stanno in «Altre opzioni». Fuori da una commessa il form chiede prima «In quale kickoff?»."),
            ]),
            ("img", (_IMG + "attivita_form.jpg", "Il form completo con il riquadro «Collegamenti»; Outlook e promemoria stanno in «Altre opzioni»")),
            ("ul", [
                "Gli stati sono Da fare, In corso, Completata e Annullata; le priorità Bassa, Media e Alta.",
                "Data inizio e data fine possono coincidere: un'attività di una sola giornata è ammessa. "
                "La data fine non può precedere la data inizio.",
                "Chi riceve un'attività, alla creazione o quando cambia il responsabile, riceve una notifica nel portale e una mail "
                "(all'indirizzo di notifica dell'anagrafica) con il collegamento a «Le mie attività». "
                "Chi si assegna un'attività da solo non viene avvisato.",
                "Il responsabile gestisce le sue attività da «Le mie attività»: dalla tendina dello stato la porta «In corso», la chiude con «Completata» o la riporta «Da fare».",
                "Ogni lunedì la mail «Scadenze KICK-OFF» elenca anche le attività scadute e quelle che scadono nei 7 giorni.",
                "Se la persona ha altri impegni nello stesso periodo, il form completo lo segnala e «Se l'operatore ha altri impegni nello stesso periodo» decide cosa fare della priorità.",
                "Portando un'attività a «Completata» l'avanzamento passa al 100%.",
                "Un'attività completata chiude da sola le attività d'incontro e i problemi d'incontro collegati a lei; "
                "un'attività d'incontro o un problema collegati a un'attività già completata nascono chiusi.",
                "Su una commessa bloccata per VRF mancante non si creano attività, nemmeno dalle scorciatoie degli incontri.",
            ]),
        ],
    },
    {
        "id": "percorso-kickoff",
        "titolo": "Percorso del kickoff: le attività base",
        "blocchi": [
            ("p", "In «Panoramica» e nel dettaglio dell'incontro il riquadro «Percorso del kickoff» elenca le attività che ogni commessa deve avere a posto: Arrivo materiali, Programma CAM, Programma CMM, Macchina, Attrezzatura, Utensili, Terzista, Processi speciali e FAI. In alto il conteggio «N/9 a posto»: una tappa è a posto quando la sua attività è completata o quando è segnata «Non serve»."),
            ("passi", [
                "Premi «Assegna» sulla tappa: nasce l'attività del tipo giusto e si apre nel pannello laterale. Il Percorso è solo l'indice: non ha campi suoi.",
                "Nel pannello scegli responsabile e date con «Modifica» o con il menu «⋯» della riga.",
                "Il riquadro «Collegamenti» è già aperto su quello che la tappa si aspetta (per «Programma CMM» il programma CMM, per «Utensili» l'utensile, e così via): cerca il codice e premi «Collega», o «Aggiungi e collega» se è nuovo.",
                "Chiudi il pannello: sotto la tappa leggi i collegamenti dell'attività e lo stato aggiornato.",
            ]),
            ("p", "Ogni tappa assegnata è un'attività normale: chi la riceve ha la notifica e la mail, la trova in «Le mie attività» e nel Gantt e la porta avanti dalla tendina dello stato («In corso», «Completata»). Se la assegni dentro un incontro compare anche tra le «Attività di questo incontro». Programma CAM, Programma CMM e FAI creano anche la loro riga «da inserire» nel registro «Programmi e FAI»; codice e cartella si scrivono dal riquadro «Collegamenti» dell'attività."),
            ("p", "Per la Macchina, nella scheda dell'attività, il riquadro «Collegamenti» controlla il periodo dall'inizio alla scadenza dell'attività (senza scadenza, due settimane): quanti abilitati operativi ha la macchina nella skill matrix e quanti sono disponibili, chi è assente (solo il periodo, mai il motivo; i nomi li vede solo chi può leggere la skill matrix), e gli impegni dell'asset: ordini di lavoro aperti, verifiche periodiche, ticket, altre attività sulla stessa macchina, carichi macchina."),
            ("def", [
                ("Da assegnare", "nessuna attività per la tappa."),
                ("Manca: …", "l'attività c'è ma non ha ancora il collegamento che la tappa si aspetta: Programma CAM → programma CAM e macchina; Programma CMM → programma CMM; Macchina → macchina; Attrezzatura → attrezzatura; Utensili → utensile; FAI → FAI. Si risolve dal riquadro «Collegamenti» dell'attività («Apri»)."),
                ("Da fare / In corso", "attività aperta, con i collegamenti attesi."),
                ("In ritardo", "un'attività aperta ha la scadenza passata."),
                ("Fatto", "tutte le attività della tappa completate."),
                ("Non serve", "deciso da chi gestisce la commessa; «Serve» torna indietro. Non si può dire «Non serve» a una tappa che ha già un'attività: prima va annullata."),
            ]),
            ("p", "Con una data «Entro il» l'attività entra anche nello scadenzario personale del responsabile. Il promemoria nel portale qualche giorno prima della scadenza e l'evento nel calendario Outlook del responsabile (spunta «Anche in Outlook») sono flussi di automazione spenti finché un amministratore non li accende: la spunta compare solo con il flusso acceso."),
            ("p", "Attrezzatura e Utensili sono solo codici: si collegano all'attività della tappa dal riquadro «Collegamenti», e un codice nuovo entra in catalogo per le commesse successive. Niente stati, quantità o richieste. Fornitore del Terzista e processo dei Processi speciali si scrivono nel form dell'attività («Modifica»)."),
            ("p", "Macchina, Attrezzatura, Terzista e Processi speciali ammettono più attività («+ Altra»), le altre tappe una sola. Le tappe sono tipi attività: in Impostazioni → Tipi attività il campo «Tappa del kickoff» dice quale tipo rappresenta ogni tappa; un tipo disattivato toglie la tappa dal percorso."),
        ],
    },
    {
        "id": "programmi-fai",
        "titolo": "Programmi CAM, CMM e FAI",
        "blocchi": [
            ("p", "Ogni programma CAM o CMM ha la sua fase: Da scrivere → In scrittura → Da provare in macchina → Validato. Un clic sul passo successivo («Inizia a scrivere», «Pronto da provare», «Validato in macchina»; «Da correggere» se la prova va male; «Nuova revisione» su un programma validato) dalla pagina «Programmi», dalla tabella della commessa o dalla scheda dell'attività. Scrivere il codice porta da solo a «In scrittura» con revisione A; «Nuova revisione» passa alla lettera successiva. La macchina viene presa dalla tappa Macchina del Percorso. Un'attività può avere più programmi: si chiude quando sono tutti «Validato», e una nuova revisione di uno qualsiasi la riapre. Chiuderla a mano li dà tutti per validati. Ogni passo resta nello storico del programma."),
            ("p", "La pagina «Programmi» ha i conteggi per fase (Da scrivere, In scrittura, Da provare, Validati, In ritardo) e i filtri per tipo (CAM, CMM) e macchina; l'esportazione CSV riporta anche revisione e macchina."),
            ("p", "La vista «Programmi e FAI» (sezione «Documenti» della commessa) è il registro della commessa costruito dalle attività: una riga per ogni collegamento (programmi, FAI, macchine, attrezzature, utensili) con codice, descrizione, stato, attività e responsabile. "
                  "I filtri «Tutti», «Programmi», «FAI», «Macchine», «Attrezzature», «Utensili» portano il conteggio; un clic sull'attività la apre nel pannello laterale. "
                  "Chi gestisce la commessa agisce anche da qui: cambia la fase del programma dalla tendina (anche il responsabile del programma), toglie un collegamento con la ×, con «+ Collegamento» sceglie l'attività e ne apre il riquadro «Collegamenti». "
                  "Una voce rimasta senza attività (per esempio un FAI aperto per la commessa) ha «Collega a un'attività…» e «Elimina» (due clic); per il FAI «Compila» o «Apri» portano alla scheda. Chi non gestisce vede le stesse righe senza comandi, con «senza attività» dove manca. "
                  "Nel dettaglio dell'incontro e in «Registra esito» il riquadro «Codici, cartelle e schede FAI» mostra lo stesso registro, con gli stessi comandi e permessi."),
            ("p", "Un'attività di tipo «Programmazione CAM» richiede il programma CAM, «Programmazione CMM» il programma CMM, «Esecuzione FAI» la scheda FAI: nel riquadro «Collegamenti» della scheda il pulsante del programma è arancione finché manca, e la stessa riga compare in «Programmi e FAI» con il responsabile e la data dell'attività. "
                  "Vale anche al contrario: una riga di «Programmi e FAI» con un responsabile, aggiunta dalla commessa o dentro l'incontro, crea da sola l'attività del tipo che la richiede (per esempio «Programmazione CAM»), con lo stesso responsabile e la stessa data. Chi la riceve ha la notifica e la mail, la trova in «Le mie attività», nel Gantt e tra le «Attività di questo incontro»; la porta avanti con «Inizia» e «Fatta» dalla scheda dell'attività, dove scrive anche codice e cartella. Una riga senza responsabile resta una semplice riga finché non la assegni. "
                  "Se l'attività si chiude senza programma, si può chiudere, ma la riga resta «Da inserire» nelle attività del responsabile. Se il programma viene cancellato, torna «Da inserire». Eliminare il tipo o togliere «Richiede» stacca le righe: quelle vuote spariscono, i programmi già inseriti e le righe assegnate in riunione restano. Una scheda FAI chiesta da un'attività ha lo stesso responsabile dell'attività. La voce di menu «Programmi» mostra tutti i programmi CAM e CMM, con filtri, ricerca ed esportazione CSV."),
            ("passi", [
                "Scegli il tipo: «Programma CAM», «Programma CMM» o «FAI».",
                "Scrivi il codice e, se serve, il percorso, per esempio \\\\server\\cartella\\file.",
                "Scegli il responsabile. Per CAM e CMM il portale propone il Programmatore, se la commessa ne ha uno solo.",
                "Premi Invio. Tipo e responsabile restano, così scrivi subito il codice successivo.",
            ]),
            ("img", (_IMG + "programmi_fai.jpg", "Programmi e FAI: una riga per collegamento, con l'avviso sulla macchina già impegnata")),
            ("ul", [
                "Basta uno tra codice, percorso e responsabile: in riunione puoi assegnare «Programma CAM» a una persona, e il codice lo scrive poi lei con «Modifica».",
                "Il responsabile riceve la notifica e trova la voce in «Le mie attività» del KICK-OFF e in quella del portale. Con «Fatto» la chiude.",
                "Le lettere di unità come Y:\\ non si accettano, perché cambiano da PC a PC: serve il percorso di rete.",
                "Cliccando un percorso di rete il portale lo copia. I browser non aprono direttamente le cartelle da una pagina web: premi Win+E, poi Ctrl+L, Ctrl+V e Invio.",
                "«Modifica» è per chi gestisce la commessa e per il responsabile della riga; «Elimina» solo per chi gestisce la commessa. Il responsabile non può passare la riga a un altro.",
            ]),
        ],
    },
    {
        "id": "report-fai",
        "titolo": "Report FAI",
        "blocchi": [
            ("p", "La scheda «Report FAI» (in «Programmi e FAI») riassume il registro: articoli per situazione, per cliente, FAI per stato e per anno di invio, con i giorni medi fra invio e chiusura. Il filtro «Cliente» vale per tutta la pagina e per i file."),
            ("def", [
                ("Da ripetere e in scadenza", "articoli da ripetere o con la ripetizione entro 6 mesi, i più urgenti prima. Excel e PDF."),
                ("Controllo trimestrale", "articoli oltre la soglia dall'ultima spedizione, da segnalare a IN1 e MSM (MT CN 15 §5.10). Excel e PDF; il Centro report può mandarlo in automatico."),
                ("Situazione degli articoli", "un articolo per riga, con il FAI più recente. Excel e PDF."),
                ("Riepilogo per cliente", "articoli per cliente e situazione. Excel e PDF."),
                ("Tutti i FAI", "le colonne del file Situazione FAI-ISIR. Solo Excel: nel PDF non starebbero."),
            ]),
        ],
    },
    {
        "id": "registro-fai",
        "titolo": "FAI e Registro FAI",
        "blocchi": [
            ("p", "In «Programmi e FAI» la parte FAI dice cosa prevede la procedura per il P/N della commessa. La scheda «Registro FAI» (in «Programmi e FAI») tiene una riga per articolo con il FAI più recente: in alto quello che richiede una decisione."),
            ("p", "Tutti i FAI si gestiscono qui: la scheda «Tutti i FAI» del registro ha una riga per FAI, con filtri per cliente e stato, ricerca su P/N, piano, OP, OdA e FAI CN, ed esportazione CSV con le colonne del vecchio file «Situazione FAI-ISIR». "
                  "I FAI storici sono importati da quel file: nella scheda, in fondo, restano i dati originali. Un FAI storico si può salvare anche senza perché e senza tipo, che il file non indicava. Per la scadenza conta l'ultima produzione; finché non è indicata vale la chiusura del FAI e la nota lo dice."),
            ("passi", [
                "In «Programmi e FAI» premi «Apri un FAI». Se in riunione hai già assegnato una riga FAI, premi «Completa»: non si crea un doppione.",
                "Scegli «Perché serve»: il portale propone FAI completo o Delta FAI.",
                "È una proposta, non un obbligo: se per quella commessa il FAI non serve, chi gestisce il kickoff preme «Non richiesto per questo kickoff». Il portale registra chi l'ha deciso e quando; «Annulla» torna indietro.",
                "Indica il piano e, se c'è, il numero. Per i piani con numerazione automatica lascialo vuoto.",
                "Nel campo OP scrivi almeno due caratteri dell'OP o del P/N: il portale propone gli OP dell'elenco unico, lo stesso di Gestione anomalie. Sotto compaiono P/N, capocommessa, CAR, stato e le anomalie dell'OP, con il link per aprirle; se il P/N dell'OP è diverso da quello del FAI lo segnala. Un OP che non è nell'elenco si salva lo stesso; per crearlo, «+ Nuovo OP» accanto al campo apre un pannello a lato col P/N del FAI e mette l'OP creato nel campo (permesso «Controllo dimensionale - Nuovo OP»).",
                "Aggiorna lo «Stato» man mano e inserisci le date dell'articolo: servono a calcolare la scadenza.",
            ]),
            ("ul", [
                "Se scegli un Delta FAI dove è previsto il completo il portale non ti ferma: chiede di scrivere il motivo.",
                "«Da ripetere»: superati i mesi dalla fine dell'ultima produzione (24 in partenza), oppure la data chiesta dal cliente.",
                "«Oltre 18 mesi»: ultima spedizione più vecchia della soglia. È l'elenco del controllo trimestrale da segnalare a IN1 e MSM; «Esporta CSV» lo scarica.",
                "Il responsabile trova il FAI in «Le mie attività». Con «Fatto» il FAI passa al primo stato «Eseguito, in attesa di esito».",
                "Vedi i FAI delle commesse a cui hai accesso. L'intero registro, compresi gli articoli senza commessa, è per chi gestisce il modulo.",
                "Motivi, piani, stati e mesi si cambiano in Impostazioni, scheda «FAI».",
            ]),
        ],
    },
    {
        "id": "scheda-attivita",
        "titolo": "La scheda di un'attività",
        "blocchi": [
            ("p", "Cliccando un'attività si apre la sua scheda: in alto la «Linea del tempo» della commessa con questa attività evidenziata, a sinistra il lavoro da fare, a destra «Dettagli», kickoff e allegati."),
            ("img", (_IMG + "attivita_scheda.jpg", "La scheda di un'attività: stato, nota e «Collegamenti» con due macchine e due programmi")),
            ("def", [
                ("Stato", "una sola tendina («Da fare», «In corso», «Completata»; «Annullata» solo per il capocommessa) e il pulsante «Segna completata». Vale anche per il responsabile senza permesso di modifica, con le stesse regole di «Le mie attività». Accanto: priorità, «In ritardo dal …» e la barra dell'avanzamento."),
                ("Completamento", "quando l'attività passa a Completata, chi l'ha creata riceve una notifica nel portale (non se la chiude da sé)."),
                ("Nota", "cosa deve sapere chi fa l'attività: chi gestisce la commessa la corregge sul posto («Salva la nota» compare quando cambia). Se l'attività è nata in un incontro, a destra resta «Dall'incontro #n»."),
                ("Collegamenti", "un riquadro solo per quello che serve all'attività: Macchina, Attrezzatura, Utensile, Programma CAM, Programma CMM, FAI e Incontro. Il gesto è lo stesso per tutti: premi «+ Utensile» (o un altro tipo), scrivi codice o nome, premi «Collega» sulla riga trovata; se il codice non c'è, «Aggiungi e collega» lo mette in catalogo e lo collega (per il FAI: «Apri nuovo FAI»). Utensili e attrezzature sono solo codici, con la descrizione se vuoi: accanto a ogni codice trovato leggi in quante commesse è già servito. La macchina arriva dall'anagrafica macchine, con la disponibilità nel periodo dell'attività e gli abilitati disponibili. Se nel periodo è già impegnata o in manutenzione si collega lo stesso: sulla riga resta l'«Avviso» con cosa la impegna e quando («Già impegnata nel periodo» per altre attività, ordini di lavoro o riparazione; «Da verificare nel periodo» per verifiche, ticket e carichi), finché il conflitto esiste. Un'attività può avere più macchine, perché il lavoro si fa in più operazioni: ogni macchina è una riga con il numero dell'operazione (10, 20, 30… proposto da solo, si corregge) e la «Lavorazione» (es. sgrossatura, finitura); si salvano appena esci dal campo e le macchine si leggono nell'ordine delle operazioni. «+ Operazione su altra macchina» aggiunge la successiva: cerchi la macchina e «Collega» apre il form dell'operazione con Operazione (proposta la successiva), Lavorazione, «Dal» e «Al» (vuoti = il periodo dell'attività; servono anche per disponibilità e avvisi), «Programma che ci gira» (fra i programmi CAM/CMM dell'attività) e «Note per l'operatore»; tutto facoltativo, poi «Collega la macchina». Su una macchina già collegata «Dettagli» apre gli stessi campi, salvati appena esci dal campo. Più programmi CAM o CMM sono ammessi; il FAI è uno solo. «+ Programma CAM» (o CMM) apre sotto la ricerca il form «Nuovo programma»: Codice, Descrizione, Responsabile (proposto quello dell'attività), «Entro il» (proposta la scadenza dell'attività) e «Fase di partenza» (Da scrivere, In scrittura, Da provare in macchina, Validato: per un programma che esiste già); «Aggiungi e collega». Un programma già usato si sceglie dalla ricerca; «Aggiungi e collega» sulla riga «non è in catalogo» porta il codice scritto nel form. Un'attività di «Programmazione CAM» prende solo programmi CAM (lo stesso per CMM). Sul programma le quattro fasi (Da scrivere, In scrittura, Da provare in macchina, Validato) sono a passi: il pulsante arancione fa il passo successivo (es. «Pronto da provare», «Validato in macchina»), gli altri le alternative («Da correggere», «Nuova revisione»); sotto, le ultime cinque fasi con data, revisione e chi l'ha segnata. Con «Modifica» correggi codice e cartella. Per il FAI il pulsante «Compila la scheda FAI» (o «Apri la scheda FAI» se c'è già) apre la scheda. «+ Incontro» elenca gli incontri pianificati della commessa e «Porta all'ordine del giorno» crea il punto collegato all'attività (uno solo per incontro); poi la riga dell'incontro dice quale punto è («punto 5 dell'ordine del giorno») e ci porta con un clic. Se il tipo dell'attività si aspetta un collegamento, il suo pulsante è arancione e in alto leggi «Manca: …». La × toglie il collegamento, il codice resta in catalogo; un programma tolto resta nella commessa, senza attività. Macchina, attrezzatura e utensili li collega chi gestisce l'attività o la commessa, il responsabile e il team; programmi e FAI chi gestisce e il responsabile; l'incontro chi gestisce la commessa. Gli altri vedono senza comandi. Sotto, «Viene dopo» e «Prima di» dicono quali attività aspetta e quali la aspettano. Chi gestisce la commessa ne aggiunge con «Viene dopo…» o «Viene prima di…»: l'elenco delle altre attività si apre solo allora; clicca l'attività, oppure trascina il pulsante sopra di lei. La × toglie un collegamento. Un collegamento che chiuderebbe un giro viene rifiutato."),
                ("Sposta la scadenza", "in «Dettagli»: nuova data e motivo. Per il responsabile il motivo è obbligatorio e diventa una richiesta al capocommessa (la data cambia quando approva); per chi ha pieni poteri il motivo è facoltativo e la data cambia subito. Una richiesta aperta compare in «Dettagli» con «Approva», «Rifiuta» o «Ritira la richiesta». Dal registro attività della commessa, cambiando la scadenza sul posto, sotto la data compare il motivo: lì è facoltativo."),
                ("Sotto-attività", "con responsabile, data e ordine, per spezzare il lavoro: si aggiungono con «+ Aggiungi sotto-attività»."),
                ("Cronologia", "commenti, cambi di stato, spostamenti di data e modifiche in un solo elenco, dal più recente. In cima si scrive un nuovo commento; «Avvisa» manda la notifica a una persona."),
                ("Allegati", "file dell'attività e del kickoff collegato; «+ Carica un file» e «Dove» scelgono su quale dei due salvarlo."),
                ("Modifica", "apre il form completo nel pannello laterale (anche per cambiare la data di inizio); chiuso il pannello, la scheda mostra le modifiche salvate."),
            ]),
        ],
    },
    {
        "id": "convocazione",
        "titolo": "Pianificare e convocare un incontro",
        "blocchi": [
            ("passi", [
                "Scheda «Incontri» della commessa, «+ Nuovo incontro», oppure la pagina «Attività e incontro» alla creazione del kickoff o «Salva e pianifica l'incontro» dopo le attività.",
                "Informazioni base: «Data» è obbligatoria; poi titolo, ora, «Durata», «Sala» e, se serve, «Altro luogo o link» (sede del cliente, link Teams). «Durata» è quanto resta prenotata la sala e quanto dura l'evento Outlook; con «Predefinita (1 ora)» vale un'ora. I punti dell'ordine del giorno non hanno tempi.",
                "Sotto, «Disponibilità del giorno» mostra le sale dalle 8 alle 19: in arancione gli incontri del portale, in rosso gli impegni Outlook della sala, in grigio i partecipanti occupati, con il bordo blu il tuo incontro. Clicca un orario libero su una sala per sceglierla: ora e sala si compilano da sole e il messaggio sotto dice se è libera. Nei blocchi c'è scritto chi occupa la sala (per Outlook il nome di chi l'ha prenotata, passa il mouse se il blocco è stretto). Se Outlook risponde comanda il calendario vero della sala: una prenotazione del portale cancellata o rifiutata in Outlook non occupa più la sala e il messaggio lo dice («… non è più nel calendario Outlook della sala»); se Outlook non legge il calendario di una sala il messaggio la nomina e per quella vedi solo il portale.",
                "Partecipanti: cerca gli «Utenti del portale» e aggiungi le «Email aggiuntive (esterni)», una per riga. «Destinatari in copia» vale per convocazione e minuta: chi è in copia riceve anche l'invito Outlook, come partecipante facoltativo.",
                "Ordine del giorno: aggiungi i punti (senza tempi), con l'attività collegata se serve. Puoi usare un modello o «Duplica ODG dell'incontro precedente». Per assegnare un'attività da un punto scegli il «Responsabile» (fra i convocati), spunta «Diventa un'attività del responsabile» e, se la sai, la data «Entro il»: al salvataggio nasce l'attività, il punto resta collegato e il responsabile riceve l'avviso.",
                "«Prenota la sala e invita in Outlook» (già acceso se Outlook è configurato): al salvataggio i partecipanti ricevono la riunione Outlook da accettare, con l'ordine del giorno, e la sala la richiesta di prenotazione. È questa la convocazione: niente file .ics da aprire.",
                "Salva. Ogni modifica salvata dopo (data, ora, durata, sala, convocati, ordine del giorno) arriva ai partecipanti come aggiornamento dell'invito; se non cambia niente per loro, non parte nulla.",
            ]),
            ("p", "Nel dettaglio, riquadro «Convocazione»: «Invia invito Outlook» manda l'invito se non era partito al salvataggio, «Reinvia invito Outlook» lo rimanda a tutti. «Mail con l'ordine del giorno» è una mail del portale in più, senza file .ics. Senza Outlook configurato resta «Invia convocazione per mail», con il file .ics allegato per il calendario."),
            ("p", "Nel riquadro «Convocazione» del dettaglio, accanto alla sala, c'è lo stato della prenotazione: «Richiesta inviata alla sala», «Sala confermata», «Sala in forse», «Sala rifiutata: è già occupata», «Prenotazione cancellata in Outlook: la sala è libera». «Verifica» lo chiede di nuovo a Outlook; il portale lo rilegge comunque ogni 2 ore (7-19, lunedì-venerdì) e, se la sala è stata rifiutata o cancellata, avvisa per mail una volta chi ha mandato l'invito e chi ha creato l'incontro. Una sala senza casella Microsoft 365 vale solo nel portale: si vede nella disponibilità ma non si prenota in Outlook. Se un'altra riunione del portale occupa la stessa sala nello stesso orario, al salvataggio compare un avviso."),
            ("img", (_IMG + "convocazione.jpg", "La convocazione: informazioni, partecipanti e ordine del giorno")),
            ("ul", [
                "Mentre scrivi un punto, un'attività d'incontro, un'attività o un problema, il portale propone le voci del catalogo: tutto quello che è già stato scritto, con le più usate in cima. I punti dell'ordine del giorno portano con sé la nota predefinita.",
                "Se arrivi dalle attività pianificate, l'ordine del giorno parte con quelle attività da confermare e i loro responsabili fra i convocati. Poi i problemi e le attività d'incontro ancora aperti, con i punti non trattati nell'incontro precedente e con le tappe del Percorso da assegnare, in corso o in ritardo.",
                "Ogni punto legato a un'attività la mostra com'è adesso: stato, responsabile, scadenza, macchine (una riga per operazione) e programmi. Un punto scritto a mano con lo stesso titolo di un'attività della commessa si lega a lei da solo; il punto di una tappa del Percorso («Macchina: da assegnare») si lega alla sua attività appena c'è e il titolo diventa quello che è stato collegato («Macchine: CNC-744, CNC-901»). In un incontro ancora da fare, quando le attività del punto sono tutte completate il punto si segna «Trattato · attività completata» da solo; non torna indietro da solo.",
                "Le attività si gestiscono dall'ordine del giorno senza lasciare la pagina: nella scheda dell'incontro (fase Prima) «Attività» sul punto apre la sua attività nel pannello laterale (stato, date, nota, collegamenti); «+ Attività» su un punto che non ne ha apre il form già col titolo del punto (per una tappa del Percorso, col suo tipo) e, salvato, il punto la riporta. Nel form della convocazione «Apri l'attività» sotto il punto apre il pannello senza perdere quello che stai scrivendo; i punti hanno lo stesso titolo aggiornato della scheda.",
                "«Pianifica prossimo incontro», dal dettaglio di un incontro svolto, riprende convocati, persone in copia, luogo, "
                "ora e impostazioni Outlook del precedente, con la data una settimana dopo.",
                "Salvare l'incontro non invia email. La convocazione parte con il pulsante «Invia convocazione per mail» (o «Invia invito Outlook») nel riquadro «Convocazione» del dettaglio, "
                "oppure spuntando «Invia la convocazione ai partecipanti dopo il salvataggio» in fondo al form.",
                "Il riquadro «Convocazione» dice se è stata inviata e quando («Convocazione non ancora inviata», «Convocazione inviata per mail il …», «Invito Outlook inviato il …»). Se dopo l'invio cambiano data, ora, luogo, "
                "convocati o ordine del giorno, anche modificando i punti dal dettaglio, compare subito «Convocazione da reinviare»; il pulsante diventa "
                "«Invia aggiornamento convocazione» e la mail esce come «Aggiornamento convocazione». Sotto l'avviso "
                "c'è l'elenco di cosa è cambiato (per esempio «Data: 12-11-2026 → 14-11-2026», «Convocati aggiunti: …», "
                "«Punti dell'ordine del giorno tolti: …»); per le convocazioni inviate prima del 02/11/2026 l'avviso resta generico.",
                "Durata dell'evento (Outlook e invito .ics): la «Durata» scelta; con «Predefinita (1 ora)», un'ora.",
                "Se l'incontro viene spostato a un'altra data, il promemoria del giorno prima riparte sulla data nuova.",
                "L'evento Outlook è un canale separato dalla mail: si attiva con «Calendario Outlook» nel form.",
                "L'invito .ics allegato alla mail usa l'ora italiana e l'organizzatore dell'evento Outlook (campo «Email organizzatore», "
                "altrimenti chi ha creato l'incontro); quello di annullamento elenca anche i convocati, così il calendario toglie l'evento.",
                "Ogni convocato può proporre un punto dal dettaglio di un incontro non ancora svolto («Proponi un punto all'ordine del giorno», «Proponi»): i capocommessa ricevono la notifica e lo accettano o lo rifiutano dalla lista dell'ordine del giorno, con «Accetta» e «Rifiuta».",
                "Per cambiare solo l'ordine del giorno di un incontro pianificato non serve riaprire la convocazione: si fa dal dettaglio, vedi «Il dettaglio dell'incontro». «Modifica data, sala, convocati», nel riquadro «Convocazione», riapre questa pagina.",
                "«Prepara con l'AI», in «Dalle commesse simili», cerca le commesse dello stesso cliente o P/N e propone punti da aggiungere: li scegli tu con «Aggiungi all'ordine del giorno» e compaiono subito nella lista.",
            ]),
        ],
    },
    {
        "id": "incontro",
        "titolo": "Il dettaglio dell'incontro",
        "blocchi": [
            ("p", "È la pagina di riferimento di un incontro: da qui parte tutto il resto."),
            ("p", "L'incontro è una cosa sola che cambia stato. In testa a tutte le sue pagine ci sono la testata della commessa, la barra delle tre fasi e la stessa intestazione (numero, titolo, data, sala, stato). Nel dettaglio di un incontro pianificato data e sala stanno nel riquadro «Convocazione», non nell'intestazione."),
            ("def", [
                ("Prima", "ordine del giorno, convocati e convocazione. Sotto dice «Convocazione da inviare» o «Convocazione inviata»."),
                ("Durante", "la conduzione: un punto alla volta e il registro dell'incontro. Il giorno dell'incontro dice «Oggi»."),
                ("Dopo", "esito e minuta: «Minuta da approvare», «Minuta approvata», «Minuta inviata». Finché l'incontro non è svolto apre la pagina dell'esito, poi la scheda con la minuta."),
            ]),
            ("p", "La spunta verde dice che la fase è fatta; un clic porta alla fase. Il pulsante arancione della testata fa il passo successivo."),
            ("img", (_IMG + "incontro.jpg", "Il dettaglio di un incontro pianificato, con «Percorso, attività e programmi della commessa» aperto")),
            ("p", "Prima dell'incontro (stato «Pianificato») il dettaglio è la fase «Prima», su due colonne (una sola su telefono): a sinistra l'ordine del giorno, a destra «Convocazione» e «Dagli incontri precedenti»."),
            ("def", [
                ("Ordine del giorno (fase «Prima»)", "chi gestisce la commessa lo cambia sul posto, senza ricaricare la pagina: scrivi in «Nuovo punto» e premi Invio o «+ Punto»; le frecce «Sposta su» e «Sposta giù» cambiano l'ordine; «Togli» chiede conferma e toglie il punto. Un punto su cui in conduzione sono già nati problemi, attività d'incontro o decisioni non ha «Togli». I punti non hanno tempi. Tutti gli altri vedono la lista in sola lettura."),
                ("Proposte nella lista", "le proposte dei convocati stanno sotto i punti, con chi le ha fatte: «Accetta» la fa diventare un punto (con «Proposto da»), «Rifiuta» la lascia in elenco come «Rifiutata»; la «Nota (facoltativa)» resta accanto all'esito. Chi è convocato ma non gestisce trova lì «Proponi un punto all'ordine del giorno»."),
                ("Convocazione (fase «Prima»)", "«Quando», «Sala» con lo stato della prenotazione, «Convocati» e lo stato dell'invio, con i pulsanti «Invia invito Outlook» / «Reinvia invito Outlook», «Invia convocazione per mail» / «Invia aggiornamento convocazione» / «Mail con l'ordine del giorno». Dopo una modifica all'ordine del giorno di una convocazione già inviata compare subito «Convocazione da reinviare» con l'elenco di cosa è cambiato. «Modifica data, sala, convocati» apre la pagina di convocazione. Sotto, i partecipanti."),
                ("Dagli incontri precedenti", "i problemi ancora aperti e le attività d'incontro ancora aperte della commessa nati in altri incontri, con l'incontro d'origine, il responsabile e la scadenza. «Aggiungi all'ordine del giorno» crea il punto con un clic («Problema aperto: …», «Attività aperta: …») e la voce esce dal riquadro: niente doppioni. Se togli il punto, la voce torna qui. Dal punto il problema o l'attività si chiudono con «Risolto» o «Fatta». Il riquadro non compare se non c'è niente da portare."),
                ("Nell'intestazione", "prima dell'incontro «Annulla incontro» ed «Elimina»; a incontro svolto «Aggiorna esito», «Pianifica prossimo incontro» e «Modifica incontro» (o «Correggi ordine del giorno» a minuta approvata)."),
                ("Percorso, attività e programmi della commessa", "riquadro chiuso: si apre con un clic e contiene il Percorso del kickoff, «Attività di questo incontro» e «Codici, cartelle e schede FAI»."),
                ("Attività di questo incontro", "scrivi il titolo e premi Invio: la pagina non si ricarica, il responsabile resta e si riparte dal titolo. Sotto, l'elenco delle attività nate dall'incontro. «Più opzioni» apre sotto la riga tipo e priorità, oppure «Aggiorna un'attività già creata» per correggerne date e responsabile senza crearne un'altra."),
                ("Minuta", "a incontro svolto la riga «Minuta» con «Invia minuta», «Scarica minuta PDF», «Approva e chiudi minuta». Il comando che è già nel pulsante arancione non si ripete."),
                ("Partecipanti", "convocati, email esterne e, a incontro svolto, presenti e assenti. Prima dell'incontro stanno nel riquadro «Convocazione»."),
                ("Ordine del giorno e verbale", "a incontro svolto: i punti, con la spunta di trattato e le note. Sotto un punto che riporta un problema o un'attività d'incontro c'è il loro stato; sotto ogni punto, i problemi, le attività d'incontro e le decisioni nati lì."),
                ("Problemi trovati, Decisioni, Attività d'incontro", "quello che riguarda l'incontro, con «Segna risolto» e «Segna fatta». L'etichetta «punto N» porta al punto da cui la voce è nata. Prima dell'incontro qui c'è solo quello che è nato in questo incontro: il resto è nei punti o in «Dagli incontri precedenti»."),
                ("Modifiche", "in fondo, riquadro chiuso: convocazione ed esito modificati, minuta approvata o riaperta, annullamento, con chi, quando, «prima → dopo» e il motivo."),
                ("Due persone sullo stesso incontro", "se mentre modifichi la convocazione o l'esito qualcun altro salva (anche una nota in «Conduci incontro»), il salvataggio si ferma e chiede se ricaricare o salvare comunque: le note prese in riunione non si perdono più."),
            ]),
            ("img", (_IMG + "incontro_opzioni.jpg", "«Più opzioni» aperto sotto la riga: tipo e priorità")),
        ],
    },
    {
        "id": "annullamento",
        "titolo": "Annullare o eliminare un incontro",
        "blocchi": [
            ("ul", [
                "«Annulla incontro» (solo per incontri pianificati) chiede il motivo, toglie l'evento dal calendario Outlook "
                "e, se la casella «Avvisa i convocati via email» resta spuntata, manda ai convocati l'avviso di annullamento con il motivo.",
                "Un incontro annullato si riprogramma da «Modifica incontro», riportando lo stato a «Pianificato»: "
                "la convocazione torna «da inviare», perché i convocati hanno ricevuto l'annullamento.",
                "«Elimina» compare solo per gli incontri mai svolti e senza decisioni. Un incontro svolto non si elimina: "
                "con lui sparirebbero verbale e decisioni.",
            ]),
        ],
    },
    {
        "id": "conduzione",
        "titolo": "Condurre l'incontro",
        "blocchi": [
            ("p", "«Inizia l'incontro» (o la fase «Durante») apre la schermata da usare durante la riunione, un punto alla volta. In alto i punti trattati."),
            ("passi", [
                "Presenti: apri «Presenti 0 su N» e spunta chi c'è. Il dato si salva subito e vale anche per l'esito e la minuta.",
                "Su ogni punto scrivi la nota: si salva da sola. Il punto su cui scrivi o clicchi diventa il punto in discussione (bordo azzurro).",
                "Un punto «Problema aperto: …» o «Attività aperta: …» riporta una voce di un incontro precedente: sotto il titolo vedi responsabile, scadenza e stato, e la chiudi subito con «Risolto» o «Fatta». Il punto risulta trattato da solo; «Riapri» lo rimette com'era.",
                "Serve del lavoro? «+ Nuova attività» sul punto (parte dal titolo del punto, poi responsabile, inizio e fine; «Crea e collega»), oppure scegli un'attività già esistente in «Attività collegata».",
                "I punti che vengono dal Percorso del kickoff («Arrivo materiali: da assegnare», «Macchina: in ritardo»...) hanno «Assegna la tappa»: titolo, responsabile e date, poi «Crea e apri i collegamenti». Nasce l'attività della tappa, collegata al punto, con notifica e mail a chi la riceve, e si apre nel pannello laterale sul riquadro «Collegamenti»: lì colleghi macchina, attrezzatura, utensili, programmi o FAI senza lasciare la riunione. La nota del punto si salva da sola, anche quando esci dal campo o apri il pannello.",
                "Quello che emerge mentre si parla va nel «Registro dell'incontro», a destra (sugli schermi stretti sopra i punti): scegli Problema, Attività d'incontro, Decisione o Attività del piano, controlla il punto (è quello in discussione, oppure «Nessun punto in particolare»), scrivi e premi Invio.",
                "Più rapido dal punto: «+ Problema», «+ Attività d'incontro», «+ Decisione» in fondo alla scheda del punto preparano il registro per quel punto.",
                "Ogni voce registrata compare sotto il suo punto e nel registro, divisa in «Problemi trovati», «Attività d'incontro», «Decisioni» e «Attività del piano create»; problemi e attività d'incontro si chiudono da lì con «Risolto» o «Fatta».",
                "A fine riunione premi «Termina l'incontro»: si apre l'esito.",
            ]),
            ("img", (_IMG + "conduci.jpg", "Conduci incontro: i punti e il registro dell'incontro")),
            ("ul", [
                "Ogni modifica si salva da sola e solo sul punto toccato.",
                "«Aggiungi un punto» inserisce un argomento nato in riunione: entra nell'ordine del giorno, quindi conta per spunte e minuta.",
                "Il responsabile di un'attività, di un'attività d'incontro o di un problema registrati riceve subito una notifica.",
                "Le attività entrano nel Piano; attività d'incontro e problemi rientrano da soli nell'ordine del giorno del prossimo incontro; le decisioni finiscono nel registro di commessa.",
            ]),
        ],
    },
    {
        "id": "esito",
        "titolo": "Registrare l'esito e la minuta",
        "blocchi": [
            ("passi", [
                "Apri la fase «Dopo» (o «Termina l'incontro» dalla conduzione).",
                "Presenze: togli la spunta a chi non si è presentato; aggiungi chi c'era e non era convocato.",
                "Ordine del giorno e verbale: spunta i punti trattati e scrivi cosa è emerso. Spunte e note si salvano subito.",
                "Problemi trovati: spunta «risolto» su quelli chiusi e aggiungi i nuovi con «Aggiungi problema». Quelli registrati in conduzione sono già qui.",
                "Decisioni: «Aggiungi decisione», con motivazione, chi ha deciso e impatto.",
                "Attività: spunta quelle completate e aggiungi le nuove con «Aggiungi attività»: chi fa cosa entro quando.",
                "Problemi, decisioni e attività nuovi hanno il menu del punto («Nessun punto in particolare» o «Punto N. …»): così compaiono sotto quel punto nel dettaglio e nella minuta.",
                "Premi «Registra esito» in fondo: l'incontro passa a «Svolto».",
                "Nella scheda, ora in fase «Dopo», premi «Approva la minuta» e poi «Invia la minuta» (il pulsante arancione cambia da solo); nella riga «Minuta» ci sono anche il PDF e l'invio prima dell'approvazione.",
            ]),
            ("img", (_IMG + "esito.jpg", "La pagina esito")),
            ("ul", [
                "«Attività di questo incontro» c'è anche qui: Invio salva l'attività e non registra l'esito.",
                "Problemi e attività d'incontro hanno responsabile e scadenza; finché restano aperti tornano nell'ordine del giorno degli incontri successivi.",
                "«Note generali» è solo per ciò che non riguarda un punto in particolare.",
                "Le decisioni non si riscrivono: se una è sbagliata, se ne registra una nuova che la supera.",
                "I vecchi campi di testo libero (ordine del giorno testuale, problemi aperti, next steps) restano consultabili "
                "negli incontri storici ma non si compilano più.",
                "«Approva e chiudi minuta» la segna come approvata e mette l'esito in sola lettura. Dopo l'approvazione solo il capocommessa della commessa (o l'amministratore del modulo) vede «Correggi minuta», «Riapri minuta» e «Correggi ordine del giorno». «Correggi minuta» apre l'esito con il campo «Motivo della correzione» (obbligatorio): «Salva correzione» lascia la minuta approvata e mette motivo e campi cambiati nelle Modifiche dell'incontro; se la minuta era già stata inviata, rimandala con «Invia aggiornamento minuta». «Riapri minuta» (anche lei con motivo) la torna a bozza, da riapprovare.",
                "Dopo «Invia minuta» il dettaglio dice quando è partita. Se poi cambiano verbale, ordine del giorno, decisioni o attività compare «La minuta è cambiata dopo l'invio» e il pulsante diventa «Invia aggiornamento minuta»: la mail esce con oggetto «Aggiornamento minuta».",
                "Salvare l'esito due volte non raddoppia le attività d'incontro: un'attività d'incontro aperta con lo stesso titolo e lo stesso responsabile nello stesso incontro non viene ricreata.",
                "«Invia minuta» la manda ai presenti, con gli assenti in copia e il PDF allegato.",
            ]),
            ("img", (_IMG + "incontro_svolto.jpg", "Un incontro svolto: minuta, problemi, decisioni e attività")),
        ],
    },
    {
        "id": "azioni-problemi",
        "titolo": "Attività d'incontro, problemi e attività del piano: come si legano",
        "blocchi": [
            ("p", "Un'attività d'incontro o un problema restano voci dell'incontro; quando servono date e pianificazione vi si collega un'attività."),
            ("ul", [
                "Il responsabile di un'attività d'incontro o di un problema li chiude da sé, dal dettaglio incontro o da «Le mie attività», "
                "senza passare da chi gestisce la commessa.",
                "Ogni problema, attività d'incontro o decisione ricorda il punto dell'ordine del giorno da cui è nato: lo si vede come «punto N» "
                "nel dettaglio, nell'esito e nel Registro attività («Incontro 2 · punto 3 «Materiali»»).",
                "Un problema o un'attività d'incontro ancora aperti tornano come punto nel prossimo incontro e lì si chiudono in conduzione.",
                "Se l'attività collegata viene completata, l'attività d'incontro o il problema si chiudono da soli.",
                "Il lunedì il promemoria KICK-OFF elenca le attività d'incontro e i problemi scaduti e quelli in scadenza nei 7 giorni.",
            ]),
        ],
    },
    {
        "id": "cruscotto",
        "titolo": "Le mie commesse (cruscotto)",
        "blocchi": [
            ("p", "«Le mie commesse», nella barra del modulo, elenca le commesse dove sei capocommessa (o hai pieni poteri da Impostazioni), una riga ciascuna: tappe a posto su 9 con quelle in ritardo, consegna con «a rischio», scostamento dal piano, prossimo incontro, spostamenti da decidere e il passo più urgente. In cima le commesse con più problemi. Un clic apre la Panoramica."),
            ("p", "Filtri: «Aperte» e «Chiuse»; chi amministra il modulo vede anche «Tutte le commesse»."),
        ],
    },
    {
        "id": "mie-azioni",
        "titolo": "Le mie attività",
        "blocchi": [
            ("p", "La pagina «Le mie attività» raccoglie tutto quello di cui sei responsabile, su tutte le commesse che puoi vedere: "
                  "attività del piano, attività e problemi degli incontri, programmi e FAI. È il punto dove chi riceve un'attività la gestisce; "
                  "ci porta il pulsante della mail di assegnazione. Nella dashboard del portale la colonna «Le mie attività KICK-OFF» mostra le prime, scadute in testa."),
            ("ul", [
                "Filtri: Aperte, Chiuse, Tutte; tipo (attività del piano, attività d'incontro, problemi, programmi e FAI); scadenza (Scadute, In scadenza entro 7 giorni, Senza scadenza); "
                "commessa; ricerca nel testo.",
                "Le righe sono le stesse del registro della commessa, con la colonna «Commessa»: per le attività lo stato si cambia dalla tendina («Da fare», «In corso», «Completata») e la scadenza dalla data; chi deve chiedere lo spostamento vede sotto la data il motivo (facoltativo) e «Chiedi». Il titolo apre la scheda, «⋯» il menu delle attività d'incontro rapide.",
                "«Fatta» o «Risolto» chiudono le attività d'incontro e i problemi, «Riapri» li riporta aperti.",
                "«Raggruppa»: Nessuno, Stato, Responsabile. Più di 40 voci: «Successive» e «Precedenti» in fondo.",
            ]),
            ("img", (_IMG + "mie_azioni.jpg", "Le mie attività")),
        ],
    },
    {
        "id": "registro-azioni",
        "titolo": "Registro attività della commessa",
        "blocchi": [
            ("p", "Nella commessa, la sezione «Piano» si apre sulla vista «Elenco»: mostra in un solo elenco attività, sotto-attività e quanto deciso negli incontri (problemi e attività d'incontro)."),
            ("ul", [
                "«Linea del tempo»: una barra per attività con data, «oggi» e gli incontri; la barra apre l'attività, «Apri il Piano» porta al Piano completo.",
                "Prima riga, «Aggiungi un'attività e premi Invio»: titolo, responsabile e scadenza facoltativi, «Aggiungi».",
                "Stato e scadenza di un'attività si cambiano dalla riga: «Da fare», «In corso», «Completata» e la data in «Scadenza». Li vede chi gestisce la commessa e l'incaricato sulle sue attività. Numeri, linea del tempo ed elenco si aggiornano subito.",
                "Se gli spostamenti di data richiedono l'approvazione, la nuova scadenza dell'incaricato diventa una richiesta al capocommessa e il messaggio lo dice.",
                "Pulsanti sopra l'elenco: «Tutte», «Le mie», «In ritardo», «Da confermare» (attività che aspettano la minuta per avvisare il responsabile), «Senza responsabile». Le attività chiuse non spariscono: stanno in fondo, barrate, sotto «Completate e chiuse».",
                "Filtri per tipo, responsabile, scadenza e testo. I riquadri in alto contano sempre tutto il registro, la tabella mostra il filtrato.",
                "«Raggruppa»: Nessuno, Stato (In ritardo, In corso, Da fare…) o Responsabile. Più di 40 voci: «Successive» e «Precedenti» in fondo.",
                "Nota e collegamento dalla riga, per chi gestisce la commessa: «✎ Aggiungi nota» o «✎ Nota» apre il riquadro con «Salva la nota»; «↳ Collega» e poi un clic sulla riga che viene prima (o trascinandolo sopra) crea «↳ dopo …»; la × lo toglie. Si collegano solo attività della stessa commessa.",
            ]),
            ("img", (_IMG + "registro_azioni.jpg", "Il registro attività di una commessa")),
        ],
    },
    {
        "id": "decisioni",
        "titolo": "Registro decisioni",
        "blocchi": [
            ("p", "Raccoglie tutte le decisioni della commessa, con motivazione, chi ha deciso e impatto (Basso, Medio, Alto). Si apre dalla sezione «Incontri» della commessa, vista «Decisioni», o dal link «Registro di commessa» nel dettaglio di un incontro."),
            ("p", "Le decisioni si registrano nella pagina esito o nel Registro dell'incontro in conduzione, finiscono nella minuta e non si riscrivono: una decisione si supera con una nuova."),
        ],
    },
    {
        "id": "elenco-incontri",
        "titolo": "Elenco e calendario incontri",
        "blocchi": [
            ("p", "La voce «Calendario» mostra gli incontri del mese; l'elenco raccoglie tutti gli incontri a cui hai accesso."),
            ("ul", [
                "«I miei» comprende gli incontri in cui sei convocato, in copia, presente, che hai creato o della cui commessa fai parte del team.",
                "Filtri: stato, periodo (Prossimi 7 giorni, Da oggi in poi, Passati), esito e minuta "
                "(Esito da registrare, Minuta da approvare, Minuta approvata), commessa e ricerca nel verbale.",
            ]),
            ("img", (_IMG + "elenco_incontri.jpg", "L'elenco degli incontri")),
        ],
    },
    {
        "id": "da-gestire",
        "titolo": "Da gestire",
        "blocchi": [
            ("p", "«Da gestire» ha una riga per commessa, le più urgenti in cima (contano soprattutto scadute e problemi aperti). In alto la ricerca e «Portfolio» (tutte le commesse) o «Le mie» (attività tue o che segui, problemi e attività d'incontro a tuo nome)."),
            ("def", [
                ("Etichette rosse", "«N scadute» (attività, problemi e attività d'incontro oltre la scadenza) e «N problemi aperti»."),
                ("Etichette arancio", "«N non assegnate», «N senza data», «N ferme da più di 7 giorni» e «manca VRF / Incontro kickoff / Team / Piano attività» (quello che serve per l'avvio)."),
                ("Vedi N", "apre la riga con l'elenco delle voci: un clic porta dove si risolve. Di base è aperta la prima commessa; il nome apre la Panoramica."),
            ]),
            ("img", (_IMG + "da_gestire.jpg", "La pagina «Da gestire»")),
        ],
    },
    {
        "id": "copia",
        "titolo": "Copiare una commessa e importare da Excel",
        "blocchi": [
            ("def", [
                ("Copia VRF", "nel menu «···» della riga del portfolio: crea un nuovo kickoff con gli stessi dati, lo stesso team e il file VRF."),
                ("Copia senza P/N", "come sopra, ma svuota il P/N della commessa e del file VRF. Utile per un particolare simile."),
                ("Import Excel", "nel portfolio: «Scarica template .xlsx», compilalo e caricalo. L'anteprima mostra cosa verrà importato prima di confermare."),
            ]),
        ],
    },
    {
        "id": "promemoria",
        "titolo": "Promemoria automatici",
        "blocchi": [
            ("ul", [
                "I convocati ricevono il promemoria dell'incontro il giorno lavorativo precedente: il venerdì per un incontro del lunedì, "
                "prima di un festivo per il giorno dopo.",
                "Il lunedì arriva il riepilogo di attività d'incontro e problemi scaduti e in scadenza nella settimana.",
                "Più avvisi per la stessa persona nello stesso giorno arrivano in una sola email.",
            ]),
            ("nota", "Le notifiche nel portale rispettano le preferenze dell'utente e l'interruttore generale delle notifiche."),
        ],
    },
    {
        "id": "permessi",
        "titolo": "Chi può fare cosa",
        "blocchi": [
            ("p", "Vedi le commesse del tuo perimetro: quelle dove sei nel team o convocato a un incontro, più quelle che i tuoi permessi aprono."),
            ("p", "Pieni poteri: il capocommessa della commessa (i ruoli si scelgono in Impostazioni → «Poteri e avvisi») e le persone indicate lì modificano tutto, date comprese, senza chiedere a nessuno."),
            ("p", "Chi ha un'attività senza pieni poteri la porta avanti (Inizia, Fatta, avanzamento, note, programma), ma non cambia responsabile, priorità o commessa, non la annulla e non riapre un'attività annullata (lo fa il capocommessa); una sua attività completata la riapre con «Riapri». Dal Gantt l'incaricato chiede solo lo spostamento delle date: stato e avanzamento non cambiano da lì. Le date le chiede: cambia «Inizio» o «Fine richiesta» nella scheda (o trascina la barra nel Gantt), scrive il motivo e preme «Chiedi». Le date restano com'erano finché un capocommessa non decide dalla scheda o da «Le mie attività» → «Spostamenti da decidere»: approva (anche con date diverse) o rifiuta, con una nota. Decide il primo che risponde; tutto resta nello «Storico» dell'attività."),
            ("p", "Spostamento date: chi lo chiede riceve l'esito in campanella e per mail; se ritira la richiesta, chi doveva decidere lo sa (campanella e mail)."),
            ("p", "Quando il capocommessa preme «Approva», le attività collegate che vengono dopo si spostano in avanti come se avesse trascinato lui la barra: solo in avanti (se la precedente viene anticipata restano ferme) e solo quelle ancora aperte. Prima di decidere lo vede: nel riquadro «Richiesta di spostamento» della scheda attività e in «Spostamenti da decidere» di «Le mie attività» compare «Approvando si spostano in avanti anche:» con ogni attività, i giorni di slittamento e le date nuove. L'anteprima vale per le date chieste: approvando con date diverse lo slittamento si ricalcola. I responsabili delle attività spostate ricevono l'avviso di cambio data e la modifica resta nella Cronologia di ciascuna."),
            ("p", "Il pulsante «⋯» accanto a ogni attività (nel Percorso, tra le attività dell'incontro, in «Le mie attività») apre il pannello laterale delle modifiche rapide: date (per chi non ha pieni poteri diventa «Chiedi lo spostamento», con il motivo), responsabile, priorità (Bassa, Media, Alta), annulla con un motivo obbligatorio che resta nei commenti, riapri. Il menu mostra solo quello che puoi fare."),
            ("p", "Quando cambiano date, priorità, stato o responsabile di un incarico, ricevono la notifica (e la mail, se il flusso è acceso) l'incaricato e il capocommessa, o chi è scelto in «Poteri e avvisi». Chi perde un incarico riceve «Non sei più responsabile». Chi fa la modifica non viene avvisato."),
            ("def", [
                ("Chi gestisce la commessa", "chi l'ha creata, chi ha i permessi di amministrazione del modulo e i ruoli con «Modifica tutto»: modifica dati e team, VRF, incontri, minute e piano."),
                ("Chi ha un'attività", "con «Modifica solo i task assegnati» aggiorna le proprie attività e vede il resto."),
                ("Il responsabile di un'attività d'incontro o di un problema", "li chiude da sé, anche senza gestire la commessa."),
                ("Un convocato", "vede l'incontro e può proporre un punto all'ordine del giorno."),
            ]),
            ("nota", "Se ti manca un pulsante che ti serve, chiedilo a chi gestisce il modulo: lo trova in Impostazioni › Accessi."),
        ],
    },
    {
        "id": "impostazioni",
        "titolo": "Impostazioni (per chi gestisce il modulo)",
        "blocchi": [
            ("def", [
                ("Configurazione", "email e preavviso delle notifiche di scadenza, «Giorni avviso» e «Giorni blocco» del VRF (9999 toglie il blocco), verifica disponibilità degli asset, destinatari in copia predefiniti."),
                ("Riepilogo", "il quadro del modulo."),
                ("Ruoli operativi", "catalogo dei ruoli e assegnazione delle persone: sono le liste del team. «Da anagrafica (Reparti)» legge i Caporeparto dai reparti; «Manuale» li assegna a mano."),
                ("Accessi", "per ogni ruolo e per la singola persona: Vede tutto, Modifica solo i task assegnati, Modifica tutto."),
                ("Promemoria", "i promemoria programmati delle attività: si eliminano, si rimandano o si inviano subito."),
                ("Tipi attivita", "le tipologie di attività e i campi extra del form, con il ruolo dedicato e «Richiede»: il programma CAM, il programma CMM o il FAI che l'attività deve produrre."),
                ("Modelli ODG", "punti ricorrenti da caricare nella convocazione. Un punto per riga."),
                ("FAI", "motivi per cui serve il FAI e tipo proposto, tipi di piano, stati e mesi delle scadenze. Una voce già usata non si elimina: si disattiva."),
                ("Record", "ricerca ed eliminazione di kickoff e attività: serve una motivazione e non si torna indietro."),
                ("Log attivita", "il registro delle operazioni del modulo."),
            ]),
            ("img", (_IMG + "impostazioni.jpg", "Le impostazioni del modulo")),
        ],
    },
    {
        "id": "problemi",
        "titolo": "Se qualcosa non va",
        "blocchi": [
            ("def", [
                ("Non vedo una commessa", "non sei nel team e non hai permessi su di lei: chiedi di essere aggiunto da «Modifica kickoff»."),
                ("Non riesco a creare attività: kickoff bloccato", "compila la scheda VRF o segnala «Non richiesto per questo kickoff»."),
                ("«Conferma e genera xlsx» non crea il file", "il messaggio elenca i rischi senza Probabilità: sceglila per tutti i 9, N/A se non si applica."),
                ("La persona non è nell'elenco del team", "le liste vengono dai ruoli operativi: chi gestisce il modulo la aggiunge in Impostazioni › Ruoli operativi."),
                ("Ho salvato l'incontro ma nessuno ha ricevuto niente", "salvare non invia email: premi «Invia convocazione» nel dettaglio."),
                ("Compare «La data fine non può precedere la data inizio»", "correggi anche l'Inizio: quello proposto è il giorno dopo l'ultima fine in piano."),
                ("«Elimina» non c'è su un incontro", "un incontro svolto o con decisioni non si elimina. Se non si terrà, usa «Annulla incontro»."),
                ("Non posso più modificare l'esito", "la minuta è approvata: la corregge il capocommessa con «Correggi minuta» (resta approvata) o la riapre con «Riapri minuta», sempre con un motivo."),
            ]),
        ],
    },
]
