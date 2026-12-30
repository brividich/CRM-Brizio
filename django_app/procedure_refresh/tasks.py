"""Task django-q del modulo procedure_refresh.

``run_sgi_share_check``: watchdog che rileva i documenti SGI **nuovi/aggiornati**
sulla share non ancora importati e apre una Issue **informativa** nella centrale
monitoring. L'import resta un'azione **umana** (``import_sgi_da_share --apply`` +
``index_sgi_documents``): qui si NOTIFICA soltanto. Fail-safe assoluto.

``run_assignment_lifecycle``: motore scadenze della presa visione (ISO 9001/EN
9100, distribuzione controllata). Marca **sempre** OVERDUE le assegnazioni
scadute (stato dei dati, evidenza audit); con i solleciti attivi
(``pr_reminder_attivo``) invia promemoria pre-scadenza, solleciti post-scadenza
e il digest inadempienti ai gestori. Email SEMPRE su ``email_notifica``
dell'anagrafica (mai il campo ``email`` legacy, che è il login).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from django.conf import settings

from core.accounts.portal_links import portal_link

logger = logging.getLogger(__name__)

_CHECK_NAME = "sgi_share_drift"

# Ordine settimana coerente con reminder_config.GIORNI_VALIDI (lun=0 ... dom=6).
_WEEKDAYS = ("lun", "mar", "mer", "gio", "ven", "sab", "dom")


def log_sgi_change(
    *, run_id, azione, document_code, revision_old="", revision_new="", note="", origine="auto"
):
    """Scrive una riga nel log append-only ``SgiSyncLog`` (evidenza dei cambiamenti
    della sync SGI). Fail-safe: non deve mai far fallire la sync."""
    try:
        from procedure_refresh.models import SgiSyncLog

        return SgiSyncLog.objects.create(
            run_id=str(run_id or ""),
            azione=azione,
            document_code=str(document_code or "")[:50],
            revision_old=str(revision_old or "")[:50],
            revision_new=str(revision_new or "")[:50],
            note=str(note or "")[:300],
            origine=origine if origine in ("auto", "manuale") else "auto",
        )
    except Exception:
        logger.exception("log_sgi_change fallito (%s %s)", azione, document_code)
        return None


def _legacy_id_map(user_ids: list[int]) -> dict[int, int]:
    """user.pk -> legacy_user_id (fallback: user.pk stesso). Difensivo."""
    result = {uid: uid for uid in user_ids}
    try:
        from core.models import Profile

        for row in Profile.objects.filter(user_id__in=user_ids).values(
            "user_id", "legacy_user_id"
        ):
            if row["legacy_user_id"]:
                result[row["user_id"]] = int(row["legacy_user_id"])
    except Exception:
        logger.exception("procedure_refresh: lookup Profile fallito")
    return result


def _notification_email_map(user_ids: list[int]) -> dict[int, str]:
    """user.pk -> email di notifica ("" se assente: niente mail, resta la
    Notifica in-app). Risoluzione via anagrafica (``email_notifica``), MAI il
    campo ``email`` legacy che è il login."""
    result: dict[int, str] = {uid: "" for uid in user_ids}
    legacy_map = _legacy_id_map(user_ids)
    try:
        from core.legacy_anagrafica import resolve_notification_email
        from core.legacy_models import AnagraficaDipendente

        legacy_to_user = {v: k for k, v in legacy_map.items()}
        rows = AnagraficaDipendente.objects.filter(
            utente_id__in=set(legacy_map.values())
        ).values("utente_id", "email", "email_notifica")
        for row in rows:
            uid = legacy_to_user.get(row["utente_id"])
            if uid is None:
                continue
            addr = resolve_notification_email(
                email=row.get("email") or "",
                email_notifica=row.get("email_notifica") or "",
            )
            if addr and "@" in addr:
                result[uid] = addr
    except Exception:
        logger.exception("procedure_refresh: risoluzione email_notifica fallita")
    return result


def _has_reminder_event(assignment, kind: str, since=None) -> bool:
    from procedure_refresh.models import ProcedureReadEvent, ReadEventType

    qs = ProcedureReadEvent.objects.filter(
        assignment=assignment,
        event_type=ReadEventType.REMINDER_SENT,
        meta_json__contains=f'"kind": "{kind}"',
    )
    if since is not None:
        qs = qs.filter(event_at__gte=since)
    return qs.exists()


def _log_reminder_event(assignment, kind: str) -> None:
    from procedure_refresh.models import ProcedureReadEvent, ReadEventType

    ProcedureReadEvent.objects.create(
        assignment=assignment,
        event_type=ReadEventType.REMINDER_SENT,
        notes=f"Sollecito automatico ({kind}).",
        meta_json=json.dumps({"kind": kind}),
    )


def _send_reminder_mail(user, email: str, assignments: list, *, subject: str, intro: str) -> bool:
    """Una mail per utente con l'elenco dei documenti. Ritorna True se inviata."""
    if not email:
        return False
    from core.notifiche_prefs import should_notify

    # Rispetta gli interruttori notifiche (admin globale + preferenza utente).
    if not should_notify(tipo="presa_visione", django_user=user):
        return False
    from core.email_utils import send_hub_mail

    lines = [intro, ""]
    for a in assignments:
        doc = a.revision.document
        due = a.due_date.strftime("%d/%m/%Y") if a.due_date else "-"
        lines.append(f"- {doc.code} — {doc.title} (rev. {a.revision.revision_code}, scadenza {due})")
    lines += ["", "Accedi al portale per confermare la presa visione:",
              portal_link("/procedure-refresh/letture/") or "/procedure-refresh/letture/"]
    try:
        send_hub_mail(
            subject,
            "\n".join(lines),
            [email],
            title=subject,
            email_type="Presa Visione",
        )
        return True
    except Exception:
        logger.exception("procedure_refresh: invio sollecito fallito per %s", email)
        return False


def run_assignment_lifecycle(**kwargs) -> dict:
    """Motore scadenze presa visione. Fail-safe: non solleva mai."""
    result: dict = {
        "ok": True,
        "overdue_marked": 0,
        "pre_sent": 0,
        "post_sent": 0,
        "digest_sent": False,
    }
    try:
        from django.utils import timezone

        from core.notifiche import invia_notifica
        from procedure_refresh.models import (
            AssignmentStatus,
            CampaignStatus,
            ProcedureAssignment,
            ProcedureReadEvent,
            ReadEventType,
        )
        from procedure_refresh.reminder_config import get_reminder_config

        today = timezone.localdate()
        pending_statuses = [AssignmentStatus.ASSIGNED, AssignmentStatus.OPENED]

        # ── 1) Marcatura OVERDUE: SEMPRE, anche con solleciti spenti ─────────
        overdue_now = list(
            ProcedureAssignment.objects.filter(
                status__in=pending_statuses,
                campaign__status=CampaignStatus.PUBLISHED,
                due_date__isnull=False,
                due_date__lt=today,
            ).select_related("revision__document")
        )
        for assignment in overdue_now:
            assignment.status = AssignmentStatus.OVERDUE
            assignment.save(update_fields=["status", "updated_at"])
            ProcedureReadEvent.objects.create(
                assignment=assignment,
                event_type=ReadEventType.OVERDUE_MARKED,
                notes="Scadenza superata senza conferma (run_assignment_lifecycle).",
            )
            result["overdue_marked"] += 1

        # Giorni di chiusura: gli stati si aggiornano, promemoria e solleciti aspettano il rientro.
        from automazioni.chiusure import fermo_oggi, giorni_coperti

        if fermo_oggi("pr_assignment_lifecycle"):
            result["chiusura"] = True
            return result

        # ── 1b) CN-SGI: sollecito a chi ha in mano una modifica ferma ────────
        try:
            from procedure_refresh.modifiche import solleciti
            from procedure_refresh.segnalazioni import destinatari_gestori

            from core.models import Profile

            legacy = destinatari_gestori()
            gestori = list(Profile.objects.filter(legacy_user_id__in=legacy).values_list("user_id", flat=True)) if legacy else []
            result["modifiche_sollecitate"] = solleciti(gestori)
        except Exception:
            logger.exception("run_assignment_lifecycle: solleciti delle modifiche CN-SGI falliti")

        cfg = get_reminder_config()
        if not cfg["attivo"]:
            return result

        # ── 2) Promemoria pre-scadenza (una mail per utente per soglia) ─────
        pre_pool = list(
            ProcedureAssignment.objects.filter(
                status__in=pending_statuses,
                campaign__status=CampaignStatus.PUBLISHED,
                due_date__isnull=False,
                due_date__gte=today,
            ).select_related("user", "revision__document", "campaign")
        )
        user_ids = sorted({a.user_id for a in pre_pool})
        email_map = _notification_email_map(user_ids) if user_ids else {}
        legacy_map = _legacy_id_map(user_ids) if user_ids else {}

        # Ogni assegnazione ricade nella soglia piu' stretta che ha gia' raggiunto (es. 6 giorni -> 7,
        # 1 giorno -> 2): se il controllo non e' girato proprio quel giorno il promemoria parte al
        # giro dopo invece di andare perso (audit R2). Una sola mail per soglia, mai due insieme.
        soglie = sorted({int(g) for g in cfg["pre_giorni"] if int(g) >= 0})
        per_soglia: dict[int, dict[int, list]] = {}
        for a in pre_pool:
            giorni = (a.due_date - today).days
            soglia = next((g for g in soglie if giorni <= g), None)
            if soglia is None or _has_reminder_event(a, f"pre{soglia}"):
                continue
            per_soglia.setdefault(soglia, {}).setdefault(a.user_id, []).append(a)

        for soglia in sorted(per_soglia, reverse=True):
            per_user = per_soglia[soglia]
            for uid, items in per_user.items():
                user = items[0].user
                subject = f"Presa visione: {len(items)} documenti in scadenza entro {soglia} giorni"
                sent = _send_reminder_mail(
                    user, email_map.get(uid, ""), items,
                    subject=subject,
                    intro="Hai documenti in presa visione non ancora confermati, in scadenza:",
                )
                invia_notifica(
                    legacy_map.get(uid), "presa_visione",
                    f"{len(items)} documenti in presa visione scadono entro {soglia} giorni.",
                    url_azione="/procedure-refresh/letture/",
                )
                for a in items:
                    _log_reminder_event(a, f"pre{soglia}")
                if sent:
                    result["pre_sent"] += len(items)

        # ── 3) Sollecito post-scadenza (cadenza configurabile) ──────────────
        overdue_pool = list(
            ProcedureAssignment.objects.filter(
                status=AssignmentStatus.OVERDUE,
                campaign__status=CampaignStatus.PUBLISHED,
            ).select_related("user", "revision__document", "campaign")
        )
        cadenza = cfg["post_cadenza_giorni"]
        since = timezone.now() - timezone.timedelta(days=cadenza)
        post_user_ids = sorted({a.user_id for a in overdue_pool})
        if post_user_ids:
            email_map.update(_notification_email_map([u for u in post_user_ids if u not in email_map]))
            legacy_map.update(_legacy_id_map([u for u in post_user_ids if u not in legacy_map]))
        per_user_post: dict[int, list] = {}
        for a in overdue_pool:
            if not _has_reminder_event(a, "post", since=since):
                per_user_post.setdefault(a.user_id, []).append(a)
        for uid, items in per_user_post.items():
            user = items[0].user
            subject = f"Presa visione SCADUTA: {len(items)} documenti da confermare"
            sent = _send_reminder_mail(
                user, email_map.get(uid, ""), items,
                subject=subject,
                intro="Hai documenti in presa visione con scadenza superata, da confermare al più presto:",
            )
            invia_notifica(
                legacy_map.get(uid), "presa_visione",
                f"{len(items)} documenti in presa visione sono scaduti senza conferma.",
                url_azione="/procedure-refresh/?status=overdue",
            )
            for a in items:
                _log_reminder_event(a, "post")
            if sent:
                result["post_sent"] += len(items)

        # ── 4) Digest inadempienti ai gestori ────────────────────────────────
        digest_giorno = cfg["digest_giorno"]
        destinatari = cfg["digest_destinatari"]
        if digest_giorno and destinatari and digest_giorno in {_WEEKDAYS[g.weekday()] for g in giorni_coperti(today)}:
            from core.models import SiteConfig

            last = str(SiteConfig.get("pr_reminder_digest_last", "") or "")
            if last != today.isoformat() and overdue_pool:
                from procedure_refresh.views import _user_department_map

                dep_map = _user_department_map([a.user for a in overdue_pool])
                by_campaign: dict[str, list] = {}
                for a in overdue_pool:
                    by_campaign.setdefault(a.campaign.name, []).append(a)
                lines = ["Assegnazioni di presa visione scadute e non confermate:", ""]
                for camp_name in sorted(by_campaign):
                    lines.append(f"Campagna: {camp_name}")
                    for a in sorted(
                        by_campaign[camp_name],
                        key=lambda x: (dep_map.get(x.user_id, ""), x.user.last_name or x.user.username),
                    ):
                        doc = a.revision.document
                        due = a.due_date.strftime("%d/%m/%Y") if a.due_date else "-"
                        nome = a.user.get_full_name() or a.user.username
                        lines.append(
                            f"- {nome} [{dep_map.get(a.user_id, 'Senza reparto')}] — "
                            f"{doc.code} {doc.title} (scadenza {due})"
                        )
                    lines.append("")
                lines.append(f"Report completo: {portal_link('/procedure-refresh/admin/report/campagna/')}")
                from core.email_utils import send_hub_mail

                try:
                    send_hub_mail(
                        f"Presa visione: {len(overdue_pool)} assegnazioni scadute",
                        "\n".join(lines),
                        destinatari,
                        title="Digest inadempienti presa visione",
                        email_type="Presa Visione",
                    )
                    SiteConfig.set(
                        "pr_reminder_digest_last", today.isoformat(),
                        "Presa visione: data ultimo digest inadempienti inviato.",
                    )
                    result["digest_sent"] = True
                except Exception:
                    logger.exception("procedure_refresh: invio digest gestori fallito")

        return result
    except Exception as exc:  # fail-safe: il motore scadenze non deve rompere il cluster
        logger.exception("run_assignment_lifecycle fallito: %s", exc)
        result.update(ok=False, error=str(exc))
        return result


_AUTO_SYNC_FLAG = "pr_sgi_auto_sync_attivo"
_LAST_SYNC_KEY = "pr_sgi_last_sync"
_ESCLUSI_KEY = "pr_sgi_esclusi"
# Documenti attivi il cui file non è più nella cartella (ultimo controllo): «Da rivedere» li elenca.
MANCANTI_KEY = "pr_sgi_mancanti"
# Nomi file non leggibili già segnalati per mail (per non riscriverli a ogni giro).
_AVVISATI_KEY = "pr_sgi_nomi_avvisati"
# Da dove riprendere la sync troncata dal budget (codice documento).
_RIPRENDI_DA_KEY = "pr_sgi_sync_riprendi_da"
# Il worker django-q chiude il task a 120 s: si resta sotto, il resto al giro dopo.
SGI_SYNC_BUDGET_SECONDI = 90.0
_SGI_SYNC_LOCK = "procedure_refresh:sgi_auto_sync:lock"
_SGI_SYNC_LOCK_TTL = 600


def _ordina_per_priorita(safe: list[dict], riprendi_da: str) -> list[dict]:
    """Prima documenti nuovi e revisioni più recenti; poi gli altri a partire da
    ``riprendi_da`` (giro precedente troncato), ricominciando dall'inizio in coda."""
    prioritari = [i for i in safe if i.get("nuovo") or i.get("aggiornamento_revisione")]
    altri = sorted((i for i in safe if not (i.get("nuovo") or i.get("aggiornamento_revisione"))),
                   key=lambda i: i["code"])
    if riprendi_da:
        altri = [i for i in altri if i["code"] >= riprendi_da] + [i for i in altri if i["code"] < riprendi_da]
    return prioritari + altri


# Quante volte una sync troncata si riaccoda da sola prima di lasciare il resto
# alla notte dopo.
SGI_SYNC_MAX_CATENA = 20


def run_sgi_auto_sync(force: bool = False, reindex: bool = False, origine: str | None = None,
                      catena: int = 0, reindex_pendente: bool = False, **kwargs) -> dict:
    """Sincronizzazione automatica del corpus SGI dalla share (perimetro sicuro).

    Applica soltanto i candidati "safe" (:func:`filter_auto_safe`): documenti nuovi
    o interamente figli dell'import, mai quelli in presa visione o gestiti a mano.
    Dietro flag SiteConfig ``pr_sgi_auto_sync_attivo`` (bypassabile con ``force`` dal
    pulsante admin). Fail-safe: non solleva mai. Salva l'esito in ``pr_sgi_last_sync``.

    ``reindex=True`` innesca a valle il re-index RAG (usato dal pulsante manuale; di
    notte non serve, ci pensa lo schedule delle 03:30).
    """
    result: dict = {
        "ok": True,
        "skipped": False,
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "revisions": 0,
        "excluded": 0,
    }
    from django.core.cache import cache

    try:
        from core.models import SiteConfig

        if not force:
            flag = str(SiteConfig.get(_AUTO_SYNC_FLAG, "") or "").strip().lower()
            if flag not in {"1", "true", "on", "yes"}:
                result.update(skipped=True, reason="pr_sgi_auto_sync_attivo non attivo")
                return result
    except Exception as exc:  # fail-safe assoluto
        logger.exception("run_sgi_auto_sync fallito: %s", exc)
        result.update(ok=False, error=str(exc))
        return result

    # Pulsante e cron non si sovrappongono: due sync in parallelo scriverebbero
    # le stesse revisioni e raddoppierebbero le letture dalla share.
    try:
        preso = bool(cache.add(_SGI_SYNC_LOCK, 1, _SGI_SYNC_LOCK_TTL))
    except Exception:
        logger.warning("run_sgi_auto_sync: lock non disponibile, procedo senza", exc_info=True)
        preso = None
    if preso is False:
        result.update(skipped=True, reason="sincronizzazione già in corso")
        return result
    try:
        result = _sgi_auto_sync(result, force=force, reindex=reindex, origine=origine,
                                reindex_pendente=reindex_pendente)
    finally:
        if preso:
            try:
                cache.delete(_SGI_SYNC_LOCK)
            except Exception:
                logger.warning("run_sgi_auto_sync: rilascio del lock fallito", exc_info=True)

    # Giro troncato dal budget: il seguito si riaccoda subito (lock già rilasciato),
    # con un tetto alla catena; oltre, riprende la notte dopo da `riprendi_da`.
    if result.get("troncato") and catena < SGI_SYNC_MAX_CATENA:
        try:
            from django_q.tasks import async_task

            async_task(
                "procedure_refresh.tasks.run_sgi_auto_sync",
                force=force, reindex=reindex, origine=origine, catena=catena + 1,
                reindex_pendente=bool(result.get("reindex_pendente")),
            )
            result["seguito_accodato"] = True
        except Exception:
            logger.warning("run_sgi_auto_sync: seguito non accodato, riprende al prossimo giro", exc_info=True)
    return result


def _sgi_auto_sync(result: dict, *, force: bool, reindex: bool, origine: str | None,
                   reindex_pendente: bool = False) -> dict:
    import time

    inizio = time.monotonic()
    try:
        from core.models import SiteConfig

        raw_root = str(getattr(settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or "").strip()
        if not raw_root:
            result.update(skipped=True, reason="PROCEDURE_REFRESH_SGI_SHARE_ROOT non impostato")
            return result
        root = Path(raw_root)
        if not root.exists():
            result.update(skipped=True, reason=f"root non raggiungibile: {raw_root}")
            return result

        from procedure_refresh.management.commands.import_sgi_da_share import (
            filter_auto_safe,
            scan_share_candidates,
            upsert_candidate,
        )
        from procedure_refresh.models import ProcedureDocument, SgiSyncAction
        from django.utils import timezone

        candidates, _skipped, _conflicts = scan_share_candidates(root)
        safe, excluded = filter_auto_safe(candidates)
        result["excluded"] = len(excluded)
        # I file lasciati fuori, con il motivo: «Impostazioni» li mostra a chi gestisce.
        try:
            SiteConfig.set(_ESCLUSI_KEY, json.dumps([
                {"code": e.get("code", ""), "file": e.get("file_name", ""), "rev": e.get("revision", ""),
                 "motivo": e.get("motivo_esclusione", "")}
                for e in excluded[:100]
            ]), "CN-SGI: file della cartella non sincronizzati all'ultimo giro, con il motivo.")
        except Exception:
            logger.warning("run_sgi_auto_sync: elenco degli esclusi non salvato", exc_info=True)

        now = timezone.now()
        run_id = now.strftime("%Y%m%d%H%M%S")
        origine_log = origine or ("manuale" if force else "auto")

        da_avvisare: list[dict] = []
        riprendi_da = str(SiteConfig.get(_RIPRENDI_DA_KEY, "") or "").strip()
        ordinati = _ordina_per_priorita(safe, riprendi_da)
        prossimo = ""
        for indice, info in enumerate(ordinati):
            if time.monotonic() - inizio > SGI_SYNC_BUDGET_SECONDI:
                # Budget finito: il giro dopo riparte da qui (i prioritari si
                # rifanno comunque, sono pochi e costano poco se invariati).
                restanti = ordinati[indice:]
                prossimo = next((i["code"] for i in restanti
                                 if not (i.get("nuovo") or i.get("aggiornamento_revisione"))), "")
                result["troncato"] = True
                result["rimanenti"] = len(restanti)
                break
            try:
                # Revisione corrente PRIMA dell'upsert (per il log NUOVA_REVISIONE).
                old_rev = ""
                existing_doc = ProcedureDocument.objects.filter(code=info["code"]).first()
                if existing_doc is not None:
                    cur = existing_doc.current_revision()
                    old_rev = cur.revision_code if cur else ""

                doc_state, rev_created = upsert_candidate(info)
                if doc_state == "created" or rev_created:
                    if nome_da_sistemare(info):
                        da_avvisare.append(info)
                if doc_state == "created":
                    result["created"] += 1
                elif doc_state == "updated":
                    result["updated"] += 1
                elif doc_state == "unchanged":
                    result["unchanged"] += 1
                if rev_created:
                    result["revisions"] += 1

                # Traccia il cambiamento nel log append-only (evidenza ISO + badge).
                if doc_state == "created":
                    log_sgi_change(
                        run_id=run_id, azione=SgiSyncAction.NUOVO_DOC,
                        document_code=info["code"], revision_new=info.get("revision", ""),
                        origine=origine_log,
                    )
                elif rev_created:
                    log_sgi_change(
                        run_id=run_id, azione=SgiSyncAction.NUOVA_REVISIONE,
                        document_code=info["code"], revision_old=old_rev,
                        revision_new=info.get("revision", ""), origine=origine_log,
                    )
            except Exception:
                logger.exception("run_sgi_auto_sync: upsert fallito per %s", info.get("code"))

        try:
            SiteConfig.set(_RIPRENDI_DA_KEY, prossimo,
                           "Presa visione: documento da cui riprendere la sync SGI troncata dal budget.")
        except Exception:
            logger.warning("run_sgi_auto_sync: punto di ripresa non salvato", exc_info=True)

        if da_avvisare:
            result["nomi_avvisati"] = avvisa_nomi_da_sistemare(da_avvisare)

        # Persisti l'esito per la card dashboard.
        payload = {
            "at": now.isoformat(timespec="seconds"),
            "created": result["created"],
            "updated": result["updated"],
            "unchanged": result["unchanged"],
            "revisions": result["revisions"],
            "excluded": result["excluded"],
            "troncato": bool(result.get("troncato")),
            "rimanenti": int(result.get("rimanenti") or 0),
            "forced": bool(force),
        }
        SiteConfig.set(_LAST_SYNC_KEY, json.dumps(payload), "Presa visione: esito ultima sync SGI automatica.")

        # CN-SGI: sezioni e scaffali seguono la share (solo righe nel DB, mai sulla share).
        try:
            from procedure_refresh.libreria import assicura_scaffali

            assicura_scaffali()
        except Exception:
            logger.exception("run_sgi_auto_sync: allineamento scaffali CN-SGI fallito")
        # CN-SGI: le modifiche approvate la cui nuova revisione è arrivata nella cartella diventano «Emessa».
        try:
            from procedure_refresh.modifiche import riconosci_emissioni

            result["modifiche_emesse"] = riconosci_emissioni()
        except Exception:
            logger.exception("run_sgi_auto_sync: riconoscimento delle modifiche emesse fallito")

        changed = result["created"] + result["updated"] + result["revisions"]
        if result.get("troncato"):
            # Estrazione e re-index una volta sola, all'ultimo pezzo della catena.
            result["reindex_pendente"] = bool(reindex_pendente or changed)
            return result
        changed = changed or int(reindex_pendente)
        # Testo persistito (A1): accoda l'estrazione delle revisioni nuove/cambiate,
        # un documento per task; il re-index (se richiesto) parte a fine catena.
        if accoda_estrazione_sgi(reindex=bool(reindex and changed)):
            result["estrazione_accodata"] = True
            return result
        if reindex and changed:
            try:
                from django_q.tasks import async_task

                async_task("ai_assistant.tasks.run_index_sgi_documents")
            except Exception:
                logger.exception("run_sgi_auto_sync: enqueue re-index RAG fallito")
        return result
    except Exception as exc:  # fail-safe assoluto
        logger.exception("run_sgi_auto_sync fallito: %s", exc)
        result.update(ok=False, error=str(exc))
        return result


_ESTRAZIONE_MAX_CODA = 500


def accoda_estrazione_sgi(*, reindex: bool = False) -> bool:
    """Accoda (a catena) l'estrazione del testo delle revisioni da aggiornare.

    Solo con ``SGI_ESTRAZIONE_PERSISTITA_ENABLED``. Ritorna True se ha accodato
    almeno un task. Fail-safe: mai eccezioni.
    """
    if not getattr(settings, "SGI_ESTRAZIONE_PERSISTITA_ENABLED", False):
        return False
    try:
        from procedure_refresh.sgi_testo import revisioni_da_estrarre

        ids = [rev.pk for rev in revisioni_da_estrarre()][:_ESTRAZIONE_MAX_CODA]
        if not ids:
            return False
        from django_q.tasks import async_task

        async_task(
            "procedure_refresh.tasks.run_sgi_estrazione_un_documento",
            ids[0], coda=ids[1:], reindex=reindex,
        )
        return True
    except Exception:
        logger.exception("accoda_estrazione_sgi: accodamento fallito")
        return False


def run_sgi_estrazione_un_documento(revision_id: int, coda: list[int] | None = None, reindex: bool = False, **kwargs) -> dict:
    """Estrae e persiste il testo di UNA revisione, poi accoda la successiva.

    Un documento per task (timeout django-q 120 s, ogni estrazione resta ben sotto i
    90 s). A fine catena accoda il re-index RAG se richiesto. Fail-safe: un errore
    sul documento non interrompe la catena.
    """
    result: dict = {"revision_id": revision_id, "stato": "", "rimanenti": len(coda or [])}
    try:
        if not getattr(settings, "SGI_ESTRAZIONE_PERSISTITA_ENABLED", False):
            result["stato"] = "saltato: SGI_ESTRAZIONE_PERSISTITA_ENABLED spento"
            return result
        from procedure_refresh.models import ProcedureRevision
        from procedure_refresh.sgi_testo import persisti_estrazione

        rev = ProcedureRevision.objects.select_related("document").filter(pk=revision_id).first()
        result["stato"] = persisti_estrazione(rev) if rev is not None else "saltato: revisione inesistente"
    except Exception as exc:
        logger.exception("run_sgi_estrazione_un_documento: errore su revisione %s", revision_id)
        result["stato"] = f"errore: {type(exc).__name__}"
    try:
        from django_q.tasks import async_task

        if coda:
            async_task(
                "procedure_refresh.tasks.run_sgi_estrazione_un_documento",
                coda[0], coda=coda[1:], reindex=reindex,
            )
        elif reindex:
            async_task("ai_assistant.tasks.run_index_sgi_documents")
    except Exception:
        logger.exception("run_sgi_estrazione_un_documento: accodamento successivo fallito")
    return result


def nome_da_sistemare(info: dict) -> str:
    """Perché il nome del file non si legge bene ("" se va bene): niente revisione, oppure
    nome libero senza codice SGI e di nessuna famiglia nota."""
    if info.get("fallback") and not info.get("famiglia"):
        return "nome senza codice SGI"
    if not str(info.get("revision") or "").strip():
        return "nome senza revisione («Rev.N»)"
    return ""


def avvisa_nomi_da_sistemare(infos: list[dict]) -> int:
    """Mail a chi gestisce (destinatari del riepilogo dei solleciti) per i file appena entrati
    con un nome che non si legge bene. Ogni file una volta sola. Ritorna i file segnalati."""
    try:
        from core.email_utils import send_hub_mail
        from core.models import SiteConfig
        from procedure_refresh.reminder_config import get_reminder_config

        destinatari = get_reminder_config().get("digest_destinatari") or []
        if not destinatari:
            return 0
        try:
            gia = set(json.loads(SiteConfig.get(_AVVISATI_KEY, "") or "[]"))
        except (TypeError, ValueError):
            gia = set()
        nuovi = [i for i in infos if i.get("file_name") and i["file_name"] not in gia]
        if not nuovi:
            return 0
        righe = ["Nella cartella SGI sono entrati file con un nome che il portale non legge bene.",
                 "Rinominandoli (codice, «Rev.N», titolo) al controllo successivo entrano corretti.", ""]
        for i in nuovi:
            righe.append(f"- {i['file_name']}: {nome_da_sistemare(i)}")
        righe += ["", "Elenco completo con il nome suggerito:",
                  portal_link("/procedure-refresh/admin/da-rivedere/#nomi") or "/procedure-refresh/admin/da-rivedere/#nomi"]
        oggetto = f"CN-SGI: {len(nuovi)} file con il nome da sistemare"
        send_hub_mail(oggetto, "\n".join(righe), destinatari, title=oggetto, email_type="CN-SGI")
        SiteConfig.set(_AVVISATI_KEY, json.dumps(sorted(gia | {i["file_name"] for i in nuovi})[-2000:]),
                       "CN-SGI: nomi file non leggibili già segnalati per mail.")
        return len(nuovi)
    except Exception:
        logger.exception("avvisa_nomi_da_sistemare: invio fallito")
        return 0


def run_sgi_share_check(**kwargs) -> dict:
    """Confronta la share SGI col DB e apre/risolve una Issue se ci sono documenti
    nuovi o con revisione più alta da importare. Ritorna un riepilogo (per i log/test).
    Non scrive mai sui documenti."""
    result: dict = {"ok": True, "skipped": False, "new": 0, "updated": 0, "missing": 0}
    try:
        raw_root = str(getattr(settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or "").strip()
        if not raw_root:
            result.update(skipped=True, reason="PROCEDURE_REFRESH_SGI_SHARE_ROOT non impostato")
            return result
        root = Path(raw_root)
        if not root.exists():
            result.update(skipped=True, reason=f"root non raggiungibile: {raw_root}")
            return result

        from procedure_refresh.management.commands.import_sgi_da_share import detect_share_drift

        drift = detect_share_drift(root)
        n_new, n_upd = len(drift["new"]), len(drift["updated"])
        missing = drift.get("missing", [])
        n_missing = len(missing)
        result.update(new=n_new, updated=n_upd, missing=n_missing, in_db=drift.get("in_db", 0))
        if drift.get("missing_saltati"):
            result["missing_saltati"] = True
            logger.warning("run_sgi_share_check: %s", drift.get("missing_motivo", ""))

        if not drift.get("missing_saltati"):
            try:
                from core.models import SiteConfig

                SiteConfig.set(MANCANTI_KEY, json.dumps([
                    {"code": m.get("code", ""), "path": (m.get("source_path", "") or "")[:300]} for m in missing[:300]
                ]), "CN-SGI: documenti attivi il cui file non è più nella cartella SGI (ultimo controllo).")
            except Exception:
                logger.warning("run_sgi_share_check: elenco dei mancanti non salvato", exc_info=True)

        # Cataloga a log i documenti spariti (evidenza ISO "prevenire uso di obsoleti"),
        # con dedup: non riscrivere lo stesso codice se già loggato negli ultimi 30 gg.
        if missing:
            try:
                from datetime import timedelta

                from django.utils import timezone

                from procedure_refresh.models import SgiSyncAction, SgiSyncLog

                since = timezone.now() - timedelta(days=30)
                gia_loggati = set(
                    SgiSyncLog.objects.filter(
                        azione=SgiSyncAction.DOC_SPARITO, created_at__gte=since
                    ).values_list("document_code", flat=True)
                )
                run_id = timezone.now().strftime("%Y%m%d%H%M%S")
                for m in missing:
                    if m["code"] in gia_loggati:
                        continue
                    log_sgi_change(
                        run_id=run_id, azione=SgiSyncAction.DOC_SPARITO,
                        document_code=m["code"], revision_old=m.get("revision", ""),
                        note=(m.get("source_path", "") or "")[:300], origine="auto",
                    )
            except Exception:
                logger.exception("run_sgi_share_check: log DOC_SPARITO fallito")

        # Se l'auto-sync è attivo, nuovi/aggiornati "safe" vengono già scritti di
        # notte: la Issue serve solo a segnalare le anomalie residue (documenti spariti
        # e, indirettamente, i casi non-safe che l'auto-sync non tocca).
        from core.models import SiteConfig

        auto_on = str(SiteConfig.get(_AUTO_SYNC_FLAG, "") or "").strip().lower() in {"1", "true", "on", "yes"}

        try:
            from monitoring.models import Issue
            from monitoring.services import (
                open_or_update_issue_from_health_check,
                resolve_health_check_issue,
            )
        except Exception:
            # monitoring non disponibile: il risultato resta nei log, niente Issue.
            logger.info(
                "sgi_share_check: nuovi=%d aggiornati=%d spariti=%d (monitoring assente)",
                n_new, n_upd, n_missing,
            )
            return result

        if n_new or n_upd or n_missing:
            parti = []
            if n_new:
                parti.append(f"{n_new} nuovi")
            if n_upd:
                parti.append(f"{n_upd} aggiornati")
            if n_missing:
                parti.append(f"{n_missing} spariti dalla share")
            sample = ", ".join(d["code"] for d in (drift["new"] + drift["updated"] + drift.get("missing", []))[:10])
            if auto_on:
                azione = (
                    "Auto-sync attivo: i documenti 'safe' vengono importati di notte. "
                    "Verifica i casi residui (spariti/obsoleti o gestiti a mano) e agisci a mano se serve."
                )
            else:
                azione = (
                    "Azione umana: `manage.py import_sgi_da_share --apply` poi `index_sgi_documents`. "
                    "Per i documenti spariti valuta la disattivazione (mai automatica)."
                )
            open_or_update_issue_from_health_check(
                check_name=_CHECK_NAME,
                title=f"SGI: {' + '.join(parti)} sulla share",
                message=f"Anomalie corpus SGI (es.: {sample}). {azione}",
                severity=Issue.Severity.LOW,
                module_name="procedure_refresh",
                extra_json={
                    "new": drift["new"][:50],
                    "updated": drift["updated"][:50],
                    "missing": drift.get("missing", [])[:50],
                    "auto_sync": auto_on,
                },
                notify=False,  # informativo: compare in "Stato sistema", niente email
            )
        elif not drift.get("missing_saltati"):
            # Con un elenco parziale «nessuna anomalia» non è dimostrato: la Issue resta.
            resolve_health_check_issue(
                check_name=_CHECK_NAME,
                summary="Nessuna anomalia sul corpus SGI (share allineata al DB).",
            )
        return result
    except Exception as exc:  # fail-safe: un watchdog non deve mai far rumore in cluster
        logger.warning("run_sgi_share_check fallito: %s", exc)
        result.update(ok=False, error=str(exc))
        return result


_IMPRONTA_KEY = "pr_sgi_impronta_share"
_ULTIMO_CONTROLLO_KEY = "pr_sgi_ultimo_controllo"


def impronta_share(root: Path) -> tuple[str, int]:
    """Impronta leggera della share: percorso, dimensione e data di modifica dei file.

    Nessun file viene aperto né letto: solo l'elenco e gli attributi. Esclude
    ``SUPERATO`` e i lock di Office come l'import. Ritorna ``(impronta, n_file)``.
    """
    import hashlib

    from procedure_refresh.management.commands.import_sgi_da_share import _SUPERATO_RE, _scan_files

    h = hashlib.sha1(usedforsecurity=False)
    n = 0
    for f in _scan_files(root):
        full = str(f)
        if _SUPERATO_RE.search(full):
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        h.update(f"{full}|{st.st_size}|{int(st.st_mtime)};".encode("utf-8", "replace"))
        n += 1
    return h.hexdigest(), n


def run_sgi_controllo_orario(**kwargs) -> dict:
    """Controllo orario della share per CN-SGI: se qualcosa è cambiato, sincronizza.

    Confronta l'impronta leggera (:func:`impronta_share`) con quella salvata; solo se
    è diversa lancia :func:`run_sgi_auto_sync` (stesso perimetro sicuro e stesso flag
    ``pr_sgi_auto_sync_attivo``). La share è solo letta. Fail-safe: non solleva mai.
    """
    result: dict = {"ok": True, "skipped": False, "cambiato": False}
    try:
        from django.utils import timezone

        from core.models import SiteConfig

        flag = str(SiteConfig.get(_AUTO_SYNC_FLAG, "") or "").strip().lower()
        if flag not in {"1", "true", "on", "yes"}:
            result.update(skipped=True, reason="pr_sgi_auto_sync_attivo non attivo")
            return result
        raw_root = str(getattr(settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or "").strip()
        if not raw_root or not Path(raw_root).exists():
            result.update(skipped=True, reason="share non raggiungibile o non impostata")
            return result

        impronta, n_file = impronta_share(Path(raw_root))
        result["file"] = n_file
        precedente = str(SiteConfig.get(_IMPRONTA_KEY, "") or "")
        if impronta != precedente:
            result["cambiato"] = True
            esito = run_sgi_auto_sync(origine="auto")
            result["sync"] = esito
            if esito.get("ok") and not esito.get("skipped"):
                SiteConfig.set(_IMPRONTA_KEY, impronta, "CN-SGI: impronta della share all'ultimo controllo orario.")
        SiteConfig.set(
            _ULTIMO_CONTROLLO_KEY,
            timezone.now().isoformat(timespec="seconds"),
            "CN-SGI: ora dell'ultimo controllo della share.",
        )
        return result
    except Exception as exc:  # fail-safe
        logger.warning("run_sgi_controllo_orario fallito: %s", exc)
        result.update(ok=False, error=str(exc))
        return result


def stato_sincronizzazione() -> dict:
    """Controlli per «Impostazioni»: perché la libreria è (o non è) allineata alla cartella.

    Solo letture del database e un ``exists()`` sulla cartella: nessun file aperto.
    Ritorna ``{"controlli": [{"ok", "titolo", "dettaglio"}], "esclusi": [...]}``.
    """
    from datetime import datetime, timedelta

    from django.utils import timezone

    from core.models import SiteConfig

    controlli = []

    def aggiungi(ok, titolo, dettaglio=""):
        controlli.append({"ok": ok, "titolo": titolo, "dettaglio": dettaglio})

    flag = str(SiteConfig.get(_AUTO_SYNC_FLAG, "") or "").strip().lower() in {"1", "true", "on", "yes"}
    aggiungi(flag, "Sincronizzazione automatica accesa",
             "" if flag else "Spunta «Sincronizzazione automatica attiva» qui sotto: senza, il controllo periodico non importa niente.")
    raw_root = str(getattr(settings, "PROCEDURE_REFRESH_SGI_SHARE_ROOT", "") or "").strip()
    try:
        raggiungibile = bool(raw_root) and Path(raw_root).exists()
    except OSError:
        raggiungibile = False
    aggiungi(raggiungibile, "Cartella SGI raggiungibile dal sito",
             "" if raggiungibile else ("PROCEDURE_REFRESH_SGI_SHARE_ROOT non impostata nel .env." if not raw_root
                                       else "L'account del sito non vede la cartella: servono i permessi di lettura."))
    adesso = timezone.now()
    try:
        from django_q.models import Schedule, Success

        sched = Schedule.objects.filter(name="pr_sgi_controllo_orario").first()
        if sched is None:
            aggiungi(False, "Controllo programmato registrato",
                     "Manca lo schedule pr_sgi_controllo_orario: lancia «manage.py setup_q_schedules» sul server.")
        else:
            prossimo = timezone.localtime(sched.next_run).strftime("%d/%m %H:%M") if sched.next_run else "—"
            aggiungi(True, "Controllo programmato registrato", f"Ogni 15 minuti ({sched.cron}); prossimo alle {prossimo}.")
        recenti = Success.objects.filter(stopped__gte=adesso - timedelta(minutes=45)).exists()
        aggiungi(recenti, "Lavoratore delle attività (qcluster) in funzione",
                 "" if recenti else "Nessuna attività completata negli ultimi 45 minuti: il servizio qcluster sul server va riavviato.")
    except Exception:
        logger.warning("stato_sincronizzazione: django-q non leggibile", exc_info=True)
    raw = str(SiteConfig.get(_ULTIMO_CONTROLLO_KEY, "") or "").strip()
    ultimo = None
    try:
        ultimo = datetime.fromisoformat(raw) if raw else None
        if ultimo is not None and timezone.is_naive(ultimo):
            ultimo = timezone.make_aware(ultimo)
    except ValueError:
        ultimo = None
    if ultimo is None:
        aggiungi(False, "Ultimo controllo della cartella", "Il controllo periodico non è ancora mai partito.")
    else:
        fresco = adesso - ultimo < timedelta(minutes=45)
        aggiungi(fresco, "Ultimo controllo della cartella",
                 timezone.localtime(ultimo).strftime("%d/%m/%Y %H:%M") + ("" if fresco else ": troppo vecchio, il controllo periodico non sta girando."))
    try:
        esclusi = json.loads(SiteConfig.get(_ESCLUSI_KEY, "") or "[]")
    except (ValueError, TypeError):
        esclusi = []
    return {"controlli": controlli, "tutto_ok": all(c["ok"] for c in controlli), "esclusi": esclusi}
