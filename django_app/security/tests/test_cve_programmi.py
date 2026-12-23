"""Un alert per programma da aggiornare, senza ticket gemello, non uno per CVE (``cve_programmi``). Dati sintetici."""
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from core.models import UserOnboarding
from security.models import (
    DefenderVulnerabilita,
    SecurityAlert,
    SecurityCveImpact,
    SecurityEventRecord,
    SecurityRemediationTicket,
    SecuritySource,
    Severity,
    SoftwareInstallation,
    SourceType,
    Status,
)
from security.services import accettazione_rischio, cve_chiusura, cve_impact, soc_settings
from security.services import cve_programmi as cp
from security.services import piano_aggiornamenti as pa
from security.services.alert_lifecycle import close_alert
from security.services.dedup import make_hash
from security.services.rule_engine import evaluate_security_rules

from .test_cve_sla import CVE, _Base, _record


class ProgrammiTests(_Base):
    programmi = True

    def setUp(self):
        for k in (cp.DA_FARE_KEY, cp.ULTIMO_KEY, pa.CHIAVE_CACHE):
            cache.delete(k)
            self.addCleanup(cache.delete, k)
        super().setUp()

    def _aperti(self):
        return list(SecurityAlert.objects.filter(status__in=cp.UNIBILI).select_related("event").order_by("pk"))

    def _aggiorna(self, host, versione="2.0"):
        SoftwareInstallation.objects.filter(host=host).update(version_raw=versione)
        cve_impact.recompute_all()

    def test_un_alert_senza_ticket_per_programma_con_piu_cve(self):
        _record("CVE-2099-0802", kev=True, cvss=7.5)
        cve_impact.recompute_all()
        alert, = self._aperti()
        self.assertEqual(alert.event.event_type, cp.EVENTO)
        self.assertEqual(alert.title, "Aggiorna Acme Viewer su 2 PC: 2 CVE, 1 già sfruttata")
        self.assertEqual(alert.severity, Severity.CRITICAL)
        self.assertFalse(SecurityRemediationTicket.objects.exists())
        eventi = SecurityEventRecord.objects.filter(event_type="cve_impact_confirmed")
        self.assertEqual({e.decision_trace["decision"] for e in eventi}, {cp.DECISIONE})

    def _ticket(self, alert, **campi):
        campi = {"title": alert.title, "dedup_hash": alert.dedup_hash, **campi}
        caso = SecurityRemediationTicket.objects.create(source=alert.source, alert=alert, **campi)
        caso.linked_alerts.add(alert)
        return caso

    def test_il_ticket_doppio_si_chiude_e_l_alert_resta(self):
        alert, = self._aperti()
        copia = self._ticket(alert)
        mio = self._ticket(alert, assignee=self.admin, dedup_hash="c" * 64)
        con_nota = self._ticket(alert, dedup_hash="d" * 64)
        con_nota.notes.create(body="ci sto lavorando")
        self.assertEqual(cp.sincronizza()["ticket_chiusi"], 1)
        for caso, atteso in ((copia, Status.CLOSED), (mio, Status.OPEN), (con_nota, Status.OPEN)):
            caso.refresh_from_db()
            self.assertEqual(caso.status, atteso)
        self.assertEqual([a.pk for a in self._aperti()], [alert.pk])
        self.assertEqual(cp.sincronizza()["ticket_chiusi"], 0)

    def test_stesso_programma_con_nome_diverso_e_un_alert_solo(self):
        riga = pa.calcola()["righe"][0]
        gemella = {"x|viewer": self._gruppo("x|viewer", "ACME viewer", "PC-7"), "y|viewer": self._gruppo("y|viewer", "Acme Viewer", "pc-7"),
                   "z|altro": self._gruppo("z|altro", "Acme Viewer Pro", "PC-7")}
        unite = pa._unisci_gemelli(gemella)
        self.assertEqual([g["chiavi"] for g in unite.values()], [["x|viewer", "y|viewer"], ["z|altro"]])
        self.assertEqual(len(unite["x|viewer"]["pc"]), 1)
        self.assertEqual(riga["identita"], pa.identita("ACME VIEWER 1.0"))

    def _gruppo(self, chiave, nome, pc):
        gruppi = {}
        g = pa._riga(gruppi, chiave, nome)
        pa._aggiungi_pc(g, pc, pc, "1.0", grave=True)
        return g

    def test_identita(self):
        for a, b in (("Openssl", "OpenSSL v3.0.0 FIPS"), ("Edge chromium-based", "Microsoft Edge"), ("Oracle Jre", "Java (JRE)"),
                     ("Ericsson Otp", "Erlang OTP 27.3.4 (15.2)"), (".net framework", "Microsoft .net Framework")):
            self.assertEqual(pa.identita(a), pa.identita(b), (a, b))
        for a, b in (("Notepad", "Notepad++"), ("Microsoft Teams", "Microsoft Teams classic"), ("Microsoft .NET", "Microsoft .NET Framework"),
                     ("Zoom", "Zoom Workplace"), ("Openssl", "Openssh")):
            self.assertNotEqual(pa.identita(a), pa.identita(b), (a, b))

    def _alert_gemello(self, alert, stato=Status.NEW, **campi):
        """L'alert aperto prima della correzione con la chiave dell'altra fonte."""
        payload = {**alert.event.payload, "programma": "ACME viewer",
                   "blocco": {**alert.event.payload["blocco"], "chiave": "altra fonte|viewer", "nome": "ACME viewer"}}
        payload["pc_elenco"] = [p.lower() for p in payload["pc_elenco"]]
        h = cp._dedup(alert.source, "altra fonte|viewer")
        ev = SecurityEventRecord.objects.create(source=alert.source, event_type=cp.EVENTO, severity=alert.severity, fingerprint=h,
                                                dedup_hash=h, payload=payload, occurred_at=timezone.now())
        return SecurityAlert.objects.create(source=alert.source, event=ev, severity=alert.severity, title="Aggiorna ACME viewer", dedup_hash=h,
                                            status=stato, decision_trace={cp.CHIAVE: payload["blocco"]}, **campi)

    def test_i_due_alert_gemelli_gia_aperti_si_uniscono(self):
        alert, = self._aperti()
        gemello = self._alert_gemello(alert)
        copia = self._ticket(gemello)
        self.assertEqual(cp.sincronizza()["invariati"], 1)
        gemello.refresh_from_db()
        copia.refresh_from_db()
        self.assertEqual((gemello.status, copia.status), (Status.CLOSED, Status.CLOSED))
        self.assertEqual([a.pk for a in self._aperti()], [alert.pk])

    def test_chiuso_con_l_altro_nome_non_torna(self):
        alert, = self._aperti()
        self._alert_gemello(alert)
        SecurityEventRecord.objects.filter(pk=alert.event_id).delete()
        SecurityAlert.objects.filter(pk=alert.pk).delete()
        gemello, = self._aperti()
        close_alert(gemello, actor="tecnico", reason="lo teniamo", outcome="accepted_risk")
        self.assertEqual(cp.sincronizza()["decisi"], 1)
        self.assertEqual(self._aperti(), [])

    def test_chiudere_l_alert_chiude_il_ticket(self):
        alert, = self._aperti()
        solo = self._ticket(alert, assignee=self.admin)
        con_lavoro = self._ticket(alert, dedup_hash="f" * 64)
        con_lavoro.tasks.create(title="Avvisare il reparto")
        close_alert(alert, actor="tecnico", reason="aggiornato", outcome="resolved", motivo="corretto")
        solo.refresh_from_db()
        con_lavoro.refresh_from_db()
        self.assertEqual((solo.status, con_lavoro.status), (Status.CLOSED, Status.OPEN))
        self.assertIn("aggiornato", solo.resolution)
        self.assertEqual(alert.ticket_chiusi, [solo.pk])

    def test_ticket_con_un_altro_alert_aperto_resta(self):
        alert, = self._aperti()
        altro = self._alert_gemello(alert)
        caso = self._ticket(alert)
        caso.linked_alerts.add(altro)
        close_alert(alert, actor="tecnico", reason="fatto", outcome="resolved")
        caso.refresh_from_db()
        self.assertEqual(caso.status, Status.OPEN)

    def test_giro_senza_novita_non_crea_eventi(self):
        n = SecurityEventRecord.objects.filter(event_type=cp.EVENTO).count()
        self.assertEqual(cp.sincronizza()["invariati"], 1)
        self.assertEqual(SecurityEventRecord.objects.filter(event_type=cp.EVENTO).count(), n)

    def test_pc_aggiornato_esce_e_un_pc_nuovo_entra(self):
        self._aggiorna("pc-sla-01")
        alert, = self._aperti()
        self.assertIn("su 1 PC", alert.title)
        self.assertTrue(alert.action_logs.filter(action=cp.AZIONE_PC).exists())
        self._inst("pc-sla-03", "1.0")
        cve_impact.recompute_all()
        alert, = self._aperti()
        self.assertEqual(cp.dati(alert)["pc"], ["PC-SLA-02", "PC-SLA-03"])

    def test_si_chiude_solo_con_le_prove(self):
        alert, = self._aperti()
        caso = self._ticket(alert, assignee=self.admin)
        for h in ("pc-sla-01", "pc-sla-02"):
            SoftwareInstallation.objects.filter(host=h).update(version_raw="2.0")
        cve_impact.recompute_all()
        alert.refresh_from_db()
        # Una prova sola (inventario): per una CVE critica ne servono due.
        self.assertEqual(alert.title, "Acme Viewer: aggiornato, manca la conferma")
        self.assertIn("in attesa di conferma", cp.dati(alert)["manca"])
        with patch.object(cve_chiusura, "PROVE_RICHIESTE_CRITICA", 1):
            self.assertEqual(cp.sincronizza()["chiusi"], 1)
        alert.refresh_from_db()
        self.assertEqual(alert.status, Status.RESOLVED)
        caso.refresh_from_db()
        self.assertEqual(caso.status, Status.RESOLVED)

    def test_pc_sparito_dall_inventario_non_vale_come_corretto(self):
        SoftwareInstallation.objects.filter(host__startswith="pc-sla").update(still_detected=False)
        cve_impact.recompute_all()
        alert, = self._aperti()
        self.assertIn("non verificabile", cp.dati(alert)["manca"])

    def test_defender_la_vede_ancora_quindi_resta_aperto(self):
        DefenderVulnerabilita.objects.create(host="pc-sla-01", host_display="PC-SLA-01", cve_id=CVE, prodotto="viewer", produttore="acme")
        alert, = self._aperti()
        with patch.object(cve_chiusura, "analisi", return_value={"pc": []}):
            self.assertIn("Defender vede ancora", cp._manca(alert, set(), {CVE}))

    def test_chiuso_a_mano_non_torna_per_le_stesse_cose(self):
        alert, = self._aperti()
        close_alert(alert, actor="tecnico", reason="lo teniamo", outcome="accepted_risk")
        self.assertEqual(cp.sincronizza()["decisi"], 1)
        self.assertEqual(self._aperti(), [])
        self._inst("pc-sla-09", "1.0")
        cve_impact.recompute_all()
        self.assertEqual(len(self._aperti()), 1)  # un PC nuovo è una novità

    def test_corretto_a_mano_torna_se_l_inventario_non_conferma(self):
        alert, = self._aperti()
        close_alert(alert, actor="tecnico", reason="aggiornato", outcome="resolved", motivo="corretto")
        cp.sincronizza()
        self.assertEqual(self._aperti(), [])
        SecurityAlert.objects.filter(pk=alert.pk).update(closed_at=timezone.now() - timedelta(days=cp.GIORNI_CONFERMA + 1))
        cp.sincronizza()
        self.assertEqual(len(self._aperti()), 1)

    def test_rischio_accettato_chiude(self):
        accettazione_rischio.crea(self.record, host="", motivo="Programma isolato, si sostituisce a gennaio", misure="PC fuori rete",
                                  scadenza=timezone.localdate() + timedelta(days=30), user=self.admin)
        cp.sincronizza()
        self.assertEqual(self._aperti(), [])

    def test_silenziato_resta_silenziato(self):
        alert, = self._aperti()
        SecurityAlert.objects.filter(pk=alert.pk).update(status=Status.MUTED)
        cp.sincronizza()
        self.assertEqual(self._aperti(), [])

    def test_gli_alert_per_cve_di_prima_confluiscono(self):
        fonte = SecuritySource.objects.create(name="Casella prova", vendor="mailbox", source_type=SourceType.EMAIL)
        vecchi = []
        for n, stato in enumerate((Status.NEW, Status.NEW, Status.SNOOZED)):
            h = make_hash("vecchio", n)
            ev = SecurityEventRecord.objects.create(source=fonte, event_type="cve_sla_scaduta", severity=Severity.HIGH, fingerprint=h,
                                                    dedup_hash=h, payload={"cve": CVE, "host": f"pc-{n}"}, decision_trace={"decision": "alert"})
            vecchi.append(SecurityAlert.objects.create(source=fonte, event=ev, severity=Severity.HIGH, title=f"Vecchio {n}",
                                                       dedup_hash=h, status=stato))
        auto = SecurityRemediationTicket.objects.create(source=fonte, alert=vecchi[0], title="Correggere", dedup_hash="a" * 64)
        mio = SecurityRemediationTicket.objects.create(source=fonte, alert=vecchi[1], title="Ci lavoro io", dedup_hash="b" * 64, assignee=self.admin)
        self.assertEqual(cp.sincronizza()["uniti"], 2)
        verso, = [a for a in self._aperti() if a.event.event_type == cp.EVENTO]
        for v, atteso in zip(vecchi, (Status.CLOSED, Status.CLOSED, Status.SNOOZED)):
            v.refresh_from_db()
            self.assertEqual(v.status, atteso)
        auto.refresh_from_db()
        mio.refresh_from_db()
        self.assertEqual((auto.status, mio.status), (Status.CLOSED, Status.OPEN))
        self.assertIn(verso, mio.linked_alerts.all())

    def test_mail_di_defender(self):
        fonte = SecuritySource.objects.create(name="Defender mail", vendor="mailbox", source_type=SourceType.EMAIL)

        def mail(cve):
            h = make_hash("mail", cve)
            return SecurityEventRecord.objects.create(source=fonte, event_type="vulnerability_finding", severity=Severity.CRITICAL, fingerprint=h,
                                                      dedup_hash=h, payload={"cve": cve, "cvss": 9.8, "severity": "critical", "exposed_devices": 1})

        senza = mail("CVE-2099-0910")
        evaluate_security_rules()
        senza.refresh_from_db()
        self.assertEqual(senza.decision_trace["decision"], "alert")  # senza la lettura di Defender vale la mail
        soc_settings.save({"defender.vulnerabilita.attivo": True}, None)
        DefenderVulnerabilita.objects.create(host="pc-def-01", host_display="PC-DEF-01", cve_id="CVE-2099-0911",
                                             prodotto="edge_chromium-based", produttore="microsoft", versione="150.0")
        con = mail("CVE-2099-0911")
        with self.captureOnCommitCallbacks(execute=True):
            evaluate_security_rules()
        con.refresh_from_db()
        self.assertEqual(con.decision_trace["decision"], cp.DECISIONE)
        self.assertTrue(cp.sincronizza_se_serve()["nuovi"])
        self.assertIn("Aggiorna Microsoft Edge su 1 PC: 1 CVE", [a.title for a in self._aperti()])
        self.assertEqual(cp.sincronizza_se_serve(), {})  # niente di nuovo: il giro si salta

    def test_un_programma_in_errore_non_ferma_il_resto(self):
        with patch.object(cp, "_applica", side_effect=RuntimeError("prova")), self.assertLogs(cp.logger, "ERROR"):
            self.assertEqual(cp.sincronizza()["errori"], 1)

    def test_spento_torna_un_alert_per_cve(self):
        SecurityAlert.objects.all().delete()
        SecurityEventRecord.objects.all().delete()
        SecurityCveImpact.objects.all().delete()
        soc_settings.save({"cve.programmi.attivo": False}, None)
        cve_impact.recompute_all()
        self.assertEqual([a.event.event_type for a in self._aperti()], ["cve_impact_confirmed"])

    def test_scheda_e_piano(self):
        UserOnboarding.objects.create(user=self.admin, completed=True)
        self.client.force_login(self.admin)
        alert, = self._aperti()
        html = self.client.get(reverse("security:alert_detail", args=[alert.pk])).content.decode()
        for testo in ("Aggiorna alla versione 2.0 o successiva", "PC da aggiornare: 2", "PC-SLA-01", "1 CVE comprese"):
            self.assertIn(testo, html)
        self.assertNotIn("&#x27;chiave&#x27;", html)  # il blocco tecnico non finisce a video
        riga, = pa.calcola()["righe"]
        self.assertEqual(riga["alert_ids"], {alert.pk})
