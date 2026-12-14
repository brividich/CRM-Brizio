"""Qualifiche e abilitazioni di una persona in un colpo d'occhio, e perché una qualifica non è richiesta.

Tre fonti diverse, che finora si guardavano in tre pagine:

- **qualifiche** possedute (``DipendenteQualifica``, vale la corrente per tipo): patentini,
  nomine, abilitazioni personali con scadenza;
- **processi MOD.128** (``AbilitazioneProcesso``): la persona è abilitata a un processo
  qualificato; non è una qualifica ma una certificazione di processo, con i suoi requisiti;
- **requisiti di oggi** (``requisiti.qualifiche_richieste``): le qualifiche che ruolo operativo,
  Mansionario, processi MOD.128 e mansione di rischio chiedono oggi alla persona.

«Non richiesta oggi» (scaduta o in scadenza ma nessuna regola la chiede) ha tre motivi diversi,
che prima finivano tutti sotto «ruolo lasciato» (:func:`motivo_non_richiesta`):

- ``cessato``: la persona ha lasciato l'azienda;
- ``senza_regola``: il tipo di qualifica non ha nessun «Serve a» (nessun ruolo, mansione,
  processo o mansione di rischio la chiede a nessuno);
- ``ruolo_lasciato``: la regola c'è, ma oggi la persona non ha più quel ruolo/mansione/processo.
"""
from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone

from ..reportistica.dati import filtra_in
from ..scadenze_soglie import GIORNI_PREAVVISO

CESSATO, SENZA_REGOLA, RUOLO_LASCIATO = "cessato", "senza_regola", "ruolo_lasciato"
NON_RINNOVARE = "non_rinnovare"
MOTIVI = {
    NON_RINNOVARE: ("Non più da rinnovare", "Segnata sulla scheda della persona: la qualifica resta nello storico, "
                                            "senza scadenze né promemoria. «Riattiva» la rimette da seguire."),
    CESSATO: ("Persona cessata", "Ha lasciato l'azienda: la qualifica resta nel fascicolo come storico."),
    SENZA_REGOLA: ("Nessuna regola «Serve a»",
                   "Questo tipo di qualifica non è collegato a nessun ruolo, mansione del Mansionario, processo "
                   "MOD.128 o mansione di rischio: oggi non è obbligatorio per nessuno. Se serve, collegalo da "
                   "«Serve a» nella scheda della qualifica."),
    RUOLO_LASCIATO: ("Ruolo lasciato", "La qualifica serve a un ruolo, una mansione o un processo che oggi la "
                                       "persona non ha più."),
}
# Etichetta dei filtri «non richieste» (scadenzario, export): prima diceva solo «(ruolo lasciato)».
ETICHETTA_FILTRO = "Non richieste oggi (cessati, senza regola o ruolo lasciato)"

VALIDA, IN_SCADENZA, SCADUTA, NON_RICHIESTA, MANCANTE = (
    "valida", "in_scadenza", "scaduta", "non_richiesta", "mancante")
ETICHETTE = {VALIDA: "Valida", IN_SCADENZA: "In scadenza", SCADUTA: "Scaduta",
             NON_RICHIESTA: "Non richiesta oggi", MANCANTE: "Manca"}
TONI = {VALIDA: "ok", IN_SCADENZA: "avviso", SCADUTA: "pericolo", NON_RICHIESTA: "spento", MANCANTE: "pericolo"}


def regole_per_tipo(tipo_ids=None) -> dict[int, list[str]]:
    """``{tipo_qualifica: [regole «Serve a»]}``: le stesse fonti di ``requisiti.qualifiche_richieste``.

    Un tipo che non compare non è chiesto da nessuna regola (motivo ``senza_regola``).
    """
    from ..models import RuoloQualifica, TipoQualifica, VoceMacchinaCatalogo

    filtro = None if tipo_ids is None else sorted({int(t) for t in tipo_ids})
    out: dict[int, list[str]] = {}

    def metti(tipo_id, testo):
        voci = out.setdefault(tipo_id, [])
        if testo not in voci:
            voci.append(testo)

    qs = RuoloQualifica.objects.filter(obbligatoria=True).select_related("ruolo")
    if filtro is not None:
        qs = qs.filter(qualifica_id__in=filtro)
    for rq in qs:
        metti(rq.qualifica_id, f"Ruolo «{rq.ruolo}»")
    qs = VoceMacchinaCatalogo.objects.filter(attiva=True, qualifica__isnull=False, mansione__isnull=False,
                                             mansione__attiva=True).select_related("mansione")
    if filtro is not None:
        qs = qs.filter(qualifica_id__in=filtro)
    for v in qs:
        metti(v.qualifica_id, f"Mansione «{v.mansione.nome}»")
    try:
        from ..models_mpq import RequisitoPersona

        qs = RequisitoPersona.objects.filter(attivo=True, tipo=RequisitoPersona.TIPO_QUALIFICA,
                                             tipo_qualifica__isnull=False).select_related("processo")
        if filtro is not None:
            qs = qs.filter(tipo_qualifica_id__in=filtro)
        for r in qs:
            if r.is_obbligo:
                metti(r.tipo_qualifica_id, f"Processo «{r.processo.nome}»")
    except Exception:  # pragma: no cover - modulo processi non migrato
        pass
    qs = TipoQualifica.objects.filter(mansioni_rischio__isnull=False).prefetch_related("mansioni_rischio").distinct()
    if filtro is not None:
        qs = qs.filter(pk__in=filtro)
    for t in qs:
        for m in t.mansioni_rischio.all():
            if m.is_active:
                metti(t.pk, f"Mansione di rischio «{m.nome}»")
    return out


def tipi_senza_regola() -> list:
    """Tipi di qualifica attivi che qualcuno possiede ma che nessuna regola «Serve a» chiede.

    Ogni ``TipoQualifica`` ha ``n_persone`` (persone con almeno una registrazione), dal più diffuso.
    Le loro scadute finiscono tutte in «Non richiesta oggi»: se sono obblighi (es. formazione
    lavoratori, addetti al primo soccorso) va configurato «Serve a» nella scheda della qualifica.
    """
    from django.db.models import Count

    from ..models import TipoQualifica

    regolati = set(regole_per_tipo())
    tipi = (TipoQualifica.objects.filter(is_active=True).exclude(pk__in=regolati)
            .annotate(n_persone=Count("assegnazioni__legacy_anagrafica_id", distinct=True))
            .filter(n_persone__gt=0).order_by("-n_persone", "nome"))
    return list(tipi)


def _tracce_passate(coppie, oggi: date) -> dict[tuple[int, int], list[str]]:
    """Per (persona, tipo): ruoli chiusi e abilitazioni MOD.128 non più attive che chiedevano la qualifica."""
    from ..models import DipendenteRuoloOperativo, RuoloQualifica

    tracce: dict[tuple[int, int], list[str]] = {}
    if not coppie:
        return tracce
    ids = sorted({lid for lid, _t in coppie})
    tipi = sorted({t for _l, t in coppie})
    ruoli_tipo: dict[int, set[int]] = {}
    for ruolo_id, tipo_id in RuoloQualifica.objects.filter(obbligatoria=True, qualifica_id__in=tipi).values_list(
            "ruolo_id", "qualifica_id"):
        ruoli_tipo.setdefault(ruolo_id, set()).add(tipo_id)
    if ruoli_tipo:
        for a in filtra_in(DipendenteRuoloOperativo.objects.filter(ruolo_id__in=sorted(ruoli_tipo))
                           .select_related("ruolo"), "legacy_anagrafica_id", ids):
            if not a.data_fine or a.data_fine >= oggi:
                continue
            for tipo_id in ruoli_tipo.get(a.ruolo_id, ()):
                if (a.legacy_anagrafica_id, tipo_id) in coppie:
                    tracce.setdefault((a.legacy_anagrafica_id, tipo_id), []).append(
                        f"Ruolo «{a.ruolo}» chiuso il {a.data_fine:%d/%m/%Y}")
    try:
        from ..models_mpq import AbilitazioneProcesso, RequisitoPersona

        proc_tipo: dict[int, set[int]] = {}
        for r in RequisitoPersona.objects.filter(attivo=True, tipo=RequisitoPersona.TIPO_QUALIFICA,
                                                 tipo_qualifica_id__in=tipi):
            if r.is_obbligo:
                proc_tipo.setdefault(r.processo_id, set()).add(r.tipo_qualifica_id)
        if proc_tipo:
            for ab in filtra_in(AbilitazioneProcesso.objects.filter(processo_id__in=sorted(proc_tipo))
                                .exclude(stato=AbilitazioneProcesso.STATO_ATTIVA).select_related("processo"),
                                "legacy_anagrafica_id", ids):
                for tipo_id in proc_tipo.get(ab.processo_id, ()):
                    if (ab.legacy_anagrafica_id, tipo_id) in coppie:
                        tracce.setdefault((ab.legacy_anagrafica_id, tipo_id), []).append(
                            f"Processo «{ab.processo.nome}»: abilitazione {ab.get_stato_display().lower()}")
    except Exception:  # pragma: no cover - modulo processi non migrato
        pass
    return tracce


def motivo_non_richiesta(coppie, *, oggi: date | None = None, regole: dict | None = None,
                         cessati: set | None = None) -> dict[tuple[int, int], dict]:
    """``{(persona, tipo): {"codice", "etichetta", "spiegazione", "dettaglio"}}`` per le coppie date.

    Le coppie sono le qualifiche già riconosciute «non richieste oggi»: qui si dice solo perché.
    Ordine dei motivi: persona cessata, poi tipo senza regola, poi ruolo lasciato.
    """
    from .in_forza import cessati_ids

    oggi = oggi or timezone.localdate()
    coppie = {(int(lid), int(t)) for lid, t in coppie}
    if not coppie:
        return {}
    regole = regole if regole is not None else regole_per_tipo({t for _l, t in coppie})
    cessati = cessati if cessati is not None else cessati_ids(oggi)
    da_spiegare = {c for c in coppie if c[0] not in cessati and c[1] in regole}
    tracce = _tracce_passate(da_spiegare, oggi)
    out: dict[tuple[int, int], dict] = {}
    from .requisiti import qualifiche_non_rinnovate
    non_rinnovare = qualifiche_non_rinnovate({lid for lid, _t in coppie}, oggi)
    for lid, tipo_id in coppie:
        if lid in cessati:
            codice, dettaglio = CESSATO, ""
        elif (lid, tipo_id) in non_rinnovare:
            codice, dettaglio = NON_RINNOVARE, ""
        elif tipo_id not in regole:
            codice, dettaglio = SENZA_REGOLA, ""
        else:
            codice = RUOLO_LASCIATO
            passato = tracce.get((lid, tipo_id))
            dettaglio = ("; ".join(passato) if passato
                         else "Serve a: " + ", ".join(regole[tipo_id]) + ". Oggi la persona non ne ha nessuno.")
        etichetta, spiegazione = MOTIVI[codice]
        out[(lid, tipo_id)] = {"codice": codice, "etichetta": etichetta, "spiegazione": spiegazione,
                               "dettaglio": dettaglio}
    return out


def _stato(scadenza: date | None, oggi: date) -> str:
    if scadenza is None:
        return VALIDA
    if scadenza < oggi:
        return SCADUTA
    if scadenza <= oggi + timedelta(days=GIORNI_PREAVVISO):
        return IN_SCADENZA
    return VALIDA


def _processi(ids: list[int], oggi: date) -> dict[int, list[dict]]:
    """Abilitazioni MOD.128 non dismesse, con lo stato della persona sul processo."""
    out: dict[int, list[dict]] = {}
    try:
        from ..models_mpq import AbilitazioneProcesso
        from .mpq_persone import contesto_processo, stato_persona
    except Exception:  # pragma: no cover
        return out
    per_processo: dict[int, list] = {}
    processi = {}
    for ab in filtra_in(AbilitazioneProcesso.objects.filter(nominativo_esterno="")
                        .exclude(stato=AbilitazioneProcesso.STATO_DISMESSA)
                        .select_related("processo").prefetch_related("ruoli_processo"),
                        "legacy_anagrafica_id", ids):
        per_processo.setdefault(ab.processo_id, []).append(ab)
        processi[ab.processo_id] = ab.processo
    for pid, abil in per_processo.items():
        try:
            ctx = contesto_processo(processi[pid], abil)
        except Exception:
            ctx = None
        for ab in abil:
            try:
                st = stato_persona(ab, oggi=oggi, contesto=ctx)
            except Exception:
                st = {"esito": "", "label": "", "operativa": ab.stato == AbilitazioneProcesso.STATO_ATTIVA,
                      "scadenza": None}
            attiva = ab.stato == AbilitazioneProcesso.STATO_ATTIVA
            if not attiva:
                tono = "spento"
            elif st.get("esito") in ("ko", "incompleto"):
                tono = "pericolo"
            elif st.get("scadenza") and st["scadenza"] <= oggi + timedelta(days=GIORNI_PREAVVISO):
                tono = "avviso"
            else:
                tono = "ok"
            out.setdefault(ab.legacy_anagrafica_id, []).append({
                "abilitazione": ab, "processo": ab.processo, "nome": ab.processo.nome,
                "stato": ab.get_stato_display() if not attiva else (st.get("label") or "Attiva"),
                "tono": tono, "scadenza": st.get("scadenza"), "operativa": bool(st.get("operativa")),
                "ruoli": [r.nome for r in ab.ruoli_processo.all()],
            })
    for voci in out.values():
        voci.sort(key=lambda v: v["nome"].casefold())
    return out


def quadro(legacy_ids, *, oggi: date | None = None) -> dict[int, dict]:
    """``{persona: {"qualifiche": [...], "processi": [...], "requisiti": [...], "conta": {...}}}``.

    - qualifiche: la corrente per tipo, con stato; scadute/in scadenza non richieste oggi hanno
      ``stato = non_richiesta`` e il ``motivo`` (:func:`motivo_non_richiesta`);
    - processi: abilitazioni MOD.128 non dismesse;
    - requisiti: le qualifiche che oggi le regole chiedono, con chi le chiede e se ci sono.
    """
    from . import abilitazioni
    from .requisiti import qualifiche_richieste

    oggi = oggi or timezone.localdate()
    ids = sorted({int(i) for i in legacy_ids if i})
    if not ids:
        return {}
    possedute = abilitazioni.correnti(legacy_ids=ids) if len(ids) < 2000 else {
        k: v for k, v in abilitazioni.correnti().items() if k[0] in set(ids)}
    richieste = qualifiche_richieste(ids, oggi=oggi)
    non_rich = {(lid, t) for (lid, t), q in possedute.items()
                if _stato(q.scadenza_utile(oggi), oggi) in (SCADUTA, IN_SCADENZA) and t not in richieste.get(lid, {})}
    motivi = motivo_non_richiesta(non_rich, oggi=oggi)
    processi = _processi(ids, oggi)

    out: dict[int, dict] = {lid: {"qualifiche": [], "processi": processi.get(lid, []), "requisiti": []}
                            for lid in ids}
    _ord = {SCADUTA: 0, MANCANTE: 0, IN_SCADENZA: 1, VALIDA: 2, NON_RICHIESTA: 3}
    for (lid, tipo_id), q in possedute.items():
        if lid not in out:
            continue
        stato = NON_RICHIESTA if (lid, tipo_id) in non_rich else _stato(q.scadenza_utile(oggi), oggi)
        out[lid]["qualifiche"].append({
            "q": q, "tipo": q.tipo, "nome": q.tipo.nome, "stato": stato, "etichetta": ETICHETTE[stato],
            "tono": TONI[stato], "scadenza": q.data_scadenza, "motivo": motivi.get((lid, tipo_id)),
            "blocco": q.blocco(oggi),
            "richiesta_da": richieste.get(lid, {}).get(tipo_id, []),
        })
    from ..models import TipoQualifica

    nomi_tipo = dict(TipoQualifica.objects.filter(
        pk__in=sorted({t for v in richieste.values() for t in v})).values_list("pk", "nome"))
    for lid, per_tipo in richieste.items():
        if lid not in out:
            continue
        for tipo_id, origini in per_tipo.items():
            q = possedute.get((lid, tipo_id))
            stato = MANCANTE if q is None else _stato(q.scadenza_utile(oggi), oggi)
            out[lid]["requisiti"].append({
                "tipo_id": tipo_id, "nome": nomi_tipo.get(tipo_id, f"#{tipo_id}"), "origini": list(origini),
                "stato": stato, "etichetta": ETICHETTE[stato], "tono": TONI[stato],
                "scadenza": q.data_scadenza if q else None,
            })
    for dato in out.values():
        dato["qualifiche"].sort(key=lambda v: (_ord[v["stato"]], v["nome"].casefold()))
        dato["requisiti"].sort(key=lambda v: (_ord[v["stato"]], v["nome"].casefold()))
        dato["conta"] = {
            "da_sistemare": sum(1 for r in dato["requisiti"] if r["stato"] in (SCADUTA, MANCANTE)),
            "in_scadenza": sum(1 for r in dato["requisiti"] if r["stato"] == IN_SCADENZA),
            "non_richieste": sum(1 for v in dato["qualifiche"] if v["stato"] == NON_RICHIESTA),
            "processi_ko": sum(1 for p in dato["processi"] if p["tono"] == "pericolo"),
        }
    return out
