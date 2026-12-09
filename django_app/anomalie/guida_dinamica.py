"""Guida dinamica delle Anomalie: «Gestione anomalie» e «Nuova segnalazione».

Le pagine sono applicazioni React che leggono dalle API: qui solo due conteggi sul DB locale, con lo stesso
perimetro del numero della home (``_anomalie_scope_where``). Nessuna chiamata a SharePoint, nessun nome di
persona, nessuna descrizione di anomalia. I pulsanti non hanno un id nell'HTML del server: i passi aprono
la pagina con il filtro giusto (``?filter=``).
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "Anomalie"


def _configura(request) -> bool:
    from .views import _can_manage_anomalie_config

    return bool(_can_manage_anomalie_config(request))


def _registro(request) -> bool:
    from .registro_views import puo_vedere_registro

    return bool(puo_vedere_registro(request))


def _conteggi(request) -> dict | None:
    """Anomalie aperte che la persona vede e, fra queste, quelle con RDC o segnalazione al cliente."""
    from . import views

    colonne = views.legacy_table_columns("anomalie") or set()
    if not colonne:
        return None
    perimetro, params = views._anomalie_scope_where(request)

    def conta(*condizioni: str) -> int:
        dove = " AND ".join(["COALESCE(chiudere, 0) = 0", *condizioni, *perimetro])
        righe = views._fetch_all_dict(f"SELECT COUNT(*) AS n FROM anomalie WHERE {dove}", params or None)
        return int((righe or [{"n": 0}])[0]["n"])

    dati = {"aperte": conta(), "rdc_cliente": None}
    if {"aprire_rdc", "segnalare_cliente"} <= set(colonne):
        dati["rdc_cliente"] = conta("(COALESCE(aprire_rdc, 0) = 1 OR COALESCE(segnalare_cliente, 0) = 1)")
    return dati


class PaginaGestioneAnomalie(Pagina):
    rotte = ("gestione_anomalie_page",)
    modulo = MODULO
    titolo = "Gestione anomalie"

    def stato(self, request, kwargs):
        dati = _conteggi(request)
        if dati is None:
            return []
        righe = [f"Anomalie aperte negli ordini che vedi: {dati['aperte']}."]
        if dati["rdc_cliente"]:
            righe.append(f"Di queste, con RDC o segnalazione al cliente: {dati['rdc_cliente']}.")
        return righe

    def passi(self, request, kwargs):
        dati = _conteggi(request)
        if not dati or not dati["aperte"]:
            return []
        n = dati["aperte"]
        return [Passo(
            testo=f"{n} anomali{'a aperta' if n == 1 else 'e aperte'} negli ordini che vedi: parti da quelle che "
                  "toccano a te.",
            aiuto="Il filtro «In carico a me» lascia gli ordini di cui sei capocommessa o CAR; nella colonna "
                  "Anomalie «Da decidere» mostra quelle senza decisione.",
            livello="info", pulsante="In carico a me", azione="url",
            bersaglio=reverse("gestione_anomalie_page") + "?filter=in_carico",
        )]

    def spiegazioni(self, request, kwargs):
        from . import tempi_service
        from .escalation_config import STATO_DA_GESTIRE, get_escalation_config

        cfg = get_escalation_config()
        metriche = dict(tempi_service.METRICHE)
        orario = f"orario di lavoro {cfg['tempi_ora_inizio']}-{cfg['tempi_ora_fine']}"
        return [
            Spiegazione("Da decidere", "Anomalia aperta su cui il capocommessa non ha ancora deciso: nessuna "
                        f"nota, niente RDC né segnalazione al cliente, avanzamento vuoto o «{STATO_DA_GESTIRE}»."),
            Spiegazione("Chiusa", "Anomalia conclusa. Chi ne ha il permesso la riapre con «Riapri anomalia»."),
            Spiegazione("Con aperte", "Il filtro con cui si apre la colonna degli ordini: solo gli OP che hanno "
                        "ancora anomalie aperte. «Tutti» mostra anche quelli con sole anomalie chiuse."),
            Spiegazione("In carico a me", "Gli OP con anomalie aperte di cui sei capocommessa o CAR, oppure, se "
                        "sei referente RDC, quelli con anomalie aperte con RDC o da segnalare al cliente."),
            Spiegazione(tempi_service.AVANZAMENTO_RECUPERO, "Decisione del capocommessa: per chiudere "
                        "l'anomalia va prima registrata l'azione effettuata, nel riquadro «Azione effettuata»."),
            Spiegazione(metriche["risposta"], "Tempo fra la mail del controllo (o la creazione dell'anomalia) e "
                        "la prima decisione, in giorni lavorativi. Le statistiche lo confrontano con l'obiettivo.",
                        f"obiettivo {cfg['tempi_risposta_gg']} giorni lavorativi, {orario}"),
            Spiegazione(metriche["risoluzione"], "Tempo fra la creazione e la chiusura dell'anomalia, in "
                        "giorni lavorativi. Le statistiche lo confrontano con l'obiettivo.",
                        f"obiettivo {cfg['tempi_risoluzione_gg']} giorni lavorativi, {orario}"),
            Spiegazione("OP da controllare", "Resoconto via mail ai supervisori degli OP con anomalie aperte "
                        f"ferme in «{STATO_DA_GESTIRE}» da troppe ore.",
                        f"oltre {cfg['soglia_ore']} ore; resoconto {'acceso' if cfg['attivo'] else 'spento'}, "
                        f"alle {cfg['ora_invio']}:00, {cfg['cadenza_label'].lower()}"),
        ]


class PaginaNuovaSegnalazione(Pagina):
    rotte = ("apertura_segnalazione",)
    modulo = MODULO
    titolo = "Nuova segnalazione"

    def spiegazioni(self, request, kwargs):
        from .escalation_config import durata_label, tempi_controllo

        tempi = tempi_controllo()
        return [
            Spiegazione("Termina controllo", "Chiude il controllo sull'OP e fa partire la mail al capocommessa con "
                        "le anomalie segnalate. Prima mostra il riepilogo."),
            Spiegazione("Promemoria del controllo", "Se dopo l'ultimo salvataggio la mail del controllo non è "
                        "ancora partita, il controllore riceve un promemoria per inviarla.",
                        f"dopo {durata_label(tempi['promemoria'])}"),
            Spiegazione("Invio automatico del controllo", "Se il controllo resta fermo, la mail al capocommessa "
                        "parte da sola.", f"dopo {durata_label(tempi['invio_auto'])} dall'ultimo salvataggio"),
        ]


PAGINE = [PaginaGestioneAnomalie(), PaginaNuovaSegnalazione()]

COMANDI = [
    Comando("anomalia anomalie segnalare segnalo segnalazione aprire apro nuova difetto pezzo controllo",
            "Nuova segnalazione", "Anomalie › Gestione anomalie", "apertura_segnalazione"),
    Comando("anomalie anomalia carico toccano decidere decido capocommessa mie aperte", "In carico a me",
            "Anomalie › Gestione anomalie › Ordini di produzione", "gestione_anomalie_page",
            query="?filter=in_carico"),
    Comando("anomalia anomalie riaprire riapro chiusa chiuse", "Riapri anomalia",
            "Anomalie › Gestione anomalie › dettaglio dell'anomalia", "gestione_anomalie_page",
            query="?filter=tutti"),
    Comando("anomalie registro attivita storico cronologia fatto passaggi", "Registro attività",
            "Anomalie › Gestione anomalie", "gestione_anomalie_page", permesso=_registro,
            chi="un amministratore delle Anomalie (o chi è fra i supervisori in Configurazione)"),
    Comando("anomalie report stampare stampa pdf riepilogo ordine", "Report OP",
            "Anomalie › Gestione anomalie › menu ⋯ (con un OP selezionato)", "gestione_anomalie_page"),
    Comando("non conformita conformità elenco aprire vedere", "Non conformità", "Anomalie › Non conformità",
            "anomalie_nc_lista"),
    Comando("anomalie configurazione configurare liste notifiche soglie orari tempi", "Configurazione modulo",
            "Anomalie › Gestione anomalie › menu ⋯", "anomalie_configurazione_page", permesso=_configura),
]
