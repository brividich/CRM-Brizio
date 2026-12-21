"""Completamento dei corsi per reparto: chi deve fare cosa e la griglia corso × reparto.

La percentuale conta solo le persone a cui il corso è richiesto:

- ``obbligatori``: gli obblighi del motore dei requisiti (gli stessi di scadenzario e cruscotto);
- ``online``: obblighi, assegnazioni e iscrizioni su corsi o lezioni online pubblicati;
- ``tutti``: gli obblighi più le assegnazioni e le iscrizioni alle lezioni online;
- ``iscritti``: qualsiasi corso, ma solo chi ci è dentro (iscritto a un'edizione, assegnato, iscritto
  all'e-learning o già a libretto): chi non è iscritto non conta, nemmeno se il corso gli è richiesto.

«In regola» = valido o una tantum, come la dashboard Formazione.
"""
from __future__ import annotations

from collections import defaultdict

VISTE = (("obbligatori", "Obbligatori"), ("online", "Online"), ("tutti", "Tutti"), ("iscritti", "Iscritti ai corsi"))
SPIEGA_VISTE = {
    "obbligatori": "Le persone a cui il corso è obbligatorio",
    "online": "Corsi e lezioni online: persone obbligate, assegnate o iscritte",
    "tutti": "Persone obbligate, assegnate o iscritte alle lezioni online",
    "iscritti": "Qualsiasi corso: solo le persone iscritte, assegnate o che l'hanno già fatto",
}
#: Quali righe mostra l'elenco sotto la griglia.
MOSTRA = (("manca", "Chi manca"), ("fatto", "Chi è in regola"), ("tutti", "Tutti"))
STATI_MANCA = ("SCADUTO", "IN_SCADENZA_30", "IN_SCADENZA_90", "MAI_FREQUENTATO")
STATI_REGOLA = ("VALIDO", "UNA_TANTUM")
SEGMENTI = {"VALIDO": "ok", "UNA_TANTUM": "ok", "IN_SCADENZA_90": "s90", "IN_SCADENZA_30": "s30",
            "SCADUTO": "ko", "MAI_FREQUENTATO": "mai"}
ORDINE_SEGMENTI = ("ok", "s90", "s30", "ko", "mai")
SENZA_REPARTO = "—"


def vista_valida(valore: str) -> str:
    valore = (valore or "").strip()
    return valore if valore in dict(VISTE) else "obbligatori"


def mostra_valido(valore: str) -> str:
    valore = (valore or "").strip()
    return valore if valore in dict(MOSTRA) else "manca"


def reparto_di(persona) -> str:
    return (persona.reparto or "").strip() or SENZA_REPARTO


def voci_richieste(vista: str, ctx, persone: dict) -> list:
    """Una ``VoceFormazione`` per ogni (persona, corso) richiesto nella vista scelta."""
    from . import requisiti

    if vista == "iscritti":
        return _iscritti(ctx, persone)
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
    from ..models_formazione import TrainingAssignment, TrainingEnrollment
    from .corsi_famiglia import radici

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
    return _voci_da_coppie(ctx, persone, coppie)


def _iscritti(ctx, persone: dict) -> list:
    """Tutti i corsi, solo per chi ci è dentro: edizioni, assegnazioni, e-learning, completamenti."""
    from ..models_formazione import TrainingAssignment, TrainingElearningEnrollment, TrainingEnrollment
    from . import requisiti
    from .corsi_famiglia import radici

    famiglia = radici()
    completamenti = requisiti.ultimi_completamenti(ctx, persone)
    coppie: dict[tuple[int, int], list] = {k: ["Già a libretto", None, True] for k in completamenti}

    def aggiungi(lid, corso_id, origine, entro, fatto):
        chiave = (ctx.canonico(lid), famiglia.get(corso_id, corso_id))
        if chiave[0] in persone:
            coppie[chiave] = [origine, entro, fatto]

    for lid, corso_id, stato in (
        TrainingElearningEnrollment.objects.order_by("pk").values_list("legacy_anagrafica_id", "corso_id", "stato")
    ):
        aggiungi(lid, corso_id, "Corso online", None, stato == "COMPLETATO")
    for lid, corso_id, entro, stato in (
        TrainingAssignment.objects.exclude(stato="ESONERATO").order_by("ciclo", "pk")
        .values_list("legacy_anagrafica_id", "corso_id", "due_date", "stato")
    ):
        aggiungi(lid, corso_id, "Assegnazione", entro, stato == "COMPLETATO")
    nomi_stato = dict(TrainingEnrollment.STATO_CHOICES)
    for lid, corso_id, codice, stato in (
        TrainingEnrollment.objects.exclude(stato="RITIRATO").exclude(sessione__stato="ANNULLATA").order_by("pk")
        .values_list("legacy_anagrafica_id", "sessione__corso_id", "sessione__codice_sessione", "stato")
    ):
        origine = f"Edizione {codice}" + ("" if stato in ("ISCRITTO", "COMPLETATO") else f" · {nomi_stato[stato]}")
        aggiungi(lid, corso_id, origine, None, stato == "COMPLETATO")
    return _voci_da_coppie(ctx, persone, coppie, completamenti, dismessi=True)


def _voci_da_coppie(ctx, persone: dict, coppie: dict, completamenti: dict | None = None, *,
                    dismessi: bool = False) -> list:
    """Le voci delle coppie persona × corso. Con ``dismessi`` un corso spento o archiviato resta
    per chi l'ha già fatto; a chi manca non si chiede più."""
    from . import requisiti
    from .training_deadline_service import _compute_stato

    if not coppie:
        return []
    corsi = _corsi({c for _p, c in coppie})
    if completamenti is None:
        completamenti = requisiti.ultimi_completamenti(ctx, persone)
    out = []
    for (pid, corso_id), (origine, entro, fatto) in coppie.items():
        corso = corsi.get(corso_id)
        if corso is None:
            continue
        spento = not corso.is_active or corso.stato == "ARCHIVIATO"
        if spento and not (dismessi and (pid, corso_id) in completamenti):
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


def _corsi(ids) -> dict:
    from ..reportistica.dati import filtra_in

    from ..models_formazione import TrainingCourse

    return {c.pk: c for c in filtra_in(TrainingCourse.objects.all(), "pk", ids)}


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


def solo_da_completare(griglia_dati: dict, corso_id: str = "") -> dict:
    """Vista «Iscritti ai corsi»: i corsi sono centinaia, la griglia tiene quelli con qualcuno da
    completare (o il solo corso scelto). ``n_corsi`` dice quanti sono in tutto."""
    righe = griglia_dati["righe"]
    if corso_id.isdigit():
        tenute = [r for r in righe if str(r["corso"].pk) == corso_id]
    else:
        tenute = [r for r in righe if r["totale"]["ok"] < r["totale"]["totale"]]
    return {**griglia_dati, "righe": tenute, "n_corsi": len(righe)}


def matrice(voci: list, persone: dict, reparto: str, *, solo_mancanti: bool = False) -> dict:
    """Un reparto: persone in riga (prima chi ha più corsi da fare), corsi in colonna.

    ``solo_mancanti`` tiene i corsi che almeno una persona del reparto deve ancora fare o rinnovare."""
    chiave = (reparto or "").casefold()
    per_persona: dict[int, dict[int, object]] = defaultdict(dict)
    corsi, da_fare = {}, defaultdict(int)
    for v in voci:
        persona = persone.get(v.persona)
        if persona is None or v.stato not in SEGMENTI or reparto_di(persona).casefold() != chiave:
            continue
        corsi[v.corso.pk] = v.corso
        per_persona[v.persona][v.corso.pk] = v
        da_fare[v.corso.pk] += v.stato in STATI_MANCA
    n_corsi = len(corsi)
    colonne = sorted((c for pk, c in corsi.items() if da_fare[pk] or not solo_mancanti),
                     key=lambda c: (-da_fare[c.pk], (c.titolo or "").casefold()))
    righe = []
    for pid, sue in per_persona.items():
        n = sum(1 for v in sue.values() if v.stato in STATI_MANCA)
        righe.append({"id": pid, "nome": persone[pid].nominativo, "mansione": (persone[pid].mansione or "").strip(),
                      "da_fare": n, "in_regola": len(sue) - n,
                      "celle": [{"voce": sue.get(c.pk), "seg": SEGMENTI[sue[c.pk].stato] if c.pk in sue else ""}
                                for c in colonne]})
    righe.sort(key=lambda r: (-r["da_fare"], r["nome"].casefold()))
    return {"reparto": reparto, "colonne": colonne, "righe": righe, "n_corsi": n_corsi}


# ── Andamento mensile ────────────────────────────────────────────────────────

VISTE_ANDAMENTO = ("obbligatori", "iscritti")
MESI_ANDAMENTO = 12


def salva_mese(oggi=None) -> int:
    """Conteggi per reparto del mese in corso, riscritti ogni notte: a fine mese resta l'ultimo giorno.
    Solo numeri, nessun nome."""
    from django.db import transaction
    from django.utils import timezone

    from ..models_solleciti import CoperturaMese
    from .training_eligibility import righe_gap_formativo

    mese = (oggi or timezone.localdate()).replace(day=1)
    nuove = []
    for vista in VISTE_ANDAMENTO:
        info: dict = {}
        righe_gap_formativo(vista=vista, info=info)
        g = griglia(info["voci"], info["persone"])
        if g["totale"] is None:
            continue
        for reparto, cella in [("", g["totale"])] + [(r["nome"], r["cella"]) for r in g["reparti"]]:
            nuove.append(CoperturaMese(mese=mese, vista=vista, reparto=reparto, totale=cella["totale"],
                                       in_regola=cella["ok"]))
    with transaction.atomic():
        CoperturaMese.objects.filter(mese=mese).delete()
        CoperturaMese.objects.bulk_create(nuove)
    return len(nuove)


def andamento(vista: str, reparto: str = "") -> dict | None:
    """Percentuale in regola per mese: l'azienda e ogni reparto (o quello scelto). None senza dati."""
    from ..models_solleciti import CoperturaMese

    if vista not in VISTE_ANDAMENTO:
        return None
    mesi = sorted(CoperturaMese.objects.filter(vista=vista).order_by("-mese")
                  .values_list("mese", flat=True).distinct()[:MESI_ANDAMENTO])
    if not mesi:
        return None
    dati: dict[str, dict] = defaultdict(dict)
    for r in CoperturaMese.objects.filter(vista=vista, mese__in=mesi):
        if not reparto or not r.reparto or r.reparto.casefold() == reparto.casefold():
            dati[r.reparto][r.mese] = r
    righe = []
    for nome in sorted(dati, key=lambda n: (bool(n), n.casefold())):
        valori = [dati[nome].get(m) for m in mesi]
        noti = [v.pct for v in valori if v is not None]
        righe.append({"nome": nome or "Azienda", "valori": valori,
                      "variazione": noti[-1] - noti[0] if len(noti) > 1 else None})
    return {"mesi": mesi, "righe": righe}
