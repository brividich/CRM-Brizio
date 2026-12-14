"""Ciclo di vita dei PC: ingresso, dismissione con prova, anomalie d'inventario (IDOR CN 02 Rev.9).

* **Ingresso** (§5: il nuovo hardware si registra, inizializza e configura prima di andare in produzione):
  ``controllo_ingresso`` dice se un PC ha la dotazione minima: disco cifrato (MT CN 279 §7.1), WatchGuard EPDR,
  conforme in Intune, Windows supportato, nome standard, asset con seriale e assegnatario.
* **Dismissione** (§4: inventario, cancellazione obbligatoria dei dati o distruzione, custodia in CED, riuso solo
  previa reinizializzazione, RAEE): ``DestinoPc`` con la checklist tecnica che si spunta da sola quando le fonti
  lo confermano (Intune/Entra, account computer AD, licenza EPDR) e la prova della cancellazione o dello
  smaltimento scritta a mano. Si chiude da solo quando tutto è a posto.
* **Anomalie** (``quadro``): utenti con più PC, Intune fermi, dispositivi senza asset, asset «in uso» che nessuna
  fonte vede (salvo «fuori rete per scelta», es. macchine OT: MT CN 2716), account computer AD inattivi, date di
  acquisto e garanzia da completare (solo dati certi, mai stime).
* **Alert** (``segnala``): un alert del SOC per PC e controllo (senza EPDR, non cifrato, Windows fuori supporto,
  dismissione ferma), con gli interruttori in /soc/impostazioni/ «Ciclo di vita dei PC»; si chiude da solo.

Gira con la lettura «PC sostituiti con lo stesso nome» (ogni ora). Gli account computer AD arrivano dalla
lettura «Account di Active Directory» (ogni 6 ore).
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

EVENT_TYPE = "pc_ciclo_vita"
SOURCE_NAME = "Ciclo di vita dei PC"
INTUNE_FERMO_LUNGO_GIORNI = 90
AD_INATTIVO_GIORNI = 90
INATTIVO_ENTRA_GIORNI = 90
# Nomi dati da Windows o dall'installazione, non dalla regola aziendale.
NOME_NON_STANDARD = re.compile(r"^(desktop|laptop|notebook|win|minint|new-?pc|pc-?nuovo|user-?pc|computer)([-_]|\d|$)", re.I)

ALERT_CONTROLLI = {
    # codice → (interruttore, titolo, severità)
    "senza_epdr": ("ciclo_vita.alert.senza_epdr", "PC senza antivirus WatchGuard EPDR", "high"),
    "non_cifrato": ("ciclo_vita.alert.non_cifrato", "PC con il disco non cifrato", "medium"),
    "senza_chiave": ("ciclo_vita.alert.senza_chiave", "PC cifrato senza chiave BitLocker in Entra", "high"),
    "sistema_fuori": ("ciclo_vita.alert.sistema_fuori", "PC con Windows fuori supporto", "high"),
    "dismissione_ferma": ("ciclo_vita.alert.dismissione_ferma", "Dismissione di un PC ferma", "medium"),
    "senza_laps": ("ciclo_vita.alert.senza_laps", "PC senza password LAPS in Entra", "medium"),
    "windows_indietro": ("ciclo_vita.alert.windows_indietro", "PC con Windows non aggiornato", "medium"),
    "restituzione": ("ciclo_vita.alert.restituzione", "Ex dipendente con un dispositivo assegnato", "high"),
    "riesame": ("ciclo_vita.alert.riesame", "Riesame dell'inventario dei dispositivi scaduto", "medium"),
    "non_conforme": ("ciclo_vita.alert.non_conforme", "Dispositivo non conforme in Intune da giorni", "medium"),
    "admin_locale": ("ciclo_vita.alert.admin_locale", "Amministratore locale aggiunto a un PC", "high"),
    "senza_onedrive": ("ciclo_vita.alert.senza_onedrive", "PC con i dati dell'utente fuori da OneDrive", "low"),
    "consegna": ("ciclo_vita.alert.consegna", "Dispositivo assegnato senza verbale di consegna", "low"),
    "usb_vietata": ("ciclo_vita.alert.usb_vietata", "Chiavette USB collegate dove sono bloccate", "medium"),
    # Diviso il 14/12/2026 (analisi SOC, blocco 1): protezione spenta = alta; motore vecchio e PC che non si collega
    # = media, con le loro regole. Il codice «epdr_ko» resta per la protezione, così gli alert aperti proseguono.
    "epdr_ko": ("ciclo_vita.alert.epdr_ko", "PC con l'antivirus non attivo", "high"),
    "epdr_motore": ("ciclo_vita.alert.epdr_motore", "PC con il motore antivirus non aggiornato", "medium"),
    "epdr_silente": ("ciclo_vita.alert.epdr_silente", "PC acceso che non si collega a WatchGuard", "medium"),
    "configurazione": ("ciclo_vita.alert.configurazione", "PC con impostazioni di sicurezza di Intune in errore", "medium"),
    "pc_fermo": ("ciclo_vita.alert.pc_fermo", "PC assegnato che nessuna fonte vede da giorni", "medium"),
    "verbale_da_firmare": ("ciclo_vita.alert.verbale_da_firmare", "Consegna senza il verbale firmato", "low"),
}


# Motore antivirus non aggiornato: alert solo se il PC resta indietro oltre EPDR_MOTORE_ORE (i rilasci di WatchGuard
# arrivano a ondate e rientrano da soli). 72 h è il valore di partenza dell'analisi: da rivedere coi rientri osservati.
EPDR_MOTORE_ORE = 72
CHIAVE_MOTORE_PRIMA_VISTA = "ciclo_vita.epdr_motore.prima_vista"
# PC che non si collega a WatchGuard: alert solo se un'altra fonte (Intune) lo ha visto nelle ultime 24 h; se nessuno
# lo vede è spento e se ne occupa «PC assegnato che nessuna fonte vede da giorni».
EPDR_SILENTE_VISTO_ORE = 24

# Ondata: da ONDATA_MIN PC nuovi nello stesso giro per lo stesso controllo (accensione di una regola, aggiornamento
# di massa) nasce un alert riepilogativo con l'elenco, non uno per PC. Soglia dell'analisi SOC 14/12/2026 (blocco 5):
# sistema_fuori 32 → 2, senza_chiave 28 → 1 negli ultimi 30 giorni.
ONDATA_MIN = 10


def norm(nome) -> str:
    return (nome or "").strip().lower().split(".")[0]


def _tipi_pc():
    from assets.models import Asset

    return (Asset.TYPE_PC, Asset.TYPE_NOTEBOOK)


# --- Ingresso: dotazione minima -------------------------------------------------------------------

def _voce(codice, etichetta, ok, testo="") -> dict:
    return {"codice": codice, "etichetta": etichetta, "ok": ok, "testo": testo}


def chiavi_bitlocker():
    """ID Entra dei dispositivi con la chiave del disco di sistema in Entra; None se l'elenco non è mai stato letto."""
    from .entra_dispositivi import chiavi_lette, device_con_chiave_sistema

    return device_con_chiave_sistema() if chiavi_lette() else None


SISTEMI_MOBILI = ("ios", "ipados", "android")


def categoria(r: dict) -> str:
    """«mobile» (telefono o tablet in Intune), «windows» (PC Windows o asset PC/portatile) o «altro» (es. macOS)."""
    d = r.get("intune")
    sistema = str(getattr(d, "sistema", "") or "").lower()
    if any(sistema.startswith(x) for x in SISTEMI_MOBILI):
        return "mobile"
    if d is None or not sistema or "windows" in sistema:
        return "windows"
    return "altro"


def revisioni_seconde() -> dict:
    """{build: seconda revisione più alta vista sui PC Windows presenti in Intune}. Un PC sotto questa è indietro di
    più di un aggiornamento cumulativo: subito dopo il rilascio mensile chi non l'ha ancora installato non conta."""
    from assets.models import DispositivoIntune
    from assets.services.intune import build_windows

    viste: dict = {}
    for versione in DispositivoIntune.objects.filter(presente=True, sistema__iexact="Windows").values_list("versione_sistema", flat=True):
        b = build_windows(versione)
        if b:
            viste.setdefault(b[0], set()).add(b[1])
    return {build: sorted(rev)[-2] for build, rev in viste.items() if len(rev) > 1}


def postazioni_lette() -> set[str]:
    """PC di cui il Registro accessi legge il registro eventi (fonte «Tutti i PC del dominio»): solo per loro
    «nessun amministratore aggiunto» vuol dire qualcosa."""
    try:
        from registro_log.models import Postazione

        return {norm(n) for n in Postazione.objects.filter(ultima_lettura_il__isnull=False, esclusa=False).values_list("nome", flat=True)}
    except Exception:  # noqa: BLE001 - Registro accessi assente
        return set()


def contesto_dotazione() -> dict:
    """Ciò che la dotazione legge una volta sola quando controlla molti PC."""
    from .ciclo_vita_iso import admin_locali, onedrive_per_upn
    from .entra_dispositivi import device_con_laps

    from security.models import WatchGuardDispositivo

    from . import soc_settings
    from .entra_dispositivi import configurazioni_per_pc

    lette = postazioni_lette()
    wg = {}
    for w in WatchGuardDispositivo.objects.filter(presente=True, gestito=True).order_by("letto_il"):
        wg[norm(w.host)] = w
    return {"chiavi": chiavi_bitlocker(), "laps": device_con_laps(), "revisioni": revisioni_seconde(),
            "onedrive": onedrive_per_upn(), "postazioni": lette, "admin": admin_locali(lette) if lette else {},
            "wg": wg, "epdr_giorni": int(soc_settings.value("ciclo_vita.epdr_giorni") or 7),
            "configurazioni": configurazioni_per_pc()}


def voce_chiave(d, chiavi) -> dict | None:
    """«Chiave BitLocker salvata in Entra» per un PC che Intune vede cifrato; None se il controllo non si applica."""
    if d is None or d.cifrato is not True:
        return None
    etichetta = "Chiave BitLocker salvata in Entra"
    if chiavi is None:
        return _voce("chiave", etichetta, None, "elenco delle chiavi non letto (permesso Graph BitlockerKey.ReadBasic.All)")
    if not d.entra_device_id:
        return _voce("chiave", etichetta, None, "Intune non dà l'ID Entra del dispositivo")
    if d.entra_device_id in chiavi:
        return _voce("chiave", etichetta, True)
    return _voce("chiave", etichetta, False, "nessuna chiave del disco di sistema in Entra: se il disco cambia macchina i dati sono persi")


def voce_laps(d, laps) -> dict | None:
    """«Password LAPS dell'amministratore locale salvata»: solo se LAPS è in uso (almeno un PC la salva)."""
    if d is None or laps is None:
        return None
    etichetta = "Password dell'amministratore locale gestita da LAPS"
    if not d.entra_device_id:
        return _voce("laps", etichetta, None, "Intune non dà l'ID Entra del dispositivo")
    if d.entra_device_id in laps:
        return _voce("laps", etichetta, True)
    return _voce("laps", etichetta, False, "nessuna password LAPS salvata in Entra: la password dell'amministratore locale non ruota")


def voce_aggiornato(d, revisioni) -> dict | None:
    """«Windows aggiornato»: indietro se sotto la seconda revisione più alta del suo ramo in azienda."""
    from assets.services.intune import RAMI_WINDOWS, build_windows

    b = build_windows(getattr(d, "versione_sistema", "")) if d is not None else None
    if b is None:
        return None
    etichetta = "Windows aggiornato"
    seconda = (revisioni or {}).get(b[0])
    if seconda is None or b[1] >= seconda:
        return _voce("aggiornato", etichetta, True, f"{b[0]}.{b[1]}")
    return _voce("aggiornato", etichetta, False, f"{RAMI_WINDOWS.get(b[0], 'build ' + str(b[0]))} {b[0]}.{b[1]}: indietro di più di un "
                                                 f"aggiornamento cumulativo (altri PC sono già a {b[0]}.{max(seconda, b[1])} o oltre)")


def voce_onedrive(d, onedrive) -> dict | None:
    """«Dati dell'utente su OneDrive»: l'utente principale del PC in Intune usa OneDrive (file presenti e attività
    negli ultimi giorni del report). None se il PC non ha un utente principale o il report non è mai stato letto."""
    from .ciclo_vita_iso import ONEDRIVE_GIORNI

    if d is None or onedrive is None or not d.utente_upn:
        return None
    etichetta = "Dati dell'utente su OneDrive"
    u = onedrive.get(d.utente_upn.lower())
    if u is None:
        return _voce("onedrive", etichetta, None, f"{d.utente_upn} non compare nel report di OneDrive")
    if not u.onedrive_file:
        return _voce("onedrive", etichetta, False, f"OneDrive di {d.utente_upn} vuoto: i file restano solo sul PC")
    riferimento = timezone.localtime(u.spazio_letto_il).date()
    if u.onedrive_attivita_il is None or (riferimento - u.onedrive_attivita_il).days > ONEDRIVE_GIORNI:
        quando = f"dal {u.onedrive_attivita_il:%d/%m/%Y}" if u.onedrive_attivita_il else "da prima del report"
        return _voce("onedrive", etichetta, False, f"OneDrive di {d.utente_upn} fermo {quando}: i file nuovi restano sul PC")
    return _voce("onedrive", etichetta, True, f"{u.onedrive_file} file, attivo il {u.onedrive_attivita_il:%d/%m/%Y}")


def voce_epdr(r: dict, ctx: dict, ora=None) -> dict:
    """«Antivirus WatchGuard EPDR attivo»: il PC è nell'elenco dei PC di WatchGuard con la protezione attiva, il motore
    aggiornato e un contatto negli ultimi giorni. Senza l'elenco dell'API vale la sola presenza nell'inventario."""
    etichetta = "Antivirus WatchGuard EPDR attivo"
    w = (ctx.get("wg") or {}).get(r.get("key") or "")
    if w is None:
        return _voce("epdr", etichetta, bool(r.get("watchguard")), "" if r.get("watchguard") else "WatchGuard non lo vede")
    if w.protezione is None:
        return _voce("epdr", etichetta, None, "WatchGuard non dice lo stato della protezione")
    if w.protezione != 1:
        return _voce("epdr", etichetta, False, f"protezione «{w.protezione_label.lower()}» nella console WatchGuard")
    if w.motore_aggiornato is False:
        return _voce("epdr", etichetta, False, "motore antivirus non aggiornato")
    giorni = int(ctx.get("epdr_giorni") or 7)
    if w.ultima_connessione and w.ultima_connessione < (ora or timezone.now()) - timedelta(days=giorni):
        return _voce("epdr", etichetta, False, f"non si collega a WatchGuard dal {timezone.localtime(w.ultima_connessione):%d/%m/%Y}: "
                                               "la protezione non riceve aggiornamenti né criteri")
    return _voce("epdr", etichetta, True, "protezione attiva")


STATI_CONFIGURAZIONE = {"error": "in errore", "conflict": "in conflitto con un altro profilo", "nonCompliant": "non applicato"}


def voce_configurazione(chiave: str, ctx: dict) -> dict | None:
    """«Impostazioni di sicurezza di Intune applicate»: nessun profilo di configurazione in errore o in conflitto.
    None se i profili non sono mai stati letti (permesso facoltativo)."""
    conf = ctx.get("configurazioni")
    if conf is None:
        return None
    etichetta = "Impostazioni di sicurezza di Intune applicate"
    voci = conf.get(chiave) or []
    if not voci:
        return _voce("configurazione", etichetta, None, "nessun profilo di configurazione segnalato per questo PC")
    ko = [c for c in voci if c.in_errore]
    if ko:
        return _voce("configurazione", etichetta, False, "; ".join(f"«{c.profilo_nome}» {STATI_CONFIGURAZIONE.get(c.stato, c.stato)}" for c in ko))
    return _voce("configurazione", etichetta, True, f"{len(voci)} profil{'o' if len(voci) == 1 else 'i'} senza errori")


def voce_admin(chiave: str, ctx: dict) -> dict | None:
    """«Nessun amministratore locale in più»: solo per i PC di cui il Registro accessi legge gli eventi."""
    if chiave not in (ctx.get("postazioni") or set()):
        return None
    etichetta = "Nessun amministratore locale fuori elenco"
    extra = (ctx.get("admin") or {}).get(chiave) or []
    if not extra:
        return _voce("admin", etichetta, True)
    return _voce("admin", etichetta, False, "aggiunt" + ("o" if len(extra) == 1 else "i") + " al gruppo Administrators: " + ", ".join(
        f"{x['membro']} ({timezone.localtime(x['aggiunto_il']):%d/%m/%Y}, da {x['da'] or '—'})" for x in extra))


def dotazione(r: dict, ctx: dict | None = None) -> list[dict]:
    """Controlli di dotazione minima su una riga di ``pc_copertura.righe``: ok True/False, None = non si sa.
    I telefoni e tablet di Intune hanno solo i controlli che valgono per loro (cifratura, conformità, asset).
    ``ctx``: ``contesto_dotazione()``, da passare quando si controllano molti dispositivi."""
    d, asset = r.get("intune"), r.get("asset")
    tipo = categoria(r)
    ctx = ctx if ctx is not None else contesto_dotazione()
    voci = []
    if d is None:
        voci.append(_voce("cifrato", "Disco cifrato (BitLocker)", None, "non gestito da Intune: non si sa"))
    else:
        etichetta = "Dispositivo cifrato" if tipo == "mobile" else "Disco cifrato (BitLocker)"
        voci.append(_voce("cifrato", etichetta, d.cifrato if d.cifrato is not None else None,
                          {True: "", False: "Intune lo vede non cifrato", None: "Intune non lo dice"}[d.cifrato]))
        if tipo == "windows":
            for v in (voce_chiave(d, ctx.get("chiavi")), voce_laps(d, ctx.get("laps"))):
                if v is not None:
                    voci.append(v)
    if tipo == "windows":
        voci.append(voce_epdr(r, ctx))
    if d is None:
        voci.append(_voce("intune", "Gestito e conforme in Intune", False, "non gestito da Intune"))
    else:
        conforme = str(d.conformita or "").lower()
        voci.append(_voce("intune", "Gestito e conforme in Intune", True if conforme == "compliant" else (False if conforme == "noncompliant" else None),
                          {"compliant": "", "noncompliant": "non conforme"}.get(conforme, f"conformità «{d.conformita or 'non indicata'}»")))
    if tipo == "windows":
        s = r.get("sistema")
        if s:
            voci.append(_voce("sistema", "Windows supportato", not s["fuori"],
                              f"{s['nome']} fuori supporto" if s["fuori"] else s["nome"]))
        else:
            voci.append(_voce("sistema", "Windows supportato", None, "versione non nota"))
        v = voce_aggiornato(d, ctx.get("revisioni"))
        if v is not None:
            voci.append(v)
        for v in (voce_configurazione(r.get("key") or "", ctx), voce_onedrive(d, ctx.get("onedrive")), voce_admin(r.get("key") or "", ctx)):
            if v is not None:
                voci.append(v)
        nome = r.get("nome") or ""
        standard = not NOME_NON_STANDARD.match(nome)
        voci.append(_voce("nome", "Nome secondo la regola aziendale", standard, "" if standard else f"«{nome}» è un nome dato da Windows"))
    if asset is None:
        voci.append(_voce("asset", "Asset con seriale e assegnatario", False, "non collegato a un asset del registro"))
    else:
        manca = [x for x, v in (("seriale", asset.serial_number), ("assegnatario", asset.assignment_to)) if not (v or "").strip()]
        voci.append(_voce("asset", "Asset con seriale e assegnatario", not manca,
                          f"#{asset.asset_tag} senza {' e '.join(manca)}" if manca else f"#{asset.asset_tag}"))
    return voci


def controllo_ingresso(nome: str) -> list[dict]:
    """Dotazione minima del PC «nome» (scheda PC, finestra di conferma della sostituzione); [] se nessuna fonte lo vede."""
    from . import pc_copertura

    chiave = norm(nome)
    r = next((x for x in pc_copertura.righe(proposte=False) if x["key"] == chiave), None)
    return dotazione(r) if r is not None else []


# --- Dismissione ----------------------------------------------------------------------------------

def _spunta(fatto: bool, *, auto: bool, nota: str = "", da: str = "", non_serve: bool = False) -> dict:
    return {"fatto": bool(fatto), "auto": auto, "non_serve": non_serve, "nota": nota[:300], "da": da[:150],
            "il": timezone.localdate().isoformat() if (fatto or non_serve) else ""}


def apri_destini(s, *, vecchio, nuovo, stato_vecchio: str, disco_da_cancellare: bool, utente: str = "") -> list:
    """Dismissioni aperte dalla conferma di una sostituzione. Il disco spostato porta con sé dati e identità
    (Intune, AD, EPDR): il telaio vecchio non ha più dati, il disco originale del PC nuovo sì."""
    from security.models import DestinoPc as D
    from security.models import SostituzionePc as S

    disco = s.tipo == S.TIPO_DISCO_SPOSTATO
    creati = []
    identita_spostata = {k: _spunta(False, auto=True, non_serve=True, nota="l'identità del PC è passata con il disco")
                         for k, _ in D.CHECKLIST}
    if vecchio is not None and stato_vecchio in dict(D.STATI) and stato_vecchio not in (D.CANCELLATO, D.SMALTITO):
        if disco:
            checklist = dict(identita_spostata, dati=_spunta(False, auto=True, non_serve=True, nota="telaio senza disco"))
            descr = f"Telaio del PC vecchio #{vecchio.asset_tag} {vecchio.name} (senza disco)"
            stato = D.RIUSO if stato_vecchio == D.IN_ATTESA else stato_vecchio
        else:
            checklist, descr, stato = {}, f"PC vecchio #{vecchio.asset_tag} {vecchio.name}", stato_vecchio
        creati.append(D.objects.create(asset=vecchio, descrizione=descr[:255], sostituzione=s, stato=stato,
                                       checklist=checklist, creato_da=(utente or "")[:150]))
    if disco and disco_da_cancellare and nuovo is not None:
        creati.append(D.objects.create(
            asset=nuovo, solo_disco=True, sostituzione=s, stato=D.IN_ATTESA, creato_da=(utente or "")[:150],
            descrizione=f"Disco originale del PC nuovo #{nuovo.asset_tag} (tolto per montare quello del PC vecchio)"[:255],
            checklist=dict(identita_spostata)))
    for d in creati:
        aggiorna(d)
    return creati


def _nomi_del_pc(d) -> set[str]:
    """Nomi con cui il PC dismesso può ancora comparire nelle fonti (non quello passato al PC nuovo)."""
    nomi = set()
    if d.asset is not None:
        nomi.add(norm(d.asset.name))
    s = d.sostituzione
    if s is not None:
        nomi.add(norm(s.nome_vecchio_ora))
        nomi.discard(s.host)
    return nomi - {""}


def aggiorna(d, ora=None) -> bool:
    """Rilegge la checklist dalle fonti e chiude la dismissione se è completa. True se è cambiato qualcosa."""
    from assets.models import DispositivoIntune
    from security.models import ComputerAD, DispositivoEntra, WatchGuardDispositivo

    from .entra_dispositivi import dispositivi_letti
    from .sostituzione_pc import _seriale, intune_attivo

    if d.chiuso_il is not None:
        return False
    ora = ora or timezone.now()
    prima = (dict(d.checklist or {}), d.stato)
    c = dict(d.checklist or {})
    nomi = _nomi_del_pc(d)
    seriali = {_seriale(d.asset.serial_number)} - {""} if d.asset is not None else set()

    def auto(voce, fatto, nota):
        attuale = c.get(voce) or {}
        if attuale.get("non_serve") or (attuale.get("fatto") and not attuale.get("auto")):
            return  # non serve, o spuntata a mano: resta com'è
        c[voce] = _spunta(fatto, auto=True, nota=nota)
        if attuale.get("fatto") and fatto:
            c[voce]["il"] = attuale.get("il") or c[voce]["il"]

    if not d.solo_disco:
        attivi = [x for x in DispositivoIntune.objects.filter(presente=True)
                  if intune_attivo(x, ora) and ((d.asset_id and x.asset_id == d.asset_id) or _seriale(x.seriale) in seriali
                                                or norm(x.nome) in nomi)]
        auto("intune", not attivi, f"ancora in Intune: {', '.join(sorted(x.nome for x in attivi))}" if attivi else "non più in Intune")
        if dispositivi_letti():
            ids = {x.entra_device_id for x in DispositivoIntune.objects.exclude(entra_device_id="")
                   if (d.asset_id and x.asset_id == d.asset_id) or _seriale(x.seriale) in seriali or norm(x.nome) in nomi}
            entra = [e for e in DispositivoEntra.objects.filter(abilitato=True, sparito_il__isnull=True)
                     if e.device_id in ids or norm(e.nome) in nomi]
            auto("entra", not entra, f"ancora abilitato in Entra: {', '.join(sorted(e.nome for e in entra))}" if entra
                 else "nessun dispositivo abilitato in Entra")
        if ComputerAD.objects.exists():
            abil = list(ComputerAD.objects.filter(nome__in=nomi, abilitato=True, sparito_il__isnull=True).values_list("nome_display", flat=True))
            auto("ad", not abil, f"account abilitato: {', '.join(abil)}" if abil else "nessun account computer abilitato")
        wg = WatchGuardDispositivo.objects.filter(presente=True)
        wg = [w for w in wg.only("host", "host_display", "hub_asset_id") if (d.asset_id and w.hub_asset_id == d.asset_id) or w.host in nomi]
        auto("epdr", not wg, f"ancora in WatchGuard: {', '.join(sorted(w.host_display or w.host for w in wg))}" if wg else "non più in WatchGuard")
    d.checklist = c
    cambiato = (c, d.stato) != prima
    if not mancanti(d):
        d.chiuso_il = ora
        _chiudi_asset(d)
        cambiato = True
    if cambiato and d.pk:
        d.save(update_fields=["checklist", "chiuso_il", "stato"])
    return cambiato


def mancanti(d, entra_letto: bool | None = None) -> list[str]:
    """Cosa manca per chiudere la dismissione (vuoto = completa). La voce «Entra» conta solo se i dispositivi di Entra
    sono stati letti almeno una volta: senza il permesso Graph non deve bloccare le dismissioni."""
    from security.models import DestinoPc as D

    from .entra_dispositivi import dispositivi_letti

    if entra_letto is None:
        entra_letto = dispositivi_letti()
    out = []
    voci = dict(D.CHECKLIST, dati="Dati cancellati o supporto distrutto")
    for k, etichetta in voci.items():
        v = (d.checklist or {}).get(k) or {}
        if k == "entra" and not entra_letto and not v.get("fatto"):
            continue
        if k == "dati":
            if not (v.get("non_serve") or v.get("fatto") or d.cancellato_il):
                out.append(etichetta)
        elif not (v.get("fatto") or v.get("non_serve")):
            out.append(etichetta)
    if d.stato == D.IN_ATTESA:
        out.append("Destino: riuso, dati cancellati o smaltimento")
    if d.stato == D.SMALTITO and not (d.raee_formulario and d.smaltito_il):
        out.append("Numero del formulario RAEE e data")
    if serve_approvazione(d) and not d.approvato_il:
        out.append("Verifica di una seconda persona (quattro occhi)")
    return out


def serve_approvazione(d) -> bool:
    """Quattro occhi (A.5.3): i dati escono dall'azienda (cancellati per la vendita/donazione o smaltiti)."""
    from security.models import DestinoPc as D

    from . import soc_settings

    return d.stato in (D.SMALTITO, D.CANCELLATO) and not d.solo_disco and bool(soc_settings.value("ciclo_vita.quattro_occhi"))


def _fornitore(valori: dict):
    """Fornitore scelto nel modulo (vuoto = fatto all'interno); rifiutato se non ha un contratto valido (A.5.19-22)."""
    from anagrafica.models import Fornitore

    from .ciclo_vita_iso import fornitore_valido

    fid = str(valori.get("fornitore") or "").strip()
    if not fid:
        return None
    f = Fornitore.objects.filter(pk=int(fid) if fid.isdigit() else -1, is_active=True).first()
    if f is None:
        raise ValueError("Fornitore non trovato.")
    v = fornitore_valido(f)
    if not v["ok"]:
        raise ValueError(f"{f.ragione_sociale}: {v['testo']}. Registra il contratto nella scheda del fornitore prima di affidargli i dati.")
    return f


def _chiudi_asset(d) -> None:
    """A dismissione completa: smaltito → asset dismesso; riuso → in magazzino, pronto da riassegnare."""
    from assets.models import Asset
    from security.models import DestinoPc as D

    a = d.asset
    if a is None or d.solo_disco:
        return
    nuovo = Asset.STATUS_RETIRED if d.stato in (D.SMALTITO, D.CANCELLATO) else Asset.STATUS_IN_STOCK if d.stato == D.RIUSO else None
    if nuovo and a.status != nuovo:
        a.status = nuovo
        a.notes = f"{(a.notes or '').rstrip()}\n{timezone.localdate():%d/%m/%Y}: dismissione chiusa ({d.get_stato_display().lower()}).".strip()
        a.save(update_fields=["status", "notes", "updated_at"])


def _data(valore) -> date:
    try:
        v = date.fromisoformat(str(valore or ""))
    except ValueError:
        raise ValueError("La data non è valida.") from None
    if v > timezone.localdate():
        raise ValueError("La data non può essere nel futuro.")
    return v


def registra(d, azione: str, valori: dict, utente: str = "") -> str:
    """Azione a mano su una dismissione; ritorna il messaggio per l'utente, ValueError se non si può."""
    from security.models import DestinoPc as D

    if d.chiuso_il is not None:
        raise ValueError("Questa dismissione è già chiusa.")
    utente = (utente or "")[:150]
    c = dict(d.checklist or {})
    if azione == "cancellazione":
        metodo = valori.get("metodo", "")
        if metodo not in dict(D.METODI):
            raise ValueError("Scegli come sono stati cancellati i dati.")
        d.metodo, d.cancellato_il, d.cancellato_da = metodo, _data(valori.get("data")), utente
        f = _fornitore(valori)
        if f is not None:
            d.fornitore = f
        c["dati"] = _spunta(True, auto=False, da=utente, nota=d.get_metodo_display())
        c["dati"]["il"] = d.cancellato_il.isoformat()
        if metodo == D.METODO_REINSTALLAZIONE:
            d.stato = D.RIUSO  # la sola reinstallazione vale per il riuso interno, non per l'uscita dall'azienda
        elif d.stato != D.RIUSO:
            d.stato = D.CANCELLATO
        msg = f"Cancellazione registrata ({d.get_metodo_display().lower()}, {d.cancellato_il:%d/%m/%Y})."
    elif azione == "riuso":
        d.stato = D.RIUSO
        msg = "Segnato da riassegnare: va reinizializzato prima di darlo a un'altra persona."
    elif azione == "smaltimento":
        dati = c.get("dati") or {}
        if not (dati.get("fatto") or dati.get("non_serve") or d.cancellato_il):
            raise ValueError("Prima dello smaltimento registra la cancellazione dei dati o la distruzione del disco (IDOR CN 02 §4.2).")
        if d.metodo == D.METODO_REINSTALLAZIONE:
            raise ValueError("La sola reinstallazione non basta per uno smaltimento: registra una cancellazione sicura o la distruzione.")
        formulario = str(valori.get("formulario") or "").strip()[:80]
        if not formulario:
            raise ValueError("Scrivi il numero del formulario RAEE.")
        f = _fornitore(valori)
        d.stato, d.raee_formulario, d.smaltito_il, d.smaltito_da = D.SMALTITO, formulario, _data(valori.get("data")), utente
        if f is not None:
            d.fornitore = f
        msg = f"Smaltimento RAEE registrato (formulario {formulario})."
    elif azione == "approva":
        if not serve_approvazione(d):
            raise ValueError("Questa dismissione non richiede la verifica di una seconda persona.")
        if d.stato == D.SMALTITO and not (d.raee_formulario and d.smaltito_il):
            raise ValueError("Prima registra lo smaltimento con il formulario RAEE.")
        chi = {x.casefold() for x in (d.cancellato_da, d.smaltito_da) if x}
        if utente.casefold() in chi:
            raise ValueError("La verifica va fatta da una persona diversa da chi ha registrato cancellazione o smaltimento.")
        d.approvato_da, d.approvato_il = utente, timezone.now()
        msg = "Verifica registrata: cancellazione e destino controllati da una seconda persona."
    elif azione == "spunta":
        voce = valori.get("voce", "")
        if voce not in dict(D.CHECKLIST):
            raise ValueError("Voce della checklist non valida.")
        c[voce] = _spunta(True, auto=False, da=utente, nota=str(valori.get("nota") or "").strip()[:300] or "fatto a mano")
        msg = f"«{dict(D.CHECKLIST)[voce]}» segnato come fatto."
    else:
        raise ValueError("Azione non valida.")
    nota = str(valori.get("nota_destino") or "").strip()
    if nota:
        d.note = f"{(d.note or '').rstrip()}\n{timezone.localdate():%d/%m/%Y} {utente}: {nota[:500]}".strip()
    d.checklist = c
    d.save()
    aggiorna(d)
    if d.chiuso_il:
        msg += " Dismissione completa: chiusa."
    return msg


ALLEGATO_ESTENSIONI = {".pdf", ".png", ".jpg", ".jpeg", ".mp4"}
# Il verbale firmato è un documento: niente video.
VERBALE_FIRMATO_ESTENSIONI = {".pdf", ".png", ".jpg", ".jpeg"}
ALLEGATO_MAX_BYTES = 15 * 1024 * 1024


def allega(d, file, tipo: str, utente: str = ""):
    """Prova allegata a una dismissione, anche già chiusa (il formulario RAEE torna dopo settimane), con l'impronta
    SHA-256 del contenuto. Il file va già validato (estensione, tipo vero, dimensione) da chi lo riceve."""
    import hashlib
    import os

    from django.core.files.base import ContentFile

    from security.models import AllegatoDestino as A

    if tipo not in dict(A.TIPI):
        raise ValueError("Scegli che cos'è il file allegato.")
    file.seek(0)
    contenuto = file.read()
    if not contenuto:
        raise ValueError("Il file è vuoto.")
    sha = hashlib.sha256(contenuto).hexdigest()
    if A.objects.filter(destino=d, sha256=sha).exists():
        raise ValueError("Questo file è già allegato alla dismissione.")
    originale = os.path.basename(str(getattr(file, "name", "") or "allegato"))[:255]
    estensione = os.path.splitext(originale)[1].lower()
    a = A(destino=d, tipo=tipo, nome_originale=originale, sha256=sha, dimensione=len(contenuto), caricato_da=(utente or "")[:150])
    a.file.save(f"dismissione{d.pk}_{tipo}_{sha[:16]}{estensione}", ContentFile(contenuto), save=False)
    a.save()
    return a


def apri_a_mano(asset, *, stato: str, utente: str = "") -> object:
    """Dismissione aperta dalla pagina Ciclo di vita per un PC che esce dall'uso senza una sostituzione."""
    from security.models import DestinoPc as D

    if stato not in (D.IN_ATTESA, D.RIUSO):
        raise ValueError("Stato iniziale non valido.")
    if D.objects.filter(asset=asset, chiuso_il__isnull=True, solo_disco=False).exists():
        raise ValueError(f"L'asset #{asset.asset_tag} ha già una dismissione aperta.")
    d = D.objects.create(asset=asset, descrizione=f"PC #{asset.asset_tag} {asset.name}"[:255], stato=stato,
                         creato_da=(utente or "")[:150])
    aggiorna(d)
    return d


def aggiorna_tutti(ora=None) -> dict:
    from security.models import DestinoPc

    cambiati = chiusi = 0
    for d in DestinoPc.objects.filter(chiuso_il__isnull=True).select_related("asset", "sostituzione"):
        if aggiorna(d, ora):
            cambiati += 1
            chiusi += int(d.chiuso_il is not None)
    return {"dismissioni_aggiornate": cambiati, "dismissioni_chiuse": chiusi}


# --- Account computer di Active Directory ---------------------------------------------------------

def leggi_computer_ad() -> list[dict]:
    """Tutti gli account computer del dominio, anche disabilitati (sola lettura)."""
    from registro_log.ad import _cerca, _connessione

    conn = _connessione()
    try:
        return _cerca(conn, "(objectCategory=computer)",
                      ["name", "distinguishedName", "userAccountControl", "operatingSystem", "lastLogonTimestamp", "whenCreated",
                       "objectGUID"])
    finally:
        try:
            conn.unbind()
        except Exception:  # noqa: BLE001
            pass


def applica_computer_ad(computer: list[dict], ora=None) -> dict:
    """Fotografia degli account computer. Lettura incompleta = errore prima di arrivare qui (``_cerca``)."""
    from registro_log.ad import UAC_DISABILITATO, _valore, data_ad
    from security.models import ComputerAD

    from .identita_pc import nota_rinomina

    ora = ora or timezone.now()
    esistenti = {c.nome: c for c in ComputerAD.objects.all()}
    per_guid = {c.object_guid: c for c in esistenti.values() if c.object_guid}
    visti, nuovi, rinominati = set(), 0, 0
    for x in computer:
        display = str(_valore(x.get("name")) or "").strip()
        nome = norm(display)
        if not nome:
            continue
        visti.add(nome)
        guid = guid_ad(x.get("objectGUID"))
        c = per_guid.get(guid) if guid else None
        if c is not None and c.nome != nome:
            # Stesso account computer (stesso objectGUID) con un nome nuovo: rinominato in AD.
            altro = esistenti.pop(nome, None)
            if altro is not None and altro.pk != c.pk:
                altro.delete()  # vecchio account rimasto col nome che ora usa questo: due righe con lo stesso nome no
            esistenti.pop(c.nome, None)
            rinominati += int(nota_rinomina(c, c.nome_display or c.nome, display, ora))
            c.nome = nome[:120]
            esistenti[nome] = c
        c = c or esistenti.get(nome) or ComputerAD(nome=nome[:120])
        nuovi += int(c.pk is None)
        if guid:
            c.object_guid = guid
        c.nome_display = display[:120]
        c.dn = str(_valore(x.get("distinguishedName")) or "")[:500]
        c.abilitato = not (int(_valore(x.get("userAccountControl")) or 0) & UAC_DISABILITATO)
        c.sistema = str(_valore(x.get("operatingSystem")) or "")[:120]
        c.ultimo_accesso = data_ad(x.get("lastLogonTimestamp"))
        c.creato_ad_il = data_ad(x.get("whenCreated"))
        c.visto_il, c.sparito_il = ora, None
        c.save()
    spariti = ComputerAD.objects.filter(sparito_il__isnull=True).exclude(nome__in=visti).update(sparito_il=ora) if visti else 0
    return {"computer": len(visti), "nuovi": nuovi, "spariti": spariti, "rinominati": rinominati}


def guid_ad(v) -> str:
    """objectGUID di AD come testo minuscolo senza graffe: ldap3 lo dà come «{...}» con lo schema, come byte senza."""
    import uuid

    from registro_log.ad import _valore

    v = _valore(v)
    if not v:
        return ""
    if isinstance(v, (bytes, bytearray)):
        try:
            return str(uuid.UUID(bytes_le=bytes(v)))
        except ValueError:
            return ""
    testo = str(v).strip().strip("{}").lower()
    try:
        return str(uuid.UUID(testo))
    except ValueError:
        return ""


def sincronizza_computer_ad() -> dict:
    from registro_log.ad import configurato

    from .identita_pc import aggiorna

    if not configurato():
        return {"skipped": "LDAP non configurato"}
    esito = applica_computer_ad(leggi_computer_ad())
    esito["identita"] = aggiorna()
    return esito


# --- Quadro delle anomalie ------------------------------------------------------------------------

def _persona_da_upn(upn: str):
    from security.models import IdentitaAccount as I

    from .identita import titolare_di

    if not upn:
        return None
    r = titolare_di(I.TIPO_M365, upn)
    if r is not None and r.titolare == I.TITOLARE_PERSONA and r.anagrafica_id:
        return r.anagrafica_id, r.titolare_testo
    return None


PC_FERMO_GIORNI = 30


def pc_fermi(ora=None, ctx: dict | None = None, righe: list | None = None) -> list[dict]:
    """PC e portatili in uso con un assegnatario che nessuna fonte con data (Intune, WatchGuard, Entra, AD) vede da più di
    ``ciclo_vita.pc_fermo_giorni``. Quelli mai visti sono già tra i «PC in uso che nessuna fonte vede»; fuori quelli
    fuori rete per scelta e quelli già segnalati smarriti o in dismissione."""
    from assets.models import Asset
    from security.models import ComputerAD, DestinoPc, DispositivoEntra, PcFuoriRete, PcPerso

    from . import pc_copertura, soc_settings

    ora = ora or timezone.now()
    giorni = int(soc_settings.value("ciclo_vita.pc_fermo_giorni") or PC_FERMO_GIORNI)
    limite = ora - timedelta(days=giorni)
    ctx = ctx if ctx is not None else contesto_dotazione()
    righe = righe if righe is not None else pc_copertura.righe(proposte=False)
    per_asset = {r["asset"].pk: r for r in righe if r["asset"] is not None}
    esclusi = set(PcFuoriRete.objects.values_list("asset_id", flat=True))
    esclusi |= set(PcPerso.objects.filter(chiuso_il__isnull=True).exclude(asset_id=None).values_list("asset_id", flat=True))
    esclusi |= set(DestinoPc.objects.filter(chiuso_il__isnull=True).exclude(asset_id=None).values_list("asset_id", flat=True))
    entra_id = {e.device_id: e.ultimo_accesso for e in DispositivoEntra.objects.filter(sparito_il__isnull=True).only("device_id", "ultimo_accesso")}
    entra_nome = {norm(e.nome): e.ultimo_accesso for e in DispositivoEntra.objects.filter(sparito_il__isnull=True).only("nome", "ultimo_accesso")}
    ad = {c.nome: c.ultimo_accesso for c in ComputerAD.objects.filter(sparito_il__isnull=True).only("nome", "ultimo_accesso")}
    out = []
    for a in Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=_tipi_pc()).exclude(assignment_to="").order_by("name"):
        if a.pk in esclusi or not (a.assignment_to or "").strip():
            continue
        r = per_asset.get(a.pk)
        chiave = r["key"] if r else norm(a.name)
        d = r["intune"] if r else None
        w = (ctx.get("wg") or {}).get(chiave)
        contatti = [("Intune", d.ultima_sync if d else None), ("WatchGuard", w.ultima_connessione if w else None),
                    ("Entra", entra_id.get(d.entra_device_id) if d is not None and d.entra_device_id else entra_nome.get(chiave)),
                    ("AD", ad.get(chiave))]
        contatti = [(f, q) for f, q in contatti if q]
        if not contatti:
            continue
        ultimo = max(q for _f, q in contatti)
        if ultimo < limite:
            out.append({"asset": a, "ultimo": ultimo, "giorni": (ora - ultimo).days,
                        "fonti": ", ".join(f"{f} {timezone.localtime(q):%d/%m/%Y}" for f, q in sorted(contatti, key=lambda x: x[1], reverse=True))})
    out.sort(key=lambda x: x["ultimo"])
    return out


def quadro(ora=None) -> dict:
    """Tutto ciò che la pagina Ciclo di vita mostra, in un giro di letture."""
    from assets.models import Asset, DispositivoIntune
    from security.models import ComputerAD, DestinoPc, PcFuoriRete, SostituzionePc, WatchGuardDispositivo

    from . import pc_copertura
    from .sostituzione_pc import intune_attivo, intune_non_reinstallato

    ora = ora or timezone.now()
    righe = pc_copertura.righe(proposte=False)
    out: dict = {}

    from .entra_dispositivi import stato_permessi

    out["entra"] = stato_permessi()
    ctx = contesto_dotazione()
    destini = list(DestinoPc.objects.filter(chiuso_il__isnull=True).select_related("asset", "sostituzione")
                   .prefetch_related("allegati"))
    from .ciclo_vita_iso import da_restituire, fornitore_valido, mancanti_perso, rentri_formulario, stato_riesame

    for d in destini:
        d.mancano = mancanti(d, entra_letto=out["entra"]["dispositivi"] is True)
        d.voci = [{"codice": k, "etichetta": e, **((d.checklist or {}).get(k) or {})} for k, e in DestinoPc.CHECKLIST]
        d.serve_approvazione = serve_approvazione(d)
        d.rentri = rentri_formulario(d.raee_formulario) if d.raee_formulario else []
        d.fornitore_stato = fornitore_valido(d.fornitore) if d.fornitore_id else None
    out["destini"] = destini
    out["destini_chiusi"] = list(DestinoPc.objects.filter(chiuso_il__isnull=False).select_related("asset", "fornitore")
                                 .prefetch_related("allegati").order_by("-chiuso_il")[:20])

    from security.models import PcPerso, RestituzionePc

    out["restituzioni"] = da_restituire()
    out["restituzioni_fatte"] = list(RestituzionePc.objects.select_related("asset")[:10])
    persi = list(PcPerso.objects.filter(chiuso_il__isnull=True).select_related("asset", "incidente"))
    for p in persi:
        p.mancano = mancanti_perso(p)
        p.voci = [{"codice": k, "etichetta": e, **((p.checklist or {}).get(k) or {})} for k, e in PcPerso.CHECKLIST]
    out["persi"] = persi
    out["persi_chiusi"] = list(PcPerso.objects.filter(chiuso_il__isnull=False).select_related("asset", "incidente").order_by("-chiuso_il")[:10])
    out["riesame"] = stato_riesame()

    from security.models import ConsegnaPc

    from .ciclo_vita_iso import senza_consegna, stato_conservazione, supporti_rimovibili

    out["consegne_mancanti"] = senza_consegna()
    out["consegne"] = list(ConsegnaPc.objects.select_related("asset")[:10])
    from .ciclo_vita_iso import fine_vita, verbali_da_firmare

    out["verbali_da_firmare"] = verbali_da_firmare()
    for c in out["verbali_da_firmare"]:
        c.giorni = (timezone.localtime(ora).date() - c.consegnato_il).days
    out["fine_vita_stato"] = fine_vita(timezone.localtime(ora).date())
    out["fine_vita"] = out["fine_vita_stato"]["righe"]
    out["pc_fermi"] = pc_fermi(ora, ctx=ctx, righe=righe)
    from . import soc_settings

    out["pc_fermo_giorni"] = int(soc_settings.value("ciclo_vita.pc_fermo_giorni") or PC_FERMO_GIORNI)
    out["configurazioni_ko"] = [] if ctx["configurazioni"] is None else sorted(
        ((k, [c for c in v if c.in_errore]) for k, v in ctx["configurazioni"].items() if any(c.in_errore for c in v)), key=lambda x: x[0])
    out["usb"] = supporti_rimovibili(ora)
    out["conservazione"] = stato_conservazione()
    out["postazioni_lette"] = len(ctx["postazioni"])

    riass = []
    for s in SostituzionePc.objects.filter(stato=SostituzionePc.CONFERMATA, tipo=SostituzionePc.TIPO_RIASSEGNATO,
                                           reinizializzato_il__isnull=True).select_related("asset_nuovo"):
        s.avviso_intune = intune_non_reinstallato(s)
        riass.append(s)
    out["da_reinizializzare"] = riass

    # Dotazione minima dei PC client (Intune o asset PC/portatile).
    tipi = _tipi_pc()
    dot = []
    for r in righe:
        if not (r["intune"] or (r["asset"] and r["asset"].asset_type in tipi)):
            continue
        ko = [v for v in dotazione(r, ctx) if v["ok"] is False]
        if ko:
            dot.append({"r": r, "ko": ko})
    out["dotazione"] = dot
    out["admin_extra"] = [{"r": x["r"], "voce": v} for x in dot for v in x["ko"] if v["codice"] == "admin"]
    out["non_conformi"] = sorted((r["intune"] for r in righe if r["intune"] is not None and r["intune"].non_conforme_dal),
                                 key=lambda d: d.non_conforme_dal)

    # Assegnatari: asset dei PC senza assegnatario, con la persona che Intune indica.
    assegna = []
    for r in righe:
        a, d = r["asset"], r["intune"]
        if a is None or d is None or (a.assignment_to or "").strip() or not intune_attivo(d, ora):
            continue
        p = _persona_da_upn(d.utente_upn)
        if p:
            assegna.append({"r": r, "asset": a, "persona_id": p[0], "persona": p[1] or d.utente_nome})
    out["assegna"] = assegna

    attivi = [d for d in DispositivoIntune.objects.filter(presente=True).select_related("asset") if intune_attivo(d, ora)]
    per_utente: dict[str, list] = {}
    for d in attivi:
        if d.utente_upn and "windows" in (d.sistema or "").lower():
            per_utente.setdefault(d.utente_upn.lower(), []).append(d)
    out["mobili"] = sum(1 for r in righe if r["intune"] is not None and categoria(r) == "mobile")
    out["piu_pc"] = sorted(([v[0].utente_nome or k, sorted(v, key=lambda x: x.nome.lower())] for k, v in per_utente.items() if len(v) > 1),
                           key=lambda x: x[0].lower())

    fermi = [d for d in DispositivoIntune.objects.filter(presente=True).select_related("asset") if not intune_attivo(d, ora)]
    lungo = ora - timedelta(days=INTUNE_FERMO_LUNGO_GIORNI)
    out["intune_fermi"] = sorted(fermi, key=lambda d: d.ultima_sync or ora)
    out["intune_fermi_lungo"] = sum(1 for d in fermi if d.ultima_sync and d.ultima_sync < lungo)

    out["senza_asset"] = {
        "intune": [d for d in attivi if d.asset_id is None],
        "watchguard": list(WatchGuardDispositivo.objects.filter(presente=True, hub_asset__isnull=True).order_by("host")),
        "soc": [r for r in righe if r["asset"] is None and r["soc"] and not r["intune"] and not r["watchguard"]],
    }

    # Asset «in uso» che nessuna fonte vede.
    visti = {r["asset"].pk for r in righe if r["asset"] is not None}
    fuori = {f.asset_id: f for f in PcFuoriRete.objects.all()}
    nomi_visti = {r["key"] for r in righe}
    fantasmi, per_scelta = [], []
    for a in Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=tipi).order_by("name"):
        if a.pk in visti or norm(a.name) in nomi_visti:
            continue
        (per_scelta if a.pk in fuori else fantasmi).append(a)
        if a.pk in fuori:
            a.fuori_rete_motivo = fuori[a.pk].motivo
    out["fantasmi"], out["fuori_rete"] = fantasmi, per_scelta

    limite_ad = ora - timedelta(days=AD_INATTIVO_GIORNI)
    out["ad_letto"] = ComputerAD.objects.exists()
    out["ad_inattivi"] = list(ComputerAD.objects.filter(abilitato=True, sparito_il__isnull=True, ultimo_accesso__lt=limite_ad)
                              .order_by("ultimo_accesso"))

    from security.models import DispositivoEntra

    out["entra_inattivi"] = list(DispositivoEntra.objects.filter(abilitato=True, sparito_il__isnull=True,
                                                                 ultimo_accesso__lt=ora - timedelta(days=INATTIVO_ENTRA_GIORNI))
                                 .order_by("ultimo_accesso"))
    out["date_mancanti"] = list(Asset.objects.filter(status=Asset.STATUS_IN_USE, asset_type__in=tipi)
                                .filter(purchase_date__isnull=True) | Asset.objects.filter(
                                    status=Asset.STATUS_IN_USE, asset_type__in=tipi, warranty_end__isnull=True))
    out["date_mancanti"] = sorted({a.pk: a for a in out["date_mancanti"]}.values(), key=lambda a: a.name.lower())
    out["righe_pc"] = righe  # per la vista «una riga per PC» (services/ciclo_vita_checklist.py)
    return out


# --- Registro delle sostituzioni e dismissioni ----------------------------------------------------

REGISTRO_COLONNE = ["Data", "Evento", "PC / nome", "Asset", "Seriale", "Tipo / destino", "Dati", "RAEE", "Chi", "Stato"]


def registro(dal: date | None = None, al: date | None = None) -> list[list]:
    """Righe del registro (MOD.167 Asset Inventory): sostituzioni confermate e dismissioni, dalla più recente."""
    from security.models import DestinoPc, SostituzionePc

    righe = []
    for s in SostituzionePc.objects.filter(stato=SostituzionePc.CONFERMATA).select_related("asset_vecchio", "asset_nuovo"):
        quando = s.sostituito_il or (timezone.localtime(s.deciso_il).date() if s.deciso_il else None)
        vecchio = f"#{s.asset_vecchio.asset_tag} {s.asset_vecchio.name}" if s.asset_vecchio else "—"
        nuovo = f"#{s.asset_nuovo.asset_tag} {s.asset_nuovo.name}" if s.asset_nuovo else "—"
        tipo = s.get_tipo_display() if s.tipo else "PC nuovo installato da zero"
        if s.tipo == SostituzionePc.TIPO_RIASSEGNATO:
            tipo += f" · reinizializzato il {s.reinizializzato_il:%d/%m/%Y}" if s.reinizializzato_il else " · reinizializzazione non registrata"
        righe.append([quando, "Sostituzione", s.host_display or s.host, f"{vecchio} → {nuovo}",
                      f"{s.seriale_vecchio or '—'} → {s.seriale_nuovo or '—'}", tipo, "", "", s.deciso_da, "Confermata"])
    for d in DestinoPc.objects.select_related("asset", "fornitore").prefetch_related("allegati"):
        quando = timezone.localtime(d.creato_il).date()
        dati = (f"{d.get_metodo_display()} il {d.cancellato_il:%d/%m/%Y} ({d.cancellato_da})" if d.cancellato_il
                else ("non serve" if ((d.checklist or {}).get("dati") or {}).get("non_serve") else "da fare"))
        allegati = list(d.allegati.all())
        if allegati:
            dati += " · allegati: " + "; ".join(f"{a.get_tipo_display()} (SHA-256 {a.sha256})" for a in allegati)
        if d.fornitore_id:
            dati += f" · fornitore: {d.fornitore.ragione_sociale}"
        if d.approvato_il:
            dati += f" · verificato da {d.approvato_da} il {timezone.localtime(d.approvato_il):%d/%m/%Y}"
        raee = f"{d.raee_formulario} del {d.smaltito_il:%d/%m/%Y}" if d.smaltito_il else ""
        righe.append([quando, "Dismissione", d.descrizione, f"#{d.asset.asset_tag}" if d.asset else "—",
                      (d.asset.serial_number or "—") if d.asset else "—", d.get_stato_display(), dati, raee, d.creato_da,
                      "Chiusa il " + timezone.localtime(d.chiuso_il).strftime("%d/%m/%Y") if d.chiuso_il else "Aperta"])
    from security.models import PcPerso, RestituzionePc

    for x in RestituzionePc.objects.select_related("asset"):
        righe.append([x.restituito_il, "Restituzione", x.persona, f"#{x.asset.asset_tag}" if x.asset else "—",
                      (x.asset.serial_number or "—") if x.asset else "—", x.get_poi_display(), x.condizioni or "—", "",
                      f"ricevuto da {x.ricevuto_da}", "Registrata"])
    from security.models import ConsegnaPc

    for x in ConsegnaPc.objects.select_related("asset"):
        righe.append([x.consegnato_il, "Consegna", x.persona, f"#{x.asset.asset_tag}" if x.asset else "—",
                      (x.asset.serial_number or "—") if x.asset else "—", f"presa visione: {x.regolamento}",
                      (x.accessori or "—") + (f" · verbale firmato (SHA-256 {x.firmato_sha256})" if x.firmato else " · verbale firmato da caricare"), "",
                      f"consegnato da {x.consegnato_da}", "Registrata"])
    for x in PcPerso.objects.select_related("asset", "incidente"):
        inc = f"incidente {x.incidente.code or x.incidente_id}" if x.incidente_id else "—"
        cifr = {True: "disco cifrato", False: "disco NON cifrato", None: "cifratura non nota"}[x.cifrato]
        stato = ("Ritrovato il " + x.ritrovato_il.strftime("%d/%m/%Y") if x.ritrovato_il else
                 "Chiusa il " + timezone.localtime(x.chiuso_il).strftime("%d/%m/%Y") if x.chiuso_il else "Aperta")
        righe.append([x.avvenuto_il, x.get_tipo_display(), x.descrizione, f"#{x.asset.asset_tag}" if x.asset else "—",
                      (x.asset.serial_number or "—") if x.asset else "—", inc, cifr, "", x.segnalato_da, stato])
    righe = [r for r in righe if (dal is None or (r[0] and r[0] >= dal)) and (al is None or (r[0] and r[0] <= al))]
    righe.sort(key=lambda r: r[0] or date.min, reverse=True)
    return righe


# --- Alert del SOC --------------------------------------------------------------------------------

def _source():
    from security.models import SecuritySource, SourceType

    source, _ = SecuritySource.objects.get_or_create(name=SOURCE_NAME, defaults={"source_type": SourceType.API, "vendor": "novicrom"})
    return source


def controlli(ora=None) -> dict[str, list[dict]]:
    """{codice: [{"chiave", "pc", "dettaglio"}]}: i PC che oggi non passano i controlli con alert."""
    from security.models import DestinoPc

    from . import pc_copertura, soc_settings

    ora = ora or timezone.now()
    out = {c: [] for c in ALERT_CONTROLLI}
    tipi = _tipi_pc()
    ctx = contesto_dotazione()
    giorni_nc = int(soc_settings.value("ciclo_vita.non_conforme_giorni") or 7)
    for r in pc_copertura.righe(proposte=False):
        d = r["intune"]
        client = d is not None or (r["asset"] is not None and r["asset"].asset_type in tipi)
        if not client:
            continue
        if categoria(r) == "mobile":
            if d.non_conforme_dal and d.non_conforme_dal < ora - timedelta(days=giorni_nc):
                out["non_conforme"].append({"chiave": r["key"], "pc": r["nome"],
                                            "dettaglio": f"Non conforme ai criteri di Intune dal {timezone.localtime(d.non_conforme_dal):%d/%m/%Y}."})
            if d.cifrato is False:
                out["non_cifrato"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Intune segnala il dispositivo mobile non cifrato."})
            continue
        v = voce_epdr(r, ctx, ora)
        w = (ctx.get("wg") or {}).get(r["key"])
        if v["ok"] is False and w is not None:
            voce = {"chiave": r["key"], "pc": r["nome"], "dettaglio": v["testo"][:1].upper() + v["testo"][1:] + "."}
            if w.protezione != 1:
                out["epdr_ko"].append(voce)
            elif w.motore_aggiornato is False:
                out["epdr_motore"].append(voce)
            elif d is not None and d.ultima_sync and d.ultima_sync >= ora - timedelta(hours=EPDR_SILENTE_VISTO_ORE):
                voce["dettaglio"] += f" Intune lo ha visto il {timezone.localtime(d.ultima_sync):%d/%m/%Y %H:%M}: è acceso."
                out["epdr_silente"].append(voce)
        if d is not None and not r["watchguard"] and r["key"] not in ctx["wg"]:
            out["senza_epdr"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Gestito da Intune ma WatchGuard EPDR non lo vede."})
        if d is not None and d.cifrato is False:
            out["non_cifrato"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Intune segnala il disco non cifrato (BitLocker)."})
        v = voce_laps(d, ctx["laps"])
        if v is not None and v["ok"] is False:
            out["senza_laps"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "LAPS è in uso ma per questo PC in Entra non c'è la password dell'amministratore locale."})
        v = voce_aggiornato(d, ctx["revisioni"])
        if v is not None and v["ok"] is False:
            out["windows_indietro"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": v["testo"] + "."})
        v = voce_chiave(d, ctx["chiavi"])
        if v is not None and v["ok"] is False:
            out["senza_chiave"].append({"chiave": r["key"], "pc": r["nome"],
                                        "dettaglio": "Intune lo vede cifrato ma in Entra non c'è la chiave di ripristino del disco di sistema."})
        if d is not None and d.non_conforme_dal and d.non_conforme_dal < ora - timedelta(days=giorni_nc):
            out["non_conforme"].append({"chiave": r["key"], "pc": r["nome"],
                                        "dettaglio": f"Non conforme ai criteri di Intune dal {timezone.localtime(d.non_conforme_dal):%d/%m/%Y}."})
        v = voce_admin(r["key"], ctx)
        if v is not None and v["ok"] is False:
            for x in ctx["admin"].get(r["key"], []):
                out["admin_locale"].append({"chiave": f"{r['key']}|{x['membro'].casefold()}", "pc": r["nome"],
                                            "dettaglio": f"{x['membro']} aggiunto al gruppo Administrators il "
                                                         f"{timezone.localtime(x['aggiunto_il']):%d/%m/%Y %H:%M} da {x['da'] or '—'} e non più tolto."})
        v = voce_configurazione(r["key"], ctx)
        if v is not None and v["ok"] is False:
            out["configurazione"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Profili di configurazione di Intune: " + v["testo"] + "."})
        v = voce_onedrive(d, ctx["onedrive"])
        if v is not None and v["ok"] is False:
            out["senza_onedrive"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": v["testo"] + "."})
        if r.get("sistema") and r["sistema"]["fuori"]:
            out["sistema_fuori"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": f"{r['sistema']['nome']} non riceve più aggiornamenti."})
    giorni = int(soc_settings.value("ciclo_vita.dismissione_giorni") or 30)
    for d in DestinoPc.objects.filter(chiuso_il__isnull=True, creato_il__lt=ora - timedelta(days=giorni)):
        out["dismissione_ferma"].append({"chiave": f"destino{d.pk}", "pc": d.descrizione,
                                         "dettaglio": f"Aperta dal {timezone.localtime(d.creato_il):%d/%m/%Y}: manca {', '.join(mancanti(d)).lower()}."})
    from .ciclo_vita_iso import VERBALE_FIRMATO_GIORNI, da_restituire, senza_consegna, stato_riesame, supporti_rimovibili, verbali_da_firmare

    oggi = timezone.localtime(ora).date()
    for c in verbali_da_firmare():
        if (oggi - c.consegnato_il).days > VERBALE_FIRMATO_GIORNI:
            out["verbale_da_firmare"].append({"chiave": f"firma{c.pk}", "pc": c.descrizione,
                                              "dettaglio": f"Consegnato a {c.persona} il {c.consegnato_il:%d/%m/%Y}: la scansione del verbale firmato non è ancora caricata."})
    for x in pc_fermi(ora, ctx=ctx):
        out["pc_fermo"].append({"chiave": f"fermo{x['asset'].pk}", "pc": f"#{x['asset'].asset_tag} {x['asset'].name}",
                                "dettaglio": f"Assegnato a {x['asset'].assignment_to}, ultimo contatto il {timezone.localtime(x['ultimo']):%d/%m/%Y} "
                                             f"({x['fonti']}): perso, dimenticato o da restituire?"})
    for a in senza_consegna():
        out["consegna"].append({"chiave": f"consegna{a.pk}-{norm(a.assignment_to)}", "pc": f"#{a.asset_tag} {a.name}",
                                "dettaglio": f"Assegnato a {a.assignment_to} senza il verbale di consegna con la presa visione del regolamento."})
    usb = supporti_rimovibili(ora)
    if usb["violazione"]:
        out["usb_vietata"].append({"chiave": "usb", "pc": f"{usb['pc_con_usb']} PC",
                                   "dettaglio": f"Le chiavette sono bloccate per criterio, ma negli ultimi {usb['giorni']} giorni "
                                                f"{usb['pc_con_usb']} PC ne hanno vista una. Il dettaglio si apre solo con un'indagine "
                                                "del Registro accessi (dati riservati, art. 4 L. 300/1970)."})
    for x in da_restituire():
        cosa = f"#{x['asset'].asset_tag} {x['asset'].name}" if x["asset"] is not None else x["intune"].nome
        out["restituzione"].append({"chiave": f"rest-{x['chiave']}-{x['persona_id']}", "pc": cosa,
                                    "dettaglio": f"{x['persona']} ha lasciato l'azienda il {x['cessato_il']:%d/%m/%Y} e ha ancora {cosa} ({x['fonte']})."})
    rs = stato_riesame()
    if rs["scaduto"]:
        quando = f"l'ultimo è del {timezone.localtime(rs['ultimo'].eseguito_il):%d/%m/%Y}" if rs["ultimo"] else "mai fatto"
        out["riesame"].append({"chiave": "riesame", "pc": "Inventario dei dispositivi",
                               "dettaglio": f"Riesame dell'inventario da fare ogni {rs['ogni_giorni']} giorni: {quando}."})
    return out


def _motore_in_tolleranza(attesi: dict, ora) -> set:
    """Chiavi «motore non aggiornato» viste da meno di EPDR_MOTORE_ORE: ricorda la prima vista, dimentica i rientri."""
    import json

    from core.models import SiteConfig

    try:
        viste = json.loads(SiteConfig.get(CHIAVE_MOTORE_PRIMA_VISTA, "") or "{}")
    except (TypeError, ValueError):
        viste = {}
    nuove, dentro = {}, set()
    for dedup, (codice, _v) in attesi.items():
        if codice != "epdr_motore":
            continue
        try:
            prima = datetime.fromisoformat(viste[dedup]) if dedup in viste else ora
        except ValueError:
            prima = ora
        nuove[dedup] = prima.isoformat()
        if ora - prima < timedelta(hours=EPDR_MOTORE_ORE):
            dentro.add(dedup)
    if nuove != viste:
        SiteConfig.set(CHIAVE_MOTORE_PRIMA_VISTA, json.dumps(nuove), "Prima vista dei PC col motore antivirus non aggiornato")
    return dentro


def segnala(ora=None) -> dict:
    """Un alert per PC e controllo acceso; si chiude da solo quando il PC torna a posto. Un alert chiuso a mano
    non si riapre finché il problema resta (stessa regola del Registro identità)."""
    from security.models import SecurityAlert, SecurityEventRecord
    from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES
    from security.services.auto_resolution import resolve_alert
    from security.services.dedup import make_hash
    from security.services.rule_engine import _active_alert

    from . import soc_settings
    from .identita import FINE_EPISODIO, STATI_CHIUSI_A_MANO, _segna_fine_episodio

    ora = ora or timezone.now()
    accesi = {c: bool(soc_settings.value(k)) for c, (k, _, _) in ALERT_CONTROLLI.items()}
    source = _source()
    attesi = {}
    if any(accesi.values()):
        for codice, voci in controlli(ora).items():
            if accesi[codice]:
                for v in voci:
                    attesi[make_hash(source.pk, EVENT_TYPE, codice, v["chiave"])] = (codice, v)
    chiusi_a_mano = {a.dedup_hash for a in SecurityAlert.objects.filter(source=source, dedup_hash__in=list(attesi), status__in=STATI_CHIUSI_A_MANO)
                     .only("id", "dedup_hash", "decision_trace") if not (a.decision_trace or {}).get(FINE_EPISODIO)} if attesi else set()
    # Evento già fermato da una soppressione (appresa o manuale) nelle ultime 24 h: non se ne crea uno nuovo a ogni
    # giro orario, basta uno al giorno per tenere il conteggio dei colpi della regola.
    in_tolleranza = _motore_in_tolleranza(attesi, ora)
    # Dal 14/12/2026 «epdr_ko» è diviso: gli alert aperti per motore vecchio o PC muto si chiudono con questa nota.
    divisi = {v["chiave"] for d, (c, v) in attesi.items() if c in ("epdr_motore", "epdr_silente")}
    soppressi = set(SecurityEventRecord.objects.filter(
        source=source, event_type=EVENT_TYPE, suppressed=True, dedup_hash__in=list(attesi),
        occurred_at__gte=ora - timedelta(hours=24)).values_list("dedup_hash", flat=True)) if attesi else set()
    # PC già dentro un riepilogo aperto (o chiuso a mano finché il problema resta): niente alert singolo.
    riepiloghi = [a for a in SecurityAlert.objects.filter(source=source, event__event_type=EVENT_TYPE,
                                                          event__fingerprint__startswith="ondata|")
                  .select_related("event")
                  if a.status in ACTIVE_ALERT_STATUSES
                  or (a.status in STATI_CHIUSI_A_MANO and not (a.decision_trace or {}).get(FINE_EPISODIO))]
    coperti = {k for a in riepiloghi for k in (a.event.payload or {}).get("chiavi") or []}
    da_creare: dict[str, list] = {}
    for dedup, (codice, v) in attesi.items():
        if (dedup in chiusi_a_mano or dedup in soppressi or dedup in coperti or dedup in in_tolleranza
                or _active_alert(source, dedup)):
            continue
        da_creare.setdefault(codice, []).append((dedup, v))
    nuovi = 0
    for codice, voci in da_creare.items():
        _k, titolo, sev = ALERT_CONTROLLI[codice]
        if len(voci) >= ONDATA_MIN:
            pcs = sorted(v["pc"] for _d, v in voci)
            impronta = f"ondata|{codice}|{ora:%Y%m%d%H%M}"
            SecurityEventRecord.objects.create(
                source=source, event_type=EVENT_TYPE, severity=sev, occurred_at=ora, fingerprint=impronta,
                dedup_hash=make_hash(source.pk, EVENT_TYPE, impronta),
                payload={"controllo": codice, "titolo": f"{titolo}: {len(pcs)} PC insieme (riepilogo)", "pc_elenco": pcs,
                         "chiavi": [d for d, _v in voci], "dettaglio": f"Ondata di {len(pcs)} PC nello stesso controllo: "
                         + ", ".join(pcs[:50]) + (" …" if len(pcs) > 50 else ""), "alert_candidate": True})
            nuovi += 1
            continue
        for dedup, v in voci:
            SecurityEventRecord.objects.create(
                source=source, event_type=EVENT_TYPE, severity=sev, occurred_at=ora, fingerprint=dedup, dedup_hash=dedup,
                payload={"controllo": codice, "titolo": f"{titolo}: {v['pc']}", "pc": v["pc"], "dettaglio": v["dettaglio"],
                         "alert_candidate": True})
            nuovi += 1
    chiusi = 0
    for alert in SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__event_type=EVENT_TYPE).select_related("event"):
        chiavi = (alert.event.payload or {}).get("chiavi") if (alert.event.fingerprint or "").startswith("ondata|") else None
        if chiavi is not None:
            restano = [k for k in chiavi if k in attesi]
            if not restano:
                resolve_alert(alert, "Tutti i PC del riepilogo sono tornati a posto", rule_code=EVENT_TYPE)
                chiusi += 1
            else:
                _k, titolo, _sev = ALERT_CONTROLLI.get(alert.event.payload.get("controllo"), ("", alert.title, ""))
                nuovo = f"{titolo}: {len(restano)} di {len(chiavi)} PC ancora da sistemare (riepilogo)"[:255]
                if alert.title != nuovo:
                    alert.title = nuovo
                    alert.save(update_fields=["title", "updated_at"])
        elif alert.dedup_hash not in attesi:
            p = alert.event.payload or {}
            if p.get("controllo") == "epdr_ko" and any(make_hash(source.pk, EVENT_TYPE, "epdr_ko", k) == alert.dedup_hash
                                                       for k in divisi):
                motivo = ("Controllo diviso: la protezione è attiva; il PC ora è seguito da «motore antivirus non "
                          "aggiornato» o «PC acceso che non si collega a WatchGuard», con gravità media.")
            else:
                motivo = "Controllo del ciclo di vita del PC tornato a posto"
            resolve_alert(alert, motivo, rule_code=EVENT_TYPE)
            chiusi += 1
    for alert in SecurityAlert.objects.filter(source=source, status__in=STATI_CHIUSI_A_MANO, event__event_type=EVENT_TYPE).select_related("event"):
        if (alert.decision_trace or {}).get(FINE_EPISODIO):
            continue
        chiavi = (alert.event.payload or {}).get("chiavi") if (alert.event.fingerprint or "").startswith("ondata|") else None
        if (not any(k in attesi for k in chiavi)) if chiavi is not None else alert.dedup_hash not in attesi:
            _segna_fine_episodio(alert)
    if nuovi:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    return {"alert_nuovi": nuovi, "alert_chiusi": chiusi, "alert_attesi": len(attesi)}


def giro(ora=None) -> dict:
    """Parte della lettura oraria «PC sostituiti con lo stesso nome»: dismissioni e alert. Un errore non ferma l'altro."""
    esito = {}
    from .ciclo_vita_iso import aggiorna_persi, pulizia

    for nome, f in (("dismissioni", aggiorna_tutti), ("persi", aggiorna_persi), ("conservazione", pulizia), ("alert", segnala)):
        try:
            esito.update(f(ora))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Ciclo di vita PC: %s non aggiornati", nome)
            esito[f"errore_{nome}"] = str(exc)[:300]
    return esito
