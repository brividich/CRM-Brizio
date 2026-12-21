"""Riordino del menu SOC (PROGETTO.md §6): Da gestire, Da correggere, Tempi di correzione, Analisi del periodo,
Salute dei dati, Soppressioni e silenzi. Solo dati sintetici."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from registro_log.models import FonteLog, RegolaSilenzio
from security.models import (
    SecurityAccettazioneRischio,
    SecurityAlert,
    SecurityCveImpact,
    SecurityCveRecord,
    SecurityMailboxSource,
    SecurityRemediationTicket,
    SecuritySource,
    Severity,
    SourceType,
    Status,
    WatchGuardPatch,
)
from security.services import da_correggere, salute_dati
from security.services import incidents as inc_svc
from security.services import segnalazioni as svc


class _Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="soc_riordino", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.source = SecuritySource.objects.create(name="Fonte sintetica", vendor="Demo", source_type=SourceType.EMAIL)

    def _fuori(self):
        self.client.logout()
        altro = get_user_model().objects.create(username="soc_riordino_fuori")
        UserOnboarding.objects.create(user=altro, completed=True)
        self.client.force_login(altro)


class DaGestireTests(_Base):
    def setUp(self):
        super().setUp()
        SecurityAlert.objects.create(source=self.source, title="Alert di nessuno", severity=Severity.LOW, status=Status.OPEN, dedup_hash="g1")
        SecurityAlert.objects.create(source=self.source, title="Alert preso", severity=Severity.CRITICAL, status=Status.OPEN,
                                     owner="operatore.demo", dedup_hash="g2")
        SecurityRemediationTicket.objects.create(source=self.source, title="Ticket assegnato", severity=Severity.HIGH,
                                                 status=Status.OPEN, assignee=self.user, dedup_hash="g3")
        SecurityRemediationTicket.objects.create(source=self.source, title="Ticket libero", severity=Severity.LOW,
                                                 status=Status.OPEN, dedup_hash="g4")
        inc_svc.create_incident(self.user, title="Incidente con termine", detected_at=timezone.now() - timedelta(hours=30),
                                is_significant=True)

    def test_senza_responsabile(self):
        titoli = {r["title"] for r in svc.elenco(senza=True)}
        self.assertIn("Alert di nessuno", titoli)
        self.assertIn(f"#{SecurityRemediationTicket.objects.get(title='Ticket libero').pk} · Ticket libero", titoli)
        self.assertNotIn("Alert preso", titoli)
        self.assertFalse(any("Ticket assegnato" in t for t in titoli))
        self.assertEqual(sum(svc.conteggi(senza=True).values()), len(svc.elenco(senza=True)))

    def test_chip_rapidi_contano_le_righe_che_aprono(self):
        pagina = self.client.get(reverse("security:segnalazioni"))
        chips = {c["value"]: c for c in pagina.context["chips_rapidi"]}
        self.assertEqual(list(chips), ["aperte", "urgenti", "in_scadenza", "alert", "ticket", "incident", "senza"])
        self.assertTrue(chips["aperte"]["active"])
        for chip in chips.values():
            r = self.client.get(reverse("security:segnalazioni") + chip["url"])
            self.assertEqual(r.context["righe_totali"], chip["count"], chip["value"])
        self.assertEqual(chips["in_scadenza"]["count"], 1)
        self.assertContains(self.client.get(reverse("security:segnalazioni") + "?senza=1"), "<h2>Senza responsabile</h2>", html=False)

    def test_csv_segue_il_filtro_senza_responsabile(self):
        testo = self.client.get(reverse("security:segnalazioni") + "?senza=1&formato=csv").content.decode("utf-8-sig")
        self.assertIn("Alert di nessuno", testo)
        self.assertNotIn("Alert preso", testo)


def _patch(host, pid, *, pubblicata=30, cve="", criticita=201, esito=None):
    return WatchGuardPatch.objects.create(device_id=f"d-{host}", patch_id=pid, host=host.lower(), host_display=host.upper(),
                                          nome=f"Acme Patch {pid}", programma="Acme Viewer", cve=cve, criticita=criticita, esito=esito,
                                          rilasciata_il=timezone.localdate() - timedelta(days=pubblicata), presente=True)


def _impatto(cve_id, host, *, giorni_fa=1, **record):
    rec = SecurityCveRecord.objects.filter(cve_id=cve_id).first() or SecurityCveRecord.objects.create(
        cve_id=cve_id, description="Sintetica.", cvss=record.get("cvss", 9.8), severity="critical", kev=record.get("kev", False))
    return SecurityCveImpact.objects.create(cve=rec, host=host, outcome=SecurityCveImpact.IMPACTS, explanation="sintetica",
                                            aperta_dal=timezone.now() - timedelta(days=giorni_fa))


class DaCorreggereTests(_Base):
    def setUp(self):
        super().setUp()
        # PC-UNO: patch oltre il termine (critica 14 gg, pubblicata 40 gg fa) + CVE aperta, con nome FQDN in minuscolo
        _patch("PC-UNO", "p1", pubblicata=40)
        _impatto("CVE-2099-7001", "pc-uno.demo.local")
        # PC-DUE: solo CVE, una coperta da un rischio accettato
        _impatto("CVE-2099-7002", "PC-DUE", cvss=5.0)
        imp = _impatto("CVE-2099-7003", "PC-DUE", cvss=5.0)
        SecurityAccettazioneRischio.objects.create(cve=imp.cve, host="PC-DUE", motivo="Motivo sintetico abbastanza lungo.",
                                                   scadenza=timezone.localdate() + timedelta(days=30))
        # PC-TRE: solo CVE accettata → non è da correggere
        imp3 = _impatto("CVE-2099-7004", "PC-TRE", cvss=5.0)
        SecurityAccettazioneRischio.objects.create(cve=imp3.cve, host="PC-TRE", motivo="Motivo sintetico abbastanza lungo.",
                                                   scadenza=timezone.localdate() + timedelta(days=30))

    def test_una_riga_per_pc_con_patch_e_cve_insieme(self):
        righe = {r["chiave"]: r for r in da_correggere.righe()}
        self.assertEqual(set(righe), {"PC-UNO", "PC-DUE"})
        uno = righe["PC-UNO"]
        self.assertEqual((uno["patch"], uno["cve"], uno["patch_oltre"]), (1, 1, 1))
        self.assertEqual(uno["fonti"], sorted([da_correggere.FONTE_PATCH, da_correggere.FONTE_CVE]))
        self.assertGreater(uno["ritardo"], 0)
        due = righe["PC-DUE"]
        self.assertEqual((due["patch"], due["cve"], due["accettate"]), (0, 1, 1))
        # prima chi ha voci oltre il termine
        self.assertEqual(da_correggere.righe()[0]["chiave"], "PC-UNO")

    def test_viste_e_numeri_dei_chip(self):
        elenco = da_correggere.righe()
        conta = da_correggere.conteggi(elenco)
        self.assertEqual((conta[""], conta["oltre"], conta["patch"], conta["cve"]), (2, 1, 1, 2))
        self.assertEqual([r["chiave"] for r in da_correggere.filtra(elenco, q="due")], ["PC-DUE"])

    def test_pagina(self):
        r = self.client.get(reverse("security:da_correggere"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "PC-UNO")
        self.assertContains(r, "PC-DUE")
        self.assertNotContains(r, "PC-TRE")
        self.assertContains(r, "1 CVE con rischio accettato")
        for chip in r.context["chips"]:
            self.assertEqual(self.client.get(reverse("security:da_correggere") + chip["url"]).context["trovate"], chip["count"])
        self.assertEqual(self.client.get(reverse("security:da_correggere") + "?vista=oltre").context["trovate"], 1)

    def test_senza_permesso(self):
        self._fuori()
        for rotta in ("da_correggere", "tempi_correzione", "analisi_periodo", "salute_dati"):
            self.assertNotEqual(self.client.get(reverse(f"security:{rotta}")).status_code, 200, rotta)


class TempiEAnalisiTests(_Base):
    def test_tempi_di_correzione_due_sezioni_stesso_periodo(self):
        _patch("PC-UNO", "p1", pubblicata=40)
        _impatto("CVE-2099-7101", "PC-UNO")
        r = self.client.get(reverse("security:tempi_correzione") + "?periodo=30")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="patch"')
        self.assertContains(r, 'id="cve"')
        self.assertEqual(r.context["periodo"], "30")
        self.assertEqual(r.context["patch"]["mancanti"], 1)
        self.assertEqual(r.context["cve"]["aperte"], 1)
        self.assertEqual(self.client.get(reverse("security:tempi_correzione") + "?periodo=xx").context["periodo"], "90")

    def test_analisi_del_periodo_report_kpi_e_storico(self):
        r = self.client.get(reverse("security:analisi_periodo") + "?giorni=7")
        self.assertEqual(r.status_code, 200)
        for ancora in ('id="report"', 'id="kpi"', 'id="storico"'):
            self.assertContains(r, ancora)
        self.assertEqual(r.context["report"]["start"], timezone.localdate() - timedelta(days=6))
        self.assertEqual(r.context["days"], 7)
        self.assertContains(r, "period=custom&amp;from=")
        self.assertEqual(self.client.get(reverse("security:analisi_periodo") + "?giorni=13").context["giorni"], 30)

    def test_le_pagine_di_prima_restano_uguali(self):
        # Report, KPI e Storico ora sono in Analisi del periodo: test_soc_accorpamenti.
        for rotta in ("watchguard_patch_tempi", "cve_correzioni"):
            self.assertEqual(self.client.get(reverse(f"security:{rotta}")).status_code, 200, rotta)


class SaluteDatiTests(_Base):
    def setUp(self):
        super().setUp()
        SecurityMailboxSource.objects.create(name="Casella sintetica", code="casella-sintetica", enabled=True, expected_every_hours=24)
        FonteLog.objects.create(nome="DC sintetico", tipo=FonteLog.TIPO_WINDOWS, host="dc.demo.local", stato=FonteLog.STATO_ERRORE,
                                ultimo_errore="Accesso negato (sintetico)")

    def test_una_riga_per_fonte(self):
        righe = salute_dati.righe(con_registro=True)
        tipi = {r["tipo"] for r in righe}
        for tipo in ("Processo", "Lettura automatica", "Casella mail", "Carica report", "Fonte del registro"):
            self.assertIn(tipo, tipi)
        casella = next(r for r in righe if r["tipo"] == "Casella mail")
        self.assertEqual(casella["esito"], salute_dati.KO)  # mai letta: «Lettura ferma»
        fonte = next(r for r in righe if r["tipo"] == "Fonte del registro")
        self.assertEqual((fonte["esito"], fonte["frase"]), (salute_dati.KO, "Accesso negato (sintetico)"))
        self.assertEqual(righe[0]["esito"], salute_dati.KO)  # prima le cose da sistemare
        self.assertNotIn("Fonte del registro", {r["tipo"] for r in salute_dati.righe(con_registro=False)})

    def test_pagina_e_filtri(self):
        r = self.client.get(reverse("security:salute_dati"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Casella sintetica")
        self.assertContains(r, "DC sintetico")
        for chip in r.context["chips"]:
            pagina = self.client.get(reverse("security:salute_dati") + chip["url"])
            self.assertEqual(len(pagina.context["righe"]), chip["count"], chip["value"])

    def test_fonti_del_registro_solo_con_il_permesso(self):
        with patch("registro_log.permessi.puo_consultare", return_value=False):
            r = self.client.get(reverse("security:salute_dati"))
        self.assertNotContains(r, "DC sintetico")
        self.assertContains(r, "serve il permesso di consultarlo")

    def test_stessa_regola_del_semaforo_del_registro(self):
        from registro_log import stato

        FonteLog.objects.create(nome="Syslog sintetico", tipo=FonteLog.TIPO_SYSLOG, ultimo_evento_il=timezone.now())
        righe = stato.fonti_salute()
        self.assertEqual(stato.fatti()["fonti_ok"], sum(1 for r in righe if r["risponde"]))
        self.assertEqual({r["nome"]: r["risponde"] for r in righe}, {"DC sintetico": False, "Syslog sintetico": True})


class SoppressioniESilenziTests(_Base):
    def setUp(self):
        super().setUp()
        self.regola = RegolaSilenzio.objects.create(categoria="accesso_fallito", account="utente.demo", motivo="Prova sintetica")

    def test_due_sezioni(self):
        r = self.client.get(reverse("security:suppressions"))
        self.assertContains(r, "<h2>Soppressioni del SOC</h2>", html=False)
        self.assertContains(r, 'id="silenzi"')
        self.assertContains(r, "utente.demo")
        self.assertContains(r, f'name="next" value="{reverse("security:suppressions")}#silenzi"')

    def test_senza_permesso_del_registro_niente_silenzi(self):
        with patch("registro_log.permessi.puo_consultare", return_value=False):
            r = self.client.get(reverse("security:suppressions"))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'id="silenzi"')

    def test_azione_sul_silenzio_torna_alla_pagina_giusta(self):
        dopo = reverse("security:suppressions") + "#silenzi"
        r = self.client.post(reverse("security:registro_log_silenzi"), {"id": self.regola.pk, "azione": "spegni", "next": dopo})
        self.assertRedirects(r, dopo, fetch_redirect_response=False)
        self.regola.refresh_from_db()
        self.assertFalse(self.regola.attiva)
        # un indirizzo esterno non si segue
        r = self.client.post(reverse("security:registro_log_silenzi"), {"id": self.regola.pk, "azione": "accendi",
                                                                         "next": "https://esterno.example.com/"})
        self.assertRedirects(r, reverse("security:registro_log_silenzi"), fetch_redirect_response=False)
