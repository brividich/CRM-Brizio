"""Pagina e API del chiosco (``/chiosco/``): senza login, solo dalle postazioni ammesse.

Prefisso in ``MIDDLEWARE_EXEMPT_PREFIXES``, view in ``PUBLIC_VIEWS``. A proteggere è l'elenco
``CHIOSCO_ALLOWED_IPS`` (IP o reti del PC della reception): vuoto = chiosco chiuso. MAI pubblicare
su Entra Application Proxy. Logica e motivazioni in ``fornitori/chiosco.py``.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import re

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from core.net import client_ip
from core.public_headers import risposta_pubblica_con_form

from . import chiosco

logger = logging.getLogger(__name__)

MAX_CAMPO = 200
NON_DISPONIBILE = "Il sistema di registrazione non risponde. Rivolgiti alla reception."
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def postazione_ammessa(request) -> bool:
    """Stessa regola delle altre superfici a IP: ``client_ip`` e voci IP o CIDR. Vuoto = nessuno."""
    ip = client_ip(request)
    if not ip:
        return False
    try:
        indirizzo = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for voce in getattr(settings, "CHIOSCO_ALLOWED_IPS", []) or []:
        voce = str(voce).strip()
        if not voce:
            continue
        try:
            if "/" in voce:
                if indirizzo in ipaddress.ip_network(voce, strict=False):
                    return True
            elif indirizzo == ipaddress.ip_address(voce):
                return True
        except ValueError:
            logger.warning("CHIOSCO_ALLOWED_IPS: voce non valida %r", voce)
    return False


@require_GET
@risposta_pubblica_con_form
def pagina(request):
    if not postazione_ammessa(request):
        logger.warning("Chiosco: postazione non ammessa %s", client_ip(request))
        return render(request, "fornitori/chiosco/non_ammesso.html", status=403)
    referenti, disponibile = [], chiosco.configurato()
    # Nella pagina solo id, nome e reparto: l'email del referente resta sul server.
    if disponibile:
        try:
            referenti = _per_la_pagina(chiosco.referenti_al_chiosco())
        except chiosco.ChioscoNonDisponibile:
            disponibile = False
    versione = chiosco.logo_versione() if chiosco.logo_percorso() else ""
    return render(request, "fornitori/chiosco/chiosco.html", {
        "logo_versione": versione,
        "referenti": referenti,
        "categorie": chiosco.categorie(),
        "disponibile": disponibile,
    })


def _per_la_pagina(elenco: list[dict]) -> list[dict]:
    """Nella pagina solo id, nome, reparto e versione della foto: l'email del referente resta sul server."""
    return [{"id": r["id"], "nome": r["nome"], "reparto": r["reparto"], "foto": r.get("foto") or ""} for r in elenco]


def _referenti(_dati: dict) -> JsonResponse:
    """Elenco aggiornato dei referenti presenti: il totem lo richiede a ogni «Chi vieni a trovare?»."""
    return JsonResponse({"success": True, "referenti": _per_la_pagina(chiosco.referenti_al_chiosco())})


@require_GET
def logo(request):
    """Il logo caricato in Reception → Impostazioni, solo per le postazioni ammesse."""
    from django.core.files.storage import default_storage
    from django.http import FileResponse, Http404

    if not postazione_ammessa(request):
        raise Http404
    percorso = chiosco.logo_percorso()
    estensione = ("." + percorso.rsplit(".", 1)[-1].lower()) if "." in percorso else ""
    if not percorso or estensione not in chiosco.LOGO_ESTENSIONI or not default_storage.exists(percorso):
        raise Http404
    risposta = FileResponse(default_storage.open(percorso, "rb"), content_type=chiosco.LOGO_ESTENSIONI[estensione])
    risposta["Cache-Control"] = "private, max-age=86400"
    risposta["X-Content-Type-Options"] = "nosniff"
    return risposta


@require_GET
def foto_referente(request, pk: int):
    """Miniatura della foto dell'anagrafica di un referente attivo, solo per le postazioni ammesse.

    Solo con la reception nell'HUB (il referente è collegato al dipendente). Nessun altro dato:
    la pagina conosce già nome e reparto.
    """
    from django.http import Http404, HttpResponse

    if not postazione_ammessa(request) or not chiosco.nativa():
        raise Http404
    from anagrafica.models import DipendenteAnagraficaCivile
    from anagrafica.views.dipendenti import _miniatura_foto
    from reception.models import Referente

    ref = Referente.objects.filter(pk=pk, attivo=True, dipendente_id__isnull=False).first()
    civile = ref and DipendenteAnagraficaCivile.objects.filter(legacy_anagrafica_id=ref.dipendente_id).exclude(foto="").first()
    dati = _miniatura_foto(civile.foto) if civile else None
    if not dati:
        raise Http404
    risposta = HttpResponse(dati, content_type="image/jpeg")
    risposta["Cache-Control"] = "private, max-age=86400"
    risposta["X-Content-Type-Options"] = "nosniff"
    return risposta


def _testo(dati: dict, chiave: str) -> str:
    return str(dati.get(chiave) or "").strip()[:MAX_CAMPO]


def _intero(dati: dict, chiave: str) -> int | None:
    valore = str(dati.get(chiave) or "").strip()
    return int(valore) if valore.isdigit() else None


def _errore(testo: str, status: int = 200, **altro) -> JsonResponse:
    return JsonResponse({"success": False, "error": testo, **altro}, status=status)


def _ditta_non_in_regola(azienda: str, ditta_id: int | None = None) -> bool:
    """Interruttore in Reception → Impostazioni, spento di default. Non deve mai fermare un ingresso."""
    from core.models import SiteConfig

    if not azienda or SiteConfig.get("chiosco_avviso_requisiti", "0") != "1":
        return False
    try:
        from .guestportal import Accesso
        from .requisiti import ESITO_NON_IN_REGOLA, abbina_fornitori, stati_per_fornitori

        accesso = Accesso(0, "", "", "", azienda, "", "", "", None, None, ditta_gp_id=ditta_id)
        abbina_fornitori([accesso])
        if not accesso.fornitore_id:
            return False
        stato = stati_per_fornitori([accesso.fornitore_id]).get(accesso.fornitore_id)
        return bool(stato and stato.esito == ESITO_NON_IN_REGOLA)
    except Exception:  # noqa: BLE001
        logger.exception("Chiosco: controllo dei requisiti della ditta fallito")
        return False


def _esito_ingresso(stato: int, esito: dict, azienda: str = "", ditta_id: int | None = None,
                    extra: dict | None = None) -> JsonResponse:
    """Esito di un check-in: solo i dati per lo schermo. Gli errori tecnici del GuestPortal
    e il nome di chi usa già un'email non arrivano al visitatore."""
    if esito.get("success"):
        risposta = {"success": True, "badge_number": esito.get("badge_number"),
                    "guest_name": esito.get("guest_name"), "host_employee": esito.get("host_employee")}
        if _ditta_non_in_regola(azienda, ditta_id):
            risposta["passa_reception"] = True
        if esito.get("companions") and esito.get("group_key"):
            # Invito multiplo: «Sei insieme a…?». Solo nome e azienda degli altri, la chiave è firmata e a scadenza.
            risposta["compagni"] = [{"id": c.get("id"), "nome": c.get("nome") or "", "azienda": c.get("azienda") or ""}
                                    for c in esito["companions"]]
            risposta["gruppo_chiave"] = esito["group_key"]
        return JsonResponse({**risposta, **(extra or {})})
    if esito.get("already_in"):
        return _errore("Sei già registrato come presente in azienda.", already_in=True)
    if esito.get("no_badges"):
        return _errore("Nessun cartellino disponibile.", no_badges=True)
    if esito.get("email_conflict"):
        return _errore("Questa email è già associata a un'altra persona: usane una diversa o lasciala vuota.")
    if stato == 422 or stato == 200:
        return _errore("Controlla i dati inseriti e riprova." if stato == 422 else (esito.get("error") or NON_DISPONIBILE))
    logger.warning("Chiosco: check-in non riuscito, HTTP %s", stato)
    return _errore(NON_DISPONIBILE)


def _ospite(dati: dict) -> JsonResponse:
    email = _testo(dati, "email").lower()
    if not _EMAIL.match(email):
        return JsonResponse({"found": False})
    _stato, esito = chiosco.chiama("guest_lookup", {"email": email})
    if not esito.get("found"):
        return JsonResponse({"found": False})
    ospite = esito.get("guest") or {}
    return JsonResponse({"found": True, "guest": {
        "first_name": ospite.get("FirstName") or "", "last_name": ospite.get("LastName") or "",
        "email": ospite.get("Email") or "", "phone": ospite.get("Phone") or "", "company": ospite.get("Company") or "",
    }})


def _suggerisci(dati: dict) -> JsonResponse:
    """Cognomi (o nomi di chi ha quel cognome) già presenti, dalla terza lettera. Solo i nomi, mai altro."""
    return JsonResponse({"success": True, "voci": chiosco.suggerisci(_testo(dati, "campo"), _testo(dati, "testo"),
                                                                     _testo(dati, "cognome"))})


def _riconosci(dati: dict) -> JsonResponse:
    """Nome e cognome esatti: chi è già venuto con quel nome, mostrato solo con la sua azienda."""
    return JsonResponse({"success": True, "trovati": chiosco.riconosci(_testo(dati, "nome"), _testo(dati, "cognome"))})


def _ingresso_ospite(dati: dict, ip: str) -> JsonResponse:
    """Chi torna: sceglie sé stesso dai risultati, il server rilegge i dati dalla chiave firmata."""
    ospite = chiosco.ospite_da_chiave(str(dati.get("ospite") or "")[:2000])
    if ospite is None:
        return _errore("Non ti ritrovo più: tocca «Ricomincia» oppure scegli «Prima visita».")
    return _ingresso({**dati, "first_name": ospite["nome"], "last_name": ospite["cognome"], "email": ospite["email"],
                      "phone": ospite["telefono"], "company": ospite["azienda"]}, ip,
                    ospite_hub=ospite["id"] if ospite["origine"] == "hub" else None)


def _cartellini(_dati: dict) -> JsonResponse:
    numeri = chiosco.cartellini_in_uso()
    if numeri is None:
        return JsonResponse({"success": False})
    return JsonResponse({"success": True, "cartellini": numeri})


def _consenso(dati: dict, ricordata) -> bool | None:
    """True = spuntata adesso; False = non spuntata ma già accettata (versione in vigore); None = manca."""
    if dati.get("gdpr_consent") is True:
        return True
    return False if ricordata() else None


def _ingresso(dati: dict, ip: str, ospite_hub: int | None = None) -> JsonResponse:
    consenso = _consenso(dati, lambda: chiosco.privacy_ricordata_ospite(ospite_hub))
    if consenso is None:
        return _errore("Per continuare conferma di aver letto l'informativa.")
    host = chiosco.referente(_intero(dati, "referente_id"))
    motivo = _testo(dati, "motivo")
    if host is None:
        return _errore("Scegli il dipendente che vieni a trovare.")
    if motivo not in {c["nome"] for c in chiosco.categorie()}:
        return _errore("Scegli il motivo della visita.")
    nome, cognome = _testo(dati, "first_name"), _testo(dati, "last_name")
    if not nome or not cognome:
        return _errore("Nome e cognome sono obbligatori.")
    email = _testo(dati, "email").lower()
    if email and not _EMAIL.match(email):
        return _errore("L'indirizzo email non è valido.")
    richiesta = {
        "first_name": nome, "last_name": cognome, "email": email, "phone": _testo(dati, "phone"),
        "company": _testo(dati, "company"), "host_employee": host["nome"], "host_email": host["email"],
        "purpose": motivo, "gdpr_consent": consenso,
    }
    if ospite_hub:
        # Dopo il passaggio chi torna si riaggancia al suo ospite anche senza email: niente doppioni.
        # Arriva solo dalla chiave firmata, mai dal browser.
        richiesta["guest_id"] = int(ospite_hub)
    stato, esito = chiosco.chiama("checkin_submit", richiesta, ip=ip)
    return _esito_ingresso(stato, esito, azienda=_testo(dati, "company"))


def _ingresso_fornitore(dati: dict, ip: str) -> JsonResponse:
    # Anche il fornitore accreditato legge l'informativa: il GuestPortal registra comunque ConsentGDPR=1.
    azienda_id, nominativo_id = _intero(dati, "azienda_id"), _intero(dati, "nominativo_id")
    if dati.get("fornitore"):
        # Riconosciuto da nome e cognome: ditta e nominativo vengono dalla chiave firmata.
        dalla_chiave = chiosco.fornitore_da_chiave(str(dati["fornitore"])[:2000])
        if dalla_chiave is None:
            return _errore("Non ti ritrovo più: tocca «Ricomincia».")
        azienda_id, nominativo_id = dalla_chiave
    # Già accettata: vale solo per chi è stato riconosciuto (chiave firmata), mai per una scelta da elenco.
    consenso = _consenso(dati, lambda: bool(dati.get("fornitore")) and chiosco.privacy_ricordata_fornitore(azienda_id, nominativo_id))
    if consenso is None:
        return _errore("Per continuare conferma di aver letto l'informativa.")
    azienda = next((a for a in chiosco.aziende() if a["id"] == azienda_id), None)
    if azienda is None:
        return _errore("Scegli l'azienda.")
    persona = next((c for c in chiosco.nominativi(azienda["id"]) if c["id"] == nominativo_id), None)
    if persona is None:
        return _errore("Scegli il nominativo.")
    host = chiosco.referente(_intero(dati, "referente_id"))
    if host is None:
        return _errore("Scegli il referente interno.")
    return _check_in_fornitore(azienda, persona, host, consenso, ip)


def _check_in_fornitore(azienda: dict, persona: dict, host: dict, consenso: bool, ip: str,
                        extra: dict | None = None) -> JsonResponse:
    stato, esito = chiosco.chiama("supplier_checkin", {
        "supplier_id": azienda["id"], "contact_id": persona["id"], "company_name": azienda["nome"],
        "first_name": persona["nome"], "last_name": persona["cognome"],
        "host_employee": host["nome"], "host_email": host["email"], "gdpr_consent": consenso,
    }, ip=ip)
    return _esito_ingresso(stato, esito, azienda=azienda["nome"], ditta_id=azienda["id"], extra=extra)


def _registrato_ditte(_dati: dict) -> JsonResponse:
    """«Sono già stato qui»: le ditte accreditate, quelle che entrano più spesso in testa."""
    return JsonResponse({"success": True, "ditte": chiosco.ditte_registrate()})


def _registrato_tecnici(dati: dict) -> JsonResponse:
    azienda_id = _intero(dati, "azienda_id")
    if azienda_id is None or not any(d["id"] == azienda_id for d in chiosco.ditte_registrate()):
        return _errore("Scegli la ditta.")
    return JsonResponse({"success": True, "tecnici": chiosco.tecnici_registrati(azienda_id)})


def _ingresso_registrato(dati: dict, ip: str) -> JsonResponse:
    """Tecnico di una ditta accreditata («Sono già stato qui»): niente referente né motivo da scegliere, l'avviso va all'email
    della ditta o a quella di Reception → Impostazioni. Informativa: come per chi è riconosciuto,
    non si rilegge se il tecnico ha già accettato la versione in vigore (decide il server)."""
    azienda_id, nominativo_id = _intero(dati, "azienda_id"), _intero(dati, "nominativo_id")
    azienda = next((d for d in chiosco.ditte_registrate() if d["id"] == azienda_id), None)
    if azienda is None:
        return _errore("Scegli la ditta.")
    persona = next((c for c in chiosco.nominativi(azienda["id"]) if c["id"] == nominativo_id), None)
    if persona is None:
        return _errore("Scegli il tuo nome.")
    consenso = _consenso(dati, lambda: chiosco.privacy_ricordata_fornitore(azienda_id, nominativo_id))
    if consenso is None:
        return _errore("Per continuare conferma di aver letto l'informativa.")
    host = chiosco.referente_registrato(azienda_id)
    # Senza email nessuno riceve l'avviso: lo schermo manda in reception invece di dire «è stato avvisato».
    return _check_in_fornitore(azienda, persona, host, consenso, ip, extra={"avvisato": bool(host["email"])})


def _cerca_uscita(dati: dict) -> JsonResponse:
    badge, codice = _testo(dati, "badge"), _testo(dati, "code").upper()
    if badge:
        richiesta = {"badge": badge.zfill(2)}
    elif len(codice) == 8:
        richiesta = {"code": codice}
    else:
        return _errore("Inserisci il numero del cartellino.")
    _stato, esito = chiosco.chiama("checkout_lookup", richiesta)
    visite = esito.get("visits") or []
    if not esito.get("success") or not visite:
        return _errore("Nessun check-in attivo trovato.")
    return JsonResponse({"success": True, "visits": [
        {**{k: v.get(k) for k in ("visit_id", "badge_number", "guest_name", "checkin_time")},
         "compagni": [{k: c.get(k) for k in ("visit_id", "badge_number", "guest_name")} for c in v.get("companions") or []]}
        for v in visite
    ]})


def _uscita(dati: dict) -> JsonResponse:
    visita, badge = _intero(dati, "visit_id"), _testo(dati, "badge")
    if not visita or not badge:
        return _errore("Dati mancanti.")
    richiesta = {"visit_id": visita, "badge": badge}
    compagni = [int(i) for i in dati.get("compagni") or [] if str(i).isdigit()] if isinstance(dati.get("compagni"), list) else []
    if compagni:
        richiesta["companions"] = compagni[:20]
    _stato, esito = chiosco.chiama("checkout_submit", richiesta)
    if not esito.get("success"):
        return _errore("Check-out non riuscito: la visita è già conclusa o il cartellino non corrisponde.")
    return JsonResponse({"success": True, "duration": esito.get("duration") or "", "usciti": [
        {"nome": u.get("guest_name") or "", "cartellino": u.get("badge_number") or ""} for u in esito.get("companions_out") or []
    ]})


def _prereg_cerca(dati: dict) -> JsonResponse:
    codice = _testo(dati, "code").upper()
    if len(codice) != 8:
        return _errore("Il codice deve avere 8 caratteri.")
    _stato, esito = chiosco.chiama("prereg_lookup", {"code": codice})
    if not esito.get("success"):
        return _errore("Codice non valido, scaduto o già utilizzato.")
    p = esito.get("prereg") or {}
    return JsonResponse({"success": True, "prereg": {
        "guest_name": p.get("guest_name") or "", "guest_company": p.get("guest_company") or "",
        "host_employee": p.get("host_employee") or "", "purpose": p.get("purpose") or "",
        "privacy_ok": bool(p.get("privacy_ok")),
    }})


def _prereg_entra(dati: dict, ip: str) -> JsonResponse:
    codice = _testo(dati, "code").upper()
    if len(codice) != 8:
        return _errore("Il codice deve avere 8 caratteri.")
    consenso = _consenso(dati, lambda: chiosco.privacy_ricordata_codice(codice))
    if consenso is None:
        return _errore("Per continuare conferma di aver letto l'informativa.")
    stato, esito = chiosco.chiama("prereg_checkin", {"code": codice, "gdpr_consent": consenso}, ip=ip)
    if not esito.get("success") and stato == 200:
        return _errore("Codice non valido, scaduto o già utilizzato.")
    return _esito_ingresso(stato, esito)


def _gruppo_entra(dati: dict, ip: str) -> JsonResponse:
    """Invito multiplo: chi è appena entrato conferma gli altri spuntati (e accetta l'informativa per loro)."""
    if not chiosco.nativa():
        return _errore("Rivolgiti alla reception.")
    ids = [int(i) for i in dati.get("ids") or [] if str(i).isdigit()] if isinstance(dati.get("ids"), list) else []
    if not ids:
        return _errore("Spunta chi è con te.")
    _stato, esito = chiosco.chiama("group_checkin", {"group_key": str(dati.get("chiave") or "")[:500], "ids": ids[:20]}, ip=ip)
    if not esito.get("success"):
        return _errore("Tempo scaduto: gli altri entrano con il loro codice o dalla reception.")
    return JsonResponse({"success": True, "entrati": [
        {"nome": e.get("guest_name") or "", "cartellino": e.get("badge_number") or "",
         "senza_cartellino": bool(e.get("no_badge")), "gia_dentro": bool(e.get("already_in"))}
        for e in esito.get("entered") or []
    ]})


def _aziende(_dati: dict) -> JsonResponse:
    return JsonResponse({"success": True, "aziende": chiosco.aziende()})


def _nominativi(dati: dict) -> JsonResponse:
    azienda_id = _intero(dati, "azienda_id")
    if azienda_id is None:
        return _errore("Scegli l'azienda.")
    return JsonResponse({"success": True, "nominativi": chiosco.nominativi(azienda_id)})


AZIONI = {
    "referenti": _referenti,
    "riconosci": _riconosci,
    "suggerisci": _suggerisci,
    "ingresso-ospite": _ingresso_ospite,
    "cartellini": _cartellini,
    "ospite": _ospite,
    "ingresso": _ingresso,
    "aziende": _aziende,
    "nominativi": _nominativi,
    "ingresso-fornitore": _ingresso_fornitore,
    "registrato-ditte": _registrato_ditte,
    "registrato-tecnici": _registrato_tecnici,
    "ingresso-registrato": _ingresso_registrato,
    "cerca-uscita": _cerca_uscita,
    "uscita": _uscita,
    "prereg-cerca": _prereg_cerca,
    "prereg-entra": _prereg_entra,
    "gruppo-entra": _gruppo_entra,
}


CON_IP = {_ingresso, _ingresso_ospite, _ingresso_fornitore, _ingresso_registrato, _prereg_entra, _gruppo_entra}


@require_POST
@risposta_pubblica_con_form
def api(request, azione):
    if not postazione_ammessa(request):
        return _errore("Postazione non abilitata.", status=403)
    gestore = AZIONI.get(azione)
    if gestore is None:
        return _errore("Azione non valida.", status=404)
    try:
        dati = json.loads(request.body or b"{}")
    except ValueError:
        return _errore("Dati non validi.", status=400)
    if not isinstance(dati, dict):
        return _errore("Dati non validi.", status=400)
    try:
        if gestore in CON_IP:
            return gestore(dati, client_ip(request) or "")
        return gestore(dati)
    except chiosco.ChioscoNonDisponibile:
        return _errore(NON_DISPONIBILE, status=503)
