"""Fase 3 HR TOOLS (n.57-58, 10/12/2026): confronto dell'export con il portale e correzione dei soli casi certi.

Decisione dell'utente (opzione c):
- in automatico solo le righe «edizione non nel portale» (corso e persona trovati, superato): edizione,
  iscrizione e completamento con le date di HR TOOLS, con lo stesso import di dicembre
  (``formazione_import.import_courses_person`` sulle sole righe certe);
- in automatico l'allineamento delle righe con «Fine corso» dopo l'estrazione: il completamento della
  persona nel corso va alla data di estrazione (come l'import di dicembre). Se ce n'è più di uno, a mano;
- tutto il resto nell'elenco «Da sistemare» (un gruppo per motivo), ricercabile nella pagina. Nessuna cancellazione.

Non sono differenze (12/12/2026, dopo le correzioni di «Integrità dati»):
- l'edizione doppia annullata da «Corsi doppi», con la sua iscrizione ritirata: non è una seconda iscrizione;
- due edizioni lo stesso giorno nel corso accorpato: vale quella col codice corso di HR TOOLS;
- il completamento della stessa edizione con la data reale (ultima presenza) tra inizio e fine corso.

Prima di applicare: foto (``TrainingSnapshot`` tipo ``HRTOOLS_FASE3``, stesso ``giro``) dei completamenti
che cambiano e delle righe create (chiavi ``nuovo:``): «Ripristina» riporta tutto com'era.
"""
from __future__ import annotations

import logging
import os
import tempfile
from collections import Counter
from datetime import date, datetime

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

TIPO_FOTO = "HRTOOLS_FASE3"


def _d(v):
    from .formazione_import import _parse_date

    return _parse_date(v)


def _si(v) -> bool:
    return str(v or "").strip().casefold() in ("si", "sì", "yes", "true", "1")


def _json(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


@transaction.atomic
def analizza(file, *, user=None, nome_file: str = ""):
    """Legge ``courses-person.xlsx`` e salva il confronto con il portale. Non cambia dati della formazione."""
    from collections import defaultdict

    from ..models_formazione import (
        HrtoolsConfronto,
        HrtoolsConfrontoRiga as R,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingSession,
    )
    from .formazione_import import _build_lookup_indexes, _norm, _read_rows, _RisolutoreCorsi
    from .formazione_integrita import codice_edizione_hr

    righe = _read_rows(file)
    estrazione = Counter(_d(r.get("Data di estrazione")) for r in righe).most_common(1)[0][0] if righe else None
    by_nome, by_cf = _build_lookup_indexes()
    risolutore = _RisolutoreCorsi(None)
    corsi: dict = {}
    for r in righe:
        k = (str(r.get("Codice corso") or "").strip(), str(r.get("Corso") or "").strip(), _d(r.get("Inizio corso")))
        if k not in corsi:
            try:
                corsi[k] = risolutore.risolvi(*k)
            except Exception as exc:  # noqa: BLE001
                corsi[k] = (None, f"errore: {exc}"[:60], k[0])
    corso_ids = sorted({c.pk for c, _, _ in corsi.values() if c is not None})
    sessioni = defaultdict(list)
    annullate, codice_ed = set(), {}
    for pk, cid, ini, stato_s, cod_s in TrainingSession.objects.filter(corso_id__in=corso_ids).values_list(
            "pk", "corso_id", "data_inizio", "stato", "codice_sessione"):
        sessioni[(cid, ini)].append(pk)
        codice_ed[pk] = codice_edizione_hr(cod_s)
        if stato_s == "ANNULLATA":
            annullate.add(pk)
    iscr = defaultdict(int)
    iscr_attive = defaultdict(int)  # senza le ritirate (edizione doppia unita a un'altra in «Corsi doppi»)
    for sid, lid, stato_i in TrainingEnrollment.objects.filter(sessione__corso_id__in=corso_ids).values_list(
            "sessione_id", "legacy_anagrafica_id", "stato"):
        iscr[(sid, lid)] += 1
        if stato_i != "RITIRATO":
            iscr_attive[(sid, lid)] += 1
    # Corsi gemelli (pagina «Corsi doppi»): lo stesso corso col codice del gestionale e quello
    # raggruppato. Un completamento già registrato sul gemello non va ricreato (analisi 10/12/2026:
    # 1.423 completamenti doppi su corsi gemelli).
    gemelli, codice_di = _gemelli()
    comp = defaultdict(list)
    ids_comp = set(corso_ids) | {g for c in corso_ids for g in gemelli.get(c, ())}
    for pk, cid, lid, d, sid in TrainingEmployeeRecord.objects.filter(corso_id__in=ids_comp).values_list(
            "pk", "corso_id", "legacy_anagrafica_id", "data_completamento", "sessione_id"):
        comp[(cid, lid)].append((d, sid, pk))

    def sul_gemello(corso_pk, lid, anno):
        """Il primo completamento della persona sul corso gemello nello stesso anno: (data, codice)."""
        for gid in sorted(gemelli.get(corso_pk, ())):
            for d, _sid, _pk in comp.get((gid, lid), []):
                if d and anno and d.year == anno:
                    return d, codice_di.get(gid, str(gid))
        return None

    conf = HrtoolsConfronto.objects.create(caricato_da=user if getattr(user, "pk", None) else None,
                                           nome_file=nome_file[:255], data_estrazione=estrazione, righe_totali=len(righe))
    esiti = Counter()
    nuove = []
    presenti = set()  # persona|codice corso: serve a «Corsi copiati da un'altra persona» (Integrità dati)
    for r in righe:
        cod = str(r.get("Codice corso") or "").strip()
        tit = str(r.get("Corso") or "").strip()
        ini, fine = _d(r.get("Inizio corso")), _d(r.get("Fine corso"))
        sup = _si(r.get("Ha superato il corso ?"))
        cf = str(r.get("Codice fiscale") or "").strip().upper()
        lid = by_cf.get(cf)
        corso, modo, _ = corsi[(cod, tit, ini)]
        if lid is not None and cod:
            presenti.add(f"{lid}|{cod}")
        gruppo, nota, record_id = R.DA_SISTEMARE, "", None
        per_nome = by_nome.get(_norm(r.get("Iscritto")).upper())
        if lid is None:
            esito = "persona non trovata (codice fiscale)"
        elif per_nome not in (None, lid):
            # L'import cerca prima per nome: se nome e codice fiscale portano a due persone non è un dato certo.
            esito = "nome e codice fiscale di due persone diverse"
        elif corso is None:
            esito = f"corso non trovato ({modo})"
        elif ini is None:
            esito = "riga senza inizio corso"
        else:
            tutte = sessioni.get((corso.pk, ini), [])
            # Le edizioni annullate restano in archivio con l'iscrizione ritirata: si guardano solo
            # se la persona non è iscritta in nessuna di quelle valide (allora vale il conto di prima).
            sids = [s for s in tutte if s not in annullate] or tutte
            n_iscr = sum(iscr_attive.get((s, lid), 0) for s in sids)
            if n_iscr == 0:
                sids, n_iscr = tutte, sum(iscr.get((s, lid), 0) for s in tutte)
            elif n_iscr > 1 and len(sids) > 1:
                # Due edizioni lo stesso giorno nel corso accorpato: vale quella col codice di HR TOOLS.
                sue = [s for s in sids if codice_ed.get(s) == cod]
                n_sue = sum(iscr_attive.get((s, lid), 0) for s in sue)
                if n_sue:
                    sids, n_iscr = sue, n_sue
            cs = comp.get((corso.pk, lid), [])
            stessa = [c for c in cs if c[0] == (fine or ini)]
            gem = sul_gemello(corso.pk, lid, (fine or ini).year) if sup and not cs else None
            if gem is not None:
                esito = "completamento già nel corso gemello"
                nota = f"completamento del {gem[0]:%d/%m/%Y} nel corso {gem[1]}: decidi in «Corsi doppi»"
            elif not sids:
                esito = "edizione non nel portale"
                if sup and (fine is None or estrazione is None or fine <= estrazione):
                    gruppo = R.AUTO_EDIZIONE
                else:
                    nota = "non superato o con fine dopo l'estrazione: da decidere a mano"
            elif n_iscr == 0:
                esito = "iscrizione mancante"
            elif n_iscr > 1:
                esito = "iscrizione doppia"
                nota = f"{len(sids)} edizioni con la stessa data" if len(sids) > 1 else "due iscrizioni"
            elif sup and not cs:
                esito = "completamento mancante"
            elif (sup and not stessa and not (fine and estrazione and fine > estrazione)
                  and any(c[1] in sids and c[0] and ini <= c[0] <= (fine or ini) for c in cs)):
                esito = "ok"  # stessa edizione, data reale (ultima presenza) tra inizio e fine corso
            elif sup and not stessa:
                esito = "completamento con altra data"
                nota = "date nel portale: " + ", ".join(f"{c[0]:%d/%m/%Y}" if c[0] else "senza data" for c in cs)
                if fine and estrazione and fine > estrazione:
                    # Il completamento di questa edizione (o l'unico della persona nel corso).
                    cs_ed = [c for c in cs if c[1] in sids] or (cs if len(cs) == 1 else [])
                    if any(c[0] == estrazione for c in cs):
                        esito = "ok"  # già allineata alla data di estrazione dall'import di dicembre
                    elif len(cs_ed) == 1 and cs_ed[0][0]:
                        gruppo, record_id = R.AUTO_FINE, cs_ed[0][2]
                        nota = f"il completamento del {cs_ed[0][0]:%d/%m/%Y} va al {estrazione:%d/%m/%Y}"
                    else:
                        nota += "; più completamenti: scegli a mano"
            elif sup and len(stessa) > 1:
                esito = "completamento doppio (stessa data)"
            elif not sup and any(c[1] in sids for c in cs):
                esito = "completamento nel portale ma non superato in HR TOOLS"
            else:
                esito = "ok"
        esiti[esito] += 1
        if esito == "ok":
            continue
        nuove.append(R(confronto=conf, id_export=str(r.get("ID") or "")[:40], codice=cod[:40], corso_titolo=tit[:300],
                       inizio=ini, fine=fine, superato=sup, persona_nome=str(r.get("Iscritto") or "")[:200],
                       codice_fiscale=cf[:20], legacy_anagrafica_id=lid, corso_id_portale=corso.pk if corso else None,
                       corso_portale=(corso.codice if corso else "")[:60], esito=esito[:80], gruppo=gruppo,
                       nota=nota[:300], record_id=record_id, dati={k: _json(v) for k, v in r.items()}))
    R.objects.bulk_create(nuove, batch_size=200)
    gruppi = Counter(n.gruppo for n in nuove)
    conf.conteggi = {"esiti": dict(esiti.most_common()), "gruppi": dict(gruppi), "presenti": sorted(presenti)}
    conf.save(update_fields=["conteggi"])
    return conf


def _gemelli() -> tuple[dict, dict]:
    """``({corso_id: {id gemelli}}, {corso_id: codice})`` dalle coppie della pagina «Corsi doppi»."""
    from collections import defaultdict

    gemelli, codice_di = defaultdict(set), {}
    try:
        from .formazione_accorpa import trova_coppie
        for h, g in trova_coppie()[0]:
            gemelli[h.pk].add(g.pk)
            gemelli[g.pk].add(h.pk)
            codice_di[h.pk], codice_di[g.pk] = h.codice, g.codice
    except Exception:  # noqa: BLE001
        logger.exception("Coppie di corsi doppi non lette: il confronto non guarda i corsi gemelli")
    return gemelli, codice_di


def prova(conf) -> dict:
    """Cosa farà «Applica» (prova a secco): edizioni, iscrizioni e completamenti da creare, date da allineare."""
    from django.db.models import Count

    from ..models_formazione import HrtoolsConfrontoRiga as R

    auto = conf.righe.filter(gruppo=R.AUTO_EDIZIONE, applicata_il__isnull=True)
    fine = conf.righe.filter(gruppo=R.AUTO_FINE, applicata_il__isnull=True)
    return {
        "edizioni": auto.values("corso_id_portale", "inizio").distinct().count(),
        "corsi": auto.values("corso_id_portale").distinct().count(),
        "iscrizioni": auto.count(), "completamenti": auto.count(),
        "date": fine.count(), "estrazione": conf.data_estrazione,
        "da_sistemare": conf.righe.filter(gruppo=R.DA_SISTEMARE).count(),
        "per_motivo": list(conf.righe.filter(gruppo=R.DA_SISTEMARE).values_list("esito").order_by("esito")
                           .annotate(n=Count("id"))),
    }


def applica(conf, user) -> dict:
    """Esegue i casi certi, con la foto prima. Una volta sola per confronto."""
    from openpyxl import Workbook

    from ..models_formazione import (
        HrtoolsConfrontoRiga as R,
        TrainingEmployeeRecord,
        TrainingEnrollment,
        TrainingSession,
    )
    from . import formazione_foto
    from .formazione_import import import_courses_person

    if conf.applicato_il:
        raise ValueError("Questo confronto è già stato applicato.")
    giro = formazione_foto.nuovo_giro()
    adesso = timezone.now()
    esito = {"edizioni": 0, "iscrizioni": 0, "completamenti": 0, "date": 0, "errori": []}
    with transaction.atomic():
        # 1) Date dopo l'estrazione: foto dei completamenti, poi la data di estrazione.
        fine = list(conf.righe.filter(gruppo=R.AUTO_FINE, applicata_il__isnull=True))
        recs = {r.pk: r for r in TrainingEmployeeRecord.objects.filter(pk__in=[x.record_id for x in fine if x.record_id])}
        if recs:
            formazione_foto.crea_foto(TIPO_FOTO, recs.values(), user=user, giro=giro,
                                      etichetta=f"HR TOOLS: {len(recs)} completamenti alla data di estrazione",
                                      persone=[r.legacy_anagrafica_id for r in recs.values()])
        for x in fine:
            rec = recs.get(x.record_id)
            if rec is None or not conf.data_estrazione:
                continue
            rec.data_completamento = conf.data_estrazione
            if rec.corso_id and getattr(rec.corso, "validita_mesi", None):
                from .formazione_import import _add_months_import

                rec.data_scadenza = _add_months_import(conf.data_estrazione, rec.corso.validita_mesi)
            rec.save()
            x.applicata_il = adesso
            x.save(update_fields=["applicata_il"])
            esito["date"] += 1

        # 2) Edizioni mancanti: lo stesso import di dicembre, sulle sole righe certe.
        auto = list(conf.righe.filter(gruppo=R.AUTO_EDIZIONE, applicata_il__isnull=True))
        if auto:
            prima = {m: (m.objects.order_by("-pk").values_list("pk", flat=True).first() or 0)
                     for m in (TrainingSession, TrainingEnrollment, TrainingEmployeeRecord)}
            wb = Workbook()
            ws = wb.active
            testa = list(auto[0].dati)
            ws.append(testa)
            for x in auto:
                ws.append([x.dati.get(k) for k in testa])
            fd, percorso = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            try:
                wb.save(percorso)
                report = import_courses_person(percorso, commit=True)
            finally:
                try:
                    os.remove(percorso)
                except OSError:
                    pass
            if report.get("annullato"):
                # Tutto o niente: l'import non ha scritto; si annulla anche l'allineamento delle date.
                raise ValueError("Applica annullato, niente cambiato: " + "; ".join((report.get("errors") or [])[:5]))
            esito["errori"] = (report.get("errors") or [])[:20]
            corsi = {x.corso_id_portale for x in auto}
            nuovi = []
            for m, chiave in ((TrainingSession, "corso_id__in"), (TrainingEnrollment, "sessione__corso_id__in"),
                              (TrainingEmployeeRecord, "corso_id__in")):
                pks = list(m.objects.filter(pk__gt=prima[m], **{chiave: corsi}).values_list("pk", flat=True))
                nuovi += [f"nuovo:{m._meta.label_lower}:{pk}" for pk in pks]
                esito[{TrainingSession: "edizioni", TrainingEnrollment: "iscrizioni",
                       TrainingEmployeeRecord: "completamenti"}[m]] = len(pks)
            foto = formazione_foto.crea_foto(TIPO_FOTO, [], user=user, giro=giro,
                                             etichetta=f"HR TOOLS: {len(auto)} righe con edizione mancante",
                                             persone=[x.legacy_anagrafica_id for x in auto])
            foto.chiavi = "\n".join(sorted(nuovi))
            foto.save(update_fields=["chiavi"])
            R.objects.filter(pk__in=[x.pk for x in auto]).update(applicata_il=adesso)
        conf.applicato_il, conf.applicato_da, conf.giro = adesso, user if getattr(user, "pk", None) else None, giro
        conf.esito_applica = esito
        conf.save(update_fields=["applicato_il", "applicato_da", "giro", "esito_applica"])
    return esito


def ripristina(conf, user) -> dict:
    """Riporta indietro «Applica»: le foto del giro (date) e l'annullamento di ciò che è stato creato."""
    from ..models_formazione import TrainingSnapshot

    ids = list(TrainingSnapshot.objects.filter(tipo=TIPO_FOTO, giro=conf.giro, ripristinato_il__isnull=True)
               .values_list("pk", flat=True))
    if not conf.giro or not ids:
        raise ValueError("Niente da ripristinare.")
    from . import formazione_foto

    esito = formazione_foto.ripristina(ids, user)
    conf.righe.update(applicata_il=None)
    conf.applicato_il, conf.applicato_da = None, None
    conf.save(update_fields=["applicato_il", "applicato_da"])
    return esito
