"""Sorveglianza asset critici, secondo giro: suggerimenti switch/porta, switch nel Monitor, nuovi asset, controllo
SNMP in più, avvisi per switch, promemoria, presa in carico, ticket, rapporto, semaforo, tipi proposti.
Dati sintetici: IP di documentazione 192.0.2.x / 198.51.100.x, MAC locali 02:00:...."""
from datetime import datetime, timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import sorveglianza as sv
from .models import DispositivoSNMP, EventoSorveglianza, ImpostazioniSorveglianza, MacPortaSwitch, SorveglianzaAsset
from .tests import _AuthedClientMixin

S = SorveglianzaAsset.Stato
NO = {"ok": False, "testo": "no"}
OK = {"ok": True, "testo": "ok"}


def _asset(tag, nome, ip="", tipo="CCTV", **ep):
    from assets.models import Asset, AssetEndpoint

    a = Asset.objects.create(asset_tag=tag, name=nome, asset_type=tipo)
    if ip or ep:
        AssetEndpoint.objects.create(asset=a, ip=ip or None, **ep)
    return a


def _switch(tag="SW-T-1", ip="192.0.2.2", nel_monitor=True):
    sw_asset = _asset(tag, f"Switch {tag}", ip=ip, tipo="HW")
    disp = DispositivoSNMP.objects.create(nome=f"Switch {tag}", host=ip, categoria="RETE", asset=sw_asset) if nel_monitor else None
    return sw_asset, disp


class VerdettoExtraTests(TestCase):
    def test_controllo_in_piu_sbagliato_porta_ad_attenzione(self):
        stato, motivo = sv.verdetto({"ping": OK, "extra": [{"ok": False, "testo": "Registrazione: 0 invece di 1"}]})
        self.assertEqual(stato, S.ATTENZIONE)
        self.assertIn("Registrazione", motivo)
        self.assertEqual(sv.verdetto({"ping": OK, "extra": [{"ok": None, "testo": "non letto"}]})[0], S.OK)
        self.assertTrue(sv._valore_uguale("1", "1.0"))
        self.assertTrue(sv._valore_uguale('"recording"', "Recording"))


class AvvisiTests(TestCase):
    def setUp(self):
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"soglia": 1, "ripeti_ore": 4, "ticket_automatico": False})
        _, self.disp = _switch()
        self.a = SorveglianzaAsset.objects.create(asset=_asset("CAM-T-1", "Telecamera ingresso", "192.0.2.21"), stato=S.OK,
                                                  switch=self.disp, porta_switch="Gi1/0/1")
        self.b = SorveglianzaAsset.objects.create(asset=_asset("CAM-T-2", "Telecamera retro", "192.0.2.22"), stato=S.OK,
                                                  switch=self.disp, porta_switch="Gi1/0/2")
        self.ora = timezone.now()

    @mock.patch("contatori.sorveglianza._evento_soc")
    @mock.patch("contatori.sorveglianza._manda", return_value=2)
    def test_stesso_switch_stesso_giro_una_sola_email(self, manda, soc):
        coda = []
        cfg = sv.impostazioni()
        for s in (self.a, self.b):
            sv.applica(s, {"ping": NO}, self.ora, cfg, coda=coda)
        sv.spedisci(coda, cfg)
        self.assertEqual(manda.call_count, 1)
        self.assertIn("Switch SW-T-1", manda.call_args[0][0])
        self.assertIn("2 asset", manda.call_args[0][0])
        self.assertEqual(soc.call_count, 2)  # nel SOC un alert per asset (si chiudono uno per uno)
        self.assertEqual(EventoSorveglianza.objects.filter(tipo="GIU", avvisati=2).count(), 2)

    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_promemoria_ogni_n_ore_finche_nessuno_se_ne_occupa(self, manda):
        SorveglianzaAsset.objects.filter(pk=self.a.pk).update(stato=S.GIU, stato_dal=self.ora - timedelta(hours=5))
        cfg = sv.impostazioni()
        self.assertEqual(sv.promemoria(cfg, self.ora), 1)
        self.assertIn("Ancora non raggiungibile", manda.call_args[0][0])
        self.assertEqual(sv.promemoria(cfg, self.ora + timedelta(hours=1)), 0)  # appena ricordato
        self.assertEqual(sv.promemoria(cfg, self.ora + timedelta(hours=5)), 1)
        self.a.refresh_from_db()
        sv.prendi_in_carico(self.a, "Tecnico Prova")
        self.assertEqual(sv.promemoria(cfg, self.ora + timedelta(hours=20)), 0)
        self.assertTrue(EventoSorveglianza.objects.filter(tipo="PRESA", utente="Tecnico Prova").exists())

    @mock.patch("contatori.sorveglianza._evento_soc")
    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_ripristino_azzera_presa_in_carico(self, manda, soc):
        SorveglianzaAsset.objects.filter(pk=self.a.pk).update(stato=S.GIU, stato_dal=self.ora)
        self.a.refresh_from_db()
        sv.prendi_in_carico(self.a, "Tecnico Prova")
        sv.applica(self.a, {"ping": OK}, self.ora + timedelta(minutes=10))
        self.a.refresh_from_db()
        self.assertEqual((self.a.stato, self.a.preso_in_carico_da, self.a.preso_in_carico_il), (S.OK, "", None))

    @mock.patch("tickets.services.avvisi.nuovo")
    @mock.patch("contatori.sorveglianza._evento_soc")
    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_ticket_automatico_alla_caduta_risolto_al_ripristino(self, manda, soc, nuovo):
        from tickets.models import StatoTicket

        ImpostazioniSorveglianza.objects.filter(pk=1).update(ticket_automatico=True)
        sv.applica(self.a, {"ping": NO}, self.ora)
        self.a.refresh_from_db()
        self.assertIsNotNone(self.a.ticket_id)
        t = self.a.ticket
        self.assertEqual((t.tipo, t.priorita, t.asset_id), ("IT", "ALTA", self.a.asset_id))
        sv.applica(self.a, {"ping": OK}, self.ora + timedelta(minutes=30))
        self.a.refresh_from_db()
        t.refresh_from_db()
        self.assertIsNone(self.a.ticket_id)
        self.assertEqual(t.stato, StatoTicket.RISOLTO)
        self.assertEqual(EventoSorveglianza.objects.filter(tipo="TICKET").count(), 2)

    # --- Tanti asset insieme (mancanza di corrente) ---

    def _tre_senza_switch(self):
        SorveglianzaAsset.objects.all().delete()
        return [SorveglianzaAsset.objects.create(asset=_asset(f"CAM-C-{i}", f"Telecamera {i}", f"192.0.2.{40 + i}"), stato=S.OK)
                for i in range(3)]

    def _ondata(self, sorvegliati, esito, ora):
        cfg, coda = sv.impostazioni(), []
        for s in sorvegliati:
            s.refresh_from_db()
            sv.applica(s, {"ping": esito}, ora, cfg, coda=coda)
        with mock.patch("django.utils.timezone.now", return_value=ora):
            sv.ticket_del_giro(coda, cfg, ora)
        sv.spedisci(coda, cfg)

    @mock.patch("tickets.services.avvisi.nuovo")
    @mock.patch("contatori.sorveglianza.manda_telegram")
    @mock.patch("contatori.sorveglianza._evento_soc")
    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_caduta_di_massa_un_ticket_una_email_un_telegram_e_si_riapre(self, manda, soc, telegram, nuovo):
        from tickets.models import StatoTicket, Ticket

        ImpostazioniSorveglianza.objects.filter(pk=1).update(ticket_automatico=True)
        tre = self._tre_senza_switch()
        self._ondata(tre, NO, self.ora)
        t = Ticket.objects.get()
        self.assertEqual((t.titolo, t.asset_id), ("3 asset critici non raggiungibili", None))
        self.assertEqual((manda.call_count, telegram.call_count, nuovo.call_count), (1, 1, 1))
        self.assertIn("3 asset critici NON RAGGIUNGIBILI", manda.call_args[0][0])
        self.assertIn(t.numero_ticket, manda.call_args[0][1])
        # ne tornano due: il ticket resta aperto; con l'ultimo si risolve
        self._ondata(tre[:2], OK, self.ora + timedelta(minutes=4))
        t.refresh_from_db()
        self.assertEqual(t.stato, StatoTicket.APERTA)
        self._ondata(tre[2:], OK, self.ora + timedelta(minutes=6))
        t.refresh_from_db()
        self.assertEqual(t.stato, StatoTicket.RISOLTO)
        # seconda interruzione poco dopo: stesso ticket riaperto, nessun avviso di ticket nuovo
        manda.reset_mock()
        self._ondata(tre, NO, self.ora + timedelta(minutes=80))
        t.refresh_from_db()
        self.assertEqual((Ticket.objects.count(), t.stato, nuovo.call_count, manda.call_count), (1, StatoTicket.APERTA, 1, 1))
        self.assertTrue(EventoSorveglianza.objects.filter(testo__startswith="riaperto il ticket").exists())

    @mock.patch("tickets.services.avvisi.nuovo")
    @mock.patch("contatori.sorveglianza._evento_soc")
    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_ticket_si_allarga_ma_non_assorbe_un_guasto_diverso(self, manda, soc, nuovo):
        from tickets.models import StatoTicket, Ticket

        ImpostazioniSorveglianza.objects.filter(pk=1).update(ticket_automatico=True)
        x, y, z = self._tre_senza_switch()
        self._ondata([x], NO, self.ora)
        self.assertEqual(Ticket.objects.get().asset_id, x.asset_id)
        self._ondata([y], NO, self.ora + timedelta(minutes=2))   # un giro dopo: stesso evento
        self.assertEqual(Ticket.objects.get().titolo, "2 asset critici non raggiungibili")
        self._ondata([z], NO, self.ora + timedelta(minutes=40))  # un'altra caduta: ticket suo
        self.assertEqual(Ticket.objects.count(), 2)
        # risolto da una persona: non si riapre
        Ticket.objects.update(stato=StatoTicket.RISOLTO, risolto_da_nome="Tecnico Prova", closed_at=self.ora)
        self._ondata([z], OK, self.ora + timedelta(minutes=50))
        self._ondata([z], NO, self.ora + timedelta(minutes=60))
        self.assertEqual(Ticket.objects.count(), 3)


class CollegamentoSwitchTests(_AuthedClientMixin, TestCase):
    def test_modifica_scrive_switch_e_porta_nel_punto_rete(self):
        sw_asset, disp = _switch()
        a = _asset("CAM-T-3", "Telecamera magazzino", "192.0.2.23")
        s = SorveglianzaAsset.objects.create(asset=a)
        self.client.post(reverse("contatori:sorveglianza_modifica", args=[s.pk]),
                         {"switch": disp.pk, "porta_switch": "Gi1/0/7", "ping": "1", "attivo": "1"})
        ep = a.endpoints.get()
        self.assertEqual((ep.switch_name, ep.switch_port), ("SW-T-1", "Gi1/0/7"))
        self.assertTrue(EventoSorveglianza.objects.filter(sorveglianza=s, testo__contains="punto rete").exists())

    def test_suggerimento_dalla_tabella_mac_con_un_clic(self):
        _, disp = _switch()
        a = _asset("CAM-T-4", "Telecamera cortile", "192.0.2.24", mac="02:00:00:00:00:24")
        s = SorveglianzaAsset.objects.create(asset=a)
        MacPortaSwitch.objects.create(dispositivo=disp, mac="02:00:00:00:00:24", porta="Gi1/0/9", if_index=10109,
                                      mac_sulla_porta=1, letto_il=timezone.now())
        sug = sv.suggerimento(s)
        self.assertEqual((sug["switch"], sug["porta"], sug["fonte"]), (disp, "Gi1/0/9", "tabella MAC"))
        self.assertContains(self.client.get(reverse("contatori:sorveglianza")), "Dal tabella MAC")
        self.client.post(reverse("contatori:sorveglianza_suggerimento", args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual((s.switch_id, s.porta_switch, s.porta_if_index), (disp.pk, "Gi1/0/9", 10109))
        self.assertIsNone(sv.suggerimento(s))
        self.assertEqual(a.endpoints.get().switch_port, "Gi1/0/9")

    def test_switch_non_nel_monitor_si_aggiunge_e_collega_i_sorvegliati(self):
        sw_asset, _ = _switch(nel_monitor=False)
        a = _asset("CAM-T-5", "Telecamera rampa", "192.0.2.25", switch_name="SW-T-1", switch_port="Gi1/0/5")
        s = SorveglianzaAsset.objects.create(asset=a)
        mancanti = sv.switch_da_aggiungere()
        self.assertEqual([(m["asset"], m["ip"], m["collegati"]) for m in mancanti], [(sw_asset, "192.0.2.2", ["Telecamera rampa"])])
        self.client.post(reverse("contatori:sorveglianza_switch_monitor"), {"asset": sw_asset.pk})
        disp = DispositivoSNMP.objects.get(host="192.0.2.2")
        self.assertEqual((disp.categoria, disp.asset_id, disp.verificato), ("RETE", sw_asset.pk, False))
        s.refresh_from_db()
        self.assertEqual((s.switch_id, s.porta_switch), (disp.pk, "Gi1/0/5"))
        self.assertEqual(sv.switch_da_aggiungere(), [])


class NuoviERapportoTests(_AuthedClientMixin, TestCase):
    @mock.patch("contatori.sorveglianza._manda", return_value=1)
    def test_nuovi_asset_entrano_da_soli_solo_se_creati_dopo(self, manda):
        vecchio = _asset("CAM-T-6", "Telecamera vecchia", "192.0.2.26")
        ImpostazioniSorveglianza.objects.update_or_create(pk=1, defaults={"aggiungi_nuovi": True, "nuovi_dal": timezone.now()})
        nuovo = _asset("CAM-T-7", "Telecamera nuova", "192.0.2.27")
        senza_ip = _asset("CAM-T-8", "Telecamera senza IP")
        aggiunti = sv.aggiungi_nuovi(sv.impostazioni(), timezone.now())
        self.assertEqual([s.asset for s in aggiunti], [nuovo])
        self.assertFalse(SorveglianzaAsset.objects.filter(asset__in=[vecchio, senza_ip]).exists())
        self.assertEqual(manda.call_count, 1)

    def test_tipi_proposti_dalle_impostazioni(self):
        _asset("CAM-T-9", "Telecamera parcheggio", "192.0.2.29")
        srv = _asset("SRV-T-1", "Server di prova", "198.51.100.10", tipo="SERVER")
        self.assertNotIn(srv, [p["asset"] for p in sv.proposte()])
        self.client.post(reverse("contatori:sorveglianza_impostazioni"),
                         {"soglia": "3", "ripeti_ore": "6", "avvisi_attivi": "1", "tipi": ["CCTV", "SERVER", "NONESISTE"]})
        cfg = ImpostazioniSorveglianza.get_solo()
        self.assertEqual((cfg.tipi_proposti, cfg.ripeti_ore, cfg.ticket_automatico), ("CCTV,SERVER", 6, False))
        self.assertIn(srv, [p["asset"] for p in sv.proposte()])

    def test_rapporto_disponibilita_pdf_e_invio_una_volta(self):
        a = _asset("CAM-T-10", "Telecamera uffici", "192.0.2.30")
        chiave, da, fine = sv.mese_di("2026-11")
        s = SorveglianzaAsset.objects.create(asset=a)
        SorveglianzaAsset.objects.filter(pk=s.pk).update(creato_il=da)
        s.refresh_from_db()
        EventoSorveglianza.objects.create(sorveglianza=s, tipo="GIU", inizio=da + timedelta(days=2), fine=da + timedelta(days=2, hours=3))
        d = sv.disponibilita_periodo(s, da, fine)
        self.assertEqual((d["cadute"], d["minuti_giu"], d["piu_lunga"], d["ripristino_medio"]), (1, 180, 180, 180))
        self.assertAlmostEqual(d["percentuale"], round(100 * (1 - 3 / (30 * 24)), 2))
        nome, pdf = sv.rapporto_pdf("2026-11")
        self.assertEqual(nome, "asset_critici_2026-11.pdf")
        self.assertTrue(pdf.startswith(b"%PDF"))
        r = self.client.get(reverse("contatori:sorveglianza_rapporto"), {"mese": "2026-11"})
        self.assertEqual(r["Content-Type"], "application/pdf")
        ora = timezone.make_aware(datetime(2026, 12, 1, 8, 0))
        cfg = sv.impostazioni()
        with mock.patch("contatori.sorveglianza._manda", return_value=1) as manda, \
                mock.patch("django.utils.timezone.now", return_value=ora):
            self.assertTrue(sv.invia_rapporto_mensile(cfg, ora))
            self.assertFalse(sv.invia_rapporto_mensile(cfg, ora + timedelta(hours=2)))
        self.assertEqual(manda.call_count, 1)
        self.assertEqual(manda.call_args.kwargs["allegati"][0][0], "asset_critici_2026-11.pdf")

    def test_semaforo_senza_dettagli_tecnici(self):
        a = _asset("CAM-T-11", "Telecamera cancello", "192.0.2.31")
        SorveglianzaAsset.objects.create(asset=a, stato=S.GIU, stato_dal=timezone.now(), preso_in_carico_da="Tecnico Prova")
        r = self.client.get(reverse("contatori:sorveglianza_semaforo"))
        self.assertContains(r, "Telecamera cancello")
        self.assertContains(r, "Non funziona")
        self.assertContains(r, "Se ne occupa Tecnico Prova")
        self.assertNotContains(r, "192.0.2.31")


class MigrazioneAclV2Tests(TestCase):
    def test_permesso_semaforo_ereditato_e_binding(self):
        from importlib import import_module

        from django.apps import apps
        from core.models import PermissionDefinition, RolePermissionGrant, RoutePermissionBinding as B

        mig = import_module("contatori.migrations.0056_acl_sorveglianza_v2")
        for code in (mig.VIEW, mig.GESTIONE):
            PermissionDefinition.objects.get_or_create(code=code, defaults={"module": "contatori", "label": code})
        B.objects.filter(route_name__startswith="contatori:sorveglianza_").delete()
        RolePermissionGrant.objects.create(legacy_role_id=9001, permission_id=mig.VIEW, enabled=True)
        mig.avanti(apps, None)
        self.assertTrue(PermissionDefinition.objects.filter(code=mig.SEMAFORO).exists())
        self.assertTrue(RolePermissionGrant.objects.filter(legacy_role_id=9001, permission_id=mig.SEMAFORO, enabled=True).exists())
        self.assertEqual(B.objects.get(route_name="contatori:sorveglianza_semaforo").permission_id, mig.SEMAFORO)
        self.assertEqual(B.objects.get(route_name="contatori:sorveglianza_presa").permission_id, mig.GESTIONE)
        self.assertEqual(B.objects.get(route_name="contatori:sorveglianza_rapporto").permission_id, mig.VIEW)
