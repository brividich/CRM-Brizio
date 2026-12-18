"""Incaricato per singola anomalia: chi ha in carico un ruolo al posto di quello di serie.

Di serie l'anomalia è in carico per ruolo (``decisione_qualita.ruoli_in_carico``):
capocommessa dell'OP, qualità (referenti RDC), controllore (chi l'ha inserita), CAR
segnalati. Capocommessa, CAR e amministratori possono affidare un ruolo a una
persona precisa: da quel momento quel ruolo, su quell'anomalia, tocca solo a lei
(«In carico a me», elenco OP, contatori, richieste di informazioni, mail).

Salvato in ``AnomaliaIncaricato`` (una riga per anomalia e ruolo). In memoria::

    {"cc": {"id": <utenti.id>, "nome": "ROSSI MARIO", "da": "...", "il": "dd/mm/aaaa hh:mm", "nota": "..."}}

Togliere l'incaricato riporta il ruolo alla regola di serie.

Il capocommessa si può cambiare anche su tutto l'OP (``AnomaliaOpIncaricato``):
vale per tutte le sue anomalie, anche quelle che si apriranno, e per le mail
dell'OP (``automazioni.services._resolve_op_recipients``). In memoria compare
come l'incaricato della singola anomalia, con ``"op": True``; una scelta fatta
sulla singola anomalia prevale su quella dell'OP.
"""
from __future__ import annotations

from anomalie.avvisi import invia_notifica as _invia_notifica
import logging

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

RUOLI = ("cc", "qualita", "controllore", "car", "car_op")
NOMI_RUOLO = {"cc": "capocommessa", "qualita": "qualità", "controllore": "controllore", "car": "CAR segnalato",
              "car_op": "CAR dell'OP"}
# Ordine con cui si sceglie il ruolo «principale» che ha l'anomalia adesso.
PRIORITA = ("cc", "qualita", "controllore", "car_op", "car")


def ruolo_valido(ruolo: str) -> bool:
    return ruolo in RUOLI or (ruolo.startswith("p:") and ruolo[2:].isdigit() and len(ruolo) <= 16)


def nome_ruolo(ruolo: str) -> str:
    return NOMI_RUOLO.get(ruolo) or ("persona indicata" if ruolo.startswith("p:") else ruolo)


def ruolo_attuale(ruoli) -> str:
    """Il ruolo che ha l'anomalia adesso: «Cambia incaricato» lo passa alla persona scelta."""
    ruoli = set(ruoli or ())
    for r in PRIORITA:
        if r in ruoli:
            return r
    persone = sorted(r for r in ruoli if r.startswith("p:"))
    return persone[0] if persone else ""


def per_anomalie(ids) -> dict[int, dict]:
    """``{anomalia_id: {ruolo: {...}}}`` per molte anomalie (una query, più una se
    qualche OP ha un incaricato su tutto l'OP)."""
    from .quality_models import AnomaliaIncaricato

    out: dict[int, dict] = {}
    ids = sorted({int(i) for i in ids if i is not None})
    for i in range(0, len(ids), 500):
        for x in AnomaliaIncaricato.objects.filter(anomalia_id__in=ids[i:i + 500]):
            if ruolo_valido(x.ruolo):
                out.setdefault(x.anomalia_id, {})[x.ruolo] = _voce(x)
    if ids:
        try:
            _aggiungi_da_op(ids, out)
        except Exception:
            # Tabella degli incaricati dell'OP non ancora creata (migrazione 0031).
            logger.warning("incaricati: incaricati degli OP non letti", exc_info=True)
        try:
            from .fasi import car_per_anomalie

            # CAR della fase in cui l'anomalia è nata, se diverso da quello dell'OP.
            for aid, voce in car_per_anomalie(ids).items():
                out.setdefault(aid, {}).setdefault("car_op", voce)
        except Exception:
            logger.warning("incaricati: CAR delle fasi non letti", exc_info=True)
    return out


def _aggiungi_da_op(ids: list[int], out: dict[int, dict]) -> None:
    """Le anomalie di un OP con incaricato su tutto l'OP lo ereditano, se non ne
    hanno uno proprio per quel ruolo."""
    mappa = op_map()
    if not mappa:
        return
    voluti = set(ids)
    for aid, titolo in _anomalie_degli_op(list(mappa)):
        if aid not in voluti:
            continue
        for ruolo, voce in (mappa.get(titolo) or {}).items():
            out.setdefault(aid, {}).setdefault(ruolo, voce)


def op_key(op_id) -> str:
    return str(op_id or "").strip().lower()[:200]


def op_map() -> dict[str, dict]:
    """``{titolo OP minuscolo: {ruolo: {..., "op": True}}}`` (tabella piccola: una query)."""
    from .quality_models import AnomaliaOpIncaricato

    out: dict[str, dict] = {}
    for x in AnomaliaOpIncaricato.objects.all():
        if ruolo_valido(x.ruolo):
            out.setdefault(x.op_key, {})[x.ruolo] = {**_voce(x), "op": True}
    return out


def per_op(op_id) -> dict:
    """``{ruolo: {...}}`` affidati su tutto l'OP."""
    from .quality_models import AnomaliaOpIncaricato

    try:
        return {x.ruolo: {**_voce(x), "op": True}
                for x in AnomaliaOpIncaricato.objects.filter(op_key=op_key(op_id)) if ruolo_valido(x.ruolo)}
    except Exception:
        logger.warning("incaricati: incaricati dell'OP non letti", exc_info=True)
        return {}


_OP_SQL = "LOWER(LTRIM(RTRIM(CAST(ex_op_nominativo AS NVARCHAR(200)))))"


def _anomalie_degli_op(chiavi: list[str]) -> list[tuple[int, str]]:
    """(id, titolo OP minuscolo) delle anomalie di questi OP."""
    from .views import _fetch_all_dict

    out = []
    for i in range(0, len(chiavi), 200):
        blocco = chiavi[i:i + 200]
        for r in _fetch_all_dict(
                f"SELECT id, ex_op_nominativo FROM anomalie WHERE {_OP_SQL} IN ({','.join(['%s'] * len(blocco))})",
                blocco):
            if r.get("id") is not None:
                out.append((int(r["id"]), op_key(r.get("ex_op_nominativo"))))
    return out


def anomalie_op(op_id) -> list[dict]:
    """Anomalie dell'OP (aperte e chiuse) con S/N e descrizione."""
    from .views import _fetch_all_dict, legacy_table_columns

    cols = legacy_table_columns("anomalie") or set()
    voluti = [c for c in ("id", "seriale", "descrizione", "chiudere") if c in cols]
    return _fetch_all_dict(f"SELECT {', '.join(voluti)} FROM anomalie WHERE {_OP_SQL} = %s ORDER BY id",
                           [op_key(op_id)])


def _voce(x) -> dict:
    return {"id": x.legacy_user_id, "nome": x.nome, "da": x.assegnato_da, "nota": x.nota,
            "il": timezone.localtime(x.assegnato_il).strftime("%d/%m/%Y %H:%M") if x.assegnato_il else ""}


def e_incaricato(info: dict | None, ruolo: str, legacy_id) -> bool:
    inc = (info or {}).get("incaricati") or {}
    if ruolo not in inc or legacy_id is None:
        return False
    try:
        return int(inc[ruolo]["id"]) == int(legacy_id)
    except (TypeError, ValueError, KeyError):
        return False


# ── Persone ────────────────────────────────────────────────────────────────


def persone(ruolo: str) -> list[dict]:
    """Chi si può scegliere: utenti attivi del portale (la qualità solo fra i
    referenti RDC di Configurazione, gli unici che decidono la qualità)."""
    from core import naming
    from core.legacy_models import AnagraficaDipendente, UtenteLegacy

    from .views import _chiave_persona, _load_anomalie_lists

    nomi = {}
    try:
        for d in AnagraficaDipendente.objects.filter(utente__isnull=False).only("nome", "cognome", "utente_id"):
            n = naming.nome_completo(d.nome, d.cognome)
            if n:
                nomi[d.utente_id] = n
        from core.persone_tendine import utenti_legacy_in_forza

        # Attivi e con il rapporto in corso (data_cessazione vuota).
        utenti = list(utenti_legacy_in_forza(UtenteLegacy.objects.only("id", "nome")))
    except Exception:
        logger.warning("incaricati: elenco persone non letto", exc_info=True)
        return []
    out = [{"id": u.id, "nome": nomi.get(u.id) or str(u.nome or "").strip()} for u in utenti]
    out = [p for p in out if p["nome"]]
    if ruolo == "menzione":
        ok = _abilitati(utenti)
        out = [p for p in out if p["id"] in ok]
    if ruolo == "qualita_referenti":
        try:
            ref = {_chiave_persona(v) for v in (_load_anomalie_lists().get("referenti_rdc") or []) if v}
        except Exception:
            ref = set()
        out = [p for p in out if _chiave_persona(p["nome"]) in ref]
    return sorted(out, key=lambda p: naming.chiave_testo(p["nome"]))


def _apre_gestione(u, django_user) -> bool:
    from core.acl_v2 import resolve_acl_access

    try:
        return bool(resolve_acl_access(path="/gestione-anomalie", legacy_user=u, django_user=django_user).get("allowed"))
    except Exception:
        logger.warning("incaricati: accesso a Gestione anomalie non verificato persona=%s", u.id, exc_info=True)
        return False


def _abilitati(utenti) -> set[int]:
    """``utenti.id`` di chi può aprire Gestione anomalie, con la stessa decisione della pagina (10 minuti in cache)."""
    from django.core.cache import cache

    from core.models import Profile

    ok = cache.get("anomalie_abilitati_menzione")
    if ok is None:
        from core.legacy_models import UtenteLegacy

        account = {p.legacy_user_id: p.user for p in Profile.objects.filter(
            legacy_user_id__isnull=False, user__is_active=True).select_related("user")}
        completi = UtenteLegacy.objects.filter(id__in=[u.id for u in utenti])
        ok = [u.id for u in completi if u.id in account and _apre_gestione(u, account[u.id])]
        cache.set("anomalie_abilitati_menzione", ok, 600)
    return set(ok)


def puo_essere_citato(uid) -> bool:
    """Con «@» si avvisa solo chi è abilitato a Gestione anomalie."""
    from core.legacy_models import UtenteLegacy
    from core.models import Profile

    u = UtenteLegacy.objects.filter(pk=int(uid), attivo=True).first()
    p = Profile.objects.filter(legacy_user_id=int(uid), user__is_active=True).select_related("user").first()
    return u is not None and p is not None and _apre_gestione(u, p.user)


def persona(uid) -> dict | None:
    from core import naming
    from core.legacy_models import AnagraficaDipendente, UtenteLegacy

    try:
        u = UtenteLegacy.objects.filter(pk=int(uid), attivo=True).only("id", "nome").first()
    except (TypeError, ValueError):
        return None
    if u is None:
        return None
    d = AnagraficaDipendente.objects.filter(utente_id=u.id).only("nome", "cognome").first()
    nome = (naming.nome_completo(d.nome, d.cognome) if d else "") or str(u.nome or "").strip()
    return {"id": u.id, "nome": nome}


# ── Permessi e OP ──────────────────────────────────────────────────────────


def puo_cambiare_su_op(request, capo, car, op_id=None) -> bool:
    """Amministratori del modulo, capocommessa e CAR dell'OP, e chi ha il capocommessa
    affidato su tutto l'OP: su tutte le sue anomalie."""
    from core.acl import user_can_modulo_action

    from .models import AnomalieRoleType
    from .views import _op_role_codes_da_persone

    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    try:
        if user_can_modulo_action(request, "anomalie", "admin_anomalie"):
            return True
    except Exception:
        logger.exception("puo_cambiare_su_op: errore ignorato")
    if op_id and _incaricato_op_io(request, op_id):
        return True
    return bool(set(_op_role_codes_da_persone(request, capo, car))
                & {AnomalieRoleType.CAPO_COMMESSA, AnomalieRoleType.CAR})


def _incaricato_op_io(request, op_id) -> bool:
    from .views import _request_legacy_user_id

    me = _request_legacy_user_id(request)
    return me is not None and e_incaricato({"incaricati": per_op(op_id)}, "cc", me)


def puo_cambiare_su_anomalia(request, info: dict | None) -> bool:
    """CAR segnalati e chi ha già l'incarico di capocommessa o CAR di quell'anomalia."""
    from .views import _chiave_persona, _request_legacy_user_id, _request_name_norms

    info = info or {}
    mie = {_chiave_persona(n) for n in _request_name_norms(request)}
    if mie & {_chiave_persona(n) for n in info.get("car_assegnati") or []}:
        return True
    me = _request_legacy_user_id(request)
    if any(e_incaricato(info, r, me) for r in ("cc", "car")):
        return True
    # CAR della fase: come il CAR dell'OP, ma solo sulle anomalie della sua fase.
    car_fase = ((info.get("incaricati") or {}).get("car_op") or {}).get("fase")
    return bool(car_fase) and e_incaricato(info, "car_op", me)


def puo_cambiare(request, row: dict, info: dict | None = None) -> bool:
    from . import decisione_qualita as dq
    from .views import _capo_car_di_op

    op_id = str((row or {}).get("ex_op_nominativo") or "").strip()
    capo, car = _capo_car_di_op(op_id)
    if puo_cambiare_su_op(request, capo, car, op_id):
        return True
    if info is None:
        aid = (row or {}).get("id")
        info = dq.info_per_anomalie([aid]).get(int(aid)) if aid else None
    return puo_cambiare_su_anomalia(request, info)


def incaricato_qualita(request, anomalia_id) -> bool:
    from .views import _request_legacy_user_id

    me = _request_legacy_user_id(request)
    try:
        info = {"incaricati": per_anomalie([anomalia_id]).get(int(anomalia_id)) or {}}
    except Exception:
        return False
    return e_incaricato(info, "qualita", me)


def anomalie_incaricato(legacy_id) -> dict[int, set[str]]:
    """``{anomalia_id: {ruoli}}`` affidati a quell'utente (per visibilità e modifica)."""
    from .quality_models import AnomaliaIncaricato

    out: dict[int, set[str]] = {}
    if legacy_id is None:
        return out
    try:
        for aid, ruolo in AnomaliaIncaricato.objects.filter(legacy_user_id=int(legacy_id)).values_list(
                "anomalia_id", "ruolo"):
            out.setdefault(int(aid), set()).add(ruolo)
    except Exception:
        logger.warning("incaricati: anomalie affidate non lette", exc_info=True)
    return out


def op_incaricato(request, *, ruoli=None) -> set[str]:
    """Titoli OP (minuscoli) con anomalie aperte affidate a chi guarda."""
    from .views import _fetch_all_dict, _request_legacy_user_id

    cache_key = f"_anomalie_op_incaricato_{'-'.join(sorted(ruoli)) if ruoli else 'tutti'}"
    cached = getattr(request, cache_key, None)
    if cached is not None:
        return cached
    me = _request_legacy_user_id(request)
    mie = anomalie_incaricato(me)
    ids = [aid for aid, r in mie.items() if not ruoli or (r & set(ruoli))]
    out: set[str] = set()
    try:
        out |= _op_da_regole(me)
    except Exception:
        logger.warning("incaricati: OP dalla tabella «in carico» non letti", exc_info=True)
    try:
        from .flusso import op_della_persona

        # Compiti affidati dopo la risposta del cliente/terzista: l'OP si deve poter
        # aprire. Solo visibilità: mai quando si chiede un ruolo (lì decide chi modifica).
        if not ruoli:
            out |= op_della_persona(me)
    except Exception:
        logger.warning("incaricati: OP dei compiti non letti", exc_info=True)
    try:
        from .fasi import op_della_persona as op_car_di_fase

        # CAR di una fase: vede l'OP come il CAR dell'OP.
        if not ruoli or "car_op" in ruoli:
            out |= op_car_di_fase(me)
    except Exception:
        logger.warning("incaricati: OP delle fasi non letti", exc_info=True)
    if me is not None:
        try:
            from .quality_models import AnomaliaOpIncaricato

            out |= {k for k, r in AnomaliaOpIncaricato.objects.filter(legacy_user_id=int(me)).values_list(
                "op_key", "ruolo") if not ruoli or r in ruoli}
        except Exception:
            logger.warning("incaricati: OP affidati per intero non letti", exc_info=True)
    for i in range(0, len(ids), 500):
        blocco = ids[i:i + 500]
        try:
            for r in _fetch_all_dict(
                    f"SELECT ex_op_nominativo FROM anomalie WHERE COALESCE(chiudere, 0) = 0 AND id IN "
                    f"({','.join(['%s'] * len(blocco))})", blocco):
                titolo = str(r.get("ex_op_nominativo") or "").strip().lower()
                if titolo:
                    out.add(titolo)
        except Exception:
            logger.warning("incaricati: OP affidati non letti", exc_info=True)
    try:
        setattr(request, cache_key, out)
    except Exception:
        logger.exception("op_incaricato: errore ignorato")
    return out


def _op_da_regole(me) -> set[str]:
    """OP con anomalie aperte che la tabella «Chi ha in carico l'anomalia» dà a
    questa persona (solo se la tabella la nomina: altrimenti nessuna query)."""
    from . import decisione_qualita as dq
    from .regole_carico import persone_destinazione
    from .views import _fetch_all_dict, legacy_table_columns

    if me is None or int(me) not in persone_destinazione():
        return set()
    cols = legacy_table_columns("anomalie") or set()
    voluti = ("id", "ex_op_nominativo", "chiudere", "aprire_rdc", "numero_rdc", "segnalare_cliente",
              "note_capocommessa", "avanzamento")
    righe = _fetch_all_dict(f"SELECT {', '.join(c for c in voluti if c in cols)} FROM anomalie "
                            "WHERE COALESCE(chiudere, 0) = 0")
    info = dq.info_per_anomalie([r["id"] for r in righe if r.get("id") is not None])
    return {str(r.get("ex_op_nominativo") or "").strip().lower() for r in righe
            if f"p:{me}" in dq.ruoli_in_carico(r, info.get(r.get("id")))}


# ── Cambio ─────────────────────────────────────────────────────────────────


def imposta(anomalia_id: int, ruolo: str, nuova: dict | None, *, chi: str, nota: str = ""):
    """Affida ``ruolo`` a ``nuova`` (``{"id", "nome"}``) o, con ``None``, lo riporta
    alla regola di serie. Ritorna ``(prima, dopo)`` come dict o ``None``."""
    from .quality_models import AnomaliaIncaricato

    attuale = AnomaliaIncaricato.objects.filter(anomalia_id=int(anomalia_id), ruolo=ruolo).first()
    prima = _voce(attuale) if attuale is not None else None
    if nuova is None:
        if attuale is not None:
            attuale.delete()
        return prima, None
    x, _ = AnomaliaIncaricato.objects.update_or_create(
        anomalia_id=int(anomalia_id), ruolo=ruolo,
        defaults={"legacy_user_id": int(nuova["id"]), "nome": str(nuova["nome"] or "")[:200],
                  "assegnato_da": str(chi or "")[:200], "nota": str(nota or "")[:500]},
    )
    return prima, _voce(x)


def imposta_op(op_id: str, ruolo: str, nuova: dict | None, *, chi: str, nota: str = ""):
    """Affida ``ruolo`` su tutto l'OP (``None``: torna a chi lo ha di serie). Le scelte
    fatte sulle singole anomalie dell'OP per quel ruolo lasciano il posto: da qui in
    poi l'OP intero è suo. Ritorna ``(prima, dopo, anomalie_ripulite)``."""
    from .quality_models import AnomaliaIncaricato, AnomaliaOpIncaricato

    key = op_key(op_id)
    ids = [int(r["id"]) for r in anomalie_op(op_id) if r.get("id") is not None]
    with transaction.atomic():
        attuale = AnomaliaOpIncaricato.objects.filter(op_key=key, ruolo=ruolo).first()
        prima = _voce(attuale) if attuale is not None else None
        ripulite = 0
        for i in range(0, len(ids), 500):
            ripulite += AnomaliaIncaricato.objects.filter(anomalia_id__in=ids[i:i + 500], ruolo=ruolo).delete()[0]
        if nuova is None:
            if attuale is not None:
                attuale.delete()
            return prima, None, ripulite
        x, _ = AnomaliaOpIncaricato.objects.update_or_create(
            op_key=key, ruolo=ruolo,
            defaults={"op_id": str(op_id or "").strip()[:200], "legacy_user_id": int(nuova["id"]),
                      "nome": str(nuova["nome"] or "")[:200], "assegnato_da": str(chi or "")[:200],
                      "nota": str(nota or "")[:500]},
        )
    return prima, _voce(x), ripulite


def contatto_op_cc(op_id) -> tuple[str, str] | None:
    """(email, nome) del capocommessa affidato su tutto l'OP, o ``None``: le mail
    dell'OP vanno a lui al posto del capocommessa del gestionale."""
    voce = per_op(op_id).get("cc")
    if not voce:
        return None
    from .automazioni_service import contatto_operatore

    email, nome = contatto_operatore(voce["id"])
    return email, nome or voce.get("nome") or ""


def togli_anomalia(anomalia_id: int) -> None:
    from .quality_models import AnomaliaIncaricato

    AnomaliaIncaricato.objects.filter(anomalia_id=int(anomalia_id)).delete()


def nome_di_serie(ruolo: str, row: dict, info: dict | None) -> str:
    """Chi ha il ruolo senza incaricato (per il registro: «prima» e «dopo»)."""
    from .views import _capo_car_di_op

    if ruolo == "cc":
        return _capo_car_di_op(str(row.get("ex_op_nominativo") or "").strip())[0] or "capocommessa dell'OP"
    if ruolo == "qualita":
        return "referenti RDC"
    if ruolo == "car":
        return ", ".join((info or {}).get("car_assegnati") or []) or "CAR segnalati"
    if ruolo == "car_op":
        voce = ((info or {}).get("incaricati") or {}).get("car_op") or {}
        if voce.get("fase"):
            return voce["nome"]
        return _capo_car_di_op(str(row.get("ex_op_nominativo") or "").strip())[1] or "CAR dell'OP"
    if ruolo.startswith("p:"):
        from .regole_carico import nomi_persone

        return nomi_persone().get(ruolo[2:]) or "persona indicata"
    try:
        from .automazioni_service import contatto_operatore

        return contatto_operatore(row.get("created_by_user_id"))[1] or "chi l'ha inserita"
    except Exception:
        return "chi l'ha inserita"


def avvisa_op(*, op_id: str, persona_id: int, chi: str, nota: str = "", righe: list[dict],
              tutto_op: bool) -> dict:
    """Notifica e mail al nuovo capocommessa: tutto l'OP o alcune anomalie. Mai bloccante."""

    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link, op_url
    from .codice import codice_anomalia

    esito = {"mail": False, "email": ""}
    n = len(righe)
    cosa = (f"ti ha affidato come capocommessa l'OP {op_id}" if tutto_op
            else f"ti ha affidato come capocommessa {n} anomali{'a' if n == 1 else 'e'} dell'OP {op_id}")
    try:
        _invia_notifica(legacy_user_id=int(persona_id), tipo="anomalia_da_gestire",
                                messaggio=f"{chi} {cosa}."[:500], url_azione=op_url(op_id))
    except Exception:
        logger.warning("capocommessa OP: notifica non creata op=%s", op_id, exc_info=True)
    email, nome = contatto_operatore(persona_id)
    esito["email"] = email
    if not email:
        return esito
    link = op_portal_link(op_id)
    elenco = [r for r in righe if not r.get("chiudere")] if tutto_op else righe
    rows = [[codice_anomalia(r.get("id")) or "—", str(r.get("seriale") or "—"), str(r.get("descrizione") or "—")[:160]]
            for r in elenco]
    vale = " Vale per tutte le anomalie dell'OP, anche quelle che si apriranno, e per le mail dell'OP." if tutto_op else ""
    lines = [f"{chi} {cosa}.{vale}", ""] + [f"  • {c} · S/N {sn} · {d}" for c, sn, d in rows]
    if nota:
        lines += ["", f"Nota: {nota[:300]}"]
    if link:
        lines += ["", f"Gestione anomalie: {link}"]
    html = _render_mail(
        badge="Capocommessa affidato a te", eyebrow=f"OP {op_id}",
        title=f"OP {op_id}: ora sei tu il capocommessa" if tutto_op else f"OP {op_id}: anomalie affidate a te",
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}{chi} {cosa}.{vale}" + (f" Nota: {nota[:300]}" if nota else ""),
        columns=["ID", "S/N", "Anomalia aperta"], rows=rows or [["—", "—", "Nessuna anomalia aperta"]],
        cta_url=link, cta_label="Apri in Gestione anomalie",
    )
    esito["mail"] = bool(_send(kind="anomalia_incaricato", subject=f"[Novicrom Hub] OP {op_id} — capocommessa affidato a te",
                               lines=lines, html=html, to=[email], op_id=op_id,
                               context={"ruolo": "cc", "tutto_op": tutto_op, "da": chi}))
    return esito


# Le anomalie affidate alla stessa persona sullo stesso OP partono in una mail sola
# quando passano questi minuti senza nuove affidate (controllo ogni minuto nel task
# ``anomalie_pending_notifications``).
MINUTI_ATTESA_MAIL = 10
# Con messaggi che continuano ad arrivare la mail parte comunque dopo questi minuti.
MINUTI_TETTO_MESSAGGI = 60
# Oltre questi invii falliti la riga si abbandona (resta nel registro con l'errore).
MAX_TENTATIVI_MAIL = 5


def avvisa(*, anomalia_id: int, op_id: str, ruolo: str, persona_id: int, chi: str, nota: str = "",
           seriale: str = "", descrizione: str = "", verifica_incarico: bool = True) -> dict:
    """Notifica in-app subito al nuovo incaricato; la mail va in coda e parte unica
    per persona e OP dopo ``MINUTI_ATTESA_MAIL`` minuti senza nuove affidate. Mai bloccante."""

    from .automazioni_service import contatto_operatore, op_url
    from .codice import codice_anomalia
    from .quality_models import AnomaliaAffidataInAttesa

    esito = {"mail": False, "email": "", "mail_in_coda": False, "minuti": MINUTI_ATTESA_MAIL}
    codice = codice_anomalia(anomalia_id) or "—"
    try:
        _invia_notifica(
            legacy_user_id=int(persona_id), tipo="anomalia_da_gestire",
            messaggio=f"OP {op_id}: {chi} ti ha affidato l'anomalia {codice}."[:500],
            url_azione=op_url(op_id),
        )
    except Exception:
        logger.warning("incaricato: notifica non creata id=%s", anomalia_id, exc_info=True)
    email, _nome = contatto_operatore(persona_id)
    esito["email"] = email
    if not email:
        return esito
    # Una riga per anomalia e persona: riaffidarla prima dell'invio aggiorna la riga.
    AnomaliaAffidataInAttesa.objects.filter(
        anomalia_id=int(anomalia_id), legacy_user_id=int(persona_id), inviato_il__isnull=True, messaggio_id__isnull=True,
    ).delete()
    AnomaliaAffidataInAttesa.objects.create(
        legacy_user_id=int(persona_id), op_key=op_key(op_id), op_id=str(op_id or "")[:200],
        anomalia_id=int(anomalia_id), ruolo=str(ruolo or "")[:16], seriale=str(seriale or "")[:200],
        descrizione=str(descrizione or "")[:500], nota=str(nota or "")[:500], da=str(chi or "")[:200],
        verifica_incarico=bool(verifica_incarico),
    )
    esito["mail_in_coda"] = True
    return esito


def _ancora_sua(riga) -> bool:
    """L'anomalia è ancora affidata a quella persona (non riaffidata né tornata di serie)."""
    from .quality_models import AnomaliaIncaricato

    if riga.messaggio_id:
        from .conversazione_avvisi import ancora_da_leggere

        return ancora_da_leggere(riga)
    if not riga.verifica_incarico:
        return True
    return AnomaliaIncaricato.objects.filter(
        anomalia_id=riga.anomalia_id, ruolo=riga.ruolo, legacy_user_id=riga.legacy_user_id,
    ).exists()


def _mail_affidate(persona_id: int, op_id: str, righe: list) -> bool:
    from .automazioni_service import _render_mail, _send, contatto_operatore, op_portal_link
    from .codice import codice_anomalia

    email, nome = contatto_operatore(persona_id)
    if not email:
        return True  # niente indirizzo: non c'è niente da ritentare
    if any(r.messaggio_id for r in righe):
        from .conversazione_avvisi import mail_messaggi

        return mail_messaggi(email=email, nome=nome, op_id=op_id, righe=righe)
    link = op_portal_link(op_id)
    n = len(righe)
    chi = sorted({r.da for r in righe if r.da})
    da = " e ".join(chi) if len(chi) <= 2 else f"{', '.join(chi[:-1])} e {chi[-1]}"
    da = da or "Qualcuno"
    rows = [[codice_anomalia(r.anomalia_id) or "—", r.seriale or "—", (r.descrizione or "—")[:160], r.nota or "—"]
            for r in righe]
    if n == 1:
        subject = f"[Novicrom Hub] OP {op_id} — {rows[0][0]} affidata a te"
        title = f"{rows[0][0]} ora è in carico a te"
        cosa = "ti ha affidato questa anomalia"
    else:
        subject = f"[Novicrom Hub] OP {op_id} — {n} anomalie affidate a te"
        title = f"{n} anomalie dell'OP {op_id} ora sono in carico a te"
        cosa = f"ti {'hanno' if len(chi) > 1 else 'ha'} affidato {n} anomalie"
    lines = [f"{da} {cosa} dell'OP {op_id}: ora {'è' if n == 1 else 'sono'} in carico a te.", ""]
    for c, sn, d, nota in rows:
        lines.append(f"  • {c} · S/N {sn} · {d}")
        if nota != "—":
            lines.append(f"    Nota: {nota[:300]}")
    if link:
        lines += ["", f"Gestione anomalie: {link}"]
    html = _render_mail(
        badge="Anomalia affidata a te" if n == 1 else "Anomalie affidate a te", eyebrow=f"OP {op_id}", title=title,
        intro=f"{'Buongiorno ' + nome + ', ' if nome else ''}{da} {cosa}: ora {'è' if n == 1 else 'sono'} in carico a te.",
        columns=["ID", "S/N", "Anomalia", "Nota"], rows=rows,
        cta_url=link, cta_label="Apri in Gestione anomalie",
    )
    return bool(_send(kind="anomalia_incaricato", subject=subject, lines=lines, html=html, to=[email],
                      op_id=op_id, context={"anomalie_id": [r.anomalia_id for r in righe], "da": chi}))


def invia_affidate_in_attesa(*, minuti: int = MINUTI_ATTESA_MAIL, now=None) -> dict:
    """Manda una mail per persona e OP con le anomalie affidate e ferme da ``minuti``
    (contati dall'ultima affidata del gruppo). Salta quelle nel frattempo riaffidate
    o tornate di serie."""

    from datetime import timedelta

    from .quality_models import AnomaliaAffidataInAttesa

    now = now or timezone.now()
    out = {"inviate": 0, "anomalie": 0, "fallite": 0, "abbandonate": 0, "saltate": 0}
    gruppi: dict[tuple[int, str], list] = {}
    for r in AnomaliaAffidataInAttesa.objects.filter(inviato_il__isnull=True).order_by("creato_il", "id"):
        gruppi.setdefault((r.legacy_user_id, r.op_key), []).append(r)
    limite = now - timedelta(minutes=int(minuti))
    # Una conversazione fitta non deve rimandare la mail all'infinito.
    tetto = now - timedelta(minutes=MINUTI_TETTO_MESSAGGI)
    for (persona_id, _k), righe in gruppi.items():
        fitta = any(r.messaggio_id and r.creato_il <= tetto for r in righe)
        if max(r.creato_il for r in righe) > limite and not fitta:
            continue  # ancora affidate in arrivo: si aspetta
        valide = [r for r in righe if _ancora_sua(r)]
        superate = [r.id for r in righe if r not in valide]
        if superate:
            AnomaliaAffidataInAttesa.objects.filter(id__in=superate).update(inviato_il=now, errore="non più sua o già letta")
            out["saltate"] += len(superate)
        if not valide:
            continue
        try:
            ok = _mail_affidate(persona_id, valide[-1].op_id, valide)
            errore = "" if ok else "invio non riuscito"
        except Exception as exc:
            logger.warning("affidate in attesa: mail non inviata persona=%s", persona_id, exc_info=True)
            ok, errore = False, str(exc)[:500]
        ids = [r.id for r in valide]
        if ok:
            AnomaliaAffidataInAttesa.objects.filter(id__in=ids).update(inviato_il=now)
            out["inviate"] += 1
            out["anomalie"] += len(ids)
            continue
        tentativi = max(r.tentativi for r in valide) + 1
        if tentativi >= MAX_TENTATIVI_MAIL:
            AnomaliaAffidataInAttesa.objects.filter(id__in=ids).update(
                tentativi=tentativi, errore=errore, inviato_il=now)
            out["abbandonate"] += 1
            logger.error("affidate in attesa: abbandonata dopo %s tentativi persona=%s", tentativi, persona_id)
        else:
            AnomaliaAffidataInAttesa.objects.filter(id__in=ids).update(tentativi=tentativi, errore=errore)
            out["fallite"] += 1
    return out
