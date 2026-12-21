"""Modifiche ai rack: collocare un apparato, crearne uno nuovo, spostare i dispositivi su un altro switch.

La lettura (chi serve quali porte) resta in ``rete_switch``. Ogni scrittura passa da
``storico_asset.traccia``, quindi si vede in «Cosa è cambiato nella rete». Gli errori da
mostrare all'utente sono ``ErroreRack``.
"""
from __future__ import annotations

import ipaddress
import re

from ..models import Asset, AssetCategory, AssetEndpoint, AssetFieldHistory, RackRete
from . import rete_switch, storico_asset

PORTE_MASSIME = 128
_SIGLE_TAG = {
    Asset.RETE_SWITCH: "SW", Asset.RETE_FIREWALL: "FW", Asset.RETE_STORAGE: "SAN",
    Asset.RETE_SERVER: "SRV", Asset.RETE_ALTRO: "NET",
}


class ErroreRack(ValueError):
    """Dato non valido: il messaggio è già scritto per l'utente."""


def leggi_collocazione(dati, asset: Asset) -> dict:
    """Campi inviati dal modulo; quelli assenti restano com'erano (i moduli vecchi mandano solo il prefisso)."""
    rack = asset.rack if asset.rack_id else None
    if "rack" in dati:
        rack_id = (dati.get("rack") or "").strip()
        rack = RackRete.objects.filter(pk=int(rack_id)).first() if rack_id.isdigit() else None
        if rack_id and rack is None:
            raise ErroreRack("Rack non trovato.")
    tipo = asset.rete_tipo
    if "tipo" in dati:
        tipo = (dati.get("tipo") or "").strip()
        if tipo and tipo not in dict(Asset.RETE_TIPO_CHOICES):
            raise ErroreRack("Tipo di apparato non valido.")
    porte = asset.rete_porte
    if "porte" in dati:
        grezzo = (dati.get("porte") or "").strip()
        if grezzo and not (grezzo.isdigit() and 1 <= int(grezzo) <= PORTE_MASSIME):
            raise ErroreRack(f"Numero di porte non valido: da 1 a {PORTE_MASSIME}.")
        porte = int(grezzo) if grezzo else None
    prefisso = asset.switch_prefisso_porte
    if "prefisso" in dati:
        grezzo = (dati.get("prefisso") or "").strip()
        prefisso = rete_switch.prefisso_valido(grezzo)
        if grezzo and not prefisso:
            raise ErroreRack("Prefisso non valido: solo lettere e cifre, es. A0.")
    membro = asset.switch_membro
    if "membro" in dati:
        membro = rete_switch.membro_valido(dati.get("membro", ""))
        if membro is None:
            raise ErroreRack("Membro dello stack non valido: solo il numero, es. 2 per le porte A0.2.x.")
    return {"rack": rack, "tipo": tipo, "porte": porte, "prefisso": prefisso, "membro": membro}


def colloca(asset: Asset, dati, utente) -> list[tuple[str, str]]:
    """Salva rack, tipo, porte, membro e prefisso. Torna i messaggi ``(livello, testo)``."""
    nuovi = leggi_collocazione(dati, asset)
    rack, prefisso, membro = nuovi["rack"], nuovi["prefisso"], nuovi["membro"]
    asset.rete_tipo, asset.rete_porte = nuovi["tipo"], nuovi["porte"]
    e_switch = rete_switch.tipo_apparato(asset) == Asset.RETE_SWITCH
    if not e_switch:
        prefisso = membro = ""  # firewall, SAN e server non servono le porte del rack
    effettivo = (prefisso or (rack.prefisso_porte if rack else "")) if e_switch else ""
    if membro and not effettivo:
        raise ErroreRack("Per indicare il membro dello stack serve un prefisso porte: sullo switch o sul rack.")
    if altro := rete_switch.conflitto_collocazione(asset, effettivo, membro):
        porte = f"{effettivo}.{membro}" if membro else effettivo
        raise ErroreRack(
            f"Le porte {porte} sono già dello switch {altro.asset_tag} ({altro.name}). Se questo switch ha una sigla "
            "sua (es. porte C3.5), scrivila in «Prefisso porte proprio» (C3); se fa parte dello stack indica il membro.")
    with storico_asset.traccia([asset.id], fonte=AssetFieldHistory.FONTE_FORM, utente=utente,
                               dettaglio="Rack e porte dell'apparato"):
        asset.switch_prefisso_porte, asset.rack, asset.switch_membro = prefisso, rack, membro
        asset.save(update_fields=["switch_prefisso_porte", "rack", "switch_membro", "rete_tipo", "rete_porte", "updated_at"])
    if not effettivo:
        if rack:
            return [("success", f"{asset.asset_tag} ora è nel rack {rack.codice}.")]
        return [("success", f"{asset.asset_tag}: collocazione salvata, senza rack.")]
    # Switch singolo: porte A1.x; stack: porte A0.<membro>.x (la porta del patch panel è un campo a parte).
    formato = rete_switch.formato_porte(effettivo)
    if membro:
        porte = f"{effettivo}.{membro}.x"
    elif formato["stack"] and formato["singole"]:
        porte = f"{effettivo}.x e {effettivo}.N.x"
    elif formato["stack"]:
        porte = f"{effettivo}.N.x"
    else:
        porte = f"{effettivo}.x"
    dove = f" nel rack {rack.codice}" if rack else ""
    messaggi = [("success", f"{asset.asset_tag}{dove}: le porte {porte} senza switch indicato ora sono sue.")]
    if membro and formato["singole"] and not formato["stack"]:
        messaggi.append((
            "warning",
            f"Le porte censite di {effettivo} sono del tipo {effettivo}.x, cioè di uno switch singolo: "
            f"il membro serve solo a uno stack (porte {effettivo}.{membro}.x). Se lo switch è da solo lascia vuoto il membro.",
        ))
    return messaggi


def togli(asset: Asset, utente) -> None:
    """Toglie l'apparato dal rack (resta censito); il membro dello stack senza rack non ha senso."""
    with storico_asset.traccia([asset.id], fonte=AssetFieldHistory.FONTE_FORM, utente=utente,
                               dettaglio="Tolto dal rack"):
        asset.rack = None
        asset.switch_membro = ""
        asset.save(update_fields=["rack", "switch_membro", "updated_at"])


def categoria_apparati() -> AssetCategory | None:
    return (AssetCategory.objects.filter(is_active=True, label__icontains="apparati")
            .filter(label__icontains="rete").order_by("sort_order", "id").first())


def _tag_nuovo(tipo: str, produttore: str, seriale: str) -> str:
    """Come i tag esistenti: IT-SWHP-<seriale>. Senza seriale lo assegna il portale (progressivo)."""
    seriale = re.sub(r"[^A-Z0-9-]", "", seriale.upper())
    if not seriale:
        return ""
    marca = re.sub(r"[^A-Z0-9]", "", (produttore.split() or [""])[0].upper())[:8] if tipo == Asset.RETE_SWITCH else ""
    return f"IT-{_SIGLE_TAG[tipo]}{marca}-{seriale}"[:32]


def crea_apparato(rack: RackRete, dati, utente) -> tuple[Asset, list[tuple[str, str]]]:
    """Censisce un apparato nuovo e lo mette nel rack, tutto o niente."""
    from django.db import transaction

    testo = {k: (dati.get(k) or "").strip() for k in ("nome", "tipo", "produttore", "modello", "seriale", "ip", "tag")}
    if not testo["nome"]:
        raise ErroreRack("Scrivi il nome dell'apparato (es. Switch PoE CED).")
    if testo["tipo"] not in dict(Asset.RETE_TIPO_CHOICES):
        raise ErroreRack("Scegli il tipo di apparato.")
    if testo["ip"]:
        try:
            testo["ip"] = str(ipaddress.ip_address(testo["ip"]))
        except ValueError:
            raise ErroreRack("Indirizzo IP non valido.") from None
        if doppio := (AssetEndpoint.objects.filter(ip=testo["ip"]).exclude(asset__status=Asset.STATUS_RETIRED)
                      .select_related("asset").first()):
            raise ErroreRack(f"L'IP {testo['ip']} è già di {doppio.asset.asset_tag} ({doppio.asset.name}).")
    if testo["seriale"] and (doppio := Asset.objects.filter(serial_number__iexact=testo["seriale"]).first()):
        raise ErroreRack(f"Il numero di serie {testo['seriale']} è già di {doppio.asset_tag}: aggiungilo come apparato già censito.")
    tag = (testo["tag"].upper() or _tag_nuovo(testo["tipo"], testo["produttore"], testo["seriale"]))[:32]
    if tag and Asset.objects.filter(asset_tag__iexact=tag).exists():
        raise ErroreRack(f"Esiste già un asset con matricola {tag}: aggiungilo come apparato già censito.")
    categoria = categoria_apparati()
    with transaction.atomic():
        with storico_asset.traccia(fonte=AssetFieldHistory.FONTE_FORM, utente=utente,
                                   dettaglio=f"Nuovo apparato nel rack {rack.codice}") as storico:
            asset = Asset(
                asset_tag=tag, name=testo["nome"][:255], rete_tipo=testo["tipo"], status=Asset.STATUS_IN_USE,
                asset_type=Asset.TYPE_FIREWALL if testo["tipo"] == Asset.RETE_FIREWALL else Asset.TYPE_HW,
                asset_category=categoria, manufacturer=testo["produttore"][:120] or None,
                model=testo["modello"][:120] or None, serial_number=testo["seriale"][:120] or None,
            )
            asset.save()
            if testo["ip"]:
                AssetEndpoint.objects.create(asset=asset, endpoint_name="Gestione", ip=testo["ip"])
            storico.aggiungi(asset.pk)
        messaggi = colloca(asset, {**{k: dati.get(k) or "" for k in ("tipo", "porte", "membro", "prefisso")},
                                   "rack": str(rack.pk)}, utente)
    return asset, messaggi


def sposta_su(endpoints, switch: Asset, utente) -> int:
    """Scrive lo switch giusto sui punti rete scelti (es. dopo la sostituzione di uno switch). La porta non cambia."""
    endpoints = [ep for ep in endpoints if (ep.switch_name or "").strip() != switch.asset_tag]
    if not endpoints:
        return 0
    with storico_asset.traccia([ep.asset_id for ep in endpoints], fonte=AssetFieldHistory.FONTE_FORM, utente=utente,
                               dettaglio=f"Collegato allo switch {switch.asset_tag}"):
        for ep in endpoints:
            ep.switch_name = switch.asset_tag
            ep.save(update_fields=["switch_name"])
    return len(endpoints)
