"""La pagina Registro L.68/99 accende la voce «Recruiting» del menu di Anagrafica."""
from django.db import migrations

ROTTA = "anagrafica:recruiting_l68"


def avanti(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    for link in Link.objects.filter(url_value="anagrafica:recruiting_list"):
        nomi = [n.strip() for n in (link.active_view_names or "").split(",") if n.strip()]
        if ROTTA not in nomi:
            link.active_view_names = ",".join(nomi + [ROTTA])
            link.save(update_fields=["active_view_names"])


def indietro(apps, schema_editor):
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    for link in Link.objects.filter(url_value="anagrafica:recruiting_list"):
        nomi = [n.strip() for n in (link.active_view_names or "").split(",") if n.strip() and n.strip() != ROTTA]
        link.active_view_names = ",".join(nomi)
        link.save(update_fields=["active_view_names"])


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0315_recruiting_l68_99")]
    operations = [migrations.RunPython(avanti, indietro)]
