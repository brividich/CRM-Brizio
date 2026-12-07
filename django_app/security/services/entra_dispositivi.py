"""Dispositivi di Microsoft Entra ID e chiavi di ripristino BitLocker salvate in Entra (lettura «entra_dispositivi»).

* ``/devices`` (permesso applicativo ``Device.Read.All``): abilitato, ultimo accesso, tipo di join. Serve alla
  checklist delle dismissioni (voce «Entra») e alla lista dei dispositivi vecchi da disabilitare.
* ``/informationProtection/bitlocker/recoveryKeys`` (``BitlockerKey.ReadBasic.All``): solo l'elenco delle chiavi
  (id, dispositivo, volume, data). Il contenuto della chiave non si chiede mai a Graph e non si salva.
  Serve a sapere se un PC cifrato ha la chiave al sicuro: col disco spostato su un'altra macchina (o con la
  scheda madre cambiata) Windows chiede la chiave di ripristino, e senza la copia in Entra i dati sono persi.

* ``/directory/deviceLocalCredentials`` (``DeviceLocalCredential.ReadBasic.All``): solo l'elenco dei PC con la
  password dell'amministratore locale salvata da Windows LAPS e la data dell'ultimo salvataggio, mai la password.

Le parti sono indipendenti: senza uno dei due permessi l'altra si legge lo stesso e il giro dice quale manca.
Una lettura parziale (troncata) non segna niente come sparito. Sola lettura.
"""
from __future__ import annotations

import logging

from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

PERMESSO_DISPOSITIVI = "Device.Read.All"
PERMESSO_CHIAVI = "BitlockerKey.ReadBasic.All"
URL_DISPOSITIVI = "https://graph.microsoft.com/v1.0/devices"
URL_CHIAVI = "https://graph.microsoft.com/v1.0/informationProtection/bitlocker/recoveryKeys"
PERMESSO_LAPS = "DeviceLocalCredential.ReadBasic.All"
URL_LAPS = "https://graph.microsoft.com/v1.0/directory/deviceLocalCredentials"
_SELECT_DISPOSITIVI = ("id,deviceId,displayName,accountEnabled,approximateLastSignInDateTime,trustType,"
                       "operatingSystem,operatingSystemVersion,registrationDateTime")
INATTIVO_GIORNI = 90


def _data(valore):
    d = parse_datetime(str(valore or "")) if valore else None
    return d if d and d.year > 2000 else None


def _id(valore) -> str:
    v = str(valore or "").strip().lower()[:64]
    return "" if not v.strip("0-") else v


def applica_dispositivi(dispositivi: list[dict], ora=None, *, completa: bool = True) -> dict:
    from security.models import DispositivoEntra

    ora = ora or timezone.now()
    esistenti = {d.device_id: d for d in DispositivoEntra.objects.all()}
    visti, nuovi = set(), 0
    for raw in dispositivi:
        device_id = _id(raw.get("deviceId"))
        if not device_id or device_id in visti:
            continue
        visti.add(device_id)
        d = esistenti.get(device_id) or DispositivoEntra(device_id=device_id)
        nuovi += int(d.pk is None)
        d.nome = str(raw.get("displayName") or "")[:200]
        d.abilitato = raw.get("accountEnabled") is not False
        d.ultimo_accesso = _data(raw.get("approximateLastSignInDateTime"))
        d.tipo_join = str(raw.get("trustType") or "")[:30]
        d.sistema = str(raw.get("operatingSystem") or "")[:60]
        d.versione_sistema = str(raw.get("operatingSystemVersion") or "")[:60]
        d.registrato_il = _data(raw.get("registrationDateTime"))
        d.visto_il, d.sparito_il = ora, None
        d.save()
    spariti = 0
    if completa and visti:
        spariti = DispositivoEntra.objects.filter(sparito_il__isnull=True).exclude(device_id__in=visti).update(sparito_il=ora)
    return {"dispositivi": len(visti), "nuovi": nuovi, "spariti": spariti}


def applica_chiavi(chiavi: list[dict], ora=None, *, completa: bool = True) -> dict:
    from security.models import ChiaveBitLocker

    ora = ora or timezone.now()
    esistenti = {c.chiave_id: c for c in ChiaveBitLocker.objects.all()}
    viste, nuove = set(), 0
    for raw in chiavi:
        chiave_id = str(raw.get("id") or "").strip()[:64]
        if not chiave_id or chiave_id in viste:
            continue
        viste.add(chiave_id)
        c = esistenti.get(chiave_id) or ChiaveBitLocker(chiave_id=chiave_id)
        nuove += int(c.pk is None)
        c.device_id = _id(raw.get("deviceId"))
        c.volume = str(raw.get("volumeType") or "")[:40]
        c.creata_il = _data(raw.get("createdDateTime"))
        c.visto_il, c.sparita_il = ora, None
        c.save()
    sparite = 0
    if completa:
        # Nessuna chiave letta da un elenco completo vuol dire davvero nessuna chiave: le vecchie sono sparite.
        sparite = ChiaveBitLocker.objects.filter(sparita_il__isnull=True).exclude(chiave_id__in=viste).update(sparita_il=ora)
    return {"chiavi": len(viste), "nuove": nuove, "sparite": sparite}


def applica_laps(credenziali: list[dict], ora=None, *, completa: bool = True) -> dict:
    from security.models import CredenzialeLaps

    ora = ora or timezone.now()
    esistenti = {c.device_id: c for c in CredenzialeLaps.objects.all()}
    visti, nuove = set(), 0
    for raw in credenziali:
        device_id = _id(raw.get("id"))
        if not device_id or device_id in visti:
            continue
        visti.add(device_id)
        c = esistenti.get(device_id) or CredenzialeLaps(device_id=device_id)
        nuove += int(c.pk is None)
        c.nome = str(raw.get("deviceName") or "")[:200]
        c.ultimo_backup = _data(raw.get("lastBackupDateTime"))
        c.visto_il, c.sparita_il = ora, None
        c.save()
    sparite = 0
    if completa:
        sparite = CredenzialeLaps.objects.filter(sparita_il__isnull=True).exclude(device_id__in=visti).update(sparita_il=ora)
    return {"pc_con_laps": len(visti), "nuovi": nuove, "spariti": sparite}


def _parte(url: str, permesso: str, params: dict | None, applica, ora) -> dict:
    from core import m365_graph

    try:
        elenco = m365_graph.get_all(url, permesso=permesso, params=params)
    except m365_graph.GraphError as exc:
        out = {"errore": str(exc)[:500]}
        if exc.status == 403:
            out["da_autorizzare"] = permesso
        return out
    troncata = m365_graph.troncata(elenco)
    out = applica(list(elenco), ora, completa=not troncata)
    if troncata:
        out["saltato_sparite"] = "lettura troncata: niente segnato come sparito"
    return out


def run(**_kwargs) -> dict:
    """Funzione della lettura ``entra_dispositivi`` (``services.letture``)."""
    from core import m365_graph

    if not m365_graph.configurato():
        return {"skipped": "Microsoft Graph non configurato"}
    ora = timezone.now()
    return {
        "dispositivi": _parte(URL_DISPOSITIVI, PERMESSO_DISPOSITIVI, {"$select": _SELECT_DISPOSITIVI, "$top": "999"},
                              applica_dispositivi, ora),
        "chiavi_bitlocker": _parte(URL_CHIAVI, PERMESSO_CHIAVI, None, applica_chiavi, ora),
        "laps": _parte(URL_LAPS, PERMESSO_LAPS, None, applica_laps, ora),
    }


def stato_permessi() -> dict:
    """{"dispositivi": True/False/None, "chiavi": …}: letti almeno una volta, rifiutati (da autorizzare) o mai provati."""
    from security.models import ChiaveBitLocker, CredenzialeLaps, DispositivoEntra, SecurityLetturaLog

    ultimo = SecurityLetturaLog.objects.filter(codice="entra_dispositivi", finita_il__isnull=False).order_by("-avviata_il").first()
    r = (ultimo.riepilogo or {}) if ultimo else {}
    out = {}
    for chiave, parte, modello in (("dispositivi", "dispositivi", DispositivoEntra), ("chiavi", "chiavi_bitlocker", ChiaveBitLocker),
                                   ("laps", "laps", CredenzialeLaps)):
        esito = r.get(parte) if isinstance(r.get(parte), dict) else {}
        if esito.get("da_autorizzare"):
            out[chiave] = False
        elif modello.objects.exists() or (ultimo is not None and esito and not esito.get("errore")):
            out[chiave] = True
        else:
            out[chiave] = None
    out["permesso_dispositivi"], out["permesso_chiavi"], out["permesso_laps"] = PERMESSO_DISPOSITIVI, PERMESSO_CHIAVI, PERMESSO_LAPS
    return out


def chiavi_lette() -> bool:
    """Vero se l'elenco delle chiavi è stato letto almeno una volta (altrimenti «senza chiave» non vuol dire niente)."""
    return stato_permessi()["chiavi"] is True


def dispositivi_letti() -> bool:
    return stato_permessi()["dispositivi"] is True


def device_con_chiave_sistema() -> set[str]:
    """ID Entra dei dispositivi con una chiave del volume di sistema salvata in Entra."""
    from security.models import ChiaveBitLocker

    return set(ChiaveBitLocker.objects.filter(sparita_il__isnull=True, volume=ChiaveBitLocker.VOLUME_SISTEMA)
               .exclude(device_id="").values_list("device_id", flat=True))


def device_con_laps():
    """ID Entra dei PC con la password LAPS salvata; None se LAPS non risulta in uso (elenco mai letto o vuoto):
    senza nessun PC con LAPS il controllo non ha senso e non segnala niente."""
    from security.models import CredenzialeLaps

    if stato_permessi()["laps"] is not True:
        return None
    ids = set(CredenzialeLaps.objects.filter(sparita_il__isnull=True).values_list("device_id", flat=True))
    return ids or None
