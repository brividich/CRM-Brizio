"""Quello che gli altri moduli mostrano delle SMO (NC, scheda P/N). Chiamato con try/except dai chiamanti:
se il modulo SMO manca o fallisce, le pagine degli altri moduli restano in piedi."""
from __future__ import annotations

from collections import defaultdict

from .models import SchedaModifica as SMO


def per_nc(nc) -> dict:
    """``{"per_azione": {id azione: [smo]}, "senza_azione": [smo]}`` delle SMO collegate alla NC."""
    per_azione, senza = defaultdict(list), []
    for s in SMO.objects.filter(nc=nc).order_by("anno", "progressivo"):
        if s.nc_azione_id:
            per_azione[s.nc_azione_id].append(s)
        else:
            senza.append(s)
    return {"per_azione": dict(per_azione), "senza_azione": senza}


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
