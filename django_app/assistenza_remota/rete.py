"""Da dove arriva la richiesta: rete dei PC o VPN, mai Entra Application Proxy.

Il connettore di Entra sta in LAN e usa il suo IP, quindi «IP interno» non basta. Il criterio è doppio:

1. l'IP vero del client sta nelle reti dei PC e della VPN (``ASSISTENZA_REMOTA_RETI``);
2. non è un connettore di Entra né il server del portale (``ASSISTENZA_REMOTA_PROXY_IPS``).

Con uno dei due elenchi vuoto o scritto male si resta chiusi. Host e intestazioni tipiche di Entra sono un
rifiuto in più, mai un motivo per ammettere: ``hub.costruzioninovicrom.it`` è lo stesso nome dentro e fuori.
"""
from __future__ import annotations

import ipaddress
import logging

from django.conf import settings

from core.net import client_ip

logger = logging.getLogger(__name__)

_INTESTAZIONI_PROXY = ("HTTP_X_MS_PROXY", "HTTP_X_MS_CLIENT_PRINCIPAL_NAME")


def _reti(nome: str) -> list | None:
    """Reti dell'impostazione; ``None`` se manca o contiene una voce non valida."""
    voci = [str(v).strip() for v in (getattr(settings, nome, None) or []) if str(v).strip()]
    if not voci:
        return None
    try:
        return [ipaddress.ip_network(v, strict=False) for v in voci]
    except ValueError:
        logger.error("%s contiene una voce non valida: assistenza remota chiusa", nome)
        return None


def rete_ammessa(request) -> bool:
    ammesse, proxy = _reti("ASSISTENZA_REMOTA_RETI"), _reti("ASSISTENZA_REMOTA_PROXY_IPS")
    if ammesse is None or proxy is None:
        return False
    if any(request.META.get(nome) for nome in _INTESTAZIONI_PROXY):
        return False
    try:
        ip = ipaddress.ip_address(client_ip(request) or "")
    except ValueError:
        return False
    # Loopback: IIS non sta passando l'IP vero, quindi non sappiamo chi chiama.
    if ip.is_loopback or any(ip in rete for rete in proxy):
        return False
    from twofa.utils import is_external_entrypoint

    if is_external_entrypoint(request, str(ip)):
        return False
    return any(ip in rete for rete in ammesse)
