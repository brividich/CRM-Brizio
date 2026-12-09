"""Gestione admin della bacheca 'Documenti & Collegamenti'.

CRUD di categorie e voci (file/URL/scorciatoia interna) + visibilità per ruolo.
Tutte le view sono admin-only (@legacy_admin_required, che esclude anche dal gate ACL).
"""
from __future__ import annotations

import json
import os

from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from core.audit import log_action
from core.copertine import (
    COPERTINA_ACCEPT,
    MISURA_RISORSA,
    CopertinaNonValida,
    rimuovi_copertina,
    sostituisci_copertina,
    testo_misura,
)
from core.legacy_models import Ruolo
from core.models import HubLink, HubLinkCategory, HubLinkRoleAccess

from .decorators import legacy_admin_required
from core.upload_limits import DOCUMENT_MAX_BYTES, DOCUMENT_MAX_MB

ALLOWED_UPLOAD_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".png", ".jpg", ".jpeg", ".mp4"}
MAX_UPLOAD_BYTES = DOCUMENT_MAX_BYTES


def _json_body(request) -> dict:
    try:
        data = json.loads(request.body or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, AttributeError):
        return {}


def _unique_slug(name: str) -> str:
    base = slugify(name) or "categoria"
    slug, i = base, 2
    while HubLinkCategory.objects.filter(slug=slug).exists():
        slug = f"{base}-{i}"
        i += 1
    return slug


_SEZIONI_VALIDE = {s for s, _ in HubLinkCategory.SEZIONE_CHOICES}


def _clean_sezione(value) -> str:
    value = (value or "").strip()
    return value if value in _SEZIONI_VALIDE else HubLinkCategory.SEZIONE_DOCUMENTI


def _clean_colore(value) -> str:
    """Colore esadecimale #rrggbb, altrimenti vuoto (copertina col colore predefinito)."""
    value = (value or "").strip()
    if len(value) == 7 and value.startswith("#"):
        try:
            int(value[1:], 16)
            return value.lower()
        except ValueError:
            pass
    return ""


def _assegna_file(link, upload) -> str:
    """Valida estensione, dimensione e contenuto reale e mette il file sulla voce; ritorna l'errore o ''."""
    ext = os.path.splitext(upload.name)[1].lower()
    if ext not in ALLOWED_UPLOAD_EXT:
        return f"Estensione {ext} non ammessa."
    if upload.size > MAX_UPLOAD_BYTES:
        return f"File troppo grande (max {DOCUMENT_MAX_MB} MB)."
    from core.upload_mime import UploadMimeValidationError, valida_per_estensione

    try:  # contenuto reale, non il tipo dichiarato dal browser (audit [56])
        tipo_reale = valida_per_estensione(upload, ALLOWED_UPLOAD_EXT, max_bytes=MAX_UPLOAD_BYTES, label="File")
    except UploadMimeValidationError as exc:
        return str(exc)
    link.file = upload
    link.original_filename = upload.name
    link.file_size = upload.size
    link.content_type = tipo_reale
    return ""


def _data_o_none(valore):
    from datetime import date

    try:
        return date.fromisoformat((valore or "").strip()) if (valore or "").strip() else None
    except ValueError:
        return None


def _set_roles(link, role_ids):
    HubLinkRoleAccess.objects.filter(link=link).delete()
    for rid in {int(r) for r in (role_ids or []) if str(r).strip().lstrip("-").isdigit()}:
        HubLinkRoleAccess.objects.create(link=link, legacy_role_id=rid, can_view=True)


APERTURE_GIORNI = 90
AI_DA_VERIFICARE_PER_PAGINA = 5  # file letti per pagina quando manca lo stato AI (poi restano salvati)


def _righe_risorse(categories) -> list[dict]:
    """Una riga per risorsa con categoria, cataloghi che la usano, aperture e stato AI."""
    from datetime import timedelta

    from django.db.models import Sum
    from django.utils import timezone

    from ai_assistant.risorse_rag import aggiorna_stato_testo
    from core.models import CatalogoVoce, HubLinkApertura

    oggi = timezone.localdate()
    links = [l for c in categories for l in c.links.all()]
    ids = [l.pk for l in links]
    usata: dict[int, list[str]] = {}
    for voce in CatalogoVoce.objects.filter(hub_link_id__in=ids).select_related("catalogo").order_by("catalogo__titolo"):
        usata.setdefault(voce.hub_link_id, []).append(voce.catalogo.titolo)
    aperture = dict(HubLinkApertura.objects.filter(link_id__in=ids, giorno__gte=oggi - timedelta(days=APERTURE_GIORNI))
                    .values("link_id").annotate(n=Sum("volte")).values_list("link_id", "n"))
    da_leggere = AI_DA_VERIFICARE_PER_PAGINA
    righe = []
    for cat in categories:
        for link in cat.links.all():
            if not link.ai_stato and da_leggere > 0:
                aggiorna_stato_testo(link)
                da_leggere -= 1
            giorni_revisione = (link.rivedere_entro - oggi).days if link.rivedere_entro else None
            righe.append({
                "link": link,
                "cat": cat,
                "self_help": cat.sezione == HubLinkCategory.SEZIONE_SELF_HELP,
                "ruoli": [a.legacy_role_id for a in link.role_accesses.all()],
                "usata_in": usata.get(link.pk, []),
                "aperture": aperture.get(link.pk, 0),
                "mai_aperta": not aperture.get(link.pk) and link.created_at.date() <= oggi - timedelta(days=APERTURE_GIORNI),
                "da_rivedere": giorni_revisione is not None and giorni_revisione <= 30,
                "revisione_scaduta": giorni_revisione is not None and giorni_revisione < 0,
                "ai_solo_titolo": link.ai_stato in (HubLink.AI_SOLO_TITOLO, HubLink.AI_TROPPO_GRANDE),
            })
    return righe


@legacy_admin_required
@require_GET
def bacheca(request):
    from core.models import SapereRicercaVuota

    categories = list(HubLinkCategory.objects
                      .prefetch_related("links__role_accesses")
                      .order_by("order", "name", "id"))
    try:
        ruoli = list(Ruolo.objects.all().order_by("nome"))
    except Exception:
        ruoli = []
    righe = _righe_risorse(categories)
    nomi_ruoli = {r.id: r.nome for r in ruoli}
    for r in righe:
        r["ruoli_nomi"] = [nomi_ruoli.get(rid, f"ruolo #{rid}") for rid in r["ruoli"]]
    risorse_json = [{
        "id": r["link"].pk, "kind": r["link"].kind, "kind_label": r["link"].get_kind_display(),
        "category_id": r["cat"].pk, "title": r["link"].title, "description": r["link"].description,
        "sigla": r["link"].sigla, "url": r["link"].url, "route_name": r["link"].route_name,
        "file": r["link"].original_filename, "roles": r["ruoli"], "is_visible": r["link"].is_visible,
        "rivedere_entro": r["link"].rivedere_entro.isoformat() if r["link"].rivedere_entro else "",
        "responsabile": r["link"].responsabile, "usata_in": r["usata_in"], "aperture": r["aperture"],
        "ai": r["link"].get_ai_stato_display() if r["link"].ai_stato else "da verificare",
        "ai_caratteri": r["link"].ai_caratteri,
    } for r in righe]
    return render(request, "admin_portale/pages/bacheca.html", {
        "risorse_json": risorse_json,
        "categories": categories,
        "righe": righe,
        "conta": {
            "self_help": sum(1 for r in righe if r["self_help"]),
            "documenti": sum(1 for r in righe if not r["self_help"]),
            "da_rivedere": sum(1 for r in righe if r["da_rivedere"]),
            "mai_aperte": sum(1 for r in righe if r["mai_aperta"]),
            "ai_solo_titolo": sum(1 for r in righe if r["ai_solo_titolo"]),
            "nascoste": sum(1 for r in righe if not r["link"].is_visible),
        },
        "aperture_giorni": APERTURE_GIORNI,
        "ricerche_vuote": list(SapereRicercaVuota.objects.order_by("-volte", "-ultima")[:12]),
        "ruoli": ruoli,
        "kinds": HubLink.KIND_CHOICES,
        "sezioni": HubLinkCategory.SEZIONE_CHOICES,
        "accept_ext": ",".join(sorted(ALLOWED_UPLOAD_EXT)),
        "accept_copertina": COPERTINA_ACCEPT,
        "misura_copertina": testo_misura(MISURA_RISORSA),
        "max_mb": DOCUMENT_MAX_MB,
    })


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_category_create(request):
    data = _json_body(request)
    name = (data.get("name") or "").strip()
    if not name:
        return JsonResponse({"ok": False, "error": "Nome obbligatorio."}, status=400)
    cat = HubLinkCategory.objects.create(
        name=name, slug=_unique_slug(name), icon=(data.get("icon") or "").strip(),
        description=(data.get("description") or "").strip(),
        sezione=_clean_sezione(data.get("sezione")), colore=_clean_colore(data.get("colore")),
        order=int(data.get("order") or 100), created_by=request.user, updated_by=request.user,
    )
    log_action(request, "create", "bacheca", {"category_id": cat.id, "name": name})
    return JsonResponse({"ok": True, "id": cat.id, "slug": cat.slug})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_category_update(request):
    data = _json_body(request)
    try:
        cat = HubLinkCategory.objects.get(pk=int(data.get("id")))
    except (HubLinkCategory.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Categoria non trovata."}, status=404)
    for field in ("name", "icon", "description"):
        if field in data:
            setattr(cat, field, (data.get(field) or "").strip())
    if "is_visible" in data:
        cat.is_visible = bool(data.get("is_visible"))
    if "sezione" in data:
        cat.sezione = _clean_sezione(data.get("sezione"))
    if "colore" in data:
        cat.colore = _clean_colore(data.get("colore"))
    if "order" in data:
        cat.order = int(data.get("order") or 100)
    cat.updated_by = request.user
    cat.save()
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_category_delete(request):
    data = _json_body(request)
    HubLinkCategory.objects.filter(pk=data.get("id")).delete()
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_create(request):
    # Supporta JSON (url/internal) e multipart (upload file).
    if (request.content_type or "").startswith("multipart/"):
        data = request.POST
        role_ids = request.POST.getlist("role_ids")
        upload = request.FILES.get("file")
        copertina = request.FILES.get("copertina")
    else:
        data = _json_body(request)
        role_ids = data.get("role_ids") or []
        upload = None
        copertina = None

    try:
        cat = HubLinkCategory.objects.get(pk=int(data.get("category_id")))
    except (HubLinkCategory.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Categoria non valida."}, status=400)

    kind = (data.get("kind") or "").strip()
    title = (data.get("title") or "").strip()
    if not title:
        return JsonResponse({"ok": False, "error": "Titolo obbligatorio."}, status=400)

    link = HubLink(
        category=cat, kind=kind, title=title,
        description=(data.get("description") or "").strip(),
        icon=(data.get("icon") or "").strip(),
        sigla=(data.get("sigla") or "").strip()[:8],
        open_in_new_tab=bool(data.get("open_in_new_tab")) or kind == HubLink.KIND_URL,
        order=int(data.get("order") or 100),
        rivedere_entro=_data_o_none(data.get("rivedere_entro")),
        responsabile=(data.get("responsabile") or "").strip()[:120],
        created_by=request.user, updated_by=request.user,
    )
    if kind == HubLink.KIND_URL:
        link.url = (data.get("url") or "").strip()
    elif kind == HubLink.KIND_INTERNAL:
        link.route_name = (data.get("route_name") or "").strip()
    elif kind == HubLink.KIND_FILE:
        if not upload:
            return JsonResponse({"ok": False, "error": "File obbligatorio."}, status=400)
        errore = _assegna_file(link, upload)
        if errore:
            return JsonResponse({"ok": False, "error": errore}, status=400)
    else:
        return JsonResponse({"ok": False, "error": "Tipo non valido."}, status=400)

    try:
        link.clean()
    except Exception as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    if copertina:
        try:
            sostituisci_copertina(link, copertina)
        except CopertinaNonValida as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    _stato_ai(link)
    with transaction.atomic():
        link.save()
        _set_roles(link, role_ids)
    log_action(request, "create", "bacheca", {"link_id": link.id, "kind": kind, "title": title})
    return JsonResponse({"ok": True, "id": link.id})


def _stato_ai(link) -> None:
    try:
        from ai_assistant.risorse_rag import aggiorna_stato_testo

        aggiorna_stato_testo(link, salva=False)
    except Exception:
        link.ai_stato, link.ai_caratteri = "", None


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_update(request):
    """Multipart: modifica una voce senza ricrearla (i cataloghi che la usano restano collegati)."""
    data = request.POST
    try:
        link = HubLink.objects.get(pk=int(data.get("id")))
    except (HubLink.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Voce non trovata."}, status=404)
    title = (data.get("title") or "").strip()[:160]
    if not title:
        return JsonResponse({"ok": False, "error": "Titolo obbligatorio."}, status=400)
    if data.get("category_id"):
        try:
            link.category = HubLinkCategory.objects.get(pk=int(data.get("category_id")))
        except (HubLinkCategory.DoesNotExist, TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "Categoria non valida."}, status=400)
    link.title = title
    link.description = (data.get("description") or "").strip()[:300]
    link.sigla = (data.get("sigla") or "").strip()[:8]
    link.rivedere_entro = _data_o_none(data.get("rivedere_entro"))
    link.responsabile = (data.get("responsabile") or "").strip()[:120]
    if link.kind == HubLink.KIND_URL:
        link.url = (data.get("url") or "").strip()[:500]
    elif link.kind == HubLink.KIND_INTERNAL:
        link.route_name = (data.get("route_name") or "").strip()[:160]
    upload = request.FILES.get("file")
    vecchio_file = link.file.name if link.file else ""
    if upload:
        if link.kind != HubLink.KIND_FILE:
            return JsonResponse({"ok": False, "error": "Solo i documenti hanno un file."}, status=400)
        errore = _assegna_file(link, upload)
        if errore:
            return JsonResponse({"ok": False, "error": errore}, status=400)
    try:
        link.clean()
    except Exception as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    if upload:
        _stato_ai(link)
    link.updated_by = request.user
    with transaction.atomic():
        link.save()
        _set_roles(link, data.getlist("role_ids"))
    if upload and vecchio_file:
        try:
            link.file.storage.delete(vecchio_file)
        except Exception:
            pass
    log_action(request, "update", "bacheca", {"link_id": link.id, "title": title, "file_sostituito": bool(upload)})
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_bulk(request):
    """JSON {ids, azione: sposta|visibilita|nascondi|mostra, category_id?, role_ids?}."""
    data = _json_body(request)
    ids = [int(i) for i in (data.get("ids") or []) if str(i).isdigit()]
    links = list(HubLink.objects.filter(pk__in=ids))
    if not links:
        return JsonResponse({"ok": False, "error": "Seleziona almeno una voce."}, status=400)
    azione = data.get("azione") or ""
    with transaction.atomic():
        if azione == "sposta":
            try:
                cat = HubLinkCategory.objects.get(pk=int(data.get("category_id")))
            except (HubLinkCategory.DoesNotExist, TypeError, ValueError):
                return JsonResponse({"ok": False, "error": "Categoria non valida."}, status=400)
            HubLink.objects.filter(pk__in=ids).update(category=cat, updated_by=request.user)
        elif azione == "visibilita":
            for link in links:
                _set_roles(link, data.get("role_ids") or [])
        elif azione in ("nascondi", "mostra"):
            HubLink.objects.filter(pk__in=ids).update(is_visible=azione == "mostra", updated_by=request.user)
        else:
            return JsonResponse({"ok": False, "error": "Azione non valida."}, status=400)
        # update() non tocca updated_at: lo si aggiorna perché l'indice dell'assistente si rinnovi.
        from django.utils import timezone

        HubLink.objects.filter(pk__in=ids).update(updated_at=timezone.now())
    log_action(request, "update", "bacheca", {"azione": azione, "link_ids": ids})
    return JsonResponse({"ok": True, "n": len(links)})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_upload_multi(request):
    """Multipart: ``category_id`` + più ``files``; un documento per file, titolo dal nome del file."""
    try:
        cat = HubLinkCategory.objects.get(pk=int(request.POST.get("category_id")))
    except (HubLinkCategory.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Scegli la categoria."}, status=400)
    files = request.FILES.getlist("files")
    if not files:
        return JsonResponse({"ok": False, "error": "Scegli almeno un file."}, status=400)
    creati, errori = [], []
    for upload in files[:50]:
        titolo = titolo_da_nome_file(upload.name)
        link = HubLink(category=cat, kind=HubLink.KIND_FILE, title=titolo, created_by=request.user, updated_by=request.user)
        errore = _assegna_file(link, upload)
        if errore:
            errori.append(f"{upload.name}: {errore}")
            continue
        _stato_ai(link)
        link.save()
        creati.append(link.pk)
    log_action(request, "create", "bacheca", {"category_id": cat.pk, "link_ids": creati, "caricamento_multiplo": True})
    return JsonResponse({"ok": bool(creati), "creati": len(creati), "errori": errori,
                         "error": "; ".join(errori) if not creati else ""}, status=200 if creati else 400)


def titolo_da_nome_file(nome: str) -> str:
    """«MOD_031-rimborso spese.pdf» → «MOD 031 rimborso spese»."""
    base = os.path.splitext(os.path.basename(nome or ""))[0]
    base = " ".join(base.replace("_", " ").replace("-", " ").split())
    return (base[:1].upper() + base[1:])[:160] or "Documento"


@legacy_admin_required
@csrf_protect
@require_POST
def api_sapere_ricerca_vuota_delete(request):
    """Toglie una ricerca senza risultati dall'elenco (pubblicato quello che mancava)."""
    from core.models import SapereRicercaVuota

    data = _json_body(request)
    SapereRicercaVuota.objects.filter(pk=data.get("id")).delete()
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_delete(request):
    data = _json_body(request)
    for link in HubLink.objects.filter(pk=data.get("id")):
        rimuovi_copertina(link)
        link.delete()
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_copertina(request):
    """Multipart: ``id`` + ``copertina`` (immagine) oppure ``rimuovi=1``."""
    try:
        link = HubLink.objects.get(pk=int(request.POST.get("id")))
    except (HubLink.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Voce non trovata."}, status=404)
    upload = request.FILES.get("copertina")
    try:
        if upload:
            sostituisci_copertina(link, upload)
        elif request.POST.get("rimuovi"):
            rimuovi_copertina(link)
        else:
            return JsonResponse({"ok": False, "error": "Scegli un'immagine."}, status=400)
    except CopertinaNonValida as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    link.updated_by = request.user
    link.save(update_fields=["copertina", "updated_by", "updated_at"])
    log_action(request, "update", "bacheca", {"link_id": link.id, "copertina": bool(link.copertina)})
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_link_toggle(request):
    data = _json_body(request)
    try:
        link = HubLink.objects.get(pk=int(data.get("id")))
    except (HubLink.DoesNotExist, TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Voce non trovata."}, status=404)
    link.is_visible = bool(data.get("is_visible"))
    link.updated_by = request.user
    link.save(update_fields=["is_visible", "updated_by", "updated_at"])
    return JsonResponse({"ok": True})


@legacy_admin_required
@csrf_protect
@require_POST
def api_hub_reorder(request):
    """Payload: {"links": [id,...]} oppure {"categories": [id,...]} → riscrive order."""
    data = _json_body(request)
    for model, key in ((HubLink, "links"), (HubLinkCategory, "categories")):
        ids = data.get(key)
        if isinstance(ids, list):
            for i, pk in enumerate(ids):
                model.objects.filter(pk=pk).update(order=i * 10)
    return JsonResponse({"ok": True})
