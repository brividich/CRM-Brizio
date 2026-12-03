"""File degli amministratori e salute della lettura di file, stampe e USB. Solo dati sintetici."""
from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from . import file_ads, promemoria
from .models import EventoRegistro, FonteLog, Impostazioni
from .tests_interfaccia import _utente
from django.test import TestCase


class _Base(TestCase):
    def setUp(self):
        self.admin = _utente("admin.file", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        imp = Impostazioni.corrente()
        imp.controlli_lavoratori_ok = True
        imp.save()
        self.fonte = FonteLog.objects.create(nome="FS-PROVA", tipo=FonteLog.TIPO_WINDOWS, ruolo="server", host="FS-PROVA",
                                             audit_file=FonteLog.FILE_MODIFICHE, stato=FonteLog.STATO_OK,
                                             ultima_lettura_il=timezone.now())
        ora = timezone.now()

        def ev(categoria, account, oggetto, privilegiato, minuti=5):
            return EventoRegistro.objects.create(quando=ora - timedelta(minutes=minuti), categoria=categoria,
                                                 account=account, oggetto=oggetto, privilegiato=privilegiato,
                                                 host="FS-PROVA", fonte_id=self.fonte.pk, fonte_nome="FS-PROVA",
                                                 descrizione=f"{categoria} {oggetto}", flusso="riservati")
        ev("file_eliminato", r"SINT\adm.sint", r"D:\Dati\Sintetica\bilancio-prova.xlsx", True)
        ev("file_modificato", r"SINT\adm.sint", r"D:\Dati\Sintetica\nota.docx", True, minuti=8)
        ev("file_letto", r"SINT\utente.sint", r"D:\Dati\Sintetica\personale-prova.pdf", False)


class PaginaTests(_Base):
    def test_solo_righe_degli_amministratori_e_consultazione_registrata(self):
        with mock.patch("registro_log.consultazioni.registra") as registra:
            r = self.client.get(reverse("security:registro_log_file_ads"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "bilancio-prova.xlsx")
        self.assertNotContains(r, "personale-prova.pdf")  # persona non amministratore: solo nelle indagini
        self.assertEqual(registra.call_args[0][1], "registro_log_file_ads")
        riquadri = {k["codice"]: k["n"] for k in r.context["riquadri"]}
        self.assertEqual((riquadri["file_eliminato"], riquadri["file_modificato"], riquadri["file_letto"]), (1, 1, 0))

    def test_filtro_operazione_ed_export(self):
        r = self.client.get(reverse("security:registro_log_file_ads"), {"operazione": "file_modificato"})
        self.assertContains(r, "nota.docx")
        self.assertNotContains(r, "bilancio-prova.xlsx")
        with mock.patch("registro_log.consultazioni.registra") as registra:
            r = self.client.get(reverse("security:registro_log_file_ads"), {"export": "csv"})
        testo = r.content.decode("utf-8-sig")
        self.assertIn("bilancio-prova.xlsx", testo)
        self.assertNotIn("personale-prova.pdf", testo)
        self.assertEqual(registra.call_args[0][1], "registro_log_file_ads_export")

    def test_senza_permesso_di_consultazione_403(self):
        with mock.patch("registro_log.permessi.puo_consultare", return_value=False):
            r = self.client.get(reverse("security:registro_log_file_ads"))
        self.assertEqual(r.status_code, 403)


class SaluteTests(_Base):
    def test_fonte_che_porta_righe_funziona(self):
        (riga,) = file_ads.salute()
        self.assertEqual((riga["stato"], riga["n24"], riga["n7"]), ("ok", 3, 3))
        self.assertEqual(file_ads.da_sistemare(), [])

    def test_fonte_muta_diventa_promemoria(self):
        EventoRegistro.objects.update(quando=timezone.now() - timedelta(hours=file_ads.ORE_SILENZIO + 5))
        (riga,) = file_ads.salute()
        self.assertEqual(riga["stato"], "muta")
        semaforo = {"controlli": []}
        voci = promemoria.calcola(semaforo=semaforo)["voci"]
        self.assertEqual([v["codice"] for v in voci], [f"riservati_{self.fonte.pk}"])
        self.assertIn("FS-PROVA", voci[0]["titolo"])
        # La pagina lo dice e non mostra nomi nella tabella di salute.
        r = self.client.get(reverse("security:registro_log_file_ads"))
        self.assertContains(r, "Ferma")

    def test_fonte_senza_file_stampe_usb_non_compare(self):
        FonteLog.objects.update(audit_file="")
        self.assertEqual(file_ads.salute(), [])

    def test_indagini_mostrano_la_salute(self):
        r = self.client.get(reverse("security:registro_log_indagini"))
        self.assertContains(r, "La raccolta funziona?")
        self.assertContains(r, "FS-PROVA")
