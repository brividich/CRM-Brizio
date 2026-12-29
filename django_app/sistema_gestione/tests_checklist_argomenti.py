"""Checklist per argomento, Excel, ripresa dall'audit precedente ed esiti di allora. Dati sintetici."""
from __future__ import annotations

from datetime import date
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from core.models import UserOnboarding

from .models import Audit, AuditEsito, ChecklistDomanda, ChecklistModello, ChecklistSezione
from .services import audit as service
from .services import checklist_excel as excel
from .services import checklist_norme as checklist
from .services import ripresa
from .tests_audit import AuditBase


def _xlsx(righe, intestazioni=excel.COLONNE):
    wb = Workbook()
    wb.active.append(["Titolo libero"])
    wb.active.append(list(intestazioni))
    for r in righe:
        wb.active.append(r)
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


RIGA = ["A", "Parti critiche", "PROC.01", "SPEC-1 Rev.B", 4.0, "Requisito uno", "Domanda uno?", "Registro"]


class ArgomentiBase(AuditBase):
    def argomento(self, titolo="Parti critiche", attiva=True, **kw):
        m = checklist.nuovo_argomento(titolo=titolo, norma="SPEC-1 Rev.A", cliente="Cliente Prova", utente=self.user)
        s = ChecklistSezione.objects.create(modello=m, codice="A", titolo="Generale")
        ChecklistDomanda.objects.create(sezione=s, punti="4", testo="Domanda uno?", requisito="Requisito uno",
                                        evidenza_richiesta="Registro", **kw)
        return checklist.attiva(m, utente=self.user) if attiva else m


class PianoTests(ArgomentiBase):
    def test_solo_argomento_scelto(self):
        self.make_checklist()
        m = self.argomento()
        audit = self.make_audit(checklist_norme=False)
        service.inizializza_checklist(audit)
        self.assertEqual(audit.esiti.count(), 0)
        audit.checklist_argomenti.add(m)
        self.assertEqual(service.inizializza_checklist(audit), 1)
        self.assertEqual(service.inizializza_checklist(audit), 0)
        e = audit.esiti.get()
        self.assertEqual((e.requisito_atteso, e.domanda_snapshot["evidenza_richiesta"], e.domanda_snapshot["specifica"]),
                         ("Requisito uno", "Registro", "SPEC-1 Rev.A"))
        self.assertFalse(checklist.modificabile(m))

    def test_in_bozza_toglie_solo_le_domande_mai_compilate(self):
        m = self.argomento()
        audit = self.make_audit(checklist_norme=False)
        audit.checklist_argomenti.add(m)
        service.inizializza_checklist(audit)
        audit.checklist_argomenti.clear()
        audit.esiti.update(evidenze="Visto")
        service.inizializza_checklist(audit)
        self.assertEqual(audit.esiti.count(), 1)
        audit.esiti.update(evidenze="")
        service.inizializza_checklist(audit)
        self.assertEqual((audit.esiti.count(), audit.car_sezioni.count()), (0, 0))

    def test_dopo_l_approvazione_resta_la_revisione_del_piano(self):
        modello, _s, _d = self.make_checklist()
        audit = self.make_audit()
        service.inizializza_checklist(audit)
        nuova = checklist.nuova_revisione(modello, utente=self.user, motivo="Prova")
        checklist.attiva(nuova, utente=self.user)
        Audit.objects.filter(pk=audit.pk).update(stato=Audit.STATO_IN_CORSO)
        audit.refresh_from_db()
        self.assertEqual(service.inizializza_checklist(audit), 0)
        self.assertEqual(audit.esiti.get().domanda.sezione.modello, modello)

    def test_titolo_unico_e_codici_progressivi(self):
        self.assertEqual([self.argomento("Uno").codice, self.argomento("Due").codice], ["ARG-001", "ARG-002"])
        with self.assertRaises(checklist.ChecklistNonModificabile):
            checklist.nuovo_argomento(titolo=" uno ", norma="X", utente=self.user)


class ExcelTests(ArgomentiBase):
    def test_andata_e_ritorno(self):
        m = self.argomento(attiva=False)
        self.assertEqual(excel.importa(m, _xlsx([RIGA, ["A", "", "", "", "4.1", "", "Domanda due?", ""]])), 2)
        righe = excel.righe(m)
        self.assertEqual(righe[0], ["A", "Parti critiche", "PROC.01", "SPEC-1 Rev.B", "4", "Requisito uno", "Domanda uno?",
                                    "Registro"])
        self.assertEqual(excel.importa(m, _xlsx(righe)), 2)
        self.assertEqual(excel.righe(m), righe)

    def test_errori_non_cambiano_nulla(self):
        m = self.argomento(attiva=False)
        for file, testo in ((_xlsx([RIGA, ["A", "", "", "", "", "", "Senza paragrafo", ""]]), "riga 4: manca «Paragrafo»"),
                            (_xlsx([["x"]], ["Altro"]), "intestazioni"), (_xlsx([]), "non contiene"),
                            (BytesIO(b"non excel"), "non si legge")):
            with self.assertRaisesMessage(excel.FileNonValido, testo):
                excel.importa(m, file)
        self.assertEqual(ChecklistDomanda.objects.filter(sezione__modello=m).count(), 1)

    def test_revisione_attiva_non_si_sostituisce(self):
        with self.assertRaises(checklist.ChecklistNonModificabile):
            excel.importa(self.argomento(), _xlsx([RIGA]))


class RipresaTests(ArgomentiBase):
    def setUp(self):
        super().setUp()
        self.m = self.argomento()
        self.prima = self.make_audit(checklist_norme=False, data_inizio=date(2026, 3, 1), data_fine=date(2026, 3, 1))
        self.prima.checklist_argomenti.add(self.m)
        service.inizializza_checklist(self.prima)
        self.prima.esiti.update(esito=AuditEsito.ESITO_CONFORME, evidenze="Registro visto")
        AuditEsito.objects.create(audit=self.prima, sezione=self.m.sezioni.get(), testo_aggiuntivo="Extra?",
                                  punti_aggiuntivi="9", esito=AuditEsito.ESITO_CONFORME, evidenze="Ok")
        Audit.objects.filter(pk=self.prima.pk).update(stato=Audit.STATO_CHIUSO)

    def _nuovo(self, **kw):
        audit = self.make_audit(numero="RAIS-2026-02", checklist_norme=False, ripresa_da=self.prima, **kw)
        non_attive = ripresa.riprendi(audit)
        service.inizializza_checklist(audit)
        return audit, non_attive

    def test_riporta_domande_senza_esiti(self):
        audit, non_attive = self._nuovo()
        self.assertEqual(non_attive, [])
        self.assertEqual(sorted(e.testo for e in audit.esiti.all()), ["Domanda uno?", "Extra?"])
        self.assertFalse(audit.esiti.exclude(esito="", evidenze="", versione=0).exists())
        ripresa.riprendi(audit)
        self.assertEqual(audit.esiti.count(), 2)
        prec = ripresa.precedenti(audit)
        self.assertEqual({v["cambio"] for v in prec.values()}, {""})
        self.assertEqual({v["esito"].audit_id for v in prec.values()}, {self.prima.pk})

    def test_revisione_nuova_segnala_modificata_e_nuova(self):
        rev = checklist.nuova_revisione(self.m, utente=self.user, motivo="Prova")
        d = ChecklistDomanda.objects.get(sezione__modello=rev)
        d.requisito = "Requisito cambiato"
        d.save()
        ChecklistDomanda.objects.create(sezione=d.sezione, punti="5", testo="Domanda nuova?")
        checklist.attiva(rev, utente=self.user)
        audit, _n = self._nuovo()
        prec = ripresa.precedenti(audit)
        cambi = {e.testo: prec[e.pk]["cambio"] for e in audit.esiti.all()}
        self.assertEqual(cambi, {"Domanda uno?": "modificata", "Domanda nuova?": "nuova", "Extra?": ""})

    def test_senza_revisione_attiva_lo_dice(self):
        checklist.disattiva(self.m)
        audit, non_attive = self._nuovo()
        self.assertEqual(non_attive, ["Parti critiche"])

    def test_audit_non_chiuso_non_fa_da_precedente(self):
        Audit.objects.filter(pk=self.prima.pk).update(stato=Audit.STATO_IN_CORSO)
        audit = self.make_audit(numero="RAIS-2026-03", checklist_norme=False)
        audit.checklist_argomenti.add(self.m)
        service.inizializza_checklist(audit)
        self.assertEqual(ripresa.precedenti(audit), {})


class VisteTests(ArgomentiBase):
    def setUp(self):
        super().setUp()
        capo = get_user_model().objects.create_superuser("chk_admin", "chk@example.test", "x")
        UserOnboarding.objects.create(user=capo, completed=True)
        self.client.force_login(capo)

    def _url(self, nome, *args):
        return reverse(f"sistema_gestione:{nome}", args=args)

    def test_crea_carica_attiva_e_scarica(self):
        self.client.post(self._url("checklist_argomento_nuova"), {"titolo": "Parti critiche", "norma": "SPEC-1", "cliente": "C"})
        m = ChecklistModello.objects.get()
        r = self.client.post(self._url("checklist_importa", m.pk),
                             {"file": SimpleUploadedFile("c.xlsx", _xlsx([RIGA]).getvalue())}, follow=True)
        self.assertContains(r, "Caricate 1 domande")
        self.assertContains(r, "Evidenza richiesta")
        self.client.post(self._url("checklist_revisione", m.pk), {"azione": "attiva"})
        r = self.client.get(self._url("checklist_excel", m.pk))
        with self.assertRaises(checklist.ChecklistNonModificabile):
            excel.importa(m, BytesIO(r.content))
        self.assertEqual(excel._leggi(BytesIO(r.content))[0]["Domanda guida"], "Domanda uno?")
        self.assertContains(self.client.get(self._url("checklist_norme")), "Parti critiche")

    def test_nuovo_audit_da_uno_precedente(self):
        m = self.argomento()
        prima = self.make_audit(data_inizio=date(2026, 3, 1), data_fine=date(2026, 3, 1), checklist_norme=False)
        prima.processi_catalogo.add(self.processo)
        prima.checklist_argomenti.add(m)
        service.inizializza_checklist(prima)
        prima.esiti.update(esito=AuditEsito.ESITO_CONFORME, evidenze="Registro visto")
        url = self._url("audit_nuovo") + f"?da_audit={prima.pk}"
        r = self.client.get(url)
        form = r.context["form"]
        self.assertEqual(form.initial["ripresa_da"], prima.pk)
        self.assertIsNone(form.initial["data_inizio"])
        self.assertContains(r, "Parti critiche")
        r = self.client.post(url, {
            "tipo": "SISTEMA", "en9100": "on", "lead_auditor": self.auditor.pk, "processi_catalogo": [self.processo.pk],
            "ripresa_da": prima.pk, "data_inizio": "2026-11-10", "data_fine": "2026-11-10"})
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        nuovo = Audit.objects.exclude(pk=prima.pk).get()
        esito = nuovo.esiti.get(domanda__isnull=False)
        self.assertEqual(esito.esito, "")
        r = self.client.get(self._url("audit_esito_editor", nuovo.pk, esito.pk))
        self.assertContains(r, "Registro visto")
        self.assertContains(r, "Evidenza richiesta")
        self.assertContains(self.client.get(self._url("audit_dettaglio", nuovo.pk)), "Audit precedente: Conforme")
