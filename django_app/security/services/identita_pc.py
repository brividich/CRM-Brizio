"""Identità dei PC tra le fonti: rinomine e macchine nuove senza protezione.

Ogni fonte riconosce il PC con un ID che non cambia con il nome: Intune (``intune_id``), WatchGuard (``device_id``),
Active Directory (``objectGUID``). Quando lo stesso ID arriva con un nome nuovo, la lettura della fonte scrive
``nome_precedente`` e ``rinominato_il`` (:func:`nota_rinomina`) e da lì il nome vecchio è un alias del nuovo:

- SOC › Dispositivi (``pc_copertura``) unisce nella riga del nome nuovo quello che arriva ancora col nome vecchio
  (backup, report, inventario non ancora riletto) e scrive «era: …»;
- :func:`propaga`: il dispositivo SOC, l'impronta hardware e l'asset del registro che portano il nome vecchio
  prendono il nuovo; evento SOC ``pc_rinominato`` (uno per rinomina).

Un nome vecchio non diventa alias se nella stessa fonte c'è ancora una macchina presente che lo usa, o se un'altra
fonte vede vivi sia il nome vecchio sia il nuovo: è una sostituzione (il PC nuovo ha preso il nome del vecchio,
il vecchio è stato rinominato «EX…»), che riconosce ``sostituzione_pc``.

Macchine nuove (:func:`nuove_senza_protezione`): un computer del dominio comparso in AD, o un PC trovato in rete da
WatchGuard senza agente, negli ultimi ``GIORNI_NUOVO`` giorni, che dopo ``ORE_TOLLERANZA`` ore non è ancora protetto
(né agente WatchGuard né Defender né Intune) → evento SOC ``pc_nuovo_senza_protezione``.

Le funzioni pubbliche non sollevano mai verso le letture delle fonti.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

GIORNI_ALIAS = 60  # per quanti giorni il nome vecchio resta un alias del nuovo
GIORNI_NUOVO = 14  # «nuovo» in Dispositivi e per l'avviso
ORE_TOLLERANZA = 24  # tempo per installare l'agente prima dell'avviso
AD_ATTIVO_GIORNI = 60  # computer di AD con un accesso più vecchio: non è una macchina in uso


def norm(nome) -> str:
    return (nome or "").strip().lower().split(".")[0]


def nota_rinomina(obj, vecchio: str, nuovo: str, ora) -> bool:
    """Stesso ID della fonte, nome diverso: scrive nome_precedente/rinominato_il su ``obj``. True se è rinominato ora."""
    if not getattr(obj, "pk", None) or not norm(vecchio) or not norm(nuovo) or norm(vecchio) == norm(nuovo):
        return False
    obj.nome_precedente = str(vecchio)[: obj._meta.get_field("nome_precedente").max_length]
    obj.rinominato_il = ora
    logger.info("PC rinominato (%s): %s → %s", type(obj).__name__, vecchio, nuovo)
    return True


def rinomine(ora=None, giorni: int = GIORNI_ALIAS) -> list[dict]:
    """Rinomine viste dalle fonti negli ultimi ``giorni``: vecchio, nuovo (normalizzati e da mostrare), fonte, quando."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, WatchGuardDispositivo

    ora = ora or timezone.now()
    limite = ora - timedelta(days=giorni)
    out = []
    for d in DispositivoIntune.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "nome", "nome_precedente", "rinominato_il", "asset_id"):
        out.append({"fonte": "Intune", "vecchio_display": d.nome_precedente, "nuovo_display": d.nome,
                    "quando": d.rinominato_il, "asset_id": d.asset_id})
    for w in WatchGuardDispositivo.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "host", "host_display", "nome_precedente", "rinominato_il", "hub_asset_id"):
        out.append({"fonte": "WatchGuard", "vecchio_display": w.nome_precedente, "nuovo_display": w.host_display or w.host,
                    "quando": w.rinominato_il, "asset_id": w.hub_asset_id})
    for c in ComputerAD.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "nome", "nome_display", "nome_precedente", "rinominato_il"):
        out.append({"fonte": "Active Directory", "vecchio_display": c.nome_precedente, "nuovo_display": c.nome_display or c.nome,
                    "quando": c.rinominato_il, "asset_id": None})
    for r in out:
        r["vecchio"], r["nuovo"] = norm(r["vecchio_display"]), norm(r["nuovo_display"])
    return sorted((r for r in out if r["vecchio"] and r["nuovo"] and r["vecchio"] != r["nuovo"]), key=lambda r: r["quando"])


def _nomi_in_uso() -> dict[str, set[str]]:
    """Nomi usati oggi da una macchina presente, per fonte: un nome ancora in uso non è un alias."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, WatchGuardDispositivo

    from .sostituzione_pc import intune_attivo

    return {
        "Intune": {norm(d.nome) for d in DispositivoIntune.objects.filter(presente=True).only("nome", "presente", "ultima_sync")
                   if intune_attivo(d)},
        "WatchGuard": {norm(h) for h in WatchGuardDispositivo.objects.filter(presente=True).values_list("host", flat=True)},
        "Active Directory": set(ComputerAD.objects.filter(sparito_il__isnull=True).values_list("nome", flat=True)),
    }


def alias(ora=None) -> dict[str, dict]:
    """``{nome_vecchio: rinomina}`` con il nome finale (A→B→C: A e B portano a C)."""
    try:
        elenco = rinomine(ora)
        in_uso = _nomi_in_uso()
    except Exception:  # noqa: BLE001 - senza alias Dispositivi mostra le righe separate, come prima
        logger.exception("Identità PC: rinomine non lette")
        return {}
    mappa = {}
    for r in elenco:  # in ordine di tempo: l'ultima rinomina vince
        if r["vecchio"] in in_uso.get(r["fonte"], set()):
            continue  # il nome vecchio è ancora di una macchina presente: sostituzione, non rinomina
        if any(r["vecchio"] in nomi and r["nuovo"] in nomi for nomi in in_uso.values()):
            continue  # un'altra fonte vede due macchine vive, una per nome: il PC vecchio rinominato e quello nuovo
        mappa[r["vecchio"]] = dict(r)
    for vecchio, r in mappa.items():
        visti, nuovo = {vecchio}, r["nuovo"]
        while nuovo in mappa and nuovo not in visti:
            visti.add(nuovo)
            r["nuovo"], r["nuovo_display"] = mappa[nuovo]["nuovo"], mappa[nuovo]["nuovo_display"]
            nuovo = r["nuovo"]
    return {v: r for v, r in mappa.items() if r["nuovo"] != v}


def propaga(ora=None) -> dict:
    """Il nome nuovo passa ai dati del portale che portano quello vecchio, e un evento SOC per rinomina."""
    from assets.models import Asset
    from core.eventi_sicurezza import segnala
    from security.models import ImprontaPc, SecurityAsset

    esito = {"rinomine": 0, "dispositivi_soc": 0, "impronte": 0, "asset": 0, "eventi": 0}
    for vecchio, r in alias(ora).items():
        esito["rinomine"] += 1
        nuovo, display = r["nuovo"], r["nuovo_display"]
        soc_vecchi = [s for s in SecurityAsset.objects.filter(hostname__istartswith=vecchio) if norm(s.hostname) == vecchio]
        soc_nuovi = [s for s in SecurityAsset.objects.filter(hostname__istartswith=nuovo) if norm(s.hostname) == nuovo]
        for s in soc_vecchi:
            if soc_nuovi:
                # Il report col nome nuovo ha già creato il suo dispositivo SOC: gli passa il collegamento all'asset.
                n = soc_nuovi[0]
                if not n.hub_asset_id and s.hub_asset_id:
                    n.hub_asset_id = s.hub_asset_id
                    n.save(update_fields=["hub_asset", "updated_at"])
                    esito["dispositivi_soc"] += 1
                continue
            s.hostname = display[:255]
            s.save(update_fields=["hostname", "updated_at"])
            soc_nuovi.append(s)
            esito["dispositivi_soc"] += 1
        esito["impronte"] += ImprontaPc.objects.filter(host=vecchio).update(host=nuovo[:255])
        # Asset del registro col nome vecchio, solo se collegato al PC (un altro asset con lo stesso nome resta com'è).
        collegati = {r.get("asset_id")} | {s.hub_asset_id for s in soc_nuovi}
        for a in Asset.objects.filter(pk__in={x for x in collegati if x}):
            if norm(a.name) == vecchio:
                a.name = display[: Asset._meta.get_field("name").max_length]
                a.save(update_fields=["name"])
                esito["asset"] += 1
        evento = segnala("pc_rinominato", chiave=(vecchio, nuovo), una_volta=True,
                         titolo=f"PC rinominato: {r['vecchio_display']} → {display}",
                         dettaglio={"vecchio": r["vecchio_display"], "nuovo": display, "fonte": r["fonte"],
                                    "quando": r["quando"].isoformat() if r["quando"] else ""})
        esito["eventi"] += int(evento is not None)
    return esito


def protetti(alias_map: dict | None = None) -> set[str]:
    """Nomi con almeno una protezione: agente WatchGuard, Defender (inventario) o Intune. Con gli alias risolti."""
    from assets.models import DispositivoIntune
    from security.models import SoftwareInstallation, WatchGuardDispositivo

    nomi = {norm(h) for h in WatchGuardDispositivo.objects.filter(presente=True, gestito=True).values_list("host", flat=True)}
    nomi |= {norm(n) for n in DispositivoIntune.objects.filter(presente=True).values_list("nome", flat=True)}
    for host, fonti in SoftwareInstallation.objects.filter(still_detected=True, source_kind="defender").values_list(
            "host", "fonti").distinct().iterator():
        nomi.add(norm(host))
    alias_map = alias_map if alias_map is not None else alias()
    nomi |= {r["nuovo"] for v, r in alias_map.items() if v in nomi}
    nomi.discard("")
    return nomi


def nuove_senza_protezione(ora=None) -> list[dict]:
    """Macchine comparse negli ultimi ``GIORNI_NUOVO`` giorni (AD o WatchGuard senza agente) ancora senza protezione."""
    from security.models import ComputerAD, WatchGuardDispositivo

    ora = ora or timezone.now()
    limite = ora - timedelta(days=GIORNI_NUOVO)
    trovate: dict[str, dict] = {}
    for c in ComputerAD.objects.filter(sparito_il__isnull=True, abilitato=True, creato_ad_il__gte=limite):
        trovate[c.nome] = {"nome": c.nome, "display": c.nome_display or c.nome, "fonte": "Active Directory",
                           "dal": c.creato_ad_il, "sistema": c.sistema}
    for w in WatchGuardDispositivo.objects.filter(presente=True, gestito=False, primo_visto__gte=limite):
        n = norm(w.host)
        if n and n not in trovate:
            trovate[n] = {"nome": n, "display": w.host_display or w.host, "fonte": "WatchGuard (in rete, senza agente)",
                          "dal": w.primo_visto, "sistema": w.sistema}
    if not trovate:
        return []
    ok = protetti()
    return sorted((t for t in trovate.values() if t["nome"] not in ok), key=lambda t: t["dal"] or ora)


def segnala_nuove(ora=None) -> int:
    from core.eventi_sicurezza import segnala

    ora = ora or timezone.now()
    nuovi = 0
    for t in nuove_senza_protezione(ora):
        if t["dal"] and ora - t["dal"] < timedelta(hours=ORE_TOLLERANZA):
            continue  # l'agente si installa di solito nelle prime ore
        evento = segnala("pc_nuovo_senza_protezione", chiave=(t["nome"],), una_volta=True,
                         titolo=f"Macchina nuova senza protezione: {t['display']}",
                         dettaglio={"pc": t["display"], "fonte": t["fonte"], "sistema": t["sistema"],
                                    "dal": t["dal"].isoformat() if t["dal"] else ""})
        nuovi += int(evento is not None)
    return nuovi


def aggiorna(ora=None) -> dict:
    """Dopo ogni lettura di Intune, WatchGuard e AD: rinomine propagate e avvisi delle macchine nuove."""
    esito = {}
    try:
        esito["propaga"] = propaga(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: rinomine non propagate")
        esito["propaga"] = {"errore": str(exc)[:300]}
    try:
        esito["nuove_senza_protezione"] = segnala_nuove(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: macchine nuove non controllate")
        esito["nuove_senza_protezione"] = {"errore": str(exc)[:300]}
    return esito
