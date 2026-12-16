"""Salute delle letture: legge troppo poco, cosa fare per gli errori noti, account del portale, giri interrotti.
Dati sintetici."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from core.models import SiteConfig
from registro_log.ad import giorni_max_password
from registro_log.models import AccountAD
from security.models import SecurityLetturaLog
from security.services import letture, letture_salute as ls


def _impostazioni(**valori):
    from security.services import soc_settings

    vero = soc_settings.value
    chiavi = {k.replace("__", "."): v for k, v in valori.items()}
    return mock.patch.object(soc_settings, "value", side_effect=lambda k: chiavi[k] if k in chiavi else vero(k))


def _giro(codice, riepilogo, stato=SecurityLetturaLog.OK, minuti_fa=0):
    quando = timezone.now() - timedelta(minutes=minuti_fa)
    return SecurityLetturaLog.objects.create(codice=codice, stato=stato, riepilogo=riepilogo, avviata_il=quando, finita_il=quando)


class LeggePocoTests(TestCase):
    def test_valore_con_percorso_e_somma(self):
        r = {"dhcp": {"SRV-A": {"indirizzi": 30}, "SRV-B": {"indirizzi": 7}}, "dns": {"indirizzi": 114}}
        self.assertEqual(ls.valore(r, "dhcp.*.indirizzi"), 37)
        self.assertEqual(ls.valore(r, "dns.indirizzi"), 114)
        self.assertIsNone(ls.valore(r, "manca.qui"))

    def test_molto_meno_del_solito(self):
        for i in range(6):
            _giro("defender_software", {"pc": 64, "righe": 3300}, minuti_fa=100 - i)
        ultimo = _giro("defender_software", {"pc": 10, "righe": 3200})
        with _impostazioni(salute__poco__attivo=True, salute__poco__percento=50):
            bassi = ls.poco("defender_software", ultimo)
        self.assertEqual([(b["etichetta"], b["valore"], b["solito"]) for b in bassi], [("PC", 10, 64)])

    def test_pochi_giri_o_numeri_piccoli_non_dicono_niente(self):
        _giro("registro_ad", {"account": 130}, minuti_fa=5)
        ultimo = _giro("registro_ad", {"account": 0})
        with _impostazioni(salute__poco__attivo=True, salute__poco__percento=50):
            self.assertEqual(ls.poco("registro_ad", ultimo), [])  # solo un giro prima

    def test_avviso_una_volta_e_tornata_normale(self):
        for i in range(5):
            _giro("intune", {"letti": 60}, minuti_fa=100 - i)
        basso = _giro("intune", {"letti": 5}, minuti_fa=10)
        with _impostazioni(letture__avviso__telegram=True, salute__poco__attivo=True, salute__poco__percento=50), \
                mock.patch("security.services.letture._telegram") as tg:
            self.assertEqual(ls.controlla("intune", basso), "poco")
            self.assertEqual(ls.controlla("intune", basso), "")
            self.assertEqual(ls.controlla("intune", _giro("intune", {"letti": 61})), "normale")
        self.assertEqual(tg.call_count, 2)
        self.assertIn("molti meno dati del solito", tg.call_args_list[0].args[0])


class ConsiglioTests(TestCase):
    def test_ldap_password_cambiata(self):
        msg = ("RuntimeError: Accesso LDAP non riuscito con l'account di servizio del portale: {'result': 49, 'description': "
               "'invalidCredentials', 'message': '80090308: LdapErr: DSID-0C09045E, comment: AcceptSecurityContext error, data 52e, v3839'}")
        self.assertIn("/admin-portale/ldap/", ls.consiglio("registro_ad", msg))

    def test_dhcp_spostato_e_dns_senza_zona(self):
        self.assertIn("SRV-DEMO non risponde come server DHCP",
                      ls.consiglio("rete_windows", "DHCP SRV-DEMO: Errore di PowerShell: Get-DhcpServerv4Scope : Impossibile "
                                                   "recuperare la versione del server DHCP SRV-DEMO."))
        self.assertIn("non ha la zona", ls.consiglio("rete_windows", "DNS SRV-DEMO: Errore: Impossibile recuperare le informazioni "
                                                                     "sulla zona per demo.local nel server SRV-DEMO"))

    def test_veeam_e_nvd(self):
        self.assertIn("9419", ls.consiglio("veeam", "Server Veeam non raggiungibile (ConnectTimeout): controlla indirizzo e porta 9419."))
        with mock.patch("security.services.cve_feeds.nvd_api_key", return_value=""):
            self.assertIn("API key NVD", ls.consiglio("cve", "budget di tempo esaurito: il resto al prossimo giro"))
        self.assertEqual(ls.consiglio("caselle", "errore qualsiasi"), "")


@override_settings(LDAP_SERVICE_USER="svc-demo@demo.local")
class AccountPortaleTests(TestCase):
    def test_password_in_scadenza_e_non_scade(self):
        SiteConfig.set(ls.CHIAVE_DURATA_PASSWORD, "90")
        AccountAD.objects.create(sam="svc-demo", password_cambiata_il=timezone.now() - timedelta(days=80))
        AccountAD.objects.create(sam="hub-demo", password_non_scade=True)
        with _impostazioni(salute__account__giorni=15, salute__account__altri="hub-demo"), \
                mock.patch("getpass.getuser", return_value="SYSTEM"):
            righe = {r["sam"]: r for r in ls.account_portale()}
        self.assertEqual(righe["svc-demo"]["stato"], "in_scadenza")
        self.assertEqual(righe["hub-demo"]["stato"], "ok")
        self.assertIn("non scade", righe["hub-demo"]["testo"])

    def test_avviso_account_una_volta(self):
        AccountAD.objects.create(sam="svc-demo", abilitato=False)
        with _impostazioni(salute__account__giorni=15, salute__account__altri=""), \
                mock.patch("getpass.getuser", return_value="SYSTEM"), mock.patch("security.services.letture._telegram") as tg:
            self.assertEqual(ls.avvisa_account(), ["svc-demo"])
            self.assertEqual(ls.avvisa_account(), [])
        self.assertIn("disattivato", tg.call_args.args[0])

    def test_durata_password_da_ad(self):
        self.assertEqual(giorni_max_password(-77760000000000), 90)
        self.assertEqual(giorni_max_password(timedelta(days=-42)), 42)
        self.assertIsNone(giorni_max_password(-9223372036854775808))
        self.assertIsNone(giorni_max_password(0))


class InterrottiTests(TestCase):
    def test_giro_rimasto_in_corso_diventa_interrotto(self):
        vecchio = SecurityLetturaLog.objects.create(codice="defender_vuln", stato=SecurityLetturaLog.IN_CORSO,
                                                    avviata_il=timezone.now() - timedelta(hours=3))
        recente = SecurityLetturaLog.objects.create(codice="defender_vuln", stato=SecurityLetturaLog.IN_CORSO,
                                                    avviata_il=timezone.now() - timedelta(minutes=5))
        self.assertEqual(letture.chiudi_interrotti("defender_vuln"), 1)
        vecchio.refresh_from_db()
        recente.refresh_from_db()
        self.assertEqual(vecchio.stato, SecurityLetturaLog.ERRORE)
        self.assertEqual(vecchio.finita_il, vecchio.avviata_il)
        self.assertIn("Interrotta", vecchio.messaggio)
        self.assertEqual(recente.stato, SecurityLetturaLog.IN_CORSO)


class VeeamConfrontoTests(TestCase):
    def test_conta_solo_i_report_veeam(self):
        from security.models import BackupJobRecord, SecuritySource
        from security.services import veeam_api

        api = veeam_api.veeam_source()
        mail, _ = SecuritySource.objects.get_or_create(name="Casella backup demo", defaults={"vendor": "mailbox"})
        ora = timezone.now() - timedelta(days=1)
        for i in range(30):
            BackupJobRecord.objects.create(source=mail, job_name=f"BCK-DEMO-{i}", status="completed", started_at=ora,
                                           dedup_hash=f"syn-{i}", payload={"vendor": "synology"})
        _giro("veeam", {"sessioni_lette": 0})
        self.assertIsNone(ls.veeam_confronto())  # Synology non conta
        for i in range(25):
            BackupJobRecord.objects.create(source=mail, job_name="Replication DEMO", status="completed", started_at=ora,
                                           dedup_hash=f"vee-{i}", payload={"vendor": "veeam"})
        self.assertEqual(ls.veeam_confronto()["da_mail"], 25)
        self.assertNotEqual(api.pk, mail.pk)
