"""«Segnalazioni»: alert, ticket e incidenti in un elenco solo, dal più urgente.

È l'unico elenco (21/12/2026): Coda alert, Ticket e Avvisi di rete aprono questo con i loro filtri. Un alert che sta
in un ticket aperto non ha una riga sua: è dentro quella del ticket (``_fuori_dai_ticket``), così lo stesso problema
si vede una volta. Filtrando per «Alert» si vedono tutti, col numero del ticket. Righe e conteggi usano la stessa regola.

Sola lettura: non cambia nessun modello. Le pagine di dettaglio, l'anteprima laterale e le azioni
restano quelle di ogni tipo. Gli eventi non entrano nell'elenco (sono migliaia e per lo più «a posto»):
hanno la loro scheda.
"""
from __future__ import annotations

from django.urls import reverse
from django.utils import timezone

from django.db.models import Case, Exists, IntegerField, OuterRef, Q, Value, When

from security.models import SecurityAlert, SecurityIncident, SecurityRemediationTicket, Severity, Status

from .alert_lifecycle import ACTIVE_ALERT_STATUSES, DA_DECIDERE_ALERT_STATUSES
from .cases import ACTIVE_CASE_STATUSES
from .incidents import ACTIVE_STATUSES as ACTIVE_INCIDENT_STATUSES
from .incidents import next_open_deadline

KINDS = [("alert", "Alert"), ("ticket", "Ticket"), ("incident", "Incidenti")]
GRAVITA = [("critical", "Critico"), ("high", "Alto"), ("warning", "Attenzione"), ("medium", "Medio"), ("low", "Basso"), ("info", "Info")]
_RANK = {Severity.CRITICAL: 5, Severity.HIGH: 4, Severity.WARNING: 3, Severity.MEDIUM: 2, Severity.LOW: 1, Severity.INFO: 0}
PER_KIND_LIMIT = 300
UN_TIPO_LIMIT = 1500  # scegliendo solo Alert (o Ticket, o Incidenti) l'elenco è più lungo
STATI = ("aperte", "chiuse", "tutte")
ALERT_DENTRO = 12  # alert mostrati sotto la riga del ticket

# Filtri che hanno senso solo per un tipo: usarli mostra solo quel tipo.
FILTRI_ALERT = ("sorgente", "dal", "al", "chiusi_dal", "chiusi_al", "ambito", "fonte", "tema")
FILTRI_TICKET = ("assegnato", "origine")


def _rango():
    return Case(*[When(severity=k, then=Value(v)) for k, v in _RANK.items()], default=Value(0), output_field=IntegerField())


def _fuori_dai_ticket(qs):
    """Senza gli alert già dentro un ticket aperto di gravità almeno uguale (uno più grave del suo ticket resta in vista)."""
    ticket = SecurityRemediationTicket.objects.filter(status__in=ACTIVE_CASE_STATUSES).annotate(r=_rango()).filter(r__gte=OuterRef("rango"))
    return qs.annotate(rango=_rango()).exclude(
        Exists(ticket.filter(alert_id=OuterRef("pk"))) | Exists(ticket.filter(linked_alerts=OuterRef("pk"))))


def _filtri_alert(qs, extra: dict):
    from . import avvisi_rete

    if extra.get("ambito") == avvisi_rete.AMBITO:
        qs = avvisi_rete.filtra(qs, extra.get("fonte", ""))
    if extra.get("tema") == "cve":
        qs = qs.filter(event__event_type__in=("cve_impact_confirmed", "cve_programma"))
    if extra.get("sorgente"):
        qs = qs.filter(source_id=extra["sorgente"])
    for nome, lookup in (("dal", "created_at__date__gte"), ("al", "created_at__date__lte"),
                         ("chiusi_dal", "closed_at__date__gte"), ("chiusi_al", "closed_at__date__lte")):
        if extra.get(nome):
            qs = qs.filter(**{lookup: extra[nome]})
    return qs


def _filtri_ticket(qs, extra: dict):
    if extra.get("assegnato"):
        qs = qs.filter(assignee_id=extra["assegnato"])
    if extra.get("origine"):
        qs = qs.filter(origin=extra["origine"])
    return qs


def tipo_dei_filtri(tipo: str, extra: dict) -> str:
    """Il tipo mostrato: i filtri di un solo tipo lo scelgono da soli."""
    if any(extra.get(k) for k in FILTRI_ALERT):
        return "alert"
    return "ticket" if any(extra.get(k) for k in FILTRI_TICKET) else (tipo if tipo in dict(KINDS) else "")


def _gravita(severity) -> list[str]:
    valori = [severity] if isinstance(severity, str) else list(severity or [])
    return [v for v in valori if v in dict(GRAVITA)]


def _stato(stato: str) -> str:
    return stato if stato in STATI or stato in Status.values or stato in dict(SecurityIncident.STATUS_CHOICES) else "aperte"


def _filtra(qs, *, severity, q, campi_testo):
    if severity:
        qs = qs.filter(severity__in=severity)
    if q:
        cond = Q()
        for campo in campi_testo:
            cond |= Q(**{f"{campo}__icontains": q})
        qs = qs.filter(cond)
    return qs


GRAVI = (Severity.CRITICAL, Severity.HIGH)


def _per_stato(qs, stato, attivi):
    if stato == "aperte":
        return qs.filter(status__in=attivi)
    if stato == "chiuse":
        return qs.exclude(status__in=attivi)
    return qs if stato == "tutte" else qs.filter(status=stato)


ALERT_TESTO = ["title", "source__name", "event__asset__hostname"]
TICKET_TESTO = ["title", "cve", "affected_product", "source__name", "cve_ids"]


def _qs_alert(stato, severity, q, *, senza=False, extra=None, annida=False):
    qs = _filtra(_per_stato(SecurityAlert.objects.all(), stato, ACTIVE_ALERT_STATUSES), severity=severity, q=q, campi_testo=ALERT_TESTO)
    qs = _filtri_alert(qs, extra or {})
    if annida:
        qs = _fuori_dai_ticket(qs)
    return _senza_alert(qs) if senza else qs


def _qs_ticket(stato, severity, q, *, senza=False, extra=None):
    qs = _filtra(_per_stato(SecurityRemediationTicket.objects.all(), stato, ACTIVE_CASE_STATUSES), severity=severity, q=q, campi_testo=TICKET_TESTO)
    qs = _filtri_ticket(qs, extra or {})
    return _senza_ticket(qs) if senza else qs


def _limitato(qs, limite):
    return qs[:limite] if limite else qs.iterator(chunk_size=2000)


# «Senza responsabile»: nessuno se ne occupa. Una sola definizione per elenco e conteggi.
def _senza_alert(qs):
    return qs.filter(owner="")


def _senza_ticket(qs):
    return qs.filter(assignee__isnull=True)


def _senza_incident(qs):
    return qs.filter(owner__isnull=True)


def _alerts(stato, severity, q, gravi=False, limite=PER_KIND_LIMIT, senza=False, extra=None, annida=False):
    qs = _qs_alert(stato, severity, q, senza=senza, extra=extra, annida=annida).select_related("source", "event", "event__asset")
    if gravi:
        # «Solo urgenti»: il filtro va sul queryset, prima del limite, o un critico aggiornato tempo fa restava fuori
        # dalle prime 300 righe. Rimandati e silenziati non sono urgenti: qualcuno ha già deciso.
        qs = qs.filter(severity__in=GRAVI, status__in=DA_DECIDERE_ALERT_STATUSES)
    for a in _limitato(qs.order_by("-updated_at"), limite):
        yield {
            "kind": "alert", "kind_label": "Alert", "pk": a.pk, "title": a.title, "severity": a.severity, "status": a.status,
            "where": (a.event.asset.hostname if a.event_id and a.event.asset_id else "") or a.source.name,
            "since": a.created_at, "who": a.owner or "", "active": a.status in ACTIVE_ALERT_STATUSES, "boost": 0,
            "url": reverse("security:alert_detail", args=[a.pk]), "preview": reverse("security:preview", args=["alert", a.pk]),
        }


def _tickets(stato, severity, q, gravi=False, limite=PER_KIND_LIMIT, senza=False, extra=None):
    qs = _qs_ticket(stato, severity, q, senza=senza, extra=extra).select_related("source", "assignee")
    if gravi:
        qs = qs.filter(severity__in=GRAVI)
    for t in _limitato(qs.order_by("-updated_at"), limite):
        yield {
            "kind": "ticket", "kind_label": "Ticket", "pk": t.pk, "title": f"#{t.pk} · {t.title}", "severity": t.severity, "status": t.status,
            "where": t.affected_product or t.source.name,
            "since": t.first_seen_at, "who": t.assignee.get_username() if t.assignee_id else "", "active": t.status in ACTIVE_CASE_STATUSES, "boost": 0,
            "url": reverse("security:case_detail", args=[t.pk]), "preview": reverse("security:preview", args=["ticket", t.pk]),
        }


def _incidents(stato, severity, q, now, limite=PER_KIND_LIMIT, senza=False):
    qs = SecurityIncident.objects.select_related("owner")
    qs = _per_stato(qs, stato, ACTIVE_INCIDENT_STATUSES)
    qs = _filtra(qs, severity=severity, q=q, campi_testo=["title", "code", "description"])
    if senza:
        qs = _senza_incident(qs)
    for i in (qs.order_by("-detected_at")[:limite] if limite else qs.order_by("-detected_at")):
        active = i.status in ACTIVE_INCIDENT_STATUSES
        legale = i.is_significant or i.personal_data_breach
        # Il termine di legge vale anche a incidente chiuso (es. relazione finale
        # NIS2): stessa regola del riquadro «scadenze NIS2/GDPR».
        deadline = next_open_deadline(i, now) if legale else None
        # una notifica NIS2/GDPR scaduta o in scadenza passa davanti a tutto: ha un termine di legge
        boost = 3 if deadline and deadline["state"] in {"overdue", "due_soon"} else (1 if deadline else 0)
        yield {
            "kind": "incident", "kind_label": "Incidente", "pk": i.pk, "title": f"{i.code} · {i.title}" if i.code else i.title,
            "severity": i.severity, "status": i.status, "where": i.get_category_display(),
            "since": i.detected_at, "who": i.owner.get_username() if i.owner_id else "", "active": active, "boost": boost,
            "deadline": deadline,
            "url": reverse("security:incident_detail", args=[i.pk]), "preview": reverse("security:preview", args=["incident", i.pk]),
        }


def conteggi(stato="aperte", severity="", q="", senza=False, extra=None, annida=False):
    """Quante segnalazioni per tipo con lo stato, la gravità, la ricerca e gli altri filtri scelti.

    ``annida``: gli alert dentro un ticket aperto non contano a parte (le righe di «Aperte»). Con i filtri della pagina
    è il totale vero dietro ogni chip, anche quando l'elenco si ferma a ``PER_KIND_LIMIT`` righe per tipo.
    """
    stato, severity = _stato(stato), _gravita(severity)
    incident = _filtra(_per_stato(SecurityIncident.objects.all(), stato, ACTIVE_INCIDENT_STATUSES), severity=severity, q=q,
                       campi_testo=["title", "code", "description"])
    return {"alert": _qs_alert(stato, severity, q, senza=senza, extra=extra, annida=annida).count(),
            "ticket": _qs_ticket(stato, severity, q, senza=senza, extra=extra).count(),
            "incident": (_senza_incident(incident) if senza else incident).count()}


def per_gravita(tipo, stato="aperte", q="", extra=None) -> dict:
    """{gravità: quante righe} con tutti gli altri filtri: i numeri dei chip di gravità."""
    from django.db.models import Count

    tipo, stato, out = tipo_dei_filtri(tipo, extra or {}), _stato(stato), {}
    insiemi = []
    if tipo in ("", "alert"):
        insiemi.append(_qs_alert(stato, [], q, extra=extra, annida=not tipo and stato == "aperte"))
    if tipo in ("", "ticket"):
        insiemi.append(_qs_ticket(stato, [], q, extra=extra))
    if tipo in ("", "incident"):
        insiemi.append(_filtra(_per_stato(SecurityIncident.objects.all(), stato, ACTIVE_INCIDENT_STATUSES), severity=[], q=q,
                               campi_testo=["title", "code", "description"]))
    for qs in insiemi:
        for riga in qs.order_by().values("severity").annotate(n=Count("pk")):
            out[riga["severity"]] = out.get(riga["severity"], 0) + riga["n"]
    return out


def aperte() -> int:
    """Righe di «Aperte»: il numero di «segnalazioni aperte» dovunque compaia."""
    return sum(conteggi(annida=True).values())


def conta_in_scadenza(now=None) -> int:
    """Incidenti con una notifica di legge scaduta o in scadenza (stessa regola di ``elenco(scadenza=True)``)."""
    now = now or timezone.now()
    return sum(1 for riga in _incidents("tutte", "", "", now, limite=None) if riga["boost"] >= 3)


def conteggi_rapidi(now=None) -> dict:
    """I numeri dei chip rapidi di «Da gestire»: ognuno è il totale delle righe che il chip apre.

    ``aperte``, ``alert``, ``ticket``, ``incident`` e ``senza`` contano le segnalazioni aperte;
    ``urgenti`` e ``in_scadenza`` usano la stessa definizione dei filtri ``urgenti``/``scadenza``.
    """
    per_tipo = conteggi()
    senza = conteggi(senza=True, annida=True)
    return {
        "aperte": aperte(), "urgenti": conta_urgenti(now), "in_scadenza": conta_in_scadenza(now),
        "alert": per_tipo["alert"], "ticket": per_tipo["ticket"], "incident": per_tipo["incident"],
        "senza": sum(senza.values()),
    }


def conta_urgenti(now=None) -> int:
    """Quante segnalazioni urgenti (stessa definizione di ``elenco(urgenti=True)``), contate per intero:
    alert e ticket con COUNT, incidenti aperti uno per uno (sono pochi e servono i termini di legge)."""
    now = now or timezone.now()
    n = _fuori_dai_ticket(SecurityAlert.objects.filter(status__in=DA_DECIDERE_ALERT_STATUSES, severity__in=GRAVI)).count()
    n += SecurityRemediationTicket.objects.filter(status__in=ACTIVE_CASE_STATUSES, severity__in=GRAVI).count()
    for riga in _incidents("aperte", "", "", now, limite=None):
        n += 1 if _urgente(riga) else 0
    return n


def _urgente(riga):
    if riga["kind"] == "alert" and riga["status"] not in DA_DECIDERE_ALERT_STATUSES:
        return False
    return riga["active"] and (riga["severity"] in (Severity.CRITICAL, Severity.HIGH) or riga["boost"] >= 3)


def limite_righe(tipo) -> int:
    return UN_TIPO_LIMIT if tipo else PER_KIND_LIMIT


def elenco(*, tipo="", stato="aperte", severity="", q="", urgenti=False, scadenza=False, senza=False, now=None, tutte=False, extra=None):
    """Segnalazioni ordinate: prima le aperte, poi per urgenza (termine di legge, gravità), poi le più vecchie.

    ``urgenti``: solo le aperte critiche/alte o con una notifica di legge scaduta o in scadenza (stessa
    definizione del riquadro «segnalazioni urgenti» e del numero sul menu). ``scadenza``: solo gli
    incidenti con una notifica scaduta o in scadenza. ``senza``: solo quelle senza responsabile
    (alert senza «chi se ne occupa», ticket non assegnati, incidenti senza responsabile). ``tutte``: senza il taglio a ``PER_KIND_LIMIT``
    righe per tipo (lo «Scarica CSV»).
    """
    now = now or timezone.now()
    extra = extra or {}
    tipo, stato, severity = tipo_dei_filtri(tipo, extra), _stato(stato), _gravita(severity)
    limite = None if tutte else limite_righe(tipo)
    # Nell'elenco misto delle aperte l'alert sta dentro la riga del suo ticket; filtrando per tipo si vedono tutti.
    annida = not tipo and stato == "aperte"
    righe = []
    if tipo in ("", "alert") and not scadenza:
        righe += list(_alerts(stato, severity, q, gravi=urgenti, limite=limite, senza=senza, extra=extra, annida=annida))
    if tipo in ("", "ticket") and not scadenza:
        righe += list(_tickets(stato, severity, q, gravi=urgenti, limite=limite, senza=senza, extra=extra))
    if tipo in ("", "incident"):
        # «In scadenza» = termini di legge: anche gli incidenti già chiusi che li hanno ancora aperti.
        righe += list(_incidents("tutte" if scadenza else stato, severity, q, now, limite=limite, senza=senza))
    for r in righe:
        r["urgente"] = _urgente(r)
    if urgenti:
        righe = [r for r in righe if r["urgente"]]
    if scadenza:
        righe = [r for r in righe if r["boost"] >= 3]
    righe.sort(key=lambda r: (not r["active"], -r["boost"], -_RANK.get(r["severity"], 0), r["since"]))
    return righe


def completa(righe) -> list:
    """Per le righe della pagina: gli alert aperti dentro ogni ticket e il ticket aperto di ogni alert."""
    from security.services import triage_tempi

    ticket = {r["pk"]: r for r in righe if r["kind"] == "ticket"}
    alert = {r["pk"]: r for r in righe if r["kind"] == "alert"}
    legami = set()
    Legame = SecurityRemediationTicket.linked_alerts.through
    if ticket:
        legami |= set(SecurityRemediationTicket.objects.filter(pk__in=ticket, alert__isnull=False).values_list("pk", "alert_id"))
        legami |= set(Legame.objects.filter(securityremediationticket_id__in=ticket).values_list("securityremediationticket_id", "securityalert_id"))
        aperti = {}
        ids = sorted({a for _t, a in legami})
        for i in range(0, len(ids), 1000):
            aperti.update({a.pk: a for a in SecurityAlert.objects.filter(pk__in=ids[i:i + 1000], status__in=ACTIVE_ALERT_STATUSES)
                           .only("pk", "title", "severity", "status")})
        for pk, r in ticket.items():
            dentro = sorted((aperti[a] for t, a in legami if t == pk and a in aperti), key=lambda a: (-_RANK.get(a.severity, 0), -a.pk))
            r["n_alert"], r["alert"] = len(dentro), dentro[:ALERT_DENTRO]
    if alert:
        attivi = dict(SecurityRemediationTicket.objects.filter(status__in=ACTIVE_CASE_STATUSES, alert_id__in=alert).values_list("alert_id", "pk"))
        attivi.update(Legame.objects.filter(securityalert_id__in=alert, securityremediationticket__status__in=ACTIVE_CASE_STATUSES)
                      .values_list("securityalert_id", "securityremediationticket_id"))
        oggetti = list(SecurityAlert.objects.filter(pk__in=alert))
        triage_tempi.decora(oggetti)
        for a in oggetti:
            alert[a.pk]["ticket"] = attivi.get(a.pk)
            alert[a.pk]["in_ritardo"] = a.triage.get("non_presa") and a.triage.get("in_ritardo") and a.triage.get("target_ore")
    return righe
