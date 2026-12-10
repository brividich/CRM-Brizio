"""Viste del modulo SMO (``/smo/``): Da gestire, elenco, report, scheda, azioni, PDF, impostazioni, guida.

Il cancello di pagina è l'ACL (``acl_bootstrap``); qui si ripete il controllo di ogni azione con
``services.azioni_possibili``, la stessa funzione che decide quali pulsanti mostrare.
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.paginazione import pagina_elenco

from .simboli import SIMBOLI
from . import guida as guida_mod
from . import programmi
from . import report as rep
from . import services as sv
from .forms import ImpostazioniForm, SmoForm
from .models import SchedaModifica as SMO, SmoAllegato, SmoEvento, SmoImpostazioni

logger = logging.getLogger(__name__)
S = SMO.Stato

ESTENSIONI_ALLEGATI = {".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".xls", ".docx", ".doc", ".txt", ".csv", ".zip", ".mp4"}
MAX_ALLEGATO = 20 * 1024 * 1024


def _ctx(request, corrente: str, **extra) -> dict:
    p = sv.permessi(request)
    return {"page_title": "SMO", "smo_corrente": corrente, "perm": p,
            "n_da_gestire": sv.conteggio_da_gestire(request), "simboli": SIMBOLI, **extra}


# ── Da gestire ──────────────────────────────────────────────────────────────

@login_required
@require_GET
def da_gestire(request):
    sezioni = sv.coda(request)
    oggi = timezone.localdate()
    tutte = [s for sez in sezioni if sez["chiave"] != "emesse" for s in sez["righe"]]
    riquadri = {
        "totale": len({s.pk for s in tutte}),
        "urgenti": len({s.pk for s in tutte if s.urgente}),
        "scadute": len({s.pk for s in tutte if s.scadenza and s.scadenza < oggi and s.stato != S.BOZZA}),
        "respinte": len({s.pk for s in tutte if s.n_respinte and s.stato == S.DA_ESEGUIRE}),
    }
    return render(request, "smo/da_gestire.html", _ctx(
        request, "da_gestire", sezioni=sezioni, riquadri=riquadri, oggi=oggi,
        nessun_ruolo=not (sv.permessi(request).esegue or sv.permessi(request).verifica or sv.permessi(request).redige),
    ))


# ── Elenco ──────────────────────────────────────────────────────────────────

FILTRI_STATO = [("aperte", "Aperte"), ("BOZZA", "Bozza"), ("DA_ESEGUIRE", "Da eseguire"),
                ("DA_VERIFICARE", "Da verificare"), ("CHIUSA", "Chiuse"), ("ANNULLATA", "Annullate"), ("tutte", "Tutte")]


def _filtra(request):
    from . import persone

    g = request.GET
    qs = SMO.objects.select_related("redattore", "esecutore", "eseguita_da", "verificata_da", "nc").prefetch_related("programmi")
    f = {k: (g.get(k) or "").strip() for k in ("q", "stato", "origine", "tipo", "priorita", "esecutore", "da", "a",
                                                "scadute", "pn", "nc", "persona")}
    if not f["stato"]:
        f["stato"] = "tutte" if f["q"] or f["persona"] else "aperte"   # chi cerca un testo lo cerca anche nelle chiuse
    if f["stato"] == "aperte":
        qs = qs.filter(stato__in=SMO.STATI_APERTI)
    elif f["stato"] in S.values:
        qs = qs.filter(stato=f["stato"])
    if f["q"]:
        import re

        q = f["q"]
        cond = (Q(numero__icontains=q) | Q(pn__icontains=q) | Q(denominazione__icontains=q) | programmi.q_programma(q)
                | Q(descrizione__icontains=q) | Q(motivazione__icontains=q) | Q(op_titolo__icontains=q)
                | Q(macchina__icontains=q) | persone.q_persona(q))
        m = re.fullmatch(r"(?i)an-?0*(\d+)", q)
        if m:   # codice di un'anomalia (AN-00042): le SMO nate da lei
            from .models import SmoAnomalia

            cond |= Q(pk__in=SmoAnomalia.objects.filter(anomalia_id=int(m.group(1))).values("smo_id"))
        qs = qs.filter(cond)
    if f["persona"]:   # redattore, esecutore o CQU: nome trascritto dalla carta o firma nel portale
        qs = qs.filter(persone.q_persona(f["persona"]))
    if f["pn"]:
        qs = qs.filter(pn=f["pn"])
    if f["origine"] in SMO.Origine.values:
        qs = qs.filter(origine=f["origine"])
    if f["tipo"] in ("attrezzatura", "programma", "ciclo"):
        qs = qs.filter(**{f"mod_{f['tipo']}": True})
    if f["priorita"] in SMO.Priorita.values:
        qs = qs.filter(priorita=f["priorita"])
    if f["esecutore"].isdigit():
        qs = qs.filter(Q(esecutore_id=int(f["esecutore"])) | Q(eseguita_da_id=int(f["esecutore"])))
    if f["da"]:
        qs = qs.filter(emessa_il__date__gte=f["da"])
    if f["a"]:
        qs = qs.filter(emessa_il__date__lte=f["a"])
    if f["scadute"]:
        qs = qs.filter(stato__in=(S.DA_ESEGUIRE, S.DA_VERIFICARE), scadenza__lt=timezone.localdate())
    if f["nc"].isdigit():
        qs = qs.filter(nc_id=int(f["nc"]))
    return qs.order_by("-anno", "-progressivo"), f


def _etichetta_filtri(f) -> str:
    parti = [dict(FILTRI_STATO).get(f["stato"], f["stato"])]
    if f["q"]:
        parti.append(f"ricerca «{f['q']}»")
    if f["persona"]:
        parti.append(f"firmate da «{f['persona']}» (redattore, esecutore o CQU)")
    if f["origine"]:
        parti.append(dict(SMO.Origine.choices).get(f["origine"], ""))
    if f["tipo"]:
        parti.append(f"tipologia {f['tipo']}")
    if f["priorita"]:
        parti.append(f["priorita"].lower())
    if f["da"] or f["a"]:
        parti.append(f"emesse dal {f['da'] or '…'} al {f['a'] or '…'}")
    if f["scadute"]:
        parti.append("solo scadute")
    return " · ".join(p for p in parti if p)


def _query_senza(request, *chiavi) -> str:
    q = request.GET.copy()
    for k in chiavi:
        q.pop(k, None)
    return q.urlencode()


@login_required
@require_GET
def elenco(request):
    qs, f = _filtra(request)
    formato = request.GET.get("formato")
    if formato in ("xlsx", "pdf"):
        righe = [rep.riga_export(s) for s in qs[:5000]]
        nome = f"SMO_{timezone.localdate():%Y%m%d}"
        if formato == "xlsx":
            from core.excel_export import make_xlsx_response

            return make_xlsx_response(filename=f"{nome}.xlsx", columns=rep.COLONNE_EXPORT, rows=righe, sheet_title="SMO",
                                      title="Schede modifica lavorazione (SMO)", filters_label=_etichetta_filtri(f))
        from core.table_pdf import render_table_pdf

        colonne = ["N° SMO", "Stato", "P/N", "Tipologia", "Descrizione", "Redattore", "Esecutore", "Scadenza", "Eseguita il"]
        idx = [rep.COLONNE_EXPORT.index(c) for c in colonne]
        pdf = render_table_pdf(title="Schede modifica lavorazione (SMO)", subtitle=_etichetta_filtri(f),
                               headers=colonne, rows=[[r[i] for i in idx] for r in righe])
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return resp
    pagina = pagina_elenco(request, qs)
    try:
        from .anomalie_link import segna

        segna(pagina.object_list)
    except Exception:
        logger.warning("SMO: anomalie di origine non lette per l'elenco", exc_info=True)
    esecutori = get_user_model().objects.filter(
        pk__in=SMO.objects.exclude(esecutore=None).values("esecutore")).order_by("last_name", "first_name")
    return render(request, "smo/elenco.html", _ctx(
        request, "elenco", pagina=pagina, f=f, totale=pagina.paginator.count, filtri_stato=FILTRI_STATO,
        origini=SMO.Origine.choices, priorita=SMO.Priorita.choices, esecutori=esecutori, oggi=timezone.localdate(),
        query=_query_senza(request, "page", "formato"), etichetta=_etichetta_filtri(f),
    ))


# ── Report ──────────────────────────────────────────────────────────────────

@login_required
@require_GET
def report(request):
    da, a = rep.periodo_da_richiesta(request.GET)
    formato = request.GET.get("formato")
    if formato == "xlsx":
        from core.excel_export import make_xlsx_response

        righe = [rep.riga_export(s) for s in rep.emesse(da, a).select_related(
            "redattore", "esecutore", "eseguita_da", "verificata_da", "nc").order_by("anno", "progressivo")]
        return make_xlsx_response(filename=f"SMO_report_{da:%Y%m%d}_{a:%Y%m%d}.xlsx", columns=rep.COLONNE_EXPORT,
                                  rows=righe, sheet_title="SMO emesse", title="Report SMO",
                                  filters_label=f"SMO emesse dal {da:%d/%m/%Y} al {a:%d/%m/%Y}")
    dati = rep.riepilogo(da, a)
    if formato == "pdf":
        return _report_pdf(dati)
    barre = [("Per origine", dati["per_origine"], "origine"), ("Per tipologia", dati["per_tipologia"], "tipo"),
             ("P/N con più SMO", dati["per_pn"], "pn"), ("Macchine con più SMO", dati["per_macchina"], "q")]
    return render(request, "smo/report.html", _ctx(request, "report", d=dati, barre=barre))


def _report_pdf(d: dict) -> HttpResponse:
    from io import BytesIO

    from reportlab.platypus import Spacer

    from core.pdf import PdfTheme, build_styles, data_table, header_footer_callback, make_document, section_heading

    theme = PdfTheme.from_branding()
    st = build_styles(theme)
    buf = BytesIO()
    doc = make_document(buf, title="Report SMO")
    periodo = f"SMO emesse dal {d['da']:%d/%m/%Y} al {d['a']:%d/%m/%Y}"
    fmt = lambda v, suf="": "—" if v is None else f"{v}{suf}"  # noqa: E731

    def tab(intestazione, righe):
        return data_table([intestazione] + [[str(c) for c in r] for r in righe], theme)

    el = section_heading("Numeri del periodo", theme, st)
    el.append(tab(["Indicatore", "Valore"], [
        ["Emesse nel periodo", d["emesse"]], ["di cui annullate", d["annullate"]], ["Chiuse nel periodo", d["chiuse"]],
        ["Aperte adesso (da eseguire / da verificare)", f"{d['aperte']} ({d['da_eseguire']} / {d['da_verificare']})"],
        ["Scadute adesso", d["scadute"]], ["Urgenti aperte", d["urgenti"]],
        ["Giorni medi emissione → esecuzione", fmt(d["gg_esecuzione"])],
        ["Giorni medi esecuzione → verifica CQU", fmt(d["gg_verifica"])],
        ["Giorni medi emissione → chiusura", fmt(d["gg_totale"])],
        ["Eseguite entro la scadenza (chiuse nel periodo)", fmt(d["pct_in_tempo"], "%")],
        ["Respinte almeno una volta dal CQU", fmt(d["pct_respinte"], "%")],
        ["Nate da una NC / da una quota CMM", f"{d['da_nc']} / {d['da_cmm']}"],
    ]))
    for titolo, righe in (("Per origine", d["per_origine"]), ("Per tipologia", d["per_tipologia"]),
                          ("P/N con più SMO", d["per_pn"]), ("Macchine con più SMO", d["per_macchina"])):
        el += [Spacer(1, 8)] + section_heading(titolo, theme, st)
        el.append(tab(["Voce", "SMO", "%"], [[r["etichetta"], r["n"], f"{r['pct']}%"] for r in righe] or [["—", 0, ""]]))
    el += [Spacer(1, 8)] + section_heading("Esecutori (SMO chiuse nel periodo)", theme, st)
    el.append(tab(["Esecutore", "Chiuse", "Giorni medi per eseguire", "Respinte", "Entro scadenza"],
                  [[r["nome"], r["n"], fmt(r["gg_esecuzione"]), r["respinte"], r["in_tempo"]] for r in d["per_esecutore"]]
                  or [["—", 0, "", "", ""]]))
    el += [Spacer(1, 8)] + section_heading("Andamento mensile (ultimi 12 mesi)", theme, st)
    el.append(tab(["Mese", "Emesse", "Chiuse"], [[r["etichetta"], r["emesse"], r["chiuse"]] for r in d["trend"]]))
    cb = header_footer_callback(theme, title="Report SMO", subtitle=periodo)
    doc.build(el, onFirstPage=cb, onLaterPages=cb)
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="SMO_report_{d["da"]:%Y%m%d}_{d["a"]:%Y%m%d}.pdf"'
    return resp


# ── Nuova / modifica ────────────────────────────────────────────────────────

def _nc_visibile(request, nc_id) -> object | None:
    """La NC, solo se l'utente la può vedere in Gestione anomalie: chi redige SMO non deve leggere (né collegare)
    NC di OP che non vede passando un numero a mano."""
    try:
        from anomalie import nc_views
        from anomalie.quality_models import AnomaliaNC

        nc = AnomaliaNC.objects.filter(pk=int(nc_id)).first()
        if nc is not None and nc_views._permessi(request, nc)["vede"]:
            return nc
    except Exception:
        logger.warning("SMO: NC %s non verificata", nc_id, exc_info=True)
    return None


def _precompila(request) -> tuple[dict, str]:
    """Dati iniziali da ``?pn=&op=&nc=&azione=&prog=&quota=&origine=``; ritorna (initial, testo del collegamento)."""
    g = request.GET
    ini, da_dove = {}, ""
    pn = (g.get("pn") or "").strip()
    if g.get("nc", "").isdigit():
        try:
            from anomalie.quality_models import AnomaliaNCAzione

            nc = _nc_visibile(request, g["nc"])
            if nc is not None:
                ini.update(nc=nc.pk, origine=SMO.Origine.ANOMALIA, op_titolo=nc.op_titolo,
                           motivazione=f"NC {nc.protocollo}: ")
                pn = pn or nc.part_number
                da_dove = f"NC {nc.protocollo}"
                if g.get("azione", "").isdigit():
                    az = AnomaliaNCAzione.objects.filter(pk=int(g["azione"]), nc=nc).first()
                    if az is not None:
                        ini["nc_azione"] = az.pk
                        ini["descrizione"] = az.descrizione
                        da_dove += " · azione correttiva"
        except Exception:
            logger.warning("SMO: NC %s non letta per la precompilazione", g.get("nc"), exc_info=True)
    if g.get("prog") and g.get("quota"):
        nome = g["quota"].rpartition("|")[0] or g["quota"]
        ini.update(origine=SMO.Origine.CMM, cmm_programma=g["prog"][:200], cmm_quota=g["quota"][:230],
                   motivazione=f"Quota {nome} (programma CMM {g['prog']}): ",
                   metodo_controllo=f"Controllo CMM della quota {nome} sui primi pezzi dopo la modifica: "
                                    "confronto prima/dopo nella scheda SMO.")
        da_dove = f"quota CMM {nome}"
    if g.get("attrezzatura", "").isdigit():
        try:
            from attrezzature.models import Attrezzatura

            att = Attrezzatura.objects.filter(pk=int(g["attrezzatura"])).first()
            if att is not None:
                ini.update(attrezzatura=att.pk, mod_attrezzatura=True)
                pn = pn or att.part_number
                da_dove = da_dove or f"attrezzatura {att.codice}"
        except Exception:
            logger.warning("SMO: attrezzatura %s non letta per la precompilazione", g.get("attrezzatura"), exc_info=True)
    if g.get("op"):
        ini.setdefault("op_titolo", g["op"][:100])
    if g.get("origine") in SMO.Origine.values:
        ini["origine"] = g["origine"]
    if pn:
        from tasks.identity import normalize_part_number

        pn = normalize_part_number(pn)
        ini["pn"] = pn
        try:
            from produzione.models import ArticoloPN

            art = ArticoloPN.objects.filter(pn=pn).first()
            if art is not None:
                ini.setdefault("denominazione", art.descrizione)
                ini.setdefault("esponente", art.revisione[:20])
        except Exception:
            pass
    return ini, da_dove


def _collega(smo: SMO, request) -> None:
    """Collegamenti che arrivano dal form nascosto (NC e azione correttiva)."""
    try:
        from anomalie.quality_models import AnomaliaNCAzione

        nc_id = request.POST.get("nc")
        if nc_id and nc_id.isdigit():
            smo.nc = _nc_visibile(request, nc_id)
        az_id = request.POST.get("nc_azione")
        if az_id and az_id.isdigit() and smo.nc_id:
            smo.nc_azione = AnomaliaNCAzione.objects.filter(pk=int(az_id), nc_id=smo.nc_id).first()
    except Exception:
        logger.warning("SMO: collegamento NC non salvato", exc_info=True)


def _campi_collegati(form) -> tuple[str, str]:
    ini = form.initial
    return str(ini.get("nc") or ""), str(ini.get("nc_azione") or "")


@login_required
def nuova(request):
    p = sv.permessi(request)
    if not p.redige:
        return HttpResponseForbidden(_testo_ruoli("REDATTORE"))
    esecutori = sv.esecutori_possibili()
    if request.method == "POST":
        form = SmoForm(request.POST, esecutori=esecutori)
        if form.is_valid():
            dati = {k: v for k, v in form.cleaned_data.items()}
            smo_tmp = SMO()
            _collega(smo_tmp, request)
            dati.update(nc=smo_tmp.nc, nc_azione=smo_tmp.nc_azione)
            try:
                # La firma del redattore si mette nella scheda, con il timbro: qui si salva sempre come bozza.
                with transaction.atomic():
                    smo = sv.crea(dati, request.user, emetti=False, request=request)
                    programmi.salva_altri(smo, form.altri if smo.mod_programma else [])
            except sv.ErroreFlusso as e:
                messages.error(request, str(e))
            else:
                return _dopo_salvataggio(request, smo)
        nc, az = request.POST.get("nc", ""), request.POST.get("nc_azione", "")
        da_dove = ""
    else:
        ini, da_dove = _precompila(request)
        form = SmoForm(initial=ini, esecutori=esecutori)
        nc, az = _campi_collegati(form)
    return render(request, "smo/form.html", _ctx(request, "nuova", form=form, nc_id=nc, azione_id=az, da_dove=da_dove,
                                                 smo=None, esecutori=esecutori, altri_programmi=form.altri))


def _testo_ruoli(casella: str) -> str:
    from . import firme

    nomi = ", ".join((r.sigla or r.nome) for r in firme.ruoli(casella)) or "nessun ruolo impostato nelle Impostazioni SMO"
    return f"La casella {firme.C(casella).label} la firma chi ricopre uno di questi ruoli dell'anagrafica: {nomi}."


def _dopo_salvataggio(request, smo):
    if request.POST.get("azione") == "emetti" and smo.stato == S.BOZZA:
        messages.success(request, f"{smo.numero} salvata: ora firma con il tuo timbro per emetterla.")
        return redirect(f"{reverse('smo:dettaglio', args=[smo.pk])}#azione")
    messages.success(request, f"{smo.numero} salvata{' come bozza' if smo.stato == S.BOZZA else ''}.")
    return redirect("smo:dettaglio", smo.pk)


def _valore(v) -> str:
    if v is None or v == "":
        return "—"
    if isinstance(v, bool):
        return "sì" if v else "no"
    if hasattr(v, "strftime"):
        return v.strftime("%d/%m/%Y")
    testo = str(v)
    return testo if len(testo) <= 80 else testo[:77] + "…"


@login_required
def modifica(request, pk: int):
    smo = get_object_or_404(SMO, pk=pk)
    if not sv.azioni_possibili(smo, request.user, sv.permessi(request))["modifica"]:
        return HttpResponseForbidden("Questa SMO non si può più modificare.")
    esecutori = sv.esecutori_possibili()
    if request.method == "POST":
        with transaction.atomic():
            smo = SMO.objects.select_for_update().get(pk=pk)
            if not sv.azioni_possibili(smo, request.user, sv.permessi(request))["modifica"]:
                messages.error(request, "Nel frattempo la SMO è cambiata di stato: non si può più modificare.")
                return redirect("smo:dettaglio", smo.pk)
            form = SmoForm(request.POST, instance=smo, esecutori=esecutori)
            prima = {c: getattr(smo, c) for c in form.fields}
            att_prima = smo.attrezzatura_id if smo.mod_attrezzatura else None
            if form.is_valid():
                righe = [f"{form.fields[c].label or c}: {_valore(prima.get(c))} → {_valore(form.cleaned_data.get(c))}"
                         for c in form.changed_data if c in form.fields]
                smo = form.save()
                altri_prima = [p.testo for p in programmi.altri(smo)]
                if programmi.salva_altri(smo, form.altri if smo.mod_programma else []):
                    altri_dopo = [p.testo for p in programmi.altri(smo)]
                    righe.append(f"Altri programmi: {', '.join(altri_prima) or '—'} → {', '.join(altri_dopo) or '—'}")
                att_dopo = smo.attrezzatura_id if smo.mod_attrezzatura else None
                if smo.stato in (S.DA_ESEGUIRE, S.DA_VERIFICARE) and att_prima != att_dopo:
                    # Attrezzatura cambiata dopo l'emissione: la vecchia torna com'era, la nuova va «Da modificare».
                    from . import attrezzatura

                    if att_prima:
                        attrezzatura.al_passaggio(smo, "tolta", request.user, attrezzatura_id=att_prima)
                    if att_dopo:
                        attrezzatura.al_passaggio(smo, "emessa", request.user)
                sv.evento(smo, SmoEvento.Tipo.MODIFICATA, request.user,
                          ("Modificati — " + "; ".join(righe)) if righe else "Salvata senza cambiamenti.")
                return _dopo_salvataggio(request, smo)
    else:
        form = SmoForm(instance=smo, esecutori=esecutori)
        form.altri = [{"programma": p.programma, "revisione_prima": p.revisione_prima,
                       "programma_origine": p.programma_origine} for p in programmi.altri(smo)]
    return render(request, "smo/form.html", _ctx(request, "modifica", form=form, smo=smo, nc_id=smo.nc_id or "",
                                                 azione_id=smo.nc_azione_id or "", da_dove="", esecutori=esecutori,
                                                 altri_programmi=form.altri))


# ── Scheda ──────────────────────────────────────────────────────────────────

@login_required
@require_GET
def dettaglio(request, pk: int):
    smo = get_object_or_404(SMO.objects.select_related(
        "redattore", "esecutore", "eseguita_da", "verificata_da", "nc", "nc_azione", "attrezzatura"), pk=pk)
    p = sv.permessi(request)
    azioni = sv.azioni_possibili(smo, request.user, p)
    confronto = None
    if smo.cmm_quota and smo.eseguita_il:
        try:
            from .cmm import prima_dopo

            confronto = prima_dopo(smo)
        except Exception:
            logger.warning("SMO %s: confronto CMM non calcolato", smo.pk, exc_info=True)
    puo_segnare_azione = False
    if azioni["verifica"] and smo.nc_azione_id and smo.nc_azione.stato not in ("FATTA", "ANNULLATA"):
        try:
            from anomalie import nc_views

            puo_segnare_azione = nc_views._permessi(request, smo.nc_azione.nc)["modifica"]
        except Exception:
            puo_segnare_azione = False
    from .models import SmoCartacea, nome_utente

    cartacea = SmoCartacea.objects.select_related("trascritta_da").filter(scheda=smo).first()
    passi = [
        ("Trascritta dal cartaceo", smo.creata_il, nome_utente(cartacea.trascritta_da), True) if cartacea
        else ("Redatta", smo.creata_il, smo.nome_redattore, True),
        ("Emessa", smo.emessa_il, smo.nome_redattore if smo.emessa_il else "", bool(smo.emessa_il)),
        ("Eseguita", smo.eseguita_il, smo.nome_eseguita_da, bool(smo.eseguita_il)),
        ("Verificata CQU", smo.verificata_il if smo.stato == S.CHIUSA else None,
         smo.nome_verificata_da if smo.stato == S.CHIUSA else "", smo.stato == S.CHIUSA),
    ]
    altre = SMO.objects.filter(pn=smo.pn).exclude(pk=smo.pk).order_by("-anno", "-progressivo")[:8]
    from timbri.firme import usa_totp

    from . import firme

    firma_serve = azioni["emetti"] or azioni["esegui"] or azioni["verifica"]
    firme_caselle = firme.ultime(smo)
    try:
        from .anomalie_link import per_scheda

        da_anomalie = per_scheda(request, smo)
    except Exception:
        logger.warning("SMO %s: anomalie di origine non lette", smo.pk, exc_info=True)
        da_anomalie = None
    return render(request, "smo/dettaglio.html", _ctx(
        request, "dettaglio", smo=smo, azioni=azioni, esecutori=sv.esecutori_possibili(), confronto=confronto,
        eventi=list(smo.eventi.select_related("utente")[:60]), allegati=list(smo.allegati.select_related("caricato_da")),
        passi=passi, passo_corrente={S.BOZZA: 1, S.DA_ESEGUIRE: 2, S.DA_VERIFICARE: 3}.get(smo.stato, -1),
        puo_segnare_azione=puo_segnare_azione, altre=altre, oggi=timezone.localdate(),
        url_pn=_url_pn(smo.pn), cartacea=cartacea, da_anomalie=da_anomalie,
        puo_trascrivere=_puo_trascrivere(p),
        opzioni_firma=firme.opzioni(request.user) if firma_serve else [], usa_totp=usa_totp(request.user),
        firme_caselle=firme_caselle, caselle_mod003=_caselle(smo, firme_caselle, cartacea=bool(cartacea)),
        firme_storico=list(smo.firme.select_related("ruolo").order_by("firmata_il")),
    ))


def _caselle(smo, firmate: dict, *, cartacea: bool = False) -> list:
    """(nome, firma con timbro o None, testo per le SMO firmate prima delle firme con timbro, chi ha firmato)."""
    from . import firme

    prima = {
        firme.C.REDATTORE: (smo.emessa_il, smo.nome_redattore),
        firme.C.ESECUTORE: (smo.eseguita_il, smo.nome_eseguita_da),
        firme.C.CQU: (smo.verificata_il if smo.stato == S.CHIUSA else None, smo.nome_verificata_da),
    }
    out = []
    for c in firme.C:
        quando, chi = prima[c]
        if cartacea:  # sulla carta c'è solo il giorno: niente ora
            pre = f"{chi or 'firma'} · {timezone.localtime(quando):%d/%m/%Y} · firmata sulla scheda cartacea" if quando else ""
        else:
            pre = (f"{chi} · {timezone.localtime(quando):%d/%m/%Y %H:%M} · firmata nel portale senza timbro"
                   if quando and c.value not in firmate else "")
        f = firmate.get(c.value)
        out.append((c.label, f, pre, (f.nome_firmatario if f else chi if pre else "")))
    return out


def _url_pn(pn: str) -> str:
    try:
        from produzione.services import url_pn

        return url_pn(pn, "smo")
    except Exception:
        return ""


@login_required
@require_POST
def azione(request, pk: int):
    get_object_or_404(SMO, pk=pk)
    with transaction.atomic():
        # Riga bloccata fino alla fine: due persone che premono insieme («Prendo io», «Firma») non si
        # sovrascrivono; la seconda trova lo stato già cambiato e riceve il messaggio.
        smo = SMO.objects.select_for_update().get(pk=pk)
        risposta = _esegui_azione(request, smo)
    return risposta


def _esegui_azione(request, smo):
    p = sv.permessi(request)
    ok = sv.azioni_possibili(smo, request.user, p)
    tipo = request.POST.get("tipo", "")
    if tipo not in ok:
        return HttpResponseForbidden("Azione sconosciuta.")
    if not ok[tipo]:
        # Con il permesso giusto il «no» viene dallo stato, cambiato nel frattempo da un altro: messaggio e scheda.
        # Senza il permesso: 403.
        permesso = {"emetti": p.redige, "assegna": p.redige or p.esegue, "prendi": p.esegue, "esegui": p.esegue,
                    "verifica": p.verifica, "annulla": p.redige}.get(tipo, False)
        if permesso:
            messages.error(request, f"{smo.numero} è ora «{smo.get_stato_display()}»: questa azione non è più possibile.")
            return redirect("smo:dettaglio", smo.pk)
        return HttpResponseForbidden("Azione non permessa con i tuoi permessi.")
    from . import firme

    try:
        if tipo == "emetti":
            with transaction.atomic():
                _firma(request, smo, firme.C.REDATTORE)
                sv.emetti_smo(smo, request.user, request=request)
            messages.success(request, f"{smo.numero} firmata ed emessa: l'esecutore è stato avvisato.")
        elif tipo == "assegna":
            uid = request.POST.get("esecutore", "")
            esecutore = get_user_model().objects.filter(pk=int(uid)).first() if uid.isdigit() else None
            sv.assegna(smo, request.user, esecutore, request=request)
            messages.success(request, "Esecutore aggiornato.")
        elif tipo == "prendi":
            sv.prendi(smo, request.user, request=request)
            messages.success(request, f"{smo.numero} è tua.")
            if request.POST.get("torna") == "coda":
                return redirect("smo:da_gestire")
        elif tipo == "esegui":
            with transaction.atomic():
                _firma(request, smo, firme.C.ESECUTORE)
                sv.esegui(smo, request.user, esito=request.POST.get("esito", ""),
                          revisione_dopo=request.POST.get("revisione_dopo", ""), request=request,
                          revisioni={p.pk: request.POST.get(f"revisione_dopo_{p.pk}", "") for p in programmi.altri(smo)})
            messages.success(request, f"{smo.numero} firmata ed eseguita: passa al controllo qualità.")
        elif tipo == "verifica":
            conforme = request.POST.get("esito") == "CONFORME"
            with transaction.atomic():
                if conforme:  # chiude con la firma del CQU; il respingimento non firma, lascia le note
                    _firma(request, smo, firme.C.CQU)
                sv.verifica(smo, request.user, conforme=conforme, note=request.POST.get("note", ""), request=request)
            if conforme and request.POST.get("segna_azione") and sv.segna_azione_nc_fatta(smo, request):
                messages.info(request, "Azione correttiva della NC segnata come fatta.")
            messages.success(request, f"{smo.numero} {'chiusa' if conforme else 'respinta all esecutore'}.".replace("all esecutore", "all'esecutore"))
        elif tipo == "annulla":
            sv.annulla(smo, request.user, motivo=request.POST.get("motivo", ""), request=request)
            messages.success(request, f"{smo.numero} annullata.")
    except (sv.ErroreFlusso, firme.FirmaNegata) as e:
        messages.error(request, str(e))
        if tipo in ("emetti", "esegui", "verifica"):
            return redirect(f"{reverse('smo:dettaglio', args=[smo.pk])}#azione")
    return redirect("smo:dettaglio", smo.pk)


def _firma(request, smo, casella: str):
    from . import firme

    return firme.firma(request, smo, casella, user=request.user, scelta=request.POST.get("scelta", ""),
                       segreto=request.POST.get("segreto", ""), dichiarazione=bool(request.POST.get("dichiarazione")))


@login_required
@require_GET
def mia_immagine(request, img_id: int):
    """Un'immagine del proprio Registro timbri, per sceglierla nella firma. Quelle degli altri: 404."""
    from . import firme

    img = firme.immagine_propria(request.user, img_id)
    if img is None:
        raise Http404("Immagine non trovata")
    try:
        fh = img.image.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("File non trovato") from None
    resp = FileResponse(fh, content_type="image/png")
    resp["Cache-Control"] = "private, no-store"
    return resp


@login_required
@require_GET
def firma_immagine(request, firma_id: int, tipo: str):
    """Firma o timbro apposti su una casella: li vede chi vede la SMO (come il modulo firmato)."""
    from .models import SmoFirma

    f = get_object_or_404(SmoFirma, pk=firma_id)
    campo = {"firma": f.immagine_firma, "timbro": f.immagine_timbro}.get(tipo)
    if not campo:
        raise Http404("Immagine non trovata")
    try:
        fh = campo.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("File non trovato") from None
    resp = FileResponse(fh, content_type="image/png")
    resp["Cache-Control"] = "private, max-age=300"
    return resp


@login_required
@require_GET
def pdf(request, pk: int):
    from .pdf import render as render_pdf

    smo = get_object_or_404(SMO.objects.select_related("redattore", "eseguita_da", "verificata_da", "nc", "attrezzatura"), pk=pk)
    resp = HttpResponse(render_pdf(smo), content_type="application/pdf")
    disp = "attachment" if request.GET.get("scarica") else "inline"
    resp["Content-Disposition"] = f'{disp}; filename="{smo.numero}.pdf"'
    return resp


# ── Allegati ────────────────────────────────────────────────────────────────

@login_required
@require_POST
def allegato_carica(request, pk: int):
    smo = get_object_or_404(SMO, pk=pk)
    if not sv.azioni_possibili(smo, request.user, sv.permessi(request))["allegati"]:
        return HttpResponseForbidden("Non puoi aggiungere allegati a questa SMO.")
    from core.upload_mime import UploadMimeValidationError, safe_filename, valida_per_estensione

    caricati = 0
    for f in request.FILES.getlist("file")[:10]:
        try:
            mime = valida_per_estensione(f, ESTENSIONI_ALLEGATI, max_bytes=MAX_ALLEGATO, label=f.name)
        except UploadMimeValidationError as e:
            messages.error(request, str(e))
            continue
        nome = safe_filename(f.name)
        SmoAllegato.objects.create(smo=smo, file=f, nome=nome, size=f.size, mime=mime, caricato_da=request.user)
        sv.evento(smo, SmoEvento.Tipo.ALLEGATO, request.user, f"Allegato «{nome}».")
        caricati += 1
    if caricati:
        messages.success(request, f"{caricati} allegat{'o' if caricati == 1 else 'i'} aggiunt{'o' if caricati == 1 else 'i'}.")
    return redirect(f"{reverse('smo:dettaglio', args=[smo.pk])}#allegati")


@login_required
@require_GET
def allegato_scarica(request, pk: int, allegato_id: int):
    a = get_object_or_404(SmoAllegato, pk=allegato_id, smo_id=pk)
    try:
        fh = a.file.open("rb")
    except (FileNotFoundError, OSError):
        raise Http404("File non trovato") from None
    return FileResponse(fh, as_attachment=True, filename=a.nome, content_type=a.mime or "application/octet-stream")


# ── Impostazioni e guida ────────────────────────────────────────────────────

@login_required
def impostazioni(request):
    if not sv.permessi(request).impostazioni:
        return HttpResponseForbidden("Serve il permesso «SMO - Impostazioni».")
    imp = SmoImpostazioni.attuali()
    if request.method == "POST":
        form = ImpostazioniForm(request.POST, instance=imp)
        if form.is_valid():
            form.save()
            messages.success(request, "Impostazioni salvate.")
            return redirect("smo:impostazioni")
    else:
        form = ImpostazioniForm(instance=imp)
    from . import archivio as arch
    from . import firme
    from . import lettura_ai
    from . import tasks as smo_tasks
    from .models import nome_utente

    # Chi compare oggi in ogni casella (es. l'elenco «Chi esegue» di «+ Crea SMO»), con i ruoli salvati.
    caselle = {"ruoli_redattore": firme.C.REDATTORE, "ruoli_esecutore": firme.C.ESECUTORE,
               "ruoli_verificatore": firme.C.CQU}
    ruoli_campi = [(form[c], [nome_utente(u) for u in firme.utenti(caselle[c])]) for c in form.RUOLI]
    return render(request, "smo/impostazioni.html", _ctx(request, "impostazioni", form=form,
                                                         ruoli_campi=ruoli_campi, imp=imp,
                                                         archivio_radice=arch.radice(),
                                                         archivio_in_corso=smo_tasks.in_corso(),
                                                         ai_attiva=lettura_ai.attiva(), ai_modello=lettura_ai.modello(),
                                                         ai_in_corso=smo_tasks.ai_in_corso(),
                                                         ai_da_leggere=lettura_ai.da_leggere().count()))


# ── Archivio cartaceo (SMO scansionate nella cartella dei disegni) ───────────

@login_required
@require_GET
def archivio(request):
    from . import archivio as arch
    from . import persone
    from .models import SmoCartacea

    g = request.GET
    vista = g.get("vista") if g.get("vista") in ("trascrivere", "trascritte", "controllare") else "tutte"
    q = (g.get("q") or "").strip()[:100]
    tipo = g.get("tipo") if g.get("tipo") in SmoCartacea.Tipo.values else ""
    aperte = g.get("aperte") == "1"
    base = SmoCartacea.objects.select_related("scheda")
    presenti = base.filter(presente=True)
    viste = {
        "tutte": presenti,
        "trascrivere": presenti.filter(scheda__isnull=True, scartata_motivo=""),
        "trascritte": base.filter(scheda__isnull=False),
        "controllare": base.filter(Q(presente=False) | ~Q(problemi="")),
    }
    qs = viste[vista]
    if q:
        qs = qs.filter(Q(pn__icontains=q) | Q(programma__icontains=q) | Q(nome_file__icontains=q)
                       | Q(scheda__descrizione__icontains=q) | Q(scheda__motivazione__icontains=q)
                       | Q(scheda__denominazione__icontains=q) | Q(testo_ai__icontains=q)
                       | Q(scheda__in=SMO.objects.filter(persone.q_persona(q))))
    if tipo:
        qs = qs.filter(tipo=tipo)
    if aperte:
        qs = qs.filter(aperta_carta=True)
    if vista == "trascrivere":   # prima quelle con la proposta pronta, e tra queste le aperte sulla carta
        from django.db.models import Case, IntegerField, Value, When

        qs = qs.annotate(_pronta=Case(When(proposta_il__isnull=False, proposta_errore="", then=Value(0)),
                                      default=Value(1), output_field=IntegerField())).order_by(
            "_pronta", "-aperta_carta", "pn", "nome_file")
    else:
        qs = qs.order_by("pn", "programma", "nome_file")
    pagina = pagina_elenco(request, qs)
    if q:   # perché è uscita: il pezzo del testo letto dall'AI, se il P/N/programma/file non bastano a spiegarlo
        from .lettura_ai import estratto

        for s in pagina:
            gia = any(q.lower() in (x or "").lower() for x in (s.pn, s.programma, s.nome_file))
            s.estratto_ai = "" if gia or s.scheda_id else estratto(s.testo_ai, q)
    # Possibili doppioni: altri file da trascrivere con lo stesso P/N e programma (seconda scansione, retro, oppure
    # davvero più SMO sullo stesso programma: lo decide chi trascrive, con «Non da trascrivere»).
    from django.db.models import Count

    from .trascrizione import quasi_vuota

    righe = list(pagina)
    coppie = {(s.pn, s.programma) for s in righe if s.programma and not s.scheda_id}
    multipli = {}
    if coppie:
        for r in (viste["trascrivere"].filter(pn__in={p for p, _ in coppie}).exclude(programma="")
                  .values("pn", "programma").annotate(n=Count("pk")).filter(n__gt=1)):
            multipli[(r["pn"], r["programma"])] = r["n"]
    for s in righe:
        s.doppione_di = 0 if s.scheda_id or s.scartata_motivo else multipli.get((s.pn, s.programma), 0)
        s.ai_vuota = not s.scheda_id and not s.proposta_errore and quasi_vuota(s.proposta or {})
    imp = SmoImpostazioni.attuali()
    return render(request, "smo/archivio.html", _ctx(
        request, "archivio", pagina=pagina, totale=pagina.paginator.count, vista=vista, q=q, tipo=tipo,
        aperte=aperte, n_aperte=viste["trascrivere"].filter(aperta_carta=True).count(),
        tipi=SmoCartacea.Tipo.choices, conteggi={k: v.count() for k, v in viste.items()},
        n_pn=presenti.values("pn").distinct().count(), puo_trascrivere=_puo_trascrivere(sv.permessi(request)),
        radice=arch.radice(), imp=imp, query=_query_senza(request, "page"),
    ))


@login_required
@require_GET
def archivio_file(request, pk: int):
    """Il file scansionato, letto dalla share. I TIF diventano PDF per vederli nel browser."""
    from . import archivio as arch
    from .models import SmoCartacea

    s = get_object_or_404(SmoCartacea, pk=pk)
    p = arch.percorso_file(s)
    if p is None:
        raise Http404("Il file non è raggiungibile nella cartella dell'archivio.")
    try:
        fh = open(p, "rb")
    except PermissionError:
        # Il portale web gira con un utente suo (in prod hubcn): la lettura (qcluster) può
        # vedere la share e il web no. Messaggio chiaro invece dell'errore 500.
        logger.warning("SMO cartacea %s: accesso negato a %s", pk, p)
        return HttpResponseForbidden(
            "Il portale non ha il permesso di leggere la cartella dell'archivio "
            f"({arch.radice()}): l'utente con cui gira il portale deve avere la lettura sulla cartella."
        )
    except OSError:
        raise Http404("Il file non è raggiungibile nella cartella dell'archivio.")
    ext = p.suffix.lower()
    nome = s.nome_file
    if ext in (".tif", ".tiff"):
        import fitz

        try:
            with fh, fitz.open(stream=fh.read(), filetype="tiff") as img:
                dati = img.convert_to_pdf()
        except Exception:
            logger.warning("SMO cartacea %s: TIF non convertito", pk, exc_info=True)
            raise Http404("Il file TIF non si apre.")
        resp = HttpResponse(dati, content_type="application/pdf")
        nome = p.stem + ".pdf"
    elif ext == ".pdf":
        resp = FileResponse(fh, content_type="application/pdf")
    else:
        return FileResponse(fh, as_attachment=True, filename=nome)
    resp["Content-Disposition"] = f'inline; filename="{nome}"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@login_required
@require_POST
def archivio_leggi(request):
    if not sv.permessi(request).impostazioni:
        return HttpResponseForbidden("Serve il permesso «SMO - Impostazioni».")
    from . import archivio as arch
    from . import tasks as smo_tasks

    if not arch.attivo():
        messages.error(request, "La cartella dell'archivio non è impostata (SMO_ARCHIVIO_CARTACEO_ROOT).")
    elif smo_tasks.accoda_lettura():
        messages.success(request, "Lettura dell'archivio avviata: ci vogliono alcuni minuti, l'esito compare qui.")
    else:
        messages.info(request, "La lettura dell'archivio è già in corso.")
    return redirect(reverse("smo:impostazioni") + "#archivio")


@login_required
@require_POST
def archivio_ai_leggi(request):
    if not sv.permessi(request).impostazioni:
        return HttpResponseForbidden("Serve il permesso «SMO - Impostazioni».")
    from . import lettura_ai
    from . import tasks as smo_tasks

    if not lettura_ai.attiva():
        messages.error(request, "Lettura con l'AI spenta: servono la cartella dell'archivio e il modello "
                                "(SMO_AI_MODELLO_VISIONE).")
    else:
        from .models import SmoImpostazioni

        SmoImpostazioni.attuali()
        SmoImpostazioni.objects.update(ai_continua=True)
        if smo_tasks.accoda_ai():
            messages.success(request, "Lettura con l'AI avviata: circa un minuto per scheda, continua da sola fino "
                                      "alla fine (se si interrompe riparte entro 15 minuti). Le proposte compaiono "
                                      "in «Da trascrivere» man mano.")
        else:
            messages.info(request, "La lettura con l'AI è già in corso.")
    return redirect(reverse("smo:impostazioni") + "#archivio")


def _puo_trascrivere(p) -> bool:
    return p.redige or p.impostazioni


@login_required
def archivio_trascrivi(request, pk: int):
    """PDF a sinistra, modulo a destra: dati certi + proposta dell'AI, confermati da chi trascrive."""
    from . import lettura_ai
    from . import trascrizione as tr
    from .models import SmoCartacea

    p = sv.permessi(request)
    if not _puo_trascrivere(p):
        return HttpResponseForbidden("Trascrive chi redige le SMO (Impostazioni SMO › Redattore) o chi ha "
                                     "«SMO - Impostazioni».")
    c = get_object_or_404(SmoCartacea.objects.select_related("scheda", "trascritta_da"), pk=pk)
    iniziali, fonte = tr.iniziali(c)
    if request.method == "POST":
        azione = request.POST.get("azione") or ""
        if azione == "scarta":
            motivo = (request.POST.get("motivo") or "").strip()[:300]
            if c.scheda_id:
                messages.error(request, "Questa scansione è già trascritta: correggi la SMO invece di scartarla.")
            elif not motivo:
                messages.error(request, "Scrivi perché non va trascritta (es. non è una SMO, doppione, illeggibile).")
            else:
                c.scartata_motivo = motivo
                c.save(update_fields=["scartata_motivo"])
                messages.success(request, f"{c.nome_file}: segnata come non da trascrivere.")
                nxt = tr.prossima(c)
                return redirect("smo:archivio_trascrivi", nxt.pk) if nxt else redirect(
                    reverse("smo:archivio") + "?vista=trascrivere")
            return redirect("smo:archivio_trascrivi", c.pk)
        if azione == "ripristina":
            c.scartata_motivo = ""
            c.save(update_fields=["scartata_motivo"])
            return redirect("smo:archivio_trascrivi", c.pk)
        if azione == "rileggi":
            if not lettura_ai.attiva():
                messages.error(request, "Lettura con l'AI spenta.")
            else:
                try:
                    lettura_ai.leggi_una(c)
                    messages.success(request, "Proposta dell'AI aggiornata." if not c.proposta_errore
                                     else f"L'AI non è riuscita a leggerla: {c.proposta_errore}")
                except lettura_ai.ServerNonRaggiungibile as e:
                    messages.error(request, f"Server AI non raggiungibile: {e}")
            return redirect("smo:archivio_trascrivi", c.pk)
        form = tr.TrascrizioneForm(request.POST)
        if form.is_valid():
            smo = tr.salva(c, form.cleaned_data, request.user, request=request)
            messages.success(request, f"{smo.numero} salvata dalla scansione {c.nome_file}.")
            if azione == "salva_prossima":
                nxt = tr.prossima(c)
                if nxt:
                    return redirect("smo:archivio_trascrivi", nxt.pk)
            return redirect("smo:dettaglio", smo.pk)
    else:
        form = tr.TrascrizioneForm(initial=iniziali)
    for nome, f in form.fields.items():
        if fonte.get(nome):
            f.widget.attrs["class"] = (f.widget.attrs.get("class", "") + f" smo-da-{fonte[nome]}").strip()
    prop = c.proposta or {}
    return render(request, "smo/trascrivi.html", _ctx(
        request, "archivio", c=c, form=form, fonte=fonte, prop=prop, ai_attiva=lettura_ai.attiva(),
        discordanze=[] if c.scheda_id else tr.discordanze(c),
        firme_lette=[("Redattore", prop.get("data_redattore"), prop.get("firma_redattore")),
                     ("Esecutore", prop.get("data_esecutore"), prop.get("firma_esecutore")),
                     ("CQU", prop.get("data_cqu"), prop.get("firma_cqu"))] if prop else [],
        n_da_trascrivere=SmoCartacea.objects.filter(presente=True, scheda__isnull=True, scartata_motivo="").count(),
    ))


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
        resp["Content-Disposition"] = 'attachment; filename="Guida_SMO.pdf"'
        return resp
    return render(request, "smo/guida.html", _ctx(request, "guida", sezioni=guida_mod.SEZIONI, titolo=guida_mod.TITOLO,
                                                  sottotitolo=guida_mod.SOTTOTITOLO))


# ── Suggerimenti mentre si scrive (Nuova SMO / Modifica) ─────────────────────

def _api_redattore(request):
    """None se può redigere, altrimenti la risposta JSON 401/403 (mai un redirect HTML)."""
    if not request.user.is_authenticated:
        return JsonResponse({"errore": "Accesso richiesto."}, status=401)
    if not sv.permessi(request).redige:
        return JsonResponse({"errore": _testo_ruoli("REDATTORE")}, status=403)
    return None


@require_GET
def api_suggerimenti(request):
    """``?campo=pn|op|macchina|programma|persona&q=…&pn=…`` → ``{"risultati": [{valore, sub, …}]}``."""
    from . import suggerimenti

    campo = request.GET.get("campo", "")
    if campo == "persona":   # nomi delle firme nella trascrizione: anche chi gestisce le impostazioni trascrive
        if not request.user.is_authenticated:
            return JsonResponse({"errore": "Accesso richiesto."}, status=401)
        if not _puo_trascrivere(sv.permessi(request)):
            return JsonResponse({"errore": _testo_ruoli("REDATTORE")}, status=403)
        from . import persone

        return JsonResponse({"risultati": persone.suggerisci(request.GET.get("q", ""))})
    negata = _api_redattore(request)
    if negata:
        return negata
    if campo not in suggerimenti.CAMPI:
        return JsonResponse({"errore": "Campo non valido."}, status=400)
    return JsonResponse({"risultati": suggerimenti.suggerisci(campo, request.GET.get("q", ""), request.GET.get("pn", ""))})


@require_GET
def api_pn(request):
    """``?pn=…&smo=<pk>`` → anagrafica del P/N, attrezzature AT e SMO aperte sullo stesso P/N."""
    from . import suggerimenti

    negata = _api_redattore(request)
    if negata:
        return negata
    try:
        escludi = int(request.GET.get("smo") or 0) or None
    except ValueError:
        escludi = None
    dati = suggerimenti.scheda_pn(request.GET.get("pn", ""), escludi)
    for s in dati["smo_aperte"]:
        s["url"] = reverse("smo:dettaglio", args=[s.pop("pk")])
    return JsonResponse(dati)

# ── SMO dalla Gestione anomalie («+ Crea SMO») ───────────────────────────────

def api_da_anomalia(request):
    """GET ``?anomalia=<id>`` → dati per la finestra «Nuova SMO»; POST JSON → crea la SMO in bozza.

    Solo chi ricopre un ruolo Redattore e può modificare l'OP in Gestione anomalie (``smo/anomalie_link.py``).
    """
    import json

    from . import anomalie_link as al

    if not request.user.is_authenticated:
        return JsonResponse({"errore": "Accesso richiesto."}, status=401)
    try:
        if request.method == "GET":
            return JsonResponse(al.prepara(request, request.GET.get("anomalia") or 0))
        if request.method != "POST":
            return JsonResponse({"errore": "Metodo non consentito."}, status=405)
        try:
            dati = json.loads(request.body.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"errore": "Richiesta non valida."}, status=400)
        if dati.get("collega"):
            smo = al.collega(request, dati.get("collega"), [dati.get("anomalia")] + list(dati.get("anche") or []))
        else:
            smo = al.crea(request, dati)
    except al.Errore as e:
        return JsonResponse({"errore": str(e)}, status=e.status)
    except sv.ErroreFlusso as e:
        return JsonResponse({"errore": str(e)}, status=400)
    url = reverse("smo:dettaglio", args=[smo.pk])
    return JsonResponse({"ok": True, "id": smo.pk, "numero": smo.numero, "url": url, "url_firma": f"{url}#azione"})
