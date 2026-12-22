"""Pezzi della pagina Archivi (``views.eventi``): righe originali di un giorno, archivi riservati, file da scaricare."""
from __future__ import annotations

import csv
import io
import json
from datetime import timedelta

from django.http import HttpResponse
from django.utils import timezone

from . import archivi, consulta, consultazioni, flussi, spiegazioni
from .models import Indagine


def cella(v):
    """Un testo che Excel leggerebbe come formula (arriva dai log: lo scrive chiunque) resta testo."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t") else v


def scarica(request, *, formato: str, nome: str, titolo: str, colonne: list, righe: list, filtri: str) -> HttpResponse:
    adesso = timezone.localtime()
    chi = (request.user.get_username() or "")[:150]
    file = f"{nome}-{adesso:%Y%m%d-%H%M}"
    righe = [[cella(v) for v in r] for r in righe]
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


def riservato(a, f, puo: bool, n: int) -> dict:
    """File, stampe e USB: quanti sono, le indagini aperte e il modulo per aprirne una coi dati della ricerca."""
    from .forms import IndagineForm

    if not puo:
        return {"n": n}
    pc = f.tipo_chi in ("pc", "ip")
    oggi = timezone.localdate()
    dal, al = (f.dal, f.al) if f.giorni == "date" else (oggi - timedelta(days=int(f.giorni)), oggi)
    return {"n": n, "aperte": Indagine.objects.filter(chiusa_il__isnull=True)[:20],
            "form": IndagineForm(initial={"dal": dal, "al": al, "account": f.chi if f.tipo_chi == "account" else f.account,
                                          "soggetto": "pc" if pc else "persona", "filtro_testo": f.chi if pc else f.testo})}


def righe_originali(request, a, ctx, senza):
    """«Mostra tutto»: le righe del file di un giorno. Riempie ``ctx`` o risponde col file da scaricare."""
    formato = request.GET.get("export") if request.GET.get("export") in ("csv", "xlsx") else ""
    giorni = archivi.giorni_disponibili(a)
    giorno = consulta.data_da(request.GET.get("giorno")) or (giorni[-1] if giorni else timezone.localdate())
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
        return scarica(request, formato=formato, nome=f"registro-{a.codice or 'tutti'}-{giorno:%Y%m%d}-tutto",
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
        "parametri_giorno": senza("giorno"), "secondi": archivi.SECONDI_TUTTO,
        # Le righe di prima dei flussi non dicono a quale amministratore appartengono.
        "solo_storico": a.codice == "amministratori" and not lettura.file,
    })
    return None
