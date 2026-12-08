"""Avvisi di Rete e VPN legati agli asset, valutati a ogni lettura degli switch (``rete_presenze.aggiorna``).

- ``rete_asset_critico_spostato``: un asset in sorveglianza ha cambiato porta (spostamento confermato).
- ``rete_dismesso_in_rete``: un MAC di un asset dismesso è di nuovo collegato.
- ``rete_vlan_diversa_dichiarata``: VLAN vista diversa da quella dei punti rete dell'asset.
- ``rete_non_dove_dichiarato``: porta vista diversa da quella del punto rete (non annunciata).
- ``rete_sparito_in_orario``: dispositivo sempre acceso visto oggi e poi sparito da più di ``ORE_SPARITO`` ore.

Ogni avviso è un evento SOC (catalogo ``core.eventi_sicurezza``, interruttore in /soc/impostazioni/), uno per
situazione (``una_volta`` sulla chiave), al massimo ``MAX_PER_GIRO`` per tipo e lettura. Per gli asset di reparto
(macchine, impianti) anche una notifica nel portale a capo e co-capi del reparto. In pausa (manutenzione) niente avvisi.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

MAX_PER_GIRO = 10
CODICI = ("rete_asset_critico_spostato", "rete_dismesso_in_rete", "rete_vlan_diversa_dichiarata",
          "rete_non_dove_dichiarato", "rete_sparito_in_orario")


def _opzione(chiave, default=None):
    try:
        from security.services import soc_settings

        return soc_settings.value(chiave)
    except Exception:  # noqa: BLE001 - SOC non installato
        return default


def in_pausa(ora=None) -> datetime | None:
    """Fine della pausa per manutenzione (``rete.avvisi.pausa_fino``, «AAAA-MM-GG HH:MM») se è ancora in corso."""
    testo = (_opzione("rete.avvisi.pausa_fino", "") or "").strip()
    if not testo:
        return None
    try:
        fine = timezone.make_aware(datetime.strptime(testo, "%Y-%m-%d %H:%M"))
    except ValueError:
        return None
    return fine if fine > (ora or timezone.now()) else None


def _url_asset(asset) -> str:
    try:
        return reverse("assets:asset_view", args=[asset.pk]) + "#asset-in-rete"
    except Exception:  # noqa: BLE001
        return ""


def _avvisa(codice: str, asset, *, chiave: tuple, titolo: str, dettaglio: dict) -> bool:
    """Evento SOC + notifica al reparto (asset non IT). True se è un avviso nuovo."""
    from core.eventi_sicurezza import chiave_interruttore, segnala

    if asset is not None:
        dettaglio = {"asset": asset.pk, "asset_tag": asset.asset_tag, **dettaglio}
    evento = segnala(codice, chiave=chiave, una_volta=True, titolo=titolo, dettaglio=dettaglio)
    if evento is None:
        return False
    if asset is not None and _opzione("rete.avvisi.reparto", True) and _opzione(chiave_interruttore(codice), True):
        try:
            from core.notifiche import invia_notifica

            from .responsabile_asset import utenti_responsabili

            for uid in utenti_responsabili(asset):
                invia_notifica(uid, "it_monitoraggio", titolo[:250], _url_asset(asset))
        except Exception:  # noqa: BLE001 - l'evento SOC resta anche se la notifica non parte
            logger.exception("Notifica al reparto non inviata (%s)", codice)
    return True


def valuta(per_mac: dict, spostamenti: list, ora) -> dict:
    """Tutti i controlli; mai un'eccezione verso il giro della tabella MAC."""
    out = {c: 0 for c in CODICI}
    if in_pausa(ora):
        out["pausa"] = True
        return out
    for nome, funzione in (("spostati", _critici_spostati), ("dismessi", _dismessi), ("dichiarati", _dichiarati),
                           ("spariti", _spariti)):
        try:
            funzione(per_mac, spostamenti, ora, out)
        except Exception:  # noqa: BLE001
            logger.exception("Avvisi di rete: controllo «%s» non riuscito", nome)
    return out


def _critici_spostati(per_mac, spostamenti, ora, out):
    from contatori.models import SorveglianzaAsset

    con_asset = [s for s in spostamenti if s.asset_id]
    if not con_asset:
        return
    sorvegliati = {s.asset_id: s for s in SorveglianzaAsset.objects.filter(asset_id__in={x.asset_id for x in con_asset}, attivo=True)
                   .select_related("asset")}
    for s in con_asset:
        sorv = sorvegliati.get(s.asset_id)
        if sorv is None or out["rete_asset_critico_spostato"] >= MAX_PER_GIRO:
            continue
        a = sorv.asset
        if _avvisa("rete_asset_critico_spostato", a, chiave=(s.mac, s.a, s.confermato_il.isoformat()),
                   titolo=f"Asset critico spostato: {a.asset_tag} {a.name} da {s.da} a {s.a}",
                   dettaglio={"mac": s.mac, "da": s.da, "a": s.a, "vlan_da": s.vlan_da, "vlan_a": s.vlan_a}):
            out["rete_asset_critico_spostato"] += 1


def _dismessi(per_mac, spostamenti, ora, out):
    from contatori.tabella_mac import asset_per_mac

    from ..models import Asset
    from .storico_asset import dismissione

    for mac, a in asset_per_mac(set(per_mac)).items():
        if a.status != Asset.STATUS_RETIRED or out["rete_dismesso_in_rete"] >= MAX_PER_GIRO:
            continue
        r = per_mac[mac]
        dove = f"{r.dispositivo.nome} {r.porta}"
        dism = dismissione(a) or {}
        il = dism.get("il")
        il = timezone.localtime(il).date() if isinstance(il, datetime) else il
        quando = f" (dismesso il {il:%d/%m/%Y})" if il else ""
        if _avvisa("rete_dismesso_in_rete", a, chiave=(a.pk, mac),
                   titolo=f"Asset dismesso di nuovo in rete: {a.asset_tag} {a.name} su {dove}{quando}",
                   dettaglio={"mac": mac, "switch": r.dispositivo.nome, "porta": r.porta, "vlan": r.vlan,
                              "dismesso_il": il.isoformat() if il else "", "dismissione": dism.get("fonte", "")}):
            out["rete_dismesso_in_rete"] += 1


def _dichiarati(per_mac, spostamenti, ora, out):
    """VLAN e porta dichiarate nei punti rete degli asset collegati ai MAC visti adesso."""
    from contatori.tabella_mac import asset_per_mac

    from ..models import AssetEndpoint, MacRete
    from . import rete_presenze as rp
    from .rete_switch import collegamenti

    per_asset = asset_per_mac(set(per_mac))
    if not per_asset:
        return
    ids = {a.pk for a in per_asset.values()}
    endpoints = list(AssetEndpoint.objects.filter(asset_id__in=ids))
    if not endpoints:
        return
    per_ep_asset: dict[int, list] = {}
    for ep in endpoints:
        per_ep_asset.setdefault(ep.asset_id, []).append(ep)
    in_attesa = set(MacRete.objects.filter(mac__in=list(per_asset)).exclude(cambio_da="").values_list("mac", flat=True))
    switch_dich = {k: c.switch for k, c in collegamenti([e for e in endpoints if e.switch_port]).items()}
    for mac, a in per_asset.items():
        r, eps = per_mac[mac], per_ep_asset.get(a.pk, [])
        vlan_dich = sorted({e.vlan for e in eps if e.vlan})
        if (r.vlan is not None and vlan_dich and r.vlan not in vlan_dich
                and out["rete_vlan_diversa_dichiarata"] < MAX_PER_GIRO):
            if _avvisa("rete_vlan_diversa_dichiarata", a, chiave=(mac, r.vlan),
                       titolo=f"{a.asset_tag} {a.name} in VLAN {r.vlan}, dichiarata {', '.join(map(str, vlan_dich))}",
                       dettaglio={"mac": mac, "vlan": r.vlan, "vlan_dichiarate": vlan_dich, "switch": r.dispositivo.nome,
                                  "porta": r.porta}):
                out["rete_vlan_diversa_dichiarata"] += 1
        if mac in in_attesa or out["rete_non_dove_dichiarato"] >= MAX_PER_GIRO:
            continue  # cambio di porta non ancora confermato
        con_porta = [e for e in eps if e.switch_port]
        ep = next((e for e in con_porta if (e.mac or "").lower() == mac), None) or (con_porta[0] if len(con_porta) == 1 else None)
        if ep is None:
            continue
        c = rp.confronta_dichiarata(ep, switch_dich.get(ep.pk), r.dispositivo.nome, r.porta)
        if not c or c["esito"] != "diversa" or rp.annuncio_recente(ep, ora):
            continue
        qui = f"{r.dispositivo.nome} {r.porta}"
        if _avvisa("rete_non_dove_dichiarato", a, chiave=(mac, ep.switch_port, qui),
                   titolo=f"{a.asset_tag} {a.name} non è dove dichiarato: punto rete {ep.switch_port}, visto su {qui}",
                   dettaglio={"mac": mac, "dichiarata": ep.switch_port, "switch": r.dispositivo.nome, "porta": r.porta,
                              "come_punto": c["come_punto"]}):
            out["rete_non_dove_dichiarato"] += 1


def _spariti(per_mac, spostamenti, ora, out):
    """Sempre accesi visti oggi e poi spariti: non le macchine spente la sera prima (alla prima lettura del mattino)."""
    from ..models import MacRete
    from . import rete_presenze as rp

    inizio = timezone.localtime(ora).replace(hour=0, minute=0, second=0, microsecond=0)
    macs = [m for m in MacRete.objects.filter(visto_switch_il__gte=inizio, visto_switch_il__lt=ora - timedelta(hours=rp.ORE_SPARITO))
            .values_list("mac", flat=True) if m not in per_mac]
    if not macs:
        return
    for d in rp.stato_dispositivi(macs[:500], ora):
        if not d["sparito"] or out["rete_sparito_in_orario"] >= MAX_PER_GIRO:
            continue
        a = d["asset"]
        nome = f"{a.asset_tag} {a.name}" if a else (d["nome"] or d["mac"])
        visto = timezone.localtime(d["visto"])
        if _avvisa("rete_sparito_in_orario", a, chiave=(d["mac"], visto.strftime("%Y%m%d%H%M")),
                   titolo=f"{d['etichetta']} sparito dalla rete: {nome}, visto l'ultima volta alle {visto:%H:%M} su "
                          f"{d['switch'] or '?'} {d['porta'] or ''}".strip(),
                   dettaglio={"mac": d["mac"], "tipo": d["etichetta"], "visto": visto.isoformat(), "switch": d["switch"],
                              "porta": d["porta"]}):
            out["rete_sparito_in_orario"] += 1
