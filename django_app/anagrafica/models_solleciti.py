"""Copertura formativa: solleciti sui corsi da completare (al capo, del capo al team) e andamento mensile."""
from __future__ import annotations

from django.conf import settings
from django.db import models

__all__ = ["SollecitoFormazione", "CoperturaMese"]


class SollecitoFormazione(models.Model):
    """Un sollecito mandato: a chi, da chi, quando e su quali corsi di quali persone."""

    TIPO_CAPO = "CAPO"
    TIPO_TEAM = "TEAM"
    TIPO_CHOICES = [
        (TIPO_CAPO, "Sollecito al capo"),
        (TIPO_TEAM, "Promemoria del capo al team"),
    ]

    tipo = models.CharField(max_length=5, choices=TIPO_CHOICES)
    capo_legacy_id = models.IntegerField()
    voci = models.JSONField(default=list, help_text="Coppie [id anagrafica, id corso] sollecitate.")
    n_persone = models.PositiveIntegerField(default=0)
    notifica_inviata = models.BooleanField(default=False)
    email_inviata = models.BooleanField(default=False)
    inviato_il = models.DateTimeField(auto_now_add=True)
    inviato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    inviato_da_nome = models.CharField(max_length=160, blank=True, default="")

    class Meta:
        ordering = ["-inviato_il"]
        verbose_name = "Sollecito formazione"
        verbose_name_plural = "Solleciti formazione"
        indexes = [models.Index(fields=["tipo", "capo_legacy_id", "inviato_il"], name="anag_sollform_idx")]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} #{self.capo_legacy_id} {self.inviato_il:%d-%m-%Y}"


class CoperturaMese(models.Model):
    """Persone in regola su persone tenute, per mese e reparto. Solo conteggi, nessun nome."""

    mese = models.DateField(help_text="Primo giorno del mese.")
    vista = models.CharField(max_length=12)
    reparto = models.CharField(max_length=120, blank=True, default="", help_text="Vuoto = tutta l'azienda.")
    totale = models.PositiveIntegerField(default=0)
    in_regola = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["mese", "vista", "reparto"]
        verbose_name = "Copertura formativa del mese"
        verbose_name_plural = "Copertura formativa per mese"
        constraints = [models.UniqueConstraint(fields=["mese", "vista", "reparto"], name="anag_copmese_uniq")]

    @property
    def pct(self) -> int:
        return self.in_regola * 100 // self.totale if self.totale else 0

    def __str__(self) -> str:
        return f"{self.mese:%m/%Y} {self.vista} {self.reparto or 'azienda'}: {self.pct}%"
