"""Invia promemoria email per le visite mediche scadute o in scadenza.

Pattern speculare a ``dpi/management/commands/send_dpi_expiry_reminders.py``.
Per ogni dipendente attivo calcola lo stato delle visite richieste in base
ai ruoli operativi assegnati (``anagrafica.services.visite.stato_visite``)
e produce un digest email per i responsabili + notifica al dipendente.

Dal 14/12/2026 (``anagrafica.services.promemoria_scadenze``): nomi veri con link alla scheda,
campanella del dipendente verso «La mia scheda» (non più l'elenco HR che non può aprire), mail
all'HR il lunedì o quando una visita è a un giorno di promemoria (``--sempre`` per forzarla).
"""

from __future__ import annotations

import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.notifiche import giorno_di_promemoria, invia_notifica
from core.permessi.identita import utente_da_anagrafica

from anagrafica.models import DipendenteRuoloOperativo
from anagrafica.services.email_digest import digest_fragment, scadenza_badge
from anagrafica.services.reminders import get_reminder_recipients
from anagrafica.services.visite import STATO_IN_SCADENZA, STATO_SCADUTA, stato_visite

logger = logging.getLogger(__name__)


def _get_recipients(override: list[str] | None) -> list[str]:
    return get_reminder_recipients("visite_reminder_emails", override)


def _dipendenti_attivi_legacy_ids() -> list[int]:
    """Restituisce gli ID legacy dei dipendenti con almeno un ruolo operativo o un
    requisito dal certificato di idoneità, e non cessati (``data_cessazione=None``).

    Le visite *mancanti* non producono promemoria (vedi ``handle``): un requisito
    senza nessuna visita registrata compare nello scadenzario ma non manda email.
    """
    from anagrafica.models_sorveglianza import RequisitoVisitaDipendente

    legacy_ids_con_ruoli = set(
        DipendenteRuoloOperativo.objects.values_list("legacy_anagrafica_id", flat=True).distinct()
    ) | set(
        RequisitoVisitaDipendente.objects.filter(attivo=True, tipo__isnull=False)
        .values_list("legacy_anagrafica_id", flat=True).distinct()
    )
    if not legacy_ids_con_ruoli:
        return []
    from anagrafica.services.in_forza import mai_candidati_ids

    # Regola canonica degli ex dipendenti (cessazione passata e non riassunti).
    cessati = mai_candidati_ids()
    return sorted(legacy_ids_con_ruoli - cessati)


class Command(BaseCommand):
    help = "Digest email delle visite mediche scadute o in scadenza."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=60,
            help="Giorni di anticipo per visite in scadenza (default: 60).",
        )
        parser.add_argument(
            "--recipients", nargs="*",
            help="Email destinatari (sovrascrive SiteConfig/ADMINS).",
        )
        parser.add_argument("--sempre", action="store_true",
                            help="Manda la mail anche se oggi non è lunedì e nessuna visita è a un giorno di promemoria.")
        parser.add_argument("--dry-run", action="store_true", help="Stampa senza inviare email.")

    def handle(self, *args, **options):
        today = timezone.localdate()
        days = max(1, int(options.get("days") or 60))
        dry_run = bool(options.get("dry_run"))
        recipients = _get_recipients(options.get("recipients") or [])

        legacy_ids = _dipendenti_attivi_legacy_ids()

        from anagrafica.services import requisiti

        # Un solo contesto aziendale per tutto il ciclo (prima: uno per persona).
        ctx = requisiti.ambito(today)
        scadute: list[tuple[int, dict]] = []
        in_scadenza: list[tuple[int, dict]] = []
        errori: list[int] = []
        for legacy_id in legacy_ids:
            try:
                stato = stato_visite(legacy_id, soglia_giorni_avviso=days, ctx=ctx)
            except Exception:
                # Mai in silenzio: una persona saltata e' una scadenza non segnalata.
                logger.exception("Promemoria visite: stato non calcolabile per #%s", legacy_id)
                errori.append(legacy_id)
                continue
            for row in stato:
                if row["stato"] == STATO_SCADUTA:
                    scadute.append((legacy_id, row))
                elif row["stato"] == STATO_IN_SCADENZA:
                    in_scadenza.append((legacy_id, row))

        if errori:
            self.stderr.write(
                f"ATTENZIONE: stato visite non calcolato per {len(errori)} dipendenti "
                f"({', '.join(f'#{i}' for i in errori[:20])}{'…' if len(errori) > 20 else ''}): vedi log."
            )
        if not scadute and not in_scadenza:
            self.stdout.write("Nessuna visita medica scaduta o in scadenza.")
            return

        from anagrafica.services import promemoria_scadenze as ps

        nomi = ps.nomi({lid for lid, _r in scadute + in_scadenza})

        def _nome(lid):
            return nomi.get(lid, f"#{lid}")

        lines = [
            f"NOVICROM HUB - Promemoria visite mediche del {today:%d-%m-%Y}",
            "=" * 60,
            "",
        ]

        if scadute:
            lines.append(f"VISITE SCADUTE ({len(scadute)}):")
            for legacy_id, row in scadute:
                tipo = row["tipo"]
                scad = row["data_scadenza"]
                days_over = (today - scad).days if scad else 0
                lines.append(
                    f"  [{days_over}gg] {_nome(legacy_id)} - {tipo.nome}"
                    f" - scaduta il {scad:%d-%m-%Y}" if scad else
                    f"  {_nome(legacy_id)} - {tipo.nome} - scaduta"
                )
                if not dry_run and scad and giorno_di_promemoria((scad - today).days, days):
                    invia_notifica(
                        utente_da_anagrafica(legacy_id),
                        "visita_scadenza",
                        f"Visita medica scaduta: {tipo.nome}"
                        + (f" dal {scad:%d-%m-%Y}." if scad else "."),
                        ps.URL_MIA_SCHEDA,
                    )
            lines.append("")

        if in_scadenza:
            lines.append(f"VISITE IN SCADENZA entro {days} giorni ({len(in_scadenza)}):")
            for legacy_id, row in in_scadenza:
                tipo = row["tipo"]
                scad = row["data_scadenza"]
                days_left = row.get("giorni_a_scadenza") or 0
                lines.append(
                    f"  [{days_left}gg] {_nome(legacy_id)} - {tipo.nome}"
                    f" - scadenza {scad:%d-%m-%Y}"
                )
                if not dry_run and giorno_di_promemoria(days_left, days):
                    invia_notifica(
                        utente_da_anagrafica(legacy_id),
                        "visita_scadenza",
                        f"Visita medica in scadenza tra {days_left} giorni: {tipo.nome}.",
                        ps.URL_MIA_SCHEDA,
                    )
            lines.append("")

        giorni_voci = ([(r["data_scadenza"] - today).days for _l, r in scadute if r["data_scadenza"]]
                       + [r.get("giorni_a_scadenza") for _l, r in in_scadenza])
        if not dry_run and not options.get("sempre") and not ps.mail_hr_oggi(giorni_voci, days, today):
            self.stdout.write("Mail non inviata oggi: nessuna visita a un giorno di promemoria (parte il lunedì"
                              " con l'elenco completo). Notifiche ai dipendenti inviate.")
            return

        body = "\n".join(lines)
        subject = (
            f"[VISITE MEDICHE] {len(scadute)} scadute + {len(in_scadenza)}"
            f" in scadenza - {today:%d-%m-%Y}"
        )

        if dry_run:
            self.stdout.write(self.style.WARNING("[DRY-RUN] Nessuna email inviata."))
            self.stdout.write(f"Destinatari: {recipients}")
            self.stdout.write(body)
            return

        if not recipients:
            self.stdout.write(self.style.ERROR(
                "Nessun destinatario configurato (SiteConfig 'visite_reminder_emails' / ADMINS vuoti)."
            ))
            return

        scadute_cards = [{
            "title": _nome(legacy_id),
            "subtitle": row["tipo"].nome,
            "url": ps.url_persona(legacy_id, "visite-mediche"),
            "badge": scadenza_badge(
                (today - row["data_scadenza"]).days if row["data_scadenza"] else None,
                scaduto=True, label_scaduto="Scaduta"),
            "note": (f"Scaduta il {row['data_scadenza']:%d-%m-%Y}"
                     if row["data_scadenza"] else "Scaduta"),
            "accent": "#dc2626",
        } for legacy_id, row in scadute]
        inscad_cards = [{
            "title": _nome(legacy_id),
            "subtitle": row["tipo"].nome,
            "url": ps.url_persona(legacy_id, "visite-mediche"),
            "badge": scadenza_badge(row.get("giorni_a_scadenza") or 0),
            "note": (f"Scadenza {row['data_scadenza']:%d-%m-%Y}"
                     if row["data_scadenza"] else ""),
            "accent": "#f59e0b",
        } for legacy_id, row in in_scadenza]
        fragment = digest_fragment([
            (f"Visite scadute ({len(scadute)})", scadute_cards),
            (f"Visite in scadenza entro {days} giorni ({len(in_scadenza)})", inscad_cards),
        ])
        from automazioni.mail_config import apply_mail_overrides
        from core.email_utils import send_hub_mail
        subject, body, fragment, footer = apply_mail_overrides(
            "visite_expiry_reminders", subject=subject, body_text=body, fragment=fragment)
        send_hub_mail(
            subject, body, recipients,
            email_type="Anagrafica HR",
            section_label="Reminder visite mediche",
            avviso_scadenza=True,
            body_html_fragment=fragment,
            footer_note=footer,
            fail_silently=False,
        )
        self.stdout.write(self.style.SUCCESS(
            f"Email inviata a {len(recipients)} destinatari."
            f" Scadute={len(scadute)} In_scadenza={len(in_scadenza)}"
        ))
