# -*- coding: utf-8 -*-
"""Tema scuro sempre presente in `main` e `release/prod`, qualunque strada abbia fatto il codice.

Il gancio del commit (tools/git-hooks/pre-commit) sistema gia' i file; questo script ripassa sul ramo remoto per chi
non ha il gancio (altro PC, GitHub, --no-verify). Lo lanciano la GitHub Action «Tema scuro» a ogni push e
package-release.ps1 prima del pacchetto. In un worktree temporaneo esegue `gen_dark_block.py --tutti --apply` e, solo
se cambia qualcosa, committa e pusha (solo fast-forward).

Uso: python tools/tema_scuro_automatico.py --ramo release/prod [--repo <cartella>] [--no-push]
"""
from __future__ import annotations

import argparse
import datetime as dt
import subprocess
import sys
import tempfile
from pathlib import Path


class Errore(Exception):
    pass


def git(dove: Path, *args: str, check: bool = True) -> str:
    p = subprocess.run(["git", "-C", str(dove), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise Errore(f"git {' '.join(args)} fallito:\n{p.stderr.strip() or p.stdout.strip()}")
    return p.stdout.strip()


def allinea(repo: Path, remoto: str, ramo: str, push: bool) -> str | None:
    """Rigenera sulla punta del ramo remoto; restituisce il commit creato, None se era gia' tutto a posto."""
    git(repo, "fetch", "--quiet", remoto, ramo)
    punta = git(repo, "rev-parse", f"{remoto}/{ramo}")
    wt = Path(tempfile.gettempdir()) / f"pn-scuro-{ramo.replace('/', '-')}-{dt.datetime.now():%H%M%S%f}"
    git(repo, "worktree", "add", "--detach", "--quiet", str(wt), punta)
    try:
        gen = subprocess.run([sys.executable, str(wt / "tools" / "gen_dark_block.py"), "--tutti", "--apply"], cwd=wt,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        if gen.returncode != 0:
            raise Errore(f"gen_dark_block.py:\n{gen.stdout.strip()}\n{gen.stderr.strip()}")
        git(wt, "add", "-u")
        file = git(wt, "diff", "--cached", "--name-only").splitlines()
        if not file:
            return None
        git(wt, "commit", "--quiet", "--no-verify", "-m",
            f"style: tema scuro generato in automatico ({len(file)} file)\n\ntools/tema_scuro_automatico.py")
        nuovo = git(wt, "rev-parse", "HEAD")
        print("\n".join(f"  {f}" for f in file))
        if push:
            git(wt, "push", "--quiet", remoto, f"{nuovo}:refs/heads/{ramo}")
            git(repo, "fetch", "--quiet", remoto, ramo)
        return nuovo
    finally:
        git(repo, "worktree", "remove", "--force", str(wt), check=False)
        git(repo, "worktree", "prune", check=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ramo", required=True)
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--no-push", action="store_true")
    a = ap.parse_args(argv)
    for tentativo in range(3):  # se qualcuno pusha nel frattempo si riparte dalla nuova punta
        try:
            nuovo = allinea(Path(a.repo).resolve(), a.remote, a.ramo, not a.no_push)
        except Errore as e:
            if "push" in str(e).split("fallito")[0] and tentativo < 2:
                continue
            print(f"[tema scuro] ERRORE su {a.ramo}: {e}", file=sys.stderr)
            return 1
        print(f"[tema scuro] {a.ramo}: " + (f"aggiornato, commit {nuovo[:9]}" if nuovo else "gia' a posto"))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
