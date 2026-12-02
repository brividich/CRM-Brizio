"""Test di conformità del Registro accessi (PROGETTO.md §7, R4, R6, R8, R9, R10).

Solo dati sintetici: account, host e indirizzi inventati.
"""
from __future__ import annotations

import gzip
import json
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import archivio, regole
from .models import (
    AccountAD,
    AmministratoreSistema,
    ConsultazioneDaArchiviare,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    RegolaSilenzio,
    RiepilogoMese,
    SigilloGiorno,
)
from .tests import evento_xml

CHIAVE = "chiave-di-prova-solo-per-i-test"


class _Base(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-conf-"))
        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.tmp / "archivio")
        imp.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scrivi_giorno(self, giorno: date, righe=None):
        s = archivio.Scrittore()
        ora = timezone.make_aware(datetime.combine(giorno, time(10, 0)))
        for i, dati in enumerate(righe or [{"id": 4624, "i": 0}]):
            s.scrivi(1, dati, ora + timedelta(seconds=i))
        s.chiudi()

    def utente(self, nome, **kw):
        from core.models import UserOnboarding

        u = get_user_model().objects.create_user(nome, password="pass-di-prova-123", **kw)
        UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
        return u


# ── R4: sigillo HMAC ────────────────────────────────────────────────────────


class SigilloHmacTests(_Base):
    @override_settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE)
    def test_con_chiave_sigillo_v2_verificabile(self):
        g = date(2026, 10, 1)
        self.scrivi_giorno(g)
        s = archivio.sigilla(g)
        self.assertEqual(s.versione, "v2")
        ok, testo = archivio.verifica_sigillo(s)
        self.assertTrue(ok, testo)
        # Senza la chiave nessuno rifà lo stesso sigillo: lo SHA-256 semplice non coincide.
        self.assertNotEqual(s.hash_sigillo, archivio.hash_sigillo(g, s.righe, s.hash_ultima_riga, s.sha256_file,
                                                                  s.hash_precedente, "v1"))
        self.assertIn('"versione": "v2"', archivio.meta_sigillo(s).decode())

    def test_v1_resta_verificabile_dopo_la_chiave(self):
        g = date(2026, 10, 2)
        self.scrivi_giorno(g)
        s = archivio.sigilla(g)
        self.assertEqual(s.versione, "v1")
        with self.settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE):
            ok, testo = archivio.verifica_sigillo(s)
            self.assertTrue(ok, testo)
            g2 = g + timedelta(days=1)
            self.scrivi_giorno(g2)
            s2 = archivio.sigilla(g2)
            self.assertEqual((s2.versione, s2.hash_precedente), ("v2", s.hash_sigillo))

    def test_v2_senza_chiave_o_con_chiave_diversa_non_torna(self):
        g = date(2026, 10, 3)
        self.scrivi_giorno(g)
        with self.settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE):
            s = archivio.sigilla(g)
        ok, testo = archivio.verifica_sigillo(s)
        self.assertFalse(ok)
        self.assertIn("non è configurata", testo)
        with self.settings(REGISTRO_LOG_CHIAVE_SIGILLO="un'altra-chiave"):
            ok, _testo = archivio.verifica_sigillo(s)
        self.assertFalse(ok)

    @override_settings(REGISTRO_LOG_CHIAVE_SIGILLO=CHIAVE)
    def test_sigillo_riscritto_senza_chiave_scoperto(self):
        g = date(2026, 10, 4)
        self.scrivi_giorno(g)
        s = archivio.sigilla(g)
        # Chi ha accesso al database cambia le righe e ricalcola «a mano» lo SHA-256: non basta.
        falso = archivio.hash_sigillo(g, 99, s.hash_ultima_riga, s.sha256_file, s.hash_precedente, "v1")
        SigilloGiorno.objects.filter(pk=s.pk).update(righe=99, hash_sigillo=falso)
        s.refresh_from_db()
        ok, testo = archivio.verifica_sigillo(s)
        self.assertFalse(ok)
        self.assertIn("modificato", testo)


# ── §7.5: copia su cartella senza sovrascrittura ─────────────────────────────


class CopiaCartellaTests(_Base):
    def test_rifiuta_file_diverso_e_accetta_file_uguale(self):
        g = date(2026, 10, 5)
        self.scrivi_giorno(g)
        s = archivio.sigilla(g)
        imp = Impostazioni.corrente()
        imp.copia_cartella = str(self.tmp / "copia")
        imp.save()
        dest = self.tmp / "copia" / "2026" / "10" / Path(s.file).name
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"contenuto diverso")
        esito = archivio.copia_mancanti()
        self.assertEqual((esito["copiati"], esito["errori"]), (0, 1))
        s.refresh_from_db()
        self.assertIsNone(s.copia_il)
        self.assertIn("contenuto diverso", s.copia_esito)
        self.assertEqual(dest.read_bytes(), b"contenuto diverso")  # non sovrascritto
        # Stesso contenuto (giro precedente interrotto): va bene.
        dest.write_bytes((archivio.cartella() / s.file).read_bytes())
        esito = archivio.copia_mancanti()
        self.assertEqual(esito["copiati"], 1)
        self.assertTrue((dest.parent / f"registro-{g:%Y-%m-%d}.sigillo.json").exists())


# ── R8: categorie critiche non silenziabili ──────────────────────────────────


class SilenziCriticiTests(_Base):
    def test_rifiuto_lato_server(self):
        from . import silenzi

        for cat in ("registro_cancellato", "registro_svuotato", "audit_modificato", "gruppo_privilegiato"):
            with self.assertRaises(silenzi.NonSilenziabile):
                silenzi.crea(categoria=cat, account="", host="", testo="", motivo="prova", giorni="", utente="t")
        with self.assertRaises(silenzi.NonSilenziabile):  # senza account
            silenzi.crea(categoria="account_creato", account="", host="", testo="", motivo="prova", giorni="", utente="t")
        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it")
        with self.assertRaises(silenzi.NonSilenziabile):  # amministratore di sistema
            silenzi.crea(categoria="account_eliminato", account="ESEMPIO\\admin.it", host="", testo="", motivo="prova",
                         giorni="", utente="t")
        r = silenzi.crea(categoria="account_creato", account="svc-prova", host="", testo="", motivo="prova", giorni="",
                         utente="t")
        self.assertTrue(r.pk)

    def test_vista_rifiuta_con_messaggio(self):
        admin = self.utente("admin.sil", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        r = self.client.post(reverse("security:registro_log_silenzia"), {
            "categoria": "registro_cancellato", "motivo": "troppi messaggi", "torna": "/soc/registro-log/eventi/"},
            follow=True)
        self.assertFalse(RegolaSilenzio.objects.exists())
        self.assertContains(r, "non si può silenziare")
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_silenzio_rifiutato").exists())

    def test_regola_vecchia_su_categoria_critica_non_ha_effetto(self):
        from . import silenzi

        ora = timezone.now()
        RegolaSilenzio.objects.create(categoria="audit_modificato", motivo="vecchia")
        RegolaSilenzio.objects.create(categoria="account_creato", account="svc-prova", motivo="ok")
        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it")
        critico = EventoRegistro.objects.create(quando=ora, categoria="audit_modificato", account="mrossi")
        normale = EventoRegistro.objects.create(quando=ora, categoria="account_creato", account="svc-prova",
                                                account_target="utente.nuovo")
        su_ads = EventoRegistro.objects.create(quando=ora, categoria="account_creato", account="svc-prova",
                                               account_target="ESEMPIO\\admin.it")
        visibili = set(silenzi.escludi(EventoRegistro.objects.all()).values_list("pk", flat=True))
        self.assertEqual(visibili, {critico.pk, su_ads.pk})
        self.assertNotIn(normale.pk, visibili)
        regole_s = silenzi.regole_in_vigore()
        self.assertFalse(silenzi.silenziato(regole_s, categoria="audit_modificato", account="mrossi", host="",
                                            descrizione=""))
        self.assertFalse(silenzi.silenziato(regole_s, categoria="account_creato", account="svc-prova", host="",
                                            descrizione="", privilegiato=True))


# ── R9: consultazioni nell'archivio ──────────────────────────────────────────


class ConsultazioniTests(_Base):
    def setUp(self):
        super().setUp()
        self.admin = self.utente("admin.cons", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def test_registra_scrive_audit_e_coda(self):
        from core.models import AuditLog

        from . import consultazioni

        req = RequestFactory().get("/soc/registro-log/")
        req.user = self.admin
        consultazioni.registra(req, "registro_log_ricerca", {"q": "mrossi", "quando": date(2026, 10, 1)})
        self.assertTrue(AuditLog.objects.filter(azione="registro_log_ricerca", modulo="registro_log").exists())
        c = ConsultazioneDaArchiviare.objects.get()
        self.assertEqual((c.utente, c.azione, c.dettagli["quando"]), ("admin.cons", "registro_log_ricerca", "2026-10-01"))
        self.assertIsNone(c.archiviata_il)

    def test_viste_consultate_finiscono_in_coda(self):
        g = date(2026, 10, 6)
        self.scrivi_giorno(g)
        archivio.sigilla(g)
        ev = EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", account="mrossi", host="PC01")
        self.client.get(reverse("security:registro_log_evento", args=[ev.pk]))
        self.client.get(reverse("security:registro_log_archivio_scarica", args=[g.isoformat()]) + "?sigillo=1")
        self.client.get(reverse("security:registro_log_eventi"), {"account": "mrossi"})
        self.client.get(reverse("security:registro_log_verifica"))
        azioni = set(ConsultazioneDaArchiviare.objects.values_list("azione", flat=True))
        self.assertTrue({"registro_log_evento_aperto", "registro_log_sigillo_scaricato", "registro_log_ricerca",
                         "registro_log_verifica_vista"} <= azioni, azioni)

    def test_raccoglitore_scrive_nell_archivio_e_segna(self):
        from .raccoglitore import Raccoglitore

        c = ConsultazioneDaArchiviare.objects.create(utente="admin.cons", azione="registro_log_scarica",
                                                     dettagli={"giorno": "2026-10-06"})
        r = Raccoglitore()
        r.carica()
        self.assertEqual(r.accoda_consultazioni(), 1)
        self.assertEqual(r.accoda_consultazioni(), 0)  # già in coda: non si ripete
        r._fermo.set()
        r.ciclo_scrittore()
        c.refresh_from_db()
        self.assertIsNotNone(c.archiviata_il)
        riga = archivio.leggi_riga(c.archivio_giorno, c.archivio_riga, "consultazioni")
        self.assertEqual(riga["d"]["flusso"], "consultazioni")
        self.assertTrue(archivio.percorso(c.archivio_giorno, flusso="consultazioni").exists())
        self.assertEqual(riga["d"]["azione"], "registro_log_scarica")
        self.assertFalse(EventoRegistro.objects.exists())  # mai nel catalogo
        self.assertEqual(r._consultazioni_in_coda, set())


# ── R10 e §7.1: permessi ────────────────────────────────────────────────────


class PermessoConsultaTests(_Base):
    def test_azione_dichiarata_nel_modulo_soc(self):
        from core.permessi.registro import modulo

        from .permessi import AZIONE_CONSULTA, PERMESSO_CONSULTA

        soc = modulo("soc")
        self.assertIn(AZIONE_CONSULTA, soc.azioni)
        self.assertIn((AZIONE_CONSULTA, (PERMESSO_CONSULTA,)), soc.pagine_azioni)

    def test_lettore_soc_senza_azione_non_entra(self):
        u = self.utente("lettore.soc")
        self.client.force_login(u)
        with mock.patch("security.permissions.can_view_security_center", return_value=True), \
                mock.patch("core.permessi.sistema_ruoli_attivo", return_value=True), \
                mock.patch("core.permessi.puo_fare", return_value=False):
            for nome in ("registro_log", "registro_log_eventi", "registro_log_persona", "registro_log_verifica"):
                r = self.client.get(reverse(f"security:{nome}"))
                self.assertEqual(r.status_code, 403, nome)
            r = self.client.get(reverse("security:registro_log_eventi"), HTTP_ACCEPT="application/json")
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["reason"], "forbidden")

    def test_gate_con_azione_o_configurazione(self):
        from django.http import HttpResponse

        from . import permessi

        vista = permessi.consulta_required(lambda request: HttpResponse("ok"))
        u = self.utente("lettore.soc2")
        req = RequestFactory().get("/soc/registro-log/", HTTP_ACCEPT="application/json")
        req.user = u
        with mock.patch("registro_log.permessi.puo_configurare", return_value=False), \
                mock.patch("core.permessi.sistema_ruoli_attivo", return_value=True):
            with mock.patch("core.permessi.puo_fare", return_value=True) as pf:
                self.assertEqual(vista(req).status_code, 200)
                self.assertEqual(pf.call_args[0][1:], ("soc", "registro_accessi"))
            with mock.patch("core.permessi.puo_fare", return_value=False):
                self.assertEqual(vista(req).status_code, 403)
        with mock.patch("registro_log.permessi.puo_configurare", return_value=True):
            self.assertEqual(vista(req).status_code, 200)  # chi configura il SOC la ha implicitamente

    def test_nomina_solo_a_chi_configura(self):
        from django.core.files.base import ContentFile

        a = AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it")
        a.documento_nomina.save("nomina.pdf", ContentFile(b"%PDF-1.4 prova"), save=True)
        u = self.utente("lettore.nomina")
        self.client.force_login(u)
        with mock.patch("registro_log.permessi.puo_consultare", return_value=True), \
                mock.patch("security.permissions.can_view_security_center", return_value=True), \
                mock.patch("registro_log.views._puo_configurare", return_value=False):
            r = self.client.get(reverse("security:registro_log_ads_nomina", args=[a.pk]))
        self.assertEqual(r.status_code, 403)
        admin = self.utente("admin.nomina", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        r = self.client.get(reverse("security:registro_log_ads_nomina", args=[a.pk]))
        self.assertEqual(r.status_code, 200)
        a.documento_nomina.delete(save=False)


# ── R4: ricevuta settimanale ────────────────────────────────────────────────


class RicevutaTests(_Base):
    def setUp(self):
        super().setUp()
        AccountAD.objects.create(sam="admin.it", email="admin.it@esempio.it", gruppi_privilegiati=["Domain Admins"])

    def test_form_rifiuta_amministratori(self):
        from .forms import ImpostazioniForm

        dati = {"attivo": "on", "conservazione_mesi": 12, "syslog_indirizzo": "0.0.0.0", "syslog_porta": 514,
                "orario_inizio": "07:00", "orario_fine": "19:00"}
        f = ImpostazioniForm({**dati, "ricevuta_destinatari": "direzione@esempio.it, admin.it@esempio.it"},
                             instance=Impostazioni.corrente())
        self.assertFalse(f.is_valid())
        self.assertIn("amministratori di sistema", str(f.errors["ricevuta_destinatari"]))
        f = ImpostazioniForm({**dati, "ricevuta_destinatari": "non-un-indirizzo"}, instance=Impostazioni.corrente())
        self.assertFalse(f.is_valid())
        f = ImpostazioniForm({**dati, "ricevuta_destinatari": "Direzione@esempio.it; dpo@esempio.it"},
                             instance=Impostazioni.corrente())
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.cleaned_data["ricevuta_destinatari"], "direzione@esempio.it, dpo@esempio.it")

    def test_invio_settimanale(self):
        from . import ricevute

        oggi = date(2026, 10, 12)
        for i in range(3):
            g = oggi - timedelta(days=3 - i)
            self.scrivi_giorno(g)
            archivio.sigilla(g)
        imp = Impostazioni.corrente()
        # Un indirizzo di amministratore finito lì per altre vie viene scartato anche all'invio.
        Impostazioni.objects.filter(pk=imp.pk).update(ricevuta_destinatari="dpo@esempio.it, admin.it@esempio.it")
        esito = ricevute.invia(oggi)
        self.assertTrue(esito["inviata"])
        self.assertEqual(esito["scartati"], ["admin.it@esempio.it"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["dpo@esempio.it"])
        primo = SigilloGiorno.objects.order_by("giorno").first()
        self.assertIn(primo.hash_sigillo, mail.outbox[0].body)
        allegato = json.loads(mail.outbox[0].attachments[0][1])
        self.assertEqual(len(allegato["sigilli"]), 3)
        imp.refresh_from_db()
        self.assertEqual(imp.ricevuta_fino_al, oggi - timedelta(days=1))
        self.assertFalse(ricevute.invia(oggi)["inviata"])  # niente di nuovo
        self.assertEqual(len(mail.outbox), 1)

    def test_senza_destinatari_non_invia(self):
        from . import ricevute

        self.assertFalse(ricevute.invia(date(2026, 10, 12))["inviata"])
        self.assertEqual(mail.outbox, [])

    def test_schedule_registrata(self):
        from automazioni.schedules import SCHEDULES

        nomi = {s["name"]: s["func"] for s in SCHEDULES}
        self.assertEqual(nomi["registro_log_ricevuta"], "registro_log.tasks.run_ricevuta")
        self.assertEqual(nomi["registro_log_riepiloghi"], "registro_log.tasks.run_riepiloghi")


# ── R6: riepiloghi mensili dall'archivio ─────────────────────────────────────


class RiepilogoMeseTests(_Base):
    def _accesso(self, rec: int, quando: datetime) -> dict:
        from defusedxml import ElementTree

        d = regole.normalizza_windows(ElementTree.fromstring(evento_xml(
            4624, rec, {"TargetUserName": "admin.it", "TargetDomainName": "ESEMPIO", "LogonType": "10",
                        "IpAddress": "10.0.0.5"})))
        return dict(d, t=quando.astimezone(timezone.get_current_timezone()).isoformat())

    def test_verifica_annuale_non_cambia_dopo_alleggerimento(self):
        from . import report, riepiloghi
        from .raccoglitore import Raccoglitore

        oggi = timezone.localdate()
        primo_mese = (oggi.replace(day=1) - timedelta(days=40)).replace(day=1)
        if primo_mese.year != oggi.year:
            self.skipTest("Il mese di prova cade nell'anno prima: il test vale da marzo.")
        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it", nominato_il=date(oggi.year, 1, 1))
        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        r = Raccoglitore()
        r.carica()
        giorno = primo_mese + timedelta(days=4)
        ora = timezone.make_aware(datetime.combine(giorno, time(9, 0)))
        for i in range(3):  # tre accessi a un'ora di distanza: tre voci
            r.coda.put(("windows", dc.pk, self._accesso(100 + i, ora + timedelta(hours=i)), ora + timedelta(hours=i)))
        r._fermo.set()
        r.ciclo_scrittore()
        archivio.sigilla_mancanti(oggi)
        self.assertEqual(EventoRegistro.objects.filter(categoria="accesso").count(), 3)
        self.assertTrue(riepiloghi.mese_chiuso(primo_mese.year, primo_mese.month, oggi))
        esito = riepiloghi.calcola_mancanti(massimo=None, oggi=oggi)
        self.assertIn(f"{primo_mese.month:02d}/{primo_mese.year}", esito["calcolati"])
        rm = RiepilogoMese.objects.get(anno=primo_mese.year, mese=primo_mese.month)
        self.assertEqual(rm.per_account["admin.it"]["accessi"], 3)
        self.assertEqual(len(rm.impronta), 64)
        prima = report.riepilogo(oggi.year)
        self.assertEqual(prima["amministratori"][0]["accessi"], 3)
        EventoRegistro.objects.all().delete()  # «Alleggerisci» il catalogo
        dopo = report.riepilogo(oggi.year)
        self.assertEqual(dopo["amministratori"][0]["accessi"], 3)
        self.assertIn(primo_mese.month, dopo["mesi"]["da_riepilogo"])
        self.assertEqual(riepiloghi.calcola_mancanti(oggi=oggi)["calcolati"], [])  # già fatto
        self.assertTrue(report.pdf(dopo).startswith(b"%PDF"))

    def test_mese_con_file_aperto_non_chiuso(self):
        from . import riepiloghi

        g = date(2026, 9, 10)
        self.scrivi_giorno(g)  # .jsonl non sigillato
        self.assertFalse(riepiloghi.mese_chiuso(2026, 9, date(2026, 12, 2)))
        archivio.sigilla(g)
        self.assertTrue(riepiloghi.mese_chiuso(2026, 9, date(2026, 12, 2)))
        self.assertFalse(riepiloghi.mese_chiuso(2026, 12, date(2026, 12, 2)))

    def test_comando(self):
        from io import StringIO

        from django.core.management import call_command

        g = date(2026, 9, 11)
        self.scrivi_giorno(g)
        archivio.sigilla(g)
        out = StringIO()
        call_command("registro_log_riepiloghi", "--mese", "2026-09", stdout=out)
        self.assertTrue(RiepilogoMese.objects.filter(anno=2026, mese=9, giorni_letti=1).exists())
        with gzip.open(archivio.percorso_gz(g), "rt", encoding="utf-8") as fh:
            self.assertEqual(len(fh.read().splitlines()), RiepilogoMese.objects.get(anno=2026, mese=9).righe_lette)
