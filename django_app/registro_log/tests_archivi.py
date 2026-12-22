"""Pagina Archivi e indagini guidate. Solo dati sintetici."""
from __future__ import annotations

from datetime import datetime, time, timedelta
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from . import archivi, archivio
from .models import ConsultazioneDaArchiviare, EventoRegistro, Indagine
from .tests_interfaccia import _Base, _utente

ERRORE = "0x8010000000000000"
RIUSCITO = "0x8020000000000000"


def _win(eid, utente="utente.prova", kw=RIUSCITO, **dati):
    return {"id": eid, "rec": 1, "t": "", "canale": "Security", "pc": "DC-PROVA", "prov": "Security-Auditing", "kw": kw,
            "dati": {"TargetUserName": utente, **dati}}


class ArchiviTests(_Base):
    def setUp(self):
        super().setUp()
        self.url = reverse("security:registro_log_eventi")
        self.giorno = timezone.localdate() - timedelta(days=2)
        s = archivio.Scrittore()
        ora = timezone.make_aware(datetime.combine(self.giorno, time(9, 0)))
        righe = [("accessi", _win(4624)), ("accessi", _win(4625, kw=ERRORE)), ("accessi", _win(4776, "ko.prova", ERRORE)),
                 ("accessi", _win(4634)), ("ads", _win(4672, "adm.prova")), ("ads", _win(4720, "nuovo.prova")),
                 ("riservati", _win(4663, "spia.prova", ObjectName="D:\\Dati\\segreto.dwg")),
                 ("apparati", {"ip": "10.9.9.9", "raw": "<13>sw1 porta su", "msg": "porta su", "host": "sw1"}),
                 ("apparati", {"ip": "10.9.9.1", "raw": 'fw msg_id="3000-0148"', "msg": 'msg_id="3000-0148"', "host": "fw1"})]
        for i, (flusso, dati) in enumerate(righe):
            s.scrivi(self.fonte.pk, dati, ora + timedelta(hours=i), flusso)
        # Storico di prima dei flussi: contiene anche righe di file.
        s.scrivi(self.fonte.pk, _win(4663, "spia.prova", ObjectName="D:\\Dati\\vecchio.dwg"), ora)
        s.scrivi(self.fonte.pk, _win(4624, "storico.prova"), ora)
        s.chiudi()

    def _ids(self, codice, **kw):
        return [r["id"] for r in archivi.leggi(archivi.ARCHIVI[codice], self.giorno, **kw).righe]

    def test_ogni_archivio_prende_le_sue_righe(self):
        self.assertEqual(self._ids("accessi"), [4624, 4672, 4624, 4634])
        self.assertEqual(self._ids("falliti"), [4625, 4776])
        self.assertEqual(self._ids("amministratori"), [4672, 4720])
        self.assertEqual(self._ids("account"), [4720])
        self.assertEqual(len(self._ids("apparati")), 2)
        self.assertEqual(len(self._ids("firewall")), 1)

    def test_righe_di_file_mai_in_mostra_tutto(self):
        for a in archivi.ARCHIVI.values():
            if a.riservato:
                with self.assertRaises(ValueError):
                    archivi.leggi(a, self.giorno)
                continue
            self.assertNotIn("riservati", a.flussi)
            self.assertNotIn(4663, [r["id"] for r in archivi.leggi(a, self.giorno).righe])
            r = self.client.get(self.url, {"sezione": a.codice, "modo": "tutto", "giorno": self.giorno.isoformat(), "evento": "4663"})
            self.assertNotContains(r, "spia.prova")
        # Nemmeno se domani un archivio non avesse un elenco di ID evento.
        largo = archivi.Archivio("x", "x", "x")
        self.assertNotIn(4663, [r["id"] for r in archivi.leggi(largo, self.giorno).righe])

    def test_filtri_testo_ora_evento_e_barra_rovesciata(self):
        self.assertEqual(self._ids("falliti", testo="KO.prova"), [4776])
        self.assertEqual(self._ids("accessi", evento="4634"), [4634])
        self.assertEqual(self._ids("accessi", evento="4625"), [])
        self.assertEqual(self._ids("accessi", ora="12:00"), [4672, 4634])
        s = archivio.Scrittore()
        s.scrivi(1, _win(4624, "DOM\\barra"), timezone.now(), "accessi")
        s.chiudi()
        self.assertEqual(len(archivi.leggi(archivi.ARCHIVI["accessi"], timezone.localdate(), testo="DOM\\barra").righe), 1)

    def test_pagine_senza_salti_ne_doppioni(self):
        a, da, viste = archivi.ARCHIVI["accessi"], "", []
        for _ in range(10):
            letto = archivi.leggi(a, self.giorno, da=da, limite=1)
            viste += [(r["flusso"], r["n"]) for r in letto.righe]
            da = letto.prossima
            if not da:
                break
        self.assertEqual(viste, [(r["flusso"], r["n"]) for r in archivi.leggi(a, self.giorno).righe])

    def test_tempo_massimo_riprende_e_avanza(self):
        s = archivio.Scrittore()
        for _ in range(1200):
            s.scrivi(1, _win(4625, kw=ERRORE), timezone.now(), "accessi")
        s.scrivi(1, _win(4624), timezone.now(), "accessi")
        s.chiudi()
        tempo = iter(range(0, 100000, 100))
        a, da, trovate, giri = archivi.ARCHIVI["accessi"], "", 0, 0
        while giri < 10:
            letto = archivi.leggi(a, timezone.localdate(), da=da, secondi=1, orologio=lambda: next(tempo))
            trovate, giri, da = trovate + len(letto.righe), giri + 1, letto.prossima
            if not da:
                break
            self.assertEqual(letto.motivo, "tempo")
        self.assertEqual((trovate, da), (1, ""))
        self.assertGreater(giri, 1)

    def test_riga_in_scrittura_non_rompe_la_pagina(self):
        p = archivio.percorso(self.giorno, flusso="accessi")
        with open(p, "a", encoding="utf-8") as fh:
            fh.write('{"d":{"id":4624,"da')
        self.assertEqual(len(self._ids("accessi")), 4)

    def test_griglia_pulita_numeri_gruppi_ed_export(self):
        r = self.client.get(self.url, {"sezione": "falliti"})
        self.assertEqual(r.context["totale"], 5)
        self.assertEqual({v["a"].codice: v["n"] for v in r.context["archivi"]}["falliti"], 5)
        r = self.client.get(self.url, {"sezione": "falliti", "gruppo": "account"})
        self.assertContains(r, "utente.prova")
        self.assertEqual([(g["account"], g["n"]) for g in r.context["pagina"]], [("utente.prova", 5)])
        self.assertEqual(self.client.get(self.url + "?" + r.context["pagina"][0]["link"]).context["totale"], 5)
        for g in ("host", "ip_origine", "categoria"):
            self.assertEqual(self.client.get(self.url, {"sezione": "falliti", "gruppo": g}).status_code, 200)
        r = self.client.get(self.url, {"sezione": "falliti", "export": "csv"})
        self.assertEqual(r.content.decode("utf-8").count("Accesso non riuscito"), 5)
        self.assertEqual(self.client.get(self.url, {"sezione": "falliti", "export": "xlsx"}).status_code, 200)
        r = self.client.get(self.url, {"sezione": "falliti", "modo": "tutto", "giorno": self.giorno.isoformat(), "export": "csv"})
        self.assertIn("ko.prova", r.content.decode("utf-8"))
        azioni = set(ConsultazioneDaArchiviare.objects.values_list("azione", flat=True))
        self.assertTrue({"registro_log_archivio_visto", "registro_log_eventi_export", "registro_log_archivio_tutto_export"} <= azioni)

    def test_mostra_tutto_senza_numeri_del_periodo(self):
        r = self.client.get(self.url, {"sezione": "accessi", "modo": "tutto", "giorno": self.giorno.isoformat()})
        self.assertEqual({v["n"] for v in r.context["archivi"] + r.context["riservati"]}, {None})

    def test_date_a_scelta(self):
        EventoRegistro.objects.create(quando=timezone.now() - timedelta(days=20), categoria="accesso", account="vecchio.prova",
                                      host="DC-PROVA", descrizione="Accesso")
        g = (timezone.localdate() - timedelta(days=20)).isoformat()
        r = self.client.get(self.url, {"sezione": "accessi", "giorni": "date", "dal": g, "al": g})
        self.assertEqual([g["account"] for g in r.context["pagina"]], ["vecchio.prova"])

    def test_formule_nei_log_restano_testo(self):
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_fallito", account="=1+1", descrizione="Prova")
        r = self.client.get(self.url, {"sezione": "falliti", "export": "csv"})
        self.assertIn(";'=1+1;", r.content.decode("utf-8"))

    def test_riservati_solo_il_numero_senza_filtri_per_persona(self):
        for nome in ("spia.prova", "altra.prova"):
            EventoRegistro.objects.create(quando=timezone.now(), categoria="file_eliminato", account=nome,
                                          descrizione="Eliminato segreto.dwg", oggetto="segreto.dwg", host="FS-PROVA")
        r = self.client.get(self.url, {"sezione": "file", "q": "spia.prova"})
        self.assertEqual(r.context["n"], 2)  # il numero non dice nulla della persona cercata
        self.assertNotContains(r, "segreto.dwg")
        self.assertContains(r, "Apri un'indagine")
        r = self.client.get(self.url, {"sezione": "file", "export": "csv"})
        self.assertNotIn(b"segreto.dwg", r.content)
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            r = self.client.get(self.url, {"sezione": "file"})
        self.assertNotContains(r, "data-indagine")

    def test_senza_permesso_niente_archivi(self):
        self.client.force_login(_utente("senza.permesso"))
        self.assertNotEqual(self.client.get(self.url).status_code, 200)


    def test_una_pagina_sola_giornata_filtri_e_silenzia(self):
        r = self.client.get(self.url, {"sezione": "falliti", "q": "utente.prova"})
        self.assertIsNotNone(r.context["giornata"])
        self.assertContains(r, "data-silenzia")
        self.assertContains(r, 'id="rl-altri-filtri" class="rl-altri-filtri" hidden')
        r = self.client.get(self.url, {"sezione": "falliti", "esito": "ko"})
        self.assertNotContains(r, 'class="rl-altri-filtri" hidden')  # filtro attivo: si vede
        self.assertContains(r, "Altri filtri (1)")

    def test_sql_server_e_i_vecchi_nomi_delle_sezioni(self):
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_fallito", account="sql.prova", event_id=18456,
                                      descrizione="Accesso a SQL Server non riuscito", host="SQL-PROVA")
        r = self.client.get(self.url, {"sezione": "sql"})
        self.assertEqual([g["account"] for g in r.context["pagina"]], ["sql.prova"])
        self.assertEqual(self.client.get(self.url, {"vista": "falliti"}).context["sezione"], "falliti")

    def test_ogni_archivio_conta_le_righe_che_apre(self):
        r = self.client.get(self.url, {"giorni": "7"})
        for v in r.context["archivi"]:
            self.assertEqual(self.client.get(self.url, {"giorni": "7", "sezione": v["a"].codice}).context["totale"], v["n"], v["a"].codice)


class IndagineGuidataTests(_Base):
    def setUp(self):
        super().setUp()
        ora = timezone.now()
        for i in range(3):
            EventoRegistro.objects.create(quando=ora, categoria="file_eliminato", account="spia.prova", oggetto=f"D:\\Dati\\a{i}.dwg",
                                          descrizione=f"Eliminato a{i}.dwg", host="FS-PROVA", ip_origine="10.9.9.7")
        EventoRegistro.objects.create(quando=ora, categoria="file_letto", account="spia.prova", oggetto="D:\\Dati\\b.dwg",
                                      descrizione="Aperto b.dwg", host="FS-PROVA", ip_origine="10.9.9.8")
        EventoRegistro.objects.create(quando=ora, categoria="accesso", account="spia.prova", descrizione="Accesso spia", host="PC-PROVA")
        EventoRegistro.objects.create(quando=ora, categoria="accesso", account="altra.prova", descrizione="Accesso altra", host="PC-ALTRO")

    def _apri(self, **kw):
        oggi = timezone.localdate()
        return self.client.post(reverse("security:registro_log_indagini"), {
            "motivo": "Disegni spariti dal server, segnalati dal responsabile", "dal": (oggi - timedelta(days=3)).isoformat(),
            "al": oggi.isoformat(), **kw})

    def test_chiede_il_dato_che_serve(self):
        for soggetto, campo in (("persona", "account"), ("pc", "filtro_testo"), ("file", "filtro_testo")):
            r = self._apri(soggetto=soggetto)
            self.assertIn(campo, r.context["form"].errors)
        self.assertFalse(Indagine.objects.exists())
        self._apri(soggetto="tutti", account="spia.prova")
        self.assertEqual(Indagine.objects.get().account, "")

    def test_apertura_da_archivio_riassunto_filtri_e_accessi(self):
        r = self._apri(soggetto="persona", account="spia.prova", vista="usb")
        ind = Indagine.objects.get()
        url = reverse("security:registro_log_indagine", args=[ind.pk])
        self.assertEqual(r["Location"], url + "?vista=usb")
        r = self.client.get(url)
        self.assertEqual(r.context["conteggi"], {"file": 4, "stampe": 0, "usb": 0, "accessi": 1})
        self.assertEqual(r.context["riassunto"][0]["righe"], [{"nome": "spia.prova", "n": 4}])
        r = self.client.get(url, {"operazione": "file_eliminato", "q": "a1"})
        self.assertEqual(r.context["righe"].paginator.count, 1)
        r = self.client.get(url, {"vista": "accessi"})
        self.assertContains(r, "Accesso spia")
        self.assertNotContains(r, "Accesso altra")
        self.assertEqual(self.client.get(url, {"export": "xlsx"}).status_code, 200)
        self.client.post(url, {"esito": "Chiarito"})
        for par in ({}, {"vista": "accessi"}, {"export": "csv"}):
            self.assertNotContains(self.client.get(url, par), "a1.dwg")

    def test_indagine_su_un_indirizzo(self):
        self._apri(soggetto="pc", filtro_testo="10.9.9.8")
        r = self.client.get(reverse("security:registro_log_indagine", args=[Indagine.objects.get().pk]))
        self.assertEqual([e.descrizione for e in r.context["righe"]], ["Aperto b.dwg"])
        self.assertNotIn("Accessi</span>", r.content.decode())

    def _indagine(self):
        self._apri(soggetto="persona", account="spia.prova", riferimento="Alert 12")
        ind = Indagine.objects.get()
        return ind, reverse("security:registro_log_indagine", args=[ind.pk])

    def test_prove_scelte_restano_dopo_la_chiusura_e_vanno_nel_verbale(self):
        from core.models import AuditLog

        ind, url = self._indagine()
        dentro = EventoRegistro.objects.get(oggetto="D:\\Dati\\a1.dwg")
        fuori = EventoRegistro.objects.get(account="altra.prova")
        self.client.post(url, {"azione": "prove_aggiungi", "evento": [dentro.pk, fuori.pk, "x"]})
        self.client.post(url, {"azione": "prove_aggiungi", "evento": [dentro.pk]})
        ind.refresh_from_db()
        self.assertEqual([p["evento"] for p in ind.prove], [dentro.pk])  # niente doppioni né eventi di altri
        self.assertTrue(ind.aperta)
        self.assertEqual(self.client.get(url, {"export": "pdf"}).content[:4], b"%PDF")
        self.client.post(url, {"esito": "Chiarito con il responsabile"})
        EventoRegistro.objects.all().delete()
        self.assertContains(self.client.get(url), "a1.dwg")
        ind.refresh_from_db()
        self.assertEqual(ind.numeri, {"file": 4, "stampe": 0, "usb": 0, "accessi": 1})
        self.client.post(url, {"azione": "prove_togli", "evento": [dentro.pk]})
        ind.refresh_from_db()
        self.assertEqual(len(ind.prove), 1)  # chiusa: non si tocca più
        with mock.patch("security.services.soc_pdf._Doc.table") as tabella:
            tabella.return_value = None
            self.client.get(url, {"export": "pdf"})
        self.assertIn("Eliminato a1.dwg", str(tabella.call_args_list[0]))
        self.assertTrue(ConsultazioneDaArchiviare.objects.filter(azione="registro_log_indagine_verbale").exists())
        self.assertFalse([a for a in AuditLog.objects.filter(azione__startswith="auto_") if "a1.dwg" in str(a.dettaglio)])

    def test_prove_togli_e_solo_chi_configura(self):
        ind, url = self._indagine()
        pk = EventoRegistro.objects.get(oggetto="D:\\Dati\\b.dwg").pk
        with mock.patch("registro_log.views.puo_configurare", return_value=False):
            self.client.post(url, {"azione": "prove_aggiungi", "evento": [pk]})
            self.assertNotEqual(self.client.get(url, {"export": "pdf"}).get("Content-Type"), "application/pdf")
        ind.refresh_from_db()
        self.assertEqual(ind.prove, [])
        self.client.post(url, {"azione": "prove_aggiungi", "evento": [pk]})
        self.client.post(url, {"azione": "prove_togli", "evento": [pk]})
        ind.refresh_from_db()
        self.assertEqual(ind.prove, [])

    def test_modulo_gia_compilato_da_scheda_e_alert(self):
        from types import SimpleNamespace

        from . import schede

        r = self.client.get(schede.url_indagine(account=["spia.prova", "DOM\\spia"]).split("#")[0])
        self.assertEqual(r.context["form"]["account"].value(), "spia.prova, DOM\\spia")
        r = self.client.get(schede.url_indagine(host="PC-PROVA").split("#")[0])
        self.assertEqual((r.context["form"]["soggetto"].value(), r.context["form"]["filtro_testo"].value()), ("pc", "PC-PROVA"))
        quando = timezone.now() - timedelta(days=4)

        def alert(**payload):
            return SimpleNamespace(pk=7, event_id=1, created_at=quando,
                                   event=SimpleNamespace(event_type="registro_log", occurred_at=quando, payload=payload))

        r = self.client.get(schede.url_indagine_alert(alert(motivo="file_massivi", account="spia.prova", categoria="file_eliminato")).split("#")[0])
        self.assertEqual((r.context["vista"], r.context["form"]["riferimento"].value()), ("file", "Alert 7"))
        self.assertEqual(r.context["form"]["dal"].value(), timezone.localtime(quando).date())
        self.assertIn("vista=usb", schede.url_indagine_alert(alert(motivo="usb_server", host="SRV-PROVA")))
        self.assertEqual(schede.url_indagine_alert(alert(motivo="falliti", account="spia.prova")), "")


class TracciaPuliziaTests(_Base):
    def test_una_voce_per_pulizia_senza_nomi(self):
        from core.models import AuditLog

        from . import spazio

        for i in range(3):
            EventoRegistro.objects.create(quando=timezone.now() - timedelta(days=900), categoria="accesso", account=f"vecchio{i}.prova",
                                          descrizione="Accesso", archivio_giorno=timezone.localdate() - timedelta(days=900))
        spazio._alleggerisci(6)
        voci = AuditLog.objects.filter(azione="registro_log_catalogo_pulito")
        self.assertEqual([v.dettaglio["voci_tolte"] for v in voci], [3])
        self.assertNotIn("vecchio", str(voci[0].dettaglio))
        self.assertFalse(AuditLog.objects.filter(azione="auto_delete", modulo="registro_log").exists())
        archivio.traccia_pulizia("conservazione", 0)
        self.assertEqual(voci.count(), 1)  # niente da togliere, nessuna voce
