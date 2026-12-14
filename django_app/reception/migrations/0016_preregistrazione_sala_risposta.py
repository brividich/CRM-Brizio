from django.db import migrations, models


class Migration(migrations.Migration):
    # Colonne nullable: il codice vecchio che inserisce pre-registrazioni senza questi campi continua a funzionare.

    dependencies = [
        ("reception", "0015_annuncia_invito_acl"),
    ]

    operations = [
        migrations.AddField(
            model_name="preregistrazione",
            name="sala_risposta",
            field=models.CharField(blank=True, max_length=24, null=True),
        ),
        migrations.AddField(
            model_name="preregistrazione",
            name="sala_risposta_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
