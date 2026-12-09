"""Guide in-app dei moduli nel RAG dell'assistente, gate ACL e tool ticket per periodo."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from . import guide_portale
from .services import (
    _GROUNDING_RULES,
    _knowledge_for_chat,
    _retrieval_query,
    build_knowledge_context,
    build_ollama_messages,
    clear_knowledge_cache,
)
from .tools import build_runtime_context

_RAG_ONLY_GUIDES = dict(
    OLLAMA_RAG_ENABLED=True,
    OLLAMA_RAG_GUIDE_ENABLED=True,
    OLLAMA_EMBED_ENABLED=False,
    OLLAMA_RAG_SGI_ENABLED=False,
    OLLAMA_RAG_STEMMING_ENABLED=False,
    OLLAMA_RAG_SOURCE_PATHS=[],
    OLLAMA_RAG_CACHE_SECONDS=0,
)


def _tutte() -> frozenset[str]:
    return frozenset(g.slug for g in guide_portale.guide())


class GuideTestoTests(SimpleTestCase):
    def test_html_in_markdown_toglie_tag_variabili_e_varianti_per_utente(self):
        sorgente = (
            '{% extends "core/base.html" %}{% block extra_head %}<style>.x{}</style>{% endblock %}'
            "{% block content %}<h1>Guida X</h1>"
            '<h2>Stampa <span class="p {% if puo %}si">Puoi stampare{% else %}no">Non abilitato per te{% endif %}</span></h2>'
            "<p>Premi <b>Stampa</b> per al massimo {{ max_etichette }} etichette.</p>"
            "<ul><li>Primo passo abbastanza lungo da essere una frase vera</li><li>Secondo</li></ul>"
            "<table><tr><th>Campo</th><th>Valore</th></tr></table>{# nota #}"
            "{% endblock %}"
        )
        testo = guide_portale.html_in_markdown(sorgente)
        self.assertIn("## Stampa", testo)
        self.assertNotIn("abilitato per te", testo)
        self.assertNotIn("Puoi stampare", testo)
        self.assertNotIn("{{", testo)
        self.assertNotIn("<", testo)
        self.assertNotIn(".x{}", testo)
        self.assertNotIn("Guida X", testo)
        self.assertIn("- Primo passo", testo)
        self.assertIn("Campo · Valore", testo)

    def test_sezioni_in_markdown_converte_i_blocchi(self):
        testo = guide_portale.sezioni_in_markdown([
            {"titolo": "Capitolo", "blocchi": [
                ("p", "Paragrafo."), ("ul", ["uno", "due"]), ("nota", "Occhio."),
                ("def", [("Termine", "spiegazione")]),
            ]},
        ])
        self.assertIn("## Capitolo", testo)
        self.assertIn("- uno", testo)
        self.assertIn("Attenzione: Occhio.", testo)
        self.assertIn("- Termine: spiegazione", testo)

    def test_le_guide_dei_moduli_sono_indicizzate_con_il_link(self):
        sezioni = guide_portale.sezioni()
        slugs = {s.slug for s in sezioni}
        for atteso in ("timbri", "anomalie", "audit", "registro-ofi", "assets", "formazione"):
            self.assertIn(atteso, slugs)
        timbri = [s for s in sezioni if s.slug == "timbri"]
        self.assertTrue(all(s.url == "/timbri/?guida=1" for s in timbri))
        self.assertTrue(any("Nuovo record" in s.testo for s in timbri))

    def test_le_guide_dei_permessi_sono_indicizzate(self):
        sezioni = guide_portale.sezioni()
        accessi = [s for s in sezioni if s.slug == "accessi"]
        ruoli = [s for s in sezioni if s.slug == "ruoli-permessi"]
        self.assertTrue(accessi and ruoli)
        self.assertTrue(all(s.url == "/admin-portale/accessi/?guida=1" for s in accessi))
        self.assertTrue(all(s.url == "/admin-portale/ruoli-portale/?tab=guida" for s in ruoli))
        self.assertTrue(any("da matrice" in s.testo for s in accessi))
        self.assertTrue(any("pagine N/M" in s.testo for s in ruoli))


# Guide di dettaglio registrate per l'assistente il 09/12: slug → indirizzo della guida.
_GUIDE_NUOVE = {
    "contatori": "/contatori/guida/",
    "presenti": "/presenti/guida/",
    "produzione": "/produzione/guida/",
    "scadenzario": "/scadenze/generiche/guida/",
    "smo": "/smo/guida/",
    "diario-preposto": "/diario-preposto/guida/",
    "fornitori": "/fornitori/guida/",
    "cn-sgi": "/procedure-refresh/?guida=1",
    "anomalie-controllore": "/gestione-anomalie?guida=controllore",
    "anomalie-capocommessa": "/gestione-anomalie?guida=capocommessa",
    "kickoff-gestione": "/tasks/guida/?per=gestione",
    "kickoff-team": "/tasks/guida/?per=team",
    "miei-report": "/report/?guida=1",
    "report-centro": "/admin-portale/centro-report/?tab=guida",
    "soc-19-conformita-iso27001": "/soc/docs/19-conformita-iso27001/",
    "soc-20-persone": "/soc/docs/20-persone/",
}

# Moduli del Centro guide con ``dettaglio`` che possono restare senza guida d'uso
# nell'assistente: slug → motivo. Oggi nessuno.
_CENTRO_SENZA_GUIDA_USO: dict[str, str] = {}


class RegistroGuideTests(SimpleTestCase):
    def test_gli_slug_sono_unici(self):
        slugs = [g.slug for g in guide_portale.guide()]
        doppi = sorted({s for s in slugs if slugs.count(s) > 1})
        self.assertEqual(doppi, [])

    def test_le_guide_nuove_hanno_indirizzo_e_testo(self):
        from django.urls import resolve

        registro = {g.slug: g for g in guide_portale.guide()}
        sezioni = guide_portale.sezioni()
        for slug, atteso in _GUIDE_NUOVE.items():
            with self.subTest(guida=slug):
                self.assertIn(slug, registro)
                guida = registro[slug]
                self.assertFalse(guida.solo_admin)
                self.assertTrue(guida.parole.strip())
                self.assertEqual(guida.url(), atteso)
                resolve(atteso.split("?", 1)[0])  # Resolver404 se la rotta non esiste
                self.assertTrue(all(path.exists() for path in guida.file()) and guida.file())
                della_guida = [s for s in sezioni if s.slug == slug]
                self.assertTrue(della_guida, "nessuna sezione indicizzata")
                for sezione in della_guida:
                    self.assertEqual(sezione.url, atteso)
                    self.assertTrue(sezione.titolo.strip())
                    self.assertGreaterEqual(len(sezione.testo.strip()), 40)
                    # Niente HTML o sintassi di template rimasti dalla conversione.
                    self.assertNotRegex(sezione.testo, r"</[a-zA-Z]+>|{%|{{")

    def test_i_miei_report_parte_dal_primo_capitolo(self):
        sezioni = [s for s in guide_portale.sezioni() if s.slug == "miei-report"]
        self.assertEqual(sezioni[0].titolo, "A cosa serve")
        self.assertFalse(any("Torna a" in s.testo for s in sezioni))

    def test_ogni_modulo_del_centro_guide_ha_una_guida_d_uso(self):
        """Regressione: un modulo con ``dettaglio`` perdeva il «Come si usa» anche se la
        guida di dettaglio non era nel registro (contatori, presenti, produzione,
        scadenzario, smo): l'assistente non leggeva nessun testo d'uso."""
        from core import guide_moduli

        per_tutti = [g for g in guide_portale.guide() if not g.solo_admin]
        indirizzi = {g.url() for g in per_tutti}
        slugs = {g.slug for g in per_tutti}
        con_dettaglio = [g for g in guide_moduli.tutte() if g["dettaglio"] and not g["solo_admin"]]
        self.assertTrue(con_dettaglio)
        scoperti = []
        for guida in con_dettaglio:
            dettaglio = set()
            for _etichetta, nome, *query in guida["dettaglio"]:
                try:
                    dettaglio.add(guide_portale._url_dettaglio(nome, query[0] if query else ""))
                except Exception:
                    continue
            centro = "centro-" + guida["slug"].replace("_", "-")
            if not (dettaglio & indirizzi) and centro not in slugs:
                scoperti.append(guida["slug"])
        self.assertEqual(sorted(set(scoperti) - set(_CENTRO_SENZA_GUIDA_USO)), [])
        # Un'eccezione che non serve più va tolta dall'elenco.
        self.assertEqual(sorted(set(_CENTRO_SENZA_GUIDA_USO) - set(scoperti)), [])

    def test_le_guide_d_uso_dei_moduli_scoperti_hanno_testo(self):
        con_testo = {s.slug for s in guide_portale.sezioni()}
        for slug in ("contatori", "presenti", "produzione", "scadenzario", "smo"):
            self.assertIn(slug, con_testo)

    def test_dettaglio_non_registrato_lascia_il_come_si_usa(self):
        # Senza guide di dettaglio nel registro nessun modulo è «coperto»: il Centro
        # guide dà il suo «Come si usa» invece di lasciare il modulo senza testo.
        guide_portale._moduli_centro_coperti.cache_clear()
        self.addCleanup(guide_portale._moduli_centro_coperti.cache_clear)
        with patch.object(guide_portale, "_guide_dettaglio", return_value=[]):
            slugs = {g.slug for g in guide_portale.guide()}
        self.assertIn("centro-contatori", slugs)
        self.assertIn("centro-timbri", slugs)
        guide_portale._moduli_centro_coperti.cache_clear()
        # Con il registro vero la guida completa sostituisce la sintesi.
        slugs = {g.slug for g in guide_portale.guide()}
        self.assertIn("contatori", slugs)
        self.assertNotIn("centro-contatori", slugs)


@override_settings(**_RAG_ONLY_GUIDES)
class GuideRetrievalTests(TestCase):
    def setUp(self):
        clear_knowledge_cache()

    def tearDown(self):
        clear_knowledge_cache()

    def test_senza_guide_consentite_nessuna_guida(self):
        ctx = build_knowledge_context("come inserisco un nuovo timbro?")
        self.assertFalse(any(s.startswith("guida:") for s in ctx.sources))

    def test_domanda_sul_timbro_porta_la_guida_timbri_in_testa(self):
        ctx = build_knowledge_context("come posso inserire un nuovo timbro?", allowed_guides=_tutte())
        self.assertTrue(ctx.sources[0].startswith("guida:timbri#"))
        self.assertIn("/timbri/?guida=1", ctx.text)

    def test_gate_acl_esclude_le_guide_non_consentite(self):
        ctx = build_knowledge_context(
            "come posso inserire un nuovo timbro?", allowed_guides=frozenset({"anomalie"})
        )
        self.assertFalse(any(s.startswith("guida:timbri") for s in ctx.sources))

    def test_tool_di_dati_live_passano_solo_le_guide_e_solo_per_il_come_si_fa(self):
        come = _knowledge_for_chat(
            "come aggiungo una firma al dipendente?",
            runtime_context="DATI LIVE PORTALE - TICKET",
            runtime_sources=("tool:tickets:riepilogo",),
            allow_specifiche=False, allow_procedure=False, allowed_guides=_tutte(),
        )
        self.assertEqual(come.knowledge_text, "")
        self.assertIn("Registro Timbri", come.guide_text)
        self.assertLessEqual(len(come.sources), 2)

        dati = _knowledge_for_chat(
            "quanti ticket ho?",
            runtime_context="DATI LIVE PORTALE - TICKET",
            runtime_sources=("tool:tickets:riepilogo",),
            allow_specifiche=False, allow_procedure=False, allowed_guides=_tutte(),
        )
        self.assertEqual((dati.knowledge_text, dati.guide_text, dati.sources), ("", "", ()))

    def test_catalogo_moduli_non_toglie_la_conoscenza(self):
        nav = _knowledge_for_chat(
            "dove trovo il modulo per inserire un timbro?",
            runtime_context="DATI LIVE PORTALE - MODULI DISPONIBILI",
            runtime_sources=("tool:portale:moduli",),
            allow_specifiche=False, allow_procedure=False, allowed_guides=_tutte(),
        )
        self.assertIn("Registro Timbri", nav.knowledge_text)

    def test_domanda_di_seguito_usa_il_turno_precedente(self):
        history = [
            {"role": "user", "content": "come posso inserire un nuovo timbro?"},
            {"role": "assistant", "content": "..."},
        ]
        query = _retrieval_query("ok dammi le indicazioni su come inserirlo nel modulo", history)
        self.assertIn("timbro", query)
        # Una domanda nuova che nomina il suo modulo non eredita il turno precedente.
        self.assertEqual(
            _retrieval_query("come stampo le etichette QR degli asset?", history),
            "come stampo le etichette QR degli asset?",
        )


class GroundingMessagesTests(SimpleTestCase):
    def test_regole_e_guida_nel_payload(self):
        messages = build_ollama_messages(
            "come faccio?", runtime_context="DATI LIVE X", guide_context="Guida Y"
        )
        contents = [m["content"] for m in messages if m["role"] == "system"]
        self.assertIn(_GROUNDING_RULES, contents[0])
        self.assertTrue(any("GUIDA D'USO DEL MODULO" in c and "Guida Y" in c for c in contents))


class GuideConsentiteTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("guide-acl", password="x")

    def test_senza_request_nessuna_guida(self):
        self.assertEqual(guide_portale.guide_consentite(None), frozenset())

    def test_superuser_tutte(self):
        admin = get_user_model().objects.create_superuser("guide-admin", password="x")
        request = SimpleNamespace(user=admin)
        self.assertEqual(guide_portale.guide_consentite(request), _tutte())

    def test_decide_l_acl_della_pagina_guida(self):
        request = SimpleNamespace(user=self.user, legacy_user=object())

        def _decisione(*, path, **kwargs):
            return {"allowed": path.rstrip("/") == "/timbri"}

        with patch("core.legacy_utils.legacy_auth_enabled", return_value=True), patch(
            "core.middleware.legacy_auth_enabled", return_value=True
        ), patch("core.middleware.resolve_acl_access", side_effect=_decisione):
            consentite = guide_portale.guide_consentite(request)
        from core.middleware import is_acl_shared_path

        # Le pagine condivise (Centro guide, guida della home e dell'assistente) sono
        # aperte a chi ha fatto l'accesso, come nel middleware; le parti per
        # amministratori restano fuori per un utente normale.
        condivise = {
            g.slug for g in guide_portale.guide()
            if not g.solo_admin and is_acl_shared_path(g.url().split("?", 1)[0])
        }
        self.assertIn("centro-assenze", condivise)
        self.assertEqual(consentite, frozenset({"timbri"} | condivise))
        self.assertFalse(any(slug.endswith("-admin") or slug == "centro-emergenza" for slug in consentite))


class TicketPeriodoTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "ticket-periodo", email="ticket-periodo@example.local", password="x"
        )

    def _ticket(self, titolo, stato, giorni_fa=0, richiedente=None):
        from tickets.models import PrioritaTicket, Ticket, TipoTicket

        ticket = Ticket.objects.create(
            tipo=TipoTicket.IT,
            titolo=titolo,
            descrizione="sintetico",
            categoria="RETE",
            priorita=PrioritaTicket.MEDIA,
            stato=stato,
            richiedente_nome=richiedente or self.user.username,
            richiedente_email="" if richiedente else self.user.email,
        )
        if giorni_fa:
            Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now() - timedelta(days=giorni_fa))
        return ticket

    def test_quanti_ticket_ho_aperto_questo_mese(self):
        from tickets.models import StatoTicket

        oggi = timezone.localdate()
        self._ticket("Chiuso del mese", StatoTicket.CHIUSO)
        self._ticket("Aperto del mese", StatoTicket.APERTA)
        self._ticket("Vecchio", StatoTicket.APERTA, giorni_fa=oggi.day + 40)
        self._ticket("Di un altro", StatoTicket.APERTA, richiedente="Altro Utente")
        request = SimpleNamespace(user=self.user, path="/assistente-ai/")

        # Anche chi gestisce la coda: «ho aperto» resta l'ambito personale.
        with patch("tickets.views._can_manage_tickets", return_value=True), patch(
            "ai_assistant.tools.get_legacy_user", return_value=None
        ):
            context = build_runtime_context(request, "Quanti ticket ho aperto questo mese?")

        self.assertIn("tool:tickets:riepilogo", context.sources)
        self.assertIn("RISPOSTA DIRETTA: Hai aperto 2 ticket in questo mese", context.text)
        self.assertIn("Chiuso del mese", context.text)
        self.assertNotIn("Vecchio", context.text)
        self.assertNotIn("Di un altro", context.text)
