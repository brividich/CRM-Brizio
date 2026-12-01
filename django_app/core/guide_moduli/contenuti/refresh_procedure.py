"""Centro guide: Refresh procedure (rilettura delle procedure). I capitoli sono quelli della guida in-app."""
from procedure_refresh.guida_refresh import ADMIN, USO

GUIDA = {
    "slug": "refresh_procedure",
    "titolo": "Refresh procedure",
    "area": "Qualità e sistema di gestione",
    "sintesi": "La rilettura delle procedure: cosa cambia, lettura e conferma con le note delle persone, senza test, con l'evidenza di chi ha letto.",
    "parole": "refresh rilettura rileggere presa visione lettura letture conferma nota note sollecito scadenza procedura procedure mt mtsi",
    "url": "procedure_refresh:my_assignments",
    "prefissi": ("/procedure-refresh/letture/", "/procedure-refresh/admin/campagne/", "/procedure-refresh/admin/report/"),
    "uso": USO,
    "admin": ADMIN,
    "problemi": [
        {
            "sintomo": "Non partono i solleciti",
            "fare": [
                "Controlla in «Impostazioni» del Refresh che i solleciti email siano attivi.",
                "Amministrazione → Monitoring → «Salute degli schedule»: controlla il lavoro delle scadenze delle procedure.",
                "Controlla che i destinatari abbiano l'email di notifica in Anagrafica.",
            ],
        },
        {
            "sintomo": "Una lettura risulta «Scaduta» prima che arrivi il sollecito",
            "perche": "i contatori contano subito le letture con la scadenza passata; lo stato sulla riga cambia con il controllo delle 06:45.",
            "fare": [
                "Dal dettaglio del refresh usa «Sollecita chi manca» per avvisare subito.",
            ],
        },
        {
            "sintomo": "Il passo «Leggi» mostra il PDF invece del testo",
            "perche": "il testo del documento non è stato estratto (file scansionato o protetto, o revisione appena arrivata).",
            "fare": [
                "La lettura funziona lo stesso con il PDF; «Cosa cambia» compare quando entrambe le revisioni hanno il testo.",
            ],
        },
    ],
}
