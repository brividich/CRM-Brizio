"""Fonte di ricerca/assistente delle Attrezzature. Solo dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from attrezzature import ricerca_fonti as rf
from attrezzature.models import (
    Attrezzatura,
    AttrezzaturaAvanzamento,
    AttrezzaturaKickoffLink,
    AttrezzaturaNota,
    AttrezzaturaPartNumber,
    AttrezzaturaStato,
    AttrezzaturaTask,
    AttrezzaturaTaskStato,
    AttrezzaturaTaskTipo,
)
from tasks.models import Project

User = get_user_model()


class FonteAttrezzatureTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("rf_attr", password="x")
        req = RequestFactory().get("/api/search/")
        req.user = self.user
        req.legacy_user = None
        self.req = req
        self.fonte = rf.FonteAttrezzature()
        oggi = timezone.localdate()
        self.attr = Attrezzatura.objects.create(
            codice="ATT-SINT-01", descrizione="Maschera di foratura flangia", part_number="PN-SINT-100",
            stato=AttrezzaturaStato.IN_PROGRESS, avanzamento_percentuale=60,
            data_consegna_prevista=oggi + timedelta(days=15), note_consegna="Consegna al reparto fresatura")
        AttrezzaturaPartNumber.objects.create(attrezzatura=self.attr, part_number="PN-SINT-200", is_principale=False)
        project = Project.objects.create(name="Kickoff sintetico", client_name="Cliente Prova Spa",
                                         part_number="PN-SINT-100", created_by=self.user)
        AttrezzaturaKickoffLink.objects.create(attrezzatura=self.attr, project=project, part_number_snapshot="PN-SINT-100")
        AttrezzaturaTask.objects.create(attrezzatura=self.attr, tipo=AttrezzaturaTaskTipo.CREAZIONE_ATTREZZO,
                                        titolo="Montare boccole", stato=AttrezzaturaTaskStato.APERTA,
                                        scadenza=oggi + timedelta(days=5))
        AttrezzaturaTask.objects.create(attrezzatura=self.attr, tipo=AttrezzaturaTaskTipo.VERIFICA_DISPONIBILITA,
                                        titolo="Verifica magazzino", stato=AttrezzaturaTaskStato.COMPLETATA)
        AttrezzaturaAvanzamento.objects.create(attrezzatura=self.attr, stato_precedente="requested",
                                               stato_nuovo="in_progress", avanzamento_nuovo=60, nota="Piastra fresata")
        AttrezzaturaNota.objects.create(attrezzatura=self.attr, testo="Usare viti M6 inox")
        Attrezzatura.objects.create(codice="ATT-SINT-02", descrizione="Calibro di riscontro")

    def test_trova_con_parole_in_ordine_diverso_e_link_giusto(self):
        righe = self.fonte.cerca(self.req, "flangia maschera")
        self.assertEqual([r["url"] for r in righe], [reverse("attrezzature:detail", args=[self.attr.pk])])

    def test_trova_per_pn_collegato_e_cliente(self):
        self.assertEqual(len(self.fonte.cerca(self.req, "PN-SINT-200")), 1)
        self.assertEqual(len(self.fonte.cerca(self.req, "prova cliente")), 1)

    def test_gate_falso_nasconde(self):
        with mock.patch.object(rf, "_puo_aprire", return_value=True):
            self.assertTrue(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), {"attrezzatura:*"})
        with mock.patch.object(rf, "_puo_aprire", return_value=False):
            self.assertFalse(self.fonte.puo_vedere(self.req))
            self.assertEqual(self.fonte.chiavi_consentite(self.req), set())

    def test_brano_completo(self):
        brani = {b.chiave: b for b in self.fonte.brani()}
        b = brani[f"attrezzatura:{self.attr.pk}"]
        self.assertEqual(b.url, reverse("attrezzature:detail", args=[self.attr.pk]))
        testo = "\n".join(b.righe)
        for atteso in ("ATT-SINT-01", "Maschera di foratura", "PN-SINT-100", "PN-SINT-200", "Cliente Prova Spa",
                       "In lavorazione", "60%", "Consegna al reparto fresatura", "Kickoff sintetico",
                       "Montare boccole", "scadenza", "Task completati o annullati: 1", "Piastra fresata",
                       "Usare viti M6 inox"):
            self.assertIn(atteso, testo)
        self.assertNotIn("Verifica magazzino", testo)   # i task chiusi si contano soltanto
