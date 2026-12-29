"""MOD.133 -> checklist di audit: requisiti modificati da riverificare nel primo audit utile.

Il collegamento segue la ``chiave`` della domanda, uguale in ogni revisione della checklist. Resta aperto
finché un audit che contiene la domanda si chiude con un esito (N/A non vale). Nessuna voce nel MOD.174.
"""
from __future__ import annotations

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from gestione_specifiche import constants as GS

from ..models import Audit, AuditEsito, ChecklistDomanda, ChecklistModello, RequisitoDaRiverificare
from .checklist_norme import ChecklistNonModificabile, modificabile, nuova_revisione, salva_domanda


class CollegamentoNonValido(Exception):
    pass


def _norm(valore) -> str:
    return " ".join(str(valore or "").split()).casefold()


def _base():
    return RequisitoDaRiverificare.objects.select_related(
        "riga__mod133__specifica", "collegato_da", "esito__audit")


def aperti():
    return _base().filter(esito__isnull=True)


def con_domanda(requisiti) -> list[RequisitoDaRiverificare]:
    """Aggiunge ``domanda``: quella dell'audit se verificato, altrimenti della revisione attiva o dell'ultima."""
    requisiti = list(requisiti)
    migliori: dict = {}
    for d in ChecklistDomanda.objects.filter(chiave__in={r.chiave for r in requisiti}).select_related("sezione__modello"):
        m = d.sezione.modello
        peso = (m.attivo and d.attiva, m.revisione)
        if d.chiave not in migliori or peso > migliori[d.chiave][0]:
            migliori[d.chiave] = (peso, d)
    for r in requisiti:
        r.domanda = migliori[r.chiave][1] if r.chiave in migliori else None
        r.in_uso = bool(r.domanda and r.domanda.attiva and r.domanda.sezione.modello.attivo)
    return requisiti


def per_righe(righe) -> dict[int, list[RequisitoDaRiverificare]]:
    gruppi: dict[int, list] = {}
    for r in con_domanda(_base().filter(riga__in=righe)):
        gruppi.setdefault(r.riga_id, []).append(r)
    return gruppi


def per_modello(modello: ChecklistModello) -> dict:
    """``chiave`` della domanda -> requisiti aperti."""
    gruppi: dict = {}
    for r in aperti().filter(checklist=modello.codice):
        gruppi.setdefault(r.chiave, []).append(r)
    return gruppi


def per_audit(audit: Audit) -> dict[int, list[RequisitoDaRiverificare]]:
    """Per ogni verifica i requisiti da riverificare; in un audit chiuso quelli che ha verificato."""
    gruppi: dict[int, list] = {}
    if audit.stato in (Audit.STATO_CHIUSO, Audit.STATO_ANNULLATO):
        for r in _base().filter(esito__audit=audit):
            gruppi.setdefault(r.esito_id, []).append(r)
        return gruppi
    per_chiave: dict = {}
    for r in aperti():
        per_chiave.setdefault(r.chiave, []).append(r)
    if per_chiave:
        for pk, chiave in audit.esiti.filter(domanda__isnull=False).values_list("pk", "domanda__chiave"):
            if chiave in per_chiave:
                gruppi[pk] = per_chiave[chiave]
    return gruppi


def persi(modello: ChecklistModello) -> list[str]:
    """Requisiti aperti della checklist la cui domanda non è attiva in questa revisione."""
    presenti = set(ChecklistDomanda.objects.filter(sezione__modello=modello, attiva=True).values_list("chiave", flat=True))
    return [f"{r.riga.mod133.specifica.codice} {r.riga.rif_paragrafo}".strip()
            for r in aperti().filter(checklist=modello.codice) if r.chiave not in presenti]


def checklist_collegabili(riga) -> list[dict]:
    """Checklist con sezioni e domande (revisione attiva o ultima); prima quelle della specifica o del cliente."""
    spec = riga.mod133.specifica
    codice, cliente, paragrafo = _norm(spec.codice), _norm(spec.cliente), _norm(riga.rif_paragrafo).lstrip("§ ")
    scelti: dict[str, ChecklistModello] = {}
    for m in ChecklistModello.objects.order_by("codice", "-attivo", "-revisione"):
        scelti.setdefault(m.codice, m)
    gia = set(RequisitoDaRiverificare.objects.filter(riga=riga).values_list("chiave", flat=True))
    elenco = []
    for m in scelti.values():
        sezioni = []
        proposte = 0
        for s in m.sezioni.prefetch_related("domande"):
            domande = [d for d in s.domande.all() if d.attiva]
            for d in domande:
                d.collegata = d.chiave in gia
                d.proposta = bool(paragrafo and codice in _norm(d.specifica or m.norma)
                                  and _norm(d.punti).lstrip("§ ") == paragrafo)
                proposte += d.proposta
            sezioni.append({"sezione": s, "domande": domande})
        pertinente = codice in _norm(m.norma) or bool(cliente and _norm(m.cliente) == cliente)
        elenco.append({"modello": m, "sezioni": sezioni, "aperta": bool(proposte or pertinente),
                       "_ordine": (not proposte, not pertinente, m.titolo.casefold())})
    return sorted(elenco, key=lambda v: v["_ordine"])


def _verifica_riga(riga) -> None:
    if riga.mod133.specifica.stato != GS.STATO_IN_VALIDITA:
        raise CollegamentoNonValido("Si collega dopo l'approvazione del MOD.133, con la specifica in validità.")


@transaction.atomic
def collega(riga, domande, *, utente) -> int:
    """Collega la riga alle domande. Ritorna i collegamenti nuovi."""
    _verifica_riga(riga)
    nuovi = 0
    for d in domande:
        _r, creato = RequisitoDaRiverificare.objects.get_or_create(
            riga=riga, chiave=d.chiave, defaults={"checklist": d.sezione.modello.codice, "collegato_da": utente})
        nuovi += creato
    return nuovi


@transaction.atomic
def crea_domanda(riga, sezione, dati: dict, *, utente) -> ChecklistDomanda:
    """Aggiunge la domanda che manca e la collega. Revisione attiva o già usata: ne apre una nuova, da attivare."""
    _verifica_riga(riga)
    revisioni = ChecklistModello.objects.filter(codice=sezione.modello.codice)
    modello = revisioni.order_by("-revisione").first()
    if not modificabile(modello):
        spec = riga.mod133.specifica
        origine = revisioni.filter(attivo=True).first() or modello
        modello = nuova_revisione(origine, utente=utente, motivo=f"MOD.133 {spec.codice} rev. {spec.revisione or '-'}")
    destinazione = modello.sezioni.filter(codice=sezione.codice).first()
    if destinazione is None:
        raise CollegamentoNonValido(f"La Rev.{modello.revisione} in preparazione non ha la sezione {sezione.codice}.")
    ordine = (destinazione.domande.aggregate(n=Max("ordine"))["n"] or 0) + 10
    domanda = salva_domanda(ChecklistDomanda(sezione=destinazione, ordine=ordine, **dati))
    collega(riga, [domanda], utente=utente)
    return domanda


def scollega(requisito: RequisitoDaRiverificare) -> None:
    if requisito.esito_id:
        raise CollegamentoNonValido("Requisito già verificato in audit: il collegamento resta.")
    requisito.delete()


def registra_verifiche(audit: Audit) -> int:
    """Alla chiusura dell'audit chiude i requisiti delle domande valutate dopo il collegamento."""
    chiusi = 0
    esiti = audit.esiti.filter(domanda__chiave__in=list(aperti().values_list("chiave", flat=True))).exclude(
        esito__in=["", AuditEsito.ESITO_NA]).select_related("domanda")
    for esito in esiti:
        chiusi += RequisitoDaRiverificare.objects.filter(
            chiave=esito.domanda.chiave, esito__isnull=True, collegato_il__lte=esito.updated_at,
        ).update(esito=esito, verificato_il=timezone.now())
    return chiusi


__all__ = ["ChecklistNonModificabile", "CollegamentoNonValido", "aperti", "checklist_collegabili", "collega", "con_domanda",
           "crea_domanda", "per_audit", "per_modello", "per_righe", "persi", "registra_verifiche", "scollega"]
