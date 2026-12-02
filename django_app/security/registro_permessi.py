"""Dichiarazione del modulo nel sistema dei permessi (core.permessi).

Vedi docs/ai/PERMESSI_RUOLI.md: azioni, permessi di pagina collegati e
proprietario dei record per la visibilita' «propri / team / tutti».

Azione propria «registro_accessi»: consultare il Registro accessi (app registro_log, pagine
/soc/registro-log/). Separata dalla lettura del SOC (minimo privilegio, GDPR art. 25): accende solo
il permesso di pagina ``security.registro_accessi.view``, che non accendono «vedere» ne' «vede tutto».
Chi configura il SOC la ha implicitamente (``registro_log/permessi.py``).
"""
from core.permessi.registro import ModuloPermessi, registra_modulo

registra_modulo(ModuloPermessi(
    chiave='soc',
    nome='Security Center (SOC)',
    descrizione='Alert, casi, incidenti NIS2/GDPR, backup, report periodico.',
    area='IT',
    app='security',
    moduli_acl=('security',),
    azioni_extra=(('registro_accessi', 'Consultare il registro accessi'),),
    pagine_azioni=(('registro_accessi', ('security.registro_accessi.view',)),),
    domini_ai=('soc',),
))
