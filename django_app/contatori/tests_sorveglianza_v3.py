"""Sorveglianza asset critici, terzo giro: immagine ferma/nera, più controlli SNMP, UPS e causa principale,
escalation, manutenzione ricorrente, storico 30 giorni, mappa, semaforo a schermo intero, prova mensile con conferma,
ricerca e assistente. Dati sintetici: IP di documentazione 192.0.2.x, nomi inventati."""
from datetime import datetime, time, timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import sorveglianza as sv
from .models import ControlloSNMP, DispositivoSNMP, EventoSorveglianza, ImpostazioniSorveglianza, SorveglianzaAsset
from .tests import _AuthedClientMixin
from .tests_sorveglianza_v2 import NO, OK, _asset, _switch

S = SorveglianzaAsset.Stato


class ImmagineTests(TestCase):
    def setUp(self):
        self.cfg = sv.impostazioni()
        self.s = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-1", "Telecamera parcheggio", "192.0.2.41"),
                                                  snapshot_url="http://192.0.2.41/snap.jpg")
        self.ora = timezone.now()

    def test_immagine_ferma_dopo_la_soglia_e_nera_subito(self):
        esiti = {"ping": OK, "immagine": {"_hash": "a" * 64, "_luce": 120}}
        sv.valuta_immagine(self.s, esiti, self.ora, self.cfg)
        self.assertTrue(esiti["immagine"]["ok"])
        dopo = self.ora + timedelta(minutes=self.cfg.immagine_ferma_minuti + 1)
        esiti = {"ping": OK, "immagine": {"_hash": "a" * 64, "_luce": 120}}
        sv.valuta_immagine(self.s, esiti, dopo, self.cfg)
        self.assertFalse(esiti["immagine"]["ok"])
        self.assertIn("ferma", esiti["immagine"]["testo"])
        self.assertEqual(sv.verdetto(esiti)[0], S.ATTENZIONE)
        esiti = {"ping": OK, "immagine": {"_hash": "b" * 64, "_luce": 2}}
        sv.valuta_immagine(self.s, esiti, dopo, self.cfg)
        self.assertIn("nera", esiti["immagine"]["testo"])

    def test_giro_senza_fotogramma_tiene_l_ultimo_giudizio(self):
        self.s.ultimo_esito = {"immagine": {"ok": False, "testo": "immagine ferma da 2 ore"}}
        esiti = {"ping": OK, "immagine": {"_saltato": True}}
        sv.valuta_immagine(self.s, esiti, self.ora, self.cfg)
        self.assertFalse(esiti["immagine"]["ok"])

    def test_fotogramma_vero_con_pillow(self):
        import io

        from PIL import Image

        buf = io.BytesIO()
        Image.new("RGB", (32, 24), (200, 200, 200)).save(buf, "JPEG")

        class Risposta(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        with mock.patch("urllib.request.OpenerDirector.open", return_value=Risposta(buf.getvalue())):
            impronta, luce = sv.scarica_fotogramma("http://192.0.2.41/snap.jpg", "utente", "segreto-sintetico")
        self.assertEqual(len(impronta), 64)
        self.assertGreater(luce, 150)


class ControlliSnmpTests(TestCase):
    def test_piu_controlli_con_soglie(self):
        a = _asset("NVR-V3-1", "Videoregistratore", "192.0.2.50", tipo="CCTV")
        DispositivoSNMP.objects.create(nome="NVR", host="192.0.2.50", categoria="TVCC_NVR", asset=a)
        s = SorveglianzaAsset.objects.create(asset=a)
        ControlloSNMP.objects.create(sorveglianza=s, etichetta="Disco 1", oid="1.3.6.1.4.1.99999.1", valore="1")
        ControlloSNMP.objects.create(sorveglianza=s, etichetta="Giorni di archivio", oid="1.3.6.1.4.1.99999.2",
                                     confronto="ALMENO", valore="30")
        sv.prepara(s)
        with mock.patch("contatori.snmp.leggi_oids", return_value=({"1.3.6.1.4.1.99999.1": "1", "1.3.6.1.4.1.99999.2": "12"}, {})):
            esiti = sv.controlla_snmp_extra(s)
        self.assertEqual([e["ok"] for e in esiti], [True, False])
        self.assertIn("atteso ≥ 30", esiti[1]["testo"])
        stato, motivo = sv.verdetto({"ping": OK, "extra": esiti})
        self.assertEqual(stato, S.ATTENZIONE)
        self.assertIn("Giorni di archivio", motivo)

    def test_migrazione_copia_il_controllo_singolo(self):
        from importlib import import_module

        mig = import_module("contatori.migrations.0057_sorveglianza_v3")
        self.assertTrue(callable(mig.copia_controllo_extra))


class CausaEscalationTests(TestCase):
    def setUp(self):
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={
            "soglia": 1, "escalation_minuti": 30, "escalation_destinatari": "secondo.livello@example.test"})
        _, self.disp = _switch()
        self.ups = DispositivoSNMP.objects.create(nome="UPS rack", host="192.0.2.9", categoria="UPS")
        self.a = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-2", "Telecamera nord", "192.0.2.42"), stato=S.OK,
                                                  switch=self.disp, porta_switch="Gi1/0/3", ups=self.ups)
        self.b = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-3", "Telecamera sud", "192.0.2.43"), stato=S.OK,
                                                  ups=self.ups)

    def test_ups_a_batteria_una_sola_email_con_la_causa(self):
        batteria = {"ok": False, "testo": "UPS rack: a batteria (manca la corrente)"}
        with mock.patch("contatori.sorveglianza._manda", return_value=1) as manda, \
                mock.patch("contatori.sorveglianza._evento_soc"):
            coda, cfg, ora = [], sv.impostazioni(), timezone.now()
            for s in (self.a, self.b):
                sv.applica(s, {"ping": NO, "ups": batteria}, ora, cfg, coda=coda)
            sv.spedisci(coda, cfg)
        self.assertEqual(manda.call_count, 1)
        self.assertIn("Mancanza corrente", manda.call_args[0][0])
        self.a.refresh_from_db()
        self.assertIn("mancanza corrente", self.a.ultimo_esito["causa"])

    def test_switch_muto_e_la_causa(self):
        esiti = {"ping": NO, "porta": {"ok": None, "testo": "lo switch non risponde"}}
        self.assertIn("SW-T-1", sv.causa(self.a, esiti))

    def test_escalation_una_volta_senza_presa_in_carico(self):
        prima = timezone.now() - timedelta(minutes=45)
        SorveglianzaAsset.objects.filter(pk=self.a.pk).update(stato=S.GIU, stato_dal=prima)
        with mock.patch("contatori.sorveglianza._manda", return_value=1) as manda:
            self.assertEqual(sv.escalation(sv.impostazioni(), timezone.now()), 1)
            self.assertEqual(sv.escalation(sv.impostazioni(), timezone.now()), 0)
        self.assertEqual(manda.call_args.kwargs["a"], ["secondo.livello@example.test"])
        self.assertTrue(manda.call_args.kwargs["teams"])
        self.assertTrue(EventoSorveglianza.objects.filter(tipo="ESCALATION", sorveglianza=self.a).exists())

    def test_presa_in_carico_ferma_l_escalation(self):
        SorveglianzaAsset.objects.filter(pk=self.a.pk).update(stato=S.GIU, stato_dal=timezone.now() - timedelta(hours=2),
                                                              preso_in_carico_il=timezone.now(), preso_in_carico_da="Tecnico")
        with mock.patch("contatori.sorveglianza._manda", return_value=1):
            self.assertEqual(sv.escalation(sv.impostazioni(), timezone.now()), 0)

    def test_teams_un_messaggio_per_destinatario(self):
        from automazioni.models import AutomationDeliveryEndpoint, AutomationDeliveryEndpointType

        ep = AutomationDeliveryEndpoint.objects.create(code="teams-prova", name="Teams prova", is_active=True,
                                                       endpoint_type=AutomationDeliveryEndpointType.TEAMS_FLOW_WEBHOOK,
                                                       endpoint_url="https://flow.example.test/hook")
        cfg = sv.impostazioni()
        cfg.teams_endpoint = ep
        risposta = mock.Mock(status_code=200)
        with mock.patch("automazioni.services._perform_http_request", return_value=risposta) as post, \
                mock.patch("automazioni.services._http_response_error", return_value=""):
            n = sv.manda_teams("Prova", "testo", cfg, a=["uno@example.test", "due@example.test"])
        self.assertEqual(n, 2)
        self.assertEqual(post.call_args.kwargs["body"]["recipient_email"], "due@example.test")


class ManutenzioneRicorrenteTests(TestCase):
    def test_finestra_anche_a_cavallo_della_mezzanotte(self):
        s = SorveglianzaAsset(manut_giorni="6", manut_dalle=time(23, 0), manut_alle=time(2, 0))
        tz = timezone.get_current_timezone()
        domenica = datetime(2026, 12, 6, 23, 30, tzinfo=tz)    # domenica
        lunedi = datetime(2026, 12, 7, 1, 30, tzinfo=tz)       # lunedì notte = coda della domenica
        self.assertTrue(s.in_manutenzione_ricorrente(domenica))
        self.assertTrue(s.in_manutenzione_ricorrente(lunedi))
        self.assertFalse(s.in_manutenzione_ricorrente(datetime(2026, 12, 7, 3, 0, tzinfo=tz)))
        self.assertFalse(s.in_manutenzione_ricorrente(datetime(2026, 12, 5, 23, 30, tzinfo=tz)))


class ProvaMensileTests(_AuthedClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"destinatari": "it@example.test", "prova_sollecito_ore": 24})
        self.s = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-4", "Telecamera reception", "192.0.2.44"), stato=S.OK)
        SorveglianzaAsset.objects.filter(pk=self.s.pk).update(creato_il=timezone.now() - timedelta(days=60))

    def test_prova_automatica_una_volta_al_mese_nei_feriali(self):
        tz = timezone.get_current_timezone()
        lunedi = datetime(2026, 12, 7, 9, 30, tzinfo=tz)
        with mock.patch("contatori.sorveglianza._manda", return_value=1), mock.patch("contatori.sorveglianza._evento_soc"), \
                mock.patch("contatori.sorveglianza.esegui_controlli") as controlli:
            self.assertIsNone(sv.prova_automatica(sv.impostazioni(), datetime(2026, 12, 6, 10, 0, tzinfo=tz)))  # domenica
            self.assertIsNotNone(sv.prova_automatica(sv.impostazioni(), lunedi))
            self.assertIsNone(sv.prova_automatica(sv.impostazioni(), lunedi + timedelta(hours=1)))
        controlli.assert_not_called()   # dentro il giro non rifà i controlli

    def test_conferma_dal_pulsante_e_sollecito_se_nessuno_conferma(self):
        with mock.patch("contatori.sorveglianza._manda", return_value=1) as manda, mock.patch("contatori.sorveglianza._evento_soc"), \
                mock.patch("contatori.sorveglianza.esegui_controlli", return_value={"ping": OK}):
            e = sv.prova_allarme("tecnico")
        self.assertIn("conferma", manda.call_args.kwargs["pulsante"][1])
        url = reverse("contatori:sorveglianza_conferma", args=[e.pk])
        self.assertContains(self.client.get(url), "Ho ricevuto la prova")
        self.client.post(url)
        e.refresh_from_db()
        self.assertTrue(e.confermata_il)
        self.assertIn("confermata", e.testo)
        e2 = EventoSorveglianza.objects.create(tipo="PROVA", inizio=timezone.now() - timedelta(hours=30), testo="prova")
        with mock.patch("contatori.sorveglianza._manda", return_value=1) as manda:
            self.assertEqual(sv.sollecito_prova(sv.impostazioni(), timezone.now()), 1)
            self.assertEqual(sv.sollecito_prova(sv.impostazioni(), timezone.now()), 0)
        self.assertIn("NON confermata", manda.call_args[0][0])
        e2.refresh_from_db()
        self.assertIn("sollecitata", e2.dettaglio)


class PagineTests(_AuthedClientMixin, TestCase):
    def test_storico_30_giorni_per_giorno_e_ora(self):
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-5", "Telecamera officina", "192.0.2.45"))
        SorveglianzaAsset.objects.filter(pk=s.pk).update(creato_il=timezone.now() - timedelta(days=40))
        s.refresh_from_db()
        ieri = timezone.localtime() .replace(hour=10, minute=0, second=0, microsecond=0) - timedelta(days=1)
        EventoSorveglianza.objects.create(sorveglianza=s, tipo="GIU", inizio=ieri, fine=ieri + timedelta(minutes=90))
        barre = sv.storico_barre([s])[s.pk]
        self.assertEqual(len(barre["giorni"]), 30)
        giorno = barre["giorni"][-2]
        self.assertEqual((giorno["minuti"], giorno["colore"]), (90, "rosso"))
        self.assertEqual([o["minuti"] for o in giorno["ore"][10:12]], [60, 30])
        r = self.client.get(reverse("contatori:sorveglianza"))
        self.assertContains(r, "sv-barre")
        self.assertContains(r, "ora per ora")

    def test_modifica_salva_controlli_immagine_ups_manutenzione_senza_password_nell_audit(self):
        ups = DispositivoSNMP.objects.create(nome="UPS sala", host="192.0.2.8", categoria="UPS")
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-6", "Telecamera magazzino", "192.0.2.46"))
        with mock.patch("contatori.views_sorveglianza.log_action") as log:
            self.client.post(reverse("contatori:sorveglianza_modifica", args=[s.pk]), {
                "ping": "1", "attivo": "1", "snapshot_url": "http://192.0.2.46/snap.jpg", "snapshot_utente": "lettore",
                "snapshot_password": "segreto-sintetico", "ups": ups.pk, "manut_giorni": ["6"], "manut_dalle": "03:00",
                "manut_alle": "04:00", "manut_motivo_ricorrente": "riavvio settimanale",
                "ctl_etichetta": ["Disco 1", ""], "ctl_oid": ["1.3.6.1.4.1.99999.1", ""], "ctl_confronto": ["UGUALE", "UGUALE"],
                "ctl_valore": ["1", ""]})
        s.refresh_from_db()
        self.assertEqual((s.ups_id, s.manut_giorni, s.snapshot_utente), (ups.pk, "6", "lettore"))
        self.assertEqual(s.snapshot_password, "segreto-sintetico")
        self.assertEqual(s.controlli_snmp.count(), 1)
        self.assertNotIn("segreto-sintetico", str(log.call_args))

    def test_mappa_e_semaforo_schermo_intero(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from assets.models import PlantLayout, PlantLayoutMarker

        a = _asset("CAM-V3-7", "Telecamera cancello", "192.0.2.47")
        SorveglianzaAsset.objects.create(asset=a, stato=S.GIU, stato_dal=timezone.now())
        png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00"
               b"\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")
        layout = PlantLayout.objects.create(name="Stabilimento prova", is_active=True,
                                            image=SimpleUploadedFile("pianta.png", png, content_type="image/png"))
        PlantLayoutMarker.objects.create(layout=layout, asset=a, x_percent=40, y_percent=60)
        r = self.client.get(reverse("contatori:sorveglianza_mappa"))
        self.assertContains(r, "Stabilimento prova")
        self.assertContains(r, "sem-punto rosso")
        r = self.client.get(reverse("contatori:sorveglianza_semaforo") + "?schermo=1")
        self.assertContains(r, "data-sem-suono")
        self.assertNotContains(r, 'http-equiv="refresh"')


class RicercaTests(_AuthedClientMixin, TestCase):
    def test_fonte_cerca_e_brani(self):
        from types import SimpleNamespace

        from .ricerca_fonti import FonteAssetCritico

        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-V3-8", "Telecamera cancello est", "192.0.2.48"), stato=S.GIU,
                                             stato_dal=timezone.now(), ultimo_esito={"motivo": "non risponde a niente"})
        EventoSorveglianza.objects.create(sorveglianza=s, tipo="GIU", inizio=timezone.now() - timedelta(hours=1))
        f = FonteAssetCritico()
        with mock.patch("contatori.ricerca_fonti._path_ok", return_value=True):
            righe = f.cerca(SimpleNamespace(user=None), "cancello est")
        self.assertEqual(righe[0]["label"], "Telecamera cancello est")
        self.assertIn("Non raggiungibile", righe[0]["sub"])
        brano = next(iter(f.brani()))
        testo = "\n".join(brano.righe)
        self.assertIn("non risponde a niente", testo)
        self.assertIn("ancora in corso", testo)
        self.assertTrue(f.firma())

    def test_registrata_nelle_fonti(self):
        from core.ricerca_contenuti import MODULI

        self.assertIn("contatori", MODULI)
