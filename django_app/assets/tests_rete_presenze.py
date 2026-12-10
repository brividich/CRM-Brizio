"""SOC › Rete e VPN: chi è in rete, che cos'è, macchine, VLAN (``assets.services.rete_presenze``). Dati sintetici."""
from __future__ import annotations

from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from assets.models import Asset, IndirizzoRete, MacRete
from assets.services import rete_presenze as rp
from contatori.models import DispositivoSNMP, MacPortaSwitch
from core.models import UserOnboarding

ORA = timezone.now().replace(microsecond=0)
AXIS = "00:40:8c:00:00:01"      # Axis Communications: telecamera
DAHUA = "08:ed:ed:00:00:02"     # Zhejiang Dahua: telecamera
ZEISS = "00:20:0d:00:00:03"     # Carl Zeiss: macchina di misura
FANUC = "00:e0:e4:00:00:04"     # FANUC: macchina di produzione
DELL = "00:06:5b:00:00:05"      # Dell: PC
PRIVATO = "da:a1:19:00:00:06"   # MAC privato: telefono o tablet
IGNOTO = "a4:5e:60:00:00:07"    # Apple: produttore senza tipo noto

def _user(username, superuser=False):
    user = get_user_model().objects.create_user(username=username, password="x", is_superuser=superuser, is_staff=superuser)
    UserOnboarding.objects.update_or_create(user=user, defaults={"completed": True, "completed_at": timezone.now()})
    return user

def _switch(nome="SW-SINT-1", host="10.99.0.1", porte=24):
    return DispositivoSNMP.objects.create(nome=nome, host=host, categoria=DispositivoSNMP.Categoria.RETE, porte_totali=porte)

def _porta(sw, mac, porta, vlan=1, n=1, ora=ORA):
    return MacPortaSwitch.objects.create(dispositivo=sw, mac=mac, porta=porta, vlan=vlan, mac_sulla_porta=n, letto_il=ora)

class ProduttoreETipoTests(TestCase):
    def test_produttore_dall_elenco_ieee(self):
        self.assertIn("Axis", rp.produttore(AXIS))
        self.assertIn("Dell", rp.produttore("00-06-5B-00-00-05"))  # forma qualsiasi
        self.assertEqual(rp.produttore(PRIVATO), "")
        self.assertEqual(rp.produttore("non un mac"), "")

    def test_blocco_piccolo_vince_sul_grande(self):
        # 70:B3:D5 è un blocco IEEE diviso fra molti produttori (MA-S): conta il prefisso lungo.
        self.assertIn("Hexagon", rp.produttore("70:b3:d5:5e:00:01"))

    def test_ordine_della_classificazione(self):
        self.assertEqual(rp.classifica(AXIS)["tipo"], "telecamera")
        self.assertEqual(rp.classifica(DELL)["tipo"], "pc")
        self.assertEqual(rp.classifica(PRIVATO)["tipo"], "mobile")
        self.assertEqual(rp.classifica(IGNOTO)["tipo"], "sconosciuto")
        cnc = Asset(asset_type=Asset.TYPE_CNC)
        self.assertEqual(rp.classifica(DELL, asset=cnc)["tipo"], "macchina")  # la categoria dell'asset vince
        self.assertEqual(rp.classifica(IGNOTO, intune=True)["motivo"], "gestito da Intune")
        self.assertEqual(rp.classifica(AXIS, asset=cnc, tipo_manuale="lettore")["tipo"], "lettore")  # a mano vince tutto
        macchina = Asset(asset_type=Asset.TYPE_WORK_MACHINE)
        self.assertEqual(rp.classifica(ZEISS, asset=macchina)["tipo"], "misura")  # CMM: produttore di misura

class AggiornaTests(TestCase):
    def setUp(self):
        self.sw = _switch()
        self.sw2 = _switch("SW-SINT-2", "10.99.0.2")

    def test_prima_lettura_crea_la_memoria_e_non_conta_come_nuovi(self):
        _porta(self.sw, DELL, "Gi1/0/1")
        _porta(self.sw, "00:06:5b:00:00:99", "Gi1/0/24", n=12)  # porta verso un altro switch: non conta
        esito = rp.aggiorna(ORA)
        self.assertEqual((esito["mac"], esito["nuovi_in_memoria"]), (1, 1))
        voce = MacRete.objects.get(mac=DELL)
        self.assertEqual((voce.switch_nome, voce.porta, voce.vlan), ("SW-SINT-1", "Gi1/0/1", 1))
        pagina = rp.pagina_adesso(ORA)
        self.assertTrue(pagina["prima_lettura_oggi"])
        self.assertEqual(next(k["n"] for k in pagina["kpi"] if k["label"] == "Nuovi oggi"), 0)

    def test_cambio_di_porta(self):
        _porta(self.sw, DELL, "Gi1/0/1")
        rp.aggiorna(ORA - timedelta(hours=1))
        MacPortaSwitch.objects.all().delete()
        _porta(self.sw2, DELL, "Gi1/0/9")
        self.assertEqual(rp.aggiorna(ORA)["cambi_porta"], 1)
        voce = MacRete.objects.get(mac=DELL)
        self.assertEqual(voce.porta_precedente, "SW-SINT-1 Gi1/0/1")
        eventi = rp.pagina_adesso(ORA)["eventi"]
        self.assertIn("Cambiato porta", [e["cosa"] for e in eventi])

    def test_stesso_mac_su_due_porte_un_evento_soc(self):
        from security.models import SecurityEventRecord

        _porta(self.sw, AXIS, "Gi1/0/3")
        _porta(self.sw2, AXIS, "Gi1/0/4")
        esito = rp.aggiorna(ORA)
        self.assertEqual((esito["doppi"], esito["segnalati_doppi"]), (1, 1))
        self.assertEqual(SecurityEventRecord.objects.filter(event_type="rete_mac_doppio").count(), 1)
        self.assertEqual(rp.aggiorna(ORA + timedelta(minutes=15))["segnalati_doppi"], 0)  # mai due volte
        # Un MAC doppio non fa «cambi di porta» a ogni lettura.
        self.assertEqual(MacRete.objects.get(mac=AXIS).porta_precedente, "")

    def test_vlan_fuori_posto_e_segnalazione(self):
        from security.models import SecurityEventRecord
        from security.services.configuration import set_setting

        set_setting(rp.CHIAVE_REGOLE, {"tipi": {"telecamera": [23]}, "nomi": {"23": "Telecamere"}}, actor=None, category="rete")
        _porta(self.sw, AXIS, "Gi1/0/3", vlan=1)
        _porta(self.sw, DAHUA, "Gi1/0/5", vlan=23)
        self.assertEqual(rp.aggiorna(ORA)["segnalati_vlan"], 1)
        evento = SecurityEventRecord.objects.get(event_type="rete_vlan_fuori_posto")
        self.assertEqual(evento.payload["dettaglio"]["vlan"], 1)
        pagina = rp.pagina_vlan(ORA)
        vlan1 = next(v for v in pagina["vlan"] if v["numero"] == 1)
        self.assertEqual([d["mac"] for d in vlan1["fuori"]], [AXIS])
        self.assertEqual(next(v for v in pagina["vlan"] if v["numero"] == 23)["nome"], "Telecamere")

    def test_sparito_solo_se_sempre_acceso(self):
        _porta(self.sw, FANUC, "Gi1/0/7")
        _porta(self.sw, DELL, "Gi1/0/8")
        rp.aggiorna(ORA - timedelta(hours=3))
        MacPortaSwitch.objects.all().delete()
        _porta(self.sw, AXIS, "Gi1/0/9")  # la lettura di adesso non vede più CNC e PC
        rp.aggiorna(ORA)
        spariti = [e["d"]["mac"] for e in rp.pagina_adesso(ORA)["eventi"] if e["cosa"] == "Sparito"]
        self.assertEqual(spariti, [FANUC])  # il PC spento non è «sparito»

class RegoleVlanTests(TestCase):
    def test_salva_e_valida(self):
        user = _user("rete.regole", superuser=True)
        self.assertTrue(rp.salva_regole_vlan({"vlan_pc": "1, 2", "nomi_vlan": "1 = Uffici"}, user) == [])
        self.assertEqual(rp.regole_vlan(), {"tipi": {"pc": [1, 2]}, "nomi": {1: "Uffici"}})
        errori = rp.salva_regole_vlan({"vlan_pc": "uno", "nomi_vlan": "Uffici"}, user)
        self.assertEqual(len(errori), 2)
        self.assertEqual(rp.regole_vlan()["tipi"], {"pc": [1, 2]})  # con errori non si salva niente

class PagineTests(TestCase):
    def setUp(self):
        self.admin = _user("rete.adm", superuser=True)
        self.client.force_login(self.admin)
        sw = _switch()
        self.cnc = Asset.objects.create(asset_tag="SINT-CNC-1", name="Tornio sintetico", asset_type=Asset.TYPE_CNC)
        IndirizzoRete.objects.create(ip="10.99.13.10", mac=FANUC, nel_dhcp=True, nome_dhcp="cnc-sint-1", asset=self.cnc)
        IndirizzoRete.objects.create(ip="10.99.23.10", mac=AXIS, nel_dhcp=True, nome_dhcp="cam-sint-1")
        _porta(sw, FANUC, "Gi1/0/1", vlan=13)
        _porta(sw, AXIS, "Gi1/0/2", vlan=23)
        _porta(sw, IGNOTO, "Gi1/0/3", vlan=1)
        rp.aggiorna(ORA)

    def test_in_rete_adesso(self):
        resp = self.client.get(reverse("security:rete_adesso"))
        self.assertContains(resp, "Collegati ora")
        self.assertContains(resp, "SW-SINT-1")
        self.assertContains(resp, "ogni 15 minuti dalle 6 alle 20")

    def test_vista_tecnica_porte_e_preferenza(self):
        from core.models import UserUiPreference

        sw = DispositivoSNMP.objects.get(nome="SW-SINT-1")
        _porta(sw, "00:11:22:00:00:99", "Gi1/0/24", vlan=1, n=12)  # uplink: più di 3 MAC
        resp = self.client.get(reverse("security:rete_adesso") + "?vista=tecnica")
        self.assertContains(resp, "Armadio di rete")
        self.assertContains(resp, 'class="tx-port is-ignoto"')  # Apple senza asset né nome = sconosciuto
        self.assertContains(resp, "verso altri switch o access point")
        self.assertContains(resp, reverse("assets:asset_view", args=[self.cnc.pk]))  # porta del tornio → asset
        self.assertContains(resp, "SCAN")  # prima lettura: niente «nuovi», solo la riga della lettura
        t = resp.context["tecnica"]
        porte = {p["numero"]: p for col in t["switch"][0]["pannelli"][0]["colonne"] for p in col}
        self.assertEqual(len(porte), 24)
        self.assertEqual(porte[1]["tono"], "on")
        self.assertEqual(porte[24]["tono"], "uplink")
        self.assertEqual(porte[5]["tono"], "off")
        self.assertEqual(sorted(v["vlan"] for v in t["mappa"]), [1, 13, 23])
        # la scelta resta per la persona, senza toccare le altre preferenze
        UserUiPreference.objects.filter(user=self.admin).update(home_prefs={"preferiti": ["ticket"], rp.CHIAVE_VISTA: "tecnica"})
        resp = self.client.get(reverse("security:rete_adesso"))
        self.assertIsNotNone(resp.context["tecnica"])
        self.client.get(reverse("security:rete_adesso") + "?vista=tabelle")
        prefs = UserUiPreference.objects.get(user=self.admin).home_prefs
        self.assertEqual(prefs, {"preferiti": ["ticket"], rp.CHIAVE_VISTA: "tabelle"})
        resp = self.client.get(reverse("security:rete_adesso") + "?vista=altro")
        self.assertIsNone(resp.context["tecnica"])
        self.assertContains(resp, "Cosa è cambiato oggi")

    def test_vista_tecnica_macchine_e_vlan(self):
        rp.salva_regole_vlan({"vlan_macchina": "13", "vlan_telecamera": "1", "nomi_vlan": "13 = Produzione"}, self.admin)
        resp = self.client.get(reverse("security:rete_macchine") + "?vista=tecnica&f=telecamera")
        self.assertContains(resp, 'class="tx-card is-danger"')  # telecamera in VLAN 23, prevista 1
        self.assertContains(resp, "&amp;f=telecamera")  # l'interruttore tiene il filtro
        self.assertEqual([g["tipo"] for g in resp.context["gruppi"]], ["telecamera"])
        resp = self.client.get(reverse("security:rete_vlan"))  # la scelta vale anche qui
        self.assertContains(resp, "Tipi per VLAN")
        self.assertContains(resp, "Dove deve stare ogni tipo")  # le regole restano in tutte e due le viste
        righe = {r["tipo"]: r for r in resp.context["matrice"]}
        cella = {c["vlan"]: c for c in righe["telecamera"]["celle"]}[23]
        self.assertEqual((cella["n"], cella["fuori"], cella["prevista"]), (1, True, False))
        cella = {c["vlan"]: c for c in righe["macchina"]["celle"]}[13]
        self.assertEqual((cella["n"], cella["fuori"], cella["prevista"]), (1, False, True))
        colori = rp.colori_vlan()
        self.assertEqual(sorted(colori), [1, 13, 23])
        self.assertEqual({v["numero"]: v["vc"] for v in resp.context["vlan"]}, colori)  # stesso colore ovunque

    def test_macchine_e_iot(self):
        resp = self.client.get(reverse("security:rete_macchine"))
        self.assertContains(resp, "Tornio sintetico")
        self.assertContains(resp, "cam-sint-1")
        self.assertContains(resp, "non censita")
        self.assertNotContains(resp, IGNOTO)  # non è una macchina
        resp = self.client.get(reverse("security:rete_macchine") + "?f=telecamera")
        self.assertNotContains(resp, "Tornio sintetico")

    def test_vlan_e_salvataggio_regole(self):
        resp = self.client.get(reverse("security:rete_vlan"))
        self.assertContains(resp, "Dove deve stare ogni tipo")
        resp = self.client.post(reverse("security:rete_vlan"), {"vlan_telecamera": "1", "nomi_vlan": "23 = Telecamere"})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(rp.regole_vlan()["tipi"], {"telecamera": [1]})
        resp = self.client.get(reverse("security:rete_vlan"))
        self.assertContains(resp, "va in VLAN 1")

    def test_nome_vlan_applicato_e_avviso_se_non_vista(self):
        """n.1 del 09/12: «24 = TVCC» deve comparire; se la VLAN non è tra quelle lette lo si dice dopo «Salva»."""
        resp = self.client.post(reverse("security:rete_vlan"), {"nomi_vlan": "23 = TVCC\n99 = Ospiti"}, follow=True)
        self.assertContains(resp, "TVCC")  # scheda della VLAN 23 con il nome
        self.assertContains(resp, "VLAN 99: salvate, ma nell")
        self.assertEqual(rp.vlan_non_viste(), [99])
        self.assertEqual({v["numero"]: v["nome"] for v in resp.context["vlan"] if v["numero"]}.get(23), "TVCC")

    def test_proposte_dalla_rete_di_adesso(self):
        """Variante C (10/12): due telecamere su tre in VLAN 23 → «Telecamera → VLAN 23» spuntata; nome dallo switch."""
        sw = DispositivoSNMP.objects.get(nome="SW-SINT-1")
        _porta(sw, "00:40:8c:00:00:11", "Gi1/0/5", vlan=23)
        _porta(sw, "00:40:8c:00:00:12", "Gi1/0/6", vlan=13)
        rp.aggiorna(ORA + timedelta(minutes=15))
        rp.salva_nomi_vlan_switch({23: "TVCC", 13: "VLAN0013"})
        resp = self.client.get(reverse("security:rete_vlan"))
        proposte = {p["chiave"]: p for p in resp.context["proposte"]}
        cam = proposte["tipo:telecamera:23"]
        self.assertEqual((cam["dentro"], cam["totale"], cam["fuori"], cam["spunta"]), (2, 3, 1, True))
        self.assertTrue(proposte["nome:23"]["spunta"])
        self.assertFalse(proposte["nome:13"]["spunta"])  # nome messo dallo switch: proposto ma non spuntato
        self.assertContains(resp, "Proposte dalla rete di adesso")
        resp = self.client.post(reverse("security:rete_vlan"), {"azione": "proposte", "proposta": ["tipo:telecamera:23", "nome:23", "tipo:finto:9"]}, follow=True)
        self.assertContains(resp, "Applicate e salvate: Telecamera → VLAN 23; VLAN 23 = TVCC")
        regole = rp.regole_vlan()
        self.assertEqual(regole["tipi"], {"telecamera": [23]})
        self.assertEqual(regole["nomi"], {23: "TVCC"})
        self.assertNotIn("tipo:telecamera:23", {p["chiave"] for p in rp.proposte_vlan([], regole, [23])})
        self.assertFalse(rp.salva_nomi_vlan_switch({23: "TVCC", 13: "VLAN0013"}))  # uguali: niente da salvare

    def test_regole_vlan_solo_per_chi_configura(self):
        base = _user("rete.base")
        self.client.force_login(base)
        self.client.post(reverse("security:rete_vlan"), {"vlan_pc": "5"})
        self.assertEqual(rp.regole_vlan()["tipi"], {})
        self.client.post(reverse("security:rete_vlan"), {"azione": "proposte", "proposta": ["tipo:telecamera:23"]})
        self.assertEqual(rp.regole_vlan()["tipi"], {})

    def test_indirizzi_ip_che_cos_e_e_correzione(self):
        resp = self.client.get(reverse("security:rete_indirizzi"))
        self.assertContains(resp, "Che cos'è")
        self.assertContains(resp, "Telecamera")
        self.assertContains(resp, "Tipo da riconoscere")
        resp = self.client.get(reverse("security:rete_indirizzi") + "?tipo=telecamera")
        self.assertContains(resp, "10.99.23.10")
        pdf = self.client.get(reverse("assets:rete_indirizzi") + "?tipo=telecamera&export=pdf")
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        from assets.views_rete import contesto_pagina, dati_report_pdf
        from django.test import RequestFactory

        rq = RequestFactory().get("/", {"tipo": "telecamera"})
        rq.user = self.client.session and get_user_model().objects.get(pk=self.client.session["_auth_user_id"])
        dati = dati_report_pdf(contesto_pagina(rq))
        self.assertEqual([r[0] for r in dati["sezioni"][0]["righe"]], ["10.99.23.10"])
        self.assertIn("Telecamera", dati["filtro"])
        self.assertNotContains(resp, "10.99.13.10")
        self.client.post(reverse("security:rete_indirizzi"), {"azione": "tipo", "mac": AXIS, "tipo": "lettore"})
        self.assertEqual(MacRete.objects.get(mac=AXIS).tipo_manuale, "lettore")
        resp = self.client.get(reverse("assets:rete_indirizzi") + "?tipo=lettore")
        self.assertContains(resp, "10.99.23.10")
        self.assertContains(resp, "corretto a mano")
        self.client.post(reverse("assets:rete_indirizzi"), {"azione": "tipo", "mac": AXIS, "tipo": "auto"})
        self.assertEqual(MacRete.objects.get(mac=AXIS).tipo_manuale, "")

    def test_correzione_negata_senza_permesso(self):
        base = _user("rete.base2")
        self.client.force_login(base)
        self.client.post(reverse("assets:rete_indirizzi"), {"azione": "tipo", "mac": AXIS, "tipo": "lettore"})
        self.assertEqual(MacRete.objects.get(mac=AXIS).tipo_manuale, "")

    def test_schedule_ogni_15_minuti(self):
        from automazioni.schedules import spec_by_name

        self.assertEqual(spec_by_name("contatori_tabella_mac")["cron"], rp.CRON_TABELLA_MAC)


class DatiPulitiEStoricoTests(TestCase):
    def setUp(self):
        self.admin = _user("rete.smart", superuser=True)
        self.client.force_login(self.admin)
        self.sw = _switch()

    def test_porte_aggregate_non_sono_porte_d_accesso(self):
        _porta(self.sw, DELL, "Gi1/0/5")
        _porta(self.sw, AXIS, "Trk1", n=2)
        _porta(self.sw, DAHUA, "Po2", n=1)
        self.assertEqual({r.mac for r in rp._righe_accesso()}, {DELL})
        self.assertTrue(rp.porta_logica("trk 3"))
        self.assertFalse(rp.porta_logica("Gi1/0/3"))

    def test_nome_e_ip_da_intune_e_watchguard(self):
        from assets.models import DispositivoIntune
        from security.models import WatchGuardDispositivo

        DispositivoIntune.objects.create(intune_id="sint-1", nome="PC-SINT-01", mac_ethernet=DELL.upper())
        WatchGuardDispositivo.objects.create(device_id="wg-1", host="cam-sint", host_display="cam-sint.demo.local",
                                             ip="10.99.23.5", mac=AXIS, gestito=False)
        _porta(self.sw, DELL, "Gi1/0/5")
        _porta(self.sw, AXIS, "Gi1/0/6")
        stato = {d["mac"]: d for d in rp.stato_dispositivi([DELL, AXIS])}
        self.assertEqual((stato[DELL]["nome"], stato[DELL]["fonte_nome"]), ("PC-SINT-01", "Intune"))
        self.assertEqual((stato[AXIS]["nome_breve"], stato[AXIS]["ip_testo"]), ("cam-sint", "10.99.23.5"))
        self.assertFalse(stato[AXIS]["sconosciuto"])
        self.assertIn("10.99.23.5", stato[AXIS]["cerca"])
        self.assertEqual(rp.nome_breve("10.0.0.1"), "10.0.0.1")

    def test_copertura_switch_non_letti(self):
        _switch(nome="SW-SINT-2", host="10.99.0.2")
        _porta(self.sw, DELL, "Gi1/0/5")
        cop = rp.copertura()
        self.assertEqual((cop["letti"], cop["totali"]), (1, 2))
        self.assertEqual(cop["mancanti"][0]["disp"].nome, "SW-SINT-2")
        resp = self.client.get(reverse("security:rete_adesso"))
        self.assertContains(resp, "Dati parziali: 1 switch letti su 2")

    def test_storico_scritto_a_ogni_lettura(self):
        from assets.models import LetturaRete, MacPresenzaGiorno

        ora = timezone.localtime(ORA).replace(hour=10, minute=0, second=0)  # le tre letture nello stesso giorno

        _porta(self.sw, AXIS, "Gi1/0/2", vlan=23, ora=ora)
        rp.aggiorna(ora)
        rp.aggiorna(ora + timedelta(minutes=15))
        p = MacPresenzaGiorno.objects.get(mac=AXIS)
        self.assertTrue(p.ore >> timezone.localtime(ora).hour & 1)
        self.assertEqual((p.porte, p.vlan), (["SW-SINT-1 Gi1/0/2"], [23]))
        self.assertEqual(LetturaRete.objects.count(), 2)
        MacPresenzaGiorno.objects.create(mac=AXIS, giorno=timezone.localtime(ora).date() - timedelta(days=40), ore=1)
        rp.aggiorna(ora + timedelta(minutes=30))
        self.assertEqual(MacPresenzaGiorno.objects.filter(mac=AXIS).count(), 1)  # oltre 30 giorni si cancella
        st = rp.storico_dispositivo(AXIS, ora)
        self.assertEqual(len(st["giorni"]), 7)
        self.assertTrue(st["giorni"][-1]["presente"])

    def test_pannello_laterale_e_correzione(self):
        _porta(self.sw, IGNOTO, "Gi1/0/3")
        rp.aggiorna(ORA)
        url = reverse("security:rete_anteprima")
        resp = self.client.get(url, {"mac": IGNOTO})
        self.assertContains(resp, "Storico 7 giorni")
        self.assertContains(resp, "Sconosciuto")
        resp = self.client.post(url, {"mac": IGNOTO, "azione": "tipo", "tipo": "stampante"})
        self.assertContains(resp, "Tipo salvato")
        self.assertEqual(MacRete.objects.get(mac=IGNOTO).tipo_manuale, "stampante")
        self.assertEqual(self.client.get(url, {"mac": "00:00:00:00:00:01"}).status_code, 404)

    def test_versione_in_json_anche_negata(self):
        _porta(self.sw, DELL, "Gi1/0/5")
        url = reverse("security:rete_versione")
        resp = self.client.get(url, HTTP_ACCEPT="application/json")
        self.assertEqual(resp.json()["versione"], ORA.isoformat())
        self.client.logout()
        resp = self.client.get(url, HTTP_ACCEPT="application/json", HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertIn(resp.status_code, (401, 403))
        self.assertEqual(resp["Content-Type"].split(";")[0], "application/json")

    def test_filtri_e_ricerca_nel_markup(self):
        _porta(self.sw, IGNOTO, "Gi1/0/3")
        rp.aggiorna(ORA)
        resp = self.client.get(reverse("security:rete_adesso") + "?vista=tecnica")
        self.assertContains(resp, 'data-rete-filtro="sconosciuto"')
        self.assertContains(resp, 'data-stato="in_rete sconosciuto non_censita"')
        self.assertContains(resp, "data-rete-cerca")
        self.assertContains(resp, "soc-rete-tech.js")



class InfoGraficheTests(SimpleTestCase):
    """rete_grafici: colori fissi per tipo, barra per tipo, grafico delle 24 ore interrotto dove mancano letture."""

    def test_colore_fisso_e_altro(self):
        from assets.services import rete_grafici as g

        self.assertEqual(g.classe_tipo("pc"), "g-s1")
        self.assertEqual(g.classe_tipo("telecamera"), "g-s3")
        self.assertEqual(g.classe_tipo("mobile"), "g-altro")
        self.assertEqual(g.classe_tipo("sconosciuto"), "g-ignoto")

    def test_composizione_ordine_e_porte_libere(self):
        from assets.services import rete_grafici as g

        ds = [{"tipo": t} for t in ("sconosciuto", "telecamera", "pc", "pc", "mobile")]
        seg = g.composizione(ds, totale=10)
        self.assertEqual([s["chiave"] for s in seg], ["pc", "telecamera", "altro", "sconosciuto"])
        self.assertEqual(seg[0]["n"], 2)
        self.assertEqual(sum(s["perc"] for s in seg), 50)  # metà porte libere

    def test_linea_con_pausa_notturna(self):
        from assets.services import rete_grafici as g

        t = timezone.make_aware(datetime(2026, 12, 4, 18, 0))
        serie = [{"quando": t + timedelta(minutes=15 * i), "collegati": 10 + i, "sconosciuti": 0} for i in range(3)]
        serie.append({"quando": t + timedelta(hours=12), "collegati": 8, "sconosciuti": 1})
        gr = g.grafico_linea(serie)
        self.assertEqual(len(gr["pause"]), 1)
        self.assertEqual(gr["linea"].count("M"), 2)
        self.assertEqual((gr["massimo"], gr["minimo"], gr["ultimo"]["n"], gr["con_sconosciuti"]), (12, 8, 8, 1))
        self.assertIsNone(g.grafico_linea(serie[:1]))


class ReportReteTests(TestCase):
    """Report PDF ed Excel di Rete e VPN: stessi numeri della pagina, filtri come «Cerca», permesso della pagina."""

    def setUp(self):
        self.sw = DispositivoSNMP.objects.create(nome="SW-REPORT", host="10.99.0.2", categoria=DispositivoSNMP.Categoria.RETE, porte_totali=24)
        _porta(self.sw, AXIS, "Gi1/0/2", vlan=23)
        _porta(self.sw, "02:00:5e:10:20:30", "Gi1/0/3", vlan=1)
        rp.aggiorna(ORA)

    def test_dati_filtrati_come_la_pagina(self):
        from assets.services import rete_report

        tutto = rete_report.dati_report("adesso", ora=ORA)
        self.assertEqual(dict(tutto["riepilogo"])["Collegati ora"], 2)
        self.assertEqual(len(tutto["sezioni"][0]["righe"]), 2)
        solo = rete_report.dati_report("adesso", q="gi1/0/2", ora=ORA)
        self.assertEqual(len(solo["sezioni"][0]["righe"]), 1)
        self.assertIn("cerca «gi1/0/2»", solo["filtro"])
        ignoti = rete_report.dati_report("adesso", stato="sconosciuto", ora=ORA)
        self.assertTrue(all("Sconosciuti" in r[8] for r in ignoti["sezioni"][0]["righe"]))
        self.assertEqual(rete_report.dati_report("vlan", stato="inventato", ora=ORA)["filtro"], "Tutti i dispositivi (nessun filtro)")

    def test_file_validi_e_formula_disinnescata(self):
        from io import BytesIO

        from openpyxl import load_workbook

        from assets.services import rete_report

        for pagina in rete_report.PAGINE:
            r = rete_report.dati_report(pagina, ora=ORA)
            self.assertTrue(rete_report.pdf(r).startswith(b"%PDF"))
            wb = load_workbook(BytesIO(rete_report.excel(r)))
            self.assertEqual(wb.sheetnames[0], "Riepilogo")
            self.assertEqual(len(wb.sheetnames), 1 + len(r["sezioni"]) + (1 if "serie" in r["grafici"] else 0))
        r = rete_report.dati_report("adesso", ora=ORA)
        r["sezioni"][0]["righe"][0][0] = "=HYPERLINK(\"x\")"
        wb = load_workbook(BytesIO(rete_report.excel(r)))
        cella = next(c for row in wb["Collegati"].iter_rows() for c in row if c.value == "=HYPERLINK(\"x\")")
        self.assertEqual(cella.data_type, "s")  # testo, mai formula viva

    def test_download_dalla_pagina_e_permesso(self):
        utente = get_user_model().objects.create_user("soc.report", password="x", is_superuser=True, is_staff=True)
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        resp = self.client.get(reverse("security:rete_adesso") + "?export=xlsx&q=gi1")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("attachment", resp["Content-Disposition"])
        self.assertEqual(resp["Cache-Control"], "no-store")
        resp = self.client.get(reverse("security:rete_vlan") + "?export=pdf")
        self.assertEqual(resp["Content-Type"], "application/pdf")
        page = self.client.get(reverse("security:rete_macchine"))
        self.assertContains(page, "data-rete-esporta")
        nessuno = get_user_model().objects.create_user("nessuno.report", password="x")
        UserOnboarding.objects.update_or_create(user=nessuno, defaults={"completed": True})
        self.client.force_login(nessuno)
        resp = self.client.get(reverse("security:rete_adesso") + "?export=pdf")
        self.assertNotEqual(resp.get("Content-Type"), "application/pdf")


class StoricoLungoTests(TestCase):
    """Riassunto giornaliero (13 mesi) e fogli «30 giorni» / «12 mesi» del report In rete adesso."""

    def setUp(self):
        from assets.models import LetturaRete

        self.oggi = timezone.localtime(ORA).date()
        ieri = timezone.make_aware(datetime.combine(self.oggi - timedelta(days=1), datetime.min.time())) + timedelta(hours=10)
        for i, (n, sc) in enumerate([(10, 1), (20, 3), (30, 2)]):
            LetturaRete.objects.create(quando=ieri + timedelta(minutes=15 * i), collegati=n, sconosciuti=sc, switch_letti=2, switch_totali=3)

    def test_riassunto_dei_giorni_mancanti_e_pulizia(self):
        from assets.models import ReteGiorno

        vecchio = ReteGiorno.objects.create(giorno=self.oggi - timedelta(days=rp.GIORNI_RIASSUNTO + 1), letture=1)
        self.assertEqual(rp.riassumi_mancanti(self.oggi), 1)
        r = ReteGiorno.objects.get(giorno=self.oggi - timedelta(days=1))
        self.assertEqual((r.letture, r.collegati_max, r.collegati_medi, r.sconosciuti_max, r.switch_letti_min), (3, 30, 20, 3, 2))
        self.assertFalse(ReteGiorno.objects.filter(pk=vecchio.pk).exists())
        self.assertEqual(rp.riassumi_mancanti(self.oggi), 0)  # già fatto: niente da rifare

    def test_mesi_e_fogli_del_report(self):
        from io import BytesIO

        from openpyxl import load_workbook

        from assets.models import ReteGiorno
        from assets.services import rete_report

        rp.riassumi_mancanti(self.oggi)
        un_mese_fa = (self.oggi.replace(day=1) - timedelta(days=1)).replace(day=10)
        ReteGiorno.objects.create(giorno=un_mese_fa, letture=40, collegati_max=50, collegati_medi=40, spostamenti=2)
        ReteGiorno.objects.create(giorno=un_mese_fa + timedelta(days=1), letture=40, collegati_max=60, collegati_medi=30, spostamenti=1)
        lungo = rp.storico_lungo(ORA)
        mese = next(m for m in lungo["mesi"] if m["mese"] == un_mese_fa.month)
        self.assertEqual((mese["giorni"], mese["collegati_max"], mese["collegati_medi"], mese["spostamenti"]), (2, 60, 35, 3))
        r = rete_report.dati_report("adesso", ora=ORA)
        wb = load_workbook(BytesIO(rete_report.excel(r)))
        self.assertIn("30 giorni", wb.sheetnames)
        self.assertIn("12 mesi", wb.sheetnames)
        self.assertTrue(wb["12 mesi"]._charts)
        self.assertTrue(rete_report.pdf(r).startswith(b"%PDF"))


class SchedaAssetReteTests(TestCase):
    """PDF ed Excel della scheda asset: la sezione rete compare quando il MAC dell'asset è sugli switch."""

    def test_sezione_rete_nel_pdf_e_nell_excel(self):
        from io import BytesIO

        from openpyxl import load_workbook

        from assets.models import Asset, AssetEndpoint

        sw = DispositivoSNMP.objects.create(nome="SW-SCHEDA", host="10.99.0.3", categoria=DispositivoSNMP.Categoria.RETE, porte_totali=24)
        asset = Asset.objects.create(name="Telecamera prova", asset_tag="PROVA-CAM-1")
        AssetEndpoint.objects.create(asset=asset, mac=AXIS)
        _porta(sw, AXIS, "Gi1/0/9", vlan=23)
        rp.aggiorna(ORA)
        from assets.services.rete_report import rete_di_asset

        rete = rete_di_asset(asset, ORA)
        self.assertEqual(rete["righe"][0][2:4], ["SW-SCHEDA", "Gi1/0/9"])
        utente = get_user_model().objects.create_user("scheda.rete", password="x", is_superuser=True, is_staff=True)
        UserOnboarding.objects.update_or_create(user=utente, defaults={"completed": True})
        self.client.force_login(utente)
        resp = self.client.get(reverse("assets:asset_report_pdf", args=[asset.pk]))
        self.assertTrue(resp.content.startswith(b"%PDF"))
        resp = self.client.get(reverse("assets:asset_detail_export_xlsx", args=[asset.pk]))
        wb = load_workbook(BytesIO(resp.content))
        self.assertIn("Rete", wb.sheetnames)


class SpostamentiTests(TestCase):
    """Un cambio di porta diventa spostamento solo alla seconda lettura; chi torna subito indietro non lascia traccia."""

    def setUp(self):
        self.sw = _switch("SW-SPOST", "10.99.0.4")
        self.riga = _porta(self.sw, FANUC, "Gi1/0/1", vlan=13)
        rp.aggiorna(ORA)

    def _sposta(self, porta, minuti, vlan=13):
        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(porta=porta, vlan=vlan, letto_il=ORA + timedelta(minutes=minuti))
        return rp.aggiorna(ORA + timedelta(minutes=minuti))

    def test_confermato_alla_seconda_lettura_e_nello_storico(self):
        from assets.models import AssetEndpoint, AssetFieldHistory, SpostamentoRete

        asset = Asset.objects.create(name="Centro di lavoro sintetico", asset_tag="SINT-CNC-1", asset_type="CNC")
        AssetEndpoint.objects.create(asset=asset, mac=FANUC, ip="10.99.13.1", vlan=13)
        self.assertEqual(self._sposta("Gi1/0/9", 15)["spostamenti"], 0)
        self.assertEqual(MacRete.objects.get(mac=FANUC).cambio_da, "SW-SPOST Gi1/0/1")
        self.assertEqual(self._sposta("Gi1/0/9", 30)["spostamenti"], 1)
        s = SpostamentoRete.objects.get()
        self.assertEqual((s.da, s.a, s.asset_id), ("SW-SPOST Gi1/0/1", "SW-SPOST Gi1/0/9", asset.pk))
        h = AssetFieldHistory.objects.get(asset=asset, campo=rp.CAMPO_STORICO_POSIZIONE)
        self.assertEqual((h.fonte, h.valore_dopo), (AssetFieldHistory.FONTE_RETE, "SW-SPOST Gi1/0/9"))
        self.assertEqual(MacRete.objects.get(mac=FANUC).cambio_da, "")

    def test_andata_e_ritorno_non_e_uno_spostamento(self):
        from assets.models import SpostamentoRete

        self._sposta("Gi1/0/9", 15)
        self._sposta("Gi1/0/1", 30)
        self._sposta("Gi1/0/1", 45)
        self.assertFalse(SpostamentoRete.objects.exists())

    def test_ricomparso_dopo_una_settimana(self):
        from assets.models import SpostamentoRete

        MacRete.objects.filter(mac=FANUC).update(visto_switch_il=ORA - timedelta(days=10))
        self._sposta("Gi1/0/20", 15)
        self.assertEqual(SpostamentoRete.objects.get().tipo, SpostamentoRete.TIPO_RICOMPARSO)

    def test_registro_tenuto_due_anni(self):
        from assets.models import SpostamentoRete

        vecchio = ORA - timedelta(days=rp.GIORNI_SPOSTAMENTI + 1)
        SpostamentoRete.objects.create(mac=DELL, da="x", a="y", visto_il=vecchio, confermato_il=vecchio)
        rp.aggiorna(ORA + timedelta(minutes=15))
        self.assertFalse(SpostamentoRete.objects.exists())


class RegistroSpostamentiTests(TestCase):
    """SOC › Rete e VPN › Spostamenti: il registro dei 2 anni leggibile, con filtri ed export (n.6 del 09/12)."""

    def setUp(self):
        from assets.models import SpostamentoRete

        self.admin = _user("spost.admin", superuser=True)
        self.client.force_login(self.admin)
        asset = Asset.objects.create(name="Telecamera ingresso sintetica", asset_tag="SINT-CAM-9", asset_type="CCTV")
        SpostamentoRete.objects.create(mac=AXIS, asset=asset, da="SW-A 1/3", a="SW-B 1/7", vlan_da=13, vlan_a=24,
                                       visto_il=ORA - timedelta(days=2), confermato_il=ORA - timedelta(days=2))
        SpostamentoRete.objects.create(mac=DELL, da="SW-A 1/1", a="SW-A 1/2", vlan_da=13, vlan_a=13,
                                       visto_il=ORA - timedelta(days=40), confermato_il=ORA - timedelta(days=40))

    def test_frase_leggibile_periodo_e_filtri(self):
        reg = rp.registro_spostamenti(30, ora=ORA)
        self.assertEqual(reg["tot_periodo"], 1)  # quello di 40 giorni fa è fuori dai 30
        self.assertEqual(reg["righe"][0]["frase"], "Telecamera ingresso sintetica spostato da SW-A 1/3 a SW-B 1/7, VLAN 13 → 24")
        self.assertEqual(rp.registro_spostamenti(90, ora=ORA)["tot_periodo"], 2)
        self.assertEqual(rp.registro_spostamenti(90, tipo="vlan", ora=ORA)["trovati"], 1)
        self.assertEqual(rp.registro_spostamenti(90, q="SINT-CAM", ora=ORA)["trovati"], 1)
        self.assertEqual(rp.registro_spostamenti(12345, ora=ORA)["giorni"], 30)  # periodo non previsto: 30

    def test_pagina_ed_export(self):
        resp = self.client.get(reverse("security:rete_spostamenti") + "?giorni=90")
        self.assertContains(resp, "Telecamera ingresso sintetica")
        self.assertContains(resp, "13 → 24")
        self.assertContains(resp, reverse("assets:asset_view", args=[Asset.objects.get(asset_tag="SINT-CAM-9").pk]))
        resp = self.client.get(reverse("security:rete_spostamenti") + "?giorni=90&export=xlsx")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("spreadsheetml", resp["Content-Type"])
        resp = self.client.get(reverse("security:rete_spostamenti") + "?export=pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_solo_soc(self):
        self.client.force_login(_user("spost.base"))
        resp = self.client.get(reverse("security:rete_spostamenti"))
        self.assertNotContains(resp, "Telecamera ingresso sintetica", status_code=resp.status_code)


class ArpEProposteTests(TestCase):
    def test_tabella_arp_letta_dai_record(self):
        from types import SimpleNamespace

        from contatori.tabella_mac import ARP_MAC, arp_da_record

        rec = [SimpleNamespace(oid=f"{ARP_MAC}.12.10.99.13.1", tag="4x", value="00e0e4000004"),
               SimpleNamespace(oid=f"{ARP_MAC}.12.10.99.13.2", tag="4x", value="01005e000001"),  # multicast
               SimpleNamespace(oid=f"{ARP_MAC}.12.10.99.13.3", tag="4x", value="000000000000")]
        self.assertEqual(arp_da_record(rec), {FANUC: "10.99.13.1"})

    def test_proposta_e_collega_mac(self):
        from assets.models import AssetEndpoint, AssetFieldHistory

        sw = _switch("SW-ARP", "10.99.0.5")
        _porta(sw, FANUC, "Gi1/0/3", vlan=13)
        rp.aggiorna(ORA, arp={FANUC: "10.99.13.7"})
        self.assertEqual(MacRete.objects.get(mac=FANUC).ip_arp, "10.99.13.7")
        asset = Asset.objects.create(name="Macchina IP fisso", asset_tag="SINT-CNC-2", asset_type="CNC")
        ep = AssetEndpoint.objects.create(asset=asset, ip="10.99.13.7", vlan=13)
        self.assertEqual([p["mac"] for p in rp.proposte_mac(asset)], [FANUC])
        self.client.force_login(_user("arp.admin", superuser=True))
        page = self.client.get(reverse("assets:asset_view", args=[asset.pk]))
        self.assertContains(page, "Collega MAC")
        resp = self.client.post(reverse("assets:asset_rete_collega_mac", args=[asset.pk]), {"endpoint": ep.pk, "mac": FANUC})
        self.assertEqual(resp.status_code, 302)
        ep.refresh_from_db()
        self.assertEqual(ep.mac, FANUC)
        self.assertTrue(AssetFieldHistory.objects.filter(asset=asset, campo="endpoint.mac").exists())
        # proposta non più valida (MAC diverso): niente scrittura
        resp = self.client.post(reverse("assets:asset_rete_collega_mac", args=[asset.pk]), {"endpoint": ep.pk, "mac": DELL})
        ep.refresh_from_db()
        self.assertEqual(ep.mac, FANUC)


class PrivacyReteAssetTests(TestCase):
    """Orari di presenza di un PC = orari della persona: solo chi vede il SOC."""

    def test_pc_solo_al_soc_macchina_a_tutti(self):
        pc = Asset(asset_type="PC")
        cnc = Asset(asset_type="CNC")
        utente = _user("solo.asset")
        self.assertFalse(rp.vede_rete_asset(utente, pc))
        self.assertTrue(rp.vede_rete_asset(utente, cnc))
        self.assertTrue(rp.vede_rete_asset(_user("soc.super", superuser=True), pc))


class PortaDichiarataTests(TestCase):
    """Punto rete «A1.9» (prefisso del rack + porta) confrontato con la porta vista «Gi1/0/9» dello switch del rack."""

    def setUp(self):
        from assets.models import AssetEndpoint, RackRete

        rack = RackRete.objects.create(codice="RK-SINT", nome="Rack sintetico", prefisso_porte="A1")
        self.sw_asset = Asset.objects.create(name="Switch sintetico", asset_tag="SINT-SW-1", asset_type="HW", rack=rack)
        self.sw = DispositivoSNMP.objects.create(nome="SW-DICH", host="10.99.0.6", categoria=DispositivoSNMP.Categoria.RETE,
                                                 porte_totali=24, asset=self.sw_asset)
        self.asset = Asset.objects.create(name="Telecamera sintetica", asset_tag="SINT-CAM-1", asset_type="CCTV")
        self.ep = AssetEndpoint.objects.create(asset=self.asset, endpoint_name="Collegamento principale", mac=AXIS,
                                               ip="10.99.23.1", vlan=23, switch_port="A1.9")
        self.riga = _porta(self.sw, AXIS, "Gi1/0/9", vlan=23)
        rp.aggiorna(ORA)

    def _dich(self):
        return rp.rete_asset(self.asset, ora=ORA)["dispositivi"][0]["dichiarata"]

    def test_uguale_e_diversa(self):
        self.assertEqual(self._dich()["esito"], "uguale")
        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(porta="Gi1/0/12")
        rp.aggiorna(ORA + timedelta(minutes=15))
        d = rp.rete_asset(self.asset, ora=ORA + timedelta(minutes=15))["dispositivi"][0]["dichiarata"]
        self.assertEqual((d["esito"], d["come_punto"], d["annunciato"]), ("diversa", "A1.12", None))

    def test_porta_verso_altri_switch_non_si_confronta(self):
        self.assertIsNone(rp.confronta_dichiarata(self.ep, self.sw_asset, "SW-DICH", "Trk1"))
        self.assertIsNone(rp.confronta_dichiarata(self.ep, self.sw_asset, "SW-SENZA-ASSET", "Gi1/0/9"))

    def test_aggiorna_con_la_porta_vista_e_annuncio(self):
        from assets.models import AssetFieldHistory
        from assets.services import storico_asset

        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(porta="Gi1/0/12")
        rp.aggiorna(ORA + timedelta(minutes=15))
        self.client.force_login(_user("dich.admin", superuser=True))
        url = reverse("assets:asset_rete_porta_vista", args=[self.asset.pk])
        self.client.post(url, {"endpoint": self.ep.pk, "porta": "A1.99"})  # porta che non è quella vista: niente
        self.ep.refresh_from_db()
        self.assertEqual(self.ep.switch_port, "A1.9")
        self.client.post(url, {"endpoint": self.ep.pk, "porta": "A1.12"})
        self.ep.refresh_from_db()
        self.assertEqual(self.ep.switch_port, "A1.12")
        self.assertTrue(AssetFieldHistory.objects.filter(asset=self.asset, campo="endpoint.switch_port").exists())
        # Spostamento annunciato: porta cambiata a mano prima che lo switch lo veda lì.
        with storico_asset.traccia([self.asset.id], fonte=AssetFieldHistory.FONTE_FORM, dettaglio="prova"):
            self.ep.switch_port = "A1.20"
            self.ep.save(update_fields=["switch_port"])
        d = rp.rete_asset(self.asset)["dispositivi"][0]["dichiarata"]
        self.assertEqual(d["esito"], "diversa")
        self.assertIsNotNone(d["annunciato"])
        page = self.client.get(reverse("assets:asset_view", args=[self.asset.pk]))
        self.assertContains(page, "Spostamento annunciato")


class AvvisiReteAssetTests(TestCase):
    """Avvisi di rete sugli asset: evento SOC una volta per situazione, notifica al reparto, pausa."""

    def setUp(self):
        from assets.models import AssetEndpoint, RackRete

        rack = RackRete.objects.create(codice="RK-AVV", nome="Rack avvisi", prefisso_porte="A1")
        sw_asset = Asset.objects.create(name="Switch avvisi", asset_tag="SINT-SW-2", asset_type="HW", rack=rack)
        self.sw = DispositivoSNMP.objects.create(nome="SW-AVV", host="10.99.0.7", categoria=DispositivoSNMP.Categoria.RETE,
                                                 porte_totali=24, asset=sw_asset)
        self.asset = Asset.objects.create(name="Centro di lavoro avvisi", asset_tag="SINT-CNC-9", asset_type="CNC", reparto="Officina")
        self.ep = AssetEndpoint.objects.create(asset=self.asset, mac=FANUC, ip="10.99.13.9", vlan=13, switch_port="A1.5")
        self.riga = _porta(self.sw, FANUC, "Gi1/0/5", vlan=13)

    def _eventi(self, codice):
        from security.models import SecurityEventRecord

        return SecurityEventRecord.objects.filter(event_type=codice).count()

    def test_dismesso_e_vlan_diversa_una_volta(self):
        Asset.objects.filter(pk=self.asset.pk).update(status=Asset.STATUS_RETIRED)
        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(vlan=23)
        rp.aggiorna(ORA)
        rp.aggiorna(ORA + timedelta(minutes=15))
        self.assertEqual(self._eventi("rete_dismesso_in_rete"), 1)
        self.assertEqual(self._eventi("rete_vlan_diversa_dichiarata"), 1)
        self.assertEqual(self._eventi("rete_non_dove_dichiarato"), 0)

    def test_data_di_dismissione_dallo_storico(self):
        from assets.models import AssetFieldHistory
        from assets.services import storico_asset
        from security.models import SecurityEventRecord

        self.assertIsNone(storico_asset.dismissione(self.asset))
        Asset.objects.filter(pk=self.asset.pk).update(status=Asset.STATUS_RETIRED)
        self.asset.refresh_from_db()
        self.assertEqual(storico_asset.dismissione(self.asset)["dettaglio"], "data non registrata")
        quando = ORA - timedelta(days=40)
        AssetFieldHistory.objects.create(asset=self.asset, campo="status", valore_prima="ACTIVE", valore_dopo=Asset.STATUS_RETIRED,
                                         fonte=AssetFieldHistory.FONTE_FORM, cambiato_il=quando)
        self.assertEqual(storico_asset.dismissione(self.asset)["il"], quando)
        rp.aggiorna(ORA)
        ev = SecurityEventRecord.objects.get(event_type="rete_dismesso_in_rete")
        self.assertIn(f"dismesso il {timezone.localtime(quando):%d/%m/%Y}", ev.payload["titolo"])
        self.assertEqual(rp.rete_asset(self.asset)["dismissione"]["il"], quando)

    def test_porta_diversa_solo_a_spostamento_confermato_e_non_annunciato(self):
        from contatori.models import SorveglianzaAsset

        SorveglianzaAsset.objects.create(asset=self.asset)
        rp.aggiorna(ORA)
        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(porta="Gi1/0/8")
        rp.aggiorna(ORA + timedelta(minutes=15))
        self.assertEqual(self._eventi("rete_non_dove_dichiarato"), 0)  # in attesa della seconda lettura
        from unittest import mock

        with mock.patch("assets.services.responsabile_asset.utenti_responsabili", return_value={77}), \
                mock.patch("core.notifiche.invia_notifica") as notifica:
            rp.aggiorna(ORA + timedelta(minutes=30))
        self.assertEqual(self._eventi("rete_non_dove_dichiarato"), 1)
        self.assertEqual(self._eventi("rete_asset_critico_spostato"), 1)
        self.assertTrue(any(c.args[0] == 77 for c in notifica.call_args_list))

    def test_pausa_per_manutenzione(self):
        from unittest import mock

        from assets.services import rete_avvisi

        Asset.objects.filter(pk=self.asset.pk).update(status=Asset.STATUS_RETIRED)
        fine = (timezone.localtime(ORA) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
        with mock.patch.object(rete_avvisi, "_opzione", side_effect=lambda k, d=None: fine if k == "rete.avvisi.pausa_fino" else d):
            rp.aggiorna(ORA)
        self.assertEqual(self._eventi("rete_dismesso_in_rete"), 0)

    def test_sparito_in_orario_non_quelli_spenti_ieri(self):
        oggi15 = timezone.localtime(ORA).replace(hour=15, minute=0, second=0, microsecond=0)
        MacPortaSwitch.objects.filter(pk=self.riga.pk).update(letto_il=oggi15)
        MacRete.objects.create(mac=AXIS, prima_vista=oggi15 - timedelta(days=3), ultima_vista=oggi15 - timedelta(hours=5),
                               prima_vista_switch=oggi15 - timedelta(days=3), visto_switch_il=oggi15 - timedelta(hours=5),
                               switch_nome="SW-AVV", porta="Gi1/0/6", vlan=23)
        MacRete.objects.create(mac=DAHUA, prima_vista=oggi15 - timedelta(days=3), ultima_vista=oggi15 - timedelta(hours=20),
                               prima_vista_switch=oggi15 - timedelta(days=3), visto_switch_il=oggi15 - timedelta(hours=20),
                               switch_nome="SW-AVV", porta="Gi1/0/7", vlan=23)
        rp.aggiorna(oggi15)
        self.assertEqual(self._eventi("rete_sparito_in_orario"), 1)
