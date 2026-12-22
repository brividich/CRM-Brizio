"""Quello che gli altri moduli mostrano delle SMO (scheda P/N). Chiamato con try/except dai chiamanti:
se il modulo SMO manca o fallisce, le pagine degli altri moduli restano in piedi."""
from __future__ import annotations

from .models import SchedaModifica as SMO


def per_pn(pn: str, limite: int = 200) -> list:
    return list(SMO.objects.filter(pn=pn).select_related("redattore", "esecutore").prefetch_related("programmi")
                .order_by("-anno", "-progressivo")[:limite])


def conta_aperte_pn(pn: str) -> int:
    return SMO.objects.filter(pn=pn, stato__in=SMO.STATI_APERTI).count()


def cartacee_pn(pn: str, limite: int = 200) -> list:
    """SMO cartacee dell'archivio dei disegni per il P/N (stesso nome di cartella, senza distinguere maiuscole)."""
    from .models import SmoCartacea

    return list(SmoCartacea.objects.filter(pn__iexact=(pn or "").strip(), presente=True)
                .order_by("programma", "nome_file")[:limite])
