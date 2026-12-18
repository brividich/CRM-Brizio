"""Fasi di controllo di uno stesso OP: caporeparto della fase e misure delle fasi precedenti.

Un OP si controlla più volte (fase 60, fase 100, collaudo finale), anche con controllori
diversi: ogni controllo (``AnomaliaControllo``) ha la sua fase e le sue anomalie. Fra una
fase e l'altra può cambiare il caporeparto (CAR): ``car_legacy_id``/``car_nome`` sul
controllo. Vuoti = il CAR dell'OP, come per tutte le segnalazioni di prima.

Il CAR di fase vale solo per le anomalie di quella fase. Compare come incaricato del ruolo
``car_op`` (``incaricati.per_anomalie``, voce con ``"fase"``): «In carico», «Poi passa a» e
gli avvisi della conversazione lo trovano senza regole a parte. Un incaricato scelto a mano
sulla singola anomalia prevale. Per le mail vedi ``destinatari_op``.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def chiave(fase) -> str:
    """Stessa fase anche con maiuscole e spazi diversi."""
    return " ".join(str(fase or "").split()).casefold()


# ── Caporeparto della fase ─────────────────────────────────────────────────


def risolvi_car(nome, op_id: str = "", car_op: str | None = None) -> tuple[int | None, str, str]:
    """``(utenti.id, nome, errore)`` del CAR scelto. Vuoto o uguale al CAR dell'OP: ``(None, "", "")``.

    Si accettano il CAR dell'OP e i capi reparto di Configurazione, con un utente del portale:
    senza utente non avrebbe né «In carico» né mail."""
    from core.naming import chiave_persona

    from .mail_action_service import find_legacy_user_by_name
    from .views import _capo_car_di_op, _load_anomalie_lists

    nome = " ".join(str(nome or "").split())[:200]
    if not nome:
        return None, "", ""
    if car_op is None:
        car_op = _capo_car_di_op(op_id)[1]
    if car_op and chiave_persona(nome) == chiave_persona(car_op):
        return None, "", ""
    capi = _load_anomalie_lists().get("capi_reparto") or []
    scelto = next((str(c) for c in capi if chiave_persona(c) == chiave_persona(nome)), "")
    if not scelto:
        return None, "", f"{nome} non è fra i capi reparto di Configurazione"
    utente = find_legacy_user_by_name(scelto)
    if utente is None:
        return None, "", f"{scelto} non è collegato a un utente del portale: scegli un altro caporeparto"
    return int(utente.id), scelto, ""


def _voce(c: dict) -> dict:
    return {"id": c["controllo__car_legacy_id"], "nome": c["controllo__car_nome"], "da": c["controllo__operatore_display"],
            "il": "", "nota": "", "fase": c["fase"] or c["controllo__fase"]}


def car_per_anomalie(ids) -> dict[int, dict]:
    """``{anomalia_id: voce}`` per le anomalie nate in una fase con un CAR suo."""
    from .quality_models import AnomaliaSegnalazioneMeta

    out: dict[int, dict] = {}
    ids = sorted({int(i) for i in ids if i is not None})
    for i in range(0, len(ids), 500):
        for c in AnomaliaSegnalazioneMeta.objects.filter(
            anomalia_id__in=ids[i:i + 500], controllo__car_legacy_id__isnull=False,
        ).values("anomalia_id", "fase", "controllo__fase", "controllo__car_legacy_id", "controllo__car_nome",
                 "controllo__operatore_display"):
            out[c["anomalia_id"]] = _voce(c)
    return out


def op_della_persona(legacy_id) -> set[str]:
    """Titoli OP (minuscoli) con anomalie di una fase di cui questa persona è il CAR."""
    from .quality_models import AnomaliaControllo

    if legacy_id is None:
        return set()
    return {str(op or "").strip().lower() for op in AnomaliaControllo.objects.filter(
        car_legacy_id=int(legacy_id), blocchi__isnull=False).values_list("op_id", flat=True)} - {""}


def _controlli_con_car(op_id) -> bool:
    from .quality_models import AnomaliaControllo

    return AnomaliaControllo.objects.filter(op_id__iexact=str(op_id or "").strip(), car_legacy_id__isnull=False).exists()


def testo_car(op_id, car: str) -> str:
    """Il CAR dell'OP o, se le fasi ne hanno di diversi, «60: Rossi · 100: Bianchi» (report, NC)."""
    from .quality_models import AnomaliaControllo

    try:
        if not _controlli_con_car(op_id):
            return car or ""
        per_fase: dict[str, tuple[str, list[str]]] = {}
        for fase, nome in AnomaliaControllo.objects.filter(
            op_id__iexact=str(op_id).strip(), blocchi__isnull=False,
        ).order_by("id").distinct().values_list("fase", "car_nome"):
            nomi = per_fase.setdefault(chiave(fase), (" ".join(str(fase or "").split()), []))[1]
            if (nome or car) and (nome or car) not in nomi:
                nomi.append(nome or car)
        if not per_fase:
            return car or ""
        return " · ".join(f"{fase}: {', '.join(nomi) or '—'}" for fase, nomi in per_fase.values())
    except Exception:
        logger.warning("fasi: CAR delle fasi non letti op=%s", op_id, exc_info=True)
        return car or ""


# ── Destinatari delle mail ─────────────────────────────────────────────────


def con_car(recs: list[dict], voci: list[dict], *, tieni_car_op: bool = False) -> list[dict]:
    """Destinatari dell'OP con i CAR delle fasi al posto (o accanto) del CAR dell'OP."""
    from .automazioni_service import contatto_operatore

    if not voci:
        return recs
    out = [r for r in recs if r.get("role") != "CAR" or tieni_car_op]
    visti = {str(r.get("email") or "").lower() for r in out}
    for voce in voci:
        email, nome = contatto_operatore(voce["id"])
        if not email:
            logger.info("fasi: nessuna email per il CAR di fase id=%s", voce["id"])
            continue
        if email.lower() not in visti:
            visti.add(email.lower())
            out.append({"email": email, "display": nome or voce.get("nome") or email, "role": "CAR"})
    return out


def destinatari_op(op_id, ids=None) -> list[dict]:
    """CC e CAR a cui scrivere per queste anomalie dell'OP (``None`` = quelle aperte).

    Il CAR dell'OP resta se almeno un'anomalia è di una fase senza un CAR suo."""
    from automazioni.services import _resolve_op_recipients

    recs = _resolve_op_recipients(op_id) or []
    try:
        if not _controlli_con_car(op_id):
            return recs
        if ids is None:
            from .incaricati import anomalie_op

            righe = anomalie_op(op_id)
            ids = [r["id"] for r in righe if not r.get("chiudere")] or [r["id"] for r in righe]
        ids = {int(i) for i in ids if i is not None}
        voci = car_per_anomalie(ids)
        uniche = list({v["id"]: v for v in voci.values()}.values())
        return con_car(recs, uniche, tieni_car_op=len(voci) < len(ids))
    except Exception:
        logger.warning("fasi: CAR di fase non applicati op=%s", op_id, exc_info=True)
        return recs


# ── Misura della fase precedente ───────────────────────────────────────────


def _chiave_misura(m: dict) -> tuple | None:
    """La stessa quota fra due fasi: la quota del report CMM o, scritta a mano, stesso nome e
    stesso punto. Senza nome né punto non si può dire che sia la stessa: niente confronto."""
    legame = m.get("cmm") if isinstance(m.get("cmm"), dict) else {}
    if legame.get("q"):
        return ("cmm", str(legame["q"]))
    nome, dove = chiave(m.get("nome")), chiave(m.get("dove"))
    return ("mano", m.get("car") or "", nome, dove) if nome or dove else None


def segna_misure_precedenti(righe: list[dict], dettagli: dict[int, dict]) -> None:
    """``misure_prima``: per ogni misura dell'anomalia il valore della stessa quota, sugli stessi
    S/N, nell'ultima fase precedente (``{"fase", "ril", "local_id"}``, ``None`` se non c'è)."""
    from .seriali import espandi_voce

    note: dict[tuple, list[dict]] = {}
    pronte = []
    for r in righe:
        misure = (dettagli.get(r.get("local_id")) or {}).get("misure") or []
        if not misure or not r.get("fase") or not r.get("controllo_data"):
            continue
        sn = frozenset(t.lower() for v in r.get("seriali_coinvolti") or [] for t in espandi_voce(v))
        if not sn:
            continue
        pronte.append((r, sn, misure))
        for m in misure:
            k = _chiave_misura(m)
            if k and m.get("ril"):
                note.setdefault((sn, k), []).append({"fase": r["fase"], "ril": m["ril"], "local_id": r["local_id"],
                                                    "_il": r["controllo_data"]})
    for r, sn, misure in pronte:
        prima = []
        for m in misure:
            k = _chiave_misura(m)
            altre = [x for x in note.get((sn, k), []) if chiave(x["fase"]) != chiave(r["fase"])
                     and x["_il"] < r["controllo_data"]] if k and m.get("ril") else []
            x = max(altre, key=lambda y: y["_il"]) if altre else None
            prima.append({c: x[c] for c in ("fase", "ril", "local_id")} if x else None)
        if any(prima):
            r["misure_prima"] = prima
