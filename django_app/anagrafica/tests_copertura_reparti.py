"""Griglia corso × reparto della Copertura formativa, sollecito ai capi e promemoria del capo al team."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import AnagraficaDipendente, UtenteLegacy

from .models_formazione import (
    TrainingAssignment, TrainingCourse, TrainingEmployeeRecord, TrainingPlan, TrainingRequirementRule, TrainingSlide,
)
from .models_solleciti import SollecitoFormazione
from .services import copertura_reparti, solleciti_formazione as ss
from .services.training_eligibility import righe_gap_formativo

User = get_user_model()
MAPPA = "anagrafica.services.reparto_canonico.build_responsabile_effettivo_map"


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class _Base(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.piano = TrainingPlan.objects.create(codice="P-CR", nome="Piano")
        self.capo = self._persona("Capo", "Officina", utente=901, email="capo@example.invalid")
        self.a = self._persona("Alfa", "Officina", utente=902)
        self.b = self._persona("Beta", "Officina")
        self.c = self._persona("Gamma", "Collaudo")
        self.obbligo = self._corso("CR-1", "Antincendio", self.a, self.b, self.c)
        TrainingEmployeeRecord.objects.create(
            corso=self.obbligo, legacy_anagrafica_id=self.a, data_completamento=self.oggi, idoneo=True,
            ore_frequentate=4)
        self.online = self._corso("CR-2", "Phishing", is_elearning=True)
        TrainingSlide.objects.create(corso=self.online, ordine=1, titolo="S", contenuto="t")
        TrainingAssignment.objects.create(corso=self.online, legacy_anagrafica_id=self.a,
                                          due_date=self.oggi - timedelta(days=2))
        p = mock.patch(MAPPA, side_effect=lambda ids=None: {self.a: self.capo, self.b: self.capo})
        p.start()
        self.addCleanup(p.stop)
        self.client.force_login(User.objects.create_superuser("cr.hr", "hr@example.invalid", "x"))

    def _persona(self, cognome, reparto, utente=None, email=""):
        if utente:
            UtenteLegacy.objects.create(id=utente, nome=cognome, email=f"{utente}@example.invalid", password="x",
                                        attivo=True)
        return AnagraficaDipendente.objects.create(
            nome="Test", cognome=cognome, aliasusername=f"{cognome.lower()}.cr", reparto=reparto,
            utente_id=utente, email_notifica=email).id

    def _corso(self, codice, titolo, *persone, **campi):
        corso = TrainingCourse.objects.create(piano=self.piano, codice=codice, titolo=titolo, durata_ore_teorica=4,
                                              stato="ATTIVO", **campi)
        for pid in persone:
            TrainingRequirementRule.objects.create(corso=corso, legacy_anagrafica_id=pid, is_active=True,
                                                   is_mandatory=True)
        return corso

    def _griglia(self, vista):
        info = {}
        righe = righe_gap_formativo(vista=vista, info=info)[2]
        return copertura_reparti.griglia(info["voci"], info["persone"]), righe


class GrigliaTests(_Base):
    def test_conta_solo_chi_deve_fare_il_corso(self):
        g, righe = self._griglia("obbligatori")
        self.assertEqual([r["nome"] for r in g["reparti"]], ["Collaudo", "Officina"])
        self.assertEqual([(r["cella"]["ok"], r["cella"]["totale"], r["cella"]["pct"]) for r in g["reparti"]],
                         [(0, 1, 0), (1, 2, 50)])
        # La griglia e l'elenco sotto contano le stesse mancanze.
        self.assertEqual(g["totale"]["totale"] - g["totale"]["ok"], len(righe))

    def test_viste_online_e_tutti(self):
        g, righe = self._griglia("online")
        self.assertEqual([r["corso"].pk for r in g["righe"]], [self.online.pk])
        self.assertEqual([r["stato"] for r in righe], ["SCADUTO"])
        g, _ = self._griglia("tutti")
        self.assertEqual({r["corso"].pk for r in g["righe"]}, {self.obbligo.pk, self.online.pk})

    def test_corso_assegnato_e_completato_e_in_regola(self):
        TrainingEmployeeRecord.objects.create(corso=self.online, legacy_anagrafica_id=self.a, idoneo=True,
                                              data_completamento=self.oggi, ore_frequentate=1)
        self.assertEqual(self._griglia("online")[1], [])

    def test_pagina_ed_export_seguono_la_vista(self):
        r = self.client.get(reverse("anagrafica:formazione_copertura"), {"vista": "online"})
        self.assertContains(r, "Phishing")
        self.assertNotContains(r, "Antincendio")
        self.assertContains(r, "Sollecita i capi")
        from .exports_formazione import _formazione_copertura_rows
        req = mock.Mock(GET={"vista": "online"}, user=mock.Mock(is_superuser=True))
        with mock.patch("anagrafica.views._helpers._ambito_visibili", return_value=None):
            self.assertEqual(len(_formazione_copertura_rows(req, "filtered")), 1)


class SollecitoTests(_Base):
    url = property(lambda self: reverse("anagrafica:formazione_copertura_sollecito"))

    def _invia(self, **dati):
        with mock.patch("core.notifiche.invia_notifica") as n:
            r = self.client.post(self.url, {"vista": "tutti", "capo": [self.capo], **dati})
        self.assertEqual(r.status_code, 302)
        return n

    def test_anteprima_un_capo_e_chi_non_ne_ha(self):
        r = self.client.get(self.url, {"vista": "tutti"})
        self.assertEqual([c["id"] for c in r.context["capi"]], [self.capo])
        self.assertEqual({p["id"] for p in r.context["capi"][0]["persone"]}, {self.a, self.b})
        self.assertEqual([p["id"] for p in r.context["senza_capo"]], [self.c])
        self.assertFalse(SollecitoFormazione.objects.exists())

    def test_filtro_reparto(self):
        r = self.client.get(self.url, {"vista": "tutti", "reparto": "Collaudo"})
        self.assertEqual(r.context["capi"], [])

    def test_un_messaggio_solo_per_capo_e_registro(self):
        n = self._invia()
        self.assertEqual([c.args[0] for c in n.call_args_list], [901])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["capo@example.invalid"])
        self.assertIn("Antincendio", mail.outbox[0].body)
        s = SollecitoFormazione.objects.get()
        self.assertEqual((s.tipo, s.n_persone, s.email_inviata, s.notifica_inviata), ("CAPO", 2, True, True))
        # Doppio clic: niente secondo invio, e l'anteprima segnala il sollecito recente.
        self.assertFalse(self._invia().called)
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(self.client.get(self.url, {"vista": "tutti"}).context["capi"][0]["recente"])

    def test_capo_non_spuntato_non_riceve(self):
        self.assertFalse(self._invia(capo=[]).called)
        self.assertEqual(mail.outbox, [])

    def test_senza_permesso_di_modifica(self):
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, {"capo": [self.capo]}).status_code, 403)
        self.assertFalse(SollecitoFormazione.objects.exists())


class MioTeamTests(_Base):
    def setUp(self):
        super().setUp()
        for nome, valore in (("anagrafica.views_mio_team.membri_team", [self.a, self.b]),
                             ("anagrafica.views._current_legacy_anagrafica_id", self.capo),
                             ("anagrafica.views_solleciti_formazione._current_legacy_anagrafica_id", self.capo)):
            p = mock.patch(nome, return_value=valore)
            p.start()
            self.addCleanup(p.stop)

    def test_vede_solo_i_corsi_dei_suoi(self):
        r = self.client.get(reverse("anagrafica:mio_team"))
        self.assertEqual({p["id"] for p in r.context["corsi_team"]}, {self.a, self.b})
        self.assertContains(r, "Ricorda a tutti")

    def test_ricorda_una_volta_al_giorno(self):
        url = reverse("anagrafica:mio_team_ricorda_corsi")
        self.assertEqual(self.client.get(url).status_code, 405)
        with mock.patch("core.notifiche.invia_notifica") as n:
            r = self.client.post(url)
            self.client.post(url)
        self.assertRedirects(r, reverse("anagrafica:mio_team") + "#corsi-da-fare", fetch_redirect_response=False)
        # Beta non ha un utente: solo Alfa riceve, con il link al suo corso online.
        self.assertEqual([c.args[0] for c in n.call_args_list], [902])
        self.assertEqual(n.call_args.args[3], reverse("anagrafica:formazione_online_player", args=[self.online.pk]))
        self.assertEqual(SollecitoFormazione.objects.filter(tipo="TEAM").count(), 1)
        self.assertTrue(ss.ricordato_oggi(self.capo))
