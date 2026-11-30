"""Report area Sicurezza delle informazioni (ISO 27001)."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from ..people import cessati_ids
from ..registry import (
    AREA_IT,
    ISO_27001,
    ISO_9001,
    PERM_BACKUP_INTEGRITA,
    TONE_DANGER,
    TONE_OK,
    TONE_WARN,
    Kpi,
    ReportDef,
    ReportParams,
    ReportResult,
    Tabella,
    c,
    register,
)
from ._common import d, links, pct, scadenza_stato, yes_no

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Inventario asset informatici
# ---------------------------------------------------------------------------


def _inventario_it(params: ReportParams) -> ReportResult:
    from assets.forms import IT_DEVICE_TYPES
    from assets.models import Asset

    result = ReportResult()
    assets = list(
        Asset.objects.filter(asset_type__in=IT_DEVICE_TYPES)
        .exclude(status="RETIRED")
        .order_by("asset_type", "asset_tag")
    )
    per_tipo = defaultdict(int)
    senza_resp = senza_seriale = 0
    result.columns = ["Tag", "Nome", "Tipo", "Marca / modello", "Seriale", "Reparto", "Assegnato a", "Stato"]
    for a in assets:
        per_tipo[a.get_asset_type_display()] += 1
        assegnato = a.assignment_to or ""
        reparto = a.assignment_reparto or a.reparto or ""
        tone = ""
        if not assegnato and not reparto:
            senza_resp += 1
            tone = TONE_WARN
        if not (a.serial_number or "").strip():
            senza_seriale += 1
        result.add_row(
            [a.asset_tag, a.name, a.get_asset_type_display(), " ".join(x for x in (a.manufacturer, a.model) if x),
             a.serial_number, reparto, assegnato, a.get_status_display()],
            tone, source=a
        )
    totale = len(assets)
    result.kpis = [Kpi("Asset IT in inventario", totale)]
    for tipo, n in sorted(per_tipo.items(), key=lambda x: -x[1])[:4]:
        result.kpis.append(Kpi(tipo, n))
    result.kpis += [
        Kpi("Senza assegnatario né reparto", senza_resp, TONE_WARN if senza_resp else TONE_OK),
        Kpi("Senza numero di serie", senza_seriale, TONE_WARN if senza_seriale else ""),
    ]
    result.notes = [
        "Dispositivi IT non dismessi (PC, server, rete, fonia, stampanti, TVCC).",
        "ISO 27001 A.5.9 chiede un inventario con un proprietario per ogni asset: le righe evidenziate ne sono prive.",
    ]
    result.links = links(("Dispositivi IT", "assets:device_list"))
    return result


register(ReportDef(
    slug="inventario-it",
    title="Inventario degli asset informatici",
    area=AREA_IT,
    description="Dispositivi IT in uso con assegnatario, reparto e stato.",
    clausole=(c(ISO_27001, "A.5.9"), c(ISO_27001, "A.5.11"), c(ISO_9001, "7.1.3")),
    builder=_inventario_it,
    usa_periodo=False,
    fonte="Asset › Dispositivi IT",
))


# ---------------------------------------------------------------------------
# Licenze software
# ---------------------------------------------------------------------------


def _licenze(params: ReportParams) -> ReportResult:
    from assets.models import SoftwareLicense

    result = ReportResult()
    licenze = list(SoftwareLicense.objects.filter(is_active=True).order_by("expiry_date", "vendor", "product_name"))
    scadute = in_scad = sature = 0
    result.columns = ["Prodotto", "Fornitore", "Categoria", "Assegnata a", "Posti usati / totali",
                      "Rinnovo", "Scadenza", "Rinnovo automatico", "Stato"]
    for lic in licenze:
        scad = lic.expiry_date or lic.renewal_date
        if scad:
            stato, tone = scadenza_stato(scad, params.today)
        else:
            stato, tone = "Senza scadenza", ""
        if tone == TONE_DANGER:
            scadute += 1
        elif tone == TONE_WARN:
            in_scad += 1
        posti = ""
        if lic.seats_total:
            posti = f"{lic.seats_used or 0} / {lic.seats_total}"
            if (lic.seats_used or 0) > lic.seats_total:
                sature += 1
                stato, tone = "Posti oltre il licenziato", TONE_DANGER
        result.add_row(
            [" ".join(x for x in (lic.product_name, lic.edition) if x), lic.vendor, lic.get_category_display(),
             (lic.assigned_to_display or "").upper() or lic.assigned_reparto, posti, d(lic.renewal_date), d(lic.expiry_date),
             yes_no(lic.auto_renew), stato],
            tone, source=lic
        )
    result.kpis = [
        Kpi("Licenze attive", len(licenze)),
        Kpi("Scadute", scadute, TONE_DANGER if scadute else TONE_OK),
        Kpi("In scadenza 30 gg", in_scad, TONE_WARN if in_scad else ""),
        Kpi("Posti oltre il licenziato", sature, TONE_DANGER if sature else TONE_OK),
    ]
    result.notes = ["ISO 27001 A.5.32: uso del software nel rispetto dei diritti di proprietà intellettuale e delle licenze."]
    result.links = links(("Licenze", "assets:software_license_list"))
    return result


register(ReportDef(
    slug="licenze-software",
    title="Licenze software",
    area=AREA_IT,
    description="Licenze attive, scadenze, posti utilizzati oltre il licenziato.",
    clausole=(c(ISO_27001, "A.5.32"), c(ISO_27001, "A.5.9")),
    builder=_licenze,
    usa_periodo=False,
    fonte="Asset › Licenze",
))


# ---------------------------------------------------------------------------
# Revisione degli accessi
# ---------------------------------------------------------------------------


def _legacy_user_ids_cessati(today) -> set[int]:
    try:
        from core.legacy_models import AnagraficaDipendente

        ids = cessati_ids(today)
        if not ids:
            return set()
        return {
            int(x)
            for x in AnagraficaDipendente.objects.filter(pk__in=ids, utente_id__isnull=False).values_list(
                "utente_id", flat=True
            )
        }
    except Exception:
        logger.warning("revisione accessi: legame utente-dipendente non leggibile", exc_info=True)
        return set()


def _revisione_accessi(params: ReportParams) -> ReportResult:
    from django.contrib.auth import get_user_model

    from core.models import AclDenialEvent, Profile

    result = ReportResult()
    User = get_user_model()
    utenti = list(User.objects.filter(is_active=True).order_by("username"))
    profili = {p.user_id: p for p in Profile.objects.filter(user__in=utenti)}

    twofa: dict[int, bool] = {}
    try:
        from twofa.models import UserTwoFactor

        twofa = {
            row.user_id: bool(row.is_active and (row.method != "totp" or row.totp_confirmed))
            for row in UserTwoFactor.objects.filter(user__in=utenti)
        }
    except Exception:
        logger.warning("revisione accessi: 2FA non leggibile", exc_info=True)

    negati = dict(
        AclDenialEvent.objects.filter(status="open")
        .order_by()
        .values("legacy_user_id")
        .annotate(n=Count("id"))
        .values_list("legacy_user_id", "n")
    )
    cessati_legacy = _legacy_user_ids_cessati(params.today)
    soglia_inattivo = timezone.now() - timedelta(days=90)

    n_2fa = n_inattivi = n_mai = n_cessati = n_super = 0
    result.columns = ["Utente", "Nome", "Ruolo", "Amministratore", "Ultimo accesso", "2FA",
                      "Accessi negati aperti", "Esito"]
    for u in utenti:
        profilo = profili.get(u.id)
        legacy_id = getattr(profilo, "legacy_user_id", None)
        ha_2fa = twofa.get(u.id, False)
        n_2fa += int(ha_2fa)
        n_super += int(u.is_superuser)
        esiti, tone = [], ""
        if legacy_id and int(legacy_id) in cessati_legacy:
            esiti.append("Dipendente cessato con utenza attiva")
            tone = TONE_DANGER
            n_cessati += 1
        if not u.last_login:
            esiti.append("Mai collegato")
            tone = tone or TONE_WARN
            n_mai += 1
        elif u.last_login < soglia_inattivo:
            esiti.append("Inattivo da oltre 90 gg")
            tone = tone or TONE_WARN
            n_inattivi += 1
        if u.is_superuser and not ha_2fa:
            esiti.append("Amministratore senza 2FA")
            tone = TONE_DANGER
        result.add_row(
            [u.username, u.get_full_name(), getattr(profilo, "legacy_ruolo", "") or "",
             yes_no(u.is_superuser or u.is_staff), d(u.last_login), yes_no(ha_2fa),
             negati.get(legacy_id, 0) if legacy_id else 0, "; ".join(esiti) or "OK"],
            tone, source=u
        )
    totale = len(utenti)
    offboarding_chiuse = 0
    try:
        from anagrafica.models import OffboardingPratica

        offboarding_chiuse = OffboardingPratica.objects.filter(
            stato__in=("CHIUSA", "CHIUSA_CON_ECCEZIONI"), closed_at__date__range=(params.date_from, params.date_to)
        ).count()
    except Exception:
        logger.warning("revisione accessi: offboarding non leggibile", exc_info=True)

    result.kpis = [
        Kpi("Utenze attive", totale),
        Kpi("Con 2FA attiva", pct(n_2fa, totale), TONE_OK if totale and n_2fa == totale else TONE_WARN if totale else ""),
        Kpi("Amministratori", n_super),
        Kpi("Cessati con utenza attiva", n_cessati, TONE_DANGER if n_cessati else TONE_OK),
        Kpi("Inattive da oltre 90 gg", n_inattivi, TONE_WARN if n_inattivi else ""),
        Kpi("Mai collegate", n_mai, TONE_WARN if n_mai else ""),
        Kpi("Uscite chiuse nel periodo", offboarding_chiuse),
    ]
    result.notes = [
        "Revisione periodica dei diritti di accesso: da firmare e conservare come evidenza (ISO 27001 A.5.18).",
        "«Cessato» = dipendente con data di cessazione passata e utenza portale ancora attiva (A.6.5, A.5.18).",
        "Accessi negati aperti: richieste di permesso non ancora gestite in Admin › Accessi negati.",
    ]
    result.links = links(("Accessi negati", "admin_portale:accessi_negati"))
    return result


register(ReportDef(
    slug="revisione-accessi",
    title="Revisione degli accessi",
    area=AREA_IT,
    description="Utenze attive, 2FA, inattive, dipendenti cessati con utenza ancora attiva.",
    clausole=(c(ISO_27001, "A.5.15"), c(ISO_27001, "A.5.18"), c(ISO_27001, "A.8.5"), c(ISO_27001, "A.6.5")),
    builder=_revisione_accessi,
    fonte="Utenti, ACL, 2FA, Offboarding",
))


# ---------------------------------------------------------------------------
# Backup, vulnerabilita', rimedi
# ---------------------------------------------------------------------------

_APERTE = ("new", "open", "acknowledged", "in_progress")


def _esito_backup(status: str) -> str:
    s = (status or "").strip().lower()
    if any(k in s for k in ("skip", "saltat")):
        return "saltato"
    if any(k in s for k in ("fail", "error", "errore", "fallit")):
        return "ko"
    if "warn" in s:
        return "warn"
    if any(k in s for k in ("success", "ok", "complet", "riuscit")):
        return "ok"
    return "altro"


def _sicurezza_it(params: ReportParams) -> ReportResult:
    from security.models import BackupJobRecord, SecurityRemediationTicket, SecurityVulnerabilityFinding

    result = ReportResult()
    backup = defaultdict(int)
    for status in BackupJobRecord.objects.filter(
        started_at__date__range=(params.date_from, params.date_to)
    ).values_list("status", flat=True):
        backup[_esito_backup(status)] += 1
    # i lavori saltati (non applicabili) non entrano nel totale né nella percentuale di riusciti
    tot_backup = sum(n for esito, n in backup.items() if esito != "saltato")

    vuln_aperte = SecurityVulnerabilityFinding.objects.filter(status__in=_APERTE)
    per_sev = dict(vuln_aperte.order_by().values("severity").annotate(n=Count("id")).values_list("severity", "n"))
    ticket_aperti = SecurityRemediationTicket.objects.filter(status__in=_APERTE).count()
    ticket_chiusi = SecurityRemediationTicket.objects.filter(
        status__in=("closed", "resolved"), updated_at__date__range=(params.date_from, params.date_to)
    ).count()

    result.columns = ["CVE", "Prodotto", "Gravità", "CVSS", "Dispositivi esposti", "Prima rilevazione", "Giorni aperta", "Stato"]
    for v in vuln_aperte.filter(severity__in=("critical", "high")).order_by("-cvss", "first_seen_at")[:300]:
        giorni = (params.today - timezone.localtime(v.first_seen_at).date()).days if v.first_seen_at else ""
        tone = TONE_DANGER if v.severity == "critical" or (isinstance(giorni, int) and giorni > 30) else TONE_WARN
        result.add_row(
            [v.cve, v.affected_product, v.get_severity_display(), v.cvss if v.cvss is not None else "",
             v.exposed_devices, d(v.first_seen_at), giorni, v.get_status_display()],
            tone, source=v
        )
    result.kpis = [
        Kpi("Backup eseguiti nel periodo", tot_backup),
        Kpi("Backup riusciti", pct(backup["ok"], tot_backup),
            TONE_OK if tot_backup and backup["ok"] * 100 >= tot_backup * 98 else TONE_WARN if tot_backup else ""),
        Kpi("Backup falliti", backup["ko"], TONE_DANGER if backup["ko"] else TONE_OK),
        Kpi("Vulnerabilità critiche aperte", per_sev.get("critical", 0), TONE_DANGER if per_sev.get("critical") else TONE_OK),
        Kpi("Vulnerabilità alte aperte", per_sev.get("high", 0), TONE_WARN if per_sev.get("high") else ""),
        Kpi("Ticket di rimedio aperti", ticket_aperti),
        Kpi("Ticket chiusi nel periodo", ticket_chiusi),
    ]
    result.notes = [
        "Fonti: report acquisiti dal Security Center (job di backup, vulnerabilità da EDR/scanner, ticket di rimedio).",
        "Righe: vulnerabilità critiche e alte ancora aperte (massimo 300, per CVSS decrescente).",
    ]
    result.links = links(("Security Center", "security:dashboard"))
    return result


register(ReportDef(
    slug="sicurezza-it",
    title="Backup, vulnerabilità e rimedi",
    area=AREA_IT,
    description="Esito dei backup, vulnerabilità critiche/alte aperte, ticket di rimedio.",
    clausole=(c(ISO_27001, "A.8.13"), c(ISO_27001, "A.8.8"), c(ISO_27001, "A.5.26"), c(ISO_27001, "9.1")),
    builder=_sicurezza_it,
    fonte="Security Center",
))


# ---------------------------------------------------------------------------
# Backup e integrità del portale (motore hub_backup: non i backup dei PC del SOC)
# ---------------------------------------------------------------------------

_BK_MAX_RIGHE = 1000
_BK_RPO_OK_H, _BK_RPO_WARN_H = 26, 50


def _bk_durata(secondi) -> str:
    if secondi is None:
        return ""
    secondi = int(round(float(secondi)))
    if secondi < 60:
        return f"{secondi} s"
    if secondi < 3600:
        return f"{secondi // 60} min {secondi % 60:02d} s"
    return f"{secondi // 3600} h {secondi % 3600 // 60:02d} min"


def _bk_dimensione(n) -> str:
    n = int(n or 0)
    if n <= 0:
        return ""
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB".replace(".", ",")
    return f"{n / 1024 ** 2:.1f} MB".replace(".", ",")


def _bk_quando(value) -> str:
    return timezone.localtime(value).strftime("%d/%m/%Y %H:%M") if value else ""


def _bk_secondi(inizio, fine):
    return (fine - inizio).total_seconds() if inizio and fine else None


def _bk_intervallo(params: ReportParams):
    from datetime import datetime, time

    tz = timezone.get_current_timezone()
    da = timezone.make_aware(datetime.combine(params.date_from, time.min), tz)
    a = timezone.make_aware(datetime.combine(params.date_to + timedelta(days=1), time.min), tz)
    return da, a


def rpo_effettivo_ore(punti: list, da, a) -> float | None:
    """Intervallo massimo, in ore, senza una copia riuscita del database nel periodo.

    ``punti`` sono gli istanti di fine delle copie riuscite (FULL e LOG). Contano anche
    l'attesa dall'inizio del periodo alla prima copia e dall'ultima alla fine (o ad adesso,
    se il periodo non è ancora chiuso). ``None`` se nel periodo non c'è nessuna copia.
    """
    punti = sorted(p for p in punti if p is not None)
    if not punti:
        return None
    fine = min(a, timezone.now())
    estremi = [da, *punti, max(fine, punti[-1])]
    return max((b - x).total_seconds() for x, b in zip(estremi, estremi[1:])) / 3600


def _backup_integrita(params: ReportParams) -> ReportResult:
    from django.conf import settings

    from core import db_diagnostics
    from monitoring.models import BackupRun, DbIntegrityCheck, Issue, RestoreDrill

    result = ReportResult(detail_title="Esecuzioni")
    da, a = _bk_intervallo(params)
    K, S = BackupRun.Kind, BackupRun.Status
    riuscite = (S.OK, S.WARNING)
    runs = list(BackupRun.objects.filter(started_at__gte=da, started_at__lt=a).order_by("-started_at", "-id"))

    # -- copie: RPO effettivo e successo per tipo ---------------------------------
    punti = [r.finished_at or r.started_at for r in runs if r.kind in (K.FULL, K.LOG) and r.status in riuscite]
    rpo = rpo_effettivo_ore(punti, da, a)
    if rpo is None:
        result.kpis.append(Kpi("RPO effettivo nel periodo", "n/d", TONE_DANGER,
                               "nessuna copia riuscita del database nel periodo"))
    else:
        tone = TONE_OK if rpo <= _BK_RPO_OK_H else TONE_WARN if rpo <= _BK_RPO_WARN_H else TONE_DANGER
        result.kpis.append(Kpi("RPO effettivo nel periodo", f"{rpo:.1f} h".replace(".", ","), tone,
                               "intervallo massimo senza una copia riuscita del database"))
    for kind in (K.FULL, K.FILES, K.HOST, K.OFFSITE):
        del_tipo = [r for r in runs if r.kind == kind and r.status not in (S.SKIPPED, S.RUNNING)]
        ok = sum(1 for r in del_tipo if r.status in riuscite)
        avvisi = sum(1 for r in del_tipo if r.status == S.WARNING)
        ultimo = next((r for r in runs if r.kind == kind and r.status != S.RUNNING), None)
        if not del_tipo:
            tone = TONE_DANGER if kind == K.FULL else TONE_WARN
            hint = (f"ultimo: {ultimo.get_status_display()} {_bk_quando(ultimo.started_at)}" if ultimo
                    else "nessuna esecuzione nel periodo")
        else:
            falliti = len(del_tipo) - ok
            tone = TONE_DANGER if del_tipo[0].status == S.FAILED else TONE_WARN if falliti or avvisi else TONE_OK
            hint = (f"{ok} su {len(del_tipo)}" + (f", {avvisi} con avvisi" if avvisi else "")
                    + f" · ultimo: {del_tipo[0].get_status_display()} {_bk_quando(del_tipo[0].started_at)}")
        result.kpis.append(Kpi(f"{kind.label}: riusciti", pct(ok, len(del_tipo)), tone, hint))

    # -- prove di ripristino ---------------------------------------------------
    drills = list(RestoreDrill.objects.filter(started_at__gte=da, started_at__lt=a).order_by("-started_at", "-id"))
    chiusi = [x for x in drills if x.status != RestoreDrill.Status.RUNNING]
    falliti = sum(1 for x in chiusi if x.status == RestoreDrill.Status.FAILED)
    con_avvisi = sum(1 for x in chiusi if x.status == RestoreDrill.Status.WARNING)
    result.kpis.append(Kpi(
        "Prove di ripristino", len(chiusi),
        TONE_DANGER if falliti else TONE_WARN if con_avvisi or not chiusi else TONE_OK,
        f"{len(chiusi) - falliti - con_avvisi} OK, {con_avvisi} con avvisi, {falliti} fallite" if chiusi
        else "nessuna prova nel periodo",
    ))
    rto = [x.rto_seconds for x in chiusi if x.rto_seconds]
    result.kpis.append(Kpi(
        "RTO database min / medio / max",
        " / ".join(_bk_durata(v) for v in (min(rto), sum(rto) / len(rto), max(rto))) if rto else "n/d",
        hint="tempo di ripristino misurato dalle prove" if rto else "nessuna prova con tempo misurato",
    ))
    tab_drill = Tabella("Prove di ripristino", ["Data", "Esito", "Set FULL", "Punto ripristinato", "RTO database", "Nota"],
                        empty="Nessuna prova di ripristino nel periodo.")
    for x in drills:
        tab_drill.add_row(
            [_bk_quando(x.started_at), x.get_status_display(), x.full_set_id, _bk_quando(x.point_in_time),
             _bk_durata(x.rto_seconds), (x.error or "")[:300]],
            TONE_DANGER if x.status == RestoreDrill.Status.FAILED
            else TONE_WARN if x.status == RestoreDrill.Status.WARNING else "",
        )

    # -- integrità (DBCC CHECKDB) ------------------------------------------------
    ultimo_check = DbIntegrityCheck.objects.filter(checked_at__lt=a).order_by("-checked_at", "-id").first()
    if ultimo_check is None:
        result.kpis.append(Kpi("Ultimo controllo di integrità", "mai", TONE_DANGER, "nessun CHECKDB registrato"))
    else:
        result.kpis.append(Kpi(
            "Ultimo controllo di integrità", d(ultimo_check.checked_at),
            TONE_DANGER if ultimo_check.status == DbIntegrityCheck.Status.FAILED else TONE_OK,
            f"{ultimo_check.get_mode_display()} · {ultimo_check.get_source_display()} · "
            f"{ultimo_check.get_status_display()}",
        ))
    tab_check = Tabella("Controlli di integrità", ["Data", "Database", "Eseguito su", "Modalità", "Esito", "Durata", "Errore"],
                        empty="Nessun controllo di integrità nel periodo.")
    for ck in DbIntegrityCheck.objects.filter(checked_at__gte=da, checked_at__lt=a).order_by("-checked_at", "-id"):
        tab_check.add_row(
            [_bk_quando(ck.checked_at), ck.database, ck.get_source_display(), ck.get_mode_display(),
             ck.get_status_display(), _bk_durata(ck.duration_s), (ck.error or "")[:300]],
            TONE_DANGER if ck.status == DbIntegrityCheck.Status.FAILED else "",
        )

    # -- crescita, capacità, tabelle più grandi ---------------------------------
    full_ok = [r for r in reversed(runs) if r.kind == K.FULL and r.status in riuscite and r.bytes]
    if len(full_ok) >= 2:
        delta = full_ok[-1].bytes - full_ok[0].bytes
        result.kpis.append(Kpi(
            "Crescita del backup completo", ("+" if delta >= 0 else "−") + (_bk_dimensione(abs(delta)) or "0 MB"),
            TONE_WARN if delta > full_ok[0].bytes * 0.25 else "",
            f"da {_bk_dimensione(full_ok[0].bytes)} a {_bk_dimensione(full_ok[-1].bytes)}",
        ))
    else:
        result.kpis.append(Kpi("Crescita del backup completo", "n/d", hint="servono due backup completi nel periodo"))
    capacity, growth, tabelle_db = {"supported": False}, {}, []
    try:
        capacity = db_diagnostics.server_capacity()
        growth = db_diagnostics.audit_growth(days=7, months=1, top=0)
        tabelle_db = db_diagnostics.top_tables(10)
    except Exception:
        logger.warning("report backup: diagnostica del database non leggibile", exc_info=True)
    if capacity.get("supported"):
        limite = capacity.get("limit_mb")
        result.kpis.append(Kpi(
            "Dati nel database", f"{capacity['data_used_mb'] / 1024:.1f} GB".replace(".", ","),
            {"critical": TONE_DANGER, "warning": TONE_WARN}.get(capacity.get("level"), ""),
            f"{capacity['used_pct']}% del limite di {limite} MB" if limite and capacity.get("used_pct") is not None
            else "nessun limite di edizione",
        ))
        giorni = db_diagnostics.saturation_forecast(capacity, growth).get("days_to_limit")
        result.kpis.append(Kpi(
            "Previsione di saturazione", f"{giorni} gg" if giorni is not None else "nessuna",
            TONE_DANGER if giorni is not None and giorni < 60 else TONE_WARN if giorni is not None and giorni < 180 else "",
            "al ritmo di crescita degli ultimi 7 giorni" if giorni is not None
            else ("l'edizione non ha un limite di dimensione" if not limite else "crescita non misurabile"),
        ))
    else:
        result.kpis.append(Kpi("Dati nel database", "n/d", hint="misura disponibile solo su SQL Server"))
    if growth.get("daily_mb") is not None:
        result.kpis.append(Kpi("Registro di audit: crescita", f"{growth['daily_mb']} MB/giorno".replace(".", ","),
                               hint="media degli ultimi 7 giorni"))
    tab_tabelle = Tabella("Le 10 tabelle più grandi", ["Tabella", "Righe", "MB"],
                          empty="Dimensioni delle tabelle disponibili solo su SQL Server.")
    for t in tabelle_db:
        tab_tabelle.add_row([t["tabella"], t["righe"], t["mb"]])

    # -- manutenzione DB -------------------------------------------------------
    tab_manut = Tabella("Manutenzione del database",
                        ["Data", "Esito", "Durata", "Indici riorganizzati", "Indici ricostruiti", "Statistiche", "Errori"],
                        empty="Nessuna manutenzione nel periodo.")
    n_manut, indici, durate = 0, 0, []
    for r in runs:
        if r.kind != K.MAINTENANCE:
            continue
        m = r.manifest if isinstance(r.manifest, dict) else {}
        secondi = m.get("secondi") if m.get("secondi") is not None else _bk_secondi(r.started_at, r.finished_at)
        if r.status in riuscite:
            n_manut += 1
            indici += (m.get("indici_riorganizzati") or 0) + (m.get("indici_ricostruiti") or 0)
            if secondi is not None:
                durate.append(float(secondi))
        tab_manut.add_row(
            [_bk_quando(r.started_at), r.get_status_display(), _bk_durata(secondi), m.get("indici_riorganizzati", 0),
             m.get("indici_ricostruiti", 0), m.get("statistiche", 0), len(m.get("errori") or [])],
            TONE_DANGER if r.status == S.FAILED else TONE_WARN if r.status == S.WARNING else "",
        )
    if n_manut:
        hint = f"{n_manut} esecuzion{'e' if n_manut == 1 else 'i'}"
        if durate:
            hint += f", durata media {_bk_durata(sum(durate) / len(durate))}"
        result.kpis.append(Kpi("Manutenzione DB: indici trattati", indici, hint=hint))
    else:
        result.kpis.append(Kpi("Manutenzione DB: indici trattati", "n/d", TONE_WARN,
                               "nessuna manutenzione riuscita nel periodo"))

    # -- anomalie del periodo (issue aperte dai controlli di backup) -----------
    aperte_stati = (Issue.Status.NEW, Issue.Status.TRIAGE, Issue.Status.IN_PROGRESS)
    anomalie = list(Issue.objects.filter(current_url__startswith="check:backup_", first_seen_at__lt=a,
                                         last_seen_at__gte=da).order_by("-last_seen_at", "-id"))
    ancora_aperte = sum(1 for i in anomalie if i.status in aperte_stati)
    result.kpis.append(Kpi("Anomalie nel periodo", len(anomalie),
                           TONE_DANGER if ancora_aperte else TONE_OK,
                           f"{ancora_aperte} ancora aperte" if anomalie else "nessuna segnalazione dai controlli"))
    tab_anomalie = Tabella("Anomalie del periodo",
                           ["Codice", "Anomalia", "Gravità", "Stato", "Prima rilevazione", "Ultima rilevazione", "Volte"],
                           empty="Nessuna anomalia segnalata dai controlli di backup nel periodo.")
    for i in anomalie:
        tab_anomalie.add_row(
            [i.code, i.title, i.get_severity_display(), i.get_status_display(), _bk_quando(i.first_seen_at),
             _bk_quando(i.last_seen_at), i.occurrences_count],
            (TONE_DANGER if i.severity in (Issue.Severity.HIGH, Issue.Severity.CRITICAL) else TONE_WARN)
            if i.status in aperte_stati else "",
        )

    # -- conservazione ---------------------------------------------------------
    result.kpis.append(Kpi(
        "Conservazione delle copie",
        f"{getattr(settings, 'BACKUP_KEEP_DAILY', 14)} g / {getattr(settings, 'BACKUP_KEEP_WEEKLY', 8)} sett / "
        f"{getattr(settings, 'BACKUP_KEEP_MONTHLY', 12)} mesi",
        hint=f"giornaliere / settimanali / mensili · log {getattr(settings, 'BACKUP_KEEP_LOG_DAYS', 14)} giorni",
    ))

    # -- controlli al momento del report (stato su file, nessuna chiamata al provider) --
    tab_stato = Tabella("Controlli al momento del report", ["Controllo", "Livello", "Messaggio"],
                        empty="Stato dei controlli non leggibile: destinazione dei backup non configurata.")
    try:
        from core.backup_engine import doctor
        from core.backup_engine.config import load_config

        livelli = {"ok": "OK", "info": "Informazione", "warning": "Avviso", "critical": "Critico"}
        for ck in doctor.freshness(load_config()):
            tab_stato.add_row([ck["check"], livelli.get(ck["level"], ck["level"]), ck["message"]],
                              {"critical": TONE_DANGER, "warning": TONE_WARN}.get(ck["level"], ""))
    except Exception:
        logger.info("report backup: stato dei controlli non leggibile", exc_info=True)

    # -- tabella principale: una riga per esecuzione ---------------------------
    result.columns = ["Inizio", "Tipo", "Database", "Esito", "Durata", "Dimensione", "Verifica", "Set", "Nota"]
    saltate = sum(1 for r in runs if r.status == S.SKIPPED)
    elencate = [r for r in runs if r.status != S.SKIPPED]
    for r in elencate[:_BK_MAX_RIGHE]:
        result.add_row(
            [_bk_quando(r.started_at), r.get_kind_display(), r.database, r.get_status_display(),
             _bk_durata(_bk_secondi(r.started_at, r.finished_at)), _bk_dimensione(r.bytes), r.verify_status,
             r.set_id, (r.error or "")[:300]],
            TONE_DANGER if r.status == S.FAILED else TONE_WARN if r.status == S.WARNING else "",
            key=f"monitoring.backuprun:{r.pk}",
        )
    result.tabelle = [tab_drill, tab_check, tab_manut, tab_anomalie, tab_tabelle, tab_stato]

    result.notes = [
        "Backup del portale NOVICROM HUB (database, file, fotografia della macchina, copia fuori sede): "
        "i backup dei PC stanno nel report «Backup, vulnerabilità e rimedi».",
        "RPO effettivo: intervallo più lungo, nel periodo, senza una copia riuscita del database (completa o del log). "
        f"Verde fino a {_BK_RPO_OK_H} ore, giallo fino a {_BK_RPO_WARN_H}.",
        "Percentuali di successo: esecuzioni riuscite (anche con avvisi) sul totale; le esecuzioni saltate perché "
        "non applicabili e quelle ancora in corso non entrano nel conto.",
    ]
    if saltate:
        result.notes.append(f"Esecuzioni: non sono elencate le {saltate} saltate perché non applicabili.")
    if len(elencate) > _BK_MAX_RIGHE:
        result.notes.append(
            f"Esecuzioni: elencate le {_BK_MAX_RIGHE} più recenti su {len(elencate)}; restringi il periodo per vederle tutte."
        )
    result.links = links(("Backup e ripristino", "monitoring_admin:backup_status"))
    return result


register(ReportDef(
    slug="backup-integrita",
    title="Backup e integrità",
    area=AREA_IT,
    description="Copie del portale, prove di ripristino, integrità e manutenzione del database, anomalie.",
    clausole=(c(ISO_27001, "A.8.13"), c(ISO_27001, "A.8.14"), c(ISO_27001, "A.5.30"), c(ISO_27001, "9.1")),
    builder=_backup_integrita,
    fonte="Centrale di comando › Backup e ripristino",
    permesso=PERM_BACKUP_INTEGRITA,
    giorni_default=30,
))


# ---------------------------------------------------------------------------
# Dichiarazione di applicabilità (dal modulo Sistema di gestione, se installato)
# ---------------------------------------------------------------------------


def _dichiarazione_applicabilita(params: ReportParams) -> ReportResult:
    from sistema_gestione.exports import kpi_revisione
    from sistema_gestione.models import ThreatIntelligence
    from sistema_gestione.services.soa import revisione_di_lavoro, revisione_in_vigore

    result = ReportResult()
    revisione = revisione_in_vigore()
    lavoro = revisione_di_lavoro()
    result.links = links(("Dichiarazione di applicabilità", "sistema_gestione:soa"),
                         ("Registro threat intelligence", "sistema_gestione:threat_intelligence"))
    ti = ThreatIntelligence.objects.filter(data__range=(params.date_from, params.date_to)).count()
    result.columns = ["Controllo", "Titolo", "Applicato", "Azione", "Responsabile", "Scadenza", "Stato"]
    if revisione is None:
        result.kpis = [
            Kpi("Revisione in vigore", "nessuna", TONE_DANGER),
            Kpi("Attività di threat intelligence nel periodo", ti),
        ]
        result.notes = ["Nessuna Dichiarazione di applicabilità approvata nel portale."]
        return result

    giorni = (params.today - timezone.localtime(revisione.approvata_il).date()).days if revisione.approvata_il else None
    result.kpis = [
        Kpi("Revisione in vigore", f"Rev.{revisione.numero}", hint=f"approvata {d(revisione.approvata_il)}"),
        *kpi_revisione(revisione, params.today)[1:],
        Kpi("Giorni dall'ultima approvazione", giorni if giorni is not None else "n/d",
            TONE_WARN if giorni is not None and giorni > 365 else ""),
        Kpi("Attività di threat intelligence nel periodo", ti, TONE_WARN if not ti else ""),
    ]
    for voce in revisione.voci.select_related("controllo"):
        if voce.livello == 4 and not voce.ha_azione_aperta:
            continue
        if voce.livello == 0:
            continue
        scaduta = voce.azione_scaduta(params.today)
        stato = "Azione scaduta" if scaduta else ("Azione pianificata" if voce.ha_azione_aperta else "Senza azione")
        tone = TONE_DANGER if scaduta else (TONE_WARN if not voce.ha_azione_aperta else "")
        result.add_row(
            [voce.controllo.codice, voce.controllo.titolo, voce.livello, voce.azione, voce.responsabile,
             d(voce.scadenza), stato],
            tone, source=voce
        )
    result.notes = [
        "Righe: controlli applicati in parte (livello 1-3) o con un'azione del piano di trattamento aperta.",
        "«Senza azione» = controllo non pienamente applicato senza un'azione pianificata: da motivare o trattare.",
        "La SoA va riesaminata almeno una volta l'anno (MOD.165, Manuale ISMS §6.1.3).",
    ]
    if lavoro is not None:
        result.notes.append(f"In lavorazione la Rev.{lavoro.numero} ({lavoro.get_stato_display().lower()}).")
    return result


try:
    from django.apps import apps as _apps

    if _apps.is_installed("sistema_gestione"):
        register(ReportDef(
            slug="dichiarazione-applicabilita",
            title="Dichiarazione di applicabilità (SoA)",
            area=AREA_IT,
            description="Stato dei 93 controlli ISO/IEC 27001, piano di trattamento, riesame annuale.",
            clausole=(c(ISO_27001, "6.1.3 d)"), c(ISO_27001, "6.1.3 e)"), c(ISO_27001, "A.5.7")),
            builder=_dichiarazione_applicabilita,
            fonte="Sistema di gestione › SoA (MOD.165)",
        ))
except Exception:  # pragma: no cover - app non disponibile
    logger.warning("report SoA non registrato", exc_info=True)
