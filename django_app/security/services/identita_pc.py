"""Identità dei PC tra le fonti: rinomine e macchine nuove senza protezione.

Ogni fonte riconosce il PC con un ID che non cambia con il nome: Intune (``intune_id``), WatchGuard (``device_id``),
Active Directory (``objectGUID``). Quando lo stesso ID arriva con un nome nuovo, la lettura della fonte scrive
``nome_precedente`` e ``rinominato_il`` (:func:`nota_rinomina`) e da lì il nome vecchio è un alias del nuovo:

- SOC › Dispositivi (``pc_copertura``) unisce nella riga del nome nuovo quello che arriva ancora col nome vecchio
  (backup, report, inventario non ancora riletto) e scrive «era: …»;
- :func:`propaga`: il dispositivo SOC, l'impronta hardware e l'asset del registro che portano il nome vecchio
  prendono il nuovo; evento SOC ``pc_rinominato`` (uno per rinomina).

Un nome vecchio non diventa alias se nella stessa fonte c'è ancora una macchina presente che lo usa, o se un'altra
fonte vede vivi sia il nome vecchio sia il nuovo: è una sostituzione (il PC nuovo ha preso il nome del vecchio,
il vecchio è stato rinominato «EX…»), che riconosce ``sostituzione_pc``.

Rinomine dall'hardware (:func:`riconosci_hardware`): se una fonte ha già sovrascritto il nome (rinomina fatta
prima che il portale la vedesse, lettura saltata), il nome vecchio sparisce da tutte le fonti e la stessa macchina
compare sotto un altro nome. Lo storico dei nomi (``NomePc``, :func:`registra_nomi`) e le impronte hardware
(``ImprontaPc``), e il nome scritto sull'asset collegato dalle fonti, dicono che seriale, ID Entra e MAC aveva il
nome vecchio: stesso seriale o stesso ID Entra →
rinomina ``automatica``; solo MAC in comune (docking, adattatori) → ``da_verificare``, si conferma dalla scheda del
PC. Un nome sparito da ``GIORNI_ORFANO`` giorni, ancora sull'asset in uso di un PC e senza rinomina, dà l'avviso
``pc_nome_orfano`` (:func:`segnala_orfani`) con le macchine che gli somigliano.

Macchine nuove (:func:`nuove_senza_protezione`): un computer del dominio comparso in AD, o un PC trovato in rete da
WatchGuard senza agente, negli ultimi ``GIORNI_NUOVO`` giorni, che dopo ``ORE_TOLLERANZA`` ore non è ancora protetto
(né agente WatchGuard né Defender né Intune) → evento SOC ``pc_nuovo_senza_protezione``.

Le funzioni pubbliche non sollevano mai verso le letture delle fonti.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from django.utils import timezone
from core.sql_testi_fissi import aggiorna_righe

logger = logging.getLogger(__name__)

GIORNI_ALIAS = 60  # per quanti giorni il nome vecchio resta un alias del nuovo
GIORNI_NUOVO = 14  # «nuovo» in Dispositivi e per l'avviso
ORE_TOLLERANZA = 24  # tempo per installare l'agente prima dell'avviso
AD_ATTIVO_GIORNI = 60  # computer di AD con un accesso più vecchio: non è una macchina in uso
GIORNI_ORFANO = 7  # nome sparito da tutte le fonti da più giorni, ancora su un asset in uso: avviso
MAX_ORFANI_PER_GIRO = 10
FONTE_HARDWARE = "Stesso hardware"
NOME_HOST = re.compile(r"^[a-z0-9][a-z0-9-]{0,14}$")  # nome di computer Windows (NetBIOS): un nome d'asset con note non lo è


def norm(nome) -> str:
    return (nome or "").strip().lower().split(".")[0]


def nota_rinomina(obj, vecchio: str, nuovo: str, ora) -> bool:
    """Stesso ID della fonte, nome diverso: scrive nome_precedente/rinominato_il su ``obj``. True se è rinominato ora."""
    if not getattr(obj, "pk", None) or not norm(vecchio) or not norm(nuovo) or norm(vecchio) == norm(nuovo):
        return False
    obj.nome_precedente = str(vecchio)[: obj._meta.get_field("nome_precedente").max_length]
    obj.rinominato_il = ora
    logger.info("PC rinominato (%s): %s → %s", type(obj).__name__, vecchio, nuovo)
    return True


def rinomine(ora=None, giorni: int = GIORNI_ALIAS) -> list[dict]:
    """Rinomine viste dalle fonti negli ultimi ``giorni``: vecchio, nuovo (normalizzati e da mostrare), fonte, quando."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, WatchGuardDispositivo

    ora = ora or timezone.now()
    limite = ora - timedelta(days=giorni)
    out = []
    for d in DispositivoIntune.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "nome", "nome_precedente", "rinominato_il", "asset_id"):
        out.append({"fonte": "Intune", "vecchio_display": d.nome_precedente, "nuovo_display": d.nome,
                    "quando": d.rinominato_il, "asset_id": d.asset_id})
    for w in WatchGuardDispositivo.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "host", "host_display", "nome_precedente", "rinominato_il", "hub_asset_id"):
        out.append({"fonte": "WatchGuard", "vecchio_display": w.nome_precedente, "nuovo_display": w.host_display or w.host,
                    "quando": w.rinominato_il, "asset_id": w.hub_asset_id})
    for c in ComputerAD.objects.filter(rinominato_il__gte=limite).exclude(nome_precedente="").only(
            "nome", "nome_display", "nome_precedente", "rinominato_il"):
        out.append({"fonte": "Active Directory", "vecchio_display": c.nome_precedente, "nuovo_display": c.nome_display or c.nome,
                    "quando": c.rinominato_il, "asset_id": None})
    from security.models import RinominaPc

    for h in RinominaPc.objects.filter(stato__in=RinominaPc.VALIDE):
        quando = h.deciso_il or h.rilevata_il
        if quando and quando >= limite:
            out.append({"fonte": FONTE_HARDWARE, "vecchio_display": h.vecchio_display or h.vecchio,
                        "nuovo_display": h.nuovo_display or h.nuovo, "quando": quando,
                        "asset_id": (h.dettaglio or {}).get("asset_id")})
    for r in out:
        r["vecchio"], r["nuovo"] = norm(r["vecchio_display"]), norm(r["nuovo_display"])
    return sorted((r for r in out if r["vecchio"] and r["nuovo"] and r["vecchio"] != r["nuovo"]), key=lambda r: r["quando"])


def _nomi_in_uso() -> dict[str, set[str]]:
    """Nomi usati oggi da una macchina presente, per fonte: un nome ancora in uso non è un alias."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, WatchGuardDispositivo

    from .sostituzione_pc import intune_attivo

    return {
        "Intune": {norm(d.nome) for d in DispositivoIntune.objects.filter(presente=True).only("nome", "presente", "ultima_sync")
                   if intune_attivo(d)},
        "WatchGuard": {norm(h) for h in WatchGuardDispositivo.objects.filter(presente=True).values_list("host", flat=True)},
        "Active Directory": set(ComputerAD.objects.filter(sparito_il__isnull=True).values_list("nome", flat=True)),
    }


def alias(ora=None) -> dict[str, dict]:
    """``{nome_vecchio: rinomina}`` con il nome finale (A→B→C: A e B portano a C)."""
    try:
        elenco = rinomine(ora)
        in_uso = _nomi_in_uso()
    except Exception:  # noqa: BLE001 - senza alias Dispositivi mostra le righe separate, come prima
        logger.exception("Identità PC: rinomine non lette")
        return {}
    mappa = {}
    for r in elenco:  # in ordine di tempo: l'ultima rinomina vince
        if r["vecchio"] in in_uso.get(r["fonte"], set()):
            continue  # il nome vecchio è ancora di una macchina presente: sostituzione, non rinomina
        if any(r["vecchio"] in nomi and r["nuovo"] in nomi for nomi in in_uso.values()):
            continue  # un'altra fonte vede due macchine vive, una per nome: il PC vecchio rinominato e quello nuovo
        mappa[r["vecchio"]] = dict(r)
    for vecchio, r in mappa.items():
        visti, nuovo = {vecchio}, r["nuovo"]
        while nuovo in mappa and nuovo not in visti:
            visti.add(nuovo)
            r["nuovo"], r["nuovo_display"] = mappa[nuovo]["nuovo"], mappa[nuovo]["nuovo_display"]
            nuovo = r["nuovo"]
    return {v: r for v, r in mappa.items() if r["nuovo"] != v}


def propaga(ora=None) -> dict:
    """Il nome nuovo passa ai dati del portale che portano quello vecchio, e un evento SOC per rinomina."""
    from assets.models import Asset
    from core.eventi_sicurezza import segnala
    from security.models import ImprontaPc, SecurityAsset

    esito = {"rinomine": 0, "dispositivi_soc": 0, "impronte": 0, "asset": 0, "eventi": 0}
    for vecchio, r in alias(ora).items():
        esito["rinomine"] += 1
        nuovo, display = r["nuovo"], r["nuovo_display"]
        soc_vecchi = [s for s in SecurityAsset.objects.filter(hostname__istartswith=vecchio) if norm(s.hostname) == vecchio]
        soc_nuovi = [s for s in SecurityAsset.objects.filter(hostname__istartswith=nuovo) if norm(s.hostname) == nuovo]
        for s in soc_vecchi:
            if soc_nuovi:
                # Il report col nome nuovo ha già creato il suo dispositivo SOC: gli passa il collegamento all'asset.
                n = soc_nuovi[0]
                if not n.hub_asset_id and s.hub_asset_id:
                    n.hub_asset_id = s.hub_asset_id
                    n.save(update_fields=["hub_asset", "updated_at"])
                    esito["dispositivi_soc"] += 1
                continue
            s.hostname = display[:255]
            s.save(update_fields=["hostname", "updated_at"])
            soc_nuovi.append(s)
            esito["dispositivi_soc"] += 1
        esito["impronte"] += ImprontaPc.objects.filter(host=vecchio).update(host=nuovo[:255])
        # Asset del registro col nome vecchio, solo se collegato al PC (un altro asset con lo stesso nome resta com'è).
        collegati = {r.get("asset_id")} | {s.hub_asset_id for s in soc_nuovi}
        for a in Asset.objects.filter(pk__in={x for x in collegati if x}):
            if norm(a.name) == vecchio:
                a.name = display[: Asset._meta.get_field("name").max_length]
                a.save(update_fields=["name"])
                esito["asset"] += 1
        evento = segnala("pc_rinominato", chiave=(vecchio, nuovo), una_volta=True,
                         titolo=f"PC rinominato: {r['vecchio_display']} → {display}",
                         dettaglio={"vecchio": r["vecchio_display"], "nuovo": display, "fonte": r["fonte"],
                                    "quando": r["quando"].isoformat() if r["quando"] else ""})
        esito["eventi"] += int(evento is not None)
    return esito


# --- Storico dei nomi e rinomine dall'hardware --------------------------------------------------------

def registra_nomi(ora=None) -> int:
    """Storico dei nomi: per ogni fonte, ID e nome visti oggi, prima/ultima lettura e l'hardware di quel momento."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, NomePc, WatchGuardDispositivo

    from .sostituzione_pc import _mac_set, _seriale, intune_attivo

    ora = ora or timezone.now()
    righe: dict[tuple, dict] = {}

    def metti(fonte, id_fonte, display, seriale="", macs=(), entra=""):
        n = norm(display)
        if n and id_fonte:
            righe[(fonte, str(id_fonte)[:120], n[:255])] = {
                "nome_display": str(display)[:255], "seriale": (seriale or "")[:120], "macs": sorted(macs),
                "entra_device_id": (entra or "").lower()[:64]}

    for d in DispositivoIntune.objects.filter(presente=True).only(
            "intune_id", "nome", "seriale", "mac_wifi", "mac_ethernet", "entra_device_id", "presente", "ultima_sync"):
        if intune_attivo(d, ora):  # un record fermo non dice che il nome è ancora in uso
            metti("Intune", d.intune_id, d.nome, _seriale(d.seriale), _mac_set(d.mac_wifi, d.mac_ethernet), d.entra_device_id)
    for w in WatchGuardDispositivo.objects.filter(presente=True).only("device_id", "host", "host_display", "mac"):
        metti("WatchGuard", w.device_id, w.host_display or w.host, macs=_mac_set(w.mac))
    for c in ComputerAD.objects.filter(sparito_il__isnull=True).only("nome", "nome_display", "object_guid"):
        metti("Active Directory", c.object_guid or c.nome, c.nome_display or c.nome)

    esistenti = {(r.fonte, r.id_fonte, r.nome): r for r in NomePc.objects.filter(ultimo_visto__gte=ora - timedelta(days=400))}
    nuovi, cambiati = [], []
    for (fonte, id_fonte, nome), dati in righe.items():
        r = esistenti.get((fonte, id_fonte, nome))
        if r is None:
            if NomePc.objects.filter(fonte=fonte, id_fonte=id_fonte, nome=nome).exists():
                r = NomePc.objects.get(fonte=fonte, id_fonte=id_fonte, nome=nome)  # visto più di 400 giorni fa
            else:
                nuovi.append(NomePc(fonte=fonte, id_fonte=id_fonte, nome=nome, primo_visto=ora, ultimo_visto=ora, **dati))
                continue
        r.ultimo_visto = ora
        r.nome_display = dati["nome_display"] or r.nome_display
        r.seriale = dati["seriale"] or r.seriale
        r.entra_device_id = dati["entra_device_id"] or r.entra_device_id
        r.macs = sorted(set(r.macs or []) | set(dati["macs"]))[:20]
        cambiati.append(r)
    NomePc.objects.bulk_create(nuovi, batch_size=200)
    aggiorna_righe(cambiati, ["ultimo_visto", "nome_display", "seriale", "entra_device_id", "macs"])
    return len(nuovi)


def _voce(diz, nome, display):
    return diz.setdefault(nome, {"seriali": set(), "macs": set(), "entra": set(), "display": display or nome,
                                 "ultimo": None, "asset_id": None, "asset_ids": set()})


def _hw_vivi(ora=None) -> dict[str, dict]:
    """Nomi in uso oggi in almeno una fonte, con seriali, ID Entra, MAC e asset collegati che le fonti vedono."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, WatchGuardDispositivo

    from .sostituzione_pc import _mac_set, _seriale, intune_attivo

    ora = ora or timezone.now()
    vivi: dict[str, dict] = {}
    for d in DispositivoIntune.objects.filter(presente=True).only(
            "nome", "seriale", "mac_wifi", "mac_ethernet", "entra_device_id", "presente", "ultima_sync", "asset_id"):
        n = norm(d.nome)
        if not n or not intune_attivo(d, ora):
            continue
        v = _voce(vivi, n, d.nome)
        if _seriale(d.seriale):
            v["seriali"].add(_seriale(d.seriale))
        v["macs"] |= _mac_set(d.mac_wifi, d.mac_ethernet)
        if d.entra_device_id:
            v["entra"].add(d.entra_device_id.lower())
        if d.asset_id:
            v["asset_ids"].add(d.asset_id)
    for w in WatchGuardDispositivo.objects.filter(presente=True).only("host", "host_display", "mac", "hub_asset_id"):
        n = norm(w.host)
        if n:
            v = _voce(vivi, n, w.host_display or w.host)
            v["macs"] |= _mac_set(w.mac)
            if w.hub_asset_id:
                v["asset_ids"].add(w.hub_asset_id)
    for c in ComputerAD.objects.filter(sparito_il__isnull=True).only("nome", "nome_display"):
        _voce(vivi, c.nome, c.nome_display or c.nome)
    return vivi


def _hw_storico() -> dict[str, dict]:
    """Ogni nome mai visto con l'hardware di allora: impronte degli asset e storico dei nomi delle fonti."""
    from security.models import ImprontaPc, NomePc

    from .sostituzione_pc import _mac_set, _seriale

    out: dict[str, dict] = {}
    for i in ImprontaPc.objects.only("asset_id", "host", "seriale", "macs", "entra_device_id"):
        n = norm(i.host)
        if not n:
            continue
        v = _voce(out, n, i.host)
        if _seriale(i.seriale):
            v["seriali"].add(_seriale(i.seriale))
        v["macs"] |= _mac_set(*(i.macs or []))
        if i.entra_device_id:
            v["entra"].add(i.entra_device_id.lower())
        v["asset_id"] = v["asset_id"] or i.asset_id
    for r in NomePc.objects.only("nome", "nome_display", "seriale", "macs", "entra_device_id", "ultimo_visto"):
        v = _voce(out, r.nome, r.nome_display)
        if r.seriale:
            v["seriali"].add(r.seriale)
        v["macs"] |= _mac_set(*(r.macs or []))
        if r.entra_device_id:
            v["entra"].add(r.entra_device_id)
        if v["ultimo"] is None or r.ultimo_visto > v["ultimo"]:
            v["ultimo"] = r.ultimo_visto
        if r.nome_display and v["display"] == r.nome:
            v["display"] = r.nome_display
    # Nome scritto sull'asset di un PC che Intune o WatchGuard collegano a quell'asset: se è diverso dal nome di oggi è
    # quello di prima (rinomina avvenuta prima che il portale tenesse lo storico). Solo asset collegati: mai orfani.
    from assets.models import Asset, AssetEndpoint, DispositivoIntune
    from security.models import WatchGuardDispositivo

    collegati = set(DispositivoIntune.objects.filter(presente=True, asset__isnull=False).values_list("asset_id", flat=True))
    collegati |= set(WatchGuardDispositivo.objects.filter(presente=True, hub_asset__isnull=False).values_list("hub_asset_id", flat=True))
    macs_asset: dict[int, set] = {}
    for aid, mac in AssetEndpoint.objects.filter(asset_id__in=collegati).exclude(mac="").values_list("asset_id", "mac"):
        macs_asset.setdefault(aid, set()).update(_mac_set(mac))
    for a in Asset.objects.filter(pk__in=collegati).exclude(status=Asset.STATUS_RETIRED).only("pk", "name", "serial_number"):
        n = norm(a.name)
        if not NOME_HOST.match(n):
            continue
        v = _voce(out, n, a.name.strip())
        if _seriale(a.serial_number) and not v["seriali"]:
            v["seriali"].add(_seriale(a.serial_number))
        v["macs"] |= macs_asset.get(a.pk, set())
        v["asset_id"] = v["asset_id"] or a.pk
    # L'impronta tiene il nome normalizzato: per mostrarlo si usa quello scritto dal dispositivo SOC dell'asset.
    da_scrivere = {h["asset_id"] for n, h in out.items() if h["asset_id"] and h["display"] == n}
    if da_scrivere:
        from security.models import SecurityAsset

        for host, aid in SecurityAsset.objects.filter(hub_asset_id__in=da_scrivere).values_list("hostname", "hub_asset_id"):
            v = out.get(norm(host))
            if v is not None and v["asset_id"] == aid and v["display"] == norm(host):
                v["display"] = host.split(".")[0]
    return out


def _candidati(h: dict, vivi: dict, vecchio: str) -> tuple[list, list]:
    """Macchine vive che hanno l'hardware del nome sparito: (prove forti, indizi). Seriali diversi = altro PC."""
    forti, indizi = [], []
    for nome, v in vivi.items():
        if nome == vecchio:
            continue
        perche = []
        if h["seriali"] & v["seriali"]:
            perche.append("stesso seriale " + ", ".join(sorted(h["seriali"] & v["seriali"])))
        if h["entra"] & v["entra"]:
            perche.append("stessa installazione di Windows (ID Entra)")
        if perche:
            forti.append((nome, v, perche))
            continue
        comuni = h["macs"] & v["macs"]
        if comuni and not (h["seriali"] and v["seriali"]):
            indizi.append((nome, v, ["stesso MAC " + ", ".join(sorted(comuni))]))
    return forti, indizi


def riconosci_hardware(ora=None) -> dict:
    """Nomi spariti da tutte le fonti la cui macchina è viva sotto un altro nome → ``RinominaPc``."""
    from core.eventi_sicurezza import segnala
    from security.models import RinominaPc

    ora = ora or timezone.now()
    vivi, storico = _hw_vivi(ora), _hw_storico()
    gia = {(r.vecchio, r.nuovo): r.stato for r in RinominaPc.objects.only("vecchio", "nuovo", "stato")}
    aperti = {v for (v, _n), stato in gia.items() if stato != RinominaPc.SCARTATA}
    note = {r["vecchio"] for r in rinomine(ora)}
    esito = {"automatiche": 0, "da_verificare": 0}
    for vecchio, h in storico.items():
        if vecchio in vivi or vecchio in aperti or vecchio in note:
            continue
        if h["ultimo"] and h["ultimo"] < ora - timedelta(days=GIORNI_ALIAS):
            continue  # sparito da troppo tempo: non è più un nome da collegare
        forti, indizi = _candidati(h, vivi, vecchio)
        if len(forti) == 1:
            (nuovo, v, perche), stato, prova = forti[0], RinominaPc.AUTOMATICA, "forte"
        elif not forti and len(indizi) == 1:
            (nuovo, v, perche), stato, prova = indizi[0], RinominaPc.DA_VERIFICARE, "indizio"
        else:
            continue  # nessuna somiglianza, o più macchine candidate: lo dice l'avviso dei nomi orfani
        if (vecchio, nuovo) in gia:
            continue  # già segnata come «è un altro PC»
        if stato == RinominaPc.AUTOMATICA and h["asset_id"] and v["asset_ids"] and h["asset_id"] not in v["asset_ids"]:
            # Stessa macchina ma due asset diversi nel registro: decide una persona quale tenere.
            stato, perche = RinominaPc.DA_VERIFICARE, perche + ["la macchina è già collegata a un altro asset"]
        RinominaPc.objects.create(
            vecchio=vecchio[:255], vecchio_display=h["display"][:255], nuovo=nuovo[:255], nuovo_display=v["display"][:255],
            prova=prova, motivo="; ".join(perche)[:300], dettaglio={"asset_id": h["asset_id"]}, stato=stato, rilevata_il=ora)
        if stato == RinominaPc.AUTOMATICA:
            esito["automatiche"] += 1
        else:
            esito["da_verificare"] += 1
            segnala("pc_rinomina_da_verificare", chiave=(vecchio, nuovo), una_volta=True,
                    titolo=f"Rinomina da verificare: {h['display']} → {v['display']}",
                    dettaglio={"vecchio": h["display"], "nuovo": v["display"], "motivo": "; ".join(perche)})
    return esito


def da_verificare(nome=None):
    """Rinomine dall'hardware in attesa di conferma (tutte, o quelle verso il PC ``nome``)."""
    from security.models import RinominaPc

    qs = RinominaPc.objects.filter(stato=RinominaPc.DA_VERIFICARE)
    return list(qs.filter(nuovo=norm(nome)) if nome is not None else qs)


def decidi(r, *, conferma: bool, utente: str = "") -> None:
    """«Conferma rinomina» o «È un altro PC». Confermata vale come le rinomine delle fonti (propaga subito)."""
    from security.models import RinominaPc

    r.stato = RinominaPc.CONFERMATA if conferma else RinominaPc.SCARTATA
    r.deciso_da, r.deciso_il = (utente or "")[:150], timezone.now()
    r.save(update_fields=["stato", "deciso_da", "deciso_il"])
    if conferma:
        propaga()


def nomi_precedenti(nome) -> list[dict]:
    """Nomi avuti dal PC ``nome``: stesso ID nelle fonti con un altro nome, rinomine riconosciute (anche A→B→C)."""
    from django.db.models import Q

    from security.models import NomePc

    n = norm(nome)
    out: dict[str, dict] = {}
    chiavi = list(NomePc.objects.filter(nome=n).values_list("fonte", "id_fonte"))
    if chiavi:
        filtro = Q()
        for fonte, id_fonte in chiavi:
            filtro |= Q(fonte=fonte, id_fonte=id_fonte)
        for r in NomePc.objects.filter(filtro).exclude(nome=n):
            v = out.setdefault(r.nome, {"nome": r.nome_display or r.nome, "fonti": set(), "dal": r.primo_visto, "al": r.ultimo_visto})
            v["fonti"].add(r.fonte)
            v["dal"], v["al"] = min(v["dal"], r.primo_visto), max(v["al"], r.ultimo_visto)
    for vecchio, r in alias().items():
        if r["nuovo"] == n:
            v = out.setdefault(vecchio, {"nome": r["vecchio_display"], "fonti": set(), "dal": None, "al": r["quando"]})
            v["fonti"].add(r["fonte"])
            v["al"] = v["al"] or r["quando"]
    for v in out.values():
        v["fonti"] = sorted(v["fonti"])
    return sorted(out.values(), key=lambda v: v["al"] or timezone.now(), reverse=True)


def orfani(ora=None) -> list[dict]:
    """Nomi spariti da tutte le fonti da ``GIORNI_ORFANO`` giorni, ancora sull'asset in uso di un PC, senza rinomina."""
    from django.db.models import Min

    from assets.models import Asset
    from security.models import NomePc, PcFuoriRete, RinominaPc, SecurityAsset

    ora = ora or timezone.now()
    inizio = NomePc.objects.aggregate(m=Min("primo_visto"))["m"]
    if inizio is None:
        return []  # storico non ancora cominciato: non si sa da quando un nome manca
    vivi, storico = _hw_vivi(ora), _hw_storico()
    gestiti = set(RinominaPc.objects.exclude(stato=RinominaPc.SCARTATA).values_list("vecchio", flat=True)) | set(alias(ora))
    asset_di = {n: h["asset_id"] for n, h in storico.items() if h["asset_id"]}
    for host, aid in SecurityAsset.objects.filter(hub_asset__isnull=False).values_list("hostname", "hub_asset_id"):
        if norm(host) in storico:
            asset_di.setdefault(norm(host), aid)
    # Asset che una fonte vede già sotto un nome vivo: la macchina c'è (collegamento già passato al nome nuovo).
    asset_vivi = {aid for n, aid in asset_di.items() if n in vivi}
    for v in vivi.values():
        asset_vivi |= v["asset_ids"]
    in_uso = {a.pk: a for a in Asset.objects.filter(pk__in=set(asset_di.values()), status=Asset.STATUS_IN_USE).only("pk", "asset_tag", "name")}
    fuori = set(PcFuoriRete.objects.values_list("asset_id", flat=True))
    out = []
    for nome, h in storico.items():
        aid = asset_di.get(nome)
        if nome in vivi or nome in gestiti or aid not in in_uso or aid in fuori or aid in asset_vivi:
            continue
        ultimo = h["ultimo"] or inizio
        if ultimo > ora - timedelta(days=GIORNI_ORFANO):
            continue
        forti, indizi = _candidati(h, vivi, nome)
        out.append({"nome": nome, "display": h["display"], "asset": in_uso[aid], "ultimo": h["ultimo"],
                    "candidati": [{"nome": v["display"], "perche": "; ".join(p)} for _n, v, p in (forti or indizi)[:5]]})
    return sorted(out, key=lambda o: o["ultimo"] or inizio)


def segnala_orfani(ora=None) -> int:
    from core.eventi_sicurezza import segnala

    nuovi = 0
    for o in orfani(ora)[:MAX_ORFANI_PER_GIRO]:
        simili = ", ".join(f"{c['nome']} ({c['perche']})" for c in o["candidati"]) or "nessuna macchina con lo stesso hardware"
        evento = segnala("pc_nome_orfano", chiave=(o["nome"],), una_volta=True,
                         titolo=f"PC non più visto da nessuna fonte: {o['display']} (asset #{o['asset'].asset_tag})",
                         dettaglio={"pc": o["display"], "asset": o["asset"].asset_tag,
                                    "ultimo": o["ultimo"].isoformat() if o["ultimo"] else "prima dello storico dei nomi",
                                    "simili": simili})
        nuovi += int(evento is not None)
    return nuovi


def protetti(alias_map: dict | None = None) -> set[str]:
    """Nomi con almeno una protezione: agente WatchGuard, Defender (inventario) o Intune. Con gli alias risolti."""
    from assets.models import DispositivoIntune
    from security.models import SoftwareInstallation, WatchGuardDispositivo

    nomi = {norm(h) for h in WatchGuardDispositivo.objects.filter(presente=True, gestito=True).values_list("host", flat=True)}
    nomi |= {norm(n) for n in DispositivoIntune.objects.filter(presente=True).values_list("nome", flat=True)}
    for host, fonti in SoftwareInstallation.objects.filter(still_detected=True, source_kind="defender").values_list(
            "host", "fonti").distinct().iterator():
        nomi.add(norm(host))
    alias_map = alias_map if alias_map is not None else alias()
    nomi |= {r["nuovo"] for v, r in alias_map.items() if v in nomi}
    nomi.discard("")
    return nomi


def nuove_senza_protezione(ora=None) -> list[dict]:
    """Macchine comparse negli ultimi ``GIORNI_NUOVO`` giorni (AD o WatchGuard senza agente) ancora senza protezione."""
    from security.models import ComputerAD, WatchGuardDispositivo

    ora = ora or timezone.now()
    limite = ora - timedelta(days=GIORNI_NUOVO)
    trovate: dict[str, dict] = {}
    for c in ComputerAD.objects.filter(sparito_il__isnull=True, abilitato=True, creato_ad_il__gte=limite):
        trovate[c.nome] = {"nome": c.nome, "display": c.nome_display or c.nome, "fonte": "Active Directory",
                           "dal": c.creato_ad_il, "sistema": c.sistema}
    for w in WatchGuardDispositivo.objects.filter(presente=True, gestito=False, primo_visto__gte=limite):
        n = norm(w.host)
        if n and n not in trovate:
            trovate[n] = {"nome": n, "display": w.host_display or w.host, "fonte": "WatchGuard (in rete, senza agente)",
                          "dal": w.primo_visto, "sistema": w.sistema}
    if not trovate:
        return []
    ok = protetti()
    return sorted((t for t in trovate.values() if t["nome"] not in ok), key=lambda t: t["dal"] or ora)


def segnala_nuove(ora=None) -> int:
    from core.eventi_sicurezza import segnala

    ora = ora or timezone.now()
    nuovi = 0
    for t in nuove_senza_protezione(ora):
        if t["dal"] and ora - t["dal"] < timedelta(hours=ORE_TOLLERANZA):
            continue  # l'agente si installa di solito nelle prime ore
        evento = segnala("pc_nuovo_senza_protezione", chiave=(t["nome"],), una_volta=True,
                         titolo=f"Macchina nuova senza protezione: {t['display']}",
                         dettaglio={"pc": t["display"], "fonte": t["fonte"], "sistema": t["sistema"],
                                    "dal": t["dal"].isoformat() if t["dal"] else ""})
        nuovi += int(evento is not None)
    return nuovi


def aggiorna(ora=None) -> dict:
    """Dopo ogni lettura di Intune, WatchGuard e AD: storico dei nomi, rinomine (fonti e hardware), avvisi."""
    esito = {}
    for chiave, fn in (("nomi", registra_nomi), ("hardware", riconosci_hardware)):
        try:
            esito[chiave] = fn(ora)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Identità PC: %s non aggiornato", chiave)
            esito[chiave] = {"errore": str(exc)[:300]}
    try:
        esito["propaga"] = propaga(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: rinomine non propagate")
        esito["propaga"] = {"errore": str(exc)[:300]}
    try:
        esito["nuove_senza_protezione"] = segnala_nuove(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: macchine nuove non controllate")
        esito["nuove_senza_protezione"] = {"errore": str(exc)[:300]}
    try:
        esito["nomi_orfani"] = segnala_orfani(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: nomi orfani non controllati")
        esito["nomi_orfani"] = {"errore": str(exc)[:300]}
    try:
        from assets.services import proposte_fonti

        esito["proposte_asset"] = proposte_fonti.aggiorna(ora)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Identità PC: proposte dalle fonti per gli asset non aggiornate")
        esito["proposte_asset"] = {"errore": str(exc)[:300]}
    return esito
