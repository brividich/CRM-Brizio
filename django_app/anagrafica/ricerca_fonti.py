"""Contenuti di Anagrafica per «Cerca o vai a…» (Ctrl+K) e per l'Assistente AI.

Fonti: corsi di formazione, edizioni, mansioni di rischio, mansioni lavorative (Mansionario),
reparti, aree, ruoli, centri di costo, qualifiche e fornitori. Vedi ``core/ricerca_contenuti.py``.

Regole:

- ``puo_vedere`` usa lo stesso controllo della pagina che il link apre: l'ACL del percorso
  (``core.middleware.acl_allows_path``, la stessa decisione dell'``ACLMiddleware``) più l'helper
  della vista, quando la vista ne ha uno. Fail-closed: un errore nega.
- I brani portano tutto il contenuto della scheda (descrizioni, programma, durate, validità,
  requisiti, normativa, collegamenti) ma **mai dati personali**: niente nomi di iscritti,
  partecipanti o possessori, esiti personali, visite, codici fiscali, retribuzioni. Delle persone
  si dà solo il numero. Fanno eccezione i responsabili di reparto/area e i docenti, che sono
  dati organizzativi/professionali.
"""
from __future__ import annotations

import hashlib
import logging

from django.db.models import Count, Max, Prefetch, Q
from django.urls import reverse
from django.utils import timezone

from core.ricerca_contenuti import Brano, Fonte, q_parole, riga

logger = logging.getLogger(__name__)

# Piani dei corsi di prova (stessa regola di ``services/formazione_tipi.piani_di_prova``).
_PIANI_PROVA = ("prova", "test", "prove")
_MAX_EDIZIONI_NEL_CORSO = 15


# ── permessi ────────────────────────────────────────────────────────────────

def _acl(request, path: str) -> bool:
    """Stessa decisione dell'``ACLMiddleware`` su ``path`` (cache per richiesta). Errore = no."""
    try:
        if getattr(request.user, "is_superuser", False):
            return True
        cache = getattr(request, "_ricerca_fonti_acl", None)
        if cache is None:
            cache = {}
            setattr(request, "_ricerca_fonti_acl", cache)
        if path not in cache:
            from core.ricerca_contenuti import acl_consente

            cache[path] = acl_consente(request, path)
        return cache[path]
    except Exception:
        logger.warning("ricerca_fonti anagrafica: ACL di %s non calcolata", path, exc_info=True)
        return False


def _sicuro(funzione, request) -> bool:
    """``funzione(request)`` una volta sola per richiesta (più fonti usano lo stesso helper:
    corsi, edizioni e mansioni di rischio ``_can_view_formazione``; Mansionario, struttura e
    competenze ``_puo_vedere``). Errore = no."""
    chiave = f"{getattr(funzione, '__module__', '')}.{getattr(funzione, '__qualname__', repr(funzione))}"
    cache = getattr(request, "_ricerca_fonti_helper", None)
    if cache is None:
        cache = {}
        try:
            setattr(request, "_ricerca_fonti_helper", cache)
        except Exception:
            pass
    if chiave not in cache:
        try:
            cache[chiave] = bool(funzione(request))
        except Exception:
            logger.warning("ricerca_fonti anagrafica: permesso non calcolato", exc_info=True)
            cache[chiave] = False
    return cache[chiave]


def _vede_formazione(request) -> bool:
    """Come ``formazione_corso_detail``: ACL dei corsi + ``_can_view_formazione``."""
    from .views import _helpers

    return _acl(request, "/anagrafica/formazione/corsi/") and _sicuro(_helpers._can_view_formazione, request)


def _vede_edizioni(request) -> bool:
    """Come ``formazione_sessione_detail``: ACL delle sessioni + ``_can_view_formazione``."""
    from .views import _helpers

    return _acl(request, "/anagrafica/formazione/sessioni/") and _sicuro(_helpers._can_view_formazione, request)


def _vede_mansioni_rischio(request) -> bool:
    """Come ``mansione_requisiti``: ACL del catalogo mansioni + ``_can_view_formazione``."""
    from .views import _helpers

    return _acl(request, "/anagrafica/mansioni/") and _sicuro(_helpers._can_view_formazione, request)


def _vede_mansionario(request) -> bool:
    """Come ``mansionario_mansione``: ACL del Mansionario + (``_puo_vedere`` o ``_puo_valutare``)."""
    from . import views_mansionario as vm

    return _acl(request, "/anagrafica/mansionario/") and (
        _sicuro(vm._puo_vedere, request) or _sicuro(vm._puo_valutare, request))


def _vede_struttura(request) -> bool:
    """Come ``struttura_org`` e le sue schede: ACL della struttura + ``views_mansionario._puo_vedere``."""
    from . import views_mansionario as vm

    return _acl(request, "/anagrafica/struttura/") and _sicuro(vm._puo_vedere, request)


def _vede_centri_costo(request) -> bool:
    """``centri_costo`` non ha helper: decide l'ACL del percorso."""
    return _acl(request, "/anagrafica/aree/centri-di-costo/")


def _vede_qualifiche(request) -> bool:
    """``tipo_qualifica_detail`` non ha helper: decide l'ACL del catalogo qualifiche."""
    return _acl(request, "/anagrafica/qualifiche/")


def _vede_fornitori(request) -> bool:
    """``fornitori:fornitore_detail`` non ha helper: decide l'ACL del modulo Fornitori."""
    return _acl(request, "/fornitori/elenco/")


# ── utilità ─────────────────────────────────────────────────────────────────

def pertinenza(q: str, codice: str, titolo: str) -> int:
    """Quanto un risultato risponde a ``q`` (0 = il più pertinente).

    0 codice uguale · 1 codice che inizia così · 2 titolo che inizia con la frase · 3 titolo che
    contiene la frase · 4 tutte le parole nel codice o nel titolo · 5 trovato solo negli altri campi
    (descrizione, programma, tipo, piano…). Così chi scrive «sicurezza» vede prima i corsi che
    lo hanno nel titolo, non quelli che lo citano nel programma.
    """
    from core.ricerca_contenuti import parole

    t = (q or "").strip().lower()
    cod, tit = (codice or "").lower(), (titolo or "").lower()
    if not t:
        return 5
    if cod == t:
        return 0
    if cod.startswith(t):
        return 1
    if tit.startswith(t):
        return 2
    if t in tit:
        return 3
    testo = f"{cod} {tit}"
    if all(p.lower() in testo for p in parole(t)):
        return 4
    return 5


def _ore(valore) -> str:
    if valore is None or valore == "":
        return ""
    testo = ("%f" % valore).rstrip("0").rstrip(".")
    return f"{testo} h"


def _data(valore) -> str:
    return valore.strftime("%d/%m/%Y") if valore else ""


def _periodo(inizio, fine) -> str:
    if inizio and fine and inizio != fine:
        return f"dal {_data(inizio)} al {_data(fine)}"
    return _data(inizio or fine)


def _validita(mesi) -> str:
    if not mesi:
        return "una tantum, nessun rinnovo"
    return f"{mesi} mesi, poi va rinnovato"


def _nomi(oggetti) -> list[str]:
    return [str(o) for o in oggetti]


def _firma_modelli(*specs) -> tuple:
    """Numero di righe e ultima modifica di più modelli (``("app.Modello", "campo")``)."""
    from django.apps import apps

    parti = []
    for nome, campo in specs:
        modello = apps.get_model(nome)
        aggregati = {"n": Count("pk")}
        if campo:
            aggregati["u"] = Max(campo)
        dati = modello.objects.aggregate(**aggregati)
        ultimo = dati.get("u")
        parti.append((nome, dati["n"] or 0, ultimo.isoformat() if hasattr(ultimo, "isoformat") else str(ultimo or "")))
    return tuple(parti)


def _impronta(*querysets_e_campi) -> str:
    """Impronta del contenuto di cataloghi piccoli senza campo «ultima modifica»."""
    h = hashlib.sha1()
    for qs, campi in querysets_e_campi:
        for valori in qs.order_by("pk").values_list(*campi):
            h.update(repr(valori).encode("utf-8", "replace"))
    return h.hexdigest()


_BLOCCO = 500


def a_blocchi(qs, n: int = _BLOCCO):
    """Righe di ``qs`` (con i suoi prefetch e annotazioni) a blocchi di ``n``, nell'ordine di ``qs``.

    SQL Server accetta al massimo ~2100 parametri per query e ``prefetch_related`` mette in un
    solo ``IN`` gli id di tutte le righe: a blocchi la query resta sotto il limite."""
    pks = list(qs.values_list("pk", flat=True))
    for i in range(0, len(pks), n):
        parte = pks[i:i + n]
        righe = {o.pk: o for o in qs.filter(pk__in=parte)}
        for pk in parte:
            if pk in righe:
                yield righe[pk]


def _nomi_dipendenti(ids) -> dict[int, str]:
    """Nome e cognome dei responsabili (dato organizzativo). Anagrafica non leggibile = vuoto."""
    ids = {int(i) for i in ids if i}
    if not ids:
        return {}
    try:
        from core.legacy_models import AnagraficaDipendente

        return {d.pk: str(d) for d in AnagraficaDipendente.objects.filter(pk__in=ids)}
    except Exception:
        logger.warning("ricerca_fonti anagrafica: nomi dei responsabili non letti", exc_info=True)
        return {}


def _target_regola(r) -> str:
    parti = []
    if r.mansione_id:
        parti.append(f"mansione di rischio «{r.mansione}»")
    if r.competenza_id:
        parti.append(f"mansione lavorativa «{r.competenza}»")
    if r.ruolo_operativo_id:
        parti.append(f"ruolo «{r.ruolo_operativo}»")
    if r.area_id:
        parti.append(f"area «{r.area}»")
    return " + ".join(parti)


def _oggetto_regola(r) -> str:
    if r.corso_id:
        return f"corso {r.corso.codice} «{r.corso.titolo}»"
    if r.piano_id:
        return f"piano formativo {r.piano} (tutti i suoi corsi)"
    return ""


def _dettagli_regola(r) -> str:
    parti = ["obbligatorio" if r.is_mandatory else "consigliato"]
    if r.override_frequenza_mesi:
        parti.append(f"rinnovo ogni {r.override_frequenza_mesi} mesi")
    if r.data_inizio_validita:
        parti.append(f"valida dal {_data(r.data_inizio_validita)}")
    if r.data_fine_validita:
        parti.append(f"fino al {_data(r.data_fine_validita)}")
    if (r.note or "").strip():
        parti.append(r.note.strip())
    return ", ".join(parti)


def _regole_attive():
    """Regole di obbligatorietà di catalogo: attive e mai quelle per singolo dipendente."""
    from .models_formazione import TrainingRequirementRule

    return (TrainingRequirementRule.objects.filter(is_active=True, legacy_anagrafica_id__isnull=True)
            .select_related("corso", "piano", "mansione", "competenza", "ruolo_operativo", "area"))


# ═══════════════════════════════════════════════════════════════════════════
# Formazione
# ═══════════════════════════════════════════════════════════════════════════

def _q_piani_prova() -> Q:
    filtro = Q()
    for nome in _PIANI_PROVA:
        filtro |= Q(piano__nome__iexact=nome)
    return filtro


def corsi_indicizzati():
    """Corsi del catalogo: attivi, non archiviati, non dei piani di prova."""
    from .models_formazione import TrainingCourse

    return TrainingCourse.objects.filter(is_active=True).exclude(stato="ARCHIVIATO").exclude(_q_piani_prova())


class FonteCorsi(Fonte):
    chiave = "corso"
    tipo = "corso"
    etichetta = "Corso di formazione"
    limite = 6

    def puo_vedere(self, request) -> bool:
        return _vede_formazione(request)

    def firma(self) -> tuple:
        return _firma_modelli(
            ("anagrafica.TrainingCourse", "updated_at"),
            ("anagrafica.TrainingSession", "updated_at"),
            ("anagrafica.TrainingCourseArgomento", ""),
            ("anagrafica.TrainingRequirementRule", "created_at"),
            ("anagrafica.TrainingCourseDependency", ""),
            ("anagrafica.TrainingCompletionRule", ""),
        )

    def cerca(self, request, q: str) -> list[dict]:
        campi = ("codice", "titolo", "descrizione", "programma__argomento", "tipo__nome", "categoria__nome",
                 "piano__nome", "riferimento_fonte", "qualifica__nome")
        # Prima chi ha le parole nel codice o nel titolo (la ricerca precisa), poi chi le ha solo
        # negli altri campi; dentro, l'ordine di :func:`pertinenza` e il titolo.
        forti = list(corsi_indicizzati().filter(q_parole(q, ("codice", "titolo")))
                     .values_list("pk", "codice", "titolo")[:200])
        candidati = {pk: (cod, tit) for pk, cod, tit in forti}
        if len(candidati) < self.limite:
            for pk, cod, tit in (corsi_indicizzati().filter(q_parole(q, campi)).exclude(pk__in=list(candidati))
                                 .values_list("pk", "codice", "titolo").distinct().order_by("titolo")[:self.limite]):
                candidati.setdefault(pk, (cod, tit))
        scelti = sorted(candidati, key=lambda pk: (pertinenza(q, *candidati[pk]), (candidati[pk][1] or "").lower(),
                                                   pk))[: self.limite]
        per_pk = corsi_indicizzati().filter(pk__in=scelti).select_related("tipo", "piano").in_bulk()
        righe = []
        for c in (per_pk[pk] for pk in scelti if pk in per_pk):
            righe.append({
                "label": f"{c.codice} · {c.titolo}",
                "sub": " · ".join(x for x in (
                    c.tipo.nome if c.tipo_id else "", c.piano.nome if c.piano_id else "",
                    _ore(c.durata_ore_teorica), _validita(c.validita_mesi),
                    "" if c.stato == "ATTIVO" else c.get_stato_display(),
                ) if x),
                "preview": (c.descrizione or "")[:160],
                "url": reverse("anagrafica:formazione_corso_detail", args=[c.pk]),
            })
        return righe

    def brani(self):
        from .models_formazione import (
            TrainingCompletionRule,
            TrainingCourseArgomento,
            TrainingCourseDependency,
            TrainingCourseModule,
            TrainingSession,
        )

        corsi = a_blocchi(
            corsi_indicizzati()
            .select_related("piano", "tipo", "categoria", "qualifica", "ente_formativo")
            .prefetch_related(
                Prefetch("programma", queryset=TrainingCourseArgomento.objects.order_by("ordine", "id")),
                Prefetch("prerequisiti", queryset=TrainingCourseDependency.objects.select_related("prerequisito")),
                Prefetch("sblocca_corsi", queryset=TrainingCourseDependency.objects.select_related("corso_principale")),
                Prefetch("moduli", queryset=TrainingCourseModule.objects.select_related("corso_modulo")),
                Prefetch("usato_come_modulo", queryset=TrainingCourseModule.objects.select_related("corso_padre")),
                "categoria__fattori_rischio",
                "competenze_qualificate",
                "competenze_mansione__mansione",
            )
            .order_by("titolo")
        )
        # Niente liste di id nelle query (SQL Server: massimo 2100 parametri): sottoquery o filtro in Python.
        visibili = corsi_indicizzati().values("pk")
        regole_corso: dict[int, list] = {}
        regole_piano: dict[int, list] = {}
        for r in _regole_attive().filter(Q(corso__isnull=False) | Q(piano__isnull=False)):
            if r.corso_id:
                regole_corso.setdefault(r.corso_id, []).append(r)
            elif r.piano_id:
                regole_piano.setdefault(r.piano_id, []).append(r)
        superamento = {r.corso_id: r for r in TrainingCompletionRule.objects.filter(corso__in=visibili, is_active=True)}
        edizioni: dict[int, list] = {}
        n_edizioni: dict[int, int] = {}
        for s in (TrainingSession.objects.filter(corso__in=visibili)
                  .annotate(n_iscritti=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True))
                  .order_by("-data_inizio", "-id")):
            n_edizioni[s.corso_id] = n_edizioni.get(s.corso_id, 0) + 1
            if len(edizioni.setdefault(s.corso_id, [])) < _MAX_EDIZIONI_NEL_CORSO:
                edizioni[s.corso_id].append(s)

        for c in corsi:
            righe = [
                riga("Codice", c.codice),
                riga("Titolo", c.titolo),
                riga("Stato", c.get_stato_display()),
                riga("Versione", c.versione),
                riga("Piano formativo", f"{c.piano} ({c.piano.get_categoria_display()})" if c.piano_id else ""),
                riga("Tipo di corso", c.tipo.nome if c.tipo_id else ""),
                riga("Categoria", str(c.categoria) if c.categoria_id else ""),
                riga("Fattori di rischio della categoria",
                     _nomi(c.categoria.fattori_rischio.all()) if c.categoria_id else ""),
                riga("Descrizione", c.descrizione),
                riga("Durata teorica", _ore(c.durata_ore_teorica)),
                riga("Validità", _validita(c.validita_mesi)),
                riga("Obbligatorio", c.obbligatorio),
                riga("Formazione obbligatoria CCNL (fuori dal monte ore 24h/3 anni)", c.obbligatoria_ccnl),
                riga("Modalità", "e-learning (slide + quiz, in autonomia)" if c.is_elearning else "in aula / sessioni"),
                riga("E-learning in self-service (visibile a tutti)", c.elearning_self_service if c.is_elearning else None),
                riga("Soglia di superamento della verifica finale", f"{c.quiz_punteggio_minimo}%"),
                riga("Ente formativo", c.ente_formativo.nome if c.ente_formativo_id else ""),
                riga("Origine dell'obbligo", c.get_fonte_obbligo_display() if c.fonte_obbligo else ""),
                riga("Normativa / riferimento", " ".join(x for x in (c.riferimento_fonte, c.articolo_fonte) if x)),
                riga("Qualifica collegata", f"{c.qualifica} ({c.get_qualifica_effetto_display()})" if c.qualifica_id else ""),
                riga("Costo unitario", f"{c.costo_unitario} €" if c.costo_unitario is not None else ""),
                riga("Nel riepilogo «Formazione del giorno» per l'amministrazione", c.riepilogo_amministrazione),
                riga("Note", c.note),
            ]
            regola = superamento.get(c.pk)
            if regola:
                righe.append(riga("Regola di superamento", ", ".join(x for x in (
                    f"presenza minima {regola.presenza_minima_percentuale}%",
                    f"ore minime {regola.ore_minime_percentuale}%",
                    "esame finale" if regola.richiede_esame_finale else "",
                    "firma di presenza" if regola.richiede_firma_presenza else "",
                    "attestato" if regola.richiede_attestato else "",
                    "validazione HR" if regola.richiede_validazione_hr else "",
                    f"valutazione di efficacia dopo {regola.valutazione_efficacia_mesi} mesi"
                    if regola.valutazione_efficacia_mesi else "",
                ) if x)))
            programma = list(c.programma.all())
            if programma:
                righe.append("Programma:")
                for a in programma:
                    extra = ", ".join(x for x in (_ore(a.ore_previste), a.riferimento) if x)
                    righe.append(f"- {a.argomento}" + (f" ({extra})" if extra else ""))
            righe.append(riga("Moduli (sotto-corsi)", [
                f"{m.corso_modulo.codice} {m.corso_modulo.titolo}" + ("" if m.obbligatorio else " (facoltativo)")
                for m in c.moduli.all()]))
            righe.append(riga("È modulo dei corsi", [f"{m.corso_padre.codice} {m.corso_padre.titolo}"
                                                     for m in c.usato_come_modulo.all()]))
            righe.append(riga("Prerequisiti", [
                f"{d.prerequisito.codice} {d.prerequisito.titolo}" + ("" if d.obbligatorio else " (consigliato)")
                for d in c.prerequisiti.all()]))
            righe.append(riga("È prerequisito di", [f"{d.corso_principale.codice} {d.corso_principale.titolo}"
                                                    for d in c.sblocca_corsi.all()]))
            regole = regole_corso.get(c.pk, []) + regole_piano.get(c.piano_id, [])
            if regole:
                righe.append("Per chi è richiesto:")
                for r in regole:
                    origine = "" if r.corso_id else " (regola del piano)"
                    righe.append(f"- {_target_regola(r) or 'tutti'}: {_dettagli_regola(r)}{origine}")
            righe.append(riga("Corso qualificante per le mansioni", _nomi(c.competenze_qualificate.all())))
            righe.append(riga("Requisito delle competenze", [
                f"{v.nome} (mansione {v.mansione})" if v.mansione_id else v.nome
                for v in c.competenze_mansione.all() if v.attiva]))
            ed = edizioni.get(c.pk, [])
            if ed:
                totale = n_edizioni.get(c.pk, 0)
                titolo = "Edizioni" if totale <= len(ed) else f"Ultime {len(ed)} edizioni di {totale} (le altre nella scheda)"
                righe.append(f"{titolo}:")
                for s in ed:
                    righe.append("- " + " · ".join(x for x in (
                        s.codice_sessione, _periodo(s.data_inizio, s.data_fine), s.get_modalita_display(),
                        s.sede, s.get_stato_display(), f"{s.n_iscritti} iscritti",
                    ) if x))
            else:
                righe.append("Edizioni: nessuna registrata")
            yield Brano(
                chiave=f"{self.prefisso}{c.pk}",
                titolo=f"Corso {c.codice} · {c.titolo}",
                url=reverse("anagrafica:formazione_corso_detail", args=[c.pk]),
                righe=righe,
                contesto="Formazione · corso",
            )


def edizioni_indicizzate():
    from .models_formazione import TrainingSession

    return TrainingSession.objects.exclude(
        Q(corso__piano__nome__iexact=_PIANI_PROVA[0]) | Q(corso__piano__nome__iexact=_PIANI_PROVA[1])
        | Q(corso__piano__nome__iexact=_PIANI_PROVA[2]))


class FonteEdizioni(Fonte):
    chiave = "edizione"
    tipo = "corso"
    etichetta = "Edizione di un corso"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_edizioni(request)

    def firma(self) -> tuple:
        return _firma_modelli(
            ("anagrafica.TrainingSession", "updated_at"),
            ("anagrafica.TrainingLesson", ""),
            ("anagrafica.TrainingSessionArgomento", ""),
            ("anagrafica.TrainingEnrollment", "updated_at"),
        )

    def cerca(self, request, q: str) -> list[dict]:
        campi = ("codice_sessione", "edizione", "corso__titolo", "corso__codice", "sede",
                 "docente_nome", "docente__nome", "docente_ente__nome")
        # Le più recenti fra tutte quelle trovate (prima prendeva 50 a caso e ordinava solo quelle);
        # il codice dell'edizione scritto per intero va comunque in cima.
        trovate = list(edizioni_indicizzate().filter(q_parole(q, campi))
                       .values_list("pk", "codice_sessione", "data_inizio").distinct()
                       .order_by("-data_inizio", "-pk")[:200])
        t = (q or "").strip().lower()
        trovate.sort(key=lambda x: (0 if (x[1] or "").lower() == t else 1 if (x[1] or "").lower().startswith(t) else 2))
        scelte = [pk for pk, _c, _d in trovate[: self.limite]]
        per_pk = edizioni_indicizzate().filter(pk__in=scelte).select_related("corso").in_bulk()
        righe = []
        for s in (per_pk[pk] for pk in scelte if pk in per_pk):
            righe.append({
                "label": f"{s.codice_sessione} · {s.corso.titolo}",
                "sub": " · ".join(x for x in (_periodo(s.data_inizio, s.data_fine), s.sede,
                                               s.get_modalita_display(), s.stato_effettivo_display) if x),
                "url": reverse("anagrafica:formazione_sessione_detail", args=[s.pk]),
            })
        return righe

    def brani(self):
        from .models_formazione import TrainingLesson, TrainingSessionArgomento

        qs = (edizioni_indicizzate()
              .select_related("corso", "corso__ente_formativo", "docente", "docente__azienda", "docente_ente", "sala")
              .prefetch_related(
                  Prefetch("programma", queryset=TrainingSessionArgomento.objects.order_by("ordine", "id")),
                  Prefetch("lezioni", queryset=TrainingLesson.objects.order_by("data", "ora_inizio", "numero")),
              )
              .annotate(n_iscritti=Count("iscrizioni", filter=~Q(iscrizioni__stato="RITIRATO"), distinct=True))
              .order_by("-data_inizio", "-id"))
        for s in a_blocchi(qs):
            ente = ""
            if s.docente_id:
                ente = s.docente.ente
            righe = [
                riga("Corso", f"{s.corso.codice} · {s.corso.titolo}"),
                riga("Codice edizione", s.codice_sessione),
                riga("Edizione / gruppo", s.edizione),
                riga("Stato", s.get_stato_display()),
                riga("Modalità", s.get_modalita_display()),
                riga("Date", _periodo(s.data_inizio, s.data_fine)),
                riga("Sede", s.sede),
                riga("Sala", str(s.sala) if s.sala_id else ""),
                riga("Docente / erogato da", s.erogatore_display),
                riga("Ente del docente", ente),
                riga("Iscritti", s.n_iscritti),
                riga("Chiusa il", _data(timezone.localtime(s.chiusa_il)) if s.chiusa_il else ""),
                riga("Registro (MOD.040) approvato il", _data(timezone.localtime(s.approvata_il)) if s.approvata_il else ""),
                riga("Verifica assenza NC a 6 mesi", s.get_verifica_nc_esito_display() if s.verifica_nc_esito else ""),
            ]
            programma = list(s.programma.all())
            if programma:
                righe.append("Programma dell'edizione:")
                for a in programma:
                    extra = ", ".join(x for x in (_ore(a.ore_previste), a.riferimento,
                                                  "aggiunto rispetto al corso" if a.aggiunto else "") if x)
                    righe.append(f"- {a.argomento}" + (f" ({extra})" if extra else ""))
            lezioni = list(s.lezioni.all())
            if lezioni:
                righe.append(f"Calendario ({len(lezioni)} lezioni):")
                for lz in lezioni:
                    righe.append("- " + " · ".join(x for x in (
                        _data(lz.data), f"{lz.ora_inizio:%H:%M}-{lz.ora_fine:%H:%M}", lz.argomento) if x))
            yield Brano(
                chiave=f"{self.prefisso}{s.pk}",
                titolo=f"Edizione {s.codice_sessione} · {s.corso.titolo}",
                url=reverse("anagrafica:formazione_sessione_detail", args=[s.pk]),
                righe=righe,
                contesto="Formazione · edizione del corso",
            )


# ═══════════════════════════════════════════════════════════════════════════
# Mansioni
# ═══════════════════════════════════════════════════════════════════════════

def _persone_per_nome_mansione() -> dict[str, int]:
    """Persone per testo «mansione» dell'anagrafica: stesso conteggio della pagina Mansioni."""
    try:
        from core.legacy_models import AnagraficaDipendente

        return {
            (r["mansione"] or "").casefold(): r["n"]
            for r in AnagraficaDipendente.objects.exclude(mansione__isnull=True).exclude(mansione="")
            .values("mansione").annotate(n=Count("id"))
        }
    except Exception:
        logger.warning("ricerca_fonti anagrafica: persone per mansione non lette", exc_info=True)
        return {}


class FonteMansioniRischio(Fonte):
    chiave = "mansione"
    tipo = "mansione"
    etichetta = "Mansione di rischio"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_mansioni_rischio(request)

    def firma(self) -> tuple:
        from .models import Mansione

        return (_impronta((Mansione.objects.all(), ("nome", "nomi_precedenti", "categoria", "descrizione",
                                                      "livello_rischio", "dvr_revisione", "dvr_data", "is_active"))),
                _firma_modelli(("anagrafica.EsposizioneRischio", "created_at"),
                               ("anagrafica.TrainingRequirementRule", "created_at")))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Mansione

        righe = []
        for m in (Mansione.objects.filter(q_parole(q, ("nome", "nomi_precedenti", "descrizione", "dvr_revisione")))
                  .order_by("-is_active", "nome")[: self.limite]):
            righe.append({
                "label": m.nome,
                "sub": " · ".join(x for x in (
                    "Mansione di rischio", m.get_categoria_display() if m.categoria else "",
                    f"rischio {m.get_livello_rischio_display()}" if m.livello_rischio else "",
                    "" if m.is_active else "non attiva") if x),
                "preview": (m.descrizione or "")[:160],
                "url": reverse("anagrafica:mansione_requisiti", args=[m.pk]),
            })
        return righe

    def brani(self):
        from .models import Mansione
        from .models_rischi import EsposizioneRischio

        persone = _persone_per_nome_mansione()
        esposizioni: dict[int, list] = {}
        for e in (EsposizioneRischio.objects.filter(is_active=True, mansione__isnull=False,
                                                     legacy_anagrafica_id__isnull=True).select_related("fattore")):
            esposizioni.setdefault(e.mansione_id, []).append(e)
        regole: dict[int, list] = {}
        for r in _regole_attive().filter(mansione__isnull=False):
            regole.setdefault(r.mansione_id, []).append(r)
        for m in a_blocchi(Mansione.objects.prefetch_related("dpi_richiesti", "visite_richieste",
                                                             "abilitazioni_richieste", "mansioni_lavorative_skm")
                           .order_by("nome")):
            righe = [
                riga("Mansione di rischio", m.nome),
                riga("Nomi precedenti", [x.strip() for x in (m.nomi_precedenti or "").splitlines() if x.strip()]),
                riga("Categoria", m.get_categoria_display() if m.categoria else ""),
                riga("Attiva", m.is_active),
                riga("Descrizione", m.descrizione),
                riga("Livello di rischio (Accordo Stato-Regioni)", m.get_livello_rischio_display() if m.livello_rischio else ""),
                riga("Ore di formazione generale + specifica lavoratori", m.ore_formazione_generale),
                riga("Aggiornamento formazione lavoratori", f"ogni {Mansione.RINNOVO_FORMAZIONE_MESI} mesi"
                     if m.livello_rischio else ""),
                riga("Revisione DVR", " del ".join(x for x in (m.dvr_revisione, _data(m.dvr_data)) if x)),
            ]
            fattori = esposizioni.get(m.pk, [])
            if fattori:
                righe.append("Fattori di rischio:")
                for e in fattori:
                    f = e.fattore
                    extra = ", ".join(x for x in (
                        f.descrizione,
                        f"formazione ogni {f.periodicita_formazione_mesi} mesi" if f.periodicita_formazione_mesi else "",
                        "richiede visita medica" if f.richiede_visita_medica else "",
                        "richiede DPI" if f.richiede_dpi else "",
                        e.note) if x)
                    righe.append(f"- {f}" + (f": {extra}" if extra else ""))
            righe.append(riga("DPI richiesti", _nomi(m.dpi_richiesti.all())))
            righe.append(riga("Protocollo sanitario (tipi di visita dovuti)", _nomi(m.visite_richieste.all())))
            righe.append(riga("Abilitazioni richieste", _nomi(m.abilitazioni_richieste.all())))
            righe.append(riga("Mansioni lavorative che la comportano", _nomi(m.mansioni_lavorative_skm.all())))
            corsi = regole.get(m.pk, [])
            if corsi:
                righe.append("Formazione richiesta:")
                for r in corsi:
                    righe.append(f"- {_oggetto_regola(r)}: {_dettagli_regola(r)}")
            righe.append(riga("Persone con questa mansione", persone.get(m.nome.casefold(), 0)))
            yield Brano(
                chiave=f"{self.prefisso}{m.pk}",
                titolo=f"Mansione di rischio {m.nome}",
                url=reverse("anagrafica:mansione_requisiti", args=[m.pk]),
                righe=righe,
                contesto="Anagrafica · mansione di rischio",
            )


def mansioni_lavorative():
    from .models_skillmatrix import CompetenzaSkm
    from .services.mansionario_struttura import TIPI_MANSIONE

    return CompetenzaSkm.objects.filter(tipo__in=TIPI_MANSIONE, attiva=True)


class FonteMansioniLavorative(Fonte):
    chiave = "mansionelav"
    tipo = "mansione"
    etichetta = "Mansione (Mansionario)"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_mansionario(request)

    def firma(self) -> tuple:
        return _firma_modelli(
            ("anagrafica.CompetenzaSkm", "updated_at"),
            ("anagrafica.VoceMacchinaCatalogo", ""),
            ("anagrafica.AbilitazioneMacchina", "updated_at"),
            ("anagrafica.TrainingRequirementRule", "created_at"),
        )

    def cerca(self, request, q: str) -> list[dict]:
        from .models_skillmatrix import CompetenzaSkm

        campi = ("display", "competenza_key", "alias_storici", "competenze__nome", "area__nome", "reparto__nome")
        # Parole nelle voci con una query a parte (core.ricerca_contenuti.q_parole), poi una query sola.
        righe = []
        for m in (mansioni_lavorative().filter(q_parole(q, campi, CompetenzaSkm))
                  .select_related("area", "reparto", "asset")
                  .order_by("display", "competenza_key")[: self.limite]):
            righe.append({
                "label": m.nome,
                "sub": " · ".join(x for x in ("Mansione", m.get_tipo_display(),
                                               m.area.nome if m.area_id else "", m.reparto_effettivo) if x),
                "url": reverse("anagrafica:mansionario_mansione", args=[m.pk]),
            })
        return righe

    def brani(self):
        from .models_skillmatrix import AbilitazioneMacchina, VoceMacchinaCatalogo

        in_lista = dict(AbilitazioneMacchina.objects.filter(in_lista=True, competenza__isnull=False)
                        .values("competenza_id").annotate(n=Count("legacy_anagrafica_id", distinct=True))
                        .values_list("competenza_id", "n"))
        regole: dict[int, list] = {}
        for r in _regole_attive().filter(competenza__isnull=False):
            regole.setdefault(r.competenza_id, []).append(r)
        qs = (mansioni_lavorative()
              .select_related("area__reparto", "area__centro_di_costo", "reparto", "asset", "processo_sgi",
                              "corso_qualificante", "tipo_qualifica", "deriva_da", "responsabilita_reparto",
                              "responsabilita_area")
              .prefetch_related("ruoli", "mansioni_rischio",
                                Prefetch("competenze", queryset=VoceMacchinaCatalogo.objects.filter(attiva=True)
                                         .select_related("corso", "qualifica", "processo_mpq").order_by("ordine", "pk")))
              .order_by("display", "competenza_key"))
        for m in a_blocchi(qs):
            righe = [
                riga("Mansione", m.nome),
                riga("Tipo", m.get_tipo_display()),
                riga("Responsabilità del reparto", str(m.responsabilita_reparto) if m.responsabilita_reparto_id else ""),
                riga("Responsabilità dell'area", str(m.responsabilita_area) if m.responsabilita_area_id else ""),
                riga("Area", m.area.nome if m.area_id else ""),
                riga("Reparto", m.reparto_effettivo),
                riga("Centro di costo", str(m.area.centro_di_costo) if m.area_id and m.area.centro_di_costo_id else ""),
                riga("Macchina", str(m.asset) if m.asset_id else ""),
                riga("Processo del Sistema di gestione", str(m.processo_sgi) if m.processo_sgi_id else ""),
                riga("Ruoli", [r.etichetta for r in m.ruoli.all()]),
                riga("Mansioni di rischio", _nomi(m.mansioni_rischio.all())),
                riga("Abilitazione con validità o scadenza", m.abilitazione_con_scadenza),
                riga("Corso qualificante (per superare «In formazione»)",
                     f"{m.corso_qualificante.codice} {m.corso_qualificante.titolo}" if m.corso_qualificante_id else ""),
                riga("Qualifica collegata", str(m.tipo_qualifica) if m.tipo_qualifica_id else ""),
                riga("Nata dalla divisione di", str(m.deriva_da) if m.deriva_da_id else ""),
                riga("Nomi storici", [x.strip() for x in (m.alias_storici or "").splitlines() if x.strip()]),
                riga("Note", m.note),
            ]
            competenze = list(m.competenze.all())
            if competenze:
                righe.append("Competenze (compiti valutati):")
                for v in competenze:
                    extra = ", ".join(x for x in (
                        v.descrizione, f"livello minimo {v.get_livello_minimo_display()}",
                        "bloccante" if v.bloccante else "",
                        f"richiede il corso {v.corso.codice} {v.corso.titolo}" if v.corso_id else "",
                        f"richiede la qualifica {v.qualifica}" if v.qualifica_id else "",
                        f"richiede l'abilitazione MOD.128 {v.processo_mpq}" if v.processo_mpq_id else "",
                    ) if x)
                    righe.append(f"- {v.nome}" + (f": {extra}" if extra else ""))
            corsi = regole.get(m.pk, [])
            if corsi:
                righe.append("Formazione richiesta:")
                for r in corsi:
                    righe.append(f"- {_oggetto_regola(r)}: {_dettagli_regola(r)}")
            righe.append(riga("Persone in lista", in_lista.get(m.pk, 0)))
            yield Brano(
                chiave=f"{self.prefisso}{m.pk}",
                titolo=f"Mansione {m.nome}",
                url=reverse("anagrafica:mansionario_mansione", args=[m.pk]),
                righe=righe,
                contesto="Anagrafica · Mansionario",
            )


# ═══════════════════════════════════════════════════════════════════════════
# Organizzazione: reparti, aree, ruoli, centri di costo
# ═══════════════════════════════════════════════════════════════════════════

def _persone_per_area() -> dict[int, int]:
    try:
        from .views_centri_costo import persone_per_area

        return dict(persone_per_area())
    except Exception:
        logger.warning("ricerca_fonti anagrafica: persone per area non calcolate", exc_info=True)
        return {}


def _url_struttura(tipo: str, pk: int | None) -> str:
    base = reverse("anagrafica:struttura_org")
    return f"{base}#scheda-{tipo}-{pk}" if pk else base


class FonteReparti(Fonte):
    chiave = "reparto"
    tipo = "organizzazione"
    etichetta = "Reparto"
    limite = 4

    def puo_vedere(self, request) -> bool:
        return _vede_struttura(request)

    def firma(self) -> tuple:
        from .models import AreaAziendale, Reparto

        return (_impronta(
            (Reparto.objects.all(), ("nome", "descrizione", "caporeparto_legacy_id", "ruolo_responsabile_id", "is_active")),
            (AreaAziendale.objects.all(), ("nome", "reparto_id", "centro_di_costo_id", "is_active")),
        ), _firma_modelli(("anagrafica.CompetenzaSkm", "updated_at")))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Reparto

        ids = list(Reparto.objects.filter(q_parole(q, ("nome", "descrizione", "aree_aziendali__nome")))
                   .values_list("pk", flat=True).distinct()[:30])
        righe = []
        for r in Reparto.objects.filter(pk__in=ids).order_by("-is_active", "nome")[: self.limite]:
            righe.append({
                "label": r.nome,
                "sub": " · ".join(x for x in ("Reparto", (r.descrizione or "")[:80], "" if r.is_active else "non attivo") if x),
                "url": _url_struttura("reparto", r.pk),
            })
        return righe

    def brani(self):
        from .models import Reparto

        persone_area = _persone_per_area()
        reparti = list(a_blocchi(Reparto.objects.select_related("ruolo_responsabile")
                       .prefetch_related("responsabili", "aree_aziendali__centro_di_costo",
                                         "aree_aziendali__ruoli_reparto", "mansioni_skm")
                       .order_by("nome")))
        nomi = _nomi_dipendenti(r.caporeparto_legacy_id for r in reparti)
        for r in reparti:
            aree = list(r.aree_aziendali.all())
            ruoli = sorted({x.etichetta for a in aree for x in a.ruoli_reparto.all()}, key=str.casefold)
            righe = [
                riga("Reparto", r.nome),
                riga("Attivo", r.is_active),
                riga("Descrizione", r.descrizione),
                riga("Caporeparto", nomi.get(r.caporeparto_legacy_id, "")),
                riga("Altri responsabili", _nomi(r.responsabili.all())),
                riga("Ruolo responsabile", r.ruolo_responsabile.etichetta if r.ruolo_responsabile_id else ""),
                riga("Aree", [f"{a.nome}" + (f" (centro di costo {a.centro_di_costo})" if a.centro_di_costo_id else "")
                              for a in aree]),
                riga("Ruoli presenti", ruoli),
                riga("Mansioni", sorted((m.nome for m in r.mansioni_skm.all() if m.attiva), key=str.casefold)),
                riga("Persone in forza", sum(persone_area.get(a.pk, 0) for a in aree)),
            ]
            yield Brano(
                chiave=f"{self.prefisso}{r.pk}",
                titolo=f"Reparto {r.nome}",
                url=_url_struttura("reparto", r.pk),
                righe=righe,
                contesto="Organizzazione · reparto",
            )


class FonteAree(Fonte):
    """Le aree non hanno una pagina propria: il link apre la scheda del loro reparto."""

    chiave = "area"
    tipo = "organizzazione"
    etichetta = "Area aziendale"
    limite = 4

    def puo_vedere(self, request) -> bool:
        return _vede_struttura(request)

    def firma(self) -> tuple:
        from .models import AreaAziendale

        return (_impronta((AreaAziendale.objects.all(), (
            "nome", "descrizione", "reparto_id", "responsabile_legacy_id", "ruolo_responsabile_id",
            "centro_di_costo_id", "is_active"))),
            _firma_modelli(("anagrafica.CompetenzaSkm", "updated_at"),
                           ("anagrafica.TrainingRequirementRule", "created_at"),
                           ("anagrafica.EsposizioneRischio", "created_at")))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import AreaAziendale

        righe = []
        for a in (AreaAziendale.objects.filter(q_parole(q, ("nome", "descrizione", "reparto__nome")))
                  .select_related("reparto").order_by("-is_active", "nome")[: self.limite]):
            righe.append({
                "label": a.nome,
                "sub": " · ".join(x for x in ("Area", f"reparto {a.reparto}" if a.reparto_id else "",
                                               "" if a.is_active else "non attiva") if x),
                "url": _url_struttura("reparto", a.reparto_id),
            })
        return righe

    def brani(self):
        from .models import AreaAziendale
        from .models_rischi import EsposizioneRischio

        persone_area = _persone_per_area()
        regole: dict[int, list] = {}
        for r in _regole_attive().filter(area__isnull=False):
            regole.setdefault(r.area_id, []).append(r)
        esposizioni: dict[int, list] = {}
        for e in EsposizioneRischio.objects.filter(is_active=True, area__isnull=False,
                                                   legacy_anagrafica_id__isnull=True).select_related("fattore"):
            esposizioni.setdefault(e.area_id, []).append(str(e.fattore))
        aree = list(a_blocchi(AreaAziendale.objects.select_related("reparto", "centro_di_costo", "ruolo_responsabile")
                    .prefetch_related("responsabili", "ruoli_reparto", "mansioni_skm").order_by("nome")))
        nomi = _nomi_dipendenti(a.responsabile_legacy_id for a in aree)
        for a in aree:
            righe = [
                riga("Area", a.nome),
                riga("Attiva", a.is_active),
                riga("Descrizione", a.descrizione),
                riga("Reparto", str(a.reparto) if a.reparto_id else ""),
                riga("Centro di costo", str(a.centro_di_costo) if a.centro_di_costo_id else ""),
                riga("Responsabile", nomi.get(a.responsabile_legacy_id, "")),
                riga("Altri responsabili", _nomi(a.responsabili.all())),
                riga("Ruolo responsabile", a.ruolo_responsabile.etichetta if a.ruolo_responsabile_id
                     else ("quello del reparto" if a.reparto_id else "")),
                riga("Ruoli del reparto", sorted((r.etichetta for r in a.ruoli_reparto.all()), key=str.casefold)),
                riga("Mansioni", sorted((m.nome for m in a.mansioni_skm.all() if m.attiva), key=str.casefold)),
                riga("Fattori di rischio dell'area", esposizioni.get(a.pk, [])),
            ]
            corsi = regole.get(a.pk, [])
            if corsi:
                righe.append("Formazione richiesta a chi lavora nell'area:")
                for r in corsi:
                    righe.append(f"- {_oggetto_regola(r)}: {_dettagli_regola(r)}")
            righe.append(riga("Persone in forza", persone_area.get(a.pk, 0)))
            yield Brano(
                chiave=f"{self.prefisso}{a.pk}",
                titolo=f"Area {a.nome}",
                url=_url_struttura("reparto", a.reparto_id),
                righe=righe,
                contesto="Organizzazione · area aziendale",
            )


def _persone_per_ruolo() -> dict[int, int]:
    from .models import DipendenteRuoloOperativo

    oggi = timezone.localdate()
    try:
        return dict(DipendenteRuoloOperativo.objects
                    .filter(Q(data_fine__isnull=True) | Q(data_fine__gte=oggi))
                    .filter(Q(data_inizio__isnull=True) | Q(data_inizio__lte=oggi))
                    .values("ruolo_id").annotate(n=Count("legacy_anagrafica_id", distinct=True))
                    .values_list("ruolo_id", "n"))
    except Exception:
        logger.warning("ricerca_fonti anagrafica: persone per ruolo non calcolate", exc_info=True)
        return {}


class FonteRuoli(Fonte):
    chiave = "ruolo"
    tipo = "organizzazione"
    etichetta = "Ruolo"
    limite = 4

    def puo_vedere(self, request) -> bool:
        return _vede_struttura(request)

    def firma(self) -> tuple:
        from .models import RuoloOperativo, RuoloQualifica

        return (_impronta(
            (RuoloOperativo.objects.all(), ("nome", "sigla", "classe", "ambito_id", "descrizione",
                                            "certificazione_competenza", "riporta_a_id", "nomi_precedenti", "is_active")),
            (RuoloQualifica.objects.all(), ("ruolo_id", "qualifica_id", "livello", "obbligatoria", "note")),
        ), _firma_modelli(("anagrafica.CompetenzaSkm", "updated_at"),
                          ("anagrafica.TrainingRequirementRule", "created_at"),
                          ("anagrafica.DipendenteRuoloOperativo", "")))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import RuoloOperativo

        righe = []
        for r in (RuoloOperativo.objects.filter(q_parole(q, ("nome", "sigla", "descrizione", "nomi_precedenti",
                                                             "certificazione_competenza")))
                  .select_related("ambito").order_by("-is_active", "nome")[: self.limite]):
            righe.append({
                "label": r.etichetta,
                "sub": " · ".join(x for x in ("Ruolo", r.ambito_label, r.get_classe_display() if r.classe else "",
                                               "" if r.is_active else "non attivo") if x),
                "preview": (r.descrizione or "")[:160],
                "url": _url_struttura("ruolo", r.pk),
            })
        return righe

    def brani(self):
        from .models import RuoloOperativo, RuoloQualifica

        persone = _persone_per_ruolo()
        regole: dict[int, list] = {}
        for r in _regole_attive().filter(ruolo_operativo__isnull=False):
            regole.setdefault(r.ruolo_operativo_id, []).append(r)
        qs = (RuoloOperativo.objects.select_related("ambito", "riporta_a")
              .prefetch_related(
                  "riporti", "mansioni_skm", "reparti_responsabilita", "aree_responsabilita", "aree_reparto",
                  Prefetch("qualifiche_richieste", queryset=RuoloQualifica.objects.select_related("qualifica")))
              .order_by("nome"))
        for r in a_blocchi(qs):
            righe = [
                riga("Ruolo", r.nome),
                riga("Sigla", r.sigla),
                riga("Attivo", r.is_active),
                riga("Ambito (organigramma)", r.ambito_label),
                riga("Diretto / indiretto", r.get_classe_display() if r.classe else ""),
                riga("Descrizione", r.descrizione),
                riga("Certificazione di competenza", r.certificazione_competenza),
                riga("Riporta a", r.riporta_a.etichetta if r.riporta_a_id else ""),
                riga("Ruoli che gli riportano", sorted((x.etichetta for x in r.riporti.all()), key=str.casefold)),
                riga("Nomi precedenti / ruoli accorpati",
                     [x.strip() for x in (r.nomi_precedenti or "").splitlines() if x.strip()]),
                riga("Responsabile dei reparti", _nomi(r.reparti_responsabilita.all())),
                riga("Responsabile delle aree", _nomi(r.aree_responsabilita.all())),
                riga("Presente nelle aree", _nomi(r.aree_reparto.all())),
                riga("Mansioni", sorted((m.nome for m in r.mansioni_skm.all() if m.attiva), key=str.casefold)),
            ]
            qualifiche = list(r.qualifiche_richieste.all())
            if qualifiche:
                righe.append("Qualifiche richieste:")
                for rq in qualifiche:
                    extra = ", ".join(x for x in ("obbligatoria" if rq.obbligatoria else "preferenziale",
                                                  f"livello {rq.livello}" if rq.livello else "", rq.note) if x)
                    righe.append(f"- {rq.qualifica} ({extra})")
            corsi = regole.get(r.pk, [])
            if corsi:
                righe.append("Formazione richiesta:")
                for x in corsi:
                    righe.append(f"- {_oggetto_regola(x)}: {_dettagli_regola(x)}")
            righe.append(riga("Persone con questo ruolo", persone.get(r.pk, 0)))
            yield Brano(
                chiave=f"{self.prefisso}{r.pk}",
                titolo=f"Ruolo {r.etichetta}",
                url=_url_struttura("ruolo", r.pk),
                righe=righe,
                contesto="Organizzazione · ruolo",
            )


class FonteCentriCosto(Fonte):
    chiave = "cdc"
    tipo = "organizzazione"
    etichetta = "Centro di costo"
    limite = 3

    def puo_vedere(self, request) -> bool:
        return _vede_centri_costo(request)

    def firma(self) -> tuple:
        from .models import AreaAziendale, CentroDiCosto

        return (_impronta((CentroDiCosto.objects.all(), ("nome", "descrizione", "is_active")),
                          (AreaAziendale.objects.all(), ("nome", "reparto_id", "centro_di_costo_id"))),)

    @staticmethod
    def _url(pk: int) -> str:
        return f"{reverse('anagrafica:centri_costo')}?centro={pk}"

    def cerca(self, request, q: str) -> list[dict]:
        from .models import CentroDiCosto

        ids = list(CentroDiCosto.objects.filter(q_parole(q, ("nome", "descrizione", "aree__nome")))
                   .values_list("pk", flat=True).distinct()[:30])
        return [{
            "label": c.nome,
            "sub": " · ".join(x for x in ("Centro di costo", (c.descrizione or "")[:80],
                                           "" if c.is_active else "non attivo") if x),
            "url": self._url(c.pk),
        } for c in CentroDiCosto.objects.filter(pk__in=ids).order_by("-is_active", "nome")[: self.limite]]

    def brani(self):
        from .models import CentroDiCosto

        persone_area = _persone_per_area()
        for c in a_blocchi(CentroDiCosto.objects.prefetch_related("aree__reparto").order_by("nome")):
            aree = list(c.aree.all())
            righe = [
                riga("Centro di costo", c.nome),
                riga("Attivo", c.is_active),
                riga("Descrizione", c.descrizione),
                riga("Reparti / aree", [a.nome + (f" (reparto {a.reparto})" if a.reparto_id else "") for a in aree]),
                riga("Persone in forza", sum(persone_area.get(a.pk, 0) for a in aree)),
            ]
            yield Brano(
                chiave=f"{self.prefisso}{c.pk}",
                titolo=f"Centro di costo {c.nome}",
                url=self._url(c.pk),
                righe=righe,
                contesto="Organizzazione · centro di costo",
            )


# ═══════════════════════════════════════════════════════════════════════════
# Qualifiche
# ═══════════════════════════════════════════════════════════════════════════

class FonteQualifiche(Fonte):
    chiave = "qualifica"
    tipo = "qualifica"
    etichetta = "Qualifica / abilitazione"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_qualifiche(request)

    def firma(self) -> tuple:
        from .models import RuoloQualifica, TipoQualifica

        return (_impronta(
            (TipoQualifica.objects.all(), ("nome", "categoria", "durata_mesi", "descrizione", "is_active",
                                           "mostra_in_presenti")),
            (RuoloQualifica.objects.all(), ("ruolo_id", "qualifica_id", "livello", "obbligatoria", "note")),
        ), _firma_modelli(("anagrafica.TrainingCourse", "updated_at"), ("anagrafica.CompetenzaSkm", "updated_at"),
                          ("anagrafica.VoceMacchinaCatalogo", "")))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import TipoQualifica

        righe = []
        for t in (TipoQualifica.objects.filter(q_parole(q, ("nome", "descrizione")))
                  .order_by("-is_active", "nome")[: self.limite]):
            righe.append({
                "label": t.nome,
                "sub": " · ".join(x for x in (t.get_categoria_display(),
                                               f"validità {t.durata_mesi} mesi" if t.durata_mesi else "senza scadenza",
                                               "" if t.is_active else "non attiva") if x),
                "preview": (t.descrizione or "")[:160],
                "url": reverse("anagrafica:tipo_qualifica_detail", args=[t.pk]),
            })
        return righe

    def brani(self):
        from .models import RuoloQualifica, TipoQualifica

        qs = (TipoQualifica.objects
              .prefetch_related(
                  Prefetch("ruoli_che_la_richiedono", queryset=RuoloQualifica.objects.select_related("ruolo")),
                  "mansioni_rischio", "categorie_asset", "corsi", "competenze_skm", "competenze_mansione__mansione")
              .order_by("nome"))
        for t in a_blocchi(qs):
            righe = [
                riga("Qualifica / abilitazione", t.nome),
                riga("Categoria", t.get_categoria_display()),
                riga("Attiva", t.is_active),
                riga("Validità", f"{t.durata_mesi} mesi, poi va rinnovata" if t.durata_mesi else "nessuna scadenza automatica"),
                riga("Descrizione", t.descrizione),
                riga("Bollino in «Presenti in azienda»", t.mostra_in_presenti),
            ]
            ruoli = list(t.ruoli_che_la_richiedono.all())
            if ruoli:
                righe.append("Ruoli che la richiedono:")
                for rq in ruoli:
                    extra = ", ".join(x for x in ("obbligatoria" if rq.obbligatoria else "preferenziale",
                                                  f"livello {rq.livello}" if rq.livello else "", rq.note) if x)
                    righe.append(f"- {rq.ruolo.etichetta} ({extra})")
            righe.append(riga("Mansioni di rischio che la richiedono", _nomi(t.mansioni_rischio.all())))
            righe.append(riga("Mezzi che si usano solo con questa abilitazione", _nomi(t.categorie_asset.all())))
            righe.append(riga("Corsi che la rilasciano o rinnovano", [
                f"{c.codice} {c.titolo} ({c.get_qualifica_effetto_display()})"
                for c in t.corsi.all() if c.is_active and c.stato != "ARCHIVIATO"]))
            righe.append(riga("Mansioni lavorative collegate", [m.nome for m in t.competenze_skm.all() if m.attiva]))
            righe.append(riga("Requisito delle competenze", [
                f"{v.nome} (mansione {v.mansione})" if v.mansione_id else v.nome
                for v in t.competenze_mansione.all() if v.attiva]))
            yield Brano(
                chiave=f"{self.prefisso}{t.pk}",
                titolo=f"Qualifica {t.nome}",
                url=reverse("anagrafica:tipo_qualifica_detail", args=[t.pk]),
                righe=righe,
                contesto="Formazione · qualifica / abilitazione",
            )


# ═══════════════════════════════════════════════════════════════════════════
# Fornitori
# ═══════════════════════════════════════════════════════════════════════════

class FonteFornitori(Fonte):
    chiave = "fornitore"
    tipo = "fornitore"
    etichetta = "Fornitore"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_fornitori(request)

    def firma(self) -> tuple:
        return _firma_modelli(
            ("anagrafica.Fornitore", "updated_at"),
            ("anagrafica.FornitoreDocumento", "uploaded_at"),
            ("anagrafica.FornitoreValutazione", "created_at"),
            ("anagrafica.FornitoreAsset", "created_at"),
            ("anagrafica.FornitoreOrdine", ""),
        )

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Fornitore

        campi = ("ragione_sociale", "piva", "citta", "email", "note", "ditte_guestportal__ditta_gp_nome")
        ids = list(Fornitore.objects.filter(q_parole(q, campi)).values_list("pk", flat=True).distinct()[:30])
        righe = []
        for f in Fornitore.objects.filter(pk__in=ids).order_by("-is_active", "ragione_sociale")[: self.limite]:
            righe.append({
                "label": f.ragione_sociale,
                "sub": " · ".join(x for x in (f.get_categoria_display() if f.categoria else "",
                                               f"P.IVA {f.piva}" if f.piva else "", f.citta,
                                               "" if f.is_active else "non attivo") if x),
                "url": reverse("fornitori:fornitore_detail", args=[f.pk]),
            })
        return righe

    def brani(self):
        from .models import Fornitore

        try:
            from fornitori.requisiti import stati_per_fornitori
        except Exception:
            stati_per_fornitori = None
        oggi = timezone.localdate()
        fornitori = list(a_blocchi(Fornitore.objects.prefetch_related("documenti", "valutazioni", "asset_assegnati",
                                                            "ditte_guestportal")
                         .annotate(n_ordini=Count("ordini", distinct=True))
                         .order_by("ragione_sociale")))
        stati = {}
        in_sede = [f.pk for f in fornitori if f.accede_in_sede]
        if stati_per_fornitori and in_sede:
            try:
                # A blocchi: SQL Server accetta al massimo 2100 parametri per query.
                for i in range(0, len(in_sede), 500):
                    stati.update(stati_per_fornitori(in_sede[i:i + 500], oggi))
            except Exception:
                logger.warning("ricerca_fonti anagrafica: requisiti fornitori non calcolati", exc_info=True)
        try:
            from fornitori.models import TecnicoFornitore

            tecnici = dict(TecnicoFornitore.objects.filter(attivo=True).values("fornitore_id")
                           .annotate(n=Count("pk")).values_list("fornitore_id", "n"))
        except Exception:
            tecnici = {}
        for f in fornitori:
            indirizzo = " ".join(x for x in (f.indirizzo, f.cap, f.citta, f"({f.provincia})" if f.provincia else "") if x)
            righe = [
                riga("Ragione sociale", f.ragione_sociale),
                riga("P.IVA", f.piva),
                riga("Categoria", f.get_categoria_display() if f.categoria else ""),
                riga("Attivo", f.is_active),
                riga("Lavora nei nostri locali (art. 26 D.Lgs. 81/2008)", f.accede_in_sede),
                riga("Indirizzo", indirizzo),
                riga("Telefono", f.telefono),
                riga("Email", f.email),
                riga("PEC", f.pec),
                riga("Sito web", f.website),
                riga("Note", f.note),
                riga("Nomi nel GuestPortal", [d.ditta_gp_nome for d in f.ditte_guestportal.all()]),
            ]
            stato = stati.get(f.pk)
            if stato is not None and f.accede_in_sede:
                righe.append(riga(f"Documenti di sicurezza (situazione al {_data(oggi)})", stato.etichetta))
                for v in stato.voci:
                    righe.append(f"- {v.descrizione}" + ("" if v.obbligatorio else " (consigliato)"))
            documenti = list(f.documenti.all())
            if documenti:
                righe.append("Documenti caricati:")
                for d in documenti:
                    righe.append("- " + " · ".join(x for x in (
                        d.get_tipo_display(), d.nome, f"scadenza {_data(d.data_scadenza)}" if d.data_scadenza else "",
                        d.note) if x))
            valutazioni = list(f.valutazioni.all())
            if valutazioni:
                media = round(sum(v.media for v in valutazioni) / len(valutazioni), 1)
                righe.append(f"Valutazioni ({len(valutazioni)}, media {media}/5):")
                for v in valutazioni:
                    righe.append("- " + " · ".join(x for x in (
                        _data(v.data), f"qualità {v.qualita}/5", f"puntualità {v.puntualita}/5",
                        f"comunicazione {v.comunicazione}/5", f"media {v.media}", v.note) if x))
            asset = [a for a in f.asset_assegnati.all() if a.data_fine is None or a.data_fine >= oggi]
            righe.append(riga("Asset collegati (manutenzione, assistenza, noleggio, fornitura)", len(asset)))
            righe.append(riga("Ordini registrati", f.n_ordini))
            righe.append(riga("Tecnici registrati", tecnici.get(f.pk, 0)))
            yield Brano(
                chiave=f"{self.prefisso}{f.pk}",
                titolo=f"Fornitore {f.ragione_sociale}",
                url=reverse("fornitori:fornitore_detail", args=[f.pk]),
                righe=righe,
                contesto="Fornitori · scheda fornitore",
            )


# ── Catalogo competenze del Mansionario ─────────────────────────────────────

class FonteCompetenze(Fonte):
    """Le competenze del catalogo unico: quali mansioni le chiedono, a che livello, con quali requisiti.

    Delle persone che le sanno fare si dà solo il numero (le schede nominative restano nel modulo).
    """

    chiave = "competenza"
    tipo = "competenza"
    etichetta = "Competenza (Mansionario)"
    limite = 5

    def puo_vedere(self, request) -> bool:
        return _vede_mansionario(request) and _acl(request, reverse("anagrafica:mansionario_competenza", args=[0]))

    def firma(self) -> tuple:
        return _firma_modelli(("anagrafica.CompetenzaCatalogo", "updated_at"), ("anagrafica.VoceMacchinaCatalogo", ""),
                              ("anagrafica.AbilitazioneMacchina", ""))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import CompetenzaCatalogo

        # Voci e mansioni con una query a parte: il LIKE sulla descrizione una volta per competenza, non per voce.
        trovate = dict(CompetenzaCatalogo.objects.filter(attiva=True)
                       .filter(q_parole(q, ("nome", "descrizione", "voci__nome", "voci__mansione__display"),
                                        CompetenzaCatalogo))
                       .values_list("pk", "nome")[:200])
        # Prima chi ha le parole nel nome, poi chi le ha nella descrizione o nelle mansioni.
        scelte = sorted(trovate, key=lambda pk: (pertinenza(q, "", trovate[pk]), trovate[pk].lower(), pk))[: self.limite]
        if not scelte:
            return []
        # «Chiesta da N mansioni» su tutte le voci della competenza, non solo su quelle che
        # contengono le parole cercate (prima il conteggio usava la stessa unione del filtro).
        # Una query per le cinque scelte, conteggio compreso.
        per_pk = (CompetenzaCatalogo.objects.filter(pk__in=scelte)
                  .annotate(n_mansioni=Count("voci__mansione", distinct=True)).in_bulk())
        righe = []
        for pk in scelte:
            c = per_pk.get(pk)
            if c is None:
                continue
            n = c.n_mansioni or 0
            righe.append({
                "label": c.nome,
                "sub": f"chiesta da {n} mansioni" if n != 1 else "chiesta da 1 mansione",
                "preview": (c.descrizione or "")[:160],
                "url": reverse("anagrafica:mansionario_competenza", args=[c.pk]),
            })
        return righe

    def brani(self):
        from .models import CompetenzaCatalogo
        from .models_skillmatrix import AbilitazioneMacchina, LivelloSkm

        etichette_livello = dict(LivelloSkm.choices)
        abilitati: dict[int, int] = {}
        for riga_ab in (AbilitazioneMacchina.objects.filter(in_lista=True).values("competenza_id")
                        .annotate(n=Count("id")).order_by()):
            abilitati[riga_ab["competenza_id"]] = riga_ab["n"]
        qs = CompetenzaCatalogo.objects.filter(attiva=True).prefetch_related(
            Prefetch("voci", queryset=VoceMacchinaCatalogo_attive()),
        ).order_by("nome")
        for c in qs:
            righe = [riga("Competenza", c.nome), riga("Descrizione", c.descrizione)]
            ruoli: list[str] = []
            for v in c.voci.all():
                m = v.mansione
                requisiti = [x for x in (
                    f"corso {v.corso.titolo}" if v.corso_id else "",
                    f"qualifica {v.qualifica.nome}" if v.qualifica_id else "",
                    f"abilitazione MOD.128 {v.processo_mpq}" if v.processo_mpq_id else "",
                ) if x]
                parti = [f"livello minimo {etichette_livello.get(v.livello_minimo, v.livello_minimo)}"]
                if v.bloccante:
                    parti.append("bloccante")
                if requisiti:
                    parti.append("requisiti: " + ", ".join(requisiti))
                if m is not None:
                    parti.append(f"persone nella skill matrix della mansione: {abilitati.get(m.pk, 0)}")
                    for r in m.ruoli.all():
                        if str(r) not in ruoli:
                            ruoli.append(str(r))
                righe.append(f"Chiesta dalla mansione {getattr(m, 'display', '') or v.nome}: " + "; ".join(parti))
                if v.descrizione:
                    righe.append(f"Cosa significa per {getattr(m, 'display', '') or v.nome}: {v.descrizione}")
            righe.append(riga("Ruoli che passano da queste mansioni", ruoli))
            yield Brano(
                chiave=f"competenza:{c.pk}", titolo=f"Competenza {c.nome}",
                url=reverse("anagrafica:mansionario_competenza", args=[c.pk]),
                contesto="Anagrafica · Mansionario · catalogo competenze", righe=righe,
            )


def VoceMacchinaCatalogo_attive():  # noqa: N802 - queryset riusato dal Prefetch
    from .models_skillmatrix import VoceMacchinaCatalogo

    return (VoceMacchinaCatalogo.objects.filter(attiva=True)
            .select_related("mansione", "corso", "qualifica", "processo_mpq")
            .prefetch_related("mansione__ruoli").order_by("mansione__display", "ordine"))


# ── Posizioni aperte del Recruiting ─────────────────────────────────────────

def _vede_recruiting(request) -> bool:
    """Come ``recruiting_posizione_detail``: ACL della pagina + ``_can_view_recruiting``."""
    from . import views_recruiting as vr

    return (_acl(request, reverse("anagrafica:recruiting_posizione_detail", args=[0]))
            and _sicuro(vr._can_view_recruiting, request))


class FontePosizioni(Fonte):
    """Le richieste di personale: mansione, reparto, posti, motivo, scadenza, stato e avanzamento.

    Dei candidati si danno solo i numeri per fase; mai nomi, CV o punteggi.
    """

    chiave = "posizione"
    tipo = "posizione"
    etichetta = "Posizione aperta (Recruiting)"
    limite = 5
    modello_firma = ("anagrafica.PosizioneAperta", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _vede_recruiting(request)

    def firma(self) -> tuple:
        return _firma_modelli(("anagrafica.PosizioneAperta", "updated_at"), ("anagrafica.Candidato", "updated_at"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models_recruiting import PosizioneAperta

        qs = PosizioneAperta.objects.filter(q_parole(q, ("titolo", "mansione", "reparto", "note"))).order_by(
            "stato", "entro_il", "-data_richiesta")
        righe = []
        for p in qs[: self.limite]:
            sub = [p.get_stato_display(), p.mansione, p.reparto, f"{p.posti} posti" if p.posti != 1 else "1 posto"]
            if p.entro_il:
                sub.append("entro il " + p.entro_il.strftime("%d/%m/%Y"))
            righe.append({
                "label": p.titolo, "sub": " · ".join(x for x in sub if x),
                "preview": (p.note or "")[:160],
                "url": reverse("anagrafica:recruiting_posizione_detail", args=[p.pk]),
            })
        return righe

    def brani(self):
        from .models_recruiting import PosizioneAperta
        from .services import recruiting as recruiting_service

        posizioni = PosizioneAperta.objects.order_by("-data_richiesta")
        for r in recruiting_service.righe_posizioni(posizioni):
            p = r["posizione"]
            yield Brano(
                chiave=f"posizione:{p.pk}", titolo=f"Posizione {p.titolo} ({p.get_stato_display()})",
                url=reverse("anagrafica:recruiting_posizione_detail", args=[p.pk]),
                contesto="Anagrafica · Recruiting · posizioni",
                righe=[
                    riga("Posizione", p.titolo),
                    riga("Stato", p.get_stato_display()),
                    riga("Mansione", p.mansione),
                    riga("Reparto", p.reparto),
                    riga("Posti richiesti", p.posti),
                    riga("Motivo", p.get_motivo_display()),
                    riga("Richiesta il", p.data_richiesta),
                    riga("Serve entro il", p.entro_il),
                    "In ritardo: sì" if r["in_ritardo"] else "",
                    riga("Giorni da quando è aperta", r["giorni_aperta"]),
                    riga("Chiusa il", p.chiusa_il),
                    riga("Giorni per coprirla", p.giorni_copertura),
                    f"Candidati: {r['candidati']} in tutto, {r['in_corso']} in selezione, "
                    f"{r['offerte']} con offerta, {r['assunti']} assunti",
                    riga("Note", p.note),
                ],
            )


class FonteSessioniFormative(Fonte):
    """Le sessioni formative (richiesta di competenze → formazione): codice, richiesta, stato (14/12/2026).

    Ognuno trova solo le sessioni che vede nella pagina (``services.sessioni.visibili``: il capo il suo
    team, HR e Qualità tutte). Niente ``brani``: l'indice dell'assistente è comune a tutti, mentre qui
    chi vede cosa dipende dalla persona.
    """

    chiave = "sessione_formativa"
    tipo = "corso"
    etichetta = "Sessione formativa"
    limite = 5
    modello_firma = ("anagrafica.SessioneFormativa", "")

    def puo_vedere(self, request) -> bool:
        return _acl(request, reverse("anagrafica:sessioni"))

    def cerca(self, request, q: str) -> list[dict]:
        from .services import richieste as rq
        from .services import sessioni as svc

        qs = (svc.visibili(rq.attore(request)).select_related("richiesta")
              .filter(q_parole(q, ("codice", "richiesta__codice", "richiesta__motivazione")))
              .order_by("-aperta_il"))
        return [{
            "label": f"{s.codice} · richiesta {s.richiesta.codice}",
            "sub": " · ".join(x for x in (s.get_stato_display(), s.richiesta.get_tipo_display(),
                                           _data(s.aperta_il.date()) if s.aperta_il else "") if x),
            "preview": (s.richiesta.motivazione or "")[:160],
            "url": reverse("anagrafica:sessione", args=[s.pk]),
        } for s in qs[: self.limite]]


FONTI = [
    FonteCorsi(),
    FonteSessioniFormative(),
    FonteEdizioni(),
    FonteMansioniRischio(),
    FonteMansioniLavorative(),
    FonteReparti(),
    FonteAree(),
    FonteRuoli(),
    FonteCentriCosto(),
    FonteQualifiche(),
    FonteFornitori(),
    FonteCompetenze(),
    FontePosizioni(),
]
