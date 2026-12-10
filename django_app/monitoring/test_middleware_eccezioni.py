"""``IssueCaptureMiddleware``: l'eccezione di una pagina arriva in centrale con classe e traccia.

Misura di produzione del 10/12/2026: i 500 comparivano solo come «HTTP500Response», senza il punto
del codice, perché Django trasforma l'eccezione in risposta prima che torni al middleware.
"""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.test import Client, TestCase, override_settings
from django.urls import path

from monitoring.models import Issue, IssueOccurrence


def _pagina_che_esplode(request):
    raise RuntimeError("esplosione sintetica 123")


def _pagina_non_trovata(request):
    raise Http404("niente qui")


def _pagina_vietata(request):
    raise PermissionDenied("no")


def _pagina_500_senza_eccezione(request):
    return HttpResponse("errore gestito", status=500)


urlpatterns = [
    path("prova/esplode/", _pagina_che_esplode, name="prova_esplode"),
    path("prova/non-trovata/", _pagina_non_trovata, name="prova_non_trovata"),
    path("prova/vietata/", _pagina_vietata, name="prova_vietata"),
    path("prova/cinquecento/", _pagina_500_senza_eccezione, name="prova_cinquecento"),
    path("monitoring/esplode/", _pagina_che_esplode, name="prova_ignorata"),
]


@override_settings(
    ROOT_URLCONF="monitoring.test_middleware_eccezioni",
    MIDDLEWARE=["monitoring.middleware.IssueCaptureMiddleware"],
    MONITORING_ENABLED=True,
    MONITORING_NOTIFY_CRITICAL_BY_EMAIL=False,
    DEBUG=False,
)
class EccezioneDellaPaginaTests(TestCase):
    def setUp(self):
        self.client = Client(raise_request_exception=False)

    def test_eccezione_registrata_una_volta_con_classe_e_traccia(self):
        risposta = self.client.get("/prova/esplode/")
        self.assertEqual(risposta.status_code, 500)
        righe = list(IssueOccurrence.objects.filter(status_code=500))
        self.assertEqual(len(righe), 1, "una riga sola: non anche «HTTP500Response»")
        riga = righe[0]
        self.assertEqual(riga.exception_class, "RuntimeError")
        self.assertEqual(riga.route_name, "prova_esplode")
        self.assertIn("_pagina_che_esplode", riga.traceback_text)
        self.assertIn("test_middleware_eccezioni.py", riga.traceback_text)
        # Stessa gravità di prima (alta): nessuna mail «critico» in più agli amministratori.
        self.assertEqual(riga.issue.severity, Issue.Severity.HIGH)
        self.assertEqual(riga.issue.category, Issue.Category.SYSTEM)

    def test_stessa_eccezione_ripetuta_resta_una_segnalazione(self):
        self.client.get("/prova/esplode/")
        self.client.get("/prova/esplode/")
        self.assertEqual(Issue.objects.filter(category=Issue.Category.SYSTEM).count(), 1)
        self.assertEqual(Issue.objects.get(category=Issue.Category.SYSTEM).occurrences_count, 2)

    def test_404_e_403_non_sono_errori_del_portale(self):
        self.assertEqual(self.client.get("/prova/non-trovata/").status_code, 404)
        self.assertEqual(self.client.get("/prova/vietata/").status_code, 403)
        self.assertFalse(IssueOccurrence.objects.filter(status_code=500).exists())
        self.assertFalse(IssueOccurrence.objects.filter(exception_class__in=["Http404", "PermissionDenied"]).exists())

    def test_500_restituito_senza_eccezione_resta_registrato_come_prima(self):
        self.assertEqual(self.client.get("/prova/cinquecento/").status_code, 500)
        riga = IssueOccurrence.objects.get(status_code=500)
        self.assertEqual(riga.exception_class, "HTTP500Response")
        self.assertEqual(riga.traceback_text, "")

    def test_percorsi_ignorati_restano_ignorati(self):
        self.assertEqual(self.client.get("/monitoring/esplode/").status_code, 500)
        self.assertFalse(IssueOccurrence.objects.exists())

    @override_settings(MONITORING_ENABLED=False)
    def test_monitoraggio_spento_non_registra(self):
        self.assertEqual(self.client.get("/prova/esplode/").status_code, 500)
        self.assertFalse(IssueOccurrence.objects.exists())
