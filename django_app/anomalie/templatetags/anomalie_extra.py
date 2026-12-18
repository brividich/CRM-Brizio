from django import template

from anomalie.codice import codice_anomalia, etichetta_op

register = template.Library()


@register.filter(name="codice_anomalia")
def codice_anomalia_filter(value):
    """``{{ a.id|codice_anomalia }}`` → ``AN-00123``."""
    return codice_anomalia(value)


@register.filter(name="etichetta_op")
def etichetta_op_filter(value):
    """``{{ op_id|etichetta_op }}``: «OP» davanti solo se il numero non ha già la causale."""
    return etichetta_op(value)
