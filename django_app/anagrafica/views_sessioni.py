"""Sessioni formative: elenco, dettaglio, apertura dalla richiesta, valutazione, firme, chiusura.

Stesso permesso di rotta delle richieste («Il mio team»); che cosa si vede e che cosa si può fare
lo decide ``services/sessioni.py`` a ogni richiesta, lato server. I file caricati (registro MOD.040,
foglio firmato) si scaricano solo da qui, dopo lo stesso controllo.
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.audit import log_action

from .models import CompetenzaCatalogo, TrainingCourse
from .models_richieste import RichiestaCompetenze as R
from .models_sessioni import SessioneFormativa as S, SessioneRiga as Riga
from .services import esplora_semplice
from .services import richieste as rq
from .services import percorsi
from .services import sessioni as svc
from .services import sessioni_corso
from .views_richieste import _int, _notifica

logger = logging.getLogger(__name__)
MODULE = "anagrafica"
ESTENSIONI_FILE = (".pdf", ".jpg", ".jpeg", ".png")
MAX_FILE = 10 * 1024 * 1024
FILTRI = {
    "aperte": ("Aperte", lambda s: s.aperta),
    "ritardo": ("In ritardo", lambda s: svc.in_ritardo(s)),
    "positive": ("Chiuse positive", lambda s: s.stato == S.STATO_POSITIVA),
    "negative": ("Chiuse negative", lambda s: s.stato == S.STATO_NEGATIVA),
}


def _file(request, campo: str):
    f = request.FILES.get(campo)
    if not f:
        return None
    if not f.name.lower().endswith(ESTENSIONI_FILE) or f.size > MAX_FILE:
        raise svc.SessioneNonValida("Il file deve essere PDF o un'immagine (JPG, PNG) fino a 10 MB.")
    return f


def _capo(persona_id: int) -> int | None:
    try:
        from .services import capo_team

        capo = capo_team.capo_di(persona_id)
        return getattr(capo, "legacy_id", None)
    except Exception:
        logger.exception("Sessioni: capo non trovato")
        return None


def _persone_e_capi(richiesta) -> set:
    """Chi avvisare: ogni persona della richiesta (anche di gruppo) e il suo responsabile."""
    persone = set(richiesta.persone_ids)
    return persone | {_capo(p) for p in persone}


def _scheda(s, riga: dict) -> dict:
    r = s.richiesta
    linea = r.tipo == R.TIPO_LINEA
    campi = [("Sessione", s.codice), ("Persona", riga["persona"]),
             ("Causale", "Esperienza pregressa (linea di partenza)") if linea else ("Richiesta", f"{r.codice} · {r.get_tipo_display()}")]
    if r.mansione_id:
        campi.append(("Mansione", r.mansione.nome))
    if r.competenza_id:
        campi.append(("Competenze" if len(r.competenze) > 1 else "Competenza", ", ".join(c.nome for c in r.competenze)))
    lv = esplora_semplice.livello_richiesta(r)
    campi += [("Livello da raggiungere", "{codice} · {parola}".format(**lv) if lv else "—"), ("Competenze valutate", f"{riga['fatte']} di {riga['totale']}"),
              ("Fine prevista", (f"{riga['fine_prevista']:%d/%m/%Y}" + (" · in ritardo" if riga["in_ritardo"] else "")) if riga["fine_prevista"] else "—"),
              ("Stato", s.get_stato_display()), ("Tocca a", riga["tocca_a"] or "Nessuno"),
              ("Aperta da", f"{s.aperta_da_nome} · {timezone.localtime(s.aperta_il):%d/%m/%Y}")]
    url = reverse("anagrafica:sessione", args=[s.pk])
    return {"campi": campi, "azioni": [{"nome": "Apri la sessione", "url": url}],
            "collegate": [] if linea else [{"nome": f"Richiesta {r.codice}", "spiega": "Chi l'ha chiesta e chi l'ha approvata",
                                            "url": reverse("anagrafica:richiesta", args=[r.pk])}]}


@login_required
def elenco(request):
    a = rq.attore(request)
    tutte = list(svc.visibili(a).prefetch_related("righe"))
    filtro = request.GET.get("stato") or ""
    conteggi = {k: sum(1 for s in tutte if regola(s)) for k, (_, regola) in FILTRI.items()}
    scelte = [s for s in tutte if FILTRI[filtro][1](s)] if filtro in FILTRI else tutte
    if filtro not in FILTRI:
        filtro = ""
    righe = svc.righe(scelte[:300])
    for x in righe:
        x["scheda"] = _scheda(x["sessione"], x)
    chiesta = _int(request.GET.get("sessione"))
    dati = svc.da_fare(a)
    da_fare = [x for x in (
        {"n": len(dati["da_aprire"]), "titolo": "Sessioni da aprire", "sotto": "Richieste approvate senza sessione"},
        {"n": len(dati["da_rendicontare"]), "titolo": "Ore da rendicontare", "sotto": "Percorsi finiti o che finiscono entro 30 giorni"},
        {"n": len(dati["da_valutare"]), "titolo": "Competenze da valutare", "sotto": "Sessioni con righe aperte"},
        {"n": len(dati["da_firmare"]), "titolo": "Sessioni da firmare", "sotto": "Tutte le competenze valutate"},
        {"n": len(dati["da_firmare_io"]), "titolo": "Da firmare tu", "sotto": "La tua formazione è pronta"},
        {"n": len(dati["da_chiudere"]), "titolo": "Sessioni da chiudere", "sotto": "Firmate da tutti"},
        {"n": len(dati["usciti"]), "titolo": "Persona uscita", "sotto": "Sessioni da chiudere come negative"},
        {"n": len(dati["da_verificare_nc"]), "titolo": "Verifiche NC", "sotto": "Sei mesi dopo la fine del percorso"},
    ) if x["n"]]
    from .models_sessioni import ContatoreMatricola
    from .views import _helpers

    return render(request, "anagrafica/pages/sessioni_elenco.html", {
        "contatori": list(ContatoreMatricola.objects.all()) if _helpers._is_anagrafica_admin(request) else [],
        "righe": righe, "filtro": filtro, "n_tutte": len(tutte),
        "filtri": [{"chiave": k, "nome": n, "n": conteggi[k]} for k, (n, _) in FILTRI.items()],
        "scelta": next((x for x in righe if x["sessione"].pk == chiesta), righe[0] if righe else None),
        "da_fare": da_fare, "da_aprire": dati["da_aprire"],
        "corsi_da_verificare": sessioni_corso.da_verificare() if a.gestione else [],
        "puo_nuova": _helpers._can_edit_formazione(request), "puo_linea": a.gestione,
        **(_dati_percorso(request, a) if a.gestione else {}),
    })


def _dati_percorso(request, a) -> dict:
    """Scelte del modulo «Nuovo percorso formativo» ed edizioni da convertire (Qualità e HR)."""
    mansioni = percorsi.mansioni_attive()
    da_convertire = percorsi.da_convertire(mansioni)
    chiesta = _int(request.GET.get("converti"))
    return {
        "da_convertire": da_convertire, "converti": next((x["i"].pk for x in da_convertire if x["i"].pk == chiesta), None),
        "p_persone": rq.persone_ammesse(a), "p_mansioni": mansioni, "p_livelli": [x for x in esplora_semplice.LEGENDA if x["codice"] in rq.OBIETTIVI],
        "p_competenze": CompetenzaCatalogo.objects.filter(attiva=True).order_by("nome"),
        "p_corsi": TrainingCourse.objects.filter(is_active=True).only("pk", "codice", "titolo").order_by("titolo"),
    }


def _contesto_percorso(a, s, righe) -> dict:
    p = percorsi.di(s)
    puo_imposta = not percorsi.motivo_non_imposta(a, s)
    out = {"p": p, "puo_imposta": puo_imposta, "puo_rendicontare": bool(p) and not percorsi.motivo_non_rendiconta(a, s),
           "vede_richiesta": rq.puo_vedere(a, s.richiesta)}
    if puo_imposta:
        dentro = {x.legacy_anagrafica_id for x in s.partecipanti.all()}
        out["p_persone"] = [x for x in rq.persone_ammesse(a) if x["id"] not in dentro]
    if p is None:
        return out
    salvati = {f"{m.mese:%Y-%m}": m for m in p.mesi.all()}
    oggi = timezone.localdate()
    fine = p.fine_effettiva or min(p.al, max(oggi, p.dal))
    ultimo = max(p.al, oggi, fine)
    out.update({
        "p_ore": percorsi.righe_ore(p) if p.rendicontato else [], "p_fine": fine,
        "p_mesi": [{"chiave": f"{m:%Y-%m}", "mese": m, "salvato": salvati.get(f"{m:%Y-%m}")}
                   for m in percorsi.mesi_fra(p.dal, ultimo)],
        "p_righe": [x for x in righe if x["r"].modalita == Riga.MODO_AFFIANCAMENTO and x["r"].stato != Riga.STATO_GIA_PRESENTE],
        "p_nc_dovuta": percorsi.nc_dovuta(s), "p_puo_nc": not percorsi.motivo_non_approva(a, s),
    })
    return out


def _sessione_visibile(request, pk: int):
    a = rq.attore(request)
    s = get_object_or_404(S.objects.select_related("richiesta__mansione", "richiesta__competenza", "percorso__corso"), pk=pk)
    if not svc.puo_vedere(a, s):
        raise Http404
    return a, s


def _edizione_completata(riga) -> bool:
    """La persona ha completato l'edizione della riga (un'edizione appena creata o pianificata non basta)."""
    from .models import TrainingEnrollment

    return TrainingEnrollment.objects.filter(sessione_id=riga.edizione_id, legacy_anagrafica_id=riga.legacy_anagrafica_id,
                                             stato="COMPLETATO").exclude(idoneo=False).exists()


def _tutor_possibili(righe) -> list[dict]:
    """Chi può fare da tutor interno: le persone in forza (il controllo «non sé stesso» è nel servizio)."""
    from core.naming import chiave_testo

    ids = set(rq.in_forza()) | {r.tutor_legacy_id for r in righe if r.tutor_legacy_id}
    nomi = rq.struttura_vista._nomi(sorted(ids))
    return sorted(({"id": i, "nome": nomi[i]} for i in ids if nomi.get(i)), key=lambda p: chiave_testo(p["nome"]))


@login_required
def dettaglio(request, pk: int):
    from django.db.models import prefetch_related_objects

    a, s = _sessione_visibile(request, pk)
    # Sola lettura: righe e partecipanti si leggono una volta, poi ogni controllo usa quelle.
    prefetch_related_objects([s], "righe", "partecipanti")
    persona = svc.righe([s])[0]
    nomi = persona["nomi"]
    from .views import _helpers

    tutte = list(s.righe.select_related("corso", "area", "edizione", "voce__corso", "voce__qualifica", "voce__processo_mpq"))
    requisiti = svc.requisiti_mancanti([g for g in tutte if not g.fatta or svc.oltre_tetto(g.livello_raggiunto)])
    fuori = svc.usciti(s)
    righe = []
    for riga in tutte:
        corso = svc.corso_richiesto(riga)
        proposta = svc.iscrizione_proposta(riga.legacy_anagrafica_id, corso.pk) if corso and not riga.fatta else None
        righe.append({"r": riga, "uscita": riga.legacy_anagrafica_id in fuori, "persona": nomi.get(riga.legacy_anagrafica_id, ""),
                      "richiesto": esplora_semplice.livello_competenza(riga.livello_richiesto),
                      "raggiunto": esplora_semplice.livello_competenza(riga.livello_raggiunto),
                      "oggi": esplora_semplice.livello_competenza(riga.livello_oggi),
                      "motivo_non_valuta": svc.motivo_non_valuta(a, riga),
                      "corso_richiesto": corso, "requisito": requisiti.get(riga.pk),
                      "iscrizione": proposta,
                      "registro": riga.modalita == Riga.MODO_AFFIANCAMENTO and svc.registro_attivita(riga)[0] is not None,
                      "pronta": bool(riga.edizione_id and not riga.fatta and riga.pk not in requisiti
                                     and _edizione_completata(riga))})
    lezioni = svc.lezioni(s)
    eventi = list(s.eventi.all())
    return render(request, "anagrafica/pages/sessione_dettaglio.html", {
        "s": s, "r": s.richiesta, "persona": persona["persona"], "tocca_a": persona["tocca_a"],
        "passi": svc.passi(s), "righe": righe, "in_attesa": persona["in_attesa"], "in_ritardo": persona["in_ritardo"],
        "fine_prevista": persona["fine_prevista"], "fatte": persona["fatte"], "totale": persona["totale"],
        "livello": esplora_semplice.livello_richiesta(s.richiesta),
        "obiettivo_numero": (esplora_semplice.livello_competenza(s.richiesta.livello) or {}).get("codice", ""), "legenda": esplora_semplice.LEGENDA_COMPETENZE,
        "sigla": svc.sigla_firma(s), "ha_affiancamento": svc.ha_affiancamento(s),
        "motivo_non_firma_approvatore": svc.motivo_non_firma_approvatore(a, s),
        "motivo_non_firma_persona": svc.motivo_non_firma_persona(a, s, su_carta=False),
        "motivo_non_firma_carta": svc.motivo_non_firma_persona(a, s, su_carta=True),
        "partecipanti": [{"p": p, "nome": persona["nomi"].get(p.legacy_anagrafica_id) or f"#{p.legacy_anagrafica_id}",
                          "uscita": p.legacy_anagrafica_id in fuori,
                          "sono_io": bool(a.legacy_id) and a.legacy_id == p.legacy_anagrafica_id} for p in s.partecipanti.all()],
        "motivo_non_chiude": svc.motivo_non_chiude(a, s), "puo_chiudere_negativa": s.aperta and a.gestione, "usciti": svc.tutti_usciti(s),
        "eventi": eventi, "livelli_mansione": svc.livelli_mansione(s, nomi), "altre_mansioni": svc.altre_mansioni(eventi, s, nomi),
        "tutor_possibili": _tutor_possibili(tutte) if s.aperta else [], "corsi": TrainingCourse.objects.filter(is_active=True).only("pk", "codice", "titolo").order_by("titolo"),
        "modi": Riga.MODO_CHOICES, "verifiche": Riga.VERIFICA_CHOICES, "livelli": esplora_semplice.LEGENDA_COMPETENZE,
        "oggi": timezone.localdate(), "edizioni": svc.edizioni_partecipanti([s.richiesta.legacy_anagrafica_id] + [g.legacy_anagrafica_id for g in tutte]),
        "puo_iscrivere": s.aperta and _helpers._can_edit_formazione(request),
        "avviso_senza_competenze": svc.avviso_apertura(s.richiesta) if not tutte else "",
        "linea": svc.e_linea(s), "n_da_confermare": len(svc.da_confermare_linea(a, s)),
        "lezioni": [{**x, "presenti": [nomi.get(i) or f"#{i}" for i in x["presenti"]]} for x in lezioni],
        "ore_lezioni": svc.ore_lezioni(s, lezioni), "motivo_non_lezione": svc.motivo_non_lezione(a, s),
        **_contesto_percorso(a, s, righe),
    })


def _esegui(request, s, azione, messaggio: str, *, log: str, notifica: str = ""):
    url = reverse("anagrafica:sessione", args=[s.pk])
    try:
        s = azione()
    except svc.SessioneNonValida as exc:
        messages.error(request, str(exc))
        return redirect(url)
    log_action(request, log, MODULE, {"sessione": s.codice, "stato": s.stato}, oggetto=s)
    if notifica:
        _notifica(_persone_e_capi(s.richiesta) - {rq.attore(request).legacy_id}, f"{s.codice}: {notifica}", url)
    messages.success(request, messaggio)
    return redirect(url)


@login_required
@require_POST
def apri(request, richiesta_pk: int):
    a = rq.attore(request)
    richiesta = get_object_or_404(R, pk=richiesta_pk)
    if not rq.puo_vedere(a, richiesta):
        raise Http404
    try:
        s = svc.apri(a, richiesta)
    except svc.SessioneNonValida as exc:
        messages.error(request, str(exc))
        return redirect("anagrafica:richiesta", pk=richiesta.pk)
    log_action(request, "sessione_formativa_aperta", MODULE, {"sessione": s.codice, "richiesta": richiesta.codice},
               oggetto=s)
    url = reverse("anagrafica:sessione", args=[s.pk])
    _notifica(_persone_e_capi(richiesta) - {a.legacy_id}, f"{s.codice}: sessione formativa aperta.", url)
    messages.success(request, f"Sessione {s.codice} aperta.")
    return redirect(url)


@login_required
@require_POST
def valuta(request, riga_pk: int):
    riga = get_object_or_404(Riga.objects.select_related("sessione"), pk=riga_pk)
    a, s = _sessione_visibile(request, riga.sessione_id)
    p = request.POST

    mancanti_prima = len(svc.righe_mancanti(s))

    def fai():
        svc.valuta(a, riga, modalita=p.get("modalita") or "", livello=p.get("livello") or "", nota=p.get("nota") or "",
                   conferma_cambio=p.get("conferma_cambio") == "1", descrizione=p.get("descrizione") or "",
                   data_verifica=p.get("data_verifica"), tutor_nome=p.get("tutor_nome") or "", tutor_id=_int(p.get("tutor")), dal=p.get("dal"),
                   al=p.get("al"), ore=p.get("ore"), registro=_file(request, "registro_mod040"),
                   corso_id=_int(p.get("corso")), docente_ente=p.get("docente_ente") or "",
                   data_corso=p.get("data_corso"), verifica=p.get("verifica") or "",
                   edizione_id=_int(p.get("edizione")), fine_prevista=p.get("fine_prevista"))
        dopo = S.objects.get(pk=s.pk)
        tutor = Riga.objects.filter(pk=riga.pk).values_list("tutor_legacy_id", flat=True).first()
        if tutor and tutor not in (riga.tutor_legacy_id, a.legacy_id):
            _notifica({tutor}, f"{s.codice}: sei il tutor per «{riga.competenza_nome}».", reverse("anagrafica:sessione", args=[s.pk]))
        _avvisi_valutazione(a, dopo, mancanti_prima)
        return dopo

    return _esegui(request, s, fai, f"«{riga.competenza_nome}» salvata.", log="sessione_formativa_valutazione")


@login_required
@require_POST
def crea_corso(request, riga_pk: int):
    """Corso non a catalogo: nasce «da verificare» con la sua edizione e la persona iscritta."""
    riga = get_object_or_404(Riga.objects.select_related("sessione"), pk=riga_pk)
    a, s = _sessione_visibile(request, riga.sessione_id)
    p = request.POST

    def fai():
        sessioni_corso.crea_corso(a, riga, titolo=p.get("titolo") or "", ore=p.get("ore"), ente=p.get("ente") or "",
                                  dal=p.get("dal"), al=p.get("al"), conferma_nuovo=p.get("conferma_nuovo") == "1")
        _notifica(rq.titolari("MSO") - {a.legacy_id}, f"{s.codice}: creato un corso da verificare.",
                  reverse("anagrafica:sessioni") + "#corsi-da-verificare")
        return S.objects.get(pk=s.pk)

    return _esegui(request, s, fai, "Corso creato, da verificare: la persona è iscritta all'edizione.",
                   log="sessione_formativa_corso_creato")


@login_required
@require_POST
def conferma_corso(request, corso_pk: int):
    a = rq.attore(request)
    corso = get_object_or_404(TrainingCourse, pk=corso_pk)
    try:
        sessioni_corso.conferma(a, corso)
    except svc.SessioneNonValida as exc:
        messages.error(request, str(exc))
    else:
        log_action(request, "sessione_formativa_corso_verificato", MODULE, {"corso": corso.codice})
        messages.success(request, f"Corso {corso.codice} verificato.")
    return redirect(reverse("anagrafica:sessioni") + "#corsi-da-verificare")


@login_required
@require_POST
def lezione_aggiungi(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    p = request.POST

    def fai():
        svc.aggiungi_lezione(a, s, data=p.get("data"), ore=p.get("ore"), argomento=p.get("argomento") or "",
                             docente=p.get("docente") or "", riga_id=_int(p.get("riga")), presenti=p.getlist("presenti"))
        return s

    risposta = _esegui(request, s, fai, "Lezione registrata.", log="sessione_formativa_lezione")
    risposta["Location"] += "#lezioni"
    return risposta


@login_required
@require_POST
def lezione_togli(request, lezione_pk: int):
    from .models_sessioni import SessioneLezione

    lezione = get_object_or_404(SessioneLezione.objects.select_related("sessione"), pk=lezione_pk)
    a, s = _sessione_visibile(request, lezione.sessione_id)

    def fai():
        svc.togli_lezione(a, lezione)
        return s

    risposta = _esegui(request, s, fai, "Lezione tolta: resta scritto nella storia.", log="sessione_formativa_lezione_tolta")
    risposta["Location"] += "#lezioni"
    return risposta


def _avvisi_valutazione(a, s, mancanti_prima: int) -> None:
    """Avanzamento: il responsabile lo sa se valuta un altro; chi firma lo sa quando tutto è valutato."""
    url = reverse("anagrafica:sessione", args=[s.pk])
    persona = s.richiesta.legacy_anagrafica_id
    capo = _capo(persona)
    if capo and capo != a.legacy_id:
        _notifica({capo}, f"{s.codice}: una competenza è stata valutata.", url)
    if mancanti_prima and not svc.righe_mancanti(s):
        sigla = svc.sigla_firma(s)
        _notifica(rq.titolari(sigla) - {a.legacy_id}, f"{s.codice}: tutte le competenze valutate, tocca a {sigla} firmare.", url)


@login_required
@require_POST
def firma_approvatore(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    return _esegui(request, s, lambda: svc.firma_approvatore(a, s, visto_mod040=request.POST.get("visto_mod040") == "1"),
                   f"Sessione {s.codice} firmata.", log="sessione_formativa_firma_approvatore",
                   notifica="firmata da chi ha approvato: tocca alla persona firmare.")


@login_required
@require_POST
def firma_persona(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    su_carta = request.POST.get("modo") == "carta"
    return _esegui(request, s, lambda: svc.firma_persona(a, s, su_carta=su_carta, data_firma=request.POST.get("data_firma"),
                                                         file=_file(request, "foglio") if su_carta else None,
                                                         persona_id=_int(request.POST.get("persona"))),
                   "Firma della persona registrata.", log="sessione_formativa_firma_persona")


@login_required
@require_POST
def chiudi(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    if request.POST.get("esito") == "negativa":
        return _esegui(request, s, lambda: svc.chiudi_negativa(a, s, motivo=request.POST.get("motivo") or ""),
                       f"Sessione {s.codice} chiusa come negativa.", log="sessione_formativa_chiusa_negativa",
                       notifica="sessione chiusa con esito negativo.")
    return _esegui(request, s, lambda: svc.chiudi(a, s), f"Sessione {s.codice} chiusa: livelli aggiornati.",
                   log="sessione_formativa_chiusa", notifica="sessione chiusa, livelli aggiornati.")


def _reparti_linea() -> tuple[dict, list]:
    """Persone in forza per reparto: {reparto_id: [persone]} e l'elenco (id, nome, persone, già tracciate)."""
    from .services.reparto_canonico import build_area_canonica_map

    persone = sorted(rq.in_forza())
    aree = build_area_canonica_map(persone)
    gia = svc.con_linea(persone)
    gruppi: dict[int, dict] = {}
    for pid in persone:
        area = aree.get(pid)
        g = gruppi.setdefault(area.pk if area else 0, {"id": area.pk if area else 0,
                                                       "nome": area.nome if area else "Senza reparto", "persone": []})
        g["persone"].append(pid)
    elenco_ = sorted(gruppi.values(), key=lambda g: (g["id"] == 0, g["nome"].casefold()))
    for g in elenco_:
        g["n"], g["gia"] = len(g["persone"]), sum(1 for p in g["persone"] if p in gia)
    return gruppi, elenco_


@login_required
def linea(request):
    """Linea di partenza: Qualità o HR scelgono un reparto, vedono che cosa nascerebbe e aprono le sessioni."""
    a = rq.attore(request)
    if not a.gestione:
        raise Http404
    gruppi, reparti = _reparti_linea()
    scelto = _int(request.POST.get("reparto") if request.method == "POST" else request.GET.get("reparto"))
    gruppo = gruppi.get(scelto) if scelto is not None else None
    if request.method == "POST":
        if gruppo is None:
            messages.error(request, "Scegli il reparto.")
            return redirect("anagrafica:sessioni_linea")
        try:
            aperte = svc.traccia_linea(a, gruppo["persone"])
        except svc.SessioneNonValida as exc:
            messages.error(request, str(exc))
            return redirect("anagrafica:sessioni_linea")
        log_action(request, "linea_di_partenza_tracciata", MODULE,
                   {"reparto": gruppo["nome"], "sessioni": [s.codice for s in aperte]})
        for s in aperte:
            persona = s.richiesta.legacy_anagrafica_id
            _notifica({_capo(persona)} - {a.legacy_id, None}, f"{s.codice}: linea di partenza da confermare.",
                      reverse("anagrafica:sessione", args=[s.pk]))
        messages.success(request, f"Linea di partenza tracciata per {gruppo['nome']}: {len(aperte)} session"
                                  f"{'e aperta' if len(aperte) == 1 else 'i aperte'}, ora le conferma il responsabile.")
        return redirect(f"{reverse('anagrafica:sessioni_linea')}?reparto={gruppo['id']}")
    anteprima = svc.anteprima_linea(gruppo["persone"]) if gruppo else []
    return render(request, "anagrafica/pages/sessioni_linea.html", {
        "reparti": reparti, "gruppo": gruppo, "anteprima": anteprima,
        "n_nascono": sum(1 for x in anteprima if x["nasce"]),
        "n_competenze": sum(x["competenze"] for x in anteprima if x["nasce"]),
        "n_senza_livello": sum(x["senza_livello"] for x in anteprima if x["nasce"]),
    })


@login_required
@require_POST
def conferma_linea(request, pk: int):
    a, s = _sessione_visibile(request, pk)
    url = reverse("anagrafica:sessione", args=[s.pk])
    if not svc.da_confermare_linea(a, s):
        messages.error(request, "Nessun livello da confermare in questa sessione.")
        return redirect(url)
    fatte, errori = svc.conferma_linea(a, s)
    log_action(request, "linea_di_partenza_confermata", MODULE, {"sessione": s.codice, "righe": fatte}, oggetto=s)
    if fatte:
        messages.success(request, f"{fatte} livell{'o confermato' if fatte == 1 else 'i confermati'} come esperienza pregressa.")
    for e in errori[:5]:
        messages.error(request, e)
    return redirect(url)


@login_required
def scarica(request, pk: int, cosa: str, riga_pk: int | None = None):
    _, s = _sessione_visibile(request, pk)
    if cosa == "firma" and riga_pk:
        f = get_object_or_404(s.partecipanti, pk=riga_pk).firma_file
    elif cosa == "mod040" and riga_pk:
        f = get_object_or_404(Riga, pk=riga_pk, sessione=s).registro_mod040
    else:
        raise Http404
    if not f:
        raise Http404
    return FileResponse(f.open("rb"), as_attachment=True, filename=f.name.rsplit("/", 1)[-1])


@login_required
def pdf(request, pk: int):
    from django.http import HttpResponse

    from .services import sessione_pdf

    _, s = _sessione_visibile(request, pk)
    persona = svc.righe([s])[0]["persona"]
    risposta = HttpResponse(sessione_pdf.build_pdf(s, persona), content_type="application/pdf")
    risposta["Content-Disposition"] = f'inline; filename="{s.codice}.pdf"'
    log_action(request, "sessione_formativa_pdf", MODULE, {"sessione": s.codice}, oggetto=s)
    return risposta


def _riga_persona(legacy_id: int) -> dict:
    from .services import struttura_vista
    from .services.reparto_canonico import build_area_canonica_map

    area = build_area_canonica_map([legacy_id]).get(legacy_id)
    return {"id": legacy_id, "nome": struttura_vista._nomi([legacy_id]).get(legacy_id) or f"#{legacy_id}",
            "area": area.nome if area else "",
            "centro": area.centro_di_costo.nome if area is not None and area.centro_di_costo_id else ""}


@login_required
def storico_pdf(request, legacy_id: int):
    """Storico di formazione e competenze: lo vedono la persona, il suo responsabile, la Qualità e HR."""
    from django.http import HttpResponse

    from .services import persona_semplice, storico_persona_pdf

    a = rq.attore(request)
    if not (a.gestione or legacy_id in a.team or (a.legacy_id and a.legacy_id == legacy_id)):
        raise Http404
    persona = persona_semplice.costruisci(_riga_persona(legacy_id))
    risposta = HttpResponse(storico_persona_pdf.build_pdf(legacy_id, persona), content_type="application/pdf")
    risposta["Content-Disposition"] = f'inline; filename="storico_competenze_{legacy_id}.pdf"'
    log_action(request, "storico_competenze_pdf", MODULE, {"persona": legacy_id})
    return risposta


@login_required
@require_POST
def matricole(request):
    """Numero di partenza e accensione dei contatori: solo chi amministra l'anagrafica."""
    from .models_sessioni import ContatoreMatricola
    from .views import _helpers

    if not _helpers._is_anagrafica_admin(request):
        raise Http404
    a = rq.attore(request)
    cambiati = []
    for c in ContatoreMatricola.objects.select_for_update().all():
        ultimo = _int(request.POST.get(f"ultimo_{c.pk}"))
        cifre = _int(request.POST.get(f"cifre_{c.pk}"))
        attivo = request.POST.get(f"attivo_{c.pk}") == "1"
        prima = (c.ultimo, c.cifre, c.attivo)
        if ultimo is not None and ultimo >= 0:
            c.ultimo = ultimo
        if cifre is not None and 1 <= cifre <= 8:
            c.cifre = cifre
        c.attivo = attivo
        if (c.ultimo, c.cifre, c.attivo) != prima:
            c.aggiornato_da = (a.nome or "")[:160]
            c.save()
            cambiati.append({"prefisso": c.prefisso, "prima": list(prima), "dopo": [c.ultimo, c.cifre, c.attivo]})
    if cambiati:
        log_action(request, "matricole_contatori", MODULE, {"cambiati": cambiati})
        messages.success(request, "Contatori delle matricole salvati.")
    return redirect(f"{reverse('anagrafica:sessioni')}#matricole")
