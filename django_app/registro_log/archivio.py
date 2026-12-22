"""Archivio dei log: un file al giorno per flusso, catena di hash riga per riga, sigillo giornaliero.

Formato di una riga (JSON, chiavi ordinate, una per riga)::

    {"d": <dati della riga>, "f": <id fonte>, "n": <numero riga>, "r": "<ricevuto il, ISO>", "x": "<hash>"}

``x`` = SHA-256 di ``hash della riga prima`` + ``la riga senza x`` (JSON canonico). La
prima riga di ogni giorno parte da ``seme(giorno, flusso)``. Una riga cambiata, tolta o aggiunta
rompe la catena da lì in avanti.

Flussi (``flussi.py``): ogni riga va nel file del suo flusso, ``AAAA/MM/<flusso>/registro-AAAA-MM-GG.jsonl``,
con catena e sigillo propri. I file scritti prima dei flussi (``AAAA/MM/registro-AAAA-MM-GG.jsonl``) sono il
flusso storico ``tutto``: si leggono, si verificano e si conservano come prima, con le formule di prima.

Chiusura del giorno (:func:`sigilla_mancanti`, dal ciclo del qcluster): il file viene
compresso (``.jsonl.gz``), riletto per ricalcolare la catena e chiuso da un
:class:`~registro_log.models.SigilloGiorno` per (giorno, flusso)::

    storico «tutto»:
      v1: hash_sigillo = SHA-256("v1|giorno|righe|hash_ultima_riga|sha256_file|hash_precedente")
      v2: hash_sigillo = HMAC-SHA256(chiave, "v2|giorno|righe|hash_ultima_riga|sha256_file|hash_precedente")
    flussi:
      v1: hash_sigillo = SHA-256("v1|giorno|flusso|righe|hash_ultima_riga|sha256_file|hash_precedente")
      v2: hash_sigillo = HMAC-SHA256(chiave, "v2|giorno|flusso|righe|hash_ultima_riga|sha256_file|hash_precedente")

v2 si usa quando è configurata la chiave ``REGISTRO_LOG_CHIAVE_SIGILLO`` (config/.env): senza la
chiave nessuno può rifare un sigillo valido, nemmeno chi riscrive file e database. I sigilli v1
già creati restano verificabili con la loro formula. ``hash_precedente`` è il sigillo del giorno prima
dello stesso flusso: i giorni sono legati tra loro come le righe dentro il giorno. Da quando un flusso
ha il primo file, anche i suoi giorni senza righe hanno un sigillo (continuità).

Le copie (cartella di rete e/o SharePoint) portano anche ``<giorno>.sigillo.json`` con
le regole per rifare il calcolo senza il portale.
"""
from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import logging
import os
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from time import monotonic

from django.conf import settings
from django.utils import timezone

from . import flussi
from .flussi import TUTTO

logger = logging.getLogger(__name__)

ZERO = "0" * 64
VERSIONE = "v1"  # senza chiave
VERSIONE_HMAC = "v2"  # con la chiave REGISTRO_LOG_CHIAVE_SIGILLO
COME_VERIFICARE = (
    "Ogni riga e' JSON con chiavi ordinate. Togliere la chiave x, riscrivere la riga con chiavi "
    "ordinate e separatori ',' ':' (UTF-8, senza escape ASCII): x = SHA-256(x della riga prima + riga). "
    "La prima riga parte da SHA-256('registro_log|AAAA-MM-GG') per lo storico e da "
    "SHA-256('registro_log|<flusso>|AAAA-MM-GG') per i flussi (ads, accessi, riservati, apparati, consultazioni). "
    "Sigillo v1: hash_sigillo = SHA-256('v1|AAAA-MM-GG|righe|hash_ultima_riga|sha256_file|hash_precedente'); "
    "per i flussi 'v1|AAAA-MM-GG|<flusso>|righe|...'. "
    "Sigillo v2: hash_sigillo = HMAC-SHA256(chiave, 'v2|AAAA-MM-GG|righe|hash_ultima_riga|sha256_file|hash_precedente'), "
    "per i flussi 'v2|AAAA-MM-GG|<flusso>|righe|...', con la chiave custodita fuori dal portale. "
    "hash_precedente e' il sigillo del giorno prima dello stesso flusso. "
    "I sigilli si confrontano anche con le ricevute settimanali via mail."
)
NOME = "registro-"


class ChiaveMancante(RuntimeError):
    """Sigillo v2 da calcolare o verificare senza la chiave configurata."""


def chiave_sigillo() -> bytes:
    return str(getattr(settings, "REGISTRO_LOG_CHIAVE_SIGILLO", "") or "").strip().encode("utf-8")


def versione_corrente() -> str:
    """La versione dei sigilli nuovi: v2 con la chiave, v1 senza (Conformità lo segna in rosso)."""
    return VERSIONE_HMAC if chiave_sigillo() else VERSIONE


def cartella_predefinita() -> Path:
    return Path(settings.PRIVATE_ATTACHMENTS_ROOT) / "registro_log" / "archivio"


def cartella() -> Path:
    from .models import Impostazioni

    scelta = (Impostazioni.corrente().cartella_archivio or "").strip()
    return Path(scelta) if scelta else cartella_predefinita()


def _stessa(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a).lower() == str(b).lower()


# ── Percorsi ─────────────────────────────────────────────────────────────────


def percorso(giorno: date, base: Path | None = None, flusso: str = TUTTO) -> Path:
    base = base or cartella()
    mese = base / f"{giorno:%Y}" / f"{giorno:%m}"
    if flusso != TUTTO:
        mese = mese / flusso
    return mese / f"{NOME}{giorno:%Y-%m-%d}.jsonl"


def percorso_gz(giorno: date, base: Path | None = None, flusso: str = TUTTO) -> Path:
    return percorso(giorno, base, flusso).with_suffix(".jsonl.gz")


def giorno_del_nome(nome: str) -> date | None:
    """``registro-2026-11-15.jsonl(.gz)`` → data; None per altri file (es. ``registro-cartella-precedente-…``)."""
    if not nome.startswith(NOME):
        return None
    try:
        return datetime.strptime(nome[len(NOME):len(NOME) + 10], "%Y-%m-%d").date()
    except ValueError:
        return None


def file_archivio(base: Path | None = None):
    """Tutti i file dell'archivio: ``(percorso, flusso)``. Storico in ``AAAA/MM``, flussi in ``AAAA/MM/<flusso>``."""
    base = base or cartella()
    if not base.exists():
        return
    for p in sorted(base.glob(f"*/*/{NOME}*")):
        if p.is_file():
            yield p, TUTTO
    for p in sorted(base.glob(f"*/*/*/{NOME}*")):
        if p.is_file() and p.parent.name in flussi.FLUSSI:
            yield p, p.parent.name


def flusso_del_file(rel: str) -> str:
    """Il flusso di un file dal suo percorso relativo (``2026/11/ads/registro-…`` → ``ads``)."""
    parti = rel.replace("\\", "/").split("/")
    return parti[-2] if len(parti) >= 2 and parti[-2] in flussi.FLUSSI else TUTTO


# ── Catena e sigillo ─────────────────────────────────────────────────────────


def seme(giorno: date, flusso: str = TUTTO) -> str:
    testo = f"registro_log|{giorno:%Y-%m-%d}" if flusso == TUTTO else f"registro_log|{flusso}|{giorno:%Y-%m-%d}"
    return hashlib.sha256(testo.encode()).hexdigest()


def canonica(corpo: dict) -> str:
    return json.dumps(corpo, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def hash_riga(precedente: str, corpo: dict) -> str:
    return hashlib.sha256((precedente + canonica(corpo)).encode("utf-8")).hexdigest()


def hash_sigillo(giorno: date, righe: int, ultima: str, sha_file: str, precedente: str, versione: str = VERSIONE,
                 flusso: str = TUTTO) -> str:
    fl = "" if flusso == TUTTO else f"{flusso}|"
    testo = f"{versione}|{giorno:%Y-%m-%d}|{fl}{righe}|{ultima}|{sha_file}|{precedente}".encode("utf-8")
    if versione == VERSIONE_HMAC:
        chiave = chiave_sigillo()
        if not chiave:
            raise ChiaveMancante("Chiave del sigillo (REGISTRO_LOG_CHIAVE_SIGILLO) non configurata su questo server.")
        return hmac.new(chiave, testo, hashlib.sha256).hexdigest()
    if versione != VERSIONE:
        raise ValueError(f"Versione del sigillo sconosciuta: {versione}")
    return hashlib.sha256(testo).hexdigest()


def _rilega(righe_testo, giorno: date, n: int, x: str):
    """Righe di un file del giorno rinumerate e incatenate dopo la riga ``n`` (hash ``x``)."""
    for testo in righe_testo:
        testo = testo.strip()
        if not testo:
            continue
        try:
            riga = json.loads(testo)
        except ValueError:
            logger.warning("Registro accessi: riga illeggibile tolta durante l'unione del %s", giorno)
            continue
        n += 1
        corpo = {"d": riga.get("d"), "f": riga.get("f"), "n": n, "r": riga.get("r")}
        x = hash_riga(x, corpo)
        yield canonica({**corpo, "x": x}), n, x


def unisci_giorno(prima: Path, dopo: Path, giorno: date, flusso: str = TUTTO) -> int:
    """Un solo file per il giorno e il flusso: le righe di ``prima`` (scritte prima), poi quelle di ``dopo``.

    Solo per un giorno non ancora sigillato: la catena si rifà dal seme del giorno e del flusso. ``prima`` viene tolto.
    """
    tmp = dopo.with_name(dopo.name + ".unione")
    n, x = 0, seme(giorno, flusso)
    with open(tmp, "w", encoding="utf-8", newline="\n") as out:
        for f in (prima, dopo):
            with open(f, encoding="utf-8") as fh:
                for testo, n, x in _rilega(fh, giorno, n, x):
                    out.write(testo + "\n")
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, dopo)
    prima.unlink()
    return n


def sposta_archivio(da: Path, a: Path) -> list[tuple[str, str]]:
    """Porta i file dell'archivio dalla cartella ``da`` alla cartella ``a`` (cambio di «Cartella dell'archivio»).

    Vale per lo storico e per ogni flusso. Un giorno presente in tutte e due, non ancora sigillato (il giorno
    in corso), diventa un file solo (:func:`unisci_giorno`). Un giorno già sigillato non si tocca: il file
    della cartella vecchia resta accanto, con il nome ``registro-cartella-precedente-…``. Torna
    ``[(file, esito)]`` con esito «spostato», «unito» o «tenuto a parte».
    """
    from .models import SigilloGiorno

    esiti: list[tuple[str, str]] = []
    if not da.exists() or _stessa(da, a):
        return esiti
    for p, flusso in list(file_archivio(da)):
        rel = p.relative_to(da)
        dest = a / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        giorno = giorno_del_nome(p.name)
        # File del giorno ancora aperto, ma il giorno è già stato sigillato dall'altra cartella: resta accanto.
        sigillato = bool(giorno) and p.name.endswith(".jsonl") and SigilloGiorno.objects.filter(
            giorno=giorno, flusso=flusso).exists()
        if not dest.exists() and not sigillato:
            shutil.move(str(p), str(dest))
            esiti.append((str(rel), "spostato"))
            continue
        if dest.exists() and not sigillato and giorno and p.name.endswith(".jsonl") and dest.name.endswith(".jsonl"):
            unisci_giorno(p, dest, giorno, flusso)
            esiti.append((str(rel), "unito"))
            continue
        accanto = dest.with_name(dest.name.replace(NOME, f"{NOME}cartella-precedente-", 1))
        shutil.move(str(p), str(accanto))
        esiti.append((str(rel), "tenuto a parte"))
    return esiti


# ── Scrittura (solo il processo del raccoglitore) ─────────────────────────────


class _FileAperto:
    """Il file del giorno di un flusso, aperto in aggiunta, con la sua catena."""

    def __init__(self, giorno: date, flusso: str):
        self.giorno, self.flusso = giorno, flusso
        self.fh = None
        self.n = 0
        self.ultimo = seme(giorno, flusso)


class Scrittore:
    """Scrive le righe del giorno in corso, un file per flusso. Un solo scrittore per cartella (il raccoglitore)."""

    def __init__(self, base: Path | None = None):
        self.base = base or cartella()
        self._aperti: dict[str, _FileAperto] = {}
        self._giorno: date | None = None
        self.riparazioni: list[str] = []

    @property
    def giorno(self) -> date | None:
        return self._giorno

    @giorno.setter
    def giorno(self, valore) -> None:
        # ``None`` (cambio di cartella): alla prossima riga si riaprono i file e si riprendono le catene dal file.
        if valore is None:
            self.chiudi()
            self._aperti = {}
        self._giorno = valore

    @property
    def n(self) -> int:
        """Righe scritte oggi in tutti i flussi (per il battito)."""
        return sum(f.n for f in self._aperti.values() if f.giorno == self._giorno)

    def righe_per_flusso(self) -> dict[str, int]:
        return {fl: f.n for fl, f in self._aperti.items() if f.giorno == self._giorno}

    def _apri(self, giorno: date, flusso: str) -> _FileAperto:
        vecchio = self._aperti.pop(flusso, None)
        if vecchio is not None:
            self._chiudi_file(vecchio)
        p = percorso(giorno, self.base, flusso)
        p.parent.mkdir(parents=True, exist_ok=True)
        f = _FileAperto(giorno, flusso)
        if p.exists():
            self._riprendi(p, f)
        f.fh = open(p, "a", encoding="utf-8", newline="\n")
        self._aperti[flusso] = f
        return f

    def _riprendi(self, p: Path, f: _FileAperto) -> None:
        """Riapertura nello stesso giorno (riavvio): riparte dall'ultima riga intera del file del flusso.

        Una riga tagliata a metà (arresto durante la scrittura) viene tolta dal file e
        annotata: finisce tra le interruzioni, così la verifica la ritrova spiegata.
        """
        dati = p.read_bytes()
        buone = dati if dati.endswith(b"\n") or not dati else dati[: dati.rfind(b"\n") + 1]
        if len(buone) != len(dati):
            with open(p, "r+b") as fh:
                fh.truncate(len(buone))
            self.riparazioni.append(f"{p.name} ({f.flusso}): tolta una riga incompleta di {len(dati) - len(buone)} byte")
        righe = buone.decode("utf-8", errors="replace").splitlines()
        if righe:
            ultima = json.loads(righe[-1])
            f.n, f.ultimo = int(ultima["n"]), str(ultima["x"])

    def scrivi(self, fonte_id: int | None, dati: dict, ricevuto: datetime | None = None,
               flusso: str = TUTTO) -> tuple[date, int]:
        ricevuto = ricevuto or timezone.now()
        giorno = self._giorno_di_scrittura(timezone.localdate(ricevuto), flusso)
        if giorno != self._giorno:
            # Giorno nuovo: si chiudono i file degli altri giorni (il ciclo li comprime e li sigilla).
            for fl in [fl for fl, f in self._aperti.items() if f.giorno != giorno]:
                self._chiudi_file(self._aperti.pop(fl))
            self._giorno = giorno
        f = self._aperti.get(flusso)
        if f is None or f.fh is None or f.giorno != giorno:
            f = self._apri(giorno, flusso)
        n = f.n + 1
        corpo = {"d": dati, "f": fonte_id, "n": n, "r": ricevuto.isoformat(timespec="milliseconds")}
        x = hash_riga(f.ultimo, corpo)
        try:
            f.fh.write(canonica({**corpo, "x": x}) + "\n")
            # Subito al sistema: se la scrittura fallisce si perde al massimo questa riga, non le righe
            # già annotate come scritte (consultazioni, Microsoft 365, voci del catalogo) ferme nel buffer.
            f.fh.flush()
        except Exception:
            # Riga forse scritta a metà: si chiude il file, alla prossima scrittura _riprendi la toglie.
            fh, f.fh = f.fh, None
            self._aperti.pop(flusso, None)
            try:
                fh.close()
            except Exception:  # noqa: BLE001
                pass
            raise
        f.n, f.ultimo = n, x
        return giorno, n

    def _giorno_di_scrittura(self, giorno: date, flusso: str) -> date:
        """Il giorno del file in cui scrivere: mai un giorno già passato e già chiuso.

        Una riga ricevuta prima di mezzanotte e scritta dopo (o rimasta in coda una notte) va nel giorno in
        corso: il file del suo giorno potrebbe essere già compresso e sigillato, e un file nuovo accanto al
        sigillo resterebbe fuori dal sigillo, dalla copia e dalla conservazione. L'ora vera resta nella riga.
        """
        if self._giorno is not None and giorno < self._giorno:
            return self._giorno
        oggi = timezone.localdate()
        if giorno < oggi:
            from .models import SigilloGiorno

            if percorso_gz(giorno, self.base, flusso).exists() or SigilloGiorno.objects.filter(
                    giorno=giorno, flusso=flusso).exists():
                return oggi
        return giorno

    @staticmethod
    def _chiudi_file(f: _FileAperto) -> None:
        if f.fh is None:
            return
        try:
            f.fh.flush()
            os.fsync(f.fh.fileno())
        finally:
            f.fh.close()
            f.fh = None

    def flush(self) -> None:
        for f in self._aperti.values():
            if f.fh is not None:
                f.fh.flush()
                os.fsync(f.fh.fileno())

    def chiudi(self) -> None:
        """Chiude i file; i contatori restano (alla prossima riga il file si riapre e la catena riprende dal file)."""
        errore = None
        for f in self._aperti.values():
            try:
                self._chiudi_file(f)
            except Exception as exc:  # noqa: BLE001 - si chiudono comunque gli altri
                errore = errore or exc
        if errore is not None:
            raise errore


# ── Lettura e verifica ───────────────────────────────────────────────────────


def _apri_lettura(giorno: date, base: Path | None = None, flusso: str = TUTTO):
    gz = percorso_gz(giorno, base, flusso)
    if gz.exists():
        return gzip.open(gz, "rt", encoding="utf-8")
    p = percorso(giorno, base, flusso)
    if p.exists():
        return open(p, encoding="utf-8")
    return None


def file_del_giorno(giorno: date, base: Path | None = None, *, escludi=()) -> list[tuple[str, object]]:
    """I file presenti di un giorno, aperti in lettura: ``[(flusso, fh)]`` (storico prima, poi i flussi)."""
    out = []
    for flusso in flussi.TUTTI:
        if flusso in escludi:
            continue
        fh = _apri_lettura(giorno, base, flusso)
        if fh is not None:
            out.append((flusso, fh))
    return out


def leggi_riga(giorno: date, numero: int, flusso: str = TUTTO) -> dict | None:
    """La riga ``numero`` del giorno e del flusso (per il dettaglio di un evento). None se il file non c'è più."""
    fh = _apri_lettura(giorno, flusso=flusso or TUTTO)
    if fh is None:
        return None
    with fh:
        for testo in fh:
            if f'"n":{numero},' in testo:
                riga = json.loads(testo)
                if int(riga.get("n", -1)) == numero:
                    return riga
    return None


def ricalcola(righe_testo, giorno: date, flusso: str = TUTTO) -> dict:
    """Ricalcola la catena di un giorno. ``{"righe", "ultimo", "errore"}``; errore vuoto se integra."""
    precedente, n = seme(giorno, flusso), 0
    for i, testo in enumerate(righe_testo, start=1):
        testo = testo.rstrip("\n")
        if not testo:
            continue
        try:
            riga = json.loads(testo)
            x = riga.pop("x")
        except (ValueError, KeyError):
            return {"righe": n, "ultimo": precedente, "errore": f"riga {i} non leggibile"}
        if int(riga.get("n", -1)) != n + 1:
            return {"righe": n, "ultimo": precedente, "errore": f"riga {i}: numerazione interrotta (attesa {n + 1})"}
        atteso = hash_riga(precedente, riga)
        if atteso != x:
            return {"righe": n, "ultimo": precedente, "errore": f"riga {i}: impronta diversa, il contenuto è stato cambiato"}
        precedente, n = x, n + 1
    return {"righe": n, "ultimo": precedente, "errore": ""}


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for blocco in iter(lambda: fh.read(1 << 20), b""):
            h.update(blocco)
    return h.hexdigest()


def _sigillo_prima(giorno: date, flusso: str = TUTTO):
    from .models import SigilloGiorno

    return SigilloGiorno.objects.filter(giorno__lt=giorno, flusso=flusso).order_by("-giorno").first()


def sigilla(giorno: date, flusso: str = TUTTO):
    """Comprime il file del giorno e del flusso (se c'è), ricalcola la catena e crea il sigillo."""
    from .models import SigilloGiorno

    if SigilloGiorno.objects.filter(giorno=giorno, flusso=flusso).exists():
        return None
    base = cartella()
    p, gz = percorso(giorno, base, flusso), percorso_gz(giorno, base, flusso)
    if p.exists():
        tmp = gz.with_suffix(".gz.tmp")
        with open(p, "rb") as src, open(tmp, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as dst:
                shutil.copyfileobj(src, dst)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, gz)
        p.unlink()
    esito = {"righe": 0, "ultimo": "", "errore": ""}
    sha, byte, nome = "", 0, ""
    if gz.exists():
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            esito = ricalcola(fh, giorno, flusso)
        sha, byte, nome = _sha256_file(gz), gz.stat().st_size, gz.relative_to(base).as_posix()
    prima = _sigillo_prima(giorno, flusso)
    precedente = prima.hash_sigillo if prima else ZERO
    versione = versione_corrente()
    s = SigilloGiorno.objects.create(
        giorno=giorno, flusso=flusso, file=nome, righe=esito["righe"], byte=byte, hash_ultima_riga=esito["ultimo"],
        sha256_file=sha, hash_precedente=precedente, versione=versione,
        hash_sigillo=hash_sigillo(giorno, esito["righe"], esito["ultimo"], sha, precedente, versione, flusso),
        verificato_il=timezone.now(), verifica_ok=not esito["errore"],
        verifica_esito=esito["errore"] or "Catena integra alla chiusura del giorno.",
    )
    if esito["errore"]:
        logger.critical("Registro accessi: il giorno %s (%s) non torna già alla chiusura: %s", giorno, flusso, esito["errore"])
    # Seconda àncora: il sigillo finisce anche nell'audit del portale, che ha la sua catena mensile
    # (core.audit_sigilli). Per alterare un giorno andrebbero alterate due catene indipendenti.
    from core.audit import log_action

    log_action(None, "registro_log_sigillo", "registro_log", {
        "giorno": giorno.isoformat(), "flusso": flusso, "righe": s.righe, "sha256_file": s.sha256_file,
        "hash_sigillo": s.hash_sigillo, "versione": s.versione,
    }, oggetto_tipo=OGGETTO_AUDIT, oggetto_id=f"{giorno:%Y-%m-%d}|{flusso}")
    return s


def sigilla_mancanti(oggi: date | None = None, *, giorno_aperto: date | None = None) -> list:
    """Sigilla, in ordine e per ogni flusso, i giorni conclusi ancora senza sigillo.

    Un flusso parte dal suo primo file (o dal giorno dopo il suo ultimo sigillo) fino a ieri, anche nei giorni
    senza righe. Lo storico «tutto» si ferma all'ultimo suo file: dopo, si scrive solo nei flussi. Un giorno
    ancora aperto dal raccoglitore (``giorno_aperto``) non si tocca.
    """
    from .models import SigilloGiorno

    oggi = oggi or timezone.localdate()
    fine = min(oggi, giorno_aperto) if giorno_aperto else oggi
    su_disco = giorni_per_flusso()
    creati = []
    for flusso in flussi.TUTTI:
        giorni = sorted(su_disco.get(flusso, ()))
        ultimo = SigilloGiorno.objects.filter(flusso=flusso).order_by("-giorno").values_list("giorno", flat=True).first()
        if ultimo:
            inizio = ultimo + timedelta(days=1)
        elif giorni:
            inizio = giorni[0]
        else:
            continue
        stop = fine
        if flusso == TUTTO:
            if not giorni:
                continue
            stop = min(stop, giorni[-1] + timedelta(days=1))
        g = inizio
        while g < stop:
            s = sigilla(g, flusso)
            if s:
                creati.append(s)
            g += timedelta(days=1)
    return creati


def giorni_per_flusso(base: Path | None = None) -> dict[str, set[date]]:
    out: dict[str, set[date]] = {}
    for p, flusso in file_archivio(base):
        g = giorno_del_nome(p.name)
        if g and (p.name.endswith(".jsonl") or p.name.endswith(".jsonl.gz")):
            out.setdefault(flusso, set()).add(g)
    return out


def _giorni_su_disco(base: Path | None = None, flusso: str | None = None) -> list[date]:
    """Giorni con almeno un file (di un flusso o, con ``flusso=None``, di tutti)."""
    per = giorni_per_flusso(base)
    if flusso is not None:
        return sorted(per.get(flusso, ()))
    return sorted(set().union(*per.values())) if per else []


OGGETTO_AUDIT = "registro_log.sigillo"


def _era_con_chiave(s) -> bool:
    """True se l'audit del portale dice che il sigillo di quel giorno e flusso era stato creato con la chiave (v2).

    Seconda àncora contro il declassamento: chi riscrive file e sigilli senza la chiave può rifarli solo v1,
    ma la voce dell'audit (catena mensile propria) resta v2.
    """
    from core.models import AuditLog

    flusso = s.flusso or TUTTO
    voci = AuditLog.objects.filter(azione="registro_log_sigillo", oggetto_tipo=OGGETTO_AUDIT,
                                   oggetto_id=f"{s.giorno:%Y-%m-%d}|{flusso}")
    if not voci.exists():
        # Voci di prima dell'aggancio all'oggetto: si cercano nei giorni dopo quello sigillato.
        inizio = timezone.make_aware(datetime.combine(s.giorno, datetime.min.time()))
        voci = AuditLog.objects.filter(azione="registro_log_sigillo", oggetto_tipo="",
                                       created_at__gte=inizio, created_at__lt=inizio + timedelta(days=60))
    for d in voci.values_list("dettaglio", flat=True):
        d = d or {}
        if (d.get("giorno") == s.giorno.isoformat() and (d.get("flusso") or TUTTO) == flusso
                and d.get("versione") == VERSIONE_HMAC):
            return True
    return False


def verifica_sigillo(s) -> tuple[bool, str]:
    """Ricontrolla un giorno di un flusso: file presente, impronta del file, catena delle righe, sigillo."""
    if s.eliminato_il:
        return True, "File eliminato a fine conservazione: resta il sigillo."
    flusso = s.flusso or TUTTO
    precedente_atteso = ZERO
    prima = _sigillo_prima(s.giorno, flusso)
    if prima:
        precedente_atteso = prima.hash_sigillo
    if s.hash_precedente != precedente_atteso:
        return False, "Il collegamento con il giorno prima non torna: la catena dei giorni è rotta."
    if (s.versione or VERSIONE) == VERSIONE:
        # Da un sigillo con chiave non si torna indietro: un v1 dopo un v2, o un v1 che l'audit ricorda v2,
        # è un sigillo rifatto da chi non aveva la chiave.
        if prima is not None and prima.versione == VERSIONE_HMAC:
            return False, "Sigillo senza chiave (v1) dopo un sigillo con chiave (v2): è stato rifatto senza la chiave."
        if chiave_sigillo() and _era_con_chiave(s):
            return False, "Sigillo senza chiave (v1), ma l'audit del portale lo registra creato con la chiave (v2): è stato rifatto."
    try:
        atteso = hash_sigillo(s.giorno, s.righe, s.hash_ultima_riga, s.sha256_file, s.hash_precedente,
                              s.versione or VERSIONE, flusso)
    except ChiaveMancante:
        return False, "Sigillo con chiave (v2) ma la chiave REGISTRO_LOG_CHIAVE_SIGILLO non è configurata: non verificabile."
    except ValueError as exc:
        return False, str(exc)
    if not hmac.compare_digest(atteso, s.hash_sigillo):
        return False, "Il sigillo non corrisponde ai suoi dati: è stato modificato (o la chiave è cambiata)."
    if not s.file:
        return (s.righe == 0), ("Giorno senza righe." if s.righe == 0 else "Manca il file del giorno.")
    if flusso_del_file(s.file) != flusso:
        return False, "Il file indicato dal sigillo non è nella cartella del suo flusso."
    gz = cartella() / s.file
    if not gz.exists():
        return False, "Il file del giorno non c'è più."
    if _sha256_file(gz) != s.sha256_file:
        return False, "Il file del giorno è cambiato dopo la chiusura."
    with gzip.open(gz, "rt", encoding="utf-8") as fh:
        esito = ricalcola(fh, s.giorno, flusso)
    if esito["errore"]:
        return False, esito["errore"]
    if (esito["righe"], esito["ultimo"]) != (s.righe, s.hash_ultima_riga):
        return False, "Il numero di righe o l'ultima impronta non coincidono con il sigillo."
    return True, f"Integro: {s.righe} righe."


def verifica(sigilli) -> dict:
    """Verifica e annota i sigilli indicati. ``{"verificati", "rotti": [giorni]}`` (un giorno una volta sola)."""
    from .models import SigilloGiorno

    rotti, n = [], 0
    for s in sigilli:
        ok, testo = verifica_sigillo(s)
        SigilloGiorno.objects.filter(pk=s.pk).update(verificato_il=timezone.now(), verifica_ok=ok, verifica_esito=testo[:500])
        n += 1
        if not ok:
            if s.giorno not in rotti:
                rotti.append(s.giorno)
            logger.critical("Registro accessi: archivio NON integro il %s (flusso %s): %s", s.giorno, s.flusso, testo)
    return {"verificati": n, "rotti": rotti}


def verifica_a_rotazione(quanti: int = 7 * len(flussi.TUTTI), *, secondi: float | None = None, stato: dict | None = None,
                         salva=None) -> dict:
    """Ogni giorno: i sigilli verificati da più tempo (tutto l'archivio ruota in qualche settimana).

    Con ``secondi`` si ferma tra un sigillo e l'altro quando il tempo è finito: ``restano`` dice quanti ne mancano e il
    giro dopo riparte da ``stato`` (gli esiti parziali). ``salva(stato)`` è chiamata prima e dopo ogni sigillo: se il
    lavoro viene ucciso a metà di un file, quel sigillo si salta per oggi invece di bloccare tutti gli altri.
    """
    from .models import SigilloGiorno

    s = {"verificati": 0, "rotti": [], "saltati": [], "in_corso": None, **(stato or {})}
    salva = salva or (lambda _s: None)
    if s["in_corso"]:
        logger.error("Registro accessi: verifica del sigillo %s interrotta a metà, saltato per oggi", s["in_corso"])
        s["saltati"], s["in_corso"] = [*s["saltati"], s["in_corso"]], None
    mezzanotte = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    # Chi è già stato verificato oggi non si ripete: con un archivio piccolo il giro finisce prima di «quanti».
    coda = list(SigilloGiorno.objects.filter(eliminato_il__isnull=True).exclude(pk__in=s["saltati"])
                .exclude(verificato_il__gte=mezzanotte).order_by("verificato_il", "giorno", "flusso")
                [:max(0, quanti - s["verificati"] - len(s["saltati"]))])
    inizio, fatti = monotonic(), 0
    for sigillo in coda:
        if secondi is not None and fatti and monotonic() - inizio >= secondi:
            break
        s["in_corso"] = sigillo.pk
        salva(s)
        esito = verifica([sigillo])
        fatti += 1
        s["in_corso"] = None
        s["verificati"] += 1
        s["rotti"] = [*s["rotti"], *(g.isoformat() for g in esito["rotti"] if g.isoformat() not in s["rotti"])]
        salva(s)
    return {**s, "restano": len(coda) - fatti}


def stato_giorni(sigilli) -> dict[date, dict]:
    """Sigilli raggruppati per giorno: righe di tutti i flussi, esito peggiore, copia completa.

    ``ok``: False se un flusso del giorno non è integro, None se uno non è ancora verificato, altrimenti True.
    """
    out: dict[date, dict] = {}
    for g, righe, ok, copia in sigilli.values_list("giorno", "righe", "verifica_ok", "copia_il"):
        x = out.setdefault(g, {"righe": 0, "ok": True, "copiato": True, "flussi": 0})
        x["righe"] += righe or 0
        x["flussi"] += 1
        if ok is False:
            x["ok"] = False
        elif ok is None and x["ok"] is not False:
            x["ok"] = None
        if copia is None:
            x["copiato"] = False
    return out


def insiemi_sigilli() -> dict:
    """Gli insiemi di sigilli delle tessere della pagina Archivio (stessi del filtro ``?giorni=``)."""
    from .models import SigilloGiorno

    return {
        "non_integri": SigilloGiorno.objects.filter(verifica_ok=False),
        "da_copiare": SigilloGiorno.objects.filter(copia_il__isnull=True, eliminato_il__isnull=True),
    }


def totali_sigilli(insiemi: dict | None = None) -> dict:
    """Numeri delle tessere: giorni (un giorno conta una volta, qualunque siano i suoi flussi) e sigilli da copiare."""
    from .models import SigilloGiorno

    insiemi = insiemi or insiemi_sigilli()
    return {
        "giorni": SigilloGiorno.objects.values("giorno").distinct().count(),
        "non_integri": insiemi["non_integri"].values("giorno").distinct().count(),
        "da_copiare": insiemi["da_copiare"].count(),
    }


def riepilogo_flussi(imp=None) -> list[dict]:
    """Per ogni flusso (e per lo storico, se ha sigilli): contenuto, finalità, conservazione, sigilli, file oltre la durata."""
    from django.db.models import Count, Max, Min, Q

    from .models import Impostazioni, SigilloGiorno

    imp = imp or Impostazioni.corrente()
    oggi = timezone.localdate()
    conti = {r["flusso"]: r for r in SigilloGiorno.objects.values("flusso").annotate(
        sigilli=Count("id"), non_integri=Count("id", filter=Q(verifica_ok=False)), primo=Min("giorno"), ultimo=Max("giorno"))}
    righe = flussi.tabella(imp)
    if TUTTO in conti:
        righe.append({"codice": TUTTO, "etichetta": flussi.ETICHETTE[TUTTO], "contenuto": "file scritti prima dei flussi",
                      "finalita": "tutte le precedenti", "mesi": flussi.mesi(TUTTO, imp), "minimo": None, "predefinito": None,
                      "base": "quelle dei flussi che conteneva"})
    for r in righe:
        c = conti.get(r["codice"], {})
        r.update(sigilli=c.get("sigilli", 0), non_integri=c.get("non_integri", 0), primo=c.get("primo"),
                 ultimo=c.get("ultimo"), oltre=SigilloGiorno.objects.filter(
                     flusso=r["codice"], giorno__lt=flussi.limite(r["codice"], oggi, imp), eliminato_il__isnull=True).count())
    return righe


# ── Copie e conservazione ────────────────────────────────────────────────────


def meta_sigillo(s) -> bytes:
    return json.dumps({
        "giorno": f"{s.giorno:%Y-%m-%d}", "flusso": s.flusso or TUTTO, "versione": s.versione or VERSIONE,
        "righe": s.righe, "byte": s.byte,
        "hash_ultima_riga": s.hash_ultima_riga, "sha256_file": s.sha256_file,
        "hash_precedente": s.hash_precedente, "hash_sigillo": s.hash_sigillo,
        "creato_il": s.creato_il.isoformat() if s.creato_il else "", "come_verificare": COME_VERIFICARE,
    }, ensure_ascii=False, indent=2).encode("utf-8")


def nome_meta(s) -> str:
    return f"{NOME}{s.giorno:%Y-%m-%d}.sigillo.json"


def sottocartella(s) -> str:
    """``AAAA/MM`` per lo storico, ``AAAA/MM/<flusso>`` per i flussi (uguale nell'archivio e nelle copie)."""
    rel = f"{s.giorno:%Y}/{s.giorno:%m}"
    return rel if (s.flusso or TUTTO) == TUTTO else f"{rel}/{s.flusso}"


class CopiaDiversa(RuntimeError):
    """Nella seconda copia c'è già un file con lo stesso nome ma contenuto diverso."""


def scrivi_senza_sovrascrivere(dest: Path, dati: bytes) -> bool:
    """Scrive ``dest`` solo se non esiste. Già presente e uguale: niente da fare (False).

    Già presente ma diverso: non si sovrascrive mai (come SharePoint con «nameAlreadyExists»), si
    solleva :class:`CopiaDiversa`. Una copia che cambia è un segnale da guardare, non da coprire.
    """
    if dest.exists():
        if _sha256_file(dest) == hashlib.sha256(dati).hexdigest():
            return False
        raise CopiaDiversa(f"Nella seconda copia {dest.name} esiste già con un contenuto diverso: non sovrascritto, "
                           "controllare chi l'ha cambiato.")
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_bytes(dati)
    try:
        os.rename(tmp, dest)  # non sovrascrive: se nel frattempo è comparso, errore
    except FileExistsError:
        tmp.unlink(missing_ok=True)
        return scrivi_senza_sovrascrivere(dest, dati)
    return True


def copia_mancanti() -> dict:
    """Copia i giorni sigillati (di ogni flusso) nella seconda destinazione (cartella di rete e/o SharePoint)."""
    from .models import Impostazioni, SigilloGiorno

    imp = Impostazioni.corrente()
    dest = (imp.copia_cartella or "").strip()
    sp_on = bool(imp.copia_sharepoint)
    esito = {"copiati": 0, "errori": 0, "configurato": bool(dest or sp_on)}
    if not esito["configurato"]:
        return esito
    coda = SigilloGiorno.objects.filter(copia_il__isnull=True, eliminato_il__isnull=True).order_by("giorno", "flusso")
    for s in coda[:60 * len(flussi.TUTTI)]:
        try:
            nomi = []
            if s.file:
                nomi.append((Path(s.file).name, (cartella() / s.file).read_bytes()))
            nomi.append((nome_meta(s), meta_sigillo(s)))
            if dest:
                sotto = Path(dest) / sottocartella(s)
                sotto.mkdir(parents=True, exist_ok=True)
                for nome, dati in nomi:
                    scrivi_senza_sovrascrivere(sotto / nome, dati)
            if sp_on:
                from core import sharepoint_upload as sp

                drive, base_sp = sp.destinazione()
                if not (drive and base_sp):
                    raise RuntimeError("Cartella SharePoint dell'audit non configurata (Centrale › Audit).")
                cartella_sp = f"{base_sp}/registro-log/{s.giorno:%Y}"
                if (s.flusso or TUTTO) != TUTTO:
                    cartella_sp += f"/{s.flusso}"
                for nome, dati in nomi:
                    try:
                        sp.carica(nome, dati, drive_id=drive, cartella=cartella_sp)
                    except sp.SharePointUploadError as exc:
                        if "nameAlreadyExists" not in str(exc):  # già caricato in un giro interrotto
                            raise
            SigilloGiorno.objects.filter(pk=s.pk).update(copia_il=timezone.now(), copia_esito="Copiato.")
            esito["copiati"] += 1
        except Exception as exc:  # noqa: BLE001 - si riprova al giro dopo, in ordine
            (logger.critical if isinstance(exc, CopiaDiversa) else logger.warning)(
                "Registro accessi: copia del %s (%s) non riuscita: %s", s.giorno, s.flusso, exc)
            SigilloGiorno.objects.filter(pk=s.pk).update(copia_esito=str(exc)[:500])
            esito["errori"] += 1
            break
    return esito


def q_catalogo(flusso: str):
    """Le voci del catalogo di un flusso. Le voci dello storico «tutto» si attribuiscono con le stesse regole.

    Serve alla conservazione: una voce di prima dei flussi resta quanto il flusso in cui finirebbe oggi.
    """
    from django.db.models import Q

    from . import regole
    from .models import FonteLog

    proprio = Q(flusso=flusso)
    if flusso not in flussi.DI_DATI:
        return proprio
    ads = Q(privilegiato=True) | Q(categoria__in=flussi.CATEGORIE_ADS)
    riservati = Q(categoria__in=regole.CATEGORIE_RISERVATE)
    syslog = list(FonteLog.objects.filter(tipo=FonteLog.TIPO_SYSLOG).values_list("pk", flat=True))
    apparati = Q(fonte_id__in=syslog, account="")
    storico = {
        flussi.ADS: ads & ~riservati,  # file, stampe e USB restano nei riservati anche se di un amministratore
        flussi.RISERVATI: riservati,
        flussi.APPARATI: apparati & ~ads & ~riservati,
        flussi.ACCESSI: ~ads & ~riservati & ~apparati,
    }[flusso]
    return proprio | (Q(flusso=TUTTO) & storico)


def _cancella_a_blocchi(qs) -> int:
    # A blocchi: una DELETE enorme su SQL Server terrebbe bloccata la tabella a lungo.
    righe = 0
    while True:
        ids = list(qs.values_list("pk", flat=True)[:5000])
        if not ids:
            return righe
        righe += qs.model.objects.filter(pk__in=ids).delete()[0]


def traccia_pulizia(motivo: str, righe: int, **dettagli) -> None:
    """Una voce nell'audit del portale per ogni pulizia del catalogo: perché e quante voci, mai quali persone o file."""
    from core.models import AuditLog

    if righe:
        AuditLog.objects.create(azione="registro_log_catalogo_pulito", modulo="registro_log", utente_display="Registro accessi",
                                dettaglio={"motivo": motivo, "voci_tolte": righe, **dettagli})


def applica_conservazione(oggi: date | None = None) -> dict:
    """Elimina file e voci del catalogo oltre la conservazione del loro flusso. Il sigillo resta, con la data.

    Ogni flusso ha la sua durata (Impostazioni, mai sotto il minimo: amministratori almeno 6 mesi). Lo storico
    «tutto» tiene i file per la durata più lunga dei flussi di dati; le sue voci di catalogo seguono il flusso
    in cui finirebbero oggi (:func:`q_catalogo`).
    """
    from .models import EventoRegistro, Impostazioni, SigilloGiorno

    oggi = oggi or timezone.localdate()
    imp = Impostazioni.corrente()
    eliminati, righe, per_flusso = 0, 0, {}
    for flusso in flussi.TUTTI:
        limite = flussi.limite(flusso, oggi, imp)
        giorni = 0
        for s in SigilloGiorno.objects.filter(flusso=flusso, giorno__lt=limite, eliminato_il__isnull=True).order_by("giorno"):
            if s.file:
                try:
                    (cartella() / s.file).unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning("Registro accessi: file del %s (%s) non eliminato: %s", s.giorno, flusso, exc)
                    continue
            SigilloGiorno.objects.filter(pk=s.pk).update(eliminato_il=timezone.now())
            giorni += 1
        voci = 0
        if flusso != TUTTO:
            voci = _cancella_a_blocchi(EventoRegistro.objects.filter(q_catalogo(flusso), quando__date__lt=limite))
        eliminati += giorni
        righe += voci
        per_flusso[flusso] = {"limite": limite.isoformat(), "mesi": flussi.mesi(flusso, imp), "giorni": giorni, "voci": voci}
    # «limite» = il più vecchio giorno tenuto (quello degli amministratori o dello storico), per i messaggi.
    limite_min = min(date.fromisoformat(x["limite"]) for x in per_flusso.values())
    traccia_pulizia("conservazione", righe, per_flusso=per_flusso)
    return {"giorni_eliminati": eliminati, "eventi_eliminati": righe, "limite": limite_min.isoformat(),
            "per_flusso": per_flusso}


def spazio_libero_mb(base: Path | None = None) -> int | None:
    """MB liberi sul disco dell'archivio (None se la cartella non è raggiungibile)."""
    base = base or cartella()
    try:
        base.mkdir(parents=True, exist_ok=True)
        return int(shutil.disk_usage(base).free // (1024 * 1024))
    except OSError:
        return None
