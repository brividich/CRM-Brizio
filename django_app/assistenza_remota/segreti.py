"""Token monouso e codice di collegamento. Qui e solo qui si trattano in chiaro."""
from __future__ import annotations

import hashlib
import secrets

from core.campi_cifrati import PREFISSO, cifra_testo, decifra_testo


class CifraturaNonDisponibile(Exception):
    """Manca ``DOCUMENT_ENCRYPTION_KEY``: il codice non si salva in chiaro, si rifiuta."""


def nuovo_token() -> tuple[str, str]:
    """(token, hash). 32 byte casuali = 256 bit = 43 caratteri base64url."""
    token = secrets.token_urlsafe(32)
    return token, impronta(token)


def impronta(valore: str) -> str:
    return hashlib.sha256(str(valore or "").encode("utf-8")).hexdigest()


def cifra_codice(codice: str) -> str:
    cifrato = cifra_testo(codice)
    if not cifrato.startswith(PREFISSO) or cifrato == codice:
        raise CifraturaNonDisponibile
    return cifrato


def decifra_codice(cifrato: str) -> str:
    return decifra_testo(cifrato)


def cifratura_pronta() -> bool:
    from core.encrypted_storage import _get_fernet

    try:
        return _get_fernet() is not None
    except ValueError:
        return False
