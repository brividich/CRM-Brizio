"""Menu del portale: scorciatoie e descrizioni gestibili (01/12/2026).

Prima la colonna «Dentro Anagrafica» della tendina e le descrizioni sotto le
voci erano scritte nel codice (``core/topbar_extra.py``). Ora stanno sulla voce:
``scorciatoie`` (nuovo) e ``description`` (esistente). Qui si copia quello che
la barra mostrava, così dopo il deploy la tendina resta identica.

Le descrizioni si scrivono solo sulle voci della barra elencate qui (quelle che
la barra mostrava già); le scorciatoie solo se la voce non ne ha.
"""
from django.db import migrations, models

DESCRIZIONI = {
    "procedure_refresh": "Libreria delle procedure SGI (le riletture sono in Refresh procedure)",
    "per-me-kickoff-da-gestire": "Le attività assegnate a te",
    "assenze": "Le tue richieste e i tuoi saldi",
    "per-me-richiedi-assenza": "Ferie, permessi, malattia",
    "per-me-richiedi-dpi": "Nuova richiesta di DPI",
    "notizie": "Comunicazioni aziendali",
    "tasks": "Commesse, programmi, attività",
    "vrf-kick-off": "Commesse, programmi, attività",
    "carichi-macchina": "Carichi di lavoro delle macchine",
    "checklist_operativa": "Checklist di chiusura aziendale",
    "assets": "Macchine, ordini di lavoro, scadenze",
    "gestione-attrezzatura": "Attrezzature e loro stato",
    "anagrafica": "Dipendenti, competenze, salute e sicurezza",
    "presenti": "Chi c'è ora, appello di evacuazione",
    "persone-assenze-hr": "Richieste, saldi, calendario",
    "timbri": "Timbri, firme e sigle",
    "persone-campagne-presa-visione": "Procedure da far leggere",
    "diario_preposto": "Giornale di sicurezza",
    "segnalazionisicurezza": "Near miss e infortuni",
    "dpi": "Consegne e firma",
    "schede-sicurezza": "Prodotti chimici e schede",
    "rentri": "Tracciamento rifiuti",
    "gestione_anomalie": "Non conformità sugli ordini",
    "gestione-specifiche": "Specifiche cliente e MOD.133",
    "ofi_registro": "Opportunità di miglioramento e NC",
    "report-conformita": "Report di conformità",
    "sistema-gestione": "Audit, riesame, certificazioni",
    "glossario-tecnico": "Termini tecnici",
    "security_center": "Alert, ticket, KPI sicurezza",
    "contatori": "Stampanti, letture, consumabili",
    "accessi": "Utenti e permessi",
}

SCORCIATOIE_ANAGRAFICA = [
    {"label": "Elenco dipendenti", "route_name": "anagrafica:dipendenti_list"},
    {"label": "Organigramma", "route_name": "anagrafica:organigramma"},
    {"label": "Formazione", "route_name": "anagrafica:formazione_dashboard"},
    {"label": "Scadenzario HR", "route_name": "anagrafica:scadenzario"},
]


def copia(apps, schema_editor):
    Item = apps.get_model("core", "NavigationItem")
    for code, testo in DESCRIZIONI.items():
        Item.objects.filter(section="topbar", code=code).update(description=testo)
    for item in Item.objects.filter(section="topbar", code="anagrafica"):
        if not item.scorciatoie:
            item.scorciatoie = SCORCIATOIE_ANAGRAFICA
            item.save(update_fields=["scorciatoie"])


class Migration(migrations.Migration):
    dependencies = [("core", "0118_indici_copertura")]

    operations = [
        migrations.AddField(
            model_name="navigationitem",
            name="scorciatoie",
            field=models.JSONField(
                blank=True,
                default=list,
                help_text=(
                    "Solo topbar: pagine interne mostrate nella tendina come colonna «Dentro <voce>». "
                    "Lista di {label, route_name|url_path}; ognuna compare solo a chi può aprirla."
                ),
            ),
        ),
        migrations.RunPython(copia, migrations.RunPython.noop),
    ]
