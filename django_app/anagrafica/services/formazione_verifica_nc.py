"""Verifica «assenza NC nei 6 mesi» del MOD.040: la proposta letta dalle NC di Anomalie.

Le NC sono per OP, non per persona: non si può sapere con certezza se una NC viene da chi ha
fatto il corso. Si mostrano quindi a MSM/MSO le NC aperte nei mesi dopo l'edizione la cui
analisi chiama in causa la manodopera o la formazione, e si propone «Sì, nessuna NC» solo
quando non ce n'è nessuna. Decide sempre la persona: qui non si registra niente.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

PAROLE = ("formaz", "addestr", "istruit", "inesperien", "non format", "corso")


@dataclass
class NcPeriodo:
    pk: int
    protocollo: str
    op: str
    aperta_il: object
    motivo: str


def nc_nel_periodo(sessione) -> list[NcPeriodo]:
    """NC aperte da fine edizione a fine periodo di verifica con causa su manodopera o formazione."""
    if not sessione.data_fine:
        return []
    from .formazione_efficacia import aggiungi_mesi
    try:
        from anomalie.quality_models import AnomaliaNC
    except Exception:  # modulo Anomalie non installato
        return []
    fine = aggiungi_mesi(sessione.data_fine, sessione.MESI_VERIFICA_NC)
    codice = (sessione.corso.codice or "").strip().lower()
    out = []
    try:
        qs = (AnomaliaNC.objects.filter(created_at__date__gte=sessione.data_fine, created_at__date__lte=fine)
              .only("pk", "protocollo", "op_titolo", "created_at", "causa_radice", "analisi_perche", "analisi_ishikawa")
              .order_by("created_at"))
        for nc in qs:
            manodopera = str((nc.analisi_ishikawa or {}).get("manodopera") or "").strip()
            testo = " ".join([nc.causa_radice or "", *[str(x or "") for x in (nc.analisi_perche or [])],
                              manodopera]).lower()
            if manodopera:
                motivo = f"causa «Manodopera»: {manodopera[:90]}"
            elif any(p in testo for p in PAROLE) or (len(codice) >= 4 and codice in testo):
                motivo = "l'analisi delle cause parla di formazione"
            else:
                continue
            out.append(NcPeriodo(nc.pk, nc.protocollo, nc.op_titolo, nc.created_at, motivo))
    except Exception:
        logger.exception("NC del periodo non lette (edizione %s)", sessione.pk)
        return []
    return out


def proposta(sessione) -> tuple[str, list[NcPeriodo]]:
    """(esito proposto, NC da guardare): «SI» solo se nel periodo non c'è nessuna NC candidata."""
    elenco = nc_nel_periodo(sessione)
    return ("" if elenco else "SI"), elenco
