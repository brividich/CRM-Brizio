"""Percorso formativo: una sessione formativa che dura mesi, con il tutor e le ore rendicontate alla fine.

Nasce dall'uso reale (21/12/2026): i corsi «Formazione <mansione>» durano circa sei mesi, non hanno
giornate d'aula e il registro è il MOD.040. Il percorso aggiunge alla ``SessioneFormativa`` periodo,
tutor, rendiconto delle ore (per mese o solo il totale), approvazione del MOD.040 e verifica di
assenza NC dopo sei mesi. Competenze, firme e livelli restano quelli della sessione.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models

__all__ = ["PercorsoFormativo", "PercorsoMese"]


class PercorsoFormativo(models.Model):
    MODO_MESE = "mese"
    MODO_TOTALE = "totale"
    MODO_CHOICES = [(MODO_MESE, "Per mese"), (MODO_TOTALE, "Solo il totale")]
    VERIFICA_NC_CHOICES = [
        ("SI", "Sì, nessuna NC"),
        ("NO", "No, NC riconducibili alla formazione"),
        ("NA", "Non applicabile"),
    ]
    MESI_DURATA = 6
    MESI_VERIFICA_NC = 6

    sessione = models.OneToOneField("anagrafica.SessioneFormativa", on_delete=models.CASCADE, related_name="percorso")
    dal = models.DateField()
    al = models.DateField(help_text="Fine prevista: di norma sei mesi dopo l'inizio.")
    tutor_legacy_id = models.IntegerField(null=True, blank=True, db_index=True, help_text="Vuoto se il tutor è esterno.")
    tutor_nome = models.CharField(max_length=160)
    corso = models.ForeignKey(
        "anagrafica.TrainingCourse", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        help_text="Corso del registro con cui le ore vanno a libretto alla chiusura.",
    )
    iscrizione_origine = models.ForeignKey(
        "anagrafica.TrainingEnrollment", on_delete=models.SET_NULL, null=True, blank=True, related_name="percorsi",
        help_text="Iscrizione dell'edizione da cui è stato convertito.",
    )
    edizione_origine = models.ForeignKey(
        "anagrafica.TrainingSession", on_delete=models.SET_NULL, null=True, blank=True, related_name="percorsi",
    )

    # Rendiconto del tutor
    fine_effettiva = models.DateField(null=True, blank=True)
    modo_ore = models.CharField(max_length=8, choices=MODO_CHOICES, blank=True, default="")
    ore_totali = models.DecimalField(max_digits=7, decimal_places=1, null=True, blank=True)
    attivita = models.TextField(blank=True, default="")
    rendicontato_da_nome = models.CharField(max_length=160, blank=True, default="")
    rendicontato_il = models.DateTimeField(null=True, blank=True)

    # MOD.040: approvazione formale di MSM/MSO, alla chiusura
    approvato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    approvato_da_nome = models.CharField(max_length=160, blank=True, default="")
    approvato_il = models.DateTimeField(null=True, blank=True)

    # MOD.040: verifica di assenza NC nei sei mesi successivi
    verifica_nc_esito = models.CharField(max_length=2, choices=VERIFICA_NC_CHOICES, blank=True, default="")
    verifica_nc_note = models.TextField(blank=True, default="")
    verifica_nc_il = models.DateField(null=True, blank=True)
    verifica_nc_da_nome = models.CharField(max_length=160, blank=True, default="")

    class Meta:
        verbose_name = "Percorso formativo"
        verbose_name_plural = "Percorsi formativi"

    def __str__(self) -> str:
        return f"Percorso della sessione {self.sessione_id}"

    @property
    def rendicontato(self) -> bool:
        return self.rendicontato_il is not None

    @property
    def verifica_nc_dovuta_dal(self):
        from .services.formazione_efficacia import aggiungi_mesi

        return aggiungi_mesi(self.fine_effettiva, self.MESI_VERIFICA_NC) if self.fine_effettiva else None


class PercorsoMese(models.Model):
    """Ore e attività di un mese, scritte dal tutor con il rendiconto."""

    percorso = models.ForeignKey(PercorsoFormativo, on_delete=models.CASCADE, related_name="mesi")
    mese = models.DateField(help_text="Primo giorno del mese.")
    ore = models.DecimalField(max_digits=5, decimal_places=1)
    attivita = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["mese"]
        constraints = [models.UniqueConstraint(fields=["percorso", "mese"], name="anag_percorso_mese_unico")]
        verbose_name = "Mese di un percorso formativo"
        verbose_name_plural = "Mesi dei percorsi formativi"

    def __str__(self) -> str:
        return f"{self.percorso_id}: {self.mese:%m/%Y}"
