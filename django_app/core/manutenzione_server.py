"""Manutenzione dei file dell'ambiente sul server: log, release vecchie, release congelate.

Tre regole (02/12/2026), nell'ordine in cui proteggono:

1. **Release congelate per il ripristino.** Ogni backup FULL/HOST registra il commit della
   release (``app.commit`` del manifest). Restano congelate le release dei backup non ancora
   superati da un test di ripristino riuscito (``monitoring.RestoreDrill`` ok o con avvisi):
   quella del set provato dall'ultimo test riuscito, quella dell'ultimo HOST prima di quel
   set e quelle di tutti i backup successivi. Senza test riusciti: tutti i backup nel target.
   Se il target dei backup non si legge, **nessuna release viene cancellata**. Un file
   ``CONGELATA`` dentro la cartella della release la congela a mano.
2. **Release vecchie.** Si tengono l'attiva, le ``TIENI_RELEASE`` precedenti (rollback), le
   congelate e le cartelle toccate nelle ultime 24 ore; più gli ultimi ``TIENI_BACKUP_CURRENT``
   ``current_dir_backup_*`` e gli ultimi ``TIENI_HOTFIX`` ``hotfix_backups``. I ``current_dir_backup_*``
   sono di solito junction verso ``releases\\``: si toglie solo il collegamento, mai la release a cui
   punta, e quelli verso una release eliminata si tolgono tutti.
3. **Log.** I file di log attivi oltre ``SOGLIA_RUOTA_MB`` si ruotano (copia + svuotamento: su
   Windows il file aperto da più processi non si rinomina), si tengono ``TIENI_RUOTATI`` copie
   per file; i file creati a ogni avvio (``qcluster_<pid>_<data>...``) si cancellano dopo
   ``GIORNI_LOG`` giorni, tenendo comunque gli ultimi ``TIENI_LOG`` di ogni tipo.

``piano()`` non tocca niente; ``esegui(applica=True)`` cancella e scrive l'esito in
``<ambiente>\\logs\\manutenzione_server.json`` (letto dalla pagina).
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

TIENI_RELEASE = 3
TIENI_BACKUP_CURRENT = 3
TIENI_HOTFIX = 5
GIORNI_LOG = 30
TIENI_LOG = 10
TIENI_RUOTATI = 14
SOGLIA_RUOTA_MB = 50
ORE_IN_USO = 24
FILE_ESITO = "manutenzione_server.json"
MARCATORE_CONGELATA = "CONGELATA"

_ATTIVO_RE = re.compile(r"^[A-Za-z][A-Za-z_\-]*\.log$")                       # qcluster.log, app.log
_RUOTATO_RE = re.compile(r"^(?P<base>[A-Za-z][A-Za-z_\-]*\.log)\.\d{4}-\d{2}-\d{2}")  # qcluster.log.2026-12-01
_PER_AVVIO_RE = re.compile(r"_\d{3,}")                                         # qcluster_7820_20261201_...


@dataclass
class Voce:
    percorso: str
    tipo: str          # release | backup_current | hotfix | log | log_ruotato
    motivo: str
    byte: int = 0
    data: str = ""


@dataclass
class Piano:
    ambiente: str = ""
    cancellare: list[Voce] = field(default_factory=list)
    tenere: list[Voce] = field(default_factory=list)
    ruotare: list[Voce] = field(default_factory=list)
    congelate: dict[str, str] = field(default_factory=dict)   # commit -> motivo
    avvisi: list[str] = field(default_factory=list)
    log_byte: int = 0
    log_file: int = 0

    def per_tipo(self, tipo: str) -> list[Voce]:
        return [v for v in self.cancellare if v.tipo == tipo]


def cartella_ambiente() -> Path | None:
    """``<root>\\<env>``. ``BASE_DIR`` è ``<env>\\current\\django_app`` per il sito e il cluster, ma
    ``<env>\\releases\\<id>\\django_app`` quando il deploy lancia i comandi dalla release nuova.
    None fuori da un deploy (sviluppo)."""
    base = Path(settings.BASE_DIR)
    for candidato in (base.parent.parent, base.parent.parent.parent):
        if (candidato / "releases").is_dir() and (candidato / "current").exists():
            return candidato
    return None


def _data(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")


def _commit(cartella: Path) -> str:
    try:
        info = json.loads((cartella / "BUILD_INFO.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ""
    return str(info.get("commit") or "")


def _collegamento(p: Path) -> bool:
    """Symlink o junction (``os.path.islink`` da solo non riconosce le junction)."""
    return os.path.islink(p) or os.path.isjunction(p)


def _destinazione(p: Path) -> Path | None:
    """Cartella a cui punta un collegamento (anche rotto); None se non si legge."""
    try:
        dest = os.readlink(p)
    except OSError:
        return None
    return Path(os.path.join(p.parent, dest.removeprefix("\\\\?\\")))


def _togli_collegamento(p: Path) -> None:
    """Toglie solo il collegamento: il contenuto della cartella a cui punta resta."""
    if os.name == "nt":
        os.rmdir(p)
    else:
        os.unlink(p)


def _recente(p: Path, adesso: float) -> bool:
    try:
        return adesso - p.lstat().st_mtime < ORE_IN_USO * 3600
    except OSError:
        return True  # nel dubbio non si tocca


# ── 1. Release congelate ─────────────────────────────────────────────────────

def release_congelate() -> tuple[dict[str, str] | None, list[str]]:
    """``({commit: motivo}, avvisi)``; ``None`` se i backup non si leggono (allora non si cancella)."""
    from core.backup_engine import manifest as mf
    from core.backup_engine.config import load_config
    from core.backup_engine.engine import list_sets

    try:
        cfg = load_config()
    except Exception as exc:  # noqa: BLE001 - configurazione assente o errata
        return None, [f"configurazione dei backup non leggibile ({exc}): nessuna release cancellata"]
    if not cfg.env_root.exists():
        return None, [f"cartella dei backup {cfg.env_root} non raggiungibile: nessuna release cancellata"]
    sets = [s for s in list_sets(cfg) if s.kind in ("full", "host") and s.status != "failed"]
    if not sets:
        return {}, ["nessun backup FULL o HOST nel target: nessuna release da congelare"]

    soglia = None
    prova = ""
    try:
        from monitoring.models import RestoreDrill

        drill = (RestoreDrill.objects.filter(env=cfg.env, status__in=[RestoreDrill.Status.OK,
                                                                       RestoreDrill.Status.WARNING])
                 .exclude(full_set_id="").order_by("-finished_at", "-pk").first())
        if drill:
            provato = next((s for s in sets if s.set_id == drill.full_set_id), None)
            if provato:
                soglia = provato.created
                prova = f"test di ripristino riuscito del {timezone.localtime(drill.finished_at or drill.started_at):%d/%m/%Y}"
    except Exception:  # noqa: BLE001 - senza tabella dei test: tutti i backup contano
        logger.warning("Manutenzione server: test di ripristino non leggibili", exc_info=True)

    scelti = [s for s in sets if soglia is None or s.created >= soglia]
    if soglia is not None:
        host_prima = [s for s in sets if s.kind == "host" and s.created <= soglia]
        if host_prima:
            scelti.append(host_prima[-1])
    out: dict[str, str] = {}
    for s in sorted(scelti, key=lambda s: s.created):
        try:
            commit = str((mf.load(s.path).get("app") or {}).get("commit") or "")
        except Exception:  # noqa: BLE001
            try:
                commit = str((json.loads((s.path / mf.MANIFEST_NAME).read_text(encoding="utf-8-sig"))
                              .get("app") or {}).get("commit") or "")
            except (OSError, ValueError):
                commit = ""
        if not commit:
            continue
        if soglia is None:
            motivo = f"backup {s.set_id}: nessun test di ripristino riuscito finora"
        elif s.created == soglia:
            motivo = f"backup {s.set_id}, provato dal {prova}"
        elif s.created < soglia:
            motivo = f"backup {s.set_id} (HOST usato dal {prova})"
        else:
            motivo = f"backup {s.set_id}, non ancora provato da un test di ripristino"
        out[commit] = motivo  # vince il backup più recente
    return out, []


# ── Piano ────────────────────────────────────────────────────────────────────

def _piano_release(env: Path, piano: Piano, adesso: float) -> None:
    current = env / "current"
    attiva_nome = ""
    try:
        if _collegamento(current) or current.resolve() != current.absolute():
            attiva_nome = current.resolve().name
    except OSError:
        pass
    commit_attivo = _commit(current)
    if not commit_attivo:
        piano.avvisi.append("commit della release attiva non leggibile (current\\BUILD_INFO.json): nessuna release cancellata")
        return
    congelate, avvisi = release_congelate()
    piano.avvisi += avvisi
    if congelate is None:
        return
    piano.congelate = congelate

    cartelle = sorted((d for d in (env / "releases").iterdir() if d.is_dir() and not _collegamento(d)),
                      key=lambda d: d.name, reverse=True)
    precedenti = 0
    for d in cartelle:
        commit = _commit(d)
        data = _data(d.stat().st_mtime)
        if d.name == attiva_nome or (commit and commit == commit_attivo):
            piano.tenere.append(Voce(str(d), "release", "release attiva", data=data))
            continue
        if commit and commit in congelate:
            piano.tenere.append(Voce(str(d), "release", f"congelata: {congelate[commit]}", data=data))
            continue
        if (d / MARCATORE_CONGELATA).exists():
            piano.tenere.append(Voce(str(d), "release", "congelata a mano (file CONGELATA)", data=data))
            continue
        if _recente(d, adesso):
            piano.tenere.append(Voce(str(d), "release", "modificata nelle ultime 24 ore", data=data))
            continue
        if precedenti < TIENI_RELEASE:
            precedenti += 1
            piano.tenere.append(Voce(str(d), "release", f"una delle {TIENI_RELEASE} precedenti (rollback)", data=data))
            continue
        piano.cancellare.append(Voce(str(d), "release", f"release {commit[:7] or '?'} superata", data=data))


def _piano_copie(env: Path, piano: Piano, adesso: float) -> None:
    in_uscita = {Path(v.percorso).name for v in piano.per_tipo("release")}
    copie = []
    for d in sorted(env.glob("current_dir_backup_*"), key=lambda d: d.name, reverse=True):
        if not _collegamento(d):
            if d.is_dir():
                copie.append(d)
            continue
        dest = _destinazione(d)
        if dest is None:
            continue  # nel dubbio non si tocca
        if not dest.exists() or (dest.parent.name == "releases" and dest.name in in_uscita):
            piano.cancellare.append(Voce(str(d), "backup_current", f"collegamento alla release eliminata {dest.name}",
                                         data=_data(d.lstat().st_mtime)))
        else:
            copie.append(d)
    for i, d in enumerate(copie):
        data = _data(d.lstat().st_mtime)
        if i < TIENI_BACKUP_CURRENT or _recente(d, adesso):
            piano.tenere.append(Voce(str(d), "backup_current", "tra le più recenti", data=data))
        else:
            piano.cancellare.append(Voce(str(d), "backup_current", "copia di current di un deploy vecchio", data=data))
    hot = env / "hotfix_backups"
    if hot.is_dir():
        dirs = sorted((d for d in hot.iterdir() if d.is_dir() and not _collegamento(d)),
                      key=lambda d: d.stat().st_mtime, reverse=True)
        for i, d in enumerate(dirs):
            data = _data(d.stat().st_mtime)
            if i < TIENI_HOTFIX or _recente(d, adesso):
                piano.tenere.append(Voce(str(d), "hotfix", "tra i più recenti", data=data))
            else:
                piano.cancellare.append(Voce(str(d), "hotfix", "file sostituiti da un hotfix vecchio", data=data))


def _piano_log(env: Path, piano: Piano, adesso: float) -> None:
    logs = env / "logs"
    if not logs.is_dir():
        return
    famiglie: dict[str, list[os.DirEntry]] = {}
    ruotati: dict[str, list[os.DirEntry]] = {}
    with os.scandir(logs) as it:
        voci = [e for e in it if e.is_file()]
    for e in voci:
        st = e.stat()
        piano.log_byte += st.st_size
        piano.log_file += 1
        nome = e.name
        if nome == FILE_ESITO:
            continue
        if _ATTIVO_RE.match(nome):
            if st.st_size > SOGLIA_RUOTA_MB * 1024 * 1024:
                piano.ruotare.append(Voce(e.path, "log", f"{st.st_size // (1024 * 1024)} MB: si ruota",
                                          st.st_size, _data(st.st_mtime)))
            continue
        m = _RUOTATO_RE.match(nome)
        if m:
            ruotati.setdefault(m.group("base"), []).append(e)
            continue
        if ".log" in nome and _PER_AVVIO_RE.search(nome):
            famiglie.setdefault(_PER_AVVIO_RE.sub("", nome), []).append(e)
    limite = adesso - GIORNI_LOG * 86400
    for fam, elenco in famiglie.items():
        elenco.sort(key=lambda e: e.stat().st_mtime, reverse=True)
        for e in elenco[TIENI_LOG:]:
            st = e.stat()
            if st.st_mtime < limite and not _recente(Path(e.path), adesso):
                piano.cancellare.append(Voce(e.path, "log", f"oltre {GIORNI_LOG} giorni ({fam})",
                                             st.st_size, _data(st.st_mtime)))
    for base, elenco in ruotati.items():
        elenco.sort(key=lambda e: e.stat().st_mtime, reverse=True)
        for e in elenco[TIENI_RUOTATI:]:
            st = e.stat()
            piano.cancellare.append(Voce(e.path, "log_ruotato", f"oltre le {TIENI_RUOTATI} copie di {base}",
                                         st.st_size, _data(st.st_mtime)))


def piano(env: Path | None = None, *, release: bool = True, log: bool = True) -> Piano:
    env = env or cartella_ambiente()
    p = Piano(ambiente=str(env or ""))
    if env is None:
        p.avvisi.append("non è un ambiente installato (manca releases\\ accanto a current\\): niente da fare")
        return p
    adesso = time.time()
    if release:
        _piano_release(env, p, adesso)
        _piano_copie(env, p, adesso)
    if log:
        _piano_log(env, p, adesso)
    return p


# ── Esecuzione ───────────────────────────────────────────────────────────────

def _dimensione(p: Path) -> int:
    tot = 0
    for radice, _dirs, files in os.walk(p):
        for f in files:
            try:
                tot += os.lstat(os.path.join(radice, f)).st_size
            except OSError:
                pass
    return tot


def _togli_sola_lettura(func, path, _exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _dentro(p: Path, radice: Path) -> bool:
    try:
        return p.resolve().is_relative_to(radice.resolve())
    except (OSError, ValueError):
        return False


def _ruota(path: Path) -> str:
    """Copia il log attivo in ``<nome>.<data>`` e lo svuota (i processi continuano a scriverci)."""
    dest = path.with_name(f"{path.name}.{datetime.now():%Y-%m-%d}")
    if dest.exists():
        dest = path.with_name(f"{path.name}.{datetime.now():%Y-%m-%d_%H%M%S}")
    shutil.copy2(path, dest)
    with open(path, "r+b") as fh:
        fh.truncate(0)
    return dest.name


def esegui(*, applica: bool = False, release: bool = True, log: bool = True, origine: str = "comando",
           env: Path | None = None) -> dict:
    env = env or cartella_ambiente()
    p = piano(env, release=release, log=log)
    esito = {
        "quando": timezone.localtime().isoformat(), "origine": origine, "applica": applica,
        "cancellate": {}, "liberati_byte": 0, "ruotati": [], "errori": [], "avvisi": list(p.avvisi),
        "congelate": p.congelate, "tenute_release": sum(1 for v in p.tenere if v.tipo == "release"),
    }
    if env is None or not applica:
        esito["da_cancellare"] = {t: len(p.per_tipo(t)) for t in ("release", "backup_current", "hotfix", "log", "log_ruotato")}
        return esito
    for v in p.ruotare:
        try:
            esito["ruotati"].append(_ruota(Path(v.percorso)))
        except OSError as exc:
            esito["errori"].append(f"rotazione {Path(v.percorso).name}: {exc}")
    for v in p.cancellare:
        path = Path(v.percorso)
        radice = env / "logs" if v.tipo in ("log", "log_ruotato") else env
        link = _collegamento(path)
        # Di un collegamento conta dove sta lui, non dove punta.
        if not _dentro(path.parent if link else path, radice) or (link and v.tipo != "backup_current"):
            esito["errori"].append(f"{path.name}: fuori dall'ambiente o collegamento, non toccato")
            continue
        try:
            if link:
                peso = 0
                _togli_collegamento(path)
            elif path.is_dir():
                peso = _dimensione(path)
                shutil.rmtree(path, onerror=_togli_sola_lettura)
                if path.exists():
                    raise OSError("cartella non rimossa del tutto (file in uso?)")
            else:
                peso = path.stat().st_size
                path.unlink()
        except OSError as exc:
            esito["errori"].append(f"{path.name}: {exc}")
            continue
        esito["cancellate"][v.tipo] = esito["cancellate"].get(v.tipo, 0) + 1
        esito["liberati_byte"] += peso
    try:
        (env / "logs").mkdir(exist_ok=True)
        (env / "logs" / FILE_ESITO).write_text(json.dumps(esito, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        logger.warning("Manutenzione server: esito non salvato", exc_info=True)
    logger.info("Manutenzione server (%s): cancellate %s, liberati %s MB, errori %s", origine,
                esito["cancellate"], esito["liberati_byte"] // (1024 * 1024), len(esito["errori"]))
    return esito


def ultimo_esito(env: Path | None = None) -> dict | None:
    env = env or cartella_ambiente()
    if env is None:
        return None
    try:
        return json.loads((env / "logs" / FILE_ESITO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def piano_come_dict(p: Piano) -> dict:
    return asdict(p)
