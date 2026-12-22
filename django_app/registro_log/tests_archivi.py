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
        self.url = reverse("security:registro_log_archivi")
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
            r = self.client.get(self.url, {"archivio": a.codice, "modo": "tutto", "giorno": self.giorno.isoformat(), "evento": "4663"})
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
        r = self.client.get(self.url, {"archivio": "falliti"})
        self.assertEqual(r.context["totale"], 5)
        self.assertEqual({v["a"].codice: v["n"] for v in r.context["archivi"]}["falliti"], 5)
        r = self.client.get(self.url, {"archivio": "falliti", "gruppo": "account"})
        self.assertContains(r, "utente.prova")
        self.assertEqual([(g["account"], g["n"]) for g in r.context["pagina"]], [("utente.prova", 5)])
        self.assertEqual(self.client.get(self.url + "?" + r.context["pagina"][0]["link"]).context["totale"], 5)
        for g in ("host", "ip_origine", "categoria"):
            self.assertEqual(self.client.get(self.url, {"archivio": "falliti", "gruppo": g}).status_code, 200)
        r = self.client.get(self.url, {"archivio": "falliti", "export": "csv"})
        self.assertEqual(r.content.decode("utf-8").count("Accesso non riuscito"), 5)
        self.assertEqual(self.client.get(self.url, {"archivio": "falliti", "export": "xlsx"}).status_code, 200)
        r = self.client.get(self.url, {"archivio": "falliti", "modo": "tutto", "giorno": self.giorno.isoformat(), "export": "csv"})
        self.assertIn("ko.prova", r.content.decode("utf-8"))
        azioni = set(ConsultazioneDaArchiviare.objects.values_list("azione", flat=True))
        self.assertTrue({"registro_log_archivio_visto", "registro_log_archivio_export", "registro_log_archivio_tutto_export"} <= azioni)

    def test_mostra_tutto_senza_numeri_del_periodo(self):
        r = self.client.get(self.url, {"archivio": "accessi", "modo": "tutto", "giorno": self.giorno.isoformat()})
        self.assertEqual({v["n"] for v in r.context["archivi"] + r.context["riservati"]}, {None})

    def test_date_a_scelta(self):
        EventoRegistro.objects.create(quando=timezone.now() - timedelta(days=20), categoria="accesso", account="vecchio.prova",
                                      host="DC-PROVA", descrizione="Accesso")
        g = (timezone.localdate() - timedelta(days=20)).isoformat()
        r = self.client.get(self.url, {"archivio": "accessi", "giorni": "date", "dal": g, "al": g})
        self.assertEqual([e.account for e in r.context["pagina"]], ["vecchio.prova"])

    def test_formule_nei_log_restano_testo(self):
        EventoRegistro.objects.create(quando=timezone.now(), categoria="accesso_fallito", account="=1+1", descrizione="Prova")
        r = self.client.get(self.url, {"archivio": "falliti", "export": "csv"})
        self.assertIn(";'=1+1;", r.content.decode("utf-8"))

    def test_riservati_solo_il_numero_senza_filtri_per_persona(self):
        for nome in ("spia.prova", "altra.prova"):
            EventoRegistro.objects.create(quando=timezone.now(), categoria="file_eliminato", account=nome,
                                          descrizione="Eliminato segreto.dwg", oggetto="segreto.dwg", host="FS-PROVA")
        r = self.client.get(self.url, {"archivio": "file", "q": "spia.prova"})
        self.assertEqual(r.context["n"], 2)  # il numero non dice nulla della persona cercata
        self.assertNotContains(r, "segreto.dwg")
        self.assertContains(r, "Apri un'indagine")
        r = self.client.get(self.url, {"archivio": "file", "export": "csv"})
        self.assertNotIn(b"segreto.dwg", r.content)
        with mock.patch("registro_log.views_archivi.puo_configurare", return_value=False):
            r = self.client.get(self.url, {"archivio": "file"})
        self.assertNotContains(r, "data-indagine")

    def test_senza_permesso_niente_archivi(self):
        self.client.force_login(_utente("senza.permesso"))
        self.assertNotEqual(self.client.get(self.url).status_code, 200)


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
