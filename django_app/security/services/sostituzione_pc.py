"""PC sostituiti con lo stesso nome: riconoscimento e conferma.

Il portale riconosce i PC dal nome (``pc_overview``: «il nome è l'unica chiave comune ai fornitori»). Quando un
PC nuovo prende nome e IP di quello vecchio, eredita la sua scheda SOC, lo storico, le CVE e l'asset del registro;
il vecchio, rinominato, compare come un PC nuovo senza asset.

La lettura «sostituzioni_pc» (ogni ora) confronta, per ogni PC collegato a un asset, ciò che le fonti vedono
oggi con l'identità dell'asset (seriale, MAC dei punti rete e dei dispositivi Intune collegati):

* **prove forti** (bastano da sole): Intune vede il PC con un seriale diverso da quello dell'asset; il dispositivo
  Intune con il seriale dell'asset ora ha un altro nome;
* **indizi** (ne servono due da fonti diverse, perché un MAC può essere di una docking o di un adattatore USB):
  WatchGuard vede il PC con MAC diversi da quelli noti; il MAC dell'asset ora è su un PC con un altro nome
  (WatchGuard o DHCP); l'IP dell'asset risponde con un MAC sconosciuto.

Non cambia niente da sola: scrive una ``SostituzionePc`` da decidere. La conferma (``conferma``) ricollega asset,
Intune, indirizzi di rete, software e CVE e archiva lo storico del vecchio; «Non è sostituito» (``scarta``) la
toglie e non la ripropone per lo stesso seriale o MAC.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime, time

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

FORTE = "forte"
INDIZIO = "indizio"


def norm(nome) -> str:
    return (nome or "").strip().lower().split(".")[0]


def _mac_set(*valori) -> set[str]:
    from assets.services.mac import normalizza_mac

    out = set()
    for v in valori:
        for parte in str(v or "").replace(",", " ").split():
            m = normalizza_mac(parte)
            if m:
                out.add(m)
    return out


def _seriale(s) -> str:
    from assets.services.intune import seriale_valido

    return seriale_valido(s).upper()


def _impronta(host: str, asset_id, seriale: str, macs) -> str:
    seme = "|".join([host, str(asset_id or ""), seriale or " ".join(sorted(macs))])
    return hashlib.sha256(seme.encode()).hexdigest()


# --- Riconoscimento -------------------------------------------------------------------------------

class _Dati:
    """Tutto ciò che serve al confronto, letto una volta per giro."""

    def __init__(self):
        from assets.models import Asset, AssetEndpoint, DispositivoIntune, IndirizzoRete
        from security.models import SecurityAsset, WatchGuardDispositivo

        self.collegati: dict[str, object] = {}
        self.display: dict[str, str] = {}
        for sa in SecurityAsset.objects.filter(hub_asset__isnull=False).select_related("hub_asset").order_by("id"):
            h = norm(sa.hostname)
            if h and not h.replace(".", "").isdigit():
                self.collegati.setdefault(h, sa.hub_asset)
                self.display.setdefault(h, sa.hostname.split(".")[0])
        self.intune = list(DispositivoIntune.objects.all())
        for d in self.intune:
            if d.presente and d.asset_id and norm(d.nome):
                self.collegati.setdefault(norm(d.nome), d.asset)
                self.display.setdefault(norm(d.nome), d.nome)
        self.collegati = {h: a for h, a in self.collegati.items() if a.status != Asset.STATUS_RETIRED}
        ids = {a.pk for a in self.collegati.values()}
        self.seriali: dict[int, set[str]] = {}
        self.macs: dict[int, set[str]] = {}
        for a in self.collegati.values():
            s = _seriale(a.serial_number)
            self.seriali.setdefault(a.pk, set()).update({s} if s else set())
        for e in AssetEndpoint.objects.filter(asset_id__in=ids).exclude(mac="").only("asset_id", "mac"):
            self.macs.setdefault(e.asset_id, set()).update(_mac_set(e.mac))
        for d in self.intune:
            if d.asset_id in ids:
                s = _seriale(d.seriale)
                if s:
                    self.seriali.setdefault(d.asset_id, set()).add(s)
                self.macs.setdefault(d.asset_id, set()).update(_mac_set(d.mac_wifi, d.mac_ethernet))
        self.wg = list(WatchGuardDispositivo.objects.filter(presente=True, gestito=True).only("host", "host_display", "mac", "ip", "letto_il"))
        self.rete = list(IndirizzoRete.objects.exclude(mac="").only("ip", "mac", "nome_dhcp", "nomi_dns", "asset_id", "prima_vista"))


def _nome_rete(r) -> str:
    return norm(r.nome_dhcp or (r.nomi_dns[0] if r.nomi_dns else ""))


def prove_per(host: str, asset, dati: _Dati) -> dict | None:
    """Prove che il PC «host» non è più la macchina dell'asset; None se non bastano."""
    seriali_a = dati.seriali.get(asset.pk, set())
    macs_a = dati.macs.get(asset.pk, set())
    prove, seriale_nuovo, macs_nuovi, vecchio_ora, dal = [], "", set(), "", None
    for d in dati.intune:
        if not d.presente:
            continue
        s = _seriale(d.seriale)
        if norm(d.nome) == host:
            if s and seriali_a and s not in seriali_a:
                prove.append({"fonte": "Intune", "forza": FORTE,
                              "testo": f"«{d.nome}» ha il seriale {s}; l'asset #{asset.asset_tag} ha {', '.join(sorted(seriali_a))}."})
                seriale_nuovo = s
                macs_nuovi |= _mac_set(d.mac_wifi, d.mac_ethernet)
                dal = d.registrato_il or dal
        elif (d.asset_id == asset.pk or (s and s in seriali_a)) and norm(d.nome):
            quale = s or "collegato all'asset"
            prove.append({"fonte": "Intune", "forza": FORTE,
                          "testo": f"Il dispositivo con il seriale dell'asset ({quale}) ora si chiama «{d.nome}»."})
            vecchio_ora = vecchio_ora or d.nome
    for w in dati.wg:
        macs_w = _mac_set(w.mac)
        if not macs_w or not macs_a:
            continue
        if w.host == host and not (macs_w & macs_a):
            prove.append({"fonte": "WatchGuard", "forza": INDIZIO,
                          "testo": f"«{w.host_display or w.host}» ha MAC {', '.join(sorted(macs_w))}, diversi da quelli noti dell'asset."})
            macs_nuovi |= macs_w
        elif w.host != host and macs_w & macs_a:
            prove.append({"fonte": "WatchGuard", "forza": INDIZIO,
                          "testo": f"Il MAC dell'asset {', '.join(sorted(macs_w & macs_a))} ora è su «{w.host_display or w.host}»."})
            vecchio_ora = vecchio_ora or (w.host_display or w.host)
    for r in dati.rete:
        mac = next(iter(_mac_set(r.mac)), "")
        if not mac or not macs_a:
            continue
        nome = _nome_rete(r)
        if r.asset_id == asset.pk and nome == host and mac not in macs_a:
            prove.append({"fonte": "DHCP", "forza": INDIZIO,
                          "testo": f"L'IP {r.ip} dell'asset ora risponde con il MAC {mac}, che l'asset non ha."})
            macs_nuovi.add(mac)
            dal = dal or r.prima_vista
        elif mac in macs_a and nome and nome != host:
            prove.append({"fonte": "DHCP", "forza": INDIZIO, "testo": f"Il MAC dell'asset {mac} ora ha l'IP {r.ip} con il nome «{nome}»."})
    forti = any(p["forza"] == FORTE for p in prove)
    fonti_indizi = {p["fonte"] for p in prove if p["forza"] == INDIZIO}
    if not forti and len(fonti_indizi) < 2:
        return None
    vivo = (any(d.presente and norm(d.nome) == host for d in dati.intune) or any(w.host == host for w in dati.wg)
            or any(_nome_rete(r) == host for r in dati.rete))
    if not (seriale_nuovo or macs_nuovi or vivo):
        return None  # nessuna macchina usa più questo nome: il PC è solo stato rinominato, non sostituito
    return {"prove": prove, "seriale_nuovo": seriale_nuovo, "mac_nuovi": macs_nuovi, "nome_vecchio_ora": vecchio_ora,
            "seriale_vecchio": ", ".join(sorted(seriali_a)), "dal": dal}


def rileva(ora=None) -> dict:
    """Aggiorna le proposte: nuove, ancora valide (prove rinfrescate) e quelle che non reggono più (tolte)."""
    from security.models import SostituzionePc as S

    ora = ora or timezone.now()
    dati = _Dati()
    viste, nuove = set(), 0
    for host, asset in dati.collegati.items():
        esito = prove_per(host, asset, dati)
        if esito is None:
            continue
        imp = _impronta(host, asset.pk, esito["seriale_nuovo"], esito["mac_nuovi"])
        viste.add(imp)
        riga = S.objects.filter(impronta=imp).first()
        if riga is not None and riga.stato != S.PROPOSTA:
            continue
        dal = esito["dal"]
        campi = {"host_display": dati.display.get(host, host)[:255], "asset_vecchio": asset, "prove": esito["prove"],
                 "seriale_nuovo": esito["seriale_nuovo"][:120], "seriale_vecchio": esito["seriale_vecchio"][:120],
                 "mac_nuovi": " ".join(sorted(esito["mac_nuovi"]))[:400], "nome_vecchio_ora": esito["nome_vecchio_ora"][:255],
                 "vista_il": ora}
        if riga is None:
            S.objects.create(host=host, impronta=imp, rilevata_il=ora,
                             sostituito_il=timezone.localtime(dal).date() if isinstance(dal, datetime) else None, **campi)
            nuove += 1
        else:
            for k, v in campi.items():
                setattr(riga, k, v)
            riga.save()
    tolte, _ = S.objects.filter(stato=S.PROPOSTA).exclude(impronta__in=viste).delete()
    return {"pc_controllati": len(dati.collegati), "nuove": nuove, "da_decidere": S.objects.filter(stato=S.PROPOSTA).count(),
            "tolte": tolte}


def run(**_kwargs) -> dict:
    """Funzione della lettura ``sostituzioni_pc`` (``services.letture``)."""
    return rileva()


def da_decidere():
    from security.models import SostituzionePc as S

    return list(S.objects.filter(stato=S.PROPOSTA).select_related("asset_vecchio").order_by("host"))


def per_pc(nome: str):
    """La proposta da decidere o l'ultima confermata del PC (scheda PC)."""
    from security.models import SostituzionePc as S

    qs = S.objects.filter(host=norm(nome)).select_related("asset_vecchio", "asset_nuovo")
    return qs.filter(stato=S.PROPOSTA).first() or qs.filter(stato=S.CONFERMATA).order_by("-deciso_il").first()


def asset_col_seriale(seriale: str):
    """Asset del registro (non dismesso) con questo seriale, se uno solo."""
    from assets.models import Asset

    if not seriale:
        return None
    trovati = list(Asset.objects.filter(serial_number__iexact=seriale).exclude(status=Asset.STATUS_RETIRED)[:2])
    return trovati[0] if len(trovati) == 1 else None


# --- Decisione ------------------------------------------------------------------------------------

NUOVO_ESISTENTE = "esistente"
NUOVO_CREA = "crea"
NUOVO_NESSUNO = "nessuno"
VECCHIO_RINOMINA = "rinomina"
VECCHIO_DISMETTI = "dismetti"
VECCHIO_LASCIA = "lascia"


def _crea_asset(s, vecchio):
    from assets.models import Asset, DispositivoIntune

    d = next((x for x in DispositivoIntune.objects.filter(presente=True) if norm(x.nome) == s.host
              and _seriale(x.seriale) == s.seriale_nuovo), None) if s.seriale_nuovo else None
    nuovo = Asset(name=(s.host_display or s.host)[:255], status=Asset.STATUS_IN_USE,
                  asset_type=vecchio.asset_type if vecchio else Asset.TYPE_PC,
                  asset_category=vecchio.asset_category if vecchio else None, reparto=vecchio.reparto if vecchio else "",
                  manufacturer=(d.produttore if d else "") or None, model=(d.modello if d else "") or None,
                  serial_number=s.seriale_nuovo or None,
                  assignment_to=vecchio.assignment_to if vecchio else "",
                  assigned_legacy_user_id=vecchio.assigned_legacy_user_id if vecchio else None,
                  notes=f"Creato dalla sostituzione del PC «{s.host_display or s.host}»"
                        + (f": sostituisce l'asset #{vecchio.asset_tag}." if vecchio else "."))
    nuovo.save()
    return nuovo


def conferma(s, *, scelta_nuovo: str, asset_esistente=None, scelta_vecchio: str, dal: date | None, utente: str = "") -> dict:
    """Conferma la sostituzione: ricollega tutto al PC giusto e archiva lo storico del vecchio. Ritorna cosa ha cambiato."""
    from assets.models import Asset, DispositivoIntune, IndirizzoRete
    from security.models import (
        SecurityAsset,
        SecurityCveImpact,
        SecurityCveRisoluzione,
        SoftwareInstallation,
        SostituzionePc,
        WatchGuardDispositivo,
    )

    if s.stato != SostituzionePc.PROPOSTA:
        raise ValueError("Questa sostituzione è già stata decisa.")
    vecchio = s.asset_vecchio
    dal = dal or s.sostituito_il or timezone.localdate()
    inizio = timezone.make_aware(datetime.combine(dal, time.min))
    host, vecchio_ora = s.host, norm(s.nome_vecchio_ora)
    macs_nuovi = set(s.mac_nuovi.split())
    esito: dict = {}
    with transaction.atomic():
        if scelta_nuovo == NUOVO_ESISTENTE and asset_esistente is not None:
            nuovo = asset_esistente
        elif scelta_nuovo == NUOVO_CREA:
            nuovo = _crea_asset(s, vecchio)
            esito["asset_creato"] = nuovo.asset_tag
        else:
            nuovo = None
        if nuovo is not None and vecchio is not None and nuovo.pk == vecchio.pk:
            raise ValueError("Il PC nuovo non può restare sull'asset del vecchio.")

        sa = SecurityAsset.objects.filter(hostname__iexact=host) | SecurityAsset.objects.filter(hostname__istartswith=f"{host}.")
        esito["schede_soc"] = sa.update(hub_asset=nuovo)
        esito["watchguard"] = WatchGuardDispositivo.objects.filter(host=host).update(hub_asset=nuovo)
        intune_nuovi = intune_vecchi = 0
        seriali_vecchi = {x.strip() for x in s.seriale_vecchio.split(",") if x.strip()}
        for d in DispositivoIntune.objects.all():
            if norm(d.nome) == host and d.presente and d.asset_id in (None, getattr(vecchio, "pk", None)):
                if (s.seriale_nuovo and _seriale(d.seriale) == s.seriale_nuovo) or not s.seriale_nuovo:
                    d.asset = nuovo
                    d.save(update_fields=["asset", "aggiornato_il"])
                    intune_nuovi += 1
            elif vecchio is not None and norm(d.nome) != host and _seriale(d.seriale) in seriali_vecchi and d.asset_id is None:
                d.asset = vecchio
                d.save(update_fields=["asset", "aggiornato_il"])
                intune_vecchi += 1
        esito["intune_pc_nuovo"], esito["intune_pc_vecchio"] = intune_nuovi, intune_vecchi
        ip = 0
        if vecchio is not None:
            for r in IndirizzoRete.objects.filter(asset=vecchio):
                if _nome_rete(r) == host or (r.mac and r.mac in macs_nuovi):
                    r.asset, r.asset_proposto, r.motivo_proposta = nuovo, None, ""
                    r.save(update_fields=["asset", "asset_proposto", "motivo_proposta", "aggiornato_il"])
                    ip += 1
        esito["indirizzi_ip"] = ip

        sw = SoftwareInstallation.objects.filter(host=host)
        esito["software_pc_nuovo"] = sw.filter(still_detected=True).update(hub_asset=nuovo)
        esito["software_archiviati"] = sw.filter(still_detected=False, last_seen_at__lt=inizio).update(hub_asset=vecchio)
        esito["cve_ricollegate"] = SecurityCveImpact.objects.filter(host=host).update(hub_asset=nuovo)
        esito["cve_date_azzerate"] = SecurityCveImpact.objects.filter(host=host, aperta_dal__lt=inizio).update(aperta_dal=inizio)
        # Le CVE «risolte» dal cambio di macchina non sono correzioni: il PC vecchio non c'è più con quel nome.
        esito["cve_non_correzioni"] = SecurityCveRisoluzione.objects.filter(
            host=host, risolta_il__gte=inizio, come__in=SecurityCveRisoluzione.CORREZIONI,
        ).update(come=SecurityCveRisoluzione.PC_ASSENTE, hub_asset=vecchio)
        if vecchio is not None and vecchio_ora and vecchio_ora != host:
            esito["pc_vecchio_ricollegato"] = (
                SecurityAsset.objects.filter(hostname__iexact=vecchio_ora, hub_asset__isnull=True).update(hub_asset=vecchio)
                + WatchGuardDispositivo.objects.filter(host=vecchio_ora).update(hub_asset=vecchio)
                + SoftwareInstallation.objects.filter(host=vecchio_ora, hub_asset__isnull=True).update(hub_asset=vecchio)
            )

        if vecchio is not None:
            nota = f"{timezone.localdate():%d/%m/%Y}: PC sostituito"
            nota += f" dall'asset #{nuovo.asset_tag}" if nuovo is not None else ""
            nota += f" (il nome «{s.host_display or host}» resta al PC nuovo)."
            campi = ["notes", "updated_at"]
            if scelta_vecchio == VECCHIO_RINOMINA and s.nome_vecchio_ora:
                esito["asset_vecchio_rinominato"] = f"{vecchio.name} → {s.nome_vecchio_ora}"
                vecchio.name = s.nome_vecchio_ora[:255]
                campi.append("name")
            elif scelta_vecchio == VECCHIO_DISMETTI:
                vecchio.status = Asset.STATUS_RETIRED
                campi.append("status")
                esito["asset_vecchio_dismesso"] = vecchio.asset_tag
            vecchio.notes = f"{vecchio.notes.rstrip()}\n{nota}".strip()
            vecchio.save(update_fields=campi)

        s.stato, s.asset_nuovo, s.sostituito_il = SostituzionePc.CONFERMATA, nuovo, dal
        s.deciso_da, s.deciso_il, s.esito = (utente or "")[:150], timezone.now(), esito
        s.save()
    return esito


def scarta(s, *, utente: str = "") -> None:
    from security.models import SostituzionePc

    s.stato, s.deciso_da, s.deciso_il = SostituzionePc.SCARTATA, (utente or "")[:150], timezone.now()
    s.save(update_fields=["stato", "deciso_da", "deciso_il"])


ETICHETTE_ESITO = {
    "asset_creato": "Asset creato",
    "schede_soc": "Schede SOC ricollegate",
    "watchguard": "Righe WatchGuard ricollegate",
    "intune_pc_nuovo": "Dispositivo Intune del PC nuovo collegato",
    "intune_pc_vecchio": "Dispositivo Intune del PC vecchio ricollegato",
    "indirizzi_ip": "Indirizzi IP ricollegati",
    "software_pc_nuovo": "Programmi del PC nuovo ricollegati",
    "software_archiviati": "Programmi del PC vecchio archiviati sul suo asset",
    "cve_ricollegate": "CVE ricollegate",
    "cve_date_azzerate": "CVE con «aperta dal» riportata alla data di sostituzione",
    "cve_non_correzioni": "CVE «risolte» dal cambio macchina, non contate come correzioni",
    "pc_vecchio_ricollegato": "Righe del PC vecchio (nome nuovo) ricollegate al suo asset",
    "asset_vecchio_rinominato": "Asset vecchio rinominato",
    "asset_vecchio_dismesso": "Asset vecchio dismesso",
}


def esito_leggibile(esito: dict) -> list[tuple[str, object]]:
    return [(ETICHETTE_ESITO.get(k, k), v) for k, v in (esito or {}).items() if v]
