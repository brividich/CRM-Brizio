"""Nomi leggibili per i processi Python dell'HUB su Windows.

In Gestione attività ogni servizio compare come ``python.exe``. Il nome di un processo
è il nome del suo eseguibile, quindi qui si prepara nel venv una copia dell'interprete
con il nome del servizio (``hub-web.exe``, ``hub-qcluster.exe``...), insieme alle DLL
che le servono per partire. La copia è un interprete vero, non il lanciatore del venv:
il servizio resta un processo solo, con il suo nome.

Solo libreria standard: si usa prima di Django, anche dagli script di avvio::

    python -m config.nomi_processi qcluster   # stampa l'eseguibile da usare
    python -m config.nomi_processi tutti      # prepara tutte le copie

Se qualcosa non torna (copia non riuscita, prova fallita) l'eseguibile da usare resta
``python.exe``: il servizio parte comunque, solo senza il nome.
"""

from __future__ import annotations

import multiprocessing
import os
import shutil
import subprocess
import sys
from pathlib import Path

NOMI = {
    "web": "hub-web.exe",
    "qcluster": "hub-qcluster.exe",
    "registro_log": "hub-registro-log.exe",
    "collector_cnc": "hub-collector-cnc.exe",
}
_DLL = ("python3*.dll", "vcruntime140*.dll")
_APP_DIR = Path(__file__).resolve().parent.parent


def allinea_figli() -> None:
    """Fa partire i processi figli (multiprocessing) dalla stessa copia con nome.

    In un venv multiprocessing avvia i figli da ``sys._base_executable``, che per una
    copia rinominata punta a un file inesistente nella cartella di Python: senza questo
    il qcluster non riuscirebbe ad avviare i suoi worker.
    """
    base = getattr(sys, "_base_executable", "") or ""
    if os.name == "nt" and sys.executable and not os.path.exists(base):
        sys._base_executable = sys.executable


def _da_aggiornare(origine: Path, copia: Path) -> bool:
    if not copia.exists():
        return True
    a, b = origine.stat(), copia.stat()
    return a.st_size != b.st_size or int(a.st_mtime) != int(b.st_mtime)


def _copia(origine: Path, copia: Path) -> None:
    if _da_aggiornare(origine, copia):
        shutil.copy2(origine, copia)


def _prova(eseguibile: Path) -> bool:
    """La copia parte, vede il venv e avvia un figlio con il suo stesso nome."""
    try:
        esito = subprocess.run(
            [str(eseguibile), "-m", "config.nomi_processi", "--prova"],
            cwd=str(_APP_DIR), capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return esito.returncode == 0 and esito.stdout.strip().lower() == eseguibile.name.lower()


def prepara(ruolo: str, *, scripts: Path | None = None, base: Path | None = None) -> Path:
    """Crea o aggiorna la copia con nome per ``ruolo`` e restituisce l'eseguibile da usare."""
    python = Path(sys.executable)
    nome = NOMI.get(ruolo)
    in_venv = sys.prefix != sys.base_prefix
    if os.name != "nt" or not nome or not (in_venv or scripts):
        return python
    scripts = scripts or Path(sys.prefix) / "Scripts"
    base = base or Path(sys.base_prefix)
    python = scripts / "python.exe" if (scripts / "python.exe").exists() else python
    copia = scripts / nome
    try:
        for modello in _DLL:
            for dll in base.glob(modello):
                try:
                    _copia(dll, scripts / dll.name)
                except PermissionError:
                    # DLL in uso da un servizio già avviato: resta quella presente.
                    if not (scripts / dll.name).exists():
                        raise
        try:
            _copia(base / "python.exe", copia)
        except PermissionError:
            if not copia.exists():
                raise
    except OSError as exc:
        print(f"nomi_processi: copia di {nome} non riuscita ({exc}); resta python.exe", file=sys.stderr)
        return python
    if not _prova(copia):
        print(f"nomi_processi: {nome} non supera la prova; resta python.exe", file=sys.stderr)
        return python
    return copia


def _nome_immagine(coda) -> None:
    import ctypes

    buffer = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, 1024)
    coda.put(os.path.basename(buffer.value))


def _prova_figlio() -> int:
    if sys.prefix == sys.base_prefix:
        return 1
    allinea_figli()
    coda = multiprocessing.Queue()
    figlio = multiprocessing.Process(target=_nome_immagine, args=(coda,))
    figlio.start()
    try:
        nome = coda.get(timeout=30)
    finally:
        figlio.join(10)
    import ssl  # noqa: F401 - le estensioni di Python devono caricarsi dalla copia

    print(nome)
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--prova"]:
        return _prova_figlio()
    if len(argv) != 1 or argv[0] not in {*NOMI, "tutti"}:
        print(f"uso: python -m config.nomi_processi <{'|'.join(NOMI)}|tutti>", file=sys.stderr)
        return 2
    if argv[0] == "tutti":
        for ruolo in NOMI:
            print(f"{ruolo}\t{prepara(ruolo)}")
        return 0
    print(prepara(argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
