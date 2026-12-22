"""«Reparti, aree e capi» (26/10/2026): la struttura e chi ne è il capo, in una pagina.

Un criterio per tutti (``services.capi_mansione``), quello del file della
Qualità: il capo del reparto è chi ha la «Responsabilità del reparto», il
responsabile dell'area chi ha la «Responsabilità dell'area» (area senza ruolo
responsabile = segue il reparto). Da qui si sceglie il ruolo responsabile, si
assegna o si toglie la persona e si fa una volta il passaggio dai capi scelti a mano. Vedono tutti quelli con accesso a ``/anagrafica/aree/``;
cambiano solo gli amministratori dell'anagrafica.
"""
from __future__ import annotations

import base64
import hashlib
from collections import Counter

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.audit import log_action

from .models import AreaAziendale, CentroDiCosto, Reparto, RuoloOperativo
from .models_skillmatrix import AbilitazioneMacchina, CompetenzaSkm
from .services import capi_mansione, capo_team, mansionario_struttura, reparto_unico
from .views import _helpers

MODULE = "anagrafica"


def _torna(ancora: str = ""):
    url = reverse("anagrafica:aree_list")
    return redirect(f"{url}#{ancora}" if ancora else url)


def _ruoli_opts():
    return list(RuoloOperativo.objects.filter(is_active=True).order_by("nome"))


# Filtri delle schede reparto aperti dai KPI della pagina: (etichetta, regola).
# KPI e filtro usano la stessa regola, quindi lo stesso numero.
FILTRI_REPARTI = {
    "attivi": ("Reparti attivi", lambda s: s["reparto"].is_active),
    "con_capo": ("Reparti attivi con qualcuno sulla «Responsabilità del reparto»",
                 lambda s: s["reparto"].is_active and bool(s["capi"])),
    "da_sistemare": ("Reparti attivi da sistemare", lambda s: s["reparto"].is_active and bool(s["avvisi"])),
}


def _contesto(request) -> dict:
    regola = capo_team.regola_unica_attiva()
    mappa = capo_team.mappa_capi()
    in_forza = set(mappa)
    picker = _helpers._dipendenti_picker_rows()
    nomi = {p["id"]: p["label"] for p in picker}

    from .services.struttura_v8 import area_coincide_col_reparto

    reparti = list(Reparto.objects.select_related("ruolo_responsabile").order_by("nome"))
    aree = list(AreaAziendale.objects.select_related("ruolo_responsabile", "reparto__ruolo_responsabile", "centro_di_costo").order_by("nome"))
    responsabilita = capi_mansione.mansioni_responsabilita()
    resp_aree = capi_mansione.mansioni_responsabilita_aree()
    mansioni = {m.pk: m for m in CompetenzaSkm.objects.filter(
        pk__in=set(responsabilita.values()) | set(resp_aree.values()))}
    tit_rep, tit_area = capi_mansione.titolari_struttura(reparti, aree, in_forza=in_forza)
    abilitazioni = {
        (ab.competenza_id, ab.legacy_anagrafica_id): ab.pk
        for ab in AbilitazioneMacchina.objects.filter(
            competenza_id__in=list(mansioni), in_lista=True, stato=AbilitazioneMacchina.STATO_ATTIVA,
        )
    }

    # Persone per area / reparto (catena canonica) e chi resta senza capo.
    from .services.reparto_canonico import build_area_canonica_map

    area_di = {pid: a for pid, a in build_area_canonica_map(list(in_forza)).items()}
    per_area = Counter(a.pk for a in area_di.values())
    per_reparto = Counter(a.reparto_id for a in area_di.values() if a.reparto_id)
    senza_capo = Counter(
        (area_di[pid].reparto_id if pid in area_di else None) for pid, c in mappa.items() if not c.legacy_id
    )
    origini = Counter(c.origine or "" for c in mappa.values())

    def persone(mid, ids):
        return [{"id": i, "nome": nomi.get(i, f"#{i}"), "abilitazione": abilitazioni.get((mid, i))} for i in ids]

    def a_mano(legacy_id):
        return nomi.get(legacy_id, "") if legacy_id else ""

    schede = []
    aree_per_reparto: dict[int | None, list] = {}
    for a in aree:
        aree_per_reparto.setdefault(a.reparto_id, []).append(a)
    for r in reparti:
        mid = capi_mansione.mansione_reparto(r, responsabilita)
        capi = persone(mid, tit_rep.get(r.pk, [])) if mid else []
        avvisi = []
        if not mid:
            avvisi.append("Scegli il ruolo responsabile")
        elif not capi:
            avvisi.append("Nessuno ha la «Responsabilità del reparto»: vale l'organigramma dei ruoli")
        elif len(capi) > 1:
            avvisi.append(f"{len(capi)} persone con la mansione: approva {capi[0]['nome']}, le altre sono co-capo")
        righe_aree = []
        for a in aree_per_reparto.get(r.pk, []):
            amid = resp_aree.get(a.pk)
            resp = persone(amid, tit_area.get(a.pk, [])) if amid else []
            coincide = area_coincide_col_reparto(a)
            if coincide:
                avviso = ""
            elif not a.ruolo_responsabile_id:
                avviso = "Senza ruolo responsabile: segue il reparto"
            elif not resp:
                avviso = "Nessuno ha la «Responsabilità dell'area»: segue il reparto"
            else:
                avviso = ""
            righe_aree.append({
                "area": a,
                "coincide": coincide,
                "persone": per_area.get(a.pk, 0),
                "mansione": mansioni.get(amid) if amid else None,
                "responsabili": resp,
                "a_mano": a_mano(a.responsabile_legacy_id),
                "avviso": avviso,
            })
        schede.append({
            "reparto": r,
            "mansione": mansioni.get(mid) if mid else None,
            "capi": capi,
            "a_mano": a_mano(r.caporeparto_legacy_id),
            "persone": per_reparto.get(r.pk, 0),
            "senza_capo": senza_capo.get(r.pk, 0),
            "aree": righe_aree,
            "avvisi": avvisi,
        })
    attivi = [s for s in schede if FILTRI_REPARTI["attivi"][1](s)]
    proposta = None if regola else capi_mansione.proposta()
    for a in proposta.assegnazioni if proposta else []:
        a["nome"] = nomi.get(a["legacy_id"], "")
    return {
        "regola_attiva": regola,
        "reparto_unico": reparto_unico.attiva(),
        "schede": schede,
        "aree_senza_reparto": aree_per_reparto.get(None, []),
        "kpi": {
            # Stesse regole del filtro ``?filtro=`` delle schede (FILTRI_REPARTI).
            "reparti": len(attivi),
            "con_capo": sum(1 for s in schede if FILTRI_REPARTI["con_capo"][1](s)),
            "da_sistemare": sum(1 for s in schede if FILTRI_REPARTI["da_sistemare"][1](s)),
            "persone": len(mappa),
            "senza_capo": sum(1 for c in mappa.values() if not c.legacy_id),
            "eccezioni": origini.get(capo_team.ORIGINE_PERSONA, 0),
        },
        "proposta": proposta,
        "aree_senza_ruolo": capi_mansione.aree_senza_ruolo(),
        "ruoli_opts": _ruoli_opts(),
        "dipendenti_picker": picker,
        "reparti_opts": [r for r in reparti if r.is_active],
        "centri_opts": list(CentroDiCosto.objects.filter(is_active=True).order_by("nome")),
        "is_admin": _helpers._is_anagrafica_admin(request),
    }


@login_required
def reparti_capi(request):
    from .services import reparti_capi_vista as vista

    ctx = _contesto(request)
    ctx["n_tutti"] = len(ctx["schede"])
    filtro = (request.GET.get("filtro") or "").strip()
    if filtro in FILTRI_REPARTI:
        etichetta, regola = FILTRI_REPARTI[filtro]
        ctx["schede"] = [s for s in ctx["schede"] if regola(s)]
        ctx["filtro"], ctx["filtro_label"] = filtro, etichetta
    # Il reparto nell'indirizzo si apre con la sua scheda a destra.
    chiesto = (request.GET.get("reparto") or "").strip()
    vista.arricchisci(request, ctx, da_sistemare=FILTRI_REPARTI["da_sistemare"][1],
                      scelto=int(chiesto) if chiesto.isdigit() and len(chiesto) < 10 else None)
    ctx["scelta"] = next((s for s in ctx["schede"] if s["aperto"]), None)
    ctx["da_fare"] = vista.da_fare(ctx)
    return render(request, "anagrafica/pages/aree_list.html", ctx)


SESSIONE_CATALOGO = "catalogo_struttura_file"
MAX_CATALOGO = 5 * 1024 * 1024


def file_in_prova(request, chiave: str) -> tuple[bytes, str, str]:
    """(contenuto, nome, sha) dell'Excel appena scelto o di quello già in prova nella sessione."""
    f = request.FILES.get("file")
    if f is not None:
        if not f.name.lower().endswith(".xlsx") or f.size > MAX_CATALOGO:
            raise ValueError("Serve un file Excel .xlsx, al massimo 5 MB.")
        contenuto = f.read()
        return contenuto, f.name[:120], hashlib.sha256(contenuto).hexdigest()
    salvato = request.session.get(chiave) or {}
    if not salvato or salvato.get("sha") != request.POST.get("sha"):
        raise ValueError("Scegli il file Excel e rifai la prova.")
    return base64.b64decode(salvato["dati"]), salvato["nome"], salvato["sha"]


def tieni_in_prova(request, chiave: str, contenuto: bytes, nome: str, sha: str) -> None:
    request.session[chiave] = {"sha": sha, "nome": nome, "dati": base64.b64encode(contenuto).decode()}


def scelte_excel(request, prefisso: str) -> dict[str, int]:
    """I nomi viaggiano in coppia «chiave» + «valore»: una scelta vuota è una scelta non fatta."""
    coppie = zip(request.POST.getlist(f"{prefisso}_chiave"), request.POST.getlist(f"{prefisso}_valore"), strict=False)
    return {k: int(v) for k, v in coppie if v.isdigit()}


@login_required
def catalogo_struttura(request):
    """Catalogo delle mansioni della Qualità (Excel): prova, scelte sui dubbi, caricamento."""
    from .services import struttura_catalogo as cat

    if (negato := _solo_admin(request)) is not None:
        return negato
    ctx = {"page_title": "Carica il catalogo delle mansioni", "NUOVO": cat.NUOVO}
    pagina = "anagrafica/pages/catalogo_struttura.html"
    if request.method != "POST":
        return render(request, pagina, ctx)
    f = request.FILES.get("file")
    try:
        contenuto, nome_file, sha = file_in_prova(request, SESSIONE_CATALOGO)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:catalogo_struttura")
    applica = f is None and request.POST.get("azione") == "applica"
    try:
        r = cat.carica(contenuto, applica=applica, user=request.user, scelte_reparti=scelte_excel(request, "rep") if f is None else {},
                       scelte_mansioni=scelte_excel(request, "man") if f is None else {})
    except ValueError as exc:
        messages.error(request, str(exc))
        if f is not None:
            return redirect("anagrafica:catalogo_struttura")
        return render(request, pagina, {**ctx, "sha": sha, "nome_file": nome_file, "errore": True})
    if r.applicato:
        request.session.pop(SESSIONE_CATALOGO, None)
        log_action(request, "update", MODULE, {"oggetto": "catalogo_struttura", "file": nome_file, "sha256": sha,
                                               "conteggi": r.conteggi()})
        messages.success(request, "Catalogo caricato: reparti, centri di costo e mansioni sono aggiornati.")
    else:
        tieni_in_prova(request, SESSIONE_CATALOGO, contenuto, nome_file, sha)
        if applica:
            messages.warning(request, f"Mancano {len(r.sospese)} scelte: non è stato caricato niente.")
    nomi = {p["id"]: p["label"] for p in _helpers._dipendenti_picker_rows()}
    gruppi: dict[str, list] = {}
    for x in r.righe:
        if x.fase == "persone" and x.oggetto[1:].isdigit():
            x.oggetto = nomi.get(int(x.oggetto[1:]), x.oggetto)
        gruppi.setdefault("Da decidere dopo" if x.azione == "segnala" else {"centri": "Centri di costo"}.get(x.fase, x.fase.capitalize()), []).append(x)
    decidere = gruppi.pop("Da decidere dopo", [])
    return render(request, pagina, {
        **ctx, "r": r, "sha": sha, "nome_file": nome_file,
        "gruppi": [{"nome": k, "righe": v} for k, v in gruppi.items()], "da_decidere": decidere,
        "aree_oggi": list(AreaAziendale.objects.filter(is_active=True).select_related("reparto").order_by("nome")),
        "dubbi": [x for x in r.reparti if not x["certo"]], "certi": [x for x in r.reparti if x["certo"]],
    })


def _solo_admin(request):
    if not _helpers._is_anagrafica_admin(request):
        messages.error(request, "Reparti, aree e capi li cambia l'amministrazione dell'anagrafica.")
        return _torna()
    return None


@login_required
@require_POST
def capi_passaggio(request):
    """Una volta: assegna le «Responsabilità» a chi oggi è capo e accende la regola unica."""
    if (negato := _solo_admin(request)) is not None:
        return negato
    if capo_team.regola_unica_attiva():
        messages.info(request, "Il passaggio è già fatto: i capi vengono dalle mansioni.")
        return _torna()
    if request.POST.get("conferma") != "1":
        messages.error(request, "Per fare il passaggio spunta la conferma.")
        return _torna("passaggio")
    try:
        esito = capi_mansione.applica_passaggio(user=request.user)
    except ValueError as exc:
        messages.error(request, str(exc))
        return _torna("passaggio")
    log_action(request, "update", MODULE, {"oggetto": "capi_da_mansione", **esito})
    messages.success(request, f"Passaggio fatto: {esito['assegnazioni']} mansioni assegnate, "
                              f"{esito['schede']} schede e {esito['mapping']} righe di assenze/automazioni allineate.")
    return _torna()


@login_required
@require_POST
def capi_ruolo_aree(request):
    """Le aree senza ruolo responsabile prendono quello del reparto (come nel file della Qualità)."""
    if (negato := _solo_admin(request)) is not None:
        return negato
    ids = [int(v) for v in request.POST.getlist("area") if str(v).isdigit()]
    fatte = capi_mansione.ruolo_del_reparto_alle_aree(ids or None)
    log_action(request, "update", MODULE, {"oggetto": "capi_ruolo_aree", "aree": ids, "fatte": fatte})
    messages.success(request, f"Ruolo responsabile dato a {fatte} aree: ognuna ha ora la sua «Responsabilità dell'area».")
    return _torna("passaggio")


@login_required
@require_POST
def capo_assegna(request, mansione_id: int):
    """Mette una persona sulla «Responsabilità» di un reparto o di un'area."""
    if (negato := _solo_admin(request)) is not None:
        return negato
    mansione = get_object_or_404(CompetenzaSkm, pk=mansione_id)
    ancora = request.POST.get("ancora", "")
    if not capi_mansione.e_mansione_capo(mansione.pk):
        messages.error(request, "Questa mansione non decide il capo di nessun reparto o area.")
        return _torna(ancora)
    raw = (request.POST.get("legacy_id") or "").strip()
    if not raw.isdigit():
        messages.error(request, "Scegli la persona.")
        return _torna(ancora)
    ab = capi_mansione.assegna_responsabilita(mansione, int(raw), user=request.user)
    log_action(request, "update", MODULE, {"oggetto": "capo_mansione_assegna", "mansione": mansione.pk,
                                           "legacy_anagrafica_id": int(raw)}, oggetto=ab)
    messages.success(request, f"Assegnata «{mansione.nome}».")
    return _torna(ancora)


@login_required
@require_POST
def capo_togli(request, abilitazione_id: int):
    if (negato := _solo_admin(request)) is not None:
        return negato
    ab = get_object_or_404(AbilitazioneMacchina, pk=abilitazione_id)
    ancora = request.POST.get("ancora", "")
    if not capi_mansione.e_mansione_capo(ab.competenza_id):
        messages.error(request, "Questa mansione non decide il capo di nessun reparto o area.")
        return _torna(ancora)
    mansionario_struttura.togli(ab)
    log_action(request, "update", MODULE, {"oggetto": "capo_mansione_togli", "mansione": ab.competenza_id,
                                           "legacy_anagrafica_id": ab.legacy_anagrafica_id}, oggetto=ab)
    messages.success(request, "Tolta la «Responsabilità».")
    return _torna(ancora)
