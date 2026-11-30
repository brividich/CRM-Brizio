"""Permessi dei ruoli del portale: letture leggere e indice di copertura per gruppo (Backup v2, B7)."""
from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from core.acl_resolver import _CAMPI_GRANT_GRUPPO, group_grants_map, memo_permessi, resolve_group_grant
from core.legacy_cache import bump_legacy_cache_version
from core.legacy_models import Ruolo, UtenteLegacy
from core.models import AccessGroup, AccessGroupMembership, GroupPermissionGrant, PermissionDefinition
from core.test_acl_v2 import _clear_legacy_acl_tables, _ensure_legacy_acl_tables

PERM = "assets.gestione_admin.view"
RUOLO_ID = 78


class IndiceCoperturaTests(SimpleTestCase):
    def test_indice_di_copertura_al_posto_di_quello_automatico(self):
        indici = {i.name: i for i in GroupPermissionGrant._meta.indexes}
        cop = indici["core_gpg_grp_cop"]
        self.assertEqual(cop.fields, ["group"])
        self.assertEqual(set(cop.include), {"permission", "enabled", "note"})
        # Niente doppione: la chiave esterna non ha più il suo indice automatico.
        self.assertFalse(GroupPermissionGrant._meta.get_field("group").db_index)
        # Le colonne del grant lette dal risolutore stanno nell'indice (chiave primaria sempre presente).
        del_grant = {c for c in _CAMPI_GRANT_GRUPPO if "__" not in c}
        self.assertEqual(del_grant, {"id", "enabled", "note", "permission_id"})


@override_settings(LEGACY_AUTH_ENABLED=True)
class LettureLeggereTests(TestCase):
    def setUp(self):
        _ensure_legacy_acl_tables()
        _clear_legacy_acl_tables()
        cache.clear()
        Ruolo.objects.create(id=RUOLO_ID, nome="manutenzione")
        self.legacy_user = UtenteLegacy.objects.create(
            nome="Utente Sintetico", email="sintetico@example.local", password="x", ruolo="manutenzione",
            attivo=True, deve_cambiare_password=False, ruolo_id=RUOLO_ID,
        )
        self.permission = PermissionDefinition.objects.create(code=PERM, label="Assets - Impostazioni", module="assets")
        self.base = AccessGroup.objects.create(code="base", label="Base", priority=10)
        self.capi = AccessGroup.objects.create(code="capi", label="Capi", priority=800)
        for gruppo in (self.base, self.capi):
            AccessGroupMembership.objects.create(group=gruppo, legacy_user_id=self.legacy_user.id)
        GroupPermissionGrant.objects.create(group=self.base, permission=self.permission, enabled=True, note="di base")
        GroupPermissionGrant.objects.create(group=self.capi, permission=self.permission, enabled=False, note="chiuso ai capi")
        bump_legacy_cache_version()

    def _letture_grant(self, catturate):
        return [q["sql"] for q in catturate.captured_queries
                if 'FROM "core_grouppermissiongrant"' in q["sql"]]

    def _verifica(self, vincente, tutti):
        self.assertEqual((vincente["group_code"], vincente["enabled"], vincente["note"], vincente["priority"]),
                         ("capi", False, "chiuso ai capi", 800))
        self.assertEqual([(r["group_code"], r["group_label"], r["note"]) for r in tutti],
                         [("capi", "Capi", "chiuso ai capi"), ("base", "Base", "di base")])
        self.assertTrue(all(r["exists"] and r["id"] for r in tutti))

    def test_senza_memoria_una_lettura_senza_updated_at(self):
        with CaptureQueriesContext(connection) as q:
            vincente, tutti = resolve_group_grant(permission_code=PERM, legacy_user_id=self.legacy_user.id)
        self._verifica(vincente, tutti)
        letture = self._letture_grant(q)
        self.assertEqual(len(letture), 1, letture)          # nessuna rilettura riga per riga dei campi differiti
        self.assertNotIn("updated_at", letture[0])
        self.assertIn('"note"', letture[0])

    def test_con_la_memoria_una_lettura_per_richiesta(self):
        with memo_permessi(), CaptureQueriesContext(connection) as q:
            vincente, tutti = resolve_group_grant(permission_code=PERM, legacy_user_id=self.legacy_user.id)
            resolve_group_grant(permission_code=PERM, legacy_user_id=self.legacy_user.id)
            resolve_group_grant(permission_code="altro.permesso.view", legacy_user_id=self.legacy_user.id)
        self._verifica(vincente, tutti)
        letture = self._letture_grant(q)
        self.assertEqual(len(letture), 1, letture)
        self.assertNotIn("updated_at", letture[0])

    def test_mappa_del_menu_una_lettura_con_tre_colonne(self):
        with CaptureQueriesContext(connection) as q:
            self.assertEqual(group_grants_map(self.legacy_user.id), {PERM: False})
        letture = self._letture_grant(q)
        self.assertEqual(len(letture), 1, letture)
        for colonna in ("updated_at", '"note"'):
            self.assertNotIn(colonna, letture[0])
