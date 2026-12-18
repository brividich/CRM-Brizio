"""«Modifica OP»: correggere i dati di un OP inserito dal portale.

Lo correggono il controllore che l'ha inserito, il capocommessa dell'OP (anche quello a cui è stato affidato) e
chi è in «Utenti extra autorizzati modifica» o gestisce la Configurazione liste (``views._puo_modifica_op``).

Vale solo per gli OP creati dal portale («+ Nuovo OP» o al primo salvataggio di
un controllo): hanno ``sharepoint_item_id`` negativo e ``created_by`` = nome di
chi li ha creati, scritto da ``views._crea_op_response`` con la stessa regola di
:func:`nome_autore`. Gli OP del gestionale/SharePoint restano fuori: una
sincronizzazione riscriverebbe la correzione.

Si correggono P/N, capocommessa, CAR, fase, collaudo di benestare, note e il
numero dell'OP (causale/anno/numero, stesse regole di «+ Nuovo OP»: ``valida_numero``).
Anomalie, controlli, NC, incarichi, code di notifica, link delle mail e cronologia
sono agganciati al titolo: ``_rinomina_collegati`` li porta tutti sul numero nuovo,
nella stessa transazione. Un numero già usato da un altro OP è rifiutato.

Ogni modifica chiede una motivazione e finisce nell'AuditLog (prima/dopo) e
nella «Cronologia azioni» dell'OP (``AnomaliaActionLog`` con ``anomalia_id=0``).
"""
from __future__ import annotations

import logging
import re

from django.db import connections, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

OP_ITEM_ID_COL = "sharepoint_item_id"
MOTIVAZIONE_MIN = 5

# campo del modulo -> (colonna, etichetta, lunghezza massima)
CAMPI = {
    "pn": ("part_number", "P/N", 200),
    "capocommessa": ("capocomessa", "Capocommessa", 255),
    "car": ("incaricato", "CAR", 255),
}
STATI_BENESTARE = {"aperto": "Aperto", "benestare": "Benestare"}
NUMERO_MAX_CIFRE = 6
_PROPOSTA = re.compile(r"^\s*([A-Za-z]{1,4})\s*[-/ ]\s*(\d{4})\s*[-/ ]\s*(\d{1,%d})" % NUMERO_MAX_CIFRE)


def causali_ammesse() -> list[str]:
    """Causali della Configurazione liste («Causali doc.»), in maiuscolo."""
    try:
        from .views import _load_anomalie_lists

        voci = (_load_anomalie_lists() or {}).get("causali_doc") or []
    except Exception:
        voci = []
    return [str(v).strip().upper() for v in voci if str(v).strip()] or ["OP", "OG"]


def valida_numero(causale, anno, numero) -> str:
    """Titolo ``CAUSALE/ANNO/NUMERO`` o ``ValueError`` con il motivo.

    La causale è una di quelle della Configurazione liste, l'anno quattro cifre plausibili, il numero solo cifre:
    niente P/N, codici cliente o un secondo anno dentro il numero (es. «1729/2026/AW5025»).
    """
    causale = str(causale or "").strip().upper()
    anno = str(anno or "").strip()
    numero = str(numero or "").strip()
    ammesse = causali_ammesse()
    if causale not in ammesse:
        raise ValueError(f"Causale «{causale or '—'}» non prevista: scegli fra {', '.join(ammesse)} (Configurazione liste)")
    oggi = timezone.localdate().year
    if not (re.fullmatch(r"\d{4}", anno) and 2000 <= int(anno) <= oggi + 1):
        raise ValueError(f"Anno «{anno or '—'}» non valido: quattro cifre, fra 2000 e {oggi + 1}")
    if not re.fullmatch(r"\d{1,%d}" % NUMERO_MAX_CIFRE, numero):
        raise ValueError(f"Numero «{numero or '—'}» non valido: solo cifre (al massimo {NUMERO_MAX_CIFRE}), "
                         "senza anno, P/N o codice cliente")
    return f"{causale}/{anno}/{numero}"


def proposta_numero(titolo: str) -> dict:
    """Causale/anno/numero letti dal titolo, anche se scritto male («OP-2026-1491/2026/LCN60004» → OP, 2026, 1491)."""
    m = _PROPOSTA.match(str(titolo or ""))
    if not m:
        return {"causale": "", "anno": "", "numero": ""}
    return {"causale": m.group(1).upper(), "anno": m.group(2), "numero": m.group(3)}


def _txt(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def nome_autore(request) -> str:
    """Nome scritto in ``created_by`` alla creazione dell'OP (stessa regola)."""
    from core.legacy_utils import get_legacy_user

    legacy_user = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
    return _txt(
        (legacy_user.nome if legacy_user else None) or request.user.get_full_name() or request.user.username,
        255,
    )


def _norm(value) -> str:
    return " ".join(str(value or "").split()).casefold()


def is_op_locale(item_id) -> bool:
    try:
        return int(str(item_id or "").strip()) < 0
    except (TypeError, ValueError):
        return False


def op_modificabili_da(request) -> set[str]:
    """``sharepoint_item_id`` degli OP locali creati da chi fa la richiesta."""
    me = _norm(nome_autore(request))
    if not me:
        return set()
    from core.legacy_utils import legacy_table_columns

    if "created_by" not in (legacy_table_columns("ordini_produzione") or set()):
        return set()
    with connections["default"].cursor() as cur:
        cur.execute(f"SELECT {OP_ITEM_ID_COL}, created_by FROM ordini_produzione WHERE created_by IS NOT NULL")
        righe = cur.fetchall()
    return {str(r[0]).strip() for r in righe if is_op_locale(r[0]) and _norm(r[1]) == me}


def leggi_info(in1text: str) -> dict:
    """Scompone ``in1text`` («Fase X | Collaudo benestare: SI | note») nei campi del modulo."""
    fase, note = "", []
    for pezzo in str(in1text or "").split(" | "):
        pezzo = pezzo.strip()
        if not pezzo:
            continue
        if not fase and pezzo.lower().startswith("fase "):
            fase = pezzo[5:].strip()
        elif pezzo.lower().startswith("collaudo benestare:"):
            continue
        else:
            note.append(pezzo)
    return {"fase": fase, "note": " | ".join(note)}


def componi_info(fase: str, benestare: bool, note: str) -> str:
    pezzi = []
    if fase:
        pezzi.append(f"Fase {fase}")
    if benestare:
        pezzi.append("Collaudo benestare: SI")
    if note:
        pezzi.append(note)
    return _txt(" | ".join(pezzi), 255)


def riga_op(item_id) -> dict | None:
    from core.legacy_utils import legacy_table_columns

    cols = legacy_table_columns("ordini_produzione") or set()
    scelte = [c for c in ("id", OP_ITEM_ID_COL, "title", "part_number", "capocomessa", "incaricato", "stato",
                          "in1text", "created_by") if c in cols]
    with connections["default"].cursor() as cur:
        cur.execute(f"SELECT {', '.join(scelte)} FROM ordini_produzione WHERE {OP_ITEM_ID_COL} = %s",
                    [str(item_id).strip()])
        row = cur.fetchone()
    return dict(zip(scelte, row, strict=True)) if row else None


def dati_modulo(row: dict) -> dict:
    """Valori correnti dell'OP come li mostra il popup."""
    info = leggi_info(row.get("in1text") or "")
    stato = str(row.get("stato") or "").strip()
    titolo = str(row.get("title") or "")
    numero = proposta_numero(titolo)
    return {
        "item_id": str(row.get(OP_ITEM_ID_COL) or ""),
        "op_id": titolo,
        "causale": numero["causale"],
        "anno": numero["anno"],
        "numero": numero["numero"],
        # Il titolo com'è non segue lo schema CAUSALE/ANNO/NUMERO: il popup lo segnala.
        "numero_da_correggere": f"{numero['causale']}/{numero['anno']}/{numero['numero']}" != titolo,
        "pn": row.get("part_number") or "",
        "capocommessa": row.get("capocomessa") or "",
        "car": row.get("incaricato") or "",
        "fase": info["fase"],
        "note": info["note"],
        "benestare": stato.lower() == "benestare",
        # Il benestare si cambia solo fra «Aperto» e «Benestare»: altri stati restano.
        "benestare_modificabile": stato.lower() in STATI_BENESTARE or not stato,
    }


def puo_modificare(request, row: dict | None) -> bool:
    if not row or not is_op_locale(row.get(OP_ITEM_ID_COL)):
        return False
    me = _norm(nome_autore(request))
    return bool(me) and _norm(row.get("created_by")) == me


def applica(request, row: dict, dati: dict) -> dict:
    """Valida e scrive la modifica. ``{"modifiche": [...], "op": {...}}`` o ``ValueError``."""
    from core.legacy_utils import legacy_table_columns

    motivazione = _txt(dati.get("motivazione"), 500)
    if len(motivazione) < MOTIVAZIONE_MIN:
        raise ValueError("Scrivi il motivo della modifica")
    prima = dati_modulo(row)
    dopo = dict(prima)
    for campo, (_col, etichetta, limite) in CAMPI.items():
        if campo in dati:
            dopo[campo] = _txt(dati.get(campo), limite)
            if not dopo[campo]:
                raise ValueError(f"{etichetta} obbligatorio")
    if "fase" in dati:
        dopo["fase"] = _txt(dati.get("fase"), 30)
    if "note" in dati:
        dopo["note"] = _txt(dati.get("note"), 180)
    if "benestare" in dati and prima["benestare_modificabile"]:
        dopo["benestare"] = bool(dati.get("benestare"))
    titolo_nuovo = prima["op_id"]
    if any(k in dati for k in ("causale", "anno", "numero")):
        candidato = valida_numero(dati.get("causale"), dati.get("anno"), dati.get("numero"))
        if candidato != prima["op_id"]:
            titolo_nuovo = candidato
            gia = numero_usato(candidato, escludi_item=prima["item_id"])
            if gia:
                raise ValueError(f"Il numero {candidato} è già usato ({gia}): scegli un altro numero")
    dopo["op_id"] = titolo_nuovo

    etichette = {"op_id": "Numero OP", "pn": "P/N", "capocommessa": "Capocommessa", "car": "CAR", "fase": "Fase", "note": "Note",
                 "benestare": "Collaudo di benestare"}
    modifiche = []
    for campo, etichetta in etichette.items():
        if prima[campo] != dopo[campo]:
            if campo == "benestare":
                da, a = ("Sì" if prima[campo] else "No"), ("Sì" if dopo[campo] else "No")
            else:
                da, a = prima[campo] or "—", dopo[campo] or "—"
            modifiche.append({"campo": campo, "etichetta": etichetta, "da": da, "a": a})
    if not modifiche:
        raise ValueError("Nessun dato cambiato")

    cols = legacy_table_columns("ordini_produzione") or set()
    valori = {col: dopo[campo] for campo, (col, _e, _l) in CAMPI.items()}
    if titolo_nuovo != prima["op_id"]:
        valori["title"] = titolo_nuovo
    valori["in1text"] = componi_info(dopo["fase"], dopo["benestare"], dopo["note"])
    if prima["benestare_modificabile"] and prima["benestare"] != dopo["benestare"]:
        valori["stato"] = "Benestare" if dopo["benestare"] else "Aperto"
    stato = valori.get("stato") or row.get("stato") or ""
    valori["modified_by"] = nome_autore(request)
    valori = {c: v for c, v in valori.items() if c in cols}
    set_sql = [f"{c} = %s" for c in valori]
    params = list(valori.values())
    if "modified_datetime" in cols:
        adesso = "CURRENT_TIMESTAMP" if connections["default"].vendor == "sqlite" else "SYSUTCDATETIME()"
        set_sql.append(f"modified_datetime = {adesso}")
    with transaction.atomic(using="default"):
        with connections["default"].cursor() as cur:
            cur.execute(
                f"UPDATE ordini_produzione SET {', '.join(set_sql)} WHERE {OP_ITEM_ID_COL} = %s",
                params + [prima["item_id"]],
            )
        collegati = _rinomina_collegati(prima["op_id"], titolo_nuovo) if titolo_nuovo != prima["op_id"] else {}
    return {"collegati": collegati, "modifiche": modifiche, "motivazione": motivazione, "prima": prima, "dopo": dopo, "stato": stato}


def testo_modifiche(modifiche: list[dict]) -> str:
    return "; ".join(f"{m['etichetta']}: {m['da']} → {m['a']}" for m in modifiche)


def numero_usato(titolo: str, *, escludi_item: str = "") -> str:
    """Dove il titolo è già usato da un altro OP ("" se libero): ordini, anomalie, controlli."""
    from .quality_models import AnomaliaControllo

    with connections["default"].cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM ordini_produzione WHERE UPPER(title) = UPPER(%s) AND {OP_ITEM_ID_COL} <> %s",
                    [titolo, str(escludi_item)])
        if cur.fetchone()[0]:
            return "c'è già un OP con questo numero"
        cur.execute("SELECT COUNT(*) FROM anomalie WHERE UPPER(ex_op_nominativo) = UPPER(%s)", [titolo])
        if cur.fetchone()[0]:
            return "ci sono anomalie registrate su questo numero"
    if AnomaliaControllo.objects.filter(op_id__iexact=titolo).exists():
        return "c'è un controllo aperto su questo numero"
    from .mail_action_models import AnomaliaPendingNotification

    if AnomaliaPendingNotification.objects.filter(op_id__iexact=titolo).exists():
        return "c'è un riepilogo mail in coda su questo numero"
    return ""


def _rinomina_collegati(vecchio: str, nuovo: str) -> dict:
    """Porta sul numero nuovo tutto ciò che è agganciato al titolo dell'OP. ``{tabella: righe}``.

    Va chiamata dentro la transazione dell'UPDATE di ``ordini_produzione``.
    """
    from .mail_action_models import (AnomaliaActionLog, AnomaliaMailActionToken, AnomaliaOpSilenziata,
                                     AnomaliaPendingNotification)
    from .mail_log_models import AnomalieEmailLog
    from .conversazione_models import AnomaliaLettura, AnomaliaMessaggio
    from .incaricati import op_key
    from .quality_models import (AnomaliaAffidataInAttesa, AnomaliaControllo, AnomaliaNC, AnomaliaOpIncaricato,
                                 AnomaliaSchedaQualita)

    out = {}
    with connections["default"].cursor() as cur:
        cur.execute("UPDATE anomalie SET ex_op_nominativo = %s WHERE UPPER(ex_op_nominativo) = UPPER(%s)", [nuovo, vecchio])
        out["anomalie"] = cur.rowcount
    for nome, qs, campi in (
        ("nc", AnomaliaNC.objects.filter(op_titolo__iexact=vecchio), {"op_titolo": nuovo}),
        ("schede_qualita", AnomaliaSchedaQualita.objects.filter(op_titolo__iexact=vecchio), {"op_titolo": nuovo}),
        ("controlli", AnomaliaControllo.objects.filter(op_id__iexact=vecchio), {"op_id": nuovo}),
        ("incaricati", AnomaliaOpIncaricato.objects.filter(op_key=op_key(vecchio)),
         {"op_id": nuovo, "op_key": op_key(nuovo)}),
        ("messaggi", AnomaliaMessaggio.objects.filter(op_key=op_key(vecchio)), {"op_id": nuovo, "op_key": op_key(nuovo)}),
        ("letture_messaggi", AnomaliaLettura.objects.filter(thread=f"o:{op_key(vecchio)}"), {"thread": f"o:{op_key(nuovo)}"}),
        ("mail_in_attesa", AnomaliaAffidataInAttesa.objects.filter(op_key=op_key(vecchio)),
         {"op_id": nuovo, "op_key": op_key(nuovo)}),
        ("cronologia", AnomaliaActionLog.objects.filter(op_id__iexact=vecchio), {"op_id": nuovo}),
        ("silenziati", AnomaliaOpSilenziata.objects.filter(op_id__iexact=vecchio), {"op_id": nuovo}),
        ("mail_inviate", AnomalieEmailLog.objects.filter(op_id__iexact=vecchio), {"op_id": nuovo}),
    ):
        out[nome] = qs.update(**campi)
    for nome, model in (("link_mail", AnomaliaMailActionToken), ("riepiloghi", AnomaliaPendingNotification)):
        n = model.objects.filter(op_id__iexact=vecchio).update(op_id=nuovo)
        model.objects.filter(op_nominativo__iexact=vecchio).update(op_nominativo=nuovo)
        out[nome] = n
    return {k: v for k, v in out.items() if v}
