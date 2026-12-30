"""Assistenza remota: rete, permessi, token, presa in carico, segreti, avvisi, pulizia. Solo dati sintetici."""
from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import time
import urllib.error
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.legacy_models import Ruolo, UtenteLegacy
from core.models import AuditLog, Notifica, Profile, UserOnboarding, UserPermissionGrant

from . import avvisi, rete, segreti, servizio, tasks
from .acl_bootstrap import bootstrap_assistenza_remota_acl
from .models import RichiestaAssistenza
from .permessi import PERM_GESTIONE

User = get_user_model()
Stato = RichiestaAssistenza.Stato

PC, PC2, CONNETTORE, SERVER = "10.20.0.15", "10.20.0.16", "10.20.0.9", "10.20.0.7"
CODICE = "Abcd2345Efgh"
FILE = "cn-" + "a1" * 16 + ".msrcincident"
WEBHOOK = "https://flusso.example.test/invoke?sig=SEGRETO-WEBHOOK"

IMPOSTAZIONI = dict(
    ASSISTENZA_REMOTA_ATTIVA=True, ASSISTENZA_REMOTA_RETI=["10.20.0.0/24", "10.99.0.0/24"],
    ASSISTENZA_REMOTA_PROXY_IPS=[CONNETTORE, SERVER], ASSISTENZA_REMOTA_SHARE="",
    ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL="", TRUSTED_PROXY_IPS=set(), TWOFA_EXTERNAL_PROXY_IPS=set(),
    DOCUMENT_ENCRYPTION_KEY=Fernet.generate_key().decode(), SITE_URL="https://hub.example.test",
    LEGACY_AUTH_ENABLED=True, ACL_STRICT_CANONICAL=True, ALLOWED_HOSTS=["*"],
)


@override_settings(**IMPOSTAZIONI)
class Base(TestCase):
    _n = 0

    def setUp(self):
        cache.clear()
        self.ruolo = Ruolo.objects.create(nome="utente prova")
        bootstrap_assistenza_remota_acl(force=True)
        # I log di tutto il portale finiscono qui, per cercarci i segreti.
        self.log = io.StringIO()
        handler = logging.StreamHandler(self.log)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)

    def persona(self, nome="Persona Prova", *, tecnico=False, superuser=False):
        Base._n += 1
        email = f"ar{Base._n}@example.test"
        legacy = UtenteLegacy.objects.create(nome=nome, email=email, password="!", attivo=True, ruolo="utente",
                                              ruolo_id=self.ruolo.id)
        user = User.objects.create_user(username=email, password="x", is_superuser=superuser)
        Profile.objects.create(user=user, legacy_user_id=legacy.id)
        UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True})
        if tecnico:
            UserPermissionGrant.objects.create(legacy_user_id=legacy.id, permission_id=PERM_GESTIONE, enabled=True)
        return user, legacy

    def browser(self, user=None, ip=PC, **extra):
        c = Client(REMOTE_ADDR=ip, **extra)
        if user is not None:
            c.force_login(user)
        return c

    def richiedi(self, c):
        return c.post(reverse("assistenza_remota:richiedi"))

    def token_di(self, risposta) -> str:
        return risposta.json()["apri"].split(":", 1)[1]

    def script(self, token, *, ip=PC, secure=True, **altro):
        dati = {"token": token, "codice": CODICE, "nome_pc": "PC-PROVA", "nome_file": FILE,
                "utente": "ESEMPIO\\m.prova", **altro}
        with self.captureOnCommitCallbacks(execute=True):
            return Client(REMOTE_ADDR=ip).post(reverse("assistenza_remota:client_pronta"), dati, secure=secure)

    def script_tecnico(self, token, ip=PC2):
        return Client(REMOTE_ADDR=ip).post(reverse("assistenza_remota:client_tecnico"), {"token": token}, secure=True)

    def pronta(self, user=None, **altro) -> RichiestaAssistenza:
        r = self.script(self.token_di(self.richiedi(self.browser(user))), **altro)
        self.assertEqual(r.status_code, 200, r.content)
        return RichiestaAssistenza.objects.latest("pk")

    def collegati(self, c, richiesta):
        return c.post(reverse("assistenza_remota:collegati", args=[richiesta.pk]))


class ReteTests(SimpleTestCase):
    def ammessa(self, ip, **meta):
        return rete.rete_ammessa(RequestFactory().get("/", REMOTE_ADDR=ip, **meta))

    @override_settings(**IMPOSTAZIONI)
    def test_lan_e_vpn_si_connettore_server_e_loopback_no(self):
        self.assertTrue(self.ammessa(PC))
        self.assertTrue(self.ammessa("10.99.0.4"))
        for ip in (CONNETTORE, SERVER, "127.0.0.1", "::1", "203.0.113.5", ""):
            self.assertFalse(self.ammessa(ip), ip)

    def test_elenco_vuoto_o_sbagliato_resta_chiuso(self):
        for nome in ("ASSISTENZA_REMOTA_RETI", "ASSISTENZA_REMOTA_PROXY_IPS"):
            for valore in ([], ["10.20.0.0/99"]):
                with override_settings(**{**IMPOSTAZIONI, nome: valore}), self.subTest(nome=nome, valore=valore):
                    self.assertFalse(self.ammessa(PC))

    @override_settings(**{**IMPOSTAZIONI, "TRUSTED_PROXY_IPS": {"127.0.0.1"}})
    def test_dietro_iis_conta_ip_vero_e_non_si_falsifica(self):
        self.assertTrue(self.ammessa("127.0.0.1", HTTP_X_FORWARDED_FOR=PC))
        self.assertFalse(self.ammessa("127.0.0.1", HTTP_X_FORWARDED_FOR=CONNETTORE))
        # Da internet qualcuno scrive un IP interno: l'ultimo passaggio resta il connettore.
        self.assertFalse(self.ammessa("127.0.0.1", HTTP_X_FORWARDED_FOR=f"{PC}, {CONNETTORE}"))
        self.assertFalse(self.ammessa("127.0.0.1"))

    @override_settings(**IMPOSTAZIONI)
    def test_segni_di_app_proxy_rifiutati_anche_da_un_ip_non_elencato(self):
        self.assertFalse(self.ammessa(PC, HTTP_X_MS_PROXY="AzureAD-Application-Proxy"))
        self.assertFalse(self.ammessa(PC, HTTP_HOST="hub-esempio.msappproxy.net"))


class SenzaLoginTests(Base):
    def test_da_lan_si_da_app_proxy_no(self):
        self.assertEqual(self.richiedi(self.browser()).status_code, 200)
        self.assertEqual(RichiestaAssistenza.objects.count(), 1)
        for c in (self.browser(ip=CONNETTORE), self.browser(ip="203.0.113.5")):
            self.assertEqual(self.richiedi(c).status_code, 404)
            self.assertEqual(c.get(reverse("assistenza_remota:stato")).status_code, 404)
        self.assertEqual(RichiestaAssistenza.objects.count(), 1)

    def test_pulsante_nel_login_solo_in_rete_e_se_attivo(self):
        self.assertContains(self.browser().get(reverse("login")), "data-assistenza-richiedi")
        self.assertNotContains(self.browser(ip=CONNETTORE).get(reverse("login")), "assistenza")
        with override_settings(ASSISTENZA_REMOTA_ATTIVA=False):
            self.assertNotContains(self.browser().get(reverse("login")), "data-assistenza-richiedi")
            self.assertEqual(self.richiedi(self.browser()).status_code, 404)

    def test_csrf_obbligatorio(self):
        c = Client(REMOTE_ADDR=PC, enforce_csrf_checks=True)
        r = c.post(reverse("assistenza_remota:richiedi"), headers={"accept": "application/json"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(RichiestaAssistenza.objects.exists())

    def test_limite_per_ip_e_globale(self):
        for _ in range(5):
            self.assertEqual(self.richiedi(self.browser()).status_code, 200)
        self.assertEqual(self.richiedi(self.browser()).status_code, 429)
        self.assertEqual(self.richiedi(self.browser(ip=PC2)).status_code, 200)
        with patch("assistenza_remota.limiti.ANONIME_TOTALI", (6, timedelta(hours=1))):
            self.assertEqual(self.richiedi(self.browser(ip="10.20.0.77")).status_code, 429)

    def test_stato_solo_alla_sessione_che_ha_chiesto_e_senza_nomi(self):
        c = self.browser()
        self.script(self.token_di(self.richiedi(c)))
        richiesta = RichiestaAssistenza.objects.get()
        tecnico, _ = self.persona("Tecnico Segretissimo", tecnico=True)
        self.collegati(self.browser(tecnico), richiesta)
        risposta = c.get(reverse("assistenza_remota:stato"))
        self.assertEqual(risposta.json()["stato"], Stato.PRESA_IN_CARICO)
        for dato in ("Segretissimo", "PC-PROVA", "m.prova", FILE):
            self.assertNotIn(dato, risposta.content.decode())
        self.assertEqual(self.browser().get(reverse("assistenza_remota:stato")).json()["stato"], "")

    def test_non_verificata_ben_visibile_ai_tecnici(self):
        tecnico, legacy = self.persona(tecnico=True)
        self.pronta()
        self.assertContains(self.browser(tecnico).get(reverse("assistenza_remota:lista")),
                            "non verificato (senza login)")
        self.assertIn("non verificato (senza login)", Notifica.objects.get(legacy_user_id=legacy.id).messaggio)


class PulsanteTests(Base):
    def test_doppio_clic_una_richiesta_e_un_solo_token(self):
        user, _ = self.persona()
        c = self.browser(user)
        prima, seconda = self.richiedi(c).json(), self.richiedi(c).json()
        self.assertIn("apri", prima)
        self.assertNotIn("apri", seconda)
        self.assertEqual(seconda["stato"], Stato.IN_ATTESA_CLIENT)
        self.assertEqual(RichiestaAssistenza.objects.count(), 1)

    def test_doppio_clic_simultaneo_deciso_dal_database(self):
        """Il secondo clic non vede ancora la richiesta del primo: lo ferma il vincolo di unicità."""
        user, _ = self.persona()
        c = self.browser(user)
        self.richiedi(c)
        with patch("assistenza_remota.servizio.richiesta_corrente", return_value=None):
            seconda = self.richiedi(c).json()
        self.assertNotIn("apri", seconda)
        self.assertEqual(RichiestaAssistenza.objects.count(), 1)

    def test_richiesta_senza_login_seguita_anche_dopo_il_login(self):
        c = self.browser()
        self.richiedi(c)
        user, _ = self.persona()
        c.force_login(user)
        self.assertNotIn("apri", self.richiedi(c).json())
        self.assertEqual(RichiestaAssistenza.objects.count(), 1)

    def test_fuori_rete_da_collegato_spiega_cosa_fare(self):
        user, _ = self.persona()
        risposta = self.richiedi(self.browser(user, ip=CONNETTORE))
        self.assertEqual(risposta.status_code, 403)
        self.assertIn("VPN", risposta.json()["errore"])

    def test_dopo_60_secondi_senza_script_lo_dice(self):
        user, _ = self.persona()
        c = self.browser(user)
        self.richiedi(c)
        self.assertFalse(c.get(reverse("assistenza_remota:stato")).json()["in_ritardo"])
        RichiestaAssistenza.objects.update(creata_il=timezone.now() - timedelta(seconds=61))
        dati = c.get(reverse("assistenza_remota:stato")).json()
        self.assertTrue(dati["in_ritardo"])
        self.assertIn("Riprova", dati["testo"])

    def test_annulla_e_riprova_da_un_token_nuovo_e_spegne_il_vecchio(self):
        user, _ = self.persona()
        c = self.browser(user)
        vecchio = self.token_di(self.richiedi(c))
        self.assertEqual(c.post(reverse("assistenza_remota:annulla")).json()["stato"], Stato.ANNULLATA)
        nuovo = self.token_di(self.richiedi(c))
        self.assertEqual(self.script(vecchio).status_code, 403)
        self.assertEqual(self.script(nuovo).status_code, 200)

    @override_settings(DOCUMENT_ENCRYPTION_KEY="")
    def test_senza_chiave_di_cifratura_si_rifiuta(self):
        self.assertEqual(self.richiedi(self.browser()).status_code, 503)
        self.assertFalse(RichiestaAssistenza.objects.exists())
        with self.assertRaises(segreti.CifraturaNonDisponibile):
            segreti.cifra_codice(CODICE)

    def test_pulsante_nelle_pagine_con_login(self):
        user, _ = self.persona(superuser=True)
        self.assertContains(self.browser(user).get(reverse("guide_indice")), "data-assistenza-richiedi")


class ScriptTests(Base):
    def test_token_errato_usato_scaduto_stessa_risposta(self):
        token = self.token_di(self.richiedi(self.browser()))
        self.assertEqual(self.script(token).status_code, 200)
        scaduto = self.token_di(self.richiedi(self.browser(ip=PC2)))
        RichiestaAssistenza.objects.filter(stato=Stato.IN_ATTESA_CLIENT).update(
            token_client_scade_il=timezone.now() - timedelta(seconds=1))
        risposte = [self.script(token), self.script("x" * 43), self.script(scaduto, nome_pc="PC-ALTRO"),
                    self.script(""), self.script("x" * 43, nome_file="..\\altro.msrcincident")]
        self.assertEqual({r.status_code for r in risposte}, {403})
        self.assertEqual(len({r.content for r in risposte}), 1)

    def test_token_del_tecnico_errato_usato_scaduto_stessa_risposta(self):
        tecnico, _ = self.persona(tecnico=True)
        richiesta = self.pronta()
        token = self.token_di(self.collegati(self.browser(tecnico), richiesta))
        self.assertEqual(self.script_tecnico(token).json(), {"ok": True, "nome_file": FILE, "codice": CODICE})
        altra = self.pronta(self.persona()[0], nome_pc="PC-DUE", nome_file=FILE.replace("a1", "b2", 1))
        scaduto = self.token_di(self.collegati(self.browser(tecnico), altra))
        RichiestaAssistenza.objects.filter(pk=altra.pk).update(
            token_tecnico_scade_il=timezone.now() - timedelta(seconds=1))
        risposte = [self.script_tecnico(t) for t in (token, "x" * 43, scaduto, "")]
        self.assertEqual({r.status_code for r in risposte}, {403})
        self.assertEqual(len({r.content for r in risposte}), 1)
        self.assertEqual(risposte[0].content, self.script("x" * 43).content)

    def test_dati_fuori_formato_rifiutati(self):
        token = self.token_di(self.richiedi(self.browser()))
        for campo, valore in (
            ("nome_file", "..\\..\\x.msrcincident"), ("nome_file", "C:/x.msrcincident"), ("nome_file", FILE + "\n"),
            ("nome_file", "documento.docx"), ("codice", "corto"), ("codice", CODICE + "\n"),
            ("nome_pc", "PC [clic](https://x)"), ("utente", "<b>x</b>"),
        ):
            with self.subTest(campo=campo, valore=valore):
                self.assertEqual(self.script(token, **{campo: valore}).status_code, 403)
        self.assertEqual(RichiestaAssistenza.objects.get().stato, Stato.IN_ATTESA_CLIENT)

    def test_solo_post_e_in_rete(self):
        token = self.token_di(self.richiedi(self.browser()))
        url = reverse("assistenza_remota:client_pronta")
        self.assertEqual(Client(REMOTE_ADDR=PC).get(url, secure=True).status_code, 405)
        self.assertEqual(self.script(token, ip=CONNETTORE).status_code, 403)
        self.assertIn("rete non ammessa", self.log.getvalue())
        self.assertEqual(self.script(token).status_code, 200)

    def test_dietro_iis_django_vede_http(self):
        """In produzione Waitress riceve HTTP da IIS: gli script devono passare lo stesso."""
        token = self.token_di(self.richiedi(self.browser()))
        self.assertEqual(self.script(token, secure=False).status_code, 200)

    def test_il_motivo_del_rifiuto_va_nel_log_senza_valori(self):
        token = self.token_di(self.richiedi(self.browser()))
        self.script(token, nome_pc="PC SBAGLIATO!")
        self.assertIn("formato non valido: nome PC", self.log.getvalue())
        for valore in ("SBAGLIATO", token, CODICE):
            self.assertNotIn(valore, self.log.getvalue())

    def test_limite_di_frequenza_e_cache_giu(self):
        with patch("assistenza_remota.limiti.CLIENT_PER_IP", (3, 600)):
            esiti = [self.script("x" * 43).status_code for _ in range(4)]
        self.assertEqual(esiti, [403, 403, 403, 429])
        with patch("assistenza_remota.limiti.cache.add", side_effect=RuntimeError):
            self.assertEqual(self.script("x" * 43, ip=PC2).status_code, 429)

    def test_una_richiesta_aperta_per_pc(self):
        self.pronta()
        token = self.token_di(self.richiedi(self.browser(ip=PC2)))
        self.assertEqual(self.script(token, nome_pc="pc-prova").status_code, 409)
        self.assertEqual(RichiestaAssistenza.objects.latest("pk").motivo, servizio.DOPPIA)
        self.assertEqual(RichiestaAssistenza.objects.filter(stato=Stato.PRONTA).count(), 1)

    def test_chi_ha_fatto_login_non_e_bloccato_da_una_richiesta_anonima(self):
        anonima = self.pronta()
        nuova = self.pronta(self.persona()[0])
        anonima.refresh_from_db()
        self.assertEqual((anonima.stato, nuova.stato), (Stato.ANNULLATA, Stato.PRONTA))
        self.assertEqual(anonima.codice_cifrato, "")


class TecniciTests(Base):
    def test_solo_permesso_nominativo(self):
        richiesta = self.pronta()
        normale, _ = self.persona()
        superuser, _ = self.persona(superuser=True)
        for user in (normale, superuser):
            c = self.browser(user)
            for nome, args, metodo in (("lista", [], "get"), ("tabella", [], "get"),
                                       ("collegati", [richiesta.pk], "post"), ("chiudi", [richiesta.pk], "post")):
                with self.subTest(user=user.pk, nome=nome):
                    r = getattr(c, metodo)(reverse(f"assistenza_remota:{nome}", args=args))
                    self.assertEqual(r.status_code, 403)
        self.assertIn(self.browser().get(reverse("assistenza_remota:lista")).status_code, (302, 401))
        richiesta.refresh_from_db()
        self.assertEqual(richiesta.stato, Stato.PRONTA)

    def test_admin_del_portale_non_eredita(self):
        user, legacy = self.persona()
        UtenteLegacy.objects.filter(pk=legacy.pk).update(ruolo="admin")
        self.assertEqual(self.browser(user).get(reverse("assistenza_remota:lista")).status_code, 403)

    def test_due_tecnici_ne_passa_uno_e_il_secondo_vede_chi(self):
        richiesta = self.pronta()
        uno, _ = self.persona("Tecnico Uno", tecnico=True)
        due, _ = self.persona("Tecnico Due", tecnico=True)
        self.assertEqual(self.collegati(self.browser(uno), richiesta).status_code, 200)
        r = self.collegati(self.browser(due), richiesta)
        self.assertEqual(r.status_code, 409)
        self.assertIn("Tecnico Uno", r.json()["errore"])

    def test_presa_simultanea_decide_la_condizione_sullo_stato(self):
        """Il secondo ha letto «pronta» prima che il primo scrivesse: l'UPDATE condizionato lo ferma comunque."""
        richiesta = self.pronta()
        uno, _ = self.persona("Tecnico Uno", tecnico=True)
        due, _ = self.persona("Tecnico Due", tecnico=True)
        originale, fatto = servizio._nome, []

        def nel_mezzo(user):
            if user == due and not fatto:
                fatto.append(1)
                servizio.prendi_in_carico(richiesta.pk, uno)
            return originale(user)

        with patch("assistenza_remota.servizio._nome", side_effect=nel_mezzo):
            with self.assertRaisesMessage(servizio.NonDisponibile, "Tecnico Uno"):
                servizio.prendi_in_carico(richiesta.pk, due)

    def test_riprova_con_token_nuovo_finche_il_codice_c_e(self):
        richiesta = self.pronta()
        c = self.browser(self.persona(tecnico=True)[0])
        primo = self.token_di(self.collegati(c, richiesta))
        secondo = self.token_di(self.collegati(c, richiesta))
        self.assertEqual(self.script_tecnico(primo).status_code, 403)
        self.assertEqual(self.script_tecnico(secondo).status_code, 200)
        self.assertEqual(self.collegati(c, richiesta).status_code, 409)

    def test_chiude_solo_chi_l_ha_presa(self):
        richiesta = self.pronta()
        uno, due = self.persona(tecnico=True)[0], self.persona(tecnico=True)[0]
        self.collegati(self.browser(uno), richiesta)
        url = reverse("assistenza_remota:chiudi", args=[richiesta.pk])
        self.assertEqual(self.browser(due).post(url).status_code, 409)
        self.assertEqual(self.browser(uno).post(url).status_code, 200)
        richiesta.refresh_from_db()
        self.assertEqual((richiesta.stato, richiesta.chiave_pc), (Stato.CHIUSA, None))


class SegretiTests(Base):
    @override_settings(ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL=WEBHOOK)
    def test_codice_token_e_webhook_da_nessuna_parte(self):
        tecnico, _ = self.persona(tecnico=True)
        c = self.browser(self.persona()[0])
        tc = self.browser(tecnico)
        token = self.token_di(self.richiedi(c))
        with patch("django_q.tasks.async_task") as coda:
            self.script(token)
        richiesta = RichiestaAssistenza.objects.get()
        self.assertNotIn(CODICE, richiesta.codice_cifrato)
        self.assertEqual(segreti.decifra_codice(richiesta.codice_cifrato), CODICE)
        with patch("assistenza_remota.avvisi._spedisci", side_effect=urllib.error.URLError(WEBHOOK)):
            avvisi.invia_teams(richiesta.pk)
        token2 = self.token_di(self.collegati(tc, richiesta))
        pagine = tc.get(reverse("assistenza_remota:lista")).content + c.get(reverse("assistenza_remota:stato")).content
        self.script_tecnico(token2)
        self.script(token)
        with patch("assistenza_remota.servizio.completa_invito", side_effect=RuntimeError(CODICE + token)):
            self.assertEqual(self.script(token).status_code, 500)
        richiesta.refresh_from_db()
        self.assertEqual((richiesta.codice_cifrato, richiesta.token_client_hash, richiesta.token_tecnico_hash),
                         ("", "", ""))
        ovunque = "\n".join([
            self.log.getvalue(), pagine.decode(), json.dumps(avvisi.scheda_teams(richiesta)), repr(coda.call_args),
            json.dumps(list(AuditLog.objects.values_list("dettaglio", flat=True)), default=str),
            *Notifica.objects.values_list("messaggio", flat=True), *Notifica.objects.values_list("url_azione", flat=True),
        ])
        for segreto in (CODICE, token, token2, "SEGRETO-WEBHOOK", FILE):
            self.assertNotIn(segreto, ovunque)
        self.assertEqual(mail.outbox, [])

    def test_audit_chi_da_dove_e_chi_si_e_collegato(self):
        richiesta = self.pronta(self.persona("Mario Prova")[0])
        self.script_tecnico(self.token_di(self.collegati(
            self.browser(self.persona("Tecnico Uno", tecnico=True)[0]), richiesta)))
        voci = {v.azione: v.dettaglio for v in AuditLog.objects.filter(modulo="assistenza_remota")}
        self.assertEqual(set(voci), {"assistenza_richiesta", "assistenza_pronta", "assistenza_presa_in_carico",
                                     "assistenza_collegamento"})
        self.assertEqual(voci["assistenza_collegamento"]["operatore"], "Tecnico Uno")
        self.assertEqual(voci["assistenza_collegamento"]["richiedente"], "Mario Prova")
        self.assertEqual(voci["assistenza_collegamento"]["pc"], "PC-PROVA")


class AvvisiTests(Base):
    @override_settings(ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL=WEBHOOK)
    def test_niente_avvisi_senza_invito_pronto(self):
        _, legacy = self.persona(tecnico=True)
        _, normale = self.persona()
        with patch("django_q.tasks.async_task") as coda:
            with self.captureOnCommitCallbacks(execute=True):
                token = self.token_di(self.richiedi(self.browser()))
            self.script(token, codice="corto")
            self.assertFalse(Notifica.objects.exists())
            coda.assert_not_called()
            self.script(token)
        self.assertEqual(list(Notifica.objects.values_list("legacy_user_id", flat=True)), [legacy.id])
        self.assertEqual(coda.call_args.args[0], "assistenza_remota.avvisi.invia_teams")

    @override_settings(ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL=WEBHOOK)
    def test_teams_giu_richiesta_valida_notifica_arrivata_e_nuovo_tentativo(self):
        from django_q.models import Schedule

        self.persona(tecnico=True)
        with patch("django_q.tasks.async_task", side_effect=RuntimeError("coda ferma")):
            richiesta = self.pronta()
        self.assertEqual(richiesta.stato, Stato.PRONTA)
        self.assertEqual(Notifica.objects.count(), 1)
        with patch("assistenza_remota.avvisi._spedisci", side_effect=TimeoutError):
            self.assertEqual(avvisi.invia_teams(richiesta.pk), "da ritentare")
            self.assertEqual(avvisi.invia_teams(richiesta.pk, len(avvisi.ATTESE)), "non inviata")
        self.assertEqual(Schedule.objects.filter(func="assistenza_remota.avvisi.invia_teams").count(), 1)
        with patch("assistenza_remota.avvisi._spedisci", return_value=202) as spedisci:
            self.assertEqual(avvisi.invia_teams(richiesta.pk, 1), "inviata")
            self.assertEqual(avvisi.invia_teams(richiesta.pk, 2), "non serve più")
        self.assertEqual(spedisci.call_count, 1)

    def test_webhook_solo_https(self):
        with override_settings(ASSISTENZA_REMOTA_TEAMS_WEBHOOK_URL="http://flusso.example.test/x"):
            self.assertEqual(avvisi._webhook(), "")

    def test_scheda_teams_porta_alla_pagina_dell_hub(self):
        richiesta = self.pronta(self.persona("Mario Prova")[0])
        contenuto = avvisi.scheda_teams(richiesta)["attachments"][0]["content"]
        self.assertEqual(contenuto["actions"][0]["url"],
                         f"https://hub.example.test/assistenza-remota/?richiesta={richiesta.pk}")
        self.assertIn("Mario Prova", json.dumps(contenuto))


class PuliziaTests(Base):
    def test_scadute_codici_e_file(self):
        with tempfile.TemporaryDirectory() as cartella, override_settings(ASSISTENZA_REMOTA_SHARE=cartella):
            base = Path(cartella)
            nomi = {k: "cn-" + k * 32 + ".msrcincident" for k in "1234"}
            for nome in (*nomi.values(), "documento.msrcincident", "altro.txt"):
                (base / nome).write_text("x")
            vecchio = time.time() - 3 * 3600
            for nome in (nomi["3"], "documento.msrcincident", "altro.txt"):
                os.utime(base / nome, (vecchio, vecchio))
            scaduta = self.pronta(nome_file=nomi["1"])
            RichiestaAssistenza.objects.filter(pk=scaduta.pk).update(scade_il=timezone.now() - timedelta(minutes=1))
            viva = self.pronta(self.persona()[0], nome_pc="PC-VIVO", nome_file=nomi["2"])
            esito = tasks.run_pulizia()
            self.assertEqual(esito, {"scadute": 1, "file_eliminati": 1, "orfani_eliminati": 1, "errori": 0})
            # Resta la richiesta viva, il file recente senza richiesta e tutto ciò che non è nostro.
            self.assertEqual({p.name for p in base.iterdir()},
                             {nomi["2"], nomi["4"], "documento.msrcincident", "altro.txt"})
        scaduta.refresh_from_db()
        viva.refresh_from_db()
        self.assertEqual((scaduta.stato, scaduta.codice_cifrato, scaduta.chiave_pc), (Stato.SCADUTA, "", None))
        self.assertEqual(viva.stato, Stato.PRONTA)

    def test_presa_in_carico_dopo_un_ora_perde_il_codice_ma_resta(self):
        richiesta = self.pronta()
        self.collegati(self.browser(self.persona(tecnico=True)[0]), richiesta)
        RichiestaAssistenza.objects.update(scade_il=timezone.now() - timedelta(minutes=1))
        tasks.run_pulizia()
        richiesta.refresh_from_db()
        self.assertEqual((richiesta.stato, richiesta.codice_cifrato), (Stato.PRESA_IN_CARICO, ""))
        RichiestaAssistenza.objects.update(presa_in_carico_il=timezone.now() - timedelta(hours=9))
        tasks.run_pulizia()
        richiesta.refresh_from_db()
        self.assertEqual(richiesta.stato, Stato.SCADUTA)

    @override_settings(ASSISTENZA_REMOTA_SHARE=r"Z:\non\esiste")
    def test_share_non_raggiungibile_non_ferma_le_scadenze(self):
        self.pronta()
        RichiestaAssistenza.objects.update(scade_il=timezone.now() - timedelta(minutes=1))
        esito = tasks.run_pulizia()
        self.assertEqual((esito["scadute"], esito["errori"]), (1, 1))
        self.assertEqual(RichiestaAssistenza.objects.get().codice_cifrato, "")
