"""Digest e promemoria fermi nei giorni di chiusura (chiusure aziendali di Assenze e festività).

- ``run_managed_flow`` salta il giro dei lavori di ``DIGEST_E_PROMEMORIA`` quando ``fermo_oggi``;
- i lavori di ``SOLO_MAIL`` girano lo stesso (aggiornano gli stati) e fermano soltanto le mail;
- al rientro niente va perso: i promemoria «a giorno esatto» valgono anche per i giorni saltati
  (``giorni_saltati``) e i lavori settimanali o mensili caduti nella chiusura partono una volta
  (``recupera_dopo_chiusura``).

Un sabato o una domenica è giorno di chiusura solo se sta fra due giorni chiusi (chi inserisce le
chiusure scrive spesso solo i giorni feriali). Impostazioni in ``SiteConfig``.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta

logger = logging.getLogger(__name__)

CHIAVE_ATTIVO = "avvisi_chiusure_sospesi"
CHIAVE_ECCEZIONI = "avvisi_chiusure_eccezioni"

# Lavori che cambiano anche lo stato dei dati: in chiusura girano, ma senza mail né solleciti.
SOLO_MAIL: dict[str, str] = {
    "anomalie_escalation": "Resoconto, solleciti e riepilogo settimanale delle anomalie",
    "tickets_escalation": "Resoconto dei ticket urgenti non assegnati",
    "pr_assignment_lifecycle": "Promemoria e solleciti di presa visione",
}

# Partono comunque, salvo scelta diversa: servono durante la chiusura, hanno termini di legge
# o ricordano un appuntamento che al rientro sarebbe già passato.
ECCEZIONI_DI_SERIE = (
    "checklist_chiusura_reminders",
    "checklist_scadenze_voci",
    "rentri_scadenze_check",
    "rentri_promemoria_scarico_effettivo",
    "formazione_session_reminders",
)

# Quanto indietro si cerca l'ultimo giro fatto prima della chiusura.
GIORNI_MASSIMI = 60


def sospendibili() -> list[str]:
    from .schedules import DIGEST_E_PROMEMORIA

    return [*DIGEST_E_PROMEMORIA, *SOLO_MAIL]


def impostazioni() -> dict:
    """``{"attivo": bool, "eccezioni": set}``; senza impostazioni salvate valgono quelle di serie."""
    from core.models import SiteConfig

    valori = SiteConfig.get_many({CHIAVE_ATTIVO: "1", CHIAVE_ECCEZIONI: ",".join(ECCEZIONI_DI_SERIE)})
    return {
        "attivo": valori[CHIAVE_ATTIVO].strip() == "1",
        "eccezioni": {x.strip() for x in valori[CHIAVE_ECCEZIONI].split(",") if x.strip()},
    }


def salva(*, attivo: bool, eccezioni) -> None:
    from core.models import SiteConfig

    ammessi = set(sospendibili())
    SiteConfig.set(CHIAVE_ATTIVO, "1" if attivo else "0",
                   "Digest e promemoria fermi nei giorni di chiusura e nelle festività (1 = sì).")
    SiteConfig.set(CHIAVE_ECCEZIONI, ",".join(sorted(ammessi & set(eccezioni))),
                   "Digest e promemoria che partono anche nei giorni di chiusura.")


def giorni_chiusi(dal: date, al: date) -> dict[date, str]:
    """Festività (patrono compreso), chiusure aziendali e fine settimana in mezzo, con il nome."""
    from core.calendario_it import chiusure_tra, festivita_aziendali, sabato_lavorativo

    # Tre giorni in più per lato: bastano a vedere che cosa c'è intorno a un fine settimana.
    prima, dopo = dal - timedelta(days=3), al + timedelta(days=3)
    chiusi: dict[date, str] = {}
    for anno in range(prima.year, dopo.year + 1):
        chiusi.update(festivita_aziendali(anno))
    chiusi.update(chiusure_tra(prima, dopo))
    riposo = {6} if sabato_lavorativo() else {5, 6}

    def _vicino(giorno: date, passo: int) -> str:
        """Nome del primo giorno non di riposo in quella direzione, "" se è aperto."""
        while giorno not in chiusi and giorno.weekday() in riposo:
            giorno += timedelta(days=passo)
        return chiusi.get(giorno, "")

    out: dict[date, str] = {}
    giorno = dal
    while giorno <= al:
        nome = chiusi.get(giorno, "")
        if not nome and giorno.weekday() in riposo and _vicino(giorno, -1):
            nome = _vicino(giorno, 1)
        if nome:
            out[giorno] = nome
        giorno += timedelta(days=1)
    return out


def periodi_chiusi(dal: date, al: date) -> list[dict]:
    """``giorni_chiusi`` raggruppati: giorni di fila con lo stesso nome in una riga sola."""
    righe: list[dict] = []
    for giorno, nome in sorted(giorni_chiusi(dal, al).items()):
        if righe and righe[-1]["nome"] == nome and righe[-1]["al"] == giorno - timedelta(days=1):
            righe[-1]["al"] = giorno
        else:
            righe.append({"dal": giorno, "al": giorno, "nome": nome})
    return righe


def _si_ferma(codice: str, imp: dict) -> bool:
    return bool(imp["attivo"] and codice in sospendibili() and codice not in imp["eccezioni"])


def fermo_oggi(codice: str, oggi: date | None = None) -> str:
    """Nome della chiusura o festività che ferma ``codice`` oggi, "" se parte. Nel dubbio parte."""
    from django.utils import timezone

    try:
        if not _si_ferma(codice, impostazioni()):
            return ""
        oggi = oggi or timezone.localdate()
        return giorni_chiusi(oggi, oggi).get(oggi, "")
    except Exception:
        logger.exception("Giorni di chiusura non leggibili (%s): l'avviso parte", codice)
        return ""


# ── Recupero al rientro ───────────────────────────────────────────────────────

def _calendario(codice: str) -> str:
    """Cron effettivo del lavoro (quello cambiato dalla pagina vince); "" se gira a intervalli."""
    from .models import ManagedFlow
    from .schedules import spec_by_name

    riga = ManagedFlow.objects.filter(code=codice).values_list("schedule_type", "cron").first()
    spec = spec_by_name(codice) or {}
    tipo, cron = riga or (spec.get("schedule_type"), spec.get("cron"))
    return (cron or "") if tipo == "C" else ""


def _gira_il(cron: str, giorno: date) -> bool:
    """Il lavoro ha almeno un giro in quel giorno (senza cron = a intervalli, tutti i giorni)?"""
    if not cron:
        return True
    from croniter import croniter

    prossimo = croniter(cron, datetime.combine(giorno, time.min) - timedelta(seconds=1)).get_next(datetime)
    return prossimo.date() == giorno


def calcola_saltati(codice: str, oggi: date) -> tuple[date, ...]:
    """Giorni di chiusura passati dall'ultimo giro utile di ``codice``, dal più recente."""
    if not _si_ferma(codice, impostazioni()):
        return ()
    chiusi = giorni_chiusi(oggi - timedelta(days=GIORNI_MASSIMI), oggi - timedelta(days=1))
    if not chiusi:
        return ()
    cron = _calendario(codice)
    out = []
    for n in range(1, GIORNI_MASSIMI + 1):
        giorno = oggi - timedelta(days=n)
        if giorno in chiusi:
            out.append(giorno)
        elif _gira_il(cron, giorno):
            break
    return tuple(out)


def giorni_saltati() -> tuple[date, ...]:
    """Giorni di chiusura che il lavoro in esecuzione deve recuperare oggi; () fuori da un lavoro.

    Calcolati una volta per esecuzione: i promemoria li chiedono per ogni riga.
    """
    from django.utils import timezone

    from .managed_flows import _invocation

    ctx = _invocation.get()
    if not ctx:
        return ()
    if "giorni_saltati" not in ctx:
        try:
            ctx["giorni_saltati"] = calcola_saltati(ctx["code"], timezone.localdate())
        except Exception:
            logger.exception("Giorni di chiusura da recuperare non calcolati (%s)", ctx["code"])
            ctx["giorni_saltati"] = ()
    return ctx["giorni_saltati"]


def giorni_coperti(oggi: date) -> list[date]:
    """Oggi più i giorni di chiusura da recuperare: per le regole «solo il lunedì» o «N giorni prima»."""
    return [oggi, *giorni_saltati()]


def scarti_coperti() -> list[int]:
    """0 (oggi) e quanti giorni fa era ogni giorno da recuperare: si sommano ai giorni mancanti."""
    from django.utils import timezone

    oggi = timezone.localdate()
    return [(oggi - g).days for g in giorni_coperti(oggi)]


def da_recuperare(oggi: date) -> list[str]:
    """Lavori settimanali o mensili caduti in una chiusura e senza un altro giro fino a oggi.

    Solo il primo giorno lavorativo dopo la chiusura, così ognuno riparte una volta sola.
    """
    from core.calendario_it import is_lavorativo

    from .schedules import DIGEST_E_PROMEMORIA

    imp = impostazioni()
    if not imp["attivo"] or not is_lavorativo(oggi):
        return []
    finestra = []
    for n in range(1, GIORNI_MASSIMI + 1):
        giorno = oggi - timedelta(days=n)
        if is_lavorativo(giorno):
            break
        finestra.append(giorno)
    if not finestra:
        return []
    chiusi = giorni_chiusi(finestra[-1], finestra[0])
    aperti = [oggi, *(g for g in finestra if g not in chiusi)]
    out = []
    for codice in DIGEST_E_PROMEMORIA:
        cron = _calendario(codice)
        if not cron or not _si_ferma(codice, imp):
            continue
        if any(_gira_il(cron, g) for g in chiusi) and not any(_gira_il(cron, g) for g in aperti):
            out.append(codice)
    return out


def recupera_dopo_chiusura() -> dict:
    """Lavoro giornaliero: al rientro accoda una volta i digest settimanali e mensili saltati."""
    from django.utils import timezone
    from django_q.tasks import async_task

    from .models import ManagedFlow

    codici = da_recuperare(timezone.localdate())
    installati = set(ManagedFlow.objects.filter(code__in=codici).values_list("code", flat=True))
    accodati = [c for c in codici if c in installati]
    for codice in accodati:
        async_task("automazioni.managed_flows.run_managed_flow", codice)
    return {"recuperati": accodati}
