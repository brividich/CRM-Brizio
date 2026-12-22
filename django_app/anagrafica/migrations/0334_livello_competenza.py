"""Un livello per persona e competenza (briefing 21/12/2026), al posto di uno per mansione.

I dati si copiano da ``AbilitazioneMacchinaVoce``, che resta com'è. Se la stessa competenza aveva livelli
diversi su mansioni diverse vale l'ultima valutazione dello storico; senza storico, il livello più alto.
La regola di calcolo e la soglia in uso non cambiano qui: si applicano dalla pagina «Regole», con la prova.
"""
import re

from django.db import migrations, models
import django.db.models.deletion

ORDINE = {"I": 1, "L": 2, "U": 3, "O": 4}
LIVELLI = [("I", "In formazione"), ("L", "Intermedio"), ("U", "Autonomo"), ("O", "Formatore/Esperto")]


def copia(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "VoceMacchinaCatalogo")
    Catalogo = apps.get_model("anagrafica", "CompetenzaCatalogo")
    Vecchio = apps.get_model("anagrafica", "AbilitazioneMacchinaVoce")
    Storico = apps.get_model("anagrafica", "ValutazioneCompetenzaStorico")
    Nuovo = apps.get_model("anagrafica", "LivelloCompetenza")
    # Competenze di mansione rimaste fuori dal catalogo unico: si legano per nome, come ``collega``.
    for v in Voce.objects.filter(catalogo__isnull=True, mansione__isnull=False):
        chiave = re.sub(r"\s+", " ", (v.nome or "").strip()).casefold()[:160]
        if chiave:
            cat, _ = Catalogo.objects.get_or_create(chiave=chiave, defaults={"nome": " ".join(v.nome.split())[:150]})
            Voce.objects.filter(pk=v.pk).update(catalogo_id=cat.pk)
    ultimi = {}
    for s in Storico.objects.filter(catalogo__isnull=False).order_by("valutato_il", "pk").iterator():
        ultimi[(s.legacy_anagrafica_id, s.catalogo_id)] = s
    livelli = {}
    for lid, cat, lv in (Vecchio.objects.filter(voce__catalogo__isnull=False)
                         .values_list("abilitazione__legacy_anagrafica_id", "voce__catalogo_id", "livello")):
        livelli.setdefault((lid, cat), set()).add(lv)
    nuovi = []
    for (lid, cat), valori in livelli.items():
        s = ultimi.get((lid, cat))
        livello = s.livello if s is not None and s.livello in valori else max(valori, key=lambda x: ORDINE.get(x, 0))
        nuovi.append(Nuovo(legacy_anagrafica_id=lid, catalogo_id=cat, livello=livello,
                           valutato_da=s.valutato_da if s else "", valutato_il=s.valutato_il if s else None))
    # Valutate in una sessione formativa senza che nessuna mansione le chiedesse: stavano solo nello storico.
    for (lid, cat), s in ultimi.items():
        if (lid, cat) not in livelli and s.livello and s.mansione_id is None and s.voce_id is None:
            nuovi.append(Nuovo(legacy_anagrafica_id=lid, catalogo_id=cat, livello=s.livello,
                               valutato_da=s.valutato_da, valutato_il=s.valutato_il))
    Nuovo.objects.bulk_create(nuovi, batch_size=200)


class Migration(migrations.Migration):

    dependencies = [("anagrafica", "0333_copertura_mese_report")]

    operations = [
        migrations.CreateModel(
            name="LivelloCompetenza",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("legacy_anagrafica_id", models.IntegerField(db_index=True)),
                ("livello", models.CharField(choices=LIVELLI, max_length=1)),
                ("valutato_da", models.CharField(blank=True, default="", max_length=200)),
                ("valutato_il", models.DateTimeField(blank=True, null=True)),
                ("catalogo", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="livelli",
                                               to="anagrafica.competenzacatalogo")),
            ],
            options={
                "verbose_name": "Livello sulla competenza",
                "verbose_name_plural": "Livelli sulle competenze",
                "constraints": [models.UniqueConstraint(fields=("legacy_anagrafica_id", "catalogo"),
                                                        name="skm_uniq_livello_competenza")],
            },
        ),
        migrations.AlterField(
            model_name="skillmatrixconfig", name="soglia_operativa",
            field=models.CharField(choices=LIVELLI, default="L", max_length=1,
                                   help_text="Livello minimo (≥) per contare come operativo nel pool capacità."),
        ),
        migrations.AlterField(
            model_name="skillmatrixconfig", name="regola_multivoce",
            field=models.CharField(
                choices=[("MEDIA_TETTO", "Media delle voci, mai sopra la voce bloccante più bassa"),
                         ("MIN", "Vale la competenza più bassa: 0 = I, 1 = L, 2 = U, 3 = O"),
                         ("MEDIA", "Media delle voci"), ("BLOCCANTI", "Minimo sulle sole voci bloccanti")],
                default="MIN", max_length=12,
                help_text="Come calcolare il livello della persona su una mansione con più competenze."),
        ),
        migrations.RunPython(copia, migrations.RunPython.noop),
    ]
