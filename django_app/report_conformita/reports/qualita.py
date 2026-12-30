"""Report area Qualita' e processi."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Count, Max, Q

from ..registry import (
    AREA_QUALITA,
    EN_9100,
    ISO_27001,
    ISO_45001,
    ISO_9001,
    TONE_DANGER,
    TONE_OK,
    TONE_WARN,
    Filtro,
    Kpi,
    ReportDef,
    ReportParams,
    ReportResult,
    c,
    register,
)
from ._common import d, days_between, links, pct, scadenza_stato, short

# ---------------------------------------------------------------------------
# Registro NC / OFI
# ---------------------------------------------------------------------------

_NORMA_FILTRO = Filtro(
    "norma",
    "Norma",
    (("", "Tutte"), ("9100", "EN 9100"), ("45001", "ISO 45001"), ("27001", "ISO 27001"),
     ("PdR 125", "UNI/PdR 125")),
)
_NORMA_FIELD = {"9100": "norma_en9100", "45001": "norma_iso45001", "27001": "norma_iso27001",
                "PdR 125": "norma_pdr125"}


def _registro_nc_ofi(params: ReportParams) -> ReportResult:
    from gestione_specifiche.models import RegistroOFI

    result = ReportResult()
    base = RegistroOFI.objects.all()
    norma = params.extra.get("norma", "")
    if norma in _NORMA_FIELD:
        base = base.filter(**{_NORMA_FIELD[norma]: True})

    aperte = base.filter(RegistroOFI.q_aperte())
    nel_periodo = base.filter(data_apertura__range=(params.date_from, params.date_to))
    chiuse_periodo = base.filter(
        fase=RegistroOFI.FASE_CHIUSO, data_chiusura__range=(params.date_from, params.date_to)
    )
    in_ritardo = aperte.filter(data_richiesta__lt=params.today)

    durate = [
        days_between(a, b)
        for a, b in chiuse_periodo.values_list("data_apertura", "data_chiusura")
        if a and b
    ]
    media = round(sum(durate) / len(durate)) if durate else None

    n_aperte = aperte.count()
    n_ritardo = in_ritardo.count()
    n_nc_aperte = aperte.filter(tipo=RegistroOFI.TIPO_NC).count()
    # Il Registro OFI filtra aperte / NC / scadute con le stesse condizioni (q_aperte,
    # is_scaduto) e, con ``norma=``, sulla stessa spunta della voce usata qui sopra.
    from django.urls import reverse
    from django.utils.http import urlencode

    registro = reverse("registro_ofi:lista")
    q_norma = f"&{urlencode({'norma': norma})}" if norma in _NORMA_FIELD else ""
    result.kpis = [
        Kpi("Aperte", n_aperte, url=f"{registro}?aperte=1{q_norma}"),
        Kpi("di cui non conformità", n_nc_aperte, TONE_WARN if n_nc_aperte else "",
            url=f"{registro}?aperte=1&tipo=NC{q_norma}"),
        Kpi("Oltre la data di chiusura", n_ritardo, TONE_DANGER if n_ritardo else TONE_OK,
            url=f"{registro}?scaduti=1{q_norma}"),
        Kpi("Aperte nel periodo", nel_periodo.count()),
        Kpi("Chiuse nel periodo", chiuse_periodo.count()),
        Kpi("Giorni medi di chiusura", media if media is not None else "n/d"),
    ]

    result.columns = [
        "N.", "Tipo", "Norme", "Rif. norma", "Processo", "Descrizione", "Priorità",
        "Fase", "Apertura", "Chiusura richiesta", "Chiusura", "Giorni", "Proprietario",
    ]
    righe = (
        base.filter(Q(data_apertura__range=(params.date_from, params.date_to)) | ~Q(fase=RegistroOFI.FASE_CHIUSO))
        .order_by("-data_apertura", "-numero")
    )
    for r in righe:
        norme = ["ISO 9001"]
        if r.norma_en9100:
            norme.append("EN 9100")
        if r.norma_iso45001:
            norme.append("ISO 45001")
        if r.norma_iso27001:
            norme.append("ISO 27001")
        if r.norma_pdr125:
            norme.append("UNI/PdR 125")
        chiusa = r.fase == RegistroOFI.FASE_CHIUSO
        giorni = days_between(r.data_apertura, r.data_chiusura if chiusa else params.today)
        tone = ""
        if not chiusa and r.data_richiesta and r.data_richiesta < params.today:
            tone = TONE_DANGER
        elif not chiusa and r.tipo == RegistroOFI.TIPO_NC:
            tone = TONE_WARN
        result.add_row(
            [
                r.numero, r.get_tipo_display(), ", ".join(norme), r.rif_norma, r.processo,
                short(r.opportunita), r.get_priorita_display(), r.get_fase_display(),
                d(r.data_apertura), d(r.data_richiesta), d(r.data_chiusura),
                giorni if giorni is not None else "", r.owner_processo or r.proprietario,
            ],
            tone, source=r
        )
    result.notes = [
        "Righe: tutte le voci aperte, più quelle aperte nel periodo e già chiuse.",
        "ISO 9001 è sempre inclusa: il registro è quello del sistema qualità; le altre norme seguono le spunte della voce.",
    ]
    result.links = links(("Registro OFI", "registro_ofi:lista"))
    return result


register(ReportDef(
    slug="registro-nc-ofi",
    title="Non conformità e azioni di miglioramento",
    area=AREA_QUALITA,
    description="Stato del registro NC/OFI: aperte, in ritardo, tempi di chiusura, ciclo PDCA.",
    clausole=(c(ISO_9001, "10.2"), c(ISO_9001, "10.3"), c(EN_9100, "10.2"),
              c(ISO_45001, "10.2"), c(ISO_27001, "10.2")),
    builder=_registro_nc_ofi,
    filtri=(_NORMA_FILTRO,),
    fonte="Registro OFI",
))


# ---------------------------------------------------------------------------
# Albo fornitori
# ---------------------------------------------------------------------------

def _albo_fornitori(params: ReportParams) -> ReportResult:
    from anagrafica.models import Fornitore, FornitoreDocumento, FornitoreValutazione

    result = ReportResult()
    fornitori = list(Fornitore.objects.filter(is_active=True).order_by("ragione_sociale"))
    ids = [f.id for f in fornitori]

    ultime: dict[int, FornitoreValutazione] = {}
    per_periodo: dict[int, int] = defaultdict(int)
    for v in FornitoreValutazione.objects.filter(fornitore_id__in=ids).order_by("fornitore_id", "-data", "-id"):
        ultime.setdefault(v.fornitore_id, v)
        if params.date_from <= v.data <= params.date_to:
            per_periodo[v.fornitore_id] += 1
    certificazioni = dict(
        FornitoreDocumento.objects.filter(fornitore_id__in=ids, tipo="CERTIFICAZIONE")
        .order_by()
        .values("fornitore_id")
        .annotate(n=Count("id"))
        .values_list("fornitore_id", "n")
    )

    soglia_rivalutazione = params.today - timedelta(days=365)
    counts = {"ok": 0, "rivalutare": 0, "insufficiente": 0, "mai": 0}
    result.columns = [
        "Fornitore", "Categoria", "Ultima valutazione", "Qualità", "Puntualità",
        "Comunicazione", "Media", "Valutazioni nel periodo", "Certificazioni caricate", "Esito",
    ]
    for f in fornitori:
        v = ultime.get(f.id)
        if v is None:
            esito, tone, key = "Mai valutato", TONE_WARN, "mai"
            media = ""
        else:
            media_val = round((v.qualita + v.puntualita + v.comunicazione) / 3, 1)
            media = media_val
            if media_val < 3:
                esito, tone, key = "Insufficiente", TONE_DANGER, "insufficiente"
            elif v.data < soglia_rivalutazione:
                esito, tone, key = "Da rivalutare (oltre 12 mesi)", TONE_WARN, "rivalutare"
            else:
                esito, tone, key = "Qualificato", TONE_OK, "ok"
        counts[key] += 1
        result.add_row(
            [
                f.ragione_sociale, f.get_categoria_display(), d(v.data) if v else "",
                v.qualita if v else "", v.puntualita if v else "", v.comunicazione if v else "",
                media, per_periodo.get(f.id, 0), certificazioni.get(f.id, 0), esito,
            ],
            tone, source=f
        )

    totale = len(fornitori)
    from django.urls import reverse

    result.kpis = [
        Kpi("Fornitori attivi", totale, url=reverse("fornitori:fornitori_list") + "?attivi=1"),
        Kpi("Qualificati", counts["ok"], TONE_OK, pct(counts["ok"], totale)),
        Kpi("Da rivalutare", counts["rivalutare"], TONE_WARN if counts["rivalutare"] else ""),
        Kpi("Insufficienti (media < 3)", counts["insufficiente"], TONE_DANGER if counts["insufficiente"] else ""),
        Kpi("Mai valutati", counts["mai"], TONE_WARN if counts["mai"] else ""),
        Kpi("Valutazioni nel periodo", sum(per_periodo.values())),
    ]
    result.notes = [
        "Scala di valutazione 1–5 su qualità, puntualità, comunicazione; esito sull'ultima valutazione.",
        "Criterio: media < 3 = insufficiente; ultima valutazione oltre 12 mesi = da rivalutare.",
        "EN 9100 §8.4.1 chiede l'albo con stato di approvazione e ambito: la puntualità è la base del KPI consegne.",
    ]
    result.links = links(("Anagrafica fornitori", "fornitori:fornitori_list"))
    return result


register(ReportDef(
    slug="albo-fornitori",
    title="Albo fornitori qualificati",
    area=AREA_QUALITA,
    description="Stato di qualifica dei fornitori attivi, ultima valutazione, rivalutazioni scadute.",
    clausole=(c(ISO_9001, "8.4.1"), c(EN_9100, "8.4.1"), c(ISO_27001, "A.5.19–5.22")),
    builder=_albo_fornitori,
    fonte="Fornitori",
))


# ---------------------------------------------------------------------------
# Strumenti e verifiche periodiche
# ---------------------------------------------------------------------------

def _verifiche_periodiche(params: ReportParams) -> ReportResult:
    from assets.models import (
        MaintenanceInterventionTemplate,
        MaintenanceOccurrence,
        PeriodicCheckSession,
        PeriodicCheckType,
        PeriodicVerification,
    )

    result = ReportResult()
    verifiche = (
        PeriodicVerification.objects.filter(is_active=True, is_legacy=False)
        .select_related("supplier")
        .prefetch_related("assets")
        .order_by("next_verification_date", "name")
    )
    counts = {TONE_DANGER: 0, TONE_WARN: 0, TONE_OK: 0}
    eseguite_periodo = 0
    result.columns = ["Verifica", "Fornitore", "Frequenza (mesi)", "Ultima", "Prossima", "Asset", "Stato"]
    for v in verifiche:
        stato, tone = scadenza_stato(v.next_verification_date, params.today)
        counts[tone] += 1
        if v.last_verification_date and params.date_from <= v.last_verification_date <= params.date_to:
            eseguite_periodo += 1
        tags = [a.asset_tag or a.name for a in v.assets.all()]
        asset_label = ", ".join(tags[:6]) + (f" +{len(tags) - 6}" if len(tags) > 6 else "")
        result.add_row(
            [v.name, str(v.supplier) if v.supplier_id else "", v.frequency_months,
             d(v.last_verification_date), d(v.next_verification_date), asset_label, stato],
            tone, source=v
        )

    def aggiungi(valori, prossima, fonte):
        stato, tone = scadenza_stato(prossima, params.today)
        counts[tone] += 1
        result.add_row([*valori, stato], tone, source=fonte)

    periodo = (params.date_from, params.date_to)
    # Verifiche degli impianti (quadri, luci di emergenza, antincendio...).
    ultime = dict(
        PeriodicCheckSession.objects.filter(status=PeriodicCheckSession.STATUS_CONFIRMED)
        .values_list("check_type").annotate(ultima=Max("performed_on"))
    )
    for t in (PeriodicCheckType.objects.filter(is_active=True, system__is_active=True)
              .select_related("system", "supplier").order_by("next_due_date", "name")):
        aggiungi([t.name, t.performer_label or "", t.frequency_months, d(ultime.get(t.pk)), d(t.next_due_date),
                  t.system.name], t.next_due_date, t)
    eseguite_periodo += PeriodicCheckSession.objects.filter(
        status=PeriodicCheckSession.STATUS_CONFIRMED, check_type__is_active=True, performed_on__range=periodo).count()
    # Tarature gestite con i piani di manutenzione.
    tarature = MaintenanceOccurrence.objects.filter(
        plan__maintenance_type=MaintenanceInterventionTemplate.TYPE_CALIBRATION)
    for o in (tarature.filter(status=MaintenanceOccurrence.STATUS_OPEN)
              .select_related("plan", "asset", "supplier").order_by("due_date", "id")):
        aggiungi([o.plan.label, str(o.supplier) if o.supplier_id else "", "", d(o.previous_due_date), d(o.due_date),
                  o.asset.asset_tag or o.asset.name], o.due_date, o)
    eseguite_periodo += tarature.filter(
        status=MaintenanceOccurrence.STATUS_DONE, completed_on__range=periodo).count()
    totale = sum(counts.values())
    result.kpis = [
        Kpi("Verifiche attive", totale),
        Kpi("Scadute / senza data", counts[TONE_DANGER], TONE_DANGER if counts[TONE_DANGER] else TONE_OK),
        Kpi("In scadenza 30 gg", counts[TONE_WARN], TONE_WARN if counts[TONE_WARN] else ""),
        Kpi("In regola", counts[TONE_OK], TONE_OK, pct(counts[TONE_OK], totale)),
        Kpi("Eseguite nel periodo", eseguite_periodo),
    ]
    result.notes = [
        "Comprende le verifiche degli impianti, le tarature dei piani di manutenzione e le voci del vecchio registro delle verifiche periodiche.",
        "EN 9100 §7.1.5.2: per uno strumento trovato fuori tolleranza va valutato l'effetto sui prodotti misurati (richiamo).",
    ]
    result.links = links(
        ("Verifiche impianti", "assets:periodic_check_list"), ("Verifiche periodiche", "assets:periodic_verifications"))
    return result


register(ReportDef(
    slug="verifiche-periodiche",
    title="Strumenti di misura e verifiche periodiche",
    area=AREA_QUALITA,
    description="Registro tarature/verifiche con scadenze superate e in arrivo.",
    clausole=(c(ISO_9001, "7.1.5"), c(EN_9100, "7.1.5.2"), c(ISO_45001, "9.1.1")),
    builder=_verifiche_periodiche,
    fonte="Asset › Verifiche periodiche",
))


# ---------------------------------------------------------------------------
# Presa visione procedure
# ---------------------------------------------------------------------------

def _presa_visione(params: ReportParams) -> ReportResult:
    from procedure_refresh.models import ProcedureAssignment, ProcedureRevision

    result = ReportResult()
    revisioni = list(
        ProcedureRevision.objects.filter(is_current=True, document__is_active=True)
        .select_related("document")
        .order_by("document__code")
    )
    stats: dict[int, dict[str, int]] = defaultdict(lambda: {"tot": 0, "ok": 0, "late": 0})
    assignments = (
        ProcedureAssignment.objects.filter(revision__in=revisioni)
        .exclude(status="cancelled")
        .values_list("revision_id", "status", "read_confirmed_flag", "due_date")
    )
    for revision_id, status, confirmed, due in assignments:
        bucket = stats[revision_id]
        bucket["tot"] += 1
        if confirmed or status == "read_confirmed":
            bucket["ok"] += 1
        elif status == "overdue" or (due and due < params.today):
            bucket["late"] += 1

    result.columns = ["Codice", "Titolo", "Revisione", "In vigore dal", "Assegnati", "Confermati", "%", "In ritardo"]
    tot = ok = late = senza = 0
    for rev in revisioni:
        s = stats.get(rev.id, {"tot": 0, "ok": 0, "late": 0})
        tot += s["tot"]
        ok += s["ok"]
        late += s["late"]
        if not s["tot"] and rev.document.requires_acknowledgement:
            senza += 1
        tone = TONE_DANGER if s["late"] else (TONE_OK if s["tot"] and s["ok"] == s["tot"] else "")
        result.add_row(
            [rev.document.code, rev.document.title, rev.revision_code, d(rev.effective_date or rev.revision_date),
             s["tot"], s["ok"], pct(s["ok"], s["tot"]), s["late"]],
            tone, source=rev
        )
    result.kpis = [
        Kpi("Documenti in vigore", len(revisioni)),
        Kpi("Prese visione assegnate", tot),
        Kpi("Confermate", ok, TONE_OK, pct(ok, tot)),
        Kpi("In ritardo", late, TONE_DANGER if late else TONE_OK),
        Kpi("Da confermare ma mai assegnati", senza, TONE_WARN if senza else ""),
    ]
    result.notes = [
        "Revisione corrente di ogni documento attivo; le assegnazioni annullate non contano.",
        "Evidenza di consapevolezza (§7.3) e di distribuzione controllata della revisione applicabile (§7.5.3, EN 9100 §8.1.2).",
    ]
    result.links = links(("Refresh procedure", "procedure_refresh:campaign_list"))
    return result


register(ReportDef(
    slug="presa-visione",
    title="Presa visione di procedure e istruzioni",
    area=AREA_QUALITA,
    description="Chi ha confermato la lettura della revisione in vigore, chi è in ritardo.",
    clausole=(c(ISO_9001, "7.3"), c(ISO_9001, "7.5.3"), c(EN_9100, "8.1.2"),
              c(ISO_45001, "7.4"), c(ISO_27001, "7.3")),
    builder=_presa_visione,
    usa_periodo=False,
    fonte="Presa visione procedure",
))


# ---------------------------------------------------------------------------
# Manutenzione infrastrutture
# ---------------------------------------------------------------------------

def _manutenzione(params: ReportParams) -> ReportResult:
    from assets.models import MaintenanceOccurrence

    result = ReportResult()
    occorrenze = (
        MaintenanceOccurrence.objects.filter(due_date__range=(params.date_from, params.date_to))
        .exclude(status=MaintenanceOccurrence.STATUS_CANCELED)
        .select_related("asset__asset_category")
    )
    gruppi: dict[str, dict[str, int]] = defaultdict(
        lambda: {"pianificate": 0, "eseguite": 0, "in_tempo": 0, "scadute": 0, "fermo": 0}
    )
    for occ in occorrenze:
        categoria = getattr(getattr(occ.asset, "asset_category", None), "label", "") or "Senza categoria"
        g = gruppi[categoria]
        g["pianificate"] += 1
        if occ.status == MaintenanceOccurrence.STATUS_DONE:
            g["eseguite"] += 1
            if occ.completed_on and occ.completed_on <= occ.due_date:
                g["in_tempo"] += 1
            g["fermo"] += int(occ.downtime_minutes or 0)
        elif occ.due_date < params.today:
            g["scadute"] += 1

    result.columns = ["Categoria", "Pianificate", "Eseguite", "di cui nei tempi", "Scadute non eseguite",
                      "Rispetto piano", "Fermo macchina (ore)"]
    tot = {"pianificate": 0, "eseguite": 0, "in_tempo": 0, "scadute": 0, "fermo": 0}
    for categoria in sorted(gruppi, key=lambda k: (-gruppi[k]["scadute"], k.casefold())):
        g = gruppi[categoria]
        for key in tot:
            tot[key] += g[key]
        dovute = g["eseguite"] + g["scadute"]
        tone = TONE_DANGER if g["scadute"] else (TONE_OK if dovute else "")
        result.add_row(
            [categoria, g["pianificate"], g["eseguite"], g["in_tempo"], g["scadute"],
             pct(g["in_tempo"], dovute), round(g["fermo"] / 60, 1)],
            tone, key="categoria:" + categoria
        )
    dovute = tot["eseguite"] + tot["scadute"]
    result.kpis = [
        Kpi("Manutenzioni pianificate", tot["pianificate"]),
        Kpi("Eseguite", tot["eseguite"]),
        Kpi("Rispetto del piano", pct(tot["in_tempo"], dovute),
            TONE_OK if dovute and tot["in_tempo"] * 100 >= dovute * 90 else TONE_WARN if dovute else ""),
        Kpi("Scadute non eseguite", tot["scadute"], TONE_DANGER if tot["scadute"] else TONE_OK),
        Kpi("Fermo macchina (ore)", round(tot["fermo"] / 60, 1)),
    ]
    result.notes = [
        "Scadenze pianificate (occorrenze) con data nel periodo, annullate escluse: stessa fonte di Scadenzario e Calendario.",
        "Rispetto piano = eseguite entro la data di scadenza / scadenze già dovute (eseguite + scadute).",
    ]
    result.links = links(("Scadenze manutenzione", "assets:maintenance_scadenze"))
    return result


register(ReportDef(
    slug="manutenzione",
    title="Manutenzione di macchine e infrastrutture",
    area=AREA_QUALITA,
    description="Rispetto del piano di manutenzione per categoria, scadenze saltate, fermi.",
    clausole=(c(ISO_9001, "7.1.3"), c(EN_9100, "8.5.1"), c(ISO_45001, "8.1.2")),
    builder=_manutenzione,
    fonte="Asset › Manutenzione",
))


# ---------------------------------------------------------------------------
# Audit interni (MT CN 12 / MOD.034-035A-035B)
# ---------------------------------------------------------------------------

def _audit_interni(params: ReportParams) -> ReportResult:
    from sistema_gestione.models import Audit, AuditEsito, Auditor, CellaProgramma, ProgrammaAudit

    result = ReportResult()
    anni = range(params.date_from.year, params.date_to.year + 1)
    programmi_vigenti = ProgrammaAudit.objects.filter(
        anno__in=anni,
        stato=ProgrammaAudit.STATO_APPROVATO,
    )
    anni_con_programma = set(programmi_vigenti.values_list("anno", flat=True))
    filtro_mesi = Q()
    for anno in anni:
        mese_da = params.date_from.month if anno == params.date_from.year else 1
        mese_a = params.date_to.month if anno == params.date_to.year else 12
        filtro_mesi |= Q(riga__programma__anno=anno, mese__range=(mese_da, mese_a))
    celle = CellaProgramma.objects.filter(
        riga__programma__in=programmi_vigenti,
    ).filter(filtro_mesi)
    audit_periodo = Audit.objects.filter(
        data_inizio__range=(params.date_from, params.date_to),
    ).exclude(stato=Audit.STATO_ANNULLATO).select_related("lead_auditor", "programma")
    chiusi = audit_periodo.filter(stato=Audit.STATO_CHIUSO)
    programmati = celle.count()
    effettuati = chiusi.count()
    rilievi = AuditEsito.objects.filter(audit__in=audit_periodo)
    tempi = []
    for audit in chiusi.exclude(rapporto_valutato_rdd_il__isnull=True):
        fine = audit.data_fine or audit.data_inizio
        tempi.append((audit.rapporto_valutato_rdd_il.date() - fine).days)
    media_chiusura = round(sum(tempi) / len(tempi)) if tempi else None
    attivi = Auditor.objects.filter(attivo=True)
    nc_count = rilievi.filter(esito=AuditEsito.ESITO_NC).count()

    result.kpis = [
        Kpi("Verifiche programmate", programmati),
        Kpi("Verifiche effettuate", effettuati),
        Kpi("Rispetto programma", pct(effettuati, programmati), TONE_OK if programmati and effettuati >= programmati else TONE_WARN),
        Kpi("OFI emesse", rilievi.filter(esito=AuditEsito.ESITO_OFI).count()),
        Kpi("NC di sistema", nc_count, TONE_WARN if nc_count else TONE_OK),
        Kpi("Giorni medi chiusura rapporto", media_chiusura if media_chiusura is not None else "n/d"),
        Kpi("Auditor qualificati", sum(1 for auditor in attivi if auditor.qualificato), hint=f"su {attivi.count()} attivi"),
    ]
    result.columns = [
        "N.", "Data", "Tipo", "Processi/aree", "Norme", "Lead Auditor", "Stato", "OFI", "NC", "Chiusura rapporto",
    ]
    for audit in audit_periodo.order_by("data_inizio", "numero"):
        n_ofi = audit.esiti.filter(esito=AuditEsito.ESITO_OFI).count()
        n_nc = audit.esiti.filter(esito=AuditEsito.ESITO_NC).count()
        tone = TONE_DANGER if n_nc else TONE_OK if audit.stato == Audit.STATO_CHIUSO else TONE_WARN
        result.add_row([
            audit.numero, d(audit.data_inizio), audit.get_tipo_display(), short(audit.processi), audit.norme_label,
            audit.lead_auditor.nome, audit.get_stato_display(), n_ofi, n_nc,
            d(audit.rapporto_valutato_rdd_il),
        ], tone, source=audit)
    result.notes = [
        "KPI MT CN 12 §7: verifiche effettuate (audit chiusi) / celle PR-RP-ST del programma nel periodo.",
        "OFI e NC sono conteggiate dalla checklist del rapporto e collegate al Registro OFI MOD.174.",
    ]
    anni_senza_programma = [str(anno) for anno in anni if anno not in anni_con_programma]
    if anni_senza_programma:
        result.notes.append(
            "Nessun programma approvato per " + ", ".join(anni_senza_programma)
            + ": gli anni indicati non contribuiscono alle verifiche programmate."
        )
    result.links = links(("Audit interni", "sistema_gestione:audit_index"))
    return result


register(ReportDef(
    slug="audit-interni",
    title="Audit interni",
    area=AREA_QUALITA,
    description="Attuazione del programma, rilievi, tempi di chiusura e qualifica degli auditor.",
    clausole=(c(ISO_9001, "9.2"), c(EN_9100, "9.2.2"), c(ISO_45001, "9.2"), c(ISO_27001, "9.2")),
    builder=_audit_interni,
    fonte="Sistema di gestione › Audit interni",
))


# ---------------------------------------------------------------------------
# Certificazioni e audit esterni (MT CN 19 §6.4 f: risultati dell'ente di certificazione)
# ---------------------------------------------------------------------------

def _certificazioni_audit_esterni(params: ReportParams) -> ReportResult:
    from sistema_gestione.models import AuditEsterno, Certificazione
    from sistema_gestione.services.audit_esterni import nc_aperte, rilievi

    result = ReportResult()
    in_vigore = list(Certificazione.objects.filter(attiva=True))
    critici = [c for c in in_vigore if c.stato in ("scaduta", "in_scadenza")]
    audit_periodo = list(AuditEsterno.objects.filter(data_inizio__range=(params.date_from, params.date_to))
                         .exclude(tipo=AuditEsterno.TIPO_SELF)
                         .order_by("data_inizio", "pk"))
    righe = []
    n_nc = n_aperte = 0
    for audit in audit_periodo:
        voci = list(rilievi(audit))
        nc = sum(1 for v in voci if v.tipo == "NC")
        aperte = nc_aperte(audit)
        n_nc += nc
        n_aperte += aperte
        righe.append((audit, len(voci), nc, aperte))

    result.kpis = [
        Kpi("Certificati in vigore", len(in_vigore)),
        Kpi("Scaduti o in scadenza (90 giorni)", len(critici), TONE_WARN if critici else TONE_OK),
        Kpi("Audit esterni nel periodo", len(audit_periodo)),
        Kpi("NC degli enti", n_nc, TONE_WARN if n_nc else TONE_OK),
        Kpi("NC degli enti ancora aperte", n_aperte, TONE_DANGER if n_aperte else TONE_OK),
    ]
    result.columns = ["Data", "Tipo", "Ente / cliente", "Norme", "Stato", "Esito", "Rilievi", "NC", "NC aperte"]
    for audit, n_rilievi, nc, aperte in righe:
        tone = TONE_DANGER if aperte else TONE_OK if audit.stato == AuditEsterno.STATO_CHIUSO else TONE_WARN
        result.add_row([audit.periodo if audit.data_da_definire else d(audit.data_inizio), audit.get_tipo_display(), audit.ente, ", ".join(audit.norme_sigle),
                        audit.get_stato_display(), audit.get_esito_display() or "n/d", n_rilievi, nc, aperte],
                       tone, source=audit)
    result.notes = ["Rilievi e NC sono le voci del Registro OFI MOD.174 originate dall'audit esterno."]
    result.links = links(("Certificazioni e audit esterni", "sistema_gestione:esterni_elenco"))
    return result


register(ReportDef(
    slug="certificazioni-audit-esterni",
    title="Certificazioni e audit esterni",
    area=AREA_QUALITA,
    description="Stato dei certificati e risultati degli audit di enti, clienti e autorità.",
    clausole=(c(ISO_9001, "9.3.2"), c(EN_9100, "9.3.2"), c(ISO_45001, "9.3"), c(ISO_27001, "9.3")),
    builder=_certificazioni_audit_esterni,
    fonte="Sistema di gestione › Certificazioni e audit esterni",
))
