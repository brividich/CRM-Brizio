"""Guida dinamica della Checklist operativa: le mie voci, la configurazione e la scheda della chiusura.

Lo stato viene dalle stesse funzioni delle pagine (``views._evento_corrente``, ``_mie_voci``, ``_altre_voci``,
``services.eventi_con_progresso``, ``persone_da_invitare``, ``prossimo_promemoria``). Solo conteggi e nomi delle
chiusure: mai persone, mai il testo delle voci, delle note o delle proposte.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Checklist operativa"
CHI_CONFIGURA = "chi ha il permesso «Checklist Operativa - Configurazione»"


def _puo_impostazioni(request) -> bool:
    """Stesso controllo di ``views.impostazioni_required`` (Configurazione, eventi, proposte, storico)."""
    from core.permessi.impostazioni import impostazioni_o

    from .views import _can_configure

    return bool(impostazioni_o(request, "checklist_operativa", _can_configure))


def _quando(evento, giorni) -> str:
    if evento.is_chiusa:
        return "archiviata"
    if giorni > 1:
        return f"comincia fra {giorni} giorni"
    if giorni == 1:
        return "comincia domani"
    if giorni == 0:
        return "comincia oggi"
    return "in corso"


def _voci(n: int) -> str:
    return f"{n} voce" if n == 1 else f"{n} voci"


def _testo_promemoria(giorni: list[int]) -> str:
    pezzi = ["il giorno stesso" if g == 0 else "1 giorno prima" if g == 1 else f"{g} giorni prima" for g in giorni]
    return ", ".join(pezzi) or "nessuno"


def _spiegazioni_comuni(evento=None) -> list[Spiegazione]:
    from .models import ChiusuraEvento, ChiusuraVoce
    from .services import AGGIORNA_DIRETTA

    esiti = dict(ChiusuraVoce.ESITO_CHOICES)
    stati = dict(ChiusuraEvento.STATO_CHOICES)
    if evento is not None:
        promemoria = _testo_promemoria(evento.giorni_promemoria) if evento.promemoria_attivi else "spenti"
    else:
        # Senza una chiusura sotto mano vale la regola con cui nasce una chiusura nuova.
        di_serie = ChiusuraEvento(promemoria_giorni=ChiusuraEvento._meta.get_field("promemoria_giorni").default)
        promemoria = f"di serie {_testo_promemoria(di_serie.giorni_promemoria)}"
    return [
        Spiegazione("Da confermare", "La voce è ancora aperta: la chiude il responsabile o un suo vice con «Confermo». "
                    "È il solo segnale che conta per l'avanzamento, i promemoria e l'archiviazione."),
        Spiegazione("Come vice", "La voce è di un collega, ma sei indicato come vice: puoi confermarla tu se il "
                    "titolare è assente. Resta scritto chi ha confermato davvero."),
        Spiegazione(esiti[ChiusuraVoce.ESITO_AL_POSTO], "Un collega che non è né responsabile né vice ha fatto la voce "
                    "al posto del titolare con «L'ho fatta io»: deve scrivere cosa ha fatto e il titolare riceve una "
                    "notifica."),
        Spiegazione(esiti[ChiusuraVoce.ESITO_NON_SERVE], "La voce si chiude senza risultare fatta, con il motivo "
                    "obbligatorio: si usa «Non serve» quando per questa chiusura l'attività non va eseguita."),
        Spiegazione(stati[ChiusuraEvento.STATO_CHIUSA], "Alla conferma dell'ultima voce la chiusura si archivia da "
                    "sola e parte la mail di riepilogo con il PDF; le voci restano consultabili ma non si confermano "
                    "più. Chi gestisce può riaprirla con «Riapri»."),
        Spiegazione("Promemoria automatici", "Mail e notifica a chi ha ancora voci da confermare, nei giorni prima "
                    "dell'inizio scelti in «Mail e avvisi» (0 = il giorno stesso), una volta al giorno al mattino.",
                    promemoria),
        Spiegazione("In diretta", "Avanzamento della chiusura in sola lettura, con chi è indietro in cima: si "
                    "aggiorna da solo.", f"ogni {AGGIORNA_DIRETTA} secondi"),
        Spiegazione("Riapertura", "Cosa riaccendere al rientro, chi e entro che ora. Chi conferma lo spegnimento se ne "
                    "occupa o delega un collega, che deve accettare. In rosso le voci scoperte."),
        Spiegazione("Rimanda", "La voce resta da confermare con un nuovo giorno e i suoi avvisi: si usa al posto di "
                    "«Non serve» quando l'attività va comunque fatta."),
        Spiegazione("Da fare il / ALLARME", "Una voce con giorno e ora riceve il promemoria la mattina; se dopo "
                    "l'orario non è confermata parte il sollecito e poi l'ALLARME (mail con la fascia rossa, notifica "
                    "rossa, striscia rossa in cima a ogni pagina, Teams se impostato). Dall'orario passato la riga è rossa.",
                    _testo_soglie()),
    ]


def _testo_soglie() -> str:
    from .models import ChecklistImpostazioni

    cfg = ChecklistImpostazioni.carica()
    if not cfg.scadenze_attive:
        return "spenti nelle impostazioni"
    return (f"promemoria alle {cfg.ora_promemoria:%H:%M}, sollecito {cfg.sollecito_dopo_min} min dopo l'orario, "
            f"ALLARME {cfg.allarme_dopo_min} min dopo, ripetuto ogni {cfg.allarme_ripeti_min} min fino a {cfg.allarme_max} volte")


class PaginaMieVoci(Pagina):
    rotte = ("checklist_operativa:gestione",)
    modulo = MODULO
    titolo = "Le mie voci"

    def _dati(self, request):
        from .views import _altre_voci, _current_dipendente, _evento_corrente, _giorni_mancanti, _mie_voci

        evento = _evento_corrente(None)
        dipendente = _current_dipendente(request)
        mie = _mie_voci(evento, dipendente)
        altre = _altre_voci(evento, mie)
        return evento, dipendente, mie, altre, _giorni_mancanti(evento)

    def stato(self, request, kwargs):
        evento, dipendente, mie, altre, giorni = self._dati(request)
        if evento is None:
            return ["Nessuna chiusura aziendale aperta al momento."]
        righe = [f"Chiusura «{evento.nome}»: {_quando(evento, giorni)}."]
        if dipendente is None:
            righe.append("Il tuo account non è collegato a una scheda dipendente: non hai voci da confermare.")
        elif not mie:
            righe.append("Non hai voci assegnate per questa chiusura.")
        else:
            da_fare = sum(1 for v in mie if not v.confermato)
            vice = sum(1 for v in mie if v.come_vice)
            riga = f"Le tue voci: {len(mie)}. Da confermare: {da_fare}. Confermate: {len(mie) - da_fare}."
            righe.append(riga + (f" Come vice: {vice}." if vice else ""))
        if altre:
            aperte = sum(1 for v in altre if not v.confermato)
            righe.append(f"Le altre voci della chiusura: {len(altre)}, ancora da confermare {aperte}.")
        return righe

    def passi(self, request, kwargs):
        from .models import ChiusuraProposta

        evento, _dipendente, mie, altre, giorni = self._dati(request)
        if evento is None or evento.is_chiusa:
            return []
        passi = []
        in_allarme = [v for v in mie if getattr(v, "stato_scadenza", "") in ("ritardo", "sollecito", "allarme")]
        if in_allarme:
            passi.append(Passo(
                f"{_voci(len(in_allarme))} oltre l'orario di «Da fare il» e ancora da confermare: è partito o sta per "
                "partire l'ALLARME.",
                "Controlla subito sul posto. Se è fatta premi «Confermo»; se per questa chiusura non va fatta premi "
                "«Non serve» e scrivi il motivo: l'allarme si ferma.",
                "danger", "Confermo", "ancora", "co-main",
            ))
        da_fare = sum(1 for v in mie if not v.confermato)
        if da_fare and not in_allarme:
            # Stesse soglie dei colori delle righe: in ritardo a chiusura cominciata, vicina entro 7 giorni.
            livello = "danger" if giorni < 0 else "warn" if giorni <= 7 else "info"
            passi.append(Passo(
                f"Hai {_voci(da_fare)} da confermare per «{evento.nome}» ({_quando(evento, giorni)}).",
                "Su ogni voce fatta premi «Confermo» (la nota è facoltativa). Se per questa chiusura non va "
                "eseguita premi «Non serve» e scrivi il motivo.",
                livello, "Confermo", "ancora", "co-main",
            ))
        if _puo_impostazioni(request):
            scheda = reverse("checklist_operativa:evento_detail", args=[evento.pk])
            tutte = list(mie) + list(altre)
            orfane = sum(1 for v in tutte if not v.responsabile_id)   # come l'avviso della scheda
            if orfane:
                passi.append(Passo(
                    f"{_voci(orfane)} senza responsabile: nessuno le riceve né le può confermare.",
                    "Apri la scheda della chiusura e assegna il responsabile con «Modifica» sulla voce.",
                    "danger", "Avanzamento di tutti", "url", scheda,
                ))
            aperte = sum(1 for v in altre if not v.confermato and v.responsabile_id)
            if aperte:
                passi.append(Passo(
                    f"{_voci(aperte)} dei colleghi ancora da confermare.",
                    "Dalla scheda della chiusura vedi chi è indietro e mandi il sollecito con «Sollecita».",
                    "info", "Avanzamento di tutti", "url", scheda,
                ))
            proposte = ChiusuraProposta.objects.filter(stato=ChiusuraProposta.STATO_IN_ATTESA).count()
            if proposte:
                passi.append(Passo(
                    f"Proposte di nuove voci da valutare: {proposte}.",
                    "Nella coda delle proposte premi «Valuta» per approvarle o rifiutarle.",
                    "info", "Valuta", "url", reverse("checklist_operativa:proposte"),
                ))
        return passi

    def spiegazioni(self, request, kwargs):
        from .views import _evento_corrente

        return _spiegazioni_comuni(_evento_corrente(None))


class PaginaConfigurazione(Pagina):
    rotte = ("checklist_operativa:configurazione",)
    modulo = MODULO
    titolo = "Configurazione"

    def puo_vedere(self, request, kwargs):
        return _puo_impostazioni(request)

    def _dati(self):
        from .models import ChecklistTaskTemplate, ChiusuraEvento, ChiusuraProposta
        from .services import eventi_con_progresso

        mansioni = ChecklistTaskTemplate.objects.filter(attivo=True)
        aperti = list(eventi_con_progresso(ChiusuraEvento.objects.filter(stato=ChiusuraEvento.STATO_APERTA))[:5])
        return {
            "mansioni": mansioni.count(),
            "orfane": mansioni.filter(responsabile__isnull=True).count(),
            "aperti": aperti,
            "proposte": ChiusuraProposta.objects.filter(stato=ChiusuraProposta.STATO_IN_ATTESA).count(),
        }

    def stato(self, request, kwargs):
        d = self._dati()
        riga = f"Mansioni template attive: {d['mansioni']}."
        righe = [riga + (f" Senza responsabile: {d['orfane']}." if d["orfane"] else "")]
        if not d["aperti"]:
            righe.append("Nessun evento di chiusura aperto.")
        for evento in d["aperti"][:3]:
            righe.append(
                f"Chiusura aperta «{evento.nome}» dal {evento.data_inizio:%d/%m/%Y}: "
                f"{evento.voci_confermate} voci confermate su {evento.voci_totali}."
            )
        righe.append(f"Proposte in attesa: {d['proposte']}.")
        return righe

    def passi(self, request, kwargs):
        d = self._dati()
        passi = []
        if d["proposte"]:
            passi.append(Passo(
                f"Proposte di nuove voci da valutare: {d['proposte']}.",
                "Nella coda premi «Valuta» su ogni proposta per approvarla o rifiutarla.",
                "warn", "Vai alla coda di revisione →", "url", reverse("checklist_operativa:proposte"),
            ))
        if d["orfane"]:
            passi.append(Passo(
                f"{d['orfane']} mansioni template attive senza responsabile.",
                "Nella tabella «Mansioni template» premi «Modifica» sulla riga e scegli il responsabile: "
                "altrimenti alla prossima chiusura la voce nasce senza nessuno che la confermi.",
                "warn", "Modifica", "ancora", "co-root",
            ))
        for evento in d["aperti"][:3]:
            mancanti = evento.voci_totali - evento.voci_confermate
            if mancanti:
                passi.append(Passo(
                    f"«{evento.nome}»: {_voci(mancanti)} ancora da confermare.",
                    "Dalla scheda dell'evento vedi chi è indietro e mandi i solleciti.",
                    "info", "Dettaglio", "url", reverse("checklist_operativa:evento_detail", args=[evento.pk]),
                ))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            Spiegazione("Mansioni template", "I compiti tipo, con responsabile e vice: a ogni nuovo evento di "
                        "chiusura diventano le voci della checklist. Una mansione disattiva non viene copiata."),
            Spiegazione("Evento di chiusura", "Una chiusura aziendale con le sue date: alla creazione genera le "
                        "voci dalle mansioni attive e, se lo chiedi, manda a ognuno il link alle sue voci."),
            *_spiegazioni_comuni(),
        ]


class PaginaEvento(Pagina):
    rotte = ("checklist_operativa:evento_detail",)
    modulo = MODULO
    titolo = "Scheda della chiusura"

    def puo_vedere(self, request, kwargs):
        return _puo_impostazioni(request)

    def _dati(self, kwargs):
        from .models import ChiusuraEvento, ChiusuraInvio
        from .services import persone_da_invitare, prossimo_promemoria
        from .views import _giorni_mancanti

        evento = ChiusuraEvento.objects.filter(pk=kwargs.get("pk")).first()
        if evento is None:
            return None
        voci = list(evento.voci.values_list("confermato", "responsabile_id"))
        aperte = [resp for confermato, resp in voci if not confermato]
        from .scadenze import annota

        rosse = [v for v in annota(list(evento.voci.filter(confermato=False, da_fare_il__isnull=False)))
                 if v.stato_scadenza in ("ritardo", "sollecito", "allarme")]
        return {
            "rosse": len(rosse),
            "allarmi": sum(1 for v in rosse if v.stato_scadenza == "allarme"),
            "evento": evento,
            "giorni": _giorni_mancanti(evento),
            "totale": len(voci),
            "da_fare": len(aperte),
            "persone": len({resp for resp in aperte if resp}),
            "orfane": sum(1 for _confermato, resp in voci if not resp),
            "da_invitare": 0 if evento.is_chiusa else len(persone_da_invitare(evento)),
            "invitati": evento.invii.filter(tipo=ChiusuraInvio.TIPO_INVITO).exists(),
            "prossimo": prossimo_promemoria(evento),
        }

    def stato(self, request, kwargs):
        d = self._dati(kwargs)
        if d is None:
            return []
        evento = d["evento"]
        righe = [
            f"Chiusura «{evento.nome}»: {_quando(evento, d['giorni'])}.",
            f"Da confermare: {d['da_fare']}. Confermate: {d['totale'] - d['da_fare']}. "
            f"Persone indietro: {d['persone']}.",
        ]
        if d["orfane"]:
            righe.append(f"Voci senza responsabile: {d['orfane']}.")
        if not evento.is_chiusa:
            righe.append("Link alla checklist: " + ("già mandato." if d["invitati"] else "mai mandato."))
            if not evento.promemoria_attivi:
                righe.append("Promemoria automatici: spenti.")
            elif d["prossimo"]:
                righe.append(f"Promemoria automatici: prossimo il {d['prossimo']:%d/%m/%Y}.")
            else:
                righe.append("Promemoria automatici: nessun altro in programma.")
        return righe

    def passi(self, request, kwargs):
        d = self._dati(kwargs)
        if d is None or d["evento"].is_chiusa:
            return []
        passi = []
        if d["rosse"]:
            passi.append(Passo(
                f"{_voci(d['rosse'])} oltre l'orario di «Da fare il» senza conferma"
                + (f", {d['allarmi']} già in ALLARME." if d["allarmi"] else "."),
                "Sono le righe rosse: chiama il responsabile, poi «Conferma per conto» se è fatta o «Non serve» se non "
                "va fatta. L'allarme si ferma alla conferma.",
                "danger", "Mostra le voci in ritardo", "url",
                reverse("checklist_operativa:evento_detail", args=[d["evento"].pk]) + "?stato=ritardo",
            ))
        if d["orfane"]:
            passi.append(Passo(
                f"{_voci(d['orfane'])} senza responsabile: nessuno le riceve né le può confermare.",
                "Cerca il gruppo «Senza responsabile» e premi «Modifica» sulla voce per assegnarla.",
                "danger", "Modifica",
            ))
        if d["da_fare"] and d["da_invitare"] and not d["invitati"]:
            passi.append(Passo(
                "Il link alla checklist non è mai stato mandato.",
                "Ognuno riceve una mail con le sole sue voci e il link per confermarle, anche dal telefono.",
                "warn", f"✉ Manda il link a tutti ({d['da_invitare']})",
            ))
        if d["da_fare"] and d["persone"]:
            livello = "danger" if d["giorni"] < 0 else "warn" if d["giorni"] <= 7 else "info"
            passi.append(Passo(
                f"{_voci(d['da_fare'])} ancora da confermare, {d['persone']} persone indietro.",
                "Manda notifica ed email a tutti in una volta, oppure «Sollecita» sulla singola persona. Se una "
                "voce è già stata fatta puoi chiuderla tu con «Conferma per conto».",
                livello, "Sollecita tutti i mancanti",
            ))
        if d["da_fare"] and not d["evento"].promemoria_attivi:
            passi.append(Passo(
                "I promemoria automatici sono spenti: restano solo i solleciti a mano.",
                "Nel riquadro «Mail e avvisi» premi «Modifica» e accendi i promemoria.",
                "info", "Modifica", "dialogo", "co-mail",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        d = self._dati(kwargs) if kwargs.get("pk") else None
        return [
            Spiegazione("Persone indietro", "Quanti responsabili hanno almeno una voce ancora da confermare."),
            Spiegazione("Conferma per conto", "Chi gestisce la chiusura conferma al posto del responsabile: resta "
                        "traccia di chi l'ha fatto."),
            *_spiegazioni_comuni(d["evento"] if d else None),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` (dentro una transazione che viene annullata) ──

def _evento_di_prova():
    from django.utils import timezone

    from .models import ChiusuraEvento

    # Comincia oggi: è la prossima chiusura aperta, quindi quella mostrata in «Le mie voci».
    return ChiusuraEvento.objects.create(nome="Chiusura di prova", data_inizio=timezone.localdate(),
                                         promemoria_attivi=False)


def _dipendente_di_prova(request):
    """La scheda dipendente di chi guarda; se manca la crea, con il suo utente legacy finto."""
    from core.legacy_models import AnagraficaDipendente, UtenteLegacy

    from .services import dipendente_di

    dipendente = dipendente_di(request)
    if dipendente is not None:
        return dipendente
    legacy = getattr(request, "legacy_user", None)
    if legacy is None:
        legacy = UtenteLegacy.objects.create(nome="Prova Guida", email="guida.eval@example.com", password="!")
        request.legacy_user = legacy
    return AnagraficaDipendente.objects.create(nome="Prova", cognome="Guida", utente_id=legacy.id)


def _scenario_voce_da_confermare(request) -> dict:
    """Una chiusura che comincia oggi con una voce di chi guarda ancora da confermare."""
    from .models import ChiusuraVoce

    evento = _evento_di_prova()
    ChiusuraVoce.objects.create(evento=evento, descrizione="Voce di prova", responsabile=_dipendente_di_prova(request))
    return {}


def _scenario_voce_senza_responsabile(request) -> dict:
    """La scheda di una chiusura con una voce che nessuno può confermare."""
    from .models import ChiusuraVoce

    evento = _evento_di_prova()
    ChiusuraVoce.objects.create(evento=evento, descrizione="Voce di prova")
    return {"pk": evento.pk}


SCENARI = {
    "voce_da_confermare": _scenario_voce_da_confermare,
    "voce_senza_responsabile": _scenario_voce_senza_responsabile,
}

PAGINE = [PaginaMieVoci(), PaginaConfigurazione(), PaginaEvento()]

COMANDI = [
    Comando("confermare conferma confermo spuntare voce voci compito compiti checklist chiusura", "Confermo",
            "Checklist operativa › Le mie voci", "checklist_operativa:gestione"),
    Comando("proporre proponi proposta suggerire manca mancante voce nuova checklist", "+ Proponi una voce",
            "Checklist operativa › Le mie voci", "checklist_operativa:gestione"),
    Comando("diretta avanzamento andamento seguire punto chiusura", "● In diretta",
            "Checklist operativa › In diretta", "checklist_operativa:diretta"),
    Comando("aprire apro creare creo nuova nuovo evento chiusura aziendale ferie", "+ Nuovo evento",
            "Checklist operativa › Configurazione › Eventi di chiusura", "checklist_operativa:configurazione",
            permesso=_puo_impostazioni, chi=CHI_CONFIGURA),
    Comando("mansione mansioni template compito tipo aggiungere catalogo responsabile vice", "+ Nuova mansione",
            "Checklist operativa › Configurazione › Mansioni template", "checklist_operativa:configurazione",
            permesso=_puo_impostazioni, chi=CHI_CONFIGURA),
    Comando("sollecitare sollecito sollecita solleciti mancanti indietro ritardatari", "Sollecita tutti i mancanti",
            "Checklist operativa › Configurazione › Dettaglio dell'evento", "checklist_operativa:configurazione",
            permesso=_puo_impostazioni, chi=CHI_CONFIGURA),
    Comando("valutare valuto approvare rifiutare proposte coda revisione", "Valuta",
            "Checklist operativa › Proposte in attesa", "checklist_operativa:proposte",
            permesso=_puo_impostazioni, chi=CHI_CONFIGURA),
    Comando("storico chiusure passate archiviate vecchie riepilogo pdf", "Dettaglio",
            "Checklist operativa › Storico chiusure aziendali", "checklist_operativa:riepilogo",
            permesso=_puo_impostazioni, chi=CHI_CONFIGURA),
]
