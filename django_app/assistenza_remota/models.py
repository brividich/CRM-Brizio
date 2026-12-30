"""Richiesta di assistenza remota (Assistenza remota di Windows, msra), indipendente dai ticket.

Token e codice di collegamento non sono mai leggibili dal database: dei token c'è solo l'hash, il codice
è cifrato con la chiave del ``.env`` e sparisce appena il tecnico lo ritira o l'invito scade.
"""
from __future__ import annotations

from django.conf import settings
from django.db import models


class RichiestaAssistenza(models.Model):
    class Stato(models.TextChoices):
        IN_ATTESA_CLIENT = "in_attesa_client", "In preparazione"
        PRONTA = "pronta", "In attesa del tecnico"
        PRESA_IN_CARICO = "presa_in_carico", "Presa in carico"
        CHIUSA = "chiusa", "Chiusa"
        SCADUTA = "scaduta", "Scaduta"
        ANNULLATA = "annullata", "Annullata"

    STATI_APERTI = (Stato.IN_ATTESA_CLIENT, Stato.PRONTA, Stato.PRESA_IN_CARICO)

    richiedente = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        help_text="Vuoto se la richiesta è partita dalla pagina di login (identità non verificata).",
    )
    richiedente_nome = models.CharField(max_length=200, blank=True, default="")
    utente_windows = models.CharField(max_length=120, blank=True, default="", help_text="Dichiarato dallo script.")
    nome_pc = models.CharField(max_length=63, blank=True, default="", help_text="Dichiarato dallo script.")
    ip = models.GenericIPAddressField(null=True, blank=True)

    nome_file = models.CharField(max_length=80, blank=True, default="")
    file_eliminato_il = models.DateTimeField(null=True, blank=True)
    codice_cifrato = models.TextField(blank=True, default="", editable=False)

    token_client_hash = models.CharField(max_length=64, blank=True, default="", db_index=True, editable=False)
    token_client_scade_il = models.DateTimeField(null=True, blank=True)
    token_tecnico_hash = models.CharField(max_length=64, blank=True, default="", db_index=True, editable=False)
    token_tecnico_scade_il = models.DateTimeField(null=True, blank=True)
    sessione_hash = models.CharField(max_length=64, blank=True, default="", db_index=True, editable=False)

    # Valorizzate solo a richiesta aperta: l'unicità nel database impedisce doppioni anche con due clic insieme.
    chiave_richiedente = models.CharField(max_length=80, null=True, blank=True, unique=True, editable=False)
    chiave_pc = models.CharField(max_length=63, null=True, blank=True, unique=True, editable=False)

    stato = models.CharField(max_length=20, choices=Stato.choices, default=Stato.IN_ATTESA_CLIENT, db_index=True)
    motivo = models.CharField(max_length=200, blank=True, default="")
    operatore = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    operatore_nome = models.CharField(max_length=200, blank=True, default="")

    creata_il = models.DateTimeField(auto_now_add=True, db_index=True)
    pronta_il = models.DateTimeField(null=True, blank=True)
    presa_in_carico_il = models.DateTimeField(null=True, blank=True)
    collegata_il = models.DateTimeField(null=True, blank=True, help_text="Quando il tecnico ha ritirato il codice.")
    scade_il = models.DateTimeField(db_index=True)
    chiusa_il = models.DateTimeField(null=True, blank=True)
    teams_inviata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creata_il"]
        verbose_name = "Richiesta di assistenza remota"
        verbose_name_plural = "Richieste di assistenza remota"

    def __str__(self) -> str:
        return f"Assistenza remota n. {self.pk}"

    @property
    def aperta(self) -> bool:
        return self.stato in self.STATI_APERTI

    @property
    def verificata(self) -> bool:
        return self.richiedente_id is not None

    @property
    def chi(self) -> str:
        """Nome da mostrare ai tecnici, con l'avviso quando nessuno ha fatto il login."""
        if self.verificata:
            return self.richiedente_nome or "Utente del portale"
        return f"{self.utente_windows or 'Utente sconosciuto'} — non verificato (senza login)"
