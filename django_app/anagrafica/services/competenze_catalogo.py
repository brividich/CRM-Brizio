"""Catalogo unico delle competenze (Struttura Fase 5).

La stessa competenza («Lettura del disegno», «Set-up macchina»…) compare in più
mansioni: ogni mansione tiene la sua voce con minimo e requisiti, il catalogo le
lega per nome. Da qui:

- una competenza si rinomina una volta e vale per tutte le mansioni;
- due voci scritte in modo diverso si uniscono;
- la persona ha un solo livello per competenza (``LivelloCompetenza``), valido su tutte le mansioni;
- la matrice persone × competenze dice chi sa fare cosa, al di là della mansione.
"""
from __future__ import annotations

import re

from django.db import transaction
from django.utils import timezone

from ..models import (
    AbilitazioneMacchina, CompetenzaCatalogo, CompetenzaSkm, LivelloCompetenza, ValutazioneCompetenzaStorico,
    VoceMacchinaCatalogo, ordinale_livello,
)
from ..models_skillmatrix import SkillMatrixConfig


def chiave(nome: str) -> str:
    return re.sub(r"\s+", " ", (nome or "").strip()).casefold()[:160]


def collega(voce: VoceMacchinaCatalogo) -> CompetenzaCatalogo | None:
    """Lega la voce al catalogo per nome (crea la competenza se manca)."""
    k = chiave(voce.nome)
    if not k:
        return None
    cat = CompetenzaCatalogo.objects.filter(chiave=k).first()
    if cat is None:
        cat = CompetenzaCatalogo.objects.create(nome=" ".join(voce.nome.split())[:150], chiave=k)
    elif not cat.attiva:
        cat.attiva = True
        cat.save(update_fields=["attiva", "updated_at"])
    if voce.catalogo_id != cat.pk:
        voce.catalogo = cat
        voce.save(update_fields=["catalogo"])
    return cat


def elenco() -> list[dict]:
    """Competenze del catalogo usate da almeno una mansione attiva, con mansioni e persone valutate."""
    voci = list(VoceMacchinaCatalogo.objects.filter(catalogo__isnull=False, attiva=True, mansione__isnull=False)
                .select_related("mansione", "catalogo", "corso").order_by("mansione__display"))
    valutate: dict[int, set[int]] = {}
    for cat_id, lid in LivelloCompetenza.objects.values_list("catalogo_id", "legacy_anagrafica_id"):
        valutate.setdefault(cat_id, set()).add(lid)
    righe: dict[int, dict] = {}
    for v in voci:
        r = righe.setdefault(v.catalogo_id, {"catalogo": v.catalogo, "mansioni": [], "requisiti": set(), "corsi": []})
        r["mansioni"].append(v.mansione)
        if v.corso_id and v.corso not in r["corsi"]:
            r["corsi"].append(v.corso)
        if v.corso_id or v.qualifica_id or v.processo_mpq_id:
            r["requisiti"].add(v.mansione_id)
    out = []
    for cat_id, r in righe.items():
        r["n_persone"] = len(valutate.get(cat_id, ()))
        r["n_requisiti"] = len(r.pop("requisiti"))
        out.append(r)
    out.sort(key=lambda r: (-len(r["mansioni"]), r["catalogo"].nome.casefold()))
    return out


@transaction.atomic
def rinomina(cat: CompetenzaCatalogo, nuovo_nome: str) -> int:
    """Nuovo nome per la competenza e per tutte le sue voci. Ritorna quante voci ha toccato."""
    nuovo = " ".join((nuovo_nome or "").split())[:150]
    if not nuovo:
        raise ValueError("Il nome è obbligatorio.")
    k = chiave(nuovo)
    altra = CompetenzaCatalogo.objects.filter(chiave=k).exclude(pk=cat.pk).first()
    if altra is not None:
        raise ValueError(f"Esiste già la competenza «{altra.nome}»: usa «Unisci» invece di rinominare.")
    cat.nome, cat.chiave = nuovo, k
    cat.save(update_fields=["nome", "chiave", "updated_at"])
    return VoceMacchinaCatalogo.objects.filter(catalogo=cat).update(nome=nuovo)


@transaction.atomic
def unisci(da: CompetenzaCatalogo, in_: CompetenzaCatalogo) -> int:
    """Le voci di ``da`` passano a ``in_`` (col suo nome); ``da`` si spegne. Seguono richieste e sessioni formative.

    Una mansione che ha già entrambe le competenze attive non si unisce: i livelli
    registrati sulle due voci andrebbero scelti a mano.
    """
    from ..models_richieste import RichiestaCompetenze
    from ..models_sessioni import SessioneFormativa, SessioneRiga
    from .competenze_ricalcolo import ricalcola
    from .sessioni import allinea_righe

    if da.pk == in_.pk:
        raise ValueError("Una competenza non si unisce a sé stessa.")
    doppie = (set(VoceMacchinaCatalogo.objects.filter(catalogo=da, attiva=True).values_list("mansione_id", flat=True))
              & set(VoceMacchinaCatalogo.objects.filter(catalogo=in_, attiva=True).values_list("mansione_id", flat=True)))
    doppie.discard(None)
    if doppie:
        nomi = ", ".join(CompetenzaSkm.objects.filter(pk__in=doppie).order_by("display").values_list("display", flat=True))
        raise ValueError(f"Queste mansioni hanno già entrambe le competenze: {nomi}. Togline una dalla mansione, poi unisci.")
    n = VoceMacchinaCatalogo.objects.filter(catalogo=da).update(catalogo=in_, nome=in_.nome)
    RichiestaCompetenze.objects.filter(competenza=da).update(competenza=in_)
    for r in da.richieste_insieme.all():
        r.altre_competenze.add(in_)
        r.altre_competenze.remove(da)
    # Chieste tutte e due nella stessa richiesta: resta una volta sola.
    for r in RichiestaCompetenze.objects.filter(competenza=in_, altre_competenze=in_):
        r.altre_competenze.remove(in_)
    SessioneRiga.objects.filter(catalogo=da).update(catalogo=in_)
    # Chi ha un livello su tutte e due tiene quello della competenza che resta.
    gia = set(LivelloCompetenza.objects.filter(catalogo=in_).values_list("legacy_anagrafica_id", flat=True))
    for x in LivelloCompetenza.objects.filter(catalogo=da):
        if x.legacy_anagrafica_id in gia:
            x.delete()
        else:
            x.catalogo = in_
            x.save(update_fields=["catalogo"])
    ValutazioneCompetenzaStorico.objects.filter(catalogo=da).update(catalogo=in_)
    da.attiva = False
    da.save(update_fields=["attiva", "updated_at"])
    # Chi aveva due livelli ora ne ha uno solo: sessioni aperte e mansioni lo seguono.
    persone = dict(LivelloCompetenza.objects.filter(catalogo=in_).values_list("legacy_anagrafica_id", "livello"))
    for lid in set(SessioneRiga.objects.filter(catalogo=in_, sessione__stato__in=SessioneFormativa.STATI_APERTI)
                   .values_list("legacy_anagrafica_id", flat=True)):
        allinea_righe(lid, in_.pk, persone.get(lid, ""), da="Unione delle competenze")
    ricalcola(persone, mansioni_ids=VoceMacchinaCatalogo.objects.filter(catalogo=in_, attiva=True, mansione__isnull=False)
              .values_list("mansione_id", flat=True), motivo="competenze unite")
    return n


def livelli_persone(legacy_ids) -> dict[tuple[int, int], str]:
    """{(persona, competenza del catalogo): livello} per tutte le persone indicate."""
    ids = [int(i) for i in legacy_ids if i]
    if not ids:
        return {}
    return {(lid, cat): lv for lid, cat, lv in LivelloCompetenza.objects.filter(legacy_anagrafica_id__in=ids)
            .values_list("legacy_anagrafica_id", "catalogo_id", "livello")}


def livelli_persona(legacy_id: int) -> dict[int, str]:
    """{competenza del catalogo: livello} della persona."""
    return {cat: lv for (_lid, cat), lv in livelli_persone([legacy_id]).items()}


@transaction.atomic
def scrivi_livello(legacy_id: int, catalogo_id: int, livello: str, *, voce: VoceMacchinaCatalogo | None = None,
                   mansione_id=None, nome: str = "", da: str = "") -> str | None:
    """Unico punto che scrive il livello di una persona su una competenza ('' = non più valutata), con lo storico.

    Ritorna il livello di prima, ``None`` se non cambia niente. Non tocca i livelli sulle mansioni: chi chiama
    fa seguire ``competenze_ricalcolo.ricalcola`` sulla persona.
    """
    attuale = LivelloCompetenza.objects.filter(legacy_anagrafica_id=legacy_id, catalogo_id=catalogo_id).first()
    prima = attuale.livello if attuale else ""
    livello = livello or ""
    if prima == livello:
        return None
    if livello:
        LivelloCompetenza.objects.update_or_create(
            legacy_anagrafica_id=legacy_id, catalogo_id=catalogo_id,
            defaults={"livello": livello, "valutato_da": (da or "")[:200], "valutato_il": timezone.now()})
    else:
        attuale.delete()
    nome = nome or (voce.nome if voce else CompetenzaCatalogo.objects.values_list("nome", flat=True).get(pk=catalogo_id))
    ValutazioneCompetenzaStorico.objects.create(
        legacy_anagrafica_id=legacy_id, voce=voce, catalogo_id=catalogo_id, mansione_id=mansione_id,
        competenza_nome=nome[:150], livello_prima=prima, livello=livello, valutato_da=(da or "")[:200])
    from .sessioni import allinea_righe

    allinea_righe(legacy_id, catalogo_id, livello, da=da)
    return prima


def storico_persona(legacy_id: int, limit: int = 40) -> list[ValutazioneCompetenzaStorico]:
    return list(ValutazioneCompetenzaStorico.objects.filter(legacy_anagrafica_id=legacy_id)
                .select_related("mansione")[:limit])


def matrice(reparto_id: int | None = None) -> dict:
    """Persone in lista (sul reparto, se dato) × competenze del catalogo: il livello della persona."""
    from core import naming
    from core.legacy_anagrafica import fetch_anagrafica_rows

    abil = AbilitazioneMacchina.objects.filter(in_lista=True, competenza__isnull=False, competenza__attiva=True)
    if reparto_id:
        from django.db.models import Q

        abil = abil.filter(Q(competenza__area__reparto_id=reparto_id)
                           | Q(competenza__area__isnull=True, competenza__reparto_id=reparto_id))
    # Gli ex dipendenti non sono nella matrice: restano in lista solo per lo storico.
    from .organigramma_albero import cessati_legacy_ids

    cessati = cessati_legacy_ids()
    in_forza = [(pk, lid) for pk, lid in abil.values_list("pk", "legacy_anagrafica_id") if lid not in cessati]
    abil_ids = [pk for pk, _lid in in_forza]
    persone_di: dict[int, set[int]] = {}   # mansione → persone in lista
    for mid, lid in AbilitazioneMacchina.objects.filter(pk__in=abil_ids).values_list("competenza_id", "legacy_anagrafica_id"):
        persone_di.setdefault(mid, set()).add(lid)
    colonne: dict[int, CompetenzaCatalogo] = {}
    richieste: set[tuple[int, int]] = set()   # (persona, competenza) chieste da una sua mansione
    # Anche le competenze richieste ma mai valutate: colonna vuota, si vede il buco.
    for v in (VoceMacchinaCatalogo.objects.filter(mansione__abilitazioni__pk__in=abil_ids, attiva=True,
                                                  catalogo__isnull=False).select_related("catalogo").distinct()):
        colonne.setdefault(v.catalogo_id, v.catalogo)
        richieste.update((lid, v.catalogo_id) for lid in persone_di.get(v.mansione_id, ()))
    persone_ids = sorted({lid for _pk, lid in in_forza})
    celle = {k: lv for k, lv in livelli_persone(persone_ids).items() if k[1] in colonne}
    nomi = {int(r["id"]): naming.nome_completo(r.get("nome"), r.get("cognome"))
            for r in fetch_anagrafica_rows(ids=persone_ids)} if persone_ids else {}
    cols = sorted(colonne.values(), key=lambda c: c.nome.casefold())
    righe = [{"legacy_id": pid, "nome": nomi.get(pid, f"#{pid}"),
              "livelli": [celle.get((pid, c.pk), "") for c in cols],
              "celle": [(celle.get((pid, c.pk), ""), (pid, c.pk) in richieste) for c in cols]} for pid in persone_ids]
    righe.sort(key=lambda r: r["nome"].casefold())
    mancano = {k for k in richieste if not celle.get(k)}
    per_colonna: dict[int, int] = {}
    for _lid, cat in mancano:
        per_colonna[cat] = per_colonna.get(cat, 0) + 1
    return {"colonne": cols, "righe": righe, "da_valutare": len(mancano),
            "da_valutare_colonne": [per_colonna.get(c.pk, 0) for c in cols]}


def persone_da_valutare() -> int:
    """Persone in forza con almeno una competenza chiesta da una loro mansione e mai valutata (Panoramica)."""
    from .organigramma_albero import cessati_legacy_ids

    chieste: dict[int, set[int]] = {}
    for mid, cat in VoceMacchinaCatalogo.objects.filter(
            attiva=True, catalogo__isnull=False, mansione__attiva=True).values_list("mansione_id", "catalogo_id"):
        chieste.setdefault(mid, set()).add(cat)
    di_persona: dict[int, set[int]] = {}
    for lid, mid in AbilitazioneMacchina.objects.filter(in_lista=True, competenza__attiva=True).values_list(
            "legacy_anagrafica_id", "competenza_id"):
        if mid in chieste:
            di_persona.setdefault(lid, set()).update(chieste[mid])
    if not di_persona:
        return 0
    valutate: dict[int, set[int]] = {}
    for lid, cat in LivelloCompetenza.objects.exclude(livello="").values_list("legacy_anagrafica_id", "catalogo_id"):
        valutate.setdefault(lid, set()).add(cat)
    cessati = cessati_legacy_ids()
    return sum(1 for lid, cats in di_persona.items() if lid not in cessati and cats - valutate.get(lid, set()))


MAX_VALUTA = 300


@transaction.atomic
def valuta_persone(legacy_ids, catalogo_id: int, livello: str, *, solo_nuove: bool = False, da: str = "") -> dict:
    """Lo stesso livello su una competenza per una o più persone, dalla matrice. '' = torna «non valutata».

    Solo chi ha la competenza in una sua mansione, o l'ha già valutata. ``solo_nuove``: chi ha già un livello
    non si tocca. Ritorna le persone scritte e i livelli sulle mansioni che ne seguono.
    """
    from ..models import LivelloSkm
    from .competenze_ricalcolo import ricalcola

    if livello and livello not in LivelloSkm.values:
        raise ValueError("Livello non valido.")
    ids = list(dict.fromkeys(int(i) for i in legacy_ids))
    if not ids or len(ids) > MAX_VALUTA:
        raise ValueError(f"Scegli da 1 a {MAX_VALUTA} persone.")
    cat = CompetenzaCatalogo.objects.filter(pk=catalogo_id).first()
    if cat is None:
        raise ValueError("La competenza non c'è più: ricarica la pagina.")
    voci = {v.mansione_id: v for v in VoceMacchinaCatalogo.objects.filter(
        catalogo=cat, attiva=True, mansione__attiva=True)}
    voce_di = {lid: voci[mid] for lid, mid in AbilitazioneMacchina.objects.filter(
        legacy_anagrafica_id__in=ids, in_lista=True, competenza_id__in=list(voci))
        .values_list("legacy_anagrafica_id", "competenza_id")}
    gia = {lid for (lid, c), lv in livelli_persone(ids).items() if c == cat.pk and lv}
    if fuori := [i for i in ids if i not in voce_di and i not in gia]:
        raise ValueError(f"Nessuna mansione di {'questa persona' if len(fuori) == 1 else f'{len(fuori)} persone'} chiede "
                         f"«{cat.nome}»: ricarica la pagina.")
    scritte = []
    for lid in ids:
        if solo_nuove and lid in gia:
            continue
        voce = voce_di.get(lid)
        if scrivi_livello(lid, cat.pk, livello, voce=voce, mansione_id=voce.mansione_id if voce else None,
                          nome=cat.nome, da=da) is not None:
            scritte.append(lid)
    cambi = ricalcola(scritte, motivo="livelli sulle competenze cambiati")["cambi"] if scritte else []
    return {"scritte": scritte, "cambi": cambi, "nome": cat.nome}


# ---------------------------------------------------------------------------
# Scheda della singola competenza: ruoli → mansioni → persone → requisiti
# ---------------------------------------------------------------------------
STATO_OK = "ok"
STATO_SOTTO = "sotto"
STATO_REQUISITO = "requisito"
STATO_DA_VALUTARE = "da_valutare"
STATI_SCHEDA = {
    STATO_REQUISITO: "Manca il requisito",
    STATO_DA_VALUTARE: "Da valutare",
    STATO_SOTTO: "Da formare",
    STATO_OK: "La sa fare",
}


def riquadri(cat: CompetenzaCatalogo, voci) -> list[dict]:
    """Dove serve la competenza: processi, reparti, centri di costo e mansioni, con quante mansioni ognuno.

    Ogni voce apre «Esplora la struttura» già ristretta a questa competenza.
    """
    from urllib.parse import urlencode

    from django.urls import reverse

    base = reverse("anagrafica:esplora_struttura")
    gruppi: dict[str, dict] = {"processo": {}, "area": {}, "centro": {}}
    mansioni = []
    for v in voci:
        m = v.mansione
        centro = m.area.centro_di_costo if m.area_id else None
        for k, o in (("processo", m.processo_sgi), ("area", m.area), ("centro", centro)):
            if o is not None:
                gruppi[k].setdefault(o.pk, {"nome": o.nome, "n": 0, "url": f"{base}?{urlencode({k: o.pk, 'cat': cat.pk})}"})["n"] += 1
        mansioni.append({"nome": m.nome, "n": None, "url": reverse("anagrafica:mansionario_mansione", args=[m.pk]) + "#competenze"})
    return [{"titolo": t, "voci": sorted(x, key=lambda y: y["nome"].casefold())} for t, x in (
        ("Processi", gruppi["processo"].values()), ("Reparti", gruppi["area"].values()),
        ("Centri di costo", gruppi["centro"].values()), ("Mansioni", mansioni))]


def per_livello(persone: list[dict]) -> list[dict]:
    """Quante persone a ogni livello, da 0 a 3 più «non valutata» (chiave «-»)."""
    from ..models_skillmatrix import LIVELLI_COMPETENZA

    conta: dict[str, int] = {}
    for p in persone:
        conta[p["livello"] or "-"] = conta.get(p["livello"] or "-", 0) + 1
    out = [{"chiave": c, "codice": str(n), "parola": parola, "n": conta.get(c, 0)} for c, (n, parola) in LIVELLI_COMPETENZA.items()]
    return [*out, {"chiave": "-", "codice": "–", "parola": "Non valutata", "n": conta.get("-", 0)}]


def scheda(cat: CompetenzaCatalogo) -> dict:
    """Tutto quello che riguarda una competenza, visto da lei.

    Il livello di ogni persona su ogni mansione si calcola con la stessa funzione
    della scheda della mansione (``mansionario_competenze.valuta``): stessi numeri,
    compreso il tetto «I» quando manca il requisito formale.
    """
    from core import naming
    from core.legacy_anagrafica import fetch_anagrafica_rows

    from . import mansionario_competenze as comp_svc
    from .mansionario_struttura import TIPI_MANSIONE

    voci = list(VoceMacchinaCatalogo.objects.filter(
        catalogo=cat, attiva=True, mansione__isnull=False, mansione__attiva=True, mansione__tipo__in=TIPI_MANSIONE,
    ).select_related("mansione__area__centro_di_costo", "mansione__processo_sgi", "corso", "qualifica", "processo_mpq")
        .prefetch_related("mansione__ruoli").order_by("mansione__display"))
    voce_di = {v.mansione_id: v for v in voci}
    abil = list(AbilitazioneMacchina.objects.filter(competenza_id__in=list(voce_di), in_lista=True))
    ids = sorted({a.legacy_anagrafica_id for a in abil})
    anag = {int(r["id"]): r for r in fetch_anagrafica_rows(ids=ids)} if ids else {}
    requisiti = comp_svc.Requisiti(ids, voci)
    config = SkillMatrixConfig.get_instance()

    # Ruoli: quelli delle mansioni che chiedono la competenza (il filo a ritroso).
    ruoli: dict[int, dict] = {}
    for v in voci:
        for r in v.mansione.ruoli.all():
            ruoli.setdefault(r.pk, {"ruolo": r, "mansioni": []})["mansioni"].append(v.mansione)

    persone: dict[int, dict] = {}
    per_mansione = {v.mansione_id: {"voce": v, "mansione": v.mansione, "in_lista": 0, "ok": 0} for v in voci}
    for a in abil:
        v = voce_di[a.competenza_id]
        riga = comp_svc.valuta(a, voci=[v], config=config, requisiti=requisiti).voci[0]
        salvato = requisiti.livello(v, a.legacy_anagrafica_id)
        sospesa = a.stato == AbilitazioneMacchina.STATO_SOSPESA
        if riga["requisito"]:
            stato = STATO_REQUISITO
        elif not salvato:
            stato = STATO_DA_VALUTARE
        elif riga["sotto"]:
            stato = STATO_SOTTO
        else:
            stato = STATO_OK
        r = anag.get(a.legacy_anagrafica_id, {})
        p = persone.setdefault(a.legacy_anagrafica_id, {
            "legacy_id": a.legacy_anagrafica_id,
            "nome": naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{a.legacy_anagrafica_id}",
            "reparto": (r.get("reparto") or "").strip(),
            "mansioni": [], "livello": "", "requisiti": [],
        })
        p["mansioni"].append({"mansione": v.mansione, "livello": riga["livello"], "minimo": riga["minimo"],
                              "stato": stato, "requisito": riga["requisito"], "sospesa": sospesa})
        if ordinale_livello(riga["livello"]) > ordinale_livello(p["livello"]):
            p["livello"] = riga["livello"]
        if riga["requisito"] and riga["requisito"] not in p["requisiti"]:
            p["requisiti"].append(riga["requisito"])
        if not sospesa:
            per_mansione[v.mansione_id]["in_lista"] += 1
            per_mansione[v.mansione_id]["ok"] += stato == STATO_OK

    # Una persona, uno stato: il problema più urgente fra le sue mansioni attive.
    priorita = [STATO_REQUISITO, STATO_DA_VALUTARE, STATO_SOTTO, STATO_OK]
    for p in persone.values():
        attive = [m for m in p["mansioni"] if not m["sospesa"]] or p["mansioni"]
        p["stato"] = min((m["stato"] for m in attive), key=priorita.index)
        p["stato_label"] = STATI_SCHEDA[p["stato"]]
        p["sospesa"] = all(m["sospesa"] for m in p["mansioni"])
        # Dove intervenire: la prima mansione con quel problema.
        p["mansione_da_fare"] = next((m["mansione"] for m in attive if m["stato"] == p["stato"]), None)
    elenco = sorted(persone.values(), key=lambda p: (p["sospesa"], priorita.index(p["stato"]), p["nome"].casefold()))
    conta = {s: sum(1 for p in elenco if p["stato"] == s and not p["sospesa"]) for s in priorita}

    # Requisiti formali: chi è in lista senza il corso, la qualifica o il MOD.128 valido.
    corsi: dict[int, dict] = {}
    altri: dict[tuple, dict] = {}
    for v in voci:
        in_lista = [a.legacy_anagrafica_id for a in abil
                    if a.competenza_id == v.mansione_id and a.stato != AbilitazioneMacchina.STATO_SOSPESA]
        if v.corso_id:
            c = corsi.setdefault(v.corso_id, {"corso": v.corso, "mansioni": [], "mancanti": set()})
            c["mansioni"].append(v.mansione)
            c["mancanti"] |= {lid for lid in in_lista if (lid, v.corso_id) not in requisiti.corsi_ok}
        for tipo, obj in (("qualifica", v.qualifica), ("MOD.128", v.processo_mpq)):
            if obj is None:
                continue
            q = altri.setdefault((tipo, obj.pk), {"tipo": tipo, "oggetto": obj, "mansioni": [], "mancanti": set()})
            q["mansioni"].append(v.mansione)
            vista = VoceMacchinaCatalogo(qualifica=v.qualifica if tipo == "qualifica" else None,
                                         processo_mpq=v.processo_mpq if tipo == "MOD.128" else None)
            q["mancanti"] |= {lid for lid in in_lista if requisiti.mancante(vista, lid)}

    def _nomi(ids_):
        return sorted(({"legacy_id": i, "nome": persone[i]["nome"]} for i in ids_ if i in persone),
                      key=lambda x: x["nome"].casefold())

    req_corsi = [{**c, "mancanti": _nomi(c["mancanti"])} for c in corsi.values()]
    req_altri = [{**q, "mancanti": _nomi(q["mancanti"])} for q in altri.values()]

    # Quando è stata valutata l'ultima volta la persona, per la colonna «Valutata il».
    valutata: dict[int, object] = {}
    for lid, quando in (ValutazioneCompetenzaStorico.objects.filter(catalogo=cat, legacy_anagrafica_id__in=ids)
                        .order_by("valutato_il").values_list("legacy_anagrafica_id", "valutato_il")):
        valutata[lid] = quando
    for p in elenco:
        p["valutata_il"] = valutata.get(p["legacy_id"])

    storico = list(ValutazioneCompetenzaStorico.objects.filter(catalogo=cat)
                   .select_related("mansione").order_by("-valutato_il", "-pk")[:25])
    ids_storico = {s.legacy_anagrafica_id for s in storico} - set(anag)
    if ids_storico:
        anag.update({int(r["id"]): r for r in fetch_anagrafica_rows(ids=sorted(ids_storico))})
    for s in storico:
        r = anag.get(s.legacy_anagrafica_id, {})
        s.persona_nome = naming.nome_completo(r.get("nome"), r.get("cognome")) or f"#{s.legacy_anagrafica_id}"

    return {
        "voci": voci,
        "ruoli": sorted(ruoli.values(), key=lambda r: r["ruolo"].nome.casefold()),
        "mansioni": list(per_mansione.values()),
        "persone": elenco,
        "conta": conta,
        "req_corsi": req_corsi,
        "req_altri": req_altri,
        "n_requisiti_mancanti": sum(len(c["mancanti"]) for c in req_corsi) + sum(len(q["mancanti"]) for q in req_altri),
        "storico": storico,
    }
