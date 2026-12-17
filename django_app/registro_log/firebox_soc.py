"""Firewall WatchGuard Firebox → SOC e storico VPN (Fase 3 dell'integrazione WatchGuard).

Le righe del Firebox riconosciute da :mod:`registro_log.regole_firebox` sono già nel catalogo del Registro;
qui diventano:

- **alert del SOC**, sullo stesso percorso degli altri eventi del Registro (evento ``registro_log`` con
  ``alert_chiave``: più eventi su un solo alert). Niente modelli nuovi nel SOC:

  * minacce per PC (IPS, antivirus, APT, botnet, DNSWatch; reputazione solo se accesa): un alert per
    PC + tipo + giorno, con il nome del PC preso da WatchGuard Endpoint Security o dal DHCP (solo lettura);
  * tunnel VPN tra sedi e interfacce del firewall giù da più di N minuti: alert che si chiude da solo
    quando arriva la riga «su»;
  * collegamenti internet (controllo del link, SD-WAN) e cluster: un alert per collegamento o per
    cluster al giorno, chiuso dopo 24 ore senza nuovi problemi o quando il collegamento torna su;
  * licenze e certificati scaduti o in scadenza (≤ 30 giorni): un alert per licenza al mese;
  * attacchi di rete respinti (flood, scansioni): un alert al giorno oltre la soglia, spento di serie.

- **storico VPN** (:class:`security.models.SecurityVpnAccess`) in tempo reale: login e logout di
  Mobile VPN with SSL e i rifiuti delle autenticazioni VPN, senza doppioni rispetto alle righe che
  arrivano il giorno dopo con i report CSV di WatchGuard Cloud (stesso utente, IP e ora entro
  ``VPN_TOLLERANZA``; vedi anche ``security.services.vpn_history``).
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from .regole_firebox import NOME_MINACCIA, TIPO_LINK, TIPO_TUNNEL, TIPO_VPN_SSL

logger = logging.getLogger(__name__)

TITOLO = "Firewall:"  # tutti gli alert di questo modulo: così si ritrovano per chiuderli
CATEGORIE_MINACCE = ("fw_intrusione", "fw_virus", "fw_apt", "fw_botnet", "fw_dnswatch", "fw_reputazione")
ORE_QUIETE = 24  # collegamenti e cluster: alert chiuso dopo 24 ore senza nuovi problemi
LICENZA_GIORNI_ALERT = 30  # promemoria di scadenza oltre questi giorni: solo nel catalogo
CHIAVE_VPN = "registro_log.vpn_firebox.ultimo_id"
VPN_GIORNI_PRIMO_GIRO = 7
VPN_LOTTO = 2000
VPN_SESSIONE_MAX = timedelta(hours=24)  # logout senza login entro 24 ore: ignorato


def _impostazione(chiave: str):
    from security.services import soc_settings

    return soc_settings.value(chiave)


def _intero(chiave: str, minimo: int = 1) -> int:
    try:
        return max(int(_impostazione(chiave) or 0), minimo)
    except (TypeError, ValueError):
        return minimo


# ── Chi è il PC ──────────────────────────────────────────────────────────────


def pc_da_ip(ip: str) -> dict:
    """Nome del PC e asset di un IP interno: WatchGuard Endpoint Security, poi DHCP/DNS. Solo lettura."""
    if not ip:
        return {}
    try:
        from security.models import WatchGuardDispositivo

        d = (WatchGuardDispositivo.objects.filter(ip=ip, presente=True).order_by("-letto_il")
             .values("host_display", "host", "hub_asset_id").first())
        if d:
            return {"pc": d["host_display"] or d["host"], "asset_id": d["hub_asset_id"], "pc_fonte": "WatchGuard"}
    except Exception:  # noqa: BLE001 - l'alert nasce anche senza nome
        logger.debug("Registro accessi: PC da WatchGuard non letto per %s", ip, exc_info=True)
    try:
        from assets.models import IndirizzoRete

        r = IndirizzoRete.objects.filter(ip=ip).values("nome_dhcp", "nomi_dns").first()
        if r and (r["nome_dhcp"] or r["nomi_dns"]):
            nome = (r["nome_dhcp"] or str(r["nomi_dns"]).split(",")[0].split()[0]).split(".")[0]
            return {"pc": nome, "asset_id": None, "pc_fonte": "DHCP/DNS"}
    except Exception:  # noqa: BLE001
        logger.debug("Registro accessi: PC da DHCP non letto per %s", ip, exc_info=True)
    return {}


# ── Alert ────────────────────────────────────────────────────────────────────


def _severita(gravita: str):
    from security.models import Severity

    return {"high": Severity.HIGH, "warning": Severity.MEDIUM}.get(gravita, Severity.LOW)


def _giorno(quando):
    return timezone.localtime(quando).date()


def _inizio(giorno):
    return timezone.make_aware(datetime.combine(giorno, time.min))


def _spiega(categoria: str) -> dict:
    from .spiegazioni import spiegazione

    s = spiegazione(categoria)
    return {"descrizione": s["cosa"], "quando_normale": s["normale"], "cosa_fare": s["fare"]}


def _minacce(source, eventi) -> int:
    from .ciclo import _evento_soc
    from .models import EventoRegistro

    if not _impostazione("registro.alert.fw_minacce"):
        return 0
    reputazione = bool(_impostazione("registro.alert.fw_reputazione"))
    soglia = _intero("registro.alert.fw_minacce_soglia")
    gruppi: dict = {}
    for ev in eventi:
        if ev.categoria in CATEGORIE_MINACCE and (reputazione or ev.categoria != "fw_reputazione"):
            gruppi.setdefault((ev.categoria, ev.ip_origine, _giorno(ev.quando)), []).append(ev)
    creati = 0
    for (categoria, ip, giorno), nuovi in gruppi.items():
        inizio = _inizio(giorno)
        del_giorno = EventoRegistro.objects.filter(categoria=categoria, ip_origine=ip, quando__gte=inizio,
                                                   quando__lt=inizio + timedelta(days=1))
        n = max(del_giorno.count(), len(nuovi))
        if n < soglia:
            continue
        gravita = "high" if any(e.gravita == "high" for e in nuovi) or del_giorno.filter(gravita="high").exists() else "warning"
        if categoria == "fw_reputazione":
            gravita = "info"
        cosa = list(dict.fromkeys(e.oggetto for e in nuovi if e.oggetto))[:5]
        pc = pc_da_ip(ip)
        chi = f"{pc['pc']} ({ip})" if pc.get("pc") else (ip or "indirizzo non indicato")
        ultimo = nuovi[-1]
        titolo = (f"{TITOLO} {NOME_MINACCIA[categoria].lower()} sul PC {chi}: {n} "
                  f"rilevament{'o' if n == 1 else 'i'} il {giorno:%d/%m/%Y}")
        creati += _evento_soc(source, categoria, titolo, _severita(gravita), f"fw|{categoria}|{ip}|{giorno:%Y%m%d}|{ultimo.pk}",
                              ultimo.quando, {
                                  "evento_id": ultimo.pk, "categoria": categoria, "ip": ip, "host": pc.get("pc", ""),
                                  "pc": pc.get("pc", ""), "asset_id": pc.get("asset_id"), "pc_fonte": pc.get("pc_fonte", ""),
                                  "account": ultimo.account, "fonte": ultimo.fonte_nome, "eventi_giorno": n,
                                  "minacce": cosa, "dettaglio_ultimo": ultimo.descrizione,
                                  "alert_chiave": f"fw|{categoria}|{ip or '?'}|{giorno:%Y%m%d}", "aggiorna_titolo": True,
                                  **_spiega(categoria),
                              })
    return creati


def _per_giorno(source, eventi, categoria: str, interruttore: str, motivo: str, titolo_fn, *, per_oggetto: bool,
                solo=lambda ev: True, solo_q: Q | None = None) -> int:
    """Un alert per (oggetto,) giorno con il contatore del giorno: collegamenti, cluster, attacchi."""
    from .ciclo import _evento_soc
    from .models import EventoRegistro

    if not _impostazione(interruttore):
        return 0
    gruppi: dict = {}
    for ev in eventi:
        if ev.categoria == categoria and solo(ev):
            gruppi.setdefault((ev.oggetto if per_oggetto else "", _giorno(ev.quando)), []).append(ev)
    creati = 0
    for (oggetto, giorno), nuovi in gruppi.items():
        inizio = _inizio(giorno)
        qs = EventoRegistro.objects.filter(categoria=categoria, quando__gte=inizio, quando__lt=inizio + timedelta(days=1))
        if per_oggetto:
            qs = qs.filter(oggetto=oggetto)
        n = max(qs.filter(solo_q or Q()).count(), len(nuovi))
        titolo, severita = titolo_fn(oggetto, giorno, n, nuovi)
        if not titolo:
            continue
        ultimo = nuovi[-1]
        creati += _evento_soc(source, motivo, titolo, severita, f"{motivo}|{oggetto}|{giorno:%Y%m%d}|{ultimo.pk}", ultimo.quando, {
            "evento_id": ultimo.pk, "categoria": categoria, "oggetto": oggetto, "host": ultimo.host, "ip": ultimo.ip_origine,
            "fonte": ultimo.fonte_nome, "eventi_giorno": n, "dettaglio_ultimo": ultimo.descrizione,
            "alert_chiave": f"{motivo}|{oggetto}|{giorno:%Y%m%d}", "aggiorna_titolo": True, **_spiega(categoria),
        })
    return creati


WAN_Q = Q(esito="ko", gravita__in=("warning", "high")) & ~Q(tipo_accesso=TIPO_LINK)


def _wan_evento(ev) -> bool:
    """Problemi dei collegamenti che non hanno una riga «su» (controllo del link, SD-WAN): un alert al giorno."""
    return ev.categoria == "fw_wan" and ev.esito == "ko" and ev.tipo_accesso != TIPO_LINK and ev.gravita in ("warning", "high")


def _licenze(source, eventi) -> int:
    from .ciclo import _evento_soc

    if not _impostazione("registro.alert.fw_licenze"):
        return 0
    creati = 0
    for ev in eventi:
        if ev.categoria != "fw_licenza":
            continue
        scaduta = ev.esito == "ko"
        if not scaduta and ev.quantita is not None and ev.quantita > LICENZA_GIORNI_ALERT:
            continue
        mese = timezone.localtime(ev.quando)
        chiave = f"fw_licenza|{ev.oggetto.lower()}|{'scaduta' if scaduta else 'scade'}|{mese:%Y%m}"
        from security.models import Severity

        creati += _evento_soc(source, "fw_licenza", f"{TITOLO} {ev.descrizione}", Severity.HIGH if scaduta else Severity.MEDIUM,
                              f"{chiave}|{ev.pk}", ev.quando, {
                                  "evento_id": ev.pk, "categoria": ev.categoria, "oggetto": ev.oggetto, "host": ev.host,
                                  "fonte": ev.fonte_nome, "giorni": ev.quantita, "alert_chiave": chiave,
                                  **_spiega("fw_licenza"),
                              })
    return creati


def invia(source, eventi) -> int:
    """Eventi nuovi del firewall (già filtrati dai silenzi del Catalogo) → eventi del SOC."""
    from security.models import Severity

    if not eventi:
        return 0
    creati = _minacce(source, eventi) + _licenze(source, eventi)

    def titolo_wan(oggetto, giorno, n, nuovi):
        return (f"{TITOLO} collegamento {oggetto or 'internet'} con problemi ({n} segnalazion{'e' if n == 1 else 'i'} "
                f"il {giorno:%d/%m/%Y}): {nuovi[-1].descrizione}"[:255], Severity.MEDIUM)

    def titolo_cluster(_oggetto, giorno, n, nuovi):
        return f"{TITOLO} cluster, {nuovi[-1].descrizione[:1].lower()}{nuovi[-1].descrizione[1:]} ({n} il {giorno:%d/%m/%Y})", Severity.MEDIUM

    soglia_attacchi = _intero("registro.alert.fw_attacchi_soglia")

    def titolo_attacchi(_oggetto, giorno, n, _nuovi):
        if n < soglia_attacchi:
            return "", None
        return f"{TITOLO} {n} attacchi di rete respinti il {giorno:%d/%m/%Y} (flood, scansioni, spoofing)", Severity.LOW

    creati += _per_giorno(source, eventi, "fw_wan", "registro.alert.fw_wan", "fw_wan", titolo_wan, per_oggetto=True,
                          solo=_wan_evento, solo_q=WAN_Q)
    creati += _per_giorno(source, eventi, "fw_cluster", "registro.alert.fw_cluster", "fw_cluster", titolo_cluster,
                          per_oggetto=False)
    creati += _per_giorno(source, eventi, "fw_attacco", "registro.alert.fw_attacchi", "fw_attacco", titolo_attacchi,
                          per_oggetto=False)
    return creati


# ── Stati: tunnel e interfacce giù da più di N minuti ────────────────────────

STATI = (
    # (motivo, categoria, tipo_accesso, interruttore, minuti, cosa)
    ("fw_tunnel", "vpn_tunnel", TIPO_TUNNEL, "registro.alert.fw_tunnel", "registro.alert.fw_tunnel_minuti", "tunnel VPN"),
    ("fw_link", "fw_wan", TIPO_LINK, "registro.alert.fw_wan", "registro.alert.fw_wan_minuti", "interfaccia"),
)


def _ultimi_per_oggetto(categoria: str, tipo: str, dal) -> dict:
    from .models import EventoRegistro

    ultimi: dict = {}
    for ev in (EventoRegistro.objects.filter(categoria=categoria, tipo_accesso=tipo, quando__gte=dal).exclude(oggetto="")
               .order_by("quando", "id").only("id", "quando", "esito", "oggetto", "host", "fonte_nome", "descrizione", "ip_origine")):
        stato = ultimi.setdefault(ev.oggetto, {"ultimo": None, "inizio_giu": None})
        if ev.esito == "ko":
            if stato["ultimo"] is None or stato["ultimo"].esito != "ko":
                stato["inizio_giu"] = ev
        stato["ultimo"] = ev
    return ultimi


def controlla_stati(source) -> int:
    """Tunnel o interfaccia la cui ultima riga è «giù» da più dei minuti impostati → alert (uno per caduta)."""
    from security.models import Severity

    from .ciclo import _evento_soc

    ora = timezone.now()
    creati = 0
    for motivo, categoria, tipo, interruttore, chiave_minuti, cosa in STATI:
        if not _impostazione(interruttore):
            continue
        minuti = _intero(chiave_minuti)
        for oggetto, stato in _ultimi_per_oggetto(categoria, tipo, ora - timedelta(days=7)).items():
            ultimo, inizio = stato["ultimo"], stato["inizio_giu"]
            if ultimo is None or ultimo.esito != "ko" or inizio is None or inizio.quando > ora - timedelta(minutes=minuti):
                continue
            giu = int((ora - inizio.quando).total_seconds() // 60)
            durata = f"{giu} minuti" if giu < 120 else f"{giu // 60} ore"
            chiave = f"{motivo}|{oggetto}|{inizio.pk}"
            creati += _evento_soc(source, motivo, f"{TITOLO} {cosa} {oggetto} giù da {durata}",
                                  Severity.HIGH if motivo == "fw_tunnel" else Severity.MEDIUM, chiave, inizio.quando, {
                                      "evento_id": inizio.pk, "categoria": categoria, "oggetto": oggetto, "host": inizio.host,
                                      "ip": inizio.ip_origine, "fonte": inizio.fonte_nome, "inizio_id": inizio.pk,
                                      "dettaglio_ultimo": ultimo.descrizione, "minuti_soglia": minuti, "alert_chiave": chiave,
                                      **_spiega(categoria),
                                  })
    return creati


def chiudi_rientrati(source) -> int:
    """Tunnel o interfaccia di nuovo su, collegamento o cluster tranquillo da 24 ore → alert risolto dal sistema."""
    from security.models import SecurityAlert
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert

    from .models import EventoRegistro

    ora = timezone.now()
    chiusi = 0
    for alert in (SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__isnull=False,
                                               title__startswith=TITOLO).select_related("event")):
        p = alert.event.payload or {}
        motivo, oggetto = p.get("motivo"), p.get("oggetto") or ""
        stato = next((s for s in STATI if s[0] == motivo), None)
        if stato:
            inizio = EventoRegistro.objects.filter(pk=p.get("inizio_id")).only("quando").first()
            dopo = inizio.quando if inizio else alert.event.occurred_at
            su = (EventoRegistro.objects.filter(categoria=stato[1], tipo_accesso=stato[2], oggetto=oggetto, esito="ok",
                                                quando__gte=dopo).order_by("quando").first())
            if su:
                resolve_alert(alert, f"{stato[5].capitalize()} {oggetto} di nuovo su il {timezone.localtime(su.quando):%d/%m/%Y %H:%M}.",
                              evidence_event=alert.event, rule_code=f"registro_{motivo}_rientrato")
                chiusi += 1
        elif motivo in ("fw_wan", "fw_cluster"):
            categoria = p.get("categoria") or motivo
            qs = EventoRegistro.objects.filter(categoria=categoria, quando__gte=alert.event.occurred_at)
            if motivo == "fw_wan":
                qs = qs.filter(oggetto=oggetto)
                if qs.filter(esito="ok").exists():
                    resolve_alert(alert, f"Il collegamento {oggetto} è tornato su.", evidence_event=alert.event,
                                  rule_code="registro_fw_wan_rientrato")
                    chiusi += 1
                    continue
            ultimo = qs.filter(esito="ko") if motivo == "fw_wan" else qs
            ultimo = ultimo.order_by("-quando").values_list("quando", flat=True).first() or alert.event.occurred_at
            if ultimo < ora - timedelta(hours=ORE_QUIETE):
                resolve_alert(alert, f"Nessun nuovo problema da {ORE_QUIETE} ore.", evidence_event=alert.event,
                              rule_code=f"registro_{motivo}_quieto")
                chiusi += 1
    return chiusi


# ── Storico VPN in tempo reale ───────────────────────────────────────────────


def _utente(nome: str) -> str:
    return (nome or "").strip().split("\\")[-1].split("@")[0].lower()


def _vpn_source():
    from security.models import SecuritySource, SourceType
    from security.services.vpn_history import SORGENTE_SYSLOG

    source, _ = SecuritySource.objects.get_or_create(name=SORGENTE_SYSLOG,
                                                     defaults={"source_type": SourceType.API, "vendor": "watchguard"})
    return source


def _gia_nello_storico(source, azione: str, utente: str, ip: str, quando) -> bool:
    """Lo stesso accesso c'è già da un report CSV (altra sorgente), non ancora «usato» da una riga del syslog."""
    from security.models import SecurityVpnAccess
    from security.services.vpn_history import VPN_TOLLERANZA

    finestra = Q(login_at__gte=quando - VPN_TOLLERANZA, login_at__lte=quando + VPN_TOLLERANZA, action=azione, source_ip=ip)
    altri = [r for r in SecurityVpnAccess.objects.filter(finestra).exclude(source=source).values_list("username", flat=True)
             if _utente(r) == utente]
    if not altri:
        return False
    nostri = [r for r in SecurityVpnAccess.objects.filter(finestra, source=source).values_list("username", flat=True)
              if _utente(r) == utente]
    return len(altri) > len(nostri)


def sincronizza_vpn() -> dict:
    """Login/logout Mobile VPN SSL e rifiuti delle autenticazioni VPN del Firebox → storico VPN del SOC."""
    from core.models import SiteConfig
    from security.models import SecurityVpnAccess
    from security.services.dedup import make_hash

    from .models import EventoRegistro

    grezzo = SiteConfig.get(CHIAVE_VPN, "")
    qs = EventoRegistro.objects.filter(
        Q(tipo_accesso=TIPO_VPN_SSL, categoria__in=("accesso", "uscita"))
        | Q(tipo_accesso__startswith="VPN (", categoria__in=("accesso", "accesso_fallito")))
    if grezzo.isdigit():
        qs = qs.filter(id__gt=int(grezzo))
    else:
        qs = qs.filter(quando__gte=timezone.now() - timedelta(days=VPN_GIORNI_PRIMO_GIRO))
    eventi = list(qs.order_by("id")[:VPN_LOTTO])
    if not eventi:
        if not grezzo.isdigit():
            ultimo = EventoRegistro.objects.order_by("-id").values_list("id", flat=True).first() or 0
            SiteConfig.set(CHIAVE_VPN, str(ultimo), "Storico VPN dal syslog del Firebox: ultimo evento del Registro letto")
        return {"nuovi": 0, "chiusi": 0, "doppioni": 0}
    source = _vpn_source()
    nuovi = chiusi = doppioni = 0
    for ev in eventi:
        utente = _utente(ev.account)
        if ev.categoria == "uscita":
            aperto = (SecurityVpnAccess.objects.filter(source=source, action=SecurityVpnAccess.ACTION_ALLOWED,
                                                       logout_at__isnull=True, login_at__lte=ev.quando,
                                                       login_at__gte=ev.quando - VPN_SESSIONE_MAX)
                      .order_by("-login_at"))
            riga = next((r for r in aperto[:50] if _utente(r.username) == utente), None)
            if riga is not None:
                riga.logout_at = ev.quando
                riga.duration_seconds = max(int((ev.quando - riga.login_at).total_seconds()), 0)
                riga.save(update_fields=["logout_at", "duration_seconds"])
                chiusi += 1
            continue
        azione = SecurityVpnAccess.ACTION_ALLOWED if ev.categoria == "accesso" else SecurityVpnAccess.ACTION_DENIED
        ip = ev.ip_origine
        if _gia_nello_storico(source, azione, utente, ip, ev.quando):
            doppioni += 1
            continue
        if azione == SecurityVpnAccess.ACTION_ALLOWED and SecurityVpnAccess.objects.filter(
                source=source, action=azione, source_ip=ip, username__iexact=ev.account,
                login_at__gte=ev.quando - timedelta(minutes=2), login_at__lte=ev.quando).exists():
            # Mobile VPN SSL scrive sia «Authentication … accepted» (1100-0004) sia «logged in» (2500-0000).
            doppioni += 1
            continue
        metodo = "Mobile VPN with SSL" if ev.tipo_accesso == TIPO_VPN_SSL else ev.tipo_accesso[5:].rstrip(")")
        motivo = ev.descrizione.split(":", 1)[1].strip() if azione == SecurityVpnAccess.ACTION_DENIED and ":" in ev.descrizione else ""
        dedup = make_hash("vpn_syslog", ev.pk)
        if SecurityVpnAccess.objects.filter(source=source, dedup_hash=dedup).exists():
            continue
        SecurityVpnAccess.objects.create(
            source=source, action=azione, username=(ev.account or "")[:255], source_ip=ip[:64], login_at=ev.quando,
            method=metodo[:64], kind="vpn", reason=motivo[:300], firebox_name=(ev.host or ev.fonte_nome)[:120],
            dedup_hash=dedup)
        nuovi += 1
    SiteConfig.set(CHIAVE_VPN, str(eventi[-1].pk), "Storico VPN dal syslog del Firebox: ultimo evento del Registro letto")
    return {"nuovi": nuovi, "chiusi": chiusi, "doppioni": doppioni}

