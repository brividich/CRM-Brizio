"""Formazione d'aula: chiusura e approvazione dell'edizione (MOD.040), riapertura
motivata, verifica NC a 6 mesi, annullamento dei completamenti, integrità dati
e guida in-app. Le regole stanno in ``services.formazione_integrita``."""
from __future__ import annotations

import copy
import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models_formazione import TrainingEmployeeRecord, TrainingExportLog, TrainingSession, TrainingSnapshot
from .services import formazione_integrita as fi
from .services.formazione_accorpa import accorpa_corsi_doppi, conta_corsi_doppi, esito_xlsx, ripristina_snapshot
from .views import (
    _audit_formazione,
    _can_approve_formazione,
    _can_edit_formazione,
    _can_view_formazione,
)

logger = logging.getLogger(__name__)


def _al_dettaglio(sessione_id: int):
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_sessione_approva(request, sessione_id: int):
    if not _can_approve_formazione(request):
        messages.error(request, "L'approvazione del MOD.040 è riservata a MSM/MSO "
                                "(permesso «Formazione (approva MOD.040)»).")
        return _al_dettaglio(sessione_id)
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    try:
        validati = fi.approva_edizione(sessione, request.user, request.POST.get("note", ""))
    except ValueError as exc:
        messages.error(request, str(exc))
        return _al_dettaglio(sessione_id)
    _audit_formazione(request, "edizione_approvata", {
        "sessione_id": sessione.pk, "codice_sessione": sessione.codice_sessione,
        "completamenti_validati": validati,
    })
    messages.success(request, f"MOD.040 dell'edizione «{sessione.codice_sessione}» approvato"
                              + (f": {validati} completamenti validati." if validati else "."))
    return _al_dettaglio(sessione_id)


@login_required
@require_POST
def formazione_sessione_riapri(request, sessione_id: int):
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    if not _can_edit_formazione(request) or (sessione.is_approvata and not _can_approve_formazione(request)):
        messages.error(request, "Non hai i permessi per riaprire questa edizione"
                                + (" (è approvata: serve MSM/MSO)." if sessione.is_approvata else "."))
        return _al_dettaglio(sessione_id)
    try:
        traccia = fi.riapri_edizione(sessione, request.user, request.POST.get("motivo", ""))
    except ValueError as exc:
        messages.error(request, str(exc))
        return _al_dettaglio(sessione_id)
    _audit_formazione(request, "edizione_riaperta", {
        "sessione_id": sessione.pk, "codice_sessione": sessione.codice_sessione, **traccia,
    })
    messages.success(request, f"Edizione «{sessione.codice_sessione}» riaperta: ora è «{sessione.get_stato_display()}». "
                              "Corretto il dato, chiudila di nuovo con «Chiudi l'edizione».")
    return _al_dettaglio(sessione_id)


@login_required
@require_POST
def formazione_sessione_verifica_nc(request, sessione_id: int):
    if not _can_approve_formazione(request):
        messages.error(request, "La verifica NC del MOD.040 la registra MSM/MSO.")
        return _al_dettaglio(sessione_id)
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    if not sessione.is_approvata:
        messages.error(request, "Approva prima il MOD.040 dell'edizione.")
        return _al_dettaglio(sessione_id)
    try:
        fi.registra_verifica_nc(sessione, request.user, request.POST.get("esito", ""), request.POST.get("note", ""))
    except ValueError as exc:
        messages.error(request, str(exc))
        return _al_dettaglio(sessione_id)
    _audit_formazione(request, "edizione_verifica_nc", {
        "sessione_id": sessione.pk, "esito": sessione.verifica_nc_esito,
    })
    messages.success(request, "Verifica «assenza NC nei 6 mesi» registrata.")
    return _al_dettaglio(sessione_id)


@login_required
def formazione_sessione_mod040(request, sessione_id: int):
    if not _can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    sessione = get_object_or_404(
        TrainingSession.objects.select_related("corso", "docente", "docente_ente", "corso__ente_formativo"),
        pk=sessione_id,
    )
    from .services.mod040_pdf import build_mod040_pdf_bytes

    pdf = build_mod040_pdf_bytes(sessione)
    try:
        TrainingExportLog.objects.create(
            tipo="MOD040", filtri_json={"sessione_id": sessione.pk},
            righe_esportate=sessione.iscrizioni.count(), generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Log export MOD.040 non scritto (sessione %s)", sessione_id)
    nome = f"MOD040_{sessione.codice_sessione}.pdf".replace("/", "-").replace(" ", "_")
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{nome}"'
    return resp


@login_required
@require_POST
def formazione_record_annulla(request, record_id: int):
    record = get_object_or_404(TrainingEmployeeRecord.tutti.select_related("corso", "sessione"), pk=record_id)
    prossima = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(prossima, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        prossima = ""
    indietro = redirect(prossima) if prossima else (
        redirect("anagrafica:formazione_sessione_iscritti", sessione_id=record.sessione_id)
        if record.sessione_id else redirect("anagrafica:formazione_dashboard")
    )
    if not _can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per annullare un completamento.")
        return indietro
    try:
        riepilogo = fi.annulla_record(record, request.user, request.POST.get("motivo", ""))
    except (ValueError, fi.EdizioneChiusa) as exc:
        messages.error(request, str(exc))
        return indietro
    _audit_formazione(request, "completamento_annullato", riepilogo)
    testo = "Completamento annullato: non conta più per requisiti e scadenze."
    if riepilogo.get("qualifica"):
        testo += f" Qualifica {riepilogo['qualifica']}."
    messages.success(request, testo)
    return indietro


@login_required
def formazione_integrita(request):
    if not _can_edit_formazione(request):
        messages.error(request, "La pagina «Integrità dati» è riservata a chi gestisce la formazione.")
        return redirect("anagrafica:formazione_dashboard")
    if request.method == "POST" and request.POST.get("azione") in ("futuri_data", "futuri_annulla"):
        return _futuri_azione(request)
    if request.method == "POST" and request.POST.get("azione") in ("accorpa_prova", "accorpa"):
        return _accorpa_azione(request)
    if request.method == "POST" and request.POST.get("azione") == "accorpa_chiudi":
        cache.delete(_chiave_esito(request))
        return redirect(reverse("anagrafica:formazione_integrita") + "#corsi-doppi")
    if request.GET.get("scarica") == "accorpa":
        r = _accorpa_esito(request)
        if r is None:
            messages.info(request, "Fai prima la prova: l'Excel riporta il suo esito.")
            return redirect(reverse("anagrafica:formazione_integrita") + "#corsi-doppi")
        nome = "accorpamento_corsi_doppi_" + ("fatto" if r["eseguito"] else "prova") +                f"_{timezone.localtime():%Y%m%d_%H%M}.xlsx"
        resp = HttpResponse(esito_xlsx(r), content_type=XLSX_CONTENT_TYPE)
        resp["Content-Disposition"] = f'attachment; filename="{nome}"'
        return resp
    if request.method == "POST" and request.POST.get("azione") == "unisci_qualifiche":
        from .services import qualifiche_doppie

        r = qualifiche_doppie.unisci(user=request.user)
        _audit_formazione(request, "integrita_unisci_qualifiche_doppie", r)
        if r["tolte"]:
            messages.success(request, f"Qualifiche doppie unite: {r['unite']} gruppi, {r['tolte']} copie tolte "
                                      f"({r['persone']} persone, scadenze ricalcolate).")
        else:
            messages.info(request, "Nessuna qualifica doppia con la stessa data da unire.")
        return redirect(reverse("anagrafica:formazione_integrita") + "#qualifiche-doppie")
    if request.method == "POST" and request.POST.get("azione") == "ripristina_foto":
        return _ripristina_azione(request)
    if request.method == "POST" and request.POST.get("azione") == "correggi":
        fatti = fi.correggi()
        _audit_formazione(request, "integrita_correzioni_automatiche", fatti)
        totale = sum(v for k, v in fatti.items() if k != "iscrizioni_ricalcolate")
        messages.success(request, f"Correzioni automatiche applicate: {totale} "
                                  f"({fatti['iscrizioni_ricalcolate']} iscrizioni ricalcolate).")
        return redirect("anagrafica:formazione_integrita")
    controlli = fi.controlli_integrita()
    return render(request, "anagrafica/pages/formazione_integrita.html", {
        "qualifiche_doppie": _qualifiche_doppie(),
        "page_title": "Integrità dati formazione",
        "controlli": controlli,
        "n_anomalie": sum(c.n for c in controlli),
        "n_correggibili": sum(c.n for c in controlli if c.correggibile),
        "futuri": fi.record_futuri(),
        "n_corsi_doppi": conta_corsi_doppi(),
        "accorpa_esito": _accorpa_esito(request),
        "foto_accorpa": TrainingSnapshot.objects.filter(tipo=TrainingSnapshot.TIPO_ACCORPA)
                        .select_related("creato_da", "ripristinato_da").defer("dati").first(),
        "annullati": TrainingEmployeeRecord.tutti.filter(annullato_il__isnull=False)
                     .select_related("corso").order_by("-annullato_il")[:50],
    })


def _qualifiche_doppie():
    """Riquadro «Qualifiche doppie»: copie da unire e gruppi con date diverse, con i nomi."""
    from .services import qualifiche_doppie

    q = qualifiche_doppie.situazione()
    ids = {g["legacy_id"] for g in q["da_controllare"]}
    if ids:
        from .exports_hr import _nomi_legacy

        try:
            nomi = _nomi_legacy(ids)
        except Exception:
            logger.exception("Qualifiche doppie: nominativi non risolti")
            nomi = {}
        for g in q["da_controllare"]:
            g["nome"] = nomi.get(g["legacy_id"]) or nomi.get(str(g["legacy_id"])) or f"#{g['legacy_id']}"
    return q


def _accorpa_azione(request):
    """Corsi doppi: prova (nessuna scrittura) o accorpamento nel corso raggruppato.

    L'esito va in sessione e si vede come tabella nel riquadro «Corsi doppi»:
    un messaggio a comparsa con decine di casi non si legge.
    """
    vero = request.POST.get("azione") == "accorpa"
    r = accorpa_corsi_doppi(commit=vero, user=request.user)
    if vero:
        _audit_formazione(request, "integrita_accorpa_corsi_doppi", {
            k: r[k] for k in ("coppie", "sessioni_spostate", "sessioni_annullate", "record_spostati",
                              "record_annullati", "corsi_archiviati")})
    # In cache (non in sessione): con edizioni e completamenti l'esito pesa centinaia di kB
    # e la sessione si rilegge a ogni pagina. Resta finché non si rifà la prova.
    cache.set(_chiave_esito(request), r, ESITO_DURATA)
    return redirect(reverse("anagrafica:formazione_integrita") + "#corsi-doppi")


def _ripristina_azione(request):
    """Riporta i dati com'erano prima dell'ultimo accorpamento (solo l'ultima foto, una volta)."""
    ultima = TrainingSnapshot.objects.filter(tipo=TrainingSnapshot.TIPO_ACCORPA).first()
    pk = request.POST.get("foto_id")
    if ultima is None or str(ultima.pk) != str(pk) or ultima.ripristinato_il:
        messages.error(request, "Si può ripristinare solo l'ultima foto, e una volta sola.")
        return redirect(reverse("anagrafica:formazione_integrita") + "#corsi-doppi")
    esito = ripristina_snapshot(ultima, user=request.user)
    _audit_formazione(request, "integrita_ripristina_foto", {"foto_id": ultima.pk, **esito})
    messages.success(request, f"Dati riportati com'erano il {timezone.localtime(ultima.creato_il):%d/%m/%Y alle %H:%M}: "
                              f"{esito['righe']} righe riscritte, scadenze ricalcolate per {esito['persone']} persone.")
    return redirect(reverse("anagrafica:formazione_integrita") + "#corsi-doppi")


ESITO_DURATA = 14 * 24 * 3600
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _chiave_esito(request) -> str:
    return f"formazione:accorpa_esito:{request.user.pk}"


def _accorpa_esito(request):
    """Esito dell'ultima prova/accorpamento di chi guarda, con i nomi delle persone.

    Resta finché non si rifà la prova (o si chiude). Ogni corso porta le sue edizioni
    (com'erano → come diventano) e i completamenti annullati con la copia che resta.
    """
    r = cache.get(_chiave_esito(request))
    if not r:
        return None
    r = copy.deepcopy(r)
    r.setdefault("annullati_righe", [])
    from .exports_hr import _nomi_legacy

    ids = {c["legacy_id"] for c in r["da_controllare"] + r["annullati_righe"] if c.get("legacy_id")}
    try:
        nomi = _nomi_legacy(ids) if ids else {}
    except Exception:
        logger.exception("Accorpa corsi doppi: nominativi non risolti")
        nomi = {}
    for c in r["da_controllare"] + r["annullati_righe"]:
        c["nome"] = nomi.get(c["legacy_id"]) or nomi.get(str(c["legacy_id"])) or f"#{c['legacy_id']}"
    r["da_controllare"].sort(key=lambda c: (c["corso"], c["nome"]))
    r["annullati_righe"].sort(key=lambda c: (c["corso"], c["nome"], c["data"]))
    per_corso: dict = {}
    for a in r["annullati_righe"]:
        per_corso.setdefault((a["era"], a["corso"]), []).append(a)
    for d in r["dettaglio"]:
        d["annullati_righe"] = per_corso.get((d["da"], d["a"]), [])
        d.setdefault("edizioni", [])
    r["dettaglio"].sort(key=lambda d: (-d["annullati"], d["da"]))
    return r


def _futuri_azione(request):
    """Completamenti con data futura selezionati: data reale (fine dell'edizione) o annullamento."""
    azione = request.POST.get("azione")
    ids = [int(x) for x in request.POST.getlist("record_id") if str(x).isdigit()]
    if not ids:
        messages.error(request, "Seleziona almeno un completamento.")
        return redirect(reverse("anagrafica:formazione_integrita") + "#futuri")
    fatti, saltati = 0, []
    motivo = (request.POST.get("motivo") or "").strip()
    if azione == "futuri_annulla" and not motivo:
        messages.error(request, "Scrivi il motivo dell'annullamento.")
        return redirect(reverse("anagrafica:formazione_integrita") + "#futuri")
    for r in TrainingEmployeeRecord.objects.filter(pk__in=ids).select_related("corso", "sessione"):
        try:
            if azione == "futuri_data":
                if fi.porta_alla_data_reale(r, request.user):
                    fatti += 1
                else:
                    saltati.append(r.course_code_snapshot or str(r.pk))
            else:
                fi.annulla_record(r, request.user, motivo)
                fatti += 1
        except (ValueError, fi.EdizioneChiusa) as exc:
            saltati.append(f"{r.course_code_snapshot or r.pk}: {exc}")
    _audit_formazione(request, f"integrita_{azione}", {"record": ids[:200], "fatti": fatti, "motivo": motivo})
    if fatti:
        messages.success(request, (f"{fatti} completament{'o' if fatti == 1 else 'i'} "
                                   + ("riportat" if azione == "futuri_data" else "annullat")
                                   + ("o" if fatti == 1 else "i") + (" alla fine dell'edizione." if azione == "futuri_data" else ".")))
    if saltati:
        messages.warning(request, "Non toccati (data reale sconosciuta o edizione approvata): " + "; ".join(saltati[:8]))
    return redirect(reverse("anagrafica:formazione_integrita") + "#futuri")


@login_required
def formazione_guida(request):
    if not _can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    return render(request, "anagrafica/pages/formazione_guida.html", {
        "page_title": "Guida formazione d'aula",
        "is_editor": _can_edit_formazione(request),
        "can_approve": _can_approve_formazione(request),
    })
