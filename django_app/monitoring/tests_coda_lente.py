"""Le richieste lente si registrano fuori dalla risposta (``monitoring/coda_lente.py``).

Misura di produzione dell'11/12/2026: 78 richieste lente in un'ora hanno aspettato in media 10 secondi
in più, in fila sulla stessa riga di ``monitoring_issue``, solo per scrivere la propria segnalazione.
"""
import queue
import threading
from unittest import mock

from django.http import HttpResponse
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import path
from django.utils import timezone

from monitoring import coda_lente
from monitoring.models import Issue, IssueOccurrence


def _pagina(request):
    return HttpResponse("ok")


def _pagina_in_errore(request):
    return HttpResponse("errore gestito", status=500)


def _pagina_con_query(request):
    list(Issue.objects.all()[:1])
    list(IssueOccurrence.objects.all()[:1])
    request.fasi_ms = {"fonte Asset": 4200}
    return HttpResponse("ok")


urlpatterns = [
    path("prova/lenta/", _pagina, name="prova_lenta"),
    path("prova/lenta-con-query/", _pagina_con_query, name="prova_lenta_query"),
    path("prova/errore/", _pagina_in_errore, name="prova_errore_lenta"),
]

_ORA_FINTA = [0.0]


def _orologio():
    """Ogni lettura avanza di 5 secondi: qualunque richiesta risulta lenta senza aspettare davvero."""
    _ORA_FINTA[0] += 5.0
    return _ORA_FINTA[0]


@override_settings(
    ROOT_URLCONF="monitoring.tests_coda_lente",
    MIDDLEWARE=["monitoring.middleware.IssueCaptureMiddleware"],
    MONITORING_ENABLED=True,
    MONITORING_NOTIFY_CRITICAL_BY_EMAIL=False,
    MONITORING_SLOW_REQUEST_THRESHOLD_MS=3000,
    DEBUG=False,
)
class RichiestaLentaFuoriDallaRispostaTests(TestCase):
    def setUp(self):
        coda_lente.svuota()
        self.addCleanup(coda_lente.svuota)
        orologio = mock.patch("monitoring.middleware.perf_counter", _orologio)
        orologio.start()
        self.addCleanup(orologio.stop)
        # nei test nessun filo: quello che la richiesta lascia in coda lo scrive il test con svuota()
        filo = mock.patch("monitoring.coda_lente._avvia_filo")
        self.avvia_filo = filo.start()
        self.addCleanup(filo.stop)

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_la_risposta_non_scrive_la_segnalazione(self):
        with self.assertNumQueries(0):
            risposta = Client().get("/prova/lenta/")
        self.assertEqual(risposta.status_code, 200)
        self.assertEqual(Issue.objects.count(), 0)
        self.assertEqual(coda_lente.in_attesa(), 1)
        self.avvia_filo.assert_called_once()

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_la_coda_scrive_segnalazione_e_ora_della_richiesta(self):
        prima = timezone.now()
        Client().get("/prova/lenta/")
        dopo = timezone.now()
        self.assertEqual(coda_lente.svuota(), 1)
        issue = Issue.objects.get()
        self.assertEqual(issue.category, Issue.Category.PERFORMANCE)
        riga = IssueOccurrence.objects.get()
        self.assertEqual(riga.exception_class, "SlowRequest")
        self.assertEqual(riga.route_name, "prova_lenta")
        self.assertIn("5000 ms", riga.message)
        self.assertTrue(prima <= riga.occurred_at <= dopo)      # l'ora della richiesta, non della scrittura

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_la_richiesta_lenta_dice_quanto_tempo_nel_database_e_in_quali_fasi(self):
        # 14/12: senza questo una ricerca da 9 s non diceva se il tempo era del database o del resto.
        Client().get("/prova/lenta-con-query/")
        self.assertEqual(coda_lente.svuota(), 1)
        extra = IssueOccurrence.objects.get().extra_json
        self.assertEqual(extra["sql"]["query"], 2)
        self.assertEqual(extra["sql"]["ms"], 10000)             # orologio finto: 5 s a query
        self.assertEqual(extra["sql"]["piu_lenta_ms"], 5000)
        self.assertEqual(extra["sql"]["piu_lenta_tabella"], "monitoring_issue")   # solo il nome della tabella
        self.assertEqual(extra["fasi_ms"], {"fonte Asset": 4200})

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_senza_query_il_riepilogo_resta_a_zero(self):
        Client().get("/prova/lenta/")
        coda_lente.svuota()
        self.assertEqual(IssueOccurrence.objects.get().extra_json["sql"],
                         {"query": 0, "ms": 0, "piu_lenta_ms": 0, "piu_lenta_tabella": ""})

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_piu_richieste_lente_una_segnalazione_tante_righe(self):
        for _ in range(4):
            Client().get("/prova/lenta/")
        self.assertEqual(coda_lente.in_attesa(), 4)
        self.assertEqual(coda_lente.svuota(), 4)
        self.assertEqual(Issue.objects.count(), 1)
        self.assertEqual(IssueOccurrence.objects.count(), 4)
        self.assertEqual(Issue.objects.get().occurrences_count, 4)

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_coda_piena_scarta_senza_rompere_la_pagina(self):
        with mock.patch("monitoring.coda_lente._coda", queue.Queue(maxsize=1)):
            self.assertEqual(Client().get("/prova/lenta/").status_code, 200)
            with self.assertLogs("monitoring.coda_lente", level="WARNING"):
                self.assertEqual(Client().get("/prova/lenta/").status_code, 200)
            self.assertEqual(coda_lente.in_attesa(), 1)
            self.assertEqual(coda_lente.svuota(), 1)
        self.assertEqual(IssueOccurrence.objects.count(), 1)

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_una_scrittura_fallita_non_ferma_le_altre(self):
        Client().get("/prova/lenta/")
        Client().get("/prova/lenta/")
        vero = coda_lente._scrivi
        esiti = iter([RuntimeError("database fermo"), None])

        def _prima_fallisce(valori):
            esito = next(esiti)
            if esito is not None:
                raise esito
            return vero(valori)

        with mock.patch("monitoring.coda_lente._scrivi", _prima_fallisce), self.assertLogs("monitoring.coda_lente", level="ERROR"):
            self.assertEqual(coda_lente.svuota(), 2)
        self.assertEqual(IssueOccurrence.objects.count(), 1)

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_un_errore_resta_registrato_subito(self):
        Client().get("/prova/errore/")
        self.assertEqual(IssueOccurrence.objects.filter(exception_class="HTTP500Response").count(), 1)
        self.assertEqual(coda_lente.in_attesa(), 0)             # un errore non è una «richiesta lenta»

    def test_con_la_coda_spenta_si_scrive_subito(self):
        Client().get("/prova/lenta/")
        self.assertEqual(coda_lente.in_attesa(), 0)
        self.assertEqual(IssueOccurrence.objects.filter(exception_class="SlowRequest").count(), 1)
        self.avvia_filo.assert_not_called()


class FiloDellaCodaTests(SimpleTestCase):
    """Il filo vero, senza database: prende dalla coda e scrive."""

    @override_settings(MONITORING_SLOW_REQUEST_IN_BACKGROUND=True)
    def test_il_filo_scrive_quello_che_trova_in_coda(self):
        scritto, visti = threading.Event(), []

        def _scrivi(valori):
            visti.append(valori)
            scritto.set()

        # coda e filo propri del test: il filo resta poi fermo su questa coda e non tocca quella vera
        with mock.patch("monitoring.coda_lente._coda", queue.Queue(maxsize=5)), \
                mock.patch("monitoring.coda_lente._filo", None), \
                mock.patch("monitoring.coda_lente.close_old_connections"), \
                mock.patch("monitoring.coda_lente._scrivi", _scrivi):
            self.assertTrue(coda_lente.registra({"message": "Richiesta lenta: 4000 ms."}))
            self.assertTrue(scritto.wait(5), "il filo non ha scritto entro 5 secondi")
            self.assertEqual(coda_lente._filo.name, "monitoring-richieste-lente")
            self.assertTrue(coda_lente._filo.daemon)
        self.assertEqual(visti, [{"message": "Richiesta lenta: 4000 ms."}])
