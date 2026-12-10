"""Suggerimenti mentre si scrive nella Nuova SMO: P/N, OP, macchina, programma.

Fonti: catalogo P/N del Controllo dimensionale (``produzione.ArticoloPN``) più i P/N delle SMO già scritte,
tabella degli ordini di produzione (``core.ordini_produzione``), macchine di lavoro / CNC degli Asset (come
``assets.views_mtconnect._macchine``), programmi delle SMO dello stesso P/N. Solo letture; al massimo
``MAX`` voci per campo.
"""
from __future__ import annotations

from django.db.models import Case, IntegerField, Q, Value, When

from .models import SchedaModifica as SMO

MAX = 12
CAMPI = ("pn", "op", "macchina", "programma")


def _testo(valore) -> str:
    return str(valore or "").strip()[:100]


def _voce(valore: str, sub: str = "", **extra) -> dict:
    return {"valore": valore, "sub": sub, **extra}


def suggerisci(campo: str, q: str, pn: str = "") -> list[dict]:
    q, pn = _testo(q), _testo(pn)
    if campo == "pn":
        return _pn(q)
    if campo == "op":
        return _op(q, pn)
    if campo == "macchina":
        return _macchina(q)
    if campo == "programma":
        return _programma(q, pn)
    return []


def _pn(q: str) -> list[dict]:
    if len(q) < 2:
        return []
    from produzione.models import ArticoloPN

    prima = Case(When(pn__istartswith=q, then=Value(0)), default=Value(1), output_field=IntegerField())
    voci, visti = [], set()
    for a in ArticoloPN.objects.filter(pn__icontains=q).annotate(p=prima).order_by("p", "pn")[:MAX]:
        visti.add(a.pn.upper())
        voci.append(_voce(a.pn, " · ".join(x for x in (a.descrizione, a.cliente) if x)))
    if len(voci) < MAX:
        altri = (SMO.objects.filter(pn__icontains=q).values_list("pn", "denominazione").order_by("pn"))
        for p, den in altri:
            if p.upper() not in visti and len(voci) < MAX:
                visti.add(p.upper())
                voci.append(_voce(p, f"{den} · solo nelle SMO" if den else "solo nelle SMO"))
    return voci


def _op(q: str, pn: str) -> list[dict]:
    from core import ordini_produzione as op_db

    righe = op_db.cerca(q or pn, limite=200) if (len(q) >= 2 or len(pn) >= 2) else []
    if pn:
        righe = [r for r in righe if (r.get("pn") or "").upper() == pn.upper()] or (righe if q else [])
    return [_voce(r["op"], " · ".join(x for x in (r.get("pn"), r.get("stato"), r.get("capocommessa")) if x))
            for r in righe[:MAX]]


def _macchina(q: str) -> list[dict]:
    from assets.models import Asset

    qs = (Asset.objects.filter(Q(work_machine__isnull=False) | Q(asset_type__in=[Asset.TYPE_CNC, Asset.TYPE_WORK_MACHINE]))
          .exclude(status=Asset.STATUS_RETIRED))
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(asset_tag__icontains=q))
    return [_voce(a.name or a.asset_tag, a.asset_tag if a.name and a.asset_tag != a.name else "")
            for a in qs.order_by("name", "asset_tag")[:MAX]]


def _programma(q: str, pn: str) -> list[dict]:
    # Ogni programma di ogni SMO (anche gli «altri programmi», n.50): la riga 0 di SmoProgramma è il principale.
    from .models import SmoProgramma

    qs = SmoProgramma.objects.exclude(programma="").select_related("smo")
    if pn:
        qs = qs.filter(smo__pn__iexact=pn)
    if q:
        qs = qs.filter(programma__icontains=q)
    elif not pn:
        return []
    voci, visti = [], set()
    for p in qs.order_by("-smo__creata_il", "ordine").only(
            "programma", "revisione_prima", "revisione_dopo", "smo__stato", "smo__pn", "smo__numero", "smo__creata_il")[:200]:
        chiave = p.programma.upper()
        if chiave in visti:
            continue
        visti.add(chiave)
        fatta = p.smo.stato in (SMO.Stato.DA_VERIFICARE, SMO.Stato.CHIUSA) and p.revisione_dopo
        rev = p.revisione_dopo if fatta else p.revisione_prima
        voci.append(_voce(p.programma, f"rev. {rev} · ultima SMO {p.smo.numero}" if rev else f"ultima SMO {p.smo.numero}",
                          revisione=rev or ""))
        if len(voci) >= MAX:
            break
    if len(voci) < MAX:
        # Programmi delle SMO cartacee dell'archivio (dal nome del file scansionato).
        from .models import SmoCartacea

        carta = SmoCartacea.objects.filter(presente=True).exclude(programma="")
        if pn:
            carta = carta.filter(pn__iexact=pn)
        if q:
            carta = carta.filter(programma__icontains=q)
        for c in carta.order_by("-data_file").only("programma", "data_file", "pn")[:200]:
            if c.programma.upper() in visti:
                continue
            visti.add(c.programma.upper())
            voci.append(_voce(c.programma, f"SMO cartacea · file del {c.data_file:%d/%m/%Y}" if c.data_file
                              else "SMO cartacea", revisione=""))
            if len(voci) >= MAX:
                break
    return voci


def scheda_pn(pn: str, escludi_pk: int | None = None) -> dict:
    """Cosa sa il portale di un P/N: anagrafica, attrezzature AT e SMO aperte (per compilare e avvisare)."""
    pn = _testo(pn)
    if not pn:
        return {"trovato": False, "attrezzature": [], "smo_aperte": []}
    from produzione.models import ArticoloPN

    from .attrezzatura import per_pn

    art = ArticoloPN.objects.filter(pn__iexact=pn).first()
    aperte = (SMO.objects.filter(pn__iexact=pn, stato__in=[SMO.Stato.BOZZA, SMO.Stato.DA_ESEGUIRE, SMO.Stato.DA_VERIFICARE])
              .order_by("-creata_il"))
    if escludi_pk:
        aperte = aperte.exclude(pk=escludi_pk)
    return {
        "trovato": art is not None,
        "denominazione": art.descrizione if art else "",
        "revisione": art.revisione if art else "",
        "cliente": art.cliente if art else "",
        "attrezzature": [{"id": a.pk, "testo": f"{a.codice} — {a.descrizione}" if a.descrizione else a.codice}
                         for a in per_pn(pn)[:100]],
        "smo_aperte": [{"numero": s.numero, "stato": s.get_stato_display(), "descrizione": s.descrizione[:90],
                        "pk": s.pk} for s in aperte[:5]],
    }
