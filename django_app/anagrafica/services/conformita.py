"""Fascicolo di conformità dipendente — "è in regola con la sua mansione?".

Aggrega in un semaforo unico quattro domini già gestiti dai rispettivi moduli:

- **Formazione obbligatoria** e **visite mediche**: dal motore unico
  ``services.requisiti`` (requisiti da mansione e rischi, area, ruoli operativi,
  regole in vigore, protocollo sanitario, processi MOD.128; stato alla data;
  visite per famiglia con il ricalcolo prudente della periodicita'). Prima la
  formazione leggeva la cache ``TrainingDeadline`` mai ricalcolata e le visite
  solo i ruoli operativi, valutate per tipo.
- **Qualifiche professionali**: qualifica corrente per persona e tipo.
- **DPI**: consegne per categoria obbligatoria da mansionario (stessa logica
  del report conformità del modulo ``dpi``; import difensivo, il modulo può
  non essere migrato in dev).

Esiti per dominio: ``ok`` / ``warn`` (in scadenza **o mancante**) / ``ko``
(record esistente e scaduto) / ``na`` (nessun requisito).
Il semaforo complessivo è il peggiore dei domini applicabili.

Un corso obbligatorio mai frequentato o una qualifica richiesta mai conseguita
valgono ``warn`` con dettaglio «mancante» (stessa regola della lente idoneità):
un obbligo non adempiuto non è «in regola». Solo un record realmente scaduto
vale ``ko``. Visite e DPI mai registrati restano ``na`` (dato popolato dai
rispettivi moduli).

Soglie «in scadenza»: formazione e qualifiche ``scadenze_soglie.GIORNI_PREAVVISO``
(90 giorni), visite mediche e DPI ``SOGLIA_WARN_GIORNI`` (60).

Privacy: per le visite mediche i dettagli (nomi tipologia) sono inclusi solo
se ``include_visite_dettaglio=True`` — il chiamante deve passarci l'esito di
``_can_view_visite_mediche``. Esito e prescrizioni non sono MAI esposti qui.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Iterable

from django.utils import timezone

from . import mansionario
from ..models import DipendenteQualifica, VisitaMedica

ESITO_OK = "ok"
ESITO_WARN = "warn"
ESITO_KO = "ko"
ESITO_NA = "na"

_PESO = {ESITO_NA: 0, ESITO_OK: 1, ESITO_WARN: 2, ESITO_KO: 3}

# Visite mediche e DPI: preavviso proprio. Formazione e qualifiche usano la soglia
# unica del modulo (``scadenze_soglie.GIORNI_PREAVVISO``).
SOGLIA_WARN_GIORNI = 60


def _peggiore(esiti: Iterable[str]) -> str:
    esiti = list(esiti)
    if not esiti:
        return ESITO_NA
    return max(esiti, key=lambda e: _PESO.get(e, 0))


def _dominio(esito: str, dettagli: list[str], voci: list[dict] | None = None) -> dict[str, Any]:
    return {"esito": esito, "dettagli": dettagli, "voci": voci or []}


# Stato di una voce da sistemare (elenco «Da fare» della scheda dipendente, 16/12/2026).
MANCANTE = "mancante"
SCADUTO = "scaduto"
IN_SCADENZA = "in_scadenza"
BLOCCATA = "bloccata"  # qualifica sospesa o revocata

_PESO_VOCE = {IN_SCADENZA: 1, MANCANTE: 2, SCADUTO: 3, BLOCCATA: 3}


def _voce(dominio: str, nome: str, stato: str, data=None, origini=None, nota: str = "") -> dict[str, Any]:
    """Una cosa da sistemare: dominio (formazione/visite/qualifiche/dpi), nome, stato, data, origini."""
    return {"dominio": dominio, "nome": nome, "stato": stato, "data": data,
            "origini": list(dict.fromkeys(origini or [])), "nota": nota}


def _persone(legacy_ids: list[int], mansioni_per_legacy: dict[int, str] | None = None, ctx=None):
    """(contesto, ``{id richiesto: Dipendente}``) dal motore unico.

    Gli id richiesti vengono ricondotti alla persona (anagrafiche doppie). Con
    ``mansioni_per_legacy`` si simula un'altra mansione (cambio mansione): i
    requisiti seguono la mansione indicata, il resto resta quello della persona.
    """
    from dataclasses import replace

    from anagrafica.reportistica.dati import Dipendente

    from . import requisiti

    # ``ctx`` condiviso fra i domini dello stesso calcolo: il contesto tiene in cache
    # l'elenco dei dipendenti, prima ricaricato per formazione, qualifiche e idoneità.
    ctx = ctx or requisiti.ambito()
    tutti = {d.id: d for d in ctx._tutti()}
    out = {}
    for lid in legacy_ids:
        pid = ctx.canonico(lid)
        persona = tutti.get(pid) or Dipendente(id=pid, nominativo=f"Dipendente #{pid}")
        if mansioni_per_legacy and lid in mansioni_per_legacy:
            persona = replace(persona, mansione=(mansioni_per_legacy.get(lid) or "").strip())
        out[lid] = persona
    return ctx, out


def _per_persona(voci, richiesti: dict) -> dict[int, list]:
    """Voci del motore raggruppate per id richiesto (piu' id possono puntare alla stessa persona)."""
    per_pid: dict[int, list] = {}
    for v in voci:
        per_pid.setdefault(v.persona, []).append(v)
    return {lid: per_pid.get(p.id, []) for lid, p in richiesti.items()}


def _voci_formazione(ctx, richiesti: dict) -> dict[int, list]:
    from . import requisiti

    persone = {p.id: p for p in richiesti.values()}
    return _per_persona([v for v in requisiti.formazione(ctx, persone) if v.obbligatorio], richiesti)


def _voci_visite(ctx, richiesti: dict) -> dict[int, list]:
    from . import requisiti

    persone = {p.id: p for p in richiesti.values()}
    return _per_persona([v for v in requisiti.visite(ctx, persone) if v.richiesta], richiesti)


def _formazione_batch(legacy_ids: list[int], voci: dict[int, list] | None = None) -> dict[int, dict[str, Any]]:
    if voci is None:
        ctx, richiesti = _persone(legacy_ids)
        voci = _voci_formazione(ctx, richiesti)
    out: dict[int, dict[str, Any]] = {}
    for legacy_id, elenco in voci.items():
        if not elenco:
            continue
        esiti, dettagli, da_fare = [], [], []
        for v in elenco:
            origini, scadenza = getattr(v, "origini", None), getattr(v, "scadenza", None)
            if v.stato == "SCADUTO":
                esiti.append(ESITO_KO)
                dettagli.append(f"{v.corso.titolo}: scaduto")
                da_fare.append(_voce("formazione", v.corso.titolo, SCADUTO, scadenza, origini))
            elif v.stato == "MAI_FREQUENTATO":
                # Obbligo mai adempiuto: avviso «mancante», come la lente idoneità.
                esiti.append(ESITO_WARN)
                dettagli.append(f"{v.corso.titolo}: mancante")
                da_fare.append(_voce("formazione", v.corso.titolo, MANCANTE, None, origini))
            elif v.stato in ("IN_SCADENZA_30", "IN_SCADENZA_90"):
                esiti.append(ESITO_WARN)
                dettagli.append(f"{v.corso.titolo}: in scadenza")
                da_fare.append(_voce("formazione", v.corso.titolo, IN_SCADENZA, scadenza, origini))
            else:
                esiti.append(ESITO_OK)
        out[legacy_id] = _dominio(_peggiore(esiti), dettagli, da_fare)
    return out


def _ultime_visite_map(legacy_ids: list[int]) -> dict[tuple[int, int], VisitaMedica]:
    """Ultima ``VisitaMedica`` per ``(legacy_id, tipo_id)`` — 1 query (usata dai DPI/altri chiamanti)."""
    ultima: dict[tuple[int, int], VisitaMedica] = {}
    for visita in (
        VisitaMedica.objects
        .filter(legacy_anagrafica_id__in=legacy_ids, a_richiesta=False)
        .order_by("-data_svolgimento", "-pk")
    ):
        ultima.setdefault((visita.legacy_anagrafica_id, visita.tipo_id), visita)
    return ultima


def _consegne_dpi_map(legacy_ids: list[int]) -> dict[tuple[int, int], Any] | None:
    """Consegna DPI più recente per ``(legacy_id, categoria_id)`` — 1 query.

    Ritorna ``None`` se il modulo ``dpi`` non è disponibile/migrato.
    """
    try:
        from dpi.models import ConsegnaDPI, StatoRichiesta
    except Exception:
        return None
    consegna_per_dip_cat: dict[tuple[int, int], Any] = {}
    for consegna in (
        ConsegnaDPI.objects
        .filter(
            richiesta__richiedente_legacy_id__in=legacy_ids,
            richiesta__stato=StatoRichiesta.CONSEGNATA,
        )
        .select_related("richiesta")
        .order_by("-data_consegna", "-created_at")
    ):
        key = (consegna.richiesta.richiedente_legacy_id, consegna.richiesta.categoria_id)
        consegna_per_dip_cat.setdefault(key, consegna)
    return consegna_per_dip_cat


def _visite_batch(legacy_ids: list[int], include_dettaglio: bool,
                  voci: dict[int, list] | None = None) -> dict[int, dict[str, Any]]:
    """Visite dovute per persona dal motore unico (per famiglia, scadenza effettiva)."""
    oggi = timezone.localdate()
    if voci is None:
        ctx, richiesti = _persone(legacy_ids)
        voci = _voci_visite(ctx, richiesti)
    out: dict[int, dict[str, Any]] = {}
    for legacy_id, elenco in voci.items():
        if not elenco:
            continue
        esiti, dettagli, da_fare = [], [], []
        for v in elenco:
            etichetta = v.tipo_da_mostrare.nome if include_dettaglio else "Visita richiesta"
            # Le origini (mansione, fattori di rischio) solo a chi vede il dettaglio visite.
            origini = getattr(v, "origini", None) if include_dettaglio else []
            if v.ultima is None:
                # Visita mai registrata = dato mancante, non scaduto.
                esiti.append(ESITO_NA)
            elif v.scadenza is None:
                esiti.append(ESITO_OK)
            elif v.scadenza < oggi:
                esiti.append(ESITO_KO)
                dettagli.append(f"{etichetta}: scaduta")
                da_fare.append(_voce("visite", etichetta, SCADUTO, v.scadenza, origini))
            elif (v.scadenza - oggi).days <= SOGLIA_WARN_GIORNI:
                esiti.append(ESITO_WARN)
                dettagli.append(f"{etichetta}: in scadenza")
                da_fare.append(_voce("visite", etichetta, IN_SCADENZA, v.scadenza, origini))
            else:
                esiti.append(ESITO_OK)
        out[legacy_id] = _dominio(_peggiore(esiti), dettagli, da_fare)
    return out


def _qualifiche_batch(legacy_ids: list[int], ctx=None) -> dict[int, dict[str, Any]]:
    """Qualifiche **richieste** alla persona (``requisiti.qualifiche_richieste``) vs possedute.

    Conta solo la qualifica corrente per persona e tipo (un rinnovo non lascia la
    vecchia «scaduta»). Una qualifica posseduta ma non richiesta non entra nel
    semaforo; una richiesta e mai conseguita vale ``warn`` «mancante».
    """
    from ..models import TipoQualifica
    from ..scadenze_soglie import GIORNI_PREAVVISO
    from . import requisiti

    oggi = timezone.localdate()
    soglia = oggi + timedelta(days=GIORNI_PREAVVISO)
    ctx, richiesti = _persone(legacy_ids, ctx=ctx)
    persone = {p.id: p for p in richiesti.values()}
    richieste = requisiti.qualifiche_richieste(list(richiesti), oggi=oggi)
    if not any(richieste.values()):
        return {}
    correnti, _sostituite = requisiti.qualifiche_correnti(ctx, DipendenteQualifica.objects.all(), persone)
    per_pid: dict[int, dict[int, Any]] = {}
    for (pid, tipo_id), q in correnti.items():
        per_pid.setdefault(pid, {})[tipo_id] = q
    nomi_tipo = dict(TipoQualifica.objects.filter(
        pk__in={t for tipi in richieste.values() for t in tipi}).values_list("pk", "nome"))
    out: dict[int, dict[str, Any]] = {}
    for legacy_id, persona in richiesti.items():
        tipi_richiesti = richieste.get(legacy_id) or {}
        if not tipi_richiesti:
            continue
        possedute = per_pid.get(persona.id) or {}
        esiti, dettagli, da_fare = [], [], []
        for tipo_id, origini in tipi_richiesti.items():
            q = possedute.get(tipo_id)
            if q is None:
                nome = nomi_tipo.get(tipo_id, "Qualifica")
                esiti.append(ESITO_WARN)
                dettagli.append(f"{nome}: mancante")
                da_fare.append(_voce("qualifiche", nome, MANCANTE, None, origini))
            elif (blocco := q.blocco(oggi)) is not None:
                parola = "revocata" if blocco[0] == "REVOCATA" else "sospesa"
                esiti.append(ESITO_KO)
                dettagli.append(f"{q.tipo.nome}: {parola}")
                da_fare.append(_voce("qualifiche", q.tipo.nome, BLOCCATA, None, origini, nota=parola))
            elif q.data_scadenza is None:
                esiti.append(ESITO_OK)
            elif q.data_scadenza < oggi:
                esiti.append(ESITO_KO)
                dettagli.append(f"{q.tipo.nome}: scaduta")
                da_fare.append(_voce("qualifiche", q.tipo.nome, SCADUTO, q.data_scadenza, origini))
            elif q.data_scadenza <= soglia:
                esiti.append(ESITO_WARN)
                dettagli.append(f"{q.tipo.nome}: in scadenza")
                da_fare.append(_voce("qualifiche", q.tipo.nome, IN_SCADENZA, q.data_scadenza, origini))
            else:
                esiti.append(ESITO_OK)
        out[legacy_id] = _dominio(_peggiore(esiti), dettagli, da_fare)
    return out


def _dpi_batch(legacy_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Conformità DPI: categoria obbligatoria da mansionario → consegna valida.

    Stessa logica del report conformità del modulo ``dpi`` (consegna più
    recente per categoria; scaduta se ``data_scadenza_stimata`` passata).
    """
    try:
        from dpi.models import CategoriaDPI
    except Exception:
        return {}

    categorie = list(
        CategoriaDPI.objects.filter(is_active=True, obbligatoria_mansionario=True)
        .order_by("order_index", "nome")
    )
    if not categorie:
        return {}

    consegna_per_dip_cat = _consegne_dpi_map(legacy_ids)
    if consegna_per_dip_cat is None:
        return {}

    oggi = timezone.localdate()
    out: dict[int, dict[str, Any]] = {}
    for legacy_id in legacy_ids:
        esiti, dettagli, da_fare = [], [], []
        for categoria in categorie:
            consegna = consegna_per_dip_cat.get((legacy_id, categoria.pk))
            if consegna is None:
                # DPI mai consegnato = dato mancante, non scaduto.
                esiti.append(ESITO_NA)
            elif consegna.data_scadenza_stimata and consegna.data_scadenza_stimata < oggi:
                esiti.append(ESITO_KO)
                dettagli.append(f"{categoria.nome}: scaduto")
                da_fare.append(_voce("dpi", categoria.nome, SCADUTO, consegna.data_scadenza_stimata))
            elif (
                consegna.data_scadenza_stimata
                and (consegna.data_scadenza_stimata - oggi).days <= SOGLIA_WARN_GIORNI
            ):
                esiti.append(ESITO_WARN)
                dettagli.append(f"{categoria.nome}: in scadenza")
                da_fare.append(_voce("dpi", categoria.nome, IN_SCADENZA, consegna.data_scadenza_stimata))
            else:
                esiti.append(ESITO_OK)
        out[legacy_id] = _dominio(_peggiore(esiti), dettagli, da_fare)
    return out


def _idoneita_vuota() -> dict[str, Any]:
    return {"esito": ESITO_NA, "mancanti": [], "scaduti": [], "voci": []}


def _idoneita_batch(
    legacy_ids: list[int],
    mansioni_per_legacy: dict[int, str],
    *,
    include_visite_dettaglio: bool,
) -> dict[int, dict[str, Any]]:
    """Idoneità alla mansione: requisiti della mansione (anche solo ipotizzata) vs posseduti.

    Corsi e visite dal motore unico calcolato **sulla mansione indicata** (requisiti
    da mansione e rischi, area, ruoli, regole, protocollo, processi); DPI dalla
    mansione e dai processi come prima.

    - requisito **mancante** (mai registrato) → WARN (avviso, da soddisfare);
    - requisito **scaduto** → KO;
    - requisito valido (o in scadenza) → OK (o WARN).

    Verdetto = peggiore; nessuna mansione / nessun requisito → NA.
    Privacy visite: nessun esito/prescrizione, solo lo stato; etichetta col nome
    tipologia solo se ``include_visite_dettaglio``.
    """
    oggi = timezone.localdate()
    ctx, richiesti = _persone(legacy_ids, mansioni_per_legacy)
    corsi = _voci_formazione(ctx, richiesti)
    visite = _voci_visite(ctx, richiesti)

    # DPI: mansioni di rischio della persona (anagrafica + mansioni svolte +
    # aggiunte − esclusioni) + processi qualificati.
    nomi_rischio = mansionario.nomi_mansioni_rischio(
        list(richiesti), mansioni_per_legacy={lid: p.mansione or "" for lid, p in richiesti.items()})
    req_dpi_nome = mansionario.requisiti_per_nome({n for nomi in nomi_rischio.values() for n in nomi})
    try:
        from .mpq_idoneita import requisiti_processo_per_legacy
        proc_req = requisiti_processo_per_legacy(legacy_ids)
    except Exception:
        proc_req = {}
    dpi_req: dict[int, list] = {}
    dpi_origini: dict[tuple[int, int], list[str]] = {}
    for legacy_id, persona in richiesti.items():
        voci_dpi = [(c, f"Mansione di rischio «{nome}»") for nome in nomi_rischio.get(legacy_id, [])
                    for c in (req_dpi_nome.get(nome.casefold()) or {}).get("dpi") or []]
        voci_dpi += [(c, "Processo qualificato") for c in (proc_req.get(legacy_id) or {}).get("dpi") or []]
        visti, unici = set(), []
        for categoria, origine in voci_dpi:
            dpi_origini.setdefault((legacy_id, categoria.pk), []).append(origine)
            if categoria.pk not in visti:
                visti.add(categoria.pk)
                unici.append(categoria)
        dpi_req[legacy_id] = unici
    consegne = _consegne_dpi_map([lid for lid, v in dpi_req.items() if v]) or {}

    out: dict[int, dict[str, Any]] = {}
    for legacy_id in richiesti:
        if not (dpi_req.get(legacy_id) or corsi.get(legacy_id) or visite.get(legacy_id)):
            continue
        esiti: list[str] = []
        mancanti: list[str] = []
        scaduti: list[str] = []
        voci: list[dict] = []

        for categoria in dpi_req.get(legacy_id, []):
            origini_dpi = dpi_origini.get((legacy_id, categoria.pk))
            consegna = consegne.get((legacy_id, categoria.pk))
            if consegna is None:
                esiti.append(ESITO_WARN)
                mancanti.append(f"DPI: {categoria.nome}")
                voci.append(_voce("dpi", categoria.nome, MANCANTE, None, origini_dpi))
            elif consegna.data_scadenza_stimata and consegna.data_scadenza_stimata < oggi:
                esiti.append(ESITO_KO)
                scaduti.append(f"DPI: {categoria.nome}")
                voci.append(_voce("dpi", categoria.nome, SCADUTO, consegna.data_scadenza_stimata, origini_dpi))
            elif (
                consegna.data_scadenza_stimata
                and (consegna.data_scadenza_stimata - oggi).days <= SOGLIA_WARN_GIORNI
            ):
                esiti.append(ESITO_WARN)
            else:
                esiti.append(ESITO_OK)

        for v in visite.get(legacy_id, []):
            etichetta = v.tipo_da_mostrare.nome if include_visite_dettaglio else "Visita richiesta"
            origini_visita = getattr(v, "origini", None) if include_visite_dettaglio else []
            if v.ultima is None:
                esiti.append(ESITO_WARN)
                mancanti.append(f"Visita: {etichetta}")
                voci.append(_voce("visite", etichetta, MANCANTE, None, origini_visita))
            elif v.scadenza is None:
                esiti.append(ESITO_OK)
            elif v.scadenza < oggi:
                esiti.append(ESITO_KO)
                scaduti.append(f"Visita: {etichetta}")
                voci.append(_voce("visite", etichetta, SCADUTO, v.scadenza, origini_visita))
            elif (v.scadenza - oggi).days <= SOGLIA_WARN_GIORNI:
                esiti.append(ESITO_WARN)
            else:
                esiti.append(ESITO_OK)

        for v in corsi.get(legacy_id, []):
            if v.stato == "MAI_FREQUENTATO":
                esiti.append(ESITO_WARN)
                mancanti.append(f"Corso: {v.corso.titolo}")
                voci.append(_voce("formazione", v.corso.titolo, MANCANTE, None, getattr(v, "origini", None)))
            elif v.stato == "SCADUTO":
                esiti.append(ESITO_KO)
                scaduti.append(f"Corso: {v.corso.titolo}")
                voci.append(_voce("formazione", v.corso.titolo, SCADUTO, getattr(v, "scadenza", None), getattr(v, "origini", None)))
            elif v.stato in ("IN_SCADENZA_30", "IN_SCADENZA_90"):
                esiti.append(ESITO_WARN)
            else:
                esiti.append(ESITO_OK)

        out[legacy_id] = {
            "esito": _peggiore(esiti),
            "mancanti": mancanti,
            "scaduti": scaduti,
            "voci": voci,
        }
    return out


# Il semaforo per chi non deve vedere il dettaglio: (tono, etichetta). Nessun dato sanitario.
ESITI = {
    "ko": ("danger", "Non conforme"),
    "warn": ("warning", "In scadenza"),
    "ok": ("ok", "In regola"),
    "na": ("neutral", "Nessun requisito"),
}


def stato_conformita_batch(
    legacy_ids: list[int],
    *,
    include_visite_dettaglio: bool = False,
    mansioni_per_legacy: dict[int, str] | None = None,
) -> dict[int, dict[str, Any]]:
    """Stato conformità per più dipendenti con un numero costante di query.

    Ritorna ``{legacy_id: {"complessivo": esito, "idoneita": {...},
    "formazione": {...}, "visite": {...}, "qualifiche": {...}, "dpi": {...}}}``.
    I dipendenti senza alcun requisito in nessun dominio hanno complessivo "na".

    Se ``mansioni_per_legacy`` (``{legacy_id: nome_mansione}``) è passato, viene
    calcolata anche la lente ``idoneita`` (requisiti della mansione di rischio vs
    posseduti); altrimenti ``idoneita`` resta "na".
    """
    legacy_ids = [int(i) for i in legacy_ids if int(i or 0) > 0]
    if not legacy_ids:
        return {}

    # Un solo calcolo del motore per formazione e visite, condiviso dai due domini.
    ctx, richiesti = _persone(legacy_ids)
    formazione = _formazione_batch(legacy_ids, _voci_formazione(ctx, richiesti))
    visite = _visite_batch(legacy_ids, include_visite_dettaglio, _voci_visite(ctx, richiesti))
    qualifiche = _qualifiche_batch(legacy_ids, ctx=ctx)
    dpi = _dpi_batch(legacy_ids)
    idoneita = (
        _idoneita_batch(
            legacy_ids, mansioni_per_legacy,
            include_visite_dettaglio=include_visite_dettaglio,
        )
        if mansioni_per_legacy else {}
    )

    na = _dominio(ESITO_NA, [])
    na_idoneita = _idoneita_vuota()
    out: dict[int, dict[str, Any]] = {}
    for legacy_id in legacy_ids:
        domini = {
            "formazione": formazione.get(legacy_id, na),
            "visite": visite.get(legacy_id, na),
            "qualifiche": qualifiche.get(legacy_id, na),
            "dpi": dpi.get(legacy_id, na),
        }
        complessivo = _peggiore(
            d["esito"] for d in domini.values() if d["esito"] != ESITO_NA
        )
        out[legacy_id] = {
            "complessivo": complessivo,
            "idoneita": idoneita.get(legacy_id, na_idoneita),
            **domini,
        }
    return out


def stato_conformita(
    legacy_id: int,
    *,
    include_visite_dettaglio: bool = False,
    mansione: str | None = None,
) -> dict[str, Any]:
    """Stato conformità di un singolo dipendente (wrapper del batch)."""
    mansioni = {int(legacy_id): mansione} if mansione else None
    return stato_conformita_batch(
        [legacy_id],
        include_visite_dettaglio=include_visite_dettaglio,
        mansioni_per_legacy=mansioni,
    ).get(int(legacy_id), {
        "complessivo": ESITO_NA,
        "idoneita": _idoneita_vuota(),
        "formazione": _dominio(ESITO_NA, []),
        "visite": _dominio(ESITO_NA, []),
        "qualifiche": _dominio(ESITO_NA, []),
        "dpi": _dominio(ESITO_NA, []),
    })


# ── Scheda dipendente › Riepilogo: un elenco «Da fare» e un giudizio solo (16/12/2026) ──
# Prima la stessa cosa usciva tre volte (stato operativo, «Idoneità › Da soddisfare» e
# riquadro del dominio) con tre giudizi diversi; ora domini e idoneità confluiscono qui.

DOMINI = (
    ("formazione", "Formazione", "📚", "formazione", "scheda-formazione"),
    ("visite", "Visite mediche", "🏥", "visite", "visite-mediche"),
    ("qualifiche", "Qualifiche", "🎓", "auto", "qualifiche"),
    ("dpi", "DPI", "🦺", "dotazioni", "dpi"),
)
_ORDINE_DOMINIO = {chiave: i for i, (chiave, *_resto) in enumerate(DOMINI)}
_ESITO_VOCE = {SCADUTO: ESITO_KO, BLOCCATA: ESITO_KO, MANCANTE: ESITO_WARN, IN_SCADENZA: ESITO_WARN}


def elenco_da_fare(stato: dict[str, Any]) -> list[dict[str, Any]]:
    """Le voci da sistemare di ``stato_conformita``, una per cosa (dominio + nome).

    Unisce le voci dei quattro domini e quelle dell'idoneità alla mansione (che conta
    anche visite e DPI mai registrati). Se la stessa cosa compare in più punti vale lo
    stato peggiore e le origini si sommano. Ordine: scaduti, mancanti, in scadenza.
    """
    unite: dict[tuple[str, str], dict[str, Any]] = {}
    sorgenti = [stato.get(chiave) or {} for chiave, *_resto in DOMINI] + [stato.get("idoneita") or {}]
    for sorgente in sorgenti:
        for v in sorgente.get("voci") or []:
            chiave = (v["dominio"], v["nome"].casefold())
            gia = unite.get(chiave)
            if gia is None:
                unite[chiave] = {**v, "origini": list(v["origini"])}
                continue
            if _PESO_VOCE.get(v["stato"], 0) > _PESO_VOCE.get(gia["stato"], 0):
                gia.update(stato=v["stato"], data=v["data"], nota=v["nota"])
            for o in v["origini"]:
                if o not in gia["origini"]:
                    gia["origini"].append(o)
    return sorted(unite.values(), key=lambda v: (-_PESO_VOCE.get(v["stato"], 0),
                                                  _ORDINE_DOMINIO.get(v["dominio"], 9), v["nome"].casefold()))


def riepilogo(stato: dict[str, Any]) -> dict[str, Any]:
    """Giudizio unico, conteggi e bollini per dominio della scheda dipendente.

    ``esito``: ko se qualcosa è scaduto, sospeso o revocato; warn se manca o sta per
    scadere; altrimenti l'esito complessivo. ``etichetta`` distingue «Da completare»
    (obblighi mai adempiuti) da «In scadenza» (c'è, ma scade entro la soglia).
    """
    voci = elenco_da_fare(stato)
    n = {s: sum(1 for v in voci if v["stato"] == s) for s in (SCADUTO, BLOCCATA, MANCANTE, IN_SCADENZA)}
    base = [stato.get("complessivo") or ESITO_NA, (stato.get("idoneita") or {}).get("esito") or ESITO_NA]
    esito = _peggiore(base + [_ESITO_VOCE[v["stato"]] for v in voci])
    if esito == ESITO_KO:
        etichetta = "Non conforme — verificare"
    elif esito == ESITO_WARN:
        etichetta = "Da completare" if n[MANCANTE] else "In scadenza"
    elif esito == ESITO_OK:
        etichetta = "In regola con la mansione"
    else:
        etichetta = "Nessun requisito applicabile"
    parti = []
    if n[SCADUTO]:
        parti.append(f"{n[SCADUTO]} scadut{'o' if n[SCADUTO] == 1 else 'i'}")
    if n[BLOCCATA]:
        parti.append(f"{n[BLOCCATA]} sospes{'a' if n[BLOCCATA] == 1 else 'e'} o revocat{'a' if n[BLOCCATA] == 1 else 'e'}")
    if n[MANCANTE]:
        parti.append(f"{n[MANCANTE]} mai fatt{'o' if n[MANCANTE] == 1 else 'i'}")
    if n[IN_SCADENZA]:
        parti.append(f"{n[IN_SCADENZA]} in scadenza")
    domini = []
    for chiave, titolo, icona, vai, ancora in DOMINI:
        proprie = [v for v in voci if v["dominio"] == chiave]
        esito_dom = _peggiore([(stato.get(chiave) or {}).get("esito") or ESITO_NA]
                              + [_ESITO_VOCE[v["stato"]] for v in proprie])
        domini.append({"chiave": chiave, "titolo": titolo, "icona": icona, "vai": vai, "ancora": ancora,
                       "esito": esito_dom, "n": len(proprie)})
    return {"esito": esito, "etichetta": etichetta, "sintesi": " · ".join(parti),
            "voci": voci, "domini": domini, "conteggi": n}
