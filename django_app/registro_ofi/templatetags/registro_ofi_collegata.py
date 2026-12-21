"""Pulsante «Porta nel Registro OFI», o il collegamento alla voce se c'è già."""
from django import template
from django.urls import reverse
from django.utils.html import format_html

register = template.Library()


@register.simple_tag(takes_context=True)
def ofi_collegata(context, fonte, pk, classe="btn btn-secondary btn-sm"):
    from core.acl_v2 import request_has_permission_code
    from gestione_specifiche.acl_bootstrap import PERM_OFI_ADD

    from registro_ofi.acl_bootstrap import PERM_OFI_VIEW
    from registro_ofi.da_modulo import voce_esistente

    request = context.get("request")
    if request is None or not str(pk).isdigit():
        return ""
    voce = voce_esistente(fonte, int(pk))
    if voce is not None:
        if not request_has_permission_code(request, PERM_OFI_VIEW):
            return ""
        return format_html('<a class="{}" href="{}">Registro OFI n. {}</a>', classe,
                           reverse("registro_ofi:dettaglio", args=[voce.pk]), voce.numero)
    if not request_has_permission_code(request, PERM_OFI_ADD):
        return ""
    return format_html('<a class="{}" href="{}?origine={}&amp;id={}">Porta nel Registro OFI</a>', classe,
                       reverse("registro_ofi:nuovo"), fonte, pk)
