"""Tutti i report del portale, per «Cerca o vai a…» e per l'Assistente AI.

Fonti (un report nuovo dichiarato in una di queste si trova da solo):

- catalogo del Centro report (``core/report_centro/contenuti/<modulo>.py``): ogni voce con una pagina
  da cui si lancia;
- catalogo dei report asset (``assets.services.report_catalog``): definizioni e report già presenti;
- modelli attivi della Reportistica di Anagrafica (``ReportModello``, anche quelli creati a mano);
- report asset salvati (solo i propri e i condivisi, solo in ricerca).

Il permesso è sempre quello della pagina che si apre (``acl_allows_path``, come la navigazione) più i
cancelli propri del modulo (Reportistica: «Reportistica - Consultare»; asset: accesso alla pagina da cui
vengono i dati). Fail-closed: un controllo che fallisce nasconde il report.
"""
from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass
from typing import Callable, Iterable

from django.urls import NoReverseMatch, reverse

logger = logging.getLogger(__name__)

PREFISSO_CATALOGO = "reportcat:"
PREFISSO_ASSET = "reportasset:"
PREFISSO_MODELLO = "report:"


@dataclass(frozen=True)
class ReportTrovabile:
    chiave: str          # fonte nell'indice AI, es. «reportcat:anagrafica.elenchi»
    nome: str
    descrizione: str
    modulo: str
    url: str
    dettagli: tuple[str, ...] = ()   # norme, formati, sezioni… (testo cercabile e brano AI)
    gate: str = ""                   # cancello extra: «reportistica» | «asset:<code>»


def _norm(testo: str) -> str:
    testo = unicodedata.normalize("NFKD", testo or "")
    return "".join(c for c in testo if not unicodedata.combining(c)).casefold()


def _parole(q: str) -> list[str]:
    parole = [p for p in _norm(q).split() if len(p) >= 2]
    return parole or [_norm(q).strip()]


def corrisponde(report: ReportTrovabile, q: str) -> bool:
    """Tutte le parole cercate compaiono (in qualunque ordine, senza accenti) in nome, descrizione,
    modulo o dettagli."""
    testo = _norm(" ".join((report.nome, report.descrizione, report.modulo, *report.dettagli)))
    return all(p in testo for p in _parole(q))


def _da_catalogo_centro() -> list[ReportTrovabile]:
    from core.report_centro import catalogo

    righe = []
    for modulo in catalogo.moduli():
        for voce in modulo.voci:
            if not voce.pagina:
                continue
            try:
                url = reverse(voce.pagina)
            except NoReverseMatch:
                continue
            dettagli = [f"Formati: {', '.join(f.upper() for f in voce.formati)}"]
            if voce.norma:
                dettagli.append(f"Norma: {voce.norma}")
            if voce.dati_personali:
                dettagli.append("Contiene dati personali")
            righe.append(ReportTrovabile(
                chiave=f"{PREFISSO_CATALOGO}{voce.chiave}", nome=voce.nome, descrizione=voce.descrizione,
                modulo=voce.modulo_etichetta, url=url, dettagli=tuple(dettagli),
            ))
    return righe


def _da_catalogo_asset() -> list[ReportTrovabile]:
    try:
        from assets.services import report_catalog
    except Exception:
        return []
    righe = []
    try:
        for d in report_catalog.definizioni().values():
            righe.append(ReportTrovabile(
                chiave=f"{PREFISSO_ASSET}{d.code}", nome=d.titolo, descrizione=d.descrizione,
                modulo=f"Asset · {d.area}", url=reverse("assets:report_catalog_run", args=[d.code]),
                dettagli=(f"Esempio: {d.esempio}",) if d.esempio else (), gate=f"asset:{d.code}",
            ))
        for r in report_catalog.report_esistenti():
            if not r.get("url"):
                continue
            righe.append(ReportTrovabile(
                chiave=f"{PREFISSO_ASSET}{_norm(r['titolo']).replace(' ', '-')}", nome=r["titolo"],
                descrizione=r.get("descrizione", ""), modulo=f"Asset · {r.get('area', '')}".rstrip(" ·"),
                url=r["url"], dettagli=tuple(x for x in (f"Filtri: {r.get('filtri')}" if r.get("filtri") else "",
                                                          f"Uscita: {r.get('output')}" if r.get("output") else "") if x),
            ))
    except Exception:
        logger.warning("report_ricerca: catalogo report asset non letto", exc_info=True)
    return righe


def _da_modelli_reportistica() -> list[ReportTrovabile]:
    try:
        from anagrafica.models import ReportModello
        from anagrafica.reportistica import sezioni as catalogo_sezioni
    except Exception:
        return []
    righe = []
    for m in ReportModello.objects.filter(is_active=True).prefetch_related("blocchi").order_by("nome"):
        sezioni = []
        for b in m.blocchi.all():
            sez = catalogo_sezioni.get(b.sezione) if b.sezione else None
            nome = b.titolo or (sez.titolo if sez else "")
            if nome and nome not in sezioni:
                sezioni.append(nome)
        dettagli = [
            f"Titolo del documento: {m.titolo_documento}" + (f" – {m.sottotitolo}" if m.sottotitolo else ""),
            (f"Codice: {m.codice_documento}" + (f" rev. {m.revisione}" if m.revisione else "")) if m.codice_documento else "",
            f"Destinatario: {m.destinatario}" if m.destinatario else "",
            f"Norme: {', '.join(str(n) for n in m.norme)}" if m.norme else "",
            f"Periodo predefinito: {m.get_periodo_tipo_display()} · Riservatezza: {m.get_riservatezza_display()}",
            f"Sezioni: {'; '.join(sezioni)}" if sezioni else "",
        ]
        righe.append(ReportTrovabile(
            chiave=f"{PREFISSO_MODELLO}{m.pk}", nome=m.nome, descrizione=m.descrizione,
            modulo="Anagrafica · Reportistica", url=reverse("anagrafica:reportistica_genera", args=[m.pk]),
            dettagli=tuple(d for d in dettagli if d), gate="reportistica",
        ))
    return righe


def tutti() -> list[ReportTrovabile]:
    """Tutti i report del portale, senza filtri di permesso (per l'indice AI condiviso)."""
    righe: list[ReportTrovabile] = []
    for fonte in (_da_modelli_reportistica, _da_catalogo_centro, _da_catalogo_asset):
        try:
            righe.extend(fonte())
        except Exception:
            logger.warning("report_ricerca: fonte %s non letta", fonte.__name__, exc_info=True)
    visti, unici = set(), []
    for r in righe:
        firma = (r.url, _norm(r.nome))
        if firma not in visti:
            visti.add(firma)
            unici.append(r)
    return unici


def _puo_aprire_default(request) -> Callable[[str], bool]:
    from core.middleware import acl_allows_path

    cache: dict[str, bool] = {}

    def _check(path: str) -> bool:
        if path not in cache:
            try:
                cache[path] = bool(acl_allows_path(path, django_user=request.user,
                                                   legacy_user=getattr(request, "legacy_user", None), request=request))
            except Exception:
                logger.warning("report_ricerca: ACL non valutabile per %s", path, exc_info=True)
                cache[path] = False
        return cache[path]

    return _check


def visibili(request, righe: Iterable[ReportTrovabile], puo_aprire: Callable | None = None) -> list[ReportTrovabile]:
    """Le righe che l'utente può aprire: pagina consentita + cancello del modulo."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return []
    if puo_aprire is None:
        check_path = _puo_aprire_default(request)
    else:
        def check_path(path):
            return puo_aprire(request, path)
    gate_memo: dict[str, bool] = {}

    def gate_ok(gate: str) -> bool:
        if not gate:
            return True
        if gate not in gate_memo:
            try:
                if gate == "reportistica":
                    from anagrafica.reportistica.permessi import can_view
                    gate_memo[gate] = bool(can_view(request))
                elif gate.startswith("asset:"):
                    from assets.services.report_catalog import accesso_extra
                    gate_memo[gate] = bool(accesso_extra(gate.split(":", 1)[1], user))
                else:
                    gate_memo[gate] = False
            except Exception:
                logger.warning("report_ricerca: cancello %s non valutabile", gate, exc_info=True)
                gate_memo[gate] = False
        return gate_memo[gate]

    return [r for r in righe if gate_ok(r.gate) and check_path(r.url.split("?", 1)[0])]


def cerca(request, q: str, *, puo_aprire: Callable | None = None, limite: int = 8) -> list[dict]:
    """Righe per ``/api/search/``: prima il testo, poi i permessi (solo sui report che corrispondono)."""
    trovati = visibili(request, [r for r in tutti() if corrisponde(r, q)], puo_aprire)
    righe = [{
        "tipo": "report",
        "label": r.nome,
        "sub": " · ".join(x for x in (r.modulo, r.descrizione) if x),
        "url": r.url,
    } for r in trovati[:limite]]
    if len(righe) < limite:
        righe.extend(_salvati_asset(request, q, puo_aprire, limite - len(righe)))
    return righe


def _salvati_asset(request, q: str, puo_aprire: Callable | None, limite: int) -> list[dict]:
    """Report asset salvati con filtri: solo i propri e i condivisi, come la pagina del catalogo."""
    try:
        from django.db.models import Q

        from assets.models import AssetSavedReport
        from assets.services.report_catalog import accesso_extra, definizioni

        filtro = Q()
        for parola in [p for p in q.split() if len(p) >= 2] or [q]:
            filtro &= Q(nome__icontains=parola)
        defs = definizioni()
        righe = []
        for s in (AssetSavedReport.objects.filter(Q(owner=request.user) | Q(condiviso=True)).filter(filtro)
                  .order_by("nome")[:limite * 3]):
            d = defs.get(s.report_code)
            if d is None or not accesso_extra(s.report_code, request.user):
                continue
            url = reverse("assets:report_catalog_run", args=[s.report_code])
            if not visibili(request, [ReportTrovabile("", s.nome, "", "", url)], puo_aprire):
                continue
            righe.append({
                "tipo": "report",
                "label": s.nome,
                "sub": " · ".join(x for x in ("Report asset salvato", d.titolo, "condiviso" if s.condiviso else "") if x),
                "url": f"{url}?salvato={s.pk}",
            })
            if len(righe) >= limite:
                break
        return righe
    except Exception:
        logger.warning("report_ricerca: report asset salvati non letti", exc_info=True)
        return []


def chiavi_consentite(request) -> frozenset[str]:
    """Fonti ``reportcat:/reportasset:/report:`` che l'utente può aprire (gate dell'indice AI)."""
    try:
        return frozenset(r.chiave for r in visibili(request, tutti()))
    except Exception:
        logger.warning("report_ricerca: permessi dei report non calcolati", exc_info=True)
        return frozenset()
