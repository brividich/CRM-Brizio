"""Ripristino delle foto dei dati formazione dalle pagine Corsi doppi e Integrità dati.

Si può ripristinare qualsiasi foto, una parte di un giro o un giro intero. Se una foto più
recente tocca le stesse righe, la pagina chiede conferma mostrando quali foto si
ripristinano in più (``formazione_foto.chiusura``).
"""
from __future__ import annotations

from django.contrib import messages
from django.shortcuts import redirect

from .services import formazione_foto as ff
from .views import _audit_formazione


def _interi(valori) -> list[int]:
    out = []
    for v in valori:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out


def azione_ripristino(request, ritorno: str, tipo: str):
    """Gestisce i POST «foto_ripristina» / «foto_conferma». ``None`` se il POST è un altro."""
    from .models_formazione import TrainingSnapshot

    azione = request.POST.get("azione", "")
    if azione not in ("foto_ripristina", "foto_conferma"):
        return None
    tipi = [tipo] if isinstance(tipo, str) else list(tipo)
    base = ritorno.split("#", 1)[0]
    sep = "&" if "?" in base else "?"
    ids = _interi(request.POST.getlist("foto"))
    if request.POST.get("tutto") and request.POST.get("giro"):
        ids = list(TrainingSnapshot.objects.filter(tipo__in=tipi, giro=request.POST["giro"], ripristinato_il__isnull=True)
                   .values_list("pk", flat=True))
    ids = list(TrainingSnapshot.objects.filter(tipo__in=tipi, pk__in=ids, ripristinato_il__isnull=True)
               .values_list("pk", flat=True))
    if not ids:
        messages.info(request, "Scegli almeno una foto non ancora ripristinata.")
        return redirect(base + "#foto")
    catena = ff.chiusura(ids)
    if azione == "foto_ripristina" and {f.pk for f in catena} != set(ids):
        return redirect(f"{base}{sep}ripristino={','.join(str(f.pk) for f in catena)}#foto")
    esito = ff.ripristina([f.pk for f in catena], user=request.user)
    _audit_formazione(request, "formazione_ripristina_foto", {"tipo": ",".join(tipi), **esito})
    messages.success(request, f"Ripristinate {esito['foto']} foto: {esito['righe']} righe riscritte com'erano, "
                              f"scadenze ricalcolate per {esito['persone']} persone.")
    return redirect(base + "#foto")


def contesto_foto(request, tipo: str) -> dict:
    """Giri di foto del tipo e, se richiesta, la conferma con le foto in più da ripristinare."""
    conferma = []
    scelte = _interi((request.GET.get("ripristino") or "").split(","))
    if scelte:
        conferma = ff.chiusura(scelte)
    giri = ff.giri(tipo)
    ids = {int(x) for g in giri for f in g["foto"] for x in (f.persone or "").split(",") if x.strip().isdigit()
           and not f.corso_doppio_id}
    nomi = {}
    if ids:
        from .exports_hr import _nomi_legacy

        try:
            nomi = _nomi_legacy(ids)
        except Exception:
            nomi = {}
    for g in giri:
        for f in g["foto"]:
            f.persona_nome = ""
            if not f.corso_doppio_id and f.persone and f.persone.isdigit():
                f.persona_nome = nomi.get(int(f.persone)) or f"#{f.persone}"
    return {"foto_giri": giri, "foto_conferma": conferma, "foto_tipo": tipo}
