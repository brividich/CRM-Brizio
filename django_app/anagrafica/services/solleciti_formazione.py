"""Solleciti sui corsi da completare: HR → capo e capo → il suo team.

Si sollecitano corsi scaduti, mai fatti e in scadenza entro 30 giorni. Ogni capo riceve un solo
messaggio con tutte le sue persone; il capo è il responsabile effettivo (la regola di «Il mio team»).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from ..models_solleciti import SollecitoFormazione

logger = logging.getLogger(__name__)

STATI = ("SCADUTO", "MAI_FREQUENTATO", "IN_SCADENZA_30")
GIORNI_RECENTE = 7  # sotto questa soglia il capo parte senza spunta: è già stato sollecitato
MINUTI_DOPPIO_CLIC = 10
TONI = {"SCADUTO": "danger", "MAI_FREQUENTATO": "warning", "IN_SCADENZA_30": "warning"}


def _quando(riga: dict) -> str:
    data = riga["data_scadenza"]
    if riga["stato"] == "SCADUTO":
        return f"scaduto il {data:%d-%m-%Y}" if data else "scaduto"
    if riga["stato"] == "MAI_FREQUENTATO":
        return f"da fare entro il {data:%d-%m-%Y}" if data else "mai fatto"
    return f"scade il {data:%d-%m-%Y}" if data else "in scadenza"


def per_persona(righe: list[dict]) -> list[dict]:
    """Le righe della Copertura da sollecitare, raggruppate per persona."""
    persone: dict[int, dict] = {}
    for r in righe:
        if r["stato"] not in STATI:
            continue
        p = persone.setdefault(r["legacy_id"], {"id": r["legacy_id"], "nome": r["nome"], "reparto": r["reparto"],
                                                "corsi": []})
        p["corsi"].append({"id": r["corso"].pk, "titolo": r["corso"].titolo, "stato": r["stato"],
                           "tono": TONI[r["stato"]], "quando": _quando(r)})
    return sorted(persone.values(), key=lambda p: p["nome"].casefold())


def _voci(persone: list[dict]) -> list[list[int]]:
    return [[p["id"], c["id"]] for p in persone for c in p["corsi"]]


def _testo_corsi(persona: dict) -> str:
    return "; ".join(f"{c['titolo']} ({c['quando']})" for c in persona["corsi"])


def ultimi(tipo: str, capi) -> dict[int, SollecitoFormazione]:
    """L'ultimo sollecito di quel tipo per ogni capo."""
    return {s.capo_legacy_id: s for s in SollecitoFormazione.objects
            .filter(tipo=tipo, capo_legacy_id__in=list(capi)).order_by("inviato_il")}


def anteprima(righe: list[dict]) -> dict:
    """``{"capi": [...], "senza_capo": [...]}``: chi riceve il sollecito e per quali persone."""
    from core.caporeparto_digest import capo_notification_email

    from .elearning_notifications import utente_di
    from .in_forza import cessati_ids
    from .promemoria_scadenze import nomi
    from .reparto_canonico import build_responsabile_effettivo_map

    persone = per_persona(righe)
    if not persone:
        return {"capi": [], "senza_capo": []}
    mappa, cessati = build_responsabile_effettivo_map([p["id"] for p in persone]), cessati_ids()
    gruppi: dict[int, list[dict]] = {}
    senza = []
    for p in persone:
        capo = int(mappa.get(p["id"]) or 0)
        if not capo or capo == int(p["id"]) or capo in cessati:
            senza.append(p)
        else:
            gruppi.setdefault(capo, []).append(p)
    nomi_capi, gia = nomi(gruppi), ultimi(SollecitoFormazione.TIPO_CAPO, gruppi)
    limite = timezone.now() - timedelta(days=GIORNI_RECENTE)
    capi = []
    for capo, elenco in gruppi.items():
        s, email, utente = gia.get(capo), capo_notification_email(capo), utente_di(capo)
        capi.append({"id": capo, "nome": nomi_capi.get(capo, f"#{capo}"), "email": email, "utente": utente,
                     "raggiungibile": bool(email or utente), "persone": elenco,
                     "n_corsi": sum(len(p["corsi"]) for p in elenco), "ultimo": s,
                     "recente": bool(s and s.inviato_il >= limite)})
    capi.sort(key=lambda c: (-len(c["persone"]), c["nome"].casefold()))
    return {"capi": capi, "senza_capo": senza}


def _registra(tipo: str, capo: int, persone: list[dict], user, *, notifica: bool, email: bool) -> None:
    SollecitoFormazione.objects.create(
        tipo=tipo, capo_legacy_id=capo, voci=_voci(persone), n_persone=len(persone),
        notifica_inviata=notifica, email_inviata=email, inviato_da=user,
        inviato_da_nome=(user.get_full_name() or user.get_username())[:160])


def _email_capo(capo: dict, url: str) -> bool:
    from core.email_utils import send_hub_mail

    from .email_digest import digest_fragment
    from .promemoria_scadenze import url_assoluto

    link, n = url_assoluto(url), len(capo["persone"])
    oggetto = f"[FORMAZIONE] Corsi da completare nel tuo team: {n} {'persona' if n == 1 else 'persone'}"
    intro = "Chiedi alle persone del tuo team di completare questi corsi."
    testo = "\n".join([intro, ""] + [f"- {p['nome']}: {_testo_corsi(p)}" for p in capo["persone"]]
                      + ["", f"Apri «Il mio team»: {link}"])
    carte = [{"title": p["nome"], "subtitle": p["reparto"], "note": _testo_corsi(p),
              "accent": "#d64545" if any(c["stato"] == "SCADUTO" for c in p["corsi"]) else "#e8890c",
              "url": link, "url_label": "Apri «Il mio team»"} for p in capo["persone"]]
    try:
        send_hub_mail(oggetto, testo, [capo["email"]], email_type="Anagrafica HR", section_label="Formazione",
                      body_html_fragment=digest_fragment([("Persone da sollecitare", carte)], intro=intro),
                      fail_silently=False)
        return True
    except Exception:
        logger.exception("Sollecito formazione: email al capo %s non inviata", capo["id"])
        return False


def sollecita_capi(righe: list[dict], capi_scelti: set[int], user) -> dict:
    """Manda il sollecito ai capi scelti (notifica + email) e lo registra."""
    from core.notifiche import invia_notifica

    url = reverse("anagrafica:mio_team") + "#corsi-da-fare"
    esito = {"inviati": [], "email_ko": [], "gia_inviati": [], "non_raggiungibili": []}
    limite = timezone.now() - timedelta(minutes=MINUTI_DOPPIO_CLIC)
    for capo in anteprima(righe)["capi"]:
        if capo["id"] not in capi_scelti:
            continue
        if not capo["raggiungibile"]:
            esito["non_raggiungibili"].append(capo["nome"])
            continue
        s = capo["ultimo"]
        if s and s.inviato_il >= limite and s.voci == _voci(capo["persone"]):
            esito["gia_inviati"].append(capo["nome"])
            continue
        if capo["utente"]:
            n = len(capo["persone"])
            chi = "una persona del tuo team deve" if n == 1 else f"{n} persone del tuo team devono"
            invia_notifica(capo["utente"], "formazione_sollecito_capo", f"Formazione: {chi} completare dei corsi.", url)
        email = _email_capo(capo, url) if capo["email"] else False
        if capo["email"] and not email:
            esito["email_ko"].append(capo["nome"])
            if not capo["utente"]:
                continue
        _registra(SollecitoFormazione.TIPO_CAPO, capo["id"], capo["persone"], user,
                  notifica=bool(capo["utente"]), email=email)
        esito["inviati"].append(capo["nome"])
    return esito


def corsi_del_team(membri) -> list[dict]:
    """Le persone del team con corsi da completare (obblighi, assegnazioni, lezioni online)."""
    from .training_eligibility import righe_gap_formativo

    if not membri:
        return []
    return per_persona(righe_gap_formativo(vista="tutti", visibili=set(membri))[2])


def ricordato_oggi(capo: int) -> bool:
    s = ultimi(SollecitoFormazione.TIPO_TEAM, [capo]).get(capo)
    return bool(s and timezone.localtime(s.inviato_il).date() == timezone.localdate())


def ricorda_al_team(capo: int, persone: list[dict], user) -> dict:
    """Notifica nel portale a ogni persona con i suoi corsi. Ritorna avvisati e senza utente."""
    from core.notifiche import invia_notifica

    from .elearning_fruizione import corsi_pubblicati
    from .elearning_notifications import utente_di
    from .promemoria_scadenze import URL_MIA_SCHEDA

    online = set(corsi_pubblicati().values_list("pk", flat=True))
    avvisate, senza = [], []
    for p in persone:
        utente = utente_di(p["id"])
        if not utente:
            senza.append(p["nome"])
            continue
        corsi = p["corsi"]
        url = (reverse("anagrafica:formazione_online_player", args=[corsi[0]["id"]])
               if len(corsi) == 1 and corsi[0]["id"] in online else URL_MIA_SCHEDA)
        invia_notifica(utente, "formazione_promemoria",
                       f"Il tuo responsabile ti ricorda di completare: {_testo_corsi(p)}.", url)
        avvisate.append(p)
    if avvisate:
        _registra(SollecitoFormazione.TIPO_TEAM, capo, avvisate, user, notifica=True, email=False)
    return {"avvisate": len(avvisate), "senza_utente": senza}
