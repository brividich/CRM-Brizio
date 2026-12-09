"""Guida dinamica delle SMO: «SMO da gestire», «Elenco SMO» e la scheda della SMO.

Conteggi, numeri di SMO e codici P/N con le stesse regole delle viste (``services.coda``, ``services.permessi``,
``services.azioni_possibili``, il filtro «Solo scadute» di ``views._filtra``): mai descrizioni, motivazioni o
nomi di persone. Redigere, eseguire e verificare li decide il ruolo dell'anagrafica scelto per ogni casella del
MOD.003 nelle Impostazioni SMO, non un permesso.
"""
from __future__ import annotations

from django.urls import reverse

from core.guida_dinamica import Comando, Pagina, Passo, Spiegazione

MODULO = "SMO"
MAX_NUMERI = 5          # numeri di SMO scritti per esteso
CHI_REDIGE = "chi gestisce le Impostazioni SMO (redige chi ricopre un ruolo della casella Redattore)"
CHI_ESEGUE = "chi gestisce le Impostazioni SMO (esegue chi ricopre un ruolo della casella Esecutore)"
CHI_CQU = "chi gestisce le Impostazioni SMO (verifica chi ricopre un ruolo della casella CQU)"
_ORDINE_LIVELLI = {"danger": 0, "warn": 1, "info": 2, "ok": 3}


def _permessi(request):
    from . import services

    return services.permessi(request)


def _redige(request) -> bool:
    return bool(_permessi(request).redige)


def _esegue(request) -> bool:
    return bool(_permessi(request).esegue)


def _verifica(request) -> bool:
    return bool(_permessi(request).verifica)


def _impostazioni(request) -> bool:
    return bool(_permessi(request).impostazioni)


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def _numeri(righe) -> str:
    return ", ".join(s.numero for s in righe[:MAX_NUMERI]) + ("…" if len(righe) > MAX_NUMERI else "")


def _impostazioni_attuali():
    """La riga delle Impostazioni SMO senza crearla (le viste la creano: qui si legge soltanto)."""
    from .models import SmoImpostazioni

    return SmoImpostazioni.objects.filter(pk=1).first() or SmoImpostazioni()


def _ruoli(imp, campo: str) -> str:
    if not imp.pk:
        return "nessun ruolo impostato"
    nomi = [r.sigla or r.nome for r in getattr(imp, campo).filter(is_active=True).order_by("sigla", "nome")]
    return ", ".join(nomi) or "nessun ruolo impostato"


def _spiegazioni_comuni() -> list[Spiegazione]:
    from .models import SchedaModifica as SMO

    S = SMO.Stato
    imp = _impostazioni_attuali()
    return [
        Spiegazione(S.BOZZA.label, "La SMO è scritta ma non ancora emessa: la completa e la firma con il timbro "
                    "chi redige («Completa ed emetti», poi «✓ Firma ed emetti»)."),
        Spiegazione(S.DA_ESEGUIRE.label, "Emessa dal redattore: aspetta l'esecutore, che registra cosa ha fatto e "
                    "firma «✓ Firma: eseguita». Senza esecutore la prende il primo libero con «Prendo io»."),
        Spiegazione(S.DA_VERIFICARE.label, "Eseguita: aspetta la verifica del controllo qualità (CQU), che la chiude "
                    "se conforme o la respinge."),
        Spiegazione(S.CHIUSA.label, "Il CQU l'ha verificata conforme e ha firmato: la modifica è chiusa."),
        Spiegazione(S.ANNULLATA.label, "Ritirata con un motivo scritto: non serve più."),
        Spiegazione(SMO.Priorita.URGENTE.label, "Priorità alta: in «Da gestire» sta in cima a ogni sezione e la "
                    "scadenza proposta all'emissione è più corta.",
                    _plurale(imp.giorni_scadenza_urgente, "giorno", "giorni") + " per eseguire"),
        Spiegazione("Scadenza", "Data entro cui eseguire la SMO, proposta all'emissione in giorni di calendario "
                    "secondo la priorità (Impostazioni SMO).",
                    f"{_plurale(imp.giorni_scadenza, 'giorno', 'giorni')} se normale, "
                    f"{_plurale(imp.giorni_scadenza_urgente, 'giorno', 'giorni')} se urgente"),
        Spiegazione("Scaduta", "SMO da eseguire o da verificare con la scadenza già passata."),
        Spiegazione("Respinta dal CQU", "Il controllo qualità l'ha trovata non conforme: torna «Da eseguire» con le "
                    "note del CQU e l'esecutore viene avvisato."),
        Spiegazione("Chi verifica", "La verifica CQU la firma una persona diversa da chi ha eseguito la SMO: in «Da "
                    "verificare» non compaiono le SMO eseguite da te."),
        Spiegazione("Caselle del MOD.003", "Chi redige, esegue e verifica lo decide il ruolo dell'anagrafica scelto "
                    "per ogni casella nelle Impostazioni SMO.",
                    f"Redattore: {_ruoli(imp, 'ruoli_redattore')}; Esecutore: {_ruoli(imp, 'ruoli_esecutore')}; "
                    f"CQU: {_ruoli(imp, 'ruoli_verificatore')}"),
    ]


# ── SMO da gestire ──────────────────────────────────────────────────────────

class PaginaDaGestire(Pagina):
    rotte = ("smo:da_gestire",)
    modulo = MODULO
    titolo = "SMO da gestire"

    # Pulsante della card per ogni sezione, come in ``smo/_voce.html``.
    PULSANTI = {"esegui": "Esegui", "prendi": "Prendo io", "verifica": "Verifica", "emetti": "Completa ed emetti"}

    def _dati(self, request) -> dict:
        from django.utils import timezone

        from . import services
        from .models import SchedaModifica as SMO

        memo = getattr(request, "_smo_guida_coda", None)
        if memo is not None:
            return memo
        sezioni = services.coda(request)
        oggi = timezone.localdate()
        # Stessi riquadri della vista ``da_gestire``.
        tutte = [s for sez in sezioni if sez["chiave"] != "emesse" for s in sez["righe"]]
        dati = {
            "sezioni": sezioni,
            "oggi": oggi,
            "totale": len({s.pk for s in tutte}),
            "urgenti": len({s.pk for s in tutte if s.urgente}),
            "scadute": len({s.pk for s in tutte if s.scadenza and s.scadenza < oggi and s.stato != SMO.Stato.BOZZA}),
            "respinte": len({s.pk for s in tutte if s.n_respinte and s.stato == SMO.Stato.DA_ESEGUIRE}),
        }
        try:
            request._smo_guida_coda = dati
        except Exception:
            pass
        return dati

    def stato(self, request, kwargs):
        d = self._dati(request)
        if not d["sezioni"]:
            return ["Non hai SMO da gestire: redige, esegue o verifica chi ricopre i ruoli scelti nelle Impostazioni "
                    "SMO per le caselle Redattore, Esecutore e CQU."]
        righe = [f"SMO che aspettano te: {d['totale']} (urgenti {d['urgenti']}, scadute {d['scadute']}, respinte "
                 f"dal CQU da rifare {d['respinte']})."]
        for sez in d["sezioni"]:
            righe.append(f"{sez['titolo']}: {len(sez['righe'])}.")
        return righe

    def passi(self, request, kwargs):
        from .models import SchedaModifica as SMO

        d = self._dati(request)
        oggi = d["oggi"]
        passi: list[Passo] = []
        for sez in d["sezioni"]:
            righe = sez["righe"]
            if sez["chiave"] == "emesse" or not righe:
                continue
            scadute = [s for s in righe if s.scadenza and s.scadenza < oggi and s.stato != SMO.Stato.BOZZA]
            urgenti = [s for s in righe if s.urgente]
            respinte = [s for s in righe if s.n_respinte and s.stato == SMO.Stato.DA_ESEGUIRE]
            livello = "danger" if scadute else ("warn" if urgenti or sez["chiave"] in ("mie", "verifica") else "info")
            n = len(righe)
            chiave = sez["chiave"]
            if chiave == "mie":
                testo = f"Hai {_plurale(n, 'SMO assegnata', 'SMO assegnate')} da eseguire ({_numeri(righe)})."
                aiuto = "«Esegui» apre la scheda: scrivi cosa è stato fatto e firma «✓ Firma: eseguita»."
                if not sez["azione"]:
                    aiuto = ("Il tuo ruolo non è più tra quelli della casella Esecutore: apri la scheda e chiedi a "
                             "chi redige di assegnarla a un'altra persona.")
            elif chiave == "libere":
                testo = f"{_plurale(n, 'SMO da eseguire aspetta', 'SMO da eseguire aspettano')} qualcuno che la prenda."
                aiuto = "«Prendo io» la assegna a te; poi la esegui dalla scheda."
            elif chiave == "verifica":
                testo = f"{_plurale(n, 'SMO aspetta', 'SMO aspettano')} la verifica del controllo qualità ({_numeri(righe)})."
                aiuto = "«Verifica» apre la scheda: scegli Conforme o Non conforme e firma «Firma CQU e chiudi»."
            elif chiave == "bozze":
                testo = f"Hai {_plurale(n, 'bozza', 'bozze')} da completare ed emettere ({_numeri(righe)})."
                aiuto = "«Completa ed emetti» apre la bozza; dopo il salvataggio la firmi con il tuo timbro."
                if livello == "warn" and not urgenti:
                    livello = "info"
            else:
                continue
            if scadute:
                aiuto = f"Scadute: {len(scadute)}. " + aiuto
            if respinte:
                aiuto = f"Respinte dal CQU da rifare: {len(respinte)}. " + aiuto
            passi.append(Passo(
                testo=testo, aiuto=aiuto, livello=livello,
                pulsante=self.PULSANTI.get(sez["azione"], "Apri"), azione="ancora", bersaglio=chiave,
            ))
        passi.sort(key=lambda p: _ORDINE_LIVELLI.get(p.livello, 9))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            *_spiegazioni_comuni(),
            Spiegazione("Ordine delle sezioni", "In ogni sezione prima le urgenti, poi per scadenza (le senza "
                        "scadenza in fondo), poi le più vecchie."),
            Spiegazione("Emesse da te, in corso", "Le SMO che hai emesso e che sono ancora da eseguire o da "
                        "verificare: le segui, ma non tocca a te."),
        ]


# ── Elenco SMO ──────────────────────────────────────────────────────────────

class PaginaElenco(Pagina):
    rotte = ("smo:elenco",)
    modulo = MODULO
    titolo = "Elenco SMO"

    def _dati(self, request) -> dict:
        from django.utils import timezone

        from .models import SchedaModifica as SMO

        S = SMO.Stato
        # L'elenco mostra tutte le SMO a chi apre la pagina (cancello ACL «SMO - Consultare»).
        qs = SMO.objects.all()
        return {
            "bozze": qs.filter(stato=S.BOZZA).count(),
            "da_eseguire": qs.filter(stato=S.DA_ESEGUIRE).count(),
            "da_verificare": qs.filter(stato=S.DA_VERIFICARE).count(),
            "chiuse": qs.filter(stato=S.CHIUSA).count(),
            # Stesso filtro di «Solo scadute» in ``views._filtra``.
            "scadute": qs.filter(stato__in=(S.DA_ESEGUIRE, S.DA_VERIFICARE),
                                 scadenza__lt=timezone.localdate()).count(),
            "urgenti": qs.filter(stato__in=SMO.STATI_APERTI, priorita=SMO.Priorita.URGENTE).count(),
        }

    def stato(self, request, kwargs):
        from .models import SchedaModifica as SMO

        S = SMO.Stato
        d = self._dati(request)
        aperte = d["bozze"] + d["da_eseguire"] + d["da_verificare"]
        return [
            f"SMO aperte: {aperte} ({S.BOZZA.label}: {d['bozze']}, {S.DA_ESEGUIRE.label}: {d['da_eseguire']}, "
            f"{S.DA_VERIFICARE.label}: {d['da_verificare']}).",
            f"Scadute: {d['scadute']}. Urgenti aperte: {d['urgenti']}. Chiuse: {d['chiuse']}.",
            "Di serie l'elenco mostra le aperte; chi cerca un testo lo cerca anche nelle chiuse.",
        ]

    def passi(self, request, kwargs):
        d = self._dati(request)
        if not d["scadute"]:
            return []
        return [Passo(
            testo=f"{_plurale(d['scadute'], 'SMO ha', 'SMO hanno')} la scadenza già passata.",
            aiuto="Il filtro «Solo scadute» mostra le SMO da eseguire o da verificare oltre la scadenza.",
            livello="danger", pulsante="Solo scadute", azione="url",
            bersaglio=f"{reverse('smo:elenco')}?stato=aperte&scadute=1",
        )]

    def spiegazioni(self, request, kwargs):
        from core.paginazione import PER_PAGINA

        return [
            *_spiegazioni_comuni(),
            Spiegazione("Aperte", "Bozze, da eseguire e da verificare: il filtro di serie dell'elenco. L'elenco è a "
                        "pagine; «Excel» e «PDF» esportano le righe filtrate.", f"{PER_PAGINA} righe per pagina"),
        ]


# ── Scheda della SMO ────────────────────────────────────────────────────────

class PaginaScheda(Pagina):
    rotte = ("smo:dettaglio",)
    modulo = MODULO
    titolo = "Scheda SMO (MOD.003)"

    def _smo(self, kwargs):
        from .models import SchedaModifica as SMO

        pk = kwargs.get("pk")
        return SMO.objects.filter(pk=pk).first() if pk else None

    def puo_vedere(self, request, kwargs):
        # La vista apre ogni scheda a chi passa il cancello ACL della pagina; qui basta che la SMO esista.
        return self._smo(kwargs) is not None

    def stato(self, request, kwargs):
        from django.utils import timezone

        smo = self._smo(kwargs)
        if smo is None:
            return []
        righe = [f"{smo.numero}: {smo.get_stato_display()}, priorità {smo.get_priorita_display().lower()}, "
                 f"P/N {smo.pn}."]
        if smo.tipologie:
            righe.append(f"Tipologia: {', '.join(smo.tipologie).lower()}. Origine: {smo.get_origine_display().lower()}.")
        if smo.scadenza:
            scaduta = " (scaduta)" if smo.scaduta else ""
            righe.append(f"Scadenza: {smo.scadenza:%d/%m/%Y}{scaduta}. Oggi: {timezone.localdate():%d/%m/%Y}.")
        if smo.stato == smo.Stato.DA_ESEGUIRE:
            if smo.esecutore_id == request.user.pk:
                righe.append("Esecutore: sei tu.")
            else:
                righe.append("Esecutore: " + ("assegnato." if smo.esecutore_id else "nessuno, la prende chi è libero."))
        if smo.n_respinte:
            righe.append(f"Respinta dal CQU: {_plurale(smo.n_respinte, 'volta', 'volte')}.")
        righe.append(f"Allegati: {smo.allegati.count()}.")
        return righe

    def passi(self, request, kwargs):
        from . import services

        smo = self._smo(kwargs)
        if smo is None:
            return []
        azioni = services.azioni_possibili(smo, request.user, services.permessi(request))
        livello = "danger" if smo.scaduta else "warn"
        senza_timbro = ""
        if azioni["emetti"] or azioni["esegui"]:
            from . import firme

            if not firme.opzioni(request.user):
                senza_timbro = (" Nel Registro timbri non hai timbri o firme validi: finché mancano il pulsante resta "
                                "disattivato.")
        passi: list[Passo] = []
        if azioni["verifica"]:
            passi.append(Passo(
                testo=f"Tocca a te: verifica del controllo qualità di {smo.numero}.",
                aiuto="Scegli «Conforme: chiudi» o «Non conforme: respingi» (le note servono per respingere) e firma.",
                livello=livello, pulsante="Firma CQU e chiudi", azione="ancora", bersaglio="azione",
            ))
        elif azioni["verifica_bloccata_stessa_persona"]:
            passi.append(Passo(
                testo="L'hai eseguita tu: la verifica la firma un'altra persona del controllo qualità.",
                livello="info",
            ))
        if azioni["esegui"]:
            passi.append(Passo(
                testo=f"Tocca a te: esecuzione di {smo.numero}.",
                aiuto="Scrivi cosa è stato fatto" + (" e la nuova revisione del programma" if smo.mod_programma else "")
                      + ", poi firma: la SMO passa al CQU." + senza_timbro,
                livello=livello, pulsante="✓ Firma: eseguita", azione="ancora", bersaglio="azione", campo="smo-esito",
            ))
        if azioni["emetti"]:
            passi.append(Passo(
                testo=f"Tocca a te: emetti la bozza {smo.numero}.",
                aiuto="Con la firma del redattore la SMO passa a «Da eseguire» e chi esegue riceve l'avviso."
                      + senza_timbro,
                livello="warn", pulsante="✓ Firma ed emetti", azione="ancora", bersaglio="azione",
            ))
        elif azioni["modifica"] and smo.stato == smo.Stato.BOZZA:
            passi.append(Passo(
                testo=f"La bozza {smo.numero} è tua: completala.",
                aiuto="L'emissione la firma chi ricopre un ruolo della casella Redattore (Impostazioni SMO).",
                livello="info", pulsante="Modifica", azione="url", bersaglio=reverse("smo:modifica", args=[smo.pk]),
            ))
        if azioni["prendi"]:
            passi.append(Passo(
                testo="Puoi prendere tu questa SMO.",
                aiuto="«Prendo io» la assegna a te" + (" al posto dell'esecutore attuale." if smo.esecutore_id else "."),
                livello="info", pulsante="Prendo io", azione="ancora", bersaglio="azione",
            ))
        if azioni["assegna"]:
            passi.append(Passo(
                testo="Puoi assegnare l'esecutore.",
                aiuto="Scegli la persona e premi «Assegna»; «Nessuno» la lascia a chi è libero.",
                livello="info", pulsante="Assegna", azione="ancora", bersaglio="azione", campo="smo-esec",
            ))
        passi.sort(key=lambda p: _ORDINE_LIVELLI.get(p.livello, 9))
        return passi

    def spiegazioni(self, request, kwargs):
        return [
            *_spiegazioni_comuni(),
            Spiegazione("PDF MOD.003", "La scheda stampata nel modulo MOD.003, con le firme messe nel portale."),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` ──────────────────────────────
# Righe di prova dentro una transazione annullata: anno 2099 per non toccare la numerazione vera.

def _crea(request, progressivo: int, **campi):
    from .models import SchedaModifica as SMO

    dati = {
        "numero": f"SMO-2099-{progressivo:04d}", "anno": 2099, "progressivo": progressivo,
        "pn": "PROVA-GUIDA-01", "motivazione": "Prova guida dinamica", "descrizione": "Prova guida dinamica",
        "redattore": request.user, "redattore_nome": "Utente di prova",
    }
    dati.update(campi)
    return SMO.objects.create(**dati)


def _scenario_bozza_in_coda(request) -> dict:
    """Una bozza di chi guarda: in «Da gestire» compare «Le tue bozze» con «Completa ed emetti»."""
    _crea(request, 9001)
    return {}


def _scenario_niente_da_gestire(request) -> dict:
    """Nessuna SMO di chi guarda e nessun ruolo: niente da fare."""
    return {}


def _scenario_bozza_scheda(request) -> dict:
    """La scheda di una bozza propria, senza ruolo Redattore: si può solo completarla («Modifica»)."""
    return {"pk": _crea(request, 9002).pk}


def _scenario_chiusa_scheda(request) -> dict:
    """La scheda di una SMO chiusa: non c'è niente da fare."""
    from .models import SchedaModifica as SMO

    return {"pk": _crea(request, 9003, stato=SMO.Stato.CHIUSA).pk}


SCENARI = {
    "bozza_in_coda": _scenario_bozza_in_coda,
    "niente_da_gestire": _scenario_niente_da_gestire,
    "bozza_scheda": _scenario_bozza_scheda,
    "chiusa_scheda": _scenario_chiusa_scheda,
}

PAGINE = [PaginaDaGestire(), PaginaElenco(), PaginaScheda()]

COMANDI = [
    Comando("smo scheda modifica lavorazione mod003 redigere scrivere programma attrezzatura ciclo",
            "+ Nuova SMO", "SMO › Da gestire", "smo:nuova", permesso=_redige, chi=CHI_REDIGE),
    Comando("smo bozza bozze emettere emetto emetti emissione completare firma redattore",
            "Completa ed emetti", "SMO › Da gestire › Le tue bozze", "smo:da_gestire", query="#bozze"),
    Comando("smo eseguire eseguo esegui esecuzione eseguita assegnata assegnate",
            "Esegui", "SMO › Da gestire › Da eseguire — assegnate a te", "smo:da_gestire", query="#mie",
            permesso=_esegue, chi=CHI_ESEGUE),
    Comando("smo prendere prendo carico libera libere senza esecutore",
            "Prendo io", "SMO › Da gestire › Da eseguire — senza esecutore", "smo:da_gestire", query="#libere",
            permesso=_esegue, chi=CHI_ESEGUE),
    Comando("smo verificare verifico verifica cqu qualita conforme respingere respingo",
            "Verifica", "SMO › Da gestire › Da verificare (CQU)", "smo:da_gestire", query="#verifica",
            permesso=_verifica, chi=CHI_CQU),
    Comando("smo annullare annullo annulla ritirare ritiro", "Annulla SMO", "SMO › Elenco SMO › scheda della SMO",
            "smo:elenco"),
    Comando("smo esportare esporto excel pdf elenco scaricare scarico stampare", "Excel", "SMO › Elenco SMO",
            "smo:elenco"),
    Comando("smo scadute scaduta scadenza ritardo", "Solo scadute", "SMO › Elenco SMO", "smo:elenco",
            query="?stato=aperte&scadute=1"),
    Comando("smo report statistiche indicatori tempi medi andamento", "Report", "SMO › Report", "smo:report"),
    Comando("smo cartacea cartacee cartaceo archivio carta scansioni vecchie trascrivere", "Archivio cartaceo",
            "SMO › Archivio cartaceo", "smo:archivio"),
    Comando("smo impostazioni ruoli firmano caselle giorni avvisi email configurare", "Impostazioni",
            "SMO › Impostazioni", "smo:impostazioni", permesso=_impostazioni),
]
