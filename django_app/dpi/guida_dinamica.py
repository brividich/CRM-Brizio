"""Guida dinamica dei DPI: la dashboard (la mia dotazione e il «Da fare») e la gestione delle richieste.

Lo stato viene dalle stesse funzioni della dashboard: ``dotazione.dotazione`` per i DPI di chi guarda e
``views._da_fare`` per le tessere di chi approva o gestisce, così la guida non dice cose diverse dalla pagina.
Privacy: di chi guarda solo le sue richieste e i suoi DPI (categorie, stati, scadenze); per chi gestisce solo
conteggi. Mai nomi di persone, mai motivazioni o note.
"""
from __future__ import annotations

from collections import Counter

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "DPI"
CHI_GESTISCE = "chi ha il permesso «DPI - Gestione richieste e impostazioni»"
MAX_MIEI = 4      # passi sui DPI di chi guarda, per lasciare posto alle tessere
_LIVELLI = {"rosso": "danger", "arancione": "warn", "blu": "info"}

# Cosa fare dietro a ogni tessera del «Da fare» (chiave = inizio dell'etichetta della tessera).
_AIUTI = (
    ("In attesa di approvazione", "Nell'elenco apri ogni richiesta con «Gestisci →» e approvala o rifiutala."),
    ("Da consegnare", "Al Banco consegne passa il badge o cerca la persona, controlla i DPI e conferma la consegna."),
    ("Da riordinare", "Sono i modelli esauriti o sotto la scorta minima: all'arrivo della merce registra il carico."),
    ("Scarpe da gestire", "Nella pagina Scarpe trovi le richieste da ordinare al negozio e quelle fuori convenzione."),
    ("DPI scaduti", "Sono DPI già consegnati e oltre la scadenza: va fatta la richiesta del ricambio."),
    ("In scadenza", "Sono DPI già consegnati che scadono a breve: conviene chiedere il ricambio adesso."),
)
# Sulla pagina «Gestione DPI» le tessere non ci sono: la stessa coda si apre da queste voci.
_VOCI_MENU = (("Da consegnare", "Banco consegne"), ("Da riordinare", "Magazzino"), ("Scarpe da gestire", "Scarpe"))


def _gestore(request) -> bool:
    from .views import _is_gestore

    return bool(_is_gestore(request))


def _puo_gestione(request) -> bool:
    """Stesso controllo di ``views.gestione_list``: chi gestisce, chi approva o il preposto scelto in una richiesta."""
    from .models import RichiestaDPI
    from .views import _gestione_scope, _is_gestore, _legacy_id

    consentito, _scope = _gestione_scope(request, _is_gestore(request))
    if consentito:
        return True
    me = _legacy_id(request)
    return bool(me and RichiestaDPI.objects.filter(preposto_legacy_id=me).exclude(richiedente_legacy_id=me).exists())


def _puo_scarpe(request) -> bool:
    from .mie_attivita import puo_scarpe

    return bool(puo_scarpe(request))


def _tessere(request) -> list[dict]:
    from .views import _da_fare, _is_gestore

    return [t for t in _da_fare(request, _is_gestore(request)) if t["n"]]


def _aiuto(etichetta: str) -> str:
    return next((testo for inizio, testo in _AIUTI if etichetta.startswith(inizio)), "")


def _nome(richiesta) -> str:
    """Categoria e tipo del DPI: nomi di catalogo, nessun dato della persona."""
    return f"{richiesta.categoria.nome} · {richiesta.tipo_dpi.nome}" if richiesta.tipo_dpi_id else richiesta.categoria.nome


def _giorni(n: int) -> str:
    return "1 giorno" if n == 1 else f"{n} giorni"


def _spiegazioni() -> list[Spiegazione]:
    from . import dotazione
    from .conferme import ORE_AUTOCONFERMA
    from .models import ConfermaConsegnaDPI, StatoRichiesta

    S = StatoRichiesta
    avviso = f"{dotazione.GIORNI_AVVISO} giorni"
    return [
        Spiegazione(S.INVIATA.label, "La richiesta è partita e aspetta l'approvazione del responsabile o del "
                    "preposto. Finché è in questo stato chi l'ha fatta può ancora annullarla."),
        Spiegazione(S.APPROVATA.label, "Il responsabile ha detto sì: il magazzino la prepara (le scarpe passano "
                    "dall'ordine al negozio). Non è ancora consegnata."),
        Spiegazione("Pronta al ritiro", "Richiesta approvata e già preparata: il dipendente è stato avvisato e può "
                    "passare a ritirare il DPI. Diventa «Consegnata» alla consegna."),
        Spiegazione("Ordinata", "Scarpe in convenzione già inserite in un ordine al negozio: si aspetta l'arrivo."),
        Spiegazione(S.CONSEGNATA.label, "Il DPI è stato consegnato: da qui parte la scadenza stimata, calcolata "
                    "dalla vita utile del modello o della categoria."),
        Spiegazione(S.RIFIUTATA.label, "Il responsabile o chi gestisce i DPI non ha approvato la richiesta."),
        Spiegazione(S.ANNULLATA.label, "La richiesta è stata ritirata prima della consegna."),
        Spiegazione("In scadenza", "DPI consegnato la cui scadenza stimata cade entro il periodo di avviso: riga "
                    "arancione, con il pulsante «Richiedi il ricambio».", f"entro {avviso}"),
        Spiegazione("Scaduto", "DPI consegnato con la scadenza stimata già passata e non ancora sostituito: riga "
                    "rossa, va chiesto il ricambio."),
        Spiegazione("Da riordinare", "Modelli a magazzino esauriti oppure con giacenza uguale o sotto la scorta "
                    "minima del modello. Zero se il magazzino non ha ancora movimenti."),
        Spiegazione(f"Ricevuta {ConfermaConsegnaDPI.Stato.IN_ATTESA.label.lower()}", "Consegna fatta senza badge, "
                    "firma o ricevuta su carta: se nessuno la contesta si conferma da sola.",
                    f"dopo {ORE_AUTOCONFERMA} ore"),
    ]


class PaginaDashboard(Pagina):
    rotte = ("dpi:dashboard",)
    modulo = MODULO
    titolo = "Dashboard"

    def _mia(self, request):
        from . import dotazione
        from .views import _legacy_id

        legacy_id = _legacy_id(request)
        return dotazione.dotazione(legacy_id) if legacy_id else None

    def stato(self, request, kwargs):
        righe = []
        mia = self._mia(request)
        if mia is None:
            righe.append("Il tuo utente non è collegato a una scheda dipendente: la tua dotazione non è disponibile.")
        else:
            semafori = Counter(x["semaforo"] for x in mia["righe"])
            righe.append(
                f"I tuoi DPI in carico: {len(mia['righe'])}. Scaduti: {semafori['rosso']}. "
                f"In scadenza: {semafori['arancione']}. Da sostituire senza ricambio già chiesto: {mia['n_da_sostituire']}."
            )
            if mia["aperte"]:
                stati = Counter(a["richiesta"].label_stato for a in mia["aperte"])
                righe.append(
                    f"Le tue richieste in corso: {len(mia['aperte'])} ("
                    + ", ".join(f"{stato} {n}" for stato, n in stati.items()) + ")."
                )
            if mia["mancanti"]:
                nomi = ", ".join(x["categoria"].nome for x in mia["mancanti"][:5])
                righe.append(f"Previsti dalla tua mansione e non ancora consegnati: {nomi}.")
        tessere = _tessere(request)
        if tessere:
            righe.append("Da fare: " + "; ".join(f"{t['etichetta']} {t['n']}" for t in tessere) + ".")
        return righe

    def passi(self, request, kwargs):
        mia = self._mia(request)
        urgenti, attese = [], []
        if mia is not None:
            da_cambiare = [x for x in mia["righe"] if x["semaforo"] in ("rosso", "arancione") and not x["ricambio_aperto"]]
            for x in da_cambiare:
                if x["semaforo"] == "rosso":
                    testo, livello = f"{_nome(x['richiesta'])}: scaduto da {_giorni(x['giorni_fa'])}.", "danger"
                elif x["giorni"] == 0:
                    testo, livello = f"{_nome(x['richiesta'])}: scade oggi.", "warn"
                else:
                    testo, livello = f"{_nome(x['richiesta'])}: scade tra {_giorni(x['giorni'])}.", "warn"
                urgenti.append(Passo(testo, "Si apre la nuova richiesta già compilata con lo stesso DPI.",
                                     livello, "Richiedi il ricambio", "url", x["url_ricambio"]))
            for x in mia["mancanti"]:
                urgenti.append(Passo(
                    f"{x['categoria'].nome}: previsto dalla tua mansione, non ancora consegnato.",
                    "Si apre la nuova richiesta già compilata con questo DPI.",
                    "warn", "Richiedi", "url", x["url"],
                ))
            urgenti.sort(key=lambda p: p.livello != "danger")
            for a in mia["aperte"]:
                if a["richiesta"].is_pronta_ritiro:
                    attese.append(Passo(
                        f"{_nome(a['richiesta'])} ({a['richiesta'].numero}): {a['passo']}", "", "info", "",
                        "url", reverse("dpi:detail", args=[a["richiesta"].pk]),
                    ))
        # Le tessere restano nell'ordine della pagina: prima le approvazioni, poi consegne, scorte e scadenze.
        tessere = [
            Passo(f"{t['etichetta']}: {t['n']}." + (f" ({t['nota']})" if t["nota"] else ""), _aiuto(t["etichetta"]),
                  _LIVELLI.get(t["tono"], "info"), t["etichetta"], "url", t["url"])
            for t in _tessere(request)
        ]
        return urgenti[:MAX_MIEI] + tessere + attese[:MAX_MIEI]

    def spiegazioni(self, request, kwargs):
        return _spiegazioni()


class PaginaGestione(Pagina):
    rotte = ("dpi:gestione_list",)
    modulo = MODULO
    titolo = "Gestione richieste"

    def puo_vedere(self, request, kwargs):
        return _puo_gestione(request)

    def stato(self, request, kwargs):
        tessere = _tessere(request)
        if not tessere:
            return ["Nessuna richiesta in attesa e nessun DPI scaduto o in scadenza nel tuo perimetro."]
        return [f"{t['etichetta']}: {t['n']}." + (f" ({t['nota']})" if t["nota"] else "") for t in tessere]

    def passi(self, request, kwargs):
        lista = reverse("dpi:gestione_list")
        passi = []
        for t in _tessere(request):
            # Le code che stanno in questa pagina si aprono filtrate; le altre dalla loro voce di menu.
            pulsante = "Gestisci →" if t["url"].startswith(lista) else next(
                (voce for inizio, voce in _VOCI_MENU if t["etichetta"].startswith(inizio)), t["etichetta"])
            passi.append(Passo(f"{t['etichetta']}: {t['n']}.", _aiuto(t["etichetta"]),
                               _LIVELLI.get(t["tono"], "info"), pulsante, "url", t["url"]))
        return passi

    def spiegazioni(self, request, kwargs):
        return _spiegazioni()


def _scenario_richiesta_da_approvare(request) -> dict:
    """Una richiesta appena inviata, in attesa di approvazione: chi guarda gestisce i DPI."""
    from .models import CategoriaDPI, RichiestaDPI, StatoRichiesta

    categoria = CategoriaDPI.objects.create(nome="Guanti di prova")
    RichiestaDPI.objects.create(
        categoria=categoria, stato=StatoRichiesta.INVIATA, richiedente_nome="Dipendente di prova",
        richiedente_email="prova@example.com",
    )
    return {}


# Scenari sintetici per ``ai_eval --guida``: creano righe di prova dentro una transazione che viene annullata.
SCENARI = {"richiesta_da_approvare": _scenario_richiesta_da_approvare}

PAGINE = [PaginaDashboard(), PaginaGestione()]

COMANDI = [
    Comando("dpi chiedere chiedo richiedere richiesta nuova nuovi guanti scarpe occhiali casco tuta ricambio rotto perso",
            "+ Nuova richiesta", "DPI › Dashboard", "dpi:nuova"),
    Comando("dpi storico consegne ricevuti passati vecchie richieste", "Il mio storico",
            "DPI › Il mio storico", "dpi:storico"),
    Comando("dpi approvare approvo rifiutare richiesta richieste attesa approvazione", "Gestisci →",
            "DPI › Gestione richieste", "dpi:gestione_list", query="?stato=INVIATA",
            permesso=_puo_gestione, chi="il responsabile del reparto o chi gestisce i DPI"),
    Comando("dpi consegnare consegna consegno banco badge ritiro distribuire", "Consegna con badge",
            "DPI › Banco consegne", "dpi:banco", permesso=_gestore, chi=CHI_GESTISCE),
    Comando("dpi magazzino carico caricare ddt giacenza giacenze scorta scorte riordino", "Carica a magazzino",
            "DPI › Magazzino", "dpi:magazzino", permesso=_gestore, chi=CHI_GESTISCE),
    Comando("dpi scarpe antinfortunistiche negozio ordine ordinare convenzione fattura", "Scarpe",
            "DPI › Scarpe", "dpi:negozio", permesso=_puo_scarpe, chi=CHI_GESTISCE),
    Comando("dpi documenti documento scheda tecnica certificato caricare modello", "Carica documenti",
            "DPI › Documenti", "dpi:documenti", permesso=_gestore, chi=CHI_GESTISCE),
    Comando("dpi report conformita dotazione persone mancanti consegne", "Report",
            "DPI › Report", "dpi:report_persone", permesso=_gestore, chi=CHI_GESTISCE),
]
