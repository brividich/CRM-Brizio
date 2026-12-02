"""SOC › Persone: elenco degli account Microsoft 365, scheda utente ed elenco dei gruppi.

I dati arrivano dalla lettura ``persone_m365`` (``services.persone_m365``) e da quello che il portale
sa già della persona: anagrafica, PC di Intune, account di Active Directory, accessi VPN, asset e
licenze assegnati, ticket del SOC. Qui non si chiama Graph: si legge solo il database.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

INATTIVO_GIORNI = 90
PASSWORD_VECCHIA_GIORNI = 365
VPN_GIORNI = 30

FILTRI = [
    ("tutti", "Tutti"),
    ("dipendenti", "Dipendenti"),
    ("da_classificare", "Da classificare"),
    ("esterni", "Esterni"),
    ("cessati_attivi", "Ex dipendenti attivi"),
    ("inattivi", f"Inattivi da {INATTIVO_GIORNI} giorni"),
    ("senza_mfa", "Senza MFA"),
    ("amministratori", "Amministratori"),
    ("disabilitati", "Disabilitati"),
    ("senza_licenza", "Abilitati senza licenza"),
    ("pc_problemi", "PC con problemi"),
    ("non_presenti", "Non più in Microsoft 365"),
]

FILTRI_GRUPPI = [
    ("tutti", "Tutti"),
    ("distribuzione", "Liste di distribuzione"),
    ("m365", "Gruppi Microsoft 365"),
    ("sicurezza_mail", "Sicurezza con mail"),
    ("sicurezza", "Sicurezza"),
    ("con_esterni", "Con esterni"),
    ("senza_proprietario", "Senza proprietario"),
    ("vuoti", "Vuoti"),
    ("dinamici", "Dinamici"),
    ("non_presenti", "Non più in Microsoft 365"),
]


def _oggi():
    return timezone.localdate()


def cessato_attivo(u) -> bool:
    return bool(u.abilitato and u.cessato_il and u.cessato_il <= _oggi())


def inattivo(u) -> bool:
    if not u.abilitato or not u.licenze or u.ospite:
        return False
    giorni = u.giorni_senza_accesso
    return giorni is None or giorni > INATTIVO_GIORNI


def senza_mfa(u) -> bool:
    return bool(u.abilitato and u.mfa_registrato is False and u.tipo != u.TIPO_CONDIVISA)


def pc_per_upn() -> dict[str, list]:
    from assets.models import DispositivoIntune

    out = defaultdict(list)
    for d in DispositivoIntune.objects.filter(presente=True).exclude(utente_upn=""):
        out[d.utente_upn.lower()].append(d)
    return out


def _anagrafica(ids) -> dict[int, dict]:
    """Reparto e mansione dall'anagrafica (legacy), per chi è abbinato."""
    from core.legacy_models import AnagraficaDipendente

    ids = [i for i in set(ids) if i]
    out = {}
    for blocco in range(0, len(ids), 1000):
        for r in AnagraficaDipendente.objects.filter(id__in=ids[blocco:blocco + 1000]).values("id", "reparto", "mansione"):
            out[r["id"]] = r
    return out


def problemi(u, pcs=()) -> list[tuple[str, str]]:
    """(tono, testo) delle cose da controllare su un account, dal più grave."""
    out = []
    if cessato_attivo(u):
        out.append(("critical", f"Ex dipendente (cessato il {u.cessato_il:%d/%m/%Y}) con l'account ancora attivo"))
    if u.amministratore and senza_mfa(u):
        out.append(("critical", "Amministratore senza MFA registrata"))
    elif senza_mfa(u):
        out.append(("warning", "Nessun metodo MFA registrato"))
    if inattivo(u):
        g = u.giorni_senza_accesso
        out.append(("warning", "Mai entrato" if u.ultimo_accesso is None else f"Nessun accesso da {g} giorni (licenza occupata)"))
    if u.abilitato and not u.licenze and not u.ospite and u.tipo == u.TIPO_PERSONA:
        out.append(("info", "Abilitato senza licenza"))
    if u.abilitato and u.password_cambiata_il and not u.da_ad:
        giorni = (_oggi() - timezone.localtime(u.password_cambiata_il).date()).days
        if giorni > PASSWORD_VECCHIA_GIORNI:
            out.append(("info", f"Password non cambiata da {giorni} giorni"))
    if u.tipo == u.TIPO_DA_CLASSIFICARE and u.abilitato:
        out.append(("info", "Account da classificare (non collegato all'anagrafica)"))
    for d in pcs:
        for p in d.problemi_label:
            out.append(("warning", f"{d.nome}: {p}"))
    return out


def righe_utenti():
    """Una riga per account con PC, gruppi e problemi. Ordine: prima chi ha problemi gravi."""
    from security.models import MembroGruppoM365, UtenteM365

    utenti = list(UtenteM365.objects.all())
    pcs = pc_per_upn()
    gruppi = dict(MembroGruppoM365.objects.filter(utente__isnull=False, gruppo__presente=True)
                  .values("utente").annotate(n=Count("id")).values_list("utente", "n"))
    anag = _anagrafica(u.anagrafica_id for u in utenti)
    righe = []
    for u in utenti:
        upc = pcs.get((u.upn or "").lower(), [])
        pr = problemi(u, upc)
        a = anag.get(u.anagrafica_id) or {}
        righe.append({
            "u": u, "pc": upc, "gruppi": gruppi.get(u.pk, 0), "problemi": pr,
            "reparto": u.reparto or a.get("reparto") or "", "mansione": u.qualifica or a.get("mansione") or "",
            "gravi": sum(1 for t, _ in pr if t == "critical"), "avvisi": sum(1 for t, _ in pr if t == "warning"),
        })
    righe.sort(key=lambda r: (not r["u"].presente, -r["gravi"], -r["avvisi"], (r["u"].nome or "").casefold()))
    return righe


def _test_filtro(codice):
    return {
        "tutti": lambda r: r["u"].presente,
        "dipendenti": lambda r: r["u"].presente and r["u"].tipo == r["u"].TIPO_PERSONA,
        "da_classificare": lambda r: r["u"].presente and r["u"].tipo == r["u"].TIPO_DA_CLASSIFICARE,
        "esterni": lambda r: r["u"].presente and (r["u"].ospite or r["u"].tipo == r["u"].TIPO_ESTERNO),
        "cessati_attivi": lambda r: r["u"].presente and cessato_attivo(r["u"]),
        "inattivi": lambda r: r["u"].presente and inattivo(r["u"]),
        "senza_mfa": lambda r: r["u"].presente and senza_mfa(r["u"]),
        "amministratori": lambda r: r["u"].presente and bool(r["u"].amministratore),
        "disabilitati": lambda r: r["u"].presente and not r["u"].abilitato,
        "senza_licenza": lambda r: r["u"].presente and r["u"].abilitato and not r["u"].licenze and not r["u"].ospite,
        "pc_problemi": lambda r: r["u"].presente and any(d.problemi for d in r["pc"]),
        "non_presenti": lambda r: not r["u"].presente,
    }[codice]


def conteggi(righe) -> dict[str, int]:
    return {c: sum(1 for r in righe if _test_filtro(c)(r)) for c, _ in FILTRI}


def filtra(righe, codice="tutti", *, q="", reparto="", licenza="", tipo="", etichetta="", gruppo=None):
    test = _test_filtro(codice if codice in dict(FILTRI) else "tutti")
    out = [r for r in righe if test(r)]
    if q:
        n = q.casefold()
        out = [r for r in out if any(n in (v or "").casefold() for v in (
            r["u"].nome, r["u"].upn, r["u"].email, r["u"].anagrafica_nome, r["reparto"], r["mansione"], r["u"].etichette,
            r["u"].responsabile, r["u"].ad_sam, r["u"].telefono, r["u"].cellulare, " ".join(r["u"].alias_mail or []),
            " ".join(d.nome for d in r["pc"])))]
    if reparto:
        out = [r for r in out if r["reparto"] == reparto]
    if licenza:
        out = [r for r in out if licenza in (r["u"].licenze or [])]
    if tipo:
        out = [r for r in out if r["u"].tipo == tipo]
    if etichetta:
        out = [r for r in out if etichetta in r["u"].etichette_lista]
    if gruppo is not None:
        membri = set(gruppo.membri.filter(utente__isnull=False).values_list("utente_id", flat=True))
        out = [r for r in out if r["u"].pk in membri]
    return out


def opzioni(righe) -> dict:
    """Valori dei menu a tendina, presi dalle righe (solo quelli che esistono)."""
    return {
        "reparti": sorted({r["reparto"] for r in righe if r["reparto"]}, key=str.casefold),
        "licenze": sorted({lic for r in righe for lic in (r["u"].licenze or [])}, key=str.casefold),
        "etichette": sorted({e for r in righe for e in r["u"].etichette_lista}, key=str.casefold),
    }


# --- Scheda utente ------------------------------------------------------------------------------

def gruppi_utente(u) -> dict:
    """Gruppi diretti, gruppi ereditati (tramite un gruppo annidato) e gruppi di cui è proprietario."""
    from security.models import GruppoM365, MembroGruppoM365

    diretti = list(MembroGruppoM365.objects.filter(utente=u, gruppo__presente=True).select_related("gruppo")
                   .order_by("gruppo__nome"))
    # Annidati: un gruppo A che contiene il gruppo B rende l'utente di B membro anche di A.
    contenitori = defaultdict(list)  # entra_id del gruppo figlio -> gruppi che lo contengono
    for m in MembroGruppoM365.objects.filter(tipo_membro="group", gruppo__presente=True).select_related("gruppo"):
        contenitori[m.membro_id].append(m.gruppo)
    ereditati, visti = [], {m.gruppo.entra_id for m in diretti}
    coda = [(m.gruppo, m.gruppo) for m in diretti]
    while coda:
        figlio, tramite = coda.pop(0)
        for padre in contenitori.get(figlio.entra_id, []):
            if padre.entra_id in visti:
                continue
            visti.add(padre.entra_id)
            ereditati.append({"gruppo": padre, "tramite": tramite})
            coda.append((padre, tramite))
    proprietario = [g for g in GruppoM365.objects.filter(presente=True)
                    if any(p.get("id") == u.entra_id for p in (g.proprietari or []))]
    return {"diretti": diretti, "ereditati": sorted(ereditati, key=lambda e: e["gruppo"].nome.casefold()),
            "proprietario": proprietario}


def _anagrafica_completa(u) -> dict | None:
    if not u.anagrafica_id:
        return None
    from anagrafica.models import DipendenteAnagraficaAziendale
    from core.legacy_models import AnagraficaDipendente

    p = AnagraficaDipendente.objects.filter(pk=u.anagrafica_id).first()
    if p is None:
        return None
    az = DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=p.pk).select_related("area_aziendale").first()
    return {"p": p, "az": az}


def _nomi_vpn(u) -> set[str]:
    nomi = {u.ad_sam, u.upn, u.email, (u.upn or "").split("@")[0]}
    return {n for n in nomi if n}


def scheda(u) -> dict:
    """Tutto quello che il portale sa di un account: per la scheda e per il suo export."""
    from assets.models import Asset, DispositivoIntune, SoftwareLicense
    from core.models import AuditLog
    from registro_log.models import AccountAD
    from security.models import ModificaGruppoM365, SecurityRemediationTicket, SecurityVpnAccess

    pcs = list(DispositivoIntune.objects.filter(utente_upn__iexact=u.upn, presente=True)) if u.upn else []
    anag = _anagrafica_completa(u)
    nome_persona = u.anagrafica_nome or u.nome
    account_ad = None
    if u.ad_sam:
        account_ad = AccountAD.objects.filter(sam__iexact=u.ad_sam).first()
    if account_ad is None and u.anagrafica_id:
        account_ad = AccountAD.objects.filter(anagrafica_id=u.anagrafica_id).order_by("sparito_il").first()
    vpn_nomi = _nomi_vpn(u)
    vpn_q = Q()
    for n in vpn_nomi:
        vpn_q |= Q(username__iexact=n)
    vpn = SecurityVpnAccess.objects.none()
    if vpn_nomi:
        vpn = SecurityVpnAccess.objects.filter(vpn_q, login_at__gte=timezone.now() - timedelta(days=VPN_GIORNI)).order_by("-login_at")
    vpn_lista = list(vpn[:20])
    vpn_negati = vpn.filter(action=SecurityVpnAccess.ACTION_DENIED).count() if vpn_nomi else 0
    vpn_tot = vpn.count() if vpn_nomi else 0
    asset = list(Asset.objects.filter(assignment_to__iexact=nome_persona).exclude(status=Asset.STATUS_RETIRED)[:30]) if nome_persona else []
    licenze_sw = list(SoftwareLicense.objects.filter(assigned_to_display__iexact=nome_persona)[:30]) if nome_persona else []
    chiavi_ticket = Q(title__icontains=u.upn) | Q(description__icontains=u.upn) if u.upn else Q(pk__in=[])
    if nome_persona:
        chiavi_ticket |= Q(title__icontains=nome_persona)
    ticket = list(SecurityRemediationTicket.objects.filter(chiavi_ticket).order_by("-updated_at")[:10])
    storico = list(AuditLog.objects.filter(oggetto_tipo="security.utentem365", oggetto_id=str(u.pk)).order_by("-created_at")[:30])
    out = {
        "u": u, "pc": pcs, "anagrafica": anag, "gruppi": gruppi_utente(u), "problemi": problemi(u, pcs),
        "account_ad": account_ad, "vpn": vpn_lista, "vpn_totale": vpn_tot, "vpn_negati": vpn_negati, "vpn_giorni": VPN_GIORNI,
        "vpn_utente": u.ad_sam or (u.upn or "").split("@")[0],
        "asset": asset, "licenze_sw": licenze_sw, "ticket": ticket, "storico": storico,
        "modifiche_gruppi": list(ModificaGruppoM365.objects.filter(membro_id=u.entra_id).select_related("gruppo")[:50]),
        "inattivo_giorni": INATTIVO_GIORNI,
    }
    out["n_gruppi"] = len(out["gruppi"]["diretti"]) + len(out["gruppi"]["ereditati"])
    out["n_dotazioni"] = len(pcs) + len(asset) + len(licenze_sw)
    return out


def utente_da_upn(upn: str):
    from security.models import UtenteM365

    if not upn:
        return None
    return UtenteM365.objects.filter(Q(upn__iexact=upn) | Q(email__iexact=upn)).first()


# --- Gruppi -------------------------------------------------------------------------------------

def _test_gruppo(codice):
    return {
        "tutti": lambda g: g.presente,
        "distribuzione": lambda g: g.presente and g.tipo == g.TIPO_DISTRIBUZIONE,
        "m365": lambda g: g.presente and g.tipo == g.TIPO_M365,
        "sicurezza_mail": lambda g: g.presente and g.tipo == g.TIPO_SICUREZZA_MAIL,
        "sicurezza": lambda g: g.presente and g.tipo == g.TIPO_SICUREZZA,
        "con_esterni": lambda g: g.presente and g.esterni_n > 0,
        "senza_proprietario": lambda g: g.presente and not g.proprietari and not g.da_ad and g.tipo != g.TIPO_SICUREZZA,
        "vuoti": lambda g: g.presente and g.membri_letti and g.membri_n == 0,
        "dinamici": lambda g: g.presente and g.dinamico,
        "non_presenti": lambda g: not g.presente,
    }[codice]


def gruppi(codice="tutti", q=""):
    from security.models import GruppoM365

    tutti = list(GruppoM365.objects.all())
    test = _test_gruppo(codice if codice in dict(FILTRI_GRUPPI) else "tutti")
    out = [g for g in tutti if test(g)]
    if q:
        n = q.casefold()
        out = [g for g in out if n in (g.nome or "").casefold() or n in (g.email or "").casefold() or n in (g.descrizione or "").casefold()]
    conti = {c: sum(1 for g in tutti if _test_gruppo(c)(g)) for c, _ in FILTRI_GRUPPI}
    return out, conti, len(tutti)


def ultima_lettura():
    from security.models import SecurityLetturaLog

    return SecurityLetturaLog.objects.filter(codice="persone_m365").exclude(finita_il=None).order_by("-finita_il").first()
