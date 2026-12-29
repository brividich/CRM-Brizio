"""Guida dinamica dei Fornitori: cruscotto, elenco e scheda del fornitore.

Lo stato viene dalle stesse funzioni delle viste: ``collegamenti.da_guardare`` e ``collegamenti.ditte_attese``
per il cruscotto, ``requisiti.stati_per_fornitori`` / ``requisiti.stato_fornitore`` per i documenti di sicurezza
(art. 26 D.Lgs. 81/2008). Le viste del modulo hanno solo il login: decide l'ACL del percorso, già controllata
dal registro prima di leggere lo stato.

Privacy: solo conteggi e tipi di documento. Mai ragioni sociali (una ditta individuale porta il nome di una
persona), contatti, note, importi delle singole righe o nomi dei tecnici. «Accessi esterni» (chi è entrato
dal GuestPortal) resta fuori: sono presenze di persone.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Fornitori"
CHI_GESTISCE = "chi gestisce l'anagrafica fornitori (permesso sul modulo Fornitori)"


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def _conteggi_requisiti() -> dict[str, int]:
    """Ditte attive che lavorano in sede, per esito dei documenti: stesso insieme di ``da_guardare``."""
    from anagrafica.models import Fornitore

    from .requisiti import ESITO_IN_SCADENZA, ESITO_NON_IN_REGOLA, ESITO_OK, stati_per_fornitori

    stati = stati_per_fornitori(
        Fornitore.objects.filter(is_active=True, accede_in_sede=True).values_list("pk", flat=True)
    ).values()
    conta = {ESITO_OK: 0, ESITO_IN_SCADENZA: 0, ESITO_NON_IN_REGOLA: 0}
    for s in stati:
        if s.esito in conta:
            conta[s.esito] += 1
    return conta


def _spiegazioni_requisiti() -> list[Spiegazione]:
    from .requisiti import (
        ESITO_IN_SCADENZA, ESITO_NON_IN_REGOLA, ESITO_NON_RICHIESTO, ESITO_OK, ETICHETTE_ESITO, GIORNI_PREAVVISO,
        REQUISITI,
    )

    obbligatori = ", ".join(e for _t, e, o in REQUISITI if o)
    consigliati = ", ".join(e for _t, e, o in REQUISITI if not o)
    return [
        Spiegazione("Lavora nei nostri locali", "Casella della scheda fornitore per appalti, manutenzioni e servizi "
                    "svolti in azienda: solo per queste ditte si controllano i documenti di sicurezza "
                    "(art. 26 D.Lgs. 81/2008)."),
        Spiegazione("Documenti di sicurezza", "I documenti caricati nella scheda «Documenti» con il loro tipo. Per "
                    "ogni tipo vale quello con la scadenza più lontana; un documento senza scadenza vale finché "
                    "non viene sostituito.", f"obbligatori: {obbligatori}; consigliati: {consigliati}"),
        Spiegazione(ETICHETTE_ESITO[ESITO_OK], "Tutti i documenti obbligatori sono caricati e validi."),
        Spiegazione(ETICHETTE_ESITO[ESITO_IN_SCADENZA], "Nessun documento obbligatorio manca, ma almeno uno "
                    "scade a breve.", f"entro {GIORNI_PREAVVISO} giorni"),
        Spiegazione(ETICHETTE_ESITO[ESITO_NON_IN_REGOLA], "Almeno un documento obbligatorio manca o è già "
                    "scaduto. È un avviso: nessun ingresso viene bloccato."),
        Spiegazione(ETICHETTE_ESITO[ESITO_NON_RICHIESTO], "La ditta non ha «Lavora nei nostri locali»: i "
                    "documenti di sicurezza non si controllano."),
    ]


def _spiegazione_avvisi() -> Spiegazione:
    from core.models import SiteConfig

    from .requisiti import GIORNI_DITTE_ATTESE
    from .tasks import CHIAVE_RUOLI, GIORNI_RIPETI_AVVISO, RUOLI_PREDEFINITI

    ruoli = SiteConfig.get(CHIAVE_RUOLI, RUOLI_PREDEFINITI) or RUOLI_PREDEFINITI
    return Spiegazione(
        "Ditte attese con i documenti non in regola",
        "Ditte che lavorano in sede con un intervento aperto (manutenzione, interventi o ticket delegato) e con i "
        "documenti che non saranno in regola il giorno dell'intervento. Chi ricopre i ruoli indicati riceve una "
        "notifica nel portale (mai una mail) ogni mattina feriale e quando la ditta entra dal GuestPortal.",
        f"interventi entro {GIORNI_DITTE_ATTESE} giorni; avvisati i ruoli {ruoli}; avviso ripetuto dopo "
        f"{GIORNI_RIPETI_AVVISO} giorni se i problemi non cambiano",
    )


# ── Cruscotto ────────────────────────────────────────────────────────────────

class PaginaCruscotto(Pagina):
    rotte = ("fornitori:index",)
    modulo = MODULO
    titolo = "Anagrafica Fornitori"

    def stato(self, request, kwargs):
        from anagrafica.models import Fornitore, FornitoreAsset, FornitoreOrdine

        from . import collegamenti as col

        attivi = Fornitore.objects.filter(is_active=True).count()
        tutti = Fornitore.objects.count()
        if not tutti:
            return ["Nessun fornitore ancora registrato."]
        righe = [
            f"Fornitori attivi: {attivi} su {tutti} (inattivi: {tutti - attivi}).",
            f"Ordini registrati: {FornitoreOrdine.objects.count()}. Asset assegnati a fornitori: "
            f"{FornitoreAsset.objects.count()}.",
        ]
        voci = col.da_guardare(request)
        if voci:
            righe.append("Da guardare: " + "; ".join(f"{v['n']} {v['testo']}" for v in voci) + ".")
        else:
            righe.append("Da guardare: niente.")
        attese = col.ditte_attese(request)
        if attese:
            righe.append(f"Ditte attese con i documenti non in regola: {len(attese)}.")
        return righe

    def passi(self, request, kwargs):
        from . import collegamenti as col

        passi: list[Passo] = []
        for v in col.da_guardare(request):
            if not v["url"].startswith("/"):
                continue
            passi.append(Passo(
                testo=f"{v['n']} {v['testo']}.",
                aiuto="La voce in «Da guardare» apre l'elenco già filtrato: da lì apri ogni scheda.",
                livello=v["livello"], pulsante=v["testo"], azione="url", bersaglio=v["url"],
            ))
        attese = col.ditte_attese(request)
        if attese:
            prima = attese[0]
            passi.insert(1 if passi and passi[0].livello == "danger" else 0, Passo(
                testo=f"{_plurale(len(attese), 'ditta attesa ha', 'ditte attese hanno')} i documenti che non "
                      "saranno in regola il giorno dell'intervento.",
                aiuto="Nel riquadro «Ditte attese con i documenti non in regola» apri la ditta e, nella scheda "
                      "«Documenti», carica i documenti mancanti o rinnovati con la loro scadenza.",
                livello="danger", pulsante="+ Carica documento", azione="url",
                bersaglio=reverse("fornitori:fornitore_detail", args=[prima.fornitore_id]) + "#tab-docs",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            *_spiegazioni_requisiti(),
            _spiegazione_avvisi(),
            Spiegazione("Inattivi", "Fornitori disattivati con «Disattiva» nella scheda: restano in archivio con "
                        "i loro dati e si riattivano con «Riattiva»."),
            Spiegazione("Spesa totale", "Somma degli importi degli ordini di tutti i fornitori, ordini annullati "
                        "esclusi."),
        ]


# ── Elenco ───────────────────────────────────────────────────────────────────

class PaginaElenco(Pagina):
    rotte = ("fornitori:fornitori_list",)
    modulo = MODULO
    titolo = "Elenco fornitori"

    def stato(self, request, kwargs):
        from anagrafica.models import Fornitore

        from .requisiti import ESITO_IN_SCADENZA, ESITO_NON_IN_REGOLA, ESITO_OK, ETICHETTE_ESITO

        tutti = Fornitore.objects.count()
        attivi = Fornitore.objects.filter(is_active=True).count()
        if not tutti:
            return ["Nessun fornitore ancora registrato."]
        c = _conteggi_requisiti()
        in_sede = sum(c.values())
        righe = [f"Fornitori: {tutti} (attivi: {attivi}, inattivi: {tutti - attivi})."]
        if in_sede:
            righe.append(
                f"Ditte attive che lavorano in sede: {in_sede} ({ETICHETTE_ESITO[ESITO_NON_IN_REGOLA]}: "
                f"{c[ESITO_NON_IN_REGOLA]}, {ETICHETTE_ESITO[ESITO_IN_SCADENZA]}: {c[ESITO_IN_SCADENZA]}, "
                f"{ETICHETTE_ESITO[ESITO_OK]}: {c[ESITO_OK]})."
            )
        return righe

    def passi(self, request, kwargs):
        from .requisiti import ESITO_IN_SCADENZA, ESITO_NON_IN_REGOLA, ETICHETTE_ESITO, GIORNI_PREAVVISO

        c = _conteggi_requisiti()
        base = reverse("fornitori:fornitori_list")
        passi: list[Passo] = []
        if c[ESITO_NON_IN_REGOLA]:
            passi.append(Passo(
                testo=f"{_plurale(c[ESITO_NON_IN_REGOLA], 'ditta in sede ha', 'ditte in sede hanno')} documenti "
                      "di sicurezza mancanti o scaduti.",
                aiuto=f"In «Documenti di sicurezza» scegli «{ETICHETTE_ESITO[ESITO_NON_IN_REGOLA]}» e premi "
                      "«Filtra»; apri ogni scheda con «Apri →» e carica i documenti.",
                livello="danger", pulsante="Filtra", azione="url",
                bersaglio=f"{base}?requisiti={ESITO_NON_IN_REGOLA}",
            ))
        if c[ESITO_IN_SCADENZA]:
            passi.append(Passo(
                testo=f"{_plurale(c[ESITO_IN_SCADENZA], 'ditta in sede ha', 'ditte in sede hanno')} documenti "
                      f"che scadono entro {GIORNI_PREAVVISO} giorni.",
                aiuto=f"In «Documenti di sicurezza» scegli «{ETICHETTE_ESITO[ESITO_IN_SCADENZA]}» e premi "
                      "«Filtra»: chiedi per tempo i documenti rinnovati.",
                livello="warn", pulsante="Filtra", azione="url",
                bersaglio=f"{base}?requisiti={ESITO_IN_SCADENZA}",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            *_spiegazioni_requisiti(),
            Spiegazione("Solo attivi", "Casella dei filtri: tolta, l'elenco mostra anche i fornitori disattivati."),
            Spiegazione("Esporta CSV", "Scarica le stesse righe dell'elenco filtrato, senza il limite di pagina.",
                        "25 righe per pagina a video"),
        ]


# ── Scheda fornitore ─────────────────────────────────────────────────────────

class PaginaScheda(Pagina):
    rotte = ("fornitori:fornitore_detail",)
    modulo = MODULO
    titolo = "Scheda fornitore"

    def _fornitore(self, kwargs):
        from anagrafica.models import Fornitore

        pk = kwargs.get("fornitore_id")
        return Fornitore.objects.filter(pk=pk).first() if pk else None

    def puo_vedere(self, request, kwargs):
        # La vista risponde 404 se il fornitore non esiste: niente da leggere.
        return self._fornitore(kwargs) is not None

    def stato(self, request, kwargs):
        from .requisiti import ESITO_NON_RICHIESTO, stato_fornitore

        f = self._fornitore(kwargs)
        if f is None:
            return []
        req = stato_fornitore(f)
        righe = [
            f"Fornitore {'attivo' if f.is_active else 'disattivato'}; "
            f"{'lavora' if f.accede_in_sede else 'non lavora'} nei nostri locali.",
            f"Ordini: {f.ordini.count()}. Documenti: {f.documenti.count()}. Valutazioni: {f.valutazioni.count()}. "
            f"Asset assegnati: {f.asset_assegnati.count()}. Tecnici attivi: {f.tecnici.filter(attivo=True).count()}.",
        ]
        if req.esito != ESITO_NON_RICHIESTO:
            righe.append(f"Requisiti per lavorare in sede: {req.etichetta}.")
            mancanti = [v.etichetta for v in req.voci if v.obbligatorio and v.stato == "mancante"]
            scaduti = [v.etichetta for v in req.voci if v.obbligatorio and v.stato == "scaduto"]
            in_scadenza = [v.etichetta for v in req.voci if v.stato == "in_scadenza"]
            if mancanti:
                righe.append(f"Documenti obbligatori mancanti: {', '.join(mancanti)}.")
            if scaduti:
                righe.append(f"Documenti obbligatori scaduti: {', '.join(scaduti)}.")
            if in_scadenza:
                righe.append(f"Documenti in scadenza: {', '.join(in_scadenza)}.")
        return righe

    def passi(self, request, kwargs):
        from .requisiti import GIORNI_PREAVVISO, stato_fornitore

        f = self._fornitore(kwargs)
        if f is None or not f.accede_in_sede:
            return []
        req = stato_fornitore(f)
        documenti = reverse("fornitori:fornitore_detail", args=[f.pk]) + "#tab-docs"
        passi: list[Passo] = []
        gravi = [v.etichetta for v in req.voci if v.obbligatorio and v.stato in ("mancante", "scaduto")]
        if gravi:
            passi.append(Passo(
                testo=f"Documenti di sicurezza mancanti o scaduti: {', '.join(gravi)}.",
                aiuto="Nella scheda «Documenti» premi «+ Carica documento», scegli il tipo giusto e scrivi la "
                      "scadenza: il riquadro «Requisiti per lavorare in sede» si aggiorna da solo.",
                livello="danger", pulsante="+ Carica documento", azione="url", bersaglio=documenti,
            ))
        in_scadenza = [v.etichetta for v in req.voci if v.stato == "in_scadenza"]
        if in_scadenza:
            passi.append(Passo(
                testo=f"In scadenza entro {GIORNI_PREAVVISO} giorni: {', '.join(in_scadenza)}.",
                aiuto="Chiedi alla ditta il documento rinnovato e caricalo con la nuova scadenza.",
                livello="warn", pulsante="+ Carica documento", azione="url", bersaglio=documenti,
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from . import collegamenti as col

        return [
            *_spiegazioni_requisiti(),
            Spiegazione("Riepilogo annuale", "Un anno di lavoro con la ditta: interventi, ordinarie, ticket delegati, "
                        "verifiche, ingressi, ordini, copie e medie delle valutazioni. Si guarda solo nel portale.",
                        f"ultimi {col.ANNI_RIEPILOGO} anni"),
            Spiegazione("Tecnici", "Registro dei tecnici della ditta. Gli ingressi dal GuestPortal li vede solo chi "
                        "ha il permesso di «Accessi esterni».", f"ingressi degli ultimi {col.GIORNI_INGRESSI} giorni"),
            Spiegazione("Disattiva", "Toglie il fornitore dall'elenco degli attivi senza cancellare nulla; "
                        "«Riattiva» lo rimette."),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` ────────────────────────────────

def _scenario_in_sede_senza_documenti(request) -> dict:
    """Una ditta che lavora in sede senza nessun documento: tutti gli obbligatori mancano."""
    from anagrafica.models import Fornitore

    f = Fornitore.objects.create(
        ragione_sociale="Prova guida dinamica SRL", email="guida.eval@example.com", accede_in_sede=True,
    )
    return {"fornitore_id": f.pk}


def _scenario_non_in_sede(request) -> dict:
    """Un fornitore che non lavora nei nostri locali: nessun documento da controllare, niente da fare."""
    from anagrafica.models import Fornitore

    f = Fornitore.objects.create(
        ragione_sociale="Prova guida dinamica fornitura SRL", email="guida.eval@example.com", accede_in_sede=False,
    )
    return {"fornitore_id": f.pk}


def _scenario_elenco_non_in_regola(request) -> dict:
    """Una ditta attiva in sede senza documenti: l'elenco propone il filtro «Documenti non in regola»."""
    from anagrafica.models import Fornitore

    Fornitore.objects.create(
        ragione_sociale="Prova guida dinamica SRL", email="guida.eval@example.com", accede_in_sede=True,
    )
    return {}


SCENARI = {
    "in_sede_senza_documenti": _scenario_in_sede_senza_documenti,
    "non_in_sede": _scenario_non_in_sede,
    "elenco_non_in_regola": _scenario_elenco_non_in_regola,
}

PAGINE = [PaginaCruscotto(), PaginaElenco(), PaginaScheda()]

# Le azioni dentro la scheda (documenti, ordini, valutazioni, tecnici) partono dall'elenco: si apre il fornitore
# con «Apri →» e poi la scheda giusta. «creo/nuovo» bastano solo insieme a «fornitore» o «ditta».
COMANDI = [
    Comando("fornitore fornitori ditta ditte aggiungere aggiungo anagrafica inserire inserisco registrare creare creo nuovo",
            "+ Nuovo fornitore", "Fornitori › Elenco", "fornitori:fornitore_create", chi=CHI_GESTISCE),
    Comando("documento documenti caricare carico allegare allego durc duvri visura idoneità polizza rct "
            "fornitore ditta scaduto scadenza", "+ Carica documento",
            "Fornitori › Elenco › scheda del fornitore › Documenti", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("ordine ordini acquisto fornitore ditta importo registrare registro", "+ Nuovo ordine",
            "Fornitori › Elenco › scheda del fornitore › Ordini", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("valutazione valutare valuto voto giudizio rating fornitore ditta", "+ Nuova valutazione",
            "Fornitori › Elenco › scheda del fornitore › Valutazioni", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("asset assegnare assegno attrezzatura macchina fornitore ditta", "+ Assegna asset",
            "Fornitori › Elenco › scheda del fornitore › Asset", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("tecnico tecnici ditta aggiungere aggiungo registrare attestati", "+ Nuovo tecnico",
            "Fornitori › Elenco › scheda del fornitore › Tecnici", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("fornitore fornitori ditta disattivare disattivo archiviare togliere riattivare", "Disattiva",
            "Fornitori › Elenco › scheda del fornitore", "fornitori:fornitori_list", chi=CHI_GESTISCE),
    Comando("ditte documenti sicurezza regola scaduti mancanti durc fornitori filtrare", "Filtra",
            "Fornitori › Elenco › Documenti di sicurezza", "fornitori:fornitori_list",
            query="?requisiti=non_in_regola"),
    Comando("fornitori elenco esportare esporto csv excel", "Esporta CSV", "Fornitori › Elenco",
            "fornitori:fornitori_list", minimo=2),
    Comando("guestportal fornitore ditta azienda esterno esterni accesso accessi crea", "+ Crea fornitore",
            "Fornitori › Accessi esterni", "fornitori:accessi_esterni", chi=CHI_GESTISCE),
]
