"""«Le letture funzionano?»: oltre a «risponde sì/no», i guasti silenziosi delle fonti del Registro accessi.

Per ogni fonte attiva, solo numeri:

- **calo**: righe delle ultime ``ORE_CONFRONTO`` ore contro le stesse ore di 7 giorni prima. Sotto il ``CALO`` (20%)
  di una base di almeno ``BASE_MINIMA`` righe la fonte è «In calo»: un DC che smette di mandare gli accessi ma manda
  ancora altro risponde, ma porta molte meno righe. I conteggi orari si salvano dal ciclo (:func:`registra_ora`) in
  ``SiteConfig`` (``CHIAVE_ORARIE``), 8 giorni;
- **ritardo**: minuti dall'ultima lettura riuscita di un server Windows (il raccoglitore lo rilegge ogni minuto):
  oltre ``MINUTI_RITARDO`` è in ritardo; «arretrato» se le ultime letture dicono «ancora righe da leggere»;
- **copertura del registro Security**: misurata dal raccoglitore ogni ``ORE_MISURA_COPERTURA`` ore
  (:func:`misura_copertura`). Un registro pieno che copre meno di ``ORE_COPERTURA_MINIMA`` ore si sovrascrive presto:
  se il raccoglitore resta fermo un fine settimana gli eventi si perdono. Si consiglia la dimensione per 7 giorni.

Con il raccoglitore fermo calo e ritardo non si segnalano: c'è già l'interruzione «Raccoglitore fermo».
Le fonti da sistemare diventano promemoria di Conformità (``promemoria.calcola``) e righe di Impostazioni › Salute dei dati.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)

CHIAVE_ORARIE = "registro_log.letture.orarie"
CHIAVE_COPERTURA = "registro_log.copertura.{pk}"
GIORNI_TENUTI = 8
ORE_CONFRONTO = 2
BASE_MINIMA = 100
CALO = 0.2
MINUTI_RITARDO = 15
LETTURE_ARRETRATO = 3
ORE_COPERTURA_MINIMA = 72
ORE_COPERTURA_CONSIGLIATA = 168
ORE_MISURA_COPERTURA = 6
MB_MASSIMI = 4096  # oltre, Windows non va: meglio l'inoltro (WEF) o letture più frequenti
CANALE_COPERTURA = "Security"


def _ora_chiave(dt) -> str:
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H")


def leggi_orarie() -> dict:
    from core.models import SiteConfig

    try:
        dati = json.loads(SiteConfig.get(CHIAVE_ORARIE, "") or "{}")
    except (TypeError, ValueError):
        dati = {}
    dati.setdefault("ultimo", {})
    dati.setdefault("ore", {})
    return dati


def registra_ora(ora=None) -> dict | None:
    """Una volta per ora: righe portate da ogni fonte dall'ultima foto (da ``righe_oggi``), nell'ora appena finita."""
    from core.models import SiteConfig

    from .models import FonteLog

    ora = ora or timezone.now()
    dati = leggi_orarie()
    chiave = _ora_chiave(ora - timedelta(hours=1))
    if dati.get("fatta") == chiave:
        return None
    oggi = timezone.localdate(ora).isoformat()
    ore = dati["ore"].setdefault(chiave, {})
    for f in FonteLog.objects.filter(attiva=True).only("pk", "righe_oggi", "giorno_conteggio"):
        giorno = f.giorno_conteggio.isoformat() if f.giorno_conteggio else ""
        attuali = f.righe_oggi if giorno == oggi else 0
        prima = dati["ultimo"].get(str(f.pk))
        if prima and prima[0] == oggi and attuali >= prima[1]:
            delta = attuali - prima[1]
        elif prima:
            delta = attuali  # giorno nuovo: le righe di oggi (quelle di ieri sera dopo l'ultima foto si perdono)
        else:
            delta = None  # prima foto: nessun confronto
        if delta is not None:
            ore[str(f.pk)] = delta
        dati["ultimo"][str(f.pk)] = [oggi, attuali]
    limite = _ora_chiave(ora - timedelta(days=GIORNI_TENUTI))
    dati["ore"] = {k: v for k, v in dati["ore"].items() if k >= limite}
    dati["fatta"] = chiave
    SiteConfig.set(CHIAVE_ORARIE, json.dumps(dati, separators=(",", ":")),
                   "Righe per ora delle fonti del Registro accessi (confronto con la settimana prima)")
    return {"ora": chiave, "fonti": len(ore)}


def confronto(fonte_id: int, dati: dict, ora=None) -> dict | None:
    """Righe delle ultime ``ORE_CONFRONTO`` ore finite e delle stesse ore 7 giorni prima (None se mancano i dati)."""
    ora = ora or timezone.now()
    adesso, prima = 0, 0
    for i in range(1, ORE_CONFRONTO + 1):
        a = dati["ore"].get(_ora_chiave(ora - timedelta(hours=i)), {}).get(str(fonte_id))
        p = dati["ore"].get(_ora_chiave(ora - timedelta(days=7, hours=i)), {}).get(str(fonte_id))
        if a is None or p is None:
            return None
        adesso, prima = adesso + a, prima + p
    return {"adesso": adesso, "prima": prima, "in_calo": prima >= BASE_MINIMA and adesso < prima * CALO}


def ritardo_minuti(f, ora=None) -> int | None:
    """Minuti dall'ultima lettura di un server Windows o degli eventi inoltrati (None per gli altri tipi)."""
    from .models import FonteLog

    if f.tipo not in (FonteLog.TIPO_WINDOWS, FonteLog.TIPO_WEF) or not f.ultima_lettura_il:
        return None
    return int(((ora or timezone.now()) - f.ultima_lettura_il).total_seconds() // 60)


def arretrato(fonte_id: int, ora=None) -> bool:
    """Le ultime ``LETTURE_ARRETRATO`` letture (nell'ultima ora) hanno lasciato righe da leggere."""
    from .models import AttivitaRaccolta

    ora = ora or timezone.now()
    ultime = list(AttivitaRaccolta.objects.filter(tipo="lettura", fonte_id=fonte_id, quando__gte=ora - timedelta(hours=1))
                  .order_by("-quando").values_list("messaggio", flat=True)[:LETTURE_ARRETRATO])
    return len(ultime) == LETTURE_ARRETRATO and all("ancora righe da leggere" in (m or "") for m in ultime)


# ── Copertura del registro Security ──────────────────────────────────────────


def copertura(fonte_id: int) -> dict | None:
    from core.models import SiteConfig

    try:
        return json.loads(SiteConfig.get(CHIAVE_COPERTURA.format(pk=fonte_id), "") or "null")
    except (TypeError, ValueError):
        return None


def mb_consigliati(max_byte: int, ore: float) -> int:
    """La dimensione per tenere ``ORE_COPERTURA_CONSIGLIATA`` ore allo stesso ritmo, a multipli di 64 MB."""
    mb = (max_byte / 1048576) * ORE_COPERTURA_CONSIGLIATA / max(ore, 1)
    return int(min(MB_MASSIMI, max(256, math.ceil(mb / 64) * 64)))


def valuta_copertura(misura: dict | None, ora=None) -> dict | None:
    """``{"ore", "pieno", "max_mb", "usati_mb", "corta", "consigliati_mb", "frase"}`` da una misura salvata."""
    if not misura or not misura.get("max_byte"):
        return None
    ora = ora or timezone.now()
    max_b, usati = misura["max_byte"], misura.get("usati_byte") or 0
    piu_vecchio = datetime.fromisoformat(misura["piu_vecchio"]) if misura.get("piu_vecchio") else None
    misurato = datetime.fromisoformat(misura["il"]) if misura.get("il") else ora
    ore = (misurato - piu_vecchio).total_seconds() / 3600 if piu_vecchio else None
    pieno = usati >= max_b * 0.9
    out = {"ore": int(ore) if ore is not None else None, "pieno": pieno, "max_mb": round(max_b / 1048576),
           "usati_mb": round(usati / 1048576), "corta": False, "consigliati_mb": None, "misurato": misurato,
           "conserva": misura.get("conserva", False)}
    if misura.get("conserva"):
        out["frase"] = ("Il registro non sovrascrive: quando è pieno Windows smette di scrivere eventi. Meglio "
                        "«Sovrascrivi eventi se necessario» con una dimensione adeguata.")
        out["corta"] = pieno
    elif ore is None:
        out["frase"] = "Registro vuoto."
    elif not pieno:
        out["frase"] = f"Non ancora pieno ({out['usati_mb']} di {out['max_mb']} MB): copre {int(ore)} ore e cresce."
    elif ore < ORE_COPERTURA_MINIMA:
        out["corta"] = True
        out["consigliati_mb"] = mb_consigliati(max_b, ore)
        out["frase"] = (f"Copre solo {int(ore)} ore ({out['max_mb']} MB, poi sovrascrive): con il raccoglitore fermo un fine "
                        f"settimana si perdono eventi. Portarlo ad almeno {out['consigliati_mb']} MB (GPO «Dimensione massima "
                        "registro di sicurezza» o wevtutil sl Security /ms:...).")
    else:
        out["frase"] = f"Copre {int(ore)} ore ({out['max_mb']} MB)."
    return out


def misura_dovuta(fonte_id: int, ora=None) -> bool:
    m = copertura(fonte_id)
    if not m or not m.get("il"):
        return True
    try:
        return (ora or timezone.now()) - datetime.fromisoformat(m["il"]) >= timedelta(hours=ORE_MISURA_COPERTURA)
    except ValueError:
        return True


def misura_copertura(fonte, ora=None) -> dict | None:
    """Dal raccoglitore, dopo una lettura riuscita: misura il registro Security del server (ogni poche ore)."""
    from core.models import SiteConfig

    from .models import FonteLog
    from .sorgenti import windows

    ora = ora or timezone.now()
    if fonte.tipo != FonteLog.TIPO_WINDOWS or not (fonte.host or "").strip() or not misura_dovuta(fonte.pk, ora):
        return None
    try:
        misura = windows.misura_registro(CANALE_COPERTURA, fonte.host.strip())
    except Exception as exc:  # noqa: BLE001 - la misura è un di più: si riprova al giro dopo la pausa
        misura = {"errore": str(exc)[:300]}
    misura["il"] = ora.isoformat()
    SiteConfig.set(CHIAVE_COPERTURA.format(pk=fonte.pk), json.dumps(misura),
                   f"Copertura del registro Security di {fonte.nome[:80]}")
    return misura


# ── Una riga per fonte ───────────────────────────────────────────────────────


def righe(ora=None) -> list[dict]:
    """Le fonti attive con ``esito`` (ok | attenzione | ko) e gli ``avvisi`` in parole: risponde, calo, ritardo, copertura."""
    from .ciclo import battito
    from .stato import fonti_salute

    ora = ora or timezone.now()
    vivo = battito()["vivo"]
    dati = leggi_orarie()
    out = []
    for r in fonti_salute(ora):
        f = r["fonte"]
        avvisi = []
        conf = confronto(f.pk, dati, ora)
        rit = ritardo_minuti(f, ora)
        cop = valuta_copertura(copertura(f.pk), ora)
        if vivo and r["risponde"]:
            if conf and conf["in_calo"]:
                avvisi.append(f"In calo: {conf['adesso']} righe nelle ultime {ORE_CONFRONTO} ore contro {conf['prima']} "
                              "una settimana fa. Controllare criteri di audit e canali letti.")
            if rit is not None and rit > MINUTI_RITARDO:
                avvisi.append(f"In ritardo: ultima lettura {rit} minuti fa (di solito ogni minuto).")
            elif rit is not None and arretrato(f.pk, ora):
                avvisi.append("Arretrato: il server produce più eventi di quanti se ne leggano a ogni giro.")
        if cop and cop["corta"]:
            avvisi.append(cop["frase"])
        esito = "ko" if not r["risponde"] else ("attenzione" if avvisi else "ok")
        out.append({**r, "esito": esito, "avvisi": avvisi, "confronto": conf, "ritardo": rit, "copertura": cop,
                    "errore_misura": (copertura(f.pk) or {}).get("errore", "")})
    return out


def da_sistemare(ora=None) -> list[dict]:
    """Fonti che rispondono ma hanno un avviso (le mute sono già nel controllo «Fonti che rispondono»)."""
    return [r for r in righe(ora) if r["esito"] == "attenzione"]
