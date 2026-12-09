"""Guida dinamica di KICK-OFF (tasks/guida_dinamica.py): permessi, conteggi, passi, niente testi liberi."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from core import guida_dinamica as gd

from . import guida_dinamica as tgd
from .models import Project, Task, TaskStatus

TITOLO = "Prova guida dinamica"


class GuidaDinamicaKickoffTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="guida.tasks", email="guida.tasks@example.com", password="x", is_superuser=True,
        )
        self.request = RequestFactory().get("/")
        self.request.user = self.user

    def _attivita(self, giorni, **extra):
        dati = {"assigned_to": self.user, "status": TaskStatus.TODO}
        dati.update(extra)
        return Task.objects.create(
            title=TITOLO, description="Descrizione riservata", created_by=self.user,
            due_date=timezone.localdate() + timedelta(days=giorni), **dati,
        )

    def test_le_mie_attivita_scaduta(self):
        self._attivita(-2)
        dati = gd.componi(self.request, "/tasks/mie-azioni/")
        self.assertTrue(dati["registro"])
        self.assertIn("Scadute: 1.", dati["stato"])
        self.assertEqual(dati["passi"][0]["pulsante"], "Completata")
        self.assertEqual(dati["passi"][0]["livello"], "danger")
        self.assertNotIn(TITOLO, " ".join(dati["stato"]) + str(dati["passi"]))

    def test_le_mie_attivita_in_regola_senza_passi(self):
        self._attivita(10)
        dati = gd.componi(self.request, "/tasks/mie-azioni/")
        self.assertEqual(dati["passi"], [])

    def test_quadro_conta_le_scadute(self):
        self._attivita(-1)
        dati = gd.componi(self.request, "/tasks/")
        self.assertIn("Scadute e ancora aperte: 1.", dati["stato"])
        self.assertEqual(dati["passi"][0]["pulsante"], "Scadute")
        self.assertIn("overdue=on", dati["passi"][0]["bersaglio"])

    def test_da_gestire_conta_e_non_nomina_la_commessa(self):
        progetto = Project.objects.create(name="Commessa riservata", client_name="Cliente riservato",
                                          created_by=self.user)
        self._attivita(-3, project=progetto, assigned_to=None)
        dati = gd.componi(self.request, "/tasks/da-gestire/")
        testo = " ".join(dati["stato"]) + str(dati["passi"])
        self.assertIn("1 commessa con qualcosa da gestire", testo)
        self.assertNotIn("riservat", testo)
        self.assertEqual(dati["passi"][0]["livello"], "danger")

    def test_senza_permesso_non_si_legge_niente(self):
        self._attivita(-1)
        with patch("tasks.access.has_task_permission", return_value=False):
            for pagina in tgd.PAGINE:
                self.assertFalse(pagina.puo_vedere(self.request, {}), pagina.titolo)

    def test_comandi_con_permesso(self):
        with patch.object(gd, "percorso_consentito", return_value=True), \
                patch("tasks.access.has_task_permission", return_value=False):
            voci = gd.comandi_per(self.request, "come creo un nuovo kickoff?")
        self.assertEqual(voci[0]["pulsante"], "+ Nuovo kickoff")
        self.assertFalse(voci[0]["consentito"])
        self.assertEqual(voci[0]["chi"], tgd.CHI_CREA)

    def test_spiegazioni_con_le_soglie_del_codice(self):
        from .services.elenco import PER_PAGINA

        voci = {s.termine: s.valore for s in tgd.PaginaMieAttivita().spiegazioni(self.request, {})}
        self.assertEqual(voci["Elenco"], f"{PER_PAGINA} righe per pagina")
        self.assertEqual(tgd._soglie_prontezza(), (4, 2, 4))
