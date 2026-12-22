"""Richieste su mansioni e competenze: «Da fare», elenco, nuova richiesta, dettaglio e decisione.

Le pagine si aprono a chi apre «Il mio team» (stesso permesso di rotta); che cosa si vede
e che cosa si può fare lo decide ``services/richieste.py`` a ogni richiesta, lato server:
il responsabile vede il suo team, RDD e MSO ciò che devono approvare, HR e Qualità tutto,
la persona le richieste che la riguardano.
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.audit import log_action

from .models_richieste import RichiestaCompetenze as R
from .services import esplora_semplice, richieste as svc
from .services import mansionario_struttura as mstr

logger = logging.getLogger(__name__)
MODULE = "anagrafica"


def _int(valore) -> int | None:
    try:
        return int(valore)
    except (TypeError, ValueError):
        return None


def _notifica(ids, messaggio: str, url: str) -> None:
    """Avviso in pagina alle persone indicate (id anagrafica): chi non ha un utente non lo riceve."""
    ids = [i for i in ids if i]
    if not ids:
        return
    try:
        from core.legacy_anagrafica import fetch_anagrafica_rows
        from core.notifiche import invia_notifica

        for riga in fetch_anagrafica_rows(ids=ids):
            if riga.get("utente_id"):
                invia_notifica(int(riga["utente_id"]), "competenze_richiesta", messaggio, url)
    except Exception:
        logger.exception("Richieste: avviso non inviato")


@login_required
def da_fare(request):
    from .services import sessioni

    a = svc.attore(request)
    dati = svc.da_fare(a)
    sf = sessioni.da_fare(a)
    gruppi_sessioni = [g for g in (
        {"titolo": "Sessioni da aprire", "richieste": sf["da_aprire"], "vuoto": ""},
        {"titolo": "Ore da rendicontare", "sessioni": sf["da_rendicontare"]},
        {"titolo": "Competenze da valutare", "sessioni": sf["da_valutare"]},
        {"titolo": "Sessioni da firmare", "sessioni": sf["da_firmare"]},
        {"titolo": "La tua formazione da firmare", "sessioni": sf["da_firmare_io"]},
        {"titolo": "Sessioni da chiudere", "sessioni": sf["da_chiudere"]},
        {"titolo": "Persona uscita dall'azienda: sessione da chiudere", "sessioni": sf["usciti"]},
        {"titolo": "Verifiche NC a 6 mesi", "sessioni": sf["da_verificare_nc"]},
    ) if g.get("richieste") or g.get("sessioni")]
    return render(request, "anagrafica/pages/richieste_da_fare.html", {
        "da_approvare": dati["da_approvare"], "in_attesa": dati["in_attesa"],
        "puo_chiedere": bool(svc.tipi_ammessi(a)), "gruppi_sessioni": gruppi_sessioni,
    })


@login_required
def elenco(request):
    a = svc.attore(request)
    stato = request.GET.get("stato") or ""
    qs = svc.visibili(a)
    # Le richieste di una sola mansione: ci si arriva da «Esplora la struttura».
    from .models import CompetenzaSkm

    mansione = CompetenzaSkm.objects.filter(pk=_int(request.GET.get("mansione"))).first()
    if mansione is not None:
        qs = qs.filter(mansione=mansione)
    conteggi = {chiave: qs.filter(stato=chiave).count() for chiave, _ in R.STATO_CHOICES}
    if stato in dict(R.STATO_CHOICES):
        qs = qs.filter(stato=stato)
    else:
        stato = ""
    righe = svc.righe(qs[:300])
    _schede(request, righe)
    # La richiesta scelta: quella nell'indirizzo se è nell'elenco, altrimenti la prima.
    chiesta = _int(request.GET.get("richiesta"))
    scelta = next((x for x in righe if x["richiesta"].pk == chiesta), righe[0] if righe else None)
    dati = svc.da_fare(a)
    url_da_fare = reverse("anagrafica:richieste_da_fare")
    da_fare = [x for x in (
        {"n": len(dati["da_approvare"]), "titolo": "Richieste da approvare", "sotto": "Tocca a te decidere",
         "url": url_da_fare, "azione": "Decidi", "urgente": True},
        {"n": len(dati["in_attesa"]), "titolo": "Le mie richieste in attesa di altri",
         "sotto": "Aspettano l'approvazione o la sessione formativa", "url": url_da_fare, "azione": "Apri", "urgente": False},
    ) if x["n"]]
    return render(request, "anagrafica/pages/richieste_elenco.html", {
        "righe": righe, "stato": stato, "mansione": mansione, "scelta": scelta, "da_fare": da_fare,
        "n_tutte": sum(conteggi.values()),
        "stati": [{"chiave": c, "nome": n, "n": conteggi[c]} for c, n in R.STATO_CHOICES],
        "puo_chiedere": bool(svc.tipi_ammessi(a)),
    })


def _schede(request, righe) -> None:
    """Per ogni riga: i dati etichettati della richiesta e le pagine collegate, già aperte su di lei."""
    from django.utils import timezone

    from .services import esplora_struttura
    from .services.organizzazione_panoramica import _puo_aprire

    if not righe:
        return
    # Il permesso è della rotta: si controlla una volta sola, poi decide comunque la pagina di arrivo.
    vede_schede = _puo_aprire(request, reverse("anagrafica:dipendente_detail", args=[righe[0]["richiesta"].legacy_anagrafica_id]))
    vede_esplora = _puo_aprire(request, reverse("anagrafica:esplora_struttura"))
    for x in righe:
        r = x["richiesta"]
        campi = [("Richiesta", r.codice), ("Tipo di richiesta", r.get_tipo_display()), ("Persona", x["persona"])]
        if r.mansione_id:
            campi.append(("Mansione", r.mansione.nome))
        if r.competenza_id:
            campi.append(("Competenze" if len(r.competenze) > 1 else "Competenza", ", ".join(c.nome for c in r.competenze)))
        dopo = [("Richiesta da", f"{r.richiedente_nome} · {timezone.localtime(r.creata_il):%d/%m/%Y}"),
                ("Tocca a", x["tocca_a"] or "Nessuno")]
        if r.motivazione:
            dopo.insert(1, ("Motivo", r.motivazione))
        collegate = [{"nome": "Apri la richiesta", "spiega": "Passi, competenze che servono, storia",
                      "url": reverse("anagrafica:richiesta", args=[r.pk])}]
        if vede_schede:
            collegate.append({"nome": f"Scheda di {x['persona']}", "spiega": "Mansioni e competenze della persona",
                              "url": reverse("anagrafica:dipendente_detail", args=[r.legacy_anagrafica_id])})
        if r.mansione_id:
            if vede_esplora:
                collegate.append({"nome": "Esplora la struttura", "spiega": "Aperta su questa mansione",
                                  "url": esplora_struttura.url(mansione=r.mansione_id)})
            collegate.append({"nome": "Richieste su questa mansione", "spiega": "Tutte quelle della stessa mansione",
                              "url": f"{reverse('anagrafica:richieste')}?mansione={r.mansione_id}"})
        x["scheda"] = {"campi": campi, "livello": esplora_semplice.livello_richiesta(r), "dopo": dopo, "collegate": collegate}


def _da(request) -> str:
    """Pagina da cui si è partiti (``?da=``), solo se interna al portale; '' altrimenti."""
    from django.utils.http import url_has_allowed_host_and_scheme

    da = (request.POST.get("da") or request.GET.get("da") or "").strip()
    if da.startswith("/") and not da.startswith("//") and url_has_allowed_host_and_scheme(da, allowed_hosts={request.get_host()}):
        return da
    return ""


def _nome_da(da: str) -> str:
    """Testo del collegamento di ritorno, dal percorso della pagina di partenza."""
    if "/struttura/esplora" in da:
        return "Torna a Esplora la struttura"
    if "/dipendenti/" in da or "/dipendente/" in da:
        return "Torna alla scheda della persona"
    if "/skill-matrix" in da:
        return "Torna alla Skill Matrix"
    if "/mansionario/" in da:
        return "Torna al Mansionario"
    return "Torna alla pagina di partenza"


def _situazione_ctx(request, a, dati: dict) -> dict:
    from urllib.parse import urlencode

    from .views import _helpers
    from .views_mansionario import _puo_gestire

    su_competenza = dati["tipo"] == R.TIPO_COMPETENZA
    sit = svc.situazione(a, dati["persone"], mansione_id=None if su_competenza else dati["mansione"],
                         competenze_ids=dati["competenze"] if su_competenza else (), livello=dati["livello"])
    if sit:
        parole = {x["codice"]: x["parola"] for x in esplora_semplice.LEGENDA}
        for m in sit["mansioni"]:
            m["parola"] = parole.get(m["livello"], "")
        for x in sit["livelli_oggi"]:
            x["parola"] = parole.get(x["livello"], "")
        numero = esplora_semplice.livello_competenza(sit["livello"])
        sit["obiettivo"] = numero["codice"] if numero else ""
    # «Iscrivi a un'edizione» riporta qui, con persone e mansione già scelte.
    torna = [("tipo", dati["tipo"])] + [("persona", p) for p in dati["persone"]] + [("mansione", dati["mansione"] or "")]
    return {"sit": sit, "su_competenza": su_competenza, "senza_sessione": dati["tipo"] in R.TIPI_SENZA_SESSIONE,
            # «Cambia il livello registrato» porta a «Ruoli e mansioni in blocco»: è dell'amministrazione dell'anagrafica.
            "puo_correggere": bool(sit) and _puo_gestire(request),
            "puo_iscrivere": bool(sit) and _helpers._can_edit_formazione(request),
            "torna_qui": f"{reverse('anagrafica:richiesta_nuova')}?{urlencode([(k, v) for k, v in torna if v])}",
            "tipi_ok": svc.tipi_ammessi(a, sit["sola"]) if sit and sit["sola"] else []}


NOMI_TIPO = {R.TIPO_AGGIUNTA: "Mansione", R.TIPO_COMPETENZA: "Competenze", R.TIPO_SOSPENSIONE: "Sospensione",
             R.TIPO_RIMOZIONE: "Rimozione"}


def _contesto_nuova(a, dati: dict, errore: str = "") -> dict:
    from .models import CompetenzaCatalogo, VoceMacchinaCatalogo

    tipi = svc.tipi_ammessi(a)
    competenze: dict[int, list] = {}
    for mid, cid in VoceMacchinaCatalogo.objects.filter(attiva=True, mansione__isnull=False, catalogo__isnull=False) \
            .values_list("mansione_id", "catalogo_id"):
        competenze.setdefault(mid, []).append(cid)
    mansioni, ruoli = [], {}
    for m in mstr.mansioni():
        suoi = [r for r in m.ruoli.all() if r.is_active]
        ruoli.update({r.pk: r.nome for r in suoi})
        reparto = m.area.nome if m.area_id else m.reparto_effettivo or ""
        mansioni.append({"id": m.pk, "nome": m.nome, "reparto": reparto, "ruoli": [r.pk for r in suoi],
                         "competenze": competenze.get(m.pk, [])})
    mansioni.sort(key=lambda m: m["nome"].casefold())
    return {
        "tipi": [{"chiave": c, "nome": NOMI_TIPO[c]} for c in NOMI_TIPO if c in tipi],
        "persone": svc.persone_ammesse(a), "mansioni": mansioni,
        "ruoli": sorted(({"id": k, "nome": n} for k, n in ruoli.items()), key=lambda r: r["nome"].casefold()),
        "reparti": sorted({m["reparto"] for m in mansioni if m["reparto"]}, key=str.casefold),
        "competenze": list(CompetenzaCatalogo.objects.filter(attiva=True).order_by("nome").values("id", "nome")),
        "obiettivi": [{"valore": c, "mansione": {"L": "L · tutte almeno a 1", "U": "U · tutte almeno a 2", "O": "O · tutte a 3"}[c],
                       "competenza": "{codice} · {parola}".format(**esplora_semplice.livello_competenza(c))} for c in svc.OBIETTIVI],
        "dati": dati, "errore": errore,
        "tipi_mansione": list(R.TIPI_MANSIONE), "tipi_senza_livello": list(R.TIPI_SENZA_SESSIONE),
        "puo_onboarding": a.gestione, "inquadramenti": R.INQUADRAMENTO_CHOICES,
    }


@login_required
def nuova(request):
    a = svc.attore(request)
    if not svc.tipi_ammessi(a):
        messages.error(request, "Non puoi aprire richieste: serve essere responsabile di un team, HR o MSO.")
        return redirect("anagrafica:richieste_da_fare")
    sorgente = request.POST if request.method == "POST" else request.GET
    # Le persone si scelgono una volta sola; «altre_persone» resta per i collegamenti già in giro.
    persone = [_int(x) for x in sorgente.getlist("persona") + sorgente.getlist("altre_persone")]
    dati = {"tipo": sorgente.get("tipo") or "", "persone": list(dict.fromkeys(p for p in persone if p)),
            "mansione": _int(sorgente.get("mansione")), "competenze": list(dict.fromkeys(c for c in map(_int, sorgente.getlist("competenza")) if c)),
            "livello": (sorgente.get("livello") or "").upper(), "motivazione": sorgente.get("motivazione") or "",
            "onboarding": sorgente.get("onboarding") == "1", "inquadramento": sorgente.get("inquadramento") or ""}
    da = _da(request)
    if request.method != "POST" and request.GET.get("parziale") == "stato":
        # Pannello «Che cosa manca», ricaricato quando cambia una scelta.
        return render(request, "anagrafica/partials/_richiesta_situazione.html", _situazione_ctx(request, a, dati))
    errore = ""
    if request.method == "POST":
        try:
            richiesta = svc.crea(a, tipo=dati["tipo"], persona_id=dati["persone"][0] if dati["persone"] else None,
                                 mansione_id=dati["mansione"], competenza_id=dati["competenze"][0] if dati["competenze"] else None,
                                 altre_competenze=dati["competenze"][1:], livello=dati["livello"],
                                 motivazione=dati["motivazione"], altre_persone=dati["persone"][1:],
                                 onboarding=dati["onboarding"], inquadramento=dati["inquadramento"])
        except svc.RichiestaNonValida as exc:
            errore = str(exc)
    if request.method != "POST" or errore:
        ctx_sit = _situazione_ctx(request, a, dati)
        if dati["livello"] not in svc.OBIETTIVI:
            dati["livello"] = (ctx_sit["sit"] or {}).get("livello") or "U"
        ctx = _contesto_nuova(a, dati, errore)
        ctx.update(ctx_sit, da=da, nome_da=_nome_da(da))
        return render(request, "anagrafica/pages/richiesta_nuova.html", ctx)
    url = reverse("anagrafica:richiesta", args=[richiesta.pk])
    log_action(request, "richiesta_competenze_creata", MODULE, {
        "richiesta": richiesta.codice, "tipo": richiesta.tipo, "persona": richiesta.legacy_anagrafica_id,
        "mansione": richiesta.mansione_id, "competenze": [c.pk for c in richiesta.competenze], "livello": richiesta.livello,
    }, oggetto=richiesta)
    sigla = svc.sigla_approva(richiesta)
    _notifica(svc.titolari(sigla) - {a.legacy_id}, f"{richiesta.codice}: richiesta da approvare ({sigla}).", url)
    messages.success(request, f"Richiesta {richiesta.codice} inviata: ora tocca a {sigla}.")
    if da:
        from urllib.parse import urlencode

        return redirect(f"{url}?{urlencode({'da': da})}")
    return redirect(url)


@login_required
def dettaglio(request, pk: int):
    a = svc.attore(request)
    richiesta = get_object_or_404(R.objects.select_related("mansione", "competenza"), pk=pk)
    if not svc.puo_vedere(a, richiesta):
        raise Http404
    from .models_sessioni import SessioneFormativa
    from .services import sessioni

    if richiesta.tipo == R.TIPO_LINEA:
        # La linea di partenza non ha una richiesta da mostrare: si apre la sua sessione formativa.
        s_linea = SessioneFormativa.objects.filter(richiesta=richiesta).first()
        if s_linea is None:
            raise Http404
        return redirect("anagrafica:sessione", pk=s_linea.pk)

    riga = svc.righe([richiesta])[0]
    fabbisogno = svc.fabbisogno(richiesta)
    nomi_tutti = svc.struttura_vista._nomi(richiesta.persone_ids)
    persone_gruppo = [nomi_tutti.get(i) or f"#{i}" for i in richiesta.persone_ids] if len(richiesta.persone_ids) > 1 else []
    sessione = SessioneFormativa.objects.filter(richiesta=richiesta).first()
    return render(request, "anagrafica/pages/richiesta_dettaglio.html", {
        "sessione": sessione, "persone_gruppo": persone_gruppo, "motivo_non_apre": "" if sessione else sessioni.motivo_non_apre(a, richiesta),
        "avviso_apertura": "" if sessione or richiesta.senza_sessione else sessioni.avviso_apertura(richiesta),
        "r": richiesta, "persona": riga["persona"], "tocca_a": riga["tocca_a"], "passi": svc.passi(richiesta),
        "tabella": fabbisogno, "da_formare": svc.da_formare(fabbisogno),
        "persone_tabella": [{"id": i, "nome": nomi_tutti.get(i) or f"#{i}"} for i in richiesta.persone_ids],
        "livello": esplora_semplice.livello_richiesta(richiesta), "legenda": esplora_semplice.LEGENDA_COMPETENZE,
        "sigla": svc.sigla_approva(richiesta), "motivo_non_decide": svc.motivo_non_decide(a, richiesta),
        "eventi": list(richiesta.eventi.all()),
        "da": _da(request), "nome_da": _nome_da(_da(request)),
    })


@login_required
@require_POST
def decidi(request, pk: int):
    a = svc.attore(request)
    richiesta = get_object_or_404(R, pk=pk)
    if not svc.puo_vedere(a, richiesta):
        raise Http404
    from .services import sessioni

    azione = request.POST.get("azione")
    approva = azione == "approva"
    url = reverse("anagrafica:richiesta", args=[richiesta.pk])
    try:
        richiesta = svc.decidi(a, richiesta, approva=approva, nota=request.POST.get("nota") or "")
    except svc.RichiestaNonValida as exc:
        messages.error(request, str(exc))
        return redirect(url)
    log_action(request, "richiesta_competenze_approvata" if approva else "richiesta_competenze_respinta", MODULE, {
        "richiesta": richiesta.codice, "stato": richiesta.stato, "persona": richiesta.legacy_anagrafica_id,
    }, oggetto=richiesta)
    esito = "approvata" if approva else "respinta"
    _notifica({richiesta.richiedente_legacy_id} - {a.legacy_id}, f"{richiesta.codice}: richiesta {esito}.", url)
    messages.success(request, f"Richiesta {richiesta.codice} {esito}.")
    avviso = sessioni.avviso_apertura(richiesta) if approva and not richiesta.senza_sessione else ""
    if avviso:
        messages.warning(request, f"La sessione formativa non si è aperta. {avviso}")
    elif approva and not sessioni.motivo_non_apre(a, richiesta, da_sola=True):
        # La sessione si apre con l'approvazione, con le sole competenze sotto l'obiettivo.
        from . import views_sessioni

        try:
            s = sessioni.apri(a, richiesta, da_sola=True)
        except sessioni.SessioneNonValida as exc:
            messages.error(request, str(exc))
            return redirect(url)
        log_action(request, "sessione_formativa_aperta", MODULE, {"sessione": s.codice, "richiesta": richiesta.codice},
                   oggetto=s)
        if sessioni.puo_vedere(a, s):
            url = reverse("anagrafica:sessione", args=[s.pk])
        _notifica(views_sessioni._persone_e_capi(richiesta) - {a.legacy_id}, f"{s.codice}: sessione formativa aperta.",
                  reverse("anagrafica:sessione", args=[s.pk]))
        messages.success(request, f"Sessione {s.codice} aperta.")
    return redirect(url)
