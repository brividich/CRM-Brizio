"""Conversazione interna alle anomalie: messaggi e letture (regole in ``conversazione.py``)."""
from __future__ import annotations

from django.conf import settings
from django.db import models


class AnomaliaMessaggio(models.Model):
    """Messaggio sul thread di un'anomalia, o sul thread generale dell'OP (``anomalia_id`` vuoto).

    Il thread di un'anomalia la segue anche se cambia OP («Taglia»): si cerca per
    ``anomalia_id``; ``op_key`` serve solo al thread generale.
    """

    anomalia_id = models.IntegerField(null=True, blank=True, db_index=True)
    op_id = models.CharField(max_length=200, blank=True, default="")
    op_key = models.CharField(max_length=200, blank=True, default="", db_index=True)
    testo = models.TextField(blank=True, default="")
    # Nota interna: la legge solo chi decide la qualità. Mai nelle mail né nelle pagine a token.
    interno = models.BooleanField(default=False, db_default=False)
    # [{"file_id", "name"}]: i file stanno nella cartella allegati dell'anomalia.
    allegati = models.JSONField(default=list, blank=True)
    # [{"id": utenti.id, "nome"}]: persone citate con @nome nel testo.
    menzioni = models.JSONField(default=list, blank=True)
    # Punto del dettaglio di cui si parla («Parlane»): {"tipo": "quota"|"sezione", …}, vedi ``conversazione._cita``.
    cita = models.JSONField(default=dict, blank=True)
    autore = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    autore_display = models.CharField(max_length=200, blank=True, default="")
    autore_ruolo = models.CharField(max_length=16, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Messaggio anomalia"
        verbose_name_plural = "Messaggi anomalie"

    def __str__(self) -> str:
        return f"Messaggio #{self.pk} {self.anomalia_id or self.op_id}"


class AnomaliaLettura(models.Model):
    """Fin dove una persona ha letto un thread (``a:<id>`` anomalia, ``o:<op>`` generale dell'OP)."""

    utente = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    thread = models.CharField(max_length=210)
    ultimo_id = models.BigIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Lettura conversazione anomalia"
        verbose_name_plural = "Letture conversazioni anomalie"
        constraints = [models.UniqueConstraint(fields=["utente", "thread"], name="anomalia_lettura_unica")]

    def __str__(self) -> str:
        return f"{self.utente_id} {self.thread}: {self.ultimo_id}"
