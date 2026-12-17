"""«Menu del portale»: istantanee del menu e «Proponi scorciatoie» (17/12/2026)."""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from admin_portale.scorciatoie_proposte import PROPOSTE, proposta_per
from admin_portale.tests import _ensure_utenti_table
from core.legacy_models import UtenteLegacy
from core.models import ModuleCategory, NavigationItem, NavigationSnapshot, UserNavigationOverride
from core.navigation_registry import publish_navigation_snapshot, restore_navigation_snapshot


class _Base(TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        _ensure_utenti_table()
        self.admin_user = get_user_model().objects.create_superuser(
            username="admin-istantanee", email="admin.ist@test.local", password="pass12345")
        UtenteLegacy.objects.create(
            nome="Admin Ist", email="admin.ist@test.local", password="*AD_MANAGED*",
            ruolo="admin", ruolo_id=1, attivo=True, deve_cambiare_password=False)
        NavigationItem.objects.all().delete()
        self.area = ModuleCategory.objects.create(key="area-ist", label="Area", order=1)
        self.voce = NavigationItem.objects.create(
            code="voce-dpi", label="DPI", section="topbar", route_name="dpi:dashboard", category=self.area, order=10)
        self.client.force_login(self.admin_user)


class IstantaneeTests(_Base):
    def test_ripristino_aggiorna_al_posto_tiene_categoria_e_scelte_personali(self):
        override = UserNavigationOverride.objects.create(legacy_user_id=5, item=self.voce, enabled=True)
        snap = publish_navigation_snapshot()
        self.voce.label = "Cambiata"
        self.voce.category = None
        self.voce.save()
        nuova = NavigationItem.objects.create(code="nata-dopo", label="Nata dopo", section="topbar", url_path="/x/")

        esito = restore_navigation_snapshot(snap)

        self.voce.refresh_from_db()
        self.assertEqual(self.voce.label, "DPI")
        self.assertEqual(self.voce.category_id, self.area.id)
        self.assertTrue(UserNavigationOverride.objects.filter(id=override.id).exists())
        nuova.refresh_from_db()
        self.assertFalse(nuova.is_visible)
        self.assertEqual(esito, {"aggiornate": 1, "ricreate": 0, "nascoste": 1})

    def test_salva_e_ripristina_dalla_pagina(self):
        self.client.post(reverse("admin_portale:menu_snapshot_salva"), {"nota": "prima"})
        snap = NavigationSnapshot.objects.get(note="prima")
        NavigationItem.objects.filter(id=self.voce.id).update(label="Altro nome")

        resp = self.client.post(reverse("admin_portale:menu_snapshot_ripristina", args=[snap.id]))

        self.assertEqual(resp.status_code, 302)
        self.assertEqual(NavigationItem.objects.get(id=self.voce.id).label, "DPI")
        # Prima del ripristino si salva com'era: si può tornare indietro.
        self.assertTrue(NavigationSnapshot.objects.filter(note__startswith="Prima di ripristinare").exists())
        pagina = self.client.get(reverse("admin_portale:navigation_builder"))
        self.assertContains(pagina, "Istantanee del menu")
        self.assertContains(pagina, "prima")


    def test_pagina_si_apre_con_istantanea_senza_autore(self):
        # Le istantanee salvate da comandi o dal vecchio «Pubblica» non hanno autore: la pagina dava errore 500.
        publish_navigation_snapshot(note="senza autore")
        pagina = self.client.get(reverse("admin_portale:navigation_builder"))
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, "senza autore")


class ProponiScorciatoieTests(_Base):
    def test_riempie_solo_le_voci_vuote(self):
        piena = NavigationItem.objects.create(
            code="voce-contatori", label="Contatori", section="topbar", url_path="/contatori/",
            scorciatoie=[{"label": "Mia", "route_name": "contatori:macchine"}])

        resp = self.client.post(reverse("admin_portale:menu_proponi_scorciatoie"))

        self.assertEqual(resp.status_code, 302)
        self.voce.refresh_from_db()
        self.assertEqual(self.voce.scorciatoie, proposta_per("dpi:dashboard"))
        self.assertTrue(self.voce.scorciatoie)
        piena.refresh_from_db()
        self.assertEqual(piena.scorciatoie, [{"label": "Mia", "route_name": "contatori:macchine"}])
        self.assertTrue(NavigationSnapshot.objects.filter(note__contains="Proponi scorciatoie").exists())

    def test_tutte_le_proposte_puntano_a_pagine_esistenti(self):
        for pagina, voci in PROPOSTE.items():
            with self.subTest(pagina=pagina):
                self.assertEqual(len(proposta_per(pagina)), len(voci))
                self.assertLessEqual(len(voci), 8)
