"""Ordini di produzione: elenco, scheda dell'OP, documenti, permessi. Tabelle legacy in SQLite, dati sintetici."""
from __future__ import annotations

from django.db import connection
from django.test import override_settings
from django.urls import reverse

from core.legacy_utils import legacy_table_columns
from tasks.models import FaiArticolo, FaiFase, FaiGruppo, FaiOpzione, FaiRecord, ProjectTechRef, TechRefKind
from tasks.tests_utils import TasksBaseTestCase, _create_user_with_legacy, _ensure_role, make_project

from .acl_bootstrap import PERM_DOCUMENTI, PERM_OP, PERM_VIEW
from .models import DocumentoOP, TipoDocumento


class ProduzioneBase(TasksBaseTestCase):
    def setUp(self):
        super().setUp()
        legacy_table_columns.cache_clear()
        self.addCleanup(legacy_table_columns.cache_clear)
        with connection.cursor() as cur:
            cur.execute(
                "CREATE TABLE ordini_produzione (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, "
                "sharepoint_item_id TEXT, part_number TEXT, capocomessa TEXT, incaricato TEXT, stato TEXT)"
            )
            cur.execute(
                "CREATE TABLE anomalie (id INTEGER PRIMARY KEY AUTOINCREMENT, ex_op_nominativo TEXT, "
                "op_lookup_id INTEGER, chiudere INTEGER)"
            )
            cur.executemany(
                "INSERT INTO ordini_produzione (title, sharepoint_item_id, part_number, capocomessa, incaricato, stato) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                [
                    ("OP/2025/900", "7", "PN-ALFA-1", "Capo Uno", "Car Uno", "Chiuso"),
                    ("OP/2026/100", "41", "PN-ALFA-1", "Capo Uno", "Car Uno", "Aperto"),
                    ("OP/2026/101", "-3", "PN-BETA-2", "Capo Due", "Car Due", "Aperto"),
                ],
            )
            cur.executemany(
                "INSERT INTO anomalie (ex_op_nominativo, op_lookup_id, chiudere) VALUES (%s, %s, %s)",
                [("OP/2026/100", 41, 0), ("OP/2026/100", 41, 1)],
            )
            cur.execute("SELECT id FROM ordini_produzione WHERE title = 'OP/2026/100'")
            self.pk = cur.fetchone()[0]
        self.admin = _create_user_with_legacy(username="prod-adm", legacy_user_id=681, role_id=1, role_name="admin")
        self.client.force_login(self.admin)
        self.tipo = TipoDocumento.objects.get(etichetta="Ciclo di lavoro")

    def tearDown(self):
        with connection.cursor() as cur:
            cur.execute("DROP TABLE anomalie")
            cur.execute("DROP TABLE ordini_produzione")
        super().tearDown()

    def _fai(self, op, pn="PN-ALFA-1"):
        articolo, _ = FaiArticolo.objects.get_or_create(client_name="Cliente Alfa", part_number=pn)
        return FaiRecord.objects.create(
            articolo=articolo, tipo="COMPLETO", op=op, piano_numero=f"PF-{op or 'vuoto'}",
            stato=FaiOpzione.objects.filter(gruppo=FaiGruppo.STATO, fase=FaiFase.IN_CORSO).first(),
        )


class ElencoTest(ProduzioneBase):
    def test_elenco_con_conteggi(self):
        DocumentoOP.objects.create(op="OP/2026/100", tipo=self.tipo, titolo="Ciclo 1")
        self._fai("OP/2026/100")
        pagina = self.client.get(reverse("produzione:elenco"))
        self.assertEqual(pagina.status_code, 200)
        righe = {r["op"]: r for r in pagina.context["pagina"]}
        self.assertEqual(list(righe), ["OP/2026/101", "OP/2026/100", "OP/2025/900"])
        r = righe["OP/2026/100"]
        self.assertEqual((r["n_documenti"], r["n_fai"], r["n_anomalie_aperte"]), (1, 1, 1))

    def test_ricerca_e_stato(self):
        pagina = self.client.get(reverse("produzione:elenco"), {"q": "alfa", "stato": "Aperto"})
        self.assertEqual([r["op"] for r in pagina.context["pagina"]], ["OP/2026/100"])

    def test_senza_tabella_avvisa(self):
        with connection.cursor() as cur:
            cur.execute("ALTER TABLE ordini_produzione RENAME TO op_altrove")
        legacy_table_columns.cache_clear()
        try:
            self.assertContains(self.client.get(reverse("produzione:elenco")), "Gli OP del portale non sono disponibili")
        finally:
            with connection.cursor() as cur:
                cur.execute("ALTER TABLE op_altrove RENAME TO ordini_produzione")


class SchedaTest(ProduzioneBase):
    def test_scheda_raccoglie_documenti_fai_programmi_anomalie(self):
        DocumentoOP.objects.create(op="op/2026/100", tipo=self.tipo, titolo="Ciclo 1", revisione="B")
        fai_op = self._fai("OP/2026/100")
        fai_pn = self._fai("OP/2025/900")
        self._fai("OP/2026/101", pn="PN-BETA-2")
        progetto = make_project(name="Kickoff Alfa", created_by=self.admin, part_number="PN-ALFA-1")
        ProjectTechRef.objects.create(project=progetto, kind=TechRefKind.CMM, code="CMM-ALFA", created_by=self.admin)
        pagina = self.client.get(reverse("produzione:scheda", args=[self.pk]))
        self.assertEqual(pagina.status_code, 200)
        c = pagina.context
        self.assertEqual([d.titolo for d in c["documenti"]], ["Ciclo 1"])
        # Il FAI è del P/N: la scheda dell'OP mostra tutti i FAI del suo P/N, non solo quelli che citano l'OP.
        self.assertEqual(c["fai_pn"], [fai_pn, fai_op])
        self.assertContains(pagina, "/produzione/pn/PN-ALFA-1/")
        self.assertEqual([r.code for r in c["programmi"]], ["CMM-ALFA"])
        self.assertEqual(c["anomalie"], {"totale": 2, "aperte": 1})
        self.assertEqual([o["op"] for o in c["altri_op"]], ["OP/2025/900"])
        sez_fai = self.client.get(reverse("produzione:scheda", args=[self.pk]), {"sez": "fai"})
        self.assertContains(sez_fai, "/tasks/fai/nuovo/?op=OP%2F2026%2F100&amp;pn=PN-ALFA-1")
        self.assertContains(pagina, "/gestione-anomalie?op=OP%2F2026%2F100&amp;filter=tutti")

    def test_op_inesistente_404(self):
        self.assertEqual(self.client.get(reverse("produzione:scheda", args=[9999])).status_code, 404)

    def test_nuovo_fai_precompilato_dall_op(self):
        pagina = self.client.get(reverse("tasks:fai_nuovo"), {"op": "OP/2026/100", "pn": "PN-ALFA-1"})
        self.assertContains(pagina, 'value="OP/2026/100"')
        self.assertContains(pagina, 'value="PN-ALFA-1"')
        self.assertIn(reverse("produzione:scheda", args=[self.pk]), pagina.content.decode())


class PercorsoTest(ProduzioneBase):
    """Filo conduttore: i passi dell'OP e il prossimo passo."""

    def _passi(self):
        pagina = self.client.get(reverse("produzione:scheda", args=[self.pk]))
        self.assertEqual(pagina.status_code, 200)
        return pagina, {p["chiave"]: p for p in pagina.context["passi"]}

    def test_op_vuoto_parte_dal_kickoff(self):
        pagina, passi = self._passi()
        self.assertEqual(list(passi), ["kickoff", "programmi", "documenti", "fai", "anomalie"])
        self.assertEqual(passi["kickoff"]["stato"], "dafare")
        self.assertIn("/tasks/projects/new/?pn=PN-ALFA-1", passi["kickoff"]["url"])
        self.assertEqual(passi["anomalie"]["stato"], "allerta")
        self.assertEqual(pagina.context["prossimo"]["chiave"], "kickoff")
        self.assertContains(pagina, "prod-percorso-pn")                 # il percorso è la striscia in alto

    def test_passi_si_chiudono_e_il_prossimo_avanza(self):
        progetto = make_project(name="Kickoff Alfa", created_by=self.admin, part_number="PN-ALFA-1")
        ProjectTechRef.objects.create(project=progetto, kind=TechRefKind.CAM, code="CAM-1", status="DONE", created_by=self.admin)
        _, passi = self._passi()
        self.assertEqual((passi["kickoff"]["stato"], passi["programmi"]["stato"]), ("fatto", "fatto"))
        self.assertEqual(passi["documenti"]["url"], "?sez=documenti&aggiungi=1")
        DocumentoOP.objects.create(op="OP/2026/100", tipo=self.tipo, titolo="Ciclo 1")
        fai = self._fai("OP/2026/100")
        pagina, passi = self._passi()
        self.assertEqual(passi["documenti"]["stato"], "fatto")
        self.assertEqual(passi["fai"]["stato"], "attesa")
        self.assertEqual(pagina.context["prossimo"]["chiave"], "anomalie")
        fai.stato = FaiOpzione.objects.filter(gruppo=FaiGruppo.STATO, fase=FaiFase.POSITIVO).first()
        fai.save()
        _, passi = self._passi()
        self.assertEqual(passi["fai"]["stato"], "fatto")

    def test_fai_di_un_altro_op_dello_stesso_pn_vale(self):
        fai = self._fai("OP/2025/900")
        fai.stato = FaiOpzione.objects.filter(gruppo=FaiGruppo.STATO, fase=FaiFase.POSITIVO).first()
        fai.save()
        _, passi = self._passi()
        self.assertEqual(passi["fai"]["titolo"], "FAI del P/N")
        self.assertEqual(passi["fai"]["stato"], "fatto")

    def test_aggiungi_apre_il_modulo(self):
        pagina = self.client.get(reverse("produzione:scheda", args=[self.pk]), {"aggiungi": "1"})
        self.assertTrue(pagina.context["apri_form"])

    def test_nuovo_kickoff_col_pn(self):
        pagina = self.client.get(reverse("tasks:project_create"), {"pn": "PN-ALFA-1"})
        self.assertEqual(pagina.context["form"].initial.get("part_number"), "PN-ALFA-1")

    def test_elenco_da_sistemare(self):
        DocumentoOP.objects.create(op="OP/2026/101", tipo=self.tipo, titolo="Ciclo")
        pagina = self.client.get(reverse("produzione:elenco"))
        self.assertEqual({c["chiave"]: c["n"] for c in pagina.context["chips"]}, {"anomalie": 1, "documenti": 2, "fai": 3})
        pagina = self.client.get(reverse("produzione:elenco"), {"manca": "documenti"})
        self.assertEqual([r["op"] for r in pagina.context["pagina"]], ["OP/2026/100", "OP/2025/900"])
        pagina = self.client.get(reverse("produzione:elenco"), {"manca": "anomalie"})
        self.assertEqual([r["op"] for r in pagina.context["pagina"]], ["OP/2026/100"])
        self.assertEqual({o["chiave"]: o["n"] for o in pagina.context["origini"]}, {"": 3, "portale": 3, "report": 0})


@override_settings(PRODUZIONE_REPORT_CMM_ROOT="")   # mai la share vera nei test
class PartNumberTest(ProduzioneBase):
    """Sezione P/N: il P/N ha più OP e i FAI sono suoi."""

    def test_elenco_una_riga_per_pn(self):
        self._fai("")
        self.assertEqual([r["a"].pn for r in self.client.get(reverse("produzione:pn_elenco")).context["pagina"]], ["PN-ALFA-1"])   # da guardare
        pagina = self.client.get(reverse("produzione:pn_elenco"), {"mostra": "tutti"})
        self.assertEqual(pagina.status_code, 200)
        righe = {r["a"].pn: r for r in pagina.context["pagina"]}
        self.assertEqual(list(righe), ["PN-ALFA-1", "PN-BETA-2"])               # da guardare (anomalia aperta) prima
        alfa = righe["PN-ALFA-1"]
        self.assertEqual((alfa["n_op"], alfa["n_fai"], alfa["anomalie"]), (2, 1, 1))
        self.assertTrue(alfa["guardare"])
        self.assertEqual(alfa["op"]["ultimo_op"]["op"], "OP/2026/100")
        self.assertEqual(alfa["situazione"].codice, "in_corso")
        conta = {c["chiave"]: c["n"] for c in pagina.context["chips_mostra"]}
        self.assertEqual((conta["tutti"], conta["guardare"], conta["senza_fai"], conta["con_op"]), (2, 1, 1, 2))

    def test_ricerca_per_op_conta_tutti_gli_op_del_pn(self):
        pagina = self.client.get(reverse("produzione:pn_elenco"), {"q": "2025/900"})
        self.assertEqual([(r["a"].pn, r["n_op"]) for r in pagina.context["pagina"]], [("PN-ALFA-1", 2)])

    def test_filtro_senza_fai(self):
        self._fai("")
        pagina = self.client.get(reverse("produzione:pn_elenco"), {"manca": "fai"})       # link del vecchio elenco
        self.assertEqual([r["a"].pn for r in pagina.context["pagina"]], ["PN-BETA-2"])

    def test_scheda_pn(self):
        DocumentoOP.objects.create(op="OP/2026/100", tipo=self.tipo, titolo="Ciclo 1")
        fai = self._fai("")
        self._fai("OP/2026/101", pn="PN-BETA-2")
        pagina = self.client.get(reverse("produzione:pn_scheda"), {"pn": " pn-alfa-1 "}, follow=True)
        self.assertEqual(pagina.status_code, 200)
        c = pagina.context
        self.assertEqual(c["pn"], "PN-ALFA-1")
        self.assertEqual([o["op"] for o in c["ops"]], ["OP/2026/100", "OP/2025/900"])
        self.assertEqual([o["n_documenti"] for o in c["ops"]], [1, 0])
        self.assertEqual(c["fai_pn"], [fai])
        self.assertEqual(len(c["articoli"]), 1)
        self.assertEqual([p["chiave"] for p in c["passi"]], ["kickoff", "programmi", "fai", "op"])
        passi = {p["chiave"]: p for p in c["passi"]}
        self.assertEqual(passi["fai"]["stato"], "attesa")
        self.assertEqual(passi["op"]["stato"], "allerta")
        self.assertContains(pagina, "/tasks/fai/nuovo/?pn=PN-ALFA-1")

    def test_scheda_pn_senza_fai_propone_nuovo_fai(self):
        pagina = self.client.get(reverse("produzione:pn_scheda"), {"pn": "PN-BETA-2"}, follow=True)
        passi = {p["chiave"]: p for p in pagina.context["passi"]}
        self.assertEqual(passi["fai"]["stato"], "dafare")
        self.assertEqual(passi["fai"]["url"], "/tasks/fai/nuovo/?pn=PN-BETA-2")

    def test_pn_sconosciuto_404(self):
        self.assertEqual(self.client.get(reverse("produzione:pn_scheda"), {"pn": "PN-NESSUNO"}, follow=True).status_code, 404)
        self.assertEqual(self.client.get(reverse("produzione:pn_scheda")).status_code, 404)
        self.assertEqual(self.client.get(reverse("produzione:pn", args=["PN-NESSUNO"])).status_code, 404)

    def test_indirizzo_stabile_e_sezioni(self):
        vecchio = self.client.get(reverse("produzione:pn_scheda"), {"pn": " pn-alfa-1 ", "sez": "op"})
        self.assertRedirects(vecchio, "/produzione/pn/PN-ALFA-1/?sez=op", status_code=301, fetch_redirect_response=False)
        for sez in ("", "op", "report", "programmi", "fai"):
            r = self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]), {"sez": sez})
            self.assertEqual(r.status_code, 200, sez)
            self.assertEqual(r.context["sezione"], sez)
        r = self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]))
        self.assertContains(r, "Da sistemare sul P/N")
        self.assertContains(r, 'aria-current="page"')
        self.assertTrue(any("anomali" in v["testo"] for v in r.context["da_fare"]))
        self.assertEqual(len(r.context["pezzi_mese"]), 6)
        self.assertEqual(self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]), {"sez": "xyz"}).context["sezione"], "")

    def test_sezione_smo_del_pn(self):
        from smo import services as smo_sv

        smo_sv.crea({"pn": "PN-ALFA-1", "mod_ciclo": True, "ciclo_fasi": "fase 10", "motivazione": "m",
                     "descrizione": "Sbavatura aggiunta"}, self.admin, emetti=True)
        r = self.client.get(reverse("produzione:pn", args=["PN-ALFA-1"]), {"sez": "smo"})
        self.assertEqual(r.context["sezione"], "smo")
        self.assertContains(r, "Sbavatura aggiunta")
        self.assertEqual({t["chiave"]: t["n"] for t in r.context["sezioni"]}["smo"], 1)


class RicercaGlobaleTest(ProduzioneBase):
    """Ctrl+K trova OP e FAI e porta alle loro schede; senza il modulo non li mostra."""

    def _cerca(self, q):
        risposta = self.client.get(reverse("api_global_search"), {"q": q}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(risposta.status_code, 200)
        return [r for r in risposta.json()["results"] if r["tipo"] in {"op", "fai"}]

    def test_trova_op_e_fai(self):
        fai = self._fai("OP/2026/100")
        trovati = self._cerca("2026/100")
        self.assertIn({"tipo": "op", "url": reverse("produzione:scheda", args=[self.pk])},
                      [{"tipo": r["tipo"], "url": r["url"]} for r in trovati])
        self.assertIn(reverse("tasks:fai_scheda", args=[fai.id]), [r["url"] for r in trovati if r["tipo"] == "fai"])
        self.assertEqual({r["module"] for r in trovati}, {"Ordini di produzione", "Registro FAI"})

    def test_senza_modulo_niente(self):
        self._fai("OP/2026/100")
        from unittest.mock import patch

        with patch("core.views._global_search_module_allowed", return_value=False):
            self.assertEqual(self._cerca("2026/100"), [])


class DocumentiTest(ProduzioneBase):
    def test_aggiungi_modifica_elimina(self):
        url = reverse("produzione:documento", args=[self.pk])
        risposta = self.client.post(url, {"tipo": self.tipo.pk, "titolo": "Ciclo 1", "percorso": r"\\srv\cicli\c1.pdf"})
        self.assertEqual(risposta.status_code, 302)
        doc = DocumentoOP.objects.get()
        self.assertEqual((doc.op, doc.creato_da), ("OP/2026/100", self.admin))
        self.client.post(url, {"documento": doc.pk, "tipo": self.tipo.pk, "titolo": "Ciclo 1", "revisione": "C"})
        doc.refresh_from_db()
        self.assertEqual(doc.revisione, "C")
        self.client.post(reverse("produzione:documento_elimina", args=[self.pk, doc.pk]))
        self.assertFalse(DocumentoOP.objects.exists())

    def test_percorso_non_valido_rifiutato(self):
        risposta = self.client.post(
            reverse("produzione:documento", args=[self.pk]), {"tipo": self.tipo.pk, "percorso": "javascript:alert(1)"}
        )
        self.assertEqual(risposta.status_code, 400)
        self.assertFalse(DocumentoOP.objects.exists())

    def test_documento_di_un_altro_op_non_si_tocca(self):
        altro = DocumentoOP.objects.create(op="OP/2026/101", tipo=self.tipo, titolo="Altrui")
        risposta = self.client.post(reverse("produzione:documento_elimina", args=[self.pk, altro.pk]))
        self.assertEqual(risposta.status_code, 404)

    def test_impostazioni_tipi(self):
        url = reverse("produzione:impostazioni")
        self.client.post(url, {"azione": "nuovo", "etichetta": "Programma robot", "ordine": "5"})
        tipo = TipoDocumento.objects.get(etichetta="Programma robot")
        self.client.post(url, {"azione": "salva", "id": tipo.pk, "etichetta": "Programma robot", "ordine": "5"})
        tipo.refresh_from_db()
        self.assertFalse(tipo.attivo)


class PermessiTest(ProduzioneBase):
    def _utente(self, azioni):
        from core.models import RolePermissionGrant

        from .acl_bootstrap import _bootstrap_canonical

        _ensure_role(3, "operatore")
        _bootstrap_canonical()
        for codice, attivo in azioni.items():
            RolePermissionGrant.objects.update_or_create(
                legacy_role_id=3, permission_id=codice, defaults={"enabled": attivo}
            )
        self.client.force_login(_create_user_with_legacy(username="prod-op", legacy_user_id=682, role_id=3, role_name="operatore"))

    def test_chi_vede_non_modifica(self):
        self._utente({PERM_VIEW: True, PERM_DOCUMENTI: False})
        self.assertEqual(self.client.get(reverse("produzione:elenco")).status_code, 200)
        pagina = self.client.get(reverse("produzione:scheda", args=[self.pk]))
        self.assertEqual(pagina.status_code, 200)
        self.assertNotContains(pagina, "Aggiungi documento")
        self.assertFalse(pagina.context["vede_kickoff"])
        self.assertEqual(self.client.get(reverse("produzione:impostazioni")).status_code, 403)
        risposta = self.client.post(reverse("produzione:documento", args=[self.pk]), {"tipo": self.tipo.pk})
        self.assertEqual(risposta.status_code, 403)
        self.assertFalse(DocumentoOP.objects.exists())


class NuovoOpTest(ProduzioneBase):
    """Creazione con la funzione di Gestione anomalie (qui finta: usa SQL di SQL Server)."""

    DATI = {"causale_doc": "OP", "anno": "2026", "numero": "200", "pn": "PN-GAMMA-3",
            "capocommessa": "Capo Uno", "car": "Car Uno"}

    def _finta(self, request, dati):
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO ordini_produzione (title, sharepoint_item_id, part_number, capocomessa, incaricato, stato) "
                "VALUES (%s, '-9', %s, %s, %s, 'Aperto')",
                [f"{dati['causale_doc']}/{dati['anno']}/{dati['numero']}", dati["pn"], dati["capocommessa"], dati["car"]],
            )
        return {"success": True, "op": {}, "error": "", "status": 200}

    def test_crea_e_restituisce_la_scheda(self):
        from unittest.mock import patch

        with patch("anomalie.views.crea_op_da_dati", side_effect=self._finta) as crea:
            risposta = self.client.post(reverse("produzione:op_nuovo"), self.DATI, HTTP_ACCEPT="application/json")
        self.assertEqual(risposta.status_code, 200, risposta.content)
        op = risposta.json()["op"]
        self.assertEqual((op["op"], op["pn"]), ("OP/2026/200", "PN-GAMMA-3"))
        self.assertEqual(op["url"], reverse("produzione:scheda", args=[op["id"]]))
        self.assertFalse(crea.call_args.args[1]["collaudo_benestare"])

    def test_campi_obbligatori_e_doppione(self):
        url = reverse("produzione:op_nuovo")
        errori = self.client.post(url, {"anno": "2026"}, HTTP_ACCEPT="application/json").json()["errori"]
        self.assertEqual(set(errori), {"numero", "pn", "capocommessa", "car"})
        doppio = self.client.post(url, {**self.DATI, "numero": "100"}, HTTP_ACCEPT="application/json")
        self.assertEqual(doppio.status_code, 400)
        self.assertIn("esiste già", doppio.json()["errori"]["numero"])

    def test_pannello_nell_elenco_e_nella_scheda_fai(self):
        self.assertContains(self.client.get(reverse("produzione:elenco")), "data-nuovo-op")
        self.assertContains(self.client.get(reverse("tasks:fai_nuovo")), "data-fai-nuovo-op")

    def test_senza_permesso_niente_pannello_e_403(self):
        PermessiTest._utente(self, {PERM_VIEW: True, PERM_OP: False})
        self.assertNotContains(self.client.get(reverse("produzione:elenco")), "data-nuovo-op")
        risposta = self.client.post(reverse("produzione:op_nuovo"), self.DATI, HTTP_ACCEPT="application/json")
        self.assertEqual(risposta.status_code, 403)
        self.assertEqual(risposta["Content-Type"], "application/json")


@override_settings(PRODUZIONE_REPORT_CMM_ROOT="")
class AnagraficaPNTest(ProduzioneBase):
    """Anagrafica e catalogo dei P/N."""

    def test_sincronizza_da_op_kickoff_e_share(self):
        from . import articoli
        from .models import ArticoloPN

        make_project(name="Kickoff Alfa", created_by=self.admin, part_number="PN-ALFA-1", client_name="Cliente Prova",
                     descrizione_pezzo="Flangia di prova", revisione="B")
        ArticoloPN.objects.create(pn="PN-ALFA-1", descrizione="Scritta a mano")
        esito = articoli.sincronizza(cartelle=[("PN-SOLO-SHARE", "C:/finto/PN-SOLO-SHARE", 0)])
        self.assertEqual(esito["creati"], 2)                                   # PN-BETA-2 dagli OP, PN-SOLO-SHARE dalla share
        alfa = ArticoloPN.objects.get(pn="PN-ALFA-1")
        self.assertEqual((alfa.descrizione, alfa.cliente, alfa.revisione), ("Scritta a mano", "Cliente Prova", "B"))
        self.assertEqual(alfa.n_op, 2)
        solo = ArticoloPN.objects.get(pn="PN-SOLO-SHARE")
        self.assertEqual((solo.origine, solo.cartella_collaudo, solo.stato_effettivo), ("collaudo", "C:/finto/PN-SOLO-SHARE", "archivio"))

    def test_crea_mancanti_senza_ignore_conflicts(self):
        """In produzione (SQL Server, mssql-django) ``bulk_create(ignore_conflicts=True)`` alza NotSupportedError e il
        catalogo andava in errore 500: qui si simula quel backend."""
        from unittest import mock

        from django.db import NotSupportedError

        from . import articoli
        from .models import ArticoloPN

        originale = ArticoloPN.objects.bulk_create

        def come_sql_server(objs, *args, **kwargs):
            if kwargs.get("ignore_conflicts") or kwargs.get("update_conflicts"):
                raise NotSupportedError("This database backend does not support ignoring conflicts.")
            return originale(objs, *args, **kwargs)

        ArticoloPN.objects.create(pn="PN-GIA-1")
        with mock.patch.object(ArticoloPN.objects, "bulk_create", side_effect=come_sql_server):
            n = articoli._crea_mancanti({"PN-GIA-1": "op", "PN-NUOVO-1": "op", "PN-NUOVO-2": "collaudo", "": "op"})
        self.assertEqual(n, 2)
        self.assertEqual(sorted(ArticoloPN.objects.values_list("pn", flat=True)), ["PN-GIA-1", "PN-NUOVO-1", "PN-NUOVO-2"])
        self.assertEqual(articoli._crea_mancanti({"PN-NUOVO-1": "op"}), 0)
        with mock.patch.object(ArticoloPN.objects, "bulk_create", side_effect=come_sql_server):
            r = self.client.get(reverse("produzione:pn_elenco"))
        self.assertEqual(r.status_code, 200)

    def test_scheda_senza_op_e_anagrafica(self):
        from .models import ArticoloPN

        ArticoloPN.objects.create(pn="PN-SOLO-SHARE", origine="collaudo")
        r = self.client.get(reverse("produzione:pn", args=["PN-SOLO-SHARE"]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "dialogo-anagrafica")
        r = self.client.post(reverse("produzione:pn_anagrafica", args=["PN-SOLO-SHARE"]),
                             {"descrizione": "Staffa", "cliente": "Cliente Beta", "stato": "obsoleto"})
        self.assertRedirects(r, "/produzione/pn/PN-SOLO-SHARE/", fetch_redirect_response=False)
        a = ArticoloPN.objects.get(pn="PN-SOLO-SHARE")
        self.assertEqual((a.descrizione, a.stato_effettivo, a.modificato_da), ("Staffa", "obsoleto", self.admin))
        r = self.client.get(reverse("produzione:pn_elenco"), {"mostra": "archivio"})
        self.assertEqual([x["a"].pn for x in r.context["pagina"]], ["PN-SOLO-SHARE"])
        r = self.client.get(reverse("produzione:pn_elenco"), {"q": "staffa"})
        self.assertEqual([x["a"].pn for x in r.context["pagina"]], ["PN-SOLO-SHARE"])

    def test_aggiorna_catalogo(self):
        r = self.client.post(reverse("produzione:pn_sincronizza"))
        self.assertRedirects(r, reverse("produzione:pn_elenco"), fetch_redirect_response=False)
        from .models import ArticoloPN

        self.assertEqual(set(ArticoloPN.objects.values_list("pn", flat=True)), {"PN-ALFA-1", "PN-BETA-2"})
