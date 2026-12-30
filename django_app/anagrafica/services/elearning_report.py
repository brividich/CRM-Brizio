"""Reportistica e-learning per la Direzione: copertura, andamento, qualità dei contenuti.

Solo aggregazioni (nessuna query in ciclo):

- **copertura** degli obblighi su corsi e-learning pubblicati, per reparto e per
  mansione, dal motore unico dei requisiti (gli stessi numeri dello scadenzario);
- **completamenti** per mese, **ore** effettive (tempo accreditato dagli
  heartbeat), **punteggio medio** e **tempo medio** di completamento per corso;
- **domande più sbagliate** (dai tentativi inviati) per migliorare i contenuti;
- **registro** dei completamenti (chi, ciclo, versione, quando, tempo effettivo,
  tentativi, punteggio, impronta), base dell'export per l'audit.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from django.utils import timezone


def _corsi_pubblicati():
    from .elearning_fruizione import corsi_pubblicati
    return {c.pk: c for c in corsi_pubblicati()}


def copertura(*, reparto: str = "", corso_id: int | None = None) -> dict:
    """Percentuale di obblighi e-learning in regola, totale e per reparto/mansione."""
    from . import requisiti
    from .training_deadline_service import STATI_DA_GESTIRE

    corsi = _corsi_pubblicati()
    if corso_id:
        corsi = {k: v for k, v in corsi.items() if k == corso_id}
    ctx = requisiti.ambito()
    persone = {d.id: d for d in ctx._tutti() if d.data_cessazione is None and d.attivo_legacy and not d.esterno}
    if reparto:
        persone = {k: p for k, p in persone.items() if (p.reparto or "").casefold() == reparto.casefold()}
    per_reparto: dict[str, Counter] = defaultdict(Counter)
    per_mansione: dict[str, Counter] = defaultdict(Counter)
    per_persona: dict[int, list] = defaultdict(list)
    totale = Counter()
    if corsi and persone:
        for v in requisiti.formazione(ctx, persone):
            if v.corso.pk not in corsi or not v.obbligatorio:
                continue
            # «In regola» come la dashboard: valido o una tantum; in scadenza non lo è.
            ok = v.stato not in STATI_DA_GESTIRE
            p = persone[v.persona]
            for contatore in (totale, per_reparto[p.reparto or "—"], per_mansione[p.mansione or "—"]):
                contatore["obblighi"] += 1
                contatore["in_regola"] += ok
            per_persona[v.persona].append({"corso": v.corso, "stato": v.stato, "scadenza": v.scadenza, "ok": ok})

    def _righe(gruppi):
        out = [{"nome": k, "obblighi": c["obblighi"], "in_regola": c["in_regola"],
                "pct": round(100 * c["in_regola"] / c["obblighi"]) if c["obblighi"] else 0} for k, c in gruppi.items()]
        return sorted(out, key=lambda r: (r["pct"], r["nome"].casefold()))

    persone_righe = sorted(
        ({"legacy_id": pid, "nome": persone[pid].nominativo, "reparto": persone[pid].reparto,
          "mansione": persone[pid].mansione, "voci": voci, "mancanti": sum(1 for x in voci if not x["ok"])}
         for pid, voci in per_persona.items()),
        key=lambda r: (-r["mancanti"], r["nome"].casefold()),
    )
    return {
        "obblighi": totale["obblighi"], "in_regola": totale["in_regola"],
        "pct": round(100 * totale["in_regola"] / totale["obblighi"]) if totale["obblighi"] else 0,
        "per_reparto": _righe(per_reparto), "per_mansione": _righe(per_mansione), "persone": persone_righe,
    }


def andamento(mesi: int = 12, *, corso_id: int | None = None) -> dict:
    """Completamenti per mese, ore effettive, punteggio e tempo medi per corso.

    Una sola fonte: le righe del :func:`registro` dal giorno ``dal`` (e-learning con login e
    link aperto, senza completamenti annullati). La tessera «Completamenti (12 mesi)», la tabella
    per corso e le ore contano le stesse righe che il registro elenca.
    Con ``corso_id`` tutti i numeri sono del solo corso (filtro del cruscotto).
    """
    from datetime import date as _date

    dal = timezone.localdate() - timedelta(days=31 * mesi)
    righe = registro(corso_id=corso_id, dal=dal)
    conteggi: Counter = Counter()
    corsi: dict = {}
    secondi_tot = 0
    for r in righe:
        quando = timezone.localtime(r["data"]) if timezone.is_aware(r["data"]) else r["data"]
        conteggi[(quando.year, quando.month)] += 1
        secondi_tot += r.get("secondi") or 0
        c = corsi.setdefault(r["corso_id"], {"corso_id": r["corso_id"], "corso__titolo": r["corso"], "n": 0,
                                            "_punteggi": [], "_secondi": 0})
        c["n"] += 1
        c["_secondi"] += r.get("secondi") or 0
        if r.get("punteggio") not in ("", None):
            try:
                c["_punteggi"].append(float(r["punteggio"]))
            except (TypeError, ValueError):
                pass
    per_mese = [{"mese": _date(a, m, 1), "n": n} for (a, m), n in sorted(conteggi.items())]
    per_corso = []
    for c in sorted(corsi.values(), key=lambda x: (x["corso__titolo"] or "").casefold()):
        punteggi = c.pop("_punteggi")
        secondi = c.pop("_secondi")
        c["punteggio"] = round(sum(punteggi) / len(punteggi), 1) if punteggi else 0
        c["minuti_medi"] = round(secondi / c["n"] / 60) if c["n"] else 0
        per_corso.append(c)
    return {"per_mese": per_mese, "per_corso": per_corso, "ore_erogate": round(secondi_tot / 3600, 1),
            "totale_periodo": sum(m["n"] for m in per_mese), "dal": dal}


def domande_piu_sbagliate(limite: int = 10, ultimi: int = 2000) -> list[dict]:
    from ..models_formazione import TrainingQuizAttempt

    errori, totali, testi = Counter(), Counter(), {}
    for risposte in (TrainingQuizAttempt.objects.filter(stato="INVIATO").order_by("-pk")
                     .values_list("risposte_json", flat=True)[:ultimi]):
        for r in (risposte or {}).get("risposte", []):
            did = r.get("domanda_id")
            totali[did] += 1
            errori[did] += not r.get("giusta")
            testi.setdefault(did, r.get("domanda", ""))
    righe = [{"domanda_id": d, "testo": testi[d], "errori": errori[d], "risposte": totali[d],
              "pct_errori": round(100 * errori[d] / totali[d]) if totali[d] else 0}
             for d in totali if totali[d] >= 3]
    return sorted(righe, key=lambda r: (-r["pct_errori"], -r["risposte"]))[:limite]


def _risposte_aperte_registrate(*, corso_id: int | None = None, dal=None, al=None):
    """Quiz dal link aperto superati e abbinati il cui completamento a libretto (non annullato) è
    nato da quella risposta (nota «risposta #pk»): una riga per completamento. Una risposta che ha
    solo riusato un completamento nato altrove (aula, e-learning) non è un completamento in più."""
    import re

    from ..models_elearning import TrainingElearningRispostaAperta
    qs = TrainingElearningRispostaAperta.objects.filter(
        superato=True, record__isnull=False, record__annullato_il__isnull=True)
    if corso_id:
        qs = qs.filter(corso_id=corso_id)
    if dal:
        qs = qs.filter(inviato_il__date__gte=dal)
    if al:
        qs = qs.filter(inviato_il__date__lte=al)
    nate, visti = [], set()
    for pk, record_id, nota in qs.order_by("pk").values_list("pk", "record_id", "record__note"):
        if record_id in visti or not re.search(rf"risposta #{pk}\b", nota or ""):
            continue
        visti.add(record_id)
        nate.append(pk)
    return TrainingElearningRispostaAperta.objects.filter(pk__in=nate)


def registro(*, corso_id: int | None = None, dal=None, al=None) -> list[dict]:
    """Registro dei completamenti, difendibile in audit (dati già fotografati).

    Comprende i completamenti dal link aperto (quiz superato e abbinato alla persona)."""
    from ..models_elearning import TrainingElearningCompletamento
    from core import naming
    from core.legacy_anagrafica import fetch_anagrafica_rows

    qs = (TrainingElearningCompletamento.objects.filter(record__annullato_il__isnull=True)
          .select_related("enrollment__corso", "record").order_by("-creato_il"))
    if corso_id:
        qs = qs.filter(enrollment__corso_id=corso_id)
    if dal:
        qs = qs.filter(creato_il__date__gte=dal)
    if al:
        qs = qs.filter(creato_il__date__lte=al)
    righe = list(qs[:5000])
    aperte = list(_risposte_aperte_registrate(corso_id=corso_id, dal=dal, al=al)
                  .select_related("corso", "record", "partecipazione").order_by("-inviato_il")[:5000])
    ids = sorted({c.enrollment.legacy_anagrafica_id for c in righe} | {r.legacy_anagrafica_id for r in aperte
                                                                       if r.legacy_anagrafica_id})
    nomi = {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome")) for r in fetch_anagrafica_rows(ids=ids)} if ids else {}
    out = []
    for c in righe:
        v = c.verifica_json or {}
        quiz = v.get("quiz") or {}
        out.append({
            "data": c.creato_il, "dipendente": nomi.get(c.enrollment.legacy_anagrafica_id, f"#{c.enrollment.legacy_anagrafica_id}"),
            "legacy_id": c.enrollment.legacy_anagrafica_id, "corso": c.enrollment.corso.titolo,
            "codice": c.enrollment.corso.codice, "ciclo": c.enrollment.ciclo,
            "versione": c.enrollment.versione_label_snapshot or c.record.course_version_snapshot or "",
            "minuti_effettivi": round((v.get("secondi_effettivi") or 0) / 60),
            "secondi": int(v.get("secondi_effettivi") or 0), "corso_id": c.enrollment.corso_id,
            "slide": f"{v.get('slide_completate', '')}/{v.get('slide_totali', '')}",
            "tentativi": v.get("tentativi", ""), "punteggio": quiz.get("punteggio_pct", ""),
            "protocollo": c.record.numero_protocollo or "", "impronta": c.sha256[:16],
            "fonte": "E-learning",
        })
    for r in aperte:
        lid = r.legacy_anagrafica_id
        pa = r.partecipazione
        out.append({
            "data": r.inviato_il, "dipendente": nomi.get(lid, f"#{lid}"),
            "legacy_id": lid, "corso": r.corso.titolo, "codice": r.corso.codice, "ciclo": "",
            "versione": r.versione_corso or r.record.course_version_snapshot or "",
            "minuti_effettivi": round(((pa.secondi if pa else 0) or 0) / 60),
            "secondi": int((pa.secondi if pa else 0) or 0), "corso_id": r.corso_id,
            "slide": str(len(pa.slide_viste or {})) if pa else "",
            "tentativi": "", "punteggio": r.punteggio_pct if r.n_totali else "",
            "protocollo": r.record.numero_protocollo or "", "impronta": "link aperto",
            "fonte": "Link aperto",
        })
    out.sort(key=lambda x: x["data"], reverse=True)
    return out
