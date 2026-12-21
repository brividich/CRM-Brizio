GUIDA = {
    "slug": "report_conformita",
    "titolo": "Report conformità",
    "area": "Qualità e sistema di gestione",
    "sintesi": "I report pronti per gli audit ISO 9001, EN 9100, ISO 45001, ISO 27001 e UNI/PdR 125, in PDF ed Excel.",
    "parole": "report conformita audit iso 9001 9100 45001 27001 pdr 125 parita genere riesame direzione evidenze copertura norma rifiuti sostanze incidenti suggerimenti",
    "url": "report_conformita:index",
    "prefissi": ("/report-conformita/",),
    "uso": [
        {
            "id": "aprire",
            "titolo": "Aprire e scaricare un report",
            "blocchi": [
                ("passi", [
                    "Apri Report conformità: i report sono divisi per area (Qualità, Competenze, Salute e sicurezza, Sicurezza delle informazioni, Parità di genere).",
                    "Clicca il report che ti serve.",
                    "Scegli il periodo (di solito gli ultimi 12 mesi) e clicca «Aggiorna».",
                    "Clicca «PDF» o «Excel» per scaricarlo.",
                ]),
                ("p", "Le righe critiche sono evidenziate. I numeri sono gli stessi a video, nel PDF e nell'Excel."),
            ],
        },
        {
            "id": "stato",
            "titolo": "Lo stato dei report nella pagina iniziale",
            "blocchi": [
                ("p", "Ogni riquadro mostra l'indicatore più importante e uno stato. In alto «Richiedono attenzione» elenca i report critici."),
                ("def", [
                    ("Critico", "almeno un indicatore rosso, per esempio scadenze superate."),
                    ("Attenzione", "nessun rosso, ma almeno un indicatore giallo."),
                    ("A posto", "gli indicatori controllati sono tutti verdi."),
                    ("Nessun dato", "non c'è ancora niente da controllare: non vale come evidenza."),
                    ("Informativo", "il report ha solo numeri senza una soglia."),
                ]),
                ("p", "Lo stato vale per il periodo proposto all'apertura del report e si aggiorna al massimo ogni 30 minuti: "
                      "«Ricalcola ora» lo rifà subito. Mentre i report si calcolano leggi «In calcolo…»: la pagina si completa da sola."),
            ],
        },
        {
            "id": "copertura",
            "titolo": "Copertura per norma",
            "blocchi": [
                ("passi", [
                    "Clicca «Copertura per norma» e scegli la norma.",
                    "Per ogni punto leggi i report e le pagine che danno evidenza, con il loro stato.",
                    "Clicca il numero in «Rilievi aperti» per aprire le voci aperte di quella norma nel Registro OFI.",
                ]),
                ("p", "In alto, se puoi vedere gli audit, trovi ultimo audit interno chiuso, prossimo previsto e scadenza del certificato, "
                      "presi dal Sistema di gestione."),
                ("nota", "«Senza evidenza» vuol dire che il portale non la calcola, non che manca: può esistere un documento fuori dal portale."),
            ],
        },
        {
            "id": "moduli-collegati",
            "titolo": "I report dagli altri moduli",
            "blocchi": [
                ("def", [
                    ("Suggerimenti e miglioramento continuo", "dal Suggestion Corner: segnalazioni aperte, fasi scadute, esito delle verifiche."),
                    ("Sostanze chimiche e schede di sicurezza", "prodotti senza scheda, schede oltre 36 mesi, prese visione per mansione."),
                    ("Rifiuti e registro RENTRI", "giacenze oltre la soglia di deposito, scarichi senza formulario, controlli del registro."),
                    ("Incidenti informatici", "dal SOC: incidenti, notifiche di legge in ritardo, cause individuate."),
                    ("Registro accessi e amministratori di sistema", "controlli «Il registro è a norma?», nomine, verifica annuale, prove di ripristino."),
                    ("Indicatori di parità di genere", "solo numeri: i conteggi sotto 3 sono nascosti, così nessuno è riconoscibile."),
                ]),
            ],
        },
        {
            "id": "riesame",
            "titolo": "Riesame della direzione",
            "blocchi": [
                ("p", "«Riesame della direzione» raccoglie gli indicatori di tutti i report che puoi vedere in un unico documento; «PDF riesame» lo scarica."),
                ("p", "Se puoi vedere i verbali MOD.062, da qui apri quello in lavorazione oppure lo crei con «Crea il verbale con questo periodo». "
                      "Sotto ogni report leggi in quale argomento del verbale entrano i suoi indicatori."),
            ],
        },
        {
            "id": "backup-integrita",
            "titolo": "Backup e integrità (amministratori)",
            "blocchi": [
                ("p", "Nell'area «Sicurezza delle informazioni», solo per gli amministratori del portale; si apre anche da "
                      "Monitoring → «Backup e ripristino» con «📄 Report». All'apertura mostra gli ultimi 30 giorni."),
                ("def", [
                    ("RPO effettivo nel periodo", "l'intervallo più lungo senza una copia riuscita del database (completa o del log). "
                                                  "Verde fino a 26 ore, giallo fino a 50, poi rosso."),
                    ("… : riusciti", "per backup completo, file, fotografia della macchina e copia fuori sede: esecuzioni riuscite "
                                     "(anche con avvisi) sul totale. Le esecuzioni saltate e quelle in corso non contano."),
                    ("Prove di ripristino e RTO", "quante prove nel periodo e il tempo di ripristino del database minimo, medio e massimo."),
                    ("Ultimo controllo di integrità", "data e modalità dell'ultimo DBCC CHECKDB (fisico o logico completo, sulla copia della prova o sul database vivo)."),
                    ("Crescita, dati nel database, saturazione", "differenza fra il primo e l'ultimo backup completo del periodo, spazio usato "
                                                                "e giorni al limite dell'edizione di SQL Server (se ne ha uno)."),
                    ("Manutenzione DB", "indici riorganizzati e ricostruiti e durata media delle manutenzioni riuscite."),
                    ("Anomalie nel periodo", "segnalazioni aperte dai controlli di backup, con lo stato attuale."),
                ]),
                ("p", "Sotto gli indicatori: «Esecuzioni» (una riga per esecuzione, al massimo le 1.000 più recenti, senza quelle saltate), "
                      "prove di ripristino, controlli di integrità, manutenzione, anomalie, le 10 tabelle più grandi e lo stato dei controlli "
                      "al momento del report. Nell'Excel ogni tabella è un foglio."),
            ],
        },
        {
            "id": "dati",
            "titolo": "Un dato è sbagliato?",
            "blocchi": [
                ("p", "«Dati e fonti» dice da quale modulo arriva ogni numero e spiega i due modi per correggerlo: correggere il dato "
                      "nel modulo di origine (la via giusta), oppure registrare una rettifica motivata con «Salva operazione»."),
            ],
        },
    ],
    "admin": [
        {
            "id": "permessi",
            "titolo": "Chi vede quale area",
            "blocchi": [
                ("def", [
                    ("Accesso al modulo", "report_conformita.modulo.view"),
                    ("Qualità e processi", "report_conformita.qualita.view"),
                    ("Competenze e qualifiche", "report_conformita.persone.view"),
                    ("Salute e sicurezza", "report_conformita.sicurezza.view"),
                    ("Sicurezza delle informazioni", "report_conformita.it.view (va assegnato a mano)"),
                    ("Parità di genere", "report_conformita.parita.view: di default a admin e HR"),
                    ("Backup e integrità del portale", "report_conformita.backup.view: di default al solo ruolo admin; serve anche l'area Sicurezza delle informazioni"),
                ]),
                ("p", "Si assegnano in Amministrazione → Accessi. Ogni download PDF/Excel resta registrato nel registro di audit."),
            ],
        },
        {
            "id": "backup-pianificato",
            "titolo": "Inviare il report «Backup e integrità» per mail",
            "blocchi": [
                ("passi", [
                    "Apri Amministrazione → Centro report → «Pianificati» e crea una pianificazione sul report «Backup e integrità».",
                    "Settimanale: contenuto «Ultimi 7 giorni», ogni lunedì alle 08. Mensile: contenuto «Mese precedente», giorno 1 alle 08.",
                    "Scegli i destinatari tra gli utenti del portale e salva.",
                ]),
                ("p", "Il file parte solo verso chi ha il permesso del report (gli amministratori del portale): gli altri destinatari "
                      "vengono saltati e l'invio risulta «Inviato in parte». Ogni invio resta nel registro delle emissioni."),
            ],
        },
    ],
    "problemi": [
        {
            "sintomo": "Un report dice «Non calcolabile» o il Registro accessi dice «Non leggibile»",
            "perche": "il modulo di origine ha dato un errore, oppure il database del Registro accessi non risponde.",
            "fare": [
                "Clicca «Ricalcola ora»: se era un problema momentaneo si risolve.",
                "Apri il modulo di origine e controlla che funzioni.",
                "Se resta, cerca «report conformità» nel log applicativo.",
            ],
        },
        {
            "sintomo": "Un report mostra zero o numeri strani",
            "perche": "il report legge i dati dei moduli: se lì mancano, manca anche qui.",
            "fare": [
                "Apri «Dati e fonti» del report e guarda da quale modulo arriva il numero.",
                "Controlla il dato nel modulo di origine (per esempio Formazione o DPI) e correggilo lì.",
                "Clicca «Aggiorna» nel report.",
            ],
        },
    ],
}
