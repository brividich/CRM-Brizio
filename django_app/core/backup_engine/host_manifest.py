"""Fotografia della macchina per ricostruirla: IIS, task, prerequisiti, versioni, identità.

Solo Windows (altrove la sezione è ``unsupported``). Mai segreti: delle variabili
``.env`` solo i nomi, delle chiavi solo l'impronta, dei certificati solo il
thumbprint. Ogni raccolta è isolata: un comando che fallisce lascia un avviso,
non interrompe il resto.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import socket
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from . import manifest as mf

APPCMD = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "inetsrv" / "appcmd.exe"


def _run(args: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return -1, f"{exc.__class__.__name__}: {exc}"


def _ps(script: str, timeout: int = 60) -> tuple[int, str]:
    return _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout)


def _env_name_suffix(env: str) -> str:
    return env.upper()


def public_hostnames() -> list[str]:
    names = []
    canonical = str(getattr(settings, "HUB_PUBLIC_HOSTNAME", "") or "").strip().lower()
    if canonical:
        names.append(canonical)
    names += [h for h in getattr(settings, "HUB_ALT_HOSTNAMES", []) or [] if h and h not in names]
    return names


def resolve(hostname: str) -> list[str]:
    try:
        return sorted({ai[4][0] for ai in socket.getaddrinfo(hostname, None)})
    except OSError:
        return []


def local_addresses() -> set[str]:
    addrs = {"127.0.0.1", "::1"}
    for name in {socket.gethostname(), socket.getfqdn()}:
        addrs.update(resolve(name))
    return addrs


def spn_check(hostname: str) -> dict:
    code, out = _run(["setspn", "-Q", f"HTTP/{hostname}"], timeout=30)
    found = "Existing SPN found" in out or "SPN esistente trovato" in out
    owner = ""
    if found:
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        owner = next((ln for ln in lines if ln.upper().startswith("CN=")), "")
    return {"spn": f"HTTP/{hostname}", "found": found, "owner_dn": owner, "exit": code}


# ── zip della release attiva ─────────────────────────────────────────────────
#
# Il pacchetto nasce sul PC di sviluppo; ``deploy-release.ps1`` lo copia in
# ``shared\packages`` e ne scrive percorso e SHA-256 in ``<release>\.release_info``.
# Ordine di ricerca: (a) lo zip indicato da ``PACKAGE=``; (b) in ``shared\packages``
# lo zip del commit di base (con hotfix: ``hotfixes[0].from_commit``, più i pacchetti
# hotfix); (c) ricostruzione dalla release attiva con la stessa allowlist del packager.

RELEASE_INFO_NAME = ".release_info"

# Stessa allowlist di deployment/scripts/package-release.ps1 ($includeDirs/$includeRootFiles):
# tutto il resto della cartella della release non entra mai nello zip ricostruito.
REBUILD_INCLUDE_DIRS = ("django_app", "deployment", "tools", "sql")
REBUILD_INCLUDE_ROOT_FILES = ("VERSION", "README.md", "CHANGELOG.md", "BUILD_INFO.json")
# Come $excludeDirs del packager, più ciò che esiste solo in una release installata
# (staticfiles di collectstatic, cartelle dati e relative junction).
REBUILD_EXCLUDE_DIRS = frozenset({
    ".git", ".claude", ".tmp_py", ".tmp_tests", ".venv", "venv", "node_modules",
    "powerautomate-to-django-automations", "__pycache__", "logs", "media", "media_private",
    "doc", "docs", "dist", "build", "htmlcov", "releases", ".mypy_cache", ".pytest_cache",
    "staticfiles", "static_collected", "backup-staging", "ssl",
})
REBUILD_EXCLUDE_FILES = frozenset({"config.ini", "db.sqlite3", "dipendenti.csv", "medical-examinations-people.xlsx"})
REBUILD_EXCLUDE_SUFFIXES = (".sqlite3", ".pyc", ".pyo", ".bak", ".exe", ".db", ".pem", ".key", ".pfx", ".p12", ".log")


@dataclass
class ReleaseLocation:
    zip: Path | None = None
    source: str = ""                 # release_info | packages
    hotfix_packages: list[Path] = field(default_factory=list)
    missing_hotfixes: list[str] = field(default_factory=list)
    reason: str = ""                 # perché lo zip del deploy non c'è (per il messaggio)
    can_rebuild: bool = False


def release_root() -> Path:
    """Cartella della release in esecuzione: ``<root>\\<env>\\releases\\<id>`` dietro la junction ``current``."""
    return Path(settings.BASE_DIR).resolve().parent


def _packages_dirs() -> list[Path]:
    # BASE_DIR = <root>\<env>\current\django_app; resolve() segue la junction fino a
    # <root>\<env>\releases\<id>\django_app, quindi si provano entrambe le forme.
    base = Path(settings.BASE_DIR)
    candidates = []
    for p, depth in ((base, 2), (base.resolve(), 3)):
        if len(p.parents) > depth:
            candidates.append(p.parents[depth] / "shared" / "packages")
    return list(dict.fromkeys(candidates))


def read_release_info(root: Path | None = None) -> dict:
    """Coppie ``CHIAVE=valore`` di ``.release_info`` (scritto da deploy-release.ps1); {} se assente."""
    path = (root or release_root()) / RELEASE_INFO_NAME
    out: dict[str, str] = {}
    try:
        for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if "=" in raw and not raw.lstrip().startswith("#"):
                key, value = raw.split("=", 1)
                out[key.strip().upper()] = value.strip()
    except OSError:
        return {}
    return out


def _zip_commit(zp: Path) -> str | None:
    """Commit del BUILD_INFO.json alla radice dello zip; None se manca o lo zip è illeggibile."""
    try:
        with zipfile.ZipFile(zp) as z:
            name = next((n for n in z.namelist() if n.endswith("BUILD_INFO.json") and n.count("/") <= 1), None)
            if name:
                return json.loads(z.read(name).decode("utf-8-sig")).get("commit")
    except (OSError, zipfile.BadZipFile, ValueError):
        pass
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def locate_release(build_info: dict) -> ReleaseLocation:
    """Trova lo zip del deploy della release attiva e i pacchetti hotfix applicati sopra."""
    build_info = build_info or {}
    loc = ReleaseLocation()
    commit = build_info.get("commit")
    if not commit:
        loc.reason = "BUILD_INFO.json assente o senza commit (ambiente di sviluppo: nessun pacchetto installato)"
        return loc
    loc.can_rebuild = True
    hotfixes = [h for h in (build_info.get("hotfixes") or []) if isinstance(h, dict)]
    base_commit = (hotfixes[0].get("from_commit") if hotfixes else None) or commit
    packages = [d for d in _packages_dirs() if d.exists()]
    reasons: list[str] = []

    # (a) lo zip dichiarato dal deploy
    info = read_release_info()
    declared = info.get("PACKAGE", "")
    if declared:
        candidates = [Path(declared)] + [d / Path(declared.replace("\\", "/")).name for d in packages]
        found = next((c for c in dict.fromkeys(candidates) if c.is_file()), None)
        if found is None:
            reasons.append(f"il pacchetto indicato dal deploy ({Path(declared.replace(chr(92), '/')).name}) non c'è più")
        else:
            expected = info.get("PACKAGE_SHA256", "").lower()
            zip_commit = _zip_commit(found)
            if expected and _sha256(found) != expected:
                reasons.append(f"{found.name} ha un hash diverso da quello registrato al deploy")
            elif zip_commit and zip_commit != base_commit:
                reasons.append(f"{found.name} è di un altro commit ({str(zip_commit)[:7]})")
            else:
                loc.zip, loc.source = found, "release_info"

    # (b) shared\packages, per commit di base
    if loc.zip is None:
        if not packages:
            reasons.append("cartella shared\\packages assente")
        else:
            zips = []
            for d in packages:
                zips.extend(d.glob("portale-novicrom-v*.zip"))
            for zp in sorted(zips, key=lambda z: z.name, reverse=True):
                if _zip_commit(zp) == base_commit:
                    loc.zip, loc.source = zp, "packages"
                    break
            else:
                what = f"dello zip di base {str(base_commit)[:7]} (release con {len(hotfixes)} hotfix)" if hotfixes \
                    else f"dello zip del commit {str(commit)[:7]}"
                reasons.append(f"in shared\\packages non c'è traccia {what}")

    if loc.zip is None:
        loc.reason = "; ".join(reasons)
        return loc
    for h in hotfixes:
        name = Path(str(h.get("package") or "").replace("\\", "/")).name
        if not name:
            continue
        hz = next((d / name for d in packages if (d / name).is_file()), None)
        if hz:
            loc.hotfix_packages.append(hz)
        else:
            loc.missing_hotfixes.append(name)
    return loc


def find_release_zip(build_info: dict) -> Path | None:
    """Zip del pacchetto attivo (vedi ``locate_release``); None se va ricostruito."""
    return locate_release(build_info).zip


def rebuilt_zip_name(build_info: dict, root: Path | None = None) -> str:
    root = root or release_root()
    tag = read_release_info(root).get("RELEASE_TAG") or root.name
    tag = "".join(c if c.isalnum() or c in "-_." else "_" for c in tag) or "release"
    return f"release-{tag}-{str((build_info or {}).get('commit') or 'sconosciuto')[:7]}.zip"


def _rebuild_excluded_file(name: str) -> bool:
    low = name.lower()
    if low.startswith(".env") and not low.endswith(".example"):
        return True
    return low in REBUILD_EXCLUDE_FILES or low == RELEASE_INFO_NAME or low.endswith(REBUILD_EXCLUDE_SUFFIXES)


def _is_link(path: str) -> bool:
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda _p: False)(path)


def rebuild_release_zip(dst: Path, root: Path | None = None) -> int:
    """Ricostruisce lo zip della release dalla cartella attiva, con allowlist. Restituisce i file scritti.

    Mai ``.env``, venv, ``__pycache__``, ``staticfiles``, media, log, chiavi o database:
    entrano solo le cartelle e i file che il packager mette nel pacchetto. Junction e
    collegamenti non vengono seguiti (in una release installata puntano ai dati).
    """
    root = Path(root or release_root())
    if not (root / "django_app").is_dir():
        raise ValueError(f"{root}: manca django_app, non è la cartella di una release")
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in REBUILD_INCLUDE_ROOT_FILES:
            f = root / name
            if f.is_file() and not _is_link(str(f)):
                z.write(f, name)
                written += 1
        for top in REBUILD_INCLUDE_DIRS:
            top_dir = root / top
            if not top_dir.is_dir() or _is_link(str(top_dir)):
                continue
            for folder, dirs, files in os.walk(top_dir):
                dirs[:] = sorted(d for d in dirs
                                 if d.lower() not in REBUILD_EXCLUDE_DIRS and not d.lower().endswith(".egg-info")
                                 and not _is_link(os.path.join(folder, d)))
                for fname in sorted(files):
                    full = os.path.join(folder, fname)
                    if _rebuild_excluded_file(fname) or _is_link(full):
                        continue
                    z.write(full, Path(full).relative_to(root).as_posix())
                    written += 1
    return written


def collect(env: str, out_dir: Path) -> tuple[dict, list[str]]:
    """Scrive ``host-manifest.json`` + export XML in ``out_dir``; restituisce (dati, avvisi)."""
    from core.build_info import read_build_info

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    build = read_build_info() or {}
    data: dict = {
        "schema_version": 1,
        "env": env,
        "hostname": socket.gethostname(),
        "fqdn": socket.getfqdn(),
        "domain": os.environ.get("USERDNSDOMAIN", ""),
        "os": {"system": platform.system(), "release": platform.release(), "version": platform.version()},
        "python": {"version": sys.version.split()[0], "executable": sys.executable},
        "paths": {"deploy_base": str(Path(settings.BASE_DIR).resolve().parents[2])
                  if len(Path(settings.BASE_DIR).resolve().parents) > 2 else "",
                  "base_dir": str(settings.BASE_DIR), "media_root": str(settings.MEDIA_ROOT)},
        "release": {k: build.get(k) for k in ("version", "commit", "branch", "built_at", "source", "dirty")},
        "keys": mf.keys_section(),
        "public_hostnames": [],
        "windows_sso": {
            "hostname": getattr(settings, "WINDOWS_SSO_HOSTNAME", ""),
            "service": getattr(settings, "WINDOWS_SSO_SERVICE", ""),
        },
        "ollama_base_url": getattr(settings, "OLLAMA_BASE_URL", ""),
        "unc_paths": [],
    }
    try:
        import pyodbc

        data["odbc_drivers"] = sorted(pyodbc.drivers())
    except Exception as exc:
        warnings.append(f"driver ODBC non letti: {exc}")
    tess = str(getattr(settings, "TESSERACT_CMD", "") or "")
    if tess:
        code, out = _run([tess, "--version"], timeout=20)
        data["tesseract"] = {"cmd": tess, "version": out.splitlines()[0] if out else "", "exit": code}

    for share_setting in ("PROCEDURE_REFRESH_SGI_SHARE_ROOT", "OLLAMA_RAG_SGI_ROOT", "OLLAMA_RAG_SGI_SHARE"):
        value = str(getattr(settings, share_setting, "") or "")
        if value:
            data["unc_paths"].append({"setting": share_setting, "path": value,
                                      "accessible_by_current_user": Path(value).exists()})

    for name in public_hostnames():
        ips = resolve(name)
        data["public_hostnames"].append({
            "name": name, "resolves_to": ips, "points_here": bool(set(ips) & local_addresses()),
            "in_allowed_hosts": name in [h.lower() for h in settings.ALLOWED_HOSTS] or "*" in settings.ALLOWED_HOSTS,
            "in_csrf_trusted_origins": any(name in str(o).lower() for o in getattr(settings, "CSRF_TRUSTED_ORIGINS", [])),
        })

    if platform.system() != "Windows":
        data["windows"] = "unsupported"
        _write(out_dir / "host-manifest.json", data)
        return data, warnings

    site = f"PortaleNovicrom-{_env_name_suffix(env)}"
    (out_dir / "iis").mkdir(exist_ok=True)
    if APPCMD.exists():
        for kind, args in (("site", ["list", "site", site, "/config", "/xml"]),
                           ("apppool", ["list", "apppool", site, "/config", "/xml"])):
            code, out = _run([str(APPCMD)] + args)
            if code == 0:
                (out_dir / "iis" / f"{kind}.xml").write_text(out, encoding="utf-8")
            else:
                warnings.append(f"appcmd {kind}: exit {code}")
        code, out = _run([str(APPCMD), "list", "apppool", site, "/text:processModel.identityType"])
        data["iis_apppool_identity_type"] = out.strip() if code == 0 else ""
        code, out = _run([str(APPCMD), "list", "apppool", site, "/text:processModel.userName"])
        data["iis_apppool_user"] = out.strip() if code == 0 else ""
        code, out = _run([str(APPCMD), "list", "site", site, "/text:bindings"])
        data["iis_bindings"] = out.strip() if code == 0 else ""
    else:
        warnings.append("appcmd.exe non trovato: export IIS saltato")

    code, out = _ps(
        "Get-ChildItem Cert:\\LocalMachine\\My | Select-Object Thumbprint,Subject,NotAfter,"
        "@{n='Dns';e={($_.DnsNameList | ForEach-Object { $_.Unicode }) -join ','}} | ConvertTo-Json -Compress"
    )
    if code == 0 and out.strip():
        try:
            certs = json.loads(out)
            data["certificates"] = certs if isinstance(certs, list) else [certs]
        except ValueError:
            warnings.append("elenco certificati non leggibile")

    (out_dir / "tasks").mkdir(exist_ok=True)
    code, out = _ps(
        "Get-ScheduledTask | Where-Object { $_.TaskName -like 'PortaleNovicrom*' -or $_.TaskPath -like '\\PortaleNovicrom\\*' "
        "-or $_.TaskName -like 'QCluster*' } | Select-Object TaskPath,TaskName,State,"
        "@{n='User';e={$_.Principal.UserId}},@{n='LogonType';e={[string]$_.Principal.LogonType}} | ConvertTo-Json -Compress"
    )
    tasks = []
    if code == 0 and out.strip():
        try:
            parsed = json.loads(out)
            tasks = parsed if isinstance(parsed, list) else [parsed]
        except ValueError:
            warnings.append("elenco task non leggibile")
    data["scheduled_tasks"] = tasks
    for t in tasks:
        name = str(t.get("TaskName", ""))
        path = str(t.get("TaskPath", "\\"))
        code, xml = _ps(f"Export-ScheduledTask -TaskPath '{path}' -TaskName '{name}'")
        if code == 0:
            safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in f"{path}{name}".strip("\\"))
            (out_dir / "tasks" / f"{safe}.xml").write_text(xml, encoding="utf-8")

    data["spn"] = [spn_check(h) for h in public_hostnames()]
    if data["windows_sso"]["hostname"] and data["windows_sso"]["hostname"].lower() not in public_hostnames():
        data["spn"].append(spn_check(data["windows_sso"]["hostname"]))

    code, out = _ps("Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion' | "
                    "Select-Object ProductName,DisplayVersion,CurrentBuild,EditionID | ConvertTo-Json -Compress")
    if code == 0 and out.strip():
        try:
            data["windows"] = json.loads(out)
        except ValueError:
            pass
    code, out = _ps("Get-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\IIS Extensions\\*' -ErrorAction SilentlyContinue | "
                    "Select-Object PSChildName,Version | ConvertTo-Json -Compress")
    if code == 0 and out.strip():
        try:
            data["iis_extensions"] = json.loads(out)
        except ValueError:
            pass

    _write(out_dir / "host-manifest.json", data)
    return data, warnings


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
