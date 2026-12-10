"""Centrale di comando → «Controllo dopo il deploy»: controlli, riservatezza, pagina (dati sintetici)."""
from __future__ import annotations

import base64
import json
import os
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from monitoring import controllo_deploy as cd


def _token_finto(ruoli):
    corpo = base64.urlsafe_b64encode(json.dumps({"roles": ruoli}).encode()).decode().rstrip("=")
    return f"intestazione.{corpo}.firma"


class ControlliTests(TestCase):
    def test_ruoli_letti_dal_token(self):
        self.assertEqual(cd._ruoli_del_token(_token_finto(["User.Read.All", "Mail.Read"])), {"User.Read.All", "Mail.Read"})

    def test_permessi_alternativi_ne_basta_uno(self):
        presenti, mancanti = cd._confronta(((("Mail.Read", "Mail.ReadWrite"), "caselle"), ("User.Read.All", "persone")),
                                           {"Mail.ReadWrite"})
        self.assertEqual(len(presenti), 1)
        self.assertEqual(mancanti, ["User.Read.All — persone"])

    def test_graph_mancanti_e_niente_token_in_chiaro(self):
        token = _token_finto(["User.Read.All"])
        with mock.patch("core.m365_graph.configurato", return_value=True), \
                mock.patch("core.m365_graph.token", return_value=token), \
                mock.patch("core.m365_graph.token_defender", side_effect=RuntimeError("non configurato")):
            voci = cd.controlla_graph()
        self.assertEqual(voci[0]["stato"], cd.AVVISO)
        self.assertTrue(any("AuditLog.Read.All" in d for d in voci[0]["dettagli"]))
        self.assertNotIn(token, json.dumps(voci))

    def test_migrazioni_applicate(self):
        self.assertEqual(cd.controlla_migrazioni()["stato"], cd.OK)

    def test_env_mostra_solo_i_nomi(self):
        segreto = "valore-segreto-sintetico-123"
        nomi = {n: segreto for n, _o, _u in cd.CHIAVI_ENV}
        with mock.patch.dict(os.environ, nomi):
            voce = cd.controlla_env()
        self.assertEqual(voce["stato"], cd.OK)
        self.assertNotIn(segreto, json.dumps(voce))
        senza = {n: "" for n, _o, _u in cd.CHIAVI_ENV}
        with mock.patch.dict(os.environ, senza):
            voce = cd.controlla_env()
        self.assertEqual(voce["stato"], cd.KO)
        self.assertTrue(any("REGISTRO_LOG_CHIAVE_SIGILLO" in d for d in voce["dettagli"]))

    def test_guardia_e_raccoglitore(self):
        from contatori.sorveglianza import impostazioni, segna_guardia_windows
        from registro_log.models import StatoRaccoglitore

        impostazioni()
        self.assertEqual(cd.controlla_guardia()["stato"], cd.KO)
        segna_guardia_windows()
        self.assertEqual(cd.controlla_guardia()["stato"], cd.OK)
        self.assertEqual(cd.controlla_raccoglitore()["stato"], cd.KO)
        StatoRaccoglitore.objects.update_or_create(pk=1, defaults={"battito_il": timezone.now(), "righe_oggi": 12})
        self.assertEqual(cd.controlla_raccoglitore()["stato"], cd.OK)
        StatoRaccoglitore.objects.filter(pk=1).update(battito_il=timezone.now() - timedelta(minutes=20))
        self.assertEqual(cd.controlla_raccoglitore()["stato"], cd.KO)

    def test_formazione_giorno_destinatari(self):
        from core.models import SiteConfig

        self.assertEqual(cd.controlla_formazione_giorno()["stato"], cd.KO)
        SiteConfig.objects.update_or_create(chiave="formazione_giorno_emails", defaults={"valore": "a@esempio.invalid, b@esempio.invalid"})
        voce = cd.controlla_formazione_giorno()
        self.assertEqual(voce["stato"], cd.OK)
        self.assertNotIn("esempio.invalid", json.dumps(voce))

    def test_punto_sospeso_registro_a_flussi(self):
        codici = {v["codice"]: v for v in cd.punti_sospesi()}
        self.assertEqual(codici["sospeso_registro_flussi"]["stato"], cd.SOSPESO)
        self.assertIn("GPO", codici["sospeso_registro_flussi"]["esito"])

    def test_un_controllo_rotto_non_ferma_gli_altri(self):
        def rotto():
            raise RuntimeError("guasto sintetico")

        with mock.patch.object(cd, "CONTROLLI", (rotto, cd.controlla_migrazioni)):
            esito = cd.controlla_tutto("prova")
        stati = {v["codice"]: v["stato"] for v in esito["voci"]}
        self.assertEqual(stati["migrazioni"], cd.OK)
        self.assertEqual(stati["rotto"], cd.AVVISO)
        self.assertEqual(esito["voci"][0]["stato"], cd.AVVISO)  # ordinate dal più grave


class PaginaTests(TestCase):
    def setUp(self):
        cache.delete(cd.CHIAVE_CACHE)
        self.admin = get_user_model().objects.create_superuser("cd_admin", "cd@esempio.invalid", "sintetica")
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)

    def test_pagina_vuota_poi_controlla_tutto(self):
        url = reverse("monitoring_admin:controllo_deploy")
        r = self.client.get(url)
        self.assertContains(r, "Controlla tutto")
        self.assertContains(r, "Nessun controllo ancora")
        with mock.patch("core.m365_graph.configurato", return_value=False):
            r = self.client.post(reverse("monitoring_admin:controllo_deploy_esegui"))
        self.assertRedirects(r, url, fetch_redirect_response=False)
        r = self.client.get(url)
        self.assertContains(r, "Migrazioni applicate")
        self.assertContains(r, "Archivio RegistroLog a flussi con sigillo")
        self.assertContains(r, "hub-kpi-riga")

    def test_get_su_esegui_non_ammesso(self):
        self.assertEqual(self.client.get(reverse("monitoring_admin:controllo_deploy_esegui")).status_code, 405)

    def test_utente_senza_permesso(self):
        utente = get_user_model().objects.create_user("cd_utente", "u@esempio.invalid", "sintetica")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        r = self.client.get(reverse("monitoring_admin:controllo_deploy"))
        self.assertIn(r.status_code, (302, 403))


class AssistenteTests(TestCase):
    """Variante A: passi in ordine e «Chiedi all'AI» con solo nomi e sì/no (dati sintetici)."""

    SEGRETO = "valore-segreto-sintetico-987"
    MAIL = "persona.sintetica@esempio.invalid"
    UTENTE = "utente_sintetico_42"

    def _esito_con_dati_sensibili(self):
        voci = [
            cd._voce("env", "Chiavi del file .env (solo i nomi)", cd.KO, f"2 chiavi mancanti; valore letto {self.SEGRETO}",
                     dettagli=["manca REGISTRO_LOG_CHIAVE_SIGILLO — sigillo", f"BACKUP_OFFSITE_URL=https://{self.SEGRETO}.esempio.invalid"]),
            cd._voce("formazione_giorno", "Destinatari della mail «Formazione del giorno»", cd.KO,
                     f"Nessun destinatario valido: {self.MAIL}", cosa_fare=f"scrivi a {self.MAIL}"),
            cd._voce("graph", "Consensi di Microsoft Graph", cd.AVVISO, f"Token di {self.UTENTE} senza AuditLog.Read.All",
                     dettagli=["AuditLog.Read.All — segnali di accesso"]),
            cd._voce("migrazioni", "Migrazioni applicate", cd.OK, "Tutte applicate."),
            *cd.punti_sospesi(),
        ]
        return {"voci": voci, "utente": self.UTENTE, "conteggi": {}, "versione": "9.9.9"}

    def test_passi_in_ordine_dal_piu_grave(self):
        passi = cd.passi_assistente(self._esito_con_dati_sensibili())
        self.assertEqual([p["stato"] for p in passi], [cd.KO, cd.KO, cd.AVVISO, cd.SOSPESO, cd.SOSPESO])
        self.assertEqual([p["numero"] for p in passi], [1, 2, 3, 4, 5])

    def test_ai_riceve_solo_nomi_e_si_no(self):
        testo = cd.stato_per_ai(self._esito_con_dati_sensibili())
        for vietato in (self.SEGRETO, self.MAIL, self.UTENTE, "esempio.invalid", "https://", "@"):
            self.assertNotIn(vietato, testo)
        self.assertIn("REGISTRO_LOG_CHIAVE_SIGILLO", testo)
        self.assertIn("BACKUP_OFFSITE_URL", testo)
        self.assertIn("AuditLog.Read.All", testo)
        self.assertIn("Migrazioni applicate: sì", testo)

    def test_chiedi_ai_passa_solo_lo_stato(self):
        from ai_assistant.services import OllamaChatResult

        admin = get_user_model().objects.create_superuser("cd_ai", "cd_ai@esempio.invalid", "sintetica")
        UserOnboarding.objects.update_or_create(user=admin, defaults={"completed": True})
        self.client.force_login(admin)
        cache.set(cd.CHIAVE_CACHE, dict(self._esito_con_dati_sensibili(), eseguito_il=timezone.now().isoformat()))
        with mock.patch("ai_assistant.services.chat_with_ollama",
                        return_value=OllamaChatResult(content="1. Aggiungi la chiave.", model="sintetico", done=True)) as chat:
            r = self.client.post(reverse("monitoring_admin:controllo_deploy_ai"))
        self.assertContains(r, "Aggiungi la chiave")
        inviato = json.dumps([chat.call_args.args, {k: str(v) for k, v in chat.call_args.kwargs.items()}])
        for vietato in (self.SEGRETO, self.MAIL, self.UTENTE, "cd_ai", "esempio.invalid"):
            self.assertNotIn(vietato, inviato)
        self.assertEqual(chat.call_args.kwargs["allowed_guides"], frozenset())

    def test_ai_spenta_non_rompe_la_pagina(self):
        admin = get_user_model().objects.create_superuser("cd_ai2", "cd_ai2@esempio.invalid", "sintetica")
        UserOnboarding.objects.update_or_create(user=admin, defaults={"completed": True})
        self.client.force_login(admin)
        cache.set(cd.CHIAVE_CACHE, dict(self._esito_con_dati_sensibili(), eseguito_il=timezone.now().isoformat()))
        with mock.patch("ai_assistant.services.chat_with_ollama", side_effect=RuntimeError("spenta")):
            r = self.client.post(reverse("monitoring_admin:controllo_deploy_ai"))
        self.assertContains(r, "non ha risposto")
        r = self.client.get(reverse("monitoring_admin:controllo_deploy") + "?assistente=1")
        self.assertContains(r, 'id="cd-assistente"')
        self.assertContains(r, "Passo 1 ·")
        self.assertContains(r, "Cosa riceve l'AI")
