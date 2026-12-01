"""Dichiarazione del modulo SMO nel sistema dei permessi (core.permessi)."""
from core.permessi.registro import ModuloPermessi, registra_modulo

registra_modulo(ModuloPermessi(
    chiave='smo',
    capacita_forzate=(
        ('smo.schede.view', 'lettura'),
        ('smo.schede.create', 'modifica'),
        ('smo.schede.esegui', 'modifica'),
        ('smo.schede.verifica', 'approvazione'),
        ('smo.impostazioni.manage', 'amministrazione'),
    ),
    nome='SMO - Schede modifica lavorazione',
    descrizione='Schede modifica lavorazione (MOD.003): redazione, esecuzione CAM, verifica CQU, report.',
    area='Produzione',
    app='smo',
    moduli_acl=('smo',),
))
