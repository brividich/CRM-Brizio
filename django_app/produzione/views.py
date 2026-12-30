"""Controllo dimensionale: elenco degli OP, scheda con i documenti di produzione, impostazioni."""
from __future__ import annotations

import json
import logging
import os
from datetime import timedelta
from urllib.parse import urlencode

from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.gzip import gzip_page
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.cache import cache
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core import ordini_produzione as op_db
from tasks.identity import normalize_part_number
from core.acl_v2 import request_has_permission_code
from core.audit import log_action
from core.paginazione import pagina_elenco
from tasks.tech_paths import normalizza_percorso

from . import articoli
from . import guida as guida_mod
from . import disegni_ballon, nuovo_op, ordini_report, quote_revisioni, segnalazioni, services
from . import report_cmm_indice as cmm
from . import report_cmm_pagine as pagine_cmm
from .acl_bootstrap import PERM_ARTICOLI, PERM_DOCUMENTI, PERM_IMPOSTAZIONI, PERM_QUOTE, PERM_VIEW
from .models import (
    ArticoloPN,
    AliasQuotaCMM, CartellaReportCMM, DocumentoOP, ImpostazioniQuoteCMM, NotaQuotaCMM, ReportCMM, TipoDocumento,
)

logger = logging.getLogger(__name__)


def _richiede(request, codice: str) -> None:
    """Oltre al cancello del middleware: chi scrive deve avere il permesso, sempre."""
    if not request_has_permission_code(request, codice):
        raise PermissionDenied


def _ctx(request, corrente: str, **extra) -> dict:
    return {
        "page_title": "Controllo dimensionale",
        "prod_corrente": corrente,
        "prod_finestra": cmm.finestra(),
        "prod_puo_documenti": request_has_permission_code(request, PERM_DOCUMENTI),
        "prod_puo_impostazioni": request_has_permission_code(request, PERM_IMPOSTAZIONI),
        "prod_puo_quote": request_has_permission_code(request, PERM_QUOTE),
        "prod_simboli_id": pagine_cmm.simboli_id(),
        **extra,
    }


ORIGINI_OP = (("", "Tutti"), ("portale", "Del portale"), ("report", "Solo da report CMM"))


@login_required
@require_GET
def elenco(request):
    """Tutti gli OP: prima quelli del portale (Gestione anomalie), poi quelli ricavati dai report CMM (storico). Stato e
    «Da sistemare» valgono solo per i primi."""
    testo = (request.GET.get("q") or "").strip()[:100]
    stato = (request.GET.get("stato") or "").strip()
    disponibile = op_db.disponibile()
    manca = (request.GET.get("manca") or "").strip()
    righe = services.righe_elenco(request, testo, stato) if disponibile else []
    vede_kickoff = services._vede_kickoff(request)
    chips = services.conteggi_manca(righe, vede_kickoff)
    if manca not in {c["chiave"] for c in chips}:
        manca = ""
    da = request.GET.get("da") if request.GET.get("da") in dict(ORIGINI_OP) else ""
    if stato or manca:
        da = "portale"
    registro = ordini_report.solo_da_report(testo)
    tutti = ordini_report.ElencoOP([] if da == "report" else services.filtra_manca(righe, manca), None if da == "portale" else registro, services.riga_da_report)
    n_report = len(tutti) - len(tutti.portale) if da != "portale" else registro.count()
    base = [(k, x) for k, x in (("q", testo), ("stato", stato)) if x]
    return render(request, "produzione/elenco.html", _ctx(
        request, "elenco", disponibile=disponibile, pagina=pagina_elenco(request, tutti), totale=len(tutti), chips=chips, manca=manca,
        vede_kickoff=vede_kickoff, q=testo, stato=stato, stati=op_db.stati() if disponibile else [], nuovo_op=nuovo_op.contesto(request),
        da=da, origini=[{"chiave": k, "nome": n, "n": {"": len(righe) + n_report, "portale": len(righe), "report": n_report}[k]} for k, n in ORIGINI_OP],
        query_base=urlencode([("q", testo)] if testo else []), query_chips=urlencode(base),
        query_pagina=urlencode(base + [(k, x) for k, x in (("manca", manca), ("da", da)) if x]),
    ))


@login_required
@require_GET
def pn_elenco(request):
    """Ingresso di Controllo dimensionale: P/N da guardare (con ricerca, filtri e mappa delle ultime 12 settimane), quote
    da guardare, anomalie da aprire; dal menu «Altro» il confronto di una caratteristica fra P/N e i modelli 3D."""
    from django.db.models import Count

    from . import calypso_3d
    from .models import Modello3D, QuotaCapacita

    vista = request.GET.get("v") if request.GET.get("v") in VISTE_INGRESSO else ""
    testo = (request.GET.get("q") or "").strip()[:100]
    righe = cmm.cruscotto()
    dati = services.catalogo(request, testo, request.GET.get("mostra") or request.GET.get("manca", ""),
                             request.GET.get("cliente", ""), request.GET.get("ordina", ""), cruscotto=righe)
    vede_kickoff = services._vede_kickoff(request)
    tot_quote: dict = {}
    quote_guardare = cmm.quote_da_guardare_tutte([r["pn"] for r in righe if r["da_guardare"] and r["analisi_pronta"]], totale=tot_quote)
    anomalie = pagine_cmm.anomalie_da_aprire(QUANTE_ANOMALIE)
    ctx = {
        "vista": vista, "n_guardare": dati["n_guardare"], "quote_guardare": quote_guardare, "quote_guardare_tot": tot_quote, "anomalie_aprire": anomalie,
        "anomalie_candidati": (ReportCMM.objects.filter(righe__gt=0, fuori__gt=0, escluso=False, data__gte=timezone.localdate() - timedelta(days=pagine_cmm.GIORNI_NUOVI)).count()
                               if len(anomalie) >= QUANTE_ANOMALIE else len(anomalie)),
        "attivo": cmm.attivo(), "vede_kickoff": vede_kickoff, "puo_articoli": request_has_permission_code(request, PERM_ARTICOLI),
    }
    if vista == "caratteristiche":
        car = (request.GET.get("car") or "").strip()[:80]
        ctx.update(car=car, max_caratteristiche=MAX_CARATTERISTICHE, caratteristiche=list(
            QuotaCapacita.objects.filter(caratteristica__icontains=car.upper()).order_by("caratteristica", "-indice")[:MAX_CARATTERISTICHE]) if car else [])
    elif vista == "modelli3d":
        ctx.update(modelli3d=list(Modello3D.objects.order_by("-richiesto_il", "-pk").defer("dati")[:MAX_MODELLI3D]), modelli3d_notte=cache.get(calypso_3d.STATO_NOTTE),
                   modelli3d_conta={r["stato"]: r["n"] for r in Modello3D.objects.values("stato").annotate(n=Count("pk"))})
    elif not vista:
        giorni, conta = cmm.giorni_attivo(), dati["conta"]
        aiuti = {"guardare": "P/N attivi con quote fuori o sotto obiettivo nei programmi in uso; anomalie aperte; FAI da ripetere o verificare",
                 "attivi": f"Con report negli ultimi {giorni} giorni", "fermi": f"Con report, ma nessuno negli ultimi {giorni} giorni",
                 "con_op": "Con OP in Gestione anomalie", "archivio": "Solo la cartella Collaudo o il KICK-OFF"}
        frasi = {"guardare": f"Solo i P/N da guardare: {conta['guardare']} di {conta['tutti']}. «Tutti» per gli altri.",
                 "attivi": f"Solo P/N con report negli ultimi {giorni} giorni: {conta['attivi']} di {conta['tutti']}, {conta['fermi']} fermi esclusi.",
                 "fermi": f"Solo P/N senza report negli ultimi {giorni} giorni: {conta['fermi']} di {conta['tutti']}.",
                 "tutti": f"Tutti i P/N{' con questi filtri' if testo or dati['cliente'] else ''}: {conta['tutti']}."}
        filtro = {k: x for k, x in (("q", testo), ("cliente", dati["cliente"]), ("ordina", dati["ordina"])) if x}
        ctx.update(
            pagina=pagina_elenco(request, dati["righe"]), totale=len(dati["righe"]), q=testo, conta=conta, mostra=dati["mostra"], mostra_scelta=dati["scelta"],
            clienti=dati["clienti"], cliente=dati["cliente"], ordina=dati["ordina"], aggiornato=dati["aggiornato"], settimane=cmm.settimane_mappa(),
            giorni_attivo=giorni, scelte_ordina=services.ORDINA_CATALOGO, da_calcolare=sum(1 for r in righe if r["attivo"] and not r["analisi_pronta"]),
            frase=frasi.get(dati["mostra"], f"{len(dati['righe'])} P/N di {conta['tutti']}."),
            chips_mostra=[{"chiave": k, "nome": n, "n": conta[k], "aiuto": aiuti.get(k, "")} for k, n in services.MOSTRA_CATALOGO
                          if k != "senza_fai" or vede_kickoff],
            query_filtri=urlencode(filtro), query_pagina=urlencode({**filtro, "mostra": dati["mostra"]}))
    return render(request, "produzione/pn_elenco.html", _ctx(request, "pn", **ctx))


@login_required
@require_POST
def pn_sincronizza(request):
    """«Aggiorna il catalogo»: articoli nuovi dalle fonti e riepilogo (Cpk per 60 secondi al massimo)."""
    _richiede(request, PERM_ARTICOLI)
    from . import articoli

    esito = articoli.sincronizza(con_cpk_secondi=60)
    log_action(request, "produzione_articoli_sincronizza", "produzione", esito)
    messages.success(request, f"Catalogo aggiornato: {esito['articoli']} P/N, {esito['creati']} nuovi.")
    return redirect("produzione:pn_elenco")


class ArticoloForm(forms.ModelForm):
    class Meta:
        model = ArticoloPN
        fields = ("descrizione", "cliente", "disegno", "revisione", "materiale", "famiglia", "stato", "note")


@login_required
@require_POST
def pn_anagrafica(request, pn: str):
    """Salva l'anagrafica del P/N dal pannello «Anagrafica» della scheda."""
    _richiede(request, PERM_ARTICOLI)
    pn = normalize_part_number(pn)
    articolo, _ = ArticoloPN.objects.get_or_create(pn=pn, defaults={"origine": "manuale"})
    prima = {f: getattr(articolo, f) for f in ArticoloForm.Meta.fields}
    form = ArticoloForm(request.POST, instance=articolo)
    if not form.is_valid():
        messages.error(request, "Anagrafica non salvata: " + "; ".join(f"{k}: {' '.join(v)}" for k, v in form.errors.items()))
        return redirect(services.url_pn(pn))
    articolo = form.save(commit=False)
    articolo.modificato_da = request.user
    articolo.save()
    cambi = {f: [prima[f], getattr(articolo, f)] for f in prima if prima[f] != getattr(articolo, f)}
    log_action(request, "produzione_articolo_salva", "produzione", {"pn": pn, "cambi": cambi})
    messages.success(request, "Anagrafica del P/N salvata.")
    return redirect(services.url_pn(pn))


def _periodo(request):
    """``?da=AAAA-MM-GG&a=AAAA-MM-GG`` (dalla mappa di Quote CMM), altrimenti ``None``."""
    from datetime import date

    try:
        da, a = date.fromisoformat(request.GET.get("da", "")), date.fromisoformat(request.GET.get("a", ""))
    except ValueError:
        return None
    return (da, a) if da <= a else None


@login_required
@require_GET
def pn_scheda(request, pn: str | None = None):
    """Scheda del P/N a sezioni (``?sez=``). L'indirizzo vecchio ``/pn/scheda/?pn=`` porta a quello stabile."""
    if pn is None:
        vecchio = (request.GET.get("pn") or "").strip()
        if not vecchio:
            raise Http404
        return redirect(services.url_pn(normalize_part_number(vecchio), request.GET.get("sez", "")), permanent=True)
    if request.GET.get("frammento") == "programma":     # albero della Qualità CMM: le quote di un programma aperto
        return render(request, "produzione/_albero_programma.html", {
            "quote": pagine_cmm.quote_del_programma(normalize_part_number(pn), request.GET.get("p", "")), "scelta": request.GET.get("q", "")})
    if not op_db.disponibile():
        raise Http404
    dati = services.scheda_pn(request, pn)
    if dati is None:
        raise Http404
    sezioni = dict(services.SEZIONI_PN)
    sezione = request.GET.get("sez", "")
    if sezione not in sezioni:
        sezione = ""
    conta = {"op": len(dati["ops"]) + dati["op_report_tot"], "report": dati["report_cmm"]["n"], "programmi": len(dati["programmi"]),
             "fai": len(dati["fai_pn"])}
    if sezione == "report":
        qs = cmm.ReportCMM.objects.filter(pn=dati["pn"], righe__gt=0, escluso=False)
        periodo = _periodo(request)
        if periodo:
            qs = qs.filter(data__gte=periodo[0], data__lte=periodo[1])
            dati["periodo"] = periodo
        dati["report_cmm"]["ultimi"] = list(qs.order_by("-data", "-modificato", "-id")[:60])
        dati["report_cmm"]["nel_periodo"] = qs.count() if periodo else None
        dati["programmi_cmm"] = cmm.programmi_del_pn(dati["pn"])
    if sezione == "qualita":
        dati["vista_qualita"] = "tabella" if request.GET.get("vista") == "tabella" else "carta"
        dati["qualita"] = pagine_cmm.qualita_pn(dati["pn"], request.GET.get("q", ""), tabella=dati["vista_qualita"] == "tabella")
    smo_ok = _smo_pn(request, dati, sezione == "smo")
    if smo_ok:
        conta["smo"] = dati["smo_aperte"]
    tab = [{"chiave": k, "nome": v, "n": conta.get(k), "url": services.url_pn(dati["pn"], k)}
           for k, v in services.SEZIONI_PN
           if k in ("", "op", "report") or (k == "qualita" and dati["report_cmm"]["n"]) or (k in ("programmi", "fai") and dati["vede_kickoff"])
           or (k == "smo" and smo_ok)]
    if sezione == "smo" and not smo_ok:
        sezione = ""
    return render(request, "produzione/pn_scheda.html", _ctx(
        request, "pn", viste=services.viste(dati["pn"], "pn"), sezione=sezione, sezioni=tab, puo_articoli=request_has_permission_code(request, PERM_ARTICOLI),
        form_articolo=ArticoloForm(instance=dati["articolo"]) if dati["articolo"] else ArticoloForm(), **dati))


def _url_smo_nuova(request) -> str:
    """Indirizzo di «Nuova SMO» se l'utente può redigere SMO, altrimenti ``""``."""
    try:
        from smo import services as smo_sv

        return reverse("smo:nuova") if smo_sv.permessi(request).redige else ""
    except Exception:
        return ""


def _smo_pn(request, dati: dict, elenco: bool) -> bool:
    """Sezione «SMO» della scheda P/N: aperte (per il contatore) e, se aperta la sezione, l'elenco. False se il modulo
    SMO non risponde o l'utente non lo vede."""
    try:
        from smo import collegamenti as smo_col
        from smo import services as smo_sv
        from smo.acl_bootstrap import PERM_VIEW as PERM_SMO

        if not request_has_permission_code(request, PERM_SMO):
            return False
        dati["smo_aperte"] = smo_col.conta_aperte_pn(dati["pn"])
        if elenco:
            dati["smo_elenco"] = smo_col.per_pn(dati["pn"])
            dati["smo_cartacee"] = smo_col.cartacee_pn(dati["pn"])
            dati["smo_puo_creare"] = smo_sv.permessi(request).redige
        return True
    except Exception:
        logger.warning("P/N %s: SMO non lette", dati.get("pn"), exc_info=True)
        return False


MAX_PROGRAMMI_APERTI = 8      # programmi che la pagina del P/N apre da sola (gli altri si aggiungono da «Programmi»)


@login_required
@require_GET
def pn_quote(request):
    """Pagina del P/N: elenco quote, grafico e pezzo in 3D. Si disegna nel browser con i dati di ``api_quote``."""
    from tasks.identity import normalize_part_number

    pn = normalize_part_number(request.GET.get("pn") or "")
    if not pn:
        raise Http404
    programmi = cmm.programmi_del_pn(pn)
    noti = [p["programma_base"] for p in programmi]              # dal report più recente
    prog = (request.GET.get("prog") or "").strip()
    scelto = prog in noti
    if not scelto:
        prog = noti[0] if noti else ""
    stato = {k: (request.GET.get(k) or "").strip()[:2000] for k in ("q", "nom", "r", "tab", "per", "da", "a", "op", "cmp", "f", "ord",
                                                                   "rs", "tutte", "esclusi", "v3d", "uq", "mod")}
    stato["fin"] = cmm.finestra()
    stato["prog"] = prog
    # Il P/N si apre con tutti i suoi programmi (gli ultimi MAX_PROGRAMMI_APERTI se sono tanti); un indirizzo con
    # ?prog= apre quello, insieme a quelli in ?pu= (ripetuto).
    stato["aperti"] = noti[:MAX_PROGRAMMI_APERTI]
    stato["pu"] = [p for p in dict.fromkeys(request.GET.getlist("pu")) if p in noti and p != prog] if scelto else stato["aperti"][1:]
    if scelto and len(noti) > 1 and not stato["mod"]:
        stato["mod"] = prog                                      # e il 3D si apre sul modello di quel programma
    op_pn = {o["op"]: o["id"] for o in (op_db.elenco(pn) if op_db.disponibile() else [])}
    return render(request, "produzione/quote.html", _ctx(
        request, "pn", articolo=ArticoloPN.objects.filter(pn=pn).first(), op_pn=op_pn, pn=pn, programmi=programmi, prog=prog, stato=stato, url_smo_nuova=_url_smo_nuova(request),
        cartella=CartellaReportCMM.objects.filter(pn=pn).order_by("-letta_il").first(), attivo=cmm.attivo(),
        disegni_attivi=disegni_ballon.attivo(), modello3d_attivo=cmm.attivo(),
    ))


def _data_get(request, chiave: str):
    from datetime import date

    try:
        return date.fromisoformat((request.GET.get(chiave) or "").strip()[:10])
    except ValueError:
        return None


@require_GET
@gzip_page          # IIS non comprime le risposte dinamiche: un P/N grande sono MB di JSON (solo misure, nessun token)
def api_quote(request):
    """Misure di un programma del P/N in JSON (pagina «Analisi quote»). Risponde sempre in JSON."""
    from tasks.identity import normalize_part_number

    # Il permesso «Elenco e scheda OP» lo controlla il middleware ACL (rotta legata, risposta JSON sotto /api/).
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "error": "Autenticazione richiesta."}, status=401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    prog = (request.GET.get("prog") or "").strip()[:200]
    if not pn or not prog:
        return JsonResponse({"ok": False, "error": "Servono P/N e programma."}, status=400)
    dati = cmm.dati_programma(pn, prog, _data_get(request, "da"), _data_get(request, "a"))
    from .models import QuotaCapacita

    pagine = {r["quota_id"]: r for r in QuotaCapacita.objects.filter(pn=pn, prog=prog[:200]).values(
        "quota_id", "pk", "base_report", "base_centro", "base_sigma", "base_n", "base_lsl", "base_usl", "base_manuale")}
    sn_base = dict(ReportCMM.objects.filter(pk__in=[r["base_report"] for r in pagine.values() if r["base_report"]][:500])
                   .values_list("pk", "seriale"))
    for q in dati["quote"]:
        r = pagine.get(q["id"][:260]) or {}
        q["pk"] = r.get("pk")                     # id stabile: link alla pagina della quota
        if r.get("base_report") or r.get("base_manuale"):     # base dei limiti di controllo salvata
            q["base"] = {"report": r["base_report"], "sn": sn_base.get(r["base_report"], ""), "centro": r["base_centro"],
                         "sigma": r["base_sigma"], "n": r["base_n"], "lsl": r["base_lsl"], "usl": r["base_usl"],
                         "manuale": r["base_manuale"], "completa": bool(r["base_sigma"] and r["base_n"] >= 25)}
    return JsonResponse({"ok": True, **dati})


def _json_corpo(request) -> dict:
    import json

    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return {}


def _json_err(msg: str, status: int = 400):
    return JsonResponse({"ok": False, "error": msg}, status=status)


@require_GET
@gzip_page
def api_quote_candidati(request):
    """Tutte le quote dei programmi del P/N, per «È la stessa quota di…»."""
    from django.db.models import Max

    from tasks.identity import normalize_part_number

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    if not pn:
        return _json_err("Serve il P/N.")
    from .models import MisuraCMM

    righe = (MisuraCMM.objects.filter(report__pn=pn, report__righe__gt=0)
             .values("report__programma_base", "report__programma", "chiave", "nominale")
             .annotate(nome=Max("nome"), tol_sup=Max("tol_sup"), tol_inf=Max("tol_inf"))
             .order_by("report__programma_base", "chiave", "-report__programma")[:9000])
    mappe, viste = {}, {}
    for r in righe:                 # una riga per quota: le revisioni del programma insieme, come in Analisi quote
        prog, nel_report = r["report__programma_base"], cmm.id_quota(r["chiave"], r["nominale"])
        if prog not in mappe:
            mappe[prog] = quote_revisioni.mappa(pn, prog)
        qid = mappe[prog].get((r["report__programma"].upper(), nel_report), nel_report)
        if qid == nel_report or (prog, qid) not in viste:
            viste[(prog, qid)] = {"prog": prog, "id": qid, "nome": r["nome"], "nominale": r["nominale"], "ts": r["tol_sup"], "ti": r["tol_inf"]}
    return JsonResponse({"ok": True, "quote": list(viste.values())[:3000]})


@require_POST
def api_quote_nota(request):
    """Nota su una quota (evento sul grafico) dal report indicato."""
    from tasks.identity import normalize_part_number

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    d = _json_corpo(request)
    pn = normalize_part_number(d.get("pn") or "")
    testo = str(d.get("testo") or "").strip()[:160]
    report = ReportCMM.objects.filter(pk=d.get("report"), pn=pn).first() if str(d.get("report") or "").isdigit() else None
    if not pn or not testo or report is None:
        return _json_err("Servono il testo e il S/N da cui vale la nota.")
    nota = NotaQuotaCMM.objects.create(pn=pn, programma_base=str(d.get("prog") or report.programma_base)[:200],
                                       quota=str(d.get("quota") or "")[:230], report=report, testo=testo,
                                       creato_da=request.user)
    log_action(request, "produzione_quota_nota", "produzione", {"pn": pn, "quota": nota.quota, "testo": testo})
    return JsonResponse({"ok": True, "id": nota.pk})


@require_POST
def api_quote_nota_elimina(request, pk: int):
    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    nota = NotaQuotaCMM.objects.filter(pk=pk).first()
    if nota is None:
        return _json_err("Nota non trovata.", 404)
    if nota.creato_da_id != request.user.pk and not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Solo chi l'ha scritta (o chi gestisce le quote) può togliere la nota.", 403)
    log_action(request, "produzione_quota_nota_elimina", "produzione", {"pn": nota.pn, "testo": nota.testo})
    nota.delete()
    return JsonResponse({"ok": True})


@require_POST
def api_quote_alias(request):
    """Unisce la quota d'origine (anche di un altro programma del P/N) alla quota di destinazione."""
    from tasks.identity import normalize_part_number

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    if not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Serve il permesso «Gestire le quote CMM».", 403)
    d = _json_corpo(request)
    pn = normalize_part_number(d.get("pn") or "")
    campi = {k: str(d.get(k) or "").strip()[:230] for k in ("prog_origine", "quota_origine", "prog_destinazione", "quota_destinazione")}
    if not pn or not all(campi.values()):
        return _json_err("Mancano le quote da unire.")
    if (campi["prog_origine"], campi["quota_origine"]) == (campi["prog_destinazione"], campi["quota_destinazione"]):
        return _json_err("È la stessa quota.")
    if AliasQuotaCMM.objects.filter(pn=pn, prog_origine=campi["prog_destinazione"], quota_origine=campi["quota_destinazione"]).exists():
        return _json_err("La quota di destinazione è già unita a un'altra: scegli quella.")
    al, _ = AliasQuotaCMM.objects.update_or_create(
        pn=pn, prog_origine=campi["prog_origine"], quota_origine=campi["quota_origine"],
        defaults={"prog_destinazione": campi["prog_destinazione"], "quota_destinazione": campi["quota_destinazione"],
                  "creato_da": request.user})
    log_action(request, "produzione_quota_unisci", "produzione", {"pn": pn, **campi})
    articoli.richiedi_analisi(pn)
    return JsonResponse({"ok": True, "id": al.pk})


@require_POST
def api_quote_alias_elimina(request, pk: int):
    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    if not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Serve il permesso «Gestire le quote CMM».", 403)
    al = AliasQuotaCMM.objects.filter(pk=pk).first()
    if al is None:
        return _json_err("Unione non trovata.", 404)
    log_action(request, "produzione_quota_separa", "produzione", {"pn": al.pn, "origine": al.quota_origine,
                                                                   "destinazione": al.quota_destinazione})
    al.delete()
    articoli.richiedi_analisi(al.pn)
    return JsonResponse({"ok": True})


MOTIVI_ESCLUSIONE = (
    "Rilavorazione: conta la misura dopo",
    "Misura di prova / programma in messa a punto",
    "Doppione dello stesso report",
    "Pezzo scartato",
    "Altro",
)


@login_required
@require_POST
def report_escludi(request, pk: int):
    """Esclude il report dall'analisi (o lo riammette). Il PDF resta dov'è."""
    _richiede(request, PERM_QUOTE)
    report = get_object_or_404(ReportCMM, pk=pk)
    if request.POST.get("azione") == "riammetti":
        report.escluso, report.escluso_motivo, report.escluso_nota = False, "", ""
        report.escluso_da, report.escluso_il = request.user, timezone.now()
        messages.success(request, f"{report.seriale or report.file} di nuovo nell'analisi.")
    else:
        motivo = (request.POST.get("motivo") or "").strip()
        report.escluso = True
        report.escluso_motivo = motivo if motivo in MOTIVI_ESCLUSIONE else "Altro"
        report.escluso_nota = (request.POST.get("nota") or "").strip()[:300]
        report.escluso_da, report.escluso_il = request.user, timezone.now()
        messages.success(request, f"{report.seriale or report.file} escluso dall'analisi.")
    report.save(update_fields=["escluso", "escluso_motivo", "escluso_nota", "escluso_da", "escluso_il"])
    try:   # i numeri di Quote CMM e del catalogo si rifanno subito in background (la pagina non aspetta)
        articoli.richiedi_analisi(report.pn)
    except Exception:  # pragma: no cover - il ricalcolo non deve impedire l'esclusione
        logger.exception("analisi quote %s dopo esclusione", report.pn)
    log_action(request, "produzione_report_cmm_escludi", "produzione",
               {"id": report.pk, "file": report.file, "escluso": report.escluso, "motivo": report.escluso_motivo})
    return redirect("produzione:report_cmm", report.pk)


QUANTE_ANOMALIE = 15   # anomalie da aprire in pagina (le più recenti)
VISTE_INGRESSO = ("quote", "anomalie", "caratteristiche", "modelli3d")
MAX_CARATTERISTICHE = 200
MAX_MODELLI3D = 15     # lavori 3D mostrati nel cruscotto (i più recenti)


@login_required
@require_GET
def quote_cruscotto(request):
    """Indirizzo di prima di «Quote CMM»: porta all'ingresso unico con gli stessi filtri."""
    q = {}
    if request.GET.get("car"):
        q = {"v": "caratteristiche", "car": request.GET["car"]}
    else:
        if request.GET.get("f") in dict(services.MOSTRA_CATALOGO):
            q["mostra"] = request.GET["f"]
        if request.GET.get("q"):
            q["q"] = request.GET["q"]
    return redirect(reverse("produzione:pn_elenco") + (f"?{urlencode(q)}" if q else ""))


@login_required
@require_GET
@xframe_options_sameorigin
def quota(request, pk: int):
    """La pagina della quota: indirizzo stabile (id di ``QuotaCapacita``). In testa e in coda il riquadro della Qualità
    CMM (stato del processo, cambi, confronto fra OP, lettura); in mezzo l'analisi interattiva di Analisi quote su questa
    sola quota (filtri, zoom, note, unioni), con lo stato dei filtri nell'indirizzo."""
    from .models import QuotaCapacita

    q = get_object_or_404(QuotaCapacita.objects.select_related("base_da"), pk=pk)
    st = cmm.stato_analisi(q.pn)
    dati = pagine_cmm.quota_pagina(q)
    if dati is None:
        raise Http404("Quota senza analisi.")
    dati["st"] = st
    stato = {k: (request.GET.get(k) or "").strip()[:2000] for k in ("r", "per", "da", "a", "op", "rs", "tutte", "esclusi")}
    stato.update(prog=q.prog, q=q.quota_id, fin=cmm.finestra())
    return render(request, "produzione/quota.html", _ctx(
        request, "pn", viste=services.viste(q.pn, "extra", prog=q.prog, extra=("Quota", "")), pn=q.pn, quota=q, pagina_quota=True, stato=stato, incorporata=request.GET.get("incorporata") == "1", modello3d_attivo=cmm.attivo(), prog=q.prog, programmi=cmm.programmi_del_pn(q.pn),
        cartella=CartellaReportCMM.objects.filter(pn=q.pn).order_by("-letta_il").first(), attivo=cmm.attivo(), **dati))


@require_POST
def api_quota_base(request, pk: int):
    """Base dei limiti di controllo della quota: dai 25 pezzi da un report scelto (``{"report": id}``) o di nuovo
    automatica (``{"report": "auto"}``). L'analisi del P/N si rifà subito in background."""
    from .models import QuotaCapacita

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    if not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Serve il permesso «Gestire le quote CMM».", 403)
    q = QuotaCapacita.objects.filter(pk=pk).first()
    if q is None:
        return _json_err("Quota non trovata.", 404)
    scelta = str(_json_corpo(request).get("report") or "")
    vuota = {"base_centro": None, "base_sigma": None, "base_n": 0, "base_lsl": None, "base_usl": None}
    if scelta == "auto":
        valori = dict(vuota, base_report=None, base_manuale=False)
    elif scelta.isdigit() and ReportCMM.objects.filter(pk=int(scelta), pn=q.pn, programma_base=q.prog).exists():
        valori = dict(vuota, base_report=int(scelta), base_manuale=True)
    else:
        return _json_err("Scegli un report di questa quota.")
    QuotaCapacita.objects.filter(pk=q.pk).update(base_da=request.user, base_il=timezone.now(), **valori)
    log_action(request, "produzione_quota_base", "produzione", {"pn": q.pn, "quota": q.pk, "report": scelta})
    articoli.richiedi_analisi(q.pn)
    return JsonResponse({"ok": True})


@login_required
@require_GET
def quote_pdf(request):
    """PDF «Studio di capacità» con i filtri della pagina Analisi quote."""
    from datetime import date, timedelta

    from tasks.identity import normalize_part_number

    from . import pdf_capacita

    pn = normalize_part_number(request.GET.get("pn") or "")
    prog = (request.GET.get("prog") or "").strip()[:200]
    if not pn or not prog:
        raise Http404
    da, a = _data_get(request, "da"), _data_get(request, "a")
    per = request.GET.get("per") or ""
    if per.isdigit():
        da, a = timezone.localdate() - timedelta(days=int(per)), None
    op = {x for x in (request.GET.get("op") or "").split("~") if x}
    scelti = {int(x) for x in (request.GET.get("rs") or "").split("~") if x.isdigit()}
    fin = request.GET.get("fin") or ""
    fin = int(fin) if fin.isdigit() else 0
    # Più programmi insieme (?pu=): una sezione per programma. Le quote di un programma aggiunto arrivano come
    # «<id> @ <programma>» (id di analisi_quote.js), quelle del primo col solo id.
    noti = {p["programma_base"] for p in cmm.programmi_del_pn(pn)}
    altri = [p for p in dict.fromkeys(request.GET.getlist("pu")) if p in noti and p != prog][:pagine_cmm.MAX_PROGRAMMI_UNITI]
    quote = {x for x in (request.GET.get("quote") or "").split("~") if x}
    blocchi, date_rep = [], []
    for p in [prog, *altri]:
        sue = None
        if quote:
            sue = {q for q in quote if not any(q.endswith(f" @ {x}") for x in altri)} if p == prog else {
                q[:-len(f" @ {p}")] for q in quote if q.endswith(f" @ {p}")}
            if not sue:
                continue
        dati = cmm.dati_programma(pn, p, da, a)
        tieni = set(range(len(dati["report"]))) if request.GET.get("tutte") == "1" else set(cmm.ultima_per_seriale(dati["report"]))
        if scelti:
            tieni = {i for i in tieni if dati["report"][i][0] in scelti}
        if fin:      # finestra di riferimento: gli ultimi N pezzi fra quelli dei filtri
            validi = [i for i in tieni if not dati["report"][i][6] and (not op or (dati["report"][i][2] or "—") in op)]
            tieni = set(sorted(validi)[-fin:])
        blocchi.append((dati, pdf_capacita.righe_capacita(dati, sue, op, tieni)))
        date_rep += [r[3] for r in dati["report"] if r[3]]
    if not blocchi:
        raise Http404
    n_righe = sum(len(r) for _d, r in blocchi)
    filtri = " · ".join(filter(None, [
        f"{date.fromisoformat(min(date_rep)):%d/%m/%Y}–{date.fromisoformat(max(date_rep)):%d/%m/%Y}" if date_rep else "",
        f"OP {', '.join(sorted(op))}" if op else "tutti gli OP",
        (f"{len(quote)} quote scelte" if len(quote) > 1 else "1 quota scelta") if quote else f"{n_righe} quote",
        "ultima misura per S/N" if request.GET.get("tutte") != "1" else "tutte le misure",
        f"ultimi {fin} pezzi{' per programma' if len(blocchi) > 1 else ''}" if fin else "",
    ]))
    contenuto = pdf_capacita.genera(pn, blocchi, filtri, request.user.get_full_name() or request.user.get_username())
    log_action(request, "produzione_quote_pdf", "produzione", {"pn": pn, "prog": prog, "altri": altri, "quote": n_righe})
    resp = HttpResponse(contenuto, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="Capacita_{pn}_{prog if len(blocchi) == 1 else f'{len(blocchi)}_programmi'}.pdf"'
    return resp


@login_required
@require_POST
def pn_leggi_report(request):
    """Accoda la lettura dei report CMM della cartella del P/N."""
    from tasks.identity import normalize_part_number

    pn = normalize_part_number(request.POST.get("pn") or "")
    if not pn or not cmm.attivo():
        raise Http404
    from .tasks import accoda_lettura_pn

    if accoda_lettura_pn(pn):
        log_action(request, "produzione_report_cmm_leggi", "produzione", {"pn": pn})
        messages.success(request, "Lettura dei report avviata: ricarica la pagina tra qualche minuto.")
    else:
        messages.info(request, "La lettura dei report di questo P/N è già in corso.")
    return redirect(f"{reverse('produzione:pn_quote')}?{urlencode({'pn': pn})}")


def _righe_protocollo(report: ReportCMM, st) -> dict:
    """Le righe di un report con le anomalie che le segnalano, i conteggi e il link per segnalarle (se l'OP c'è)."""
    dati = pagine_cmm.righe_report(report, stato=st)
    righe = dati["righe"]
    op = op_db.per_titolo(report.op) if report.op and op_db.disponibile() else None
    dati["op"] = op
    dati["url_anomalia"] = (f"{reverse('apertura_segnalazione')}?{urlencode({'op_id': op['id'], 'report_cmm': report.pk})}"
                            if op else "")
    segnalate = segnalazioni.segnalate_del_report(report, [r["m"] for r in righe])
    gestione = services.url_anomalie(report.op) if report.op else ""
    for r in righe:
        r["k"] = r["m"].indice
        r["prog_base"], r["report_id"] = report.programma_base, report.pk          # per «Analisi quote» sulle quote scelte
        r["qid"] = r["id"]
        r["segnala"], r["gestione"] = dati["url_anomalia"], gestione
        r["segn"] = segnalate.get(r["m"].indice, [])
        r["da_segnalare"] = bool((r["m"].fuori or r["m"].da_verificare) and not r["segn"])
    dati["conta"]["segnalate"] = sum(1 for r in righe if r["segn"])
    dati["conta"]["da_segnalare"] = sum(r["da_segnalare"] for r in righe)
    return dati


@login_required
@require_GET
def report_cmm(request, pk: int):
    """Un report CMM come protocollo: testata con l'esito, quote per gruppo del report con grafico di deviazione,
    pannello di dettaglio della quota scelta (andamento sugli ultimi 30 pezzi, Cpk); pezzo prima / dopo,
    confronti pronti e link all'anomalia."""
    report = get_object_or_404(ReportCMM, pk=pk)
    st = cmm.stato_analisi(report.pn)
    altri = [r for r in pagine_cmm.report_del_pezzo(report.pn, report.seriale) if r.pk != report.pk] if report.seriale else []
    # «Unisci altri programmi» (?u=<programma>, ripetuto): stesso pezzo, l'ultimo report valido di ogni programma scelto.
    unibili = pagine_cmm.programmi_del_pezzo(report, altri, request.GET.getlist("u"))
    uniti = [u for u in unibili if u["scelto"]]
    dati = _righe_protocollo(report, st)
    conta = dati["conta"]
    parti = [{"prog": report.programma_base, "r": report, "righe": dati["righe"], "conta": conta, "url_anomalia": dati["url_anomalia"]}]
    ripetute = 0
    if uniti:
        parti[0]["nome"] = pagine_cmm.etichette_programmi(
            report.pn, [report.programma_base, *(u["prog"] for u in unibili)])[report.programma_base]
        for u in uniti:
            p = _righe_protocollo(u["r"], st)
            parti.append({"prog": u["prog"], "nome": u["nome"], "r": u["r"], "righe": p["righe"], "conta": p["conta"],
                          "url_anomalia": p["url_anomalia"], "altro_op": u["altro_op"],
                          "senza": urlencode([("u", x["prog"]) for x in uniti if x is not u])})
        for i, p in enumerate(parti):
            for r in p["righe"]:
                r.update(prog=p["prog"], prog_nome=p["nome"])
                if i:
                    r["k"] = f"{p['r'].pk}-{r['m'].indice}"       # chiave unica nella pagina: l'indice si ripete fra i report
        ripetute = pagine_cmm.segna_ripetute([r for p in parti for r in p["righe"]])
        conta = {k: sum(p["conta"][k] for p in parti) for k in conta}
    filtro = request.GET.get("f", "")
    righe = [r for p in parti for r in p["righe"]]
    if filtro == "fuori":
        righe = [r for r in righe if r["m"].fuori or r["m"].da_verificare]
    elif filtro == "limite":
        righe = [r for r in righe if r["limite"] or r["m"].fuori]
    elif filtro == "da_segnalare":
        righe = [r for r in righe if r["da_segnalare"]]
    elif filtro == "segnalate":
        righe = [r for r in righe if r["segn"]]
    elif filtro == "cambiate":
        righe = [r for r in righe if r["delta"] is not None and r["m"].tol_sup != r["m"].tol_inf
                 and abs(r["delta"]) / (r["m"].tol_sup - r["m"].tol_inf) > pagine_cmm.SOGLIA_CAMBIO]
    else:
        filtro = ""
    op, url_anomalia = dati["op"], dati["url_anomalia"]
    tipi_id = json.dumps([[t, t] for t in sorted({r["idt"]["nome"] for r in righe if r["idt"]}, key=str.lower)])
    if not report.righe:
        esito = ("vuoto", "—")
    elif report.escluso:
        esito = ("escluso", "ESCLUSO")
    elif conta["fuori"]:
        esito = ("nok", "NOK")
    elif conta["verifica"]:
        esito = ("verifica", "DA VERIFICARE")
    else:
        esito = ("ok", "OK")
    tieni = {id(r) for r in righe}
    gruppi, pannello = [], []
    for p in parti:
        sue = [r for r in p["righe"] if id(r) in tieni]
        blocco = pagine_cmm.gruppi(sue)
        voci = pagine_cmm.pannello(sue, p["r"])
        if uniti:
            if blocco:
                blocco[0]["apre"] = True                          # primo gruppo del programma: titolo nell'elenco a sinistra
            for g in blocco:
                g.update(prog=p["prog"], prog_nome=p["nome"])
            for v in voci:                                        # ogni quota apre l'analisi e l'anomalia del suo report
                v.update(prog=p["nome"], anomalia=p["url_anomalia"], gestione=services.url_anomalie(p["r"].op) if p["r"].op else "",
                         andamento=f"{reverse('produzione:pn_quote')}?{urlencode({'pn': report.pn, 'prog': p['prog'], 'r': p['r'].pk})}")
        gruppi += blocco
        pannello += voci
    con = urlencode([("u", u["prog"]) for u in uniti])
    viste = services.viste(report.pn, "report", op=op or ordini_report.per_titolo(report.op), sn=report.seriale, report=report, prog=report.programma_base,
                           uniti=[u["prog"] for u in uniti])
    return render(request, "produzione/report_cmm.html", _ctx(
        request, "pn", viste=viste, report=report, righe=righe, gruppi=gruppi, esito=esito, unibili=unibili, parti=parti if uniti else [],
        ripetute=ripetute, con=con, tipi_prog=json.dumps([[p["nome"], p["nome"]] for p in parti]) if uniti else "",
        segnala=any(p["url_anomalia"] for p in parti), pannello=pannello, conta=conta, filtro=filtro, prima=dati["prima"],
        dopo=dati["dopo"], proposte=pagine_cmm.proposte(report), op=op, motivi=MOTIVI_ESCLUSIONE,
        url_anomalia=url_anomalia, tipi_id=tipi_id, st=st, url_gestione=services.url_anomalie(report.op) if report.op else "",
        altri=altri[:pagine_cmm.MAX_ALTRI_SN], altri_tot=len(altri),
    ))


@login_required
@require_GET
def report_confronta(request):
    """Da 2 a 6 report affiancati, quota per quota (``?r=<id>&r=<id>…``); ``formato=csv`` per Excel."""
    reports = pagine_cmm.report_da_confrontare(request.GET.getlist("r"))
    solo = request.GET.get("solo") == "1"
    if len(reports) < 2:
        messages.info(request, "Per confrontare servono almeno due report: spunta le righe nell'elenco e premi «Confronta».")
        if reports:
            return redirect("produzione:report_cmm", reports[0].pk)
        return redirect("produzione:pn_elenco")
    dati = pagine_cmm.confronta(reports, solo_cambiate=solo)
    if request.GET.get("formato") == "csv":
        import csv

        risposta = HttpResponse(content_type="text/csv; charset=utf-8")
        risposta["Content-Disposition"] = 'attachment; filename="confronto_report_cmm.csv"'
        risposta.write("﻿")
        w = csv.writer(risposta, delimiter=";")
        w.writerow(["Quota", "Nominale", "Limite inferiore", "Limite superiore"]
                   + [f"{r.seriale or r.file} {r.data:%d/%m/%Y}" if r.data else (r.seriale or r.file) for r in reports]
                   + ["Differenza ultimo-primo", "% tolleranza"])
        num = lambda v: "" if v is None else f"{v:.4f}".replace(".", ",")
        for riga in dati["righe"]:
            w.writerow([riga["nome"], num(riga["nominale"]), num(riga["lsl"]), num(riga["usl"])]
                       + [num(v["x"]) if v else "" for v in riga["valori"]]
                       + [num(riga["delta"]), "" if riga["delta_pct"] is None else riga["delta_pct"]])
        return risposta
    pn = reports[0].pn
    colori = ["#2563eb", "#0d9488", "#d97706", "#9333ea", "#db2777", "#4b5563"]
    colonne = [{"r": r, "colore": colori[i]} for i, r in enumerate(reports)]
    for riga in dati["righe"]:
        riga["celle"] = list(zip(riga["valori"], colori))
    ids = [r.pk for r in reports]
    stesso = len({pagine_cmm.chiave_seriale(r.seriale) for r in reports}) == 1
    viste = services.viste(pn, "extra", sn=reports[-1].seriale if stesso else "", prog=reports[-1].programma_base, extra=("Confronto", f"{len(ids)} report"))
    return render(request, "produzione/report_confronta.html", _ctx(
        request, "pn", viste=viste, pn=pn, colonne=colonne, righe=dati["righe"], totale=dati["totale"], cambiate=dati["cambiate"],
        solo=solo, proposte=pagine_cmm.proposte(reports[-1]), ids=ids, query_ids="&".join(f"r={i}" for i in ids),
        soglia=round(pagine_cmm.SOGLIA_CAMBIO * 100), massimo=pagine_cmm.MAX_CONFRONTO,
    ))


@login_required
@require_GET
def report_cmm_pdf(request, pk: int):
    """Il PDF dalla share, solo se sta sotto la cartella dei report."""
    report = get_object_or_404(ReportCMM, pk=pk)
    percorso = cmm.percorso_sicuro(report.percorso)
    if not percorso:
        if cmm.attivo() and not os.path.isdir(cmm.radice()):
            messages.error(request, "Il PDF non si apre: il portale non riesce a leggere la cartella dei report CMM "
                                    "(serve il permesso di lettura per l'utente del portale). L'analisi funziona lo stesso.")
        else:
            messages.error(request, "Il PDF non è più nella cartella dei report CMM (spostato o rinominato).")
        return redirect("produzione:report_cmm", report.pk)
    log_action(request, "produzione_report_cmm_pdf", "produzione", {"id": report.pk, "file": report.file})
    return FileResponse(open(percorso, "rb"), content_type="application/pdf", filename=report.file, as_attachment=False)


class DocumentoForm(forms.ModelForm):
    class Meta:
        model = DocumentoOP
        fields = ("tipo", "titolo", "revisione", "data", "percorso", "note")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        attuale = self.instance.tipo_id if self.instance.pk else None
        self.fields["tipo"].queryset = TipoDocumento.objects.filter(attivo=True) | TipoDocumento.objects.filter(pk=attuale)

    def clean_percorso(self):
        try:
            return normalizza_percorso(self.cleaned_data.get("percorso"))
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc


def _op_o_404(pk: int) -> dict:
    op = op_db.per_id(pk)
    if op is None:
        raise Http404
    return op


SEZIONI_OP = (("", "Pezzi"), ("quote", "Quote e segnalazioni"), ("report", "Report CMM"), ("documenti", "Documenti"), ("fai", "FAI"), ("programmi", "Programmi"))


def _render_scheda(request, op: dict, sezione: str, status: int = 200, **extra):
    """Scheda dell'OP a sezioni (``?sez=``): Pezzi (matrice pezzi × fasi e cronologia), Report CMM, Documenti,
    FAI e Programmi (questi due per chi vede i KICK-OFF)."""
    dati = services.scheda(request, op)
    storico = bool(op.get("da_report"))              # OP ricavato dai report: solo storico, niente documenti e anomalie
    sezioni = {k: n for k, n in SEZIONI_OP if not (storico and k in ("quote", "documenti"))}
    if sezione not in sezioni or (sezione in ("fai", "programmi") and not dati["vede_kickoff"]):
        sezione = ""
    if not sezione:
        dati["matrice"] = pagine_cmm.matrice_op(op["op"], {} if storico else op_db.anomalie_aperte_per_seriale(op))
        dati["cronologia"] = pagine_cmm.cronologia_op(op["op"], dati["documenti"])
    quadro = segnalazioni.quadro_op(op["op"], tutte=sezione == "quote")
    if sezione == "quote":
        dati.update(quadro=quadro, url_segnala=f"{reverse('apertura_segnalazione')}?{urlencode({'op_id': op['id']})}",
                    url_gestione=dati["url_anomalie"])
    dati["quote_da_segnalare"] = quadro["conta"]["da_segnalare"]
    conta = {"report": len(dati["report_cmm"]), "documenti": len(dati["documenti"]), "fai": len(dati["fai_pn"]),
             "programmi": len(dati["programmi"]), "quote": quadro["conta"]["da_segnalare"] or None}
    url = services.url_op(op)
    tab = [{"chiave": k, "nome": v, "n": conta.get(k), "url": f"{url}{'&' if '?' in url else '?'}sez={k}" if k else url}
           for k, v in sezioni.items() if k not in ("fai", "programmi") or dati["vede_kickoff"]]
    dati["viste"] = services.viste(normalize_part_number(op["pn"] or ""), "op", op=op)
    dati["url_nuova_anomalia"] = "" if storico else services.url_nuova_anomalia(op["id"])
    dati["storico"] = storico
    return render(request, "produzione/scheda.html", _ctx(request, "scheda", sezione=sezione, sezioni=tab, **dati, **extra),
                  status=status)


@require_GET
def api_quota_pannello(request):
    """Il riquadro di una quota per il pannello laterale (Gestione anomalie, scheda OP): gli stessi dati del dettaglio
    del protocollo. La quota si indica con report + indice, oppure con OP, S/N e quota (o nome della caratteristica)."""
    if not request.user.is_authenticated:
        return JsonResponse({"success": False, "error": "Sessione scaduta."}, status=401)
    if not request_has_permission_code(request, PERM_VIEW):
        return JsonResponse({"success": False, "error": "Permesso negato."}, status=403)
    g = request.GET
    misura = None
    if (g.get("r") or "").isdigit() and (g.get("i") or "").isdigit():
        from .models import MisuraCMM
        misura = MisuraCMM.objects.filter(report_id=int(g["r"]), indice=int(g["i"])).select_related("report").first()
    else:
        misura = segnalazioni.trova_misura((g.get("op") or "").strip()[:100], (g.get("sn") or "").strip()[:100],
                                           int(g["r"]) if (g.get("r") or "").isdigit() else None,
                                           (g.get("q") or "").strip()[:260], (g.get("nome") or "").strip()[:200])
    if misura is None:
        return JsonResponse({"success": False, "error": "Quota non trovata nei report CMM dell'OP."}, status=404)
    report = misura.report
    righe = [r for r in pagine_cmm.righe_report(report, stato=cmm.stato_analisi(report.pn))["righe"] if r["m"].pk == misura.pk]
    segnalate = segnalazioni.segnalate_del_report(report, [misura])
    for r in righe:
        r["segn"] = segnalate.get(misura.indice, [])
    quota = pagine_cmm.pannello(righe, report)[0]
    op = op_db.per_titolo(report.op) if report.op and op_db.disponibile() else None
    testa = {"pn": report.pn, "sn": report.seriale, "op": report.op, "programma": report.programma,
             "data": report.data.strftime("%d/%m/%Y") if report.data else "", "report": reverse("produzione:report_cmm", args=[report.pk])}
    # L'analisi interattiva della pagina della quota (filtri, zoom, note), da mostrare dentro il pannello.
    viva = f"{reverse('produzione:quota', args=[quota['pk']])}?{urlencode({'incorporata': 1, 'r': report.pk})}" if quota.get("pk") else ""
    return JsonResponse({"success": True, "quota": quota, "testa": testa, "opzioni": {
        "viva": viva,
        "quota": reverse("produzione:quota", args=[0]),
        "andamento": f"{reverse('produzione:pn_quote')}?{urlencode({'pn': report.pn, 'prog': report.programma_base, 'r': report.pk, 'q': righe[0]['id'].rpartition('|')[0], 'nom': f'{misura.nominale:.4f}'})}",
        "gestione": services.url_anomalie(report.op) if op else "",
    }})


@login_required
@require_GET
def op_quote(request):
    """Frammento: le quote fuori dell'OP (o di un solo pezzo), segnalate e da segnalare. Per il pannello laterale di
    Gestione anomalie; nella scheda dell'OP è la sezione «Quote fuori»."""
    titolo = (request.GET.get("op") or "").strip()[:100]
    op = op_db.per_titolo(titolo) if titolo and op_db.disponibile() else None
    if op is None:
        raise Http404
    anomalia = int(request.GET["anomalia"]) if (request.GET.get("anomalia") or "").isdigit() else None
    sn = (request.GET.get("sn") or "").strip()[:100]
    return render(request, "produzione/_quadro_quote.html", _ctx(
        request, "scheda", op=op, quadro=segnalazioni.quadro_op(op["op"], sn=sn, anomalia=anomalia), anomalia=anomalia, solo_sn=sn,
        pannello=True, url_segnala=f"{reverse('apertura_segnalazione')}?{urlencode({'op_id': op['id']})}",
        url_gestione=services.url_anomalie(op["op"]), url_scheda=f"{reverse('produzione:scheda', args=[op['id']])}?sez=quote"))


@login_required
@require_GET
def scheda(request, pk: int):
    op = _op_o_404(pk)
    modifica = None
    if (request.GET.get("documento") or "").isdigit():
        modifica = DocumentoOP.objects.filter(pk=int(request.GET["documento"]), op__iexact=op["op"]).first()
    form = DocumentoForm(instance=modifica) if modifica else DocumentoForm()
    apri = request.GET.get("aggiungi") == "1"
    sezione = "documenti" if (modifica or apri) else request.GET.get("sez", "")
    return _render_scheda(request, op, sezione, form=form, modifica=modifica, tipi=TipoDocumento.objects.filter(attivo=True),
                          apri_form=apri)


@login_required
@require_GET
def op_titolo(request):
    """La scheda di un OP dal titolo (``?op=OP/2026/123``): se è del portale porta alla sua, altrimenti lo storico
    ricavato dai report CMM."""
    op = ordini_report.trova((request.GET.get("op") or "").strip()[:100])
    if op is None:
        raise Http404
    if op["id"]:
        return redirect("produzione:scheda", pk=op["id"])
    return _render_scheda(request, op, request.GET.get("sez", ""))


@login_required
@require_POST
def documento(request, pk: int):
    """Nuovo documento dell'OP, o modifica di quello indicato in ``documento``."""
    _richiede(request, PERM_DOCUMENTI)
    op = _op_o_404(pk)
    istanza = None
    if (request.POST.get("documento") or "").isdigit():
        istanza = get_object_or_404(DocumentoOP, pk=int(request.POST["documento"]), op__iexact=op["op"])
    form = DocumentoForm(request.POST, instance=istanza)
    if not form.is_valid():
        return _render_scheda(request, op, "documenti", status=400, form=form, modifica=istanza,
                              tipi=TipoDocumento.objects.filter(attivo=True), apri_form=True)
    doc = form.save(commit=False)
    doc.op = op["op"]
    if istanza is None:
        doc.creato_da = request.user
    doc.save()
    log_action(request, "produzione_documento_salva", "produzione",
               {"id": doc.pk, "op": doc.op, "tipo": doc.tipo.etichetta, "nuovo": istanza is None})
    messages.success(request, f"{doc.tipo.etichetta} salvato.")
    return redirect(f"{reverse('produzione:scheda', args=[pk])}?sez=documenti")


@login_required
@require_POST
def documento_elimina(request, pk: int, doc_id: int):
    _richiede(request, PERM_DOCUMENTI)
    op = _op_o_404(pk)
    doc = get_object_or_404(DocumentoOP, pk=doc_id, op__iexact=op["op"])
    log_action(request, "produzione_documento_elimina", "produzione",
               {"id": doc.pk, "op": doc.op, "tipo": doc.tipo.etichetta, "titolo": doc.titolo})
    doc.delete()
    messages.success(request, "Documento eliminato.")
    return redirect(f"{reverse('produzione:scheda', args=[pk])}?sez=documenti")


@login_required
def impostazioni(request):
    _richiede(request, PERM_IMPOSTAZIONI)
    if request.method == "POST":
        azione = request.POST.get("azione")
        etichetta = (request.POST.get("etichetta") or "").strip()[:80]
        descrizione = (request.POST.get("descrizione") or "").strip()[:255]
        ordine = int(request.POST["ordine"]) if (request.POST.get("ordine") or "").isdigit() else 100
        if azione == "nuovo":
            if not etichetta:
                messages.error(request, "Scrivi il nome del tipo.")
            elif TipoDocumento.objects.filter(etichetta__iexact=etichetta).exists():
                messages.error(request, f"Il tipo «{etichetta}» c'è già.")
            else:
                TipoDocumento.objects.create(etichetta=etichetta, descrizione=descrizione, ordine=ordine)
                messages.success(request, f"Tipo «{etichetta}» aggiunto.")
        elif azione == "finestra":
            leggi = lambda k: int(request.POST[k]) if (request.POST.get(k) or "").isdigit() else None  # noqa: E731
            if cmm.imposta_calcolo(leggi("finestra"), leggi("giorni_attivo")):
                messages.success(request, "Impostazioni salvate: le pagine mostrano i numeri di prima con «In aggiornamento» "
                                          "finché il giro dei report non li ricalcola.")
        elif azione == "avvisi":
            imp = ImpostazioniQuoteCMM.attuali()
            imp.avvisa_fuori = request.POST.get("avvisa_fuori") == "1"
            imp.save()
            from django.contrib.auth import get_user_model

            ids = [int(x) for x in request.POST.getlist("destinatari") if x.isdigit()]
            imp.destinatari.set(get_user_model().objects.filter(pk__in=ids))
            messages.success(request, "Avvisi delle quote CMM salvati.")
        elif azione == "salva" and (request.POST.get("id") or "").isdigit():
            tipo = get_object_or_404(TipoDocumento, pk=int(request.POST["id"]))
            if etichetta and not TipoDocumento.objects.filter(etichetta__iexact=etichetta).exclude(pk=tipo.pk).exists():
                tipo.etichetta = etichetta
            tipo.descrizione, tipo.ordine = descrizione, ordine
            tipo.attivo = request.POST.get("attivo") == "1"
            tipo.save()
            messages.success(request, f"Tipo «{tipo.etichetta}» salvato.")
        log_action(request, "produzione_impostazioni", "produzione", {"azione": azione, "etichetta": etichetta})
        return redirect("produzione:impostazioni")
    from core.persone_tendine import etichetta_utente, ordina_persone, utenti_in_forza

    imp = ImpostazioniQuoteCMM.attuali()
    scelti = set(imp.destinatari.values_list("id", flat=True))
    persone = [{"id": u.pk, "nome": etichetta_utente(u), "scelto": u.pk in scelti}
               for u in ordina_persone(utenti_in_forza(), etichetta_utente)]
    return render(request, "produzione/impostazioni.html", _ctx(
        request, "impostazioni", tipi=TipoDocumento.objects.all(), avvisi=imp, persone=persone, finestre=imp._meta.get_field("finestra").choices,
        scelte_attivo=imp._meta.get_field("giorni_attivo").choices,
    ))


@require_POST
def op_nuovo(request):
    """Crea un OP dal pannello laterale: risponde sempre in JSON."""
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "error": "Autenticazione richiesta."}, status=401)
    if not nuovo_op.puo_creare(request):
        return JsonResponse({"ok": False, "error": "Non hai il permesso di creare OP."}, status=403)
    op, errori = nuovo_op.crea(request, request.POST)
    if errori:
        return JsonResponse({"ok": False, "errori": errori, "error": errori.get("__all__", "")}, status=400)
    log_action(request, "produzione_op_crea", "produzione", {"op": op["op"], "id": op["id"]})
    return JsonResponse({"ok": True, "op": op})


@login_required
@require_GET
def guida(request):
    if (request.GET.get("formato") or "") == "pdf":
        from core.guida_pdf import render_guida_pdf

        contenuto = render_guida_pdf(
            titolo=guida_mod.TITOLO, sottotitolo=guida_mod.SOTTOTITOLO, sezioni=guida_mod.SEZIONI,
            generato_da=request.user.get_username(), generato_il=timezone.localdate().strftime("%d-%m-%Y"),
        )
        resp = HttpResponse(contenuto, content_type="application/pdf")
        resp["Content-Disposition"] = 'attachment; filename="Guida_Controllo_dimensionale.pdf"'
        return resp
    return render(request, "produzione/guida.html", _ctx(
        request, "guida", sezioni=guida_mod.SEZIONI, titolo=guida_mod.TITOLO, sottotitolo=guida_mod.SOTTOTITOLO,
    ))


@login_required
@require_GET
def pezzo(request):
    """Pagina del pezzo (``?pn=&sn=``): esito, matrice quote × report (% di tolleranza, deviazione o valore), report,
    storia e pezzi dello stesso OP; ``formato=pdf``."""
    pn = normalize_part_number(request.GET.get("pn") or "")
    sn = (request.GET.get("sn") or "").strip()
    dati = pagine_cmm.pezzo(pn, sn, request.GET.get("solo", "")) if pn and sn else None
    if dati is None:
        raise Http404("Nessun report CMM per questo pezzo.")
    if request.GET.get("formato") == "pdf":
        from . import pdf_pezzo

        contenuto = pdf_pezzo.genera(dati, request.user.get_full_name() or request.user.get_username())
        log_action(request, "produzione_pezzo_pdf", "produzione", {"pn": pn, "sn": dati["sn"]})
        resp = HttpResponse(contenuto, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="Scheda_pezzo_{pn}_{dati["sn"]}.pdf"'
        return resp
    for riga in dati["righe"]:
        riga["celle"] = list(zip(riga["valori"], dati["intestazioni_fasi"]))
    op = op_db.per_titolo(dati["ultimo"].op) if dati["ultimo"].op and op_db.disponibile() else None
    url_anomalia = ""
    if op:
        url_anomalia = f"{reverse('apertura_segnalazione')}?{urlencode({'op_id': op['id'], 'report_cmm': dati['ultimo'].pk})}"
    return render(request, "produzione/pezzo.html", _ctx(
        request, "pn", op=op, url_anomalia=url_anomalia, url_pn=services.url_pn(pn),
        viste=services.viste(pn, "pezzo", op=op or ordini_report.per_titolo(dati["ultimo"].op), sn=dati["sn"], report=dati["ultimo"], prog=dati["ultimo"].programma_base),
        query_base=urlencode({"pn": pn, "sn": dati["sn"]}), ids_confronto="&".join(f"r={c.pk}" for c in dati["colonne"][-6:]),
        **dati))


# ── Disegno ballonato (anteprima): scheda «Disegno» di Analisi quote ─────────────────────────────────────────

def _disegno_o_errore(request, pn: str):
    from . import disegni_ballon as db
    from .models import DisegnoBallonato

    if not db.attivo():
        return None, _json_err("La cartella dei disegni non è impostata (PRODUZIONE_DISEGNI_ROOT).", 404)
    d = DisegnoBallonato.objects.filter(pn=pn).first()
    if d is None or not d.letto_il:
        d = db.leggi(pn, request.user)
    return d, None


@require_GET
def api_disegno(request):
    """Stato del disegno ballonato del P/N: pagine, numeri CMM richiesti e posizioni. Risponde sempre in JSON.

    Chi non prepara i disegni vede le pagine solo quando ogni numero è sistemato (niente disegni a metà)."""
    from tasks.identity import normalize_part_number

    from . import disegni_ballon as db

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    if not pn:
        return _json_err("Serve il P/N.")
    d, err = _disegno_o_errore(request, pn)
    if err:
        return err
    puo = request_has_permission_code(request, PERM_QUOTE)
    numero = db.normalizza_numero(request.GET.get("proposte") or "")
    if numero:
        return JsonResponse({"ok": True, "proposte": db.proposte(d, numero) if puo else []})
    st = db.stato(pn)
    st["puo_preparare"] = puo          # può correggere un ballon (spostarlo o toglierlo); nessun passo obbligato
    return JsonResponse(st)


@require_GET
def api_disegno_pagina(request):
    """Immagine PNG di una pagina del disegno ballonato (dalla share, mai salvata altrove)."""
    from tasks.identity import normalize_part_number

    from . import disegni_ballon as db

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    d, err = _disegno_o_errore(request, pn)
    if err:
        return err
    try:
        pagina = int(request.GET.get("p") or 0)
    except ValueError:
        return _json_err("Pagina non valida.")
    if not d.percorso or not 0 <= pagina < len(d.pagine):
        return _json_err("Pagina non trovata.", 404)
    try:
        png = db.immagine_pagina(d, pagina)
    except Exception as exc:
        logger.warning("Disegno %s pagina %s non leggibile: %s", pn, pagina, exc)
        return _json_err("Il disegno non si legge dalla cartella dei disegni.", 502)
    risposta = HttpResponse(png, content_type="image/png")
    risposta["Cache-Control"] = "private, max-age=600"
    return risposta


def _programma_3d(request):
    """(pn, prog, cartella del programma CALYPSO) oppure (…, risposta d'errore JSON)."""
    from tasks.identity import normalize_part_number

    from . import calypso_3d

    if not request.user.is_authenticated:
        return None, None, None, _json_err("Autenticazione richiesta.", 401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    prog = (request.GET.get("prog") or "").strip()
    if not pn or not prog:
        return pn, prog, None, _json_err("Servono P/N e programma.")
    try:
        cartella = calypso_3d.cartella_programma(pn, prog)
    except OSError as exc:
        logger.warning("Programma CALYPSO %s %s non raggiungibile: %s", pn, prog, exc)
        return pn, prog, None, _json_err("La cartella Collaudo non è raggiungibile.", 502)
    if not cartella:
        return pn, prog, None, JsonResponse({"ok": False, "vuoto": True, "error": "Nella cartella Collaudo del P/N non c'è un programma CALYPSO con il nome scritto nel report."})
    return pn, prog, cartella, None


def _info_lavoro(rec) -> dict | None:
    if rec is None:
        return None
    from django.utils import timezone

    def quando(d):
        return timezone.localtime(d).strftime("%d/%m/%Y %H:%M") if d else ""
    trascorsi = int((timezone.now() - (rec.iniziato_il if rec.stato == "corso" else rec.richiesto_il)).total_seconds()) \
        if rec.stato in ("coda", "corso") and (rec.iniziato_il or rec.richiesto_il) else 0
    return {"stato": rec.stato, "stato_testo": rec.get_stato_display(), "motivo": rec.motivo, "finito": quando(rec.finito_il),
            "secondi": rec.secondi, "triangoli": rec.triangoli, "mostrati": rec.mostrati, "byte": rec.byte_modello,
            "errore": rec.errore, "trascorsi": max(trascorsi, 0)}


def _modello3d_pn(request):
    """3D del P/N (``prog=*`` o ``*<programma>``): le quote di tutti i programmi che stanno sullo stesso modello. Si
    apre sul modello dell'ultimo report; ``*<programma>`` = il modello di quel programma. ``mesh_prog`` è il programma
    da chiedere ad ``api_modello3d_mesh``."""
    from tasks.identity import normalize_part_number

    from . import calypso_3d

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    pn = normalize_part_number(request.GET.get("pn") or "")
    if not pn:
        return _json_err("Serve il P/N.")
    chiesto = (request.GET.get("prog") or "*")[1:].strip()
    try:
        esito = calypso_3d.modelli_del_pn(pn, [p["programma_base"] for p in cmm.programmi_del_pn(pn) if p["programma_base"]],
                                          subito=request.GET.get("subito") == "1")
        modelli = esito["modelli"]
        if not modelli:
            if esito["attesa"]:
                return JsonResponse({"ok": False, "in_corso": True, "pn": pn, "lavoro": _info_lavoro(calypso_3d.lavoro(pn, esito["attesa"][0]))})
            return JsonResponse({"ok": False, "vuoto": True, "error": f"Il modello non si prepara: {esito['errore']}" if esito["errore"]
                                 else "Nella cartella Collaudo del P/N non c'è un programma CALYPSO con il nome scritto nei report."})
        g = next((x for x in modelli if chiesto in x["progs"]), modelli[0])
        versione = calypso_3d.versione(g["lavoro"].cartella)
    except (OSError, ValueError) as exc:
        logger.warning("Modello 3D del P/N %s non leggibile: %s", pn, exc)
        return _json_err("La cartella Collaudo non è raggiungibile.", 502)

    def ultimo(x):
        u = x["ultimo"]
        return {**u, "data": f"{u['data']:%d/%m/%Y}", "del_pn": x["del_pn"]} if u else None
    return JsonResponse({
        "ok": True, "pn": pn, "programma": " + ".join(g["progs"]), "scelto": g["progs"][0], "mesh_prog": g["lavoro"].programma,
        "triangoli": g["triangoli"], "schema": g["schema"], "caratteristiche": g["car"], "versione": versione,
        "lavoro": _info_lavoro(g["lavoro"]), "puo_ricalcolare": request_has_permission_code(request, PERM_QUOTE), "in_preparazione": esito["attesa"],
        "modelli": [{"progs": x["progs"], "schema": x["schema"], "posizionate": sum(1 for c in x["car"] if c["pos"]), "ultimo": ultimo(x)} for x in modelli]})


@require_GET
def api_modello3d(request):
    """Caratteristiche del programma CALYPSO con la posizione verificata sul modello 3D (anteprima). Se non sono
    pronte: modello piccolo = si preparano subito; grande = lavoro in background e risposta «in_corso»."""
    from . import calypso_3d

    if (request.GET.get("prog") or "").startswith("*"):
        return _modello3d_pn(request)
    pn, prog, cartella, err = _programma_3d(request)
    if err:
        return err
    puo = request_has_permission_code(request, PERM_QUOTE)
    try:
        dati = calypso_3d.gia_calcolate(cartella)
        rec = calypso_3d.lavoro(pn, prog)
        if dati is None:
            subito = request.GET.get("subito") == "1"
            if not subito and not calypso_3d.piccolo(cartella):
                if not calypso_3d.attivo_ora(rec):
                    if rec and rec.stato == "errore" and rec.chiave == calypso_3d._chiave(cartella)[:600]:
                        return JsonResponse({"ok": False, "error": f"Il modello non si prepara: {rec.errore}", "lavoro": _info_lavoro(rec), "puo_ricalcolare": puo})
                    calypso_3d.accoda(pn, prog, motivo="apertura")
                    rec = calypso_3d.lavoro(pn, prog)
                return JsonResponse({"ok": False, "in_corso": True, "pn": pn, "prog": prog, "lavoro": _info_lavoro(rec)})
            calypso_3d.prepara(pn, prog)
            rec = calypso_3d.lavoro(pn, prog)
            dati = calypso_3d.gia_calcolate(cartella)
            if dati is None:
                return _json_err(f"Il programma CALYPSO non si legge: {rec.errore if rec else ''}", 502)
    except (OSError, ValueError) as exc:
        logger.warning("Modello 3D %s %s non leggibile: %s", pn, prog, exc)
        return _json_err(f"Il programma CALYPSO non si legge: {exc}", 502)
    return JsonResponse({"ok": True, "pn": pn, "prog": prog, **dati, "versione": calypso_3d.versione(cartella),
                         "lavoro": _info_lavoro(rec), "puo_ricalcolare": puo})


@require_GET
def api_modello3d_mesh(request):
    """Il modello compresso per il browser (formato «M3D3» con gzip, file nella cartella privata del server,
    rifatto se il programma cambia). ETag: il browser lo riusa finché il programma non cambia."""
    import gzip

    from django.http import FileResponse, HttpResponseNotModified

    from . import calypso_3d

    pn, prog, cartella, err = _programma_3d(request)
    if err:
        return err if err.status_code != 200 else _json_err("Modello non trovato.", 404)
    try:
        f, _n = calypso_3d.file_modello(cartella)
    except (OSError, ValueError) as exc:
        logger.warning("Modello 3D %s %s non leggibile: %s", pn, prog, exc)
        return _json_err("Il modello del programma CALYPSO non si legge.", 502)
    etag = '"%s"' % os.path.basename(f).split(".")[0]
    if request.headers.get("If-None-Match") == etag:
        risposta = HttpResponseNotModified()
    elif "gzip" in request.headers.get("Accept-Encoding", ""):
        risposta = FileResponse(open(f, "rb"), content_type="application/octet-stream")
        risposta["Content-Encoding"] = "gzip"
    else:
        with gzip.open(f, "rb") as g:
            risposta = HttpResponse(g.read(), content_type="application/octet-stream")
    risposta["ETag"] = etag
    risposta["Cache-Control"] = "private, max-age=604800"
    risposta["Vary"] = "Accept-Encoding"
    return risposta


@login_required
@require_GET
def modello3d_segnala(request):
    """«Segnala anomalia» dalla scheda di un elemento del 3D: apre l'apertura della segnalazione sull'OP del report
    scelto con le quote dell'elemento già spuntate (``?op_id=…&quote=<report>:<indice>,…``, come Controllo
    dimensionale). Senza OP nell'elenco degli ordini, porta al report."""
    from .models import MisuraCMM

    report = get_object_or_404(ReportCMM, pk=request.GET.get("report") if (request.GET.get("report") or "").isdigit() else 0)
    indici = []
    for qid in (request.GET.get("q") or "").split("~")[:50]:
        i = (MisuraCMM.objects.filter(quote_revisioni.filtro_misure(report.pn, report.programma_base, qid), report=report)
             .values_list("indice", flat=True).first())
        if i is not None and i not in indici:
            indici.append(i)
    op = op_db.per_titolo(report.op) if report.op and op_db.disponibile() else None
    if not op:
        messages.warning(request, f"L'OP «{report.op or '—'}» del pezzo non è in Gestione anomalie: crealo da «OP › Nuovo OP», poi segnala.")
        return redirect("produzione:report_cmm", pk=report.pk)
    q = {"op_id": op["id"]}
    if indici:
        q["quote"] = ",".join(f"{report.pk}:{i}" for i in indici)
    return redirect(f"{reverse('apertura_segnalazione')}?{urlencode(q)}")


@require_POST
def api_modello3d_ricalcola(request):
    """Chi gestisce le quote CMM rifà il 3D di un P/N e programma (dopo una modifica al programma CALYPSO)."""
    from tasks.identity import normalize_part_number

    from . import calypso_3d

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    if not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Serve il permesso «Gestire le quote CMM».", 403)
    corpo = _json_corpo(request)
    pn, prog = normalize_part_number(corpo.get("pn") or ""), str(corpo.get("prog") or "").strip()
    if not pn or not prog:
        return _json_err("Servono P/N e programma.")
    accodato = calypso_3d.accoda(pn, prog, motivo="a mano", forza=True)
    log_action(request, "produzione_modello3d_ricalcola", "produzione", {"pn": pn, "prog": prog, "accodato": accodato})
    return JsonResponse({"ok": True, "accodato": accodato, "lavoro": _info_lavoro(calypso_3d.lavoro(pn, prog))})


@login_required
@require_POST
def modelli3d_prepara(request):
    """Cruscotto Quote CMM: accoda il 3D dei programmi con report recenti che non l'hanno ancora pronto."""
    from . import calypso_3d

    _richiede(request, PERM_QUOTE)
    n = calypso_3d.prepara_recenti(quanti=50)
    log_action(request, "produzione_modelli3d_prepara", "produzione", {"accodati": n})
    messages.success(request, f"Modelli 3D accodati: {n}." if n else "Nessun modello 3D da preparare: sono già pronti o in coda.")
    return redirect(reverse("produzione:pn_elenco") + "?v=modelli3d")


@require_POST
def api_disegno_azione(request):
    """Chi gestisce le quote CMM prepara il disegno: mette, segna «non è sul disegno», toglie, rilegge, riverifica."""
    from tasks.identity import normalize_part_number

    from . import disegni_ballon as db

    if not request.user.is_authenticated:
        return _json_err("Autenticazione richiesta.", 401)
    if not request_has_permission_code(request, PERM_QUOTE):
        return _json_err("Serve il permesso «Gestire le quote CMM».", 403)
    corpo = _json_corpo(request)
    pn = normalize_part_number(corpo.get("pn") or "")
    azione = str(corpo.get("azione") or "")
    if not pn:
        return _json_err("Serve il P/N.")
    d, err = _disegno_o_errore(request, pn)
    if err:
        return err
    if azione == "rileggi":
        d = db.leggi(pn, request.user)
        log_action(request, "produzione_disegno_rileggi", "produzione", {"pn": pn, "file": os.path.basename(d.percorso)})
        return JsonResponse({"ok": True, "esito": "letto", "errore": d.errore})
    if azione == "cerca":
        if d.tipo != d.Tipo.IMMAGINE:
            return _json_err("La ricerca con l'AI serve solo per i disegni scansionati.")
        if not db.accoda_ricerca(d, subito=True):
            return _json_err("AI interna non impostata: la ricerca non può partire.")
        log_action(request, "produzione_disegno_cerca", "produzione", {"pn": pn})
        return JsonResponse({"ok": True, "esito": "in coda"})
    if azione == "riverifica":
        esito = db.riverifica(d, request.user)
        log_action(request, "produzione_disegno_riverifica", "produzione", {"pn": pn, **esito})
        return JsonResponse({"ok": True, "esito": "riverificato", **esito})
    numero = db.normalizza_numero(str(corpo.get("numero") or ""))
    if not numero or numero not in db.numeri_cmm(pn):
        return _json_err("Il numero non è fra quelli delle quote CMM in uso di questo P/N.")
    if not d.percorso:
        return _json_err(d.errore or "Disegno non trovato.", 404)
    if azione == "metti":
        try:
            esito = db.metti(d, numero, int(corpo.get("pagina") or 0), float(corpo.get("x")), float(corpo.get("y")),
                             request.user, conferma_diversa=bool(corpo.get("conferma")))
        except (TypeError, ValueError) as exc:
            return _json_err(str(exc) or "Punto non valido.")
        if esito["esito"] != "chiedi":
            log_action(request, "produzione_disegno_ballon", "produzione",
                       {"pn": pn, "numero": numero, "pagina": corpo.get("pagina"), "esito": esito["esito"], "lettura_ai": esito["lettura_ai"]})
        return JsonResponse({"ok": True, **esito})
    if azione == "assente":
        db.non_sul_disegno(d, numero, request.user)
        log_action(request, "produzione_disegno_ballon", "produzione", {"pn": pn, "numero": numero, "esito": "non sul disegno"})
        return JsonResponse({"ok": True, "esito": "assente"})
    if azione == "togli":
        db.togli(d, numero, request.user)
        log_action(request, "produzione_disegno_ballon", "produzione", {"pn": pn, "numero": numero, "esito": "tolto"})
        return JsonResponse({"ok": True, "esito": "tolto"})
    return _json_err("Azione sconosciuta.")
