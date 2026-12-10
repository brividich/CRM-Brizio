"""Impostazioni › «Titoli di studio»: elenco unico dei titoli e abbinamento dei testi di oggi (n.60).

Solo amministratori dell'anagrafica. La pagina è la prova a secco (nessuna scrittura alla
lettura): quanti titoli si abbinano con certezza, quali restano da sistemare a mano. Ogni
scrittura in blocco salva prima una foto (``TitoliStudioFoto``) che si ripristina con un clic.
"""
from __future__ import annotations

import io
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from core import naming
from core.legacy_anagrafica import fetch_anagrafica_rows
from core.permessi.impostazioni import impostazioni_o

from .models import DipendenteAnagraficaCivile, TitoliStudioFoto, TitoloStudio
from .services import titoli_studio_catalogo as cat
from .views import _helpers

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _admin(request) -> bool:
    return bool(impostazioni_o(request, "anagrafica", _helpers._is_anagrafica_admin))


def _utente(request) -> str:
    return getattr(request.user, "get_username", lambda: "")() or ""


def _audit(request, azione: str, dettaglio: dict) -> None:
    _helpers._audit_safe(request, azione, "anagrafica", dettaglio)


@login_required
def titoli_studio(request):
    if not _admin(request):
        return HttpResponseForbidden("Solo gli amministratori dell'anagrafica gestiscono l'elenco dei titoli di studio.")
    if request.method == "POST":
        return _azione(request)

    analisi = cat.analizza()
    if request.GET.get("format") == "xlsx":
        return _xlsx(analisi)
    nomi = _nomi([r.civile.legacy_anagrafica_id for r in analisi.dubbi + analisi.certi])
    for r in analisi.dubbi + analisi.certi:
        r.nome = nomi.get(r.civile.legacy_anagrafica_id, f"#{r.civile.legacy_anagrafica_id}")
    analisi.dubbi.sort(key=lambda r: r.nome.casefold())
    conteggi = dict(DipendenteAnagraficaCivile.objects.filter(titolo_studio_voce__isnull=False)
                    .values_list("titolo_studio_voce").annotate(n=Count("pk")))
    gruppi_tutti = cat.voci_raggruppate(solo_attive=False)
    for _et, voci in gruppi_tutti:
        for v in voci:
            v.n_persone = conteggi.get(v.pk, 0)
            v.compila = json.dumps({"voce": v.pk, "indirizzo": v.indirizzo, "sinonimi": v.sinonimi,
                                    "attivo": "1" if v.attivo else "0", "nome": str(v)})
    return render(request, "anagrafica/pages/titoli_studio.html", {
        "analisi": analisi,
        "gruppi": gruppi_tutti,
        "gruppi_attivi": cat.voci_raggruppate(),
        "livelli": DipendenteAnagraficaCivile.TITOLO_CHOICES,
        "foto": list(TitoliStudioFoto.objects.all()[:10]),
        "n_voci": sum(len(v) for _e, v in gruppi_tutti),
    })


def _nomi(ids) -> dict[int, str]:
    ids = sorted({int(i) for i in ids if i})
    if not ids:
        return {}
    return {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{r['id']}"
            for r in fetch_anagrafica_rows(ids=ids)}


def _azione(request):
    azione = request.POST.get("azione", "")
    torna = redirect("anagrafica:titoli_studio")
    if azione == "abbina_certi":
        n, foto = cat.esegui_certi(_utente(request))
        if n:
            _audit(request, "titoli_studio_abbina_certi", {"n": n, "foto": foto.pk})
            messages.success(request, f"Abbinati {n} titoli certi. Foto di prima salvata: si ripristina da «Foto».")
        else:
            messages.info(request, "Nessun titolo da abbinare con certezza.")
    elif azione == "assegna":
        scelte = {}
        for chiave, valore in request.POST.items():
            if chiave.startswith("voce_") and chiave[5:].isdigit() and str(valore).isdigit():
                scelte[int(chiave[5:])] = int(valore)
        n, foto = cat.assegna(scelte, _utente(request))
        if n:
            _audit(request, "titoli_studio_assegna", {"n": n, "foto": foto.pk})
            messages.success(request, f"Salvate {n} scelte. Foto di prima salvata.")
        else:
            messages.info(request, "Nessuna scelta da salvare: scegli una voce nelle righe da sistemare.")
    elif azione == "ripristina":
        foto = get_object_or_404(TitoliStudioFoto, pk=request.POST.get("foto") or 0)
        n = cat.ripristina(foto)
        _audit(request, "titoli_studio_ripristina", {"foto": foto.pk, "n": n})
        messages.success(request, f"Ripristinati {n} titoli com'erano il {foto.creata_il:%d/%m/%Y %H:%M}.")
    elif azione == "nuova":
        livello = request.POST.get("livello", "")
        indirizzo = " ".join((request.POST.get("indirizzo") or "").split())[:150]
        if livello not in dict(DipendenteAnagraficaCivile.TITOLO_CHOICES):
            messages.error(request, "Scegli il livello.")
            return torna
        doppia = cat.trova_esatto(livello, indirizzo) or TitoloStudio.objects.filter(
            livello=livello, indirizzo__iexact=indirizzo).first()
        if doppia is not None:
            messages.warning(request, f"C'è già: «{doppia}». Nessuna voce nuova (l'elenco non ha doppioni).")
            return torna
        voce = TitoloStudio.objects.create(livello=livello, indirizzo=indirizzo)
        _audit(request, "titoli_studio_voce_nuova", {"voce": voce.pk})
        messages.success(request, f"Aggiunta «{voce}».")
    elif azione == "modifica":
        voce = get_object_or_404(TitoloStudio, pk=request.POST.get("voce") or 0)
        indirizzo = " ".join((request.POST.get("indirizzo") or "").split())[:150]
        altra = TitoloStudio.objects.filter(livello=voce.livello, indirizzo__iexact=indirizzo).exclude(pk=voce.pk).first()
        if altra is not None:
            messages.warning(request, f"C'è già «{altra}»: per toglierne una usa «Unisci a».")
            return torna
        voce.indirizzo = indirizzo
        voce.sinonimi = "\n".join(s.strip() for s in (request.POST.get("sinonimi") or "").splitlines() if s.strip())
        voce.attivo = request.POST.get("attivo") == "1"
        voce.save()
        # Chi ha questa voce prende il nuovo nome (livello e indirizzo seguono la voce).
        DipendenteAnagraficaCivile.objects.filter(titolo_studio_voce=voce).update(titolo_studio_dettaglio=voce.indirizzo)
        _audit(request, "titoli_studio_voce_modifica", {"voce": voce.pk})
        messages.success(request, f"Salvata «{voce}».")
    elif azione == "unisci":
        doppione = get_object_or_404(TitoloStudio, pk=request.POST.get("voce") or 0)
        resta = get_object_or_404(TitoloStudio, pk=request.POST.get("resta") or 0, attivo=True)
        if doppione.pk == resta.pk:
            messages.error(request, "Scegli un'altra voce.")
            return torna
        n = cat.unisci(doppione, resta)
        _audit(request, "titoli_studio_unisci", {"doppione": doppione.pk, "resta": resta.pk, "n": n})
        messages.success(request, f"«{doppione}» unita a «{resta}»: {n} persone spostate, la voce doppia è disattivata.")
    return torna


def _xlsx(analisi) -> HttpResponse:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    nomi = _nomi([r.civile.legacy_anagrafica_id for r in analisi.dubbi + analisi.certi])
    wb = Workbook()
    ws = wb.active
    ws.title = "Da sistemare"
    ws.append(["Persona", "Scritto oggi", "Perché", "Proposta"])
    for r in analisi.dubbi:
        ws.append([nomi.get(r.civile.legacy_anagrafica_id, ""), r.testo, r.motivo, str(r.proposta or "")])
    ws2 = wb.create_sheet("Certi")
    ws2.append(["Persona", "Scritto oggi", "Voce dell'elenco"])
    for r in analisi.certi:
        ws2.append([nomi.get(r.civile.legacy_anagrafica_id, ""), r.testo, str(r.voce)])
    ws3 = wb.create_sheet("Riepilogo")
    for riga in (("Abbinati con certezza (da fare)", len(analisi.certi)), ("Da sistemare a mano", len(analisi.dubbi)),
                 ("Già collegati all'elenco", analisi.gia_abbinati), ("Senza titolo", analisi.senza_titolo)):
        ws3.append(list(riga))
    for foglio in (ws, ws2):
        for c in foglio[1]:
            c.font = Font(bold=True)
        for col, larghezza in zip("ABCD", (32, 50, 60, 50)):
            foglio.column_dimensions[col].width = larghezza
    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type=XLSX)
    resp["Content-Disposition"] = 'attachment; filename="titoli_studio_prova.xlsx"'
    return resp
