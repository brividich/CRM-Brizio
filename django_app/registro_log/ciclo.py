"""Ciclo di controllo del Registro accessi (schedule ``registro_log_ciclo``, ogni 5 minuti).

Gira nel qcluster, non nel raccoglitore: se il raccoglitore si ferma, qui ce ne si accorge.

1. Raccoglitore vivo? Se non dà segnali da oltre 5 minuti si apre l'interruzione
   «Raccoglitore fermo»; si chiude da sola quando riparte.
2. Fonti mute: nessun messaggio oltre la soglia della fonte → «Fonte senza messaggi».
3. Sigilli: i giorni conclusi ricevono il sigillo (il giorno ancora aperto dal raccoglitore no).
4. Una volta al giorno: verifica a rotazione dell'archivio, copia nella seconda destinazione,
   conservazione (file oltre i mesi scelti, mai meno di 6).
5. SOC: gli eventi importanti e le interruzioni diventano eventi del SOC (``registro_log``),
   che li trasforma in alert secondo gli interruttori di Impostazioni › Avvisi e automatismi.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, time, timedelta
from time import monotonic

from django.db.models import Count
from django.utils import timezone

from . import archivio
from .raccoglitore import apri_interruzione, chiudi_interruzioni

logger = logging.getLogger(__name__)

BATTITO_VECCHIO_MINUTI = 5
CHIAVE_GIORNALIERO = "registro_log.ultimo_giro_giornaliero"
CHIAVE_GIORNALIERO_PASSI = "registro_log.giornaliero.passi"
PASSI_PESANTI = {"portale", "copia_oraria", "sigilli"}
PASSO_LENTO_SECONDI = 20
# Verifica dell'archivio: quanto può durare in un giro. Il lavoro ha 590 s: il resto serve al file in corso (un giorno dei
# PC sono milioni di righe) e ai sigilli. Quello che manca si riprende al giro dopo, 5 minuti più tardi.
VERIFICA_SECONDI = 120
EVENT_TYPE = "registro_log"
SOURCE_NAME = "Registro accessi (log dei server)"


def battito() -> dict:
    from .models import StatoRaccoglitore

    s = StatoRaccoglitore.objects.filter(pk=1).first()
    at = s.battito_il if s else None
    vivo = bool(at and timezone.now() - at <= timedelta(minutes=BATTITO_VECCHIO_MINUTI))
    return {"stato": s, "at": at, "vivo": vivo}


def controlla_raccoglitore() -> dict:
    from .models import Interruzione

    b = battito()
    if b["vivo"]:
        stato = b["stato"]
        ripartito = stato.avviato_il if stato and stato.avviato_il else timezone.now()
        Interruzione.objects.filter(fonte_id__isnull=True, motivo="raccoglitore_fermo", al__isnull=True).update(al=ripartito)
    elif b["at"] is not None:
        aperta = apri_interruzione(None, "raccoglitore_fermo", "Il raccoglitore non dà segnali di vita: nessun log "
                                   "viene ricevuto né archiviato finché non riparte.")
        if aperta.dal > b["at"]:
            aperta.dal = b["at"]
            aperta.save(update_fields=["dal"])
    return {"vivo": b["vivo"]}


def controlla_fonti() -> dict:
    from .models import FonteLog

    ora = timezone.now()
    mute = 0
    for f in FonteLog.objects.filter(attiva=True):
        riferimento = f.ultimo_evento_il or f.creata_il
        if f.silenzio_max_ore and riferimento and ora - riferimento > timedelta(hours=f.silenzio_max_ore):
            apri_interruzione(f, "fonte_muta", f"Nessun messaggio da oltre {f.silenzio_max_ore} ore.")
            mute += 1
        else:
            chiudi_interruzioni(f, "fonte_muta", f.ultimo_evento_il or ora)
    return {"mute": mute}


def _passi_fatti(oggi: str) -> dict:
    from core.models import SiteConfig

    try:
        dati = json.loads(SiteConfig.get(CHIAVE_GIORNALIERO_PASSI, "") or "{}")
    except ValueError:
        return {}
    return dati.get("fatti") or {} if dati.get("giorno") == oggi else {}


def giornaliero(forza: bool = False) -> dict | None:
    from core.models import SiteConfig

    oggi = timezone.localdate().isoformat()
    if not forza and (SiteConfig.get(CHIAVE_GIORNALIERO, "") == oggi or timezone.localtime().hour < 1):
        return None
    # Ogni passo finito resta annotato: se il lavoro viene interrotto, il giro dopo riprende da quello che manca.
    fatti = {} if forza else _passi_fatti(oggi)

    def annota() -> None:
        SiteConfig.objects.update_or_create(chiave=CHIAVE_GIORNALIERO_PASSI, defaults={
            "valore": json.dumps({"giorno": oggi, "fatti": fatti}, default=str)})

    def verifica() -> dict:
        def salva(parziale: dict) -> None:
            fatti["verifica_parziale"] = parziale
            annota()

        return archivio.verifica_a_rotazione(secondi=None if forza else VERIFICA_SECONDI,
                                             stato=fatti.get("verifica_parziale"), salva=salva)

    for nome, passo in (("copia", archivio.copia_mancanti), ("conservazione", archivio.applica_conservazione),
                        ("diario", pulisci_diario), ("consultazioni", _pulisci_consultazioni), ("esterne", _pulisci_esterne),
                        ("verifica", verifica)):
        if nome in fatti:
            continue
        logger.info("Registro accessi: giro giornaliero, passo %s avviato", nome)
        esito_passo = passo()
        if nome == "verifica" and esito_passo.get("restano"):
            logger.info("Registro accessi: verifica dell'archivio, %s sigilli fatti e %s da fare al prossimo giro",
                        esito_passo["verificati"], esito_passo["restano"])
            return {**fatti, "verifica": esito_passo}
        fatti[nome] = esito_passo
        fatti.pop(f"{nome}_parziale", None)
        annota()
    esito = fatti
    SiteConfig.objects.update_or_create(chiave=CHIAVE_GIORNALIERO, defaults={"valore": oggi})
    from .raccoglitore import registra_attivita

    v, c, k = esito["verifica"], esito["copia"], esito["conservazione"]
    rotti, saltati = v.get("rotti") or [], v.get("saltati") or []
    registra_attivita(
        "giornaliero", esito="errore" if rotti or saltati or c.get("errori") else "ok",
        messaggio=(f"Verificati {v.get('verificati', 0)} sigilli" + (f", NON integri: {', '.join(str(g) for g in rotti)}" if rotti else "")
                   + (f", {len(saltati)} saltati perché la verifica si è interrotta a metà" if saltati else "")
                   + f"; copiati {c.get('copiati', 0)}" + (f" ({c['errori']} non riusciti)" if c.get("errori") else "")
                   + f"; conservazione: {k.get('giorni_eliminati', 0)} giorni eliminati; diario: {esito['diario']} righe vecchie tolte."))
    return esito


def giorni_senza_giornaliero(oggi=None) -> int | None:
    """Da quanti giorni il giro giornaliero (verifica, copia, conservazione) non arriva in fondo. None = mai finito."""
    from datetime import date

    from core.models import SiteConfig

    try:
        ultimo = date.fromisoformat(SiteConfig.get(CHIAVE_GIORNALIERO, "") or "")
    except ValueError:
        return None
    return ((oggi or timezone.localdate()) - ultimo).days


def _pulisci_consultazioni() -> int:
    from .consultazioni import pulisci

    return pulisci()


def _pulisci_esterne() -> int:
    from .esterni import pulisci

    return pulisci()


def _accoda_hub() -> dict:
    """Operazioni amministrative del portale (core.AuditLog) verso il registro, se c'è la fonte NOVICROM HUB."""
    from .esterni import accoda_hub

    return {"righe": accoda_hub()}


def pulisci_diario() -> int:
    """Toglie dal diario della raccolta le righe più vecchie di ``AttivitaRaccolta.GIORNI_TENUTI`` giorni."""
    from .models import AttivitaRaccolta

    limite = timezone.now() - timedelta(days=AttivitaRaccolta.GIORNI_TENUTI)
    tolte = 0
    while True:
        ids = list(AttivitaRaccolta.objects.filter(quando__lt=limite).values_list("pk", flat=True)[:5000])
        if not ids:
            return tolte
        tolte += AttivitaRaccolta.objects.filter(pk__in=ids).delete()[0]


# ── SOC ──────────────────────────────────────────────────────────────────────


def _soc_source():
    from security.models import SecuritySource, SourceType

    source, _ = SecuritySource.objects.get_or_create(
        name=SOURCE_NAME, defaults={"source_type": SourceType.API, "vendor": "novicrom"},
    )
    return source


def _evento_soc(source, motivo: str, titolo: str, severita: str, chiave: str, quando, payload: dict) -> bool:
    from security.models import SecurityEventRecord
    from security.services.dedup import make_hash

    dedup = make_hash(source.pk, EVENT_TYPE, chiave)
    if SecurityEventRecord.objects.filter(source=source, event_type=EVENT_TYPE, dedup_hash=dedup).exists():
        return False
    SecurityEventRecord.objects.create(
        source=source, event_type=EVENT_TYPE, severity=severita, occurred_at=quando, fingerprint=dedup,
        dedup_hash=dedup, payload={"motivo": motivo, "titolo": titolo[:300], **payload},
    )
    return True


ALERT_CATEGORIE = {
    # categoria → (interruttore in soc_settings, severità dell'alert)
    "registro_cancellato": ("registro.alert.registro_cancellato", "high"),
    "audit_modificato": ("registro.alert.audit_modificato", "high"),
    "gruppo_privilegiato": ("registro.alert.gruppo_privilegiato", "high"),
    "account_creato": ("registro.alert.account_creato", "medium"),
    "account_bloccato": ("registro.alert.account_bloccato", "medium"),
    "servizio_installato": ("registro.alert.servizio_installato", "medium"),
    "configurazione": ("registro.alert.configurazione", "medium"),
    "criteri_dominio": ("registro.alert.criteri_dominio", "high"),
    "accesso_insolito": ("registro.alert.accesso_insolito", "medium"),
}
# Accessi che contano per «fuori orario» e «senza nomina».
CATEGORIE_ACCESSO = ("accesso", "accesso_privilegiato")

# Analisi SOC 14/12/2026 (docs/soc/analisi_30gg, blocco 3). Le soglie vengono da lì.
# Criteri di audit: un alert per macchina e giorno con il contatore; sui PC si chiude da solo dopo 24 h senza eventi.
AUDIT_ORE_QUIETE = 24
# «Instabile»: criteri di audit cambiati in almeno 3 giorni diversi negli ultimi 7.
AUDIT_INSTABILE_GIORNI, AUDIT_INSTABILE_FINESTRA = 3, 7
# Servizio installato: alert solo su DC/server e solo se nel parco non si è visto negli ultimi 30 giorni.
SERVIZIO_GIORNI_NOTO = 30
# Criteri di dominio cambiati = padre: servizi, gruppi privilegiati e account nuovi sullo stesso DC entro 1 h
# finiscono nello stesso alert.
CASCATA_DOMINIO = ("servizio_installato", "gruppo_privilegiato", "account_creato")
CASCATA_FINESTRA = timedelta(hours=1)
_SERVIZIO_NOME = re.compile(r"«(.+?)»")


def _nome_servizio(descrizione: str) -> str:
    m = _SERVIZIO_NOME.search(descrizione or "")
    return m.group(1).strip() if m else ""


def _servizio_noto(ev) -> bool:
    """Lo stesso servizio si è già visto installare nel parco negli ultimi 30 giorni (su qualsiasi macchina)."""
    from .models import EventoRegistro

    nome = _nome_servizio(ev.descrizione)
    if not nome:
        return False
    return EventoRegistro.objects.filter(
        categoria="servizio_installato", id__lt=ev.pk, quando__gte=ev.quando - timedelta(days=SERVIZIO_GIORNI_NOTO),
        descrizione__contains=f"«{nome}»").exists()


def _padre_dominio(ev):
    """Il primo cambio dei criteri di dominio sulla stessa macchina entro un'ora dall'evento (o None)."""
    from .models import EventoRegistro

    if not ev.host:
        return None
    return (EventoRegistro.objects.filter(categoria="criteri_dominio", host__iexact=ev.host,
                                          quando__gte=ev.quando - CASCATA_FINESTRA, quando__lte=ev.quando + CASCATA_FINESTRA)
            .order_by("quando", "id").first())


def _audit_consolidato(source, gruppi: dict, server: set) -> int:
    """Un evento SOC per macchina e giorno a ogni giro, tutti sullo stesso alert, con il contatore del giorno."""
    from security.models import Severity

    from .models import EventoRegistro

    creati = 0
    for (host, giorno), eventi in gruppi.items():
        primo = eventi[0]
        sul_server = any(e.fonte_id in server for e in eventi)
        inizio = timezone.make_aware(datetime.combine(giorno, time.min))
        nel_giorno = EventoRegistro.objects.filter(categoria="audit_modificato", host__iexact=host,
                                                   quando__gte=inizio, quando__lt=inizio + timedelta(days=1)).count()
        da = timezone.localtime() - timedelta(days=AUDIT_INSTABILE_FINESTRA)
        giorni = {timezone.localtime(q).date() for q in EventoRegistro.objects.filter(
            categoria="audit_modificato", host__iexact=host, quando__gte=da).values_list("quando", flat=True)}
        instabile = len(giorni) >= AUDIT_INSTABILE_GIORNI
        nome = primo.host or primo.fonte_nome
        titolo = (f"Criteri di audit modificati su {nome}: {max(nel_giorno, len(eventi))} eventi il {giorno:%d/%m/%Y}"
                  + (f" (instabile: {len(giorni)} giorni negli ultimi {AUDIT_INSTABILE_FINESTRA})" if instabile else ""))
        creati += _evento_soc(
            source, "audit_modificato", titolo, Severity.HIGH if sul_server else Severity.MEDIUM,
            f"audit|{host}|{giorno:%Y%m%d}|{primo.pk}", primo.quando, {
                "evento_id": primo.pk, "host": primo.host, "account": primo.account, "categoria": "audit_modificato",
                "fonte": primo.fonte_nome, "eventi": len(eventi), "eventi_giorno": nel_giorno, "server": sul_server,
                "instabile": instabile, "alert_chiave": f"audit|{host}|{giorno:%Y%m%d}", "aggiorna_titolo": True,
            })
    return creati


def chiudi_alert_rientrati(source) -> int:
    """Interruzione chiusa (raccolta ripresa) o audit di un PC fermo da 24 h → alert risolto dal sistema."""
    from security.models import SecurityAlert
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert

    from .models import Interruzione

    chiusi = 0
    ora = timezone.now()
    from django.db.models import Q

    attivi = (SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__isnull=False)
              .filter(Q(title__startswith="Registro accessi:") | Q(title__startswith="Criteri di audit modificati su"))
              .select_related("event"))
    for alert in attivi:
        p = alert.event.payload or {}
        if p.get("motivo") == "interruzione" and p.get("interruzione_id"):
            i = Interruzione.objects.filter(pk=p["interruzione_id"]).first()
            if i and i.al:
                resolve_alert(alert, f"La raccolta è ripresa il {timezone.localtime(i.al):%d/%m/%Y %H:%M}.",
                              evidence_event=alert.event, rule_code="registro_interruzione_rientrata")
                chiusi += 1
        elif (p.get("motivo") == "audit_modificato" and p.get("alert_chiave") and not p.get("server")
              and alert.event.occurred_at < ora - timedelta(hours=AUDIT_ORE_QUIETE)):
            resolve_alert(alert, f"Nessun cambio dei criteri di audit da {AUDIT_ORE_QUIETE} ore su questo PC.",
                          evidence_event=alert.event, rule_code="registro_audit_quieto")
            chiusi += 1
    from .firebox_soc import chiudi_rientrati

    return chiusi + chiudi_rientrati(source)


def invia_al_soc() -> dict:
    """Eventi e interruzioni nuove → eventi del SOC. Senza interruttore generale non fa nulla."""
    from security.models import Severity
    from security.services import soc_settings

    from . import regole
    from .models import EventoRegistro, FonteLog, Interruzione, SigilloGiorno

    if not soc_settings.value("registro.alert.attivo"):
        return {"attivo": False}
    source = _soc_source()
    creati = 0
    nuovi = list(EventoRegistro.objects.filter(inviato_soc=False).order_by("id")[:5000])
    from .silenzi import regole_in_vigore, silenziato

    regole_s = regole_in_vigore()
    from .silenzi import SOLO_SENZA_ADS, amministratori

    ads = amministratori() if any(r.categoria in SOLO_SENZA_ADS for r in regole_s) else set()
    server = set(FonteLog.objects.filter(ruolo__in=("dc", "server")).values_list("pk", flat=True))
    senza_nomina = set()
    if soc_settings.value("registro.alert.senza_nomina") and any(e.privilegiato for e in nuovi):
        from .raccoglitore import privilegiati_senza_nomina

        senza_nomina = privilegiati_senza_nomina()
    audit: dict = {}
    firewall: list = []
    for ev in nuovi:
        if ev.categoria in regole.CATEGORIE_RISERVATE:
            # Eventi sull'attività delle persone: al SOC va solo la chiavetta su un server, senza dettagli.
            if ev.categoria == "usb_collegato" and ev.fonte_id in server and soc_settings.value("registro.alert.usb_server"):
                creati += _evento_soc(source, "usb_server", f"Dispositivo USB collegato al server {ev.host or ev.fonte_nome}",
                                      Severity.HIGH, f"usb|{ev.pk}", ev.quando, {"host": ev.host, "fonte": ev.fonte_nome})
            continue
        if regole_s and silenziato(regole_s, categoria=ev.categoria, account=ev.account, host=ev.host,
                                   descrizione=ev.descrizione, privilegiato=ev.privilegiato,
                                   account_target=ev.account_target, ads=ads):
            continue  # silenziato dal Catalogo: nessun alert
        if ev.categoria in regole.CATEGORIE_FIREWALL:
            firewall.append(ev)  # firebox_soc: un alert per PC e giorno, tunnel, collegamenti, licenze
            continue
        regola = ALERT_CATEGORIE.get(ev.categoria)
        da_mandare = bool(regola and soc_settings.value(regola[0]))
        if da_mandare and ev.categoria == "audit_modificato":
            chiave = ((ev.host or ev.fonte_nome or "?").lower(), timezone.localtime(ev.quando).date())
            audit.setdefault(chiave, []).append(ev)
            continue
        padre = None
        if ev.fonte_id in server and ev.categoria in CASCATA_DOMINIO + ("criteri_dominio",):
            padre = _padre_dominio(ev)
        if da_mandare and ev.categoria == "servizio_installato" and padre is None:
            # Sui PC il servizio nuovo resta nel Registro accessi (report); al SOC solo se è un server e mai visto.
            da_mandare = ev.fonte_id in server and not _servizio_noto(ev)
        if not da_mandare and ev.privilegiato and ev.fuori_orario and ev.categoria in CATEGORIE_ACCESSO:
            da_mandare, regola = bool(soc_settings.value("registro.alert.fuori_orario")), (None, "low")
        nome = (ev.account or "").split("\\")[-1].split("@")[0].lower()
        if ev.privilegiato and ev.categoria in CATEGORIE_ACCESSO and nome in senza_nomina:
            # Un account nei gruppi privilegiati di AD che entra senza nomina di amministratore di sistema
            # (Garante §4.3): un alert al giorno per account.
            creati += _evento_soc(source, "senza_nomina", f"Accesso con privilegi di {ev.account} senza nomina di "
                                  f"amministratore di sistema ({ev.host or ev.fonte_nome})", Severity.MEDIUM,
                                  f"nomina|{nome}|{timezone.localtime(ev.quando):%Y%m%d}", ev.quando,
                                  {"evento_id": ev.pk, "account": ev.account, "host": ev.host, "categoria": ev.categoria})
        if da_mandare:
            from .spiegazioni import frase, spiegazione

            spiega = spiegazione(ev.categoria)
            extra = {"alert_chiave": f"dominio|{ev.host.lower()}|{padre.pk}"} if padre is not None else {}
            creati += _evento_soc(source, ev.categoria, frase(ev),
                                  getattr(Severity, regola[1].upper(), regola[1]), f"ev|{ev.pk}", ev.quando, {
                                      "evento_id": ev.pk, "host": ev.host, "account": ev.account,
                                      "ip": ev.ip_origine, "categoria": ev.categoria, "fonte": ev.fonte_nome,
                                      "descrizione": spiega["cosa"], "quando_normale": spiega["normale"],
                                      "cosa_fare": spiega["fare"], **extra,
                                  })
    creati += _audit_consolidato(source, audit, server)
    from . import firebox_soc

    creati += firebox_soc.invia(source, firewall) + firebox_soc.controlla_stati(source)
    if nuovi:
        EventoRegistro.objects.filter(pk__lte=nuovi[-1].pk, inviato_soc=False).update(inviato_soc=True)
    # Accessi falliti a raffica sullo stesso account (ultimi 15 minuti): si contano i tentativi, non gli eventi
    soglia = int(soc_settings.value("registro.alert.falliti_soglia") or 0)
    if soglia and soc_settings.value("registro.alert.falliti"):
        from . import tentativi

        da = timezone.now() - timedelta(minutes=tentativi.MINUTI)
        recenti = EventoRegistro.objects.filter(categoria="accesso_fallito", quando__gte=da)
        raffiche = (recenti.exclude(account="").values("account").annotate(n=Count("id")).filter(n__gte=soglia).order_by("account"))
        ora = timezone.localtime()
        for r in raffiche:
            n = tentativi.conta(recenti.filter(account=r["account"]).order_by("quando", "id").values_list("quando", "ip_origine"))
            if not tentativi.raffica(n, r["n"], soglia):
                continue
            quanti = f"{n} accessi" if n >= soglia else f"{r['n']} eventi di accesso"
            creati += _evento_soc(source, "falliti", f"{quanti} non riusciti in 15 minuti per l'account {r['account']}",
                                  Severity.MEDIUM, f"raffica|{r['account'].lower()}|{ora:%Y%m%d%H}", timezone.now(),
                                  {"account": r["account"], "tentativi": n, "eventi": r["n"]})
    # Accessi negati a raffica sulla stessa cartella condivisa (ultima ora): permessi sbagliati o qualcuno che prova
    soglia_share = int(soc_settings.value("registro.alert.share_soglia") or 0)
    if soglia_share and soc_settings.value("registro.alert.share_negate"):
        from .sezioni import share_negate_a_raffica

        ora = timezone.localtime()
        for r in share_negate_a_raffica(soglia_share):
            creati += _evento_soc(source, "share_negate", f"{r['n']} accessi negati in un'ora alla cartella condivisa "
                                  f"{r['share']} ({r['persone']} account)", Severity.MEDIUM,
                                  f"share|{r['share'].lower()}|{ora:%Y%m%d%H}", timezone.now(),
                                  {"share": r["share"], "tentativi": r["n"], "account": r["persone"]})
    # File eliminati o modificati a raffica dallo stesso account (furto, cancellazione, ransomware)
    soglia_file = int(soc_settings.value("registro.alert.file_soglia") or 0)
    if soglia_file and soc_settings.value("registro.alert.file_massivi"):
        da = timezone.now() - timedelta(minutes=10)
        ora = timezone.localtime()
        verbi = {"file_eliminato": "eliminati", "file_modificato": "modificati", "usb_file_scritto": "copiati su chiavetta"}
        for r in (EventoRegistro.objects.filter(categoria__in=tuple(verbi), quando__gte=da)
                  .exclude(account="").values("account", "categoria").annotate(n=Count("id")).filter(n__gte=soglia_file)):
            verbo = verbi[r["categoria"]]
            creati += _evento_soc(source, "file_massivi", f"{r['n']} file {verbo} in 10 minuti dall'account {r['account']}",
                                  Severity.HIGH, f"file|{r['categoria']}|{r['account'].lower()}|{ora:%Y%m%d%H}", timezone.now(),
                                  {"account": r["account"], "file": r["n"], "categoria": r["categoria"]})
    # Interruzioni e archivio
    if soc_settings.value("registro.alert.interruzioni"):
        for i in Interruzione.objects.filter(inviata_soc=False).order_by("id")[:200]:
            if i.motivo in ("raccoglitore_fermo", "fonte_muta", "errore_lettura", "eventi_persi"):
                creati += _evento_soc(source, "interruzione", f"Registro accessi: {i.get_motivo_display().lower()}"
                                      + (f" ({i.fonte_nome})" if i.fonte_nome else ""), Severity.MEDIUM,
                                      f"int|{i.pk}", i.dal, {"interruzione_id": i.pk, "dettaglio": i.dettaglio})
            Interruzione.objects.filter(pk=i.pk).update(inviata_soc=True)
        for s in SigilloGiorno.objects.filter(verifica_ok=False):
            creati += _evento_soc(source, "archivio", f"Archivio dei log non integro il {s.giorno:%d/%m/%Y} "
                                  f"(flusso {s.flusso}): {s.verifica_esito}",
                                  Severity.HIGH, f"sig|{s.pk}|{s.verificato_il:%Y%m%d}", timezone.now(),
                                  {"giorno": s.giorno.isoformat(), "flusso": s.flusso, "esito": s.verifica_esito})
    if creati:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    return {"eventi_soc": creati, "alert_rientrati": chiudi_alert_rientrati(source)}


CHIAVE_COPIA = "registro_log.copia.ultimo_giro"
MINUTI_COPIA = 60


def leggi_copia() -> dict:
    """Ultimo tentativo di seconda copia: ``{"il", "copiati", "errori", "restano", "errore"}`` (vuoto se mai)."""
    import json

    from core.models import SiteConfig

    try:
        return json.loads(SiteConfig.get(CHIAVE_COPIA, "") or "{}")
    except (TypeError, ValueError):
        return {}


def copia_oraria(forza: bool = False) -> dict | None:
    """Ogni ora, se ci sono sigilli da copiare: copia nella seconda destinazione e salva l'esito per le pagine.

    Il giro notturno resta; qui si evita che un giorno non copiato aspetti la notte dopo.
    """
    import json

    from core.models import SiteConfig

    from .models import SigilloGiorno

    ora = timezone.now()
    precedente = leggi_copia()
    if not forza and precedente.get("il"):
        from datetime import datetime

        try:
            if ora - datetime.fromisoformat(precedente["il"]) < timedelta(minutes=MINUTI_COPIA):
                return None
        except ValueError:
            pass
    coda = archivio.insiemi_sigilli()["da_copiare"]
    esito = archivio.copia_mancanti() if coda.exists() else {"copiati": 0, "errori": 0, "configurato": True}
    primo = SigilloGiorno.objects.filter(copia_il__isnull=True, eliminato_il__isnull=True).order_by("giorno", "flusso").first()
    dati = {"il": ora.isoformat(), "copiati": esito.get("copiati", 0), "errori": esito.get("errori", 0),
            "configurato": esito.get("configurato", True), "restano": coda.count(),
            "errore": (primo.copia_esito if primo and esito.get("errori") else "")[:500]}
    SiteConfig.set(CHIAVE_COPIA, json.dumps(dati, ensure_ascii=False), "Ultimo tentativo di seconda copia del Registro accessi")
    if dati["copiati"] or dati["errori"]:
        from .raccoglitore import registra_attivita

        registra_attivita("giornaliero", esito="errore" if dati["errori"] else "ok",
                          messaggio=f"Seconda copia (giro orario): copiati {dati['copiati']}, restano {dati['restano']}"
                                    + (f"; errore: {dati['errore'][:300]}" if dati["errore"] else "."))
    return dati


def segnala_cartelle_sensibili() -> dict:
    """Un amministratore che elimina file o cambia permessi in una cartella sensibile → alert del SOC (uno per evento)."""
    from core.models import SiteConfig
    from security.models import Severity
    from security.services import soc_settings

    from . import file_ads
    from .models import EventoRegistro

    chiave = "registro_log.cartelle_sensibili.ultimo_id"
    cartelle = file_ads.cartelle_sensibili()
    ultimo = EventoRegistro.objects.order_by("-id").values_list("id", flat=True).first() or 0
    grezzo = SiteConfig.get(chiave, "")  # vuoto = primo giro: si parte da adesso, niente alert sul passato
    dal = int(grezzo) if grezzo.isdigit() else None
    SiteConfig.set(chiave, str(ultimo), "Ultimo evento guardato per le cartelle sensibili del Registro accessi")
    if dal is None or not cartelle or not soc_settings.value("registro.alert.attivo")             or not soc_settings.value("registro.alert.cartelle_sensibili"):
        return {"attivo": bool(cartelle), "alert": 0}
    qs = EventoRegistro.objects.filter(id__gt=dal, id__lte=ultimo, categoria__in=file_ads.CATEGORIE_ALLARME_SENSIBILI).filter(
        file_ads.condizione_amministratori()).filter(file_ads.condizione_sensibili(cartelle))
    source = _soc_source()
    creati = 0
    for ev in qs.order_by("id")[:500]:
        cosa = "ha eliminato" if ev.categoria == "file_eliminato" else "ha cambiato i permessi di"
        creati += _evento_soc(source, "cartella_sensibile", f"{ev.account} {cosa} {ev.oggetto} (cartella sensibile, {ev.host})",
                              Severity.MEDIUM, f"sens|{ev.pk}", ev.quando,
                              {"evento_id": ev.pk, "account": ev.account, "host": ev.host, "categoria": ev.categoria})
    if creati:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    return {"attivo": True, "alert": creati}


def _sigilla() -> int:
    b = battito()
    aperto = b["stato"].giorno_corrente if b["vivo"] and b["stato"] else None
    sigillati = archivio.sigilla_mancanti(giorno_aperto=aperto)
    if sigillati:
        from .raccoglitore import registra_attivita

        for s in sigillati:
            giorno = getattr(s, "giorno", None)
            registra_attivita("sigillo", sistema=f"{giorno:%d/%m/%Y}" if giorno else "", righe=getattr(s, "righe", 0) or 0,
                              messaggio=f"Giorno chiuso e sigillato (flusso {getattr(s, 'flusso', '') or 'tutto'}): "
                                        f"{getattr(s, 'righe', 0) or 0} righe.")
    return len(sigillati)


def esegui() -> dict:
    """I passi veloci prima, i lavori sull'archivio per ultimi: se uno di questi non finisce nel tempo del lavoro,
    alert, promemoria e copie sono già partiti (dal 17/12/2026 in produzione non partivano più)."""
    from .models import Impostazioni

    if not Impostazioni.corrente().attivo:
        return {"attivo": False}
    from .firebox_soc import sincronizza_vpn
    from .letture import registra_ora
    from .promemoria import esegui as promemoria

    esito: dict = {"attivo": True}
    for nome, passo in (("raccoglitore", controlla_raccoglitore), ("fonti", controlla_fonti), ("vpn_firebox", sincronizza_vpn),
                        ("soc", invia_al_soc), ("righe_orarie", registra_ora), ("cartelle_sensibili", segnala_cartelle_sensibili),
                        ("promemoria", promemoria), ("portale", _accoda_hub), ("copia_oraria", copia_oraria),
                        ("sigilli", _sigilla), ("giornaliero", giornaliero)):
        esito[nome] = _passo(nome, passo)
    return esito


def _passo(nome: str, funzione):
    """Un passo del ciclo: gli errori non fermano gli altri; i passi lenti restano nel log con la durata."""
    if nome in PASSI_PESANTI:
        logger.info("Registro accessi: passo %s avviato", nome)
    inizio = monotonic()
    try:
        return funzione()
    except Exception as exc:  # noqa: BLE001 - i passi sono indipendenti
        logger.exception("Registro accessi: passo %s non riuscito", nome)
        return {"errore": str(exc)[:300]}
    finally:
        durata = monotonic() - inizio
        if durata >= PASSO_LENTO_SECONDI:
            logger.warning("Registro accessi: passo %s durato %.0f s", nome, durata)
