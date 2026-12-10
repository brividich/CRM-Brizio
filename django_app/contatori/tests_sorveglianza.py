"""Sorveglianza degli asset critici (contatori/sorveglianza.py). Dati sintetici: IP di documentazione 192.0.2.x."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import sorveglianza as sv
from .models import DispositivoSNMP, EventoSorveglianza, ImpostazioniSorveglianza, SorveglianzaAsset, StatoSNMP
from .tests import _AuthedClientMixin

S = SorveglianzaAsset.Stato
OK = {"ok": True, "testo": "ok"}
NO = {"ok": False, "testo": "no"}


def _asset(tag="CAM-T-1", nome="Telecamera ingresso", ip="192.0.2.21"):
    from assets.models import Asset, AssetEndpoint

    a = Asset.objects.create(asset_tag=tag, name=nome, asset_type="CCTV")
    if ip:
        AssetEndpoint.objects.create(asset=a, ip=ip)
    return a


class VerdettoTests(TestCase):
    def test_porta_dello_switch_spenta_vince_su_tutto(self):
        stato, motivo = sv.verdetto({"ping": OK, "porta": {"ok": False, "testo": "porta 12 senza collegamento"}})
        self.assertEqual((stato, motivo), (S.GIU, "porta 12 senza collegamento"))

    def test_tutti_falliti_giu_alcuni_attenzione_tutti_ok(self):
        self.assertEqual(sv.verdetto({"ping": NO, "tcp": NO})[0], S.GIU)
        stato, motivo = sv.verdetto({"ping": OK, "tcp": NO})
        self.assertEqual(stato, S.ATTENZIONE)
        self.assertIn("porta tcp", motivo)
        self.assertEqual(sv.verdetto({"ping": OK, "tcp": OK, "porta": OK})[0], S.OK)

    def test_switch_che_non_risponde_non_e_una_caduta(self):
        self.assertEqual(sv.verdetto({"ping": OK, "porta": {"ok": None, "testo": "switch muto"}})[0], S.OK)
        self.assertEqual(sv.verdetto({"porta": {"ok": None, "testo": "switch muto"}})[0], "")

    def test_porta_dal_nome_e_dalla_convenzione_dell_inventario(self):
        nomi = {10101: "Gi1/0/1", 10112: "Gi1/0/12", 20112: "Gi2/0/12", 5: "Vlan1"}
        self.assertEqual(sv.scegli_if_index("gi1/0/12", nomi), 10112)
        self.assertEqual(sv.scegli_if_index("A0.2.12", nomi), 20112)
        self.assertIsNone(sv.scegli_if_index("12", nomi))  # ambiguo tra due membri: meglio nessuna porta
        self.assertEqual(sv.scegli_if_index("1", {1: "1", 2: "2"}), 1)


@mock.patch("contatori.sorveglianza._avvisa", return_value=2)
class TransizioniTests(TestCase):
    def setUp(self):
        self.s = SorveglianzaAsset.objects.create(asset=_asset(), stato=S.OK, stato_dal=timezone.now())
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"soglia": 3})
        self.ora = timezone.now()

    def _giro(self, esiti, minuti=0):
        return sv.applica(self.s, dict(esiti), self.ora + timedelta(minutes=minuti))

    def test_caduta_solo_dopo_la_soglia_poi_avviso_e_alert_soc(self, avvisa):
        from security.models import SecurityAlert

        self.assertFalse(self._giro({"ping": NO}, 2))
        self.assertFalse(self._giro({"ping": NO}, 4))
        self.assertEqual((self.s.stato, self.s.giri_esito), (S.OK, 2))
        self.assertTrue(self._giro({"ping": NO}, 6))
        self.assertEqual(self.s.stato, S.GIU)
        evento = EventoSorveglianza.objects.get(tipo="GIU")
        self.assertEqual((evento.avvisati, evento.fine), (2, None))
        alert = SecurityAlert.objects.get()
        self.assertIn("Telecamera ingresso", alert.title)
        self.assertEqual(avvisa.call_count, 1)

    def test_un_giro_buono_azzera_il_conteggio(self, avvisa):
        self._giro({"ping": NO}, 2)
        self._giro({"ping": NO}, 4)
        self._giro({"ping": OK}, 6)
        self._giro({"ping": NO}, 8)
        self.assertEqual((self.s.stato, self.s.giri_esito), (S.OK, 1))
        avvisa.assert_not_called()

    def test_ripristino_immediato_chiude_caduta_e_alert(self, avvisa):
        from security.models import SecurityAlert
        from security.services.alert_lifecycle import ACTIVE_ALERT_STATUSES

        for m in (2, 4, 6):
            self._giro({"ping": NO}, m)
        self.assertTrue(self._giro({"ping": OK}, 20))
        self.assertEqual(self.s.stato, S.OK)
        caduta = EventoSorveglianza.objects.get(tipo="GIU")
        self.assertIsNotNone(caduta.fine)
        self.assertIn("dopo 14 min", EventoSorveglianza.objects.get(tipo="SU").testo)
        self.assertFalse(SecurityAlert.objects.filter(status__in=ACTIVE_ALERT_STATUSES).exists())
        self.assertEqual(avvisa.call_count, 2)

    def test_manutenzione_registra_senza_avvisare(self, avvisa):
        self.s.manutenzione_fino, self.s.manutenzione_motivo = self.ora + timedelta(hours=2), "cambio telecamera"
        for m in (2, 4, 6):
            self._giro({"ping": NO}, m)
        self.assertEqual(self.s.stato, S.GIU)
        self.assertIn("in manutenzione", EventoSorveglianza.objects.get(tipo="GIU").testo)
        avvisa.assert_not_called()

    def test_primo_controllo_buono_non_avvisa(self, avvisa):
        self.s.stato = S.NUOVO
        self._giro({"ping": OK})
        self.assertEqual(self.s.stato, S.OK)
        avvisa.assert_not_called()
        self.assertFalse(EventoSorveglianza.objects.exists())

    def test_disponibilita_dalle_cadute(self, avvisa):
        SorveglianzaAsset.objects.filter(pk=self.s.pk).update(creato_il=self.ora - timedelta(days=10))
        self.s.refresh_from_db()
        EventoSorveglianza.objects.create(sorveglianza=self.s, tipo="GIU", inizio=self.ora - timedelta(days=2),
                                          fine=self.ora - timedelta(days=1))
        self.assertEqual(sv.disponibilita(self.s, 30, ora=self.ora), 90.0)


class GiroEGuardiaTests(TestCase):
    def setUp(self):
        self.s = SorveglianzaAsset.objects.create(asset=_asset(), porta_tcp=554)

    @mock.patch("contatori.sorveglianza.controlla_tcp", return_value=(True, "porta 554 aperta"))
    @mock.patch("contatori.sorveglianza.controlla_ping", return_value=(True, "risponde"))
    def test_giro_usa_l_ip_del_punto_rete_e_registra_il_battito(self, ping, tcp):
        esito = sv.giro()
        self.assertEqual(esito["controllati"], 1)
        ping.assert_called_once_with("192.0.2.21")
        tcp.assert_called_once_with("192.0.2.21", 554)
        self.s.refresh_from_db()
        self.assertEqual(self.s.stato, S.OK)
        self.assertIsNotNone(ImpostazioniSorveglianza.get_solo().ultimo_giro)

    def test_snmp_dal_monitor_solo_se_letto_da_poco(self):
        d = DispositivoSNMP.objects.create(nome="CAM-T", host="192.0.2.21", categoria="TVCC_CAMERA", asset=self.s.asset,
                                           snmp_stato=StatoSNMP.ERROR, snmp_ultimo_controllo=timezone.now())
        self.assertIs(sv.controlla_snmp(self.s)[0], False)
        d.snmp_ultimo_controllo = timezone.now() - timedelta(hours=1)
        d.save()
        self.assertIsNone(sv.controlla_snmp(self.s)[0])

    @mock.patch("core.email_utils.send_hub_mail")
    @mock.patch("contatori.sorveglianza.destinatari", return_value=["it@example.test"])
    def test_guardia_avvisa_una_volta_l_ora_e_dice_quando_riparte(self, dest, mail):
        cfg = ImpostazioniSorveglianza.get_solo()
        cfg.ultimo_giro = timezone.now() - timedelta(minutes=30)
        cfg.save()
        self.assertTrue(sv.guardia()["ferma"])
        self.assertTrue(sv.guardia().get("gia_avvisato"))
        self.assertEqual(mail.call_count, 1)
        self.assertIn("FERMA", mail.call_args[0][0])
        with mock.patch("contatori.sorveglianza.esegui_controlli", return_value={"ping": OK}):
            sv.giro()
        self.assertEqual(mail.call_count, 2)
        self.assertIn("ripartita", mail.call_args[0][0])
        self.assertIsNone(ImpostazioniSorveglianza.get_solo().guardia_avvisata_il)

    def test_guardia_tace_senza_asset_sorvegliati(self):
        SorveglianzaAsset.objects.all().delete()
        self.assertFalse(sv.guardia()["ferma"])

    @mock.patch("core.notifiche.invia_notifica_email")
    @mock.patch("core.email_utils.send_hub_mail")
    def test_prova_allarme_percorre_tutta_la_catena(self, mail, notifica):
        from security.models import SecurityAlert

        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"destinatari": "it@example.test, tvcc@example.test"})
        with mock.patch("contatori.sorveglianza.esegui_controlli", return_value={"ping": OK}):
            evento = sv.prova_allarme("tester")
        self.assertEqual(evento.avvisati, 2)
        self.assertTrue(mail.call_args[0][0].startswith("[PROVA]"))
        self.assertEqual(notifica.call_count, 2)
        alert = SecurityAlert.objects.get()
        self.assertIn("PROVA", alert.title)
        self.assertEqual(alert.status, "resolved")


class PaginaTests(_AuthedClientMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.a = _asset()
        self.b = _asset("CAM-T-2", "Telecamera retro", ip="")

    def test_pagina_propone_le_telecamere_e_le_aggiunge_con_log(self):
        r = self.client.get(reverse("contatori:sorveglianza"))
        self.assertContains(r, "Telecamera ingresso")
        self.assertContains(r, "Prova l'allarme")
        r = self.client.post(reverse("contatori:sorveglianza_aggiungi"), {"asset": [self.a.pk], "porta_tcp": "554"})
        self.assertEqual(r.status_code, 302)
        s = SorveglianzaAsset.objects.get(asset=self.a)
        self.assertEqual(s.porta_tcp, 554)
        self.assertTrue(EventoSorveglianza.objects.filter(sorveglianza=s, tipo="MODIFICA").exists())

    def test_modifica_togli_con_motivo_e_manutenzione(self):
        s = SorveglianzaAsset.objects.create(asset=self.a, porta_if_index=7)
        sw = DispositivoSNMP.objects.create(nome="SW-T", host="192.0.2.2", categoria="RETE")
        self.client.post(reverse("contatori:sorveglianza_modifica", args=[s.pk]),
                         {"ip": "192.0.2.99", "ping": "1", "switch": sw.pk, "porta_switch": "Gi1/0/3", "attivo": "1"})
        s.refresh_from_db()
        self.assertEqual((s.ip, s.switch_id, s.porta_if_index), ("192.0.2.99", sw.pk, None))
        fino = (timezone.localtime() + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("contatori:sorveglianza_manutenzione", args=[s.pk]), {"fino": fino, "motivo": "lavori"})
        s.refresh_from_db()
        self.assertTrue(s.in_manutenzione)
        self.client.post(reverse("contatori:sorveglianza_togli", args=[s.pk]), {"motivo": ""})
        self.assertTrue(SorveglianzaAsset.objects.filter(pk=s.pk).exists())  # senza motivo non si toglie
        self.client.post(reverse("contatori:sorveglianza_togli", args=[s.pk]), {"motivo": "telecamera dismessa"})
        self.assertFalse(SorveglianzaAsset.objects.filter(pk=s.pk).exists())
        self.assertTrue(EventoSorveglianza.objects.filter(testo__contains="telecamera dismessa").exists())

    def test_impostazioni_rifiutano_indirizzi_sbagliati(self):
        self.client.post(reverse("contatori:sorveglianza_impostazioni"), {"destinatari": "non-una-mail", "soglia": "2"})
        self.assertEqual(ImpostazioniSorveglianza.get_solo().destinatari, "")
        self.client.post(reverse("contatori:sorveglianza_impostazioni"),
                         {"destinatari": "it@example.test; tvcc@example.test", "soglia": "2", "avvisi_attivi": "1"})
        cfg = ImpostazioniSorveglianza.get_solo()
        self.assertEqual((cfg.destinatari, cfg.soglia), ("it@example.test, tvcc@example.test", 2))

    def test_senza_gestione_niente_modifiche_e_json_403_in_ajax(self):
        with mock.patch("contatori.permessi.puo_gestire", return_value=False),                 mock.patch("contatori.templatetags.contatori_acl._puo_gestire", return_value=False):
            r = self.client.post(reverse("contatori:sorveglianza_aggiungi"), {"asset": [self.a.pk]},
                                 HTTP_X_REQUESTED_WITH="XMLHttpRequest")
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r["Content-Type"], "application/json")
            r = self.client.get(reverse("contatori:sorveglianza"))
            self.assertNotContains(r, 'id="sv-prova-form"')  # senza gestione: pulsante spento con la spiegazione
            self.assertContains(r, "Serve il permesso «Contatori - Gestione»")
        self.assertFalse(SorveglianzaAsset.objects.exists())


class MigrazioneAclTests(TestCase):
    def test_binding_delle_rotte(self):
        from importlib import import_module

        from django.apps import apps
        from core.models import PermissionDefinition, RoutePermissionBinding as B

        mig = import_module("contatori.migrations.0054_acl_sorveglianza")
        B.objects.filter(route_name__startswith="contatori:sorveglianza").delete()
        for code in (mig.VIEW, mig.GESTIONE):
            PermissionDefinition.objects.get_or_create(code=code, defaults={"module": "contatori", "label": code})
        mig.avanti(apps, None)
        self.assertEqual(B.objects.get(route_name="contatori:sorveglianza").permission_id, mig.VIEW)
        self.assertEqual(B.objects.get(route_name="contatori:sorveglianza_prova").permission_id, mig.GESTIONE)
