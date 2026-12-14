"""Recruiting · diario, allegati/mail e Registro L.68/99 con il quadro d'obbligo.

Permessi:
- diario e allegati del candidato: Recruiting Visualizza (lettura) / Gestisci
  (scrittura); se la scheda è di una categoria protetta serve anche
  ``anagrafica.recruiting.l68`` (``views_recruiting.puo_vedere_diario``);
- Registro, quadro d'obbligo e i suoi allegati: ``anagrafica.recruiting.l68``
  (più Gestisci per scrivere).
Ogni consultazione/scaricamento/scrittura finisce nell'audit.
"""
from __future__ import annotations

import logging
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms_recruiting import ObbligoL68Form
from .models_recruiting import Candidato, ObbligoL68Anno, RecruitingAllegato, RecruitingEvento
from .services import recruiting_l68 as l68_service
from .views_recruiting import (
    _audit,
    _can_manage_recruiting,
    _can_view_recruiting,
    _denied,
    can_l68,
    puo_vedere_diario,
)

logger = logging.getLogger(__name__)


def _data_post(request, nome: str = "data") -> date | None:
    grezzo = (request.POST.get(nome) or "").strip()
    if not grezzo:
        return None
    try:
        return date.fromisoformat(grezzo)
    except ValueError:
        return None


def _url_ritorno(candidato: Candidato | None, obbligo: ObbligoL68Anno | None, ancora: str) -> str:
    if candidato is not None:
        return reverse("anagrafica:recruiting_detail", args=[candidato.pk]) + f"#{ancora}"
    return reverse("anagrafica:recruiting_l68") + f"?anno={obbligo.anno}#{ancora}"


def _puo_scrivere(request, candidato: Candidato | None) -> bool:
    if not _can_manage_recruiting(request):
        return False
    if candidato is None:  # quadro d'obbligo
        return can_l68(request)
    # Diario e documenti restano aperti anche a iter chiuso: sono annotazioni e
    # carte che arrivano dopo (PEC di chiusura, nulla osta), non decisioni.
    return puo_vedere_diario(request, candidato)


def _puo_leggere(request, candidato: Candidato | None) -> bool:
    if candidato is None:
        return can_l68(request)
    return _can_view_recruiting(request) and puo_vedere_diario(request, candidato)


def _carica(request, *, candidato=None, obbligo=None):
    files = request.FILES.getlist("file")
    tipo = (request.POST.get("tipo") or "").strip()
    descrizione = (request.POST.get("descrizione") or "").strip()
    caricati, errori = 0, []
    for uploaded in files[:20]:
        try:
            l68_service.salva_allegato(
                uploaded, candidato=candidato, obbligo=obbligo, tipo=tipo,
                descrizione=descrizione, user=request.user,
            )
            caricati += 1
        except l68_service.UploadMimeValidationError as exc:
            errori.append(str(exc))
        except Exception:
            logger.exception("Caricamento allegato recruiting fallito")
            errori.append(f"{getattr(uploaded, 'name', 'File')}: errore durante il salvataggio.")
    if not files:
        messages.error(request, "Scegli o trascina almeno un file.")
    if caricati:
        _audit(request, "RECRUITING_ALLEGATO_CARICATO", {
            "candidato_id": getattr(candidato, "pk", None), "obbligo_anno": getattr(obbligo, "anno", None),
            "n_file": caricati,
        })
        messages.success(request, f"{caricati} file caricati." if caricati > 1 else "File caricato.")
    for errore in errori:
        messages.error(request, errore)
    return redirect(_url_ritorno(candidato, obbligo, "rcr-documenti"))


def _aggiungi_evento(request, *, candidato=None, obbligo=None):
    try:
        l68_service.aggiungi_evento(
            testo=request.POST.get("testo") or "", data=_data_post(request),
            tipo=(request.POST.get("tipo") or "").strip(), candidato=candidato, obbligo=obbligo,
            user=request.user,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        _audit(request, "RECRUITING_DIARIO_VOCE", {
            "candidato_id": getattr(candidato, "pk", None), "obbligo_anno": getattr(obbligo, "anno", None),
        })
        messages.success(request, "Voce aggiunta al diario.")
    return redirect(_url_ritorno(candidato, obbligo, "rcr-diario"))


# ---------------------------------------------------------------------------
# Diario e allegati del candidato
# ---------------------------------------------------------------------------

@login_required
@require_POST
def recruiting_allegato_carica(request, candidato_id: int):
    candidato = get_object_or_404(Candidato, pk=candidato_id)
    if not _puo_scrivere(request, candidato):
        return _denied(request, "caricare documenti su questa scheda")
    return _carica(request, candidato=candidato)


@login_required
@require_POST
def recruiting_evento_aggiungi(request, candidato_id: int):
    candidato = get_object_or_404(Candidato, pk=candidato_id)
    if not _puo_scrivere(request, candidato):
        return _denied(request, "scrivere nel diario di questa scheda")
    return _aggiungi_evento(request, candidato=candidato)


@login_required
def recruiting_allegato_scarica(request, allegato_id: int):
    allegato = get_object_or_404(RecruitingAllegato.objects.select_related("candidato"), pk=allegato_id)
    if not _puo_leggere(request, allegato.candidato):
        return _denied(request, "scaricare questo documento")
    _audit(request, "RECRUITING_ALLEGATO_SCARICATO", {
        "allegato_id": allegato.pk, "candidato_id": allegato.candidato_id, "obbligo_id": allegato.obbligo_id,
    })
    try:
        fh = allegato.file.open("rb")
    except (FileNotFoundError, ValueError):
        return HttpResponse("File non trovato sul server.", status=404)
    return FileResponse(fh, as_attachment=True, filename=allegato.nome_originale or f"allegato_{allegato.pk}")


@login_required
@require_POST
def recruiting_allegato_elimina(request, allegato_id: int):
    allegato = get_object_or_404(RecruitingAllegato.objects.select_related("candidato", "obbligo"), pk=allegato_id)
    candidato, obbligo = allegato.candidato, allegato.obbligo
    if not _puo_scrivere(request, candidato):
        return _denied(request, "eliminare questo documento")
    _audit(request, "RECRUITING_ALLEGATO_ELIMINATO", {
        "allegato_id": allegato.pk, "candidato_id": allegato.candidato_id, "obbligo_id": allegato.obbligo_id,
        "nome": allegato.nome_originale,
    })
    l68_service.elimina_allegato(allegato)
    messages.success(request, "Documento eliminato. Le voci di diario collegate restano.")
    return redirect(_url_ritorno(candidato, obbligo, "rcr-documenti"))


@login_required
@require_POST
def recruiting_evento_elimina(request, evento_id: int):
    evento = get_object_or_404(RecruitingEvento.objects.select_related("candidato", "obbligo"), pk=evento_id)
    candidato, obbligo = evento.candidato, evento.obbligo
    if not _puo_scrivere(request, candidato):
        return _denied(request, "modificare questo diario")
    _audit(request, "RECRUITING_DIARIO_VOCE_ELIMINATA", {
        "evento_id": evento.pk, "candidato_id": evento.candidato_id, "obbligo_id": evento.obbligo_id,
    })
    evento.delete()
    messages.success(request, "Voce eliminata dal diario.")
    return redirect(_url_ritorno(candidato, obbligo, "rcr-diario"))


# ---------------------------------------------------------------------------
# Registro L.68/99 e quadro d'obbligo
# ---------------------------------------------------------------------------

def _anno_richiesto(request) -> int:
    grezzo = (request.GET.get("anno") or request.POST.get("anno") or "").strip()
    return int(grezzo) if grezzo.isdigit() and 2000 <= int(grezzo) <= 2100 else timezone.localdate().year


def righe_registro(anno: int | None) -> list[dict]:
    """Le colonne del registro Excel, una riga per candidato (stessa fonte di pagina ed export).

    Il n. progressivo segue l'ordine di arrivo (1 = il più vecchio); le righe escono
    dalla più recente alla più lontana, quelle senza date in fondo.
    """
    import datetime as _dt

    righe = []
    candidati = list(l68_service.candidati_registro(anno).prefetch_related("eventi"))
    candidati.sort(key=lambda c: (l68_service.data_registro(c) or _dt.date.min,))
    for indice, c in enumerate(candidati, start=1):
        eventi = sorted(c.eventi.all(), key=lambda e: (e.data, e.id))
        righe.append({
            "candidato": c,
            "rif": indice,
            "valutazione": c.data_valutazione_cv,
            "colloquio": c.data_primo_colloquio,
            "provenienza": c.canale_dettaglio or c.get_canale_provenienza_display(),
            "nominativo": c.etichetta,
            "mansione": c.mansione_cercata,
            "categoria": c.get_categoria_protetta_display(),
            "invalidita": c.invalidita_percentuale,
            "offerta": c.l68_offerta_rif,
            "nulla_osta": c.l68_nulla_osta_rilasciato_il or c.l68_nulla_osta_richiesto_il,
            "nulla_osta_rilasciato": bool(c.l68_nulla_osta_rilasciato_il),
            "ultimo": eventi[-1] if eventi else None,
            "n_eventi": len(eventi),
            "feedback": "\n".join(f"{e.data:%d.%m.%Y}: {e.testo}" for e in eventi),
            "assunzione": c.data_assunzione if c.stato == Candidato.STATO_ASSUNTO or c.data_assunzione else None,
            "stato": c.get_stato_display(),
        })
    righe.reverse()
    return righe


@login_required
def recruiting_l68(request):
    """Registro L.68/99 dell'anno + quadro dell'obbligo con diario e documenti."""
    if not can_l68(request):
        return _denied(request, "consultare il Registro L.68/99")

    anno = _anno_richiesto(request)
    obbligo = ObbligoL68Anno.objects.filter(anno=anno).first()
    righe = righe_registro(anno)
    from core.audit import log_consultazione

    log_consultazione(request, "RECRUITING_REGISTRO_L68_VISUALIZZATO", "anagrafica",
                      {"anno": anno, "righe": len(righe)}, chiave=f"registro_l68:{anno}")
    return render(request, "anagrafica/pages/recruiting_l68.html", {
        "anno": anno,
        "anni": l68_service.anni_registro(),
        "righe": righe,
        "obbligo": obbligo,
        "obbligo_form": ObbligoL68Form(instance=obbligo),
        "eventi": list(obbligo.eventi.select_related("allegato")) if obbligo else [],
        "allegati": list(obbligo.allegati.all()) if obbligo else [],
        "n_assunti": sum(1 for r in righe if r["assunzione"]),
        "n_nulla_osta_attesa": sum(
            1 for r in righe if r["candidato"].l68_nulla_osta_richiesto_il and not r["nulla_osta_rilasciato"]
        ),
        "evento_tipi": RecruitingEvento.TIPO_CHOICES,
        "allegato_tipi": RecruitingAllegato.TIPO_CHOICES,
        "oggi": timezone.localdate(),
        "can_manage": _can_manage_recruiting(request),
        "can_l68": True,
    })


def _obbligo_per_scrivere(request, anno: int) -> ObbligoL68Anno:
    obbligo, _ = ObbligoL68Anno.objects.get_or_create(anno=anno, defaults={"updated_by": request.user})
    return obbligo


@login_required
@require_POST
def recruiting_l68_obbligo(request, anno: int):
    if not (can_l68(request) and _can_manage_recruiting(request)):
        return _denied(request, "modificare il quadro dell'obbligo L.68/99")
    obbligo = ObbligoL68Anno.objects.filter(anno=anno).first() or ObbligoL68Anno(anno=anno)
    form = ObbligoL68Form(request.POST, instance=obbligo)
    if form.is_valid():
        obbligo = form.save(commit=False)
        obbligo.updated_by = request.user
        obbligo.save()
        _audit(request, "RECRUITING_OBBLIGO_L68_SALVATO", {"anno": anno})
        messages.success(request, f"Quadro dell'obbligo {anno} salvato.")
    else:
        for errori in form.errors.values():
            for errore in errori:
                messages.error(request, errore)
    return redirect(reverse("anagrafica:recruiting_l68") + f"?anno={anno}")


@login_required
@require_POST
def recruiting_l68_allegato_carica(request, anno: int):
    if not (can_l68(request) and _can_manage_recruiting(request)):
        return _denied(request, "caricare documenti del quadro L.68/99")
    return _carica(request, obbligo=_obbligo_per_scrivere(request, anno))


@login_required
@require_POST
def recruiting_l68_evento_aggiungi(request, anno: int):
    if not (can_l68(request) and _can_manage_recruiting(request)):
        return _denied(request, "scrivere nel diario del quadro L.68/99")
    return _aggiungi_evento(request, obbligo=_obbligo_per_scrivere(request, anno))
