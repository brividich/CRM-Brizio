"""Task periodici django-q2 del modulo anagrafica.

Registrati in modo idempotente da ``automazioni.schedules`` /
``setup_q_schedules``. Non avviare task qui: usare il management command.
"""
from __future__ import annotations

import logging

from core.blocco_lavori import MARGINE_SECONDI, un_solo_alla_volta

logger = logging.getLogger(__name__)

# Timeout django-q della compressione video (anagrafica/services/elearning_video.accoda_compressione).
TIMEOUT_COMPRESSIONE_VIDEO = 3600


def run_attiva_assegnazioni_programmate() -> dict:
    """Applica gli spostamenti organizzativi la cui decorrenza è arrivata.

    Uno spostamento registrato con data futura resta *programmato*: il portale
    continua a vedere reparto/mansione vecchi finché questo task, la mattina
    della decorrenza, non allinea i campi vivi del dipendente.

    Idempotente (salta le assegnazioni già attivate) e resiliente: un errore su
    una persona non blocca le altre, così un dato sporco non ferma tutti gli
    spostamenti del giorno.
    """
    from .services.assegnazioni import attiva_programmate_scadute

    try:
        esito = attiva_programmate_scadute()
        if esito["attivate"] or esito["errori"]:
            logger.info(
                "run_attiva_assegnazioni_programmate: %s attivate, %s errori",
                esito["attivate"], esito["errori"],
            )
        return esito
    except Exception:
        logger.exception("run_attiva_assegnazioni_programmate: eccezione inattesa")
        raise


def run_idoneita_digest(only_ko: bool = False) -> dict:
    """Digest "idoneità alla mansione" (non idonei / con riserve) per RSPP /
    medico competente / HR.

    Wrappa il management command ``send_idoneita_digest``. È **fail-safe**: se non
    ci sono destinatari configurati (``SiteConfig.idoneita_reminder_emails``) il
    comando non invia nulla e lo schedule resta un no-op, quindi è sicuro tenerlo
    sempre attivo. Privacy: nessun dato clinico (vedi il management command).
    """
    from django.core.management import call_command

    try:
        call_command("send_idoneita_digest", only_ko=only_ko, verbosity=0)
        return {"ok": True, "only_ko": bool(only_ko)}
    except Exception:
        logger.exception("run_idoneita_digest: eccezione inattesa")
        raise


def run_formazione_session_reminders(days: list | None = None) -> dict:
    """Promemoria email + invito calendario (.ics) per le sessioni formative imminenti.

    Wrappa il management command ``send_formazione_session_reminders`` (default T-7 e
    T-1). Fail-safe: senza email di notifica l'iscritto riceve solo la notifica in-app.
    """
    from django.core.management import call_command

    try:
        kwargs = {"verbosity": 0}
        if days:
            kwargs["days"] = list(days)
        call_command("send_formazione_session_reminders", **kwargs)
        return {"ok": True, "days": list(days) if days else [7, 1]}
    except Exception:
        logger.exception("run_formazione_session_reminders: eccezione inattesa")
        raise


def run_ricalcolo_scadenze() -> dict:
    """Ricalcolo notturno delle scadenze HR dal motore unico (formazione + visite).

    Senza questo la cache ``TrainingDeadline`` restava ferma all'ultimo ricalcolo
    manuale: scadenzario, KPI e promemoria del mattino mostravano stati vecchi.
    """
    from anagrafica.services.cambio_mansione import aggiorna_piani
    from anagrafica.services.onboarding import aggiorna_pratiche
    from anagrafica.services.scadenze import ricalcola_tutto

    try:
        # Prima le scadenze, poi i piani dei cambi mansione e le pratiche di
        # onboarding: un corso o una visita appena registrati chiudono da soli
        # l'adempimento o la voce corrispondente.
        esito = {"ok": True, **ricalcola_tutto(), "piani_cambio_mansione": aggiorna_piani(),
                 "pratiche_onboarding": aggiorna_pratiche()}
    except Exception:
        logger.exception("run_ricalcolo_scadenze: eccezione inattesa")
        raise
    try:
        from anagrafica.services.copertura_reparti import salva_mese

        esito["copertura_mese"] = salva_mese()
    except Exception:  # l'andamento è un di più: non fa fallire il ricalcolo delle scadenze
        logger.exception("run_ricalcolo_scadenze: andamento della copertura non salvato")
    return esito


def run_visite_expiry_reminders(days: int = 60) -> dict:
    """Reminder visite mediche scadute/in scadenza (digest HR + notifica al dipendente).

    Wrappa ``send_visite_expiry_reminders``. **Fail-safe**: senza destinatari
    configurati (``SiteConfig.visite_reminder_emails``) è un no-op, quindi sicuro
    da tenere sempre attivo.
    """
    from django.core.management import call_command

    try:
        call_command("send_visite_expiry_reminders", days=days, verbosity=0)
        return {"ok": True, "days": int(days)}
    except Exception:
        logger.exception("run_visite_expiry_reminders: eccezione inattesa")
        raise


def run_contratti_expiry_reminders(days: int = 60, prova_days: int = 15) -> dict:
    """Reminder contratti a termine + periodi di prova in scadenza (digest HR).

    Wrappa ``send_contratti_expiry_reminders``. **Fail-safe**: senza destinatari
    (``SiteConfig.contratti_reminder_emails``) è un no-op.
    """
    from django.core.management import call_command

    try:
        call_command("send_contratti_expiry_reminders", days=days,
                     prova_days=prova_days, verbosity=0)
        return {"ok": True, "days": int(days), "prova_days": int(prova_days)}
    except Exception:
        logger.exception("run_contratti_expiry_reminders: eccezione inattesa")
        raise


def run_formazione_audit_digest(days: int = 90) -> dict:
    """Digest trimestrale formazione (abilitazioni in scadenza) per audit ISO.

    Wrappa ``send_formazione_audit_digest``. **Fail-safe** (no-op senza destinatari).
    NB: i destinatari attuali sono ADMINS/superuser finché non si configura una
    fonte HR/RSPP dedicata (vedi il management command).
    """
    from django.core.management import call_command

    try:
        call_command("send_formazione_audit_digest", days=days, verbosity=0)
        return {"ok": True, "days": int(days)}
    except Exception:
        logger.exception("run_formazione_audit_digest: eccezione inattesa")
        raise


def run_visite_mediche_digest(days: int = 60) -> dict:
    """Digest mensile visite mediche in scadenza (HR).

    Wrappa ``send_visite_mediche_digest``. **Fail-safe**. È in parte ridondante con
    ``run_visite_expiry_reminders`` (disattivabile dalla Centrale di comando);
    destinatari attuali = ADMINS/superuser.
    """
    from django.core.management import call_command

    try:
        call_command("send_visite_mediche_digest", days=days, verbosity=0)
        return {"ok": True, "days": int(days)}
    except Exception:
        logger.exception("run_visite_mediche_digest: eccezione inattesa")
        raise


def run_elearning_import(job_id: int) -> dict:
    """Import di slide da PowerPoint/PDF accodato dall'autore (vedi ``elearning_import.esegui_import``)."""
    from anagrafica.services.elearning_import import esegui_import
    return esegui_import(job_id)


@un_solo_alla_volta(lambda slide_id, *a, **k: f"comprimi_video_slide:{slide_id}",
                    TIMEOUT_COMPRESSIONE_VIDEO + MARGINE_SECONDI, "Compressione del video di questa slide")
def run_comprimi_video_slide(slide_id: int) -> dict:
    """Compressione in background del video di una slide (ffmpeg, se presente sul server)."""
    from anagrafica.services.elearning_video import comprimi_slide, pulisci_vecchi
    pulisci_vecchi()
    return comprimi_slide(slide_id)


def run_elearning_reminders() -> dict:
    """Promemoria micro-corsi e-learning non completati (digest HR + notifica in-app).

    Wrappa ``send_elearning_reminders``. Le notifiche in-app partono comunque; il
    digest email è **fail-safe** (no-op senza ``SiteConfig.elearning_reminder_emails``).
    """
    from django.core.management import call_command

    try:
        call_command("send_elearning_reminders", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_elearning_reminders: eccezione inattesa")
        raise


def run_formazione_giorno() -> dict:
    """«Formazione del giorno» per l'amministrazione (giorni lavorativi, solo destinatari del flusso)."""
    from .services.formazione_giorno_mail import invia

    try:
        esito = invia()
        return {k: v for k, v in esito.items() if k in ("inviata", "motivo", "righe")}
    except Exception:
        logger.exception("run_formazione_giorno: eccezione inattesa")
        raise


def run_training_expiry_reminders(days: int = 60) -> dict:
    """Reminder scadenze formazione (corsi scaduti/in scadenza): digest HR + notifica.

    Wrappa ``send_training_expiry_reminders``. **Fail-safe**: senza destinatari
    (``SiteConfig.training_reminder_emails``) il digest è un no-op; le notifiche
    in-app al dipendente partono comunque.
    """
    from django.core.management import call_command

    try:
        call_command("send_training_expiry_reminders", days=days, verbosity=0)
        return {"ok": True, "days": int(days)}
    except Exception:
        logger.exception("run_training_expiry_reminders: eccezione inattesa")
        raise


def run_archivia_attestati_mancanti(limit: int = 500) -> dict:
    """Archivia nel box documenti gli attestati mancanti per i completamenti.

    Tiene allineato l'archivio anche se un auto-save a fine corso è fallito o se
    l'archiviazione automatica è stata attivata dopo che c'erano già completamenti.

    **Opt-in / fail-safe**: no-op se il salvataggio automatico è disattivato
    (`AttestatoFormazioneConfig.auto_salva_attestato`), coerente con le
    impostazioni; un errore sul singolo record non blocca gli altri.
    """
    from anagrafica.models import DocumentoDipendente
    from anagrafica.models_formazione import AttestatoFormazioneConfig, TrainingEmployeeRecord
    from anagrafica.services.attestato_pdf import RIFERIMENTO_TIPO, archivia_attestato

    cfg = AttestatoFormazioneConfig.get_instance()
    if not cfg.auto_salva_attestato:
        return {"ok": True, "skipped": "auto_salva_attestato disattivato", "archiviati": 0}

    gia_archiviati = DocumentoDipendente.objects.filter(
        oggetto_riferimento_tipo=RIFERIMENTO_TIPO
    ).values_list("oggetto_riferimento_id", flat=True)
    mancanti = list(
        TrainingEmployeeRecord.objects.exclude(pk__in=gia_archiviati)
        .order_by("-data_completamento", "-id")[:limit]
    )

    ok = err = 0
    for rec in mancanti:
        try:
            archivia_attestato(rec, cfg=cfg, user=None)
            ok += 1
        except Exception:
            err += 1
            logger.exception("run_archivia_attestati_mancanti: errore record %s", rec.pk)

    return {"ok": True, "archiviati": ok, "errori": err, "residui": len(mancanti) >= limit}


def run_intake_scansioni_formazione(limit: int | None = None) -> dict:
    """Passa in rassegna la cartella dove la fotocopiatrice deposita i fogli firme.

    **Opt-in / fail-safe**: no-op se l'acquisizione è spenta
    (`TrainingScanIntakeConfig.attiva`) o se la cartella non è raggiungibile —
    una share di rete che non risponde è un contrattempo, non un guasto del
    portale. Un errore sul singolo file non ferma gli altri.
    """
    from anagrafica.services.intake_scansioni import elabora_cartella

    try:
        esito = elabora_cartella(limite=limit)
    except Exception:
        logger.exception("run_intake_scansioni_formazione: passaggio fallito")
        return {"ok": False, "riepilogo": "Errore nel passaggio sulla cartella"}
    return {"ok": True, **esito}


def run_intake_referti_sanitari(limit: int | None = None) -> dict:
    """Passa in rassegna la cartella dei referti di sorveglianza sanitaria.

    **Opt-in / fail-safe**, come l'acquisizione dei fogli firme: no-op se è spenta
    (`RefertoIntakeConfig.attiva`) o se la cartella non risponde.

    Differenza sostanziale rispetto ai fogli firme: lì il QR identifica il
    documento con certezza, qui il dipendente va *riconosciuto*. Perciò l'esito
    normale di questo passaggio non è «registrato» ma «in coda»: le visite si
    scrivono solo quando la conferma automatica è accesa e nulla è dubbio.
    """
    from anagrafica.services.referti_intake import elabora_cartella

    try:
        esito = elabora_cartella(limite=limit)
    except Exception:
        logger.exception("run_intake_referti_sanitari: passaggio fallito")
        return {"ok": False, "riepilogo": "Errore nel passaggio sulla cartella"}
    return {"ok": True, **esito}


def run_import_cedolini_sharepoint() -> dict:
    """Import mensile dei saldi cedolini dal file XLSX su SharePoint.

    **Fail-safe**: no-op se il link non è configurato (Anagrafica → Importazione
    cedolini). Un errore di download o di lettura viene loggato e restituito
    senza sollevare: il mese si recupera col pulsante "Importa da SharePoint".
    """
    from anagrafica.services.cedolini_sharepoint import get_share_url, importa_da_sharepoint

    if not get_share_url():
        return {"ok": True, "skipped": "link SharePoint cedolini non configurato"}
    try:
        imp = importa_da_sharepoint(user=None)
    except Exception as exc:
        logger.exception("run_import_cedolini_sharepoint: import fallito")
        return {"ok": False, "errore": str(exc)}
    return {
        "ok": True,
        "data_competenza": imp.data_competenza.isoformat() if imp else None,
        "righe_ok": imp.righe_ok if imp else 0,
        "righe_errore": imp.righe_errore if imp else 0,
    }


def run_elearning_assegnazioni() -> dict:
    """Assegnazioni automatiche dei corsi e-learning obbligatori e cicli di rinnovo."""
    from anagrafica.services.elearning_assegnazioni import sincronizza
    from anagrafica.services.elearning_tracciamento import chiudi_sessioni_inattive

    try:
        from anagrafica.services.elearning_versioni import fissa_e_riassegna
        esito = sincronizza()
        esito["sessioni_chiuse"] = chiudi_sessioni_inattive()
        esito["versioni"] = fissa_e_riassegna()
        return esito
    except Exception:
        logger.exception("run_elearning_assegnazioni: eccezione inattesa")
        raise


def run_cambio_mansione_digest() -> dict:
    """Riepilogo cambio mansione (adempimenti in ritardo + stato operativo).

    Fail-safe: senza destinatari (``SiteConfig.cambio_mansione_emails``) non
    invia nulla. Nessun dato clinico (vedi ``services.notifiche_cambio_mansione``).
    """
    from anagrafica.services.notifiche_cambio_mansione import invia_digest

    try:
        return invia_digest()
    except Exception:
        logger.exception("run_cambio_mansione_digest: eccezione inattesa")
        raise


def run_integrita_sicurezza() -> dict:
    """Controllo di integrità notturno (scadenze + sicurezza) con report in monitoring."""
    from anagrafica.services.integrita_scadenze import pubblica_in_monitoring, verifica

    try:
        return pubblica_in_monitoring(verifica())
    except Exception:
        logger.exception("run_integrita_sicurezza: eccezione inattesa")
        raise


def run_report_retention() -> dict:
    """Report settimanale di retention GDPR in monitoring: solo conteggi, nessuna cancellazione."""
    from anagrafica.services.retention import pubblica_in_monitoring, report_retention

    try:
        return pubblica_in_monitoring(report_retention())
    except Exception:
        logger.exception("run_report_retention: eccezione inattesa")
        raise


def run_mpq_avviso_qualifiche() -> dict:
    """Avviso settimanale MOD.128: persone e macchine qualificate da sistemare."""
    from django.core.management import call_command

    try:
        call_command("mpq_avviso_qualifiche", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_mpq_avviso_qualifiche: eccezione inattesa")
        raise


def run_sessioni_formative_promemoria() -> dict:
    """Promemoria giornaliero: sessioni formative in ritardo o ferme (solo notifica in pagina)."""
    from django.core.management import call_command

    try:
        call_command("sessioni_formative_promemoria", verbosity=0)
        return {"ok": True}
    except Exception:
        logger.exception("run_sessioni_formative_promemoria: eccezione inattesa")
        raise


# ── Cartella attestati: lettura e caricamento a blocchi ──────────────────────
# Ogni passaggio lavora circa 80 s (timeout del worker 120 s) e, se resta lavoro,
# si rimette in coda da solo. Le righe già fatte non si rifanno: un passaggio
# ripetuto dal worker (max_attempts) o ripreso dalla pagina riparte da dove era.

def _accoda_attestati_cartella(funzione: str, *args) -> bool:
    try:
        from django_q.tasks import async_task

        async_task(f"anagrafica.tasks.{funzione}", *args, q_options={"timeout": 110})
        return True
    except Exception:
        logger.warning("Cartella attestati: accodamento di %s fallito", funzione, exc_info=True)
        return False


def run_attestati_cartella_lettura(lotto_id: int) -> dict:
    from anagrafica.models import AttestatiCartellaLotto as L
    from anagrafica.services import attestati_cartella as svc

    lotto = L.objects.filter(pk=lotto_id).first()
    if lotto is None or lotto.stato not in (L.IN_CODA, L.IN_LETTURA):
        return {"ok": False, "motivo": "lotto assente o non in lettura"}
    try:
        if lotto.stato == L.IN_CODA:
            import os

            if not os.path.isdir(lotto.cartella):
                lotto.stato, lotto.errore = L.ERRORE, "Cartella non raggiungibile dal server del portale."
                lotto.save(update_fields=["stato", "errore", "aggiornato_il"])
                return {"ok": False, "motivo": "cartella non raggiungibile"}
            lotto.totale_file = svc.elenca(lotto)
            lotto.stato = L.IN_LETTURA
            lotto.save(update_fields=["totale_file", "stato", "aggiornato_il"])
            _accoda_attestati_cartella("run_attestati_cartella_lettura", lotto_id)
            return {"ok": True, "elencati": lotto.totale_file}
        if svc.leggi_blocco(lotto):
            _accoda_attestati_cartella("run_attestati_cartella_lettura", lotto_id)
            return {"ok": True, "continua": True}
        lotto.stato = L.DA_VERIFICARE
        lotto.save(update_fields=["stato", "aggiornato_il"])
        return {"ok": True, "letti": lotto.file_letti}
    except Exception as exc:
        logger.exception("Cartella attestati: lettura del lotto %s fallita", lotto_id)
        L.objects.filter(pk=lotto_id).update(stato=L.ERRORE, errore=str(exc)[:1000])
        return {"ok": False, "motivo": str(exc)[:200]}


def run_attestati_cartella_caricamento(lotto_id: int, user_id: int | None = None) -> dict:
    from django.contrib.auth import get_user_model
    from django.utils import timezone

    from anagrafica.models import AttestatiCartellaLotto as L
    from anagrafica.services import attestati_cartella as svc

    lotto = L.objects.filter(pk=lotto_id).first()
    if lotto is None or lotto.stato != L.IN_CARICAMENTO:
        return {"ok": False, "motivo": "lotto assente o non in caricamento"}
    user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
    try:
        if svc.carica_blocco(lotto, user):
            _accoda_attestati_cartella("run_attestati_cartella_caricamento", lotto_id, user_id)
            return {"ok": True, "continua": True}
        lotto.stato, lotto.caricato_il = L.CARICATO, timezone.now()
        lotto.save(update_fields=["stato", "caricato_il", "aggiornato_il"])
        return {"ok": True, "caricati": lotto.file_caricati}
    except Exception as exc:
        logger.exception("Cartella attestati: caricamento del lotto %s fallito", lotto_id)
        L.objects.filter(pk=lotto_id).update(stato=L.ERRORE, errore=str(exc)[:1000])
        return {"ok": False, "motivo": str(exc)[:200]}


def run_organigramma_foto() -> dict:
    """Foto notturna dell'organigramma (n.56): salvata solo se è cambiato dall'ultima. Mai solleva."""
    from anagrafica.services.organigramma_controllo import fotografa

    try:
        foto = fotografa()
    except Exception as exc:  # noqa: BLE001 — una notte persa si recupera la notte dopo
        logger.exception("Foto dell'organigramma non riuscita")
        return {"ok": False, "motivo": str(exc)[:200]}
    return {"ok": True, "salvata": foto is not None, "giorno": str(foto.giorno) if foto else ""}


def run_attestati_cartella_nomine(lotto_id: int) -> dict:
    """Legge i file «Nomina» del lotto a blocchi (n.55/62): propone persona, incarico e data. Non registra niente."""
    from anagrafica.models import AttestatiCartellaLotto as L
    from anagrafica.services import nomine_cartella

    lotto = L.objects.filter(pk=lotto_id).first()
    if lotto is None:
        return {"ok": False, "motivo": "lotto assente"}
    try:
        if nomine_cartella.leggi_blocco(lotto):
            _accoda_attestati_cartella("run_attestati_cartella_nomine", lotto_id)
            return {"ok": True, "continua": True}
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Cartella attestati: lettura delle nomine del lotto %s fallita", lotto_id)
        return {"ok": False, "motivo": str(exc)[:200]}

