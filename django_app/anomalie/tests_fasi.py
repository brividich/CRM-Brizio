"""Fase di controllo successiva sullo stesso OP: caporeparto di fase, mail, accessi, misure precedenti. Dati sintetici."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse

from anomalie import controllo_service as cs
from anomalie import decisione_qualita as dq
from anomalie import fasi, incaricati
from anomalie.quality_models import AnomaliaBlocco, AnomaliaControllo, AnomaliaIncaricato, AnomaliaSegnalazioneMeta

from .tests_controlli_gruppo import _GruppoBase

OP = "OP/2026/4545"
RECS = [{"email": "capo@example.invalid", "display": "Capo Esempio", "role": "CC"},
        {"email": "car@example.invalid", "display": "Car Esempio", "role": "CAR"}]
CONTATTI = {9201: ("carla@example.invalid", "REPARTO CARLA"), 9202: ("", "SENZA MAIL")}


@override_settings(LEGACY_AUTH_ENABLED=False, SETUP_WIZARD_REQUIRED=False, SECURE_SSL_REDIRECT=False)
class _FasiBase(_GruppoBase):
    def setUp(self):
        super().setUp()
        for p in (patch("automazioni.services._resolve_op_recipients", side_effect=lambda _op: [dict(r) for r in RECS]),
                  patch("anomalie.automazioni_service.contatto_operatore", side_effect=lambda i: CONTATTI.get(int(i), ("", ""))),
                  patch("anomalie.silenzia_op.email_silenziate", return_value=set()),
                  patch("anomalie.views._op_is_benestare", return_value=False),
                  patch("anomalie.views._can_create_anomalie_for_op", return_value=True),
                  patch("anomalie.views._capo_car_di_op", return_value=("Capo Esempio", "Car Esempio")),
                  patch("anomalie.views._load_anomalie_lists", return_value={
                      "capi_reparto": ["REPARTO CARLA", "Car Esempio", "IGNOTO UTENTE"]}),
                  patch("anomalie.mail_action_service.find_legacy_user_by_name",
                        side_effect=lambda n: SimpleNamespace(id=9201) if n == "REPARTO CARLA" else None)):
            p.start()
            self.addCleanup(p.stop)
        # Fase 60 col CAR dell'OP (anomalia 601), fase 100 con un CAR suo (anomalia 1001).
        self._con_anomalia(self.controllo, 601, "60")
        self.seconda = AnomaliaControllo.objects.create(
            op_id=OP, fase="100", operatore=self.luca, operatore_display="Luca Verdi",
            car_legacy_id=9201, car_nome="REPARTO CARLA")
        self._con_anomalia(self.seconda, 1001, "100")

    def _con_anomalia(self, controllo, aid, fase):
        blocco = AnomaliaBlocco.objects.create(controllo=controllo, ordine=1, fase=fase, seriali=["LCN00001"],
                                               seriale_label="LCN00001")
        AnomaliaSegnalazioneMeta.objects.create(anomalia_id=aid, controllo=controllo, blocco=blocco, fase=fase)


class CarDiFaseTests(_FasiBase):
    def test_scelta_del_car(self):
        self.assertEqual(fasi.risolvi_car("", OP), (None, "", ""))
        self.assertEqual(fasi.risolvi_car("esempio car", OP), (None, "", ""))  # è già quello dell'OP
        self.assertEqual(fasi.risolvi_car("Carla Reparto", OP), (9201, "REPARTO CARLA", ""))
        self.assertIn("non è fra i capi reparto", fasi.risolvi_car("Uno Qualunque", OP)[2])
        self.assertIn("non è collegato a un utente", fasi.risolvi_car("Ignoto Utente", OP)[2])

    def test_vale_solo_per_la_sua_fase_e_l_incaricato_a_mano_prevale(self):
        inc = incaricati.per_anomalie([601, 1001])
        self.assertNotIn(601, inc)
        self.assertEqual((inc[1001]["car_op"]["id"], inc[1001]["car_op"]["fase"]), (9201, "100"))
        AnomaliaIncaricato.objects.create(anomalia_id=1001, ruolo="car_op", legacy_user_id=9300, nome="Scelto A Mano")
        self.assertEqual(incaricati.per_anomalie([1001])[1001]["car_op"]["id"], 9300)
        self.assertEqual(fasi.car_per_anomalie([601, 1001])[1001]["nome"], "REPARTO CARLA")

    def test_in_carico_va_al_car_della_fase_e_non_a_quello_dell_op(self):
        info = {"incaricati": incaricati.per_anomalie([1001])[1001]}
        io_fase = {"cc": False, "car_op": False, "qualita": False, "legacy_id": 9201, "nomi": set()}
        io_op = {**io_fase, "car_op": True, "legacy_id": 9400}
        with patch.object(dq, "ruoli_in_carico", return_value={"car_op"}):
            self.assertTrue(dq.in_carico_a_me(io_fase, {}, info))
            self.assertFalse(dq.in_carico_a_me(io_op, {}, info))
            self.assertTrue(dq.in_carico_a_me(io_op, {}, {"incaricati": {}}))  # fase col CAR dell'OP

    def test_destinatari_delle_mail(self):
        def mail(ids):
            return [r["email"] for r in fasi.destinatari_op(OP, ids)]

        self.assertEqual(mail([601]), ["capo@example.invalid", "car@example.invalid"])
        self.assertEqual(mail([1001]), ["capo@example.invalid", "carla@example.invalid"])
        self.assertEqual(mail([601, 1001]), ["capo@example.invalid", "car@example.invalid", "carla@example.invalid"])
        # Un altro OP senza CAR di fase resta com'era.
        self.assertEqual([r["email"] for r in fasi.destinatari_op("OP/2026/1", [7])], [r["email"] for r in RECS])

    def test_mail_di_fine_controllo_in_copia_al_car_della_fase(self):
        _to, cc = cs._destinatari(OP, cs.car_di(self.seconda))
        self.assertEqual(cc["email"], "carla@example.invalid")
        self.assertEqual(cs._destinatari(OP, cs.car_di(self.controllo))[1]["email"], "car@example.invalid")
        d = cs.destinatari_display(OP, car={"id": 9202, "nome": "SENZA MAIL"})
        self.assertEqual((d["cc"], d["car_senza_email"]), ("", "SENZA MAIL"))

    def test_collaudo_di_benestare_decide_il_car_della_fase(self):
        with patch("anomalie.views._op_is_benestare", return_value=True):
            to, _cc = cs._destinatari(OP, cs.car_di(self.seconda))
        self.assertEqual(to["email"], "carla@example.invalid")

    def test_il_car_della_fase_vede_e_modifica_l_op(self):
        from anomalie import views
        from anomalie.models import AnomalieAccessLevel

        self.assertEqual(fasi.op_della_persona(9201), {OP.lower()})
        self.assertEqual(fasi.op_della_persona(9999), set())

        def richiesta(legacy_id):
            r = RequestFactory().get("/")
            r.user, r.legacy_user = self.esterno, SimpleNamespace(id=legacy_id)
            return r

        with patch.object(views, "_anomalie_role_access_level_for_codes", return_value=AnomalieAccessLevel.EDIT_ASSIGNED):
            self.assertTrue(views._modifica_da_car_di_fase(richiesta(9201), OP))
            self.assertFalse(views._modifica_da_car_di_fase(richiesta(9201), "OP/2026/1"))
            self.assertFalse(views._modifica_da_car_di_fase(richiesta(9999), OP))
        with patch.object(views, "_anomalie_role_access_level_for_codes", return_value=AnomalieAccessLevel.NONE):
            self.assertFalse(views._modifica_da_car_di_fase(richiesta(9201), OP))
        self.assertIn(OP.lower(), incaricati.op_incaricato(richiesta(9201)))
        # Non diventa capocommessa.
        self.assertNotIn(OP.lower(), incaricati.op_incaricato(richiesta(9201), ruoli={"cc"}))

    def test_car_per_il_report(self):
        testo = fasi.testo_car(OP, "Car Esempio")
        self.assertIn("100: REPARTO CARLA", testo)
        self.assertIn("Car Esempio", testo)
        self.assertEqual(fasi.testo_car("OP/2026/1", "Car Esempio"), "Car Esempio")


class NuovaFaseApiTests(_FasiBase):
    def test_il_controllore_2_apre_la_fase_con_un_altro_car(self):
        self.client.force_login(self.luca)
        r = self._post(reverse("api_anomalie_controllo_apri"), {"op_id": OP, "fase": "120", "car": "Carla Reparto"})
        self.assertEqual(r.status_code, 200, r.content)
        c = AnomaliaControllo.objects.get(pk=r.json()["controllo"]["id"])
        self.assertEqual((c.fase, c.car_legacy_id, c.car_nome), ("120", 9201, "REPARTO CARLA"))
        r = self._post(reverse("api_anomalie_controllo_apri"), {"op_id": OP, "fase": "130", "car": "Uno Qualunque"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(AnomaliaControllo.objects.filter(fase="130").exists())

    def test_cambio_del_car_durante_il_controllo(self):
        self.client.force_login(self.luca)
        url = reverse("api_anomalie_controllo_impostazioni", args=[self.seconda.pk])
        j = self._post(url, {"car": ""}).json()
        self.assertEqual((j["controllo"]["car"], j["destinatari"]["cc_email"]), ("", "car@example.invalid"))
        j = self._post(url, {"car": "REPARTO CARLA"}).json()
        self.assertEqual((j["controllo"]["car"], j["destinatari"]["cc_email"]), ("REPARTO CARLA", "carla@example.invalid"))

    def test_chi_non_partecipa_non_cambia_il_car(self):
        self.client.force_login(self.esterno)
        r = self._post(reverse("api_anomalie_controllo_impostazioni", args=[self.seconda.pk]), {"car": ""})
        self.assertEqual(r.status_code, 403)

    def test_fasi_gia_finite_elencate_a_parte(self):
        from django.utils import timezone

        AnomaliaControllo.objects.filter(pk=self.controllo.pk).update(terminato_at=timezone.now())
        self.client.force_login(self.luca)
        with patch.object(cs, "anomalie_aperte_per_controllo", return_value={}):
            j = self.client.get(reverse("api_anomalie_controlli"), {"op_id": OP}).json()
        self.assertEqual([c["id"] for c in j["finite"]], [self.controllo.pk])
        self.assertNotIn(self.controllo.pk, [c["id"] for c in j["controlli"]])


class MisurePrecedentiTests(SimpleTestCase):
    def _riga(self, aid, fase, data, sn=("LCN00031",)):
        return {"local_id": aid, "fase": fase, "controllo_data": data, "seriali_coinvolti": list(sn)}

    def _misura(self, ril, q="k1", **altro):
        return {"misure": [{"car": "pos", "ril": ril, **({"cmm": {"q": q}} if q else {}), **altro}]}

    def test_stessa_quota_stesso_pezzo_fase_prima(self):
        righe = [self._riga(1, "60", "2026-12-03"), self._riga(2, "100", "2026-12-18")]
        fasi.segna_misure_precedenti(righe, {1: self._misura("0.1184"), 2: self._misura("0.1062")})
        self.assertEqual(righe[1]["misure_prima"], [{"fase": "60", "ril": "0.1184", "local_id": 1}])
        self.assertNotIn("misure_prima", righe[0])

    def test_niente_confronti_a_caso(self):
        casi = [
            (self._riga(1, "60", "2026-12-03", ["LCN00099"]), self._misura("1")),            # altro pezzo
            (self._riga(1, "60", "2026-12-03", ["LCN00031-LCN00033"]), self._misura("1")),   # misura di più pezzi
            (self._riga(1, " 100 ", "2026-12-03"), self._misura("1")),                        # stessa fase
            (self._riga(1, "60", "2026-12-03"), self._misura("1", q="k2")),                  # altra quota
            (self._riga(1, "60", "2026-12-03"), self._misura("", q="k1")),                   # senza valore
        ]
        for riga, misura in casi:
            righe = [riga, self._riga(2, "100", "2026-12-18")]
            fasi.segna_misure_precedenti(righe, {1: misura, 2: self._misura("0.1062")})
            self.assertNotIn("misure_prima", righe[1], json.dumps(riga))

    def test_a_mano_serve_nome_o_punto(self):
        righe = [self._riga(1, "60", "2026-12-03"), self._riga(2, "100", "2026-12-18")]
        fasi.segna_misure_precedenti(righe, {1: self._misura("1", q=None), 2: self._misura("2", q=None)})
        self.assertNotIn("misure_prima", righe[1])
        fasi.segna_misure_precedenti(righe, {1: self._misura("1", q=None, dove="Foro B"), 2: self._misura("2", q=None, dove="foro  b")})
        self.assertEqual(righe[1]["misure_prima"][0]["ril"], "1")
