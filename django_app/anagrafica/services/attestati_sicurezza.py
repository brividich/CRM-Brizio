"""«Attestati sicurezza» (Salute e sicurezza, ambito ISO 45001): un elenco unico degli attestati
dei corsi di sicurezza, per persona e corso, con scadenza e file.

Corso di sicurezza (:func:`filtro_corsi_sicurezza`), regola scritta anche in pagina:

- tipo del corso con «sicurezza» nel nome, oppure piano formativo con «sicurezza» nel nome;
- corso legato a una categoria di rischio (``categoria``: arriva dai fattori di rischio della mansione);
- corso che rilascia un'abilitazione di categoria «Sicurezza» (``qualifica``);
- obbligo da norma di legge o da Accordo Stato-Regioni (``fonte_obbligo``).

Stato e scadenza vengono dal motore unico dei requisiti (``services.requisiti.formazione``, regola
dell'ultimo completamento idoneo, frequenza dei processi MOD.128 compresa): gli stessi numeri di
scadenzario, cruscotto e report 45001. Compaiono anche i corsi di sicurezza obbligatori per la persona
e mai frequentati («Mancante»). Il file è l'attestato archiviato nel box documenti (``TrainingCertificate``).
"""
from __future__ import annotations

from dataclasses import dataclass

from django.db.models import Q
from django.utils import timezone

STATI = (
    ("VALIDO", "Valido"),
    ("IN_SCADENZA", "In scadenza"),
    ("SCADUTO", "Scaduto"),
    ("UNA_TANTUM", "Senza scadenza"),
    ("MANCANTE", "Mancante"),
)
# Stato del motore dei requisiti → stato della pagina.
_DA_MOTORE = {"VALIDO": "VALIDO", "IN_SCADENZA_30": "IN_SCADENZA", "IN_SCADENZA_90": "IN_SCADENZA",
              "SCADUTO": "SCADUTO", "UNA_TANTUM": "UNA_TANTUM", "MAI_FREQUENTATO": "MANCANTE"}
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


def righe(filtri: Filtri | None = None) -> list[dict]:
    """Una riga per persona × corso di sicurezza: corsi frequentati (ultimo completamento idoneo)
    e corsi obbligatori mai frequentati. Stato dal motore unico dei requisiti."""
    from anagrafica.models_formazione import TrainingEmployeeRecord
    from anagrafica.services import requisiti
    from anagrafica.reportistica.dati import filtra_in

    f = filtri or Filtri()
    oggi = timezone.localdate()
    ctx = requisiti.ambito(oggi)
    persone = {p.id: p for p in ctx._tutti() if f.ex or p.in_forza_al(oggi)}
    corsi = {c.pk: c for c in corsi_sicurezza()}
    if f.corso:
        corsi = {k: v for k, v in corsi.items() if k == f.corso}
    q = f.q.casefold()
    if q:
        persone = {k: p for k, p in persone.items() if q in p.nominativo.casefold()}
    if f.reparto:
        persone = {k: p for k, p in persone.items() if (p.reparto or "").casefold() == f.reparto.casefold()}
    if not persone or not corsi:
        return []

    # Il completamento che conta (per file, ente, numero): l'ultimo idoneo fatto entro oggi.
    ultimo: dict[tuple[int, int], object] = {}
    for rec in filtra_in(
        TrainingEmployeeRecord.objects.filter(corso_id__in=list(corsi), idoneo=True, data_completamento__lte=oggi)
        .select_related("attestato").order_by("-data_completamento", "-id"),
        "legacy_anagrafica_id", ctx.id_estesi(persone),
    ):
        ultimo.setdefault((ctx.canonico(rec.legacy_anagrafica_id), rec.corso_id), rec)

    out = []
    for v in requisiti.formazione(ctx, persone, solo_obbligatori=False):
        corso = corsi.get(v.corso.pk)
        if corso is None:
            continue
        stato = _DA_MOTORE.get(v.stato, "VALIDO")
        rec = ultimo.get((v.persona, corso.pk))
        if stato != "MANCANTE" and rec is None:
            continue
        cert = getattr(rec, "attestato", None) if rec is not None else None
        doc_id = cert.file_attestato_id if cert is not None else None
        if f.senza_file and (doc_id or rec is None):
            continue
        if f.stato and stato != f.stato:
            continue
        p = persone[v.persona]
        cessato = not p.in_forza_al(oggi)
        out.append({
            "legacy_id": v.persona,
            "nome": p.nominativo + (" (ex)" if cessato else ""),
            "ordine": p.nominativo or f"#{v.persona}",
            "reparto": p.reparto or "",
            "corso_id": corso.pk,
            "corso": corso.titolo,
            "codice": corso.codice,
            "record_id": rec.pk if rec is not None else None,
            "data": v.completato,
            "scadenza": v.scadenza,
            "stato": stato,
            "stato_label": dict(STATI)[stato],
            "obbligatorio": v.obbligatorio,
            "ente": ((cert.rilasciato_da if cert is not None else "")
                     or (rec.teacher_name_snapshot if rec is not None else "") or "").strip(),
            "numero": (cert.numero_attestato if cert is not None else "") or "",
            "doc_id": doc_id,
        })
    out.sort(key=lambda r: (r["ordine"].casefold(), r["corso"].casefold()))
    return out


def reparti(righe_tutte: list[dict]) -> list[str]:
    return sorted({r["reparto"] for r in righe_tutte if r["reparto"]}, key=str.casefold)
