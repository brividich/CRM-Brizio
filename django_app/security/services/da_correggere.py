"""Dispositivi › Esposizione › «Da correggere»: una riga per PC con patch mancanti e CVE aperte insieme.

Non calcola niente di nuovo: unisce due fonti che il SOC ha già, con i loro termini.

- **Patch mancanti** (WatchGuard): ``patch_sla.mancanti()``, una voce per patch e PC con classe e
  termine da «pubblicata il»;
- **CVE aperte** (inventario software, Defender): ``cve_sla.esposizioni_aperte()``, una voce per CVE
  e PC con esito «Impatta» e termine da «aperta dal». Le esposizioni coperte da un rischio accettato
  attivo non sono da correggere: si contano a parte (``accettate``).

Il PC si riconosce dal nome breve in maiuscolo (``PC-01.dominio.local`` e ``pc-01`` sono lo stesso).
Il termine della riga è il più vicino tra patch e CVE; «oltre il termine» conta le voci già scadute.
"""
from __future__ import annotations

import re

from django.utils import timezone

_IP = re.compile(r"^\d+\.\d+\.\d+\.\d+$")

FONTE_PATCH = "WatchGuard"
FONTE_CVE = "Inventario software"


def chiave_pc(nome: str) -> str:
    if _IP.match((nome or "").strip()):
        return nome.strip()  # apparati di rete: l'indirizzo intero, non il primo numero
    return (nome or "").strip().split(".")[0].upper()


def _riga(righe: dict, host: str, nome: str) -> dict:
    chiave = chiave_pc(host or nome)
    r = righe.get(chiave)
    if r is None:
        r = righe[chiave] = {
            "chiave": chiave, "nome": nome or host, "host": host or nome, "patch": 0, "patch_oltre": 0, "patch_kev": 0, "patch_errori": 0,
            "cve": 0, "cve_oltre": 0, "cve_kev": 0, "accettate": 0, "termine": None, "fonti": set(),
        }
    return r


def _termine(r: dict, scadenza) -> None:
    if scadenza and (r["termine"] is None or scadenza < r["termine"]):
        r["termine"] = scadenza


def righe(oggi=None) -> list[dict]:
    """Una riga per PC con almeno una patch mancante o una CVE da correggere, dal più urgente."""
    from security.services import cve_sla, patch_sla

    oggi = oggi or timezone.localdate()
    out: dict = {}
    for v in patch_sla.mancanti(oggi):
        p = v["p"]
        r = _riga(out, p.host, p.host_display or p.host)
        r["patch"] += 1
        r["patch_oltre"] += int(v["scaduta"])
        r["patch_kev"] += int(bool(v["kev"]))
        r["patch_errori"] += int(bool(v["errore"]))
        r["fonti"].add(FONTE_PATCH)
        _termine(r, v["scadenza"])
    for v in cve_sla.esposizioni_aperte(oggi):
        r = _riga(out, v["host"], v["host"])
        if v["accettata"]:
            r["accettate"] += 1
            continue
        r["cve"] += 1
        r["cve_oltre"] += int(v["giorni_ritardo"] > 0)
        r["cve_kev"] += int(v["classe"] == cve_sla.KEV)
        r["fonti"].add(FONTE_CVE)
        _termine(r, v["scadenza"])
    elenco = [r for r in out.values() if r["patch"] or r["cve"]]
    for r in elenco:
        r["fonti"] = sorted(r["fonti"])
        r["oltre"] = r["patch_oltre"] + r["cve_oltre"]
        r["kev"] = r["patch_kev"] + r["cve_kev"]
        r["giorni"] = (r["termine"] - oggi).days if r["termine"] else None
        r["ritardo"] = max(-r["giorni"], 0) if r["giorni"] is not None else 0
    elenco.sort(key=lambda r: (-r["oltre"], -r["kev"], r["termine"] or oggi.replace(year=oggi.year + 50), r["nome"].casefold()))
    return elenco


def filtra(elenco: list[dict], *, q: str = "", vista: str = "") -> list[dict]:
    """``vista``: ``oltre`` (almeno una voce oltre il termine), ``kev`` (CVE sfruttate), ``patch`` o ``cve`` (solo quella fonte)."""
    testo = (q or "").strip().upper()
    out = []
    for r in elenco:
        if testo and testo not in r["nome"].upper() and testo not in r["chiave"]:
            continue
        if vista == "oltre" and not r["oltre"]:
            continue
        if vista == "kev" and not r["kev"]:
            continue
        if vista == "patch" and not r["patch"]:
            continue
        if vista == "cve" and not r["cve"]:
            continue
        out.append(r)
    return out


VISTE = (("", "Tutti"), ("oltre", "Oltre il termine"), ("kev", "Con CVE sfruttate"), ("patch", "Con patch mancanti"),
         ("cve", "Con CVE aperte"))


def conteggi(elenco: list[dict]) -> dict:
    """I numeri dei chip: ognuno è il numero di righe che la vista mostra (``filtra``)."""
    return {codice: len(filtra(elenco, vista=codice)) for codice, _l in VISTE}
