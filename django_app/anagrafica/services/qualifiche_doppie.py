"""Qualifiche doppie: la stessa persona con due (o più) qualifiche dello stesso tipo.

Nascono da import ripetuti (nessun vincolo di unicità). Con la **stessa data di
conseguimento** sono copie: si tiene la più completa, le si passano i dati che
mancano (numero, ente, livello, documento, completamento, sessione, scadenza,
verifica, note) e si tolgono le altre. Con **date diverse** possono essere due
conseguimenti veri: restano, elencati da controllare a mano.

Prima di togliere qualcosa si salva una foto delle righe (``TrainingSnapshot``):
resta come traccia, non si ripristina con un clic.
"""
from __future__ import annotations

from collections import defaultdict

from django.db import transaction
from django.db.models import Count

TIPO_FOTO = "UNISCI_QUALIFICHE_DOPPIE"
_CAMPI_VUOTI = ("numero", "ente", "livello", "documento_nome_originale")
_FK_VUOTE = ("record_formazione", "sessione")


def _gruppi():
    from anagrafica.models import DipendenteQualifica

    chiavi = (DipendenteQualifica.objects.values("legacy_anagrafica_id", "tipo_id")
              .annotate(n=Count("id")).filter(n__gt=1).values_list("legacy_anagrafica_id", "tipo_id"))
    chiavi = set(chiavi)
    if not chiavi:
        return {}
    per = defaultdict(list)
    lids = {k[0] for k in chiavi}
    for q in (DipendenteQualifica.objects.filter(legacy_anagrafica_id__in=lids)
              .select_related("tipo").order_by("pk")):
        if (q.legacy_anagrafica_id, q.tipo_id) in chiavi:
            per[(q.legacy_anagrafica_id, q.tipo_id)].append(q)
    return per


def _punteggio(q) -> tuple:
    """La più completa vince: documento, completamento, verifica, numero, ente, poi la più recente."""
    return (bool(q.documento), bool(q.record_formazione_id), bool(q.verificata), bool(q.numero),
            bool(q.ente), bool(q.sessione_id), bool(q.data_scadenza), q.pk)


def situazione() -> dict:
    """Quante copie si possono unire e quali gruppi restano da controllare (date diverse)."""
    copie, da_controllare = 0, []
    for (lid, _tipo), qs in _gruppi().items():
        per_data = defaultdict(list)
        for q in qs:
            per_data[q.data_conseguimento].append(q)
        copie += sum(len(v) - 1 for v in per_data.values() if len(v) > 1)
        if len(per_data) > 1:
            da_controllare.append({
                "legacy_id": lid, "tipo": qs[0].tipo.nome,
                "date": sorted((d for d in per_data if d), reverse=True),
                "senza_data": None in per_data,
            })
    da_controllare.sort(key=lambda g: (g["tipo"], g["legacy_id"]))
    return {"copie": copie, "da_controllare": da_controllare, "totale": copie + len(da_controllare)}


def unisci(user=None) -> dict:
    """Unisce le qualifiche doppie con la stessa data. Restituisce i conteggi."""
    from django.core import serializers

    from anagrafica.models import DipendenteQualifica
    gruppi = []
    for qs in _gruppi().values():
        per_data = defaultdict(list)
        for q in qs:
            per_data[q.data_conseguimento].append(q)
        gruppi += [v for v in per_data.values() if len(v) > 1]
    if not gruppi:
        return {"unite": 0, "tolte": 0, "persone": 0, "foto_id": None}

    collegati = [r for r in DipendenteQualifica._meta.related_objects if r.one_to_many or r.one_to_one]
    persone: set[int] = set()
    tolte = 0
    from .formazione_foto import crea_foto, nuovo_giro

    giro = nuovo_giro()
    foto_ids = []
    with transaction.atomic():
        for g in gruppi:
            g.sort(key=_punteggio, reverse=True)
            tiene, altre = g[0], g[1:]
            # Foto del gruppo prima di toccarlo: le qualifiche e le righe che puntano alle copie.
            appese = [o for rel in collegati
                      for o in rel.related_model._base_manager.filter(**{f"{rel.field.name}__in": altre}).order_by("pk")]
            nome_tipo = tiene.tipo.nome if tiene.tipo_id else "Qualifica"
            quando = f"{tiene.data_conseguimento:%d/%m/%Y}" if tiene.data_conseguimento else "senza data"
            foto_ids.append(crea_foto(
                TIPO_FOTO, list(g) + appese, user=user, giro=giro,
                etichetta=f"{nome_tipo} · {quando} · {len(altre)} copi{'a' if len(altre) == 1 else 'e'} tolt{'a' if len(altre) == 1 else 'e'}",
                descrizione=f"Qualifiche doppie unite: persona #{tiene.legacy_anagrafica_id}",
                persone=[tiene.legacy_anagrafica_id],
            ).pk)
            for q in altre:
                for campo in _CAMPI_VUOTI:
                    if not getattr(tiene, campo) and getattr(q, campo):
                        setattr(tiene, campo, getattr(q, campo))
                if not tiene.documento and q.documento:  # FileField: si passa il nome del file
                    tiene.documento = q.documento.name
                for campo in _FK_VUOTE:
                    if not getattr(tiene, f"{campo}_id") and getattr(q, f"{campo}_id"):
                        setattr(tiene, f"{campo}_id", getattr(q, f"{campo}_id"))
                if not tiene.data_scadenza and q.data_scadenza:
                    tiene.data_scadenza = q.data_scadenza
                if not tiene.verificata and q.verificata:
                    tiene.verificata, tiene.verificata_da_id, tiene.verificata_il = True, q.verificata_da_id, q.verificata_il
                if q.note and q.note.strip() and q.note.strip() not in (tiene.note or ""):
                    tiene.note = " · ".join(x for x in ((tiene.note or "").strip(), q.note.strip()) if x)[:255]
                for rel in collegati:  # chi punta alla copia passa alla qualifica che resta
                    rel.related_model._base_manager.filter(**{rel.field.name: q}).update(**{rel.field.name: tiene})
            tiene.save()
            DipendenteQualifica.objects.filter(pk__in=[q.pk for q in altre]).delete()
            tolte += len(altre)
            persone.add(tiene.legacy_anagrafica_id)

    from anagrafica.services.scadenze import ricalcola_dopo_commit

    try:
        ricalcola_dopo_commit(sorted(persone))
    except Exception:  # noqa: BLE001 — lo riprende il ricalcolo notturno
        import logging

        logging.getLogger(__name__).exception("Qualifiche doppie: ricalcolo scadenze non programmato")
    return {"unite": len(gruppi), "tolte": tolte, "persone": len(persone),
            "foto_id": foto_ids[0] if foto_ids else None, "giro": giro}
