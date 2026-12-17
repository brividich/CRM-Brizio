"""Letture del SOC dalle API esterne, a mano: WatchGuard Cloud, vulnerabilità Defender, tabella MAC degli switch.

    python manage.py soc_api_sync --prova                    # prova WatchGuard e Defender senza salvare nulla
    python manage.py soc_api_sync --solo watchguard          # PC, software, patch e sostituzioni KB Microsoft (anche a interruttori spenti)
    python manage.py soc_api_sync --solo defender            # CVE viste da Defender
    python manage.py soc_api_sync --solo switch              # tabella MAC degli switch «Rete»
    python manage.py soc_api_sync --solo threatsync          # incidenti ThreatSync (anche a interruttore spento)
    python manage.py soc_api_sync --solo firebox_reports     # report del Firebox dei giorni mancanti
    python manage.py soc_api_sync --solo threatsync --prova  # prova solo ThreatSync (idem firebox_reports)
    python manage.py soc_api_sync                            # tutto
"""
from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Prova o forza le letture da WatchGuard Cloud, Defender (vulnerabilità) e switch (tabella MAC)."

    def add_arguments(self, parser):
        parser.add_argument("--prova", action="store_true", help="Prova le connessioni senza salvare nulla.")
        parser.add_argument("--solo", choices=("watchguard", "defender", "switch", "threatsync", "firebox_reports"), help="Una sola lettura.")

    def handle(self, *args, **options):
        solo = options["solo"]
        if options["prova"]:
            if solo in ("threatsync", "firebox_reports"):
                self._prova_wg_cloud(solo)
            else:
                self._prova()
            return
        if solo in ("threatsync", "firebox_reports"):
            self._wg_cloud(solo)
            return
        if solo in (None, "watchguard"):
            self._watchguard()
        if solo in (None, "defender"):
            self._defender()
        if solo in (None, "switch"):
            from contatori.tabella_mac import run

            self.stdout.write(f"Switch: {run()}")

    def _prova(self):
        from core import m365_graph
        from security.services import defender_vuln, watchguard_api

        if not watchguard_api.configurato():
            self.stdout.write(self.style.WARNING("WatchGuard: credenziali API non configurate (SOC › Impostazioni)."))
        else:
            try:
                self.stdout.write(self.style.SUCCESS(f"WatchGuard OK: {watchguard_api.prova()['pc']} PC sull'account."))
            except Exception as exc:  # noqa: BLE001
                self.stdout.write(self.style.ERROR(f"WatchGuard: {exc}"))
        if not m365_graph.configurato():
            self.stdout.write(self.style.WARNING("Defender: credenziali Graph non configurate."))
            return
        try:
            m365_graph.get(defender_vuln.URL_VULN, permesso=defender_vuln.PERMESSO, params={"$top": "1"})
            self.stdout.write(self.style.SUCCESS("Defender Vulnerability.Read.All OK."))
            m365_graph.get(defender_vuln.URL_PC, permesso=defender_vuln.PERMESSO, params={"$top": "1"})
            self.stdout.write(self.style.SUCCESS("Defender Machine.Read.All OK."))
        except m365_graph.GraphError as exc:
            self.stdout.write(self.style.ERROR(f"Defender: {exc}"))

    @staticmethod
    def _modulo(solo):
        from security.services import firebox_reports_api, threatsync_api

        return {"threatsync": ("ThreatSync", threatsync_api), "firebox_reports": ("Report del Firebox", firebox_reports_api)}[solo]

    def _prova_wg_cloud(self, solo):
        from security.services import watchguard_api

        nome, modulo = self._modulo(solo)
        if not watchguard_api.configurato():
            self.stdout.write(self.style.WARNING(f"{nome}: credenziali API WatchGuard non configurate (SOC › Impostazioni)."))
            return
        try:
            self.stdout.write(self.style.SUCCESS(f"{nome} OK: {modulo.prova()}"))
        except Exception as exc:  # noqa: BLE001
            self.stdout.write(self.style.ERROR(f"{nome}: {exc}"))

    def _wg_cloud(self, solo):
        nome, modulo = self._modulo(solo)
        try:
            self.stdout.write(f"{nome}: {modulo.run(forza=True)}")
        except Exception as exc:  # noqa: BLE001
            self.stdout.write(self.style.ERROR(f"{nome}: {exc}"))

    def _watchguard(self):
        from security.services import patch_kb
        from security.services import watchguard_api as wg

        if not wg.configurato():
            self.stdout.write(self.style.WARNING("WatchGuard: credenziali API non configurate."))
            return
        for nome, passo in (("PC", wg.sincronizza_dispositivi), ("seriale del BIOS", wg.sincronizza_hardware),
                            ("rischio", wg.sincronizza_rischio), ("licenze", wg.sincronizza_licenze),
                            ("software", wg.sincronizza_software),
                            ("patch", wg.sincronizza_patch), ("task", wg.sincronizza_task),
                            ("sostituzioni KB Microsoft", patch_kb.sincronizza_msrc)):
            try:
                self.stdout.write(f"WatchGuard {nome}: {passo()}")
            except Exception as exc:  # noqa: BLE001
                self.stdout.write(self.style.ERROR(f"WatchGuard {nome}: {exc}"))

    def _defender(self):
        from core import m365_graph
        from security.services import defender_vuln

        try:
            self.stdout.write(f"Defender vulnerabilità: {defender_vuln.sincronizza()}")
        except m365_graph.GraphError as exc:
            self.stdout.write(self.style.ERROR(f"Defender: {exc}"))
