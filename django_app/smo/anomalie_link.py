"""SMO decisa dal capocommessa in Gestione anomalie («+ Crea SMO» sull'anomalia).

- ``prepara``: quello che la finestra «Nuova SMO» propone (P/N dell'OP, programmi già usati, esecutori,
  scadenze, altre anomalie aperte dello stesso OP).
- ``crea``: la SMO nasce in bozza, collegata a una o più anomalie dello stesso OP (``SmoAnomalia``);
  la firma del redattore resta quella della scheda SMO, con il timbro.
- ``per_anomalie``: le SMO di ogni anomalia, per il riquadro e le etichette di Gestione anomalie.
- ``alla_chiusura``: chiusa conforme dal CQU, nelle anomalie ancora aperte si registra l'azione effettuata e
  il capocommessa riceve l'avviso per chiuderle. L'anomalia non si chiude da sola.

Chi crea deve ricoprire un ruolo della casella Redattore (Impostazioni SMO) e poter modificare l'OP in
Gestione anomalie. Le anomalie sono righe della tabella legacy ``anomalie``: qui solo letture con SQL portabile.
"""
from __future__ import annotations

import logging

from django.db import connections, transaction
from django.urls import reverse
from django.utils import timezone

from .models import SchedaModifica as SMO, SmoAnomalia, SmoEvento, nome_utente

logger = logging.getLogger(__name__)
S = SMO.Stato
MAX_ANOMALIE = 50


class Errore(Exception):
    """Richiesta non accettata: il messaggio si mostra all'utente così com'è (``status`` HTTP)."""

    def __init__(self, messaggio: str, status: int = 400):
        super().__init__(messaggio)
        self.status = status


def codice(anomalia_id: int) -> str:
    return f"AN-{int(anomalia_id):05d}"


# ── Letture dalla tabella legacy ────────────────────────────────────────────

def righe(ids) -> dict[int, dict]:
    """``{id: {id, op, seriale, descrizione, chiusa}}`` delle anomalie richieste (quelle che esistono)."""
    ids = sorted({int(i) for i in ids})[:500]
    if not ids:
        return {}
    segnaposti = ", ".join(["%s"] * len(ids))
    with connections["default"].cursor() as cur:
        cur.execute(f"SELECT id, ex_op_nominativo, seriale, descrizione, chiudere FROM anomalie WHERE id IN ({segnaposti})",
                    ids)
        out = {}
        for rid, op, sn, desc, chiudere in cur.fetchall():
            out[int(rid)] = {"id": int(rid), "op": str(op or "").strip(), "seriale": str(sn or "").strip(),
                             "descrizione": str(desc or "").strip(), "chiusa": bool(chiudere)}
    return out


def aperte_dell_op(op: str) -> list[dict]:
    """Anomalie aperte dello stesso OP (per «Vale anche per»)."""
    with connections["default"].cursor() as cur:
        cur.execute("SELECT id, seriale, descrizione FROM anomalie WHERE LOWER(ex_op_nominativo) = LOWER(%s)"
                    " AND COALESCE(chiudere, 0) = 0 ORDER BY seriale, id", [op])
        return [{"id": int(r[0]), "codice": codice(r[0]), "seriale": str(r[1] or ""), "descrizione": str(r[2] or "")}
                for r in cur.fetchall()[:200]]


def pn_dell_op(op: str, anomalia_id: int | None = None) -> str:
    """P/N dell'OP: prima l'istantanea della scheda qualità dell'anomalia, poi ``ordini_produzione``."""
    try:
        from anomalie.quality_models import AnomaliaSchedaQualita

        if anomalia_id:
            pn = (AnomaliaSchedaQualita.objects.filter(anomalia_id=anomalia_id)
                  .values_list("part_number", flat=True).first() or "")
            if pn.strip():
                return pn.strip()
    except Exception:
        logger.warning("SMO da anomalia: scheda qualità %s non letta", anomalia_id, exc_info=True)
    try:
        with connections["default"].cursor() as cur:
            cur.execute("SELECT part_number FROM ordini_produzione WHERE LOWER(title) = LOWER(%s)", [op])
            r = cur.fetchone()
            return str((r or [""])[0] or "").strip()
    except Exception:
        logger.warning("SMO da anomalia: P/N dell'OP %s non letto", op, exc_info=True)
        return ""


def _puo_modificare_op(request, op: str) -> bool:
    from anomalie.views import _can_edit_anomalie_for_op

    return bool(_can_edit_anomalie_for_op(request, op))


def _controlla(request, ids) -> tuple[str, dict[int, dict]]:
    """OP comune e righe; solleva ``Errore`` se le anomalie non vanno bene o se non si può modificare l'OP."""
    from . import services as sv
    from .views import _testo_ruoli

    if not sv.permessi(request).redige:
        raise Errore(_testo_ruoli("REDATTORE"), 403)
    try:
        ids = [int(i) for i in ids][:MAX_ANOMALIE]
    except (TypeError, ValueError):
        raise Errore("Anomalie non valide.")
    if not ids:
        raise Errore("Indica l'anomalia.")
    trovate = righe(ids)
    mancano = [i for i in ids if i not in trovate]
    if mancano:
        raise Errore(f"Anomalia {codice(mancano[0])} non trovata.", 404)
    ops = {r["op"].lower() for r in trovate.values()}
    if len(ops) != 1:
        raise Errore("Una SMO vale per anomalie dello stesso OP.")
    op = trovate[ids[0]]["op"]
    if not _puo_modificare_op(request, op):
        raise Errore("Non puoi decidere sulle anomalie di questo OP.", 403)
    chiuse = [codice(i) for i, r in trovate.items() if r["chiusa"]]
    if chiuse:
        raise Errore(f"{', '.join(chiuse)} è chiusa: riaprila prima di collegarla a una SMO.")
    return op, {i: trovate[i] for i in ids}


# ── Finestra «Nuova SMO» ────────────────────────────────────────────────────

def prepara(request, anomalia_id) -> dict:
    from . import firme
    from . import services as sv
    from . import suggerimenti
    from .models import nome_utente as nome

    op, trovate = _controlla(request, [anomalia_id])
    riga = trovate[int(anomalia_id)]
    pn = pn_dell_op(op, riga["id"])
    scheda = suggerimenti.scheda_pn(pn) if pn else {"denominazione": "", "revisione": "", "smo_aperte": []}
    for s in scheda.get("smo_aperte", []):
        s["url"] = reverse("smo:dettaglio", args=[s.pop("pk")])
    programmi = [p.get("valore") for p in suggerimenti.suggerisci("programma", "", pn)[:15]] if pn else []
    return {
        "anomalia": {"id": riga["id"], "codice": codice(riga["id"]), "seriale": riga["seriale"],
                     "descrizione": riga["descrizione"]},
        "op": op, "pn": pn, "denominazione": scheda.get("denominazione", ""),
        "esponente": (scheda.get("revisione") or "")[:20],
        "programmi": [p for p in programmi if p],
        "esecutori": [{"id": u.pk, "nome": nome(u)} for u in sv.esecutori_possibili()],
        # Da dove arriva l'elenco «Chi esegue» (n.41): i ruoli della casella Esecutore delle Impostazioni SMO.
        "ruoli_esecutore": [r.sigla or r.nome for r in firme.ruoli(firme.C.ESECUTORE)],
        "impostazioni_url": reverse("smo:impostazioni") + "#chi-firma" if sv.permessi(request).impostazioni else "",
        "scadenze": {k: sv.scadenza_proposta(k).strftime("%d/%m") for k in SMO.Priorita.values},
        "altre": [a for a in aperte_dell_op(op) if a["id"] != riga["id"]],
        "smo_aperte_pn": scheda.get("smo_aperte", []),
        # Senza quelle a cui l'anomalia è già collegata.
        "smo_aperte_op": [x for x in aperte_op(op) if codice(riga["id"]) not in x["anomalie"]],
    }


def _motivazione(trovate: dict[int, dict]) -> str:
    righe_txt = [f"{codice(i)} (S/N {r['seriale'] or '—'}): {r['descrizione'] or '(nessuna descrizione)'}"
                 for i, r in trovate.items()]
    return "\n".join(righe_txt)[:4000]


def crea(request, dati: dict) -> SMO:
    """Crea la SMO in bozza dalle anomalie indicate. ``dati`` = JSON della finestra."""
    from . import services as sv
    from .forms import SmoForm

    op, trovate = _controlla(request, [dati.get("anomalia")] + list(dati.get("anche") or []))
    primo = next(iter(trovate))
    pn = pn_dell_op(op, primo)
    if not pn:
        raise Errore("L'OP non ha un P/N: impossibile compilare la SMO.")
    tip = dati.get("tipologie") or []
    esecutore = str(dati.get("esecutore") or "")
    form_dati = {
        "pn": pn, "op_titolo": op[:100], "esponente": str(dati.get("esponente") or "")[:20],
        "denominazione": str(dati.get("denominazione") or "")[:200], "macchina": str(dati.get("macchina") or "")[:100],
        "origine": SMO.Origine.ANOMALIA, "priorita": dati.get("priorita") or SMO.Priorita.NORMALE,
        "programma": str(dati.get("programma") or "")[:120], "revisione_prima": str(dati.get("revisione_prima") or "")[:20],
        "utensili": str(dati.get("utensili") or "")[:300], "ciclo_fasi": str(dati.get("ciclo_fasi") or "")[:200],
        "motivazione": _motivazione(trovate), "descrizione": str(dati.get("descrizione") or "").strip(),
        "metodo_controllo": str(dati.get("metodo_controllo") or "").strip(), "esecutore": esecutore,
    }
    for t in ("attrezzatura", "programma", "ciclo"):
        if t in tip:
            form_dati[f"mod_{t}"] = "on"
    form = SmoForm(form_dati, esecutori=sv.esecutori_possibili())
    if not form.is_valid():
        errori = [str(e) for errs in form.errors.values() for e in errs]
        raise Errore(" ".join(errori) or "Dati non validi.")
    d = dict(form.cleaned_data)
    d["descrizione"] = d["descrizione"] or ""
    if not d["descrizione"].strip():
        raise Errore("Scrivi cosa cambiare.")
    try:
        from anomalie.quality_models import AnomaliaSchedaQualita

        nc_id = (AnomaliaSchedaQualita.objects.filter(anomalia_id__in=list(trovate), nc__isnull=False)
                 .values_list("nc_id", flat=True).first())
        if nc_id:
            d["nc_id"] = nc_id
    except Exception:
        logger.warning("SMO da anomalia: NC delle anomalie non letta", exc_info=True)
    with transaction.atomic():
        smo = sv.crea(d, request.user, emetti=False, request=request)
        for i, r in trovate.items():
            SmoAnomalia.objects.create(smo=smo, anomalia_id=i, op_titolo=r["op"][:100], seriale=r["seriale"][:200],
                                       collegata_da=request.user)
        sv.evento(smo, SmoEvento.Tipo.MODIFICATA, request.user,
                  f"Nata in Gestione anomalie da {', '.join(codice(i) for i in trovate)} (OP {op}).")
    _registro(request, smo, trovate, op)
    return smo


def _registro(request, smo: SMO, trovate: dict[int, dict], op: str) -> None:
    """Registro attività delle anomalie: «SMO creata»."""
    try:
        from anomalie.mail_action_service import log_anomalia_portal_action
        from core.legacy_utils import get_legacy_user

        lu = getattr(request, "legacy_user", None) or get_legacy_user(request.user)
        for i in trovate:
            log_anomalia_portal_action(anomalia_id=i, op_id=op, action="smo_creata", user=request.user,
                                       legacy_user_id=int(lu.id) if lu else None,
                                       user_display=nome_utente(request.user), note=smo.numero,
                                       payload={"smo": smo.numero, "smo_id": smo.pk})
    except Exception:
        logger.warning("SMO %s: registro attività delle anomalie non scritto", smo.pk, exc_info=True)


# ── Riquadro in Gestione anomalie ───────────────────────────────────────────

def _passi(s: SMO) -> list[dict]:
    def p(chiave, label, quando, chi, fatto, attuale):
        return {"chiave": chiave, "label": label, "dettaglio": chi,
                "data": timezone.localtime(quando).isoformat() if quando else "",
                "stato": "fatto" if fatto else ("attuale" if attuale else "da_fare")}

    return [
        p("emessa", "Emessa", s.emessa_il, s.nome_redattore if s.emessa_il else "", bool(s.emessa_il), s.stato == S.BOZZA),
        p("eseguita", "Eseguita", s.eseguita_il, s.nome_eseguita_da or s.nome_esecutore, bool(s.eseguita_il),
          s.stato == S.DA_ESEGUIRE),
        p("verificata", "Verificata CQU", s.verificata_il,
          f"{s.nome_verificata_da} · {s.get_esito_verifica_display().lower()}" if s.verificata_il else "",
          s.stato == S.CHIUSA, s.stato == S.DA_VERIFICARE),
    ]


def per_anomalie(ids) -> dict[int, list[dict]]:
    """``{anomalia_id: [smo]}`` per il payload di Gestione anomalie. Le annullate non compaiono."""
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        return {}
    legami = (SmoAnomalia.objects.filter(anomalia_id__in=ids).exclude(smo__stato=S.ANNULLATA)
              .select_related("smo", "smo__redattore", "smo__esecutore", "smo__eseguita_da", "smo__verificata_da"))
    tutte: dict[int, list[int]] = {}
    for smo_id, aid in SmoAnomalia.objects.filter(smo_id__in={l.smo_id for l in legami}).values_list("smo_id", "anomalia_id"):
        tutte.setdefault(smo_id, []).append(aid)
    out: dict[int, list[dict]] = {}
    for l in legami:
        s = l.smo
        out.setdefault(l.anomalia_id, []).append({
            "id": s.pk, "numero": s.numero, "stato": s.stato, "stato_label": s.get_stato_display(),
            "tipologie": s.tipologie, "programma": s.programma, "esecutore": s.nome_esecutore,
            "scadenza": s.scadenza.strftime("%d/%m") if s.scadenza else "", "scaduta": s.scaduta,
            "conforme": s.stato == S.CHIUSA and s.esito_verifica == SMO.Esito.CONFORME,
            "url": reverse("smo:dettaglio", args=[s.pk]),
            "anomalie": [codice(i) for i in sorted(tutte.get(s.pk, []))],
            "passi": _passi(s),
        })
    return out


# ── Chiusura conforme ───────────────────────────────────────────────────────

def alla_chiusura(smo_id: int) -> int:
    """Azione effettuata nelle anomalie ancora aperte + avviso al capocommessa. Ritorna quante anomalie.

    Una volta sola per anomalia (``chiusura_registrata_il``): una SMO respinta e richiusa non duplica niente.
    """
    smo = SMO.objects.filter(pk=smo_id).select_related("verificata_da").first()
    if smo is None or smo.stato != S.CHIUSA or smo.esito_verifica != SMO.Esito.CONFORME:
        return 0
    legami = list(SmoAnomalia.objects.filter(smo=smo, chiusura_registrata_il__isnull=True))
    if not legami:
        return 0
    trovate = righe([l.anomalia_id for l in legami])
    from anomalie.quality_models import AnomaliaEsito, AnomaliaSchedaQualita

    fatte = 0
    da_avvisare: dict[str, list[int]] = {}
    chi_ha_deciso: dict[str, set] = {}
    for l in legami:
        r = trovate.get(l.anomalia_id)
        l.chiusura_registrata_il = timezone.now()
        l.save(update_fields=["chiusura_registrata_il"])
        if r is None or r["chiusa"]:
            continue
        testo = f"{smo.numero} verificata conforme dal CQU ({smo.nome_verificata_da})."
        if smo.esito_esecuzione:
            testo += f" Eseguito: {smo.esito_esecuzione}"
        esito = AnomaliaEsito.objects.create(
            anomalia_id=l.anomalia_id, tipo=AnomaliaEsito.Tipo.AZIONE,
            azione=f"Modifica {' / '.join(smo.tipologie).lower()} · {smo.numero}"[:100], testo=testo[:4000],
            chiusa=False, utente=smo.verificata_da, utente_display=smo.nome_verificata_da[:200])
        AnomaliaSchedaQualita.objects.filter(anomalia_id=l.anomalia_id).update(azione_effettuata_il=esito.created_at)
        da_avvisare.setdefault(r["op"], []).append(l.anomalia_id)
        if l.collegata_da_id:
            chi_ha_deciso.setdefault(r["op"], set()).add(l.collegata_da)
        fatte += 1
    for op, ids in da_avvisare.items():
        _avvisa_capocommessa(smo, op, ids, chi_ha_deciso.get(op, set()))
    return fatte


def _avvisa_capocommessa(smo: SMO, op: str, ids: list[int], decisori=()) -> None:
    """Notifica al capocommessa delle anomalie (incaricato o quello dell'OP) e a chi ha creato la SMO
    dall'anomalia: l'anomalia la chiude lui."""
    try:
        from urllib.parse import quote

        from anomalie import decisione_qualita as dq
        from anomalie.passa_a import persone_da_avvisare
        from core.notifiche import invia_notifica

        url = f"{reverse('gestione_anomalie_page')}?op={quote(op, safe='')}"
        from .services import _legacy_id

        legacy = {lid for lid in (_legacy_id(u) for u in decisori) if lid}
        try:
            info = dq.info_per_anomalie(ids)
            for i in ids:
                legacy.update(persone_da_avvisare("ruolo:cc", {"id": i, "ex_op_nominativo": op}, info.get(i)))
        except Exception:
            logger.warning("SMO %s: capocommessa dell'OP %s non risolto", smo.pk, op, exc_info=True)
        cod = ", ".join(codice(i) for i in ids)
        msg = f"{smo.numero} chiusa conforme dal CQU: puoi chiudere {cod} (OP {op})"
        for lid in legacy:
            invia_notifica(int(lid), "smo_anomalia_da_chiudere", msg[:500], url)
    except Exception:
        logger.warning("SMO %s: avviso al capocommessa non inviato", smo.pk, exc_info=True)


# ── Riquadro nella scheda SMO ───────────────────────────────────────────────

def per_scheda(request, smo: SMO) -> dict | None:
    """Anomalie da cui nasce la SMO. Il testo si vede solo se si vedono le anomalie dell'OP in Gestione anomalie."""
    legami = list(SmoAnomalia.objects.filter(smo=smo))
    if not legami:
        return None
    from urllib.parse import quote

    op = legami[0].op_titolo
    try:
        from anomalie.views import _can_view_anomalie_for_op

        vede = bool(_can_view_anomalie_for_op(request, op))
    except Exception:
        logger.warning("SMO %s: visibilità delle anomalie non verificata", smo.pk, exc_info=True)
        vede = False
    trovate = {}
    if vede:
        try:
            trovate = righe([l.anomalia_id for l in legami])
        except Exception:
            logger.warning("SMO %s: anomalie collegate non lette", smo.pk, exc_info=True)
    return {
        "op": op, "vede": vede,
        "url": f"{reverse('gestione_anomalie_page')}?op={quote(op, safe='')}" if vede else "",
        "righe": [{"codice": codice(l.anomalia_id), "seriale": l.seriale,
                   "descrizione": (trovate.get(l.anomalia_id) or {}).get("descrizione", ""),
                   "chiusa": (trovate.get(l.anomalia_id) or {}).get("chiusa", False),
                   "esistente": l.anomalia_id in trovate} for l in legami],
    }


# ── Etichette per Gestione SMO e «Le mie attività» ──────────────────────────

def etichetta(codici: list[str], op: str) -> str:
    """«AN-00001, AN-00002 · OP X» (oltre tre codici: «AN-00001 e altre 4»)."""
    if not codici:
        return ""
    testo = ", ".join(codici) if len(codici) <= 3 else f"{codici[0]} e altre {len(codici) - 1}"
    return f"{testo} · OP {op}" if op else testo


def segna(schede) -> list:
    """Aggiunge a ogni SMO ``da_anomalie`` = {"codici", "op", "testo"} (None se non nasce da anomalie). Una query."""
    schede = list(schede)
    if not schede:
        return schede
    per: dict[int, list] = {}
    for smo_id, aid, op in (SmoAnomalia.objects.filter(smo_id__in=[s.pk for s in schede])
                            .order_by("anomalia_id").values_list("smo_id", "anomalia_id", "op_titolo")):
        per.setdefault(smo_id, []).append((aid, op))
    for s in schede:
        righe_s = per.get(s.pk)
        if righe_s:
            codici, op = [codice(a) for a, _ in righe_s], righe_s[0][1]
            s.da_anomalie = {"codici": codici, "op": op, "testo": etichetta(codici, op)}
        else:
            s.da_anomalie = None
    return schede


# ── Collegare un'anomalia a una SMO già aperta dello stesso OP ──────────────

def aperte_op(op: str) -> list[dict]:
    """SMO aperte (bozza, da eseguire, da verificare) già nate da anomalie dello stesso OP."""
    if not op:
        return []
    qs = (SMO.objects.filter(anomalie__op_titolo__iexact=op, stato__in=SMO.STATI_APERTI).distinct()
          .select_related("esecutore").order_by("-anno", "-progressivo")[:20])
    out = []
    for s in segna(qs):
        out.append({"id": s.pk, "numero": s.numero, "stato_label": s.get_stato_display(), "tipologie": s.tipologie,
                    "programma": s.programma, "descrizione": s.descrizione[:120],
                    "anomalie": s.da_anomalie["codici"] if s.da_anomalie else [],
                    "url": reverse("smo:dettaglio", args=[s.pk])})
    return out


def collega(request, smo_id, ids) -> SMO:
    """Aggiunge anomalie aperte dello stesso OP a una SMO aperta nata da anomalie di quell'OP."""
    from . import services as sv

    op, trovate = _controlla(request, ids)
    smo = SMO.objects.filter(pk=smo_id).first() if str(smo_id).isdigit() else None
    if smo is None:
        raise Errore("SMO non trovata.", 404)
    if smo.stato not in SMO.STATI_APERTI:
        raise Errore(f"{smo.numero} è {smo.get_stato_display().lower()}: si collegano solo SMO aperte.")
    if not SmoAnomalia.objects.filter(smo=smo, op_titolo__iexact=op).exists():
        raise Errore(f"{smo.numero} non nasce da anomalie dell'OP {op}.")
    gia = set(SmoAnomalia.objects.filter(smo=smo).values_list("anomalia_id", flat=True))
    nuove = {i: r for i, r in trovate.items() if i not in gia}
    if not nuove:
        raise Errore(f"Già collegata a {smo.numero}.")
    with transaction.atomic():
        for i, r in nuove.items():
            SmoAnomalia.objects.create(smo=smo, anomalia_id=i, op_titolo=r["op"][:100], seriale=r["seriale"][:200],
                                       collegata_da=request.user)
        sv.evento(smo, SmoEvento.Tipo.MODIFICATA, request.user,
                  f"Collegata anche a {', '.join(codice(i) for i in nuove)} (Gestione anomalie).")
    _registro(request, smo, nuove, op)
    return smo
