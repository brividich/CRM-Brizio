"""Tipo contratto e livello in elenco = contratto in vigore dello storico, come in scheda."""
from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from anagrafica import views
from anagrafica.models import DipendenteAnagraficaAziendale, StoricoContratto
from anagrafica.services import anzianita, colonne_elenco
from anagrafica.services.contratto_in_vigore import contratti_in_vigore, ids_con_tipologia

from .tests_viste_elenco import VisteElencoBase, _corpo_elenco, _req


class ContrattoInVigoreTests(VisteElencoBase):
    def setUp(self):
        self.oggi = timezone.localdate()

    def _contratto(self, lid, da, a, tipo, livello="", **extra):
        return StoricoContratto.objects.create(
            legacy_anagrafica_id=lid, data_inizio=self.oggi + timedelta(days=da),
            data_fine=None if a is None else self.oggi + timedelta(days=a),
            tipologia_contratto=tipo, codice_livello=livello, **extra)

    def test_vale_lo_storico_non_la_scheda_ferma(self):
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.id_a).update(tipologia_contratto="SOMMINISTRAZIONE")
        self._contratto(self.id_a, -300, -100, "SOMMINISTRAZIONE", "D1")
        self._contratto(self.id_a, -99, 200, "DETERMINATO", "D2")
        self._contratto(self.id_a, 201, None, "INDETERMINATO", "C3")  # rinnovo programmato: non vale ancora
        c = contratti_in_vigore([self.id_a])[self.id_a]
        self.assertEqual((c.tipologia, c.livello), ("DETERMINATO", "D2"))
        self.assertEqual(ids_con_tipologia("DETERMINATO"), {self.id_a})
        self.assertEqual(ids_con_tipologia("SOMMINISTRAZIONE"), set())

    def test_tutti_finiti_vale_l_ultimo_e_senza_storico_la_scheda(self):
        self._contratto(self.id_b, -300, -100, "DETERMINATO", "C1")
        mappa = contratti_in_vigore()
        self.assertEqual((mappa[self.id_b].tipologia, mappa[self.id_b].livello), ("DETERMINATO", "C1"))
        self.assertEqual(mappa[self.id_a].tipologia, "IND")

    def test_riga_senza_persona_collegata_si_trova_per_codice_fiscale(self):
        self._contratto(None, -10, None, "DETERMINATO", "D2", tax_code="RSSMRA80A01H501U")
        self.assertEqual(contratti_in_vigore([self.id_a])[self.id_a].livello, "D2")
        self.assertNotIn(self.id_a, contratti_in_vigore([self.id_b]))

    def test_elenco_vista_hr_filtro_e_permesso_sul_livello(self):
        self._contratto(self.id_b, -10, None, "DETERMINATO", "D2")
        corpo = _corpo_elenco(views.dipendenti_list(_req(self.admin, data={
            "vista": "hr", "tipologia_contratto": "DETERMINATO"})).content.decode())
        self.assertIn("BIANCHI", corpo.upper())
        self.assertNotIn("ROSSI", corpo.upper())
        self.assertIn("D2", corpo)
        self.assertIn("Tempo determinato", corpo)
        self.assertEqual(colonne_elenco.REGISTRO["livello"].permesso, "hr")

    def test_report_csv(self):
        self._contratto(self.id_b, -10, None, "DETERMINATO", "D2")
        csv = views.dipendenti_report(_req(self.admin, data={"format": "csv", "tipologia_contratto": "DETERMINATO"})).content.decode("utf-8-sig")
        self.assertIn("Tempo determinato;D2", csv)
        self.assertNotIn("Rossi", csv)
        self.assertEqual(views.dipendenti_report(_req(self.admin)).status_code, 200)

    def test_stampa_scheda_livello_solo_con_permesso_hr(self):
        self._contratto(self.id_a, -10, None, "DETERMINATO", "LIV-D2")
        self.assertContains(views.dipendente_print(_req(self.admin), self.id_a), "LIV-D2")
        with patch("anagrafica.views._helpers._check_hr_permission", return_value=False):
            html = views.dipendente_print(_req(self.admin), self.id_a).content.decode()
        self.assertNotIn("LIV-D2", html)
        self.assertIn("Tempo determinato", html)

    def test_reportistica_livello_solo_con_permesso_hr(self):
        from anagrafica.reportistica.dati import Contesto, Perimetro

        self._contratto(self.id_a, -10, None, "DETERMINATO", "D2")

        def persona(request):
            ctx = Contesto(date_from=self.oggi, date_to=self.oggi, perimetro=Perimetro(), request=request)
            return next(p for p in ctx._tutti() if p.id == self.id_a)

        self.assertEqual((persona(_req(self.admin)).contratto, persona(_req(self.admin)).livello), ("DETERMINATO", "D2"))
        self.assertEqual((persona(_req(self.utente)).contratto, persona(_req(self.utente)).livello), ("DETERMINATO", ""))
        self.assertEqual(persona(None).livello, "")

    def test_ex_somministrato_rientra_in_anzianita(self):
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.id_a).update(tipologia_contratto="SOMMINISTRAZIONE")
        self.assertNotIn(self.id_a, [r["legacy_id"] for r in anzianita.carica()])
        self._contratto(self.id_a, -10, None, "DETERMINATO", "D1")
        self.assertIn(self.id_a, [r["legacy_id"] for r in anzianita.carica()])
