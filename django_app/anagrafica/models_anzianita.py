"""Anzianità di servizio: regole per tipo di contratto e correzioni per persona.

- :class:`AnzianitaRegolaContratto`: un tipo di contratto (tirocinio, stage,
  somministrazione, apprendistato, determinato…) conta o no per l'anzianità.
  Un tipo senza riga segue il predefinito di ``services.anzianita``.
- :class:`AnzianitaCorrezione`: per una persona, la data da cui parte
  l'anzianità scelta a mano (vince sul calcolo), con nota obbligatoria.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models


class AnzianitaRegolaContratto(models.Model):
    tipo = models.CharField(max_length=40, unique=True)
    conta = models.BooleanField(default=True, help_text="Il contratto vale per l'anzianità di servizio")
    aggiornato_il = models.DateTimeField(auto_now=True)
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        ordering = ["tipo"]
        verbose_name = "Regola anzianità per tipo di contratto"
        verbose_name_plural = "Regole anzianità per tipo di contratto"

    def __str__(self) -> str:
        return f"{self.tipo}: {'conta' if self.conta else 'non conta'}"


class AnzianitaCorrezione(models.Model):
    legacy_anagrafica_id = models.IntegerField(unique=True, db_index=True)
    data_inizio = models.DateField(help_text="Data da cui parte l'anzianità di servizio")
    nota = models.CharField(max_length=300)
    aggiornato_il = models.DateTimeField(auto_now=True)
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    class Meta:
        verbose_name = "Correzione anzianità"
        verbose_name_plural = "Correzioni anzianità"

    def __str__(self) -> str:
        return f"{self.legacy_anagrafica_id}: dal {self.data_inizio:%d/%m/%Y}"
