"""Catalogo delle competenze della Qualità (Excel) → competenze richieste da ogni mansione (22/12/2026).

Un foglio ``MX_…`` per reparto o gruppo di reparti: mansioni in riga, competenze in colonna, «Sì» dove la
competenza serve e «No» dove non serve. Regole:

- «Sì» aggiunge la competenza alla mansione (o riattiva quella tolta in passato, con i suoi livelli);
- «No» non toglie niente da solo: se il portale la chiede già lo dice, e si toglie solo con la spunta;
- riga senza nemmeno un «Sì» o «No» = non compilata: la mansione non si tocca. In una riga compilata le caselle
  vuote o con «?» restano da decidere e si elencano;
- corsi, qualifiche, percorso e livelli delle persone non cambiano. Il livello sulla mansione si ricalcola con
  le regole di sempre, e la prova mostra a chi cambia.

Come ``struttura_catalogo``: gira in transazione, in prova si annulla tutto; le scelte dubbie (nomi simili)
le decide la persona e finché mancano non si carica.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from django.db import transaction

from ..models import CompetenzaCatalogo, CompetenzaSkm, LivelloSkm, Reparto, VoceMacchinaCatalogo
from . import struttura_v8 as v8
from .competenze_catalogo import chiave as chiave_catalogo
from .struttura_catalogo import NUOVO, _Indice, _pulito, _simile, norma  # noqa: F401 - NUOVO serve alla pagina

PREFISSO = "MX_"
TESTATA = ("RUOLO", "REPARTO", "MANSIONE")
RESPONSABILITA = norma("Responsabilità del reparto")
MAX_RIGHE, MAX_COLONNE = 1000, 200
SOMIGLIA = 0.82
SI, NO = {"si", "s", "y", "x"}, {"no", "n"}


@dataclass
class RigaFile:
    foglio: str
    ruolo: str
    reparto: str
    mansione: str
    si: list[str] = field(default_factory=list)
    no: list[str] = field(default_factory=list)
    dubbie: list[str] = field(default_factory=list)   # vuote, «?» o altro in una riga compilata

    @property
    def chiave(self) -> str:
        return f"{norma(self.reparto)}|{norma(self.mansione)}"


@dataclass
class File:
    righe: list[RigaFile] = field(default_factory=list)          # solo quelle compilate
    fogli: list[str] = field(default_factory=list)               # con almeno una riga compilata
    vuoti: list[str] = field(default_factory=list)               # ancora da compilare
    avvisi: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class Rapporto(v8.Rapporto):
    file: File | None = None
    mansioni: list[dict] = field(default_factory=list)           # mansioni che cambiano
    uguali: int = 0                                              # mansioni già come il file
    nuove: list[str] = field(default_factory=list)               # competenze che entrano nel catalogo
    di_troppo: list[dict] = field(default_factory=list)          # «No» nel file, richieste nel portale
    livelli: list[tuple] = field(default_factory=list)           # (persona, mansione, prima, dopo)
    dubbi_mansioni: list[dict] = field(default_factory=list)
    dubbi_competenze: list[dict] = field(default_factory=list)
    sospese: list[str] = field(default_factory=list)

    @property
    def n_aggiunte(self) -> int:
        return sum(len(m["aggiunte"]) for m in self.mansioni)


# ── Lettura ─────────────────────────────────────────────────────────────────

def leggi(contenuto: bytes) -> File:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(contenuto), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - file non Excel, protetto o rovinato
        raise ValueError("Il file non si apre: serve un Excel .xlsx non protetto.") from exc
    fogli = [n for n in wb.sheetnames if n.upper().startswith(PREFISSO)]
    if not fogli:
        raise ValueError(f"Mancano i fogli delle competenze: il nome comincia con «{PREFISSO}».")
    out = File()
    viste: dict[str, RigaFile] = {}
    for nome in fogli:
        righe = _foglio(wb[nome], nome, out)
        for r in righe:
            prima = viste.get(r.chiave)
            if prima is None:
                viste[r.chiave] = r
                out.righe.append(r)
            elif set(map(norma, prima.si)) != set(map(norma, r.si)):
                raise ValueError(f"«{r.mansione}» ({r.reparto}) è due volte nel file con competenze diverse: "
                                 f"fogli {prima.foglio} e {r.foglio}.")
        (out.fogli if righe else out.vuoti).append(nome)
    return out


def _foglio(ws, nome: str, out: File) -> list[RigaFile]:
    pos, colonne, righe = None, [], []
    for n, riga in enumerate(ws.iter_rows(values_only=True, max_col=MAX_COLONNE), start=1):
        if n > MAX_RIGHE:
            raise ValueError(f"Il foglio {nome} supera {MAX_RIGHE} righe.")
        celle = [_pulito(c) for c in riga]
        if pos is None:
            alto = [c.upper() for c in celle]
            if all(t in alto for t in TESTATA):
                pos = {t: alto.index(t) for t in TESTATA}
                # Dopo «MANSIONE» solo competenze: fuori l'abilitazione e il conteggio finale.
                colonne = [(i, c[:150]) for i, c in enumerate(celle) if i > max(pos.values()) and c
                           and not alto[i].startswith(("ABIL. (", "N. "))]
                nomi = [norma(c) for _i, c in colonne]
                if doppie := {c for c in nomi if nomi.count(c) > 1}:
                    raise ValueError(f"Foglio {nome}: competenze in due colonne: {'; '.join(sorted(doppie)[:5])}.")
            continue
        val = {t: celle[i] if i < len(celle) else "" for t, i in pos.items()}
        if not val["REPARTO"] or not val["MANSIONE"]:
            continue  # righe TIPO, ORIGINE e totali
        r = RigaFile(nome, val["RUOLO"], val["REPARTO"], val["MANSIONE"][:255])
        for i, c in colonne:
            v = norma(celle[i]) if i < len(celle) else ""
            (r.si if v in SI else r.no if v in NO else r.dubbie).append(c)
        if r.si or r.no:
            righe.append(r)
    if pos is None:
        out.avvisi.append((nome, "manca la riga con RUOLO, REPARTO e MANSIONE: foglio saltato"))
    return righe


# ── Caricamento ─────────────────────────────────────────────────────────────

def carica(contenuto: bytes, *, applica: bool = False, togli: bool = False, scelte_mansioni: dict | None = None,
           scelte_competenze: dict | None = None) -> Rapporto:
    """``scelte_*``: chiave → id di oggi, oppure ``NUOVO`` (mansione: da saltare; competenza: è nuova)."""
    r = Rapporto(file=leggi(contenuto))
    with transaction.atomic():
        _esegui(r, togli, scelte_mansioni or {}, scelte_competenze or {})
        r.applicato = applica and not r.sospese
        _ricalcola(r)
        if not r.applicato:
            transaction.set_rollback(True)
    return r


def _abbina_mansioni(r: Rapporto, scelte: dict) -> list[tuple[RigaFile, CompetenzaSkm]]:
    from .capi_mansione import mansioni_responsabilita

    indice = _Indice()
    reparti = {norma(x.nome): x.pk for x in Reparto.objects.filter(is_active=True)}
    resp = mansioni_responsabilita()
    attive = {m.pk: m for m in CompetenzaSkm.objects.filter(attiva=True)}
    normali = [m for m in attive.values() if not m.is_responsabilita]
    out, usate = [], {}
    for f in r.file.righe:
        if norma(f.mansione) == RESPONSABILITA:
            m = attive.get(resp.get(reparti.get(norma(f.reparto))))
            if m is None:
                r.add("mansioni", "segnala", f"{f.mansione} · {f.reparto}", "il reparto non è nel portale: carica prima il catalogo delle mansioni")
        else:
            m = indice.trova(f.mansione)
            if m is not None and (m.is_responsabilita or m.pk not in attive):
                r.add("mansioni", "segnala", f"{f.mansione} · {f.reparto}", "nel portale è spenta: saltata")
                continue
            if m is None:
                simile = _simile(f.mansione, normali)
                if simile is None:
                    r.add("mansioni", "segnala", f"{f.mansione} · {f.reparto}", "non è nel portale: carica prima il catalogo delle mansioni")
                    continue
                scelta = scelte.get(f.chiave)
                r.dubbi_mansioni.append({"chiave": f.chiave, "nome": f.mansione, "reparto": f.reparto, "simile": simile, "scelta": scelta})
                if scelta is None:
                    r.sospese.append(f"Mansione {f.mansione}")
                m = simile if scelta == simile.pk else None
        if m is None:
            continue
        if m.pk in usate:
            raise ValueError(f"«{m.nome}» è abbinata sia a «{usate[m.pk]}» sia a «{f.mansione}» del file.")
        usate[m.pk] = f.mansione
        out.append((f, m))
    return out


def _cifre(testo: str) -> list[str]:
    return re.findall(r"\d+", testo)


def _abbina_competenze(r: Rapporto, nomi: list[str], scelte: dict) -> dict[str, CompetenzaCatalogo]:
    """Nome normalizzato → competenza del catalogo; quelle nuove si creano."""
    catalogo = {norma(c.nome): c for c in CompetenzaCatalogo.objects.order_by("attiva", "-pk")}
    oggi = [(n, c) for n, c in catalogo.items() if c.attiva]
    out: dict[str, CompetenzaCatalogo] = {}
    for nome in nomi:
        k = norma(nome)
        cat = catalogo.get(k)
        if cat is None:
            # «9001» e «9100» sono competenze diverse: con numeri diversi non si propone niente.
            punti = [(SequenceMatcher(None, k, n).ratio(), c) for n, c in oggi if _cifre(n) == _cifre(k)]
            p, simile = max(punti, key=lambda x: x[0], default=(0, None))
            if p >= SOMIGLIA:
                scelta = scelte.get(k)
                r.dubbi_competenze.append({"chiave": k, "nome": nome, "simile": simile, "scelta": scelta})
                if scelta is None:
                    r.sospese.append(f"Competenza {nome}")
                cat = simile if scelta == simile.pk else None
        if cat is None:
            cat = CompetenzaCatalogo.objects.create(nome=nome, chiave=chiave_catalogo(nome))
            r.nuove.append(nome)
        elif not cat.attiva:
            CompetenzaCatalogo.objects.filter(pk=cat.pk).update(attiva=True)
            r.nuove.append(cat.nome)
        out[k] = cat
    return out


def _esegui(r: Rapporto, togli: bool, scelte_mansioni: dict, scelte_competenze: dict) -> None:
    for foglio, testo in r.file.avvisi:
        r.add("fogli", "segnala", foglio, testo)
    coppie = _abbina_mansioni(r, scelte_mansioni)
    nomi = list({norma(c): c for f, _m in coppie for c in f.si}.values())
    cat_di = _abbina_competenze(r, nomi, scelte_competenze)

    voci: dict[int, dict[str, VoceMacchinaCatalogo]] = {}
    # Le attive per ultime: a parità di nome vince quella in uso.
    for v in VoceMacchinaCatalogo.objects.filter(mansione__isnull=False).select_related("catalogo").order_by("attiva", "-pk"):
        sue = voci.setdefault(v.mansione_id, {})
        for n in {norma(v.nome), norma(v.catalogo.nome) if v.catalogo_id else norma(v.nome)}:
            sue[n] = v
    codici = set(VoceMacchinaCatalogo.objects.values_list("codice", flat=True))
    crea, riattiva, spegni = [], [], []
    for f, m in coppie:
        sue, aggiunte, chieste = voci.get(m.pk, {}), [], set()
        for ordine, nome in enumerate(f.si, start=1):
            cat = cat_di[norma(nome)]
            if cat.pk in chieste:
                continue
            chieste.add(cat.pk)
            v = sue.get(norma(cat.nome)) or sue.get(norma(nome))
            if v is not None and v.attiva:
                continue
            aggiunte.append(cat.nome)
            if v is not None:
                riattiva.append(v.pk)
                if v.catalogo_id is None:
                    VoceMacchinaCatalogo.objects.filter(pk=v.pk).update(catalogo=cat)
                continue
            base = f"M{m.pk}-" + re.sub(r"[^0-9A-Z]+", "-", cat.nome.upper()).strip("-")[:40]
            codice, n = base, 2
            while codice in codici:
                codice, n = f"{base}-{n}", n + 1
            codici.add(codice)
            crea.append(VoceMacchinaCatalogo(mansione=m, codice=codice, nome=cat.nome, catalogo=cat, ordine=ordine,
                                             livello_minimo=LivelloSkm.AUTONOMO, bloccante=False, attiva=True))
        tolte = [v for nome in f.no if (v := sue.get(norma(nome))) is not None and v.attiva and v.catalogo_id not in chieste]
        nome_m = m.nome
        if tolte:
            r.di_troppo.append({"mansione": nome_m, "reparto": f.reparto, "competenze": [v.nome for v in tolte]})
            if togli:
                spegni += [v.pk for v in tolte]
        if f.dubbie:
            r.add("competenze", "segnala", nome_m, "caselle vuote o con «?»: " + ", ".join(f.dubbie))
        if aggiunte or (tolte and togli):
            r.mansioni.append({"pk": m.pk, "nome": nome_m, "reparto": f.reparto, "aggiunte": aggiunte,
                               "tolte": [v.nome for v in tolte] if togli else []})
        else:
            r.uguali += 1
    VoceMacchinaCatalogo.objects.bulk_create(crea, batch_size=50)
    for ids, attiva in ((riattiva, True), (spegni, False)):
        for i in range(0, len(ids), 500):
            VoceMacchinaCatalogo.objects.filter(pk__in=ids[i:i + 500]).update(attiva=attiva)


def _ricalcola(r: Rapporto) -> None:
    """Qui e non dai segnali: le scritture in blocco non li fanno partire. In prova si annulla col resto."""
    from .competenze_ricalcolo import ricalcola

    ids = [m["pk"] for m in r.mansioni]
    if ids:
        r.livelli = ricalcola(mansioni_ids=ids, motivo="catalogo delle competenze caricato", applica=r.applicato)["cambi"]
