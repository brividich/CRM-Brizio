"""Persona che non vuole mail dal portale: le mail verso di lei non partono. Dati sintetici."""
from __future__ import annotations

from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMessage
from django.test import TestCase, override_settings

from anagrafica.forms import AnagraficaAziendaleForm
from anagrafica.models import DipendenteAnagraficaAziendale
from automazioni.mail_inviate import registra
from automazioni.models import EmailInviata
from core.legacy_models import AnagraficaDipendente, UtenteLegacy
from core.mail_esclusioni import indirizzi_della_persona, indirizzi_esclusi


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class MailEsclusePersonaTest(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        utente = UtenteLegacy.objects.create(nome="Uno Alfa", email="alfa.login@example.local", password="x", attivo=True)
        self.alfa = AnagraficaDipendente.objects.create(
            nome="ALFA", cognome="UNO", email="alfa", email_notifica="Alfa.Uno@example.local", utente_id=utente.id,
        )
        self.beta = AnagraficaDipendente.objects.create(nome="BETA", cognome="DUE", email_notifica="beta@example.local")
        self.az = DipendenteAnagraficaAziendale.objects.create(
            legacy_anagrafica_id=self.alfa.id, email_aziendale="alfa.az@example.local",
        )

    def _escludi(self):
        self.az.no_mail_portale = True
        self.az.motivo_no_mail = "richiesta della persona"
        self.az.save()

    def test_indirizzi_della_persona(self):
        self.assertEqual(
            indirizzi_della_persona(self.alfa.id),
            ["alfa.az@example.local", "alfa.login@example.local", "alfa.uno@example.local"],
        )

    def test_senza_esclusione_la_mail_parte(self):
        self.assertEqual(EmailMessage("Prova", "x", to=["alfa.uno@example.local"]).send(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_esclusa_non_parte_e_resta_nel_registro(self):
        self._escludi()
        inviate = EmailMessage("Esito richiesta", "x", to=["Alfa <ALFA.UNO@example.local>"]).send()
        self.assertEqual(inviate, 1)  # gestita: chi chiama non la ritenta
        self.assertEqual(mail.outbox, [])
        riga = EmailInviata.objects.get()
        self.assertEqual(riga.esito, EmailInviata.ESITO_ESCLUSA)
        self.assertEqual(riga.destinatari, "alfa.uno@example.local")
        # Il chiamante che registra da sé completa la stessa riga, senza cambiarne l'esito.
        registra(origine="assenze_esito", destinatari=["alfa.uno@example.local"], oggetto="Esito richiesta")
        riga = EmailInviata.objects.get()
        self.assertEqual((riga.origine, riga.esito), ("assenze_esito", EmailInviata.ESITO_ESCLUSA))

    def test_codice_2fa_parte_sempre(self):
        from core.mail_esclusioni import sempre

        self._escludi()
        with sempre():
            EmailMessage("Codice di verifica", "x", to=["alfa.uno@example.local"]).send()
        self.assertEqual(len(mail.outbox), 1)

    def test_altri_destinatari_ricevono(self):
        self._escludi()
        msg = EmailMessage("Avviso", "x", to=["beta@example.local", "alfa.az@example.local"],
                           cc=["alfa.login@example.local"], bcc=["alfa.uno@example.local"])
        self.assertEqual(msg.send(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].recipients(), ["beta@example.local"])
        esiti = dict(EmailInviata.objects.values_list("esito", "destinatari"))
        self.assertEqual(esiti[EmailInviata.ESITO_INVIATA], "beta@example.local")
        self.assertIn("alfa.az@example.local", esiti[EmailInviata.ESITO_ESCLUSA])

    def test_casella_condivisa_non_fermata(self):
        AnagraficaDipendente.objects.create(nome="GAMMA", cognome="TRE", email_notifica="alfa.uno@example.local")
        self._escludi()
        self.assertNotIn("alfa.uno@example.local", indirizzi_esclusi())
        self.assertIn("alfa.az@example.local", indirizzi_esclusi())

    def test_togliere_la_spunta_riapre_subito(self):
        self._escludi()
        self.assertTrue(indirizzi_esclusi())
        self.az.no_mail_portale = False
        self.az.save()
        self.assertEqual(indirizzi_esclusi(), {})

    def test_form_svuota_motivo_senza_spunta(self):
        form = AnagraficaAziendaleForm(instance=self.az, data={"motivo_no_mail": "x", "badge": ""})
        form.is_valid()
        self.assertEqual(form.cleaned_data.get("motivo_no_mail"), "")
