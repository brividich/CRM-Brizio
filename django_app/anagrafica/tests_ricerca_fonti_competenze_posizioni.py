"""Fonti «competenza» (catalogo del Mansionario) e «posizione» (Recruiting): ricerca, permessi, brani.

Solo dati sintetici: i nomi dei candidati non devono mai finire nei brani.
"""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from core import ricerca_contenuti

from . import ricerca_fonti as rf
from .models import CompetenzaCatalogo
from .models_recruiting import Candidato, PosizioneAperta
from .models_skillmatrix import CompetenzaSkm, VoceMacchinaCatalogo

User = get_user_model()


class FontiCompetenzePosizioniTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("rf10_admin", "rf10@example.invalid", "x")
        self.request = RequestFactory().get("/")
        self.request.user = self.admin
        self.cat = CompetenzaCatalogo.objects.create(nome="Lettura disegno sint", chiave="lettura disegno sint",
                                                     descrizione="Legge quote e tolleranze sintetiche")
        self.mansione = CompetenzaSkm.objects.create(competenza_key="sint-tornitura", display="Tornitura sint",
                                                     tipo=CompetenzaSkm.TIPO_PROCESSO)
        VoceMacchinaCatalogo.objects.create(codice="SINT-LD1", nome="Lettura disegno sint", mansione=self.mansione,
                                            catalogo=self.cat, bloccante=True)
        oggi = timezone.localdate()
        self.posizione = PosizioneAperta.objects.create(
            titolo="Tornitore CNC sint", mansione="Tornitore sint", reparto="Officina sint", posti=2,
            data_richiesta=oggi - timedelta(days=20), entro_il=oggi - timedelta(days=1), note="Turno centrale")
        Candidato.objects.create(cognome="Riservatissimo", nome="Zebedeo", posizione=self.posizione)

    def test_ricerca_e_link(self):
        righe = ricerca_contenuti.cerca(self.request, "disegno lettura")
        self.assertTrue(any(r["tipo"] == "competenza" and f"/competenze/{self.cat.pk}/" in r["url"] for r in righe))
        righe = ricerca_contenuti.cerca(self.request, "cnc tornitore")
        self.assertTrue(any(r["tipo"] == "posizione" and f"/posizioni/{self.posizione.pk}/" in r["url"]
                            for r in righe))

    def test_brano_competenza_completo(self):
        b = next(x for x in rf.FonteCompetenze().brani() if x.chiave == f"competenza:{self.cat.pk}")
        testo = "\n".join(b.righe)
        self.assertIn("Legge quote e tolleranze", testo)
        self.assertIn("Tornitura sint", testo)
        self.assertNotIn("livello minimo", testo)
        self.assertIn("persone nella skill matrix della mansione: 0", testo)

    def test_brano_posizione_senza_nomi_di_candidati(self):
        b = next(x for x in rf.FontePosizioni().brani() if x.chiave == f"posizione:{self.posizione.pk}")
        testo = "\n".join([b.titolo, *b.righe])
        self.assertIn("Posti richiesti: 2", testo)
        self.assertIn("In ritardo: sì", testo)
        self.assertIn("Candidati: 1 in tutto", testo)
        self.assertIn("Turno centrale", testo)
        self.assertNotIn("Riservatissimo", testo)
        self.assertNotIn("Zebedeo", testo)

    def test_permesso_negato_niente_righe(self):
        for gate, fonte, q in (("_vede_mansionario", rf.FonteCompetenze(), "lettura disegno"),
                               ("_vede_recruiting", rf.FontePosizioni(), "tornitore cnc")):
            with self.subTest(fonte=fonte.chiave):
                self.assertTrue(fonte.puo_vedere(self.request))
                with mock.patch.object(rf, gate, return_value=False):
                    self.assertEqual(fonte.chiavi_consentite(self.request), set())
                    self.assertFalse([r for r in ricerca_contenuti.cerca(self.request, q) if r["tipo"] == fonte.tipo])

    def test_recruiting_fail_closed(self):
        utente = User.objects.create_user("rf10_base", "rf10b@example.invalid", "x")
        richiesta = RequestFactory().get("/")
        richiesta.user = utente
        with mock.patch("core.middleware.acl_allows_path", side_effect=RuntimeError("guasto")):
            self.assertFalse(rf._vede_recruiting(richiesta))
