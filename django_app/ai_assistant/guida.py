"""Guida d'uso dell'Assistente AI (pagina ``/assistente-ai/guida/``).

Testo semplice, niente HTML: il template lo mostra con l'autoescape. Blocchi di una
sezione: ("p", testo), ("ul", [voci]), ("nota", testo), ("def", [(termine, spiegazione)]).
Le etichette citate sono quelle visibili nella pagina della chat: se ne cambia una,
va aggiornata anche qui. La stessa guida è indicizzata nel RAG (``guide_portale``),
quindi l'assistente sa spiegare come si usa.
"""
from __future__ import annotations

from django.conf import settings


def _giorni() -> int:
    try:
        return max(1, int(getattr(settings, "AI_CHAT_HISTORY_RETENTION_DAYS", 90) or 90))
    except (TypeError, ValueError):
        return 90


def sezioni() -> list[dict]:
    giorni = _giorni()
    return [
        {
            "id": "scopo",
            "titolo": "A cosa serve l'assistente",
            "blocchi": [
                ("p", "L'Assistente AI risponde in italiano su come si usa il portale, sulle procedure del Sistema "
                      "di Gestione e sui dati dei moduli che puoi già vedere. Non scrive nulla nei moduli e non "
                      "prende decisioni: propone, e la decisione resta tua."),
                ("def", [
                    ("Come si fa", "«come inserisco un nuovo timbro?», «come chiudo un audit?»: risponde con i passi "
                     "e i pulsanti delle guide dei moduli e ti dà il link alla guida completa."),
                    ("Procedure", "«in che MT si parla dei timbri?»: cita codice, revisione e paragrafo del documento."),
                    ("I tuoi dati", "«quanti ticket ho aperto questo mese?», «chi è assente domani?»: legge i dati "
                     "del modulo con i tuoi permessi. Per ticket, attività, DPI e anomalie capisce il periodo "
                     "(«oggi», «questa settimana», «questo mese», il nome di un mese) e alle domande «quanti» "
                     "risponde subito con il totale. Per chi gestisce l'anagrafica: «dipendenti con più di 100 ore "
                     "di ferie» (anche «almeno 10 giorni», «meno di 8 ore di ROL») elenca tutti quelli oltre la "
                     "soglia; «dipendenti con mansione addetto uffici» filtra per mansione. Un elenco più lungo di "
                     "30 righe viene detto («ne mostro 30 su 42»): quello completo è nel modulo."),
                    ("I tuoi permessi", "«posso inserire un nuovo timbro?», «perché non vedo il pulsante Copia?»: "
                     "controlla i permessi che hai davvero sul modulo nominato e risponde sì o no per ogni azione. "
                     "Con i ruoli del portale attivi dice anche quali ruoli hai e da dove arrivano: dal tuo ruolo "
                     "nell'organigramma (cambiano se cambia quel ruolo in Anagrafica), assegnati a mano (con la "
                     "data di scadenza, se c'è) o il ruolo base Operatore. "
                     "Se manca un permesso, va chiesto a un amministratore del portale."),
                ]),
            ],
        },
        {
            "id": "domanda",
            "titolo": "Fare una domanda",
            "blocchi": [
                ("ul", [
                    "Scrivi nel riquadro in basso e premi Invio (o «Invia»). Ctrl+Enter va a capo.",
                    "«Stop» interrompe una risposta lunga: resta il testo già scritto.",
                    "Sotto ogni risposta: «Copia» la copia negli appunti, «Rigenera» la riscrive.",
                    "Le domande suggerite sotto la risposta si inviano con un clic.",
                    "Puoi fare domande di seguito («e come lo inserisco nel modulo?»): l'assistente tiene conto "
                    "degli ultimi messaggi della conversazione.",
                ]),
                ("p", "Le etichette sotto la risposta sono le fonti: verdi i dati letti dai moduli (tool:…), "
                      "blu i documenti e le guide."),
            ],
        },
        {
            "id": "cosa-faccio-qui",
            "titolo": "«Cosa faccio qui?»: la guida della pagina in cui sei",
            "blocchi": [
                ("p", "In ogni pagina del portale il pulsante «Cosa faccio qui?» nella barra in alto (scorciatoia Alt+G) apre "
                      "un pannello a destra: dice cosa c'è da fare adesso in quella pagina, a te, con i tuoi permessi, "
                      "e la pagina resta visibile accanto."),
                ("ul", [
                    "«Adesso»: lo stato della pagina in poche righe (conteggi e nomi di oggetti, mai dati di persone).",
                    "«Da fare adesso»: i passi dal più urgente, ognuno con il pulsante vero della pagina. Il pulsante "
                    "apre il riquadro, il dialogo o l'indirizzo giusto. Se non hai il permesso per un'azione, il passo non compare.",
                    "«Stati e soglie di questa pagina»: cosa significano gli stati e le soglie, con il valore impostato adesso.",
                    "«Nella guida»: i capitoli della guida del modulo. Nelle pagine senza guida dinamica trovi solo questi.",
                    "In fondo puoi scrivere una domanda: l'assistente risponde lì nel pannello e sa da quale pagina arrivi. "
                    "«Ferma» interrompe la risposta, «Apri nella chat completa» porta la domanda nella pagina dell'Assistente.",
                    "«Ti è servito?» Sì/No: registra solo la pagina e la risposta, non quello che scrivi.",
                ]),
                ("nota", "Il riquadro non usa il modello di linguaggio: stato e passi li calcola il portale, quindi "
                         "funziona anche quando l'assistente è spento. Pagine con guida dinamica oggi: Contatori IT › Asset "
                         "critici, Ticket, Assenze, Gestione anomalie, Asset e manutenzione, DPI, Checklist operativa, SMO, "
                         "Task, Scadenzario e Fornitori. "
                         "Timbri e Presenti sono esclusi."),
                ("p", "Quando chiedi «come faccio a…» nella chat, sotto la risposta compare il riquadro con la pagina e il "
                      "nome esatto del pulsante e «Apri la pagina». Se non hai il permesso lo dice e indica a chi chiederlo. "
                      "Le etichette blu delle fonti si aprono con un clic e i link nella risposta sono cliccabili."),
                ("p", "A queste domande l'assistente risponde con i passi della guida del modulo, al massimo 8, con i nomi "
                      "dei pulsanti tra «» e in fondo «Guida completa» con il link. Se la guida non descrive quello che "
                      "chiedi risponde «La guida non lo descrive» invece di inventare i passi."),
                ("p", "Ogni risposta viene controllata sulle fonti: pulsanti, numeri, date e codici di documento devono "
                      "essere scritti nella guida, nei dati o nei documenti letti. Se qualcosa non c'è compare "
                      "«Controllo la risposta sulle fonti…» e la risposta viene riscritta; quello che resta non "
                      "verificato è elencato in fondo, nel riquadro «Controllo automatico»: verificalo prima di usarlo."),
                ("p", "Accanto alle date dei dati del portale trovi la distanza da oggi, per esempio «(tra 10 giorni)»."),
                ("p", "Se per la tua domanda il portale non ha dati né documenti, l'assistente lo dice in due o tre frasi "
                      "e indica il modulo in cui cercare: non propone esempi, nomi o documenti che non ha letto."),
                ("p", "«Cosa significa lo stato Da verificare negli asset critici?»: l'assistente spiega stati e soglie "
                      "con i valori reali della configurazione."),
            ],
        },
        {
            "id": "conversazioni",
            "titolo": "Le tue conversazioni",
            "blocchi": [
                ("p", "Ogni conversazione viene salvata dopo la prima risposta e compare in «Le tue conversazioni», "
                      "sopra la chat. La vedi solo tu: gli amministratori vedono solo quante conversazioni ci sono, "
                      "mai il contenuto."),
                ("ul", [
                    "Un clic sul titolo riapre la conversazione e puoi continuarla da dove eri rimasto.",
                    "«Nuova chat» inizia una conversazione nuova: quella attuale resta nell'elenco.",
                    "× accanto a una conversazione la elimina; «Elimina tutte» cancella tutto il tuo storico.",
                    f"Una conversazione senza messaggi nuovi si cancella da sola dopo {giorni} giorni.",
                ]),
                ("nota", "Non scrivere password, token o dati personali non necessari: le conversazioni restano "
                         "salvate fino alla cancellazione."),
            ],
        },
        {
            "id": "fonti",
            "titolo": "Da dove prende le risposte",
            "blocchi": [
                ("def", [
                    ("Dati dei moduli", "ticket, assenze, attività, asset, DPI, anomalie e altri: sempre filtrati "
                     "con i tuoi permessi, come se aprissi il modulo."),
                    ("Guide dei moduli", "le guide che apri con «? Guida» nelle pagine; l'assistente usa solo "
                     "quelle dei moduli che puoi aprire."),
                    ("Documenti del Sistema di Gestione", "procedure e specifiche in vigore, con le stesse "
                     "regole di accesso dei moduli Procedure e Gestione specifiche."),
                    ("Stanza «Sapere»", "documenti, collegamenti e risorse self-help della bacheca (anche il testo dei "
                     "PDF e dei file Word caricati), i cataloghi e le dispense dei corsi; solo quelli che puoi aprire."),
                    ("FAQ curate", "risposte approvate dagli amministratori."),
                ]),
                ("p", "Se il dato non è in queste fonti, l'assistente lo dice invece di inventarlo."),
            ],
        },
        {
            "id": "personalizza",
            "titolo": "Personalizzazione, report e feedback",
            "blocchi": [
                ("ul", [
                    "«Personalizzazione risposte e limiti»: scegli Operativo, Sintetico o Dettagliato. La scelta "
                    "resta salvata in questo browser.",
                    "«Report PDF» genera un PDF sull'argomento scritto nel riquadro (o sull'ultima domanda), "
                    "con le fonti. È una bozza da verificare.",
                    "👍 e 👎 sotto la risposta: con 👎 puoi scrivere la risposta corretta. Gli amministratori "
                    "raccolgono le domande simili, fanno preparare all'AI una risposta dalle guide dei moduli e, "
                    "dopo averla controllata, la attivano come FAQ: da quel momento l'assistente la usa per tutti.",
                    "Sotto una risposta senza fonti compare un invito a premere 👎: è il modo per segnalare che "
                    "manca una risposta.",
                ]),
            ],
        },
        {
            "id": "faq",
            "titolo": "Domande frequenti",
            "blocchi": [
                ("def", [
                    ("Dice che non trova il dato.", "Il modulo non ha un collegamento per l'assistente o non hai "
                     "il permesso di vederlo: apri il modulo dal menu."),
                    ("Ha risposto una cosa sbagliata.", "Usa 👎 e scrivi la risposta corretta."),
                    ("Non vedo «Le tue conversazioni».", "Lo storico è stato spento dagli amministratori."),
                    ("Ho cancellato una conversazione per errore.", "Non si può recuperare."),
                ]),
            ],
        },
    ]
