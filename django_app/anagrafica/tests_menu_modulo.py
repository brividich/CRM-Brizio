"""Impostazioni › Navigazione: editor del menu del modulo (views_menu_modulo)."""
from __future__ import annotations

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from anagrafica.models import SubnavCategoriaAnagrafica as Pilastro
from anagrafica.models import SubnavLinkAnagrafica as Voce
from anagrafica.views_menu_modulo import dati_menu

ROTTE = [("anagrafica:index", "Dashboard"), ("anagrafica:scadenzario", "Scadenzario")]


class MenuModuloTests(TestCase):
    def setUp(self):
        Voce.objects.all().delete()
        Pilastro.objects.all().delete()
        self.admin = get_user_model().objects.create_superuser("menu.admin", "menu@example.com", "x")
        self.client.force_login(self.admin)
        self.persone = Pilastro.objects.create(nome="Persone", ordine=100)
        self.altro = Pilastro.objects.create(nome="Organizzazione", ordine=200)
        self.a = Voce.objects.create(categoria=self.persone, etichetta="Elenco", gruppo="Dipendenti",
                                     url_type="named", url_value="anagrafica:index", ordine=100)
        self.b = Voce.objects.create(categoria=self.altro, etichetta="Doppione", gruppo="Struttura",
                                     url_type="named", url_value="anagrafica:index", ordine=200)
        self.c = Voce.objects.create(categoria=self.altro, etichetta="Rotta sparita", gruppo="Struttura",
                                     url_type="named", url_value="anagrafica:non_esiste", ordine=201)
        self.sistema = Voce.objects.create(etichetta="Dashboard", url_type="named", url_value="anagrafica:scadenzario",
                                           ordine=0, is_sistema=True)

    def post(self, nome, dati):
        return self.client.post(reverse(f"anagrafica:{nome}"), json.dumps(dati), content_type="application/json",
                                HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_dati_barra_e_da_sistemare(self):
        d = dati_menu(ROTTE)
        self.assertEqual(d["barra"][0], {"tipo": "voce", "id": self.sistema.pk})
        self.assertEqual([e["id"] for e in d["barra"][1:]], [self.persone.pk, self.altro.pk])
        problemi = {p["nome"]: p["testo"] for p in d["da_sistemare"]}
        self.assertIn("stessa pagina", problemi["Doppione"])
        self.assertIn("non esiste più", problemi["Rotta sparita"])

    def test_pagina_impostazioni_mostra_editor(self):
        r = self.client.get(reverse("anagrafica:impostazioni") + "?tab=navigazione")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'id="menu-modulo"')
        self.assertContains(r, 'id="mm-dati"')

    def test_sposta_voce_in_altro_pilastro_va_in_coda_al_gruppo(self):
        r = self.post("subnav_api_voce_salva", {"id": self.a.pk, "nome": "Elenco persone", "pilastro": self.altro.pk,
                                                "gruppo": "Struttura", "indirizzo": "anagrafica:index"})
        self.assertEqual(r.status_code, 200, r.content)
        self.a.refresh_from_db()
        self.assertEqual((self.a.categoria_id, self.a.gruppo, self.a.etichetta), (self.altro.pk, "Struttura", "Elenco persone"))
        self.assertEqual(self.a.ordine, 202)

    def test_voce_di_sistema_non_cambia_pagina_e_non_si_elimina(self):
        self.post("subnav_api_voce_salva", {"id": self.sistema.pk, "nome": "Home", "indirizzo": "/altrove/"})
        self.sistema.refresh_from_db()
        self.assertEqual((self.sistema.etichetta, self.sistema.url_value), ("Home", "anagrafica:scadenzario"))
        r = self.post("subnav_api_voce_elimina", {"id": self.sistema.pk})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Voce.objects.filter(pk=self.sistema.pk).exists())

    def test_nuova_voce_con_pagina_inesistente_rifiutata(self):
        r = self.post("subnav_api_voce_salva", {"nome": "X", "indirizzo": "anagrafica:non_esiste"})
        self.assertEqual(r.status_code, 400)
        r = self.post("subnav_api_voce_salva", {"nome": "X", "indirizzo": "/anagrafica/x/", "pilastro": self.persone.pk})
        self.assertEqual(r.status_code, 200)

    def test_ordina_rinumera_a_blocchi(self):
        r = self.post("subnav_api_ordina", {
            "barra": [{"tipo": "pilastro", "id": self.altro.pk}, {"tipo": "voce", "id": self.sistema.pk},
                      {"tipo": "pilastro", "id": self.persone.pk}],
            "pilastri": {str(self.altro.pk): [self.c.pk, self.b.pk], str(self.persone.pk): [self.a.pk]},
        })
        self.assertEqual(r.status_code, 200)
        ordini = dict(Voce.objects.values_list("pk", "ordine"))
        self.assertEqual((ordini[self.c.pk], ordini[self.b.pk], ordini[self.sistema.pk], ordini[self.a.pk]), (100, 101, 200, 300))
        d = dati_menu(ROTTE)
        self.assertEqual([e["id"] for e in d["barra"]], [self.altro.pk, self.sistema.pk, self.persone.pk])

    def test_pilastro_con_voci_non_si_elimina(self):
        r = self.post("subnav_api_pilastro_elimina", {"id": self.persone.pk})
        self.assertEqual(r.status_code, 400)
        vuoto = Pilastro.objects.create(nome="Vuoto")
        r = self.post("subnav_api_pilastro_elimina", {"id": vuoto.pk})
        self.assertEqual(r.status_code, 200)

    def test_non_admin_riceve_json_403(self):
        utente = get_user_model().objects.create_user("menu.utente", "u@example.com", "x")
        self.client.force_login(utente)
        r = self.post("subnav_api_voce_salva", {"id": self.a.pk, "attiva": False})
        self.assertIn(r.status_code, (401, 403))
        self.assertEqual(r["Content-Type"].split(";")[0], "application/json")
        self.a.refresh_from_db()
        self.assertTrue(self.a.is_active)
