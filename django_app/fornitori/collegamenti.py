"""Scheda fornitore: quello che gli altri moduli sanno di questa ditta.

Niente qui è obbligatorio e niente blocca: si legge ciò che esiste già (OdL, contratti,
ticket, ricambi, fatture delle multifunzioni, ingressi dal GuestPortal) e una sezione
vuota lo dice senza errori. Le sezioni si caricano all'apertura della scheda relativa,
così un GuestPortal che non risponde non rallenta la pagina del fornitore.

Ogni sezione segue il permesso del modulo da cui vengono i dati (``sezioni_visibili``):
la scheda fornitore non deve diventare una scorciatoia per vederli.

Tecnici: il registro (``TecnicoFornitore``, vedi ``fornitori.tecnici``) sta nell'HUB e si
vede con la scheda del fornitore. Ingressi, ore e presenze si leggono dal GuestPortal a ogni
apertura, senza copie, e solo con il permesso di «Accessi esterni».
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone

from . import guestportal as gp
from . import ingressi as ing
from .models import FornitoreContatori, IngressoIntervento
from .nomi import chiave_ditta, chiave_tecnico
from .requisiti import GIORNI_PREAVVISO, documenti_con_scadenza
from .tecnici import nome_registrabile

SEZIONE_MANUTENZIONE = "manutenzione"
SEZIONE_COPIE = "copie"
SEZIONE_SCADENZE = "scadenze"
SEZIONE_TECNICI = "tecnici"
SEZIONE_RIEPILOGO = "riepilogo"
SEZIONE_ACCESSI_IT = "accessi_it"

CHIUSI_MOSTRATI = 10
RICAMBI_MOSTRATI = 20
TICKET_CHIUSI_MOSTRATI = 10
SESSIONI_MOSTRATE = 10
ORDINARIE_MOSTRATE = 30
RINNOVI_MOSTRATI = 10
TRIMESTRI_CON_ESITO = 8
GIORNI_INGRESSI = 90
INGRESSI_MOSTRATI = 50
INTERVENTI_MOSTRATI = 20
ANNI_RIEPILOGO = 5
INGRESSI_RIEPILOGO_MAX = 2000


def apre(request, route: str, *args) -> bool:
    """La persona può aprire questa pagina? (stessa decisione del middleware ACL)"""
    from core.middleware import acl_allows_path

    return bool(acl_allows_path(
        reverse(route, args=args), django_user=request.user,
        legacy_user=getattr(request, "legacy_user", None), request=request,
    ))


def vede_ingressi(request) -> bool:
    """Ingressi e presenze dei tecnici: dati personali, stesso permesso di «Accessi esterni»."""
    return apre(request, "fornitori:accessi_esterni")


def sezioni_visibili(request) -> dict[str, bool]:
    return {
        SEZIONE_MANUTENZIONE: apre(request, "assets:maintenance_suppliers"),
        SEZIONE_COPIE: apre(request, "contatori:fatture"),
        SEZIONE_SCADENZE: True,  # ogni voce controlla il proprio modulo in dati_scadenze
        SEZIONE_TECNICI: True,  # il registro segue la scheda; gli ingressi vedi vede_ingressi
        SEZIONE_RIEPILOGO: True,  # ogni blocco controlla il proprio modulo in dati_riepilogo
        SEZIONE_ACCESSI_IT: _vede_soc(request),  # account e accessi della ditta: dati del Security Center
    }


def _vede_soc(request) -> bool:
    try:
        from security.permissions import can_view_security_center

        return bool(can_view_security_center(request.user))
    except Exception:  # noqa: BLE001 - SOC non installato: la scheda non compare
        return False


def dati_accessi_it(fornitore) -> dict:
    """Account della ditta nei sistemi (Registro identità del SOC), contratto e accessi VPN degli ultimi 30 giorni."""
    from datetime import timedelta

    from django.db.models import Count, Max, Q
    from django.utils import timezone

    from security.models import IdentitaAccount, SecurityVpnAccess
    from security.services import identita

    account = identita.account_di_fornitore(fornitore.pk)
    dal = timezone.now() - timedelta(days=30)
    nomi_vpn = [a.chiave for a in account if a.tipo == IdentitaAccount.TIPO_VPN]
    vpn = {}
    if nomi_vpn:
        q = Q()
        for n in nomi_vpn:
            q |= Q(username__iexact=n) | Q(username__iendswith="\\" + n)
        for r in (SecurityVpnAccess.objects.filter(q, login_at__gte=dal).exclude(kind="firewall")
                  .values("username").annotate(n=Count("id"), negati=Count("id", filter=Q(action=SecurityVpnAccess.ACTION_DENIED)),
                                               ultimo=Max("login_at"))):
            k = identita.norm_account(r["username"])
            prima = vpn.get(k, {"n": 0, "negati": 0, "ultimo": None})
            vpn[k] = {"n": prima["n"] + r["n"], "negati": prima["negati"] + r["negati"],
                      "ultimo": max(filter(None, [prima["ultimo"], r["ultimo"]]), default=None)}
    for a in account:
        a.vpn_30 = vpn.get(a.chiave)
    segnalazioni = [v for v in identita.controlli().get("fornitori", []) if v["riga"].fornitore_id == fornitore.pk]
    dati = {"account": account, "contratto": identita.contratto_fornitore(fornitore), "segnalazioni": segnalazioni,
            "attivi": sum(1 for a in account if a.presente and a.abilitato is not False),
            "domini": fornitore.domini_lista, "software": _software_seguito(fornitore)}
    dati["controllo"] = controllo_accessi_it(fornitore, dati)
    return dati


#: Domini di posta pubblica: messi tra i domini di una ditta le darebbero gli account di chiunque.
DOMINI_PUBBLICI = {
    "gmail.com", "googlemail.com", "outlook.com", "outlook.it", "hotmail.com", "hotmail.it", "live.com", "live.it",
    "msn.com", "yahoo.com", "yahoo.it", "icloud.com", "me.com", "libero.it", "virgilio.it", "alice.it", "tim.it",
    "tiscali.it", "fastwebnet.it", "email.it", "inwind.it", "aruba.it", "pec.it", "legalmail.it", "postecert.it",
}
#: Contratto in scadenza entro questi giorni: avviso giallo.
GIORNI_CONTRATTO = 30
#: Registro identità non letto da più di tanti giorni: la lettura delle 05:50 non gira.
GIORNI_LETTURA = 2


def controllo_accessi_it(fornitore, dati: dict) -> dict:
    """«È tutto a posto?» per la scheda Accessi IT: semaforo e cosa fare, dai dati già letti.

    Livelli: ``ok`` (verde), ``attenzione`` (giallo), ``problema`` (rosso). Nessuna scrittura.
    """
    from datetime import timedelta

    from django.db.models import Max

    from anagrafica.models import Fornitore
    from security.models import IdentitaAccount as I
    from security.services.identita import _dominio

    voci: list[dict] = []

    def voce(livello, titolo, testo, cosa_fare=""):
        voci.append({"livello": livello, "titolo": titolo, "testo": testo, "cosa_fare": cosa_fare})

    domini = dati["domini"]
    account = dati["account"]
    # Domini: ci sono, non sono pubblici, non stanno anche su un'altra ditta, trovano account.
    if not domini:
        voce("attenzione", "Nessun dominio email",
             "Senza domini gli account della ditta (ospiti Microsoft 365, utenti VPN con l'email) non si collegano da soli.",
             "In «Modifica» scrivi i domini della ditta, separati da virgola (es. ditta.it).")
    pubblici = [d for d in domini if d in DOMINI_PUBBLICI]
    if pubblici:
        voce("problema", "Dominio di posta pubblica", f"{', '.join(pubblici)}: tutti gli account con questo dominio "
             "verrebbero attribuiti alla ditta, anche quelli di altre persone.",
             "Togli il dominio in «Modifica» e registra l'email dei tecnici nella scheda Tecnici.")
    if domini:
        altri: dict[str, list[str]] = {}
        for f in Fornitore.objects.exclude(pk=fornitore.pk).exclude(domini_email="").only("pk", "ragione_sociale",
                                                                                         "domini_email"):
            for d in set(f.domini_lista) & set(domini):
                altri.setdefault(d, []).append(f.ragione_sociale)
        for d, nomi in sorted(altri.items()):
            voce("problema", f"Dominio {d} anche su un'altra ditta", f"È scritto anche su {', '.join(sorted(nomi))}: "
                 "gli account con questo dominio restano «Più titolari possibili» e non vanno a nessuna delle due.",
                 "Tienilo su una sola ditta (in «Modifica»).")
        per_dominio = {d: 0 for d in domini}
        for a in account:
            for valore in (a.chiave, a.nome):
                d = _dominio(valore)
                if d in per_dominio:
                    per_dominio[d] += 1
                    break
        vuoti = [d for d, n in per_dominio.items() if not n and d not in pubblici and d not in altri]
        if vuoti:
            voce("attenzione", "Domini senza account", f"Nessun account con {', '.join(vuoti)}: il dominio è scritto "
                 "male, oppure la ditta entra con account locali o senza email.",
                 "Controlla l'ortografia; gli account senza email si abbinano a mano nel Registro identità.")
        conflitti = sum(1 for c in I.objects.filter(stato=I.STATO_CONFLITTO).only("candidati")
                        if any(x.get("fornitore_id") == fornitore.pk for x in (c.candidati or [])))
        if conflitti:
            voce("attenzione", "Account con più titolari possibili", f"{conflitti} account potrebbero essere della "
                 "ditta ma corrispondono anche ad altri.", "Sceglili nel Registro identità.")
    proposti = sum(1 for a in account if a.stato == I.STATO_PROPOSTO)
    if proposti:
        voce("attenzione", "Account da confermare", f"{proposti} account sono stati proposti dal nome dell'azienda, "
             "non dal dominio: finché non li confermi non contano per gli alert.", "Confermali nel Registro identità.")

    # Contratto: gli account attivi senza un contratto valido aprono alert nel SOC.
    contratto, attivi = dati["contratto"], dati["attivi"]
    oggi = timezone.localdate()
    if contratto["stato"] == "valido":
        if contratto["scadenza"] and contratto["scadenza"] <= oggi + timedelta(days=GIORNI_CONTRATTO):
            voce("attenzione", "Contratto in scadenza", f"Scade il {contratto['scadenza']:%d/%m/%Y}: dopo, ogni accesso "
                 "degli account della ditta apre un alert.", "Carica il rinnovo in «Documenti» (tipo Contratto).")
    elif attivi:
        voce("problema", "Account attivi senza contratto valido",
             f"{attivi} account attiv{'o' if attivi == 1 else 'i'} e il contratto è "
             f"{'scaduto' if contratto['stato'] == 'scaduto' else 'assente'}: ogni accesso apre un alert nel SOC.",
             "Carica il contratto in «Documenti» o disabilita gli account che non servono.")
    if dati["segnalazioni"]:
        voce("problema", "Alert aperti", f"{len(dati['segnalazioni'])} segnalazioni del Registro identità su questa "
             "ditta (elencate qui sopra).", "Gestiscile nel SOC › Registro identità.")
    # VPN abilitate e non usate: un accesso in più da tenere aperto senza motivo.
    ferme = [a.chiave for a in account if a.tipo == I.TIPO_VPN and a.presente and a.abilitato is not False
             and not getattr(a, "vpn_30", None)]
    if ferme:
        voce("attenzione", "VPN abilitate ma ferme", f"Nessun accesso negli ultimi 30 giorni: {', '.join(ferme[:8])}"
             f"{' e altri' if len(ferme) > 8 else ''}.", "Se la ditta non lavora più da remoto, disabilitale.")
    # La lettura notturna del Registro identità gira?
    ultima = I.objects.aggregate(u=Max("visto_il"))["u"]
    if ultima is None or ultima < timezone.now() - timedelta(days=GIORNI_LETTURA):
        voce("attenzione", "Registro identità non aggiornato",
             f"Ultima lettura degli account: {timezone.localtime(ultima):%d/%m/%Y %H:%M}." if ultima
             else "Il Registro identità non ha ancora letto nessun account.",
             "Controlla la pianificazione della lettura delle 05:50 nella Centrale di comando.")
    livello = "problema" if any(v["livello"] == "problema" for v in voci) else (
        "attenzione" if voci else "ok")
    return {"livello": livello, "voci": voci, "ultima_lettura": ultima}


SOFTWARE_MOSTRATI = 30


def _software_seguito(fornitore) -> list[dict]:
    """Programmi del Catalogo software di cui la ditta applica gli aggiornamenti, con le CVE che colpiscono oggi."""
    from urllib.parse import urlencode

    from security.models import SecurityCveImpact
    from security.services.cve_pannello import _impatti_programma

    righe = []
    for e in fornitore.software_seguiti.order_by("display_name", "inventory_key")[:SOFTWARE_MOSTRATI]:
        impatti = [i for i in _impatti_programma(e.inventory_key) if i.outcome == SecurityCveImpact.IMPACTS]
        righe.append({"nome": e.display_name or e.inventory_key, "versione_minima": e.min_version,
                      "cve": len({i.cve_id for i in impatti}), "pc": len({i.installation.host for i in impatti}),
                      "kev": len({i.cve_id for i in impatti if i.cve.kev}),
                      "url": f"{reverse('assets:software_catalog_detail')}?{urlencode({'k': e.inventory_key})}"})
    return righe


# ---------------------------------------------------------------------------
# Manutenzione
# ---------------------------------------------------------------------------

def dati_manutenzione(request, fornitore, oggi=None) -> dict:
    from assets.models import MaintenanceOccurrence, PeriodicCheckSession, SoftwareLicenseRenewal, SparePart
    from assets.registro_permessi import MODULO_MANUTENZIONE
    from assets.services.fornitore_manutenzione import rapporto_ditta
    from assets.services.visibilita import filtra_per_asset
    from tickets.models import StatoTicket
    from tickets.services.accesso import utente_puo_gestire_ticket

    oggi = oggi or timezone.localdate()
    r = rapporto_ditta(fornitore, oggi)

    # Ticket delegati alla ditta: si vedono solo quelli che la persona può gestire.
    chiusi_stati = (StatoTicket.CHIUSO, StatoTicket.ANNULLATO)
    delegati = fornitore.tickets_delegati.order_by("-created_at", "-pk")
    ticket_aperti = [t for t in delegati.exclude(stato__in=chiusi_stati) if utente_puo_gestire_ticket(request, t)]
    ticket_chiusi = [t for t in delegati.filter(stato__in=chiusi_stati) if utente_puo_gestire_ticket(request, t)]

    ricambi = SparePart.objects.filter(supplier=fornitore, is_active=True).order_by("code")
    sessioni, n_sessioni = [], 0
    if apre(request, "assets:periodic_check_list"):
        qs = PeriodicCheckSession.objects.filter(supplier=fornitore).select_related("check_type")
        n_sessioni = qs.count()
        sessioni = list(qs.order_by("-performed_on", "-pk")[:SESSIONI_MOSTRATE])
    rinnovi, n_rinnovi = [], 0
    if apre(request, "assets:software_license_list"):
        qs = SoftwareLicenseRenewal.objects.filter(supplier=fornitore).select_related("license")
        n_rinnovi = qs.count()
        rinnovi = list(qs.order_by("-renewed_on", "-pk")[:RINNOVI_MOSTRATI])

    # Manutenzioni ordinarie affidate alla ditta: la scadenza vive qui, non sull'OdL.
    ordinarie, n_ordinarie, n_ordinarie_ritardo = [], 0, 0
    if ing.puo_collegare_ordinaria(request):
        qs = filtra_per_asset(
            request, MaintenanceOccurrence.objects.filter(supplier=fornitore, status=MaintenanceOccurrence.STATUS_OPEN),
            MODULO_MANUTENZIONE,
        )
        n_ordinarie = qs.count()
        n_ordinarie_ritardo = qs.filter(due_date__lt=oggi).count()
        ordinarie = list(qs.select_related("plan", "asset", "work_order").annotate(n_ingressi=Count("ingressi_esterni"))
                         .order_by("due_date", "pk")[:ORDINARIE_MOSTRATE])

    vuota = not any((
        r.contracts, r.rules, r.verifications, r.workorders, ticket_aperti, ticket_chiusi,
        ricambi.exists(), sessioni, rinnovi, ordinarie,
    ))
    return {
        "r": r,
        "contratti_attivi": sum(1 for c in r.contracts if c.is_active),
        "piani_attivi": sum(1 for x in r.rules if x.is_active),
        "verifiche_attive": sum(1 for v in r.verifications if v.is_active),
        "chiusi_recenti": r.closed_wos[:CHIUSI_MOSTRATI],
        "ordinarie": ordinarie,
        "n_ordinarie": n_ordinarie,
        "n_ordinarie_ritardo": n_ordinarie_ritardo,
        "ticket_aperti": ticket_aperti,
        "ticket_chiusi": ticket_chiusi[:TICKET_CHIUSI_MOSTRATI],
        "n_ticket_chiusi": len(ticket_chiusi),
        "ricambi": list(ricambi[:RICAMBI_MOSTRATI]),
        "n_ricambi": ricambi.count(),
        "sessioni": sessioni,
        "n_sessioni": n_sessioni,
        "rinnovi": rinnovi,
        "n_rinnovi": n_rinnovi,
        "vuota": vuota,
        "oggi": oggi,
    }


# ---------------------------------------------------------------------------
# Multifunzioni e fatture copie (modulo Contatori)
# ---------------------------------------------------------------------------

def catalogo_codici() -> dict[str, str]:
    """Codici fornitore usati da Contatori: ``{codice: etichetta}``."""
    from contatori.models import Fattura, Macchina

    catalogo = dict(Macchina.Fornitore.choices)
    for codice in Fattura.objects.order_by().values_list("fornitore", flat=True).distinct():
        if codice:
            catalogo.setdefault(codice, codice)
    return catalogo


def mappa_codici() -> dict[str, int | None]:
    """``{codice: id fornitore HUB}``: prima la scelta fatta a mano, poi la stessa ragione
    sociale tra i fornitori attivi (un nome che corrisponde a più fornitori non collega)."""
    from anagrafica.models import Fornitore

    espliciti = dict(FornitoreContatori.objects.values_list("codice", "fornitore_id"))
    per_chiave: dict[str, int | None] = {}
    for pk, rs in Fornitore.objects.filter(is_active=True).values_list("pk", "ragione_sociale"):
        chiave = chiave_ditta(rs)
        if chiave:
            per_chiave[chiave] = None if chiave in per_chiave else pk
    return {
        codice: espliciti.get(codice) or per_chiave.get(chiave_ditta(etichetta))
        for codice, etichetta in catalogo_codici().items()
    }


def codici_del_fornitore(fornitore) -> list[dict]:
    catalogo = catalogo_codici()
    espliciti = set(FornitoreContatori.objects.filter(fornitore=fornitore).values_list("codice", flat=True))
    return [
        {"codice": codice, "etichetta": catalogo.get(codice, codice), "esplicito": codice in espliciti}
        for codice, fornitore_id in mappa_codici().items() if fornitore_id == fornitore.pk
    ]


def codici_da_scegliere(fornitore) -> list[dict]:
    """Codici che si possono collegare a questo fornitore, con l'eventuale fornitore attuale."""
    from anagrafica.models import Fornitore

    catalogo = catalogo_codici()
    mappa = mappa_codici()
    nomi = dict(Fornitore.objects.filter(pk__in=[v for v in mappa.values() if v]).values_list("pk", "ragione_sociale"))
    return [
        {"codice": codice, "etichetta": catalogo[codice], "attuale": nomi.get(fornitore_id, "")}
        for codice, fornitore_id in mappa.items() if fornitore_id != fornitore.pk
    ]


_GRAVITA = {"ok": 0, "warn": 1, "danger": 2}
_ESITI = {"ok": "OK", "warn": "Dati incompleti", "danger": "Da controllare"}


def dati_copie(fornitore) -> dict:
    from contatori import services as cs
    from contatori.models import Fattura, LetturaContatori, Macchina

    codici = codici_del_fornitore(fornitore)
    if not codici:
        return {"codici": [], "macchine": [], "fatture": [], "scoperti": [], "trimestri_con_esito": TRIMESTRI_CON_ESITO}
    valori = [c["codice"] for c in codici]
    macchine = list(Macchina.objects.filter(fornitore__in=valori).select_related("asset").order_by("reparto", "matricola"))
    fatture = list(Fattura.objects.filter(fornitore__in=valori).prefetch_related("righe").order_by("-periodo_al", "-pk"))

    fatturati = {f.trimestre for f in fatture}
    # Esito della riconciliazione fattura per fattura: la stessa funzione della pagina Riconciliazione.
    esiti: dict[int, dict] = {}
    for trimestre in sorted(fatturati, reverse=True)[:TRIMESTRI_CON_ESITO]:
        for gruppo in cs.riconcilia(trimestre)[1]["gruppi"]:
            esito = esiti.setdefault(gruppo["fattura"].pk, {"livello": "ok", "copie_in_eccesso": 0})
            if _GRAVITA.get(gruppo["livello"], 0) > _GRAVITA[esito["livello"]]:
                esito["livello"] = gruppo["livello"]
            esito["copie_in_eccesso"] += gruppo["copie_in_eccesso"]
    for f in fatture:
        esito = esiti.get(f.pk)
        f.esito_livello = esito["livello"] if esito else ""
        f.esito_label = _ESITI.get(esito["livello"], "") if esito else ""
        f.copie_in_eccesso = esito["copie_in_eccesso"] if esito else 0

    # Trimestri con letture delle macchine di questa ditta ma senza una sua fattura.
    scoperti: list[str] = []
    if fatturati:
        primo, corrente = min(fatturati), cs.trimestre_corrente()
        letti = (LetturaContatori.objects.filter(macchina__fornitore__in=valori).order_by()
                 .values_list("trimestre", flat=True).distinct())
        scoperti = sorted((t for t in set(letti) if primo <= t < corrente and t not in fatturati), reverse=True)
    return {
        "codici": codici,
        "macchine": macchine,
        "macchine_attive": sum(1 for m in macchine if m.attiva),
        "fatture": fatture,
        "da_controllare": sum(1 for f in fatture if f.esito_livello == "danger"),
        "scoperti": scoperti,
        "trimestri_con_esito": TRIMESTRI_CON_ESITO,
    }


# ---------------------------------------------------------------------------
# Scadenze della ditta
# ---------------------------------------------------------------------------

STATI_SCADENZA_FILTRABILI = ("scaduta", "in_scadenza")


def _stato_data(data, oggi) -> tuple[str, str]:
    if data < oggi:
        return "scaduta", "Scaduta"
    if data <= oggi + timedelta(days=GIORNI_PREAVVISO):
        return "in_scadenza", "In scadenza"
    return "ok", "Valida"


def dati_scadenze(request, fornitore, oggi=None) -> dict:
    oggi = oggi or timezone.localdate()
    dettaglio = reverse("fornitori:fornitore_detail", args=[fornitore.pk])
    voci: list[dict] = []

    def aggiungi(data, tipo, cosa, url, ingressi=None):
        stato, stato_label = _stato_data(data, oggi)
        voci.append({"data": data, "tipo": tipo, "cosa": cosa, "url": url, "stato": stato, "stato_label": stato_label,
                     "ingressi": ingressi})

    for d in documenti_con_scadenza(fornitore.documenti.filter(data_scadenza__isnull=False)):
        aggiungi(d.data_scadenza, "Documento", f"{d.get_tipo_display()} — {d.nome}", f"{dettaglio}#tab-docs")

    if apre(request, "assets:maintenance_suppliers"):
        from assets.models import AssistanceContract, PeriodicVerification

        url = reverse("assets:maintenance_supplier_detail", args=[fornitore.pk])
        for c in AssistanceContract.objects.filter(supplier=fornitore, is_active=True, end_date__isnull=False):
            aggiungi(c.end_date, "Contratto", c.title, url)
        for v in PeriodicVerification.objects.filter(supplier=fornitore, is_active=True,
                                                     next_verification_date__isnull=False):
            aggiungi(v.next_verification_date, "Verifica periodica", v.name, url)

    if ing.puo_collegare_ordinaria(request):
        from assets.models import MaintenanceOccurrence
        from assets.registro_permessi import MODULO_MANUTENZIONE
        from assets.services.visibilita import filtra_per_asset

        qs = filtra_per_asset(
            request, MaintenanceOccurrence.objects.filter(supplier=fornitore, status=MaintenanceOccurrence.STATUS_OPEN),
            MODULO_MANUTENZIONE,
        )
        for o in qs.select_related("plan", "asset").annotate(n_ingressi=Count("ingressi_esterni")):
            aggiungi(o.due_date, "Manutenzione", f"{o.plan.label} — {o.asset.name}",
                     reverse("assets:occurrence_complete", args=[o.pk]), o.n_ingressi)

    if ing.puo_collegare_scadenza_asset(request):
        from assets.models import AssetAdministrativeDeadline
        from assets.registro_permessi import MODULO_VERIFICHE
        from assets.services.visibilita import filtra_per_asset

        chiave = chiave_ditta(fornitore.ragione_sociale)
        # La ditta scelta sulla scadenza; per le vecchie righe senza ditta, l'ente con lo stesso nome.
        qs = filtra_per_asset(request, AssetAdministrativeDeadline.objects.filter(is_active=True)
                              .filter(Q(fornitore=fornitore) | (Q(fornitore__isnull=True) & ~Q(issuer=""))), MODULO_VERIFICHE)
        for d in qs.select_related("asset").annotate(n_ingressi=Count("ingressi_esterni")):
            if d.fornitore_id == fornitore.pk or (chiave and chiave_ditta(d.issuer) == chiave):
                aggiungi(d.due_date, d.get_deadline_type_display(), f"{d.title} — {d.asset.name}",
                         reverse("assets:asset_administrative_deadline_edit", args=[d.pk]), d.n_ingressi)

    from scadenzario.permessi import puo_vedere_scadenza

    for t in fornitore.tecnici.filter(attivo=True, attestati_fino_al__isnull=False):
        aggiungi(t.attestati_fino_al, "Attestati tecnico", t.nome, f"{dettaglio}#tab-tecnici")

    # Le attività senza data restano fuori: non hanno una scadenza da mostrare.
    for s in (fornitore.scadenze_generiche.filter(is_active=True, data_scadenza__isnull=False)
              .select_related("categoria").annotate(n_ingressi=Count("ingressi_esterni"))):
        if puo_vedere_scadenza(request, s):
            aggiungi(s.data_scadenza, "Scadenzario", s.titolo, reverse("scadenzario:scadenza_dettaglio", args=[s.pk]),
                     s.n_ingressi)

    voci.sort(key=lambda v: v["data"])
    return {
        "voci": voci,
        "n_scadute": sum(1 for v in voci if v["stato"] == "scaduta"),
        "n_in_scadenza": sum(1 for v in voci if v["stato"] == "in_scadenza"),
        "giorni_preavviso": GIORNI_PREAVVISO,
        "vede_ingressi": vede_ingressi(request),
    }


# ---------------------------------------------------------------------------
# Tecnici
# ---------------------------------------------------------------------------

@dataclass
class Tecnico:
    nome: str
    ingressi: int = 0
    minuti: int = 0
    ultimo: datetime | None = None
    dentro: bool = False
    interventi: list = field(default_factory=list)
    registro: object = None
    attestati_stato: str = ""
    attestati_label: str = ""

    @property
    def ore_label(self) -> str:
        return ing.ore_label(self.minuti) if self.minuti else "—"


def _locale(valore: datetime | None) -> datetime | None:
    """Gli orari del GuestPortal sono locali senza fuso: si confrontano così."""
    if valore is None or timezone.is_naive(valore):
        return valore
    return timezone.localtime(valore).replace(tzinfo=None)


def collegamenti_del_fornitore(fornitore):
    """Ingressi collegati a ticket, OdL, manutenzioni e scadenze della ditta: restano dopo la pulizia del GuestPortal."""
    return (
        IngressoIntervento.objects
        .filter(Q(fornitore=fornitore) | Q(ticket__delegato_fornitore=fornitore) | Q(work_order__supplier=fornitore)
                | Q(occorrenza__supplier=fornitore) | Q(scadenza__fornitore=fornitore)
                | Q(scadenza_asset__fornitore=fornitore) | Q(verifica__supplier=fornitore))
        .select_related("ticket", "work_order", "sessione_formazione", "occorrenza", "occorrenza__plan",
                        "occorrenza__asset", "scadenza_asset", "scadenza_asset__asset", "scadenza", "scadenza__categoria",
                        "verifica", "verifica__check_type", "verifica__check_type__system")
        .order_by("-ingresso", "-pk")
    )


def dati_tecnici(fornitore, oggi=None, *, vede_ingressi: bool = True) -> dict:
    """Registro del fornitore e, con ``vede_ingressi``, ingressi e ore di ciascuno."""
    oggi = oggi or timezone.localdate()
    configurato = gp.db_configurato()
    errore = ""
    righe_gp: list[gp.TecnicoDitta] = []
    troncato = False
    ingressi: list = []
    ingressi_troncati = False
    ditte: list[int] = []
    if configurato and vede_ingressi:
        try:
            ditte, nomi = ing.ditte_e_nomi(fornitore)
            righe_gp, troncato = gp.tecnici_ditta(ditte_gp=ditte, nomi=nomi)
            ingressi = gp.ingressi_ditta(
                ditte_gp=ditte, nomi=nomi, dal=oggi - timedelta(days=GIORNI_INGRESSI - 1), al=oggi,
                limite=INGRESSI_MOSTRATI + 1,
            )
            ingressi_troncati = len(ingressi) > INGRESSI_MOSTRATI
            ingressi = ingressi[:INGRESSI_MOSTRATI]
        except gp.GuestPortalNonConfigurato:
            configurato = False
        except gp.GuestPortalNonRaggiungibile:
            errore = "Il GuestPortal non risponde: si vedono solo gli ingressi già collegati agli interventi."

    per_chiave: dict[str, Tecnico] = {}
    for r in righe_gp:  # il GuestPortal può avere la stessa persona registrata più volte
        t = per_chiave.setdefault(chiave_tecnico(r.nome), Tecnico(nome=r.nome))
        t.ingressi += r.ingressi
        t.minuti += r.minuti
        t.dentro = t.dentro or r.dentro
        if r.ultimo and (t.ultimo is None or r.ultimo > t.ultimo):
            t.ultimo = r.ultimo

    collegati = list(collegamenti_del_fornitore(fornitore)) if vede_ingressi else []
    interventi = []
    for link in collegati:
        iv = ing.intervento_del_link(link)
        voce = {"link": link, "etichetta": iv.etichetta, "url": iv.url}
        interventi.append(voce)
        if not link.tecnico_nome:
            continue
        t = per_chiave.setdefault(chiave_tecnico(link.tecnico_nome), Tecnico(nome=link.tecnico_nome))
        t.interventi.append(voce)
        ingresso = _locale(link.ingresso)
        if ingresso and (t.ultimo is None or ingresso > t.ultimo):
            t.ultimo = ingresso

    # Il registro comanda: nome e dati sono i suoi, ingressi e ore si aggiungono se ci sono.
    tecnici = []
    for reg in fornitore.tecnici.all():
        t = per_chiave.pop(reg.chiave, None) or Tecnico(nome=reg.nome)
        t.nome, t.registro = reg.nome, reg
        if reg.attestati_fino_al and reg.attivo:  # chi non è attivo non ha più scadenze
            t.attestati_stato, t.attestati_label = _stato_data(reg.attestati_fino_al, oggi)
        tecnici.append(t)
    tecnici.sort(key=lambda t: (t.registro.attivo, t.dentro, t.ultimo or datetime.min), reverse=True)
    da_registrare = sorted(
        (t for t in per_chiave.values() if nome_registrabile(t.nome)),
        key=lambda t: (t.dentro, t.ultimo or datetime.min), reverse=True,
    )
    return {
        "vede_ingressi": vede_ingressi,
        "da_registrare": da_registrare,
        "n_attivi": sum(1 for t in tecnici if t.registro.attivo),
        "configurato": configurato,
        "errore": errore,
        "tecnici": tecnici,
        "troncato": troncato,
        "limite": gp.TECNICI_MAX_RIGHE,
        "n_dentro": sum(1 for t in [*tecnici, *da_registrare] if t.dentro),
        "ingressi": ingressi,
        "ingressi_troncati": ingressi_troncati,
        "ingressi_mostrati": INGRESSI_MOSTRATI,
        "giorni_ingressi": GIORNI_INGRESSI,
        "interventi": interventi[:INTERVENTI_MOSTRATI],
        "n_interventi": len(interventi),
        "abbinata": bool(ditte),
    }


# ---------------------------------------------------------------------------
# Cruscotto: cosa guardare oggi
# ---------------------------------------------------------------------------

def ditte_attese(request, oggi=None) -> list:
    """Ditte attese con i documenti non in regola, per la pagina iniziale: stesso elenco degli avvisi."""
    if not apre(request, "assets:maintenance_suppliers"):
        return []
    from .requisiti import ditte_attese_non_in_regola

    return ditte_attese_non_in_regola(oggi)


def _anno_riepilogo(valore, oggi) -> int:
    anno = int(valore) if str(valore or "").isdigit() else oggi.year
    return anno if oggi.year - ANNI_RIEPILOGO < anno <= oggi.year else oggi.year


def dati_riepilogo(request, fornitore, anno=None, oggi=None) -> dict:
    """Un anno con questa ditta, da guardare nel portale: conta quello che c'è, non dà giudizi.
    Ogni blocco segue il permesso del modulo da cui vengono i dati, come le altre schede."""
    from django.db.models import Avg, Sum

    from anagrafica.models import FornitoreOrdine

    from .requisiti import stato_fornitore

    oggi = oggi or timezone.localdate()
    anno = _anno_riepilogo(anno, oggi)
    visibili = sezioni_visibili(request)
    dati: dict = {
        "anno": anno,
        "anni": [oggi.year - i for i in range(ANNI_RIEPILOGO)],
        "requisiti": stato_fornitore(fornitore, oggi),
    }

    ordini = fornitore.ordini.filter(data_ordine__year=anno).exclude(stato=FornitoreOrdine.STATO_ANNULLATO)
    dati["ordini"] = {"n": ordini.count(), "importo": ordini.aggregate(t=Sum("importo"))["t"] or 0}
    valutazioni = fornitore.valutazioni.filter(data__year=anno)
    medie = valutazioni.aggregate(q=Avg("qualita"), p=Avg("puntualita"), c=Avg("comunicazione"))
    dati["valutazioni"] = {"n": valutazioni.count(), **medie}

    if visibili[SEZIONE_MANUTENZIONE]:
        dati["manutenzione"] = _riepilogo_manutenzione(request, fornitore, anno, oggi)
    if visibili[SEZIONE_COPIE]:
        from contatori.models import Fattura

        codici = [c["codice"] for c in codici_del_fornitore(fornitore)]
        if codici:
            dati["n_fatture_copie"] = Fattura.objects.filter(fornitore__in=codici, data__year=anno).count()
    if vede_ingressi(request):
        dati["presenze"] = _riepilogo_presenze(fornitore, anno, oggi)
    if apre(request, "rilevazione_incidenti:lista"):
        # Eventi di sicurezza sul lavoro con la ditta coinvolta (Rilevazione incidenti, archivio locale).
        dati["eventi_hse"] = list(fornitore.rilevazioni_hse.filter(data_segnalazione__year=anno)
                                  .order_by("-data_segnalazione").only("id", "tipologia_scheda", "data_segnalazione", "reparto"))
    return dati


def _riepilogo_manutenzione(request, fornitore, anno: int, oggi) -> dict:
    from decimal import Decimal

    from assets.models import MaintenanceOccurrence, PeriodicCheckSession
    from assets.registro_permessi import MODULO_MANUTENZIONE
    from assets.services.fornitore_manutenzione import rapporto_ditta
    from assets.services.visibilita import filtra_per_asset
    from tickets.models import StatoTicket
    from tickets.services.accesso import utente_puo_gestire_ticket

    r = rapporto_ditta(fornitore, oggi)
    chiusi = [wo for wo in r.closed_wos if wo.closed_at and timezone.localtime(wo.closed_at).year == anno]
    costi = [wo.resolved_total_cost_eur or Decimal("0") for wo in chiusi]
    esito = {
        "odl_chiusi": len(chiusi),
        "odl_aperti": len(r.open_wos),
        "costo": sum(costi, Decimal("0")),
        "odl_con_costo": sum(1 for c in costi if c > 0),
    }
    ticket = [t for t in fornitore.tickets_delegati.exclude(stato=StatoTicket.ANNULLATO)
              if timezone.localtime(t.created_at).year == anno and utente_puo_gestire_ticket(request, t)]
    esito["ticket"] = len(ticket)
    esito["ticket_chiusi"] = sum(1 for t in ticket if t.stato == StatoTicket.CHIUSO)
    if ing.puo_collegare_ordinaria(request):
        eseguite = list(filtra_per_asset(
            request,
            MaintenanceOccurrence.objects.filter(
                supplier=fornitore, status=MaintenanceOccurrence.STATUS_DONE, completed_on__year=anno,
            ),
            MODULO_MANUTENZIONE,
        ).values_list("completed_on", "due_date"))
        esito["ordinarie"] = len(eseguite)
        esito["ordinarie_in_ritardo"] = sum(1 for fatta, dovuta in eseguite if fatta > dovuta)
    if apre(request, "assets:periodic_check_list"):
        esito["verifiche"] = PeriodicCheckSession.objects.filter(supplier=fornitore, performed_on__year=anno).count()
    return esito


def _riepilogo_presenze(fornitore, anno: int, oggi) -> dict:
    """Ore in azienda degli ingressi collegati: un ingresso su due interventi vale una volta sola."""
    inizio = timezone.make_aware(datetime(anno, 1, 1))
    fine = timezone.make_aware(datetime(anno + 1, 1, 1))
    collegati: dict[int, IngressoIntervento] = {}
    for link in IngressoIntervento.objects.filter(fornitore=fornitore, ingresso__gte=inizio, ingresso__lt=fine):
        collegati.setdefault(link.visita_gp_id, link)
    minuti = sum(c.durata_minuti or 0 for c in collegati.values())
    tecnici = {chiave_tecnico(c.tecnico_nome) for c in collegati.values() if c.tecnico_nome}
    esito = {
        "collegati": len(collegati),
        "ore_label": ing.ore_label(minuti),
        "tecnici": len(tecnici),
        "totali": None,
        "totali_troncati": False,
    }
    # Dal GuestPortal solo il totale: quello che è già stato cancellato per GDPR non si conta.
    if gp.db_configurato():
        try:
            ditte_gp, nomi = ing.ditte_e_nomi(fornitore)
            ingressi = gp.ingressi_ditta(ditte_gp=ditte_gp, nomi=nomi, dal=inizio.date(),
                                         al=min(oggi, (fine - timedelta(days=1)).date()),
                                         limite=INGRESSI_RIEPILOGO_MAX)
        except (gp.GuestPortalNonConfigurato, gp.GuestPortalNonRaggiungibile):
            pass
        else:
            esito["totali"] = len(ingressi)
            esito["totali_troncati"] = len(ingressi) >= INGRESSI_RIEPILOGO_MAX
    return esito


def lavori_affidati_aperti(oggi) -> int:
    """Ticket delegati, manutenzioni dei piani entro 30 giorni e vecchi OdL ancora aperti, con una ditta."""
    from assets.models import MaintenanceOccurrence, WorkOrder
    from tickets.models import StatoTicket, Ticket

    ticket = Ticket.objects.filter(
        delegato_fornitore__isnull=False,
        stato__in=(StatoTicket.APERTA, StatoTicket.IN_CARICO, StatoTicket.IN_ATTESA),
    ).count()
    occorrenze = MaintenanceOccurrence.objects.filter(
        Q(supplier__isnull=False) | Q(assignment__supplier__isnull=False) | Q(plan__default_supplier__isnull=False),
        status=MaintenanceOccurrence.STATUS_OPEN, due_date__lte=oggi + timedelta(days=GIORNI_PREAVVISO),
        work_order__isnull=True,
    ).count()
    # Un OdL nato da un ticket e' lo stesso lavoro: si conta una volta sola.
    odl = WorkOrder.objects.filter(
        status=WorkOrder.STATUS_OPEN, supplier__isnull=False, ticket__isnull=True).count()
    return ticket + occorrenze + odl


def da_guardare(request, oggi=None) -> list[dict]:
    """Voci con qualcosa da fare, per la pagina iniziale: solo quelle con almeno un elemento."""
    from anagrafica.models import Fornitore

    from .requisiti import ESITO_IN_SCADENZA, ESITO_NON_IN_REGOLA, stati_per_fornitori

    oggi = oggi or timezone.localdate()
    base = reverse("fornitori:fornitori_list")
    stati = stati_per_fornitori(
        Fornitore.objects.filter(is_active=True, accede_in_sede=True).values_list("pk", flat=True)
    ).values()
    voci = [
        {"n": sum(1 for s in stati if s.esito == ESITO_NON_IN_REGOLA), "livello": "danger",
         "testo": "ditte in sede con documenti non in regola", "url": f"{base}?requisiti={ESITO_NON_IN_REGOLA}"},
        {"n": sum(1 for s in stati if s.esito == ESITO_IN_SCADENZA), "livello": "warn",
         "testo": f"ditte in sede con documenti in scadenza entro {GIORNI_PREAVVISO} giorni",
         "url": f"{base}?requisiti={ESITO_IN_SCADENZA}"},
    ]
    if apre(request, "assets:maintenance_suppliers"):
        from assets.models import AssistanceContract

        voci.append({
            "n": lavori_affidati_aperti(oggi),
            "livello": "info", "testo": "lavori aperti affidati a una ditta (ticket e manutenzioni)",
            "url": reverse("assets:maintenance_suppliers"),
        })
        voci.append({
            "n": AssistanceContract.objects.filter(
                is_active=True, end_date__isnull=False, end_date__lte=oggi + timedelta(days=GIORNI_PREAVVISO),
            ).count(),
            "livello": "warn", "testo": f"contratti di assistenza scaduti o in scadenza entro {GIORNI_PREAVVISO} giorni",
            "url": reverse("assets:assistance_contract_list"),
        })
    return [v for v in voci if v["n"]]
