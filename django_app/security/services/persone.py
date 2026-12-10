"""SOC › Persone: elenco degli account Microsoft 365, scheda utente ed elenco dei gruppi.

I dati arrivano dalla lettura ``persone_m365`` (``services.persone_m365``) e da quello che il portale
sa già della persona: anagrafica, PC di Intune, account di Active Directory, accessi VPN, asset e
licenze assegnati, ticket del SOC. Qui non si chiama Graph: si legge solo il database.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta

from django.db.models import Count, Q
from django.utils import timezone

INATTIVO_GIORNI = 90
PASSWORD_VECCHIA_GIORNI = 365
VPN_GIORNI = 30
CASELLA_PIENA_PERCENTO = 90

FILTRI = [
    ("tutti", "Tutti"),
    ("dipendenti", "Dipendenti"),
    ("da_classificare", "Da classificare"),
    ("esterni", "Esterni"),
    ("cessati_attivi", "Ex dipendenti attivi"),
    ("uscite_aperte", "Uscite da completare"),
    ("inoltri_esterni", "Inoltri verso l'esterno"),
    ("inattivi", f"Inattivi da {INATTIVO_GIORNI} giorni"),
    ("senza_mfa", "Senza MFA"),
    ("amministratori", "Amministratori"),
    ("disabilitati", "Disabilitati"),
    ("senza_licenza", "Abilitati senza licenza"),
    ("licenze_sprecate", "Licenze sprecate"),
    ("casella_piena", f"Casella piena oltre il {CASELLA_PIENA_PERCENTO}%"),
    ("pc_problemi", "PC con problemi"),
    ("rischio_accettato", "Rischio accettato"),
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


def _norm(v) -> str:
    return "".join(str(v or "").split()).casefold()


def cessato_attivo(u) -> bool:
    return bool(u.abilitato and u.cessato_il and u.cessato_il <= _oggi())


def inattivo(u) -> bool:
    if not u.abilitato or not u.licenze or u.ospite:
        return False
    giorni = u.giorni_senza_accesso
    return giorni is None or giorni > INATTIVO_GIORNI


def senza_mfa(u) -> bool:
    return bool(u.abilitato and u.mfa_registrato is False and u.tipo != u.TIPO_CONDIVISA)


def licenza_sprecata(u) -> bool:
    """Licenze assegnate a chi non le usa: account disabilitato, ex dipendente o inattivo."""
    if not u.licenze or u.ospite:
        return False
    return (not u.abilitato) or bool(u.cessato_il and u.cessato_il <= _oggi()) or inattivo(u)


def casella_piena(u) -> bool:
    p = u.casella_percento
    return p is not None and p >= CASELLA_PIENA_PERCENTO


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


# --- Rischio accettato (n.19) -----------------------------------------------------------------------
# Un problema di un account (es. «Nessun metodo MFA registrato» su una casella di servizio) si può
# togliere dai controlli con un'accettazione del rischio: motivo, chi, quando, scadenza. È una regola
# tra le Soppressioni del SOC (``SecurityAlertSuppressionRule``, ``event_type`` qui sotto): stessa
# scadenza con promemoria e stessa revoca con motivo; resta visibile nella scheda, nell'elenco
# («Rischio accettato») e in SOC › Soppressioni. Gli ex dipendenti attivi e i problemi dei PC non si accettano qui.

EVENT_RISCHIO = "persone_rischio_accettato"
ACCETTABILI = {
    "inoltri": "Posta inoltrata fuori",
    "admin_senza_mfa": "Amministratore senza MFA registrata",
    "senza_mfa": "Nessun metodo MFA registrato",
    "inattivo": "Nessun accesso (licenza occupata)",
    "senza_licenza": "Abilitato senza licenza",
    "licenze_disabilitato": "Account disabilitato con licenze",
    "casella_piena": "Casella di posta piena",
    "password_vecchia": "Password non cambiata da tempo",
    "da_classificare": "Account da classificare",
}
RISCHIO_GIORNI_MAX = 366
MOTIVO_MIN = 10


def rischi_accettati(utenti_ids=None) -> dict[tuple[int, str], object]:
    """{(id UtenteM365, codice problema): regola} delle accettazioni attive (non revocate, non scadute)."""
    from security.models import SecurityAlertSuppressionRule
    from security.services import soppressioni_scadenza

    qs = SecurityAlertSuppressionRule.objects.filter(soppressioni_scadenza.attive_q(), event_type=EVENT_RISCHIO).select_related("created_by")
    out = {}
    voluti = set(utenti_ids) if utenti_ids is not None else None
    for regola in qs.order_by("created_at"):
        m = regola.match_payload or {}
        try:
            uid = int(m.get("utente_id"))
        except (TypeError, ValueError):
            continue
        if m.get("problema") in ACCETTABILI and (voluti is None or uid in voluti):
            out[(uid, m["problema"])] = regola
    return out


def accetta_rischio(utenti, codice: str, *, motivo: str, scadenza, user) -> list:
    """Crea l'accettazione del rischio di ``codice`` per ogni account (salta quelli già coperti). Ritorna le regole create."""
    from security.models import SecurityAlertSuppressionRule

    if codice not in ACCETTABILI:
        raise ValueError("Questo problema non si può accettare.")
    motivo = (motivo or "").strip()
    if len(motivo) < MOTIVO_MIN:
        raise ValueError(f"Scrivi il motivo (almeno {MOTIVO_MIN} caratteri): resta nella soppressione e nell'audit.")
    oggi = _oggi()
    if scadenza is None or scadenza <= oggi or scadenza > oggi + timedelta(days=RISCHIO_GIORNI_MAX):
        raise ValueError("La scadenza è obbligatoria, dopo oggi ed entro un anno: alla scadenza il problema torna a contare.")
    gia = rischi_accettati([u.pk for u in utenti])
    actor = user.get_username() if getattr(user, "pk", None) else "ui"
    fine = timezone.make_aware(datetime.combine(scadenza, time(23, 59)))
    create = []
    for u in utenti:
        if (u.pk, codice) in gia:
            continue
        create.append(SecurityAlertSuppressionRule.objects.create(
            name=f"Persone · rischio accettato · {ACCETTABILI[codice]}: {u.upn or u.nome}"[:160], event_type=EVENT_RISCHIO,
            match_payload={"utente_id": u.pk, "problema": codice, "upn": u.upn}, scope_type="persone", reason=motivo[:1000],
            owner=actor[:120], created_by=user if getattr(user, "pk", None) else None, expires_at=fine))
    return create


def problemi_codici(u, pcs=()) -> list[tuple[str, str, str]]:
    """(codice, tono, testo) delle cose da controllare su un account, dal più grave. Codice «pc» per i PC."""
    out = []
    if cessato_attivo(u):
        out.append(("cessato_attivo", "critical", f"Ex dipendente (cessato il {u.cessato_il:%d/%m/%Y}) con l'account ancora attivo"))
    for inoltro in u.inoltri_esterni or []:
        out.append(("inoltri", "critical", f"Posta inoltrata fuori: {', '.join(inoltro['a'])} ({inoltro['azione']}, regola «{inoltro['regola']}»)"))
    if u.amministratore and senza_mfa(u):
        out.append(("admin_senza_mfa", "critical", "Amministratore senza MFA registrata"))
    elif senza_mfa(u):
        out.append(("senza_mfa", "warning", "Nessun metodo MFA registrato"))
    if inattivo(u):
        g = u.giorni_senza_accesso
        out.append(("inattivo", "warning", "Mai entrato" if u.ultimo_accesso is None else f"Nessun accesso da {g} giorni (licenza occupata)"))
    if u.abilitato and not u.licenze and not u.ospite and u.tipo == u.TIPO_PERSONA:
        out.append(("senza_licenza", "info", "Abilitato senza licenza"))
    if not u.abilitato and u.licenze and not u.ospite:
        out.append(("licenze_disabilitato", "info", f"Account disabilitato con {len(u.licenze)} licenz{'a' if len(u.licenze) == 1 else 'e'} da liberare"))
    if casella_piena(u):
        out.append(("casella_piena", "warning", f"Casella di posta piena al {u.casella_percento}%"))
    if u.abilitato and u.password_cambiata_il and not u.da_ad:
        giorni = (_oggi() - timezone.localtime(u.password_cambiata_il).date()).days
        if giorni > PASSWORD_VECCHIA_GIORNI:
            out.append(("password_vecchia", "info", f"Password non cambiata da {giorni} giorni"))
    if u.tipo == u.TIPO_DA_CLASSIFICARE and u.abilitato:
        out.append(("da_classificare", "info", "Account da classificare (non collegato all'anagrafica)"))
    for d in pcs:
        for p in d.problemi_label:
            out.append(("pc", "warning", f"{d.nome}: {p}"))
    return out


def problemi(u, pcs=(), accettati=None) -> list[tuple[str, str]]:
    """(tono, testo) delle cose da controllare su un account, dal più grave, senza quelle col rischio accettato.

    ``accettati``: {(id utente, codice): regola} già letto (elenchi); None = lo legge per questo account."""
    if accettati is None:
        accettati = rischi_accettati([u.pk]) if u.pk else {}
    return [(t, testo) for codice, t, testo in problemi_codici(u, pcs) if (u.pk, codice) not in accettati]


def _accettato(r, *codici) -> bool:
    return any(c in r.get("accettati", {}) for c in codici)


def righe_utenti():
    """Una riga per account con PC, gruppi e problemi. Ordine: prima chi ha problemi gravi."""
    from security.models import MembroGruppoM365, UtenteM365

    utenti = list(UtenteM365.objects.all())
    pcs = pc_per_upn()
    gruppi = dict(MembroGruppoM365.objects.filter(utente__isnull=False, gruppo__presente=True)
                  .values("utente").annotate(n=Count("id")).values_list("utente", "n"))
    anag = _anagrafica(u.anagrafica_id for u in utenti)
    ditte = _ditte_m365()
    accettati = rischi_accettati()
    righe = []
    for u in utenti:
        upc = pcs.get((u.upn or "").lower(), [])
        pr = problemi(u, upc, accettati)
        a = anag.get(u.anagrafica_id) or {}
        usc = uscita(u, upc, gruppi.get(u.pk, 0)) if (u.cessato_il and u.presente) else None
        righe.append({
            "u": u, "pc": upc, "gruppi": gruppi.get(u.pk, 0), "problemi": pr, "uscita": usc,
            "reparto": u.reparto or a.get("reparto") or "", "mansione": u.qualifica or a.get("mansione") or "",
            "gravi": sum(1 for t, _ in pr if t == "critical"), "avvisi": sum(1 for t, _ in pr if t == "warning"),
            "ditta": ditte.get((u.upn or u.entra_id or "").strip().lower()),
            "accettati": {c: regola for (uid, c), regola in accettati.items() if uid == u.pk},
        })
    righe.sort(key=lambda r: (not r["u"].presente, -r["gravi"], -r["avvisi"], (r["u"].nome or "").casefold()))
    return righe


def _ditte_m365() -> dict:
    """{upn minuscolo: riga del Registro identità} degli account Microsoft 365 che appartengono a un fornitore."""
    from security.models import IdentitaAccount

    return {r.chiave: r for r in IdentitaAccount.objects.filter(tipo=IdentitaAccount.TIPO_M365, titolare=IdentitaAccount.TITOLARE_FORNITORE)
            .select_related("fornitore", "tecnico")}


def _test_filtro(codice):
    return {
        "tutti": lambda r: r["u"].presente,
        "dipendenti": lambda r: r["u"].presente and r["u"].tipo == r["u"].TIPO_PERSONA,
        "da_classificare": lambda r: r["u"].presente and r["u"].tipo == r["u"].TIPO_DA_CLASSIFICARE,
        "esterni": lambda r: r["u"].presente and (r["u"].ospite or r["u"].tipo == r["u"].TIPO_ESTERNO),
        "cessati_attivi": lambda r: r["u"].presente and cessato_attivo(r["u"]),
        "inattivi": lambda r: r["u"].presente and inattivo(r["u"]) and not _accettato(r, "inattivo"),
        "senza_mfa": lambda r: r["u"].presente and senza_mfa(r["u"]) and not _accettato(r, "senza_mfa", "admin_senza_mfa"),
        "amministratori": lambda r: r["u"].presente and bool(r["u"].amministratore),
        "disabilitati": lambda r: r["u"].presente and not r["u"].abilitato,
        "senza_licenza": lambda r: r["u"].presente and r["u"].abilitato and not r["u"].licenze and not r["u"].ospite,
        "uscite_aperte": lambda r: r["u"].presente and bool(r.get("uscita") and r["uscita"]["aperte"]),
        "inoltri_esterni": lambda r: r["u"].presente and bool(r["u"].inoltri_esterni) and not _accettato(r, "inoltri"),
        "licenze_sprecate": lambda r: r["u"].presente and licenza_sprecata(r["u"]),
        "casella_piena": lambda r: r["u"].presente and casella_piena(r["u"]) and not _accettato(r, "casella_piena"),
        "rischio_accettato": lambda r: r["u"].presente and bool(r.get("accettati")),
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
            " ".join(d.nome for d in r["pc"]), r["ditta"].fornitore.ragione_sociale if r.get("ditta") and r["ditta"].fornitore_id else ""))]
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


# --- Uscita del dipendente ----------------------------------------------------------------------

USCITA_VOCI = [
    ("account", "Account Microsoft 365 disabilitato"),
    ("accessi", "Nessun accesso a Microsoft 365 dopo la cessazione"),
    ("licenze", "Licenze Microsoft 365 liberate"),
    ("gruppi", "Tolto dai gruppi e dalle liste di distribuzione"),
    ("inoltri", "Nessun inoltro della posta verso l'esterno"),
    ("ad", "Account di Active Directory disabilitato"),
    ("vpn", "Nessun accesso VPN dopo la cessazione"),
    ("pc", "PC restituiti (nessun PC Intune a suo nome)"),
    ("asset", "Asset restituiti (nessun asset assegnato)"),
]
USCITA_STATI_MANUALI = ("fatto", "non_serve")


def _account_ad(u):
    from registro_log.models import AccountAD

    a = AccountAD.objects.filter(sam__iexact=u.ad_sam).first() if u.ad_sam else None
    if a is None and u.anagrafica_id:
        a = AccountAD.objects.filter(anagrafica_id=u.anagrafica_id).order_by("sparito_il").first()
    return a


def _asset_assegnati(u):
    from assets.models import Asset

    nome = u.anagrafica_nome or u.nome
    return Asset.objects.filter(assignment_to__iexact=nome).exclude(status=Asset.STATUS_RETIRED) if nome else Asset.objects.none()


def _vpn_q(u):
    nomi = _nomi_vpn(u)
    q = Q()
    for n in nomi:
        q |= Q(username__iexact=n)
    return q if nomi else None


def uscita(u, pcs=None, n_gruppi=None) -> dict | None:
    """Controlli dell'uscita di un ex dipendente: ognuno «ok» dai dati, «aperta», oppure segnato a mano
    («fatto» o «non serve») da chi gestisce il SOC. None se l'account non è di un cessato."""
    if not u.cessato_il:
        return None
    from security.models import MembroGruppoM365, SecurityVpnAccess

    if pcs is None:
        pcs = pc_per_upn().get((u.upn or "").lower(), [])
    if n_gruppi is None:
        n_gruppi = MembroGruppoM365.objects.filter(utente=u, gruppo__presente=True).count()
    ad = _account_ad(u)
    n_asset = _asset_assegnati(u).count()
    vpn_q = _vpn_q(u)
    dopo = timezone.make_aware(datetime.combine(u.cessato_il + timedelta(days=1), time.min))
    vpn_dopo = SecurityVpnAccess.objects.filter(vpn_q, login_at__gte=dopo).exclude(action=SecurityVpnAccess.ACTION_DENIED).count() if vpn_q else 0
    accesso_dopo = bool(u.ultimo_accesso and u.ultimo_accesso >= dopo)
    dati = {
        "account": (not u.abilitato or not u.presente, "abilitato" if u.abilitato else "disabilitato"),
        "accessi": (not accesso_dopo, f"ultimo accesso il {timezone.localtime(u.ultimo_accesso):%d/%m/%Y}" if u.ultimo_accesso else "nessun accesso registrato"),
        "licenze": (not u.licenze, ", ".join(u.licenze) if u.licenze else "nessuna licenza"),
        "gruppi": (n_gruppi == 0, f"ancora in {n_gruppi} grupp{'o' if n_gruppi == 1 else 'i'}" if n_gruppi else "in nessun gruppo"),
        "inoltri": (not u.inoltri_esterni, "; ".join(", ".join(i["a"]) for i in u.inoltri_esterni) if u.inoltri_esterni
                    else ("nessuna regola" if u.inoltri_letti_il else "non letto")),
        "ad": (ad is None or not ad.abilitato or bool(ad.sparito_il),
               "nessun account AD collegato" if ad is None else f"{ad.sam}: {'abilitato' if ad.abilitato and not ad.sparito_il else 'disabilitato'}"),
        "vpn": (vpn_dopo == 0, f"{vpn_dopo} accessi dopo il {u.cessato_il:%d/%m/%Y}" if vpn_dopo else "nessuno"),
        "pc": (not pcs, ", ".join(d.nome for d in pcs) if pcs else "nessuno"),
        "asset": (n_asset == 0, f"{n_asset} asset ancora assegnat{'o' if n_asset == 1 else 'i'}" if n_asset else "nessuno"),
    }
    voci, aperte = [], 0
    for codice, etichetta in USCITA_VOCI:
        ok, dettaglio = dati[codice]
        manuale = (u.uscita_conferme or {}).get(codice) or {}
        stato = "ok" if ok else (manuale.get("stato") if manuale.get("stato") in USCITA_STATI_MANUALI else "aperta")
        aperte += stato == "aperta"
        voci.append({"codice": codice, "etichetta": etichetta, "stato": stato, "dettaglio": dettaglio,
                     "da": manuale.get("da", "") if stato in USCITA_STATI_MANUALI else "", "il": manuale.get("il", "") if stato in USCITA_STATI_MANUALI else ""})
    return {"voci": voci, "aperte": aperte, "totale": len(voci), "fatte": len(voci) - aperte, "cessato_il": u.cessato_il}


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
    """Nomi VPN della persona: quelli dell'account e gli utenti VPN che il Registro identità le attribuisce."""
    nomi = {u.ad_sam, u.upn, u.email, (u.upn or "").split("@")[0]}
    if u.anagrafica_id:
        from security.models import IdentitaAccount

        nomi |= set(IdentitaAccount.objects.filter(tipo=IdentitaAccount.TIPO_VPN, titolare=IdentitaAccount.TITOLARE_PERSONA,
                                                   anagrafica_id=u.anagrafica_id).values_list("chiave", flat=True))
    return {n for n in nomi if n}


def account_persona(u, account_ad=None) -> list[str]:
    """Tutti i nomi con cui la persona compare nei log: UPN (e nome prima della @), mail, alias, account AD.

    Degli alias si usa l'indirizzo intero, mai il nome prima della @ (un alias come «info@» non è un account).
    """
    nomi = [u.upn, (u.upn or "").split("@")[0], u.email, u.ad_sam, account_ad.sam if account_ad else "", *(u.alias_mail or [])]
    visti, out = set(), []
    for n in (str(x or "").strip() for x in nomi):
        if n and n.casefold() not in visti:
            visti.add(n.casefold())
            out.append(n)
    return out


ACCESSI_M365_RIGHE = 50


def accessi_m365(u) -> dict:
    """Accessi a Microsoft 365 della persona negli ultimi 30 giorni (``AccessoM365``): conteggi ed elenco."""
    from security.models import AccessoM365
    from security.services import soc_settings

    indirizzi = sorted({str(x).strip().lower() for x in [u.upn, u.email, *(u.alias_mail or [])] if str(x or "").strip()})
    giorni = AccessoM365.GIORNI_TENUTI
    qs = AccessoM365.objects.filter(upn__in=indirizzi, quando__gte=timezone.now() - timedelta(days=giorni)) if indirizzi         else AccessoM365.objects.none()
    conti = qs.aggregate(totale=Count("id"), falliti=Count("id", filter=Q(riuscito=False)),
                         paesi=Count("paese", distinct=True, filter=~Q(paese="")))
    paesi = list(qs.exclude(paese="").values("paese").annotate(n=Count("id")).order_by("-n", "paese")[:8]) if conti["totale"] else []
    return {"giorni": giorni, "righe": ACCESSI_M365_RIGHE, "conti": conti, "paesi": paesi,
            "elenco": list(qs[:ACCESSI_M365_RIGHE]) if conti["totale"] else [],
            "letti": bool(soc_settings.value("entra.accessi.attivo"))}


def scheda(u, *, vede_registro: bool = False, leggera: bool = False) -> dict:
    """Tutto quello che il portale sa di un account: per la scheda e per il suo export.

    ``vede_registro`` (``can_view_registro_accessi``): l'elenco degli accessi a Microsoft 365 (ora, IP, città)
    e gli alert nati da file, stampe e USB sono dati del Registro accessi: senza il permesso l'elenco degli
    accessi è None e quegli alert non compaiono tra le segnalazioni.
    """
    from assets.models import DispositivoIntune, SoftwareLicense
    from core.models import AuditLog
    from security.models import ModificaGruppoM365, SecurityVpnAccess

    pcs = list(DispositivoIntune.objects.filter(utente_upn__iexact=u.upn, presente=True)) if u.upn else []
    anag = _anagrafica_completa(u)
    nome_persona = u.anagrafica_nome or u.nome
    account_ad = _account_ad(u)
    vpn_q = _vpn_q(u)
    vpn = SecurityVpnAccess.objects.none()
    if vpn_q is not None:
        vpn = SecurityVpnAccess.objects.filter(vpn_q, login_at__gte=timezone.now() - timedelta(days=VPN_GIORNI)).order_by("-login_at")
    vpn_lista = list(vpn[:20])
    vpn_negati = vpn.filter(action=SecurityVpnAccess.ACTION_DENIED).count() if vpn_q is not None else 0
    vpn_tot = vpn.count() if vpn_q is not None else 0
    asset = list(_asset_assegnati(u)[:30])
    licenze_sw = list(SoftwareLicense.objects.filter(assigned_to_display__iexact=nome_persona)[:30]) if nome_persona else []
    from security.services import segnalazioni_collegate

    nomi_account = account_persona(u, account_ad)
    accettati = rischi_accettati([u.pk])
    storico = list(AuditLog.objects.filter(oggetto_tipo="security.utentem365", oggetto_id=str(u.pk)).order_by("-created_at")[:30])
    out = {
        "u": u, "pc": pcs, "anagrafica": anag, "gruppi": gruppi_utente(u), "problemi": problemi(u, pcs, accettati),
        "accettabili": [(c, testo) for c, _t, testo in problemi_codici(u, pcs) if c in ACCETTABILI and (u.pk, c) not in accettati],
        "rischi": [{"codice": c, "problema": ACCETTABILI[c], "regola": regola} for (_uid, c), regola in accettati.items()],
        "account_ad": account_ad, "vpn": vpn_lista, "vpn_totale": vpn_tot, "vpn_negati": vpn_negati, "vpn_giorni": VPN_GIORNI,
        "vpn_utente": u.ad_sam or (u.upn or "").split("@")[0],
        "asset": asset, "licenze_sw": licenze_sw, "storico": storico,
        # ``leggera``: segnalazioni e accessi a Microsoft 365 (le parti più lente) si caricano dopo la pagina.
        "account_persona": nomi_account,
        "segnalazioni": None if leggera else segnalazioni_collegate.per_account(nomi_account, riservati=vede_registro),
        "accessi_m365": accessi_m365(u) if vede_registro and not leggera else None,
        "modifiche_gruppi": list(ModificaGruppoM365.objects.filter(membro_id=u.entra_id).select_related("gruppo")[:50]),
        "inattivo_giorni": INATTIVO_GIORNI,
        "identita": _identita_account(u),
    }
    out["uscita"] = uscita(u, pcs, len(out["gruppi"]["diretti"]))
    out["licenza_sprecata"] = licenza_sprecata(u)
    out["casella_piena"] = CASELLA_PIENA_PERCENTO
    # Reparto e telefono: dall'anagrafica e da Microsoft 365; la scheda segnala solo quando non coincidono.
    anag_reparto, anag_tel = "", ""
    if anag:
        az, p = anag["az"], anag["p"]
        anag_reparto = str((az.area if az else "") or p.reparto or "")  # come la scheda anagrafica: area, poi reparto legacy
        anag_tel = str(getattr(az, "telefono_aziendale", "") or "") if az else ""
    out["anag_reparto"] = anag_reparto
    out["reparto_diverso"] = bool(anag_reparto and u.reparto and _norm(anag_reparto) != _norm(u.reparto))
    out["telefono_diverso"] = bool(anag_tel and u.telefono and _norm(anag_tel).removeprefix("+39") != _norm(u.telefono).removeprefix("+39"))
    out["n_gruppi"] = len(out["gruppi"]["diretti"]) + len(out["gruppi"]["ereditati"])
    out["n_dotazioni"] = len(pcs) + len(asset) + len(licenze_sw)
    return out


def _identita_account(u) -> list:
    """Righe del Registro identità della persona (o, senza persona, dell'account stesso)."""
    from security.models import IdentitaAccount
    from security.services import identita

    if u.anagrafica_id:
        return identita.account_di_persona(u.anagrafica_id)
    return list(IdentitaAccount.objects.filter(tipo=IdentitaAccount.TIPO_M365, chiave=(u.upn or "").strip().lower()))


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


TIPI_MEMBRO = {"user": "Utente", "group": "Gruppo", "contact": "Contatto esterno", "device": "Dispositivo"}
INTESTAZIONI_MEMBRI = ["Gruppo", "Indirizzo del gruppo", "Tipo di gruppo", "Membro", "Email", "Tipo di membro", "Esterno", "Visto dal"]


def righe_membri(elenco) -> list[list]:
    """Una riga per gruppo e membro: il «report dei gruppi» (pagina Gruppi e mail mensile)."""
    from security.models import MembroGruppoM365
    from security.services import esporta_csv

    righe = []
    for blocco in esporta_csv.a_blocchi([g.pk for g in elenco]):
        for m in MembroGruppoM365.objects.filter(gruppo_id__in=blocco).select_related("gruppo"):
            righe.append([m.gruppo.nome, m.gruppo.email, m.gruppo.get_tipo_display(), m.nome, m.email,
                          TIPI_MEMBRO.get(m.tipo_membro, m.tipo_membro), esporta_csv.si_no(m.esterno), esporta_csv.data(m.visto_dal)])
    righe.sort(key=lambda r: (str(r[0]).casefold(), str(r[3]).casefold()))
    return righe


def ultima_lettura():
    from security.models import SecurityLetturaLog

    return SecurityLetturaLog.objects.filter(codice="persone_m365").exclude(finita_il=None).order_by("-finita_il").first()
