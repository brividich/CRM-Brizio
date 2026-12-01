# -*- coding: utf-8 -*-
"""Bump di versione di NOVICROM HUB in un solo comando.

Applica la checklist «Bump di versione» di docs/ai/06_TESTING_AND_QUALITY_GATES.md:
aggiorna tutti i file che tools/release_guard.ps1 controlla, compresi i tre file
di doc/ ignorati da git (START_HERE, TESTING, ARCHITETTURA_...) che esistono solo
nel checkout principale, e apre la sezione `## X.Y.Z - data` nel CHANGELOG
spostandoci sotto le voci di `[Unreleased]`.

Uso (dalla radice del repo o da un worktree):
    python tools/bump_version.py 1.10.1                 # applica
    python tools/bump_version.py 1.10.1 --dry-run       # mostra cosa cambierebbe
    python tools/bump_version.py 1.11.0 --data 2026-12-04 --no-changelog

Non serve toccare il .env del server: la versione mostrata viene dal file VERSION
del pacchetto (config/app_version.py resolve_app_version). Non crea il tag
`prod-vX.Y.Z` e non rigenera SetupWizard.exe (lo fa package-release.ps1).
I file sono modificati a livello di byte: codifica e fine riga restano quelli originali.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
VERSIONE_RE = re.compile(r"^\d+\.\d+\.\d+$")

# File di doc/ ignorati da git: nei worktree non ci sono, vivono nel checkout principale.
DOC_IGNORATI = ["doc/START_HERE.md", "doc/TESTING.md", "doc/ARCHITETTURA_TARGET_E_DISMISSIONE_LEGACY.md"]


def _sub(pattern: bytes, repl, conteggio_atteso: int | None = 1):
    """Sostituzione regex su bytes; fallisce se il segnaposto non si trova."""
    rx = re.compile(pattern, re.M)

    def applica(b: bytes) -> bytes:
        nuovo, n = rx.subn(repl, b)
        if n == 0 or (conteggio_atteso is not None and n != conteggio_atteso):
            raise ValueError(f"atteso {conteggio_atteso or '>=1'} occorrenza/e di {pattern!r}, trovate {n}")
        return nuovo

    return applica


def regole(v: bytes, data: bytes | None):
    """(percorso relativo, funzione bytes->bytes) per ogni file della checklist.

    data=None lascia le date esistenti (verifica di allineamento senza bump).
    """
    d = (lambda gruppo: data if data is not None else rb"\g<" + str(gruppo).encode() + rb">")
    file_versione = lambda b: re.sub(rb"^\s*\S+", v, b, count=1)
    doc_versione = _sub(rb"(> Versione documentazione: \*\*)[^*]+(\*\*)", rb"\g<1>" + v + rb"\g<2>")
    return [
        ("VERSION", file_versione),
        ("django_app/VERSION", file_versione),
        ("django_app/config/app_version.py",
         _sub(rb'^(DEFAULT_APP_VERSION = ")[^"]+(")', rb"\g<1>" + v + rb"\g<2>")),
        ("deployment/setup_wizard.py",
         _sub(rb'^(_DEFAULT_APP_VERSION = ")[^"]+(")', rb"\g<1>" + v + rb"\g<2>")),
        ("django_app/.env.example",
         _sub(rb"^(APP_VERSION(?:_[A-Z_]+)?=)[^\r\n]*", rb"\g<1>" + v, None)),
        ("CLAUDE.md",
         _sub(rb"(Versione app corrente: \*\*)[^*]+(\*\* \()(\d{4}-\d{2}-\d{2})(\))",
              rb"\g<1>" + v + rb"\g<2>" + d(3) + rb"\g<4>")),
        ("README.md", _sub(rb"(badge/version-)\d+\.\d+\.\d+(-)", rb"\g<1>" + v + rb"\g<2>", None)),
        ("doc/README.md", doc_versione),
        *[(p, doc_versione) for p in DOC_IGNORATI],
        ("doc/STRUTTURA_ATTUALE_PORTALE.md",
         _sub(rb"(Data snapshot: )(\d{4}-\d{2}-\d{2})( \| Versione: )[^\s|]+",
              rb"\g<1>" + d(2) + rb"\g<3>" + v)),
        ("deployment/README_DEPLOY_IIS_WINDOWS.md",
         _sub(rb"(> Versione repo: \*\*)[^*]+(\*\*)", rb"\g<1>" + v + rb"\g<2>")),
        ("tools/MANUALE_ADMIN_NAVIGAZIONE_PERMESSI.md",
         _sub(rb"(Aggiornato: )(\d{4}-\d{2}-\d{2})( \(v)[^)]+(\))",
              rb"\g<1>" + d(2) + rb"\g<3>" + v + rb"\g<4>")),
    ]


def changelog(vecchia: str, nuova: str, data: str):
    def applica(b: bytes) -> bytes:
        if re.search(rb"^## " + re.escape(nuova.encode()) + rb"\s+-", b, re.M):
            raise ValueError(f"la sezione ## {nuova} esiste già")
        m = re.search(rb"^## \[Unreleased\][ \t]*(\r?\n)", b, re.M)
        if not m:
            raise ValueError("sezione ## [Unreleased] non trovata")
        nl = m.group(1)
        voce = (f"### Release: versione {nuova}".encode() + nl
                + f"- Bump di versione {vecchia} → {nuova} con `tools/bump_version.py`. "
                  f"Il tag `prod-v{nuova}` va messo al deploy.".encode("utf-8") + nl + nl)
        resto = b[m.end():].lstrip(b"\r\n")
        return b[:m.end()] + nl + f"## {nuova} - {data}".encode() + nl + nl + voce + resto
    return applica


def checkout_principale() -> Path | None:
    """Primo worktree di `git worktree list`: il checkout che contiene i file ignorati."""
    try:
        out = subprocess.run(["git", "-C", str(RADICE), "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    for riga in out.splitlines():
        if riga.startswith("worktree "):
            return Path(riga[len("worktree "):])
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Bump di versione NOVICROM HUB (checklist completa).")
    ap.add_argument("versione", help="nuova versione X.Y.Z")
    ap.add_argument("--data", default=dt.date.today().isoformat(), help="data della versione (AAAA-MM-GG, default oggi)")
    ap.add_argument("--dry-run", action="store_true", help="mostra cosa cambierebbe senza scrivere")
    ap.add_argument("--no-changelog", action="store_true", help="non aprire la sezione nel CHANGELOG")
    ap.add_argument("--doc-root", type=Path, help="cartella che contiene doc/ con i file ignorati "
                                                   "(default: questo repo, altrimenti il checkout principale)")
    a = ap.parse_args(argv)

    if not VERSIONE_RE.match(a.versione):
        ap.error("la versione deve essere nel formato X.Y.Z")
    try:
        dt.date.fromisoformat(a.data)
    except ValueError:
        ap.error("--data deve essere AAAA-MM-GG")
    vecchia = (RADICE / "VERSION").read_text(encoding="utf-8").strip()
    stessa = vecchia == a.versione
    if stessa:
        print(f"La versione è già {vecchia}: allineo solo i file rimasti indietro (date invariate).")

    principale = checkout_principale()
    piano = []
    for rel, fn in regole(a.versione.encode(), None if stessa else a.data.encode()):
        p = RADICE / rel
        if rel in DOC_IGNORATI:
            base = a.doc_root or (RADICE if p.exists() else principale)
            p = (base / rel) if base else p
        piano.append((rel, p, fn))
    if not a.no_changelog and vecchia != a.versione:
        piano.append(("CHANGELOG.md", RADICE / "CHANGELOG.md", changelog(vecchia, a.versione, a.data)))

    errori, modifiche = [], []
    for rel, p, fn in piano:
        if not p.exists():
            if rel in DOC_IGNORATI:
                # fuori da git: in CI o su un PC senza checkout principale non ci sono;
                # package-release.ps1 li allinea a VERSION quando li copia nel pacchetto
                print(f"saltato    {rel} (file ignorato da git, non presente)")
                continue
            errori.append(f"MANCA      {p}")
            continue
        b = p.read_bytes()
        try:
            n = fn(b)
        except ValueError as e:
            errori.append(f"ERRORE     {rel}: {e}")
            continue
        if n == b:
            print(f"già ok     {rel}")
        else:
            modifiche.append((p, n))
            print(f"{'cambierei' if a.dry_run else 'aggiorno '}  {p if rel in DOC_IGNORATI else rel}")

    if errori:
        print("\n".join(errori), file=sys.stderr)
        print("Nessun file scritto: correggi gli errori e rilancia.", file=sys.stderr)
        return 1
    if not a.dry_run:
        for p, n in modifiche:
            p.write_bytes(n)
    print(f"\n{vecchia} → {a.versione}: {len(modifiche)} file {'da aggiornare' if a.dry_run else 'aggiornati'}.")
    if not a.dry_run and modifiche:
        print(f"Resta a mano il tag prod-v{a.versione} sul commit deployato (il .env del server non serve: "
              "vince il file VERSION del pacchetto). Verifica con tools/release_guard.ps1.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
