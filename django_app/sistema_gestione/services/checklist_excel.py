"""Checklist in Excel: si scarica, si compila e si ricarica in una revisione non attiva.

Le colonne sono quelle della guida audit. L'importazione è tutto o niente: con una riga
sbagliata non cambia nulla e il messaggio dice quali righe correggere.
"""
from __future__ import annotations

from django.db import transaction

from ..models import ChecklistDomanda, ChecklistModello, ChecklistSezione
from .checklist_norme import _verifica_modificabile, identita_domande

COLONNE = ["Sezione", "Titolo sezione", "Criteri", "Specifica e revisione", "Paragrafo", "Requisito", "Domanda guida",
           "Evidenza richiesta"]
OBBLIGATORIE = ("Sezione", "Paragrafo", "Domanda guida")
RIGHE_MAX = 2000
_LUNGHEZZE = {"Sezione": 20, "Titolo sezione": 255, "Specifica e revisione": 100, "Paragrafo": 100}


class FileNonValido(Exception):
    pass


def righe(modello: ChecklistModello) -> list[list]:
    return [[s.codice, s.titolo, s.criteri, d.specifica, d.punti, d.requisito, d.testo, d.evidenza_richiesta]
            for s in modello.sezioni.prefetch_related("domande") for d in s.domande.all() if d.attiva]


def _testo(valore) -> str:
    if valore is None:
        return ""
    if isinstance(valore, float) and valore.is_integer():
        valore = int(valore)
    return str(valore).strip()


def _leggi(file) -> list[dict]:
    from openpyxl import load_workbook

    try:
        foglio = load_workbook(file, data_only=True, read_only=True).worksheets[0]
        tabella = [[_testo(v) for v in r] for r in foglio.iter_rows(max_row=RIGHE_MAX + 21, max_col=40, values_only=True)]
    except Exception as exc:  # noqa: BLE001 - file rovinato o non Excel: messaggio leggibile
        raise FileNonValido("Il file non si legge: salvalo come Excel (.xlsx) e riprova.") from exc
    # Intestazioni nelle prime righe: sopra può esserci il titolo del file scaricato dal portale.
    for indice, riga in enumerate(tabella[:20]):
        nomi = [" ".join(v.split()).casefold() for v in riga]
        if "domanda guida" in nomi:
            break
    else:
        raise FileNonValido("Manca la riga con le intestazioni: scarica l'Excel da qui e usa le sue colonne.")
    posizioni = {c: nomi.index(c.casefold()) for c in COLONNE if c.casefold() in nomi}
    mancanti = [c for c in OBBLIGATORIE if c not in posizioni]
    if mancanti:
        raise FileNonValido("Mancano le colonne: " + ", ".join(mancanti) + ".")
    voci = []
    for numero, riga in enumerate(tabella[indice + 1:], start=indice + 2):
        voce = {c: riga[p] for c, p in posizioni.items()}
        if any(voce.values()):
            voci.append({c: voce.get(c, "") for c in COLONNE} | {"riga": numero})
    if not voci:
        raise FileNonValido("Il file non contiene domande.")
    if len(voci) > RIGHE_MAX:
        raise FileNonValido(f"Troppe righe: al massimo {RIGHE_MAX}.")
    return voci


@transaction.atomic
def importa(modello: ChecklistModello, file) -> int:
    """Sostituisce le domande della revisione con quelle del file. Ritorna quante ne ha caricate."""
    modello = ChecklistModello.objects.select_for_update().get(pk=modello.pk)
    _verifica_modificabile(modello)
    voci = _leggi(file)
    errori = []
    for v in voci:
        problemi = [f"manca «{c}»" for c in OBBLIGATORIE if not v[c]]
        problemi += [f"«{c}» supera {n} caratteri" for c, n in _LUNGHEZZE.items() if len(v[c]) > n]
        if problemi:
            errori.append(f"riga {v['riga']}: {', '.join(problemi)}")
    if errori:
        altri = f" (e altre {len(errori) - 8})" if len(errori) > 8 else ""
        raise FileNonValido("Niente è stato caricato. " + "; ".join(errori[:8]) + altri + ".")
    chiavi = identita_domande(modello, [(v["Sezione"], v["Paragrafo"], v["Domanda guida"]) for v in voci])
    modello.sezioni.all().delete()
    sezioni: dict[str, ChecklistSezione] = {}
    domande = []
    for v, identita in zip(voci, chiavi):
        chiave = v["Sezione"].casefold()
        if chiave not in sezioni:
            sezioni[chiave] = ChecklistSezione.objects.create(
                modello=modello, codice=v["Sezione"], titolo=v["Titolo sezione"] or v["Sezione"], criteri=v["Criteri"],
                ordine=(len(sezioni) + 1) * 10)
        domande.append(ChecklistDomanda(
            sezione=sezioni[chiave], specifica=v["Specifica e revisione"], punti=v["Paragrafo"], requisito=v["Requisito"],
            testo=v["Domanda guida"], evidenza_richiesta=v["Evidenza richiesta"], ordine=(len(domande) + 1) * 10,
            chiave=identita))
    ChecklistDomanda.objects.bulk_create(domande)
    return len(domande)
