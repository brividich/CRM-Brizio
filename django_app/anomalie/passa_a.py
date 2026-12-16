"""«Poi passa a»: a chi tocca l'anomalia dopo la decisione del capocommessa.

Accanto ad «Avanzamento» il capocommessa sceglie chi prende in carico l'anomalia:
capocommessa, CAR dell'OP, controllore, qualità o una persona precisa. La scelta
sta sulla scheda qualità (``passa_a``, formato di ``regole_carico``) e vale finché
l'avanzamento resta quello con cui è stata fatta; vuota, o cambiato l'avanzamento,
decide la tabella «Chi ha in carico l'anomalia» di Configurazione.

Chi viene scelto riceve notifica e mail (``incaricati.avvisa``); la qualità resta
informata dal riepilogo delle modifiche, come sempre.
"""
from __future__ import annotations

import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

RUOLI = (
    ("cc", "Capocommessa"),
    ("car_op", "CAR dell'OP"),
    ("controllore", "Controllore (chi l'ha inserita)"),
    ("qualita", "Qualità"),
)
NOMI_RUOLO = dict(RUOLI)


def _norm(v) -> str:
    return " ".join(str(v or "").split()).lower()


def valida(dest: str) -> bool:
    dest = str(dest or "")
    if dest.startswith("ruolo:"):
        return dest[6:] in NOMI_RUOLO
    if dest.startswith("persona:"):
        return dest[8:].isdigit()
    return False


def scelta_attiva(row: dict, info: dict | None) -> str:
    """La scelta del capocommessa se vale ancora (stesso avanzamento), altrimenti ""."""
    info = info or {}
    dest = str(info.get("passa_a") or "")
    if not dest or not valida(dest):
        return ""
    if _norm(row.get("avanzamento")) != _norm(info.get("passa_a_avanzamento")):
        return ""
    return dest


def ruolo_da(dest: str) -> str:
    """Il ruolo per ``ruoli_in_carico``: ``"car_op"`` o ``"p:42"``."""
    return f"p:{dest[8:]}" if dest.startswith("persona:") else dest[6:]


def etichetta(dest: str, nome: str = "") -> str:
    if dest.startswith("persona:"):
        return nome or "persona indicata"
    return NOMI_RUOLO.get(dest[6:], "")


def salva(scheda, data: dict, *, avanzamento: str, chiusa: bool, chi: str) -> str:
    """Registra «Poi passa a» dal payload della decisione. Ritorna la destinazione
    da avvisare ("" se non è cambiato niente, se è stata tolta o se l'anomalia si chiude)."""
    if scheda is None or "passa_a" not in data:
        return ""
    dest = str(data.get("passa_a") or "").strip()
    if chiusa or not valida(dest):
        dest = ""
    nome = ""
    if dest.startswith("persona:"):
        from .incaricati import persona

        p = persona(dest[8:])
        if not p:
            dest = ""
        else:
            nome = p.get("nome") or ""
    stessa = (dest == scheda.passa_a and _norm(avanzamento) == _norm(scheda.passa_a_avanzamento))
    if stessa:
        return ""
    scheda.passa_a = dest
    scheda.passa_a_nome = nome[:200]
    scheda.passa_a_avanzamento = (avanzamento or "")[:100] if dest else ""
    scheda.passa_a_il = timezone.now() if dest else None
    scheda.passa_a_da = (chi or "")[:200] if dest else ""
    scheda.save(update_fields=["passa_a", "passa_a_nome", "passa_a_avanzamento", "passa_a_il", "passa_a_da",
                               "updated_at"])
    return dest


def persone_da_avvisare(dest: str, row: dict, info: dict | None) -> list[int]:
    """Utenti (id legacy) a cui va l'avviso. La qualità no: la vede in elenco ed è
    già nel riepilogo delle modifiche."""
    if dest.startswith("persona:"):
        return [int(dest[8:])]
    ruolo = dest[6:]
    inc = ((info or {}).get("incaricati") or {}).get(ruolo)
    if inc and inc.get("id"):
        return [int(inc["id"])]
    if ruolo == "controllore":
        try:
            return [int(row["created_by_user_id"])] if row.get("created_by_user_id") else []
        except (TypeError, ValueError):
            return []
    if ruolo in ("cc", "car_op"):
        from .mail_action_service import find_legacy_user_by_name
        from .views import _capo_car_di_op

        capo, car = _capo_car_di_op(str(row.get("ex_op_nominativo") or "").strip())
        u = find_legacy_user_by_name(capo if ruolo == "cc" else car)
        return [int(u.id)] if u else []
    return []


def avvisa(*, local_id: int, dest: str, chi: str, nota: str = "", escludi=None) -> dict:
    """Notifica e mail a chi riceve l'anomalia. Mai bloccante."""
    from . import decisione_qualita as dq
    from .incaricati import avvisa as avvisa_incaricato
    from .qualita_views import _riga

    esito = {"avvisati": 0, "senza_email": 0}
    try:
        row = _riga(local_id)
        if not row:
            return esito
        info = dq.info_per_anomalie([local_id]).get(local_id)
        for uid in persone_da_avvisare(dest, row, info):
            if escludi is not None and uid == escludi:
                continue
            r = avvisa_incaricato(anomalia_id=local_id, op_id=str(row.get("ex_op_nominativo") or "").strip(),
                                  ruolo=ruolo_da(dest), persona_id=uid, chi=chi, nota=nota,
                                  seriale=str(row.get("seriale") or ""), descrizione=str(row.get("descrizione") or ""),
                                  verifica_incarico=False)
            esito["avvisati"] += 1
            if not r.get("email"):
                esito["senza_email"] += 1
    except Exception:
        logger.warning("passa_a: avviso non inviato id=%s", local_id, exc_info=True)
    return esito
