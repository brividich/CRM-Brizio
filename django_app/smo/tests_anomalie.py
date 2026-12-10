"""SMO creata dalla Gestione anomalie («+ Crea SMO»): permessi, collegamenti, chiusura con avviso. Dati sintetici."""
from __future__ import annotations

import json
from unittest.mock import patch

from django.db import connection
from django.urls import reverse

from anomalie.quality_models import AnomaliaEsito
from core.models import Notifica

from . import anomalie_link as al
from . import services as sv
from .models import SchedaModifica as SMO, SmoAnomalia
from .tests import SmoBase

S = SMO.Stato
URL = "/smo/api/da-anomalia/"


class SmoDaAnomaliaBase(SmoBase):
    def setUp(self):
        super().setUp()
        with connection.cursor() as cur:
            cur.execute("CREATE TABLE anomalie (id INTEGER PRIMARY KEY, ex_op_nominativo TEXT, seriale TEXT, "
                        "descrizione TEXT, chiudere INTEGER)")
            cur.execute("CREATE TABLE ordini_produzione (title TEXT, part_number TEXT)")
            cur.execute("INSERT INTO ordini_produzione VALUES ('OP-T-1', 'PN-PROVA-9')")
            for rid, op, sn, desc, chiusa in [
                (1, "OP-T-1", "SN-01", "Quota fuori tolleranza", 0),
                (2, "OP-T-1", "SN-02", "Stesso difetto", 0),
                (3, "OP-T-1", "SN-03", "Già chiusa", 1),
                (4, "OP-T-2", "SN-09", "Altro OP", 0),
            ]:
                cur.execute("INSERT INTO anomalie VALUES (%s, %s, %s, %s, %s)", [rid, op, sn, desc, chiusa])
        p = patch("anomalie.views._can_edit_anomalie_for_op", return_value=True)
        self.puo_modificare = p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        with connection.cursor() as cur:
            cur.execute("DROP TABLE anomalie")
            cur.execute("DROP TABLE ordini_produzione")
        super().tearDown()

    def _post(self, **dati):
        corpo = {"anomalia": 1, "tipologie": ["programma"], "programma": "MZ3-001-R0-1", "revisione_prima": "R0",
                 "descrizione": "Correggere offset T14", "metodo_controllo": "CMM primi 3 pezzi", **dati}
        return self.client.post(URL, json.dumps(corpo), content_type="application/json")


class PreparaECreaTest(SmoDaAnomaliaBase):
    def test_anonimo_401_e_senza_ruolo_redattore_403_json(self):
        self.assertEqual(self.client.get(URL, {"anomalia": 1}).status_code, 401)
        self.client.force_login(self.lettore)
        r = self.client.get(URL, {"anomalia": 1})
        self.assertEqual(r.status_code, 403)
        self.assertIn("Redattore", r.json()["errore"])
        self.assertEqual(self._post().status_code, 403)
        self.assertFalse(SMO.objects.exists())

    def test_prepara_propone_pn_esecutori_e_altre_aperte(self):
        self.client.force_login(self.redattore)
        d = self.client.get(URL, {"anomalia": 1}).json()
        self.assertEqual((d["op"], d["pn"], d["anomalia"]["codice"]), ("OP-T-1", "PN-PROVA-9", "AN-00001"))
        self.assertEqual([a["id"] for a in d["altre"]], [2])            # la chiusa e l'altro OP no
        self.assertEqual({e["id"] for e in d["esecutori"]}, {self.cam.pk, self.cam2.pk})
        # n.41: da dove arriva «Chi esegue»; il link alle Impostazioni solo a chi le può aprire.
        self.assertEqual((d["ruoli_esecutore"], d["impostazioni_url"]), (["ESET"], ""))
        self.client.force_login(self.admin)
        with patch("smo.firme.caselle_di", return_value={"REDATTORE"}):
            d = self.client.get(URL, {"anomalia": 1}).json()
        self.assertEqual(d["impostazioni_url"], reverse("smo:impostazioni") + "#chi-firma")

    def test_crea_bozza_collegata_alle_anomalie(self):
        self.client.force_login(self.redattore)
        r = self._post(anche=[2], esecutore=str(self.cam.pk), priorita="URGENTE")
        self.assertEqual(r.status_code, 200, r.content)
        smo = SMO.objects.get(pk=r.json()["id"])
        self.assertEqual((smo.stato, smo.origine, smo.pn, smo.op_titolo, smo.esecutore, smo.priorita),
                         (S.BOZZA, SMO.Origine.ANOMALIA, "PN-PROVA-9", "OP-T-1", self.cam, "URGENTE"))
        self.assertIn("AN-00001 (S/N SN-01): Quota fuori tolleranza", smo.motivazione)
        self.assertEqual(list(smo.anomalie.values_list("anomalia_id", flat=True)), [1, 2])
        self.assertTrue(r.json()["url_firma"].endswith("#azione"))

    def test_rifiuta_op_non_modificabile_altro_op_chiusa_e_campi_mancanti(self):
        self.client.force_login(self.redattore)
        self.puo_modificare.return_value = False
        self.assertEqual(self._post().status_code, 403)
        self.puo_modificare.return_value = True
        self.assertIn("stesso OP", self._post(anche=[4]).json()["errore"])
        self.assertIn("chiusa", self._post(anche=[3]).json()["errore"])
        self.assertEqual(self._post(anomalia=99).status_code, 404)
        self.assertIn("tipologia", self._post(tipologie=[]).json()["errore"])
        self.assertIn("programma", self._post(programma="").json()["errore"])
        self.assertFalse(SMO.objects.exists())


class ChiusuraTest(SmoDaAnomaliaBase):
    def _chiudi(self, smo):
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="Offset corretto", revisione_dopo="R1")
        # Le callback partono all'uscita di captureOnCommitCallbacks: deve chiudersi prima delle patch.
        with patch("anomalie.decisione_qualita.info_per_anomalie", return_value={}), \
                patch("anomalie.passa_a.persone_da_avvisare", return_value=[907]), \
                self.captureOnCommitCallbacks(execute=True):
            sv.verifica(smo, self.cqu, conforme=True)

    def test_chiusa_conforme_registra_azione_e_avvisa_il_capocommessa(self):
        self.client.force_login(self.redattore)
        smo = SMO.objects.get(pk=self._post(anche=[2]).json()["id"])
        with connection.cursor() as cur:
            cur.execute("UPDATE anomalie SET chiudere = 1 WHERE id = 2")   # chiusa nel frattempo: niente esito
        self._chiudi(smo)
        esiti = AnomaliaEsito.objects.filter(tipo=AnomaliaEsito.Tipo.AZIONE)
        self.assertEqual(list(esiti.values_list("anomalia_id", flat=True)), [1])
        self.assertIn(smo.numero, esiti.get().azione)
        self.assertFalse(esiti.get().chiusa)                                  # l'anomalia la chiude il capocommessa
        avvisi = Notifica.objects.filter(tipo="smo_anomalia_da_chiudere")
        self.assertEqual(set(avvisi.values_list("legacy_user_id", flat=True)), {907, 902})   # capocommessa + chi l'ha creata
        self.assertIn("AN-00001", avvisi.first().messaggio)
        self.assertEqual(SmoAnomalia.objects.filter(chiusura_registrata_il__isnull=True).count(), 0)
        self.assertEqual(al.alla_chiusura(smo.pk), 0)                         # una volta sola

    def test_respinta_non_registra_niente(self):
        self.client.force_login(self.redattore)
        smo = SMO.objects.get(pk=self._post().json()["id"])
        sv.emetti_smo(smo, self.redattore)
        sv.esegui(smo, self.cam, esito="fatto", revisione_dopo="R1")
        with self.captureOnCommitCallbacks(execute=True):
            sv.verifica(smo, self.cqu, conforme=False, note="Quota ancora fuori")
        self.assertFalse(AnomaliaEsito.objects.exists())


class VisteTest(SmoDaAnomaliaBase):
    def test_per_anomalie_esclude_le_annullate(self):
        self.client.force_login(self.redattore)
        a = SMO.objects.get(pk=self._post(anche=[2]).json()["id"])
        b = SMO.objects.get(pk=self._post().json()["id"])
        sv.annulla(b, self.redattore, motivo="doppione")
        d = al.per_anomalie([1, 2])
        self.assertEqual([s["numero"] for s in d[1]], [a.numero])
        self.assertEqual(d[1][0]["anomalie"], ["AN-00001", "AN-00002"])
        self.assertEqual([p["chiave"] for p in d[1][0]["passi"]], ["emessa", "eseguita", "verificata"])

    def test_scheda_mostra_il_testo_solo_a_chi_vede_l_op(self):
        self.client.force_login(self.redattore)
        smo = SMO.objects.get(pk=self._post().json()["id"])
        url = reverse("smo:dettaglio", args=[smo.pk])
        with patch("anomalie.views._can_view_anomalie_for_op", return_value=True):
            html = self.client.get(url).content.decode()
        self.assertIn("Nata da 1 anomalia", html)
        self.assertIn("Quota fuori tolleranza", html)
        self.client.force_login(self.lettore)
        with patch("anomalie.views._can_view_anomalie_for_op", return_value=False):
            html = self.client.get(url).content.decode()
        self.assertIn("AN-00001", html)
        self.assertIn("Testo visibile a chi vede le anomalie dell'OP", html)
        self.assertNotIn("Gestione anomalie</a>", html)


class LottoEGestioneSmoTest(SmoDaAnomaliaBase):
    def test_collega_anomalia_a_smo_aperta_dello_stesso_op(self):
        self.client.force_login(self.redattore)
        smo = SMO.objects.get(pk=self._post().json()["id"])
        self.assertEqual([s["numero"] for s in self.client.get(URL, {"anomalia": 2}).json()["smo_aperte_op"]], [smo.numero])
        self.assertEqual(self.client.get(URL, {"anomalia": 1}).json()["smo_aperte_op"], [])   # già sua: non la propone
        r = self.client.post(URL, json.dumps({"collega": smo.pk, "anomalia": 2}), content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(sorted(smo.anomalie.values_list("anomalia_id", flat=True)), [1, 2])
        doppia = self.client.post(URL, json.dumps({"collega": smo.pk, "anomalia": 2}), content_type="application/json")
        self.assertIn("Già collegata", doppia.json()["errore"])
        altro_op = self.client.post(URL, json.dumps({"collega": smo.pk, "anomalia": 4}), content_type="application/json")
        self.assertEqual(altro_op.status_code, 400)
        sv.annulla(smo, self.redattore, motivo="prova")
        chiusa = self.client.post(URL, json.dumps({"collega": smo.pk, "anomalia": 1}), content_type="application/json")
        self.assertIn("aperte", chiusa.json()["errore"])

    def test_etichetta_in_da_gestire_elenco_mie_attivita_e_ricerca(self):
        self.client.force_login(self.redattore)
        smo = SMO.objects.get(pk=self._post(anche=[2]).json()["id"])
        self.assertIn("Da anomalie AN-00001, AN-00002 · OP OP-T-1", self.client.get(reverse("smo:da_gestire")).content.decode())
        html = self.client.get(reverse("smo:elenco"), {"q": "AN-00002"}).content.decode()
        self.assertIn(smo.numero, html)
        self.assertIn("AN-00001, AN-00002 · OP OP-T-1", html)
        self.assertNotIn(smo.numero, self.client.get(reverse("smo:elenco"), {"q": "AN-00003"}).content.decode())
        from django.test import RequestFactory

        req = RequestFactory().get("/")
        req.user = self.redattore
        voce = sv.sezione_mie_attivita(req)["items"][0]
        self.assertIn("da AN-00001, AN-00002 · OP OP-T-1", voce["meta"])
