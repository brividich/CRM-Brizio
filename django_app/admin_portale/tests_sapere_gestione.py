"""Gestione delle risorse Sapere: modifica, azioni in blocco, più file, aperture, ricerche vuote, revisione."""
from __future__ import annotations

import json
from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from admin_portale.views_bacheca import titolo_da_nome_file
from core.models import (Catalogo, CatalogoVoce, HubLink, HubLinkApertura, HubLinkCategory, HubLinkRoleAccess,
                         SapereRicercaVuota)


class SapereGestioneTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser("adm_sg", "a@esempio.invalid", "x")
        self.user = User.objects.create_user("utente_sg", password="x")
        from core.models import UserOnboarding

        UserOnboarding.objects.create(user=self.user, completed=True)  # niente rimando a /onboarding/
        self.cat = HubLinkCategory.objects.create(name="Informatica", slug="it-sg", sezione="self_help")
        self.altra = HubLinkCategory.objects.create(name="Moduli", slug="moduli-sg")
        self.vpn = HubLink.objects.create(category=self.cat, kind=HubLink.KIND_URL, title="VPN vecchia",
                                          url="https://esempio.invalid/vpn")
        self.catalogo = Catalogo.objects.create(titolo="Primo giorno", slug="primo-sg")
        CatalogoVoce.objects.create(catalogo=self.catalogo, tipo=CatalogoVoce.TIPO_RISORSA, hub_link=self.vpn)

    def _json(self, nome, dati):
        return self.client.post(reverse(f"admin_portale:{nome}"), data=json.dumps(dati), content_type="application/json")

    def test_modifica_non_ricrea_e_resta_nel_catalogo(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("admin_portale:api_hub_link_update"), {
            "id": self.vpn.pk, "title": "Configurare la VPN", "description": "Da casa", "category_id": self.altra.pk,
            "url": "https://esempio.invalid/vpn2", "rivedere_entro": "2027-06-30", "responsabile": "Ufficio IT",
            "role_ids": ["4"],
        })
        self.assertEqual(r.status_code, 200, r.content)
        self.vpn.refresh_from_db()
        self.assertEqual((self.vpn.title, self.vpn.category_id, self.vpn.url), ("Configurare la VPN", self.altra.pk, "https://esempio.invalid/vpn2"))
        self.assertEqual((self.vpn.rivedere_entro, self.vpn.responsabile), (date(2027, 6, 30), "Ufficio IT"))
        self.assertEqual(list(self.vpn.role_accesses.values_list("legacy_role_id", flat=True)), [4])
        self.assertTrue(CatalogoVoce.objects.filter(hub_link=self.vpn).exists())

    def test_solo_admin(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse("admin_portale:api_hub_link_update"), {"id": self.vpn.pk, "title": "X"})
        self.assertNotEqual(r.status_code, 200)
        self.vpn.refresh_from_db()
        self.assertEqual(self.vpn.title, "VPN vecchia")

    def test_azioni_in_blocco(self):
        self.client.force_login(self.admin)
        altro = HubLink.objects.create(category=self.cat, kind=HubLink.KIND_URL, title="Stampanti", url="https://esempio.invalid/p")
        ids = [self.vpn.pk, altro.pk]
        self.assertEqual(self._json("api_hub_link_bulk", {"ids": ids, "azione": "sposta", "category_id": self.altra.pk}).status_code, 200)
        self.assertEqual(set(HubLink.objects.filter(pk__in=ids).values_list("category_id", flat=True)), {self.altra.pk})
        self._json("api_hub_link_bulk", {"ids": ids, "azione": "nascondi"})
        self.assertFalse(HubLink.objects.filter(pk__in=ids, is_visible=True).exists())
        self._json("api_hub_link_bulk", {"ids": ids, "azione": "visibilita", "role_ids": [3, 9]})
        self.assertEqual(HubLinkRoleAccess.objects.filter(link_id__in=ids).count(), 4)
        self.assertEqual(self._json("api_hub_link_bulk", {"ids": ids, "azione": "boh"}).status_code, 400)

    def test_titolo_dal_nome_del_file(self):
        self.assertEqual(titolo_da_nome_file("MOD_031-rimborso  spese.pdf"), "MOD 031 rimborso spese")
        self.assertEqual(titolo_da_nome_file(""), "Documento")

    def test_carica_piu_file_scarta_quelli_non_ammessi(self):
        self.client.force_login(self.admin)
        pdf = SimpleUploadedFile("guida_vpn.pdf", b"%PDF-1.4\n%fake\n", content_type="application/pdf")
        exe = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        with patch("admin_portale.views_bacheca._stato_ai"), \
             patch("core.upload_mime.valida_per_estensione", return_value="application/pdf"):
            r = self.client.post(reverse("admin_portale:api_hub_link_upload_multi"),
                                 {"category_id": self.cat.pk, "files": [pdf, exe]})
        dati = r.json()
        self.assertEqual(dati["creati"], 1)
        self.assertIn("virus.exe", dati["errori"][0])
        nuovo = HubLink.objects.get(title="Guida vpn")
        self.assertEqual(nuovo.kind, HubLink.KIND_FILE)
        nuovo.file.delete(save=False)

    def test_aperture_contate_e_visibilita(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse("sapere_apri", args=[self.vpn.pk]))
        self.assertEqual((r.status_code, r["Location"]), (302, "https://esempio.invalid/vpn"))
        self.client.get(reverse("sapere_apri", args=[self.vpn.pk]))
        self.assertEqual(HubLinkApertura.objects.get(link=self.vpn).volte, 2)
        HubLinkRoleAccess.objects.create(link=self.vpn, legacy_role_id=99)
        self.assertEqual(self.client.get(reverse("sapere_apri", args=[self.vpn.pk])).status_code, 404)

    def test_ricerca_vuota_anonima(self):
        url = reverse("api_sapere_ricerca_vuota")
        self.assertEqual(self.client.post(url, {"q": "smart working"}).status_code, 401)
        self.client.force_login(self.user)
        self.client.post(url, {"q": "Smart  Working"})
        self.client.post(url, {"q": "smart working"})
        self.client.post(url, {"q": "ab"})  # troppo corta: non si annota
        self.assertEqual(list(SapereRicercaVuota.objects.values_list("testo", "volte")), [("smart working", 2)])
        self.client.force_login(self.admin)
        html = self.client.get(reverse("admin_portale:bacheca")).content.decode()
        self.assertIn("Cercato in Sapere senza risultati", html)
        self.assertIn("«smart working» · 2 volte", html)
        self._json("api_sapere_ricerca_vuota_delete", {"id": SapereRicercaVuota.objects.get().pk})
        self.assertFalse(SapereRicercaVuota.objects.exists())

    def test_pagina_mostra_filtri_e_colonne(self):
        self.vpn.rivedere_entro = timezone.localdate() - timedelta(days=1)
        self.vpn.save()
        HubLinkApertura.objects.create(link=self.vpn, giorno=timezone.localdate(), volte=7)
        self.client.force_login(self.admin)
        html = self.client.get(reverse("admin_portale:bacheca")).content.decode()
        for testo in ("Da rivedere · 1", "Mai aperte", "AI: solo titolo", "In: Primo giorno", "<b>7</b> aperture",
                      "revisione scaduta", 'id="dlgRisorsa"', "Carica più file"):
            self.assertIn(testo, html)
        self.vpn.refresh_from_db()
        self.assertEqual(self.vpn.ai_stato, HubLink.AI_NON_FILE)  # stato AI calcolato al primo giro

    def test_scadenzario_revisioni(self):
        from types import SimpleNamespace

        from scadenzario import fonti_moduli as fm

        self.vpn.rivedere_entro = date.today() + timedelta(days=5)
        self.vpn.responsabile = "Ufficio IT"
        self.vpn.save()
        ctx = SimpleNamespace(sistema=True, oggi=date.today(), orizzonte=date.today() + timedelta(days=60), request=None)
        voci = fm.collect_sapere(ctx)
        self.assertEqual([(v.titolo, v.soggetto, v.kind) for v in voci], [("VPN vecchia", "Ufficio IT", "revisione")])

    def test_catalogo_aggiungi_piu_risorse_e_riordina(self):
        a = HubLink.objects.create(category=self.cat, kind=HubLink.KIND_URL, title="A", url="https://esempio.invalid/a")
        b = HubLink.objects.create(category=self.cat, kind=HubLink.KIND_URL, title="B", url="https://esempio.invalid/b")
        self.client.force_login(self.admin)
        url = reverse("admin_portale:sapere_catalogo", args=[self.catalogo.pk])
        self.client.post(url, {"azione": "aggiungi_risorse", "hub_link_ids": [a.pk, b.pk, self.vpn.pk]})
        voci = list(self.catalogo.voci.order_by("ordine").values_list("hub_link_id", flat=True))
        self.assertEqual(voci, [self.vpn.pk, a.pk, b.pk])  # la VPN c'era già: non si duplica
        ids = list(self.catalogo.voci.order_by("ordine").values_list("pk", flat=True))
        r = self.client.post(url, {"azione": "riordina", "voce_ids": ",".join(map(str, reversed(ids)))})
        self.assertEqual(r.json(), {"ok": True})
        self.assertEqual(list(self.catalogo.voci.order_by("ordine").values_list("hub_link_id", flat=True)), [b.pk, a.pk, self.vpn.pk])
