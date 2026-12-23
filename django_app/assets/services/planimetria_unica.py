"""Una sola pianta dello stabilimento, con i servizi come livelli.

- ``pianta_principale``: la pianta base su cui si apre la mappa;
- riunione: le posizioni delle vecchie piante separate passano sulla principale (o sul livello
  della loro categoria) e la vecchia pianta diventa bozza, con i suoi segnaposti intatti;
- conferma: le posizioni lette dai PDF importati, tutte insieme, riportate sulla principale.
"""
from __future__ import annotations

import math
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from ..models import Asset, PeriodicCheckLayout, PeriodicCheckType, PlantLayout, PlantLayoutArea, PlantLayoutMarker
from . import planimetria_livelli as livelli
from .plant_layout_image import marker_is_unplaced

# Oltre questa distanza (in % della larghezza) due posizioni dello stesso asset sono diverse.
SOGLIA_DISTANZA = 3.0


class ErroreRiunione(ValueError):
    pass


def pianta_principale(attive=None) -> PlantLayout | None:
    """La pianta base con piu' livelli attivi; senza livelli «Officina», poi quella con piu' asset collocati."""
    ids = None if attive is None else [p.pk for p in attive]
    qs = PlantLayout.objects.filter(is_active=True, base__isnull=True).exclude(image="")
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    piante = list(qs.annotate(n_livelli=Count("livelli", filter=Q(livelli__is_active=True))).order_by("category", "name", "id"))
    if not piante:
        return None
    collocati = dict(
        PlantLayoutMarker.objects.filter(layout__in=piante).exclude(x_percent=50, y_percent=50)
        .order_by().values_list("layout_id").annotate(n=Count("id"))
    )
    predefinita = PlantLayout.DEFAULT_CATEGORY.casefold()
    return max(piante, key=lambda p: (p.n_livelli, p.category.strip().casefold() == predefinita, collocati.get(p.pk, 0), -piante.index(p)))


def inversa(m: list[float]) -> list[float]:
    a, b, c, d, e, f = m
    det = a * e - b * d
    if abs(det) < 1e-12:
        raise ErroreRiunione("Allineamento non valido.")
    return [e / det, -b / det, (b * f - c * e) / det, -d / det, a / det, (c * d - a * f) / det]


def porta(m: list[float] | None, x, y) -> tuple[float, float]:
    x, y = float(x), float(y)
    return (x, y) if not m else (m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5])


def _dentro(p) -> bool:
    return 0 <= p[0] <= 100 and 0 <= p[1] <= 100


def _d(v) -> Decimal:
    return Decimal(str(round(min(100.0, max(0.0, float(v))), 2)))


class Albero:
    """La principale con i suoi livelli: dove sta ogni asset e su quale pianta va messo."""

    def __init__(self, base: PlantLayout):
        from .planimetria_lettura import _con_figlie

        self.base = base
        w, h = livelli.dimensioni_immagine(base)
        self.rapporto = h / w if w else 1.0
        self.livelli = livelli.livelli_della_base(base)
        self.piante = {base.pk: base, **{x.pk: x for x in self.livelli}}
        self.categorie = [
            (x, _con_figlie(ids)) for x in self.livelli if (ids := set(x.asset_categories.values_list("id", flat=True)))
        ]
        self.posizioni: dict[int, tuple[float, float, PlantLayoutMarker]] = {}
        for m in PlantLayoutMarker.objects.filter(layout__in=self.piante).select_related("layout"):
            if not marker_is_unplaced(m):
                self.posizioni.setdefault(m.asset_id, (*porta(self.piante[m.layout_id].matrice if m.layout_id != base.pk else None, m.x_percent, m.y_percent), m))

    def distanza(self, a, b) -> float:
        return math.hypot(a[0] - b[0], (a[1] - b[1]) * self.rapporto)

    def destinazione(self, asset: Asset, letta_su: PlantLayout | None = None) -> PlantLayout:
        """Il livello della categoria dell'asset; le macchine sulla principale; impianti IT e sicurezza sulla pianta dove sono scritti."""
        for livello, ids in self.categorie:
            if asset.asset_category_id in ids:
                return livello
        if letta_su is not None and letta_su.pk in self.piante and asset.pk not in self.macchine:
            return letta_su
        return self.base

    @property
    def macchine(self) -> set[int]:
        if not hasattr(self, "_macchine"):
            from ..views._helpers_c import _plant_layout_machine_queryset

            self._macchine = set(_plant_layout_machine_queryset().order_by().values_list("pk", flat=True))
        return self._macchine

    def colloca(self, asset: Asset, x: float, y: float, *, letta_su=None, etichetta: str = "") -> str:
        """Mette l'asset in un punto della principale. Restituisce «collocata» o «spostata»."""
        gia = self.posizioni.get(asset.pk)
        pianta = gia[2].layout if gia else self.destinazione(asset, letta_su)
        px, py = porta(inversa(pianta.matrice), x, y) if pianta.pk != self.base.pk else (x, y)
        if not _dentro((px, py)):  # fuori dal foglio del servizio: resta sulla principale
            if gia:
                gia[2].delete()
            pianta, px, py = self.base, x, y
        marker, _ = PlantLayoutMarker.objects.update_or_create(
            layout=pianta, asset=asset, defaults={"x_percent": _d(px), "y_percent": _d(py), "is_visible": True},
        )
        if etichetta and not marker.label:
            marker.label = etichetta[:120]
            marker.save(update_fields=["label"])
        self.posizioni[asset.pk] = (x, y, marker)
        return "spostata" if gia else "collocata"


# --- riunione delle vecchie piante -------------------------------------------------------


def piante_da_riunire(base: PlantLayout | None) -> list[dict]:
    """Piante attive fatte a mano, separate dalla principale: quante posizioni hanno e se sono gia' allineate."""
    if base is None:
        return []
    righe = []
    for p in PlantLayout.objects.filter(is_active=True).exclude(pk=base.pk).order_by("category", "name", "id"):
        if (p.importazione or {}).get("file") or (p.base_id and p.base_id != base.pk):
            continue
        marker = list(p.markers.all())
        collocati = sum(1 for m in marker if not marker_is_unplaced(m))
        if not marker or p.livelli.filter(is_active=True).exists():
            continue
        righe.append({"pianta": p, "collocati": collocati, "segnaposti": len(marker) - collocati,
                      "punteggio": _proposta(p, base).get("punteggio"), "allineata": bool(matrice_verso(p, base))})
    return righe


def _proposta(pianta: PlantLayout, base: PlantLayout) -> dict:
    dati = (pianta.allineamento or {}).get("proposta") or {}
    buona = dati.get("base") == base.pk and dati.get("base_immagine") == base.image.name and dati.get("immagine") == pianta.image.name
    return dati if buona else {}


def matrice_verso(pianta: PlantLayout, base: PlantLayout) -> list[float] | None:
    if pianta.base_id == base.pk and pianta.matrice:
        return pianta.matrice
    return _proposta(pianta, base).get("matrice")


def _apri(origine):
    from PIL import Image

    with Image.open(origine) as img:
        img.load()
        return img


def allinea_pianta(pianta: PlantLayout, base: PlantLayout) -> dict:
    """Cerca i muri della pianta sulla principale e tiene la proposta: niente si sposta finche' non si riunisce."""
    from .planimetria_allinea import allinea

    if not matrice_verso(pianta, base):
        try:
            with pianta.image.open("rb") as fl, base.image.open("rb") as fb:
                esito = allinea(_apri(fl), _apri(fb))
        except (OSError, ValueError) as exc:
            raise ErroreRiunione("L'immagine della pianta non si legge.") from exc
        if esito is None or not esito.buono:
            raise ErroreRiunione("I muri non combaciano da soli: allineala a mano con due punti.")
        pianta.allineamento = {**(pianta.allineamento or {}), "proposta": {
            "base": base.pk, "base_immagine": base.image.name, "immagine": pianta.image.name, "punteggio": round(esito.punteggio, 3),
            "matrice": livelli.calcola_matrice(esito.punti, livelli.dimensioni_immagine(pianta), livelli.dimensioni_immagine(base)),
        }}
        pianta.save(update_fields=["allineamento", "updated_at"])
    m = matrice_verso(pianta, base)
    punti = []
    for marker in pianta.markers.select_related("asset"):
        if not marker_is_unplaced(marker):
            x, y = porta(m, marker.x_percent, marker.y_percent)
            punti.append({"x": round(x, 2), "y": round(y, 2), "nome": marker.label or marker.asset.name, "fuori": not _dentro((x, y))})
    return {"punteggio": _proposta(pianta, base).get("punteggio"), "punti": punti, "fuori": sum(1 for p in punti if p["fuori"])}


@transaction.atomic
def riunisci(pianta: PlantLayout, base: PlantLayout, utente: str = "") -> dict:
    """Posizioni, reparti e punti di ticket e incidenti passano sulla principale; la pianta diventa bozza."""
    m = matrice_verso(pianta, base)
    marker = [x for x in pianta.markers.select_related("asset") if not marker_is_unplaced(x)]
    if marker and not m:
        raise ErroreRiunione(f"«{pianta.name}» non è ancora allineata.")
    # la pianta che si sta riunendo non conta come livello: le sue posizioni devono passare altrove
    PlantLayout.objects.filter(pk=pianta.pk).update(is_active=False)
    albero = Albero(base)
    esito = {"spostati": 0, "gia": 0, "fuori": 0, "reparti": 0}
    for x in marker:
        punto = porta(m, x.x_percent, x.y_percent)
        if x.asset_id in albero.posizioni:
            esito["gia"] += 1
        elif not _dentro(punto):
            esito["fuori"] += 1
        else:
            albero.colloca(x.asset, *punto, etichetta=x.label)
            esito["spostati"] += 1
    if m:
        nomi = {n.casefold() for n in base.areas.values_list("name", flat=True)}
        for area in PlantLayoutArea.objects.filter(layout=pianta):
            if area.name.casefold() not in nomi:
                nuova = PlantLayoutArea(layout=base, name=area.name, reparto_code=area.reparto_code, color=area.color, notes=area.notes)
                nuova.imposta_punti([porta(m, *p) for p in area.poligono()])
                nuova.save()
                nomi.add(area.name.casefold())
                esito["reparti"] += 1
        _sposta_punti(pianta, base, m)
        from rilevazione_incidenti.models import RilevazioneIncidente

        nuove = {n.casefold(): pk for pk, n in base.areas.values_list("pk", "name")}
        for pk, nome in PlantLayoutArea.objects.filter(layout=pianta).values_list("pk", "name"):
            RilevazioneIncidente.objects.filter(planimetria_area_id=pk).update(planimetria_area_id=nuove[nome.casefold()])
    pianta.refresh_from_db()
    pianta.allineamento = {**(pianta.allineamento or {}), "riunita": {
        "base": base.pk, "il": timezone.now().isoformat(timespec="minutes"), "da": utente, **esito}}
    pianta.save(update_fields=["allineamento", "updated_at"])
    return esito


def _sposta_punti(pianta: PlantLayout, base: PlantLayout, m: list[float]) -> None:
    """I punti indicati in ticket e incidenti seguono la pianta: su una bozza non si vedrebbero piu'."""
    from rilevazione_incidenti.models import RilevazioneIncidente
    from tickets.models import CategoriaTicket, Ticket

    for modello, prefisso in ((Ticket, "mappa"), (RilevazioneIncidente, "planimetria")):
        campi = [f"{prefisso}_layout", f"{prefisso}_x", f"{prefisso}_y"]
        for pk, x, y in list(modello.objects.filter(**{campi[0]: pianta}).values_list("pk", campi[1], campi[2])):
            valori = {campi[0]: base}
            if x is not None and y is not None:
                px, py = porta(m, x, y)
                valori.update({campi[1]: _d(px), campi[2]: _d(py)})
            modello.objects.filter(pk=pk).update(**valori)
    CategoriaTicket.objects.filter(planimetria__iexact=pianta.category).update(planimetria=base.category)


# --- conferma unica delle posizioni lette dai PDF ------------------------------------------


def piante_da_leggere(base: PlantLayout | None) -> list[PlantLayout]:
    if base is None:
        return []
    return [p for p in livelli.livelli_della_base(base) if p.sorgente_pdf and not (p.importazione or {}).get("validata")]


def leggi(pianta: PlantLayout, base: PlantLayout) -> dict:
    """Gli asset riconosciuti sul PDF di una pianta, con il punto sulla principale e se sono certi o da decidere."""
    from . import planimetria_lettura as lettura

    try:
        with pianta.sorgente_pdf.open("rb") as f:
            contenuto = f.read()
    except OSError as exc:
        raise ErroreRiunione("Il PDF della pianta non si trova più: importalo di nuovo.") from exc
    try:
        pagina = lettura.leggi_pagina_pdf(contenuto, 0)
        risultato = lettura.abbina(pianta, pagina=pagina)
    except lettura.ErroreLettura as exc:
        raise ErroreRiunione(str(exc)) from exc
    albero = Albero(base)
    assets = {a.pk: a for a in Asset.objects.filter(pk__in=[p.asset_id for p in risultato.proposte]).select_related("asset_category")}
    righe, a_posto = [], 0
    for p in risultato.proposte:
        asset = assets.get(p.asset_id)
        punto = porta(pianta.matrice, p.x, p.y)
        if asset is None or not _dentro(punto):
            continue
        motivi = [*p.avvisi]
        if p.altri_punti:
            motivi.append("la sigla è scritta in più punti")
        gia = albero.posizioni.get(p.asset_id)
        if gia:
            if albero.distanza(gia, punto) <= SOGLIA_DISTANZA:
                a_posto += 1
                continue
            motivi.append("oggi è collocato in un altro punto")
        righe.append({
            "asset": asset.pk, "nome": asset.name, "sotto": " · ".join(x for x in (p.numero_interno or p.tag, p.categoria, p.reparto) if x),
            "sigla": p.testo_letto, "x": round(punto[0], 2), "y": round(punto[1], 2),
            "pianta": pianta.pk, "pianta_nome": pianta.category, "dove": albero.destinazione(asset, pianta).category,
            "attuale": [round(gia[0], 2), round(gia[1], 2)] if gia else None, "motivo": "; ".join(motivi), "certa": not motivi,
        })
    return {"righe": righe, "a_posto": a_posto, "da_associare": len(risultato.da_associare), "da_creare": len(risultato.da_creare)}


@transaction.atomic
def conferma(base: PlantLayout, scelte: list[tuple[int, int, float, float]]) -> list[tuple[int, str, PlantLayout]]:
    """``scelte``: (asset, pianta letta, x, y) sulla principale. Restituisce i cambi per la timeline."""
    albero = Albero(base)
    assets = {a.pk: a for a in Asset.objects.filter(pk__in=[s[0] for s in scelte]).exclude(status=Asset.STATUS_RETIRED)}
    cambi = []
    for asset_id, pianta_id, x, y in scelte:
        asset = assets.pop(asset_id, None)
        if asset is not None and _dentro((x, y)):
            tipo = albero.colloca(asset, x, y, letta_su=albero.piante.get(pianta_id))
            cambi.append((asset_id, tipo, albero.posizioni[asset_id][2].layout))
    return cambi


# --- reparti ---------------------------------------------------------------------------------


def reparti(base: PlantLayout | None) -> dict:
    """Le aree disegnate con il reparto collegato o proposto, e i reparti con macchine sulla pianta ma senza area."""
    from collections import Counter

    from ..views._helpers_c import _plant_layout_machine_queryset

    if base is None:
        return {"aree": [], "scelte": [], "senza_area": []}
    nomi = sorted({(r or "").strip() for r in _plant_layout_machine_queryset().exclude(status=Asset.STATUS_RETIRED)
                   .order_by().values_list("reparto", flat=True).distinct()} - {""}, key=str.casefold)
    albero = Albero(base)
    per_nome = {n.casefold(): n for n in nomi}
    macchine = [
        (x, y, r) for pk, r in Asset.objects.filter(pk__in=[a for a in albero.posizioni if a in albero.macchine]).values_list("pk", "reparto")
        for x, y, _m in [albero.posizioni[pk]] if (r or "").strip()
    ]
    aree = []
    for area in base.areas.order_by("sort_order", "name", "id"):
        dentro = Counter((r or "").strip() for x, y, r in macchine if area.contiene(x, y))
        proposta, perche, quota = "", "", 0.0
        if not area.reparto_code:
            if dentro:
                proposta, quante = dentro.most_common(1)[0]
                perche = f"{quante} macchine su {sum(dentro.values())} dentro l'area"
                quota = quante / sum(dentro.values())
            elif area.name.strip().casefold() in per_nome:
                proposta, perche = per_nome[area.name.strip().casefold()], "stesso nome"
        aree.append({"area": area, "dentro": sum(dentro.values()), "proposta": proposta, "perche": perche, "quota": quota,
                     "valore": area.reparto_code or proposta})
    collegati = {a["area"].reparto_code.casefold() for a in aree if a["area"].reparto_code}
    conta = Counter((r or "").strip() for _x, _y, r in macchine)
    extra = {a["area"].reparto_code for a in aree if a["area"].reparto_code} - set(nomi)
    return {"aree": aree, "scelte": sorted({*nomi, *extra}, key=str.casefold), "da_collegare": sum(1 for a in aree if not a["area"].reparto_code),
            "senza_area": [(n, q) for n, q in conta.most_common() if n.casefold() not in collegati]}


# --- verifiche impianti come livelli -----------------------------------------------------------

_STATI_PUNTO = {
    "cat0": ("legal", "Da sistemare"), "cat1": ("late", "Da sistemare"), "fixed": ("ok", "Sistemato"),
    "ok": ("ok", "A posto"), "unknown": ("repair", "Mai verificato"),
}


def piante_verifiche(base: PlantLayout | None) -> list[dict]:
    if base is None:
        return []
    return [
        {"layout": x, "allineata": bool(matrice_verifica(x, base)), "punteggio": (x.allineamento or {}).get("punteggio"),
         "punti": x.points.count()}
        for x in PeriodicCheckLayout.objects.filter(is_active=True, check_type__is_active=True)
        .select_related("check_type", "check_type__system").order_by("check_type__name")
    ]


def matrice_verifica(layout: PeriodicCheckLayout, base: PlantLayout) -> list[float] | None:
    dati = layout.allineamento or {}
    return dati.get("matrice") if dati.get("base") == base.pk and dati.get("base_immagine") == base.image.name else None


def _pagina_verifica(layout: PeriodicCheckLayout, dpi: int = 170):
    import io

    import fitz

    with layout.source_pdf.open("rb") as f, fitz.open(stream=f.read(), filetype="pdf") as doc:
        pagina = doc[layout.page_index]
        return _apri(io.BytesIO(pagina.get_pixmap(dpi=dpi, alpha=False).tobytes("png"))), (pagina.rect.width, pagina.rect.height)


def allinea_verifica(layout: PeriodicCheckLayout, base: PlantLayout) -> dict:
    from .planimetria_allinea import allinea
    from .planimetria_pagina import Riquadro

    try:
        img, (w, h) = _pagina_verifica(layout)
        with base.image.open("rb") as fb:
            esito = allinea(img, _apri(fb), [
                Riquadro(a[0] / w * 100, a[1] / h * 100, a[2] / w * 100, a[3] / h * 100) for a in layout.exclude_areas or []
            ])
    except (OSError, ValueError, RuntimeError) as exc:
        raise ErroreRiunione("La planimetria della verifica non si legge.") from exc
    if esito is None or not esito.buono:
        raise ErroreRiunione("I muri non combaciano con la pianta principale: la verifica resta nella sua scheda.")
    layout.allineamento = {
        "base": base.pk, "base_immagine": base.image.name, "punteggio": round(esito.punteggio, 3),
        "matrice": livelli.calcola_matrice(esito.punti, img.size, livelli.dimensioni_immagine(base)),
    }
    layout.save(update_fields=["allineamento"])
    return {"punteggio": layout.allineamento["punteggio"]}


def livelli_verifiche(base: PlantLayout | None) -> list[dict]:
    """Punti delle verifiche (luci, differenziali) come livelli della mappa. Gli id sono negativi: non sono piante."""
    from django.urls import reverse

    from . import periodic_checks as checks
    from .periodic_stats import type_stats

    out = []
    for riga in piante_verifiche(base):
        layout = riga["layout"]
        m = matrice_verifica(layout, base)
        if not m:
            continue
        tipo: PeriodicCheckType = layout.check_type
        stats = type_stats(tipo)
        if stats.layout is None or stats.layout.pk != layout.pk:
            continue
        w, h = _pagina_punti(layout)
        url = reverse("assets:periodic_check_type_detail", args=[tipo.pk]) + "?tab=panoramica"
        marker = []
        for p in stats.points:
            x, y = porta(m, p.x / w * 100, p.y / h * 100)
            if not _dentro((x, y)):
                continue
            allerta, testo = _STATI_PUNTO.get(p.state, ("repair", ""))
            marker.append({
                "id": f"V{layout.pk}-{p.code}", "asset_id": None, "label": p.code, "x_percent": round(x, 2), "y_percent": round(y, 2),
                "machine": {"name": f"{tipo.name}: {p.code}", "category": tipo.system.name, "status": p.category or testo,
                            "reparto": "", "detail_url": url, "detail_label": "Apri la verifica"},
                "alert": allerta, "alert_label": testo, "open_tickets": 0, "tickets": [], "area_ids": [], "livello": -layout.pk,
            })
        stato = checks.type_state(tipo)
        out.append({
            "id": -layout.pk, "nome": tipo.name, "pianta": f"{tipo.system.name} · {checks.STATE_LABELS[stato].lower()}", "colore": "#0F766E",
            "da_verificare": False, "verifica": True, "markers": marker,
        })
    return out


def _pagina_punti(layout: PeriodicCheckLayout) -> tuple[float, float]:
    from ..views_verifiche import _layout_page_size

    return _layout_page_size(layout)
