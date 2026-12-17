"""Proposte dalle fonti: Intune, WatchGuard, Active Directory e SNMP suggeriscono i cambi degli asset del registro.

Le fonti vedono i dispositivi di continuo; l'asset del portale lo scrive una persona. Dopo ogni lettura di Intune,
WatchGuard e AD (``security.services.identita_pc.aggiorna``) :func:`aggiorna` confronta ogni asset collegato a un
dispositivo con quello che le fonti dicono oggi:

- **nome**: Intune/WatchGuard vedono il PC collegato all'asset con un altro nome (un nome d'asset con note che
  contiene il nome del PC, es. «PC01 (magazzino)», va bene così);
- **seriale, produttore, modello**: il dispositivo Intune collegato dice altro (se il campo è vuoto lo riempie già la
  lettura di Intune); seriale diverso con una sostituzione da decidere = se ne occupa ``sostituzione_pc``;
- **assegnatario**: l'utente principale di Intune, abbinato a una persona dal Registro identità;
- **stato**: «In uso» che nessuna fonte vede da ``GIORNI_SPENTO`` giorni → «In magazzino»; tolto da Intune e non
  visto da nessuno → «Dismesso»; «In magazzino»/«In riparazione» visto acceso negli ultimi ``GIORNI_ATTIVO`` giorni
  → «In uso». Esclusi gli asset «fuori rete per scelta»;
- **PC da registrare**: dispositivo attivo in Intune, o con l'agente WatchGuard connesso negli ultimi
  ``GIORNI_WG_REGISTRA`` giorni, senza asset (né per collegamento, né per seriale, né per nome anche scritto diverso:
  :func:`chiavi_nome`) → «Crea asset» già compilato, con il tipo dedotto (server, notebook, PC);
- **SNMP**: seriale, produttore e modello letti da stampanti e apparati collegati all'asset;
- **dati tecnici** (:func:`_tecnici`): sistema operativo (solo la versione principale di Windows: 10, 11, Server),
  RAM (oltre ``TOLLERANZA_RAM``) da Intune; disco solo se Intune vede più spazio del registro oltre
  ``TOLLERANZA_DISCO`` (Intune misura la partizione C:, che può essere più piccola del disco); sistema anche da
  WatchGuard; IP da WatchGuard visto negli ultimi ``GIORNI_ATTIVO`` giorni solo nelle sottoreti dei punti rete già
  registrati e, per cambiarlo, nella stessa sottorete del punto rete (cavo e Wi-Fi di un notebook sono reti diverse
  con VLAN diverse); MAC Ethernet da Intune sull'unico punto rete dell'asset.

Casi certi, applicati da soli (riga nello storico dell'asset, fonte «Integrazione»): un valore che va in un campo
vuoto (assegnatario della persona di Intune, dato SNMP). Il nome con lo stesso seriale lo cambia già
``identita_pc`` (rinomina dall'hardware). Tutto il resto resta «Da decidere» finché qualcuno non conferma o scarta.
Una proposta scartata non torna per lo stesso valore; una che le fonti non confermano più diventa «Non più valida».

Regole imparate (``RegolaFonte``): «Applica sempre» un campo da una fonte (le nuove si applicano da sole, quelle
aperte subito; suggerita dopo ``CONFERME_PER_SUGGERIRE`` conferme senza scarti) e «Non chiedere più» un campo di un
asset («Scarta e non chiedere più»).
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

GIORNI_SPENTO = 60
GIORNI_ATTIVO = 3
GIORNI_APPLICATE = 7  # le applicate da sole restano in vista nella scheda dell'asset
TOLLERANZA_RAM = 0.10  # Intune conta la RAM in GiB: 7,8 GB è un banco da 8
TOLLERANZA_DISCO = 0.15  # un disco da 512 GB Intune lo vede da 476
CONFERME_PER_SUGGERIRE = 5
GIORNI_WG_REGISTRA = 30  # un agente WatchGuard fermo da più tempo è un PC spento o sostituito, non uno da registrare
GIORNI_SUGGERIMENTO = 90


def _testo(v) -> str:
    return " ".join(str(v or "").split()).casefold()


def _seriale(v) -> str:
    from .intune import seriale_valido

    return re.sub(r"[^0-9A-Z]", "", seriale_valido(v or "").upper())


def _chiave(*parti) -> str:
    return hashlib.sha256("|".join(str(p) for p in parti).encode()).hexdigest()


def nome_persona(persona) -> str:
    """Come ``sostituzione_pc.assegna_a_persona`` scrive il nome sull'asset."""
    return (f"{(persona.nome or '').strip().title()} {(persona.cognome or '').strip().title()}".strip() or str(persona))[:200]


def _stessa_persona(asset, persona) -> bool:
    if persona.utente_id and asset.assigned_legacy_user_id:
        return persona.utente_id == asset.assigned_legacy_user_id
    scritto = set(_testo(asset.assignment_to).split())
    return bool(scritto) and scritto == set(_testo(nome_persona(persona)).split())


def _persone_intune(dispositivi) -> dict[int, tuple]:
    """``{id dispositivo: (persona, upn)}`` per l'utente principale di Intune abbinato dal Registro identità."""
    from core.legacy_models import AnagraficaDipendente
    from security.models import IdentitaAccount as I
    from security.services.identita import titolare_di

    abbinati = {}
    for d in dispositivi:
        if not d.utente_upn:
            continue
        r = titolare_di(I.TIPO_M365, d.utente_upn)
        if r is not None and r.titolare == I.TITOLARE_PERSONA and r.anagrafica_id:
            abbinati[d.pk] = (r.anagrafica_id, d.utente_upn)
    persone = AnagraficaDipendente.objects.in_bulk({pid for pid, _upn in abbinati.values()})
    return {did: (persone[pid], upn) for did, (pid, upn) in abbinati.items() if pid in persone}


def _proposta(asset, campo, attuale, proposto, fonte, prova, *, dati=None, certa=False, chiave=None) -> dict:
    return {"asset": asset, "campo": campo, "attuale": str(attuale or "")[:255], "proposto": str(proposto or "")[:255],
            "fonte": fonte, "prova": prova[:300], "dati": dati or {"valore": proposto}, "certa": certa,
            "chiave": chiave or _chiave(asset.pk if asset else "", campo, _testo(attuale), _testo(proposto))}


def windows(testo) -> str:
    """Versione principale di Windows scritta in un testo («Windows 11 Pro 23H2» → «windows 11»), o ""."""
    m = re.search(r"windows\s*(server\s*\d{4}|1[01])\b", _testo(testo))
    return re.sub(r"\s+", " ", m.group(0)) if m else ""


def _windows_intune(d) -> tuple[str, str]:
    """(versione principale, etichetta da proporre) dal sistema e dalla build di Intune; ("", "") se non è Windows."""
    from .intune import RAMI_WINDOWS, build_windows

    b = build_windows(d.versione_sistema) if _testo(d.sistema) == "windows" else None
    if not b:
        return "", ""
    principale = "windows 11" if b[0] >= 22000 else "windows 10"
    return principale, RAMI_WINDOWS.get(b[0], principale.title())


def gb(testo) -> float | None:
    """Gigabyte scritti in un testo libero («16GB DDR4», «2x8 GB», «1 TB», «7,8 GB»); un numero senza unità = GB."""
    t = _testo(testo).replace(",", ".")
    m = re.search(r"(\d+)\s*x\s*(\d+(?:\.\d+)?)\s*(tb|gb|mb|t|g)?\b", t)
    if m:
        n, unita = int(m.group(1)) * float(m.group(2)), m.group(3) or "gb"
    else:
        trovati = re.findall(r"(\d+(?:\.\d+)?)\s*(tb|gb|mb|t|g)\b", t)
        if trovati:
            n, unita = float(trovati[0][0]), trovati[0][1]
        else:
            numeri = re.findall(r"\d+(?:\.\d+)?", t)
            if len(numeri) != 1:
                return None
            n, unita = float(numeri[0]), "gb"
    return n * {"tb": 1024, "t": 1024, "mb": 1 / 1024}.get(unita, 1)


def _lontani(a: float | None, b: float | None, tolleranza: float) -> bool:
    return bool(a and b) and abs(a - b) / max(a, b) > tolleranza


def _sottorete(ip: str) -> str:
    parti = str(ip or "").strip().split(".")
    return ".".join(parti[:3]) if len(parti) == 4 and all(p.isdigit() for p in parti) else ""


def _tecnici(a, d, wg, dettagli, endpoint, sottoreti, ora) -> list[dict]:
    """Sistema operativo, RAM, disco, IP e MAC: la stessa regola degli altri campi (vuoto = da solo)."""
    from assets.models import PropostaFonte as P

    from .mac import normalizza_mac

    out = []
    os_attuale = (dettagli.os if dettagli else "") or ""
    if d is not None:
        principale, etichetta = _windows_intune(d)
        if principale and windows(os_attuale) and windows(os_attuale) != principale:
            out.append(_proposta(a, P.CAMPO_OS, os_attuale, etichetta, "Intune",
                                 f"Intune vede «{d.nome}» con Windows build {d.versione_sistema}"))
        for campo, valore, tolleranza in ((P.CAMPO_RAM, d.ram_label, TOLLERANZA_RAM),
                                          (P.CAMPO_DISCO, d.disco_label, TOLLERANZA_DISCO)):
            cur = (getattr(dettagli, campo) if dettagli else "") or ""
            # Disco: Intune misura la partizione C:, quindi propone solo se vede più spazio di quello scritto.
            piu_piccolo = campo == P.CAMPO_DISCO and (gb(valore) or 0) < (gb(cur) or 0)
            if valore and not piu_piccolo and _lontani(gb(cur), gb(valore), tolleranza):
                out.append(_proposta(a, campo, cur, valore, "Intune", f"Intune legge {valore} su «{d.nome}»"))
    elif wg:
        w = wg[0]
        if windows(w.sistema) and windows(os_attuale) and windows(os_attuale) != windows(w.sistema):
            out.append(_proposta(a, P.CAMPO_OS, os_attuale, w.sistema[:120], "WatchGuard",
                                 f"L'agente WatchGuard su «{w.host_display or w.host}» dice «{w.sistema}»"))

    # IP: l'agente WatchGuard, solo nelle sottoreti aziendali e se visto da poco.
    recenti = [w for w in wg if w.ip and _sottorete(w.ip) in sottoreti
               and (w.ultima_connessione or w.letto_il) and (w.ultima_connessione or w.letto_il) >= ora - timedelta(days=GIORNI_ATTIVO)]
    ips = {w.ip.strip() for w in recenti}
    if len(ips) == 1 and not any((e.ip or "").strip() in ips for e in endpoint):
        ip, w = next(iter(ips)), recenti[0]
        prova = f"L'agente WatchGuard vede «{w.host_display or w.host}» su {ip}"
        con_ip = [e for e in endpoint if (e.ip or "").strip()]
        senza_ip = [e for e in endpoint if not (e.ip or "").strip()]
        if len(con_ip) == 1 and _sottorete(con_ip[0].ip) == _sottorete(ip):
            out.append(_proposta(a, P.CAMPO_IP, con_ip[0].ip, ip, "WatchGuard", prova,
                                 dati={"valore": ip, "endpoint_id": con_ip[0].pk}))
        elif not con_ip and len(senza_ip) <= 1:
            out.append(_proposta(a, P.CAMPO_IP, "", ip, "WatchGuard", prova, certa=True,
                                 dati={"valore": ip, "endpoint_id": senza_ip[0].pk if senza_ip else None}))

    # MAC: la scheda Ethernet di Intune sull'unico punto rete dell'asset.
    mac = normalizza_mac(d.mac_ethernet) if d is not None else ""
    if mac and len(endpoint) == 1:
        e = endpoint[0]
        noti = {normalizza_mac(x) for x in (d.mac_ethernet, d.mac_wifi)} | {normalizza_mac(x) for w in wg for x in w.mac.split()}
        noti.discard("")
        cur = normalizza_mac(e.mac)
        if cur not in noti:
            out.append(_proposta(a, P.CAMPO_MAC, e.mac, mac, "Intune", f"Scheda Ethernet di «{d.nome}» in Intune",
                                 dati={"valore": mac, "endpoint_id": e.pk}, certa=not cur))
    return out


def calcola(ora=None) -> list[dict]:
    """Le differenze fra fonti e registro di oggi, una per asset e campo (nessuna scrittura)."""
    from assets.models import Asset, AssetEndpoint, AssetITDetails, DispositivoIntune, PropostaFonte as P
    from security.models import ComputerAD, PcFuoriRete, SostituzionePc, WatchGuardDispositivo
    from security.services.identita_pc import NOME_HOST, _nomi_in_uso, norm
    from security.services.sostituzione_pc import intune_attivo

    ora = ora or timezone.now()
    intune_tutti: dict[int, list] = {}
    for d in DispositivoIntune.objects.filter(asset__isnull=False).order_by("-ultima_sync"):
        intune_tutti.setdefault(d.asset_id, []).append(d)
    attivi = {aid: [d for d in ds if intune_attivo(d, ora)] for aid, ds in intune_tutti.items()}
    wg_per_asset: dict[int, list] = {}
    for w in WatchGuardDispositivo.objects.filter(presente=True, hub_asset__isnull=False):
        wg_per_asset.setdefault(w.hub_asset_id, []).append(w)
    ad = {c.nome: c for c in ComputerAD.objects.filter(sparito_il__isnull=True).only("nome", "ultimo_accesso")}
    vivi = set().union(*_nomi_in_uso().values())
    sostituzioni = set(SostituzionePc.objects.filter(stato=SostituzionePc.PROPOSTA).values_list("asset_vecchio_id", flat=True))
    fuori = set(PcFuoriRete.objects.values_list("asset_id", flat=True))
    persone = _persone_intune([d for ds in attivi.values() for d in ds[:1]])

    out: list[dict] = []
    ids = set(intune_tutti) | set(wg_per_asset)
    dettagli = {x.asset_id: x for x in AssetITDetails.objects.filter(asset_id__in=ids)}
    endpoint: dict[int, list] = {}
    sottoreti = set()
    for e in AssetEndpoint.objects.only("id", "asset_id", "ip", "mac"):
        if _sottorete(e.ip):
            sottoreti.add(_sottorete(e.ip))
        if e.asset_id in ids:
            endpoint.setdefault(e.asset_id, []).append(e)
    for a in Asset.objects.filter(pk__in=ids).exclude(status=Asset.STATUS_RETIRED):
        d = (attivi.get(a.pk) or [None])[0]
        wg = wg_per_asset.get(a.pk, [])

        # Nome: una sola fonte viva (o tutte d'accordo) con un nome diverso da quello dell'asset.
        visti = {}
        if d is not None and norm(d.nome):
            visti[norm(d.nome)] = (d.nome, "Intune")
        for w in wg:
            if norm(w.host):
                visti.setdefault(norm(w.host), (w.host_display or w.host, "WatchGuard"))
        attuale = norm(a.name)
        if len(visti) == 1 and attuale not in visti:
            n, (display, fonte) = next(iter(visti.items()))
            con_note = not NOME_HOST.match(attuale) and n in re.split(r"[^a-z0-9-]+", attuale)
            if not con_note:
                if display == display.lower() and a.name == a.name.upper():
                    display = display.upper()  # WatchGuard scrive a volte in minuscolo: si tiene lo stile del registro
                prova = f"{fonte} vede il PC collegato a questo asset come «{display}»"
                if attuale in vivi:
                    prova += f"; il nome «{a.name}» è ancora usato da un'altra macchina"
                out.append(_proposta(a, P.CAMPO_NOME, a.name, display, fonte, prova))

        if d is not None:
            s_dev, s_asset = _seriale(d.seriale), _seriale(a.serial_number)
            if s_dev and s_asset and s_dev != s_asset and a.pk not in sostituzioni:
                out.append(_proposta(a, P.CAMPO_SERIALE, a.serial_number, d.seriale, "Intune",
                                     f"Il dispositivo Intune «{d.nome}» collegato a questo asset ha il seriale {d.seriale}"))
            for campo, valore in ((P.CAMPO_PRODUTTORE, d.produttore), (P.CAMPO_MODELLO, d.modello)):
                cur = getattr(a, campo) or ""
                v, c = _testo(valore), _testo(cur)
                if v and c and v != c and not (v in c or c in v):
                    out.append(_proposta(a, campo, cur, valore, "Intune", f"Intune dice «{valore}» per «{d.nome}»"))
            abbinata = persone.get(d.pk)
            if abbinata is not None and not _stessa_persona(a, abbinata[0]):
                persona, upn = abbinata
                vuoto = not (a.assignment_to or "").strip() and not a.assigned_legacy_user_id
                out.append(_proposta(a, P.CAMPO_ASSEGNATARIO, a.assignment_to, nome_persona(persona), "Intune",
                                     f"Utente principale in Intune di «{d.nome}»: {upn}", dati={"persona_id": persona.pk},
                                     certa=vuoto))

        out += _tecnici(a, d, wg, dettagli.get(a.pk), endpoint.get(a.pk, []), sottoreti, ora)

        # Stato: quando una fonte l'ha visto l'ultima volta.
        if a.pk not in fuori:
            quando = [x.ultima_sync for x in intune_tutti.get(a.pk, []) if x.presente and x.ultima_sync]
            quando += [w.ultima_connessione or w.letto_il for w in wg]
            nomi = {attuale, *visti, *(norm(x.nome) for x in intune_tutti.get(a.pk, []))}
            quando += [ad[n].ultimo_accesso for n in nomi if n in ad and ad[n].ultimo_accesso]
            ultimo = max(quando) if quando else None
            in_ad = any(n in ad for n in nomi)
            if a.status == Asset.STATUS_IN_USE:
                if ultimo is None and not in_ad and not any(x.presente for x in intune_tutti.get(a.pk, [])):
                    out.append(_proposta(a, P.CAMPO_STATO, a.get_status_display(), "Dismesso", "Intune",
                                         "Tolto da Intune e non visto da WatchGuard né da Active Directory",
                                         dati={"valore": Asset.STATUS_RETIRED}))
                elif ultimo is not None and ultimo < ora - timedelta(days=GIORNI_SPENTO):
                    out.append(_proposta(a, P.CAMPO_STATO, a.get_status_display(), "In magazzino", "Intune, WatchGuard, AD",
                                         f"Nessuna fonte lo vede dal {timezone.localtime(ultimo):%d/%m/%Y}",
                                         dati={"valore": Asset.STATUS_IN_STOCK}))
            elif a.status in (Asset.STATUS_IN_STOCK, Asset.STATUS_IN_REPAIR) and ultimo and ultimo >= ora - timedelta(days=GIORNI_ATTIVO):
                out.append(_proposta(a, P.CAMPO_STATO, a.get_status_display(), "In uso", "Intune, WatchGuard, AD",
                                     f"Acceso il {timezone.localtime(ultimo):%d/%m/%Y %H:%M}", dati={"valore": Asset.STATUS_IN_USE}))

    out += _da_registrare(ora)
    out += _snmp()
    return out


def chiavi_nome(nome) -> set[str]:
    """I modi in cui le fonti possono scrivere il nome di un asset: senza note fra parentesi, «_» come «-», tagliato a
    15 caratteri (nome NetBIOS di WatchGuard e AD), senza «-srv»/«-vm»/«-server». Vuoto se il nome, tolte le note,
    non è una parola sola (non è il nome di un computer)."""
    from security.services.identita_pc import norm

    parole = re.sub(r"\(.*?\)", " ", norm(nome)).split()
    if len(parole) != 1:
        return set()  # «Tornio Mazak», «PC ufficio tecnico»: non è un nome di computer
    base = parole[0].replace("_", "-")
    out = {base, base[:15]}
    for suffisso in ("-srv", "-server", "-vm"):
        if base.endswith(suffisso) and len(base) > len(suffisso):
            out.add(base[:-len(suffisso)])
    return out


def _gia_nel_registro(nome, chiavi_asset: set) -> bool:
    return bool(chiavi_nome(nome) & chiavi_asset)


def tipo_dedotto(sistema: str = "", modello: str = "") -> str:
    """Tipo dell'asset da creare: server dal sistema, notebook dal modello, altrimenti PC."""
    from assets.models import Asset

    if "server" in _testo(sistema):
        return Asset.TYPE_SERVER
    if re.search(r"notebook|laptop|probook|elitebook|zbook|latitude|thinkpad|surface|tablet", _testo(modello)):
        return Asset.TYPE_NOTEBOOK
    return Asset.TYPE_PC


def _da_registrare(ora) -> list[dict]:
    """Dispositivi attivi in Intune, o con l'agente WatchGuard, che non hanno un asset nel registro."""
    from assets.models import Asset, DispositivoIntune, PropostaFonte as P
    from security.models import WatchGuardDispositivo
    from security.services.identita_pc import norm
    from security.services.sostituzione_pc import intune_attivo

    nomi, seriali = set(), set()
    for nome, seriale in Asset.objects.values_list("name", "serial_number").iterator():
        nomi |= chiavi_nome(nome)
        if _seriale(seriale):
            seriali.add(_seriale(seriale))
    out, visti = [], set()
    liberi = [d for d in DispositivoIntune.objects.filter(presente=True, asset__isnull=True) if intune_attivo(d, ora)]
    persone = _persone_intune(liberi)
    for d in liberi:
        n = norm(d.nome)
        if not n or _gia_nel_registro(d.nome, nomi) or n in visti or (_seriale(d.seriale) and _seriale(d.seriale) in seriali):
            continue
        visti.add(n)
        persona = persone.get(d.pk, (None, ""))[0]
        dati = {"nome": d.nome, "seriale": d.seriale, "produttore": d.produttore, "modello": d.modello,
                "intune_id": d.intune_id, "persona_id": persona.pk if persona else None,
                "tipo": tipo_dedotto(f"{d.sistema} {d.versione_sistema}", d.modello),
                "persona": nome_persona(persona) if persona else ""}
        prova = f"Attivo in Intune ({d.produttore} {d.modello}, seriale {d.seriale or 'non noto'})"
        out.append(_proposta(None, P.CREA, "", d.nome, "Intune", prova, dati=dati, chiave=_chiave("crea", "intune", d.intune_id)))
    recente = ora - timedelta(days=GIORNI_WG_REGISTRA)
    for w in WatchGuardDispositivo.objects.filter(presente=True, gestito=True, hub_asset__isnull=True):
        n = norm(w.host)
        visto = w.ultima_connessione or w.letto_il
        if not n or _gia_nel_registro(w.host, nomi) or n in visti or visto is None or visto < recente:
            continue
        if _seriale(w.seriale_bios) and _seriale(w.seriale_bios) in seriali:
            continue  # seriale del BIOS letto da WatchGuard già su un asset: il PC è nel registro con un altro nome
        visti.add(n)
        dati = {"nome": w.host_display or w.host, "wg_device_id": w.device_id, "sistema": w.sistema,
                "tipo": tipo_dedotto(w.sistema), "seriale": w.seriale_bios}
        out.append(_proposta(None, P.CREA, "", w.host_display or w.host, "WatchGuard",
                             f"Agente WatchGuard attivo ({w.sistema or 'sistema non noto'}), non in Intune", dati=dati,
                             chiave=_chiave("crea", "watchguard", w.device_id)))
    return out


def _snmp() -> list[dict]:
    """Seriale, produttore e modello letti via SNMP da stampanti e apparati collegati a un asset."""
    from assets.models import Asset, PropostaFonte as P

    try:
        from contatori.models import DispositivoSNMP, Macchina

        from .it_identity_diff import snmp_identity_diffs
    except ImportError:
        return []
    ids = set(DispositivoSNMP.objects.filter(asset__isnull=False).values_list("asset_id", flat=True))
    ids |= set(Macchina.objects.filter(asset__isnull=False).values_list("asset_id", flat=True))
    out = []
    for a in Asset.objects.filter(pk__in=ids).exclude(status=Asset.STATUS_RETIRED):
        for diff in snmp_identity_diffs(a):
            if diff["field"] == "ip":
                continue  # l'IP è un punto rete: resta nel riquadro di monitoraggio della scheda
            out.append(_proposta(a, diff["field"], diff["asset_value"], diff["snmp_value"], "SNMP",
                                 f"Letto da {diff['origin']}", certa=not str(diff["asset_value"] or "").strip()))
    return out


def aggiorna(ora=None) -> dict:
    """Scrive le proposte nuove, applica quelle certe, chiude quelle che le fonti non confermano più."""
    from assets.models import PropostaFonte as P

    ora = ora or timezone.now()
    esito = {"nuove": 0, "applicate": 0, "superate": 0}
    viste = set()
    sempre, mai = regole()
    for c in calcola(ora):
        if c["chiave"] in viste:
            continue
        if c["asset"] is not None and ((c["asset"].pk, c["campo"], "") in mai or (c["asset"].pk, c["campo"], c["fonte"]) in mai):
            continue
        viste.add(c["chiave"])
        p = P.objects.filter(chiave=c["chiave"]).first()
        if p is not None and p.stato == P.SUPERATA:
            # Le fonti tornano a dirlo (o è stato tolto «Non chiedere più»): di nuovo da decidere.
            p.stato, p.deciso_il, p.dati, p.rilevata_il, p.vista_il, p.prova = P.APERTA, None, c["dati"], ora, ora, c["prova"]
            p.save(update_fields=["stato", "deciso_il", "dati", "rilevata_il", "vista_il", "prova"])
        elif p is not None:
            if p.stato == P.APERTA:
                p.vista_il, p.valore_attuale, p.prova = ora, c["attuale"], c["prova"]
                p.save(update_fields=["vista_il", "valore_attuale", "prova"])
            continue
        if p is None:
            p = P.objects.create(asset=c["asset"], campo=c["campo"], valore_attuale=c["attuale"], valore_proposto=c["proposto"],
                                 dati=c["dati"], fonte=c["fonte"], prova=c["prova"], chiave=c["chiave"], rilevata_il=ora, vista_il=ora)
        esito["nuove"] += 1
        per_regola = (c["campo"], c["fonte"]) in sempre
        if c["certa"] or per_regola:
            try:
                applica(p, auto=True, regola=per_regola and not c["certa"])
                esito["applicate"] += 1
            except ValueError:
                logger.info("Proposta %s non applicata da sola: lasciata da decidere", p.pk)
    for p in P.objects.filter(stato=P.APERTA).only("pk", "chiave"):
        if p.chiave not in viste:
            P.objects.filter(pk=p.pk).update(stato=P.SUPERATA, deciso_il=ora)
            esito["superate"] += 1
    return esito


def applica(p, *, utente=None, auto: bool = False, regola: bool = False):
    """Scrive la proposta sull'asset (o crea l'asset), con la riga nello storico. ValueError se non si può più.

    ``regola``: applicata da sola per una regola «Applica sempre» (resta fra le «Applicate da sole»)."""
    from assets.models import Asset, AssetEndpoint, AssetFieldHistory, AssetITDetails, DispositivoIntune, PropostaFonte as P
    from core.legacy_models import AnagraficaDipendente
    from security.models import WatchGuardDispositivo

    from .storico_asset import traccia

    dettaglio = f"Dalle fonti ({p.fonte})" + (": regola «Applica sempre»" if regola else ": applicata da sola" if auto else "")
    with transaction.atomic():
        p = P.objects.select_for_update().get(pk=p.pk)
        if p.stato != P.APERTA:
            raise ValueError("Questa proposta è già stata decisa.")
        if p.campo == P.CREA:
            d = p.dati
            tipo = d.get("tipo") if d.get("tipo") in dict(Asset.TYPE_CHOICES) else Asset.TYPE_PC
            asset = Asset(name=(d.get("nome") or "")[:255], asset_type=tipo, status=Asset.STATUS_IN_USE,
                          manufacturer=(d.get("produttore") or None), model=(d.get("modello") or None),
                          serial_number=(d.get("seriale") or None),
                          notes=f"Registrato dalle fonti ({p.fonte}) il {timezone.localdate():%d/%m/%Y}.")
            asset.save()
            if d.get("intune_id"):
                DispositivoIntune.objects.filter(intune_id=d["intune_id"], asset__isnull=True).update(asset=asset)
            if d.get("wg_device_id"):
                WatchGuardDispositivo.objects.filter(device_id=d["wg_device_id"], hub_asset__isnull=True).update(hub_asset=asset)
            persona = AnagraficaDipendente.objects.filter(pk=d.get("persona_id") or 0).first()
            if persona is not None:
                from security.services.sostituzione_pc import assegna_a_persona

                assegna_a_persona(asset, persona)
            p.asset = asset
        else:
            asset = Asset.objects.select_for_update().get(pk=p.asset_id)
            with traccia([asset.pk], fonte=AssetFieldHistory.FONTE_API, utente=utente, dettaglio=dettaglio):
                if p.campo == P.CAMPO_ASSEGNATARIO:
                    persona = AnagraficaDipendente.objects.filter(pk=p.dati.get("persona_id") or 0).first()
                    if persona is None:
                        raise ValueError("La persona proposta non è più in anagrafica.")
                    from security.services.sostituzione_pc import assegna_a_persona

                    assegna_a_persona(asset, persona)
                elif p.campo in P.CAMPI_IT:
                    det, _ = AssetITDetails.objects.get_or_create(asset=asset)
                    if _testo(getattr(det, p.campo)) != _testo(p.valore_attuale):
                        raise ValueError("L'asset è cambiato dopo la proposta: ricarica la pagina.")
                    setattr(det, p.campo, (p.dati.get("valore") or p.valore_proposto)[:120])
                    det.save(update_fields=[p.campo])
                elif p.campo in P.CAMPI_RETE:
                    valore = p.dati.get("valore") or p.valore_proposto
                    ep = None
                    if p.dati.get("endpoint_id"):
                        ep = AssetEndpoint.objects.filter(pk=p.dati["endpoint_id"], asset=asset).first()
                        if ep is None:
                            raise ValueError("Il punto rete non c'è più: ricarica la pagina.")
                        if _testo(getattr(ep, p.campo)) != _testo(p.valore_attuale):
                            raise ValueError("Il punto rete è cambiato dopo la proposta: ricarica la pagina.")
                    elif p.campo == P.CAMPO_MAC or asset.endpoints.exists():
                        raise ValueError("I punti rete dell'asset sono cambiati dopo la proposta: ricarica la pagina.")
                    if ep is None:
                        AssetEndpoint.objects.create(asset=asset, endpoint_name="Rilevato dalle fonti", ip=valore[:80])
                    else:
                        setattr(ep, p.campo, valore[:80] if p.campo == P.CAMPO_IP else valore[:17])
                        ep.save(update_fields=[p.campo])
                elif p.campo == P.CAMPO_STATO:
                    if asset.get_status_display() != p.valore_attuale:
                        raise ValueError("Lo stato dell'asset è cambiato dopo la proposta.")
                    asset.status = p.dati["valore"]
                    asset.save(update_fields=["status", "updated_at"])
                else:
                    if _testo(getattr(asset, p.campo)) != _testo(p.valore_attuale):
                        raise ValueError("L'asset è cambiato dopo la proposta: ricarica la pagina.")
                    setattr(asset, p.campo, p.dati.get("valore") or p.valore_proposto)
                    asset.save(update_fields=[p.campo, "updated_at"])
        p.stato = P.APPLICATA if auto else P.CONFERMATA
        p.deciso_da = "" if auto else (getattr(utente, "username", "") or "")[:150]
        p.deciso_il = timezone.now()
        p.save(update_fields=["asset", "stato", "deciso_da", "deciso_il"])
    return p


def scarta(p, *, utente=None) -> None:
    from assets.models import PropostaFonte as P

    if p.stato != P.APERTA:
        raise ValueError("Questa proposta è già stata decisa.")
    p.stato, p.deciso_da, p.deciso_il = P.SCARTATA, (getattr(utente, "username", "") or "")[:150], timezone.now()
    p.save(update_fields=["stato", "deciso_da", "deciso_il"])


def per_asset(asset) -> dict:
    """Scheda asset: proposte da decidere e quelle applicate da sole negli ultimi ``GIORNI_APPLICATE`` giorni."""
    from assets.models import PropostaFonte as P

    qs = P.objects.filter(asset=asset)
    return {"aperte": list(qs.filter(stato=P.APERTA)),
            "applicate": list(qs.filter(stato=P.APPLICATA, deciso_il__gte=timezone.now() - timedelta(days=GIORNI_APPLICATE)))}


# ── Regole imparate ─────────────────────────────────────────────────────────

def regole() -> tuple[set, set]:
    """(``{(campo, fonte)}`` da applicare sempre, ``{(asset_id, campo, fonte)}`` da non chiedere più; fonte "" = qualsiasi)."""
    from assets.models import RegolaFonte as R

    sempre, mai = set(), set()
    for campo, fonte, asset_id, azione in R.objects.values_list("campo", "fonte", "asset_id", "azione"):
        if azione == R.SEMPRE and asset_id is None:
            sempre.add((campo, fonte))
        elif azione == R.MAI and asset_id:
            mai.add((asset_id, campo, fonte))
    return sempre, mai


def applica_sempre(campo: str, fonte: str, *, utente=None) -> tuple:
    """Crea la regola «Applica sempre» e applica subito le proposte aperte che ci ricadono. (regola, applicate, errori)."""
    from assets.models import PropostaFonte as P, RegolaFonte as R

    if campo in P.SENZA_REGOLA or campo not in dict(P.CAMPI) or not fonte:
        raise ValueError("Per questo campo la conferma resta a una persona.")
    regola, _ = R.objects.get_or_create(campo=campo, fonte=fonte, asset=None,
                                        defaults={"azione": R.SEMPRE, "creata_da": (getattr(utente, "username", "") or "")[:150]})
    applicate, errori = 0, 0
    for p in P.objects.filter(stato=P.APERTA, campo=campo, fonte=fonte):
        try:
            applica(p, auto=True, regola=True)
            applicate += 1
        except ValueError:
            errori += 1
    return regola, applicate, errori


def non_chiedere_piu(p, *, utente=None):
    """Scarta la proposta e non propone più quel campo per quell'asset, da nessuna fonte."""
    from assets.models import PropostaFonte as P, RegolaFonte as R

    if p.asset_id is None:
        raise ValueError("Vale solo per gli asset già nel registro.")
    scarta(p, utente=utente)
    regola, _ = R.objects.get_or_create(campo=p.campo, fonte="", asset_id=p.asset_id,
                                        defaults={"azione": R.MAI, "creata_da": (getattr(utente, "username", "") or "")[:150]})
    P.objects.filter(stato=P.APERTA, asset_id=p.asset_id, campo=p.campo).update(
        stato=P.SCARTATA, deciso_da=(getattr(utente, "username", "") or "")[:150], deciso_il=timezone.now())
    return regola


def suggerimenti() -> list[dict]:
    """Campo e fonte confermati almeno ``CONFERME_PER_SUGGERIRE`` volte negli ultimi ``GIORNI_SUGGERIMENTO`` giorni,
    senza scarti e senza regola: candidati a «Applica sempre»."""
    from django.db.models import Count, Q

    from assets.models import PropostaFonte as P, RegolaFonte as R

    gia = set(R.objects.filter(azione=R.SEMPRE, asset__isnull=True).values_list("campo", "fonte"))
    righe = (P.objects.filter(deciso_il__gte=timezone.now() - timedelta(days=GIORNI_SUGGERIMENTO),
                              stato__in=[P.CONFERMATA, P.SCARTATA]).exclude(campo__in=P.SENZA_REGOLA)
             .values("campo", "fonte").annotate(si=Count("id", filter=Q(stato=P.CONFERMATA)),
                                                no=Count("id", filter=Q(stato=P.SCARTATA))))
    etichette = dict(P.CAMPI)
    return [{"campo": r["campo"], "etichetta": etichette.get(r["campo"], r["campo"]), "fonte": r["fonte"], "conferme": r["si"]}
            for r in righe if r["si"] >= CONFERME_PER_SUGGERIRE and not r["no"] and (r["campo"], r["fonte"]) not in gia]
