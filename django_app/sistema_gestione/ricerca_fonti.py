"""Fonti di «Cerca o vai a…» e dell'Assistente AI per il Sistema di gestione (audit e compliance).

Ogni fonte usa gli stessi controlli delle pagine che apre: il permesso ACL v2 della vista
(``views._has_perm``) **e** la decisione ACL del percorso che applica il middleware. I brani
portano il contenuto completo della scheda (ambito, norme, date, rilievi con testo, azioni,
scadenze, stati, verifiche di efficacia), senza indirizzi email né file.
"""
from __future__ import annotations

import logging

from django.db.models import Q
from django.urls import reverse

from core.ricerca_contenuti import Brano, Fonte, parole, q_parole, riga

from .acl_bootstrap import PERM_AUDIT_VIEW, PERM_RIESAME_VIEW

logger = logging.getLogger(__name__)

CONTESTO = "Sistema di gestione"


# ── permessi ────────────────────────────────────────────────────────────────

def _has_perm(request, codice: str) -> bool:
    """Lo stesso controllo delle viste (``sistema_gestione.views._has_perm``)."""
    from .views import _has_perm as perm_vista

    return perm_vista(request, codice)


def _path_ok(request, path: str) -> bool:
    """La decisione ACL del percorso, come il middleware (con la cache della ricerca globale)."""
    try:
        from core.views import _global_search_module_allowed

        return bool(_global_search_module_allowed(request, path))
    except Exception:
        logger.warning("sistema_gestione: ACL del percorso %s non valutata", path, exc_info=True)
        return False


def _gate(request, codice: str, path: str) -> bool:
    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False):
        return False
    return _has_perm(request, codice) and _path_ok(request, path)


# ── utilità ─────────────────────────────────────────────────────────────────

def _q_testo_numeri(q: str, campi: tuple[str, ...], campi_numerici: tuple[str, ...] = ()) -> Q:
    """Tutte le parole, ciascuna in almeno un campo; le parole numeriche anche sui campi interi (uguaglianza)."""
    filtro = Q()
    for parola in parole(q):
        alternativa = Q()
        for campo in campi:
            alternativa |= Q(**{f"{campo}__icontains": parola})
        if parola.isdigit():
            for campo in campi_numerici:
                alternativa |= Q(**{campo: int(parola)})
        filtro &= alternativa
    return filtro


def _senza(q: str, parole_tipo: set[str]) -> str:
    """Toglie le parole che nominano il tipo («audit 2026», «certificazione 9100»): non sono nei campi."""
    return " ".join(p for p in (q or "").split() if p.casefold() not in parole_tipo).strip()


def _nome_utente(user) -> str:
    if user is None:
        return ""
    return (user.get_full_name() or user.get_username() or "").strip()


def _data_ora(valore) -> str:
    if not valore:
        return ""
    try:
        from django.utils import timezone

        if timezone.is_aware(valore):
            valore = timezone.localtime(valore)
    except Exception:
        pass
    return valore.strftime("%d/%m/%Y %H:%M")


def _norme_registro(voce) -> str:
    return ", ".join(getattr(voce, "norme_sigle", []) or [])


def _righe_registro(voce, prefisso: str = "") -> list[str]:
    """La voce del Registro OFI (MOD.174): descrizione, PDCA, responsabile, date, stato."""
    p = f"{prefisso} " if prefisso else ""
    return [
        riga(f"{p}Voce registro", f"OFI n. {voce.numero} ({voce.get_tipo_display()})"),
        riga(f"{p}Riferimento", voce.ref),
        riga(f"{p}Aperta il", voce.data_apertura),
        riga(f"{p}Fonte del rilievo", voce.fonte),
        riga(f"{p}Norme", _norme_registro(voce)),
        riga(f"{p}Rif. norma/paragrafo", voce.rif_norma),
        riga(f"{p}Processo/area", voce.processo),
        riga(f"{p}Descrizione", voce.opportunita),
        riga(f"{p}PLAN", voce.plan),
        riga(f"{p}DO", voce.do),
        riga(f"{p}CHECK", voce.verifica),
        riga(f"{p}ACT", voce.act),
        riga(f"{p}Priorità", voce.get_priorita_display()),
        riga(f"{p}Proprietario OFI", voce.proprietario),
        riga(f"{p}Owner di processo", voce.owner_processo),
        riga(f"{p}Responsabile", _nome_utente(voce.responsabile) if voce.responsabile_id else ""),
        riga(f"{p}Chiusura richiesta entro", voce.data_richiesta),
        riga(f"{p}Fase", voce.get_fase_display()),
        riga(f"{p}Chiusa il", voce.data_chiusura),
        riga(f"{p}Note", voce.note),
    ]


# ── Audit interni ───────────────────────────────────────────────────────────

class FonteAudit(Fonte):
    chiave = "audit"
    tipo = "audit"
    etichetta = "Audit interni"
    modello_firma = ("sistema_gestione.Audit", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:audit_index"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Audit

        q = _senza(q, {"audit", "interno", "interni"})
        if not q:
            return []
        filtro = _q_testo_numeri(q, (
            "numero", "processi", "punti_norma", "procedure_criteri", "sede",
            "processi_catalogo__codice", "processi_catalogo__nome",
            "lead_auditor__nome_esterno", "lead_auditor__ente_esterno",
            "lead_auditor__user__first_name", "lead_auditor__user__last_name",
        ))
        ids = list(Audit.objects.filter(filtro).order_by("-pk").values_list("pk", flat=True).distinct()[: self.limite * 3])
        righe = []
        for a in Audit.objects.filter(pk__in=ids).order_by("-data_inizio", "-numero")[: self.limite]:
            righe.append({
                "label": f"Audit {a.numero}",
                "sub": " · ".join(x for x in (
                    a.get_tipo_display(), a.norme_label, a.data_inizio.strftime("%d/%m/%Y"), a.get_stato_display(),
                ) if x),
                "url": reverse("sistema_gestione:audit_dettaglio", kwargs={"pk": a.pk}),
            })
        return righe

    def brani(self):
        from .models import Audit
        from .services import audit_automation as automation

        qs = Audit.objects.select_related("programma", "lead_auditor__user").prefetch_related(
            "auditor__user", "processi_catalogo", "persone", "agenda", "righe",
        )
        for a in qs:
            try:
                yield self._brano(a, automation)
            except Exception:
                logger.warning("sistema_gestione: brano dell'audit %s non creato", a.pk, exc_info=True)

    def _brano(self, a, automation) -> Brano:
        metodi = [etichetta for campo, etichetta in (
            ("metodo_intervista", "intervista"), ("metodo_esame_documenti", "esame documenti"),
            ("metodo_osservazione_diretta", "osservazione diretta"), ("metodo_verifica_evidenze", "verifica evidenze"),
        ) if getattr(a, campo)]
        righe = [
            riga("Numero", a.numero),
            riga("Tipo", a.get_tipo_display()),
            riga("Modulistica", a.get_modulo_display()),
            riga("Stato", a.get_stato_display()),
            riga("Norme", a.norme_label),
            riga("Perimetro Part 145", a.get_part145_display() if a.part145 else ""),
            riga("Programma", str(a.programma) if a.programma_id else ""),
            riga("Aree del programma", [r.area for r in a.righe.all()]),
            riga("Dal", a.data_inizio),
            riga("Al", a.data_fine),
            riga("Durata stimata", a.durata_stimata),
            riga("Sede", a.sede),
            riga("Lead auditor", a.lead_auditor.nome if a.lead_auditor_id else ""),
            riga("Team di audit", [x.nome for x in a.auditor.all()]),
            riga("Processi verificati", [str(p) for p in a.processi_catalogo.all()]),
            riga("Processi (testo del piano)", a.processi),
            riga("Punti norma", a.punti_norma),
            riga("Procedure e criteri", a.procedure_criteri),
            riga("Esclusioni", a.esclusioni),
            riga("Metodi", metodi),
            riga("Comunicato il", _data_ora(a.comunicazione_il)),
            riga("Piano approvato dal lead auditor il", _data_ora(a.piano_approvato_lead_il)),
            riga("Piano approvato dalla Direzione il", _data_ora(a.piano_approvato_direzione_il)),
            riga("Deroga al preavviso", a.preavviso_deroga_motivo),
            riga("Deroga all'imparzialità", a.imparzialita_deroga_motivo),
            riga("Rapporto firmato dall'auditor il", _data_ora(a.rapporto_firmato_auditor_il)),
            riga("Rapporto convalidato dal responsabile di funzione il", _data_ora(a.rapporto_convalidato_ente_il)),
            riga("Rapporto valutato dal RdD il", _data_ora(a.rapporto_valutato_rdd_il)),
            riga("Riepilogo", a.riepilogo_generato),
            riga("Giudizio", a.giudizio),
            riga("Punti di forza", a.punti_forza),
            riga("Valutazione RdD", a.valutazione_rdd),
            riga("CAR autorizzate", a.car_autorizzate),
            riga("Motivo annullamento", a.motivo_annullamento),
        ]
        for persona in a.persone.all():
            righe.append(riga(
                f"Persona ({persona.get_ruolo_display()})",
                " · ".join(x for x in (persona.nome, persona.funzione_ente) if x),
            ))
        for voce in a.agenda.all():
            righe.append(riga(
                "Agenda", " · ".join(x for x in (
                    _data_ora(voce.quando), voce.processo_area, voce.attivita, voce.auditor,
                ) if x),
            ))
        esiti = (a.esiti.select_related("domanda__sezione", "sezione", "processo", "ofi", "responsabile_azione")
                 .prefetch_related("verifiche_efficacia"))
        for e in esiti:
            if not e.esito:
                continue
            etichetta = e.esito_label
            testa = " · ".join(x for x in (
                etichetta, f"punto {e.clausola_effettiva}" if e.clausola_effettiva else "",
                str(e.processo) if e.processo_id else "",
            ) if x)
            righe.append(riga("Esito", f"{testa} — {e.testo}" if e.testo else testa))
            righe.extend([
                riga("  Documento", " Rev. ".join(x for x in (e.documento, e.revisione_documento) if x)),
                riga("  Campione", e.campione),
                riga("  Data verifica", e.data_verifica),
                riga("  Evidenze", e.evidenze),
                riga("  Requisito atteso", e.requisito_atteso),
                riga("  Scostamento", e.scostamento),
                riga("  Responsabile dell'azione", _nome_utente(e.responsabile_azione) if e.responsabile_azione_id else ""),
                riga("  Scadenza dell'azione", e.scadenza_azione),
                riga("  Voce registro OFI", f"n. {e.ofi.numero} ({e.ofi.get_fase_display()})" if e.ofi_id else ""),
            ])
            if e.ofi_id:
                righe.append(riga("  Efficacia", automation.stato_efficacia(e)))
            for v in e.verifiche_efficacia.all():
                righe.append(riga("  Verifica di efficacia", " · ".join(x for x in (
                    v.get_risultato_display(), v.data_verifica.strftime("%d/%m/%Y") if v.data_verifica else "",
                    v.metodo, v.evidenza,
                    f"prossima verifica {v.prossima_verifica:%d/%m/%Y}" if v.prossima_verifica else "",
                ) if x)))
        return Brano(
            chiave=f"{self.prefisso}{a.pk}",
            titolo=f"Audit interno {a.numero}",
            url=reverse("sistema_gestione:audit_dettaglio", kwargs={"pk": a.pk}),
            righe=righe,
            contesto=f"{CONTESTO} · Audit interno",
        )


# ── Azioni correttive (CAR) degli audit ─────────────────────────────────────

class FonteAzioneCorrettiva(Fonte):
    """CAR procedurali. Come la vista ``procedure_views.car`` chi consulta gli audit le vede tutte;
    il solo responsabile della CAR (senza consultazione) non è coperto: la ricerca resta fail-closed."""

    chiave = "azionecorrettiva"
    tipo = "audit"
    etichetta = "Azioni correttive (CAR)"
    modello_firma = ("sistema_gestione.AzioneCorrettivaAudit", "")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:audit_index"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import AzioneCorrettivaAudit

        q = _senza(q, {"car", "azione", "azioni", "correttiva", "correttive"})
        if not q:
            return []
        filtro = _q_testo_numeri(q, (
            "registro__opportunita", "registro__processo", "registro__rif_norma", "registro__fonte",
            "registro__ref", "causa", "azione", "contenimento",
            "registro__processo_sgi__codice", "registro__processo_sgi__nome",
        ), ("registro__numero",))
        qs = (AzioneCorrettivaAudit.objects.filter(filtro).select_related("registro")
              .order_by("-data_richiesta", "-pk")[: self.limite])
        righe = []
        for car in qs:
            voce = car.registro
            stato = "Chiusa" if car.chiusa_il else ("Approvata" if car.approvata_il else "Aperta")
            righe.append({
                "label": f"CAR OFI n. {voce.numero}",
                "sub": " · ".join(x for x in (
                    voce.processo, voce.rif_norma, stato,
                    f"entro {car.scadenza_chiusura:%d/%m/%Y}" if car.scadenza_chiusura and not car.chiusa_il else "",
                ) if x),
                "url": reverse("sistema_gestione:procedura_car", kwargs={"pk": voce.pk}),
            })
        return righe

    def brani(self):
        from .models import AuditEsito, AzioneCorrettivaAudit

        qs = AzioneCorrettivaAudit.objects.select_related(
            "registro__responsabile", "responsabile", "approvata_da", "chiusa_da", "proroga_da",
        )
        for car in qs:
            try:
                yield self._brano(car, AuditEsito)
            except Exception:
                logger.warning("sistema_gestione: brano della CAR %s non creato", car.pk, exc_info=True)

    def _brano(self, car, AuditEsito) -> Brano:
        voce = car.registro
        stato = "Chiusa" if car.chiusa_il else ("Approvata, in attuazione" if car.approvata_il else "Aperta")
        perche = [str(x).strip() for x in (car.analisi_perche or []) if str(x or "").strip()]
        ishikawa = [f"{car.ISHIKAWA.get(k, k)}: {v}" for k, v in (car.analisi_ishikawa or {}).items() if str(v or "").strip()]
        righe = [
            riga("Stato della CAR", stato),
            riga("Data richiesta CAR", car.data_richiesta),
            riga("Responsabile di funzione", _nome_utente(car.responsabile)),
            riga("Richiesta da cliente/ente", car.origine_esterna),
            riga("Riferimento approvazione esterna", car.approvazione_esterna),
            riga("Termini applicati", car.regola_nome),
            riga("Scadenza contenimento", car.contenimento_entro),
            riga("Contenimento attuato il", car.contenuta_il),
            riga("Scadenza analisi delle cause", car.scadenza_analisi),
            riga("Chiusura richiesta entro (cliente, ente o auditor)", car.scadenza_concordata),
            riga("Scadenza chiusura", car.scadenza_chiusura),
            riga("Prorogata al", car.proroga_al),
            riga("Motivo della proroga", car.motivo_proroga),
            riga("Metodo di analisi", car.get_analisi_metodo_display() if car.analisi_metodo else ""),
        ]
        righe.extend(riga(f"Perché {i}", testo) for i, testo in enumerate(perche, 1))
        righe.extend(riga("Ishikawa", testo) for testo in ishikawa)
        righe.extend([
            riga("Causa radice", car.causa),
            riga("Azione di contenimento", car.contenimento),
            riga("Azione correttiva e modifiche documentali", car.azione),
            riga("Cause e azioni valutate il", car.analizzata_il),
            riga("Evidenza di attuazione", car.evidenza_attuazione),
            riga("Verifica di efficacia (metodo, campione, risultato)", car.evidenza_efficacia),
            riga("Approvata il", _data_ora(car.approvata_il)),
            riga("Approvata da", _nome_utente(car.approvata_da) if car.approvata_da_id else ""),
            riga("Chiusa il", _data_ora(car.chiusa_il)),
            riga("Chiusa da", _nome_utente(car.chiusa_da) if car.chiusa_da_id else ""),
            riga("Sollecitata il", car.sollecitata_il),
            riga("Escalation il", car.escalation_il),
        ])
        righe.extend(_righe_registro(voce, "Rilievo:"))
        for e in (AuditEsito.objects.filter(ofi=voce).select_related("audit")
                  .prefetch_related("verifiche_efficacia")):
            righe.append(riga("Dall'audit", f"{e.audit.numero} · {e.esito_label}"
                              + (f" · punto {e.clausola_effettiva}" if e.clausola_effettiva else "")))
            for v in e.verifiche_efficacia.all():
                righe.append(riga("Verifica di efficacia", " · ".join(x for x in (
                    v.get_risultato_display(), v.data_verifica.strftime("%d/%m/%Y") if v.data_verifica else "",
                    v.metodo, v.evidenza,
                ) if x)))
        return Brano(
            chiave=f"{self.prefisso}{car.pk}",
            titolo=f"CAR OFI n. {voce.numero}" + (f" · {voce.processo}" if voce.processo else ""),
            url=reverse("sistema_gestione:procedura_car", kwargs={"pk": voce.pk}),
            righe=righe,
            contesto=f"{CONTESTO} · Azione correttiva",
        )


# ── Riesame della direzione ────────────────────────────────────────────────

class FonteRiesame(Fonte):
    chiave = "riesame"
    tipo = "audit"
    etichetta = "Riesame della direzione"
    modello_firma = ("sistema_gestione.Riesame", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_RIESAME_VIEW, reverse("sistema_gestione:riesame_elenco"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Riesame

        # «riesame 2025»: le parole del tipo non sono nei campi, si tolgono; da sole elencano gli ultimi verbali.
        resto = _senza(q, {"riesame", "verbale", "direzione", "della"})
        if resto:
            filtro = _q_testo_numeri(resto, (
                "documenti_esaminati", "argomenti__titolo", "argomenti__analisi",
                "obiettivi__descrizione", "obiettivi__indicatore", "obiettivi__processo__nome",
            ), ("anno",))
            ids = list(Riesame.objects.filter(filtro).order_by("-pk").values_list("pk", flat=True).distinct()[: self.limite * 3])
            qs = Riesame.objects.filter(pk__in=ids)
        else:
            qs = Riesame.objects.all()
        return [{
            "label": str(r),
            "sub": " · ".join(x for x in (
                f"dati {r.periodo_dal:%d/%m/%Y}–{r.periodo_al:%d/%m/%Y}", r.get_stato_display(),
            ) if x),
            "url": reverse("sistema_gestione:riesame_dettaglio", kwargs={"pk": r.pk}),
        } for r in qs.order_by("-data", "-pk")[: self.limite]]

    def brani(self):
        from .models import Riesame

        qs = Riesame.objects.select_related("preparato_da", "approvato_da").prefetch_related(
            "partecipanti__utente", "argomenti", "obiettivi__processo", "obiettivi__responsabile",
            "obiettivi_valutati__processo",
        )
        for r in qs:
            try:
                yield self._brano(r)
            except Exception:
                logger.warning("sistema_gestione: brano del riesame %s non creato", r.pk, exc_info=True)

    def _brano(self, r) -> Brano:
        righe = [
            riga("Anno", r.anno),
            riga("Data del verbale", r.data),
            riga("Stato", r.get_stato_display()),
            riga("Periodo dei dati", f"dal {r.periodo_dal:%d/%m/%Y} al {r.periodo_al:%d/%m/%Y}"),
            riga("Riesame intermedio", r.data_intermedio),
            riga("Pianificazione strategica", r.data_pianificazione),
            riga("Documenti esaminati", r.documenti_esaminati),
            riga("Preparato da", _nome_utente(r.preparato_da) if r.preparato_da_id else ""),
            riga("Proposto il", _data_ora(r.proposto_il)),
            riga("Approvato da", _nome_utente(r.approvato_da) if r.approvato_da_id else ""),
            riga("Approvato il", _data_ora(r.approvato_il)),
            riga("Partecipanti", [" ".join(x for x in (p.funzione, p.nominativo) if x) for p in r.partecipanti.all()]),
        ]
        for arg in r.argomenti.all():
            gruppo = "Decisione/uscita" if arg.gruppo == r.GRUPPO_USCITA else "Argomento in ingresso"
            righe.append(riga(gruppo, " ".join(x for x in (arg.codice, arg.titolo) if x)))
            for blocco in arg.indicatori or []:
                if not isinstance(blocco, dict):
                    continue
                kpi = [f"{k.get('label')}: {k.get('value')}" for k in blocco.get("kpi") or [] if isinstance(k, dict)]
                righe.append(riga(f"  Indicatori {blocco.get('titolo') or ''}".rstrip(),
                                  "non calcolabili" if blocco.get("errore") else kpi))
            righe.append(riga("  Analisi", arg.analisi))
        for ob in r.obiettivi.all():
            righe.append(riga("Obiettivo", ob.descrizione))
            righe.extend([
                riga("  Processo", str(ob.processo) if ob.processo_id else ""),
                riga("  Indicatore", ob.indicatore),
                riga("  Risultato atteso", ob.risultato_atteso),
                riga("  Responsabile", _nome_utente(ob.responsabile) if ob.responsabile_id else ""),
                riga("  Risorse", ob.risorse),
                riga("  Scadenza", ob.scadenza),
                riga("  Stato", ob.get_stato_display()),
                riga("  Livello raggiunto e motivi", ob.nota),
            ])
        for ob in r.obiettivi_valutati.all():
            righe.append(riga("Obiettivo precedente valutato", f"{ob.descrizione} — {ob.get_stato_display()}"
                              + (f" ({ob.nota})" if ob.nota else "")))
        return Brano(
            chiave=f"{self.prefisso}{r.pk}",
            titolo=str(r),
            url=reverse("sistema_gestione:riesame_dettaglio", kwargs={"pk": r.pk}),
            righe=righe,
            contesto=f"{CONTESTO} · Riesame della direzione (MOD.062)",
        )


# ── Certificazioni e audit esterni ─────────────────────────────────────────

_STATI_CERTIFICAZIONE = {"valida": "Valida", "in_scadenza": "In scadenza", "scaduta": "Scaduta", "ritirata": "Ritirata"}


class FonteCertificazione(Fonte):
    chiave = "certificazione"
    tipo = "audit"
    etichetta = "Certificazioni"
    modello_firma = ("sistema_gestione.Certificazione", "aggiornata_il")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:esterni_elenco"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Certificazione

        q = _senza(q, {"certificazione", "certificazioni", "certificato"})
        if not q:
            return []
        qs = Certificazione.objects.filter(_q_testo_numeri(q, (
            "norma", "descrizione", "ente", "numero", "campo_applicazione", "note",
        )))[: self.limite]
        return [{
            "label": f"Certificazione {c.nome_breve}",
            "sub": " · ".join(x for x in (
                c.ente, f"n. {c.numero}" if c.numero else "", f"scade il {c.scade_il:%d/%m/%Y}",
                _STATI_CERTIFICAZIONE.get(c.stato, ""),
            ) if x),
            "url": reverse("sistema_gestione:esterni_certificazione_scheda", kwargs={"pk": c.pk}),
        } for c in qs]

    def brani(self):
        from .models import Certificazione

        qs = Certificazione.objects.prefetch_related("documenti", "qualifiche_richieste", "audit")
        for c in qs:
            try:
                righe = [
                    riga("Norma", c.get_norma_display()),
                    riga("Descrizione", c.descrizione),
                    riga("Ente / cliente che rilascia", c.ente),
                    riga("Numero certificato", c.numero),
                    riga("Campo di applicazione", c.campo_applicazione),
                    riga("Emesso il", c.emesso_il),
                    riga("Scade il", c.scade_il),
                    riga("Giorni alla scadenza", c.giorni_alla_scadenza),
                    riga("Prossimo audit di sorveglianza", c.prossima_sorveglianza),
                    riga("Sorveglianza superata da registrare", c.sorveglianza_superata),
                    riga("Stato", _STATI_CERTIFICAZIONE.get(c.stato, c.stato)),
                    riga("Note", c.note),
                    riga("Qualifiche del personale collegate", [str(x) for x in c.qualifiche_richieste.all()]),
                    riga("Copie del certificato", [
                        " · ".join(x for x in (d.nome, f"emesso {d.emesso_il:%d/%m/%Y}" if d.emesso_il else "",
                                               f"scade {d.scade_il:%d/%m/%Y}" if d.scade_il else "") if x)
                        for d in c.documenti.all()
                    ]),
                ]
                for a in c.audit.all():
                    righe.append(riga("Audit dell'ente", " · ".join(x for x in (
                        a.get_tipo_display(), a.data_inizio.strftime("%d/%m/%Y"), a.get_stato_display(),
                        a.get_esito_display() if a.esito else "",
                    ) if x)))
                yield Brano(
                    chiave=f"{self.prefisso}{c.pk}",
                    titolo=f"Certificazione {c.nome_breve} · {c.ente}",
                    url=reverse("sistema_gestione:esterni_certificazione_scheda", kwargs={"pk": c.pk}),
                    righe=righe,
                    contesto=f"{CONTESTO} · Certificazione",
                )
            except Exception:
                logger.warning("sistema_gestione: brano della certificazione %s non creato", c.pk, exc_info=True)


class FonteRegolaCar(Fonte):
    """Termini delle CAR per cliente o ente (Impostazioni degli audit): «quanti giorni ha X per chiudere?»."""

    chiave = "regolacar"
    tipo = "audit"
    etichetta = "Termini delle CAR"
    modello_firma = ("sistema_gestione.RegolaCAR", "aggiornata_il")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:audit_impostazioni"))

    @staticmethod
    def _testi(eccezione) -> list[tuple[str, str]]:
        from .models import RegolaCAR
        from .services.regole_car import durata_testo, risolvi

        r = risolvi(eccezione)
        return [("Contenimento entro", durata_testo(r.termini["contenimento"])),
                ("Analisi delle cause entro", durata_testo(r.termini["analisi"])),
                ("Chiusura entro", durata_testo(r.termini["chiusura"])),
                ("I termini partono", dict(RegolaCAR.DECORRENZA_CHOICES)[r.decorrenza]),
                ("La CAR si apre", dict(RegolaCAR.APERTURA_CHOICES)[r.apertura])]

    def cerca(self, request, q: str) -> list[dict]:
        from .models import RegolaCAR

        q = _senza(q, {"car", "termini", "scadenze", "regola", "regole"})
        if not q:
            return []
        return [{"label": f"Termini CAR · {r.ente}",
                 "sub": " · ".join(f"{k}: {v}" for k, v in self._testi(r)[:3]),
                 "url": f"{reverse('sistema_gestione:audit_impostazioni')}?scheda=car"}
                for r in RegolaCAR.objects.exclude(ente="").filter(ente__icontains=q)[: self.limite]]

    def brani(self):
        from .models import RegolaCAR

        for r in [None, *RegolaCAR.objects.exclude(ente="")]:
            yield Brano(
                chiave=f"{self.prefisso}{r.pk if r else 'generale'}",
                titolo=f"Termini delle CAR · {r.ente if r else 'regola generale'}",
                url=f"{reverse('sistema_gestione:audit_impostazioni')}?scheda=car",
                righe=[riga(k, v) for k, v in self._testi(r)], contesto=f"{CONTESTO} · Termini delle CAR")


class FonteAuditEsterno(Fonte):
    chiave = "auditesterno"
    tipo = "audit"
    etichetta = "Audit esterni"
    modello_firma = ("sistema_gestione.AuditEsterno", "aggiornato_il")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:esterni_elenco"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import AuditEsterno

        q = _senza(q, {"audit", "esterno", "esterni", "self", "lpt"}) or ("SELF_LPT" if "lpt" in q.casefold() or "self" in q.casefold() else "")
        if not q:
            return []
        qs = AuditEsterno.objects.filter(_q_testo_numeri(q, (
            "tipo", "ente", "auditor", "ambito", "altre_norme", "sintesi",
            "certificazione__norma", "certificazione__descrizione",
        ))).order_by("-data_inizio", "-pk")[: self.limite]
        return [{
            "label": a.titolo if a.is_self else f"Audit esterno {a.ente}",
            "sub": " · ".join(x for x in (
                a.get_tipo_display(), ", ".join(a.norme_sigle), a.periodo,
                a.get_stato_display(),
            ) if x),
            "url": reverse("sistema_gestione:esterni_audit", kwargs={"pk": a.pk}),
        } for a in qs]

    def brani(self):
        from .models import AuditEsterno
        from .services import audit_esterni as service

        for a in AuditEsterno.objects.select_related("certificazione", "piano_inviato_da").prefetch_related(
                "documenti", "spostamenti"):
            try:
                righe = [
                    riga("Tipo", a.get_tipo_display()),
                    riga("Ente / cliente / autorità", a.ente),
                    riga("Certificazione", str(a.certificazione) if a.certificazione_id else ""),
                    riga("Periodo", a.periodo + (" (data da definire)" if a.data_da_definire else "")),
                    riga("Si ripete", a.get_ricorrenza_mesi_display() if a.ricorrenza_mesi else ""),
                    riga("Norme", a.norme_sigle),
                    riga("Auditor dell'ente", a.auditor),
                    riga("Ambito, siti e processi verificati", a.ambito),
                    riga("Stato", a.get_stato_display()),
                    riga("Esito", a.get_esito_display() if a.esito else ""),
                    riga("Sintesi dell'esito e punti di forza", a.sintesi),
                    riga("Piano azioni da inviare entro", a.risposta_entro),
                    riga("Piano azioni inviato il", a.piano_inviato_il),
                    riga("Rapporto dell'ente", a.rapporto_nome),
                    riga("Documenti del fascicolo", [f"{d.get_tipo_display()}: {d.nome}" for d in a.documenti.all()
                                                     if not d.rimosso_il]),
                    riga("Riprogrammazioni", [f"{s} ({s.motivo})" for s in a.spostamenti.all()]),
                ]
                for voce in service.rilievi(a):
                    righe.append(riga("Rilievo", f"{service.classificazione_di(voce)} · OFI n. {voce.numero}"))
                    righe.extend(f"  {r}" for r in _righe_registro(voce) if r)
                    car = getattr(voce, "car_procedurale", None)
                    if car is not None:
                        righe.extend([
                            riga("  CAR causa radice", car.causa),
                            riga("  CAR azione correttiva", car.azione),
                            riga("  CAR responsabile", _nome_utente(car.responsabile)),
                            riga("  CAR scadenza chiusura", car.scadenza_chiusura),
                            riga("  CAR chiusa il", _data_ora(car.chiusa_il)),
                        ])
                yield Brano(
                    chiave=f"{self.prefisso}{a.pk}",
                    titolo=(f"{a.titolo} · {a.periodo}" if a.is_self
                            else f"Audit esterno {a.get_tipo_display()} · {a.ente} · {a.periodo}"),
                    url=reverse("sistema_gestione:esterni_audit", kwargs={"pk": a.pk}),
                    righe=righe,
                    contesto=f"{CONTESTO} · {'Self Audit LPT' if a.is_self else 'Audit esterno'}",
                )
            except Exception:
                logger.warning("sistema_gestione: brano dell'audit esterno %s non creato", a.pk, exc_info=True)


# ── Catalogo processi ───────────────────────────────────────────────────────

class FonteProcesso(Fonte):
    chiave = "processo_sgi"
    tipo = "audit"
    etichetta = "Processi SGI"
    modello_firma = ("sistema_gestione.Processo", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:processi_catalogo"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import Processo

        q = _senza(q, {"processo", "processi"})
        if not q:
            return []
        qs = Processo.objects.filter(_q_testo_numeri(q, (
            "codice", "nome", "enti", "scopo", "punti_9100", "punti_45001", "punti_14001", "punti_27001",
            "punti_pdr125", "procedure",
        ))).order_by("-attivo", "codice")[: self.limite]
        return [{
            "label": f"{p.codice} · {p.nome}",
            "sub": " · ".join(x for x in (
                "Processo SGI", p.get_categoria_display(), "" if p.attivo else "non attivo",
            ) if x),
            "url": reverse("sistema_gestione:processo_dettaglio", kwargs={"pk": p.pk}),
        } for p in qs]

    def brani(self):
        from .models import Processo

        for p in Processo.objects.select_related("responsabile", "ruolo_owner").prefetch_related("checklist"):
            try:
                righe = [
                    riga("Codice", p.codice),
                    riga("Nome", p.nome),
                    riga("Categoria", p.get_categoria_display()),
                    riga("Tipo di processo", p.get_tipo_display() if p.tipo else ""),
                    riga("Ruolo owner", p.ruolo_owner.etichetta if p.ruolo_owner_id else ""),
                    riga("Responsabile", _nome_utente(p.responsabile) if p.responsabile_id else ""),
                    riga("Enti", p.enti),
                    riga("Scopo", p.scopo),
                    riga("Input", p.input),
                    riga("Output", p.output),
                    riga("Rischi", p.rischi),
                    riga("Indicatori", p.indicatori),
                    riga("Procedure", p.procedure),
                    riga("Punti EN 9100", p.punti_9100),
                    riga("Punti ISO 45001", p.punti_45001),
                    riga("Punti ISO 14001", p.punti_14001),
                    riga("Punti ISO/IEC 27001", p.punti_27001),
                    riga("Punti UNI/PdR 125", p.punti_pdr125),
                    riga("Criticità", p.get_criticita_display()),
                    riga("Frequenza di audit (mesi)", p.frequenza_mesi),
                    riga("Requisiti cliente o ente", p.requisiti_cliente),
                    riga("Fonte documentale", p.fonte_documentale),
                    riga("Attivo", p.attivo),
                    riga("Revisione", p.revisione),
                ]
                for c in p.checklist.all():
                    if not c.attiva:
                        continue
                    righe.append(riga(f"Checklist {c.codice} ({c.get_norma_display()} {c.punti})",
                                      " — ".join(x for x in (c.domanda, f"criterio: {c.criterio}" if c.criterio else "",
                                                              f"suggerimento: {c.suggerimento}" if c.suggerimento else "") if x)))
                yield Brano(
                    chiave=f"{self.prefisso}{p.pk}",
                    titolo=f"Processo {p.codice} · {p.nome}",
                    url=reverse("sistema_gestione:processo_dettaglio", kwargs={"pk": p.pk}),
                    righe=righe,
                    contesto=f"{CONTESTO} · Catalogo processi",
                )
            except Exception:
                logger.warning("sistema_gestione: brano del processo %s non creato", p.pk, exc_info=True)


# ── Audit ISMS (MOD.171 / MOD.168) ──────────────────────────────────────────

class FonteChecklist(Fonte):
    """Checklist di audit (revisione attiva o ultima), con i requisiti MOD.133 da riverificare."""

    chiave = "checklist_audit"
    tipo = "audit"
    etichetta = "Checklist di audit"

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:checklist_norme"))

    @staticmethod
    def _correnti() -> dict:
        from .models import ChecklistModello

        correnti: dict = {}
        for m in ChecklistModello.objects.order_by("codice", "-attivo", "-revisione"):
            correnti.setdefault(m.codice, m)
        return correnti

    def cerca(self, request, q: str) -> list[dict]:
        from .models import ChecklistDomanda, ChecklistModello, RequisitoDaRiverificare

        q = _senza(q, {"checklist"})
        if not q:
            return []
        correnti = self._correnti()
        pks = [m.pk for m in correnti.values()]
        codici = set(ChecklistModello.objects.filter(pk__in=pks).filter(
            q_parole(q, ("titolo", "norma", "cliente"))).values_list("codice", flat=True))
        codici |= set(ChecklistDomanda.objects.filter(sezione__modello__in=pks, attiva=True).filter(
            q_parole(q, ("punti", "testo", "requisito", "specifica", "evidenza_richiesta")),
        ).values_list("sezione__modello__codice", flat=True))
        codici |= set(RequisitoDaRiverificare.objects.filter(esito__isnull=True).filter(q_parole(q, (
            "riga__mod133__specifica__codice", "riga__rif_paragrafo", "riga__argomento", "riga__descrizione_modifiche",
        ))).values_list("checklist", flat=True))
        trovate = sorted((correnti[c] for c in codici if c in correnti), key=lambda m: m.titolo.casefold())
        return [{
            "label": f"{m.titolo} Rev.{m.revisione}",
            "sub": " · ".join(x for x in ("Checklist di audit", m.norma, m.cliente, "" if m.attivo else "non attiva") if x),
            "url": reverse("sistema_gestione:checklist_modello", kwargs={"pk": m.pk}),
        } for m in trovate[: self.limite]]

    def brani(self):
        from .services.requisiti import per_modello

        for m in self._correnti().values():
            aperti = per_modello(m)
            righe = [riga("Specifica e revisione", m.norma), riga("Cliente o ente", m.cliente), riga("Attiva", m.attivo)]
            for s in m.sezioni.prefetch_related("domande"):
                for d in s.domande.all():
                    if not d.attiva:
                        continue
                    righe.append(riga(f"{s.codice} {d.punti}", " — ".join(x for x in (
                        d.testo, f"requisito: {d.requisito}" if d.requisito else "",
                        f"evidenza richiesta: {d.evidenza_richiesta}" if d.evidenza_richiesta else "",
                        *(f"da riverificare in audit: {r.riga.mod133.specifica.codice} {r.riga.rif_paragrafo} {r.riga.argomento}"
                          for r in aperti.get(d.chiave, []))) if x)))
            yield Brano(
                chiave=f"{self.prefisso}{m.pk}",
                titolo=f"Checklist di audit {m.titolo} Rev.{m.revisione}",
                url=reverse("sistema_gestione:checklist_modello", kwargs={"pk": m.pk}),
                righe=righe,
                contesto=f"{CONTESTO} · Checklist di audit",
            )


class FonteAuditIsms(Fonte):
    """Dati propri dell'audit ISMS: testata, modifiche, valutazioni, requisiti e 93 controlli.
    Il numero dell'audit si cerca già nella fonte ``audit``: qui solo i brani per l'assistente
    e la ricerca sul campo d'applicazione/siti."""

    chiave = "auditisms"
    tipo = "audit"
    etichetta = "Audit ISMS"
    modello_firma = ("sistema_gestione.AuditIsms", "updated_at")

    def puo_vedere(self, request) -> bool:
        return _gate(request, PERM_AUDIT_VIEW, reverse("sistema_gestione:audit_index"))

    def cerca(self, request, q: str) -> list[dict]:
        from .models import AuditIsms

        q = _senza(q, {"audit", "isms"})
        if not q:
            return []
        qs = (AuditIsms.objects.filter(audit__modulo="ISMS").filter(_q_testo_numeri(q, (
            "sito_campo", "campo_applicazione", "sito_funzioni", "sito_indirizzo", "modifiche_altro",
        ))).select_related("audit").order_by("-audit__data_inizio")[: self.limite])
        return [{
            "label": f"Audit ISMS {i.audit.numero}",
            "sub": " · ".join(x for x in (
                "MOD.168", i.audit.data_inizio.strftime("%d/%m/%Y"), i.audit.get_stato_display(),
            ) if x),
            "url": reverse("sistema_gestione:audit_isms", kwargs={"pk": i.audit_id}),
        } for i in qs]

    def brani(self):
        from .models import AuditIsms

        for i in AuditIsms.objects.filter(audit__modulo="ISMS").select_related("audit", "soa_revisione"):
            try:
                yield self._brano(i)
            except Exception:
                logger.warning("sistema_gestione: brano ISMS %s non creato", i.pk, exc_info=True)

    def _brano(self, i) -> Brano:
        a = i.audit
        righe = [
            riga("Audit", f"{a.numero} · {a.get_stato_display()}"),
            riga("Dal", a.data_inizio),
            riga("Al", a.data_fine),
            riga("ID sito", i.sito_id),
            riga("Campo d'applicazione del sito", i.sito_campo),
            riga("Attività da remoto", i.sito_remoto),
            riga("Funzioni e processi", i.sito_funzioni),
            riga("Attività in remoto (%)", i.remoto_percentuale),
            riga("Date in remoto", i.remoto_date),
            riga("Durata in remoto (ore)", i.remoto_ore),
            riga("Date in campo", i.campo_date),
            riga("Durata in campo (ore)", i.campo_ore),
            riga("Indirizzo del sito", i.sito_indirizzo),
            riga("Campo d'applicazione", i.campo_applicazione),
            riga("Numero addetti", i.numero_addetti),
            riga("Turni di lavoro", i.turni),
            riga("Modifiche al sistema", " — ".join(x for x in (i.get_modifiche_sistema_display() if i.modifiche_sistema else "", i.modifiche_sistema_note) if x)),
            riga("Modifiche al campo", " — ".join(x for x in (i.get_modifiche_campo_display() if i.modifiche_campo else "", i.modifiche_campo_note) if x)),
            riga("Modifiche agli addetti", " — ".join(x for x in (i.get_modifiche_addetti_display() if i.modifiche_addetti else "", i.modifiche_addetti_note) if x)),
            riga("Altre modifiche", i.modifiche_altro),
            riga("Azioni sulle NC minori del precedente audit", i.get_efficacia_ncmi_display() if i.efficacia_ncmi else ""),
            riga("Trattamento dei rilievi degli ultimi due audit", i.get_report_precedenti_display() if i.report_precedenti else ""),
            riga("Analisi dei commenti del precedente audit", i.get_commenti_precedenti_display() if i.commenti_precedenti else ""),
            riga("SoA di riferimento", str(i.soa_revisione) if i.soa_revisione_id else ""),
        ]
        for r in a.isms_requisiti.select_related("ofi"):
            if not (r.rilievo or r.evidenze.strip()):
                continue
            righe.append(riga(f"Requisito {r.riferimento} {r.titolo}", " — ".join(x for x in (
                r.get_rilievo_display() if r.rilievo else "",
                r.get_gravita_display() if r.gravita else "", r.evidenze,
                f"OFI n. {r.ofi.numero}" if r.ofi_id else "",
            ) if x)))
        for c in a.isms_controlli.select_related("controllo", "ofi"):
            livello = "" if c.livello is None else f"applicazione {c.livello}"
            soa = "" if c.livello_soa is None else f"SoA {c.livello_soa}"
            dettagli = " — ".join(x for x in (
                ", ".join(x for x in (livello, soa) if x),
                c.get_rilievo_display() if c.rilievo else "", c.get_gravita_display() if c.gravita else "",
                c.evidenze, f"OFI n. {c.ofi.numero}" if c.ofi_id else "",
            ) if x)
            if dettagli:
                righe.append(riga(f"Controllo {c.controllo.codice} {c.controllo.titolo}", dettagli))
        return Brano(
            chiave=f"{self.prefisso}{i.pk}",
            titolo=f"Audit ISMS {a.numero} (MOD.171 / MOD.168)",
            url=reverse("sistema_gestione:audit_isms", kwargs={"pk": a.pk}),
            righe=righe,
            contesto=f"{CONTESTO} · Audit ISMS ISO/IEC 27001",
        )


FONTI = [
    FonteAudit(),
    FonteAzioneCorrettiva(),
    FonteRiesame(),
    FonteCertificazione(),
    FonteAuditEsterno(),
    FonteRegolaCar(),
    FonteProcesso(),
    FonteChecklist(),
    FonteAuditIsms(),
]
