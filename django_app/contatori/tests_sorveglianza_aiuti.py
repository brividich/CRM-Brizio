"""Asset critici, aiuti «cosa fare»: riquadro Da fare adesso, messa a punto, pulsante giusto sulla riga, «Cosa
controllare» con le verifiche nello storico, «Usa i suggerimenti» in blocco, frase del Semaforo, guardia di Windows.
Dati sintetici: IP di documentazione 192.0.2.x, nomi inventati."""
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import sorveglianza as sv
from .models import EventoSorveglianza, ImpostazioniSorveglianza, SorveglianzaAsset
from .tests import _AuthedClientMixin
from .tests_sorveglianza_v2 import NO, OK, _asset, _switch

S = SorveglianzaAsset.Stato


class CosaControllareTests(TestCase):
    def test_lista_dagli_esiti(self):
        _, disp = _switch("SW-AI-1", "192.0.2.3")
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-1", "Telecamera ingresso", "192.0.2.61"), switch=disp,
                                             porta_switch="Gi1/0/7", porta_tcp=554)
        s.ultimo_esito = {"ping": NO, "porta": {"ok": False, "testo": "porta Gi1/0/7 di Switch senza collegamento (cavo...)"}}
        voci = sv.cosa_controllare(s)
        self.assertIn("cavo", voci[0])
        s.ultimo_esito = {"ping": OK, "tcp": NO}
        self.assertIn("porta 554", sv.cosa_controllare(s)[0])
        s.ultimo_esito = {"ping": OK, "immagine": {"ok": False, "testo": "immagine nera (luminosità 2 su 255)"}}
        self.assertIn("nera", sv.cosa_controllare(s)[0])
        s.ultimo_esito = {"ups": {"ok": False, "testo": "UPS sala: a batteria (manca la corrente)"}, "ping": NO}
        self.assertIn("corrente", sv.cosa_controllare(s)[0])
        s.ultimo_esito = {}
        self.assertEqual(len(sv.cosa_controllare(s)), 1)


class DaFareTests(TestCase):
    def setUp(self):
        self.cfg = sv.impostazioni()

    def _sorvegliati(self):
        out = list(SorveglianzaAsset.objects.select_related("asset", "switch"))
        for s in out:
            s.sugg = None
        return out

    def test_messa_a_punto_e_cadute(self):
        passi = sv.messa_a_punto(self.cfg, [])
        self.assertFalse(next(p for p in passi if p["chiave"] == "asset")["fatto"])
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-2", "Telecamera magazzino", "192.0.2.62"), stato=S.GIU,
                                             stato_dal=timezone.now())
        sorv = self._sorvegliati()
        passi = {p["chiave"]: p for p in sv.messa_a_punto(self.cfg, sorv)}
        self.assertTrue(passi["asset"]["fatto"])
        self.assertFalse(passi["switch"]["fatto"])
        self.assertEqual(passi["switch"]["bersaglio"], f"sv-mod-{s.pk}")
        self.assertFalse(passi["fotogramma"]["fatto"])
        self.assertFalse(passi["guardia"]["fatto"])
        voci = sv.da_fare(self.cfg, sorv, gestione=True)
        self.assertIn("ferma", voci[0]["testo"])          # nessun giro ancora: prima di tutto la sorveglianza ferma
        self.cfg.ultimo_giro = timezone.now()
        voci = sv.da_fare(self.cfg, sorv, gestione=True)
        self.assertEqual(voci[0]["livello"], "danger")
        self.assertEqual(voci[0]["bersaglio"], f"sv-cc-{s.pk}")
        # chi non gestisce vede la caduta ma senza pulsante
        voci = sv.da_fare(self.cfg, sorv, gestione=False)
        self.assertEqual(voci[0]["azione"], "")

    def test_guardia_windows_vista(self):
        self.assertFalse(sv.guardia_windows()["ok"])
        with mock.patch("contatori.sorveglianza.guardia", return_value={"ferma": False}):
            call_command("sorveglianza_guardia", stdout=mock.MagicMock())
        self.assertTrue(sv.guardia_windows()["ok"])
        dopo = timezone.now() + timedelta(minutes=sv.GUARDIA_WINDOWS_MINUTI + 1)
        self.assertFalse(sv.guardia_windows(ora=dopo)["ok"])


class PaginaAiutiTests(_AuthedClientMixin, TestCase):
    def test_riquadro_pulsanti_e_aiuti(self):
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-3", "Telecamera cortile", "192.0.2.63"), stato=S.GIU,
                                             stato_dal=timezone.now(), ultimo_esito={"ping": NO, "motivo": "non risponde a: ping"})
        r = self.client.get(reverse("contatori:sorveglianza"))
        self.assertContains(r, "Da fare adesso")
        self.assertContains(r, "Messa a punto")
        self.assertContains(r, f'id="sv-cc-{s.pk}"')
        self.assertContains(r, "Salva e ricontrolla ora")
        self.assertContains(r, 'class="sv-q"')
        self.assertNotContains(r, '>Controlla ora<')   # con «Cosa controllare» il ricontrollo è nella finestra

    def test_verifica_nello_storico_e_presa_in_carico(self):
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-4", "Telecamera rampa", "192.0.2.64"), stato=S.GIU,
                                             stato_dal=timezone.now())
        r = self.client.post(reverse("contatori:sorveglianza_verifica", args=[s.pk]),
                             {"fatto": ["Controlla il cavo"], "nota": "cavo rimesso", "poi": "occupo"})
        self.assertEqual(r.status_code, 302)
        e = EventoSorveglianza.objects.get(sorveglianza=s, tipo=EventoSorveglianza.Tipo.VERIFICA)
        self.assertIn("Controlla il cavo", e.testo)
        self.assertIn("cavo rimesso", e.testo)
        s.refresh_from_db()
        self.assertTrue(s.preso_in_carico_da)

    def test_usa_tutti_i_suggerimenti(self):
        _, disp = _switch("SW-AI-2", "192.0.2.4")
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-5", "Telecamera tettoia", "192.0.2.65"))
        sug = {"switch": disp, "porta": "Gi1/0/9", "fonte": "tabella MAC", "if_index": None}
        with mock.patch("contatori.sorveglianza.suggerimento", return_value=sug), \
                mock.patch("contatori.sorveglianza.scrivi_su_asset", return_value=""):
            r = self.client.post(reverse("contatori:sorveglianza_suggerimenti"))
        self.assertEqual(r.status_code, 302)
        s.refresh_from_db()
        self.assertEqual((s.switch_id, s.porta_switch), (disp.pk, "Gi1/0/9"))

    def test_frase_del_semaforo(self):
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"istruzioni_semaforo": "Chiama l'IT all'interno 999"})
        SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-6", "Telecamera varco", "192.0.2.66"))
        r = self.client.get(reverse("contatori:sorveglianza_semaforo"))
        self.assertContains(r, "Chiama l&#x27;IT all&#x27;interno 999")

    def test_prova_allarme_sempre_raggiungibile(self):
        """n.34 del 09/12 «non trovo il pulsante»: in testata, in Impostazioni (#sv-prova) e, se la prova non è
        confermata, «Rifai la prova» nella messa a punto invece del passo senza pulsante."""
        SorveglianzaAsset.objects.create(asset=_asset("CAM-AI-7", "Telecamera sintetica", "192.0.2.67"))
        r = self.client.get(reverse("contatori:sorveglianza"))
        self.assertContains(r, 'id="sv-prova-form"')
        self.assertContains(r, 'form="sv-prova-form"')
        self.assertContains(r, "Nessuna prova fatta finora")
        EventoSorveglianza.objects.create(tipo=EventoSorveglianza.Tipo.PROVA, inizio=timezone.now(), utente="sint")
        passi = {p["chiave"]: p for p in sv.messa_a_punto(sv.impostazioni(), list(SorveglianzaAsset.objects.all()))}
        self.assertEqual((passi["prova"]["azione"], passi["prova"]["pulsante"]), ("post", "Rifai la prova"))


class FormatoEmailTests(TestCase):
    def test_avviso_in_html_ordinato(self):
        """«Sistemare il formato della mail» (09/12): fascia colorata, tabella dei dati, controlli con bollino, link."""
        corpo = "\n".join(["Telecamera sintetica (SINT-1)", "IP: 192.0.2.9", "Esito: non risponde", "Rilevato: 10/12/2026 alle 08:00",
                           "", "Controlli:", "  ping: NO · nessuna risposta", "  porta switch: OK · su", "",
                           "- prima riga", "- seconda riga", "",
                           f"Dettaglio: Contatori IT › Asset critici ({reverse('contatori:sorveglianza')})."])
        h = sv.corpo_email_html(corpo, oggetto="Asset critico NON RAGGIUNGIBILE: Telecamera sintetica", tono="danger")
        self.assertIn("border-left:4px solid #b91c1c", h)
        self.assertIn(">IP</td>", h)
        self.assertIn("background:#b91c1c;color:#fff", h)   # bollino NO
        self.assertIn("background:#15803d;color:#fff", h)   # bollino OK
        self.assertIn("<li>seconda riga</li>", h)
        self.assertIn("Non raggiungibile: serve un controllo sul posto", h)
        self.assertNotIn(reverse("contatori:sorveglianza"), h)  # l'indirizzo è nel pulsante, non nel testo
        self.assertNotIn("<script", sv.corpo_email_html("<script>x</script>"))


class AutoconfiguraTests(TestCase):
    """Variante A (10/12): switch e porta compilati da soli quando due letture di fila concordano."""

    def test_due_letture_uguali_compilano_switch_e_porta(self):
        from assets.services import rete_presenze as rp
        from contatori.models import MacPortaSwitch

        _sw, disp = _switch("SW-AUTO-1", "192.0.2.12")
        cam = _asset("CAM-AUTO-1", "Telecamera sintetica auto", "192.0.2.71", mac="00:40:8c:00:00:71")
        s = SorveglianzaAsset.objects.create(asset=cam)
        ora = timezone.now().replace(microsecond=0)
        MacPortaSwitch.objects.create(dispositivo=disp, mac="00:40:8c:00:00:71", porta="1/9", vlan=24, mac_sulla_porta=1, letto_il=ora)
        rp.aggiorna(ora)  # prima lettura: non basta
        s.refresh_from_db()
        self.assertIsNone(s.switch_id)
        rp.aggiorna(ora + timedelta(minutes=15))  # seconda lettura sulla stessa porta
        s.refresh_from_db()
        self.assertEqual((s.switch_id, s.porta_switch), (disp.pk, "1/9"))
        e = s.eventi.get(tipo=EventoSorveglianza.Tipo.MODIFICA)
        self.assertEqual(e.utente, sv.UTENTE_AUTOMATICO)
        self.assertIn("compilati da soli", e.testo)

    def test_non_tocca_chi_ha_gia_switch_e_porta(self):
        from contatori.models import MacPortaSwitch

        _sw, disp = _switch("SW-AUTO-2", "192.0.2.13")
        cam = _asset("CAM-AUTO-2", "Telecamera sintetica manuale", "192.0.2.72", mac="00:40:8c:00:00:72")
        s = SorveglianzaAsset.objects.create(asset=cam, switch=disp, porta_switch="1/1")
        riga = MacPortaSwitch.objects.create(dispositivo=disp, mac="00:40:8c:00:00:72", porta="1/5", vlan=24, mac_sulla_porta=1,
                                             letto_il=timezone.now())
        self.assertEqual(sv.autoconfigura({"00:40:8c:00:00:72": riga}), [])
        s.refresh_from_db()
        self.assertEqual(s.porta_switch, "1/1")


class FotogrammaTests(_AuthedClientMixin, TestCase):
    """Fotogramma a richiesta (10/12): si scarica solo con «Mostra», non si salva, ogni visione è nel registro."""

    def test_mostra_e_registra(self):
        s = SorveglianzaAsset.objects.create(asset=_asset("CAM-FOTO-1", "Telecamera sintetica foto", "192.0.2.81"),
                                             snapshot_url="http://192.0.2.81/snapshot.jpg")
        url = reverse("contatori:sorveglianza_fotogramma", args=[s.pk])
        r = self.client.get(url)
        self.assertContains(r, "Mostra il fotogramma")
        self.assertNotContains(r, "?img=1")
        with mock.patch.object(sv, "jpeg_fotogramma", return_value=b"\xff\xd8sintetico") as scarica:
            r = self.client.get(url + "?img=1")
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("no-store", r["Cache-Control"])
        scarica.assert_called_once()
        self.assertEqual(s.eventi.filter(tipo=EventoSorveglianza.Tipo.FOTOGRAMMA).count(), 1)
        self.assertContains(self.client.get(url), "contatori_test_admin")
        with mock.patch.object(sv, "jpeg_fotogramma", side_effect=OSError("muta")):
            self.assertEqual(self.client.get(url + "?img=1").status_code, 502)
        self.assertEqual(s.eventi.filter(tipo=EventoSorveglianza.Tipo.FOTOGRAMMA).count(), 1)
        self.assertContains(self.client.get(reverse("contatori:sorveglianza")), url)
