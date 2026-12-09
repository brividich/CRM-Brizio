"""Guida dinamica di Contatori IT: stato e prossime azioni di «Asset critici».

Lo stato viene dalle stesse funzioni del riquadro «Da fare adesso» della pagina (``sorveglianza.da_fare`` e
``sorveglianza.messa_a_punto``): la guida non può dire cose diverse dalla pagina. Solo conteggi e nomi di asset.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione


def _gestione(request) -> bool:
    from .permessi import puo_gestire

    return bool(puo_gestire(request))


class PaginaAssetCritici(Pagina):
    rotte = ("contatori:sorveglianza",)
    modulo = "Contatori IT"
    titolo = "Asset critici"

    def _dati(self, request):
        from . import sorveglianza as sv
        from .models import SorveglianzaAsset

        cfg = sv.impostazioni()
        sorvegliati = list(SorveglianzaAsset.objects.select_related("asset", "switch", "ups"))
        return sv, cfg, sorvegliati

    def stato(self, request, kwargs):
        sv, cfg, _sorvegliati = self._dati(request)
        r = sv.riepilogo()
        if not r["totale"]:
            return ["Nessun asset sotto sorveglianza."]
        righe = [
            f"Asset sorvegliati: {r['attivi']} attivi su {r['totale']}.",
            f"Raggiungibili: {r['ok']}. Non raggiungibili: {r['giu']}. In attenzione: {r['attenzione']}. "
            f"In manutenzione: {r['manutenzione']}.",
        ]
        if r["non_coperti"]:
            righe.append(f"Senza IP né porta dello switch (non controllati): {r['non_coperti']}.")
        guardia = sv.stato_guardia(cfg)
        righe.append("Sorveglianza ferma: nessun giro recente." if guardia["ferma"] else "Sorveglianza in funzione.")
        righe.append("Avvisi accesi." if cfg.avvisi_attivi else "Avvisi spenti.")
        return righe

    def passi(self, request, kwargs):
        sv, cfg, sorvegliati = self._dati(request)
        gestione = _gestione(request)
        switch_mancanti = sv.switch_da_aggiungere() if gestione else []
        url_guida = reverse("contatori:guida") + "#asset-critici"
        passi = []
        for voce in sv.da_fare(cfg, sorvegliati, gestione=gestione, switch_mancanti=switch_mancanti):
            passi.append(_passo(voce, url_guida))
        if gestione:
            for s in sorvegliati:
                s.sugg = sv.suggerimento(s)
            prossimo = next((p for p in sv.messa_a_punto(cfg, sorvegliati) if not p["fatto"]), None)
            if prossimo:
                passi.append(_passo({**prossimo, "livello": "info",
                                     "testo": f"Messa a punto: {prossimo['testo']}."}, url_guida))
        return passi

    def spiegazioni(self, request, kwargs):
        from . import sorveglianza as sv
        from .models import SorveglianzaAsset

        cfg = sv.impostazioni()
        S = SorveglianzaAsset.Stato
        minuti = cfg.soglia * sv.INTERVALLO_MINUTI
        return [
            Spiegazione(S.NUOVO.label, "L'asset è appena stato messo sotto sorveglianza e non ha ancora un esito: "
                        "lo stato arriva dopo i primi giri di controllo.", f"un giro ogni {sv.INTERVALLO_MINUTI} minuti"),
            Spiegazione(S.OK.label, "Tutti i controlli attivi sull'asset rispondono."),
            Spiegazione("Attenzione", "L'asset risponde solo in parte: di solito un servizio bloccato, un disco o "
                        "l'immagine ferma. Il pulsante «Perché?» apre la lista di cosa controllare."),
            Spiegazione(S.GIU.label, "Nessun controllo risponde. Parte l'avviso e la caduta finisce nello storico; "
                        "«Me ne occupo» ferma i promemoria fino al ripristino."),
            Spiegazione("Soglia", "Giri di fila con lo stesso esito prima che lo stato cambi e parta l'avviso: "
                        "evita gli allarmi per una risposta persa.", f"{cfg.soglia} giri, cioè {minuti} minuti"),
            Spiegazione("Escalation", "Se nessuno preme «Me ne occupo» entro questo tempo, viene avvisato il secondo "
                        "livello.", f"{cfg.escalation_minuti} minuti" if cfg.escalation_minuti else "mai (0)"),
            Spiegazione("Sorveglianza ferma", "Nessun giro di controllo da troppo tempo: gli asset non vengono "
                        "controllati finché il servizio delle attività pianificate non riparte.",
                        f"oltre {sv.GUARDIA_MINUTI} minuti senza un giro"),
            Spiegazione("In manutenzione", "L'asset resta in elenco ma le sue cadute non fanno partire avvisi fino "
                        "alla fine della manutenzione."),
        ]


def _passo(voce: dict, url_guida: str) -> Passo:
    azione, bersaglio, aiuto = voce.get("azione") or "", voce.get("bersaglio") or "", voce.get("aiuto") or ""
    pulsante = voce.get("pulsante") or ""
    if azione == "link":
        azione, bersaglio = "url", url_guida
    elif azione == "post":
        # I pulsanti che salvano restano nella pagina: la guida li indica, non li preme.
        aiuto = f"{aiuto} Premi «{pulsante}» nel riquadro «Da fare adesso».".strip()
        azione, bersaglio, pulsante = "ancora", "sv-fare", "Vai a «Da fare adesso»"
    if not azione:
        pulsante = ""            # chi non gestisce legge l'avviso ma non ha il pulsante
    return Passo(testo=voce["testo"], aiuto=aiuto, livello=voce.get("livello") or "info", pulsante=pulsante,
                 azione=azione, bersaglio=bersaglio, campo=voce.get("campo") or "")


def _scenario_asset_giu(request) -> dict:
    """Un asset critico non raggiungibile, nessuno se ne occupa, chi guarda gestisce."""
    from django.utils import timezone

    from assets.models import Asset

    from . import sorveglianza as sv
    from .models import SorveglianzaAsset

    cfg = sv.impostazioni()
    cfg.ultimo_giro = timezone.now()
    cfg.save()
    asset = Asset.objects.create(name="Telecamera di prova cancello", asset_tag="GD-PROVA-01")
    SorveglianzaAsset.objects.create(asset=asset, ip="192.0.2.10", stato=SorveglianzaAsset.Stato.GIU)
    request._contatori_gestione = True
    return {}


def _scenario_sola_lettura(request) -> dict:
    """Stesso asset giù, ma chi guarda non gestisce: nessun pulsante di gestione."""
    _scenario_asset_giu(request)
    request._contatori_gestione = False
    return {}


# Scenari sintetici per ``ai_eval --guida``: creano righe di prova dentro una transazione che viene annullata.
SCENARI = {"asset_giu": _scenario_asset_giu, "sola_lettura": _scenario_sola_lettura}

PAGINE = [PaginaAssetCritici()]

COMANDI = [
    Comando("asset critici sorveglianza telecamera telecamere caduta cadute raggiungibile controllare",
            "Cosa controllare", "Contatori IT › Asset critici", "contatori:sorveglianza", minimo=2),
    Comando("mettere sotto sorveglianza asset critico aggiungere telecamera", "Metti sotto sorveglianza",
            "Contatori IT › Asset critici › Da mettere sotto sorveglianza", "contatori:sorveglianza",
            query="#sv-proposte", permesso=_gestione, chi="chi ha il permesso «Contatori - Gestione»"),
    Comando("provare prova allarme avvisi sorveglianza", "Prova l'allarme", "Contatori IT › Asset critici",
            "contatori:sorveglianza", permesso=_gestione, chi="chi ha il permesso «Contatori - Gestione»"),
    Comando("lettura contatore contatori inserire registrare mano stampante mfc", "+ Nuova lettura",
            "Contatori IT › Letture", "contatori:importa_lettura", permesso=_gestione,
            chi="chi ha il permesso «Contatori - Gestione»"),
    Comando("fattura fatture importare noleggio copie", "Importa più fatture", "Contatori IT › Fatture",
            "contatori:fatture", permesso=_gestione, chi="chi ha il permesso «Contatori - Gestione»"),
    Comando("monitor snmp apparato dispositivo aggiungere switch ups firewall", "Monitor SNMP",
            "Contatori IT › Monitor SNMP", "contatori:snmp_centrale"),
]
