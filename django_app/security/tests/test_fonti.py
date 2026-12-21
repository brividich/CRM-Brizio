"""«Fonti dei dati»: una pagina per sistema, interruttori sul posto, vecchi indirizzi validi."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from security.models import (SecurityAlert, SecurityEventRecord, SecurityLetturaLog, SecurityMailboxSource,
                             SecurityRemediationTicket, SecuritySource, Severity, Status)
from security.services import cosa_fare, da_correggere, fonti, letture, salute_dati, soc_settings


class FontiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create(username="fonti_admin", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.url = reverse("security:salute_dati")

    def test_ogni_lettura_una_volta_sola_e_nel_suo_sistema(self):
        dati = fonti.pagina(con_registro=True)
        codici = [r["codice"] for s in dati["sistemi"] for r in s["righe"] if r["codice"]]
        self.assertEqual(sorted(codici), sorted(x.codice for x in letture.LETTURE))
        self.assertEqual(sum(len(s["righe"]) for s in dati["sistemi"]), dati["conta"]["totale"])
        dove = {r["codice"]: s["nome"] for s in dati["sistemi"] for r in s["righe"]}
        self.assertEqual((dove["watchguard"], dove["veeam"], dove["intune"]), ("WatchGuard", "Backup", "Microsoft 365"))

    def test_ogni_lettura_esterna_dice_cosa_non_si_vede(self):
        self.assertEqual({x.codice for x in letture.LETTURE} - fonti.INTERNE, set(fonti.SE_SI_FERMA))

    def test_numeri_dei_chip_uguali_alle_righe(self):
        for filtro, _nome in salute_dati.FILTRI:
            r = self.client.get(self.url, {"filtro": filtro})
            self.assertEqual(sum(len(s["righe"]) for s in r.context["sistemi"]), r.context["conta"][filtro], filtro)

    def test_interruttori_si_salvano_e_restano_nel_registro(self):
        lettura = next(x for x in letture.LETTURE if len(x.interruttori) > 1)
        url = reverse("security:lettura_esegui", args=[lettura.codice])
        primo = lettura.interruttori[0]
        r = self.client.post(url, {"azione": "interruttori", "accesi": [primo.replace(".", "__"), "chiave__estranea"]})
        self.assertEqual(r["Location"], f"{self.url}#lettura-{lettura.codice}")
        self.assertEqual([bool(soc_settings.value(k)) for k in lettura.interruttori], [True] + [False] * (len(lettura.interruttori) - 1))
        self.assertFalse(SecurityLetturaLog.objects.exists())  # salvare non fa partire un giro
        self.client.post(url, {"azione": "interruttori"})
        self.assertFalse(soc_settings.value(primo))

    def test_solo_chi_configura_cambia_le_fonti(self):
        lettura = next(x for x in letture.LETTURE if x.interruttori)
        prima = [soc_settings.value(k) for k in lettura.interruttori]
        with mock.patch("security.views_work.can_configure_soc", return_value=False), \
                mock.patch("security.views_riordino.can_configure_soc", return_value=False):
            self.client.post(reverse("security:lettura_esegui", args=[lettura.codice]), {"azione": "interruttori"})
            pagina = self.client.get(self.url)
        self.assertEqual([soc_settings.value(k) for k in lettura.interruttori], prima)
        self.assertNotContains(pagina, "Esegui ora")
        self.assertNotContains(pagina, 'name="accesi"')
        self.assertNotContains(pagina, "Account usati dal portale")

    def test_errore_con_cosa_non_si_vede(self):
        soc_settings.save({k: True for k in letture.PER_CODICE["cve"].interruttori}, self.admin)
        SecurityLetturaLog.objects.create(codice="cve", stato=SecurityLetturaLog.ERRORE, finita_il=timezone.now(), messaggio="Errore sintetico")
        r = self.client.get(self.url, {"filtro": "da_guardare"})
        self.assertContains(r, "Errore sintetico")
        self.assertContains(r, fonti.SE_SI_FERMA["cve"])

    def test_caselle_spente_visibili_e_collegate(self):
        SecurityMailboxSource.objects.create(name="Casella spenta demo", code="spenta-demo", enabled=False)
        r = self.client.get(self.url, {"filtro": "spenta"})
        self.assertContains(r, "Casella spenta demo")
        self.assertContains(r, reverse("security:admin_mailbox_source_detail", args=["spenta-demo"]))


class TicketInCosaFareTests(TestCase):
    def setUp(self):
        cache.clear()
        fonte = SecuritySource.objects.create(name="Fonte demo")
        self.alert = []
        for i in range(4):
            ev = SecurityEventRecord.objects.create(source=fonte, event_type="entra_accesso", severity=Severity.HIGH,
                                                    fingerprint=f"t{i}", dedup_hash=f"t{i}", payload={})
            self.alert.append(SecurityAlert.objects.create(source=fonte, event=ev, title=f"Accesso insolito: utente{i}",
                                                           severity=Severity.HIGH, dedup_hash=f"t{i}"))
        self.ticket = SecurityRemediationTicket.objects.create(source=fonte, title="Accessi da rivedere", alert=self.alert[0],
                                                               status=Status.OPEN, severity=Severity.HIGH)
        self.ticket.linked_alerts.add(self.alert[1], self.alert[2])

    def _voci(self, coperti=frozenset()):
        return cosa_fare._da_decidere(set(coperti))

    def test_una_voce_per_ticket_e_nessun_alert_contato_due_volte(self):
        voci = self._voci()
        ticket = [v for v in voci if v["chiave"] == f"tk:{self.ticket.pk}"]
        self.assertEqual(len(ticket), 1)
        self.assertEqual(ticket[0]["chiude"], 3)
        self.assertEqual(ticket[0]["url"], reverse("security:case_detail", args=[self.ticket.pk]))
        self.assertEqual(sum(v["chiude"] for v in voci), 4)

    def test_ticket_chiuso_o_coperto_dal_piano(self):
        coperti = {a.pk for a in self.alert[:3]}
        self.assertFalse([v for v in self._voci(coperti) if v["chiave"].startswith("tk:")])
        SecurityRemediationTicket.objects.update(status=Status.CLOSED)
        voci = self._voci()
        self.assertFalse([v for v in voci if v["chiave"].startswith("tk:")])
        self.assertEqual(sum(v["chiude"] for v in voci), 4)


class DaCorreggereTests(TestCase):
    def test_apparati_per_indirizzo_intero(self):
        self.assertNotEqual(da_correggere.chiave_pc("192.0.2.10"), da_correggere.chiave_pc("192.0.2.11"))
        self.assertEqual(da_correggere.chiave_pc("pc-01.demo.local"), "PC-01")
