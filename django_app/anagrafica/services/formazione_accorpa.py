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
import re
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

    h, dest, altro = coppia if coppia else (None, None, None)
    report["annullati_righe"].append({
        "coppia": h.codice if h else "",
        "corso": dest.codice if dest else "", "era": altro.codice if altro else "",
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
    from anagrafica.models import AttestatiCartellaRegola, AttestatiCartellaRiga

    return [
        TrainingCourse.objects.filter(pk__in=corsi),
        sessioni,
        TrainingEnrollment.objects.filter(sessione__in=sessioni),
        record,
        DipendenteQualifica.objects.filter(record_formazione_id__in=record.values("pk")),
        # Le righe della lettura «Attestati da cartella» puntano al corso: passano con lui.
        AttestatiCartellaRiga.objects.filter(corso_id__in=corsi),
        AttestatiCartellaRegola.objects.filter(corso_id__in=corsi),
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
        descrizione=f"Prima di sistemare {len(coppie)} corsi doppi",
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
        # Le decisioni eseguite con questa foto tornano «da eseguire»: le coppie ricompaiono.
        from anagrafica.models_formazione import TrainingAccorpaDecisione

        TrainingAccorpaDecisione.objects.filter(eseguita_il__gte=snapshot.creato_il).update(eseguita_il=None)
    from .training_deadline_service import refresh_deadlines

    persone = [int(x) for x in snapshot.persone.split(",") if x.strip().isdigit()]
    for lid in persone:
        try:
            refresh_deadlines(legacy_id=lid)
        except Exception:
            logger.exception("Ricalcolo scadenze dopo ripristino fallito per %s", lid)
    return {"righe": n, "persone": len(persone)}


MOTIVO_SEPARA = ("Doppione: le edizioni del corso {h} erano raggruppate per errore nel corso {g} e tornano nel "
                 "corso {h}, dove la persona ha già il completamento del {data:%d/%m/%Y}.")

ACCORPA, SEPARA = "ACCORPA", "SEPARA"


def _caso(dest, altro, h, legacy_id, date, cosa: str, sessione=None) -> dict:
    """Un caso da sistemare a mano, in forma leggibile in pagina (JSON-serializzabile)."""
    return {
        "coppia": h.codice, "corso_id": dest.pk, "corso": dest.codice, "titolo": dest.titolo, "era": altro.codice,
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


def _sistema_coppia(h, g, scelta: str, user, report: dict, persone: set) -> None:
    """Porta le edizioni di una coppia nel corso scelto e annulla i completamenti doppi.

    - ``ACCORPA``: le edizioni del corso del gestionale (H) passano nel corso raggruppato (G),
      H diventa «Archiviato», le righe degli attestati da cartella passano a G;
    - ``SEPARA``: le copie che la migrazione aveva messo in G (edizioni col codice di H)
      tornano in H; H resta attivo col suo titolo, G tiene le sue edizioni vere.
    In entrambi i casi i doppi (stessa persona, stessa data) si annullano nel corso d'arrivo.
    """
    from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingEnrollment, TrainingSession

    if scelta == SEPARA:
        dest, altro, motivo = h, g, MOTIVO_SEPARA
        da_spostare = TrainingSession.objects.filter(corso=g, codice_sessione__startswith=f"{h.codice}-")
        etichetta = f"Torna nel corso {h.codice}"
    else:
        dest, altro, motivo = g, h, MOTIVO
        da_spostare = TrainingSession.objects.filter(corso=h)
        etichetta = f"Spostata nel corso {g.codice}"
    prima = report["record_annullati"]
    prima_casi = len(report["da_controllare"])
    spostati = 0
    edizioni: dict[int, dict] = {}
    for s in list(TrainingSession.objects.filter(corso=dest).order_by("data_inizio", "pk")):
        if scelta == SEPARA or s.codice_sessione.startswith(f"{h.codice}-"):
            edizioni[s.pk] = _info_edizione(s, dest.codice)
            edizioni[s.pk]["esito"] = f"Resta nel corso {dest.codice}"
    for hs in list(da_spostare.order_by("data_inizio", "pk")):
        edizioni[hs.pk] = _info_edizione(hs, altro.codice)
        edizioni[hs.pk]["esito"] = etichetta
        hs.corso = dest
        hs.save(update_fields=["corso"])
        spostati += TrainingEmployeeRecord.tutti.filter(sessione=hs).update(corso=dest)
        report["sessioni_spostate"] += 1
        gemella = (TrainingSession.objects.filter(corso=dest, data_inizio=hs.data_inizio)
                   .exclude(pk=hs.pk).exclude(stato="ANNULLATA")
                   .order_by("pk").first())
        if gemella is None:
            continue
        report["sessioni_gemelle"] += 1
        tenuta, altra = sorted([gemella, hs], key=lambda x: (-_presenze(x), x.pk))
        if gemella.pk not in edizioni:
            edizioni[gemella.pk] = _info_edizione(gemella, dest.codice)
            edizioni[gemella.pk]["esito"] = f"Resta nel corso {dest.codice}"
        edizioni[hs.pk]["esito"] = (f"{etichetta} · stessa data dell'edizione {gemella.codice_sessione}: "
                                    f"le copie doppie restano in {tenuta.codice_sessione}")
        for r in list(TrainingEmployeeRecord.objects.filter(sessione=altra).select_related("sessione")):
            copie = list(TrainingEmployeeRecord.objects.filter(
                corso=dest, legacy_anagrafica_id=r.legacy_anagrafica_id,
                data_completamento=r.data_completamento,
            ).exclude(pk=r.pk).select_related("sessione"))
            if not copie:
                continue
            tenuto = _scegli_tenuto(copie + [r])
            if tenuto.pk == r.pk:
                continue  # la copia buona è questa: la gemella perde l'altra sotto
            if _ha_attestato(r):
                report["da_controllare"].append(_caso(
                    dest, altro, h, r.legacy_anagrafica_id, [r.data_completamento],
                    "Ha l'attestato ma è un doppione: decidere quale copia tenere", r.sessione))
                continue
            _annulla(r, tenuto, motivo.format(h=h.codice, g=g.codice, data=r.data_completamento),
                     user, report, (h, dest, altro))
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
    if scelta == ACCORPA:
        spostati += TrainingEmployeeRecord.tutti.filter(corso=h).update(corso=g)
    report["record_spostati"] += spostati
    persone.update(TrainingEmployeeRecord.objects.filter(corso=dest).values_list("legacy_anagrafica_id", flat=True))
    # Stessa persona, stessa data, due copie rimaste in edizioni diverse del corso d'arrivo.
    doppi = (TrainingEmployeeRecord.objects.filter(corso=dest)
             .values("legacy_anagrafica_id", "data_completamento").annotate(n=Count("id")).filter(n__gt=1))
    for d in doppi:
        copie = list(TrainingEmployeeRecord.objects.filter(
            corso=dest, legacy_anagrafica_id=d["legacy_anagrafica_id"],
            data_completamento=d["data_completamento"]).select_related("sessione"))
        tenuto = _scegli_tenuto(copie)
        for r in copie:
            if r.pk == tenuto.pk:
                continue
            if _ha_attestato(r):
                report["da_controllare"].append(_caso(
                    dest, altro, h, r.legacy_anagrafica_id, [r.data_completamento],
                    "Ha l'attestato ma è un doppione: decidere quale copia tenere", r.sessione))
                continue
            _annulla(r, tenuto, motivo.format(h=h.codice, g=g.codice, data=r.data_completamento),
                     user, report, (h, dest, altro))
    # Stessa persona con due date diverse tra le copie del gestionale e dell'HUB.
    for lid in set(TrainingEmployeeRecord.objects.filter(corso=dest)
                   .filter(sessione__codice_sessione__startswith=f"{h.codice}-")
                   .values_list("legacy_anagrafica_id", flat=True)):
        date = sorted(set(TrainingEmployeeRecord.objects.filter(corso=dest, legacy_anagrafica_id=lid)
                          .filter(sessione__codice_sessione__startswith=f"{h.codice}-")
                          .values_list("data_completamento", flat=True)))
        if len(date) > 1:
            report["da_controllare"].append(_caso(
                dest, altro, h, lid, date, "Il gestionale ha date diverse: tenere quella vera, annullare le altre"))
    attestati = 0
    if scelta == ACCORPA:
        from anagrafica.models import AttestatiCartellaRegola, AttestatiCartellaRiga

        h.stato = "ARCHIVIATO"
        h.save(update_fields=["stato"])
        report["corsi_archiviati"] += 1
        attestati = AttestatiCartellaRiga.objects.filter(corso=h).update(corso=g)
        AttestatiCartellaRegola.objects.filter(corso=h).update(corso=g)
    report["attestati_spostati"] += attestati
    report["dettaglio"].append({
        "scelta": scelta, "da": h.codice, "a": g.codice, "corso_id": g.pk, "titolo": g.titolo,
        "da_id": h.pk, "titolo_da": h.titolo, "dest": dest.codice, "dest_id": dest.pk,
        "spostati": spostati, "annullati": report["record_annullati"] - prima,
        "da_sistemare": len(report["da_controllare"]) - prima_casi,
        "attestati": attestati,
        "edizioni": sorted(edizioni.values(), key=lambda e: (e["date"][6:10], e["date"][3:5], e["date"][:2], e["codice"])),
    })


def _rivaluta_attestati(corsi: set[int]) -> int:
    """Rifà l'esito delle righe «Attestati da cartella» dei corsi toccati (non quelle caricate):
    i completamenti sono cambiati di corso, l'esito (collega / crea / già presente) va rifatto."""
    from anagrafica.models import AttestatiCartellaRiga as R

    from .attestati_cartella import valuta

    n = 0
    for riga in list(R.objects.filter(corso_id__in=corsi).exclude(esito__in=(R.CARICATO, R.ERRORE))
                     .exclude(sha256="").order_by("pk")):
        valuta(riga)
        riga.save()
        n += 1
    return n


def accorpa_corsi_doppi(commit: bool = False, user=None, scelte: dict | None = None) -> dict:
    """Sistema i corsi doppi. ``scelte`` = ``{pk corso del gestionale: "ACCORPA"|"SEPARA"}``:
    si toccano solo quelle coppie. Senza ``scelte`` (comando) tutte le coppie si accorpano."""
    report: dict = {
        "coppie": 0, "sessioni_spostate": 0, "sessioni_gemelle": 0, "sessioni_annullate": 0,
        "record_spostati": 0, "record_annullati": 0, "corsi_archiviati": 0, "corsi_separati": 0,
        "attestati_spostati": 0, "attestati_rivalutati": 0,
        "persone_ricalcolate": 0, "dettaglio": [], "da_controllare": [], "avvisi": [],
        "annullati_righe": [], "eseguito": commit,
        "quando": f"{timezone.localtime():%d/%m/%Y %H:%M}",
    }
    with transaction.atomic():
        coppie, report["avvisi"] = trova_coppie()
        if scelte is not None:
            coppie = [(h, g) for h, g in coppie if scelte.get(h.pk) in (ACCORPA, SEPARA)]
        report["coppie"] = len(coppie)
        if commit and coppie:
            report["snapshot_id"] = _fotografa(coppie, user).pk
        persone: set[int] = set()
        for h, g in coppie:
            scelta = scelte.get(h.pk, ACCORPA) if scelte is not None else ACCORPA
            _sistema_coppia(h, g, scelta, user, report, persone)
            if scelta == SEPARA:
                report["corsi_separati"] += 1
        report["attestati_rivalutati"] = _rivaluta_attestati({c.pk for coppia in coppie for c in coppia})
        report["persone_ricalcolate"] = len(persone)
        if commit:
            from anagrafica.models_formazione import TrainingAccorpaDecisione

            TrainingAccorpaDecisione.objects.filter(corso_doppio_id__in=[h.pk for h, _ in coppie]) \
                .update(eseguita_il=timezone.now())
            from .training_deadline_service import refresh_deadlines

            for lid in sorted(persone):
                try:
                    refresh_deadlines(legacy_id=lid)
                except Exception:
                    logger.exception("Ricalcolo scadenze dopo accorpamento fallito per %s", lid)
        else:
            transaction.set_rollback(True)
    return report


def conta_corsi_doppi() -> int:
    """Numero di corsi col codice del gestionale ancora da sistemare (per la pagina Integrità)."""
    return len(trova_coppie()[0])


# ── Proposte e anteprima per la pagina «Corsi doppi» ─────────────────────────

_VUOTE = {"corso", "formazione", "base", "reparto", "di", "per", "training", "il", "la", "le", "e", "a", "del",
          "della", "al", "alla", "c", "o", "su", "sessione", "interno", "operativita", "corsi", "x", "i", "in",
          "dei", "delle", "nel", "nei", "con", "da"}
_AGGIORNA = {"aggiornamento", "refresh", "recurrent"}


def _parole(t: str) -> list[str]:
    import unicodedata

    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().replace("'", " ")
    return [w for w in re.findall(r"[a-z0-9]+", t) if w not in _VUOTE]


def _letterale(t: str) -> str:
    """Titolo confrontabile alla lettera: solo maiuscole, accenti, punteggiatura e «Corso/Formazione» iniziale."""
    parole = _parole_tutte(t)
    while parole and parole[0] in ("corso", "formazione"):
        parole = parole[1:]
    return " ".join(parole)


def _parole_tutte(t: str) -> list[str]:
    import unicodedata

    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().replace("'", " ")
    return re.findall(r"[a-z0-9]+", t)


def proposta(titolo_h: str, titolo_g: str, n_nel_raggruppato: int = 1) -> tuple[str, str, str]:
    """``(scelta proposta, classe, motivo)`` dai titoli. Scelta "" = da guardare.

    Solo una proposta: vale quando chi gestisce la formazione la conferma."""
    import difflib

    a, b = _parole(titolo_h), _parole(titolo_g)
    sa, sb = set(a) - _AGGIORNA, set(b) - _AGGIORNA
    if not sa or not sb:
        return "", "guardare", "Titolo troppo corto per dire se è lo stesso corso"
    if sa == sb and (set(a) & _AGGIORNA) == (set(b) & _AGGIORNA):
        if _letterale(titolo_h) == _letterale(titolo_g):
            return ACCORPA, "uguale", "Titolo uguale"
        return ACCORPA, "simile", "Stesso titolo a meno di parole come «corso», «reparto», «formazione»"
    numeri_a = {w for w in sa if w.isdigit()}
    numeri_b = {w for w in sb if w.isdigit()}
    if numeri_a and numeri_b and numeri_a != numeri_b:
        return "", "guardare", "Numeri diversi nei titoli (norma, anno o revisione)"
    if bool(set(a) & _AGGIORNA) != bool(set(b) & _AGGIORNA) and ("asr" in sa | sb or "sicurezza" in sa | sb):
        return "", "guardare", "Uno è formazione, l'altro aggiornamento"
    comuni = sa & sb
    if not comuni:
        return SEPARA, "diverso", "Titoli senza parole in comune"
    if n_nel_raggruppato >= 5 and not (sa <= sb or sb <= sa):
        return "", "guardare", f"Il corso raggruppato raccoglie {n_nel_raggruppato} corsi diversi"
    rapporto = difflib.SequenceMatcher(None, " ".join(sorted(sa)), " ".join(sorted(sb))).ratio()
    if sa <= sb or sb <= sa:
        return ACCORPA, "simile", "Un titolo contiene l'altro"
    if rapporto >= 0.75 or len(comuni) / len(sa | sb) >= 0.6:
        return ACCORPA, "simile", "Titoli quasi uguali"
    return "", "guardare", "Titoli in parte diversi"


def elenco_coppie() -> list[dict]:
    """Le coppie da sistemare con numeri, proposta e decisione salvata (pagina «Corsi doppi»)."""
    from collections import Counter

    from anagrafica.models_formazione import TrainingAccorpaDecisione, TrainingEmployeeRecord, TrainingSession

    coppie, _ = trova_coppie()
    if not coppie:
        return []
    per_g = Counter(g.pk for _, g in coppie)
    corsi = {c.pk for coppia in coppie for c in coppia}
    sessioni: dict[int, list] = {}
    for s in TrainingSession.objects.filter(corso_id__in=corsi).values("corso_id", "codice_sessione"):
        sessioni.setdefault(s["corso_id"], []).append(s["codice_sessione"])
    record: dict[int, list] = {}
    for r in (TrainingEmployeeRecord.objects.filter(corso_id__in=corsi)
              .values("corso_id", "sessione__codice_sessione", "legacy_anagrafica_id", "data_completamento")):
        record.setdefault(r["corso_id"], []).append(r)
    decisioni = {d.corso_doppio_id: d for d in TrainingAccorpaDecisione.objects
                 .filter(corso_doppio_id__in=[h.pk for h, _ in coppie]).select_related("deciso_da")}
    righe = []
    for h, g in coppie:
        pref = f"{h.codice}-"
        rec_h = record.get(h.pk, [])
        copie = [r for r in record.get(g.pk, []) if (r["sessione__codice_sessione"] or "").startswith(pref)]
        chiavi_h = {(r["legacy_anagrafica_id"], r["data_completamento"]) for r in rec_h}
        scelta, classe, motivo = proposta(h.titolo, g.titolo, per_g[g.pk])
        d = decisioni.get(h.pk)
        if d is not None and d.corso_raggruppato_id != g.pk:
            d = None  # decisione presa su un'altra coppia: non vale più
        righe.append({
            "h": h, "g": g, "proposta": scelta, "classe": classe, "motivo": motivo,
            "decisione": d, "scelta": d.scelta if d else "",
            "ed_h": len(sessioni.get(h.pk, [])),
            "ed_copie": sum(1 for c in sessioni.get(g.pk, []) if c.startswith(pref)),
            "ed_g": len(sessioni.get(g.pk, [])),
            "comp_h": len(rec_h), "comp_copie": len(copie),
            "doppi": sum(1 for r in copie if (r["legacy_anagrafica_id"], r["data_completamento"]) in chiavi_h),
            "n_nel_raggruppato": per_g[g.pk],
        })
    ordine = {"diverso": 0, "guardare": 1, "simile": 2, "uguale": 3}
    righe.sort(key=lambda x: (bool(x["scelta"]), ordine[x["classe"]], x["g"].codice, x["h"].codice))
    return righe


def uso_del_corso(corso) -> list[tuple[str, int]]:
    """Cosa punta ancora a questo corso, oltre a edizioni e completamenti (regole d'obbligo,
    competenze, qualifiche, attestati da cartella…): resta legato al corso scelto."""
    # Edizioni e completamenti li sposta la scelta; le scadenze si ricalcolano da sole.
    saltati = {"trainingsession", "trainingemployeerecord", "trainingaccorpadecisione", "trainingdeadline"}
    uso = []
    for rel in corso._meta.related_objects:
        if rel.related_model._meta.model_name in saltati:
            continue
        try:
            if rel.one_to_one:
                n = 1 if rel.related_model.objects.filter(**{rel.field.name: corso}).exists() else 0
            elif rel.many_to_many:
                n = getattr(corso, rel.get_accessor_name()).count()
            else:
                n = rel.related_model._default_manager.filter(**{rel.field.name: corso}).count()
        except Exception:
            continue
        if n:
            uso.append((str(rel.related_model._meta.verbose_name_plural), n))
    return sorted(uso)


def anteprima_coppia(h_pk: int) -> dict | None:
    """Prima e dopo di una coppia, per le due scelte (prova vera in transazione annullata)."""
    from anagrafica.models_formazione import TrainingCourse

    coppia = next(((h, g) for h, g in trova_coppie()[0] if h.pk == h_pk), None)
    if coppia is None:
        return None
    h, g = coppia
    esiti = {}
    for scelta in (ACCORPA, SEPARA):
        r = accorpa_corsi_doppi(commit=False, scelte={h.pk: scelta})
        esiti[scelta] = r
    h = TrainingCourse.objects.get(pk=h.pk)
    g = TrainingCourse.objects.get(pk=g.pk)
    return {"h": h, "g": g, "esiti": esiti, "uso_h": uso_del_corso(h), "uso_g": uso_del_corso(g)}


_SCELTA = {ACCORPA: "Accorpa", SEPARA: "Tieni separato"}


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
        ["Esito", "Decisioni eseguite" if fatto else "Prova: nel database non è cambiato niente"],
        ["Quando", r.get("quando", "")],
        ["Coppie " + ("sistemate" if fatto else "da sistemare"), r.get("coppie", 0)],
        ["Accorpate", r.get("corsi_archiviati", 0)],
        ["Tenute separate", r.get("corsi_separati", 0)],
        ["Edizioni spostate nel corso raggruppato", r.get("sessioni_spostate", 0)],
        ["Completamenti spostati", r.get("record_spostati", 0)],
        ["Completamenti doppi annullati (con il motivo)", r.get("record_annullati", 0)],
        ["Edizioni doppie annullate", r.get("sessioni_annullate", 0)],
        ["Persone a cui si ricalcolano le scadenze", r.get("persone_ricalcolate", 0)],
        ["Righe attestati da cartella spostate / rivalutate",
         f"{r.get('attestati_spostati', 0)} / {r.get('attestati_rivalutati', 0)}"],
        ["Casi da sistemare a mano", len(r.get("da_controllare", []))],
    ]
    fogli = {
        "Corsi": (["Scelta", "Corso del gestionale (codice)", "Titolo", "Corso raggruppato (codice)",
                   "Titolo del corso raggruppato", "Tutto finisce nel corso", "Edizioni", "Completamenti spostati",
                   "Doppi annullati", "Righe attestati spostate", "Da sistemare a mano"],
                  [[_SCELTA.get(d.get("scelta", ACCORPA), ""), d["da"], d.get("titolo_da", ""), d["a"], d["titolo"],
                    d.get("dest", d["a"]), len(d.get("edizioni", [])), d["spostati"], d["annullati"],
                    d.get("attestati", 0), d.get("da_sistemare", 0)] for d in r.get("dettaglio", [])]),
        "Edizioni": (["Coppia", "Edizione", "Date", "Prima: nel corso", "Stato", "Iscritti", "Completamenti", "Dopo"],
                     [[f"{d['da']} ⇄ {d['a']}", e["codice"], e["date"], e["era"], e.get("stato", ""), e["iscritti"],
                       e["completamenti"], e["esito"]]
                      for d in r.get("dettaglio", []) for e in d.get("edizioni", [])]),
        "Completamenti annullati": (["Resta nel corso", "Altro corso", "Persona", "Data", "Edizione annullata",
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
