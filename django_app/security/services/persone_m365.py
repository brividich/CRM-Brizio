"""Account e gruppi di Microsoft 365 per la scheda utente del SOC (lettura ``persone_m365``).

Ogni mattina (schedule ``security_persone_m365``, alle 06:35) e con «Esegui ora» legge da Graph:

- gli **account** di Entra ID (membri e ospiti) con reparto, qualifica, telefoni, licenze, ultimo
  accesso, data dell'ultimo cambio password e se arrivano da Active Directory;
- la **registrazione MFA** e il flag amministratore (``userRegistrationDetails``);
- i **gruppi**: liste di distribuzione, gruppi Microsoft 365 (Teams/SharePoint), gruppi di sicurezza
  con e senza indirizzo mail, con membri diretti e proprietari. Chi entra ed esce da un gruppo
  tra due letture finisce in ``ModificaGruppoM365``.

Gli account si collegano all'anagrafica con le stesse chiavi del riesame degli accessi
(``core.account_m365``); l'abbinamento manuale, il tipo, il responsabile, le etichette e le note
scelti nel SOC non vengono mai sovrascritti.

Permessi applicativi Graph (sola lettura): ``User.Read.All`` (account), ``AuditLog.Read.All``
(ultimo accesso e MFA), ``GroupMember.Read.All`` (gruppi, membri, proprietari),
``Organization.Read.All`` (nomi delle licenze, già usato dagli abbonamenti). Senza uno dei permessi
facoltativi la lettura va avanti senza quel dato e lo dice nell'esito.

Le liste di distribuzione **dinamiche** di Exchange (non i gruppi dinamici di Entra) non sono
esposte da Graph: non compaiono.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

PERMESSO_UTENTI = "User.Read.All"
PERMESSO_ACCESSI = "AuditLog.Read.All"
PERMESSO_GRUPPI = "GroupMember.Read.All"
PERMESSO_LICENZE = "Organization.Read.All"
MODIFICHE_TENUTE_GIORNI = 730

_SELECT_UTENTI = (
    "id,displayName,userPrincipalName,mail,proxyAddresses,userType,accountEnabled,department,jobTitle,"
    "officeLocation,companyName,businessPhones,mobilePhone,createdDateTime,lastPasswordChangeDateTime,"
    "assignedLicenses,onPremisesSyncEnabled,onPremisesSamAccountName"
)
_SELECT_GRUPPI = (
    "id,displayName,mail,description,groupTypes,mailEnabled,securityEnabled,membershipRule,visibility,"
    "onPremisesSyncEnabled,createdDateTime,resourceProvisioningOptions"
)
_SELECT_MEMBRI = "id,displayName,mail,userPrincipalName,userType"


def _dt(valore):
    return parse_datetime(str(valore)) if valore else None


def _ultimo_accesso(u: dict):
    attivita = u.get("signInActivity") or {}
    valori = [_dt(attivita.get(k)) for k in ("lastSuccessfulSignInDateTime", "lastSignInDateTime", "lastNonInteractiveSignInDateTime")]
    valori = [v for v in valori if v]
    return max(valori) if valori else None


def _nomi_licenze() -> dict[str, str]:
    from assets.services.m365_licenze import nome_leggibile
    from core import m365_graph

    try:
        skus = m365_graph.get_all(f"{m365_graph.GRAPH}/subscribedSkus", permesso=PERMESSO_LICENZE, max_pages=3)
    except m365_graph.GraphError:
        logger.info("Nomi delle licenze non leggibili: si mostra il codice")
        return {}
    return {str(s.get("skuId") or ""): nome_leggibile(str(s.get("skuPartNumber") or "")) for s in skus}


def leggi_utenti():
    """(utenti, con_ultimo_accesso). Senza AuditLog.Read.All Graph rifiuta signInActivity: si rilegge senza."""
    from core import m365_graph

    url = f"{m365_graph.GRAPH}/users"
    try:
        return m365_graph.get_all(url, permesso=f"{PERMESSO_UTENTI} + {PERMESSO_ACCESSI}",
                                  params={"$select": _SELECT_UTENTI + ",signInActivity", "$top": "999"}), True
    except m365_graph.GraphError as exc:
        if exc.status != 403:
            raise
    return m365_graph.get_all(url, permesso=PERMESSO_UTENTI, params={"$select": _SELECT_UTENTI, "$top": "999"}), False


def tipo_automatico(utente) -> str:
    from security.models import UtenteM365 as U

    if utente.ospite:
        return U.TIPO_ESTERNO
    if utente.anagrafica_id:
        return U.TIPO_PERSONA
    if not utente.abilitato and not utente.licenze and utente.email:
        return U.TIPO_CONDIVISA  # le caselle condivise e le sale sono account disabilitati senza licenza
    return U.TIPO_DA_CLASSIFICARE


def salva_utenti(utenti: list[dict], *, con_accessi: bool, nomi_licenze: dict | None = None, completa: bool = True) -> dict:
    """Aggiorna ``UtenteM365``. ``completa`` falso (elenco troncato): nessuno viene segnato come sparito."""
    from core.account_m365 import indice_persone, persone_per_confronto, trova_persona
    from security.models import UtenteM365

    nomi_licenze = nomi_licenze or {}
    ora = timezone.now()
    indice = indice_persone(persone_per_confronto())
    esistenti = {u.entra_id: u for u in UtenteM365.objects.all()}
    visti, creati, aggiornati = set(), 0, 0
    for dati in utenti:
        eid = str(dati.get("id") or "")
        if not eid:
            continue
        visti.add(eid)
        u = esistenti.get(eid) or UtenteM365(entra_id=eid)
        nuovo = u.pk is None
        u.nome = str(dati.get("displayName") or "")[:255]
        u.upn = str(dati.get("userPrincipalName") or "")[:255]
        u.email = str(dati.get("mail") or "")[:255]
        u.alias_mail = sorted({p.split(":", 1)[1].lower() for p in dati.get("proxyAddresses") or []
                               if str(p).lower().startswith("smtp:")} - {u.email.lower()})
        u.ospite = str(dati.get("userType") or "Member").lower() == "guest"
        u.abilitato = bool(dati.get("accountEnabled"))
        u.reparto = str(dati.get("department") or "")[:200]
        u.qualifica = str(dati.get("jobTitle") or "")[:200]
        u.sede = str(dati.get("officeLocation") or "")[:200]
        u.azienda = str(dati.get("companyName") or "")[:200]
        u.telefono = ", ".join(str(t) for t in dati.get("businessPhones") or [])[:80]
        u.cellulare = str(dati.get("mobilePhone") or "")[:80]
        u.creato_il = _dt(dati.get("createdDateTime"))
        if con_accessi:
            u.ultimo_accesso = _ultimo_accesso(dati)
        u.password_cambiata_il = _dt(dati.get("lastPasswordChangeDateTime"))
        u.licenze = sorted(nomi_licenze.get(str(lic.get("skuId") or ""), f"Licenza {str(lic.get('skuId') or '')[:8]}")
                           for lic in dati.get("assignedLicenses") or [])
        u.da_ad = bool(dati.get("onPremisesSyncEnabled"))
        u.ad_sam = str(dati.get("onPremisesSamAccountName") or "")[:150]
        if not u.abbinamento_manuale:
            persona = trova_persona(dati, indice)
            u.anagrafica_id = persona["id"] if persona else None
            u.anagrafica_nome = (persona["nome"] if persona else "")[:255]
            u.cessato_il = persona["cessato_il"] if persona else None
        if not u.tipo_manuale:
            u.tipo = tipo_automatico(u)
        u.presente, u.visto_il, u.sparito_il = True, ora, None
        u.save()
        creati += nuovo
        aggiornati += not nuovo
    spariti = 0
    if completa:
        spariti = UtenteM365.objects.filter(presente=True).exclude(entra_id__in=visti).update(presente=False, sparito_il=ora)
    return {"account": len(visti), "nuovi": creati, "aggiornati": aggiornati, "non_piu_presenti": spariti}


def aggiorna_cessazioni() -> None:
    """Data di cessazione degli account abbinati a mano (gli altri la prendono dall'abbinamento automatico)."""
    from anagrafica.models import DipendenteAnagraficaAziendale
    from security.models import UtenteM365

    manuali = list(UtenteM365.objects.filter(abbinamento_manuale=True, anagrafica_id__isnull=False))
    date = dict(DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id__in=[u.anagrafica_id for u in manuali])
                .values_list("legacy_anagrafica_id", "data_cessazione"))
    for u in manuali:
        if u.cessato_il != date.get(u.anagrafica_id):
            u.cessato_il = date.get(u.anagrafica_id)
            u.save(update_fields=["cessato_il", "aggiornato_il"])


def leggi_mfa() -> dict:
    """Registrazione MFA e flag amministratore: {entra_id: {...}}. Solleva GraphError (403 senza permesso)."""
    from core import m365_graph

    righe = m365_graph.get_all(f"{m365_graph.GRAPH}/reports/authenticationMethods/userRegistrationDetails",
                               permesso=PERMESSO_ACCESSI, params={"$top": "999"})
    return {str(r.get("id") or ""): r for r in righe if r.get("id")}


def salva_mfa(dettagli: dict) -> int:
    from security.models import UtenteM365

    n = 0
    for u in UtenteM365.objects.all():  # tutti: SQL Server non accetta più di 2100 parametri in un IN
        r = dettagli.get(u.entra_id)
        if r is None:
            continue
        u.mfa_registrato = bool(r.get("isMfaRegistered"))
        u.mfa_metodi = list(r.get("methodsRegistered") or [])
        u.amministratore = bool(r.get("isAdmin"))
        u.save(update_fields=["mfa_registrato", "mfa_metodi", "amministratore", "aggiornato_il"])
        n += 1
    return n


def tipo_gruppo(g: dict) -> str:
    from security.models import GruppoM365 as G

    tipi = g.get("groupTypes") or []
    if "Unified" in tipi:
        return G.TIPO_M365
    if g.get("mailEnabled") and not g.get("securityEnabled"):
        return G.TIPO_DISTRIBUZIONE
    if g.get("mailEnabled"):
        return G.TIPO_SICUREZZA_MAIL
    return G.TIPO_SICUREZZA


def _tipo_membro(m: dict) -> str:
    t = str(m.get("@odata.type") or "").rsplit(".", 1)[-1]
    return {"user": "user", "group": "group", "orgContact": "contact", "device": "device"}.get(t, "altro")


def _esterno(m: dict) -> bool:
    if _tipo_membro(m) == "contact":
        return True
    return str(m.get("userType") or "").lower() == "guest" or "#ext#" in str(m.get("userPrincipalName") or "").lower()


def salva_gruppo(dati: dict, membri: list[dict] | None, proprietari: list[dict], *, membri_completi: bool = True,
                 utenti_per_id: dict | None = None) -> dict:
    """Aggiorna un gruppo e i suoi membri diretti; registra chi entra ed esce (non alla prima lettura).

    ``membri`` None o ``membri_completi`` falso: l'elenco non è affidabile, i membri restano com'erano.
    """
    from security.models import GruppoM365, MembroGruppoM365, ModificaGruppoM365

    ora = timezone.now()
    utenti_per_id = utenti_per_id or {}
    eid = str(dati.get("id") or "")
    g = GruppoM365.objects.filter(entra_id=eid).first() or GruppoM365(entra_id=eid)
    nuovo = g.pk is None
    g.nome = str(dati.get("displayName") or "")[:255]
    g.email = str(dati.get("mail") or "")[:255]
    g.descrizione = str(dati.get("description") or "")
    g.tipo = tipo_gruppo(dati)
    g.dinamico = "DynamicMembership" in (dati.get("groupTypes") or [])
    g.regola = str(dati.get("membershipRule") or "")
    g.visibilita = str(dati.get("visibility") or "")[:30]
    g.da_ad = bool(dati.get("onPremisesSyncEnabled"))
    g.team = "Team" in (dati.get("resourceProvisioningOptions") or [])
    g.creato_il = _dt(dati.get("createdDateTime"))
    g.proprietari = [{"id": str(p.get("id") or ""), "nome": str(p.get("displayName") or ""),
                      "email": str(p.get("mail") or p.get("userPrincipalName") or "")} for p in proprietari]
    g.presente, g.visto_il, g.sparito_il = True, ora, None
    entrati = usciti = 0
    affidabile = membri is not None and membri_completi
    g.membri_letti = affidabile
    with transaction.atomic():
        if affidabile:
            g.membri_n = len(membri)
            g.esterni_n = sum(1 for m in membri if _esterno(m))
        g.save()
        if affidabile:
            attuali = {m.membro_id: m for m in g.membri.all()}
            nuovi = {str(m.get("id") or ""): m for m in membri if m.get("id")}
            for mid, m in nuovi.items():
                nome = str(m.get("displayName") or "")[:255]
                email = str(m.get("mail") or m.get("userPrincipalName") or "")[:255]
                riga = attuali.get(mid)
                if riga is None:
                    MembroGruppoM365.objects.create(gruppo=g, membro_id=mid, tipo_membro=_tipo_membro(m), nome=nome, email=email,
                                                    esterno=_esterno(m), utente_id=utenti_per_id.get(mid), visto_dal=ora)
                    if not nuovo:
                        ModificaGruppoM365.objects.create(gruppo=g, azione=ModificaGruppoM365.AGGIUNTO, membro_id=mid,
                                                          nome=nome, email=email, quando=ora)
                        entrati += 1
                elif (riga.nome, riga.email, riga.utente_id) != (nome, email, utenti_per_id.get(mid)):
                    riga.nome, riga.email, riga.utente_id = nome, email, utenti_per_id.get(mid)
                    riga.save(update_fields=["nome", "email", "utente"])
            for mid, riga in attuali.items():
                if mid not in nuovi:
                    ModificaGruppoM365.objects.create(gruppo=g, azione=ModificaGruppoM365.RIMOSSO, membro_id=mid,
                                                      nome=riga.nome, email=riga.email, quando=ora)
                    riga.delete()
                    usciti += 1
    return {"nuovo": nuovo, "entrati": entrati, "usciti": usciti}


def leggi_e_salva_gruppi() -> dict:
    from core import m365_graph
    from security.models import GruppoM365, ModificaGruppoM365, UtenteM365

    gruppi = m365_graph.get_all(f"{m365_graph.GRAPH}/groups", permesso=PERMESSO_GRUPPI,
                                params={"$select": _SELECT_GRUPPI, "$top": "999"})
    utenti_per_id = dict(UtenteM365.objects.values_list("entra_id", "pk"))
    esito = {"gruppi": 0, "nuovi": 0, "entrati": 0, "usciti": 0, "errori": []}
    visti = set()
    for dati in gruppi:
        eid = str(dati.get("id") or "")
        if not eid:
            continue
        visti.add(eid)
        base = f"{m365_graph.GRAPH}/groups/{eid}"
        try:
            membri = m365_graph.get_all(f"{base}/members", permesso=PERMESSO_GRUPPI, params={"$select": _SELECT_MEMBRI, "$top": "999"})
            completi = not m365_graph.troncata(membri)
        except m365_graph.GraphError as exc:
            membri, completi = None, False
            esito["errori"].append(f"membri di «{dati.get('displayName')}»: {exc}"[:300])
        try:
            proprietari = m365_graph.get_all(f"{base}/owners", permesso=PERMESSO_GRUPPI, params={"$select": _SELECT_MEMBRI}, max_pages=2)
        except m365_graph.GraphError:
            proprietari = []
        r = salva_gruppo(dati, membri, proprietari, membri_completi=completi, utenti_per_id=utenti_per_id)
        esito["gruppi"] += 1
        esito["nuovi"] += r["nuovo"]
        esito["entrati"] += r["entrati"]
        esito["usciti"] += r["usciti"]
    if not m365_graph.troncata(gruppi):
        esito["non_piu_presenti"] = (GruppoM365.objects.filter(presente=True).exclude(entra_id__in=visti)
                                     .update(presente=False, sparito_il=timezone.now()))
    ModificaGruppoM365.objects.filter(quando__lt=timezone.now() - timedelta(days=MODIFICHE_TENUTE_GIORNI)).delete()
    esito["errori"] = esito["errori"][:10]
    return esito


def run() -> dict:
    """Giro completo (registrato da ``security.services.letture``). Non solleva sugli errori di Graph."""
    from core import m365_graph

    if not m365_graph.configurato():
        return {"skipped": "Microsoft Graph non configurato (Impostazioni › Microsoft 365)."}
    esito: dict = {"errori": []}
    try:
        utenti, con_accessi = leggi_utenti()
        esito["account"] = salva_utenti(utenti, con_accessi=con_accessi, nomi_licenze=_nomi_licenze(),
                                        completa=not m365_graph.troncata(utenti))
        if not con_accessi:
            esito["errori"].append(f"ultimo accesso non letto: serve il permesso {PERMESSO_ACCESSI}")
        aggiorna_cessazioni()
    except m365_graph.GraphError as exc:
        esito["errori"].append(f"account: {exc}")
        return esito
    try:
        esito["mfa"] = salva_mfa(leggi_mfa())
    except m365_graph.GraphError as exc:
        esito["errori"].append(f"MFA non letta ({exc.status or 'errore'}): serve {PERMESSO_ACCESSI} e Entra ID P1")
    try:
        esito["gruppi"] = leggi_e_salva_gruppi()
    except m365_graph.GraphError as exc:
        esito["errori"].append(f"gruppi: {exc} (serve il permesso {PERMESSO_GRUPPI})")
    return esito
