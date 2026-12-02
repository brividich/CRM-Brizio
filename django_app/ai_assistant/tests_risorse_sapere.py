"""Risorse e cataloghi «Sapere» nell'indice dell'assistente e nella ricerca globale."""
from __future__ import annotations

import io
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from ai_assistant import risorse_rag, services
from core.models import Catalogo, CatalogoRoleAccess, CatalogoVoce, HubLink, HubLinkCategory, HubLinkRoleAccess
from core.sapere import Identita


def _ident(role_id=7, is_admin=False):
    return Identita(role_id=role_id, is_admin=is_admin, guide_admin=is_admin)


class _FileFinto:
    def __init__(self, dati: bytes, name: str):
        self._dati, self.name = dati, name

    def __bool__(self):
        return True

    @contextmanager
    def open(self, _mode="rb"):
        yield io.BytesIO(self._dati)


class RisorseSapereTests(TestCase):
    def setUp(self):
        self.self_help = HubLinkCategory.objects.create(
            name="Guide IT", slug="guide-it", sezione=HubLinkCategory.SEZIONE_SELF_HELP)
        self.vpn = HubLink.objects.create(
            category=self.self_help, kind=HubLink.KIND_URL, title="Configurare la VPN",
            description="Passi per collegarsi da casa", url="https://esempio.invalid/vpn")
        self.riservata = HubLink.objects.create(
            category=self.self_help, kind=HubLink.KIND_URL, title="Manuale firewall riservato",
            url="https://esempio.invalid/fw")
        HubLinkRoleAccess.objects.create(link=self.riservata, legacy_role_id=99)
        self.catalogo = Catalogo.objects.create(titolo="Benvenuto in azienda", slug="benvenuto",
                                                descrizione="Percorso per i nuovi assunti")
        CatalogoVoce.objects.create(catalogo=self.catalogo, tipo=CatalogoVoce.TIPO_COLLEGAMENTO,
                                    url="/timbri/", titolo="Timbrature", descrizione="Come si timbra")
        self.chiuso = Catalogo.objects.create(titolo="Catalogo preposti", slug="preposti")
        CatalogoRoleAccess.objects.create(catalogo=self.chiuso, legacy_role_id=99)
        self.user = get_user_model().objects.create_user("lettore", password="x")
        self.request = RequestFactory().get("/")
        self.request.user = self.user

    def test_indice_contiene_risorse_e_cataloghi_con_link(self):
        chunks = services._load_risorse_chunks()
        fonti = {c.source for c in chunks}
        self.assertIn(f"risorsa:{self.vpn.pk}", fonti)
        self.assertIn(f"catalogo:{self.catalogo.pk}", fonti)
        vpn = next(c for c in chunks if c.source == f"risorsa:{self.vpn.pk}")
        self.assertIn("Risorse self-help", vpn.content)
        self.assertIn("collegarsi da casa", vpn.content)
        cat = next(c for c in chunks if c.source == f"catalogo:{self.catalogo.pk}")
        self.assertIn("Apri nel portale: /sapere/benvenuto/", cat.content)
        self.assertIn("Timbrature", cat.content)

    def test_testo_dei_documenti_caricati(self):
        link = SimpleNamespace(pk=1, file=_FileFinto(b"Reset password: premi Password dimenticata", "x.txt"),
                               original_filename="istruzioni.txt", file_size=40)
        self.assertIn("Password dimenticata", risorse_rag._testo_file(link))
        link.file_size = 10**9
        self.assertEqual(risorse_rag._testo_file(link), "")  # troppo grande: solo metadati

    def test_permessi_per_ruolo(self):
        with patch("core.sapere.identita", return_value=_ident(role_id=7)):
            chiavi = risorse_rag.consentite(self.request)
        self.assertIn(f"risorsa:{self.vpn.pk}", chiavi)
        self.assertNotIn(f"risorsa:{self.riservata.pk}", chiavi)
        self.assertIn(f"catalogo:{self.catalogo.pk}", chiavi)
        self.assertNotIn(f"catalogo:{self.chiuso.pk}", chiavi)
        with patch("core.sapere.identita", return_value=_ident(role_id=99)):
            self.assertIn(f"risorsa:{self.riservata.pk}", risorse_rag.consentite(self.request))
        self.assertEqual(risorse_rag.consentite(None), frozenset())
        # Fail-closed: senza chiavi le fonti Sapere non passano, le altre sì.
        self.assertFalse(risorse_rag.chunk_consentito(f"risorsa:{self.vpn.pk}", None))
        self.assertTrue(risorse_rag.chunk_consentito("glossario:x", None))

    def test_cerca_documenti_filtra_e_porta_al_link(self):
        prima = dict(services._KNOWLEDGE_CACHE)
        services._KNOWLEDGE_CACHE["index"] = services._build_index(services._load_risorse_chunks())
        try:
            stato, res = services.cerca_documenti("timbrature nuovi assunti",
                                                  allowed_risorse=frozenset({f"catalogo:{self.catalogo.pk}"}))
            self.assertEqual(stato, "pronto")
            self.assertEqual(res[0]["tipo"], "Catalogo Sapere")
            self.assertEqual(res[0]["url"], "/sapere/benvenuto/")
            _, res = services.cerca_documenti("manuale firewall", allowed_risorse=frozenset())
            self.assertEqual(res, [])
        finally:
            services._KNOWLEDGE_CACHE.clear()
            services._KNOWLEDGE_CACHE.update(prima)

    def test_contesto_chat_rispetta_i_permessi(self):
        indice = services._build_index(services._load_risorse_chunks())
        with patch.object(services, "_load_knowledge_index", return_value=indice):
            negato = services.build_knowledge_context("manuale firewall riservato", allowed_risorse=frozenset())
            ammesso = services.build_knowledge_context(
                "manuale firewall riservato", allowed_risorse=frozenset({f"risorsa:{self.riservata.pk}"}))
        self.assertEqual(negato.text, "")
        self.assertIn("firewall", ammesso.text.lower())

    def test_dispense_dei_corsi_nell_indice(self):
        corso = SimpleNamespace(pk=5, codice="F-12", titolo="Carrelli elevatori")
        att = SimpleNamespace(pk=31, corso=corso, nome_visibile="Manuale carrellista", tipo="MATERIALE",
                              testo="Prima di sollevare il carico controlla le forche.")
        with patch("anagrafica.services.dispense.base", return_value=[att]):
            chunks = risorse_rag._chunks_dispense(
                lambda source, title, testa, corpo: [SimpleNamespace(source=source, content=f"{testa}\n{corpo}")], 1000)
        self.assertEqual(chunks[0].source, "dispensa:31")
        self.assertIn("controlla le forche", chunks[0].content)
        self.assertIn("Apri nel portale: /anagrafica/formazione/corsi-online/dispense/corso/5/", chunks[0].content)
        self.assertFalse(risorse_rag.chunk_consentito("dispensa:31", frozenset({"dispensa:7"})))

    def test_ricerca_globale_trova_risorse_e_cataloghi_visibili(self):
        from core.views import _cerca_sapere

        with patch("core.sapere.identita", return_value=_ident(role_id=7)):
            vpn = _cerca_sapere(self.request, "vpn")
            fw = _cerca_sapere(self.request, "firewall")
            cat = _cerca_sapere(self.request, "timbrature")
            chiuso = _cerca_sapere(self.request, "preposti")
        self.assertEqual([r["label"] for r in vpn], ["Configurare la VPN"])
        self.assertEqual(vpn[0]["tipo"], "sapere")
        self.assertIn("Risorse self-help", vpn[0]["sub"])
        self.assertEqual(fw, [])
        self.assertEqual([r["url"] for r in cat], ["/sapere/benvenuto/"])
        self.assertEqual(chiuso, [])


class ModelliReportTests(TestCase):
    """Modelli della Reportistica: trovati da Ctrl+K e dall'assistente, solo con «Reportistica - Consultare»."""

    def setUp(self):
        from anagrafica.models import ReportModello

        self.modello = ReportModello.objects.create(
            nome="Titoli di studio", titolo_documento="Titoli di studio del personale",
            descrizione="Livelli e indirizzi dei titoli per reparto")
        ReportModello.objects.create(nome="Vecchio report spento", titolo_documento="X", is_active=False)
        self.request = RequestFactory().get("/")
        self.request.user = get_user_model().objects.create_user("lettore_report", password="x")

    def test_ricerca_globale_parole_in_qualunque_ordine_e_permesso(self):
        from core.views import _cerca_modelli_report

        with patch("anagrafica.reportistica.permessi.can_view", return_value=True):
            righe = _cerca_modelli_report(self.request, "studio titoli")
            self.assertEqual([r["label"] for r in righe], ["Titoli di studio"])
            self.assertEqual(righe[0]["url"], f"/anagrafica/reportistica/modelli/{self.modello.pk}/")
            self.assertEqual(_cerca_modelli_report(self.request, "spento"), [])
        with patch("anagrafica.reportistica.permessi.can_view", return_value=False):
            self.assertEqual(_cerca_modelli_report(self.request, "titoli"), [])

    def test_indice_assistente_con_link_e_gate(self):
        chunks = risorse_rag._chunks_report(
            lambda source, title, testa, corpo: [SimpleNamespace(source=source, content=f"{testa}\n{corpo}")])
        mio = next(c for c in chunks if c.source == f"report:{self.modello.pk}")
        self.assertNotIn("Vecchio report spento", " ".join(c.content for c in chunks))
        self.assertIn(f"Apri nel portale: /anagrafica/reportistica/modelli/{self.modello.pk}/", mio.content)
        self.assertIn("Livelli e indirizzi", mio.content)
        fonte = f"report:{self.modello.pk}#0"
        self.assertFalse(risorse_rag.chunk_consentito(fonte, None))
        self.assertFalse(risorse_rag.chunk_consentito(fonte, frozenset({"smo:*"})))
        self.assertTrue(risorse_rag.chunk_consentito(fonte, frozenset({"report:*"})))
        with patch("anagrafica.reportistica.permessi.can_view", return_value=True):
            self.assertIn("report:*", risorse_rag.consentite(self.request))
        with patch("anagrafica.reportistica.permessi.can_view", return_value=False):
            self.assertNotIn("report:*", risorse_rag.consentite(self.request))
