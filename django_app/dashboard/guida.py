"""Guida d'uso della home di NOVICROM HUB (pulsante «? Guida» nella barra delle stanze).

Testo semplice, niente HTML: il template lo mostra con l'autoescape e
l'assistente AI lo indicizza da qui (``ai_assistant.guide_portale``).

Blocchi di una sezione: ("p", testo) paragrafo, ("ul", [voci]) elenco,
("nota", testo) riquadro di attenzione, ("def", [(termine, spiegazione)]).
Una sezione con ``"solo_admin": True`` si vede solo agli amministratori del
portale (``core.guide_moduli.puo_vedere_admin``): ``sezioni_per`` la toglie agli
altri, e l'assistente AI non la indicizza nel testo della home (la stessa
materia è nel capitolo admin del Centro guide, già riservato).
Le etichette citate sono quelle visibili nella home: se ne cambia una, va
aggiornata anche qui.
"""
from __future__ import annotations

from dashboard.azioni_rapide import AZIONI_MAX
from dashboard.views_home_portale import SAPERE_CATALOGHI_HOME, SELF_HELP_NUOVA_GIORNI

DOC_TITOLO = "Home del portale"

SEZIONI: list[dict] = [
    {
        "id": "struttura",
        "titolo": "Come è fatta la home",
        "blocchi": [
            ("p", "La home ha due parti. A sinistra c'è una colonna fissa con il tuo riepilogo; "
                  "a destra ci sono quattro stanze, che si aprono dalle schede in alto: "
                  "Oggi, Sapere, Persone & sicurezza e Moduli."),
            ("ul", [
                "Il numero accanto al nome della stanza conta cosa c'è dentro: le attività per «Oggi», "
                "le risorse self-help per «Sapere», i moduli disponibili per «Moduli».",
                "La home riapre l'ultima stanza che hai usato su questo browser, oppure quella scelta in «⚙ Personalizza».",
                "Ogni stanza ha un indirizzo diretto da salvare o condividere: aggiungi #oggi, #sapere, "
                "#persone o #moduli all'indirizzo della home.",
                "Con la tastiera, le frecce sinistra e destra passano da una stanza all'altra.",
            ]),
        ],
    },
    {
        "id": "polso",
        "titolo": "La colonna di sinistra",
        "blocchi": [
            ("p", "La colonna resta visibile in tutte le stanze."),
            ("def", [
                ("Saluto e ruolo", "il tuo nome, il ruolo attivo e il reparto."),
                ("Ora e data", "l'ora si aggiorna da sola; sotto, il riepilogo delle attività assegnate "
                 "e delle richieste in approvazione."),
                ("Priorità", "Anomalie aperte, Ticket attivi, Task in corso e Approvazioni. "
                 "Un clic apre il modulo."),
                ("I miei preferiti", "i moduli che hai segnato con ☆ nella stanza «Moduli», nell'ordine in cui li hai scelti. "
                 "Al massimo 12."),
                ("Azioni rapide", "scorciatoie verso le pagine che usi di più. Se nessuno le ha scelte vedi lo standard: "
                 "Le mie attività e Scadenzario, poi, se puoi farlo, Segnala anomalia, Nuovo ticket, Richiedi permesso, "
                 "Segnala near miss, Nuova voce di diario, Nuovo task, Richiedi DPI e Chiedi all'assistente (al massimo 6). "
                 "L'amministratore può impostarle per tutti, per il tuo ruolo o solo per te; tu puoi cambiarle da «⚙ Personalizza». "
                 "Compaiono sempre e solo le pagine che i tuoi permessi ti fanno aprire."),
                ("Emergenza", "il numero unico 112 e chi coordina le emergenze, preso dall'organigramma della sicurezza."),
            ]),
        ],
    },
    {
        "id": "personalizza",
        "titolo": "Personalizzare la home",
        "blocchi": [
            ("p", "Pulsante «⚙ Personalizza», a destra delle stanze. Le scelte valgono per te, su qualsiasi computer o telefono."),
            ("def", [
                ("Stanza di apertura", "«L'ultima che ho aperto» (comportamento normale) oppure sempre Oggi, Sapere, "
                 "Persone & sicurezza o Moduli. Un indirizzo con #stanza vince comunque."),
                ("Riquadri da mostrare", "togli la spunta ad Azioni rapide, Il tuo brief di oggi, News aziendali o (solo per chi "
                 "gestisce le consegne DPI) Banco consegne DPI o (solo per chi ha il permesso) Formazione del giorno per nasconderli. "
                 "Emergenza e Priorità restano sempre visibili."),
                ("Azioni rapide", f"in fondo al pannello vedi la tua lista e da dove arriva (Scelte da te, Impostate "
                 f"dall'amministratore, Predefinite del tuo ruolo, Predefinite del portale o Standard del portale). "
                 f"«+ Aggiungi…» propone le azioni (es. Segnala anomalia) e i moduli del menu in alto («Apri un modulo») che puoi aprire; "
                 f"↑ e ↓ cambiano l'ordine, ✕ toglie la voce. Al massimo {AZIONI_MAX}. «Salva» la rende la tua lista; "
                 f"«Torna alle predefinite» la cancella e torni a quella del ruolo o del portale."),
                ("Preferiti", "nella stanza «Moduli» tocca ☆ su una tessera: diventa ★ e il modulo compare in «I miei preferiti». "
                 "Tocca ★ per toglierlo. Un modulo che non puoi più aprire sparisce dai preferiti da solo."),
                ("Rifai il tour", "rivede il giro di benvenuto della barra in alto e della home."),
            ]),
            ("nota", "Il giro di benvenuto parte da solo la prima volta che apri la home; chiudendolo non ricompare."),
        ],
    },
    {
        "id": "oggi",
        "titolo": "Stanza «Oggi»",
        "blocchi": [
            ("ul", [
                "«Banco consegne DPI» (in cima, solo per chi gestisce le consegne DPI, per esempio il Magazzino): numeri del banco, "
                "le prime 6 persone da servire con «Consegna», la ricerca «Chi è al banco?» e «Consegna diretta». "
                "Tutto porta alla pagina DPI → Banco consegne.",
                "«Formazione del giorno» (solo per chi ha il permesso «Formazione - Formazione del giorno», di solito "
                "l'amministrazione): chi ha partecipato a un corso dall'ultimo giorno lavorativo a ieri, con persone, corsi, "
                "completati o test superati, test non superati, quanti dal link aperto sono da abbinare e le prime 6 righe. "
                "Si aggiorna ogni 10 minuti; «Apri il riepilogo» porta alla pagina Formazione del giorno.",
                "«Le mie attività» si carica un attimo dopo il resto della pagina (intanto vedi «Carico le tue attività…»), "
                "poi compare anche il numero sulla linguetta «Oggi». Per chi esegue le manutenzioni la prima sezione è «Manutenzione»: interventi urgenti, manutenzioni e adempimenti scaduti o entro 7 giorni, tuoi o di nessuno, "
                "con «Registra» e «✓ Fatta oggi»; «Apri Da fare →» porta all'elenco completo. Raccoglie le cose che aspettano una tua azione, dai vari moduli: KICK-OFF "
                "(attività, anche senza commessa, sotto-attività, azioni, problemi, programmi e FAI assegnati a te), ordini di lavoro assegnati, «Assenze della squadra» (le richieste da accettare e, sotto, quelle già accettate in corso o in arrivo, con il riepilogo «N da accettare · N accettate»), ticket "
                "(aperti da te o per tuo conto, assegnati a te o in cui hai fatto un intervento, e quelli del tuo team che nessuno ha ancora preso), anomalie, non conformità, procedure da leggere, «DPI da gestire» (richieste da approvare, scarpe da ordinare per l'operatore incaricato, consegne da preparare per chi riceve l'avviso), richieste DPI, corsi e-learning, "
                "refresh abilitazioni macchina, «Approvazioni e richieste» (modifiche SGI, approvazioni dei flussi, richieste di visita da decidere, richieste di spostamento date del KICK-OFF, segnalazioni di modifica dei documenti CN-SGI per chi le gestisce, rilevazioni di sicurezza dell'ultimo anno in attesa dell'approvazione RLS o della chiusura RSPP), "
                "«Altre voci assegnate a te» (schede di sicurezza da leggere, manutenzioni programmate tue scadute o entro 30 giorni e non ancora in un ordine di lavoro, inserimenti in corso con le voci di onboarding da fare, segnalazioni del Suggestion Corner da classificare per il team SMS, MOD.133 e specifiche, registro OFI, CAR, obiettivi del riesame, Suggestion Corner, attrezzature, checklist chiusure) "
                "e «Le mie scadenze» (scadute ed entro 30 giorni, senza ripetere le voci già elencate). I riquadri in alto filtrano Scadute ed Entro 7 giorni, i pulsanti filtrano per modulo, "
                "la ricerca cerca nei titoli e «Per urgenza» mette tutte le voci in un unico elenco. Azioni, problemi, programmi e FAI si chiudono dalla riga con «Fatto» o «Risolto», "
                "e «Annulla» li riapre. «Apri modulo →» porta al modulo. I moduli senza voci stanno nella riga «Niente da fare in» in fondo. "
                "Contano solo le voci tue: anche un amministratore o un ruolo che vede tutto (per esempio IT o Direzione) trova qui ciò che è assegnato a lui o aspetta lui, "
                "non tutto ciò che può aprire; lo stesso vale per il pulsante «N da approvare».",
                "Il pulsante «N da approvare» nella barra in alto somma tutto ciò che aspetta una tua decisione (assenze della squadra, DPI da approvare, "
                "approvazioni dei flussi, richieste di visita, spostamenti date, modifiche SGI, segnalazioni di modifica, rilevazioni di sicurezza): "
                "passandoci sopra dice quante per tipo; con un tipo solo apre quella pagina, con più tipi apre «Le mie attività».",
                "«Il tuo brief di oggi» è un riepilogo preparato dall'assistente AI. Se lo hai aperto negli ultimi 14 giorni lo trovi già pronto dalle 6:10 (l'ora in fondo dice quando è stato preparato); altrimenti si prepara alla prima apertura, in qualche secondo. Il pulsante ↻ lo rigenera con i dati di adesso.",
                "«News aziendali» mostra le ultime comunicazioni; «Vedi tutte →» apre l'archivio.",
            ]),
        ],
    },
    {
        "id": "sapere",
        "titolo": "Stanza «Sapere»",
        "blocchi": [
            ("p", "Qui ci sono le risorse da consultare in autonomia, in quattro riquadri."),
            ("ul", [
                "«Cerca in Sapere»: scrivi una parola, un codice o una domanda. Compaiono risorse e cataloghi (per titolo, "
                "descrizione, nome del file o categoria), procedure CN-SGI e i passi di guide, procedure, documenti e dispense "
                "che contengono quelle parole, anche dentro i PDF. L'ultima riga, «Chiedi all'Assistente», apre l'Assistente AI con la tua frase.",
                "«Per te»: quante procedure hai da leggere (il collegamento apre l'elenco), le nuove revisioni CN-SGI degli ultimi 30 giorni "
                f"e le risorse pubblicate negli ultimi {SELF_HELP_NUOVA_GIORNI} giorni (scritta «NUOVA»). Se non c'è niente di nuovo il riquadro non compare.",
                "«Percorsi»: i cataloghi per argomento (per esempio «Primo giorno in azienda»), la libreria CN-SGI e «Corsi e dispense». "
                f"Qui ne vedi al massimo {SAPERE_CATALOGHI_HOME}; «Tutti i cataloghi →» apre l'elenco completo.",
                "«Consultazione»: un solo scaffale con le risorse self-help (copertina con immagine, oppure colore e icona della categoria; "
                "in basso a destra il tipo: Documento, Link, Pagina) e i documenti e collegamenti aziendali (copertina grigia). "
                "Titolo e descrizione stanno sotto la copertina. I pulsanti in alto filtrano per categoria; "
                "quando una categoria ha più voci di quelle mostrate, l'ultima copertina «+N altri» apre la bacheca completa.",
            ]),
            ("p", "Vedi solo i cataloghi e le risorse aperti al tuo ruolo: senza ruoli assegnati sono visibili a tutti. "
                  "Una pagina del portale dentro un catalogo si apre solo se hai il permesso per quella pagina."),
            ("p", "Risorse e cataloghi si trovano anche da «Cerca o vai a…» (per titolo, descrizione, nome del file o categoria) "
                  "e l'Assistente AI ne legge il contenuto, compreso il testo dei PDF e dei file Word caricati e delle dispense dei corsi: "
                  "anche lì solo quelli aperti al tuo ruolo. Una risorsa nuova o modificata entra nell'indice dell'assistente entro pochi minuti."),
        ],
    },
    {
        "id": "persone",
        "titolo": "Stanza «Persone & sicurezza»",
        "blocchi": [
            ("p", "Mostra chi si occupa della sicurezza sul lavoro. I dati vengono dall'organigramma della sicurezza "
                  "in Anagrafica (ambito «Sicurezza ISO 45001» del catalogo ruoli): non si inseriscono a mano nella home."),
            ("def", [
                ("Le tue persone di riferimento", "il preposto del tuo reparto, evidenziato in arancione, e una persona "
                 "per ciascuna figura di servizio e di rappresentanza (RSPP, ASPP, medico competente, RLS)."),
                ("Organigramma della sicurezza", "una scheda per ogni persona e incarico, con reparto ed email aziendale."),
                ("Responsabilità", "una tessera per ruolo. Un clic la apre e mostra i compiti, presi dalla descrizione "
                 "del ruolo, e le persone che lo ricoprono. «Posizione scoperta» indica un ruolo senza persone."),
            ]),
            ("nota", "Il tuo preposto è trovato confrontando il tuo reparto in anagrafica con il reparto dei preposti "
                     "(o con il nome del ruolo, per esempio «Preposto CNC»). Se non compare, il reparto in anagrafica "
                     "è vuoto o diverso: chiedi all'ufficio personale di correggerlo."),
            ("p", "Si vedono solo nome, ruolo, reparto ed email aziendale. Gli ex dipendenti non compaiono."),
        ],
    },
    {
        "id": "moduli",
        "titolo": "Stanza «Moduli»",
        "blocchi": [
            ("p", "È lo stesso elenco di «Moduli» nel menu in alto: stesse aree, stesse voci, stessi nomi e stesso ordine. "
                  "Le voci che nella barra stanno fuori dalle aree (es. Tickets) sono in fondo, in «Accesso diretto»."),
            ("ul", [
                "Il riquadro a destra della tessera mostra il numero principale del modulo, per esempio le anomalie aperte. "
                "Conta solo i dati che puoi vedere: i tuoi (o del tuo team) se il tuo ruolo non vede tutto; "
                "una tessera senza numero vuol dire che il totale è riservato a chi vede tutta l'azienda.",
                "Se la tessera ha dei numeri, un clic apre un pannello con tutti i numeri e «Vai al modulo →»; "
                "senza numeri apre subito la pagina. Anche «Anomalie» si apre subito. "
                "I numeri di formazione e visite mediche stanno nella tessera dell'anagrafica.",
                "Comanda il menu: se una voce manca qui, manca anche nella barra in alto. "
                "Le voci si aggiungono, si tolgono e si riordinano da Admin portale → «Menu del portale» (gli amministratori ci arrivano anche da «⚙ Gestisci menu e moduli», in cima alla stanza); "
                "ognuno vede solo quelle che i suoi permessi gli fanno aprire.",
            ]),
        ],
    },
    {
        "id": "gestione",
        "titolo": "Per chi gestisce i contenuti",
        "solo_admin": True,
        "blocchi": [
            ("def", [
                ("Risorse self-help e documenti", "Admin portale → Documenti & Collegamenti. Ogni categoria ha una "
                 "«Sezione della home»: «Documenti & collegamenti» (elenco) o «Risorse self-help» (scaffale), e un "
                 "«Colore copertine» e un'icona: senza immagine la copertina mostra il colore con un motivo a cerchi e "
                 "l'icona della categoria. «Copertina…» (o il campo «Copertina» della nuova voce) mette un'immagine JPG, "
                 "PNG o WEBP: va bene 800 × 600 px, e il portale la ritaglia al centro a quella misura. "
                 "La copertina di un catalogo è 1280 × 720 px."),
                ("Cataloghi", "Admin portale → Cataloghi Sapere. Un catalogo raccoglie in ordine guide del Centro guide, "
                 "risorse della bacheca e collegamenti (pagina del portale che inizia con «/» o indirizzo https://), "
                 "con copertina, colore e ruoli che lo vedono. Un catalogo senza voci visibili non compare."),
                ("Figure della sicurezza", "Anagrafica → Ruoli: i ruoli dell'ambito «Sicurezza ISO 45001» e le persone "
                 "assegnate. La descrizione del ruolo diventa il testo della tessera «Responsabilità»."),
                ("Azioni rapide", "Admin portale → Azioni rapide della home: liste per tutti, per ruolo e per persona "
                 "(anche molte persone insieme). Vince la più specifica: persona → ruolo → tutti → standard."),
                ("News", "modulo Notizie aziendali."),
            ]),
        ],
    },
]


def sezioni_per(admin: bool) -> list[dict]:
    """Le sezioni visibili: quelle ``solo_admin`` solo agli amministratori."""
    return [sez for sez in SEZIONI if admin or not sez.get("solo_admin")]
