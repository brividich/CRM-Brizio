"""Pagine nate dal riordino del menu SOC (PROGETTO.md §6): accorpano pagine esistenti senza nuovi calcoli.

- Dispositivi › Esposizione › **Da correggere** (``services/da_correggere.py``): patch mancanti e CVE aperte per PC;
- Dispositivi › Esposizione › **Tempi di correzione**: tempi delle patch (``patch_sla.tempi``) e delle CVE
  (``cve_sla.riepilogo``) con lo stesso periodo;
- Conformità e report › **Analisi del periodo**: report periodico, KPI e storico con un periodo unico;
- Impostazioni › **Fonti dei dati** (``services/salute_dati.py``): una riga per fonte.

Le pagine di prima restano valide (dettagli, filtri avanzati, CSV) e si accendono nella stessa voce del menu.
"""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from .permissions import can_view_security_center
from .services.configuration import can_configure_soc, can_manage_security_config

RIGHE_PER_PAGINA = 200
SCADUTE_IN_PAGINA = 100
GIORNI_ANALISI = (7, 30, 90)
# Periodi del report periodico (``periodic_report.PRESETS``) offerti come scelta rapida; l'intervallo libero ha il suo modulo.
PRESET_ANALISI = ("last_week", "last_month", "this_month")


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


# --- Dispositivi › Esposizione ---------------------------------------------------------------

def da_correggere(request):
    """Una riga per PC: patch mancanti (WatchGuard) e CVE aperte (inventario), termine più vicino e fonte."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import da_correggere as svc

    if request.GET.get("per") == "aggiornamento":
        return _piano_aggiornamenti(request)
    tutte = svc.righe()
    vista = request.GET.get("vista", "")
    vista = vista if vista in dict(svc.VISTE) else ""
    q = (request.GET.get("q") or "").strip()[:100]
    righe = svc.filtra(tutte, q=q, vista=vista)
    conta = svc.conteggi(tutte)
    pagina = Paginator(righe, RIGHE_PER_PAGINA).get_page(request.GET.get("page"))
    chips = [{"value": codice, "label": etichetta, "count": conta[codice], "active": vista == codice,
              "url": "?" + urlencode({k: v for k, v in (("vista", codice), ("q", q)) if v})}
             for codice, etichetta in svc.VISTE]
    from .views_vuln import _con_apparati_snmp

    _con_apparati_snmp(pagina.object_list)  # un apparato di rete si apre nella sua scheda, non fra i PC
    return render(request, "security/da_correggere.html", {
        "pagina": pagina, "righe": list(pagina.object_list), "trovate": len(righe), "totale": len(tutte),
        "vista": vista, "q": q, "chips": chips, "oggi": timezone.localdate(), "limite": RIGHE_PER_PAGINA,
        "fonti": (svc.FONTE_PATCH, svc.FONTE_CVE),
    })


def _piano_aggiornamenti(request):
    """Da correggere › Per aggiornamento: una riga per programma, dal gesto che chiude più alert."""
    from .services import piano_aggiornamenti as pa

    dati = pa.piano(aggiorna=request.GET.get("aggiorna") == "1")
    q = (request.GET.get("q") or "").strip()[:100]
    righe = dati["righe"]
    if q:
        ql = q.lower()
        righe = [r for r in righe if ql in r["nome"].lower() or any(ql in p["nome"].lower() for p in r["pc"])
                 or any(ql == c.lower() for c in r["cve"])]
    if request.GET.get("formato") == "csv":
        return _piano_csv(request, righe)
    return render(request, "security/da_correggere_piano.html", {
        "d": dati, "righe": righe, "q": q, "trovate": len(righe), "totale": len(dati["righe"]),
        "con_alert": sum(1 for r in dati["righe"] if r["n_alert"]),
    })


def _piano_csv(request, righe):
    from .services import esporta_csv

    intestazione = ["Programma", "Cosa fare", "PC", "Elenco PC", "Versioni installate", "CVE", "CVE sfruttate (KEV)",
                    "CVE oltre il termine", "Alert aperti collegati", "Fonti"]
    dati = [[r["nome"], r["cosa"], r["n_pc"], ", ".join(p["nome"] for p in r["pc"]), ", ".join(r["versioni"]), r["n_cve"],
             r["n_kev"], r["n_oltre"], r["n_alert"], ", ".join(r["fonti"])] for r in righe]
    return esporta_csv.risposta(request, "piano-aggiornamenti", intestazione, dati, azione="soc_piano_aggiornamenti_export",
                                filtri={"q": request.GET.get("q", "")})


def tempi_correzione(request):
    """Tempi di correzione: patch e CVE nello stesso periodo, una sezione ciascuna, per classe."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import cve_sla, patch_sla, patch_storico
    from .views_vuln import _statistica_in_cache, _termini_cve

    periodo = request.GET.get("periodo") or patch_storico.PERIODO_DEFAULT
    periodo = periodo if periodo in patch_storico.PERIODI else patch_storico.PERIODO_DEFAULT
    oggi = timezone.localdate()
    giorni = patch_storico.PERIODI[periodo]
    dal = oggi - timedelta(days=giorni - 1) if giorni else date(2000, 1, 1)
    cve = _termini_cve(giorni) if giorni else None  # con il confronto; «Tutto lo storico» non ha un periodo prima
    if cve is None:
        cve = _statistica_in_cache("cve_tempi", lambda: cve_sla.riepilogo(dal, oggi), periodo)
    return render(request, "security/tempi_correzione.html", {
        # Stessa chiave di cache della pagina «Tempi delle patch»: i due numeri sono sempre uguali.
        "patch": _statistica_in_cache("patch_tempi", lambda: patch_sla.tempi(dal, oggi, oggi), periodo),
        "cve": cve, "cve_scadute": cve["aperte_scadute"][:SCADUTE_IN_PAGINA], "avviso_acceso": cve_sla.soc_settings.value("cve.sla.attivo"),
        "periodo": periodo, "periodi": list(patch_storico.PERIODI_LABEL.items()), "dal": dal if giorni else None, "oggi": oggi,
        "can_edit": can_manage_security_config(request.user),
    })


# --- Conformità e report › Analisi del periodo --------------------------------------------

def _periodo_analisi(request) -> dict:
    """Il periodo scelto, da uno dei due modi di indicarlo.

    - ``giorni`` = 7, 30 o 90, con ``al`` = ultimo giorno (di serie oggi);
    - ``period`` = settimana o mese scorso, mese corrente, intervallo libero (``from`` e ``to``), come il PDF.
    """
    from .services.periodic_report import PRESETS, parse_date, resolve_period

    oggi = timezone.localdate()
    preset = request.GET.get("period", "")
    dal, al = parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))
    if preset in dict(PRESETS) and preset != "last_30":
        if preset == "custom" and not (dal and al):
            preset = "last_week"  # stessa regola di resolve_period
        inizio, fine, etichetta = resolve_period(preset, dal, al)
        pdf = {"period": preset} if preset != "custom" else {"period": "custom", "from": inizio.isoformat(), "to": fine.isoformat()}
        return {"preset": preset, "giorni": None, "start": inizio, "end": fine, "etichetta": etichetta, "pdf": pdf}
    try:
        giorni = int(request.GET.get("giorni") or 30)
    except ValueError:
        giorni = 30
    giorni = giorni if giorni in GIORNI_ANALISI and not preset else 30
    fine = (parse_date(request.GET.get("al")) if not preset else None) or oggi
    inizio = fine - timedelta(days=giorni - 1)
    etichetta = (f"ultimi {giorni} giorni" if fine == oggi else f"{giorni} giorni") + f" ({inizio:%d/%m/%Y} – {fine:%d/%m/%Y})"
    return {"preset": "", "giorni": giorni, "start": inizio, "end": fine, "etichetta": etichetta,
            "pdf": {"period": "custom", "from": inizio.isoformat(), "to": fine.isoformat()}}


def analisi_periodo(request):
    """Report periodico, KPI e storico con un solo periodo (``_periodo_analisi``)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services.history_review import build_review
    from .services.kpi_dashboard import kpi_overview
    from .services.periodic_report import PRESETS, build_report
    from .services.posture import build_trend

    p = _periodo_analisi(request)
    inizio, fine, oggi = p["start"], p["end"], timezone.localdate()
    durata = (fine - inizio).days + 1
    # Cambiando 7/30/90 giorni resta l'ultimo giorno scelto, se non è oggi.
    al = {"al": fine.isoformat()} if p["giorni"] and fine != oggi else {}
    chips = [{"label": f"Ultimi {g} giorni" if not al else f"{g} giorni", "active": p["giorni"] == g,
              "url": "?" + urlencode({"giorni": g, **al})} for g in GIORNI_ANALISI]
    chips += [{"label": dict(PRESETS)[c], "active": p["preset"] == c, "url": f"?period={c}"} for c in PRESET_ANALISI]
    return render(request, "security/analisi_periodo.html", {
        "giorni": p["giorni"], "preset": p["preset"], "periodi": GIORNI_ANALISI, "chips": chips,
        "start": inizio, "end": fine, "days": durata,
        "report": build_report(inizio, fine, p["etichetta"]),
        "domains": kpi_overview(fine, durata), "trend": build_trend(today=fine),
        "review": build_review(inizio=inizio, fine=fine), "can_configure": can_configure_soc(request),
        "pdf_query": urlencode(p["pdf"]),
    })


# --- Impostazioni › Fonti dei dati -------------------------------------------------------

def _puo_battito(request) -> bool:
    """La scheda «Battito» tiene il permesso della sua vecchia pagina (``security.battito.view``)."""
    from core.middleware import acl_allows_path

    return acl_allows_path(reverse("security:battito"), django_user=request.user,
                           legacy_user=getattr(request, "legacy_user", None), request=request)


def salute_dati(request):
    """Due schede: una riga per fonte (letture, lavori, caselle, report a mano, registro) e il battito del SOC."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import fonti
    from .services import salute_dati as svc

    puo_battito = _puo_battito(request)
    if request.GET.get("scheda") == "battito":
        if not puo_battito:
            return _denied(request)
        from .services import battito

        return render(request, "security/salute_dati.html", {**battito.stato(), "scheda": "battito", "puo_battito": True})

    try:
        from registro_log.permessi import puo_consultare

        con_registro = bool(puo_consultare(request))
    except Exception:  # noqa: BLE001 - senza il modulo del registro la tabella mostra il resto
        con_registro = False
    filtro = request.GET.get("filtro", "")
    filtro = filtro if filtro in dict(svc.FILTRI) else ""
    dati = fonti.pagina(con_registro=con_registro, filtro=filtro)
    contesto = {
        **dati, "filtro": filtro, "con_registro": con_registro, "can_edit": can_configure_soc(request),
        "chips": [{"value": c, "label": etichetta, "count": dati["conta"][c], "active": filtro == c, "url": f"?filtro={c}" if c else "?"}
                  for c, etichetta in svc.FILTRI],
        "ora": timezone.now(), "scheda": "fonti", "puo_battito": puo_battito,
    }
    # Mentre un giro è in corso la pagina ricarica solo il contenuto.
    return render(request, "security/partials/fonti_contenuto.html" if request.GET.get("parziale") == "1" else "security/salute_dati.html", contesto)
