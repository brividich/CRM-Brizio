"""Uscite previste: quello che HR sa sull'uscita di una persona (21/12/2026)."""
from django.conf import settings
from django.db import models


class UscitaPrevista(models.Model):
    """Data d'uscita indicata da HR e passaggio di consegne. Senza riga vale la stima per età."""

    legacy_anagrafica_id = models.IntegerField(unique=True, db_index=True)
    data_prevista = models.DateField(null=True, blank=True, help_text="Vuota = vale la stima per età.")
    affianca_legacy_id = models.IntegerField(null=True, blank=True, help_text="Chi prende le consegne.")
    nota = models.CharField(max_length=300, blank=True, default="")
    aggiornato_il = models.DateTimeField(auto_now=True)
    aggiornato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        verbose_name = "Uscita prevista"
        verbose_name_plural = "Uscite previste"

    def __str__(self) -> str:
        return f"#{self.legacy_anagrafica_id} {self.data_prevista or 'stima per età'}"
