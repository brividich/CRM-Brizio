GUIDA = {
    "slug": "sistema_gestione",
    "titolo": "Sistema di gestione e audit",
    "area": "Qualità e sistema di gestione",
    "sintesi": "Audit interni EN 9100, registro OFI / non conformità (MOD.174) e dichiarazione di applicabilità ISO 27001.",
    "parole": "audit auditor ofi non conformita nc mod174 soa 27001 sistema gestione",
    "url": "sistema_gestione:index",
    "prefissi": ("/sistema-gestione/",),
    "dettaglio": [
        ("Guida Audit interni", "sistema_gestione:audit_guida"),
    ],
    "uso": [
        {
            "id": "cosa",
            "titolo": "Cosa c'è nel modulo",
            "blocchi": [
                ("def", [
                    ("Audit interni", "programma annuale (MOD.034), piano (MOD.035A), checklist, rilievi e rapporto con PDF. "
                     "Con «Perimetro Part 145» nel piano l'audit compare nel Dossier PART 145 del modulo Asset."),
                    ("Checklist per norma", "EN 9100, ISO 45001 e UNI/PdR 125 hanno ciascuna una checklist a revisioni; "
                     "quella attiva si carica negli audit con la norma spuntata. Per ISO 45001 e PdR 125 il portale "
                     "propone una bozza da verificare e attivare."),
                    ("Checklist per argomento o cliente", "si creano in «Checklist» a mano o da Excel, con requisito ed evidenza "
                     "richiesta, e si scelgono nel piano dell'audit."),
                    ("Requisiti da riverificare", "i requisiti cambiati nel MOD.133 e collegati a una domanda di checklist: restano "
                     "in evidenza fino al primo audit che li valuta."),
                    ("Nuovo audit da uno precedente", "«Nuovo audit da questo» riporta norme, processi, team e checklist ma mai gli "
                     "esiti; ogni verifica mostra com'era andata l'ultima volta e se il requisito è cambiato."),
                    ("Audit ISMS", "con «Modulistica: Audit ISMS» nel piano l'audit usa il MOD.171 e il rapporto MOD.168: "
                     "requisiti ISO/IEC 27001 e i 93 controlli ISO/IEC 27002 con il livello 0-4 già preso dalla SoA "
                     "approvata. NC e AP vanno nel Registro OFI, i COM restano nel rapporto; dopo la chiusura i livelli "
                     "diversi possono aprire una nuova revisione della SoA in bozza."),
                    ("Registro OFI / NC", "modulo a sé («Registro OFI» nel menu Qualità, con la sua guida): i rilievi "
                     "degli audit diventano voci del registro, che si legano ai processi del catalogo. Nella scheda del "
                     "processo la scheda «OFI / NC» mostra le voci del processo."),
                    ("Panoramica", "la pagina iniziale del modulo: certificati in alto e, in quattro colonne (In ritardo, Entro 30 giorni, "
                     "Più avanti, Senza data), sorveglianze, piani azioni, audit, CAR scadute e qualifiche. "
                     "Il menu in alto porta a tutte le pagine del modulo e a Registro OFI, Qualifiche e Scadenzario."),
                    ("Avvio guidato", "i passi che mancano per usare il modulo. Checklist EN 9100, SoA e analisi del rischio "
                     "si caricano dal modulo in vigore nella libreria CN-SGI, con anteprima e conferma."),
                    ("Collegamenti ai processi", "regole reparto → processo per incidenti, suggerimenti e "
                     "incidenti informatici; i casi dubbi si decidono uno per uno. Gli eventi compaiono in «Altri moduli» "
                     "nella scheda del processo e pesano sulla priorità degli audit."),
                    ("Indicatori automatici", "misurati ogni mese dai numeri di Report conformità, con target, commento "
                     "se fuori target e riporto nel verbale di riesame."),
                    ("Riesame", "verbale MOD.062: argomenti con gli indicatori del periodo, obiettivi precedenti da valutare, "
                     "nuovi obiettivi con responsabile e scadenza; il DIG approva e il verbale non cambia più. Riesame "
                     "annuale e obiettivi compaiono nello Scadenzario. Permessi separati: consulta, prepara, approva."),
                    ("Scheda del certificato", "dal nome del certificato: date, copia in PDF con storico dei rinnovi, "
                     "qualifiche del personale collegate con il conteggio di valide, in scadenza e scadute, audit del "
                     "certificato e scadenze dello Scadenzario."),
                    ("Calendario audit", "l'anno in un colpo d'occhio con audit interni (1P), dei clienti (2P) e di enti e autorità "
                     "(3P): con la data, con il solo mese previsto, ricorrenti e ancora da pianificare."),
                    ("Self Audit LPT", "in «Audit interni»: pianificazione, checklist e verbale in PDF, rilievi nel MOD.174, chiusura."),
                    ("CAR", "termini di contenimento, analisi e chiusura generali o del singolo cliente; si apre a mano o da "
                     "sola, secondo le Impostazioni."),
                    ("Documenti dell'audit", "piano, checklist ed evidenze in PDF nella scheda di ogni audit, interno o esterno."),
                    ("Certificazioni e audit esterni", "certificati con scadenze e sorveglianze, audit di enti, clienti e "
                     "autorità con rapporto e rilievi che entrano nel Registro OFI; riepilogo settimanale a RSGI. Prima "
                     "dell'audit, «Preparazione all'audit» controlla copertura delle clausole, programma interno, NC e "
                     "voci MOD.174 aperte e rilievi dell'audit precedente; dopo, il piano azioni per l'ente si scarica "
                     "dalle voci del registro e si registra la data di invio."),
                    ("SoA", "dichiarazione di applicabilità dei controlli ISO 27001. Da ogni revisione «Analisi del "
                     "rischio» apre il registro del MOD.165: rischio residuo per minaccia ricalcolato dalle vulnerabilità "
                     "della SoA, monitoraggio dei controlli e piano di trattamento OT."),
                ]),
                ("p", "Ogni parte ha la sua guida passo passo: i collegamenti sono in cima."),
            ],
        },
    ],
    "admin": [
        {
            "id": "permessi",
            "titolo": "Permessi e ruoli",
            "blocchi": [
                ("ul", [
                    "Auditor interni ed esterni qualificati si gestiscono nell'elenco auditor del modulo.",
                    "«Impostazioni» › «CAR»: termini generali e per cliente, quando si apre la CAR, chi approva, proroga e "
                    "chiude, chi trascrive i rilievi di clienti ed enti. «Self Audit LPT»: livelli e funzioni. «Deleghe»: "
                    "sostituti con date. Finché non si sceglie nessuno vale il permesso indicato sotto la tendina.",
                    "Programma e piano vanno approvati da chi ha il permesso di approvazione (Qualità).",
                    "La scheda processo mostra chi ricopre il ruolo owner e chi è operativo sulle mansioni del processo "
                    "(Struttura organizzativa dell'Anagrafica); il piano di audit propone queste persone come "
                    "responsabili e auditati, da aggiungere con «Aggiungi».",
                    "Permessi di pagina: Amministrazione → Accessi, modulo Sistema di gestione.",
                    "Registro OFI: permessi e solleciti sono nella guida del modulo Registro OFI / NC.",
                    "«Checklist per norma» (EN 9100, ISO 45001, UNI/PdR 125): la consultazione segue il permesso di "
                    "consultazione audit, creazione bozze, modifica e attivazione il permesso di modifica audit.",
                    "Avvio guidato: caricare la checklist richiede il permesso di modifica audit, caricare la SoA quello di "
                    "modifica SoA. Collegamenti, target e commenti degli indicatori: modifica audit.",
                    "Audit ISMS: compila il rapporto solo il team assegnato all'audit; la proposta di revisione della SoA "
                    "dopo la chiusura richiede il permesso di modifica della SoA.",
                ]),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Mancano i pulsanti per approvare, prorogare o chiudere una CAR",
            "fare": [
                "In «Impostazioni» › «CAR» › «Chi fa cosa» guarda chi è incaricato oggi: con una scelta il solo permesso non basta.",
                "Se la persona sostituisce un collega, registra una delega in «Deleghe». Il responsabile non chiude la propria CAR.",
            ],
        },
        {
            "sintomo": "Una NC non ha aperto la CAR da sola",
            "fare": [
                "Controlla in «Impostazioni» › «CAR» la regola del cliente o quella generale; serve anche il responsabile della NC.",
                "Per le NC degli audit ISMS la CAR si apre a mano dalla voce MOD.174.",
            ],
        },
        {
            "sintomo": "Il rilievo di un ente non alza la priorità del processo",
            "fare": [
                "La voce del Registro OFI deve essere collegata al processo: apri la voce e controlla «Collegamenti → "
                "Processo del catalogo»; se manca, «Modifica» e scegli il processo. Senza scelta vale il «Processo / "
                "area» uguale al codice o al nome del processo.",
                "Contano solo i rilievi degli ultimi 24 mesi.",
            ],
        },
        {
            "sintomo": "Un audit con ISO 45001 o PdR 125 non ha le domande della norma",
            "fare": [
                "In «Audit interni» › «Checklist per norma» la norma deve avere una revisione «Attiva»: crea la bozza di "
                "base, falla verificare a RSGI e attivala.",
                "La checklist si carica all'avvio: per un audit già avviato aggiungi le verifiche con «Domanda aggiuntiva».",
            ],
        },
        {
            "sintomo": "Nell'audit ISMS i controlli non hanno il livello della SoA",
            "fare": [
                "Il livello di partenza viene dalla SoA approvata in vigore al momento della creazione dei dati ISMS: se "
                "non c'era una SoA approvata i livelli restano «da valutare» e l'auditor li inserisce.",
                "Un COM (commento) non crea voci nel Registro OFI: solo NC e AP.",
            ],
        },
        {
            "sintomo": "Un rilievo non compare nel registro OFI",
            "fare": [
                "Controlla che il rilievo sia stato classificato come OFI o NC e salvato.",
                "Apri il Registro OFI e togli i filtri di periodo.",
            ],
        },
    ],
}
