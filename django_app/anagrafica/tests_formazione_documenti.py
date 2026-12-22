"""Documenti dell'edizione e delle giornate: vista unica, azioni, documenti attesi, scansioni, ZIP, configurazione."""
from __future__ import annotations

import io
import zipfile
from datetime import time, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AuditLog, RoutePermissionBinding
from .models_formazione import (
    TrainingAttachment as Doc, TrainingAttachmentTipo as Tipo, TrainingLesson, TrainingScanIntakeConfig, TrainingScanLog,
)
from .services import formazione_allegati as fa
from .services.formazione_preparazione import togli_giornate
from .tests_formazione_aula import _Base

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
REG = "REGISTRO_FIRMATO"


def _pdf(nome="registro.pdf", contenuto=PDF):
    return SimpleUploadedFile(nome, contenuto, content_type="application/pdf")


class DocumentiTests(_Base):
    def setUp(self):
        super().setUp()
        domani = timezone.localdate() + timedelta(days=1)
        type(self.s).objects.filter(pk=self.s.pk).update(data_fine=domani)
        self.s.refresh_from_db()
        self.lz2 = TrainingLesson.objects.create(sessione=self.s, numero=2, data=domani, ora_inizio=time(9),
                                                 ora_fine=time(11), argomento="Giornata 2")

    def _doc(self, nome="a.pdf", lezione=None, tipo="MATERIALE", **k):
        d = Doc(sessione=self.s, lezione=lezione, tipo=tipo, nome_originale=nome, dimensione_bytes=len(PDF),
                tipo_mime="application/pdf", **k)
        d.file.save(nome, _pdf(nome), save=True)
        return d

    def _json(self, nome, dati, args=None):
        return self.client.post(reverse(f"anagrafica:{nome}", args=args or [self.s.pk]), dati, HTTP_ACCEPT="application/json")

    def _azione(self, azione, ids, **dati):
        return self._json("formazione_allegati_azione", {"azione": azione, "ids": ids, **dati})

    def _gruppo(self, chiave, **k):
        return next(g for g in fa.riquadro(self.s, gestore=True, **k)["gruppi"] if g["chiave"] == str(chiave))

    # ── vista ──
    def test_l_edizione_vede_tutto_la_giornata_il_suo(self):
        self._doc("programma.pdf")
        self._doc("firme1.pdf", self.lz, REG)
        self._doc("slide2.pdf", self.lz2)
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]))
        for nome in ("programma.pdf", "firme1.pdf", "slide2.pdf"):
            self.assertContains(r, nome)
        self.assertContains(r, "Registro firme firmato: 1 di 1 giornate")
        r = self.client.get(reverse("anagrafica:formazione_lezione_presenze", args=[self.s.pk, self.lz.pk]))
        self.assertContains(r, "firme1.pdf")
        self.assertContains(r, "Valgono anche per questa giornata")
        self.assertNotContains(r, "slide2.pdf")

    def test_manca_solo_per_le_giornate_svolte_e_un_registro_unico_le_copre(self):
        self.assertEqual([t.codice for t in self._gruppo(self.lz.pk)["mancano"]], [REG])
        self.assertEqual(self._gruppo(self.lz2.pk)["mancano"], [])
        self._doc("unico.pdf", None, REG)
        self.assertEqual(self._gruppo(self.lz.pk)["mancano"], [])

    def test_un_materiale_non_passa_per_registro(self):
        self._doc("slide.pdf", self.lz)
        r = self.client.get(reverse("anagrafica:formazione_sessione_detail", args=[self.s.pk]))
        self.assertNotContains(r, "✅ Registro firmato")
        self.assertContains(r, "Manca: Registro firme firmato")

    # ── azioni ──
    def test_carica_piu_file_e_un_rifiuto_non_ferma_gli_altri(self):
        r = self._json("formazione_allegato_upload", {
            "file": [_pdf("uno.pdf"), _pdf("due.pdf"), SimpleUploadedFile("x.exe", b"MZ")],
            "tipo": REG, "lezione_id": self.lz.pk, "vista": ""})
        j = r.json()
        self.assertEqual((r.status_code, j["testo"], len(j["errori"])), (200, "2 documenti caricati come «Registro firme firmato».", 1))
        self.assertEqual(set(Doc.objects.values_list("nome_originale", "lezione_id", "tipo")),
                         {("uno.pdf", self.lz.pk, REG), ("due.pdf", self.lz.pk, REG)})
        self.assertIn("due.pdf", j["html"])
        self.assertEqual(AuditLog.objects.filter(azione="FORMAZIONE_ALLEGATO_UPLOAD").count(), 2)

    def test_sposta_cambia_tipo_ed_elimina_in_blocco(self):
        a, b = self._doc("a.pdf"), self._doc("b.pdf")
        self.assertEqual(self._azione("modifica", [a.pk, b.pk], posto="1", giornate=[self.lz2.pk]).status_code, 200)
        self.assertEqual(set(Doc.objects.values_list("lezione_id", "tipo")), {(self.lz2.pk, "MATERIALE")})
        self._azione("modifica", [a.pk], tipo="PROGRAMMA", posto="1", descrizione="Rev. 2")
        a.refresh_from_db()
        self.assertEqual((a.lezione_id, a.tipo, a.descrizione), (None, "PROGRAMMA", "Rev. 2"))
        self.assertEqual(AuditLog.objects.filter(azione="allegato_modificato").count(), 3)
        self._azione("elimina", [a.pk, b.pk])
        self.assertFalse(Doc.objects.exists())
        self.assertEqual(AuditLog.objects.filter(azione="allegato_eliminato").count(), 2)

    def test_rifiuti(self):
        a = self._doc()
        self.assertEqual(self._azione("modifica", [a.pk], tipo="INVENTATO").status_code, 409)
        self.assertEqual(self._azione("modifica", [a.pk], posto="1", giornate=["999999"]).status_code, 409)
        self.assertEqual(self._azione("elimina", []).status_code, 400)
        self.client.force_login(get_user_model().objects.create_user("senza", password="x"))
        with mock.patch("anagrafica.views._helpers._can_edit_formazione", return_value=False):
            self.assertIn(self._azione("elimina", [a.pk]).status_code, (302, 403))
        self.assertTrue(Doc.objects.filter(pk=a.pk).exists())

    def test_edizione_chiusa_si_aggiunge_ma_non_si_toglie_approvata_niente(self):
        a = self._doc()
        type(self.s).objects.filter(pk=self.s.pk).update(stato="COMPLETATA")
        dati = {"file": _pdf("tardi.pdf"), "tipo": REG, "lezione_id": self.lz.pk}
        self.assertEqual(self._json("formazione_allegato_upload", dati).status_code, 200)
        self.assertEqual(self._azione("elimina", [a.pk]).status_code, 409)
        self.assertEqual(self._azione("modifica", [a.pk], tipo="ALTRO").status_code, 409)
        type(self.s).objects.filter(pk=self.s.pk).update(approvata_il=timezone.now())
        self.assertEqual(self._json("formazione_allegato_upload", {**dati, "file": _pdf("dopo.pdf")}).status_code, 400)
        self.assertEqual(Doc.objects.count(), 2)

    def test_materiale_del_corso_portato_una_volta_sola(self):
        m = Doc(corso=self.corso, tipo="MATERIALE", nome_originale="dispensa.pdf")
        m.file.save("dispensa.pdf", _pdf("dispensa.pdf"), save=True)
        self.assertEqual([a.pk for a in fa.riquadro(self.s, gestore=True)["dal_corso"]], [m.pk])
        self._azione("porta", [m.pk])
        self._azione("porta", [m.pk])
        self.assertEqual(self.s.allegati.filter(copiato_da=m).count(), 1)
        self.assertEqual(fa.riquadro(self.s, gestore=True)["dal_corso"], [])

    def test_giornata_tolta_i_documenti_restano(self):
        self._doc("firme1.pdf", self.lz, REG)
        self._doc("slide.pdf", self.lz)
        togli_giornate(self.s, [self.lz.pk])
        firme = Doc.objects.get(nome_originale="firme1.pdf")
        self.assertEqual((firme.lezione_id, firme.tipo), (None, "ALTRO"))  # non vale per le altre giornate
        self.assertIn("Registro firme firmato · giornata 1", firme.descrizione)
        self.assertEqual(Doc.objects.get(nome_originale="slide.pdf").tipo, "MATERIALE")

    # ── più giornate e carta ──
    def test_registro_di_alcune_giornate_copre_solo_quelle(self):
        lz3 = TrainingLesson.objects.create(sessione=self.s, numero=3, data=self.lz.data, ora_inizio=time(14), ora_fine=time(15))
        lz4 = TrainingLesson.objects.create(sessione=self.s, numero=4, data=self.lz.data, ora_inizio=time(16), ora_fine=time(17))
        r = self._json("formazione_allegato_upload", {"file": _pdf(), "tipo": REG, "giornate": [self.lz.pk, lz3.pk]})
        self.assertEqual(r.status_code, 200)
        d = Doc.objects.get()
        self.assertEqual((d.lezione_id, set(d.giornate.values_list("pk", flat=True))), (None, {self.lz.pk, lz3.pk}))
        self.assertEqual([bool(self._gruppo(x.pk)["mancano"]) for x in (self.lz, lz3, lz4)], [False, False, True])
        pagina = lambda x: self.client.get(reverse("anagrafica:formazione_lezione_presenze", args=[self.s.pk, x.pk]))  # noqa: E731
        self.assertContains(pagina(lz3), "registro.pdf")
        self.assertNotContains(pagina(lz4), "registro.pdf")
        self._azione("modifica", [d.pk], posto="1", giornate=[lz4.pk])  # una sola = la sua giornata
        d.refresh_from_db()
        self.assertEqual((d.lezione_id, d.giornate.count()), (lz4.pk, 0))

    def test_tolte_le_giornate_condivise_non_copre_le_altre(self):
        lz3 = TrainingLesson.objects.create(sessione=self.s, numero=3, data=self.lz.data, ora_inizio=time(14), ora_fine=time(15))
        d = self._doc("due.pdf", None, REG)
        d.giornate.set([self.lz2, lz3])
        togli_giornate(self.s, [self.lz2.pk])
        d.refresh_from_db()
        self.assertEqual((d.tipo, d.giornate.count()), (REG, 1))
        togli_giornate(self.s, [lz3.pk])
        d.refresh_from_db()
        self.assertEqual((d.tipo, d.lezione_id), ("ALTRO", None))
        self.assertTrue(self._gruppo(self.lz.pk)["mancano"])

    def test_registro_su_carta_senza_file(self):
        self.assertEqual(self._azione("carta", [], tipo=REG, giornate=[self.lz.pk], descrizione=" ").status_code, 409)
        r = self._azione("carta", [], tipo=REG, giornate=[self.lz.pk], descrizione="Faldone 3")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Faldone 3", r.json()["html"])
        d = Doc.objects.get()
        self.assertTrue(d.su_carta)
        self.assertEqual(self._gruppo(self.lz.pk)["mancano"], [])
        self.assertEqual(self._azione("modifica", [d.pk], descrizione="").status_code, 409)
        self.assertEqual(self.client.get(reverse("anagrafica:formazione_allegato_download", args=[d.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("anagrafica:formazione_allegati_zip", args=[self.s.pk])).status_code, 302)
        self.assertEqual(AuditLog.objects.filter(azione="documento_su_carta").count(), 1)
        from .services.attestato_pdf import build_fascicolo_sessione_pdf_bytes as fascicolo
        self.assertTrue(fascicolo(self.s).startswith(b"%PDF"))
        self._azione("elimina", [d.pk])
        self.assertFalse(Doc.objects.exists())

    # ── scansioni ──
    def test_la_scansione_letta_diventa_il_registro(self):
        self.assertIsNotNone(fa.registro_automatico(self.lz, PDF, "scan.pdf", self.admin))
        self.assertIsNone(fa.registro_automatico(self.lz, PDF, "scan.pdf", self.admin))
        self.assertEqual(self._gruppo(self.lz.pk)["mancano"], [])
        TrainingScanIntakeConfig.objects.update_or_create(pk=1, defaults={"allega_registro": False})
        self.assertIsNone(fa.registro_automatico(self.lz, PDF + b"x", "scan2.pdf", self.admin))

    def test_scansione_gia_archiviata_si_usa_con_un_clic(self):
        from .services.archivio_scansioni import archivia_scansione
        percorso, n = archivia_scansione(PDF, "vecchia.pdf")
        log = TrainingScanLog.objects.create(lezione=self.lz, nome_file="vecchia.pdf", percorso=percorso, dimensione=n)
        self.assertEqual([s.pk for s in self._gruppo(self.lz.pk)["scansioni"]], [log.pk])
        r = self._azione("scansione", [log.pk])
        self.assertEqual(r.status_code, 200, r.content[:200])
        self.assertEqual(Doc.objects.get().tipo, REG)
        self.assertEqual(self._gruppo(self.lz.pk)["scansioni"], [])
        self.assertEqual(self._azione("scansione", [log.pk]).status_code, 409)

    # ── scarico ──
    def test_zip_una_cartella_per_giornata(self):
        self._doc("a.pdf")
        self._doc("a.pdf")
        self._doc("firme.pdf", self.lz, REG)
        url = reverse("anagrafica:formazione_allegati_zip", args=[self.s.pk])
        nomi = zipfile.ZipFile(io.BytesIO(self.client.get(url).content)).namelist()
        self.assertEqual(sorted(nomi), ["Edizione/a (2).pdf", "Edizione/a.pdf", f"Giornata 1 {self.lz.data:%Y-%m-%d}/firme.pdf"])
        nomi = zipfile.ZipFile(io.BytesIO(self.client.get(url, {"lezione": self.lz.pk}).content)).namelist()
        self.assertEqual(len(nomi), 1)

    def test_anteprima_solo_tipi_sicuri(self):
        url = lambda d: reverse("anagrafica:formazione_allegato_download", args=[d.pk])  # noqa: E731
        a, w = self._doc("a.pdf"), self._doc("a.docx")
        self.assertTrue(self.client.get(url(a) + "?vista=1")["Content-Disposition"].startswith("inline"))
        self.assertTrue(self.client.get(url(a))["Content-Disposition"].startswith("attachment"))
        self.assertTrue(self.client.get(url(w) + "?vista=1")["Content-Disposition"].startswith("attachment"))

    # ── configurazione ──
    def _config(self, **altri):
        dati = {"allega_registro": "1"}
        for t in Tipo.objects.all():
            dati.update({f"nome_{t.pk}": t.nome, f"richiesto_{t.pk}": t.richiesto, f"ordine_{t.pk}": t.ordine, f"attivo_{t.pk}": "1"})
        return self.client.post(reverse("anagrafica:formazione_allegati_impostazioni"), {**dati, **altri})

    def test_tipo_nuovo_richiesto_per_l_edizione(self):
        self.assertContains(self.client.get(reverse("anagrafica:formazione_allegati_impostazioni")), "Uno per ogni giornata")
        self._config(nome_nuovo="Test di verifica", richiesto_nuovo="EDIZIONE")
        t = Tipo.objects.get(nome="Test di verifica")
        self.assertEqual(self._gruppo("edizione")["mancano"], [])  # l'edizione non è finita
        type(self.s).objects.filter(pk=self.s.pk).update(stato="COMPLETATA")
        self.s.refresh_from_db()
        self.assertEqual(self._gruppo("edizione")["mancano"], [t])
        self._doc("test.pdf", self.lz, t.codice)
        self.assertEqual(self._gruppo("edizione")["mancano"], [])
        self.client.post(reverse("anagrafica:formazione_allegati_impostazioni"), {"elimina": t.pk})
        self.assertTrue(Tipo.objects.filter(pk=t.pk).exists())  # in uso
        self.assertEqual(Doc.objects.get().get_tipo_display(), "Test di verifica")

    def test_registro_sempre_attivo_e_rinominabile(self):
        t = Tipo.objects.get(codice=REG)
        self._config(**{f"attivo_{t.pk}": "0", f"richiesto_{t.pk}": "NO", f"nome_{t.pk}": "Foglio firme"})
        t.refresh_from_db()
        self.assertEqual((t.attivo, t.richiesto, t.nome), (True, "NO", "Foglio firme"))
        self.assertEqual(self._gruppo(self.lz.pk)["mancano"], [])

    def test_permessi_delle_rotte_nuove_come_le_sorelle(self):
        for nuova, sorella in (("azione", "allegato_upload"), ("zip", "allegato_download"), ("impostazioni", "scansioni_impostazioni")):
            pre = "allegati_"
            di = lambda n: set(RoutePermissionBinding.objects.filter(route_name=f"anagrafica:formazione_{n}", is_active=True)  # noqa: E731
                               .values_list("permission_id", flat=True))
            self.assertEqual(di(pre + nuova), di(sorella), nuova)
