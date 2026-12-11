"""Export della scheda professionale: l'elenco delle persone e le sessioni formative di una persona.

Nei file entrano solo le righe che l'utente vede a video: ``scheda_professionale.visibili``.
"""
from __future__ import annotations

from django.http import Http404, HttpRequest

from .exports import ExportSpec, acl_gate, register
from .services import richieste as rq
from .services import scheda_professionale as sp


def _schede_rows(request: HttpRequest, scope: str) -> list[dict]:
    from .views_scheda_professionale import filtra

    righe = sp.elenco(sp.visibili(rq.attore(request)))
    if scope == "filtered":
        righe = filtra(righe, request)
    return [{"persona": r["nome"], "ruolo": ", ".join(x["nome"] for x in r["ruoli"]),
             "reparto": (r["reparto"] or {}).get("nome", ""), "responsabile": (r["responsabile"] or {}).get("nome", ""),
             "mansioni": ", ".join(f"{m['nome']} ({m['livello']['codice']})" if m["livello"] else m["nome"]
                                   for m in r["mansioni"])} for r in righe]


def _schede_filters(request: HttpRequest) -> str:
    parti = []
    if (request.GET.get("q") or "").strip():
        parti.append(f"Ricerca: {request.GET['q'].strip()}")
    if (request.GET.get("reparto") or "").isdigit():
        parti.append("Un reparto")
    if (request.GET.get("responsabile") or "").isdigit():
        parti.append("Un responsabile")
    return " · ".join(parti)


register(ExportSpec(
    key="schede_professionali",
    title="Schede professionali",
    sheet_title="Persone",
    columns=[("Persona", "persona"), ("Ruolo", "ruolo"), ("Reparto", "reparto"), ("Responsabile", "responsabile"),
             ("Mansioni", "mansioni")],
    dataset=_schede_rows,
    filters_label=_schede_filters,
    permission=acl_gate("/anagrafica/competenze/scheda-professionale/"),
))


def _persona(request: HttpRequest) -> int:
    grezzo = request.GET.get("persona") or ""
    if not grezzo.isdigit() or int(grezzo) not in sp.visibili(rq.attore(request)):
        raise Http404("Scheda non disponibile.")
    return int(grezzo)


def _sessioni_rows(request: HttpRequest, scope: str) -> list[dict]:
    righe = sp.sessioni_formative(_persona(request))
    filtro = request.GET.get("tipo") or ""
    if scope == "filtered" and filtro in sp.FILTRI:
        righe = [x for x in righe if sp.FILTRI[filtro][1](x)]
    return [{"periodo": x["periodo"], "tipo": x["tipo_nome"], "cosa": x["cosa"], "evidenza": x["evidenza"],
             "origine": f"{x['origine']} · {x['origine_sotto']}", "livello": x["livello"], "stato": x["stato_nome"],
             "fine_prevista": f"{x['fine_prevista']:%d/%m/%Y}" if x["fine_prevista"] else "",
             "scadenza": f"{x['scadenza']:%d/%m/%Y}" if x["scadenza"] else ""} for x in righe]


def _sessioni_filters(request: HttpRequest) -> str:
    from .views_sessioni import _riga_persona

    nome = _riga_persona(_persona(request))["nome"]
    filtro = request.GET.get("tipo") or ""
    return f"{nome} · {sp.FILTRI[filtro][0]}" if filtro in sp.FILTRI else nome


register(ExportSpec(
    key="scheda_professionale_sessioni",
    title="Sessioni formative della persona",
    sheet_title="Sessioni formative",
    columns=[("Periodo", "periodo"), ("Tipo", "tipo"), ("Competenza o corso", "cosa"), ("Evidenza", "evidenza"),
             ("Da dove viene", "origine"), ("Livello", "livello"), ("Stato", "stato"), ("Fine prevista", "fine_prevista"),
             ("Scadenza", "scadenza")],
    dataset=_sessioni_rows,
    filters_label=_sessioni_filters,
    permission=acl_gate("/anagrafica/competenze/scheda-professionale/"),
))
