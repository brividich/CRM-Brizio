"""Titolare di un account nei template (Registro identità): ``{% load identita_tags %}``.

- ``{% identita_chip "vpn" nome %}``: nome del titolare (o «senza titolare») cliccabile, apre il pannello
  identità nel pannello laterale comune del portale (``data-preview``);
- ``{% identita_riga "vpn" nome as r %}``: la riga del registro, per usarla a mano.

Le righe di un sistema si leggono una volta sola per pagina (``render_context``), non una per riga di tabella.
"""
from django import template
from django.urls import reverse
from django.utils.html import format_html

register = template.Library()


def _indice(context, tipo):
    chiave = ("identita_tags", tipo)
    cache = context.render_context
    if chiave not in cache:
        from security.models import IdentitaAccount

        qs = IdentitaAccount.objects.select_related("fornitore", "tecnico")
        qs = qs.filter(tipo=tipo) if tipo else qs.filter(tipo__in=[IdentitaAccount.TIPO_AD, IdentitaAccount.TIPO_M365, IdentitaAccount.TIPO_VPN])
        indice = {}
        for r in qs:
            indice.setdefault(r.chiave, r)
        cache[chiave] = indice
    return cache[chiave]


def _trova(context, tipo, nome):
    from security.services.identita import norm_account

    chiave = norm_account(nome)
    if not chiave:
        return None
    indice = _indice(context, tipo or "")
    r = indice.get(chiave)
    if r is None and not tipo and "@" in chiave:
        r = indice.get(chiave.split("@", 1)[0])
    return r


@register.simple_tag(takes_context=True)
def identita_riga(context, tipo, nome):
    return _trova(context, tipo, nome)


@register.simple_tag(takes_context=True)
def identita_chip(context, tipo, nome):
    r = _trova(context, tipo, nome)
    url = reverse("security:identita_pannello")
    if r is None:
        return format_html('<a class="sec-small sec-muted" href="{}?tipo={}&amp;nome={}" data-preview="{}?tipo={}&amp;nome={}" '
                           'title="Non ancora nel Registro identità">titolare?</a>', url, tipo, nome, url, tipo, nome)
    if not r.titolare:
        return format_html('<a class="sec-badge warning" href="{}?riga={}" data-preview="{}?riga={}" title="{}">senza titolare</a>',
                           url, r.pk, url, r.pk, r.get_stato_display())
    etichetta = r.titolare_testo
    extra = " (fornitore)" if r.titolare == r.TITOLARE_FORNITORE else ""
    return format_html('<a class="sec-small" href="{}?riga={}" data-preview="{}?riga={}" title="{}: {}">{}{}</a>',
                       url, r.pk, url, r.pk, r.get_stato_display(), r.motivo, etichetta, extra)
