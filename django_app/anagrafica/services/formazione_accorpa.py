"""Accorpamento dei corsi doppi: un corso è l'insieme delle edizioni dello stesso corso.

La migrazione del 22/05/2026 ha raggruppato per titolo, sotto un corso dell'HUB, le
edizioni che nel gestionale HR TOOLS hanno codici diversi: l'edizione conserva il
codice d'origine come prefisso (``23021-20290526`` sotto il corso 172). Import
successivi hanno ricreato quei corsi con il codice di HR TOOLS e registrato di nuovo
i completamenti: la stessa persona risulta formata due volte, in due corsi.

``accorpa_corsi_doppi`` riporta nel corso raggruppato (G) le edizioni del corso con il
codice di HR TOOLS (H):

- ogni edizione di H passa sotto G con iscritti, lezioni, presenze e completamenti;
- se G ha già un'edizione con la stessa data d'inizio (la gemella) resta quella con più
  presenze registrate; dall'altra si annullano, con il motivo, i completamenti che la
  persona ha già nella stessa data, e se non le resta niente di suo diventa «Annullata»;
- un completamento non si cancella mai: si annulla e resta nello storico;
- i completamenti con attestato emesso non si annullano: finiscono tra i «da controllare»;
- le date diverse tra le due copie non si toccano: finiscono tra i «da controllare»;
- il corso H diventa «Archiviato»; l'import del gestionale riconosce il codice dalle
  edizioni e scrive nel corso raggruppato;
- a fine giro si ricalcolano le scadenze delle persone toccate.

Senza ``commit`` tutto gira dentro una transazione annullata: la prova legge e scrive
esattamente come il giro vero, poi non resta niente.
"""
from __future__ import annotations

import logging
from collections import defaultdict

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

logger = logging.getLogger(__name__)

MOTIVO = ("Doppione: il corso {h} (codice del gestionale) è accorpato al corso {g}, "
          "dove la persona ha già il completamento del {data:%d/%m/%Y}.")


def _prefisso(codice_sessione: str) -> str:
    """Codice del corso d'origine scritto nell'edizione (``23021-20290526`` → ``23021``)."""
    if "-" not in (codice_sessione or ""):
        return ""
    return codice_sessione.split("-", 1)[0]


def corso_accorpato(codice: str):
    """Corso raggruppato che contiene le edizioni di ``codice``, se il corso con quel
    codice è stato accorpato (archiviato) o non esiste. Usato dall'import."""
    from anagrafica.models_formazione import TrainingCourse, TrainingSession

    proprio = TrainingCourse.objects.filter(codice=codice).first()
    if proprio is not None and proprio.stato != "ARCHIVIATO":
        return None
    s = (TrainingSession.objects
         .filter(codice_sessione__startswith=f"{codice}-")
         .exclude(corso__codice=codice).exclude(corso__stato="ARCHIVIATO")
         .select_related("corso").order_by("pk").first())
    return s.corso if s is not None else None


def trova_coppie() -> tuple[list[tuple], list[str]]:
    """``([(H, G)], [avvisi])``: corso col codice del gestionale → corso raggruppato.

    Una coppia vale solo se il corso H non è archiviato, non raggruppa a sua volta
    altre edizioni e le sue edizioni stanno in un solo corso G."""
    from anagrafica.models_formazione import TrainingCourse, TrainingSession

    corsi = {c.codice: c for c in TrainingCourse.objects.exclude(stato="ARCHIVIATO")}
    verso: dict[int, set[int]] = defaultdict(set)
    raggruppanti: set[int] = set()
    for s in (TrainingSession.objects.exclude(stato="ANNULLATA")
              .select_related("corso").only("codice_sessione", "corso__codice", "corso__stato")):
        p = _prefisso(s.codice_sessione)
        if not p or p == s.corso.codice or p not in corsi or s.corso.stato == "ARCHIVIATO":
            continue
        verso[corsi[p].pk].add(s.corso_id)
        raggruppanti.add(s.corso_id)
    per_pk = {c.pk: c for c in corsi.values()}
    coppie, avvisi = [], []
    for h_pk, g_pks in sorted(verso.items()):
        h = per_pk[h_pk]
        if len(g_pks) > 1:
            avvisi.append(f"corso {h.codice}: edizioni raggruppate in più corsi "
                          f"({', '.join(sorted(per_pk[g].codice for g in g_pks if g in per_pk))}): non accorpato")
            continue
        if h_pk in raggruppanti:
            avvisi.append(f"corso {h.codice}: raggruppa a sua volta altre edizioni: non accorpato")
            continue
        g = per_pk.get(next(iter(g_pks)))
        if g is not None:
            coppie.append((h, g))
    return coppie, avvisi


def _ha_attestato(r) -> bool:
    from anagrafica.models_formazione import TrainingCertificate

    return bool(r.numero_protocollo) or TrainingCertificate.objects.filter(record=r).exists()


def _presenze(sessione) -> int:
    from anagrafica.models_formazione import TrainingLessonAttendance

    return TrainingLessonAttendance.objects.filter(lezione__sessione=sessione).count()


def _data(d) -> str:
    return f"{d:%d/%m/%Y}" if d else ""


def _info_edizione(s, corso_codice: str) -> dict:
    """Riga «prima → dopo» di un'edizione, letta prima di toccarla (JSON-serializzabile)."""
    from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingEnrollment

    periodo = _data(s.data_inizio)
    if s.data_fine and s.data_fine != s.data_inizio:
        periodo += f" – {_data(s.data_fine)}"
    return {
        "id": s.pk, "codice": s.codice_sessione, "date": periodo, "era": corso_codice,
        "stato": s.get_stato_display(),
        "iscritti": TrainingEnrollment.objects.filter(sessione=s).count(),
        "completamenti": TrainingEmployeeRecord.objects.filter(sessione=s).count(),
        "esito": "Spostata nel corso raggruppato", "annullata": False,
    }


def _annulla(r, tenuto, motivo: str, user, report: dict, coppia=None) -> None:
    """Annulla ``r`` (doppione di ``tenuto``): l'iscrizione e la qualifica passano al tenuto."""
    from anagrafica.models import DipendenteQualifica

    h, g = coppia if coppia else (None, None)
    report["annullati_righe"].append({
        "corso": g.codice if g else "", "era": h.codice if h else "",
        "legacy_id": r.legacy_anagrafica_id, "data": _data(r.data_completamento),
        "edizione": r.sessione.codice_sessione if r.sessione_id else "",
        "edizione_id": r.sessione_id,
        "resta_edizione": tenuto.sessione.codice_sessione if tenuto.sessione_id else "",
        "resta_edizione_id": tenuto.sessione_id, "resta_data": _data(tenuto.data_completamento),
    })

    iscrizione_id = r.enrollment_id
    r.annullato_il = timezone.now()
    r.annullato_da = user if getattr(user, "pk", None) else None
    r.annullato_da_nome = (user.get_full_name() or user.get_username()) if getattr(user, "pk", None) \
        else "Accorpamento corsi doppi"
    r.annullato_motivo = motivo
    r.enrollment = None
    r.save(update_fields=["annullato_il", "annullato_da", "annullato_da_nome", "annullato_motivo", "enrollment"])
    if iscrizione_id and tenuto.enrollment_id is None:
        tenuto.enrollment_id = iscrizione_id
        tenuto.save(update_fields=["enrollment"])
    DipendenteQualifica.objects.filter(record_formazione_id=r.pk).update(record_formazione_id=tenuto.pk)
    report["record_annullati"] += 1


def _righe_toccate(coppie):
    """Querysets di tutte le righe che l'accorpamento può modificare."""
    from anagrafica.models import DipendenteQualifica
    from anagrafica.models_formazione import (
        TrainingCourse,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingSession,
    )

    corsi = {c.pk for coppia in coppie for c in coppia}
    sessioni = TrainingSession.objects.filter(corso_id__in=corsi)
    record = TrainingEmployeeRecord.tutti.filter(corso_id__in=corsi)
    return [
        TrainingCourse.objects.filter(pk__in=corsi),
        sessioni,
        TrainingEnrollment.objects.filter(sessione__in=sessioni),
        record,
        DipendenteQualifica.objects.filter(record_formazione_id__in=record.values("pk")),
    ]


def _fotografa(coppie, user):
    """Foto delle righe prima di accorparle: «Ripristina com'era» le riscrive tali e quali."""
    from django.core import serializers

    from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingSnapshot

    oggetti = [o for qs in _righe_toccate(coppie) for o in qs.order_by("pk")]
    corsi = {c.pk for coppia in coppie for c in coppia}
    persone = sorted(set(TrainingEmployeeRecord.tutti.filter(corso_id__in=corsi)
                         .values_list("legacy_anagrafica_id", flat=True)) - {None})
    return TrainingSnapshot.objects.create(
        tipo=TrainingSnapshot.TIPO_ACCORPA,
        descrizione=f"Prima di accorpare {len(coppie)} corsi doppi",
        dati=serializers.serialize("json", oggetti),
        n_righe=len(oggetti),
        persone=",".join(str(p) for p in persone),
        creato_da=user if getattr(user, "pk", None) else None,
    )


def ripristina_snapshot(snapshot, user=None) -> dict:
    """Riscrive le righe della foto com'erano e ricalcola le scadenze delle persone toccate."""
    from django.core import serializers

    if snapshot.ripristinato_il:
        raise ValueError("Questa foto è già stata ripristinata.")
    n = 0
    with transaction.atomic():
        for d in serializers.deserialize("json", snapshot.dati):
            d.save()
            n += 1
        snapshot.ripristinato_il = timezone.now()
        snapshot.ripristinato_da = user if getattr(user, "pk", None) else None
        snapshot.save(update_fields=["ripristinato_il", "ripristinato_da"])
    from .training_deadline_service import refresh_deadlines

    persone = [int(x) for x in snapshot.persone.split(",") if x.strip().isdigit()]
    for lid in persone:
        try:
            refresh_deadlines(legacy_id=lid)
        except Exception:
            logger.exception("Ricalcolo scadenze dopo ripristino fallito per %s", lid)
    return {"righe": n, "persone": len(persone)}


def _caso(g, h, legacy_id, date, cosa: str, sessione=None) -> dict:
    """Un caso da sistemare a mano, in forma leggibile in pagina (JSON-serializzabile)."""
    return {
        "corso_id": g.pk, "corso": g.codice, "titolo": g.titolo, "era": h.codice,
        "legacy_id": legacy_id, "date": [f"{d:%d/%m/%Y}" for d in date if d],
        "edizione": sessione.codice_sessione if sessione else "",
        "sessione_id": sessione.pk if sessione else None, "cosa": cosa,
    }


def _scegli_tenuto(records: list):
    """Tra copie dello stesso completamento resta quella con attestato, poi con iscrizione,
    poi in un'edizione non annullata, poi la più vecchia."""
    return sorted(records, key=lambda r: (
        not _ha_attestato(r), r.enrollment_id is None,
        bool(r.sessione_id and r.sessione.stato == "ANNULLATA"), r.pk,
    ))[0]


def accorpa_corsi_doppi(commit: bool = False, user=None) -> dict:
    from anagrafica.models_formazione import (
        TrainingCourse,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingSession,
    )

    report: dict = {
        "coppie": 0, "sessioni_spostate": 0, "sessioni_gemelle": 0, "sessioni_annullate": 0,
        "record_spostati": 0, "record_annullati": 0, "corsi_archiviati": 0,
        "persone_ricalcolate": 0, "dettaglio": [], "da_controllare": [], "avvisi": [],
        "annullati_righe": [], "eseguito": commit,
        "quando": f"{timezone.localtime():%d/%m/%Y %H:%M}",
    }
    with transaction.atomic():
        coppie, report["avvisi"] = trova_coppie()
        report["coppie"] = len(coppie)
        if commit and coppie:
            report["snapshot_id"] = _fotografa(coppie, user).pk
        persone: set[int] = set()
        for h, g in coppie:
            prima = report["record_annullati"]
            prima_casi = len(report["da_controllare"])
            spostati = 0
            edizioni: dict[int, dict] = {}
            for hs in list(TrainingSession.objects.filter(corso=h).order_by("data_inizio", "pk")):
                edizioni[hs.pk] = _info_edizione(hs, h.codice)
                hs.corso = g
                hs.save(update_fields=["corso"])
                spostati += TrainingEmployeeRecord.tutti.filter(sessione=hs).update(corso=g)
                report["sessioni_spostate"] += 1
                gemella = (TrainingSession.objects.filter(corso=g, data_inizio=hs.data_inizio)
                           .exclude(pk=hs.pk).exclude(stato="ANNULLATA")
                           .order_by("pk").first())
                if gemella is None:
                    continue
                report["sessioni_gemelle"] += 1
                tenuta, altra = sorted([gemella, hs], key=lambda s: (-_presenze(s), s.pk))
                if gemella.pk not in edizioni:
                    edizioni[gemella.pk] = _info_edizione(gemella, g.codice)
                    edizioni[gemella.pk]["esito"] = "Già nel corso raggruppato"
                edizioni[hs.pk]["esito"] = (f"Spostata · stessa data dell'edizione {gemella.codice_sessione}: "
                                            f"le copie doppie restano in {tenuta.codice_sessione}")
                for r in list(TrainingEmployeeRecord.objects.filter(sessione=altra).select_related("sessione")):
                    copie = list(TrainingEmployeeRecord.objects.filter(
                        corso=g, legacy_anagrafica_id=r.legacy_anagrafica_id,
                        data_completamento=r.data_completamento,
                    ).exclude(pk=r.pk).select_related("sessione"))
                    if not copie:
                        continue
                    tenuto = _scegli_tenuto(copie + [r])
                    if tenuto.pk == r.pk:
                        continue  # la copia buona è questa: la gemella perde l'altra sotto
                    if _ha_attestato(r):
                        report["da_controllare"].append(_caso(
                            g, h, r.legacy_anagrafica_id, [r.data_completamento],
                            "Ha l'attestato ma è un doppione: decidere quale copia tenere",
                            r.sessione))
                        continue
                    _annulla(r, tenuto, MOTIVO.format(h=h.codice, g=g.codice, data=r.data_completamento),
                             user, report, (h, g))
                    persone.add(r.legacy_anagrafica_id)
                ancora = TrainingEmployeeRecord.objects.filter(sessione=altra).exists()
                iscritti_altra = set(TrainingEnrollment.objects.filter(sessione=altra)
                                     .values_list("legacy_anagrafica_id", flat=True))
                iscritti_tenuta = set(TrainingEnrollment.objects.filter(sessione=tenuta)
                                      .values_list("legacy_anagrafica_id", flat=True))
                if not ancora and iscritti_altra <= iscritti_tenuta:
                    altra.stato = "ANNULLATA"
                    altra.save(update_fields=["stato"])
                    TrainingEnrollment.objects.filter(sessione=altra, stato__in=["ISCRITTO", "IN_CORSO", "COMPLETATO"]) \
                        .update(stato="RITIRATO")
                    report["sessioni_annullate"] += 1
                    edizioni[altra.pk]["annullata"] = True
                    edizioni[altra.pk]["esito"] = (f"Annullata: doppione di {tenuta.codice_sessione}, "
                                                   "le persone restano lì")
            spostati += TrainingEmployeeRecord.tutti.filter(corso=h).update(corso=g)
            report["record_spostati"] += spostati
            persone.update(TrainingEmployeeRecord.objects.filter(corso=g).values_list("legacy_anagrafica_id", flat=True))
            # Stessa persona, stessa data, due copie rimaste in edizioni diverse del corso.
            doppi = (TrainingEmployeeRecord.objects.filter(corso=g)
                     .values("legacy_anagrafica_id", "data_completamento").annotate(n=Count("id")).filter(n__gt=1))
            for d in doppi:
                copie = list(TrainingEmployeeRecord.objects.filter(
                    corso=g, legacy_anagrafica_id=d["legacy_anagrafica_id"],
                    data_completamento=d["data_completamento"]).select_related("sessione"))
                tenuto = _scegli_tenuto(copie)
                for r in copie:
                    if r.pk == tenuto.pk:
                        continue
                    if _ha_attestato(r):
                        report["da_controllare"].append(_caso(
                            g, h, r.legacy_anagrafica_id, [r.data_completamento],
                            "Ha l'attestato ma è un doppione: decidere quale copia tenere",
                            r.sessione))
                        continue
                    _annulla(r, tenuto, MOTIVO.format(h=h.codice, g=g.codice, data=r.data_completamento),
                             user, report, (h, g))
            # Stessa persona con due date diverse tra le copie del gestionale e dell'HUB.
            for lid in set(TrainingEmployeeRecord.objects.filter(corso=g)
                           .filter(sessione__codice_sessione__startswith=f"{h.codice}-")
                           .values_list("legacy_anagrafica_id", flat=True)):
                date = sorted(set(TrainingEmployeeRecord.objects.filter(corso=g, legacy_anagrafica_id=lid)
                                  .filter(sessione__codice_sessione__startswith=f"{h.codice}-")
                                  .values_list("data_completamento", flat=True)))
                if len(date) > 1:
                    report["da_controllare"].append(_caso(
                        g, h, lid, date,
                        "Il gestionale ha date diverse: tenere quella vera, annullare le altre"))
            h.stato = "ARCHIVIATO"
            h.save(update_fields=["stato"])
            report["corsi_archiviati"] += 1
            report["dettaglio"].append({
                "da": h.codice, "a": g.codice, "corso_id": g.pk, "titolo": g.titolo,
                "da_id": h.pk, "titolo_da": h.titolo,
                "spostati": spostati, "annullati": report["record_annullati"] - prima,
                "da_sistemare": len(report["da_controllare"]) - prima_casi,
                "edizioni": list(edizioni.values()),
            })
        if commit:
            from .training_deadline_service import refresh_deadlines

            for lid in sorted(persone):
                try:
                    refresh_deadlines(legacy_id=lid)
                except Exception:
                    logger.exception("Ricalcolo scadenze dopo accorpamento fallito per %s", lid)
            report["persone_ricalcolate"] = len(persone)
        else:
            report["persone_ricalcolate"] = len(persone)
            transaction.set_rollback(True)
    return report


def conta_corsi_doppi() -> int:
    """Numero di corsi col codice del gestionale da accorpare (per la pagina Integrità)."""
    return len(trova_coppie()[0])


def esito_xlsx(r: dict) -> bytes:
    """Excel «prima → dopo» di una prova (o di un accorpamento): corsi, edizioni,
    completamenti annullati con la copia che resta, casi da sistemare a mano.
    ``r`` è l'esito con i nomi già risolti (vista Integrità dati)."""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from core.excel_export import write_cell

    fatto = r.get("eseguito")
    riepilogo = [
        ["Esito", "Accorpamento fatto" if fatto else "Prova: nel database non è cambiato niente"],
        ["Quando", r.get("quando", "")],
        ["Corsi doppi " + ("accorpati" if fatto else "da accorpare"), r.get("coppie", 0)],
        ["Edizioni spostate nel corso raggruppato", r.get("sessioni_spostate", 0)],
        ["Completamenti spostati", r.get("record_spostati", 0)],
        ["Completamenti doppi annullati (con il motivo)", r.get("record_annullati", 0)],
        ["Edizioni doppie annullate", r.get("sessioni_annullate", 0)],
        ["Persone a cui si ricalcolano le scadenze", r.get("persone_ricalcolate", 0)],
        ["Casi da sistemare a mano", len(r.get("da_controllare", []))],
    ]
    fogli = {
        "Corsi": (["Corso doppio (codice)", "Titolo del corso doppio", "Va nel corso (codice)",
                   "Titolo del corso raggruppato", "Edizioni", "Completamenti spostati",
                   "Doppioni annullati", "Da sistemare a mano"],
                  [[d["da"], d.get("titolo_da", ""), d["a"], d["titolo"], len(d.get("edizioni", [])),
                    d["spostati"], d["annullati"], d.get("da_sistemare", 0)] for d in r.get("dettaglio", [])]),
        "Edizioni": (["Corso raggruppato", "Edizione", "Date", "Prima: nel corso", "Stato", "Iscritti",
                      "Completamenti", "Dopo"],
                     [[d["a"], e["codice"], e["date"], e["era"], e.get("stato", ""), e["iscritti"],
                       e["completamenti"], e["esito"]]
                      for d in r.get("dettaglio", []) for e in d.get("edizioni", [])]),
        "Completamenti annullati": (["Corso raggruppato", "Era nel corso", "Persona", "Data", "Edizione annullata",
                                     "Resta la copia dell'edizione", "Data della copia che resta"],
                                    [[a["corso"], a["era"], a.get("nome", ""), a["data"], a["edizione"],
                                      a["resta_edizione"], a["resta_data"]] for a in r.get("annullati_righe", [])]),
        "Da sistemare a mano": (["Corso", "Titolo", "Era nel corso", "Persona", "Edizione", "Date", "Cosa fare"],
                                [[c["corso"], c["titolo"], c["era"], c.get("nome", ""), c.get("edizione", ""),
                                  " · ".join(c.get("date", [])), c["cosa"]] for c in r.get("da_controllare", [])]),
    }
    wb = Workbook()
    ws = wb.active
    ws.title = "Riepilogo"
    for i, (k, v) in enumerate(riepilogo, 1):
        write_cell(ws, i, 1, k).font = Font(bold=True)
        write_cell(ws, i, 2, v)
    ws.column_dimensions["A"].width = 48
    ws.column_dimensions["B"].width = 50
    testata = PatternFill("solid", fgColor="1E3A5F")
    for nome, (colonne, righe) in fogli.items():
        ws = wb.create_sheet(nome)
        for j, col in enumerate(colonne, 1):
            c = write_cell(ws, 1, j, col)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = testata
            c.alignment = Alignment(vertical="center")
        for i, riga in enumerate(righe, 2):
            for j, valore in enumerate(riga, 1):
                write_cell(ws, i, j, valore)
        for j, col in enumerate(colonne, 1):
            lungh = max([len(str(col))] + [len(str(x[j - 1] or "")) for x in righe[:500]])
            ws.column_dimensions[get_column_letter(j)].width = min(max(lungh + 2, 10), 60)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(colonne))}{max(len(righe) + 1, 2)}"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
