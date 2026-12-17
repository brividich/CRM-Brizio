"""Avvisi PSIRT WatchGuard: feed e pagine sintetici (la rete è bloccata nei test), confronto con le versioni."""
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from security.services import psirt_watchguard as p

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>PSIRT</title>
<item><title>CVE-2099-0001 \xe2\x80\x94 Fireware OS esempio</title><link>https://psirt.watchguard.com/CVE-2099-0001</link>
<pubDate>Tue, 08 Dec 2099 16:59:00 GMT</pubDate></item>
<item><title>CVE-2099-0002 \xe2\x80\x94 WatchGuard Agent esempio</title><link>https://psirt.watchguard.com/CVE-2099-0002</link>
<pubDate>Wed, 16 Dec 2099 16:51:27 GMT</pubDate></item>
<item><title>Altro sito</title><link>https://example.com/CVE-2099-0003</link></item>
<item><title>CVE-2099-0004 \xe2\x80\x94 System Manager</title><link>https://psirt.watchguard.com/CVE-2099-0004</link></item>
<item><title>CVE-2099-0005 \xe2\x80\x94 Pagina strana</title><link>https://psirt.watchguard.com/CVE-2099-0005</link></item>
</channel></rss>"""


def _pagina(codice, cvss, livello, prodotto, righe):
    tr = "".join(f'<tr class="ps-sub"><td class="ps-plat"><span class="platchip">{plat}</span></td>'
                 f'<td class="ps-aff">{aff}</td><td class="ps-naff">{naff}</td></tr>' for plat, aff, naff in righe)
    return (f'<main><article class="wg-cve detail-doc" data-cve-id="{codice}"><header><div class="metaline">'
            f'<a class="sevblock"><span class="sevlabel">{livello} <span class="sevnum">{cvss}</span> '
            f'<span class="sevstd">CVSS v4.0</span></span></a></div></header>'
            f'<table class="pstatus"><thead><tr><th>Product</th><th>Affected</th><th>Not affected</th></tr></thead><tbody>'
            f'<tr class="ps-group"><td class="ps-prod" colspan="3">{prodotto}</td></tr>{tr}</tbody></table></article></main>')


PAGINE = {
    "CVE-2099-0001": _pagina("CVE-2099-0001", "9.3", "Critical", "Fireware OS",
                             [("Default", "&gt;= 2025.1, &lt; 2026.5, &gt;= 12.0, &lt; 12.12.5", "&gt;= 12.12.5"),
                              ("T15/T35", "&gt;= 12.0, &lt; 12.5.23", "&gt;= 12.5.23")]),
    "CVE-2099-0002": _pagina("CVE-2099-0002", "8.5", "High", "WatchGuard Agent",
                             [("Windows", "&gt;= 0, &lt; 1.25.15.0000", "&gt;= 1.25.15.0000")]),
    "CVE-2099-0004": _pagina("CVE-2099-0004", "7.0", "High", "WatchGuard System Manager",
                             [("Default", "&lt; 12.11", "&gt;= 12.11")]),
    "CVE-2099-0005": "<html><body>niente tabella</body></html>",
}


class ParserTests(TestCase):
    def test_feed_solo_link_del_psirt(self):
        voci = p.leggi_feed(FEED)
        self.assertEqual([v["codice"] for v in voci], ["CVE-2099-0001", "CVE-2099-0002", "CVE-2099-0004", "CVE-2099-0005"])
        self.assertEqual(voci[0]["pubblicata_il"].year, 2099)

    def test_feed_con_entity_rifiutato(self):
        cattivo = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "y">]><rss><channel><item><title>&x;</title></item></channel></rss>'
        with self.assertRaises(p.PsirtError):
            p.leggi_feed(cattivo)

    def test_pagina_e_intervalli(self):
        dati = p.leggi_pagina(PAGINE["CVE-2099-0001"])
        self.assertTrue(dati["affidabile"])
        self.assertEqual((dati["cvss"], dati["gravita"]), (Decimal("9.3"), "Critical"))
        regole = p.intervalli(dati["prodotti"][0]["colpite"])
        self.assertTrue(p.colpita("12.12.4", regole))
        self.assertFalse(p.colpita("12.12.5", regole))
        self.assertFalse(p.colpita("2026.5", regole))
        self.assertTrue(p.colpita("2025.3", regole))
        self.assertFalse(p.leggi_pagina(PAGINE["CVE-2099-0005"])["affidabile"])
        self.assertIsNone(p.intervalli("circa la 12"))

    def test_gravita_da_cvss(self):
        self.assertEqual(p.severita_da_cvss(Decimal("9.3")), "critical")
        self.assertEqual(p.severita_da_cvss(Decimal("8.5")), "high")
        self.assertEqual(p.severita_da_cvss(None), "medium")


class GiroTests(TestCase):
    def setUp(self):
        from contatori.models import DispositivoSNMP
        from security.models import WatchGuardDispositivo

        self.fw = DispositivoSNMP.objects.create(nome="FW demo", host="192.0.2.90", categoria="FIREWALL",
                                                 sys_object_id="1.3.6.1.4.1.3097.1.5.99", modello="M-demo",
                                                 firmware="12.12.4")
        for i, versione in enumerate(["1.25.15.0000", "1.25.15.0000", "1.25.14.0000"]):
            WatchGuardDispositivo.objects.create(device_id=f"dev-{i}", host=f"pc-demo-{i}", agente=versione,
                                                 sistema="Windows 11 Pro")

    def test_applicabili_alert_e_rientro(self):
        from contatori.models import AdvisoryWatchGuard as A
        from security.models import SecurityAlert, SecurityEventRecord
        from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

        esito = p.run(feed=FEED, pagine=PAGINE)
        self.assertEqual(esito["nuovi"], 4)
        fw = A.objects.get(codice="CVE-2099-0001")
        self.assertEqual(fw.stato, A.Stato.APPLICABILE)
        self.assertEqual(fw.colpiti, [{"tipo": "firebox", "id": self.fw.pk, "nome": "FW demo", "versione": "12.12.4"}])
        agente = A.objects.get(codice="CVE-2099-0002")
        self.assertEqual(agente.colpiti, [{"tipo": "agente", "versione": "1.25.14.0000", "pc": 1}])
        self.assertEqual(A.objects.get(codice="CVE-2099-0004").stato, A.Stato.NON_APPLICABILE)
        self.assertEqual(A.objects.get(codice="CVE-2099-0005").stato, A.Stato.DA_VERIFICARE)
        eventi = SecurityEventRecord.objects.filter(event_type="psirt_watchguard")
        self.assertEqual(eventi.count(), 2)
        critico = eventi.get(payload__advisory="CVE-2099-0001")
        self.assertEqual(critico.severity, "critical")
        alert = SecurityAlert.objects.get(dedup_hash=critico.dedup_hash)
        self.assertIn(alert.status, ACTIVE_ALERT_STATUSES)
        self.assertNotIn("pc-demo", str(SecurityEventRecord.objects.values_list("payload", flat=True)))

        # Secondo giro uguale: nessun evento nuovo, nessuna pagina riletta.
        self.assertEqual(p.run(feed=FEED, pagine={})["eventi"], 0)

        # Firebox aggiornato: l'avviso non lo colpisce più e l'alert si chiude.
        self.fw.firmware = "12.12.5"
        self.fw.save(update_fields=["firmware"])
        p.run(feed=FEED, pagine={})
        alert.refresh_from_db()
        self.assertNotIn(alert.status, ACTIVE_ALERT_STATUSES)
        self.assertEqual(A.objects.get(codice="CVE-2099-0001").stato, A.Stato.NON_APPLICABILE)

    def test_lettura_spenta_di_default(self):
        from security.services import letture, soc_settings

        self.assertFalse(soc_settings.value("psirt.watchguard.attivo"))
        self.assertIn("psirt_watchguard", {l.codice for l in letture.LETTURE})

    def test_rete_bloccata_nessuna_chiamata(self):
        with mock.patch.object(p, "_scarica", side_effect=p.PsirtError("rete sintetica")) as scarica:
            with self.assertRaises(p.PsirtError):
                p.run()
        scarica.assert_called_once_with(p.FEED_URL)

    def test_link_fuori_dominio_rifiutato(self):
        with self.assertRaises(p.PsirtError):
            p._scarica("https://example.com/feeds/rss.xml")
