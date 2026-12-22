"""Controllo dimensionale veloce e ordinato (29/11): base fissa dei limiti di controllo, pagine che leggono solo la
parte d'analisi che serve, analisi non aggiornata mostrata con ricalcolo in coda, P/N attivi e fermi, programmi in uso,
quote unite, analisi compressa. Dati sintetici."""
import json
import random
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse

from . import articoli, spc
from . import report_cmm_indice as cmm
from . import report_cmm_pagine as pagine
from .models import AliasQuotaCMM, ArticoloPN, QuotaCapacita
from .tests_quote_migliorie import QuoteBase

JS = Path(__file__).parent / "static" / "produzione" / "js" / "spc.js"


class BaseFormuleTests(SimpleTestCase):
    def test_base_riferimento(self):
        rnd = random.Random(5)
        xs = [10 + rnd.gauss(0, 0.002) for _ in range(40)]
        self.assertIsNone(spc.base_riferimento(xs[:24]))              # meno di 25 pezzi: limiti provvisori
        b = spc.base_riferimento(xs)
        self.assertEqual(b["n"], 25)
        self.assertAlmostEqual(b["centro"], spc.media(xs[:25]), places=9)
        con_anomalo = xs[:10] + [10.5] + xs[11:]                     # un pezzo anomalo nella base non la sporca
        self.assertLess(abs(spc.base_riferimento(con_anomalo)["centro"] - b["centro"]), 0.002)

    def test_limiti_fissi_non_si_allargano(self):
        rnd = random.Random(6)
        xs = [10 + rnd.gauss(0, 0.002) for _ in range(30)] + [10.01 + rnd.gauss(0, 0.002) for _ in range(20)]
        rif = spc.base_riferimento(xs)
        fissi, tutti = spc.limiti_controllo(xs, rif=rif), spc.limiti_controllo(xs)
        self.assertTrue(fissi["fissi"])
        self.assertFalse(tutti["fissi"])
        self.assertLess(fissi["lcs"], tutti["lcs"])                   # lo spostamento recente allarga solo quelli su tutti
        self.assertIn(2, {g["regola"] for g in spc.segnali(xs, rif=rif)})

    def test_parita_js(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node non disponibile")
        rnd = random.Random(7)
        xs = [round(10 + rnd.gauss(0, 0.002), 6) for _ in range(30)] + [round(10.006 + rnd.gauss(0, 0.002), 6) for _ in range(15)]
        script = JS.read_text(encoding="utf-8") + f"""
const xs = {json.dumps(xs)};
const b = SPC.base_riferimento(xs), l = SPC.limiti_controllo(xs, null, b);
console.log(JSON.stringify({{b: b, lcs: l.lcs, fissi: l.fissi, segnali: SPC.segnali(xs, null, b).map(g => [String(g.regola), g.da, g.a]),
  poco: SPC.base_riferimento(xs.slice(0, 20))}}));
"""
        j = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)
        b = spc.base_riferimento(xs)
        self.assertAlmostEqual(j["b"]["centro"], b["centro"], places=12)
        self.assertAlmostEqual(j["b"]["sigma"], b["sigma"], places=12)
        self.assertAlmostEqual(j["lcs"], spc.limiti_controllo(xs, rif=b)["lcs"], places=12)
        self.assertTrue(j["fissi"])
        self.assertEqual(j["segnali"], [[str(g["regola"]), g["da"], g["a"]] for g in spc.segnali(xs, rif=b)])
        self.assertIsNone(j["poco"])


class VeloceBase(QuoteBase):
    def setUp(self):
        super().setUp()
        cmm.imposta_calcolo(finestra_=30)
        self.giorno = date.today() - timedelta(days=60)

    def serie(self, n, media=10.0, da=0, prog="PRG_A", tol=0.02, seme=1):
        rnd = random.Random(seme)
        for i in range(n):
            self.report(f"SN{da + i:03d}", [("D10", round(media + rnd.gauss(0, 0.002), 5), 10.0, tol, -tol)], prog=prog,
                        giorni=(da + i) // 2)


class BaseSalvataTests(VeloceBase):
    def test_rifare_l_analisi_aggiorna_le_quote_una_per_riga(self):
        # 14/12/2026: ``bulk_update`` (un CASE WHEN per riga e per campo) costava a SQL Server 1,8 s di compilazione a lotto
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.serie(30)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        q = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        self.serie(5, da=30, seme=4)
        with CaptureQueriesContext(connection) as viste:
            articoli.analizza(ArticoloPN.objects.get(pn="PN-ALFA-1"))
        aggiornamenti = [x["sql"] for x in viste if x["sql"].upper().startswith("UPDATE") and "quotacapacita" in x["sql"]]
        self.assertEqual(len(aggiornamenti), 1)
        self.assertNotIn("CASE", aggiornamenti[0].upper())
        dopo = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        self.assertEqual(dopo.pk, q.pk)                 # stessa riga, aggiornata in posto
        self.assertTrue(dopo.dati_z)
        self.assertGreater(dopo.aggiornato_il, q.aggiornato_il)

    def test_la_base_resta_fissa_e_si_rifa_con_la_tolleranza(self):
        self.serie(30)
        a = ArticoloPN.objects.create(pn="PN-ALFA-1")
        articoli.analizza(a)
        q = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        self.assertEqual(q.base_n, 25)
        self.assertFalse(q.base_manuale)
        centro = q.base_centro
        # 20 pezzi spostati: la base salvata non cambia, i limiti restano quelli e il segnale si vede
        self.serie(20, media=10.008, da=30, seme=2)
        articoli.analizza(ArticoloPN.objects.get(pn="PN-ALFA-1"))
        q.refresh_from_db()
        self.assertAlmostEqual(q.base_centro, centro, places=12)
        r = cmm.analisi_salvata("PN-ALFA-1", pk=q.pk)[0]
        self.assertTrue(r["controllo"]["fissi"])
        self.assertAlmostEqual(r["controllo"]["centro"], centro, places=12)
        self.assertTrue(r["segnali"])
        # la tolleranza cambia: la base vecchia non vale più, ne arriva una nuova quando ci sono 25 pezzi
        self.serie(10, da=50, tol=0.015, seme=3)
        articoli.analizza(ArticoloPN.objects.get(pn="PN-ALFA-1"))
        q.refresh_from_db()
        self.assertEqual(q.base_n, 0)
        self.assertIsNone(q.base_centro)
        self.assertFalse(cmm.analisi_salvata("PN-ALFA-1", pk=q.pk)[0]["controllo"]["fissi"])

    def test_base_scelta_a_mano(self):
        self.serie(40)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        q = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        url = reverse("produzione:api_quota_base", args=[q.pk])
        self.assertEqual(self.client.post(url, json.dumps({"report": "x"}), content_type="application/json").status_code, 400)
        da = cmm.ReportCMM.objects.get(seriale="SN012")
        with mock.patch("produzione.tasks.accoda_analisi") as coda:
            r = self.client.post(url, json.dumps({"report": da.pk}), content_type="application/json")
        self.assertEqual(r.json(), {"ok": True})
        coda.assert_called_once()
        self.assertTrue(ArticoloPN.objects.get(pn="PN-ALFA-1").da_rifare)
        articoli.analizza(ArticoloPN.objects.get(pn="PN-ALFA-1"))
        q.refresh_from_db()
        self.assertTrue(q.base_manuale)
        self.assertEqual((q.base_report, q.base_n), (da.pk, 25))
        self.assertEqual(q.base_da, self.admin)
        self.assertFalse(ArticoloPN.objects.get(pn="PN-ALFA-1").da_rifare)
        with mock.patch("produzione.tasks.accoda_analisi"):
            self.client.post(url, json.dumps({"report": "auto"}), content_type="application/json")
        articoli.analizza(ArticoloPN.objects.get(pn="PN-ALFA-1"))
        q.refresh_from_db()
        self.assertFalse(q.base_manuale)

    def test_base_serve_il_permesso(self):
        from tasks.tests_utils import _create_user_with_legacy

        self.serie(5)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        q = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        self.client.force_login(_create_user_with_legacy(username="prod-op9", legacy_user_id=689, role_id=2, role_name="operatore"))
        r = self.client.post(reverse("produzione:api_quota_base", args=[q.pk]), json.dumps({"report": "auto"}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 403)


class LettureMiratiTests(VeloceBase):
    def test_scheda_decomprime_solo_la_quota_scelta(self):
        for k, prog in enumerate(("PRG_A", "PRG_B", "PRG_C")):
            self.serie(12, da=k * 20, prog=prog, seme=k)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        self.assertEqual(QuotaCapacita.objects.filter(pn="PN-ALFA-1").count(), 3)
        vero = cmm.decomprimi
        with mock.patch.object(cmm, "decomprimi", side_effect=vero) as dec, \
                mock.patch.object(cmm, "analisi_pn", side_effect=AssertionError("non deve ricalcolare")):
            d = pagine.qualita_pn("PN-ALFA-1")
        self.assertEqual(dec.call_count, 1)
        self.assertEqual(len(d["programmi"]), 3)
        self.assertEqual(sum(1 for p in d["programmi"] if p.get("aperto")), 1)
        self.assertTrue(d["grafico"]["serie"])
        # i rami chiusi si caricano quando li apri
        pagina = self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]), {"frammento": "programma", "p": "PRG_B"})
        self.assertContains(pagina, "D10")
        self.assertContains(pagina, "prot-foglia")

    def test_pagina_del_report_legge_solo_il_suo_programma(self):
        self.serie(10, prog="PRG_A")
        self.serie(10, da=20, prog="PRG_B", seme=4)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        r = cmm.ReportCMM.objects.filter(programma_base="PRG_B").first()
        vero = cmm.decomprimi
        with mock.patch.object(cmm, "decomprimi", side_effect=vero) as dec:
            pagina = self.client.get(reverse("produzione:report_cmm", args=[r.pk]))
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(dec.call_count, 1)

    def test_analisi_vecchia_mostrata_con_avviso(self):
        self.serie(10)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        q = QuotaCapacita.objects.get(pn="PN-ALFA-1")
        ArticoloPN.objects.filter(pn="PN-ALFA-1").update(da_rifare=True)
        with mock.patch("produzione.tasks.accoda_analisi") as coda, \
                mock.patch.object(cmm, "analisi_pn", side_effect=AssertionError("non deve ricalcolare")):
            pagina = self.client.get(reverse("produzione:quota", args=[q.pk]))
        self.assertContains(pagina, "In aggiornamento")
        coda.assert_called_with("PN-ALFA-1")

    def test_mai_analizzato_si_calcola_e_va_in_coda(self):
        self.serie(6)
        ArticoloPN.objects.create(pn="PN-ALFA-1")
        with mock.patch("produzione.tasks.accoda_analisi") as coda:
            righe = cmm.analisi_salvata("PN-ALFA-1")
        self.assertEqual(len(righe), 1)
        coda.assert_called_with("PN-ALFA-1")


class AttiviFermiTests(VeloceBase):
    def test_fermo_non_e_da_guardare(self):
        self.giorno = date.today() - timedelta(days=400)
        self.report("SN1", [("D10", 10.05, 10.0, 0.02, -0.02)])            # fuori, ma più di un anno fa
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        righe = {r["pn"]: r for r in cmm.cruscotto()}
        self.assertFalse(righe["PN-ALFA-1"]["attivo"])
        self.assertFalse(righe["PN-ALFA-1"]["da_guardare"])
        pagina = self.client.get(reverse("produzione:quote_cruscotto"), {"f": "fermi"}, follow=True)
        self.assertEqual([r["a"].pn for r in pagina.context["pagina"]], ["PN-ALFA-1"])
        self.assertContains(pagina, "fermo")
        r = self.client.get(reverse("produzione:pn_elenco")).context["pagina"][0]        # c'è solo per l'anomalia aperta
        self.assertEqual((r["cmm"]["da_guardare"], r["anomalie"]), (False, 1))
        self.assertEqual(list(pagina.context["quote_guardare"]), [])

    def test_programma_non_piu_usato_non_conta(self):
        self.giorno = date.today() - timedelta(days=300)
        self.report("SN1", [("D10", 10.05, 10.0, 0.02, -0.02)], prog="PRG_VECCHIO")     # fuori sul programma vecchio
        self.giorno = date.today() - timedelta(days=5)
        self.serie(6, prog="PRG_NUOVO")
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        a = ArticoloPN.objects.get(pn="PN-ALFA-1")
        self.assertEqual(a.quote_fuori_ultimo, 0)
        self.assertFalse(QuotaCapacita.objects.get(prog="PRG_VECCHIO").attiva)
        self.assertTrue(QuotaCapacita.objects.get(prog="PRG_NUOVO").attiva)
        d = pagine.qualita_pn("PN-ALFA-1")
        self.assertEqual([p["in_uso"] for p in d["programmi"]], [True, False])       # i programmi vecchi in fondo
        self.assertEqual(d["conta"]["fuori"], 0)


class UniteECompresseTests(VeloceBase):
    def test_unire_quote_rimette_in_coda(self):
        self.serie(6)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        with mock.patch("produzione.tasks.accoda_analisi") as coda:
            r = self.client.post(reverse("produzione:api_quote_alias"), json.dumps({
                "pn": "PN-ALFA-1", "prog_origine": "PRG_B", "quota_origine": "D10|10.0000",
                "prog_destinazione": "PRG_A", "quota_destinazione": "D10|10.0000"}), content_type="application/json")
            self.assertEqual(r.json()["ok"], True)
            self.assertTrue(ArticoloPN.objects.get(pn="PN-ALFA-1").da_rifare)
            self.assertFalse(cmm.stato_analisi("PN-ALFA-1")["aggiornata"])
            self.client.post(reverse("produzione:api_quote_alias_elimina", args=[AliasQuotaCMM.objects.get().pk]))
        self.assertEqual(coda.call_count, 2)

    def test_comprimi_vecchie(self):
        QuotaCapacita.objects.create(pn="PN-0001", prog="P", quota_id="Q|1.0000", nome="Q", nominale=1.0,
                                     dati=json.dumps({"serie": [[1.0, 0, 1]], "prog": "P", "quota": {"id": "Q|1.0000", "nome": "Q"}}))
        self.assertEqual(cmm.comprimi_vecchie(5), 1)
        q = QuotaCapacita.objects.get(pn="PN-0001")
        self.assertEqual(q.dati, "")
        self.assertEqual(cmm.decomprimi(q.dati_z)["serie"], [[1.0, 0, 1]])
        self.assertEqual(cmm.comprimi_vecchie(5), 0)


class SpazioTests(VeloceBase):
    def test_il_giro_non_riempie_la_cache_ne_l_audit(self):
        from django.core.cache import cache

        from core.audit_policy import EXCLUDED_MODELS
        from core.models import AuditLog

        self.serie(6)
        cache.clear()
        a = ArticoloPN.objects.create(pn="PN-ALFA-1")
        prima = AuditLog.objects.filter(modulo="produzione", azione__startswith="auto_").exclude(dettaglio__model="ArticoloPN").count()
        with mock.patch.object(cache, "set", wraps=cache.set) as scrivi:
            articoli.analizza(a)
        self.assertFalse([c for c in scrivi.call_args_list if "prod_cmm_analisi" in str(c.args[0])])
        self.assertTrue({"produzione.cartellareportcmm", "produzione.misuracmm", "produzione.reportcmm",
                         "produzione.quotacapacita"} <= EXCLUDED_MODELS)
        dopo = AuditLog.objects.filter(modulo="produzione", azione__startswith="auto_").exclude(dettaglio__model="ArticoloPN").count()
        self.assertEqual(dopo - prima, 0)          # niente righe d'audit per quote e misure calcolate dal giro


class LimitiVisibiliTests(VeloceBase):
    def test_restrizioni_scritte_in_pagina(self):
        self.giorno = date.today() - timedelta(days=400)
        self.report("SN1", [("D10", 10.05, 10.0, 0.02, -0.02)])
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        pagina = self.client.get(reverse("produzione:pn_elenco"))
        self.assertContains(pagina, "Solo i P/N da guardare: 1 di 2.")
        self.assertContains(pagina, "«Tutti» per gli altri")
        self.assertContains(self.client.get(reverse("produzione:pn_elenco"), {"mostra": "attivi"}), "1 fermi esclusi")
        self.assertContains(self.client.get(reverse("produzione:pn_elenco"), {"q": "ALFA"}), "Tutti i P/N con questi filtri: 1.")

    def test_quote_da_guardare_dice_il_totale(self):
        self.serie(30, media=10.018, seme=8)             # quota vicina al limite: sotto obiettivo
        for k in range(3):
            self.serie(30, media=10.018, prog=f"PRG_{k}", seme=9 + k)
        articoli.analizza(ArticoloPN.objects.create(pn="PN-ALFA-1"))
        tot = {}
        out = cmm.quote_da_guardare_tutte(["PN-ALFA-1"], quante=2, totale=tot)
        self.assertEqual(len(out), 2)
        self.assertEqual(tot["n"], 4)
        self.assertEqual(cmm.quote_da_guardare_conta("PN-ALFA-1"), 4)
