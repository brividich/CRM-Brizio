"""Catalogo delle mansioni della Qualità (Excel) → reparti, centri di costo e mansioni del portale (22/12/2026).

Il file ha un foglio «MEGA MANSIONI» con una riga per mansione: processo, ruolo, reparto, centro di costo,
mansione, responsabile (Y = quel ruolo guida il reparto), abilitazione. Da qui:

- ogni reparto del file diventa un reparto vero, col suo responsabile: niente più aree dentro i reparti
  (``services/reparto_unico.py``). Un'area di oggi prende il nome del reparto e tiene persone e storico;
- il capo di oggi resta: il reparto nuovo eredita chi guida l'area (o il reparto) da cui nasce;
- le mansioni si abbinano per nome o codice macchina; livelli e storico non si toccano.

Gira sempre dentro una transazione: in prova si annulla tutto e resta il rapporto. Non cancella nulla. Le
scelte dubbie (un reparto che somiglia a un'area di oggi, una mansione con un nome simile) le decide la
persona nell'anteprima: finché mancano, ``Rapporto.sospese`` non è vuoto e la pagina non carica.
"""
from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from django.db import transaction

from .. import struttura_v8_dati as V8
from ..models import AmbitoRuolo, AreaAziendale, CentroDiCosto, CompetenzaSkm, Reparto, RuoloOperativo
from ..models_skillmatrix import AbilitazioneMacchina
from . import mansionario_struttura as mstr
from . import reparto_unico, struttura_aree
from . import struttura_v8 as v8

FOGLIO = "MEGA MANSIONI"
COLONNE = ("PROCESSO", "RUOLO", "REPARTO", "CENTRO DI COSTO", "MANSIONE", "RESPONSABILE", "ABILITAZIONE")
MAX_RIGHE = 5000
NUOVO = 0          # scelta «è nuovo»
SOMIGLIA = 0.72    # sotto questa somiglianza il nome non si propone


def _pulito(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def norma(testo: str) -> str:
    """Confronto dei nomi: senza maiuscole, accenti, apostrofi e spazi doppi («QUALITA'» = «QUALITÀ»)."""
    t = unicodedata.normalize("NFKD", _pulito(testo).replace("'", "").replace("’", ""))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


@dataclass
class RepartoFile:
    nome: str
    centro: str = ""
    ruolo: str = ""          # ruolo responsabile
    processo: str = ""       # processo della riga RESPONSABILE = Y
    mansioni: list[dict] = field(default_factory=list)

    @property
    def chiave(self) -> str:
        return norma(self.nome)


@dataclass
class Rapporto(v8.Rapporto):
    reparti: list[dict] = field(default_factory=list)          # una riga per reparto del file, con la scelta
    simili: list[dict] = field(default_factory=list)           # mansioni nuove con un nome simile a una di oggi
    sospese: list[str] = field(default_factory=list)           # scelte ancora da fare
    capi_nuovi: list = field(default_factory=list)             # reparti che hanno ereditato il capo


# ── Lettura ─────────────────────────────────────────────────────────────────

def leggi(contenuto: bytes) -> list[RepartoFile]:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - file non Excel, protetto o rovinato
        raise ValueError("Il file non si apre: serve un Excel .xlsx non protetto.") from exc
    if FOGLIO not in wb.sheetnames:
        raise ValueError(f"Manca il foglio «{FOGLIO}».")
    righe = wb[FOGLIO].iter_rows(values_only=True)
    testata = [_pulito(c).upper() for c in next(righe, ())]
    mancano = [c for c in COLONNE if c not in testata]
    if mancano:
        raise ValueError("Mancano le colonne: " + ", ".join(mancano) + ".")
    pos = {c: testata.index(c) for c in COLONNE}
    reparti: dict[str, RepartoFile] = {}
    viste: set[tuple[str, str]] = set()
    for n, riga in enumerate(righe, start=2):
        if n > MAX_RIGHE:
            raise ValueError(f"Il foglio supera {MAX_RIGHE} righe.")
        r = {c: _pulito(riga[i]) if i < len(riga) else "" for c, i in pos.items()}
        if not r["REPARTO"] or not r["MANSIONE"]:
            if any(r.values()):
                raise ValueError(f"Riga {n}: servono reparto e mansione.")
            continue
        rep = reparti.setdefault(norma(r["REPARTO"]), RepartoFile(r["REPARTO"][:100]))
        centro = "" if r["CENTRO DI COSTO"].upper() in ("", "N/A", "NA", "-") else r["CENTRO DI COSTO"][:100]
        if centro and rep.centro and norma(centro) != norma(rep.centro):
            raise ValueError(f"Riga {n}: {rep.nome} ha due centri di costo ({rep.centro} e {centro}).")
        rep.centro = rep.centro or centro
        if r["RESPONSABILE"].upper() in ("Y", "SI", "SÌ", "X"):
            if rep.ruolo and norma(rep.ruolo) != norma(r["RUOLO"]):
                raise ValueError(f"Riga {n}: {rep.nome} ha due ruoli responsabili ({rep.ruolo} e {r['RUOLO']}).")
            rep.ruolo, rep.processo = r["RUOLO"], r["PROCESSO"]
            continue  # la «Responsabilità del reparto» nasce dal ruolo responsabile
        chiave = (rep.chiave, norma(r["MANSIONE"]))
        if chiave in viste:
            continue
        viste.add(chiave)
        rep.mansioni.append({"nome": r["MANSIONE"][:255], "ruolo": r["RUOLO"], "processo": r["PROCESSO"],
                             "abilitazione": r["ABILITAZIONE"].upper() in ("Y", "SI", "SÌ", "X")})
    if not reparti:
        raise ValueError("Il foglio non contiene mansioni.")
    doppie = [n for n, q in Counter(norma(m["nome"]) for r in reparti.values() for m in r.mansioni).items() if q > 1]
    if doppie:
        raise ValueError("Mansioni presenti in più reparti: " + "; ".join(sorted(doppie)[:5]) + ".")
    return list(reparti.values())


# ── Abbinamenti proposti ────────────────────────────────────────────────────

class _Indice(v8._Indice):
    """Mansioni di oggi per nome (anche precedente) e, per le macchine, per codice («DM3 - …»)."""

    def metti(self, m: CompetenzaSkm):
        for n in [m.display, m.competenza_key, *mstr.nomi_precedenti(m)]:
            if n:
                self.per_nome.setdefault(norma(n), m)

    def trova(self, nome: str) -> CompetenzaSkm | None:
        m = self.per_nome.get(norma(nome))
        if m is None and (codice := v8._CODICE_MACCHINA.match(nome)):
            m = self.per_nome.get(norma(codice.group(1)))
        return m


def _parole(testo: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", norma(testo)))


def proponi(reparti: list[RepartoFile], indice: _Indice) -> dict[str, tuple[AreaAziendale | None, bool]]:
    """Reparto del file → (area di oggi, è certo). Certo = stesso nome o nessun candidato."""
    aree = {norma(a.nome): a for a in AreaAziendale.objects.select_related("reparto").order_by("is_active", "pk")}
    out: dict[str, tuple[AreaAziendale | None, bool]] = {}
    for r in reparti:
        if r.chiave in aree:
            out[r.chiave] = (aree[r.chiave], True)
    libere = {a.pk: a for a in aree.values() if a.is_active and a.pk not in {x.pk for x, _ in out.values()}}
    voti = []
    for r in reparti:
        if r.chiave in out:
            continue
        conta = Counter(m.area_id for x in r.mansioni if (m := indice.trova(x["nome"])) and m.area_id in libere)
        for a in libere.values():
            parole = _parole(a.nome)
            nome = bool(parole) and parole <= _parole(r.nome)
            if conta[a.pk] or nome:
                voti.append((nome * 1000 + conta[a.pk], r.chiave, a))
    presi: set[int] = set()
    for _v, chiave, a in sorted(voti, key=lambda x: (-x[0], x[1], x[2].pk)):
        if chiave not in out and a.pk not in presi:
            out[chiave] = (a, False)
            presi.add(a.pk)
    for r in reparti:
        out.setdefault(r.chiave, (None, True))
    return out


def _simile(nome: str, candidate: list[CompetenzaSkm]) -> CompetenzaSkm | None:
    n, parole = norma(nome), _parole(nome)
    meglio, punti = None, 0.0
    for m in candidate:
        altro = _parole(m.nome)
        p = 0.9 if altro and (altro <= parole or parole <= altro) else SequenceMatcher(None, n, norma(m.nome)).ratio()
        if p > punti:
            meglio, punti = m, p
    return meglio if punti >= SOMIGLIA else None


# ── Caricamento ─────────────────────────────────────────────────────────────

def _capi_di_oggi() -> dict[int, tuple[int | None, list[int]]]:
    """Area → (capo, co-capi) che valgono oggi: mansione dell'area, suo responsabile, poi il reparto."""
    from . import capi_mansione, capo_team

    in_forza = set(capo_team.mappa_capi())
    reparti = list(Reparto.objects.prefetch_related("responsabili"))
    aree = list(AreaAziendale.objects.prefetch_related("responsabili"))
    tit_rep, tit_area = capi_mansione.titolari_struttura(reparti, aree, in_forza=in_forza)

    def scelti(tit, capo, altri):
        ids = [x for x in dict.fromkeys([*tit, capo, *(d.pk for d in altri)]) if x in in_forza]
        return (ids[0], ids[1:]) if ids else None

    del_reparto = {r.pk: scelti(tit_rep.get(r.pk, []), r.caporeparto_legacy_id, r.responsabili.all()) for r in reparti}
    return {a.pk: scelti(tit_area.get(a.pk, []), a.responsabile_legacy_id, a.responsabili.all())
            or del_reparto.get(a.reparto_id) or (None, []) for a in aree}


def _ruolo(r: Rapporto, nome: str, cache: dict) -> RuoloOperativo | None:
    if not nome:
        return None
    if (k := norma(nome)) in cache:
        return cache[k]
    noto = V8.RUOLI.get(nome)
    sigla = noto[0] if noto else (nome if re.fullmatch(r"[A-Z0-9]{2,6}", nome) else None)
    ruolo = (RuoloOperativo.objects.filter(sigla=sigla).first() if sigla else None) or v8._ruolo(nome) \
        or (v8._ruolo(noto[1]) if noto else None)
    if ruolo is None:
        ambito = (AmbitoRuolo.objects.filter(nome__iexact=V8.AMBITO_STRUTTURA).first()
                  or AmbitoRuolo.objects.filter(alimenta_scheda=True).first())
        ruolo = RuoloOperativo.objects.create(nome=noto[1] if noto else nome, sigla=sigla,
                                              classe=noto[2] if noto else "", ambito=ambito)
        r.add("ruoli", "crea", ruolo.nome, "nessuno lo ha ancora")
    cache[k] = ruolo
    return ruolo


def _processo(r: Rapporto, nome: str, cache: dict, ruoli: dict, user):
    from sistema_gestione.models import Processo
    from sistema_gestione.services.processi import salva_processo

    if not nome:
        return None
    if (k := norma(nome)) in cache:
        return cache[k]
    codice, categoria, tipo, owner = V8.PROCESSI.get(nome.upper(), ("", "", "", ""))
    p = (Processo.objects.filter(codice=codice).first() if codice else None) or Processo.objects.filter(nome__iexact=nome).first()
    if p is None and codice:
        p = Processo(codice=codice, nome=nome, categoria=categoria, tipo=tipo, ruolo_owner=_ruolo(r, owner, ruoli))
        salva_processo(p, motivo="Dal catalogo delle mansioni della Qualità", user=user, nuovo=True)
        r.add("processi", "crea", f"{codice} {nome}")
    elif p is None:
        r.add("processi", "segnala", nome, "non è nel registro dei processi: mansioni lasciate senza processo")
    cache[k] = p
    return p


def _reparto_unico(r: Rapporto, area: AreaAziendale, nome: str, *, ruolo, capi, centro=None, tocca_centro=False,
                   user=None) -> Reparto:
    """L'area diventa il reparto ``nome``: reparto gemello, responsabile, persone e capo di oggi."""
    from . import capi_mansione

    vecchio = area.reparto
    rep = Reparto.objects.filter(nome__iexact=nome).first()
    if rep is None:
        rep = Reparto.objects.create(nome=nome, colore=vecchio.colore if vecchio else "#64748b", ruolo_responsabile=ruolo)
        r.add("reparti", "crea", nome, f"era l'area «{area.nome}» di {vecchio.nome}" if vecchio and area.pk else "")
    cambi = {}
    if rep.nome != nome:
        struttura_aree.rinomina_reparto(rep, nome, user=user)
    if ruolo is not None and rep.ruolo_responsabile_id != ruolo.pk:
        cambi["ruolo_responsabile"] = ruolo
        r.add("reparti", "aggiorna", nome, f"ruolo responsabile {ruolo.nome}")
    if not rep.is_active:
        cambi["is_active"] = True
    if cambi:
        for k, v in cambi.items():
            setattr(rep, k, v)
        rep.save(update_fields=list(cambi))
    if area.nome != nome:
        r.add("reparti", "rinomina", nome, f"era «{area.nome}»: persone e storico restano")
    if tocca_centro and centro is not None and area.centro_di_costo_id != centro.pk:
        r.add("centri", "aggiorna", nome, f"centro di costo {centro.nome}")
        area.centro_di_costo = centro
    elif tocca_centro and centro is None and area.centro_di_costo_id:
        r.add("centri", "segnala", nome, f"nel file non ha un centro di costo: resta {area.centro_di_costo.nome}")
    area.nome, area.reparto, area.is_active, area.ruolo_responsabile = nome, rep, True, None
    area.responsabile_legacy_id = None
    area.save()  # il segnale spegne la «Responsabilità dell'area»: ora vale quella del reparto
    area.responsabili.clear()
    from ..models import DipendenteAnagraficaAziendale

    CompetenzaSkm.objects.filter(area=area).exclude(reparto=rep).update(reparto=rep)
    for lid in list(DipendenteAnagraficaAziendale.objects.filter(area_aziendale=area).exclude(area=rep.nome)
                    .values_list("legacy_anagrafica_id", flat=True)):
        if struttura_aree.sposta_persona(lid, area, user=user):
            r.add("persone", "sposta", f"#{lid}", f"reparto {rep.nome}")
    v8.assicura_responsabilita(rep)
    # Il capo di oggi resta capo. Un reparto che aveva già il suo non cambia.
    capo, altri = capi or (None, [])
    gia = capi_mansione.titolari_struttura([rep], [])[0].get(rep.pk) or ([rep.caporeparto_legacy_id]
                                                                        if rep.caporeparto_legacy_id else [])
    if capo and not gia:
        # Come ``imposta_capo``, ma le copie a valle si riscrivono una volta sola alla fine (``_copie_dei_capi``).
        mid = capi_mansione.mansioni_responsabilita().get(rep.pk)
        if mid:
            mansione = CompetenzaSkm.objects.get(pk=mid)
            for pid in [capo, *altri]:
                capi_mansione.assegna_responsabilita(mansione, pid, user=user)
        Reparto.objects.filter(pk=rep.pk).update(caporeparto_legacy_id=capo)
        rep.caporeparto_legacy_id = capo
        rep.responsabili.set(altri)
        r.capi_nuovi.append(rep)
        r.add("reparti", "aggiorna", nome, "resta il capo di oggi")
    elif not gia:
        r.add("reparti", "segnala", nome, "senza capo: si assegna da «Reparti e capi»")
    return rep


def _copie_dei_capi(reparti) -> None:
    from . import capi_mansione, capo_team

    capo_team.invalida_cache()
    if capo_team.regola_unica_attiva():
        transaction.on_commit(lambda: capi_mansione.allinea_derivati())
    else:
        capi_mansione._copie_a_valle(reparti, [])


def carica(contenuto: bytes, *, applica: bool = False, user=None, scelte_reparti: dict | None = None,
           scelte_mansioni: dict | None = None) -> Rapporto:
    """``scelte_*``: chiave del nome (``norma``) → id di oggi, oppure ``NUOVO``. Con scelte mancanti non applica."""
    file = leggi(contenuto)
    scelte_reparti, scelte_mansioni = scelte_reparti or {}, scelte_mansioni or {}
    r = Rapporto()
    with transaction.atomic():
        _esegui(r, file, scelte_reparti, scelte_mansioni, user)
        r.applicato = applica and not r.sospese
        if not r.applicato:
            transaction.set_rollback(True)
    return r


def _esegui(r: Rapporto, file: list[RepartoFile], scelte_reparti, scelte_mansioni, user) -> None:
    indice = _Indice()
    proposte = proponi(file, indice)
    capi = _capi_di_oggi()
    aree_oggi = {a.pk: a for a in AreaAziendale.objects.select_related("reparto")}
    vecchi_reparti = {a.reparto_id: a.reparto for a in aree_oggi.values() if a.reparto_id}
    figli: dict[int, set[int]] = defaultdict(set)   # reparto di prima → reparti nati da lui
    ruoli: dict = {}
    processi: dict = {}

    # 1. Quale area di oggi diventa quale reparto.
    scelta: dict[str, AreaAziendale | None] = {}
    usate: dict[int, str] = {}
    for f in file:
        proposta, certo = proposte[f.chiave]
        decisa = certo or f.chiave in scelte_reparti
        if not certo and f.chiave in scelte_reparti:
            proposta = aree_oggi.get(scelte_reparti[f.chiave]) if scelte_reparti[f.chiave] else None
        if proposta is not None and proposta.pk in usate:
            raise ValueError(f"«{proposta.nome}» è scelta sia per {usate[proposta.pk]} sia per {f.nome}.")
        if proposta is not None:
            usate[proposta.pk] = f.nome
        scelta[f.chiave] = proposta
        r.reparti.append({"chiave": f.chiave, "nome": f.nome, "centro": f.centro, "ruolo": f.ruolo,
                          "mansioni": len(f.mansioni), "area": proposta, "oggi": proposta.nome if proposta else "", "certo": certo, "decisa": decisa})
        if not decisa:
            r.sospese.append(f"Reparto {f.nome}")
        if not f.ruolo:
            r.add("reparti", "segnala", f.nome, "nel file non ha un ruolo responsabile")

    # 2. Dove vanno le mansioni di oggi: serve per capire da dove nasce un reparto nuovo.
    trovate: dict[str, CompetenzaSkm] = {}
    for f in file:
        for x in f.mansioni:
            if (m := indice.trova(x["nome"])) is not None and not m.is_responsabilita:
                trovate[norma(x["nome"])] = m
    destinazioni: dict[int, set[str]] = defaultdict(set)   # area di oggi → reparti del file che ne prendono mansioni
    for f in file:
        for x in f.mansioni:
            m = trovate.get(norma(x["nome"]))
            if m is not None and m.area_id:
                destinazioni[m.area_id].add(f.chiave)

    # 3. Centri di costo e reparti.
    centri = {norma(c.nome): c for c in CentroDiCosto.objects.all()}
    area_di: dict[str, AreaAziendale] = {}
    for f in file:
        centro = None
        if f.centro:
            centro = centri.get(norma(f.centro))
            if centro is None:
                centro = centri[norma(f.centro)] = CentroDiCosto.objects.create(nome=f.centro)
                r.add("centri", "crea", f.centro)
            elif not centro.is_active:
                centro.is_active = True
                centro.save(update_fields=["is_active"])
                r.add("centri", "aggiorna", centro.nome, "riattivato")
        area = scelta[f.chiave]
        origine = area.pk if area else None
        if origine is None:
            conta = Counter(trovate[norma(x["nome"])].area_id for x in f.mansioni
                            if norma(x["nome"]) in trovate and trovate[norma(x["nome"])].area_id)
            origine = conta.most_common(1)[0][0] if conta else None
            area = AreaAziendale(nome=f.nome, reparto=aree_oggi[origine].reparto if origine else None)
        prima = area.reparto_id
        rep = _reparto_unico(r, area, f.nome, ruolo=_ruolo(r, f.ruolo, ruoli), capi=capi.get(origine), centro=centro,
                             tocca_centro=True, user=user)
        if prima and prima != rep.pk:
            figli[prima].add(rep.pk)
        proc = _processo(r, f.processo, processi, ruoli, user)
        if proc is not None:
            v8.assicura_responsabilita(rep, proc)
        area_di[f.chiave] = area

    # 4. Mansioni.
    viste = _mansioni(r, file, area_di, trovate, indice, scelte_mansioni, ruoli, processi, user)

    # 5. Persone delle aree divise: si spostano solo se tutte le loro mansioni vanno in un reparto solo.
    _persone_divise(r, destinazioni, scelta, area_di, file, trovate, user)

    # 6. Aree di oggi fuori dal file: vuote si spengono, con persone o mansioni diventano reparti anche loro.
    from ..models import DipendenteAnagraficaAziendale

    for a in AreaAziendale.objects.filter(is_active=True).exclude(pk__in=[x.pk for x in area_di.values()]):
        persone = DipendenteAnagraficaAziendale.objects.filter(area_aziendale=a).count()
        mansioni = CompetenzaSkm.objects.filter(area=a, attiva=True, responsabilita_area__isnull=True).count()
        if not persone and not mansioni:
            a.is_active = False
            a.save(update_fields=["is_active"])
            r.add("reparti", "spegne", a.nome, "non è nel file ed è vuoto")
            continue
        prima = a.reparto_id
        rep = _reparto_unico(r, a, a.nome, ruolo=a.ruolo_responsabile or (a.reparto.ruolo_responsabile if a.reparto_id else None),
                             capi=capi.get(a.pk), user=user)
        if prima and prima != rep.pk:
            figli[prima].add(rep.pk)
        r.add("reparti", "segnala", a.nome, f"non è nel file: resta come reparto ({persone} persone, {mansioni} mansioni)")

    # 7. Reparti di prima: ciò che era condiviso con loro passa anche ai reparti nati da loro; vuoti si spengono.
    for pk, vecchio in vecchi_reparti.items():
        _estendi_condivisi(r, vecchio, figli.get(pk, set()) - {pk})
        if not AreaAziendale.objects.filter(reparto_id=pk, is_active=True).exists():
            _chiudi_reparto(r, vecchio)
    _copie_dei_capi(r.capi_nuovi)

    fuori = CompetenzaSkm.objects.filter(tipo__in=mstr.TIPI_MANSIONE, attiva=True, responsabilita_reparto__isnull=True,
                                         responsabilita_area__isnull=True).exclude(pk__in=viste)
    for m in fuori.order_by("display"):
        r.add("mansioni", "segnala", m.nome, "non è nel file: resta com'è")
    if not reparto_unico.attiva():
        r.add("reparti", "segnala", "Aree", "restano aree dentro altri reparti: la pagina continua a mostrarle")


def _mansioni(r, file, area_di, trovate, indice, scelte, ruoli, processi, user) -> set[int]:
    usate = {m.pk for m in trovate.values()}
    libere = [m for m in CompetenzaSkm.objects.filter(tipo__in=mstr.TIPI_MANSIONE, attiva=True) if m.pk not in usate
              and not m.is_responsabilita]
    per_id = {m.pk: m for m in libere}
    viste: set[int] = set()
    for f in file:
        area = area_di[f.chiave]
        for x in f.mansioni:
            chiave = norma(x["nome"])
            m = trovate.get(chiave)
            if m is None and (simile := _simile(x["nome"], libere)) is not None:
                decisa = chiave in scelte
                m = per_id.get(scelte.get(chiave) or 0)
                r.simili.append({"chiave": chiave, "nome": x["nome"], "reparto": f.nome, "simile": simile,
                                 "scelta": (m.pk if m else NUOVO) if decisa else None})
                if not decisa:
                    r.sospese.append(f"Mansione {x['nome']}")
                    continue
                if m is not None:
                    if m.pk in viste:
                        raise ValueError(f"«{m.nome}» è scelta per due mansioni del file.")
            if m is not None and m.pk in viste:
                raise ValueError(f"Due righe del file corrispondono alla stessa mansione «{m.nome}».")
            if m is None:
                m = _crea_mansione(r, x["nome"])
                indice.metti(m)
            elif norma(m.nome) != chiave:
                prima = mstr.rinomina(m, x["nome"])
                r.add("mansioni", "rinomina", x["nome"], f"era «{prima}»: livelli e storico restano")
            cambi = []
            if m.area_id != area.pk or m.reparto_id != area.reparto_id:
                m.area, m.reparto = area, area.reparto
                cambi.append(f"reparto {area.nome}")
            p = _processo(r, x["processo"], processi, ruoli, user)
            if p is not None and m.processo_sgi_id != p.pk:
                m.processo_sgi = p
                cambi.append(f"processo {p.nome}")
            if x["abilitazione"] and not m.abilitazione_con_scadenza:
                m.abilitazione_con_scadenza = True
                cambi.append("abilitazione con scadenza")
            if not m.attiva:
                m.attiva = True
                cambi.append("riattivata")
            if cambi:
                m.save()
            ruolo = _ruolo(r, x["ruolo"], ruoli)
            if ruolo is not None and set(m.ruoli.values_list("pk", flat=True)) != {ruolo.pk}:
                m.ruoli.set([ruolo])
                cambi.append(f"ruolo {ruolo.nome}")
            if cambi:
                r.add("mansioni", "aggiorna", m.nome, ", ".join(cambi))
            if m.asset_id and (m.asset.reparto or "").strip() != area.nome:
                m.asset.reparto = area.nome
                m.asset.save(update_fields=["reparto"])
                r.add("macchine", "aggiorna", m.nome, f"reparto {area.nome}")
            viste.add(m.pk)
    return viste


def _crea_mansione(r: Rapporto, nome: str) -> CompetenzaSkm:
    codice = v8._CODICE_MACCHINA.match(nome)
    asset = v8._asset_per_codice(codice.group(1)) if codice else None
    if asset is not None and not CompetenzaSkm.objects.filter(competenza_key=codice.group(1)).exists() \
            and not CompetenzaSkm.objects.filter(asset=asset).exists():
        m = CompetenzaSkm.objects.create(
            competenza_key=codice.group(1), display=nome, tipo=CompetenzaSkm.TIPO_MACCHINA, asset=asset,
            match_confidenza=CompetenzaSkm.CONF_ESATTO, match_strategia="catalogo", match_confermato=True)
        r.add("mansioni", "crea", nome, f"macchina {asset.asset_tag}")
        return m
    m = mstr.crea_processo(nome)
    r.add("mansioni", "crea", nome)
    return m


def _persone_divise(r, destinazioni, scelta, area_di, file, trovate, user) -> None:
    from ..models import DipendenteAnagraficaAziendale

    dove = {trovate[norma(x["nome"])].pk: f.chiave for f in file for x in f.mansioni if norma(x["nome"]) in trovate}
    chiave_di = {a.pk: k for k, a in scelta.items() if a is not None}
    for area_id, reparti in destinazioni.items():
        if len(reparti) < 2 and chiave_di.get(area_id) in reparti:
            continue
        persone = list(DipendenteAnagraficaAziendale.objects.filter(area_aziendale_id=area_id)
                       .values_list("legacy_anagrafica_id", flat=True))
        mete: dict[int, set[str]] = defaultdict(set)
        for lid, cid in AbilitazioneMacchina.objects.filter(
                legacy_anagrafica_id__in=persone, in_lista=True, competenza_id__in=list(dove)).values_list(
                "legacy_anagrafica_id", "competenza_id"):
            mete[lid].add(dove[cid])
        for lid in persone:
            meta = mete.get(lid, set())
            if len(meta) == 1 and (k := next(iter(meta))) != chiave_di.get(area_id):
                if struttura_aree.sposta_persona(lid, area_di[k], user=user):
                    r.add("persone", "sposta", f"#{lid}", f"reparto {area_di[k].nome}: tutte le sue mansioni sono lì")
            elif len(meta) != 1:
                r.add("persone", "segnala", f"#{lid}",
                      "reparto da scegliere: " + (", ".join(sorted(area_di[k].nome for k in meta)) or "nessuna mansione"))


def _estendi_condivisi(r: Rapporto, vecchio: Reparto, figli: set[int]) -> None:
    """Documenti, specifiche, processi qualificati condivisi col reparto di prima: le persone spostate li vedono ancora."""
    if not figli:
        return
    for rel in Reparto._meta.related_objects:
        if not rel.many_to_many or not rel.through._meta.auto_created:
            continue
        modello, campo = rel.related_model, rel.field.name
        for o in modello._base_manager.filter(**{campo: vecchio}):
            getattr(o, campo).add(*figli)
            r.add("collegamenti", "aggiorna", f"{modello._meta.verbose_name}: {o}", f"da {vecchio.nome} anche ai reparti nuovi")


def _chiudi_reparto(r: Rapporto, vecchio: Reparto) -> None:
    """Il reparto di prima si spegne solo se niente lo usa più; altrimenti resta e il rapporto dice perché."""
    from ..models import DipendenteAnagraficaAziendale

    restano: list[str] = []
    for rel in Reparto._meta.related_objects:
        modello, campo = rel.related_model, rel.field.name
        if modello in (AreaAziendale, CompetenzaSkm):
            continue
        nome = str(modello._meta.verbose_name_plural)
        if rel.many_to_many and rel.through._meta.auto_created:
            continue  # già passati ai reparti nuovi (_estendi_condivisi)
        if (n := modello._base_manager.filter(**{campo: vecchio}).count()):
            restano.append(f"{nome}: {n}")
    if (n := DipendenteAnagraficaAziendale.objects.filter(area__iexact=vecchio.nome).count()):
        restano.append(f"persone senza reparto preciso: {n}")
    for k, n in struttura_aree.propaga_nome_reparto(vecchio.nome, vecchio.nome, applica=False).items():
        if n:
            restano.append(f"{k.replace('_', ' ')}: {n}")
    if restano:
        r.add("reparti", "segnala", vecchio.nome, "resta attivo finché è usato da " + "; ".join(restano))
        return
    vecchio.refresh_from_db()
    if vecchio.is_active:
        vecchio.is_active = False
        vecchio.save(update_fields=["is_active"])
        r.add("reparti", "spegne", vecchio.nome, "diviso nei reparti nuovi")
