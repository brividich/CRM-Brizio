"""Test delle fonti e degli eventi nuovi (PROGETTO.md §4, R13, R14).

Solo dati sintetici: account, host, indirizzi (192.0.2.x, 198.51.100.x, 203.0.113.x) e righe di log inventati,
scritti come li scrivono gli apparati veri.
"""
from __future__ import annotations

import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from defusedxml import ElementTree
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from . import ciclo, esterni, flussi, orologi, regole, sezioni
from .models import (
    AccountAD,
    AmministratoreSistema,
    EventoRegistro,
    FonteLog,
    Impostazioni,
    PaeseAccesso,
    RigaEsterna,
)
from .tests import evento_xml

ERRORE_KW = "0x8010000000000000"
OK_KW = "0x8020000000000000"


def _win(eid, kw=OK_KW, canale="Security", prov="Microsoft-Windows-Security-Auditing", **dati):
    return {"id": eid, "kw": kw, "canale": canale, "prov": prov, "dati": dati, "t": "2026-11-20T08:00:00Z"}


def _imposta(**valori):
    from security.models import SecurityCenterSetting

    for chiave, valore in valori.items():
        tipo = "bool" if isinstance(valore, bool) else "int" if isinstance(valore, int) else "string"
        SecurityCenterSetting.objects.update_or_create(key=chiave.replace("__", "."),
                                                       defaults={"value": valore, "value_type": tipo, "category": "avvisi"})


# ── XPath: Event ID nuovi ─────────────────────────────────────────────────────


class XpathTests(TestCase):
    def test_eventi_nuovi_nella_query(self):
        q = regole.xpath("Security", 1, tutto=False)
        self.assertIn("(EventID >= 5136 and EventID <= 5137)", q)
        self.assertIn("EventID=5141", q)
        self.assertIn("(EventID >= 4738 and EventID <= 4740)", q)  # 4739 criteri del dominio
        self.assertIn(f"(EventID=5145 and band(Keywords,{regole.KEYWORD_ERRORE}))", q)  # solo gli errori
        self.assertNotIn("4769", q)  # Kerberos dei servizi: spento di serie
        self.assertNotIn("5140", q)  # aperture di share riuscite: mai

    def test_kerberos_solo_errori_e_sotto_il_limite(self):
        q = regole.xpath("Security", 1, tutto=False, file=True, usb=True, kerberos=True)
        self.assertIn(f"(EventID=4769 and band(Keywords,{regole.KEYWORD_ERRORE}))", q)
        self.assertLessEqual(q.count(" or "), 20)

    def test_application_solo_sql_server(self):
        q = regole.xpath("Application", 1, tutto=False)
        self.assertIn("EventID=18456", q)
        self.assertIn("EventID=33205", q)
        self.assertIn("(EventID >= 18453 and EventID <= 18454)", q)
        self.assertNotIn("band(", q)

    def test_canale_application_acceso_per_fonte(self):
        f = FonteLog(canali="Security,System", audit_sql=True)
        self.assertEqual(f.lista_canali(), ["Security", "System", "Application"])
        self.assertEqual(FonteLog(canali="Security,System").lista_canali(), ["Security", "System"])

    def test_lettura_passa_kerberos_alla_query(self):
        from .sorgenti import windows

        with mock.patch.object(windows, "ultimo_record", return_value=10), \
                mock.patch.object(windows, "record_piu_vecchio", return_value=1), \
                mock.patch.object(windows, "esegui", return_value="") as esegui:
            windows.leggi_canale("Security", "DC01", 5, tutto=False, kerberos=True)
        self.assertIn("EventID=4769", " ".join(esegui.call_args[0][0]))

    def test_versione_regole_alzata(self):
        self.assertGreaterEqual(regole.VERSIONE_REGOLE, 7)


# ── Windows: share negate, Active Directory, credenziali, Kerberos ───────────


class WindowsNuoviTests(TestCase):
    def test_share_negata_solo_errore(self):
        dati = dict(SubjectUserName="mrossi", SubjectDomainName="ESEMPIO", ShareName="\\\\*\\Progetti",
                    RelativeTargetName="Cliente-X\\disegno.dwg", AccessMask="0x2", IpAddress="192.0.2.15",
                    ObjectType="File")
        idx = regole.classifica_windows(_win(5145, kw=ERRORE_KW, **dati))
        self.assertEqual((idx.categoria, idx.esito, idx.account), ("share_negata", "ko", "mrossi"))
        self.assertEqual(idx.oggetto, "\\\\*\\Progetti")
        self.assertEqual(idx.ip_origine, "192.0.2.15")
        self.assertEqual(idx.tipo_accesso, "scrivere")
        self.assertIn("Cliente-X\\disegno.dwg", idx.descrizione)
        self.assertIsNone(regole.classifica_windows(_win(5145, kw=OK_KW, **dati)))  # riuscito: mai nel catalogo
        self.assertIsNone(regole.classifica_windows(_win(5145, kw=ERRORE_KW, **dict(dati, SubjectUserName="PC01$"))))
        self.assertEqual(flussi.classifica(_win(5145, kw=ERRORE_KW, **dati), idx, set(), syslog=False), flussi.ACCESSI)
        self.assertEqual(flussi.classifica(_win(5145, kw=ERRORE_KW, **dati), idx, {"mrossi"}, syslog=False), flussi.ADS)

    def test_share_negata_da_xml_vero(self):
        xml = evento_xml(5145, 77, {"SubjectUserName": "lbianchi", "SubjectDomainName": "ESEMPIO",
                                    "ShareName": "\\\\*\\Amministrazione", "RelativeTargetName": "Paghe",
                                    "AccessMask": "0x1", "IpAddress": "192.0.2.40"}, pc="FS01.esempio.local")
        xml = xml.replace("</Computer>", "</Computer><Keywords>0x8010000000000000</Keywords>")
        d = regole.normalizza_windows(ElementTree.fromstring(xml))
        idx = regole.classifica_windows(d)
        self.assertEqual(idx.categoria, "share_negata")
        self.assertEqual(idx.tipo_accesso, "leggere")

    def test_oggetti_ad_e_gpo(self):
        gpo = regole.classifica_windows(_win(5136, SubjectUserName="admin.it", SubjectDomainName="ESEMPIO",
                                             ObjectDN="CN={0000-1111},CN=Policies,CN=System,DC=esempio,DC=local",
                                             ObjectClass="groupPolicyContainer", AttributeLDAPDisplayName="versionNumber"))
        self.assertEqual(gpo.categoria, "gpo_modificata")
        self.assertIn("versionNumber", gpo.descrizione)
        utente = regole.classifica_windows(_win(5137, SubjectUserName="admin.it", ObjectDN="CN=Nuovo Utente,OU=Uffici,DC=esempio,DC=local",
                                                ObjectClass="user"))
        self.assertEqual((utente.categoria, utente.account_target), ("oggetto_ad", "Nuovo Utente"))
        self.assertIn("creato", utente.descrizione)
        tolto = regole.classifica_windows(_win(5141, SubjectUserName="admin.it", ObjectDN="OU=Vecchia,DC=esempio,DC=local",
                                               ObjectClass="organizationalUnit"))
        self.assertIn("eliminato", tolto.descrizione)
        self.assertIsNone(regole.classifica_windows(_win(5136, SubjectUserName="DC01$", ObjectDN="CN=x", ObjectClass="user")))
        self.assertEqual(flussi.classifica(_win(5137), utente, set(), syslog=False), flussi.ADS)

    def test_criteri_del_dominio(self):
        idx = regole.classifica_windows(_win(4739, SubjectUserName="admin.it", SubjectDomainName="ESEMPIO",
                                             DomainPolicyChanged="Password Policy", MinPasswordLength="8", LockoutThreshold="-"))
        self.assertEqual((idx.categoria, idx.gravita), ("criteri_dominio", "high"))
        self.assertIn("MinPasswordLength", idx.descrizione)
        self.assertNotIn("LockoutThreshold", idx.descrizione)
        self.assertIsNone(regole.classifica_windows(_win(4739, SubjectUserName="DC01$", DomainPolicyChanged="Lockout Policy")))

    def test_credenziali_esplicite_solo_se_privilegiate(self):
        d = _win(4648, SubjectUserName="mrossi", SubjectDomainName="ESEMPIO", TargetUserName="adm-mrossi",
                 TargetDomainName="ESEMPIO", TargetServerName="SRV01", ProcessName="C:\\Windows\\System32\\runas.exe",
                 IpAddress="-")
        idx = regole.classifica_windows(d, {"adm-mrossi"})
        self.assertEqual((idx.categoria, idx.account, idx.account_target), ("credenziali_esplicite", "adm-mrossi", "mrossi"))
        self.assertIn("runas.exe", idx.descrizione)
        self.assertEqual(flussi.classifica(d, idx, {"adm-mrossi"}, syslog=False), flussi.ADS)
        self.assertIsNone(regole.classifica_windows(d, set()))  # destinatario non privilegiato: solo archivio
        stesso = _win(4648, SubjectUserName="adm-mrossi", TargetUserName="adm-mrossi", TargetServerName="SRV01")
        self.assertIsNone(regole.classifica_windows(stesso, {"adm-mrossi"}))
        sistema = _win(4648, SubjectUserName="SRV01$", TargetUserName="adm-mrossi")
        self.assertIsNone(regole.classifica_windows(sistema, {"adm-mrossi"}))

    def test_kerberos_dei_servizi_solo_con_interruttore(self):
        d = _win(4769, kw=ERRORE_KW, TargetUserName="mrossi@ESEMPIO.LOCAL", ServiceName="MSSQLSvc/sql01", Status="0x18",
                 IpAddress="::ffff:192.0.2.7")
        self.assertIsNone(regole.classifica_windows(d))
        idx = regole.classifica_windows(d, kerberos_servizi=True)
        self.assertEqual((idx.categoria, idx.esito, idx.ip_origine), ("accesso_fallito", "ko", "192.0.2.7"))
        self.assertIn("password sbagliata", idx.descrizione)
        scaduto = _win(4769, kw=ERRORE_KW, TargetUserName="mrossi@ESEMPIO.LOCAL", Status="0x20")
        self.assertIsNone(regole.classifica_windows(scaduto, kerberos_servizi=True))


class SqlServerTests(TestCase):
    def _sql(self, eid, **dati):
        return {"id": eid, "canale": "Application", "prov": "MSSQLSERVER", "dati": dati}

    def test_accesso_fallito_con_motivo(self):
        d = self._sql(18456, _0="sa", _1="Reason: Password did not match that for the login provided.",
                      _2="[CLIENT: 192.0.2.30]")
        idx = regole.classifica_windows(d)
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso_fallito", "sa", "192.0.2.30"))
        self.assertIn("password sbagliata", idx.descrizione)
        self.assertEqual(flussi.classifica(d, idx, set(), syslog=False), flussi.ADS)  # sa è sysadmin
        app = self._sql(18456, _0="gestionale_app", _1="Reason: Could not find a login matching the name provided.",
                        _2="[CLIENT: 192.0.2.31]")
        idx_app = regole.classifica_windows(app)
        self.assertIn("utente inesistente", idx_app.descrizione)
        self.assertEqual(flussi.classifica(app, idx_app, set(), syslog=False), flussi.ACCESSI)

    def test_accessi_riusciti_solo_degli_amministratori(self):
        testo = "Login succeeded for user 'gestionale_app'. Connection made using SQL Server authentication. [CLIENT: 192.0.2.32]"
        self.assertIsNone(regole.classifica_windows(self._sql(18454, _0="gestionale_app", _1=testo)))
        sa = regole.classifica_windows(self._sql(18454, _0="sa", _1="[CLIENT: 192.0.2.33]"))
        self.assertEqual((sa.categoria, sa.amministrativo), ("accesso", True))
        istanza = {"id": 18456, "canale": "Application", "prov": "MSSQL$GESTIONALE",
                   "dati": {"_0": "ESEMPIO\\adm-sql", "_1": "Reason: Login is disabled.", "_2": "[CLIENT: <local machine>]"}}
        self.assertIn("account disabilitato", regole.classifica_windows(istanza, {"adm-sql"}).descrizione)

    def test_sql_server_audit(self):
        testo = ("Audit event: event_time:2026-11-20 08:00:00.0000000\nsequence_number:1\naction_id:APRL\nsucceeded:true\n"
                 "server_principal_name:ESEMPIO\\adm-sql\ntarget_server_principal_name:ESEMPIO\\nuovo.dba\n"
                 "object_name:sysadmin\nstatement:ALTER SERVER ROLE [sysadmin] ADD MEMBER [ESEMPIO\\nuovo.dba]\n")
        idx = regole.classifica_windows(self._sql(33205, _0=testo))
        self.assertEqual((idx.categoria, idx.gravita), ("gruppo_privilegiato", "high"))
        self.assertEqual(idx.account, "ESEMPIO\\adm-sql")
        self.assertIn("nuovo.dba", idx.account_target)
        login = testo.replace("action_id:APRL", "action_id:LGIS")
        self.assertIsNone(regole.classifica_windows(self._sql(33205, _0=login)))  # utente qualsiasi: solo archivio
        self.assertEqual(regole.classifica_windows(self._sql(33205, _0=login), {"adm-sql"}).categoria, "accesso")
        self.assertIsNone(regole.classifica_windows({"id": 1000, "canale": "Application", "prov": "Altro", "dati": {}}))


# ── Syslog: regole dedicate su righe realistiche ─────────────────────────────


class SyslogDedicateTests(TestCase):
    def _c(self, riga: bytes, ip="198.51.100.10"):
        d = regole.parse_syslog(riga, ip)
        idx = regole.classifica_syslog(d)
        return d, idx

    def _ads(self, d, idx):
        self.assertEqual(flussi.classifica(d, idx, set(), syslog=True), flussi.ADS)

    def test_synology_dsm(self):
        d, idx = self._c(b"<14>1 2026-11-20T08:00:00+01:00 NAS01 Connection - - - User [admin.nas] from [192.0.2.21] "
                         b"signed in to [DSM] successfully via [password].")
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "admin.nas", "192.0.2.21"))
        self.assertIn("DSM", idx.descrizione)
        self._ads(d, idx)
        d, idx = self._c(b"<12>1 2026-11-20T08:01:00+01:00 NAS01 Connection - - - User [admin.nas] from [192.0.2.22] "
                         b"failed to sign in to [DSM] via [password] due to authorization failure.")
        self.assertEqual((idx.categoria, idx.esito), ("accesso_fallito", "ko"))
        _d, idx = self._c(b"<14>1 2026-11-20T08:02:00+01:00 NAS01 Connection - - - User [admin.nas] from [192.0.2.21] "
                          b"logged out the server via [DSM].")
        self.assertEqual(idx.categoria, "uscita")
        _d, idx = self._c(b"<12>1 2026-11-20T08:03:00+01:00 NAS01 Connection - - - Host [203.0.113.9] was blocked via [SSH].")
        self.assertEqual((idx.categoria, idx.ip_origine), ("accesso_fallito", "203.0.113.9"))
        d, idx = self._c(b"<14>1 2026-11-20T08:04:00+01:00 NAS01 System - - - User [admin.nas] created shared folder [Progetti].")
        self.assertEqual((idx.categoria, idx.account), ("configurazione", "admin.nas"))
        self.assertIn("shared folder [Progetti]", idx.descrizione)
        self._ads(d, idx)

    def test_watchguard_firebox(self):
        d, idx = self._c(b'<134>Nov 20 08:00:00 FB01 admd[1234]: msg_id="3E00-0002" Management user admin@Firebox-DB '
                         b"from 192.0.2.50 logged in via Web UI")
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "admin", "192.0.2.50"))
        self.assertIn("Web UI", idx.descrizione)
        self._ads(d, idx)
        _d, idx = self._c(b'<132>Nov 20 08:01:00 FB01 admd[1234]: msg_id="3E00-0004" Management user admin@Firebox-DB '
                          b"from 203.0.113.5 log in attempt was rejected - Invalid credentials.")
        self.assertEqual((idx.categoria, idx.esito), ("accesso_fallito", "ko"))  # prima della regola «log in»
        _d, idx = self._c(b'<134>Nov 20 08:02:00 FB01 admd[1234]: msg_id="3E00-0003" Management user admin@Firebox-DB '
                          b"from 192.0.2.50 logged out")
        self.assertEqual(idx.categoria, "uscita")
        _d, idx = self._c(b"<134>Nov 20 08:03:00 FB01 admd[1234]: Policy configuration saved by admin@Firebox-DB from 192.0.2.50")
        self.assertEqual((idx.categoria, idx.account), ("configurazione", "admin"))
        # utenti autenticati (VPN, portale): restano accessi normali
        d, idx = self._c(b"<134>Nov 20 08:04:00 FB01 sessiond[99]: Authentication of SSLVPN user [mrossi@Firebox-DB] "
                         b"from 203.0.113.20 was accepted")
        self.assertFalse(idx.amministrativo)
        self.assertEqual(flussi.classifica(d, idx, set(), syslog=True), flussi.ACCESSI)

    def test_vcenter(self):
        riga = (b'<14>1 2026-11-20T08:00:00Z vcsa01 vmware-sts - - - {"user":"administrator@vsphere.local",'
                b'"client":"192.0.2.60","timestamp":"11/20/2026 08:00:00 UTC","description":"User administrator@vsphere.local'
                b'@192.0.2.60 logged in with response code 200","eventSeverity":"INFO","type":"com.vmware.sso.LoginSuccess"}')
        d, idx = self._c(riga)
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "administrator@vsphere.local", "192.0.2.60"))
        self._ads(d, idx)
        _d, idx = self._c(riga.replace(b"LoginSuccess", b"LoginFailure"))
        self.assertEqual(idx.categoria, "accesso_fallito")
        _d, idx = self._c(b"<13>1 2026-11-20T08:01:00Z vcsa01 vpxd - - - Failed to login user root@203.0.113.7: "
                          b"vim.fault.InvalidLogin")
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso_fallito", "root", "203.0.113.7"))
        _d, idx = self._c(b"<14>1 2026-11-20T08:02:00Z vcsa01 vpxd - - - Event [5501] [1-1] [2026-11-20T08:02:00Z] "
                          b"[vim.event.PermissionAddedEvent] [info] [VSPHERE.LOCAL\\admin.vc] [Datacenter] [5501] "
                          b"[Permission created for nuovo.utente on Datacenter, role is Admin, propagation is Enabled]")
        self.assertEqual((idx.categoria, idx.account), ("configurazione", "VSPHERE.LOCAL\\admin.vc"))
        self.assertIn("PermissionAdded", idx.descrizione)

    def test_ilo_e_idrac(self):
        d, idx = self._c(b"<14>Nov 20 08:00:00 ILO-SRV01 ILO5: Browser login: Administrator - 192.0.2.70(pc-it.esempio.local).")
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "Administrator", "192.0.2.70"))
        self.assertIn("iLO", idx.descrizione)
        self._ads(d, idx)
        _d, idx = self._c(b"<14>Nov 20 08:05:00 ILO-SRV01 ILO5: Browser logout: Administrator - 192.0.2.70(pc-it.esempio.local).")
        self.assertEqual(idx.categoria, "uscita")
        _d, idx = self._c(b"<12>Nov 20 08:06:00 ILO-SRV01 ILO5: Failed Browser login - IP Address: 203.0.113.11.")
        self.assertEqual((idx.categoria, idx.ip_origine), ("accesso_fallito", "203.0.113.11"))
        d, idx = self._c(b"<14>Nov 20 08:07:00 idrac-srv02 Severity: Informational, Category: Audit, MessageID: USR0030, "
                         b"Message: Successfully logged in using root, from 192.0.2.71 and GUI.")
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("accesso", "root", "192.0.2.71"))
        self.assertIn("iDRAC", idx.descrizione)
        self._ads(d, idx)
        _d, idx = self._c(b"<12>Nov 20 08:08:00 idrac-srv02 Severity: Warning, Category: Audit, MessageID: USR0031, "
                          b"Message: Unable to log in for root from 203.0.113.12 using GUI.")
        self.assertEqual((idx.categoria, idx.esito), ("accesso_fallito", "ko"))
        _d, idx = self._c(b"<14>Nov 20 08:09:00 idrac-srv02 Severity: Informational, Category: Audit, MessageID: USR0032, "
                          b"Message: The session for root from 192.0.2.71 using GUI is logged off.")
        self.assertEqual(idx.categoria, "uscita")

    def test_ssh_linux_resta_generico(self):
        d, idx = self._c(b"<38>Nov 20 08:00:00 lnx01 sshd[1]: Accepted publickey for operatore from 192.0.2.80 port 1 ssh2")
        self.assertFalse(idx.amministrativo)
        self.assertEqual(flussi.classifica(d, idx, set(), syslog=True), flussi.ACCESSI)


# ── Microsoft 365 / Entra ID ─────────────────────────────────────────────────


def _audit(i, attivita="Add member to role", categoria="RoleManagement", **extra):
    return {"id": f"aud-{i}", "activityDisplayName": attivita, "category": categoria, "result": "success",
            "activityDateTime": "2026-11-20T08:00:00Z",
            "initiatedBy": {"user": {"userPrincipalName": "admin.m365@esempio.onmicrosoft.com"}},
            "targetResources": [{"userPrincipalName": "utente.prova@esempio.it",
                                 "modifiedProperties": [{"displayName": "Role.DisplayName", "newValue": "\"Global Administrator\""}]}],
            **extra}


def _accesso(i, upn="utente.prova@esempio.it", errore=0, paese="IT", quando="2026-11-20T08:00:00Z"):
    return {"id": f"sig-{i}", "userPrincipalName": upn, "createdDateTime": quando, "appDisplayName": "Office 365",
            "clientAppUsed": "Browser", "ipAddress": "203.0.113.30", "status": {"errorCode": errore, "failureReason": "x"},
            "location": {"countryOrRegion": paese, "city": "Citta Prova"}}


class _ConFonti(TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="reglog-nuove-"))
        imp = Impostazioni.corrente()
        imp.attivo = True
        imp.cartella_archivio = str(self.tmp)
        imp.save()
        self.m365 = FonteLog.objects.create(nome="Microsoft 365", tipo=FonteLog.TIPO_M365, ruolo="altro", silenzio_max_ore=0)
        self.hub = FonteLog.objects.create(nome="NOVICROM HUB", tipo=FonteLog.TIPO_HUB, ruolo="altro", silenzio_max_ore=0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Microsoft365Tests(_ConFonti):
    def test_audit_amministrativo_in_coda_senza_doppioni(self):
        righe = [_audit(1), _audit(2, "Update user", "UserManagement"), _audit(3, "Sign-in activity", "SignInLogs")]
        self.assertEqual(esterni.da_entra_audit(righe), 2)
        self.assertEqual(esterni.da_entra_audit(righe), 0)  # stessa lettura (sovrapposizione del cursore)
        r = RigaEsterna.objects.get(chiave="m365a|aud-1")
        self.assertEqual(r.fonte_id, self.m365.pk)
        self.assertEqual(r.dati["proprieta"], ["Role.DisplayName"])
        self.assertNotIn("Global Administrator", str(r.dati))  # solo i nomi dei campi, mai i valori
        self.m365.refresh_from_db()
        self.assertEqual(self.m365.stato, FonteLog.STATO_OK)

    def test_senza_fonte_attiva_niente(self):
        FonteLog.objects.filter(pk=self.m365.pk).update(attiva=False)
        self.assertEqual(esterni.da_entra_audit([_audit(1)]), 0)
        self.assertEqual(esterni.da_entra_accessi([_accesso(1, errore=50126)], set()), 0)

    def test_accessi_falliti_admin_e_paese_nuovo(self):
        righe = [
            _accesso(1, errore=50126),  # fallito → sì
            _accesso(2, errore=50074),  # MFA chiesta: non è un fallimento
            _accesso(3, paese="IT", quando="2026-11-20T08:01:00Z"),  # primo Paese dell'account: base, non nuovo
            _accesso(4, paese="IT", quando="2026-11-20T08:02:00Z"),
            _accesso(5, upn="admin.m365@esempio.onmicrosoft.com", quando="2026-11-20T08:03:00Z"),  # amministratore → sì
        ]
        self.assertEqual(esterni.da_entra_accessi(righe, {"admin.m365"}), 2)
        self.assertEqual(esterni.da_entra_accessi([_accesso(6, paese="US", quando="2026-11-21T08:00:00Z")], set()), 1)
        nuovo = RigaEsterna.objects.get(chiave="m365s|sig-6")
        self.assertTrue(nuovo.dati["paese_nuovo"])
        self.assertTrue(PaeseAccesso.objects.filter(account="utente.prova@esempio.it", paese="US").exists())
        self.assertEqual(esterni.da_entra_accessi([_accesso(7, paese="US", quando="2026-11-22T08:00:00Z")], set()), 0)

    def test_classificazione_e_flussi(self):
        idx = regole.classifica_m365({"m365": "audit", "attivita": "Add member to role", "categoria": "RoleManagement",
                                      "autore": "admin.m365@esempio.onmicrosoft.com", "target": ["utente.prova@esempio.it"]})
        self.assertEqual((idx.categoria, idx.gravita), ("gruppo_privilegiato", "high"))
        self.assertEqual(flussi.classifica({"m365": "audit"}, idx, set(), syslog=False), flussi.ADS)
        criterio = regole.classifica_m365({"m365": "audit", "attivita": "Update conditional access policy", "categoria": "Policy"})
        self.assertEqual(criterio.categoria, "m365_criteri")
        fallito = regole.classifica_m365({"m365": "signin", "upn": "utente.prova@esempio.it", "errore": 50126,
                                          "app": "Office 365", "paese": "IT"})
        self.assertEqual((fallito.categoria, fallito.esito), ("accesso_fallito", "ko"))
        self.assertIn("password sbagliata", fallito.descrizione)
        self.assertEqual(flussi.classifica({"m365": "signin"}, fallito, set(), syslog=False), flussi.ACCESSI)
        nuovo = regole.classifica_m365({"m365": "signin", "upn": "u@esempio.it", "paese": "US", "paese_nuovo": True})
        self.assertEqual(nuovo.categoria, "accesso_insolito")
        self.assertIsNone(regole.classifica_m365({"m365": "signin", "upn": "u@esempio.it", "paese": "IT"}))

    def test_lettura_del_soc_passa_le_stesse_righe(self):
        from security.services import entra_signals

        with mock.patch("core.m365_graph.get_all", return_value=[_audit(9)]) as get_all:
            esito = entra_signals.leggi_audit(timezone.now())
        self.assertEqual(get_all.call_count, 1)  # nessuna chiamata Graph in più
        self.assertEqual(esito["registro"], 1)
        self.assertTrue(RigaEsterna.objects.filter(chiave="m365a|aud-9").exists())

    def test_raccoglitore_scrive_nel_flusso_e_cataloga(self):
        from . import archivio
        from .raccoglitore import Raccoglitore

        esterni.da_entra_audit([_audit(1)])
        esterni.da_entra_accessi([_accesso(2, errore=50126)], set())
        r = Raccoglitore()
        r.carica()
        self.assertEqual(r.accoda_esterne(), 2)
        self.assertEqual(r.accoda_esterne(), 0)
        r._fermo.set()
        r.ciclo_scrittore()
        self.assertEqual(esterni.in_attesa(), 0)
        ev = {e.categoria: e for e in EventoRegistro.objects.all()}
        self.assertEqual(ev["gruppo_privilegiato"].flusso, flussi.ADS)
        self.assertEqual(ev["gruppo_privilegiato"].host, "Microsoft 365")
        self.assertEqual(ev["accesso_fallito"].flusso, flussi.ACCESSI)
        riga = RigaEsterna.objects.get(chiave="m365a|aud-1")
        self.assertEqual(archivio.leggi_riga(riga.archivio_giorno, riga.archivio_riga, flussi.ADS)["d"]["id"], "aud-1")
        self.assertEqual(list(sezioni.filtra(EventoRegistro.objects.all(), "m365").order_by("categoria")
                              .values_list("categoria", flat=True)), ["accesso_fallito", "gruppo_privilegiato"])


# ── NOVICROM HUB ─────────────────────────────────────────────────────────────


class PortaleTests(_ConFonti):
    def _log(self, azione, modulo, dettaglio=None, utente="admin.portale"):
        from core.models import AuditLog

        return AuditLog.objects.create(azione=azione, modulo=modulo, dettaglio=dettaglio or {}, utente_display=utente,
                                       ip_address="192.0.2.90")

    def test_solo_operazioni_amministrative(self):
        User = get_user_model()
        User.objects.create_user("admin.portale", password="pass-di-prova-123", is_superuser=True)
        User.objects.create_user("operatore", password="pass-di-prova-123")
        tenuti = [
            self._log("modifica_ruolo", "admin_portale", {"dettaglio": "Ruolo 3"}),
            self._log("auto_update", "core", {"model": "RolePermissionGrant", "oggetto": "Ruolo 3 / tickets",
                                              "modifiche": {"can_view": {"old": False, "new": True}}}),
            self._log("login_ok", "core", {"username": "admin.portale", "ip": "192.0.2.90"}),
            self._log("login_fallito", "core", {"username": "sconosciuto", "ip": "203.0.113.40"}, utente=""),
        ]
        scartati = [
            self._log("login_ok", "core", {"username": "operatore"}, utente="operatore"),
            self._log("auto_update", "anagrafica", {"model": "Dipendente", "modifiche": {"telefono": {}}}),
            self._log("registro_log_ricerca", "registro_log"),
        ]
        self.assertEqual(esterni.accoda_hub(), len(tenuti))
        self.assertEqual(esterni.accoda_hub(), 0)  # cursore avanzato: niente doppioni
        chiavi = set(RigaEsterna.objects.values_list("chiave", flat=True))
        self.assertEqual(chiavi, {f"hub|{l.pk}" for l in tenuti})
        self.assertFalse(chiavi & {f"hub|{l.pk}" for l in scartati})
        permessi = RigaEsterna.objects.get(chiave=f"hub|{tenuti[1].pk}")
        self.assertEqual(permessi.dati["campi"], ["can_view"])
        self.assertNotIn("new", str(permessi.dati))  # mai i valori

    def test_classificazione_portale(self):
        acc = regole.classifica_hub({"hub": "login_ok", "utente": "admin.portale", "ip": "192.0.2.90"})
        self.assertEqual((acc.categoria, acc.tipo_accesso, acc.amministrativo), ("accesso", "NOVICROM HUB", True))
        op = regole.classifica_hub({"hub": "auto_update", "utente": "admin.portale", "modello": "RolePermissionGrant",
                                    "oggetto": "Ruolo 3", "campi": ["can_view"], "modulo": "core"})
        self.assertEqual(op.categoria, "hub_amministrazione")
        self.assertIn("RolePermissionGrant modificato", op.descrizione)
        self.assertEqual(flussi.classifica({"hub": "auto_update"}, op, set(), syslog=False), flussi.ADS)
        ko = regole.classifica_hub({"hub": "login_fallito", "utente": "sconosciuto", "admin": False})
        self.assertEqual(flussi.classifica({"hub": "login_fallito"}, ko, set(), syslog=False), flussi.ACCESSI)

    def test_ciclo_porta_l_audit(self):
        self._log("modifica_ruolo", "admin_portale")
        esito = ciclo.esegui()
        self.assertEqual(esito["portale"], {"righe": 1})


# ── Fonte: modulo ────────────────────────────────────────────────────────────


class FonteVirtualeFormTests(_ConFonti):
    def test_una_sola_fonte_per_tipo_e_campi_puliti(self):
        from .forms import FonteForm

        form = FonteForm(data={"nome": "Altro M365", "tipo": FonteLog.TIPO_M365, "ruolo": "altro", "canali": "",
                               "eventi": "accessi", "silenzio_max_ore": 0, "attiva": True})
        self.assertFalse(form.is_valid())
        self.assertIn("tipo", form.errors)
        form = FonteForm(instance=self.hub, data={"nome": "Portale", "tipo": FonteLog.TIPO_HUB, "ruolo": "altro",
                                                  "canali": "", "eventi": "accessi", "silenzio_max_ore": 0,
                                                  "attiva": True, "audit_sql": True, "host": "srv"})
        self.assertTrue(form.is_valid(), form.errors)
        f = form.save()
        self.assertFalse(f.audit_sql)
        self.assertEqual(f.host, "")


# ── Alert (R13) ──────────────────────────────────────────────────────────────


class AlertNuoviTests(TestCase):
    def setUp(self):
        _imposta(registro__alert__attivo=True)

    def _titoli(self):
        from security.models import SecurityAlert

        return list(SecurityAlert.objects.values_list("title", flat=True))

    def test_share_negate_a_raffica(self):
        _imposta(registro__alert__share_soglia=5)
        ora = timezone.now()
        EventoRegistro.objects.bulk_create(
            [EventoRegistro(quando=ora - timedelta(minutes=i), categoria="share_negata", account=f"utente{i % 2}",
                            oggetto="\\\\*\\Progetti", esito="ko") for i in range(6)]
            + [EventoRegistro(quando=ora, categoria="share_negata", account="utente9", oggetto="\\\\*\\Altro", esito="ko")])
        self.assertEqual(sezioni.share_negate_a_raffica(5), [{"share": "\\\\*\\Progetti", "n": 6, "persone": 2}])
        ciclo.invia_al_soc()
        titoli = [t for t in self._titoli() if "cartella condivisa" in t]
        self.assertEqual(len(titoli), 1)
        self.assertIn("6 accessi negati", titoli[0])
        ciclo.invia_al_soc()
        self.assertEqual(len([t for t in self._titoli() if "cartella condivisa" in t]), 1)  # una volta all'ora

    def test_soglia_share_non_superata(self):
        EventoRegistro.objects.bulk_create([EventoRegistro(quando=timezone.now(), categoria="share_negata", account="u",
                                                           oggetto="\\\\*\\Progetti") for _ in range(5)])
        self.assertEqual(sezioni.share_negate_a_raffica(5), [])

    def test_account_privilegiato_senza_nomina(self):
        AccountAD.objects.create(sam="adm.senza", gruppi_privilegiati=["Domain Admins"], tipo=AccountAD.TIPO_PERSONA)
        AccountAD.objects.create(sam="admin.it", gruppi_privilegiati=["Domain Admins"], tipo=AccountAD.TIPO_PERSONA)
        AccountAD.objects.create(sam="svc-backup", gruppi_privilegiati=["Backup Operators"], tipo=AccountAD.TIPO_SERVIZIO)
        AmministratoreSistema.objects.create(nome="Admin Prova", account="ESEMPIO\\admin.it")
        for account in ("adm.senza", "admin.it", "svc-backup", "adm.senza"):
            EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", account=account, host="SRV01",
                                          privilegiato=True)
        ciclo.invia_al_soc()
        titoli = [t for t in self._titoli() if "senza nomina" in t]
        self.assertEqual(len(titoli), 1)  # uno al giorno per account; nominati e servizi esclusi
        self.assertIn("adm.senza", titoli[0])

    def test_criteri_dominio_e_paese_insolito(self):
        EventoRegistro.objects.create(quando=timezone.now(), categoria="criteri_dominio", account="admin.it", gravita="high",
                                      descrizione="Criteri del dominio cambiati da admin.it: Password Policy")
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_insolito", account="u@esempio.it",
                                      host="Microsoft 365", descrizione="Accesso da un Paese mai visto: US")
        esito = ciclo.invia_al_soc()
        self.assertEqual(esito["eventi_soc"], 2)

    def test_amministratore_fuori_orario(self):
        _imposta(registro__alert__fuori_orario=True)
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso", account="admin.it", host="SRV01",
                                      privilegiato=True, fuori_orario=True)
        self.assertEqual(ciclo.invia_al_soc()["eventi_soc"], 1)

    def test_criteri_dominio_non_silenziabili(self):
        from . import silenzi

        with self.assertRaises(silenzi.NonSilenziabile):
            silenzi.controlla("criteri_dominio")


# ── Orologi (R14) ────────────────────────────────────────────────────────────


class OrologiTests(TestCase):
    def test_scarto_della_lettura_e_mediana(self):
        ricevuto = timezone.now()

        def ev(secondi_fa):
            return {"t": (ricevuto - timedelta(seconds=secondi_fa)).strftime("%Y-%m-%dT%H:%M:%S.%f") + "0Z"}

        self.assertEqual(orologi.scarto_lettura([ev(3600), ev(95), ev(400)], ricevuto), 95)
        self.assertEqual(orologi.scarto_lettura([ev(-120), ev(500)], ricevuto), -120)  # orologio del server avanti
        self.assertIsNone(orologi.scarto_lettura([ev(8 * 3600)], ricevuto))  # solo eventi vecchi: non è una misura
        self.assertIsNone(orologi.scarto_lettura([], ricevuto))
        m = orologi.Misure(quante=3)
        for valore in (10, 200, 12, 14):
            mediana = m.aggiungi(1, valore)
        self.assertEqual(mediana, 14)  # ultime tre: 200, 12, 14
        self.assertTrue(orologi.sfasato(61))
        self.assertFalse(orologi.sfasato(-60))

    def test_lettura_di_un_server_salva_lo_scarto(self):
        from .raccoglitore import Raccoglitore
        from .sorgenti import windows

        imp = Impostazioni.corrente()
        imp.attivo = True
        imp.save()
        dc = FonteLog.objects.create(nome="DC01", tipo=FonteLog.TIPO_WINDOWS, ruolo="dc", host="DC01", canali="Security")
        pc = FonteLog.objects.create(nome="PC", tipo=FonteLog.TIPO_WEF, ruolo="pc", canali="Security")
        quando = (timezone.now() - timedelta(seconds=90)).strftime("%Y-%m-%dT%H:%M:%S.0000000Z")
        letto = windows.EsitoCanale("Security", eventi=[{"id": 4624, "rec": 1, "t": quando, "dati": {}}], segnalibro=1)
        r = Raccoglitore()
        with mock.patch.object(windows, "leggi_canale", return_value=letto):
            r.leggi_fonte(dc)
            r.leggi_fonte(pc)  # eventi inoltrati: consegnati a lotti, lo scarto non è dell'orologio
        dc.refresh_from_db()
        pc.refresh_from_db()
        self.assertTrue(85 <= dc.scarto_orologio_s <= 120, dc.scarto_orologio_s)
        self.assertIsNotNone(dc.scarto_orologio_il)
        self.assertTrue(dc.orologio_sfasato)
        self.assertIsNone(pc.scarto_orologio_s)
        self.assertEqual([x["fonte"].pk for x in orologi.tabella()], [dc.pk])


# ── Sezioni del catalogo ─────────────────────────────────────────────────────


class SezioniTests(TestCase):
    def test_viste_trasversali(self):
        esx = FonteLog.objects.create(nome="ESX", tipo=FonteLog.TIPO_SYSLOG, ruolo="esxi", indirizzi_ip="192.0.2.5")
        ora = timezone.now()
        EventoRegistro.objects.create(quando=ora, categoria="accesso", account="admin.it", privilegiato=True)
        EventoRegistro.objects.create(quando=ora, categoria="servizio_installato", account="admin.it", privilegiato=True)
        EventoRegistro.objects.create(quando=ora, categoria="accesso", account="root", fonte_id=esx.pk)
        EventoRegistro.objects.create(quando=ora, categoria="share_negata", account="mrossi", oggetto="\\\\*\\Dati")
        EventoRegistro.objects.create(quando=ora, categoria="share_negata", account="mrossi", oggetto="\\\\*\\Dati")
        qs = EventoRegistro.objects.all()
        self.assertEqual(sezioni.filtra(qs, "amministratori").count(), 2)
        self.assertEqual(sezioni.filtra(qs, "apparati").count(), 1)
        self.assertEqual(sezioni.filtra(qs, "syslog").count(), 1)  # indirizzo vecchio
        self.assertEqual(sezioni.filtra(qs, "share").count(), 2)
        gruppi = list(sezioni.share_negate_raggruppate(qs))
        self.assertEqual((len(gruppi), gruppi[0]["n"], gruppi[0]["oggetto"]), (1, 2, "\\\\*\\Dati"))
        self.assertEqual(sezioni.categorie("amministratori"), tuple(regole.CATEGORIE))
        self.assertEqual(list(regole.SEZIONI), ["accessi", "falliti", "share", "amministratori", "account", "sistema",
                                                "sql", "firewall", "m365", "apparati"])
