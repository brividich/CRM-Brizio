"""Contratto in vigore di una persona: l'unica fonte di tipo contratto e livello.

Tipo contratto e livello si registrano in «Contratto & Inquadramento»
(``StoricoContratto``). I campi omonimi della scheda aziendale non si modificano
più da nessuna pagina: restano fermi al vecchio import e valgono solo per chi
non ha nemmeno una riga nello storico. Elenchi, filtri, report ed export leggono
da qui, così mostrano lo stesso contratto della scheda.
"""
from __future__ import annotations

from dataclasses import dataclass

from django.utils import timezone


@dataclass(frozen=True)
class ContrattoInVigore:
    tipologia: str = ""        # codice (INDETERMINATO, DETERMINATO...)
    tipologia_label: str = ""
    livello: str = ""          # codice del livello (D2, C3...)


VUOTO = ContrattoInVigore()


def etichette_tipologia() -> dict[str, str]:
    """{codice: nome}: le scelte storiche, corrette dal catalogo «Tipologie contratto»."""
    from ..models import DipendenteAnagraficaAziendale, TipologiaContratto

    nomi = {codice: str(nome) for codice, nome in DipendenteAnagraficaAziendale.CONTRATTO_CHOICES}
    nomi.update(TipologiaContratto.objects.values_list("codice", "nome"))
    return nomi


def scegli(contratti: list[dict], oggi) -> dict | None:
    """Il contratto che vale oggi; se sono tutti finiti, l'ultimo iniziato.

    Un contratto che parte in futuro non vale ancora."""
    iniziati = [c for c in contratti if c["data_inizio"] <= oggi]
    in_corso = [c for c in iniziati if c["data_fine"] is None or c["data_fine"] >= oggi]
    return max(in_corso or iniziati, key=lambda c: (c["data_inizio"], c["created_at"]), default=None)


def _blocchi(ids):
    lista = sorted(set(ids))
    for i in range(0, len(lista), 1000):  # limite di 2100 parametri di SQL Server
        yield lista[i:i + 1000]


def contratti_per_persona(ids=None) -> dict[int, list[dict]]:
    """{id anagrafica: contratti dello storico}; ``ids=None`` = tutte le persone."""
    from ..models import DipendenteAnagraficaCivile, StoricoContratto

    campi = ("id", "legacy_anagrafica_id", "tax_code", "data_inizio", "data_fine", "created_at",
             "tipologia_contratto", "codice_livello", "descrizione_livello", "ccnl")
    filtri = [{}] if ids is None else [{"legacy_anagrafica_id__in": b} for b in _blocchi(ids)]
    chiesti = None if ids is None else set(ids)

    per_persona: dict[int, list[dict]] = {}
    for filtro in filtri:
        for c in StoricoContratto.objects.filter(legacy_anagrafica_id__isnull=False, **filtro).values(*campi):
            per_persona.setdefault(c["legacy_anagrafica_id"], []).append(c)
    # Righe importate prima che la persona fosse collegata: come la scheda, per codice fiscale.
    orfani = list(StoricoContratto.objects.filter(legacy_anagrafica_id__isnull=True).exclude(tax_code="").values(*campi))
    if orfani:
        per_cf = {cf.strip().upper(): lid for cf, lid in DipendenteAnagraficaCivile.objects.exclude(codice_fiscale="")
                  .values_list("codice_fiscale", "legacy_anagrafica_id")}
        for c in orfani:
            lid = per_cf.get(c["tax_code"].strip().upper())
            if lid and (chiesti is None or lid in chiesti):
                per_persona.setdefault(lid, []).append(c)
    return per_persona


def contratti_in_vigore(ids=None) -> dict[int, ContrattoInVigore]:
    """{id anagrafica: contratto in vigore}; ``ids=None`` = tutte le persone."""
    from ..models import DipendenteAnagraficaAziendale

    per_persona = contratti_per_persona(ids)
    schede: dict[int, dict] = {}
    for filtro in [{}] if ids is None else [{"legacy_anagrafica_id__in": b} for b in _blocchi(ids)]:
        for s in DipendenteAnagraficaAziendale.objects.filter(**filtro).values(
                "legacy_anagrafica_id", "tipologia_contratto", "livello_inquadramento"):
            schede[s["legacy_anagrafica_id"]] = s

    nomi = etichette_tipologia()
    oggi = timezone.localdate()
    out = {}
    for lid in set(per_persona) | set(schede):
        c = scegli(per_persona.get(lid, []), oggi) or {}
        s = schede.get(lid) or {}
        tipologia = (c.get("tipologia_contratto") or s.get("tipologia_contratto") or "").strip()
        livello = (c.get("codice_livello") or c.get("descrizione_livello") or s.get("livello_inquadramento") or "").strip()
        out[lid] = ContrattoInVigore(tipologia, nomi.get(tipologia, tipologia), livello)
    return out


def ids_con_tipologia(codice: str) -> set[int]:
    """Persone il cui contratto in vigore è di quel tipo (filtro «Tipo contratto»)."""
    return {lid for lid, c in contratti_in_vigore().items() if c.tipologia == codice}
