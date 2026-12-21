"""Salute delle letture, oltre a «riuscita / non riuscita» (Impostazioni › Letture automatiche).

Tre controlli, nati da problemi veri (dicembre 2026):

- **legge troppo poco**: una lettura riesce ma porta molto meno del solito (Defender 64 PC → 10, AD 132 account → 0).
  Per ogni lettura uno o due numeri del riepilogo (``METRICHE``) confrontati con la mediana degli ultimi
  ``GIRI_CONFRONTO`` giri riusciti: sotto ``salute.poco.percento`` per cento è «ha letto poco». Più il confronto
  Veeam diretto / mail dei report: la lettura di Veeam riusciva ma vedeva 4 sessioni in due settimane contro ~200
  backup arrivati per mail.
- **cosa fare** quando un errore ha una causa nota (``consiglio``): password dell'account di servizio cambiata
  (LDAP 52e), server DHCP o DNS spostato, Veeam fermo, permessi mancanti, NVD senza chiave.
- **account usati dal portale** (``account_portale``): la password che scade o l'account disattivato fermano le
  letture (il 14/12 il cambio di una password personale ha fermato il Registro AD). Dalla fotografia del Registro
  accessi: data dell'ultimo cambio, «non scade mai», durata massima del dominio letta da AD.

Gli avvisi su Telegram partono una volta per problema (e uno quando torna a posto), come per le letture ferme.
"""
from __future__ import annotations

import logging
import re
from datetime import timedelta
from statistics import median

from django.utils import timezone

logger = logging.getLogger(__name__)

GIRI_CONFRONTO = 10
MINIMO_SOLITO = 10  # sotto questa mediana il confronto non dice niente (2 caselle, 4 repository)
CHIAVE_POCO = "soc.letture.avviso_poco"
CHIAVE_ACCOUNT = "soc.letture.avviso_account"
CHIAVE_ESITI = "soc.cve.avviso_esiti_fermi"
CHIAVE_DURATA_PASSWORD = "registro.ad.password_giorni"

# codice lettura → [(cosa si conta, percorso nel riepilogo)]; «*» somma tutte le voci a quel livello.
METRICHE = {
    "defender_software": [("PC", "pc"), ("programmi letti", "righe")],
    "defender_vuln": [("PC", "pc"), ("vulnerabilità lette", "righe")],
    "watchguard": [("PC", "dispositivi.pc"), ("programmi letti", "software.righe")],
    "registro_ad": [("account", "account"), ("computer", "computer.computer")],
    "rete_windows": [("indirizzi DHCP", "dhcp.*.indirizzi"), ("indirizzi DNS", "dns.indirizzi")],
    "entra_dispositivi": [("dispositivi", "dispositivi.dispositivi")],
    "intune": [("dispositivi", "letti")],
    "persone_m365": [("account", "account.account")],
    "identita": [("account M365", "m365.letti"), ("account AD", "ad.letti")],
    "m365_licenze": [("abbonamenti", "abbonamenti")],
    "sostituzioni_pc": [("PC controllati", "pc_controllati")],
    "tabella_mac": [("MAC", "mac")],
}


# --- Legge troppo poco --------------------------------------------------------------------------

def valore(riepilogo, percorso: str):
    """Il numero al ``percorso`` («a.b», «a.*.c» somma), None se manca."""
    nodi = [riepilogo or {}]
    for parte in percorso.split("."):
        prossimi = []
        for nodo in nodi:
            if not isinstance(nodo, dict):
                continue
            if parte == "*":
                prossimi.extend(v for v in nodo.values() if isinstance(v, dict))
            elif parte in nodo:
                prossimi.append(nodo[parte])
        nodi = prossimi
    numeri = [n for n in nodi if isinstance(n, (int, float)) and not isinstance(n, bool)]
    return sum(numeri) if numeri else None


def _riusciti(codice: str, prima_di=None, quanti=GIRI_CONFRONTO + 1):
    from security.models import SecurityLetturaLog

    qs = SecurityLetturaLog.objects.filter(codice=codice, stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE))
    if prima_di is not None:
        qs = qs.filter(pk__lt=prima_di)
    return list(qs.order_by("-pk")[:quanti])


def poco(codice: str, log=None) -> list[dict]:
    """I numeri dell'ultimo giro riuscito (o di ``log``) molto sotto il solito: [{etichetta, valore, solito}]."""
    from security.services import soc_settings

    if codice not in METRICHE or not soc_settings.value("salute.poco.attivo"):
        return []
    if log is None:
        ultimi = _riusciti(codice, quanti=1)
        if not ultimi:
            return []
        log = ultimi[0]
    precedenti = _riusciti(codice, prima_di=log.pk, quanti=GIRI_CONFRONTO)
    soglia = int(soc_settings.value("salute.poco.percento") or 50) / 100
    out = []
    for etichetta, percorso in METRICHE[codice]:
        adesso = valore(log.riepilogo, percorso)
        storia = [v for v in (valore(p.riepilogo, percorso) for p in precedenti) if v is not None]
        if adesso is None or len(storia) < 3:
            continue
        solito = median(storia)
        if solito >= MINIMO_SOLITO and adesso < solito * soglia:
            out.append({"etichetta": etichetta, "valore": int(adesso), "solito": int(solito)})
    return out


def veeam_confronto(giorni: int = 7) -> dict | None:
    """Backup visti dalla lettura diretta di Veeam e arrivati per mail negli ultimi ``giorni``; un dict se la
    lettura diretta ne vede molto meno (meno di un quarto), None se è tutto in linea o non si può dire."""
    from security.models import BackupJobRecord, SecurityLetturaLog
    from security.services import veeam_api

    dal = timezone.now() - timedelta(days=giorni)
    giri = SecurityLetturaLog.objects.filter(codice="veeam", stato__in=(SecurityLetturaLog.OK, SecurityLetturaLog.PARZIALE),
                                             avviata_il__gte=dal)
    if not giri.exists():
        return None
    try:
        fonte = veeam_api.veeam_source()
    except Exception:  # noqa: BLE001
        return None
    # Solo i report di Veeam: nella stessa casella arrivano anche quelli di Synology (16/12: 92 su 92).
    da_mail = sum(1 for p in BackupJobRecord.objects.filter(started_at__gte=dal).exclude(source=fonte)
                  .values_list("payload", flat=True) if (p or {}).get("vendor") == "veeam")
    # Sessioni lette: i giri si sovrappongono di 48 ore, quindi la somma è un tetto (mai meno del vero).
    diretti = sum(int((g.riepilogo or {}).get("sessioni_lette") or 0) for g in giri)
    if da_mail < 20 or diretti * 4 >= da_mail:
        return None
    return {"diretti": diretti, "da_mail": da_mail, "giorni": giorni}


# --- Cosa fare ----------------------------------------------------------------------------------

_LDAP = {
    "52e": "nome o password dell'account di servizio non accettati da AD: se la password è cambiata, aggiornala in "
           "Amministrazione › LDAP (/admin-portale/ldap/), poi riavvia l'app pool del portale e il qcluster",
    "775": "l'account di servizio è bloccato in AD (troppi tentativi con una password sbagliata): sbloccalo e controlla "
           "la password salvata in /admin-portale/ldap/",
    "532": "la password dell'account di servizio è scaduta: cambiala in AD (meglio con «La password non scade mai») e "
           "aggiornala in /admin-portale/ldap/",
    "533": "l'account di servizio è disattivato in AD: riattivalo",
    "701": "l'account di servizio è scaduto in AD (data di scadenza dell'account): togli la scadenza",
    "773": "AD chiede di cambiare la password dell'account di servizio al prossimo accesso: togli la spunta e rimetti "
           "la password in /admin-portale/ldap/",
    "525": "l'account di servizio non esiste in AD: controlla il nome in /admin-portale/ldap/",
}


def consiglio(codice: str, messaggio: str = "", riepilogo=None) -> str:
    """Cosa fare per un errore noto della lettura; '' se non c'è niente di utile da aggiungere."""
    testo = f"{messaggio or ''} {riepilogo or ''}"
    basso = testo.lower()
    m = re.search(r"data ([0-9a-f]{3}),", basso)
    if m and ("ldap" in basso or "invalidcredentials" in basso):
        testo_ldap = _LDAP.get(m.group(1), "")
        return testo_ldap[:1].upper() + testo_ldap[1:]
    m = re.search(r"versione del server dhcp ([\w.-]+)", basso)
    if m:
        return (f"{m.group(1).upper().rstrip('.')} non risponde come server DHCP: scrivi il server giusto in Asset › Indirizzi IP › "
                "«Server DHCP e DNS» (il DHCP può essere stato spostato su un altro server).")
    if "1753" in basso or "enumerare le zone" in basso or "informazioni sulla zona" in basso:
        m = re.search(r"dns ([\w.-]+):", basso)
        server = m.group(1).upper().rstrip(".") if m else "Il server DNS"
        return (f"{server} non ha la zona o non accetta la gestione remota del DNS: in Asset › Indirizzi IP › «Server DHCP e "
                "DNS» scrivi un domain controller che ha la zona (lo dice «Get-DnsServerZone -ComputerName <server>»).")
    if "accesso negato" in basso and ("dhcp" in basso or "dns" in basso):
        return ("Aggiungi l'utente con cui gira il qcluster al gruppo «DHCP Users» del server DHCP, poi riavvia il qcluster.")
    if codice == "veeam" and ("connecttimeout" in basso or "non raggiungibile" in basso):
        return ("Sul server Veeam controlla che il servizio «Veeam Backup Server RESTful API Service» sia avviato e che la porta "
                "9419 sia aperta verso il server del portale (Test-NetConnection <server> -Port 9419); poi Impostazioni › "
                "Credenziali API Veeam › «Prova la connessione».")
    if codice == "veeam" and ("401" in basso or "credenziali" in basso):
        return "Utente o password di Veeam non accettati: correggili in Impostazioni › Credenziali API Veeam."
    if "403" in basso and codice.startswith("defender"):
        return ("All'app del portale in Microsoft Entra mancano i permessi dell'API WindowsDefenderATP (Vulnerability.Read.All, "
                "Machine.Read.All, Software.Read.All) con il consenso amministratore: vedi la guida «Defender».")
    if codice == "cve" and "budget di tempo" in basso:
        from security.services.cve_feeds import nvd_api_key

        if not nvd_api_key():
            return ("Senza chiave NVD il portale scarica circa 15 CVE l'ora: chiedi la chiave gratuita su nvd.nist.gov "
                    "(Request an API Key) e incollala in Vulnerabilità › Software e CPE › «API key NVD» (10 volte più veloce).")
        return ""
    if "ollama" in basso and "timeout" in basso:
        return "L'AI locale non ha risposto in tempo: controlla che il servizio Ollama sia avviato e non sia occupato."
    if "invalidlogin" in basso or "password non accettati" in basso:
        return "Correggi utente e password nella scheda dell'apparato (Asset › scheda › Credenziali di lettura)."
    return ""


# --- Account usati dal portale ------------------------------------------------------------------

def _sam(nome: str) -> str:
    nome = (nome or "").strip()
    return (nome.split("\\")[-1].split("@")[0]).lower()


def nomi_account() -> list[tuple[str, str]]:
    """[(sam, a cosa serve)] degli account di dominio con cui il portale legge: servizio LDAP, utente Veeam,
    utente del processo che fa le letture (qcluster) e quelli aggiunti nelle impostazioni."""
    import getpass

    from django.conf import settings

    from security.services import soc_settings

    out: dict[str, str] = {}
    if getattr(settings, "LDAP_SERVICE_USER", ""):
        out[_sam(settings.LDAP_SERVICE_USER)] = "lettura di Active Directory (LDAP)"
    try:
        from security.services.veeam_api import credenziali

        utente = credenziali().get("username") or ""
        if "\\" in utente or "@" in utente:
            out.setdefault(_sam(utente), "lettura di Veeam")
    except Exception:  # noqa: BLE001
        pass
    try:
        processo = _sam(getpass.getuser())
        if processo and processo not in ("system", "local service", "network service"):
            out.setdefault(processo, "utente che fa girare le letture")
    except Exception:  # noqa: BLE001
        pass
    for nome in re.split(r"[,;\s]+", str(soc_settings.value("salute.account.altri") or "")):
        if nome.strip():
            out.setdefault(_sam(nome), "aggiunto nelle impostazioni")
    return sorted(out.items())


def durata_password_giorni() -> int | None:
    from core.models import SiteConfig

    testo = SiteConfig.get(CHIAVE_DURATA_PASSWORD, "")
    return int(testo) if str(testo).isdigit() and int(testo) > 0 else None


def account_portale(oggi=None) -> list[dict]:
    """Per ogni account usato dal portale: stato («ok», «in_scadenza», «scaduta», «disattivato», «non_trovato»)."""
    from registro_log.models import AccountAD

    from security.services import soc_settings

    oggi = oggi or timezone.localdate()
    giorni_avviso = int(soc_settings.value("salute.account.giorni") or 15)
    durata = durata_password_giorni()
    righe = []
    for sam, uso in nomi_account():
        a = AccountAD.objects.filter(sam__iexact=sam, sparito_il__isnull=True).first()
        r = {"sam": sam, "uso": uso, "stato": "ok", "scade_il": None, "testo": ""}
        if a is None:
            r.update(stato="non_trovato", testo="non trovato nel Registro accessi (letture AD ferme o account locale)")
        elif not a.abilitato:
            r.update(stato="disattivato", testo="account disattivato in AD")
        elif a.password_non_scade:
            r["testo"] = "la password non scade"
        elif durata and a.password_cambiata_il:
            scade = timezone.localtime(a.password_cambiata_il).date() + timedelta(days=durata)
            r["scade_il"] = scade
            mancano = (scade - oggi).days
            if mancano < 0:
                r.update(stato="scaduta", testo=f"password scaduta il {scade:%d/%m/%Y}")
            elif mancano <= giorni_avviso:
                r.update(stato="in_scadenza", testo=f"la password scade il {scade:%d/%m/%Y} (tra {mancano} giorni)")
            else:
                r["testo"] = f"la password scade il {scade:%d/%m/%Y}"
        else:
            r["testo"] = "scadenza non nota (durata delle password del dominio non ancora letta)"
        righe.append(r)
    return righe


# --- Avvisi -------------------------------------------------------------------------------------

def _stato_avvisi(chiave: str) -> dict:
    import json

    from core.models import SiteConfig

    try:
        return json.loads(SiteConfig.get(chiave, "") or "{}")
    except ValueError:
        return {}


def _salva_avvisi(chiave: str, stato: dict) -> None:
    import json

    from core.models import SiteConfig

    SiteConfig.set(chiave, json.dumps(stato), "Avvisi Telegram già mandati (salute delle letture)")


def controlla(codice: str, log) -> str:
    """Dopo un giro riuscito: avviso «ha letto poco» (una volta) e «tornata normale»; per il Registro AD anche
    gli account del portale. Ritorna cosa ha mandato ('' se niente)."""
    from security.services import soc_settings
    from security.services.letture import PER_CODICE, _telegram

    if not soc_settings.value("letture.avviso.telegram"):
        return ""
    mandato = ""
    stato = _stato_avvisi(CHIAVE_POCO)
    bassi = poco(codice, log)
    if codice == "veeam":
        v = veeam_confronto()
        if v:
            bassi.append({"etichetta": f"backup in {v['giorni']} giorni (contro {v['da_mail']} arrivati per mail)",
                          "valore": v["diretti"], "solito": v["da_mail"]})
    nome = PER_CODICE[codice].nome if codice in PER_CODICE else codice
    if bassi and codice not in stato:
        dettagli = "; ".join(f"{b['valore']} {b['etichetta']} invece dei soliti {b['solito']}" for b in bassi)
        _telegram(f"SOC · ⚠️ lettura «{nome}» riuscita ma con molti meno dati del solito: {dettagli}.\n"
                  "Dettagli: Security Center › Impostazioni › Letture automatiche.")
        stato[codice] = log.pk
        mandato = "poco"
    elif not bassi and codice in stato:
        _telegram(f"SOC · ✅ lettura «{nome}» di nuovo con i dati di sempre.")
        stato.pop(codice)
        mandato = "normale"
    if mandato:
        _salva_avvisi(CHIAVE_POCO, stato)
    if codice == "registro_ad":
        avvisa_account()
    if codice == "cve":
        avvisa_esiti_fermi()
    return mandato


def avvisa_esiti_fermi() -> str:
    """Telegram quando il ricalcolo degli impatti CVE resta indietro di oltre un giorno (una volta) e quando riprende.

    Le letture possono essere tutte riuscite e gli esiti fermi lo stesso: il ricalcolo è un lavoro a parte.
    """
    from security.services.cve_impact import esiti_fermi
    from security.services.letture import _telegram

    quante, prima = esiti_fermi()
    stato = _stato_avvisi(CHIAVE_ESITI)
    if quante and not stato:
        _telegram(f"SOC · ⚠️ impatti CVE fermi: {quante} CVE hanno esiti calcolati da più di un giorno "
                  f"(la più vecchia dal {timezone.localtime(prima):%d/%m/%Y %H:%M}), anche se l'inventario è aggiornato.\n"
                  "Controlla il servizio dei lavori in background, poi «Ricalcola impatti» nella configurazione CVE.")
        _salva_avvisi(CHIAVE_ESITI, {"da": prima.isoformat()})
        return "fermi"
    if not quante and stato:
        _telegram("SOC · ✅ impatti CVE di nuovo aggiornati.")
        _salva_avvisi(CHIAVE_ESITI, {})
        return "ripresi"
    return ""


def avvisa_account() -> list[str]:
    """Un avviso per account (password in scadenza, scaduta, account disattivato), una volta per stato e data."""
    from security.services.letture import _telegram

    stato = _stato_avvisi(CHIAVE_ACCOUNT)
    mandati = []
    for r in account_portale():
        if r["stato"] in ("ok", "non_trovato"):
            stato.pop(r["sam"], None)
            continue
        firma = f"{r['stato']}:{r['scade_il'] or ''}"
        if stato.get(r["sam"]) == firma:
            continue
        _telegram(f"SOC · ⚠️ account {r['sam']} ({r['uso']}): {r['testo']}.\n"
                  "Se l'account si ferma, le letture del portale non riescono più.")
        stato[r["sam"]] = firma
        mandati.append(r["sam"])
    _salva_avvisi(CHIAVE_ACCOUNT, stato)
    return mandati


def riepilogo() -> dict:
    """Per la pagina: letture che hanno letto poco, confronto Veeam, account del portale con problemi."""
    from security.services.letture import LETTURE

    bassi = {}
    for l in LETTURE:
        trovati = poco(l.codice)
        if trovati:
            bassi[l.codice] = trovati
    v = veeam_confronto()
    try:
        account = account_portale()
    except Exception:  # noqa: BLE001 - senza Registro accessi la pagina resta su
        logger.exception("Account del portale non controllati")
        account = []
    return {"poco": bassi, "veeam": v, "account": account,
            "account_problemi": [a for a in account if a["stato"] in ("in_scadenza", "scaduta", "disattivato")]}
