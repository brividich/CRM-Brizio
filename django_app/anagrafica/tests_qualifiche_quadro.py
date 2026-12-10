"""«Non richiesta oggi» con il motivo e pagina «Qualifiche e abilitazioni» (n.53, 10/12/2026). Dati sintetici."""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import DipendenteAnagraficaAziendale, DipendenteQualifica, TipoQualifica
from .services import qualifiche_quadro as qq
from .tests import _ensure_anagrafica_table, _ensure_utenti_table
from .tests_qualifiche_non_richieste import richiedi


class QualificheQuadroTests(TestCase):
    def setUp(self):
        _ensure_anagrafica_table()
        _ensure_utenti_table()
        with connection.cursor() as cur:
            cur.execute("DELETE FROM anagrafica_dipendenti")
            cur.execute("INSERT INTO anagrafica_dipendenti (id, nome, cognome, reparto, attivo) VALUES "
                        "(901, 'Uno', 'Sintetico', 'Prova', 1), (902, 'Due', 'Sintetico', 'Prova', 1), "
                        "(903, 'Tre', 'Sintetico', 'Altro', 1)")
        self.client.force_login(get_user_model().objects.create_superuser("qqd", "qqd@example.invalid", "x"))
        self.oggi = timezone.localdate()
        for lid in (901, 902, 903):
            DipendenteAnagraficaAziendale.objects.create(legacy_anagrafica_id=lid)
        self.preposto = TipoQualifica.objects.create(nome="Preposto sintetico", categoria="SICUREZZA", durata_mesi=60)
        self.libero = TipoQualifica.objects.create(nome="Patentino senza regola", categoria="ALTRO", durata_mesi=60)
        scaduta = self.oggi - timedelta(days=5)
        for lid in (901, 902):
            DipendenteQualifica.objects.create(legacy_anagrafica_id=lid, tipo=self.preposto,
                                               data_conseguimento=date(2019, 1, 1), data_scadenza=scaduta)
        DipendenteQualifica.objects.create(legacy_anagrafica_id=903, tipo=self.libero,
                                           data_conseguimento=date(2019, 1, 1), data_scadenza=scaduta)
        richiedi(901, self.preposto)
        self.chiuso = self.oggi - timedelta(days=30)
        richiedi(902, self.preposto, data_fine=self.chiuso)

    def test_tre_motivi(self):
        motivi = qq.motivo_non_richiesta({(902, self.preposto.pk), (903, self.libero.pk)}, oggi=self.oggi)
        self.assertEqual(motivi[(902, self.preposto.pk)]["codice"], qq.RUOLO_LASCIATO)
        self.assertIn(f"chiuso il {self.chiuso:%d/%m/%Y}", motivi[(902, self.preposto.pk)]["dettaglio"])
        self.assertEqual(motivi[(903, self.libero.pk)]["codice"], qq.SENZA_REGOLA)
        DipendenteAnagraficaAziendale.objects.filter(legacy_anagrafica_id=903).update(
            data_cessazione=self.oggi - timedelta(days=2))
        motivi = qq.motivo_non_richiesta({(903, self.libero.pk)}, oggi=self.oggi)
        self.assertEqual(motivi[(903, self.libero.pk)]["codice"], qq.CESSATO)

    def test_regole_per_tipo(self):
        regole = qq.regole_per_tipo()
        self.assertIn(self.preposto.pk, regole)
        self.assertNotIn(self.libero.pk, regole)

    def test_scadenzario_e_scheda_dicono_il_motivo(self):
        r = self.client.get(reverse("anagrafica:qualifiche_scadenzario"), {"stato": "non_richiesta"})
        motivi = {v["legacy_id"]: v["motivo"]["codice"] for v in r.context["voci"]}
        self.assertEqual(motivi, {902: qq.RUOLO_LASCIATO, 903: qq.SENZA_REGOLA})
        self.assertContains(r, "Nessuna regola «Serve a»")
        self.assertContains(r, "Ruolo lasciato")
        r = self.client.get(reverse("anagrafica:dipendente_detail", args=[903]))
        self.assertContains(r, "non richiesta oggi: nessuna regola «serve a»")
        r = self.client.get(reverse("anagrafica:tipo_qualifica_detail", args=[self.preposto.pk]))
        self.assertContains(r, "Ruolo lasciato")

    def test_pagina_quadro(self):
        url = reverse("anagrafica:qualifiche_quadro")
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        righe = {p["id"]: p for p in r.context["righe"]}
        self.assertEqual(set(righe), {901, 902, 903})
        self.assertEqual([q["stato"] for q in righe[901]["requisiti"]], [qq.SCADUTA])
        self.assertEqual(righe[902]["requisiti"], [])
        self.assertEqual(righe[902]["qualifiche"][0]["stato"], qq.NON_RICHIESTA)
        self.assertEqual(r.context["conta"]["da_sistemare"], 1)
        self.assertEqual(r.context["conta"]["non_richieste"], 2)
        self.assertContains(r, "Qualifiche e abilitazioni")
        r = self.client.get(url, {"vedi": "non_richieste", "reparto": "Prova"})
        self.assertEqual([p["id"] for p in r.context["righe"]], [902])
        r = self.client.get(url, {"persona": "903"})
        self.assertEqual([p["id"] for p in r.context["righe"]], [903])
        r = self.client.get(url, {"q": "uno"})
        self.assertEqual([p["id"] for p in r.context["righe"]], [901])

    def test_export_quadro(self):
        from django.test import RequestFactory

        from .exports import EXPORT_SPECS

        spec = EXPORT_SPECS["qualifiche_quadro"]

        req = RequestFactory().get("/", {"reparto": "Prova"})
        req.user = get_user_model().objects.get(username="qqd")
        righe = spec.dataset(req, "filtered")
        fonti = {(r["persona"], r["fonte"]) for r in righe}
        self.assertIn(("SINTETICO UNO", "Requisito di oggi"), {(p.upper(), f) for p, f in fonti})
        self.assertTrue(any(r["note"].startswith("Ruolo lasciato") for r in righe))

    def test_avviso_tipi_senza_regola(self):
        tipi = qq.tipi_senza_regola()
        self.assertEqual([(t.pk, t.n_persone) for t in tipi], [(self.libero.pk, 1)])
        r = self.client.get(reverse("anagrafica:qualifiche_quadro"))
        self.assertContains(r, "1 tipo di qualifica non ha nessuna regola «Serve a»")
        self.assertContains(r, f"{self.libero.pk}/#tq-serve-a")
        r = self.client.get(reverse("anagrafica:qualifiche_scadenzario"))
        self.assertContains(r, "Patentino senza regola</a> · 1 persona")

    def test_export_scadenzario_ha_il_motivo(self):
        from django.test import RequestFactory

        from .exports import EXPORT_SPECS

        spec = EXPORT_SPECS["qualifiche_scadenzario"]
        req = RequestFactory().get("/", {"stato": "non_richiesta"})
        req.user = get_user_model().objects.get(username="qqd")
        motivi = {r["motivo_nr"].split(" (")[0].split(":")[0] for r in spec.dataset(req, "filtered")}
        self.assertTrue(any(m.startswith("Nessuna regola") for m in motivi), motivi)
        self.assertTrue(any(m.startswith("Ruolo lasciato") for m in motivi), motivi)


class PagineConMenuEsportaTests(SimpleTestCase):
    """Il menu «Esporta» (_export_menu.html) ha classi e icona in formazione_design.css: senza il foglio l'SVG
    non ha misura e riempie la testata (Qualifiche e abilitazioni, 10/12/2026)."""

    def test_ogni_pagina_col_menu_esporta_carica_formazione_design(self):
        pagine = Path(__file__).resolve().parent / "templates" / "anagrafica" / "pages"
        senza = [f.name for f in pagine.glob("*.html")
                 if "_export_menu.html" in (t := f.read_text(encoding="utf-8")) and "formazione_design.css" not in t]
        self.assertEqual(senza, [])
