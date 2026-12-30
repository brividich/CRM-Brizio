"""Viste anagrafica — Formazione: corsi, edizioni, piani, attestati, ricerca.

Spacchettamento di ``anagrafica/views.py`` (18/10/2026): le funzioni condivise stanno in
``_helpers`` e si chiamano ``_helpers.nome`` così i test patchano un solo punto.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q
from django.http import (
    HttpResponse, JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
# Alias esplicito: in questo file `timezone` è già importato dentro varie
# funzioni (come `tz`/`_tz`) e `datetime.timezone` è un'altra cosa ancora.
from django.utils import timezone as django_timezone
from django.views.decorators.http import require_POST

from django.contrib.auth.decorators import login_required
from core import naming
from core.csv_export import safe_csv_writer
from core.legacy_utils import get_legacy_user, is_legacy_admin

from ..forms import (
    AttestatoFormazioneConfigForm,
    ElearningConfigForm,
    TrainingCompletamentoDirettoForm,
    TrainingCompletionRuleForm,
    TrainingCourseDependencyForm,
    TrainingCourseForm,
    TrainingCourseVersionForm,
    TrainingDividiGruppiForm,
    TrainingEnrollmentEditForm,
    TrainingInstructorForm,
    TrainingLessonForm,
    TrainingLezioniGeneraForm,
    TrainingPlanForm,
    TrainingProviderDocumentForm,
    TrainingProviderForm,
    TrainingRequirementRuleForm,
    TrainingSessioneUnicaForm,
    TrainingSessionForm,
    TrainingSlideForm,
    TrainingQuizQuestionForm,
    TrainingQuizOptionForm,
)
from ..models import (
    DipendenteAnagraficaAziendale,
    DocumentoDipendente,
    TipoQualifica,
    TipoVisitaMedica,
)
from ..models_formazione import (
    AttestatoFormazioneConfig,
    ElearningConfig,
    TrainingAssignment,
    TrainingAttachment,
    TrainingCertificate,
    TrainingCompletionRule,
    TrainingCourse,
    TrainingCourseArgomento,
    TrainingCourseDependency,
    TrainingCourseVersion,
    TrainingDeadline,
    TrainingEmployeeRecord,
    TrainingEnrollment,
    TrainingInstructor,
    TrainingLesson,
    TrainingLessonAttendance,
    TrainingExportLog,
    TrainingPlan,
    TrainingProvider,
    TrainingProviderDocument,
    TrainingRequirementRule,
    TrainingSession,
    TrainingSessionArgomento,
    TrainingScanIntakeConfig,
    TrainingScanLog,
    TrainingSignatureSheet,
    TrainingSlide,
    TrainingQuizQuestion,
    TrainingQuizOption,
    TrainingElearningEnrollment,
)
from ..acl_bootstrap import (
    PERM_FORMAZIONE_APPROVE,
)
from core.upload_limits import DOCUMENT_MAX_BYTES, DOCUMENT_MAX_MB

from ..models_rischi import CategoriaCorso, EsposizioneRischio, FattoreRischio
from ..forms import (
    CategoriaCorsoForm,
    EsposizioneRischioForm,
    FattoreRischioForm,
)

from . import _helpers  # noqa: E402
from ..views_prepara_giornate import chiede_conferma, risponde_giornate, vuole_json
from core.permessi.impostazioni import impostazioni_o
from ..services.formazione_allegati import tipi as tipi_documento

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Attestato di formazione — foglio A4 autogenerato (layout email NOVICROM HUB)
# ---------------------------------------------------------------------------

@login_required
def attestato_formazione(request, record_id: int):
    """Attestato autogenerato per un singolo completamento corso.

    Foglio A4 stampabile nello stile delle email NOVICROM HUB (header navy con
    logo + banda arancio). Vale per corsi, qualifiche e formazione interna
    generica ("altro"): il tipo viene derivato dalla qualifica àncora del corso.
    Riporta i dati del corso e del dipendente e due blocchi firma —
    Responsabile del corso e Dipendente. Nulla viene scritto: l'attestato si
    autogenera dal record di completamento (campi snapshot per stabilità
    storica). La generazione è tracciata in `TrainingExportLog` (tipo ATTESTATO).
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la formazione.")
        return redirect("anagrafica:formazione_dashboard")

    record = get_object_or_404(
        TrainingEmployeeRecord.objects.select_related(
            "corso", "corso__piano", "corso__qualifica",
            "sessione", "sessione__docente",
        ),
        pk=record_id,
    )

    # Derivazione condivisa con il builder PDF (tipo, responsabile, nominativo,
    # sede, numero, dati anagrafici) — un'unica fonte di verità.
    from ..services.attestato_pdf import build_attestato_context, _documento_esistente
    ctx = build_attestato_context(record, request=request)
    legacy_id = ctx["legacy_id"]

    # Variante "stampa": layout sobrio a basso consumo d'inchiostro (B/N),
    # mantenendo la versione a colori come default.
    stile = (request.GET.get("stile") or "").strip().lower()
    is_stampa = stile == "stampa"
    template_name = (
        "anagrafica/pages/attestato_formazione_stampa.html" if is_stampa
        else "anagrafica/pages/attestato_formazione.html"
    )

    try:
        TrainingExportLog.objects.create(
            tipo="ATTESTATO",
            filtri_json={
                "record_id": record.pk,
                "legacy_anagrafica_id": legacy_id,
                "formato": "attestato_stampa_html" if is_stampa else "attestato_html",
            },
            righe_esportate=1,
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore registrazione TrainingExportLog per attestato record %s", record_id)

    return render(request, template_name, {
        **ctx,
        "stile": stile,
        "can_edit": _helpers._can_edit_formazione(request),
        "doc_archiviato": _documento_esistente(record),
    })


@login_required
def attestato_impostazioni(request):
    """Impostazioni del template attestato di formazione (singleton).

    Gestione dei testi fissi (intestazioni, formule, etichette firma, nota
    legale, logo) e del toggle privacy dei dati personali, da Impostazioni
    Anagrafica HR. Gated dallo stesso permesso di modifica della formazione.
    """
    if not impostazioni_o(request, "formazione", _helpers._can_edit_formazione):
        messages.error(request, "Non hai i permessi per modificare le impostazioni della formazione.")
        return redirect("anagrafica:formazione_dashboard")

    from ..services.attestato_pdf import RIFERIMENTO_TIPO, archivia_attestato

    cfg = AttestatoFormazioneConfig.get_instance()
    form = AttestatoFormazioneConfigForm(instance=cfg)

    if request.method == "POST":
        action = (request.POST.get("action") or "save").strip()

        # ── Azioni di gestione archivio report ───────────────────────────
        if action == "backfill":
            # Genera e archivia gli attestati mancanti per i completamenti
            # esistenti (idempotente, bounded). Fail-safe per singolo record.
            mancanti = list(
                TrainingEmployeeRecord.objects.exclude(
                    pk__in=DocumentoDipendente.objects.filter(
                        oggetto_riferimento_tipo=RIFERIMENTO_TIPO, oggetto_riferimento_id__isnull=False,
                    ).values_list("oggetto_riferimento_id", flat=True)
                ).order_by("-data_completamento", "-id")[:500]
            )
            ok = err = 0
            for rec in mancanti:
                try:
                    archivia_attestato(rec, cfg=cfg, user=request.user)
                    ok += 1
                except Exception:
                    err += 1
                    logger.exception("Backfill attestato fallito per record %s", rec.pk)
            messages.success(
                request,
                f"Archiviazione completata: {ok} attestati generati"
                + (f", {err} errori" if err else "")
                + (". Limite di 500 per esecuzione: rilancia se restano completamenti." if len(mancanti) >= 500 else "."),
            )
            return redirect("anagrafica:attestato_impostazioni")

        if action == "purge":
            qs = DocumentoDipendente.objects.filter(oggetto_riferimento_tipo=RIFERIMENTO_TIPO)
            n = qs.count()
            for doc in qs:
                try:
                    doc.file.delete(save=False)
                except Exception:
                    logger.warning("File attestato non eliminabile (doc %s)", doc.pk, exc_info=True)
            qs.delete()
            try:
                from core.audit import log_action
                log_action(request, "ATTESTATI_ARCHIVIO_PURGE", "anagrafica", {"eliminati": n})
            except Exception:
                logger.warning("Audit ATTESTATI_ARCHIVIO_PURGE fallito", exc_info=True)
            messages.success(request, f"Archivio attestati svuotato: {n} documenti eliminati.")
            return redirect("anagrafica:attestato_impostazioni")

        # ── Salvataggio impostazioni (default) ───────────────────────────
        form = AttestatoFormazioneConfigForm(request.POST, instance=cfg)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.updated_by = request.user
            obj.save()
            messages.success(request, "Impostazioni attestato salvate.")
            return redirect("anagrafica:attestato_impostazioni")
        messages.error(request, "Controlla i campi evidenziati.")

    # Statistiche archivio (per la sezione "Gestione report salvati").
    from datetime import timedelta as _timedelta
    arch_qs = DocumentoDipendente.objects.filter(oggetto_riferimento_tipo=RIFERIMENTO_TIPO)
    n_archiviati = arch_qs.count()
    ultimo = arch_qs.order_by("-created_at").values_list("created_at", flat=True).first()
    n_completamenti = TrainingEmployeeRecord.objects.count()
    # «Da archiviare»: gli stessi completamenti che il pulsante di backfill genera
    # (senza documento archiviato). La differenza completamenti − archiviati
    # sbagliava con doppioni o documenti di completamenti eliminati.
    n_mancanti = TrainingEmployeeRecord.objects.exclude(
        pk__in=arch_qs.filter(oggetto_riferimento_id__isnull=False)
        .values_list("oggetto_riferimento_id", flat=True)
    ).count()

    # Stato conservazione GDPR (retention_until calcolata su DocumentoDipendente).
    # Il command `cleanup_expired_documents` elimina solo i doc scaduti di cessati.
    _oggi = django_timezone.localdate()
    n_retention_scaduta = arch_qs.filter(retention_until__lt=_oggi).count()
    n_retention_vicina = arch_qs.filter(
        retention_until__gte=_oggi, retention_until__lte=_oggi + _timedelta(days=90)
    ).count()

    # Record di esempio per il pulsante "anteprima" (il più recente disponibile).
    sample = TrainingEmployeeRecord.objects.order_by("-data_completamento", "-id").first()
    return render(request, "anagrafica/pages/attestato_impostazioni.html", {
        "form": form,
        "cfg": cfg,
        "sample_record_id": sample.pk if sample else None,
        "n_archiviati": n_archiviati,
        "n_completamenti": n_completamenti,
        "n_mancanti": n_mancanti,
        "ultimo_archiviato": ultimo,
        "n_retention_scaduta": n_retention_scaduta,
        "n_retention_vicina": n_retention_vicina,
    })


@login_required
@require_POST
def attestato_salva_box(request, record_id: int):
    """Genera e salva (manualmente) l'attestato nel box documenti del dipendente.

    Pulsante «💾 Salva nel box» dalla pagina attestato. Forza la rigenerazione
    così l'utente ottiene sempre la versione aggiornata. Gated dal permesso di
    modifica formazione (scrive nello spazio documenti del dipendente).
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per archiviare gli attestati.")
        return redirect("anagrafica:attestato_formazione", record_id=record_id)

    record = get_object_or_404(TrainingEmployeeRecord, pk=record_id)
    from ..services.attestato_pdf import archivia_attestato
    try:
        doc = archivia_attestato(record, user=request.user, force=True)
        messages.success(
            request,
            f"Attestato archiviato nel box del dipendente ({doc.nome_originale}).",
        )
    except Exception:
        logger.exception("Archiviazione manuale attestato fallita per record %s", record_id)
        messages.error(request, "Errore durante l'archiviazione dell'attestato.")
    return redirect("anagrafica:attestato_formazione", record_id=record_id)


@login_required
def attestato_report_export(request):
    """Esporta in CSV l'elenco degli attestati archiviati (riepilogo audit).

    Gated dal permesso di visualizzazione formazione. Nessun dato sanitario;
    contiene riferimento dipendente, corso e metadati del documento.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per esportare i report.")
        return redirect("anagrafica:attestato_impostazioni")

    from ..services.attestato_pdf import RIFERIMENTO_TIPO

    nomi_map = _helpers._build_nomi_map()
    docs = list(
        DocumentoDipendente.objects
        .filter(oggetto_riferimento_tipo=RIFERIMENTO_TIPO)
        .select_related("cartella")
        .order_by("-created_at")[:5000]
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="attestati_archiviati.csv"'
    response.write("﻿")  # BOM per Excel
    writer = safe_csv_writer(response, delimiter=";")
    writer.writerow([
        "Documento ID", "Dipendente", "ID anagrafica", "Record completamento",
        "Cartella", "Nome file", "Dimensione (KB)", "Archiviato il", "Conservare fino al",
    ])
    for d in docs:
        writer.writerow([
            d.pk,
            nomi_map.get(d.legacy_anagrafica_id, f"#{d.legacy_anagrafica_id}"),
            d.legacy_anagrafica_id,
            d.oggetto_riferimento_id or "",
            d.cartella.nome if d.cartella else "",
            d.nome_originale,
            round((d.dimensione_bytes or 0) / 1024, 1),
            d.created_at.strftime("%d-%m-%Y %H:%M") if d.created_at else "",
            d.retention_until.strftime("%d-%m-%Y") if d.retention_until else "",
        ])

    try:
        TrainingExportLog.objects.create(
            tipo="ATTESTATO",
            filtri_json={"formato": "archivio_csv", "righe": len(docs)},
            righe_esportate=len(docs),
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog export archivio attestati")
    return response


@login_required
@require_POST
def formazione_sessione_attestati(request, sessione_id: int):
    """Genera e archivia nel box gli attestati di tutti i completati della sessione.

    Comodo a fine edizione: un click produce gli attestati PDF di tutti i
    `TrainingEmployeeRecord` della sessione e li salva nel box documenti
    (idempotente). Gated dal permesso di modifica formazione.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per archiviare gli attestati.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)

    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    records = list(TrainingEmployeeRecord.objects.filter(sessione=sessione))
    from ..services.attestato_pdf import archivia_attestato

    ok = err = 0
    for rec in records:
        try:
            archivia_attestato(rec, user=request.user)
            ok += 1
        except Exception:
            err += 1
            logger.exception(
                "Archiviazione attestato sessione %s record %s fallita", sessione_id, rec.pk
            )

    if not records:
        messages.info(
            request,
            "Nessun completamento registrato per questa edizione: nessun attestato da archiviare.",
        )
    else:
        messages.success(
            request,
            f"Attestati archiviati nel box: {ok}" + (f", {err} errori" if err else "") + ".",
        )
    return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)


# ---------------------------------------------------------------------------
# Allegati formazione: registro firme firmato (sessione / lezione) e materiale
# ---------------------------------------------------------------------------

@login_required
@require_POST
def formazione_allegato_upload(request, sessione_id: int):
    """Carica un allegato (registro firme firmato/materiale) di sessione o lezione.

    Storage privato fuori webroot. Se ``lezione_id`` è valorizzato l'allegato è
    legato alla singola lezione, altrimenti all'intera sessione. Gated dal
    permesso di modifica formazione. Foglio firme = dato personale: come gli
    altri documenti HR, scaricabile solo dalla view protetta.

    Il gemello ``formazione_corso_allegato_upload`` carica al livello di CORSO
    passando per lo stesso codice: una sola validazione di formato, dimensione e
    MIME, un solo audit.
    """
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    if not _helpers._can_edit_formazione(request):
        if vuole_json(request):
            return JsonResponse({"errore": "Non hai i permessi per caricare documenti."}, status=403)
        messages.error(request, "Non hai i permessi per caricare allegati.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)

    lezione = None
    lezione_raw = (request.POST.get("lezione_id") or "").strip()
    if lezione_raw.isdigit():
        lezione = TrainingLesson.objects.filter(pk=int(lezione_raw), sessione=sessione).first()

    from ..services import formazione_allegati as doc
    giornate: list[int] = []
    from ..views_allegati import risposta_documenti
    json_ = vuole_json(request)
    files = request.FILES.getlist("file")
    creati, errori = [], ["Seleziona un file da caricare."]
    if files:
        try:
            if request.POST.getlist("giornate"):  # più giornate insieme
                lezione_id, giornate = doc.posto(sessione, request.POST.getlist("giornate"))
                lezione = sessione.lezioni.filter(pk=lezione_id).first() if lezione_id else None
            creati, errori = doc.carica(
                sessione, files, request.user, lezione=lezione, giornate=giornate, descrizione=request.POST.get("descrizione") or "",
                tipo=doc.tipo_valido(request.POST.get("tipo"), TrainingAttachment.Tipo.REGISTRO_FIRMATO))
        except doc.AllegatoError as exc:
            errori = [str(exc)]
    from core.audit import log_action
    for att in creati:
        log_action(request, "FORMAZIONE_ALLEGATO_UPLOAD", "anagrafica", {
            "attachment_id": att.pk, "sessione_id": sessione_id,
            "lezione_id": lezione.pk if lezione else None, "giornate": giornate, "tipo": att.tipo,
            "nome_originale": att.nome_originale,
        })
    testo = ("" if not creati else f"Allegato «{creati[0].nome_originale}» caricato." if len(creati) == 1
             else f"{len(creati)} documenti caricati.")
    if json_:
        if not creati:
            return JsonResponse({"errore": " ".join(errori)}, status=400)
        testo = f"{testo[:-1]} come «{creati[0].get_tipo_display()}»."
        return risposta_documenti(request, sessione, testo, errori)
    for e in errori:
        messages.error(request, e)
    if testo:
        messages.success(request, testo)
    if lezione is not None:
        return redirect("anagrafica:formazione_lezione_presenze", sessione_id=sessione_id, lezione_id=lezione.pk)
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_allegato_delete(request, attachment_id: int):
    att = get_object_or_404(
        TrainingAttachment.objects.select_related("corso", "sessione", "lezione"),
        pk=attachment_id,
    )
    corso_id = att.corso_id
    sessione_id = att.sessione_id
    lezione_id = att.lezione_id

    def _back():
        if corso_id:
            return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
        if lezione_id:
            return redirect(
                "anagrafica:formazione_lezione_presenze",
                sessione_id=sessione_id, lezione_id=lezione_id,
            )
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)

    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare allegati.")
        return _back()
    if att.sessione_id and att.sessione.is_chiusa:
        # Il registro firmato di un'edizione chiusa è l'evidenza degli attestati.
        from ..services.formazione_integrita import motivo_blocco_edizione
        messages.error(request, motivo_blocco_edizione(att.sessione))
        return _back()
    nome = att.nome_originale
    att.delete()
    try:
        from core.audit import log_action
        log_action(request, "FORMAZIONE_ALLEGATO_ELIMINATO", "anagrafica", {
            "attachment_id": attachment_id, "corso_id": corso_id,
            "sessione_id": sessione_id,
            "lezione_id": lezione_id, "nome_originale": nome,
        })
    except Exception:
        logger.warning("Audit FORMAZIONE_ALLEGATO_ELIMINATO fallito", exc_info=True)
    messages.success(request, "Allegato eliminato.")
    return _back()


@login_required
def formazione_allegato_download(request, attachment_id: int):
    """Scarica un allegato formazione dallo storage privato (ACL + audit)."""
    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    att = get_object_or_404(TrainingAttachment, pk=attachment_id)
    if not att.file:
        return HttpResponse("File non disponibile.", status=404)
    try:
        from core.audit import log_action
        log_action(request, "FORMAZIONE_ALLEGATO_DOWNLOAD", "anagrafica", {
            "attachment_id": att.pk, "tipo": att.tipo, "corso_id": att.corso_id,
            "sessione_id": att.sessione_id, "lezione_id": att.lezione_id,
        })
    except Exception:
        logger.warning("Audit FORMAZIONE_ALLEGATO_DOWNLOAD fallito", exc_info=True)
    from django.http import FileResponse
    try:
        fh = att.file.open("rb")
    except FileNotFoundError:
        return HttpResponse("File non trovato sul server.", status=404)
    filename = att.nome_originale or f"allegato_{att.pk}.bin"
    # ``?vista=1``: anteprima nella pagina, solo per i tipi sicuri (PDF e immagini).
    vista = request.GET.get("vista") == "1"
    resp = FileResponse(fh, as_attachment=not vista, filename=filename)
    from core.download_security import harden_file_response
    return harden_file_response(resp, filename, inline=vista)


@login_required
@require_POST
def formazione_corso_allegato_upload(request, corso_id: int):
    """Carica il materiale **del corso**: dispense, programma, modulistica.

    E\' il materiale "madre": ogni nuova edizione se lo ritrova proposto in copia
    (spunta ``proponi_a_nuova_edizione``). Stesse regole degli allegati di
    edizione — storage privato fuori webroot, stesse estensioni/MIME ammessi,
    stesso audit.
    """
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per caricare allegati.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    tipo = (request.POST.get("tipo") or TrainingAttachment.Tipo.MATERIALE).strip()
    from ..services.formazione_allegati import tipo_valido
    tipo = tipo_valido(tipo, TrainingAttachment.Tipo.MATERIALE)

    def _back():
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    uploaded = request.FILES.get("file")
    if not uploaded:
        messages.error(request, "Seleziona un file da caricare.")
        return _back()
    # SEC: tipo verificato dal contenuto, senza ripiego sul Content-Type del browser.
    from ..services.upload_documenti import UploadMimeValidationError, valida_documento
    try:
        mime = valida_documento(uploaded, _helpers._ALLOWED_DOC_EXTENSIONS)
    except UploadMimeValidationError as exc:
        messages.error(request, f"File rifiutato: {exc} Ammessi: PDF, immagini (JPG, PNG, WEBP), DOC/DOCX, XLS/XLSX.")
        return _back()

    att = TrainingAttachment(
        corso=corso,
        tipo=tipo,
        proponi_a_nuova_edizione=(request.POST.get("proponi") or "1") not in ("0", "", "off"),
        nome_originale=uploaded.name[:255],
        tipo_mime=mime,
        dimensione_bytes=uploaded.size,
        descrizione=(request.POST.get("descrizione") or "").strip()[:300],
        titolo=(request.POST.get("titolo") or "").strip()[:200],
        # Dispense e programmi visibili ai dipendenti se spuntato (mai i registri firme).
        visibile_dipendenti=(tipo != TrainingAttachment.Tipo.REGISTRO_FIRMATO
                             and request.POST.get("visibile") in ("1", "on")),
        solo_chi_ha_corso=request.POST.get("solo_chi_ha_corso") in ("1", "on"),
        richiedi_lettura=request.POST.get("richiedi_lettura") in ("1", "on"),
        created_by=request.user,
        created_by_display=request.user.get_full_name() or request.user.username,
    )
    att.file = uploaded
    att.save()
    if att.is_pdf:
        from ..services.dispense import estrai_testo
        estrai_testo(att)
    try:
        from core.audit import log_action
        log_action(request, "FORMAZIONE_ALLEGATO_UPLOAD", "anagrafica", {
            "attachment_id": att.pk, "corso_id": corso_id, "tipo": tipo,
            "nome_originale": att.nome_originale,
        })
    except Exception:
        logger.warning("Audit FORMAZIONE_ALLEGATO_UPLOAD fallito", exc_info=True)
    messages.success(request, f"Allegato «{att.nome_originale}» caricato sul corso.")
    return _back()


# ---------------------------------------------------------------------------
# Report rapidi del corso (CSV iscritti, attestati ZIP, fogli firme PDF)
# ---------------------------------------------------------------------------

@login_required
def formazione_corso_report_iscritti_csv(request, corso_id: int):
    """CSV delle persone del corso: stesse righe e stesso stato della scheda, ex dipendenti marcati."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per esportare i report.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)

    # Stesse persone e stesso stato della scheda corso (formazione_catalogo.persone_del_corso +
    # stati_persona_corso); gli ex dipendenti in fondo, marcati.
    from ..services import formazione_catalogo as _cat
    pers = _cat.persone_del_corso(corso)
    nomi, ordine = _cat.nomi_e_ordine()

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="corso_{corso.codice}_persone.csv"'
    response.write("\ufeff")
    writer = safe_csv_writer(response, delimiter=";")
    writer.writerow(["Dipendente", "ID anagrafica", "In forza", "Stato", "Edizioni", "Completamenti",
                     "Completamenti idonei", "% presenza", "Idoneo", "Ultimo completamento", "Scadenza"])
    righe = sorted(pers["ids"], key=lambda lid: (lid in pers["cessati"], ordine.get(lid, f"#{lid}").casefold()))
    for lid in righe:
        st = pers["stati"].get(lid)
        rec = st.record if st is not None else None
        perc = pers["presenza"].get(lid)
        writer.writerow([
            nomi.get(lid, f"#{lid}"), lid, "No (ex dipendente)" if lid in pers["cessati"] else "Sì",
            st.etichetta if st is not None else "", pers["n_sessioni"].get(lid, 0),
            pers["n_completamenti"].get(lid, 0), pers["n_idonei"].get(lid, 0),
            perc if perc is not None else "",
            "" if rec is None else ("Sì" if rec.idoneo else "No"),
            rec.data_completamento.strftime("%d-%m-%Y") if rec is not None and rec.data_completamento else "",
            rec.data_scadenza.strftime("%d-%m-%Y") if rec is not None and rec.data_scadenza else "",
        ])

    try:
        TrainingExportLog.objects.create(
            tipo="CORSI", filtri_json={"corso_id": corso.pk, "formato": "iscritti_csv"},
            righe_esportate=len(righe), generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog export iscritti corso")
    return response


@login_required
def formazione_corso_attestati_zip(request, corso_id: int):
    """ZIP con l'attestato PDF dell'ultimo completamento valido (idoneo, non scaduto) di ogni persona."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per esportare gli attestati.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)

    import io
    import zipfile
    from ..services.attestato_pdf import build_attestato_pdf_bytes, build_attestato_context

    # Solo completamenti idonei e, per persona, l'ultimo valido (non scaduto): un non idoneo non ha
    # attestato e un attestato rinnovato sostituisce il precedente.
    oggi = django_timezone.localdate()
    records, visti = [], set()
    for rec in (TrainingEmployeeRecord.objects
                .filter(corso=corso, idoneo=True)
                .filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gte=oggi))
                .select_related("corso", "corso__piano", "corso__qualifica", "sessione", "sessione__docente")
                .order_by("-data_completamento", "-id")):
        if rec.legacy_anagrafica_id in visti:
            continue
        visti.add(rec.legacy_anagrafica_id)
        records.append(rec)
    if not records:
        messages.info(request, "Nessun completamento valido da esportare per questo corso.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    nomi = _helpers._build_nomi_map()
    buf = io.BytesIO()
    ok = err = 0
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for rec in records:
            try:
                pdf = build_attestato_pdf_bytes(rec)
                try:
                    numero = build_attestato_context(rec)["numero_display"]
                except Exception:
                    numero = f"FORM-{rec.pk:05d}"
                nome_dip = nomi.get(rec.legacy_anagrafica_id, f"dip{rec.legacy_anagrafica_id}")
                base = f"{numero}_{nome_dip}".replace("/", "-").replace(" ", "_")[:120]
                fname = f"{base}.pdf"
                i = 2
                while fname in used_names:
                    fname = f"{base}_{i}.pdf"
                    i += 1
                used_names.add(fname)
                zf.writestr(fname, pdf)
                ok += 1
            except Exception:
                err += 1
                logger.exception("Attestato ZIP corso %s record %s fallito", corso_id, rec.pk)

    if not ok:
        messages.error(request, "Generazione attestati fallita per tutti i record.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    try:
        TrainingExportLog.objects.create(
            tipo="ATTESTATO", filtri_json={"corso_id": corso.pk, "formato": "attestati_zip", "ok": ok, "err": err},
            righe_esportate=ok, generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog export attestati ZIP")

    resp = HttpResponse(buf.getvalue(), content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="attestati_{corso.codice}.zip"'
    return resp


@login_required
def formazione_corso_registri_pdf(request, corso_id: int):
    """PDF del foglio firme (vuoto) delle prossime lezioni del corso (sessioni pianificate o in corso)."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per generare i report.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    from ..services.attestato_pdf import build_registri_corso_pdf_bytes
    try:
        pdf = build_registri_corso_pdf_bytes(corso)
    except Exception:
        logger.exception("Errore generazione fogli firme corso %s", corso_id)
        messages.error(request, "Errore nella generazione dei fogli firme.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    try:
        TrainingExportLog.objects.create(
            tipo="REPORT_FIRMA", filtri_json={"corso_id": corso.pk, "formato": "fogli_firme_corso_pdf"},
            righe_esportate=0, generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog fogli firme corso")
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="fogli_firme_{corso.codice}.pdf"'
    return resp


# ============================================================================
# FORMAZIONE HR — Dashboard (PATCH-02)
# ============================================================================

# Stato della scadenza → segmento della barra di copertura. VALIDO e UNA_TANTUM
# (completato una volta, senza rinnovo) sono entrambi «in regola».
_COPERTURA_SEGMENTI = {
    "VALIDO": "ok", "UNA_TANTUM": "ok", "IN_SCADENZA_90": "s90",
    "IN_SCADENZA_30": "s30", "SCADUTO": "ko", "MAI_FREQUENTATO": "mai",
}


def _copertura_corsi_obbligatori(oggi, filtro_centro=None, visibili=None) -> list[dict]:
    """Una riga per corso con scadenze obbligatorie: quante persone sono in regola,
    in scadenza, scadute o mai formate (dalla cache TrainingDeadline, come i KPI)
    e la prossima sessione pianificata. Ordinata dal corso più scoperto."""
    conteggi: dict[int, dict[str, int]] = {}
    base = TrainingDeadline.objects.filter(is_required=True)
    if filtro_centro is not None:
        base = filtro_centro.applica(base)
    base = _helpers._filtra_ambito(base, visibili)
    righe = base.values("corso_id", "stato_scadenza").annotate(n=Count("id")).order_by()
    for r in righe:
        segmento = _COPERTURA_SEGMENTI.get(r["stato_scadenza"])
        if segmento:
            c = conteggi.setdefault(r["corso_id"], dict.fromkeys(("ok", "s90", "s30", "ko", "mai"), 0))
            c[segmento] += r["n"]
    if not conteggi:
        return []

    prossime: dict[int, TrainingSession] = {}
    for s in (
        TrainingSession.objects.filter(corso_id__in=conteggi, stato="PIANIFICATA", data_inizio__gte=oggi)
        .annotate(n_iscritti=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"))).order_by("data_inizio", "pk")
    ):
        prossime.setdefault(s.corso_id, s)

    out = []
    for corso in TrainingCourse.objects.filter(pk__in=conteggi, is_active=True).select_related("piano"):
        c = conteggi[corso.pk]
        totale = sum(c.values())
        if not totale:
            continue
        segmenti = [
            {"chiave": k, "n": c[k], "perc": round(c[k] * 100 / totale, 2)}
            for k in ("ok", "s90", "s30", "ko", "mai") if c[k]
        ]
        out.append({
            "corso": corso, "piano": corso.piano.nome if corso.piano_id else "",
            "totale": totale, "perc_ok": round(c["ok"] * 100 / totale), "segmenti": segmenti,
            "scoperti": c["ko"] + c["mai"] + c["s30"], **c,
            "prossima": prossime.get(corso.pk),
        })
    out.sort(key=lambda r: (-r["scoperti"], r["perc_ok"], r["corso"].titolo.casefold()))
    return out


def _piani_attivi(qs):
    """Piani «attivi» della tessera della dashboard e dell'elenco ``?stato=ATTIVO&attivi=1``."""
    return qs.filter(stato="ATTIVO", is_active=True)


def _corsi_attivi(qs):
    """Corsi «attivi» della tessera della dashboard e dell'elenco ``?stato=ATTIVO&attivi=1``."""
    return qs.filter(stato="ATTIVO", is_active=True)


@login_required
def formazione_dashboard(request):
    """Dashboard globale formazione HR.

    KPI letti da TrainingDeadline (cache ricalcolabile) e TrainingEmployeeRecord.
    Se TrainingDeadline è vuota (non ancora ricalcolata) i KPI scadenze sono 0
    e viene mostrato un banner informativo.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    # «Leggi un attestato»: stessa rotta (e stesso ACL) della dashboard.
    if request.GET.get("vista") == "leggi-attestato" or request.POST.get("azione") in ("leggi_attestato", "registra_attestato"):
        from ..views_lettura_attestati import gestisci

        return gestisci(request)

    from django.utils import timezone as _tz

    from ..services import centro_filtro

    oggi = _tz.localdate()
    filtro_centro = centro_filtro.leggi(request)
    # Ambito del ruolo (propri/team/tutti), come elenco dipendenti e scadenzario.
    visibili = _helpers._ambito_visibili(request)
    scadenze_qs = _helpers._filtra_ambito(filtro_centro.applica(TrainingDeadline.objects.all()), visibili)

    # KPI da TrainingEmployeeRecord (non dipende dalla cache): solo persone in forza,
    # gli ex dipendenti restano nello storico ma non sono «dipendenti con formazione».
    # Solo completamenti con esito idoneo (un «non idoneo» non è formazione fatta).
    cessati = _helpers._mai_candidati_ids()
    kpi_dipendenti_formazione = len({
        lid for lid in _helpers._filtra_ambito(
            filtro_centro.applica(TrainingEmployeeRecord.objects.filter(idoneo=True)), visibili)
        .values_list("legacy_anagrafica_id", flat=True).distinct()
        if lid and lid not in cessati
    })

    # KPI da TrainingDeadline (cache — può essere 0 se non ancora ricalcolata).
    # Stessi filtri dello scadenzario a cui portano le tessere.
    from ..services.training_deadline_service import STATO_MANCANTE, filtra_stato_scadenze

    # Solo obbligatori, come lo scadenzario (di default) a cui portano le tessere.
    kpi_scaduti         = filtra_stato_scadenze(scadenze_qs, "SCADUTO", solo_obbligatori=True).count()
    kpi_in_scadenza_30  = filtra_stato_scadenze(scadenze_qs, "IN_SCADENZA_30", solo_obbligatori=True).count()
    kpi_obbligatori_mancanti = filtra_stato_scadenze(
        scadenze_qs, STATO_MANCANTE, solo_obbligatori=True,
    ).count()

    # KPI catalogo: stessa condizione dei filtri «attivi» degli elenchi piani e corsi.
    kpi_piani_attivi = _piani_attivi(TrainingPlan.objects.all()).count()
    kpi_corsi_attivi = _corsi_attivi(TrainingCourse.objects.all()).count()

    # Scadenzario urgente TOP 20 (ordinato per urgenza crescente)
    # Solo corsi obbligatori: il riquadro vuoto dice «obbligatori in regola», quindi
    # non deve elencare corsi facoltativi (prima li mescolava).
    scadenze_raw = list(
        scadenze_qs
        .filter(is_required=True, stato_scadenza__in=["SCADUTO", "IN_SCADENZA_30", "IN_SCADENZA_90"])
        .select_related("corso", "corso__piano")
        .order_by("data_scadenza", "legacy_anagrafica_id")[:20]
    )
    nomi_map = _helpers._build_nomi_map()
    for d in scadenze_raw:
        d.dipendente_nome = nomi_map.get(d.legacy_anagrafica_id, f"#{d.legacy_anagrafica_id}")
        d.giorni = (d.data_scadenza - oggi).days if d.data_scadenza else None

    deadline_cache_empty = not TrainingDeadline.objects.exists()
    copertura_corsi = _copertura_corsi_obbligatori(oggi, filtro_centro, visibili)
    # Nessuna scadenza obbligatoria nella cache calcolata = nessun obbligo configurato
    # (non «tutti in regola»): stessa logica della pagina Copertura.
    nessun_obbligo = not deadline_cache_empty and not TrainingDeadline.objects.filter(is_required=True).exists()

    # Edizioni dei corsi: stessi numeri dell'elenco Sessioni a cui portano i link.
    from ..services import formazione_aula as _aula_dash
    edizioni_in_corso = TrainingSession.objects.filter(stato="IN_CORSO").count()
    edizioni_da_chiudere = _aula_dash.da_chiudere(oggi).count()

    return render(request, "anagrafica/pages/formazione_dashboard.html", {
        "filtro_centro": filtro_centro,
        "copertura_corsi": copertura_corsi,
        "copertura_piani": sorted({c["piano"] for c in copertura_corsi if c["piano"]}),
        "oggi": oggi,
        "can_edit_formazione": _helpers._can_edit_formazione(request),
        "kpi_dipendenti_formazione": kpi_dipendenti_formazione,
        "kpi_scaduti": kpi_scaduti,
        "kpi_in_scadenza_30": kpi_in_scadenza_30,
        "kpi_obbligatori_mancanti": kpi_obbligatori_mancanti,
        "STATO_MANCANTE": STATO_MANCANTE,
        "kpi_piani_attivi": kpi_piani_attivi,
        "kpi_corsi_attivi": kpi_corsi_attivi,
        "scadenze_urgenti": scadenze_raw,
        "deadline_cache_empty": deadline_cache_empty,
        "edizioni_in_corso": edizioni_in_corso,
        "edizioni_da_chiudere": edizioni_da_chiudere,
        "nessun_obbligo": nessun_obbligo,
    })


@login_required
def formazione_ricerca(request):
    """Ricerca globale formazione: corsi, sessioni, piani, qualifiche, docenti,
    aziende formative, argomenti del programma, dipendenti (libretto) e
    attestati. Un'unica casella dalla dashboard.

    Best-effort, limitata in righe: serve a "saltare" velocemente all'entità,
    non è un motore full-text. Gated dal permesso di visualizzazione formazione.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    q = (request.GET.get("q") or "").strip()
    risultati: dict[str, list] = {
        "corsi": [], "sessioni": [], "piani": [], "qualifiche": [],
        "istruttori": [], "aziende": [], "argomenti": [],
        "dipendenti": [], "attestati": [],
    }
    totale = 0
    if q:
        ql = q.lower()

        from django.db.models import Count as _Count, Prefetch as _Prefetch
        # Edizioni + lezioni precaricate per il sottoelenco espandibile,
        # sia in pagina risultati sia nella tendina (no query N+1).
        risultati["corsi"] = list(
            TrainingCourse.objects.select_related("piano", "ente_formativo")
            .filter(
                Q(titolo__icontains=q) | Q(codice__icontains=q) | Q(codice_precedente__icontains=q)
                | Q(ente_formativo__nome__icontains=q)
            )
            .annotate(n_sessioni=_Count("sessioni", distinct=True))
            .prefetch_related(
                _Prefetch(
                    "sessioni",
                    queryset=TrainingSession.objects.prefetch_related("lezioni").order_by("-data_inizio"),
                )
            )
            .order_by("titolo")[:25]
        )
        risultati["piani"] = list(
            TrainingPlan.objects.filter(Q(nome__icontains=q) | Q(codice__icontains=q))
            .annotate(n_corsi=_Count("corsi", distinct=True))
            .order_by("nome")[:25]
        )
        risultati["sessioni"] = list(
            TrainingSession.objects.select_related("corso", "corso__ente_formativo", "docente_ente")
            .filter(
                Q(codice_sessione__icontains=q) | Q(codice_precedente__icontains=q) | Q(corso__titolo__icontains=q)
                | Q(sede__icontains=q)
                | Q(docente__nome__icontains=q) | Q(docente_nome__icontains=q)
                | Q(docente_ente__nome__icontains=q)
                | Q(corso__ente_formativo__nome__icontains=q)
            )
            .annotate(n_iscritti=_Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True))
            .order_by("-data_inizio")[:25]
        )
        risultati["qualifiche"] = list(
            TipoQualifica.objects.filter(Q(nome__icontains=q) | Q(descrizione__icontains=q))
            .annotate(n_assegnazioni=_Count("assegnazioni", distinct=True))
            .order_by("nome")[:25]
        )

        # Docenti: si cercano per nome, ente (a catalogo o testo libero) ed email.
        # Le sessioni sono precaricate perché il risultato mostra "cosa ha
        # svolto": senza quelle, trovare il docente non dice ancora niente.
        risultati["istruttori"] = list(
            TrainingInstructor.objects.select_related("azienda")
            .filter(
                Q(nome__icontains=q)
                | Q(ragione_sociale__icontains=q)
                | Q(azienda__nome__icontains=q)
                | Q(email__icontains=q)
            )
            .annotate(
                n_sessioni=_Count("sessioni", distinct=True),
                n_lezioni=_Count("lezioni", distinct=True),
            )
            .prefetch_related(
                _Prefetch(
                    "sessioni",
                    queryset=TrainingSession.objects.select_related("corso").order_by("-data_inizio"),
                )
            )
            .order_by("nome")[:25]
        )
        risultati["aziende"] = list(
            TrainingProvider.objects
            .filter(
                Q(nome__icontains=q)
                | Q(partita_iva__icontains=q)
                | Q(accreditamento__icontains=q)
            )
            .annotate(n_istruttori=_Count("istruttori", distinct=True))
            .order_by("nome")[:25]
        )

        # Programma didattico: il contenuto insegnato, non il titolo del corso.
        # «Spazi confinati» può essere un modulo dentro un corso che si chiama
        # altrimenti — cercarlo solo nei titoli non lo trova. Si guarda prima
        # l'**erogato** (programma dell'edizione, il fatto documentato) e poi il
        # **previsto** (programma del corso), tenendo le due cose distinte.
        argomenti: list[dict] = []
        for a in (
            TrainingSessionArgomento.objects
            .select_related("sessione", "sessione__corso")
            .filter(Q(argomento__icontains=q) | Q(riferimento__icontains=q))
            .order_by("-sessione__data_inizio", "ordine")[:20]
        ):
            argomenti.append({
                "argomento": a.argomento,
                "riferimento": a.riferimento,
                "ore": a.ore_previste,
                "erogato": True,
                "titolo": a.sessione.corso.titolo,
                "codice": a.sessione.codice_sessione,
                "data": a.sessione.data_inizio,
                "url": reverse("anagrafica:formazione_sessione_detail", args=[a.sessione_id]),
            })
        for a in (
            TrainingCourseArgomento.objects
            .select_related("corso")
            .filter(Q(argomento__icontains=q) | Q(riferimento__icontains=q))
            .order_by("corso__titolo", "ordine")[:20]
        ):
            argomenti.append({
                "argomento": a.argomento,
                "riferimento": a.riferimento,
                "ore": a.ore_previste,
                "erogato": False,
                "titolo": a.corso.titolo,
                "codice": a.corso.codice,
                "data": None,
                "url": reverse("anagrafica:formazione_corso_detail", args=[a.corso_id]),
            })
        risultati["argomenti"] = argomenti

        # Dipendenti per nome → link al libretto formativo.
        nomi = _helpers._build_nomi_map()
        dip_match = [
            {"legacy_id": lid, "nome": nome}
            for lid, nome in nomi.items() if ql in nome.lower()
        ]
        _ordine = _helpers._build_ordine_map()
        dip_match.sort(key=lambda d: _ordine.get(d["legacy_id"], d["nome"]).casefold())
        risultati["dipendenti"] = dip_match[:25]

        # Attestati: per nome dipendente o titolo corso (snapshot).
        matched_ids = [d["legacy_id"] for d in dip_match]
        rec_qs = TrainingEmployeeRecord.objects.filter(
            Q(course_title_snapshot__icontains=q)
            | Q(course_code_snapshot__icontains=q)
            | Q(legacy_anagrafica_id__in=matched_ids)
        ).order_by("-data_completamento")[:25]
        att = []
        for r in rec_qs:
            att.append({
                "record": r,
                "nome": nomi.get(r.legacy_anagrafica_id, f"#{r.legacy_anagrafica_id}"),
            })
        risultati["attestati"] = att

        totale = sum(len(v) for v in risultati.values())

    # Ricerca live: su richiesta HTMX rende solo il frammento dei risultati;
    # con ?suggest=1 (casella nella dashboard) rende la tendina compatta.
    if request.headers.get("HX-Request"):
        template = (
            "anagrafica/partials/_formazione_search_suggest.html"
            if request.GET.get("suggest")
            else "anagrafica/partials/_formazione_search_results.html"
        )
    else:
        template = "anagrafica/pages/formazione_ricerca.html"
    return render(request, template, {
        "q": q,
        "risultati": risultati,
        "totale": totale,
    })


def _audit_formazione(request, azione: str, dettaglio: dict | None = None) -> None:
    """Registra nel registro audit del portale un gesto irreversibile o sensibile.

    Si tracciano solo i gesti che in verifica ispettiva sollevano la domanda
    "chi l'ha fatto e quando": cancellazioni e ritocchi a una presenza già
    firmata. Le registrazioni ordinarie non finiscono qui, altrimenti il
    registro diventa illeggibile.

    Fire-and-forget: un errore di audit non deve mai far fallire l'operazione
    dell'utente (``core.audit.log_action`` già inghiotte le eccezioni).
    """
    try:
        from core.audit import log_action

        log_action(request, azione, "anagrafica.formazione", dettaglio or {})
    except Exception:  # pragma: no cover - difesa in profondità
        pass


# ============================================================================
# FORMAZIONE HR — Piani formativi (PATCH-03)
# ============================================================================

@login_required
def formazione_piani_list(request):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    filtro_stato = request.GET.get("stato", "")
    filtro_cat   = request.GET.get("categoria", "")
    filtro_attivi = request.GET.get("attivi", "") == "1"
    qs = TrainingPlan.objects.all()
    if filtro_stato:
        qs = qs.filter(stato=filtro_stato)
    if filtro_attivi:
        qs = qs.filter(is_active=True)
    if filtro_cat:
        qs = qs.filter(categoria=filtro_cat)
    piani = list(qs.order_by("nome").annotate(n_corsi=Count("corsi")))

    form = TrainingPlanForm()
    return render(request, "anagrafica/pages/formazione_piani.html", {
        "piani": piani,
        "form": form,
        "is_editor": is_editor,
        "filtro_stato": filtro_stato,
        "filtro_attivi": filtro_attivi,
        "filtro_cat": filtro_cat,
        "STATO_CHOICES": TrainingPlan.STATO_CHOICES,
        "CATEGORIA_CHOICES": TrainingPlan.CATEGORIA_CHOICES,
    })


@login_required
@require_POST
def formazione_piano_create(request):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare piani formativi.")
        return redirect("anagrafica:formazione_piani_list")
    form = TrainingPlanForm(request.POST)
    if form.is_valid():
        piano = form.save(commit=False)
        piano.created_by = request.user
        piano.save()
        messages.success(request, f'Piano "{piano.nome}" creato.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_piani_list")


@login_required
def formazione_piano_detail(request, piano_id: int):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)
    piano = get_object_or_404(TrainingPlan, pk=piano_id)
    corsi = list(
        TrainingCourse.objects.filter(piano=piano)
        .order_by("titolo")
        .annotate(n_sessioni=Count("sessioni", filter=~Q(sessioni__stato="ANNULLATA"), distinct=True))
    )
    from ..services.formazione_catalogo import corsi_obbligatori
    _obblighi = corsi_obbligatori([c.pk for c in corsi])
    for c in corsi:
        c.obbligo = _obblighi.get(c.pk, "")
    regole = list(
        TrainingRequirementRule.objects.filter(piano=piano, is_active=True)
        .select_related("mansione", "area", "ruolo_operativo", "competenza")
        .order_by("-priority")
    )
    nomi_singoli: dict[int, str] = {}
    ids_singoli = [r.legacy_anagrafica_id for r in regole if r.legacy_anagrafica_id]
    if ids_singoli:
        nomi_singoli = _helpers._build_nomi_map()
    for r in regole:
        r.dipendente_nome = nomi_singoli.get(r.legacy_anagrafica_id, "") if r.legacy_anagrafica_id else ""

    edit_form = TrainingPlanForm(instance=piano)
    return render(request, "anagrafica/pages/formazione_piano_detail.html", {
        "piano": piano,
        "corsi": corsi,
        "regole": regole,
        "edit_form": edit_form,
        "is_editor": is_editor,
    })


@login_required
@require_POST
def formazione_piano_edit(request, piano_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare piani formativi.")
        return redirect("anagrafica:formazione_piani_list")
    piano = get_object_or_404(TrainingPlan, pk=piano_id)
    form = TrainingPlanForm(request.POST, instance=piano)
    if form.is_valid():
        form.save()
        messages.success(request, f'Piano "{piano.nome}" aggiornato.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_piano_detail", piano_id=piano_id)


@login_required
@require_POST
def formazione_piano_delete(request, piano_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare piani formativi.")
        return redirect("anagrafica:formazione_piani_list")
    piano = get_object_or_404(TrainingPlan, pk=piano_id)
    if piano.corsi.exists():
        messages.error(request, f'Il piano "{piano.nome}" ha corsi associati. Archivia o rimuovi prima i corsi.')
        return redirect("anagrafica:formazione_piano_detail", piano_id=piano_id)
    nome = piano.nome
    piano.delete()
    messages.success(request, f'Piano "{nome}" eliminato.')
    return redirect("anagrafica:formazione_piani_list")


# ============================================================================
# FORMAZIONE HR — Corsi (PATCH-03)
# ============================================================================

@login_required
def formazione_corsi_list(request):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    # Stessi filtri dell'export (services.formazione_catalogo.corsi_filtrati): stesse righe a video e nel file.
    from ..services import formazione_catalogo as _cat
    # Ripristino della cronologia (Indietro senza cache htmx): serve la pagina intera, non il pezzo.
    htmx = bool(request.headers.get("HX-Request")) and not request.headers.get("HX-History-Restore-Request")
    # Invio o «Filtra» con un codice esatto (corso o edizione, es. 26078): si apre la scheda.
    # La ricerca mentre si scrive (HTMX) non salta mai, aggiorna solo i risultati.
    if request.GET.get("vai") and not htmx:
        corso_esatto = _cat.corso_per_codice(request.GET.get("q"))
        if corso_esatto is not None:
            return redirect("anagrafica:formazione_corso_detail", corso_id=corso_esatto.pk)

    qs, _f, modi_conteggi = _cat.corsi_filtrati(request.GET, con_conteggi=True)
    filtro_piano, filtro_stato, filtro_obbligatorio = _f["piano"], _f["stato"], _f["obbligatorio"]
    filtro_attivi, q_search, filtro_modo, filtro_tipo = _f["attivi"], _f["q"], _f["modo"], _f["tipo"]
    filtro_rinnovo = _f["rinnovo"]
    ids_una_tantum_da_rivedere = _cat.ids_una_tantum_da_rivedere
    from ..models_formazione import TrainingCourseType
    tipi = list(TrainingCourseType.objects.filter(is_active=True).order_by("ordine", "nome"))
    piani = list(TrainingPlan.objects.filter(is_active=True).order_by("nome"))

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    obblighi = _cat.corsi_obbligatori([c.pk for c in page_obj])
    for corso in page_obj:
        _cat.arricchisci_corso(corso)
        corso.obbligo = obblighi.get(corso.pk, "")

    # Link di pastiglie e pagine: conservano tutti gli altri filtri attivi.
    filtri_attuali = {
        "q": q_search, "piano": filtro_piano, "stato": filtro_stato,
        "obbligatorio": filtro_obbligatorio, "attivi": "1" if filtro_attivi else "",
        "rinnovo": "1" if filtro_rinnovo else "", "modo": filtro_modo, "tipo": filtro_tipo,
    }

    def _base_qs(*escludi):
        resto = {k: v for k, v in filtri_attuali.items() if v and k not in escludi}
        return urlencode(resto) + "&" if resto else ""

    # Filtri attivi oltre alla ricerca, ognuno con il link che lo toglie: la ricerca cerca
    # dentro questi filtri e la pagina lo dice, con il conteggio su tutto il catalogo.
    nomi_piani = {str(p.pk): p.nome for p in piani}
    nomi_tipi = {str(t.pk): t.nome for t in tipi}
    nomi_modi = {k: e for k, e, _m in _cat.MODI_CORSO}
    etichette = {
        "modo": lambda v: f"Come si fa: {nomi_modi.get(v, v)}",
        "tipo": lambda v: "Tipo: senza tipo" if v == "nessuno" else f"Tipo: {nomi_tipi.get(v, v)}",
        "rinnovo": lambda v: "Una tantum da rivedere",
        "piano": lambda v: f"Piano: {nomi_piani.get(v, v)}",
        "stato": lambda v: f"Stato: {dict(TrainingCourse.STATO_CHOICES).get(v, v)}",
        "obbligatorio": lambda v: "Solo obbligatori" if v == "1" else "Solo facoltativi",
        "attivi": lambda v: "Solo non disattivati",
    }
    filtri_attivi = [
        {"etichetta": etichette[k](v), "url": "?" + _base_qs(k)}
        for k, v in filtri_attuali.items() if v and k in etichette
    ]
    n_in_tutto = None
    if q_search and filtri_attivi:
        n_in_tutto = _cat.filtra_ricerca(TrainingCourse.objects.all(), q_search)[0].count()

    template = ("anagrafica/partials/_formazione_corsi_risultati.html" if htmx
                else "anagrafica/pages/formazione_corsi.html")
    risposta = render(request, template, {
        "htmx": htmx,
        "filtri_attivi": filtri_attivi,
        "n_in_tutto": n_in_tutto,
        "ricerca_per_parole": _f.get("per_parole", False),
        "qs_solo_ricerca": urlencode({"q": q_search}),
        "qs_senza_modo": _base_qs("modo"),
        "qs_senza_tipo": _base_qs("tipo"),
        "qs_senza_rinnovo": _base_qs("rinnovo"),
        "qs_filtri": _base_qs(),
        "modi_conteggi": modi_conteggi,
        "filtro_modo": filtro_modo,
        "filtro_tipo": filtro_tipo,
        "filtro_rinnovo": filtro_rinnovo,
        "n_da_rivedere": len(ids_una_tantum_da_rivedere()),
        "n_senza_tipo": _cat.n_corsi_senza_tipo(),
        "tipi": tipi,
        "page_obj": page_obj,
        "is_editor": is_editor,
        "filtro_piano": filtro_piano,
        "filtro_stato": filtro_stato,
        "filtro_obbligatorio": filtro_obbligatorio,
        "filtro_attivi": filtro_attivi,
        "q_search": q_search,
        "piani": piani,
        "STATO_CHOICES": TrainingCourse.STATO_CHOICES,
    })
    # Stesso URL, pagina intera o solo risultati secondo l'header: la cache del browser li tiene distinti.
    from django.utils.cache import patch_vary_headers
    patch_vary_headers(risposta, ["HX-Request"])
    return risposta


@login_required
@require_POST
def formazione_corsi_azione(request):
    """Azioni in blocco sui corsi selezionati nell'elenco: tipo e validità."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare i corsi.")
        return redirect("anagrafica:formazione_corsi_list")
    from ..services import formazione_catalogo as cat
    ids = [int(x) for x in request.POST.getlist("corso_id") if str(x).isdigit()]
    torna = _helpers.back_sicuro(request, request.POST.get("next")) or reverse("anagrafica:formazione_corsi_list")
    if not ids:
        messages.error(request, "Seleziona almeno un corso.")
        return redirect(torna)
    azione = request.POST.get("azione")
    try:
        if azione == "tipo":
            n, nome = cat.assegna_tipo(ids, request.POST.get("tipo_id") or "")
            messages.success(request, f"{n} cors{'o' if n == 1 else 'i'}: tipo «{nome}».")
        elif azione == "validita":
            esito = cat.imposta_validita(ids, request.POST.get("validita_mesi") or "",
                                         riempi_scadenze=request.POST.get("riempi") == "1", user=request.user)
            testo = f"{esito['corsi']} cors{'o' if esito['corsi'] == 1 else 'i'}: validità " + (
                f"{esito['mesi']} mesi" if esito["mesi"] else "una tantum") + "."
            if esito["scadenze"]:
                testo += f" Scadenze aggiunte a {esito['scadenze']} completamenti che non l'avevano."
            messages.success(request, testo)
        else:
            raise cat.CatalogoError("Azione non riconosciuta.")
    except cat.CatalogoError as exc:
        messages.error(request, str(exc))
        return redirect(torna)
    from core.audit import log_action
    log_action(request, f"formazione_corsi_{azione}", "anagrafica",
               {"corsi": ids[:200], "tipo": request.POST.get("tipo_id"), "mesi": request.POST.get("validita_mesi"),
                "riempi": request.POST.get("riempi") == "1"})
    return redirect(torna)


@login_required
def formazione_corso_create(request):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare corsi formativi.")
        return redirect("anagrafica:formazione_corsi_list")
    if request.method == "POST":
        form = TrainingCourseForm(request.POST)
        sess_form = TrainingSessioneUnicaForm(request.POST, prefix="sess")
        # Il blocco «Programmazione» è opzionale: si valida sempre (per non perdere
        # gli errori quando è acceso) ma vincola il salvataggio solo se spuntato.
        sess_ok = sess_form.is_valid()
        if form.is_valid() and sess_ok:
            sessione = None
            n_gruppi = sess_form.cleaned_data.get("n_gruppi") or 1
            try:
                # Corso, sessione, giornate e gruppi nascono in un colpo solo: se
                # la programmazione fallisce non deve restare a terra un corso a
                # meta' che l'utente non ha chiesto.
                with transaction.atomic():
                    corso = form.save(commit=False)
                    corso.created_by = request.user
                    corso.save()
                    form.salva_processi(corso)
                    form.salva_destinatari(corso, user=request.user)
                    from ..services.corso_versioni import registra as _registra_versione
                    _registra_versione(corso, user=request.user)
                    if sess_form.cleaned_data.get("pianifica"):
                        from ..services.formazione_pianificazione import crea_sessione_unica
                        cd = sess_form.cleaned_data
                        sessione = crea_sessione_unica(
                            corso,
                            data_inizio=cd.get("data_inizio"),
                            data_fine=cd.get("data_fine"),
                            sede=cd.get("sede") or "",
                            docente=cd.get("docente"),
                            modalita=cd.get("modalita") or "IN_SEDE",
                            genera_giornate=False,
                            user=request.user,
                        )
                        from ..services.formazione_lezioni import MODALITA_AULA, salva as salva_lezioni
                        _nuove, errori = salva_lezioni(sessione, cd["righe_lezioni"], request.user)
                        if errori:
                            raise ValueError(" ".join(errori.values()))
                        if cd.get("sala") and sessione.modalita in MODALITA_AULA:
                            from ..services.formazione_preparazione import cambia_sala
                            cambia_sala(sessione, cd["sala"])
                        if n_gruppi > 1:
                            from ..services.formazione_gruppi import dividi as dividi_gruppi
                            dividi_gruppi(sessione, n_gruppi, request.user)
            except ValueError as exc:
                # Il form copre gia' questi casi: ci si arriva solo con una POST
                # costruita a mano. Meglio un messaggio comprensibile di un 500.
                messages.error(request, str(exc))
            else:
                if sessione is not None:
                    n_lez = sessione.lezioni.count()
                    extra_gruppi = f' divisa in {n_gruppi} gruppi' if n_gruppi > 1 else ""
                    messages.success(
                        request,
                        f'Corso "{corso.titolo}" creato con l\'edizione {sessione.codice_sessione}{extra_gruppi} '
                        f'({n_lez} giornat{"a" if n_lez == 1 else "e"} a gruppo, {sessione.ore_pianificate:g} ore formative).',
                    )
                    if sessione.sala_id and sess_form.cleaned_data.get("prenota"):
                        from ..views_lezioni import _prenota
                        livello, testo = _prenota(request, sessione)
                        getattr(messages, livello)(request, testo)
                    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione.pk)
                messages.success(request, f'Corso "{corso.titolo}" creato.')
                if corso.is_elearning:
                    # Corso solo online: si prosegue con slide e test, non con le edizioni d'aula.
                    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso.pk)
                return redirect("anagrafica:formazione_corso_detail", corso_id=corso.pk)
    else:
        initial = {}
        if request.GET.get("piano"):
            initial["piano"] = request.GET.get("piano")
        if (request.GET.get("titolo") or "").strip():  # es. da «Attestati da cartella» › «+ Crea il corso»
            initial["titolo"] = request.GET["titolo"].strip()[:200]
        # Preset "nuovo corso e-learning" dal hub di gestione e-learning: applica i
        # default configurati nelle Impostazioni e-learning.
        if request.GET.get("elearning") in ("1", "true", "on"):
            cfg = ElearningConfig.get_instance()
            initial["is_elearning"] = True
            initial["quiz_punteggio_minimo"] = cfg.quiz_punteggio_minimo_default
            if cfg.validita_mesi_default:
                initial["validita_mesi"] = cfg.validita_mesi_default
        form = TrainingCourseForm(initial=initial)
        sess_form = TrainingSessioneUnicaForm(prefix="sess")
    from ..services.formazione_lezioni import dati_nuovo_corso
    return render(request, "anagrafica/pages/formazione_corso_form.html", {
        "form": form,
        "sess_form": sess_form,
        "lezioni_dati": dati_nuovo_corso(django_timezone.localdate()),
        "modo": "crea",
    })


# ── Quick-add inline (JSON) delle entità collegate dei form formazione ───────
# Creano l'entità minimale e ritornano {ok, id, label} così la UI la appende al
# <select> e la seleziona senza ricaricare. Gated dal permesso di modifica.

@login_required
@require_POST
def formazione_quickadd_piano(request):
    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"ok": False, "error": "Permesso negato."}, status=403)
    codice = (request.POST.get("codice") or "").strip().upper()[:20]
    nome = (request.POST.get("nome") or "").strip()[:200]
    if not codice or not nome:
        return JsonResponse({"ok": False, "error": "Codice e nome sono obbligatori."}, status=400)
    if TrainingPlan.objects.filter(codice=codice).exists():
        return JsonResponse({"ok": False, "error": f"Esiste già un piano con codice {codice}."}, status=400)
    p = TrainingPlan.objects.create(codice=codice, nome=nome, created_by=request.user)
    return JsonResponse({"ok": True, "id": p.pk, "label": str(p)})


@login_required
@require_POST
def formazione_quickadd_categoria(request):
    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"ok": False, "error": "Permesso negato."}, status=403)
    from ..models_rischi import CategoriaCorso
    codice = (request.POST.get("codice") or "").strip().upper()[:20]
    nome = (request.POST.get("nome") or "").strip()[:200]
    if not codice or not nome:
        return JsonResponse({"ok": False, "error": "Codice e nome sono obbligatori."}, status=400)
    if CategoriaCorso.objects.filter(codice=codice).exists():
        return JsonResponse({"ok": False, "error": f"Esiste già una categoria con codice {codice}."}, status=400)
    c = CategoriaCorso.objects.create(codice=codice, nome=nome)
    return JsonResponse({"ok": True, "id": c.pk, "label": c.nome})


@login_required
@require_POST
def formazione_quickadd_qualifica(request):
    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"ok": False, "error": "Permesso negato."}, status=403)
    from ..models import TipoQualifica
    nome = (request.POST.get("nome") or "").strip()[:150]
    if not nome:
        return JsonResponse({"ok": False, "error": "Il nome è obbligatorio."}, status=400)
    try:
        durata = max(0, int(request.POST.get("durata_mesi") or 0))
    except (TypeError, ValueError):
        durata = 0
    obj, _created = TipoQualifica.objects.get_or_create(nome=nome, defaults={"durata_mesi": durata})
    return JsonResponse({"ok": True, "id": obj.pk, "label": obj.nome})


@login_required
@require_POST
def formazione_quickadd_docente(request):
    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"ok": False, "error": "Permesso negato."}, status=403)
    nome = (request.POST.get("nome") or "").strip()[:200]
    if not nome:
        return JsonResponse({"ok": False, "error": "Il nome è obbligatorio."}, status=400)
    tipo = (request.POST.get("tipo") or "ESTERNO").strip().upper()
    if tipo not in ("INTERNO", "ESTERNO"):
        tipo = "ESTERNO"
    d = TrainingInstructor.objects.create(nome=nome, tipo=tipo)
    return JsonResponse({"ok": True, "id": d.pk, "label": d.nome})


@login_required
def formazione_corso_codice_suggest(request):
    """Anteprima del prossimo codice corso ``YYNNN`` (JSON).

    Il codice non si digita piu\': e\' allocato al salvataggio da
    ``services.formazione_numerazione.alloca_codice_corso``. Qui si mostra solo
    che numero uscirebbe adesso, per far vedere a video cosa nascera\'; il valore
    definitivo puo\' differire se qualcun altro salva prima.
    """
    if not _helpers._can_edit_formazione(request):
        return JsonResponse({"ok": False}, status=403)
    from ..services.formazione_numerazione import anteprima_codice_corso

    return JsonResponse({"ok": True, "codice": anteprima_codice_corso(), "anteprima": True})


@login_required
def formazione_qualifica_durata(request):
    """Durata (mesi) di una TipoQualifica (JSON): il form corso preimposta la
    validità del corso da quella della qualifica àncora selezionata."""
    if not _helpers._can_view_formazione(request):
        return JsonResponse({"ok": False}, status=403)
    from ..models import TipoQualifica
    try:
        q = TipoQualifica.objects.get(pk=int(request.GET.get("id") or 0))
    except (TipoQualifica.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False}, status=404)
    return JsonResponse({"ok": True, "durata_mesi": q.durata_mesi or 0})


def _link_pubblico(request, corso):
    from ..views_elearning import link_pubblico_info
    try:
        return link_pubblico_info(request, corso)
    except Exception:
        logger.exception("Link pubblico non calcolato (corso %s)", getattr(corso, "pk", None))
        return None


def _n_in_forza(attivi=None) -> int:
    """Dipendenti in forza (senza cessati): i destinatari di un corso «Obbligatorio per tutti»."""
    if attivi is not None:
        return len(attivi)
    from ..services.training_eligibility import _dipendenti_attivi
    try:
        return len(_dipendenti_attivi())
    except Exception:
        logger.exception("Conteggio dipendenti in forza non riuscito")
        return 0


def _come_si_fa(corso, attivi=None) -> dict:
    """Riquadro «Come si fa questo corso»: online sempre aperto e sessioni, con slide e test unici."""
    from ..services.elearning_fruizione import corso_pubblicato
    n_slide = corso.slides.filter(is_active=True).count()
    domande = list(corso.quiz_domande.filter(is_active=True).prefetch_related("opzioni"))
    n_invalid = sum(1 for d in domande if _problema_domanda(d))
    sessioni = list(corso.sessioni.exclude(stato="ANNULLATA").order_by("-data_inizio")[:4])
    from ..models_sessione_online import TrainingSessionOnline
    n_sessioni_slide = TrainingSessionOnline.objects.filter(sessione__corso=corso).count()
    return {
        "online": corso.is_elearning,
        "visibile": corso_pubblicato(corso),
        "n_slide": n_slide, "n_domande": len(domande), "n_invalid": n_invalid,
        # Persone distinte in forza con un'assegnazione aperta (non le righe: i cicli si ripetono).
        "assegnati": len({
            lid for lid in TrainingAssignment.objects.filter(corso=corso, stato__in=("ASSEGNATO", "IN_CORSO"))
            .values_list("legacy_anagrafica_id", flat=True) if attivi is None or lid in attivi
        }),
        # Persone con il corso valido da qualunque strada (aula, sessione online, link aperto,
        # e-learning, diretto): stessa regola di «Completato» nello stato persona × corso.
        "completati_validi": TrainingEmployeeRecord.objects.filter(corso=corso, idoneo=True).filter(
            Q(data_scadenza__isnull=True) | Q(data_scadenza__gte=django_timezone.localdate())
        ).values("legacy_anagrafica_id").distinct().count(),
        "dal_link_aperto": corso.partecipazioni_aperte.filter(completata_il__isnull=False).count(),
        "sessioni": sessioni,
        "n_sessioni": corso.sessioni.exclude(stato="ANNULLATA").count(),
        "usati_da": int(corso.is_elearning) + n_sessioni_slide,
    }


@login_required
@require_POST
def formazione_corso_modo_online(request, corso_id: int):
    """Accende o spegne «Online quando si vuole» (e-learning sempre aperto) sul corso."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare il corso.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    accendi = request.POST.get("azione") == "accendi"
    from ..services.elearning_fruizione import spegni_online
    if accendi:
        corso.is_elearning = True
        corso.save(update_fields=["is_elearning", "updated_at"])
    _helpers._audit_safe(request, "formazione_corso_online", "formazione", {"corso": corso.pk, "acceso": accendi})
    if not accendi:
        messages.info(request, spegni_online(corso))
    elif not corso.slides.filter(is_active=True).exists():
        messages.warning(request, "Online acceso: diventa visibile appena aggiungi le slide.")
    elif corso.stato != "ATTIVO":
        messages.warning(request, "Online acceso: diventa visibile quando pubblichi il corso.")
    else:
        messages.success(request, "Online acceso: il corso è visibile in «I miei corsi online».")
    return redirect(reverse("anagrafica:formazione_corso_detail", args=[corso.pk]) + "#come-si-fa")


def _registro_persone(corso) -> dict:
    """Registro persone del corso (scheda «Risultati»): stessa tabella della gestione e-learning."""
    from ..services import elearning_corso_gestione as gestione
    try:
        righe = gestione.righe_risultati(corso)
    except Exception:
        logger.exception("Registro persone del corso %s non calcolato", corso.pk)
        righe = []
    return {"righe": righe, "num": gestione.numeri(righe)}


@login_required
def formazione_corso_detail(request, corso_id: int):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)
    corso = get_object_or_404(TrainingCourse.objects.select_related("piano", "ente_formativo"), pk=corso_id)
    # Anagrafica letta una volta sola per tutta la pagina (prima: nomi ×3, ordinamento ×2, in forza ×2).
    from ..services import formazione_catalogo as _cat
    from ..services.training_eligibility import _dipendenti_attivi
    nomi_dip, ordine_dip = _cat.nomi_e_ordine()
    try:
        attivi = _dipendenti_attivi()
    except Exception:
        logger.exception("Dipendenti in forza non leggibili (corso %s)", corso_id)
        attivi = {}

    prerequisiti = list(
        TrainingCourseDependency.objects.filter(corso_principale=corso)
        .select_related("prerequisito")
    )
    versioni = list(
        TrainingCourseVersion.objects.filter(corso=corso).order_by("-created_at")
    )
    # Mansioni che chiedono il corso tramite una competenza (requisito formale):
    # stessa informazione della scheda mansione, vista dal lato del corso.
    from ..models_skillmatrix import VoceMacchinaCatalogo
    mansioni_da_competenze: dict[int, dict] = {}
    for v in (VoceMacchinaCatalogo.objects.filter(corso=corso, mansione__isnull=False, mansione__attiva=True)
              .select_related("mansione").order_by("mansione__display", "nome")):
        voce = mansioni_da_competenze.setdefault(v.mansione_id, {"mansione": v.mansione, "competenze": []})
        voce["competenze"].append(v)
    regole = list(
        TrainingRequirementRule.objects.filter(corso=corso, is_active=True)
        .select_related("mansione", "area", "ruolo_operativo", "competenza")
        .order_by("-priority")
    )
    for r in regole:
        r.dipendente_nome = nomi_dip.get(r.legacy_anagrafica_id, "") if r.legacy_anagrafica_id else ""

    try:
        completion_rule = corso.regola_superamento
    except TrainingCompletionRule.DoesNotExist:
        completion_rule = None

    # Stato automatico delle edizioni («Pianificata» → «In corso» il giorno d'inizio), come in Sessioni.
    from ..services.formazione_aula import aggiorna_stati
    aggiorna_stati()
    n_sessioni = corso.sessioni.exclude(stato="ANNULLATA").count()
    _stati_sess = dict(corso.sessioni.exclude(stato="ANNULLATA").values_list("stato").order_by().annotate(n=Count("pk")))
    _nomi_stato = (("PIANIFICATA", "pianificata", "pianificate"), ("IN_CORSO", "in corso", "in corso"),
                   ("COMPLETATA", "completata", "completate"))
    sessioni_sub = " · ".join(
        f"{_stati_sess[k]} {uno if _stati_sess[k] == 1 else tanti}"
        for k, uno, tanti in _nomi_stato if _stati_sess.get(k)
    ) or "Nessuna edizione"
    # Completamenti idonei (rinnovi ed ex dipendenti compresi): un «non idoneo» non è un completamento.
    n_completamenti = TrainingEmployeeRecord.objects.filter(corso=corso, idoneo=True).count()

    # Lista sessioni del corso con conteggi lezioni/iscritti per la sezione
    # "Sessioni del corso" nel dettaglio. Limita a 100 per evitare pagine enormi
    # su corsi storici molto frequentati (ordine: piu recenti prima).
    sessioni_list = list(
        corso.sessioni.exclude(stato="ANNULLATA")
        .select_related("docente", "docente_ente")
        .annotate(n_lezioni=Count("lezioni", distinct=True),
                  n_iscritti=Count("iscrizioni", distinct=True))
        .order_by("-data_inizio")[:100]
    )
    for s in sessioni_list:
        s.corso = corso  # evita una query per sessione in erogatore_display (fallback ente_formativo)

    # Persone con un'attività sul corso (iscrizioni, completamenti, assegnazioni, e-learning, link aperto
    # abbinato) e lo stato persona × corso della regola unica (stati_persona_corso): Completato solo con
    # un completamento idoneo non scaduto; Scaduto, Da registrare, In corso, Da fare. Gli ex dipendenti
    # non entrano nel conteggio: restano in una riga a parte.
    _pers = _cat.persone_del_corso(corso)
    _stati_dip = _pers["stati"]
    _pill_stato = {"COMPLETATO": "completato", "SCADUTO": "scaduto", "DA_REGISTRARE": "warning",
                   "IN_CORSO": "in_corso"}
    _pill_da_fare = {"Non idoneo": "non_idoneo", "Assente": "assente", "Ritirato": "ritirato"}
    dipendenti_iscritti = []
    # Attestato archiviato del completamento mostrato (un solo giro di query per tutto il corso).
    _rec_ids = [st.record.pk for lid, st in _stati_dip.items()
                if st is not None and st.record is not None and lid not in _pers["cessati"]]
    _doc_attestato = dict(
        TrainingCertificate.objects.filter(record_id__in=_rec_ids, file_attestato__isnull=False)
        .values_list("record_id", "file_attestato_id")
    ) if _rec_ids else {}
    # Doppioni «senza edizione»: stessa persona e stessa data del completamento mostrato, che è un altro
    # record. Senza questo il pulsante per annullarli non compariva da nessuna parte.
    _mostrati = {lid: st.record for lid, st in _stati_dip.items() if st is not None and st.record is not None}
    _doppioni_diretti = {}
    for _pk, _lid, _data in (TrainingEmployeeRecord.objects.filter(corso=corso, sessione__isnull=True)
                             .order_by("pk").values_list("pk", "legacy_anagrafica_id", "data_completamento")):
        _m = _mostrati.get(_lid)
        if _m is not None and _m.pk != _pk and _m.data_completamento == _data:
            _doppioni_diretti[_lid] = _pk
    for lid in _pers["ids"] - _pers["cessati"]:
        st = _stati_dip.get(lid)
        if st is None:
            continue
        rec = st.record
        dipendenti_iscritti.append({
            "legacy_id": lid,
            "nome": nomi_dip.get(lid, f"#{lid}"),
            "n_sessioni": _pers["n_sessioni"].get(lid, 0),
            "n_completati": _pers["n_idonei"].get(lid, 0),
            "stato_sint": st.codice,
            "stato_label": st.etichetta,
            "stato_pill": _pill_stato.get(st.codice) or _pill_da_fare.get(st.etichetta, "iscritto"),
            "data_completamento": rec.data_completamento if rec is not None else None,
            "data_scadenza": rec.data_scadenza if rec is not None else None,
            "idoneo": rec.idoneo if rec is not None else None,
            "attestato_doc_id": _doc_attestato.get(rec.pk) if rec is not None else None,
            "attestato_record_id": rec.pk if rec is not None else None,
            # Registrato con «Registra completamento senza sessione»: si annulla da qui (con una
            # sessione si annulla dagli iscritti dell'edizione).
            "record_diretto_id": _doppioni_diretti.get(lid) or (
                rec.pk if rec is not None and not rec.sessione_id else None),
            "record_doppione": lid in _doppioni_diretti,
        })
    dipendenti_iscritti.sort(key=lambda x: ordine_dip.get(x["legacy_id"], x["nome"]).lower())
    n_dipendenti_iscritti = len(dipendenti_iscritti)
    n_ex_dipendenti = len(_pers["cessati"])

    edit_form = TrainingCourseForm(instance=corso)
    dep_form = TrainingCourseDependencyForm(corso_principale=corso)
    completion_form = TrainingCompletionRuleForm(instance=completion_rule)
    version_form = TrainingCourseVersionForm()
    req_rule_form = TrainingRequirementRuleForm(initial={"corso": corso})

    # Candidati all'assegnazione al corso (primo anello corso→sessione): idonei non
    # ancora assegnati. Solo per editor (evita il calcolo in sola lettura).
    candidati_assegnazione: list = []
    assegnazione_pool_filtrato = False
    if is_editor:
        from ..services.training_eligibility import candidati_corso
        _res = candidati_corso(corso, dipendenti=attivi)
        assegnazione_pool_filtrato = _res["pool_filtrato"]
        # Esclusi: chi ha un'assegnazione aperta (Assegnato, In corso) o un esonero; chi ce l'ha chiusa
        # (Completato, Scaduto, Rimandato) resta escluso solo se ha un completamento valido (qualunque
        # strada, anche l'aula) non in scadenza. Chi l'ha scaduto o in scadenza torna fra i candidati
        # per il rinnovo (nuovo ciclo).
        from datetime import timedelta as _td

        from ..scadenze_soglie import GIORNI_PREAVVISO
        _gia_assegnati, _chiuse = set(), set()
        for _lid, _st in TrainingAssignment.objects.filter(corso=corso).values_list("legacy_anagrafica_id", "stato"):
            if _st in ("ASSEGNATO", "IN_CORSO", "ESONERATO"):
                _gia_assegnati.add(_lid)
            else:
                _chiuse.add(_lid)
        _chiuse -= _gia_assegnati
        if _chiuse:
            _soglia = django_timezone.localdate() + _td(days=GIORNI_PREAVVISO)
            _gia_assegnati |= set(
                TrainingEmployeeRecord.objects.filter(corso=corso, legacy_anagrafica_id__in=_chiuse, idoneo=True)
                .filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gt=_soglia))
                .values_list("legacy_anagrafica_id", flat=True)
            )
        candidati_assegnazione = [
            c for c in _res["idonei"] if c["legacy_id"] not in _gia_assegnati
        ]

    # Registrazione diretta del completamento (corso senza sessione): pool completo
    # dei dipendenti attivi, come nel form di iscrizione manuale.
    from django.utils import timezone as _tz
    completamento_form = None
    dipendenti_pool: list = []
    if is_editor:
        completamento_form = TrainingCompletamentoDirettoForm(initial={
            "data_completamento": _tz.localdate(),
            "idoneo": True,
        })
        # Solo i dipendenti in forza (prima: tutta l'anagrafica, ex dipendenti compresi).
        dipendenti_pool = sorted(
            ((lid, nomi_dip.get(lid) or d.get("nome") or f"#{lid}") for lid, d in attivi.items()),
            key=lambda x: ordine_dip.get(x[0], x[1]).casefold(),
        )

    from ..services.mpq_persone import processi_che_richiedono

    # Processi qualificati MOD.128 che lo chiedono («Cosa serve a una persona»).
    processi_mpq = processi_che_richiedono(corso=corso)
    anteprima_prova = None
    if is_editor:
        from ..services.formazione_catalogo import anteprima_eliminazione_prova, motivi_blocco_eliminazione
        if motivi_blocco_eliminazione(corso):
            anteprima_prova = anteprima_eliminazione_prova(corso)
    return render(request, "anagrafica/pages/formazione_corso_detail.html", {
        "anteprima_prova": anteprima_prova,
        "come_si_fa": _come_si_fa(corso, attivi),
        "link_pubblico": _link_pubblico(request, corso),
        "corso": corso,
        "processi_mpq": processi_mpq,
        "n_a_chi_serve": len(regole) + len(processi_mpq) + int(bool(corso.obbligatorio)),
        "n_in_forza": _n_in_forza(attivi) if corso.obbligatorio else 0,
        "obbligo_catalogo": _cat.corsi_obbligatori([corso.pk]).get(corso.pk, ""),
        "sessioni_sub": sessioni_sub,
        # Materiale del corso: e' la base che ogni nuova edizione si ritrova
        # proposta in copia (vedi TrainingSessionForm.allegati_dal_corso).
        "allegati_corso": list(corso.allegati.annotate(
            n_letture=Count("letture", distinct=True), n_aperture=Count("aperture", distinct=True),
        ).order_by("tipo", "-created_at")),
        "tipi_allegato": [(t.codice, t.nome) for t in tipi_documento()],
        "prerequisiti": prerequisiti,
        "programma": list(corso.programma.all()),
        "versioni": versioni,
        "mansioni_da_competenze": list(mansioni_da_competenze.values()),
        "regole": regole,
        "completion_rule": completion_rule,
        "regola_effettiva": _regola_effettiva(corso),
        "n_sessioni": n_sessioni,
        "n_completamenti": n_completamenti,
        "sessioni_list": sessioni_list,
        "dipendenti_iscritti": dipendenti_iscritti,
        "n_dipendenti_iscritti": n_dipendenti_iscritti,
        "n_ex_dipendenti": n_ex_dipendenti,
        "edit_form": edit_form,
        "dep_form": dep_form,
        "completion_form": completion_form,
        "version_form": version_form,
        "req_rule_form": req_rule_form,
        "is_editor": is_editor,
        "tutti_corsi": TrainingCourse.objects.exclude(pk=corso_id).filter(is_active=True).order_by("titolo"),
        "candidati_assegnazione": candidati_assegnazione,
        **_registro_persone(corso),
        "assegnazione_pool_filtrato": assegnazione_pool_filtrato,
        "completamento_form": completamento_form,
        "dipendenti_pool": dipendenti_pool,
    })


@login_required
def formazione_corso_edit(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corsi_list")
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    # Stessa pagina a tappe della creazione (prima: modale piatta con venti
    # campi in fila). Gli errori restano accanto al campo, non in un toast.
    if request.method == "POST":
        form = TrainingCourseForm(request.POST, instance=corso)
        if form.is_valid():
            from django.db import transaction as _tx

            prima = TrainingCourse.objects.filter(pk=corso_id).values("is_active", "obbligatorio", "stato").first()
            with _tx.atomic():
                corso = form.save(commit=False)
                # «Archiviato» spegne davvero il corso: senza is_active restava obbligatorio
                # per tutti, in dashboard, copertura e scadenzario.
                if corso.stato == "ARCHIVIATO":
                    corso.is_active = False
                corso.save()
                form.save_m2m()
                form.salva_processi(corso)
                form.salva_destinatari(corso, user=request.user)
                dopo = {"is_active": corso.is_active, "obbligatorio": corso.obbligatorio, "stato": corso.stato}
                if prima != dopo:
                    from ..services.scadenze import ricalcola_dopo_commit
                    ricalcola_dopo_commit(None)
            messages.success(request, f'Corso "{corso.titolo}" aggiornato.')
            from ..services.corso_versioni import registra_con_messaggio
            registra_con_messaggio(request, corso)
            return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    else:
        form = TrainingCourseForm(instance=corso)
    return render(request, "anagrafica/pages/formazione_corso_form.html", {
        "form": form,
        "sess_form": None,
        "modo": "modifica",
        "corso": corso,
    })


@login_required
@require_POST
def formazione_corso_delete(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare corsi formativi.")
        return redirect("anagrafica:formazione_corsi_list")
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    from ..services.formazione_catalogo import consiglio_archivio, motivi_blocco_eliminazione
    motivi = motivi_blocco_eliminazione(corso)
    if motivi:
        # Niente cascate silenziose su storico e attestati: il corso si archivia.
        messages.error(request, f'Il corso "{corso.titolo}" ha {", ".join(motivi)}: non si può eliminare. '
                                f"{consiglio_archivio(corso)}")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    piano_id = corso.piano_id
    nome = corso.titolo
    codice = corso.codice
    from django.db.models import ProtectedError
    try:
        corso.delete()
    except ProtectedError:
        messages.error(request, f'Il corso "{nome}" è collegato ad altri dati: non si può eliminare. {consiglio_archivio(corso)}')
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    _audit_formazione(request, "corso_eliminato", {
        "corso_id": corso_id, "codice": codice, "titolo": nome, "piano_id": piano_id,
    })
    messages.success(request, f'Corso "{nome}" eliminato.')
    return redirect("anagrafica:formazione_piano_detail", piano_id=piano_id)


@login_required
@require_POST
def formazione_corso_delete_prova(request, corso_id: int):
    """«Elimina corso di prova»: corso con edizioni, assegnazioni e iscrizioni, se non ha storico vero."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare corsi formativi.")
        return redirect("anagrafica:formazione_corsi_list")
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    from ..services.formazione_catalogo import CatalogoError, elimina_corso_prova
    piano_id, nome, codice = corso.piano_id, corso.titolo, corso.codice
    try:
        anteprima = elimina_corso_prova(corso)
    except CatalogoError as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    _audit_formazione(request, "corso_prova_eliminato", {
        "corso_id": corso_id, "codice": codice, "titolo": nome, "piano_id": piano_id,
        "cancellati": dict(anteprima["da_cancellare"]),
    })
    messages.success(request, f'Corso di prova "{nome}" eliminato con i dati collegati.')
    return redirect("anagrafica:formazione_piano_detail", piano_id=piano_id)


# ── Prerequisiti ────────────────────────────────────────────────────────────

@login_required
@require_POST
def formazione_corso_dep_add(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    form = TrainingCourseDependencyForm(request.POST, corso_principale=corso)
    if form.is_valid():
        prereq_id = form.cleaned_data["prerequisito_id"]
        prereq = get_object_or_404(TrainingCourse, pk=prereq_id)
        if prereq == corso:
            messages.error(request, "Un corso non può essere prerequisito di sé stesso.")
        else:
            _, created = TrainingCourseDependency.objects.get_or_create(
                corso_principale=corso,
                prerequisito=prereq,
                defaults={"obbligatorio": form.cleaned_data.get("obbligatorio", True)},
            )
            if created:
                messages.success(request, f'Prerequisito "{prereq.codice}" aggiunto.')
            else:
                messages.warning(request, "Prerequisito già presente.")
    else:
        messages.error(request, "Dati non validi per il prerequisito.")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


@login_required
@require_POST
def formazione_corso_dep_delete(request, corso_id: int, dep_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    dep = get_object_or_404(TrainingCourseDependency, pk=dep_id, corso_principale_id=corso_id)
    dep.delete()
    messages.success(request, "Prerequisito rimosso.")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


# ── Programma didattico ─────────────────────────────────────────────────────
# Sul corso è il previsto; sull'edizione è ciò che è stato davvero erogato.
# Le due liste sono indipendenti per costruzione (vedi copia_programma_dal_corso).

def _ore_da_post(request, campo: str = "ore_previste"):
    """Ore previste dal POST: vuoto o non numerico valgono «non dichiarate»."""
    grezzo = (request.POST.get(campo) or "").strip().replace(",", ".")
    if not grezzo:
        return None
    try:
        return Decimal(grezzo)
    except (InvalidOperation, ValueError):
        return None


@login_required
@require_POST
def formazione_corso_argomento_add(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    argomento = (request.POST.get("argomento") or "").strip()
    if not argomento:
        messages.error(request, "L'argomento non può essere vuoto.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    ultimo = corso.programma.order_by("-ordine").values_list("ordine", flat=True).first() or 0
    TrainingCourseArgomento.objects.create(
        corso=corso,
        ordine=ultimo + 1,
        argomento=argomento[:300],
        ore_previste=_ore_da_post(request),
        riferimento=(request.POST.get("riferimento") or "").strip()[:200],
    )
    messages.success(request, "Argomento aggiunto al programma del corso.")
    from ..services.corso_versioni import registra_con_messaggio
    registra_con_messaggio(request, corso)
    return redirect(f"{reverse('anagrafica:formazione_corso_detail', args=[corso_id])}#contenuti")


@login_required
@require_POST
def formazione_corso_argomento_delete(request, corso_id: int, arg_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    voce = get_object_or_404(TrainingCourseArgomento, pk=arg_id, corso_id=corso_id)
    corso = voce.corso
    voce.delete()
    messages.success(request, "Argomento rimosso dal programma del corso. "
                              "Le edizioni già erogate non sono state toccate.")
    from ..services.corso_versioni import registra_con_messaggio
    registra_con_messaggio(request, corso)
    return redirect(f"{reverse('anagrafica:formazione_corso_detail', args=[corso_id])}#contenuti")


@login_required
@require_POST
def formazione_sessione_argomento_add(request, sessione_id: int):
    """Argomento integrato dall'edizione: nasce con ``aggiunto=True`` e per questo
    sopravvive a una ricopiatura del programma dal corso."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    argomento = (request.POST.get("argomento") or "").strip()
    if not argomento:
        messages.error(request, "L'argomento non può essere vuoto.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    ultimo = sessione.programma.order_by("-ordine").values_list("ordine", flat=True).first() or 0
    TrainingSessionArgomento.objects.create(
        sessione=sessione,
        ordine=ultimo + 1,
        argomento=argomento[:300],
        ore_previste=_ore_da_post(request),
        riferimento=(request.POST.get("riferimento") or "").strip()[:200],
        aggiunto=True,
    )
    messages.success(request, "Argomento integrato nel programma dell'edizione.")
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_sessione_argomento_delete(request, sessione_id: int, arg_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    voce = get_object_or_404(TrainingSessionArgomento, pk=arg_id, sessione_id=sessione_id)
    voce.delete()
    messages.success(request, "Argomento rimosso dal programma dell'edizione.")
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_sessione_programma_riprendi(request, sessione_id: int):
    """Riporta nell'edizione il programma del corso. Le integrazioni restano."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    from ..services.formazione_pianificazione import copia_programma_dal_corso

    creati = copia_programma_dal_corso(sessione, forza=True)
    if creati:
        messages.success(request, f"{creati} argomenti ripresi dal programma del corso.")
    else:
        messages.info(request, "Il corso non ha un programma da riprendere.")
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_sessione_argomento_giornate(request, sessione_id: int, arg_id: int):
    """In quali giornate l'argomento è stato svolto: è il confronto previsto/erogato."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    voce = get_object_or_404(TrainingSessionArgomento, pk=arg_id, sessione_id=sessione_id)
    try:
        scelte = [int(x) for x in request.POST.getlist("lezioni")]
    except (TypeError, ValueError):
        scelte = []
    # Solo giornate di QUESTA edizione: un id arrivato da fuori non deve passare.
    valide = list(TrainingLesson.objects.filter(sessione_id=sessione_id, pk__in=scelte))
    voce.lezioni.set(valide)
    messages.success(request, f'Argomento "{voce.argomento[:40]}": {len(valide)} giornate segnate.')
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


# ── Versioni corso ───────────────────────────────────────────────────────────

@login_required
@require_POST
def formazione_corso_version_add(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    form = TrainingCourseVersionForm(request.POST)
    if form.is_valid():
        ver = form.save(commit=False)
        ver.corso = corso
        ver.revised_by = request.user
        ver.save()
        messages.success(request, f'Versione "{ver.version_label}" aggiunta.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


@login_required
@require_POST
def formazione_corso_version_delete(request, corso_id: int, ver_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    ver = get_object_or_404(TrainingCourseVersion, pk=ver_id, corso_id=corso_id)
    ver.delete()
    messages.success(request, "Versione rimossa.")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


# ── Regola superamento ───────────────────────────────────────────────────────

@login_required
@require_POST
def formazione_corso_completion_rule_save(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    try:
        instance = corso.regola_superamento
    except TrainingCompletionRule.DoesNotExist:
        instance = None
    form = TrainingCompletionRuleForm(request.POST, instance=instance)
    if form.is_valid():
        rule = form.save(commit=False)
        rule.corso = corso
        rule.save()
        messages.success(request, "Regola di superamento salvata.")
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


# ── Regole obbligatorietà sul corso ─────────────────────────────────────────

@login_required
@require_POST
def formazione_corso_req_rule_add(request, corso_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    # Il corso è quello della scheda: non va riscelto nel form (prima il form
    # mostrava di nuovo «Corso» e «Piano», e senza sceglierli la regola falliva).
    dati = request.POST.copy()
    dati["corso"] = str(corso.pk)
    dati["piano"] = ""
    form = TrainingRequirementRuleForm(dati)
    if form.is_valid():
        rule = form.save(commit=False)
        rule.corso = corso
        rule.piano = None
        rule.created_by = request.user
        rule.save()
        messages.success(request, "Regola di obbligatorietà aggiunta.")
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


@login_required
@require_POST
def formazione_corso_req_rule_tipo(request, corso_id: int, rule_id: int):
    """Obbligatorio ↔ consigliato dalla scheda corso (stessa regola della scheda mansione)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    rule = get_object_or_404(TrainingRequirementRule, pk=rule_id, corso_id=corso_id)
    rule.is_mandatory = request.POST.get("tipo") != "consigliato"
    rule.save(update_fields=["is_mandatory"])
    messages.success(request, "Collegamento ora " + ("obbligatorio: entra in scadenzario e copertura."
                                                     if rule.is_mandatory else "consigliato: proposta senza scadenze."))
    return redirect(f"{reverse('anagrafica:formazione_corso_detail', args=[corso_id])}#panoramica")


@login_required
@require_POST
def formazione_corso_req_rule_delete(request, corso_id: int, rule_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare corsi formativi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    rule = get_object_or_404(TrainingRequirementRule, pk=rule_id, corso_id=corso_id)
    rule.delete()
    messages.success(request, "Regola rimossa.")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


@login_required
@require_POST
def formazione_corso_assegna(request, corso_id: int):
    """«Iscrivi al corso» (iscrizione unica con canale, 16/12/2026).

    - ``canale=edizione``: le persone vanno in un'edizione (aula, ente esterno, diretta): si
      apre la scelta fra le edizioni in programma o una nuova, già con loro preselezionati
      (stesso percorso dei rinnovi dallo scadenzario);
    - altrimenti assegnazione (TrainingAssignment, stato ASSEGNATO): per un corso online è
      l'edizione online sempre aperta («I miei corsi online»), per gli altri resta proposta
      in cima ai candidati delle prossime edizioni. Idempotente (corso×dip×ciclo)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per assegnare corsi.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse.objects.select_related("piano"), pk=corso_id)

    ids: list[int] = []
    seen: set[int] = set()
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit():
            lid = int(s)
            if lid > 0 and lid not in seen:
                seen.add(lid)
                ids.append(lid)
    from ..services.esterni import togli_esterni
    ids = togli_esterni(ids)  # mai i collaboratori esterni
    if not ids:
        messages.warning(request, "Nessun dipendente selezionato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    from ..services.elearning_fruizione import ciclo_per_nuova_assegnazione
    from ..services.formazione_completamento import ids_in_regola
    in_regola = ids_in_regola(corso, ids)
    ids = [lid for lid in ids if lid not in in_regola]
    gia = f" {len(in_regola)} già in regola, non iscritt{'o' if len(in_regola) == 1 else 'i'}." if in_regola else ""
    if request.POST.get("canale") == "edizione":
        if not ids:
            messages.info(request, gia.strip() or "Nessun dipendente da iscrivere.")
            return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
        back = reverse("anagrafica:formazione_corso_detail", args=[corso.pk])
        request.session["rinnovo_preselect"] = {"corso": corso.pk, "ids": ids, "back": back}
        n = len(ids)
        messages.info(request, f"{n} dipendent{'e' if n == 1 else 'i'} da iscrivere: scegli un'edizione già "
                               f"pianificata oppure compila la nuova edizione.{gia}")
        return redirect(f"{reverse('anagrafica:formazione_sessione_create')}?corso={corso.pk}&rinnovo=1")
    n_new = 0
    for lid in ids:
        _, created = TrainingAssignment.objects.get_or_create(
            corso=corso, legacy_anagrafica_id=lid, ciclo=ciclo_per_nuova_assegnazione(corso, lid),
            defaults={
                "stato": "ASSEGNATO",
                "piano": corso.piano,
                "assigned_by": request.user,
            },
        )
        if created:
            n_new += 1
    if n_new:
        messages.success(request, f"{n_new} dipendenti assegnati al corso.{gia}")
    elif in_regola and not ids:
        messages.info(request, gia.strip())
    else:
        messages.info(request, f"I dipendenti selezionati erano già assegnati al corso.{gia}")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


# ============================================================================
# FORMAZIONE HR — Istruttori (PATCH-03)
# ============================================================================

def _sessioni_per_istruttore(istruttori_ids) -> dict[int, set[int]]:
    """Sessioni di ciascun docente: titolare **oppure** docente di almeno una lezione.

    Stessa regola della scheda del docente, così elenco e scheda danno lo stesso numero.
    """
    ids = [i for i in istruttori_ids if i]
    esito: dict[int, set[int]] = {i: set() for i in ids}
    if not ids:
        return esito
    for docente_id, sess_id in TrainingSession.objects.filter(docente_id__in=ids).values_list("docente_id", "id"):
        esito[docente_id].add(sess_id)
    for docente_id, sess_id in (TrainingLesson.objects.filter(docente_id__in=ids)
                                .values_list("docente_id", "sessione_id")):
        esito[docente_id].add(sess_id)
    return esito


@login_required
def formazione_istruttori_list(request):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    filtro_tipo = request.GET.get("tipo", "")
    q_search = (request.GET.get("q") or "").strip()
    filtro_azienda = (request.GET.get("azienda") or "").strip()

    qs = TrainingInstructor.objects.select_related("azienda")
    if filtro_tipo:
        qs = qs.filter(tipo=filtro_tipo)
    if q_search:
        qs = qs.filter(
            Q(nome__icontains=q_search)
            | Q(ragione_sociale__icontains=q_search)
            | Q(azienda__nome__icontains=q_search)
        )
    if filtro_azienda == "NESSUNA":
        qs = qs.filter(azienda__isnull=True)
    elif filtro_azienda.isdigit():
        qs = qs.filter(azienda_id=int(filtro_azienda))

    istruttori = list(qs.annotate(n_lezioni=Count("lezioni", distinct=True)).order_by("nome"))

    # Le aziende formative aprono la pagina: sono l'ente da cui i docenti
    # arrivano, e il conteggio dice subito quali sono davvero in uso.
    # I docenti per ente sono prefetchati per poter espandere la riga senza
    # ricaricare la pagina; le ultime sessioni si recuperano con un'unica
    # query in blocco (per istruttore, non una per riga) per evitare N+1.
    aziende = list(
        TrainingProvider.objects
        .annotate(n_istruttori=Count("istruttori", distinct=True))
        .prefetch_related(Prefetch(
            "istruttori",
            queryset=TrainingInstructor.objects.order_by("nome"),
        ))
        .order_by("nome")
    )
    tutti_istruttori_id = [i.pk for az in aziende for i in az.istruttori.all()]
    ultime_sessioni_per_istruttore = {}
    if tutti_istruttori_id:
        for sess in (
            TrainingSession.objects
            .filter(docente_id__in=tutti_istruttori_id)
            .select_related("corso")
            .order_by("docente_id", "-data_inizio")
        ):
            ultime_sessioni_per_istruttore.setdefault(sess.docente_id, []).append(sess)
    # «Sessioni»: stessa regola della scheda (titolare o docente di una lezione).
    sessioni_di = _sessioni_per_istruttore({i.pk for i in istruttori} | set(tutti_istruttori_id))
    for istr in istruttori:
        istr.n_sessioni = len(sessioni_di.get(istr.pk, ()))
    for az in aziende:
        for istr in az.istruttori.all():
            istr.ultime_sessioni = ultime_sessioni_per_istruttore.get(istr.pk, [])[:3]
            istr.n_sessioni = len(sessioni_di.get(istr.pk, ()))

    senza_azienda = TrainingInstructor.objects.filter(azienda__isnull=True).count()
    azienda_corrente = None
    if filtro_azienda.isdigit():
        azienda_corrente = next((a for a in aziende if a.pk == int(filtro_azienda)), None)

    return render(request, "anagrafica/pages/formazione_istruttori.html", {
        "istruttori": istruttori,
        "form": TrainingInstructorForm(),
        "provider_form": TrainingProviderForm(),
        "aziende": aziende,
        "senza_azienda": senza_azienda,
        "is_editor": is_editor,
        "filtro_tipo": filtro_tipo,
        "filtro_azienda": filtro_azienda,
        "azienda_corrente": azienda_corrente,
        "q_search": q_search,
        "TIPO_CHOICES": TrainingInstructor.TIPO_CHOICES,
    })


@login_required
def formazione_istruttore_detail(request, istruttore_id: int):
    """Scheda del docente: chi è, da quale ente arriva, e cosa ha erogato.

    Le «Sessioni» sono quelle in cui è docente titolare **oppure** ha
    tenuto almeno una lezione: nel portale le due cose possono divergere
    (titolare della sessione, docente della singola giornata) e per la
    tracciabilità contano entrambe.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    istr = get_object_or_404(TrainingInstructor.objects.select_related("azienda"), pk=istruttore_id)

    # Due passaggi: prima gli id delle sessioni (stessa regola dell'elenco), poi la query annotata.
    sessioni_ids = _sessioni_per_istruttore([istr.pk])[istr.pk]
    sessioni = list(
        TrainingSession.objects.filter(pk__in=sessioni_ids)
        .select_related("corso")
        # Discenti: gli iscritti senza i ritirati.
        .annotate(n_iscritti=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True))
        .prefetch_related("lezioni")
        .order_by("-data_inizio")
    )

    # Ore del docente per sessione: la colonna della tabella e la tessera «Ore
    # erogate» (che ne è la somma) usano lo stesso calcolo. Erogate = giornate già
    # svolte di edizioni non annullate; i discenti sono quelli delle stesse edizioni.
    oggi_d = django_timezone.localdate()
    ore_erogate = 0.0
    erogate = []
    for sess in sessioni:
        valida = sess.stato != "ANNULLATA"
        sess.ore_docente = round(sum(
            lz.durata_ore for lz in sess.lezioni.all()
            if (lz.docente_id == istr.pk or (sess.docente_id == istr.pk and lz.docente_id is None))
            and lz.data and lz.data <= oggi_d
        ), 2) if valida else 0.0
        ore_erogate += sess.ore_docente
        if valida and sess.data_inizio and sess.data_inizio <= oggi_d:
            erogate.append(sess)
    corsi_distinti = len({s.corso_id for s in erogate})
    discenti = sum(s.n_iscritti for s in erogate)

    return render(request, "anagrafica/pages/formazione_istruttore_detail.html", {
        "istr": istr,
        "documenti": list(istr.documenti.all()),
        "doc_form": TrainingProviderDocumentForm(),
        "sessioni": sessioni,
        "ore_erogate": round(ore_erogate, 2),
        "corsi_distinti": corsi_distinti,
        "discenti": discenti,
        "is_editor": _helpers._can_edit_formazione(request),
    })


# -- Aziende formative (enti di formazione) -----------------------------------
# CRUD dalla stessa pagina dei docenti: l'ente non ha vita propria, esiste per
# raggruppare i docenti e per rispondere in verifica "chi ha erogato".

@login_required
@require_POST
def formazione_azienda_create(request):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare aziende formative.")
        return redirect("anagrafica:formazione_istruttori_list")
    form = TrainingProviderForm(request.POST)
    if form.is_valid():
        az = form.save()
        messages.success(request, f'Azienda formativa "{az.nome}" creata.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_istruttori_list")


@login_required
@require_POST
def formazione_azienda_edit(request, azienda_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare aziende formative.")
        return redirect("anagrafica:formazione_istruttori_list")
    az = get_object_or_404(TrainingProvider, pk=azienda_id)
    form = TrainingProviderForm(request.POST, instance=az)
    if form.is_valid():
        form.save()
        messages.success(request, f'Azienda formativa "{az.nome}" aggiornata.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_istruttori_list")


@login_required
def formazione_azienda_detail(request, azienda_id: int):
    """Scheda dell'ente: chi è, cosa ci ha erogato, con quali carte.

    È la pagina a cui porta la ricerca quando si cerca un ente formativo: la
    domanda dietro «cerco Formazione Sicura S.r.l.» non è «quali docenti ha»
    ma «cosa ci ha fatto». Il periodo (`?dal=`/`?al=`) ritaglia le erogazioni
    come sul libretto del dipendente.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    az = get_object_or_404(TrainingProvider, pk=azienda_id)
    dal, al = _helpers._periodo_da_request(request)

    from ..services.formazione_enti import erogazioni_di_ente

    erog = erogazioni_di_ente(az.pk, dal=dal, al=al)
    docenti = list(
        az.istruttori.annotate(n_sessioni=Count("sessioni", distinct=True)).order_by("nome")
    )
    return render(request, "anagrafica/pages/formazione_azienda_detail.html", {
        "az": az,
        "docenti": docenti,
        "documenti": list(az.documenti.all()),
        "doc_form": TrainingProviderDocumentForm(),
        "sessioni": erog["sessioni"],
        "per_corso": erog["per_corso"],
        "ore": erog["ore"],
        "discenti": erog["discenti"],
        "n_corsi": erog["n_corsi"],
        "dal": dal,
        "al": al,
        "periodo_attivo": bool(dal or al),
        "is_editor": _helpers._can_edit_formazione(request),
    })


@login_required
def formazione_enti_report(request):
    """«Chi ci ha formato»: una riga per ente, nel periodo scelto.

    Gli enti che nel periodo non hanno erogato niente restano in elenco a zero:
    un fornitore che non si usa più è un'informazione, non un'assenza.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    dal, al = _helpers._periodo_da_request(request)
    from ..services.formazione_enti import riepilogo_enti

    righe = riepilogo_enti(dal=dal, al=al)
    # ?erogato=1: solo gli enti con almeno un'edizione nel periodo (tessera «Enti che hanno erogato»).
    solo_erogato = request.GET.get("erogato") == "1"
    periodo_qs = urlencode([(k, v.isoformat()) for k, v in (("dal", dal), ("al", al)) if v])
    return render(request, "anagrafica/pages/formazione_enti_report.html", {
        "righe": righe,
        "righe_elenco": [r for r in righe if r["n_sessioni"]] if solo_erogato else righe,
        "solo_erogato": solo_erogato,
        "periodo_qs": periodo_qs,
        "dal": dal,
        "al": al,
        "periodo_attivo": bool(dal or al),
        "tot_sessioni": sum(r["n_sessioni"] for r in righe),
        "tot_ore": round(sum(r["ore"] for r in righe), 2),
        "tot_discenti": sum(r["discenti"] for r in righe),
        "enti_attivi": sum(1 for r in righe if r["n_sessioni"]),
    })


# ── Documenti di ente e docente ──────────────────────────────────────────────
# Accreditamento, contratto, CV, attestato del formatore: carte che in verifica
# vanno mostrate. Stesso trattamento degli altri documenti HR — archivio privato
# fuori webroot, download solo dalla view protetta, audit su ogni passaggio.

def _salva_documento_ente(request, *, azienda=None, docente=None):
    """Valida e salva l'upload. Ritorna il messaggio d'errore, o None."""
    uploaded = request.FILES.get("file")
    if not uploaded:
        return "Seleziona un file da caricare."

    # SEC: tipo verificato dal contenuto, senza ripiego sul Content-Type del browser.
    from ..services.upload_documenti import UploadMimeValidationError, valida_documento
    try:
        mime = valida_documento(uploaded, _helpers._ALLOWED_DOC_EXTENSIONS)
    except UploadMimeValidationError as exc:
        return f"File rifiutato: {exc} Ammessi: PDF, immagini (JPG, PNG, WEBP), DOC/DOCX, XLS/XLSX."

    form = TrainingProviderDocumentForm(request.POST, request.FILES)
    if not form.is_valid():
        return " ".join(str(e) for errs in form.errors.values() for e in errs)

    doc = form.save(commit=False)
    doc.azienda = azienda
    doc.docente = docente
    doc.nome_originale = (uploaded.name or "")[:255]
    doc.tipo_mime = mime
    doc.dimensione_bytes = uploaded.size
    doc.created_by = request.user
    doc.created_by_display = request.user.get_full_name() or request.user.username
    doc.save()

    try:
        from core.audit import log_action
        log_action(request, "FORMAZIONE_DOC_ENTE_UPLOAD", "anagrafica", {
            "documento_id": doc.pk, "tipo": doc.tipo,
            "azienda_id": azienda.pk if azienda else None,
            "docente_id": docente.pk if docente else None,
            "nome_originale": doc.nome_originale,
        })
    except Exception:
        logger.warning("Audit FORMAZIONE_DOC_ENTE_UPLOAD fallito", exc_info=True)
    return None


@login_required
@require_POST
def formazione_azienda_documento_add(request, azienda_id: int):
    az = get_object_or_404(TrainingProvider, pk=azienda_id)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per caricare documenti.")
        return redirect("anagrafica:formazione_azienda_detail", azienda_id=az.pk)
    errore = _salva_documento_ente(request, azienda=az)
    if errore:
        messages.error(request, errore)
    else:
        messages.success(request, "Documento caricato.")
    return redirect("anagrafica:formazione_azienda_detail", azienda_id=az.pk)


@login_required
@require_POST
def formazione_istruttore_documento_add(request, istruttore_id: int):
    istr = get_object_or_404(TrainingInstructor, pk=istruttore_id)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per caricare documenti.")
        return redirect("anagrafica:formazione_istruttore_detail", istruttore_id=istr.pk)
    errore = _salva_documento_ente(request, docente=istr)
    if errore:
        messages.error(request, errore)
    else:
        messages.success(request, "Documento caricato.")
    return redirect("anagrafica:formazione_istruttore_detail", istruttore_id=istr.pk)


@login_required
@require_POST
def formazione_ente_documento_delete(request, documento_id: int):
    doc = get_object_or_404(TrainingProviderDocument, pk=documento_id)
    azienda_id, docente_id, nome = doc.azienda_id, doc.docente_id, doc.nome_originale
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare documenti.")
    else:
        doc.delete()
        try:
            from core.audit import log_action
            log_action(request, "FORMAZIONE_DOC_ENTE_ELIMINATO", "anagrafica", {
                "documento_id": documento_id, "azienda_id": azienda_id,
                "docente_id": docente_id, "nome_originale": nome,
            })
        except Exception:
            logger.warning("Audit FORMAZIONE_DOC_ENTE_ELIMINATO fallito", exc_info=True)
        messages.success(request, "Documento eliminato.")
    if azienda_id:
        return redirect("anagrafica:formazione_azienda_detail", azienda_id=azienda_id)
    return redirect("anagrafica:formazione_istruttore_detail", istruttore_id=docente_id)


@login_required
def formazione_ente_documento_download(request, documento_id: int):
    """Scarica il documento dall'archivio privato (ACL formazione + audit)."""
    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    doc = get_object_or_404(TrainingProviderDocument, pk=documento_id)
    if not doc.file:
        return HttpResponse("File non disponibile.", status=404)
    try:
        from core.audit import log_action
        log_action(request, "FORMAZIONE_DOC_ENTE_DOWNLOAD", "anagrafica", {
            "documento_id": doc.pk, "tipo": doc.tipo,
            "azienda_id": doc.azienda_id, "docente_id": doc.docente_id,
        })
    except Exception:
        logger.warning("Audit FORMAZIONE_DOC_ENTE_DOWNLOAD fallito", exc_info=True)
    from django.http import FileResponse
    try:
        fh = doc.file.open("rb")
    except FileNotFoundError:
        return HttpResponse("File non trovato sul server.", status=404)
    filename = doc.nome_originale or f"documento_{doc.pk}.bin"
    resp = FileResponse(fh, as_attachment=True, filename=filename)
    from core.download_security import harden_file_response
    return harden_file_response(resp, filename, inline=False)


# ── Espansione della tabella corsi: corso → edizioni → lezioni ───────────────
# Il catalogo corsi è l'elenco di ciò che *si può* fare; per sapere cosa è stato
# davvero erogato bisognava aprire il corso, poi l'edizione, poi le giornate.
# I due frammenti qui sotto aprono quei due livelli dentro la riga, caricati
# solo quando servono: 50 corsi × edizioni × lezioni renderizzati sempre
# sarebbero una pagina enorme per una cosa che si guarda una riga alla volta.

@login_required
def formazione_corso_espansione(request, corso_id: int):
    """Frammento HTMX: le edizioni di un corso, dentro la riga della tabella."""
    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    sessioni = list(
        corso.sessioni
        .select_related("docente", "docente__azienda")
        .annotate(n_iscritti=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True), n_lezioni=Count("lezioni", distinct=True))
        .order_by("-data_inizio")
    )
    return render(request, "anagrafica/partials/_formazione_corso_espansione.html", {
        "corso": corso,
        "sessioni": sessioni,
    })


@login_required
def formazione_sessione_espansione(request, sessione_id: int):
    """Frammento HTMX: le giornate di un'edizione, dentro la riga espansa."""
    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    lezioni = list(
        sessione.lezioni.select_related("docente").order_by("data", "ora_inizio")
    )
    return render(request, "anagrafica/partials/_formazione_sessione_espansione.html", {
        "sessione": sessione,
        "lezioni": lezioni,
    })


@login_required
@require_POST
def formazione_azienda_delete(request, azienda_id: int):
    """Elimina l'ente solo se non ha docenti; altrimenti lo disattiva.

    Stessa prudenza già applicata ai docenti: quello che è citato da altro non
    sparisce, si spegne — così lo storico resta leggibile.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare aziende formative.")
        return redirect("anagrafica:formazione_istruttori_list")
    az = get_object_or_404(TrainingProvider, pk=azienda_id)
    if az.istruttori.exists():
        az.is_active = False
        az.save(update_fields=["is_active"])
        messages.warning(request, f'Azienda formativa "{az.nome}" disattivata (ha docenti associati).')
    else:
        nome = az.nome
        az.delete()
        messages.success(request, f'Azienda formativa "{nome}" eliminata.')
    return redirect("anagrafica:formazione_istruttori_list")


@login_required
@require_POST
def formazione_istruttore_create(request):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare istruttori.")
        return redirect("anagrafica:formazione_istruttori_list")
    form = TrainingInstructorForm(request.POST)
    if form.is_valid():
        istr = form.save()
        messages.success(request, f'Istruttore "{istr.nome}" creato.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_istruttori_list")


@login_required
@require_POST
def formazione_istruttore_edit(request, istruttore_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare istruttori.")
        return redirect("anagrafica:formazione_istruttori_list")
    istr = get_object_or_404(TrainingInstructor, pk=istruttore_id)
    form = TrainingInstructorForm(request.POST, instance=istr)
    if form.is_valid():
        form.save()
        messages.success(request, f'Istruttore "{istr.nome}" aggiornato.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_istruttori_list")


@login_required
@require_POST
def formazione_istruttore_delete(request, istruttore_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare istruttori.")
        return redirect("anagrafica:formazione_istruttori_list")
    istr = get_object_or_404(TrainingInstructor, pk=istruttore_id)
    if istr.sessioni.exists() or istr.lezioni.exists():
        istr.is_active = False
        istr.save()
        messages.warning(request, f'Istruttore "{istr.nome}" disattivato (ha edizioni/lezioni associate).')
    else:
        nome = istr.nome
        istr.delete()
        messages.success(request, f'Istruttore "{nome}" eliminato.')
    return redirect("anagrafica:formazione_istruttori_list")


# ============================================================================
# FORMAZIONE HR — Sessioni formative (PATCH-04)
# ============================================================================

@login_required
def formazione_sessioni_list(request):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    filtro_corso  = request.GET.get("corso", "")
    filtro_stato  = request.GET.get("stato", "")
    filtro_anno   = request.GET.get("anno", "")
    filtro_modalita = request.GET.get("modalita", "")
    q_search      = (request.GET.get("q") or "").strip()
    if filtro_modalita not in dict(TrainingSession.MODALITA_CHOICES):
        filtro_modalita = ""

    # Valori non numerici ignorati (prima davano errore 500 sul filtro).
    filtro_corso = filtro_corso if filtro_corso.isdigit() else ""
    filtro_anno = filtro_anno if filtro_anno.isdigit() else ""

    from ..services import formazione_aula as _aula
    _aula.aggiorna_stati()
    da_chiudere = request.GET.get("da_chiudere") == "1"
    da_approvare = not da_chiudere and request.GET.get("da_approvare") == "1"
    n_da_chiudere = _aula.da_chiudere().count()
    n_da_approvare = TrainingSession.objects.filter(_aula.q_da_approvare()).count()
    conteggi = {"n_iscritti_tot": Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True),
                "n_aperti": Count("iscrizioni", filter=Q(iscrizioni__stato__in=_aula.STATI_APERTI), distinct=True)}
    # Gli ex dipendenti non sono esiti aperti: la chiusura li propone «Ritirato».
    from ..services.training_eligibility import _cessati_ids
    _cessati = _cessati_ids()
    if _cessati:
        conteggi["n_aperti"] = Count("iscrizioni", filter=Q(iscrizioni__stato__in=_aula.STATI_APERTI)
                                     & ~Q(iscrizioni__legacy_anagrafica_id__in=_cessati), distinct=True)
    if da_chiudere:
        qs = _aula.da_chiudere().select_related("corso", "corso__piano", "docente").annotate(**conteggi)
    else:
        qs = TrainingSession.objects.select_related("corso", "corso__piano", "docente").annotate(**conteggi)
        if da_approvare:
            qs = qs.filter(_aula.q_da_approvare())
    if filtro_corso:
        qs = qs.filter(corso_id=int(filtro_corso))
    if filtro_stato == "NON_ANNULLATE":  # dalla tessera «Sessioni» della scheda corso
        qs = qs.exclude(stato="ANNULLATA")
    elif filtro_stato:
        qs = qs.filter(stato=filtro_stato)
    if filtro_modalita:
        qs = qs.filter(modalita=filtro_modalita)
    if filtro_anno:
        qs = qs.filter(data_inizio__year=int(filtro_anno))
    if q_search:
        qs = qs.filter(
            Q(codice_sessione__icontains=q_search) |
            Q(codice_precedente__icontains=q_search) |
            Q(corso__titolo__icontains=q_search) |
            Q(sede__icontains=q_search)
        )

    paginator = Paginator(qs.order_by("-data_fine" if da_chiudere else "-data_inizio"), 100 if da_chiudere else 50)
    page_obj  = paginator.get_page(request.GET.get("page"))
    if da_chiudere:
        for s in page_obj:
            s.manca_testo, s.manca_tono = _aula.cosa_manca_breve(s)

    import json

    corsi_attivi = list(TrainingCourse.objects.filter(is_active=True).order_by("titolo"))
    anni = list(
        TrainingSession.objects
        .values_list("data_inizio__year", flat=True)
        .distinct()
        .order_by("-data_inizio__year")
    )

    return render(request, "anagrafica/pages/formazione_sessioni.html", {
        "page_obj": page_obj,
        "is_editor": is_editor,
        "filtro_corso": filtro_corso,
        "filtro_stato": filtro_stato,
        "filtro_anno": filtro_anno,
        "filtro_modalita": filtro_modalita,
        "q_search": q_search,
        "corsi_attivi": corsi_attivi,
        "anni": anni,
        "STATO_CHOICES": TrainingSession.STATO_CHOICES,
        "MODALITA_CHOICES": TrainingSession.MODALITA_CHOICES,
        "modalita_options_json": json.dumps([list(c) for c in TrainingSession.MODALITA_CHOICES]),
        "da_chiudere": da_chiudere,
        "n_da_chiudere": n_da_chiudere,
        "da_approvare": da_approvare,
        "n_da_approvare": n_da_approvare,
    })


@login_required
@require_POST
def formazione_rinnovo_da_scadenzario(request):
    """Punto d'ingresso «seleziona dipendenti → sessione di rinnovo»: raccoglie i
    dipendenti selezionati per un corso e li porta nel FLUSSO STANDARD di creazione
    sessione (``formazione_sessione_create``). Gli id restano in ``request.session``
    e vengono iscritti in blocco al salvataggio della sessione."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare sessioni di rinnovo.")
        return redirect("anagrafica:formazione_scadenzario")
    try:
        corso = TrainingCourse.objects.get(pk=request.POST.get("corso_id"), is_active=True)
    except (TrainingCourse.DoesNotExist, ValueError, TypeError):
        messages.error(request, "Corso non valido.")
        return redirect("anagrafica:formazione_scadenzario")
    ids, seen = [], set()
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit():
            lid = int(s)
            if lid > 0 and lid not in seen:
                seen.add(lid)
                ids.append(lid)
    back = _helpers.back_sicuro(request, request.POST.get("back"))
    if not ids:
        messages.warning(request, "Nessun dipendente selezionato.")
        return redirect(back or reverse("anagrafica:scadenzario"))
    request.session["rinnovo_preselect"] = {"corso": corso.pk, "ids": ids, "back": back}
    n = len(ids)
    messages.info(request, f"{n} dipendent{'e' if n == 1 else 'i'} da iscrivere: scegli un'edizione già "
                           "pianificata oppure compila la nuova edizione.")
    return redirect(f"{reverse('anagrafica:formazione_sessione_create')}?corso={corso.pk}&rinnovo=1")


def _iscrivi_preselezione(request, sessione) -> int:
    """Iscrive in blocco (idempotente) i dipendenti preselezionati da «↻ Iscrivi»."""
    pre = request.session.get("rinnovo_preselect") or {}
    n_new = 0
    from ..services.esterni import togli_esterni
    for lid in togli_esterni(pre.get("ids") or []):
        _, created = TrainingEnrollment.objects.get_or_create(
            sessione=sessione, legacy_anagrafica_id=lid,
            defaults={"stato": "ISCRITTO", "iscritto_da": request.user},
        )
        n_new += created
    return n_new


def _dopo_azione(request, nome_url: str, sessione_id: int):
    """Dopo un'azione sulla sessione: torna al percorso guidato se è partita da lì
    (``next`` nel POST, stesso host), altrimenti alla pagina di sempre."""
    from core.redirects import safe_next
    return redirect(safe_next(request, request.POST.get("next"),
                              reverse(nome_url, args=[sessione_id])))


def _agli_iscritti(sessione, back: str):
    """Pagina iscritti della sessione, con «Torna a dove eri» se l'azione era partita altrove."""
    return redirect(_helpers.con_back(
        reverse("anagrafica:formazione_sessione_iscritti", args=[sessione.pk]), back))


@login_required
@require_POST
def formazione_rinnovo_in_sessione(request, sessione_id: int):
    """«↻ Iscrivi» su un'edizione già pianificata dello stesso corso, invece di crearne una nuova."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per iscrivere dipendenti.")
        return redirect("anagrafica:formazione_sessioni_list")
    sessione = get_object_or_404(TrainingSession, pk=sessione_id, stato__in=["PIANIFICATA", "IN_CORSO"])
    pre = request.session.get("rinnovo_preselect") or {}
    if pre.get("corso") != sessione.corso_id or not pre.get("ids"):
        messages.warning(request, "Nessun dipendente da iscrivere per questo corso.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione.pk)
    n_new = _iscrivi_preselezione(request, sessione)
    request.session.pop("rinnovo_preselect", None)
    messages.success(request, f'{n_new} dipendent{"e" if n_new == 1 else "i"} iscritt{"o" if n_new == 1 else "i"} '
                              f'a "{sessione.codice_sessione}".')
    return _agli_iscritti(sessione, pre.get("back") or "")


def _ultime_edizioni_per_corso() -> dict:
    """``{corso_id: dati}`` dell'edizione più recente di ogni corso attivo, per il
    pulsante «Come l'ultima edizione» del form di creazione."""
    esito: dict[str, dict] = {}
    righe = (
        TrainingSession.objects.exclude(stato="ANNULLATA").filter(corso__is_active=True)
        .order_by("corso_id", "-data_inizio", "-pk")
        .values("pk", "corso_id", "codice_sessione", "data_inizio", "modalita", "sede",
                "docente_id", "docente_ente_id", "docente_nome", "sala__nome")
    )
    oggi = django_timezone.localdate()
    for r in righe:
        chiave = str(r["corso_id"])
        # Vince l'edizione più recente già partita; una futura solo se non ce ne sono.
        if chiave in esito and (esito[chiave]["_passata"] or not (r["data_inizio"] and r["data_inizio"] <= oggi)):
            continue
        esito[chiave] = {
            "id": r["pk"], "codice": r["codice_sessione"],
            "data": r["data_inizio"].strftime("%d-%m-%Y") if r["data_inizio"] else "",
            "modalita": r["modalita"] if r["modalita"] != "ONLINE" else "", "sede": r["sede"] or "",
            "docente": r["docente_id"] or "", "docente_ente": r["docente_ente_id"] or "",
            "docente_nome": r["docente_nome"] or "", "sala": r["sala__nome"] or "",
            "_passata": bool(r["data_inizio"] and r["data_inizio"] <= oggi),
        }
    return esito


@login_required
def formazione_sessione_create(request):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per creare edizioni formative.")
        return redirect("anagrafica:formazione_sessioni_list")
    if request.method == "POST":
        form = TrainingSessionForm(request.POST)
        if form.is_valid():
            sessione = form.save(commit=False)
            sessione.created_by = request.user
            sessione.save()
            # L'edizione parte dal programma del corso, come copia modificabile:
            # documenterà ciò che ha davvero erogato anche se il corso cambierà.
            from ..services.formazione_pianificazione import copia_programma_dal_corso
            copia_programma_dal_corso(sessione)
            # Materiale del corso spuntato nel form: copiato sull\'edizione (copia,
            # non collegamento, come il programma qui sopra).
            # «Come l'ultima edizione»: la sala non è nel form, arriva dall'edizione scelta.
            come = str(request.POST.get("come_edizione") or "")
            if come.isdigit() and not sessione.sala_id:
                origine = TrainingSession.objects.filter(pk=int(come), corso_id=sessione.corso_id).first()
                if origine is not None and origine.sala_id:
                    sessione.sala_id = origine.sala_id
                    sessione.save(update_fields=["sala"])
            n_allegati = form.copia_allegati(user=request.user)
            if n_allegati:
                messages.info(
                    request,
                    f"{n_allegati} allegat{'o' if n_allegati == 1 else 'i'} del corso "
                    f"riportat{'o' if n_allegati == 1 else 'i'} sull\'edizione.",
                )
            # Rinnovo dallo scadenzario: se ci sono dipendenti pre-selezionati per
            # QUESTO corso, iscrivili in blocco (idempotente) e vai agli iscritti.
            pre = request.session.get("rinnovo_preselect")
            if pre and pre.get("corso") == sessione.corso_id and pre.get("ids"):
                n_new = _iscrivi_preselezione(request, sessione)
                request.session.pop("rinnovo_preselect", None)
                messages.success(request, f'Edizione "{sessione.codice_sessione}" creata; {n_new} dipendenti iscritti.')
                return _agli_iscritti(sessione, pre.get("back") or "")
            if sessione.modalita == "ONLINE":
                messages.success(request, f'Edizione "{sessione.codice_sessione}" creata: ora slide, test e invio.')
                return redirect("anagrafica:sessione_online_prepara", sessione_id=sessione.pk)
            # Percorso guidato: giornate, iscritti e «pronta» uno dopo l'altro,
            # senza ripartire ogni volta dalla pagina della sessione.
            messages.success(request, f'Edizione "{sessione.codice_sessione}" creata: ora giornate e iscritti.')
            return redirect("anagrafica:formazione_sessione_prepara", sessione_id=sessione.pk)
    else:
        initial = {}
        if request.GET.get("corso"):
            initial["corso"] = request.GET.get("corso")
        # Una preselezione vale solo per il giro di «↻ Iscrivi» appena partito:
        # aprendo la pagina in altro modo non deve iscrivere nessuno per sbaglio.
        if not request.GET.get("rinnovo"):
            request.session.pop("rinnovo_preselect", None)
        form = TrainingSessionForm(initial=initial)
    rinnovo = None
    pre = request.session.get("rinnovo_preselect")
    if pre and pre.get("ids"):
        rinnovo = {
            "n": len(pre["ids"]),
            "back": pre.get("back") or "",
            "sessioni": list(TrainingSession.objects.filter(
                corso_id=pre.get("corso"), stato__in=["PIANIFICATA", "IN_CORSO"])
                .order_by("data_inizio")[:8]),
        }
    return render(request, "anagrafica/pages/formazione_sessione_form.html", {
        "modalita_aiuto": TrainingSession.MODALITA_AIUTO,
        "form": form,
        "modo": "crea",
        "ultime_edizioni": _ultime_edizioni_per_corso(),
        "rinnovo": rinnovo,
    })


@login_required
def formazione_sessione_detail(request, sessione_id: int):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    from ..services.formazione_aula import aggiorna_stati
    aggiorna_stati()
    sessione = get_object_or_404(
        TrainingSession.objects.select_related(
            "corso", "corso__piano", "corso__ente_formativo", "docente", "docente_ente",
        ),
        pk=sessione_id,
    )
    lezioni  = list(sessione.lezioni.select_related("docente").order_by("data", "ora_inizio"))
    n_iscritti = sessione.iscrizioni.exclude(stato="RITIRATO").count()

    # Presenze registrate per lezione (1 query aggregata).
    presenze_per_lezione = {
        row["lezione_id"]: row["n"]
        for row in (
            TrainingLessonAttendance.objects
            .filter(lezione__sessione=sessione)
            .values("lezione_id")
            .annotate(n=Count("id"))
        )
    }
    # Documenti: tutta l'edizione, giornata per giornata.
    from ..views_allegati import contesto_documenti
    documenti = contesto_documenti(request, sessione)
    documenti_di = {g["lezione"].pk: g for g in documenti["gruppi"] if g["lezione"]}
    for lz in lezioni:
        lz.n_presenze = presenze_per_lezione.get(lz.pk, 0)
        lz.documenti = documenti_di.get(lz.pk)

    # Programma dell'edizione con la copertura: per ogni argomento, in quali
    # giornate è stato svolto. È il confronto fra previsto ed erogato.
    programma = list(sessione.programma.prefetch_related("lezioni"))
    for voce in programma:
        svolte = {lz.pk for lz in voce.lezioni.all()}
        voce.giornate_svolte = sorted(
            lz.numero for lz in lezioni if lz.pk in svolte
        )
        voce.scelte_giornate = [
            {"lezione": lz, "segnata": lz.pk in svolte} for lz in lezioni
        ]
    programma_scoperti = sum(1 for v in programma if not v.giornate_svolte)

    edit_form   = TrainingSessionForm(instance=sessione)
    lezione_form = TrainingLessonForm(sessione=sessione)
    # Monte ore pianificato vs durata teorica del corso: lo scostamento è il primo
    # segnale che il calendario non regge (pausa dimenticata, giornata mancante).
    from ..models_formazione import ore_per_partecipante
    ore_pianificate = ore_per_partecipante(lezioni)
    ore_teoriche = float(sessione.corso.durata_ore_teorica or 0)
    ore_scostamento = round(ore_pianificate - ore_teoriche, 2) if ore_teoriche else 0.0

    # Gruppi gemelli della stessa edizione (corso diviso per motivi logistici):
    # ogni gruppo È una sessione a sé, l'edizione li tiene solo collegati in UI.
    gruppi_gemelli = list(
        sessione.sessioni_gemelle()
        .select_related("docente")
        .annotate(n_iscritti_gruppo=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True))
    )
    dividi_form = TrainingDividiGruppiForm(initial={"n_gruppi": 2})

    # Edizione chiusa: i comandi di modifica spariscono (il server li rifiuta
    # comunque) e resta il pannello di chiusura con riapertura motivata.
    from ..services.formazione_integrita import motivo_blocco_edizione, requisiti_approvazione
    can_approve = _can_approve_formazione(request)
    gestore = is_editor
    is_editor = is_editor and not sessione.is_chiusa and sessione.stato != "ANNULLATA"
    dovuta = sessione.verifica_nc_dovuta_dal

    from ..services import percorsi
    from ..services.formazione_lezioni import dati_calendario

    return render(request, "anagrafica/pages/formazione_sessione_detail.html", {
        "percorsi_nati": list(sessione.percorsi.select_related("sessione")),
        "da_convertire": list(percorsi.candidate().filter(sessione=sessione)) if gestore else [],
        "gestore":      gestore,
        "can_approve":  can_approve,
        "can_reopen":   gestore and (can_approve or not sessione.is_approvata),
        "motivo_blocco": motivo_blocco_edizione(sessione),
        "requisiti_approvazione": requisiti_approvazione(sessione),
        "verifica_nc_scaduta": bool(dovuta and dovuta <= django_timezone.localdate()),
        "sessione":     sessione,
        "lezioni":      lezioni,
        "n_iscritti":   n_iscritti,
        "edit_form":    edit_form,
        "lezione_form": lezione_form,
        "ore_pianificate": ore_pianificate,
        "ore_teoriche":    ore_teoriche,
        "ore_scostamento": ore_scostamento,
        # Online (slide + test) senza giornate: niente ore d'aula, generatore e programma.
        "solo_online":    sessione.modalita == "ONLINE" and not lezioni,
        "programma":          programma,
        "programma_scoperti": programma_scoperti,
        "is_editor":    is_editor,
        "d": documenti,
        "lezioni_dati":  dati_calendario(sessione, lezioni, lezione_form) if is_editor else None,
        "gruppi_gemelli": gruppi_gemelli,
        "dividi_form":    dividi_form,
        "online":         _contesto_lezione_online(request, sessione),
        "link_pubblico":  _link_pubblico(request, sessione.corso),
        "pannello":       request.GET.get("pannello", ""),
        "risposte_di":    _risposte_lezione_online(request, sessione),
        "guestportal_ok": _guestportal_ok(),
        "preparazione":   _preparazione(sessione, len(lezioni), n_iscritti),
        **_contesto_aula(sessione),
    })


def _preparazione(sessione, n_lezioni: int, n_iscritti: int) -> dict | None:
    """Percorso «Prepara la sessione» ancora a metà (mancano giornate o iscritti):
    la fase «Prima» mostra «Riprendi la preparazione». None per le online, che
    hanno il proprio percorso, e per le edizioni chiuse o annullate."""
    if sessione.modalita == "ONLINE" or sessione.stato not in ("PIANIFICATA", "IN_CORSO") or sessione.is_approvata:
        return None
    from ..views_sessione_prepara import stato_preparazione
    stato = stato_preparazione(sessione, n_lezioni=n_lezioni, n_iscritti=n_iscritti)
    return None if stato["completa"] else stato


def _guestportal_ok() -> bool:
    try:
        from fornitori import guestportal as gp
        return bool(gp.db_configurato())
    except Exception:
        return False


def _contesto_aula(sessione) -> dict:
    """Fasi Prima · Durante · Dopo: in aula (giornate, QR) e online (pubblica, fino alla scadenza, chiudi)."""
    from ..services import formazione_aula as aula
    if sessione.modalita == "ONLINE":
        try:
            return {"aula_fase": aula.fase(sessione), "aula_online": True,
                    "aula_scadenza_online": aula.scadenza_online(sessione)}
        except Exception:
            logger.exception("Fasi online non calcolate (sessione %s)", sessione.pk)
            return {"aula_fase": ""}
    try:
        oggi_lz = aula.lezione_di_oggi(sessione)
        return {
            "aula_fase": aula.fase(sessione),
            "aula_lezione_oggi": oggi_lz,
            "aula_firme_oggi": oggi_lz.presenze.filter(firma_ingresso=True).count() if oggi_lz else 0,
            "aula_test_aperto": aula.test_aperto(sessione),
        }
    except Exception:
        logger.exception("Fasi d'aula non calcolate (sessione %s)", sessione.pk)
        return {"aula_fase": ""}


def _contesto_lezione_online(request, sessione):
    from ..views_sessione_online import contesto_gestione
    # Sessione in aula con il solo test dal telefono: il riquadro della lezione online
    # (slide, pubblicazione) non serve, il test si gestisce dal QR d'aula.
    if sessione.modalita not in ("ONLINE", "MISTO"):
        from ..services.sessione_online import config, n_slide
        cfg = config(sessione)
        if cfg is not None and not cfg.pubblicata_il and not n_slide(sessione):
            return None
    try:
        return contesto_gestione(request, sessione)
    except Exception:
        logger.exception("Riquadro lezione online non calcolato (sessione %s)", sessione.pk)
        return None


def _risposte_lezione_online(request, sessione):
    """Tentativi della persona scelta (pannello laterale «Vedi risposte»)."""
    raw = request.GET.get("risposte") or ""
    if not raw.isdigit():
        return None
    from ..models_sessione_online import TrainingSessionAttempt
    from ..services.sessione_online import righe_gestione, config
    e = TrainingEnrollment.objects.filter(pk=int(raw), sessione=sessione).first()
    cfg = config(sessione)
    if e is None or cfg is None:
        return None
    nome = next((r["nome"] for r in righe_gestione(sessione, cfg, 0) if r["enrollment"].pk == e.pk), "")
    return {"enrollment": e, "nome": nome,
            "tentativi": list(TrainingSessionAttempt.objects.filter(enrollment=e).order_by("-inviato_il"))}


@login_required
@require_POST
def formazione_sessione_edit(request, sessione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessioni_list")
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    form = TrainingSessionForm(request.POST, instance=sessione)
    if form.is_valid():
        form.save()
        messages.success(request, f'Edizione "{sessione.codice_sessione}" aggiornata.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_sessione_delete(request, sessione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per eliminare edizioni formative.")
        return redirect("anagrafica:formazione_sessioni_list")
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="approvata")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    if sessione.iscrizioni.exists():
        messages.error(
            request,
            f'L\'edizione "{sessione.codice_sessione}" ha iscrizioni. '
            "Rimuovi prima gli iscritti o annulla l'edizione.",
        )
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    corso_id = sessione.corso_id
    codice   = sessione.codice_sessione
    n_lezioni = sessione.lezioni.count()
    sessione.delete()
    _audit_formazione(request, "sessione_eliminata", {
        "sessione_id": sessione_id, "codice_sessione": codice,
        "corso_id": corso_id, "lezioni_eliminate": n_lezioni,
    })
    messages.success(request, f'Edizione "{codice}" eliminata.')
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


# ── Lezioni ──────────────────────────────────────────────────────────────────

@risponde_giornate
@login_required
@require_POST
def formazione_lezione_add(request, sessione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    form = TrainingLessonForm(request.POST, sessione=sessione)
    if form.is_valid():
        lezione = form.save(commit=False)
        lezione.sessione = sessione
        lezione.updated_by = request.user
        lezione.save()
        messages.success(request, f'Giornata {lezione.numero} aggiunta.')
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)


@risponde_giornate
@login_required
@require_POST
def formazione_lezione_edit(request, sessione_id: int, lezione_id: int):
    """Data, orario e pausa di una giornata (e, se inviati, argomento, docente e note)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    lezione  = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)
    if lezione.presenze.exists():
        # Le firme valgono per quel giorno e quell'orario.
        messages.error(request, f"La giornata {lezione.numero} ha già presenze registrate: data e orario non si cambiano.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)
    form = TrainingLessonForm(request.POST, instance=lezione, sessione=sessione)
    altri = ("argomento", "docente", "docente_ente", "docente_nome", "note")
    if not any(campo in request.POST for campo in altri):
        for campo in altri:  # solo il calendario: il resto della giornata resta com'è
            del form.fields[campo]
    if form.is_valid():
        spostata = {"data", "ora_inizio", "ora_fine"} & set(form.changed_data)
        rimaste = 0
        if spostata and lezione.outlook_event_id:
            if attesa := chiede_conferma(request, f"Spostare la giornata {lezione.numero}? La prenotazione della sala "
                                                  "in Outlook viene cancellata: poi si prenota di nuovo."):
                return attesa
            from ..services.formazione_preparazione import libera_giornate
            _cancellate, rimaste = libera_giornate([lezione])
            lezione.outlook_event_id = lezione.outlook_organizer_email = ""
        lz = form.save(commit=False)
        lz.updated_by = request.user
        lz.save()
        messages.success(request, f'Giornata {lezione.numero} aggiornata.')
        if rimaste:
            messages.warning(request, "La prenotazione di prima è rimasta in Outlook: cancellala a mano dal calendario.")
    else:
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
    return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)


@login_required
@require_POST
def formazione_lezione_delete(request, sessione_id: int, lezione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    lezione = get_object_or_404(TrainingLesson, pk=lezione_id, sessione_id=sessione_id)
    from ..services.formazione_preparazione import togli_giornate
    tolte, rimaste = togli_giornate(lezione.sessione, [lezione.pk])  # libera anche la sala in Outlook
    for dettaglio in tolte:
        _audit_formazione(request, "lezione_eliminata", {"sessione_id": sessione_id, **dettaglio})
    messages.success(request, f'Lezione {lezione.numero} eliminata.')
    if rimaste:
        messages.warning(request, "La prenotazione della sala è rimasta in Outlook: cancellala a mano dal calendario.")
    return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)


@risponde_giornate
@login_required
@require_POST
def formazione_lezioni_genera(request, sessione_id: int):
    """Genera in blocco le giornate della sessione con un orario-tipo comune.

    Una lezione per ogni giorno dell'intervallo che cade nei giorni della
    settimana selezionati (o per ogni data puntuale indicata), pausa scalata
    dalle ore formative. Salta i giorni che hanno già una lezione, così si può
    rilanciare dopo aver allungato la sessione."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    form = TrainingLezioniGeneraForm(request.POST)
    if not form.is_valid():
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)

    from ..services.formazione_pianificazione import genera_lezioni, giorni_da_pianificare
    cd = form.cleaned_data
    date_puntuali = cd.get("date_puntuali_lista") or []
    giorni_settimana = None if date_puntuali else {int(g) for g in cd.get("giorni_settimana") or []}
    # Generazione e allargamento dell'intervallo sono un'unica mossa: un errore a
    # meta' non deve lasciare lezioni fuori dalle date dichiarate dalla sessione.
    with transaction.atomic():
        richiesti = giorni_da_pianificare(
            sessione, giorni_settimana=giorni_settimana, date_puntuali=date_puntuali or None,
        )
        creati = genera_lezioni(
            sessione,
            ora_inizio=cd["ora_inizio"],
            ora_fine=cd["ora_fine"],
            pausa_minuti=cd.get("pausa_minuti") or 0,
            argomento=cd.get("argomento") or "",
            docente=cd.get("docente"),
            giorni_settimana=giorni_settimana,
            date_puntuali=date_puntuali or None,
            user=request.user,
        )
        if date_puntuali:
            # Date puntuali possono cadere fuori dall'intervallo attuale: lo si allarga
            # per tenerlo coerente con le lezioni effettivamente a calendario.
            aggiorna = {}
            if min(date_puntuali) < sessione.data_inizio:
                aggiorna["data_inizio"] = min(date_puntuali)
            if max(date_puntuali) > sessione.data_fine:
                aggiorna["data_fine"] = max(date_puntuali)
            if aggiorna:
                for campo, valore in aggiorna.items():
                    setattr(sessione, campo, valore)
                sessione.save(update_fields=list(aggiorna.keys()))
    gia_presenti = len(richiesti) - len(creati)
    if creati:
        ore = round(sum(lz.durata_ore for lz in creati), 2)
        # Generazione parziale: dire quante erano gia' a calendario evita che
        # "3 giornate generate" su 5 richieste sembri una perdita di dati.
        extra = f' {gia_presenti} erano già a calendario.' if gia_presenti else ""
        messages.success(
            request,
            f'{len(creati)} giornat{"a" if len(creati) == 1 else "e"} generat'
            f'{"a" if len(creati) == 1 else "e"} ({ore:g} ore formative).{extra}',
        )
    else:
        messages.info(
            request,
            "Nessuna giornata da generare: i giorni scelti hanno già una lezione "
            "(o non cadono nei giorni della settimana selezionati).",
        )
    return _dopo_azione(request, "anagrafica:formazione_sessione_detail", sessione_id)


@login_required
@require_POST
def formazione_sessione_dividi_gruppi(request, sessione_id: int):
    """Divide gli iscritti già presenti nella sessione in più gruppi logistici.

    Caso reale: 10 iscritti su un'unica sessione, ma l'aula (o il turno) non li
    contiene tutti insieme — servono 2 gruppi da 5, ciascuno con il proprio
    calendario. Dal 16/12/2026 i gruppi stanno dentro l'edizione (giornate per gruppo
    e turni): vedi services.formazione_gruppi."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare edizioni formative.")
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "detail", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    form = TrainingDividiGruppiForm(request.POST)
    if not form.is_valid():
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)

    from ..services.formazione_gruppi import dividi as dividi_gruppi
    cd = form.cleaned_data
    try:
        gruppi = dividi_gruppi(sessione, cd["n_gruppi"], request.user,
                               giorni_tra_gruppi=cd.get("giorni_tra_gruppi") or 0)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)

    messages.success(
        request,
        f"Divisa in {len(gruppi)} gruppi dentro l'edizione: ognuno ha le sue giornate, "
        "registro e chiusura restano uno.",
    )
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


# ============================================================================
# FORMAZIONE HR — Iscritti e Presenze (PATCH-05)
# ============================================================================

def _can_approve_formazione(request) -> bool:
    """Approvazione MOD.040 (MT CN 06 §9.3): MSM, o MSO quale delegato.

    Permesso canonico dedicato, non derivato dalla gestione: chi registra i
    corsi non approva per default. Superutenti e admin legacy passano."""
    if request.user.is_superuser:
        return True
    legacy_user = get_legacy_user(request.user)
    if is_legacy_admin(legacy_user):
        return True
    if _helpers._ruoli_attivi():
        return _helpers._puo_su_tutti(request, "formazione", "approvare")
    return _helpers._has_canonical_grant(request, PERM_FORMAZIONE_APPROVE, legacy_user=legacy_user)


def _redirect_se_edizione_chiusa(request, sessione_id: int, dest: str = "detail", *,
                                 livello: str = "chiusa", lezione_id: int | None = None):
    """Redirect con messaggio se l'edizione è chiusa, None se si può procedere.

    ``livello="chiusa"`` blocca le edizioni COMPLETATE o approvate (calendario,
    iscritti, presenze); ``livello="approvata"`` solo quelle approvate (esiti
    degli iscritti, che si chiudono dopo la fine dell'edizione)."""
    from ..services.formazione_integrita import motivo_blocco_edizione

    sessione = TrainingSession.objects.filter(pk=sessione_id).first()
    if sessione is None:
        return None
    if livello == "approvata" and not sessione.is_approvata:
        return None
    motivo = motivo_blocco_edizione(sessione)
    if not motivo:
        return None
    messages.error(request, motivo)
    if dest == "iscritti":
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)
    if dest == "presenze" and lezione_id:
        return redirect("anagrafica:formazione_lezione_presenze", sessione_id=sessione_id, lezione_id=lezione_id)
    return redirect("anagrafica:formazione_sessione_detail", sessione_id=sessione_id)


def _ricalcola_presenza_enrollment(enrollment: TrainingEnrollment) -> None:
    """Ricalcola e salva ore_frequentate e percentuale_presenza dell'iscrizione dalle
    presenze registrate sulle giornate attese (quelle del suo turno, se ne ha uno)."""
    _ricalcola_presenze_iscrizioni(enrollment.sessione, [enrollment])


def _ricalcola_presenze_iscrizioni(sessione, iscrizioni) -> None:
    """Come ``_ricalcola_presenza_enrollment`` per più iscritti della stessa sessione:
    poche query in tutto (non una per giornata per iscritto) e un solo aggiornamento."""
    iscrizioni = list(iscrizioni)
    calcolate = _helpers._presenze_calcolate(sessione, iscrizioni)
    for e in iscrizioni:
        e.ore_frequentate, e.percentuale_presenza = calcolate.get(e.pk, (0.0, None))
    if len(iscrizioni) == 1:
        iscrizioni[0].save(update_fields=["ore_frequentate", "percentuale_presenza"])
    elif iscrizioni:
        TrainingEnrollment.objects.bulk_update(iscrizioni, ["ore_frequentate", "percentuale_presenza"])


def _regola_effettiva(corso):
    from ..services.formazione_regola import regola_effettiva
    return regola_effettiva(corso)


def _motivi_blocco_completamento(iscrizione: TrainingEnrollment) -> list[str]:
    """Motivi che impediscono un completamento *conforme* (Accordo Stato-Regioni 2025),
    secondo la regola di superamento effettiva (corso → tipo di corso → generale,
    ``services.formazione_regola``): verifica finale non superata e/o frequenza sotto
    la soglia minima. Lista vuota = nessun blocco.

    La frequenza si controlla solo se c'è un dato di presenza: un corso esterno chiuso con
    l'attestato, senza giornate a registro, non viene bloccato per una presenza che non esiste."""
    from ..services.formazione_regola import regola_effettiva

    regola = regola_effettiva(iscrizione.sessione.corso)
    motivi: list[str] = []
    if regola.esame_finale and iscrizione.verifica_superata is not True:
        motivi.append("verifica finale di apprendimento non superata o non registrata"
                      f" (richiesta da {regola.fonte_display})")
    soglia = regola.presenza_minima
    if soglia:
        perc = iscrizione.percentuale_presenza
        if perc is None:
            perc = _helpers._calcola_percentuale_presenza(iscrizione)
        if perc is not None and float(perc) < float(soglia):
            motivi.append(f"frequenza {float(perc):.0f}% inferiore al minimo richiesto ({soglia}%,"
                          f" {regola.fonte_display})")
    return motivi


def _crea_employee_record(enrollment: TrainingEnrollment, created_by) -> TrainingEmployeeRecord | None:
    """Crea TrainingEmployeeRecord con tutti i campi snapshot al completamento.

    Ritorna None se il record esiste già (idempotente).
    Segna TrainingDeadline.needs_refresh=True per invalidare la cache scadenze.
    """
    esistente = TrainingEmployeeRecord.objects.filter(enrollment_id=enrollment.pk).first()
    if esistente is not None:
        # Già a libretto: vale quel completamento, l'iscrizione ne riprende la data.
        if enrollment.data_completamento != esistente.data_completamento:
            enrollment.data_completamento = esistente.data_completamento
            enrollment.save(update_fields=["data_completamento"])
        return None

    corso    = enrollment.sessione.corso
    sessione = enrollment.sessione
    from django.utils import timezone as _tz
    oggi = _tz.localdate()

    data_completamento = enrollment.data_completamento or oggi
    if data_completamento > oggi:
        # Sessione con date future (pianificata, anno sbagliato): il corso si chiude
        # all'ultima presenza della persona, altrimenti oggi. In prod c'erano completamenti
        # al 31/12 e al 2029 che, presi per «ultimi», nascondevano quelli veri nel motore dei
        # requisiti.
        from ..services.formazione_completamento import ultima_presenza
        reale = ultima_presenza(sessione.pk, enrollment.legacy_anagrafica_id, oggi=oggi) or oggi
        logger.warning("Completamento iscrizione %s datato %s nel futuro: registrato al %s",
                       enrollment.pk, data_completamento, reale)
        data_completamento = reale
    data_scadenza = None
    if corso.validita_mesi:
        data_scadenza = _helpers._add_months(data_completamento, corso.validita_mesi)

    from ..services.formazione_regola import regola_effettiva
    rule_json = regola_effettiva(corso).as_snapshot()
    try:
        rule_json["ore_minime"] = corso.regola_superamento.ore_minime_percentuale
    except TrainingCompletionRule.DoesNotExist:
        pass

    esistente = _collega_record_diretto(enrollment, data_completamento, rule_json)
    if esistente is not None:
        _post_completamento(esistente, created_by)
        return esistente

    record = TrainingEmployeeRecord.objects.create(
        corso=corso,
        sessione=sessione,
        enrollment=enrollment,
        legacy_anagrafica_id=enrollment.legacy_anagrafica_id,
        data_completamento=data_completamento,
        ore_frequentate=enrollment.ore_frequentate or 0,
        percentuale_presenza=enrollment.percentuale_presenza,
        idoneo=enrollment.idoneo if enrollment.idoneo is not None else True,
        data_scadenza=data_scadenza,
        # Snapshot storici
        course_code_snapshot=corso.codice,
        course_title_snapshot=corso.titolo,
        course_version_snapshot=corso.versione,
        plan_code_snapshot=corso.piano.codice if corso.piano_id else "",
        plan_name_snapshot=corso.piano.nome if corso.piano_id else "",
        duration_hours_snapshot=corso.durata_ore_teorica,
        validity_months_snapshot=corso.validita_mesi,
        completion_rule_snapshot_json=rule_json,
        session_code_snapshot=sessione.codice_sessione,
        teacher_name_snapshot=(sessione.erogatore_display or "")[:200],
        completion_calculation_snapshot_json={
            "ore_frequentate": str(enrollment.ore_frequentate or 0),
            "percentuale": str(enrollment.percentuale_presenza or ""),
        },
    )

    _post_completamento(record, created_by)
    return record


def _collega_record_diretto(enrollment, data_completamento, rule_json) -> TrainingEmployeeRecord | None:
    """Completamento già registrato «senza edizione» per la stessa persona, corso e data: si collega
    all'iscrizione invece di crearne un secondo (caso reale 16/12/2026: registrazione diretta e, pochi
    minuti dopo, edizione chiusa). Gli e-learning restano a parte: hanno la loro prova sigillata.

    Si riempiono i dati dell'edizione rimasti vuoti; ore e docente già scritti a mano restano se
    l'edizione non li ha. None se non c'è niente da collegare."""
    idoneo = enrollment.idoneo if enrollment.idoneo is not None else True
    sessione = enrollment.sessione
    record = (TrainingEmployeeRecord.objects
              .filter(corso_id=sessione.corso_id, legacy_anagrafica_id=enrollment.legacy_anagrafica_id,
                      data_completamento=data_completamento, idoneo=idoneo,
                      sessione__isnull=True, enrollment__isnull=True, completamento_elearning__isnull=True)
              .order_by("pk").first())
    if record is None or (record.completion_calculation_snapshot_json or {}).get("modalita") == "ELEARNING":
        return None
    record.sessione = sessione
    record.enrollment = enrollment
    if enrollment.ore_frequentate:
        record.ore_frequentate = enrollment.ore_frequentate
    record.percentuale_presenza = enrollment.percentuale_presenza
    record.session_code_snapshot = sessione.codice_sessione
    record.teacher_name_snapshot = (sessione.erogatore_display or record.teacher_name_snapshot or "")[:200]
    record.completion_rule_snapshot_json = record.completion_rule_snapshot_json or rule_json
    record.completion_calculation_snapshot_json = {
        **(record.completion_calculation_snapshot_json or {}),
        "ore_frequentate": str(record.ore_frequentate or 0),
        "percentuale": str(enrollment.percentuale_presenza or ""),
        "collegato_a_edizione": sessione.codice_sessione,
    }
    record.save()
    return record


def _post_completamento(record: TrainingEmployeeRecord, created_by) -> None:
    """Effetti comuni a ogni completamento: un solo punto (services/formazione_completamento.py)."""
    from ..services.formazione_completamento import dopo_completamento
    dopo_completamento(record, created_by)


def _crea_record_diretto(
    corso, legacy_id: int, data_completamento, ore_frequentate,
    idoneo: bool, erogato_da: str, note: str, created_by,
) -> TrainingEmployeeRecord | None:
    """Completamento **senza sessione**: corso frequentato altrove o storico.

    ``TrainingEmployeeRecord.sessione`` è nullable proprio per questo caso: si va
    a libretto senza inventare una sessione e un registro presenze mai esistiti.
    Idempotente su (corso, dipendente, data): ritorna None se il record c'è già."""
    if TrainingEmployeeRecord.objects.filter(
        corso=corso, legacy_anagrafica_id=legacy_id, data_completamento=data_completamento,
    ).exists():
        return None

    data_scadenza = None
    if corso.validita_mesi:
        data_scadenza = _helpers._add_months(data_completamento, corso.validita_mesi)

    ore = ore_frequentate if ore_frequentate is not None else (corso.durata_ore_teorica or 0)
    record = TrainingEmployeeRecord.objects.create(
        corso=corso,
        sessione=None,
        enrollment=None,
        legacy_anagrafica_id=legacy_id,
        data_completamento=data_completamento,
        ore_frequentate=ore,
        percentuale_presenza=None,
        idoneo=idoneo,
        data_scadenza=data_scadenza,
        note=note or "",
        # Nessuna auto-validazione: la validazione formale (MT CN 06 §9.3) è un
        # atto di MSM/MSO, non di chi registra.
        # Snapshot storici (nessuna sessione: il codice edizione resta vuoto)
        course_code_snapshot=corso.codice,
        course_title_snapshot=corso.titolo,
        course_version_snapshot=corso.versione,
        plan_code_snapshot=corso.piano.codice if corso.piano_id else "",
        plan_name_snapshot=corso.piano.nome if corso.piano_id else "",
        duration_hours_snapshot=corso.durata_ore_teorica,
        validity_months_snapshot=corso.validita_mesi,
        session_code_snapshot="",
        teacher_name_snapshot=(erogato_da or "")[:200],
        completion_calculation_snapshot_json={
            "origine": "REGISTRAZIONE_DIRETTA",
            "ore_frequentate": str(ore),
        },
    )
    _post_completamento(record, created_by)
    return record


@login_required
@require_POST
def formazione_corso_completamento_diretto(request, corso_id: int):
    """Registra il completamento del corso per i dipendenti selezionati **senza
    creare una sessione**: corso già frequentato presso un ente esterno, o storico
    recuperato. Il record finisce a libretto e nello scadenzario come gli altri."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per registrare completamenti.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse.objects.select_related("piano"), pk=corso_id)

    form = TrainingCompletamentoDirettoForm(request.POST)
    ids: list[int] = []
    seen: set[int] = set()
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit():
            lid = int(s)
            if lid > 0 and lid not in seen:
                seen.add(lid)
                ids.append(lid)

    if not form.is_valid():
        for field_errors in form.errors.values():
            for err in field_errors:
                messages.error(request, err)
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    if not ids:
        messages.warning(request, "Nessun dipendente selezionato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)

    cd = form.cleaned_data
    n_new = 0
    for lid in ids:
        try:
            # Il vincolo univoco (corso, persona, data) è l'ultima difesa contro
            # il doppio invio: il doppione si salta, non rompe gli altri.
            with transaction.atomic():
                rec = _crea_record_diretto(
                    corso, lid,
                    data_completamento=cd["data_completamento"],
                    ore_frequentate=cd.get("ore_frequentate"),
                    idoneo=bool(cd.get("idoneo")),
                    erogato_da=cd.get("erogato_da") or "",
                    note=cd.get("note") or "",
                    created_by=request.user,
                )
        except IntegrityError:
            rec = None
        if rec is not None:
            n_new += 1
    if n_new:
        messages.success(
            request,
            f"{n_new} completament{'o' if n_new == 1 else 'i'} registrat"
            f"{'o' if n_new == 1 else 'i'} senza edizione.",
        )
    else:
        messages.info(request, "Nessun nuovo completamento: erano già tutti a libretto per quella data.")
    return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)


def _righe_iscritti(sessione, nomi_map, solo=None):
    """Righe della tabella «Iscrizioni»: tutte, o solo le persone ``solo`` (id anagrafica) appena toccate."""
    from ..services.formazione_iscrizioni import cosa_si_perde

    qs = TrainingEnrollment.objects.filter(sessione=sessione).select_related("avanzamento_online")
    if solo is not None:
        qs = qs.filter(legacy_anagrafica_id__in=list(solo))
    ordine = _helpers._build_ordine_map()
    iscrizioni = sorted(qs, key=lambda i: (ordine.get(i.legacy_anagrafica_id) or f"#{i.legacy_anagrafica_id}").casefold())
    lezioni = list(sessione.lezioni.order_by("data", "ora_inizio"))

    # Mappa presenze: {(legacy_id, lezione_id): stato_presenza}
    ids = [i.legacy_anagrafica_id for i in iscrizioni]
    presenze_qs = TrainingLessonAttendance.objects.filter(
        lezione__in=lezioni,
        legacy_anagrafica_id__in=ids,
    ).values("lezione_id", "legacy_anagrafica_id", "stato_presenza")
    presenze_map: dict[tuple, str] = {
        (p["legacy_anagrafica_id"], p["lezione_id"]): p["stato_presenza"]
        for p in presenze_qs
    }

    # Turni: a quali lezioni è assegnato ciascun iscritto (vuoto = tutte le lezioni).
    from ..services.training_turni import mappa_turni_sessione
    turni_map = mappa_turni_sessione(sessione) if lezioni else {}

    si_perde = cosa_si_perde(sessione, iscrizioni)
    # Completamenti a libretto per iscrizione: chi li ha non si elimina, si annulla.
    record_per_iscrizione = {
        r.enrollment_id: r for r in TrainingEmployeeRecord.objects.filter(enrollment__in=iscrizioni)
    }
    # Regola unica persona × corso: chi ha superato la verifica (o il test della lezione online)
    # ma non ha il completamento a libretto è «Da registrare», non «Completato».
    from ..services.formazione_completamento import COMPLETATO as _ST_COMPLETATO, stati_persona_corso
    _stati_corso = stati_persona_corso(sessione.corso, ids)
    for i in iscrizioni:
        i.ordine = (ordine.get(i.legacy_anagrafica_id) or f"#{i.legacy_anagrafica_id}").casefold()
        i.si_perde = si_perde.get(i.pk, "")
        i.dati_modulo = json.dumps({
            "stato": i.stato, "ore_frequentate": i.ore_frequentate, "percentuale_presenza": i.percentuale_presenza,
            "idoneo": i.idoneo, "modalita_verifica": i.modalita_verifica, "punteggio": i.punteggio,
            "punteggio_minimo": i.punteggio_minimo, "verifica_superata": i.verifica_superata,
            "data_verifica": i.data_verifica, "esito_esame": i.esito_esame,
            "data_completamento": i.data_completamento, "note": i.note,
        }, default=str)
        i.nome_dip = nomi_map.get(i.legacy_anagrafica_id, f"#{i.legacy_anagrafica_id}")
        i.record_attivo = record_per_iscrizione.get(i.pk)
        _st = _stati_corso.get(i.legacy_anagrafica_id)
        _prog = getattr(i, "avanzamento_online", None)
        i.da_registrare = (
            i.record_attivo is None
            and (i.stato == "COMPLETATO" or bool(i.verifica_superata) or bool(getattr(_prog, "superata_il", None)))
            and not (_st is not None and _st.codice == _ST_COMPLETATO)
        )
        # Griglia presenze per riga (lista parallela alle lezioni)
        presenze_griglia = [
            presenze_map.get((i.legacy_anagrafica_id, lz.pk), "")
            for lz in lezioni
        ]
        i.lezioni_presenze = list(zip(lezioni, presenze_griglia))
        # Turni assegnati: set di lezione_id (vuoto = tutte). Lista parallela per la UI.
        i.turni_ids = turni_map.get(i.pk, set())
        i.turni_espliciti = bool(i.turni_ids)
        i.turni_griglia = [(lz, lz.pk in i.turni_ids) for lz in lezioni]
        i.turni_label = (
            ", ".join(f"L{lz.numero}" for lz in lezioni if lz.pk in i.turni_ids)
            if i.turni_espliciti else "Tutte"
        )
    return iscrizioni, lezioni


def _vuole_json(request) -> bool:
    return "application/json" in (request.headers.get("Accept") or "").lower()


def _errore_json(testo: str, status: int, **extra) -> JsonResponse:
    return JsonResponse({"errore": testo, **extra}, status=status)


def _blocco_json(request, sessione, livello: str) -> JsonResponse | None:
    """Permesso e stato dell'edizione per le risposte JSON: stesse regole di ``_redirect_se_edizione_chiusa``."""
    from ..services.formazione_integrita import motivo_blocco_edizione
    if not _helpers._can_edit_formazione(request):
        return _errore_json("Non hai i permessi per gestire le iscrizioni.", 403)
    if livello == "chiusa" or sessione.is_approvata:
        if motivo := motivo_blocco_edizione(sessione):
            return _errore_json(motivo, 409)
    return None


def _righe_json(request, sessione, persone) -> dict:
    """HTML delle righe toccate: la pagina le sostituisce senza ricaricarsi."""
    from django.template.loader import render_to_string
    if not persone:
        return {}
    righe, lezioni = _righe_iscritti(sessione, _helpers._build_nomi_map(), solo=persone)
    ctx = {"sessione": sessione, "lezioni": lezioni, "is_editor": True,
           "puo_iscrivere": not sessione.is_chiusa, "puo_esiti": not sessione.is_approvata,
           "ritorno": reverse("anagrafica:formazione_sessione_iscritti", args=[sessione.pk])}
    return {i.legacy_anagrafica_id: render_to_string("anagrafica/partials/_iscritti_riga.html",
                                                     {**ctx, "isc": i}, request=request) for i in righe}


@login_required
def formazione_sessione_iscritti(request, sessione_id: int):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    sessione = get_object_or_404(
        TrainingSession.objects.select_related("corso", "corso__piano"),
        pk=sessione_id,
    )
    nomi_map = _helpers._build_nomi_map()
    iscrizioni, lezioni = _righe_iscritti(sessione, nomi_map)

    # Lista dipendenti attivi per il form di iscrizione manuale: chi non è più
    # in forza (data_cessazione valorizzata) non si iscrive a un'edizione.
    from core.persone_tendine import cessati_anagrafica_ids

    from ..services.esterni import esterni_ids

    _cessati_isc = cessati_anagrafica_ids() | esterni_ids()  # gli esterni non si iscrivono ai corsi
    dipendenti_attivi = {
        lid: nome for lid, nome in _helpers._build_nomi_map().items() if lid not in _cessati_isc
    }

    # Candidati all'iscrizione: motore di idoneità (pertinenza + scadenze + prerequisiti).
    # Restituisce idonei (proponibili, pre-spuntati i rinnovi) e non idonei (prerequisiti
    # mancanti, in coda e disabilitati). Solo per editor.
    candidati = {"idonei": [], "non_idonei": [], "pool_filtrato": False, "n_preselect": 0}
    if is_editor:
        from ..services.training_eligibility import candidati_corso
        candidati = candidati_corso(sessione.corso, sessione=sessione, con_iscritti=True)
    candidati_rinnovo = candidati["idonei"] + candidati["non_idonei"]
    # Chi è già iscritto resta nella pagina ma nascosto: se lo togli ricompare senza ricaricare.
    _gia = {i.legacy_anagrafica_id for i in iscrizioni}
    for c in candidati_rinnovo:
        c["iscritto"] = c["legacy_id"] in _gia

    from ..services.formazione_integrita import motivo_blocco_edizione
    annullati = list(TrainingEmployeeRecord.tutti.filter(sessione=sessione, annullato_il__isnull=False)
                     .order_by("-annullato_il"))
    for r in annullati:
        r.nome_dip = nomi_map.get(r.legacy_anagrafica_id, f"#{r.legacy_anagrafica_id}")

    return render(request, "anagrafica/pages/formazione_iscritti.html", {
        "sessione":          sessione,
        "iscrizioni":        iscrizioni,
        "lezioni":           lezioni,
        "is_editor":         is_editor,
        # Edizione chiusa: niente nuovi iscritti, turni o cancellazioni; con
        # l'approvazione anche gli esiti restano fermi.
        "puo_iscrivere":     is_editor and not sessione.is_chiusa,
        "puo_esiti":         is_editor and not sessione.is_approvata,
        "motivo_blocco":     motivo_blocco_edizione(sessione),
        "annullati":         annullati,
        "dipendenti_attivi": sorted(dipendenti_attivi.items(), key=lambda x: naming.chiave_testo(x[1])),
        "STATO_CHOICES":     TrainingEnrollment.STATO_CHOICES,
        "candidati":         candidati,
        "candidati_rinnovo": candidati_rinnovo,
        "n_rinnovo_pre":     sum(1 for c in candidati["idonei"] if c["preselect"] and not c["iscritto"]),
        "n_idonei":          sum(1 for c in candidati["idonei"] if not c["iscritto"]),
        "MODALITA_VERIFICA_CHOICES": TrainingEnrollment.MODALITA_VERIFICA_CHOICES,
        "ritorno":           request.get_full_path(),
        **_contesto_iscrivi_massa(sessione, is_editor and not sessione.is_chiusa),
    })


def _contesto_iscrivi_massa(sessione, attivo: bool) -> dict:
    """Dati del pannello «Aggiungi iscritti» (iscrizione in blocco)."""
    if not attivo:
        return {"persone_iscrivibili": []}
    from ..services import elearning_corso_gestione as g
    persone = g.persone_iscrivibili(sessione, con_iscritti=True)
    fuori = [p for p in persone if not p["iscritto"]]
    return {
        "persone_iscrivibili": persone,
        "opz_reparti": g.opzioni(persone, "reparto"),
        "opz_aree": g.opzioni(persone, "area"),
        "opz_mansioni": g.opzioni(persone, "mansione"),
        "conta_iscrivibili": {
            "tutti": len(fuori),
            "da_formare": sum(1 for p in fuori if p["stato"] == "da_formare"),
            "in_scadenza": sum(1 for p in fuori if p["stato"] == "in_scadenza"),
            "assegnati": sum(1 for p in fuori if p["assegnato"]),
        },
    }


def _id_persone(request) -> list[int]:
    return [int(v) for v in request.POST.getlist("persone") if v.isascii() and v.isdigit() and 0 < int(v) < 2**31]


def _iscrivi_json(request, sessione, ids: list[int]) -> JsonResponse:
    """Iscrive una o più persone. Senza prerequisiti restano fuori, a meno di ``forza=1`` (secondo gesto
    esplicito nella pagina, con nomi e prerequisiti): allora ognuna è tracciata in audit."""
    from django.utils.http import url_has_allowed_host_and_scheme

    from ..services.formazione_preparazione import iscrivi_persone
    if not ids:
        return _errore_json("Nessuna persona selezionata.", 400)
    esito = iscrivi_persone(sessione, ids, request.user, note=(request.POST.get("note") or "").strip(),
                            forza=request.POST.get("forza") == "1")
    for lid, mancanti in esito["forzati"].items():
        _helpers._audit_safe(request, "formazione_iscrizione_forzata", "formazione", {
            "sessione_id": sessione.pk, "legacy_id": lid, "prerequisiti_mancanti": mancanti})
    nxt = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = ""
    return JsonResponse({
        "fatti": esito["iscritti"], "nuovi": esito["nuovi"], "saltati": esito["saltati"],
        "forzabili": esito["mancanti"], "righe": _righe_json(request, sessione, esito["iscritti"]), "vai": nxt})


def _togli_json(request, sessione, ids: list[int]) -> JsonResponse:
    from ..services.formazione_iscrizioni import cosa_si_perde
    from ..services.formazione_preparazione import togli_persone
    if not ids:
        return _errore_json("Nessuna persona selezionata.", 400)
    righe = list(sessione.iscrizioni.filter(legacy_anagrafica_id__in=ids))
    si_perde = cosa_si_perde(sessione, righe)
    esito = togli_persone(sessione, ids, anche_ritirati=True)
    for dettaglio in esito["tolti"]:
        _audit_formazione(request, "iscrizione_eliminata", {"sessione_id": sessione.pk, **dettaglio})
    tolti = {d["iscrizione_id"] for d in esito["tolti"]}
    return JsonResponse({
        "fatti": [i for i in ids if i not in esito["saltati"]], "saltati": esito["saltati"],
        "annullabili": [i.legacy_anagrafica_id for i in righe if i.pk not in si_perde and i.pk in tolti]})


def _esito_json(request, sessione, ids: list[int]) -> JsonResponse:
    """Stato/esito a più persone. ``prova=1`` controlla e basta: serve a dire prima quante vanno a libretto."""
    from ..services.formazione_iscrizioni import CAMPI_BLOCCO, esiti_in_blocco
    modifiche = {c: request.POST[c].strip() for c in CAMPI_BLOCCO if c in request.POST}
    # «Vuoto» ha senso solo per l'idoneità (tornare a «non indicato» con Annulla).
    modifiche = {c: v for c, v in modifiche.items() if v or c == "idoneo"}
    if not ids or not modifiche:
        return _errore_json("Scegli le persone e che cosa impostare.", 400)
    if modifiche.get("stato") and modifiche["stato"] not in dict(TrainingEnrollment.STATO_CHOICES):
        return _errore_json("Stato non valido.", 400)
    prova = request.POST.get("prova") == "1"
    esito = esiti_in_blocco(sessione, ids, modifiche, request.user, forza=request.POST.get("forza") == "1", prova=prova)
    forzati = esito.pop("forzati")
    if not prova:
        for iscrizione_id, motivi in forzati:
            _helpers._audit_safe(request, "formazione_completamento_forzato", "formazione", {
                "sessione_id": sessione.pk, "iscrizione_id": iscrizione_id, "motivi": motivi, "via": "piu_persone"})
        esito["righe"] = _righe_json(request, sessione, esito["fatti"])
    return JsonResponse(esito)


@login_required
@require_POST
def formazione_iscrizione_add(request, sessione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le iscrizioni.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)

    try:
        legacy_id = int(request.POST.get("legacy_anagrafica_id") or 0)
    except (TypeError, ValueError):
        legacy_id = 0
    if not legacy_id:
        messages.error(request, "Selezionare un dipendente valido.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)
    from ..services.esterni import esterni_ids
    if legacy_id in esterni_ids():
        messages.error(request, "È un collaboratore esterno: non si iscrive ai corsi.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)

    # Enforcement *soft* dei prerequisiti: se mancano e non c'è forzatura esplicita,
    # blocca con avviso; con force=1 procede ma traccia la deroga in audit.
    from ..services.training_eligibility import prerequisiti_mancanti
    mancanti = prerequisiti_mancanti(sessione.corso, legacy_id)
    force = request.POST.get("force") == "1"
    if mancanti and not force:
        nome = _helpers._build_nomi_map().get(legacy_id, f"#{legacy_id}")
        messages.error(
            request,
            f'"{nome}" non soddisfa i prerequisiti del corso '
            f'(manca: {", ".join(mancanti)}). Per iscriverlo comunque, conferma la forzatura.',
        )
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)
    if mancanti and force:
        _helpers._audit_safe(request, "formazione_iscrizione_forzata", "formazione", {
            "sessione_id": sessione.pk, "legacy_id": legacy_id, "prerequisiti_mancanti": mancanti,
        })

    # Collega l'eventuale assegnazione a livello corso (TrainingAssignment).
    assignment = TrainingAssignment.objects.filter(
        corso=sessione.corso, legacy_anagrafica_id=legacy_id
    ).first()

    _, created = TrainingEnrollment.objects.get_or_create(
        sessione=sessione,
        legacy_anagrafica_id=legacy_id,
        defaults={
            "stato": "ISCRITTO",
            "iscritto_da": request.user,
            "assignment": assignment,
            "note": (request.POST.get("note") or "").strip(),
        },
    )
    if created:
        nomi = _helpers._build_nomi_map()
        nome = nomi.get(legacy_id, f"#{legacy_id}")
        messages.success(request, f'Dipendente "{nome}" iscritto all\'edizione.')
    else:
        messages.warning(request, "Dipendente già iscritto a questa edizione.")
    return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)


@login_required
@require_POST
def formazione_iscrizione_edit(request, sessione_id: int, iscrizione_id: int):
    from ..services import formazione_iscrizioni as fisc

    if _vuole_json(request):
        return _iscrizione_edit_json(request, sessione_id, iscrizione_id)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le iscrizioni.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="approvata")) is not None:
        return blocco
    iscrizione = get_object_or_404(TrainingEnrollment, pk=iscrizione_id, sessione_id=sessione_id)
    # Gating conformità (Accordo SR 2025): bloccato, conserva i dati inseriti ma non avanza lo stato.
    esito = fisc.salva_iscrizione(iscrizione, request.POST, request.user,
                                  forza=request.POST.get("force") == "1", conserva=True)
    if esito.forzato:
        _helpers._audit_safe(request, "formazione_completamento_forzato", "formazione", {
            "sessione_id": sessione_id, "iscrizione_id": iscrizione.pk, "motivi": esito.forzato,
        })
    if esito.ok:
        messages.success(request, "Iscrizione aggiornata.")
    elif esito.bloccanti:
        messages.error(request, "Completamento bloccato: " + "; ".join(esito.bloccanti)
                       + ". Conferma la forzatura per registrarlo comunque.")
    for err in esito.errori:
        messages.error(request, err)
    return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)


def _iscrizione_edit_json(request, sessione_id: int, iscrizione_id: int) -> JsonResponse:
    """«Modifica» senza ricaricare: i campi non inviati restano com'erano; se la regola di superamento
    blocca il completamento non si salva niente e la pagina chiede la forzatura con i motivi davanti."""
    from ..services import formazione_iscrizioni as fisc
    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    if (blocco := _blocco_json(request, sessione, "approvata")) is not None:
        return blocco
    iscrizione = TrainingEnrollment.objects.filter(pk=iscrizione_id, sessione_id=sessione_id).first()
    if iscrizione is None:
        return _errore_json("Non è più fra gli iscritti: ricarica la pagina.", 404)
    iscrizione.sessione = sessione
    dati = fisc.dati_attuali(iscrizione)
    dati.update({k: request.POST[k] for k in dati if k in request.POST})
    if dati["stato"] == "COMPLETATO" and iscrizione.stato != "COMPLETATO" and not dati["data_completamento"]:
        dati["data_completamento"] = fisc.data_completamento_proposta(sessione, iscrizione, django_timezone.localdate())
    esito = fisc.salva_iscrizione(iscrizione, dati, request.user, forza=request.POST.get("force") == "1")
    if esito.bloccanti:
        return _errore_json("Completamento bloccato.", 409, motivi=esito.bloccanti)
    if not esito.ok:
        return _errore_json(" ".join(esito.errori), 400)
    if esito.forzato:
        _helpers._audit_safe(request, "formazione_completamento_forzato", "formazione", {
            "sessione_id": sessione_id, "iscrizione_id": iscrizione.pk, "motivi": esito.forzato,
        })
    lid = iscrizione.legacy_anagrafica_id
    return JsonResponse({"fatti": [lid], "saltati": {}, "a_libretto": [lid] if esito.completato else [],
                         "righe": _righe_json(request, sessione, [lid])})


def _torna_iscritti(request, sessione_id: int):
    """Torna agli iscritti, o alla pagina dell'edizione da cui si è partiti (es. «Chiudi l'edizione»)."""
    nxt = request.POST.get("next") or ""
    if nxt.startswith(f"/anagrafica/formazione/sessioni/{sessione_id}/") and "//" not in nxt:
        return redirect(nxt)
    return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_iscrizione_attestato_upload(request, sessione_id: int, iscrizione_id: int):
    """Carica l'attestato dell'organizzatore esterno e **chiude il corso** per l'iscritto:
    porta l'iscrizione a COMPLETATO, crea il record storico, archivia il file nel box
    documenti (CERTIFICATO_FORMAZIONE) e registra il TrainingCertificate. Rispetta il
    gating conformità (verifica/frequenza), forzabile con force=1 (tracciato)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le iscrizioni.")
        return _torna_iscritti(request, sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="approvata")) is not None:
        return blocco
    iscrizione = get_object_or_404(
        TrainingEnrollment.objects.select_related("sessione", "sessione__corso"),
        pk=iscrizione_id, sessione_id=sessione_id,
    )

    uploaded = request.FILES.get("file")
    if not uploaded:
        messages.error(request, "Seleziona l'attestato da caricare.")
        return _torna_iscritti(request, sessione_id)
    # SEC: tipo verificato dal contenuto, senza ripiego sul Content-Type del browser.
    from ..services.upload_documenti import UploadMimeValidationError, valida_documento
    try:
        mime = valida_documento(uploaded, _helpers._ALLOWED_DOC_EXTENSIONS)
    except UploadMimeValidationError as exc:
        messages.error(request, f"File rifiutato: {exc} Ammessi: PDF, immagini (JPG, PNG, WEBP), DOC/DOCX, XLS/XLSX.")
        return _torna_iscritti(request, sessione_id)

    force = request.POST.get("force") == "1"
    # Gating conformità (se non già completata)
    if iscrizione.stato != "COMPLETATO":
        motivi = _motivi_blocco_completamento(iscrizione)
        if motivi and not force:
            messages.error(
                request,
                "Chiusura bloccata: " + "; ".join(motivi)
                + ". Conferma la forzatura per chiudere comunque.",
            )
            return _torna_iscritti(request, sessione_id)
        if motivi and force:
            _helpers._audit_safe(request, "formazione_completamento_forzato", "formazione", {
                "sessione_id": sessione_id, "iscrizione_id": iscrizione.pk,
                "motivi": motivi, "via": "attestato_caricato",
            })
        from django.utils import timezone as _tz
        if not iscrizione.data_completamento:
            # Data vera del corso, non il giorno del caricamento (che spostava in avanti la
            # scadenza dei mesi di ritardo): data di rilascio scritta nel modulo, poi ultima
            # presenza / fine edizione breve, solo in mancanza di tutto oggi.
            from ..services.formazione_completamento import data_reale_edizione
            oggi = _tz.localdate()
            try:
                dal_modulo = date.fromisoformat((request.POST.get("data_rilascio") or "").strip())
            except ValueError:
                dal_modulo = None
            if dal_modulo is not None and dal_modulo > oggi:
                dal_modulo = None
            iscrizione.data_completamento = (
                dal_modulo
                or data_reale_edizione(iscrizione.sessione, iscrizione.legacy_anagrafica_id, oggi=oggi)
                or oggi)
        if iscrizione.idoneo is None:
            iscrizione.idoneo = True
        iscrizione.stato = "COMPLETATO"
        iscrizione.save(update_fields=["stato", "idoneo", "data_completamento"])

    record = _crea_employee_record(iscrizione, request.user)
    if record is None:
        record = getattr(iscrizione, "record_completamento", None)
    if record is None:
        messages.error(request, "Impossibile registrare il completamento.")
        return _torna_iscritti(request, sessione_id)

    rilasciato_da = (request.POST.get("rilasciato_da") or "").strip()[:200]
    numero = (request.POST.get("numero_attestato") or "").strip()[:100]
    data_rilascio = None
    raw = (request.POST.get("data_rilascio") or "").strip()
    if raw:
        try:
            data_rilascio = date.fromisoformat(raw)
        except ValueError:
            data_rilascio = None
    if data_rilascio is None:
        data_rilascio = record.data_completamento

    try:
        from ..services.attestato_pdf import archivia_attestato, archivia_attestato_caricato
        # Copia interna NOVICROM: assicurane la presenza, così affianca l'esterno
        # (storico completo nel box). Fail-safe: non deve bloccare l'archiviazione esterna.
        try:
            archivia_attestato(record, user=request.user)
        except Exception:
            logger.exception("Copia interna attestato non generata (record %s)", record.pk)
        # Attestato esterno = principale (slot dedicato), collegato al certificato.
        descr = "Attestato organizzatore esterno (principale)" + (f" — {rilasciato_da}" if rilasciato_da else "")
        doc = archivia_attestato_caricato(
            record, uploaded, user=request.user, force=True, mime=mime, descrizione=descr,
        )
        TrainingCertificate.objects.update_or_create(
            record=record,
            defaults={
                "legacy_anagrafica_id": record.legacy_anagrafica_id,
                "numero_attestato": numero,
                "data_rilascio": data_rilascio,
                "rilasciato_da": rilasciato_da,
                "file_attestato": doc,
                "created_by": request.user,
            },
        )
        _helpers._audit_safe(request, "formazione_attestato_caricato", "formazione", {
            "sessione_id": sessione_id, "iscrizione_id": iscrizione.pk,
            "record_id": record.pk, "documento_id": doc.pk,
        })
        messages.success(request, "Attestato caricato e corso chiuso: completamento registrato e archiviato.")
    except Exception:
        logger.exception("Upload attestato organizzatore fallito (iscrizione %s)", iscrizione.pk)
        messages.error(request, "Errore durante l'archiviazione dell'attestato.")
    return _torna_iscritti(request, sessione_id)


@login_required
@require_POST
def formazione_iscrizione_delete(request, sessione_id: int, iscrizione_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le iscrizioni.")
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="chiusa")) is not None:
        return blocco
    iscrizione = get_object_or_404(TrainingEnrollment, pk=iscrizione_id, sessione_id=sessione_id)
    if TrainingEmployeeRecord.objects.filter(enrollment=iscrizione).exists():
        messages.error(
            request,
            "L'iscritto ha già il completamento a libretto: l'iscrizione non si elimina. "
            "Se il completamento è sbagliato annullalo indicando il motivo; se la persona non "
            "ha partecipato usa lo stato «Ritirato».",
        )
        return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)
    n_presenze = TrainingLessonAttendance.objects.filter(
        lezione__sessione_id=sessione_id, legacy_anagrafica_id=iscrizione.legacy_anagrafica_id,
    ).count()
    dettaglio = {
        "sessione_id": sessione_id, "iscrizione_id": iscrizione.pk,
        "legacy_anagrafica_id": iscrizione.legacy_anagrafica_id, "stato": iscrizione.stato,
        "presenze_registrate": n_presenze,
    }
    iscrizione.delete()
    _audit_formazione(request, "iscrizione_eliminata", dettaglio)
    messages.success(request, "Iscrizione rimossa.")
    return _dopo_azione(request, "anagrafica:formazione_sessione_iscritti", sessione_id)


@login_required
@require_POST
def formazione_iscrizione_bulk(request, sessione_id: int):
    """Iscrive in blocco i dipendenti selezionati (candidati al rinnovo del
    corso) a questa edizione. Idempotente: chi è già iscritto viene saltato.

    In JSON (pagina Iscritti) ``azione`` = iscrivi | togli | esito sulle ``persone`` indicate, con
    risposta ``fatti`` / ``saltati`` {id: motivo} / ``righe`` {id: HTML}."""
    if _vuole_json(request):
        sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
        azione = request.POST.get("azione") or ""
        fai = {"iscrivi": _iscrivi_json, "togli": _togli_json, "esito": _esito_json}.get(azione)
        if (blocco := _blocco_json(request, sessione, "approvata" if azione == "esito" else "chiusa")) is not None:
            return blocco
        return fai(request, sessione, _id_persone(request)) if fai else _errore_json("Azione non riconosciuta.", 400)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le iscrizioni.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="chiusa")) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)

    ids: list[int] = []
    seen: set[int] = set()
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit():
            lid = int(s)
            if lid > 0 and lid not in seen:
                seen.add(lid)
                ids.append(lid)
    from ..services.esterni import togli_esterni
    ids = togli_esterni(ids)  # mai i collaboratori esterni
    if not ids:
        messages.warning(request, "Nessun dipendente selezionato.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)

    # Collega alle assegnazioni a livello corso (TrainingAssignment), se presenti.
    assegnazioni = {
        a.legacy_anagrafica_id: a
        for a in TrainingAssignment.objects.filter(
            corso=sessione.corso, legacy_anagrafica_id__in=ids
        )
    }
    n_new = 0
    for lid in ids:
        _, created = TrainingEnrollment.objects.get_or_create(
            sessione=sessione, legacy_anagrafica_id=lid,
            defaults={
                "stato": "ISCRITTO",
                "iscritto_da": request.user,
                "assignment": assegnazioni.get(lid),
            },
        )
        if created:
            n_new += 1
    if n_new:
        messages.success(request, f"{n_new} dipendent{'e' if n_new == 1 else 'i'} iscritt{'o' if n_new == 1 else 'i'} "
                                  f"a {sessione.codice_sessione}.")
    else:
        messages.info(request, "I dipendenti selezionati erano già iscritti.")
    nxt = request.POST.get("next") or ""
    from django.utils.http import url_has_allowed_host_and_scheme
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(nxt)
    return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)


@login_required
@require_POST
def formazione_iscrizione_turni(request, sessione_id: int, iscrizione_id: int):
    """Imposta i turni (lezioni) di un'iscrizione = le lezioni selezionate.

    Nessuna selezione ⇒ l'iscritto torna "su tutte le lezioni" (default storico).
    Vedi :mod:`services.training_turni`."""
    in_json = _vuole_json(request)
    if in_json:
        sessione = get_object_or_404(TrainingSession, pk=sessione_id)
        if (blocco := _blocco_json(request, sessione, "chiusa")) is not None:
            return blocco
        if not TrainingEnrollment.objects.filter(pk=iscrizione_id, sessione=sessione).exists():
            return _errore_json("Non è più fra gli iscritti: ricarica la pagina.", 404)
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire i turni.")
        return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "iscritti", livello="chiusa")) is not None:
        return blocco
    iscrizione = get_object_or_404(
        TrainingEnrollment, pk=iscrizione_id, sessione_id=sessione_id
    )
    lezione_ids: list[int] = []
    for raw in request.POST.getlist("lezioni_turno"):
        s = str(raw).strip()
        if s.isdigit():
            lezione_ids.append(int(s))

    from ..services.training_turni import set_turni
    set_turni(iscrizione, lezione_ids, user=request.user)
    if in_json:
        lid = iscrizione.legacy_anagrafica_id
        return JsonResponse({"fatti": [lid], "saltati": {}, "righe": _righe_json(request, sessione, [lid])})
    if lezione_ids:
        messages.success(request, "Turni dell'iscritto aggiornati.")
    else:
        messages.success(request, "Turni rimossi: l'iscritto frequenta tutte le lezioni.")
    return redirect("anagrafica:formazione_sessione_iscritti", sessione_id=sessione_id)


@login_required
def formazione_lezione_presenze(request, sessione_id: int, lezione_id: int):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)

    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    lezione  = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)
    # Edizione chiusa: le presenze sono l'evidenza degli attestati, si leggono soltanto.
    from ..services.formazione_integrita import motivo_blocco_edizione
    motivo_blocco = motivo_blocco_edizione(sessione)
    is_editor = is_editor and not motivo_blocco
    from django.utils import timezone as _tz
    giornata_futura = bool(lezione.data and lezione.data > _tz.localdate())

    # Turni: mostra solo gli iscritti *attesi* a questa lezione (chi non ha turni
    # espliciti vale per tutte le lezioni — fallback storico).
    from ..services.training_turni import iscritti_attesi_lezione
    tutte_iscrizioni = list(
        TrainingEnrollment.objects.filter(sessione=sessione)
        .order_by("legacy_anagrafica_id")
    )
    iscrizioni = iscritti_attesi_lezione(sessione, lezione, tutte_iscrizioni)
    turno_filtrato = len(iscrizioni) != len(tutte_iscrizioni)
    from ..services.formazione_presenze import righe_presenze
    nomi_map = _helpers._build_nomi_map()
    righe = [{**r, "nome": nomi_map.get(r["id"], f"#{r['id']}")} for r in righe_presenze(lezione, iscrizioni)]
    righe.sort(key=lambda r: r["nome"].casefold())

    from ..views_allegati import contesto_documenti

    # Il passo dopo: la lezione successiva o, all'ultima, esiti e attestati.
    lezione_successiva = (TrainingLesson.objects.filter(sessione=sessione, numero__gt=lezione.numero)
                          .order_by("numero").first())
    return render(request, "anagrafica/pages/formazione_presenze.html", {
        "lezione_successiva": lezione_successiva,
        "motivo_blocco": motivo_blocco,
        "giornata_futura": giornata_futura,
        "sessione":   sessione,
        "lezione":    lezione,
        "righe":      righe,
        "presenze_dati": {
            "righe": righe, "modifica": is_editor and not giornata_futura, "durata": lezione.durata_ore,
            "inizio": f"{lezione.ora_inizio:%H:%M}", "fine": f"{lezione.ora_fine:%H:%M}",
        },
        "is_editor":  is_editor,
        "turno_filtrato": turno_filtrato,
        "n_totale_iscritti": len(tutte_iscrizioni),
        "STATO_PRESENZA_CHOICES": TrainingLessonAttendance.STATO_PRESENZA_CHOICES,
        "d": contesto_documenti(request, sessione, lezione),
    })


@login_required
def formazione_lezione_registro(request, sessione_id: int, lezione_id: int):
    """Foglio firme (registro presenze) di una lezione, in **PDF**.

    Veste UNIFICATA del portale (reportlab via `core/pdf`), identica ai fogli firme di
    corso e del fascicolo: intestazione corso/sessione/lezione, tabella nominativi +
    colonne firma ingresso/uscita, righe vuote di scorta e firma docente. Turno-aware
    (elenca gli iscritti attesi alla lezione). Tracciato in `TrainingExportLog`.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    sessione = get_object_or_404(TrainingSession.objects.select_related("corso", "corso__piano"), pk=sessione_id)
    lezione  = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)

    # Foglio firme PDF nella veste UNICA del portale (la stessa dei fogli firme di
    # corso e del fascicolo): riusa il builder reportlab condiviso, turno-aware
    # (elenca gli iscritti attesi a questa lezione, fallback tutti).
    from ..services.attestato_pdf import build_registro_lezione_pdf_bytes
    pdf = build_registro_lezione_pdf_bytes(lezione)
    try:
        TrainingExportLog.objects.create(
            tipo="REPORT_FIRMA",
            filtri_json={
                "sessione_id": sessione.pk,
                "lezione_id": lezione.pk,
                "formato": "foglio_firme_pdf",
            },
            righe_esportate=sessione.iscrizioni.count(),
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog per foglio firme lezione %s", lezione_id)

    fname = f"Foglio_firme_{sessione.codice_sessione}_L{lezione.numero}.pdf".replace("/", "-").replace(" ", "_")
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{fname}"'
    return resp


@login_required
def formazione_lezione_registro_qr(request, sessione_id: int, lezione_id: int):
    """Emette il **foglio firme tracciato**: elenco congelato, QR con il token e
    marcatori d'angolo.

    Differenza dal foglio classico: qui la stampa è un fatto registrato. L'elenco
    resta quello del momento — se domani si aggiunge un iscritto, la riga 7 della
    scansione continua a essere la persona di allora — e la geometria delle celle
    viene salvata, così rileggere la scansione sarà una misura su rettangoli noti
    e non un tentativo di interpretare la scrittura.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per emettere fogli firme.")
        return redirect("anagrafica:formazione_lezione_presenze",
                        sessione_id=sessione_id, lezione_id=lezione_id)

    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    lezione  = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)

    from ..services.foglio_firme import emetti_foglio_firme
    foglio, pdf = emetti_foglio_firme(lezione, user=request.user)

    try:
        TrainingExportLog.objects.create(
            tipo="REPORT_FIRMA",
            filtri_json={
                "sessione_id": sessione.pk, "lezione_id": lezione.pk,
                "formato": "foglio_firme_qr", "token": foglio.token,
            },
            righe_esportate=foglio.n_righe,
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog per foglio firme QR %s", lezione_id)

    fname = f"Foglio_firme_{foglio.token}.pdf"
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{fname}"'
    return resp


@login_required
@require_POST
def formazione_presenza_set(request, sessione_id: int, lezione_id: int):
    """Dettaglio della presenza di una persona (stato, ore, firme, nota)."""
    from ..services.formazione_aula import AulaError
    from ..services.formazione_presenze import _verifica_giornata, salva_modulo
    from ..views_aula import presenze_audit, presenze_json, presenze_rifiuto, vuole_json

    json = vuole_json(request)
    torna = redirect("anagrafica:formazione_lezione_presenze", sessione_id=sessione_id, lezione_id=lezione_id)

    def rifiuta(errori: list[str]):
        if json:
            return JsonResponse({"errore": " ".join(errori)}, status=400)
        for err in errori:
            messages.error(request, err)
        return torna

    if json:
        sessione = get_object_or_404(TrainingSession, pk=sessione_id)
        if (no := presenze_rifiuto(request, sessione)) is not None:
            return no
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le presenze.")
        return torna
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "presenze", livello="chiusa", lezione_id=lezione_id)) is not None:
        return blocco
    lezione = get_object_or_404(TrainingLesson.objects.select_related("sessione"), pk=lezione_id, sessione_id=sessione_id)

    try:
        legacy_id = int(request.POST.get("legacy_anagrafica_id") or 0)
    except (TypeError, ValueError):
        legacy_id = 0
    if not legacy_id:
        return rifiuta(["ID dipendente non valido."])
    enrollment = TrainingEnrollment.objects.filter(sessione_id=sessione_id, legacy_anagrafica_id=legacy_id).first()
    if enrollment is None:
        return rifiuta(["La persona non è iscritta a questa edizione: iscrivila prima di registrare la presenza."])
    try:
        _verifica_giornata(lezione)
    except AulaError as exc:
        return rifiuta([str(exc)])

    esito, errori = salva_modulo(lezione, enrollment, request.POST, request.user)
    if errori:
        return rifiuta(errori)
    presenze_audit(request, lezione, esito)
    if json:
        return presenze_json(lezione, esito)
    messages.success(request, "Presenza registrata.")
    return torna


@login_required
@require_POST
def formazione_registro_scansione(request, sessione_id: int, lezione_id: int):
    """Legge la scansione di un foglio con QR e **propone** le presenze.

    Non scrive nulla: mostra una pagina di conferma le cui spunte finiscono
    nell'autocompilazione già esistente. La presenza a un corso è un atto con
    valore legale: la decide una persona, non una misura di pixel.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le presenze.")
        return redirect("anagrafica:formazione_lezione_presenze",
                        sessione_id=sessione_id, lezione_id=lezione_id)

    sessione = get_object_or_404(TrainingSession.objects.select_related("corso"), pk=sessione_id)
    lezione = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)
    indietro = redirect("anagrafica:formazione_lezione_presenze",
                        sessione_id=sessione_id, lezione_id=lezione_id)

    caricato = request.FILES.get("scansione")
    if not caricato:
        messages.error(request, "Serve il file della scansione.")
        return indietro

    from ..services.archivio_scansioni import archivia_scansione, registra_lettura

    contenuto = caricato.read()

    # Si archivia PRIMA di provare a leggere. Se la lettura fallisce, il file
    # deve restare da qualche parte dove qualcuno possa andarlo a guardare:
    # senza, dell'errore resta solo la frase a schermo, che non è una diagnosi.
    percorso, dimensione = archivia_scansione(contenuto, caricato.name)
    comune = {
        "request": request, "lezione": lezione, "nome_file": caricato.name,
        "percorso": percorso, "dimensione": dimensione,
    }

    # Il token si decodifica dal QR stampato sul foglio; resta digitabile perché
    # un QR strappato, piegato o macchiato capita, e la strada a mano costa zero.
    token_digitato = (request.POST.get("token") or "").strip().upper()
    token_letto = ""
    if not token_digitato:
        from core.qr import leggi_codici

        for codice in leggi_codici(contenuto, caricato.name):
            candidato = codice.strip().upper()[:16]
            if TrainingSignatureSheet.objects.filter(token=candidato).exists():
                token_letto = candidato
                break

    token = token_digitato or token_letto
    if not token:
        motivo = (
            "Non ho trovato nessun QR leggibile nella scansione e non è stato indicato "
            "un codice. Digita il codice stampato sotto il QR e riprova."
        )
        registra_lettura(**comune, esito="RIFIUTATO", messaggio=motivo)
        messages.error(request, motivo + " Il file è comunque archiviato nel registro letture.")
        return indietro

    # Il foglio deve essere di QUESTA giornata: un token valido ma di un'altra
    # lezione porterebbe presenze sulla giornata sbagliata.
    foglio = TrainingSignatureSheet.objects.filter(token=token, lezione=lezione).first()
    if foglio is None:
        motivo = (
            f"Nessun foglio con codice «{token}» risulta emesso per questa giornata. "
            "Controlla il codice stampato sotto il QR."
        )
        registra_lettura(**comune, token_digitato=token_digitato, token_letto=token_letto,
                         esito="RIFIUTATO", messaggio=motivo)
        messages.error(request, motivo + " Il file è comunque archiviato nel registro letture.")
        return indietro

    comune["foglio"] = foglio
    from ..services.lettura_foglio_firme import ErroreLettura, analizza_scansione

    try:
        esito = analizza_scansione(foglio, contenuto, caricato.name)
    except ErroreLettura as exc:
        registra_lettura(**comune, token_digitato=token_digitato, token_letto=token_letto,
                         esito="ERRORE", messaggio=str(exc))
        messages.error(request, f"{exc} Il file è archiviato nel registro letture.")
        return indietro
    except Exception:
        logger.exception("Lettura scansione foglio firme fallita (foglio %s)", foglio.pk)
        motivo = "Non sono riuscito a leggere la scansione. Riprova con un file diverso."
        registra_lettura(**comune, token_digitato=token_digitato, token_letto=token_letto,
                         esito="ERRORE", messaggio=motivo)
        messages.error(request, motivo + " Il file è archiviato nel registro letture.")
        return indietro

    registra_lettura(**comune, token_digitato=token_digitato, token_letto=token_letto,
                     esito="OK", esito_lettura=esito)
    from ..services.formazione_allegati import registro_automatico
    registro = registro_automatico(lezione, contenuto, caricato.name, request.user, foglio)
    if registro is not None:
        _audit_formazione(request, "scansione_allegata", {
            "sessione_id": sessione_id, "lezione_id": lezione_id, "attachment_id": registro.pk, "automatica": True})

    _audit_formazione(request, "scansione_registro_letta", {
        "sessione_id": sessione_id, "lezione_id": lezione_id,
        "token": foglio.token, "righe": len(esito["righe"]),
        "firmati": esito["n_firmati"], "dubbie": esito["n_dubbie"],
        "token_da_qr": bool(token_letto),
    })

    return render(request, "anagrafica/pages/formazione_scansione_esito.html", {
        "sessione": sessione,
        "lezione": lezione,
        "foglio": foglio,
        "esito": esito,
        "nome_file": caricato.name,
        "token_da_qr": token_letto,
        "registro": registro,
    })


@login_required
def formazione_scansioni_log(request):
    """Registro delle scansioni caricate: cosa è arrivato e dov'è finito.

    Esiste per il caso in cui la lettura fallisce. Il messaggio d'errore a
    schermo dice *che* è andata male, non *perché*: qui c'è il file vero, con
    il percorso in cui è stato archiviato, da riaprire e guardare.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire la formazione.")
        return redirect("anagrafica:formazione_home")

    righe = (
        TrainingScanLog.objects
        .select_related("lezione", "lezione__sessione", "lezione__sessione__corso",
                        "foglio", "creato_da")
    )

    esito = (request.GET.get("esito") or "").strip().upper()
    if esito in {"OK", "ERRORE", "RIFIUTATO"}:
        righe = righe.filter(esito=esito)

    cerca = (request.GET.get("q") or "").strip()
    if cerca:
        righe = righe.filter(
            Q(nome_file__icontains=cerca)
            | Q(token_digitato__icontains=cerca)
            | Q(token_letto__icontains=cerca)
            | Q(lezione__sessione__corso__titolo__icontains=cerca)
        )

    conteggi = {
        "tutte": TrainingScanLog.objects.count(),
        "ok": TrainingScanLog.objects.filter(esito="OK").count(),
        "errore": TrainingScanLog.objects.filter(esito="ERRORE").count(),
        "rifiutato": TrainingScanLog.objects.filter(esito="RIFIUTATO").count(),
    }

    from core.qr import disponibile as qr_disponibile

    return render(request, "anagrafica/pages/formazione_scansioni_log.html", {
        "righe": righe[:300],
        "esito": esito,
        "cerca": cerca,
        "conteggi": conteggi,
        "lettore_qr_attivo": qr_disponibile(),
    })


@login_required
def formazione_scansioni_impostazioni(request):
    """Cartella di acquisizione e regole di conferma (singleton).

    Include il pulsante «Prova adesso», che vale più di ogni messaggio di
    aiuto: una share di rete o si raggiunge o non si raggiunge, e chi la
    configura deve poterlo sapere subito invece che dedurlo da una cartella
    che resta vuota.
    """
    if not impostazioni_o(request, "formazione", _helpers._can_edit_formazione):
        messages.error(request, "Non hai i permessi per modificare le impostazioni della formazione.")
        return redirect("anagrafica:formazione_dashboard")

    from ..forms import TrainingScanIntakeConfigForm

    config = TrainingScanIntakeConfig.load()
    form = TrainingScanIntakeConfigForm(instance=config)

    if request.method == "POST":
        azione = (request.POST.get("azione") or "salva").strip()

        if azione == "prova":
            # La lettura gira nel worker, non nella richiesta: una share lenta o
            # un arretrato di file terrebbero occupato un thread del server per
            # minuti. Il lock per cartella è lo stesso del lavoro periodico.
            if not config.attiva or not (config.cartella or "").strip():
                messages.error(request, "Attiva l'acquisizione e indica la cartella, poi salva: "
                                        "solo dopo «Prova adesso» può leggerla.")
                return redirect("anagrafica:formazione_scansioni_impostazioni")
            try:
                from django_q.tasks import async_task

                async_task("anagrafica.tasks.run_intake_scansioni_formazione",
                           q_options={"timeout": 110})
                avviata = True
            except Exception:
                logger.warning("Prova acquisizione scansioni: accodamento fallito", exc_info=True)
                avviata = False
            _audit_formazione(request, "intake_scansioni_prova", {
                "cartella": config.cartella, "accodata": avviata,
            })
            if avviata:
                messages.info(request, "Lettura avviata, l'esito compare tra poco in «Ultimo passaggio»: "
                                       "ricarica la pagina tra qualche secondo.")
            else:
                messages.error(request, "Non è stato possibile avviare la lettura: la cartella verrà "
                                        "letta comunque al prossimo giro automatico.")
            return redirect("anagrafica:formazione_scansioni_impostazioni")

        form = TrainingScanIntakeConfigForm(request.POST, instance=config)
        if form.is_valid():
            form.save()
            _audit_formazione(request, "intake_scansioni_config", {
                "attiva": config.attiva, "cartella": config.cartella,
                "conferma_automatica": config.conferma_automatica,
            })
            messages.success(request, "Impostazioni dell'acquisizione salvate.")
            return redirect("anagrafica:formazione_scansioni_impostazioni")
        messages.error(request, "Controlla i campi segnalati.")

    # Lo stato della cartella si guarda adesso, non si ricorda: una share può
    # essere sparita dall'ultimo salvataggio.
    import os

    stato_cartella = "non configurata"
    if (config.cartella or "").strip():
        try:
            stato_cartella = "raggiungibile" if os.path.isdir(config.cartella) else "non raggiungibile"
        except OSError:
            stato_cartella = "non raggiungibile"

    # Una lettera di unità *può* essere un disco locale del server, quindi non si
    # rifiuta; ma è più spesso una mappatura dell'utente collegato, che un
    # servizio non vede — e il sintomo sarebbe una cartella eternamente vuota.
    cartella = (config.cartella or "").strip()
    avviso_lettera_unita = len(cartella) > 2 and cartella[1] == ":"

    return render(request, "anagrafica/pages/formazione_scansioni_impostazioni.html", {
        "form": form,
        "config": config,
        "stato_cartella": stato_cartella,
        "avviso_lettera_unita": avviso_lettera_unita,
    })


@login_required
def formazione_scansione_scarica(request, log_id: int):
    """Riscarica il file archiviato di una lettura.

    L'archivio è privato e cifrato a riposo: non si apre da Esplora risorse, si
    passa di qui — dove ci sono permessi e traccia — perché il foglio contiene
    nomi e firme autografe.
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire la formazione.")
        return redirect("anagrafica:formazione_home")

    riga = get_object_or_404(TrainingScanLog, pk=log_id)
    from ..services.archivio_scansioni import apri_archiviata

    f = apri_archiviata(riga.percorso)
    if f is None:
        messages.error(request, "Il file archiviato non è più disponibile.")
        return redirect("anagrafica:formazione_scansioni_log")

    _audit_formazione(request, "scansione_archiviata_scaricata", {
        "log_id": riga.pk, "percorso": riga.percorso, "nome_file": riga.nome_file,
    })

    from django.http import FileResponse

    return FileResponse(f, as_attachment=True, filename=riga.nome_file or "scansione")


@login_required
@require_POST
def formazione_registro_autocompila(request, sessione_id: int, lezione_id: int):
    """Autocompila le presenze di una lezione dal **registro firme** firmato.

    Per ogni iscritto *atteso* alla lezione (rispetta i turni) imposta firma
    ingresso/uscita in base ai campi spuntati nel modulo e ricalcola ore e percentuale.
    Chi non ha firme spuntate non viene toccato; a chi ha già una presenza si aggiungono solo
    le firme mancanti, salvo ``sostituisci=1`` (regole in ``applica_firme_lezione``).
    """
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per gestire le presenze.")
        return redirect("anagrafica:formazione_lezione_presenze", sessione_id=sessione_id, lezione_id=lezione_id)
    if (blocco := _redirect_se_edizione_chiusa(request, sessione_id, "presenze", livello="chiusa", lezione_id=lezione_id)) is not None:
        return blocco
    sessione = get_object_or_404(TrainingSession, pk=sessione_id)
    lezione = get_object_or_404(TrainingLesson, pk=lezione_id, sessione=sessione)

    from ..services.formazione_presenze import applica_firme_lezione
    from ..services.training_turni import iscritti_attesi_lezione

    # La scrittura vera sta nel servizio, condiviso con l'acquisizione da
    # cartella: due strade di scrittura sullo stesso fatto prima o poi
    # divergono, e in audit una delle due sarebbe sbagliata.
    firme = {
        e.legacy_anagrafica_id: (
            request.POST.get(f"ingresso_{e.legacy_anagrafica_id}") == "1",
            request.POST.get(f"uscita_{e.legacy_anagrafica_id}") == "1",
        )
        for e in iscritti_attesi_lezione(sessione, lezione)
    }
    esito = applica_firme_lezione(lezione, firme, utente=request.user,
                                  sostituisci=request.POST.get("sostituisci") == "1")
    n = len(esito.fatti)
    from ..views_aula import presenze_audit
    presenze_audit(request, lezione, esito)
    if esito.saltati:
        nomi = _helpers._build_nomi_map()
        messages.warning(request, "Hanno firmato ma risultano assenti, presenza non cambiata: "
                         + ", ".join(sorted(nomi.get(i, f"#{i}") for i in esito.saltati)) + ".")

    if n:
        _helpers._audit_safe(request, "formazione_registro_autocompila", "formazione", {
            "sessione_id": sessione_id, "lezione_id": lezione_id, "iscritti": n,
        })
        messages.success(request, f"Presenze compilate dal registro per {n} iscritti.")
    elif not any(any(f) for f in firme.values()):
        messages.info(request, "Nessuna firma selezionata: nessuna presenza modificata.")
    elif not esito.saltati:
        messages.info(request, "Le firme indicate erano già registrate: niente da cambiare.")
    return redirect("anagrafica:formazione_lezione_presenze", sessione_id=sessione_id, lezione_id=lezione_id)


@login_required
def formazione_sessione_fascicolo(request, sessione_id: int):
    """Fascicolo formativo dell'edizione in PDF (progettazione + programma + partecipanti
    ed esiti + relazione): documento unico per la tracciabilità Accordo SR 2025."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    sessione = get_object_or_404(
        TrainingSession.objects.select_related(
            "corso", "corso__piano", "corso__ente_formativo", "docente", "docente_ente",
        ),
        pk=sessione_id,
    )
    from ..services.attestato_pdf import build_fascicolo_sessione_pdf_bytes
    pdf = build_fascicolo_sessione_pdf_bytes(sessione)
    try:
        TrainingExportLog.objects.create(
            tipo="REPORT_FIRMA",
            filtri_json={"sessione_id": sessione.pk, "formato": "fascicolo_edizione"},
            righe_esportate=sessione.iscrizioni.count(),
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR") or None,
        )
    except Exception:
        logger.exception("Errore TrainingExportLog fascicolo sessione %s", sessione_id)
    fname = f"Fascicolo_{sessione.codice_sessione}.pdf".replace("/", "-").replace(" ", "_")
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{fname}"'
    return resp


@login_required
@require_POST
def formazione_scadenze_ricalcola(request):
    """Ricalcola subito le scadenze di formazione e visite di tutto il personale (di notte gira da solo).

    Serve dopo un cambio di regole (spunta «Obbligatorio per tutti», validità, regole d'obbligo) per non
    aspettare il ricalcolo notturno. Solo chi modifica la formazione."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per ricalcolare le scadenze.")
        return redirect("anagrafica:formazione_scadenzario")
    from ..services import scadenze
    try:
        esito = scadenze.ricalcola_tutto()
    except Exception:
        logger.exception("Ricalcolo scadenze dal portale non riuscito")
        messages.error(request, "Ricalcolo non riuscito: riprova tra qualche minuto (di notte gira comunque da solo).")
        return redirect("anagrafica:formazione_scadenzario")
    f = (esito or {}).get("formazione") or {}
    _helpers._audit_safe(request, "formazione_scadenze_ricalcola", "formazione", {"formazione": f})
    messages.success(request, "Scadenze ricalcolate: {} persone, {} nuove, {} aggiornate, {} tolte.".format(
        f.get("persone", 0), f.get("create", 0), f.get("aggiornate", 0), f.get("cancellate", 0)))
    nxt = request.POST.get("next") or ""
    if nxt.startswith("/") and not nxt.startswith("//"):
        return redirect(nxt)
    return redirect("anagrafica:formazione_scadenzario")


@login_required
def formazione_scadenzario(request):
    """Scadenzario formazione: corsi scaduti, in scadenza e mai frequentati."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    from ..services import centro_filtro
    from ..services.training_deadline_service import (
        STATO_MANCANTE,
        STATO_MANCANTE_LABEL,
        filtra_stato_scadenze,
    )

    filtro_stato = request.GET.get("stato", "").strip()
    filtro_corso = request.GET.get("corso", "").strip()
    filtro_q     = request.GET.get("q", "").strip()
    # Di default solo i corsi obbligatori (lo scadenzario è per gli obblighi);
    # «?obbligatori=0» (interruttore spento) mostra anche i facoltativi.
    filtro_obbligatori = request.GET.get("obbligatori", "1") != "0"

    filtro_centro = centro_filtro.leggi(request)

    # Base comune a lista e tessere: centro, corso e ricerca. Le tessere cambiano
    # solo lo stato, così il loro numero è quello della lista che aprono.
    base_qs = filtro_centro.applica(
        TrainingDeadline.objects
        .select_related("corso", "corso__piano")
        .order_by("stato_scadenza", "data_scadenza", "legacy_anagrafica_id")
    )
    base_qs = _helpers._filtra_ambito(base_qs, _helpers._ambito_visibili(request))

    if filtro_corso:
        try:
            base_qs = base_qs.filter(corso_id=int(filtro_corso))
        except (ValueError, TypeError):
            filtro_corso = ""

    # ?dipendente=<legacy_id>: le scadenze di una persona (tessera della scheda dipendente).
    filtro_dipendente = (request.GET.get("dipendente") or "").strip()
    filtro_dipendente = filtro_dipendente if filtro_dipendente.isdigit() else ""
    if filtro_dipendente:
        base_qs = base_qs.filter(legacy_anagrafica_id=int(filtro_dipendente))

    nomi_map = _helpers._build_nomi_map()

    if filtro_q:
        q_lower = filtro_q.lower()
        matched_ids = [lid for lid, nome in nomi_map.items() if q_lower in nome.lower()]
        base_qs = base_qs.filter(legacy_anagrafica_id__in=matched_ids)

    qs = filtra_stato_scadenze(base_qs, filtro_stato, filtro_obbligatori)

    scadenze = list(qs)
    for s in scadenze:
        s.nome_dip = nomi_map.get(s.legacy_anagrafica_id, f"#{s.legacy_anagrafica_id}")

    # KPI con gli stessi filtri della lista (centro, corso, ricerca), stato a parte.
    # Le tessere seguono l'interruttore «Solo obbligatori», come la lista che aprono.
    n_scaduti  = filtra_stato_scadenze(base_qs, "SCADUTO", filtro_obbligatori).count()
    n_30gg     = filtra_stato_scadenze(base_qs, "IN_SCADENZA_30", filtro_obbligatori).count()
    n_90gg     = filtra_stato_scadenze(base_qs, "IN_SCADENZA_90", filtro_obbligatori).count()
    n_mai      = filtra_stato_scadenze(base_qs, "MAI_FREQUENTATO", solo_obbligatori=True).count()

    # Querystring dei filtri da conservare nei link delle tessere (stato escluso).
    kpi_qs_extra = urlencode([(k, v) for k, v in (
        ("corso", filtro_corso), ("q", filtro_q), ("dipendente", filtro_dipendente),
        ("obbligatori", "" if filtro_obbligatori else "0")) if v])
    if kpi_qs_extra:
        kpi_qs_extra = "&" + kpi_qs_extra

    is_cache_empty = not TrainingDeadline.objects.exists()

    paginator = Paginator(scadenze, 50)
    page_obj  = paginator.get_page(request.GET.get("page"))

    corsi_list = TrainingCourse.objects.filter(is_active=True).order_by("codice")

    return render(request, "anagrafica/pages/formazione_scadenzario.html", {
        "filtro_centro": filtro_centro,
        "page_obj":      page_obj,
        "filtro_stato":  filtro_stato,
        "filtro_corso":  filtro_corso,
        "filtro_q":      filtro_q,
        "filtro_obbligatori": filtro_obbligatori,
        "filtro_dipendente": filtro_dipendente,
        "filtro_dipendente_nome": (
            nomi_map.get(int(filtro_dipendente), f"#{filtro_dipendente}") if filtro_dipendente else ""
        ),
        "kpi_qs_extra":  kpi_qs_extra,
        "STATO_MANCANTE": STATO_MANCANTE,
        "STATO_MANCANTE_LABEL": STATO_MANCANTE_LABEL,
        "corsi_list":    corsi_list,
        "n_scaduti":     n_scaduti,
        "n_30gg":        n_30gg,
        "n_90gg":        n_90gg,
        "n_mai":         n_mai,
        "is_cache_empty": is_cache_empty,
        "totale":        len(scadenze),
        "STATO_SCADENZA_CHOICES": TrainingDeadline.STATO_SCADENZA_CHOICES,
        "is_editor":     _helpers._can_edit_formazione(request),
    })


@login_required
def formazione_copertura(request):
    """Report «copertura / gap formativo»: per i corsi *obbligatori* (definizione unica di
    obbligo del motore dei requisiti: mansione, rischi, regole, processi) elenca i dipendenti
    **non in regola** (corso scaduto, in scadenza o mai frequentato), con reparto, mansione e il perché.
    Filtri GET: reparto, corso, stato."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    from ..services import copertura_reparti
    from ..services.training_eligibility import righe_gap_formativo

    vista = copertura_reparti.vista_valida(request.GET.get("vista"))

    filtro_reparto = (request.GET.get("reparto") or "").strip()
    filtro_corso   = (request.GET.get("corso") or "").strip()
    filtro_stato   = (request.GET.get("stato") or "").strip()
    mostra = copertura_reparti.mostra_valido(request.GET.get("mostra"))
    visibili = _helpers._ambito_visibili(request)

    # Un solo calcolo senza stato: la lista applica lo stato scelto, le tessere
    # «Scaduti»/«Mai frequentati» contano sugli altri filtri (reparto, corso),
    # come l'elenco che aprono (?stato=… con reparto e corso conservati).
    info: dict = {}
    corsi_all, reparti, tutti = righe_gap_formativo(
        filtro_reparto=filtro_reparto, filtro_corso=filtro_corso, filtro_stato="", info=info, vista=vista,
        visibili=visibili, mostra="tutti",
    )
    # Le tessere contano sempre chi manca; l'elenco mostra chi manca, chi è in regola o tutti.
    tutte = [r for r in tutti if r["stato"] in copertura_reparti.STATI_MANCA]
    righe = {"manca": tutte, "tutti": tutti}.get(
        mostra, [r for r in tutti if r["stato"] in copertura_reparti.STATI_REGOLA])
    if filtro_stato:
        righe = [r for r in righe if r["stato"] == filtro_stato]
    mancanti = [r for r in tutte if not filtro_stato or r["stato"] == filtro_stato]

    griglia = copertura_reparti.griglia(info["voci"], info["persone"])
    if vista == "iscritti":
        griglia = copertura_reparti.solo_da_completare(griglia, filtro_corso)
    # Un reparto scelto: le sue persone in riga e i corsi in colonna, al posto della griglia.
    matrice = None
    if filtro_reparto and request.GET.get("modo") == "persone":
        matrice = copertura_reparti.matrice(info["voci"], info["persone"], filtro_reparto,
                                            solo_mancanti=vista == "iscritti")

    paginator = Paginator(righe, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    filtri_qs = urlencode([(k, v) for k, v in (
        ("vista", vista), ("reparto", filtro_reparto), ("corso", filtro_corso)) if v])

    return render(request, "anagrafica/pages/formazione_copertura.html", {
        "page_obj": page_obj,
        "corsi": corsi_all,
        "reparti": reparti,
        "n_dip": len({r["legacy_id"] for r in mancanti}),
        "n_gap": len(mancanti),
        "n_righe": len(righe),
        "n_scaduti": sum(1 for r in tutte if r["stato"] == "SCADUTO"),
        "n_mai": sum(1 for r in tutte if r["stato"] == "MAI_FREQUENTATO"),
        "n_in_scadenza": sum(1 for r in tutte if r["stato"] in ("IN_SCADENZA_30", "IN_SCADENZA_90")),
        # Il motore non trova nessun obbligo: non è «tutti in regola», manca la configurazione.
        "nessun_obbligo": not info.get("n_obblighi"),
        "filtri_qs": filtri_qs,
        "lista_qs": urlencode([(k, v) for k, v in (
            ("vista", vista), ("reparto", filtro_reparto), ("corso", filtro_corso), ("stato", filtro_stato)) if v]),
        "vista": vista,
        "viste": [(k, n, copertura_reparti.SPIEGA_VISTE[k]) for k, n in copertura_reparti.VISTE],
        "griglia": griglia,
        "matrice": matrice,
        "mostra": mostra,
        "mostre": copertura_reparti.MOSTRA,
        "corso_scelto": next((c for c in corsi_all if str(c.pk) == filtro_corso), None),
        # L'andamento è di tutta l'azienda: non si mostra a chi vede solo alcune schede.
        "andamento": copertura_reparti.andamento(vista, filtro_reparto) if visibili is None else None,
        "filtro_reparto": filtro_reparto,
        "filtro_corso": filtro_corso,
        "filtro_stato": filtro_stato,
        "is_editor": _helpers._can_edit_formazione(request),
    })


# ─────────────────────────────────────────────────────────────────────────────
# CCNL — monte ore facoltativo del diritto soggettivo alla formazione
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def formazione_ccnl_dashboard(request):
    """Monte ore CCNL per dipendente: ore facoltative (verso le 24h/3 anni,
    «a riempire») e ore obbligatorie/sicurezza nello stesso periodo, informative
    («a diminuire» quando ci sono corsi obbligatori scaduti — vedi scadenzario
    per il dettaglio). Finestra scorrevole degli ultimi 3 anni da oggi, o da
    `?al=` per un istantanea passata."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")

    from ..services.formazione_ccnl import MONTE_ORE_TARGET, righe_dipendenti

    filtro_reparto = (request.GET.get("reparto") or "").strip()
    filtro_stato   = (request.GET.get("stato") or "").strip()
    filtro_q       = (request.GET.get("q") or "").strip()
    al_raw = (request.GET.get("al") or "").strip()
    try:
        al_param = date.fromisoformat(al_raw) if al_raw else None
    except ValueError:
        al_param = None

    # Calcolo senza stato: la lista applica lo stato scelto; le tessere «completo»
    # e «da iniziare» contano sugli altri filtri, come l'elenco che aprono.
    dal, al, reparti_set, tutte = righe_dipendenti(
        al=al_param, filtro_reparto=filtro_reparto, filtro_stato="", filtro_q=filtro_q,
    )
    righe = [r for r in tutte if r["stato"] == filtro_stato] if filtro_stato else tutte

    paginator = Paginator(righe, 50)
    page_obj = paginator.get_page(request.GET.get("page"))

    filtri_base = [(k, v) for k, v in (("reparto", filtro_reparto), ("q", filtro_q), ("al", al_raw)) if v]

    return render(request, "anagrafica/pages/formazione_ccnl_dashboard.html", {
        "filtri_qs": urlencode(filtri_base),
        "lista_qs": urlencode(filtri_base + ([("stato", filtro_stato)] if filtro_stato else [])),
        "page_obj": page_obj,
        "dal": dal,
        "al": al,
        "al_param": al_raw,
        "monte_ore_target": MONTE_ORE_TARGET,
        "reparti": sorted(reparti_set),
        "filtro_reparto": filtro_reparto,
        "filtro_stato": filtro_stato,
        "filtro_q": filtro_q,
        "totale": len(righe),
        "n_completi": sum(1 for r in tutte if r["stato"] == "COMPLETO"),
        "n_da_iniziare": sum(1 for r in tutte if r["stato"] == "DA_INIZIARE"),
        "media_ore_facoltative": round(sum(r["ore_facoltative"] for r in righe) / len(righe), 1) if righe else 0,
    })


@login_required
def formazione_ccnl_dipendente_espansione(request, legacy_id: int):
    """Frammento HTMX: i corsi del dipendente nel periodo, dentro la riga espansa."""
    if not _helpers._can_view_formazione(request):
        return HttpResponse(status=403)
    from .dipendenti import _nega_scheda

    if (negata := _nega_scheda(request, legacy_id)) is not None:
        return negata

    from ..services.formazione_ccnl import corsi_dipendente_nel_periodo

    al_raw = (request.GET.get("al") or "").strip()
    try:
        al_param = date.fromisoformat(al_raw) if al_raw else None
    except ValueError:
        al_param = None

    dati = corsi_dipendente_nel_periodo(legacy_id, al=al_param)
    return render(request, "anagrafica/partials/_formazione_ccnl_espansione.html", {
        "legacy_id": legacy_id,
        **dati,
    })


# ─────────────────────────────────────────────────────────────────────────────
# PLAN — calendario mese per mese di corsi, scadenze, DPI, assenze
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def formazione_plan(request, legacy_id: int | None = None):
    """Vista PLAN: eventi formazione/safety in 3 modalità.

    Senza `legacy_id` mostra il plan aggregato (tutto il personale).
    Con `legacy_id` filtra sui soli eventi del dipendente.

    Modalità (querystring `?view=`):
      - `mese`      (default) — card per mese con elenco eventi
      - `calendario` — griglia mensile classica (settimane × giorni)
      - `matrice`   — X giorni × Y dipendenti (planning resource view).
                      Disponibile solo nella vista globale (non per-dipendente).

    Eventi aggregati:
      - Sessioni formative (`TrainingSession`) per `data_inizio`, con elenco
        dipendenti iscritti (top 5 nomi + count totale).
      - Scadenze formazione (`TrainingDeadline`) per `data_scadenza`.
      - DPI scadenze — TODO PATCH successiva.
      - Assenze programmate — TODO PATCH successiva.

    Range default: mese corrente ± 3 mesi (7 mesi totali). Override via
    querystring `?from=YYYY-MM-DD&to=YYYY-MM-DD`. Per la vista `calendario` si
    può anche specificare `?anno=YYYY&mese=MM` per centrare su un singolo mese.
    """
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare la sezione formazione.")
        return redirect("anagrafica:index")
    if legacy_id is not None:
        from .dipendenti import _nega_scheda

        if (negata := _nega_scheda(request, legacy_id)) is not None:
            return negata

    from datetime import timedelta
    import calendar as _calendar
    from collections import OrderedDict

    today = django_timezone.localdate()
    view_mode = (request.GET.get("view") or "mese").lower()
    if view_mode not in {"mese", "calendario", "matrice"}:
        view_mode = "mese"

    def _parse_iso(s: str) -> date | None:
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return None

    # ── Calcolo range a seconda della modalità ──────────────────────────────
    if view_mode == "calendario":
        try:
            cal_anno = int(request.GET.get("anno") or today.year)
            cal_mese = int(request.GET.get("mese") or today.month)
        except (TypeError, ValueError):
            cal_anno, cal_mese = today.year, today.month
        if cal_mese < 1 or cal_mese > 12:
            cal_mese = today.month
        cal_first = date(cal_anno, cal_mese, 1)
        cal_last = (_helpers._add_months(cal_first, 1) - timedelta(days=1))
        range_from, range_to = cal_first, cal_last
    else:
        range_from = _parse_iso(request.GET.get("from") or "") or _helpers._add_months(today.replace(day=1), -3)
        range_to_input = _parse_iso(request.GET.get("to") or "")
        if range_to_input is None:
            plus3 = _helpers._add_months(today.replace(day=1), 4)
            range_to = plus3 - timedelta(days=1)
        else:
            range_to = range_to_input
        if range_to < range_from:
            range_from, range_to = range_to, range_from
        cal_anno, cal_mese = today.year, today.month

    # ── Mappa nomi dipendenti ──────────────────────────────────────────────
    nomi_map = _helpers._build_nomi_map()

    # ── Raccolta eventi ────────────────────────────────────────────────────
    eventi: list[dict] = []

    # 1) Sessioni formative
    qs_sessioni = (
        TrainingSession.objects
        .select_related("corso", "corso__piano", "docente")
        .filter(data_inizio__gte=range_from, data_inizio__lte=range_to)
    )
    if legacy_id is not None:
        sess_ids_dip = list(
            TrainingEnrollment.objects
            .filter(legacy_anagrafica_id=legacy_id,
                    sessione__data_inizio__gte=range_from,
                    sessione__data_inizio__lte=range_to)
            .exclude(stato="RITIRATO")
            .values_list("sessione_id", flat=True)
        )
        qs_sessioni = qs_sessioni.filter(pk__in=sess_ids_dip)

    # Pre-fetch iscritti per sessione (per mostrare nomi)
    sess_ids = [s.pk for s in qs_sessioni]
    iscritti_per_sess: dict[int, list[int]] = defaultdict(list)
    if sess_ids:
        for sess_id, lid in (
            TrainingEnrollment.objects
            .filter(sessione_id__in=sess_ids)
            .exclude(stato="RITIRATO")
            .values_list("sessione_id", "legacy_anagrafica_id")
        ):
            iscritti_per_sess[sess_id].append(lid)

    for s in qs_sessioni:
        legacy_ids = iscritti_per_sess.get(s.pk, [])
        nomi_top = [nomi_map.get(lid, f"#{lid}") for lid in legacy_ids[:5]]
        eventi.append({
            "data":   s.data_inizio,
            "data_fine": s.data_fine,
            "tipo":   "CORSO",
            "tipo_label": "Corso",
            "titolo": f"{s.corso.codice} — {s.corso.titolo[:60]}",
            "sub":    f"Edizione {s.codice_sessione} · {s.stato_effettivo_display}",
            "url":    f"/anagrafica/formazione/sessioni/{s.pk}/",
            "stato":  s.stato_effettivo,
            "badge":  s.stato_effettivo.lower(),
            "iscritti_count": len(legacy_ids),
            "iscritti_nomi":  nomi_top,
            "iscritti_extra": max(0, len(legacy_ids) - 5),
            "iscritti_legacy_ids": legacy_ids,
        })

    # 2) Scadenze formazione
    qs_scad = (
        TrainingDeadline.objects
        .select_related("corso", "corso__piano")
        .filter(data_scadenza__gte=range_from, data_scadenza__lte=range_to)
        .exclude(stato_scadenza="UNA_TANTUM")
    )
    if legacy_id is not None:
        qs_scad = qs_scad.filter(legacy_anagrafica_id=legacy_id)

    for d in qs_scad:
        nome_dip = nomi_map.get(d.legacy_anagrafica_id, "") if legacy_id is None else ""
        sub_parts = [d.get_stato_scadenza_display()]
        if nome_dip:
            sub_parts.insert(0, nome_dip)
        eventi.append({
            "data":   d.data_scadenza,
            "data_fine": d.data_scadenza,
            "tipo":   "SCADENZA",
            "tipo_label": "Scadenza",
            "titolo": f"{d.corso.codice} — {d.corso.titolo[:60]}",
            "sub":    " · ".join(sub_parts),
            "url":    f"/anagrafica/formazione/corsi/{d.corso_id}/",
            "stato":  d.stato_scadenza,
            "badge":  d.stato_scadenza.lower(),
            "iscritti_count": 1,
            "iscritti_nomi":  [nome_dip] if nome_dip else [],
            "iscritti_extra": 0,
            "iscritti_legacy_ids": [d.legacy_anagrafica_id],
        })

    # ── 3) Raggruppamento per mese (modalità "mese", per i KPI riepilogo) ──
    mesi: "OrderedDict[tuple[int,int], dict]" = OrderedDict()
    cursor = range_from.replace(day=1)
    end_month = range_to.replace(day=1)
    while cursor <= end_month:
        mesi[(cursor.year, cursor.month)] = {
            "anno": cursor.year, "mese": cursor.month,
            "label_mese": cursor.strftime("%B %Y").capitalize(),
            "is_corrente": (cursor.year, cursor.month) == (today.year, today.month),
            "is_passato":  cursor < today.replace(day=1),
            "is_futuro":   cursor > today.replace(day=1),
            "eventi": [],
        }
        cursor = _helpers._add_months(cursor, 1)
    for ev in eventi:
        key = (ev["data"].year, ev["data"].month)
        if key in mesi:
            mesi[key]["eventi"].append(ev)
    for m in mesi.values():
        m["eventi"].sort(key=lambda e: (e["data"], e["tipo"]))
        m["n_eventi"] = len(m["eventi"])
        m["n_corsi"]    = sum(1 for e in m["eventi"] if e["tipo"] == "CORSO")
        m["n_scadenze"] = sum(1 for e in m["eventi"] if e["tipo"] == "SCADENZA")

    # ── 4) Griglia calendario mensile (modalità "calendario") ──────────────
    calendar_weeks: list[list[dict]] = []
    if view_mode == "calendario":
        # Index eventi per giorno
        eventi_per_giorno: dict[date, list[dict]] = defaultdict(list)
        for ev in eventi:
            eventi_per_giorno[ev["data"]].append(ev)
        cal = _calendar.Calendar(firstweekday=0)  # 0 = lunedì
        for week in cal.monthdatescalendar(cal_anno, cal_mese):
            row = []
            for d in week:
                row.append({
                    "data": d,
                    "is_other_month": d.month != cal_mese,
                    "is_today": d == today,
                    "eventi": sorted(eventi_per_giorno.get(d, []), key=lambda e: e["tipo"]),
                })
            calendar_weeks.append(row)

    # ── 5) Matrice giorni × dipendenti (modalità "matrice") ────────────────
    matrice = None
    filtro_reparto  = (request.GET.get("reparto") or "").strip()
    filtro_mansione = (request.GET.get("mansione") or "").strip()
    filtro_area     = (request.GET.get("area") or "").strip()
    filtro_ruolo    = (request.GET.get("ruolo") or "").strip()
    if view_mode == "matrice" and legacy_id is None:
        # Cap dimensione: max 60 giorni.
        n_days = (range_to - range_from).days + 1
        if n_days > 60:
            range_to = range_from + timedelta(days=59)
            n_days = 60
        giorni = [range_from + timedelta(days=i) for i in range(n_days)]

        # Aggrega per (legacy_id, giorno) → list di eventi
        cell_index: dict[tuple[int, date], list[dict]] = defaultdict(list)
        legacy_ids_coinvolti: set[int] = set()
        for ev in eventi:
            for lid in (ev.get("iscritti_legacy_ids") or []):
                cell_index[(lid, ev["data"])].append(ev)
                legacy_ids_coinvolti.add(lid)

        # Carica attributi dipendente (mansione/reparto da legacy; area da DipendenteAnagraficaAziendale)
        from core.legacy_models import AnagraficaDipendente as _LegAna
        dip_attr: dict[int, dict] = {}
        if legacy_ids_coinvolti:
            for r in _LegAna.objects.filter(id__in=list(legacy_ids_coinvolti)).values("id", "mansione", "reparto"):
                dip_attr[int(r["id"])] = {
                    "mansione": (r.get("mansione") or "").strip(),
                    "reparto":  (r.get("reparto") or "").strip(),
                    "area":     "",
                }
            for r in DipendenteAnagraficaAziendale.objects.filter(
                legacy_anagrafica_id__in=list(legacy_ids_coinvolti)
            ).values("legacy_anagrafica_id", "area", "ruolo_aziendale"):
                lid = int(r["legacy_anagrafica_id"])
                attrs = dip_attr.setdefault(lid, {"mansione": "", "reparto": "", "area": "", "ruolo": ""})
                attrs["area"]  = (r.get("area") or "").strip()
                attrs["ruolo"] = (r.get("ruolo_aziendale") or "").strip()

        # Valori distinti per i menu filtro (calcolati PRIMA di filtrare, su tutti i coinvolti)
        opzioni_reparto  = sorted({a.get("reparto", "")  for a in dip_attr.values() if a.get("reparto")})
        opzioni_mansione = sorted({a.get("mansione", "") for a in dip_attr.values() if a.get("mansione")})
        opzioni_area     = sorted({a.get("area", "")     for a in dip_attr.values() if a.get("area")})
        opzioni_ruolo    = sorted({a.get("ruolo", "")    for a in dip_attr.values() if a.get("ruolo")})

        # Applica filtri sulle righe
        def _row_passes(lid: int) -> bool:
            a = dip_attr.get(lid) or {}
            if filtro_reparto  and a.get("reparto", "") != filtro_reparto:  return False
            if filtro_mansione and a.get("mansione", "") != filtro_mansione: return False
            if filtro_area     and a.get("area", "") != filtro_area:         return False
            if filtro_ruolo    and a.get("ruolo", "") != filtro_ruolo:       return False
            return True

        _ordine_coinvolti = _helpers._build_ordine_map()
        rows_legacy = sorted(
            (lid for lid in legacy_ids_coinvolti if _row_passes(lid)),
            key=lambda lid: _ordine_coinvolti.get(lid, f"#{lid}").lower(),
        )
        rows = []
        for lid in rows_legacy:
            a = dip_attr.get(lid) or {}
            cells = []
            for g in giorni:
                evs = cell_index.get((lid, g), [])
                cells.append({"data": g, "is_today": g == today, "eventi": evs})
            rows.append({
                "legacy_id": lid,
                "nome":      nomi_map.get(lid, f"#{lid}"),
                "reparto":   a.get("reparto", ""),
                "mansione":  a.get("mansione", ""),
                "area":      a.get("area", ""),
                "ruolo":     a.get("ruolo", ""),
                "cells":     cells,
                "n_eventi":  sum(len(c["eventi"]) for c in cells),
            })

        matrice = {
            "giorni":  giorni,
            "rows":    rows,
            "n_rows":  len(rows),
            "n_totale_dipendenti": len(legacy_ids_coinvolti),
            "n_days":  n_days,
            "opzioni_reparto":  opzioni_reparto,
            "opzioni_mansione": opzioni_mansione,
            "opzioni_area":     opzioni_area,
            "opzioni_ruolo":    opzioni_ruolo,
            "filtro_reparto":   filtro_reparto,
            "filtro_mansione":  filtro_mansione,
            "filtro_area":      filtro_area,
            "filtro_ruolo":     filtro_ruolo,
            "any_filter":       bool(filtro_reparto or filtro_mansione or filtro_area or filtro_ruolo),
        }

    # ── Contesto dipendente (per vista per-dipendente) ─────────────────────
    contesto_dipendente = None
    if legacy_id is not None:
        from core.legacy_models import AnagraficaDipendente
        dip = AnagraficaDipendente.objects.filter(id=legacy_id).first()
        if dip:
            contesto_dipendente = {
                "legacy_id": legacy_id,
                "nome":      naming.nome_completo(dip.nome, dip.cognome) or f"#{legacy_id}",
            }

    # Mese precedente/successivo per nav calendario
    cal_prev = _helpers._add_months(date(cal_anno, cal_mese, 1), -1)
    cal_next = _helpers._add_months(date(cal_anno, cal_mese, 1), 1)

    return render(request, "anagrafica/pages/formazione_plan.html", {
        "view_mode":       view_mode,
        "mesi":            list(mesi.values()),
        "calendar_weeks":  calendar_weeks,
        "cal_anno":        cal_anno,
        "cal_mese":        cal_mese,
        "cal_mese_label":  date(cal_anno, cal_mese, 1).strftime("%B %Y").capitalize(),
        "cal_prev_anno":   cal_prev.year, "cal_prev_mese": cal_prev.month,
        "cal_next_anno":   cal_next.year, "cal_next_mese": cal_next.month,
        "matrice":         matrice,
        "range_from":      range_from,
        "range_to":        range_to,
        "totale_eventi":   sum(m["n_eventi"] for m in mesi.values()),
        "totale_corsi":    sum(m["n_corsi"] for m in mesi.values()),
        "totale_scadenze": sum(m["n_scadenze"] for m in mesi.values()),
        "dip":             contesto_dipendente,
        "is_editor":       _helpers._can_edit_formazione(request),
        "today":           today,
    })


# ─────────────────────────────────────────────────────────────────────────────
# RISCHI / CATEGORIE / ESPOSIZIONI — CRUD (PATCH-RISK-02)
# ─────────────────────────────────────────────────────────────────────────────


# ── Fattori di Rischio ──────────────────────────────────────────────────────

@login_required
def fattori_rischio_list(request, form=None, open_create=False, status=200):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare i fattori di rischio.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)
    fattori = list(
        FattoreRischio.objects
        .annotate(n_categorie=Count("categorie_corso", distinct=True),
                  n_esposizioni=Count("esposizioni", distinct=True))
        .prefetch_related("tipi_visita", "categorie_dpi")
        .order_by("categoria", "nome")
    )
    # Id selezionati per il modale di modifica JS (requisiti generati dal fattore).
    for f in fattori:
        f.sel_visite_ids = [t.pk for t in f.tipi_visita.all()]
        f.sel_dpi_ids = [c.pk for c in f.categorie_dpi.all()]

    visite_opts = list(
        TipoVisitaMedica.objects.filter(is_active=True).order_by("nome").values("id", "nome")
    )
    dpi_opts: list[dict] = []
    try:
        from dpi.models import CategoriaDPI
        dpi_opts = list(
            CategoriaDPI.objects.filter(is_active=True)
            .order_by("order_index", "nome").values("id", "nome")
        )
    except Exception:
        dpi_opts = []

    if form is None:
        form = FattoreRischioForm()
    return render(request, "anagrafica/pages/rischi_fattori_list.html", {
        "fattori":   fattori,
        "form":      form,
        "is_editor": is_editor,
        "CATEGORIA_CHOICES": FattoreRischio.CATEGORIA_CHOICES,
        "visite_opts": visite_opts,
        "dpi_opts":    dpi_opts,
        "open_create": open_create,
    }, status=status)


@login_required
@require_POST
def fattore_rischio_create(request):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    form = FattoreRischioForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, "Fattore di rischio creato.")
        return redirect("anagrafica:fattori_rischio_list")
    messages.error(request, "Correggi gli errori evidenziati nel form.")
    return fattori_rischio_list(request, form=form, open_create=True, status=400)


@login_required
@require_POST
def fattore_rischio_edit(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(FattoreRischio, pk=pk)
    form = FattoreRischioForm(request.POST, instance=obj)
    if form.is_valid():
        form.save()
        messages.success(request, f"Fattore «{obj.nome}» aggiornato.")
    else:
        messages.error(request, "Errore aggiornamento: " + "; ".join(f"{k}: {v}" for k, v in form.errors.items()))
    return redirect("anagrafica:fattori_rischio_list")


@login_required
@require_POST
def fattore_rischio_delete(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(FattoreRischio, pk=pk)
    if obj.categorie_corso.exists() or obj.esposizioni.exists():
        obj.is_active = False
        obj.save(update_fields=["is_active", "updated_at"])
        messages.warning(request, f"Fattore «{obj.nome}» disattivato (è collegato a categorie/esposizioni).")
    else:
        obj.delete()
        messages.success(request, "Fattore di rischio eliminato.")
    return redirect("anagrafica:fattori_rischio_list")


# ── Categorie Corso ──────────────────────────────────────────────────────────

@login_required
def categorie_corso_list(request, form=None, open_create=False, status=200):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare le categorie corso.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)
    categorie = list(
        CategoriaCorso.objects
        .prefetch_related("fattori_rischio")
        .annotate(n_corsi=Count("corsi", distinct=True))
        .order_by("nome")
    )
    if form is None:
        form = CategoriaCorsoForm()
    return render(request, "anagrafica/pages/rischi_categorie_list.html", {
        "categorie": categorie,
        "form":      form,
        "is_editor": is_editor,
        "open_create": open_create,
    }, status=status)


@login_required
@require_POST
def categoria_corso_create(request):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    form = CategoriaCorsoForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, "Categoria corso creata.")
        return redirect("anagrafica:categorie_corso_list")
    messages.error(request, "Correggi gli errori evidenziati nel form.")
    return categorie_corso_list(request, form=form, open_create=True, status=400)


@login_required
@require_POST
def categoria_corso_edit(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(CategoriaCorso, pk=pk)
    form = CategoriaCorsoForm(request.POST, instance=obj)
    if form.is_valid():
        form.save()
        messages.success(request, f"Categoria «{obj.nome}» aggiornata.")
    else:
        messages.error(request, "Errore aggiornamento: " + "; ".join(f"{k}: {v}" for k, v in form.errors.items()))
    return redirect("anagrafica:categorie_corso_list")


@login_required
@require_POST
def categoria_corso_delete(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(CategoriaCorso, pk=pk)
    if obj.corsi.exists():
        obj.is_active = False
        obj.save(update_fields=["is_active", "updated_at"])
        messages.warning(request, f"Categoria «{obj.nome}» disattivata (collegata a corsi).")
    else:
        obj.delete()
        messages.success(request, "Categoria eliminata.")
    return redirect("anagrafica:categorie_corso_list")


# ── Esposizioni Rischio ──────────────────────────────────────────────────────

@login_required
def esposizioni_rischio_list(request, form=None, open_create=False, status=200):
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per visualizzare le esposizioni.")
        return redirect("anagrafica:index")
    is_editor = _helpers._can_edit_formazione(request)
    esposizioni = list(
        EsposizioneRischio.objects
        .select_related("fattore", "mansione", "area")
        .order_by("fattore__categoria", "fattore__nome", "mansione__nome", "area__nome")
    )
    if form is None:
        form = EsposizioneRischioForm()
    return render(request, "anagrafica/pages/rischi_esposizioni_list.html", {
        "esposizioni": esposizioni,
        "form":        form,
        "is_editor":   is_editor,
        "open_create": open_create,
    }, status=status)


@login_required
@require_POST
def esposizione_rischio_create(request):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    form = EsposizioneRischioForm(request.POST)
    if form.is_valid():
        form.save()
        messages.success(request, "Esposizione creata.")
        return redirect("anagrafica:esposizioni_rischio_list")
    messages.error(request, "Correggi gli errori evidenziati nel form.")
    return esposizioni_rischio_list(request, form=form, open_create=True, status=400)


@login_required
@require_POST
def esposizione_rischio_edit(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(EsposizioneRischio, pk=pk)
    form = EsposizioneRischioForm(request.POST, instance=obj)
    if form.is_valid():
        form.save()
        messages.success(request, "Esposizione aggiornata.")
    else:
        messages.error(request, "Errore aggiornamento: " + "; ".join(f"{k}: {v}" for k, v in form.errors.items()))
    return redirect("anagrafica:esposizioni_rischio_list")


@login_required
@require_POST
def esposizione_rischio_delete(request, pk: int):
    if not _helpers._can_edit_formazione(request):
        return _forbid_json_or_redirect(request, "Permessi insufficienti.")
    obj = get_object_or_404(EsposizioneRischio, pk=pk)
    obj.delete()
    messages.success(request, "Esposizione eliminata.")
    return redirect("anagrafica:esposizioni_rischio_list")


def _forbid_json_or_redirect(request, msg: str):
    """Helper: 403 JSON per AJAX, altrimenti messaggio flash + redirect."""
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": False, "error": msg}, status=403)
    messages.error(request, msg)
    return redirect("anagrafica:index")


# -- GESTIONE E-LEARNING: hub autori/HR --------------------------------------

def _elearning_salute(n_slide: int, n_domande: int, n_invalid: int) -> tuple[str, str]:
    """Classifica lo stato di salute di un micro-corso e-learning (codice, etichetta)."""
    if n_slide == 0:
        return ("CRIT", "Senza slide")
    if n_domande == 0:
        return ("INFO", "Senza quiz")
    if n_invalid:
        return ("WARN", "Quiz incompleto")
    return ("OK", "Pronto")


def _elearning_iscritti_rows(corso):
    """Righe «iscritti & esiti» di un micro-corso: nome dipendente + avanzamento + esito."""
    from ..services.elearning_quiz import tentativi_rimasti
    from ..services.elearning_regole import regola_corso
    enrollments = list(TrainingElearningEnrollment.objects.filter(corso=corso))
    nomi = _helpers._build_nomi_map() if enrollments else {}
    regola = regola_corso(corso)
    rows = []
    for e in enrollments:
        rows.append({
            "pk": e.pk,
            "esauriti": e.stato != "COMPLETATO" and tentativi_rimasti(e, regola) == 0,
            "legacy_id": e.legacy_anagrafica_id,
            "nome": nomi.get(e.legacy_anagrafica_id, f"#{e.legacy_anagrafica_id}"),
            "stato": e.stato,
            "stato_disp": e.get_stato_display(),
            "avanzamento": f"{e.ultima_slide_ordine}/{e.n_slide_totali}" if e.n_slide_totali else "—",
            "best": e.best_punteggio_pct,
            "n_tentativi": e.n_tentativi,
            "data_completamento": e.data_completamento,
        })
    _ordine = _helpers._build_ordine_map() if rows else {}
    rows.sort(key=lambda x: _ordine.get(x["legacy_id"], x["nome"]).lower())
    return rows


@login_required
def formazione_elearning_hub(request):
    """Hub di gestione dei micro-corsi e-learning (autori/HR): elenco corsi con stato di
    salute (slide/quiz), iscritti e completati, e azioni rapide."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per la sezione formazione.")
        return redirect("anagrafica:index")
    from django.db.models import Count, Q
    corsi = list(
        TrainingCourse.objects.filter(is_elearning=True)
        .select_related("piano")
        .prefetch_related("quiz_domande__opzioni")
        .annotate(
            n_slide=Count("slides", filter=Q(slides__is_active=True), distinct=True),
            n_domande=Count("quiz_domande", filter=Q(quiz_domande__is_active=True), distinct=True),
        )
        .order_by("-is_active", "stato", "titolo")
    )
    # «Iscritti»: persone distinte con un'assegnazione, un'iscrizione e-learning o una partecipazione
    # dal link aperto abbinata (un rinnovo apre un nuovo ciclo: non è un secondo iscritto).
    from ..models_elearning import TrainingElearningPartecipazioneAperta, TrainingElearningRispostaAperta
    _iscritti_per_corso: dict[int, set] = defaultdict(set)
    for _qs in (TrainingAssignment.objects.filter(corso__in=corsi),
                TrainingElearningEnrollment.objects.filter(corso__in=corsi),
                TrainingElearningPartecipazioneAperta.objects.filter(corso__in=corsi,
                                                                     legacy_anagrafica_id__isnull=False)):
        for _cid, _lid in _qs.values_list("corso_id", "legacy_anagrafica_id").distinct():
            _iscritti_per_corso[_cid].add(_lid)
    # Iscritti anche alle edizioni online («Slide + test») dello stesso corso: fanno il corso online.
    for _cid, _lid in (TrainingEnrollment.objects
                       .filter(sessione__corso__in=corsi, sessione__modalita="ONLINE")
                       .exclude(stato="RITIRATO").exclude(sessione__stato="ANNULLATA")
                       .values_list("sessione__corso_id", "legacy_anagrafica_id").distinct()):
        _iscritti_per_corso[_cid].add(_lid)
    # Quiz superati dal link aperto ancora da abbinare (conteggio sul DB, non sull'elenco tagliato).
    _da_abbinare = dict(TrainingElearningRispostaAperta.objects
                        .filter(corso__in=corsi, superato=True, stato=TrainingElearningRispostaAperta.DA_ABBINARE)
                        .values("corso_id").annotate(n=Count("pk")).order_by().values_list("corso_id", "n"))
    # «Completati»: persone con un completamento valido (idoneo, non scaduto) da qualunque strada
    # (e-learning, link aperto, aula), come nella pagina del corso. Una query per tutti i corsi.
    _oggi_hub = django_timezone.localdate()
    _completati_per_corso: dict[int, set] = defaultdict(set)
    for _cid, _lid in (TrainingEmployeeRecord.objects
                       .filter(corso__in=corsi, idoneo=True, data_completamento__lte=_oggi_hub)
                       .filter(Q(data_scadenza__isnull=True) | Q(data_scadenza__gte=_oggi_hub))
                       .values_list("corso_id", "legacy_anagrafica_id")):
        _completati_per_corso[_cid].add(_lid)
    for c in corsi:
        c.n_completati = len(_completati_per_corso.get(c.pk, ()))
        c.n_iscritti = len(_iscritti_per_corso.get(c.pk, ()))
        c.n_da_abbinare = _da_abbinare.get(c.pk, 0)
    tot = {"corsi": len(corsi), "pubblicati": 0, "iscritti": 0, "completati": 0, "problemi": 0,
           "da_abbinare": sum(_da_abbinare.values())}
    rows = []
    for c in corsi:
        n_invalid = sum(
            1 for d in c.quiz_domande.all()
            if d.is_active and _problema_domanda(d)
        )
        salute = _elearning_salute(c.n_slide, c.n_domande, n_invalid)
        if c.stato == "ATTIVO" and c.is_active:
            tot["pubblicati"] += 1
        tot["iscritti"] += c.n_iscritti
        tot["completati"] += c.n_completati
        if salute[0] in ("CRIT", "WARN"):
            tot["problemi"] += 1
        rows.append({
            "corso": c, "n_invalid": n_invalid, "salute": salute,
            "pubblicato": c.stato == "ATTIVO" and c.is_active,
        })
    # ?vista=pubblicati|problemi: stesse condizioni delle tessere «Pubblicati» e «Da sistemare».
    vista = (request.GET.get("vista") or "").strip()
    if vista == "pubblicati":
        rows_elenco = [r for r in rows if r["pubblicato"]]
    elif vista == "problemi":
        rows_elenco = [r for r in rows if r["salute"][0] in ("CRIT", "WARN")]
    else:
        vista, rows_elenco = "", rows
    return render(request, "anagrafica/pages/formazione_elearning_hub.html", {
        "rows": rows_elenco,
        "vista": vista,
        "tot": tot,
        "is_editor": _helpers._can_edit_formazione(request),
    })


def _arricchisci_assegnazioni(assegnazioni, righe) -> None:
    """Scheda «Assegnazioni»: stessi stati del registro, reparto, chi e quando, ritardo, «Da ripetere».

    Lo stato del registro vale solo per l'ultimo ciclo della persona: i cicli chiusi mostrano il loro."""
    from ..services import elearning_corso_gestione as gestione
    from ..services.formazione_completamento import PREFISSO_RIPETERE
    oggi = django_timezone.localdate()
    per_lid = {r["legacy_id"]: r for r in righe if r.get("legacy_id")}
    ultimo = {}
    for a in assegnazioni:
        if a.ciclo >= ultimo.get(a.legacy_anagrafica_id, 0):
            ultimo[a.legacy_anagrafica_id] = a.ciclo
    for a in assegnazioni:
        r = per_lid.get(a.legacy_anagrafica_id) or {}
        a.reparto = r.get("reparto", "")
        a.aperta = a.stato not in ("COMPLETATO", "ESONERATO")
        a.in_ritardo = bool(a.aperta and a.due_date and a.due_date < oggi)
        nota = a.note or ""
        a.ripetere = nota.startswith(PREFISSO_RIPETERE)
        a.motivo = nota[len(PREFISSO_RIPETERE):].strip() if a.ripetere else nota
        u = a.assigned_by
        a.chi = (f"{(u.first_name or '')[:1]}. {u.last_name}".strip(". ") if u and u.last_name
                 else (u.username if u else "automatica"))
        if r and a.ciclo == ultimo.get(a.legacy_anagrafica_id):
            a.etichetta, a.tono, a.filtro = r["etichetta"], r["tono"], r["stato"]
            a.completato_il = r.get("completato_il")
        elif a.stato == "ESONERATO":
            a.etichetta, a.tono, a.filtro, a.completato_il = "Esonerato", "grey", gestione.ESONERATO, None
        else:
            a.etichetta, a.tono, a.filtro, a.completato_il = a.get_stato_display(), (
                "green" if a.stato == "COMPLETATO" else "amber"), (
                gestione.COMPLETATO if a.stato == "COMPLETATO" else gestione.DA_INIZIARE), None
    assegnazioni.sort(key=lambda a: (not a.aperta, not a.in_ritardo, (a.nome or "").lower(), -a.ciclo))


@login_required
def formazione_elearning_manage(request, corso_id: int):
    """Cabina di regia di un singolo micro-corso e-learning: contenuti, iscritti & esiti,
    stato di pubblicazione ed export — tutto in un'unica pagina."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per la sezione formazione.")
        return redirect("anagrafica:index")
    corso = get_object_or_404(TrainingCourse, pk=corso_id, is_elearning=True)
    from ..services import elearning_corso_gestione as gestione
    tipo_export = request.GET.get("export") or ""
    if tipo_export in gestione.EXPORT:
        return _elearning_export(request, corso, tipo_export, request.GET.get("formato") or "xlsx")
    slides = list(corso.slides.filter(is_active=True))
    domande = list(corso.quiz_domande.filter(is_active=True).prefetch_related("opzioni"))
    n_invalid = sum(1 for d in domande if _problema_domanda(d))

    is_editor = _helpers._can_edit_formazione(request)

    # Assegnazioni (obbligo) del corso; il pannello «Assegna» usa gestione.persone_assegnabili.
    assegnazioni = list(TrainingAssignment.objects.filter(corso=corso).select_related("assigned_by"))
    nomi = _helpers._build_nomi_map() if (assegnazioni or is_editor) else {}
    for a in assegnazioni:
        a.nome = nomi.get(a.legacy_anagrafica_id, f"#{a.legacy_anagrafica_id}")

    # Storico delle versioni con i completamenti registrati su ciascuna.
    from django.db.models import Count as _Count
    per_versione = dict(TrainingEmployeeRecord.objects.filter(corso=corso, completamento_elearning__isnull=False)
                        .values("course_version_snapshot").annotate(n=_Count("pk")).order_by()
                        .values_list("course_version_snapshot", "n"))
    versioni = list(corso.versioni.select_related("revised_by").order_by("-created_at"))
    for v in versioni:
        v.n_completamenti = per_versione.get(v.version_label, 0)

    # Link aperto (chi non ha un utente del portale) e quiz arrivati da lì, da controllare.
    from ..models_elearning import TrainingElearningLinkAperto, TrainingElearningRispostaAperta
    from ..services.elearning_link_aperto import dipendenti_attivi as _attivi_link
    from ..views_elearning import url_link_aperto
    link_aperto = TrainingElearningLinkAperto.objects.filter(corso=corso).first()
    risposte_aperte = list(TrainingElearningRispostaAperta.objects.filter(corso=corso)[:300])
    from ..models_elearning import TrainingElearningPartecipazioneAperta
    partecipazioni = list(TrainingElearningPartecipazioneAperta.objects.filter(corso=corso)[:300])
    if not nomi and (risposte_aperte or partecipazioni):
        nomi = _helpers._build_nomi_map()
    for r in risposte_aperte:
        r.nome_abbinato = nomi.get(r.legacy_anagrafica_id, "") if r.legacy_anagrafica_id else ""
    # Conteggio sul DB: l'elenco qui sopra si ferma a 300 risposte.
    n_da_abbinare = TrainingElearningRispostaAperta.objects.filter(
        corso=corso, stato=TrainingElearningRispostaAperta.DA_ABBINARE).count()
    from ..services.elearning_fruizione import slides_percorso
    n_slide_tot = len(slides_percorso(corso))
    for p in partecipazioni:
        p.n_viste = len(p.slide_viste or {})
        p.pct = min(100, round(100 * p.n_viste / n_slide_tot)) if n_slide_tot else 0
        p.minuti = round((p.secondi or 0) / 60)
        p.nome_abbinato = nomi.get(p.legacy_anagrafica_id, "") if p.legacy_anagrafica_id else ""
    reparti_qr = sorted({a for a in DipendenteAnagraficaAziendale.objects.filter(data_cessazione__isnull=True)
                        .exclude(area="").values_list("area", flat=True)}, key=str.lower)

    righe = gestione.righe_risultati(corso)
    _arricchisci_assegnazioni(assegnazioni, righe)
    assegnabili_pannello = gestione.persone_assegnabili(corso) if is_editor else []
    return render(request, "anagrafica/pages/formazione_elearning_manage.html", {
        "partecipazioni": partecipazioni,
        "n_slide_percorso": n_slide_tot,
        "n_in_corso_aperto": sum(1 for p in partecipazioni if not p.completata_il),
        "reparti_qr": reparti_qr,
        "stato": gestione.stato_corso(corso, n_slide=len(slides), n_domande=len(domande),
                                      n_invalid=n_invalid, link=link_aperto),
        "righe": righe,
        "num": gestione.numeri(righe),
        "difficili": gestione.domande_difficili(corso),
        "assegnabili_pannello": assegnabili_pannello,
        "opz_reparti": gestione.opzioni(assegnabili_pannello, "reparto"),
        "opz_aree": gestione.opzioni(assegnabili_pannello, "area"),
        "opz_mansioni": gestione.opzioni(assegnabili_pannello, "mansione"),
        "scheda": request.GET.get("scheda") or "",
        "export_voci": [("esiti", "Esiti per persona"), ("registro", "Registro dei completamenti (audit)"),
                        ("domande", "Analisi delle domande"), ("link", "Risposte dal link aperto")],
        "link_aperto": link_aperto,
        "link_aperto_url": url_link_aperto(request, link_aperto) if link_aperto and link_aperto.attivo else "",
        "risposte_aperte": risposte_aperte,
        "n_da_abbinare": n_da_abbinare,
        "dipendenti_link": _attivi_link() if (is_editor and risposte_aperte) else [],
        "corso": corso,
        "versioni": versioni,
        "is_editor": is_editor,
        "n_slide": len(slides),
        "n_domande": len(domande),
        "n_invalid": n_invalid,
        "assegnazioni": assegnazioni,
    })


def _elearning_export(request, corso, tipo: str, formato: str):
    """Export Excel/PDF della pagina del corso (stessa protezione della pagina)."""
    from ..services import elearning_corso_gestione as gestione
    titolo, colonne, righe = gestione.EXPORT[tipo](corso)
    nome = f"{corso.codice}_{tipo}_{django_timezone.localdate():%Y%m%d}"
    _helpers._audit_safe(request, "elearning_export_corso", "formazione",
                         {"corso": corso.pk, "tipo": tipo, "formato": formato, "righe": len(righe)})
    sottotitolo = f"{corso.codice} · {corso.titolo}"
    if formato == "pdf":
        from core.table_pdf import render_table_pdf
        pdf = render_table_pdf(title=titolo, subtitle=sottotitolo, headers=colonne, rows=righe)
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return resp
    from core.excel_export import make_xlsx_response
    return make_xlsx_response(filename=f"{nome}.xlsx", columns=colonne, rows=righe,
                              sheet_title=titolo[:31], title=titolo, subtitle=sottotitolo)


@login_required
@require_POST
def formazione_elearning_publish_toggle(request, corso_id: int):
    """Pubblica un micro-corso o ne spegne l'online. La pubblicazione è bloccata se mancano le slide o
    il quiz ha domande senza risposta corretta (controllo qualità centralizzato).

    «Spegni online» (ex «Ritira») fa la stessa cosa di «Spegni» nella scheda del corso e
    dell'interruttore nelle impostazioni: toglie solo l'erogazione online, senza rimettere il corso
    in bozza (prima spariva anche per l'aula)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_elearning_hub")
    corso = get_object_or_404(TrainingCourse, pk=corso_id, is_elearning=True)
    azione = request.POST.get("azione") or ("spegni" if corso.stato == "ATTIVO" else "pubblica")
    if azione == "spegni":
        from ..services.elearning_fruizione import spegni_online
        messages.info(request, spegni_online(corso))
        _helpers._audit_safe(request, "formazione_corso_online", "formazione", {"corso": corso.pk, "acceso": False})
        # La pagina del corso online non esiste più per un corso spento: si torna alla scheda.
        return redirect(reverse("anagrafica:formazione_corso_detail", args=[corso.pk]) + "#come-si-fa")
    else:
        n_slide = corso.slides.filter(is_active=True).count()
        domande = list(corso.quiz_domande.filter(is_active=True).prefetch_related("opzioni"))
        n_invalid = sum(1 for d in domande if _problema_domanda(d))
        from ..services.elearning_regole import regola_corso
        if n_slide == 0:
            messages.error(request, "Impossibile pubblicare: aggiungi almeno una slide.")
        elif domande and n_invalid:
            messages.error(request, "Impossibile pubblicare: il quiz ha domande incomplete (risposte corrette mancanti o non coerenti con il tipo). Completa le domande o disattivale.")
        else:
            corso.stato = "ATTIVO"
            corso.is_active = True
            corso.save(update_fields=["stato", "is_active", "updated_at"])
            messages.success(request, "Corso pubblicato: ora visibile in «Corsi online».")
            try:
                from ..services.elearning_versioni import registra
                registra(corso, user=request.user, motivo="Pubblicazione", alla_pubblicazione=True)
            except Exception:
                logger.exception("Versione e-learning non fissata alla pubblicazione del corso %s", corso.pk)
    # Ritorna alla pagina di provenienza interna, altrimenti alla cabina di regia
    nxt = request.POST.get("next") or ""
    from core.redirects import safe_next

    if nxt and safe_next(request, nxt, "") == nxt:
        return redirect(nxt)
    return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)


@login_required
def formazione_elearning_iscritti_csv(request, corso_id: int):
    """Export CSV di iscritti ed esiti del micro-corso (audit). Tracciato in TrainingExportLog."""
    if not _helpers._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per esportare i report.")
        return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id, is_elearning=True)
    rows = _elearning_iscritti_rows(corso)

    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="elearning_{corso.codice}_iscritti.csv"'
    resp.write("﻿")  # BOM per apertura corretta in Excel
    writer = safe_csv_writer(resp, delimiter=";")
    writer.writerow(["Dipendente", "ID", "Stato", "Avanzamento slide", "Miglior punteggio %", "Tentativi", "Data completamento"])
    for r in rows:
        writer.writerow([
            r["nome"], r["legacy_id"], r["stato_disp"], r["avanzamento"],
            r["best"] if r["best"] is not None else "", r["n_tentativi"],
            r["data_completamento"] or "",
        ])
    try:
        TrainingExportLog.objects.create(
            tipo="ISCRITTI",
            filtri_json={"modalita": "ELEARNING", "corso": corso.codice},
            righe_esportate=len(rows),
            generato_da=request.user,
            ip_address=request.META.get("REMOTE_ADDR"),
        )
    except Exception:
        logger.warning("Audit export e-learning iscritti fallito", exc_info=True)
    return resp


@login_required
@require_POST
def formazione_elearning_assign(request, corso_id: int):
    """Assegna (obbligo) il micro-corso a uno o più dipendenti: crea TrainingAssignment
    e richiama l'hook notifica (predisposto, invio non attivo). Idempotente."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per assegnare corsi.")
        return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse.objects.select_related("piano"), pk=corso_id, is_elearning=True)

    ids, seen = [], set()
    for raw in request.POST.getlist("dipendenti_selezionati"):
        s = str(raw).strip()
        if s.isdigit():
            lid = int(s)
            if lid > 0 and lid not in seen:
                seen.add(lid)
                ids.append(lid)
    from ..services.esterni import togli_esterni
    ids = togli_esterni(ids)  # mai i collaboratori esterni
    if not ids:
        messages.warning(request, "Nessun dipendente selezionato.")
        return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)

    due = None
    raw_due = (request.POST.get("due_date") or "").strip()
    if raw_due:
        from datetime import datetime as _dt
        try:
            due = _dt.strptime(raw_due, "%Y-%m-%d").date()
        except ValueError:
            due = None

    from ..services.elearning_notifications import notify_corso_assegnato
    from ..services.formazione_completamento import ids_in_regola
    in_regola = ids_in_regola(corso, ids)
    ids = [lid for lid in ids if lid not in in_regola]
    n_new = 0
    for lid in ids:
        from ..services.elearning_fruizione import ciclo_per_nuova_assegnazione
        obj, created = TrainingAssignment.objects.get_or_create(
            corso=corso, legacy_anagrafica_id=lid, ciclo=ciclo_per_nuova_assegnazione(corso, lid),
            defaults={"stato": "ASSEGNATO", "piano": corso.piano, "due_date": due, "assigned_by": request.user},
        )
        if created:
            n_new += 1
            try:
                notify_corso_assegnato(corso.pk, lid)
            except Exception:
                logger.debug("Hook notifica assegnazione e-learning fallito", exc_info=True)
    gia = f" {len(in_regola)} già in regola, non assegnati." if in_regola else ""
    if n_new:
        messages.success(request, f"{n_new} dipendente/i assegnato/i al corso.{gia}")
    elif in_regola and not ids:
        messages.info(request, gia.strip())
    else:
        messages.info(request, f"I dipendenti selezionati erano già assegnati.{gia}")
    return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)


@login_required
@require_POST
def formazione_elearning_unassign(request, corso_id: int, assignment_id: int):
    """Rimuove un'assegnazione non ancora completata."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)
    a = get_object_or_404(TrainingAssignment, pk=assignment_id, corso_id=corso_id)
    if a.stato == "COMPLETATO":
        messages.error(request, "Non puoi rimuovere un'assegnazione già completata.")
    else:
        a.delete()
        messages.success(request, "Assegnazione rimossa.")
    return redirect("anagrafica:formazione_elearning_manage", corso_id=corso_id)


@login_required
def formazione_elearning_settings(request):
    """Impostazioni e-learning (singleton): default dei nuovi micro-corsi e percorso
    LibreOffice per l'import PowerPoint. Gated dal permesso di modifica formazione."""
    if not impostazioni_o(request, "formazione", _helpers._can_edit_formazione):
        messages.error(request, "Non hai i permessi per modificare le impostazioni e-learning.")
        return redirect("anagrafica:formazione_elearning_hub")
    cfg = ElearningConfig.get_instance()
    if request.method == "POST":
        prima_rspp = list(cfg.conferma_fad_utente_ids or [])
        form = ElearningConfigForm(request.POST, instance=cfg, puo_rspp=request.user.is_superuser)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.updated_by = request.user
            obj.save()
            from core.audit import log_action
            log_action(request, "elearning_impostazioni", "anagrafica", {
                "max_tentativi": obj.max_tentativi_quiz, "soglia_default": obj.quiz_punteggio_minimo_default,
                "rinnovo_giorni": obj.finestra_rinnovo_giorni, "entro_giorni": obj.giorni_entro_default,
                "conferma_fad_prima": prima_rspp, "conferma_fad_dopo": obj.conferma_fad_utente_ids,
            }, oggetto=obj)
            messages.success(request, "Impostazioni e-learning salvate.")
            return redirect("anagrafica:formazione_elearning_settings")
        messages.error(request, "Controlla i campi: " + form.errors.as_text())
    else:
        form = ElearningConfigForm(instance=cfg, puo_rspp=request.user.is_superuser)
    # Diagnostica LibreOffice (per l'import PowerPoint)
    from ..services.elearning_import import find_libreoffice
    return render(request, "anagrafica/pages/formazione_elearning_settings.html", {
        "form": form,
        "cfg": cfg,
        "libreoffice_trovato": find_libreoffice(),
    })


# -- AUTORE: gestione contenuti (slide + quiz) -------------------------------

def _problema_domanda(d) -> str:
    from ..services.elearning_quiz import problema_domanda
    return problema_domanda(d)


def _versiona(request, corso, motivo: str) -> None:
    """Dopo una modifica ai contenuti: allinea la versione del corso (solo se pubblicato)."""
    try:
        from ..services.elearning_versioni import registra
        esito = registra(corso, user=request.user, motivo=motivo)
    except Exception:
        logger.exception("Versione e-learning non aggiornata per corso %s", corso.pk)
        return
    if esito.nuova:
        messages.info(request, f"Il corso era già stato completato: creata la versione {esito.etichetta}. "
                               "Il registro di chi ha completato resta legato alla versione precedente."
                      + (" Se le regole del corso lo prevedono, chi ha completato la versione precedente "
                         "verrà riassegnato stanotte." ))


@login_required
def formazione_corso_elearning(request, corso_id: int):
    """Pagina autore: gestione slide e quiz di un micro-corso e-learning."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Non hai i permessi per modificare i contenuti e-learning.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    slides = list(corso.slides.all())
    domande = list(corso.quiz_domande.prefetch_related("opzioni").all())
    # Segnala le domande attive senza alcuna opzione corretta: sarebbero impossibili da
    # superare e vengono escluse dal quiz del discente finché non si completa l'autoring.
    n_domande_incomplete = 0
    for d in domande:
        d.problema = _problema_domanda(d) if d.is_active else ""
        d.vf_vera = any(o.corretta and o.testo == "Vero" for o in d.opzioni.all())
        if d.problema:
            n_domande_incomplete += 1
    return render(request, "anagrafica/pages/formazione_corso_elearning.html", {
        "corso": corso,
        "slides": slides,
        "domande": domande,
        "n_domande_incomplete": n_domande_incomplete,
        "tipi_domanda": TrainingQuizQuestion.TIPO_CHOICES,
        "slide_form": TrainingSlideForm(initial={"ordine": (slides[-1].ordine + 1) if slides else 1}, corso=corso),
        "moduli": list(corso.moduli_elearning.all()),
        **_import_stato_ctx(corso),
        "question_form": TrainingQuizQuestionForm(initial={"ordine": (domande[-1].ordine + 1) if domande else 1}),
    })


@login_required
@require_POST
def formazione_slide_save(request, corso_id: int):
    """Crea o aggiorna una slide. slide_id vuoto = creazione."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    slide_id = request.POST.get("slide_id")
    instance = get_object_or_404(TrainingSlide, pk=slide_id, corso=corso) if slide_id else None
    form = TrainingSlideForm(request.POST, instance=instance, corso=corso)
    if form.is_valid():
        slide = form.save(commit=False)
        slide.corso = corso
        if not slide.pk:
            slide.created_by = request.user
        slide.save()
        messages.success(request, f'Slide "{slide.titolo}" salvata.')
        _versiona(request, corso, f"Slide «{slide.titolo}» modificata")
    else:
        messages.error(request, "Errore nel salvataggio della slide: " + form.errors.as_text())
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_slide_delete(request, corso_id: int, slide_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    slide = get_object_or_404(TrainingSlide, pk=slide_id, corso_id=corso_id)
    titolo = slide.titolo
    slide.delete()
    messages.success(request, "Slide eliminata.")
    _versiona(request, slide.corso, f"Slide «{titolo}» eliminata")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_slide_import(request, corso_id: int):
    """Importa slide da un file PowerPoint/PDF: una slide-immagine per pagina."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "Nessun file selezionato.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    # Limite dimensione (UPLOAD_MAX_FILE_MB) per evitare upload abnormi
    if f.size and f.size > DOCUMENT_MAX_BYTES:
        messages.error(request, f"File troppo grande (massimo {DOCUMENT_MAX_MB} MB).")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    from core.upload_mime import UploadMimeValidationError
    from ..services.elearning_import import ALLOWED_EXTS, ImportError_, accoda_import
    from ..services.upload_documenti import valida_documento
    try:
        valida_documento(f, set(ALLOWED_EXTS), label="Presentazione")
    except UploadMimeValidationError as exc:
        messages.error(request, f"File rifiutato: {exc}")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    try:
        accoda_import(corso, f, user=request.user)
        messages.success(request, f"«{f.name}» caricato: la conversione in slide prosegue in background. "
                                  "Lo stato è qui sotto, nella sezione Slide.")
    except ImportError_ as e:
        messages.error(request, str(e))
    except Exception:
        logger.exception("Import slide e-learning non accodato per corso %s", corso_id)
        messages.error(request, "Import non avviato: errore imprevisto.")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
def formazione_slide_import_stato(request, corso_id: int):
    """Partial HTMX: stato degli ultimi import di slide (si ricarica finché sono in corso)."""
    if not _helpers._can_edit_formazione(request):
        return HttpResponse(status=286)  # 286 = HTMX smette di interrogare
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    return render(request, "anagrafica/partials/_elearning_import_stato.html", _import_stato_ctx(corso))


def _import_stato_ctx(corso) -> dict:
    from ..models_elearning import TrainingElearningImport
    from ..services.elearning_import import scadi_import_bloccati
    scadi_import_bloccati()
    lavori = list(TrainingElearningImport.objects.filter(corso=corso).order_by("-creato_il")[:3])
    return {"corso": corso, "import_lavori": lavori, "import_in_corso": any(j.in_lavorazione for j in lavori)}


@login_required
@require_POST
def formazione_question_save(request, corso_id: int):
    """Crea o aggiorna una domanda del quiz."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    q_id = request.POST.get("question_id")
    instance = get_object_or_404(TrainingQuizQuestion, pk=q_id, corso=corso) if q_id else None
    tipo_prima = instance.tipo if instance else ""
    form = TrainingQuizQuestionForm(request.POST, instance=instance)
    if (form.is_valid() and form.cleaned_data.get("tipo") == TrainingQuizQuestion.TIPO_VERO_FALSO
            and request.POST.get("vf_vera") not in ("0", "1")):
        messages.error(request, "Per una domanda vero/falso indica se l'affermazione è vera o falsa.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    if form.is_valid():
        q = form.save(commit=False)
        q.corso = corso
        with transaction.atomic():
            q.save()
            if q.tipo == TrainingQuizQuestion.TIPO_VERO_FALSO:
                from ..services.elearning_quiz import imposta_vero_falso
                imposta_vero_falso(q, bool(form.cleaned_data.get("vf_vera")))
        messages.success(request, "Domanda salvata." + (
            " Le opzioni precedenti sono state sostituite da «Vero» e «Falso»."
            if tipo_prima and tipo_prima != q.tipo and q.tipo == TrainingQuizQuestion.TIPO_VERO_FALSO else ""))
        _versiona(request, corso, "Domanda del quiz modificata")
    else:
        messages.error(request, "Errore nella domanda: " + form.errors.as_text())
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_question_delete(request, corso_id: int, question_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    q = get_object_or_404(TrainingQuizQuestion, pk=question_id, corso_id=corso_id)
    corso = q.corso
    q.delete()
    messages.success(request, "Domanda eliminata.")
    _versiona(request, corso, "Domanda del quiz eliminata")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_option_save(request, corso_id: int, question_id: int):
    """Aggiunge/aggiorna un'opzione di risposta a una domanda."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    domanda = get_object_or_404(TrainingQuizQuestion, pk=question_id, corso_id=corso_id)
    if domanda.tipo == TrainingQuizQuestion.TIPO_VERO_FALSO:
        messages.error(request, "Le opzioni di una domanda vero/falso si impostano dalla domanda stessa.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    opt_id = request.POST.get("option_id")
    instance = get_object_or_404(TrainingQuizOption, pk=opt_id, domanda=domanda) if opt_id else None
    form = TrainingQuizOptionForm(request.POST, instance=instance)
    if form.is_valid():
        opt = form.save(commit=False)
        opt.domanda = domanda
        opt.save()
        messages.success(request, "Opzione salvata.")
        _versiona(request, domanda.corso, "Risposta del quiz modificata")
    else:
        messages.error(request, "Errore nell'opzione: " + form.errors.as_text())
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_option_delete(request, corso_id: int, option_id: int):
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    opt = get_object_or_404(TrainingQuizOption, pk=option_id, domanda__corso_id=corso_id)
    if opt.domanda.tipo == TrainingQuizQuestion.TIPO_VERO_FALSO:
        messages.error(request, "Le opzioni di una domanda vero/falso si impostano dalla domanda stessa.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    corso = opt.domanda.corso
    opt.delete()
    messages.success(request, "Opzione eliminata.")
    _versiona(request, corso, "Risposta del quiz eliminata")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
def formazione_question_import(request, corso_id: int):
    """GET: scarica il foglio modello. POST: importa le domande da Excel (tutto o niente)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    from ..services import elearning_quiz_import as qimp
    if request.method != "POST":
        resp = HttpResponse(qimp.modello_xlsx(),
                            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = 'attachment; filename="modello_domande_quiz.xlsx"'
        return resp
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "Nessun file selezionato.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    from core.upload_mime import UploadMimeValidationError
    from ..services.upload_documenti import valida_documento
    try:
        valida_documento(f, {".xlsx"}, label="Foglio domande")
    except UploadMimeValidationError as exc:
        messages.error(request, f"File rifiutato: {exc}")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    try:
        n = qimp.importa(corso, f)
    except qimp.ImportQuizError as exc:
        elenco = exc.errori[:8]
        altri = len(exc.errori) - len(elenco)
        messages.error(request, "Import non eseguito, nessuna domanda salvata. " + " · ".join(elenco)
                       + (f" · e altri {altri} errori." if altri > 0 else ""))
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    _audit_formazione(request, "elearning_quiz_import", {"corso_id": corso.pk, "domande": n})
    messages.success(request, f"Importate {n} domande da «{f.name}».")
    _versiona(request, corso, f"Importate {n} domande")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_modulo_save(request, corso_id: int):
    """Crea o rinomina un modulo del corso online (modulo_id vuoto = nuovo)."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    from ..models_elearning import TrainingElearningModulo
    corso = get_object_or_404(TrainingCourse, pk=corso_id)
    titolo = (request.POST.get("titolo") or "").strip()[:200]
    ordine = request.POST.get("ordine") or ""
    if not titolo:
        messages.error(request, "Il modulo ha bisogno di un titolo.")
        return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)
    modulo_id = request.POST.get("modulo_id")
    modulo = (get_object_or_404(TrainingElearningModulo, pk=modulo_id, corso=corso) if modulo_id
              else TrainingElearningModulo(corso=corso))
    modulo.titolo = titolo
    if request.POST.get("obbligatorio_presente"):
        modulo.obbligatorio = request.POST.get("obbligatorio") == "1"
        alternativa = request.POST.get("alternativa") or ""
        modulo.alternativa = alternativa if alternativa in ("VIDEO", "SLIDE") else ""
    if ordine.isdigit():
        modulo.ordine = int(ordine)
    elif not modulo.pk:
        modulo.ordine = (corso.moduli_elearning.order_by("-ordine").values_list("ordine", flat=True).first() or 0) + 1
    modulo.save()
    messages.success(request, f"Modulo «{titolo}» salvato.")
    _versiona(request, corso, f"Modulo «{titolo}» salvato")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


@login_required
@require_POST
def formazione_modulo_delete(request, corso_id: int, modulo_id: int):
    """Elimina il modulo; le sue slide restano, senza modulo."""
    if not _helpers._can_edit_formazione(request):
        messages.error(request, "Permesso negato.")
        return redirect("anagrafica:formazione_corso_detail", corso_id=corso_id)
    from ..models_elearning import TrainingElearningModulo
    modulo = get_object_or_404(TrainingElearningModulo, pk=modulo_id, corso_id=corso_id)
    corso, titolo = modulo.corso, modulo.titolo
    modulo.delete()
    messages.success(request, f"Modulo «{titolo}» eliminato: le sue slide restano nel corso.")
    _versiona(request, corso, f"Modulo «{titolo}» eliminato")
    return redirect("anagrafica:formazione_corso_elearning", corso_id=corso_id)


# -- DISCENTE: catalogo, player, slide, quiz e immagini delle slide vivono in
# views_elearning.py (prompt 05, rilascio 1: accesso verificato lato server).
