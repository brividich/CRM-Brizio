"""«Account e accessi» della scheda dipendente: semaforo per sistema e cose da fare a ingresso e uscita (n.71).

Usa solo dati che il portale ha già: account del portale (``UtenteLegacy`` collegato alla scheda),
SOC › Persone (``security.UtenteM365``: abilitato, MFA, ultimo accesso) e Registro identità
(``security.IdentitaAccount``: Active Directory, VPN, badge). Le pagine del SOC non si toccano:
qui si legge e si rimanda a loro.

Fase della persona (:func:`fase`): ``ingresso`` (pratica di onboarding aperta o assunta da
≤ ``GIORNI_INGRESSO`` giorni), ``uscita`` (pratica di uscita aperta o cessazione futura),
``cessato`` (``in_forza.cessati_ids``), altrimenti ``in_forza``.

Semaforo di ogni account (:func:`valuta`): ``pericolo`` (attivo dopo la cessazione), ``avviso``
(da disattivare a breve, disabilitato con la persona in forza, senza MFA, fermo da più di
``GIORNI_FERMO`` giorni, titolare da confermare), ``ok``, ``spento`` (nessun account o non più nel
sistema mentre la persona è in forza: non è un errore, non tutti hanno tutti gli account).
"""
from __future__ import annotations

from datetime import date, timedelta

from django.utils import timezone

GIORNI_INGRESSO = 30
GIORNI_FERMO = 60
SISTEMI = (
    ("portale", "Portale HUB"),
    ("m365", "Microsoft 365"),
    ("ad", "Active Directory"),
    ("vpn", "VPN"),
    ("badge", "Badge presenze"),
)
_PESO = {"pericolo": 3, "avviso": 2, "ok": 1, "spento": 0}


def fase(legacy_id: int, oggi: date | None = None) -> dict:
    """``{"codice", "testo", "data", "pratica_url"}``."""
    return fasi([legacy_id], oggi)[legacy_id]


def fasi(legacy_ids, oggi: date | None = None) -> dict[int, dict]:
    """:func:`fase` di più persone in poche query (elenchi del SOC: Registro identità per persona).

    Unica regola: :func:`fase` chiama questa funzione con una sola persona.
    """
    from django.urls import reverse

    from ..models import DipendenteAnagraficaAziendale, OffboardingPratica, OnboardingPratica
    from .in_forza import cessati_ids

    oggi = oggi or timezone.localdate()
    ids = sorted({int(x) for x in legacy_ids if x is not None})
    if not ids:
        return {}
    cessati = cessati_ids(oggi)
    az_di: dict[int, object] = {}
    uscite: dict[int, object] = {}
    ingressi: dict[int, object] = {}
    for i in range(0, len(ids), 1000):  # SQL Server: al massimo 2100 parametri per query
        blocco = ids[i:i + 1000]
        for az in DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=blocco).order_by("pk"):
            az_di.setdefault(az.legacy_anagrafica_id, az)
        for p in (OffboardingPratica.objects.filter(legacy_anagrafica_id__in=blocco, stato__in=OffboardingPratica.STATI_APERTI)
                  .order_by("created_at")):
            uscite[p.legacy_anagrafica_id] = p  # in ordine di creazione: resta la più recente
        for p in (OnboardingPratica.objects.filter(legacy_anagrafica_id__in=blocco, stato__in=OnboardingPratica.STATI_APERTI)
                  .order_by("created_at")):
            ingressi[p.legacy_anagrafica_id] = p
    out: dict[int, dict] = {}
    for lid in ids:
        az = az_di.get(lid)
        if lid in cessati:
            data = az.data_cessazione if az else None
            out[lid] = {"codice": "cessato", "testo": "Cessato" + (f" il {data:%d/%m/%Y}" if data else ""), "data": data,
                        "pratica_url": ""}
            continue
        uscita = uscite.get(lid)
        data_uscita = uscita.data_cessazione_prevista if uscita else (
            az.data_cessazione if az and az.data_cessazione and az.data_cessazione >= oggi else None)
        if uscita or data_uscita:
            out[lid] = {"codice": "uscita", "testo": "In uscita" + (f" il {data_uscita:%d/%m/%Y}" if data_uscita else ""),
                        "data": data_uscita, "pratica_url": ""}
            continue
        ingresso = ingressi.get(lid)
        assunto = az.data_assunzione_ultima if az else None
        if ingresso or (assunto and oggi - timedelta(days=GIORNI_INGRESSO) <= assunto <= oggi + timedelta(days=GIORNI_INGRESSO)):
            data = (ingresso.data_assunzione if ingresso and ingresso.data_assunzione else assunto)
            out[lid] = {"codice": "ingresso", "testo": "In ingresso" + (f" dal {data:%d/%m/%Y}" if data else ""), "data": data,
                        "pratica_url": reverse("anagrafica:onboarding_detail", args=[ingresso.pk]) if ingresso else ""}
            continue
        out[lid] = {"codice": "in_forza", "testo": "In forza", "data": None, "pratica_url": ""}
    return out


def valuta(f: dict, *, presente: bool = True, abilitato=None, ultimo_accesso=None, mfa=None,
           da_confermare: bool = False, oggi: date | None = None) -> tuple[str, str]:
    """``(tono, testo)`` di un account nella fase della persona."""
    oggi = oggi or timezone.localdate()
    codice = f["codice"]
    if not presente:
        return ("ok", "Non più nel sistema") if codice == "cessato" else ("spento", "Non più nel sistema")
    if abilitato is False:
        if codice in ("cessato", "uscita"):
            return "ok", "Disabilitato"
        return "avviso", "Disabilitato, ma la persona è in forza"
    if codice == "cessato":
        return "pericolo", "Ancora attivo dopo la cessazione: da disattivare"
    if codice == "uscita":
        return "avviso", "Attivo: da disattivare" + (f" il {f['data']:%d/%m/%Y}" if f.get("data") else " all'uscita")
    if da_confermare:
        return "avviso", "Titolare da confermare nel Registro identità"
    if mfa is False:
        return "avviso", "Attivo, senza MFA"
    if ultimo_accesso:
        giorno = ultimo_accesso.date() if hasattr(ultimo_accesso, "date") else ultimo_accesso
        giorni = (oggi - giorno).days
        if giorni > GIORNI_FERMO:
            return "avviso", f"Attivo, fermo da {giorni} giorni (ultimo accesso {giorno:%d/%m/%Y})"
        return "ok", f"Attivo, ultimo accesso {giorno:%d/%m/%Y}"
    return "ok", "Attivo"


def quadro(legacy_id: int, *, portale: dict | None = None, vede_portale: bool = False, vede_soc: bool = False,
           oggi: date | None = None) -> dict:
    """``{"fase", "sistemi": [{codice, nome, tono, account: [{nome, tono, testo, url}]}], "da_fare": [...]}``.

    ``portale`` = ``views_account.contesto_scheda(...)["collegato"]`` (None = nessun account collegato);
    i sistemi del SOC solo se ``vede_soc``.
    """
    from django.urls import reverse

    oggi = oggi or timezone.localdate()
    f = fase(legacy_id, oggi)
    per_sistema: dict[str, list[dict]] = {codice: [] for codice, _n in SISTEMI}

    if vede_portale and portale:
        tono, testo = valuta(f, presente=portale.get("trovato", True), abilitato=bool(portale.get("attivo")), oggi=oggi)
        per_sistema["portale"].append({"nome": portale.get("login") or f"utente {portale.get('id')}",
                                       "tono": tono, "testo": testo, "url": "#account-portale"})
    if vede_soc:
        try:
            from security.models import IdentitaAccount, UtenteM365

            for u in UtenteM365.objects.filter(anagrafica_id=legacy_id).order_by("-presente", "-abilitato", "upn")[:5]:
                tono, testo = valuta(f, presente=u.presente, abilitato=u.abilitato, ultimo_accesso=u.ultimo_accesso,
                                     mfa=u.mfa_registrato, oggi=oggi)
                per_sistema["m365"].append({"nome": u.upn or u.nome, "tono": tono, "testo": testo,
                                            "url": reverse("security:persona_utente", args=[u.pk])})
            gia_m365 = bool(per_sistema["m365"])
            for r in (IdentitaAccount.objects.filter(titolare=IdentitaAccount.TITOLARE_PERSONA, anagrafica_id=legacy_id)
                      .order_by("tipo", "chiave")):
                if r.tipo not in per_sistema or (r.tipo == "m365" and gia_m365) or r.tipo == "portale" and vede_portale:
                    continue
                tono, testo = valuta(f, presente=r.presente, abilitato=r.abilitato, ultimo_accesso=r.ultimo_accesso,
                                     da_confermare=r.stato in (IdentitaAccount.STATO_PROPOSTO, IdentitaAccount.STATO_CONFLITTO),
                                     oggi=oggi)
                per_sistema[r.tipo].append({"nome": r.nome or r.chiave, "tono": tono, "testo": testo,
                                            "url": reverse("security:identita_pannello") + f"?riga={r.pk}"})
        except Exception:  # noqa: BLE001 - SOC non installato o non migrato: restano gli altri sistemi
            vede_soc = False

    sistemi = []
    for codice, nome in SISTEMI:
        if codice == "portale" and not vede_portale:
            continue
        if codice != "portale" and not vede_soc:
            continue
        account = per_sistema[codice]
        if account:
            tono = max((a["tono"] for a in account), key=lambda t: _PESO[t])
        else:
            tono = "spento"
        sistemi.append({"codice": codice, "nome": nome, "tono": tono, "account": account,
                        "vuoto": "Nessun account" if f["codice"] != "cessato" else "Nessun account: niente da chiudere"})
    return {"fase": f, "sistemi": sistemi, "da_fare": _da_fare(legacy_id, f, sistemi, vede_soc, vede_portale)}


def _da_fare(legacy_id: int, f: dict, sistemi: list[dict], vede_soc: bool, vede_portale: bool) -> list[dict]:
    """Cose da fare nella fase: ``[{"testo", "url", "tono"}]``. In forza: solo le anomalie."""
    from django.urls import reverse

    from ..models import OffboardingTask, OnboardingTask

    per = {s["codice"]: s for s in sistemi}
    out: list[dict] = []
    codice = f["codice"]
    if codice in ("cessato", "uscita"):
        for s in sistemi:
            for a in s["account"]:
                if a["tono"] in ("pericolo", "avviso") and "disattivare" in a["testo"]:
                    out.append({"testo": f"Disattivare {s['nome']}: {a['nome']}", "url": a["url"], "tono": a["tono"]})
        for t in (OffboardingTask.objects.filter(pratica__legacy_anagrafica_id=legacy_id,
                                                 pratica__stato__in=("IN_CORSO",),
                                                 categoria=OffboardingTask.CATEGORIA_IT,
                                                 stato=OffboardingTask.STATO_DA_FARE).order_by("id")):
            out.append({"testo": f"Pratica di uscita: {t.titolo}", "tono": "avviso",
                        "url": reverse("anagrafica:dipendente_detail", args=[legacy_id]) + "#offboarding-pratica"})
    elif codice == "ingresso":
        if vede_portale and not per.get("portale", {}).get("account"):
            out.append({"testo": "Creare o collegare l'account del portale", "url": "#account-portale", "tono": "avviso"})
        if vede_soc:
            if not per.get("m365", {}).get("account"):
                out.append({"testo": "Microsoft 365: nessun account abbinato (se serve, crearlo e abbinarlo in SOC › Persone)",
                            "url": reverse("security:identita_pannello") + f"?anagrafica={legacy_id}", "tono": "spento"})
            for a in per.get("m365", {}).get("account", []):
                if "senza MFA" in a["testo"]:
                    out.append({"testo": f"Far registrare l'MFA: {a['nome']}", "url": a["url"], "tono": "avviso"})
            if not per.get("badge", {}).get("account"):
                out.append({"testo": "Badge presenze: nessuno abbinato", "tono": "spento",
                            "url": reverse("security:identita_pannello") + f"?anagrafica={legacy_id}"})
        for t in (OnboardingTask.objects.filter(pratica__legacy_anagrafica_id=legacy_id, pratica__stato__in=("IN_CORSO",),
                                                categoria=OnboardingTask.CATEGORIA_IT,
                                                stato=OnboardingTask.STATO_DA_FARE).select_related("pratica").order_by("id")):
            out.append({"testo": f"Pratica di ingresso: {t.titolo}", "tono": "avviso",
                        "url": reverse("anagrafica:onboarding_detail", args=[t.pratica_id])})
    else:
        for s in sistemi:
            for a in s["account"]:
                if a["tono"] == "avviso":
                    out.append({"testo": f"{s['nome']} {a['nome']}: {a['testo'].lower()}", "url": a["url"], "tono": "avviso"})
    return out
