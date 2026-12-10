"""Schede complete del SOC: registro accessi, segnalazioni collegate, rete e accessi a Microsoft 365. Dati sintetici."""
import importlib
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from assets.models import DispositivoIntune
from core.models import UserOnboarding
from registro_log import schede
from registro_log.models import EventoRegistro
from security.models import (
    AccessoM365,
    SecurityAlert,
    SecurityAsset,
    SecurityEventRecord,
    SecurityIncident,
    SecurityRemediationTicket,
    SecuritySource,
    SecurityVpnAccess,
    SoggettoTicket,
    SourceType,
    Status,
    UtenteM365,
)
from security.services import entra_signals, persone, segnalazioni_collegate
from security.services.cases import open_pc_case
from security.services.pc_overview import pc_scheda

PC = "PC-SINT"
FQDN = "PC-SINT.dominio.invalid"
UPN = "mario.sint@esempio.invalid"


def _ev(**extra):
    dati = {"quando": timezone.now() - timedelta(hours=2), "categoria": "accesso", "esito": "ok", "host": FQDN, "account": "mario.sint"}
    dati.update(extra)
    return EventoRegistro.objects.create(**dati)


class _Base(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="schede_admin", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.source = SecuritySource.objects.create(name="Fonte sint", vendor="Demo", source_type=SourceType.EMAIL)
        self.mario = UtenteM365.objects.create(entra_id="u1", nome="Mario Sintetico", upn=UPN, email=UPN, ad_sam="mario.sint",
                                               alias_mail=["alias.mario@esempio.invalid"], tipo=UtenteM365.TIPO_PERSONA)
        DispositivoIntune.objects.create(intune_id="i1", nome=PC, utente_upn=UPN)

    def _alert(self, chiave, *, asset=None, payload=None, status=Status.OPEN):
        ev = SecurityEventRecord.objects.create(source=self.source, asset=asset, event_type="demo", fingerprint=chiave,
                                                dedup_hash=chiave, payload=payload or {})
        return SecurityAlert.objects.create(source=self.source, event=ev, title=f"Alert {chiave}", severity="high", status=status,
                                            dedup_hash=chiave, decision_trace={})


class RegistroSchedeTests(_Base):
    def setUp(self):
        super().setUp()
        _ev()
        _ev(categoria="accesso_privilegiato", privilegiato=True, fuori_orario=True)
        _ev(categoria="accesso_fallito", esito="ko", account="ospite.sint")
        _ev(categoria="accesso", host="SRV-SINT", account="DOMINIO\\mario.sint")
        _ev(categoria="accesso", quando=timezone.now() - timedelta(days=9))  # fuori dai 7 giorni
        _ev(categoria="file_letto")  # riservato: mai nelle schede
        _ev(categoria="accesso", host="ALTRO-PC", account="altro.sint")

    def test_chi_ha_usato_il_pc(self):
        r = schede.per_host(PC)
        self.assertEqual(r["conti"], {"accessi": 1, "privilegi": 1, "fuori": 1, "falliti": 1})
        self.assertEqual({g["nome"]: g["n"] for g in r["gruppi"]}, {"mario.sint": 2, "ospite.sint": 1})

    def test_dove_e_entrato_con_tutti_gli_account(self):
        r = schede.per_account([UPN, "mario.sint", "MARIO.SINT"])
        self.assertEqual(r["account"], [UPN, "mario.sint"])
        self.assertEqual(r["conti"]["accessi"], 2)  # sul PC e sul server come DOMINIO\mario.sint
        self.assertEqual({g["nome"] for g in r["gruppi"]}, {FQDN, "SRV-SINT"})
        self.assertIsNone(schede.per_account(["", None]))

    def test_ogni_numero_apre_le_stesse_righe(self):
        for r in (schede.per_host(PC), schede.per_account(["mario.sint", UPN])):
            for chiave, url in r["url"].items():
                if chiave == "tutti":
                    continue
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200, url)
                self.assertEqual(resp.context["totale"], r["conti"][chiave], url)
            for g in r["gruppi"]:
                self.assertEqual(self.client.get(g["url"]).context["totale"], g["n"], g["url"])

    def test_riquadri_solo_con_il_permesso_del_registro(self):
        url_pc = reverse("security:pc_detail") + f"?nome={PC}"
        url_persona = reverse("security:persona_utente", args=[self.mario.pk])
        self.assertContains(self.client.get(url_pc), "Chi ha usato questo PC")
        self.assertContains(self.client.get(url_persona + "?parte=accessi"), "Dove è entrato")
        with mock.patch("security.permissions.can_view_registro_accessi", return_value=False):
            pagina_pc = self.client.get(url_pc)
            pagina_persona = self.client.get(url_persona + "?parte=accessi")
        self.assertNotContains(pagina_pc, "Chi ha usato questo PC")
        self.assertNotContains(pagina_pc, "ospite.sint")
        self.assertContains(pagina_pc, "Segnalazioni su questo PC")
        self.assertNotContains(pagina_persona, "Dove è entrato")

    def test_riquadri_seguono_l_azione_consultare_il_registro(self):
        """Lettura del SOC senza «Consultare il registro accessi»: la scheda si apre, i riquadri del registro no."""
        url_pc = reverse("security:pc_detail") + f"?nome={PC}"
        with mock.patch("registro_log.permessi.puo_consultare", return_value=False):
            pagina_pc = self.client.get(url_pc)
        self.assertEqual(pagina_pc.status_code, 200)
        self.assertNotContains(pagina_pc, "Chi ha usato questo PC")
        self.assertContains(pagina_pc, "Segnalazioni su questo PC")

    def test_link_dei_riquadri_alla_consulta(self):
        r = schede.per_host(PC)
        self.assertTrue(r["url"]["tutti"].startswith(reverse("security:registro_log_eventi") + "?"))

    def test_consultazione_nell_audit(self):
        from core.models import AuditLog
        from registro_log.models import ConsultazioneDaArchiviare

        self.client.get(reverse("security:pc_detail") + f"?nome={PC}")
        self.assertTrue(AuditLog.objects.filter(azione="registro_log_scheda").exists())
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_scheda").exists())


class SegnalazioniTests(_Base):
    def test_pc_alert_per_asset_e_per_host_ticket_e_incidenti(self):
        asset = SecurityAsset.objects.create(source=self.source, hostname=PC)
        per_asset = self._alert("a1", asset=asset)
        _ev()  # il registro ha visto il PC con il nome completo
        dal_registro = self._alert("a2", payload={"host": FQDN, "account": "mario.sint"})
        self._alert("a3", payload={"host": "ALTRO-PC"})
        caso = open_pc_case([PC], user=self.user)
        collegato = SecurityRemediationTicket.objects.create(source=self.source, title="Da alert", alert=per_asset, dedup_hash="t2")
        inc = SecurityIncident.objects.create(title="Incidente sint")
        inc.alerts.add(dal_registro)
        dati = pc_scheda(PC)["segnalazioni"]
        self.assertEqual({a.pk for a in dati["alert"]}, {per_asset.pk, dal_registro.pk})
        self.assertEqual({t.pk for t in dati["ticket"]}, {caso.pk, collegato.pk})
        self.assertEqual([i.pk for i in dati["incidenti"]], [inc.pk])
        self.assertEqual(dati["totale"], 5)
        resp = self.client.get(reverse("security:pc_detail") + f"?nome={PC}")
        self.assertContains(resp, "Incidente sint")

    def test_persona_collegata_per_account_non_per_testo(self):
        entra = self._alert("e1", payload={"upn": UPN, "motivo": "estero"})
        registro = self._alert("r1", payload={"account": "mario.sint"})
        self._alert("x1", payload={"upn": "altro@esempio.invalid"})
        solo_testo = SecurityRemediationTicket.objects.create(source=self.source, title=f"Cita {UPN}", description=UPN, dedup_hash="t9")
        self.client.post(reverse("security:persona_utente", args=[self.mario.pk]), {"action": "ticket"})
        caso = SecurityRemediationTicket.objects.exclude(pk=solo_testo.pk).get()
        self.assertTrue(SoggettoTicket.objects.filter(ticket=caso, tipo="account", chiave=UPN).exists())
        dati = persone.scheda(self.mario)["segnalazioni"]
        self.assertEqual({a.pk for a in dati["alert"]}, {entra.pk, registro.pk})
        self.assertEqual([t.pk for t in dati["ticket"]], [caso.pk])
        resp = self.client.get(reverse("security:persona_utente", args=[self.mario.pk]) + "?parte=segnalazioni")
        self.assertContains(resp, "Segnalazioni che lo riguardano")
        self.assertNotContains(resp, f"Cita {UPN}")

    def test_collega_non_duplica(self):
        caso = open_pc_case([PC, "pc-sint.dominio.invalid"], user=self.user)
        self.assertEqual(list(caso.soggetti.values_list("tipo", "chiave")), [("pc", "pc-sint")])
        self.assertEqual(segnalazioni_collegate.collega(caso, [("pc", PC), ("altro", "x")]), 0)

    def test_query_non_crescono_con_gli_alert(self):
        asset = SecurityAsset.objects.create(source=self.source, hostname=PC)

        def conta():
            with CaptureQueriesContext(connection) as q:
                segnalazioni_collegate.per_pc(PC, [asset])
            return len(q)

        self._alert("q0", asset=asset)
        poche = conta()
        for i in range(1, 12):
            self._alert(f"q{i}", asset=asset)
        self.assertEqual(conta(), poche)

    def test_ticket_esistenti_collegati_dalla_migrazione(self):
        mig = importlib.import_module("security.migrations.0050_schede_soggetti_accessi_m365")
        self.assertEqual(mig.soggetti_dal_testo("PC selezionati da «CVE-2026-0001»: PC-SINT.dom, PC-DUE"),
                         [("pc", "pc-sint"), ("pc", "pc-due")])
        self.assertEqual(mig.soggetti_dal_testo("PC selezionati dalla pagina Backup: PC-TRE"), [("pc", "pc-tre")])
        self.assertEqual(mig.soggetti_dal_testo("Account selezionati in SOC › Persone:\n- Mario Sintetico <Mario.Sint@esempio.invalid>"),
                         [("account", "mario.sint@esempio.invalid")])
        self.assertEqual(mig.soggetti_dal_testo("job selezionati dalla pagina Backup: Job sint"), [])


class ReteTests(_Base):
    def test_ultima_vpn_dell_utente_principale(self):
        ora = timezone.now()
        SecurityVpnAccess.objects.create(source=self.source, action="allowed", username="mario.sint", source_ip="198.51.100.7",
                                         login_at=ora - timedelta(days=1), dedup_hash="v1", kind="vpn")
        SecurityVpnAccess.objects.create(source=self.source, action="allowed", username="mario.sint", source_ip="198.51.100.8",
                                         login_at=ora, dedup_hash="v2", kind="firewall")  # login al firewall: non è VPN
        v = pc_scheda(PC)["vpn_utente"]
        self.assertEqual((v["utente"], v["accesso"].source_ip), (self.mario, "198.51.100.7"))
        self.assertContains(self.client.get(reverse("security:pc_detail") + f"?nome={PC}"), "198.51.100.7")


class AccessiM365Tests(_Base):
    def _riga(self, gid, quando, *, upn=UPN, errore=0, paese="IT"):
        return {"id": gid, "userPrincipalName": upn, "createdDateTime": quando.isoformat(), "appDisplayName": "Outlook sint",
                "clientAppUsed": "Browser", "ipAddress": "203.0.113.5", "location": {"countryOrRegion": paese, "city": "Città sint"},
                "status": {"errorCode": errore, "failureReason": "Password sbagliata" if errore else ""}}

    def test_salvati_senza_doppioni_e_tenuti_30_giorni(self):
        ora = timezone.now()
        AccessoM365.objects.create(graph_id="vecchio", upn=UPN, quando=ora - timedelta(days=31))
        righe = [self._riga("s1", ora), self._riga("s2", ora - timedelta(hours=1), errore=50126, paese="FR"),
                 self._riga("s0", ora - timedelta(days=40))]
        self.assertEqual(entra_signals.salva_accessi(righe, ora), 2)
        self.assertEqual(entra_signals.salva_accessi(righe, ora), 0)
        self.assertEqual(set(AccessoM365.objects.values_list("graph_id", flat=True)), {"s1", "s2"})
        self.assertEqual(AccessoM365.objects.get(graph_id="s2").errore, "Password sbagliata")

    def test_scheda_persona(self):
        ora = timezone.now()
        entra_signals.salva_accessi([self._riga("s1", ora), self._riga("s2", ora, errore=50126, paese="FR"),
                                     self._riga("s3", ora, upn="alias.mario@esempio.invalid"),
                                     self._riga("s4", ora, upn="altro@esempio.invalid")], ora)
        m = persone.accessi_m365(self.mario)
        self.assertEqual(m["conti"], {"totale": 3, "falliti": 1, "paesi": 2})
        resp = self.client.get(reverse("security:persona_utente", args=[self.mario.pk]) + "?parte=accessi")
        self.assertContains(resp, "Accessi a Microsoft 365")
        self.assertContains(resp, "Outlook sint")

    def test_account_della_persona(self):
        self.assertEqual(persone.account_persona(self.mario),
                         [UPN, "mario.sint", "alias.mario@esempio.invalid"])
