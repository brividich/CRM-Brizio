"""RENTRI: mail ai referenti a ogni nuovo carico (tipo = C).

Crea la regola ``rentri-carico-email-referenti``: sorgente RENTRI, inserimento,
condizione «tipo è uguale a C», mail a {referenti_rentri_email} (Referenti +
Email responsabile di Impostazioni RENTRI, letti a ogni invio). Se esiste già
una regola RENTRI di inserimento con una mail non tocca niente e lo dice.
"""
from django.db import migrations

REGOLA = "rentri-carico-email-referenti"

MAIL = {
    "to": "{referenti_rentri_email}",
    "cc": "",
    "bcc": "",
    "reply_to": "",
    "subject_template": "[RENTRI] Nuovo carico {id_registrazione} - {codice}",
    "body_text_template": (
        "È stato registrato un nuovo carico rifiuti.\r\n"
        "N. registrazione: {id_registrazione}\r\n"
        "Data: {data}\r\n"
        "Codice EER: {codice} {descrizione_eer}\r\n"
        "Quantità: {quantita} {unita}\r\n"
        "Inserito da: {inserito_da}\r\n\r\n"
        "Apri il movimento: {object_url}"
    ),
    "body_html_template": "",
    "email_type": "RENTRI",
    "fail_silently": False,
}


def applica(apps, schema_editor):
    AutomationRule = apps.get_model("automazioni", "AutomationRule")
    AutomationCondition = apps.get_model("automazioni", "AutomationCondition")
    AutomationAction = apps.get_model("automazioni", "AutomationAction")
    if AutomationRule.objects.filter(code=REGOLA).exists():
        print(f"\n  [automazioni.0045] Mail nuovo carico RENTRI: «{REGOLA}» già presente.")
        return
    esistente = AutomationRule.objects.filter(
        source_code="rentri", operation_type="insert", actions__action_type="send_email",
    ).values_list("code", flat=True).first()
    if esistente:
        print(f"\n  [automazioni.0045] Mail nuovo carico RENTRI NON creata: c'è già la regola «{esistente}».")
        return
    rule = AutomationRule.objects.create(
        code=REGOLA,
        name="Nuovo carico RENTRI - email referenti",
        description="A ogni nuovo carico (tipo C) avvisa i referenti indicati in Impostazioni RENTRI.",
        source_code="rentri",
        operation_type="insert",
        trigger_scope="all_inserts",
        is_active=True,
        is_draft=False,
    )
    AutomationCondition.objects.create(
        rule=rule, order=1, field_name="tipo", operator="equals",
        expected_value="C", value_type="string", compare_with_old=False, is_enabled=True,
    )
    AutomationAction.objects.create(
        rule=rule, order=1, action_type="send_email", is_enabled=True, config_json=MAIL,
        description="Mail ai referenti RENTRI",
    )
    print("\n  [automazioni.0045] Mail nuovo carico RENTRI creata.")


class Migration(migrations.Migration):

    dependencies = [
        ("automazioni", "0044_indice_runlog_ultima_esecuzione"),
    ]

    operations = [
        migrations.RunPython(applica, migrations.RunPython.noop),
    ]
