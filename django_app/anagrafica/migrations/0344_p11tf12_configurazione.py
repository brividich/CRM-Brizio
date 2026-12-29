"""P11TF12: configurazione dalla MT CN 69 §9 già inserita (solo ciò che manca, nessun dato sovrascritto)."""
from decimal import Decimal

from django.db import migrations

SIGLA = "P11TF12"
PARAMETRI = [
    ("Giri mandrino", "TOLLERANZA", "giri/min", "10", None, 3),
    ("Avanzamento asse X", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Avanzamento asse Y", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Avanzamento asse Z", "TOLLERANZA", "mm/min", "15", None, 3),
    ("Pressione refrigerante interno", "MINIMO", "bar", None, "4.1", 1),
    ("Blocco macchina per mancanza refrigerante", "PROVA", "", None, None, 1),
]
RIFERIMENTI = [("MT CN 69", "Istruzione tecnica"), ("MOD.161", "Verifica della macchina"),
               ("MOD.176", "Registro utensili critici")]


def compila(apps, schema_editor):
    m = lambda nome: apps.get_model("anagrafica", nome)  # noqa: E731
    piani = list(apps.get_model("assets", "MaintenanceInterventionTemplate").objects
                 .filter(is_active=True, label__icontains=SIGLA).order_by("pk"))
    for proc in m("ProcessoQualificato").objects.filter(sezione_sigla__iexact=SIGLA):
        if not proc.frequenza_macchine_mesi:
            m("ProcessoQualificato").objects.filter(pk=proc.pk).update(frequenza_macchine_mesi=12)
        if not m("ParametroVerificaMacchina").objects.filter(processo_id=proc.pk).exists():
            for n, (nome, tipo, unita, toll, minimo, punti) in enumerate(PARAMETRI):
                m("ParametroVerificaMacchina").objects.create(
                    processo_id=proc.pk, nome=nome, tipo=tipo, unita=unita, ordine=n, punti=punti,
                    tolleranza_pct=Decimal(toll) if toll else None, valore_minimo=Decimal(minimo) if minimo else None)
        presenti = {c.strip().upper() for c in m("RiferimentoProcesso").objects.filter(processo_id=proc.pk)
                    .values_list("codice", flat=True)}
        for codice, nota in RIFERIMENTI:
            if codice not in presenti:
                m("RiferimentoProcesso").objects.create(processo_id=proc.pk, codice=codice, tipo="SPECIFICA", note=nota)
        # Un solo piano candidato = nessun dubbio; se sono di più si sceglie dalla pagina «Completa».
        if len(piani) == 1 and not m("RequisitoMacchina").objects.filter(processo_id=proc.pk).exists():
            m("RequisitoMacchina").objects.create(processo_id=proc.pk, tipo="VERIFICA_PERIODICA", piano_id=piani[0].pk,
                                                  descrizione="Qualifica annuale della macchina (MOD.161)")


class Migration(migrations.Migration):

    dependencies = [
        ("anagrafica", "0343_verifiche_macchina_prove"),
        ("assets", "0198_impianti_uniti_per_nome"),
    ]

    operations = [migrations.RunPython(compila, migrations.RunPython.noop)]
