"""WatchGuard Firebox via syslog (Fase 3): regole, alert del SOC, storico VPN in tempo reale.

Solo dati sintetici: righe nel formato Syslog di Fireware 12.x (``msg_id="XXXX-XXXX"`` e campi key=value),
indirizzi di documentazione (192.0.2.x interni, 198.51.100.x esterni), nomi di host e utenti inventati.
"""
from __future__ import annotations

from datetime import timedelta

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from . import ciclo, firebox_soc, flussi, regole, regole_firebox, spiegazioni
from .models import EventoRegistro, FonteLog
from .tests import _ConArchivio

# Intestazione di Fireware con le opzioni «numero di serie» e «ora» accese: l'ora tra parentesi è UTC.
TESTA = b"<129>Dec 17 10:15:02 FB-DEMO 80BA0000000AA (2026-12-17T09:15:02) firewall: "


def _c(corpo: bytes, testa: bytes = TESTA):
    d = regole.parse_syslog(testa + corpo, "192.0.2.1")
    return d, regole.classifica_syslog(d)


def _imposta(**valori):
    from security.models import SecurityCenterSetting

    for chiave, valore in valori.items():
        tipo = "bool" if isinstance(valore, bool) else "int" if isinstance(valore, int) else "string"
        SecurityCenterSetting.objects.update_or_create(key=chiave.replace("__", "."),
                                                       defaults={"value": valore, "value_type": tipo, "category": "avvisi"})


class RegoleFireboxTests(SimpleTestCase):
    def test_intestazione_con_seriale_e_ora_utc(self):
        d, _idx = _c(b'msg_id="3000-0148" Allow 1-Trusted 0-External 52 tcp 20 128 192.0.2.15 198.51.100.25 50000 443 (Out-00)')
        self.assertEqual((d["host"], d["seriale"], d["app"]), ("FB-DEMO", "80BA0000000AA", "firewall"))
        quando = regole.quando_syslog(d, timezone.now())
        self.assertEqual((quando.hour, quando.utcoffset()), (9, timedelta(0)))

    def test_traffico_solo_archivio_anche_se_assomiglia_a_un_login(self):
        for corpo in (b'msg_id="3000-0148" Deny 1-Trusted 0-External 52 tcp 20 128 192.0.2.15 198.51.100.25 50000 443 (Unhandled Internal Packet-00)',
                      b'msg_id="1AFF-0024" Allow 1-Trusted 0-External tcp 192.0.2.15 198.51.100.25 50000 80 msg="HTTP request" '
                      b'path="/login failed for user admin from 198.51.100.9" (HTTP-proxy-00)'):
            self.assertIsNone(_c(corpo)[1])

    def test_botnet_nel_traffico(self):
        _d, idx = _c(b'msg_id="3000-0148" Deny 1-Trusted 0-External 52 tcp 20 128 192.0.2.16 198.51.100.26 50000 443 '
                     b'(Botnet Detection) geo_dst="ZZ"')
        self.assertEqual((idx.categoria, idx.gravita, idx.ip_origine, idx.oggetto), ("fw_botnet", "high", "192.0.2.16", "198.51.100.26"))

    def test_minacce_per_pc_interno(self):
        _d, idx = _c(b'msg_id="3000-0150" Deny 1-Trusted 0-External 1440 tcp 20 61 192.0.2.10 198.51.100.20 51234 80 offset 5 A '
                     b'1 win 54 signature_name="EXPLOIT Demo overflow" signature_cat="Misc" signature_id="1" severity="4" '
                     b'sig_vers="18.1" msg="IPS detected" (HTTP-00)')
        self.assertEqual((idx.categoria, idx.gravita, idx.ip_origine, idx.oggetto, idx.tipo_accesso),
                         ("fw_intrusione", "high", "192.0.2.10", "EXPLOIT Demo overflow", "IPS"))
        self.assertIn("bloccata", idx.descrizione)
        # attacco da internet verso un server pubblicato: il PC interno è la destinazione
        _d, idx = _c(b'msg_id="1AFF-0025" Deny 0-External 1-Trusted tcp 198.51.100.30 192.0.2.40 55531 80 msg="Proxy Deny: HTTP '
                     b'header IPS match" signature_name="WEB Demo-9" signature_cat="WebAttack" severity="2" (HTTP-proxy-00)')
        self.assertEqual((idx.ip_origine, idx.gravita, idx.account_target), ("192.0.2.40", "warning", "198.51.100.30"))
        _d, idx = _c(b'msg_id="1AFF-0028" Deny 1-Trusted 0-External tcp 192.0.2.11 198.51.100.21 57525 80 msg="Proxy Drop: HTTP '
                     b'Virus found" virus="EICAR_Test" host="download.example.com" path="/eicar.com" src_user="mrossi@demo.local" (HTTP-proxy-00)')
        self.assertEqual((idx.categoria, idx.gravita, idx.oggetto, idx.account), ("fw_virus", "high", "EICAR_Test", "mrossi"))
        self.assertIn("download.example.com/eicar.com", idx.descrizione)
        # APT nella posta lasciato passare: alto
        _d, idx = _c(b'msg_id="1BFF-0028" Allow 1-Trusted 0-External tcp 192.0.2.12 198.51.100.22 39771 25 msg="Proxy Allow: SMTP APT '
                     b'detected" sender="a@example.com" filename="demo.exe" threat_level="medium" (SMTP-proxy-00)')
        self.assertEqual((idx.categoria, idx.gravita), ("fw_apt", "high"))
        self.assertIn("lasciata passare", idx.descrizione)
        _d, idx = _c(b"msg_id=\"0F01-0015\" APT threat notified. Details='Policy Name: HTTPS-proxy-00 Reason: high APT threat "
                     b"detected Task_UUID: x Source IP: 192.0.2.13 Source Port: 1 Destination IP: 198.51.100.23 Destination Port: "
                     b"443 Proxy Type: HTTP Proxy Host: files.example.net Path: /demo.exe'")
        self.assertEqual((idx.categoria, idx.ip_origine, idx.gravita), ("fw_apt", "192.0.2.13", "high"))
        # DNSWatch: il proxy dice Allow ma il sito è dirottato sul «buco nero»
        _d, idx = _c(b'msg_id="1AFF-0040" Allow 1-Trusted 0-External tcp 192.0.2.14 198.51.100.24 1 80 msg="Proxy Allow: HTTP '
                     b'DNSWatch blackholed domain" host="bad.example.com" (HTTP-proxy-00)')
        self.assertEqual((idx.categoria, idx.gravita, idx.oggetto), ("fw_dnswatch", "warning", "bad.example.com"))
        self.assertIn("bloccato", idx.descrizione)
        _d, idx = _c(b'msg_id="1AFF-002C" Deny 1-Trusted 0-External tcp 192.0.2.17 198.51.100.27 1 80 msg="Proxy Deny: HTTP bad '
                     b'reputation" reputation="100" host="ads.example.com" (HTTP-proxy-00)')
        self.assertEqual((idx.categoria, idx.gravita), ("fw_reputazione", "info"))

    def test_attacchi_e_blocchi(self):
        _d, idx = _c(b'msg_id="3000-0153" SYN flood attack against 192.0.2.30 from 198.51.100.66 detected. 500 SYN packets '
                     b'dropped since last alarm.')
        self.assertEqual((idx.categoria, idx.ip_origine, idx.oggetto, idx.quantita), ("fw_attacco", "198.51.100.66", "SYN flood", 500))
        _d, idx = _c(b'msg_id="3000-0158" IP scan attack against 192.0.2.0 from 198.51.100.67 detected.')
        self.assertEqual(idx.oggetto, "IP scan")
        _d, idx = _c(b'msg_id="3000-0169" IP spoofing: Traffic detected from 192.0.2.41 to 198.51.100.41.')
        self.assertEqual((idx.categoria, idx.oggetto), ("fw_attacco", "IP spoofing"))
        _d, idx = _c(b'msg_id="3001-1001" Temporarily blocking host 198.51.100.7 (reason=block failed logins)')
        self.assertEqual((idx.categoria, idx.gravita, idx.ip_origine), ("fw_host_bloccato", "warning", "198.51.100.7"))
        _d, idx = _c(b'msg_id="3001-1003" Temporarily blocked host 198.51.100.7 released (idle timeout, reason=auto block)')
        self.assertEqual((idx.categoria, idx.esito), ("fw_host_bloccato", "ok"))

    def test_tunnel_collegamenti_cluster(self):
        _d, idx = _c(b"msg_id=\"020B-0001\" BOVPN tunnel 'tunnel.1' local 192.0.2.0/255.255.255.0 remote 198.51.100.0/255.255.255.0 "
                     b"under gateway 'sede-demo' is down")
        self.assertEqual((idx.categoria, idx.esito, idx.oggetto, idx.tipo_accesso), ("vpn_tunnel", "ko", "sede-demo", "Tunnel VPN"))
        _d, idx = _c(b"msg_id=\"0203-0024\" Remote gateway 'sede-demo' with IP 198.51.100.50:500 presumed dead due to keep-alive "
                     b"negotiation failure. Deleted all tunnels that use this gateway.")
        self.assertEqual((idx.esito, idx.ip_origine, idx.oggetto), ("ko", "198.51.100.50", "sede-demo"))
        self.assertIn("keep-alive", idx.descrizione)
        _d, idx = _c(b"msg_id=\"021A-0017\" IKEv2 IKE SA established successfully as initiator for 'sede-demo' gateway endpoint. "
                     b"local-gw:192.0.2.1:500 remote-gw:198.51.100.50:500 SA ID:0x1.")
        self.assertEqual((idx.esito, idx.oggetto), ("ok", "sede-demo"))
        _d, idx = _c(b'msg_id="021A-0001" Dropped IKEv2 IKE_SA_INIT message from 198.51.100.77:500. Reason=message has invalid '
                     b'initiator SPI (all zeros)')
        self.assertEqual((idx.tipo_accesso, idx.ip_origine, idx.gravita), ("IKEv2", "198.51.100.77", "info"))
        # 021A-001C: attesa dell'autenticazione dell'utente, passaggio normale: solo archivio
        self.assertIsNone(_c(b'msg_id="021A-001C" Dropped IKEv2 IKE_AUTH message from 198.51.100.2:4500. '
                             b"Reason=Waiting for the EAP_MSCHAPv2 user authentication result.")[1])
        _d, idx = _c(b'msg_id="3100-002C" [eth0(External)] Interface link status changed to DOWN')
        self.assertEqual((idx.categoria, idx.esito, idx.oggetto, idx.tipo_accesso), ("fw_wan", "ko", "eth0(External)", "Interfaccia"))
        _d, idx = _c(b'msg_id="4900-0003" [LinkMonitor] Interface External failed because a probe to the target host failed')
        self.assertEqual((idx.categoria, idx.oggetto, idx.gravita), ("fw_wan", "External", "warning"))
        _d, idx = _c(b'msg_id="3000-0174" SD-WAN action demo failed over from interface External to Backup-4G.')
        self.assertIn("da External a Backup-4G", idx.descrizione)
        _d, idx = _c(b'msg_id="3100-003E" [Cluster] Cluster A/P role successfully changed from master to idle.')
        self.assertEqual((idx.categoria, idx.oggetto), ("fw_cluster", "master → idle"))

    def test_licenze_configurazione_autenticazioni(self):
        _d, idx = _c(b"msg_id=\"0102-0005\" 'LIVESECURITY' feature will expire in 25 days.")
        self.assertEqual((idx.categoria, idx.gravita, idx.quantita, idx.oggetto), ("fw_licenza", "warning", 25, "LIVESECURITY"))
        _d, idx = _c(b"msg_id=\"0102-0003\" 'GAV' feature expired. Contact WatchGuard to renew your subscription.")
        self.assertEqual((idx.gravita, idx.esito, idx.oggetto), ("high", "ko", "GAV"))
        _d, idx = _c(b'msg_id="3000-0005" The IPS feature has expired.')
        self.assertEqual((idx.categoria, idx.oggetto), ("fw_licenza", "IPS"))
        _d, idx = _c(b'msg_id="4001-0004" Certificate (subject=o=Demo cn=Demo web CA) is expired.')
        self.assertEqual((idx.categoria, idx.tipo_accesso), ("fw_licenza", "Certificato"))
        d, idx = _c(b'msg_id="0101-0001" Management user admin@Firebox-DB from 192.0.2.50 modified Blocked Sites Exceptions')
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine), ("configurazione", "admin", "192.0.2.50"))
        self.assertEqual(flussi.classifica(d, idx, set(), syslog=True), flussi.ADS)
        _d, idx = _c(b'msg_id="5000-0001" WSM User status from 192.0.2.51 login attempt was rejected - Invalid credentials.')
        self.assertEqual((idx.categoria, idx.esito, idx.amministrativo), ("accesso_fallito", "ko", True))
        _d, idx = _c(b'msg_id="1100-0005" Authentication of Mobile VPN with SSL user [mrossi@Firebox-DB] from 198.51.100.2 was '
                     b'rejected, received an Access-Reject response from the RADIUS server')
        self.assertEqual((idx.categoria, idx.account, idx.tipo_accesso), ("accesso_fallito", "mrossi", "VPN (Mobile VPN with SSL)"))
        _d, idx = _c(b'msg_id="1100-0004" Authentication of firewall user [svc.demo@Firebox-DB] from 192.0.2.60 was accepted')
        self.assertEqual((idx.categoria, idx.tipo_accesso), ("accesso", "Firewall (firewall)"))
        _d, idx = _c(b'msg_id="1100-0007" User mrossi is locked out briefly after 3 login failures')
        self.assertEqual((idx.categoria, idx.account), ("account_bloccato", "mrossi"))
        _d, idx = _c(b'msg_id="2500-0000" Mobile VPN with SSL user mrossi@Firebox-DB logged in. Virtual IP address is 192.0.2.200. '
                     b'Real IP address is 198.51.100.2.')
        self.assertEqual((idx.categoria, idx.account, idx.ip_origine, idx.oggetto, idx.dedup),
                         ("accesso", "mrossi", "198.51.100.2", "192.0.2.200", ""))
        _d, idx = _c(b'msg_id="2500-0001" Mobile VPN with SSL user mrossi@Firebox-DB logged off. Virtual IP address was 192.0.2.200.')
        self.assertEqual((idx.categoria, idx.tipo_accesso), ("uscita", "Mobile VPN SSL"))
        # login di gestione (3E00-*): restano alle regole di prima
        _d, idx = _c(b'msg_id="3E00-0002" Management user admin@Firebox-DB from 192.0.2.50 logged in via Web UI')
        self.assertEqual((idx.categoria, idx.amministrativo), ("accesso", True))

    def test_senza_message_id_e_leef(self):
        _d, idx = _c(b"Mobile VPN with SSL user mrossi logged in. Virtual IP address is 192.0.2.201. Real IP address is 198.51.100.3.",
                     b"<134>Dec 17 10:15:02 FB-DEMO sslvpn: ")
        self.assertEqual((idx.categoria, idx.ip_origine), ("accesso", "198.51.100.3"))
        _d, idx = _c(b"BOVPN tunnel 't1' local a remote b under gateway 'gw-demo' is up", b"<134>Dec 17 10:15:02 FB-DEMO iked: ")
        self.assertEqual((idx.categoria, idx.esito), ("vpn_tunnel", "ok"))
        riga = (b"<129>Dec 17 10:15:02 FB-DEMO LEEF:1.0|WatchGuard|FireboxDemo|12.12|1AFF-0028|src=192.0.2.11 "
                b'Deny 1-Trusted 0-External tcp 192.0.2.11 198.51.100.21 1 80 msg="Proxy Drop: HTTP Virus found" virus="Demo"')
        idx = regole.classifica_syslog(regole.parse_syslog(riga, "192.0.2.1"))
        self.assertEqual((idx.categoria, idx.oggetto), ("fw_virus", "Demo"))
        # testi di altri apparati che non c'entrano: decidono le regole generiche
        _d, idx = _c(b"Accepted password for root from 192.0.2.9 port 22 ssh2", b"<38>Dec 17 10:15:02 esx01 sshd[1]: ")
        self.assertEqual(idx.categoria, "accesso")

    def test_categorie_con_spiegazione_e_sezione(self):
        for categoria in regole.CATEGORIE_FIREWALL:
            self.assertIn(categoria, regole.CATEGORIE)
            self.assertTrue(spiegazioni.spiegazione(categoria)["c_e"], categoria)
        self.assertEqual(regole.SEZIONI["firewall"][1], regole.CATEGORIE_FIREWALL)


def _ev(categoria, *, minuti=0, **campi):
    return EventoRegistro.objects.create(quando=timezone.now() - timedelta(minutes=minuti), categoria=categoria,
                                         fonte_nome="Firewall DEMO", host="FB-DEMO", **campi)


class FireboxSocTests(TestCase):
    def setUp(self):
        _imposta(registro__alert__attivo=True, registro__alert__configurazione=True)

    def _alert(self):
        from security.models import SecurityAlert

        return SecurityAlert.objects.filter(title__startswith=firebox_soc.TITOLO)

    def test_minacce_un_alert_per_pc_tipo_e_giorno_col_nome_del_pc(self):
        from security.models import Severity, WatchGuardDispositivo

        WatchGuardDispositivo.objects.create(device_id="demo-1", host="pc-demo-01", host_display="PC-DEMO-01", ip="192.0.2.10")
        _ev("fw_intrusione", ip_origine="192.0.2.10", gravita="warning", oggetto="EXPLOIT Demo", descrizione="Intrusione bloccata")
        _ev("fw_intrusione", ip_origine="192.0.2.10", gravita="warning", oggetto="EXPLOIT Demo 2", descrizione="Intrusione bloccata")
        _ev("fw_virus", ip_origine="192.0.2.10", gravita="high", oggetto="EICAR", descrizione="Virus bloccato")
        _ev("fw_reputazione", ip_origine="192.0.2.10", gravita="info", oggetto="ads.example.com")
        ciclo.invia_al_soc()
        alert = self._alert()
        self.assertEqual(alert.count(), 2)  # IPS e virus; la reputazione è spenta di serie
        ips = alert.get(title__icontains="intrusione")
        self.assertIn("PC-DEMO-01 (192.0.2.10): 2 rilevamenti", ips.title)
        self.assertEqual(ips.severity, Severity.MEDIUM)
        self.assertEqual(alert.get(title__icontains="virus").severity, Severity.HIGH)
        self.assertEqual(ips.event.payload["pc"], "PC-DEMO-01")
        # un altro rilevamento nello stesso giorno: stesso alert, contatore aggiornato
        _ev("fw_intrusione", ip_origine="192.0.2.10", gravita="warning", oggetto="EXPLOIT Demo 3")
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 2)
        self.assertIn("3 rilevamenti", self._alert().get(title__icontains="intrusione").title)

    def test_soglia_minacce(self):
        _imposta(registro__alert__fw_minacce_soglia=3)
        _ev("fw_dnswatch", ip_origine="192.0.2.14", gravita="warning", oggetto="bad.example.com")
        ciclo.invia_al_soc()
        self.assertFalse(self._alert().exists())
        _ev("fw_dnswatch", ip_origine="192.0.2.14", gravita="warning", oggetto="bad.example.com")
        _ev("fw_dnswatch", ip_origine="192.0.2.14", gravita="warning", oggetto="bad.example.com")
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 1)

    def test_tunnel_giu_oltre_i_minuti_e_chiusura_quando_torna_su(self):
        from security.models import Status

        _ev("vpn_tunnel", minuti=5, esito="ko", tipo_accesso="Tunnel VPN", oggetto="sede-demo", descrizione="Tunnel giù")
        ciclo.invia_al_soc()
        self.assertFalse(self._alert().exists())  # 5 minuti < 15
        EventoRegistro.objects.filter(categoria="vpn_tunnel").update(quando=timezone.now() - timedelta(minutes=40))
        ciclo.invia_al_soc()
        alert = self._alert().get()
        self.assertIn("tunnel VPN sede-demo giù da 40 minuti", alert.title)
        ciclo.invia_al_soc()
        self.assertEqual(self._alert().count(), 1)  # stessa caduta, nessun doppione
        _ev("vpn_tunnel", esito="ok", tipo_accesso="Tunnel VPN", oggetto="sede-demo", descrizione="Tunnel su")
        ciclo.invia_al_soc()
        alert.refresh_from_db()
        self.assertEqual(alert.status, Status.RESOLVED)

    def test_interfaccia_giu_licenze_cluster_e_configurazione(self):
        from security.models import Severity

        _ev("fw_wan", minuti=10, esito="ko", tipo_accesso="Interfaccia", oggetto="eth0(External)", gravita="warning")
        _ev("fw_wan", esito="ko", tipo_accesso="Controllo collegamento", oggetto="External", gravita="warning",
            descrizione="Collegamento External dichiarato guasto")
        _ev("fw_wan", esito="ko", tipo_accesso="Controllo collegamento", oggetto="External", gravita="info")
        _ev("fw_licenza", esito="ko", gravita="high", oggetto="GAV", descrizione="Licenza GAV del firewall scaduta")
        _ev("fw_licenza", gravita="info", oggetto="LIVESECURITY", quantita=90, descrizione="in scadenza tra 90 giorni")
        _ev("fw_cluster", gravita="warning", oggetto="master → idle", descrizione="Cluster A/P: ruolo passato")
        _ev("configurazione", account="admin", descrizione="Configurazione del firewall modificata: Demo (modificato)")
        _ev("fw_attacco", oggetto="SYN flood", ip_origine="198.51.100.66")
        ciclo.invia_al_soc()
        titoli = sorted(self._alert().values_list("title", "severity"))
        self.assertEqual(len(titoli), 4, titoli)  # interfaccia, collegamento, licenza scaduta, cluster
        self.assertTrue(any("interfaccia eth0(External) giù" in t for t, _s in titoli))
        self.assertIn(("Firewall: Licenza GAV del firewall scaduta", Severity.HIGH), titoli)
        from security.models import SecurityAlert

        self.assertTrue(SecurityAlert.objects.filter(title__icontains="Configurazione del firewall modificata").exists())

    def test_attacchi_sopra_soglia_se_accesi(self):
        _imposta(registro__alert__fw_attacchi=True, registro__alert__fw_attacchi_soglia=2)
        _ev("fw_attacco", oggetto="SYN flood")
        ciclo.invia_al_soc()
        self.assertFalse(self._alert().exists())
        _ev("fw_attacco", oggetto="IP scan")
        ciclo.invia_al_soc()
        self.assertIn("2 attacchi di rete respinti", self._alert().get().title)

    def test_silenziato_dal_catalogo(self):
        from .models import RegolaSilenzio

        _ev("fw_virus", ip_origine="192.0.2.10", gravita="high", oggetto="EICAR")
        RegolaSilenzio.objects.create(categoria="fw_virus", motivo="prova", creata_da="test")
        ciclo.invia_al_soc()
        self.assertFalse(self._alert().exists())


class VpnInTempoRealeTests(_ConArchivio):
    def setUp(self):
        super().setUp()
        self.fonte = FonteLog.objects.create(nome="Firewall DEMO", tipo=FonteLog.TIPO_SYSLOG, ruolo="firewall",
                                             indirizzi_ip="192.0.2.1")

    def _ricevi(self, *corpi):
        from .raccoglitore import Raccoglitore

        r = Raccoglitore()
        r.carica()
        ora = timezone.now()
        for corpo in corpi:
            testa = timezone.localtime(ora).strftime("<134>%b %d %H:%M:%S FB-DEMO 80BA0000000AA firewall: ").encode()
            r.coda.put(("syslog", self.fonte.pk, testa + corpo, "192.0.2.1", ora))
        r._fermo.set()
        r.ciclo_scrittore()

    def test_login_logout_nello_storico_e_niente_doppioni_dal_csv(self):
        from security.models import SecuritySource, SecurityVpnAccess, SourceType
        from security.services.vpn_history import SORGENTE_SYSLOG, persist_vpn_accesses

        self._ricevi(b'msg_id="1100-0004" Authentication of SSLVPN user [mrossi@Firebox-DB] from 198.51.100.2 was accepted',
                     b'msg_id="2500-0000" Mobile VPN with SSL user mrossi@Firebox-DB logged in. Virtual IP address is '
                     b'192.0.2.200. Real IP address is 198.51.100.2.',
                     b'msg_id="1100-0005" Authentication of SSLVPN user [bverdi@Firebox-DB] from 198.51.100.3 was rejected',
                     b'msg_id="3000-0148" Allow 1-Trusted 0-External 52 tcp 20 128 192.0.2.15 198.51.100.25 1 443 (Out-00)')
        self.assertEqual(EventoRegistro.objects.count(), 3)  # il traffico resta solo nell'archivio
        self.assertEqual(firebox_soc.sincronizza_vpn()["nuovi"], 2)  # login (una volta sola) e rifiuto
        self._ricevi(b'msg_id="2500-0001" Mobile VPN with SSL user mrossi@Firebox-DB logged off. Virtual IP address was 192.0.2.200.')
        self.assertEqual(firebox_soc.sincronizza_vpn()["chiusi"], 1)
        righe = SecurityVpnAccess.objects.filter(source__name=SORGENTE_SYSLOG)
        login = righe.get(action="allowed")
        self.assertEqual((login.username, login.source_ip, login.kind), ("mrossi", "198.51.100.2", "vpn"))
        self.assertIsNotNone(login.logout_at)
        self.assertEqual(righe.get(action="denied").username, "bverdi")
        self.assertEqual(firebox_soc.sincronizza_vpn()["nuovi"], 0)
        # il giorno dopo arriva il report CSV di WatchGuard Cloud con gli stessi accessi (+ uno che il syslog non ha visto)
        csv = SecuritySource.objects.create(name="WatchGuard Cloud DEMO", source_type=SourceType.EMAIL)
        fmt = "%Y-%m-%d %H:%M:%S"
        inizio = timezone.localtime(login.login_at + timedelta(seconds=40))
        creati = persist_vpn_accesses(csv, None, [
            {"action": "allowed", "user": "mrossi@Firebox-DB", "source_ip": "198.51.100.2", "login_time": inizio.strftime(fmt),
             "logout_time": (inizio + timedelta(minutes=30)).strftime(fmt), "duration_seconds": 1800, "kind": "vpn"},
            {"action": "denied", "user": "bverdi", "source_ip": "198.51.100.3", "login_time": inizio.strftime(fmt), "kind": "vpn"},
            {"action": "allowed", "user": "gneri", "source_ip": "198.51.100.4", "login_time": inizio.strftime(fmt), "kind": "vpn"},
        ])
        self.assertEqual(creati, 1)
        self.assertEqual(SecurityVpnAccess.objects.count(), 3)

    def test_csv_arrivato_prima_non_si_duplica(self):
        from security.models import SecuritySource, SecurityVpnAccess, SourceType

        csv = SecuritySource.objects.create(name="WatchGuard Cloud DEMO", source_type=SourceType.EMAIL)
        SecurityVpnAccess.objects.create(source=csv, action="allowed", username="mrossi", source_ip="198.51.100.2",
                                         login_at=timezone.now(), kind="vpn", dedup_hash="demo")
        self._ricevi(b'msg_id="2500-0000" Mobile VPN with SSL user mrossi@Firebox-DB logged in. Virtual IP address is '
                     b'192.0.2.200. Real IP address is 198.51.100.2.')
        esito = firebox_soc.sincronizza_vpn()
        self.assertEqual((esito["nuovi"], esito["doppioni"]), (0, 1))
        self.assertEqual(SecurityVpnAccess.objects.count(), 1)

    def test_righe_del_firewall_nel_catalogo_e_nella_sezione(self):
        self._ricevi(b'msg_id="1AFF-0028" Deny 1-Trusted 0-External tcp 192.0.2.11 198.51.100.21 1 80 msg="Proxy Drop: HTTP '
                     b'Virus found" virus="EICAR_Test" host="download.example.com" (HTTP-proxy-00)')
        ev = EventoRegistro.objects.get()
        self.assertEqual((ev.categoria, ev.gravita, ev.ip_origine, ev.fonte_id), ("fw_virus", "high", "192.0.2.11", self.fonte.pk))
        from . import sezioni

        self.assertEqual(sezioni.filtra(EventoRegistro.objects.all(), "firewall").count(), 1)


class FonteFirewallTests(_ConArchivio):
    def test_aggiungi_il_firewall_con_modulo_compilato_e_istruzioni(self):
        import json

        from django.urls import reverse

        from core.models import SiteConfig

        from .tests_interfaccia import _utente

        self.client.force_login(_utente("admin.fw", is_staff=True, is_superuser=True))
        SiteConfig.set("registro_log.syslog_sconosciuti", json.dumps({"192.0.2.1": {"messaggi": 12}}))
        url = reverse("security:registro_log_fonti")
        r = self.client.get(url)
        self.assertContains(r, "?nuova=firewall&amp;ip=192.0.2.1#nuova")
        r = self.client.get(url, {"nuova": "firewall", "ip": "192.0.2.1"})
        iniziale = r.context["form_fonte"].initial
        self.assertEqual((iniziale["tipo"], iniziale["ruolo"], iniziale["indirizzi_ip"]), ("syslog", "firewall", "192.0.2.1"))
        self.assertContains(r, "System › Logging › Syslog Server")
        self.assertContains(r, "non è cifrato")
        self.assertEqual(self.client.get(url, {"nuova": "firewall", "ip": "non-un-ip"}).context["form_fonte"].initial["indirizzi_ip"], "")
