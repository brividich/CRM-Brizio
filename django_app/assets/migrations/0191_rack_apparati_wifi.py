"""Tipo e numero di porte degli apparati nei rack; interfacce via cavo o Wi-Fi."""
from django.db import migrations, models

# Solo SQLite (test/sviluppo): aggiungere un campo con default ricostruisce assets_asset e
# SQLite rifiuta il rename finché esistono viste che la leggono (le bi_* di dati_bi).
# Si tolgono prima e si ricreano dopo con il loro stesso SQL. SQL Server fa ALTER TABLE ADD.
_VISTE_SQLITE: list[str] = []


def _togli_viste_sqlite(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT name, sql FROM sqlite_master WHERE type = 'view'")
        righe = [(nome, sql) for nome, sql in cursor.fetchall() if nome.startswith("bi_")]
        _VISTE_SQLITE[:] = [sql for _nome, sql in righe if sql]
        for nome, _sql in righe:
            cursor.execute(f'DROP VIEW IF EXISTS "{nome}"')


def _rimetti_viste_sqlite(apps, schema_editor):
    if schema_editor.connection.vendor != "sqlite":
        return
    with schema_editor.connection.cursor() as cursor:
        for sql in _VISTE_SQLITE:
            cursor.execute(sql)
    _VISTE_SQLITE.clear()


class Migration(migrations.Migration):

    dependencies = [
        ('assets', '0190_difetti_ignorati'),
    ]

    operations = [
        migrations.RunPython(_togli_viste_sqlite, _rimetti_viste_sqlite),
        migrations.AddField(
            model_name='asset',
            name='rete_porte',
            field=models.PositiveSmallIntegerField(blank=True, help_text="Porte di un'unità. Vuoto = letto dal modello (es. 2530-48G = 48).", null=True, verbose_name='Numero di porte di rete'),
        ),
        migrations.AddField(
            model_name='asset',
            name='rete_tipo',
            field=models.CharField(blank=True, choices=[('SWITCH', 'Switch'), ('FIREWALL', 'Firewall / router'), ('STORAGE', 'SAN / NAS'), ('SERVER', 'Server'), ('ALTRO', 'Altro (UPS, videoregistratore…)')], default='', max_length=10, verbose_name='Tipo di apparato di rete'),
        ),
        migrations.AddField(
            model_name='assetendpoint',
            name='mezzo',
            field=models.CharField(choices=[('CAVO', 'Cavo (LAN)'), ('WIFI', 'Wi-Fi')], default='CAVO', max_length=5, verbose_name='Collegamento'),
        ),
        migrations.RunPython(_rimetti_viste_sqlite, _togli_viste_sqlite),
    ]
