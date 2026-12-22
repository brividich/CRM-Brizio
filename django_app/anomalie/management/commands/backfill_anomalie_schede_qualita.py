"""Crea le schede qualita' mancanti per le anomalie gia' esistenti.

Le schede nascono da sole al salvataggio dell'anomalia o alla sua
prima apertura nel dettaglio. Questo comando le crea in blocco, in ordine di id.

    manage.py backfill_anomalie_schede_qualita            # dry-run
    manage.py backfill_anomalie_schede_qualita --apply
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from anomalie import qualita_service as qs
from anomalie.automazioni_service import _anomalie_cols, _fetch
from anomalie.quality_models import AnomaliaSchedaQualita


class Command(BaseCommand):
    help = "Crea le schede qualita' mancanti per le anomalie esistenti (dry-run di default)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Scrive davvero (default: dry-run).")

    def handle(self, *args, **opts):
        if "id" not in _anomalie_cols():
            self.stderr.write("Tabella anomalie non disponibile.")
            return
        esistenti = set(AnomaliaSchedaQualita.objects.values_list("anomalia_id", flat=True))
        ids = [int(r["id"]) for r in _fetch("SELECT id FROM anomalie ORDER BY id", [])]
        mancanti = [i for i in ids if i not in esistenti]
        self.stdout.write(f"Anomalie: {len(ids)} · con scheda: {len(esistenti)} · da creare: {len(mancanti)}")
        if not opts["apply"]:
            self.stdout.write("Dry-run: nessuna modifica. Rilancia con --apply.")
            return
        righe = qs.legacy_rows(mancanti)
        create = 0
        for anomalia_id in mancanti:
            row = righe.get(anomalia_id)
            if row is None:
                continue
            _, creata = qs.get_or_create_scheda(anomalia_id, row=row)
            create += int(bool(creata))
        self.stdout.write(self.style.SUCCESS(f"Schede create: {create}"))
