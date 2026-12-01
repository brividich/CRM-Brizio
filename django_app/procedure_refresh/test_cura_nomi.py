"""CN-SGI: cura dei nomi della cartella (titolo che segue il file, codici corti, famiglie,
correzione a mano, «Non più nella cartella», «Nomi da sistemare», avviso per mail)."""

import json
from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from procedure_refresh.management.commands import import_sgi_da_share as imp
from procedure_refresh.models import ProcedureAssignment, ProcedureDocument, ProcedureRevision

User = get_user_model()
GIORNO = date(2025, 5, 12)


def _doc(code, title, file_name, rev="1", **kw):
    kw.setdefault("requires_acknowledgement", False)
    d = ProcedureDocument.objects.create(code=code, title=title, document_type=kw.pop("tipo", "ALTRO"), **kw)
    ProcedureRevision.objects.create(document=d, revision_code=rev, revision_date=GIORNO, effective_date=GIORNO,
                                     source_type="fileserver", source_path=f"Z:/sgi/{file_name}",
                                     file_name=file_name, is_current=True)
    return d


def _info(file_name):
    info = imp.parse_sgi_filename(file_name) or imp._fallback_parse(file_name)
    info.update(path=f"Z:/sgi/{file_name}", file_name=file_name, category="", sezione="")
    return info


class ParserFamiglieECodiciTests(TestCase):
    def test_famiglie_riconosciute_dal_nome(self):
        casi = {
            "PdQ CN_01.23 Rev.0_Approvato.pdf": "PDQ",
            "Quality Plan_PdQ CN_01.21_Rev.4.pdf": "PDQ",
            "2024_DVR Prova rev00.pdf": "DVR",
            "Allegato 4_DVR_Informativa lavoro agile.pdf": "DVR",
            "2024_PEI PROVA rev00.pdf": "DVR",
            "MOE Civile C750-03 15-00.pdf": "MOE",
            "MO-ID-009.24 REV.04.pdf": "MOID",
            "Pieghevole generico.pdf": "ALTRO",
        }
        for nome, tipo in casi.items():
            self.assertEqual(_info(nome)["document_type"], tipo, nome)
        # i codici SGI restano del loro tipo anche se il titolo cita un DVR
        self.assertEqual(_info("MT CN 45 Rev.2 Gestione DVR.pdf")["document_type"], "MT")
        self.assertEqual(_info("MOD.010 - DVR riepilogo Rev.1.pdf")["document_type"], "ALTRO")

    def test_codice_variante_corto(self):
        self.assertEqual(imp.codice_variante("MOD.007", "D - Scheda Utensili TNC", "A - Scheda Utensili"), "MOD.007-D")
        self.assertEqual(imp.codice_variante("MOD.088", "CIS - B - Certificato NC", "CIS - A - Certificato"), "MOD.088-B")
        self.assertEqual(imp.codice_variante("MOD.185", "ENG - NDA Non-disclosure", "ARC Accordo"), "MOD.185-ENG")
        self.assertEqual(imp.codice_variante("IDOR CN 02", "ISMS_Manuale ISMS", "Manuale di gestione"), "IDOR CN 02-ISMS")
        # senza parole nuove brevi: lettera
        self.assertEqual(imp.codice_variante("MOD.050", "Scheda", "Scheda"), "MOD.050-B")

    def test_dedup_usa_il_codice_corto(self):
        candidati, _ = imp.dedup_candidates([
            {**_info("MOD.007 - A - Scheda Utensili Rev.3.pdf")},
            {**_info("MOD.007 - D - Scheda Utensili TNC Rev.2.pdf")},
        ])
        self.assertEqual(sorted(c["code"] for c in candidati), ["MOD.007", "MOD.007-D"])


class SyncCuraNomiTests(TestCase):
    def test_titolo_e_tipo_seguono_il_nome_del_file(self):
        d = _doc("MOD.016", "RID - Richiesta di Deroga", "MOD.016 - RID - Richiesta di Deroga e Concessione Rev.2.pdf", rev="2")
        imp.upsert_candidate(_info("MOD.016 - RID - Richiesta di Deroga e Concessione Rev.2.pdf"))
        d.refresh_from_db()
        self.assertEqual(d.title, "RID - Richiesta di Deroga e Concessione")

    def test_titolo_scelto_a_mano_non_cambia_e_niente_revisione_nuova(self):
        d = _doc("MT CN 125_10", "Prevenzione abusi (titolo mio)", "MT CN 125_10 Gestione Prevenzione Abusi.pdf",
                 rev="3", nome_bloccato=True, tipo="MT")
        imp.upsert_candidate(_info("MT CN 125_10 Gestione Prevenzione Abusi.pdf"))
        d.refresh_from_db()
        self.assertEqual(d.title, "Prevenzione abusi (titolo mio)")
        self.assertEqual(list(d.revisions.values_list("revision_code", flat=True)), ["3"])

    def test_documento_in_presa_visione_non_cambia_titolo(self):
        d = _doc("MOD.163", "MCS Tabella", "MOD.163 MCS - Tabella Manutenzione Rev.1.pdf", requires_acknowledgement=True)
        imp.upsert_candidate(_info("MOD.163 MCS - Tabella Manutenzione Rev.1.pdf"))
        d.refresh_from_db()
        self.assertEqual(d.title, "MCS Tabella")

    def test_stesso_file_con_codice_nuovo_rinomina_invece_di_duplicare(self):
        d = _doc("MOD.007 D - Scheda Utensili TNC", "D - Scheda Utensili TNC", "MOD.007 - D - Scheda Utensili TNC Rev.2.pdf", rev="2")
        info = _info("MOD.007 - D - Scheda Utensili TNC Rev.2.pdf")
        info["code"] = "MOD.007-D"
        imp.upsert_candidate(info)
        d.refresh_from_db()
        self.assertEqual(d.code, "MOD.007-D")
        self.assertEqual(ProcedureDocument.objects.count(), 1)

    def test_allinea_documenti_alla_cartella(self):
        _doc("MOD.007", "A - Scheda Utensili", "MOD.007 - A - Scheda Utensili Rev.3.pdf", rev="3")
        var = _doc("MOD.007 D - Scheda Utensili TNC", "D - Scheda Utensili TNC", "MOD.007 - D - Scheda Utensili TNC Rev.2.pdf", rev="2")
        pdq = _doc("PdQ CN_01.23", "PdQ CN_01.23", "PdQ CN_01.23 Rev.0_Approvato.pdf", rev="0")
        mano = _doc("PdQ CN_01.30", "Piano a mano", "PdQ CN_01.30 Rev.1.pdf", nome_bloccato=True)
        righe = imp.allinea_documenti_alla_cartella(ProcedureDocument, ProcedureRevision, ProcedureAssignment)
        var.refresh_from_db(); pdq.refresh_from_db(); mano.refresh_from_db()
        self.assertEqual(var.code, "MOD.007-D")
        self.assertEqual(pdq.document_type, "PDQ")
        self.assertEqual((mano.title, mano.document_type), ("Piano a mano", "ALTRO"))
        self.assertTrue(righe)
        self.assertEqual(imp.allinea_documenti_alla_cartella(ProcedureDocument, ProcedureRevision, ProcedureAssignment), [])


class AvvisoNomiTests(TestCase):
    def test_nome_da_sistemare(self):
        from procedure_refresh.tasks import nome_da_sistemare

        self.assertIn("revisione", nome_da_sistemare(_info("MT CN 125_10 Gestione Prevenzione Abusi.pdf")))
        self.assertIn("codice", nome_da_sistemare(_info("Pieghevole generico Rev.1.pdf")))
        self.assertEqual(nome_da_sistemare(_info("PdQ CN_01.23 Rev.0.pdf")), "")
        self.assertEqual(nome_da_sistemare(_info("MT CN 06 Rev.21_Risorse Umane.pdf")), "")

    def test_mail_una_volta_sola_per_file(self):
        from core.models import SiteConfig
        from procedure_refresh.tasks import avvisa_nomi_da_sistemare

        SiteConfig.set("pr_reminder_digest_destinatari", "qualita@example.test", "")
        infos = [_info("Pieghevole generico Rev.1.pdf")]
        with mock.patch("core.email_utils.send_hub_mail") as m:
            self.assertEqual(avvisa_nomi_da_sistemare(infos), 1)
            self.assertEqual(avvisa_nomi_da_sistemare(infos), 0)
        m.assert_called_once()
        self.assertIn("Pieghevole generico Rev.1.pdf", m.call_args[0][1])

    def test_senza_destinatari_nessuna_mail(self):
        from procedure_refresh.tasks import avvisa_nomi_da_sistemare

        with mock.patch("core.email_utils.send_hub_mail") as m:
            self.assertEqual(avvisa_nomi_da_sistemare([_info("Pieghevole Rev.1.pdf")]), 0)
        m.assert_not_called()


class DaRivedereCuraTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="cnsgi-gest", password="pw", is_superuser=True)
        self.client.force_login(self.manager)

    def test_fuori_cartella_e_archivia(self):
        from core.models import SiteConfig
        from procedure_refresh.tasks import MANCANTI_KEY

        d = _doc("MT CN 99", "Documento tolto", "MT CN 99 Rev.1 Documento tolto.pdf", tipo="MT")
        SiteConfig.set(MANCANTI_KEY, json.dumps([{"code": "MT CN 99", "path": "Z:/sgi/MT CN 99 Rev.1.pdf"}]), "")
        r = self.client.get(reverse("procedure_refresh:libreria_da_rivedere"))
        self.assertContains(r, "Non più nella cartella")
        self.assertContains(r, "Documento tolto")
        r = self.client.post(reverse("procedure_refresh:libreria_archivia", args=[d.pk]))
        self.assertEqual(r.status_code, 302)
        d.refresh_from_db()
        self.assertFalse(d.is_active)

    def test_nomi_da_sistemare_con_nome_suggerito(self):
        _doc("MT CN 125_10", "Gestione Prevenzione Abusi", "MT CN 125_10 Gestione Prevenzione Abusi.pdf", rev="", tipo="MT")
        r = self.client.get(reverse("procedure_refresh:libreria_da_rivedere"))
        self.assertContains(r, "Nomi da sistemare")
        self.assertContains(r, "MT CN 125_10 Rev.N Gestione Prevenzione Abusi.pdf")

    def test_correggi_a_mano_blocca_il_nome(self):
        d = _doc("PdQ CN_01.23", "PdQ CN_01.23", "PdQ CN_01.23 Rev.0.pdf", rev="0")
        r = self.client.post(reverse("procedure_refresh:document_edit", args=[d.pk]), {
            "code": "PdQ CN_01.23", "title": "Piano della qualità commessa prova", "document_type": "PDQ",
            "is_active": "1",
        })
        self.assertEqual(r.status_code, 302)
        d.refresh_from_db()
        self.assertEqual(d.code, "PdQ CN_01.23")  # il codice della cartella non diventa maiuscolo
        self.assertTrue(d.nome_bloccato)
        self.assertEqual(d.title, "Piano della qualità commessa prova")
