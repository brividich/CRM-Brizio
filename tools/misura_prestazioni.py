#!/usr/bin/env python
"""Misura di velocità e stabilità di NOVICROM HUB in produzione - SOLA LETTURA.

Raccoglie, senza scrivere nulla sul server:

1. **Processi** (Waitress, qcluster, IIS, SQL Server): memoria, thread, handle e uso di CPU
   su due fotografie a distanza di qualche secondo (PowerShell/CIM, anche da remoto).
2. **Database** (profilo ``.env.prod_readonly``, utenza ``db_datareader``): richieste lente e
   errori già registrati dal portale (``monitoring_issueoccurrence``), lavori pianificati
   django-q falliti o in ritardo, flussi di automazione in errore, cache su tabella, sessioni
   per programma, attese, query più costose (plan cache e Query Store), indici mancanti o
   inutili, tabelle più grandi.
3. **Log di IIS** (facoltativo, ``--iis-log-dir``): tempi delle pagine più usate
   (numero di richieste, media, mediana, 95° percentile, oltre 3 secondi, errori 5xx) per
   pagina, per ora e per giorno.
4. **Log dell'applicazione** (facoltativo, ``--log-dir``): errori ricorrenti raggruppati per
   file, logger, classe dell'eccezione e punto del codice.

Garanzie:

- solo ``SELECT``: una barriera lato client rifiuta ogni altra istruzione, la connessione è
  aperta in sola lettura, ``READ UNCOMMITTED`` (non blocca e non viene bloccata),
  ``LOCK_TIMEOUT`` 5 s, ``DEADLOCK_PRIORITY LOW`` e **timeout per ogni query** (``--timeout``);
- una sezione che fallisce (permesso mancante, timeout) viene annotata e si passa alla successiva;
- il risultato è scritto man mano in ``--out-dir`` (un file ``.json`` e un riassunto ``.txt``):
  nessun altro file viene creato, sul server non si scrive nulla;
- **niente dati personali nel risultato**: solo nomi di rotta/vista, tempi, conteggi, testo delle
  query senza valori (stringhe e numeri sostituiti da ``?``), classi di eccezione e punti del
  codice. Non vengono letti nomi utente, indirizzi IP, messaggi di errore o parametri degli URL;
  in chiusura un ultimo passaggio sostituisce comunque qualunque cosa somigli a una mail o a un IP.

Uso (dalla macchina di sviluppo, con l'ambiente Python del portale)::

    python tools\\misura_prestazioni.py --env-file "C:\\percorso\\.env.prod_readonly" --out-dir C:\\Temp\\hub-misura

Sul server, per i soli processi (non serve il database)::

    python tools\\misura_prestazioni.py --solo processi --server . --out-dir C:\\Temp\\hub-misura

Dettagli: docs/ai/06_TESTING_AND_QUALITY_GATES.md, sezione «Misura di velocità e stabilità in produzione».
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import pickle
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEZIONI = ("processi", "db", "iis", "log")
SOGLIA_LENTA_MS = 3000

# ── Pulizia: nel risultato non deve finire nessun dato personale ────────────────────────────────────────

_RE_STRINGA_SQL = re.compile(r"N?'(?:[^']|'')*'")
_RE_NUMERO = re.compile(r"(?<![A-Za-z_@#\[])\b\d+(?:\.\d+)?\b")
_RE_LISTA = re.compile(r"\(\s*(?:\?|@P\d+|%s)(?:\s*,\s*(?:\?|@P\d+|%s))+\s*\)")
_RE_SPAZI = re.compile(r"\s+")
_RE_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_RE_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_RE_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_RE_FRAME = re.compile(r'File "([^"]+)", line (\d+), in ([A-Za-z_<>][\w<>.]*)')
_RE_CLASSE_ECCEZIONE = re.compile(r"^((?:[A-Za-z_]\w*\.)*[A-Z]\w*(?:Error|Exception|Warning|Exit|Interrupt|Violation|Timeout|Denied|Invalid|NotFound|DoesNotExist|Forbidden|Failure|Fault))\b")
_RE_SCRITTURA = re.compile(
    r"\b(insert|update|delete|merge|truncate|drop|alter|create|grant|revoke|backup|restore|exec|execute|dbcc|kill|shutdown|into)\b",
    re.IGNORECASE,
)


def pulisci_sql(testo: str | None, limite: int = 700) -> str:
    """Testo di una query senza valori: stringhe e numeri diventano ``?``."""
    s = _RE_STRINGA_SQL.sub("?", str(testo or ""))
    s = _RE_NUMERO.sub("?", s)
    s = _RE_SPAZI.sub(" ", s).strip()
    s = _RE_LISTA.sub("(?..)", s)
    return s[:limite]


def pulisci_percorso(url: str | None) -> str:
    """Percorso di una pagina senza parametri né identificativi: ``/anagrafica/dipendenti/N/``."""
    percorso = str(url or "").split("?", 1)[0].split("#", 1)[0]
    if re.fullmatch(r"check:[a-z0-9_.:-]{1,80}", percorso):
        return percorso                # controllo periodico del monitoraggio (nome del check, non un dato personale)
    if "://" in percorso:
        percorso = "/" + percorso.split("://", 1)[1].split("/", 1)[-1] if "/" in percorso.split("://", 1)[1] else "/"
    parti = []
    for pezzo in percorso.split("/"):
        if not pezzo:
            parti.append(pezzo)
        elif pezzo.isdigit():
            parti.append("N")
        elif _RE_UUID.fullmatch(pezzo):
            parti.append("U")
        elif len(pezzo) >= 20 and re.fullmatch(r"[A-Za-z0-9_\-=.~%:]+", pezzo):
            parti.append("T")          # token opaco (link di approvazione, QR)
        elif re.search(r"[@%]|\s", pezzo):
            parti.append("*")          # potrebbe contenere un nome o una mail
        else:
            parti.append(re.sub(r"\d+", "N", pezzo)[:60])
    return "/".join(parti)[:160] or "/"


def punto_del_codice(traccia: str | None) -> dict:
    """Da un traceback tiene solo classe dell'eccezione e ultimi punti del codice del portale.

    Il messaggio dell'eccezione (che può contenere valori) non viene conservato.
    """
    testo = str(traccia or "")
    frame = []
    for percorso, riga, funzione in _RE_FRAME.findall(testo):
        p = percorso.replace("\\", "/")
        if "site-packages" in p or "/Lib/" in p or "/lib/python" in p:
            continue
        frame.append(f"{p.split('/django_app/', 1)[-1] if '/django_app/' in p else p.rsplit('/', 2)[-1]}:{riga} {funzione}")
    classe = ""
    for riga in reversed(testo.strip().splitlines()):
        riga = riga.strip()
        m = _RE_CLASSE_ECCEZIONE.match(riga)
        if m:
            classe = m.group(1)
            break
    return {"classe": classe[:120], "codice": " <- ".join(reversed(frame[-3:]))[:300]}


def separa_controlli(gruppi: list[dict]) -> tuple[list[dict], list[dict]]:
    """Divide i gruppi di occorrenze in (errori veri, controlli di salute in avviso)."""
    controlli = [g for g in gruppi if str(g.get("pagina") or "").strip().startswith("check:")]
    return [g for g in gruppi if g not in controlli], controlli


def cause_dei_flussi(giri, azioni) -> dict:
    """Per ogni flusso, le cause dei giri in errore: {flusso: Counter(causa)}.

    Un giro va in errore in due modi: eccezione del motore (traccia sul giro) oppure una o più azioni in errore
    (il giro dice solo «N action in errore» e la traccia sta sulla riga dell'azione). Senza guardare le azioni
    il secondo caso usciva come «errore senza traccia». Mai i messaggi: solo classe, punto del codice, tipo di azione.
    """
    per_giro = defaultdict(list)
    for a in azioni or []:
        per_giro[a.get("giro")].append(a)
    cause = defaultdict(Counter)
    for r in giri or []:
        nome = str(r.get("flusso") or r.get("sorgente") or "?")[:120]
        punto = punto_del_codice(r.get("traccia"))
        del_giro = per_giro.get(r.get("giro")) or []
        if punto["classe"] or punto["codice"] or not del_giro:
            cause[nome][f"{punto['classe'] or 'errore senza traccia'} @ {punto['codice'] or '?'}"] += 1
            continue
        for a in del_giro:
            p = punto_del_codice(a.get("traccia"))
            tipo = re.sub(r"[^A-Za-z0-9_]", "", str(a.get("azione") or "?"))[:40]
            cause[nome][f"azione {tipo}: {p['classe'] or 'in errore senza eccezione'} @ {p['codice'] or '?'}"] += 1
    return cause


def passata_finale(valore):
    """Ultima rete: sostituisce qualunque cosa somigli a una mail o a un indirizzo IP."""
    if isinstance(valore, str):
        return _RE_IP.sub("<ip>", _RE_MAIL.sub("<mail>", valore))
    if isinstance(valore, dict):
        return {passata_finale(k) if isinstance(k, str) else k: passata_finale(v) for k, v in valore.items()}
    if isinstance(valore, (list, tuple)):
        return [passata_finale(v) for v in valore]
    return valore


def percentile(valori: list[float], p: float) -> float:
    if not valori:
        return 0.0
    ordinati = sorted(valori)
    k = (len(ordinati) - 1) * p
    basso = int(k)
    alto = min(basso + 1, len(ordinati) - 1)
    return ordinati[basso] + (ordinati[alto] - ordinati[basso]) * (k - basso)


def riassunto_tempi(valori: list[float]) -> dict:
    if not valori:
        return {"n": 0}
    return {
        "n": len(valori),
        "media_ms": round(statistics.fmean(valori)),
        "mediana_ms": round(percentile(valori, 0.5)),
        "p95_ms": round(percentile(valori, 0.95)),
        "max_ms": round(max(valori)),
        "oltre_3s": sum(1 for v in valori if v >= SOGLIA_LENTA_MS),
    }


# ── Uscita progressiva ──────────────────────────────────────────────────────────────────────────────────

class Risultato:
    def __init__(self, cartella: Path, marca: str):
        cartella.mkdir(parents=True, exist_ok=True)
        self.json_path = cartella / f"misura_{marca}.json"
        self.txt_path = cartella / f"misura_{marca}.txt"
        self.dati: dict = {"strumento": "tools/misura_prestazioni.py", "quando": datetime.now().isoformat(timespec="seconds"),
                           "sezioni": {}, "note": []}
        self._txt = open(self.txt_path, "w", encoding="utf-8")

    def riga(self, testo: str = "") -> None:
        testo = passata_finale(testo)
        print(testo)
        self._txt.write(testo + "\n")
        self._txt.flush()

    def titolo(self, testo: str) -> None:
        self.riga()
        self.riga(f"== {testo} ==")

    def nota(self, testo: str) -> None:
        self.dati["note"].append(testo)
        self.riga(f"  [nota] {testo}")

    def salva(self, nome: str, valore) -> None:
        self.dati["sezioni"][nome] = valore
        tmp = self.json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(passata_finale(self.dati), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        os.replace(tmp, self.json_path)

    def chiudi(self) -> None:
        self.salva("fine", datetime.now().isoformat(timespec="seconds"))
        self._txt.close()


# ── Processi (PowerShell / CIM) ─────────────────────────────────────────────────────────────────────────

_PS_PROCESSI = r"""
$ErrorActionPreference = 'Stop'
# Senza questa riga PowerShell scrive l'avanzamento delle letture remote sul canale degli errori
# (in formato CLIXML) e la sezione sembrava fallita anche quando il problema era un altro.
$ProgressPreference = 'SilentlyContinue'
# Risposta ed errori sempre in UTF-8: con la pagina di codici della console le lettere accentate
# dei messaggi di Windows in italiano facevano fallire la lettura.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$p = @{}
$via = 'locale'
if ('__SERVER__' -ne '') {
  # Prima WinRM (WSMan); se sul server non è attivo si riprova con DCOM, quello di WMI classico.
  try { $sessione = New-CimSession -ComputerName '__SERVER__' -OperationTimeoutSec 30; $via = 'WinRM' }
  catch {
    $primo = $_.Exception.Message
    try { $sessione = New-CimSession -ComputerName '__SERVER__' -OperationTimeoutSec 30 -SessionOption (New-CimSessionOption -Protocol Dcom); $via = 'DCOM' }
    catch { throw ("WinRM: " + $primo + " | DCOM: " + $_.Exception.Message) }
  }
  $p.CimSession = $sessione
}
function Foto {
  Get-CimInstance Win32_Process @p -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='w3wp.exe' OR Name='sqlservr.exe' OR Name='waitress-serve.exe'" | ForEach-Object {
    $proc = $_
    $c = [string]$proc.CommandLine
    $ruolo = if ($proc.Name -notlike 'python*' -and $proc.Name -notlike 'waitress*') { [string]$proc.Name }
      elseif ($c -match 'waitress') { 'web (Waitress)' }
      elseif ($c -match 'qcluster') { 'qcluster (lavori pianificati)' }
      elseif ($c -match 'registro_log') { 'registro log' }
      elseif ($c -match 'collector') { 'collector CNC' }
      elseif ($c -match 'manage\.py\s+([a-z_]+)') { 'comando ' + $Matches[1] }
      elseif ($c) { 'python (altro)' }
      else { 'python (riga di comando non leggibile)' }
    [pscustomobject]@{
      nome = $proc.Name; ruolo = $ruolo; pid = [int]$proc.ProcessId; ppid = [int]$proc.ParentProcessId
      memoria_mb = [math]::Round($proc.WorkingSetSize / 1MB); privata_mb = [math]::Round($proc.PrivatePageCount / 1MB)
      thread = [int]$proc.ThreadCount; handle = [int]$proc.HandleCount
      cpu_s = [math]::Round(($proc.KernelModeTime + $proc.UserModeTime) / 1e7, 1)
      avviato = if ($proc.CreationDate) { $proc.CreationDate.ToString('s') } else { $null }
    }
  }
}
$a = @(Foto)
Start-Sleep -Seconds __SECONDI__
$b = @(Foto)
$os = Get-CimInstance Win32_OperatingSystem @p
$cs = Get-CimInstance Win32_ComputerSystem @p
$cpu = @(Get-CimInstance Win32_Processor @p)
$pf = @(Get-CimInstance Win32_PageFileUsage @p)
[pscustomobject]@{
  prima = $a; dopo = $b; secondi = __SECONDI__; via = $via
  ram_totale_mb = [math]::Round($os.TotalVisibleMemorySize / 1KB); ram_libera_mb = [math]::Round($os.FreePhysicalMemory / 1KB)
  ultimo_avvio = $os.LastBootUpTime.ToString('s'); processori_logici = [int]$cs.NumberOfLogicalProcessors
  carico_cpu_pct = [math]::Round((($cpu | Measure-Object -Property LoadPercentage -Average).Average), 0)
  paging_usato_mb = [int](($pf | Measure-Object -Property CurrentUsage -Sum).Sum); paging_totale_mb = [int](($pf | Measure-Object -Property AllocatedBaseSize -Sum).Sum)
} | ConvertTo-Json -Depth 5 -Compress
"""


_RE_CLIXML_ERRORE = re.compile(r'<S S="Error">(.*?)</S>', re.DOTALL)
_RE_CLIXML_CODICE = re.compile(r"_x([0-9A-Fa-f]{4})_")
_RE_RIGA_POSIZIONE = re.compile(r"^(?:At line:|In riga:|\+|CategoryInfo|FullyQualifiedErrorId|\s*~)")


def errore_powershell(stderr: str | None) -> str:
    """Il messaggio vero dentro l'errore di PowerShell.

    Con ``-EncodedCommand`` PowerShell scrive gli errori in CLIXML: le righe utili sono
    quelle con ``S="Error"``; il resto è avanzamento e posizione nello script.
    """
    testo = str(stderr or "")
    if "CLIXML" in testo:
        righe = []
        for pezzo in _RE_CLIXML_ERRORE.findall(testo):
            pezzo = _RE_CLIXML_CODICE.sub(lambda m: chr(int(m.group(1), 16)), pezzo)
            pezzo = pezzo.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&")
            for riga in pezzo.splitlines():
                riga = riga.strip()
                if riga and not _RE_RIGA_POSIZIONE.match(riga):
                    righe.append(riga)
        testo = " ".join(righe) or "PowerShell ha risposto solo con l'avanzamento, senza errore leggibile"
    return _RE_SPAZI.sub(" ", testo).strip()[:400] or "PowerShell senza risposta"


def misura_processi(out: Risultato, server: str, secondi: int) -> None:
    out.titolo(f"Processi su {'questa macchina' if not server else server} (due fotografie a {secondi} s)")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]*", server):
        out.nota("nome del server non valido: sezione saltata")
        return
    script = _PS_PROCESSI.replace("__SERVER__", server).replace("__SECONDI__", str(int(secondi)))
    codificato = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", codificato],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=secondi + 120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        testo = (p.stdout or "").strip()
        if not testo:
            raise RuntimeError(errore_powershell(p.stderr))
        dati = json.loads(testo)
    except Exception as exc:  # noqa: BLE001
        out.nota(f"processi non letti ({type(exc).__name__}: {str(exc)[:400]}). Da remoto serve WinRM oppure DCOM e un utente "
                 "amministratore del server; in alternativa lanciare sul server: --solo processi --server .")
        out.salva("processi", {"errore": type(exc).__name__, "messaggio": str(exc)[:400]})
        return
    for chiave in ("prima", "dopo"):
        if isinstance(dati.get(chiave), dict):
            dati[chiave] = [dati[chiave]]
        dati[chiave] = dati.get(chiave) or []
    prima = {x["pid"]: x for x in dati["prima"]}
    righe = []
    for x in dati["dopo"]:
        delta = max(0.0, float(x["cpu_s"]) - float(prima.get(x["pid"], x)["cpu_s"]))
        x["cpu_pct_di_un_core"] = round(100 * delta / max(1, int(dati["secondi"])))
        x["ruolo"] = str(x.get("ruolo") or x.get("nome") or "?")
        righe.append(x)
    righe.sort(key=lambda x: (-x["memoria_mb"]))
    riepilogo = defaultdict(lambda: {"processi": 0, "memoria_mb": 0, "privata_mb": 0, "thread": 0, "cpu_pct_di_un_core": 0})
    for x in righe:
        r = riepilogo[x["ruolo"]]
        r["processi"] += 1
        for k in ("memoria_mb", "privata_mb", "thread", "cpu_pct_di_un_core"):
            r[k] += x[k]
    macchina = {k: dati.get(k) for k in ("ram_totale_mb", "ram_libera_mb", "ultimo_avvio", "processori_logici",
                                         "carico_cpu_pct", "paging_usato_mb", "paging_totale_mb")}
    if server:
        out.riga(f"  letti da remoto via {dati.get('via') or '?'}")
    out.riga(f"  macchina: RAM {macchina['ram_totale_mb']} MB, libera {macchina['ram_libera_mb']} MB; "
             f"{macchina['processori_logici']} processori logici, carico {macchina['carico_cpu_pct']}%; "
             f"paging {macchina['paging_usato_mb']}/{macchina['paging_totale_mb']} MB; avviata il {macchina['ultimo_avvio']}")
    out.riga(f"  {'ruolo':38} {'n':>3} {'mem MB':>8} {'priv MB':>8} {'thread':>7} {'CPU %core':>10}")
    for ruolo, r in sorted(riepilogo.items(), key=lambda kv: -kv[1]["memoria_mb"]):
        out.riga(f"  {ruolo:38} {r['processi']:>3} {r['memoria_mb']:>8} {r['privata_mb']:>8} {r['thread']:>7} {r['cpu_pct_di_un_core']:>10}")
    out.riga("  dettaglio (pid, ruolo, memoria MB, privata MB, thread, handle, CPU % di un core, avviato):")
    for x in righe:
        out.riga(f"    {x['pid']:>7} {x['ruolo']:38} {x['memoria_mb']:>6} {x['privata_mb']:>6} {x['thread']:>4} {x['handle']:>6} "
                 f"{x['cpu_pct_di_un_core']:>4}%  {x.get('avviato') or ''}")
    out.salva("processi", {"macchina": macchina, "per_ruolo": riepilogo, "dettaglio": righe})


# ── Database ────────────────────────────────────────────────────────────────────────────────────────────

def leggi_env(percorso: Path) -> dict:
    valori = {}
    for riga in percorso.read_text(encoding="utf-8-sig").splitlines():
        riga = riga.strip()
        if not riga or riga.startswith("#") or "=" not in riga:
            continue
        chiave, valore = riga.split("=", 1)
        valori[chiave.strip()] = valore.strip().strip('"').strip("'")
    return valori


def _si(valore: str) -> bool:
    return str(valore or "").strip().lower() in {"1", "true", "yes", "on"}


def _datetimeoffset_in_utc(valore):
    """``datetimeoffset`` di SQL Server (le date di Django) -> ``datetime`` senza fuso, in UTC."""
    if valore is None:
        return None
    anno, mese, giorno, ora, minuto, secondo, frazione, fuso_h, fuso_m = struct.unpack("<6hI2h", valore)
    return datetime(anno, mese, giorno, ora, minuto, secondo, frazione // 1000) - timedelta(hours=fuso_h, minutes=fuso_m)


class Db:
    """Connessione di sola lettura con timeout per query e barriera sulle scritture."""

    def __init__(self, env: dict, timeout: int):
        import pyodbc  # dipendenza del portale (requirements.txt)

        self.pyodbc = pyodbc
        host, nome = env.get("PRODRO_DB_HOST", ""), env.get("PRODRO_DB_NAME", "")
        if not host or not nome:
            raise RuntimeError("nel file mancano PRODRO_DB_HOST e/o PRODRO_DB_NAME")
        pezzi = [
            f"DRIVER={{{env.get('PRODRO_DB_DRIVER') or 'ODBC Driver 18 for SQL Server'}}}",
            f"SERVER={host}", f"DATABASE={{{nome}}}",
            f"TrustServerCertificate={'yes' if _si(env.get('PRODRO_DB_TRUST_CERT')) else 'no'}",
            "APP=HUB-misura-prestazioni", "ApplicationIntent=ReadOnly",
        ]
        if env.get("PRODRO_DB_ENCRYPT"):
            pezzi.append(f"Encrypt={'yes' if _si(env.get('PRODRO_DB_ENCRYPT')) else 'no'}")
        if env.get("PRODRO_DB_USER"):
            pezzi += [f"UID={env['PRODRO_DB_USER']}", f"PWD={{{env.get('PRODRO_DB_PASSWORD', '')}}}"]
        else:
            pezzi.append("Trusted_Connection=yes")
        self.conn = pyodbc.connect(";".join(pezzi), timeout=15, autocommit=True, readonly=True)
        self.conn.timeout = int(timeout)
        self.conn.add_output_converter(-155, _datetimeoffset_in_utc)   # datetimeoffset: pyodbc non lo legge da solo
        cur = self.conn.cursor()
        cur.execute("SET TRANSACTION ISOLATION LEVEL READ UNCOMMITTED; SET LOCK_TIMEOUT 5000; SET DEADLOCK_PRIORITY LOW; SET NOCOUNT ON;")
        cur.close()

    def leggi(self, sql: str, parametri=()) -> list[dict]:
        testo = sql.strip()
        if not re.match(r"(?is)^(select|with)\b", testo) or _RE_SCRITTURA.search(_RE_STRINGA_SQL.sub("''", testo)) or ";" in testo:
            raise RuntimeError("istruzione rifiutata: lo strumento esegue solo SELECT")
        cur = self.conn.cursor()
        try:
            cur.execute(testo, *parametri)
            colonne = [c[0] for c in cur.description]
            return [dict(zip(colonne, r)) for r in cur.fetchall()]
        finally:
            cur.close()

    def chiudi(self) -> None:
        try:
            self.conn.close()
        except Exception:  # noqa: BLE001
            pass


def _sezione(out: Risultato, db: Db, nome: str, sql: str, parametri=()) -> list[dict] | None:
    """Esegue una lettura; se fallisce (permesso, timeout) lo annota e restituisce ``None``."""
    t0 = time.perf_counter()
    try:
        righe = db.leggi(sql, parametri)
    except Exception as exc:  # noqa: BLE001
        stato = str(exc.args[0]) if getattr(exc, "args", None) else ""
        testo = str(exc).lower()
        if "hyt00" in stato.lower() or "timeout" in testo:
            motivo = "timeout"
        elif "permission" in testo or "(229)" in testo or "(297)" in testo or "(300)" in testo or "autorizzazione" in testo:
            motivo = "permesso mancante"
        elif "(208)" in testo or "invalid object name" in testo:
            motivo = "tabella o vista non presente"
        else:
            motivo = type(exc).__name__ + (f" {stato}" if re.fullmatch(r"[0-9A-Z]{5}", stato) else "")
        out.nota(f"{nome}: non letto ({motivo}) dopo {time.perf_counter() - t0:.1f} s")
        out.salva(nome, {"errore": motivo})
        return None
    return righe


_ATTESE_INNOCUE = (
    "'SLEEP_TASK','BROKER_TASK_STOP','BROKER_TO_FLUSH','SQLTRACE_BUFFER_FLUSH','CLR_AUTO_EVENT','CLR_MANUAL_EVENT',"
    "'LAZYWRITER_SLEEP','CHECKPOINT_QUEUE','WAITFOR','XE_TIMER_EVENT','XE_DISPATCHER_WAIT','FT_IFTS_SCHEDULER_IDLE_WAIT',"
    "'LOGMGR_QUEUE','REQUEST_FOR_DEADLOCK_SEARCH','BROKER_EVENTHANDLER','BROKER_RECEIVE_WAITFOR','DIRTY_PAGE_POLL',"
    "'HADR_FILESTREAM_IOMGR_IOCOMPLETION','SP_SERVER_DIAGNOSTICS_SLEEP','QDS_PERSIST_TASK_MAIN_LOOP_SLEEP',"
    "'QDS_CLEANUP_STALE_QUERIES_TASK_MAIN_LOOP_SLEEP','QDS_ASYNC_QUEUE','SOS_WORK_DISPATCHER','ONDEMAND_TASK_QUEUE',"
    "'DISPATCHER_QUEUE_SEMAPHORE','XE_DISPATCHER_JOIN','BROKER_TRANSMITTER','PWAIT_ALL_COMPONENTS_INITIALIZED',"
    "'KSOURCE_WAKEUP','RESOURCE_QUEUE','SLEEP_SYSTEMTASK','SLEEP_DBSTARTUP','SNI_HTTP_ACCEPT','PREEMPTIVE_XE_GETTARGETSTATE',"
    "'PWAIT_EXTENSIBILITY_CLEANUP_TASK','STARTUP_DEPENDENCY_MANAGER','VDI_CLIENT_OTHER','SLEEP_MASTERDBREADY'"
)

_SQL_PLAN_CACHE = """
SELECT TOP ({n}) qs.execution_count AS esecuzioni,
       CAST(qs.total_worker_time / 1000.0 AS bigint) AS cpu_totale_ms,
       CAST(qs.total_elapsed_time / 1000.0 AS bigint) AS durata_totale_ms,
       CAST(qs.total_elapsed_time / 1000.0 / NULLIF(qs.execution_count, 0) AS decimal(18, 1)) AS durata_media_ms,
       CAST(qs.max_elapsed_time / 1000.0 AS bigint) AS durata_max_ms,
       CAST(qs.total_logical_reads / NULLIF(qs.execution_count, 0) AS bigint) AS letture_medie,
       CAST(qs.total_rows / NULLIF(qs.execution_count, 0) AS bigint) AS righe_medie,
       qs.creation_time AS piano_dal, qs.last_execution_time AS ultima,
       SUBSTRING(st.text, qs.statement_start_offset / 2 + 1,
                 (CASE WHEN qs.statement_end_offset = -1 THEN DATALENGTH(st.text) ELSE qs.statement_end_offset END
                  - qs.statement_start_offset) / 2 + 1) AS testo
FROM sys.dm_exec_query_stats qs
CROSS APPLY sys.dm_exec_sql_text(qs.sql_handle) st
CROSS APPLY sys.dm_exec_plan_attributes(qs.plan_handle) pa
WHERE pa.attribute = 'dbid' AND CAST(pa.value AS int) = DB_ID() AND st.text NOT LIKE '%sys.dm[_]%' {filtro}
ORDER BY {ordine} DESC
"""

_SQL_QUERY_STORE = """
SELECT TOP ({n}) q.query_id AS id_query, SUM(rs.count_executions) AS esecuzioni,
       CAST(SUM(rs.avg_duration * rs.count_executions) / 1000.0 AS bigint) AS durata_totale_ms,
       CAST(SUM(rs.avg_duration * rs.count_executions) / NULLIF(SUM(rs.count_executions), 0) / 1000.0 AS decimal(18, 1)) AS durata_media_ms,
       CAST(MAX(rs.max_duration) / 1000.0 AS bigint) AS durata_max_ms,
       CAST(SUM(rs.avg_cpu_time * rs.count_executions) / 1000.0 AS bigint) AS cpu_totale_ms,
       CAST(SUM(rs.avg_logical_io_reads * rs.count_executions) / NULLIF(SUM(rs.count_executions), 0) AS bigint) AS letture_medie,
       SUM(CASE WHEN rs.execution_type <> 0 THEN rs.count_executions ELSE 0 END) AS interrotte_o_in_errore,
       MAX(CAST(qt.query_sql_text AS nvarchar(4000))) AS testo
FROM sys.query_store_runtime_stats rs
JOIN sys.query_store_runtime_stats_interval i ON i.runtime_stats_interval_id = rs.runtime_stats_interval_id
JOIN sys.query_store_plan p ON p.plan_id = rs.plan_id
JOIN sys.query_store_query q ON q.query_id = p.query_id
JOIN sys.query_store_query_text qt ON qt.query_text_id = q.query_text_id
WHERE i.start_time >= DATEADD(day, -{giorni}, SYSUTCDATETIME())
GROUP BY q.query_id
{having}
ORDER BY {ordine} DESC
"""


def _stampa_query(out: Risultato, righe: list[dict], quante: int = 12) -> list[dict]:
    pulite = []
    for r in righe:
        r = dict(r)
        r["testo"] = pulisci_sql(r.get("testo"))
        pulite.append(r)
    for r in pulite[:quante]:
        out.riga(f"    {r.get('esecuzioni') or 0:>9} esec | media {float(r.get('durata_media_ms') or 0):>9.1f} ms | max {r.get('durata_max_ms') or 0:>7} ms | "
                 f"totale {int(r.get('durata_totale_ms') or 0) // 1000:>6} s | cpu {int(r.get('cpu_totale_ms') or 0) // 1000:>6} s | letture {r.get('letture_medie') or 0}")
        out.riga(f"        {r['testo'][:260]}")
    return pulite


def _ora_locale(dt: datetime) -> datetime:
    """I momenti nel database sono in UTC: li porta all'ora italiana se il fuso è disponibile."""
    try:
        from zoneinfo import ZoneInfo

        return dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo("Europe/Rome")).replace(tzinfo=None)
    except Exception:  # noqa: BLE001
        return dt + timedelta(hours=1)


def _spacchetta_risultato_q(valore) -> str:
    """Il risultato di un task django-q è una stringa serializzata: si accettano solo tipi semplici."""
    if not valore:
        return ""

    class SoloSemplici(pickle.Unpickler):
        def find_class(self, modulo, nome):  # noqa: ARG002
            raise pickle.UnpicklingError("tipo non ammesso")

    try:
        oggetto = SoloSemplici(io.BytesIO(base64.b64decode(str(valore)))).load()
    except Exception:  # noqa: BLE001
        return ""
    return oggetto if isinstance(oggetto, str) else ""


def misura_db(out: Risultato, env_file: Path, giorni: int, timeout: int) -> None:
    out.titolo(f"Database (sola lettura, timeout {timeout} s a query, ultimi {giorni} giorni)")
    try:
        db = Db(leggi_env(env_file), timeout)
    except Exception as exc:  # noqa: BLE001
        out.nota(f"connessione non riuscita ({type(exc).__name__}): controllare --env-file e la raggiungibilità del server")
        out.salva("db", {"errore": type(exc).__name__})
        return
    try:
        _db_istanza(out, db)
        _db_portale(out, db, giorni)
        _db_lavori(out, db, giorni)
        _db_cache(out, db)
        _db_query(out, db, giorni)
        _db_indici_tabelle(out, db)
    finally:
        db.chiudi()


def _db_istanza(out: Risultato, db: Db) -> None:
    out.riga("- istanza")
    righe = _sezione(out, db, "istanza", """
        SELECT CAST(SERVERPROPERTY('Edition') AS nvarchar(128)) AS edizione,
               CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(64)) AS versione,
               (SELECT CAST(value_in_use AS int) FROM sys.configurations WHERE name = 'max server memory (MB)') AS memoria_max_mb,
               (SELECT CAST(value_in_use AS int) FROM sys.configurations WHERE name = 'max degree of parallelism') AS maxdop,
               (SELECT CAST(SUM(CAST(size AS bigint)) * 8 / 1024 AS bigint) FROM sys.database_files WHERE type = 0) AS dati_mb,
               (SELECT CAST(SUM(CAST(size AS bigint)) * 8 / 1024 AS bigint) FROM sys.database_files WHERE type = 1) AS log_mb,
               (SELECT is_read_committed_snapshot_on FROM sys.databases WHERE name = DB_NAME()) AS rcsi,
               (SELECT recovery_model_desc FROM sys.databases WHERE name = DB_NAME()) AS recovery
    """)
    if righe:
        out.riga(f"    {righe[0]}")
        out.salva("istanza", righe[0])
    righe = _sezione(out, db, "istanza_risorse", """
        SELECT i.cpu_count AS cpu, CAST(i.physical_memory_kb / 1024 AS bigint) AS ram_mb, i.sqlserver_start_time AS avviato,
               CAST(m.physical_memory_in_use_kb / 1024 AS bigint) AS memoria_in_uso_mb, m.memory_utilization_percentage AS memoria_pct,
               m.process_physical_memory_low AS memoria_fisica_bassa, m.process_virtual_memory_low AS memoria_virtuale_bassa
        FROM sys.dm_os_sys_info i CROSS JOIN sys.dm_os_process_memory m
    """)
    if righe:
        out.riga(f"    {righe[0]}")
        out.salva("istanza_risorse", righe[0])
    righe = _sezione(out, db, "contatori", """
        SELECT RTRIM(counter_name) AS contatore, cntr_value AS valore FROM sys.dm_os_performance_counters
        WHERE (counter_name IN ('Page life expectancy', 'Memory Grants Pending', 'User Connections', 'Batch Requests/sec',
                                'SQL Compilations/sec', 'SQL Re-Compilations/sec', 'Lock Timeouts/sec', 'Number of Deadlocks/sec',
                                'Lock Waits/sec', 'Target Server Memory (KB)', 'Total Server Memory (KB)')
               AND (instance_name = '' OR instance_name = '_Total')) AND object_name NOT LIKE '%Buffer Node%'
    """)
    if righe:
        contatori = {r["contatore"]: r["valore"] for r in righe}
        out.riga(f"    contatori (i «/sec» sono cumulati dall'avvio): {contatori}")
        out.salva("contatori", contatori)
    righe = _sezione(out, db, "sessioni_per_programma", """
        SELECT program_name AS programma, COUNT(*) AS sessioni, SUM(CASE WHEN status = 'running' THEN 1 ELSE 0 END) AS attive,
               SUM(CAST(cpu_time AS bigint)) AS cpu_ms, SUM(CAST(logical_reads AS bigint)) AS letture,
               SUM(CAST(memory_usage AS bigint)) * 8 AS memoria_kb, SUM(open_transaction_count) AS transazioni_aperte
        FROM sys.dm_exec_sessions WHERE is_user_process = 1 GROUP BY program_name ORDER BY COUNT(*) DESC
    """)
    if righe is not None:
        for r in righe:
            r["programma"] = re.sub(r"[^A-Za-z0-9 _.\-]", "", str(r["programma"] or ""))[:50]
            out.riga(f"    {r['programma']:36} sessioni {r['sessioni']:>3} attive {r['attive']:>2} cpu {r['cpu_ms']:>9} ms tx aperte {r['transazioni_aperte']}")
        out.salva("sessioni_per_programma", righe)
    righe = _sezione(out, db, "richieste_in_corso", """
        SELECT TOP (15) s.program_name AS programma, r.status AS stato, r.wait_type AS attesa, r.blocking_session_id AS bloccata_da,
               r.total_elapsed_time AS durata_ms, r.cpu_time AS cpu_ms, r.logical_reads AS letture,
               SUBSTRING(t.text, r.statement_start_offset / 2 + 1,
                         (CASE WHEN r.statement_end_offset = -1 THEN DATALENGTH(t.text) ELSE r.statement_end_offset END
                          - r.statement_start_offset) / 2 + 1) AS testo
        FROM sys.dm_exec_requests r JOIN sys.dm_exec_sessions s ON s.session_id = r.session_id
        CROSS APPLY sys.dm_exec_sql_text(r.sql_handle) t
        WHERE s.is_user_process = 1 AND r.session_id <> @@SPID ORDER BY r.total_elapsed_time DESC
    """)
    if righe is not None:
        for r in righe:
            r["testo"] = pulisci_sql(r["testo"], 300)
            r["programma"] = re.sub(r"[^A-Za-z0-9 _.\-]", "", str(r["programma"] or ""))[:50]
        out.riga(f"    richieste in corso adesso: {len(righe)}; bloccate: {sum(1 for r in righe if r['bloccata_da'])}")
        for r in righe[:5]:
            out.riga(f"      {r['durata_ms']:>7} ms {r['programma']:20} {r['attesa'] or '':18} {r['testo'][:160]}")
        out.salva("richieste_in_corso", righe)
    righe = _sezione(out, db, "attese", f"""
        SELECT TOP (15) wait_type AS attesa, waiting_tasks_count AS volte, wait_time_ms AS attesa_ms,
               wait_time_ms - signal_wait_time_ms AS risorsa_ms, signal_wait_time_ms AS coda_cpu_ms
        FROM sys.dm_os_wait_stats WHERE wait_type NOT IN ({_ATTESE_INNOCUE}) AND waiting_tasks_count > 0
        ORDER BY wait_time_ms DESC
    """)
    if righe is not None:
        out.riga("    attese principali dall'avvio di SQL Server (tipo, volte, ore):")
        for r in righe[:8]:
            out.riga(f"      {r['attesa']:34} {r['volte']:>12} {r['attesa_ms'] / 3600000:>8.1f} h")
        out.salva("attese", righe)


def _db_portale(out: Risultato, db: Db, giorni: int) -> None:
    out.riga(f"- richieste lente registrate dal portale (oltre la soglia, di solito {SOGLIA_LENTA_MS} ms)")
    righe = _sezione(out, db, "richieste_lente", f"""
        SELECT TOP (30000) o.route_name AS rotta, o.view_name AS vista, o.method AS metodo, o.occurred_at AS quando,
               CASE WHEN o.route_name = '' THEN o.current_url ELSE '' END AS percorso,
               CASE WHEN ISJSON(o.extra_json) = 1 THEN TRY_CAST(JSON_VALUE(o.extra_json, '$.elapsed_ms') AS int) END AS ms,
               CASE WHEN ISJSON(o.extra_json) = 1 THEN JSON_QUERY(o.extra_json, '$.fasi_ms') END AS fasi
        FROM monitoring_issueoccurrence o
        WHERE o.exception_class = 'SlowRequest' AND o.occurred_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
        ORDER BY o.occurred_at DESC
    """)
    if righe is not None:
        per_pagina, per_ora, per_giorno, fasi = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(lambda: defaultdict(list))
        viste = {}
        for r in righe:
            ms = r["ms"]
            if ms is None:
                continue
            chiave = f"{r['metodo'] or 'GET'} {r['rotta'] or pulisci_percorso(r['percorso'])}"
            viste[chiave] = str(r["vista"] or "")[:120]
            per_pagina[chiave].append(ms)
            quando = _ora_locale(r["quando"]) if isinstance(r["quando"], datetime) else None
            if quando:
                per_ora[quando.hour].append(ms)
                per_giorno[quando.strftime("%Y-%m-%d %a")].append(ms)
            if r["fasi"]:
                try:
                    for nome, valore in json.loads(r["fasi"]).items():
                        fasi[chiave][re.sub(r"[^A-Za-z0-9_ ]", "", str(nome))[:40]].append(float(valore))
                except Exception:  # noqa: BLE001
                    pass
        tabella = sorted(({"pagina": k, "vista": viste[k], **riassunto_tempi(v), "totale_s": round(sum(v) / 1000),
                           "fasi_medie_ms": {n: round(statistics.fmean(x)) for n, x in fasi.get(k, {}).items()}}
                          for k, v in per_pagina.items()), key=lambda x: -x["totale_s"])
        out.riga(f"    {len(righe)} richieste lente su {len(tabella)} pagine. Le prime 25 per tempo totale perso:")
        out.riga(f"    {'n':>5} {'media':>7} {'p95':>7} {'max':>7}  pagina")
        for t in tabella[:25]:
            out.riga(f"    {t['n']:>5} {t['media_ms']:>7} {t['p95_ms']:>7} {t['max_ms']:>7}  {t['pagina']}")
        out.riga("    per ora del giorno (n, media ms): " + ", ".join(f"{h:02d}h {len(v)}/{round(statistics.fmean(v))}" for h, v in sorted(per_ora.items())))
        out.riga("    per giorno (n): " + ", ".join(f"{g} {len(v)}" for g, v in sorted(per_giorno.items())))
        out.salva("richieste_lente", {"totale": len(righe), "per_pagina": tabella[:150],
                                      "per_ora": {f"{h:02d}": riassunto_tempi(v) for h, v in sorted(per_ora.items())},
                                      "per_giorno": {g: riassunto_tempi(v) for g, v in sorted(per_giorno.items())}})

    out.riga("- errori registrati dal portale (500 ed eccezioni)")
    righe = _sezione(out, db, "errori_web", f"""
        SELECT TOP (4000) o.route_name AS rotta, o.method AS metodo, o.status_code AS stato, o.exception_class AS classe,
               o.source AS origine, o.category AS categoria, o.occurred_at AS quando,
               CASE WHEN o.route_name = '' THEN o.current_url ELSE '' END AS percorso, o.traceback_text AS traccia
        FROM monitoring_issueoccurrence o
        WHERE o.occurred_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
          AND o.exception_class NOT IN ('SlowRequest', 'HTTP403Response', 'HTTP404Response')
        ORDER BY o.occurred_at DESC
    """)
    if righe is not None:
        gruppi: dict = {}
        for r in righe:
            punto = punto_del_codice(r["traccia"])
            classe = re.sub(r"[^A-Za-z0-9_.]", "", str(r["classe"] or punto["classe"]))[:120]
            chiave = (str(r["origine"] or ""), f"{r['metodo'] or ''} {r['rotta'] or pulisci_percorso(r['percorso'])}".strip(), classe, punto["codice"])
            g = gruppi.setdefault(chiave, {"origine": chiave[0], "pagina": chiave[1], "classe": classe, "codice": punto["codice"],
                                           "stato": r["stato"], "volte": 0, "ultima": r["quando"], "prima": r["quando"]})
            g["volte"] += 1
            g["prima"] = min(g["prima"], r["quando"])
        tutti = sorted(gruppi.values(), key=lambda g: -g["volte"])
        # I controlli periodici (backup, integrità, qualità RAG…) scrivono una riga a ogni giro in cui restano in
        # avviso: 336 righe in 7 giorni sono un avviso aperto da 7 giorni (un giro ogni 30 minuti), non 336 errori.
        elenco, controlli = separa_controlli(tutti)
        out.riga(f"    {sum(g['volte'] for g in elenco)} errori in {len(elenco)} gruppi. I primi 25:")
        for g in elenco[:25]:
            out.riga(f"    {g['volte']:>5}x {g['origine']:10} {g['pagina'][:60]:60} {g['classe']}")
            if g["codice"]:
                out.riga(f"           {g['codice']}")
        out.salva("errori_web", elenco[:200])
        out.riga(f"- controlli di salute rimasti in avviso o in errore ({len(controlli)}; un giro = una rilevazione, non un errore del codice)")
        for g in controlli[:25]:
            out.riga(f"    {g['pagina'][6:60]:44} {g['volte']:>5} giri, dal {str(g['prima'])[:16]} al {str(g['ultima'])[:16]}")
        out.salva("controlli_in_avviso", controlli[:200])

    righe = _sezione(out, db, "accessi_negati_e_non_trovati", f"""
        SELECT TOP (40) o.exception_class AS classe, o.route_name AS rotta, COUNT(*) AS volte
        FROM monitoring_issueoccurrence o
        WHERE o.occurred_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
          AND o.exception_class IN ('HTTP403Response', 'HTTP404Response') AND o.route_name <> ''
        GROUP BY o.exception_class, o.route_name ORDER BY COUNT(*) DESC
    """)
    if righe is not None:
        out.riga("    403/404 più frequenti: " + "; ".join(f"{r['volte']}x {r['classe'][4:7]} {r['rotta']}" for r in righe[:12]))
        out.salva("accessi_negati_e_non_trovati", righe)

    righe = _sezione(out, db, "segnalazioni_aperte", """
        SELECT category AS categoria, severity AS gravita, status AS stato, COUNT(*) AS segnalazioni, SUM(occurrences_count) AS occorrenze
        FROM monitoring_issue WHERE status IN ('new', 'triage', 'in_progress') GROUP BY category, severity, status
    """)
    if righe is not None:
        out.riga("    segnalazioni aperte nel monitoraggio: " + "; ".join(f"{r['categoria']}/{r['gravita']} {r['segnalazioni']} ({r['occorrenze']} occ.)" for r in righe))
        out.salva("segnalazioni_aperte", righe)


def _db_lavori(out: Risultato, db: Db, giorni: int) -> None:
    out.riga("- lavori pianificati (django-q)")
    righe = _sezione(out, db, "lavori_per_funzione", f"""
        SELECT func AS funzione, success AS riuscito, COUNT(*) AS volte,
               AVG(CAST(DATEDIFF(millisecond, started, stopped) AS bigint)) AS media_ms,
               MAX(CAST(DATEDIFF(millisecond, started, stopped) AS bigint)) AS max_ms, MAX(stopped) AS ultimo
        FROM django_q_task WHERE stopped >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
        GROUP BY func, success
    """)
    per_funzione: dict = {}
    if righe is not None:
        for r in righe:
            f = per_funzione.setdefault(str(r["funzione"])[:160], {"funzione": str(r["funzione"])[:160], "riusciti": 0, "falliti": 0,
                                                                   "media_ms": 0, "max_ms": 0, "ultimo_fallito": None, "ultimo_riuscito": None})
            if r["riuscito"]:
                f["riusciti"], f["media_ms"], f["ultimo_riuscito"] = r["volte"], r["media_ms"], r["ultimo"]
            else:
                f["falliti"], f["ultimo_fallito"] = r["volte"], r["ultimo"]
            f["max_ms"] = max(f["max_ms"], r["max_ms"] or 0)
    righe = _sezione(out, db, "lavori_falliti", f"""
        SELECT TOP (600) func AS funzione, stopped AS quando, result AS esito, attempt_count AS tentativi
        FROM django_q_task WHERE success = 0 AND stopped >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
        ORDER BY stopped DESC
    """)
    cause = defaultdict(Counter)
    if righe is not None:
        for r in righe:
            punto = punto_del_codice(_spacchetta_risultato_q(r["esito"]))
            cause[str(r["funzione"])[:160]][f"{punto['classe'] or 'errore senza traccia'} @ {punto['codice'] or '?'}"] += 1
    falliti = sorted((f for f in per_funzione.values() if f["falliti"]), key=lambda f: -f["falliti"])
    for f in falliti:
        f["cause"] = [{"causa": c, "volte": n} for c, n in cause.get(f["funzione"], Counter()).most_common(4)]
    lenti = sorted(per_funzione.values(), key=lambda f: -(f["max_ms"] or 0))[:20]
    out.riga(f"    funzioni eseguite: {len(per_funzione)}; con almeno un fallimento: {len(falliti)}")
    for f in falliti[:30]:
        out.riga(f"    {f['falliti']:>5} falliti / {f['riusciti']:>6} riusciti  {f['funzione']}  (ultimo fallito {f['ultimo_fallito']})")
        for c in f["cause"][:2]:
            out.riga(f"           {c['volte']}x {c['causa'][:230]}")
    out.riga("    i più lunghi (max): " + "; ".join(f"{f['funzione'].rsplit('.', 1)[-1]} {round((f['max_ms'] or 0) / 1000)} s" for f in lenti[:12]))
    out.salva("lavori_pianificati", {"falliti": falliti, "piu_lunghi": lenti, "funzioni": len(per_funzione)})

    righe = _sezione(out, db, "schedule", """
        SELECT name AS nome, func AS funzione, schedule_type AS tipo, minutes AS minuti, cron, next_run AS prossimo, repeats AS ripetizioni
        FROM django_q_schedule
    """)
    if righe is not None:
        adesso = datetime.now(timezone.utc).replace(tzinfo=None)
        in_ritardo = [{"nome": str(r["nome"])[:120], "funzione": str(r["funzione"])[:160], "tipo": r["tipo"],
                       "ritardo_min": round((adesso - r["prossimo"]).total_seconds() / 60)}
                      for r in righe if r["prossimo"] and r["ripetizioni"] != 0 and (adesso - r["prossimo"]) > timedelta(minutes=30)]
        in_ritardo.sort(key=lambda x: -x["ritardo_min"])
        out.riga(f"    schedule registrati: {len(righe)}; in ritardo di oltre 30 minuti: {len(in_ritardo)}")
        for r in in_ritardo[:20]:
            out.riga(f"      {r['ritardo_min']:>6} min  {r['nome']}")
        out.salva("schedule", {"registrati": len(righe), "in_ritardo": in_ritardo})
    righe = _sezione(out, db, "coda_lavori", "SELECT COUNT(*) AS in_coda, MIN([lock]) AS blocco_piu_vecchio FROM django_q_ormq")
    if righe:
        out.riga(f"    coda: {righe[0]['in_coda']} lavori in attesa (blocco più vecchio: {righe[0]['blocco_piu_vecchio']})")
        out.salva("coda_lavori", righe[0])

    out.riga("- flussi di automazione")
    righe = _sezione(out, db, "automazioni", f"""
        SELECT r.code AS flusso, l.source_code AS sorgente, l.status AS stato, COUNT(*) AS volte,
               AVG(CAST(l.execution_ms AS bigint)) AS media_ms, MAX(l.execution_ms) AS max_ms
        FROM automazioni_automationrunlog l LEFT JOIN automazioni_automationrule r ON r.id = l.rule_id
        WHERE l.started_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME()) AND l.is_test = 0
        GROUP BY r.code, l.source_code, l.status
    """)
    if righe is not None:
        flussi: dict = {}
        for r in righe:
            nome = str(r["flusso"] or r["sorgente"] or "?")[:120]
            f = flussi.setdefault(nome, {"flusso": nome, "esiti": {}, "max_ms": 0})
            f["esiti"][str(r["stato"])] = f["esiti"].get(str(r["stato"]), 0) + r["volte"]
            f["max_ms"] = max(f["max_ms"], r["max_ms"] or 0)
        in_errore = sorted((f for f in flussi.values() if f["esiti"].get("error")), key=lambda f: -f["esiti"]["error"])
        out.riga(f"    flussi eseguiti: {len(flussi)}; con errori: {len(in_errore)}")
        for f in in_errore[:25]:
            out.riga(f"    {f['esiti']['error']:>5} errori su {sum(f['esiti'].values()):>6}  {f['flusso']}")
        tracce = _sezione(out, db, "automazioni_errori", f"""
            SELECT TOP (500) r.code AS flusso, l.source_code AS sorgente, l.id AS giro, l.error_trace AS traccia
            FROM automazioni_automationrunlog l LEFT JOIN automazioni_automationrule r ON r.id = l.rule_id
            WHERE l.status = 'error' AND l.is_test = 0 AND l.started_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
            ORDER BY l.started_at DESC
        """)
        # Un giro con azioni in errore non ha traccia propria: sta sulla riga dell'azione.
        azioni = _sezione(out, db, "automazioni_errori_azioni", f"""
            SELECT TOP (1500) l.id AS giro, a.action_type AS azione, al.error_trace AS traccia
            FROM automazioni_automationrunlog l
            JOIN automazioni_automationactionlog al ON al.run_log_id = l.id AND al.status = 'error'
            LEFT JOIN automazioni_automationaction a ON a.id = al.action_id
            WHERE l.status = 'error' AND l.is_test = 0 AND l.started_at >= DATEADD(day, -{int(giorni)}, SYSUTCDATETIME())
            ORDER BY l.started_at DESC
        """)
        cause = cause_dei_flussi(tracce, azioni)
        for f in in_errore:
            f["cause"] = [{"causa": c, "volte": n} for c, n in cause.get(f["flusso"], Counter()).most_common(3)]
            for c in f["cause"][:1]:
                out.riga(f"           {f['flusso']}: {c['volte']}x {c['causa'][:200]}")
        out.salva("automazioni", {"flussi": len(flussi), "in_errore": in_errore,
                                  "piu_lunghi": sorted(flussi.values(), key=lambda f: -f["max_ms"])[:15]})


def _db_cache(out: Risultato, db: Db) -> None:
    out.riga("- cache su tabella e sessioni")
    righe = _sezione(out, db, "cache", """
        SELECT cache_key AS chiave, DATALENGTH(value) AS byte, CASE WHEN expires < SYSUTCDATETIME() THEN 1 ELSE 0 END AS scaduta
        FROM django_cache
    """)
    if righe is not None:
        gruppi = defaultdict(lambda: {"voci": 0, "byte": 0, "scadute": 0})
        for r in righe:
            pezzi = [p for p in str(r["chiave"]).split(":") if p]
            if pezzi and pezzi[0].isdigit():
                pezzi = pezzi[1:]                      # prefisso di versione di Django (":1:")
            puliti = [p if re.fullmatch(r"[a-z_]{2,30}", p) else "*" for p in pezzi[:2]] or ["*"]
            g = gruppi[tuple(puliti)]
            g["voci"] += 1
            g["byte"] += int(r["byte"] or 0)
            g["scadute"] += int(r["scaduta"] or 0)
        uniti = defaultdict(lambda: {"voci": 0, "byte": 0, "scadute": 0})
        for chiave, g in gruppi.items():
            nome = ":".join(chiave) if g["voci"] >= 3 or len(chiave) < 2 else f"{chiave[0]}:*"   # gruppi rari: solo il primo pezzo
            for k in g:
                uniti[nome][k] += g[k]
        elenco = sorted(({"prefisso": k, **v, "mb": round(v["byte"] / 1048576, 1)} for k, v in uniti.items()), key=lambda x: -x["byte"])
        totale = sum(g["byte"] for g in elenco)
        out.riga(f"    {len(righe)} voci, {totale / 1048576:.0f} MB, scadute {sum(g['scadute'] for g in elenco)}. Per prefisso (voci, MB):")
        for g in elenco[:15]:
            out.riga(f"      {g['prefisso']:40} {g['voci']:>7} {g['mb']:>8}")
        out.salva("cache", {"voci": len(righe), "mb": round(totale / 1048576, 1), "per_prefisso": elenco[:60]})
    righe = _sezione(out, db, "righe_tabelle_di_servizio", """
        SELECT t.name AS tabella, SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END) AS righe,
               CAST(SUM(p.reserved_page_count) * 8 / 1024.0 AS decimal(18, 1)) AS mb
        FROM sys.dm_db_partition_stats p JOIN sys.tables t ON t.object_id = p.object_id
        WHERE t.name IN ('django_session', 'django_cache', 'django_q_task', 'django_q_ormq', 'core_notifica', 'core_auditlog',
                         'monitoring_issueoccurrence', 'automazioni_automationrunlog', 'axes_accessattempt', 'axes_accesslog')
        GROUP BY t.name ORDER BY SUM(p.reserved_page_count) DESC
    """)
    if righe is not None:
        out.riga("    tabelle di servizio (righe, MB): " + "; ".join(f"{r['tabella']} {r['righe']}/{r['mb']}" for r in righe))
        out.salva("righe_tabelle_di_servizio", righe)


def _db_query(out: Risultato, db: Db, giorni: int) -> None:
    out.riga("- query più costose nella memoria dei piani (dall'ultimo avvio o svuotamento)")
    viste = {}
    for nome, ordine, filtro in (
        ("per_cpu_totale", "qs.total_worker_time", ""),
        ("per_durata_media", "qs.total_elapsed_time / NULLIF(qs.execution_count, 0)", "AND qs.execution_count >= 5"),
        ("per_numero_di_esecuzioni", "qs.execution_count", ""),
        ("per_letture", "qs.total_logical_reads", ""),
    ):
        righe = _sezione(out, db, f"piani_{nome}", _SQL_PLAN_CACHE.format(n=30, ordine=ordine, filtro=filtro))
        if righe is None:
            break
        out.riga(f"  · {nome.replace('_', ' ')}")
        viste[nome] = _stampa_query(out, righe, 8)
    if viste:
        out.salva("query_plan_cache", viste)

    out.riga(f"- Query Store, ultimi {giorni} giorni")
    viste = {}
    for nome, ordine, having in (
        ("per_durata_totale", "SUM(rs.avg_duration * rs.count_executions)", ""),
        ("lente_in_media", "SUM(rs.avg_duration * rs.count_executions) / NULLIF(SUM(rs.count_executions), 0)", "HAVING SUM(rs.count_executions) >= 3"),
        ("interrotte_o_in_errore", "SUM(CASE WHEN rs.execution_type <> 0 THEN rs.count_executions ELSE 0 END)",
         "HAVING SUM(CASE WHEN rs.execution_type <> 0 THEN rs.count_executions ELSE 0 END) > 0"),
    ):
        righe = _sezione(out, db, f"query_store_{nome}", _SQL_QUERY_STORE.format(n=30, giorni=int(giorni), ordine=ordine, having=having))
        if righe is None:
            break
        out.riga(f"  · {nome.replace('_', ' ')}")
        viste[nome] = _stampa_query(out, righe, 8)
    if viste:
        out.salva("query_store", viste)


def _db_indici_tabelle(out: Risultato, db: Db) -> None:
    out.riga("- indici mancanti suggeriti da SQL Server (dall'ultimo avvio)")
    righe = _sezione(out, db, "indici_mancanti", """
        SELECT TOP (30) OBJECT_NAME(d.object_id) AS tabella, d.equality_columns AS uguaglianza, d.inequality_columns AS intervallo,
               d.included_columns AS incluse, s.user_seeks AS ricerche, s.user_scans AS scansioni,
               CAST(s.avg_total_user_cost AS decimal(18, 2)) AS costo_medio, CAST(s.avg_user_impact AS decimal(5, 1)) AS guadagno_pct,
               CAST(s.avg_total_user_cost * s.avg_user_impact * (s.user_seeks + s.user_scans) / 100.0 AS bigint) AS peso
        FROM sys.dm_db_missing_index_details d
        JOIN sys.dm_db_missing_index_groups g ON g.index_handle = d.index_handle
        JOIN sys.dm_db_missing_index_group_stats s ON s.group_handle = g.index_group_handle
        WHERE d.database_id = DB_ID()
        ORDER BY s.avg_total_user_cost * s.avg_user_impact * (s.user_seeks + s.user_scans) DESC
    """)
    if righe is not None:
        for r in righe[:15]:
            out.riga(f"    peso {r['peso']:>10} ricerche {r['ricerche']:>8} guadagno {r['guadagno_pct']}%  {r['tabella']} "
                     f"= {r['uguaglianza'] or '-'} | <> {r['intervallo'] or '-'} | incluse {str(r['incluse'] or '-')[:90]}")
        out.salva("indici_mancanti", righe)

    out.riga("- indici scritti ma mai letti (dall'ultimo avvio)")
    righe = _sezione(out, db, "indici_inutili", """
        SELECT TOP (30) OBJECT_NAME(i.object_id) AS tabella, i.name AS indice, u.user_updates AS scritture,
               u.user_seeks + u.user_scans + u.user_lookups AS letture,
               (SELECT CAST(SUM(p.reserved_page_count) * 8 / 1024.0 AS decimal(18, 1)) FROM sys.dm_db_partition_stats p
                WHERE p.object_id = i.object_id AND p.index_id = i.index_id) AS mb
        FROM sys.indexes i JOIN sys.dm_db_index_usage_stats u ON u.object_id = i.object_id AND u.index_id = i.index_id AND u.database_id = DB_ID()
        WHERE OBJECTPROPERTY(i.object_id, 'IsUserTable') = 1 AND i.index_id > 1 AND i.is_primary_key = 0 AND i.is_unique = 0
          AND u.user_seeks + u.user_scans + u.user_lookups = 0 AND u.user_updates > 1000
        ORDER BY u.user_updates DESC
    """)
    if righe is not None:
        for r in righe[:12]:
            out.riga(f"    scritture {r['scritture']:>9} letture {r['letture']} {r['mb']} MB  {r['tabella']}.{r['indice']}")
        out.salva("indici_inutili", righe)

    out.riga("- tabelle più grandi")
    righe = _sezione(out, db, "tabelle", """
        SELECT TOP (30) t.name AS tabella, SUM(CASE WHEN p.index_id IN (0, 1) THEN p.row_count ELSE 0 END) AS righe,
               CAST(SUM(p.reserved_page_count) * 8 / 1024.0 AS decimal(18, 1)) AS mb
        FROM sys.dm_db_partition_stats p JOIN sys.tables t ON t.object_id = p.object_id
        GROUP BY t.name ORDER BY SUM(p.reserved_page_count) DESC
    """)
    if righe is not None:
        for r in righe[:15]:
            out.riga(f"    {r['mb']:>9} MB {r['righe']:>11} righe  {r['tabella']}")
        out.salva("tabelle", righe)


# ── Log di IIS: tempi delle pagine più usate ────────────────────────────────────────────────────────────

_STATICI = ("/static/", "/media/", "/favicon")


def misura_iis(out: Risultato, cartella: Path, giorni: int) -> None:
    out.titolo(f"Log di IIS: tempi delle pagine (ultimi {giorni} giorni)")
    if not cartella.is_dir():
        out.nota(f"cartella dei log IIS non trovata o non leggibile: sezione saltata ({cartella.name})")
        return
    limite = time.time() - giorni * 86400
    file_log = sorted((p for p in cartella.rglob("*.log") if p.stat().st_mtime >= limite), key=lambda p: p.stat().st_mtime)
    if not file_log:
        out.nota("nessun file .log recente nella cartella IIS")
        return
    per_pagina, per_ora, per_giorno = defaultdict(list), defaultdict(list), defaultdict(list)
    errori_5xx, stati = Counter(), Counter()
    statici = {"n": 0, "ms": 0.0}
    righe_lette = 0
    for percorso in file_log:
        campi: list[str] = []
        try:
            with open(percorso, "r", encoding="utf-8", errors="replace") as fh:
                for riga in fh:
                    if riga.startswith("#"):
                        if riga.startswith("#Fields:"):
                            campi = riga.split()[1:]
                        continue
                    valori = riga.split()
                    if not campi or len(valori) != len(campi):
                        continue
                    r = dict(zip(campi, valori))
                    try:
                        ms = float(r.get("time-taken") or 0)
                        stato = int(r.get("sc-status") or 0)
                    except ValueError:
                        continue
                    righe_lette += 1
                    stem = r.get("cs-uri-stem") or "/"
                    stati[stato // 100 * 100] += 1
                    if stem.lower().startswith(_STATICI):
                        statici["n"] += 1
                        statici["ms"] += ms
                        continue
                    chiave = f"{r.get('cs-method', 'GET')} {pulisci_percorso(stem)}"
                    per_pagina[chiave].append(ms)
                    if stato >= 500:
                        errori_5xx[chiave] += 1
                    data, ora = r.get("date", ""), r.get("time", "")
                    if data and ora:
                        try:
                            quando = _ora_locale(datetime.strptime(f"{data} {ora}", "%Y-%m-%d %H:%M:%S"))   # i log IIS sono in UTC
                            per_ora[quando.hour].append(ms)
                            per_giorno[quando.strftime("%Y-%m-%d %a")].append(ms)
                        except ValueError:
                            pass
        except OSError:
            out.nota(f"file di log IIS non leggibile: {percorso.name}")
    tabella = [{"pagina": k, **riassunto_tempi(v), "totale_s": round(sum(v) / 1000), "errori_5xx": errori_5xx.get(k, 0)}
               for k, v in per_pagina.items()]
    dinamiche = sum(t["n"] for t in tabella)
    out.riga(f"  {len(file_log)} file, {righe_lette} richieste: {dinamiche} dinamiche, {statici['n']} statiche "
             f"(media {statici['ms'] / max(1, statici['n']):.0f} ms); per stato: {dict(sorted(stati.items()))}")
    for titolo, chiave in (("Le 30 pagine più usate", "n"), ("Le 30 pagine che costano più tempo in totale", "totale_s"),
                           ("Le 20 pagine più lente al 95° percentile (almeno 20 richieste)", "p95_ms")):
        elenco = [t for t in tabella if chiave != "p95_ms" or t["n"] >= 20]
        elenco.sort(key=lambda t: -t[chiave])
        out.riga(f"  {titolo}:")
        out.riga(f"    {'n':>7} {'media':>7} {'mediana':>8} {'p95':>7} {'max':>8} {'>3s':>6} {'5xx':>5}  pagina")
        for t in elenco[: 20 if chiave == "p95_ms" else 30]:
            out.riga(f"    {t['n']:>7} {t['media_ms']:>7} {t['mediana_ms']:>8} {t['p95_ms']:>7} {t['max_ms']:>8} {t['oltre_3s']:>6} {t['errori_5xx']:>5}  {t['pagina']}")
    out.riga("  per ora del giorno (n, media, p95, oltre 3 s):")
    for h, v in sorted(per_ora.items()):
        s = riassunto_tempi(v)
        out.riga(f"    {h:02d}h {s['n']:>7} {s['media_ms']:>6} {s['p95_ms']:>7} {s['oltre_3s']:>6}")
    out.salva("iis", {
        "file": len(file_log), "richieste": righe_lette, "statiche": statici, "per_stato": dict(stati),
        "pagine_piu_usate": sorted(tabella, key=lambda t: -t["n"])[:120],
        "pagine_piu_costose": sorted(tabella, key=lambda t: -t["totale_s"])[:120],
        "per_ora": {f"{h:02d}": riassunto_tempi(v) for h, v in sorted(per_ora.items())},
        "per_giorno": {g: riassunto_tempi(v) for g, v in sorted(per_giorno.items())},
    })


# ── Log dell'applicazione: errori ricorrenti, senza messaggi ────────────────────────────────────────────

_RE_RIGA_LOG = re.compile(r"^\[?(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})[^\[]*\[(ERROR|CRITICAL|WARNING)\]\s+([\w.]+):")
_BYTE_PER_FILE = 40 * 1024 * 1024


def misura_log(out: Risultato, cartella: Path, giorni: int) -> None:
    out.titolo(f"Log dell'applicazione: errori ricorrenti (ultimi {giorni} giorni, senza messaggi)")
    if not cartella.is_dir():
        out.nota(f"cartella dei log non trovata o non leggibile: sezione saltata ({cartella.name})")
        return
    limite = time.time() - giorni * 86400
    da = datetime.now() - timedelta(days=giorni)
    gruppi: dict = {}
    letti = 0
    for percorso in sorted(cartella.glob("*.log*")):
        try:
            st = percorso.stat()
            if st.st_mtime < limite or st.st_size == 0:
                continue
            with open(percorso, "rb") as fh:
                if st.st_size > _BYTE_PER_FILE:
                    fh.seek(st.st_size - _BYTE_PER_FILE)
                    fh.readline()
                righe = fh.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            out.nota(f"file di log non leggibile: {re.sub(r'[^A-Za-z0-9_.-]', '', percorso.name)}")
            continue
        letti += 1
        nome_file = re.sub(r"\d{4}-\d{2}-\d{2}", "DATA", re.sub(r"[^A-Za-z0-9_.-]", "", percorso.name))
        corrente = None          # (livello, logger, giorno) dell'ultima riga di log vista
        traccia: list[str] = []

        def chiudi_blocco():
            if corrente is None:
                return
            livello, logger_nome, giorno = corrente
            punto = punto_del_codice("\n".join(traccia)) if traccia else {"classe": "", "codice": ""}
            if livello == "WARNING" and not traccia:
                return          # gli avvisi senza traccia non sono errori ricorrenti
            chiave = (nome_file, livello, logger_nome, punto["classe"], punto["codice"])
            g = gruppi.setdefault(chiave, {"file": nome_file, "livello": livello, "logger": logger_nome, "classe": punto["classe"],
                                           "codice": punto["codice"], "volte": 0, "primo": giorno, "ultimo": giorno, "giorni": set()})
            g["volte"] += 1
            g["ultimo"] = max(g["ultimo"], giorno)
            g["primo"] = min(g["primo"], giorno)
            g["giorni"].add(giorno)

        for riga in righe:
            m = _RE_RIGA_LOG.match(riga)
            if m:
                chiudi_blocco()
                corrente, traccia = None, []
                try:
                    quando = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
                if quando >= da:
                    corrente = (m.group(3), m.group(4)[:80], m.group(1))
            elif re.match(r"^\[?\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}", riga):
                chiudi_blocco()
                corrente, traccia = None, []
            elif corrente is not None and len(traccia) < 400:
                traccia.append(riga)
        chiudi_blocco()
    elenco = sorted(gruppi.values(), key=lambda g: -g["volte"])
    for g in elenco:
        g["giorni"] = len(g["giorni"])
    out.riga(f"  {letti} file letti, {sum(g['volte'] for g in elenco)} errori in {len(elenco)} gruppi. I primi 40:")
    for g in elenco[:40]:
        out.riga(f"  {g['volte']:>6}x in {g['giorni']} g  [{g['livello']}] {g['file']} {g['logger']}  {g['classe']}")
        if g["codice"]:
            out.riga(f"           {g['codice']}")
    out.salva("log_applicazione", elenco[:300])


# ── Avvio ───────────────────────────────────────────────────────────────────────────────────────────────

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Misura di velocità e stabilità di NOVICROM HUB in produzione (sola lettura).")
    radice = Path(__file__).resolve().parent.parent
    ap.add_argument("--env-file", default=os.getenv("PROD_READONLY_ENV_FILE") or str(radice / ".env.prod_readonly"),
                    help="file .env.prod_readonly con le chiavi PRODRO_DB_* (utenza in sola lettura)")
    ap.add_argument("--out-dir", default=str(Path(tempfile.gettempdir()) / "hub-misura"),
                    help="cartella dei risultati: è l'unico posto in cui lo strumento scrive")
    ap.add_argument("--giorni", type=int, default=7, help="finestra per richieste lente, errori, lavori e log (default 7)")
    ap.add_argument("--timeout", type=int, default=30, help="secondi massimi per ogni query (default 30)")
    ap.add_argument("--server", default=None,
                    help="server di cui leggere i processi; '.' = questa macchina; default: l'host del database")
    ap.add_argument("--secondi", type=int, default=15, help="distanza fra le due fotografie dei processi (default 15)")
    ap.add_argument("--iis-log-dir", default="", help=r"cartella dei log di IIS del sito (es. \\SERVER\c$\inetpub\logs\LogFiles\W3SVC2)")
    ap.add_argument("--log-dir", default="", help="cartella dei log dell'applicazione (LOG_DIR del portale)")
    ap.add_argument("--solo", default="", help=f"solo alcune sezioni, separate da virgola: {', '.join(SEZIONI)}")
    args = ap.parse_args(argv)

    sezioni = [s.strip() for s in args.solo.split(",") if s.strip()] or list(SEZIONI)
    sconosciute = [s for s in sezioni if s not in SEZIONI]
    if sconosciute:
        ap.error(f"sezioni non valide: {', '.join(sconosciute)}")
    giorni = max(1, min(int(args.giorni), 60))
    out = Risultato(Path(args.out_dir), datetime.now().strftime("%Y%m%d_%H%M%S"))
    out.riga(f"NOVICROM HUB - misura di velocità e stabilità (sola lettura) - {out.dati['quando']}")
    out.riga(f"Risultati in: {out.json_path} e {out.txt_path.name}")
    env_file = Path(args.env_file)
    try:
        if "processi" in sezioni:
            server = args.server
            if server is None:
                server = ""
                if "db" in sezioni and env_file.exists():
                    host = leggi_env(env_file).get("PRODRO_DB_HOST", "")
                    server = re.split(r"[\\,:]", host.replace("tcp:", ""))[0].strip()
            if server.lower() in {".", "localhost", "(local)", "127.0.0.1", os.environ.get("COMPUTERNAME", "").lower()}:
                server = ""
            misura_processi(out, server, max(3, min(int(args.secondi), 120)))
        if "db" in sezioni:
            if env_file.exists():
                misura_db(out, env_file, giorni, max(5, min(int(args.timeout), 120)))
            else:
                out.titolo("Database")
                out.nota("file --env-file non trovato: sezione database saltata")
        if "iis" in sezioni and args.iis_log_dir:
            misura_iis(out, Path(args.iis_log_dir), giorni)
        if "log" in sezioni and args.log_dir:
            misura_log(out, Path(args.log_dir), giorni)
    finally:
        out.riga()
        out.riga(f"Fatto. Da passare a chi analizza: {out.json_path} (e, da leggere a occhio, {out.txt_path})")
        out.chiudi()
    return 0


if __name__ == "__main__":
    sys.exit(main())
