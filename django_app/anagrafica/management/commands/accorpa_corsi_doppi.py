"""Accorpa i corsi doppi della formazione: senza --commit è una prova che non scrive niente.

    python manage.py accorpa_corsi_doppi            # prova
    python manage.py accorpa_corsi_doppi --commit   # applica

Lo stesso si fa dalla pagina Formazione › Integrità dati («Accorpa i corsi doppi»).
"""
from django.core.management.base import BaseCommand

from anagrafica.services.formazione_accorpa import accorpa_corsi_doppi


class Command(BaseCommand):
    help = "Riporta nel corso raggruppato le edizioni dei corsi ricreati col codice del gestionale."

    def add_arguments(self, parser):
        parser.add_argument("--commit", action="store_true", help="Applica le modifiche (senza è una prova).")

    def handle(self, *args, **opts):
        r = accorpa_corsi_doppi(commit=opts["commit"])
        self.stdout.write(f"Modalità: {'COMMIT' if opts['commit'] else 'PROVA, nessuna scrittura'}")
        for k in ("coppie", "sessioni_spostate", "sessioni_gemelle", "sessioni_annullate", "record_spostati",
                  "record_annullati", "corsi_archiviati", "persone_ricalcolate"):
            self.stdout.write(f"  {k:22} {r[k]}")
        for titolo, chiave in (("Avvisi", "avvisi"), ("Da controllare", "da_controllare"), ("Dettaglio", "dettaglio")):
            if r[chiave]:
                self.stdout.write(f"\n{titolo} ({len(r[chiave])}):")
                for riga in r[chiave]:
                    if isinstance(riga, dict) and "cosa" in riga:
                        riga = (f"corso {riga['corso']} (era {riga['era']}), persona {riga['legacy_id']}, "
                                f"{', '.join(riga['date'])}: {riga['cosa']}")
                    elif isinstance(riga, dict):
                        riga = f"{riga['da']} → {riga['a']}: {riga['spostati']} spostati, {riga['annullati']} annullati"
                    self.stdout.write(f"  - {riga}")
