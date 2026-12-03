"""Tool live «Dati dei report»: l'Assistente calcola un modello della Reportistica.

Quando la domanda nomina un modello di report salvato (es. «titoli di studio»),
il tool lo compone con lo stesso motore della pagina «Genera» e con i permessi
di chi chiede, poi passa all'AI indicatori, tabelle e note: la risposta porta
i numeri veri, non solo il link.

Confini (fail-closed):
- serve ``anagrafica.reportistica.view``, come per aprire il report;
- le sezioni negate dal motore restano negate (il motore le marca ``negata``);
- fuori dall'AI anche le sezioni escluse da «Chiedi un report» (``in_chat=False``,
  dati retributivi), quelle con un permesso ulteriore (dati sanitari e simili)
  e le colonne riservate (dati personali estesi): l'AI dice che sono nel report
  e manda alla pagina;
- tabelle tagliate a ``MAX_RIGHE`` righe per sezione, scritto nel testo;
- audit solo metadati (modello, sezioni, righe), mai i valori.
"""
from __future__ import annotations

import logging
import re
import unicodedata

logger = logging.getLogger(__name__)

MAX_RIGHE = 150
MAX_MODELLI = 2
_PAROLE_VUOTE = {
    "report", "reports", "modello", "elenco", "lista", "del", "della", "delle", "dei", "degli", "di",
    "da", "per", "con", "the", "and", "una", "uno", "gli", "le", "il", "lo", "la", "in", "su", "al",
    "allo", "alla", "ai", "agli", "alle", "personale", "documento",
}


def _norm(testo: str) -> str:
    testo = unicodedata.normalize("NFKD", str(testo or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", testo.lower()).strip()


def _radici(testo: str) -> list[str]:
    """Parole significative ridotte a radice (singolare/plurale: «titolo» = «titoli»)."""
    out = []
    for p in _norm(testo).split():
        if len(p) < 3 or p in _PAROLE_VUOTE:
            continue
        out.append(p[:-1] if len(p) > 4 else p)
    return out


def modelli_nominati(prompt: str, modelli) -> list:
    """Modelli il cui nome compare per intero (tutte le parole) nella domanda, i più specifici prima."""
    parole_domanda = _radici(prompt)
    if not parole_domanda:
        return []
    trovati = []
    for m in modelli:
        radici = _radici(m.nome)
        if radici and all(any(d.startswith(r) for d in parole_domanda) for r in radici):
            trovati.append((len(radici), m))
    trovati.sort(key=lambda t: (-t[0], t[1].nome))
    return [m for _n, m in trovati[:MAX_MODELLI]]


def _sezione_fuori_ai(sezione) -> str:
    if sezione is None:
        return ""
    if not getattr(sezione, "in_chat", True):
        return "dati retributivi"
    if getattr(sezione, "permesso", None) is not None:
        return "dati con un permesso ulteriore (es. sanitari)"
    return ""


def testo_documento(documento, url: str) -> tuple[str, dict]:
    """Il documento composto in testo per l'AI, più i metadati per l'audit."""
    from anagrafica.reportistica.motore import fmt

    righe = [
        f"REPORT «{documento.titolo}»" + (f" – {documento.sottotitolo}" if documento.sottotitolo else ""),
        f"Periodo: {documento.periodo_label} · Perimetro: {documento.perimetro_label} · "
        f"Persone nel perimetro: {documento.n_persone}",
        f"Calcolato ora con i permessi di chi chiede. Apri nel portale: {url}",
    ]
    meta = {"sezioni": 0, "righe": 0, "omesse": 0, "tagliate": 0}
    for e in documento.elementi:
        if e.tipo == "testo" and e.paragrafi:
            righe.append(f"\n## {e.titolo}" if e.titolo else "")
            righe.extend(testo for _tipo, testo in e.paragrafi)
            continue
        if e.tipo in ("negata", "errore"):
            meta["omesse"] += 1
            motivo = "non hai i permessi per questi dati" if e.tipo == "negata" else "non calcolabile ora"
            righe.append(f"\n## {e.titolo}\nSezione omessa: {motivo}.")
            continue
        if e.tipo != "sezione":
            continue
        fuori = _sezione_fuori_ai(e.sezione)
        if fuori:
            meta["omesse"] += 1
            righe.append(f"\n## {e.titolo}\nSezione presente nel report ma non letta dall'Assistente "
                         f"({fuori}): aprila dal link.")
            continue
        meta["sezioni"] += 1
        righe.append(f"\n## {e.titolo}")
        righe.extend(testo for _tipo, testo in e.paragrafi)
        if e.mostra_indicatori and e.risultato is not None and e.risultato.kpis:
            righe.append("Indicatori: " + " · ".join(
                f"{k.label}: {fmt(k.value)}" + (f" ({k.hint})" if k.hint else "") for k in e.risultato.kpis))
        if e.mostra_tabella:
            riservate = {k for k, _g in (getattr(e.sezione, "colonne_riservate", ()) or ())}
            indici = [i for i, (k, _l) in enumerate(e.colonne) if k not in riservate]
            if len(indici) < len(e.colonne):
                righe.append("Colonne con dati personali estesi non lette dall'Assistente: sono nel report.")
            intestazione = [e.colonne[i][1] for i in indici]
            totale = e.n_righe
            meta["righe"] += totale
            if totale:
                righe.append(f"Tabella ({totale} righe): " + " | ".join(intestazione))
            scritte = 0
            for g in e.gruppi:
                if scritte >= MAX_RIGHE:
                    break
                if g.etichetta and g.righe:
                    righe.append(f"[{g.etichetta}]")
                for r in g.righe:
                    if scritte >= MAX_RIGHE:
                        break
                    celle = r.celle
                    righe.append("- " + " | ".join(celle[i][0] for i in indici if i < len(celle)))
                    scritte += 1
            if totale > scritte:
                meta["tagliate"] += 1
                righe.append(f"(Mostrate qui le prime {scritte} righe su {totale}: il resto è nel report dal link.)")
            elif not totale:
                righe.append("Nessuna riga nel perimetro e nel periodo.")
        for nota in e.note:
            righe.append(f"Nota: {nota}")
    return "\n".join(r for r in righe if r is not None), meta


def report_dati_context(request, prompt: str):
    from .tools import RuntimeContext

    testo = _norm(getattr(request, "ai_prompt_raw", None) or prompt)
    try:
        from anagrafica.models import ReportModello
    except Exception:
        return RuntimeContext()
    try:
        modelli = list(ReportModello.objects.filter(is_active=True).only("pk", "nome"))
    except Exception:
        logger.warning("tool_report: modelli non leggibili", exc_info=True)
        return RuntimeContext()
    nominati = modelli_nominati(testo, modelli)
    if not nominati:
        return RuntimeContext()

    header = "DATI LIVE PORTALE - REPORT DELLA REPORTISTICA"
    from anagrafica.reportistica.permessi import can_view

    try:
        consentito = bool(getattr(getattr(request, "user", None), "is_authenticated", False)) and can_view(request)
    except Exception:
        consentito = False
    if not consentito:
        return RuntimeContext(
            text=(f"{header}\nEsito autorizzazione: negato. Il report «{nominati[0].nome}» esiste ma serve il "
                  "permesso della Reportistica per vederne i dati; invita a chiederlo."),
            sources=("tool:report:accesso-negato",),
            audit={"tool": "report_dati", "allowed": False, "reason": "missing_reportistica_view"},
        )

    from django.urls import reverse

    from anagrafica.reportistica import motore

    parti, fonti, audit_modelli = [header], [], []
    for m in nominati:
        try:
            modello = ReportModello.objects.prefetch_related("blocchi").get(pk=m.pk, is_active=True)
            documento = motore.componi(modello, motore.Parametri.dal_modello(modello), request)
            url = reverse("anagrafica:reportistica_genera", args=[modello.pk])
            testo_doc, meta = testo_documento(documento, url)
        except Exception:
            logger.exception("tool_report: report %s non calcolabile", m.pk)
            parti.append(f"Report «{m.nome}»: non calcolabile in questo momento.")
            continue
        parti.append(testo_doc)
        fonti.append(f"tool:report:{modello.pk}")
        audit_modelli.append({"modello": modello.pk, **meta})
    return RuntimeContext(
        text="\n\n".join(parti),
        sources=tuple(fonti) or ("tool:report:errore",),
        audit={"tool": "report_dati", "allowed": True, "modelli": audit_modelli},
    )
