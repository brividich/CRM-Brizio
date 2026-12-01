"""Guida d'uso del modulo SMO (pulsante «? Guida» e PDF).

Le etichette sono quelle dei template ``smo/*.html``; se cambiano, va aggiornata anche
``core/guide_moduli/contenuti/smo.py``.
"""
from __future__ import annotations

TITOLO = "SMO - Schede modifica lavorazione"
SOTTOTITOLO = ("Il MOD.003 nel portale: chi chiede una modifica ad attrezzatura, programma o ciclo, chi la esegue, "
               "chi la verifica; con i collegamenti a Gestione anomalie e al Controllo dimensionale.")

SEZIONI: list[dict] = [
    {
        "id": "cosa",
        "titolo": "A cosa serve",
        "blocchi": [
            ("p", "La SMO (MOD.003) traccia ogni modifica ad attrezzatura/utensili, programma macchina o ciclo di un P/N: "
                  "perché si fa, cosa si cambia, come si controlla e chi firma. È richiamata da MT CN 02 §6.1.5 (programma di "
                  "un nuovo P/N copiato da uno esistente) e da MTSI CN 08 §5.7 (modifica a un programma chiesta da IN1)."),
            ("p", "«SMO» nel menu Produzione, accanto al Controllo dimensionale. La barra del modulo ha Da gestire, Elenco SMO, "
                  "+ Nuova SMO (a chi redige), Report, Impostazioni (a chi può) e ? Guida."),
        ],
    },
    {
        "id": "flusso",
        "titolo": "Il flusso: tre firme come sul modulo",
        "blocchi": [
            ("def", [
                ("Bozza", "il redattore scrive la scheda; può salvarla e riprenderla."),
                ("Da eseguire", "«Firma ed emetti» è la firma del redattore. L'esecutore scelto (o, se nessuno, chi è "
                 "nell'elenco «Chi esegue» delle Impostazioni) riceve la notifica nel portale e l'email."),
                ("Da verificare", "l'esecutore scrive cosa ha fatto e, se la modifica riguarda il programma, la nuova "
                 "revisione; «Firma: eseguita» avvisa il controllo qualità e il redattore."),
                ("Chiusa", "il CQU sceglie «Conforme: chiudi» e firma. Con «Non conforme: respingi» (note obbligatorie) la "
                 "SMO torna «Da eseguire» con l'etichetta «Respinta dal CQU» e l'esecutore viene avvisato."),
                ("Annullata", "«Annulla SMO» con il motivo; resta nell'elenco e non si riapre."),
            ]),
            ("nota", "Chi ha eseguito una SMO non può verificarla: la firma del CQU deve essere di un'altra persona."),
            ("p", "Ogni passaggio resta nella «Cronologia» della scheda con chi e quando; le modifiche dopo la creazione "
                  "riportano ogni campo cambiato «prima → dopo». Il PDF MOD.003 riporta le tre firme con data e ora («firmato "
                  "nel portale»); i nominativi delle firme restano quelli del momento della firma."),
            ("p", "Se due persone agiscono insieme sulla stessa SMO (es. due «Prendo io» o due firme), passa la prima: la "
                  "seconda trova lo stato già cambiato e un messaggio. Una SMO non si cancella, si annulla."),
        ],
    },
    {
        "id": "da-gestire",
        "titolo": "Da gestire",
        "blocchi": [
            ("p", "La pagina iniziale mostra solo quello che aspetta te, in colonne affiancate secondo i tuoi permessi:"),
            ("ul", [
                "«Da eseguire — assegnate a te» (permesso Eseguire): pulsante «Esegui».",
                "«Da eseguire — senza esecutore»: «Prendo io» te la assegna subito.",
                "«Da verificare (CQU)» (permesso Verificare): non mostra le SMO eseguite da te.",
                "«Le tue bozze» per chi redige: «Completa ed emetti»; sotto le colonne l'elenco «Emesse da te, in corso».",
            ]),
            ("p", "In ogni sezione prima le urgenti (riga rossa a sinistra), poi per scadenza. I riquadri in alto contano "
                  "le SMO che aspettano te, le urgenti, le scadute e quelle respinte dal CQU da rifare. Il numero accanto a "
                  "«Da gestire» nel menu interno è lo stesso conteggio."),
            ("p", "Le stesse voci (senza «Emesse da te, in corso») sono in «Le mie attività» e nella Home, sezione "
                  "«SMO da gestire», con la pillola delle urgenti e delle scadute e «Apri modulo →». Lì vale la vista "
                  "personale: un amministratore vede solo le SMO assegnate a lui e le sue bozze, non le code di squadra. "
                  "Una SMO assegnata a te compare sempre, anche se non hai più il permesso Eseguire."),
        ],
    },
    {
        "id": "nuova",
        "titolo": "Scrivere una SMO",
        "blocchi": [
            ("p", "«+ Nuova SMO» (permesso Redigere). Articolo: P/N, ESP, denominazione, OP, macchina, origine e priorità; "
                  "denominazione ed ESP arrivano dall'anagrafica P/N se c'è."),
            ("p", "Tipologia modifica: spunta Attrezzatura / Utensili, Programma e/o Ciclo; compaiono i campi di ciascuna. "
                  "Programma richiede il nome del programma; l'origine «Nuovo P/N da programma esistente» richiede il "
                  "programma di origine; Ciclo richiede le fasi."),
            ("p", "Scadenza vuota = proposta dalle Impostazioni (giorni per priorità normale o urgente) al momento "
                  "dell'emissione."),
            ("p", "Allegati (scheda utensili, foglio operativo, disegno, foto): dalla scheda, PDF/immagini/Office/TXT/CSV/ZIP "
                  "fino a 20 MB, salvati cifrati e scaricabili solo dal portale."),
        ],
    },
    {
        "id": "anomalie",
        "titolo": "Collegamento con Gestione anomalie",
        "blocchi": [
            ("p", "Nella scheda di una NC, sezione «Azioni correttive», ogni azione ha «+ SMO»: la SMO nasce con P/N, OP, "
                  "origine «Anomalia / NC», protocollo nella motivazione e l'azione nella descrizione. Le SMO collegate "
                  "compaiono sotto l'azione con numero e stato."),
            ("p", "Quando il CQU chiude la SMO come conforme può segnare, con la casella proposta, l'azione correttiva come "
                  "«Fatta» (solo se ha il permesso di modificare la NC)."),
        ],
    },
    {
        "id": "cmm",
        "titolo": "Collegamento con il Controllo dimensionale",
        "blocchi": [
            ("p", "In «Analisi quote», nel riquadro «Note sulla quota», il link «Apri una SMO su questa quota» crea la SMO "
                  "con origine «Controllo dimensionale (CMM)» e la quota collegata."),
            ("p", "Quando la SMO è eseguita, sui grafici delle quote compare una linea verticale con il numero SMO dal primo "
                  "report misurato quel giorno o dopo; cliccando la nota si apre la SMO."),
            ("p", "Nella scheda SMO il riquadro «Quota CMM: prima e dopo la modifica» confronta media, indice di capacità "
                  "(il peggiore fra Cpk e Ppk) e pezzi fuori tolleranza sugli ultimi 30 pezzi prima e sui primi 30 dopo "
                  "l'esecuzione (ultima misura per S/N). Serve al CQU come prova del metodo di controllo."),
            ("p", "Nella scheda del P/N la sezione «SMO» elenca tutte le SMO dell'articolo, con «+ Nuova SMO»."),
        ],
    },
    {
        "id": "elenco-report",
        "titolo": "Elenco e report",
        "blocchi": [
            ("p", "Elenco: ricerca (n° SMO, P/N, programma, OP, macchina, descrizione) e filtri per stato (di default le "
                  "aperte), tipologia, origine, priorità, esecutore, data di emissione e «solo scadute». Excel e PDF esportano "
                  "le stesse righe, al massimo 5000."),
            ("p", "Report: periodo a scelta (di default gli ultimi 12 mesi). Emesse e chiuse nel periodo; aperte, scadute e "
                  "urgenti adesso; giorni medi emissione → esecuzione, esecuzione → verifica, emissione → chiusura; quota "
                  "eseguita entro la scadenza; quota respinta almeno una volta dal CQU; SMO nate da NC o da quote CMM; "
                  "distribuzione per origine, tipologia, P/N e macchina; tabella degli esecutori; andamento mensile. I "
                  "riquadri e le barre aprono l'elenco filtrato. Excel = dettaglio delle SMO emesse nel periodo con i tempi; "
                  "PDF = il riepilogo."),
        ],
    },
    {
        "id": "admin",
        "titolo": "Impostazioni e permessi",
        "blocchi": [
            ("def", [
                ("SMO - Consultare", "Da gestire, elenco, scheda, report e PDF. A tutti i ruoli."),
                ("SMO - Redigere", "scrivere, emettere, assegnare, annullare. Solo admin di default."),
                ("SMO - Eseguire", "prendere in carico ed eseguire (es. CAM specialist, IN2). Solo admin di default."),
                ("SMO - Verificare (CQU)", "verificare, chiudere o respingere. Solo admin di default."),
                ("SMO - Impostazioni", "questa pagina. Solo admin."),
            ]),
            ("p", "Impostazioni: giorni proposti per eseguire (normale e urgente), elenco «Chi esegue» (compare nella scelta "
                  "dell'esecutore e riceve gli avvisi delle SMO senza esecutore), elenco «Chi verifica» (riceve gli avvisi "
                  "delle SMO da verificare) e l'interruttore dell'email."),
        ],
    },
]
