"""Guida dinamica di Asset e manutenzione: «Da fare», «Interventi» (ordini di lavoro) ed elenco asset.

I numeri sono contati con gli stessi pezzi delle pagine: la coda di «Da fare» (``_base_occurrence_queryset`` +
``_apply_caporeparto_scope`` + «Il mio lavoro»), ``_da_fare_adempimenti``, ``filtra_odl`` e ``q_odl_in_ritardo``
per gli interventi, ``filtra`` (ambito del ruolo) per gli asset. Solo conteggi e nomi di asset: mai persone,
mai titoli, note o descrizioni degli interventi.
"""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from core.guida_dinamica import LIVELLI, Comando, Pagina, Passo, Spiegazione

MODULO = "Asset e manutenzione"
CHI_ESEGUE = "chi ha il permesso «Assets - Esegui manutenzioni»"
CHI_PIANIFICA = "chi ha il permesso «Assets - Pianifica manutenzioni»"
CHI_AMMINISTRA = "chi amministra il modulo Asset"


def _puo_eseguire(request) -> bool:
    from .views_maintenance import can_execute_maintenance

    return bool(can_execute_maintenance(request))


def _puo_pianificare(request) -> bool:
    from .views_maintenance import can_plan_maintenance

    return bool(can_plan_maintenance(request))


def _puo_configurare_piani(request) -> bool:
    from .views_maintenance import can_manage_maintenance_plans

    return bool(can_manage_maintenance_plans(request))


def _nomi_asset(righe, limite: int = 3) -> str:
    """Nomi (o tag) degli asset di ``righe`` = coppie (nome, tag), senza doppioni."""
    nomi: list[str] = []
    for nome, tag in righe:
        etichetta = (nome or tag or "").strip()
        if etichetta and etichetta not in nomi:
            nomi.append(etichetta)
    return ", ".join(nomi[:limite])


def _per_urgenza(passi: list[Passo]) -> list[Passo]:
    return sorted(passi, key=lambda p: LIVELLI.index(p.livello))


def _odl(request) -> dict:
    """Interventi visibili a chi guarda: stessi conteggi delle linguette di «Interventi» e del filtro «in ritardo»."""
    from .maintenance import q_odl_in_ritardo
    from .models import WorkOrder
    from .services.visibilita import filtra_odl

    aperti = filtra_odl(request, WorkOrder.objects.all()).filter(status=WorkOrder.STATUS_OPEN)
    in_ritardo = aperti.filter(q_odl_in_ritardo())
    return {
        "aperti": aperti.count(),
        "miei": aperti.filter(assigned_to=request.user).count(),
        "liberi": aperti.filter(assigned_to__isnull=True).count(),
        "ritardo": in_ritardo.count(),
        "asset_ritardo": _nomi_asset(in_ritardo.order_by("opened_at").values_list("asset__name", "asset__asset_tag")[:10]),
        "url_ritardo": f"{reverse('assets:wo_list')}?status={WorkOrder.STATUS_OPEN}&ritardo=1",
    }


# ── Manutenzione › Da fare ──────────────────────────────────────────────────

class PaginaDaFare(Pagina):
    rotte = ("assets:maintenance_da_fare",)
    modulo = MODULO
    titolo = "Da fare"

    def _dati(self, request) -> dict:
        from .forms_maintenance import OccurrenceFilterForm
        from .models import MaintenanceOccurrence, WorkOrder
        from .views_maintenance import _apply_caporeparto_scope, _base_occurrence_queryset, _da_fare_adempimenti

        oggi = timezone.localdate()
        coda = _base_occurrence_queryset().filter(status=MaintenanceOccurrence.STATUS_OPEN)
        coda, reparti = _apply_caporeparto_scope(coda, request)
        pianifica, esegue = _puo_pianificare(request), _puo_eseguire(request)
        # «Il mio lavoro»: la vista di partenza di chi esegue senza pianificare.
        solo_mie = esegue and not pianifica
        if solo_mie:
            coda = coda.filter(
                Q(work_order__isnull=True) | Q(work_order__assigned_to__isnull=True)
                | Q(work_order__assigned_to=request.user)
            )
        numeri = coda.aggregate(
            totale=Count("id"),
            scadute=Count("id", filter=Q(due_date__lt=oggi)),
            oggi=Count("id", filter=Q(due_date=oggi)),
            settimana=Count("id", filter=Q(due_date__gt=oggi, due_date__lte=oggi + timedelta(days=7))),
            mie=Count("id", filter=Q(work_order__assigned_to=request.user)),
        )
        # Riquadro «I miei interventi»: in corso, bloccati o urgenti, miei o di nessuno.
        interventi = (
            WorkOrder.objects.filter(status=WorkOrder.STATUS_OPEN)
            .filter(Q(assigned_to=request.user) | Q(assigned_to__isnull=True))
            .filter(Q(is_waiting=True) | Q(started_at__isnull=False) | Q(priority=WorkOrder.PRIORITY_URGENT))
            .count()
        )
        adempimenti = _da_fare_adempimenti(request, OccurrenceFilterForm(None), today=oggi, scoped_reparti=reparti)
        return {
            **numeri, "reparti": reparti, "solo_mie": solo_mie, "pianifica": pianifica, "esegue": esegue,
            "interventi": interventi, "adempimenti": len(adempimenti),
            "adempimenti_scaduti": sum(1 for r in adempimenti if r.days < 0),
            "asset_scaduti": _nomi_asset(
                coda.filter(due_date__lt=oggi).order_by("due_date").values_list("asset__name", "asset__asset_tag")[:10]
            ),
        }

    def stato(self, request, kwargs):
        d = self._dati(request)
        di_chi = "le tue e quelle non ancora assegnate" if d["solo_mie"] else "tutte"
        righe = [
            f"Manutenzioni aperte: {d['totale']} ({di_chi}).",
            f"Scadute: {d['scadute']}. Da fare oggi: {d['oggi']}. Prossimi 7 giorni: {d['settimana']}. "
            f"Assegnate a me: {d['mie']}.",
        ]
        if d["reparti"]:
            righe.append("Elenco filtrato sui reparti che guidi: " + ", ".join(d["reparti"]) + ".")
        if d["asset_scaduti"]:
            righe.append(f"Asset con le manutenzioni scadute da più tempo: {d['asset_scaduti']}.")
        if d["interventi"]:
            righe.append(f"I miei interventi in corso, bloccati o urgenti: {d['interventi']}.")
        if d["adempimenti"]:
            righe.append(
                f"Scadenze amministrative e verifiche impianti scadute o entro {_giorni_adempimenti()} giorni: "
                f"{d['adempimenti']}, di cui scadute {d['adempimenti_scaduti']}."
            )
        return righe

    def passi(self, request, kwargs):
        d = self._dati(request)
        pagina = reverse("assets:maintenance_da_fare")
        if d["pianifica"]:
            come = ("Spunta le righe e premi «Crea ordine di lavoro» per assegnarle a qualcuno; quelle già eseguite "
                    "si chiudono con «Registra».")
        elif d["esegue"]:
            come = "Su ogni riga eseguita premi «Registra», oppure «✓ Fatta oggi» se non servono note né allegati."
        else:
            come = "Apri l'elenco per vedere su quali macchine e da quanto."
        passi = []
        if d["scadute"]:
            passi.append(Passo(f"Manutenzioni scadute: {d['scadute']}.", come, "danger", "Scadute", "url",
                               f"{pagina}?window=overdue"))
        if d["adempimenti"]:
            scaduti = d["adempimenti_scaduti"]
            passi.append(Passo(
                f"Scadenze amministrative e verifiche impianti: {d['adempimenti']}"
                + (f", di cui scadute {scaduti}." if scaduti else " in scadenza."),
                "Sono nel riquadro «Scadenze amministrative e verifiche impianti»: si registrano dalla loro pagina.",
                "danger" if scaduti else "warn", "Registra" if d["esegue"] else "Apri",
            ))
        if d["oggi"]:
            passi.append(Passo(f"Manutenzioni da fare oggi: {d['oggi']}.", come, "warn", "Da fare oggi", "url",
                               f"{pagina}?window=0"))
        if d["interventi"]:
            passi.append(Passo(
                f"Interventi in corso, bloccati o urgenti, tuoi o non assegnati: {d['interventi']}.",
                "Sono nel riquadro «I miei interventi» in cima alla pagina: «Apri» porta alla scheda dell'intervento.",
                "warn", "Apri",
            ))
        if d["settimana"]:
            passi.append(Passo(f"Manutenzioni nei prossimi 7 giorni: {d['settimana']}.", come, "info",
                               "Prossimi 7 giorni", "url", f"{pagina}?window=7"))
        return _per_urgenza(passi)

    def spiegazioni(self, request, kwargs):
        from .models import MaintenanceOccurrence as Occ
        from .services.maintenance_domain import VIEW_STATE_LABELS

        return [
            Spiegazione("Scadute", "Manutenzioni aperte con la data già passata, anche se sono già dentro un "
                        "ordine di lavoro aperto: il ritardo resta visibile finché non vengono registrate."),
            Spiegazione("Da fare entro 7 giorni", "Manutenzioni non ancora in un ordine di lavoro che scadono entro "
                        "la settimana.", "7 giorni"),
            Spiegazione("Programmate", "Manutenzioni già dentro un ordine di lavoro aperto (pianificate o in corso) "
                        "e non ancora scadute."),
            Spiegazione(VIEW_STATE_LABELS[Occ.VIEW_TO_PLAN], "La manutenzione è dovuta ma non è ancora in nessun "
                        "ordine di lavoro: chi pianifica la assegna con «Crea ordine di lavoro»."),
            Spiegazione(VIEW_STATE_LABELS[Occ.VIEW_REPORT_MISSING], "Il lavoro è stato eseguito ma manca il rapporto "
                        "richiesto dal piano o dal fornitore: si chiude con «Allega rapporto»."),
            Spiegazione("Esterne", "Manutenzioni affidate a un fornitore."),
            Spiegazione("Il mio lavoro", "Le manutenzioni assegnate a te più quelle non ancora assegnate a nessuno: "
                        "è la vista di partenza di chi esegue; «Tutto» mostra l'officina intera."),
            Spiegazione("Scadenze amministrative e verifiche impianti", "Revisioni, certificati e verifiche sugli "
                        "impianti scaduti o vicini: non sono manutenzioni, si registrano dalla loro pagina con "
                        "«Registra».", f"scadute o entro {_giorni_adempimenti()} giorni"),
        ]


def _giorni_adempimenti() -> int:
    from .views_maintenance import DA_FARE_ADEMPIMENTI_GIORNI

    return DA_FARE_ADEMPIMENTI_GIORNI


# ── Manutenzione › Interventi (ordini di lavoro) ────────────────────────────

class PaginaInterventi(Pagina):
    rotte = ("assets:wo_list",)
    modulo = MODULO
    titolo = "Interventi"

    def stato(self, request, kwargs):
        d = _odl(request)
        righe = [
            f"Interventi aperti: {d['aperti']}. Assegnati a me: {d['miei']}. Non assegnati: {d['liberi']}.",
            f"Aperti in ritardo: {d['ritardo']}.",
        ]
        if d["asset_ritardo"]:
            righe.append(f"Asset con gli interventi in ritardo da più tempo: {d['asset_ritardo']}.")
        return righe

    def passi(self, request, kwargs):
        d = _odl(request)
        pagina = reverse("assets:wo_list")
        passi = []
        if d["ritardo"]:
            passi.append(Passo(
                f"Interventi aperti in ritardo: {d['ritardo']}.",
                "Si apre l'elenco con i soli interventi in ritardo: «Apri» porta alla scheda, «Chiudi» lo conclude.",
                "danger", "Apri", "url", d["url_ritardo"],
            ))
        if d["miei"]:
            passi.append(Passo(
                f"Interventi aperti assegnati a te: {d['miei']}.",
                "Aprili dalla linguetta «Assegnati a me»: fatto il lavoro, «Chiudi» sulla riga.",
                "warn", "Assegnati a me", "url", f"{pagina}?view=mine",
            ))
        if d["liberi"]:
            passi.append(Passo(
                f"Interventi aperti che nessuno ha ancora preso: {d['liberi']}.",
                "La coda è di tutti: apri un intervento, fallo e chiudilo. Chiudendolo diventa tuo.",
                "info", "Non assegnati", "url", f"{pagina}?view=unassigned",
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from .maintenance import get_workorder_overdue_days
        from .models import WorkOrder

        priorita = dict(WorkOrder.PRIORITY_CHOICES)
        return [
            Spiegazione("In ritardo", "Intervento aperto con la scadenza già superata, oppure aperto da più giorni "
                        "della soglia impostata.", f"aperto da più di {get_workorder_overdue_days()} giorni"),
            Spiegazione("Non assegnati", "Interventi aperti senza un manutentore: chi lo chiude lo prende in carico."),
            Spiegazione("Assegnati a me", "Interventi aperti di cui sei il manutentore assegnato."),
            Spiegazione(priorita[WorkOrder.PRIORITY_URGENT], "Priorità dichiarata da chi ha aperto l'intervento, non "
                        "calcolata dall'anzianità: gli urgenti stanno in cima alla coda."),
            Spiegazione("Intervento in attesa", "Intervento aperto ma fermo, con il motivo indicato (per esempio un "
                        "ricambio o il fornitore): non conta come lavoro in corso finché non riparte."),
        ]


# ── Elenco asset ────────────────────────────────────────────────────────────

class PaginaElenco(Pagina):
    rotte = ("assets:asset_list",)
    modulo = MODULO
    titolo = "Elenco asset"

    def _dati(self, request) -> dict:
        from core.acl import user_can_modulo_action

        from .models import Asset
        from .services.responsabile_asset import TIPI_REPARTO
        from .services.visibilita import filtra
        from .views_rete import _acl_consente

        asset = filtra(request, Asset.objects.all())
        in_riparazione = asset.filter(status=Asset.STATUS_IN_REPAIR)
        vivi = asset.exclude(status=Asset.STATUS_RETIRED)
        dati = {
            "totale": asset.count(),
            "in_uso": asset.filter(status=Asset.STATUS_IN_USE).count(),
            "in_riparazione": in_riparazione.count(),
            "nomi_riparazione": _nomi_asset(in_riparazione.order_by("name").values_list("name", "asset_tag")[:10]),
            "url_riparazione": f"{reverse('assets:asset_list')}?status={Asset.STATUS_IN_REPAIR}",
            "senza_reparto": vivi.filter(asset_type__in=sorted(TIPI_REPARTO), reparto="").count(),
            "reparti_da_collegare": 0,
            "senza_acronimo": 0,
        }
        # Le due chip di cura dell'anagrafica compaiono solo a chi può sistemarle, come nella pagina.
        if user_can_modulo_action(request, "assets", "admin_assets"):
            from .services.reparti_collegati import testi_da_collegare

            dati["reparti_da_collegare"] = testi_da_collegare()
        if _acl_consente(request, reverse("assets:acronimi_proponi")):
            dati["senza_acronimo"] = vivi.filter(acronimo="").count()
        return dati

    def stato(self, request, kwargs):
        d, odl = self._dati(request), _odl(request)
        righe = [
            f"Asset che puoi vedere: {d['totale']}. In uso: {d['in_uso']}. In riparazione: {d['in_riparazione']}.",
            f"Interventi aperti: {odl['aperti']}, di cui in ritardo {odl['ritardo']}.",
        ]
        if d["nomi_riparazione"]:
            righe.append(f"In riparazione: {d['nomi_riparazione']}.")
        if d["senza_reparto"]:
            righe.append(f"Asset non IT senza reparto di installazione: {d['senza_reparto']}.")
        if d["senza_acronimo"]:
            righe.append(f"Asset senza acronimo: {d['senza_acronimo']}.")
        return righe

    def passi(self, request, kwargs):
        d, odl = self._dati(request), _odl(request)
        elenco = reverse("assets:asset_list")
        passi = []
        if odl["ritardo"]:
            passi.append(Passo(
                f"Interventi aperti in ritardo: {odl['ritardo']}.",
                "Il numero del riquadro «Manutenzioni in scadenza» apre gli interventi in ritardo.",
                "danger", "Manutenzioni in scadenza", "url", odl["url_ritardo"],
            ))
        if d["in_riparazione"]:
            passi.append(Passo(
                f"Asset in riparazione: {d['in_riparazione']}.",
                "Sono gli asset che abbassano la «Salute asset»: aprili per vedere l'intervento in corso.",
                "warn", f"Critici ({d['in_riparazione']})", "url", d["url_riparazione"],
            ))
        if d["senza_reparto"]:
            passi.append(Passo(
                f"Asset non IT senza reparto di installazione: {d['senza_reparto']}.",
                "Non rispondono a nessun caporeparto: aprili e indica il reparto.",
                "info", f"Senza reparto ({d['senza_reparto']})", "url", f"{elenco}?senza_reparto=1",
            ))
        if d["reparti_da_collegare"]:
            passi.append(Passo(
                f"Reparti scritti sugli asset che non arrivano a nessun caporeparto: {d['reparti_da_collegare']}.",
                "Si collegano in Impostazioni › Reparti e capi.",
                "info", f"Reparti da collegare ({d['reparti_da_collegare']})", "url",
                f"{reverse('assets:gestione_admin')}?tab=reparti",
            ))
        if d["senza_acronimo"]:
            passi.append(Passo(
                f"Asset senza acronimo: {d['senza_acronimo']}.",
                "«Proponi acronimi» li compila in blocco dalle sigle già scritte in nome e tag.",
                "info", f"Senza acronimo ({d['senza_acronimo']})", "url", reverse("assets:acronimi_proponi"),
            ))
        return passi

    def spiegazioni(self, request, kwargs):
        from .maintenance import get_workorder_overdue_days
        from .models import Asset
        from .views.asset_crud import ASSET_HEALTH_GOOD_MIN, ASSET_HEALTH_WATCH_MIN

        stati = dict(Asset.STATUS_CHOICES)
        return [
            Spiegazione(stati[Asset.STATUS_IN_USE], "L'asset è al lavoro, assegnato o installato."),
            Spiegazione(stati[Asset.STATUS_IN_STOCK], "L'asset è disponibile ma non in uso."),
            Spiegazione(stati[Asset.STATUS_IN_REPAIR], "L'asset è fermo per un guasto o un intervento: conta fra i "
                        "«Critici» e abbassa la «Salute asset»."),
            Spiegazione(stati[Asset.STATUS_RETIRED], "L'asset non è più in servizio: resta in archivio con il suo "
                        "storico e le sue manutenzioni aperte non compaiono più fra le cose da fare."),
            Spiegazione("Salute asset", "Percentuale degli asset che non sono in riparazione.",
                        f"Buona da {ASSET_HEALTH_GOOD_MIN}%, Da monitorare da {ASSET_HEALTH_WATCH_MIN}% a "
                        f"{ASSET_HEALTH_GOOD_MIN - 1}%, Critica sotto {ASSET_HEALTH_WATCH_MIN}%"),
            Spiegazione("Manutenzioni in scadenza", "Interventi aperti in ritardo: scadenza superata oppure aperti da "
                        "più giorni della soglia.", f"aperti da più di {get_workorder_overdue_days()} giorni"),
            Spiegazione("Senza reparto", "Asset non IT senza reparto di installazione: non rispondono a nessun "
                        "caporeparto e li vede solo chi ha l'ambito «Tutti»."),
        ]


# ── Scenari sintetici per ``ai_eval --guida`` (dentro una transazione che viene annullata) ──

def _asset_di_prova():
    from .models import Asset

    return Asset.objects.create(name="Tornio di prova", asset_tag="GD-PROVA-02")


def _scenario_manutenzione_scaduta(request) -> dict:
    """Un asset con una manutenzione aperta scaduta ieri."""
    from .models import MaintenanceInterventionTemplate, MaintenanceOccurrence

    piano = MaintenanceInterventionTemplate.objects.create(
        code="guida-prova-olio", label="Cambio olio di prova",
        maintenance_type=MaintenanceInterventionTemplate.TYPE_ROUTINE,
    )
    MaintenanceOccurrence.objects.create(
        plan=piano, asset=_asset_di_prova(), due_date=timezone.localdate() - timedelta(days=1), warning_days=30,
    )
    return {}


def _scenario_intervento_in_ritardo(request) -> dict:
    """Un intervento aperto con la scadenza superata da un giorno."""
    from .models import WorkOrder

    WorkOrder.objects.create(asset=_asset_di_prova(), title="Intervento di prova",
                             due_at=timezone.now() - timedelta(days=1))
    return {}


SCENARI = {
    "manutenzione_scaduta": _scenario_manutenzione_scaduta,
    "intervento_in_ritardo": _scenario_intervento_in_ritardo,
}

PAGINE = [PaginaDaFare(), PaginaInterventi(), PaginaElenco()]

COMANDI = [
    Comando("asset nuovo creare aggiungere inserire macchina macchinario censire inventario", "+ Nuovo asset",
            "Asset e manutenzione › Elenco asset", "assets:asset_list"),
    Comando("guasto guasti segnalare segnalo segnalazione rotta rotto fermo macchina", "Segnala guasto",
            "Asset e manutenzione › Segnala guasto", "assets:asset_quick_report"),
    Comando("intervento interventi ordine ordini lavoro odl aprire nuovo creare", "+ Nuovo intervento",
            "Asset e manutenzione › Interventi", "assets:wo_list"),
    Comando("manutenzione manutenzioni registrare registro eseguita fatta chiudere", "Registra",
            "Asset e manutenzione › Da fare", "assets:maintenance_da_fare", permesso=_puo_eseguire, chi=CHI_ESEGUE),
    Comando("manutenzioni assegnare assegno pianificare distribuire ordine lavoro manutentore", "Crea ordine di lavoro",
            "Asset e manutenzione › Da fare", "assets:maintenance_da_fare", permesso=_puo_pianificare,
            chi=CHI_PIANIFICA),
    Comando("piano piani manutenzione periodica periodicita creare nuovo programmare", "+ Nuovo piano",
            "Asset e manutenzione › Piani", "assets:maintenance_plan_list", permesso=_puo_configurare_piani,
            chi=CHI_AMMINISTRA),
    Comando("verifica verifiche periodiche impianti impianto luci emergenza estintori registrare", "Registra",
            "Asset e manutenzione › Verifiche periodiche", "assets:periodic_check_list"),
    Comando("esportare esporta export excel pdf elenco inventario asset scaricare", "↓ Esporta",
            "Asset e manutenzione › Elenco asset", "assets:asset_list"),
]
