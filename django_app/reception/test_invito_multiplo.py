"""Invito multiplo: un codice a testa, «Sei insieme a…?» al chiosco, uscita insieme. Dati sintetici."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding

from . import invito_multiplo, servizi, tasks
from .models import Cartellino, EventoVisita, Preregistrazione, Referente, Visita
from .tests import Base

OGGI = timezone.localdate


@override_settings(RECEPTION_NATIVA=True, CHIOSCO_ALLOWED_IPS=["127.0.0.1"], SECURE_SSL_REDIRECT=False)
class InvitoMultiploTests(Base):
    def setUp(self):
        super().setUp()
        Cartellino.objects.create(numero="03")
        self.inviti = invito_multiplo.crea_inviti(
            [{"nome": "Anna Uno", "email": "anna@example.local", "azienda": "Alfa"},
             {"nome": "Bruno Due", "email": "bruno@example.local", "azienda": "Alfa"},
             {"nome": "Carla Tre", "email": "carla@example.local", "azienda": "Alfa"}],
            referente=self.ref, creata_da="test", motivo="Altro", data_visita=OGGI(),
        )

    def api(self, azione, **dati):
        return self.client.post(reverse("chiosco:api", args=[azione]), json.dumps(dati), content_type="application/json").json()

    def entra_con_codice(self, n=0):
        return self.api("prereg-entra", code=self.inviti[n].codice, gdpr_consent=True)

    def test_un_codice_a_testa_stesso_gruppo(self):
        codici = {p.codice for p in self.inviti}
        gruppi = {p.gruppo for p in self.inviti}
        self.assertEqual(len(codici), 3)
        self.assertEqual(len(gruppi), 1)
        self.assertNotEqual(gruppi.pop(), "")

    def test_invito_singolo_senza_gruppo(self):
        (pre,) = invito_multiplo.crea_inviti([{"nome": "Solo Uno", "email": "solo@example.local"}], referente=self.ref,
                                             creata_da="test")
        self.assertEqual(pre.gruppo, "")

    def test_codice_propone_gli_altri_e_li_registra_con_un_cartellino_a_testa(self):
        r = self.entra_con_codice()
        self.assertTrue(r["success"])
        self.assertEqual([c["nome"] for c in r["compagni"]], ["Bruno Due", "Carla Tre"])
        self.assertNotIn("email", r["compagni"][0])
        esito = self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[c["id"] for c in r["compagni"]])
        self.assertTrue(esito["success"])
        self.assertEqual([e["cartellino"] for e in esito["entrati"]], ["02", "03"])
        self.assertEqual(Visita.objects.filter(stato=Visita.DENTRO).count(), 3)
        self.assertFalse(Preregistrazione.objects.filter(usata_il__isnull=True).exists())
        # L'informativa l'ha accettata chi ha confermato, per conto degli altri: resta scritto sulle loro visite.
        self.assertEqual(EventoVisita.objects.filter(azione="INFORMATIVA_PER_CONTO").count(), 2)

    def test_chi_non_viene_spuntato_tiene_il_codice(self):
        r = self.entra_con_codice()
        self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[self.inviti[1].pk])
        self.assertIsNone(Preregistrazione.objects.get(pk=self.inviti[2].pk).usata_il)
        dopo = self.entra_con_codice(2)
        self.assertTrue(dopo["success"])
        self.assertNotIn("compagni", dopo)  # nessun altro da proporre

    def test_chiave_falsa_o_id_di_altri_non_registra_nessuno(self):
        estraneo = servizi.crea_preregistrazione(ospite_nome="Ezio Estraneo", ospite_email="e@example.local",
                                                 referente=self.ref, creata_da="test")
        r = self.entra_con_codice()
        self.assertFalse(self.api("gruppo-entra", chiave="falsa", ids=[self.inviti[1].pk])["success"])
        esito = self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[estraneo.pk])
        self.assertEqual(esito["entrati"], [])
        self.assertIsNone(Preregistrazione.objects.get(pk=estraneo.pk).usata_il)

    def test_cartellini_finiti_entra_senza(self):
        Cartellino.objects.filter(numero="03").update(disponibile=False)
        r = self.entra_con_codice()
        esito = self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[self.inviti[1].pk, self.inviti[2].pk])
        self.assertEqual([e["senza_cartellino"] for e in esito["entrati"]], [False, True])

    def test_dal_chiosco_con_il_nome_usa_l_invito_di_oggi(self):
        ospite = servizi.ospite_da_dati(nome="Bruno", cognome="Due", email="bruno@example.local")
        visita = servizi.registra_ingresso(ospite, referente_nome="Referente Prova")
        self.assertEqual(Preregistrazione.objects.get(pk=self.inviti[1].pk).visita_id, visita.pk)
        self.assertEqual([c["nome"] for c in invito_multiplo.da_proporre(visita)], ["Anna Uno", "Carla Tre"])

    def test_uscita_con_gli_altri_ancora_dentro(self):
        r = self.entra_con_codice()
        self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[self.inviti[1].pk, self.inviti[2].pk])
        trovate = self.api("cerca-uscita", badge="01")["visits"]
        compagni = trovate[0]["compagni"]
        self.assertEqual([c["guest_name"] for c in compagni], ["Bruno Due", "Carla Tre"])
        esito = self.api("uscita", visit_id=trovate[0]["visit_id"], badge="01", compagni=[c["visit_id"] for c in compagni[:1]])
        self.assertEqual([u["cartellino"] for u in esito["usciti"]], ["02"])
        self.assertEqual(list(Visita.objects.filter(stato=Visita.DENTRO).values_list("cartellino", flat=True)), ["03"])
        self.assertTrue(Cartellino.objects.get(numero="02").disponibile)

    @patch("core.email_utils.send_hub_mail")
    def test_referente_riceve_una_mail_sola_con_tutti(self, invia):
        r = self.entra_con_codice()
        self.api("gruppo-entra", chiave=r["gruppo_chiave"], ids=[self.inviti[1].pk, self.inviti[2].pk])
        tasks.invia_avvisi_referenti()
        self.assertEqual(invia.call_count, 1)
        oggetto, testo = invia.call_args[0][0], invia.call_args[0][1]
        self.assertIn("e altri 2", oggetto)
        self.assertIn("Bruno Due, cartellino 02", testo)

    @patch("core.email_utils.send_hub_mail")
    def test_avviso_aspetta_la_conferma_degli_altri(self, invia):
        self.entra_con_codice()
        tasks.invia_avvisi_referenti()
        invia.assert_not_called()
        Visita.objects.update(ingresso=timezone.now() - timedelta(seconds=invito_multiplo.ATTESA_AVVISO_SECONDI + 5))
        tasks.invia_avvisi_referenti()
        self.assertEqual(invia.call_count, 1)


@override_settings(RECEPTION_NATIVA=True)
class PannelloInvitoMultiploTests(Base):
    def setUp(self):
        super().setUp()
        user = get_user_model().objects.create_superuser("rc_admin", "rc.admin@example.local", "x")
        UserOnboarding.objects.get_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)

    @patch("reception.mail.invia_invito")
    def test_modulo_con_piu_persone_crea_un_invito_a_testa(self, invia):
        r = self.client.post(reverse("reception:preregistrazioni"), {
            "nome": ["Anna Uno", "Bruno Due"], "email": ["anna@example.local", "bruno@example.local"],
            "azienda": ["Alfa", "Alfa"], "referente": self.ref.pk, "data_visita": OGGI().isoformat(), "motivo": "Altro",
        })
        self.assertEqual(r.status_code, 302)
        inviti = list(Preregistrazione.objects.order_by("pk"))
        self.assertEqual([p.ospite_nome for p in inviti], ["Anna Uno", "Bruno Due"])
        self.assertEqual(len({p.gruppo for p in inviti}), 1)
        # Il referente riceve una mail sola: solo il primo invito la manda, con tutti i nomi.
        self.assertEqual([c.kwargs.get("referente") for c in invia.call_args_list], [True, False])

    def test_email_doppia_rifiutata(self):
        self.client.post(reverse("reception:preregistrazioni"), {
            "nome": ["Anna Uno", "Bruno Due"], "email": ["anna@example.local", "anna@example.local"],
            "azienda": ["", ""], "referente": self.ref.pk, "motivo": "Altro",
        })
        self.assertFalse(Preregistrazione.objects.exists())

    def test_uscita_di_tutti_dal_pannello(self):
        inviti = invito_multiplo.crea_inviti(
            [{"nome": "Anna Uno", "email": "anna@example.local"}, {"nome": "Bruno Due", "email": "bruno@example.local"}],
            referente=self.ref, creata_da="test", data_visita=OGGI())
        v = servizi.ingresso_da_codice(inviti[0].codice)
        invito_multiplo.entra_insieme(v, [inviti[1].pk])
        pagina = self.client.get(reverse("reception:cruscotto")).content.decode()
        self.assertIn("Uscita di tutti (2)", pagina)
        self.client.post(reverse("reception:visita_uscita", args=[v.pk]), {"insieme": "1"})
        self.assertFalse(Visita.objects.filter(stato=Visita.DENTRO).exists())


@override_settings(RECEPTION_NATIVA=True)
class AnnunciaInvitoMultiploTests(Base):
    def setUp(self):
        super().setUp()
        user = get_user_model().objects.create_superuser("dip_annuncia", "dip.annuncia@example.local", "x")
        UserOnboarding.objects.get_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)

    @patch("reception.mail.invia_invito")
    def test_annuncia_con_piu_persone(self, invia):
        r = self.client.post(reverse("reception:annuncia"), {
            "nome": ["Anna Uno", "Bruno Due", "Carla Tre"],
            "email": ["anna@example.local", "bruno@example.local", "carla@example.local"],
            "azienda": ["Alfa", "Alfa", ""], "data_visita": OGGI().isoformat(), "motivo": "Altro",
        })
        self.assertEqual(r.status_code, 302)
        inviti = list(Preregistrazione.objects.order_by("pk"))
        self.assertEqual(len(inviti), 3)
        self.assertEqual(len({p.gruppo for p in inviti}), 1)
        self.assertEqual({p.referente_email for p in inviti}, {"dip.annuncia@example.local"})
        self.assertEqual([c.kwargs.get("referente") for c in invia.call_args_list], [True, False, False])
        pagina = self.client.get(reverse("reception:annuncia")).content.decode()
        self.assertIn("+ Aggiungi una persona", pagina)
        self.assertIn("con Bruno Due, Carla Tre", pagina)


@override_settings(RECEPTION_NATIVA=True, CHIOSCO_ALLOWED_IPS=["127.0.0.1"], SECURE_SSL_REDIRECT=False)
class LeTueVisiteTests(Base):
    """«Cambia o annulla», «Invita di nuovo» e «Arrivati X di N» in «Annuncia una visita»."""

    def setUp(self):
        super().setUp()
        user = get_user_model().objects.create_superuser("dip_visite", "dip.visite@example.local", "x")
        UserOnboarding.objects.get_or_create(user=user, defaults={"completed": True})
        self.client.force_login(user)
        self.mio = Referente.objects.create(nome="Dip", cognome="Visite", email="dip.visite@example.local")
        self.inviti = invito_multiplo.crea_inviti(
            [{"nome": "Anna Uno", "email": "anna@example.local", "azienda": "Alfa"},
             {"nome": "Bruno Due", "email": "bruno@example.local", "azienda": "Alfa"},
             {"nome": "Carla Tre", "email": "carla@example.local", "azienda": "Alfa"}],
            referente=self.mio, creata_da="test", motivo="Altro", data_visita=OGGI() + timedelta(days=2),
        )
        self.url = lambda p: reverse("reception:annuncia_invito", args=[p.pk])

    @patch("reception.mail.invia_invito")
    def test_cambia_giorno_a_tutto_il_gruppo(self, invia):
        nuovo = OGGI() + timedelta(days=5)
        r = self.client.post(self.url(self.inviti[0]), {"azione": "giorno", "tutti": "1", "data_visita": nuovo.isoformat(),
                                                        "ora_inizio": "10:00"})
        self.assertEqual(r.status_code, 302)
        for p in Preregistrazione.objects.all():
            self.assertEqual(p.data_visita, nuovo)
            self.assertEqual(timezone.localtime(p.scade_il).date(), nuovo)
            self.assertNotEqual(p.gruppo, "")
        self.assertEqual([c.kwargs.get("referente") for c in invia.call_args_list], [True, False, False])

    @patch("reception.mail.invia_invito")
    def test_cambia_giorno_a_uno_solo_lo_toglie_dal_gruppo(self, invia):
        nuovo = OGGI() + timedelta(days=5)
        self.client.post(self.url(self.inviti[1]), {"azione": "giorno", "data_visita": nuovo.isoformat()})
        bruno = Preregistrazione.objects.get(pk=self.inviti[1].pk)
        self.assertEqual((bruno.data_visita, bruno.gruppo), (nuovo, ""))
        self.assertEqual(Preregistrazione.objects.exclude(pk=bruno.pk).filter(data_visita=OGGI() + timedelta(days=2)).count(), 2)
        self.assertEqual(invia.call_count, 1)

    @patch("reception.mail.invia_invito")
    def test_giorno_passato_rifiutato(self, invia):
        self.client.post(self.url(self.inviti[0]), {"azione": "giorno", "data_visita": (OGGI() - timedelta(days=1)).isoformat()})
        self.assertEqual(Preregistrazione.objects.filter(data_visita=OGGI() + timedelta(days=2)).count(), 3)
        invia.assert_not_called()

    @patch("reception.mail.invia_annullamento")
    def test_annulla_tutti_o_uno(self, annulla):
        self.client.post(self.url(self.inviti[2]), {"azione": "annulla"})
        self.assertEqual(Preregistrazione.objects.count(), 2)
        self.client.post(self.url(self.inviti[0]), {"azione": "annulla", "tutti": "1"})
        self.assertEqual(Preregistrazione.objects.count(), 0)
        self.assertEqual(annulla.call_count, 3)

    def test_solo_i_propri_inviti(self):
        (altrui,) = invito_multiplo.crea_inviti([{"nome": "Ospite Altrui", "email": "altrui@example.local"}],
                                                referente=self.ref, creata_da="test", data_visita=OGGI())
        r = self.client.post(self.url(altrui), {"azione": "annulla"})
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Preregistrazione.objects.filter(pk=altrui.pk).exists())

    def test_pagina_mostra_cambia_e_arrivati(self):
        Preregistrazione.objects.filter(pk=self.inviti[0].pk).update(usata_il=timezone.now())
        pagina = self.client.get(reverse("reception:annuncia")).content.decode()
        self.assertIn("Cambia o annulla", pagina)
        self.assertIn("Arrivati 1 di 3", pagina)
        self.assertIn("Vale anche per", pagina)

    def test_invita_di_nuovo_precompila_il_gruppo(self):
        Cartellino.objects.create(numero="03")
        Preregistrazione.objects.update(data_visita=OGGI())
        r = self.client.post(reverse("chiosco:api", args=["prereg-entra"]),
                             json.dumps({"code": self.inviti[0].codice, "gdpr_consent": True}), content_type="application/json").json()
        self.assertTrue(r["success"])
        visita = Visita.objects.get()
        pagina = self.client.get(reverse("reception:annuncia") + f"?ripeti={visita.pk}").content.decode()
        self.assertIn('value="Anna Uno"', pagina)
        self.assertIn('value="bruno@example.local"', pagina)
        self.assertIn('value="Carla Tre"', pagina)
        self.assertIn("Stesse persone e stesso motivo", pagina)
