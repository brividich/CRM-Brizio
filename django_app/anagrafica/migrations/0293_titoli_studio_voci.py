"""Elenco unico dei titoli di studio (n.60, 10/12/2026): voci iniziali e permesso della pagina.

- Voci: una «indirizzo non indicato» per livello, più le coppie livello + indirizzo del catalogo
  delle regole (``services/titoli_studio._REGOLE``, copiato qui com'era oggi; a ciclo unico
  solo Giurisprudenza). Nessun dato di
  persona: i titoli delle persone si abbinano dalla pagina, con prova a secco e foto.
- Rotta ``anagrafica:titoli_studio``: permesso copiato dalle Impostazioni dell'anagrafica.
Idempotente.
"""
from django.db import migrations

VOCI = (
    ('PRIMO_GRADO', ''),
    ('QUALIFICA', ''),
    ('SECONDO_GRADO', ''),
    ('LAUREA', ''),
    ('LAUREA_TRIENNALE', ''),
    ('LAUREA_MAGISTRALE', ''),
    ('LAUREA_CICLO_UNICO', ''),
    ('LAUREA', 'Ingegneria meccanica'),
    ('LAUREA_TRIENNALE', 'Ingegneria meccanica'),
    ('LAUREA_MAGISTRALE', 'Ingegneria meccanica'),
    ('LAUREA', 'Ingegneria gestionale'),
    ('LAUREA_TRIENNALE', 'Ingegneria gestionale'),
    ('LAUREA_MAGISTRALE', 'Ingegneria gestionale'),
    ('LAUREA', 'Ingegneria delle telecomunicazioni'),
    ('LAUREA_TRIENNALE', 'Ingegneria delle telecomunicazioni'),
    ('LAUREA_MAGISTRALE', 'Ingegneria delle telecomunicazioni'),
    ('LAUREA', 'Ingegneria elettronica'),
    ('LAUREA_TRIENNALE', 'Ingegneria elettronica'),
    ('LAUREA_MAGISTRALE', 'Ingegneria elettronica'),
    ('LAUREA', 'Ingegneria elettrica'),
    ('LAUREA_TRIENNALE', 'Ingegneria elettrica'),
    ('LAUREA_MAGISTRALE', 'Ingegneria elettrica'),
    ('LAUREA', 'Ingegneria aerospaziale'),
    ('LAUREA_TRIENNALE', 'Ingegneria aerospaziale'),
    ('LAUREA_MAGISTRALE', 'Ingegneria aerospaziale'),
    ('LAUREA', 'Ingegneria informatica'),
    ('LAUREA_TRIENNALE', 'Ingegneria informatica'),
    ('LAUREA_MAGISTRALE', 'Ingegneria informatica'),
    ('LAUREA', 'Ingegneria dei materiali'),
    ('LAUREA_TRIENNALE', 'Ingegneria dei materiali'),
    ('LAUREA_MAGISTRALE', 'Ingegneria dei materiali'),
    ('LAUREA', 'Ingegneria chimica'),
    ('LAUREA_TRIENNALE', 'Ingegneria chimica'),
    ('LAUREA_MAGISTRALE', 'Ingegneria chimica'),
    ('LAUREA', 'Economia e commercio'),
    ('LAUREA_TRIENNALE', 'Economia e commercio'),
    ('LAUREA_MAGISTRALE', 'Economia e commercio'),
    ('LAUREA', 'Economia'),
    ('LAUREA_TRIENNALE', 'Economia'),
    ('LAUREA_MAGISTRALE', 'Economia'),
    ('LAUREA', 'Lingue e letterature straniere'),
    ('LAUREA_TRIENNALE', 'Lingue e letterature straniere'),
    ('LAUREA_MAGISTRALE', 'Lingue e letterature straniere'),
    ('LAUREA', 'Scienze politiche'),
    ('LAUREA_TRIENNALE', 'Scienze politiche'),
    ('LAUREA_MAGISTRALE', 'Scienze politiche'),
    ('LAUREA', 'Giurisprudenza'),
    ('LAUREA_TRIENNALE', 'Giurisprudenza'),
    ('LAUREA_MAGISTRALE', 'Giurisprudenza'),
    ('LAUREA_CICLO_UNICO', 'Giurisprudenza'),
    ('QUALIFICA', 'Operatore meccanico'),
    ('QUALIFICA', 'Operatore elettrico'),
    ('QUALIFICA', 'Operatore elettronico'),
    ('QUALIFICA', 'Operatore termico'),
    ('QUALIFICA', 'Rettificatore'),
    ('QUALIFICA', 'Aggiustatore meccanico'),
    ('QUALIFICA', 'Addetto contabile'),
    ('SECONDO_GRADO', 'Tecnico delle industrie meccaniche'),
    ('SECONDO_GRADO', 'Perito meccanico (meccanica e meccatronica)'),
    ('SECONDO_GRADO', 'Perito industriale'),
    ('SECONDO_GRADO', 'Perito elettronico / elettrotecnico'),
    ('SECONDO_GRADO', 'Perito aeronautico'),
    ('SECONDO_GRADO', 'Tecnico dei sistemi energetici'),
    ('SECONDO_GRADO', 'Perito informatico'),
    ('SECONDO_GRADO', 'Ragioneria (amministrazione, finanza e marketing)'),
    ('SECONDO_GRADO', 'Geometra (costruzioni, ambiente e territorio)'),
    ('SECONDO_GRADO', 'Liceo scientifico'),
    ('SECONDO_GRADO', 'Liceo linguistico'),
    ('SECONDO_GRADO', 'Liceo classico'),
    ('SECONDO_GRADO', 'Liceo delle scienze umane'),
    ('SECONDO_GRADO', 'Liceo artistico'),
    ('SECONDO_GRADO', 'Istituto agrario'),
    ('SECONDO_GRADO', 'Tessile e moda'),
)
ROTTA = "anagrafica:titoli_studio"
SORELLE = ("anagrafica:impostazioni", "anagrafica:dipendenti_list")
NOTA = "[TITOLI_STUDIO_0293] copiato da {}"


def avanti(apps, schema_editor):
    Voce = apps.get_model("anagrafica", "TitoloStudio")
    for livello, indirizzo in VOCI:
        Voce.objects.get_or_create(livello=livello, indirizzo=indirizzo)
    Binding = apps.get_model("core", "RoutePermissionBinding")
    if Binding.objects.filter(route_name=ROTTA).exists():
        return
    for sorella in SORELLE:
        modello = Binding.objects.filter(route_name=sorella, is_active=True).order_by("-priority", "pk").first()
        if modello is None:
            continue
        Binding.objects.create(route_name=ROTTA, path_pattern="", match_strategy=modello.match_strategy,
                               permission_id=modello.permission_id, source_app="anagrafica",
                               priority=modello.priority, is_active=True, note=NOTA.format(sorella))
        return


def indietro(apps, schema_editor):
    apps.get_model("core", "RoutePermissionBinding").objects.filter(
        route_name=ROTTA, note__startswith="[TITOLI_STUDIO_0293]").delete()
    apps.get_model("anagrafica", "TitoloStudio").objects.filter(persone__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0034_permissiondefinition_rolepermissiongrant_and_more"),
        ("anagrafica", "0292_titoli_studio_elenco"),
    ]

    operations = [migrations.RunPython(avanti, indietro)]
