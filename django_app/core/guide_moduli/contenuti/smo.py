"""Centro guide: SMO - Schede modifica lavorazione (MOD.003). Le sezioni d'uso sono quelle di ``smo/guida.py``."""

from smo.guida import SEZIONI as _SEZIONI

GUIDA = {
    "slug": "smo",
    "titolo": "SMO - Schede modifica lavorazione",
    "area": "Produzione e operations",
    "sintesi": "Il MOD.003 nel portale: richiesta, esecuzione (CAM specialist) e verifica CQU delle modifiche ad attrezzatura, "
               "programma o ciclo, collegate a NC e quote CMM.",
    "parole": "smo mod003 mod.003 scheda modifica lavorazione modifica programma cam specialist attrezzatura utensili ciclo "
              "fasi revisione programma cqu verifica da gestire esecutore redattore",
    "url": "smo:da_gestire",
    "prefissi": ("/smo/",),
    "dettaglio": [
        ("Guida SMO", "smo:guida"),
    ],
    "uso": [s for s in _SEZIONI if s["id"] != "admin"],
    "admin": [s for s in _SEZIONI if s["id"] == "admin"],
    "problemi": [
        {
            "sintomo": "Il CAM specialist non vede la SMO in «Da gestire»",
            "fare": [
                "Controlla che abbia il permesso «SMO - Eseguire».",
                "La SMO deve essere emessa («Da eseguire»): le bozze le vede solo chi le ha scritte.",
                "Se è assegnata a un altro esecutore compare solo a quello; senza esecutore compare a tutti in «senza esecutore».",
            ],
        },
        {
            "sintomo": "Il CQU non riesce a verificare una SMO",
            "perche": "chi ha eseguito la modifica non può verificarla.",
            "fare": ["Serve un'altra persona con «SMO - Verificare (CQU)»."],
        },
        {
            "sintomo": "Non arrivano gli avvisi",
            "fare": [
                "Impostazioni SMO: la persona deve essere in «Chi esegue» o «Chi verifica».",
                "Notifiche nel portale: l'utente deve essere collegato a un utente del portale; l'email parte solo se "
                "«Manda anche l'email» è acceso e la persona ha un indirizzo.",
            ],
        },
        {
            "sintomo": "Il confronto prima/dopo della quota è vuoto",
            "fare": [
                "La SMO deve essere eseguita e collegata a una quota (si crea da «Apri una SMO su questa quota» in Analisi quote).",
                "Servono report CMM letti dopo il giorno dell'esecuzione; l'indice compare con almeno 5 pezzi per lato.",
            ],
        },
    ],
}
