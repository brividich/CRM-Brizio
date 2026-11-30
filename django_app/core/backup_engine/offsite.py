"""Terza copia fuori sede immutabile (Backup v2, blocco B4).

La copia fuori sede **non** è ``BACKUP_TARGET_SECONDARY`` (copia sincrona su filesystem,
con una retention che cancella): è un archivio a oggetti con blocco di immutabilità, in
cui l'identità del portale può scrivere ma non cancellare.

Cosa sale, una volta alla settimana (task ``OFFSITE``, domenica 06:30):

- i FULL **già verificati** sul NAS che il piano marca come settimanali o mensili;
- l'ultimo set FILES con gli oggetti che referenzia (``_objects``, deduplicati);
- l'ultimo set HOST e lo zip della release (``_releases``).

Prima di caricare un set si ricalcolano gli SHA-256 contro il manifest: se uno non
coincide il set **non sale** e l'esito è FAILED. Il ``manifest.json`` sale per ultimo:
un set remoto senza manifest è incompleto e non conta. Ogni oggetto ha una scadenza di
immutabilità (``retain_until``) calcolata dalla data del set; quella degli oggetti
condivisi si estende, non si accorcia mai.

Struttura remota (uguale a quella del target, così un set scaricato si usa con gli
strumenti di sempre)::

    <env>/<set_id>/...            artefatti e manifest.json
    <env>/_objects/<sha[:2]>/<sha>
    <env>/_releases/<zip>

Backend: ``AzureBlobBackend`` (strada principale), ``UncBackend`` (ripiego, non
immutabile), ``FakeBackend`` (test, semantica WORM). ``EncryptedBackend`` aggiunge la
cifratura lato client AES-256-GCM a qualunque backend.
"""
from __future__ import annotations

import base64
import calendar
import hashlib
import json
import logging
import os
import random
import re
import shutil
import struct
import subprocess
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path
from typing import Callable, Iterator, Protocol

from django.conf import settings
from django.utils import timezone

from . import files as files_mod
from . import manifest as mf
from . import retention
from .config import BackupConfig
from .transfer import TransferError, copy_verified, sha256_file, write_bytes_verified

logger = logging.getLogger(__name__)

STATE_NAME = "offsite-upload.json"
CLASS_WEEKLY, CLASS_MONTHLY = "settimanale", "mensile"
_SET_KEY_RE = re.compile(r"^(?P<set>\d{8}_\d{6}_(full|log|files|host))/manifest\.json$")
_THUMBPRINT_RE = re.compile(r"^[0-9A-Fa-f]{40}$")


class OffsiteError(RuntimeError):
    """Errore dello storage fuori sede (rete, credenziali, oggetto incoerente)."""


class ImmutableError(OffsiteError):
    """Lo storage ha rifiutato una sovrascrittura o una cancellazione (è il comportamento voluto)."""


@dataclass(frozen=True)
class RemoteObject:
    key: str
    size: int
    sha256: str = ""                      # metadato: SHA-256 del contenuto in chiaro
    retain_until: datetime | None = None
    meta: dict = field(default_factory=dict)


class OffsiteBackend(Protocol):
    name: str
    immutable: bool

    def put(self, local: Path, key: str, sha256: str, retain_until: datetime, extra: dict | None = None) -> None: ...
    def head(self, key: str) -> RemoteObject | None: ...
    def list(self, prefix: str) -> Iterator[RemoteObject]: ...
    def get(self, key: str, local: Path) -> None: ...
    def extend(self, key: str, retain_until: datetime) -> None: ...
    def delete(self, key: str) -> None: ...
    def describe(self) -> dict: ...


def _utc(dt: datetime) -> datetime:
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt.astimezone(dt_timezone.utc)


def _parse_dt(text) -> datetime | None:
    if not text:
        return None
    if isinstance(text, datetime):
        return _utc(text)
    try:
        return _utc(datetime.fromisoformat(str(text)))
    except ValueError:
        return None


# ── backend di prova (WORM in memoria) ───────────────────────────────────────

class FakeBackend:
    """Backend in memoria per i test: niente sovrascritture, niente cancellazioni prima
    della scadenza, la scadenza si può solo allungare."""

    name = "fake"
    immutable = True

    def __init__(self, now: Callable[[], datetime] | None = None):
        self.objects: dict[str, dict] = {}
        self.puts: list[str] = []
        self.fail_on: set[str] = set()       # chiavi il cui ``put`` fallisce (interruzione simulata)
        self.now = now or timezone.now

    def put(self, local, key, sha256, retain_until, extra=None):
        if key in self.fail_on:
            raise OffsiteError(f"connessione interrotta durante il caricamento di {key}")
        if key in self.objects:
            raise ImmutableError(f"{key}: oggetto già presente, sovrascrittura negata")
        self.objects[key] = {"data": Path(local).read_bytes(), "sha256": sha256,
                             "retain_until": _utc(retain_until), "meta": dict(extra or {})}
        self.puts.append(key)

    def head(self, key):
        o = self.objects.get(key)
        if o is None:
            return None
        return RemoteObject(key, len(o["data"]), o["sha256"], o["retain_until"], dict(o["meta"]))

    def list(self, prefix):
        for key in sorted(self.objects):
            if key.startswith(prefix):
                yield self.head(key)

    def get(self, key, local):
        if key not in self.objects:
            raise OffsiteError(f"{key}: oggetto non trovato")
        Path(local).parent.mkdir(parents=True, exist_ok=True)
        Path(local).write_bytes(self.objects[key]["data"])

    def extend(self, key, retain_until):
        o = self.objects[key]
        if _utc(retain_until) < o["retain_until"]:
            raise ImmutableError(f"{key}: la scadenza di immutabilità non si può accorciare")
        o["retain_until"] = _utc(retain_until)

    def delete(self, key):
        o = self.objects.get(key)
        if o is None:
            raise OffsiteError(f"{key}: oggetto non trovato")
        if o["retain_until"] > _utc(self.now()):
            raise ImmutableError(f"{key}: bloccato fino al {o['retain_until']:%d/%m/%Y}")
        del self.objects[key]

    def describe(self):
        return {"immutable": True, "mode": "worm di prova", "detail": "backend in memoria"}


# ── backend su cartella/UNC (ripiego, non immutabile) ────────────────────────

class UncBackend:
    """Copia verificata su una cartella o una share. Non è immutabile: chi ha i permessi
    sulla share può cancellare. Il doctor lo segnala con un avviso."""

    name = "unc"
    immutable = False

    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        if ".." in key.split("/") or key.startswith(("/", "\\")):
            raise OffsiteError(f"chiave non valida: {key}")
        return self.root / Path(*key.split("/"))

    def _meta_path(self, key: str) -> Path:
        return self.root / ".meta" / (hashlib.sha256(key.encode("utf-8")).hexdigest() + ".json")

    def _meta(self, key: str) -> dict:
        try:
            return json.loads(self._meta_path(key).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write_meta(self, key: str, meta: dict) -> None:
        write_bytes_verified(json.dumps(meta, ensure_ascii=False).encode("utf-8"), self._meta_path(key))

    def put(self, local, key, sha256, retain_until, extra=None):
        dst = self._path(key)
        try:
            if dst.exists() and self._meta(key).get("sha256") not in ("", None, sha256):
                raise ImmutableError(f"{key}: già presente con un contenuto diverso")
            copy_verified(Path(local), dst)
            self._write_meta(key, {"key": key, "sha256": sha256, "retain_until": _utc(retain_until).isoformat(),
                                   **(extra or {})})
        except (OSError, TransferError) as exc:
            raise OffsiteError(f"{key}: {exc}") from exc

    def head(self, key):
        p = self._path(key)
        if not p.is_file():
            return None
        meta = self._meta(key)
        return RemoteObject(key, p.stat().st_size, meta.get("sha256", ""), _parse_dt(meta.get("retain_until")), meta)

    def list(self, prefix):
        if not self.root.exists():
            return
        for p in sorted(self.root.rglob("*")):
            if not p.is_file() or ".meta" in p.relative_to(self.root).parts:
                continue
            key = p.relative_to(self.root).as_posix()
            if key.startswith(prefix):
                obj = self.head(key)
                if obj:
                    yield obj

    def get(self, key, local):
        p = self._path(key)
        if not p.is_file():
            raise OffsiteError(f"{key}: oggetto non trovato")
        try:
            copy_verified(p, Path(local))
        except (OSError, TransferError) as exc:
            raise OffsiteError(f"{key}: {exc}") from exc

    def extend(self, key, retain_until):
        meta = self._meta(key)
        current = _parse_dt(meta.get("retain_until"))
        if current is None or _utc(retain_until) > current:
            meta["retain_until"] = _utc(retain_until).isoformat()
            self._write_meta(key, meta)

    def delete(self, key):
        try:
            self._path(key).unlink()
            self._meta_path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise OffsiteError(f"{key}: {exc}") from exc

    def describe(self):
        return {"immutable": False, "mode": "nessun blocco",
                "detail": f"cartella {self.root}: copia non immutabile, chi ha accesso alla share può cancellarla"}


# ── Azure Blob Storage ───────────────────────────────────────────────────────

def _azure_models():
    try:
        from azure.storage.blob import BlobBlock, ImmutabilityPolicy
    except ImportError as exc:  # pragma: no cover - dipende dall'ambiente
        raise OffsiteError("Libreria azure-storage-blob non installata (pip install -r requirements.txt).") from exc
    return BlobBlock, ImmutabilityPolicy


def _is_not_found(exc: Exception) -> bool:
    return exc.__class__.__name__ in ("ResourceNotFoundError", "BlobNotFound") or getattr(exc, "status_code", None) == 404


def _is_denied(exc: Exception) -> bool:
    return getattr(exc, "status_code", None) in (403, 409) or exc.__class__.__name__ in (
        "ResourceModifiedError", "ResourceExistsError", "ClientAuthenticationError")


class AzureBlobBackend:
    """Contenitore Azure Blob con immutabilità a livello di versione.

    Caricamento a blocchi (``stage_block``) con ID deterministici: se il caricamento si
    interrompe, alla ripresa i blocchi già sul provider (``get_block_list('uncommitted')``)
    non si rimandano. Al ``commit_block_list`` il blob riceve il metadato ``sha256`` e la
    politica di immutabilità con scadenza ``retain_until``: ``unlocked`` (prova: la scadenza
    si può ancora togliere da chi ha il ruolo adatto) oppure ``locked`` (definitiva)."""

    name = "azure"
    immutable = True

    def __init__(self, container, *, block_mb: int = 16, lock_mode: str = "unlocked", models=None):
        self.container = container
        self.block_bytes = max(1, int(block_mb)) * 1024 * 1024
        self.policy_mode = "Locked" if str(lock_mode).lower() == "locked" else "Unlocked"
        self._models = models

    def _sdk(self):
        if self._models is None:
            self._models = _azure_models()
        return self._models

    @staticmethod
    def block_id(index: int, sha256: str, salt: str = "") -> str:
        """ID di blocco: stessa lunghezza per tutti i blocchi del blob, legato al contenuto e alla
        chiave di cifratura (un file diverso, o cifrato con un'altra chiave, non riusa blocchi vecchi)."""
        tag = hashlib.sha256(f"{sha256}|{salt}".encode("ascii")).hexdigest()[:32]
        return base64.b64encode(f"{index:06d}.{tag}".encode("ascii")).decode("ascii")

    def _policy(self, retain_until: datetime):
        _block, policy = self._sdk()
        return policy(expiry_time=_utc(retain_until), policy_mode=self.policy_mode)

    def _uncommitted(self, blob) -> dict[str, int]:
        try:
            _committed, uncommitted = blob.get_block_list("uncommitted")
        except Exception as exc:
            if _is_not_found(exc):
                return {}
            raise
        return {b.id: int(b.size or 0) for b in uncommitted}

    def put(self, local, key, sha256, retain_until, extra=None):
        block_cls, _policy = self._sdk()
        local = Path(local)
        blob = self.container.get_blob_client(key)
        size = local.stat().st_size
        count = (size + self.block_bytes - 1) // self.block_bytes
        ids = [self.block_id(i, sha256, str((extra or {}).get("key_fp", ""))) for i in range(count)]
        try:
            staged = self._uncommitted(blob) if count else {}
            with open(local, "rb") as fh:
                for i, bid in enumerate(ids):
                    want = min(self.block_bytes, size - i * self.block_bytes)
                    if staged.get(bid) == want:
                        continue                      # blocco già caricato prima dell'interruzione
                    fh.seek(i * self.block_bytes)
                    data = fh.read(want)
                    blob.stage_block(block_id=bid, data=data, length=len(data))
            metadata = {"sha256": sha256, "retain_until": _utc(retain_until).isoformat()}
            metadata.update({k: str(v) for k, v in (extra or {}).items()})
            blob.commit_block_list([block_cls(block_id=b) for b in ids], metadata=metadata,
                                   immutability_policy=self._policy(retain_until))
        except OffsiteError:
            raise
        except Exception as exc:
            raise OffsiteError(f"{key}: caricamento non riuscito ({exc.__class__.__name__}: {exc})") from exc

    @staticmethod
    def _remote(name: str, props) -> RemoteObject:
        meta = dict(getattr(props, "metadata", None) or {})
        policy = getattr(props, "immutability_policy", None)
        until = _parse_dt(getattr(policy, "expiry_time", None)) or _parse_dt(meta.get("retain_until"))
        return RemoteObject(name, int(getattr(props, "size", 0) or 0), meta.get("sha256", ""), until, meta)

    def head(self, key):
        try:
            props = self.container.get_blob_client(key).get_blob_properties()
        except Exception as exc:
            if _is_not_found(exc):
                return None
            raise OffsiteError(f"{key}: lettura non riuscita ({exc.__class__.__name__}: {exc})") from exc
        return self._remote(key, props)

    def list(self, prefix):
        try:
            for props in self.container.list_blobs(name_starts_with=prefix, include=["metadata", "immutabilitypolicy"]):
                yield self._remote(props.name, props)
        except Exception as exc:
            raise OffsiteError(f"elenco {prefix!r} non riuscito ({exc.__class__.__name__}: {exc})") from exc

    def get(self, key, local):
        local = Path(local)
        local.parent.mkdir(parents=True, exist_ok=True)
        tmp = local.with_name(f".{local.name}.tmp")
        try:
            with open(tmp, "wb") as fh:
                self.container.get_blob_client(key).download_blob().readinto(fh)
            os.replace(tmp, local)
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            raise OffsiteError(f"{key}: download non riuscito ({exc.__class__.__name__}: {exc})") from exc

    def extend(self, key, retain_until):
        try:
            self.container.get_blob_client(key).set_immutability_policy(self._policy(retain_until))
        except Exception as exc:
            raise OffsiteError(f"{key}: estensione della scadenza non riuscita ({exc.__class__.__name__}: {exc})") from exc

    def delete(self, key):
        try:
            self.container.get_blob_client(key).delete_blob()
        except Exception as exc:
            if _is_denied(exc):
                raise ImmutableError(f"{key}: cancellazione negata ({exc.__class__.__name__})") from exc
            raise OffsiteError(f"{key}: {exc.__class__.__name__}: {exc}") from exc

    def describe(self):
        try:
            props = self.container.get_container_properties()
        except Exception as exc:
            raise OffsiteError(f"proprietà del contenitore non leggibili ({exc.__class__.__name__}: {exc})") from exc
        versioned = bool(getattr(props, "immutable_storage_with_versioning_enabled", False))
        policy = bool(getattr(props, "has_immutability_policy", False))
        return {"immutable": versioned or policy, "mode": self.policy_mode.lower(),
                "detail": ("immutabilità a livello di versione attiva" if versioned
                           else "politica di immutabilità sul contenitore" if policy
                           else "il contenitore NON ha l'immutabilità attiva")}


def _export_pfx_by_thumbprint(thumbprint: str, runner=subprocess.run) -> tuple[bytes, str]:
    """Certificato di ``Cert:\\LocalMachine\\My`` esportato in memoria (mai su disco) con una
    password casuale che vive solo in questo processo. Serve la chiave privata esportabile e
    leggibile dall'account che esegue il task."""
    if not _THUMBPRINT_RE.match(thumbprint):
        raise OffsiteError("Impronta del certificato non valida (attese 40 cifre esadecimali).")
    password = base64.urlsafe_b64encode(os.urandom(24)).decode("ascii")
    script = (
        f"$c = Get-Item -LiteralPath 'Cert:\\LocalMachine\\My\\{thumbprint.upper()}'; "
        "[Convert]::ToBase64String($c.Export([Security.Cryptography.X509Certificates.X509ContentType]::Pfx, "
        "$env:HUB_OFFSITE_PFX_PWD))"
    )
    try:
        p = runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                   text=True, timeout=60, env={**os.environ, "HUB_OFFSITE_PFX_PWD": password})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OffsiteError(f"Lettura del certificato non riuscita: {exc.__class__.__name__}") from exc
    if p.returncode != 0 or not (p.stdout or "").strip():
        raise OffsiteError("Certificato non trovato in LocalMachine\\My oppure chiave privata non esportabile "
                           "da questo account (in alternativa: BACKUP_OFFSITE_CREDENTIAL_REF=cert-file:<percorso>).")
    return base64.b64decode(p.stdout.strip()), password


def azure_container(url: str, credential_ref: str):  # pragma: no cover - richiede l'SDK e la rete
    """Client del contenitore. ``credential_ref`` è sempre un **riferimento**, mai il segreto:

    - ``thumbprint:<40 hex>`` (o la sola impronta): certificato dell'app Entra in LocalMachine\\My;
    - ``cert-file:<percorso>``: file PEM/PFX con chiave privata, ACL ristretta all'account dei task
      (password, se c'è, nella variabile d'ambiente ``BACKUP_OFFSITE_CERT_PASSWORD``);
    - ``env:<NOME>``: nome della variabile d'ambiente che contiene un token SAS di sola scrittura;
    - vuoto: ``DefaultAzureCredential`` (identità gestita o variabili AZURE_*)."""
    try:
        from azure.storage.blob import ContainerClient
    except ImportError as exc:
        raise OffsiteError("Libreria azure-storage-blob non installata (pip install -r requirements.txt).") from exc
    ref = (credential_ref or "").strip()
    if ref.lower().startswith("env:"):
        token = os.environ.get(ref[4:].strip(), "").strip().lstrip("?")
        if not token:
            raise OffsiteError(f"La variabile {ref[4:].strip()} (token SAS) è vuota.")
        return ContainerClient.from_container_url(f"{url.rstrip('/')}?{token}")
    try:
        from azure.identity import CertificateCredential, DefaultAzureCredential
    except ImportError as exc:
        raise OffsiteError("Libreria azure-identity non installata (pip install -r requirements.txt).") from exc
    if not ref:
        return ContainerClient.from_container_url(url, credential=DefaultAzureCredential())
    tenant = str(getattr(settings, "BACKUP_OFFSITE_TENANT_ID", "") or "").strip()
    client = str(getattr(settings, "BACKUP_OFFSITE_CLIENT_ID", "") or "").strip()
    if not tenant or not client:
        raise OffsiteError("BACKUP_OFFSITE_TENANT_ID e BACKUP_OFFSITE_CLIENT_ID sono obbligatori con il certificato.")
    if ref.lower().startswith("cert-file:"):
        cred = CertificateCredential(tenant, client, certificate_path=ref[10:].strip(),
                                     password=os.environ.get("BACKUP_OFFSITE_CERT_PASSWORD") or None)
    else:
        thumb = ref.split(":", 1)[1].strip() if ref.lower().startswith("thumbprint:") else ref
        data, password = _export_pfx_by_thumbprint(thumb)
        cred = CertificateCredential(tenant, client, certificate_data=data, password=password)
    return ContainerClient.from_container_url(url, credential=cred)


# ── cifratura lato client (AES-256-GCM a blocchi) ────────────────────────────

ENC_MAGIC = b"HUBOFF1\n"
ENC_CHUNK = 4 * 1024 * 1024
ENC_LABEL = "aes256gcm-v1"


class OffsiteCipher:
    """Cifratura dei file prima del caricamento.

    Formato: ``HUBOFF1\\n`` + intestazione JSON + ``\\n`` + blocchi ``[lunghezza 4 byte][AES-GCM]``.
    Chiave del file = HKDF-SHA256(chiave principale, info = SHA-256 del contenuto in chiaro);
    nonce = numero del blocco. Lo stesso contenuto produce sempre lo stesso file cifrato: serve
    alla ripresa a blocchi e non indebolisce la cifratura (la chiave cambia a ogni contenuto).
    L'intestazione, il numero del blocco e il segno «ultimo blocco» sono dati autenticati: un file
    troncato o con i blocchi scambiati non si decifra."""

    def __init__(self, key: bytes):
        if len(key) != 32:
            raise OffsiteError("BACKUP_OFFSITE_ENCRYPTION_KEY deve essere di 32 byte (base64).")
        self._key = key
        self.fingerprint = hashlib.sha256(key).hexdigest()[:16]

    @classmethod
    def from_settings(cls) -> "OffsiteCipher | None":
        text = str(getattr(settings, "BACKUP_OFFSITE_ENCRYPTION_KEY", "") or "").strip()
        if not text:
            return None
        try:
            key = base64.b64decode(text, validate=True)
        except ValueError as exc:
            raise OffsiteError("BACKUP_OFFSITE_ENCRYPTION_KEY non è base64 valido.") from exc
        return cls(key)

    def _file_key(self, sha256: str):
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                       info=b"hub-offsite-v1|" + sha256.encode("ascii")).derive(self._key)
        return AESGCM(derived)

    @staticmethod
    def _aad(header: bytes, index: int, final: bool) -> bytes:
        return header + struct.pack(">QB", index, 1 if final else 0)

    def encrypt_file(self, src: Path, dst: Path, sha256: str) -> None:
        header = json.dumps({"v": 1, "alg": "AES-256-GCM", "chunk": ENC_CHUNK, "key_fp": self.fingerprint,
                             "sha256": sha256}, separators=(",", ":"), sort_keys=True).encode("ascii")
        aes = self._file_key(sha256)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            fout.write(ENC_MAGIC + header + b"\n")
            index = 0
            chunk = fin.read(ENC_CHUNK)
            while True:
                nxt = fin.read(ENC_CHUNK)
                final = not nxt
                sealed = aes.encrypt(struct.pack(">IQ", 0, index), chunk, self._aad(header, index, final))
                fout.write(struct.pack(">I", len(sealed)) + sealed)
                if final:
                    break
                chunk, index = nxt, index + 1

    def decrypt_file(self, src: Path, dst: Path) -> str:
        """Decifra ``src`` in ``dst`` e restituisce lo SHA-256 dichiarato nell'intestazione."""
        from cryptography.exceptions import InvalidTag

        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        with open(src, "rb") as fin, open(dst, "wb") as fout:
            if fin.read(len(ENC_MAGIC)) != ENC_MAGIC:
                raise OffsiteError("File non cifrato con il formato fuori sede.")
            header = fin.readline().rstrip(b"\n")
            try:
                meta = json.loads(header)
                sha256 = str(meta["sha256"])
            except (ValueError, KeyError) as exc:
                raise OffsiteError("Intestazione del file cifrato non valida.") from exc
            if meta.get("key_fp") != self.fingerprint:
                raise OffsiteError(f"File cifrato con un'altra chiave (impronta {meta.get('key_fp')}, "
                                   f"corrente {self.fingerprint}): serve la chiave del Recovery Kit di allora.")
            aes = self._file_key(sha256)
            index, closed = 0, False
            while True:
                raw = fin.read(4)
                if not raw:
                    break
                if closed or len(raw) != 4:
                    raise OffsiteError("File cifrato danneggiato (dati dopo l'ultimo blocco).")
                (length,) = struct.unpack(">I", raw)
                sealed = fin.read(length)
                more = fin.peek(1)[:1] if hasattr(fin, "peek") else b""
                final = not more
                try:
                    fout.write(aes.decrypt(struct.pack(">IQ", 0, index), sealed, self._aad(header, index, final)))
                except InvalidTag as exc:
                    raise OffsiteError("File cifrato danneggiato o troncato (autenticazione fallita).") from exc
                closed, index = final, index + 1
            if not closed:
                raise OffsiteError("File cifrato troncato.")
        return sha256


class EncryptedBackend:
    """Avvolge un backend: cifra prima di ``put`` e decifra dopo ``get``. Il metadato ``sha256``
    resta quello del contenuto in chiaro (è quello dei manifest)."""

    def __init__(self, inner: OffsiteBackend, cipher: OffsiteCipher, workdir: Path):
        self.inner, self.cipher, self.workdir = inner, cipher, Path(workdir)
        self.name, self.immutable = inner.name, inner.immutable

    def _tmp(self) -> Path:
        self.workdir.mkdir(parents=True, exist_ok=True)
        return self.workdir / f"{uuid.uuid4().hex}.enc"

    def put(self, local, key, sha256, retain_until, extra=None):
        tmp = self._tmp()
        try:
            self.cipher.encrypt_file(Path(local), tmp, sha256)
            self.inner.put(tmp, key, sha256, retain_until,
                           {**(extra or {}), "enc": ENC_LABEL, "key_fp": self.cipher.fingerprint})
        finally:
            tmp.unlink(missing_ok=True)

    def get(self, key, local):
        local = Path(local)
        tmp = self._tmp()
        part = local.with_name(f".{local.name}.part")
        try:
            self.inner.get(key, tmp)
            with open(tmp, "rb") as fh:
                encrypted = fh.read(len(ENC_MAGIC)) == ENC_MAGIC
            local.parent.mkdir(parents=True, exist_ok=True)
            if encrypted:
                self.cipher.decrypt_file(tmp, part)     # un file decifrato a metà non resta a destinazione
                os.replace(part, local)
            else:                                   # caricato prima di attivare la cifratura
                os.replace(tmp, local)
        finally:
            tmp.unlink(missing_ok=True)
            part.unlink(missing_ok=True)

    def head(self, key):
        return self.inner.head(key)

    def list(self, prefix):
        return self.inner.list(prefix)

    def extend(self, key, retain_until):
        return self.inner.extend(key, retain_until)

    def delete(self, key):
        return self.inner.delete(key)

    def describe(self):
        return {**self.inner.describe(), "encrypted": True, "key_fp": self.cipher.fingerprint}


def build_backend(cfg: BackupConfig) -> OffsiteBackend:
    """Backend configurato in ``BACKUP_OFFSITE_*`` (con la cifratura lato client se c'è la chiave)."""
    o = cfg.offsite
    if not o.backend:
        raise OffsiteError("Copia fuori sede non configurata (BACKUP_OFFSITE_BACKEND vuoto).")
    if not o.url:
        raise OffsiteError("BACKUP_OFFSITE_URL non configurato.")
    if o.backend == "azure":
        backend: OffsiteBackend = AzureBlobBackend(azure_container(o.url, o.credential_ref), block_mb=o.block_mb,
                                                   lock_mode=o.lock_mode)
    elif o.backend == "unc":
        backend = UncBackend(Path(o.url))
    else:
        raise OffsiteError("Backend s3 non incluso in questa versione: il provider scelto è Azure Blob "
                           "(BACKUP_OFFSITE_BACKEND=azure), in alternativa unc.")
    cipher = OffsiteCipher.from_settings()
    if cipher:
        backend = EncryptedBackend(backend, cipher, cfg.staging / cfg.env / "offsite-enc")
    return backend


# ── stato locale (ripresa, tessera della pagina, allarme dimensione) ─────────

def state_path(cfg: BackupConfig) -> Path:
    return cfg.status_dir / STATE_NAME


def read_state(cfg: BackupConfig) -> dict:
    try:
        data = json.loads(state_path(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if data.get("env") != cfg.env:
        data = {}
    data.setdefault("env", cfg.env)
    for k in ("sets", "last", "blocked"):
        data.setdefault(k, {})
    return data


def write_state(cfg: BackupConfig, state: dict) -> None:
    state["updated_at"] = timezone.localtime().isoformat()
    try:
        write_bytes_verified(json.dumps(state, ensure_ascii=False, indent=1, default=str).encode("utf-8"),
                             state_path(cfg))
    except OSError as exc:
        logger.warning("stato della copia fuori sede non scritto: %s", exc)


def summary(cfg: BackupConfig, now: datetime | None = None) -> dict:
    """Dati della tessera «Copia fuori sede», dal solo stato locale (nessuna chiamata al provider)."""
    now = _utc(now or timezone.now())
    state = read_state(cfg)
    live = {sid: s for sid, s in state["sets"].items() if (_parse_dt(s.get("retain_until")) or now) > now}
    expiries = sorted(d for d in (_parse_dt(s.get("retain_until")) for s in live.values()) if d)
    uploads = sorted(d for d in (_parse_dt(s.get("uploaded_at")) for s in state["sets"].values()) if d)
    return {
        "configured": bool(cfg.offsite.backend), "backend": cfg.offsite.backend,
        "remote_sets": len(live), "remote_full": sum(1 for s in live.values() if s.get("kind") == "full"),
        "next_expiry": expiries[0] if expiries else None,
        "last_set_upload": uploads[-1] if uploads else None,
        "blocked": dict(state["blocked"]), "in_progress": state.get("in_progress"),
        "encrypted": bool(str(getattr(settings, "BACKUP_OFFSITE_ENCRYPTION_KEY", "") or "").strip()),
        "lock_mode": cfg.offsite.lock_mode,
    }


# ── piano: cosa sale e fino a quando resta bloccato ──────────────────────────

@dataclass
class PlannedSet:
    info: retention.SetInfo
    cls: str
    retain_until: datetime


def _add_months(dt: datetime, months: int) -> datetime:
    y, m = divmod(dt.month - 1 + months, 12)
    year, month = dt.year + y, m + 1
    return dt.replace(year=year, month=month, day=min(dt.day, calendar.monthrange(year, month)[1]))


def retain_until_for(created: datetime, cls: str, keep_weekly: int, keep_monthly: int) -> datetime:
    """Settimanale: data del set + ``keep_weekly`` settimane + 7 giorni; mensile: + ``keep_monthly`` mesi + 31 giorni."""
    if cls == CLASS_MONTHLY:
        return _utc(_add_months(created, keep_monthly) + timedelta(days=31))
    return _utc(created + timedelta(weeks=keep_weekly, days=7))


def _month_ceiling(dt: datetime) -> datetime:
    """Primo giorno del mese successivo: la scadenza degli oggetti condivisi si arrotonda in su,
    così si estende circa una volta al mese e non a ogni caricamento."""
    first = _add_months(dt.replace(day=1, hour=0, minute=0, second=0, microsecond=0), 1)
    return first


def select_sets(cfg: BackupConfig, sets: list[retention.SetInfo], now: datetime) -> list[PlannedSet]:
    """FULL verificati settimanali/mensili ancora dentro la loro scadenza (dal più recente), poi
    l'ultimo FILES e l'ultimo HOST con la scadenza del FULL più recente.

    Settimanale = l'ultimo FULL verificato di ogni settimana ISO (ultime ``keep_weekly``).
    Mensile = il primo settimanale di ogni mese (ultimi ``keep_monthly`` mesi): è una scelta
    stabile, non cambia quando arrivano i FULL delle settimane dopo."""
    o = cfg.offsite
    now_utc = _utc(now)
    fulls = sorted((s for s in sets if s.kind == "full" and s.status != "failed" and s.verified),
                   key=lambda s: s.created, reverse=True)
    by_week: dict[tuple, retention.SetInfo] = {}
    for s in fulls:
        by_week.setdefault(tuple(s.created.isocalendar()[:2]), s)       # il più recente della settimana
    weekly_all = sorted(by_week.values(), key=lambda s: s.created, reverse=True)
    weekly = weekly_all[:o.keep_weekly]
    by_month: dict[tuple, retention.SetInfo] = {}
    for s in sorted(weekly_all, key=lambda s: s.created):
        by_month.setdefault((s.created.year, s.created.month), s)       # il primo settimanale del mese
    monthly = sorted(by_month.values(), key=lambda s: s.created, reverse=True)[:o.keep_monthly]

    planned: dict[str, PlannedSet] = {}
    for s in weekly:
        planned[s.set_id] = PlannedSet(s, CLASS_WEEKLY, retain_until_for(s.created, CLASS_WEEKLY, o.keep_weekly, o.keep_monthly))
    for s in monthly:
        until = retain_until_for(s.created, CLASS_MONTHLY, o.keep_weekly, o.keep_monthly)
        if s.set_id not in planned or until > planned[s.set_id].retain_until:
            planned[s.set_id] = PlannedSet(s, CLASS_MONTHLY, until)
    out = sorted((p for p in planned.values() if p.retain_until > now_utc), key=lambda p: p.info.created, reverse=True)
    if not out:
        return []
    newest = out[0]
    for kind in ("files", "host"):
        last = next((s for s in reversed(sets) if s.kind == kind and s.status != "failed"), None)
        if last:
            out.append(PlannedSet(last, newest.cls, newest.retain_until))
    return out


def _metrics(kind: str, data: dict) -> tuple[int, int]:
    if kind == "files":
        f = data.get("files") or {}
        return int(f.get("total_bytes") or 0), int(f.get("count") or 0)
    arts = data.get("artifacts") or []
    return sum(int(a.get("size") or 0) for a in arts), len(arts)


def size_alarm(kind: str, current: tuple[int, int], previous: dict | None, pct: float) -> str:
    """Testo dell'allarme se dimensione o numero di file cambiano oltre ``pct`` rispetto
    all'ultimo set dello stesso tipo caricato (un cifratore gonfia o svuota i backup)."""
    if not previous or kind not in ("full", "files") or pct <= 0:
        return ""
    for label, cur, prev in (("dimensione", current[0], int(previous.get("bytes") or 0)),
                             ("numero di file", current[1], int(previous.get("count") or 0))):
        if prev <= 0:
            continue
        change = (cur - prev) / prev * 100
        if abs(change) > pct:
            return (f"{label} cambiata del {change:+.0f}% rispetto a {previous.get('set_id', 'precedente')} "
                    f"({prev} → {cur}), soglia ±{pct:.0f}%")
    return ""


# ── caricamento ──────────────────────────────────────────────────────────────

class _Stop(Exception):
    """Tempo massimo raggiunto: il caricamento riprende al prossimo giro."""


class _Uploader:
    def __init__(self, cfg: BackupConfig, backend: OffsiteBackend, state: dict, deadline: float | None,
                 clock: Callable[[], float]):
        self.cfg, self.backend, self.state = cfg, backend, state
        self.deadline, self.clock = deadline, clock
        self.bytes = 0
        self.new_objects = 0
        self._objects: dict[str, RemoteObject] | None = None
        self._last_state_write = clock()

    def key(self, rel: str) -> str:
        return f"{self.cfg.env}/{rel}"

    def _tick(self) -> None:
        if self.deadline is not None and self.clock() > self.deadline:
            raise _Stop()
        if self.clock() - self._last_state_write > 30:
            write_state(self.cfg, self.state)
            self._last_state_write = self.clock()

    def send(self, local: Path, key: str, sha256: str, retain_until: datetime, existing: RemoteObject | None = None,
             lookup: bool = True) -> bool:
        """Carica se manca; se c'è già con lo stesso contenuto estende la scadenza quando serve.
        Restituisce True se ha caricato."""
        self._tick()
        remote = existing if existing is not None or not lookup else self.backend.head(key)
        if remote is not None:
            if remote.sha256 and remote.sha256 != sha256:
                raise OffsiteError(f"{key}: sul provider c'è già un oggetto con un contenuto diverso "
                                   f"({remote.sha256[:12]}… ≠ {sha256[:12]}…)")
            if remote.retain_until is None or remote.retain_until < retain_until - timedelta(days=1):
                self.backend.extend(key, retain_until)
            return False
        self.backend.put(local, key, sha256, retain_until)
        self.bytes += local.stat().st_size
        progress = self.state.setdefault("in_progress", {})
        progress["objects_done"] = int(progress.get("objects_done") or 0) + 1
        progress["bytes_done"] = int(progress.get("bytes_done") or 0) + local.stat().st_size
        return True

    def remote_objects(self) -> dict[str, RemoteObject]:
        if self._objects is None:
            prefix = self.key("_objects/")
            self._objects = {o.key.rsplit("/", 1)[-1]: o for o in self.backend.list(prefix)}
        return self._objects

    def upload_set(self, plan: PlannedSet) -> None:
        """Verifica contro il manifest, poi artefatti, oggetti/zip collegati e manifest per ultimo."""
        set_dir = plan.info.path
        data = mf.load(set_dir)
        arts = data.get("artifacts") or []
        for art in arts:                                   # prima la verifica di tutto il set, poi il caricamento
            p = set_dir / art["path"]
            if not p.is_file():
                raise OffsiteError(f"artefatto mancante sul NAS: {art['path']}")
            if sha256_file(p) != art["sha256"]:
                raise OffsiteError(f"hash diverso dal manifest: {art['path']} (il set non è stato caricato)")
        until = plan.retain_until
        for art in arts:
            self.send(set_dir / art["path"], self.key(f"{plan.info.set_id}/{art['path']}"), art["sha256"], until)
        if plan.info.kind == "files":
            self._upload_objects(set_dir, until)
        if plan.info.kind == "host":
            for ref in [data.get("release_ref")] + list(data.get("release_hotfixes") or []):
                local = self.cfg.env_root / ref if ref else None
                if local and local.is_file():
                    self.send(local, self.key(str(ref)), sha256_file(local), until)
        manifest_path = set_dir / mf.MANIFEST_NAME
        self.send(manifest_path, self.key(f"{plan.info.set_id}/{mf.MANIFEST_NAME}"), sha256_file(manifest_path), until)

    def _upload_objects(self, set_dir: Path, until: datetime) -> None:
        wanted = files_mod.referenced_objects([files_mod.load_index(set_dir)])
        remote = self.remote_objects()
        target = _month_ceiling(until)
        for sha in sorted(wanted):
            key = self.key(f"_objects/{sha[:2]}/{sha}")
            existing = remote.get(sha)
            if existing is not None:
                if existing.retain_until is None or existing.retain_until < until:
                    self._tick()
                    self.backend.extend(key, target)        # si estende, non si accorcia mai
                    remote[sha] = replace(existing, retain_until=target)
                continue
            local = files_mod.object_path(self.cfg.objects_root, sha)
            if not local.is_file():
                raise OffsiteError(f"oggetto mancante nello store dei file: {sha[:16]}…")
            if sha256_file(local) != sha:
                raise OffsiteError(f"oggetto alterato nello store dei file: {sha[:16]}… (il set non è stato caricato)")
            if self.send(local, key, sha, target, lookup=False):
                self.new_objects += 1
                remote[sha] = RemoteObject(key, local.stat().st_size, sha, target)


def run(cfg: BackupConfig, backend: OffsiteBackend | None = None, *, dry_run: bool = False, force: bool = False,
        verify_remote_after: bool = False, now: datetime | None = None,
        clock: Callable[[], float] = time.monotonic):
    """Giro della copia fuori sede. Restituisce un ``engine.RunResult`` (kind ``offsite``)."""
    from . import engine

    res = engine.RunResult(kind="offsite", started_at=timezone.localtime().isoformat())
    now = now or timezone.now()
    o = cfg.offsite
    info: dict = {"backend": o.backend, "uploaded": [], "present": [], "blocked": {}, "failed": {},
                  "encrypted": False, "lock_mode": o.lock_mode}
    res.manifest = {"type": "offsite", "env": cfg.env, "offsite": info}
    planned = select_sets(cfg, engine.list_sets(cfg), now)
    info["planned"] = {p.info.set_id: {"class": p.cls, "retain_until": p.retain_until.isoformat()} for p in planned}
    if dry_run:
        for p in planned:
            res.warnings.append(f"dry-run: {p.info.set_id} ({p.cls}) bloccato fino al "
                                f"{timezone.localtime(p.retain_until):%d/%m/%Y}")
        if not planned:
            res.warnings.append("dry-run: nessun FULL verificato da caricare")
        return res
    try:
        backend = backend or build_backend(cfg)
    except OffsiteError as exc:
        res.status, res.error = "failed", str(exc)
        return engine.finish(cfg, res)
    info["backend"] = getattr(backend, "name", o.backend)
    info["encrypted"] = isinstance(backend, EncryptedBackend)
    if not planned:
        res.warn("nessun FULL verificato da caricare (settimanale o mensile)")
        return engine.finish(cfg, res)

    state = read_state(cfg)
    state["backend"] = info["backend"]
    deadline = clock() + o.max_hours * 3600 if o.max_hours > 0 else None
    up = _Uploader(cfg, backend, state, deadline, clock)
    try:
        for plan in planned:
            sid, kind = plan.info.set_id, plan.info.kind
            manifest_key = up.key(f"{sid}/{mf.MANIFEST_NAME}")
            try:
                remote = backend.head(manifest_key)
                if remote is not None:
                    info["present"].append(sid)
                    if remote.retain_until is None or remote.retain_until < plan.retain_until - timedelta(days=1):
                        up.upload_set(plan)                 # già caricato: solo estensione delle scadenze
                    _remember(state, plan, None, cfg)
                    continue
                current = _metrics(kind, mf.load(plan.info.path))
                previous = state["last"].get(kind)
                if previous and str(previous.get("set_id", "")) >= sid:
                    previous = None     # set più vecchio del riferimento (primo giro, recupero): nessun confronto
                alarm = size_alarm(kind, current, previous, o.size_alert_pct)
                if alarm and not force:
                    reason = f"{alarm}: caricamento fermato, controllare il set e rilanciare con --force"
                    info["blocked"][sid] = reason
                    state["blocked"][sid] = reason
                    res.warn(f"{sid}: {reason}")
                    continue
                state["in_progress"] = {"set_id": sid, "started_at": timezone.localtime().isoformat()}
                up.upload_set(plan)
                state.pop("in_progress", None)
                state["blocked"].pop(sid, None)
                _remember(state, plan, current, cfg)
                info["uploaded"].append(sid)
            except (OffsiteError, mf.ManifestError, OSError) as exc:
                info["failed"][sid] = str(exc)
                res.status = "failed"
                res.error = (res.error + "; " if res.error else "") + f"{sid}: {exc}"
                state.pop("in_progress", None)
    except _Stop:
        res.warn(f"tempo massimo di {o.max_hours:g} ore raggiunto: il caricamento riprende al prossimo giro")
    res.bytes = up.bytes
    info["new_objects"] = up.new_objects
    if not backend.immutable:
        res.warn(f"backend {info['backend']}: la copia non è immutabile")
    if res.status != "failed" and (verify_remote_after or _sample_due(o.verify_sample, state, now)):
        report = verify_remote(cfg, backend, sample=True)
        info["verify"] = {k: report[k] for k in ("sets", "objects", "sampled", "errors")}
        state["last_verify_at"] = _utc(now).isoformat()
        res.verify_status = "ok" if not report["errors"] else "failed"
        if report["errors"]:
            res.status = "failed"
            res.error = (res.error + "; " if res.error else "") + "verifica remota: " + "; ".join(report["errors"][:5])
    _prune_state(state, now)
    write_state(cfg, state)
    return engine.finish(cfg, res)


def _remember(state: dict, plan: PlannedSet, metrics: tuple[int, int] | None, cfg: BackupConfig) -> None:
    sid = plan.info.set_id
    entry = state["sets"].setdefault(sid, {"kind": plan.info.kind, "uploaded_at": timezone.localtime().isoformat()})
    entry["class"] = plan.cls
    previous = _parse_dt(entry.get("retain_until"))
    if previous is None or plan.retain_until > previous:
        entry["retain_until"] = plan.retain_until.isoformat()
    if metrics is not None:
        entry["bytes"], entry["count"] = metrics
        last = state["last"].get(plan.info.kind)
        if not last or str(last.get("set_id", "")) < sid:
            state["last"][plan.info.kind] = {"set_id": sid, "bytes": metrics[0], "count": metrics[1]}


def _prune_state(state: dict, now: datetime) -> None:
    limit = _utc(now) - timedelta(days=60)
    for sid in [s for s, e in state["sets"].items() if (_parse_dt(e.get("retain_until")) or limit) < limit]:
        del state["sets"][sid]


def _sample_due(mode: str, state: dict, now: datetime) -> bool:
    if mode != "monthly":
        return mode == "always"
    last = _parse_dt(state.get("last_verify_at"))
    return last is None or (_utc(now) - last) > timedelta(days=30)


# ── lettura del remoto: elenco, verifica, download ───────────────────────────

def remote_sets(cfg: BackupConfig, backend: OffsiteBackend) -> list[dict]:
    """Set completi sul provider (quelli con il manifest), dal più vecchio."""
    out = []
    for obj in backend.list(f"{cfg.env}/2"):               # i set cominciano con l'anno: salta _objects e _releases
        m = _SET_KEY_RE.match(obj.key[len(cfg.env) + 1:])
        if not m:
            continue
        created, kind = retention.parse_set_id(m.group("set"))
        out.append({"set_id": m.group("set"), "kind": kind, "created": created, "retain_until": obj.retain_until})
    return sorted(out, key=lambda s: s["created"])


def _safe_rel(rel) -> str:
    """Percorso relativo letto da un manifest remoto: mai assoluto, mai fuori dalla cartella di destinazione."""
    text = str(rel).replace("\\", "/")
    parts = text.split("/")
    if not text or text.startswith("/") or ":" in parts[0] or any(p in ("", ".", "..") for p in parts):
        raise OffsiteError(f"percorso non valido nel manifest remoto: {rel!r}")
    return text


def _download_verified(backend: OffsiteBackend, key: str, dst: Path, sha256: str | None) -> int:
    backend.get(key, dst)
    if sha256 and sha256_file(dst) != sha256:
        dst.unlink(missing_ok=True)
        raise OffsiteError(f"{key}: hash diverso dopo il download")
    return dst.stat().st_size


def _remote_manifest(cfg: BackupConfig, backend: OffsiteBackend, set_id: str, workdir: Path) -> dict:
    tmp = workdir / f"{set_id}.manifest.json"
    backend.get(f"{cfg.env}/{set_id}/{mf.MANIFEST_NAME}", tmp)
    try:
        return json.loads(tmp.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise OffsiteError(f"{set_id}: manifest remoto illeggibile") from exc
    finally:
        tmp.unlink(missing_ok=True)


def verify_remote(cfg: BackupConfig, backend: OffsiteBackend, *, sample: bool = False, samples: int = 3,
                  max_sample_mb: int = 64, rng: random.Random | None = None) -> dict:
    """Ogni set remoto: tutti gli artefatti del manifest presenti e con lo SHA-256 atteso nel
    metadato. Con ``sample`` scarica e ricalcola l'hash di alcuni artefatti piccoli (la prova
    completa del download è il drill mensile da fuori sede)."""
    work = cfg.staging / cfg.env / "offsite-verify"
    work.mkdir(parents=True, exist_ok=True)
    report: dict = {"sets": 0, "objects": 0, "sampled": 0, "errors": []}
    candidates: list[tuple[str, str]] = []
    try:
        for s in remote_sets(cfg, backend):
            try:
                data = _remote_manifest(cfg, backend, s["set_id"], work)
            except OffsiteError as exc:
                report["errors"].append(str(exc))
                continue
            report["sets"] += 1
            for art in data.get("artifacts") or []:
                key = f"{cfg.env}/{s['set_id']}/{art['path']}"
                remote = backend.head(key)
                report["objects"] += 1
                if remote is None:
                    report["errors"].append(f"{key}: mancante sul provider")
                elif remote.sha256 != art["sha256"]:
                    report["errors"].append(f"{key}: SHA-256 remoto diverso dal manifest")
                elif int(art.get("size") or 0) <= max_sample_mb * 1048576:
                    candidates.append((key, art["sha256"]))
        if sample and candidates:
            rng = rng or random.Random()
            for key, sha in rng.sample(candidates, min(samples, len(candidates))):
                tmp = work / uuid.uuid4().hex
                try:
                    _download_verified(backend, key, tmp, sha)
                    report["sampled"] += 1
                except OffsiteError as exc:
                    report["errors"].append(str(exc))
                finally:
                    tmp.unlink(missing_ok=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return report


def latest_remote(cfg: BackupConfig, backend: OffsiteBackend, kind: str = "full", until: datetime | None = None) -> dict | None:
    cands = [s for s in remote_sets(cfg, backend) if s["kind"] == kind and (until is None or s["created"] <= until)]
    return cands[-1] if cands else None


def fetch_object(cfg: BackupConfig, backend: OffsiteBackend, sha: str, objects_root: Path) -> Path:
    dst = files_mod.object_path(objects_root, sha)
    if not dst.is_file():
        _download_verified(backend, f"{cfg.env}/_objects/{sha[:2]}/{sha}", dst, sha)
    return dst


def fetch_set(cfg: BackupConfig, backend: OffsiteBackend, set_id: str, dest: Path, *, companions: bool = True,
              objects: bool = False, log: Callable[[str], None] = lambda m: None) -> dict:
    """Scarica un set in ``<dest>/<env>/<set_id>`` verificando ogni SHA-256 (manifest scritto per
    ultimo). Per un FULL, con ``companions`` scarica anche l'ultimo FILES e l'ultimo HOST non
    successivi (indice dei file, fotografia della macchina, zip della release); con ``objects``
    anche tutti i file dello store. Il risultato è una cartella usabile come ``BACKUP_TARGET``."""
    parsed = retention.parse_set_id(set_id)
    if not parsed:
        raise OffsiteError(f"Set non valido: {set_id}")
    env_root = Path(dest) / cfg.env
    work = env_root / ".download"
    work.mkdir(parents=True, exist_ok=True)
    out: dict = {"set_id": set_id, "path": str(env_root / set_id), "bytes": 0, "sets": [], "objects": 0}
    try:
        todo = [set_id]
        if companions and parsed[1] == "full":
            for kind in ("files", "host"):
                extra = latest_remote(cfg, backend, kind, until=parsed[0]) or latest_remote(cfg, backend, kind)
                if extra:
                    todo.append(extra["set_id"])
        for sid in todo:
            data = _remote_manifest(cfg, backend, sid, work)
            set_dir = env_root / sid
            for art in data.get("artifacts") or []:
                rel = _safe_rel(art["path"])
                out["bytes"] += _download_verified(backend, f"{cfg.env}/{sid}/{rel}", set_dir / rel, art["sha256"])
            if sid.endswith("_host"):
                for ref in [data.get("release_ref")] + list(data.get("release_hotfixes") or []):
                    remote = backend.head(f"{cfg.env}/{_safe_rel(ref)}") if ref else None
                    if remote is not None:          # lo zip non è nel manifest: vale lo SHA-256 del metadato remoto
                        out["bytes"] += _download_verified(backend, remote.key, env_root / _safe_rel(ref),
                                                           remote.sha256 or None)
            if sid.endswith("_files") and objects:
                for sha in sorted(files_mod.referenced_objects([files_mod.load_index(set_dir)])):
                    fetch_object(cfg, backend, sha, env_root / "_objects")
                    out["objects"] += 1
            write_bytes_verified(mf.dumps(data), set_dir / mf.MANIFEST_NAME)
            out["sets"].append(sid)
            log(f"scaricato {sid}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def drill_from_offsite(cfg: BackupConfig, backend: OffsiteBackend | None = None, *, samples: int | None = None,
                       sql=None, record: bool = True) -> dict:
    """Drill mensile dalla copia fuori sede: scarica l'ultimo FULL remoto in staging e fa la prova
    di ripristino completa su quella cartella (i file campione si scaricano al bisogno)."""
    from .drill import _record, run_drill

    started = timezone.now()
    work = cfg.staging / cfg.env / "offsite-drill"
    shutil.rmtree(work, ignore_errors=True)

    def failed(message: str, set_id: str = "") -> dict:
        result = {"status": "failed", "checks": {"origine": {"status": "failed", "origine": "copia fuori sede"}},
                  "full_set_id": set_id, "last_log_set_id": "", "rto_seconds": None, "point_in_time": None,
                  "error": message, "started_at": started.isoformat(), "finished_at": timezone.now().isoformat()}
        if record:
            _record(cfg, result, started)
        return result

    last = None
    try:
        backend = backend or build_backend(cfg)
        last = latest_remote(cfg, backend, "full")
        if last is None:
            return failed("Nessun FULL completo nella copia fuori sede.")
        t0 = time.monotonic()
        fetched = fetch_set(cfg, backend, last["set_id"], work)
        origin = {"status": "ok", "origine": "copia fuori sede", "backend": getattr(backend, "name", ""),
                  "set_id": last["set_id"], "download_seconds": int(time.monotonic() - t0),
                  "download_bytes": fetched["bytes"]}
        local = replace(cfg, target=work)
        return run_drill(local, samples=samples, sql=sql, record=record, origin=origin,
                         object_fetcher=lambda sha: fetch_object(cfg, backend, sha, local.objects_root))
    except (OffsiteError, TransferError, OSError, ValueError) as exc:
        return failed(f"Copia fuori sede: {exc}", last["set_id"] if last else "")
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ── pulizia (solo dove il backend la consente) ───────────────────────────────

def prune_expired(cfg: BackupConfig, backend: OffsiteBackend, *, now: datetime | None = None, apply: bool = False) -> dict:
    """Elimina gli oggetti con la scadenza di immutabilità passata. Su Azure la pulizia la fa la
    lifecycle policy (l'identità del portale non ha il permesso di cancellare): qui serve al
    backend su cartella. Gli oggetti non scaduti o senza scadenza non si toccano mai."""
    now_utc = _utc(now or timezone.now())
    report = {"expired": 0, "deleted": 0, "denied": 0, "bytes": 0}
    for obj in list(backend.list(f"{cfg.env}/")):
        if obj.retain_until is None or obj.retain_until > now_utc:
            continue
        report["expired"] += 1
        report["bytes"] += obj.size
        if not apply:
            continue
        try:
            backend.delete(obj.key)
            report["deleted"] += 1
        except OffsiteError:
            report["denied"] += 1
    return report


# ── controlli (doctor) ───────────────────────────────────────────────────────

PROBE_PREFIX = "_probe"


def provider_checks(cfg: BackupConfig, backend: OffsiteBackend | None = None, now: datetime | None = None) -> list[dict]:
    """Controlli che chiamano il provider: credenziali valide, immutabilità attiva, cancellazione
    negata (tentativo su un oggetto sonda bloccato per un giorno, che deve fallire)."""
    now = now or timezone.now()

    def chk(name, level, message):
        return {"check": name, "level": level, "message": message}

    try:
        backend = backend or build_backend(cfg)
        next(iter(backend.list(f"{cfg.env}/{PROBE_PREFIX}/")), None)
    except OffsiteError as exc:
        return [chk("offsite_credentials", "critical", f"Storage fuori sede non raggiungibile: {exc}")]
    out = [chk("offsite_credentials", "ok", f"Credenziali valide (backend {backend.name}).")]
    try:
        d = backend.describe()
        out.append(chk("offsite_immutability", "ok" if d.get("immutable") else "warning",
                       f"{d.get('detail', '')} (blocco: {d.get('mode', '?')})."))
    except OffsiteError as exc:
        out.append(chk("offsite_immutability", "warning", f"Politica di immutabilità non leggibile: {exc}"))
    key = f"{cfg.env}/{PROBE_PREFIX}/delete-check-{_utc(now):%Y%m%d}.txt"
    probe = cfg.staging / cfg.env / f"offsite-probe-{uuid.uuid4().hex}.txt"
    try:
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"sonda del controllo di cancellazione negata\n")
        if backend.head(key) is None:
            backend.put(probe, key, sha256_file(probe), _utc(now) + timedelta(days=1))
        try:
            backend.delete(key)
        except ImmutableError:
            out.append(chk("offsite_delete_denied", "ok", "Cancellazione negata: gli oggetti non si possono eliminare."))
        except OffsiteError as exc:
            out.append(chk("offsite_delete_denied", "warning", f"Controllo di cancellazione non concluso: {exc}"))
        else:
            out.append(chk("offsite_delete_denied", "warning" if not backend.immutable else "critical",
                           "L'oggetto sonda è stato cancellato: la copia fuori sede NON è protetta dalla cancellazione."))
    except (OffsiteError, OSError) as exc:
        out.append(chk("offsite_delete_denied", "warning", f"Controllo di cancellazione non eseguito: {exc}"))
    finally:
        probe.unlink(missing_ok=True)
    if cfg.offsite.backend and not str(getattr(settings, "BACKUP_OFFSITE_ENCRYPTION_KEY", "") or "").strip():
        out.append(chk("offsite_encryption", "warning",
                       "Cifratura lato client non attiva (BACKUP_OFFSITE_ENCRYPTION_KEY vuota): i .bak salgono in chiaro."))
    return out
