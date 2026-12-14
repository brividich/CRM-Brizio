"""Recruiting · categorie protette L.68/99, diario, allegati/mail, registro, import.

Solo dati sintetici.
"""
from __future__ import annotations

import io
import shutil
import struct
import tempfile
from datetime import date, datetime, timezone as dt_timezone
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .acl_bootstrap import PERM_RECR_L68
from .models_recruiting import (
    Candidato,
    ObbligoL68Anno,
    RecruitingAllegato,
    RecruitingEvento,
    _quota_art1,
    _quota_art18,
)
from .services import recruiting_l68 as l68
from .tests import _ensure_anagrafica_table, _ensure_utenti_table

User = get_user_model()

EML = (
    b"From: Ufficio Collocamento <collocamento@example.org>\r\n"
    b"To: hr@example.com\r\n"
    b"Subject: Offerta PI-000001 candidato\r\n"
    b"Date: Tue, 24 Mar 2026 10:15:00 +0100\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
    b"Testo di prova.\r\n"
)
EML_PEC = EML.replace(b"Subject: Offerta", b"X-Trasporto: posta-certificata\r\nSubject: POSTA CERTIFICATA: Nulla osta")


class QuotaObbligoTests(SimpleTestCase):
    def test_quote_art1(self):
        self.assertEqual([_quota_art1(n) for n in (10, 15, 35, 36, 50)], [0, 1, 1, 2, 2])
        self.assertEqual(_quota_art1(120), 8)   # 8,4 → 8
        self.assertEqual(_quota_art1(130), 9)   # 9,1 → 9
        self.assertEqual(_quota_art1(150), 10)  # 10,5: la frazione deve SUPERARE lo 0,50

    def test_quote_art18(self):
        self.assertEqual([_quota_art18(n) for n in (50, 51, 150, 160, 260)], [0, 1, 1, 2, 3])

    def test_scoperti_con_esonero_e_prospetto(self):
        ob = ObbligoL68Anno(anno=2026, base_computo=120, coperti_art1=5, esonero_posti=1, coperti_art18=0)
        self.assertEqual(ob.dovuti_art1, 8)
        self.assertEqual(ob.scoperti_art1, 2)
        self.assertEqual(ob.scoperti_art18, 1)
        ob.dovuti_art1_manuale = 6
        self.assertEqual(ob.scoperti_art1, 0)
        self.assertIsNone(ObbligoL68Anno(anno=2026).scoperti_art1)


class LetturaMailTests(SimpleTestCase):
    def test_eml(self):
        dati = l68.leggi_mail("prova.eml", EML)
        self.assertEqual(dati["oggetto"], "Offerta PI-000001 candidato")
        self.assertIn("collocamento@example.org", dati["mittente"])
        self.assertEqual(dati["data"].date(), date(2026, 3, 24))
        self.assertFalse(dati["pec"])

    def test_eml_pec(self):
        self.assertTrue(l68.leggi_mail("pec.eml", EML_PEC)["pec"])

    def test_file_illeggibile_non_solleva(self):
        self.assertEqual(l68.leggi_mail("rotto.msg", b"non sono un msg"), {})

    def test_msg_stringhe_e_data(self):
        """Le proprietà del .msg lette dagli stream del contenitore OLE."""
        filetime = int((datetime(2026, 3, 24, 9, 15, tzinfo=dt_timezone.utc)
                        - datetime(1601, 1, 1, tzinfo=dt_timezone.utc)).total_seconds() * 10_000_000)
        props = b"\x00" * 32 + struct.pack("<IIQ", (0x0039 << 16) | 0x0040, 6, filetime)
        streams = {
            "__substg1.0_0037001F": "Richiesta nulla osta".encode("utf-16-le"),
            "__substg1.0_0C1A001F": "Ufficio Prova".encode("utf-16-le"),
            "__substg1.0_5D01001F": "ufficio@example.org".encode("utf-16-le"),
            "__substg1.0_0E04001F": "HR".encode("utf-16-le"),
            "__properties_version1.0": props,
        }

        class Doc:
            def __init__(self, *a, **k):
                pass

            def get_named_stream(self, nome):
                return streams.get(nome)

        with mock.patch("xlrd.compdoc.CompDoc", Doc):
            dati = l68.leggi_mail("mail.msg", b"\xd0\xcf\x11\xe0")
        self.assertEqual(dati["oggetto"], "Richiesta nulla osta")
        self.assertEqual(dati["mittente"], "Ufficio Prova <ufficio@example.org>")
        self.assertEqual(dati["destinatari"], "HR")
        self.assertEqual(dati["data"], datetime(2026, 3, 24, 9, 15, tzinfo=dt_timezone.utc))


class _Base(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        self.media = tempfile.mkdtemp(prefix="rcr_l68_")
        self.addCleanup(shutil.rmtree, self.media, True)
        ctx = override_settings(ANAGRAFICA_PRIVATE_ROOT=self.media)
        ctx.enable()
        self.addCleanup(ctx.disable)
        self.admin = User.objects.create_superuser(username="adm_l68", email="adm@example.com", password="x")
        self.client.force_login(self.admin)
        self.protetto = Candidato.objects.create(
            cognome="Prova", nome="Uno", categoria_protetta=Candidato.CAT_ART1, invalidita_percentuale=46,
            limitazioni_l68="Niente pesi", data_valutazione_cv=date(2026, 3, 17),
            canale_dettaglio="Collocamento di prova",
        )
        self.normale = Candidato.objects.create(cognome="Prova", nome="Due", data_valutazione_cv=date(2026, 3, 1))

    def senza_l68(self):
        """Recruiting sì, permesso L.68/99 no."""
        patcher = mock.patch(
            "anagrafica.views_recruiting._acl_consente", side_effect=lambda request, code: code != PERM_RECR_L68,
        )
        patcher.start()
        self.addCleanup(patcher.stop)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class PermessoL68Tests(_Base):
    def test_con_permesso_vede_sezione_e_registro(self):
        r = self.client.get(reverse("anagrafica:recruiting_detail", args=[self.protetto.pk]))
        self.assertContains(r, "Categoria protetta L.68/99")
        self.assertContains(r, "Niente pesi")
        self.assertContains(r, "rcr-diario")
        r = self.client.get(reverse("anagrafica:recruiting_l68") + "?anno=2026")
        self.assertContains(r, "Collocamento di prova")
        self.assertNotContains(r, reverse("anagrafica:recruiting_detail", args=[self.normale.pk]) + '"')

    def test_senza_permesso_niente_dati_sanitari(self):
        self.senza_l68()
        r = self.client.get(reverse("anagrafica:recruiting_detail", args=[self.protetto.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, "Niente pesi")
        self.assertNotContains(r, "Categoria protetta L.68/99")
        self.assertNotContains(r, 'id="rcr-diario"')
        # La scheda non protetta conserva diario e documenti.
        r = self.client.get(reverse("anagrafica:recruiting_detail", args=[self.normale.pk]))
        self.assertContains(r, 'id="rcr-diario"')
        # Registro negato, filtro ignorato, form senza campi L.68.
        r = self.client.get(reverse("anagrafica:recruiting_l68"))
        self.assertEqual(r.status_code, 302)
        r = self.client.get(reverse("anagrafica:recruiting_list") + "?l68=1")
        self.assertEqual(r.context["totale"], 2)
        r = self.client.get(reverse("anagrafica:recruiting_edit", args=[self.normale.pk]))
        self.assertNotIn("categoria_protetta", r.context["form"].fields)

    def test_senza_permesso_non_scrive_sul_diario_protetto(self):
        self.senza_l68()
        r = self.client.post(reverse("anagrafica:recruiting_evento_aggiungi", args=[self.protetto.pk]),
                             {"testo": "x", "data": "2026-03-20"})
        self.assertEqual(r.status_code, 302)
        self.assertFalse(RecruitingEvento.objects.exists())

    def test_post_a_mano_non_scrive_campi_l68(self):
        self.senza_l68()
        self.client.post(reverse("anagrafica:recruiting_edit", args=[self.normale.pk]), {
            "cognome": "Prova", "nome": "Due", "canale_provenienza": Candidato.CANALE_ALTRO,
            "stato": Candidato.STATO_NUOVO, "categoria_protetta": Candidato.CAT_ART1,
        })
        self.normale.refresh_from_db()
        self.assertEqual(self.normale.categoria_protetta, "")

    def test_filtro_l68_in_elenco(self):
        r = self.client.get(reverse("anagrafica:recruiting_list") + "?l68=1")
        self.assertEqual(r.context["totale"], 1)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class DiarioAllegatiTests(_Base):
    def test_mail_eml_crea_allegato_e_voce(self):
        f = SimpleUploadedFile("risposta.eml", EML, content_type="message/rfc822")
        with mock.patch("core.upload_mime.sniff_upload_mime", return_value="message/rfc822"):
            r = self.client.post(reverse("anagrafica:recruiting_allegato_carica", args=[self.protetto.pk]), {"file": f})
        self.assertEqual(r.status_code, 302)
        allegato = RecruitingAllegato.objects.get()
        self.assertEqual(allegato.tipo, RecruitingAllegato.TIPO_MAIL)
        self.assertEqual(allegato.mail_oggetto, "Offerta PI-000001 candidato")
        voce = RecruitingEvento.objects.get()
        self.assertEqual(voce.allegato, allegato)
        self.assertEqual(voce.data, date(2026, 3, 24))
        r = self.client.get(reverse("anagrafica:recruiting_allegato_scarica", args=[allegato.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content), EML)

    def test_estensione_non_ammessa(self):
        f = SimpleUploadedFile("script.exe", b"MZ", content_type="application/octet-stream")
        self.client.post(reverse("anagrafica:recruiting_allegato_carica", args=[self.normale.pk]), {"file": f})
        self.assertFalse(RecruitingAllegato.objects.exists())

    def test_voce_manuale_anche_a_iter_chiuso(self):
        self.normale.stato = Candidato.STATO_IN_DATABASE
        self.normale.save()
        self.client.post(reverse("anagrafica:recruiting_evento_aggiungi", args=[self.normale.pk]),
                         {"testo": "PEC inviata", "data": "2026-04-08", "tipo": "PEC"})
        voce = RecruitingEvento.objects.get()
        self.assertEqual((voce.tipo, voce.data), ("PEC", date(2026, 4, 8)))
        self.client.post(reverse("anagrafica:recruiting_evento_elimina", args=[voce.pk]))
        self.assertFalse(RecruitingEvento.objects.exists())

    def test_quadro_obbligo_e_diario_anno(self):
        self.client.post(reverse("anagrafica:recruiting_l68_obbligo", args=[2026]),
                         {"base_computo": "120", "coperti_art1": "5"})
        ob = ObbligoL68Anno.objects.get(anno=2026)
        self.assertEqual(ob.scoperti_art1, 3)
        self.client.post(reverse("anagrafica:recruiting_l68_evento_aggiungi", args=[2026]), {"testo": "PEC PIA"})
        self.assertEqual(ob.eventi.count(), 1)
        r = self.client.get(reverse("anagrafica:recruiting_l68") + "?anno=2026")
        self.assertContains(r, "PEC PIA")
        self.assertEqual(r.context["obbligo"].scoperti_art1, 3)


@override_settings(LEGACY_AUTH_ENABLED=False, SECURE_SSL_REDIRECT=False)
class ExportRegistroTests(_Base):
    def test_export_xlsx_dell_anno(self):
        l68.aggiungi_evento(testo="Richiesto colloquio", data=date(2026, 3, 18), candidato=self.protetto)
        from anagrafica.exports_hr import _recruiting_l68_rows

        req = mock.Mock(GET={"anno": "2026"})
        righe = _recruiting_l68_rows(req, "filtered")
        self.assertEqual(len(righe), 1)
        self.assertIn("18.03.2026: Richiesto colloquio", righe[0]["feedback"])
        self.assertEqual(righe[0]["provenienza"], "Collocamento di prova")
        r = self.client.get(reverse("anagrafica:export", args=["recruiting_l68"]) + "?format=xlsx&scope=filtered&anno=2026")
        self.assertEqual(r.status_code, 200)


class ImportRegistroTests(TestCase):
    def _wb(self):
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "2026"
        ws.append(["Rif", "Valutazione ", "DATA Colloquio", "Provenienza CV", "Candidato", "Mansione",
                   "Feedback Colloquio o Valutazione CV", "Assunzione"])
        ws.append([1, "22.01.2026", "26.01.2026", "ARTI_Collocamento Mirato - Offerta PI-275457 ", "Rossi Mario",
                   "PULIZIE", "1. Richiesto colloquio", None])
        ws.append([2, "17.03.2026", "N/A", "MAW", None, "Ufficio", "Proposta inserimento", "13.04.2026"])
        ws.append([3, "18.03.2026", None, "Ordine di prova", None, "ITA", "In valutazione", "???"])
        ws2 = wb.create_sheet("2024")
        ws2.append(["Rif", "Valutazione ", "DATA Colloquio", "Provenienza CV", "Candidato", "Mansione",
                    "Feedback Colloquio o Valutazione CV", "Assunzione"])
        ws2.append([1, None, None, "Adecco", None, "Pulizie", "Ok per tempo determinato", None])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return openpyxl.load_workbook(buf, data_only=True)

    def test_dry_run_non_scrive(self):
        from anagrafica.management.commands.import_registro_l68_xlsx import importa_workbook

        esito = importa_workbook(self._wb(), dry_run=True)
        self.assertEqual(esito["creati"], 4)
        self.assertFalse(Candidato.objects.exists())

    def test_import_e_reimport(self):
        from anagrafica.management.commands.import_registro_l68_xlsx import importa_workbook

        with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 14)):
            esito = importa_workbook(self._wb())
        self.assertEqual(esito["creati"], 4)
        self.assertEqual(len(esito["dubbi"]), 1)
        uno = Candidato.objects.get(codice_riferimento="L68-2026-1")
        self.assertEqual(uno.canale_provenienza, Candidato.CANALE_COLLOCAMENTO_MIRATO)
        self.assertEqual(uno.l68_offerta_rif, "PI-275457")
        self.assertEqual(uno.cognome, "Rossi Mario")
        self.assertEqual(uno.categoria_protetta, Candidato.CAT_L68)
        self.assertEqual(uno.stato, Candidato.STATO_COLLOQUIO_1)
        due = Candidato.objects.get(codice_riferimento="L68-2026-2")
        self.assertEqual((due.stato, due.data_assunzione, due.data_primo_colloquio),
                         (Candidato.STATO_ASSUNTO, date(2026, 4, 13), None))
        self.assertIn("Data colloquio: N/A", due.eventi.get().testo)
        tre = Candidato.objects.get(codice_riferimento="L68-2026-3")
        self.assertIsNone(tre.data_assunzione)
        vecchio = Candidato.objects.get(codice_riferimento="L68-2024-1")
        self.assertEqual((vecchio.stato, vecchio.anno_registro, vecchio.canale_provenienza),
                         (Candidato.STATO_IN_DATABASE, 2024, Candidato.CANALE_AGENZIA))
        self.assertEqual(list(l68.candidati_registro(2024)), [vecchio])
        # Registro: dal più recente al più lontano, n. progressivo in ordine di arrivo.
        from .views_recruiting_l68 import righe_registro

        righe = righe_registro(2026)
        date_righe = [l68.data_registro(r["candidato"]) or date.min for r in righe]
        self.assertEqual(date_righe, sorted(date_righe, reverse=True))
        self.assertEqual([r["rif"] for r in righe], list(range(len(righe), 0, -1)))
        # Reimport: nessun doppione.
        esito = importa_workbook(self._wb())
        self.assertEqual((esito["creati"], esito["saltati"]), (0, 4))
        self.assertEqual(Candidato.objects.count(), 4)
