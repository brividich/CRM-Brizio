"""Firma BRIZWARE (n. 112): piè di pagina, «Informazioni», riga sotto il login, piè dei PDF. Dati sintetici."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import UserOnboarding
from core.templatetags import brizware


class FirmaPortaleTests(TestCase):
    def setUp(self):
        brizware.logo.cache_clear()
        self.utente = get_user_model().objects.create_superuser("bw_admin", "bw@esempio.invalid", "sintetica")
        UserOnboarding.objects.update_or_create(user=self.utente, defaults={"completed": True})

    @override_settings(APP_VERSION="9.9.9")
    def test_piede_e_informazioni_nelle_pagine(self):
        self.client.force_login(self.utente)
        r = self.client.get(reverse("ui_prefs_page"))
        self.assertContains(r, 'class="bw-piede"')
        self.assertContains(r, "NOVICROM HUB 9.9.9")
        self.assertContains(r, 'data-hub-apri="hub-informazioni"')
        self.assertContains(r, 'id="hub-informazioni"')
        self.assertContains(r, "Progettato e sviluppato da")
        self.assertContains(r, "brizware-orizzontale-colore.svg")
        self.assertContains(r, "brizware-orizzontale-negativo.svg")
        # Il marchio delle pagine resta NOVICROM HUB: il favicon non cambia.
        self.assertNotContains(r, 'rel="icon" href="/static/core/img/brizware')

    def test_login_con_riga_e_senza_piede(self):
        r = self.client.get(reverse("login"))
        self.assertContains(r, "realizzato da")
        self.assertContains(r, 'alt="BRIZWARE"')
        self.assertNotContains(r, 'class="bw-piede"')

    def test_piede_non_in_stampa_e_non_fisso(self):
        css = (Path(settings.BASE_DIR) / "core" / "static" / "core" / "css" / "hub-regole.css").read_text(encoding="utf-8")
        self.assertIn("@media print { .bw-piede { display: none !important; } }", css)
        regola = css[css.index(".bw-piede {"):].split("}", 1)[0]
        self.assertNotIn("position", regola)

    def test_logo_chiaro_e_scuro_e_scritta_se_mancano(self):
        html = Template("{% load brizware %}{% brizware_marchio %}").render(Context())
        self.assertIn('class="bw-logo bw-logo--chiaro bw-h20" src="/static/core/img/brizware/brizware-orizzontale-colore.svg"', html)
        self.assertIn('class="bw-logo bw-logo--scuro bw-h20" src="/static/core/img/brizware/brizware-orizzontale-negativo.svg"', html)
        with mock.patch.object(brizware.finders, "find", return_value=None):
            brizware.logo.cache_clear()
            html = Template("{% load brizware %}{% brizware_marchio %}").render(Context())
        brizware.logo.cache_clear()
        self.assertIn('<strong class="bw-scritta">BRIZWARE</strong>', html)


class FirmaPdfTests(TestCase):
    def test_riga_nel_pie_di_pagina(self):
        from reportlab.pdfgen import canvas

        from core.pdf import FIRMA_PDF, PdfTheme, draw_canvas_footer

        c = canvas.Canvas(BytesIO())
        with mock.patch.object(c, "drawString", wraps=c.drawString) as scritte, \
                mock.patch.object(c, "drawImage", wraps=c.drawImage) as immagini:
            draw_canvas_footer(c, theme=PdfTheme.from_branding(), page_width=595, left_margin=51, right_margin=51,
                               baseline_y=28, page_number=1)
        self.assertEqual(FIRMA_PDF, "NOVICROM HUB · BRIZWARE")
        self.assertTrue(any(call.args[2] == "NOVICROM HUB · " for call in scritte.call_args_list))
        self.assertEqual(immagini.call_count, 1)  # logo BRIZWARE nero
