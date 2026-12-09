"""Guida dinamica di pagina (core/guida_dinamica.py): registro, permessi, comandi, spiegazioni."""
from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, get_resolver, reverse

from core import guida_dinamica as gd
from core import ricerca_contenuti as rc


def _request(autenticato=True, superuser=True):
    return SimpleNamespace(user=SimpleNamespace(is_authenticated=autenticato, is_superuser=superuser))


class PaginaFinta(gd.Pagina):
    rotte = ("contatori:dashboard",)
    modulo = "Modulo finto"
    titolo = "Pagina finta"

    def __init__(self, visibile=True, rompi=False):
        self.visibile, self.rompi = visibile, rompi

    def puo_vedere(self, request, kwargs):
        return self.visibile

    def stato(self, request, kwargs):
        if self.rompi:
            raise RuntimeError("rotto")
        return ["Righe aperte: 3."]

    def passi(self, request, kwargs):
        return [
            gd.Passo("Apri la prima", pulsante="Apri", azione="url", bersaglio="/contatori/", livello="warn"),
            gd.Passo("Vai fuori", pulsante="Fuori", azione="url", bersaglio="https://example.com/"),
            gd.Passo("Vai doppia barra", pulsante="Fuori", azione="url", bersaglio="//example.com/"),
            gd.Passo("Id strano", pulsante="X", azione="dialogo", bersaglio="a b<script>"),
            gd.Passo("Livello inventato", livello="rosso"),
        ]

    def spiegazioni(self, request, kwargs):
        return [gd.Spiegazione("Da verificare", "Non ha ancora un esito.", "ogni 2 minuti")]


class RegistroTests(SimpleTestCase):
    def test_ogni_modulo_dichiarato_ha_il_suo_file(self):
        for nome in gd.MODULI:
            modulo = importlib.import_module(f"{nome}.guida_dinamica")
            self.assertTrue(getattr(modulo, "PAGINE", None) or getattr(modulo, "COMANDI", None), nome)

    def test_timbri_e_presenze_restano_fuori(self):
        self.assertFalse({"timbri", "presenti", "presenze"} & set(gd.MODULI))
        for pagina in gd.pagine():
            for rotta in pagina.rotte:
                self.assertFalse(rotta.startswith(("timbri:", "presenti:", "presenze:")), rotta)

    def test_le_rotte_delle_pagine_esistono(self):
        nomi = set()

        def raccogli(resolver, prefisso=""):
            for chiave in resolver.reverse_dict.keys():
                if isinstance(chiave, str):
                    nomi.add(prefisso + chiave)
            for ns, (_p, sub) in resolver.namespace_dict.items():
                raccogli(sub, f"{prefisso}{ns}:")

        raccogli(get_resolver())
        for pagina in gd.pagine():
            self.assertTrue(pagina.modulo and pagina.titolo, pagina)
            for rotta in pagina.rotte:
                self.assertIn(rotta, nomi, f"{pagina.app}: rotta inesistente")

    def test_i_comandi_portano_a_una_pagina_vera(self):
        self.assertTrue(gd.comandi())
        for comando in gd.comandi():
            with self.subTest(comando=f"{comando.modulo}:{comando.pulsante}"):
                self.assertTrue(comando.pulsante.strip() and comando.dove.strip())
                try:
                    url = reverse(comando.url_name, args=comando.url_args)
                except NoReverseMatch:
                    self.fail(f"rotta non risolvibile: {comando.url_name}")
                self.assertTrue(url.startswith("/"))
                self.assertGreaterEqual(len(gd._radici(comando.parole)), comando.minimo)

    def test_le_fonti_di_ricerca_dichiarate_esistono(self):
        # Una voce in MODULI senza file veniva saltata in silenzio.
        for nome in rc.MODULI:
            self.assertTrue(getattr(importlib.import_module(f"{nome}.ricerca_fonti"), "FONTI", None), nome)


class PercorsoTests(SimpleTestCase):
    def test_solo_percorsi_interni(self):
        self.assertEqual(gd.percorso_pulito("/contatori/asset-critici/?vedi=tutto#x"), "/contatori/asset-critici/")
        for cattivo in ("https://example.com/x", "//example.com/x", "contatori/", "", None, "/\\example.com"):
            self.assertEqual(gd.percorso_pulito(cattivo), "")

    def test_pagina_sconosciuta(self):
        self.assertEqual(gd.componi(_request(), "/non-esiste-davvero/")["esito"], "sconosciuta")
        self.assertEqual(gd.componi(_request(), "https://example.com/")["esito"], "sconosciuta")

    def test_senza_accesso_non_si_legge_niente(self):
        with patch.object(gd, "percorso_consentito", return_value=False), patch.object(gd, "per_rotta") as per_rotta:
            dati = gd.componi(_request(superuser=False), "/contatori/")
        self.assertEqual(dati["esito"], "negato")
        per_rotta.assert_not_called()
        self.assertNotIn("stato", dati)

    def test_anonimo_negato(self):
        self.assertFalse(gd.percorso_consentito(_request(autenticato=False), "/contatori/"))


class ComponiTests(SimpleTestCase):
    def _componi(self, pagina, path="/contatori/"):
        with patch.object(gd, "percorso_consentito", return_value=True), patch.object(
            gd, "per_rotta", return_value=pagina
        ), patch.object(gd, "_guida_statica", return_value={"slug": "x", "titolo": "Guida X", "url": "/g/", "capitoli": []}):
            return gd.componi(_request(), path)

    def test_stato_passi_e_spiegazioni(self):
        dati = self._componi(PaginaFinta())
        self.assertTrue(dati["registro"])
        self.assertEqual(dati["stato"], ["Righe aperte: 3."])
        self.assertEqual(dati["spiegazioni"][0]["valore"], "ogni 2 minuti")

    def test_i_pulsanti_verso_fuori_sono_scartati(self):
        passi = self._componi(PaginaFinta())["passi"]
        self.assertEqual([p["pulsante"] for p in passi], ["Apri"])

    def test_puo_vedere_falso_ricade_sulla_guida_statica(self):
        dati = self._componi(PaginaFinta(visibile=False))
        self.assertFalse(dati["registro"])
        self.assertEqual(dati["stato"], [])
        self.assertEqual(dati["guida"]["titolo"], "Guida X")

    def test_un_errore_del_modulo_nasconde_lo_stato(self):
        dati = self._componi(PaginaFinta(rompi=True))
        self.assertEqual(dati["esito"], "ok")
        self.assertFalse(dati["registro"])
        self.assertEqual(dati["passi"], [])

    def test_percorsi_esclusi_senza_stato(self):
        with patch.object(gd, "percorso_consentito", return_value=True), patch.object(
            gd, "risolvi", return_value=("timbri:index", {})
        ), patch.object(gd, "per_rotta") as per_rotta, patch.object(gd, "_guida_statica", return_value=None):
            dati = gd.componi(_request(), "/timbri/")
        per_rotta.assert_not_called()
        self.assertFalse(dati["registro"])

    def test_testo_per_ai_riporta_solo_il_riquadro(self):
        testo = gd.testo_per_ai(self._componi(PaginaFinta()))
        self.assertIn("Pulsante: «Apri»", testo)
        self.assertIn("Valore attuale: ogni 2 minuti", testo)
        self.assertNotIn("example.com", testo)
        self.assertEqual(gd.testo_per_ai({"esito": "negato"}), "")


class ComandiTests(SimpleTestCase):
    COMANDI = (
        gd.Comando("ticket aprire nuovo richiesta assistenza", "+ Nuovo", "Ticket", "contatori:dashboard", modulo="t"),
        gd.Comando("lettura contatore registrare", "+ Nuova lettura", "Letture", "contatori:importa_lettura",
                   permesso=lambda request: False, chi="chi gestisce i contatori", modulo="c"),
    )

    def _per(self, testo, consentito=True):
        with patch.object(gd, "comandi", return_value=self.COMANDI), patch.object(
            gd, "percorso_consentito", return_value=consentito
        ):
            return gd.comandi_per(_request(), testo)

    def test_trova_il_pulsante(self):
        voci = self._per("come apro un nuovo ticket?")
        self.assertEqual(voci[0]["pulsante"], "+ Nuovo")
        self.assertTrue(voci[0]["consentito"] and voci[0]["url"].startswith("/"))

    def test_senza_permesso_niente_link_e_a_chi_chiederlo(self):
        voce = self._per("come registro la lettura di un contatore?")[0]
        self.assertFalse(voce["consentito"])
        self.assertEqual(voce["url"], "")
        self.assertEqual(voce["chi"], "chi gestisce i contatori")
        self.assertIn("NON ha il permesso", gd.testo_comandi_per_ai([voce]))

    def test_pagina_non_consentita(self):
        voce = self._per("come apro un nuovo ticket?", consentito=False)[0]
        self.assertFalse(voce["consentito"])
        self.assertEqual(voce["chi"], gd.CHI_DI_SERIE)

    def test_verbi_generici_da_soli_non_bastano(self):
        # «nuovo» e «aprire» stanno in ogni domanda: senza l'oggetto (ticket, lettura…) non si propone niente.
        self.assertEqual(self._per("come apro un nuovo timbro?"), [])
        self.assertEqual(self._per("come registro una nuova richiesta?"), [])

    def test_domande_di_altri_moduli_senza_pulsanti_veri(self):
        request = _request()
        with patch.object(gd, "percorso_consentito", return_value=True):
            for domanda in ("Come inserisco un nuovo timbro?", "come creo una nuova bolla di trasporto?",
                            "come apro una nuova commessa?", "come faccio a vedere chi è presente oggi?"):
                self.assertEqual(gd.comandi_per(request, domanda), [], domanda)

    def test_domanda_fuori_tema(self):
        self.assertEqual(self._per("che tempo fa domani?"), [])


class SpiegazioniTests(SimpleTestCase):
    def test_trova_lo_stato_nominato(self):
        with patch.object(gd, "pagine", return_value=(PaginaFinta(),)), patch.object(
            gd, "percorso_consentito", return_value=True
        ):
            voci = gd.spiegazioni_per(_request(), "cosa significa lo stato Da verificare?")
            niente = gd.spiegazioni_per(_request(), "cosa significa ROL?")
        self.assertEqual(voci[0]["termine"], "Da verificare")
        self.assertEqual(voci[0]["modulo"], "Modulo finto")
        self.assertEqual(niente, [])

    def test_pagina_non_consentita_non_spiega(self):
        with patch.object(gd, "pagine", return_value=(PaginaFinta(),)), patch.object(
            gd, "percorso_consentito", return_value=False
        ):
            self.assertEqual(gd.spiegazioni_per(_request(), "cosa significa Da verificare?"), [])


class GoldenGuidaTests(TestCase):
    """Il gate di ``ai_eval --guida``: ogni caso golden deve dare il pulsante atteso, almeno 3 casi per modulo."""

    def test_golden_della_guida_dinamica(self):
        from io import StringIO

        from django.core.management import call_command

        from django.core.management.base import CommandError

        out = StringIO()
        try:
            call_command("ai_eval", "--guida", stdout=out)
        except CommandError as exc:
            self.fail(f"{exc} | {out.getvalue()}")
        self.assertIn("casi corretti", out.getvalue())
