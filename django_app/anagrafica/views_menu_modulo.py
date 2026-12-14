"""Impostazioni › Navigazione: il menu del modulo Anagrafica come il «Menu del portale».

In alto la barra del modulo (pilastri e voci da sole, trascinabili), sotto il contenuto
di ogni pilastro con i sottogruppi, a destra la scheda della voce o del pilastro.
I dati arrivano alla pagina con :func:`dati_menu`; le modifiche passano dalle API JSON
qui sotto, riservate agli amministratori di Anagrafica (JSON 403, mai redirect).

Ordine: la barra mette i pilastri al posto del loro link con l'``ordine`` più basso
(``templatetags.anagrafica_extras._subnav_anagrafica_calcola``). Per questo ogni
riordino rinumera tutto a blocchi di 100: elemento *i* della barra = ``(i+1)*100``,
le sue voci ``(i+1)*100 + j``.
"""
from __future__ import annotations

import json
import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.urls import NoReverseMatch, reverse
from django.views.decorators.http import require_POST

from .models import SubnavCategoriaAnagrafica as Pilastro
from .models import SubnavLinkAnagrafica as Voce

logger = logging.getLogger(__name__)

PASSO = 100  # blocco di numeri per elemento della barra (al massimo 99 voci per pilastro)


# ── lettura ─────────────────────────────────────────────────────────────────

def _href(url_type: str, valore: str) -> str:
    """Indirizzo della voce, "" se la pagina non esiste più."""
    valore = (valore or "").strip()
    if not valore:
        return ""
    if url_type == "named":
        try:
            return reverse(valore)
        except NoReverseMatch:
            return ""
    return valore


def _sezioni(voci: list[dict]) -> list[tuple[str, list[dict]]]:
    """Sottogruppi come li disegna la barra: voci consecutive con lo stesso gruppo."""
    out: list[tuple[str, list[dict]]] = []
    for v in voci:
        if out and out[-1][0] == v["gruppo"]:
            out[-1][1].append(v)
        else:
            out.append((v["gruppo"], [v]))
    return out


def dati_menu(route_choices: list[tuple[str, str]]) -> dict:
    """Struttura completa per l'editor (pilastri, voci, barra, cose da sistemare)."""
    pilastri = list(Pilastro.objects.order_by("ordine", "nome"))
    voci_qs = list(Voce.objects.order_by("ordine", "etichetta"))
    nomi_rotte = dict(route_choices)

    voci: dict[str, dict] = {}
    for lk in voci_qs:
        href = _href(lk.url_type, lk.url_value)
        voci[str(lk.pk)] = {
            "id": lk.pk,
            "nome": lk.etichetta,
            "icona": lk.icona,
            "gruppo": lk.gruppo or "",
            "pilastro": lk.categoria_id,
            "indirizzo": lk.url_value,
            "tipo": lk.url_type,
            "pagina": nomi_rotte.get(lk.url_value, ""),
            "href": href,
            "attiva": lk.is_active,
            "sistema": lk.is_sistema,
            "nuova_scheda": lk.apri_nuova_tab,
            "ordine": lk.ordine,
            "problemi": [],
        }

    per_pilastro: dict[int, list[dict]] = {p.pk: [] for p in pilastri}
    sole: list[dict] = []
    for lk in voci_qs:
        v = voci[str(lk.pk)]
        if lk.categoria_id in per_pilastro:
            per_pilastro[lk.categoria_id].append(v)
        else:
            v["pilastro"] = None
            sole.append(v)

    # Barra: stesso criterio del render (pilastro al posto della sua prima voce attiva).
    elementi = []
    for v in sole:
        elementi.append((v["ordine"], 1, {"tipo": "voce", "id": v["id"]}))
    for p in pilastri:
        dentro = per_pilastro[p.pk]
        attive = [v["ordine"] for v in dentro if v["attiva"]]
        chiave = min(attive) if attive else (min((v["ordine"] for v in dentro), default=p.ordine) + 100000)
        elementi.append((chiave, 0, {"tipo": "pilastro", "id": p.pk}))
    elementi.sort(key=lambda e: (e[0], e[1]))
    barra = [e[2] for e in elementi]

    # Cose da sistemare, con la spiegazione per chi legge.
    da_sistemare: list[dict] = []
    for v in voci.values():
        if not v["href"]:
            v["problemi"].append("La pagina a cui porta non esiste più.")
    per_href: dict[str, list[dict]] = {}
    for v in voci.values():
        if v["attiva"] and v["href"]:
            per_href.setdefault(v["href"].split("?", 1)[0], []).append(v)
    nome_pil = {p.pk: p.nome for p in pilastri}
    for doppie in per_href.values():
        if len(doppie) < 2:
            continue
        for v in doppie:
            altre = [f"«{o['nome']}» ({nome_pil.get(o['pilastro'], 'nella barra')})" for o in doppie if o is not v]
            v["problemi"].append("Porta alla stessa pagina di " + ", ".join(altre) + ".")
    for p in pilastri:
        attive = [v for v in per_pilastro[p.pk] if v["attiva"]]
        sezioni = _sezioni(attive)
        if len({g for g, _ in sezioni if g}) > 1:
            for gruppo, dentro in sezioni:
                if len(dentro) == 1:
                    dentro[0]["problemi"].append(
                        f"È l'unica voce del sottogruppo «{gruppo or 'senza nome'}»: una colonna con una voce sola "
                        "si legge male, spostala in un sottogruppo vicino.")
        nomi = [g for g, _ in sezioni if g]
        for g in {g for g in nomi if nomi.count(g) > 1}:
            for v in attive:
                if v["gruppo"] == g:
                    v["problemi"].append(f"Il sottogruppo «{g}» è spezzato in due colonne: riordina le voci.")
        if not attive:
            da_sistemare.append({"tipo": "pilastro", "id": p.pk, "nome": p.nome,
                                 "testo": "Nessuna voce nel menu: il pilastro non compare. Spostaci voci o eliminalo."})
    for v in voci.values():
        if v["problemi"] and (v["attiva"] or not v["href"]):
            da_sistemare.append({"tipo": "voce", "id": v["id"], "nome": v["nome"], "testo": v["problemi"][0]})

    return {
        "barra": barra,
        "voci": voci,
        "pilastri": {
            str(p.pk): {
                "id": p.pk,
                "nome": p.nome,
                "icona": p.icona,
                "attivo": p.is_active,
                "atterraggio": p.landing_url_value,
                "atterraggio_tipo": p.landing_url_type,
                "atterraggio_href": _href(p.landing_url_type, p.landing_url_value),
                "voci": [v["id"] for v in per_pilastro[p.pk]],
                "gruppi": list(dict.fromkeys(v["gruppo"] for v in per_pilastro[p.pk] if v["gruppo"])),
            }
            for p in pilastri
        },
        "da_sistemare": da_sistemare,
        "pagine": [{"valore": n, "nome": lbl} for n, lbl in route_choices],
    }


# ── scrittura ───────────────────────────────────────────────────────────────

def _admin(request) -> bool:
    from .views._helpers import _is_anagrafica_admin

    return bool(_is_anagrafica_admin(request))


def _json(request) -> dict:
    try:
        dati = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        return {}
    return dati if isinstance(dati, dict) else {}


def _no(msg: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": msg}, status=status)


def _destinazione(indirizzo: str) -> tuple[str, str] | None:
    """(url_type, url_value) dall'indirizzo scritto: nome di pagina del portale o percorso/URL."""
    indirizzo = (indirizzo or "").strip()[:255]
    if not indirizzo:
        return None
    if "/" not in indirizzo and ":" in indirizzo:
        try:
            reverse(indirizzo)
        except NoReverseMatch:
            return None
        return "named", indirizzo
    if indirizzo.startswith("/") or indirizzo.lower().startswith(("http://", "https://")):
        return "raw", indirizzo
    return None


def _pilastro_o_none(valore):
    if valore in (None, "", 0):
        return None, True
    try:
        return Pilastro.objects.get(pk=int(valore)), True
    except (Pilastro.DoesNotExist, TypeError, ValueError):
        return None, False


def _in_coda(pilastro, gruppo: str, esclusa: int | None = None) -> int:
    """Ordine per mettere una voce in fondo al suo sottogruppo (o al pilastro)."""
    qs = Voce.objects.filter(categoria=pilastro)
    if esclusa:
        qs = qs.exclude(pk=esclusa)
    stesso = [v.ordine for v in qs if (v.gruppo or "") == gruppo]
    tutti = [v.ordine for v in qs]
    if stesso:
        return min(max(stesso) + 1, 32767)
    if tutti:
        return min(max(tutti) + 1, 32767)
    if pilastro is not None:
        return pilastro.ordine
    massimo = max((v.ordine for v in Voce.objects.filter(categoria__isnull=True)), default=0)
    return min(massimo + PASSO, 32767)


@login_required
@require_POST
def api_voce_salva(request):
    if not _admin(request):
        return _no("Permessi insufficienti.", 403)
    d = _json(request)
    voce = None
    if d.get("id"):
        voce = Voce.objects.filter(pk=d.get("id")).first()
        if voce is None:
            return _no("Voce non trovata.", 404)
    if voce is not None and set(d) == {"id", "attiva"}:
        voce.is_active = bool(d["attiva"])
        voce.save(update_fields=["is_active"])
        return JsonResponse({"ok": True, "id": voce.pk})

    nome = (d.get("nome") or "").strip()[:80]
    if not nome:
        return _no("Scrivi il nome della voce.")
    pilastro, valido = _pilastro_o_none(d.get("pilastro"))
    if not valido:
        return _no("Pilastro non trovato.")
    gruppo = (d.get("gruppo") or "").strip()[:40] if pilastro else ""
    nuovo = voce is None
    if nuovo:
        voce = Voce(is_sistema=False, is_active=True)
    if not voce.is_sistema or nuovo:
        dest = _destinazione(d.get("indirizzo") or "")
        if dest is None:
            return _no("La pagina non esiste: scegline una dall'elenco o scrivi un percorso (/…) o un indirizzo https://…")
        voce.url_type, voce.url_value = dest
    spostata = nuovo or voce.categoria_id != (pilastro.pk if pilastro else None) or (voce.gruppo or "") != gruppo
    voce.etichetta = nome
    voce.icona = (d.get("icona") or "").strip()[:20]
    voce.apri_nuova_tab = bool(d.get("nuova_scheda"))
    voce.categoria = pilastro
    voce.gruppo = gruppo
    if spostata:
        voce.ordine = _in_coda(pilastro, gruppo, esclusa=voce.pk)
    voce.save()
    return JsonResponse({"ok": True, "id": voce.pk})


@login_required
@require_POST
def api_voce_elimina(request):
    if not _admin(request):
        return _no("Permessi insufficienti.", 403)
    voce = Voce.objects.filter(pk=_json(request).get("id")).first()
    if voce is None:
        return _no("Voce non trovata.", 404)
    if voce.is_sistema:
        return _no("È una voce di sistema: non si elimina, si può togliere dal menu.")
    voce.delete()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def api_pilastro_salva(request):
    if not _admin(request):
        return _no("Permessi insufficienti.", 403)
    d = _json(request)
    p = None
    if d.get("id"):
        p = Pilastro.objects.filter(pk=d.get("id")).first()
        if p is None:
            return _no("Pilastro non trovato.", 404)
    nome = (d.get("nome") or "").strip()[:80]
    if not nome:
        return _no("Scrivi il nome del pilastro.")
    atterraggio = (d.get("atterraggio") or "").strip()
    if atterraggio:
        dest = _destinazione(atterraggio)
        if dest is None:
            return _no("La pagina di atterraggio non esiste.")
    else:
        dest = ("named", "")
    if p is None:
        ultimo = max([v.ordine for v in Voce.objects.all()] + [q.ordine for q in Pilastro.objects.all()] + [0])
        p = Pilastro(ordine=min(ultimo + PASSO, 32767))
    p.nome = nome
    p.icona = (d.get("icona") or "").strip()[:20]
    p.landing_url_type, p.landing_url_value = dest
    if "attivo" in d:
        p.is_active = bool(d["attivo"])
    p.save()
    return JsonResponse({"ok": True, "id": p.pk})


@login_required
@require_POST
def api_pilastro_elimina(request):
    if not _admin(request):
        return _no("Permessi insufficienti.", 403)
    p = Pilastro.objects.filter(pk=_json(request).get("id")).first()
    if p is None:
        return _no("Pilastro non trovato.", 404)
    if p.links.exists():
        return _no("Prima sposta le sue voci in un altro pilastro.")
    p.delete()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def api_ordina(request):
    """Ordine completo: {"barra": [{"tipo", "id"}...], "pilastri": {"<id>": [voce ids]}}."""
    if not _admin(request):
        return _no("Permessi insufficienti.", 403)
    d = _json(request)
    barra = d.get("barra") or []
    liste = d.get("pilastri") or {}
    if not isinstance(barra, list) or not isinstance(liste, dict) or len(barra) > 300:
        return _no("Ordine non valido.")
    pilastri = {p.pk: p for p in Pilastro.objects.all()}
    voci = {v.pk: v for v in Voce.objects.all()}
    with transaction.atomic():
        for i, el in enumerate(barra):
            base = min((i + 1) * PASSO, 32767 - 99)
            try:
                pk = int(el.get("id"))
            except (AttributeError, TypeError, ValueError):
                continue
            if el.get("tipo") == "pilastro" and pk in pilastri:
                p = pilastri[pk]
                p.ordine = base
                p.save(update_fields=["ordine"])
                for j, vid in enumerate((liste.get(str(pk)) or [])[:99]):
                    v = voci.get(int(vid)) if str(vid).isdigit() else None
                    if v is not None and v.categoria_id == pk:
                        v.ordine = base + j
                        v.save(update_fields=["ordine"])
            elif el.get("tipo") == "voce" and pk in voci and voci[pk].categoria_id is None:
                voci[pk].ordine = base
                voci[pk].save(update_fields=["ordine"])
    return JsonResponse({"ok": True})
