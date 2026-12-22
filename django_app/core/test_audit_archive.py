"""audit_archive (BUILD_SPEC R0.3/R0.4) su dati sintetici misti."""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import tempfile
from datetime import date, datetime
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from core import audit_policy, audit_archive as svc
from core.models import AuditLog


def _mk(azione, modulo, dettaglio):
    return AuditLog.objects.create(azione=azione, modulo=modulo, dettaglio=dettaglio)


def _checksum(qs) -> str:
    h = hashlib.sha256()
    for row in qs.order_by("id").values_list("id", "azione", "modulo", "dettaglio"):
        h.update(json.dumps(row, sort_keys=True, default=str).encode())
    return h.hexdigest()


class AuditArchiveTests(TestCase):
    def setUp(self):
        AuditLog.objects.all().delete()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        # classe A: azione esplicita e auto_* di un modello di business
        self.a_ids = [
            _mk("modifica_ticket", "tickets", {"ticket": 1}).id,
            _mk("auto_insert", "core", {"model": "SiteConfig", "pk": "1", "valori": {"valore": "x"}}).id,
            _mk("auto_update", "automazioni", {"model": "AutomationRule", "pk": "2",
                                               "modifiche": {"name": {"old": "a", "new": "b"},
                                                             "last_run_at": {"old": None, "new": "t"}}}).id,
            _mk("login_fallito", "core", {"username": "u"}).id,
        ]
        # classe B
        self.b_ids = [
            _mk("auto_insert", "automazioni", {"model": "AutomationRunLog", "pk": str(i), "valori": {"x": i}}).id
            for i in range(5)
        ]
        # classe C con valori
        self.c_id = _mk("auto_insert", "security", {
            "model": "SecuritySourceFile", "pk": "9", "oggetto": "file.pdf",
            "valori": {"content": "CONTENUTO-PRIVATO", "filename": "file.pdf", "vuoto": ""},
        }).id
        # classe D a modifica nulla
        self.d_null_id = _mk("auto_update", "automazioni", {
            "model": "AutomationRule", "pk": "3",
            "modifiche": {"last_run_at": {"old": None, "new": "t"}, "updated_at": {"old": "a", "new": "b"}},
        }).id
        self.d_empty_id = _mk("auto_update", "core", {"model": "Notifica", "pk": "4"}).id

    def tearDown(self):
        self.tmp.cleanup()

    def _a_qs(self):
        return AuditLog.objects.filter(id__in=self.a_ids)

    def test_classify_row(self):
        cats = {r.id: svc.classify_row({"azione": r.azione, "modulo": r.modulo, "dettaglio": r.dettaglio})
                for r in AuditLog.objects.all()}
        for i in self.a_ids:
            self.assertEqual(cats[i], "keep")
        for i in self.b_ids:
            self.assertEqual(cats[i], "tecnico")
        self.assertEqual(cats[self.c_id], "contenuti")
        self.assertEqual(cats[self.d_null_id], "update_nullo")
        self.assertEqual(cats[self.d_empty_id], "update_nullo")

    def test_classify_row_v4_battiti_e_cursori_storici(self):
        """Le righe scritte prima della v3/v4 per battiti e cursori di SiteConfig si archiviano e tolgono."""
        def cat(modulo, det):
            return svc.classify_row({"azione": "auto_update", "modulo": modulo, "dettaglio": det})

        modifica = {"valore": {"old": "1", "new": "2"}}
        self.assertEqual(cat("core", {"model": "SiteConfig", "oggetto": "SiteConfig<assets.collector_cnc.battito>",
                                      "modifiche": modifica}), "update_nullo")
        self.assertEqual(cat("core", {"model": "SiteConfig", "oggetto": "SiteConfig<assenze:sp_delta_link>",
                                      "modifiche": modifica}), "update_nullo")
        self.assertEqual(cat("core", {"model": "SiteConfig", "oggetto": "SiteConfig<login_titolo>",
                                      "modifiche": modifica}), "keep")
        self.assertEqual(cat("security", {"model": "SecurityCenterSetting", "oggetto": "defender.cursore",
                                          "modifiche": modifica}), "update_nullo")
        self.assertEqual(cat("assets", {"model": "CollegamentoMTConnect", "oggetto": "CNC-1",
                                        "modifiche": {"ultimo_evento": {"old": "a", "new": "b"}}}), "update_nullo")
        self.assertEqual(cat("assets", {"model": "CollegamentoMTConnect", "oggetto": "CNC-1",
                                        "modifiche": {"indirizzo": {"old": "a", "new": "b"}}}), "keep")
        self.assertEqual(svc.classify_row({"azione": "auto_update", "modulo": "registro_log",
                                           "dettaglio": {"model": "StatoRaccoglitore"}}), "tecnico")
        # modelli qualsiasi: solo updated_at = nulla; un campo vero o nessuna modifica = resta
        self.assertEqual(cat("core", {"model": "NavigationItem", "modifiche": {"updated_at": {"old": "a", "new": "b"}}}),
                         "update_nullo")
        self.assertEqual(cat("core", {"model": "NavigationItem", "modifiche": {
            "updated_at": {"old": "a", "new": "b"}, "is_visible": {"old": True, "new": False}}}), "keep")
        self.assertEqual(cat("core", {"model": "RoutePermissionBinding", "modifiche": {
            "permission_id": {"old": "a", "new": "b"}, "updated_at": {"old": "a", "new": "b"}}}), "keep")
        self.assertEqual(cat("core", {"model": "NavigationItem"}), "keep")

    def test_plan_non_modifica_nulla(self):
        prima = _checksum(AuditLog.objects.all())
        out = io.StringIO()
        call_command("audit_archive", "--plan", "--json", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["righe_interessate"], 5 + 1 + 2)
        self.assertEqual(_checksum(AuditLog.objects.all()), prima)
        self.assertFalse(any(self.dir.iterdir()))

    def test_default_e_plan(self):
        out = io.StringIO()
        call_command("audit_archive", stdout=out)
        self.assertIn("dry-run", out.getvalue())

    def test_run_classe_a_intatta_b_archiviata_c_ridotta(self):
        a_prima = _checksum(self._a_qs())
        res = svc.run(self.dir, batch=3)
        self.assertTrue(res.completato)
        self.assertEqual(_checksum(self._a_qs()), a_prima)
        self.assertEqual(self._a_qs().count(), len(self.a_ids))
        self.assertFalse(AuditLog.objects.filter(id__in=self.b_ids + [self.d_null_id, self.d_empty_id]).exists())
        c = AuditLog.objects.get(id=self.c_id)
        self.assertNotIn("valori", c.dettaglio)
        self.assertEqual(c.dettaglio["campi_valorizzati"], ["content", "filename"])
        self.assertEqual(c.dettaglio["oggetto"], "file.pdf")
        self.assertNotIn("CONTENUTO-PRIVATO", json.dumps(c.dettaglio))
        # archivio: manifest verificato, righe B complete, C senza valori
        month_dirs = list((self.dir / "auditlog").iterdir())
        self.assertEqual(len(month_dirs), 1)
        ok, errori = svc.verify_month(month_dirs[0])
        self.assertTrue(ok, errori)
        records = []
        for part in sorted(month_dirs[0].glob("part-*.jsonl.gz")):
            with gzip.open(part, "rt", encoding="utf-8") as gz:
                records += [json.loads(line) for line in gz]
        self.assertEqual(sorted(r["id"] for r in records),
                         sorted(self.b_ids + [self.c_id, self.d_null_id, self.d_empty_id]))
        self.assertNotIn("CONTENUTO-PRIVATO", json.dumps(records))
        b0 = next(r for r in records if r["id"] == self.b_ids[0])
        self.assertEqual(b0["dettaglio"]["valori"], {"x": 0})

    def test_db_toccato_solo_dopo_archivio_e_ripresa(self):
        def boom():
            raise RuntimeError("interruzione simulata")

        with self.assertRaises(RuntimeError):
            svc.run(self.dir, batch=4, _after_archive_hook=boom)
        # archivio scritto ma DB intatto: nessuna cancellazione prima della fine del lotto
        self.assertEqual(AuditLog.objects.filter(id__in=self.b_ids).count(), 5)
        res = svc.run(self.dir, batch=4)
        self.assertTrue(res.completato)
        self.assertFalse(AuditLog.objects.filter(id__in=self.b_ids).exists())
        # la ripresa riparte dallo stato salvato
        state = json.loads((self.dir / svc.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(state["runs"]["policy:-"]["last_id"], res.last_id)
        self.assertIn("completed_at", state["runs"]["policy:-"])

    def test_max_minutes_interrompe_e_riprende(self):
        res = svc.run(self.dir, batch=2, max_minutes=0.0000001)
        self.assertTrue(res.interrotto_per_tempo)
        res2 = svc.run(self.dir, batch=2)
        self.assertTrue(res2.completato)
        self.assertGreater(res2.last_id, res.last_id)
        self.assertFalse(AuditLog.objects.filter(id__in=self.b_ids).exists())

    def test_lotti_oltre_mille_id(self):
        AuditLog.objects.bulk_create([
            AuditLog(azione="auto_delete", modulo="security", dettaglio={"model": "SecurityCveImpact", "pk": str(i)})
            for i in range(2500)
        ])
        res = svc.run(self.dir, batch=5000)
        self.assertTrue(res.completato)
        self.assertEqual(AuditLog.objects.filter(dettaglio__model="SecurityCveImpact").count(), 0)
        self.assertEqual(res.cancellate, 2500 + 5 + 2)

    def test_restore_in_tabella_separata(self):
        svc.run(self.dir)
        manifest = next((self.dir / "auditlog").iterdir()) / "manifest.json"
        n = svc.restore(manifest, "core_auditlog_restored_t")
        self.assertEqual(n, 5 + 1 + 2)
        with connection.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM core_auditlog_restored_t")
            self.assertEqual(cur.fetchone()[0], n)
        with self.assertRaises(svc.ArchiveError):
            svc.restore(manifest, "core_auditlog")
        with self.assertRaises(svc.ArchiveError):
            svc.restore(manifest, "x; DROP TABLE y")

    def test_restore_rifiuta_archivio_manomesso(self):
        svc.run(self.dir)
        month = next((self.dir / "auditlog").iterdir())
        part = next(month.glob("part-*.jsonl.gz"))
        part.write_bytes(part.read_bytes() + b"x")
        with self.assertRaises(svc.ArchiveError):
            svc.restore(month / "manifest.json", "core_auditlog_restored_t2")

    def test_business_minimo_60_mesi(self):
        with self.assertRaises(svc.ArchiveError):
            svc.business_cutoff(12)
        with self.assertRaises(CommandError):
            call_command("audit_archive", "--category", "business", "--older-than-months", "24", stdout=io.StringIO())
        self.assertEqual(svc.business_cutoff(60, today=date(2026, 10, 16)).date(), date(2021, 10, 1))

    def test_business_archivia_solo_classe_a_vecchia(self):
        vecchio = timezone.make_aware(datetime(2019, 1, 15))
        AuditLog.objects.filter(id=self.a_ids[0]).update(created_at=vecchio)
        res = svc.run(self.dir, category="business", before=svc.business_cutoff(60))
        self.assertEqual(res.archiviate, 1)
        self.assertFalse(AuditLog.objects.filter(id=self.a_ids[0]).exists())
        self.assertTrue(AuditLog.objects.filter(id__in=self.a_ids[1:]).count() == 3)
        self.assertEqual(AuditLog.objects.filter(id__in=self.b_ids).count(), 5)  # non è compito di business
        self.assertTrue((self.dir / "auditlog" / "2019-01" / "manifest.json").exists())

    def test_prune_archivi_120_mesi(self):
        root = self.dir / "auditlog"
        for m in ("2014-01", "2015-02", "2026-09"):
            svc.write_part(self.dir, m, [{"id": 1, "_categoria": "tecnico"}])
        # 2015-02 manomesso: non va eliminato
        p = next((root / "2015-02").glob("part-*.jsonl.gz"))
        p.write_bytes(b"manomesso")
        with self.assertRaises(svc.ArchiveError):
            svc.prune_archives(self.dir, keep_months=24)
        dry = svc.prune_archives(self.dir, today=date(2026, 10, 16))
        self.assertEqual({e["mese"] for e in dry}, {"2014-01", "2015-02"})
        self.assertTrue((root / "2014-01").exists())
        svc.prune_archives(self.dir, apply=True, today=date(2026, 10, 16))
        self.assertFalse((root / "2014-01").exists())
        self.assertTrue((root / "2015-02").exists())
        self.assertTrue((root / "2026-09").exists())

    def test_comando_run_richiede_archive_dir(self):
        with self.assertRaises(CommandError):
            call_command("audit_archive", "--run", stdout=io.StringIO())


class AuditArchiveModuloTests(TestCase):
    """``--modulo``: plan e run solo sulle righe dei moduli indicati (v6)."""

    def setUp(self):
        AuditLog.objects.all().delete()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.produzione = [
            _mk("auto_update", "produzione", {"model": "CartellaReportCMM", "pk": str(i),
                                              "modifiche": {"letta_il": {"old": "a", "new": "b"}}}).id
            for i in range(4)
        ]
        # riepilogo del P/N ricalcolato dal giro (classe D dalla v6): update nullo
        self.riepilogo = _mk("auto_update", "produzione", {
            "model": "ArticoloPN", "pk": "7", "modifiche": {"cpk_peggiore": {"old": 1.1, "new": 1.2},
                                                           "analisi_il": {"old": "a", "new": "b"}}}).id
        # anagrafica del P/N compilata a mano: resta
        self.anagrafica = _mk("auto_update", "produzione", {
            "model": "ArticoloPN", "pk": "7", "modifiche": {"descrizione": {"old": "", "new": "Staffa"}}}).id
        self.registro = [
            _mk("auto_insert", "registro_log", {"model": "AttivitaRaccolta", "pk": str(i), "valori": {"tipo": "lettura"}}).id
            for i in range(3)
        ]
        self.security = [
            _mk("auto_delete", "security", {"model": "WatchGuardAggiornamento", "pk": str(i), "valori": {"nome": "KB"}}).id
            for i in range(2)
        ]
        self.automazioni = [
            _mk("auto_insert", "automazioni", {"model": "AutomationRunLog", "pk": str(i), "valori": {"x": i}}).id
            for i in range(5)
        ]

    def test_normalizza_moduli(self):
        self.assertEqual(svc.normalizza_moduli(" Security, produzione ,,produzione"), ("produzione", "security"))
        self.assertEqual(svc.normalizza_moduli(["registro_log"]), ("registro_log",))
        self.assertEqual(svc.normalizza_moduli(None), ())
        self.assertEqual(svc.normalizza_moduli(" , "), ())

    def test_classi_v6_delle_righe(self):
        cat = {r.id: svc.classify_row({"azione": r.azione, "modulo": r.modulo, "dettaglio": r.dettaglio})
               for r in AuditLog.objects.all()}
        for i in self.produzione + self.registro + self.security + self.automazioni:
            self.assertEqual(cat[i], "tecnico")
        self.assertEqual(cat[self.riepilogo], "update_nullo")
        self.assertEqual(cat[self.anagrafica], "keep")

    def test_storico_del_registro_accessi_non_si_sposta(self):
        # fuori dall'audit dalla v8, ma le voci già scritte restano (scelta del 22/12/2026)
        self.assertEqual(audit_policy.classify_key("registro_log.eventoregistro"), "excluded")
        self.assertEqual(svc.classify_row({"azione": "auto_delete", "modulo": "registro_log",
                                           "dettaglio": {"model": "EventoRegistro", "pk": "1", "valori": {"account": "a"}}}), "keep")

    def test_plan_solo_i_moduli_chiesti(self):
        out = io.StringIO()
        call_command("audit_archive", "--plan", "--json", "--modulo", "produzione,registro_log,security", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["moduli"], ["produzione", "registro_log", "security"])
        self.assertEqual(payload["policy_version"], audit_policy.AUDIT_POLICY_VERSION)
        self.assertEqual(payload["righe_lette"], 4 + 2 + 3 + 2)          # le 5 di automazioni non si leggono nemmeno
        self.assertEqual(payload["righe_interessate"], 4 + 1 + 3 + 2)
        self.assertEqual({g["modulo"] for g in payload["gruppi"]}, {"produzione", "registro_log", "security"})
        tutto = io.StringIO()
        call_command("audit_archive", "--plan", "--json", stdout=tutto)
        self.assertEqual(json.loads(tutto.getvalue())["righe_interessate"], 4 + 1 + 3 + 2 + 5)
        testo = io.StringIO()
        call_command("audit_archive", "--plan", "--modulo", "produzione", stdout=testo)
        self.assertIn("moduli: produzione", testo.getvalue())

    def test_modulo_vuoto_rifiutato(self):
        with self.assertRaises(CommandError):
            call_command("audit_archive", "--plan", "--modulo", " , ", stdout=io.StringIO())

    def test_run_tocca_solo_i_moduli_chiesti(self):
        out = io.StringIO()
        call_command("audit_archive", "--run", "--json", "--archive-dir", str(self.dir), "--modulo", "produzione", stdout=out)
        payload = json.loads(out.getvalue())
        self.assertTrue(payload["completato"])
        self.assertEqual((payload["cancellate"], payload["moduli"]), (5, ["produzione"]))
        rimaste = set(AuditLog.objects.values_list("id", flat=True))
        self.assertEqual(rimaste, {self.anagrafica, *self.registro, *self.security, *self.automazioni})

    def test_ripresa_separata_per_scelta_di_moduli(self):
        svc.run(self.dir, moduli="produzione")
        stato = json.loads((self.dir / svc.STATE_FILE).read_text(encoding="utf-8"))["runs"]
        self.assertEqual(list(stato), ["policy:-:moduli=produzione"])
        # il giro senza filtro riparte dall'inizio: non eredita l'ultimo id del giro su produzione
        res = svc.run(self.dir)
        self.assertEqual(res.cancellate, 3 + 2 + 5)
        stato = json.loads((self.dir / svc.STATE_FILE).read_text(encoding="utf-8"))["runs"]
        self.assertEqual(set(stato), {"policy:-:moduli=produzione", "policy:-"})
        self.assertEqual(set(AuditLog.objects.values_list("id", flat=True)), {self.anagrafica})
