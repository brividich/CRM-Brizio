"""Ciclo di vita dei dispositivi verso ISO 27001: LAPS, Windows aggiornato, telefoni e tablet, restituzione all'uscita,
smarriti o rubati con incidente, quattro occhi e fornitore qualificato, RENTRI, riesame dell'inventario, controlli ISO
e pacchetto mensile. Dati sintetici."""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from anagrafica.models import DipendenteAnagraficaAziendale, Fornitore
from assets.models import Asset, DispositivoIntune
from core.legacy_models import AnagraficaDipendente
from core.models import UserOnboarding
from security.models import (
    CredenzialeLaps,
    DestinoPc,
    PcPerso,
    RestituzionePc,
    RiesameInventario,
    SecurityIncident,
    SecurityLetturaLog,
)
from security.services import ciclo_vita_iso as iso
from security.services import ciclo_vita_pc as cv
from security.services import entra_dispositivi as ed
from security.services import iso27001, iso_pacchetto

ENTRA_A = "11111111-2222-3333-4444-555555555555"
ENTRA_B = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _lettura_ok(laps=True):
    riep = {"dispositivi": {"dispositivi": 1}, "chiavi_bitlocker": {"chiavi": 0},
            "laps": {"pc_con_laps": 1} if laps else {"errore": "403", "da_autorizzare": ed.PERMESSO_LAPS}}
    SecurityLetturaLog.objects.create(codice="entra_dispositivi", stato=SecurityLetturaLog.OK, riepilogo=riep, finita_il=timezone.now())


class DotazioneTests(TestCase):
    def _riga(self, d, asset=None):
        return {"intune": d, "asset": asset, "watchguard": True, "sistema": None, "nome": d.nome, "key": d.nome.lower()}

    def test_laps_solo_elenco_e_voce(self):
        ed.applica_laps([{"id": ENTRA_A, "deviceName": "PCSINT01", "lastBackupDateTime": "2026-12-01T08:00:00Z"}])
        c = CredenzialeLaps.objects.get()
        self.assertEqual((c.device_id, c.nome), (ENTRA_A, "PCSINT01"))
        self.assertFalse(hasattr(c, "password"))
        _lettura_ok()
        laps = ed.device_con_laps()
        self.assertEqual(laps, {ENTRA_A})
        con = DispositivoIntune(nome="PCSINT01", sistema="Windows", entra_device_id=ENTRA_A)
        senza = DispositivoIntune(nome="PCSINT02", sistema="Windows", entra_device_id=ENTRA_B)
        self.assertTrue(cv.voce_laps(con, laps)["ok"])
        self.assertFalse(cv.voce_laps(senza, laps)["ok"])
        # LAPS non in uso (nessun PC lo salva): il controllo non si applica.
        self.assertIsNone(cv.voce_laps(senza, None))

    def test_laps_senza_permesso_non_controlla(self):
        CredenzialeLaps.objects.create(device_id=ENTRA_A)
        _lettura_ok(laps=False)
        self.assertIsNone(ed.device_con_laps())

    def test_windows_aggiornato_rispetto_alla_seconda_revisione(self):
        for i, rev in enumerate((4000, 4100, 4200)):
            DispositivoIntune.objects.create(intune_id=f"w{i}", nome=f"PCW{i}", sistema="Windows", versione_sistema=f"10.0.26100.{rev}", presente=True)
        rev = cv.revisioni_seconde()
        self.assertEqual(rev[26100], 4100)
        ultimo = DispositivoIntune(versione_sistema="10.0.26100.4200", sistema="Windows")
        penultimo = DispositivoIntune(versione_sistema="10.0.26100.4100", sistema="Windows")
        vecchio = DispositivoIntune(versione_sistema="10.0.26100.4000", sistema="Windows")
        self.assertTrue(cv.voce_aggiornato(ultimo, rev)["ok"])
        self.assertTrue(cv.voce_aggiornato(penultimo, rev)["ok"])  # appena uscito l'aggiornamento: non conta
        self.assertFalse(cv.voce_aggiornato(vecchio, rev)["ok"])

    def test_telefono_solo_controlli_mobili(self):
        tel = DispositivoIntune.objects.create(intune_id="m1", nome="IPHONE-SINT", sistema="iOS", cifrato=True, conformita="compliant", presente=True)
        r = self._riga(tel)
        r["watchguard"] = False
        self.assertEqual(cv.categoria(r), "mobile")
        codici = [v["codice"] for v in cv.dotazione(r, {"chiavi": None, "laps": None, "revisioni": {}})]
        self.assertEqual(codici, ["cifrato", "intune", "asset"])
        self.assertNotIn("epdr", codici)


class _Persone(TestCase):
    def setUp(self):
        self.oggi = timezone.localdate()
        self.ex = AnagraficaDipendente.objects.create(nome="Ex", cognome="Sintetico", aliasusername="ex.sint")
        DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=self.ex.pk, data_cessazione=self.oggi - timedelta(days=20))
        self.pc = Asset.objects.create(name="PCEXSINT", asset_type=Asset.TYPE_NOTEBOOK, serial_number="EX-001",
                                       assignment_to="Ex Sintetico", status=Asset.STATUS_IN_USE)


class RestituzioneTests(_Persone):
    def test_ex_con_pc_da_restituire_poi_riconsegna(self):
        x = iso.da_restituire()
        self.assertEqual(len(x), 1)
        self.assertEqual((x[0]["asset"], x[0]["persona"], x[0]["giorni"]), (self.pc, "Ex Sintetico", 20))
        self.assertIn("ciclo_vita.alert.restituzione", [cv.ALERT_CONTROLLI[k][0] for k in cv.ALERT_CONTROLLI])
        self.assertEqual(len(cv.controlli()["restituzione"]), 1)
        r = iso.registra_restituzione(self.pc, persona_id=self.ex.pk, persona="Ex Sintetico", cessato_il=x[0]["cessato_il"],
                                      restituito_il=self.oggi, ricevuto_da="IT Sint", condizioni="integro", poi=RestituzionePc.POI_RIUSO,
                                      utente="tester")
        self.pc.refresh_from_db()
        self.assertEqual((self.pc.assignment_to, self.pc.status), ("", Asset.STATUS_IN_STOCK))
        self.assertEqual(r.destino.stato, DestinoPc.RIUSO)
        self.assertEqual(iso.da_restituire(), [])
        pdf = iso.verbale_restituzione_pdf(r)
        self.assertTrue(pdf.startswith(b"%PDF"))
        import fitz

        pagina = fitz.open(stream=pdf, filetype="pdf")[0].rect
        self.assertLess(pagina.width, pagina.height)  # n.16: verbale in A4 verticale
        self.assertTrue(any(riga[1] == "Restituzione" for riga in cv.registro()))

    def test_controllo_iso_5_11_non_conforme_oltre_7_giorni(self):
        esito = iso27001._v_5_11(self.oggi.replace(day=1), self.oggi)
        self.assertEqual(esito["stato"], iso27001.NON_CONFORME)
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=self.ex.pk).update(data_cessazione=self.oggi - timedelta(days=2))
        self.assertEqual(iso27001._v_5_11(self.oggi.replace(day=1), self.oggi)["stato"], iso27001.ATTENZIONE)

    def test_data_futura_rifiutata(self):
        with self.assertRaises(ValueError):
            iso.registra_restituzione(self.pc, persona_id=None, persona="x", cessato_il=None, restituito_il=self.oggi + timedelta(days=1),
                                      ricevuto_da="IT", poi=RestituzionePc.POI_MAGAZZINO)


class PersoTests(_Persone):
    def test_segnala_apre_incidente_e_chiude(self):
        DispositivoIntune.objects.create(intune_id="p1", nome="PCEXSINT", sistema="Windows", cifrato=False, asset=self.pc, presente=True,
                                         ultima_sync=timezone.now())
        p = iso.segnala_perso(self.pc, tipo=PcPerso.RUBATO, avvenuto_il=self.oggi, dove="treno", utente="tester")
        inc = p.incidente
        self.assertEqual((inc.category, inc.severity), ("physical", "high"))
        self.assertIn("NON cifrato", inc.description)
        self.assertEqual(list(inc.assets.all()), [self.pc])
        self.assertIs(p.cifrato, False)
        with self.assertRaises(ValueError):
            iso.segnala_perso(self.pc, tipo=PcPerso.SMARRITO, avvenuto_il=self.oggi)  # già aperta
        with self.assertRaises(ValueError):
            iso.chiudi_perso(p, ritrovato=False, quando=None, utente="tester")  # contenimento incompleto
        for voce, _ in PcPerso.CHECKLIST:
            if voce in iso.mancanti_perso(p) or not (p.checklist.get(voce) or {}).get("fatto"):
                p.checklist.setdefault(voce, {})
                iso.spunta_perso(p, voce, "", "tester")
        self.assertEqual(iso.mancanti_perso(p), [])
        iso.chiudi_perso(p, ritrovato=False, quando=None, utente="tester")
        self.pc.refresh_from_db()
        self.assertEqual(self.pc.status, Asset.STATUS_RETIRED)
        self.assertTrue(inc.logs.filter(action="note").exists() if hasattr(inc, "logs") else True)

    def test_ritrovato_lascia_asset(self):
        p = iso.segnala_perso(self.pc, tipo=PcPerso.SMARRITO, avvenuto_il=self.oggi)
        self.assertEqual(p.incidente.severity, "high")  # cifratura non nota = dati forse leggibili
        iso.chiudi_perso(p, ritrovato=True, quando=self.oggi, utente="tester")
        self.pc.refresh_from_db()
        self.assertEqual(self.pc.status, Asset.STATUS_IN_USE)
        self.assertEqual(p.ritrovato_il, self.oggi)


class QuattroOcchiTests(TestCase):
    def setUp(self):
        self.asset = Asset.objects.create(name="PCDISMSINT", asset_type=Asset.TYPE_PC, serial_number="D-001")
        self.d = cv.apri_a_mano(self.asset, stato=DestinoPc.IN_ATTESA, utente="tecnico")
        for voce, _ in DestinoPc.CHECKLIST:
            cv.registra(self.d, "spunta", {"voce": voce}, "tecnico")

    def test_seconda_persona_obbligatoria(self):
        oggi = timezone.localdate().isoformat()
        cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_SOVRASCRITTURA, "data": oggi}, "tecnico")
        self.d.refresh_from_db()
        self.assertIsNone(self.d.chiuso_il)
        self.assertIn("Verifica di una seconda persona (quattro occhi)", cv.mancanti(self.d))
        with self.assertRaises(ValueError):
            cv.registra(self.d, "approva", {}, "TECNICO")
        cv.registra(self.d, "approva", {}, "responsabile")
        self.d.refresh_from_db()
        self.assertEqual(self.d.approvato_da, "responsabile")
        self.assertIsNotNone(self.d.chiuso_il)
        self.assertTrue(any("verificato da responsabile" in r[6] for r in cv.registro() if r[1] == "Dismissione"))

    def test_riuso_interno_non_serve(self):
        cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_REINSTALLAZIONE, "data": timezone.localdate().isoformat()}, "tecnico")
        self.d.refresh_from_db()
        self.assertFalse(cv.serve_approvazione(self.d))
        self.assertIsNotNone(self.d.chiuso_il)

    def test_fornitore_senza_contratto_rifiutato(self):
        f = Fornitore.objects.create(ragione_sociale="Ditta RAEE Sint")
        with self.assertRaises(ValueError) as e:
            cv.registra(self.d, "cancellazione", {"metodo": DestinoPc.METODO_DISTRUZIONE, "data": timezone.localdate().isoformat(),
                                                  "fornitore": str(f.pk)}, "tecnico")
        self.assertIn("nessun contratto", str(e.exception))
        self.d.refresh_from_db()
        self.assertIsNone(self.d.cancellato_il)

    def test_rentri_formulario(self):
        from rentri.models import RegistroRifiuti

        RegistroRifiuti.objects.create(tipo="S", data=date(2026, 12, 1), arrivo_fir="FIR ABC123/26", codice="160214")
        RegistroRifiuti.objects.create(tipo="S", data=date(2026, 12, 2), arrivo_fir="FIR ABC123/26 bis", annullato=True)
        self.assertEqual(len(iso.rentri_formulario("ABC123")), 1)
        self.assertEqual(iso.rentri_formulario("AB"), [])


class RiesameTests(TestCase):
    def test_riesame_con_impronta_e_scadenza(self):
        self.assertTrue(iso.stato_riesame()["scaduto"])
        self.assertEqual(iso27001._v_5_9(date(2026, 12, 1), date(2026, 12, 7))["stato"], iso27001.NON_CONFORME)
        with self.assertRaises(ValueError):
            iso.esegui_riesame(cv.quadro(), esito="ok", utente="it")
        r = iso.esegui_riesame(cv.quadro(), esito="Verificate tutte le sezioni, nessuna anomalia da giustificare.", utente="it")
        self.assertEqual(len(r.sha256), 64)
        self.assertIn("destini", r.conteggi)
        st = iso.stato_riesame()
        self.assertFalse(st["scaduto"])
        self.assertEqual(st["giorni"], iso.RIESAME_GIORNI)
        self.assertTrue(iso.verbale_riesame_pdf(r).startswith(b"%PDF"))
        RiesameInventario.objects.filter(pk=r.pk).update(eseguito_il=timezone.now() - timedelta(days=iso.RIESAME_GIORNI + 1))
        self.assertEqual(len(cv.controlli()["riesame"]), 1)

    def test_pacchetto_iso_con_ciclo_di_vita(self):
        righe = iso_pacchetto.ciclo_vita(date(2026, 11, 1), date(2026, 11, 30))
        etichette = [r[0] for r in righe]
        self.assertIn("Dotazione minima completa (%)", etichette)
        self.assertIn("Ultimo riesame dell'inventario", etichette)
        self.assertIn("5.11", iso27001.PER_CODICE)
        self.assertIn("8.1", iso27001.PER_CODICE)


class PaginaTests(_Persone):
    def setUp(self):
        super().setUp()
        self.user = get_user_model().objects.create(username="cv_iso", is_staff=True, is_superuser=True)
        UserOnboarding.objects.create(user=self.user, completed=True)
        self.client.force_login(self.user)

    def test_pagina_restituzione_e_verbale(self):
        url = reverse("security:pc_ciclo_vita")
        pagina = self.client.get(url)
        self.assertContains(pagina, "Restituzioni da fare")
        self.assertContains(pagina, "Riesame dell'inventario")
        self.assertContains(pagina, "Smarriti o rubati")
        self.assertContains(pagina, "Ex Sintetico")
        resp = self.client.post(url, {"azione": "restituzione", "asset_id": self.pc.pk, "data": self.oggi.isoformat(),
                                      "ricevuto_da": "IT Sint", "poi": RestituzionePc.POI_MAGAZZINO})
        self.assertEqual(resp.status_code, 302)
        r = RestituzionePc.objects.get()
        self.assertEqual((r.persona, r.persona_id), ("Ex Sintetico", self.ex.pk))
        pdf = self.client.get(url, {"verbale": "restituzione", "id": r.pk})
        self.assertEqual(pdf["Content-Type"], "application/pdf")

    def test_segnala_perso_dalla_pagina(self):
        url = reverse("security:pc_ciclo_vita")
        self.client.post(url, {"azione": "perso", "asset_id": self.pc.pk, "tipo": PcPerso.SMARRITO, "data": self.oggi.isoformat()})
        self.assertEqual(SecurityIncident.objects.filter(category="physical").count(), 1)
        self.assertContains(self.client.get(url), "PCEXSINT")
