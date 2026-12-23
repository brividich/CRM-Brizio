"""«Sistema le piante» da sola: ogni notte (e col pulsante) fa i passi sicuri e lascia alle persone i dubbi.

Sicuro vuol dire: muri che combaciano bene e nessun asset fuori dal foglio per riunire una vecchia pianta,
sigla riconosciuta senza avvisi per collocare un asset, reparto quasi unanime per collegare un'area.
Un'immagine che non combacia non si riprova finche' non cambia.
"""
from __future__ import annotations

import logging

from django.utils import timezone

from ..models import AssetTimelineEntry, PeriodicCheckLayout, PlantLayout
from . import planimetria_unica as unica
from .planimetria_import import segna_validata

logger = logging.getLogger(__name__)

PUNTEGGIO_SICURO = 0.75
AUTORE = "Portale (automatico)"
_TITOLI = {"collocata": "Collocata sulla planimetria", "spostata": "Spostata sulla planimetria"}


def _firma(oggetto, base: PlantLayout) -> str:
    file = getattr(oggetto, "image", None) or getattr(oggetto, "source_pdf", None)
    return f"{file.name if file else ''}|{base.pk}|{base.image.name}"


def _gia_provata(oggetto, base) -> bool:
    return (oggetto.allineamento or {}).get("auto_no") == _firma(oggetto, base)


def _segna_no(oggetto, base) -> None:
    oggetto.allineamento = {**(oggetto.allineamento or {}), "auto_no": _firma(oggetto, base)}
    type(oggetto).objects.filter(pk=oggetto.pk).update(allineamento=oggetto.allineamento)


def _audit(azione: str, dati: dict, oggetto_id) -> None:
    from core.models import AuditLog

    AuditLog.objects.create(
        utente_display=AUTORE, azione=azione, modulo="assets", dettaglio=dati,
        oggetto_tipo="assets.plantlayout", oggetto_id=str(oggetto_id),
    )


def _riunisci(base: PlantLayout, esito: dict) -> None:
    for riga in unica.piante_da_riunire(base):
        pianta = riga["pianta"]
        try:
            if riga["collocati"]:
                if _gia_provata(pianta, base):
                    esito["dubbi"].append(pianta.name)
                    continue
                trovata = unica.allinea_pianta(pianta, base)
                # senza punteggio l'ha allineata una persona a mano: vale
                if trovata["fuori"] or (trovata["punteggio"] is not None and trovata["punteggio"] < PUNTEGGIO_SICURO):
                    raise unica.ErroreRiunione("Allineamento non abbastanza sicuro.")
            dati = unica.riunisci(pianta, base, AUTORE)
        except unica.ErroreRiunione:
            _segna_no(pianta, base)
            esito["dubbi"].append(pianta.name)
            continue
        esito["riunite"] += 1
        esito["spostati"] += dati["spostati"]
        _audit("planimetria_riunita", {"pianta": pianta.name, "base": base.name, **dati}, pianta.pk)


def _colloca(base: PlantLayout, esito: dict) -> None:
    for pianta in unica.piante_da_leggere(base):
        if (pianta.importazione or {}).get("auto_letta") == pianta.sorgente_pdf.name:
            esito["da_guardare"] += (pianta.importazione or {}).get("auto_dubbi", 0)
            continue
        try:
            letta = unica.leggi(pianta, base)
        except unica.ErroreRiunione:
            esito["dubbi"].append(pianta.name)
            continue
        certe = [(r["asset"], r["pianta"], r["x"], r["y"]) for r in letta["righe"] if r["certa"]]
        dubbie = len(letta["righe"]) - len(certe)
        for asset_id, tipo, dove in unica.conferma(base, certe):
            AssetTimelineEntry.objects.create(
                asset_id=asset_id, event_date=timezone.localdate(), title=_TITOLI[tipo], tag="PLANIMETRIA", meta=dove.name[:120],
                description=f"Pianta «{dove.name}» ({dove.category}), sigla letta dal PDF.", color=AssetTimelineEntry.COLOR_BLUE,
            )
            esito["collocati"] += 1
        if dubbie:
            pianta.importazione = {**(pianta.importazione or {}), "auto_letta": pianta.sorgente_pdf.name, "auto_dubbi": dubbie}
            pianta.save(update_fields=["importazione", "updated_at"])
            esito["da_guardare"] += dubbie
        else:
            segna_validata(pianta, AUTORE)
        _audit("planimetrie_confermate", {"pianta": pianta.name, "collocati": len(certe), "da_guardare": dubbie}, pianta.pk)


def _reparti(base: PlantLayout, esito: dict) -> None:
    for riga in unica.reparti(base)["aree"]:
        area = riga["area"]
        if area.reparto_code or not riga["proposta"]:
            continue
        if riga["dentro"] and (riga["dentro"] < 3 or riga["quota"] < 0.8):
            continue
        area.reparto_code = riga["proposta"]
        area.save(update_fields=["reparto_code", "updated_at"])
        esito["reparti"] += 1


def _verifiche(base: PlantLayout, esito: dict) -> None:
    for riga in unica.piante_verifiche(base):
        layout: PeriodicCheckLayout = riga["layout"]
        if riga["allineata"] or not layout.source_pdf or _gia_provata(layout, base):
            continue
        try:
            unica.allinea_verifica(layout, base)
            esito["verifiche"] += 1
        except unica.ErroreRiunione:
            _segna_no(layout, base)


def sistema_da_sola() -> dict:
    """Fa tutti i passi sicuri. Ripetibile: se non c'e' niente di nuovo non tocca nulla."""
    esito = {"riunite": 0, "spostati": 0, "collocati": 0, "da_guardare": 0, "reparti": 0, "verifiche": 0, "dubbi": []}
    base = unica.pianta_principale()
    if base is None:
        return esito
    for passo in (_riunisci, _colloca, _reparti, _verifiche):
        try:
            passo(base, esito)
        except Exception:  # un passo rotto non ferma gli altri
            logger.exception("Sistema le piante: passo %s non riuscito", passo.__name__)
            esito["dubbi"].append(passo.__name__.strip("_"))
    return esito
