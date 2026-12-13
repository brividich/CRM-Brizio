"""Decisione qualità e «in carico» per singola anomalia.

Tre blocchi nella gestione dell'anomalia:

1. controllore: la segnalazione (con «Dove sono i pezzi?»);
2. capocommessa: spunte (RDC, segnalare a cliente / terzista / CAR, pezzi precedenti),
   «Segnalato», avanzamento, note e allegati;
3. qualità: numero RDC, «Avanzamento qualità» (lista configurabile), note, allegati,
   «Segnalato» se il capocommessa non l'ha fatto, «Chiudi», «Richiedi info aggiuntive».

``ruoli_in_carico`` dice a chi tocca l'anomalia adesso; ``in_carico_a_me`` lo
confronta con chi guarda. Una sola regola per elenco OP, anomalie e contatori.
"""
from __future__ import annotations

import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

AVANZAMENTO_CHIARIMENTI = "In attesa chiarimenti"
AVANZAMENTI_QUALITA_DEFAULT = ["In attesa", AVANZAMENTO_CHIARIMENTI]
LISTA_AVANZAMENTI_QUALITA = "avanzamenti_qualita"
KEY_CC_PUO_CHIUDERE = "anomalie_cc_puo_chiudere"

RUOLO_CC = "cc"
RUOLO_QUALITA = "qualita"
RUOLO_CONTROLLORE = "controllore"
RUOLO_CAR = "car"
# Richiesta chiusa insieme all'anomalia, senza risposta (chiusura_service).
RUOLO_RISPOSTA_CHIUSURA = "chiusura"
NOMI_RUOLO_RICHIESTA = {"cc": "capocommessa", "controllore": "controllore", "qualita": "qualità"}


def avanzamenti_qualita() -> list[str]:
    """Scelte di «Avanzamento qualità» (Configurazione); «In attesa chiarimenti» c'è sempre.
    Il vuoto («nessuno stato») lo aggiunge la pagina come prima scelta."""
    try:
        from .views import _load_anomalie_lists

        lista = [str(v).strip() for v in (_load_anomalie_lists().get(LISTA_AVANZAMENTI_QUALITA) or []) if str(v).strip()]
    except Exception:
        lista = []
    lista = lista or list(AVANZAMENTI_QUALITA_DEFAULT)
    if AVANZAMENTO_CHIARIMENTI.lower() not in {v.lower() for v in lista}:
        lista.append(AVANZAMENTO_CHIARIMENTI)
    return lista


def cc_puo_chiudere() -> bool:
    """Configurazione: il capocommessa chiude da solo (stato di chiusura o «Chiudi»).
    Spento, chiude solo la qualità (o la regola delle segnalazioni). Acceso di serie."""
    try:
        from core.models import SiteConfig

        raw = str(SiteConfig.get(KEY_CC_PUO_CHIUDERE, "") or "").strip().lower()
    except Exception:
        return True
    return raw not in {"0", "false", "no", "off"}


def salva_cc_puo_chiudere(valore: bool) -> bool:
    from core.models import SiteConfig

    return SiteConfig.set(KEY_CC_PUO_CHIUDERE, "1" if valore else "0",
                          "Anomalie: il capocommessa può chiudere da solo l'anomalia.")


# ── Dati della scheda per molte anomalie ───────────────────────────────────


def info_per_anomalie(ids) -> dict[int, dict]:
    """``{id: info}`` con i dati della scheda e delle richieste aperte che servono
    a ``ruoli_in_carico`` (una query per tabella, mai per riga)."""
    out: dict[int, dict] = {}
    ids = sorted({int(i) for i in ids if i is not None})
    if not ids:
        return out
    try:
        from .automazioni_service import separa_car_scelti
        from .incaricati import per_anomalie as incaricati_per_anomalie
        from .quality_models import AnomaliaRichiestaInfo, AnomaliaSchedaQualita

        for i in range(0, len(ids), 500):
            blocco = ids[i:i + 500]
            for s in AnomaliaSchedaQualita.objects.filter(anomalia_id__in=blocco).values(
                "anomalia_id", "segnala_terzista", "segnala_car", "car_segnalati",
                "segnalato_cliente_il", "segnalato_terzista_il", "segnalato_cliente_ruolo",
                "segnalato_terzista_ruolo", "avanzamento_qualita", "passa_a", "passa_a_avanzamento",
            ):
                out[s["anomalia_id"]] = {
                    "segnala_terzista": bool(s["segnala_terzista"]),
                    "car_assegnati": separa_car_scelti(s["car_segnalati"]) if s["segnala_car"] else [],
                    "segnalato_cliente": s["segnalato_cliente_il"] is not None,
                    "segnalato_terzista": s["segnalato_terzista_il"] is not None,
                    "segnalato_cliente_ruolo": s["segnalato_cliente_ruolo"] or "",
                    "segnalato_terzista_ruolo": s["segnalato_terzista_ruolo"] or "",
                    "avanzamento_qualita": s["avanzamento_qualita"] or "",
                    "passa_a": s["passa_a"] or "",
                    "passa_a_avanzamento": s["passa_a_avanzamento"] or "",
                    "richiesta_aperta": [], "risposta_da_vedere": [], "compiti_aperti": [],
                    "compiti_da_verificare": [], "risposta_cliente": False, "risposta_terzista": False,
                }
            for r in AnomaliaRichiestaInfo.objects.filter(anomalia_id__in=blocco, risposta_il__isnull=True):
                info = out.setdefault(r.anomalia_id, _info_vuota())
                for d in r.destinatari or []:
                    if d not in info["richiesta_aperta"]:
                        info["richiesta_aperta"].append(d)
            # Risposta arrivata e non ancora vista: l'anomalia torna a chi ha chiesto.
            for r in AnomaliaRichiestaInfo.objects.filter(
                    anomalia_id__in=blocco, risposta_il__isnull=False, vista_il__isnull=True,
            ).exclude(risposta_ruolo=RUOLO_RISPOSTA_CHIUSURA):
                info = out.setdefault(r.anomalia_id, _info_vuota())
                ruolo = r.mittente_ruolo or RUOLO_QUALITA
                if ruolo not in info["risposta_da_vedere"]:
                    info["risposta_da_vedere"].append(ruolo)
            from . import flusso

            flusso.completa_info(blocco, out, _info_vuota)
            try:
                for aid, inc in incaricati_per_anomalie(blocco).items():
                    out.setdefault(aid, _info_vuota())["incaricati"] = inc
            except Exception:
                # Tabella degli incaricati non ancora creata (migrazione 0029): regola di serie.
                logger.warning("anomalie: incaricati non letti", exc_info=True)
    except Exception:
        logger.warning("anomalie: dati di «in carico» non letti", exc_info=True)
    return out


def _info_vuota() -> dict:
    return {"segnala_terzista": False, "car_assegnati": [], "segnalato_cliente": False, "segnalato_terzista": False,
            "segnalato_cliente_ruolo": "", "segnalato_terzista_ruolo": "", "avanzamento_qualita": "",
            "richiesta_aperta": [], "incaricati": {}, "passa_a": "", "passa_a_avanzamento": "",
            "risposta_da_vedere": [], "compiti_aperti": [], "compiti_da_verificare": [],
            "risposta_cliente": False, "risposta_terzista": False}


# ── A chi tocca ────────────────────────────────────────────────────────────


def ruoli_in_carico(row: dict, info: dict | None) -> set[str]:
    """Ruoli che hanno l'anomalia in carico adesso.

    - chiusa: nessuno;
    - richiesta di info aperta: chi deve rispondere (capocommessa e/o controllore);
    - «Poi passa a» scelto dal capocommessa con l'avanzamento attuale (``passa_a.py``);
    - altrimenti la tabella «Chi ha in carico l'anomalia» di Configurazione
      (``regole_carico``; di serie: da decidere o «In attesa di ulteriori
      informazioni» → capocommessa, attesa risposta → chi ha segnalato, resto → qualità).
    Il CAR ha in carico anche le anomalie che il capocommessa gli ha segnalato.
    Una persona indicata nella tabella compare come ``p:<utenti.id>``.
    """
    from .regole_carico import destinazione

    if not row or row.get("chiudere"):
        return set()
    info = info or _info_vuota()
    ruoli: set[str] = set()
    if info.get("car_assegnati"):
        ruoli.add(RUOLO_CAR)
    # Compito affidato dopo la risposta del cliente/terzista: tocca a quella persona;
    # fatto il compito, a chi l'ha affidato finché non chiude o ne affida un altro.
    persone = {f"p:{uid}" for uid in (info.get("compiti_aperti") or info.get("compiti_da_verificare") or [])}
    if info.get("richiesta_aperta") or persone:
        return ruoli | set(info.get("richiesta_aperta") or []) | persone
    if info.get("risposta_da_vedere"):
        return ruoli | set(info["risposta_da_vedere"])
    from .passa_a import ruolo_da, scelta_attiva

    scelta = scelta_attiva(row, info)
    if scelta:
        return ruoli | {ruolo_da(scelta)}
    return ruoli | destinazione(row, info)


def chi_sono(request, capo, car_op=None) -> dict:
    """Ruoli di chi guarda su un OP: capocommessa, qualità, id legacy (controllore), nomi."""
    from .views import AnomalieRoleType, _is_referente_rdc, _op_role_codes_da_persone, _request_legacy_user_id, \
        _request_name_norms

    codici = _op_role_codes_da_persone(request, capo, car_op)
    return {
        "cc": AnomalieRoleType.CAPO_COMMESSA in codici,
        "car_op": AnomalieRoleType.CAR in codici,
        "qualita": _is_referente_rdc(request),
        "legacy_id": _request_legacy_user_id(request),
        "nomi": _request_name_norms(request),
    }


def in_carico_a_me(io: dict, row: dict, info: dict | None) -> bool:
    """L'anomalia è in carico a chi guarda (``io`` da ``chi_sono``).

    Un ruolo affidato a un incaricato (``incaricati.py``) tocca solo a lui, non a
    chi lo ricopre di serie."""
    from .incaricati import e_incaricato
    from .views import _chiave_persona

    ruoli = ruoli_in_carico(row, info)
    if not ruoli:
        return False
    affidati = set(((info or {}).get("incaricati") or {}).keys())
    if any(e_incaricato(info, r, io.get("legacy_id")) for r in ruoli & affidati):
        return True
    ruoli = ruoli - affidati
    if RUOLO_CC in ruoli and io.get("cc"):
        return True
    if "car_op" in ruoli and io.get("car_op"):
        return True
    legacy = io.get("legacy_id")
    if legacy is not None and f"p:{legacy}" in ruoli:
        return True
    if RUOLO_QUALITA in ruoli and io.get("qualita"):
        return True
    if RUOLO_CONTROLLORE in ruoli and io.get("legacy_id") is not None:
        try:
            if int(row.get("created_by_user_id") or 0) == int(io["legacy_id"]):
                return True
        except (TypeError, ValueError):
            pass
    if RUOLO_CAR in ruoli and io.get("nomi"):
        nomi_car = {_chiave_persona(n) for n in (info or {}).get("car_assegnati") or []}
        if {_chiave_persona(n) for n in io["nomi"]} & nomi_car:
            return True
    return False


# ── Richieste di informazioni ──────────────────────────────────────────────


def richieste_payload(anomalia_id) -> list[dict]:
    from .quality_models import AnomaliaRichiestaInfo

    out = []
    for r in AnomaliaRichiestaInfo.objects.filter(anomalia_id=int(anomalia_id)):
        oggi = timezone.localdate()
        out.append({
            "id": r.pk, "destinatari": r.destinatari or [], "messaggio": r.messaggio,
            "da": r.richiesta_da_display, "il": timezone.localtime(r.created_at).strftime("%d/%m/%Y %H:%M"),
            "aperta": r.aperta, "risposta": r.risposta, "risposta_da": r.risposta_da_display,
            "risposta_il": timezone.localtime(r.risposta_il).strftime("%d/%m/%Y %H:%M") if r.risposta_il else "",
            "mittente_ruolo": r.mittente_ruolo or RUOLO_QUALITA,
            "scadenza": r.scadenza.strftime("%d/%m/%Y") if r.scadenza else "",
            "in_ritardo": bool(r.aperta and r.scadenza and r.scadenza < oggi),
            "solleciti": r.solleciti or 0,
            "da_vedere": bool(r.risposta_il and not r.vista_il and r.risposta_ruolo != RUOLO_RISPOSTA_CHIUSURA),
        })
    return out


def registra_risposta_info(anomalia_id: int, testo: str, *, ruolo: str, chi: str) -> list:
    """Risposta del capocommessa o del controllore alle richieste aperte rivolte a lui.

    Chiuse tutte, l'anomalia torna alla qualità: «In attesa chiarimenti» diventa
    «In attesa». Ritorna le richieste chiuse.
    """
    from .qualita_service import get_or_create_scheda
    from .quality_models import AnomaliaRichiestaInfo, AnomaliaSchedaQualita

    testo = str(testo or "").strip()[:4000]
    if not testo:
        return []
    chiuse = []
    adesso = timezone.now()
    for r in AnomaliaRichiestaInfo.objects.filter(anomalia_id=int(anomalia_id), risposta_il__isnull=True):
        if ruolo not in (r.destinatari or []):
            continue
        r.risposta, r.risposta_da_display, r.risposta_ruolo, r.risposta_il = testo, (chi or "")[:200], ruolo, adesso
        r.save(update_fields=["risposta", "risposta_da_display", "risposta_ruolo", "risposta_il"])
        chiuse.append(r)
    if chiuse and not AnomaliaRichiestaInfo.objects.filter(anomalia_id=int(anomalia_id), risposta_il__isnull=True,
                                                           mittente_ruolo=RUOLO_QUALITA).exists():
        scheda, _ = get_or_create_scheda(int(anomalia_id))
        if scheda is not None and scheda.avanzamento_qualita.strip().lower() == AVANZAMENTO_CHIARIMENTI.lower():
            AnomaliaSchedaQualita.objects.filter(pk=scheda.pk).update(avanzamento_qualita="In attesa", updated_at=adesso)
    return chiuse
