"""SOC › Persone e accessi › Account e titolari: il Registro identità (``services.identita``).

Lettura per chi vede il Security Center; conferme e cambi di titolare solo per chi configura il SOC.
Ogni scelta resta nell'audit del portale (azione ``soc_identita_titolare``).

Il pannello identità (``identita_pannello``) si apre in un pannello laterale da qualunque pagina del
portale che mostri un account, una persona o una ditta (attributo ``data-preview``).
"""
from __future__ import annotations

import logging

from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import IdentitaAccount
from .permissions import can_view_security_center
from .services import identita as svc
from .services import identita_persone as ip
from .services.configuration import can_manage_security_config

logger = logging.getLogger(__name__)

RIGHE_MAX = 500
STATI_FILTRO = [("", "Tutti gli stati")] + IdentitaAccount.STATI


def _denied(request):
    from security.views import _security_center_denied

    return _security_center_denied(request)


def _audit(request, dettagli, oggetto=None):
    from core.audit import log_action

    try:
        log_action(request, "soc_identita_titolare", "security", dettagli, oggetto=oggetto)
    except Exception:  # noqa: BLE001 - l'audit non blocca la pagina
        logger.exception("Audit del Registro identità non registrato")


def _nome_utente(request) -> str:
    u = request.user
    return (u.get_full_name() or u.get_username() or "")[:150]


def _next(request, default):
    nxt = request.POST.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return default


def _persone_scelta():
    """Persone dell'anagrafica per la scelta del titolare (nome e id), in ordine alfabetico."""
    from core.legacy_models import AnagraficaDipendente

    out = [{"id": p.pk, "nome": f"{(p.cognome or '').strip().title()} {(p.nome or '').strip().title()}".strip() or str(p)}
           for p in AnagraficaDipendente.objects.all().only("id", "nome", "cognome", "aliasusername")]
    return sorted(out, key=lambda p: p["nome"].casefold())


def _fornitori_scelta():
    from anagrafica.models import Fornitore
    from fornitori.models import TecnicoFornitore

    fornitori = list(Fornitore.objects.filter(is_active=True).only("id", "ragione_sociale"))
    tecnici = list(TecnicoFornitore.objects.filter(attivo=True).select_related("fornitore").only("id", "nome", "fornitore__ragione_sociale"))
    return fornitori, tecnici


def _righe_filtrate(request):
    qs = IdentitaAccount.objects.select_related("fornitore", "tecnico")
    tipo = request.GET.get("tipo", "")
    titolare = request.GET.get("titolare", "-")
    stato = request.GET.get("stato", "")
    q = request.GET.get("q", "").strip()[:100]
    presenti = request.GET.get("presenti", "1") != "0"
    if tipo in dict(IdentitaAccount.TIPI):
        qs = qs.filter(tipo=tipo)
    if titolare in dict(IdentitaAccount.TITOLARI):
        qs = qs.filter(titolare=titolare)
    if stato in dict(IdentitaAccount.STATI):
        qs = qs.filter(stato=stato)
    if presenti:
        qs = qs.filter(presente=True)
    if q:
        qs = qs.filter(Q(chiave__icontains=q) | Q(nome__icontains=q) | Q(anagrafica_nome__icontains=q)
                       | Q(fornitore__ragione_sociale__icontains=q) | Q(tecnico__nome__icontains=q))
    filtri = {"tipo": tipo, "titolare": titolare, "stato": stato, "q": q, "presenti": presenti}
    return qs.order_by("tipo", "chiave"), filtri


def identita_account(request):
    if not can_view_security_center(request.user):
        return _denied(request)
    can_manage = can_manage_security_config(request.user)
    if request.method == "POST":
        if not can_manage:
            return _denied(request)
        return _azione(request)
    controllo = request.GET.get("c", "")
    if controllo != "silenziati" and controllo not in {c for c, _l, _t in svc.CONTROLLI}:
        controllo = ""
    if not controllo and request.GET.get("vista", "") != "account":
        return _pagina_persone(request, can_manage)
    if controllo:
        # Dentro un controllo servono le voci: calcolo completo (e in cache per i numeri delle altre pagine).
        silenziati: list = []
        dati = svc.controlli(silenziati=silenziati)
        conti = svc.conteggi_controlli(dati)
        n_silenziati = None
        if controllo == "silenziati":
            return _pagina_silenziati(request, silenziati, conti, can_manage)
        voci = dati[controllo]
        righe = [v["riga"] for v in voci]
        dettagli = {v["riga"].pk: v["dettaglio"] for v in voci}
        filtri, totale = {}, len(righe)
    else:
        stato = ip.stato_controlli()
        conti, n_silenziati = stato["conti"], stato["n_silenziati"]
        qs, filtri = _righe_filtrate(request)
        totale = qs.count()
        righe, dettagli = list(qs[:RIGHE_MAX]), {}
    formato = request.GET.get("formato", "")
    if formato in ("csv", "xlsx", "pdf"):
        from .views_persone import _esporta

        return _esporta(
            request, formato, nome="registro-identita", titolo="Registro identità: account e titolari",
            azione="soc_identita_export", filtri={"controllo": dict((c, lab) for c, lab, _ in svc.CONTROLLI).get(controllo, ""),
                                                  **{k: str(v) for k, v in filtri.items() if v and k != "presenti"}},
            intestazioni=["Sistema", "Account", "Nome", "Titolare", "Tipo di titolare", "Stato", "Motivo", "Ultimo accesso", "Confermato da", "Nota"],
            righe=([r.get_tipo_display(), r.chiave, r.nome, r.titolare_testo, r.get_titolare_display() if r.titolare else "",
                    r.get_stato_display(), dettagli.get(r.pk) or r.motivo,
                    r.ultimo_accesso.strftime("%d/%m/%Y") if r.ultimo_accesso else "", r.confermato_da, r.nota] for r in righe),
        )
    alert_righe = svc.alert_delle_righe(controllo, righe) if controllo else {}
    for r in righe:
        r.dettaglio_controllo = dettagli.get(r.pk, "")
        r.alert = alert_righe.get(r.pk)
    ctx = _ctx_base(request, conti, controllo, can_manage, n_silenziati=n_silenziati)
    ctx.update({
        "vista": "account", "righe": righe, "dettagli": dettagli, "totale": totale, "righe_max": RIGHE_MAX, "filtri": filtri,
        "tipi": IdentitaAccount.TIPI, "titolari": IdentitaAccount.TITOLARI, "stati": STATI_FILTRO,
        "con_alert": controllo in svc.ALERT_CONTROLLI, "per_ditta": controllo in svc.CONTROLLI_PER_DITTA,
        "guida": ip.GUIDA.get(controllo),
    })
    return render(request, "security/persone/identita.html", ctx)


def _pagina_persone(request, can_manage):
    """Vista di partenza: una riga per persona (o ditta, o nome dell'account senza titolare), account sotto."""
    from django.core.paginator import Paginator

    stato = ip.stato_controlli()
    presenti = request.GET.get("presenti", "1") != "0"
    qs = IdentitaAccount.objects.select_related("fornitore", "tecnico")
    if presenti:
        qs = qs.filter(presente=True)
    tutti = ip.gruppi(qs, stato, mfa=ip.mfa_m365())
    filtro = request.GET.get("f", "")
    if not filtro and request.GET.get("titolare", "-") != "-":  # vecchi link «?titolare=…» (es. scheda fornitore)
        filtro = request.GET["titolare"] or "senza"
    filtro = filtro if filtro in dict(ip.FILTRI) else ""
    q = request.GET.get("q", "").strip()[:100]
    visibili = ip.filtra(tutti, filtro=filtro, q=q)
    formato = request.GET.get("formato", "")
    if formato in ("csv", "xlsx", "pdf"):
        from .views_persone import _esporta

        return _esporta(
            request, formato, nome="registro-identita-persone", titolo="Registro identità per persona",
            azione="soc_identita_export", filtri={"filtro": dict(ip.FILTRI).get(filtro, ""), "cerca": q},
            intestazioni=["Titolare", "Tipo", "Fase", "Sistema", "Account", "Semaforo", "Stato dell'account", "Ultimo accesso"],
            righe=([g["nome"], g["tipo_testo"], (g["fase"] or {}).get("testo", ""), s["nome"], a["riga"].nome or a["riga"].chiave,
                    {"pericolo": "rosso", "avviso": "giallo", "ok": "verde"}.get(a["tono"], "grigio"), a["testo"],
                    a["riga"].ultimo_accesso.strftime("%d/%m/%Y") if a["riga"].ultimo_accesso else ""]
                   for g in visibili for s in g["sistemi"] for a in s["account"]),
        )
    pagina = Paginator(visibili, ip.PER_PAGINA).get_page(request.GET.get("p"))
    conti_gruppi = ip.conteggi(tutti)
    resto = request.GET.copy()
    resto.pop("p", None)
    ctx = _ctx_base(request, stato["conti"], "", can_manage, n_silenziati=stato["n_silenziati"])
    ctx.update({
        "vista": "persone", "pagina": pagina, "gruppi": pagina.object_list, "totale": len(visibili), "sistemi": ip.SISTEMI,
        "filtro": filtro, "q": q, "presenti": presenti, "per_pagina": ip.PER_PAGINA, "querystring": resto.urlencode(),
        "filtri_gruppo": [{"code": c, "label": lab, "count": conti_gruppi.get(c, 0), "active": c == filtro} for c, lab in ip.FILTRI],
    })
    return render(request, "security/persone/identita_persone.html", ctx)


def _ctx_base(request, conti, controllo, can_manage, n_silenziati=None) -> dict:
    from .services import letture

    return {
        "controllo": controllo, "can_manage": can_manage,
        "n_silenziati": len(svc.silenzi_attivi()) if n_silenziati is None else n_silenziati,
        "controlli": [{"code": c, "label": lab, "breve": ip.BREVI.get(c, lab), "tono": tono, "count": conti[c], "active": c == controllo}
                      for c, lab, tono in svc.CONTROLLI],
        "giorni_recenti": svc._giorni_recenti(), "giorni_portale": svc._giorni_portale(),
        "lettura": letture.SecurityLetturaLog.objects.filter(codice="identita").exclude(finita_il=None).order_by("-finita_il").first(),
        "in_corso": letture.in_corso("identita"),
    }


def _pagina_silenziati(request, silenziati, conti, can_manage):
    """Le voci con «Non segnalare più»: una per regola, con le voci che oggi coprirebbe."""
    etichette = {c: lab for c, lab, _ in svc.CONTROLLI}
    regole = {}
    for v in silenziati:
        g = regole.setdefault(v["regola"].pk, {"regola": v["regola"], "controllo": etichette.get(v["codice"], v["codice"]), "voci": []})
        g["voci"].append(v)
    for regola in svc.silenzi_attivi().values():
        if regola.pk not in regole:
            codice = (regola.match_payload or {}).get("controllo", "")
            regole[regola.pk] = {"regola": regola, "controllo": etichette.get(codice, codice), "voci": []}
    ctx = _ctx_base(request, conti, "silenziati", can_manage)
    for g in regole.values():
        g["voce"] = g["regola"].name.split(": ", 1)[-1]
    ctx["gruppi"] = sorted(regole.values(), key=lambda g: g["regola"].created_at, reverse=True)
    return render(request, "security/persone/identita_silenziati.html", ctx)


def _azione(request):
    ip.dimentica()
    azione = request.POST.get("azione", "")
    torna = _next(request, reverse("security:identita_account"))
    utente = _nome_utente(request)
    if azione == "aggiorna":
        from .services import letture

        ok, msg = letture.accoda("identita", request.user)
        (messages.success if ok else messages.warning)(request, msg)
        return redirect(torna)
    if azione == "riattiva":
        return _riattiva(request, torna)
    ids = [int(x) for x in request.POST.getlist("righe") if str(x).isdigit()]
    righe = list(IdentitaAccount.objects.filter(pk__in=ids).select_related("fornitore", "tecnico"))
    if not righe:
        messages.warning(request, "Nessun account selezionato.")
        return redirect(torna)
    if azione == "silenzia":
        return _silenzia(request, righe, torna)
    if azione == "conferma":
        n = 0
        for r in righe:
            if r.titolare and not r.manuale and r.stato in (r.STATO_PROPOSTO, r.STATO_ABBINATO):
                svc.conferma_proposta(r, utente)
                _audit(request, {"azione": "conferma", "sistema": r.tipo, "account": r.chiave, "titolare": r.titolare_testo}, oggetto=r)
                n += 1
        messages.success(request, f"Confermat{'o' if n == 1 else 'i'} {n} account." if n else "Nessuna proposta da confermare tra quelli selezionati.")
    elif azione == "senza":
        for r in righe:
            svc.assegna(r, IdentitaAccount.TITOLARE_NESSUNO, utente=utente)
            _audit(request, {"azione": "senza_titolare", "sistema": r.tipo, "account": r.chiave}, oggetto=r)
        messages.success(request, f"{len(righe)} account segnati senza titolare.")
    elif azione == "servizio":
        for r in righe:
            svc.assegna(r, IdentitaAccount.TITOLARE_SERVIZIO, utente=utente)
            _audit(request, {"azione": "servizio", "sistema": r.tipo, "account": r.chiave}, oggetto=r)
        messages.success(request, f"{len(righe)} account segnati come servizio o casella condivisa.")
    elif azione == "riapri":
        for r in righe:
            svc.riapri(r)
            _audit(request, {"azione": "automatico", "sistema": r.tipo, "account": r.chiave}, oggetto=r)
        messages.success(request, "Torneranno alle proposte automatiche alla prossima lettura.")
    elif azione == "assegna":
        errore = _assegna(request, righe, utente)
        if errore:
            messages.error(request, errore)
        else:
            messages.success(request, f"Titolare salvato su {len(righe)} account.")
    elif azione == "nota" and len(righe) == 1:
        r = righe[0]
        r.nota = request.POST.get("nota", "").strip()[:500]
        r.save(update_fields=["nota", "aggiornato_il"])
        _audit(request, {"azione": "nota", "sistema": r.tipo, "account": r.chiave}, oggetto=r)
        messages.success(request, "Nota salvata.")
    else:
        messages.warning(request, "Azione non riconosciuta.")
        return redirect(torna)
    _riallinea(request, utente)
    return redirect(torna)


def _riallinea(request, utente) -> None:
    """Chiude subito gli alert del registro che la scelta a mano ha reso superati (traccia e audit in ``resolve_alert``)."""
    try:
        dati = svc.controlli()
        n = svc.riallinea(f"Sistemato a mano nel Registro identità da {utente or 'utente'}", dati)
        ip.stato_controlli(dati)  # la pagina che segue trova i numeri pronti
    except Exception:  # noqa: BLE001 - la scelta è salvata; gli alert si chiudono comunque alla prossima lettura
        logger.exception("Riallineamento degli alert del Registro identità non riuscito")
        return
    if n:
        messages.info(request, f"{n} alert chius{'o' if n == 1 else 'i'}: il controllo non vale più.")


def _silenzia(request, righe, torna):
    from datetime import datetime, time

    from django.utils import timezone

    codice = request.POST.get("controllo", "")
    motivo = request.POST.get("motivo", "").strip()[:1000]
    if codice not in {c for c, _, _ in svc.CONTROLLI}:
        messages.error(request, "«Non segnalare più» si usa dentro un controllo.")
        return redirect(torna)
    if not motivo:
        messages.error(request, "Scrivi il motivo: resta nella soppressione e nell'audit.")
        return redirect(torna)
    scadenza = None
    raw = request.POST.get("scadenza", "").strip()
    if raw:
        try:
            giorno = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            messages.error(request, "Data di scadenza non valida.")
            return redirect(torna)
        if giorno <= timezone.localdate():
            messages.error(request, "La scadenza deve essere dopo oggi.")
            return redirect(torna)
        scadenza = timezone.make_aware(datetime.combine(giorno, time(23, 59)))
    regole = svc.non_segnalare(codice, righe, motivo, request.user, scadenza)
    for regola in regole:
        _audit(request, {"azione": "non_segnalare", "controllo": codice, "regola_id": regola.pk, "regola": regola.name,
                         "motivo": motivo, "scadenza": raw or "nessuna"}, oggetto=regola)
    n = len(regole)
    messages.success(request, f"{n} voc{'e' if n == 1 else 'i'} non più segnalat{'a' if n == 1 else 'e'}"
                     + (f" fino al {scadenza:%d/%m/%Y}" if scadenza else "") + ": le trovi in «Non segnalati»." if n
                     else "Le voci scelte erano già non segnalate.")
    return redirect(torna)


def _riattiva(request, torna):
    from .models import SecurityAlertSuppressionRule
    from .services.learned_suppression import revoke_rule

    motivo = request.POST.get("motivo", "").strip()[:500]
    ids = [int(x) for x in request.POST.getlist("regole") if str(x).isdigit()]
    if not ids:
        messages.warning(request, "Nessuna voce selezionata.")
        return redirect(torna)
    if not motivo:
        messages.error(request, "Scrivi il motivo della riattivazione.")
        return redirect(torna)
    utente = request.user.get_username()
    fatte = 0
    for regola in SecurityAlertSuppressionRule.objects.filter(pk__in=ids, event_type=svc.EVENT_TYPE):
        if revoke_rule(regola, user=request.user, reason=f"Riattivata da {utente} nel Registro identità: {motivo}"):
            _audit(request, {"azione": "riattiva_segnalazione", "regola_id": regola.pk, "regola": regola.name, "motivo": motivo}, oggetto=regola)
            fatte += 1
    messages.success(request, f"{fatte} voc{'e' if fatte == 1 else 'i'} di nuovo segnalat{'a' if fatte == 1 else 'e'}: "
                     "se il problema c'è ancora, l'alert torna alla prossima lettura." if fatte else "Niente da riattivare.")
    return redirect(torna)


def _assegna(request, righe, utente) -> str:
    from anagrafica.models import Fornitore
    from fornitori.models import TecnicoFornitore

    titolare = request.POST.get("titolare", "")
    if titolare == IdentitaAccount.TITOLARE_PERSONA:
        raw = request.POST.get("anagrafica_id", "")
        if not str(raw).isdigit():
            return "Scegli la persona dell'anagrafica."
        for r in righe:
            svc.assegna(r, titolare, anagrafica_id=int(raw), utente=utente)
            _audit(request, {"azione": "assegna", "sistema": r.tipo, "account": r.chiave, "titolare": r.titolare_testo}, oggetto=r)
        return ""
    if titolare == IdentitaAccount.TITOLARE_FORNITORE:
        tecnico = TecnicoFornitore.objects.filter(pk=request.POST.get("tecnico_id") or 0).select_related("fornitore").first() \
            if str(request.POST.get("tecnico_id", "")).isdigit() else None
        fornitore = tecnico.fornitore if tecnico else (
            Fornitore.objects.filter(pk=request.POST.get("fornitore_id")).first() if str(request.POST.get("fornitore_id", "")).isdigit() else None)
        if fornitore is None:
            return "Scegli il fornitore (o il suo tecnico)."
        for r in righe:
            svc.assegna(r, titolare, fornitore=fornitore, tecnico=tecnico, utente=utente)
            _audit(request, {"azione": "assegna", "sistema": r.tipo, "account": r.chiave, "titolare": r.titolare_testo}, oggetto=r)
        return ""
    if titolare in (IdentitaAccount.TITOLARE_SERVIZIO, IdentitaAccount.TITOLARE_NESSUNO):
        for r in righe:
            svc.assegna(r, titolare, utente=utente)
            _audit(request, {"azione": "assegna", "sistema": r.tipo, "account": r.chiave, "titolare": r.get_titolare_display()}, oggetto=r)
        return ""
    return "Scegli il tipo di titolare."


# --- Pannello identità ------------------------------------------------------------------------------

def identita_pannello(request):
    """Pannello laterale: un account (``?riga=`` o ``?tipo=&nome=``), una persona (``?anagrafica=``) o una
    ditta (``?fornitore=``) con tutti gli account collegati e i link alle schede."""
    if not can_view_security_center(request.user):
        return _denied(request)
    riga = None
    if str(request.GET.get("riga", "")).isdigit():
        riga = IdentitaAccount.objects.select_related("fornitore", "tecnico").filter(pk=request.GET["riga"]).first()
    elif request.GET.get("nome"):
        tipo = request.GET.get("tipo", "")
        riga = svc.titolare_di(tipo, request.GET["nome"]) if tipo in dict(IdentitaAccount.TIPI) else svc.titolare_da_nome(request.GET["nome"])
    anagrafica_id = int(request.GET["anagrafica"]) if str(request.GET.get("anagrafica", "")).isdigit() else None
    fornitore_id = int(request.GET["fornitore"]) if str(request.GET.get("fornitore", "")).isdigit() else None
    if riga is not None and riga.titolare == IdentitaAccount.TITOLARE_PERSONA:
        anagrafica_id = anagrafica_id or riga.anagrafica_id
    if riga is not None and riga.titolare == IdentitaAccount.TITOLARE_FORNITORE:
        fornitore_id = fornitore_id or riga.fornitore_id
    ctx = {"riga": riga, "nome_cercato": request.GET.get("nome", ""), "can_manage": can_manage_security_config(request.user)}
    if anagrafica_id:
        ctx.update(_pannello_persona(anagrafica_id))
    elif fornitore_id:
        ctx.update(_pannello_fornitore(fornitore_id))
    if ctx["can_manage"] and riga is not None:
        ctx["persone"] = _persone_scelta()
        ctx["fornitori"], ctx["tecnici"] = _fornitori_scelta()
        ctx["titolari"] = IdentitaAccount.TITOLARI
    return render(request, "security/persone/_identita_pannello.html", ctx)


def _pannello_persona(anagrafica_id: int) -> dict:
    """Persona: fase e semaforo di ogni sistema con le regole della scheda dipendente («Account e accessi»)."""
    from anagrafica.models import DipendenteAnagraficaAziendale
    from anagrafica.services import account_accessi
    from core.legacy_models import AnagraficaDipendente

    from .models import UtenteM365

    p = AnagraficaDipendente.objects.filter(pk=anagrafica_id).first()
    az = DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=anagrafica_id).only("data_cessazione").first()
    account = svc.account_di_persona(anagrafica_id)
    portale = next((a for a in account if a.tipo == IdentitaAccount.TIPO_PORTALE), None)
    quadro = None
    try:
        quadro = account_accessi.quadro(
            anagrafica_id, vede_soc=True, vede_portale=True,
            portale={"trovato": portale.presente, "attivo": bool(portale.abilitato), "login": portale.nome or portale.chiave,
                     "id": portale.chiave} if portale else None)
        url_portale = reverse("security:identita_pannello") + f"?riga={portale.pk}" if portale else ""
        for s in quadro["sistemi"]:
            for a in s["account"]:
                if a["url"] == "#account-portale":
                    a["url"] = url_portale
        for d in quadro["da_fare"]:
            if d["url"] == "#account-portale":
                d["url"] = reverse("anagrafica:dipendente_detail", args=[anagrafica_id]) + "#account-portale"
    except Exception:  # noqa: BLE001 - il pannello resta utile anche senza il quadro
        logger.exception("Quadro account e accessi non calcolato per il pannello identità")
    return {"persona": p, "persona_id": anagrafica_id, "persona_id_str": str(anagrafica_id), "cessato_il": getattr(az, "data_cessazione", None),
            "account": account, "quadro": quadro,
            "da_confermare": [a.pk for a in account if a.stato in (a.STATO_PROPOSTO,) and a.titolare and not a.manuale],
            "utente_m365": UtenteM365.objects.filter(anagrafica_id=anagrafica_id).order_by("-presente", "-abilitato").first()}


def _pannello_fornitore(fornitore_id: int) -> dict:
    from anagrafica.models import Fornitore

    f = Fornitore.objects.filter(pk=fornitore_id).first()
    if f is None:
        return {}
    return {"fornitore": f, "fornitore_id_str": str(f.pk), "account": svc.account_di_fornitore(f.pk),
            "contratto": svc.contratto_fornitore(f)}


def identita_accessi(request):
    """Frammento «Accessi» (VPN e Registro accessi) di una persona (``?anagrafica=``) o di una ditta
    (``?fornitore=``): lo caricano il pannello identità e la scheda fornitore. Senza permesso: 403."""
    from .permissions import can_view_registro_accessi
    from .services import identita_accessi

    if not can_view_security_center(request.user):
        return HttpResponse("Permesso negato", status=403)
    anagrafica_id = int(request.GET["anagrafica"]) if str(request.GET.get("anagrafica", "")).isdigit() else None
    fornitore_id = int(request.GET["fornitore"]) if str(request.GET.get("fornitore", "")).isdigit() else None
    if anagrafica_id:
        righe, chi, scheda = svc.account_di_persona(anagrafica_id), f"anagrafica {anagrafica_id}", "identita_persona"
    elif fornitore_id:
        righe, chi, scheda = svc.account_di_fornitore(fornitore_id), f"fornitore {fornitore_id}", "identita_fornitore"
    else:
        return HttpResponse("Indica la persona o il fornitore", status=400)
    vede_registro = can_view_registro_accessi(request)
    dati = identita_accessi.accessi(righe, vede_registro=vede_registro)
    if dati["registro"] is not None:
        from registro_log import schede

        schede.registra_consultazione(request, scheda, chi)
    return render(request, "security/persone/_identita_accessi.html", {"a": dati})


def identita_riga(request, pk):
    """Link diretto a una riga: apre la pagina filtrata sull'account."""
    if not can_view_security_center(request.user):
        return _denied(request)
    r = get_object_or_404(IdentitaAccount, pk=pk)
    return redirect(f"{reverse('security:identita_account')}?vista=account&q={r.chiave}&tipo={r.tipo}&presenti=0")


@require_POST
def identita_pannello_salva(request):
    """Salvataggio dal pannello laterale (form ``data-drawer-form``): risponde con il pannello aggiornato."""
    if not can_manage_security_config(request.user):
        return HttpResponse("Permesso negato", status=403)
    pk = request.POST.get("righe", "")
    r = IdentitaAccount.objects.filter(pk=pk).select_related("fornitore", "tecnico").first() if str(pk).isdigit() else None
    if r is None:
        return HttpResponse("Account non trovato", status=404)
    azione = request.POST.get("azione", "")
    utente = _nome_utente(request)
    errore = ""
    ip.dimentica()
    if azione == "conferma":
        svc.conferma_proposta(r, utente)
        _audit(request, {"azione": "conferma", "sistema": r.tipo, "account": r.chiave, "titolare": r.titolare_testo}, oggetto=r)
    elif azione == "riapri":
        svc.riapri(r)
        _audit(request, {"azione": "automatico", "sistema": r.tipo, "account": r.chiave}, oggetto=r)
    elif azione == "assegna":
        errore = _assegna(request, [r], utente)
    if not errore and azione in ("conferma", "riapri", "assegna"):
        try:
            dati = svc.controlli()
            svc.riallinea(f"Sistemato a mano nel Registro identità da {utente or 'utente'}", dati)
            ip.stato_controlli(dati)
        except Exception:  # noqa: BLE001 - si riallinea alla prossima lettura
            logger.exception("Riallineamento degli alert del Registro identità non riuscito")
    request.GET = request.GET.copy()
    request.GET["riga"] = str(r.pk)
    resp = identita_pannello(request)
    if errore:
        resp.content = (f'<p class="sec-callout sec-callout-warning sec-small" role="alert">{errore}</p>').encode() + resp.content
    return resp
