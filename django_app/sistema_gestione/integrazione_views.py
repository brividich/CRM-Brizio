"""Avvio guidato, collegamento degli altri moduli ai processi, indicatori automatici."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.audit import log_action

from .acl_bootstrap import PERM_AUDIT_EDIT, PERM_AUDIT_VIEW, PERM_RIESAME_VIEW, PERM_SOA_EDIT, PERM_SOA_VIEW, PERM_VIEW
from .models import AssegnazioneProcesso, IndicatoreSGI, MisuraIndicatore, Processo, RegolaProcesso
from .services import avvio as avvio_service
from .services import indicatori as ind
from .services import processi_collegati as coll
from .services.soa import TransizioneNonAmmessa
from .views import MODULE, _has_perm, _nega

_PERMESSO_MODULO = {"checklist": PERM_AUDIT_EDIT, "soa": PERM_SOA_EDIT}


# --- Avvio guidato --------------------------------------------------------------------

@login_required
def avvio(request):
    if not _has_perm(request, PERM_VIEW):
        return _nega(request)
    passi = avvio_service.passi(audit=_has_perm(request, PERM_AUDIT_VIEW), soa=_has_perm(request, PERM_SOA_VIEW),
                                riesame=_has_perm(request, PERM_RIESAME_VIEW))
    return render(request, "sistema_gestione/pages/avvio.html", {
        "page_title": "Avvio guidato", "passi": passi, "fatti": sum(1 for p in passi if p["fatto"])})


@login_required
def avvio_modulo(request, tipo: str):
    """Anteprima del modulo in vigore (GET) e caricamento dopo conferma (POST)."""
    if tipo not in _PERMESSO_MODULO:
        raise Http404
    if not _has_perm(request, _PERMESSO_MODULO[tipo]):
        return _nega(request)
    try:
        if request.method == "POST":
            oggetto, avvisi = avvio_service.importa(tipo, request.POST.get("impronta", ""), request.user)
            log_action(request, f"avvio_import_{tipo}", MODULE, {"revisione": getattr(oggetto, "revisione", None)
                       if tipo == "checklist" else oggetto.numero}, oggetto=oggetto)
            for a in avvisi:
                messages.warning(request, a)
            if tipo == "checklist":
                messages.success(request, f"Checklist EN 9100 Rev.{oggetto.revisione} caricata e in uso.")
                return redirect("sistema_gestione:checklist_modello", pk=oggetto.pk)
            messages.success(request, f"SoA Rev.{oggetto.numero} caricata in bozza: verificala e proponila alla Direzione.")
            return redirect("sistema_gestione:soa_revisione", numero=oggetto.numero)
        lettura = avvio_service.leggi(tipo)
    except (avvio_service.AvvioNonPossibile, TransizioneNonAmmessa) as exc:
        messages.error(request, str(exc))
        return redirect("sistema_gestione:avvio")
    return render(request, "sistema_gestione/pages/avvio_modulo.html", {
        "page_title": f"Carica {lettura.documento.codice}", "lettura": lettura})


# --- Eventi degli altri moduli → processi -----------------------------------------------

def _oscura(request, eventi) -> None:
    """Il testo di un suggerimento resta a chi può vedere la segnalazione nel suo modulo."""
    propri = [e for e in eventi if e.fonte == "suggerimento"]
    if not propri:
        return
    from suggestion_corner.permissions import visible_segnalazioni

    visibili = set(visible_segnalazioni(request.user).values_list("pk", flat=True))
    for e in propri:
        if e.pk not in visibili:
            e.dettaglio, e.url = "", ""


def _scelta_processo(valore: str, validi: set[int]) -> tuple[bool, int | None]:
    """(scelto, processo): «-» = non pertinente, vuoto o sconosciuto = nessuna scelta."""
    if valore == coll.NON_PERTINENTE:
        return True, None
    return (True, int(valore)) if valore.isdigit() and int(valore) in validi else (False, None)


def _puo_ofi(request) -> bool:
    from core.acl_v2 import request_has_permission_code
    from gestione_specifiche.acl_bootstrap import PERM_OFI_ADD

    return request_has_permission_code(request, PERM_OFI_ADD)


@login_required
def collegamenti(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _nega(request)
    puo_modificare = _has_perm(request, PERM_AUDIT_EDIT)
    puo_ofi = _puo_ofi(request)
    if request.method == "POST":
        return _salva_collegamenti(request, puo_modificare, puo_ofi)
    dubbi = coll.da_collegare()
    conteggi = coll.conteggi_per_processo(dubbi["tutti"])
    processi = list(Processo.objects.filter(attivo=True))
    _oscura(request, dubbi["singoli"])
    for e in dubbi["singoli"]:
        e.nome_fonte = coll.NOMI[e.fonte]
    return render(request, "sistema_gestione/pages/collegamenti.html", {
        "page_title": "Collegamenti ai processi", "processi": processi,
        "puo_modificare": puo_modificare, "puo_ofi": puo_ofi,
        "chiavi": dubbi["chiavi"], "singoli": dubbi["singoli"],
        "voci_ofi": coll.voci_ofi_da_collegare() if puo_ofi else [],
        "regole": list(RegolaProcesso.objects.select_related("processo")),
        "riepilogo": [{"processo": p, "conteggi": [
            {"nome": nome, **conteggi.get(p.pk, {}).get(f, {"totale": 0, "aperti": 0})} for f, nome in coll.NOMI.items()]}
            for p in processi if p.pk in conteggi],
        "fonti": list(coll.NOMI.values()),
    })


@transaction.atomic
def _salva_collegamenti(request, puo_modificare: bool, puo_ofi: bool):
    from gestione_specifiche import registro_ofi as reg
    from gestione_specifiche.models import RegistroOFI

    azione = request.POST.get("azione", "")
    if not (puo_ofi if azione == "ofi" else puo_modificare):
        return _nega(request)
    validi = set(Processo.objects.filter(attivo=True).values_list("pk", flat=True))
    n = 0
    if azione == "regole":  # nuove regole e regole già in uso: stessa forma
        for fonte, testo, valore in zip(request.POST.getlist("fonte"), request.POST.getlist("testo"),
                                        request.POST.getlist("processo")):
            testo = coll.normalizza(testo)
            if fonte not in coll.NOMI or not testo:
                continue
            if valore == "togli":
                n += RegolaProcesso.objects.filter(fonte=fonte, testo=testo).delete()[0]
                continue
            scelto, processo_id = _scelta_processo(valore, validi)
            if not scelto:
                continue
            regola = RegolaProcesso.objects.filter(fonte=fonte, testo=testo).first()
            if regola and regola.processo_id == processo_id:
                continue
            RegolaProcesso.objects.update_or_create(
                fonte=fonte, testo=testo, defaults={"processo_id": processo_id, "aggiornata_da": request.user})
            n += 1
    elif azione == "voci":
        for chiave, valore in request.POST.items():
            fonte, _, pk = chiave.removeprefix("voce-").rpartition("-")
            if not chiave.startswith("voce-") or fonte not in coll.NOMI or not pk.isdigit():
                continue
            scelto, processo_id = _scelta_processo(valore, validi)
            if scelto:
                AssegnazioneProcesso.objects.update_or_create(
                    fonte=fonte, oggetto_id=int(pk), defaults={"processo_id": processo_id, "aggiornata_da": request.user})
                n += 1
    elif azione == "ofi":
        for voce in RegistroOFI.objects.select_for_update().filter(processo_sgi__isnull=True):
            scelto, processo_id = _scelta_processo(request.POST.get(f"ofi-{voce.pk}", ""), validi)
            if scelto and processo_id:
                prima = reg.fotografia(voce)
                voce.processo_sgi_id = processo_id
                voce.save(update_fields=["processo_sgi", "updated_at"])
                reg.registra_modifiche(prima, voce, request.user)
                n += 1
    else:
        raise Http404
    if n:
        log_action(request, "collegamenti_processi", MODULE, {"tipo": azione, "salvati": n})
        messages.success(request, f"Salvati: {n}.")
    else:
        messages.info(request, "Nessuna scelta da salvare.")
    return redirect("sistema_gestione:collegamenti")


@login_required
@require_POST
def evento_processo(request, pk: int):
    """Dalla scheda del processo: sposta un evento su un altro processo o lo toglie."""
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _nega(request)
    processo = get_object_or_404(Processo, pk=pk)
    fonte, oggetto = request.POST.get("fonte", ""), request.POST.get("oggetto", "")
    validi = set(Processo.objects.filter(attivo=True).values_list("pk", flat=True))
    scelto, nuovo = _scelta_processo(request.POST.get("processo", ""), validi)
    if fonte not in coll.NOMI or not oggetto.isdigit() or not scelto:
        raise Http404
    AssegnazioneProcesso.objects.update_or_create(
        fonte=fonte, oggetto_id=int(oggetto), defaults={"processo_id": nuovo, "aggiornata_da": request.user})
    log_action(request, "evento_processo", MODULE, {"fonte": fonte, "oggetto": int(oggetto), "processo": nuovo},
               oggetto=processo)
    messages.success(request, "Collegamento aggiornato.")
    return redirect(f"{processo_url(processo)}#eventi")


@login_required
@require_POST
def documento_processo(request, pk: int, collegamento_pk: int):
    """Conferma o scarta un documento SGI proposto per il processo."""
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _nega(request)
    from procedure_refresh.models import SgiDocumentoProcesso

    legame = get_object_or_404(SgiDocumentoProcesso, pk=collegamento_pk, processo_id=pk)
    conferma = request.POST.get("azione") == "conferma"
    log_action(request, "documento_processo", MODULE, {"documento": legame.documento.code, "confermato": conferma},
               oggetto=legame.processo)
    if conferma:
        legame.confermato = True
        legame.save(update_fields=["confermato"])
    else:
        legame.delete()
    return redirect(f"{processo_url(legame.processo)}#eventi")


def processo_url(processo) -> str:
    from django.urls import reverse

    return reverse("sistema_gestione:processo_dettaglio", args=[processo.pk])


def contesto_processo(request, processo) -> dict:
    """Eventi e documenti degli altri moduli per la scheda del processo.

    Il titolo di un evento si apre solo se chi guarda può entrare nel suo modulo; senza accesso
    resta il conteggio, non l'elenco.
    """
    from core.middleware import acl_allows_path

    elenco = [e for e in coll.eventi() if e.processo_id == processo.pk]
    _oscura(request, elenco)
    gruppi = []
    for fonte, nome in coll.NOMI.items():
        propri = [e for e in elenco if e.fonte == fonte]
        if not propri:
            continue
        url = next((e.url for e in propri if e.url), "")
        visibile = bool(url and acl_allows_path(url, django_user=request.user, request=request))
        propri.sort(key=lambda e: (not e.aperto, -(e.data.toordinal() if e.data else 0)))
        gruppi.append({"fonte": fonte, "nome": nome, "totale": len(propri), "aperti": sum(e.aperto for e in propri),
                       "visibile": visibile, "eventi": propri[:15] if visibile else []})
    return {
        "eventi_gruppi": gruppi, "n_eventi_aperti": sum(g["aperti"] for g in gruppi),
        "documenti_sgi": list(processo.documenti_sgi.select_related("documento").order_by("-confermato", "documento__code")),
        "indicatori_processo": [q for q in ind.quadro() if q["indicatore"].processo_id == processo.pk],
        "altri_processi": list(Processo.objects.filter(attivo=True).exclude(pk=processo.pk)),
    }


# --- Indicatori -------------------------------------------------------------------------

def _target(testo: str):
    testo = (testo or "").strip().replace("%", "").replace(",", ".")
    if not testo:
        return None
    valore = Decimal(testo)
    if not valore.is_finite() or abs(valore) >= Decimal("1e9"):
        raise InvalidOperation
    return valore


@login_required
def indicatori(request):
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return _nega(request)
    puo_modificare = _has_perm(request, PERM_AUDIT_EDIT)
    if request.method == "POST":
        if not puo_modificare:
            return _nega(request)
        errori, n = [], 0
        for i in IndicatoreSGI.objects.all():
            if f"verso-{i.pk}" not in request.POST:
                continue
            try:
                target = _target(request.POST.get(f"target-{i.pk}", ""))
            except InvalidOperation:
                errori.append(i.nome)
                continue
            verso = request.POST[f"verso-{i.pk}"]
            attivo = f"attivo-{i.pk}" in request.POST
            if verso in {"MIN", "MAX"} and (target, verso, attivo) != (i.target, i.verso, i.attivo):
                log_action(request, "indicatore_target", MODULE, {
                    "codice": i.codice, "target_prima": str(i.target), "target_dopo": str(target)}, oggetto=i)
                i.target, i.verso, i.attivo, i.aggiornato_da = target, verso, attivo, request.user
                i.save()
                n += 1
        if errori:
            messages.error(request, "Target non numerico: " + ", ".join(errori))
        if n:
            messages.success(request, f"Indicatori aggiornati: {n}. Il target nuovo vale dalla prossima rilevazione.")
        return redirect("sistema_gestione:indicatori")
    ind.assicura_catalogo()
    quadro = ind.quadro()
    for q in quadro:
        unita = q["indicatore"].unita
        q["valore"] = ind.testo_valore(q["ultima"].valore, unita) if q["ultima"] else "—"
        q["serie"] = [{"mese": m.periodo_da, "testo": ind.testo_valore(m.valore, unita), "raggiunto": m.raggiunto,
                       "commento": m.commento} for m in q["storico"]]
    return render(request, "sistema_gestione/pages/indicatori.html", {
        "page_title": "Indicatori", "quadro": quadro, "puo_modificare": puo_modificare,
        "tutti": list(IndicatoreSGI.objects.select_related("processo")),
        "mese": ind.mese_precedente()[0], "report": {v.codice: v.report for v in ind.CATALOGO},
    })


@login_required
@require_POST
def indicatori_rileva(request):
    """«Rileva ora»: il calcolo va in coda, i report non bloccano la pagina."""
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _nega(request)
    from django_q.tasks import async_task

    async_task("sistema_gestione.tasks.run_indicatori_mensili", avvisa=False, q_options={"timeout": 110})
    log_action(request, "indicatori_rileva", MODULE, {})
    messages.success(request, "Rilevazione avviata: i valori compaiono qui entro qualche minuto.")
    return redirect("sistema_gestione:indicatori")


@login_required
@require_POST
def indicatore_commento(request, pk: int):
    if not _has_perm(request, PERM_AUDIT_EDIT):
        return _nega(request)
    misura = get_object_or_404(MisuraIndicatore.objects.select_related("indicatore"), pk=pk)
    misura.commento = (request.POST.get("commento") or "").strip()[:4000]
    misura.commentata_da = request.user
    misura.save(update_fields=["commento", "commentata_da"])
    log_action(request, "indicatore_commento", MODULE, {"codice": misura.indicatore.codice,
               "mese": f"{misura.periodo_da:%Y-%m}"}, oggetto=misura.indicatore)
    messages.success(request, "Commento salvato.")
    return redirect("sistema_gestione:indicatori")
