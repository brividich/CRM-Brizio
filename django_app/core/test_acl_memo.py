"""Memoria dei permessi per i controlli in blocco (menu, richieste GET): stessi esiti, meno query."""
from __future__ import annotations

from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from core.acl_resolver import memo_attiva, memo_permessi, resolve_permission_decision
from core.legacy_cache import bump_legacy_cache_version
from core.legacy_models import Ruolo, UtenteLegacy
from core.models import (
    AccessGroup,
    AccessGroupMembership,
    GroupPermissionGrant,
    PermissionDefinition,
    UserPermissionGrant,
)
from core.test_acl_v2 import _clear_legacy_acl_tables, _ensure_legacy_acl_tables

RUOLO_ID = 78
CODICI = [f"assets.pagina_{i}.view" for i in range(8)]


@override_settings(LEGACY_AUTH_ENABLED=True)
class MemoPermessiTests(TestCase):
    def setUp(self):
        _ensure_legacy_acl_tables()
        _clear_legacy_acl_tables()
        cache.clear()
        Ruolo.objects.create(id=RUOLO_ID, nome="manutenzione")
        self.utente = UtenteLegacy.objects.create(
            nome="Mario Memo", email="memo@example.local", password="x", ruolo="manutenzione",
            attivo=True, deve_cambiare_password=False, ruolo_id=RUOLO_ID,
        )
        self.permessi = {c: PermissionDefinition.objects.create(code=c, label=c, module="assets") for c in CODICI}
        gruppo = AccessGroup.objects.create(code="memo", label="Memo", priority=100)
        AccessGroupMembership.objects.create(group=gruppo, legacy_user_id=self.utente.id)
        for c in CODICI[:3]:
            GroupPermissionGrant.objects.create(group=gruppo, permission=self.permessi[c], enabled=True)
        GroupPermissionGrant.objects.create(group=gruppo, permission=self.permessi[CODICI[3]], enabled=False)
        UserPermissionGrant.objects.create(legacy_user_id=self.utente.id, permission=self.permessi[CODICI[4]], enabled=True)
        UserPermissionGrant.objects.create(legacy_user_id=self.utente.id, permission=self.permessi[CODICI[0]], enabled=False)
        bump_legacy_cache_version()

    def _esiti(self):
        return [
            (resolve_permission_decision(permission_code=c, legacy_user=self.utente).allowed,
             resolve_permission_decision(permission_code=c, legacy_user=self.utente).level)
            for c in CODICI
        ]

    def test_stessi_esiti_con_e_senza_memoria(self):
        senza = self._esiti()
        with memo_permessi():
            con = self._esiti()
        self.assertEqual(senza, con)
        # Override personale che nega vince sul gruppo che concede.
        self.assertFalse(con[0][0])
        self.assertTrue(con[4][0])

    def test_meno_query_con_la_memoria(self):
        with CaptureQueriesContext(connection) as senza:
            self._esiti()
        with memo_permessi(), CaptureQueriesContext(connection) as con:
            self._esiti()
        self.assertLess(len(con.captured_queries), len(senza.captured_queries) / 2)

    def test_memoria_solo_dentro_il_blocco(self):
        self.assertIsNone(memo_attiva())
        with memo_permessi():
            self.assertIsNotNone(memo_attiva())
            with memo_permessi():  # annidato: stessa memoria
                self.assertIsNotNone(memo_attiva())
        self.assertIsNone(memo_attiva())


class MemoVersioniTests(TestCase):
    """Versione permessi/menu e «amministratori» letti una volta per GET; chi invalida rilegge il valore nuovo."""

    def setUp(self):
        cache.clear()

    def test_versione_permessi_letta_una_volta_nel_blocco(self):
        from unittest import mock

        from core.permessi import cache as permessi_cache

        permessi_cache.versione_permessi()  # la chiave esiste
        with mock.patch.object(permessi_cache.cache, "get", wraps=permessi_cache.cache.get) as letture:
            with memo_permessi():
                for _ in range(20):
                    permessi_cache.versione_permessi()
            self.assertEqual(letture.call_count, 1)
            for _ in range(3):
                permessi_cache.versione_permessi()
            self.assertEqual(letture.call_count, 4)

    def test_invalida_dentro_il_blocco_rilegge_la_versione_nuova(self):
        from core.navigation_registry import bump_navigation_registry_version, get_navigation_registry_version
        from core.permessi.cache import invalida_permessi, versione_permessi

        with memo_permessi():
            prima = versione_permessi()
            menu_prima = get_navigation_registry_version()
            invalida_permessi()
            self.assertEqual(versione_permessi(), prima + 1)
            self.assertGreater(get_navigation_registry_version(), menu_prima)
            menu = get_navigation_registry_version()
            bump_navigation_registry_version()
            self.assertEqual(get_navigation_registry_version(), menu + 1)
        self.assertEqual(versione_permessi(), prima + 1)

    def test_amministratori_e_organigramma_in_memoria(self):
        from core.permessi.cache import utenti_amministratori_da_ruolo
        from core.permessi.organigramma import profili_da_organigramma

        with memo_permessi():
            utenti_amministratori_da_ruolo()
            profili_da_organigramma(4242)
            with CaptureQueriesContext(connection) as ctx:
                for _ in range(5):
                    self.assertEqual(utenti_amministratori_da_ruolo(), frozenset())
                    self.assertEqual(profili_da_organigramma(4242), [])
            self.assertEqual(len(ctx.captured_queries), 0)
            # il chiamante può modificare la lista senza toccare la memoria
            profili_da_organigramma(4242).append(1)
            self.assertEqual(profili_da_organigramma(4242), [])

    def test_carico_una_volta_anche_da_thread_paralleli(self):
        """Ctrl+K esegue i blocchi in parallelo con lo stesso contesto: la memoria si riempie una volta."""
        import contextvars
        import threading
        import time
        from concurrent.futures import ThreadPoolExecutor

        from core.acl_resolver import memo_carica

        chiamate = []
        partenza = threading.Barrier(6)

        def carica():
            chiamate.append(1)
            time.sleep(0.05)
            return "valore"

        def lavoro():
            partenza.wait()
            return memo_carica(memo_attiva(), ("prova",), carica)

        with memo_permessi(), ThreadPoolExecutor(max_workers=6) as pool:
            futuri = [pool.submit(contextvars.copy_context().run, lavoro) for _ in range(6)]
            esiti = [f.result() for f in futuri]
        self.assertEqual(esiti, ["valore"] * 6)
        self.assertEqual(len(chiamate), 1)

    def test_catalogo_permessi_letto_una_volta_nel_blocco(self):
        from core.acl_resolver import resolve_permission_decision as decidi

        with memo_permessi():
            decidi(permission_code="assets.inesistente.view", legacy_user_id=1, legacy_role_id=None)
            with CaptureQueriesContext(connection) as ctx:
                for _ in range(5):
                    decidi(permission_code="assets.inesistente.view", legacy_user_id=1, legacy_role_id=None)
            self.assertFalse([q for q in ctx.captured_queries if "core_permissiondefinition" in q["sql"]])


@override_settings(ACL_BINDINGS_CACHE_SECONDS=60)
class BindingsDiProcessoTests(TestCase):
    """Binding rotta -> permesso: la lista si rilegge solo se cambia l'impronta (misura prod 10/12/2026)."""

    def setUp(self):
        from core import acl_v2

        acl_v2._BINDINGS_PROCESSO.update({"impronta": None, "letti_il": 0.0, "lista": None})
        self.addCleanup(acl_v2._BINDINGS_PROCESSO.update, {"impronta": None, "letti_il": 0.0, "lista": None})
        self.permesso = PermissionDefinition.objects.create(code="assets.prova_bind.view", label="x", module="assets")

    def _lista(self):
        from core.acl_v2 import _bindings_attivi

        return _bindings_attivi()

    def test_lista_riusata_e_riletta_quando_cambia(self):
        from core.models import RoutePermissionBinding

        b = RoutePermissionBinding.objects.create(route_name="assets:prova_bind", permission=self.permesso)
        prima = self._lista()
        with CaptureQueriesContext(connection) as ctx:
            self.assertIs(self._lista(), prima)
        self.assertFalse([q for q in ctx.captured_queries if "JOIN" in q["sql"]])  # solo l'impronta
        b.priority = 5
        b.save()
        dopo = self._lista()
        self.assertIsNot(dopo, prima)
        self.assertEqual([x.priority for x in dopo if x.pk == b.pk], [5])
        b.delete()
        self.assertNotIn(b.pk, [x.pk for x in self._lista()])

    def test_modifiche_in_blocco_viste_dall_impronta(self):
        """``update()`` non tocca ``updated_at``: spegnere, riaccendere o cambiare priorità si vede lo stesso subito."""
        from core.models import RoutePermissionBinding

        b = RoutePermissionBinding.objects.create(route_name="assets:prova_bind", permission=self.permesso)
        prima = self._lista()
        RoutePermissionBinding.objects.filter(pk=b.pk).update(is_active=False)
        spento = self._lista()
        self.assertIsNot(spento, prima)
        self.assertNotIn(b.pk, [x.pk for x in spento])
        RoutePermissionBinding.objects.filter(pk=b.pk).update(is_active=True, priority=120)   # come acl_cleanup
        acceso = self._lista()
        self.assertEqual([x.priority for x in acceso if x.pk == b.pk], [120])
        RoutePermissionBinding.objects.filter(pk=b.pk).update(priority=121)
        self.assertEqual([x.priority for x in self._lista() if x.pk == b.pk], [121])

    def test_permesso_disattivato_rilegge(self):
        from core.models import RoutePermissionBinding

        RoutePermissionBinding.objects.create(route_name="assets:prova_bind", permission=self.permesso)
        prima = self._lista()
        self.permesso.is_active = False
        self.permesso.save()
        self.assertIsNot(self._lista(), prima)
