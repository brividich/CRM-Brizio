"""
Configurazione del promemoria/escalation anomalie "OP da controllare", gestita da UI.

Centralizza chiavi SiteConfig, default e (de)serializzazione tipizzata così che sia il
management command/task `run_anomalie_escalation` sia la pagina Impostazioni del modulo
anomalie leggano/scrivano dalla stessa fonte, senza toccare CLI, .env o cron.

Cadenza fissa: il resoconto email parte alle ore `ora_invio` (default 06:00) di ogni
giorno lavorativo (lun-ven). Lo Schedule django-q resta sempre registrato (orario) e il
task si auto-silenzia sull'email se `attivo` è off o se non è giorno/ora di invio; i
promemoria in dashboard vengono comunque aggiornati a ogni run.

I destinatari "supervisori" NON stanno qui: sono nella config liste anomalie alla chiave
`escalation_supervisori` (vedi ANOMALIE_LIST_KEYS in anomalie/views.py), coerente con le
altre liste email (es. rdc_segnalazione).
"""
from __future__ import annotations

from core.memo_richiesta import per_richiesta

# ── Chiavi SiteConfig ──────────────────────────────────────────────────────
KEY_ATTIVO = "anomalie_escalation_attivo"
KEY_SOGLIA_ORE = "anomalie_escalation_soglia_ore"
KEY_ORA_INVIO = "anomalie_escalation_ora_invio"

DEFAULT_SOGLIA_ORE = 24
SOGLIA_MIN = 1
SOGLIA_MAX = 720  # 30 giorni

DEFAULT_ORA_INVIO = 6
ORA_MIN = 0
ORA_MAX = 23

# Stato avanzamento che identifica un'anomalia "da gestire" (mai toccata dal CC/CAR).
STATO_DA_GESTIRE = "In attesa"

# Chiave della config liste anomalie per i destinatari supervisori del resoconto.
LISTA_SUPERVISORI_KEY = "escalation_supervisori"

# Etichetta cadenza mostrata in UI.
CADENZA_LABEL = "Ogni giorno lavorativo (lun-ven)"

# ── Automazioni aggiuntive (tutte spente di default) ───────────────────────
# Girano dentro lo stesso task orario `anomalie_escalation`: nessuno Schedule nuovo.
KEY_RICORRENZA_ATTIVO = "anomalie_auto_ricorrenza_attivo"
KEY_RICORRENZA_N = "anomalie_auto_ricorrenza_n"
KEY_RICORRENZA_GIORNI = "anomalie_auto_ricorrenza_giorni"
KEY_RDC_ATTIVO = "anomalie_auto_rdc_attivo"
KEY_RDC_GIORNI = "anomalie_auto_rdc_giorni"
KEY_DIGEST_ATTIVO = "anomalie_auto_digest_attivo"
KEY_OP_COMPLETATO_ATTIVO = "anomalie_auto_op_completato_attivo"
# Eccezione: accesa di default. Non gira nel task orario ma quando il capocommessa
# decide (pagina della mail o Gestione anomalie): riporta la decisione all'operatore.
KEY_DECISIONI_OPERATORE_ATTIVO = "anomalie_auto_decisioni_operatore_attivo"
# Accesa di default: mail ai CAR scelti con «Segnala a CAR» nella decisione.
KEY_SEGNALA_CAR_ATTIVO = "anomalie_auto_segnala_car_attivo"

DEFAULT_RICORRENZA_N = 3
RICORRENZA_N_MIN, RICORRENZA_N_MAX = 2, 50
DEFAULT_RICORRENZA_GIORNI = 30
RICORRENZA_GIORNI_MIN, RICORRENZA_GIORNI_MAX = 1, 365
DEFAULT_RDC_GIORNI = 3
RDC_GIORNI_MIN, RDC_GIORNI_MAX = 1, 60

# Mail del controllo OP (parte a «Termina controllo»): promemoria al controllore e
# invio automatico se il controllo resta fermo. Minuti dall'ultimo blocco salvato.
KEY_CTRL_PROMEMORIA_MIN = "anomalie_controllo_promemoria_minuti"
KEY_CTRL_INVIO_AUTO_MIN = "anomalie_controllo_invio_auto_minuti"
DEFAULT_CTRL_PROMEMORIA_MIN = 15
CTRL_PROMEMORIA_MIN, CTRL_PROMEMORIA_MAX = 5, 240
DEFAULT_CTRL_INVIO_AUTO_MIN = 60
CTRL_INVIO_AUTO_MIN, CTRL_INVIO_AUTO_MAX = 15, 1440

# Riepilogo delle decisioni salvate dal portale: parte quando l'OP resta fermo da
# questi minuti (ogni salvataggio fa ripartire l'attesa). «Invia ora» lo anticipa.
KEY_RIEPILOGO_MINUTI = "anomalie_riepilogo_decisioni_minuti"
DEFAULT_RIEPILOGO_MINUTI = 5
RIEPILOGO_MINUTI_MIN, RIEPILOGO_MINUTI_MAX = 1, 120

# Obiettivi dei tempi delle anomalie (anomalie/tempi_service.py), in giorni lavorativi:
# servono alle statistiche («entro l'obiettivo», «aperte oltre l'obiettivo»).
KEY_TEMPI_RISPOSTA_GG = "anomalie_tempi_risposta_gg"
KEY_TEMPI_RISOLUZIONE_GG = "anomalie_tempi_risoluzione_gg"
DEFAULT_TEMPI_RISPOSTA_GG = 2
TEMPI_RISPOSTA_MIN, TEMPI_RISPOSTA_MAX = 1, 60
DEFAULT_TEMPI_RISOLUZIONE_GG = 10
TEMPI_RISOLUZIONE_MIN, TEMPI_RISOLUZIONE_MAX = 1, 250

# Orario di lavoro con cui si contano le ore dei tempi (solo giorni lavorativi):
# un giorno lavorativo vale (fine - inizio) ore, quindi gli obiettivi in giorni restano validi.
KEY_TEMPI_ORA_INIZIO = "anomalie_tempi_ora_inizio"
KEY_TEMPI_ORA_FINE = "anomalie_tempi_ora_fine"
DEFAULT_TEMPI_ORA_INIZIO = 8
DEFAULT_TEMPI_ORA_FINE = 18
TEMPI_ORA_INIZIO_MIN, TEMPI_ORA_INIZIO_MAX = 0, 23
TEMPI_ORA_FINE_MIN, TEMPI_ORA_FINE_MAX = 1, 24


def _parse_bool(raw: str, default: bool) -> bool:
    if raw is None or raw == "":
        return default
    return str(raw).strip().lower() in {"1", "true", "on", "yes", "si", "sì"}


def _clamp_int(raw, default: int, lo: int, hi: int) -> int:
    try:
        v = int(raw)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(v, hi))


_CHIAVI_LETTE = (
    KEY_SOGLIA_ORE,
    KEY_ORA_INVIO,
    KEY_ATTIVO,
    KEY_RICORRENZA_ATTIVO,
    KEY_RICORRENZA_N,
    KEY_RICORRENZA_GIORNI,
    KEY_RDC_ATTIVO,
    KEY_RDC_GIORNI,
    KEY_DIGEST_ATTIVO,
    KEY_OP_COMPLETATO_ATTIVO,
    KEY_DECISIONI_OPERATORE_ATTIVO,
    KEY_SEGNALA_CAR_ATTIVO,
    KEY_CTRL_PROMEMORIA_MIN,
    KEY_CTRL_INVIO_AUTO_MIN,
    KEY_RIEPILOGO_MINUTI,
    KEY_TEMPI_RISPOSTA_GG,
    KEY_TEMPI_RISOLUZIONE_GG,
    KEY_TEMPI_ORA_INIZIO,
    KEY_TEMPI_ORA_FINE,
)


@per_richiesta
def get_escalation_config() -> dict:
    """Legge la configurazione corrente da SiteConfig con fallback ai default.

    Una sola query per tutte le chiavi e, dentro una pagina (GET), una sola lettura per
    richiesta: i tempi la chiedono una volta per anomalia. Nessuna cache fra richieste:
    un'impostazione salvata vale dalla richiesta dopo.
    Degrada in sicurezza (SiteConfig.get_many assorbe DatabaseError ritornando i default).
    """
    from core.models import SiteConfig

    valori = SiteConfig.get_many(dict.fromkeys(_CHIAVI_LETTE, ""))

    soglia = _clamp_int(
        valori[KEY_SOGLIA_ORE] or DEFAULT_SOGLIA_ORE,
        DEFAULT_SOGLIA_ORE, SOGLIA_MIN, SOGLIA_MAX,
    )
    ora = _clamp_int(
        valori[KEY_ORA_INVIO] or DEFAULT_ORA_INVIO,
        DEFAULT_ORA_INVIO, ORA_MIN, ORA_MAX,
    )
    return {
        "attivo": _parse_bool(valori[KEY_ATTIVO], default=False),
        "soglia_ore": soglia,
        "ora_invio": ora,
        "cadenza_label": CADENZA_LABEL,
        "ricorrenza_attivo": _parse_bool(valori[KEY_RICORRENZA_ATTIVO], default=False),
        "ricorrenza_n": _clamp_int(
            valori[KEY_RICORRENZA_N] or DEFAULT_RICORRENZA_N,
            DEFAULT_RICORRENZA_N, RICORRENZA_N_MIN, RICORRENZA_N_MAX,
        ),
        "ricorrenza_giorni": _clamp_int(
            valori[KEY_RICORRENZA_GIORNI] or DEFAULT_RICORRENZA_GIORNI,
            DEFAULT_RICORRENZA_GIORNI, RICORRENZA_GIORNI_MIN, RICORRENZA_GIORNI_MAX,
        ),
        "rdc_attivo": _parse_bool(valori[KEY_RDC_ATTIVO], default=False),
        "rdc_giorni": _clamp_int(
            valori[KEY_RDC_GIORNI] or DEFAULT_RDC_GIORNI,
            DEFAULT_RDC_GIORNI, RDC_GIORNI_MIN, RDC_GIORNI_MAX,
        ),
        "digest_attivo": _parse_bool(valori[KEY_DIGEST_ATTIVO], default=False),
        "op_completato_attivo": _parse_bool(valori[KEY_OP_COMPLETATO_ATTIVO], default=False),
        "decisioni_operatore_attivo": _parse_bool(valori[KEY_DECISIONI_OPERATORE_ATTIVO], default=True),
        "segnala_car_attivo": _parse_bool(valori[KEY_SEGNALA_CAR_ATTIVO], default=True),
        "controllo_promemoria_minuti": _clamp_int(
            valori[KEY_CTRL_PROMEMORIA_MIN] or DEFAULT_CTRL_PROMEMORIA_MIN,
            DEFAULT_CTRL_PROMEMORIA_MIN, CTRL_PROMEMORIA_MIN, CTRL_PROMEMORIA_MAX,
        ),
        "controllo_invio_auto_minuti": _clamp_int(
            valori[KEY_CTRL_INVIO_AUTO_MIN] or DEFAULT_CTRL_INVIO_AUTO_MIN,
            DEFAULT_CTRL_INVIO_AUTO_MIN, CTRL_INVIO_AUTO_MIN, CTRL_INVIO_AUTO_MAX,
        ),
        "riepilogo_decisioni_minuti": _clamp_int(
            valori[KEY_RIEPILOGO_MINUTI] or DEFAULT_RIEPILOGO_MINUTI,
            DEFAULT_RIEPILOGO_MINUTI, RIEPILOGO_MINUTI_MIN, RIEPILOGO_MINUTI_MAX,
        ),
        "tempi_risposta_gg": _clamp_int(
            valori[KEY_TEMPI_RISPOSTA_GG] or DEFAULT_TEMPI_RISPOSTA_GG,
            DEFAULT_TEMPI_RISPOSTA_GG, TEMPI_RISPOSTA_MIN, TEMPI_RISPOSTA_MAX,
        ),
        "tempi_risoluzione_gg": _clamp_int(
            valori[KEY_TEMPI_RISOLUZIONE_GG] or DEFAULT_TEMPI_RISOLUZIONE_GG,
            DEFAULT_TEMPI_RISOLUZIONE_GG, TEMPI_RISOLUZIONE_MIN, TEMPI_RISOLUZIONE_MAX,
        ),
        **orario_tempi(valori[KEY_TEMPI_ORA_INIZIO], valori[KEY_TEMPI_ORA_FINE]),
    }


def orario_tempi(raw_inizio, raw_fine) -> dict:
    """Ore di inizio e fine dell'orario di lavoro dei tempi; fine sempre dopo l'inizio."""
    inizio = _clamp_int(raw_inizio if raw_inizio not in (None, "") else DEFAULT_TEMPI_ORA_INIZIO,
                        DEFAULT_TEMPI_ORA_INIZIO, TEMPI_ORA_INIZIO_MIN, TEMPI_ORA_INIZIO_MAX)
    fine = _clamp_int(raw_fine if raw_fine not in (None, "") else DEFAULT_TEMPI_ORA_FINE,
                      DEFAULT_TEMPI_ORA_FINE, TEMPI_ORA_FINE_MIN, TEMPI_ORA_FINE_MAX)
    if fine <= inizio:
        inizio, fine = DEFAULT_TEMPI_ORA_INIZIO, DEFAULT_TEMPI_ORA_FINE
    return {"tempi_ora_inizio": inizio, "tempi_ora_fine": fine}


def riepilogo_decisioni_minuti() -> int:
    """Minuti di pausa sull'OP prima del riepilogo delle decisioni (di serie 5)."""
    try:
        return int(get_escalation_config()["riepilogo_decisioni_minuti"])
    except Exception:
        return DEFAULT_RIEPILOGO_MINUTI


def tempi_controllo() -> dict:
    """(promemoria, invio automatico) in minuti per la mail del controllo OP."""
    try:
        cfg = get_escalation_config()
        return {"promemoria": cfg["controllo_promemoria_minuti"], "invio_auto": cfg["controllo_invio_auto_minuti"]}
    except Exception:
        return {"promemoria": DEFAULT_CTRL_PROMEMORIA_MIN, "invio_auto": DEFAULT_CTRL_INVIO_AUTO_MIN}


def durata_label(minuti: int) -> str:
    """«15 minuti», «1 ora», «1 ora e 30 minuti»."""
    minuti = int(minuti)
    ore, resto = divmod(minuti, 60)
    parti = []
    if ore:
        parti.append(f"{ore} or{'a' if ore == 1 else 'e'}")
    if resto or not ore:
        parti.append(f"{resto} minut{'o' if resto == 1 else 'i'}")
    return " e ".join(parti)


def save_automazioni_config(payload: dict) -> bool:
    """Persiste le automazioni aggiuntive; le chiavi assenti dal payload restano invariate."""
    from core.models import SiteConfig

    if not isinstance(payload, dict):
        return False
    ok = True
    flags = {
        "ricorrenza_attivo": (KEY_RICORRENZA_ATTIVO, "Anomalie: allarme difetto ricorrente per P/N."),
        "rdc_attivo": (KEY_RDC_ATTIVO, "Anomalie: promemoria RDC richiesto senza numero."),
        "digest_attivo": (KEY_DIGEST_ATTIVO, "Anomalie: digest settimanale KPI ai supervisori."),
        "op_completato_attivo": (KEY_OP_COMPLETATO_ATTIVO, "Anomalie: mail a CC/CAR quando un OP ha tutte le anomalie chiuse."),
        "decisioni_operatore_attivo": (KEY_DECISIONI_OPERATORE_ATTIVO,
                                       "Anomalie: mail e notifica all'operatore con le decisioni del capocommessa."),
        "segnala_car_attivo": (KEY_SEGNALA_CAR_ATTIVO,
                               "Anomalie: mail ai CAR scelti con «Segnala a CAR» nella decisione del capocommessa."),
    }
    for field, (key, desc) in flags.items():
        if field in payload:
            ok &= SiteConfig.set(key, "1" if bool(payload.get(field)) else "0", desc)
    numbers = {
        "ricorrenza_n": (KEY_RICORRENZA_N, DEFAULT_RICORRENZA_N, RICORRENZA_N_MIN, RICORRENZA_N_MAX,
                         "Anomalie: numero di anomalie sullo stesso P/N che fa scattare l'allarme."),
        "ricorrenza_giorni": (KEY_RICORRENZA_GIORNI, DEFAULT_RICORRENZA_GIORNI, RICORRENZA_GIORNI_MIN,
                              RICORRENZA_GIORNI_MAX, "Anomalie: finestra in giorni dell'allarme ricorrenza P/N."),
        "rdc_giorni": (KEY_RDC_GIORNI, DEFAULT_RDC_GIORNI, RDC_GIORNI_MIN, RDC_GIORNI_MAX,
                       "Anomalie: giorni oltre cui un RDC richiesto senza numero genera il promemoria."),
        "controllo_promemoria_minuti": (
            KEY_CTRL_PROMEMORIA_MIN, DEFAULT_CTRL_PROMEMORIA_MIN, CTRL_PROMEMORIA_MIN, CTRL_PROMEMORIA_MAX,
            "Anomalie: minuti dall'ultimo blocco salvato dopo cui il controllore riceve il promemoria di inviare la mail."),
        "controllo_invio_auto_minuti": (
            KEY_CTRL_INVIO_AUTO_MIN, DEFAULT_CTRL_INVIO_AUTO_MIN, CTRL_INVIO_AUTO_MIN, CTRL_INVIO_AUTO_MAX,
            "Anomalie: minuti dall'ultimo blocco salvato dopo cui la mail del controllo parte da sola."),
        "riepilogo_decisioni_minuti": (
            KEY_RIEPILOGO_MINUTI, DEFAULT_RIEPILOGO_MINUTI, RIEPILOGO_MINUTI_MIN, RIEPILOGO_MINUTI_MAX,
            "Anomalie: minuti di pausa sull'OP dopo cui parte il riepilogo delle decisioni salvate dal portale."),
        "tempi_risposta_gg": (
            KEY_TEMPI_RISPOSTA_GG, DEFAULT_TEMPI_RISPOSTA_GG, TEMPI_RISPOSTA_MIN, TEMPI_RISPOSTA_MAX,
            "Anomalie: obiettivo in giorni lavorativi per la prima decisione del capocommessa."),
        "tempi_risoluzione_gg": (
            KEY_TEMPI_RISOLUZIONE_GG, DEFAULT_TEMPI_RISOLUZIONE_GG, TEMPI_RISOLUZIONE_MIN, TEMPI_RISOLUZIONE_MAX,
            "Anomalie: obiettivo in giorni lavorativi per la chiusura dell'anomalia."),
        "tempi_ora_inizio": (
            KEY_TEMPI_ORA_INIZIO, DEFAULT_TEMPI_ORA_INIZIO, TEMPI_ORA_INIZIO_MIN, TEMPI_ORA_INIZIO_MAX,
            "Anomalie: ora di inizio dell'orario di lavoro con cui si contano le ore dei tempi."),
        "tempi_ora_fine": (
            KEY_TEMPI_ORA_FINE, DEFAULT_TEMPI_ORA_FINE, TEMPI_ORA_FINE_MIN, TEMPI_ORA_FINE_MAX,
            "Anomalie: ora di fine dell'orario di lavoro con cui si contano le ore dei tempi."),
    }
    for field, (key, default, lo, hi, desc) in numbers.items():
        if field in payload:
            ok &= SiteConfig.set(key, str(_clamp_int(payload.get(field), default, lo, hi)), desc)
    return ok


def save_escalation_config(*, attivo: bool, soglia_ore: int, ora_invio: int) -> bool:
    """Persiste la configurazione in SiteConfig. Ritorna True se tutto salvato."""
    from core.models import SiteConfig

    soglia = _clamp_int(soglia_ore, DEFAULT_SOGLIA_ORE, SOGLIA_MIN, SOGLIA_MAX)
    ora = _clamp_int(ora_invio, DEFAULT_ORA_INVIO, ORA_MIN, ORA_MAX)

    ok = True
    ok &= SiteConfig.set(
        KEY_ATTIVO, "1" if attivo else "0",
        "Anomalie escalation: attiva/disattiva la mail di resoconto OP da controllare.",
    )
    ok &= SiteConfig.set(
        KEY_SOGLIA_ORE, str(soglia),
        "Anomalie escalation: ore in stato 'In attesa' oltre cui l'OP entra nel resoconto.",
    )
    ok &= SiteConfig.set(
        KEY_ORA_INVIO, str(ora),
        "Anomalie escalation: ora di invio del resoconto giornaliero (giorni lavorativi).",
    )
    return ok
