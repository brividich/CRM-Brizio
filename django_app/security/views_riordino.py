"""Pagine nate dal riordino del menu SOC (PROGETTO.md §6): accorpano pagine esistenti senza nuovi calcoli.

- Dispositivi › Esposizione › **Da correggere** (``services/da_correggere.py``): patch mancanti e CVE aperte per PC;
- Dispositivi › Esposizione › **Tempi di correzione**: tempi delle patch (``patch_sla.tempi``) e delle CVE
  (``cve_sla.riepilogo``) con lo stesso periodo;
- Conformità e report › **Analisi del periodo**: report periodico, KPI e storico con un periodo unico;
- Impostazioni › **Salute dei dati** (``services/salute_dati.py``): una riga per fonte.

Le pagine di prima restano valide (dettagli, filtri avanzati, CSV) e si accendono nella stessa voce del menu.
"""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone

from .permissions import can_view_security_center
from .services.configuration import can_configure_soc, can_manage_security_config

RIGHE_PER_PAGINA = 200
GIORNI_ANALISI = (7, 30, 90)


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
    from .views_vuln import _statistica_in_cache

    periodo = request.GET.get("periodo") or patch_storico.PERIODO_DEFAULT
    periodo = periodo if periodo in patch_storico.PERIODI else patch_storico.PERIODO_DEFAULT
    oggi = timezone.localdate()
    giorni = patch_storico.PERIODI[periodo]
    dal = oggi - timedelta(days=giorni - 1) if giorni else date(2000, 1, 1)
    return render(request, "security/tempi_correzione.html", {
        # Stessa chiave di cache della pagina «Tempi delle patch»: i due numeri sono sempre uguali.
        "patch": _statistica_in_cache("patch_tempi", lambda: patch_sla.tempi(dal, oggi, oggi), periodo),
        "cve": _statistica_in_cache("cve_tempi", lambda: cve_sla.riepilogo(dal, oggi), periodo),
        "periodo": periodo, "periodi": list(patch_storico.PERIODI_LABEL.items()), "dal": dal if giorni else None, "oggi": oggi,
        "can_edit": can_manage_security_config(request.user),
    })


# --- Conformità e report › Analisi del periodo --------------------------------------------

def analisi_periodo(request):
    """Report periodico, KPI e storico con un solo periodo (gli ultimi 7, 30 o 90 giorni fino a oggi)."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services.history_review import build_review
    from .services.kpi_dashboard import kpi_overview
    from .services.periodic_report import build_report
    from .services.posture import build_trend

    try:
        giorni = int(request.GET.get("giorni") or 30)
    except ValueError:
        giorni = 30
    giorni = giorni if giorni in GIORNI_ANALISI else 30
    fine = timezone.localdate()
    inizio = fine - timedelta(days=giorni - 1)
    etichetta = f"ultimi {giorni} giorni ({inizio:%d/%m/%Y} – {fine:%d/%m/%Y})"
    return render(request, "security/analisi_periodo.html", {
        "giorni": giorni, "periodi": GIORNI_ANALISI, "start": inizio, "end": fine, "days": giorni,
        "report": build_report(inizio, fine, etichetta),
        "domains": kpi_overview(fine, giorni), "trend": build_trend(today=fine),
        "review": build_review(giorni), "can_configure": can_configure_soc(request),
        "pdf_query": f"period=custom&from={inizio:%Y-%m-%d}&to={fine:%Y-%m-%d}",
    })


# --- Impostazioni › Salute dei dati -------------------------------------------------------

def salute_dati(request):
    """Una riga per fonte: letture, lavori, caselle mail, report caricati a mano e fonti del registro."""
    if not can_view_security_center(request.user):
        return _denied(request)
    from .services import salute_dati as svc

    try:
        from registro_log.permessi import puo_consultare

        con_registro = bool(puo_consultare(request))
    except Exception:  # noqa: BLE001 - senza il modulo del registro la tabella mostra il resto
        con_registro = False
    tutte = svc.righe(con_registro=con_registro)
    filtro = request.GET.get("filtro", "")
    filtro = filtro if filtro in dict(svc.FILTRI) else ""
    conta = svc.conteggi(tutte)
    return render(request, "security/salute_dati.html", {
        "righe": svc.filtra(tutte, filtro), "filtro": filtro, "conta": conta, "con_registro": con_registro,
        "chips": [{"value": c, "label": etichetta, "count": conta[c], "active": filtro == c, "url": f"?filtro={c}" if c else "?"}
                  for c, etichetta in svc.FILTRI],
        "ora": timezone.now(),
    })
