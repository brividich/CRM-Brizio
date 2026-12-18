"""Anzianità di servizio: data di prima assunzione e anni dei premi di anzianità.

La data di partenza è la **prima assunzione diretta in Novicrom**: il primo
contratto dello storico contrattuale che non sia un tirocinio, uno stage, una
collaborazione o una somministrazione (il somministrato è dipendente
dell'agenzia). Determinato, indeterminato e apprendistato contano.
La «data prima assunzione» della scheda vale solo se più vecchia dello storico
(storico incompleto) e se non coincide con l'inizio di un contratto escluso.

Premi per tutti, operai e impiegati (deciso dall'utente il 17/12/2026): 15° anno
(€ 150), 20° anno (€ 200) e 25° anno a Natale. L'anno del traguardo è l'anno di
prima assunzione + gli anni del premio.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

CAT_IMPIEGATO = "impiegato"
CAT_OPERAIO = "operaio"
CAT_DIRIGENTE = "dirigente"
CAT_ALTRO = ""
CAT_TUTTI = "tutti"

# Anniversari selezionabili: chi compie N anni di servizio nell'anno scelto.
ANNIVERSARI = list(range(5, 50, 5))

CATEGORIE = [(CAT_IMPIEGATO, "Impiegati"), (CAT_OPERAIO, "Operai"), (CAT_DIRIGENTE, "Dirigenti")]


@dataclass(frozen=True)
class Traguardo:
    anni: int
    categoria: str
    premio: int | None
    nota: str = ""

    @property
    def chiave(self) -> str:
        return f"{self.categoria}_{self.anni}"

    @property
    def titolo(self) -> str:
        return f"{self.anni}°"


TRAGUARDI = [
    Traguardo(15, CAT_TUTTI, 150),
    Traguardo(20, CAT_TUTTI, 200),
    Traguardo(25, CAT_TUTTI, None, "a Natale"),
]

# Tipologie e qualifiche che non fanno anzianità in Novicrom.
# Tipi di contratto. Nello storico il tipo sta nella tipologia (determinato,
# somministrazione…) oppure solo nella qualifica (tirocinante, collaboratore,
# apprendista): ``tipo_contratto`` li riduce a un solo nome. Quali tipi contano
# per l'anzianità si decide dalla pagina (``AnzianitaRegolaContratto``); un
# tipo senza regola segue ``TIPI_ESCLUSI_PREDEFINITI``.
TIPO_SOMMINISTRAZIONE = "SOMMINISTRAZIONE"
TIPO_TIROCINIO = "TIROCINIO"
TIPO_STAGE = "STAGE"
TIPO_COLLABORAZIONE = "COLLABORAZIONE"
TIPO_FORMAZIONE = "FORMAZIONE"
TIPO_APPRENDISTATO = "APPRENDISTATO"
TIPO_NON_INDICATO = "NON INDICATO"
TIPI_ESCLUSI_PREDEFINITI = frozenset({TIPO_SOMMINISTRAZIONE, TIPO_TIROCINIO, TIPO_STAGE, TIPO_COLLABORAZIONE,
                                      TIPO_FORMAZIONE})
# Parte della qualifica → tipo (la tipologia vuota non dice niente).
_TIPO_DA_QUALIFICA = (("TIROCIN", TIPO_TIROCINIO), ("STAGE", TIPO_STAGE), ("STAGISTA", TIPO_STAGE),
                      ("COLLABORATOR", TIPO_COLLABORAZIONE), ("FORMAZIONE", TIPO_FORMAZIONE),
                      ("APPRENDIST", TIPO_APPRENDISTATO))


def tipo_contratto(tipologia: str, qualifica: str) -> str:
    """Nome unico del tipo di contratto, dalla tipologia o dalla qualifica."""
    t = (tipologia or "").strip().upper()
    q = (qualifica or "").strip().upper()
    if t == TIPO_SOMMINISTRAZIONE or t in TIPI_ESCLUSI_PREDEFINITI:
        return t
    for parte, tipo in _TIPO_DA_QUALIFICA:
        if parte in q:
            return tipo
    return t or TIPO_NON_INDICATO


def contratto_escluso(tipologia: str, qualifica: str, tipi_esclusi=None) -> str:
    """Motivo dell'esclusione del contratto dall'anzianità ('' se conta)."""
    tipo = tipo_contratto(tipologia, qualifica)
    esclusi = TIPI_ESCLUSI_PREDEFINITI if tipi_esclusi is None else tipi_esclusi
    return tipo.lower() if tipo in esclusi else ""


def tipi_esclusi_attivi() -> frozenset:
    """Tipi che non contano: predefiniti, corretti dalle regole salvate nella pagina."""
    from anagrafica.models import AnzianitaRegolaContratto

    esclusi = set(TIPI_ESCLUSI_PREDEFINITI)
    for tipo, conta in AnzianitaRegolaContratto.objects.values_list("tipo", "conta"):
        (esclusi.discard if conta else esclusi.add)(tipo)
    return frozenset(esclusi)


def categoria_da_qualifica(qualifica: str) -> str:
    q = (qualifica or "").strip().upper()
    if "OPERAI" in q:
        return CAT_OPERAIO
    if "IMPIE" in q:  # anche il refuso «IMPIEAGATO» del gestionale
        return CAT_IMPIEGATO
    if "DIRIGENT" in q:
        return CAT_DIRIGENTE
    return CAT_ALTRO


def etichetta_qualifica(qualifica: str) -> str:
    q = (qualifica or "").strip()
    if not q:
        return ""
    q = q.upper().replace("IMPIEAGATO", "IMPIEGATO")
    return q[:1] + q[1:].lower()


@dataclass
class Anzianita:
    legacy_id: int
    data_inizio: date | None
    fonte: str  # "storico" | "scheda" | "manuale" | ""
    qualifica: str
    categoria: str
    esclusi: list = field(default_factory=list)  # [(motivo, data_inizio)]
    data_scheda: date | None = None
    data_calcolata: date | None = None  # senza la correzione manuale
    correzione: object = None  # AnzianitaCorrezione, se c'è
    contratti: list = field(default_factory=list)  # [{data_inizio, tipo, qualifica, conta}]

    def anni_al(self, giorno: date) -> int | None:
        if not self.data_inizio:
            return None
        anni = giorno.year - self.data_inizio.year
        if (giorno.month, giorno.day) < (self.data_inizio.month, self.data_inizio.day):
            anni -= 1
        return max(anni, 0)

    def traguardi(self) -> dict:
        """{chiave traguardo: anno} per i premi della sua categoria."""
        if not self.data_inizio:
            return {}
        return {t.chiave: self.data_inizio.year + t.anni for t in TRAGUARDI if t.categoria in (self.categoria, CAT_TUTTI)}

    @property
    def diversa_da_scheda(self) -> bool:
        return bool(self.data_scheda and self.data_inizio and self.data_scheda != self.data_inizio)


def calcola(contratti: list[dict], data_prima_assunzione: date | None, legacy_id: int, *,
            tipi_esclusi=None, correzione=None) -> Anzianita:
    """Anzianità di una persona dai suoi contratti (dict con data_inizio,
    tipologia_contratto, qualifica_nome) e dalla data prima assunzione della scheda.

    ``tipi_esclusi``: tipi che non contano (default i predefiniti);
    ``correzione``: ``AnzianitaCorrezione`` della persona, la cui data vince."""
    validi, esclusi, elenco = [], [], []
    for c in sorted(contratti, key=lambda c: c["data_inizio"]):
        motivo = contratto_escluso(c.get("tipologia_contratto"), c.get("qualifica_nome"), tipi_esclusi)
        elenco.append({"data_inizio": c["data_inizio"], "conta": not motivo,
                       "tipo": tipo_contratto(c.get("tipologia_contratto"), c.get("qualifica_nome")),
                       "qualifica": etichetta_qualifica(c.get("qualifica_nome") or "")})
        if motivo:
            esclusi.append((motivo, c["data_inizio"]))
        else:
            validi.append(c)
    validi.sort(key=lambda c: c["data_inizio"])
    esclusi.sort(key=lambda e: e[1])

    inizio, fonte = (validi[0]["data_inizio"], "storico") if validi else (None, "")
    date_escluse = {d for _, d in esclusi}
    if data_prima_assunzione and data_prima_assunzione not in date_escluse:
        if inizio is None or data_prima_assunzione < inizio:
            # Storico incompleto o assente: vale la scheda (la data non è
            # l'inizio di un tirocinio o di una somministrazione dello storico).
            inizio, fonte = data_prima_assunzione, "scheda"

    calcolata = inizio
    if correzione is not None:
        inizio, fonte = correzione.data_inizio, "manuale"

    ultimo = max(validi, key=lambda c: c["data_inizio"]) if validi else (
        max(contratti, key=lambda c: c["data_inizio"]) if contratti else None)
    qualifica = (ultimo or {}).get("qualifica_nome") or ""
    return Anzianita(
        legacy_id=legacy_id, data_inizio=inizio, fonte=fonte,
        qualifica=etichetta_qualifica(qualifica), categoria=categoria_da_qualifica(qualifica),
        esclusi=[e for e in esclusi if inizio is None or e[1] < inizio],
        data_scheda=data_prima_assunzione, data_calcolata=calcolata, correzione=correzione, contratti=elenco,
    )


def carica(*, includi_cessati: bool = False) -> list[dict]:
    """Righe della pagina: una per dipendente CN, con nome, stato e anzianità.

    Esclusi i collaboratori esterni (senza matricola) e chi oggi è in
    somministrazione (non è assunto da Novicrom)."""
    from core import naming
    from core.legacy_models import AnagraficaDipendente

    from anagrafica.models import (
        AnzianitaCorrezione, DipendenteAnagraficaAziendale, DipendenteAnagraficaCivile, StoricoContratto,
    )
    from anagrafica.services.contratto_in_vigore import ids_con_tipologia
    from anagrafica.services.esterni import esterni_ids

    esterni = esterni_ids()
    schede = {
        a["legacy_anagrafica_id"]: a
        for a in DipendenteAnagraficaAziendale.objects.values(
            "legacy_anagrafica_id", "data_prima_assunzione", "data_cessazione", "area")
    }
    genere = dict(DipendenteAnagraficaCivile.objects.exclude(genere="").values_list(
        "legacy_anagrafica_id", "genere"))
    cf_to_id = {
        (c["codice_fiscale"] or "").strip().upper(): c["legacy_anagrafica_id"]
        for c in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="").values(
            "codice_fiscale", "legacy_anagrafica_id")
    }
    contratti: dict[int, list] = {}
    for c in StoricoContratto.objects.values(
            "legacy_anagrafica_id", "tax_code", "data_inizio", "tipologia_contratto", "qualifica_nome"):
        lid = c["legacy_anagrafica_id"] or cf_to_id.get((c["tax_code"] or "").strip().upper())
        if lid:
            contratti.setdefault(lid, []).append(c)

    # Chi è in somministrazione oggi lo dice il contratto in vigore: la scheda resta
    # ferma anche dopo il passaggio a un contratto con Novicrom.
    in_somministrazione = ids_con_tipologia(TIPO_SOMMINISTRAZIONE)
    tipi_esclusi = tipi_esclusi_attivi()
    correzioni = {c.legacy_anagrafica_id: c for c in AnzianitaCorrezione.objects.all()}
    ids = set(schede) | set(contratti)
    persone = {
        d["id"]: d for d in AnagraficaDipendente.objects.filter(id__in=ids).values(
            "id", "nome", "cognome", "reparto")
    }
    righe = []
    for lid in ids:
        if lid in esterni or lid not in persone:
            continue
        scheda = schede.get(lid) or {}
        cessato = scheda.get("data_cessazione")
        if cessato and not includi_cessati:
            continue
        if lid in in_somministrazione:
            continue
        anz = calcola(contratti.get(lid, []), scheda.get("data_prima_assunzione"), lid,
                      tipi_esclusi=tipi_esclusi, correzione=correzioni.get(lid))
        p = persone[lid]
        righe.append({
            "legacy_id": lid,
            "cognome": (p["cognome"] or "").strip().upper(),
            "nome": (p["nome"] or "").strip().upper(),
            "nome_completo": naming.nome_completo(p["nome"], p["cognome"]),
            "reparto": (p["reparto"] or scheda.get("area") or "").strip(),
            "sesso": genere.get(lid, ""),
            "cessato": cessato,
            "anz": anz,
        })
    righe.sort(key=lambda r: (r["anz"].data_inizio or date.max, r["cognome"], r["nome"]))
    return righe
