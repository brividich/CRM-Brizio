"""Guida d'uso di Refresh procedure (rilettura delle procedure), distinta da quella di CN-SGI.

Si apre con «? Guida» (``?guida=1``) da ogni pagina del Refresh e si scarica in PDF con ``?guida=pdf``.
Gli stessi capitoli alimentano il Centro guide (``core/guide_moduli/contenuti/refresh_procedure.py``).
Le etichette sono quelle visibili nelle pagine e le soglie quelle del codice (``refresh.GIORNI_URGENTE``):
se ne cambia una, va cambiata anche qui.
"""
from __future__ import annotations

from functools import wraps

from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

DOC_TITOLO = "Refresh procedure"
DOC_SOTTOTITOLO = "Guida d'uso della rilettura delle procedure nel portale NOVICROM HUB"

USO: list[dict] = [
    {
        "id": "in-breve",
        "titolo": "Refresh procedure in breve",
        "blocchi": [
            ("p", "Un refresh chiede a un gruppo di persone di rileggere una o più procedure del sistema di gestione entro una data. "
                  "Per ogni documento vedi cosa è cambiato, lo leggi e confermi, lasciando se vuoi una nota per chi ha organizzato il refresh. "
                  "Non ci sono test. Data, ora, revisione e nota della conferma restano come evidenza."),
            ("def", [
                ("Refresh", "il percorso di rilettura: documenti, persone e scadenza."),
                ("CN-SGI", "l'archivio di tutti i documenti in vigore. Il Refresh usa i suoi documenti; dalla scheda di ogni documento si apre CN-SGI."),
                ("Nota", "quello che vuoi far sapere su un documento: un dubbio, un passaggio poco chiaro, come lo applichi. La legge chi organizza il refresh."),
            ]),
        ],
    },
    {
        "id": "letture",
        "titolo": "Le mie letture",
        "blocchi": [
            ("p", "Apri «Refresh procedure» dal menu (o «Letture da fare» in «Per me»). Ogni refresh è una scheda con la scadenza scritta in parole, "
                  "quanti documenti hai letto e lo stato di ciascuno: Da leggere, Iniziato, Letto, Scaduto."),
            ("ul", [
                "La scheda ha il bordo arancione se mancano 7 giorni o meno, rosso se la scadenza è passata, verde se hai finito.",
                "«Inizia» o «Continua» apre il documento da cui ripartire. Puoi anche cliccare un documento dell'elenco.",
                "Il numero accanto a «Le mie letture» dice quanti documenti ti restano.",
                "Sotto, «Completati» elenca i refresh finiti; a destra «Le mie segnalazioni» mostra le correzioni che hai proposto e il loro stato.",
            ]),
        ],
    },
    {
        "id": "lettore",
        "titolo": "Leggere un documento passo per passo",
        "blocchi": [
            ("passi", [
                "«Cosa cambia»: i paragrafi nuovi, cambiati o tolti rispetto alla revisione precedente. «leggi il paragrafo →» porta dritto al testo. Se è una prima lettura il passo lo dice.",
                "«Leggi»: il testo del documento con l'indice a sinistra; i paragrafi cambiati sono evidenziati. Tabelle e figure sono nell'originale: «Apri l'originale ↗».",
                "«Conferma»: scrivi le note (facoltative), spunta la dichiarazione e clicca «Confermo la lettura». Il portale passa da solo al documento successivo del refresh.",
                "Dopo la conferma la nota si può ancora cambiare: riapri il documento e «Salva la nota».",
            ]),
            ("p", "In fondo a ogni passo, «Hai notato un errore o un passaggio poco chiaro?» manda una proposta di correzione a chi gestisce le procedure."),
        ],
    },
]

ADMIN: list[dict] = [
    {
        "id": "nuovo",
        "titolo": "Creare un refresh (per chi organizza)",
        "blocchi": [
            ("passi", [
                "Apri «I refresh» → «+ Nuovo refresh».",
                "1 Cosa rileggere: cerca per codice o titolo e clicca «+ Aggiungi». L'ordine è quello in cui le persone li leggeranno.",
                "2 A chi: aggiungi persone per reparto, per mansione, per ruolo del portale, «Chi aveva letto la revisione precedente» dei documenti scelti, oppure «Una per una». Un gruppo già scelto si toglie cliccandolo di nuovo.",
                "3 Entro quando: nome, data (7, 15 o 30 giorni con un clic) e il perché, che le persone leggono.",
                "«Pubblica e avvisa» manda la notifica a tutti; «Salva come bozza» non avvisa nessuno e si pubblica dopo dal dettaglio.",
            ]),
            ("p", "Dalla scheda di un documento in CN-SGI, «Chiedi la rilettura» crea e pubblica subito un refresh per chi aveva letto le revisioni precedenti."),
        ],
    },
    {
        "id": "seguire",
        "titolo": "Seguire un refresh (per chi organizza)",
        "blocchi": [
            ("ul", [
                "«I refresh» elenca In corso, Bozze e Chiusi con avanzamento, persone, documenti e scadenza.",
                "Nel dettaglio la griglia «Chi ha letto cosa» mostra persona per persona lo stato di ogni documento; «Chi manca» lascia solo chi non ha finito.",
                "«Sollecita chi manca» manda a chi non ha finito una notifica nel portale e una mail con l'elenco dei documenti; «Ultimo sollecito» dice quando è stato fatto. Ogni mattina alle 06:45 partono anche i solleciti automatici, se accesi in «Impostazioni» del Refresh.",
                "«+ Aggiungi persone» e «+ Aggiungi documenti»: un documento aggiunto va a tutte le persone già nel refresh.",
                "«Togli» annulla le letture non ancora fatte di una persona; quelle confermate restano.",
                "«Note delle persone» raccoglie le note lasciate confermando; nella griglia ✎ segna le letture con una nota (passaci sopra per leggerla).",
                "«Altre azioni»: «Chiudi il refresh» (le letture restano), «Report ed esportazione», «Elimina» solo per i refresh di prova: se qualcuno ha già confermato una lettura o fatto un quiz il refresh non si elimina, si chiude.",
            ]),
            ("p", "«Avanzamento» apre i report per persona, per documento, per refresh e la matrice per reparto, con l'esportazione CSV per gli audit."),
            ("p", "«Impostazioni» (del Refresh) ha i numeri di tutte le letture (chieste, lette, da leggere, scadute, con una nota: ogni numero apre il report) "
                  "e i solleciti automatici: promemoria prima della scadenza (es. 7,2 giorni), sollecito a chi è in ritardo ogni N giorni, riepilogo settimanale per chi gestisce."),
        ],
    },
]

SEZIONI: list[dict] = USO + ADMIN


def con_guida_refresh(view_func):
    """La view risponde con la guida del Refresh a ``?guida=1`` (pagina) o ``?guida=pdf``."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        formato = str(request.GET.get("guida") or "").strip().lower()
        if request.method == "GET" and formato in ("1", "pdf"):
            return guida_response(request, formato)
        return view_func(request, *args, **kwargs)

    return _wrapped


def guida_response(request, formato: str) -> HttpResponse:
    if formato == "pdf":
        from core.guida_pdf import render_guida_pdf

        autore = (request.user.get_full_name() or request.user.get_username() or "").strip()
        pdf = render_guida_pdf(
            titolo=DOC_TITOLO,
            sottotitolo=DOC_SOTTOTITOLO,
            sezioni=SEZIONI,
            generato_da=autore,
            generato_il=timezone.localdate().strftime("%d-%m-%Y"),
        )
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = 'attachment; filename="Guida_Refresh_procedure.pdf"'
        return response
    return render(request, "procedure_refresh/libreria/guida.html", {
        "doc_titolo": DOC_TITOLO,
        "sezioni": SEZIONI,
        "torna_url": request.path,
    })
