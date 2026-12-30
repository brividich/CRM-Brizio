from django import template
from django.conf import settings

from assistenza_remota.rete import rete_ammessa

register = template.Library()


@register.simple_tag(takes_context=True)
def assistenza_remota_visibile(context) -> bool:
    """Pulsante «Richiedi assistenza». Da collegati sempre (fuori rete spiega cosa fare), nel login solo in LAN/VPN."""
    request = context.get("request")
    if request is None or not getattr(settings, "ASSISTENZA_REMOTA_ATTIVA", False):
        return False
    if getattr(getattr(request, "user", None), "is_authenticated", False):
        return True
    return rete_ammessa(request)
