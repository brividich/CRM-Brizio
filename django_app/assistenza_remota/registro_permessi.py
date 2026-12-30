"""Dichiarazione del modulo nel sistema dei permessi (core.permessi)."""
from core.permessi.registro import ModuloPermessi, registra_modulo

registra_modulo(ModuloPermessi(
    chiave="assistenza_remota",
    nome="Assistenza remota",
    descrizione="Collegarsi al PC di un collega che ha chiesto aiuto. Vale solo l'eccezione data alla persona.",
    area="IT",
    app="assistenza_remota",
    moduli_acl=("assistenza_remota",),
    solo_amministratore=True,
    note="I ruoli non bastano: serve il permesso assistenza_remota.gestione dato alla persona.",
))
