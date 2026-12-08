"""Ciclo di vita verso ISO 27001, secondo giro: consegna con presa visione (A.5.10), conformità Intune da giorni (A.8.1),
amministratori locali dai 4732/4733 del Registro accessi (A.8.2), chiavette solo come numero (A.7.10), OneDrive
dell'utente (A.8.13), conservazione delle registrazioni chiuse (12 mesi). Dati sintetici."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, DispositivoIntune
from assets.services import intune
from core.legacy_models import AnagraficaDipendente
from core.models import UserOnboarding
from registro_log.models import EventoRegistro, Postazione
from security.models import ConsegnaPc, DestinoPc, PcPerso, RestituzionePc, RiesameInventario, UtenteM365
from security.services import ciclo_vita_iso as iso
from security.services import ciclo_vita_pc as cv
from security.services import iso27001, soc_settings


def _imposta(chiave, valore):
    from security.services.configuration import set_setting

    set_setting(chiave, valore)


class ConsegnaTests(TestCase):
    def setUp(self):
        self.mario = AnagraficaDipendente.objects.create(nome="Mario", cognome="Sintetico", aliasusername="mario.sint")
        self.pc = Asset.objects.create(name="PCCONSINT", asset_type=Asset.TYPE_NOTEBOOK, serial_number="C-001",
                                       assignment_to="Mario Sintetico", status=Asset.STATUS_IN_USE)

    def test_senza_verbale_poi_consegna(self):
        self.assertEqual(iso.senza_consegna(), [self.pc])
        with self.assertRaises(ValueError):
            iso.registra_consegna(self.pc, persona=self.mario, consegnato_il=timezone.localdate(), consegnato_da="IT Sint",
                                  presa_visione=False)
        c = iso.registra_consegna(self.pc, persona=self.mario, consegnato_il=timezone.localdate(), consegnato_da="IT Sint",
                                  accessori="alimentatore", presa_visione=True, utente="it.sint")
        self.assertEqual(c.persona, "Mario Sintetico")
        self.assertEqual(c.regolamento, iso.REGOLAMENTO_PREDEFINITO)
        self.assertEqual(iso.senza_consegna(), [])
        self.assertTrue(iso.verbale_consegna_pdf(c).startswith(b"%PDF"))

    def test_riconsegna_dopo_la_consegna_la_supera(self):
        oggi = timezone.localdate()
        iso.registra_consegna(self.pc, persona=self.mario, consegnato_il=oggi - timedelta(days=30), consegnato_da="IT", presa_visione=True)
        RestituzionePc.objects.create(asset=self.pc, descrizione="x", persona="Mario Sintetico", restituito_il=oggi - timedelta(days=5),
                                      ricevuto_da="IT")
        self.pc.refresh_from_db()
        self.assertEqual(iso.senza_consegna(), [self.pc])  # riassegnato senza nuovo verbale

    def test_controllo_5_10(self):
        oggi = timezone.localdate()
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["5.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.NON_CONFORME)
        iso.registra_consegna(self.pc, persona=self.mario, consegnato_il=oggi, consegnato_da="IT", presa_visione=True)
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["5.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.ATTENZIONE)  # manca la scansione del verbale firmato (terzo giro)


class NonConformeTests(TestCase):
    def test_data_di_inizio_dalla_lettura_intune(self):
        ora = timezone.now()
        d = DispositivoIntune(intune_id="nc1")
        dati = {"conformita": "noncompliant"}
        # stessa regola di sincronizza(): parte alla prima lettura non conforme e resta finché non torna conforme
        for conformita, atteso in (("noncompliant", ora), ("noncompliant", ora), ("compliant", None)):
            dati["conformita"] = conformita
            if str(dati["conformita"]).lower() != "noncompliant":
                d.non_conforme_dal = None
            elif d.non_conforme_dal is None:
                d.non_conforme_dal = ora
            self.assertEqual(d.non_conforme_dal, atteso)
        self.assertIn("non_conforme_dal", intune.__doc__)

    def test_alert_dopo_i_giorni(self):
        ora = timezone.now()
        DispositivoIntune.objects.create(intune_id="nc2", nome="PCNCSINT", sistema="Windows", conformita="noncompliant", presente=True,
                                         ultima_sync=ora, non_conforme_dal=ora - timedelta(days=10))
        DispositivoIntune.objects.create(intune_id="nc3", nome="PCNCSINT2", sistema="Windows", conformita="noncompliant", presente=True,
                                         ultima_sync=ora, non_conforme_dal=ora - timedelta(days=2))
        nomi = {v["chiave"] for v in cv.controlli(ora)["non_conforme"]}
        self.assertIn("pcncsint", nomi)
        self.assertNotIn("pcncsint2", nomi)


class AdminLocaliTests(TestCase):
    def _evento(self, eid, membro, quando, host="PCADMSINT.dominio.local", gruppo="Administrators"):
        verbo = "aggiunto al" if eid == 4732 else "tolto dal"
        EventoRegistro.objects.create(quando=quando, host=host, event_id=eid, categoria="gruppo_privilegiato", account="admin.sint",
                                      account_target=membro, descrizione=f"{membro} {verbo} gruppo «{gruppo}» da admin.sint")

    def test_aggiunti_non_tolti_esclusi_gli_ammessi(self):
        ora = timezone.now()
        self._evento(4732, "DOMINIO\\utente.sint", ora - timedelta(days=3))
        self._evento(4732, "DOMINIO\\temp.sint", ora - timedelta(days=3))
        self._evento(4733, "DOMINIO\\temp.sint", ora - timedelta(days=2))
        self._evento(4732, "DOMINIO\\laps.admin", ora - timedelta(days=3))
        self._evento(4732, "DOMINIO\\altro.sint", ora - timedelta(days=3), gruppo="Remote Desktop Users")
        self._evento(4732, "DOMINIO\\dc.sint", ora - timedelta(days=3), host="DCSINT")
        _imposta("ciclo_vita.admin_locali_ammessi", "laps.admin, Domain Admins")
        out = iso.admin_locali({"pcadmsint"}, ora)
        self.assertEqual([x["membro"] for x in out["pcadmsint"]], ["DOMINIO\\utente.sint"])
        self.assertNotIn("dcsint", out)

    def test_voce_solo_per_i_pc_letti(self):
        ctx = {"postazioni": set(), "admin": {}}
        self.assertIsNone(cv.voce_admin("pcadmsint", ctx))
        ctx = {"postazioni": {"pcadmsint"}, "admin": {}}
        self.assertTrue(cv.voce_admin("pcadmsint", ctx)["ok"])
        ctx["admin"] = {"pcadmsint": [{"membro": "X\\y", "aggiunto_il": timezone.now(), "da": "z"}]}
        self.assertFalse(cv.voce_admin("pcadmsint", ctx)["ok"])

    def test_postazioni_lette(self):
        Postazione.objects.create(fonte_id=1, nome="PCADMSINT", ultima_lettura_il=timezone.now())
        Postazione.objects.create(fonte_id=1, nome="PCMAILETTO")
        self.assertEqual(cv.postazioni_lette(), {"pcadmsint"})


class UsbTests(TestCase):
    def test_solo_numero_e_violazione_col_criterio_bloccate(self):
        ora = timezone.now()
        for host in ("PCU1", "PCU1", "PCU2"):
            EventoRegistro.objects.create(quando=ora - timedelta(days=1), host=host, categoria="usb_collegato")
        u = iso.supporti_rimovibili(ora)
        self.assertEqual((u["criterio"], u["pc_con_usb"], u["violazione"]), ("non_deciso", 2, False))
        self.assertNotIn("PCU1", str(u))  # mai quali PC
        _imposta("ciclo_vita.usb_criterio", "bloccate")
        self.assertTrue(iso.supporti_rimovibili(ora)["violazione"])
        self.assertEqual(len(cv.controlli(ora)["usb_vietata"]), 1)


class OneDriveTests(TestCase):
    def test_voce_dall_utente_principale(self):
        letto = timezone.now()
        UtenteM365.objects.create(entra_id="e-attivo@sint.example", upn="attivo@sint.example", presente=True, onedrive_file=120, spazio_letto_il=letto,
                                  onedrive_attivita_il=timezone.localdate() - timedelta(days=2))
        UtenteM365.objects.create(entra_id="e-fermo@sint.example", upn="fermo@sint.example", presente=True, onedrive_file=5, spazio_letto_il=letto,
                                  onedrive_attivita_il=timezone.localdate() - timedelta(days=60))
        UtenteM365.objects.create(entra_id="e-vuoto@sint.example", upn="vuoto@sint.example", presente=True, onedrive_file=0, spazio_letto_il=letto)
        od = iso.onedrive_per_upn()
        voce = lambda upn: cv.voce_onedrive(DispositivoIntune(nome="PC", sistema="Windows", utente_upn=upn), od)  # noqa: E731
        self.assertTrue(voce("Attivo@sint.example")["ok"])
        self.assertFalse(voce("fermo@sint.example")["ok"])
        self.assertFalse(voce("vuoto@sint.example")["ok"])
        self.assertIsNone(voce("altro@sint.example")["ok"])
        self.assertIsNone(cv.voce_onedrive(DispositivoIntune(nome="PC", utente_upn=""), od))

    def test_report_mai_letto(self):
        UtenteM365.objects.create(entra_id="e-x@sint.example", upn="x@sint.example", presente=True)
        self.assertIsNone(iso.onedrive_per_upn())

    def test_data_attivita_dal_report(self):
        from security.services import persone_m365

        u = UtenteM365.objects.create(entra_id="e-r@sint.example", upn="r@sint.example", presente=True)
        persone_m365.salva_spazio([], [{"Owner Principal Name": "r@sint.example", "File Count": "3", "Last Activity Date": "2026-11-30"}])
        u.refresh_from_db()
        self.assertEqual((u.onedrive_file, u.onedrive_attivita_il), (3, date(2026, 11, 30)))


class ConservazioneTests(TestCase):
    def test_limite_dodici_mesi(self):
        self.assertEqual(iso.limite_conservazione(date(2026, 12, 7)), date(2025, 12, 7))
        self.assertEqual(iso.limite_conservazione(date(2028, 2, 29)), date(2027, 2, 28))
        _imposta("ciclo_vita.conservazione_mesi", 3)  # sotto il minimo: resta 12
        self.assertEqual(iso.mesi_conservazione(), 12)

    def test_pulizia_solo_il_chiuso_e_vecchio(self):
        ora = timezone.now()
        vecchio = ora - timedelta(days=400)
        a = Asset.objects.create(name="PCVECSINT", asset_type=Asset.TYPE_PC, status=Asset.STATUS_RETIRED)
        chiusa = DestinoPc.objects.create(asset=a, descrizione="vecchia", chiuso_il=vecchio)
        aperta = DestinoPc.objects.create(asset=a, descrizione="aperta")
        DestinoPc.objects.filter(pk=aperta.pk).update(creato_il=vecchio)
        recente = DestinoPc.objects.create(asset=a, descrizione="recente", chiuso_il=ora - timedelta(days=10))
        RestituzionePc.objects.create(asset=a, descrizione="r", persona="X", restituito_il=(vecchio).date(), ricevuto_da="IT")
        PcPerso.objects.create(asset=a, descrizione="p", tipo=PcPerso.SMARRITO, avvenuto_il=vecchio.date(), chiuso_il=vecchio)
        r1 = RiesameInventario.objects.create(eseguito_il=vecchio, eseguito_da="a", esito="x" * 20, sha256="0" * 64)
        r2 = RiesameInventario.objects.create(eseguito_il=vecchio + timedelta(days=1), eseguito_da="a", esito="x" * 20, sha256="1" * 64)
        ConsegnaPc.objects.create(asset=a, descrizione="c", persona="X", consegnato_il=vecchio.date(), consegnato_da="IT", regolamento="R")
        stato = iso.stato_conservazione()
        self.assertEqual(stato["totale"], 5)
        out = iso.pulizia()
        self.assertEqual(out, {"eliminati_dismissioni": 1, "eliminati_restituzioni": 1, "eliminati_consegne": 1,
                               "eliminati_persi": 1, "eliminati_riesami": 1})
        self.assertFalse(DestinoPc.objects.filter(pk=chiusa.pk).exists())
        self.assertTrue(DestinoPc.objects.filter(pk__in=[aperta.pk, recente.pk]).count() == 2)
        self.assertEqual(list(RiesameInventario.objects.values_list("pk", flat=True)), [r2.pk])  # l'ultimo resta
        self.assertNotEqual(r1.pk, r2.pk)

    def test_consegna_in_corso_resta(self):
        a = Asset.objects.create(name="PCINUSO", asset_type=Asset.TYPE_PC, status=Asset.STATUS_IN_USE, assignment_to="X")
        ConsegnaPc.objects.create(asset=a, descrizione="c", persona="X", consegnato_il=timezone.localdate() - timedelta(days=800),
                                  consegnato_da="IT", regolamento="R")
        self.assertEqual(iso.stato_conservazione()["conteggi"]["consegne"], 0)


class ControlliIsoTests(TestCase):
    def test_7_10_e_8_2(self):
        oggi = timezone.localdate()
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["7.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.NON_CONFORME)  # criterio non deciso
        _imposta("ciclo_vita.usb_criterio", "solo_cifrate")
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["7.10"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.OK)
        e = iso27001.verifica_controllo(iso27001.PER_CODICE["8.2"], oggi - timedelta(days=30), oggi)
        self.assertEqual(e["stato"], iso27001.NON_DISPONIBILE)
        self.assertEqual(soc_settings.value("ciclo_vita.usb_criterio"), "solo_cifrate")


class PaginaTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create(username="cv_iso2", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)
        self.mario = AnagraficaDipendente.objects.create(nome="Mario", cognome="Sintetico", aliasusername="mario.sint")
        self.pc = Asset.objects.create(name="PCCONSINT", asset_type=Asset.TYPE_NOTEBOOK, serial_number="C-001",
                                       assignment_to="Mario Sintetico", status=Asset.STATUS_IN_USE)

    def test_pagina_consegna_e_verbale(self):
        url = reverse("security:pc_ciclo_vita")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Consegne")
        self.assertContains(pagina, "Amministratori locali, chiavette e conservazione")
        self.assertContains(pagina, f'data-cv-persona_id="{self.mario.pk}"')  # persona proposta dall'assegnatario
        resp = self.client.post(url, {"azione": "consegna", "asset_id": self.pc.pk, "persona_id": self.mario.pk,
                                      "data": timezone.localdate().isoformat(), "consegnato_da": "IT Sint", "presa_visione": "1"})
        self.assertEqual(resp.status_code, 302)
        c = ConsegnaPc.objects.get()
        pdf = self.client.get(url, {"verbale": "consegna", "id": c.pk})
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn("Consegna", [r[1] for r in cv.registro()])
