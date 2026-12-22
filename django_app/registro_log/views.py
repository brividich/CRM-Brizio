"""Pagine del Registro accessi, dentro il SOC (``/soc/registro-log/…``, rotte ``security:registro_log*``).

Lettura: chi vede il SOC e ha l'azione «Consultare il registro accessi» (``permessi.py``, cancello in
``security/urls_hub.py``). Scrittura (fonti, impostazioni, amministratori, verifiche, download
dell'archivio e delle nomine, indagini): chi configura il SOC. Ogni consultazione e modifica passa da
``consultazioni.registra``: audit del portale e riga nell'archivio sigillato.
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import archivio, consultazioni, flussi, indagini as indagini_servizio, regole
from .permessi import puo_configurare
from .forms import AmministratoreForm, ApparatoForm, FonteForm, ImpostazioniForm, IndagineForm, VerificaForm
from .models import (
    AccountAD,
    AmministratoreSistema,
    ApparatoInfra,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    Indagine,
    Interruzione,
    Postazione,
    SigilloGiorno,
    VerificaAnnuale,
)

MODULO = "registro_log"


def _puo_configurare(request) -> bool:
    return puo_configurare(request.user)


def _nego():
    return HttpResponseForbidden("Serve il permesso di configurare il Security Center.")


def _utente(request) -> str:
    return (request.user.get_username() or "")[:150]


# ── Panoramica ───────────────────────────────────────────────────────────────


def _passi(imp, fonti, battito, ads_n, copia_ok) -> list[dict]:
    """«Come iniziare»: cosa manca perché il registro valga per il Garante e la ISO 27001."""
    return [
        {"fatto": imp.attivo, "testo": "Accendere la raccolta", "dove": reverse("security:registro_log_fonti") + "#impostazioni"},
        {"fatto": fonti.filter(ruolo="dc").exists(), "testo": "Aggiungere i controller di dominio",
         "dove": reverse("security:registro_log_fonti") + "?nuova=1#nuova"},
        {"fatto": battito["vivo"], "testo": "Avviare il raccoglitore come servizio di Windows (Setup Wizard o script)",
         "dove": reverse("security:registro_log_fonti") + "#servizio"},
        {"fatto": copia_ok, "testo": "Impostare la seconda copia dell'archivio (NAS o SharePoint)",
         "dove": reverse("security:registro_log_fonti") + "#impostazioni"},
        {"fatto": ads_n > 0, "testo": "Inserire gli amministratori di sistema con la nomina",
         "dove": reverse("security:registro_log_ads")},
        {"fatto": fonti.filter(tipo=FonteLog.TIPO_SYSLOG).exists(), "testo": "Collegare ESXi, switch e firewall via syslog",
         "dove": reverse("security:registro_log_fonti") + "?nuova=1#nuova"},
    ]


def panoramica(request):
    """Stato, «Il registro è a norma?», sei riquadri, «Da guardare»: ogni numero da ``stato.py``."""
    from . import stato

    f = stato.fatti()
    passi = _passi(f["imp"], FonteLog.objects.all(), f["battito"], len(f["ads"]), f["copia_configurata"])
    return render(request, "registro_log/panoramica.html", {
        "f": f, "imp": f["imp"], "battito": f["battito"], "semaforo": stato.semaforo(f), "riquadri": stato.riquadri(),
        "da_guardare": stato.da_guardare(), "passi": passi, "passi_mancanti": sum(1 for p in passi if not p["fatto"]),
        "righe_oggi": f["battito"]["stato"].righe_oggi if f["battito"]["stato"] else 0,
        "puo_configurare": _puo_configurare(request),
    })


# ── Archivi ─────────────────────────────────────────────────────────────────


def _giornata(request, filtri, sezione: str) -> dict:
    """La giornata di una persona, un PC o un IP individuati dalla ricerca (ex «Persona o PC»)."""
    from . import consulta
    from .raccoglitore import privilegiati

    try:
        giorno = date.fromisoformat(request.GET.get("giorno") or "")
    except ValueError:
        giorno = timezone.localdate()
    giorno = min(giorno, timezone.localdate())
    tipo, nome, cond = consulta.condizione_chi(filtri.chi, filtri.tipo_chi)
    suoi = EventoRegistro.objects.exclude(categoria__in=regole.CATEGORIE_RISERVATE).filter(cond)
    sette = suoi.filter(quando__gte=timezone.now() - timedelta(days=7))
    inizio = timezone.make_aware(datetime.combine(giorno, time.min))
    del_giorno = suoi.filter(quando__gte=inizio, quando__lt=inizio + timedelta(days=1))
    primo = _filtra_sezione(del_giorno, "accessi").filter(esito="ok").order_by("quando").first()
    # Il numero conta tutti i gruppi; l'elenco laterale ne mostra i primi 10.
    if tipo == "account":
        gruppi_usati = _filtra_sezione(sette, "accessi").values("ip_origine", "host").annotate(n=Count("id"))
        laterale = [{"titolo": r["ip_origine"] or r["host"], "sotto": r["host"] if r["ip_origine"] else "", "n": r["n"]}
                    for r in gruppi_usati.order_by("-n")[:10]]
    else:
        gruppi_usati = _filtra_sezione(sette, "accessi").exclude(account="").values("account").annotate(n=Count("id"))
        laterale = [{"titolo": r["account"], "sotto": "", "n": r["n"]} for r in gruppi_usati.order_by("-n")[:10]]
    giornata_qs = _filtra_sezione(del_giorno, sezione)
    return {
        "tipo": tipo, "nome": nome if tipo == "account" else filtri.chi, "giorno": giorno, "oggi": timezone.localdate(),
        "giorno_prima": giorno - timedelta(days=1), "giorno_dopo": giorno + timedelta(days=1),
        "scheda_ad": AccountAD.objects.filter(sam__iexact=nome).first() if tipo == "account" else None,
        "admin": tipo == "account" and nome.lower() in privilegiati(),
        "primo": timezone.localtime(primo.quando) if primo else None,
        "primo_dove": (primo.ip_origine or primo.host) if primo else "",
        "usati": gruppi_usati.count(), "falliti": _filtra_sezione(sette, "falliti").count(),
        "eventi": list(giornata_qs.order_by("quando", "id")[:500]), "totale": giornata_qs.count(),
        "laterale": laterale,
    }


def _filtra_sezione(qs, sezione: str):
    from . import sezioni

    return sezioni.filtra(qs, sezione)


def _export(request, filtri, qs, formato: str):
    """CSV, Excel o PDF del risultato, con i filtri scritti in testa al file."""
    from . import consulta, views_archivi

    limite = consulta.LIMITE_PDF if formato == "pdf" else consulta.LIMITE_EXPORT
    righe = consulta.righe_export(qs, limite)
    testo_filtri = consulta.descrizione(filtri, righe=len(righe), limite=limite)
    adesso = timezone.localtime()
    nome = f"registro-archivi-{adesso:%Y%m%d-%H%M}"
    consultazioni.registra(request, "registro_log_eventi_export", {"formato": formato, "filtri": testo_filtri[:500],
                                                                   "righe": len(righe)})
    if formato == "xlsx":
        from core.excel_export import make_xlsx_response

        return make_xlsx_response(filename=f"{nome}.xlsx", columns=consulta.COLONNE_EXPORT, rows=righe, sheet_title="Archivio",
                                  title="Registro accessi · Archivi",
                                  subtitle=f"Scaricato il {adesso:%d/%m/%Y %H:%M} da {_utente(request)}",
                                  filters_label=f"Filtri: {testo_filtri}")
    if formato == "pdf":
        from security.services.soc_pdf import _Doc

        d = _Doc("Registro accessi · Archivi", f"Scaricato il {adesso:%d/%m/%Y %H:%M} da {_utente(request)}", landscape="auto")
        d.facts([("Filtri", testo_filtri)], columns=1)
        d.table(consulta.COLONNE_EXPORT[:8], [r[:8] for r in righe], widths=[1.6, 3.6, 1, 1.6, 1.4, 1.3, 1.6, 1.3],
                empty="Nessun evento con questi filtri.")
        resp = HttpResponse(d.build(), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return resp
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"Registro accessi · Archivi, scaricato il {adesso:%d/%m/%Y %H:%M} da {_utente(request)}"])
    w.writerow([f"Filtri: {testo_filtri}"])
    w.writerow([])
    w.writerow([c.lower() for c in consulta.COLONNE_EXPORT])
    w.writerows([[views_archivi.cella(v) for v in r] for r in righe])
    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{nome}.csv"'
    return resp


def eventi(request):
    """Archivi: un elenco per tipo di evento, la ricerca di una persona o di un PC, i filtri e l'export (ex Consulta)."""
    from django.db.models import Max, Min
    from urllib.parse import urlencode

    from . import archivi, consulta, silenzi, views_archivi

    filtri = consulta.filtri_da(request.GET)
    a = archivi.dell_indirizzo(request.GET, filtri)
    puo = _puo_configurare(request)
    tutto = request.GET.get("modo") == "tutto" and not a.riservato

    def senza(*chiavi) -> str:
        p = request.GET.copy()
        for k in ("pagina", "export", "da", *chiavi):
            p.pop(k, None)
        return p.urlencode()

    ctx = {
        "a": a, "f": filtri, "q": filtri.chi or filtri.testo, "sezione": a.codice, "tutto": tutto, "puo_configurare": puo,
        "giorni": filtri.giorni, "periodi": consulta.PERIODI, "parametri_periodo": urlencode(filtri.parametri_periodo()),
        "parametri": senza(), "parametri_senza_sezione": senza("sezione", "categoria"), "parametri_modo": senza("modo", "evento", "ora", "giorno"),
        "titolo_sezione": a.etichetta if a.codice else "Tutti gli eventi",
    }
    if tutto:
        risposta = views_archivi.righe_originali(request, a, ctx, senza)
        if risposta is not None:
            return risposta
        voci = archivi.elenco(None, filtri, con_numeri=False)
    else:
        base, periodo, regole_s = consulta.periodo(filtri)
        voci = archivi.elenco(consulta.applica(periodo, filtri, con_sezione=False), filtri)
    ctx["archivi"] = [v for v in voci if not v["a"].riservato]
    ctx["riservati"] = [v for v in voci if v["a"].riservato]
    if a.riservato:
        ctx.update(views_archivi.riservato(a, filtri, puo, next(v["n"] for v in voci if v["a"] is a)))
    if a.riservato or tutto:
        return render(request, "registro_log/eventi.html", ctx)

    n_silenziati = silenzi.solo_silenziati(base, regole_s).count() if regole_s and not filtri.silenziati else 0
    qs = consulta.applica(periodo, filtri)
    formato = request.GET.get("export", "")
    if formato in ("csv", "xlsx", "pdf"):
        return _export(request, filtri, qs, formato)
    if not request.GET.get("pagina"):
        # Ricerca su una persona, un PC o un testo, o archivio aperto: è una consultazione (le pagine successive no).
        cercato = filtri.account or filtri.host or filtri.chi or filtri.testo
        consultazioni.registra(request, "registro_log_ricerca" if cercato else "registro_log_archivio_visto",
                               {"archivio": a.codice, "filtri": request.GET.urlencode()[:500]})

    gruppo = request.GET.get("gruppo") or ("evento" if request.GET.get("righe") == "tutte" else "")
    if gruppo not in dict(archivi.GRUPPI):
        gruppo = ""
    totale = qs.count()

    def con(**valori) -> str:
        p = request.GET.copy()
        for k in ("pagina", "gruppo", "righe", *valori):
            p.pop(k, None)
        for k, v in valori.items():
            p[k] = v
        return p.urlencode()

    if not gruppo:
        gruppi = (qs.values("categoria", "descrizione", "account", "host")
                  .annotate(n=Count("id"), primo=Min("quando"), ultimo=Max("quando"), ultimo_id=Max("id"),
                            critici=Count("id", filter=Q(gravita="high")), falliti=Count("id", filter=Q(esito="ko")),
                            admin=Count("id", filter=Q(privilegiato=True)), fuori=Count("id", filter=Q(fuori_orario=True)))
                  .order_by("-ultimo"))
        pagina = Paginator(gruppi, 100).get_page(request.GET.get("pagina"))
        for g in pagina:
            g["silenziato"] = bool(regole_s) and silenzi.silenziato(regole_s, categoria=g["categoria"], account=g["account"],
                                                                     host=g["host"], descrizione=g["descrizione"])
            g["host_breve"] = silenzi.nome_breve(g["host"])
            g["etichetta"] = regole.CATEGORIE.get(g["categoria"], (g["categoria"],))[0]
            g["etichetta_utile"] = "" if g["etichetta"].lower() in (g["descrizione"] or "").lower() else g["etichetta"]
            g["link"] = con(righe="tutte", categoria=g["categoria"], account=g["account"], host=g["host"], esatto="1")
    elif gruppo == "evento":
        pagina = Paginator(qs.order_by("-quando", "-id"), 100).get_page(request.GET.get("pagina"))
        for e in pagina:
            e.silenziato = bool(regole_s) and silenzi.silenziato(regole_s, categoria=e.categoria, account=e.account,
                                                                  host=e.host, descrizione=e.descrizione)
            e.host_breve = silenzi.nome_breve(e.host)
    else:
        pagina = Paginator(archivi.raggruppa(qs, gruppo), 100).get_page(request.GET.get("pagina"))
        for g in pagina:
            valore = g[gruppo] or ""
            g["nome"] = regole.CATEGORIE.get(valore, (valore,))[0] if gruppo == "categoria" else valore
            g["link"] = con(**{{"ip_origine": "q"}.get(gruppo, gruppo): valore}) if valore else ""
    from . import sezioni as _sezioni

    altri = sum(map(bool, (filtri.esito, filtri.vista, filtri.categoria, filtri.fonte, filtri.silenziati)))
    senza_giorno = senza("giorno")
    ctx.update({
        "pagina": pagina, "raggruppa": not gruppo, "gruppo": gruppo, "gruppi": archivi.GRUPPI, "totale": totale,
        "gruppo_etichetta": dict(archivi.GRUPPI)[gruppo].replace("Per ", "").capitalize(),
        "rapidi": consulta.FILTRI_RAPIDI, "esiti": consulta.ESITI, "vista": filtri.vista, "altri_filtri": altri,
        "categoria": filtri.categoria, "categorie": sorted(((k, v) for k, v in regole.CATEGORIE.items()
                                                           if k not in regole.CATEGORIE_RISERVATE
                                                           and k in _sezioni.categorie(filtri.sezione)),
                                                          key=lambda x: x[1][0]),
        "fonte": filtri.fonte, "fonti": FonteLog.objects.all(), "esito": filtri.esito,
        "account": filtri.account, "accounts": filtri.accounts, "host": filtri.host, "con_silenziati": filtri.silenziati,
        "n_silenziati": n_silenziati, "regole_silenzio": len(regole_s),
        "descrizione_filtri": consulta.descrizione(filtri),
        "giornata": _giornata(request, filtri, filtri.sezione) if filtri.chi else None,
        "parametri_gruppo": senza("gruppo", "righe"), "parametri_senza_account": senza("account", "esatto"),
        "parametri_senza_host": senza("host", "esatto"),
        "parametri_giorno": senza_giorno + "&" if senza_giorno else "",
        "durate": silenzi.DURATE, "non_silenziabili": silenzi.NON_SILENZIABILI,
        "torna": request.get_full_path()[:1000],
    })
    return render(request, "registro_log/eventi.html", ctx)


@require_POST
def silenzia(request):
    """Crea una regola di silenzio dal Catalogo (solo chi configura il SOC)."""
    from . import silenzi

    if not _puo_configurare(request):
        return _nego()
    categoria = request.POST.get("categoria", "")
    motivo = (request.POST.get("motivo") or "").strip()
    torna = request.POST.get("torna") or reverse("security:registro_log_eventi")
    if not torna.startswith("/"):
        torna = reverse("security:registro_log_eventi")
    if categoria not in regole.CATEGORIE or categoria in regole.CATEGORIE_RISERVATE:
        messages.error(request, "Tipo di evento non valido.")
        return redirect(torna)
    if len(motivo) < 5:
        messages.error(request, "Scrivere il motivo (almeno qualche parola): resta nel registro delle regole e nell'audit.")
        return redirect(torna)
    try:
        r = silenzi.crea(
            categoria=categoria,
            account=(request.POST.get("account") or "").strip() if request.POST.get("solo_account") else "",
            host=silenzi.nome_breve((request.POST.get("host") or "").strip()) if request.POST.get("solo_host") else "",
            testo=(request.POST.get("descrizione") or "").strip() if request.POST.get("solo_testo") else "",
            motivo=motivo, giorni=request.POST.get("giorni", ""), utente=_utente(request))
    except silenzi.NonSilenziabile as exc:
        consultazioni.registra(request, "registro_log_silenzio_rifiutato", {"categoria": categoria, "motivo": str(exc)})
        messages.error(request, str(exc))
        return redirect(torna)
    consultazioni.registra(request, "registro_log_silenzio_creato", {"regola": r.pk, "categoria": r.categoria, "account": r.account,
                                                                "host": r.host, "testo": r.testo, "motivo": r.motivo,
                                                                "scade": r.scade_il.isoformat() if r.scade_il else ""})
    messages.success(request, "Silenziato: questi eventi non compaiono più nel catalogo, in «Da guardare» e negli alert. "
                              "Restano nell'archivio; la regola si toglie da «Regole di silenzio».")
    return redirect(torna)


def silenzi_pagina(request):
    from . import silenzi
    from .models import RegolaSilenzio

    puo = _puo_configurare(request)
    if request.method == "POST":
        if not puo:
            return _nego()
        r = get_object_or_404(RegolaSilenzio, pk=request.POST.get("id"))
        azione = request.POST.get("azione")
        if azione == "elimina":
            consultazioni.registra(request, "registro_log_silenzio_eliminato", {"regola": r.pk, "categoria": r.categoria,
                                                                           "account": r.account, "host": r.host})
            r.delete()
            messages.success(request, "Regola eliminata: gli eventi tornano visibili nel catalogo.")
        elif azione in ("spegni", "accendi"):
            RegolaSilenzio.objects.filter(pk=r.pk).update(attiva=azione == "accendi")
            consultazioni.registra(request, f"registro_log_silenzio_{azione}", {"regola": r.pk})
            messages.success(request, "Regola riaccesa." if azione == "accendi" else "Regola spenta: gli eventi tornano visibili.")
        # Dalla pagina Impostazioni › Soppressioni e silenzi si torna lì (solo indirizzi interni).
        dopo = request.POST.get("next", "")
        if dopo and url_has_allowed_host_and_scheme(dopo, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            return redirect(dopo)
        return redirect("security:registro_log_silenzi")
    return render(request, "registro_log/silenzi.html", {"righe": silenzi.righe_pagina(), "puo_configurare": puo})


# ── Persona o PC (ora dentro Archivi) ──────────────────────────────────────


def persona(request):
    """Indirizzo vecchio: la giornata di una persona, un PC o un IP ora si apre dalla ricerca degli Archivi."""
    from urllib.parse import urlencode

    parametri = {}
    q = (request.GET.get("q") or "").strip()[:150]
    if q:
        parametri["chi"] = q
        if request.GET.get("giorno"):
            parametri["giorno"] = request.GET["giorno"][:10]
        if request.GET.get("filtro"):
            parametri["sezione"] = request.GET["filtro"][:20]
    url = reverse("security:registro_log_eventi")
    return redirect(url + ("?" + urlencode(parametri) if parametri else "") + ("#rl-giornata" if q else ""))


def evento(request, pk: int):
    ev = get_object_or_404(EventoRegistro, pk=pk)
    indagine = None
    if ev.categoria in regole.CATEGORIE_RISERVATE:
        # Evento riservato: solo dentro un'indagine aperta che lo comprende, e solo per chi configura il SOC.
        indagine = Indagine.objects.filter(pk=request.GET.get("indagine") or 0, chiusa_il__isnull=True).first()
        if not (_puo_configurare(request) and indagine and indagini_servizio.eventi(indagine).filter(pk=ev.pk).exists()):
            return _nego()
    riga = (archivio.leggi_riga(ev.archivio_giorno, ev.archivio_riga, ev.flusso)
            if ev.archivio_giorno and ev.archivio_riga else None)
    consultazioni.registra(request, "registro_log_riga_letta" if riga is not None else "registro_log_evento_aperto", {
        "evento": ev.pk, "giorno": str(ev.archivio_giorno or ""), "riga": ev.archivio_riga, "flusso": ev.flusso,
        "account": ev.account, "host": ev.host, "indagine": indagine.pk if indagine else None})
    from . import spiegazioni

    dati_riga = (riga or {}).get("d") or {}
    return render(request, "registro_log/evento.html", {
        "frase": spiegazioni.frase(ev), "spiega": spiegazioni.spiegazione(ev.categoria),
        "campi": spiegazioni.campi_leggibili(dati_riga),
        "ev": ev, "riga": json.dumps(riga, ensure_ascii=False, indent=2) if riga else "", "dati": dati_riga, "etichetta": regole.CATEGORIE.get(ev.categoria, (ev.categoria,))[0],
        "stesso_account": EventoRegistro.objects.filter(account=ev.account).exclude(pk=ev.pk).exclude(
            categoria__in=regole.CATEGORIE_RISERVATE).order_by("-quando")[:15] if ev.account else [],
        "indagine": indagine,
    })


# ── Archivio e integrità ─────────────────────────────────────────────────────


def archivio_pagina(request):
    puo = _puo_configurare(request)
    if request.method == "POST":
        if not puo:
            return _nego()
        azione = request.POST.get("azione")
        if azione == "verifica":
            # Gli ultimi 62 giorni, tutti i flussi.
            esito = archivio.verifica(list(SigilloGiorno.objects.filter(
                eliminato_il__isnull=True, giorno__gte=timezone.localdate() - timedelta(days=62)).order_by("-giorno", "flusso")))
            consultazioni.registra(request, "registro_log_verifica", esito | {"rotti": [str(g) for g in esito["rotti"]]})
            if esito["rotti"]:
                messages.error(request, f"Archivio NON integro nei giorni: {', '.join(g.strftime('%d/%m/%Y') for g in esito['rotti'])}.")
            else:
                messages.success(request, f"Verificati {esito['verificati']} giorni: archivio integro.")
        elif azione == "giustifica":
            i = get_object_or_404(Interruzione, pk=request.POST.get("id"))
            testo = (request.POST.get("giustificazione") or "").strip()[:500]
            Interruzione.objects.filter(pk=i.pk).update(giustificazione=testo, giustificata_da=_utente(request),
                                                        giustificata_il=timezone.now() if testo else None)
            consultazioni.registra(request, "registro_log_giustifica", {"interruzione": i.pk, "testo": testo})
            messages.success(request, "Giustificazione salvata.")
        return redirect(reverse("security:registro_log_archivio") + ("#interruzioni" if azione == "giustifica" else ""))
    # Tessere e filtri ?giorni= / ?flusso= dell'elenco usano gli stessi insiemi (archivio.insiemi_sigilli).
    insiemi = archivio.insiemi_sigilli()
    filtro_giorni = request.GET.get("giorni", "")
    if filtro_giorni not in insiemi:
        filtro_giorni = ""
    filtro_flusso = request.GET.get("flusso", "")
    if filtro_flusso not in flussi.TUTTI:
        filtro_flusso = ""
    base = insiemi[filtro_giorni] if filtro_giorni else SigilloGiorno.objects.all()
    if filtro_flusso:
        base = base.filter(flusso=filtro_flusso)
    giorni_righe, colonne = [], []
    if filtro_flusso:
        sigilli = Paginator(base.order_by("-giorno", "flusso"), 62).get_page(request.GET.get("pagina"))
    else:
        # Senza filtro di flusso: una riga per giorno, i flussi in colonna (prima erano 3-6 righe per giorno).
        sigilli = Paginator(base.order_by("-giorno").values_list("giorno", flat=True).distinct(), 31).get_page(
            request.GET.get("pagina"))
        per_giorno: dict = {}
        for s in base.filter(giorno__in=list(sigilli)):
            per_giorno.setdefault(s.giorno, {})[s.flusso] = s
        presenti = {f for d in per_giorno.values() for f in d}
        colonne = [(c, flussi.ETICHETTE[c]) for c in flussi.CODICI + (flussi.TUTTO,) if c in presenti]
        for g in sigilli:
            celle = [per_giorno.get(g, {}).get(c) for c, _e in colonne]
            con_file = [s for s in celle if s and s.file and not s.eliminato_il]
            giorni_righe.append({"giorno": g, "celle": celle, "file": len(con_file),
                                 "copiati": sum(1 for s in con_file if s.copia_il)})
    imp = Impostazioni.corrente()
    return render(request, "registro_log/archivio.html", {
        "sigilli": sigilli, "giorni_righe": giorni_righe, "colonne": colonne,
        "interruzioni": Interruzione.objects.order_by("-dal")[:200], "imp": imp,
        "cartella": archivio.cartella(), "puo_configurare": puo, "come_verificare": archivio.COME_VERIFICARE,
        "filtro_giorni": filtro_giorni, "filtro_flusso": filtro_flusso,
        "filtro_flusso_etichetta": flussi.ETICHETTE.get(filtro_flusso, ""), "con_chiave": bool(archivio.chiave_sigillo()),
        "consultazioni_in_attesa": consultazioni.in_attesa(),
        "etichette_flussi": flussi.ETICHETTE,
        "totali": archivio.totali_sigilli(insiemi),
    })


def archivio_scarica(request, giorno: str):
    if not _puo_configurare(request):
        return _nego()
    try:
        g = date.fromisoformat(giorno)
    except ValueError as exc:
        raise Http404 from exc
    flusso = request.GET.get("flusso") or flussi.TUTTO
    if flusso not in flussi.TUTTI:
        raise Http404("Flusso sconosciuto.")
    s = SigilloGiorno.objects.filter(giorno=g, flusso=flusso, eliminato_il__isnull=True).exclude(file="").first()
    if s is None:
        raise Http404("Giorno non presente nell'archivio.")
    prefisso = "registro-" if flusso == flussi.TUTTO else f"registro-{flusso}-"
    if request.GET.get("sigillo"):
        consultazioni.registra(request, "registro_log_sigillo_scaricato", {"giorno": giorno, "flusso": flusso,
                                                                          "hash_sigillo": s.hash_sigillo})
        resp = HttpResponse(archivio.meta_sigillo(s), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="{prefisso}{g:%Y-%m-%d}.sigillo.json"'
        return resp
    percorso = archivio.cartella() / s.file
    if not percorso.exists():
        raise Http404("Il file del giorno non c'è più.")
    consultazioni.registra(request, "registro_log_scarica", {"giorno": giorno, "flusso": flusso, "righe": s.righe})
    return FileResponse(open(percorso, "rb"), as_attachment=True, filename=f"{prefisso}{g:%Y-%m-%d}.jsonl.gz")


# ── Fonti e impostazioni ─────────────────────────────────────────────────────


def fonti(request):
    from .ciclo import battito

    puo = _puo_configurare(request)
    imp = Impostazioni.corrente()
    modifica = None
    if request.GET.get("modifica", "").isdigit():
        modifica = FonteLog.objects.filter(pk=int(request.GET["modifica"])).first()
    form_imp = ImpostazioniForm(instance=imp)
    form_fonte = FonteForm(instance=modifica) if modifica else FonteForm(initial=_fonte_iniziale(request))
    prova = None
    if request.method == "POST":
        if not puo:
            return _nego()
        azione = request.POST.get("azione")
        if azione == "impostazioni":
            form_imp = ImpostazioniForm(request.POST, instance=imp)
            if form_imp.is_valid():
                prima = Impostazioni.corrente().controlli_lavoratori_ok
                obj = form_imp.save(commit=False)
                obj.aggiornato_da = _utente(request)
                if obj.controlli_lavoratori_ok and not prima:
                    obj.controlli_lavoratori_da, obj.controlli_lavoratori_il = _utente(request), timezone.now()
                obj.save()
                if prima and not obj.controlli_lavoratori_ok:
                    FonteLog.objects.update(audit_file="", audit_stampe=False, stampe_nomi=False, audit_usb=False)
                    messages.warning(request, "Conferma tolta: accessi ai file, stampe e USB spenti su tutte le fonti.")
                consultazioni.registra(request, "registro_log_impostazioni", {k: str(v) for k, v in form_imp.cleaned_data.items()})
                messages.success(request, "Impostazioni salvate. Il raccoglitore le applica entro 5 minuti.")
                return redirect(reverse("security:registro_log_fonti") + "#impostazioni")
        elif azione == "fonte":
            form_fonte = FonteForm(request.POST, instance=modifica)
            if form_fonte.is_valid():
                f = form_fonte.save()
                consultazioni.registra(request, "registro_log_fonte", {"fonte": f.pk, "nome": f.nome, "tipo": f.tipo,
                                                                    "nuova": modifica is None})
                messages.success(request, f"Fonte «{f.nome}» salvata. Il raccoglitore la legge entro 5 minuti.")
                if f.tipo == FonteLog.TIPO_DOMINIO and f.attiva:
                    _aggiorna_pc(request, f)
                    return redirect(reverse("security:registro_log_postazioni", args=[f.pk]))
                return redirect(reverse("security:registro_log_fonti") + "#fonti")
        elif azione == "elimina":
            f = get_object_or_404(FonteLog, pk=request.POST.get("id"))
            FonteLog.objects.filter(pk=f.pk).update(attiva=False)
            consultazioni.registra(request, "registro_log_fonte_spenta", {"fonte": f.pk, "nome": f.nome})
            messages.success(request, f"Fonte «{f.nome}» disattivata. Gli eventi già raccolti restano nell'archivio.")
            return redirect(reverse("security:registro_log_fonti") + "#fonti")
        elif azione == "prova_ricevuta":
            from . import ricevute

            esito = ricevute.invia_prova(_utente(request))
            consultazioni.registra(request, "registro_log_ricevuta_prova", {"inviata": esito["inviata"], "a": len(esito["a"]),
                                                                          "motivo": esito["motivo"]})
            if esito["inviata"]:
                messages.success(request, f"Ricevuta di prova mandata a {', '.join(esito['a'])}."
                                 + (f" Esclusi: {', '.join(esito['scartati'])}." if esito["scartati"] else ""))
            else:
                messages.error(request, f"Ricevuta di prova non mandata: {esito['motivo']}.")
            return redirect(reverse("security:registro_log_fonti") + "#impostazioni")
        elif azione == "prova":
            from .sorgenti import windows

            f = get_object_or_404(FonteLog, pk=request.POST.get("id"))
            if f.tipo == FonteLog.TIPO_DOMINIO:
                _aggiorna_pc(request, f)
                return redirect(reverse("security:registro_log_postazioni", args=[f.pk]))
            if f.tipo == FonteLog.TIPO_SYSLOG:
                prova = {"fonte": f, "righe": [f"Indirizzi ammessi: {', '.join(f.lista_ip())}.",
                                               "Il syslog non si prova da qui: guardare «Ultimo messaggio» dopo aver configurato l'apparato."]}
            elif f.virtuale:
                prova = {"fonte": f, "righe": _prova_virtuale(f)}
            else:
                host = "" if f.tipo == FonteLog.TIPO_WEF else f.host
                canali = ["ForwardedEvents"] if f.tipo == FonteLog.TIPO_WEF else f.lista_canali()
                from core.models import SiteConfig

                righe = windows.prova(host, canali)
                righe.append(windows.nota_account(windows.account_processo(),
                                                  SiteConfig.get(windows.CHIAVE_ACCOUNT, "") or ""))
                prova = {"fonte": f, "righe": righe}
    from core.models import SiteConfig

    try:
        sconosciuti = json.loads(SiteConfig.get("registro_log.syslog_sconosciuti", "") or "{}")
    except ValueError:
        sconosciuti = {}
    elenco = list(FonteLog.objects.all())
    pc = {}
    for r in (Postazione.objects.filter(in_ad=True, esclusa=False).values("fonte_id", "stato")
              .annotate(n=Count("id"))):
        pc.setdefault(r["fonte_id"], {"totale": 0})
        pc[r["fonte_id"]][r["stato"]] = r["n"]
        pc[r["fonte_id"]]["totale"] += r["n"]
    for f in elenco:
        f.pc = pc.get(f.pk, {"totale": 0}) if f.tipo == FonteLog.TIPO_DOMINIO else None
    return render(request, "registro_log/fonti.html", {
        "imp": imp, "form_imp": form_imp, "form_fonte": form_fonte, "modifica": modifica, "fonti": elenco,
        "modulo_aperto": bool(modifica or not elenco or form_fonte.errors or request.GET.get("nuova")), "ora": timezone.now(),
        "puo_configurare": puo, "battito": battito(), "prova": prova, "cartella": archivio.cartella(),
        "letture": _letture(), "letture_cost": _letture_costanti(),
        "sconosciuti": sorted(sconosciuti.items(), key=lambda x: -int(x[1].get("messaggi", 0)))[:20],
    })


def _fonte_iniziale(request) -> dict:
    """Modulo «Aggiungi una fonte» già compilato: ``?nuova=firewall`` (Firebox via syslog) o ``?nuova=syslog``,
    con ``&ip=`` dall'elenco degli indirizzi che mandano syslog senza essere in una fonte."""
    import ipaddress

    nuova = request.GET.get("nuova", "")
    try:
        ip = str(ipaddress.ip_address(request.GET.get("ip", "").strip()))
    except ValueError:
        ip = ""
    if nuova == "firewall":
        return {"tipo": FonteLog.TIPO_SYSLOG, "ruolo": "firewall", "nome": "Firewall WatchGuard", "indirizzi_ip": ip}
    if nuova == "syslog":
        return {"tipo": FonteLog.TIPO_SYSLOG, "ruolo": "altro", "indirizzi_ip": ip}
    return {"tipo": FonteLog.TIPO_WINDOWS, "ruolo": "dc"}


def _letture() -> list[dict]:
    from . import letture

    return letture.righe()


def _letture_costanti() -> dict:
    from . import letture

    return {"ore_confronto": letture.ORE_CONFRONTO, "minuti_ritardo": letture.MINUTI_RITARDO,
            "ore_copertura": letture.ORE_COPERTURA_MINIMA, "calo": int(letture.CALO * 100), "base": letture.BASE_MINIMA}


def _prova_virtuale(f) -> list[str]:
    """Le fonti Microsoft 365 e NOVICROM HUB non si leggono da qui: si dice da dove arrivano le righe."""
    from . import esterni

    righe = [f"Righe in attesa di essere scritte nell'archivio: {esterni.in_attesa()}."]
    if f.tipo == FonteLog.TIPO_M365:
        from security.services import soc_settings

        audit, accessi = soc_settings.value("entra.audit.attivo"), soc_settings.value("entra.accessi.attivo")
        righe.append("Modifiche amministrative di Entra: " + ("lette dal SOC ogni 15 minuti." if audit else
                     "SPENTE. Accenderle in Impostazioni del SOC › Microsoft Entra ID."))
        righe.append("Accessi a Microsoft 365: " + ("letti dal SOC ogni 15 minuti." if accessi else
                     "SPENTI. Accenderli in Impostazioni del SOC › Microsoft Entra ID."))
    else:
        righe.append("Operazioni amministrative del portale: rilette dall'audit ogni 5 minuti.")
    return righe


def _aggiorna_pc(request, fonte) -> None:
    """Legge subito l'elenco dei PC da Active Directory (poi lo rilegge la lettura «registro_ad» ogni 6 ore)."""
    from . import ad

    try:
        esito = ad.aggiorna_postazioni(fonte)
    except Exception as exc:  # noqa: BLE001 - LDAP giù o credenziali sbagliate: lo si dice, la fonte resta
        messages.error(request, f"Elenco dei PC non letto da Active Directory: {str(exc)[:200]}")
        return
    consultazioni.registra(request, "registro_log_pc_aggiornati", {"fonte": fonte.pk, **esito})
    testo = f"Elenco dei PC aggiornato da Active Directory: {esito['pc']} da leggere ({esito['nuovi']} nuovi)"
    if esito["gia_fonti"]:
        testo += f", {esito['gia_fonti']} già letti come fonte a sé"
    if esito["non_usati"]:
        testo += f", {esito['non_usati']} non usati da oltre {ad.PC_NON_USATO_GIORNI} giorni (saltati)"
    messages.success(request, testo + ".")


STATI_PC = (("", "Tutti"), ("ok", "Letti"), ("spento", "Spenti"), ("errore", "Con errore"), ("mai", "Mai letti"),
            ("esclusi", "Esclusi"))


def postazioni(request, pk: int):
    """PC di una fonte «Tutti i PC del dominio»: stato di lettura di ognuno, escludi o includi, aggiorna da AD."""
    fonte = get_object_or_404(FonteLog, pk=pk, tipo=FonteLog.TIPO_DOMINIO)
    puo = _puo_configurare(request)
    if request.method == "POST":
        if not puo:
            return _nego()
        azione = request.POST.get("azione")
        if azione == "aggiorna":
            _aggiorna_pc(request, fonte)
        elif azione in ("escludi", "includi"):
            pc = get_object_or_404(Postazione, pk=request.POST.get("id"), fonte_id=fonte.pk)
            Postazione.objects.filter(pk=pc.pk).update(esclusa=azione == "escludi", riprova_dopo=None)
            consultazioni.registra(request, f"registro_log_pc_{azione}", {"fonte": fonte.pk, "pc": pc.nome})
            messages.success(request, f"{pc.nome}: " + ("non viene più letto." if azione == "escludi" else "torna nella raccolta."))
        return redirect(reverse("security:registro_log_postazioni", args=[fonte.pk]) + "?" + request.GET.urlencode())
    qs = Postazione.objects.filter(fonte_id=fonte.pk)
    tutti = qs.filter(in_ad=True, esclusa=False)
    conta = dict(tutti.values_list("stato").annotate(n=Count("id")).values_list("stato", "n"))
    stato = request.GET.get("stato", "")
    if stato == "esclusi":
        qs = qs.filter(esclusa=True)
    elif stato in dict(STATI_PC):
        qs = tutti.filter(stato=stato) if stato else qs
    testo = (request.GET.get("q") or "").strip()
    if testo:
        qs = qs.filter(Q(nome__icontains=testo) | Q(sistema__icontains=testo))
    pagina = Paginator(qs.order_by("-in_ad", "esclusa", "nome"), 100).get_page(request.GET.get("pagina"))
    return render(request, "registro_log/postazioni.html", {
        "fonte": fonte, "pagina": pagina, "stato": stato, "stati": STATI_PC, "q": testo, "conta": conta,
        "totale": tutti.count(), "esclusi": Postazione.objects.filter(fonte_id=fonte.pk, esclusa=True).count(),
        "ora": timezone.now(), "oggi": timezone.localdate(), "puo_configurare": puo,
    })


# ── Indagini (eventi riservati: file, stampe, USB) ───────────────────────────


def indagini(request):
    if not _puo_configurare(request):
        return _nego()
    from . import consulta

    # Arrivando dalla scheda di una persona, di un PC o da un alert il modulo è già compilato (schede.url_indagine).
    iniziali = {k: (request.GET.get(k) or "")[:500] for k in ("soggetto", "account", "filtro_testo", "riferimento")}
    form = IndagineForm(initial={**{k: x for k, x in iniziali.items() if x},
                                 "dal": consulta.data_da(request.GET.get("dal")) or timezone.localdate() - timedelta(days=30),
                                 "al": consulta.data_da(request.GET.get("al")) or timezone.localdate()})
    if request.method == "POST":
        form = IndagineForm(request.POST)
        if form.is_valid():
            ind = form.save(commit=False)
            ind.aperta_da = _utente(request)
            ind.save()
            consultazioni.registra(request, "registro_log_indagine_aperta", {"indagine": ind.pk, "motivo": ind.motivo[:300],
                                                                      "account": ind.account, "dal": str(ind.dal), "al": str(ind.al)})
            vista = request.POST.get("vista")
            return redirect(reverse("security:registro_log_indagine", args=[ind.pk])
                            + (f"?vista={vista}" if vista in ("file", "stampe", "usb") else ""))
    imp = Impostazioni.corrente()
    raccolti = FonteLog.objects.filter(attiva=True).filter(Q(audit_stampe=True) | Q(audit_usb=True) | ~Q(audit_file=""))
    from . import file_ads

    return render(request, "registro_log/indagini.html", {
        "vista": request.POST.get("vista") or request.GET.get("vista") or "",
        "form": form, "elenco": Indagine.objects.all()[:200], "imp": imp, "fonti_raccolte": raccolti,
        "salute": file_ads.salute(), "ore_silenzio": file_ads.ORE_SILENZIO,
    })


def indagine(request, pk: int):
    if not _puo_configurare(request):
        return _nego()
    ind = get_object_or_404(Indagine, pk=pk)
    from . import consulta, file_ads
    from .views_archivi import scarica

    if request.method == "POST" and ind.aperta:
        azione = request.POST.get("azione")
        if azione in ("prove_aggiungi", "prove_togli"):
            ids = [int(x) for x in request.POST.getlist("evento") if x.isdigit()]
            n = indagini_servizio.aggiungi_prove(ind, ids, _utente(request)) if azione == "prove_aggiungi" else indagini_servizio.togli_prove(ind, ids)
            consultazioni.registra(request, f"registro_log_indagine_{azione}", {"indagine": ind.pk, "eventi": ids[:200], "fatti": n})
            if azione == "prove_togli":
                messages.success(request, "Tolto dalle prove.")
            elif n < len(ids):
                messages.warning(request, f"Aggiunti alle prove {n} eventi su {len(ids)}: gli altri c'erano già, non fanno parte "
                                          f"dell'indagine o superano il massimo di {indagini_servizio.MASSIMO_PROVE}.")
            else:
                messages.success(request, f"Aggiunti alle prove: {n}." if n else "Nessun evento scelto.")
            torna = request.POST.get("torna", "")
            return redirect(reverse("security:registro_log_indagine", args=[ind.pk]) + ("?" + torna if torna else "") + "#prove")
        indagini_servizio.salva_numeri(ind)
        ind.esito = (request.POST.get("esito") or "").strip()
        ind.chiusa_il, ind.chiusa_da = timezone.now(), _utente(request)
        ind.save(update_fields=["esito", "chiusa_il", "chiusa_da"])
        consultazioni.registra(request, "registro_log_indagine_chiusa", {"indagine": ind.pk, "esito": ind.esito[:300]})
        messages.success(request, "Indagine chiusa: i dati non sono più consultabili da qui. Restano le prove scelte, nel verbale.")
        return redirect("security:registro_log_indagine", pk=ind.pk)
    if request.GET.get("export") == "pdf":
        consultazioni.registra(request, "registro_log_indagine_verbale", {"indagine": ind.pk, "prove": len(ind.prove)})
        resp = HttpResponse(indagini_servizio.verbale(ind, _utente(request)), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="indagine-{ind.pk}-verbale.pdf"'
        return resp
    if not ind.aperta:
        return render(request, "registro_log/indagine.html", {"ind": ind})

    qs = indagini_servizio.eventi(ind)
    accessi = indagini_servizio.accessi(ind)
    insiemi = {k: qs.filter(categoria__in=v[1]) for k, v in file_ads.GRUPPI_RISERVATI.items()} | {"accessi": accessi}
    vista = request.GET.get("vista") if request.GET.get("vista") in insiemi else "file"
    conteggi = {k: v.count() for k, v in insiemi.items()}
    righe = insiemi[vista]
    q = (request.GET.get("q") or "").strip()[:150]
    if q:
        righe = righe.filter(Q(oggetto__icontains=q) | Q(descrizione__icontains=q) | Q(host__icontains=q)
                             | Q(account__icontains=q) | Q(ip_origine__icontains=q))
    giorno = consulta.data_da(request.GET.get("giorno"))
    if giorno:
        righe = righe.filter(quando__date=giorno)
    categorie = file_ads.GRUPPI_RISERVATI[vista][1] if vista != "accessi" else regole.SEZIONI["accessi"][1] + regole.SEZIONI["falliti"][1]
    operazioni = [(c, file_ads.ETICHETTE.get(c) or regole.CATEGORIE[c][0]) for c in categorie]
    operazione = request.GET.get("operazione") if request.GET.get("operazione") in dict(operazioni) else ""
    if operazione:
        righe = righe.filter(categoria=operazione)
    formato = request.GET.get("export", "")
    if formato in ("csv", "xlsx"):
        colonne = ["Quando", "Account", "Cosa", "Oggetto", "Programma", "Pagine", "Sistema", "Da", "Giorno archivio", "Flusso",
                   "Riga archivio"]
        limite = 100000 if formato == "csv" else consulta.LIMITE_EXPORT
        dati = [[timezone.localtime(e.quando).strftime("%d/%m/%Y %H:%M:%S"), e.account, e.descrizione, e.oggetto,
                 e.tipo_accesso, e.quantita or "", e.host, e.ip_origine, e.archivio_giorno or "", e.flusso,
                 e.archivio_riga or ""] for e in righe.order_by("quando", "id")[:limite]]
        testo = " · ".join(x for x in (
            f"Indagine {ind.pk}: {ind.soggetto_testo}", f"dal {ind.dal:%d/%m/%Y} al {ind.al:%d/%m/%Y}", vista,
            dict(operazioni).get(operazione, ""), f"testo: {q}" if q else "", f"giorno {giorno:%d/%m/%Y}" if giorno else "",
            f"{len(dati)} righe" + (f" (prime {limite})" if len(dati) >= limite else "")) if x)
        consultazioni.registra(request, "registro_log_indagine_export", {"indagine": ind.pk, "vista": vista, "formato": formato,
                                                                        "filtri": testo[:500], "righe": len(dati)})
        return scarica(request, formato=formato, nome=f"indagine-{ind.pk}-{vista}", titolo=f"Registro accessi · Indagine {ind.pk}",
                       colonne=colonne, righe=dati, filtri=testo)
    consultazioni.registra(request, "registro_log_indagine_consultata", {"indagine": ind.pk, "vista": vista, "q": q})
    riepilogo = {
        "pagine": qs.filter(categoria="stampa").aggregate(n=Sum("quantita"))["n"] or 0,
        "eliminati": qs.filter(categoria="file_eliminato").count(),
        "dispositivi": qs.filter(categoria="usb_collegato").values("oggetto").distinct().count(),
        "su_usb": qs.filter(categoria="usb_file_scritto").count(),
    }

    def primi(campo):
        return [{"nome": r[campo], "n": r["n"]} for r in righe.exclude(**{campo: ""}).values(campo).annotate(
            n=Count("id")).order_by("-n", campo)[:5]]

    riassunto = [{"titolo": "Persone", "righe": primi("account")}, {"titolo": "Sistemi", "righe": primi("host")}]
    riassunto.append({"titolo": "Provenienza", "righe": primi("ip_origine")} if vista == "accessi" else
                     {"titolo": {"file": "File più toccati", "stampe": "Stampanti e documenti", "usb": "Dispositivi e file"}[vista],
                      "righe": primi("oggetto")})
    parametri = request.GET.copy()
    for k in ("pagina", "export"):
        parametri.pop(k, None)
    imp = Impostazioni.corrente()
    primo_utile = flussi.limite(flussi.RISERVATI, timezone.localdate(), imp)
    return render(request, "registro_log/indagine.html", {
        "ind": ind, "in_prove": {p["evento"] for p in ind.prove}, "righe": Paginator(righe.order_by("quando", "id"), 200).get_page(request.GET.get("pagina")), "vista": vista,
        "conteggi": conteggi, "riepilogo": riepilogo, "riassunto": riassunto, "q": q, "giorno": giorno,
        "operazioni": operazioni, "operazione": operazione, "parametri": parametri.urlencode(),
        "incompleto": primo_utile if ind.dal < primo_utile else None, "mesi_riservati": flussi.mesi(flussi.RISERVATI, imp),
    })


def file_amministratori(request):
    """File degli amministratori: sempre consultabile (provvedimento AdS), con la salute della lettura di file/stampe/USB."""
    from . import file_ads

    if request.method == "POST":
        if not _puo_configurare(request) or request.POST.get("azione") != "cartelle":
            return _nego()
        righe_c = [r.strip()[:255] for r in (request.POST.get("cartelle_sensibili") or "").splitlines() if r.strip()][:100]
        imp = Impostazioni.corrente()
        imp.cartelle_sensibili = "\n".join(righe_c)
        imp.save(update_fields=["cartelle_sensibili"])
        consultazioni.registra(request, "registro_log_cartelle_sensibili", {"cartelle": righe_c})
        messages.success(request, f"Cartelle sensibili salvate: {len(righe_c)}.")
        return redirect(reverse("security:registro_log_file_ads") + "#sensibili")
    f = file_ads.filtri_da(request.GET)
    qs = file_ads.elenco(f)
    formato = request.GET.get("export", "")
    if formato in ("csv", "xlsx"):
        righe = file_ads.righe_export(qs)
        from . import consulta

        testo = f.descrizione(righe=len(righe), limite=consulta.LIMITE_EXPORT)
        adesso = timezone.localtime()
        nome = f"registro-file-amministratori-{adesso:%Y%m%d-%H%M}"
        consultazioni.registra(request, "registro_log_file_ads_export", {"formato": formato, "filtri": testo[:500],
                                                                          "righe": len(righe)})
        if formato == "xlsx":
            from core.excel_export import make_xlsx_response

            return make_xlsx_response(filename=f"{nome}.xlsx", columns=file_ads.COLONNE_EXPORT, rows=righe,
                                      sheet_title="File amministratori", title="Registro accessi · File degli amministratori",
                                      subtitle=f"Scaricato il {adesso:%d/%m/%Y %H:%M} da {_utente(request)}",
                                      filters_label=f"Filtri: {testo}")
        import csv
        import io

        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow([f"Registro accessi · File degli amministratori, scaricato il {adesso:%d/%m/%Y %H:%M} da {_utente(request)}"])
        w.writerow([f"Filtri: {testo}"])
        w.writerow([])
        w.writerow([c.lower() for c in file_ads.COLONNE_EXPORT])
        w.writerows(righe)
        resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{nome}.csv"'
        return resp
    if not request.GET.get("pagina"):
        # Aprire la pagina è una consultazione dei log degli amministratori: resta tra le consultazioni.
        consultazioni.registra(request, "registro_log_file_ads", {"filtri": f.descrizione()[:500]})
    pagina = Paginator(qs.order_by("-quando", "-id"), 100).get_page(request.GET.get("pagina"))
    cartelle = file_ads.cartelle_sensibili()
    for e in pagina:
        e.operazione = file_ads.ETICHETTE.get(e.categoria, e.categoria)
        e.sensibile = file_ads.e_sensibile(e.oggetto, cartelle)
    parametri = request.GET.copy()
    for k in ("pagina", "export", "operazione"):
        parametri.pop(k, None)
    senza_pagina = request.GET.copy()
    for k in ("pagina", "export"):
        senza_pagina.pop(k, None)
    salute = file_ads.salute()
    return render(request, "registro_log/file_amministratori.html", {
        "f": f, "pagina": pagina, "totale": pagina.paginator.count, "riquadri": file_ads.riquadri(f),
        "periodi": file_ads.PERIODI, "operazioni": file_ads.OPERAZIONI, "amministratori": file_ads.amministratori_visti(f),
        "fonti": [x for x in FonteLog.objects.filter(attiva=True).order_by("nome") if x.audit_file or x.audit_stampe or x.audit_usb],
        "cartelle": cartelle,
        "descrizione_filtri": f.descrizione(), "parametri_senza_op": parametri.urlencode(),
        "parametri": senza_pagina.urlencode(), "salute": salute,
        "salute_problemi": sum(1 for r in salute if r["stato"] != "ok"), "ore_silenzio": file_ads.ORE_SILENZIO,
        "imp": Impostazioni.corrente(), "puo_configurare": _puo_configurare(request),
    })


# ── Account AD e amministratori di sistema ───────────────────────────────────


def account(request):
    from . import ad

    puo = _puo_configurare(request)
    if request.method == "POST":
        if not puo:
            return _nego()
        a = get_object_or_404(AccountAD, pk=request.POST.get("id"))
        tipo = request.POST.get("tipo", a.tipo)
        if tipo in dict(AccountAD.TIPI):
            a.tipo = tipo
        a.responsabile = (request.POST.get("responsabile") or "").strip()[:255]
        a.nota = (request.POST.get("nota") or "").strip()[:500]
        a.save(update_fields=["tipo", "responsabile", "nota"])
        consultazioni.registra(request, "registro_log_account", {"account": a.sam, "tipo": a.tipo, "responsabile": a.responsabile})
        messages.success(request, f"Account {a.sam} aggiornato.")
        return redirect(reverse("security:registro_log_account") + f"?q={a.sam}")
    qs = AccountAD.objects.filter(sparito_il__isnull=True)
    filtro = request.GET.get("filtro", "")
    if filtro == "privilegiati":
        qs = qs.exclude(gruppi_privilegiati=[])
    elif filtro == "disabilitati":
        qs = qs.filter(abilitato=False)
    elif filtro == "servizio":
        qs = qs.filter(tipo=AccountAD.TIPO_SERVIZIO)
    testo = (request.GET.get("q") or "").strip()
    if testo:
        qs = qs.filter(Q(sam__icontains=testo) | Q(nome__icontains=testo) | Q(anagrafica_nome__icontains=testo)
                       | Q(email__icontains=testo))
    from security.services import letture

    ultimo = None
    try:
        from security.models import SecurityLetturaLog

        ultimo = SecurityLetturaLog.objects.filter(codice="registro_ad").order_by("-avviata_il").first()
    except Exception:  # noqa: BLE001 - la pagina regge anche senza storico
        ultimo = None
    nominati = set()
    for ads in AmministratoreSistema.objects.all():
        if ads.attivo:
            nominati.update(x.split("\\")[-1].split("@")[0].lower() for x in ads.lista_account())
    return render(request, "registro_log/account.html", {
        "nominati": nominati,
        "account": Paginator(qs.order_by("sam"), 100).get_page(request.GET.get("pagina")), "filtro": filtro, "q": testo,
        "segnalazioni": ad.segnalazioni(), "configurato": ad.configurato(), "puo_configurare": puo, "ultimo": ultimo,
        "tipi": AccountAD.TIPI, "totale": AccountAD.objects.filter(sparito_il__isnull=True).count(),
        "lettura_attiva": bool(letture.PER_CODICE.get("registro_ad")),
    })


def amministratori(request):
    puo = _puo_configurare(request)
    modifica = None
    if request.GET.get("modifica", "").isdigit():
        modifica = AmministratoreSistema.objects.filter(pk=int(request.GET["modifica"])).first()
    iniziali = {}
    if not modifica and request.GET.get("account"):
        iniziali = {"account": request.GET["account"][:150], "nome": (request.GET.get("nome") or "")[:255],
                    "nominato_il": timezone.localdate(), "prossima_revisione": timezone.localdate() + timedelta(days=365)}
    form = AmministratoreForm(instance=modifica, initial=iniziali)
    if request.method == "POST":
        if not puo:
            return _nego()
        form = AmministratoreForm(request.POST, request.FILES, instance=modifica)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.aggiornato_da = _utente(request)
            obj.save()
            consultazioni.registra(request, "registro_log_ads", {"ads": obj.pk, "nome": obj.nome, "account": obj.account,
                                                             "revocato_il": str(obj.revocato_il or "")})
            messages.success(request, f"Amministratore «{obj.nome}» salvato.")
            return redirect("security:registro_log_ads")
    elenco = list(AmministratoreSistema.objects.all())
    privilegiati = {a.sam.lower(): a for a in AccountAD.objects.filter(sparito_il__isnull=True).exclude(gruppi_privilegiati=[])}
    oggi = timezone.localdate()
    for a in elenco:
        a.account_ad = [privilegiati.get(x.split("\\")[-1].split("@")[0].lower()) for x in a.lista_account()]
        a.revisione_scaduta = bool(a.attivo and a.prossima_revisione and a.prossima_revisione < oggi)
    return render(request, "registro_log/amministratori.html", {
        "elenco": elenco, "form": form, "modifica": modifica, "puo_configurare": puo,
        "attivi": sum(1 for a in elenco if a.attivo), "precompilato": bool(iniziali),
    })


def amministratore_nomina(request, pk: int):
    if not _puo_configurare(request):
        return _nego()
    a = get_object_or_404(AmministratoreSistema, pk=pk)
    if not a.documento_nomina:
        raise Http404
    consultazioni.registra(request, "registro_log_nomina_scaricata", {"ads": a.pk})
    return FileResponse(a.documento_nomina.open("rb"), as_attachment=True, filename=f"nomina-{a.pk}.pdf")


# ── Verifica annuale ─────────────────────────────────────────────────────────


def verifica(request):
    from . import report

    oggi = timezone.localdate()
    try:
        anno = int(request.GET.get("anno") or request.POST.get("anno") or oggi.year)
    except ValueError:
        anno = oggi.year
    anno = max(2020, min(anno, oggi.year))
    esistente = VerificaAnnuale.objects.filter(anno=anno).first()
    form = VerificaForm(instance=esistente, initial={"eseguita_il": oggi})
    c = report.riepilogo(anno)
    if request.method == "POST":
        if not _puo_configurare(request):
            return _nego()
        form = VerificaForm(request.POST, instance=esistente)
        if form.is_valid():
            v = form.save(commit=False)
            v.anno, v.registrata_da = anno, _utente(request)
            v.riepilogo = {"impronta": c["impronta"], "controlli": c["controlli"], "generato_il": c["generato_il"].isoformat()}
            v.save()
            consultazioni.registra(request, "registro_log_verifica_annuale", {"anno": anno, "esito": v.esito, "impronta": c["impronta"]})
            messages.success(request, f"Verifica {anno} registrata.")
            return redirect(reverse("security:registro_log_verifica") + f"?anno={anno}")
    if request.GET.get("pdf"):
        consultazioni.registra(request, "registro_log_verifica_pdf", {"anno": anno})
        resp = HttpResponse(report.pdf(c, esistente), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="verifica-amministratori-{anno}.pdf"'
        return resp
    consultazioni.registra(request, "registro_log_verifica_vista", {"anno": anno})
    return render(request, "registro_log/verifica.html", {
        "c": c, "anno": anno, "anni": list(range(oggi.year, 2019, -1))[:8], "esistente": esistente, "form": form,
        "puo_configurare": _puo_configurare(request), "storico": VerificaAnnuale.objects.all(),
    })


# ── Report ───────────────────────────────────────────────────────────────────


def report_pagina(request):
    """Un periodo (mese, trimestre, anno o dal/al), nove report in PDF ed Excel, invio programmato, report prodotti."""
    from . import reportistica
    from .models import InvioReport, ReportProdotto

    p = reportistica.scelta_periodo(request.GET)
    dal, al = p["dal"], p["al"]
    puo = _puo_configurare(request)
    conteggi = reportistica.conteggi(dal, al)
    invii = {i.codice: i for i in reportistica.invii()}
    elenco = [{"r": r, "n": conteggi.get(r.codice), "permesso": puo or not r.solo_chi_configura, "invio": invii[r.codice]}
              for r in reportistica.REPORT]
    sigilli = reportistica.sigilli_periodo(dal, al)
    prodotti = list(ReportProdotto.objects.all()[:30])
    for rp in prodotti:
        rep = reportistica.PER_CODICE.get(rp.codice)
        rp.scaricabile = bool(rp.file) and rep is not None and (puo or not rep.solo_chi_configura)
    return render(request, "registro_log/report.html", {
        "p": p, "dal": dal, "al": al, "oggi": timezone.localdate(), "tipi_periodo": reportistica.TIPI_PERIODO,
        "elenco": elenco, "puo_configurare": puo, "sigilli": sigilli,
        "sigilli_problemi": [x for x in sigilli["per_flusso"] if not x["ok"]],
        "prodotti": prodotti, "limite": reportistica.LIMITE,
        "frequenze": InvioReport.FREQUENZE, "invii_accesi": sum(1 for x in elenco if x["invio"].attivo),
        "mesi_file": reportistica.mesi_file(), "mesi_file_massimo": reportistica.mesi_file_massimo(),
    })


def report_scarica(request, codice: str):
    """Produce il report, lo conserva in :class:`ReportProdotto` (file nello storage privato) e lo scarica."""
    from . import reportistica

    rep = reportistica.PER_CODICE.get(codice)
    if rep is None:
        raise Http404
    if rep.solo_chi_configura and not _puo_configurare(request):
        return _nego()
    p = reportistica.scelta_periodo(request.GET)
    utente = _utente(request)
    prodotto = reportistica.produci(codice, p["dal"], p["al"], request.GET.get("formato") or rep.formati[0], utente,
                                    p["etichetta"])
    rp = reportistica.salva(prodotto, utente)
    consultazioni.registra(request, "registro_log_report", {
        "report": codice, "formato": prodotto["formato"], "dal": str(p["dal"]), "al": str(p["al"]),
        "periodo": p["etichetta"], "righe": prodotto["righe"], "impronta": prodotto["impronta"], "prodotto": rp.pk})
    resp = HttpResponse(prodotto["dati"], content_type=prodotto["content_type"])
    resp["Content-Disposition"] = f'attachment; filename="{prodotto["nome"]}"'
    return resp


def report_prodotto_scarica(request, pk: int):
    """Riscarica il file conservato di un report prodotto (stessi permessi del report)."""
    from . import reportistica
    from .models import ReportProdotto

    rp = get_object_or_404(ReportProdotto, pk=pk)
    rep = reportistica.PER_CODICE.get(rp.codice)
    if rep is None or (rep.solo_chi_configura and not _puo_configurare(request)):
        return _nego()
    if not rp.file:
        raise Http404("Il file di questo report non è più conservato: rigeneralo dallo stesso periodo.")
    consultazioni.registra(request, "registro_log_report_riscaricato", {
        "report": rp.codice, "prodotto": rp.pk, "dal": str(rp.dal), "al": str(rp.al), "impronta_file": rp.impronta_file})
    nome = reportistica.nome_file(rp.codice, rp.dal, rp.al, rp.formato)
    return FileResponse(rp.file.open("rb"), as_attachment=True, filename=nome,
                        content_type=reportistica.CONTENT_TYPE.get(rp.formato, "application/octet-stream"))


@require_POST
def report_invio(request, codice: str):
    """Salva l'invio programmato di un report (solo chi configura il SOC)."""
    from . import reportistica
    from .forms import InvioReportForm
    from .models import InvioReport

    if codice not in reportistica.PER_CODICE:
        raise Http404
    if not _puo_configurare(request):
        return _nego()
    inv = InvioReport.objects.filter(codice=codice).first() or InvioReport(codice=codice)
    form = InvioReportForm(request.POST, instance=inv, prefix=codice)
    titolo = reportistica.PER_CODICE[codice].titolo
    if form.is_valid():
        inv = form.save(commit=False)
        inv.aggiornato_da = _utente(request)
        inv.save()
        consultazioni.registra(request, "registro_log_report_invio", {
            "report": codice, "attivo": inv.attivo, "frequenza": inv.frequenza, "formato": inv.formato,
            "destinatari": reportistica.destinatari_invio(codice, inv.destinatari)[0]})
        messages.success(request, f"Invio di «{titolo}» {'acceso' if inv.attivo else 'spento'}.")
    else:
        errori = "; ".join(e for lista in form.errors.values() for e in lista)
        messages.error(request, f"Invio di «{titolo}» non salvato: {errori}")
    return redirect(reverse("security:registro_log_report") + "#invii")


# ── Conformità ───────────────────────────────────────────────────────────────


def conformita(request):
    """Requisiti R1-R17 con lo stato calcolato e il link alla prova; scarto degli orologi (R14)."""
    from . import orologi, stato

    f = stato.fatti()
    righe = stato.requisiti(f)
    return render(request, "registro_log/conformita.html", {
        "requisiti": righe, "conti": stato.conta_requisiti(righe), "orologi": orologi.tabella(),
        "soglia_orologi": orologi.SOGLIA_S,
    })


def conservazione(request):
    """Flussi, durate, finalità e base giuridica; scheda per il registro dei trattamenti; backup e ripristino."""
    from . import stato
    from .forms import ProvaRipristinoForm

    puo = _puo_configurare(request)
    imp = Impostazioni.corrente()
    form = ProvaRipristinoForm(initial={"eseguita_il": timezone.localdate()})
    if request.method == "POST":
        if not puo:
            return _nego()
        form = ProvaRipristinoForm(request.POST)
        if form.is_valid():
            prova = form.save(commit=False)
            prova.registrata_da = _utente(request)
            prova.save()
            consultazioni.registra(request, "registro_log_prova_ripristino", {"prova": prova.pk, "cosa": prova.cosa,
                                                                             "esito": prova.esito,
                                                                             "eseguita_il": str(prova.eseguita_il)})
            messages.success(request, "Prova di ripristino registrata.")
            return redirect(reverse("security:registro_log_conservazione") + "#backup")
    scheda = stato.trattamento(imp)
    formato = request.GET.get("export", "")
    if formato in ("pdf", "xlsx"):
        consultazioni.registra(request, "registro_log_scheda_trattamento", {"formato": formato})
        nome = f"scheda-trattamento-log-{timezone.localdate():%Y%m%d}"
        if formato == "xlsx":
            from core.excel_export import make_xlsx_response

            righe = [[k, v] for k, v in scheda["voci"]] + [[""]] + [
                [f"Flusso {r['etichetta']}", f"{r['contenuto']}. Finalità: {r['finalita']}. Base: {r['base']}. "
                                             f"Conservazione: {r['mesi']} mesi."] for r in scheda["flussi"]]
            return make_xlsx_response(filename=f"{nome}.xlsx", columns=["Voce", "Contenuto"], rows=righe,
                                      sheet_title="Trattamento", title="Scheda del trattamento: log di sistema",
                                      subtitle="Da riportare nel registro dei trattamenti del titolare (art. 30 GDPR)")
        from security.services.soc_pdf import _Doc

        d = _Doc("Scheda del trattamento: log di sistema", "Per il registro dei trattamenti (art. 30 GDPR)")
        d.facts(scheda["voci"], columns=1)
        d.section("Flussi dell'archivio")
        d.table(["Flusso", "Contenuto", "Finalità", "Base giuridica", "Mesi"],
                [[r["etichetta"], r["contenuto"], r["finalita"], r["base"], r["mesi"]] for r in scheda["flussi"]],
                widths=[1.4, 3.4, 2.4, 3.4, 0.8])
        resp = HttpResponse(d.build(), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{nome}.pdf"'
        return resp
    return render(request, "registro_log/conservazione.html", {
        "flussi": archivio.riepilogo_flussi(imp), "scheda": scheda, "backup": stato.backup(), "form": form,
        "puo_configurare": puo, "copia_configurata": bool((imp.copia_cartella or "").strip() or imp.copia_sharepoint),
        "imp": imp,
    })


# ── Server e virtualizzazione ────────────────────────────────────────────────


def infra(request):
    from . import infra as svc

    puo = _puo_configurare(request)
    modifica = None
    if request.GET.get("modifica", "").isdigit():
        modifica = ApparatoInfra.objects.filter(pk=int(request.GET["modifica"])).first()
    form = ApparatoForm(instance=modifica, initial={"tipo": ApparatoInfra.TIPO_VSPHERE, "porta": 443})
    if request.method == "POST":
        if not puo:
            return _nego()
        azione = request.POST.get("azione")
        if azione == "leggi":
            app = get_object_or_404(ApparatoInfra, pk=request.POST.get("id"))
            svc.leggi(app)
            app.refresh_from_db()
            if app.errore:
                messages.error(request, f"{app.nome}: {app.errore}")
            else:
                messages.success(request, f"{app.nome} letto: {len(app.problemi or [])} cose da guardare.")
            return redirect("security:registro_log_infra")
        form = ApparatoForm(request.POST, instance=modifica)
        if azione == "prova_connessione":
            if form.is_valid():
                esito = svc.prova_connessione(form.save(commit=False), form.cleaned_data.get("password") or "")
                (messages.success if esito["ok"] else messages.error)(request, esito["testo"])
            return render(request, "registro_log/infra.html", {
                "apparati": ApparatoInfra.objects.all(), "form": form, "modifica": modifica, "puo_configurare": puo,
            })
        if form.is_valid():
            obj = form.save(commit=False)
            if form.cleaned_data.get("password"):
                obj.password_cifrata = svc.cifra(form.cleaned_data["password"])
            obj.save()
            consultazioni.registra(request, "registro_log_apparato", {"apparato": obj.pk, "nome": obj.nome, "tipo": obj.tipo})
            messages.success(request, f"«{obj.nome}» salvato. Premere «Leggi ora» per la prima lettura.")
            return redirect("security:registro_log_infra")
    return render(request, "registro_log/infra.html", {
        "apparati": ApparatoInfra.objects.all(), "form": form, "modifica": modifica, "puo_configurare": puo,
    })


@require_POST
def infra_elimina(request, pk: int):
    if not _puo_configurare(request):
        return _nego()
    app = get_object_or_404(ApparatoInfra, pk=pk)
    consultazioni.registra(request, "registro_log_apparato_eliminato", {"apparato": app.pk, "nome": app.nome})
    app.delete()
    messages.success(request, "Apparato eliminato.")
    return redirect("security:registro_log_infra")


# ── Spazio e manutenzione ───────────────────────────────────────────────────

AZIONI_MANUTENZIONE = {
    "backup_db": "Backup del database avviato",
    "copia": "Copia sulla seconda copia avviata",
    "conservazione": "Conservazione avviata",
    "alleggerisci": "Alleggerimento del catalogo avviato",
    "ricataloga": "Catalogo in ricostruzione",
}


def manutenzione(request):
    from . import spazio
    from .models import OperazioneManutenzione

    puo = _puo_configurare(request)
    if request.method == "POST":
        if not puo:
            return _nego()
        tipo = request.POST.get("azione", "")
        if tipo not in AZIONI_MANUTENZIONE:
            return redirect("security:registro_log_manutenzione")
        parametri = {}
        if tipo == "alleggerisci":
            try:
                parametri["mesi"] = max(spazio.MESI_MINIMI_CATALOGO, int(request.POST.get("mesi") or 0))
            except ValueError:
                messages.error(request, "Indicare quanti mesi tenere nel catalogo.")
                return redirect("security:registro_log_manutenzione")
        elif tipo == "ricataloga":
            try:
                parametri["giorni"] = min(spazio.GIORNI_MASSIMI_RICATALOGO, max(1, int(request.POST.get("giorni") or 1)))
            except ValueError:
                parametri["giorni"] = 1
        op = spazio.avvia(tipo, _utente(request), parametri)
        if op is None:
            messages.warning(request, "Un'operazione dello stesso tipo è già in corso: il suo esito compare qui sotto.")
        else:
            consultazioni.registra(request, f"registro_log_manutenzione_{tipo}", {"operazione": op.pk, **parametri})
            messages.success(request, f"{AZIONI_MANUTENZIONE[tipo]}: l'esito compare in «Operazioni» qui sotto.")
        return redirect(reverse("security:registro_log_manutenzione") + "#operazioni")
    operazioni = list(OperazioneManutenzione.objects.all()[:40])
    from .ciclo import leggi_copia

    copia_oraria = leggi_copia()
    if copia_oraria.get("il"):
        copia_oraria["quando"] = datetime.fromisoformat(copia_oraria["il"])
    return render(request, "registro_log/manutenzione.html", {
        "db": spazio.database(), "arch": spazio.archivio_info(), "backup": spazio.ultimo_backup(),
        "operazioni": operazioni, "copia_oraria": copia_oraria, "in_corso": any(o.stato in ("attesa", "in_corso") for o in operazioni),
        "puo_configurare": puo, "mesi_minimi": spazio.MESI_MINIMI_CATALOGO, "giorni_massimi": spazio.GIORNI_MASSIMI_RICATALOGO,
    })


# ── Attività: diario della raccolta e consultazioni ────────────────────────

ETICHETTE_CONSULTAZIONI = {
    "registro_log_persona": "Ricerca in «Persona o PC» (indirizzo vecchio)",
    "registro_log_ricerca": "Ricerca nel catalogo",
    "registro_log_riga_letta": "Evento originale aperto",
    "registro_log_evento_aperto": "Evento aperto (riga d'archivio non più presente)",
    "registro_log_sigillo_scaricato": "Sigillo di un giorno scaricato",
    "registro_log_verifica_vista": "Verifica annuale consultata",
    "registro_log_consultazioni_viste": "Elenco delle consultazioni guardato",
    "registro_log_eventi_export": "Archivio scaricato",
    "registro_log_file_ads": "File degli amministratori consultati",
    "registro_log_file_ads_export": "File degli amministratori scaricati",
    "registro_log_cartelle_sensibili": "Cartelle sensibili cambiate",
    "registro_log_ricevuta_prova": "Ricevuta dei sigilli di prova mandata",
    "registro_log_indagine_aperta": "Indagine aperta",
    "registro_log_indagine_consultata": "Indagine consultata",
    "registro_log_indagine_export": "Indagine scaricata",
    "registro_log_archivio_visto": "Archivio consultato",
    "registro_log_archivio_tutto": "Archivio: righe originali di un giorno consultate",
    "registro_log_archivio_tutto_export": "Archivio: righe originali di un giorno scaricate",
    "registro_log_indagine_chiusa": "Indagine chiusa",
    "registro_log_indagine_prove_aggiungi": "Indagine: eventi aggiunti alle prove",
    "registro_log_indagine_prove_togli": "Indagine: eventi tolti dalle prove",
    "registro_log_indagine_verbale": "Verbale dell'indagine scaricato",
    "registro_log_scarica": "File dell'archivio scaricato",
    "registro_log_verifica_pdf": "Verbale della verifica scaricato",
    "registro_log_nomina_scaricata": "Lettera di nomina scaricata",
    "registro_log_report": "Report scaricato",
    "registro_log_scheda_trattamento": "Scheda del trattamento scaricata",
    "registro_log_scheda": "Riquadro del registro visto nella scheda PC o persona",
}


def attivita(request):
    from core.models import AuditLog

    from .models import AttivitaRaccolta

    puo = _puo_configurare(request)
    vista = request.GET.get("vista", "raccolta")
    if vista not in ("raccolta", "consultazioni", "modifiche") or (vista != "raccolta" and not puo):
        vista = "raccolta"
    giorni = request.GET.get("giorni") or "1"
    if giorni not in ("1", "7", "30"):
        giorni = "1"
    da = timezone.now() - timedelta(days=int(giorni))
    ctx = {"vista": vista, "giorni": giorni, "puo_configurare": puo, "periodi": (("1", "Ultime 24 ore"), ("7", "7 giorni"),
                                                                                  ("30", "30 giorni"))}
    if vista == "raccolta":
        qs = AttivitaRaccolta.objects.filter(quando__gte=da)
        tipo = request.GET.get("tipo", "")
        # «letture» = server + PC: lo stesso insieme della tessera «Letture con righe».
        tipi_letture = ("lettura", "pc")
        if tipo == "letture":
            qs = qs.filter(tipo__in=tipi_letture)
        elif tipo in dict(AttivitaRaccolta.TIPI):
            qs = qs.filter(tipo=tipo)
        else:
            tipo = ""
        esito = request.GET.get("esito", "")
        if esito in dict(AttivitaRaccolta.ESITI):
            qs = qs.filter(esito=esito)
        fonte = request.GET.get("fonte", "")
        if fonte.isdigit():
            qs = qs.filter(fonte_id=int(fonte))
        testo = (request.GET.get("q") or "").strip()
        if testo:
            qs = qs.filter(Q(sistema__icontains=testo) | Q(messaggio__icontains=testo))
        periodo = AttivitaRaccolta.objects.filter(quando__gte=da)
        ctx.update({
            "pagina": Paginator(qs.order_by("-quando", "-id"), 100).get_page(request.GET.get("pagina")),
            "tipo": tipo, "esito": esito, "fonte": fonte, "q": testo, "tipi": AttivitaRaccolta.TIPI,
            "esiti": AttivitaRaccolta.ESITI, "fonti": FonteLog.objects.all(),
            "riepilogo": {
                "letture": periodo.filter(tipo__in=tipi_letture).count(),
                "righe": periodo.filter(tipo__in=tipi_letture).aggregate(t=Sum("righe"))["t"] or 0,
                "errori": periodo.filter(esito="errore").count(),
                "avvii": periodo.filter(tipo="avvio").count(),
            },
        })
    else:
        if not request.GET.get("pagina"):
            consultazioni.registra(request, "registro_log_consultazioni_viste", {"vista": vista, "giorni": giorni})
        qs = AuditLog.objects.filter(modulo=MODULO, created_at__gte=da)
        if vista == "consultazioni":
            qs = qs.filter(azione__in=list(ETICHETTE_CONSULTAZIONI))
        else:
            qs = qs.exclude(azione__in=list(ETICHETTE_CONSULTAZIONI))
        chi = (request.GET.get("chi") or "").strip()
        if chi:
            qs = qs.filter(utente_display__icontains=chi)
        pagina = Paginator(qs.order_by("-created_at"), 100).get_page(request.GET.get("pagina"))
        righe = []
        for a in pagina:
            d = a.dettaglio if isinstance(a.dettaglio, dict) else {}
            righe.append({"quando": a.created_at, "chi": a.utente_display, "ip": a.ip_address,
                          "cosa": ETICHETTE_CONSULTAZIONI.get(a.azione) or a.azione.removeprefix("registro_log_").replace("_", " ").capitalize(),
                          "dettaglio": ", ".join(f"{k}: {v}" for k, v in d.items() if v not in ("", None, []))[:300]})
        ctx.update({"pagina": pagina, "righe": righe, "chi": chi})
    parametri = request.GET.copy()
    parametri.pop("pagina", None)
    ctx["parametri"] = parametri.urlencode()
    return render(request, "registro_log/attivita.html", ctx)
