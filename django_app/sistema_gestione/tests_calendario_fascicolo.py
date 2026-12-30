"""Calendario unico 1P/2P/3P, mese senza data, ricorrenze, spostamenti e documenti. Dati sintetici."""
from __future__ import annotations

import tempfile
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import UserOnboarding

from .esterni_forms import AuditEsternoForm
from .models import AuditDocumento, AuditEsterno, CellaProgramma, Certificazione, ProgrammaAudit, RigaProgramma
from .services import calendario as C
from .tests_audit import AuditBase

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
OGGI = date(2026, 6, 15)


def _esterno(**kw):
    dati = {"tipo": "CLIENTE", "ente": "Cliente Prova", "data_inizio": date(2026, 9, 1), "en9100": True}
    dati.update(kw)
    return AuditEsterno.objects.create(**dati)


def _dati(**kw):
    dati = {"tipo": "CLIENTE", "ente": "Cliente Prova", "en9100": "on", "stato": "PIANIFICATO"}
    dati.update(kw)
    return dati


class CalendarioAnnoTests(AuditBase):
    def test_unisce_le_tre_parti(self):
        self.make_audit(data_inizio=date(2026, 10, 14))
        programma = ProgrammaAudit.objects.create(anno=2026)
        riga = RigaProgramma.objects.create(programma=programma, processo=self.processo, area="Area Prova")
        CellaProgramma.objects.create(riga=riga, mese=3)
        _esterno(data_da_definire=True)
        _esterno(tipo="SORVEGLIANZA", ente="Ente Prova", data_inizio=date(2026, 11, 3), data_fine=date(2026, 11, 4))
        mesi = {m["primo"].month: m["voci"] for m in C.calendario_anno(2026, OGGI)["mesi"]}
        self.assertEqual([(v["parte"], v["stato"]) for v in mesi[3]], [("1P", "In ritardo")])
        self.assertIn("cella=", mesi[3][0]["pianifica"])
        self.assertEqual([(v["parte"], v["stato"]) for v in mesi[9]], [("2P", "Data da definire")])
        self.assertEqual([v["parte"] for v in mesi[10]], ["1P"])
        self.assertEqual(mesi[11][0]["periodo"], "03/11/2026 – 04/11/2026")
        self.assertEqual({v["parte"] for v in C.voci_anno(2026, OGGI, "2P")}, {"2P"})

    def test_mese_senza_data_in_ritardo_solo_a_mese_finito(self):
        _esterno(data_inizio=date(2026, 6, 1), data_da_definire=True)
        self.assertEqual(C.voci_anno(2026, OGGI)[0]["stato"], "Data da definire")
        self.assertEqual(C.voci_anno(2026, date(2026, 7, 1))[0]["stato"], "In ritardo")

    def test_ricorrenza_prevista_finche_non_c_e_il_successivo(self):
        a = _esterno(data_inizio=date(2026, 1, 31), ricorrenza_mesi=6)
        previste = [v for v in C.voci_anno(2026, OGGI) if v["stato"] == "Previsto"]
        self.assertEqual([v["mese"] for v in previste], [7])
        self.assertIn(f"da_audit={a.pk}&mese=2026-07", previste[0]["pianifica"])
        dopo = C.voci_anno(2027, OGGI)
        self.assertEqual([(v["mese"], bool(v["pianifica"])) for v in dopo], [(1, False), (7, False)])
        _esterno(data_inizio=date(2026, 7, 1), data_da_definire=True, precedente=a)
        self.assertEqual([v["stato"] for v in C.voci_anno(2026, OGGI) if v["mese"] == 7], ["Data da definire"])

    def test_sorveglianza_attesa_sparisce_con_l_audit(self):
        cert = Certificazione.objects.create(norma="EN9100", ente="Ente Prova", scade_il=date(2028, 1, 1),
                                             prossima_sorveglianza=date(2026, 10, 20))
        self.assertEqual([v["stato"] for v in C.voci_anno(2026, OGGI)], ["Previsto"])
        _esterno(tipo="SORVEGLIANZA", certificazione=cert, data_inizio=date(2026, 10, 5))
        self.assertEqual([v["stato"] for v in C.voci_anno(2026, OGGI)], ["Pianificato"])


class PeriodoFormTests(TestCase):
    def test_solo_mese(self):
        form = AuditEsternoForm(_dati(mese_previsto="2026-09"))
        self.assertTrue(form.is_valid(), form.errors)
        a = form.save()
        self.assertEqual((a.data_inizio, a.data_da_definire, a.periodo), (date(2026, 9, 1), True, "settembre 2026"))
        self.assertEqual(a.data_limite, date(2026, 9, 30))
        self.assertIn("settembre 2026", str(a))

    def test_errori(self):
        self.assertIn("data_inizio", AuditEsternoForm(_dati()).errors)
        self.assertIn("mese_previsto", AuditEsternoForm(_dati(mese_previsto="2026-13")).errors)
        self.assertIn("data_inizio", AuditEsternoForm(_dati(mese_previsto="2026-09", stato="SVOLTO")).errors)

    def test_giorno_nel_mese_previsto_non_chiede_motivo(self):
        form = AuditEsternoForm(_dati(data_inizio="2026-09-10", mese_previsto="2026-09"),
                                instance=_esterno(data_da_definire=True))
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.spostamento)
        self.assertFalse(form.save().data_da_definire)

    def test_spostamento_chiede_il_motivo(self):
        a = _esterno(data_inizio=date(2026, 9, 10))
        self.assertIn("motivo_spostamento", AuditEsternoForm(_dati(data_inizio="2026-10-10"), instance=a).errors)
        a.refresh_from_db()
        form = AuditEsternoForm(_dati(data_inizio="2026-10-10", motivo_spostamento="Chiesto dal cliente"), instance=a)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.spostamento["da_data"], date(2026, 9, 10))


class VisteTests(AuditBase):
    def setUp(self):
        super().setUp()
        self.capo = get_user_model().objects.create_superuser("cal_admin", "cal@example.test", "x")
        UserOnboarding.objects.create(user=self.capo, completed=True)
        self.client.force_login(self.capo)
        cartella = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(cartella.cleanup)
        storage = AuditDocumento._meta.get_field("file").storage
        for nome in ("base_location", "location"):
            vecchio = patch.dict(storage.__dict__, {nome: cartella.name})
            vecchio.start()
            self.addCleanup(vecchio.stop)

    def _url(self, nome, *args):
        return reverse(f"sistema_gestione:{nome}", args=args)

    def test_pagine_anno_e_mese(self):
        _esterno(data_inizio=date(2040, 9, 1), data_da_definire=True)
        _esterno(ente="Cliente Due", data_inizio=date(2040, 9, 8))
        r = self.client.get(self._url("audit_calendario"), {"anno": 2040})
        self.assertContains(r, "Cliente Prova")
        self.assertContains(r, "Data da definire")
        r = self.client.get(self._url("audit_calendario"), {"anno": 2040, "mese": 9})
        self.assertContains(r, "2P · Cliente Due")
        self.assertContains(r, "Cliente Prova")
        r = self.client.get(self._url("audit_calendario"), {"anno": 2040, "mese": 9, "parte": "3P"})
        self.assertNotContains(r, "Cliente Due")

    def test_pianifica_il_successivo_e_storico_spostamenti(self):
        a = _esterno(data_inizio=date(2026, 1, 10), ricorrenza_mesi=12)
        url = self._url("esterni_audit_nuovo") + f"?da_audit={a.pk}&mese=2027-01"
        self.assertContains(self.client.get(url), 'value="2027-01"')
        self.client.post(url, _dati(mese_previsto="2027-01", ricorrenza_mesi="12"))
        nuovo = AuditEsterno.objects.get(precedente=a)
        self.client.post(self._url("esterni_audit_modifica", nuovo.pk),
                         _dati(mese_previsto="2027-03", motivo_spostamento="Chiesto dal cliente"))
        r = self.client.get(self._url("esterni_audit", nuovo.pk))
        self.assertContains(r, "gennaio 2027 → marzo 2027: Chiesto dal cliente")
        self.client.post(self._url("esterni_rilievo", nuovo.pk), {"classificazione": "OFI", "descrizione": "x"})
        nuovo.refresh_from_db()
        self.assertEqual(nuovo.stato, AuditEsterno.STATO_PIANIFICATO)

    def _prova_documenti(self, audit, base, scheda):
        carica = self._url(f"{base}_carica", audit.pk)
        for _volta in range(2):
            self.client.post(carica, {"tipo": "CHECKLIST", "file": SimpleUploadedFile("check.pdf", PDF, "application/pdf")})
        doc = audit.documenti.get()
        self.assertContains(self.client.get(self._url(scheda, audit.pk)), "check.pdf")
        r = self.client.get(self._url(base, audit.pk, doc.pk))
        self.assertEqual(b"".join(r.streaming_content), PDF)
        self.client.post(carica, {"tipo": "PIANO", "file": SimpleUploadedFile("x.exe", b"MZ", "application/pdf")})
        self.assertEqual(audit.documenti.count(), 1)
        self.client.post(self._url(f"{base}_rimuovi", audit.pk, doc.pk))
        doc.refresh_from_db()
        self.assertEqual(doc.rimosso_da, self.capo)
        self.assertEqual(self.client.get(self._url(base, audit.pk, doc.pk)).status_code, 404)

    def test_documenti_audit_esterno(self):
        a = _esterno()
        self._prova_documenti(a, "esterni_documento", "esterni_audit")
        AuditEsterno.objects.filter(pk=a.pk).update(stato="CHIUSO")
        self.client.post(self._url("esterni_documento_carica", a.pk),
                         {"tipo": "PIANO", "file": SimpleUploadedFile("p.pdf", PDF + b"2", "application/pdf")})
        self.assertEqual(a.documenti.count(), 1)

    def test_documenti_audit_interno(self):
        self._prova_documenti(self.make_audit(), "audit_documento", "audit_dettaglio")

    def test_documento_di_un_altro_audit_non_si_scarica(self):
        a, b = _esterno(), _esterno(ente="Altro")
        doc = AuditDocumento.objects.create(audit_esterno=a, tipo="PIANO", file="x.pdf", nome="x.pdf", sha256="0" * 64,
                                            dimensione=1)
        self.assertEqual(self.client.get(self._url("esterni_documento", b.pk, doc.pk)).status_code, 404)

    def test_interno_senza_ruolo_non_vede_i_documenti(self):
        from .acl_bootstrap import PERM_AUDIT_VIEW
        from .fascicolo_views import puo_gestire, puo_vedere

        audit = self.make_audit()
        richiesta = type("R", (), {"user": get_user_model().objects.create_user("cal_no", password="x")})()
        with patch("sistema_gestione.fascicolo_views._has_perm", side_effect=lambda _r, p: p == PERM_AUDIT_VIEW), \
                patch("sistema_gestione.esterni_views._has_perm", side_effect=lambda _r, p: p == PERM_AUDIT_VIEW):
            self.assertFalse(puo_vedere(richiesta, audit))
            self.assertFalse(puo_gestire(richiesta, audit))
            self.assertTrue(puo_vedere(richiesta, _esterno()))
            self.assertFalse(puo_gestire(richiesta, _esterno()))
