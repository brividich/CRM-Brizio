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
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

FORTE = "forte"
INDIZIO = "indizio"
IMPRONTA_INTUNE_FERMO_GIORNI = 3  # niente prima impronta da un dispositivo Intune fermo da più giorni
INTUNE_FERMO_GIORNI = 30  # un dispositivo Intune che non si sincronizza da più giorni è un record rimasto, non un PC in uso


def intune_attivo(d, ora=None) -> bool:
    """Il record Intune è di una macchina in uso: presente e sincronizzato negli ultimi ``INTUNE_FERMO_GIORNI``."""
    if not d.presente:
        return False
    if d.ultima_sync is None:
        return True
    return d.ultima_sync >= (ora or timezone.now()) - timedelta(days=INTUNE_FERMO_GIORNI)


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


def _impronta(host: str, asset_id, identita: str) -> str:
    """Chiave stabile della proposta: PC, asset e identità della macchina nuova (seriale, dispositivo Intune, o
    «indizi» se ci sono solo MAC visti in rete, che cambiano con docking e adattatori)."""
    seme = "|".join([host, str(asset_id or ""), identita or "indizi"])
    return hashlib.sha256(seme.encode()).hexdigest()


ATTESA_PRIMA_DI_TOGLIERE = timedelta(hours=6)  # una lettura saltata non fa sparire le proposte


# --- Riconoscimento -------------------------------------------------------------------------------

class _Dati:
    """Tutto ciò che serve al confronto, letto e indicizzato una volta per giro (niente scansioni per ogni PC)."""

    def __init__(self, ora=None):
        from assets.models import Asset, AssetEndpoint, DispositivoIntune, IndirizzoRete
        from security.models import SecurityAsset, SostituzionePc, WatchGuardDispositivo

        ora = ora or timezone.now()
        self.collegati: dict[str, object] = {}
        self.display: dict[str, str] = {}
        for sa in SecurityAsset.objects.filter(hub_asset__isnull=False).select_related("hub_asset").order_by("id"):
            h = norm(sa.hostname)
            if h and not h.replace(".", "").isdigit():
                self.collegati.setdefault(h, sa.hub_asset)
                self.display.setdefault(h, sa.hostname.split(".")[0])

        # Sostituzioni già confermate: il PC vecchio (seriali, asset) non è più una prova contro quel nome.
        self.confermate: dict[str, tuple[set[str], int | None]] = {}
        for c in SostituzionePc.objects.filter(stato=SostituzionePc.CONFERMATA).only("host", "seriale_vecchio", "asset_vecchio_id"):
            ser, _aid = self.confermate.get(c.host, (set(), None))
            ser |= {_seriale(x) for x in c.seriale_vecchio.split(",") if _seriale(x)}
            self.confermate[c.host] = (ser, c.asset_vecchio_id)

        # Intune: solo i dispositivi in uso; per ogni nome il più recente (il record del PC vecchio con lo stesso
        # nome resta in Intune per settimane). Ordine fisso: le proposte non cambiano da un giro all'altro.
        attivi = sorted((d for d in DispositivoIntune.objects.select_related("asset") if intune_attivo(d, ora)),
                        key=lambda d: (-(d.ultima_sync.timestamp() if d.ultima_sync else 0), d.intune_id))
        self.intune, self.intune_nome = [], {}
        for d in attivi:
            n = norm(d.nome)
            if n and n in self.intune_nome:
                continue
            if n:
                self.intune_nome[n] = d
            self.intune.append(d)
        self.intune_seriale: dict[str, list] = {}
        self.intune_asset: dict[int, list] = {}
        for d in self.intune:
            d.s_norm = _seriale(d.seriale)
            d.macs = _mac_set(d.mac_wifi, d.mac_ethernet)
            if d.s_norm:
                self.intune_seriale.setdefault(d.s_norm, []).append(d)
            if d.asset_id:
                self.intune_asset.setdefault(d.asset_id, []).append(d)
                n = norm(d.nome)
                vecchio_di = self.confermate.get(n, (set(), None))
                if n and d.asset_id != vecchio_di[1] and d.s_norm not in vecchio_di[0]:
                    self.collegati.setdefault(n, d.asset)
                    self.display.setdefault(n, d.nome)
        self.collegati = {h: a for h, a in self.collegati.items() if a.status != Asset.STATUS_RETIRED}
        ids = {a.pk for a in self.collegati.values()}

        # Identità dell'asset: il seriale scritto sull'asset; quelli dei dispositivi Intune collegati solo se manca
        # (un dispositivo collegato a mano all'asset sbagliato non deve nascondere la sostituzione).
        self.seriali: dict[int, set[str]] = {}
        self.macs: dict[int, set[str]] = {}
        for a in self.collegati.values():
            s = _seriale(a.serial_number)
            if s:
                self.seriali[a.pk] = {s}
        for e in AssetEndpoint.objects.filter(asset_id__in=ids).exclude(mac="").only("asset_id", "mac"):
            self.macs.setdefault(e.asset_id, set()).update(_mac_set(e.mac))
        # Impronta hardware fotografata la prima volta (ImprontaPc): il seriale e i MAC della macchina di allora valgono
        # come identità dell'asset se sull'asset non ci sono (in prod nessun asset ha MAC scritti). Il seriale
        # dell'impronta viene prima di quello del dispositivo Intune collegato, che cambia se il disco passa su un'altra macchina.
        from security.models import ImprontaPc

        self.impronte = {i.asset_id: i for i in ImprontaPc.objects.filter(asset_id__in=ids)}
        for aid, imp in self.impronte.items():
            if aid not in self.seriali and _seriale(imp.seriale):
                self.seriali[aid] = {_seriale(imp.seriale)}
        con_seriale = set(self.seriali)
        for aid in ids:
            for d in self.intune_asset.get(aid, []):
                if d.s_norm and aid not in con_seriale:
                    self.seriali.setdefault(aid, set()).add(d.s_norm)
                self.macs.setdefault(aid, set()).update(d.macs)
        for aid, imp in self.impronte.items():
            if not self.macs.get(aid) and imp.macs:
                self.macs[aid] = _mac_set(*imp.macs)

        self.wg =list(WatchGuardDispositivo.objects.filter(presente=True, gestito=True).only("host", "host_display", "mac", "ip", "letto_il"))
        self.wg_host: dict[str, list] = {}
        self.wg_mac: dict[str, list] = {}
        for w in self.wg:
            w.macs = _mac_set(w.mac)
            self.wg_host.setdefault(w.host, []).append(w)
            for m in w.macs:
                self.wg_mac.setdefault(m, []).append(w)
        self.rete = list(IndirizzoRete.objects.exclude(mac="").only("ip", "mac", "nome_dhcp", "nomi_dns", "asset_id", "prima_vista"))
        self.rete_nome: dict[str, list] = {}
        self.rete_mac: dict[str, list] = {}
        self.rete_asset: dict[int, list] = {}
        for r in self.rete:
            r.mac_norm = next(iter(_mac_set(r.mac)), "")
            r.nome_norm = _nome_rete(r)
            if r.nome_norm:
                self.rete_nome.setdefault(r.nome_norm, []).append(r)
            if r.mac_norm:
                self.rete_mac.setdefault(r.mac_norm, []).append(r)
            if r.asset_id:
                self.rete_asset.setdefault(r.asset_id, []).append(r)

def _modello(m) -> str:
    return " ".join(str(m or "").lower().replace("-", " ").split())


def _stesso_modello(a: str, b: str) -> bool:
    """«hp prodesk 400 g7» e «hp prodesk 400 g7 desktop mini pc» sono lo stesso modello: uno contiene l'altro."""
    return a in b or b in a


def fotografa(dati: _Dati, ora=None, salta: set | None = None) -> int:
    """Prima volta che un asset è collegato a un PC: fotografa MAC, modello e seriale della macchina (ImprontaPc).
    ``salta``: asset con una proposta aperta (la macchina di oggi potrebbe essere già quella nuova)."""
    from security.models import ImprontaPc

    nuove = 0
    for host, asset in dati.collegati.items():
        if asset.pk in dati.impronte or asset.pk in (salta or set()):
            continue
        d = dati.intune_nome.get(host)
        if d is not None and d.ultima_sync and dati.wg_host.get(host) and d.ultima_sync < (ora or timezone.now()) - timedelta(
                days=IMPRONTA_INTUNE_FERMO_GIORNI):
            # Intune fermo e WatchGuard vivo: forse la macchina è già un'altra (PC nuovo col nome del vecchio, non
            # ancora in Intune). L'impronta mescolerebbe seriale del vecchio e MAC del nuovo: si aspetta.
            continue
        macs = set(getattr(d, "macs", set()) or set())
        for w in dati.wg_host.get(host, []):
            macs |= w.macs
        if not macs and d is None:
            continue
        dati.impronte[asset.pk] = ImprontaPc.objects.create(
            asset=asset, host=host[:255], macs=sorted(macs), modello=(d.modello if d else "")[:120],
            seriale=(d.s_norm if d else "")[:120], entra_device_id=(getattr(d, "entra_device_id", "") or "")[:64],
            rilevata_il=ora or timezone.now(), origine="prima lettura")
        nuove += 1
    return nuove


def rifotografa(asset, host: str) -> None:
    """Dopo una sostituzione confermata l'impronta dell'asset del PC nuovo è quella della macchina nuova."""
    from security.models import ImprontaPc

    dati = _Dati()
    d = dati.intune_nome.get(host)
    macs = set(getattr(d, "macs", set()) or set())
    for w in dati.wg_host.get(host, []):
        macs |= w.macs
    ImprontaPc.objects.update_or_create(asset=asset, defaults={
        "host": host[:255], "macs": sorted(macs), "modello": (d.modello if d else "")[:120],
        "seriale": (d.s_norm if d else "")[:120], "entra_device_id": (getattr(d, "entra_device_id", "") or "")[:64],
        "rilevata_il": timezone.now(), "origine": "conferma sostituzione"})


def _nome_rete(r) -> str:
    return norm(r.nome_dhcp or (r.nomi_dns[0] if r.nomi_dns else ""))


def prove_per(host: str, asset, dati: _Dati) -> dict | None:
    """Prove che il PC «host» non è più la macchina dell'asset; None se non bastano."""
    seriali_a = dati.seriali.get(asset.pk, set())
    macs_a = dati.macs.get(asset.pk, set())
    ser_confermati, asset_confermato = dati.confermate.get(host, (set(), None))
    prove, seriale_nuovo, intune_nuovo, macs_nuovi, vecchio_ora, dal = [], "", "", set(), "", None

    d = dati.intune_nome.get(host)
    if d is not None and (d.s_norm in ser_confermati or (d.asset_id and d.asset_id == asset_confermato)):
        d = None  # è il PC vecchio di una sostituzione già confermata
    # Reinstallazione: il PC che usa il nome è ancora la macchina dell'asset.
    stessa_macchina = d is not None and bool(d.s_norm) and d.s_norm in seriali_a
    if d is not None and d.s_norm and seriali_a and not stessa_macchina:
        prove.append({"fonte": "Intune", "forza": FORTE,
                      "testo": f"«{d.nome}» ha il seriale {d.s_norm}; l'asset #{asset.asset_tag} ha {', '.join(sorted(seriali_a))}."})
        seriale_nuovo, intune_nuovo = d.s_norm, d.intune_id
        macs_nuovi |= d.macs
        dal = d.registrato_il
        if _seriale(d.seriale_precedente) in seriali_a and d.seriale_cambiato_il:
            prove.append({"fonte": "Intune", "forza": FORTE,
                          "testo": f"Lo stesso dispositivo Intune «{d.nome}» aveva il seriale {_seriale(d.seriale_precedente)} e dal "
                                   f"{timezone.localtime(d.seriale_cambiato_il):%d/%m/%Y} ha {d.s_norm}: l'installazione di Windows "
                                   "è passata su un'altra macchina (disco spostato)."})
            dal = d.seriale_cambiato_il
    if not stessa_macchina:
        altri = {x.pk: x for s in seriali_a for x in dati.intune_seriale.get(s, [])}
        altri.update({x.pk: x for x in dati.intune_asset.get(asset.pk, []) if not seriali_a})
        for x in sorted(altri.values(), key=lambda x: x.intune_id):
            if norm(x.nome) and norm(x.nome) != host:
                quale = x.s_norm or "collegato all'asset"
                prove.append({"fonte": "Intune", "forza": FORTE,
                              "testo": f"Il dispositivo con il seriale dell'asset ({quale}) ora si chiama «{x.nome}»."})
                vecchio_ora = vecchio_ora or x.nome
    if macs_a and not stessa_macchina:
        for w in dati.wg_host.get(host, []):
            if w.macs and not (w.macs & macs_a):
                prove.append({"fonte": "WatchGuard", "forza": INDIZIO,
                              "testo": f"«{w.host_display or w.host}» ha MAC {', '.join(sorted(w.macs))}, diversi da quelli noti dell'asset."})
                macs_nuovi |= w.macs
        visti = set()
        for m in sorted(macs_a):
            for w in dati.wg_mac.get(m, []):
                if w.host != host and id(w) not in visti:
                    visti.add(id(w))
                    prove.append({"fonte": "WatchGuard", "forza": INDIZIO,
                                  "testo": f"Il MAC dell'asset {', '.join(sorted(w.macs & macs_a))} ora è su «{w.host_display or w.host}»."})
                    vecchio_ora = vecchio_ora or (w.host_display or w.host)
        for r in dati.rete_asset.get(asset.pk, []):
            if r.nome_norm == host and r.mac_norm and r.mac_norm not in macs_a:
                prove.append({"fonte": "DHCP", "forza": INDIZIO,
                              "testo": f"L'IP {r.ip} dell'asset ora risponde con il MAC {r.mac_norm}, che l'asset non ha."})
                macs_nuovi.add(r.mac_norm)
                dal = dal or r.prima_vista
        for m in sorted(macs_a):
            for r in dati.rete_mac.get(m, []):
                if r.nome_norm and r.nome_norm != host:
                    prove.append({"fonte": "DHCP", "forza": INDIZIO, "testo": f"Il MAC dell'asset {m} ora ha l'IP {r.ip} con il nome «{r.nome_norm}»."})
    modello_a = _modello(asset.model) or _modello(getattr(dati.impronte.get(asset.pk), "modello", ""))
    if d is not None and not stessa_macchina and modello_a and _modello(d.modello) and not _stesso_modello(modello_a, _modello(d.modello)):
        prove.append({"fonte": "Modello", "forza": INDIZIO,
                      "testo": f"«{d.nome}» è un {d.modello}; l'asset #{asset.asset_tag} è un {asset.model or modello_a}."})
    forti = any(p["forza"] == FORTE for p in prove)
    fonti_indizi = {p["fonte"] for p in prove if p["forza"] == INDIZIO}
    if not forti and len(fonti_indizi) < 2:
        return None
    vivo = d is not None or bool(dati.wg_host.get(host)) or bool(dati.rete_nome.get(host))
    if not (seriale_nuovo or macs_nuovi or vivo):
        return None  # nessuna macchina usa più questo nome: il PC è solo stato rinominato, non sostituito
    identita = seriale_nuovo or (f"intune:{intune_nuovo}" if intune_nuovo else "")
    if not identita and d is not None:
        identita = f"intune:{d.intune_id}"
    return {"prove": prove, "seriale_nuovo": seriale_nuovo, "mac_nuovi": macs_nuovi, "nome_vecchio_ora": vecchio_ora,
            "seriale_vecchio": ", ".join(sorted(seriali_a)), "dal": dal, "identita": identita}


def rileva(ora=None) -> dict:
    """Aggiorna le proposte: nuove, ancora valide (prove rinfrescate) e quelle che non reggono più (tolte)."""
    from security.models import SostituzionePc as S

    ora = ora or timezone.now()
    dati = _Dati(ora)
    viste, nuove = set(), 0
    for host, asset in dati.collegati.items():
        esito = prove_per(host, asset, dati)
        if esito is None:
            continue
        imp = _impronta(host, asset.pk, esito["identita"])
        viste.add(imp)
        riga = S.objects.filter(impronta=imp).first()
        if riga is not None and riga.stato != S.PROPOSTA:
            continue
        if riga is None:
            # Una sola proposta per PC e asset: se la macchina nuova ora si riconosce meglio (es. arriva il seriale),
            # si aggiorna quella che c'è invece di aprirne un'altra.
            riga = S.objects.filter(stato=S.PROPOSTA, host=host, asset_vecchio=asset).first()
            if riga is not None:
                riga.impronta = imp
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
    from security.models import SostituzionePc as _S

    con_proposta = set(_S.objects.filter(stato=_S.PROPOSTA).values_list("asset_vecchio_id", flat=True))
    impronte = fotografa(dati, ora, salta=con_proposta)
    # Tolte solo se non reggono più da qualche ora: una lettura Intune o WatchGuard saltata non le fa sparire.
    tolte, _ = S.objects.filter(stato=S.PROPOSTA, vista_il__lt=ora - ATTESA_PRIMA_DI_TOGLIERE).exclude(impronta__in=viste).delete()
    return {"pc_controllati": len(dati.collegati), "nuove": nuove, "da_decidere": S.objects.filter(stato=S.PROPOSTA).count(),
            "tolte": tolte, "impronte_nuove": impronte}


def run(**_kwargs) -> dict:
    """Funzione della lettura ``sostituzioni_pc`` (``services.letture``): proposte, poi dismissioni e alert del ciclo di vita."""
    esito = rileva()
    from .ciclo_vita_pc import giro

    esito.update(giro())
    return esito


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


def collegate(s, *assets) -> list:
    """Altre proposte da decidere sullo stesso cambio: il loro asset «vecchio» è uno degli asset di questa.

    Es. il PC di B passa ad A e prende il nome di A: c'è la proposta «A» (asset di A → asset di B) e la proposta
    «B» (il seriale dell'asset di B ora si chiama A). Confermando la prima, la seconda non ha più senso.
    """
    from security.models import SostituzionePc as S

    ids = {a.pk for a in assets if a is not None}
    if not ids:
        return []
    return list(S.objects.filter(stato=S.PROPOSTA, asset_vecchio_id__in=ids).exclude(pk=s.pk).order_by("host"))


def e_specchio(s, altra, asset_nuovo, nome_vecchio: str = "") -> bool:
    """Scambio di nomi: il PC vecchio di «s» ora usa il nome di «altra» e la macchina dell'asset di «altra» ora si
    chiama come «s». Confermata «s», «altra» è la stessa sostituzione al contrario."""
    return (asset_nuovo is not None and altra.asset_vecchio_id == asset_nuovo.pk
            and altra.host in {norm(nome_vecchio), norm(s.nome_vecchio_ora)} - {""}
            and norm(altra.nome_vecchio_ora) == s.host)


def asset_occupato(s, asset) -> str:
    """Nome di un altro PC in uso che è già collegato all'asset (scheda SOC o dispositivo Intune attivo); "" se libero.
    Non contano il PC della proposta, i PC delle proposte collegate e i record Intune fermi."""
    from assets.models import DispositivoIntune
    from security.models import SecurityAsset

    liberi = {s.host} | {c.host for c in collegate(s, asset, s.asset_vecchio)}
    for h in SecurityAsset.objects.filter(hub_asset=asset).values_list("hostname", flat=True):
        if norm(h) and norm(h) not in liberi:
            return h
    for d in DispositivoIntune.objects.filter(asset=asset, presente=True):
        if norm(d.nome) and norm(d.nome) not in liberi and intune_attivo(d):
            return d.nome
    return ""


def persona_intune(s):
    """Utente principale in Intune del PC nuovo, se il Registro identità lo abbina a una persona: (id, nome) o None."""
    from assets.models import DispositivoIntune
    from security.models import IdentitaAccount as I

    from .identita import titolare_di

    qs = DispositivoIntune.objects.filter(presente=True, nome__iexact=s.host).exclude(utente_upn="").order_by("-ultima_sync")
    for d in qs:
        if (s.seriale_nuovo and _seriale(d.seriale) != s.seriale_nuovo) or not intune_attivo(d):
            continue
        r = titolare_di(I.TIPO_M365, d.utente_upn)
        if r is not None and r.titolare == I.TITOLARE_PERSONA and r.anagrafica_id:
            return r.anagrafica_id, r.titolare_testo or d.utente_nome
    return None


def assegna_a_persona(asset, persona) -> str:
    """Scrive la persona dell'anagrafica come assegnatario dell'asset; ritorna il nome scritto."""
    asset.assignment_to = (f"{(persona.nome or '').strip().title()} {(persona.cognome or '').strip().title()}".strip()
                           or str(persona))[:200]
    if persona.utente_id:
        asset.assigned_legacy_user_id = persona.utente_id
    asset.save(update_fields=["assignment_to", "assigned_legacy_user_id", "updated_at"])
    return asset.assignment_to


# --- Decisione ------------------------------------------------------------------------------------

NUOVO_ESISTENTE = "esistente"
NUOVO_CREA = "crea"
NUOVO_NESSUNO = "nessuno"
VECCHIO_RINOMINA = "rinomina"
VECCHIO_DISMETTI = "dismetti"
VECCHIO_LASCIA = "lascia"


def _crea_asset(s, vecchio, nome: str = ""):
    from assets.models import Asset, DispositivoIntune

    d = next((x for x in DispositivoIntune.objects.filter(presente=True) if norm(x.nome) == s.host
              and _seriale(x.seriale) == s.seriale_nuovo), None) if s.seriale_nuovo else None
    nuovo = Asset(name=(nome or s.host_display or s.host)[:255], status=Asset.STATUS_IN_USE,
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


DISCO_SPOSTATO_DOPO_GIORNI = 14  # Intune registrato da più giorni prima del cambio: l'installazione è quella di prima


def _intune_del_pc_nuovo(s):
    from assets.models import DispositivoIntune

    return next((x for x in DispositivoIntune.objects.filter(presente=True, nome__iexact=s.host).order_by("-ultima_sync")
                 if intune_attivo(x) and (not s.seriale_nuovo or _seriale(x.seriale) == s.seriale_nuovo)), None)


def _installazione_di_altro_asset(d, escluso_id):
    """Asset (diverso da ``escluso_id``) la cui impronta ha lo stesso ID Entra del dispositivo: la stessa installazione
    di Windows era su quella macchina."""
    from security.models import ImprontaPc

    if not d.entra_device_id:
        return None
    imp = ImprontaPc.objects.filter(entra_device_id=d.entra_device_id).exclude(asset_id=escluso_id).select_related("asset").first()
    return imp.asset if imp is not None else None


def tipo_proposto(s) -> tuple[str, str]:
    """Come è avvenuta la sostituzione: (tipo, perché). Prima i dati certi di Intune ed Entra, poi la stima.

    * Certo, disco spostato: lo stesso dispositivo Intune ha cambiato seriale passando da quello del PC vecchio a
      quello nuovo, oppure l'ID Entra (che cambia solo reinstallando Windows) è quello fotografato sul PC vecchio.
    * Certo, installazione di un altro PC: l'ID Entra è quello fotografato su un altro asset.
    * Certo, installazione nuova: l'ID Entra è diverso da quello fotografato sul PC vecchio.
    * Stima (PC senza ID Entra o senza impronta): Intune registrato più di ``DISCO_SPOSTATO_DOPO_GIORNI`` giorni
      prima della macchina nuova."""
    from security.models import ImprontaPc
    from security.models import SostituzionePc as S

    d = _intune_del_pc_nuovo(s)
    if d is None:
        return S.TIPO_PC_NUOVO, ""
    vecchi = {_seriale(x) for x in (s.seriale_vecchio or "").split(",")} - {""}
    imp_vecchio = ImprontaPc.objects.filter(asset_id=s.asset_vecchio_id).first() if s.asset_vecchio_id else None
    if imp_vecchio is not None and _seriale(imp_vecchio.seriale):
        vecchi.add(_seriale(imp_vecchio.seriale))
    if _seriale(d.seriale_precedente) in vecchi and d.seriale_cambiato_il:
        return S.TIPO_DISCO_SPOSTATO, (
            f"Dato certo di Intune: «{d.nome}» è lo stesso dispositivo (stessa installazione di Windows); fino al "
            f"{timezone.localtime(d.seriale_cambiato_il):%d/%m/%Y} aveva il seriale {_seriale(d.seriale_precedente)} del PC vecchio, ora {_seriale(d.seriale)}.")
    if d.entra_device_id and imp_vecchio is not None and imp_vecchio.entra_device_id:
        if imp_vecchio.entra_device_id == d.entra_device_id:
            return S.TIPO_DISCO_SPOSTATO, (
                f"Dato certo di Entra: «{d.nome}» ha lo stesso ID dispositivo che aveva il PC vecchio. L'ID cambia solo "
                "reinstallando Windows: il disco del PC vecchio è nel PC nuovo.")
        altro = _installazione_di_altro_asset(d, s.asset_vecchio_id)
        if altro is not None:
            return S.TIPO_RIASSEGNATO, (
                f"Dato certo di Entra: l'installazione di Windows di «{d.nome}» è quella dell'asset #{altro.asset_tag} {altro.name}: "
                "PC (o disco) di un altro, non reinstallato.")
        return S.TIPO_PC_NUOVO, (
            f"Dato certo di Entra: «{d.nome}» ha un ID dispositivo diverso da quello del PC vecchio, quindi Windows è stato "
            "installato da capo (PC nuovo, o PC di un altro reinstallato).")
    if d.registrato_il and s.rilevata_il and d.registrato_il < s.rilevata_il - timedelta(days=DISCO_SPOSTATO_DOPO_GIORNI):
        return S.TIPO_DISCO_SPOSTATO, (f"Stima: Intune conosce «{d.nome}» dal {timezone.localtime(d.registrato_il):%d/%m/%Y}, ben prima "
                                       "della macchina nuova: l'installazione sembra quella del PC vecchio (disco spostato), "
                                       "oppure un PC di un altro non reinstallato.")
    return S.TIPO_PC_NUOVO, ""


def intune_non_reinstallato(s) -> str:
    """PC riassegnato: se Intune lo conosce da prima della sostituzione, non è stato reinstallato. Testo o ""."""
    from assets.models import DispositivoIntune

    d = _intune_del_pc_nuovo(s)
    altro = _installazione_di_altro_asset(d, s.asset_nuovo_id) if d is not None else None
    if altro is not None and altro.pk != s.asset_vecchio_id:
        return (f"Entra: l'installazione di Windows di «{d.nome}» è ancora quella dell'asset #{altro.asset_tag} {altro.name} "
                "(stesso ID dispositivo): il PC non risulta reinstallato.")
    if not s.sostituito_il:
        return ""
    for d in DispositivoIntune.objects.filter(presente=True, nome__iexact=s.host).order_by("-ultima_sync"):
        if intune_attivo(d) and d.registrato_il and timezone.localtime(d.registrato_il).date() < s.sostituito_il:
            return (f"Intune registra «{d.nome}» dal {timezone.localtime(d.registrato_il):%d/%m/%Y}, prima della sostituzione "
                    f"del {s.sostituito_il:%d/%m/%Y}: il PC non risulta reinstallato.")
    return ""


def conferma(s, *, scelta_nuovo: str, asset_esistente=None, scelta_vecchio: str, dal: date | None, utente: str = "",
             nome_nuovo: str = "", nome_vecchio: str = "", persona=None, tipo: str = "", destino_vecchio: str = "",
             disco_da_cancellare: bool = False, reinizializzato_il: date | None = None, _specchio: bool = False) -> dict:
    """Conferma la sostituzione: ricollega tutto al PC giusto e archivia lo storico del vecchio. Ritorna cosa ha cambiato.

    ``nome_nuovo``: nome da dare all'asset del PC nuovo (vuoto = invariato; per uno da creare, il nome del PC).
    ``nome_vecchio``: con «rinomina», il nuovo nome dell'asset vecchio (vuoto = quello visto dalle fonti).
    ``persona``: AnagraficaDipendente da scrivere come assegnatario dell'asset del PC nuovo.
    ``tipo``: PC nuovo installato da zero (default), disco del vecchio spostato nel nuovo (stessa installazione: CVE e
    programmi proseguono senza azzerare le date), PC usato prima da un altro (va reinizializzato, IDOR CN 02 §4.3).
    ``destino_vecchio``: stato del ``DestinoPc`` da aprire per il PC vecchio ("" = resta in uso, nessuna dismissione).
    ``disco_da_cancellare``: con il disco spostato, apre un destino anche per il disco originale del PC nuovo.
    """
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
    tipo = tipo or SostituzionePc.TIPO_PC_NUOVO
    if tipo not in dict(SostituzionePc.TIPI):
        raise ValueError("Tipo di sostituzione non valido.")
    disco = tipo == SostituzionePc.TIPO_DISCO_SPOSTATO
    vecchio = s.asset_vecchio
    dal = dal or s.sostituito_il or timezone.localdate()
    inizio = timezone.make_aware(datetime.combine(dal, time.min))
    host = s.host
    nome_nuovo, nome_vecchio = (nome_nuovo or "").strip()[:255], (nome_vecchio or s.nome_vecchio_ora or "").strip()[:255]
    if scelta_vecchio == VECCHIO_RINOMINA and vecchio is not None:
        if not nome_vecchio:
            raise ValueError("Scrivi il nuovo nome dell'asset vecchio.")
        if norm(nome_vecchio) == host:
            raise ValueError(f"Il nome «{s.host_display or host}» passa al PC nuovo: scegli un altro nome per l'asset vecchio.")
    vecchio_ora = norm(nome_vecchio) if scelta_vecchio == VECCHIO_RINOMINA else norm(s.nome_vecchio_ora)
    macs_nuovi = set(s.mac_nuovi.split())
    esito: dict = {}
    with transaction.atomic():
        # Blocca la riga: due conferme insieme (doppio clic, due persone) non creano due asset.
        if SostituzionePc.objects.select_for_update().filter(pk=s.pk).values_list("stato", flat=True).first() != SostituzionePc.PROPOSTA:
            raise ValueError("Questa sostituzione è già stata decisa.")
        if scelta_nuovo == NUOVO_ESISTENTE and asset_esistente is not None:
            nuovo = asset_esistente
            if nuovo.status == Asset.STATUS_RETIRED:
                raise ValueError(f"L'asset #{nuovo.asset_tag} è dismesso: scegline un altro o creane uno nuovo.")
            occupato = "" if _specchio else asset_occupato(s, nuovo)
            if occupato:
                raise ValueError(f"L'asset #{nuovo.asset_tag} è già collegato al PC «{occupato}», che è in uso.")
        elif scelta_nuovo == NUOVO_CREA:
            nuovo = _crea_asset(s, vecchio, nome_nuovo)
            esito["asset_creato"] = nuovo.asset_tag
        else:
            nuovo = None
        if nuovo is not None and vecchio is not None and nuovo.pk == vecchio.pk:
            raise ValueError("Il PC nuovo non può restare sull'asset del vecchio.")

        sa = SecurityAsset.objects.filter(hostname__iexact=host) | SecurityAsset.objects.filter(hostname__istartswith=f"{host}.")
        esito["schede_soc"] = sa.update(hub_asset=nuovo)
        esito["watchguard"] = WatchGuardDispositivo.objects.filter(host=host).update(hub_asset=nuovo)
        intune_nuovi = intune_vecchi = 0
        seriali_vecchi = {_seriale(x) for x in s.seriale_vecchio.split(",") if _seriale(x)}
        candidati = DispositivoIntune.objects.filter(nome__iexact=host)
        if seriali_vecchi:
            candidati = candidati | DispositivoIntune.objects.filter(seriale__in=seriali_vecchi)
        for d in candidati:
            if (norm(d.nome) == host and d.presente and d.asset_id in (None, getattr(vecchio, "pk", None))
                    and _seriale(d.seriale) not in seriali_vecchi):
                if (s.seriale_nuovo and _seriale(d.seriale) == s.seriale_nuovo) or not s.seriale_nuovo:
                    d.asset = nuovo
                    d.save(update_fields=["asset", "aggiornato_il"])
                    intune_nuovi += 1
            elif vecchio is not None and _seriale(d.seriale) in seriali_vecchi and d.asset_id is None:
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
        if disco:
            # Stessa installazione nel telaio nuovo: tutti i programmi (anche lo storico) seguono il disco.
            esito["software_seguono_disco"] = sw.update(hub_asset=nuovo)
        else:
            esito["software_pc_nuovo"] = sw.filter(still_detected=True).update(hub_asset=nuovo)
            esito["software_archiviati"] = sw.filter(still_detected=False, last_seen_at__lt=inizio).update(hub_asset=vecchio)
        esito["cve_ricollegate"] = SecurityCveImpact.objects.filter(host=host).update(hub_asset=nuovo)
        if not disco:
            # Installazione nuova: le CVE aperte prima erano del PC vecchio.
            esito["cve_date_azzerate"] = SecurityCveImpact.objects.filter(host=host, aperta_dal__lt=inizio).update(aperta_dal=inizio)
            # Le CVE «risolte» dal cambio di macchina non sono correzioni: il PC vecchio non c'è più con quel nome.
            esito["cve_non_correzioni"] = SecurityCveRisoluzione.objects.filter(
                host=host, risolta_il__gte=inizio, come__in=SecurityCveRisoluzione.CORREZIONI,
            ).update(come=SecurityCveRisoluzione.PC_ASSENTE, hub_asset=vecchio)
        if vecchio is not None and vecchio_ora and vecchio_ora != host:
            esito["pc_vecchio_ricollegato"] = (
                (SecurityAsset.objects.filter(hostname__iexact=vecchio_ora, hub_asset__isnull=True)
                 | SecurityAsset.objects.filter(hostname__istartswith=f"{vecchio_ora}.", hub_asset__isnull=True)).update(hub_asset=vecchio)
                + WatchGuardDispositivo.objects.filter(host=vecchio_ora).update(hub_asset=vecchio)
                + SoftwareInstallation.objects.filter(host=vecchio_ora, hub_asset__isnull=True).update(hub_asset=vecchio)
            )

        if vecchio is not None:
            nota = f"{timezone.localdate():%d/%m/%Y}: " + ("disco spostato nel PC" if disco else "PC sostituito")
            nota += f" dall'asset #{nuovo.asset_tag}" if nuovo is not None else ""
            nota += f" (il nome «{s.host_display or host}» resta al PC nuovo)."
            campi = ["notes", "updated_at"]
            if scelta_vecchio == VECCHIO_RINOMINA:
                if vecchio.name != nome_vecchio:
                    esito["asset_vecchio_rinominato"] = f"{vecchio.name} → {nome_vecchio}"
                    vecchio.name = nome_vecchio
                    campi.append("name")
            elif scelta_vecchio == VECCHIO_DISMETTI:
                vecchio.status = Asset.STATUS_RETIRED
                campi.append("status")
                esito["asset_vecchio_dismesso"] = vecchio.asset_tag
            vecchio.notes = f"{vecchio.notes.rstrip()}\n{nota}".strip()
            vecchio.save(update_fields=campi)

        if nuovo is not None:
            if scelta_nuovo == NUOVO_ESISTENTE and nome_nuovo and nuovo.name != nome_nuovo:
                esito["asset_nuovo_rinominato"] = f"{nuovo.name} → {nome_nuovo}"
                nuovo.name = nome_nuovo
                nuovo.save(update_fields=["name", "updated_at"])
            if persona is not None:
                prima = nuovo.assignment_to
                dopo = assegna_a_persona(nuovo, persona)
                if dopo != prima:
                    esito["asset_nuovo_assegnato"] = dopo

        altre = collegate(s, nuovo, vecchio)
        s.stato, s.asset_nuovo, s.sostituito_il = SostituzionePc.CONFERMATA, nuovo, dal
        s.deciso_da, s.deciso_il, s.esito = (utente or "")[:150], timezone.now(), esito
        s.tipo = tipo
        if tipo == SostituzionePc.TIPO_RIASSEGNATO and reinizializzato_il:
            s.reinizializzato_il, s.reinizializzazione_registrata_da = reinizializzato_il, (utente or "")[:150]
        s.save()
        if not _specchio:
            from .ciclo_vita_pc import apri_destini

            from security.models import DestinoPc

            stato_vecchio = destino_vecchio if scelta_vecchio == VECCHIO_DISMETTI else ""
            if scelta_vecchio == VECCHIO_DISMETTI and not stato_vecchio:
                stato_vecchio = DestinoPc.IN_ATTESA
            destini = apri_destini(s, vecchio=vecchio, nuovo=nuovo, stato_vecchio=stato_vecchio,
                                   disco_da_cancellare=disco_da_cancellare, utente=utente)
            if destini:
                esito["destini_aperti"] = ", ".join(d.descrizione for d in destini)

        specchi, chiuse = [], []
        for altra in altre:
            if vecchio is not None and e_specchio(s, altra, nuovo, nome_vecchio):
                # Scambio di nomi: l'altra è la stessa sostituzione al contrario, confermata con gli asset invertiti.
                conferma(altra, scelta_nuovo=NUOVO_ESISTENTE, asset_esistente=vecchio, scelta_vecchio=VECCHIO_LASCIA,
                         dal=dal, utente=utente, _specchio=True)
                specchi.append(altra)
                continue
            # Stesso cambio visto dall'altro nome: le righe di quel nome restavano sull'asset che ora è del PC nuovo.
            # Si scollegano (tornano «da collegare» nella riconciliazione) invece di lasciarle a metà.
            if nuovo is not None:
                sa_altra = (SecurityAsset.objects.filter(hostname__iexact=altra.host, hub_asset=nuovo)
                            | SecurityAsset.objects.filter(hostname__istartswith=f"{altra.host}.", hub_asset=nuovo))
                sa_altra.update(hub_asset=None)
                WatchGuardDispositivo.objects.filter(host=altra.host, hub_asset=nuovo).update(hub_asset=None)
                SoftwareInstallation.objects.filter(host=altra.host, hub_asset=nuovo).update(hub_asset=None)
            altra.stato, altra.deciso_da, altra.deciso_il = SostituzionePc.SCARTATA, (utente or "")[:150], timezone.now()
            altra.esito = {"chiusa_con": s.host_display or host}
            altra.save(update_fields=["stato", "deciso_da", "deciso_il", "esito"])
            chiuse.append(altra)
        if specchi:
            esito["scambio_confermato"] = ", ".join(a.host_display or a.host for a in specchi)
        if chiuse:
            esito["proposte_chiuse"] = ", ".join(a.host_display or a.host for a in chiuse)
        if specchi or chiuse or esito.get("destini_aperti"):
            s.esito = esito
            s.save(update_fields=["esito"])
    if nuovo is not None:
        try:
            rifotografa(nuovo, host)
        except Exception:  # noqa: BLE001 - l'impronta è un aiuto al riconoscimento, non blocca la conferma
            logger.exception("Sostituzione PC: impronta dell'asset %s non aggiornata", nuovo.pk)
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
    "software_seguono_disco": "Programmi spostati con il disco sull'asset del PC nuovo",
    "destini_aperti": "Dismissione aperta per",
    "cve_ricollegate": "CVE ricollegate",
    "cve_date_azzerate": "CVE con «aperta dal» riportata alla data di sostituzione",
    "cve_non_correzioni": "CVE «risolte» dal cambio macchina, non contate come correzioni",
    "pc_vecchio_ricollegato": "Righe del PC vecchio (nome nuovo) ricollegate al suo asset",
    "asset_vecchio_rinominato": "Asset vecchio rinominato",
    "asset_vecchio_dismesso": "Asset vecchio dismesso",
    "asset_nuovo_rinominato": "Asset del PC nuovo rinominato",
    "asset_nuovo_assegnato": "Asset del PC nuovo assegnato a",
    "proposte_chiuse": "Proposte sullo stesso cambio chiuse",
    "scambio_confermato": "Scambio di nomi: confermata anche la sostituzione al contrario di",
}


def esito_leggibile(esito: dict) -> list[tuple[str, object]]:
    return [(ETICHETTE_ESITO.get(k, k), v) for k, v in (esito or {}).items() if v]
