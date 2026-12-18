"""«@» nella conversazione: si propone solo chi è abilitato a Gestione anomalie. Dati sintetici."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from anomalie import incaricati
from core.models import Profile


class CitabiliTests(TestCase):
    def setUp(self):
        cache.delete("anomalie_abilitati_menzione")
        self.addCleanup(cache.delete, "anomalie_abilitati_menzione")
        User = get_user_model()
        for uid, attivo in ((1, True), (2, True), (3, False)):
            u = User.objects.create_user(f"sint{uid}", password="x", is_active=attivo)
            Profile.objects.create(user=u, legacy_user_id=uid)
        self.utenti = [SimpleNamespace(id=i, nome=n) for i, n in ((1, "Rossi Anna"), (2, "Bianchi Ugo"), (3, "Verdi Lia"), (4, "Neri Piero"))]

    def _abilitati(self, regola):
        with patch("core.legacy_models.UtenteLegacy.objects") as m, patch(
                "core.acl_v2.resolve_acl_access", side_effect=regola) as r:
            m.filter.return_value = self.utenti
            return incaricati._abilitati(self.utenti), r

    def test_solo_chi_apre_la_pagina_e_ha_un_account_attivo(self):
        ok, r = self._abilitati(lambda path, legacy_user, django_user: {"allowed": legacy_user.id != 2})
        self.assertEqual(ok, {1})
        self.assertEqual({c.kwargs["path"] for c in r.call_args_list}, {"/gestione-anomalie"})
        # In cache: la seconda richiesta non ricalcola.
        _, r = self._abilitati(lambda **k: {"allowed": True})
        r.assert_not_called()

    def test_errore_nei_permessi_esclude(self):
        self.assertEqual(self._abilitati(RuntimeError("acl"))[0], set())
