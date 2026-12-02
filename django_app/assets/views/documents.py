"""Download protetti di documenti, allegati di OdL e di scadenze amministrative.

Estratto meccanicamente da assets/views.py (refactor C4): nessun cambio di comportamento.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpRequest, HttpResponse
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from core.public_headers import risposta_pubblica
from core.audit import log_action

# Etichetta con cui le voci di audit si agganciano all'asset: e' la stessa che
# `core.audit.storico_oggetto` usa per ripescarle sulla scheda. Costante e non
# stringa sparsa perche' un refuso qui non romperebbe nulla — semplicemente la
# voce non comparirebbe mai nello storico, e non se ne accorgerebbe nessuno.
AUDIT_OGGETTO_ASSET = "assets.asset"
from ..models import (
    Asset,
    AssetAdministrativeDeadlineCompletionAttachment,
    AssetDocument,
    WorkOrderAttachment,
)

from ._helpers import (  # noqa: F401
    _can_admin_assets,
    _can_download_asset_document,
    _can_view_workorder,
    _clean_string,
    _is_assets_admin,
)

# Content-type per cui l'apertura inline e' sicura: nessuno di questi puo'
# eseguire script nell'origine del portale. Tutto il resto (html, svg, ...) va
# servito come allegato, altrimenti un upload diventa una XSS same-origin.
_INLINE_SAFE_CONTENT_TYPES = frozenset(
    {
        "application/pdf",
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "image/bmp",
        "text/plain",
    }
)


def _document_file_response(storage, file_name: str, filename: str) -> FileResponse:
    """FileResponse con Content-Disposition inline solo per i tipi sicuri."""
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    inline = content_type in _INLINE_SAFE_CONTENT_TYPES
    response = FileResponse(
        storage.open(file_name, "rb"),
        as_attachment=not inline,
        filename=filename,
        content_type=content_type,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def asset_document_download(request, document_id: int):
    document = get_object_or_404(
        AssetDocument.objects.select_related("asset", "uploaded_by"),
        pk=document_id,
    )
    if not _can_download_asset_document(request):
        log_action(
            request,
            "download_asset_document",
            "assets",
            {
                "document_id": document.id,
                "asset_id": document.asset_id,
                "category": document.category,
                "esito": "denied",
                "motivo": "permission_denied",
            },
        )
        return render(request, "core/pages/forbidden.html", status=403)
    storage = document.file.storage if document.file else None
    file_name = document.file.name if document.file else ""
    if not storage or not file_name or not storage.exists(file_name):
        log_action(
            request,
            "download_asset_document",
            "assets",
            {
                "document_id": document.id,
                "asset_id": document.asset_id,
                "category": document.category,
                "esito": "not_found",
            },
        )
        return HttpResponse("Documento non trovato.", status=404)
    filename = document.original_name or Path(file_name).name
    log_action(
        request,
        "download_asset_document",
        "assets",
        {
            "document_id": document.id,
            "asset_id": document.asset_id,
            "category": document.category,
            "filename": filename,
            "esito": "success",
        },
    )
    # Stessa resa del QR: anteprima nel browser per i tipi che non possono
    # eseguire script (era il comportamento con l'URL /media/ diretto), allegato
    # per tutti gli altri.
    return _document_file_response(storage, file_name, filename)


@risposta_pubblica
def asset_document_qr_download(request: HttpRequest, public_qr_token: str, document_id: int):
    """Download di un documento asset tramite il token QR stampato sulla macchina.

    Il token e' la chiave d'accesso: i file NON sono raggiungibili via /media/
    (deny IIS su media/assets_documents). Il documento deve appartenere esattamente
    all'asset di quel token e stare in una cartella resa pubblica dal pannello QR
    (di base solo «Manuali», audit P3).
    """
    token = _clean_string(public_qr_token)
    if not token:
        raise Http404("Link non disponibile.")
    asset = Asset.objects.filter(public_qr_token=token, public_qr_enabled=True).first()
    if asset is None:
        raise Http404("Link non disponibile.")

    from ..services.asset_qr import contenuti_pubblici

    document = AssetDocument.objects.filter(
        pk=document_id, asset_id=asset.id, category__in=contenuti_pubblici(asset)[0]
    ).first()
    if document is None:
        # Documento inesistente o di un altro asset: stessa risposta, nessun oracolo.
        log_action(
            request,
            "download_asset_document_qr",
            "assets",
            {
                "document_id": document_id,
                "asset_id": asset.id,
                "asset_tag": asset.asset_tag,
                "qr_token_prefix": token[:8],
                "esito": "denied",
                "motivo": "document_not_in_asset",
            },
        )
        raise Http404("Documento non disponibile.")

    storage = document.file.storage if document.file else None
    file_name = document.file.name if document.file else ""
    if not storage or not file_name or not storage.exists(file_name):
        log_action(
            request,
            "download_asset_document_qr",
            "assets",
            {
                "document_id": document.id,
                "asset_id": asset.id,
                "asset_tag": asset.asset_tag,
                "qr_token_prefix": token[:8],
                "esito": "not_found",
            },
        )
        raise Http404("Documento non disponibile.")

    filename = document.original_name or Path(file_name).name
    log_action(
        request,
        "download_asset_document_qr",
        "assets",
        {
            "document_id": document.id,
            "asset_id": asset.id,
            "asset_tag": asset.asset_tag,
            "category": document.category,
            "filename": filename,
            "qr_token_prefix": token[:8],
            "esito": "success",
        },
    )
    return _document_file_response(storage, file_name, filename)


def _can_download_workorder_attachment(request: HttpRequest, attachment) -> bool:
    """Controllo per oggetto sugli allegati OdL, parallelo a ``_can_download_asset_document``.

    Un allegato si scarica se si vede l'OdL a cui appartiene; l'OdL deve avere un asset.
    """
    work_order = getattr(attachment, "work_order", None)
    if work_order is None:
        return False
    return _can_view_workorder(request, work_order)


@login_required
def workorder_attachment_download(request: HttpRequest, attachment_id: int):
    """Allegati OdL: serviti solo da qui (deny IIS su media/assets_workorders)."""
    attachment = get_object_or_404(
        WorkOrderAttachment.objects.select_related("work_order__asset"),
        pk=attachment_id,
    )
    if not _can_download_workorder_attachment(request, attachment):
        log_action(
            request,
            "download_workorder_attachment",
            "assets",
            {
                "attachment_id": attachment.id,
                "work_order_id": attachment.work_order_id,
                "asset_id": attachment.work_order.asset_id,
                "esito": "denied",
                "motivo": "permission_denied",
            },
        )
        return render(request, "core/pages/forbidden.html", status=403)
    storage = attachment.file.storage if attachment.file else None
    file_name = attachment.file.name if attachment.file else ""
    if not storage or not file_name or not storage.exists(file_name):
        log_action(
            request,
            "download_workorder_attachment",
            "assets",
            {
                "attachment_id": attachment.id,
                "work_order_id": attachment.work_order_id,
                "asset_id": attachment.work_order.asset_id,
                "esito": "not_found",
            },
        )
        return HttpResponse("Allegato non trovato.", status=404)
    filename = attachment.original_name or Path(file_name).name
    log_action(
        request,
        "download_workorder_attachment",
        "assets",
        {
            "attachment_id": attachment.id,
            "work_order_id": attachment.work_order_id,
            "asset_id": attachment.work_order.asset_id,
            "filename": filename,
            "esito": "success",
        },
    )
    return _document_file_response(storage, file_name, filename)


@login_required
def admin_deadline_attachment_download(request, attachment_id: int):
    attachment = get_object_or_404(
        AssetAdministrativeDeadlineCompletionAttachment.objects.select_related("completion__deadline__asset"),
        pk=attachment_id,
    )
    if not _can_admin_assets(request):
        log_action(
            request,
            "download_admin_deadline_attachment",
            "assets",
            {
                "attachment_id": attachment.id,
                "completion_id": attachment.completion_id,
                "deadline_id": attachment.completion.deadline_id,
                "asset_id": attachment.completion.deadline.asset_id,
                "esito": "denied",
                "motivo": "permission_denied",
            },
        )
        return render(request, "core/pages/forbidden.html", status=403)
    storage = attachment.file.storage
    if not attachment.file or not attachment.file.name or not storage.exists(attachment.file.name):
        log_action(
            request,
            "download_admin_deadline_attachment",
            "assets",
            {
                "attachment_id": attachment.id,
                "completion_id": attachment.completion_id,
                "deadline_id": attachment.completion.deadline_id,
                "asset_id": attachment.completion.deadline.asset_id,
                "esito": "not_found",
            },
        )
        return HttpResponse("Allegato non trovato.", status=404)
    filename = attachment.original_name or Path(attachment.file.name).name
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    log_action(
        request,
        "download_admin_deadline_attachment",
        "assets",
        {
            "attachment_id": attachment.id,
            "completion_id": attachment.completion_id,
            "deadline_id": attachment.completion.deadline_id,
            "asset_id": attachment.completion.deadline.asset_id,
            "filename": filename,
            "esito": "success",
        },
    )
    return FileResponse(
        storage.open(attachment.file.name, "rb"),
        as_attachment=True,
        filename=filename,
        content_type=content_type,
    )


@login_required
def asset_document_folder_zip(request, id: int, slug: str):
    """Tutti i file di una cartella documento dell'asset in un unico ZIP."""
    from django.utils.text import slugify

    from ..services.archivio_documenti import ZIP_MAX_BYTES, formatta_peso
    from ..services.documenti_asset import ZipTroppoGrande, zip_cartella

    asset = get_object_or_404(Asset, pk=id)
    if not _can_download_asset_document(request):
        return render(request, "core/pages/forbidden.html", status=403)
    try:
        contenuto, n = zip_cartella(asset, slug)
    except ZipTroppoGrande as exc:
        messages.error(
            request,
            f"La cartella pesa {formatta_peso(exc.peso)}: lo ZIP si prepara fino a {formatta_peso(ZIP_MAX_BYTES)}. "
            "Scarica le sottocartelle o i file uno per uno.",
        )
        return redirect("assets:asset_view", id=asset.id)
    if not n:
        contenuto.close()
        return HttpResponse("Nessun file in questa cartella.", status=404)
    log_action(
        request,
        "download_asset_document_zip",
        "assets",
        {"asset_id": asset.id, "category": slug, "file": n, "esito": "success"},
    )
    nome = f"{slugify(asset.name)[:60] or 'asset'}-{slug}.zip"
    response = FileResponse(contenuto, as_attachment=True, filename=nome, content_type="application/zip")
    response["X-Content-Type-Options"] = "nosniff"
    return response
