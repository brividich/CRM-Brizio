"""Documenti PDF del fascicolo di un audit, interno (1P) o esterno (2P/3P)."""
from __future__ import annotations

import hashlib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action
from core.upload_mime import safe_filename

from .acl_bootstrap import PERM_AUDIT_APPROVA, PERM_AUDIT_EDIT, PERM_AUDIT_ESEGUI, PERM_AUDIT_VIEW
from .models import Audit, AuditDocumento, AuditEsterno
from .views import MODULE, _has_perm, _nega


def documenti_attivi(audit):
    return audit.documenti.filter(rimosso_il__isnull=True).select_related("caricato_da")


def puo_vedere(request, audit) -> bool:
    """Esterni: chi consulta gli audit. Interni: come le evidenze, serve un ruolo sull'audit."""
    if isinstance(audit, AuditEsterno):
        from .esterni_views import puo_consultare

        return puo_consultare(request, audit)
    if not _has_perm(request, PERM_AUDIT_VIEW):
        return False
    return bool(request.user.is_superuser or _has_perm(request, PERM_AUDIT_EDIT)
                or _has_perm(request, PERM_AUDIT_APPROVA) or audit.utente_e_auditor(request.user))


def puo_gestire(request, audit) -> bool:
    if isinstance(audit, AuditEsterno):
        from .esterni_views import puo_documenti

        return audit.stato != AuditEsterno.STATO_CHIUSO and puo_documenti(request, audit)
    if audit.stato in (Audit.STATO_CHIUSO, Audit.STATO_ANNULLATO):
        return False
    return _has_perm(request, PERM_AUDIT_EDIT) or bool(
        _has_perm(request, PERM_AUDIT_ESEGUI) and audit.utente_e_auditor(request.user))


def _audit(origine: str, pk: int, *, blocca: bool = False):
    modello = AuditEsterno if origine == "esterno" else Audit
    return get_object_or_404(modello.objects.select_for_update() if blocca else modello, pk=pk)


def _torna(audit):
    nome = "esterni_audit" if isinstance(audit, AuditEsterno) else "audit_dettaglio"
    return redirect(reverse(f"sistema_gestione:{nome}", args=[audit.pk]) + "#fascicolo")


@login_required
@require_POST
@transaction.atomic
def carica(request, pk: int, origine: str):
    from .esterni_forms import DocumentoAuditForm

    audit = _audit(origine, pk, blocca=True)
    if not puo_gestire(request, audit):
        return _nega(request, "Non puoi caricare documenti in questo audit.")
    form = DocumentoAuditForm(request.POST, request.FILES)
    if not form.is_valid():
        for errori in form.errors.values():
            for e in errori:
                messages.error(request, e)
        return _torna(audit)
    caricato = form.cleaned_data["file"]
    digest = hashlib.sha256()
    for blocco in caricato.chunks():
        digest.update(blocco)
    caricato.seek(0)
    impronta = digest.hexdigest()
    if documenti_attivi(audit).filter(sha256=impronta).exists():
        messages.info(request, "Questo documento è già nel fascicolo.")
        return _torna(audit)
    nome = safe_filename(caricato.name)[:200]
    documento = AuditDocumento(tipo=form.cleaned_data["tipo"], nome=nome, sha256=impronta, dimensione=caricato.size,
                               caricato_da=request.user,
                               **{"audit_esterno" if origine == "esterno" else "audit": audit})
    documento.file.save(f"{impronta[:16]}.pdf", caricato, save=False)
    try:
        documento.save()
    except Exception:
        documento.file.delete(save=False)
        raise
    log_action(request, "audit_documento_caricato", MODULE,
               {"documento": documento.pk, "tipo": documento.tipo, "sha256": impronta}, oggetto=audit)
    messages.success(request, f"{documento.get_tipo_display()} caricato nel fascicolo.")
    return _torna(audit)


def _documento(audit, documento_pk: int):
    return get_object_or_404(documenti_attivi(audit), pk=documento_pk)


@login_required
def scarica(request, pk: int, documento_pk: int, origine: str):
    audit = _audit(origine, pk)
    if not puo_vedere(request, audit):
        return _nega(request, "Non puoi consultare i documenti di questo audit.")
    documento = _documento(audit, documento_pk)
    try:
        fh = documento.file.open("rb")
    except FileNotFoundError as exc:
        raise Http404("File non trovato") from exc
    log_action(request, "audit_documento_scaricato", MODULE, {"documento": documento.pk}, oggetto=audit)
    risposta = FileResponse(fh, as_attachment=True, filename=documento.nome, content_type="application/pdf")
    risposta["X-Content-Type-Options"] = "nosniff"
    return risposta


@login_required
@require_POST
@transaction.atomic
def rimuovi(request, pk: int, documento_pk: int, origine: str):
    """Toglie il documento dal fascicolo: la riga e il file restano in archivio."""
    audit = _audit(origine, pk, blocca=True)
    if not puo_gestire(request, audit):
        return _nega(request, "Non puoi togliere documenti da questo audit.")
    documento = _documento(audit, documento_pk)
    documento.rimosso_il = timezone.now()
    documento.rimosso_da = request.user
    documento.save(update_fields=["rimosso_il", "rimosso_da"])
    log_action(request, "audit_documento_rimosso", MODULE,
               {"documento": documento.pk, "sha256": documento.sha256}, oggetto=audit)
    messages.success(request, "Documento tolto dal fascicolo.")
    return _torna(audit)
