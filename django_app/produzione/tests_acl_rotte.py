"""Ogni rotta di Controllo dimensionale ha un permesso: senza, in produzione il portale le crea
un permesso a parte che nessun ruolo ha (14/12/2026: «Analisi quota» negata dall'anomalia)."""
from django.test import SimpleTestCase

from produzione import urls
from produzione.acl_bootstrap import _ROUTE_BINDINGS, PERM_VIEW


class RotteConPermessoTests(SimpleTestCase):
    def test_tutte_le_rotte_hanno_un_permesso(self):
        nomi = {f"produzione:{p.name}" for p in urls.urlpatterns if getattr(p, "name", None)}
        self.assertEqual(sorted(nomi - set(_ROUTE_BINDINGS)), [])

    def test_pannelli_aperti_dall_anomalia_in_sola_lettura(self):
        for nome in ("produzione:api_quota_pannello", "produzione:op_quote"):
            self.assertEqual(_ROUTE_BINDINGS[nome], PERM_VIEW)
