from __future__ import annotations

from django import template
from django.utils.html import format_html

from core.icon_utils import (
    icon_looks_like_image,
    icon_text_or_fallback,
    render_semantic_icon,
    resolve_icon_src,
    resolve_semantic_icon_name,
)


register = template.Library()


@register.simple_tag
def render_icon(value, fallback: str = "", img_class: str = "ui-icon-img"):
    if icon_looks_like_image(value):
        src = resolve_icon_src(value)
        if src:
            return format_html('<img src="{}" alt="" class="{}" loading="lazy">', src, img_class)
    semantic_icon = resolve_semantic_icon_name(value, fallback)
    if semantic_icon:
        return render_semantic_icon(semantic_icon)
    return format_html("{}", icon_text_or_fallback(value, fallback))


@register.simple_tag
def icona_copertina(nome, classe: str = "cop-ico"):
    """Pittogramma scelto per la copertina di una libreria (vedi ``core.copertine_librerie.ICONE``)."""
    from core.copertine_librerie import svg_icona

    return svg_icona(nome, classe)


# Pittogramma di riserva sulle copertine di Sapere, per tipo di voce.
ICONA_SAPERE_PER_TIPO = {"file": "file-text", "url": "globe", "internal": "layers"}


@register.simple_tag
def icona_sapere(valore="", riserva: str = "book-open", classe: str = "hs-cover-ico"):
    """Icona della copertina di Sapere: quella della categoria (pittogramma, alias o emoji), altrimenti ``riserva``.

    ``riserva`` può essere un nome di pittogramma o un tipo di voce (``file``, ``url``, ``internal``).
    """
    from core.copertine_librerie import svg_icona

    testo = str(valore or "").strip()
    if testo:
        svg = svg_icona(testo, classe)
        if svg:
            return svg
        nome = resolve_semantic_icon_name(testo)
        if nome:
            return render_semantic_icon(nome, classe)
        if len(testo) <= 4 and not testo.isascii():  # emoji
            return format_html('<span class="{} hs-cover-emoji">{}</span>', classe, testo)
    riserva = ICONA_SAPERE_PER_TIPO.get(riserva, riserva) or "book-open"
    return svg_icona(riserva, classe) or render_semantic_icon(riserva, classe) or svg_icona("book-open", classe)
