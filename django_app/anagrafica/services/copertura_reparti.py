"""Completamento dei corsi per reparto: chi deve fare cosa e la griglia corso × reparto.

La percentuale conta solo le persone a cui il corso è richiesto:

- ``obbligatori``: gli obblighi del motore dei requisiti (gli stessi di scadenzario e cruscotto);
- ``online``: obblighi, assegnazioni e iscrizioni su corsi o lezioni online pubblicati;
- ``tutti``: gli obblighi più le assegnazioni e le iscrizioni alle lezioni online.

«In regola» = valido o una tantum, come la dashboard Formazione.
"""
from __future__ import annotations

from collections import defaultdict

VISTE = (("obbligatori", "Obbligatori"), ("online", "Online"), ("tutti", "Tutti"))
SEGMENTI = {"VALIDO": "ok", "UNA_TANTUM": "ok", "IN_SCADENZA_90": "s90", "IN_SCADENZA_30": "s30",
            "SCADUTO": "ko", "MAI_FREQUENTATO": "mai"}
ORDINE_SEGMENTI = ("ok", "s90", "s30", "ko", "mai")
SENZA_REPARTO = "—"


def vista_valida(valore: str) -> str:
    valore = (valore or "").strip()
    return valore if valore in dict(VISTE) else "obbligatori"


def reparto_di(persona) -> str:
    return (persona.reparto or "").strip() or SENZA_REPARTO


def voci_richieste(vista: str, ctx, persone: dict) -> list:
    """Una ``VoceFormazione`` per ogni (persona, corso) richiesto nella vista scelta."""
    from . import requisiti

    voci = [v for v in requisiti.formazione(ctx, persone) if v.obbligatorio]
    if vista == "obbligatori":
        return voci
    voci += _assegnati_e_iscritti(ctx, persone, {(v.persona, v.corso.pk) for v in voci})
    if vista == "online":
        online = _corsi_online()
        voci = [v for v in voci if v.corso.pk in online]
    return voci


def _lezioni_pubblicate():
    from ..models_sessione_online import TrainingSessionOnline

    return TrainingSessionOnline.objects.filter(pubblicata_il__isnull=False).exclude(sessione__stato="ANNULLATA")


def _corsi_online() -> set[int]:
    from .corsi_famiglia import radici
    from .elearning_fruizione import corsi_pubblicati

    famiglia = radici()
    ids = set(corsi_pubblicati().values_list("pk", flat=True))
    ids |= set(_lezioni_pubblicate().values_list("sessione__corso_id", flat=True))
    return ids | {famiglia.get(i, i) for i in ids}


def _assegnati_e_iscritti(ctx, persone: dict, viste: set) -> list:
    """Assegnazioni e iscrizioni alle lezioni online che non sono già obblighi."""
    from ..models_formazione import TrainingAssignment, TrainingCourse, TrainingEnrollment
    from . import requisiti
    from .corsi_famiglia import radici
    from .training_deadline_service import _compute_stato

    famiglia = radici()
    # (persona, corso) → [origine, entro quando, già fatto secondo l'assegnazione o la lezione]
    coppie: dict[tuple[int, int], list] = {}

    def aggiungi(lid, corso_id, origine, entro, fatto):
        chiave = (ctx.canonico(lid), famiglia.get(corso_id, corso_id))
        if chiave[0] in persone and chiave not in viste:
            coppie[chiave] = [origine, entro, fatto]  # vale l'ultima: il ciclo più recente

    for lid, corso_id, entro, stato in (
        TrainingAssignment.objects.filter(stato__in=("ASSEGNATO", "IN_CORSO", "SCADUTO", "COMPLETATO"))
        .order_by("ciclo", "pk").values_list("legacy_anagrafica_id", "corso_id", "due_date", "stato")
    ):
        aggiungi(lid, corso_id, "Assegnazione", entro, stato == "COMPLETATO")
    for lid, corso_id, entro, stato, superata in (
        TrainingEnrollment.objects.filter(sessione__lezione_online__in=_lezioni_pubblicate())
        .exclude(stato="RITIRATO").order_by("pk")
        .values_list("legacy_anagrafica_id", "sessione__corso_id", "sessione__lezione_online__scadenza", "stato",
                     "avanzamento_online__superata_il")
    ):
        aggiungi(lid, corso_id, "Lezione online", entro, stato == "COMPLETATO" or superata is not None)
    if not coppie:
        return []
    corsi = {c.pk: c for c in TrainingCourse.objects.filter(pk__in={c for _p, c in coppie}, is_active=True)
             .exclude(stato="ARCHIVIATO")}
    completamenti = requisiti.ultimi_completamenti(ctx, persone)
    out = []
    for (pid, corso_id), (origine, entro, fatto) in coppie.items():
        corso = corsi.get(corso_id)
        if corso is None:
            continue
        v = requisiti.VoceFormazione(pid, corso, False, [origine])
        ultimo = completamenti.get((pid, corso_id))
        if ultimo is not None:
            v.completato, v.scadenza = ultimo
            v.stato, v.giorni = _compute_stato(ultimo[1], corso.validita_mesi, ctx.today)
        elif fatto:
            v.stato = "VALIDO"
        elif entro is not None:
            v.scadenza, v.giorni = entro, (entro - ctx.today).days
            if v.giorni < 0:
                v.stato = "SCADUTO"
        out.append(v)
    return out


def _cella(conta: dict) -> dict:
    totale = sum(conta.values())
    return {"totale": totale,
            "pct": conta["ok"] * 100 // totale,  # per difetto: 100% solo quando sono tutti in regola
            "scoperti": conta["ko"] + conta["mai"] + conta["s30"],
            "segmenti": [{"chiave": k, "n": conta[k], "perc": round(conta[k] * 100 / totale, 2)}
                         for k in ORDINE_SEGMENTI if conta[k]], **conta}


def griglia(voci: list, persone: dict) -> dict:
    """Righe = corsi, colonne = reparti (prima i più indietro), con i totali di riga e di colonna."""
    def vuoto():
        return dict.fromkeys(ORDINE_SEGMENTI, 0)

    celle, per_corso, per_reparto, tutto = defaultdict(vuoto), defaultdict(vuoto), defaultdict(vuoto), vuoto()
    corsi = {}
    for v in voci:
        persona, seg = persone.get(v.persona), SEGMENTI.get(v.stato)
        if persona is None or seg is None:
            continue
        rep = reparto_di(persona)
        corsi[v.corso.pk] = v.corso
        for c in (celle[(v.corso.pk, rep)], per_corso[v.corso.pk], per_reparto[rep], tutto):
            c[seg] += 1
    if not corsi:
        return {"reparti": [], "righe": [], "totale": None}
    reparti = sorted(({"nome": r, "cella": _cella(c)} for r, c in per_reparto.items()),
                     key=lambda x: (x["cella"]["pct"], -x["cella"]["scoperti"], x["nome"].casefold()))
    righe = [{"corso": corso, "totale": _cella(per_corso[pk]),
              "celle": [{"reparto": r["nome"],
                         "cella": _cella(celle[(pk, r["nome"])]) if (pk, r["nome"]) in celle else None}
                        for r in reparti]} for pk, corso in corsi.items()]
    righe.sort(key=lambda r: (-r["totale"]["scoperti"], r["totale"]["pct"], (r["corso"].titolo or "").casefold()))
    return {"reparti": reparti, "righe": righe, "totale": _cella(tutto)}
