"""Server senza backup (Backup › Server): ogni server conosciuto è dentro un backup recente?

I server si conoscono dall'inventario del software (sistema operativo «Windows Server», da WatchGuard o Defender)
e dagli asset di tipo Server / Macchina virtuale. I backup dalle macchine elencate nei report (Veeam: tabella
«Name Status …» della mail o lettura diretta) e dai dispositivi dei report Synology.

Nei report le macchine hanno il nome della VM, non sempre quello del server: «srvmatrix» per MATRIX, «_15_10.0.0.10
(novisrv2018)» per una replica di NOVISRV. L'abbinamento automatico prova nome uguale, nome tra parentesi, poi un
nome che contiene l'altro (almeno 5 lettere); chi lavora lo corregge dal portale («È nel backup come…», «Non serve
backup» con il motivo), e la scelta resta in ``ABBINAMENTI`` con l'audit delle impostazioni.
"""
from __future__ import annotations

import re

ABBINAMENTI = "backup.server.abbinamenti"  # {SERVER: {"come": nome nel backup} | {"non_serve": motivo}}
MINIMO_CONTENUTO = 5

_PARENTESI = re.compile(r"\(([^)]+)\)")


def _chiave(nome: str) -> str:
    return (nome or "").strip().split(".")[0].casefold()


def nomi_alternativi(nome_backup: str) -> set[str]:
    """«_15_10.0.0.10 (novisrv2018)» → {«_15_10.0.0.10 (novisrv2018)», «novisrv2018»}; «VM globaleaks» → anche «globaleaks»."""
    base = (nome_backup or "").strip().casefold()
    out = {base}
    out.update(p.strip().split(".")[0] for p in _PARENTESI.findall(base) if p.strip())
    if base.startswith("vm "):
        out.add(base[3:].strip())
    return {x for x in out if x}


def server_noti() -> dict[str, dict]:
    """{CHIAVE: {"nome", "fonti"}} dei server: inventario software (Windows Server) e asset Server/VM in uso."""
    from security.models import SoftwareInstallation

    out: dict[str, dict] = {}
    for host, display in (SoftwareInstallation.objects.filter(still_detected=True, product_raw__icontains="windows server")
                          .values_list("host", "host_display").distinct()):
        nome = (display or host or "").strip().split(".")[0]
        if nome:
            out.setdefault(_chiave(nome), {"nome": nome.upper(), "fonti": set()})["fonti"].add("inventario")
    try:
        from assets.models import Asset

        for nome in (Asset.objects.filter(asset_type__in=[Asset.TYPE_SERVER, Asset.TYPE_VM])
                     .exclude(status__in=["DISMISSED", "RETIRED", "DISPOSED"]).values_list("name", flat=True)):
            if (nome or "").strip():
                out.setdefault(_chiave(nome), {"nome": nome.strip().upper(), "fonti": set()})["fonti"].add("asset")
    except Exception:  # noqa: BLE001 - senza asset bastano gli inventari
        pass
    return out


def abbinamenti() -> dict:
    from security.services.configuration import get_json_setting

    return get_json_setting(ABBINAMENTI, {}) or {}


def salva_abbinamento(server: str, *, come: str = "", non_serve: str = "", actor=None) -> None:
    """Scelta di chi lavora per un server: nome nel backup, «non serve» con il motivo, o niente (torna automatico)."""
    from security.services.configuration import set_setting

    dati = abbinamenti()
    chiave = _chiave(server)
    if come:
        dati[chiave] = {"come": come.strip()}
    elif non_serve:
        dati[chiave] = {"non_serve": non_serve.strip()[:300]}
    else:
        dati.pop(chiave, None)
    set_setting(ABBINAMENTI, dati, actor=actor, value_type="json", category="backup",
                description="Server ↔ nome nel backup, e server senza backup per scelta (Backup › Server)")


def _trova(chiave: str, macchine: dict[str, dict]) -> tuple[dict | None, str]:
    """(riga del backup, come) per il server: uguale, tra parentesi, poi contenuto."""
    for riga in macchine.values():
        if chiave in riga["_alias"] and chiave == _chiave(riga["name"]):
            return riga, "uguale"
    for riga in macchine.values():
        if chiave in riga["_alias"]:
            return riga, "uguale"
    if len(chiave) >= MINIMO_CONTENUTO:
        candidati = [r for r in macchine.values() if any(chiave in a or (len(a) >= MINIMO_CONTENUTO and a in chiave) for a in r["_alias"])]
        if len(candidati) == 1:
            return candidati[0], "simile"
    return None, ""


def copertura(now=None) -> dict:
    """Le righe di Backup › Server e i conteggi: per ogni server il backup che lo copre e com'è messo."""
    from security.services.backup_center import overview

    dati = overview(30, now)
    macchine = {r["name"].casefold(): {**r, "_alias": nomi_alternativi(r["name"])} for r in dati["devices"]}
    scelte = abbinamenti()
    righe = []
    for chiave, srv in sorted(server_noti().items()):
        scelta = scelte.get(chiave) or {}
        riga = {"server": srv["nome"], "fonti": sorted(srv["fonti"]), "backup": None, "come": "", "stato": "",
                "motivo": "", "scelta": bool(scelta)}
        if scelta.get("non_serve"):
            riga.update(stato="non_serve", motivo=scelta["non_serve"])
        else:
            if scelta.get("come"):
                trovato, come = macchine.get(scelta["come"].casefold()), "scelto"
            else:
                trovato, come = _trova(chiave, macchine)
            if trovato is None:
                riga["stato"] = "senza"
            else:
                riga.update(backup={k: v for k, v in trovato.items() if not k.startswith("_")}, come=come,
                            stato="fallito" if trovato["last_status"] == "failed" else ("vecchio" if trovato["stale"] else "ok"))
        righe.append(riga)
    ordine = {"senza": 0, "fallito": 1, "vecchio": 2, "ok": 3, "non_serve": 4}
    righe.sort(key=lambda r: (ordine.get(r["stato"], 9), r["server"]))
    conteggi = {k: sum(1 for r in righe if r["stato"] == k) for k in ordine}
    usate = {r["backup"]["name"].casefold() for r in righe if r["backup"]}
    return {"righe": righe, "conteggi": conteggi, "totale": len(righe),
            "macchine_backup": sorted(r["name"] for r in dati["devices"]),
            "macchine_libere": sorted(r["name"] for k, r in macchine.items() if k not in usate),
            "da_sistemare": conteggi["senza"] + conteggi["fallito"] + conteggi["vecchio"]}
