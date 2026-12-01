"""«Attestati sicurezza» (Salute e sicurezza, ambito ISO 45001): un elenco unico degli attestati
dei corsi di sicurezza, per persona e corso, con scadenza e file.

Corso di sicurezza (:func:`filtro_corsi_sicurezza`), regola scritta anche in pagina:

- tipo del corso con «sicurezza» nel nome, oppure piano formativo con «sicurezza» nel nome;
- corso legato a una categoria di rischio (``categoria``: arriva dai fattori di rischio della mansione);
- corso che rilascia un'abilitazione di categoria «Sicurezza» (``qualifica``);
- obbligo da norma di legge o da Accordo Stato-Regioni (``fonte_obbligo``).

Per ogni persona e corso vale l'ultimo completamento idoneo (non annullato): è quello che dice se
la persona è in regola. Il file è l'attestato archiviato nel box documenti (``TrainingCertificate``).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from django.db.models import Q
from django.utils import timezone

STATI = (
    ("VALIDO", "Valido"),
    ("IN_SCADENZA", "In scadenza"),
    ("SCADUTO", "Scaduto"),
    ("UNA_TANTUM", "Senza scadenza"),
)
CRITERIO = ("tipo del corso o piano formativo «Sicurezza», corso legato a un rischio della mansione, "
            "abilitazione di sicurezza, obbligo di legge o da Accordo Stato-Regioni")


def filtro_corsi_sicurezza() -> Q:
    from anagrafica.models import TipoQualifica

    return (Q(tipo__nome__icontains="sicurezza") | Q(piano__nome__icontains="sicurezza")
            | Q(categoria__isnull=False) | Q(qualifica__categoria=TipoQualifica.CAT_SICUREZZA)
            | Q(fonte_obbligo__in=("LEGGE", "ACCORDO")))


def corsi_sicurezza():
    from anagrafica.models_formazione import TrainingCourse

    return (TrainingCourse.objects.filter(filtro_corsi_sicurezza(), is_active=True)
            .exclude(stato="ARCHIVIATO").distinct().order_by("titolo"))


@dataclass
class Filtri:
    q: str = ""
    corso: int | None = None
    reparto: str = ""
    stato: str = ""
    senza_file: bool = False
    ex: bool = False

    @classmethod
    def da_request(cls, request) -> Filtri:
        g = request.GET
        try:
            corso = int(g.get("corso") or 0) or None
        except ValueError:
            corso = None
        stato = g.get("stato") or ""
        return cls(q=(g.get("q") or "").strip()[:100], corso=corso, reparto=(g.get("reparto") or "").strip()[:100],
                   stato=stato if stato in dict(STATI) else "", senza_file=g.get("senza") == "1", ex=g.get("ex") == "1")

    def etichetta(self, nomi_corsi: dict[int, str]) -> str:
        parti = []
        if self.q:
            parti.append(f"Ricerca: {self.q}")
        if self.corso and self.corso in nomi_corsi:
            parti.append(f"Corso: {nomi_corsi[self.corso]}")
        if self.reparto:
            parti.append(f"Reparto: {self.reparto}")
        if self.stato:
            parti.append(f"Stato: {dict(STATI)[self.stato]}")
        if self.senza_file:
            parti.append("Solo senza attestato")
        parti.append("Anche ex dipendenti" if self.ex else "Solo dipendenti in forza")
        return " · ".join(parti)


def _stato(scadenza: date | None, oggi: date) -> str:
    from anagrafica.scadenze_soglie import GIORNI_PREAVVISO

    if scadenza is None:
        return "UNA_TANTUM"
    if scadenza < oggi:
        return "SCADUTO"
    if (scadenza - oggi).days <= GIORNI_PREAVVISO:
        return "IN_SCADENZA"
    return "VALIDO"


def righe(filtri: Filtri | None = None) -> list[dict]:
    """Una riga per persona × corso di sicurezza (ultimo completamento idoneo)."""
    from anagrafica.models_formazione import TrainingEmployeeRecord
    from anagrafica.services.in_forza import cessati_ids
    from core.legacy_anagrafica import fetch_anagrafica_rows
    from core.naming import chiave_ordinamento, nome_completo

    f = filtri or Filtri()
    oggi = timezone.localdate()
    cessati = cessati_ids()
    persone = {}
    for r in fetch_anagrafica_rows(deduplicate=True):
        try:
            lid = int(r.get("id") or 0)
        except (TypeError, ValueError):
            continue
        if lid > 0:
            persone[lid] = {
                "nome": nome_completo(r.get("nome") or "", r.get("cognome") or "") or f"#{lid}",
                "ordine": chiave_ordinamento(r.get("nome") or "", r.get("cognome") or "") or f"#{lid}",
                "reparto": str(r.get("reparto") or "").strip(),
            }

    qs = (TrainingEmployeeRecord.objects.filter(corso__in=corsi_sicurezza(), idoneo=True)
          .select_related("corso", "attestato")
          .order_by("legacy_anagrafica_id", "corso_id", "-data_completamento", "-id"))
    if f.corso:
        qs = qs.filter(corso_id=f.corso)
    visti: set[tuple[int, int]] = set()
    out = []
    q = f.q.casefold()
    for rec in qs.iterator():
        chiave = (rec.legacy_anagrafica_id, rec.corso_id)
        if chiave in visti:
            continue
        visti.add(chiave)
        lid = rec.legacy_anagrafica_id
        cessato = lid in cessati
        if cessato and not f.ex:
            continue
        p = persone.get(lid, {"nome": f"#{lid}", "ordine": f"#{lid}", "reparto": ""})
        if q and q not in p["nome"].casefold():
            continue
        if f.reparto and p["reparto"].casefold() != f.reparto.casefold():
            continue
        cert = getattr(rec, "attestato", None)
        doc_id = cert.file_attestato_id if cert is not None else None
        if f.senza_file and doc_id:
            continue
        stato = _stato(rec.data_scadenza, oggi)
        if f.stato and stato != f.stato:
            continue
        out.append({
            "legacy_id": lid,
            "nome": p["nome"] + (" (ex)" if cessato else ""),
            "ordine": p["ordine"],
            "reparto": p["reparto"],
            "corso_id": rec.corso_id,
            "corso": rec.corso.titolo,
            "codice": rec.corso.codice,
            "record_id": rec.pk,
            "data": rec.data_completamento,
            "scadenza": rec.data_scadenza,
            "stato": stato,
            "stato_label": dict(STATI)[stato],
            "ente": ((cert.rilasciato_da if cert is not None else "") or rec.teacher_name_snapshot or "").strip(),
            "numero": (cert.numero_attestato if cert is not None else "") or "",
            "doc_id": doc_id,
        })
    out.sort(key=lambda r: (r["ordine"].casefold(), r["corso"].casefold()))
    return out


def reparti(righe_tutte: list[dict]) -> list[str]:
    return sorted({r["reparto"] for r in righe_tutte if r["reparto"]}, key=str.casefold)
