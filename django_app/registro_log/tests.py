"""Test del Registro accessi. Solo dati sintetici (account e host inventati)."""
from __future__ import annotations

import gzip
import json
import queue
import shutil
import tempfile
from datetime import date, datetime, time, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import archivio, regole
from .models import (
    AccountAD,
    AmministratoreSistema,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    Interruzione,
    SigilloGiorno,
    StatoRaccoglitore,
)

NS = "http://schemas.microsoft.com/win/2004/08/events/event"


def evento_xml(event_id: int, record: int, dati: dict, canale="Security", pc="DC01.esempio.local",
               quando="2026-10-20T08:15:30.1234567Z") -> str:
    campi = "".join(f'<Data Name="{k}">{v}</Data>' for k, v in dati.items())
    return (f'<Event xmlns="{NS}"><System><Provider Name="Microsoft-Windows-Security-Auditing"/>'
            f"<EventID>{event_id}</EventID><TimeCreated SystemTime=\"{quando}\"/><EventRecordID>{record}</EventRecordID>"
            f"<Channel>{canale}</Channel><Computer>{pc}</Computer></System><EventData>{campi}</EventData></Event>")


class _ConArchivio(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-"))
        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.tmp)
        imp.save()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class ArchivioTests(_ConArchivio):
    def _scrivi_giorno(self, giorno: date, righe: int):
        s = archivio.Scrittore()
        ora = timezone.make_aware(datetime.combine(giorno, time(10, 0)))
        for i in range(righe):
            s.scrivi(1, {"id": 4624, "i": i}, ora + timedelta(seconds=i))
        s.chiudi()

    def test_catena_sigillo_e_verifica(self):
        g = date(2026, 10, 1)
        self._scrivi_giorno(g, 5)
        sig = archivio.sigilla(g)
        self.assertEqual(sig.righe, 5)
        self.assertTrue(sig.verifica_ok)
        self.assertTrue(archivio.percorso_gz(g).exists())
        self.assertFalse(archivio.percorso(g).exists())
        ok, testo = archivio.verifica_sigillo(sig)
        self.assertTrue(ok, testo)
        self.assertEqual(archivio.leggi_riga(g, 3)["d"]["i"], 2)

    def test_riga_modificata_rompe_la_verifica(self):
        g = date(2026, 10, 2)
        self._scrivi_giorno(g, 4)
        sig = archivio.sigilla(g)
        gz = archivio.percorso_gz(g)
        righe = gzip.open(gz, "rt", encoding="utf-8").read().splitlines()
        riga = json.loads(righe[1])
        riga["d"]["i"] = 99
        righe[1] = archivio.canonica(riga)
        with gzip.open(gz, "wt", encoding="utf-8") as fh:
            fh.write("\n".join(righe) + "\n")
        ok, testo = archivio.verifica_sigillo(sig)
        self.assertFalse(ok)
        self.assertIn("cambiato", testo)

    def test_giorni_legati_e_giorno_aperto_non_sigillato(self):
        oggi = date(2026, 10, 10)
        for g in (date(2026, 10, 7), date(2026, 10, 9)):
            self._scrivi_giorno(g, 2)
        creati = archivio.sigilla_mancanti(oggi, giorno_aperto=date(2026, 10, 9))
        self.assertEqual([s.giorno for s in creati], [date(2026, 10, 7), date(2026, 10, 8)])
        vuoto = SigilloGiorno.objects.get(giorno=date(2026, 10, 8))
        self.assertEqual(vuoto.righe, 0)
        self.assertEqual(vuoto.hash_precedente, SigilloGiorno.objects.get(giorno=date(2026, 10, 7)).hash_sigillo)
        archivio.sigilla_mancanti(oggi)
        self.assertTrue(SigilloGiorno.objects.filter(giorno=date(2026, 10, 9)).exists())
        self.assertEqual(archivio.verifica(SigilloGiorno.objects.all())["rotti"], [])

    def test_ripresa_dopo_riga_tagliata(self):
        g = date(2026, 10, 3)
        self._scrivi_giorno(g, 3)
        p = archivio.percorso(g)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write('{"d":{"id":1')  # arresto a metà scrittura
        s = archivio.Scrittore()
        s.scrivi(1, {"id": 1}, timezone.make_aware(datetime.combine(g, time(11, 0))))
        s.chiudi()
        self.assertEqual(s.n, 4)
        self.assertTrue(s.riparazioni)
        sig = archivio.sigilla(g)
        self.assertTrue(sig.verifica_ok, sig.verifica_esito)
        self.assertEqual(sig.righe, 4)

    def test_conservazione_mai_sotto_sei_mesi(self):
        imp = Impostazioni.corrente()
        imp.conservazione_mesi = 1
        imp.save()
        vecchio = date(2026, 1, 5)
        self._scrivi_giorno(vecchio, 1)
        archivio.sigilla(vecchio)
        esito = archivio.applica_conservazione(oggi=date(2026, 5, 1))
        self.assertEqual(esito["giorni_eliminati"], 0)
        esito = archivio.applica_conservazione(oggi=date(2026, 8, 1))
        self.assertEqual(esito["giorni_eliminati"], 1)
        s = SigilloGiorno.objects.get(giorno=vecchio)
        self.assertIsNotNone(s.eliminato_il)
        self.assertTrue(archivio.verifica_sigillo(s)[0])


class RegoleWindowsTests(TestCase):
    def _d(self, xml):
        from defusedxml import ElementTree

        return regole.normalizza_windows(ElementTree.fromstring(xml))

    def test_accesso_desktop_remoto(self):
        d = self._d(evento_xml(4624, 10, {"TargetUserName": "mrossi", "TargetDomainName": "ESEMPIO", "LogonType": "10",
                                          "IpAddress": "10.0.0.5"}))
        self.assertEqual(d["id"], 4624)
        self.assertEqual(d["rec"], 10)
        idx = regole.classifica_windows(d)
        self.assertEqual(idx.categoria, "accesso")
        self.assertEqual(idx.tipo_accesso, "Desktop remoto")
        self.assertEqual(idx.ip_origine, "10.0.0.5")
        self.assertEqual(regole.quando_windows(d), datetime(2026, 10, 20, 8, 15, 30, 123456, tzinfo=dt_timezone.utc))

    def test_accesso_di_rete_solo_per_amministratori(self):
        d = self._d(evento_xml(4624, 11, {"TargetUserName": "mrossi", "LogonType": "3"}))
        self.assertIsNone(regole.classifica_windows(d))
        self.assertEqual(regole.classifica_windows(d, {"mrossi"}).categoria, "accesso")
        macchina = self._d(evento_xml(4624, 12, {"TargetUserName": "PC01$", "LogonType": "10"}))
        self.assertIsNone(regole.classifica_windows(macchina))
        servizio = self._d(evento_xml(4624, 13, {"TargetUserName": "svc-backup", "LogonType": "5"}))
        self.assertIsNone(regole.classifica_windows(servizio))

    def test_account_di_sistema_e_del_computer_fuori_dal_catalogo(self):
        def ev(eid, **dati):
            return {"id": eid, "dati": dati}

        for nome, dominio in (("SERVIZIO LOCALE", "AUTORITÀ NT"), ("SERVIZIO DI RETE", "AUTORITÀ NT"), ("IUSR", "AUTORITÀ NT"),
                              ("DefaultAppPool", "IIS APPPOOL"), ("NOVISRV$", "ESEMPIO")):
            self.assertIsNone(regole.classifica_windows(ev(4672, SubjectUserName=nome, SubjectDomainName=dominio)), nome)
        self.assertIsNone(regole.classifica_windows(ev(4719, SubjectUserName="SRV01$", SubjectDomainName="ESEMPIO")))
        self.assertIsNone(regole.classifica_windows(ev(4698, SubjectUserName="SRV01$", TaskName="\\Microsoft\\Defender")))
        self.assertIsNone(regole.classifica_windows(ev(4616, SubjectUserName="SERVIZIO LOCALE", SubjectDomainName="AUTORITÀ NT")))
        # Le stesse azioni fatte da una persona restano.
        self.assertEqual(regole.classifica_windows(ev(4719, SubjectUserName="admin.it", SubjectDomainName="ESEMPIO")).categoria,
                         "audit_modificato")
        self.assertEqual(regole.classifica_windows(ev(4672, SubjectUserName="admin.it", SubjectDomainName="ESEMPIO")).categoria,
                         "accesso_privilegiato")

    def test_servizi_e_attivita_di_windows_fuori_dal_catalogo(self):
        def ev(eid, **dati):
            return {"id": eid, "prov": "Service Control Manager", "dati": dati}

        self.assertIsNone(regole.classifica_windows(ev(7045, ServiceName="cbdhsvc_145720",
                                                       ImagePath="C:\\WINDOWS\\system32\\svchost.exe -k ClipboardSvcGroup")))
        self.assertIsNone(regole.classifica_windows(ev(4698, SubjectUserName="mrossi", SubjectDomainName="ESEMPIO",
                                                       TaskName="\\SoftLanding\\S-1-5-21-1-2-3-1001\\SoftLandingCreativeManagementTask")))
        # Un servizio vero e un'attività creata da una persona restano.
        vero = regole.classifica_windows(ev(7045, ServiceName="AnyDesk", ImagePath="C:\\Program Files\\AnyDesk\\AnyDesk.exe"))
        self.assertEqual(vero.categoria, "servizio_installato")
        att = regole.classifica_windows(ev(4698, SubjectUserName="admin.it", SubjectDomainName="ESEMPIO", TaskName="\\Backup notturno"))
        self.assertEqual(att.categoria, "attivita_pianificata")

    def test_accesso_al_dominio_kerberos(self):
        ok = self._d(evento_xml(4768, 14, {"TargetUserName": "mrossi", "TargetDomainName": "ESEMPIO", "Status": "0x0",
                                           "IpAddress": "::ffff:10.0.0.51"}))
        idx = regole.classifica_windows(ok)
        self.assertEqual((idx.categoria, idx.esito, idx.ip_origine), ("accesso", "ok", "10.0.0.51"))
        self.assertEqual(idx.descrizione, "Accesso al dominio")
        ko = self._d(evento_xml(4768, 15, {"TargetUserName": "mrossi", "Status": "0x12", "IpAddress": "::ffff:10.0.0.51"}))
        self.assertEqual(regole.classifica_windows(ko).categoria, "accesso_fallito")
        self.assertIn("disabilitato", regole.classifica_windows(ko).descrizione)
        pc = self._d(evento_xml(4768, 16, {"TargetUserName": "PC01$", "Status": "0x0"}))
        self.assertIsNone(regole.classifica_windows(pc))
        self.assertIsNone(regole.classifica_windows(ok, raccoglitori={"mrossi"}))
        self.assertIn("EventID >= 4767 and EventID <= 4768", regole.xpath("Security", 1, tutto=False))

    def test_accesso_fallito_con_motivo(self):
        d = self._d(evento_xml(4625, 13, {"TargetUserName": "mrossi", "SubStatus": "0xC000006A", "LogonType": "3"}))
        idx = regole.classifica_windows(d)
        self.assertEqual((idx.categoria, idx.esito), ("accesso_fallito", "ko"))
        self.assertIn("password sbagliata", idx.descrizione)

    def test_gruppo_di_amministratori(self):
        d = self._d(evento_xml(4728, 14, {"TargetUserName": "Domain Admins", "MemberName": "CN=Prova Test,OU=IT,DC=esempio",
                                          "SubjectUserName": "admin.it"}))
        idx = regole.classifica_windows(d)
        self.assertEqual(idx.categoria, "gruppo_privilegiato")
        self.assertIn("Prova Test", idx.descrizione)
        self.assertEqual(idx.gravita, "high")

    def test_registro_cancellato(self):
        xml = (f'<Event xmlns="{NS}"><System><Provider Name="Microsoft-Windows-Eventlog"/><EventID>1102</EventID>'
               f'<TimeCreated SystemTime="2026-10-20T08:00:00Z"/><EventRecordID>15</EventRecordID><Channel>Security</Channel>'
               f'<Computer>DC01</Computer></System><UserData><LogFileCleared xmlns="http://manifests.microsoft.com/win/2004/08/windows/eventlog">'
               f"<SubjectUserName>admin.it</SubjectUserName></LogFileCleared></UserData></Event>")
        idx = regole.classifica_windows(self._d(xml))
        self.assertEqual(idx.categoria, "registro_cancellato")
        self.assertEqual(idx.account, "admin.it")

    def test_xpath_sotto_il_limite_di_windows(self):
        q = regole.xpath("Security", 100, tutto=False, fino_a=200)
        self.assertIn("EventRecordID > 100", q)
        self.assertIn("EventRecordID <= 200", q)
        self.assertLessEqual(q.count(" or "), 20)
        self.assertEqual(regole.xpath("ForwardedEvents", None, tutto=True), "*")


class RegoleSyslogTests(TestCase):
    def test_esxi_ssh(self):
        d = regole.parse_syslog(b"<38>2026-10-20T08:00:00.000Z esx01.esempio.local sshd[123]: Accepted password for root "
                                b"from 10.0.0.9 port 51000 ssh2", "10.0.0.20")
        self.assertEqual(d["host"], "esx01.esempio.local")
        idx = regole.classifica_syslog(d)
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "root", "10.0.0.9"))

    def test_rfc5424_e_cisco(self):
        d = regole.parse_syslog(b"<189>1 2026-10-20T08:00:00Z sw01 - - - - %SEC_LOGIN-4-LOGIN_FAILED: Login failed "
                                b"[user: admin] [Source: 10.0.0.7] [localport: 22]", "10.0.0.2")
        self.assertEqual(d["host"], "sw01")
        idx = regole.classifica_syslog(d)
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso_fallito", "admin", "10.0.0.7"))

    def test_rfc3164_sudo_e_messaggio_qualsiasi(self):
        d = regole.parse_syslog(b"<86>Oct 20 08:00:00 srv01 sudo:   tecnico : TTY=pts/0 ; PWD=/root ; USER=root ; "
                                b"COMMAND=/usr/bin/systemctl restart nginx", "10.0.0.30")
        self.assertEqual(d["app"], "sudo")
        idx = regole.classifica_syslog(d)
        self.assertEqual(idx.categoria, "comando_privilegiato")
        self.assertIsNone(regole.classifica_syslog(regole.parse_syslog(b"<14>Oct 20 08:00:01 sw01 link up on port 3", "x")))

    def test_ora_syslog_senza_anno(self):
        ricevuto = timezone.make_aware(datetime(2026, 1, 1, 0, 0, 5))
        quando = regole.quando_syslog({"t": "Dec 31 23:59:58"}, ricevuto)
        self.assertEqual(quando.year, 2025)


class WindowsLetturaTests(TestCase):
    def test_segnalibro_ed_eventi_sovrascritti(self):
        from .sorgenti import windows

        uno = evento_xml(4624, 120, {"TargetUserName": "mrossi", "LogonType": "10"})
        risposte = {
            ("qe", "/rd:true"): f"<Events>{evento_xml(4634, 130, {})}</Events>",
            ("gli",): "name: Security\noldestRecordNumber: 110\n",
            ("qe", "/q"): f"<Events>{uno}</Events>",
        }

        def finto(args, timeout=0):
            if args[0] == "gli":
                return risposte[("gli",)]
            if "/rd:true" in args:
                return risposte[("qe", "/rd:true")]
            return risposte[("qe", "/q")]

        with mock.patch.object(windows, "esegui", side_effect=finto):
            esito = windows.leggi_canale("Security", "DC01", 100, tutto=False)
        self.assertEqual(esito.persi, 9)
        self.assertEqual(esito.segnalibro, 130)
        self.assertEqual([e["rec"] for e in esito.eventi], [120])

    def test_messaggio_accesso_negato(self):
        from .sorgenti import windows

        self.assertIn("Event Log Readers", windows.spiega_errore("Failed to read events. Access is denied."))

    def test_registri_da_leggere_validi(self):
        from .forms import FonteForm

        base = {"nome": "FS01", "tipo": FonteLog.TIPO_WINDOWS, "ruolo": "server", "host": "FS01", "eventi": "accessi",
                "silenzio_max_ore": 24, "attiva": "on", "audit_file": ""}
        sbagliata = FonteForm(data=dict(base, canali="Modifiche, eliminazioni e permessi"))
        self.assertFalse(sbagliata.is_valid())
        self.assertIn("Accessi ai file", str(sbagliata.errors["canali"]))
        buona = FonteForm(data=dict(base, canali="Security, System, Microsoft-Windows-PrintService/Operational"))
        self.assertTrue(buona.is_valid(), buona.errors)
        self.assertEqual(buona.cleaned_data["canali"], "Security,System,Microsoft-Windows-PrintService/Operational")

    def test_prova_dice_con_quale_account(self):
        from .sorgenti import windows

        self.assertIn("lo stesso account", windows.nota_account("DOM\\svc", "dom\\SVC"))
        diverso = windows.nota_account("DOM\\web", "DOM\\raccoglitore")
        self.assertIn("DOM\\web", diverso)
        self.assertIn("DOM\\raccoglitore", diverso)
        self.assertIn("Fa fede lo stato della fonte", diverso)
        self.assertIn("non ha ancora", windows.nota_account("DOM\\web", ""))
        import ctypes

        # Windows dice l'account vero; le variabili d'ambiente (sotto IIS: il computer) solo se Windows non risponde.
        def da_windows(_formato, buf, _dim):
            buf.value = "DOM\\web"
            return 1

        with mock.patch.dict("os.environ", {"USERNAME": "PC01$", "USERDOMAIN": "DOM"}), \
                mock.patch.object(ctypes.windll.secur32, "GetUserNameExW", side_effect=da_windows):
            self.assertEqual(windows.account_processo(), "DOM\\web")
        with mock.patch.dict("os.environ", {"USERNAME": "svc", "USERDOMAIN": "DOM"}), \
                mock.patch.object(ctypes.windll.secur32, "GetUserNameExW", return_value=0):
            self.assertEqual(windows.account_processo(), "DOM\\svc")


class RaccoglitoreTests(_ConArchivio):
    def test_scrittore_archivia_indicizza_e_salva_segnalibro(self):
        from .raccoglitore import Raccoglitore

        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        esx = FonteLog.objects.create(nome="ESX01", tipo=FonteLog.TIPO_SYSLOG, ruolo="esxi", indirizzi_ip="10.0.0.20")
        AmministratoreSistema.objects.create(nome="Admin Prova", account="ESEMPIO\\admin.it")
        r = Raccoglitore()
        r.carica()
        self.assertEqual(r.fonte_per_ip("10.0.0.20"), esx.pk)
        self.assertIn("admin.it", r.privilegiati)
        from defusedxml import ElementTree

        dati = regole.normalizza_windows(ElementTree.fromstring(evento_xml(
            4624, 50, {"TargetUserName": "admin.it", "LogonType": "3", "IpAddress": "10.0.0.5"})))
        ora = timezone.now()
        r.coda.put(("windows", dc.pk, dati, ora))
        r.coda.put(("windows", dc.pk, dict(dati, rec=51), ora))  # stesso accesso: dedup nell'indice, non nell'archivio
        r.coda.put(("segnalibro", dc.pk, "Security", 51))
        r.coda.put(("syslog", esx.pk, b"<38>Oct 20 08:00:00 esx01 sshd[1]: Failed password for root from 10.0.0.9 port 1 ssh2",
                    "10.0.0.20", ora))
        r._fermo.set()
        r.ciclo_scrittore()
        self.assertEqual(r.scrittore.n, 3)
        ev = list(EventoRegistro.objects.order_by("id"))
        self.assertEqual([e.categoria for e in ev], ["accesso", "accesso_fallito"])
        self.assertTrue(ev[0].privilegiato)
        self.assertEqual(ev[0].archivio_riga, 1)
        dc.refresh_from_db()
        self.assertEqual(dc.segnalibri, {"Security": 51})
        self.assertEqual(dc.righe_oggi, 2)

    def test_doppioni_sull_ora_dell_evento_e_ricatalogo(self):
        from core.models import SiteConfig
        from defusedxml import ElementTree

        from .raccoglitore import Raccoglitore

        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        r = Raccoglitore()
        r.carica()
        ora = timezone.now()

        def accesso(rec, quando):
            d = regole.normalizza_windows(ElementTree.fromstring(evento_xml(
                4624, rec, {"TargetUserName": "mrossi", "LogonType": "10", "IpAddress": "10.0.0.5"})))
            return dict(d, t=quando.astimezone(dt_timezone.utc).isoformat())

        # Recupero di ore di registro in un colpo: accessi a un'ora di distanza restano due, a un minuto uno.
        for rec, quando in ((1, ora - timedelta(hours=2)), (2, ora - timedelta(hours=2) + timedelta(minutes=1)),
                            (3, ora - timedelta(hours=1))):
            r.coda.put(("windows", dc.pk, accesso(rec, quando), ora))
        r._fermo.set()
        r.ciclo_scrittore()
        self.assertEqual(EventoRegistro.objects.filter(categoria="accesso").count(), 2)

        # Regole cambiate: all'avvio l'elenco del giorno si rifà dall'archivio, senza toccare l'archivio.
        EventoRegistro.objects.all().delete()
        SiteConfig.objects.filter(chiave="registro_log.versione_regole").delete()
        r2 = Raccoglitore()
        r2.carica()
        self.assertEqual(r2.ricataloga_se_serve(), 2)
        self.assertTrue(all(e.inviato_soc for e in EventoRegistro.objects.all()))
        self.assertEqual(SiteConfig.get("registro_log.versione_regole", ""), str(regole.VERSIONE_REGOLE))
        self.assertEqual(r2.ricataloga_se_serve(), 0)  # già fatto: non si ripete
        self.assertEqual(EventoRegistro.objects.count(), 2)

    def test_sezioni_del_catalogo_nella_pagina_eventi(self):
        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        ora = timezone.now()
        for cat in ("accesso", "accesso", "accesso_fallito", "account_creato"):
            EventoRegistro.objects.create(quando=ora, categoria=cat, fonte_id=dc.pk, account="mrossi")
        from core.models import UserOnboarding

        utente = get_user_model().objects.create_user("soc.sezioni", password="pass-di-prova-123", is_staff=True,
                                                      is_superuser=True)
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        url = reverse("security:registro_log_eventi")
        r = self.client.get(url, {"giorni": "1", "sezione": "accessi"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["totale"], 2)
        self.assertEqual(r.context["pagina"].paginator.count, 1)  # i due accessi uguali sono un gruppo
        self.assertEqual(self.client.get(url, {"giorni": "1", "sezione": "accessi", "righe": "tutte"})
                         .context["pagina"].paginator.count, 2)
        self.assertEqual({v["a"].codice: v["n"] for v in r.context["archivi"]},
                         {"": 4, "accessi": 2, "falliti": 1, "share": 0, "amministratori": 0, "account": 1,
                          "sistema": 0, "sql": 0, "firewall": 0, "m365": 0, "apparati": 0})
        vecchio = self.client.get(url, {"giorni": "1", "vista": "falliti"})  # link di prima
        self.assertEqual(vecchio.context["sezione"], "falliti")
        self.assertEqual(self.client.get(url, {"giorni": "1", "sezione": "syslog"}).context["sezione"], "apparati")

    def test_battito_annota_le_righe_riparate(self):
        from .raccoglitore import Raccoglitore

        r = Raccoglitore()
        r.carica()
        r.scrittore.riparazioni.append("registro-x.jsonl: tolta una riga incompleta")
        r.battito()
        self.assertTrue(Interruzione.objects.filter(motivo="file_riparato").exists())
        self.assertIsNotNone(StatoRaccoglitore.objects.get(pk=1).battito_il)


class SyslogRicevitoreTests(TestCase):
    def test_indirizzi_ammessi_e_limite(self):
        from .sorgenti.syslog import Ricevitore

        coda = queue.Queue()
        r = Ricevitore("127.0.0.1", 0, False, coda, {"10.0.0.20": 7}.get)
        r.limitatore.al_secondo = 2
        self.assertFalse(r.ricevi(b"<14>ciao", "10.9.9.9"))
        self.assertTrue(r.ricevi(b"<14>uno", "10.0.0.20"))
        self.assertTrue(r.ricevi(b"<14>due", "10.0.0.20"))
        self.assertFalse(r.ricevi(b"<14>tre", "10.0.0.20"))
        scartati, sconosciuti = r.preleva_contatori()
        self.assertEqual((scartati["10.0.0.20"], sconosciuti["10.9.9.9"]), (1, 1))
        self.assertEqual(coda.qsize(), 2)


class CicloTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        imp = Impostazioni.corrente()
        imp.attivo = True
        imp.save()

    def test_raccoglitore_fermo_apre_e_chiude_interruzione(self):
        from . import ciclo

        StatoRaccoglitore.objects.create(pk=1, battito_il=timezone.now() - timedelta(minutes=30))
        ciclo.controlla_raccoglitore()
        aperta = Interruzione.objects.get(motivo="raccoglitore_fermo")
        self.assertIsNone(aperta.al)
        StatoRaccoglitore.objects.filter(pk=1).update(battito_il=timezone.now(), avviato_il=timezone.now())
        ciclo.controlla_raccoglitore()
        aperta.refresh_from_db()
        self.assertIsNotNone(aperta.al)

    def test_evento_critico_diventa_alert_del_soc(self):
        from security.models import SecurityAlert, SecurityCenterSetting

        from . import ciclo

        for chiave in ("registro.alert.attivo", "registro.alert.gruppo_privilegiato"):
            SecurityCenterSetting.objects.update_or_create(key=chiave, defaults={"value": True, "value_type": "bool",
                                                                                 "category": "avvisi"})
        ev = EventoRegistro.objects.create(quando=timezone.now(), categoria="gruppo_privilegiato", gravita="high",
                                           host="DC01", account="admin.it",
                                           descrizione="utente.prova aggiunto al gruppo «Domain Admins» da admin.it")
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", host="DC01", account="mrossi")
        esito = ciclo.invia_al_soc()
        self.assertEqual(esito["eventi_soc"], 1)
        self.assertTrue(SecurityAlert.objects.filter(title__icontains="Domain Admins").exists())
        self.assertFalse(EventoRegistro.objects.filter(inviato_soc=False).exists())
        self.assertEqual(ciclo.invia_al_soc()["eventi_soc"], 0)
        self.assertTrue(ev.pk)

    def test_spento_non_fa_nulla(self):
        from . import ciclo

        imp = Impostazioni.corrente()
        imp.attivo = False
        imp.save()
        self.assertEqual(ciclo.esegui(), {"attivo": False})

    def test_giornaliero_interrotto_riprende_dal_passo_che_manca(self):
        from unittest import mock

        from registro_log import archivio, ciclo

        mattina = timezone.localtime().replace(hour=8)
        with mock.patch.object(ciclo.timezone, "localtime", return_value=mattina), \
                mock.patch.object(archivio, "copia_mancanti", return_value={"copiati": 0}) as copia, \
                mock.patch.object(archivio, "verifica_a_rotazione", side_effect=[RuntimeError("interrotto"), {"verificati": 1}]):
            with self.assertRaises(RuntimeError):
                ciclo.giornaliero()
            self.assertEqual(ciclo.giornaliero()["verifica"], {"verificati": 1})
            self.assertIsNone(ciclo.giornaliero())
        copia.assert_called_once()

    def _sigilli(self, quanti):
        return [SigilloGiorno.objects.create(giorno=date(2026, 10, 1) + timedelta(days=i), righe=0, hash_sigillo=f"{i:064d}",
                                             hash_precedente="0" * 64) for i in range(quanti)]

    def test_verifica_a_tempo_riprende_fino_alla_fine(self):
        from unittest import mock

        from registro_log import archivio, ciclo

        sigilli = self._sigilli(3)
        mattina = timezone.localtime().replace(hour=8)
        visti = []
        with mock.patch.object(ciclo.timezone, "localtime", return_value=mattina), \
                mock.patch.object(ciclo, "VERIFICA_SECONDI", 0), \
                mock.patch.object(archivio, "verifica_sigillo", side_effect=lambda s: (visti.append(s.pk) or True, "ok")):
            self.assertEqual(ciclo.giornaliero()["verifica"]["restano"], 2)
            self.assertIsNone(ciclo.giorni_senza_giornaliero())
            self.assertEqual(ciclo.giornaliero()["verifica"]["restano"], 1)
            esito = ciclo.giornaliero()["verifica"]
            self.assertEqual((esito["restano"], esito["verificati"], esito["saltati"]), (0, 3, []))
            self.assertIsNone(ciclo.giornaliero())
        self.assertEqual(visti, [s.pk for s in sigilli])
        self.assertEqual(ciclo.giorni_senza_giornaliero(), 0)

    def test_verifica_uccisa_a_meta_salta_solo_quel_sigillo(self):
        from unittest import mock

        from registro_log import archivio

        a, b = self._sigilli(2)
        memoria = {}

        class Ucciso(BaseException):
            pass

        with mock.patch.object(archivio, "verifica_sigillo", side_effect=Ucciso), self.assertRaises(Ucciso):
            archivio.verifica_a_rotazione(secondi=60, salva=lambda s: memoria.update(s))
        self.assertEqual(memoria["in_corso"], a.pk)
        with mock.patch.object(archivio, "verifica_sigillo", return_value=(True, "ok")) as v:
            esito = archivio.verifica_a_rotazione(secondi=60, stato=memoria)
        self.assertEqual([c.args[0].pk for c in v.call_args_list], [b.pk])
        self.assertEqual((esito["saltati"], esito["verificati"], esito["restano"]), ([a.pk], 1, 0))

    def test_giornaliero_fermo_diventa_rosso_e_promemoria(self):
        from core.models import SiteConfig
        from registro_log import ciclo, promemoria, stato

        self._sigilli(1)
        imp = Impostazioni.corrente()
        imp.attivo = True
        imp.save()

        def integrita():
            return next(c for c in stato.semaforo()["controlli"] if c["codice"] == "integrita")

        ieri, vecchio = (timezone.localdate() - timedelta(days=g) for g in (1, 35))
        SiteConfig.set(ciclo.CHIAVE_GIORNALIERO, ieri.isoformat())
        self.assertTrue(integrita()["ok"])
        SiteConfig.set(ciclo.CHIAVE_GIORNALIERO, vecchio.isoformat())
        self.assertFalse(integrita()["ok"])
        self.assertIn("35 giorni", integrita()["nota"])
        self.assertIn("giornaliero", [v["codice"] for v in promemoria.calcola()["voci"]])

    def test_archivio_lento_non_ferma_alert_e_promemoria(self):
        from unittest import mock

        from registro_log import ciclo

        ordine = []
        with mock.patch.object(ciclo, "_passo", side_effect=lambda nome, _f: ordine.append(nome)), \
                mock.patch("registro_log.models.Impostazioni.corrente", return_value=mock.Mock(attivo=True)):
            ciclo.esegui()
        self.assertEqual(ordine[-2:], ["sigilli", "giornaliero"])
        self.assertLess(ordine.index("soc"), ordine.index("sigilli"))


class SocMenoRumoreTests(TestCase):
    """Analisi SOC 14/12/2026, blocco 3 (dati sintetici): meno alert dal Registro accessi, nessun segnale perso."""

    def setUp(self):
        from security.models import SecurityCenterSetting

        for chiave in ("registro.alert.attivo", "registro.alert.audit_modificato", "registro.alert.servizio_installato",
                       "registro.alert.criteri_dominio", "registro.alert.gruppo_privilegiato",
                       "registro.alert.account_creato", "registro.alert.interruzioni"):
            SecurityCenterSetting.objects.update_or_create(key=chiave, defaults={"value": True, "value_type": "bool",
                                                                                 "category": "avvisi"})
        self.dc = FonteLog.objects.create(nome="DC-DEMO", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC-DEMO")
        self.pc = FonteLog.objects.create(nome="Tutti i PC", tipo=FonteLog.TIPO_WINDOWS, ruolo="pc", host="")
        self.ora = timezone.now().replace(hour=12, minute=0)

    def _ev(self, categoria, host, fonte, minuti=0, descrizione=""):
        return EventoRegistro(quando=self.ora + timedelta(minutes=minuti), categoria=categoria, host=host,
                              fonte_id=fonte.pk, account="sistema", descrizione=descrizione or categoria)

    def _alert(self):
        from security.models import SecurityAlert

        return SecurityAlert.objects.filter(source__name="Registro accessi (log dei server)")

    def test_ondata_audit_un_alert_medio_per_pc_con_contatore(self):
        from security.models import Severity

        from . import ciclo

        EventoRegistro.objects.bulk_create([self._ev("audit_modificato", f"PC-DEMO-{p:02d}", self.pc, minuti=i % 600)
                                            for p in range(10) for i in range(30)])
        ciclo.invia_al_soc()
        alert = self._alert()
        self.assertEqual(alert.count(), 10)
        self.assertEqual(set(alert.values_list("severity", flat=True)), {Severity.MEDIUM})
        self.assertIn("30 eventi", alert.first().title)

    def test_audit_su_dc_alto_e_aggiunte_sullo_stesso_alert(self):
        from security.models import Severity

        from . import ciclo

        self._ev("audit_modificato", "DC-DEMO", self.dc).save()
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().get().severity, Severity.HIGH)
        self._ev("audit_modificato", "DC-DEMO", self.dc, minuti=5).save()
        ciclo.invia_al_soc()
        alert = self._alert().get()
        self.assertIn("2 eventi", alert.title)

    def test_audit_pc_si_chiude_dopo_24_ore_senza_eventi_il_dc_no(self):
        from security.models import Status

        from . import ciclo

        EventoRegistro.objects.bulk_create([self._ev("audit_modificato", "PC-DEMO-01", self.pc, minuti=-26 * 60),
                                            self._ev("audit_modificato", "DC-DEMO", self.dc, minuti=-26 * 60)])
        ciclo.invia_al_soc()
        stati = dict(self._alert().values_list("severity", "status"))
        self.assertEqual(stati["medium"], Status.RESOLVED)
        self.assertNotEqual(stati["high"], Status.RESOLVED)

    def test_servizio_nuovo_su_server_si_sul_pc_no(self):
        from . import ciclo

        EventoRegistro.objects.bulk_create([
            self._ev("servizio_installato", "DC-DEMO", self.dc, descrizione="Servizio «DemoAgent» installato"),
            self._ev("servizio_installato", "PC-DEMO-01", self.pc, descrizione="Servizio «AltroDemo» installato"),
        ])
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 1)
        self.assertIn("DemoAgent", self._alert().get().title)
        # Lo stesso servizio su un altro server nei 30 giorni: già noto, niente alert.
        EventoRegistro.objects.create(quando=self.ora + timedelta(hours=3), categoria="servizio_installato", host="SRV-DEMO",
                                      fonte_id=self.dc.pk, descrizione="Servizio «DemoAgent» installato")
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 1)

    def test_criteri_dominio_padre_di_servizi_sullo_stesso_dc(self):
        from . import ciclo

        EventoRegistro.objects.bulk_create(
            [self._ev("criteri_dominio", "DC-DEMO", self.dc)]
            + [self._ev("servizio_installato", "DC-DEMO", self.dc, minuti=10 + i, descrizione=f"Servizio «Nuovo{i}» installato")
               for i in range(3)])
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 1)

    def test_interruzione_si_chiude_quando_la_raccolta_riprende(self):
        from security.models import Status

        from . import ciclo

        i = Interruzione.objects.create(motivo="fonte_muta", fonte_id=self.dc.pk, fonte_nome="DC-DEMO", dal=self.ora)
        ciclo.invia_al_soc()
        self.assertNotEqual(self._alert().get().status, Status.RESOLVED)
        Interruzione.objects.filter(pk=i.pk).update(al=timezone.now())
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().get().status, Status.RESOLVED)


class AdTests(TestCase):
    def test_abbinamento_e_segnalazioni(self):
        from . import ad

        utenti = [
            {"sAMAccountName": "mrossi", "mail": "m.rossi@esempio.it", "userAccountControl": 512,
             "lastLogonTimestamp": 133700000000000000, "displayName": "Mario Rossi"},
            {"sAMAccountName": "ex.dip", "mail": "ex.dip@esempio.it", "userAccountControl": 66048},
            {"sAMAccountName": "svc-backup", "userAccountControl": 66048},
        ]
        indice = {
            "m.rossi@esempio.it": {"id": 1, "nome": "Mario Rossi", "cessato_il": None},
            "ex.dip@esempio.it": {"id": 2, "nome": "Ex Dipendente", "cessato_il": date(2026, 1, 31)},
        }
        esito = ad.applica(utenti, {"mrossi": ["Domain Admins"]}, indice)
        self.assertEqual(esito["account"], 3)
        self.assertEqual(esito["cessati_attivi"], 1)
        m = AccountAD.objects.get(sam="mrossi")
        self.assertEqual((m.anagrafica_id, m.tipo, m.gruppi_privilegiati), (1, "persona", ["Domain Admins"]))
        self.assertIsNotNone(m.ultimo_accesso)
        titoli = [s["titolo"] for s in ad.segnalazioni()]
        self.assertIn("Ex dipendenti con l'account ancora attivo", titoli)
        self.assertIn("Amministratori senza nomina", titoli)
        self.assertIn("Account senza una persona", titoli)
        AmministratoreSistema.objects.create(nome="Mario Rossi", account="mrossi")
        self.assertNotIn("Amministratori senza nomina", [s["titolo"] for s in ad.segnalazioni()])
        ad.applica(utenti[:1], {}, indice)
        self.assertIsNotNone(AccountAD.objects.get(sam="svc-backup").sparito_il)


@override_settings(LDAP_SERVER="ldap://dc01.example.invalid", LDAP_SERVICE_USER="svc", LDAP_SERVICE_PASSWORD="synthetic",
                   LDAP_UPN_SUFFIX="example.invalid", LDAP_DOMAIN="EXAMPLE", LDAP_BASE_DN="DC=EXAMPLE,DC=INVALID")
class AdConnessioneTests(TestCase):
    def setUp(self):
        from core import ldap_conn

        ldap_conn.reset_ldap_servers()
        ldap_conn.ldap_breaker_reset()
        self.addCleanup(ldap_conn.reset_ldap_servers)
        self.addCleanup(ldap_conn.ldap_breaker_reset)

    def test_bind_falliti_chiusi_con_unbind(self):
        from . import ad

        falliti = [mock.MagicMock(**{"bind.return_value": False}) for _ in range(2)]
        buona = mock.MagicMock(**{"bind.return_value": True})
        with mock.patch("ldap3.Connection", side_effect=[*falliti, buona]):
            self.assertIs(ad._connessione(), buona)
        for c in falliti:
            c.unbind.assert_called_once()
        buona.unbind.assert_not_called()

    def test_lettura_incompleta_non_segna_account_spariti(self):
        from core.ldap_conn import LDAPIncompleteRead

        from . import ad

        AccountAD.objects.create(sam="mrossi")
        conn = mock.MagicMock(**{"bind.return_value": True})
        conn.extend.standard.paged_search.return_value = iter(
            [{"type": "searchResEntry", "dn": "CN=x", "attributes": {"sAMAccountName": ["altro"]}}]
        )
        conn.result = {"result": 51, "description": "busy"}
        with mock.patch("ldap3.Connection", return_value=conn), mock.patch.object(ad, "_persone", return_value={}):
            with self.assertRaises(LDAPIncompleteRead):
                ad.sincronizza()
        self.assertIsNone(AccountAD.objects.get(sam="mrossi").sparito_il)
        conn.unbind.assert_called()


class ReportTests(_ConArchivio):
    def test_riepilogo_e_pdf(self):
        from . import report

        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it", nominato_il=date(2026, 1, 1))
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", host="DC01", account="ESEMPIO\\admin.it",
                                      fuori_orario=True, privilegiato=True)
        c = report.riepilogo(timezone.localdate().year)
        self.assertEqual(c["amministratori"][0]["accessi"], 1)
        self.assertEqual(c["amministratori"][0]["fuori_orario"], 1)
        voce = next(x for x in c["controlli"] if x["voce"].startswith("Ogni amministratore ha la nomina"))
        self.assertFalse(voce["ok"])
        self.assertEqual(len(c["impronta"]), 64)
        self.assertTrue(report.pdf(c).startswith(b"%PDF"))


class RouterTests(TestCase):
    def test_tabelle_nel_database_a_parte_solo_se_configurato(self):
        from .router import RegistroLogRouter

        r = RegistroLogRouter()
        self.assertTrue(r.allow_migrate("default", "registro_log"))
        with override_settings(DATABASES={"default": {}, "registro_log": {}}):
            self.assertFalse(r.allow_migrate("default", "registro_log"))
            self.assertTrue(r.allow_migrate("registro_log", "registro_log"))
            self.assertFalse(r.allow_migrate("registro_log", "security"))
            self.assertEqual(r.db_for_read(EventoRegistro), "registro_log")

    def test_migrate_del_portale_migra_anche_il_database_a_parte(self):
        from .apps import migra_database_registro

        with mock.patch("django.core.management.call_command") as cc:
            migra_database_registro(None, using="default")  # alias non configurato
            cc.assert_not_called()
            with override_settings(DATABASES={"default": {}, "registro_log": {}}):
                migra_database_registro(None, using="registro_log")  # migrate annidato
                cc.assert_not_called()
                migra_database_registro(None, using="default", verbosity=1)
        cc.assert_called_once_with("migrate", "registro_log", database="registro_log",
                                   interactive=False, verbosity=0)


class PagineTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        from core.models import UserOnboarding

        User = get_user_model()
        self.admin = User.objects.create_user("admin.soc", password="pass-di-prova-123", is_staff=True, is_superuser=True)
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.fonte = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        self.ev = EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", host="DC01", account="mrossi",
                                                descrizione="Accesso desktop remoto", fonte_id=self.fonte.pk, fonte_nome="DC01")

    def test_persona_o_pc(self):
        """La ricerca della Consulta che individua una persona, un PC o un IP apre la sua giornata."""
        ora = timezone.now()
        EventoRegistro.objects.create(quando=ora, categoria="accesso", esito="ok", account="mrossi", host="DC01",
                                      ip_origine="10.0.0.51", descrizione="Accesso al dominio", fonte_id=self.fonte.pk)
        EventoRegistro.objects.create(quando=ora, categoria="accesso_fallito", esito="ko", account="ESEMPIO\mrossi",
                                      host="DC01", descrizione="Accesso al dominio non riuscito", fonte_id=self.fonte.pk)
        EventoRegistro.objects.create(quando=ora, categoria="file_eliminato", account="mrossi", host="SRV-FILE01",
                                      descrizione="Eliminato D:\Dati\a.docx", fonte_id=self.fonte.pk)
        url = reverse("security:registro_log_eventi")
        vuota = self.client.get(url)
        self.assertEqual(vuota.status_code, 200)
        self.assertIsNone(vuota.context["giornata"])
        r = self.client.get(url, {"q": "mrossi"})
        g = r.context["giornata"]
        self.assertEqual(g["tipo"], "account")
        categorie = [e.categoria for e in g["eventi"]]
        self.assertNotIn("file_eliminato", categorie)  # file, stampe e USB solo nelle indagini
        self.assertEqual(sorted(categorie), ["accesso", "accesso", "accesso_fallito"])  # + l'accesso del setUp
        self.assertEqual(g["falliti"], 1)
        self.assertEqual(g["primo_dove"], "10.0.0.51")  # solo accessi riusciti (esito ok)
        self.assertEqual(r.context["giorni"], "7")  # chi cerca una persona parte dalla settimana
        solo = self.client.get(url, {"q": "mrossi", "sezione": "falliti"})
        self.assertEqual([e.categoria for e in solo.context["giornata"]["eventi"]], ["accesso_fallito"])
        self.assertEqual(self.client.get(url, {"q": "DC01"}).context["giornata"]["tipo"], "pc")
        ip = self.client.get(url, {"q": "10.0.0.51"})
        self.assertEqual((ip.context["giornata"]["tipo"], len(ip.context["giornata"]["eventi"])), ("ip", 1))
        testo = self.client.get(url, {"q": "desktop remoto"})
        self.assertIsNone(testo.context["giornata"])  # un testo qualsiasi cerca nelle descrizioni
        self.assertEqual(testo.context["totale"], 1)
        self.assertNotIn("{#", r.content.decode())
        # il vecchio indirizzo «Persona o PC» porta alla giornata nella Consulta
        vecchio = self.client.get(reverse("security:registro_log_persona"), {"q": "mrossi", "filtro": "falliti"})
        self.assertEqual(vecchio.status_code, 302)
        self.assertIn(url + "?chi=mrossi&sezione=falliti", vecchio["Location"])

    def test_tutte_le_pagine_si_aprono(self):
        AmministratoreSistema.objects.create(nome="Admin Prova", account="admin.it")
        AccountAD.objects.create(sam="mrossi", gruppi_privilegiati=["Domain Admins"])
        rotte = ["registro_log", "registro_log_eventi", "registro_log_ads", "registro_log_account", "registro_log_verifica",
                 "registro_log_archivio", "registro_log_fonti", "registro_log_infra", "registro_log_report",
                 "registro_log_conformita", "registro_log_conservazione", "registro_log_attivita", "registro_log_manutenzione"]
        for nome in rotte:
            r = self.client.get(reverse(f"security:{nome}"))
            self.assertEqual(r.status_code, 200, nome)
            testo = r.content.decode()
            self.assertNotIn("{#", testo, nome)
            self.assertNotIn("{%", testo, nome)
        r = self.client.get(reverse("security:registro_log_evento", args=[self.ev.pk]))
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("security:registro_log_eventi") + "?vista=ads&giorni=30&q=mrossi")
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("security:registro_log_verifica") + "?pdf=1")
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_salva_fonte_e_impostazioni(self):
        r = self.client.post(reverse("security:registro_log_fonti"), {
            "azione": "fonte", "nome": "ESX01", "tipo": "syslog", "ruolo": "esxi", "indirizzi_ip": "10.0.0.20; 10.0.0.21",
            "canali": "", "eventi": "accessi", "silenzio_max_ore": 24, "attiva": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(FonteLog.objects.get(nome="ESX01").lista_ip(), ["10.0.0.20", "10.0.0.21"])
        r = self.client.post(reverse("security:registro_log_fonti"), {
            "azione": "fonte", "nome": "Sbagliata", "tipo": "syslog", "ruolo": "esxi", "indirizzi_ip": "non-un-ip",
            "eventi": "accessi", "silenzio_max_ore": 24})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(FonteLog.objects.filter(nome="Sbagliata").exists())
        r = self.client.post(reverse("security:registro_log_fonti"), {
            "azione": "impostazioni", "attivo": "on", "conservazione_mesi": 3, "syslog_indirizzo": "0.0.0.0",
            "syslog_porta": 514, "orario_inizio": "07:00", "orario_fine": "19:00"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "almeno 6 mesi")

    def test_utente_senza_permessi_non_entra(self):
        from core.models import UserOnboarding

        utente = get_user_model().objects.create_user("operaio.prova", password="pass-di-prova-123")
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        r = self.client.get(reverse("security:registro_log"))
        self.assertIn(r.status_code, (302, 403))
        r = self.client.post(reverse("security:registro_log_fonti"), {"azione": "elimina", "id": self.fonte.pk})
        self.assertIn(r.status_code, (302, 403))
        self.fonte.refresh_from_db()
        self.assertTrue(self.fonte.attiva)


class FileStampeUsbTests(TestCase):
    def test_file_eliminato_modificato_e_letture_solo_a_richiesta(self):
        base = {"SubjectUserName": "mrossi", "SubjectDomainName": "ESEMPIO", "ObjectType": "File",
                "ObjectName": "D:\\Dati\\Progetti\\disegno.dwg"}

        def d(mask):
            return {"id": 4663, "dati": dict(base, AccessMask=mask)}

        self.assertIsNone(regole.classifica_windows(d("0x10000")))  # senza livello: niente indice
        self.assertEqual(regole.classifica_windows(d("0x10000"), livello_file="modifiche").categoria, "file_eliminato")
        self.assertEqual(regole.classifica_windows(d("0x2"), livello_file="modifiche").categoria, "file_modificato")
        self.assertIsNone(regole.classifica_windows(d("0x1"), livello_file="modifiche"))
        letto = regole.classifica_windows(d("0x1"), livello_file="tutto")
        self.assertEqual((letto.categoria, letto.oggetto), ("file_letto", "D:\\Dati\\Progetti\\disegno.dwg"))
        tmp = {"id": 4663, "dati": dict(base, ObjectName="D:\\Dati\\~$offerta.docx", AccessMask="0x2")}
        self.assertIsNone(regole.classifica_windows(tmp, livello_file="tutto"))

    def test_salvataggio_di_office_non_e_una_cancellazione(self):
        def d(mask, programma):
            return {"id": 4663, "dati": {"SubjectUserName": "mrossi", "ObjectType": "File", "AccessMask": mask,
                                         "ObjectName": "D:\\Dati\\offerta.docx", "ProcessName": f"C:\\Prog\\{programma}"}}

        salvato = regole.classifica_windows(d("0x10000", "WINWORD.EXE"), livello_file="modifiche")
        self.assertEqual((salvato.categoria, salvato.descrizione), ("file_modificato", "Salvato D:\\Dati\\offerta.docx"))
        cancellato = regole.classifica_windows(d("0x10000", "explorer.exe"), livello_file="modifiche")
        self.assertEqual(cancellato.categoria, "file_eliminato")
        # Solo «Scrittura attributi» (Esplora risorse, antivirus): non è una modifica del contenuto.
        self.assertIsNone(regole.classifica_windows(d("0x100", "explorer.exe"), livello_file="modifiche"))

    def test_stampa_e_nome_documento_minimizzato(self):
        from .raccoglitore import minimizza

        d = {"id": 307, "prov": "Microsoft-Windows-PrintService",
             "dati": {"Param2": "Offerta riservata.pdf", "Param3": "mrossi", "Param4": "\\\\PC-UFF12",
                      "Param5": "MFC-Ufficio", "Param8": "12"}}
        fonte = FonteLog(nome="PRINT01", tipo="windows", stampe_nomi=False)
        ridotto = minimizza(d, fonte)
        self.assertEqual(ridotto["dati"]["Param2"], regole.DOCUMENTO_NASCOSTO)
        self.assertEqual(d["dati"]["Param2"], "Offerta riservata.pdf")  # l'originale non viene toccato
        idx = regole.classifica_windows(ridotto)
        self.assertEqual((idx.categoria, idx.account, idx.oggetto, idx.quantita, idx.ip_origine),
                         ("stampa", "mrossi", "MFC-Ufficio", 12, "PC-UFF12"))
        self.assertNotIn("Offerta", idx.descrizione)
        fonte.stampe_nomi = True
        self.assertIn("Offerta", regole.classifica_windows(minimizza(d, fonte)).descrizione)

    def test_usb(self):
        part = {"id": 1006, "prov": "Microsoft-Windows-Partition",
                "dati": {"BusType": "7", "Capacity": "32000000000", "Manufacturer": "Kingston", "Model": "DataTraveler",
                         "SerialNumber": "ABC123"}}
        idx = regole.classifica_windows(part)
        self.assertEqual(idx.categoria, "usb_collegato")
        self.assertIn("ABC123", idx.oggetto)
        self.assertIsNone(regole.classifica_windows({**part, "dati": dict(part["dati"], BusType="11")}))  # disco SATA
        self.assertIsNone(regole.classifica_windows({**part, "dati": dict(part["dati"], Capacity="0")}))  # scollegata
        mouse = {"id": 6416, "dati": {"ClassName": "Mouse", "DeviceId": "HID\\VID_1"}}
        self.assertIsNone(regole.classifica_windows(mouse))
        disco = {"id": 6416, "dati": {"ClassName": "DiskDrive", "DeviceId": "USBSTOR\\DISK&VEN_X", "DeviceDescription": "Disco USB"}}
        self.assertEqual(regole.classifica_windows(disco).categoria, "usb_collegato")

    def test_xpath_con_file_usb_e_canali_aggiuntivi(self):
        q = regole.xpath("Security", 1, tutto=False, file=True, usb=True)
        self.assertIn("EventID=4663", q)
        self.assertIn("EventID=6416", q)
        self.assertLessEqual(q.count(" or "), 20)
        self.assertIn("EventID=307", regole.xpath("Microsoft-Windows-PrintService/Operational", 1, tutto=False))
        f = FonteLog(canali="Security,System", audit_stampe=True, audit_usb=True)
        self.assertEqual(len(f.lista_canali()), 4)


class IndaginiTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        from core.models import UserOnboarding

        self.admin = get_user_model().objects.create_user("admin.ind", password="pass-di-prova-123", is_staff=True,
                                                          is_superuser=True)
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.fonte = FonteLog.objects.create(nome="FS01", tipo="windows", ruolo="server", host="FS01")
        self.file = EventoRegistro.objects.create(quando=timezone.now(), categoria="file_eliminato", account="mrossi",
                                                  descrizione="Eliminato D:\\Dati\\disegno.dwg",
                                                  oggetto="D:\\Dati\\disegno.dwg", host="FS01", fonte_id=self.fonte.pk)
        EventoRegistro.objects.create(quando=timezone.now(), categoria="stampa", account="altro",
                                      descrizione="Stampate 3 pagine", quantita=3, host="PRINT01")

    def test_fonte_riservata_bloccata_senza_conferma(self):
        dati = {"azione": "fonte", "nome": "FS02", "tipo": "windows", "ruolo": "server", "host": "FS02",
                "canali": "Security", "eventi": "accessi", "silenzio_max_ore": 24, "attiva": "on", "audit_file": "modifiche"}
        r = self.client.post(reverse("security:registro_log_fonti"), dati)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(FonteLog.objects.filter(nome="FS02").exists())
        imp = Impostazioni.corrente()
        imp.controlli_lavoratori_ok = True
        imp.save()
        r = self.client.post(reverse("security:registro_log_fonti"), dati)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(FonteLog.objects.get(nome="FS02").audit_file, "modifiche")

    def test_eventi_riservati_solo_dentro_un_indagine(self):
        from core.models import AuditLog

        from .models import Indagine

        r = self.client.get(reverse("security:registro_log_eventi") + "?giorni=30")
        self.assertNotContains(r, "disegno.dwg")
        r = self.client.get(reverse("security:registro_log_evento", args=[self.file.pk]))
        self.assertEqual(r.status_code, 403)
        r = self.client.post(reverse("security:registro_log_indagini"), {
            "motivo": "Sospetto furto dei disegni del cliente segnalato dal responsabile tecnico",
            "account": "ESEMPIO\\mrossi", "dal": (timezone.localdate() - timedelta(days=7)).isoformat(),
            "al": timezone.localdate().isoformat()})
        self.assertEqual(r.status_code, 302)
        ind = Indagine.objects.get()
        r = self.client.get(reverse("security:registro_log_indagine", args=[ind.pk]))
        self.assertContains(r, "disegno.dwg")
        self.assertNotContains(r, "Stampate 3 pagine")  # altra persona
        r = self.client.get(reverse("security:registro_log_evento", args=[self.file.pk]) + f"?indagine={ind.pk}")
        self.assertEqual(r.status_code, 200)
        r = self.client.get(reverse("security:registro_log_indagine", args=[ind.pk]) + "?vista=file&export=csv")
        self.assertIn("disegno.dwg", r.content.decode("utf-8"))
        azioni = set(AuditLog.objects.filter(modulo="registro_log").values_list("azione", flat=True))
        self.assertTrue({"registro_log_indagine_aperta", "registro_log_indagine_consultata",
                         "registro_log_indagine_export"} <= azioni)
        self.client.post(reverse("security:registro_log_indagine", args=[ind.pk]), {"esito": "Nessuna sottrazione"})
        r = self.client.get(reverse("security:registro_log_evento", args=[self.file.pk]) + f"?indagine={ind.pk}")
        self.assertEqual(r.status_code, 403)

    def test_alert_file_a_raffica_e_usb_su_server(self):
        from security.models import SecurityAlert, SecurityCenterSetting

        from . import ciclo

        for chiave, valore, tipo in (("registro.alert.attivo", True, "bool"), ("registro.alert.file_massivi", True, "bool"),
                                     ("registro.alert.file_soglia", 20, "int"), ("registro.alert.usb_server", True, "bool")):
            SecurityCenterSetting.objects.update_or_create(key=chiave, defaults={"value": valore, "value_type": tipo,
                                                                                 "category": "avvisi"})
        EventoRegistro.objects.bulk_create([EventoRegistro(quando=timezone.now(), categoria="file_eliminato", account="mrossi",
                                                           descrizione=f"Eliminato D:\\Dati\\f{i}.dwg") for i in range(25)])
        EventoRegistro.objects.create(quando=timezone.now(), categoria="usb_collegato", host="FS01",
                                      fonte_id=self.fonte.pk, descrizione="Collegata Kingston")
        esito = ciclo.invia_al_soc()
        self.assertEqual(esito["eventi_soc"], 2)
        titoli = list(SecurityAlert.objects.values_list("title", flat=True))
        self.assertTrue(any("file eliminati in 10 minuti" in t for t in titoli))
        self.assertTrue(any("USB" in t for t in titoli))
        self.assertFalse(any(".dwg" in t for t in titoli))  # nessun dettaglio riservato nel SOC


class CambioCartellaTests(_ConArchivio):
    """Cartella dell'archivio cambiata: i file vanno nella nuova, il giorno in corso diventa un file solo."""

    def setUp(self):
        super().setUp()
        self.vecchia = Path(tempfile.mkdtemp(prefix="reglog-vecchia-"))

    def tearDown(self):
        shutil.rmtree(self.vecchia, ignore_errors=True)
        super().tearDown()

    def _scrivi(self, base, quante, inizio):
        s = archivio.Scrittore(base)
        ora = timezone.now()
        for i in range(quante):
            s.scrivi(1, {"id": 4624, "i": inizio + i}, ora)
        s.chiudi()

    def test_unione_del_giorno_e_spostamento_dei_giorni_chiusi(self):
        from core.models import SiteConfig

        from .raccoglitore import Raccoglitore

        oggi = timezone.localdate()
        self._scrivi(self.vecchia, 3, 0)   # scritte prima, nella cartella vecchia
        self._scrivi(self.tmp, 2, 100)     # poi nella nuova
        ieri = oggi - timedelta(days=1)
        vecchio_gz = archivio.percorso_gz(ieri, self.vecchia)
        vecchio_gz.parent.mkdir(parents=True, exist_ok=True)
        vecchio_gz.write_bytes(gzip.compress(b""))
        SiteConfig.objects.update_or_create(chiave=Raccoglitore.CHIAVE_CARTELLA, defaults={"valore": str(self.vecchia)})

        r = Raccoglitore()
        r.carica()
        esiti = dict(r.allinea_cartella())
        self.assertIn("unito", esiti.values())
        self.assertIn("spostato", esiti.values())
        p = archivio.percorso(oggi, self.tmp)
        righe = p.read_text(encoding="utf-8").splitlines()
        self.assertEqual([json.loads(x)["d"]["i"] for x in righe], [0, 1, 2, 100, 101])
        self.assertEqual(archivio.ricalcola(righe, oggi)["errore"], "")  # un'unica catena integra
        self.assertFalse(archivio.percorso(oggi, self.vecchia).exists())
        self.assertTrue(archivio.percorso_gz(ieri, self.tmp).exists())
        self.assertEqual(SiteConfig.get(Raccoglitore.CHIAVE_CARTELLA, ""), str(self.tmp))
        self.assertEqual(r.allinea_cartella(), [])  # già allineata: non rifà nulla

    def test_cambio_a_raccoglitore_acceso(self):
        from core.models import SiteConfig

        from .raccoglitore import Raccoglitore

        imp = Impostazioni.corrente()
        imp.cartella_archivio = str(self.vecchia)
        imp.save()
        r = Raccoglitore()
        r.carica()
        SiteConfig.objects.update_or_create(chiave=Raccoglitore.CHIAVE_CARTELLA, defaults={"valore": str(self.vecchia)})
        ora = timezone.now()
        r.coda.put(("syslog", None, b"<14>Oct 20 08:00:01 sw01 prima", "10.0.0.2", ora))
        r._fermo.set()
        r.ciclo_scrittore()
        self.assertTrue(archivio.percorso(timezone.localdate(), self.vecchia, "apparati").exists())
        imp.cartella_archivio = str(self.tmp)  # cambiata in Impostazioni mentre gira
        imp.save()
        r.carica()
        self.assertIsNotNone(r._nuova_cartella)
        r._fermo.clear()
        r.coda.put(("syslog", None, b"<14>Oct 20 08:00:02 sw01 dopo", "10.0.0.2", ora))
        r._fermo.set()
        r.ciclo_scrittore()
        righe = archivio.percorso(timezone.localdate(), self.tmp, "apparati").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(righe), 2)
        self.assertEqual(archivio.ricalcola(righe, timezone.localdate(), "apparati")["errore"], "")
        self.assertFalse(archivio.percorso(timezone.localdate(), self.vecchia, "apparati").exists())


class ManutenzioneAttivitaTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        from core.models import UserOnboarding

        self.admin = get_user_model().objects.create_user("admin.manut", password="pass-di-prova-123", is_staff=True,
                                                          is_superuser=True)
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)

    def test_pagine_e_misure(self):
        from . import spazio

        s = archivio.Scrittore(self.tmp)
        s.scrivi(1, {"id": 4624}, timezone.now())
        s.chiudi()
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", account="mrossi")
        db = spazio.database()
        self.assertEqual(db["eventi"], 1)
        self.assertIn("registro_log_eventoregistro", [x["nome"] for x in db["tabelle"]])
        arch = spazio.archivio_info()
        self.assertEqual(arch["file"], 1)
        self.assertIsNotNone(arch["oggi_mb"])
        for nome, parametri in (("registro_log_manutenzione", {}), ("registro_log_attivita", {}),
                                ("registro_log_attivita", {"vista": "consultazioni"}),
                                ("registro_log_attivita", {"vista": "modifiche"})):
            r = self.client.get(reverse(f"security:{nome}"), parametri)
            self.assertEqual(r.status_code, 200, (nome, parametri))
            self.assertNotIn("{#", r.content.decode())

    def test_operazioni_in_coda_e_esito(self):
        from . import spazio
        from .models import OperazioneManutenzione

        vecchio = EventoRegistro.objects.create(quando=timezone.now() - timedelta(days=100), categoria="accesso", account="a")
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", account="b")
        with mock.patch("django_q.tasks.async_task") as coda:
            r = self.client.post(reverse("security:registro_log_manutenzione"), {"azione": "alleggerisci", "mesi": "1"})
            self.assertEqual(r.status_code, 302)
            coda.assert_called_once()
            # una seconda uguale mentre la prima è in coda non parte
            self.client.post(reverse("security:registro_log_manutenzione"), {"azione": "alleggerisci", "mesi": "1"})
            self.assertEqual(coda.call_count, 1)
        op = OperazioneManutenzione.objects.get()
        self.assertEqual((op.stato, op.parametri), ("attesa", {"mesi": 1}))
        spazio.esegui_operazione(op.pk)
        op.refresh_from_db()
        self.assertEqual(op.stato, "ok")
        self.assertIn("Tolte dal catalogo 1 voci", op.esito)
        self.assertFalse(EventoRegistro.objects.filter(pk=vecchio.pk).exists())
        self.assertEqual(EventoRegistro.objects.count(), 1)
        # backup: senza database a parte non si fa, e lo dice
        with mock.patch("django_q.tasks.async_task"):
            b = spazio.avvia("backup_db", "admin.manut")
        spazio.esegui_operazione(b.pk)
        b.refresh_from_db()
        self.assertEqual(b.stato, "errore")
        self.assertIn("già nel backup del portale", b.esito)

    def test_chi_non_configura_non_avvia(self):
        from core.models import UserOnboarding

        u = get_user_model().objects.create_user("lettore.soc", password="pass-di-prova-123")
        UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
        self.client.force_login(u)
        with mock.patch("registro_log.views._puo_configurare", return_value=False), \
                mock.patch("security.permissions.soc_view_required", side_effect=lambda f: f):
            r = self.client.post(reverse("security:registro_log_manutenzione"), {"azione": "conservazione"})
        self.assertIn(r.status_code, (302, 403))
        from .models import OperazioneManutenzione

        self.assertFalse(OperazioneManutenzione.objects.exists())

    def test_diario_della_raccolta(self):
        from .ciclo import pulisci_diario
        from .models import AttivitaRaccolta
        from .raccoglitore import Raccoglitore
        from .sorgenti import windows

        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01")
        r = Raccoglitore()
        r.carica()
        letto = windows.EsitoCanale("Security", eventi=[{"id": 4624, "rec": 7, "dati": {}}], segnalibro=7)
        with mock.patch.object(windows, "leggi_canale", return_value=letto):
            r.leggi_fonte(dc)
        a = AttivitaRaccolta.objects.get(tipo="lettura")
        self.assertEqual((a.fonte_nome, a.sistema, a.righe, a.esito), ("DC01", "DC01", 2, "ok"))  # Security + System
        with mock.patch.object(windows, "leggi_canale", side_effect=windows.ErroreLettura("Accesso negato")):
            r.leggi_fonte(dc)
        self.assertTrue(AttivitaRaccolta.objects.filter(tipo="lettura", esito="errore", messaggio__icontains="Accesso negato").exists())
        AttivitaRaccolta.objects.create(tipo="avvio", quando=timezone.now() - timedelta(days=40))
        self.assertEqual(pulisci_diario(), 1)
        pagina = self.client.get(reverse("security:registro_log_attivita"), {"esito": "errore"})
        self.assertEqual(pagina.context["pagina"].paginator.count, 1)


class SpiegazioniTests(_ConArchivio):
    def test_ogni_categoria_ha_la_spiegazione(self):
        from . import spiegazioni

        for categoria in regole.CATEGORIE:
            s = spiegazioni.spiegazione(categoria)
            self.assertTrue(s["cosa"] and s["normale"] and s["fare"], categoria)
        for sezione in [""] + list(regole.SEZIONI):
            self.assertTrue(spiegazioni.SEZIONI_TESTO.get(sezione), sezione)

    def test_frase_e_campi_in_italiano(self):
        from . import spiegazioni

        ev = EventoRegistro(categoria="accesso", account="mrossi", ip_origine="10.0.0.51", host="DC01.esempio.local",
                            tipo_accesso="Accesso al dominio (Kerberos)", descrizione="Accesso al dominio")
        self.assertEqual(spiegazioni.frase(ev), "Accesso al dominio di mrossi dal PC 10.0.0.51 (registrato da DC01).")
        campi = {c["etichetta"]: c["valore"] for c in spiegazioni.campi_leggibili(
            {"id": 4625, "dati": {"TargetUserName": "mrossi", "LogonType": "10", "SubStatus": "0xC000006A",
                                  "IpAddress": "::ffff:10.0.0.5", "ProcessName": "C:\Windows\System32\svchost.exe"}})}
        self.assertEqual(campi["Tipo di accesso"], "Desktop remoto")
        self.assertEqual(campi["Motivo"], "password sbagliata")
        self.assertEqual(campi["Indirizzo di provenienza"], "10.0.0.5")
        self.assertEqual(campi["Programma"], "svchost.exe")
        kerb = {c["etichetta"]: c["valore"] for c in spiegazioni.campi_leggibili({"id": 4768, "dati": {"Status": "0x12"}})}
        self.assertIn("disabilitato", kerb["Esito"])

    def test_pagina_evento_spiega(self):
        from core.models import UserOnboarding

        u = get_user_model().objects.create_user("admin.spieg", password="pass-di-prova-123", is_staff=True, is_superuser=True)
        UserOnboarding.objects.update_or_create(user=u, defaults={"completed": True})
        self.client.force_login(u)
        s = archivio.Scrittore(self.tmp)
        giorno, n = s.scrivi(1, {"id": 4625, "dati": {"TargetUserName": "mrossi", "SubStatus": "0xC000006A", "LogonType": "3"}},
                             timezone.now())
        s.chiudi()
        ev = EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_fallito", esito="ko", account="mrossi",
                                           descrizione="Accesso non riuscito: password sbagliata", host="DC01",
                                           archivio_giorno=giorno, archivio_riga=n)
        testo = self.client.get(reverse("security:registro_log_evento", args=[ev.pk])).content.decode()
        self.assertIn("Tentativo di accesso non riuscito per mrossi", testo)
        self.assertIn("Quando è normale", testo)
        self.assertIn("password sbagliata", testo)
        self.assertIn("Tutti i campi tecnici di Windows", testo)


class CatalogoSilenziTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        from core.models import UserOnboarding

        self.admin = get_user_model().objects.create_user("admin.cat", password="pass-di-prova-123", is_staff=True,
                                                          is_superuser=True)
        UserOnboarding.objects.update_or_create(user=self.admin, defaults={"completed": True})
        self.client.force_login(self.admin)
        self.url = reverse("security:registro_log_eventi")
        ora = timezone.now()
        for i in range(5):  # account di servizio che entra con privilegi ogni ora: rumore
            EventoRegistro.objects.create(quando=ora - timedelta(minutes=10 * i), categoria="accesso_privilegiato",
                                          account="svc-qlik", host="DC01.esempio.local", privilegiato=True,
                                          descrizione="Accesso con privilegi di amministratore")
        EventoRegistro.objects.create(quando=ora, categoria="accesso_privilegiato", account="admin.it", host="DC01.esempio.local",
                                      privilegiato=True, descrizione="Accesso con privilegi di amministratore")
        EventoRegistro.objects.create(quando=ora, categoria="accesso", esito="ok", account="mrossi", host="PC-UFF12",
                                      descrizione="Accesso al dominio")
        EventoRegistro.objects.create(quando=ora, categoria="accesso_fallito", esito="ko", account="gverdi", host="DC01",
                                      descrizione="Accesso al dominio non riuscito: password sbagliata")

    def test_kpi_e_gruppi(self):
        r = self.client.get(self.url, {"giorni": "1"})
        conti = {v["a"].codice: v["n"] for v in r.context["archivi"]}
        self.assertEqual((conti["falliti"], conti["amministratori"]), (1, 6))
        gruppi = {(g["account"], g["n"]) for g in r.context["pagina"]}
        self.assertIn(("svc-qlik", 5), gruppi)
        dettaglio = self.client.get(self.url, {"giorni": "1", "righe": "tutte", "categoria": "accesso_privilegiato",
                                               "account": "svc-qlik", "host": "DC01.esempio.local"})
        self.assertEqual(dettaglio.context["pagina"].paginator.count, 5)

    def test_silenzia_nasconde_ovunque_e_si_toglie(self):
        from .models import RegolaSilenzio

        r = self.client.post(reverse("security:registro_log_silenzia"), {
            "categoria": "accesso_privilegiato", "account": "svc-qlik", "host": "DC01.esempio.local", "solo_account": "1",
            "solo_host": "1", "motivo": "servizio Qlik, previsto", "giorni": "30", "torna": self.url})
        self.assertEqual(r.status_code, 302)
        regola = RegolaSilenzio.objects.get()
        self.assertEqual((regola.account, regola.host), ("svc-qlik", "DC01"))  # nome breve: vale anche per il nome completo
        self.assertIsNotNone(regola.scade_il)
        pagina = self.client.get(self.url, {"giorni": "1"})
        self.assertNotIn("svc-qlik", [g["account"] for g in pagina.context["pagina"]])
        self.assertIn("admin.it", [g["account"] for g in pagina.context["pagina"]])  # stesso evento, altro account: resta
        self.assertEqual(pagina.context["n_silenziati"], 5)
        tutti = self.client.get(self.url, {"giorni": "1", "silenziati": "1"})
        self.assertTrue(any(g["silenziato"] for g in tutti.context["pagina"] if g["account"] == "svc-qlik"))
        regole_pagina = self.client.get(reverse("security:registro_log_silenzi"))
        self.assertEqual(regole_pagina.context["righe"][0]["nascosti"], 5)
        self.client.post(reverse("security:registro_log_silenzi"), {"id": regola.pk, "azione": "spegni"})
        self.assertIn("svc-qlik", [g["account"] for g in self.client.get(self.url, {"giorni": "1"}).context["pagina"]])

    def test_motivo_obbligatorio_e_niente_alert_per_i_silenziati(self):
        from . import silenzi
        from .models import RegolaSilenzio

        self.client.post(reverse("security:registro_log_silenzia"), {"categoria": "accesso_privilegiato", "motivo": "",
                                                                     "torna": self.url})
        self.assertFalse(RegolaSilenzio.objects.exists())
        silenzi.crea(categoria="accesso_privilegiato", account="svc-qlik", host="", testo="", motivo="previsto", giorni="",
                     utente="t")
        ev = EventoRegistro.objects.filter(account="svc-qlik").first()
        regole_s = silenzi.regole_in_vigore()
        self.assertTrue(silenzi.silenziato(regole_s, categoria=ev.categoria, account="ESEMPIO\\svc-qlik", host=ev.host,
                                           descrizione=ev.descrizione))
        self.assertEqual(silenzi.escludi(EventoRegistro.objects.all(), regole_s).filter(account="svc-qlik").count(), 0)


class RobustezzaTests(_ConArchivio):
    def test_scrittura_fallita_si_riprova_senza_perdere_ne_duplicare(self):
        from .raccoglitore import Raccoglitore

        fonte = FonteLog.objects.create(nome="DC01", tipo="windows", ruolo="dc", host="DC01")
        r = Raccoglitore()
        r.carica()
        vero = r.scrittore.scrivi
        chiamate = {"n": 0}

        def a_volte(*args, **kwargs):
            chiamate["n"] += 1
            if chiamate["n"] == 2:
                raise OSError("disco pieno")
            return vero(*args, **kwargs)

        ora = timezone.now()
        for rec in (1, 2, 3):
            r.coda.put(("windows", fonte.pk, {"id": 4634, "rec": rec, "dati": {}}, ora))
        r._fermo.set()
        with mock.patch.object(r.scrittore, "scrivi", side_effect=a_volte), mock.patch("registro_log.raccoglitore.time.sleep"):
            r.ciclo_scrittore()
        self.assertEqual(r.scrittore.n, 3)
        g = timezone.localdate(ora)
        p = archivio.percorso(g, flusso="accessi")  # 4634 senza account: flusso degli accessi
        righe = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([x["d"]["rec"] for x in righe], [1, 2, 3])
        self.assertEqual(archivio.ricalcola(p.read_text(encoding="utf-8").splitlines(), g, "accessi")["errore"], "")

    def test_pausa_dopo_errori_e_lettura_in_parallelo(self):
        from .raccoglitore import Raccoglitore, aggiorna_stato_fonte, pausa_dopo_errori

        self.assertEqual([pausa_dopo_errori(n).seconds // 60 for n in (1, 2, 3, 6, 9)], [1, 2, 4, 30, 30])
        rotta = FonteLog.objects.create(nome="SPENTO", tipo="windows", host="SPENTO")
        buona = FonteLog.objects.create(nome="DC01", tipo="windows", host="DC01")
        aggiorna_stato_fonte(rotta, ["Security: server non raggiungibile"])
        aggiorna_stato_fonte(rotta, ["Security: server non raggiungibile"])
        rotta.refresh_from_db()
        self.assertEqual(rotta.errori_consecutivi, 2)
        self.assertGreater(rotta.riprova_dopo, timezone.now())
        r = Raccoglitore()
        r.carica()
        lette = []
        with mock.patch.object(r, "leggi_fonte", side_effect=lambda f: lette.append(f.nome)):
            r.leggi_windows()
            r._lettori.shutdown(wait=True)
        self.assertEqual(lette, ["DC01"])  # quello in pausa non si interroga
        aggiorna_stato_fonte(rotta, [])
        rotta.refresh_from_db()
        self.assertEqual((rotta.errori_consecutivi, rotta.riprova_dopo, rotta.stato), (0, None, "ok"))
        self.assertTrue(buona.pk)

    def test_sigillo_anche_nell_audit_e_conservazione_a_blocchi(self):
        from core.models import AuditLog

        g = date(2026, 1, 3)
        s = archivio.Scrittore()
        s.scrivi(1, {"id": 1}, timezone.make_aware(datetime.combine(g, time(9, 0))))
        s.chiudi()
        sig = archivio.sigilla(g)
        ancora = AuditLog.objects.get(azione="registro_log_sigillo")
        self.assertEqual(ancora.dettaglio["hash_sigillo"], sig.hash_sigillo)
        EventoRegistro.objects.bulk_create([EventoRegistro(quando=timezone.make_aware(datetime(2025, 1, 1, 9)),
                                                           categoria="accesso") for _ in range(7)])
        esito = archivio.applica_conservazione(oggi=date(2026, 3, 1))
        self.assertEqual(esito["eventi_eliminati"], 7)

    def test_spazio_libero(self):
        self.assertGreater(archivio.spazio_libero_mb(self.tmp), 0)

    def test_scarto_orologio_syslog(self):
        from .raccoglitore import Raccoglitore

        esx = FonteLog.objects.create(nome="ESX01", tipo="syslog", indirizzi_ip="10.0.0.20")
        r = Raccoglitore()
        r.carica()
        ricevuto = timezone.now()
        dieci_minuti_fa = (ricevuto - timedelta(minutes=10)).astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        r.coda.put(("syslog", esx.pk, f"<38>{dieci_minuti_fa} esx01 hostd[1]: messaggio qualsiasi".encode(), "10.0.0.20", ricevuto))
        r._fermo.set()
        r.ciclo_scrittore()
        esx.refresh_from_db()
        self.assertAlmostEqual(esx.scarto_orologio_s, 600, delta=2)


class UxTests(PagineTests):
    def test_export_csv_eventi_e_precompilazione_nomina(self):
        from core.models import AuditLog

        r = self.client.get(reverse("security:registro_log_eventi") + "?giorni=7&export=csv")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("mrossi", r.content.decode("utf-8"))
        self.assertTrue(AuditLog.objects.filter(azione="registro_log_eventi_export").exists())
        AccountAD.objects.create(sam="adm.nuovo", nome="Admin Nuovo", gruppi_privilegiati=["Domain Admins"])
        r = self.client.get(reverse("security:registro_log_account"))
        self.assertContains(r, "Aggiungi la nomina")
        r = self.client.get(reverse("security:registro_log_ads") + "?account=adm.nuovo&nome=Admin+Nuovo")
        self.assertContains(r, 'value="adm.nuovo"')
        self.assertContains(r, "precompilata")

    def test_grafico_e_modulo_fonte_chiuso(self):
        r = self.client.get(reverse("security:registro_log"))
        self.assertContains(r, "Il registro è a norma?")
        self.assertEqual(r.content.decode().count('class="rl-controllo"'), 8)
        r = self.client.get(reverse("security:registro_log_fonti"))
        self.assertContains(r, 'id="nuova" style="margin-top:12px">')  # chiuso: c'è già una fonte
        r = self.client.get(reverse("security:registro_log_fonti") + "?nuova=1")
        self.assertContains(r, 'id="nuova" style="margin-top:12px" open>')


class BusinessLogTests(_ConArchivio):
    """Stesso funzionamento di BusinessLog: voci di controllo già presenti, cartelle, USB, PC del dominio."""

    def _f(self, mask, nome="D:\\Dati\\Progetti\\disegno.dwg", **extra):
        return {"id": 4663, "dati": {"SubjectUserName": "mrossi", "SubjectDomainName": "ESEMPIO", "ObjectType": "File",
                                     "ObjectName": nome, "AccessMask": mask, "ProcessName": "C:\\Windows\\explorer.exe",
                                     "SubjectLogonId": "0x3e7a1", **extra}}

    def test_letture_con_autorizzazioni_di_lettura_e_cartelle(self):
        # La voce di controllo di BusinessLog registra le aperture come READ_CONTROL (0x20000), non come 0x1.
        letto = regole.classifica_windows(self._f("0x20000"), livello_file="tutto")
        self.assertEqual((letto.categoria, letto.tipo_accesso), ("file_letto", "explorer.exe"))
        self.assertIsNone(regole.classifica_windows(self._f("0x20000"), livello_file="modifiche"))
        cartelle = regole.leggi_cartelle("D:\\Dati\\Progetti | letture, eliminazioni\nD:\\Dati")
        self.assertEqual(regole.classifica_windows(self._f("0x20000"), livello_file="modifiche", cartelle=cartelle).categoria,
                         "file_letto")  # la cartella chiede le letture anche se la fonte no
        self.assertIsNone(regole.classifica_windows(self._f("0x2"), livello_file="modifiche", cartelle=cartelle))
        self.assertEqual(regole.classifica_windows(self._f("0x2", nome="D:\\Dati\\Offerte\\a.xlsx"), livello_file="modifiche",
                                                   cartelle=cartelle).categoria, "file_modificato")  # vale il livello
        self.assertIsNone(regole.classifica_windows(self._f("0x10000", nome="E:\\Altro\\b.pdf"), livello_file="tutto",
                                                    cartelle=cartelle))  # fuori dalle cartelle sorvegliate
        self.assertEqual(regole.errori_cartelle("Progetti\nD:\\Dati | copie"), [
            "«Progetti»: serve il percorso sul file server, es. D:\\Dati\\Progetti.",
            "«copie»: dopo la barra si può scrivere letture, scritture, eliminazioni."])

    def test_file_su_chiavetta(self):
        nome = "\\Device\\HarddiskVolume7\\Progetti\\disegno.dwg"
        scritto = regole.classifica_windows(self._f("0x2", nome=nome), usb=True)
        self.assertEqual(scritto.categoria, "usb_file_scritto")
        self.assertIn("unità rimovibile 7: \\Progetti\\disegno.dwg", scritto.descrizione)
        self.assertEqual(regole.classifica_windows(self._f("0x10000", nome=nome), usb=True).categoria, "usb_file_eliminato")
        self.assertIsNone(regole.classifica_windows(self._f("0x2", nome=nome)))  # USB spento sulla fonte
        self.assertIsNone(regole.classifica_windows(self._f("0x2", nome="\\Device\\HarddiskVolume7\\"), usb=True))
        self.assertIn("usb_file_scritto", regole.CATEGORIE_RISERVATE)
        q = regole.xpath("Security", 1, tutto=False, usb=True)
        self.assertIn("EventID=4663", q)
        self.assertLessEqual(q.count(" or "), 20)

    def test_raccoglitori_autorizzati(self):
        acc = {"id": 4624, "dati": {"TargetUserName": "svc-blog", "LogonType": "3", "IpAddress": "10.0.0.9"}}
        self.assertIsNotNone(regole.classifica_windows(acc, {"svc-blog"}))
        self.assertIsNone(regole.classifica_windows(acc, {"svc-blog"}, raccoglitori={"svc-blog"}))
        pulito = {"id": 1102, "dati": {"SubjectUserName": "svc-blog", "SubjectDomainName": "ESEMPIO"}}
        self.assertEqual(regole.classifica_windows(pulito, raccoglitori={"svc-blog"}).categoria, "registro_svuotato")
        self.assertEqual(regole.classifica_windows(pulito).categoria, "registro_cancellato")
        imp = Impostazioni.corrente()
        imp.account_raccoglitori = "ESEMPIO\\svc-blog; svc-reg@esempio.local"
        self.assertEqual(imp.lista_raccoglitori(), {"svc-blog", "svc-reg"})

    def test_registro_svuotato_si_rilegge_da_capo(self):
        from .raccoglitore import nota_eventi_persi
        from .sorgenti import windows

        uno = evento_xml(4624, 3, {"TargetUserName": "mrossi", "LogonType": "10"})
        query = []

        def finto(args, timeout=0):
            if "/rd:true" in args:
                return f"<Events>{evento_xml(1102, 5, {})}</Events>"
            query.extend(a for a in args if a.startswith("/q:"))
            return f"<Events>{uno}</Events>"

        with mock.patch.object(windows, "esegui", side_effect=finto):
            esito = windows.leggi_canale("Security", "PC01", 900, tutto=False)
        self.assertTrue(esito.ricominciato)
        self.assertIn("EventRecordID > 0", query[0])
        self.assertEqual((esito.segnalibro, [e["rec"] for e in esito.eventi]), (5, [3]))
        self.assertIn("Cancella Registro", nota_eventi_persi("Security", esito))

    def test_file_server_dice_da_quale_pc(self):
        from defusedxml import ElementTree

        from .raccoglitore import Raccoglitore

        fs = FonteLog.objects.create(nome="FS01", tipo="windows", host="FS01", audit_file="modifiche")
        r = Raccoglitore()
        r.carica()
        ora = timezone.now()
        rete = regole.normalizza_windows(ElementTree.fromstring(evento_xml(
            4624, 10, {"TargetUserName": "mrossi", "LogonType": "3", "IpAddress": "10.0.0.51", "TargetLogonId": "0x3e7a1"},
            pc="FS01.esempio.local")))
        file_ = dict(self._f("0x2"), pc="FS01.esempio.local", canale="Security", rec=11)
        r.coda.put(("windows", fs.pk, rete, ora))
        r.coda.put(("windows", fs.pk, file_, ora))
        r._fermo.set()
        r.ciclo_scrittore()
        ev = EventoRegistro.objects.get(categoria="file_modificato")
        self.assertEqual((ev.ip_origine, ev.tipo_accesso), ("10.0.0.51", "explorer.exe"))

    def test_pc_del_dominio_da_ad_e_lettura(self):
        from . import ad
        from .models import Postazione
        from .raccoglitore import Raccoglitore
        from .sorgenti import windows

        FonteLog.objects.create(nome="FS01", tipo="windows", host="FS01.esempio.local")
        pc = FonteLog.objects.create(nome="PC", tipo="dominio", ruolo="pc", canali="Security", audit_usb=True)
        ora = timezone.now()
        esito = ad.applica_pc(pc, [
            {"name": "PC-UFF01", "dNSHostName": "PC-UFF01.esempio.local", "operatingSystem": "Windows 11 Pro",
             "lastLogonTimestamp": ora},
            {"name": "FS01", "operatingSystem": "Windows Server 2022", "lastLogonTimestamp": ora},
            {"name": "PC-VECCHIO", "operatingSystem": "Windows 10 Pro", "lastLogonTimestamp": ora - timedelta(days=200)},
        ], ora=ora)
        self.assertEqual((esito["pc"], esito["gia_fonti"], esito["non_usati"]), (1, 1, 1))
        p = Postazione.objects.get(nome="PC-UFF01")
        self.assertEqual(p.host, "PC-UFF01.esempio.local")
        r = Raccoglitore()
        r.carica()
        with mock.patch.object(windows, "acceso", return_value=False):
            r.leggi_pc(pc, p)
        p.refresh_from_db()
        self.assertEqual(p.stato, "spento")
        self.assertGreater(p.riprova_dopo, ora)
        letto = windows.EsitoCanale("Security", eventi=[{"id": 4624, "rec": 7, "dati": {}, "pc": "PC-UFF01"}], segnalibro=7)
        with mock.patch.object(windows, "acceso", return_value=True), \
                mock.patch.object(windows, "leggi_canale", return_value=letto) as leggi:
            r.leggi_pc(pc, p)
        self.assertTrue(leggi.call_args.kwargs["usb"])
        p.refresh_from_db()
        self.assertEqual(leggi.call_count, 2)  # Security + Partition/Diagnostic (USB acceso)
        self.assertEqual((p.stato, p.righe_oggi, p.errori_consecutivi), ("ok", 2, 0))
        r._fermo.set()
        r.ciclo_scrittore()
        p.refresh_from_db()
        self.assertEqual(p.segnalibri["Security"], 7)

    def test_pagina_dei_pc(self):
        from core.models import UserOnboarding

        from .models import Postazione

        admin = get_user_model().objects.create_user("admin.pc", password="pass-di-prova-123", is_superuser=True,
                                                     is_staff=True)
        UserOnboarding.objects.update_or_create(user=admin, defaults={"completed": True})
        self.client.force_login(admin)
        pc = FonteLog.objects.create(nome="PC", tipo="dominio", ruolo="pc")
        p = Postazione.objects.create(fonte_id=pc.pk, nome="PC-UFF01", stato="ok")
        url = reverse("security:registro_log_postazioni", args=[pc.pk])
        r = self.client.get(url)
        self.assertContains(r, "PC-UFF01")
        self.assertNotIn("{%", r.content.decode())
        self.client.post(url, {"azione": "escludi", "id": p.pk})
        p.refresh_from_db()
        self.assertTrue(p.esclusa)
        r = self.client.get(reverse("security:registro_log_fonti"))
        self.assertContains(r, f'href="{url}"')
