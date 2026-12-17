"""Pagine dei dati di WatchGuard Cloud oltre l'Endpoint Security: incidenti ThreatSync e report del Firebox.

Sola lettura: niente cambi di stato né azioni verso WatchGuard (si fanno dalla console, il SOC rilegge).
Permesso come le pagine vicine del SOC: ``can_view_security_center``.
"""
from __future__ import annotations

from datetime import timedelta

from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from security.permissions import can_view_security_center
from security.services import soc_settings
from security.services.configuration import can_manage_security_config


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _ultima_lettura(codice):
    from security.models import SecurityLetturaLog

    return SecurityLetturaLog.objects.filter(codice=codice).order_by("-avviata_il").first()


def threatsync(request):
    """Elenco degli incidenti ThreatSync letti dall'API, con filtri per stato, gravità e testo."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from security.models import ThreatSyncIncidente
    from security.services import threatsync_api

    stato = request.GET.get("stato") or "aperti"
    gravita = request.GET.get("gravita") or ""
    q = (request.GET.get("q") or "").strip()[:100]
    qs = ThreatSyncIncidente.objects.select_related("hub_asset")
    if stato == "aperti":
        qs = qs.exclude(stato="closed")
    elif stato in ThreatSyncIncidente.STATI:
        qs = qs.filter(stato=stato)
    if gravita in ThreatSyncIncidente.GRAVITA:
        qs = qs.filter(gravita=gravita)
    if q:
        qs = qs.filter(Q(tipo__icontains=q) | Q(categoria__icontains=q) | Q(host_display__icontains=q) | Q(ip__icontains=q)
                       | Q(incident_id__icontains=q) | Q(descrizione__icontains=q))
    pagina = Paginator(qs.order_by("-creato_il", "-pk"), 50).get_page(request.GET.get("page"))
    tutti = ThreatSyncIncidente.objects.all()
    conta = {"aperti": tutti.exclude(stato="closed").count(), "totale": tutti.count(),
             "alte": tutti.exclude(stato="closed").filter(gravita__in=("high", "critical")).count()}
    return render(request, "security/threatsync_list.html", {
        "attivo": threatsync_api.attivo(), "pagina": pagina, "incidenti": list(pagina.object_list), "conta": conta,
        "stato": stato, "gravita": gravita, "q": q, "stati": ThreatSyncIncidente.STATI, "gravita_scelte": ThreatSyncIncidente.GRAVITA,
        "ultima": _ultima_lettura(threatsync_api.CODICE_LETTURA), "console_url": threatsync_api.CONSOLE_URL,
        "can_edit": can_manage_security_config(request.user),
    })


def threatsync_detail(request, pk):
    """Dettaglio di un incidente: entità, azioni di WatchGuard, sintesi AI (se letta) e alert del SOC."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from security.models import SecurityAlert, ThreatSyncIncidente
    from security.services import threatsync_api
    from security.services.dedup import make_hash

    inc = get_object_or_404(ThreatSyncIncidente.objects.select_related("hub_asset"), pk=pk)
    src = threatsync_api.source()
    alert = (SecurityAlert.objects.filter(dedup_hash=make_hash(src.pk, threatsync_api.EVENTO, inc.incident_id))
             .order_by("-created_at").first())
    return render(request, "security/threatsync_detail.html", {
        "inc": inc, "alert": alert, "console_url": threatsync_api.CONSOLE_URL,
        "ai_attiva": bool(soc_settings.value("threatsync.ai_sintesi")),
    })


def firebox_report(request):
    """Classifiche del Firebox (API Firebox Reports) per giorno, con i client risaliti da botnet e malware."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from security.models import FireboxReportRiga
    from security.services import firebox_reports_api as fr

    giorni_letti = list(FireboxReportRiga.objects.order_by("-giorno").values_list("giorno", flat=True).distinct()[:60])
    scelto = None
    richiesto = request.GET.get("giorno") or ""
    for g in giorni_letti:
        if g.isoformat() == richiesto:
            scelto = g
    scelto = scelto or (giorni_letti[0] if giorni_letti else None)
    viste, clienti = [], {}
    if scelto:
        righe = list(FireboxReportRiga.objects.filter(giorno=scelto).order_by("vista", "filtro", "posizione"))
        per_vista = {}
        for r in righe:
            if r.filtro:
                clienti.setdefault((r.filtro, r.filtro_valore), []).append(r)
            else:
                per_vista.setdefault(r.vista, []).append(r)
        pc_di: dict = {}
        for codice, etichetta in fr.VISTE.items():
            voci = per_vista.get(codice, [])
            for v in voci:
                v.clienti = []
                for c in clienti.get((codice, v.nome), []):
                    if c.nome not in pc_di:
                        pc_di[c.nome] = fr.pc_del_client(c.nome)
                    v.clienti.append({"riga": c, "pc": pc_di[c.nome]})
            viste.append({"codice": codice, "etichetta": etichetta, "voci": voci, "risale": codice in fr.DRILL})
    da = timezone.localdate() - timedelta(days=30)
    andamento = (FireboxReportRiga.objects.filter(giorno__gte=da, filtro="").values("vista")
                 .annotate(connessioni=Sum("connessioni")).order_by("vista"))
    return render(request, "security/firebox_report.html", {
        "attivo": fr.attivo(), "giorno": scelto, "giorni_letti": giorni_letti, "viste": viste,
        "andamento": {a["vista"]: a["connessioni"] for a in andamento}, "etichette": fr.VISTE,
        "ultima": _ultima_lettura("firebox_reports"), "can_edit": can_manage_security_config(request.user),
    })
