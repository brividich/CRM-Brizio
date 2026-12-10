"""Regole «Serve a» consigliate per i tipi di qualifica senza nessuna regola (n.53, 10/12/2026).

Obblighi di legge decisi dall'utente: formazione lavoratori (ASR) a tutti; BLS-D, primo soccorso
e antincendio agli addetti nominati; preposti ai preposti; RLS e ASPP agli incarichi; carrelli
alle mansioni di rischio con carrello. Si usano solo le strutture di «Serve a» che esistono:

- ``RuoloQualifica`` obbligatoria (ruolo → qualifica) per «tutti» (ogni ruolo aziendale attivo)
  e per gli incarichi (ruoli il cui nome dice l'incarico: Preposto, Squadra antincendio, RLS…);
- ``TipoQualifica.mansioni_rischio`` per i carrelli.

Niente si applica da solo: ``anteprima`` mostra cosa crea e quante persone diventano «richieste»
(calcolata applicando dentro una transazione annullata), ``applica`` lo salva quando l'utente
preme il pulsante. Se nel portale manca il ruolo o la mansione la regola resta «da completare a mano».
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

# (chiave, regex sul nome del tipo, dove va, regex sul nome del ruolo/mansione, a chi in parole)
# Le più specifiche prima: vince la prima che riconosce il tipo.
REGOLE = (
    ("blsd", r"\bbls", "ruoli", r"primo\s+soccorso|emergenz|\bbls", "agli addetti al primo soccorso / emergenze nominati"),
    ("primo_soccorso", r"primo\s+soccorso", "ruoli", r"primo\s+soccorso|emergenz", "agli addetti al primo soccorso nominati"),
    ("antincendio", r"antincendio|incendi", "ruoli", r"antincendio|incendi|emergenz", "agli addetti antincendio nominati"),
    ("preposti", r"prepost", "ruoli", r"prepost", "ai preposti"),
    ("rls", r"\brls\b|rappresentant", "ruoli", r"\brls\b|rappresentant", "agli RLS"),
    ("aspp", r"\baspp\b", "ruoli", r"\baspp\b", "agli ASPP"),
    ("carrelli", r"carrell|muletto", "mansioni", r"carrell|muletto", "alle mansioni di rischio con carrello"),
    ("asr", r"formazione\s+(?:generale\s+e\s+specifica\s+)?(?:dei\s+)?lavorator|\basr\b|sicurezza\s+(?:dei\s+)?lavorator",
     "tutti", "", "a tutti (ogni ruolo aziendale)"),
)


@dataclass
class Proposta:
    tipo: object
    chiave: str
    a_chi: str
    ruoli: list = field(default_factory=list)
    mansioni: list = field(default_factory=list)
    da_completare: str = ""
    senza_ruolo: int = 0  # solo «a tutti»: persone in forza senza nessun ruolo aziendale in essere
    richieste_prima: int = 0
    richieste_dopo: int = 0
    nuove: int = 0  # persone per cui diventa richiesta
    nuove_da_sistemare: int = 0  # di queste: mancante o scaduta oggi

    @property
    def applicabile(self) -> bool:
        return bool(self.ruoli or self.mansioni)


def _regola_del_tipo(nome: str):
    basso = (nome or "").casefold()
    for regola in REGOLE:
        if re.search(regola[1], basso):
            return regola
    return None


def proposte(tipi=None) -> list[Proposta]:
    """Proposte per i tipi senza regola (``qualifiche_quadro.tipi_senza_regola``) riconosciuti dal nome."""
    from ..models import DipendenteRuoloOperativo, Mansione, RuoloOperativo
    from .abilitazioni import in_forza_ids
    from .qualifiche_quadro import tipi_senza_regola

    tipi = tipi_senza_regola() if tipi is None else tipi
    ruoli_attivi = list(RuoloOperativo.objects.filter(is_active=True).select_related("ambito").order_by("nome"))
    mansioni_attive = list(Mansione.objects.filter(is_active=True).order_by("nome"))
    out = []
    for tipo in tipi:
        regola = _regola_del_tipo(tipo.nome)
        if regola is None:
            continue
        chiave, _, dove, filtro, a_chi = regola
        p = Proposta(tipo=tipo, chiave=chiave, a_chi=a_chi)
        if dove == "tutti":
            p.ruoli = [r for r in ruoli_attivi if r.alimenta_ruolo_principale]
            oggi = timezone.localdate()
            con_ruolo = {a.legacy_anagrafica_id for a in DipendenteRuoloOperativo.objects.filter(
                ruolo__in=p.ruoli).only("legacy_anagrafica_id", "data_inizio", "data_fine")
                if not (a.data_fine and a.data_fine < oggi) and not (a.data_inizio and a.data_inizio > oggi)}
            p.senza_ruolo = len(in_forza_ids() - con_ruolo)
            if not p.ruoli:
                p.da_completare = "nel portale non c'è nessun ruolo aziendale attivo a cui collegarla"
        elif dove == "ruoli":
            p.ruoli = [r for r in ruoli_attivi if re.search(filtro, r.nome.casefold())]
            if not p.ruoli:
                p.da_completare = ("nel portale non c'è un ruolo per questo incarico (es. «Squadra antincendio», "
                                   "«Preposto», «RLS» nell'organigramma della sicurezza): crealo e assegnalo, poi «Serve a»")
        else:
            p.mansioni = [m for m in mansioni_attive if re.search(filtro, m.nome.casefold())]
            if not p.mansioni:
                p.da_completare = "nel portale non c'è una mansione di rischio con «carrello»: creala, poi «Serve a»"
        out.append(p)
    return out


def _salva(lista: list[Proposta]) -> dict:
    from ..models import RuoloQualifica

    creati = mansioni = 0
    for p in lista:
        for r in p.ruoli:
            rq, nuovo = RuoloQualifica.objects.get_or_create(ruolo=r, qualifica=p.tipo, defaults={"obbligatoria": True})
            if not nuovo and not rq.obbligatoria:
                rq.obbligatoria = True
                rq.save(update_fields=["obbligatoria"])
            creati += int(nuovo)
        if p.mansioni:
            p.tipo.mansioni_rischio.add(*p.mansioni)
            mansioni += len(p.mansioni)
    return {"ruoli": creati, "mansioni": mansioni}


def _richieste_per_tipo(ids: set[int], tipo_ids: set[int]) -> dict[int, set[int]]:
    from .requisiti import qualifiche_richieste

    per_tipo: dict[int, set[int]] = {t: set() for t in tipo_ids}
    for lid, tipi in qualifiche_richieste(ids).items():
        for t in tipi:
            if t in per_tipo:
                per_tipo[t].add(lid)
    return per_tipo


def anteprima(lista: list[Proposta] | None = None) -> list[Proposta]:
    """Le proposte con i conteggi: quante persone in forza diventano «richieste» per ogni tipo.

    Applica le regole dentro una transazione che poi si annulla: stesso calcolo delle pagine.
    """
    from .abilitazioni import SCADUTA, correnti, in_forza_ids, stato_di

    lista = proposte() if lista is None else lista
    attive = [p for p in lista if p.applicabile]
    if not attive:
        return lista
    ids = in_forza_ids()
    tipo_ids = {p.tipo.pk for p in attive}
    prima = _richieste_per_tipo(ids, tipo_ids)
    with transaction.atomic():
        _salva(attive)
        dopo = _richieste_per_tipo(ids, tipo_ids)
        transaction.set_rollback(True)
    oggi = timezone.localdate()
    possedute = correnti(tipo_ids)
    for p in attive:
        t = p.tipo.pk
        nuove = dopo[t] - prima[t]
        p.richieste_prima, p.richieste_dopo, p.nuove = len(prima[t]), len(dopo[t]), len(nuove)
        p.nuove_da_sistemare = sum(1 for lid in nuove if (q := possedute.get((lid, t))) is None
                                   or stato_di(q.data_scadenza, oggi) == SCADUTA)
    return lista


@transaction.atomic
def applica(lista: list[Proposta] | None = None) -> dict:
    """Salva le regole applicabili (idempotente). Ritorna i conteggi per l'audit e il messaggio."""
    lista = proposte() if lista is None else lista
    attive = [p for p in lista if p.applicabile]
    esito = _salva(attive)
    esito["tipi"] = len(attive)
    esito["da_completare"] = [p.tipo.nome for p in lista if not p.applicabile]
    return esito
