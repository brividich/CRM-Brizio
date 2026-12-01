"""Dichiarazione del modulo SMO nel sistema dei permessi (core.permessi)."""
from core.permessi.registro import ModuloPermessi, registra_modulo

registra_modulo(ModuloPermessi(
    chiave='smo',
    capacita_forzate=(
        ('smo.schede.view', 'lettura'),
        ('smo.impostazioni.manage', 'amministrazione'),
    ),
    nome='SMO - Schede modifica lavorazione',
    descrizione=("Schede modifica lavorazione (MOD.003): redazione, esecuzione, verifica CQU con firma dal "
                 "Registro timbri; chi firma lo decide il ruolo dell'anagrafica."),
    area='Produzione',
    app='smo',
    moduli_acl=('smo',),
))
