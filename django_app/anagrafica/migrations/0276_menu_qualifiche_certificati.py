"""Menu Competenze: «Qualifiche e certificati», «Abilitazioni macchina», «Processi MOD.128» (30/11/2026).

Prima: «Qualifiche» mescolava qualifiche e processi MOD.128, «Abilitazioni» mescolava la matrice
delle qualifiche con la Skill Matrix, e «Scadenzario abilitazioni» erano le verifiche semestrali
MOD.187. Le voci si cercano per destinazione; l'etichetta cambia solo se è ancora quella di
serie (una voce rinominata da Impostazioni → Navigazione resta com'è). «Validazione abbinamento
macchine» esce dal menu: si apre dalle Impostazioni della Skill Matrix.
"""
from django.db import migrations

COMPETENZE = "anagrafica:formazione_dashboard"
# (destinazione, gruppo, ordine, etichetta di serie attuale, etichetta nuova)
VOCI = (
    ("anagrafica:qualifiche_dashboard", "Qualifiche e certificati", 250, "Cruscotto", "Cruscotto"),
    ("anagrafica:matrice_competenze", "Qualifiche e certificati", 251, "Matrice competenze", "Matrice"),
    ("anagrafica:qualifiche_scadenzario", "Qualifiche e certificati", 252, "Scadenzario qualifiche", "Scadenzario"),
    ("anagrafica:qualifica_sessioni_list", "Qualifiche e certificati", 253, "Sessioni di rinnovo", "Sessioni di rinnovo"),
    ("anagrafica:abilitazioni_persone", "Qualifiche e certificati", 254, "Abilitazioni per reparto", "Per reparto"),
    ("anagrafica:qualifiche_list", "Qualifiche e certificati", 255, "Catalogo qualifiche", "Catalogo"),
    ("anagrafica:skill_matrix_macchina", "Abilitazioni macchina", 271, "Abilitazioni macchina", "Skill Matrix MOD.187"),
    ("anagrafica:skm_scadenzario", "Abilitazioni macchina", 272, "Scadenzario abilitazioni", "Verifiche semestrali"),
    ("anagrafica:skm_refresh", "Abilitazioni macchina", 273, "Refresh semestrale", "Refresh del CAR"),
    ("anagrafica:skm_copertura", "Abilitazioni macchina", 274, "Copertura abilitazioni", "Copertura minima"),
    ("anagrafica:mpq_cruscotto", "Processi MOD.128", 280, "Processi qualificati", "Processi qualificati"),
    ("anagrafica:mpq_matrice", "Processi MOD.128", 281, "Matrice processi qualificati", "Matrice processi"),
    ("anagrafica:mpq_officina", "Processi MOD.128", 282, "MOD.176 in officina", "MOD.176 in officina"),
)
FUORI_MENU = "anagrafica:skm_match_validazione"
PRIMA = {  # gruppo e ordine di prima, per tornare indietro
    "anagrafica:qualifiche_dashboard": ("Qualifiche", 250), "anagrafica:qualifiche_list": ("Qualifiche", 255),
    "anagrafica:mpq_cruscotto": ("Qualifiche", 258), "anagrafica:mpq_matrice": ("Qualifiche", 259),
    "anagrafica:mpq_officina": ("Qualifiche", 259), "anagrafica:qualifica_sessioni_list": ("Qualifiche", 260),
    "anagrafica:qualifiche_scadenzario": ("Qualifiche", 262), "anagrafica:abilitazioni_persone": ("Qualifiche", 263),
    "anagrafica:matrice_competenze": ("Abilitazioni", 270), "anagrafica:skill_matrix_macchina": ("Abilitazioni", 271),
    "anagrafica:skm_scadenzario": ("Abilitazioni", 273), "anagrafica:skm_refresh": ("Abilitazioni", 274),
    "anagrafica:skm_copertura": ("Abilitazioni", 275),
}


def avanti(apps, schema_editor):
    Cat = apps.get_model("anagrafica", "SubnavCategoriaAnagrafica")
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    competenze = Cat.objects.filter(landing_url_value=COMPETENZE, is_active=True).order_by("id").first()
    if competenze is None:
        return  # database senza menu (nuova installazione vuota)
    for url, gruppo, ordine, vecchia, nuova in VOCI:
        for link in Link.objects.filter(url_value=url, categoria=competenze):
            link.gruppo, link.ordine = gruppo, ordine
            if link.etichetta == vecchia:
                link.etichetta = nuova
            link.save(update_fields=["gruppo", "ordine", "etichetta"])
    Link.objects.filter(url_value=FUORI_MENU, categoria=competenze).update(is_active=False)


def indietro(apps, schema_editor):
    Cat = apps.get_model("anagrafica", "SubnavCategoriaAnagrafica")
    Link = apps.get_model("anagrafica", "SubnavLinkAnagrafica")
    competenze = Cat.objects.filter(landing_url_value=COMPETENZE, is_active=True).order_by("id").first()
    if competenze is None:
        return
    for url, _gruppo, _ordine, vecchia, nuova in VOCI:
        gruppo, ordine = PRIMA.get(url, ("Qualifiche", 260))
        for link in Link.objects.filter(url_value=url, categoria=competenze):
            link.gruppo, link.ordine = gruppo, ordine
            if link.etichetta == nuova:
                link.etichetta = vecchia
            link.save(update_fields=["gruppo", "ordine", "etichetta"])
    Link.objects.filter(url_value=FUORI_MENU, categoria=competenze).update(is_active=True, ordine=272)


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0275_abilitazioni_permessi_menu")]
    operations = [migrations.RunPython(avanti, indietro)]
