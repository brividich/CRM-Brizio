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
                ("Da eseguire", "«Firma ed emetti» è la firma del redattore. L'esecutore scelto (o, se nessuno, chi "
                 "ricopre i ruoli della casella Esecutore) riceve la notifica nel portale e l'email."),
                ("Da verificare", "l'esecutore scrive cosa ha fatto e, se la modifica riguarda il programma, la nuova "
                 "revisione (con più programmi, la tabella «Nuova revisione di ogni programma»: una per riga, tutte "
                 "obbligatorie); «Firma: eseguita» avvisa il controllo qualità e il redattore."),
                ("Chiusa", "il CQU sceglie «Conforme: chiudi» e firma. Con «Non conforme: respingi» (note obbligatorie) la "
                 "SMO torna «Da eseguire» con l'etichetta «Respinta dal CQU» e l'esecutore viene avvisato."),
                ("Annullata", "«Annulla SMO» con il motivo; resta nell'elenco e non si riapre."),
            ]),
            ("nota", "Chi ha eseguito una SMO non può verificarla: la firma del CQU deve essere di un'altra persona."),
            ("p", "Chi firma lo decide il ruolo dell'anagrafica: le caselle Redattore, Esecutore e CQU le firma chi "
                  "ricopre oggi uno dei ruoli scelti per quella casella nelle Impostazioni SMO (es. Redattore = IN1 e "
                  "capocommessa, Esecutore = IN2 e Tooling Specialist, CQU = controllo qualità)."),
            ("p", "Si firma con il proprio Registro timbri: nel riquadro «Tocca a te» compaiono solo i tuoi timbri validi "
                  "(attivi, non sospesi, non ritirati); se ne hai più di uno li vedi tutti, con codice e qualifica, e scegli "
                  "Timbro + firma, Firma, Timbro o Sigla. Confermi con il codice dell'app di autenticazione (o con la "
                  "password, se non hai l'app) e spunti la dichiarazione. Le immagini scelte restano nella casella anche "
                  "se poi il timbro viene ritirato; nel riquadro «Firme MOD.003» e sul PDF compaiono con nome, ruolo, data "
                  "e codice del timbro."),
            ("p", "Il CQU firma solo per chiudere («Conforme»): per respingere bastano le note. Dopo un respingimento la "
                  "casella Esecutore torna da firmare; la firma precedente resta nella cronologia."),
            ("p", "Ogni passaggio resta nella «Cronologia» della scheda con chi e quando; le modifiche dopo la creazione "
                  "riportano ogni campo cambiato «prima → dopo». Il PDF MOD.003 riporta le tre firme con le immagini del "
                  "Registro timbri, data e ora («firmato nel portale»); i nominativi restano quelli del momento della firma."),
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
            ("p", "Mentre scrivi, P/N, OP, Macchina e Programma propongono i valori del portale (frecce e Invio per sceglierne "
                  "uno, Esc per chiudere): il P/N dal catalogo del Controllo dimensionale e dalle SMO già scritte, l'OP dagli "
                  "ordini di produzione di quel P/N, la macchina dalle macchine di lavoro e CNC degli Asset, il programma da "
                  "quelli già usati nelle SMO del P/N, con la revisione attuale messa in «Revisione attuale» se è vuota. Si "
                  "può sempre scrivere un valore che non è in elenco."),
            ("p", "Scelto il P/N, sotto i campi compare cosa sa il portale: se è nel catalogo (altrimenti l'avviso di "
                  "controllare come è scritto), Denominazione ed ESP compilati se erano vuoti, le attrezzature AT del P/N "
                  "nella tendina «Attrezzatura (AT) del P/N» e, in arancio, le SMO già aperte sullo stesso P/N, per non "
                  "scriverne un doppione."),
            ("p", "Tipologia modifica: spunta Attrezzatura / Utensili, Programma e/o Ciclo; compaiono i campi di ciascuna. "
                  "Programma richiede il nome del programma; l'origine «Nuovo P/N da programma esistente» richiede il "
                  "programma di origine; Ciclo richiede le fasi."),
            ("p", "Stessa modifica su più programmi: sotto il programma, «＋ Aggiungi programma» apre la tabella «Altri "
                  "programmi con la stessa modifica» (programma, revisione attuale, nasce da; × toglie la riga). Ogni riga "
                  "vuole il nome del programma e lo stesso programma non si scrive due volte. Le firme restano una per la "
                  "SMO; nel MOD.003 fino a 3 programmi stanno nella riga «Programma», oltre c'è «vedi allegato» e l'elenco a "
                  "pagina 2. La ricerca, Ctrl+K, la scheda P/N e i suggerimenti trovano ogni programma."),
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
            ("p", "Dall'anomalia stessa, nel blocco «Capocommessa», «＋ Crea SMO» apre la finestra «Nuova SMO»: P/N, OP e "
                  "motivazione (il testo dell'anomalia) sono già compilati; una SMO può valere per più anomalie aperte dello "
                  "stesso OP («Tutte le aperte dell'OP»), e le anomalie arrivate dopo si collegano a una SMO ancora aperta di "
                  "quell'OP («Collega»). Programma: sotto il campo «Già usati su questo P/N» propone i programmi già usati; "
                  "«Chi esegue» è un elenco con la ricerca per nome dentro la finestra: sono le persone dei ruoli della "
                  "casella Esecutore (Impostazioni › «Chi firma le caselle del MOD.003», dove «Chi compare oggi» le "
                  "elenca). Nasce in bozza, origine «Anomalia / NC»; si firma qui con il timbro. «Da gestire», "
                  "l'elenco e «Le mie attività» indicano «Da anomalie AN-… · OP …»; nell'elenco si cerca anche per codice "
                  "anomalia (AN-00042). In questa scheda il "
                  "riquadro «Nata da … anomalie» mostra codice, S/N e testo (il testo solo a chi vede le anomalie dell'OP) e "
                  "«Apri in Gestione anomalie». Alla chiusura conforme del CQU, nelle anomalie aperte si registra l'azione "
                  "effettuata e il capocommessa riceve la notifica per chiuderle: le anomalie non si chiudono da sole."),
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
            ("p", "Gestione Attrezzatura: la tendina «Attrezzatura (AT) del P/N» propone le attrezzature con quel P/N, "
                  "principale o aggiuntivo. Se la SMO ha «Attrezzatura / Utensili» spuntata e un'attrezzatura scelta, "
                  "all'emissione la disponibilità dell'attrezzatura passa a «Da modificare»; alla chiusura conforme (o se "
                  "la SMO viene annullata) torna com'era, a meno che ci sia un'altra SMO aperta sulla stessa attrezzatura. "
                  "Ogni cambio finisce negli «Avanzamenti» dell'attrezzatura e ogni passaggio della SMO (emessa, eseguita, "
                  "respinta, chiusa, annullata) lascia una nota con il numero della SMO. Nella scheda dell'attrezzatura la "
                  "sezione «SMO» elenca le sue SMO, con «+ SMO» già compilata con attrezzatura e P/N."),
        ],
    },
    {
        "id": "elenco-report",
        "titolo": "Elenco e report",
        "blocchi": [
            ("p", "Elenco: ricerca (n° SMO, P/N, programma, OP, macchina, descrizione, nomi di chi ha firmato) e filtri per stato (di default le "
                  "aperte), tipologia, origine, priorità, esecutore, «Firmata da», data di emissione e «solo scadute». Excel e PDF esportano "
                  "le stesse righe, al massimo 5000."),
            ("p", "Chi ha fatto una SMO: la colonna «Firme» dell'elenco e il riquadro «Firme MOD.003» della scheda mostrano "
                  "redattore, esecutore e CQU; ogni nome porta a tutte le SMO firmate da quella persona. «Firmata da» cerca "
                  "il nome in tutte e tre le caselle, sia nelle SMO del portale sia in quelle trascritte dalla carta, in "
                  "qualsiasi ordine (VERDI MARIO o MARIO VERDI). I nomi si trovano anche con Ctrl+K e li conosce "
                  "l'assistente AI («chi ha fatto la SMO X?»)."),
            ("p", "Report: periodo a scelta (di default gli ultimi 12 mesi). Emesse e chiuse nel periodo; aperte, scadute e "
                  "urgenti adesso; giorni medi emissione → esecuzione, esecuzione → verifica, emissione → chiusura; quota "
                  "eseguita entro la scadenza; quota respinta almeno una volta dal CQU; SMO nate da NC o da quote CMM; "
                  "distribuzione per origine, tipologia, P/N e macchina; tabella degli esecutori; andamento mensile. I "
                  "riquadri e le barre aprono l'elenco filtrato. Excel = dettaglio delle SMO emesse nel periodo con i tempi; "
                  "PDF = il riepilogo."),
        ],
    },
    {
        "id": "archivio",
        "titolo": "Archivio cartaceo",
        "blocchi": [
            ("p", "Le SMO compilate a mano (MOD.003 scansionati) stanno nella cartella dei disegni: in <P/N>\\SMO (un PDF per "
                  "scansione, chiamato col programma, es. DM3-0112-R0-2.pdf, le scansioni successive con _1, _2…) e, per le "
                  "schede più vecchie, come <P/N>_SMO accanto ai disegni. «Archivio cartaceo» le elenca e le apre dal portale."),
            ("p", "Il portale registra solo quello che è certo: il P/N è il nome della cartella, il programma è il nome del file "
                  "solo se segue lo schema dei programmi (es. DM3-0112-R0-2) e non ne contiene altri, la data è quella del "
                  "file sulla share (non la data della SMO), più dimensione e numero di pagine. Quello scritto a mano diventa un "
                  "dato solo con la trascrizione (sotto)."),
            ("p", "«Da controllare» raccoglie i file con qualcosa da guardare a mano, con il motivo: nome che non è un "
                  "programma (programma non assegnato), più programmi nello stesso nome, P/N che il catalogo non conosce, file "
                  "che non si apre o che non è un PDF/TIF, prima pagina senza l'intestazione stampata «Scheda modifica "
                  "lavorazioni» (può essere un allegato o una scansione storta), file non più presente nella cartella."),
            ("p", "Le SMO cartacee compaiono anche nella scheda del P/N (sezione «SMO»), nei suggerimenti del campo Programma "
                  "della Nuova SMO, in Ctrl+K e nell'assistente AI. La lettura la avvia chi ha «SMO - Impostazioni» con "
                  "«Leggi l'archivio»: rilegge l'elenco completo, i file nuovi o cambiati li apre (pagine e intestazione)."),
            ("p", "La ricerca trova anche le parole scritte a mano sulle schede non ancora trascritte, lette dall'AI: sotto il "
                  "file compare il pezzo di testo con l'etichetta «letto dall'AI, non controllato». È solo un aiuto per "
                  "trovare la scheda: l'AI può sbagliare lettere e cifre, quindi apri il PDF prima di fidarti."),
        ],
    },
    {
        "id": "trascrivi",
        "titolo": "Trascrivere le SMO cartacee",
        "blocchi": [
            ("p", "Archivio cartaceo › «Da trascrivere» › «Trascrivi»: a sinistra la scansione, a destra il modulo. I campi "
                  "verdi vengono dalla cartella e dal nome del file (certi), i gialli sono la proposta dell'AI, gli arancioni "
                  "quelli da controllare per primi (l'AI non è sicura, una data dell'esecutore o del CQU viene prima di quella del redattore, o il programma non è nel nome del file e lo dice solo l'AI). Confronta ogni campo con il PDF, correggi, lascia vuoto quello che "
                  "non si legge, spunta «Ho confrontato ogni campo con la scansione» e salva. La barra «Simboli» in alto (Ø ± ° ⊥ ∥ ⌖ ◎ ⏥ "
                  "e gli altri simboli di tolleranza geometrica e finitura) inserisce il simbolo nel campo dove stai "
                  "scrivendo; c'è anche in «+ Nuova SMO»."),
            ("p", "Nasce la SMO SMO-C-<n> collegata alla scansione, con date e nomi come scritti sulla scheda e lo stato "
                  "scelto: Chiusa (c'è la firma del CQU), Da verificare (eseguita, manca il CQU: entra nella coda del CQU) o "
                  "Da eseguire (manca l'esecutore: entra nella coda di chi esegue). Non parte nessun avviso. Da lì si cerca "
                  "come le altre SMO: elenco, Ctrl+K, scheda del P/N, assistente AI."),
            ("p", "Redattore, Esecutore e CQU: scrivendo il nome il campo propone le persone del portale; scegline una. "
                  "Se il nome scritto è nome e cognome di una sola persona del portale (in qualsiasi ordine) la SMO si "
                  "collega a lei. Sigle, timbri e cognomi da soli restano come scritti: si trovano cercando, ma non sono "
                  "collegati a nessuno."),
            ("p", "«Salva e passa alla prossima» apre la scheda successiva (prima lo stesso P/N). In «Da trascrivere» vengono prima le schede con la proposta pronta e, tra "
                  "queste, quelle «aperte sulla carta» (modulo Rev. 3 senza firma del CQU secondo l'AI), che trascritte entrano "
                  "nelle code del portale; il filtro «Solo aperte sulla carta» mostra solo quelle. «Possibile doppione» segna "
                  "più file con lo stesso P/N e programma (seconda scansione, retro o un'altra SMO sullo stesso programma); "
                  "«l'AI non ha letto quasi niente» chiede di guardare il PDF. «Non da trascrivere» toglie "
                  "dall'elenco un file che non è una SMO, un doppione o una scansione illeggibile, con il motivo. Dalla SMO "
                  "trascritta, «Correggi la trascrizione» riapre il modulo: la correzione resta nella cronologia."),
            ("p", "La proposta la fa un modello di visione sul server AI interno (le scansioni non escono dall'azienda): "
                  "Impostazioni › «Leggi con l'AI» legge tutte le schede non trascritte, circa un minuto l'una, e va "
                  "avanti da solo finché ne restano; se si interrompe (riavvio del server, server AI spento) riparte da "
                  "solo entro 15 minuti. Una scheda su cui il modello non risponde entro 5 minuti non ferma più la coda: "
                  "passa in fondo e si riprova una volta, poi resta «non riuscita» (si trascrive leggendo il PDF); due "
                  "schede di fila oltre il tempo fermano il giro («il server AI non ha risposto in tempo») e la ripresa "
                  "riprova dopo. Nel modulo, «Leggi ora con l'AI» legge solo quella scheda. La proposta "
                  "non è mai un dato: sbaglia soprattutto correzioni a mano e cifre poco chiare. Riconosce il modulo Rev. 3, "
                  "il vecchio Rev. 2 (orizzontale, con il cliente), che raddrizza prima di leggerlo, e il Rev. 1 (P/N in "
                  "«Dis. partic.»). Il P/N resta quello della cartella: l'avviso «l'AI legge un altro articolo» compare "
                  "solo se quello letto è diverso per più di due caratteri (una cifra letta male non conta); quello sul "
                  "programma solo oltre tre caratteri e se uno non contiene l'altro (R0 letto P0 o RO non conta). I simboli tecnici li riporta con il loro carattere: il diametro "
                  "sempre Ø (anche se scritto φ o ⌀), «+/-» come ±, e i simboli di tolleranza geometrica; il PDF della "
                  "SMO li stampa tutti."),
        ],
    },
    {
        "id": "admin",
        "titolo": "Impostazioni e permessi",
        "blocchi": [
            ("def", [
                ("SMO - Consultare", "tutte le pagine (Da gestire, elenco, scheda, report, PDF, archivio cartaceo). A tutti "
                                     "i ruoli."),
                ("SMO - Impostazioni", "questa pagina, «Leggi l'archivio» e «Leggi con l'AI». Solo admin."),
                ("Trascrivere", "chi ricopre un ruolo della casella Redattore o ha «SMO - Impostazioni»."),
            ]),
            ("p", "Redigere, eseguire e verificare non sono permessi: li decide il ruolo dell'anagrafica. In «Chi firma le "
                  "caselle del MOD.003» si scelgono, per Redattore, Esecutore e CQU, uno o più ruoli del catalogo (accanto "
                  "a ogni ruolo quante persone lo ricoprono oggi). Le stesse persone sono proposte come esecutori, ricevono "
                  "gli avvisi e vedono le loro code in «Da gestire». Alla prima installazione sono proposti IN1 e "
                  "Capocommessa (Redattore), IN2, AIN e CAM Manager (Esecutore), Operatore Controllo Qualità (CQU), se ci "
                  "sono nel catalogo. Un ruolo che manca si aggiunge in Anagrafica › Ruoli."),
            ("p", "Il resto: giorni proposti per eseguire (normale e urgente) e l'interruttore dell'email. Le firme usano "
                  "le immagini del Registro timbri: se a qualcuno manca la firma, la carica chi gestisce il Registro."),
        ],
    },
]
