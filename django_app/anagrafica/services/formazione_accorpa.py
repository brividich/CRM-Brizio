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
from datetime import date

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

logger = logging.getLogger(__name__)

from .formazione_foto import nuovo_giro  # noqa: E402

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
    from anagrafica.models_formazione import TrainingAttachment, TrainingLesson

    return {
        "id": s.pk, "codice": s.codice_sessione, "date": periodo, "era": corso_codice,
        "stato": s.get_stato_display(),
        "iscritti": TrainingEnrollment.objects.filter(sessione=s).count(),
        "completamenti": TrainingEmployeeRecord.objects.filter(sessione=s).count(),
        "lezioni": TrainingLesson.objects.filter(sessione=s).count(),
        "presenze": _presenze(s),
        "documenti": TrainingAttachment.objects.filter(sessione=s).count(),
        "esito": "Spostata nel corso raggruppato", "annullata": False,
    }


def _annulla(r, tenuto, motivo: str, user, report: dict, coppia=None) -> None:
    """Annulla ``r`` (doppione di ``tenuto``): l'iscrizione e la qualifica passano al tenuto."""
    from anagrafica.models import DipendenteQualifica

    h, dest, altro = coppia if coppia else (None, None, None)
    iscrizione_id = r.enrollment_id
    report["annullati_righe"].append({
        "record_id": r.pk,
        "iscrizione_passa": bool(iscrizione_id and tenuto.enrollment_id is None),
        "qualifiche": DipendenteQualifica.objects.filter(record_formazione_id=r.pk).count(),
        "coppia": h.codice if h else "",
        "corso": dest.codice if dest else "", "era": altro.codice if altro else "",
        "legacy_id": r.legacy_anagrafica_id, "data": _data(r.data_completamento),
        "edizione": r.sessione.codice_sessione if r.sessione_id else "",
        "edizione_id": r.sessione_id,
        "resta_edizione": tenuto.sessione.codice_sessione if tenuto.sessione_id else "",
        "resta_edizione_id": tenuto.sessione_id, "resta_data": _data(tenuto.data_completamento),
    })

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


# Relazioni col corso che l'accorpamento gestisce a parte (o che si ricalcolano da sole).
_GESTITE = {"trainingsession", "trainingemployeerecord", "trainingaccorpadecisione", "trainingdeadline",
            "attestaticartellariga", "attestaticartellaregola"}


def _relazioni_contenuti():
    """Le relazioni «contenuto del corso»: programma, argomenti, slide, quiz, e-learning, regole
    d'obbligo, assegnazioni, prerequisiti, competenze, macchine, processi…"""
    from anagrafica.models_formazione import TrainingCourse

    return [r for r in TrainingCourse._meta.related_objects if r.related_model._meta.model_name not in _GESTITE]


def _porta_contenuti(h, g) -> list[dict]:
    """Sposta su ``g`` tutto quello che punta ancora a ``h``. Se ``g`` ha già la stessa cosa
    (stesso vincolo di unicità) o lo spostamento farebbe puntare il corso a se stesso, resta su
    ``h`` e lo si dice."""
    from django.db import IntegrityError

    from anagrafica.models_formazione import TrainingCourse

    out = []
    for rel in _relazioni_contenuti():
        M, campo = rel.related_model, rel.field.name
        spostati = restano = 0
        perche = ""
        if rel.many_to_many:
            for obj in M._base_manager.filter(**{campo: h}):
                getattr(obj, campo).add(g)
                getattr(obj, campo).remove(h)
                spostati += 1
        else:
            altri = [f for f in M._meta.concrete_fields
                     if f.is_relation and f.related_model is TrainingCourse and f.name != campo]
            for obj in M._base_manager.filter(**{campo: h}).order_by("pk"):
                if any(getattr(obj, f.attname) == g.pk for f in altri):
                    restano += 1
                    perche = f"punterebbe da {g.codice} a {g.codice} stesso"
                    continue
                try:
                    with transaction.atomic():
                        M._base_manager.filter(pk=obj.pk).update(**{campo: g})
                    spostati += 1
                except IntegrityError:
                    restano += 1
                    perche = f"{g.codice} ha già la stessa voce"
        if spostati or restano:
            out.append({"cosa": str(M._meta.verbose_name_plural), "spostati": spostati,
                        "restano": restano, "perche": perche})
    return out


def _unisci_edizione(altra, tenuta) -> dict:
    """Due edizioni dello stesso giorno nello stesso corso: tutto quello che c'è solo in ``altra``
    passa in ``tenuta`` (persone iscritte, completamenti rimasti, lezioni con presenze e fogli
    firme, documenti). Le lezioni dello stesso giorno si fondono: le presenze che mancano passano
    nella lezione tenuta."""
    from django.db import IntegrityError
    from django.db.models import Max

    from anagrafica.models_formazione import (
        TrainingAttachment,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingEnrollmentLesson,
        TrainingLesson,
        TrainingLessonAttendance,
        TrainingSignatureSheet,
    )

    out = {"persone": 0, "completamenti": 0, "lezioni": 0, "presenze": 0, "documenti": 0}
    iscr_t = {e.legacy_anagrafica_id: e.pk for e in TrainingEnrollment.objects.filter(sessione=tenuta)}
    mappa: dict[int, int] = {}  # iscrizione di «altra» -> iscrizione della stessa persona in «tenuta»
    for e in TrainingEnrollment.objects.filter(sessione=altra).order_by("pk"):
        if e.legacy_anagrafica_id in iscr_t:
            mappa[e.pk] = iscr_t[e.legacy_anagrafica_id]
        else:
            TrainingEnrollment.objects.filter(pk=e.pk).update(sessione=tenuta)
            iscr_t[e.legacy_anagrafica_id] = e.pk
            out["persone"] += 1
    for r in TrainingEmployeeRecord.objects.filter(sessione=altra).order_by("pk"):  # gli annullati restano lì
        TrainingEmployeeRecord.tutti.filter(pk=r.pk).update(sessione=tenuta)
        if r.enrollment_id in mappa:
            try:
                with transaction.atomic():
                    TrainingEmployeeRecord.tutti.filter(pk=r.pk).update(enrollment_id=mappa[r.enrollment_id])
            except IntegrityError:
                pass  # l'iscrizione in «tenuta» ha già il suo completamento: questo resta senza
        out["completamenti"] += 1

    def _ripunta(qs_el):
        for el in qs_el:
            if el.enrollment_id in mappa:
                try:
                    with transaction.atomic():
                        TrainingEnrollmentLesson.objects.filter(pk=el.pk).update(enrollment_id=mappa[el.enrollment_id])
                except IntegrityError:
                    pass

    numero = TrainingLesson.objects.filter(sessione=tenuta).aggregate(m=Max("numero"))["m"] or 0
    lez_t = list(TrainingLesson.objects.filter(sessione=tenuta))
    for lez in TrainingLesson.objects.filter(sessione=altra).order_by("data", "ora_inizio", "pk"):
        stessa = next((x for x in lez_t if x.data == lez.data), None)
        if stessa is None:
            numero += 1
            TrainingLesson.objects.filter(pk=lez.pk).update(sessione=tenuta, numero=numero)
            TrainingLessonAttendance.objects.filter(lezione=lez, enrollment_id__in=list(mappa)).update(
                enrollment_id=None)
            for a in TrainingLessonAttendance.objects.filter(lezione=lez, enrollment_id__isnull=True):
                e = iscr_t.get(a.legacy_anagrafica_id)
                if e:
                    TrainingLessonAttendance.objects.filter(pk=a.pk).update(enrollment_id=e)
            _ripunta(list(TrainingEnrollmentLesson.objects.filter(lezione=lez)))
            TrainingAttachment.objects.filter(lezione=lez).update(sessione=tenuta)
            out["lezioni"] += 1
            continue
        gia = set(TrainingLessonAttendance.objects.filter(lezione=stessa).values_list("legacy_anagrafica_id", flat=True))
        for a in TrainingLessonAttendance.objects.filter(lezione=lez).exclude(legacy_anagrafica_id__in=gia):
            TrainingLessonAttendance.objects.filter(pk=a.pk).update(
                lezione=stessa, enrollment_id=iscr_t.get(a.legacy_anagrafica_id, a.enrollment_id))
            out["presenze"] += 1
        for el in TrainingEnrollmentLesson.objects.filter(lezione=lez):
            e = mappa.get(el.enrollment_id, el.enrollment_id)
            try:
                with transaction.atomic():
                    TrainingEnrollmentLesson.objects.filter(pk=el.pk).update(lezione=stessa, enrollment_id=e)
            except IntegrityError:
                pass
        TrainingSignatureSheet.objects.filter(lezione=lez).update(lezione=stessa)
        TrainingAttachment.objects.filter(lezione=lez).update(lezione=stessa, sessione=tenuta)
        for doc in lez.documenti_condivisi.all():
            doc.giornate.add(stessa)
            doc.giornate.remove(lez)
    out["documenti"] = TrainingAttachment.objects.filter(sessione=altra).update(sessione=tenuta)
    return out


def _soglia_ripetizione(corso) -> int:
    """Giorni sotto i quali due date della stessa persona nello stesso corso sono sospette (la
    stessa partecipazione scritta due volte); sopra sono ripetizioni vere (rinnovi, recurrent)."""
    if corso.validita_mesi:
        return min(180, corso.validita_mesi * 15)
    return 180


def _aggiungi_caso(report: dict, caso: dict) -> None:
    chiave = (caso["coppia"], caso["legacy_id"], tuple(caso["date"]), caso["cosa"])
    if not any((c["coppia"], c["legacy_id"], tuple(c["date"]), c["cosa"]) == chiave for c in report["da_controllare"]):
        report["da_controllare"].append(caso)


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

    from anagrafica.models_formazione import (
        TrainingAttachment,
        TrainingEnrollmentLesson,
        TrainingLesson,
        TrainingLessonAttendance,
        TrainingSignatureSheet,
    )

    lezioni = TrainingLesson.objects.filter(sessione__in=sessioni)
    contenuti = []
    for rel in _relazioni_contenuti():
        if rel.many_to_many:
            through = rel.field.remote_field.through
            contenuti.append(through._base_manager.filter(**{f"{rel.field.m2m_reverse_field_name()}__in": corsi}))
        else:
            contenuti.append(rel.related_model._base_manager.filter(**{f"{rel.field.name}__in": corsi}))
    return [
        TrainingCourse.objects.filter(pk__in=corsi),
        sessioni,
        TrainingEnrollment.objects.filter(sessione__in=sessioni),
        lezioni,
        TrainingLessonAttendance.objects.filter(lezione__in=lezioni),
        TrainingEnrollmentLesson.objects.filter(lezione__in=lezioni),
        TrainingSignatureSheet.objects.filter(lezione__in=lezioni),
        TrainingAttachment.objects.filter(sessione__in=sessioni),
        *contenuti,
        record,
        DipendenteQualifica.objects.filter(record_formazione_id__in=record.values("pk")),
        # Le righe della lettura «Attestati da cartella» puntano al corso: passano con lui.
        AttestatiCartellaRiga.objects.filter(corso_id__in=corsi),
        AttestatiCartellaRegola.objects.filter(corso_id__in=corsi),
    ]


def _fotografa_coppia(h, g, scelta: str, user, giro: str):
    """Foto delle righe di una coppia prima di toccarla: «Ripristina» le riscrive tali e quali."""
    from anagrafica.models_formazione import TrainingEmployeeRecord, TrainingSnapshot

    from .formazione_foto import crea_foto

    oggetti = [o for qs in _righe_toccate([(h, g)]) for o in qs.order_by("pk")]
    persone = TrainingEmployeeRecord.tutti.filter(corso_id__in=[h.pk, g.pk]).values_list("legacy_anagrafica_id", flat=True)
    nome = "Accorpa" if scelta == ACCORPA else "Tieni separato"
    return crea_foto(
        TrainingSnapshot.TIPO_ACCORPA, oggetti, user=user, giro=giro,
        etichetta=f"{h.codice} · {h.titolo} ⇄ {g.codice} · {g.titolo} — {nome}",
        descrizione=f"Corsi doppi: {h.codice} ⇄ {g.codice} ({nome})",
        persone=set(persone), corso_doppio_id=h.pk, scelta=scelta,
    )


def ripristina_snapshot(snapshot, user=None) -> dict:
    """Ripristina una foto (e quelle successive che toccano le stesse righe): vedi ``formazione_foto``."""
    from .formazione_foto import ripristina

    if snapshot.ripristinato_il:
        raise ValueError("Questa foto è già stata ripristinata.")
    return ripristina([snapshot.pk], user=user)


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


def _stato_righe(pks=None, corsi=None) -> dict[int, dict]:
    """Completamenti (anche annullati) come sono adesso: corso, edizione, data, annullamento.

    Si legge prima e dopo :func:`_sistema_coppia`, dentro la stessa transazione: il «prima → dopo»
    per persona è la differenza vera fra i due stati, non una stima.
    """
    from anagrafica.models_formazione import TrainingEmployeeRecord

    qs = TrainingEmployeeRecord.tutti.all()
    if pks is not None:
        qs = qs.filter(pk__in=list(pks))
    else:
        qs = qs.filter(corso_id__in=list(corsi), annullato_il__isnull=True)
    return {r["pk"]: r for r in qs.values("pk", "legacy_anagrafica_id", "corso__codice", "sessione__codice_sessione",
                                          "data_completamento", "annullato_il", "enrollment_id")}


def _riga_testo(r: dict) -> str:
    ed = r["sessione__codice_sessione"]
    return (f"{r['corso__codice']} · {'ed. ' + ed if ed else 'senza edizione'}"
            f"{' · ' + _data(r['data_completamento']) if r['data_completamento'] else ''}")


def _effetti_persone(prima: dict[int, dict], annullati: list[dict], casi: list[dict]) -> list[dict]:
    """Per ogni persona toccata dalla coppia: i suoi completamenti prima → dopo e cosa cambia per lei.

    ``annullati`` e ``casi`` sono le righe di questa coppia (da :func:`_annulla` / ``da_controllare``).
    Le persone senza nessun cambiamento non compaiono.
    """
    dopo = _stato_righe(pks=prima)
    per_annullato = {a["record_id"]: a for a in annullati if a.get("record_id")}
    casi_per: dict[int, list[str]] = defaultdict(list)
    for c in casi:
        casi_per[c["legacy_id"]].append(f"{' · '.join(c['date'])}: {c['cosa']}")
    per_persona: dict[int, list] = defaultdict(list)
    for pk, p in prima.items():
        per_persona[p["legacy_anagrafica_id"]].append((p, dopo.get(pk) or p))
    out = []
    for lid, coppie in per_persona.items():
        righe, cambia = [], False
        n_annullati = iscrizioni = qualifiche = 0
        for p, d in sorted(coppie, key=lambda x: (x[0]["data_completamento"] or date.min, x[0]["pk"])):
            a = per_annullato.get(p["pk"])
            if d["annullato_il"] and not p["annullato_il"]:
                n_annullati += 1
                testo_dopo = "annullato: è un doppione" + (
                    f" — resta la copia dell'ed. {a['resta_edizione']}" if a and a.get("resta_edizione") else "")
                if a and a.get("iscrizione_passa"):
                    iscrizioni += 1
                if a:
                    qualifiche += a.get("qualifiche", 0)
                esito = "annullato"
            elif (d["corso__codice"], d["sessione__codice_sessione"]) != (p["corso__codice"], p["sessione__codice_sessione"]):
                testo_dopo, esito = f"valido, passa in {_riga_testo(d)}", "spostato"
            else:
                testo_dopo, esito = "valido, resta com'è", "resta"
            cambia = cambia or esito != "resta"
            righe.append({"prima": _riga_testo(p), "dopo": testo_dopo, "esito": esito})
        if not cambia and not casi_per.get(lid):
            continue
        validi_prima = sum(1 for p, _ in coppie if not p["annullato_il"])
        effetto = []
        if n_annullati:
            effetto.append(f"da {validi_prima} a {validi_prima - n_annullati} completament"
                           f"{'o' if validi_prima - n_annullati == 1 else 'i'} validi: si tolgono i doppioni, "
                           "nello storico restano annullati con il motivo")
        else:
            effetto.append("nessun completamento perso: cambia solo il corso o l'edizione in cui si legge")
        if iscrizioni:
            effetto.append("l'iscrizione passa alla copia che resta")
        if qualifiche:
            effetto.append(f"{qualifiche} qualific{'a' if qualifiche == 1 else 'he'} resta{'' if qualifiche == 1 else 'no'} "
                           "collegat" + ("a" if qualifiche == 1 else "e") + " alla copia che resta")
        effetto.append("la scadenza si ricalcola dal completamento valido più recente")
        out.append({"legacy_id": lid, "righe": righe, "annullati": n_annullati, "effetto": effetto,
                    "a_mano": casi_per.get(lid, [])})
    out.sort(key=lambda x: (-x["annullati"], -len(x["a_mano"]), x["legacy_id"]))
    return out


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
    prima_righe_annullate = len(report["annullati_righe"])
    stato_prima = _stato_righe(corsi=(h.pk, g.pk))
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
        edizioni[hs.pk]["esito"] = f"{etichetta} · stesso giorno di {gemella.codice_sessione}: si uniscono"
        for r in list(TrainingEmployeeRecord.objects.filter(sessione=altra).select_related("sessione")):
            copie = list(TrainingEmployeeRecord.objects.filter(
                corso=dest, legacy_anagrafica_id=r.legacy_anagrafica_id,
                data_completamento=r.data_completamento,
            ).exclude(pk=r.pk).select_related("sessione"))
            if not copie:
                continue
            # Le due edizioni si uniscono in «tenuta»: a parità di attestato resta la copia che è già lì.
            tenuto = sorted(copie + [r], key=lambda x: (
                not _ha_attestato(x), x.sessione_id != tenuta.pk, x.enrollment_id is None, x.pk))[0]
            if tenuto.pk == r.pk:
                continue  # la copia buona è questa: passa in «tenuta», l'altra si annulla sotto
            if _ha_attestato(r):
                _aggiungi_caso(report, _caso(
                    dest, altro, h, r.legacy_anagrafica_id, [r.data_completamento],
                    "Ha l'attestato ma è un doppione: decidere quale copia tenere", r.sessione))
                continue
            _annulla(r, tenuto, motivo.format(h=h.codice, g=g.codice, data=r.data_completamento),
                     user, report, (h, dest, altro))
            persone.add(r.legacy_anagrafica_id)
        unite = _unisci_edizione(altra, tenuta)
        for k, v in unite.items():
            report["unite"][k] += v
        if not TrainingEmployeeRecord.objects.filter(sessione=altra).exists():
            altra.stato = "ANNULLATA"
            altra.save(update_fields=["stato"])
            TrainingEnrollment.objects.filter(sessione=altra, stato__in=["ISCRITTO", "IN_CORSO", "COMPLETATO"]) \
                .update(stato="RITIRATO")
            report["sessioni_annullate"] += 1
            edizioni[altra.pk]["annullata"] = True
            portate = [f"{n} {nome}" for nome, n in (
                ("persone", unite["persone"]), ("completamenti", unite["completamenti"]),
                ("lezioni", unite["lezioni"]), ("presenze", unite["presenze"]),
                ("documenti", unite["documenti"])) if n]
            edizioni[altra.pk]["esito"] = (f"Unita a {tenuta.codice_sessione} e annullata"
                                           + (f": passano {', '.join(portate)}" if portate else ": c'era già tutto"))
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
                _aggiungi_caso(report, _caso(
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
        date = [d for d in date if d]
        if len(date) < 2:
            continue
        soglia = _soglia_ripetizione(dest)
        vicine = sorted({d for a, b in zip(date, date[1:]) if (b - a).days < soglia for d in (a, b)})
        if vicine:
            _aggiungi_caso(report, _caso(
                dest, altro, h, lid, vicine,
                f"Il gestionale ha date a meno di {soglia} giorni: tenere quella vera, annullare le altre"))
        else:
            report["ripetizioni_vere"] += 1  # date lontane: rinnovi veri, restano tutti
    attestati = 0
    contenuti: list[dict] = []
    if scelta == ACCORPA:
        from anagrafica.models import AttestatiCartellaRegola, AttestatiCartellaRiga

        contenuti = _porta_contenuti(h, g)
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
        "attestati": attestati, "contenuti": contenuti,
        "persone": _effetti_persone(stato_prima, report["annullati_righe"][prima_righe_annullate:],
                                    report["da_controllare"][prima_casi:]),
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
        "attestati_spostati": 0, "attestati_rivalutati": 0, "ripetizioni_vere": 0,
        "unite": {"persone": 0, "completamenti": 0, "lezioni": 0, "presenze": 0, "documenti": 0},
        "persone_ricalcolate": 0, "dettaglio": [], "da_controllare": [], "avvisi": [],
        "annullati_righe": [], "eseguito": commit,
        "quando": f"{timezone.localtime():%d/%m/%Y %H:%M}",
    }
    with transaction.atomic():
        coppie, report["avvisi"] = trova_coppie()
        if scelte is not None:
            coppie = [(h, g) for h, g in coppie if scelte.get(h.pk) in (ACCORPA, SEPARA)]
        report["coppie"] = len(coppie)
        giro = nuovo_giro() if commit and coppie else ""
        report["giro"] = giro
        persone: set[int] = set()
        for h, g in coppie:
            scelta = scelte.get(h.pk, ACCORPA) if scelte is not None else ACCORPA
            if commit:  # una foto per coppia, presa subito prima di toccarla
                _fotografa_coppia(h, g, scelta, user, giro)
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


# Nomi diversi dello stesso corso: il recurrent PART 145 è «Human Factor + FOD + Piano della Qualità».
_SINONIMI = (
    (re.compile(r"\b(?:hf|fod|pdq|human factors?|part\s*145|piano della qualita)\b"), " part145 "),
)
_ANNO_RE = re.compile(r"^(?:19|20)\d\d$")


def _parole(t: str) -> list[str]:
    import unicodedata

    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower().replace("'", " ")
    for regex, al_posto in _SINONIMI:
        t = regex.sub(al_posto, t)
    return [w for w in re.findall(r"[a-z0-9]+", t) if w not in _VUOTE]


def parole_famiglia(titoli) -> set[str]:
    """Le parole che ricorrono nei titoli dei corsi finiti nello stesso raggruppato (almeno 3 e
    almeno un terzo dei titoli): «strumenti», «controllo», «griglie» per Taratura Strumenti."""
    from collections import Counter

    titoli = list(titoli)
    conta = Counter(w for t in titoli for w in set(_parole(t)) - _AGGIORNA
                    if len(w) >= 4 and not w.isdigit())
    soglia = max(3, len(titoli) // 3)
    return {w for w, n in conta.items() if n >= soglia}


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


def proposta(titolo_h: str, titolo_g: str, n_nel_raggruppato: int = 1,
             famiglia: set[str] | None = None) -> tuple[str, str, str]:
    """``(scelta proposta, classe, motivo)`` dai titoli. Scelta "" = da guardare.

    ``famiglia``: parole ricorrenti nei corsi dello stesso raggruppato (:func:`parole_famiglia`).
    Solo una proposta: vale quando chi gestisce la formazione la conferma."""
    import difflib

    a, b = _parole(titolo_h), _parole(titolo_g)
    sa, sb = set(a) - _AGGIORNA, set(b) - _AGGIORNA
    if not sa or not sb:
        return "", "guardare", "Titolo troppo corto per dire se è lo stesso corso"
    agg_a, agg_b = bool(set(a) & _AGGIORNA), bool(set(b) & _AGGIORNA)
    if sa == sb and agg_a == agg_b:
        if _letterale(titolo_h) == _letterale(titolo_g):
            return ACCORPA, "uguale", "Titolo uguale"
        return ACCORPA, "simile", "Stesso titolo a meno di parole come «corso», «reparto», «formazione»"
    if agg_a != agg_b and ({"asr", "sicurezza", "lavoratori", "stato", "regioni"} & (sa | sb)):
        return SEPARA, "diverso", "Uno è la formazione, l'altro l'aggiornamento: per l'Accordo Stato-Regioni sono corsi diversi"
    anni_a = {w for w in sa if _ANNO_RE.match(w)}
    anni_b = {w for w in sb if _ANNO_RE.match(w)}
    sa, sb = sa - anni_a, sb - anni_b
    numeri_a = {w for w in sa if w.isdigit()}
    numeri_b = {w for w in sb if w.isdigit()}
    if numeri_a and numeri_b and numeri_a != numeri_b:
        return "", "guardare", "Numeri diversi nei titoli (norma o revisione)"
    if anni_a != anni_b and sa and sa == sb:
        return ACCORPA, "simile", "Stesso corso di un altro anno: le sue edizioni diventano edizioni del raggruppato"
    if not sa or not sb:
        return "", "guardare", "Titolo troppo corto per dire se è lo stesso corso"
    comuni = sa & sb
    fam = (famiglia or set()) & sa
    if sa <= sb or sb <= sa:
        return ACCORPA, "simile", "Un titolo contiene l'altro"
    if n_nel_raggruppato >= 3 and fam:
        return ACCORPA, "simile", (f"Stessa famiglia dei {n_nel_raggruppato} corsi del raggruppato "
                                   f"({', '.join(sorted(fam)[:3])})")
    if not comuni:
        return SEPARA, "diverso", "Titoli senza parole in comune"
    if n_nel_raggruppato >= 3 and any(len(w) >= 4 and not w.isdigit() for w in comuni):
        return ACCORPA, "simile", f"Stessa parola chiave del raggruppato ({', '.join(sorted(comuni)[:3])})"
    if n_nel_raggruppato >= 5:
        return "", "guardare", f"Il corso raggruppato raccoglie {n_nel_raggruppato} corsi diversi"
    rapporto = difflib.SequenceMatcher(None, " ".join(sorted(sa)), " ".join(sorted(sb))).ratio()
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
    titoli_g: dict[int, list[str]] = defaultdict(list)
    for h, g in coppie:
        titoli_g[g.pk].append(h.titolo)
    famiglie = {gk: parole_famiglia(t) for gk, t in titoli_g.items()}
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
        scelta, classe, motivo = proposta(h.titolo, g.titolo, per_g[g.pk], famiglie.get(g.pk))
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
    saltati = {"trainingsession", "trainingemployeerecord", "trainingaccorpadecisione", "trainingdeadline",
               "attestaticartellariga"}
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
        "Persone prima → dopo": (["Coppia", "Scelta", "Persona", "Completamento prima", "Dopo",
                                  "Cosa cambia per la persona", "Da sistemare a mano"],
                                 [[f"{d['da']} ⇄ {d['a']}", _SCELTA.get(d.get("scelta", ACCORPA), ""),
                                   p.get("nome", f"#{p['legacy_id']}"), riga["prima"], riga["dopo"],
                                   "; ".join(p["effetto"]), " | ".join(p.get("a_mano", []))]
                                  for d in r.get("dettaglio", []) for p in d.get("persone", [])
                                  for riga in p["righe"]]),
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
