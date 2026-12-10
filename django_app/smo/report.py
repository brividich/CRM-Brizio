"""Numeri della reportistica SMO: una funzione per metrica, usata da pagina, Excel e PDF.

Periodo: le SMO **emesse** tra ``da`` e ``a`` (data di emissione); le chiusure contano chi è stato
**chiuso** nel periodo (data della firma CQU). «Aperte» e «scadute» sono la situazione di adesso.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

from django.utils import timezone

from .models import SchedaModifica as SMO, nome_utente

S = SMO.Stato


def periodo_da_richiesta(get) -> tuple[date, date]:
    """``?da=&a=`` (AAAA-MM-GG); predefinito: ultimi 12 mesi fino a oggi."""
    oggi = timezone.localdate()
    try:
        a = date.fromisoformat(get.get("a") or "")
    except ValueError:
        a = oggi
    try:
        da = date.fromisoformat(get.get("da") or "")
    except ValueError:
        # Primo giorno di 11 mesi prima: 12 mesi di calendario compreso quello corrente.
        # (Con «- 335 giorni» da un mese di 31 giorni si tornava indietro di 12 mesi: 13 in tutto.)
        mese = a.year * 12 + a.month - 1 - 11
        da = date(mese // 12, mese % 12 + 1, 1)
    if da > a:
        da, a = a, da
    return da, a


def emesse(da: date, a: date):
    return SMO.objects.filter(emessa_il__date__gte=da, emessa_il__date__lte=a)


def chiuse(da: date, a: date):
    return SMO.objects.filter(stato=S.CHIUSA, verificata_il__date__gte=da, verificata_il__date__lte=a)


def _giorni(inizio, fine) -> float | None:
    if not inizio or not fine:
        return None
    return max(0.0, (fine - inizio).total_seconds() / 86400)


def _media(valori) -> float | None:
    v = [x for x in valori if x is not None]
    return round(sum(v) / len(v), 1) if v else None


def entro_scadenza(smo: SMO) -> bool | None:
    """Eseguita entro la scadenza? ``None`` se manca la scadenza o l'esecuzione."""
    if not smo.scadenza or not smo.eseguita_il:
        return None
    return timezone.localtime(smo.eseguita_il).date() <= smo.scadenza


def tempi(smo: SMO) -> dict:
    return {
        "esecuzione": _giorni(smo.emessa_il, smo.eseguita_il),
        "verifica": _giorni(smo.eseguita_il, smo.verificata_il),
        "totale": _giorni(smo.emessa_il, smo.verificata_il),
    }


def riepilogo(da: date, a: date) -> dict:
    oggi = timezone.localdate()
    em = list(emesse(da, a).select_related("esecutore", "eseguita_da"))
    ch = list(chiuse(da, a).select_related("esecutore", "eseguita_da"))
    aperte = SMO.objects.filter(stato__in=(S.DA_ESEGUIRE, S.DA_VERIFICARE))
    t = [tempi(s) for s in ch]
    in_tempo = [entro_scadenza(s) for s in ch]
    in_tempo = [x for x in in_tempo if x is not None]
    return {
        "da": da, "a": a,
        "emesse": len(em),
        "annullate": sum(1 for s in em if s.stato == S.ANNULLATA),
        "chiuse": len(ch),
        "aperte": aperte.count(),
        "da_eseguire": aperte.filter(stato=S.DA_ESEGUIRE).count(),
        "da_verificare": aperte.filter(stato=S.DA_VERIFICARE).count(),
        "scadute": aperte.filter(scadenza__lt=oggi).count(),
        "urgenti": aperte.filter(priorita=SMO.Priorita.URGENTE).count(),
        "senza_esecutore": aperte.filter(stato=S.DA_ESEGUIRE, esecutore__isnull=True).count(),
        "gg_esecuzione": _media(x["esecuzione"] for x in t),
        "gg_verifica": _media(x["verifica"] for x in t),
        "gg_totale": _media(x["totale"] for x in t),
        "pct_in_tempo": round(100 * sum(in_tempo) / len(in_tempo)) if in_tempo else None,
        "n_in_tempo_base": len(in_tempo),
        "pct_respinte": round(100 * sum(1 for s in ch if s.n_respinte) / len(ch)) if ch else None,
        "n_respinte": sum(1 for s in ch if s.n_respinte),
        "da_nc": sum(1 for s in em if s.nc_id),
        "da_cmm": sum(1 for s in em if s.cmm_programma),
        "per_origine": _per_origine(em),
        "per_tipologia": _per_tipologia(em),
        "per_pn": _top(Counter(s.pn for s in em)),
        "per_macchina": _top(Counter(s.macchina.strip().upper() for s in em if s.macchina.strip())),
        "per_esecutore": _per_esecutore(ch),
        "trend": trend_mensile(a),
    }


def _barre(conteggio: Counter, etichette: dict | None = None, limite: int | None = None) -> list[dict]:
    totale = sum(conteggio.values()) or 1
    massimo = max(conteggio.values(), default=0) or 1
    out = [{"chiave": k, "etichetta": (etichette or {}).get(k, k), "n": n, "pct": round(100 * n / totale),
            "larg": round(100 * n / massimo)} for k, n in conteggio.most_common(limite)]
    return out


def _per_origine(em) -> list[dict]:
    return _barre(Counter(s.origine for s in em), dict(SMO.Origine.choices))


def _per_tipologia(em) -> list[dict]:
    c = Counter()
    for s in em:
        for t in s.tipologie:
            c[t.lower()] += 1
    return _barre(c, {"attrezzatura": "Attrezzatura / utensili", "programma": "Programma", "ciclo": "Ciclo"})


def _top(conteggio: Counter, n: int = 10) -> list[dict]:
    return _barre(conteggio, limite=n)


def _per_esecutore(ch) -> list[dict]:
    gruppi: dict[str, list] = defaultdict(list)
    for s in ch:
        gruppi[nome_utente(s.eseguita_da) or "—"].append(s)
    out = []
    for nome, righe in gruppi.items():
        out.append({
            "nome": nome, "n": len(righe),
            "gg_esecuzione": _media(tempi(s)["esecuzione"] for s in righe),
            "respinte": sum(1 for s in righe if s.n_respinte),
            "in_tempo": sum(1 for s in righe if entro_scadenza(s)),
        })
    return sorted(out, key=lambda r: -r["n"])


def trend_mensile(a: date, mesi: int = 12) -> list[dict]:
    """Emesse e chiuse per mese, gli ultimi ``mesi`` fino al mese di ``a``."""
    inizio = a.replace(day=1)
    for _ in range(mesi - 1):
        inizio = (inizio - timedelta(days=1)).replace(day=1)
    em = Counter((d.year, d.month) for d in SMO.objects.filter(emessa_il__date__gte=inizio, emessa_il__date__lte=a)
                 .values_list("emessa_il", flat=True) if d)
    ch = Counter((d.year, d.month) for d in SMO.objects.filter(stato=S.CHIUSA, verificata_il__date__gte=inizio,
                                                                verificata_il__date__lte=a)
                 .values_list("verificata_il", flat=True) if d)
    out, cur = [], inizio
    for _ in range(mesi):
        k = (cur.year, cur.month)
        out.append({"etichetta": f"{cur.month:02d}/{str(cur.year)[2:]}", "emesse": em.get(k, 0), "chiuse": ch.get(k, 0)})
        cur = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
    massimo = max([max(r["emesse"], r["chiuse"]) for r in out] + [1])
    for r in out:
        r["h_emesse"] = round(100 * r["emesse"] / massimo)
        r["h_chiuse"] = round(100 * r["chiuse"] / massimo)
    return out


# ── Righe per gli export ────────────────────────────────────────────────────

COLONNE_EXPORT = ["N° SMO", "Stato", "Priorità", "Origine", "P/N", "ESP", "Denominazione", "OP", "Macchina", "Tipologia",
                  "Programma", "Rev. prima", "Rev. dopo", "Motivazione", "Descrizione", "Redattore", "Emessa il",
                  "Scadenza", "Esecutore", "Eseguita il", "Verificata da", "Verificata il", "Respinte",
                  "Giorni per eseguire", "Giorni per verificare", "Entro scadenza", "NC"]


def _dt(v) -> str:
    return timezone.localtime(v).strftime("%d/%m/%Y") if v else ""


def riga_export(s: SMO) -> list:
    t = tempi(s)
    es = entro_scadenza(s)
    return [s.numero, s.get_stato_display(), s.get_priorita_display(), s.get_origine_display(), s.pn, s.esponente,
            s.denominazione, s.op_titolo, s.macchina, ", ".join(s.tipologie), s.programmi_testo if len(s.elenco_programmi) > 1 else s.programma, s.revisione_prima,
            s.revisione_dopo, s.motivazione, s.descrizione, s.nome_redattore, _dt(s.emessa_il),
            s.scadenza.strftime("%d/%m/%Y") if s.scadenza else "", s.nome_esecutore, _dt(s.eseguita_il),
            s.nome_verificata_da, _dt(s.verificata_il), s.n_respinte,
            "" if t["esecuzione"] is None else round(t["esecuzione"], 1),
            "" if t["verifica"] is None else round(t["verifica"], 1),
            "" if es is None else ("Sì" if es else "No"), s.nc.protocollo if s.nc_id else ""]
