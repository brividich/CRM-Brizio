"""Organigramma ufficiale generato dai dati: livelli, elenchi, «Aggiorna dai dati», bozza automatica."""
import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from anagrafica.models import (
    AmbitoRuolo,
    DipendenteRuoloOperativo,
    OrganigrammaRevisione,
    OrganigrammaUfficiale,
    RuoloOperativo,
)
from anagrafica.services import organigramma_genera as gen
from anagrafica.services import organigramma_ufficiale as svc

User = get_user_model()


class _Albero(TestCase):
    """CEO > (OPM > CAR > OPE), (RDD > MSM); più un ruolo isolato con persone."""

    def setUp(self):
        def r(nome, padre=None, *persone):
            ruolo = RuoloOperativo.objects.create(nome=nome, sigla=nome, riporta_a=padre)
            for p in persone:
                DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=p, ruolo=ruolo)
            return ruolo

        self.ceo = r("CEO", None, 1)
        self.opm = r("OPM", self.ceo, 2)
        self.car = r("CAR", self.opm, 3, 4)
        self.ope = r("OPE", self.car, 5, 6, 7)
        self.rdd = r("RDD", self.ceo, 8)
        self.msm = r("MSM", self.rdd, 9)
        self.iso = r("ISOLATO", None, 10, 11)

    def ruoli(self, d):
        return {n["ruolo"] for n in d["nodi"]}

    def per_ruolo(self, d):
        return {n["ruolo"]: n for n in d["nodi"]}


class GeneraTests(_Albero):
    def test_tutti_i_livelli_un_riquadro_per_ruolo_con_tutti_i_titolari(self):
        d = gen.genera(None, radice_id=self.ceo.pk)
        self.assertEqual(self.ruoli(d), {self.ceo.pk, self.opm.pk, self.car.pk, self.ope.pk, self.rdd.pk, self.msm.pk})
        n = self.per_ruolo(d)
        self.assertTrue(all(x["tutti_titolari"] and not x["persona"] for x in d["nodi"]))
        self.assertEqual(n[self.ope.pk]["padre"], f"r{self.car.pk}")
        self.assertIsNone(n[self.ceo.pk]["padre"])
        self.assertEqual(d["foglio"]["origine"], {"radice": self.ceo.pk, "livelli": gen.LIVELLI_MAX, "elenchi": True, "auto": True})

    def test_livello_tagliato_mette_i_sottoposti_nell_elenco(self):
        d = gen.genera(None, radice_id=self.ceo.pk, livelli=2)
        self.assertEqual(self.ruoli(d), {self.ceo.pk, self.opm.pk, self.rdd.pk})
        n = self.per_ruolo(d)
        self.assertEqual(n[self.opm.pk]["elenco_ruoli"], [self.car.pk, self.ope.pk])
        self.assertEqual(n[self.rdd.pk]["elenco_ruoli"], [self.msm.pk])
        senza = gen.genera(None, radice_id=self.ceo.pk, livelli=2, elenco_sotto=False)
        self.assertTrue(all(not x["elenco_ruoli"] for x in senza["nodi"]))

    def test_da_un_ruolo_intermedio_e_vertici(self):
        d = gen.genera(None, radice_id=self.opm.pk)
        self.assertEqual(self.ruoli(d), {self.opm.pk, self.car.pk, self.ope.pk})
        v = gen.vertici(None)
        self.assertEqual(v[0]["id"], self.ceo.pk)
        self.assertEqual((v[0]["livelli"], v[0]["ruoli"]), (4, 6))
        self.assertNotIn(self.iso.pk, [x["id"] for x in v])
        self.assertEqual(gen.non_collegati(None), [{"id": self.iso.pk, "nome": "ISOLATO", "persone": 2}])

    def test_senza_radice_parte_dal_vertice_piu_ampio(self):
        self.assertIn(self.ceo.pk, self.ruoli(gen.genera(None)))

    def test_riquadri_non_si_sovrappongono(self):
        d = gen.genera(None, radice_id=self.ceo.pk)
        box = d["nodi"]
        for i, a in enumerate(box):
            for b in box[i + 1:]:
                sovrapposti = (a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                               and a["y"] < b["y"] + 40 and b["y"] < a["y"] + 40)
                self.assertFalse(sovrapposti, (a["id"], b["id"]))

    def test_origine_resta_nel_foglio_e_si_pulisce(self):
        f = svc.normalizza_foglio({"origine": {"radice": "7", "livelli": 99, "elenchi": False, "extra": 1}})
        self.assertEqual(f["origine"], {"radice": 7, "livelli": gen.LIVELLI_MAX, "elenchi": False, "auto": True})
        self.assertIsNone(svc.normalizza_foglio({"origine": "x"})["origine"])


class AggiornaTests(_Albero):
    def test_tiene_i_ritocchi_e_aggiunge_i_ruoli_nuovi(self):
        d = gen.genera(None, radice_id=self.ceo.pk)
        n = self.per_ruolo(d)[self.opm.pk]
        n.update({"x": 900, "y": 700, "colore": "#be123c", "reparto": "OPERATIONS DEPT"})
        d["nodi"].append({"id": "n1", "tipo": "box", "titolo": "Consulente", "x": 5, "y": 5, "w": 200, "h": 40})
        nuovo_ruolo = RuoloOperativo.objects.create(nome="LOG", riporta_a=self.opm)
        self.msm.riporta_a = None
        self.msm.save()
        a = gen.aggiorna(d, None)
        per = self.per_ruolo(a)
        self.assertEqual((per[self.opm.pk]["x"], per[self.opm.pk]["y"], per[self.opm.pk]["colore"], per[self.opm.pk]["reparto"]),
                         (900, 700, "#be123c", "OPERATIONS DEPT"))
        self.assertIn(nuovo_ruolo.pk, per)
        self.assertEqual(per[nuovo_ruolo.pk]["padre"], f"r{self.opm.pk}")
        self.assertEqual(per[nuovo_ruolo.pk]["x"], 900 + gen.RIENTRO)
        self.assertNotIn(self.msm.pk, per)  # uscito dall'albero del CEO
        self.assertIn("n1", [x["id"] for x in a["nodi"]])  # testo libero resta
        tipi = {r["tipo"] for r in gen.cambia_struttura(svc.normalizza(d), a)}
        self.assertEqual(tipi, {"aggiunto", "tolto"})

    def test_disegno_a_mano_non_si_aggiorna(self):
        with self.assertRaises(ValueError):
            gen.aggiorna(svc.vuoto(), None)


class BozzaAutomaticaTests(_Albero):
    def _org(self, **kw):
        dati = gen.genera(None, radice_id=self.ceo.pk, **kw)
        org = OrganigrammaUfficiale.objects.create(nome="Aziendale T")
        OrganigrammaRevisione.objects.create(organigramma=org, numero=1, dati=dati, data_emissione="2026-11-30")
        return org

    def test_ruolo_nuovo_crea_la_bozza_dalla_revisione(self):
        org = self._org()
        with self.captureOnCommitCallbacks(execute=True):
            RuoloOperativo.objects.create(nome="QUA", riporta_a=self.ceo)
        org.refresh_from_db()
        self.assertIsNotNone(org.bozza)
        self.assertIsNone(org.bozza_aggiornata_da)
        self.assertEqual(org.revisioni.count(), 1)  # nessuna pubblicazione automatica
        self.assertTrue(any(n["id"].startswith("r") and n["ruolo"] for n in org.bozza["nodi"]))

    def test_senza_cambi_di_struttura_niente_bozza(self):
        org = self._org()
        with self.captureOnCommitCallbacks(execute=True):
            DipendenteRuoloOperativo.objects.create(legacy_anagrafica_id=50, ruolo=self.car)
            self.car.descrizione = "x"
            self.car.save(update_fields=["descrizione"])
            self.car.save()
        org.refresh_from_db()
        self.assertIsNone(org.bozza)

    def test_auto_spento_non_tocca(self):
        org = self._org(auto=False)
        with self.captureOnCommitCallbacks(execute=True):
            RuoloOperativo.objects.create(nome="QUA", riporta_a=self.ceo)
        org.refresh_from_db()
        self.assertIsNone(org.bozza)


class VisteTests(_Albero):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("orggen", "orggen@test.local", "x")
        from core.models import UserOnboarding

        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)

    def test_nuovo_dai_dati(self):
        r = self.client.post(reverse("anagrafica:organigramma_ufficiale_nuovo"), {
            "nome": "Dai dati T", "parti": "dati", "radice": self.ceo.pk, "livelli": 2, "elenchi": "1", "auto": "1"})
        self.assertEqual(r.status_code, 302)
        org = OrganigrammaUfficiale.objects.get(nome="Dai dati T")
        self.assertEqual(self.ruoli(org.bozza), {self.ceo.pk, self.opm.pk, self.rdd.pk})
        self.assertEqual(org.bozza["foglio"]["origine"]["livelli"], 2)

    def test_api_genera_risponde_col_disegno_senza_salvarlo(self):
        org = OrganigrammaUfficiale.objects.create(nome="Vuoto T", bozza=svc.vuoto())
        url = reverse("anagrafica:organigramma_ufficiale_bozza", args=[org.pk])
        r = self.client.post(url, json.dumps({"genera": {"modo": "nuovo", "radice": self.opm.pk, "livelli": 3}, "disegno": svc.vuoto()}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.ruoli(r.json()["disegno"]), {self.opm.pk, self.car.pk, self.ope.pk})
        org.refresh_from_db()
        self.assertEqual(org.bozza["nodi"], [])
        # «Aggiorna» con le regole della finestra tiene i riquadri a mano già presenti.
        a_mano = svc.normalizza({"nodi": [{"id": "n1", "tipo": "box", "titolo": "Consulente"}]})
        r = self.client.post(url, json.dumps({"genera": {"modo": "aggiorna", "radice": self.rdd.pk}, "disegno": a_mano}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        ids = {n["id"] for n in r.json()["disegno"]["nodi"]}
        self.assertEqual(ids, {"n1", f"r{self.rdd.pk}", f"r{self.msm.pk}"})
        r = self.client.post(url, "non json", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_tela_e_elenco_mostrano_dai_dati(self):
        org = OrganigrammaUfficiale.objects.create(nome="Tela T", bozza=svc.vuoto())
        r = self.client.get(reverse("anagrafica:organigramma_ufficiale_disegna", args=[org.pk]))
        self.assertContains(r, "⚙ Dai dati")
        self.assertContains(r, "Restano fuori perché non hanno né superiore né sottoposti")
        r = self.client.get(reverse("anagrafica:organigramma_ufficiale"))
        self.assertContains(r, "Dai ruoli del portale (si aggiorna da solo)")
