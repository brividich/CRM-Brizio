"""Riallineamento del menu di Anagrafica (scelto dall'utente il 14/12/2026 sui prima/dopo).

1. Organizzazione: Struttura (con il Mansionario) e Reparti e costi; il clic sul nome apre la
   Panoramica; via il doppione «Skill Matrix» (= Skill Matrix MOD.187).
2. Competenze diventa «Formazione» (Richieste e percorsi, Pianificazione, Corsi) e nasce
   «Qualifiche» (Qualifiche e certificati, Abilitazioni macchina, Processi MOD.128); via il
   doppione «Richieste di formazione» (= Sessioni formative).
3. Salute e sicurezza in tre colonne: Panoramica, Sorveglianza sanitaria, Mansioni e conformità.
4. Via i pilastri vuoti e spenti (Dipendenti, Retribuzioni); quello spento «Qualifiche» si riusa.

Le voci si riconoscono dalla pagina (``url_value``), non dall'id: vale anche sui database di
sviluppo e di test. Le voci non nominate restano dove sono, in coda al loro pilastro.
"""
from django.db import migrations

ORG = [("Struttura", ["anagrafica:organizzazione", "anagrafica:struttura_org", "anagrafica:esplora_struttura",
                      "anagrafica:organigramma", "anagrafica:organigramma_controllo", "anagrafica:prospetti",
                      "anagrafica:mansionario"]),
       ("Reparti e costi", ["anagrafica:aree_list", "anagrafica:centri_costo"])]
FORMAZIONE = [("Richieste e percorsi", ["anagrafica:richieste_da_fare", "anagrafica:richieste", "anagrafica:sessioni",
                                        "anagrafica:schede_professionali"]),
              ("Pianificazione", ["anagrafica:formazione_dashboard", "anagrafica:formazione_giorno",
                                  "anagrafica:formazione_piani_list", "anagrafica:formazione_copertura",
                                  "anagrafica:formazione_efficacia"]),
              ("Corsi", ["anagrafica:formazione_tipi_corso", "anagrafica:formazione_corsi_list",
                         "anagrafica:formazione_sessioni_list", "anagrafica:formazione_istruttori_list",
                         "anagrafica:formazione_online_catalog", "anagrafica:dispense_libreria",
                         "anagrafica:formazione_elearning_hub", "anagrafica:formazione_attestati_cartella"])]
QUALIFICHE = [("Qualifiche e certificati", ["anagrafica:qualifiche_dashboard", "anagrafica:qualifiche_quadro",
                                            "anagrafica:abilitazioni_persone", "anagrafica:matrice_competenze",
                                            "anagrafica:qualifiche_scadenzario", "anagrafica:qualifica_sessioni_list",
                                            "anagrafica:qualifiche_list"]),
              ("Abilitazioni macchina", ["anagrafica:skill_matrix_macchina", "anagrafica:skm_scadenzario",
                                         "anagrafica:skm_refresh", "anagrafica:skm_copertura",
                                         "anagrafica:skm_match_validazione"]),
              ("Processi MOD.128", ["anagrafica:mpq_cruscotto", "anagrafica:mpq_matrice", "anagrafica:mpq_officina",
                                    "/anagrafica/mod128/sezione/"])]
SICUREZZA = [("Panoramica", ["anagrafica:sicurezza_hub", "anagrafica:sicurezza_attestati"]),
             ("Sorveglianza sanitaria", ["anagrafica:visite_mediche_dashboard", "anagrafica:visite_mediche_sessioni",
                                         "anagrafica:referti_coda", "anagrafica:referti_registro",
                                         "anagrafica:libretto_sanitario_generale"]),
             ("Mansioni e conformità", ["anagrafica:conformita_report", "anagrafica:cambi_mansione",
                                        "anagrafica:mansioni_list"])]


def avanti(apps, schema_editor):
    Pilastro = apps.get_model("anagrafica", "SubnavCategoriaAnagrafica")
    Voce = apps.get_model("anagrafica", "SubnavLinkAnagrafica")

    def pilastro(landing, nome):
        return (Pilastro.objects.filter(landing_url_value=landing).order_by("-is_active", "id").first()
                or Pilastro.objects.filter(nome__iexact=nome).order_by("-is_active", "id").first())

    org = pilastro("anagrafica:struttura_org", "Organizzazione") or pilastro("anagrafica:organizzazione", "Organizzazione")
    comp = pilastro("anagrafica:formazione_dashboard", "Competenze")
    sic = pilastro("anagrafica:sicurezza_hub", "Salute e sicurezza")
    if comp is None or org is None:
        return  # menu non seminato (database vuoto): niente da riallineare

    # Doppioni: tolti quelli fuori posto, resta la voce che sta nel pilastro giusto.
    Voce.objects.filter(url_value="anagrafica:skill_matrix_macchina", categoria=org, is_sistema=False).delete()
    sessioni = list(Voce.objects.filter(url_value="anagrafica:sessioni").order_by("ordine", "id"))
    if len(sessioni) > 1:
        tieni = next((v for v in sessioni if v.etichetta == "Sessioni formative"), sessioni[0])
        Voce.objects.filter(pk__in=[v.pk for v in sessioni if v.pk != tieni.pk and not v.is_sistema]).delete()

    qual = (Pilastro.objects.filter(nome__iexact="Qualifiche", links__isnull=True).first()
            or Pilastro.objects.filter(landing_url_value="anagrafica:qualifiche_dashboard").exclude(pk=comp.pk).first()
            or Pilastro(nome="Qualifiche"))
    qual.nome, qual.is_active = "Qualifiche", True
    qual.landing_url_type, qual.landing_url_value = "named", "anagrafica:qualifiche_dashboard"
    qual.icona = qual.icona or comp.icona
    qual.ordine = comp.ordine + 50
    qual.save()

    org.landing_url_type, org.landing_url_value = "named", "anagrafica:organizzazione"
    org.save(update_fields=["landing_url_type", "landing_url_value"])
    comp.nome = "Formazione"
    comp.save(update_fields=["nome"])

    def metti(pil, gruppi, base):
        n = 0
        presi = set()
        for gruppo, pagine in gruppi:
            for pagina in pagine:
                qs = (Voce.objects.filter(url_value__startswith=pagina) if pagina.startswith("/")
                      else Voce.objects.filter(url_value=pagina))
                for v in qs.order_by("ordine", "id"):
                    if v.pk in presi:
                        continue
                    v.categoria_id, v.gruppo, v.ordine = pil.pk, gruppo, base + n
                    v.save(update_fields=["categoria", "gruppo", "ordine"])
                    presi.add(v.pk)
                    n += 1
        for v in Voce.objects.filter(categoria=pil).exclude(pk__in=presi).order_by("ordine", "id"):
            v.ordine = base + n
            v.save(update_fields=["ordine"])
            n += 1
        return base + n

    # Uno dopo l'altro, nello stesso ordine di prima: Organizzazione, Formazione, Qualifiche, Sicurezza.
    base_org = min(Voce.objects.filter(categoria=org).values_list("ordine", flat=True), default=org.ordine)
    fine = metti(org, ORG, base_org)
    fine = metti(comp, FORMAZIONE, max(fine + 1, 200))
    fine = metti(qual, QUALIFICHE, max(fine + 1, 250))
    if sic is not None:
        metti(sic, SICUREZZA, max(fine + 1, 300))

    # Pilastri vuoti e spenti.
    Pilastro.objects.filter(is_active=False, links__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("anagrafica", "0317_collaboratori_esterni_acl_menu")]
    operations = [migrations.RunPython(avanti, migrations.RunPython.noop)]
