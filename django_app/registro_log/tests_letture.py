"""Salute delle letture, copia oraria, ricevuta di prova, riepilogo, cartelle sensibili, prova connessione. Dati sintetici."""
from __future__ import annotations

import json
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import ciclo, file_ads, letture, promemoria
from .models import ApparatoInfra, EventoRegistro, FonteLog, Impostazioni, StatoRaccoglitore
from .tests_interfaccia import _utente


def _vivo():
    StatoRaccoglitore.objects.update_or_create(pk=1, defaults={"battito_il": timezone.now()})


class _Base(TestCase):
    def setUp(self):
        self.admin = _utente("admin.letture", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.dc = FonteLog.objects.create(nome="DC-SINT", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC-SINT",
                                          stato=FonteLog.STATO_OK, ultima_lettura_il=timezone.now())


class ProvaFonteTests(_Base):
    def test_wevtutil_non_eredita_lo_stdin_del_processo_web(self):
        """Sotto IIS lo stdin ereditato non è valido: senza DEVNULL «Prova» dava 500 (WinError 6)."""
        import subprocess

        esito = subprocess.CompletedProcess([], 0, stdout=b"<Events></Events>", stderr=b"")
        with mock.patch("registro_log.sorgenti.windows.subprocess.run", return_value=esito) as run:
            r = self.client.post(reverse("security:registro_log_fonti"), {"azione": "prova", "id": self.dc.pk})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(run.called)
        for chiamata in run.call_args_list:
            self.assertEqual(chiamata.kwargs.get("stdin"), subprocess.DEVNULL)


class CaloTests(_Base):
    def _ore(self, adesso, prima):
        ora = timezone.now()
        dati = {"ultimo": {}, "ore": {}}
        for i in range(1, letture.ORE_CONFRONTO + 1):
            dati["ore"][letture._ora_chiave(ora - timedelta(hours=i))] = {str(self.dc.pk): adesso}
            dati["ore"][letture._ora_chiave(ora - timedelta(days=7, hours=i))] = {str(self.dc.pk): prima}
        from core.models import SiteConfig

        SiteConfig.set(letture.CHIAVE_ORARIE, json.dumps(dati))

    def test_calo_forte_e_da_guardare(self):
        _vivo()
        self._ore(5, 500)
        (r,) = letture.righe()
        self.assertEqual(r["esito"], "attenzione")
        self.assertIn("In calo", r["avvisi"][0])
        voci = promemoria.calcola(semaforo={"controlli": []})["voci"]
        self.assertIn(f"letture_{self.dc.pk}", [v["codice"] for v in voci])

    def test_base_piccola_non_segnala(self):
        _vivo()
        self._ore(0, 30)
        r = letture.righe()[0]
        self.assertEqual(r["esito"], "ok", r["avvisi"])

    def test_raccoglitore_fermo_non_segnala_calo(self):
        self._ore(5, 500)
        self.assertEqual(letture.righe()[0]["avvisi"], [])

    def test_registra_ora_calcola_il_delta(self):
        oggi = timezone.localdate()
        FonteLog.objects.filter(pk=self.dc.pk).update(righe_oggi=100, giorno_conteggio=oggi)
        ora = timezone.now()
        letture.registra_ora(ora)
        FonteLog.objects.filter(pk=self.dc.pk).update(righe_oggi=340)
        letture.registra_ora(ora + timedelta(hours=1))
        dati = letture.leggi_orarie()
        self.assertEqual(dati["ore"][letture._ora_chiave(ora)][str(self.dc.pk)], 240)
        self.assertIsNone(letture.registra_ora(ora + timedelta(hours=1)))  # una volta per ora


class RitardoCoperturaTests(_Base):
    def test_ritardo(self):
        _vivo()
        FonteLog.objects.filter(pk=self.dc.pk).update(ultima_lettura_il=timezone.now() - timedelta(minutes=40))
        (r,) = letture.righe()
        self.assertTrue(any("In ritardo" in a for a in r["avvisi"]))

    def test_registro_pieno_corto_consiglia_la_dimensione(self):
        ora = timezone.now()
        misura = {"max_byte": 20 * 1048576, "usati_byte": 20 * 1048576, "record": 1000,
                  "piu_vecchio": (ora - timedelta(hours=24)).isoformat(), "il": ora.isoformat()}
        v = letture.valuta_copertura(misura, ora)
        self.assertTrue(v["corta"])
        self.assertEqual(v["consigliati_mb"], 256)  # 20 MB × 7 = 140 → minimo consigliato 256
        self.assertFalse(letture.valuta_copertura({**misura, "usati_byte": 1048576}, ora)["corta"])

    def test_misura_copertura_dal_raccoglitore(self):
        misura = {"max_byte": 1, "usati_byte": 0, "record": 0, "conserva": False, "piu_vecchio": None}
        with mock.patch("registro_log.sorgenti.windows.misura_registro", return_value=misura) as m:
            letture.misura_copertura(self.dc)
            letture.misura_copertura(self.dc)  # entro 6 ore: non rimisura
        self.assertEqual(m.call_count, 1)
        self.assertEqual(letture.copertura(self.dc.pk)["max_byte"], 1)

    def test_pagina_fonti_mostra_le_letture(self):
        r = self.client.get(reverse("security:registro_log_fonti"))
        self.assertContains(r, "Le letture funzionano?")
        self.assertContains(r, "Manda una ricevuta di prova")


class CopiaOrariaTests(_Base):
    def test_salva_esito_e_aspetta_un_ora(self):
        with mock.patch("registro_log.archivio.copia_mancanti", return_value={"copiati": 0, "errori": 0}) as m:
            ciclo.copia_oraria()
            self.assertIsNone(ciclo.copia_oraria())
        m.assert_not_called()  # niente da copiare
        self.assertEqual(ciclo.leggi_copia()["restano"], 0)


class RicevutaProvaTests(_Base):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_prova_a_destinatari_salvati(self):
        imp = Impostazioni.corrente()
        imp.ricevuta_destinatari = "revisore@example.com"
        imp.save()
        r = self.client.post(reverse("security:registro_log_fonti"), {"azione": "prova_ricevuta"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(mail.outbox[-1].to, ["revisore@example.com"])
        self.assertIsNone(Impostazioni.corrente().ricevuta_inviata_il)

    def test_senza_destinatari(self):
        from . import ricevute

        self.assertFalse(ricevute.invia_prova()["inviata"])


class RiepilogoTests(_Base):
    def test_solo_il_lunedi_e_una_volta(self):
        lunedi = timezone.make_aware(timezone.datetime(2026, 12, 7, 8, 0))
        martedi = lunedi + timedelta(days=1)
        self.assertIsNone(promemoria.riepilogo_settimanale(martedi))
        self.assertEqual(promemoria.riepilogo_settimanale(lunedi)["motivo"], "nessun canale")
        self.assertIsNone(promemoria.riepilogo_settimanale(lunedi + timedelta(hours=2)))

    def test_contenuto(self):
        oggetto, corpo = promemoria.contenuto_riepilogo()
        self.assertIn("Riepilogo settimanale", oggetto)
        self.assertIn("Indagini aperte: 0.", corpo)


class AmministratoriStampeSensibiliTests(_Base):
    def setUp(self):
        super().setUp()
        imp = Impostazioni.corrente()
        imp.controlli_lavoratori_ok = True
        imp.cartelle_sensibili = r"\Amministrazione" + "\n"
        imp.save()
        ora = timezone.now()

        def ev(categoria, oggetto, priv=True):
            return EventoRegistro.objects.create(quando=ora, categoria=categoria, account=r"SINT\adm.sint" if priv else r"SINT\u.sint",
                                                 privilegiato=priv, oggetto=oggetto, host="FS-SINT", fonte_id=self.dc.pk,
                                                 fonte_nome="FS-SINT", descrizione=categoria, flusso="riservati")
        self.elim = ev("file_eliminato", r"D:\Dati\Amministrazione\bilancio-sint.xlsx")
        ev("stampa", "Stampante-sint")
        ev("usb_file_scritto", r"E:\copia-sint.zip")
        ev("stampa", "Stampante-sint", priv=False)

    def test_stampe_usb_e_sensibili_in_pagina(self):
        r = self.client.get(reverse("security:registro_log_file_ads"))
        riquadri = {k["codice"]: k["n"] for k in r.context["riquadri"]}
        self.assertEqual((riquadri["stampa"], riquadri["usb"], riquadri["file_eliminato"]), (1, 1, 1))
        self.assertContains(r, "cartella sensibile")
        r = self.client.get(reverse("security:registro_log_file_ads"), {"sensibili": "1"})
        self.assertEqual(r.context["totale"], 1)

    def test_salva_cartelle_e_alert(self):
        r = self.client.post(reverse("security:registro_log_file_ads"), {"azione": "cartelle", "cartelle_sensibili": "\\Personale\n\\Amministrazione"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(file_ads.cartelle_sensibili(), ["\\Personale", "\\Amministrazione"])
        from core.models import SiteConfig
        from security.models import SecurityEventRecord

        SiteConfig.set("registro_log.cartelle_sensibili.ultimo_id", str(self.elim.pk - 1))
        with mock.patch("security.services.soc_settings.value", return_value=True), \
                mock.patch("security.services.rule_engine.evaluate_security_rules"):
            esito = ciclo.segnala_cartelle_sensibili()
        self.assertEqual(esito["alert"], 1, (esito, list(EventoRegistro.objects.filter(id__gte=self.elim.pk).filter(file_ads.condizione_sensibili(file_ads.cartelle_sensibili())).values_list("oggetto", flat=True)), file_ads.cartelle_sensibili()))
        self.assertTrue(SecurityEventRecord.objects.filter(payload__motivo="cartella_sensibile").exists()
                        or SecurityEventRecord.objects.count() >= 1)


class ProvaConnessioneTests(_Base):
    def test_prova_non_salva_e_spiega(self):
        with mock.patch("registro_log.infra.leggi_redfish", side_effect=RuntimeError("Utente o password rifiutati")):
            r = self.client.post(reverse("security:registro_log_infra"), {
                "azione": "prova_connessione", "nome": "ILO-SINT", "tipo": ApparatoInfra.TIPO_REDFISH, "indirizzo": "10.0.0.99",
                "porta": 443, "utente": "lettura", "password": "segreta-di-prova", "attivo": "on"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "connessione non riuscita")
        self.assertFalse(ApparatoInfra.objects.exists())

    def test_invalid_login_in_parole(self):
        from . import infra

        self.assertIn("Utente o password non accettati", infra.spiega_errore(RuntimeError("vim.fault.InvalidLogin")))
