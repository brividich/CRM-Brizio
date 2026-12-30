"""A chi chiedere un refresh: le persone in forza con reparto, mansione e ruoli del portale.

Serve al «Nuovo refresh» guidato, che sceglie le persone per gruppi (reparto, mansione, ruolo, chi aveva
letto la revisione precedente) o una per una. Tutto in lettura; se l'anagrafica legacy non risponde
restano nome e reparto, mai un errore.
"""
from __future__ import annotations

import logging

from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)
SENZA = "—"


def persone() -> list[dict]:
    """[{id, nome, reparto, mansione, ruoli: [id gruppo]}] delle persone in forza (senza collaboratori esterni), in ordine di cognome."""
    from core.persone_tendine import utenti_candidabili

    from .views import _user_department_map

    users = list(utenti_candidabili(get_user_model().objects.all()).order_by("last_name", "first_name", "username"))
    reparti = _user_department_map(users)
    legacy = _legacy_ids(users)
    mansioni = _mansioni(legacy)
    ruoli = _ruoli(legacy)
    out = []
    for u in users:
        lid = legacy.get(u.pk)
        out.append({
            "id": u.pk,
            "nome": (f"{u.last_name} {u.first_name}".strip() or u.username),
            "reparto": reparti.get(u.pk) or "Senza reparto",
            "mansione": mansioni.get(lid) or SENZA,
            "ruoli": sorted(ruoli.get(lid, ())),
        })
    return out


def gruppi_ruolo() -> list[dict]:
    try:
        from core.models import AccessGroup

        return [{"id": g.pk, "nome": g.label} for g in AccessGroup.objects.filter(is_active=True).order_by("-priority", "label")]
    except Exception:
        logger.exception("Refresh: ruoli del portale non letti")
        return []


def letto_prima(revisioni) -> dict[int, list[int]]:
    """Per ogni revisione in vigore: chi aveva una lettura su una revisione precedente dello stesso documento."""
    from .models import AssignmentStatus, ProcedureAssignment

    per_doc = {r.document_id: r.pk for r in revisioni}
    if not per_doc:
        return {}
    out: dict[int, set[int]] = {}
    righe = (
        ProcedureAssignment.objects.filter(revision__document_id__in=per_doc.keys())
        .exclude(revision_id__in=per_doc.values())
        .exclude(status=AssignmentStatus.CANCELLED)
        .values_list("revision__document_id", "user_id")
        .distinct()
    )
    for doc_id, uid in righe:
        out.setdefault(per_doc[doc_id], set()).add(uid)
    return {k: sorted(v) for k, v in out.items()}


def _legacy_ids(users) -> dict[int, int]:
    try:
        from core.models import Profile

        return {
            r["user_id"]: r["legacy_user_id"]
            for r in Profile.objects.filter(user_id__in=[u.pk for u in users]).values("user_id", "legacy_user_id")
            if r["legacy_user_id"]
        }
    except Exception:
        return {}


def _mansioni(legacy: dict[int, int]) -> dict[int, str]:
    if not legacy:
        return {}
    try:
        from core.legacy_models import AnagraficaDipendente

        return {
            r["utente_id"]: (r["mansione"] or "").strip()
            for r in AnagraficaDipendente.objects.filter(utente_id__in=set(legacy.values())).values("utente_id", "mansione")
        }
    except Exception:
        logger.exception("Refresh: mansioni non lette dall'anagrafica")
        return {}


def _ruoli(legacy: dict[int, int]) -> dict[int, set[int]]:
    if not legacy:
        return {}
    try:
        from django.db.models import Q
        from django.utils import timezone

        from core.models import AccessGroupMembership

        oggi = timezone.localdate()
        out: dict[int, set[int]] = {}
        for lid, gid in (
            AccessGroupMembership.objects.filter(legacy_user_id__in=set(legacy.values()), group__is_active=True)
            .filter(Q(scade_il__isnull=True) | Q(scade_il__gte=oggi))
            .values_list("legacy_user_id", "group_id")
        ):
            out.setdefault(lid, set()).add(gid)
        return out
    except Exception:
        logger.exception("Refresh: ruoli del portale non letti")
        return {}
