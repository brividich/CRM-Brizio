"""Export tabellari delle liste «Cataloghi / HR» di anagrafica.

Le spec sono registrate all'import del modulo (vedi `anagrafica/exports.py`).

Copertura:
- ``aree`` / ``reparti``     → pagina «Aree & Reparti» (`/anagrafica/aree/`)
- ``ruoli_aziendali``        → `/anagrafica/ruoli-aziendali/`
- ``ruoli_operativi``        → `/anagrafica/ruoli-operativi/`
- ``ratei``                  → `/anagrafica/ratei/`
- ``retribuzioni_globale``   → `/anagrafica/retribuzioni/globale/`
- ``costo_orario``           → `/anagrafica/retribuzioni/costo-orario/`
- ``costo_orario_storico``   → `/anagrafica/retribuzioni/costo-orario/storico/`
- ``visite_mediche`` / ``visite_mediche_copertura`` → `/anagrafica/visite-mediche/`

Privacy/GDPR: ratei, retribuzioni e visite mediche sono dati sensibili. Oltre al
gate ACL sul path della lista (chi non vede la lista non esporta) le tre spec
riusano lo *stesso* controllo applicativo delle rispettive view
(`_check_hr_permission` / `_can_view_visite_mediche`). Le colonne esportate sono
solo quelle già visibili a schermo: per le visite mediche NON vengono esportati
esito/giudizio di idoneità né prescrizioni.

Gli export XLSX dedicati già esistenti (`ratei_export`,
`retribuzioni_globale_export`, `visite_mediche_export_scadenze/copertura`)
restano invariati: qui si riusa la stessa logica di filtri/query per non far
divergere i due canali.
"""
from __future__ import annotations

from typing import Callable

from django.http import HttpRequest

from anagrafica.exports import ExportSpec, acl_gate, register  # noqa: F401

from core import naming


# ── Helper condivisi ─────────────────────────────────────────────────────────

def _hr_gate(list_path: str) -> Callable[[HttpRequest], bool]:
    """ACL della lista + permesso HR applicativo (dati retributivi riservati)."""
    acl = acl_gate(list_path)

    def _check(request: HttpRequest) -> bool:
        from anagrafica.views import _check_hr_permission

        if not acl(request):
            return False
        return bool(_check_hr_permission(request))

    return _check


def _visite_gate() -> Callable[[HttpRequest], bool]:
    """ACL della dashboard + permesso applicativo sulle visite mediche."""
    acl = acl_gate("/anagrafica/visite-mediche/")

    def _check(request: HttpRequest) -> bool:
        from anagrafica.views import _can_view_visite_mediche

        if not acl(request):
            return False
        return bool(_can_view_visite_mediche(request))

    return _check


def _nomi_legacy(legacy_ids=None) -> dict:
    """{legacy_anagrafica_id: 'Cognome Nome'} dall'anagrafica legacy."""
    from core.legacy_models import AnagraficaDipendente

    nomi: dict = {}
    try:
        qs = AnagraficaDipendente.objects.values("id", "cognome", "nome")
        if legacy_ids is not None:
            qs = qs.filter(id__in=list(legacy_ids))
        for row in qs:
            try:
                lid = int(row.get("id") or 0)
            except (TypeError, ValueError):
                continue
            nome = naming.nome_completo(row.get("nome"), row.get("cognome"))
            if lid:
                nomi[lid] = nome or f"#{lid}"
    except Exception:  # tabella legacy non raggiungibile → si degrada a vuoto
        return {}
    return nomi


def _si_no(value) -> str:
    return "Si" if value else "No"


# ── Aree aziendali (pagina «Aree & Reparti») ─────────────────────────────────
# La pagina non ha filtri in querystring: `filtered` == `full`.

def _aree_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import AreaAziendale

    aree = list(
        AreaAziendale.objects.select_related("reparto", "centro_di_costo").order_by("reparto__nome", "nome")
    )
    responsabili = _nomi_legacy({a.responsabile_legacy_id for a in aree if a.responsabile_legacy_id})

    rows: list[dict] = []
    for area in aree:
        rows.append({
            "nome": area.nome or "",
            "reparto": area.reparto.nome if area.reparto_id else "",
            "centro_di_costo": area.centro_di_costo.nome if area.centro_di_costo_id else "",
            "descrizione": area.descrizione or "",
            "responsabile": responsabili.get(area.responsabile_legacy_id or 0, ""),
            "stato": "Attivo" if area.is_active else "Inattivo",
        })
    return rows


register(ExportSpec(
    key="aree",
    title="Aree aziendali",
    sheet_title="Aree aziendali",
    columns=[
        ("Area aziendale", "nome"),
        ("Reparto", "reparto"),
        ("Centro di costo", "centro_di_costo"),
        ("Descrizione", "descrizione"),
        ("Responsabile", "responsabile"),
        ("Stato", "stato"),
    ],
    dataset=_aree_rows,
    permission=acl_gate("/anagrafica/aree/"),
))


# ── Centri di costo (una riga per reparto, come la pagina) ───────────────────

def _centri_costo_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import AreaAziendale
    from anagrafica.views_centri_costo import carico_oggi, persone_per_area

    persone = persone_per_area()
    carico = carico_oggi()
    segnali = carico.per_area() if carico else {}
    aree = AreaAziendale.objects.select_related("reparto", "centro_di_costo").prefetch_related("ruoli_reparto")
    rows: list[dict] = []
    for area in aree.order_by("centro_di_costo__nome", "nome"):
        if not area.is_active and not area.centro_di_costo_id:
            continue
        rows.append({
            "centro": area.centro_di_costo.nome if area.centro_di_costo_id else "",
            "nome": area.nome or "",
            "reparto": area.reparto.nome if area.reparto_id else "",
            "persone": persone.get(area.pk, 0),
            "scoperte": (segnali.get(area.pk) or {}).get("scoperte", 0),
            "uomo_solo": (segnali.get(area.pk) or {}).get("uomo_solo", 0),
            "concentrate": (segnali.get(area.pk) or {}).get("concentrate", 0),
            "ruoli": ", ".join(sorted((r.sigla or r.nome) for r in area.ruoli_reparto.all())),
        })
    return rows


register(ExportSpec(
    key="centri_costo",
    title="Centri di costo",
    sheet_title="Centri di costo",
    columns=[
        ("Centro di costo", "centro"),
        ("Reparto (area)", "nome"),
        ("Reparto del portale", "reparto"),
        ("Persone", "persone"),
        ("Mansioni scoperte", "scoperte"),
        ("Mansioni uomo solo", "uomo_solo"),
        ("Mansioni a carico concentrato", "concentrate"),
        ("Ruoli", "ruoli"),
    ],
    dataset=_centri_costo_rows,
    permission=acl_gate("/anagrafica/aree/centri-di-costo/"),
))


# ── Prospetto dei cambiamenti: confronto Oggi / Dopo ─────────────────────────

def _prospetto_permesso(request: HttpRequest) -> bool:
    from anagrafica.views_mansionario import _puo_vedere

    return acl_gate("/anagrafica/struttura/prospetto/")(request) and _puo_vedere(request)


def _prospetto_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models_struttura import ProspettoStruttura
    from anagrafica.services import prospetto_struttura as svc
    from anagrafica.views_prospetto import puo_costi, puo_visite

    id_prospetto = str(request.GET.get("id") or "")
    p = ProspettoStruttura.objects.filter(pk=int(id_prospetto), stato=ProspettoStruttura.STATO_BOZZA).first() if id_prospetto.isdigit() else None
    if p is None:
        return []
    ctx = svc.costruisci(p, visite=puo_visite(request))
    costi = puo_costi(request)
    righe: list[dict] = []

    def riga(sezione, voce, prima="", dopo="", nota=""):
        righe.append({"sezione": sezione, "voce": voce, "prima": prima, "dopo": dopo, "nota": nota})

    for r in ctx["righe_modifiche"]:
        riga("Cambiamenti provati", r["testo"], nota=r["problema"])
    for a in ctx["avvisi"]:
        riga("Da guardare", a["testo"])
    for r in ctx["kpi"]:
        riga("Riepilogo", r["voce"], r["prima"], r["dopo"])
    for r in ctx["centri"]:
        riga("Persone per centro di costo", r["voce"], r["persone_prima"], r["persone_dopo"])
        if costi:
            riga("RML per centro di costo (€)", r["voce"], r["rml_prima"], r["rml_dopo"])
            riga("Costo orario medio per centro (€/h)", r["voce"], r["medio_prima"], r["medio_dopo"])
    for r in ctx["reparti"]:
        riga("Persone per reparto", r["voce"], r["persone_prima"], r["persone_dopo"],
             "; ".join(filter(None, ["entrano: " + ", ".join(r["entrano"]) if r["entrano"] else "",
                                     "escono: " + ", ".join(r["escono"]) if r["escono"] else ""])))
    for r in ctx["mansioni"]:
        riga("Operativi per mansione", r["voce"], r["operativi_prima"], r["operativi_dopo"], f"{r['stato_prima']} → {r['stato_dopo']}")
        riga("Teste equivalenti per mansione", r["voce"], r["fte_prima"], r["fte_dopo"])
        if costi:
            riga("Costo orario medio per mansione (€/h)", r["voce"], r["costo_prima"], r["costo_dopo"])
    for r in ctx["persone"]:
        riga("Reparto della persona", r["nome"], r["reparto_prima"], r["reparto_dopo"])
        riga("Centro di costo della persona", r["nome"], r["centro_prima"], r["centro_dopo"])
        riga("Capo della persona", r["nome"], r["capo_prima"], r["capo_dopo"])
    return righe


register(ExportSpec(
    key="prospetto",
    title="Prospetto dei cambiamenti",
    sheet_title="Prospetto",
    columns=[("Sezione", "sezione"), ("Voce", "voce"), ("Oggi", "prima"), ("Dopo", "dopo"), ("Note", "nota")],
    dataset=_prospetto_rows,
    permission=_prospetto_permesso,
))


# ── Reparti (stessa pagina, livello padre della gerarchia) ───────────────────

def _reparti_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import Reparto

    reparti = list(Reparto.objects.prefetch_related("aree_aziendali").order_by("nome"))
    capi = _nomi_legacy({r.caporeparto_legacy_id for r in reparti if r.caporeparto_legacy_id})

    rows: list[dict] = []
    for rep in reparti:
        aree = list(rep.aree_aziendali.all())
        rows.append({
            "nome": rep.nome or "",
            "descrizione": rep.descrizione or "",
            "caporeparto": capi.get(rep.caporeparto_legacy_id or 0, ""),
            "aree": ", ".join(a.nome for a in sorted(aree, key=lambda x: x.nome or "")),
            "n_aree": len(aree),
            "stato": "Attivo" if rep.is_active else "Inattivo",
        })
    return rows


register(ExportSpec(
    key="reparti",
    title="Reparti",
    sheet_title="Reparti",
    columns=[
        ("Reparto", "nome"),
        ("Descrizione", "descrizione"),
        ("Caporeparto", "caporeparto"),
        ("Aree aziendali", "aree"),
        ("N. aree", "n_aree"),
        ("Stato", "stato"),
    ],
    dataset=_reparti_rows,
    permission=acl_gate("/anagrafica/aree/"),
))


# ── Ruoli aziendali (catalogo) ───────────────────────────────────────────────

def _ruoli_aziendali_rows(request: HttpRequest, scope: str) -> list[dict]:
    # Catalogo unico: anche l'export legacy legge i Ruoli, non più la tabella
    # `RuoloAziendale` congelata alla migration 0085.
    from anagrafica.models import RuoloOperativo

    return [
        {
            "nome": r.nome or "",
            "descrizione": r.descrizione or "",
            "stato": "Attivo" if r.is_active else "Inattivo",
        }
        for r in RuoloOperativo.objects.all().order_by("nome")
    ]


register(ExportSpec(
    key="ruoli_aziendali",
    title="Catalogo ruoli aziendali",
    sheet_title="Ruoli aziendali",
    columns=[
        ("Nome", "nome"),
        ("Descrizione", "descrizione"),
        ("Stato", "stato"),
    ],
    dataset=_ruoli_aziendali_rows,
    permission=acl_gate("/anagrafica/ruoli-aziendali/"),
))


# ── Ruoli operativi (catalogo, con n. assegnazioni) ──────────────────────────

def _ruoli_operativi_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Count

    from anagrafica.models import RuoloOperativo

    return [
        {
            "nome": r.nome or "",
            "descrizione": r.descrizione or "",
            "n_assegnati": r.n_assegnati,
            "stato": "Attivo" if r.is_active else "Inattivo",
        }
        for r in RuoloOperativo.objects.annotate(n_assegnati=Count("assegnazioni")).order_by("nome")
    ]


register(ExportSpec(
    key="ruoli_operativi",
    title="Catalogo ruoli operativi",
    sheet_title="Ruoli operativi",
    columns=[
        ("Ruolo", "nome"),
        ("Descrizione", "descrizione"),
        ("Dipendenti assegnati", "n_assegnati"),
        ("Stato", "stato"),
    ],
    dataset=_ruoli_operativi_rows,
    permission=acl_gate("/anagrafica/ruoli-operativi/"),
))


# ── Ratei ferie/ROL/ex-festività ─────────────────────────────────────────────
# Filtri replicati da `views.ratei_list` / `views.ratei_export`:
#   ?periodo=YYYY-MM-DD · ?dipendente=<CF> (multi, con compat ?cf=) ·
#   ?reparto=<nome> (multi) · ?allerta=1

def _ratei_maps() -> tuple[dict, dict, dict]:
    """(cf → nome, cf → reparto, legacy_id → reparto), stessa risoluzione della view."""
    from anagrafica.models import (
        DipendenteAnagraficaAziendale,
        DipendenteAnagraficaCivile,
        SaldoCedolino,
    )

    cf_civile_legacy: dict = {}
    for c in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="").values(
        "codice_fiscale", "legacy_anagrafica_id"
    ):
        cf_u = (c["codice_fiscale"] or "").strip().upper()
        if cf_u:
            cf_civile_legacy[cf_u] = c["legacy_anagrafica_id"]

    cf_to_legacy: dict = {}
    for row in SaldoCedolino.objects.values("tax_code", "legacy_anagrafica_id").distinct():
        cf = (row["tax_code"] or "").strip()
        if not cf or cf in cf_to_legacy:
            continue
        cf_to_legacy[cf] = row["legacy_anagrafica_id"] or cf_civile_legacy.get(cf.upper())

    legacy_ids = sorted({lid for lid in cf_to_legacy.values() if lid})
    id_to_nome = _nomi_legacy(legacy_ids)

    # Reparto: AnagraficaDipendente.reparto → fallback DipendenteAnagraficaAziendale.area
    id_to_reparto: dict = {}
    try:
        from core.legacy_models import AnagraficaDipendente

        id_to_reparto = {
            d["id"]: (d["reparto"] or "").strip()
            for d in AnagraficaDipendente.objects.filter(id__in=legacy_ids).values("id", "reparto")
        }
    except Exception:
        id_to_reparto = {}
    for lid, area in (
        DipendenteAnagraficaAziendale.objects
        .filter(legacy_anagrafica_id__in=legacy_ids)
        .exclude(area="")
        .values_list("legacy_anagrafica_id", "area")
    ):
        if not id_to_reparto.get(lid):
            id_to_reparto[lid] = (area or "").strip()

    cf_to_nome: dict = {}
    cf_to_reparto: dict = {}
    for cf, lid in cf_to_legacy.items():
        cf_to_nome[cf.upper()] = (id_to_nome.get(lid) if lid else None) or cf
        cf_to_reparto[cf.upper()] = id_to_reparto.get(lid, "") if lid else ""
    return cf_to_nome, cf_to_reparto, id_to_reparto


def _ratei_filtri(request: HttpRequest) -> dict:
    filtro_dipendenti = request.GET.getlist("dipendente")
    if not filtro_dipendenti:
        cf_compat = (request.GET.get("cf") or "").strip().upper()
        if cf_compat:
            filtro_dipendenti = [cf_compat]
    return {
        "periodo": request.GET.get("periodo", ""),
        "dipendenti": filtro_dipendenti,
        "reparti": request.GET.getlist("reparto"),
        "allerta": request.GET.get("allerta", "") == "1",
    }


def _ratei_rows(request: HttpRequest, scope: str) -> list[dict]:
    from datetime import date as _date

    from anagrafica.models import SaldoCedolino
    from anagrafica.ratei_alert import filtro_allerta_q, soglie_ratei

    cf_to_nome, cf_to_reparto, id_to_reparto = _ratei_maps()
    qs = SaldoCedolino.objects.all().order_by("-data_competenza", "tax_code")

    if scope == "filtered":
        f = _ratei_filtri(request)
        if f["periodo"]:
            try:
                anno, mese, giorno = f["periodo"].split("-")
                qs = qs.filter(data_competenza=_date(int(anno), int(mese), int(giorno)))
            except (ValueError, AttributeError):
                pass
        if f["reparti"]:
            # Stesso criterio della view: filtro sui legacy_anagrafica_id del reparto.
            ids_in_reparto = [lid for lid, rep in id_to_reparto.items() if rep in f["reparti"]]
            qs = qs.filter(legacy_anagrafica_id__in=ids_in_reparto)
        if f["dipendenti"]:
            qs = qs.filter(tax_code__in=f["dipendenti"])
        if f["allerta"]:
            qs = qs.filter(filtro_allerta_q(soglie_ratei()))

    rows: list[dict] = []
    for s in qs:
        cf_u = (s.tax_code or "").upper()
        if s.anzianita_anni is not None:
            anz = f"{s.anzianita_anni}a"
            if s.anzianita_mesi:
                anz += f" {s.anzianita_mesi}m"
        else:
            anz = ""
        rows.append({
            "dipendente": cf_to_nome.get(cf_u, s.tax_code or ""),
            "reparto": cf_to_reparto.get(cf_u, ""),
            "periodo": s.data_competenza.strftime("%m-%Y") if s.data_competenza else "",
            "anzianita": anz,
            "ferie_anni_prec": s.ferie_anni_prec,
            "ferie_maturati": s.ferie_maturati,
            "ferie_goduti": s.ferie_goduti,
            "ferie_residui": s.ferie_residui,
            "rol_anni_prec": s.rol_anni_prec,
            "rol_maturati": s.rol_maturati,
            "rol_goduti": s.rol_goduti,
            "rol_residui": s.rol_residui,
            "ex_fest_anni_prec": s.ex_fest_anni_prec,
            "ex_fest_maturati": s.ex_fest_maturati,
            "ex_fest_goduti": s.ex_fest_goduti,
            "ex_fest_residui": s.ex_fest_residui,
        })
    return rows


def _ratei_filters(request: HttpRequest) -> str:
    f = _ratei_filtri(request)
    parts: list[str] = []
    if f["periodo"]:
        parts.append(f"Periodo: {f['periodo']}")
    if f["dipendenti"]:
        parts.append(f"Dipendenti: {len(f['dipendenti'])} selezionati")
    if f["reparti"]:
        parts.append("Reparti: " + ", ".join(f["reparti"]))
    if f["allerta"]:
        parts.append("Solo allerta ferie")
    return " · ".join(parts)


register(ExportSpec(
    key="ratei",
    title="Ratei ferie / ROL / ex-festività",
    sheet_title="Ratei",
    columns=[
        ("Dipendente", "dipendente"),
        ("Reparto", "reparto"),
        ("Periodo", "periodo"),
        ("Anzianità", "anzianita"),
        ("Ferie anni prec.", "ferie_anni_prec"),
        ("Ferie maturate", "ferie_maturati"),
        ("Ferie godute", "ferie_goduti"),
        ("Ferie residue", "ferie_residui"),
        ("ROL anni prec.", "rol_anni_prec"),
        ("ROL maturati", "rol_maturati"),
        ("ROL goduti", "rol_goduti"),
        ("ROL residui", "rol_residui"),
        ("Ex-fest. anni prec.", "ex_fest_anni_prec"),
        ("Ex-fest. maturate", "ex_fest_maturati"),
        ("Ex-fest. godute", "ex_fest_goduti"),
        ("Ex-fest. residue", "ex_fest_residui"),
    ],
    dataset=_ratei_rows,
    filters_label=_ratei_filters,
    permission=_hr_gate("/anagrafica/ratei/"),
))


# ── Retribuzioni — vista globale ─────────────────────────────────────────────
# Riusa `views._retribuzioni_globale_context` / `_retribuzioni_globale_rows`, cioè
# esattamente la pipeline della pagina e del suo export XLSX (filtri: dipendente
# multi, reparto multi, sesso, livello multi, periodo).
# La tabella a schermo è un pivot con colonne dinamiche (una per voce
# retributiva): l'ExportSpec ha colonne statiche, quindi le stesse celle sono
# emesse in formato lungo (una riga per dipendente+mese+voce valorizzata).

def _retribuzioni_request(request: HttpRequest, scope: str):
    if scope == "full":
        from types import SimpleNamespace

        from django.http import QueryDict

        return SimpleNamespace(GET=QueryDict())
    return request


def _retribuzioni_globale_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import VoceRetributiva
    from anagrafica.views import (
        _retribuzioni_globale_context,
        _retribuzioni_globale_rows as _pivot_rows,
    )

    req = _retribuzioni_request(request, scope)
    ctx = _retribuzioni_globale_context(req)
    pivot = _pivot_rows(ctx, ctx["group_rows"])
    colonne = ctx["colonne"]
    cat_labels = dict(VoceRetributiva.CATEGORIA_CHOICES)

    rows: list[dict] = []
    for r in pivot:
        periodo = r["data_competenza"].strftime("%m-%Y") if r["data_competenza"] else ""
        for col, cella in zip(colonne, r["celle"]):
            if cella["importo"] is None:
                continue
            rows.append({
                "dipendente": r["nome"],
                "periodo": periodo,
                "reparto": r["reparto"],
                "livello": r["livello"],
                "sesso": r["sesso"],
                "categoria": cat_labels.get(col["categoria"], col["categoria"]),
                "voce": col["label"],
                "importo": cella["importo"],
            })
    return rows


def _retribuzioni_globale_filters(request: HttpRequest) -> str:
    parts: list[str] = []
    dipendenti = [c for c in request.GET.getlist("dipendente") if c.strip()]
    reparti = request.GET.getlist("reparto")
    sesso = (request.GET.get("sesso") or "").strip()
    livelli = [v.strip() for v in request.GET.getlist("livello") if v.strip()]
    periodo = request.GET.get("periodo", "")
    if periodo:
        parts.append(f"Periodo: {periodo}")
    if dipendenti:
        parts.append(f"Dipendenti: {len(dipendenti)} selezionati")
    if reparti:
        parts.append("Reparti: " + ", ".join(reparti))
    if sesso:
        parts.append(f"Sesso: {sesso}")
    if livelli:
        parts.append("Livelli: " + ", ".join(livelli))
    return " · ".join(parts)


register(ExportSpec(
    key="retribuzioni_globale",
    title="Retribuzioni — vista globale",
    sheet_title="Retribuzioni",
    columns=[
        ("Dipendente", "dipendente"),
        ("Periodo", "periodo"),
        ("Reparto", "reparto"),
        ("Livello", "livello"),
        ("Sesso", "sesso"),
        ("Categoria", "categoria"),
        ("Voce retributiva", "voce"),
        ("Importo", "importo"),
    ],
    dataset=_retribuzioni_globale_rows,
    filters_label=_retribuzioni_globale_filters,
    permission=_hr_gate("/anagrafica/retribuzioni/globale/"),
))


# ── Anzianità di servizio (15/12/2026) ───────────────────────────────────────
# Stessa pipeline della pagina (`views.anzianita.anzianita_righe`): «risultati
# filtrati» = anno, qualifica, ricerca, solo traguardi nell'anno, cessati.

def _anzianita_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.http import QueryDict

    from anagrafica.views.anzianita import anzianita_filtri, anzianita_righe

    filtri = anzianita_filtri(request)
    if scope == "full":
        from types import SimpleNamespace

        filtri = anzianita_filtri(SimpleNamespace(GET=QueryDict("cessati=1")))
    rows = []
    for r in anzianita_righe(filtri):
        anz = r["anz"]
        riga = {
            "dipendente": r["nome_completo"],
            "qualifica": anz.qualifica,
            "prima_assunzione": anz.data_inizio.strftime("%d/%m/%Y") if anz.data_inizio else "",
            "anni": r["anni_servizio"] if r["anni_servizio"] is not None else "",
            "cessazione": r["cessato"].strftime("%d/%m/%Y") if r["cessato"] else "",
        }
        for c in r["celle"]:
            riga[c["traguardo"].chiave] = c["anno"] or ""
        rows.append(riga)
    return rows


def _anzianita_filters(request: HttpRequest) -> str:
    from anagrafica.services.anzianita import CATEGORIE
    from anagrafica.views.anzianita import anzianita_filtri

    f = anzianita_filtri(request)
    parts = [f"Anno: {f['anno']}"]
    if f["anniversario"]:
        parts.append(f"Anniversario: {f['anniversario']}° anno")
    if f["traguardo"]:
        from anagrafica.views.anzianita import traguardo_choices

        parts.append("Traguardo: " + dict(traguardo_choices())[f["traguardo"]])
    if f["sesso"]:
        from anagrafica.models import DipendenteAnagraficaCivile

        parts.append("Sesso: " + dict(DipendenteAnagraficaCivile.GENERE_CHOICES).get(f["sesso"], f["sesso"]))
    if f["categoria"]:
        parts.append("Qualifica: " + dict(CATEGORIE)[f["categoria"]])
    if f["q"]:
        parts.append(f"Ricerca: {f['q']}")
    if f["solo_anno"]:
        parts.append("Solo con traguardo nell'anno")
    if f["cessati"]:
        parts.append("Con i cessati")
    return " · ".join(parts)


def _anzianita_columns() -> list[tuple[str, str]]:
    from anagrafica.services.anzianita import TRAGUARDI

    cols = [("Dipendente", "dipendente"), ("Qualifica", "qualifica"),
            ("Prima assunzione", "prima_assunzione"), ("Anni di servizio", "anni"), ("Cessazione", "cessazione")]
    for t in TRAGUARDI:
        extra = f"€ {t.premio}, tutti" if t.premio else f"{t.nota}, tutti"
        cols.append((f"{t.titolo} anno ({extra})", t.chiave))
    return cols


register(ExportSpec(
    key="anzianita_servizio",
    title="Anzianità di servizio",
    sheet_title="Anzianità",
    columns=_anzianita_columns(),
    dataset=_anzianita_rows,
    filters_label=_anzianita_filters,
    permission=_hr_gate("/anagrafica/anzianita/"),
))


# ── Uscite previste (21/12/2026) ─────────────────────────────────────────────
# Stessa pipeline della pagina (`views.uscite.uscite_righe`): «tutto» = 10 anni senza filtri.

def _uscite_filtri(request: HttpRequest, scope: str) -> dict:
    from anagrafica.views.uscite import uscite_filtri

    f = uscite_filtri(request)
    return {**f, "anni": 10, "solo": ""} if scope == "full" else f


def _uscite_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.views.uscite import uscite_righe

    voce = lambda d: ("Ruolo: " if d["tipo"] == "ruolo" else "") + d["nome"]  # noqa: E731
    return [{
        "persona": r["nome"], "reparto": r["reparto"], "mansione": r["mansione"],
        "eta": r["eta"] if r["eta"] is not None else "", "uscita": r["quando"].strftime("%d/%m/%Y"),
        "fonte": r["fonte_label"], "scoperte": ", ".join(voce(d) for d in r["scoperte"]),
        "una_sola": ", ".join(f"{voce(d)} ({d['resta']})" for d in r["una_sola"]),
        "consegne": r["affianca"], "nota": r["nota"],
    } for r in uscite_righe(_uscite_filtri(request, scope))[0]]


def _uscite_label(request: HttpRequest) -> str:
    f = _uscite_filtri(request, "filtered")
    solo = {"anno": " · Solo entro 12 mesi", "scoperte": " · Solo da affiancare"}.get(f["solo"], "")
    return f"Entro {f['anni']} anni · Stima a {f['eta']} anni di età{solo}"


register(ExportSpec(
    key="uscite_previste",
    title="Uscite previste",
    sheet_title="Uscite previste",
    columns=[("Persona", "persona"), ("Reparto", "reparto"), ("Mansione", "mansione"), ("Età", "eta"),
             ("Uscita", "uscita"), ("Data", "fonte"), ("Resterebbe scoperto", "scoperte"),
             ("Resterebbe una sola persona", "una_sola"), ("Consegne a", "consegne"), ("Nota", "nota")],
    dataset=_uscite_rows,
    filters_label=_uscite_label,
    permission=_hr_gate("/anagrafica/uscite-previste/"),
))


# ── Costo orario (27/10/2026) ─────────────────────────────────────────────────
# Stessa pipeline della pagina (`views_coefficienti._righe_costo`): «risultati
# filtrati» = mese, reparto e ricerca della pagina; «tutto» = tutti i mesi.

def _costo_orario_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.models import CostoOrarioMensile
    from anagrafica.views_coefficienti import _righe_costo

    if scope == "full":
        from types import SimpleNamespace

        from django.http import QueryDict

        mesi = list(CostoOrarioMensile.objects.order_by("-mese").values_list("mese", flat=True).distinct())
        righe = []
        for m in mesi:
            q = QueryDict(mutable=True)
            q["mese"] = m.isoformat()
            righe += _righe_costo(SimpleNamespace(GET=q))["righe"]
    else:
        righe = _righe_costo(request)["righe"]
    return [{
        "dipendente": x["nome"], "reparto": x["reparto"], "centro_costo": x["centro_costo"], "classificazione": x["classe"],
        "mese": x["c"].mese.strftime("%m-%Y"), "rml": x["c"].rml, "giorni": x["c"].divisore_giorni,
        "ore": x["c"].divisore_ore, "costo": x["c"].costo_orario, "delta": x["delta"], "delta_pct": x["delta_pct"],
        "scost": x["scost"], "manuale": _si_no(x["c"].rml_manuale),
    } for x in righe]


def _costo_orario_filters(request: HttpRequest) -> str:
    parts = []
    from anagrafica.views_coefficienti import FILTRI_MOSTRA

    for chiave, etichetta in (("mese", "Mese"), ("reparto", "Reparto"), ("centro_costo", "Centro di costo"), ("q", "Ricerca")):
        valore = (request.GET.get(chiave) or "").strip()
        if valore:
            parts.append(f"{etichetta}: {valore}")
    mostra = request.GET.get("mostra") or ""
    if mostra in FILTRI_MOSTRA:
        parts.append(FILTRI_MOSTRA[mostra][0])
    return " · ".join(parts)


register(ExportSpec(
    key="costo_orario",
    title="Costo orario",
    sheet_title="Costo orario",
    columns=[
        ("Dipendente", "dipendente"),
        ("Reparto", "reparto"),
        ("Centro di costo", "centro_costo"),
        ("Classificazione", "classificazione"),
        ("Mese", "mese"),
        ("RML (€)", "rml"),
        ("Giorni", "giorni"),
        ("Ore al giorno", "ore"),
        ("Costo orario (€)", "costo"),
        ("Sul mese prima (€)", "delta"),
        ("Sul mese prima (%)", "delta_pct"),
        ("Scostamento dalla media (%)", "scost"),
        ("RML corretta a mano", "manuale"),
    ],
    dataset=_costo_orario_rows,
    filters_label=_costo_orario_filters,
    permission=_hr_gate("/anagrafica/retribuzioni/costo-orario/"),
))


# ── Storico del costo orario: una colonna per mese (`views_coefficienti._storico`) ──

def _storico_request(request: HttpRequest, scope: str):
    if scope == "full":
        from types import SimpleNamespace

        from django.http import QueryDict

        from anagrafica.models import CostoOrarioMensile

        mesi = list(CostoOrarioMensile.objects.order_by("mese").values_list("mese", flat=True).distinct())
        q = QueryDict(mutable=True)
        if mesi:
            q["dal"], q["al"] = mesi[0].isoformat(), mesi[-1].isoformat()
        return SimpleNamespace(GET=q)
    return request


def _costo_storico_columns(request: HttpRequest) -> list[tuple[str, str]]:
    from anagrafica.views_coefficienti import _storico

    scope = request.GET.get("scope") or "filtered"
    mesi = _storico(_storico_request(request, scope))["mesi"]
    return ([("Dipendente", "dipendente"), ("Reparto", "reparto"), ("Centro di costo", "centro_costo")]
            + [(m.strftime("%m/%Y"), m.strftime("m%Y%m")) for m in mesi]
            + [("Variazione (€)", "var"), ("Variazione (%)", "var_pct")])


def _costo_storico_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.views_coefficienti import _storico

    ctx = _storico(_storico_request(request, scope))
    out = []
    for r in ctx["righe"]:
        riga = {"dipendente": r["nome"], "reparto": r["reparto"], "centro_costo": r["centro_costo"], "var": r["var"],
                "var_pct": r["var_pct"]}
        for m, x in zip(ctx["mesi"], r["celle"]):
            riga[m.strftime("m%Y%m")] = x["c"].costo_orario if x["c"] else None
        out.append(riga)
    return out


def _costo_storico_filters(request: HttpRequest) -> str:
    parts = []
    for chiave, etichetta in (("dal", "Dal"), ("al", "Al"), ("reparto", "Reparto"), ("centro_costo", "Centro di costo"), ("q", "Ricerca")):
        valore = (request.GET.get(chiave) or "").strip()
        if valore:
            parts.append(f"{etichetta}: {valore}")
    return " · ".join(parts)


register(ExportSpec(
    key="costo_orario_storico",
    title="Storico del costo orario",
    sheet_title="Storico costo orario",
    columns=[("Dipendente", "dipendente"), ("Reparto", "reparto"), ("Centro di costo", "centro_costo")],
    columns_fn=_costo_storico_columns,
    dataset=_costo_storico_rows,
    filters_label=_costo_storico_filters,
    permission=_hr_gate("/anagrafica/retribuzioni/costo-orario/storico/"),
))


# ── Visite mediche — scadute / in scadenza ───────────────────────────────────
# Filtro replicato da `views.visite_mediche_dashboard`: ?scad=mese_corrente |
# prossimo_mese | tutti (default: scadenza ≤ 60 giorni).
# Colonne = quelle a schermo. Nessun esito/giudizio sanitario né prescrizione.

def _visite_scad_queryset(filtro: str):
    import calendar as _cal
    from datetime import date as _date, timedelta as _timedelta

    from django.utils import timezone

    from anagrafica.models import VisitaMedica

    oggi = timezone.localdate()
    if filtro == "mese_corrente":
        _, ld = _cal.monthrange(oggi.year, oggi.month)
        qs = VisitaMedica.objects.filter(
            data_scadenza__isnull=False,
            data_scadenza__range=[oggi.replace(day=1), oggi.replace(day=ld)],
        )
    elif filtro == "prossimo_mese":
        pm_y = oggi.year + 1 if oggi.month == 12 else oggi.year
        pm_m = 1 if oggi.month == 12 else oggi.month + 1
        _, ld = _cal.monthrange(pm_y, pm_m)
        qs = VisitaMedica.objects.filter(
            data_scadenza__isnull=False,
            data_scadenza__range=[_date(pm_y, pm_m, 1), _date(pm_y, pm_m, ld)],
        )
    else:
        qs = VisitaMedica.objects.filter(
            data_scadenza__isnull=False,
            data_scadenza__lte=oggi + _timedelta(days=60),
        )
    # Solo le visite correnti, come la dashboard: un rinnovo non lascia la vecchia «scaduta».
    from anagrafica.services.visite import ultime_visite_correnti_ids

    return oggi, qs.filter(id__in=ultime_visite_correnti_ids()).select_related("tipo").order_by("data_scadenza")


def _visite_mediche_rows(request: HttpRequest, scope: str) -> list[dict]:
    filtro = (request.GET.get("scad") or "").strip() if scope == "filtered" else "tutti"
    if filtro not in ("mese_corrente", "prossimo_mese"):
        filtro = "tutti"

    oggi, qs = _visite_scad_queryset(filtro)
    if scope == "filtered":
        from anagrafica.services import centro_filtro

        qs = centro_filtro.leggi(request).applica(qs)
    visite = list(qs)
    nomi = _nomi_legacy({v.legacy_anagrafica_id for v in visite})

    rows: list[dict] = []
    for v in visite:
        giorni = (v.data_scadenza - oggi).days if v.data_scadenza else None
        if giorni is None:
            stato = ""
        elif giorni < 0:
            stato = f"Scaduta da {abs(giorni)}g"
        else:
            stato = f"Tra {giorni}g"
        rows.append({
            "dipendente": nomi.get(v.legacy_anagrafica_id, f"#{v.legacy_anagrafica_id}"),
            "tipo": v.tipo.nome if v.tipo_id else "",
            "ultima_visita": v.data_svolgimento.strftime("%d-%m-%Y") if v.data_svolgimento else "",
            "scadenza": v.data_scadenza.strftime("%d-%m-%Y") if v.data_scadenza else "",
            "stato": stato,
        })
    return rows


def _visite_mediche_filters(request: HttpRequest) -> str:
    filtro = (request.GET.get("scad") or "").strip()
    labels = {
        "mese_corrente": "Scadenze del mese corrente",
        "prossimo_mese": "Scadenze del prossimo mese",
    }
    from anagrafica.services import centro_filtro

    testo = labels.get(filtro, "Scadute o in scadenza entro 60 giorni")
    centro = centro_filtro.leggi(request).etichetta
    return f"{testo} · {centro}" if centro else testo


register(ExportSpec(
    key="visite_mediche",
    title="Visite mediche — scadute o in scadenza",
    sheet_title="Scadenze",
    columns=[
        ("Dipendente", "dipendente"),
        ("Tipo", "tipo"),
        ("Ultima visita", "ultima_visita"),
        ("Scadenza", "scadenza"),
        ("Stato", "stato"),
    ],
    dataset=_visite_mediche_rows,
    filters_label=_visite_mediche_filters,
    permission=_visite_gate(),
))


# ── Visite mediche — copertura per tipologia ─────────────────────────────────
# Seconda tabella della stessa dashboard: l'unico filtro è il centro di costo.

def _visite_copertura_rows(request: HttpRequest, scope: str) -> list[dict]:
    from django.db.models import Count
    from django.utils import timezone

    from anagrafica.models import TipoVisitaMedica, VisitaMedica
    from anagrafica.services.visite import ultime_visite_correnti_ids
    from anagrafica.views.visite import _richiesti_per_ruoli

    from anagrafica.services import centro_filtro

    oggi = timezone.localdate()
    filtro_centro = centro_filtro.leggi(request) if scope == "filtered" else centro_filtro.Filtro()
    visite = filtro_centro.applica(VisitaMedica.objects.all()).filter(id__in=ultime_visite_correnti_ids())
    valide_per_tipo = {
        row["tipo_id"]: row["n"]
        for row in visite.filter(data_scadenza__gte=oggi)
        .order_by().values("tipo_id").annotate(n=Count("legacy_anagrafica_id", distinct=True))
    }
    scadute_per_tipo = {
        row["tipo_id"]: row["n"]
        for row in visite.filter(data_scadenza__lt=oggi)
        .order_by().values("tipo_id").annotate(n=Count("legacy_anagrafica_id", distinct=True))
    }

    rows: list[dict] = []
    for t in TipoVisitaMedica.objects.filter(is_active=True).prefetch_related("ruoli_operativi"):
        ruoli_ids = [r.id for r in t.ruoli_operativi.all()]
        if ruoli_ids:
            richiesti = _richiesti_per_ruoli(ruoli_ids, oggi)
            if filtro_centro.attivo:
                richiesti &= filtro_centro.ids
        else:
            richiesti = set()
        coperti = set(
            visite
            .filter(tipo=t, data_scadenza__gte=oggi)
            .values_list("legacy_anagrafica_id", flat=True)
        )
        rows.append({
            "tipologia": t.nome or "",
            "periodicita": t.durata_mesi,
            "obbligatoria": _si_no(t.obbligatoria),
            "ruoli": ", ".join(sorted(r.nome for r in t.ruoli_operativi.all())),
            "valide": valide_per_tipo.get(t.pk, 0),
            "scadute": scadute_per_tipo.get(t.pk, 0),
            "richiesti": len(richiesti),
            "coperti": len(richiesti & coperti),
            "mancanti": len(richiesti - coperti),
        })
    return rows


register(ExportSpec(
    key="visite_mediche_copertura",
    title="Visite mediche — copertura per tipologia",
    sheet_title="Copertura",
    columns=[
        ("Tipologia", "tipologia"),
        ("Periodicità (mesi)", "periodicita"),
        ("Obbligatoria", "obbligatoria"),
        ("Ruoli collegati", "ruoli"),
        ("Valide", "valide"),
        ("Scadute", "scadute"),
        ("Richiesti (ruoli)", "richiesti"),
        ("Coperti (ruoli)", "coperti"),
        ("Mancanti (ruoli)", "mancanti"),
    ],
    dataset=_visite_copertura_rows,
    permission=_visite_gate(),
))


# ── Registro categorie protette L.68/99 (Recruiting) ─────────────────────────

def _recruiting_l68_gate() -> Callable[[HttpRequest], bool]:
    """ACL della pagina + stesso controllo applicativo della view (dati particolari)."""
    acl = acl_gate("/anagrafica/recruiting/l68/")

    def _check(request: HttpRequest) -> bool:
        from anagrafica.views_recruiting import can_l68

        return bool(acl(request) and can_l68(request))

    return _check


def _recruiting_l68_anno(request: HttpRequest, scope: str) -> int | None:
    if scope != "filtered":
        return None
    from django.utils import timezone

    grezzo = (request.GET.get("anno") or "").strip()
    return int(grezzo) if grezzo.isdigit() else timezone.localdate().year


def _recruiting_l68_rows(request: HttpRequest, scope: str) -> list[dict]:
    from anagrafica.views_recruiting_l68 import righe_registro

    righe = []
    for r in righe_registro(_recruiting_l68_anno(request, scope)):
        c = r["candidato"]
        righe.append({
            "anno": c.anno_registro,
            "rif": r["rif"],
            "valutazione": r["valutazione"],
            "colloquio": r["colloquio"],
            "provenienza": r["provenienza"],
            "candidato": r["nominativo"],
            "mansione": r["mansione"],
            "categoria": r["categoria"],
            "invalidita": f"{r['invalidita']}%" if r["invalidita"] is not None else "",
            "offerta": r["offerta"],
            "nulla_osta_richiesto": c.l68_nulla_osta_richiesto_il,
            "nulla_osta_rilasciato": c.l68_nulla_osta_rilasciato_il,
            "feedback": r["feedback"],
            "assunzione": r["assunzione"],
            "stato": r["stato"],
        })
    return righe


def _recruiting_l68_filters(request: HttpRequest) -> str:
    anno = _recruiting_l68_anno(request, "filtered")
    return f"Anno {anno}" if anno else ""


register(ExportSpec(
    key="recruiting_l68",
    title="Registro categorie protette L.68/99",
    sheet_title="Registro L.68-99",
    columns=[
        ("Anno", "anno"),
        ("Rif", "rif"),
        ("Valutazione", "valutazione"),
        ("Data colloquio", "colloquio"),
        ("Provenienza CV", "provenienza"),
        ("Candidato", "candidato"),
        ("Mansione", "mansione"),
        ("Categoria", "categoria"),
        ("Invalidità", "invalidita"),
        ("Rif. offerta", "offerta"),
        ("Nulla osta richiesto", "nulla_osta_richiesto"),
        ("Nulla osta rilasciato", "nulla_osta_rilasciato"),
        ("Feedback colloquio o valutazione CV", "feedback"),
        ("Assunzione", "assunzione"),
        ("Stato", "stato"),
    ],
    dataset=_recruiting_l68_rows,
    filters_label=_recruiting_l68_filters,
    permission=_recruiting_l68_gate(),
))
