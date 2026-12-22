"""Pagina «Archivi» del Registro accessi (``/soc/registro-log/archivi/``)."""
from __future__ import annotations

import csv
import io
import json
from datetime import timedelta

from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from . import archivi, consulta, consultazioni, flussi, regole, silenzi, sezioni, spiegazioni
from .models import FonteLog, Indagine
from .permessi import puo_configurare


def _cella(v):
    """Un testo che Excel leggerebbe come formula (arriva dai log: lo scrive chiunque) resta testo."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t") else v


def scarica(request, *, formato: str, nome: str, titolo: str, colonne: list, righe: list, filtri: str) -> HttpResponse:
    adesso = timezone.localtime()
    chi = (request.user.get_username() or "")[:150]
    file = f"{nome}-{adesso:%Y%m%d-%H%M}"
    righe = [[_cella(v) for v in r] for r in righe]
    if formato == "xlsx":
        from core.excel_export import make_xlsx_response

        return make_xlsx_response(filename=f"{file}.xlsx", columns=colonne, rows=righe, sheet_title="Archivio", title=titolo,
                                  subtitle=f"Scaricato il {adesso:%d/%m/%Y %H:%M} da {chi}", filters_label=f"Filtri: {filtri}")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"{titolo}, scaricato il {adesso:%d/%m/%Y %H:%M} da {chi}"])
    w.writerow([f"Filtri: {filtri}"])
    w.writerow([])
    w.writerow([c.lower() for c in colonne])
    w.writerows(righe)
    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{file}.csv"'
    return resp


def _senza(request, *chiavi) -> str:
    p = request.GET.copy()
    for k in ("pagina", "export", "da", *chiavi):
        p.pop(k, None)
    return p.urlencode()


def pagina_archivi(request):
    a = archivi.ARCHIVI.get(request.GET.get("archivio") or "") or archivi.ARCHIVI["accessi"]
    f = consulta.filtri_da(request.GET)
    f.sezione = ""
    if f.categoria and a.codice != "sql" and f.categoria not in sezioni.categorie(a.codice):
        f.categoria = ""  # filtro rimasto da un altro archivio
    p = archivi.periodo_da(request.GET)
    tutto = request.GET.get("modo") == "tutto" and not a.riservato
    formato = request.GET.get("export") if request.GET.get("export") in ("csv", "xlsx") else ""
    configura = puo_configurare(request.user)
    ctx = {
        "a": a, "f": f, "p": p, "q": f.chi or f.testo, "tutto": tutto, "periodi": consulta.PERIODI, "esiti": consulta.ESITI,
        "puo_configurare": configura, "parametri": _senza(request), "parametri_archivio": _senza(request, "archivio", "categoria", "gruppo"),
        "parametri_modo": _senza(request, "modo", "evento", "ora"), "parametri_gruppo": _senza(request, "gruppo"),
    }
    if a.riservato:
        from .forms import IndagineForm

        ctx.update({
            "n": archivi.riservati(a, p),
            "form": IndagineForm(initial={"dal": p.dal, "al": p.al, "account": f.chi if f.tipo_chi == "account" else "",
                                          "soggetto": "pc" if f.tipo_chi in ("pc", "ip") else "persona",
                                          "filtro_testo": f.testo or (f.chi if f.tipo_chi in ("pc", "ip") else "")}) if configura else None,
            "aperte": Indagine.objects.filter(chiusa_il__isnull=True)[:20] if configura else [],
        })
    elif tutto:
        risposta = _tutto(request, a, ctx, formato)
        if risposta is not None:
            return risposta
    else:
        risposta = _puliti(request, a, f, p, ctx, formato)
        if risposta is not None:
            return risposta
    voci = archivi.elenco(f, p, con_numeri=not tutto)
    ctx["archivi"] = [v for v in voci if not v["a"].riservato]
    ctx["riservati"] = [v for v in voci if v["a"].riservato]
    return render(request, "registro_log/archivi.html", ctx)


def _puliti(request, a, f, p, ctx, formato):
    qs = archivi.eventi(a, f, p)
    testo = archivi.descrizione(a, f, p)
    if formato:
        righe = consulta.righe_export(qs)
        testo += f" · {len(righe)} righe" + (f" (prime {consulta.LIMITE_EXPORT})" if len(righe) >= consulta.LIMITE_EXPORT else "")
        consultazioni.registra(request, "registro_log_archivio_export", {"archivio": a.codice, "formato": formato,
                                                                         "filtri": testo[:500], "righe": len(righe)})
        return scarica(request, formato=formato, nome=f"registro-{a.codice}", titolo=f"Registro accessi · {a.etichetta}",
                       colonne=consulta.COLONNE_EXPORT, righe=righe, filtri=testo)
    if not request.GET.get("pagina"):
        consultazioni.registra(request, "registro_log_archivio_visto", {"archivio": a.codice, "filtri": testo[:500]})
    gruppo = request.GET.get("gruppo") if request.GET.get("gruppo") in dict(archivi.GRUPPI) else "evento"
    if gruppo == "evento":
        pagina = Paginator(qs.order_by("-quando", "-id"), 100).get_page(request.GET.get("pagina"))
        for e in pagina:
            e.host_breve = silenzi.nome_breve(e.host)
        totale = pagina.paginator.count
    else:
        totale = qs.count()
        pagina = Paginator(archivi.raggruppa(qs, gruppo), 100).get_page(request.GET.get("pagina"))
        chiave = {"ip_origine": "q"}.get(gruppo, gruppo)
        for g in pagina:
            valore = g[gruppo] or ""
            g["nome"] = regole.CATEGORIE.get(valore, (valore,))[0] if gruppo == "categoria" else valore
            par = request.GET.copy()
            for k in ("pagina", "gruppo", chiave):
                par.pop(k, None)
            par[chiave] = valore
            g["link"] = par.urlencode() if valore else ""
    categorie = sezioni.categorie(a.codice) if a.codice != "sql" else ()
    ctx.update({
        "pagina": pagina, "totale": totale, "gruppo": gruppo, "gruppi": archivi.GRUPPI, "descrizione_filtri": testo,
        "gruppo_etichetta": dict(archivi.GRUPPI)[gruppo].replace("Per ", "").capitalize(),
        "fonti": FonteLog.objects.all(),
        "categorie": sorted(((k, regole.CATEGORIE[k][0]) for k in categorie if k not in regole.CATEGORIE_RISERVATE),
                            key=lambda x: x[1]),
    })
    return None


def _tutto(request, a, ctx, formato):
    giorni = archivi.giorni_disponibili(a)
    giorno = archivi.data_da(request.GET.get("giorno")) or (giorni[-1] if giorni else timezone.localdate())
    testo = (request.GET.get("q") or "").strip()[:150]
    evento = (request.GET.get("evento") or "").strip()[:6]
    ora = (request.GET.get("ora") or "").strip()[:5]
    filtri = " · ".join(x for x in (f"Archivio: {a.etichetta}", f"Giorno: {giorno:%d/%m/%Y}", "tutte le righe originali",
                                    f"ID evento: {evento}" if evento else "", f"ricevute dalle {ora}" if ora else "",
                                    f"Testo cercato: {testo}" if testo else "") if x)
    if formato:
        lettura = archivi.leggi(a, giorno, testo=testo, evento=evento, ora=ora, limite=archivi.LIMITE_EXPORT_TUTTO,
                                secondi=archivi.SECONDI_EXPORT)
        filtri += f" · {len(lettura.righe)} righe"
        if lettura.prossima:
            filtri += (f" (prime {archivi.LIMITE_EXPORT_TUTTO}, ce ne sono altre)" if lettura.motivo == "pagina"
                       else " (ricerca fermata al tempo massimo: il giorno NON è completo)")
        consultazioni.registra(request, "registro_log_archivio_tutto_export", {
            "archivio": a.codice, "formato": formato, "filtri": filtri[:500], "righe": len(lettura.righe)})
        return scarica(request, formato=formato, nome=f"registro-{a.codice}-{giorno:%Y%m%d}-tutto",
                       titolo=f"Registro accessi · {a.etichetta}, righe originali", colonne=archivi.COLONNE_TUTTO,
                       righe=archivi.righe_export_tutto(lettura), filtri=filtri)
    da = request.GET.get("da") or ""
    lettura = archivi.leggi(a, giorno, testo=testo, evento=evento, ora=ora, da=da)
    if not da:
        consultazioni.registra(request, "registro_log_archivio_tutto", {"archivio": a.codice, "filtri": filtri[:500]})
    for r in lettura.righe:
        r["campi"] = spiegazioni.campi_leggibili(r["d"])
        r["json"] = json.dumps(r["d"], ensure_ascii=False, indent=2)
        r["flusso_nome"] = flussi.ETICHETTE.get(r["flusso"], r["flusso"])
    prima, dopo = giorno - timedelta(days=1), giorno + timedelta(days=1)
    ctx.update({
        "lettura": lettura, "giorno": giorno, "evento": evento, "ora": ora, "q": testo, "da": da, "descrizione_filtri": filtri,
        "primo": giorni[0] if giorni else None, "ultimo": giorni[-1] if giorni else None,
        "giorno_prima": prima if giorni and prima >= giorni[0] else None,
        "giorno_dopo": dopo if giorni and dopo <= giorni[-1] else None,
        "parametri_giorno": _senza(request, "giorno"), "secondi": archivi.SECONDI_TUTTO,
        # Le righe di prima dei flussi non dicono a quale amministratore appartengono.
        "solo_storico": a.codice == "amministratori" and not lettura.file,
    })
    return None
