"""Impostazioni avvisi, «Il mio lavoro», ricerca unica e scheda PC del SOC."""
import logging
from urllib.parse import quote, urlencode

from django.contrib import messages
from django.db.models import Q
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    SecuritySource,
    BackupJobRecord,
    SecurityAlert,
    SecurityAsset,
    SecurityIncident,
    SecurityNotificationChannel,
    SecurityNotificationLog,
    SecurityRemediationTicket,
    SecurityVulnerabilityFinding,
    SoftwareInstallation,
)
from .permissions import can_view_security_center
from .services import alert_estendi, soc_settings
from .services.configuration import can_configure_soc, can_manage_security_config
from .templatetags.security_i18n import ui_label

logger = logging.getLogger(__name__)


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


# --- Impostazioni ----------------------------------------------------------------------

def settings_page(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    can_edit = can_configure_soc(request)
    errors = []
    if request.method == "POST":
        if not can_edit:
            return _denied(request)
        values, errors = soc_settings.parse_post(request.POST)
        if not errors:
            changed = soc_settings.save(values, request.user)
            messages.success(request, f"Impostazioni salvate ({changed} modific{'a' if changed == 1 else 'he'})." if changed else "Nessuna modifica.")
            return redirect("security:soc_settings")
    from .services import proactive_alerts

    preview = {"incidenti": None, "backup": None, "report": None}
    try:
        preview["incidenti"] = len(proactive_alerts.incident_items())
        preview["backup"] = len(proactive_alerts.backup_items())
        preview["report"] = _next_report_date()
    except Exception:  # noqa: BLE001 - l'anteprima non deve impedire di salvare le impostazioni
        pass
    events = [proactive_alerts.EVENT_INCIDENT, proactive_alerts.EVENT_BACKUP, proactive_alerts.EVENT_REPORT]
    from .services import veeam_api, watchguard_api

    return render(request, "security/soc_settings.html", {
        "wg": watchguard_api.riepilogo(),
        "veeam_cred": veeam_api.riepilogo(),
        "sections": soc_settings.form_sections(),
        "channels": list(SecurityNotificationChannel.objects.order_by("name")),
        "can_edit": can_edit,
        "errors": errors,
        "preview": preview,
        "recent_logs": SecurityNotificationLog.objects.filter(event_kind__in=events).select_related("channel")[:12],
        "event_labels": {
            proactive_alerts.EVENT_INCIDENT: "Scadenza incidente",
            proactive_alerts.EVENT_BACKUP: "Backup PC",
            proactive_alerts.EVENT_REPORT: "Report periodico",
        },
    })


def _next_report_date():
    from datetime import timedelta

    today = timezone.localdate()
    if soc_settings.value("report.auto.frequenza") == "monthly":
        return (today.replace(day=28) + timedelta(days=4)).replace(day=1)
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


@require_POST
def settings_run_now(request):
    if not can_configure_soc(request):
        return _denied(request)
    from .services.proactive_alerts import run_scheduled_notifications

    result = run_scheduled_notifications()
    sent = sum(v for v in result.values() if isinstance(v, int))
    errors = [f"{k}: {v}" for k, v in result.items() if not isinstance(v, int)]
    if errors:
        messages.error(request, "Controllo eseguito con errori: " + "; ".join(errors))
    else:
        messages.success(request, f"Controllo eseguito: {sent} avvis{'o' if sent == 1 else 'i'} inviat{'o' if sent == 1 else 'i'} (quelli già mandati non ripartono).")
    return redirect("security:soc_settings")


# --- Da fare ---------------------------------------------------------------------------

def my_work(request):
    """Vecchio «Tutto ciò che è aperto»: ora è Segnalazioni › Da gestire con le aperte (stesso elenco, un posto solo)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    return redirect(reverse("security:segnalazioni") + "?stato=aperte")


# --- Segnalazioni ----------------------------------------------------------------------

SEGNALAZIONI_PER_PAGINA = 100
STATI_SEGNALAZIONI = (("aperte", "Da gestire"), ("chiuse", "Chiuse"), ("tutte", "Tutte"), ("acknowledged", "Prese in carico"),
                      ("in_progress", "In lavorazione"), ("snoozed", "Rimandate"), ("muted", "Silenziate"))


def _data(valore):
    from .views import _parse_date

    return _parse_date(valore)


def _filtri_segnalazioni(request) -> dict:
    """Filtri di un solo tipo, letti e puliti: quelli della vecchia Coda alert, degli Avvisi di rete e dei Ticket."""
    from .services import avvisi_rete

    g = request.GET
    ambito = g.get("ambito", "") if g.get("ambito") == avvisi_rete.AMBITO else ""
    return {
        "sorgente": int(g["sorgente"]) if g.get("sorgente", "").isdigit() else None,
        **{k: _data(g.get(k)) for k in ("dal", "al", "chiusi_dal", "chiusi_al")},
        "ambito": ambito, "fonte": g.get("fonte", "") if ambito and g.get("fonte") in avvisi_rete.FONTI else "",
        "tema": "cve" if g.get("tema") == "cve" else "",
        "assegnato": request.user.pk if g.get("assegnato") == "me" else None,
        "origine": g.get("origine", "") if g.get("origine") in ("auto", "manual") else "",
    }


def _casi_aperti():
    from .views import _open_cases

    return _open_cases()


def verso_segnalazioni(request, tipo="", **fissi):
    """Le vecchie liste (Coda alert, Ticket, Avvisi di rete) aprono l'elenco unico con gli stessi filtri."""
    g = request.GET
    stato = {"": "aperte", "active": "aperte", "all": "tutte", "inactive": "chiuse"}.get(g.get("status", ""), g.get("status", ""))
    params = {"tipo": tipo, "stato": stato if stato != "aperte" else "", "gravita": g.getlist("severity"), "q": g.get("q", ""),
              "sorgente": g.get("source", ""), "dal": g.get("dal") or g.get("date", ""), "al": g.get("al") or g.get("date", ""),
              "chiusi_dal": g.get("chiusi_dal", ""), "chiusi_al": g.get("chiusi_al", ""), "ambito": g.get("ambito", ""),
              "fonte": g.get("fonte", ""), "tema": "cve" if g.get("tipo") == "cve" else "",
              "assegnato": "me" if g.get("assignee") == "me" else "", "senza": "1" if g.get("assignee") == "none" else "",
              "origine": g.get("origin", ""), "formato": g.get("formato", ""), "page": g.get("page", ""), **fissi}
    return redirect(reverse("security:segnalazioni") + "?" + urlencode({k: v for k, v in params.items() if v}, doseq=True))


def segnalazioni(request):
    """Segnalazioni › Da gestire: alert, ticket e incidenti in un elenco solo, dal più urgente.

    I chip rapidi in alto sono scorciatoie: ognuno apre un filtro preciso e mostra il totale di quelle
    righe (``segnalazioni.conteggi_rapidi``). Stato, gravità e ricerca restano nel modulo sotto.
    """
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.core.paginator import Paginator

    from .services import segnalazioni as svc
    from .views_cases import _assignable_users

    extra = _filtri_segnalazioni(request)
    tipo = svc.tipo_dei_filtri(request.GET.get("tipo", ""), extra)
    stato = svc._stato(request.GET.get("stato", "aperte"))
    gravita = svc._gravita(request.GET.getlist("gravita"))
    q = request.GET.get("q", "").strip()[:100]
    urgenti = request.GET.get("urgenti") == "1"
    scadenza = request.GET.get("scadenza") == "1"
    senza = request.GET.get("senza") == "1"
    filtri = {"tipo": tipo, "stato": stato, "severity": gravita, "q": q, "urgenti": urgenti, "scadenza": scadenza, "senza": senza, "extra": extra}
    if request.GET.get("formato") == "csv":
        # Tutte le righe del filtro, anche oltre il taglio per tipo della pagina. Alert e ticket hanno le loro colonne.
        if tipo == "alert" and not (urgenti or scadenza):
            from .views import _alerts_csv

            return _alerts_csv(request, svc._qs_alert(stato, gravita, q, senza=senza, extra=extra)
                               .select_related("source", "event", "event__asset").order_by("-updated_at"))
        if tipo == "ticket" and not (urgenti or scadenza):
            from .views_cases import _tickets_csv

            return _tickets_csv(request, svc._qs_ticket(stato, gravita, q, senza=senza, extra=extra))
        return _segnalazioni_csv(request, svc.elenco(**filtri, tutte=True))
    righe = svc.elenco(**filtri)
    page = Paginator(righe, SEGNALAZIONI_PER_PAGINA).get_page(request.GET.get("page"))
    svc.completa(page.object_list)
    counts = svc.conteggi(stato=stato, severity=gravita, q=q, senza=senza, extra=extra, annida=not tipo and stato == "aperte")
    # Le righe si fermano a PER_KIND_LIMIT per tipo: la pagina lo dice invece di
    # mostrare «1200» sopra una lista di 300. I conteggi seguono stato, gravità e ricerca scelti.
    tipi_visibili = [tipo] if tipo else [k for k, _l in svc.KINDS]
    troncata = any(counts[k] > svc.limite_righe(tipo) for k in tipi_visibili) and not (urgenti or scadenza)

    def link(**cambi):
        params = {"tipo": tipo, "stato": stato if stato != "aperte" else "", "gravita": gravita, "q": q, "urgenti": "1" if urgenti else "",
                  "scadenza": "1" if scadenza else "", "senza": "1" if senza else "",
                  **{k: request.GET.get(k, "") for k in (*svc.FILTRI_ALERT, *svc.FILTRI_TICKET) if extra.get(k)}}
        params.update(cambi)
        return "?" + urlencode({k: v for k, v in params.items() if v}, doseq=True)

    per_gravita = svc.per_gravita(tipo, stato, q, extra)
    chips_gravita = [{"value": v, "label": l, "count": per_gravita.get(v, 0), "active": v in gravita,
                      "url": link(gravita=[g for g in gravita if g != v] if v in gravita else [*gravita, v])} for v, l in svc.GRAVITA]
    rapidi = svc.conteggi_rapidi()
    semplice = stato == "aperte" and not (gravita or q or any(extra.values()))
    preset = ("urgenti" if urgenti and not (tipo or scadenza or senza) else "in_scadenza" if scadenza and not (tipo or urgenti or senza)
              else "senza" if senza and not (tipo or urgenti or scadenza) else tipo if tipo and not (urgenti or scadenza or senza)
              else "aperte" if not (tipo or urgenti or scadenza or senza) else "")
    chips_rapidi = [
        {"value": valore, "label": etichetta, "count": rapidi[valore], "url": "?" + urlencode(parametri) if parametri else "?",
         "active": semplice and preset == valore, "tono": tono, "title": titolo}
        for valore, etichetta, parametri, tono, titolo in (
            ("aperte", "Aperte", {}, "", "Alert, ticket e incidenti ancora aperti"),
            ("urgenti", "Urgenti", {"urgenti": "1"}, "critical",
             "Critiche o alte, o con una notifica NIS2/GDPR scaduta o in scadenza: lo stesso numero del riquadro e del menu"),
            ("in_scadenza", "In scadenza", {"scadenza": "1"}, "critical", "Incidenti con una notifica di legge scaduta o in scadenza"),
            ("alert", "Alert", {"tipo": "alert"}, "", "Solo gli alert aperti"),
            ("ticket", "Ticket", {"tipo": "ticket"}, "", "Solo i ticket aperti"),
            ("incident", "Incidenti", {"tipo": "incident"}, "", "Solo gli incidenti aperti"),
            ("senza", "Senza responsabile", {"senza": "1"}, "", "Aperte e non assegnate a nessuno"),
        )
    ]
    return render(request, "security/segnalazioni.html", {
        "page": page, "righe_totali": len(righe), "tipo": tipo, "stato": stato, "gravita": gravita, "q": q,
        "urgenti": urgenti, "scadenza": scadenza, "senza": senza, "n_urgenti": rapidi["urgenti"],
        "troncata": troncata, "limite_per_tipo": svc.limite_righe(tipo), "totale_filtri": sum(counts[k] for k in tipi_visibili),
        "counts": counts, "chips_rapidi": chips_rapidi,
        "filtro_extra": bool(gravita or q or stato != "aperte" or any(extra.values())),
        "extra": {k: request.GET.get(k, "") for k in (*svc.FILTRI_ALERT, *svc.FILTRI_TICKET) if extra.get(k)},
        "altri_aperti": bool(any(extra.values())), "chips_gravita": chips_gravita,
        "sorgenti": SecuritySource.objects.order_by("name"), "casi_aperti": _casi_aperti(), "utenti": _assignable_users(),
        "chips_stato": [{"value": v, "label": l, "active": stato == v} for v, l in STATI_SEGNALAZIONI]
                       + ([] if stato in dict(STATI_SEGNALAZIONI) else [{"value": stato, "label": ui_label(stato), "active": True}]),
        "ticket_stati": _stati_ticket_bulk(), "estendi_candidati": alert_estendi.CANDIDATI, "incident_stati": SecurityIncident.STATUS_CHOICES,
        "pagina_prec": link(page=page.previous_page_number()) if page.has_previous() else "",
        "pagina_succ": link(page=page.next_page_number()) if page.has_next() else "",
    })


def _segnalazioni_csv(request, righe):
    from .services import esporta_csv
    from .services import segnalazioni as svc

    def stato(r):
        if r["kind"] == "incident":
            return dict(SecurityIncident.STATUS_CHOICES).get(r["status"], r["status"])
        return esporta_csv.etichetta(r["status"])

    return esporta_csv.risposta(
        request, "segnalazioni",
        ["Tipo", "N.", "Titolo", "Gravità", "Stato", "Urgente", "Dove", "Dal", "Chi", "Prossima notifica di legge", "Scade il"],
        ([r["kind_label"], r["pk"], r["title"], esporta_csv.etichetta(r["severity"]), stato(r), esporta_csv.si_no(r["urgente"]),
          r["where"], esporta_csv.data_ora(r["since"]), r["who"],
          r["deadline"]["label"] if r.get("deadline") else "", esporta_csv.data_ora(r["deadline"]["due_at"]) if r.get("deadline") else ""]
         for r in righe),
        azione="soc_segnalazioni_export", filtri=esporta_csv.filtri_get(request, "tipo", "stato", "gravita", "q", "urgenti", "scadenza", "senza", *svc.FILTRI_ALERT, *svc.FILTRI_TICKET),
    )


def _stati_ticket_bulk():
    from .templatetags.security_i18n import ui_label

    return [(v, ui_label(v)) for v in ("in_progress", "resolved", "closed", "false_positive")]


# --- Copertura dei PC ----------------------------------------------------------------------

def pc_copertura(request):
    """Dispositivi: una riga per PC o server con fonti, backup, CVE e asset del registro collegato."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import pc_copertura as svc

    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        from .services.asset_signals import link, suggest_hub_asset
        from .views_soc import _assets_post

        if not can_manage:
            messages.error(request, "Serve il permesso di configurazione del Security Center.")
        elif request.POST.get("action") == "windows_lavoro":
            from .services import windows_lavoro

            try:
                caso = windows_lavoro.apri_lavoro(request.user)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect(request.get_full_path())
            messages.success(request, "Piano di aggiornamento aperto: le attività dei PC si spuntano da sole quando passano a una release supportata.")
            return redirect("security:case_detail", pk=caso.pk)
        elif request.POST.get("action") == "confirm_selected":
            # «Collega gli asset proposti» sui PC spuntati: la stessa proposta e lo stesso collegamento di «Conferma» della riga.
            scelti = {n.strip().casefold() for n in request.POST.getlist("devices") if n.strip()}
            fatti = 0
            for r in svc.righe():
                if r["nome"].casefold() in scelti and r["soc_da_collegare"] and r["proposta"]:
                    link(r["soc_da_collegare"], r["proposta"], actor=request.user, request=request)
                    fatti += 1
            if fatti:
                messages.success(request, f"{fatti} dispositiv{'o collegato' if fatti == 1 else 'i collegati'} all'asset proposto.")
            if len(scelti) > fatti:
                messages.warning(request, f"{len(scelti) - fatti} dei selezionati senza una proposta di collegamento: lasciati com'erano.")
        else:
            _assets_post(request, link, suggest_hub_asset)
        return redirect(request.get_full_path())

    rows = svc.righe()
    codice = request.GET.get("f", "tutti")
    codice = codice if codice in dict(svc.FILTRI + svc.FILTRI_LINK) else "tutti"
    q = request.GET.get("q", "").strip()[:100]
    visibili = svc.filtra(rows, codice)
    if q:
        needle = q.casefold()
        visibili = [r for r in visibili if needle in r["nome"].casefold() or (r["intune"] and needle in (r["intune"].utente_nome or "").casefold())
                    or (r["rete"] and needle in (r["rete"].ip, r["rete"].mac))]
    if request.GET.get("formato") == "csv":
        return _pc_csv(request, visibili, codice, q)
    counts = svc.conteggi(rows)
    from .services import alert_doppioni, windows_lavoro

    bloccati = alert_doppioni.dispositivi_bloccati_per_pc(30)
    from .services import sostituzione_pc

    return render(request, "security/pc_copertura.html", {
        "sostituzioni": sostituzione_pc.da_decidere(),
        "rinomine_da_verificare": _rinomine_da_verificare(),
        "bloccati": bloccati, "bloccati_totale": sum(b["blocchi"] for b in bloccati),
        "bloccati_aperto": request.GET.get("vista") == "bloccati",
        "rows": visibili, "totale": len(rows), "q": q, "codice": codice, "can_manage": can_manage,
        "windows_da_aggiornare": counts["sistema_fuori"] + counts["sistema_in_scadenza"],
        "windows_fuori": counts["sistema_fuori"], "windows_in_scadenza": counts["sistema_in_scadenza"],
        "windows_lavoro": windows_lavoro.riepilogo(),
        "filtri": [{"code": c, "label": label, "count": counts[c], "active": c == codice} for c, label in svc.FILTRI],
        "intune_totale": sum(1 for r in rows if r["intune"]),
        "collegati": len(svc.filtra(rows, "collegati")),
        "n_proposte": sum(1 for r in rows if r["proposta"]),
    })


def _rinomine_da_verificare() -> list:
    from .services import identita_pc

    try:
        return identita_pc.da_verificare()
    except Exception:  # noqa: BLE001
        logger.exception("Rinomine da verificare non lette")
        return []


def _pc_csv(request, righe, codice, q):
    """I dispositivi del filtro e della ricerca, con le stesse colonne della pagina."""
    from .services import esporta_csv

    def sistema(r):
        s = r.get("sistema")
        if not s:
            return ""
        return s["nome"] + (" · fuori supporto" if s["fuori"] else (" · in scadenza" if s["in_scadenza"] else ""))

    def stato_intune(r):
        if r["problemi"]:
            return ", ".join(r["problemi"])
        if r["intune"]:
            return "Conforme" if r["intune"].conformita == "compliant" else "Nessun problema"
        return ""

    def asset(r):
        if r["asset"]:
            return r["asset"].asset_tag
        return f"Proposto: {r['proposta'].asset_tag}" if r["proposta"] else ""

    return esporta_csv.risposta(
        request, "dispositivi",
        ["Dispositivo", "Utente", "Produttore e modello", "Indirizzo IP", "Sistema", "Fine aggiornamenti", "Intune", "WatchGuard",
         "Defender", "Backup", "Ultimo backup", "CVE", "CVE gravi", "CVE sfruttate (KEV)", "Stato Intune", "Asset del registro", "AD", "Nome precedente"],
        ([r["nome"], r["intune"].utente_nome if r["intune"] else "",
          f"{r['intune'].produttore} {r['intune'].modello}".strip() if r["intune"] else "",
          r["rete"].ip if r["rete"] else "", sistema(r), esporta_csv.data(r["sistema"]["fine"]) if r.get("sistema") else "",
          esporta_csv.si_no(r["intune"]),
          esporta_csv.si_no(r["watchguard"]) if r["watchguard"] or not r.get("wg_senza_agente") else "senza agente",
          esporta_csv.si_no(r["defender"]),
          r["backup"]["last_label"] if r["backup"] else "nessuno", esporta_csv.data_ora(r["backup"]["last_at"]) if r["backup"] else "",
          r["cve"]["cves"] if r["cve"] else 0, r["cve"]["gravi"] if r["cve"] else 0, r["cve"]["kev"] if r["cve"] else 0,
          stato_intune(r), asset(r), esporta_csv.si_no(r.get("ad")),
          r["era"]["vecchio_display"] if r.get("era") else ""] for r in righe),
        azione="soc_dispositivi_export", filtri={"f": codice, "q": q},
    )


# --- Ricerca ---------------------------------------------------------------------------

SEARCH_LIMIT = 8


def search(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    query = request.GET.get("q", "").strip()[:100]
    groups = []
    if len(query) >= 2:
        groups = [
            ("Incidenti", [
                {"title": f"{i.code} · {i.title}", "meta": f"{i.get_status_display()} · rilevato {timezone.localtime(i.detected_at):%d/%m/%Y}", "url": f"/soc/incidenti/{i.pk}/"}
                for i in SecurityIncident.objects.filter(Q(code__icontains=query) | Q(title__icontains=query) | Q(csirt_reference__icontains=query)).order_by("-detected_at")[:SEARCH_LIMIT]
            ]),
            ("Ticket", [
                {"title": f"#{t.pk} · {t.title}", "meta": f"{ui_label(t.status)} · {t.source.name}", "url": f"/soc/tickets/{t.pk}/"}
                for t in SecurityRemediationTicket.objects.filter(Q(title__icontains=query) | Q(cve__icontains=query) | Q(affected_product__icontains=query)).select_related("source").order_by("-updated_at")[:SEARCH_LIMIT]
            ]),
            ("Alert", [
                {"title": a.title, "meta": f"{ui_label(a.severity)} · {ui_label(a.status)} · {timezone.localtime(a.created_at):%d/%m/%Y}", "url": f"/soc/alerts/{a.pk}/"}
                for a in SecurityAlert.objects.filter(title__icontains=query).order_by("-updated_at")[:SEARCH_LIMIT]
            ]),
            ("PC e server", [
                {"title": name, "meta": "scheda del dispositivo", "url": f"/soc/pc/?nome={quote(name)}"}
                for name in _device_names(query)
            ] + _pc_per_identificativo(query)),
            ("Persone", _persone(query)),
            ("Gruppi mail", _gruppi_m365(query)),
            ("Programmi installati", _programmi(query)),
            ("Vulnerabilità", [
                {"title": f"{f.cve} · {f.affected_product}", "meta": f"CVSS {f.cvss:.1f} · {f.exposed_devices} dispositivi".replace(".", ","), "url": f"/soc/segnalazioni/?tipo=ticket&stato=tutte&q={quote(f.cve)}"}
                for f in SecurityVulnerabilityFinding.objects.filter(Q(cve__icontains=query) | Q(affected_product__icontains=query)).order_by("-last_seen_at")[:SEARCH_LIMIT]
            ]),
        ]
        groups = [(label, rows) for label, rows in groups if rows]
    return render(request, "security/search.html", {"query": query, "groups": groups, "too_short": 0 < len(query) < 2})


def _persone(query):
    """Account Microsoft 365 (SOC › Persone) per nome, account, mail, reparto o persona dell'anagrafica."""
    from .models import UtenteM365

    righe = UtenteM365.objects.filter(
        Q(nome__icontains=query) | Q(upn__icontains=query) | Q(email__icontains=query) | Q(anagrafica_nome__icontains=query)
        | Q(reparto__icontains=query) | Q(ad_sam__iexact=query)).order_by("-presente", "nome")[:SEARCH_LIMIT]
    return [{"title": u.nome or u.upn, "meta": " · ".join(x for x in (u.upn, u.reparto, "" if u.abilitato else "disabilitato") if x),
             "url": reverse("security:persona_utente", args=[u.pk])} for u in righe]


def _gruppi_m365(query):
    from .models import GruppoM365

    righe = GruppoM365.objects.filter(Q(nome__icontains=query) | Q(email__icontains=query)).order_by("-presente", "nome")[:SEARCH_LIMIT]
    return [{"title": g.nome, "meta": " · ".join(x for x in (g.email, g.get_tipo_display(), f"{g.membri_n} membri") if x),
             "url": reverse("security:persona_gruppo", args=[g.pk])} for g in righe]


def _programmi(query):
    """Programmi installati il cui nome o produttore contiene il testo: portano a Dispositivi › Software filtrato."""
    from django.db.models import Count

    righe = (SoftwareInstallation.objects.filter(still_detected=True).filter(Q(product_raw__icontains=query) | Q(vendor_raw__icontains=query))
             .exclude(source_kind="snmp_firmware").values("product_raw").annotate(pc=Count("host", distinct=True)).order_by("-pc")[:SEARCH_LIMIT])
    return [{"title": r["product_raw"], "meta": f"installato su {r['pc']} PC", "url": f"{reverse('security:software_soc')}?q={quote(r['product_raw'][:60])}"}
            for r in righe]


def _pc_per_identificativo(query):
    """PC trovati per indirizzo IP, MAC o seriale (DHCP/DNS, Intune, WatchGuard)."""
    from assets.models import DispositivoIntune, IndirizzoRete

    from .models import WatchGuardDispositivo

    trovati = {}

    def aggiungi(nome, come):
        nome = (nome or "").split(".")[0].upper()
        if nome:
            trovati.setdefault(nome, come)

    compatto = query.replace("-", ":").lower()
    for r in IndirizzoRete.objects.filter(Q(ip__startswith=query) | Q(mac__icontains=compatto)).exclude(nome_dhcp="")[:SEARCH_LIMIT]:
        aggiungi(r.nome_dhcp, f"IP {r.ip}" + (f" · MAC {r.mac}" if r.mac else ""))
    for d in DispositivoIntune.objects.filter(presente=True).filter(
            Q(seriale__iexact=query) | Q(mac_ethernet__icontains=compatto) | Q(mac_wifi__icontains=compatto))[:SEARCH_LIMIT]:
        aggiungi(d.nome, f"seriale {d.seriale}" if d.seriale.lower() == query.lower() else "MAC da Intune")
    for w in WatchGuardDispositivo.objects.filter(presente=True, ip__startswith=query)[:SEARCH_LIMIT]:
        aggiungi(w.host_display or w.host, f"IP {w.ip} (WatchGuard)")
    return [{"title": nome, "meta": come, "url": f"/soc/pc/?nome={quote(nome)}"} for nome, come in list(trovati.items())[:SEARCH_LIMIT]]


def _device_names(query):
    """Nomi dei PC: dispositivi SOC e PC citati nei backup degli ultimi 90 giorni."""
    from datetime import timedelta

    from .services.backup_center import device_runs

    names = {h.casefold(): h for h in SecurityAsset.objects.filter(hostname__icontains=query).values_list("hostname", flat=True)[:50]}
    since = timezone.now() - timedelta(days=90)
    needle = query.casefold()
    for record in BackupJobRecord.objects.filter(created_at__gte=since).only("payload", "status", "job_name", "completed_at", "started_at", "created_at")[:3000]:
        for run in device_runs(record):
            if needle in run["device"].casefold():
                names.setdefault(run["device"].casefold(), run["device"])
        if len(names) >= SEARCH_LIMIT * 2:
            break
    return sorted(names.values(), key=str.casefold)[:SEARCH_LIMIT]


# --- Scheda PC -------------------------------------------------------------------------

def pc_detail(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services.pc_overview import pc_scheda

    name = request.GET.get("nome", "").strip()
    if not name:
        raise Http404("Dispositivo non indicato.")
    data = pc_scheda(name)
    if data is None:
        raise Http404("Nessun dato SOC per questo dispositivo.")
    from .permissions import can_view_registro_accessi

    registro = None
    if can_view_registro_accessi(request):
        from registro_log import schede
        from registro_log.permessi import puo_configurare

        registro = schede.per_host(data["name"])
        if registro and puo_configurare(request.user):
            registro["url"]["indagine"] = schede.url_indagine(host=data["name"])
        schede.registra_consultazione(request, "pc", data["name"])
    ticket_hub_pc = []
    if data.get("hub_asset") is not None:
        ticket_hub_pc = list(data["hub_asset"].tickets.select_related("delegato_fornitore").order_by("-created_at")[:8])
    return render(request, "security/pc_detail.html", {"pc": data, "registro": registro, "ticket_hub_pc": ticket_hub_pc,
                                                       "can_assegnare": _puo_assegnare_asset(request, data.get("hub_asset")),
                                                       **_contesto_sostituzione(request, data["name"]),
                                                       **_contesto_nomi(request, data["name"])})


def _contesto_nomi(request, nome_pc: str) -> dict:
    """Scheda PC: «Nomi precedenti» e rinomine dall'hardware da confermare."""
    from .services import identita_pc

    try:
        return {"nomi_precedenti": identita_pc.nomi_precedenti(nome_pc),
                "rinomine_da_verificare": identita_pc.da_verificare(nome_pc),
                "rinomina_puo": can_manage_security_config(request.user)}
    except Exception:  # noqa: BLE001 - un di più: la scheda si apre lo stesso
        logger.exception("Nomi precedenti non letti per %s", nome_pc)
        return {}


@require_POST
def pc_rinomina(request):
    """«Conferma rinomina» / «È un altro PC» per una rinomina riconosciuta solo dai MAC, con audit."""
    from .models import RinominaPc
    from .services import identita_pc

    if not can_manage_security_config(request.user):
        return _denied(request)
    r = RinominaPc.objects.filter(pk=request.POST.get("id") or 0).first() if str(request.POST.get("id", "")).isdigit() else None
    if r is None:
        raise Http404("Rinomina non trovata.")
    torna = redirect(f"{reverse('security:pc_detail')}?nome={quote(r.nuovo_display or r.nuovo)}")
    if r.stato != RinominaPc.DA_VERIFICARE:
        messages.info(request, "Questa rinomina è già stata decisa.")
        return torna
    conferma = request.POST.get("azione") == "conferma"
    identita_pc.decidi(r, conferma=conferma, utente=request.user.get_username())
    from core.audit import log_action

    try:
        log_action(request, "soc_pc_rinomina_confermata" if conferma else "soc_pc_rinomina_scartata", "security",
                   {"vecchio": r.vecchio_display, "nuovo": r.nuovo_display, "motivo": r.motivo}, oggetto=r)
    except Exception:  # noqa: BLE001
        pass
    if conferma:
        messages.success(request, f"«{r.vecchio_display}» ora è «{r.nuovo_display}»: nome passato a dispositivo SOC, impronta e asset collegato.")
    else:
        messages.success(request, f"«{r.vecchio_display}» e «{r.nuovo_display}» restano due PC diversi. Non verrà riproposto.")
    return torna


def _puo_assegnare_asset(request, asset) -> bool:
    """Cambiare l'assegnatario dell'asset dalla scheda PC: chi configura il SOC e può aprire la modifica dell'asset."""
    if asset is None or not can_manage_security_config(request.user):
        return False
    from django.urls import reverse

    from core.middleware import acl_allows_path

    return bool(acl_allows_path(reverse("assets:asset_edit", args=[asset.pk]), django_user=request.user,
                                legacy_user=getattr(request, "legacy_user", None), request=request))


@require_POST
def pc_assegna_utente(request):
    """«Assegna l'asset a … (come in Intune)»: scrive la persona come assegnatario dell'asset, con audit."""
    from assets.models import Asset
    from core.legacy_models import AnagraficaDipendente

    asset = Asset.objects.filter(pk=request.POST.get("asset_id") or 0).first() if str(request.POST.get("asset_id", "")).isdigit() else None
    nome_pc = request.POST.get("nome", "").strip()[:200]
    if not _puo_assegnare_asset(request, asset):
        return _denied(request)
    persona = AnagraficaDipendente.objects.filter(pk=request.POST.get("anagrafica_id") or 0).first()         if str(request.POST.get("anagrafica_id", "")).isdigit() else None
    if persona is None:
        messages.error(request, "Persona non trovata.")
        return redirect(f"{reverse('security:pc_detail')}?nome={quote(nome_pc)}")
    from .services.sostituzione_pc import assegna_a_persona

    prima = asset.assignment_to
    assegna_a_persona(asset, persona)
    from core.audit import log_action

    try:
        log_action(request, "soc_pc_assegnatario", "security", {"pc": nome_pc, "asset": asset.asset_tag, "prima": prima,
                                                                "dopo": asset.assignment_to}, oggetto=asset)
    except Exception:  # noqa: BLE001
        pass
    messages.success(request, f"Asset #{asset.asset_tag} assegnato a {asset.assignment_to}.")
    return redirect(f"{reverse('security:pc_detail')}?nome={quote(nome_pc)}")


def _contesto_sostituzione(request, nome_pc: str) -> dict:
    """Riquadro «Sembra un PC sostituito» della scheda PC: proposta o ultima conferma, e chi può decidere."""
    from .services import sostituzione_pc as svc

    try:
        s = svc.per_pc(nome_pc)
    except Exception:  # noqa: BLE001 - un di più: la scheda si apre lo stesso
        logger.exception("Sostituzione PC non letta per %s", nome_pc)
        return {}
    if s is None:
        return {}
    ctx = {"sost": s, "sost_esito": svc.esito_leggibile(s.esito)}
    if s.stato == s.PROPOSTA:
        ctx["sost_puo"] = _puo_assegnare_asset(request, s.asset_vecchio) if s.asset_vecchio_id else can_manage_security_config(request.user)
        ctx["sost_asset_seriale"] = svc.asset_col_seriale(s.seriale_nuovo)
        if ctx["sost_asset_seriale"] is not None and ctx["sost_asset_seriale"].pk == s.asset_vecchio_id:
            ctx["sost_asset_seriale"] = None
        ctx["sost_collegate"] = [{"p": c, "specchio": svc.e_specchio(s, c, ctx["sost_asset_seriale"])}
                                 for c in svc.collegate(s, ctx["sost_asset_seriale"], s.asset_vecchio)]
        ctx["sost_persona"] = svc.persona_intune(s)
        ctx["sost_tipo"], ctx["sost_tipo_motivo"] = svc.tipo_proposto(s)
        # «Dato certo di Intune: …» / «Stima: …» → etichetta a parte e testo senza il prefisso.
        motivo = ctx["sost_tipo_motivo"]
        ctx["sost_tipo_certo"] = motivo.startswith("Dato certo")
        prefisso, _, resto = motivo.partition(":")
        etichettato = motivo.startswith(("Dato certo", "Stima")) and resto
        ctx["sost_tipo_etichetta"] = prefisso if etichettato else ("Dato certo" if ctx["sost_tipo_certo"] else "Stima")
        ctx["sost_tipo_motivo_testo"] = resto.strip() if etichettato else motivo
    elif s.da_reinizializzare:
        ctx["sost_avviso_intune"] = svc.intune_non_reinstallato(s)
    try:
        from .services.ciclo_vita_pc import controllo_ingresso

        ingresso = controllo_ingresso(s.host_display or s.host)
        if s.stato == s.PROPOSTA:
            # Finché non è confermata il PC è ancora sull'asset del vecchio: il controllo dell'asset non vale.
            ingresso = [v for v in ingresso if v["codice"] != "asset"]
        ctx["sost_ingresso"] = ingresso
    except Exception:  # noqa: BLE001 - un di più del riquadro
        logger.exception("Dotazione minima non letta per %s", nome_pc)
    return ctx


@require_POST
def pc_sostituzione(request):
    """Conferma o scarta una sostituzione di PC (stesso nome, macchina nuova), con audit."""
    from datetime import date

    from assets.models import Asset

    from .models import SostituzionePc
    from .services import sostituzione_pc as svc

    s = SostituzionePc.objects.filter(pk=request.POST.get("id") or 0).select_related("asset_vecchio").first()         if str(request.POST.get("id", "")).isdigit() else None
    if s is None:
        raise Http404("Proposta non trovata.")
    torna = redirect(f"{reverse('security:pc_detail')}?nome={quote(s.host_display or s.host)}")
    puo = _puo_assegnare_asset(request, s.asset_vecchio) if s.asset_vecchio_id else can_manage_security_config(request.user)
    if not puo:
        return _denied(request)
    if s.stato != SostituzionePc.PROPOSTA:
        messages.info(request, "Questa sostituzione è già stata decisa.")
        return torna
    utente = request.user.get_username()
    from core.audit import log_action

    if request.POST.get("azione") == "scarta":
        svc.scarta(s, utente=utente)
        try:
            log_action(request, "soc_pc_sostituzione_scartata", "security", {"pc": s.host, "asset": getattr(s.asset_vecchio, "asset_tag", "")},
                       oggetto=s)
        except Exception:  # noqa: BLE001
            pass
        messages.success(request, f"«{s.host_display or s.host}»: segnato come lo stesso PC. Non verrà riproposto per questo seriale o MAC.")
        return torna
    scelta_nuovo = request.POST.get("nuovo", svc.NUOVO_NESSUNO)
    esistente = None
    if scelta_nuovo == svc.NUOVO_ESISTENTE:
        esistente = Asset.objects.filter(pk=request.POST.get("asset_nuovo_id") or 0).first()             if str(request.POST.get("asset_nuovo_id", "")).isdigit() else None
        if esistente is None:
            messages.error(request, "Asset del PC nuovo non trovato.")
            return torna
        if not _puo_assegnare_asset(request, esistente):
            messages.error(request, f"Per usare l'asset #{esistente.asset_tag} serve il permesso di modificarlo.")
            return torna
    elif scelta_nuovo == svc.NUOVO_CREA and not acl_allows_path_for(request, reverse("assets:asset_create")):
        messages.error(request, "Per creare l'asset del PC nuovo serve il permesso di creazione degli asset.")
        return torna
    try:
        dal = date.fromisoformat(request.POST.get("dal", "")) if request.POST.get("dal") else None
    except ValueError:
        messages.error(request, "La data di sostituzione non è valida.")
        return torna
    if dal is not None and dal > timezone.localdate():
        messages.error(request, "La data di sostituzione non può essere nel futuro.")
        return torna
    tipo = request.POST.get("tipo", "")
    reinizializzato_il = None
    if tipo == SostituzionePc.TIPO_RIASSEGNATO and request.POST.get("reinizializzato_il"):
        try:
            reinizializzato_il = date.fromisoformat(request.POST["reinizializzato_il"])
        except ValueError:
            messages.error(request, "La data di reinizializzazione non è valida.")
            return torna
        if reinizializzato_il > timezone.localdate():
            messages.error(request, "La data di reinizializzazione non può essere nel futuro.")
            return torna
    persona = None
    if scelta_nuovo != svc.NUOVO_NESSUNO and str(request.POST.get("assegna_a", "")).isdigit():
        from core.legacy_models import AnagraficaDipendente

        proposta = svc.persona_intune(s)
        # solo la persona che Intune indica per il PC nuovo: il modulo non sceglie assegnatari arbitrari
        if proposta is not None and proposta[0] == int(request.POST["assegna_a"]):
            persona = AnagraficaDipendente.objects.filter(pk=proposta[0]).first()
    try:
        esito = svc.conferma(s, scelta_nuovo=scelta_nuovo, asset_esistente=esistente,
                             scelta_vecchio=request.POST.get("vecchio", svc.VECCHIO_LASCIA), dal=dal, utente=utente,
                             nome_nuovo=request.POST.get("nome_nuovo", ""), nome_vecchio=request.POST.get("nome_vecchio", ""),
                             persona=persona, tipo=tipo, destino_vecchio=request.POST.get("destino_vecchio", ""),
                             disco_da_cancellare=bool(request.POST.get("disco_da_cancellare")), reinizializzato_il=reinizializzato_il)
    except ValueError as exc:
        messages.error(request, str(exc))
        return torna
    try:
        log_action(request, "soc_pc_sostituzione_confermata", "security",
                   {"pc": s.host, "asset_vecchio": getattr(s.asset_vecchio, "asset_tag", ""),
                    "asset_nuovo": getattr(s.asset_nuovo, "asset_tag", ""), "dal": str(s.sostituito_il), "tipo": s.tipo,
                    "reinizializzato_il": str(s.reinizializzato_il or ""), "esito": esito}, oggetto=s)
    except Exception:  # noqa: BLE001 - l'esito resta comunque sulla proposta
        logger.exception("Audit della sostituzione PC %s non scritto", s.host)
    messages.success(request, f"Sostituzione di «{s.host_display or s.host}» confermata: "
                              + ", ".join(f"{k.lower()} {v}" for k, v in svc.esito_leggibile(esito)) + ".")
    return torna


def acl_allows_path_for(request, path: str) -> bool:
    from core.middleware import acl_allows_path

    return bool(acl_allows_path(path, django_user=request.user, legacy_user=getattr(request, "legacy_user", None), request=request))


FILTRI_SOFTWARE = [
    ("", "Tutti"), ("cve", "Con CVE"), ("non_controllato", "CVE non controllate"), ("nuovi", "Nuovi"),
    ("da_classificare", "Da classificare"), ("non_autorizzato", "Non autorizzati"), ("da_rimuovere", "Da rimuovere"),
    ("vecchi", "Versioni vecchie"), ("senza_licenza", "A pagamento senza licenza"),
]


CACHE_SOFTWARE = "security:software_soc:righe:v1"


def software_soc(request):
    """Software: ogni programma installato sui PC, con ricerca. Stesse righe e numeri del catalogo di Asset
    (``assets.views_software.catalog_rows``); il clic su una riga apre i PC che lo hanno nel pannello laterale."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.core.cache import cache

    from assets import views_software

    # Il catalogo si ricalcola al più ogni 5 minuti (è pesante); «Unisci» e «Annulla» lo rinfrescano subito.
    tutte = cache.get(CACHE_SOFTWARE)
    if tutte is None:
        tutte = views_software.catalog_rows(with_cve=True)
        cache.set(CACHE_SOFTWARE, tutte, 300)
    codice = request.GET.get("f", "") if request.GET.get("f", "") in {c for c, _l in FILTRI_SOFTWARE} else ""
    q = (request.GET.get("q") or "").strip()[:100]
    righe = views_software._filter(tutte, codice, q)
    filtri = [{"codice": c, "label": label, "n": len(views_software._filter(tutte, c, "")), "attivo": c == codice}
              for c, label in FILTRI_SOFTWARE]
    catalogo_url = _url_se_permesso(request, reverse("assets:software_catalog"))
    from .services import software_doppioni

    return render(request, "security/software.html", {
        "doppioni": software_doppioni.da_decidere(),
        "doppioni_uniti": software_doppioni.unite_di_recente(),
        "puo_decidere": can_configure_soc(request),
        "righe": righe, "totale": len(tutte), "filtri": filtri, "codice": codice, "q": q,
        "stat": {
            "programmi": len(tutte),
            "con_cve": sum(1 for r in tutte if r["cves"]),
            "cve": sum(r["cves"] for r in tutte),
            "nuovi": sum(1 for r in tutte if r["nuovo_dal"]),
            "da_togliere": sum(1 for r in tutte if r["classification"] in ("non_autorizzato", "da_rimuovere")),
            "vecchi": sum(1 for r in tutte if r["outdated"]),
        },
        "catalogo_url": catalogo_url,
    })


@require_POST
def software_doppione(request, pk):
    """Unisci, «non sono lo stesso» o annulla un'unione tra un nome di Defender e uno di WatchGuard."""
    if not can_configure_soc(request):
        return _denied(request)
    from .models import SecurityPropostaAi
    from .services import software_doppioni

    proposta = get_object_or_404(SecurityPropostaAi, pk=pk, tipo=SecurityPropostaAi.TIPO_DOPPIONE)
    azione = request.POST.get("azione", "")
    if azione == "unisci" and proposta.stato == SecurityPropostaAi.APERTA:
        righe = software_doppioni.applica(proposta, utente=request.user, request=request)
        messages.success(request, f"«{proposta.product}» di Defender ora è «{proposta.proposta.split('|', 1)[1]}»: {righe} righe allineate.")
    elif azione == "rifiuta" and proposta.stato == SecurityPropostaAi.APERTA:
        software_doppioni.rifiuta(proposta, utente=request.user, request=request)
        messages.success(request, "Segnati come programmi diversi: la coppia non verrà riproposta.")
    elif azione == "annulla" and proposta.stato == SecurityPropostaAi.ACCETTATA:
        software_doppioni.annulla(proposta, utente=request.user, request=request)
        messages.success(request, "Unione annullata: al prossimo giro di WatchGuard e Defender le righe tornano separate.")
    from django.core.cache import cache

    cache.delete(CACHE_SOFTWARE)
    return redirect(reverse("security:software_soc") + "#doppioni")


def software_soc_pc(request):
    """Pannello laterale di un programma: i PC che lo hanno, con versione, fonti, ultimo avvistamento e CVE."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from collections import Counter

    from django.db.models import Q

    from assets import views_software


    from .services import software_catalog as sc
    from .services.pc_overview import cve_per_programma
    from .services.pc_copertura import norm

    key = (request.GET.get("key") or "")[:400]
    if not key:
        raise Http404("Programma non indicato.")
    chiavi = sc.member_keys(key) or [key]
    filtro = Q(pk__in=[])
    for k in chiavi:
        vendor, product = sc.split_key(k)
        filtro |= Q(vendor=vendor, product=product)
    installazioni = list(SoftwareInstallation.objects.filter(filtro, still_detected=True).order_by("host"))
    if not installazioni:
        raise Http404("Programma non più presente sui PC.")
    cve_per_programma(installazioni)
    # Un PC con più versioni dello stesso programma resta una riga per versione: è quello che dicono le fonti.
    versioni = Counter(i.version_raw or "senza versione" for i in installazioni)
    massimo = max(versioni.values())
    return render(request, "security/partials/software_pc.html", {
        "nome": request.GET.get("nome", "") or installazioni[0].product_raw,
        "produttore": installazioni[0].produttore_nome,
        "installazioni": [{"i": i, "pc": norm(i.host), "nome_pc": (i.host_display or i.host).split(".")[0].upper()} for i in installazioni],
        "pc": len({norm(i.host) for i in installazioni}),
        "versioni": [{"v": v, "n": n, "pct": round(100 * n / massimo)} for v, n in sorted(versioni.items(), key=lambda x: -x[1])[:12]],
        "n_versioni": len(versioni),
        "cve": sum(1 for i in installazioni if i.cve_n),
        "dettaglio_url": _url_se_permesso(request, views_software._detail_url(key)),
    })


def _url_se_permesso(request, url):
    from core.middleware import acl_allows_path

    return url if acl_allows_path(url.split("?")[0], django_user=request.user, request=request) else ""


def postura_mappa(request):
    """Mappa dei PC per indice di postura (riquadro di «Da fare», caricato a parte perché l'elenco è pesante)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import postura
    from .services.manutenzione_soc import variazioni

    m = postura.mappa(refresh=request.GET.get("refresh") == "1")
    delta = variazioni({p["key"]: p["punteggio"] for p in m["pcs"]}, 7)
    pcs = [{**p, "delta": delta.get(p["key"])} for p in m["pcs"]]
    return render(request, "security/partials/postura_mappa.html", {"m": {**m, "pcs": pcs}})


# --- WatchGuard (API): credenziali, patch e protezione ------------------------------------

@require_POST
def watchguard_credenziali(request):
    """Salva, prova o cancella le credenziali API WatchGuard (solo chi configura il SOC)."""
    if not can_configure_soc(request):
        return _denied(request)
    from .services import watchguard_api as wg

    azione = request.POST.get("azione", "")
    if azione == "cancella":
        wg.cancella_credenziali(request.user)
        messages.success(request, "Credenziali API WatchGuard cancellate.")
    elif azione == "prova":
        try:
            esito = wg.prova()
            messages.success(request, f"Connessione a WatchGuard riuscita: l'account vede {esito['pc'] if esito['pc'] is not None else 'i'} PC.")
        except wg.WatchGuardError as exc:
            messages.error(request, f"Connessione a WatchGuard non riuscita: {exc}")
        except Exception as exc:  # noqa: BLE001 - rete, DNS, certificati
            messages.error(request, f"Connessione a WatchGuard non riuscita ({type(exc).__name__}).")
    else:
        errori = wg.salva_credenziali({c: request.POST.get(c, "") for c in wg.CAMPI}, request.user)
        if errori:
            messages.error(request, " ".join(errori))
        else:
            messages.success(request, "Credenziali API WatchGuard salvate (cifrate). Prova la connessione, poi accendi le letture.")
    return redirect(reverse("security:soc_settings") + "#watchguard-api")


@require_POST
def veeam_credenziali(request):
    """Salva, prova o cancella le credenziali API Veeam (solo chi configura il SOC)."""
    if not can_configure_soc(request):
        return _denied(request)
    from .services import veeam_api

    azione = request.POST.get("azione", "")
    if azione == "cancella":
        veeam_api.cancella_credenziali(request.user)
        messages.success(request, "Credenziali API Veeam cancellate.")
    elif azione == "fidati":
        try:
            info = veeam_api.fidati_del_certificato(request.user)
            messages.success(
                request,
                f"Certificato del server salvato: intestato a «{info['intestato_a']}», emesso da «{info['emesso_da']}», "
                f"scade il {info['scadenza']:%d/%m/%Y}. Identificazione personale (SHA-1) {info['sha1']}: "
                "dev'essere uguale a quella del certificato sul server Veeam. Ora prova la connessione.")
            if info["scaduto"]:
                messages.warning(request, "Attenzione: il certificato del server Veeam è scaduto.")
        except veeam_api.VeeamError as exc:
            messages.error(request, str(exc))
    elif azione == "prova":
        try:
            esito = veeam_api.prova()
            messages.success(request, f"Connessione a Veeam riuscita: {esito['sessioni_backup']} sessioni di backup nelle ultime "
                                      f"24 ore, {len(esito['repository'])} repository.")
        except veeam_api.VeeamError as exc:
            messages.error(request, f"Connessione a Veeam non riuscita: {exc}")
        except Exception as exc:  # noqa: BLE001 - rete, DNS, certificati
            messages.error(request, f"Connessione a Veeam non riuscita ({type(exc).__name__}).")
    else:
        errori = veeam_api.salva_credenziali({c: request.POST.get(c, "") for c in veeam_api.CAMPI_FORM}, request.user,
                                             togli_ca=request.POST.get("togli_ca") == "on")
        if errori:
            messages.error(request, " ".join(errori))
        else:
            messages.success(request, "Credenziali API Veeam salvate (cifrate). Prova la connessione, poi accendi la lettura.")
    return redirect(reverse("security:soc_settings") + "#veeam-api")


def rete_indirizzi(request):
    """Rete (IP): gli indirizzi del DHCP/DNS di Windows Server, la stessa vista di Asset › Indirizzi IP.

    Dati e azioni di riga (Conferma, Scollega, Crea asset) vengono da ``assets.views_rete``, con gli stessi
    permessi sugli asset; la configurazione dei server resta in Asset.
    """
    if not can_view_security_center(request.user):
        return _denied(request)
    from assets import views_rete

    if request.method == "POST":
        views_rete.azione_riga(request)
        return redirect(request.get_full_path())
    data = views_rete.contesto_pagina(request)
    if request.GET.get("export") == "xlsx":
        return views_rete.export_excel(request, data)
    if request.GET.get("export") == "pdf":
        return views_rete.export_pdf(request, data)
    from core.middleware import acl_allows_path

    asset_url = reverse("assets:rete_indirizzi")
    # La guida è il «?» nell'intestazione del SOC (security_help.PAGE_HELP).
    return render(request, "security/rete_indirizzi.html", {
        **data,
        "puo_configurare": False,
        "asset_url": asset_url if acl_allows_path(asset_url, django_user=request.user, request=request) else "",
    })


def _rete_contesto(request) -> dict:
    """Comune alle pagine di Rete e VPN: chi può correggere «Che cos'è» e le regole delle VLAN."""
    from assets import views_rete
    from assets.services.rete_presenze import TIPI, copertura, versione

    return {
        "copertura": copertura(), "versione_rete": versione(),
        "puo_correggere_tipo": views_rete.puo_correggere_tipo(request),
        "puo_regole_vlan": can_manage_security_config(request.user),
        "tipi_scelta": [(c, e) for c, (e, _acceso) in TIPI.items()],
    }


def _rete_esporta(request, pagina: str):
    """``?export=pdf|xlsx`` sulle pagine di Rete e VPN: report generato adesso, con i filtri della pagina
    (``q`` = Cerca, ``stato`` = numero cliccato, ``f`` = elenco di Macchine e IoT). Stesso permesso della pagina."""
    from django.http import HttpResponse

    from assets.services import rete_report
    from core.audit import log_action

    formato = request.GET.get("export", "")
    dati = rete_report.dati_report(pagina, q=request.GET.get("q", ""), stato=request.GET.get("stato", ""),
                                   f=(request.GET.get("f") or "tutte")[:20])
    contenuto = rete_report.pdf(dati) if formato == "pdf" else rete_report.excel(dati)
    tipo = "application/pdf" if formato == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    resp = HttpResponse(contenuto, content_type=tipo)
    resp["Content-Disposition"] = f'attachment; filename="{rete_report.nome_file(dati, formato)}"'
    resp["Cache-Control"] = "no-store"
    log_action(request, f"soc_rete_{pagina}_export", "security",
               {"formato": formato, "filtro": dati["filtro"], "righe": sum(len(x["righe"]) for x in dati["sezioni"])})
    return resp


def rete_adesso(request):
    """In rete adesso: chi è sulle porte degli switch, cosa è cambiato oggi (``assets.services.rete_presenze``)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    if request.GET.get("export") in ("pdf", "xlsx"):
        return _rete_esporta(request, "adesso")
    from assets import views_rete
    from assets.services.rete_presenze import pagina_adesso

    if request.method == "POST":
        views_rete.azione_riga(request)
        return redirect(request.get_full_path())
    vista = _vista_rete_adesso(request)
    return render(request, "security/rete_adesso.html", {
        **pagina_adesso(con_tecnica=vista == "tecnica"), **_rete_contesto(request), "vista": vista,
        "puo_aggiungere_switch": _puo_gestire_contatori(request)})


def _puo_gestire_contatori(request) -> bool:
    """«+ Aggiungi uno switch» solo a chi ha «Contatori - Gestione» (la procedura sta nel modulo Contatori)."""
    try:
        from contatori.permessi import puo_gestire

        return bool(puo_gestire(request))
    except Exception:  # noqa: BLE001 - modulo Contatori assente o permesso non leggibile: niente link
        return False


def _vista_rete_adesso(request) -> str:
    """«Tabelle» o «Vista tecnica» (In rete adesso, Macchine e IoT, VLAN): ``?vista=`` la cambia e la ricorda
    per la persona (``home_prefs``), una scelta per tutte e tre le pagine."""
    from assets.services.rete_presenze import CHIAVE_VISTA, VISTE_ADESSO
    from core.models import UserUiPreference

    chiesta = request.GET.get("vista", "")
    pref = UserUiPreference.objects.filter(user=request.user).first()
    salvata = ((pref.home_prefs or {}).get(CHIAVE_VISTA) if pref else "") or VISTE_ADESSO[0]
    if chiesta in VISTE_ADESSO and chiesta != salvata:
        pref = pref or UserUiPreference(user=request.user)
        pref.home_prefs = {**(pref.home_prefs or {}), CHIAVE_VISTA: chiesta}
        pref.save()
        return chiesta
    return salvata if salvata in VISTE_ADESSO else VISTE_ADESSO[0]


def rete_anteprima(request):
    """Pannello laterale di un dispositivo di rete (``?mac=``): chi è, dove sta, storico 7 giorni, «Che cos'è»."""
    if not can_view_security_center(request.user):
        return HttpResponseForbidden("Accesso negato")
    from assets import views_rete
    from assets.services.rete_presenze import scheda_dispositivo

    mac = (request.POST.get("mac") if request.method == "POST" else request.GET.get("mac")) or ""
    esito = ""
    if request.method == "POST":
        if not views_rete.puo_correggere_tipo(request):
            return HttpResponseForbidden("Non hai il permesso di correggere il tipo dei dispositivi.")
        views_rete._correggi_tipo(request)
        esito = "Tipo salvato: vale in tutto il portale."
    scheda = scheda_dispositivo(mac[:40])
    if scheda is None:
        raise Http404("Dispositivo non visto in rete.")
    return render(request, "security/partials/preview_rete.html", {
        **scheda, **_rete_contesto(request), "esito": esito, "puo_creare_asset": views_rete._puo_creare_asset(request)})


def rete_versione(request):
    """JSON per l'aggiornamento in diretta delle pagine di Rete e VPN: la firma dell'ultima lettura degli switch."""
    if not request.user.is_authenticated:
        return JsonResponse({"errore": "login richiesto"}, status=401)
    if not can_view_security_center(request.user):
        return JsonResponse({"errore": "accesso negato"}, status=403)
    from assets.services.rete_presenze import versione

    return JsonResponse({"versione": versione()})


def rete_macchine(request):
    """Macchine e IoT: CNC, CMM, telecamere e lettori in rete, spariti, nella VLAN sbagliata o non censiti."""
    if not can_view_security_center(request.user):
        return _denied(request)
    if request.GET.get("export") in ("pdf", "xlsx"):
        return _rete_esporta(request, "macchine")
    from assets import views_rete
    from assets.services.rete_presenze import pagina_macchine

    if request.method == "POST":
        views_rete.azione_riga(request)
        return redirect(request.get_full_path())
    data = pagina_macchine((request.GET.get("f") or "tutte")[:20])
    return render(request, "security/rete_macchine.html", {
        **data, **_rete_contesto(request), "puo_creare_asset": views_rete._puo_creare_asset(request),
        "vista": _vista_rete_adesso(request)})


def rete_vlan(request):
    """VLAN: cosa c'è in ogni VLAN, dispositivi fuori posto e «Dove deve stare ogni tipo»."""
    if not can_view_security_center(request.user):
        return _denied(request)
    if request.method == "GET" and request.GET.get("export") in ("pdf", "xlsx"):
        return _rete_esporta(request, "vlan")
    from assets.services import rete_presenze

    if request.method == "POST":
        if not can_manage_security_config(request.user):
            messages.error(request, "Solo chi configura il SOC può cambiare le VLAN previste.")
            return redirect("security:rete_vlan")
        if request.POST.get("azione") == "proposte":
            from core.audit import log_action

            fatte = rete_presenze.applica_proposte_vlan(request.POST.getlist("proposta"), request.user)
            if fatte:
                log_action(request, "rete_vlan_proposte", "security", {"applicate": fatte})
                messages.success(request, f"Applicate e salvate: {'; '.join(fatte)}. Puoi correggerle nelle caselle qui sotto.")
            else:
                messages.info(request, "Nessuna proposta spuntata: niente è cambiato.")
            return redirect(reverse("security:rete_vlan") + "#regole")
        errori = rete_presenze.salva_regole_vlan(request.POST, request.user)
        if errori:
            messages.error(request, " ".join(errori))
        else:
            from core.audit import log_action

            regole = rete_presenze.regole_vlan()
            log_action(request, "rete_vlan_regole", "security", regole)
            messages.success(request, "VLAN previste salvate: i fuori posto si ricalcolano subito, le segnalazioni alla prossima lettura degli switch.")
            assenti = rete_presenze.vlan_non_viste(regole)
            if assenti:  # il nome è salvato ma non compare: nessun dispositivo in quella VLAN nell'ultima lettura
                viste = ", ".join(str(v) for v in rete_presenze.vlan_viste()) or "nessuna"
                messages.warning(request, f"VLAN {', '.join(str(v) for v in assenti)}: salvate, ma nell'ultima lettura degli switch "
                                          f"non c'è nessun dispositivo collegato lì (VLAN viste adesso: {viste}). Il nome comparirà quando "
                                          "uno switch la riporterà.")
        return redirect(reverse("security:rete_vlan") + "#regole")
    return render(request, "security/rete_vlan.html", {
        **rete_presenze.pagina_vlan(), **_rete_contesto(request), "vista": _vista_rete_adesso(request)})


def rete_avvisi(request):
    """Avvisi di rete e degli asset critici: Segnalazioni con il filtro «Rete e asset critici»."""
    if not can_view_security_center(request.user):
        return _denied(request)
    return verso_segnalazioni(request, "alert", ambito="asset_rete")


def rete_spostamenti(request):
    """Spostamenti: registro leggibile dei cambi di porta confermati dagli switch (2 anni), con filtri ed export."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from assets.services import rete_presenze

    try:
        giorni = int(request.GET.get("giorni") or 30)
    except ValueError:
        giorni = 30
    q, tipo = request.GET.get("q", "")[:80], request.GET.get("tipo", "")[:12]
    if request.GET.get("export") in ("pdf", "xlsx"):
        from django.http import HttpResponse

        from assets.services import rete_report
        from core.audit import log_action

        formato = request.GET["export"]
        dati = rete_report.dati_spostamenti(giorni=giorni, q=q, tipo=tipo)
        contenuto = rete_report.pdf(dati) if formato == "pdf" else rete_report.excel(dati)
        resp = HttpResponse(contenuto, content_type="application/pdf" if formato == "pdf"
                            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="{rete_report.nome_file(dati, formato)}"'
        resp["Cache-Control"] = "no-store"
        log_action(request, "soc_rete_spostamenti_export", "security", {"formato": formato, "filtro": dati["filtro"]})
        return resp
    return render(request, "security/rete_spostamenti.html", {**rete_presenze.registro_spostamenti(giorni, q, tipo)})


@require_POST
def watchguard_patch_ai(request):
    """Spiegazione di una patch mancante dall'AI locale (con i problemi noti dal web se chiesti)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services.ai_risoluzione import spiega_patch

    nome, programma = request.POST.get("nome", "")[:500], request.POST.get("programma", "")[:255]
    ai = spiega_patch(nome, programma, user=request.user, web=request.POST.get("web") == "1", refresh=request.POST.get("refresh") == "1")
    return render(request, "security/partials/ai_explanation.html", {"ai": ai})


VISTE_PATCH = ("patch", "pc", "protezione", "senza_agente", "errori")
PATCH_PER_PAGINA = 200  # la ricerca live della tabella vede solo la pagina: di solito tutto sta in una


def watchguard_pc(request):
    """Patch e protezione: quello che l'API WatchGuard dice dei PC, una vista alla volta.

    I riquadri in alto scelgono la vista (patch mancanti, PC, protezione, senza agente, installazioni
    fallite); ogni vista è una tabella filtrabile con selezione multipla (ticket per i PC) ed export CSV.
    Il dettaglio di una patch si apre nel pannello laterale (``preview`` kind «patch»). Il raggruppamento
    delle patch è in cache (``services/patch_mancanti.py``).
    """
    if not can_view_security_center(request.user):
        return _denied(request)
    from datetime import timedelta

    from django.core.paginator import Paginator

    from .models import WatchGuardDispositivo, WatchGuardPatch
    from .services import patch_mancanti
    from .services import watchguard_api as wg

    now = timezone.now()
    vista = request.GET.get("vista") if request.GET.get("vista") in VISTE_PATCH else "patch"
    dispositivi = list(WatchGuardDispositivo.objects.filter(presente=True).select_related("hub_asset"))
    gestiti = [d for d in dispositivi if d.gestito]
    vecchi = now - timedelta(days=7)
    protezione = sorted(
        (d for d in gestiti if not d.protetto or d.riavvio_richiesto or (d.ultima_connessione and d.ultima_connessione < vecchi)),
        key=lambda d: (d.protetto, not d.riavvio_richiesto, d.host))
    senza_agente = sorted((d for d in dispositivi if not d.gestito), key=lambda d: (d.hub_asset_id is None, d.host))
    dati = patch_mancanti.dati()
    patch, per_pc = dati["patch"], dati["pc"]
    errori_qs = (WatchGuardPatch.objects.filter(esito__in=WatchGuardPatch.ESITI_ERRORE, esito_il__gte=now - timedelta(days=14))
                 .select_related("hub_asset").order_by("-esito_il"))

    q = (request.GET.get("q") or "").strip()[:100]
    criticita = request.GET.get("criticita", "")
    filtri = {"criticita": criticita if criticita in patch_mancanti.CRITICITA_FILTRO else "",
              "kev": request.GET.get("kev") == "1", "errori": request.GET.get("errori") == "1",
              "nascondi_comprese": request.GET.get("comprese") == "0"}
    Q_ = q.upper()
    if vista == "patch":
        righe = patch_mancanti.filtra_patch(patch, q=q, **filtri)
        totale = len(patch)
    elif vista == "pc":
        righe = [x for x in per_pc if (not q or Q_ in x["nome"].upper()) and (not filtri["kev"] or x["kev"])
                 and (not filtri["errori"] or x["errori"])]
        totale = len(per_pc)
    elif vista == "protezione":
        righe = [d for d in protezione if not q or Q_ in f"{d.host_display or d.host} {d.sistema}".upper()]
        totale = len(protezione)
    elif vista == "senza_agente":
        righe = [d for d in senza_agente if not q or Q_ in f"{d.host_display} {d.host} {d.ip} {d.mac} {d.produttore_scheda}".upper()]
        totale = len(senza_agente)
    else:
        qs = errori_qs
        if q:
            qs = qs.filter(Q(host__icontains=q) | Q(host_display__icontains=q) | Q(nome__icontains=q))
        righe = list(qs[:500])
        totale = errori_qs.count()
    if request.GET.get("formato") == "csv":
        return _patch_pc_csv(vista, righe)

    pagina = Paginator(righe, PATCH_PER_PAGINA).get_page(request.GET.get("page"))
    parametri = {"vista": vista if vista != "patch" else "", "q": q, "criticita": filtri["criticita"],
                 "kev": "1" if filtri["kev"] else "", "errori": "1" if filtri["errori"] else "",
                 "comprese": "0" if filtri["nascondi_comprese"] else ""}
    query = urlencode({k: v for k, v in parametri.items() if v})
    filtrato = bool(q or filtri["criticita"] or filtri["kev"] or filtri["errori"] or filtri["nascondi_comprese"])
    attivi = {k: soc_settings.value(f"watchguard.api.{k}") for k in ("dispositivi", "software", "patch")}
    from .models import WatchGuardLicenza

    return render(request, "security/watchguard_pc.html", {
        "configurato": wg.configurato(), "attivi": attivi,
        "ultima": max((d.letto_il for d in dispositivi), default=None),
        "vista": vista, "pagina": pagina, "righe": list(pagina.object_list), "trovate": len(righe), "totale": totale,
        "patch": list(pagina.object_list) if vista == "patch" else [],
        "q": q, "filtri": filtri, "filtrato": filtrato, "query": query, "criticita_scelte": patch_mancanti.CRITICITA_FILTRO,
        "conta": {"patch": len(patch), "pc": len(per_pc), "protezione": len(protezione), "senza_agente": len(senza_agente),
                  "errori": errori_qs.count(), "kev": sum(1 for g in patch if g["kev"]),
                  "pc_kev": sum(1 for x in per_pc if x["kev"]), "gestiti": len(gestiti)},
        "ferme": dati["ferme"], "can_edit": can_manage_security_config(request.user),
        "licenze": list(WatchGuardLicenza.objects.filter(presente=True)),
    })


def _patch_pc_csv(vista: str, righe: list):
    """Export della vista di Patch e protezione, con i filtri applicati."""
    import csv

    from django.http import HttpResponse

    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="patch-e-protezione-{vista}.csv"'
    resp.write("﻿")
    w = csv.writer(resp, delimiter=";")
    if vista == "patch":
        w.writerow(["Patch", "KB", "Programma", "Criticità", "Pubblicata il", "PC", "Installazioni fallite",
                    "CVE corrette", "CVE sfruttate", "Compresa in", "PC coinvolti"])
        for g in righe:
            w.writerow([g["nome"], g["kb"], g["programma"], g["criticita_label"],
                        g["rilasciata_il"].strftime("%d/%m/%Y") if g["rilasciata_il"] else "", len(g["pc"]), g["errori"],
                        " ".join(g["cve"]), " ".join(g["kev"]), " ".join(kb for kb, _ in g["compresa_in"]),
                        " ".join(r["nome"] for r in g["pc"])])
    elif vista == "pc":
        w.writerow(["PC", "Patch mancanti", "Con CVE sfruttate", "Critiche", "Installazioni fallite", "Già comprese", "CVE"])
        for x in righe:
            w.writerow([x["nome"], x["patch"], x["kev"], x["critiche"], x["errori"], x["comprese"], x["cve"]])
    elif vista == "protezione":
        w.writerow(["PC", "Sistema", "Agente", "Protezione", "Riavvio richiesto", "Ultima connessione"])
        for d in righe:
            w.writerow([d.host_display or d.host, d.sistema, d.agente, "" if d.protetto else d.protezione_label,
                        "sì" if d.riavvio_richiesto else "", d.ultima_connessione.strftime("%d/%m/%Y") if d.ultima_connessione else ""])
    elif vista == "senza_agente":
        w.writerow(["Nome", "IP", "MAC", "Scheda di rete", "Asset", "Visto il"])
        for d in righe:
            w.writerow([d.host_display, d.ip, d.mac, d.produttore_scheda, "sì" if d.hub_asset_id else "",
                        d.ultima_connessione.strftime("%d/%m/%Y") if d.ultima_connessione else ""])
    else:
        w.writerow(["PC", "Patch", "Esito", "Quando"])
        for p in righe:
            w.writerow([p.host_display or p.host, p.nome, p.esito_label,
                        timezone.localtime(p.esito_il).strftime("%d/%m/%Y %H:%M") if p.esito_il else ""])
    return resp


def watchguard_patch_installate(request):
    """Storico delle patch chiuse: PC, patch, CVE corrette e perché risultano chiuse (services/patch_storico.py)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import patch_storico

    dati = patch_storico.installate(
        periodo=request.GET.get("periodo") or patch_storico.PERIODO_DEFAULT,
        motivo_filtro=request.GET.get("motivo") or "",
        q=(request.GET.get("q") or "")[:100],
    )
    if request.GET.get("formato") == "csv":
        return _patch_installate_csv(request, dati)
    return render(request, "security/watchguard_patch_installate.html", {"d": dati})


def watchguard_task(request):
    """Storico dei task di installazione patch lanciati dalla console WatchGuard, con l'esito per PC."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from django.db.models import Q, Sum

    from .models import WatchGuardTask

    q = (request.GET.get("q") or "").strip()[:100]
    tasks = WatchGuardTask.objects.all()
    if q:
        tasks = tasks.filter(Q(nome__icontains=q) | Q(esiti__host__icontains=q) | Q(esiti__patch_nome__icontains=q)).distinct()
    totali = WatchGuardTask.objects.aggregate(pc=Sum("pc"), riuscite=Sum("riuscite"), errori=Sum("errori"),
                                              in_attesa=Sum("in_attesa"))
    scelto, esiti = None, []
    task_pk = request.GET.get("task") or ""
    if task_pk.isdigit():
        scelto = WatchGuardTask.objects.filter(pk=int(task_pk)).first()
        if scelto is not None:
            # l'ultimo esito per (PC, patch): un PC riprovato in un'esecuzione successiva compare una volta
            ultimi = {}
            for e in scelto.esiti.select_related("hub_asset").order_by("job_il", "pk"):
                ultimi[(e.host, e.patch_nome)] = e
            esiti = sorted(ultimi.values(), key=lambda e: (e.esito is not None and not e.esito_errore, e.esito is not None, e.host))
    from .services import watchguard_api

    evidenza = watchguard_api.evidenza_cve(scelto, esiti) if scelto is not None and esiti else None
    ultima = WatchGuardTask.objects.order_by("-letto_il").values_list("letto_il", flat=True).first()
    vista_errori = request.GET.get("errori") or "pc"
    return render(request, "security/watchguard_task.html", {
        "tasks": tasks[:200], "conteggio": tasks.count(), "q": q, "totali": totali, "scelto": scelto, "esiti": esiti,
        "evidenza": evidenza, "ultima": ultima, "attivo": soc_settings.value("watchguard.api.patch"),
        "errori_inst": watchguard_api.errori_installazione(q=q), "vista_errori": "patch" if vista_errori == "patch" else "pc",
    })


def _patch_installate_csv(request, dati):
    """Tutte le righe del filtro (non solo quelle mostrate), con le celle protette dalle formule."""
    from core.audit import log_action
    from core.csv_export import csv_download_response

    risposta, w = csv_download_response(f"patch-installate-{timezone.localdate():%Y%m%d}.csv", delimiter=";")
    w.writerow(["Chiusa il", "PC", "Patch", "Programma", "Versione", "Produttore", "Criticità", "Pubblicata il",
                "Motivo", "Esito installazione", "Esito il", "CVE corrette", "CVE sfruttate (KEV)"])
    for x in dati["righe"]:
        p = x["p"]
        w.writerow([
            timezone.localtime(p.chiusa_il).strftime("%d/%m/%Y %H:%M"), p.host_display or p.host, p.nome, p.programma,
            p.versione, p.produttore, p.criticita_label, p.rilasciata_il.strftime("%d/%m/%Y") if p.rilasciata_il else "",
            x["motivo_label"], p.esito_label, timezone.localtime(p.esito_il).strftime("%d/%m/%Y %H:%M") if p.esito_il else "",
            ", ".join(x["cve"]), ", ".join(x["kev"]),
        ])
    try:
        log_action(request, "soc_patch_installate_export", "security",
                   {"righe": len(dati["righe"]), "periodo": dati["periodo"], "motivo": dati["motivo"], "q": dati["q"]})
    except Exception:  # noqa: BLE001 - l'audit non blocca l'export
        logger.exception("Audit export patch installate non registrato")
    return risposta


def dipendenze_portale(request):
    """Librerie Python del portale con vulnerabilità note (services/dipendenze_portale.py). Sola lettura."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .models import SecurityLetturaLog
    from .services import dipendenze_portale as dp

    librerie = dp.per_pacchetto()
    ultimo = SecurityLetturaLog.objects.filter(codice="dipendenze_portale").exclude(
        stato__in=(SecurityLetturaLog.CODA, SecurityLetturaLog.IN_CORSO)).order_by("-avviata_il").first()
    return render(request, "security/dipendenze_portale.html", {
        "librerie": librerie,
        "vulnerabilita": sum(len(g["voci"]) for g in librerie),
        "gravi": sum(1 for g in librerie if g["gravita"] in ("critical", "high")),
        "risolte": dp.risolte_recenti(),
        "ultimo": ultimo,
        "controllo_attivo": soc_settings.value("dipendenze.controllo.attivo"),
        "alert_attivo": soc_settings.value("dipendenze.alert.attivo"),
    })


def watchguard_patch_tempi(request):
    """Tempi delle patch: tempo di installazione per classe, andamento settimanale, patch ferme (services/patch_sla.py)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from datetime import date, timedelta

    from .services import patch_sla, patch_storico
    from .views_vuln import _statistica_in_cache

    periodo = request.GET.get("periodo") or patch_storico.PERIODO_DEFAULT
    periodo = periodo if periodo in patch_storico.PERIODI else patch_storico.PERIODO_DEFAULT
    oggi = timezone.localdate()
    giorni = patch_storico.PERIODI[periodo]
    dal = oggi - timedelta(days=giorni - 1) if giorni else date(2000, 1, 1)
    ferme = patch_sla.ferme(
        oggi, classe_filtro=request.GET.get("classe") or "", stato_filtro=request.GET.get("stato") or "",
        q=(request.GET.get("q") or "")[:100],
    )
    if request.GET.get("formato") == "csv":
        return _patch_ferme_csv(request, ferme)
    return render(request, "security/watchguard_patch_tempi.html", {
        # Tempi e andamento non dipendono da ricerca e filtri della tabella: in cache come le
        # altre statistiche SOC, cosi' cercare una patch non ricalcola tutto lo storico.
        "t": _statistica_in_cache("patch_tempi", lambda: patch_sla.tempi(dal, oggi, oggi), periodo),
        "f": ferme,
        "a": _statistica_in_cache("patch_andamento", lambda: patch_sla.andamento(oggi=oggi)),
        "periodo": periodo, "periodi": list(patch_storico.PERIODI_LABEL.items()),
        "allerta_attiva": soc_settings.value("patch.sla.attivo"), "can_edit": can_manage_security_config(request.user),
    })


def _patch_ferme_csv(request, ferme):
    """Una riga per patch e PC fermi (oltre il termine o installazione fallita), con le celle protette dalle formule."""
    from core.audit import log_action
    from core.csv_export import csv_download_response

    risposta, w = csv_download_response(f"patch-ferme-{timezone.localdate():%Y%m%d}.csv", delimiter=";")
    w.writerow(["Patch", "Programma", "Classe", "Pubblicata il", "Termine (giorni)", "Scadenza", "PC", "Oltre il termine",
                "Giorni di ritardo", "Ultimo esito installazione", "Esito il", "CVE corrette", "CVE sfruttate (KEV)"])
    for g in ferme["righe"]:
        for v in g["pc"]:
            p = v["p"]
            w.writerow([
                p.nome, p.programma, v["etichetta"], p.rilasciata_il.strftime("%d/%m/%Y") if p.rilasciata_il else "",
                v["giorni"], v["scadenza"].strftime("%d/%m/%Y") if v["scadenza"] else "", p.host_display or p.host,
                "sì" if v["scaduta"] else "no", v["giorni_ritardo"] or "", p.esito_label,
                timezone.localtime(p.esito_il).strftime("%d/%m/%Y %H:%M") if p.esito_il else "",
                ", ".join(p.cve_lista), ", ".join(v["kev"]),
            ])
    try:
        log_action(request, "soc_patch_ferme_export", "security",
                   {"patch": len(ferme["righe"]), "classe": ferme["classe"], "stato": ferme["stato"], "q": ferme["q"]})
    except Exception:  # noqa: BLE001 - l'audit non blocca l'export
        logger.exception("Audit export patch ferme non registrato")
    return risposta


# --- Fonti dei dati: stato, storico, «Esegui ora» --------------------------------------

def letture_page(request):
    """Vecchio indirizzo delle Fonti dei dati: ora stanno in «Fonti dei dati» (l'àncora #lettura-… la tiene il browser)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .views import rinvia

    return rinvia(request, "salute_dati")


def battito_page(request):
    """Vecchio indirizzo del Battito: ora è una scheda di «Fonti dei dati» (le ancore #bt-… le tiene il browser)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .views import rinvia

    return rinvia(request, "salute_dati", scheda="battito")


@require_POST
def lettura_esegui(request, codice):
    """«Esegui ora», oppure «Salva» sugli interruttori della fonte (solo chi configura il SOC)."""
    if not can_configure_soc(request):
        return _denied(request)
    from .services import letture

    if codice not in letture.PER_CODICE:
        raise Http404
    if request.POST.get("azione") == "interruttori":
        from .services import fonti

        n = fonti.salva_interruttori(codice, request.POST.getlist("accesi"), request.user)
        messages.success(request, f"«{letture.PER_CODICE[codice].nome}»: " + ("salvato." if n else "nessuna modifica."))
        return redirect(reverse("security:salute_dati") + f"#lettura-{codice}")
    ok, testo = letture.accoda(codice, request.user)
    (messages.success if ok else messages.error)(request, testo)
    # «Rileggi» dalla riverifica di un alert: si torna alla scheda dell'alert.
    torna = request.POST.get("next", "")
    from django.utils.http import url_has_allowed_host_and_scheme

    if torna and url_has_allowed_host_and_scheme(torna, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(torna)
    return redirect(reverse("security:salute_dati") + f"#lettura-{codice}")
