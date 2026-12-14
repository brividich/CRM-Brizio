"""«Attestati sicurezza» (Salute e sicurezza › Formazione 45001).

Elenco unico degli attestati dei corsi di sicurezza, per persona e corso, con scadenza e file
archiviato; ZIP dei file filtrati per gli audit. Servizio: ``services.attestati_sicurezza``.
Vedere elenco, file e ZIP: permesso di vista della formazione (come l'attestato generato dal
portale e il cruscotto sicurezza).
"""
from __future__ import annotations

import io
import logging
import re
import zipfile

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

PER_PAGINA = 100
MAX_ZIP = 500


def _h():
    from .views import _helpers

    return _helpers


@login_required
def attestati_sicurezza(request):
    from .services import attestati_sicurezza as svc

    if not _h()._can_view_formazione(request):
        messages.error(request, "Non hai i permessi per vedere gli attestati.")
        return redirect("anagrafica:index")
    filtri = svc.Filtri.da_request(request)
    tutte = svc.righe(svc.Filtri(ex=filtri.ex))
    righe = svc.righe(filtri)
    conteggi = {k: 0 for k, _ in svc.STATI}
    for r in righe:
        conteggi[r["stato"]] += 1
    # «Senza attestato» = completamento senza file; i corsi mancanti non hanno completamento.
    n_senza = sum(1 for r in righe if r["record_id"] and not r["doc_id"])
    pagina = Paginator(righe, PER_PAGINA).get_page(request.GET.get("p"))
    query = request.GET.copy()
    query.pop("p", None)
    return render(request, "anagrafica/pages/sicurezza_attestati.html", {
        "page_title": "Attestati sicurezza",
        "pagina": pagina,
        "n_righe": len(righe),
        "n_con_file": sum(1 for r in righe if r["doc_id"]),
        "n_senza": n_senza,
        "conteggi": [(k, v, conteggi[k]) for k, v in svc.STATI],
        "filtri": filtri,
        "corsi": list(svc.corsi_sicurezza().values("id", "codice", "titolo")),
        "reparti": svc.reparti(tutte),
        "criterio": svc.CRITERIO,
        "query": query.urlencode(),
        "max_zip": MAX_ZIP,
    })


def _nome_file(testo: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", testo).strip()[:120] or "attestato"


@login_required
def attestati_sicurezza_zip(request):
    """ZIP dei file degli attestati filtrati (massimo :data:`MAX_ZIP`), per gli audit."""
    from .models import DocumentoDipendente
    from .services import attestati_sicurezza as svc

    h = _h()
    if not h._can_view_formazione(request):
        return HttpResponse(status=403)
    torna = reverse("anagrafica:sicurezza_attestati") + (f"?{request.GET.urlencode()}" if request.GET else "")
    righe = [r for r in svc.righe(svc.Filtri.da_request(request)) if r["doc_id"]][:MAX_ZIP]
    if not righe:
        messages.info(request, "Nessun attestato con file tra le righe filtrate.")
        return redirect(torna)
    docs = DocumentoDipendente.objects.select_related("cartella").in_bulk([r["doc_id"] for r in righe])
    riservati = h._can_view_documenti_riservati(request)
    buf = io.BytesIO()
    ok = saltati = 0
    usati: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for r in righe:
            doc = docs.get(r["doc_id"])
            if doc is None or not doc.file or (doc.cartella_id and doc.cartella.solo_admin and not riservati):
                saltati += 1
                continue
            try:
                with doc.file.open("rb") as fh:
                    dati = fh.read()
            except (OSError, ValueError):
                saltati += 1
                logger.warning("ZIP attestati sicurezza: file del documento %s non leggibile", doc.pk)
                continue
            est = (doc.nome_originale or "").rsplit(".", 1)[-1].lower() if "." in (doc.nome_originale or "") else "pdf"
            base = f"{_nome_file(r['corso'])}/{_nome_file(r['nome'] + '_' + r['data'].strftime('%Y-%m-%d'))}"
            nome, i = f"{base}.{est[:5]}", 2
            while nome in usati:
                nome, i = f"{base}_{i}.{est[:5]}", i + 1
            usati.add(nome)
            zf.writestr(nome, dati)
            ok += 1
    if not ok:
        messages.error(request, "Nessun file degli attestati filtrati è leggibile.")
        return redirect(torna)
    h._audit_safe(request, "sicurezza_attestati_zip", "formazione", {"file": ok, "saltati": saltati,
                                                                      "filtri": request.GET.urlencode()[:500]})
    risposta = HttpResponse(buf.getvalue(), content_type="application/zip")
    risposta["Content-Disposition"] = f'attachment; filename="attestati_sicurezza_{timezone.localdate():%Y%m%d}.zip"'
    return risposta


@login_required
def attestato_file(request, record_id: int):
    """Il file dell'attestato archiviato per un completamento (permesso di vista della formazione)."""
    from core.download_security import harden_sniffed_response, read_head

    from .models_formazione import TrainingCertificate

    h = _h()
    if not h._can_view_formazione(request):
        return HttpResponse(status=403)
    cert = get_object_or_404(TrainingCertificate.objects.select_related("file_attestato", "file_attestato__cartella"),
                             record_id=record_id)
    doc = cert.file_attestato
    if doc is None or not doc.file:
        return HttpResponse("Attestato non archiviato.", status=404)
    if doc.cartella_id and doc.cartella.solo_admin and not h._can_view_documenti_riservati(request):
        return HttpResponse(status=403)
    try:
        from core.audit import log_action

        log_action(request, "ATTESTATO_FORMAZIONE_FILE", "anagrafica",
                   f"Apertura attestato del completamento #{record_id} (documento #{doc.pk})", oggetto=doc)
    except Exception:  # noqa: BLE001
        logger.warning("Audit ATTESTATO_FORMAZIONE_FILE fallito", exc_info=True)
    try:
        fh = doc.file.open("rb")
    except FileNotFoundError:
        return HttpResponse("File non trovato sul server.", status=404)
    nome = doc.nome_originale or f"attestato_{record_id}.pdf"
    head = read_head(fh)
    return harden_sniffed_response(FileResponse(fh, as_attachment=False, filename=nome), nome, head)
