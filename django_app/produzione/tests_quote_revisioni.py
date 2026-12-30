"""La stessa quota fra le revisioni del programma CMM: ballon rinominati, ballon riusati, fori uguali. Dati inventati."""
from __future__ import annotations

from django.core.cache import cache
from django.test import SimpleTestCase
from django.urls import reverse

from . import quote_revisioni as rev
from . import report_cmm_indice as cmm
from .models import AliasQuotaCMM, ArticoloPN, MisuraCMM, QuotaCapacita, ReportCMM
from .tests_quote_migliorie import QuoteBase


def q(descr, tipo="diameter", nom=10.0, mmc=False):
    return {"tipo": tipo, "mmc": mmc, "nominale": nom, "descrizione": rev.descrizione(descr)}


class AbbinaTests(SimpleTestCase):
    def test_rinominata_con_descrizione_uguale(self):
        m = rev.abbina([("P_REV1", {"13|10.0000": q("Diametro -D-")}), ("P_REV0", {"8|10.0000": q("DIAMETRO  - D -")})])
        self.assertEqual(m, {("P_REV0", "8|10.0000"): "13|10.0000"})

    def test_ballon_riusato_per_un_altra_caratteristica(self):
        m = rev.abbina([("P_REV1", {"4|0.0000": q("Gola", "roundness", 0.0)}), ("P_REV0", {"4|0.0000": q("Piano", "parallelism", 0.0)})])
        self.assertEqual(m, {("P_REV0", "4|0.0000"): "4(REV0)|0.0000"})

    def test_scambio_di_lato(self):
        nuova = {"31,01|95.0000": q("Foro G lato F", nom=95.0), "31,02|95.0000": q("Foro G lato D", nom=95.0)}
        vecchia = {"31,00|95.0000": q("Foro G lato F", nom=95.0), "31,01|95.0000": q("Foro G lato D", nom=95.0)}
        self.assertEqual(rev.abbina([("P_REV1", nuova), ("P_REV0", vecchia)]),
                         {("P_REV0", "31,00|95.0000"): "31,01|95.0000", ("P_REV0", "31,01|95.0000"): "31,02|95.0000"})

    def test_fori_uguali_e_descrizioni_simili_non_si_abbinano_da_soli(self):
        nuova = {"66,01|6.8000": q("Dieci fori", nom=6.8), "66,02|6.8000": q("Dieci fori", nom=6.8), "10|2.8000": q("Profondita gola lato F", nom=2.8)}
        vecchia = {"59,00|6.8000": q("Dieci fori", nom=6.8), "59,01|6.8000": q("Dieci fori", nom=6.8), "15|2.8000": q("Gola profondita F", nom=2.8)}
        self.assertEqual(rev.abbina([("P_REV1", nuova), ("P_REV0", vecchia)]), {})

    def test_stesso_nome_resta_unito_e_senza_descrizione_non_si_abbina(self):
        self.assertEqual(rev.abbina([("P_REV1", {"9|5.0000": q("Altre", nom=5.0)}), ("P_REV0", {"9|5.0000": q("Diametri vari", nom=5.0)})]), {})
        self.assertEqual(rev.abbina([("P_REV1", {"9|5.0000": q("", nom=5.0)}), ("P_REV0", {"7|5.0000": q("", nom=5.0)})]), {})

    def test_unita_a_mano_vince_e_mai_due_quote_sullo_stesso_id(self):
        versioni = [("P_REV1", {"13|10.0000": q("Foro D")}), ("P_REV0", {"8|10.0000": q("Foro D"), "13|10.0000": q("Foro Z")})]
        self.assertEqual(rev.abbina(versioni), {("P_REV0", "8|10.0000"): "13|10.0000", ("P_REV0", "13|10.0000"): "13(REV0)|10.0000"})
        self.assertNotIn(("P_REV0", "8|10.0000"), rev.abbina(versioni, {"8|10.0000"}))

    def test_titolo_riscritto_o_tagliato_non_divide(self):
        for vecchio, nuovo in (("Foratura superiore ...", "=== Foratura superiore sede D. 20 ==="), ("Ballone 406 foglio 27", "Generatore N2")):
            self.assertEqual(rev.abbina([("P_REV1", {"Rot AG|0.0000": q(nuovo, "roundness", 0.0)}), ("P_REV0", {"Rot AG|0.0000": q(vecchio, "roundness", 0.0)})]), {})
        self.assertEqual(rev.tipo_canonico("Distance"), rev.tipo_canonico("length"))

    def test_non_prende_il_posto_di_una_omonima_uguale(self):
        nuova = {"C3|176.0000": q("Foratura superiore", "position", 176.0)}
        vecchia = {"C3|176.0000": q("Foratura superio...", "position", 176.0), "SM3|176.0000": q("Foratura superiore", "position", 176.0)}
        self.assertEqual(rev.abbina([("P_REV1", nuova), ("P_REV0", vecchia)]), {})

    def test_tipo_cambiato_di_etichetta_non_divide(self):
        a, b = q("Tre fori", "diameter", 0.0), q("Tre fori", "position", 0.0)
        a["tolleranza"] = b["tolleranza"] = (0.25, 0.0)
        self.assertTrue(rev.compatibili(a, b))
        self.assertFalse(rev.compatibili(a, b, rinumerata=True))
        b["tolleranza"] = (0.05, 0.0)
        self.assertFalse(rev.compatibili(a, b))

    def test_ballon_rinumerati_conta_anche_la_descrizione(self):
        nuova = {f"{k + 20}|{k}.0000": q(f"Foro {k}", nom=float(k)) for k in range(1, 4)}
        vecchia = {f"{k}|{k}.0000": q(f"Foro {k}", nom=float(k)) for k in range(1, 4)}
        nuova["60,01|0.0000"], vecchia["60,01|0.0000"] = q("Diametro 43", "position", 0.0), q("Lamatura dei fori NTA", "position", 0.0)
        self.assertEqual(rev.abbina([("P_REV1", nuova), ("P_REV0", vecchia)])[("P_REV0", "60,01|0.0000")], "60,01(REV0)|0.0000")

    def test_revisioni_con_la_stessa_sigla_restano_distinte(self):
        x = lambda t: {"4|0.0000": q("", t, 0.0)}
        m = rev.abbina([("P_REV1", x("roundness")), ("P_REV0_BIS", x("flatness")), ("P_REV0", x("parallelism"))])
        self.assertEqual(m, {("P_REV0_BIS", "4|0.0000"): "4(REV0_BIS)|0.0000", ("P_REV0", "4|0.0000"): "4(REV0)|0.0000"})

    def test_separata_una_volta_sola_fra_piu_revisioni(self):
        m = rev.abbina([("P_REV2", {"4|0.0000": q("", "roundness", 0.0)}), ("P_REV1", {"4|0.0000": q("", "flatness", 0.0)}),
                        ("P_REV0", {"4|0.0000": q("", "flatness", 0.0)})])
        self.assertEqual(set(m.values()), {"4(REV1)|0.0000"})

    def test_tre_revisioni(self):
        m = rev.abbina([("P_REV2", {"3|1.0000": q("A", nom=1.0)}), ("P_REV1", {"2|1.0000": q("A", nom=1.0)}), ("P_REV0", {"1|1.0000": q("A", nom=1.0)})])
        self.assertEqual(set(m.values()), {"3|1.0000"})


class PagineTests(QuoteBase):
    def pezzo(self, sn, revisione, giorni, righe):
        r = self.report(sn, [], giorni=giorni)
        ReportCMM.objects.filter(pk=r.pk).update(programma=f"PRG_A_{revisione}", righe=len(righe))
        r.refresh_from_db()
        for k, (nome, tipo, descr, x, nom, ts) in enumerate(righe):
            MisuraCMM.objects.create(report=r, indice=k, nome=nome, chiave=cmm.chiave_quota(nome), tipo=tipo, sezione=descr,
                                     misurato=x, nominale=nom, tol_sup=ts, tol_inf=0.0, fuori=False)
        return r

    def setUp(self):
        super().setUp()
        self.vecchi = [self.pezzo(f"SN{i}", "REV0", i, [("008,00", "diameter", "FORO -D-", 34.01, 34.0, 0.039),
                                                       ("004,01", "parallelism", "PIANO -E- lato F", 0.06, 0.0, 0.1)]) for i in range(4)]
        self.nuovi = [self.pezzo(f"SN{i}", "REV1", i, [("013,00", "diameter", "FORO -D-", 34.02, 34.0, 0.039),
                                                      ("004,01", "roundness", "GOLA lato F", 0.02, 0.0, 0.1)]) for i in range(4, 7)]
        cache.clear()

    def test_storico_unico_e_caratteristiche_separate(self):
        d = cmm.dati_programma("PN-ALFA-1", "PRG_A")
        per_id = {x["id"]: (x, v) for x, v in zip(d["quote"], d["valori"])}
        self.assertEqual(set(per_id), {"013,00|34.0000", "004,01|0.0000", "004,01(REV0)|0.0000"})
        foro, valori = per_id["013,00|34.0000"]
        self.assertEqual((foro["nome"], len(valori), foro["prima"]), ("013,00", 7, [{"rev": "REV0", "nome": "008,00"}]))
        self.assertEqual([v[1] for v in per_id["004,01|0.0000"][1]], [0.02] * 3)
        self.assertEqual((per_id["004,01(REV0)|0.0000"][0]["nome"], len(per_id["004,01(REV0)|0.0000"][1])), ("004,01 (REV0)", 4))

    def test_report_pannello_e_confronto_seguono_la_quota(self):
        from .report_cmm_pagine import confronta, righe_report

        righe = {r["m"].nome: r for r in righe_report(self.vecchi[0])["righe"]}
        self.assertEqual((righe["008,00"]["id"], righe["008,00"]["n"]), ("013,00|34.0000", 7))
        self.assertEqual(righe["004,01"]["id"], "004,01(REV0)|0.0000")
        primo_nuovo = {r["m"].nome: r for r in righe_report(self.nuovi[0])["righe"]}
        self.assertAlmostEqual(primo_nuovo["013,00"]["delta"], 0.01)                # contro 008,00 del pezzo prima
        self.assertIsNone(primo_nuovo["004,01"]["delta"])
        self.assertEqual(confronta([self.vecchi[0], self.nuovi[0]])["totale"], 3)
        self.assertEqual(self.client.get(reverse("produzione:report_cmm", args=[self.vecchi[0].pk])).status_code, 200)

    def test_filtro_misure(self):
        def nomi(qid):
            return sorted(MisuraCMM.objects.filter(rev.filtro_misure("PN-ALFA-1", "PRG_A", qid), report__pn="PN-ALFA-1").order_by().values_list("nome", "tipo").distinct())
        self.assertEqual(nomi("013,00|34.0000"), [("008,00", "diameter"), ("013,00", "diameter")])
        self.assertEqual(nomi("004,01|0.0000"), [("004,01", "roundness")])
        self.assertEqual(nomi("004,01(REV0)|0.0000"), [("004,01", "parallelism")])

    def test_unita_a_mano_e_candidati(self):
        ids = [x["id"] for x in self.client.get(reverse("produzione:api_quote_candidati"), {"pn": "PN-ALFA-1"}).json()["quote"]]
        self.assertEqual(sorted(ids), ["004,01(REV0)|0.0000", "004,01|0.0000", "013,00|34.0000"])
        AliasQuotaCMM.objects.create(pn="PN-ALFA-1", prog_origine="PRG_A", quota_origine="004,01(REV0)|0.0000",
                                     prog_destinazione="PRG_A", quota_destinazione="004,01|0.0000")
        d = cmm.dati_programma("PN-ALFA-1", "PRG_A")
        self.assertEqual({x["id"]: len(v) for x, v in zip(d["quote"], d["valori"])}, {"013,00|34.0000": 7, "004,01|0.0000": 7})

    def test_analisi_salvata_e_migrazione(self):
        from importlib import import_module

        from django.apps import apps

        from .articoli import analizza

        a = ArticoloPN.objects.create(pn="PN-ALFA-1")
        analizza(a)
        self.assertEqual(dict(QuotaCapacita.objects.filter(pn=a.pn).values_list("quota_id", "n")),
                         {"013,00|34.0000": 7, "004,01|0.0000": 3, "004,01(REV0)|0.0000": 4})
        import_module("produzione.migrations.0024_quote_fra_revisioni").da_rifare(apps, None)
        a.refresh_from_db()
        self.assertTrue(a.da_rifare)

    def test_una_revisione_sola_non_cambia(self):
        ReportCMM.objects.filter(pk__in=[r.pk for r in self.vecchi]).delete()
        self.assertEqual(rev.mappa("PN-ALFA-1", "PRG_A"), {})
