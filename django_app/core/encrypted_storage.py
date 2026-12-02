"""Cifratura at rest AES-256 sugli storage privati Django.

Utilizzo:
    class MioStorage(EncryptedStorageMixin, FileSystemStorage):
        ...

Il mixin cifra in scrittura (_save) e decifra in lettura (_open).
I file esistenti non cifrati (privi del magic prefix) vengono restituiti
as-is — compatibilità trasparente durante la migrazione.

Formati su disco:
- ``NCENC2`` (dal 02/12/2026, scritto da ora in poi): AES-256-GCM a blocchi da
  1 MiB, binario. Niente sovrappeso base64 (prima +33%) e lettura/scrittura in
  streaming: un download non carica più l'intero file in memoria e la
  dimensione in chiaro si ricava dalla sola dimensione su disco.
  ``b"NCENC2\\n" + key_id(8) + nonce_prefix(8) + chunk_size(4)`` poi i blocchi
  ``ciphertext+tag(16)``. Ogni blocco autentica l'header, il suo indice e il
  flag «ultimo blocco»: blocchi scambiati o file troncati non si decifrano.
- ``NCENC1`` (storico, solo lettura): ``b"NCENC1\\n" + <Fernet token>``.

Configurazione:
    DOCUMENT_ENCRYPTION_KEY = "<chiave base64 generata con Fernet.generate_key()>"

La chiave AES dei file NCENC2 deriva (HKDF-SHA256) dalla stessa chiave: niente
nuove impostazioni. Se la chiave non è configurata il mixin è trasparente.
In produzione la chiave DEVE essere impostata.

Generazione chiave:
    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

Rotazione (audit M12):
    1. DOCUMENT_ENCRYPTION_OLD_KEYS = <chiave attuale>; DOCUMENT_ENCRYPTION_KEY = <nuova>
    2. python manage.py rotate_document_encryption_key --apply
    3. tolta la vecchia chiave da DOCUMENT_ENCRYPTION_OLD_KEYS
"""
from __future__ import annotations

import base64
import hashlib
import io
import logging
import os
import struct

from django.core.files import File
from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

_MAGIC = b"NCENC1\n"
MAGIC_V1 = _MAGIC
MAGIC_V2 = b"NCENC2\n"
_MAGIC_LEN = 7
CHUNK_SIZE = 1024 * 1024
_TAG = 16
_HEADER_V2 = _MAGIC_LEN + 8 + 8 + 4


def _raw_keys() -> list[str]:
    from django.conf import settings

    key = str(getattr(settings, "DOCUMENT_ENCRYPTION_KEY", "") or "").strip()
    if not key:
        return []
    old = [
        str(k).strip()
        for k in (getattr(settings, "DOCUMENT_ENCRYPTION_OLD_KEYS", []) or [])
        if str(k).strip() and str(k).strip() != key
    ]
    return [key, *old]


def _get_fernet():
    """Fernet della chiave corrente, o MultiFernet se ci sono chiavi precedenti.

    Cifra sempre con ``DOCUMENT_ENCRYPTION_KEY``; decifra anche con le chiavi in
    ``DOCUMENT_ENCRYPTION_OLD_KEYS`` (rotazione senza fermo). None se non configurata.
    """
    from cryptography.fernet import Fernet, MultiFernet

    keys = _raw_keys()
    if not keys:
        return None
    if len(keys) == 1:
        return Fernet(keys[0].encode())
    return MultiFernet([Fernet(k.encode()) for k in keys])


def _v2_key(fernet_key: str) -> tuple[bytes, bytes]:
    """(key_id, chiave AES-256) derivati dalla chiave Fernet configurata."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    raw = base64.urlsafe_b64decode(fernet_key.encode())
    key_id = hashlib.sha256(b"NCENC2 key id" + raw).digest()[:8]
    aes = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"NCENC2 file key").derive(raw)
    return key_id, aes


def _v2_keys() -> list[tuple[bytes, bytes]]:
    return [_v2_key(k) for k in _raw_keys()]


def _invalid(msg: str):
    from cryptography.fernet import InvalidToken

    return InvalidToken(msg)


def _aad(header: bytes, index: int, last: bool) -> bytes:
    return header + struct.pack(">I?", index, last)


def _nonce(prefix: bytes, index: int) -> bytes:
    return prefix + struct.pack(">I", index)


def encrypt_chunks(source_chunks, *, chunk_size: int = CHUNK_SIZE):
    """Genera i byte NCENC2 da un iterabile di byte in chiaro (streaming).

    Ripartiziona l'input in blocchi da ``chunk_size``; serve un blocco di
    anticipo per sapere quale è l'ultimo. Richiede la chiave configurata.
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    keys = _v2_keys()
    if not keys:
        raise ValueError("DOCUMENT_ENCRYPTION_KEY non configurata.")
    key_id, aes_key = keys[0]
    aes = AESGCM(aes_key)
    prefix = os.urandom(8)
    header = MAGIC_V2 + key_id + prefix + struct.pack(">I", chunk_size)
    yield header
    buffer = bytearray()
    pending: bytes | None = None
    index = 0
    for data in source_chunks:
        if not data:
            continue
        buffer.extend(data)
        while len(buffer) >= chunk_size:
            block = bytes(buffer[:chunk_size])
            del buffer[:chunk_size]
            if pending is not None:
                yield aes.encrypt(_nonce(prefix, index), pending, _aad(header, index, False))
                index += 1
            pending = block
    if buffer:
        if pending is not None:
            yield aes.encrypt(_nonce(prefix, index), pending, _aad(header, index, False))
            index += 1
        pending = bytes(buffer)
    if pending is None:
        pending = b""
    yield aes.encrypt(_nonce(prefix, index), pending, _aad(header, index, True))


def _parse_v2_header(header: bytes) -> tuple[bytes, bytes, int]:
    if len(header) < _HEADER_V2 or not header.startswith(MAGIC_V2):
        raise _invalid("header NCENC2 non valido")
    key_id = header[7:15]
    prefix = header[15:23]
    (chunk_size,) = struct.unpack(">I", header[23:27])
    if chunk_size <= 0 or chunk_size > 64 * 1024 * 1024:
        raise _invalid("dimensione blocco NCENC2 non valida")
    return key_id, prefix, chunk_size


def _aes_for(key_id: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    keys = _v2_keys()
    if not keys:
        raise ValueError(
            "Il file è cifrato ma DOCUMENT_ENCRYPTION_KEY non è configurata. Impossibile decifrare."
        )
    for kid, aes_key in keys:
        if kid == key_id:
            return AESGCM(aes_key)
    raise _invalid("file NCENC2 cifrato con una chiave non configurata")


def v2_plain_size(total_size: int, chunk_size: int) -> int:
    body = total_size - _HEADER_V2
    if body < _TAG:
        raise _invalid("file NCENC2 troncato")
    n = -(-body // (chunk_size + _TAG))
    return body - _TAG * n


def v1_plain_size_estimate(total_size: int) -> int:
    """Stima (±16 byte) del contenuto in chiaro di un file NCENC1 (Fernet)."""
    token_len = max(total_size - _MAGIC_LEN, 0)
    decoded = token_len * 3 // 4
    return max(decoded - 57 - 8, 0)


class DecryptingReader(io.RawIOBase):
    """Lettura in streaming (e con seek) di un file NCENC2 già aperto."""

    def __init__(self, raw_file, total_size: int):
        super().__init__()
        self._f = raw_file
        self._f.seek(0)
        self._header = self._f.read(_HEADER_V2)
        key_id, self._prefix, self._chunk = _parse_v2_header(self._header)
        self._aes = _aes_for(key_id)
        body = total_size - _HEADER_V2
        self._n = -(-body // (self._chunk + _TAG)) if body >= _TAG else 0
        if self._n == 0:
            raise _invalid("file NCENC2 troncato")
        self.plain_size = body - _TAG * self._n
        self._pos = 0
        self._cache_index = -1
        self._cache = b""

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._pos

    def seek(self, offset, whence=io.SEEK_SET):
        if whence == io.SEEK_SET:
            new = offset
        elif whence == io.SEEK_CUR:
            new = self._pos + offset
        elif whence == io.SEEK_END:
            new = self.plain_size + offset
        else:
            raise ValueError("whence non valido")
        if new < 0:
            raise ValueError("posizione negativa")
        self._pos = new
        return new

    def _block(self, index: int) -> bytes:
        if index == self._cache_index:
            return self._cache
        from cryptography.exceptions import InvalidTag

        self._f.seek(_HEADER_V2 + index * (self._chunk + _TAG))
        data = self._f.read(self._chunk + _TAG)
        last = index == self._n - 1
        try:
            plain = self._aes.decrypt(_nonce(self._prefix, index), data, _aad(self._header, index, last))
        except InvalidTag as exc:
            raise _invalid(f"blocco {index} non autentico") from exc
        self._cache_index, self._cache = index, plain
        return plain

    def readinto(self, b):
        if self._pos >= self.plain_size:
            return 0
        index, offset = divmod(self._pos, self._chunk)
        block = self._block(index)
        piece = block[offset: offset + len(b)]
        n = len(piece)
        b[:n] = piece
        self._pos += n
        return n

    def close(self):
        try:
            self._f.close()
        finally:
            super().close()


def rotate_bytes(data: bytes) -> bytes | None:
    """Ri-cifra un file cifrato con la chiave corrente (in NCENC2). None se non cifrato."""
    if not is_encrypted(data):
        return None
    if not _raw_keys():
        raise ValueError("DOCUMENT_ENCRYPTION_KEY non configurata.")
    if data.startswith(MAGIC_V2) and data[7:15] == _v2_keys()[0][0]:
        return data
    return encrypt_bytes(decrypt_bytes(data))


def encrypt_bytes(data: bytes) -> bytes:
    """Cifra data (NCENC2). Restituisce data invariato se no chiave."""
    if not _raw_keys():
        return data
    return b"".join(encrypt_chunks([data]))


def decrypt_bytes(data: bytes) -> bytes:
    """Decifra data (NCENC1 o NCENC2). Restituisce data invariato se non cifrato."""
    if data.startswith(MAGIC_V2):
        reader = DecryptingReader(io.BytesIO(data), len(data))
        return reader.read()
    if not data.startswith(_MAGIC):
        return data  # file legacy non cifrato
    fernet = _get_fernet()
    if fernet is None:
        raise ValueError(
            "Il file è cifrato ma DOCUMENT_ENCRYPTION_KEY non è configurata. "
            "Impossibile decifrare."
        )
    return fernet.decrypt(data[len(_MAGIC):])


def is_encrypted(data: bytes) -> bool:
    return data.startswith(_MAGIC) or data.startswith(MAGIC_V2)


def file_format(path) -> str:
    """``v2`` / ``v1`` / ``plain`` leggendo solo i primi byte del file."""
    with open(path, "rb") as fh:
        head = fh.read(_MAGIC_LEN)
    if head == MAGIC_V2:
        return "v2"
    if head == _MAGIC:
        return "v1"
    return "plain"


def plain_size_of_path(path) -> int:
    """Dimensione del contenuto in chiaro: esatta per NCENC2, stimata per NCENC1."""
    total = os.path.getsize(path)
    with open(path, "rb") as fh:
        head = fh.read(_HEADER_V2)
    if head.startswith(MAGIC_V2):
        return v2_plain_size(total, _parse_v2_header(head)[2])
    if head.startswith(_MAGIC):
        return v1_plain_size_estimate(total)
    return total


class _EncryptingContent:
    """Contenuto da passare a FileSystemStorage._save: espone solo ``chunks()``.

    ``chunks()`` riparte dall'inizio a ogni chiamata (Django la richiama se deve
    cambiare nome al file per una collisione).
    """

    def __init__(self, content):
        self._content = content

    def _plain_chunks(self):
        content = self._content
        if hasattr(content, "seek"):
            try:
                content.seek(0)
            except (OSError, ValueError):
                pass
        if hasattr(content, "chunks"):
            yield from content.chunks()
        else:
            while True:
                data = content.read(CHUNK_SIZE)
                if not data:
                    break
                yield data

    def chunks(self, chunk_size=None):
        return encrypt_chunks(self._plain_chunks())


class EncryptedStorageMixin:
    """Aggiunge la cifratura AES-256 a qualsiasi FileSystemStorage.

    Sovrascrive _save (cifra in streaming prima di scrivere su disco), _open
    (decifra in streaming) e size (dimensione in chiaro). I file non cifrati
    (legacy) vengono letti as-is per compatibilità durante la migrazione.
    """

    def _save(self, name, content):
        if not _raw_keys():
            return super()._save(name, content)
        return super()._save(name, _EncryptingContent(content))

    def _open(self, name, mode="rb"):
        f = super()._open(name, "rb")
        raw = f.file if hasattr(f, "file") else f
        head = raw.read(_MAGIC_LEN)
        if head == MAGIC_V2:
            total = os.fstat(raw.fileno()).st_size if hasattr(raw, "fileno") else None
            if total is None:
                raw.seek(0, io.SEEK_END)
                total = raw.tell()
            reader = DecryptingReader(raw, total)
            return File(io.BufferedReader(reader, buffer_size=CHUNK_SIZE), name=name)
        if head == _MAGIC:
            data = head + raw.read()
            raw.close()
            return File(io.BytesIO(decrypt_bytes(data)), name=name)
        if _get_fernet() is not None:
            # Audit M12: un file in chiaro in uno storage cifrato va segnalato
            # (manca encrypt_existing_documents o è stato copiato a mano).
            logger.warning("Storage cifrato: letto file NON cifrato %s/%s", type(self).__name__, name)
        raw.seek(0)
        return File(raw, name=name)

    def size(self, name):
        return plain_size_of_path(self.path(name))
