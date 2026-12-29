"""Rifiuti riscritti in «Approvato» dalla lettura di SharePoint (fino al 29/12/2026).

Il portale salvava il rifiuto e lo mandava a SharePoint; lì l'elemento prendeva lo
stato nativo «Approvato» e la lettura successiva lo riportava sul portale. Qui si
riconoscono **solo** i casi certi:
- l'ultima decisione registrata dalla mail (``AutomationApproval``) è un rifiuto;
- la richiesta è nata sul portale e oggi risulta approvata, senza data di
  approvazione (il rifiuto la toglie, un'approvazione dal portale la mette);
- nello storico non c'è un'approvazione dal portale successiva al rifiuto.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

_APPROVATO = 0
_RIFIUTATO = 1


def trova_rifiuti_sovrascritti() -> list[int]:
    from automazioni.models import AutomationApproval

    from .models import AssenzaModifica, AssenzaOrigineSharePoint
    from .views import _helpers

    ultima: dict[int, dict] = {}
    for a in (
        AutomationApproval.objects.filter(status__in=["approved", "rejected"], run_log__source_code="assenze")
        .order_by("decided_at", "id")
        .values("status", "decided_at", "resume_payload")
    ):
        payload = a["resume_payload"] if isinstance(a["resume_payload"], dict) else {}
        pk = _helpers._as_int(payload.get("id"))
        if pk is not None:
            ultima[pk] = a

    trovati = []
    for pk, a in sorted(ultima.items()):
        if a["status"] != "rejected":
            continue
        riga = _helpers._get_assenza(pk)
        if not riga or _helpers._as_int(riga.get("moderation_status")) != _APPROVATO:
            continue
        if riga.get(_helpers._APPROVAZIONE_DATETIME_COL):
            continue
        if not AssenzaOrigineSharePoint.objects.filter(assenza_id=pk, creata_su_sharepoint=False).exists():
            continue
        dopo = AssenzaModifica.objects.filter(assenza_id=pk, azione="approvata")
        if a["decided_at"]:
            dopo = dopo.filter(quando__gte=a["decided_at"])
        if dopo.exists():
            continue
        trovati.append(pk)
    return trovati


def ripristina_rifiuti(*, utente: str = "sistema") -> list[int]:
    """Rimette «Rifiutato», con riga nello storico. Trigger di automazione spenti: niente mail."""
    from django.db import connection, transaction

    from .models import AssenzaModifica
    from .views import _helpers

    tabelle = set(connection.introspection.table_names())
    if not {"assenze", "automazioni_automationapproval"} <= tabelle:
        return []
    trovati = trova_rifiuti_sovrascritti()
    if not trovati:
        return []
    with transaction.atomic():
        _helpers._set_automation_queue_skip(True)
        try:
            for pk in trovati:
                _helpers._update_assenza(pk, {"consenso": "Rifiutato", "moderation_status": _RIFIUTATO})
                AssenzaModifica.objects.create(
                    assenza_id=pk, utente=utente, azione="rifiutata",
                    modifiche=[{"campo": "Stato", "prima": "Approvato", "dopo": "Rifiutato"}],
                    motivo="Ripristinato il rifiuto del capo, riscritto in «Approvato» dalla lettura di SharePoint",
                )
        finally:
            _helpers._set_automation_queue_skip(False)
    logger.info("assenze: ripristinati %s rifiuti: %s", len(trovati), trovati)
    return trovati
