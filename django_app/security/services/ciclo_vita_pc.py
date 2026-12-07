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
}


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


_DA_LEGGERE = object()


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


def dotazione(r: dict, chiavi=_DA_LEGGERE) -> list[dict]:
    """Controlli di dotazione minima su una riga di ``pc_copertura.righe``: ok True/False, None = non si sa.
    ``chiavi``: risultato di ``chiavi_bitlocker()``, da passare quando si controllano molti PC."""
    d, asset = r.get("intune"), r.get("asset")
    voci = []
    if d is None:
        voci.append(_voce("cifrato", "Disco cifrato (BitLocker)", None, "non gestito da Intune: non si sa"))
    else:
        voci.append(_voce("cifrato", "Disco cifrato (BitLocker)", d.cifrato if d.cifrato is not None else None,
                          {True: "", False: "Intune lo vede non cifrato", None: "Intune non lo dice"}[d.cifrato]))
        v = voce_chiave(d, chiavi_bitlocker() if chiavi is _DA_LEGGERE else chiavi)
        if v is not None:
            voci.append(v)
    voci.append(_voce("epdr", "Antivirus WatchGuard EPDR", bool(r.get("watchguard")),
                      "" if r.get("watchguard") else "WatchGuard non lo vede"))
    if d is None:
        voci.append(_voce("intune", "Gestito e conforme in Intune", False, "non gestito da Intune"))
    else:
        conforme = str(d.conformita or "").lower()
        voci.append(_voce("intune", "Gestito e conforme in Intune", True if conforme == "compliant" else (False if conforme == "noncompliant" else None),
                          {"compliant": "", "noncompliant": "non conforme"}.get(conforme, f"conformità «{d.conformita or 'non indicata'}»")))
    s = r.get("sistema")
    if s:
        voci.append(_voce("sistema", "Windows supportato", not s["fuori"],
                          f"{s['nome']} fuori supporto" if s["fuori"] else s["nome"]))
    else:
        voci.append(_voce("sistema", "Windows supportato", None, "versione non nota"))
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
    return out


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
        d.stato, d.raee_formulario, d.smaltito_il = D.SMALTITO, formulario, _data(valori.get("data"))
        msg = f"Smaltimento RAEE registrato (formulario {formulario})."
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


ALLEGATO_ESTENSIONI = {".pdf", ".png", ".jpg", ".jpeg"}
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
                      ["name", "distinguishedName", "userAccountControl", "operatingSystem", "lastLogonTimestamp", "whenCreated"])
    finally:
        try:
            conn.unbind()
        except Exception:  # noqa: BLE001
            pass


def applica_computer_ad(computer: list[dict], ora=None) -> dict:
    """Fotografia degli account computer. Lettura incompleta = errore prima di arrivare qui (``_cerca``)."""
    from registro_log.ad import UAC_DISABILITATO, _valore, data_ad
    from security.models import ComputerAD

    ora = ora or timezone.now()
    esistenti = {c.nome: c for c in ComputerAD.objects.all()}
    visti, nuovi = set(), 0
    for x in computer:
        display = str(_valore(x.get("name")) or "").strip()
        nome = norm(display)
        if not nome:
            continue
        visti.add(nome)
        c = esistenti.get(nome) or ComputerAD(nome=nome[:120])
        nuovi += int(c.pk is None)
        c.nome_display = display[:120]
        c.dn = str(_valore(x.get("distinguishedName")) or "")[:500]
        c.abilitato = not (int(_valore(x.get("userAccountControl")) or 0) & UAC_DISABILITATO)
        c.sistema = str(_valore(x.get("operatingSystem")) or "")[:120]
        c.ultimo_accesso = data_ad(x.get("lastLogonTimestamp"))
        c.creato_ad_il = data_ad(x.get("whenCreated"))
        c.visto_il, c.sparito_il = ora, None
        c.save()
    spariti = ComputerAD.objects.filter(sparito_il__isnull=True).exclude(nome__in=visti).update(sparito_il=ora) if visti else 0
    return {"computer": len(visti), "nuovi": nuovi, "spariti": spariti}


def sincronizza_computer_ad() -> dict:
    from registro_log.ad import configurato

    if not configurato():
        return {"skipped": "LDAP non configurato"}
    return applica_computer_ad(leggi_computer_ad())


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
    chiavi = chiavi_bitlocker()
    destini = list(DestinoPc.objects.filter(chiuso_il__isnull=True).select_related("asset", "sostituzione")
                   .prefetch_related("allegati"))
    for d in destini:
        d.mancano = mancanti(d, entra_letto=out["entra"]["dispositivi"] is True)
        d.voci = [{"codice": k, "etichetta": e, **((d.checklist or {}).get(k) or {})} for k, e in DestinoPc.CHECKLIST]
    out["destini"] = destini
    out["destini_chiusi"] = list(DestinoPc.objects.filter(chiuso_il__isnull=False).select_related("asset")
                                 .prefetch_related("allegati").order_by("-chiuso_il")[:20])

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
        ko = [v for v in dotazione(r, chiavi) if v["ok"] is False]
        if ko:
            dot.append({"r": r, "ko": ko})
    out["dotazione"] = dot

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
    for d in DestinoPc.objects.select_related("asset").prefetch_related("allegati"):
        quando = timezone.localtime(d.creato_il).date()
        dati = (f"{d.get_metodo_display()} il {d.cancellato_il:%d/%m/%Y} ({d.cancellato_da})" if d.cancellato_il
                else ("non serve" if ((d.checklist or {}).get("dati") or {}).get("non_serve") else "da fare"))
        allegati = list(d.allegati.all())
        if allegati:
            dati += " · allegati: " + "; ".join(f"{a.get_tipo_display()} (SHA-256 {a.sha256})" for a in allegati)
        raee = f"{d.raee_formulario} del {d.smaltito_il:%d/%m/%Y}" if d.smaltito_il else ""
        righe.append([quando, "Dismissione", d.descrizione, f"#{d.asset.asset_tag}" if d.asset else "—",
                      (d.asset.serial_number or "—") if d.asset else "—", d.get_stato_display(), dati, raee, d.creato_da,
                      "Chiusa il " + timezone.localtime(d.chiuso_il).strftime("%d/%m/%Y") if d.chiuso_il else "Aperta"])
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
    chiavi = chiavi_bitlocker()
    for r in pc_copertura.righe(proposte=False):
        d = r["intune"]
        client = d is not None or (r["asset"] is not None and r["asset"].asset_type in tipi)
        if not client:
            continue
        if d is not None and not r["watchguard"]:
            out["senza_epdr"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Gestito da Intune ma WatchGuard EPDR non lo vede."})
        if d is not None and d.cifrato is False:
            out["non_cifrato"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": "Intune segnala il disco non cifrato (BitLocker)."})
        v = voce_chiave(d, chiavi)
        if v is not None and v["ok"] is False:
            out["senza_chiave"].append({"chiave": r["key"], "pc": r["nome"],
                                        "dettaglio": "Intune lo vede cifrato ma in Entra non c'è la chiave di ripristino del disco di sistema."})
        if r.get("sistema") and r["sistema"]["fuori"]:
            out["sistema_fuori"].append({"chiave": r["key"], "pc": r["nome"], "dettaglio": f"{r['sistema']['nome']} non riceve più aggiornamenti."})
    giorni = int(soc_settings.value("ciclo_vita.dismissione_giorni") or 30)
    for d in DestinoPc.objects.filter(chiuso_il__isnull=True, creato_il__lt=ora - timedelta(days=giorni)):
        out["dismissione_ferma"].append({"chiave": f"destino{d.pk}", "pc": d.descrizione,
                                         "dettaglio": f"Aperta dal {timezone.localtime(d.creato_il):%d/%m/%Y}: manca {', '.join(mancanti(d)).lower()}."})
    return out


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
    nuovi = 0
    for dedup, (codice, v) in attesi.items():
        if dedup in chiusi_a_mano or _active_alert(source, dedup):
            continue
        _k, titolo, sev = ALERT_CONTROLLI[codice]
        SecurityEventRecord.objects.create(
            source=source, event_type=EVENT_TYPE, severity=sev, occurred_at=ora, fingerprint=dedup, dedup_hash=dedup,
            payload={"controllo": codice, "titolo": f"{titolo}: {v['pc']}", "pc": v["pc"], "dettaglio": v["dettaglio"],
                     "alert_candidate": True})
        nuovi += 1
    chiusi = 0
    for alert in SecurityAlert.objects.filter(source=source, status__in=ACTIVE_ALERT_STATUSES, event__event_type=EVENT_TYPE):
        if alert.dedup_hash not in attesi:
            resolve_alert(alert, "Controllo del ciclo di vita del PC tornato a posto", rule_code=EVENT_TYPE)
            chiusi += 1
    for alert in SecurityAlert.objects.filter(source=source, status__in=STATI_CHIUSI_A_MANO, event__event_type=EVENT_TYPE).only("id", "dedup_hash", "decision_trace"):
        if alert.dedup_hash not in attesi and not (alert.decision_trace or {}).get(FINE_EPISODIO):
            _segna_fine_episodio(alert)
    if nuovi:
        from security.services.rule_engine import evaluate_security_rules

        evaluate_security_rules()
    return {"alert_nuovi": nuovi, "alert_chiusi": chiusi, "alert_attesi": len(attesi)}


def giro(ora=None) -> dict:
    """Parte della lettura oraria «PC sostituiti con lo stesso nome»: dismissioni e alert. Un errore non ferma l'altro."""
    esito = {}
    for nome, f in (("dismissioni", aggiorna_tutti), ("alert", segnala)):
        try:
            esito.update(f(ora))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Ciclo di vita PC: %s non aggiornati", nome)
            esito[f"errore_{nome}"] = str(exc)[:300]
    return esito
