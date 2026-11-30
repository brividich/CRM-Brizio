"""Centro guide: Refresh procedure (rilettura delle procedure). I capitoli sono quelli della guida in-app."""
from procedure_refresh.guida_refresh import ADMIN, USO

GUIDA = {
    "slug": "refresh_procedure",
    "titolo": "Refresh procedure",
    "area": "Qualità e sistema di gestione",
    "sintesi": "La rilettura delle procedure come un piccolo corso: cosa cambia, lettura, verifica e conferma, con l'evidenza di chi ha letto.",
    "parole": "refresh rilettura rileggere presa visione lettura letture conferma verifica quiz domande sollecito scadenza procedura procedure mt mtsi",
    "url": "procedure_refresh:my_assignments",
    "prefissi": ("/procedure-refresh/letture/", "/procedure-refresh/admin/campagne/", "/procedure-refresh/admin/report/"),
    "uso": USO,
    "admin": ADMIN,
    "problemi": [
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
        {
            "sintomo": "Una persona non riesce a confermare",
            "perche": "il refresh chiede una soglia di risposte giuste nella verifica.",
            "fare": [
                "La persona rilegge e riprova la verifica: i tentativi non hanno limite e restano registrati.",
                "Se la soglia è troppo alta, «Modifica» nel dettaglio del refresh la cambia.",
            ],
        },
        {
            "sintomo": "«✨ Proponi con l'AI» non propone domande",
            "fare": [
                "Serve il testo estratto della revisione e l'assistente AI raggiungibile (vedi la guida dell'assistente AI).",
                "Le domande si possono sempre scrivere a mano nello stesso modulo.",
            ],
        },
    ],
}
