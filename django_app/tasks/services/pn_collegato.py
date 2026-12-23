"""Cosa c'è già nel portale sul P/N della commessa, come soli collegamenti.

Un kickoff nasce quasi sempre per un pezzo nuovo: di solito non c'è niente e il riquadro
non compare. I collegamenti si accendono da soli quando arrivano report, anomalie o
attrezzature. Ogni voce segue i permessi del suo modulo.
"""
from __future__ import annotations

import logging
from urllib.parse import urlencode

from django.db import transaction
from django.urls import reverse

from ..access import scoped_projects_queryset
from ..identity import normalize_part_number

logger = logging.getLogger(__name__)


def _quote(request, project, pn: str) -> list[dict]:
    from core.acl_v2 import request_has_permission_code
    from produzione.acl_bootstrap import PERM_VIEW
    from produzione.models import ReportCMM

    if not request_has_permission_code(request, PERM_VIEW) or not ReportCMM.objects.filter(pn=pn).exists():
        return []
    return [{"testo": "Quote e 3D", "url": f"{reverse('produzione:pn_quote')}?{urlencode({'pn': pn})}"}]


def _anomalie(request, project, pn: str) -> list[dict]:
    from anomalie.views import _can_view_anomalie_for_op
    from core import ordini_produzione as op_db
    from core.acl import user_can_modulo_action

    if not user_can_modulo_action(request, "anomalie", "anomalie_gestione"):
        return []
    ops = [o for o in op_db.elenco(pn) if normalize_part_number(o["pn"]) == pn]
    if not ops:
        return []
    aperte = op_db.anomalie_aperte_per_op()
    voci = []
    for o in ops:
        n = aperte.get(o["op"].lower(), 0)
        if n and _can_view_anomalie_for_op(request, o["op"]):
            voci.append({"testo": f"Anomalie {o['op']} ({n} apert{'a' if n == 1 else 'e'})",
                         "url": f"{reverse('gestione_anomalie_page')}?{urlencode({'op': o['op'], 'filter': 'tutti'})}"})
    return voci[:3]


def _attrezzature(request, project, pn: str) -> list[dict]:
    from attrezzature.models import Attrezzatura
    from django.db.models import Q

    righe = Attrezzatura.objects.filter(Q(part_number__iexact=pn) | Q(part_numbers__part_number__iexact=pn))
    return [
        {"testo": f"Attrezzatura {a.codice}", "url": reverse("attrezzature:detail", args=[a.pk])}
        for a in righe.distinct().order_by("codice")[:3]
    ]


def _precedenti(request, project, pn: str) -> list[dict]:
    qs = scoped_projects_queryset(request).filter(part_number__iexact=pn).exclude(pk=project.pk).order_by("-id")
    return [{"testo": f"Kickoff {p.name}", "url": reverse("tasks:project_overview", args=[p.pk])} for p in qs[:3]]


def collegamenti_pn(request, project) -> list[dict]:
    pn = normalize_part_number(project.part_number)
    if not pn:
        return []
    voci = []
    for leggi in (_precedenti, _quote, _anomalie, _attrezzature):
        try:
            with transaction.atomic():
                voci += leggi(request, project, pn)
        except Exception:
            # Un modulo che non risponde non deve fermare la Panoramica.
            logger.exception("Kickoff %s: collegamenti del P/N non letti (%s)", project.pk, leggi.__name__)
    return voci
