"""Quello che gira sul server fuori dal portale: attività di Windows, servizi, errori nei log.

Leggerli costa (PowerShell, file di log grandi): lo fa il lavoro ``monitoring_server_windows``
ogni 10 minuti e salva una fotografia in cache (in produzione la cache è nel database, quindi
la vedono tutti i processi). La Centrale di comando legge solo la fotografia.

Niente testo completo dei log in pagina: per ogni file il numero di errori delle ultime 24 ore
e le ultime righe accorciate, visibili solo agli amministratori.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import platform
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

CACHE_KEY = "monitoring:server_windows:v1"
CACHE_TTL = 6 * 3600
VECCHIA_DOPO_MIN = 30          # fotografia più vecchia: il lavoro non gira
BYTE_LETTI_PER_FILE = 4 * 1024 * 1024
RIGHE_TENUTE = 5

# Codici di LastTaskResult che non sono un errore.
ESITI_OK = {0: "riuscita", 0x41301: "in esecuzione", 0x41303: "mai eseguita", 0x41325: "in coda"}
ESITI_AVVISO = {0x41306: "interrotta da un utente", 0x41302: "disattivata", 0x800710E0: "rifiutata (già in corso)"}

SERVIZI = ("W3SVC", "MSSQLSERVER", "SQLSERVERAGENT", "MSSQL$*", "SQLAgent$*")
NOMI_SERVIZI = {"W3SVC": "IIS (sito web)", "MSSQLSERVER": "SQL Server", "SQLSERVERAGENT": "SQL Server Agent"}

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
function D($d) { if ($d -and $d.Year -gt 2000) { $d.ToString('s') } else { $null } }
$t = @(Get-ScheduledTask | Where-Object { $_.TaskPath -like '\PortaleNovicrom*' -or $_.TaskName -like 'PortaleNovicrom*' -or $_.TaskName -like 'Portale Hub*' } | ForEach-Object {
  $i = $_ | Get-ScheduledTaskInfo
  [pscustomobject]@{ nome = $_.TaskName; percorso = $_.TaskPath; stato = [string]$_.State; ultimo = (D $i.LastRunTime); esito = [int64]$i.LastTaskResult; prossimo = (D $i.NextRunTime) }
})
$s = @(Get-Service -Name __SERVIZI__ | ForEach-Object { [pscustomobject]@{ nome = $_.Name; descrizione = $_.DisplayName; stato = [string]$_.Status; avvio = [string]$_.StartType } })
[pscustomobject]@{ attivita = $t; servizi = $s } | ConvertTo-Json -Depth 4 -Compress
"""

_LIVELLO_RE = re.compile(r"\b(ERROR|CRITICAL)\b|Traceback \(most recent call last\)")
_DATA_RE = re.compile(r"^\[?(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})")


def _powershell() -> dict:
    script = _PS.replace("__SERVIZI__", ",".join(f"'{s}'" for s in SERVIZI))
    codificato = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", codificato],
                       capture_output=True, text=True, timeout=90,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    testo = (p.stdout or "").strip()
    if not testo:
        raise RuntimeError((p.stderr or "PowerShell senza risposta").strip()[:300])
    dati = json.loads(testo)
    for chiave in ("attivita", "servizi"):  # un solo elemento: ConvertTo-Json non fa la lista
        if isinstance(dati.get(chiave), dict):
            dati[chiave] = [dati[chiave]]
        dati[chiave] = dati.get(chiave) or []
    return dati


def valuta_attivita(a: dict) -> tuple[str, str]:
    """(stato, testo) per un'attività di Windows: ok, warn, fail, skip."""
    if (a.get("stato") or "").lower() == "disabled":
        return "skip", "disattivata"
    esito = int(a.get("esito") or 0) & 0xFFFFFFFF
    if esito in ESITI_OK:
        return "ok", ESITI_OK[esito]
    if esito in ESITI_AVVISO:
        return "warn", ESITI_AVVISO[esito]
    return "fail", f"errore 0x{esito:X}"


def valuta_servizio(s: dict) -> tuple[str, str]:
    stato, avvio = (s.get("stato") or "").lower(), (s.get("avvio") or "").lower()
    if stato == "running":
        return "ok", "in esecuzione"
    if avvio == "disabled":
        return "skip", "disattivato"
    if avvio == "manual":
        return "warn", "fermo (avvio manuale)"
    return "fail", "fermo"


def nome_servizio(s: dict) -> str:
    nome = s.get("nome") or ""
    if nome.upper().startswith("MSSQL$"):
        return f"SQL Server ({nome[6:]})"
    if nome.upper().startswith("SQLAGENT$"):
        return f"SQL Server Agent ({nome[9:]})"
    return NOMI_SERVIZI.get(nome.upper(), s.get("descrizione") or nome)


def errori_nei_log(cartella: Path | None = None, adesso: float | None = None) -> list[dict]:
    """Per ogni file .log toccato nelle ultime 24 ore: errori nelle ultime 24 ore e ultime righe."""
    cartella = Path(cartella or getattr(settings, "LOG_DIR", "") or "")
    if not cartella.is_dir():
        return []
    adesso = adesso or time.time()
    da = datetime.fromtimestamp(adesso) - timedelta(hours=24)
    out = []
    with os.scandir(cartella) as it:
        files = [e for e in it if e.is_file() and e.name.lower().endswith(".log")]
    for e in files:
        st = e.stat()
        if adesso - st.st_mtime > 24 * 3600 or st.st_size == 0:
            continue
        try:
            with open(e.path, "rb") as fh:
                if st.st_size > BYTE_LETTI_PER_FILE:
                    fh.seek(st.st_size - BYTE_LETTI_PER_FILE)
                    fh.readline()
                righe = fh.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            continue
        conta, ultime, data_corrente = 0, [], None
        in_traceback, gia_contato = False, 0
        for riga in righe:
            m = _DATA_RE.match(riga)
            if m:
                try:
                    data_corrente = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    pass
            if data_corrente is not None and data_corrente < da:
                in_traceback = False
                continue
            if _LIVELLO_RE.search(riga) and "Traceback" not in riga:   # riga ERROR/CRITICAL con il messaggio
                conta += 1
                ultime.append(riga.strip()[:240])
                gia_contato = 6        # il Traceback che segue è lo stesso errore
            elif "Traceback (most recent call last)" in riga:
                in_traceback = True
                if not gia_contato:
                    conta += 1
            elif in_traceback and riga and not riga[0].isspace() and not riga.startswith("During handling"):
                in_traceback = False   # la riga dell'eccezione chiude il Traceback: è quella utile
                if not gia_contato:
                    ultime.append(riga.strip()[:240])
            gia_contato = max(0, gia_contato - 1)
            ultime = ultime[-RIGHE_TENUTE:]
        if conta:
            out.append({"file": e.name, "errori": conta, "ultime": ultime,
                        "modificato": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="minutes"),
                        "parziale": st.st_size > BYTE_LETTI_PER_FILE})
    out.sort(key=lambda x: -x["errori"])
    return out


def raccogli() -> dict:
    """Fotografia completa, salvata in cache. Chiamata dal lavoro ogni 10 minuti."""
    foto: dict = {"quando": timezone.now().isoformat(), "windows": platform.system() == "Windows",
                  "attivita": [], "servizi": [], "log": [], "errori_raccolta": []}
    if foto["windows"]:
        try:
            foto.update(_powershell())
        except Exception as exc:  # noqa: BLE001
            foto["errori_raccolta"].append(f"attività e servizi non letti: {exc}"[:300])
    try:
        foto["log"] = errori_nei_log()
    except Exception as exc:  # noqa: BLE001
        foto["errori_raccolta"].append(f"log non letti: {exc}"[:300])
    cache.set(CACHE_KEY, foto, CACHE_TTL)
    return foto


def _data_breve(valore) -> str:
    try:
        return datetime.fromisoformat(valore).strftime("%d/%m/%Y %H:%M") if valore else "—"
    except (TypeError, ValueError):
        return str(valore)


def ultima_foto() -> dict | None:
    foto = cache.get(CACHE_KEY)
    if not foto:
        return None
    try:
        quando = datetime.fromisoformat(foto["quando"])
        foto["eta_min"] = int((timezone.now() - quando).total_seconds() // 60)
    except (KeyError, ValueError):
        foto["eta_min"] = None
    for a in foto.get("attivita") or []:
        a["valutazione"], a["testo"] = valuta_attivita(a)
        for k in ("ultimo", "prossimo"):
            a[k + "_txt"] = _data_breve(a.get(k))
    for f in foto.get("log") or []:
        f["modificato_txt"] = _data_breve(f.get("modificato"))
    for s in foto.get("servizi") or []:
        s["valutazione"], s["testo"] = valuta_servizio(s)
        s["etichetta"] = nome_servizio(s)
    return foto
