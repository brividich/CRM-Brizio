"""Una pianta sola: file con login, riunione delle vecchie piante, conferma unica, reparti e verifiche."""
from __future__ import annotations

import io
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse

from assets.models import (
    Asset, AssetCategory, PeriodicCheckLayout, PeriodicCheckPoint, PeriodicCheckSystem, PeriodicCheckType,
    PlantLayout, PlantLayoutArea, PlantLayoutMarker,
)
from assets.services import planimetria_unica as unica
from assets.services.planimetria_livelli import calcola_matrice, marker_con_livelli, piante_autonome
from assets.tests import _complete_onboarding
from assets.tests_plant_layout_image import _MediaMixin
from assets.tests_planimetrie_import import _pdf, _png_da_pdf


def _png(w=200, h=100) -> bytes:
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(b, format="PNG")
    return b.getvalue()


def _pianta(categoria, nome, contenuto=None, **campi) -> PlantLayout:
    p = PlantLayout(category=categoria, name=nome, is_active=campi.pop("is_active", True), **campi)
    p.image.save(f"{nome}.png", ContentFile(contenuto or _png()), save=False)
    p.save()
    return p


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class _Base(_MediaMixin, TestCase):
    def setUp(self):
        super().setUp()
        U = get_user_model()
        self.admin = U.objects.create_superuser(username="pu-admin", email="pu@test.local", password="x")
        self.utente = U.objects.create_user(username="pu-utente", password="x")
        for u in (self.admin, self.utente):
            _complete_onboarding(u)
        self.client.force_login(self.admin)
        self.cat = AssetCategory.objects.create(code="pu-clima", label="Clima di prova")
        self.base = _pianta("Azienda", "Generale")
        self.livello = _pianta("Clima", "Livello clima", base=self.base, allineamento={"matrice": [0.5, 0, 10, 0, 0.5, 20]})
        self.livello.asset_categories.add(self.cat)

    def asset(self, tag, **campi):
        return Asset.objects.create(asset_tag=tag, name=f"Asset {tag}", asset_type=campi.pop("asset_type", Asset.TYPE_WORK_MACHINE), **campi)

    def metti(self, pianta, asset, x, y):
        return PlantLayoutMarker.objects.create(layout=pianta, asset=asset, x_percent=x, y_percent=y)


class FileProtettiTests(_Base):
    def test_serve_il_login(self):
        url = self.base.image.url
        self.assertTrue(url.startswith("/planimetrie/file/"), url)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.utente)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("private", r["Cache-Control"])
        b"".join(r.streaming_content)

    def test_solo_file_di_una_pianta(self):
        from django.conf import settings

        Path(settings.MEDIA_ROOT, "assets_layouts").mkdir(exist_ok=True)
        Path(settings.MEDIA_ROOT, "assets_layouts", "orfano.png").write_bytes(_png())
        Path(settings.MEDIA_ROOT, "altro.txt").write_text("x")
        for percorso in ("assets_layouts/orfano.png", "altro.txt", "assets_layouts/../altro.txt", "planimetrie_lettura/x.png"):
            self.assertEqual(self.client.get(f"/planimetrie/file/{percorso}").status_code, 404, percorso)

    @override_settings(LEGACY_AUTH_ENABLED=True)
    def test_bozza_e_pdf_solo_per_chi_usa_l_editor(self):
        bozza = _pianta("Vecchia", "Bozza", is_active=False)
        self.base.sorgente_pdf.save("origine.pdf", ContentFile(b"%PDF-1.4"))
        self.client.force_login(self.utente)
        for f in (bozza.image, self.base.sorgente_pdf):
            self.assertNotEqual(self.client.get(f.url).status_code, 200)
        self.client.force_login(self.admin)
        for f in (bozza.image, self.base.sorgente_pdf):
            r = self.client.get(f.url)
            self.assertEqual(r.status_code, 200)
            b"".join(r.streaming_content)


class PiantaPrincipaleTests(_Base):
    def test_la_mappa_si_apre_sulla_principale(self):
        _pianta("Aaa prima in alfabeto", "Altra")
        self.assertEqual(unica.pianta_principale(), self.base)
        r = self.client.get(reverse("assets:plant_layout_map"))
        self.assertEqual(r.context["layout"], self.base)

    def test_un_livello_si_apre_acceso_sulla_base(self):
        r = self.client.get(reverse("assets:plant_layout_map"), {"category": "Clima", "asset": "7"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("category=Azienda", r["Location"])
        self.assertIn(f"livelli={self.livello.pk}", r["Location"])
        self.assertIn("asset=7", r["Location"])

    def test_marker_dei_livelli_e_piante_autonome(self):
        a, b = self.asset("PU-1"), self.asset("PU-2")
        self.metti(self.base, a, 10, 10)
        self.metti(self.livello, a, 80, 80)
        self.metti(self.livello, b, 40, 40)
        self.assertEqual([(m.asset_id, x, y) for m, x, y in marker_con_livelli(self.base)], [(a.pk, 10.0, 10.0), (b.pk, 30.0, 40.0)])
        self.assertEqual(list(piante_autonome()), [self.base])

    def test_mappa_dei_ticket(self):
        from assets.services.mappa_ticket import mappe

        a = self.asset("PU-3", asset_category=self.cat)
        self.metti(self.livello, a, 40, 40)
        for dati in (mappe("", None), mappe("", None, solo_asset=a.pk)):
            self.assertEqual([m["id"] for m in dati], [self.base.pk])
            self.assertEqual((dati[0]["markers"][0]["x"], dati[0]["markers"][0]["y"]), (30.0, 40.0))


class RiunioneTests(_Base):
    def setUp(self):
        super().setUp()
        self.vecchia = _pianta("Officina 1", "Officina vecchia")
        self.vecchia.allineamento = {"proposta": {"base": self.base.pk, "base_immagine": self.base.image.name,
                                                  "immagine": self.vecchia.image.name, "matrice": [0.5, 0, 40, 0, 0.5, 40], "punteggio": 0.9}}
        self.vecchia.save()

    def test_posizioni_reparti_e_punti_passano_sulla_principale(self):
        from rilevazione_incidenti.models import RilevazioneIncidente
        from tickets.models import Ticket

        macchina, clima, gia, mai = self.asset("PU-M"), self.asset("PU-C", asset_category=self.cat), self.asset("PU-G"), self.asset("PU-N")
        self.metti(self.vecchia, macchina, 20, 20)
        self.metti(self.vecchia, clima, 40, 40)
        self.metti(self.base, gia, 5, 5)
        self.metti(self.vecchia, gia, 60, 60)
        self.metti(self.vecchia, mai, 50, 50)
        area = PlantLayoutArea.objects.create(layout=self.vecchia, name="Torni", reparto_code="TOR", x_percent=10, y_percent=10, width_percent=20, height_percent=20)
        ticket = Ticket.objects.create(titolo="Prova", tipo="MAN", mappa_layout=self.vecchia, mappa_x=20, mappa_y=20)
        incidente = RilevazioneIncidente.objects.create(planimetria_layout=self.vecchia, planimetria_x=20, planimetria_y=20, planimetria_area=area)

        r = self.client.post(reverse("assets:plant_layout_editor") + "?sistema=1", {"action": "riunisci", "pianta": self.vecchia.pk})
        self.assertEqual(r.status_code, 302)
        self.vecchia.refresh_from_db()
        self.assertFalse(self.vecchia.is_active)
        self.assertEqual(self.vecchia.markers.count(), 4)
        self.base.refresh_from_db()
        self.assertTrue(self.base.is_active)
        m = PlantLayoutMarker.objects.get(layout=self.base, asset=macchina)
        self.assertEqual((float(m.x_percent), float(m.y_percent)), (50.0, 50.0))
        c = PlantLayoutMarker.objects.get(layout=self.livello, asset=clima)  # sul livello della sua categoria
        self.assertEqual((float(c.x_percent), float(c.y_percent)), (100.0, 80.0))
        self.assertEqual(float(PlantLayoutMarker.objects.get(layout=self.base, asset=gia).x_percent), 5.0)
        self.assertFalse(PlantLayoutMarker.objects.filter(layout=self.base, asset=mai).exists())
        nuova = PlantLayoutArea.objects.get(layout=self.base, name="Torni")
        self.assertEqual((nuova.reparto_code, float(nuova.x_percent)), ("TOR", 45.0))
        ticket.refresh_from_db()
        incidente.refresh_from_db()
        self.assertEqual((ticket.mappa_layout_id, float(ticket.mappa_x)), (self.base.pk, 50.0))
        self.assertEqual((incidente.planimetria_layout_id, incidente.planimetria_area_id), (self.base.pk, nuova.pk))

    def test_senza_allineamento_non_si_riunisce(self):
        self.metti(self.vecchia, self.asset("PU-X"), 20, 20)
        self.vecchia.allineamento = {}
        self.vecchia.save()
        with self.assertRaises(unica.ErroreRiunione):
            unica.riunisci(self.vecchia, self.base)
        self.vecchia.refresh_from_db()
        self.assertTrue(self.vecchia.is_active)

    def test_i_livelli_importati_non_sono_da_riunire(self):
        self.assertEqual(unica.piante_da_riunire(self.base), [])
        self.metti(self.vecchia, self.asset("PU-Y"), 20, 20)
        self.assertEqual([r["pianta"] for r in unica.piante_da_riunire(self.base)], [self.vecchia])


class AllineamentoVeroTests(_Base):
    def setUp(self):
        super().setUp()
        self.base.image.save("muri.png", ContentFile(_png_da_pdf(_pdf())), save=True)

    def test_vecchia_pianta_ruotata(self):
        vecchia = _pianta("Officina 1", "Ruotata", _png_da_pdf(_pdf(ruota=True, scala=0.8)))
        # stesso angolo dei muri (95, 5) nelle due piante
        self.metti(vecchia, self.asset("PU-R"), round((420 - 20 - 5 * 4) / 420 * 100, 2), round((20 + 95 * 4) / 600 * 100, 2))
        r = self.client.post(reverse("assets:plant_layout_editor") + "?sistema=1", {"action": "allinea", "id": vecchia.pk})
        self.assertEqual(r.status_code, 200, r.content)
        punto = r.json()["punti"][0]
        self.assertAlmostEqual(punto["x"], (20 + 95 * 5) / 600 * 100, delta=1.5)
        self.assertAlmostEqual(punto["y"], (20 + 5 * 5) / 420 * 100, delta=2)

    def test_verifica_come_livello(self):
        sistema = PeriodicCheckSystem.objects.create(name="Elettrico di prova")
        tipo = PeriodicCheckType.objects.create(system=sistema, name="Luci di prova", method=PeriodicCheckType.METHOD_LAYOUT)
        layout = PeriodicCheckLayout(check_type=tipo, is_active=True)
        layout.source_pdf.save("luci.pdf", ContentFile(_pdf()), save=True)
        PeriodicCheckPoint.objects.create(layout=layout, code="1", x=300, y=210)
        self.assertEqual(unica.livelli_verifiche(self.base), [])
        r = self.client.post(reverse("assets:plant_layout_editor") + "?sistema=1", {"action": "allinea_verifica", "id": layout.pk})
        self.assertEqual(r.status_code, 200, r.content)
        livello = unica.livelli_verifiche(self.base)[0]
        self.assertEqual(livello["id"], -layout.pk)
        self.assertAlmostEqual(livello["markers"][0]["x_percent"], 50, delta=1.5)
        self.assertAlmostEqual(livello["markers"][0]["y_percent"], 50, delta=1.5)
        self.assertContains(self.client.get(reverse("assets:plant_layout_map")), f'data-pl-livello="-{layout.pk}"')
        r = self.client.get(reverse("assets:periodic_check_system_detail", args=[sistema.pk]))
        self.assertContains(r, f"livelli=-{layout.pk}")


class ConfermaTests(_Base):
    def test_lettura_certe_e_dubbi_poi_conferma(self):
        nuovo, spostato, fermo = (self.asset(f"PU-{n}", internal_number=n) for n in ("701", "702", "703"))
        pdf = _pdf(sigle=((20, 20, "-701-"), (60, 20, "-702-"), (60, 55, "-703-")))
        pianta = _pianta("Macchine", "Macchine lette", _png_da_pdf(pdf), base=self.base, allineamento={"matrice": [1, 0, 0, 0, 1, 0]}, importazione={"file": "x.pdf"})
        pianta.sorgente_pdf.save("x.pdf", ContentFile(pdf), save=True)
        self.assertEqual(unica.piante_da_leggere(self.base), [pianta])
        prima = {r["asset"]: r for r in unica.leggi(pianta, self.base)["righe"]}
        self.assertEqual(set(prima), {nuovo.pk, spostato.pk, fermo.pk})
        self.metti(self.base, fermo, prima[fermo.pk]["x"], prima[fermo.pk]["y"])
        self.metti(self.base, spostato, 5, 90)
        url = reverse("assets:plant_layout_editor") + "?sistema=1"
        d = self.client.post(url, {"action": "leggi", "id": pianta.pk}).json()
        righe = {r["asset"]: r for r in d["righe"]}
        self.assertEqual(d["a_posto"], 1)
        self.assertTrue(righe[nuovo.pk]["certa"])
        self.assertFalse(righe[spostato.pk]["certa"])
        n = righe[nuovo.pk]
        self.client.post(url, {"action": "conferma", "letta": pianta.pk, "scelta": [f"{nuovo.pk}:{pianta.pk}:{n['x']}:{n['y']}", "rotta"]})
        m = PlantLayoutMarker.objects.get(asset=nuovo)
        self.assertEqual((m.layout_id, float(m.x_percent)), (self.base.pk, n["x"]))  # le macchine stanno sulla principale
        self.assertEqual(float(PlantLayoutMarker.objects.get(asset=spostato).x_percent), 5.0)
        self.assertEqual(unica.piante_da_leggere(self.base), [])


class RepartiTests(_Base):
    def test_proposta_dalle_macchine_dentro(self):
        for i, reparto in enumerate(("Torni", "Torni", "Frese")):
            self.metti(self.base, self.asset(f"PU-T{i}", reparto=reparto), 10 + i, 10)
        area = PlantLayoutArea.objects.create(layout=self.base, name="Zona A", x_percent=5, y_percent=5, width_percent=20, height_percent=20)
        dati = unica.reparti(self.base)
        self.assertEqual(dati["aree"][0]["proposta"], "Torni")
        self.assertEqual(dati["senza_area"], [("Torni", 2), ("Frese", 1)])
        url = reverse("assets:plant_layout_editor") + "?sistema=1"
        self.assertContains(self.client.get(url), "2 macchine su 3")
        self.client.post(url, {"action": "reparti", f"reparto_{area.pk}": "Inventato"})
        area.refresh_from_db()
        self.assertEqual(area.reparto_code, "")
        self.client.post(url, {"action": "reparti", f"reparto_{area.pk}": "Torni"})
        area.refresh_from_db()
        self.assertEqual(area.reparto_code, "Torni")


class MatriceTests(TestCase):
    def test_inversa(self):
        m = calcola_matrice([[10, 10, 30, 20], [80, 70, 60, 90]], (200, 100), (300, 200))
        x, y = unica.porta(unica.inversa(m), *unica.porta(m, 33, 44))
        self.assertAlmostEqual(x, 33, places=4)
        self.assertAlmostEqual(y, 44, places=4)


class AutomaticoTests(_Base):
    """``planimetria_auto``: fa i passi sicuri, i dubbi restano alle persone."""

    def _vecchia(self, punteggio):
        v = _pianta("Officina 1", "Officina vecchia")
        v.allineamento = {"proposta": {"base": self.base.pk, "base_immagine": self.base.image.name, "immagine": v.image.name,
                                       "matrice": [0.5, 0, 40, 0, 0.5, 40], "punteggio": punteggio}}
        v.save()
        self.metti(v, self.asset("PA-M"), 20, 20)
        return v

    def test_riunisce_se_combacia_e_la_seconda_volta_non_fa_nulla(self):
        from assets.services.planimetria_auto import sistema_da_sola
        from core.models import AuditLog

        v, vuota = self._vecchia(0.9), _pianta("Gru", "Solo segnaposti")
        self.metti(vuota, self.asset("PA-S"), 50, 50)
        esito = sistema_da_sola()
        self.assertEqual((esito["riunite"], esito["spostati"], esito["dubbi"]), (2, 1, []))
        for p in (v, vuota):
            p.refresh_from_db()
            self.assertFalse(p.is_active)
        self.assertEqual(AuditLog.objects.filter(azione="planimetria_riunita").count(), 2)
        self.assertEqual({k: x for k, x in sistema_da_sola().items() if x}, {})

    def test_punteggio_basso_resta_alle_persone(self):
        from assets.services.planimetria_auto import sistema_da_sola

        v = self._vecchia(0.6)
        self.assertEqual(sistema_da_sola()["dubbi"], [v.name])
        v.refresh_from_db()
        self.assertTrue(v.is_active)
        self.assertIn("proposta", v.allineamento)  # la persona la puo' ancora riunire
        self.assertEqual(sistema_da_sola()["dubbi"], [v.name])

    def test_colloca_solo_i_certi_e_lascia_i_dubbi(self):
        from assets.models import AssetTimelineEntry
        from assets.services.planimetria_auto import sistema_da_sola

        nuovo, spostato = self.asset("PA-1", internal_number="701"), self.asset("PA-2", internal_number="702")
        pdf = _pdf(sigle=((20, 20, "-701-"), (60, 20, "-702-")))
        p = _pianta("Macchine", "Macchine lette", _png_da_pdf(pdf), base=self.base, allineamento={"matrice": [1, 0, 0, 0, 1, 0]}, importazione={"file": "x.pdf"})
        p.sorgente_pdf.save("x.pdf", ContentFile(pdf), save=True)
        self.metti(self.base, spostato, 5, 90)
        esito = sistema_da_sola()
        self.assertEqual((esito["collocati"], esito["da_guardare"]), (1, 1))
        self.assertTrue(PlantLayoutMarker.objects.filter(asset=nuovo).exists())
        self.assertTrue(AssetTimelineEntry.objects.filter(asset=nuovo, tag="PLANIMETRIA").exists())
        self.assertEqual(float(PlantLayoutMarker.objects.get(asset=spostato).x_percent), 5.0)
        self.assertEqual(unica.piante_da_leggere(self.base), [p])  # resta aperta per il dubbio
        self.assertEqual(sistema_da_sola()["da_guardare"], 1)

    def test_reparto_solo_se_quasi_tutte_le_macchine(self):
        from assets.services.planimetria_auto import sistema_da_sola

        for i, reparto in enumerate(("Torni", "Torni", "Torni", "Frese")):
            self.metti(self.base, self.asset(f"PA-T{i}", reparto=reparto), 10 + i, 10)
        area = PlantLayoutArea.objects.create(layout=self.base, name="Zona A", x_percent=5, y_percent=5, width_percent=20, height_percent=20)
        self.assertEqual(sistema_da_sola()["reparti"], 0)
        Asset.objects.filter(reparto="Frese").update(reparto="Torni")
        self.assertEqual(sistema_da_sola()["reparti"], 1)
        area.refresh_from_db()
        self.assertEqual(area.reparto_code, "Torni")

    def test_pulsante_mette_in_coda(self):
        from unittest.mock import patch

        self._vecchia(0.9)
        url = reverse("assets:plant_layout_editor") + "?sistema=1"
        self.assertContains(self.client.get(url), "Sistema da solo")
        with patch("django_q.tasks.async_task") as coda:
            self.client.post(url, {"action": "automatico"})
            self.assertEqual(coda.call_args[0][0], "assets.tasks.run_sistema_piante")
