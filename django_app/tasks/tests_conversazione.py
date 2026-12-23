"""Conversazione di commessa, storico convertito, collegamenti del P/N e VRF che non blocca più."""
from __future__ import annotations

import importlib
from datetime import date, timedelta
from unittest.mock import patch

from django.apps import apps
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from tasks.models import (
    KickoffLettura, KickoffMeeting, KickoffMessaggio, MeetingActionItem, MeetingIssue, Project, ProjectComment, Task,
    TaskComment, TaskStatus,
)
from tasks.services import conversazione as svc
from tasks.services.agenda import _meeting_action_agenda_item
from tasks.services.filo_incontro import dagli_incontri_precedenti, punto_da_precedente
from tasks.tests_utils import (
    TasksBaseTestCase, _create_user_with_legacy, _ensure_role, _grant_role_actions, make_project,
)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ConversazioneTests(TasksBaseTestCase):
    def setUp(self):
        super().setUp()
        for ruolo, azioni in ((2, ["tasks_view", "tasks_create", "tasks_comment"]), (3, ["tasks_view"])):
            _ensure_role(ruolo, f"conv{ruolo}")
            _grant_role_actions(ruolo, azioni)
        self._refresh_acl_cache()
        self.pm = self.utente("conv-pm", 7101, 2, "Paola", "Prova")
        self.resp = self.utente("conv-resp", 7102, 2, "Rino", "Esempio")
        self.fuori = self.utente("conv-fuori", 7103, 2, "Fulvio", "Fuori")
        self.lettore = self.utente("conv-lettore", 7104, 3, "Lia", "Lettrice")
        self.project = make_project(name="Commessa demo", created_by=self.pm, project_manager=self.pm, programmer=self.lettore)
        self.task = Task.objects.create(title="Preparare staffa", project=self.project, created_by=self.pm, assigned_to=self.resp)
        self.meeting = KickoffMeeting.objects.create(project=self.project, data="2026-11-10", created_by=self.pm, agenda_items=[
            {"id": "p1", "titolo": "Materiali", "nota": "", "done": False}])
        self.meeting.partecipanti_utenti.add(self.lettore)  # chi partecipa apre la commessa
        self.scrivi_url = reverse("tasks:conversazione_scrivi", args=[self.project.pk])

    def utente(self, username, legacy, ruolo, nome, cognome):
        u = _create_user_with_legacy(username=username, legacy_user_id=legacy, role_id=ruolo, role_name=f"conv{ruolo}")
        u.first_name, u.last_name = nome, cognome
        u.save()
        return u

    def avvisati(self, testo, **kw):
        with patch("tasks.services.conversazione.notify_user") as n:
            svc.scrivi(self.project, self.pm, testo, **kw)
        return {c.args[0] for c in n.call_args_list}

    def test_avviso_solo_a_chi_e_citato_o_ha_l_attivita(self):
        self.assertEqual(self.avvisati("Buongiorno a tutti"), set())
        self.assertEqual(self.avvisati("Senti @lia lettrice"), {self.lettore})
        self.assertEqual(self.avvisati("Come va?", task=self.task), {self.resp})
        self.assertEqual(self.avvisati("@Paola Prova promemoria per me"), set())
        # Chi non lavora alla commessa non si cita: non potrebbe aprirla.
        self.assertEqual(self.avvisati("@Fulvio Fuori guarda"), set())

    def test_permessi_di_lettura_e_scrittura(self):
        self.client.force_login(self.lettore)
        self.assertEqual(self.client.get(reverse("tasks:conversazione_leggi", args=[self.project.pk])).status_code, 200)
        self.assertEqual(self.client.post(self.scrivi_url, {"testo": "x"}).status_code, 403)
        self.client.force_login(self.fuori)
        self.assertEqual(self.client.post(self.scrivi_url, {"testo": "x"}).status_code, 404)
        self.client.logout()
        risposta = self.client.post(self.scrivi_url, {"testo": "x"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertIn(risposta.status_code, (401, 403))
        self.assertFalse(KickoffMessaggio.objects.exists())

    def test_messaggio_vuoto_attivita_di_altra_commessa_e_html(self):
        self.client.force_login(self.pm)
        self.assertEqual(self.client.post(self.scrivi_url, {"testo": "  "}).status_code, 400)
        altra = Task.objects.create(title="Altra", project=make_project(name="Altra", created_by=self.pm), created_by=self.pm)
        self.assertEqual(self.client.post(self.scrivi_url, {"testo": "x", "task": altra.pk}).status_code, 404)
        self.assertNotContains(self.client.post(self.scrivi_url, {"testo": "<script>x</script>"}), "<script>x")

    def test_nuovi_fino_alla_lettura(self):
        svc.scrivi(self.project, self.pm, "Uno")
        self.assertEqual(svc.filo(self.project, self.resp)["nuovi"], 1)
        self.assertEqual(svc.filo(self.project, self.pm)["nuovi"], 0)
        self.client.force_login(self.resp)
        self.client.get(reverse("tasks:conversazione_leggi", args=[self.project.pk]))
        self.assertEqual(svc.filo(self.project, self.resp)["nuovi"], 0)
        self.assertEqual(KickoffLettura.objects.filter(utente=self.resp).count(), 1)

    def test_storico_convertito_senza_perdite_e_senza_doppioni(self):
        azione = MeetingActionItem.objects.create(
            project=self.project, source_meeting=self.meeting, title="Ordinare la barra", description="Dal solito fornitore",
            assigned_to=self.resp, due_date=date(2026, 11, 20), punto="p1", created_by=self.pm)
        problema = MeetingIssue.objects.create(project=self.project, source_meeting=self.meeting, title="Foro stretto", created_by=self.pm)
        problema.mark_resolved(meeting=self.meeting, user=self.pm, note="Alesato")
        problema.save()
        legata = MeetingActionItem.objects.create(project=self.project, source_meeting=self.meeting, title="Staffa", linked_task=self.task)
        dopo = KickoffMeeting.objects.create(project=self.project, data="2026-11-25", created_by=self.pm,
                                             agenda_items=[_meeting_action_agenda_item(azione)])
        TaskComment.objects.create(task=self.task, author=self.pm, body="Vecchio commento", target_user=self.resp)
        ProjectComment.objects.create(project=self.project, author=self.resp, body="Commento di commessa")
        firma = self.meeting.firma_minuta()

        avanti = importlib.import_module("tasks.migrations.0077_storico_in_attivita_e_conversazione").avanti
        avanti(apps, None)
        avanti(apps, None)

        self.assertFalse(MeetingActionItem.objects.exists() or MeetingIssue.objects.exists())
        nuova = Task.objects.get(title="Ordinare la barra")
        self.assertEqual((nuova.assigned_to, str(nuova.due_date), nuova.status, nuova.nata_in, nuova.nata_dal_punto),
                         (self.resp, "2026-11-20", TaskStatus.TODO, self.meeting, "p1"))
        self.assertIn("Dal solito fornitore", nuova.description)
        self.assertEqual(nuova.extra_data["da_incontro"][0]["id"], azione.pk)
        chiusa = Task.objects.get(title="Foro stretto")
        self.assertEqual(chiusa.status, TaskStatus.DONE)
        self.assertIn("Alesato", chiusa.description)
        self.task.refresh_from_db()
        self.assertEqual(self.task.extra_data["da_incontro"][0]["id"], legata.pk)
        punto = KickoffMeeting.objects.get(pk=dopo.pk).agenda_items[0]
        self.assertEqual((punto["task_id"], punto["action_id"], punto["locked"]), (nuova.pk, None, False))
        self.assertEqual(KickoffMeeting.objects.get(pk=self.meeting.pk).firma_minuta(), firma, "la minuta inviata non risulta cambiata")
        self.assertEqual(KickoffMessaggio.objects.count(), 2)
        self.assertEqual(list(KickoffMessaggio.objects.get(task=self.task).citati.all()), [self.resp])
        self.assertEqual(TaskComment.objects.count() + ProjectComment.objects.count(), 2)

    def test_modificare_l_attivita_tiene_l_originale(self):
        from django.http import QueryDict

        from tasks.views._extra_fields import _persist_task_extra_data

        self.task.extra_data = {"da_incontro": [{"id": 1}], "campo_vecchio": "x"}
        self.task.save()
        _persist_task_extra_data(self.task, QueryDict(""))
        self.task.refresh_from_db()
        self.assertEqual(self.task.extra_data, {"da_incontro": [{"id": 1}]})

    def test_attivita_aperta_torna_nell_incontro_dopo(self):
        nata = Task.objects.create(title="Nata qui", project=self.project, created_by=self.pm, nata_in=self.meeting)
        dopo = KickoffMeeting.objects.create(project=self.project, data="2026-11-25", created_by=self.pm)
        self.assertEqual([(v["tipo"], v["id"], v["in_odg"]) for v in dagli_incontri_precedenti(dopo)], [("task", nata.pk, False)])
        punto, gia = punto_da_precedente(dopo, "task", nata.pk)
        self.assertEqual((punto["task_id"], gia), (nata.pk, False))
        nata.status = TaskStatus.DONE
        nata.save()
        self.assertEqual(dagli_incontri_precedenti(dopo), [])

    def test_vrf_mancante_avvisa_ma_non_blocca(self):
        Project.objects.filter(pk=self.project.pk).update(created_at=timezone.now() - timedelta(days=90))
        self.client.force_login(self.pm)
        self.client.post(reverse("tasks:project_quick_task", args=[self.project.pk]), {"title": "Nasce lo stesso"})
        self.assertTrue(Task.objects.filter(title="Nasce lo stesso").exists())
        pagina = self.client.get(reverse("tasks:project_gantt", args=[self.project.pk]))
        self.assertContains(pagina, "scheda VRF da compilare (90 giorni")

    def test_collegamenti_del_pn_solo_se_c_e_qualcosa(self):
        self.client.force_login(self.pm)
        url = reverse("tasks:project_overview", args=[self.project.pk])
        Project.objects.filter(pk=self.project.pk).update(part_number="PN-NUOVO-1")
        self.assertNotContains(self.client.get(url), "Già nel portale su")
        prima = make_project(name="Primo lotto", created_by=self.pm, project_manager=self.pm)
        Project.objects.filter(pk=prima.pk).update(part_number="PN-NUOVO-1")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Già nel portale su PN-NUOVO-1")
        self.assertContains(pagina, "Kickoff Primo lotto")

    def test_commesse_simili_leggono_le_attivita_nate_negli_incontri(self):
        from tasks.ai_kickoff import commesse_simili

        altra = make_project(name="Commessa demo due", created_by=self.pm)
        incontro = KickoffMeeting.objects.create(project=altra, data="2026-10-10", created_by=self.pm)
        Task.objects.create(title="Rifare la presa", project=altra, created_by=self.pm, nata_in=incontro, status=TaskStatus.DONE)
        simili = commesse_simili(self.project, scope_queryset=Project.objects.all())
        self.assertEqual(simili[0]["problemi"], [{"titolo": "Rifare la presa", "risolto": True}])
