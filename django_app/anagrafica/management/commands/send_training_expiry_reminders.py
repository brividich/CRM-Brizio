"""Promemoria email per i corsi di formazione OBBLIGATORIA scaduti o in scadenza.

Legge la cache ``TrainingDeadline`` (ricalcolata da ``refresh_training_deadlines``):
seleziona le scadenze obbligatorie (``is_required=True``) con stato SCADUTO o in
scadenza entro ``--days`` giorni, raggruppa per dipendente e produce un digest HR +
notifica in-app al dipendente. Pattern speculare a ``send_visite_expiry_reminders``.

Destinatari digest: override CLI → SiteConfig ``training_reminder_emails`` →
ADMINS → superuser. Le notifiche in-app al dipendente partono comunque e portano alla sua
«La mia scheda». Dal 14/12/2026 anche le **qualifiche da seguire** (ruolo, mansione, processo;
sospese e revocate contano come scadute), nomi veri con link alla scheda nel portale, e la mail
all'HR parte il lunedì o quando una voce è a un giorno di promemoria (``--sempre`` per forzarla):
regole in ``anagrafica.services.promemoria_scadenze``.
Complementare al ``send_formazione_audit_digest`` trimestrale (audit ISO): qui è il
reminder operativo ricorrente.
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.notifiche import giorno_di_promemoria, invia_notifica
from core.permessi.identita import utente_da_anagrafica

from anagrafica.services.email_digest import digest_fragment, scadenza_badge
from anagrafica.services.reminders import get_reminder_recipients

class Command(BaseCommand):
    help = "Digest email dei corsi obbligatori scaduti o in scadenza (+ notifica al dipendente)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days", type=int, default=None,
            help="Giorni di anticipo per i corsi in scadenza (default: GIORNI_PREAVVISO, 90).",
        )
        parser.add_argument(
            "--recipients", nargs="*",
            help="Email destinatari del digest (sovrascrive SiteConfig/ADMINS).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Stampa senza inviare.")
        parser.add_argument("--sempre", action="store_true",
                            help="Manda la mail all'HR anche se oggi non è lunedì e nessuna voce è a un giorno di promemoria.")

    def handle(self, *args, **options):
        from datetime import timedelta

        from anagrafica.models_formazione import TrainingDeadline
        from anagrafica.scadenze_soglie import GIORNI_PREAVVISO
        from anagrafica.services.in_forza import mai_candidati_ids

        today = timezone.localdate()
        days = max(1, int(options.get("days") or GIORNI_PREAVVISO))
        dry_run = bool(options.get("dry_run"))
        recipients = get_reminder_recipients("training_reminder_emails", options.get("recipients") or [])

        # Stato dalle date rispetto a oggi, non dallo stato salvato nella cache (che vale
        # solo se il ricalcolo notturno è girato); cessati esclusi con la regola canonica.
        cessati = mai_candidati_ids(today)
        base = [d for d in TrainingDeadline.objects.filter(is_required=True, data_scadenza__isnull=False)
                .select_related("corso").order_by("data_scadenza")
                if d.legacy_anagrafica_id not in cessati]
        for d in base:
            d.giorni_alla_scadenza = (d.data_scadenza - today).days
        scadute = [d for d in base if d.data_scadenza < today]
        in_scadenza = [d for d in base if today <= d.data_scadenza <= today + timedelta(days=days)]
        # Qualifiche da seguire (stessa fonte dello scadenzario HR: corrente, richiesta oggi,
        # sospesa/revocata = scaduta), scadute o in scadenza entro ``days``.
        from anagrafica.services import promemoria_scadenze as ps
        from anagrafica.views._helpers import _build_scadenzario_voci
        qualifiche = _build_scadenzario_voci(
            None, filtro_tipo="qualifica", periodo=(today - timedelta(days=3650), today + timedelta(days=days)),
            tutte_le_fonti=True)
        qualifiche = [v for v in qualifiche if v.get("kind") == "qualifica"]

        if not scadute and not in_scadenza and not qualifiche:
            self.stdout.write("Nessun corso obbligatorio o qualifica scaduti o in scadenza.")
            return

        nomi = ps.nomi({d.legacy_anagrafica_id for d in base} | {v["legacy_id"] for v in qualifiche})

        def _nome(lid):
            return nomi.get(lid, f"#{lid}")

        lines = [
            f"NOVICROM HUB - Promemoria scadenze formazione del {today:%d-%m-%Y}",
            "=" * 60,
            "",
        ]

        if scadute:
            lines.append(f"CORSI SCADUTI ({len(scadute)}):")
            for d in scadute:
                over = abs(d.giorni_alla_scadenza) if d.giorni_alla_scadenza is not None else 0
                lines.append(
                    f"  [{over}gg] {_nome(d.legacy_anagrafica_id)} - {d.corso.codice} {d.corso.titolo}"
                    + (f" - scaduto il {d.data_scadenza:%d-%m-%Y}" if d.data_scadenza else " - scaduto")
                )
                if not dry_run and d.data_scadenza and giorno_di_promemoria((d.data_scadenza - today).days, days):
                    invia_notifica(
                        utente_da_anagrafica(d.legacy_anagrafica_id), "formazione_scadenza",
                        f"Corso obbligatorio scaduto: {d.corso.titolo}"
                        + (f" dal {d.data_scadenza:%d-%m-%Y}." if d.data_scadenza else "."),
                        ps.URL_MIA_SCHEDA,
                    )
            lines.append("")

        if in_scadenza:
            lines.append(f"CORSI IN SCADENZA entro {days} giorni ({len(in_scadenza)}):")
            for d in in_scadenza:
                left = d.giorni_alla_scadenza or 0
                lines.append(
                    f"  [{left}gg] {_nome(d.legacy_anagrafica_id)} - {d.corso.codice} {d.corso.titolo}"
                    + (f" - scadenza {d.data_scadenza:%d-%m-%Y}" if d.data_scadenza else "")
                )
                if not dry_run and giorno_di_promemoria(left, days):
                    invia_notifica(
                        utente_da_anagrafica(d.legacy_anagrafica_id), "formazione_scadenza",
                        f"Corso obbligatorio in scadenza tra {left} giorni: {d.corso.titolo}.",
                        ps.URL_MIA_SCHEDA,
                    )
            lines.append("")

        if qualifiche:
            lines.append(f"QUALIFICHE DA SEGUIRE scadute o in scadenza entro {days} giorni ({len(qualifiche)}):")
            for v in qualifiche:
                g = v["giorni"]
                lines.append(f"  [{g}gg] {_nome(v['legacy_id'])} - {v['tipo_nome']}"
                             f" - {'scaduta il' if g < 0 else 'scadenza'} {v['data_scadenza']:%d-%m-%Y}")
                if not dry_run and giorno_di_promemoria(g, days):
                    invia_notifica(
                        utente_da_anagrafica(v["legacy_id"]), "formazione_scadenza",
                        (f"Qualifica scaduta o non valida: {v['tipo_nome']}." if g < 0
                         else f"Qualifica in scadenza tra {g} giorni: {v['tipo_nome']}."),
                        ps.URL_MIA_SCHEDA,
                    )
            lines.append("")

        giorni_voci = ([d.giorni_alla_scadenza for d in scadute + in_scadenza] + [v["giorni"] for v in qualifiche])
        if not dry_run and not options.get("sempre") and not ps.mail_hr_oggi(giorni_voci, days, today):
            self.stdout.write("Mail HR non inviata oggi: nessuna voce a un giorno di promemoria (parte il lunedì"
                              " con l'elenco completo). Notifiche ai dipendenti inviate.")
            return

        body = "\n".join(lines)
        subject = (
            f"[FORMAZIONE] {len(scadute)} scaduti + {len(in_scadenza)} in scadenza"
            + (f" + {len(qualifiche)} qualifiche" if qualifiche else "") + f" - {today:%d-%m-%Y}"
        )

        if dry_run:
            self.stdout.write(self.style.WARNING("[DRY-RUN] Nessuna email/notifica inviata."))
            self.stdout.write(f"Destinatari: {recipients}")
            self.stdout.write(body)
            return

        if not recipients:
            self.stdout.write(self.style.ERROR(
                "Nessun destinatario configurato (SiteConfig 'training_reminder_emails' / ADMINS vuoti)."
                " Notifiche in-app inviate comunque."
            ))
            return

        scadute_cards = [{
            "title": _nome(d.legacy_anagrafica_id),
            "subtitle": f"{d.corso.codice} · {d.corso.titolo}",
            "url": ps.url_persona(d.legacy_anagrafica_id, "conformita"),
            "badge": scadenza_badge(
                abs(d.giorni_alla_scadenza) if d.giorni_alla_scadenza is not None else None,
                scaduto=True, label_scaduto="Scaduto"),
            "note": (f"Scaduto il {d.data_scadenza:%d-%m-%Y}" if d.data_scadenza else "Scaduto"),
            "accent": "#dc2626",
        } for d in scadute]
        inscad_cards = [{
            "title": _nome(d.legacy_anagrafica_id),
            "subtitle": f"{d.corso.codice} · {d.corso.titolo}",
            "url": ps.url_persona(d.legacy_anagrafica_id, "conformita"),
            "badge": scadenza_badge(d.giorni_alla_scadenza or 0),
            "note": (f"Scadenza {d.data_scadenza:%d-%m-%Y}" if d.data_scadenza else ""),
            "accent": "#f59e0b",
        } for d in in_scadenza]
        qual_cards = [{
            "title": _nome(v["legacy_id"]),
            "subtitle": f"Qualifica · {v['tipo_nome']}",
            "url": ps.url_persona(v["legacy_id"], "qualifiche"),
            "badge": (scadenza_badge(-v["giorni"], scaduto=True, label_scaduto="Scaduta") if v["giorni"] < 0
                      else scadenza_badge(v["giorni"])),
            "note": f"{'Scaduta o non valida dal' if v['giorni'] < 0 else 'Scadenza'} {v['data_scadenza']:%d-%m-%Y}",
            "accent": "#dc2626" if v["giorni"] < 0 else "#f59e0b",
        } for v in qualifiche]
        fragment = digest_fragment([
            (f"Corsi scaduti ({len(scadute)})", scadute_cards),
            (f"Corsi in scadenza entro {days} giorni ({len(in_scadenza)})", inscad_cards),
            (f"Qualifiche da seguire ({len(qualifiche)})", qual_cards),
        ])

        from automazioni.mail_config import apply_mail_overrides
        from core.email_utils import send_hub_mail
        subject, body, fragment, footer = apply_mail_overrides(
            "training_expiry_reminders", subject=subject, body_text=body, fragment=fragment)
        send_hub_mail(
            subject, body, recipients,
            email_type="Anagrafica HR",
            section_label="Reminder formazione",
            avviso_scadenza=True,
            body_html_fragment=fragment,
            footer_note=footer,
            fail_silently=False,
        )
        self.stdout.write(self.style.SUCCESS(
            f"Email inviata a {len(recipients)} destinatari."
            f" Scaduti={len(scadute)} In_scadenza={len(in_scadenza)}"
        ))
