"""Formazione d'aula: chiusura e approvazione dell'edizione (MOD.040), riapertura
motivata, verifica NC a 6 mesi, annullamento dei completamenti, integrità dati
e guida in-app. Le regole stanno in ``services.formazione_integrita``."""
from __future__ import annotations

import logging
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models_formazione import TrainingEmployeeRecord, TrainingExportLog, TrainingSession
from .services import formazione_integrita as fi
from .services.formazione_accorpa import conta_corsi_doppi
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
    if request.method == "POST" and request.POST.get("azione") in ("futuri_data", "futuri_prova", "futuri_annulla", "futuri_ok"):
        return _futuri_azione(request)
    if request.method == "POST" and request.POST.get("azione") in ("prima_ok", "prima_prova", "prima_annulla"):
        return _prima_azione(request)
    if request.method == "POST" and request.POST.get("azione") in ("copie_prova", "copie_sistema"):
        return _copie_azione(request)
    if request.method == "POST" and request.POST.get("azione") in ("accorpa_prova", "accorpa", "ripristina_foto"):
        return redirect("anagrafica:formazione_corsi_doppi")  # i corsi doppi si decidono riga per riga
    if request.method == "POST":
        from .services.qualifiche_doppie import TIPO_FOTO
        from .views_formazione_foto import azione_ripristino

        risposta = azione_ripristino(request, reverse("anagrafica:formazione_integrita") + "#foto",
                                     (TIPO_FOTO, fi.TIPO_FOTO_DATE, fi.TIPO_FOTO_FUORI, fi.TIPO_FOTO_COPIE))
        if risposta is not None:
            return risposta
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
    if request.method == "POST" and request.POST.get("azione") == "correggi":
        fatti = fi.correggi()
        _audit_formazione(request, "integrita_correzioni_automatiche", fatti)
        totale = sum(v for k, v in fatti.items() if k != "iscrizioni_ricalcolate")
        messages.success(request, f"Correzioni automatiche applicate: {totale} "
                                  f"({fatti['iscrizioni_ricalcolate']} iscrizioni ricalcolate).")
        return redirect("anagrafica:formazione_integrita")
    controlli = fi.controlli_integrita()
    prima_tutti = _prima_assunzione()
    copie = _copie_persona()
    prima_cause = fi.cause_prima_assunzione(prima_tutti)
    prima_causa = (request.GET.get("causa") or "").strip()
    if prima_causa not in {c["chiave"] for c in prima_cause}:
        prima_causa = ""
    return render(request, "anagrafica/pages/formazione_integrita.html", {
        "prima_cause": prima_cause,
        "prima_causa": prima_causa,
        "prima_n_persone": len(prima_tutti),
        "prima_n_righe": sum(g["n"] for g in prima_tutti),
        "qualifiche_doppie": _qualifiche_doppie(),
        **_foto_qualifiche(request),
        "page_title": "Integrità dati formazione",
        "controlli": controlli,
        "n_anomalie": sum(c.n for c in controlli),
        "n_correggibili": sum(c.n for c in controlli if c.correggibile),
        "esito_sezione": request.session.pop(_ESITO_SESSIONE, None),
        "futuri": fi.record_date_da_correggere(),
        "prima_assunzione": [g for g in prima_tutti if not prima_causa or g["causa"] == prima_causa],
        "dopo_cessazione": _con_nomi(fi.record_dopo_cessazione()),
        "prima_n_hr": sum(g["n_hr"] for g in prima_tutti),
        "prima_confronto": fi.hr_presenti()[1],
        "copie_persona": copie,
        "copie_n_righe": sum(g["n"] for g in copie),
        "copie_n_certe": sum(g["n_certe"] for g in copie),
        "copie_n_passano": sum(g["n_passano"] for g in copie),
        "copie_n_attestato": sum(g["n_attestato"] for g in copie),
        "copie_n_iscrizioni": sum(g["n_iscrizioni"] for g in copie),
        "copie_confronto": copie[0]["confronto"] if copie else None,
        "n_corsi_doppi": conta_corsi_doppi(),
        "annullati": TrainingEmployeeRecord.tutti.filter(annullato_il__isnull=False)
                     .select_related("corso").order_by("-annullato_il")[:50],
    })


def _foto_qualifiche(request) -> dict:
    from .services.qualifiche_doppie import TIPO_FOTO
    from .views_formazione_foto import contesto_foto

    return contesto_foto(request, (TIPO_FOTO, fi.TIPO_FOTO_DATE, fi.TIPO_FOTO_FUORI, fi.TIPO_FOTO_COPIE))


def _qualifiche_doppie():
    """Riquadro «Qualifiche doppie»: copie da unire e gruppi con date diverse, con i nomi."""
    from .services import qualifiche_doppie

    q = qualifiche_doppie.situazione()
    ids = {g["legacy_id"] for g in q["da_controllare"]} | {g["legacy_id"] for g in q["gruppi_copie"]}
    if ids:
        from .exports_hr import _nomi_legacy

        try:
            nomi = _nomi_legacy(ids)
        except Exception:
            logger.exception("Qualifiche doppie: nominativi non risolti")
            nomi = {}
        for g in q["da_controllare"] + q["gruppi_copie"]:
            g["nome"] = nomi.get(g["legacy_id"]) or nomi.get(str(g["legacy_id"])) or f"#{g['legacy_id']}"
    return q


def _prima_assunzione() -> list[dict]:
    return _con_nomi(fi.record_prima_assunzione())


def _con_nomi(gruppi: list[dict]) -> list[dict]:
    if gruppi:
        from .exports_hr import _nomi_legacy

        try:
            nomi = _nomi_legacy({g["legacy_id"] for g in gruppi})
        except Exception:
            logger.exception("Prima dell'assunzione: nominativi non risolti")
            nomi = {}
        for g in gruppi:
            g["nome"] = nomi.get(g["legacy_id"]) or nomi.get(str(g["legacy_id"])) or f"#{g['legacy_id']}"
    return gruppi


def _copie_persona() -> list[dict]:
    gruppi = fi.record_copie_altra_persona()
    if gruppi:
        from .exports_hr import _nomi_legacy

        try:
            nomi = _nomi_legacy({g["legacy_id"] for g in gruppi} | {g["origine_id"] for g in gruppi})
        except Exception:
            logger.exception("Corsi copiati da un'altra persona: nominativi non risolti")
            nomi = {}
        for g in gruppi:
            for chiave, lid in (("nome", g["legacy_id"]), ("origine_nome", g["origine_id"])):
                g[chiave] = nomi.get(lid) or nomi.get(str(lid)) or f"#{lid}"
    return gruppi


_ESITO_SESSIONE = "fint_esito"


def _esito_in_pagina(sezione: str):
    """L'esito di un'azione resta scritto dentro il suo riquadro alla pagina successiva: l'avviso a
    comparsa sparisce dopo pochi secondi e una prova a secco, che non cambia niente, sembrava non
    aver fatto nulla. Dopo una prova la pagina rimette anche le spunte, pronte per l'esecuzione."""
    def decora(fn):
        @wraps(fn)
        def interno(request):
            risposta = fn(request)
            coda = getattr(getattr(request, "_messages", None), "_queued_messages", None) or []
            righe = [[m.level_tag or "info", str(m.message)] for m in coda]
            if righe:
                prova = (request.POST.get("azione") or "").endswith("_prova")
                request.session[_ESITO_SESSIONE] = {
                    "sezione": sezione,
                    "righe": righe,
                    "prova": prova,
                    "ids": [int(x) for x in request.POST.getlist("record_id") if str(x).isdigit()] if prova else [],
                    "con_attestato": prova and request.POST.get("con_attestato") == "1",
                }
            return risposta
        return interno
    return decora


@_esito_in_pagina("copie-persona")
def _copie_azione(request):
    """Corsi copiati da un'altra persona: prova a secco o sistemazione con motivo (foto prima)."""
    torna = reverse("anagrafica:formazione_integrita") + "#copie-persona"
    esegui = request.POST.get("azione") == "copie_sistema"
    ids = [int(x) for x in request.POST.getlist("record_id") if str(x).isdigit()]
    if not ids:
        messages.error(request, "Seleziona almeno un completamento.")
        return redirect(torna)
    motivo = (request.POST.get("motivo") or "").strip()
    if esegui and not motivo:
        messages.error(request, "Scrivi il motivo.")
        return redirect(torna)
    record = list(TrainingEmployeeRecord.tutti.filter(pk__in=ids).select_related("corso", "sessione"))
    esito = fi.sistema_copie(record, request.user, motivo, commit=esegui,
                             con_attestato=request.POST.get("con_attestato") == "1")
    _audit_formazione(request, "integrita_copie_persona_sistema" if esegui else "integrita_copie_persona_prova",
                      {"record": ids[:200], "annullati": esito["annullati"], "spostati": esito["spostati"],
                       "da_annullare": esito["da_annullare"], "da_spostare": esito["da_spostare"],
                       "attestati": esito["attestati"], "iscrizioni": esito["iscrizioni"], "motivo": motivo,
                       "foto": esito["foto"],
                       "saltati": len(esito["saltati"]), "presenze_spostate": esito["presenze_spostate"],
                       "presenze_tolte": esito["presenze_tolte"]})
    n_ann, n_sp = esito["da_annullare"], esito["da_spostare"]
    dettaglio = (f"{esito['persone']} person{'a' if esito['persone'] == 1 else 'e'}"
                 + (f"; {esito['attestati']} con attestato già emesso" if esito["attestati"] else "")
                 + (f"; {esito['iscrizioni']} iscrizion{'e' if esito['iscrizioni'] == 1 else 'i'} senza completamento "
                    "a «Ritirato»" if esito["iscrizioni"] else "")
                 + f"; presenze a registro: {esito['presenze_spostate']} alla persona giusta, "
                   f"{esito['presenze_tolte']} tolte perché la persona giusta le ha già")
    if esegui:
        if n_ann or n_sp:
            messages.success(request, f"{n_ann} completament{'o' if n_ann == 1 else 'i'} annullat{'o' if n_ann == 1 else 'i'}, "
                                      f"{n_sp} passat{'o' if n_sp == 1 else 'i'} alla persona giusta ({dettaglio}). "
                                      "La foto di prima è in «Foto dei dati»: si può ripristinare.")
    else:
        messages.info(request, f"Prova a secco, niente è stato modificato: {n_ann} completament{'o' if n_ann == 1 else 'i'} "
                               f"verrebbero annullati, {n_sp} passerebbero alla persona giusta ({dettaglio}).")
    if esito["saltati"]:
        motivi: dict[str, int] = {}
        for _pk, m in esito["saltati"]:
            motivi[m] = motivi.get(m, 0) + 1
        messages.warning(request, "Non toccati: " + "; ".join(f"{k}: {v}" for k, v in motivi.items()))
    return redirect(torna)


@_esito_in_pagina("prima-assunzione")
def _prima_azione(request):
    """Completamenti fuori dal periodo di lavoro selezionati (prima dell'ingresso o dopo la cessazione):
    «va bene così», prova a secco o annullamento con motivo (foto prima)."""
    torna = reverse("anagrafica:formazione_integrita") + "#prima-assunzione"
    azione = request.POST.get("azione")
    ids = [int(x) for x in request.POST.getlist("record_id") if str(x).isdigit()]
    if not ids:
        messages.error(request, "Seleziona almeno un completamento.")
        return redirect(torna)
    motivo = (request.POST.get("motivo") or "").strip()
    if azione == "prima_ok":
        n = fi.conferma_prima_assunzione(ids, request.user, motivo)
        _audit_formazione(request, "integrita_prima_assunzione_ok", {"record": ids[:200], "fatti": n, "nota": motivo})
        messages.success(request, f"{n} completament{'o' if n == 1 else 'i'} confermat{'o' if n == 1 else 'i'}: "
                                  "non tornano più in questo controllo.")
        return redirect(torna)
    if azione == "prima_annulla" and not motivo:
        messages.error(request, "Scrivi il motivo dell'annullamento.")
        return redirect(torna)
    record = list(TrainingEmployeeRecord.objects.filter(pk__in=ids).select_related("corso", "sessione"))
    esito = fi.annulla_fuori_rapporto(record, request.user, motivo, commit=azione == "prima_annulla")
    _audit_formazione(request, "integrita_prima_assunzione_annulla" if azione == "prima_annulla"
                      else "integrita_fuori_rapporto_prova",
                      {"record": ids[:200], "fatti": esito["annullati"], "da_annullare": esito["da_annullare"],
                       "motivo": motivo, "foto": esito["foto"], "saltati": len(esito["saltati"])})
    n = esito["annullati"] if azione == "prima_annulla" else esito["da_annullare"]
    dettaglio = (f"{esito['prima']} prima dell'ingresso in azienda, {esito['dopo']} dopo la cessazione, "
                 f"{esito['persone']} person{'a' if esito['persone'] == 1 else 'e'}")
    if azione == "prima_annulla":
        if n:
            messages.success(request, f"{n} completament{'o' if n == 1 else 'i'} annullat{'o' if n == 1 else 'i'} "
                                      f"({dettaglio}). La foto di prima è in «Foto dei dati»: si può ripristinare.")
    else:
        messages.info(request, f"Prova a secco, niente è stato modificato: verrebbero annullati {n} completament"
                               f"{'o' if n == 1 else 'i'} ({dettaglio}).")
    if esito["saltati"]:
        motivi: dict[str, int] = {}
        for _pk, m in esito["saltati"]:
            motivi[m] = motivi.get(m, 0) + 1
        messages.warning(request, "Non toccati: " + "; ".join(f"{k}: {v}" for k, v in motivi.items()))
    return redirect(torna)


@_esito_in_pagina("futuri")
def _futuri_azione(request):
    """Date da correggere selezionate: prova a secco, data reale (ultima presenza, foto prima) o annullamento."""
    azione = request.POST.get("azione")
    torna = reverse("anagrafica:formazione_integrita") + "#futuri"
    ids = [int(x) for x in request.POST.getlist("record_id") if str(x).isdigit()]
    if not ids:
        messages.error(request, "Seleziona almeno un completamento.")
        return redirect(torna)
    motivo = (request.POST.get("motivo") or "").strip()
    if azione == "futuri_annulla" and not motivo:
        messages.error(request, "Scrivi il motivo dell'annullamento.")
        return redirect(torna)
    if azione == "futuri_ok":
        esito = fi.conferma_date_fine(ids, request.user, motivo)
        _audit_formazione(request, "integrita_futuri_ok", {"record": ids[:200], "confermati": esito["confermati"],
                                                           "nota": motivo, "saltati": len(esito["saltati"])})
        n = esito["confermati"]
        if n:
            messages.success(request, f"{n} completament{'o' if n == 1 else 'i'} di {esito['persone']} person"
                                      f"{'a' if esito['persone'] == 1 else 'e'}: la data di fine corso resta e non "
                                      "tornano più in questo controllo.")
        if esito["saltati"]:
            conta: dict[str, int] = {}
            for _pk, m in esito["saltati"]:
                conta[m] = conta.get(m, 0) + 1
            messages.warning(request, "Non toccati: " + "; ".join(f"{v} · {k}" for k, v in conta.items()))
        return redirect(torna)
    record = list(TrainingEmployeeRecord.objects.filter(pk__in=ids).select_related("corso", "sessione"))
    if azione in ("futuri_prova", "futuri_data"):
        esito = fi.porta_alle_date_reali(record, request.user, commit=azione == "futuri_data")
        _audit_formazione(request, f"integrita_{azione}", {"record": ids[:200], "da_correggere": esito["da_correggere"],
                                                            "corretti": esito["corretti"], "foto": esito["foto"],
                                                            "saltati": len(esito["saltati"])})
        n = esito["corretti"] if azione == "futuri_data" else esito["da_correggere"]
        testo = (f"{n} completament{'o' if n == 1 else 'i'} di {esito['persone']} person"
                 f"{'a' if esito['persone'] == 1 else 'e'}")
        if azione == "futuri_data":
            if n:
                messages.success(request, f"{testo} portati alla data reale (ultima presenza); scadenze ricalcolate. "
                                          "Foto salvata: si ripristina da «Foto dei dati».")
        else:
            messages.info(request, f"Prova a secco: {testo} verrebbero portati alla data reale. Niente è cambiato.")
        if esito["saltati"]:
            conta = {}
            for _pk, m in esito["saltati"]:
                conta[m.split(":")[0]] = conta.get(m.split(":")[0], 0) + 1
            messages.warning(request, "Non toccati: " + "; ".join(f"{v} {k}" for k, v in conta.items()))
        return redirect(torna)
    fatti = 0
    saltati = []
    for r in record:
        try:
            fi.annulla_record(r, request.user, motivo)
            fatti += 1
        except (ValueError, fi.EdizioneChiusa) as exc:
            saltati.append(f"{r.course_code_snapshot or r.pk}: {exc}")
    _audit_formazione(request, f"integrita_{azione}", {"record": ids[:200], "fatti": fatti, "motivo": motivo})
    if fatti:
        messages.success(request, f"{fatti} completament{'o' if fatti == 1 else 'i'} annullat{'o' if fatti == 1 else 'i'}.")
    if saltati:
        messages.warning(request, "Non toccati: " + "; ".join(saltati[:8]))
    return redirect(torna)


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
