"""Mappa dell'elenco asset (popup): gli stessi asset del filtro, sulle piante dove sono collocati.

I numeri dei segnaposti seguono l'ordine dell'elenco (tutte le pagine), così la
riga n. 7 è il segnaposto 7. Lo stato è quello della mappa officina: stesse
funzioni, stessi colori. Chi chiama passa solo asset già nell'ambito del ruolo.
"""
from __future__ import annotations

from django.urls import reverse

from ..models import Asset, PlantLayoutMarker
from .planimetria_livelli import dimensioni_immagine, marker_con_livelli, piante_autonome


def mappa_elenco(asset_ids: list[int], *, dettagli: bool = True) -> dict | None:
    """``{"piante", "numeri", "totale", "collocati", "mancanti"}``; ``None`` se nessuno è su una pianta.

    ``dettagli=False`` (apertura della pagina): solo i numeri, senza piante né stati."""
    from ..views._helpers_c import (
        _PLANT_ALERT_LABELS,
        _open_tickets_by_asset,
        _plant_alert_level,
        _plant_layout_machine_alerts,
        _plant_layout_machine_queryset,
    )
    from .mtconnect import per_mappa

    numeri = {pk: n for n, pk in enumerate(asset_ids, start=1)}
    if not numeri:
        return None
    # Il filtro sugli asset si fa in memoria: un elenco lungo supererebbe i 2.100 parametri di SQL Server.
    qs = PlantLayoutMarker.objects.filter(is_visible=True).exclude(asset__status=Asset.STATUS_RETIRED).select_related("asset")
    trovate = []
    for layout in piante_autonome().order_by("category", "name", "id"):
        if not layout.image:
            continue
        punti = [(m, x, y) for m, x, y in marker_con_livelli(layout, qs) if m.asset_id in numeri]
        if punti:
            trovate.append((layout, punti))
    if not trovate:
        return None
    trovate.sort(key=lambda t: -len(t[1]))

    collocati = {m.asset_id: m.asset for _layout, punti in trovate for m, _x, _y in punti}
    riepilogo = {
        "numeri": {pk: numeri[pk] for pk in collocati},
        "totale": len(numeri),
        "collocati": len(collocati),
        "mancanti": len(numeri) - len(collocati),
    }
    if not dettagli:
        return riepilogo
    # Come sulla mappa: per gli asset IT e la sicurezza fisica contano solo i ticket.
    macchine = set(_plant_layout_machine_queryset().order_by().values_list("id", flat=True))
    allerte = _plant_layout_machine_alerts([a for a in collocati.values() if a.pk in macchine])
    ticket = _open_tickets_by_asset(collocati)
    dal_vivo = per_mappa(macchine & set(collocati))
    url_mappa = reverse("assets:plant_layout_map")
    piante = []
    for layout, punti in trovate:
        larghezza, altezza = dimensioni_immagine(layout)
        markers = []
        for m, x, y in punti:
            asset = m.asset
            info = allerte.get(asset.pk, {})
            if (dal_vivo.get(asset.pk) or {}).get("allarme"):
                info = {**info, "cnc_alarm": True}
            stato = _plant_alert_level(info, len(ticket.get(asset.pk, [])))
            markers.append({
                "id": asset.pk,
                "n": numeri[asset.pk],
                "x": x,
                "y": y,
                "nome": asset.name,
                "tag": asset.asset_tag or "",
                "reparto": (asset.reparto or "").strip(),
                "stato": stato,
                "stato_label": _PLANT_ALERT_LABELS[stato],
                "url": reverse("assets:asset_view", kwargs={"id": asset.pk}),
                "mappa": f"{url_mappa}?asset={asset.pk}",
            })
        markers.sort(key=lambda r: r["n"])
        piante.append({
            "id": layout.pk,
            "nome": layout.category,
            "immagine": layout.image.url,
            "rapporto": round(larghezza / altezza, 4) if larghezza and altezza else 1.414,
            "markers": markers,
        })
    return {"piante": piante, **riepilogo}
