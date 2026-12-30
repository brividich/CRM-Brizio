"""Sistema di gestione: Dichiarazione di applicabilità ISO 27001 (MOD.165) e threat intelligence.

La SoA replica il foglio «Control Matrix» del MOD.165 - RAR: per ogni controllo
dell'Allegato A il livello di applicazione (0-4, 4 = pienamente applicato, 0 =
non applicato/escluso), la vulnerabilità residua, i riferimenti documentali, la
giustificazione e la fonte dell'obbligo; in più l'azione del piano di
trattamento (foglio «Threat Monitoring»), collegabile a una voce del Registro OFI.

Ogni revisione è un documento: si prepara in bozza, si propone, la approva la
Direzione. Una revisione approvata non si modifica più; la successiva nasce
come copia.
"""
from __future__ import annotations

import calendar
import os
import uuid

from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.functional import cached_property

from .catalogo_27002 import TEMI
from .storage import PrivateSistemaGestioneStorage


class ControlloIso27002(models.Model):
    codice = models.CharField(max_length=8, unique=True)
    tema = models.CharField(max_length=3, choices=TEMI)
    titolo = models.CharField(max_length=200)
    ordine = models.PositiveIntegerField(db_index=True)

    class Meta:
        ordering = ["ordine"]
        verbose_name = "Controllo ISO/IEC 27002"
        verbose_name_plural = "Controlli ISO/IEC 27002"

    def __str__(self) -> str:
        return f"{self.codice} {self.titolo}"


class SoaRevisione(models.Model):
    STATO_BOZZA = "BOZZA"
    STATO_PROPOSTA = "PROPOSTA"
    STATO_APPROVATA = "APPROVATA"
    STATO_SUPERATA = "SUPERATA"
    STATO_CHOICES = [
        (STATO_BOZZA, "Bozza"),
        (STATO_PROPOSTA, "Proposta alla Direzione"),
        (STATO_APPROVATA, "Approvata (in vigore)"),
        (STATO_SUPERATA, "Superata"),
    ]
    STATI_MODIFICABILI = (STATO_BOZZA,)

    numero = models.PositiveIntegerField(unique=True, help_text="Indice di revisione del MOD.165")
    soglia_rischio = models.PositiveSmallIntegerField(
        "Soglia di accettabilità del rischio", default=30,
        help_text="MOD.165: un rischio residuo fino a questo valore è accettabile (scala 0-64).",
    )
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_BOZZA, db_index=True)
    motivo = models.CharField(max_length=255, blank=True, default="", help_text="Descrizione della revisione")
    origine = models.CharField(max_length=255, blank=True, default="", help_text="Es. import dal PDF MOD.165")

    preparata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    proposta_il = models.DateTimeField(null=True, blank=True)
    approvata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    approvata_il = models.DateTimeField(null=True, blank=True)

    copia_firmata = models.FileField(
        upload_to="sistema_gestione/soa/%Y/", storage=PrivateSistemaGestioneStorage(), blank=True,
    )
    copia_firmata_nome = models.CharField(max_length=255, blank=True, default="")
    copia_firmata_caricata_il = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-numero"]
        verbose_name = "Revisione SoA"
        verbose_name_plural = "Revisioni SoA"

    def __str__(self) -> str:
        return f"SoA Rev.{self.numero} ({self.get_stato_display()})"

    @property
    def modificabile(self) -> bool:
        return self.stato in self.STATI_MODIFICABILI


class SoaVoce(models.Model):
    LIVELLO_CHOICES = [
        (0, "0 - Non applicato"),
        (1, "1"),
        (2, "2"),
        (3, "3"),
        (4, "4 - Pienamente applicato"),
    ]
    VULNERABILITA_CHOICES = [(0, "0"), (1, "1 - Bassa"), (2, "2"), (3, "3"), (4, "4 - Alta")]
    # Corrispondenza usata dal MOD.165: più il controllo è applicato, più bassa la vulnerabilità.
    VULNERABILITA_DA_LIVELLO = {0: 0, 1: 4, 2: 3, 3: 2, 4: 1}

    revisione = models.ForeignKey(SoaRevisione, on_delete=models.CASCADE, related_name="voci")
    controllo = models.ForeignKey(ControlloIso27002, on_delete=models.PROTECT, related_name="voci")
    livello = models.PositiveSmallIntegerField(choices=LIVELLO_CHOICES, default=0)
    vulnerabilita = models.PositiveSmallIntegerField(choices=VULNERABILITA_CHOICES, default=0)
    riferimenti = models.TextField(blank=True, default="", help_text="Procedure, moduli, evidenze interne")
    giustificazione = models.TextField(blank=True, default="", help_text="Motivo dell'inclusione o dell'esclusione")

    # «Required by» del MOD.165
    obbligo_legislativo = models.BooleanField(default=False)
    obbligo_normativo = models.BooleanField(default=False)
    obbligo_regolatorio = models.BooleanField(default=False)
    obbligo_cliente = models.BooleanField(default=False)
    buona_pratica = models.BooleanField(default=False)

    # Piano di trattamento (foglio «Threat Monitoring»)
    azione = models.TextField(blank=True, default="")
    responsabile = models.CharField(max_length=150, blank=True, default="")
    scadenza = models.DateField(null=True, blank=True)
    livello_atteso = models.PositiveSmallIntegerField(choices=LIVELLO_CHOICES, null=True, blank=True)
    vulnerabilita_attesa = models.PositiveSmallIntegerField(choices=VULNERABILITA_CHOICES, null=True, blank=True)
    ofi = models.ForeignKey(
        "gestione_specifiche.RegistroOFI", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )

    aggiornata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["controllo__ordine"]
        constraints = [
            models.UniqueConstraint(fields=["revisione", "controllo"], name="sg_soa_voce_unica_per_revisione"),
        ]
        verbose_name = "Voce SoA"
        verbose_name_plural = "Voci SoA"

    def __str__(self) -> str:
        return f"Rev.{self.revisione.numero} · {self.controllo.codice}"

    @property
    def applicabile(self) -> bool:
        return self.livello > 0

    @property
    def obblighi_label(self) -> str:
        etichette = [
            label for flag, label in (
                (self.obbligo_legislativo, "Legislativo"),
                (self.obbligo_normativo, "Normativo"),
                (self.obbligo_regolatorio, "Regolatorio"),
                (self.obbligo_cliente, "Cliente"),
                (self.buona_pratica, "Buona pratica"),
            ) if flag
        ]
        return ", ".join(etichette)

    @property
    def ha_azione_aperta(self) -> bool:
        return bool((self.azione or "").strip()) and (self.livello_atteso is None or self.livello < self.livello_atteso)

    def azione_scaduta(self, oggi=None) -> bool:
        oggi = oggi or timezone.localdate()
        return self.ha_azione_aperta and bool(self.scadenza) and self.scadenza < oggi


class ThreatIntelligence(models.Model):
    """Registro annuale delle attività di threat intelligence (MOD.165, ultimo foglio; controllo 5.7)."""

    ESITO_ACQUISITA = "ACQUISITA"
    ESITO_NON_PERTINENTE = "NON_PERTINENTE"
    ESITO_AZIONE = "AZIONE"
    ESITO_CHOICES = [
        (ESITO_ACQUISITA, "Informazione acquisita"),
        (ESITO_NON_PERTINENTE, "Non pertinente"),
        (ESITO_AZIONE, "Richiede azione"),
    ]

    data = models.DateField(default=timezone.localdate, db_index=True)
    fonte = models.CharField(max_length=150)
    informazione = models.TextField(help_text="Informazione o minaccia")
    esito = models.CharField(max_length=15, choices=ESITO_CHOICES, default=ESITO_ACQUISITA)
    azione = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    ofi = models.ForeignKey(
        "gestione_specifiche.RegistroOFI", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    registrato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "Attività di threat intelligence"
        verbose_name_plural = "Registro threat intelligence"

    def __str__(self) -> str:
        return f"{self.data:%d/%m/%Y} · {self.fonte}"


# ---------------------------------------------------------------------------
# Audit interni EN 9100 (MOD.034 / MOD.035A / MOD.035B)
# ---------------------------------------------------------------------------


def default_sede_audit() -> str:
    """Sede predefinita configurabile, senza incorporare dati aziendali nel codice."""
    return str(os.environ.get("SISTEMA_GESTIONE_AUDIT_SEDE", "") or "").strip()


class Auditor(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="qualifiche_auditor_sistema_gestione",
    )
    nome_esterno = models.CharField(max_length=200, blank=True, default="")
    ente_esterno = models.CharField(max_length=200, blank=True, default="")
    interno = models.BooleanField(default=True)
    req_diploma = models.BooleanField(default=False)
    req_norme = models.BooleanField(default=False)
    req_tecniche_audit = models.BooleanField(default=False)
    req_settore = models.BooleanField(default=False)
    req_esperienza_2_anni = models.BooleanField(default=False)
    requisiti_verificati_il = models.DateField(null=True, blank=True)
    audit_svolti_pregressi = models.PositiveIntegerField(default=0)
    approvato_ceo_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    approvato_ceo_il = models.DateTimeField(null=True, blank=True)
    formazione_processi_il = models.DateField(null=True, blank=True)
    qualifica_scadenza = models.DateField(
        "Scadenza della qualifica", null=True, blank=True,
        help_text="Oltre questa data l'auditor non è qualificato finché i requisiti non vengono riverificati.",
    )
    norme_abilitate = models.CharField(
        "Norme per cui è abilitato", max_length=120, blank=True, default="",
        help_text="Vuoto = tutte le norme del sistema di gestione.",
    )
    attivo = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    NORME = [("en9100", "EN 9100"), ("iso45001", "ISO 45001"), ("iso14001", "ISO 14001"),
             ("iso27001", "ISO/IEC 27001"), ("pdr125", "UNI/PdR 125")]

    class Meta:
        ordering = ["-attivo", "nome_esterno", "user__last_name", "user__first_name"]
        verbose_name = "Auditor interno/esterno"
        verbose_name_plural = "Auditor interni/esterni"

    def __str__(self) -> str:
        return self.nome

    def clean(self):
        super().clean()
        if self.interno and not self.user_id:
            raise ValidationError({"user": "Un auditor interno deve essere collegato a un utente del portale."})
        if not self.interno and not self.nome_esterno.strip():
            raise ValidationError({"nome_esterno": "Indica il nome dell'auditor esterno."})
        if not self.interno and not self.ente_esterno.strip():
            raise ValidationError({"ente_esterno": "Indica l'ente dell'auditor esterno."})

    @property
    def nome(self) -> str:
        if self.user_id:
            return (self.user.get_full_name() or self.user.get_username()).strip()
        return self.nome_esterno.strip() or f"Auditor {self.pk or ''}".strip()

    @property
    def audit_svolti(self) -> int:
        if not self.pk:
            return int(self.audit_svolti_pregressi or 0)
        dal_portale = Audit.objects.filter(
            models.Q(lead_auditor=self) | models.Q(auditor=self), stato=Audit.STATO_CHIUSO,
        ).distinct().count()
        return int(self.audit_svolti_pregressi or 0) + dal_portale

    @property
    def qualificato(self) -> bool:
        requisiti = (
            self.req_diploma, self.req_norme, self.req_tecniche_audit,
            self.req_settore, self.req_esperienza_2_anni,
        )
        esterno_approvato = self.interno or bool(self.approvato_ceo_da_id and self.approvato_ceo_il and self.formazione_processi_il)
        return bool(all(requisiti) and self.requisiti_verificati_il and esterno_approvato and self.audit_svolti >= 4
                    and not self.qualifica_scaduta)

    @property
    def qualifica_scaduta(self) -> bool:
        from django.utils import timezone

        if self.qualifica_scadenza and self.qualifica_scadenza < timezone.localdate():
            return True
        formazione = self.qualifica_formazione
        return bool(formazione and formazione["scaduta"])

    @cached_property
    def qualifica_formazione(self) -> dict | None:
        """La qualifica «auditor» della persona in Formazione, se scelta nelle impostazioni."""
        from .services.qualifiche import qualifica_auditor

        return qualifica_auditor(self)

    @property
    def norme_abilitate_set(self) -> set[str]:
        return {n.strip() for n in (self.norme_abilitate or "").split(",") if n.strip()}

    def abilitato_per(self, norme: set[str]) -> bool:
        abilitate = self.norme_abilitate_set
        return not abilitate or norme <= abilitate


class CicloAudit(models.Model):
    """Ciclo di certificazione (di norma triennale): raggruppa i programmi annuali MOD.034
    per verificare che ogni processo e ogni clausola siano coperti nel triennio."""

    nome = models.CharField(max_length=120)
    anno_inizio = models.PositiveSmallIntegerField()
    anno_fine = models.PositiveSmallIntegerField()
    note = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-anno_inizio"]
        constraints = [models.CheckConstraint(condition=models.Q(anno_fine__gte=models.F("anno_inizio")), name="sg_ciclo_anni_ordinati")]
        verbose_name = "Ciclo di audit"
        verbose_name_plural = "Cicli di audit"

    def __str__(self) -> str:
        return f"{self.nome} ({self.anno_inizio}-{self.anno_fine})"

    def clean(self):
        super().clean()
        if self.anno_inizio and self.anno_fine and not 0 <= self.anno_fine - self.anno_inizio <= 2:
            raise ValidationError({"anno_fine": "Il ciclo copre al massimo tre anni consecutivi."})

    @property
    def anni(self) -> list[int]:
        return list(range(self.anno_inizio, self.anno_fine + 1))


class ProgrammaAudit(models.Model):
    STATO_BOZZA = "BOZZA"
    STATO_PROPOSTA = "PROPOSTA"
    STATO_APPROVATO = "APPROVATO"
    STATO_SUPERATO = "SUPERATO"
    STATO_CHOICES = [
        (STATO_BOZZA, "Bozza"),
        (STATO_PROPOSTA, "Proposto"),
        (STATO_APPROVATO, "Approvato"),
        (STATO_SUPERATO, "Superato"),
    ]

    anno = models.PositiveSmallIntegerField(db_index=True)
    revisione = models.PositiveSmallIntegerField(default=0)
    stato = models.CharField(max_length=12, choices=STATO_CHOICES, default=STATO_BOZZA, db_index=True)
    motivo_revisione = models.CharField(max_length=255, blank=True, default="")
    motivo_rifiuto = models.CharField(max_length=500, blank=True, default="")
    rif_riesame = models.CharField(max_length=255, blank=True, default="")
    periodi = models.TextField(blank=True, default="")
    esclusioni_27002 = models.TextField(blank=True, default="")
    preparato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    proposto_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    proposto_il = models.DateTimeField(null=True, blank=True)
    approvato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    approvato_il = models.DateTimeField(null=True, blank=True)
    convalidato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    convalidato_il = models.DateTimeField(null=True, blank=True)
    copia_firmata = models.FileField(
        upload_to="sistema_gestione/audit/programmi/%Y/", storage=PrivateSistemaGestioneStorage(), blank=True,
    )
    copia_firmata_nome = models.CharField(max_length=255, blank=True, default="")
    copia_firmata_caricata_il = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-anno", "-revisione"]
        constraints = [
            models.UniqueConstraint(fields=["anno", "revisione"], name="sg_programma_anno_revisione_unici"),
        ]
        verbose_name = "Programma audit (MOD.034)"
        verbose_name_plural = "Programmi audit (MOD.034)"

    def __str__(self) -> str:
        return f"Programma audit {self.anno} Rev.{self.revisione}"

    @property
    def modificabile(self) -> bool:
        return self.stato == self.STATO_BOZZA


class Processo(models.Model):
    codice = models.CharField(max_length=30, unique=True)
    nome = models.CharField(max_length=200)
    categoria = models.CharField(max_length=20, choices=[
        ("DIREZIONALE", "Direzionale"), ("OPERATIVO", "Operativo"), ("SUPPORTO", "Supporto"),
    ], default="OPERATIVO")
    responsabile = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.PROTECT, related_name="processi_sgi")
    # Struttura della Qualità: ruolo owner del processo (CEO, SAM, EM, PM, OPM…) e
    # tipo principale/ausiliario. Modificabili anche dalla Struttura organizzativa
    # dell'Anagrafica: stessa riga, stessa revisione.
    TIPO_PRINCIPALE = "PRINCIPALE"
    TIPO_AUSILIARIO = "AUSILIARIO"
    TIPO_CHOICES = [(TIPO_PRINCIPALE, "Principale"), (TIPO_AUSILIARIO, "Ausiliario")]
    tipo = models.CharField(max_length=12, choices=TIPO_CHOICES, blank=True, default="",
                            verbose_name="Tipo di processo")
    ruolo_owner = models.ForeignKey(
        "anagrafica.RuoloOperativo", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="processi_owner", verbose_name="Ruolo owner",
        help_text="Ruolo della struttura che è owner del processo.",
    )
    enti = models.CharField(max_length=255, blank=True)
    scopo = models.TextField(blank=True)
    input = models.TextField(blank=True)
    output = models.TextField(blank=True)
    rischi = models.TextField(blank=True)
    indicatori = models.TextField(blank=True)
    procedure = models.TextField(blank=True)
    fonte_documentale = models.TextField(blank=True, help_text="File, revisione, pagina e impronta della fonte; discrepanze da verificare.")
    punti_9100 = models.CharField(max_length=255, blank=True)
    punti_45001 = models.CharField(max_length=255, blank=True)
    punti_14001 = models.CharField(max_length=255, blank=True)
    punti_27001 = models.CharField(max_length=255, blank=True)
    punti_pdr125 = models.CharField(max_length=255, blank=True)
    criticita = models.PositiveSmallIntegerField(default=2, choices=[(1,"Bassa"),(2,"Media"),(3,"Alta")])
    frequenza_mesi = models.PositiveSmallIntegerField(default=12)
    requisiti_cliente = models.TextField(
        "Requisiti cliente o ente", blank=True,
        help_text="Es. audit annuale richiesto dal cliente su un processo speciale. Aumenta la priorità.",
    )
    attivo = models.BooleanField(default=True)
    revisione = models.PositiveIntegerField(default=1, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["codice"]
        verbose_name_plural = "Processi"

    def __str__(self):
        return f"{self.codice} - {self.nome}"

    def snapshot(self):
        dati = {f.name: getattr(self, f.name) for f in self._meta.fields
                if f.name not in {"responsabile", "ruolo_owner", "updated_at"}}
        dati["ruolo_owner_id"] = self.ruolo_owner_id
        dati["ruolo_owner"] = self.ruolo_owner.etichetta if self.ruolo_owner_id else ""
        dati["responsabile_id"] = self.responsabile_id
        dati["responsabile"] = ((self.responsabile.get_full_name() or self.responsabile.get_username())
                                if self.responsabile_id else "")
        dati["checklist"] = list(self.checklist.filter(attiva=True).values(
            "id", "codice", "norma", "punti", "domanda", "criterio", "suggerimento", "revisione"
        )) if self.pk else []
        return dati


class ProcessoRevisione(models.Model):
    processo = models.ForeignKey(Processo, on_delete=models.PROTECT, related_name="revisioni")
    numero = models.PositiveIntegerField()
    dati = models.JSONField(default=dict)
    motivo = models.CharField(max_length=500)
    autore = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    creata_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-numero"]
        constraints = [models.UniqueConstraint(fields=["processo", "numero"], name="sg_processo_rev_unica")]


class RigaProgramma(models.Model):
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.PROTECT, related_name="righe")
    programma = models.ForeignKey(ProgrammaAudit, on_delete=models.CASCADE, related_name="righe")
    ordine = models.PositiveIntegerField(default=100)
    area = models.CharField(max_length=255)
    enti = models.CharField(max_length=255, blank=True, default="")
    punti_9100 = models.CharField(max_length=255, blank=True, default="")
    punti_45001 = models.CharField(max_length=255, blank=True, default="")
    punti_14001 = models.CharField(max_length=255, blank=True, default="")
    punti_27001 = models.CharField(max_length=255, blank=True, default="")
    punti_pdr125 = models.CharField(max_length=255, blank=True, default="")
    altre_normative = models.CharField(max_length=500, blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Riga programma audit"
        verbose_name_plural = "Righe programma audit"

    def __str__(self) -> str:
        return self.area


class Audit(models.Model):
    TIPO_SISTEMA = "SISTEMA"
    TIPO_MANDATORIO_CLIENTE = "MANDATORIO_CLIENTE"
    TIPO_STRAORDINARIO = "STRAORDINARIO"
    TIPO_CHOICES = [
        (TIPO_SISTEMA, "Sistema SGI (RAIS)"),
        (TIPO_MANDATORIO_CLIENTE, "Mandatorio cliente (RAI)"),
        (TIPO_STRAORDINARIO, "Straordinario"),
    ]
    STATO_PIANIFICATO = "PIANIFICATO"
    STATO_PIANO_APPROVATO = "PIANO_APPROVATO"
    STATO_IN_CORSO = "IN_CORSO"
    STATO_RAPPORTO = "RAPPORTO"
    STATO_CHIUSO = "CHIUSO"
    STATO_ANNULLATO = "ANNULLATO"
    STATO_CHOICES = [
        (STATO_PIANIFICATO, "Pianificato"),
        (STATO_PIANO_APPROVATO, "Piano approvato"),
        (STATO_IN_CORSO, "In corso"),
        (STATO_RAPPORTO, "Rapporto in valutazione"),
        (STATO_CHIUSO, "Chiuso"),
        (STATO_ANNULLATO, "Annullato"),
    ]
    COM_EMAIL = "EMAIL"
    COM_CALENDARIO = "CALENDARIO"
    COM_OUTLOOK = "OUTLOOK"
    COM_CHOICES = [(COM_EMAIL, "Email"), (COM_CALENDARIO, "Email + invito calendario"),
                   (COM_OUTLOOK, "Invito Outlook con richiesta di conferma")]

    numero = models.CharField(max_length=40, unique=True)
    programma = models.ForeignKey(
        ProgrammaAudit, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit",
    )
    righe = models.ManyToManyField(RigaProgramma, blank=True, related_name="audit_collegati")
    tipo = models.CharField(max_length=24, choices=TIPO_CHOICES, default=TIPO_SISTEMA)
    # Modulistica: MOD.035A/B (MT CN 12) oppure MOD.171/168 dell'audit ISMS (MT CN 276).
    MODULO_SGI = "SGI"
    MODULO_ISMS = "ISMS"
    MODULO_CHOICES = [
        (MODULO_SGI, "Audit di sistema SGI (MOD.035A / MOD.035B)"),
        (MODULO_ISMS, "Audit ISMS ISO/IEC 27001 (MOD.171 / MOD.168)"),
    ]
    modulo = models.CharField(
        "Modulistica", max_length=4, choices=MODULO_CHOICES, default=MODULO_SGI,
        help_text="L'audit ISMS usa il piano MOD.171 e il rapporto MOD.168 con i 93 controlli precompilati dalla SoA.",
    )
    en9100 = models.BooleanField(default=True)
    iso45001 = models.BooleanField(default=False)
    iso14001 = models.BooleanField(default=False)
    iso27001 = models.BooleanField(default=False)
    pdr125 = models.BooleanField(default=False)
    # MT CN 70 §5.3: ogni anno almeno un audit interno Part 145 di sistema e uno di prodotto.
    PART145_SISTEMA = "SISTEMA"
    PART145_PRODOTTO = "PRODOTTO"
    PART145_CHOICES = [("", "No"), (PART145_SISTEMA, "Sì — audit di sistema"), (PART145_PRODOTTO, "Sì — audit di prodotto")]
    part145 = models.CharField(
        max_length=10, choices=PART145_CHOICES, blank=True, default="", verbose_name="Perimetro Part 145",
        help_text="Audit interno sulle attività Part 145: l'anno ne richiede almeno uno di sistema e uno di prodotto "
                  "(MT CN 70). Compare nel Dossier PART 145.",
    )
    lead_auditor = models.ForeignKey(Auditor, on_delete=models.PROTECT, related_name="audit_come_lead")
    auditor = models.ManyToManyField(Auditor, blank=True, related_name="audit_come_membro")
    processi = models.TextField(blank=True, default="")
    processi_catalogo = models.ManyToManyField(Processo, blank=True, related_name="audit")
    processi_snapshot = models.JSONField(default=list, blank=True)
    checklist_norme = models.BooleanField(
        "Carica le checklist delle norme spuntate", default=True,
        help_text="Togli la spunta per un audit con le sole checklist per argomento.")
    checklist_argomenti = models.ManyToManyField(
        "ChecklistModello", blank=True, related_name="audit_scelti", verbose_name="Checklist per argomento o cliente")
    ripresa_da = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="riprese",
        verbose_name="Riprendi la checklist di un audit precedente",
        help_text="Riporta le stesse checklist per argomento, nella revisione attiva, e le domande aggiuntive. "
                  "Gli esiti non si copiano: si consultano nella verifica.")
    punti_norma = models.TextField(blank=True, default="")
    procedure_criteri = models.TextField(blank=True, default="")
    esclusioni = models.TextField(blank=True, default="Nessuna")
    data_inizio = models.DateField()
    data_fine = models.DateField(null=True, blank=True)
    durata_stimata = models.CharField(max_length=100, blank=True, default="")
    sede = models.CharField(max_length=255, blank=True, default=default_sede_audit)
    metodo_intervista = models.BooleanField(default=True)
    metodo_esame_documenti = models.BooleanField(default=True)
    metodo_osservazione_diretta = models.BooleanField(default=False)
    metodo_verifica_evidenze = models.BooleanField(default=True)
    comunicazione_il = models.DateTimeField(null=True, blank=True)
    comunicazione_metodo = models.CharField(max_length=12, choices=COM_CHOICES, blank=True, default="")
    outlook_event_id = models.CharField(max_length=255, blank=True, default="")
    outlook_organizer_email = models.EmailField(blank=True, default="")
    conferme_aggiornate_il = models.DateTimeField(null=True, blank=True)
    motivo_annullamento = models.CharField(max_length=500, blank=True, default="")
    annullato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    annullato_il = models.DateTimeField(null=True, blank=True)
    preavviso_deroga_motivo = models.TextField(blank=True, default="")
    imparzialita_deroga_motivo = models.TextField(blank=True, default="")
    imparzialita_deroga_approvata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    imparzialita_deroga_approvata_il = models.DateTimeField(null=True, blank=True)
    stato = models.CharField(max_length=20, choices=STATO_CHOICES, default=STATO_PIANIFICATO, db_index=True)

    piano_approvato_lead_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    piano_approvato_lead_il = models.DateTimeField(null=True, blank=True)
    piano_approvato_direzione_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    piano_approvato_direzione_il = models.DateTimeField(null=True, blank=True)
    rapporto_firmato_auditor_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    rapporto_firmato_auditor_il = models.DateTimeField(null=True, blank=True)
    rapporto_convalidato_ente_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    rapporto_convalidato_ente_il = models.DateTimeField(null=True, blank=True)
    rapporto_valutato_rdd_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    rapporto_valutato_rdd_il = models.DateTimeField(null=True, blank=True)
    riepilogo_generato = models.TextField(blank=True, default="")
    giudizio = models.TextField(blank=True, default="")
    punti_forza = models.TextField(blank=True, default="")
    valutazione_rdd = models.TextField(blank=True, default="")
    car_autorizzate = models.TextField(blank=True, default="")
    copia_firmata_piano = models.FileField(
        upload_to="sistema_gestione/audit/piani/%Y/", storage=PrivateSistemaGestioneStorage(), blank=True,
    )
    copia_firmata_piano_nome = models.CharField(max_length=255, blank=True, default="")
    copia_firmata_rapporto = models.FileField(
        upload_to="sistema_gestione/audit/rapporti/%Y/", storage=PrivateSistemaGestioneStorage(), blank=True,
    )
    copia_firmata_rapporto_nome = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_inizio", "-numero"]
        verbose_name = "Audit interno"
        verbose_name_plural = "Audit interni"

    def __str__(self) -> str:
        return self.numero

    @property
    def norme_label(self) -> str:
        valori = []
        for flag, label in (
            (self.en9100, "EN 9100:2018"), (self.iso45001, "ISO 45001:2018"), (self.iso14001, "ISO 14001:2015"),
            (self.iso27001, "ISO/IEC 27001:2022"), (self.pdr125, "UNI/PdR 125:2022"),
        ):
            if flag:
                valori.append(label)
        return ", ".join(valori)

    @property
    def norme_codici(self) -> set[str]:
        return {codice for codice, _label in Auditor.NORME if getattr(self, codice, False)}

    @property
    def is_isms(self) -> bool:
        return self.modulo == self.MODULO_ISMS

    @property
    def codice_piano(self) -> str:
        return "MOD.171" if self.is_isms else "MOD.035A"

    @property
    def codice_rapporto(self) -> str:
        return "MOD.168" if self.is_isms else "MOD.035B"

    def utente_e_auditor(self, user) -> bool:
        if not user or not getattr(user, "is_authenticated", False):
            return False
        return bool(
            (self.lead_auditor.user_id == user.id)
            or self.auditor.filter(user_id=user.id).exists()
        )


class CellaProgramma(models.Model):
    STATO_PR = "PR"
    STATO_RP = "RP"
    STATO_ST = "ST"
    STATO_CHOICES = [(STATO_PR, "Programmata"), (STATO_RP, "Riprogrammata"), (STATO_ST, "Straordinaria")]

    riga = models.ForeignKey(RigaProgramma, on_delete=models.CASCADE, related_name="celle")
    mese = models.PositiveSmallIntegerField(choices=[(n, str(n)) for n in range(1, 13)])
    stato = models.CharField(max_length=2, choices=STATO_CHOICES, default=STATO_PR)
    audit = models.ForeignKey(Audit, null=True, blank=True, on_delete=models.SET_NULL, related_name="celle_programma")

    class Meta:
        ordering = ["mese"]
        constraints = [
            models.UniqueConstraint(fields=["riga", "mese"], name="sg_cella_unica_riga_mese"),
            models.CheckConstraint(condition=models.Q(mese__gte=1, mese__lte=12), name="sg_cella_mese_1_12"),
        ]
        verbose_name = "Cella programma audit"
        verbose_name_plural = "Celle programma audit"

    def __str__(self) -> str:
        return f"{self.riga} - {self.mese:02d} ({self.stato})"


class AuditPersona(models.Model):
    RUOLO_TEAM = "TEAM"
    RUOLO_AUDITATO = "AUDITATO"
    RUOLO_PROCESSO = "PROCESSO"
    RUOLO_CHOICES = [
        (RUOLO_TEAM, "Team di audit"), (RUOLO_AUDITATO, "Auditato"),
        (RUOLO_PROCESSO, "Responsabile del processo"),
    ]
    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="persone")
    nome = models.CharField(max_length=200)
    funzione_ente = models.CharField(max_length=200, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    ruolo = models.CharField(max_length=12, choices=RUOLO_CHOICES)
    data_intervista = models.DateField(null=True, blank=True)
    intervistato = models.BooleanField(default=False)
    CONFERMA_CHOICES = [("", "Non richiesta"), ("IN_ATTESA", "In attesa"), ("ACCETTATO", "Accettato"),
                        ("PROVVISORIO", "Provvisorio"), ("RIFIUTATO", "Rifiutato")]
    conferma_stato = models.CharField(max_length=12, choices=CONFERMA_CHOICES, blank=True, default="")
    conferma_il = models.DateTimeField(null=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_come_persona",
        help_text="Utente del portale: vede i propri rilievi in «I miei rilievi».",
    )

    class Meta:
        ordering = ["ruolo", "nome"]

    def save(self, *args, **kwargs):
        # Collegamento all'utente solo per email esatta e univoca: mai per nome o prefisso.
        # Se l'email cambia il collegamento si ricalcola: il vecchio utente perde la visibilità.
        if self.pk and self.user_id:
            precedente = AuditPersona.objects.filter(pk=self.pk).values_list("email", flat=True).first()
            if (precedente or "").strip().lower() != self.email.strip().lower():
                self.user = None
        if not self.user_id and self.email.strip():
            from django.contrib.auth import get_user_model

            candidati = list(get_user_model().objects.filter(email__iexact=self.email.strip(), is_active=True)[:2])
            if len(candidati) == 1:
                self.user = candidati[0]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.nome


class AuditAgenda(models.Model):
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.PROTECT, related_name="attivita_audit")
    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="agenda")
    quando = models.DateTimeField()
    processo_area = models.CharField(max_length=255)
    attivita = models.TextField(blank=True, default="")
    auditor = models.CharField(max_length=200, blank=True, default="")
    ordine = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ["quando", "ordine", "id"]

    def __str__(self) -> str:
        return f"{self.quando:%d/%m/%Y %H:%M} - {self.processo_area}"


class ChecklistModello(models.Model):
    CODICE_EN9100_FOLDER_B = "EN9100_FOLDER_B"
    CODICE_ISO45001 = "ISO45001"
    CODICE_PDR125 = "PDR125"
    # Flag norma dell'audit -> checklist caricata all'avvio (una revisione attiva per codice).
    CODICE_PER_NORMA = {
        "en9100": CODICE_EN9100_FOLDER_B,
        "iso45001": CODICE_ISO45001,
        "pdr125": CODICE_PDR125,
    }
    # Checklist per argomento o cliente: codice generato, si scelgono nel piano invece di seguire la norma.
    PREFISSO_ARGOMENTO = "ARG-"
    codice = models.CharField(max_length=40)
    norma = models.CharField("Specifica e revisione", max_length=100)
    cliente = models.CharField("Cliente o ente", max_length=100, blank=True, default="")
    revisione = models.PositiveSmallIntegerField(default=0)
    titolo = models.CharField(max_length=255)
    origine = models.CharField(max_length=255, blank=True, default="")
    attivo = models.BooleanField(default=True, db_index=True)
    importato_il = models.DateTimeField(auto_now_add=True)
    preparato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    attivato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    attivato_il = models.DateTimeField(null=True, blank=True)
    motivo = models.CharField("Motivo della revisione", max_length=255, blank=True, default="")

    class Meta:
        ordering = ["codice", "-revisione"]
        constraints = [
            models.UniqueConstraint(fields=["codice", "revisione"], name="sg_checklist_codice_revisione_unici"),
        ]

    def __str__(self) -> str:
        return f"{self.titolo} Rev.{self.revisione}"

    @property
    def per_argomento(self) -> bool:
        return self.codice.startswith(self.PREFISSO_ARGOMENTO)

    @staticmethod
    def chiave_sezione(sezione) -> tuple:
        """Ordine delle sezioni di più checklist nello stesso audit: EN 9100, ISO 45001, PdR 125, poi le altre."""
        ordine = list(ChecklistModello.CODICE_PER_NORMA.values())
        codice = sezione.modello.codice
        return (ordine.index(codice) if codice in ordine else len(ordine), sezione.modello_id, sezione.ordine, sezione.pk)


class ChecklistSezione(models.Model):
    modello = models.ForeignKey(ChecklistModello, on_delete=models.CASCADE, related_name="sezioni")
    codice = models.CharField(max_length=20)
    titolo = models.CharField(max_length=255)
    criteri = models.TextField(blank=True, default="")
    ordine = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ["ordine", "id"]
        constraints = [
            models.UniqueConstraint(fields=["modello", "codice"], name="sg_checklist_sezione_unica"),
        ]

    def __str__(self) -> str:
        return f"{self.codice} - {self.titolo}"


class ChecklistDomanda(models.Model):
    sezione = models.ForeignKey(ChecklistSezione, on_delete=models.CASCADE, related_name="domande")
    specifica = models.CharField("Specifica e revisione", max_length=100, blank=True, default="",
                                 help_text="Solo se diversa da quella della checklist.")
    punti = models.CharField(max_length=100)
    requisito = models.TextField("Requisito", blank=True, default="")
    testo = models.TextField()
    evidenza_richiesta = models.TextField("Evidenza richiesta", blank=True, default="")
    ordine = models.PositiveIntegerField(default=100)
    attiva = models.BooleanField(default=True)
    # Identità della domanda: resta la stessa nelle nuove revisioni della checklist.
    chiave = models.UUIDField(default=uuid.uuid4, editable=False, db_index=True)

    class Meta:
        ordering = ["ordine", "id"]

    def __str__(self) -> str:
        return f"{self.punti} - {self.testo[:60]}"


class RequisitoDaRiverificare(models.Model):
    """Riga del MOD.133 collegata a una domanda di checklist: da riverificare nel primo audit utile.

    Punta alla ``chiave`` della domanda, non alla riga: così vale in ogni revisione della checklist.
    Non crea voci nel MOD.174 e non tocca la scadenza di recepimento della specifica.
    """

    riga = models.ForeignKey(
        "gestione_specifiche.RigaMOD133", on_delete=models.PROTECT, related_name="requisiti_checklist",
        verbose_name="Riga MOD.133",
    )
    checklist = models.CharField("Checklist", max_length=40)  # ChecklistModello.codice
    chiave = models.UUIDField("Domanda", db_index=True)
    collegato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    collegato_il = models.DateTimeField(default=timezone.now)
    # Valorizzati alla chiusura dell'audit che ha verificato la domanda.
    esito = models.ForeignKey(
        "AuditEsito", null=True, blank=True, on_delete=models.PROTECT, related_name="requisiti_verificati",
    )
    verificato_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Requisito da riverificare"
        verbose_name_plural = "Requisiti da riverificare"
        ordering = ["collegato_il", "id"]
        constraints = [
            models.UniqueConstraint(fields=["riga", "chiave"], name="sg_requisito_riga_domanda_unici"),
        ]

    def __str__(self) -> str:
        return f"{self.riga} -> {self.checklist}"


class ChecklistProcesso(models.Model):
    processo = models.ForeignKey(Processo, on_delete=models.PROTECT, related_name="checklist")
    codice = models.CharField(max_length=30)
    norma = models.CharField(max_length=12, choices=[("en9100", "EN 9100"), ("iso45001", "ISO 45001"), ("iso14001", "ISO 14001"), ("iso27001", "ISO/IEC 27001"), ("pdr125", "UNI/PdR 125")], default="en9100")
    punti = models.CharField(max_length=100)
    domanda = models.TextField()
    criterio = models.TextField()
    suggerimento = models.TextField(blank=True)
    ordine = models.PositiveIntegerField(default=100)
    revisione = models.PositiveIntegerField(default=1)
    attiva = models.BooleanField(default=True)
    aggiornata_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "codice"]
        constraints = [models.UniqueConstraint(fields=["processo", "codice"], name="sg_check_processo_codice")]

    def __str__(self):
        return f"{self.processo.codice}/{self.codice} Rev.{self.revisione}"


class AuditEsito(models.Model):
    ESITO_CONFORME = "CONFORME"
    ESITO_PUNTO_FORZA = "PF"
    ESITO_OSSERVAZIONE = "OSS"
    ESITO_OFI = "OFI"
    ESITO_NC = "NC"
    ESITO_NA = "NA"
    ESITO_CHOICES = [
        (ESITO_CONFORME, "Conforme"), (ESITO_PUNTO_FORZA, "Punto di forza"),
        (ESITO_OSSERVAZIONE, "Osservazione"), (ESITO_OFI, "OFI"),
        (ESITO_NC, "NC"), (ESITO_NA, "N/A"),
    ]
    # Esiti che registrano un rilievo con riferimento al requisito (ISO 19011 §6.4.8).
    ESITI_RILIEVO = {ESITO_OSSERVAZIONE, ESITO_OFI, ESITO_NC}
    GRAVITA_MAGGIORE = "MAGGIORE"
    GRAVITA_MINORE = "MINORE"
    GRAVITA_CHOICES = [(GRAVITA_MAGGIORE, "NC maggiore"), (GRAVITA_MINORE, "NC minore")]
    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="esiti")
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.PROTECT, related_name="esiti_audit")
    modello_processo = models.ForeignKey(ChecklistProcesso, null=True, blank=True, on_delete=models.PROTECT)
    domanda_snapshot = models.JSONField(default=dict, blank=True)
    strutturato = models.BooleanField(default=False)
    versione = models.PositiveIntegerField(default=0)
    documento = models.CharField(max_length=255, blank=True)
    revisione_documento = models.CharField(max_length=100, blank=True)
    campione = models.TextField(blank=True)
    data_verifica = models.DateField(null=True, blank=True)
    requisito_atteso = models.TextField(blank=True)
    scostamento = models.TextField(blank=True)
    responsabile_azione = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="rilievi_audit_assegnati")
    scadenza_azione = models.DateField(null=True, blank=True)
    domanda = models.ForeignKey(
        ChecklistDomanda, null=True, blank=True, on_delete=models.PROTECT, related_name="esiti",
    )
    sezione = models.ForeignKey(
        ChecklistSezione, null=True, blank=True, on_delete=models.PROTECT, related_name="esiti_aggiuntivi",
    )
    punti_aggiuntivi = models.CharField(max_length=100, blank=True, default="")
    testo_aggiuntivo = models.TextField(blank=True, default="")
    esito = models.CharField(max_length=10, choices=ESITO_CHOICES, blank=True, default="")
    gravita = models.CharField(max_length=8, choices=GRAVITA_CHOICES, blank=True, default="")
    clausola = models.CharField(
        "Clausola / requisito", max_length=100, blank=True, default="",
        help_text="Lascia vuoto per usare i punti norma della domanda.",
    )
    evidenze = models.TextField(blank=True, default="")
    ofi = models.ForeignKey(
        "gestione_specifiche.RegistroOFI", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    # Ultimo tentativo di autosalvataggio applicato: un retry dopo una risposta persa (rete
    # instabile) torna lo stesso esito invece di un falso conflitto di versione.
    bozza_token = models.CharField(max_length=40, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["domanda__sezione__ordine", "domanda__ordine", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["audit", "domanda"],
                condition=models.Q(domanda__isnull=False),
                name="sg_esito_unico_audit_domanda",
            ),
            models.UniqueConstraint(fields=["audit", "modello_processo"], condition=models.Q(modello_processo__isnull=False), name="sg_esito_unico_processo"),
        ]

    def clean(self):
        super().clean()
        if not self.domanda_id and not self.testo_aggiuntivo.strip():
            raise ValidationError({"testo_aggiuntivo": "Descrivi la domanda aggiuntiva."})

    @property
    def sezione_effettiva(self):
        return self.domanda.sezione if self.domanda_id else self.sezione

    @property
    def punti(self) -> str:
        return self.domanda_snapshot.get("punti") or (self.domanda.punti if self.domanda_id else self.punti_aggiuntivi)

    @property
    def testo(self) -> str:
        return self.domanda_snapshot.get("domanda") or (self.domanda.testo if self.domanda_id else self.testo_aggiuntivo)

    @property
    def clausola_effettiva(self) -> str:
        return (self.clausola or "").strip() or (self.punti or "").strip()

    @property
    def esito_label(self) -> str:
        if self.esito == self.ESITO_NC and self.gravita:
            return self.get_gravita_display()
        return self.get_esito_display()


class AuditSezioneCar(models.Model):
    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="car_sezioni")
    sezione = models.ForeignKey(ChecklistSezione, on_delete=models.PROTECT, related_name="car_audit")
    car_aperta = models.BooleanField(default=False)

    class Meta:
        ordering = ["sezione__ordine"]
        constraints = [
            models.UniqueConstraint(fields=["audit", "sezione"], name="sg_car_unica_audit_sezione"),
        ]


class AuditAllegato(models.Model):
    esito = models.ForeignKey(AuditEsito, on_delete=models.PROTECT, related_name="allegati")
    file = models.FileField(upload_to="sistema_gestione/evidenze/%Y/%m/", storage=PrivateSistemaGestioneStorage())
    nome = models.CharField(max_length=200)
    sha256 = models.CharField(max_length=64)
    dimensione = models.PositiveIntegerField()
    caricato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    caricato_il = models.DateTimeField(auto_now_add=True)


class AuditVerificaEfficacia(models.Model):
    esito = models.ForeignKey(AuditEsito, on_delete=models.PROTECT, related_name="verifiche_efficacia")
    risultato = models.CharField(max_length=16, choices=[("EFFICACE", "Efficace"), ("NON_EFFICACE", "Non efficace"), ("DA_RIVERIFICARE", "Da riverificare")])
    metodo = models.TextField()
    evidenza = models.TextField()
    data_verifica = models.DateField()
    prossima_verifica = models.DateField(null=True, blank=True)
    verificato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    registrato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-registrato_il", "-pk"]


class AuditRapportoVersione(models.Model):
    """Rapporto MOD.035B congelato: emissione alla chiusura o archivio prima di una revisione.

    Il PDF archiviato non si rigenera: l'impronta SHA-256 permette di dimostrare che il
    documento consegnato all'ente coincide con quello conservato.
    """

    TIPO_EMISSIONE = "EMISSIONE"
    TIPO_REVISIONE = "REVISIONE"
    TIPO_CHOICES = [(TIPO_EMISSIONE, "Emissione"), (TIPO_REVISIONE, "Archiviato per revisione")]

    audit = models.ForeignKey(Audit, on_delete=models.PROTECT, related_name="versioni_rapporto")
    numero = models.PositiveIntegerField()
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES, default=TIPO_REVISIONE)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    motivo = models.CharField(max_length=500)
    snapshot = models.JSONField(default=dict)
    pdf = models.FileField(upload_to="sistema_gestione/revisioni/%Y/", storage=PrivateSistemaGestioneStorage())
    copia_firmata = models.FileField(blank=True, storage=PrivateSistemaGestioneStorage())
    autore = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    creata_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-numero"]
        constraints = [models.UniqueConstraint(fields=["audit", "numero"], name="sg_rapporto_versione_unica")]

    IMMUTABILI = ("audit_id", "numero", "tipo", "sha256", "pdf")

    def save(self, *args, **kwargs):
        # Una versione archiviata non cambia: si può solo collegarle la copia firmata.
        if self.pk:
            prima = AuditRapportoVersione.objects.filter(pk=self.pk).values("audit_id", "numero", "tipo", "sha256", "pdf").first()
            if prima and any(str(prima[c]) != str(getattr(self, c) if c != "pdf" else self.pdf.name) for c in self.IMMUTABILI):
                raise ValidationError("Il rapporto archiviato non è modificabile: si crea una nuova revisione.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Il rapporto archiviato non si elimina.")


class AuditPreparazione(models.Model):
    audit = models.OneToOneField(Audit, on_delete=models.CASCADE, related_name="preparazione")
    audit_precedenti = models.TextField("Audit precedenti: riferimenti ed esame, oppure assenza motivata")
    car_cliente = models.TextField("CAR cliente: riferimenti e stato, oppure assenza motivata")
    documenti_registrazioni = models.TextField("Documenti e registrazioni da campionare, revisioni e disponibilita")
    obiettivi_carenze = models.TextField("Obiettivi della verifica e carenze da approfondire")
    origine_ai = models.BooleanField(default=False, help_text="Partita da una bozza AI poi verificata dall'auditor.")
    verificato_da = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    verificato_il = models.DateTimeField(auto_now=True)


class RegolaCAR(models.Model):
    """Termini e apertura delle CAR (MT CN 11): la regola generale (``ente`` vuoto) e le eccezioni per cliente o ente.

    In un'eccezione i campi vuoti valgono come nella regola generale. I termini si calcolano una volta,
    all'apertura della CAR: cambiare la regola non sposta le CAR già aperte.
    """

    GIORNI = "GIORNI"
    LAVORATIVI = "LAVORATIVI"
    MESI = "MESI"
    UNITA_CHOICES = [(GIORNI, "giorni"), (LAVORATIVI, "giorni lavorativi"), (MESI, "mesi")]
    DA_RICHIESTA = "RICHIESTA"
    DA_RILIEVO = "RILIEVO"
    DECORRENZA_CHOICES = [(DA_RICHIESTA, "Dalla richiesta della CAR"), (DA_RILIEVO, "Dalla data del rilievo")]
    APRE_MANUALE = "MANUALE"
    APRE_MAGGIORI = "MAGGIORI"
    APRE_SEMPRE = "SEMPRE"
    APERTURA_CHOICES = [(APRE_MANUALE, "A mano, quando serve o è richiesta"),
                        (APRE_MAGGIORI, "Da sola per le NC maggiori"), (APRE_SEMPRE, "Da sola per ogni NC")]
    TERMINI = ("contenimento", "analisi", "chiusura")

    ente = models.CharField("Cliente o ente", max_length=200, unique=True, blank=True, default="",
                            help_text="Vale per ogni nome che contiene queste parole: «Cliente Alfa» copre anche «Cliente Alfa S.p.A.».")
    contenimento_valore = models.PositiveSmallIntegerField("Contenimento entro", null=True, blank=True)
    contenimento_unita = models.CharField(max_length=10, choices=UNITA_CHOICES, default=GIORNI)
    analisi_valore = models.PositiveSmallIntegerField("Analisi delle cause entro", null=True, blank=True)
    analisi_unita = models.CharField(max_length=10, choices=UNITA_CHOICES, default=GIORNI)
    chiusura_valore = models.PositiveSmallIntegerField("Chiusura entro", null=True, blank=True)
    chiusura_unita = models.CharField(max_length=10, choices=UNITA_CHOICES, default=GIORNI)
    decorrenza = models.CharField("I termini partono", max_length=10, choices=DECORRENZA_CHOICES, blank=True, default="")
    apertura = models.CharField("La CAR si apre", max_length=10, choices=APERTURA_CHOICES, blank=True, default="")
    aggiornata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    aggiornata_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ente"]
        verbose_name = "Regola delle CAR"
        verbose_name_plural = "Regole delle CAR"

    def __str__(self) -> str:
        return self.ente or "Regola generale"


class IncaricoAudit(models.Model):
    """Chi svolge una funzione su CAR, rilievi e Self Audit LPT (``services/incarichi.FUNZIONI``).

    Senza nessuna scelta vale il permesso di ruolo del portale indicato dalla funzione.
    """

    funzione = models.CharField(max_length=20, unique=True)
    ruoli_organigramma = models.ManyToManyField("anagrafica.RuoloOperativo", blank=True, related_name="+")
    ruoli_portale = models.ManyToManyField("core.AccessGroup", blank=True, related_name="+")
    persone = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="+")
    # Altri gruppi già definiti: 2° livello, 3° livello, auditor interni.
    include = models.JSONField(default=list, blank=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Incarico audit"
        verbose_name_plural = "Incarichi audit"

    def __str__(self) -> str:
        return self.funzione


class DelegaIncarico(models.Model):
    """Una persona svolge una funzione al posto di chi ne è incaricato, per un periodo. Revocata, resta nello storico."""

    funzione = models.CharField(max_length=20, db_index=True)
    delegato = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="deleghe_audit",
                                 verbose_name="Persona delegata")
    dal = models.DateField("Dal")
    al = models.DateField("Al", null=True, blank=True, help_text="Vuoto = fino alla revoca.")
    motivo = models.CharField("Motivo", max_length=250, blank=True, default="")
    creata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    creata_il = models.DateTimeField(auto_now_add=True)
    revocata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    revocata_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-dal", "-pk"]
        verbose_name = "Delega audit"
        verbose_name_plural = "Deleghe audit"

    def __str__(self) -> str:
        return f"{self.funzione} · {self.delegato}"


class AzioneCorrettivaAudit(models.Model):
    # Stesso schema dell'analisi cause delle NC di produzione (anomalie.AnomaliaNC, sezione tolta), così i due
    # registri si leggono allo stesso modo.
    METODO_CINQUE_PERCHE = "CINQUE_PERCHE"
    METODO_ISHIKAWA = "ISHIKAWA"
    METODO_ESTERNA = "ESTERNA"
    METODO_CHOICES = [
        (METODO_CINQUE_PERCHE, "5 perché"), (METODO_ISHIKAWA, "Ishikawa (6M)"),
        (METODO_ESTERNA, "Documento esterno"),
    ]
    ISHIKAWA = {
        "manodopera": "Manodopera", "metodo": "Metodo", "macchina": "Macchina",
        "materiale": "Materiale", "misura": "Misura", "ambiente": "Ambiente",
    }

    registro = models.OneToOneField("gestione_specifiche.RegistroOFI", on_delete=models.PROTECT, related_name="car_procedurale")
    data_richiesta = models.DateField("Data richiesta CAR")
    scadenza_concordata = models.DateField(
        "Chiusura richiesta entro", null=True, blank=True,
        help_text="Data chiesta dal cliente, dall'ente o dall'auditor. Vuota = termine delle impostazioni.",
    )
    # Termini della regola in vigore all'apertura (``services/regole_car``). Vuoti nelle CAR nate prima:
    # per quelle valgono 1 e 3 mesi dalla richiesta.
    regola_nome = models.CharField(max_length=200, blank=True, default="")
    contenimento_entro = models.DateField("Contenimento entro", null=True, blank=True)
    analisi_entro = models.DateField("Analisi delle cause entro", null=True, blank=True)
    chiusura_entro = models.DateField(null=True, blank=True)
    contenuta_il = models.DateField("Contenimento attuato il", null=True, blank=True)
    responsabile = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="car_assegnate")
    analisi_metodo = models.CharField("Metodo di analisi", max_length=14, choices=METODO_CHOICES, blank=True, default="")
    analisi_perche = models.JSONField(default=list, blank=True)
    analisi_ishikawa = models.JSONField(default=dict, blank=True)
    causa = models.TextField("Analisi della causa radice", blank=True)
    contenimento = models.TextField("Azione di contenimento", blank=True)
    azione = models.TextField("Azione correttiva e modifiche documentali", blank=True)
    analizzata_il = models.DateField("Data valutazione cause e azioni", null=True, blank=True)
    evidenza_attuazione = models.TextField("Evidenza di attuazione", blank=True)
    evidenza_efficacia = models.TextField("Metodo, campione e risultato della verifica di efficacia", blank=True)
    proroga_al = models.DateField(null=True, blank=True)
    motivo_proroga = models.TextField(blank=True)
    proroga_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    proroga_il = models.DateTimeField(null=True)
    approvata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    approvata_il = models.DateTimeField(null=True)
    approvazione_esterna = models.CharField("Riferimento approvazione cliente/ente, se richiesta esterna", max_length=250, blank=True)
    origine_esterna = models.BooleanField("CAR richiesta da cliente/ente", default=False)
    chiusa_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    chiusa_il = models.DateTimeField(null=True)
    versione = models.PositiveIntegerField(default=0)
    sollecitata_il = models.DateField(null=True, blank=True)
    escalation_il = models.DateField(null=True, blank=True)

    @property
    def analisi_compilata(self) -> bool:
        return bool(
            (self.causa or "").strip()
            or any(str(x or "").strip() for x in (self.analisi_perche or []))
            or any(str(v or "").strip() for v in (self.analisi_ishikawa or {}).values())
        )

    @property
    def scadenza_analisi(self):
        from .services.audit_automation import aggiungi_mesi
        entro = self.analisi_entro or aggiungi_mesi(self.data_richiesta, 1)
        # Se la chiusura è chiesta prima di un mese, l'analisi non può scadere dopo la chiusura.
        return min(entro, self.scadenza_concordata) if self.scadenza_concordata else entro

    @property
    def scadenza_chiusura(self):
        from .services.audit_automation import aggiungi_mesi
        return self.proroga_al or self.scadenza_concordata or self.termine_regola

    @property
    def termine_regola(self):
        """Chiusura prevista dalla regola, senza date concordate né proroghe."""
        from .services.audit_automation import aggiungi_mesi
        return self.chiusura_entro or aggiungi_mesi(self.data_richiesta, 3)

    @property
    def contenimento_in_attesa(self) -> bool:
        return bool(self.contenimento_entro and not self.contenuta_il and not self.chiusa_il)


class RilevazioneKpi(models.Model):
    processo = models.ForeignKey(Processo, on_delete=models.PROTECT, related_name="rilevazioni_kpi")
    codice = models.CharField(max_length=40)
    periodo_da = models.DateField()
    periodo_a = models.DateField()
    formula = models.CharField(max_length=20, choices=[("PERCENTUALE", "Numeratore / denominatore x 100"), ("RAPPORTO", "Numeratore / denominatore"), ("VENDOR", "Vendor Rating: OTD x 0,30 + OQD x 0,70")])
    numeratore = models.DecimalField("Numeratore (per VR: consegne puntuali)", max_digits=18, decimal_places=4)
    denominatore = models.DecimalField("Denominatore (per VR: consegne totali)", max_digits=18, decimal_places=4)
    pezzi_nc = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    pezzi_totali = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    fonte_filtri = models.TextField("Fonte, campo data, filtri ed esclusioni applicati")
    target = models.DecimalField(max_digits=18, decimal_places=4)
    verso = models.CharField(max_length=3, choices=[("MIN", "Valore almeno pari al target"), ("MAX", "Valore al massimo pari al target")])
    valore_precedente = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    confrontabile = models.BooleanField(default=True)
    motivo_non_confrontabilita = models.TextField(blank=True)
    commento = models.TextField("Analisi, cause e azioni proposte")
    riferimento_riesame = models.CharField("Riferimento VRS / obiettivo approvato", max_length=250)
    autore = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrata_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-periodo_a", "-pk"]


# --- Audit esterni e certificazioni ---------------------------------------------

NORME_SGI = (("en9100", "EN 9100"), ("iso45001", "ISO 45001"), ("iso14001", "ISO 14001"),
             ("iso27001", "ISO/IEC 27001"), ("pdr125", "UNI/PdR 125"))


class Certificazione(models.Model):
    """Certificato del sistema di gestione rilasciato da un ente (o qualifica cliente/autorità)."""

    NORMA_CHOICES = [
        ("EN9100", "EN 9100"), ("ISO9001", "ISO 9001"), ("ISO45001", "ISO 45001"), ("ISO14001", "ISO 14001"),
        ("ISO27001", "ISO/IEC 27001"), ("PDR125", "UNI/PdR 125"), ("PART145", "Part 145"), ("ALTRO", "Altro"),
    ]
    PREAVVISO_GIORNI = 90

    norma = models.CharField(max_length=10, choices=NORMA_CHOICES)
    descrizione = models.CharField("Descrizione (se «Altro» o qualifica cliente)", max_length=200, blank=True, default="")
    ente = models.CharField("Ente / cliente che rilascia", max_length=200)
    numero = models.CharField("Numero certificato", max_length=100, blank=True, default="")
    campo_applicazione = models.TextField("Campo di applicazione", blank=True, default="")
    emesso_il = models.DateField("Emesso il", null=True, blank=True)
    scade_il = models.DateField("Scade il")
    prossima_sorveglianza = models.DateField("Prossimo audit di sorveglianza", null=True, blank=True)
    attiva = models.BooleanField(default=True)
    note = models.TextField(blank=True, default="")
    qualifiche_richieste = models.ManyToManyField(
        "anagrafica.TipoQualifica", blank=True, related_name="certificazioni_sgi",
        verbose_name="Qualifiche del personale collegate",
        help_text="Le qualifiche di Formazione che questo certificato presuppone: la scheda mostra quante sono "
                  "valide, in scadenza o scadute.",
    )
    aggiornata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    aggiornata_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-attiva", "scade_il", "norma"]
        verbose_name = "Certificazione"
        verbose_name_plural = "Certificazioni"

    def __str__(self) -> str:
        nome = self.descrizione if self.norma == "ALTRO" and self.descrizione else self.get_norma_display()
        return f"{nome} · {self.ente}"

    @property
    def giorni_alla_scadenza(self) -> int:
        return (self.scade_il - timezone.localdate()).days

    @property
    def stato(self) -> str:
        """``scaduta``, ``in_scadenza`` (entro il preavviso), ``valida`` o ``ritirata``."""
        if not self.attiva:
            return "ritirata"
        giorni = self.giorni_alla_scadenza
        if giorni < 0:
            return "scaduta"
        return "in_scadenza" if giorni <= self.PREAVVISO_GIORNI else "valida"

    @property
    def nome_breve(self) -> str:
        return self.descrizione if self.norma == "ALTRO" and self.descrizione else self.get_norma_display()

    @property
    def documento_corrente(self):
        """L'ultimo certificato caricato (usa il prefetch di ``documenti`` se c'è)."""
        return next(iter(self.documenti.all()), None)

    @property
    def sorveglianza_superata(self) -> bool:
        """La data della prossima sorveglianza è passata: va registrato l'audit o aggiornata la data."""
        return bool(self.attiva and self.prossima_sorveglianza and self.prossima_sorveglianza < timezone.localdate())


def upload_to_certificato(instance, filename: str) -> str:
    from django.utils.text import get_valid_filename
    return f"sistema_gestione/certificati/{instance.certificazione_id}/{get_valid_filename(filename)}"


class CertificazioneDocumento(models.Model):
    """Copia del certificato. Un rinnovo aggiunge un documento: i precedenti restano come storico."""

    certificazione = models.ForeignKey(Certificazione, on_delete=models.CASCADE, related_name="documenti")
    file = models.FileField(upload_to=upload_to_certificato, storage=PrivateSistemaGestioneStorage())
    nome = models.CharField(max_length=200)
    sha256 = models.CharField(max_length=64)
    emesso_il = models.DateField(null=True, blank=True)
    scade_il = models.DateField(null=True, blank=True)
    caricato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    caricato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-caricato_il", "-pk"]
        verbose_name = "Copia del certificato"
        verbose_name_plural = "Copie del certificato"

    def __str__(self) -> str:
        return self.nome


def upload_to_audit_esterno(instance, filename: str) -> str:
    from django.utils.text import get_valid_filename
    return f"sistema_gestione/audit_esterni/{instance.pk or 'nuovo'}/{get_valid_filename(filename)}"


class AuditEsterno(models.Model):
    """Audit di parte terza (ente di certificazione) o seconda parte (cliente, autorità), e Self Audit LPT.

    I rilievi diventano voci del Registro OFI (MOD.174) con origine questo audit e
    fonte l'ente: nessun registro separato.
    """

    TIPO_CHOICES = [
        ("CERTIFICAZIONE", "Certificazione iniziale"), ("SORVEGLIANZA", "Sorveglianza"),
        ("RINNOVO", "Rinnovo"), ("CLIENTE", "Audit del cliente"), ("AUTORITA", "Ispezione di un'autorità"),
        ("SPECIALE", "Audit speciale / straordinario"), ("SELF_LPT", "Self Audit LPT"),
    ]
    # Audit interno del reparto LPT: checklist e verbale in PDF, rilievi trascritti. Stesso fascicolo
    # e stesso calendario degli audit esterni, ma è 1P: pagine e conteggi degli enti lo escludono.
    TIPO_SELF = "SELF_LPT"
    STATO_PIANIFICATO = "PIANIFICATO"
    STATO_SVOLTO = "SVOLTO"
    STATO_CHIUSO = "CHIUSO"
    STATO_CHOICES = [(STATO_PIANIFICATO, "Pianificato"), (STATO_SVOLTO, "Svolto"), (STATO_CHIUSO, "Chiuso")]
    ESITO_CHOICES = [
        ("", "—"), ("CONFERMATO", "Certificato confermato / raccomandato"),
        ("CONFERMATO_CON_AZIONI", "Confermato con azioni da chiudere"),
        ("SOSPESO", "Certificato sospeso o non raccomandato"), ("POSITIVO", "Esito positivo"),
        ("NEGATIVO", "Esito negativo"),
    ]

    tipo = models.CharField(max_length=14, choices=TIPO_CHOICES)
    certificazione = models.ForeignKey(Certificazione, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="audit")
    ente = models.CharField("Ente / cliente / autorità", max_length=200)
    data_inizio = models.DateField("Dal")
    data_fine = models.DateField("Al", null=True, blank=True)
    # Mese previsto senza giorno: ``data_inizio`` vale il primo del mese, così ordinamenti e filtri
    # restano quelli. A video si usa sempre ``periodo``, per le scadenze ``data_limite``.
    data_da_definire = models.BooleanField("Data da definire", default=False)
    RICORRENZA_CHOICES = [(6, "Ogni 6 mesi"), (12, "Ogni anno"), (24, "Ogni 2 anni"), (36, "Ogni 3 anni")]
    ricorrenza_mesi = models.PositiveSmallIntegerField(
        "Si ripete", choices=RICORRENZA_CHOICES, null=True, blank=True,
        help_text="Il calendario mostra i prossimi audit previsti, da pianificare con un clic.")
    precedente = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="successivi", verbose_name="Audit precedente della serie")
    en9100 = models.BooleanField("EN 9100", default=False)
    iso45001 = models.BooleanField("ISO 45001", default=False)
    iso14001 = models.BooleanField("ISO 14001", default=False)
    iso27001 = models.BooleanField("ISO/IEC 27001", default=False)
    pdr125 = models.BooleanField("UNI/PdR 125", default=False)
    altre_norme = models.CharField("Altre norme o requisiti", max_length=200, blank=True, default="")
    auditor = models.CharField("Auditor dell'ente", max_length=200, blank=True, default="")
    ambito = models.TextField("Ambito, siti e processi verificati", blank=True, default="")
    stato = models.CharField(max_length=12, choices=STATO_CHOICES, default=STATO_PIANIFICATO, db_index=True)
    esito = models.CharField(max_length=22, choices=ESITO_CHOICES, blank=True, default="")
    risposta_entro = models.DateField("Piano azioni da inviare all'ente entro", null=True, blank=True)
    sintesi = models.TextField("Sintesi dell'esito e punti di forza", blank=True, default="")
    piano_inviato_il = models.DateField("Piano azioni inviato all'ente il", null=True, blank=True)
    piano_inviato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                         related_name="+")
    rapporto = models.FileField(upload_to=upload_to_audit_esterno, storage=PrivateSistemaGestioneStorage(),
                                blank=True)
    rapporto_nome = models.CharField(max_length=200, blank=True, default="")
    rapporto_sha256 = models.CharField(max_length=64, blank=True, default="")
    creato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data_inizio", "-pk"]
        verbose_name = "Audit esterno"
        verbose_name_plural = "Audit esterni"

    def __str__(self) -> str:
        return f"{self.titolo} {self.periodo}"

    def clean(self):
        if self.data_fine and self.data_inizio and self.data_fine < self.data_inizio:
            raise ValidationError({"data_fine": "La fine non può precedere l'inizio."})

    @property
    def parte(self) -> str:
        """1P = Self Audit LPT, 2P = audit del cliente, 3P = ente di certificazione o autorità."""
        return "1P" if self.is_self else "2P" if self.tipo == "CLIENTE" else "3P"

    @property
    def is_self(self) -> bool:
        return self.tipo == self.TIPO_SELF

    @property
    def titolo(self) -> str:
        return self.get_tipo_display() if self.is_self else f"{self.get_tipo_display()} {self.ente}"

    @property
    def periodo(self) -> str:
        return etichetta_periodo(self.data_inizio, self.data_da_definire, self.data_fine)

    @property
    def data_limite(self):
        """Ultimo giorno utile per iniziare: la data, oppure la fine del mese previsto."""
        if not self.data_da_definire:
            return self.data_inizio
        return self.data_inizio.replace(day=calendar.monthrange(self.data_inizio.year, self.data_inizio.month)[1])

    @property
    def norme_sigle(self) -> list[str]:
        sigle = [etichetta for campo, etichetta in NORME_SGI if getattr(self, campo)]
        if self.altre_norme.strip():
            sigle.append(self.altre_norme.strip())
        return sigle


def etichetta_periodo(inizio, da_definire: bool = False, fine=None) -> str:
    """«14/10/2026», «14/10/2026 – 15/10/2026» oppure «ottobre 2026» se il giorno manca."""
    if not inizio:
        return "—"
    if da_definire:
        from django.utils.formats import date_format
        return date_format(inizio, "F Y").lower()
    if fine and fine != inizio:
        return f"{inizio:%d/%m/%Y} – {fine:%d/%m/%Y}"
    return f"{inizio:%d/%m/%Y}"


class AuditEsternoSpostamento(models.Model):
    """Riprogrammazione di un audit esterno: periodo di prima, periodo nuovo e motivo."""

    audit = models.ForeignKey(AuditEsterno, on_delete=models.CASCADE, related_name="spostamenti")
    da_data = models.DateField()
    da_definire = models.BooleanField(default=False)
    a_data = models.DateField()
    a_definire = models.BooleanField(default=False)
    motivo = models.CharField(max_length=500)
    utente = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+")
    creato_il = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creato_il", "-pk"]
        verbose_name = "Riprogrammazione audit esterno"
        verbose_name_plural = "Riprogrammazioni audit esterni"

    def __str__(self) -> str:
        return f"{self.periodo_da} → {self.periodo_a}"

    @property
    def periodo_da(self) -> str:
        return etichetta_periodo(self.da_data, self.da_definire)

    @property
    def periodo_a(self) -> str:
        return etichetta_periodo(self.a_data, self.a_definire)


def upload_to_documento_audit(instance, filename: str) -> str:
    from django.utils.text import get_valid_filename
    cartella = f"interni/{instance.audit_id}" if instance.audit_id else f"esterni/{instance.audit_esterno_id}"
    return f"sistema_gestione/fascicolo/{cartella}/{get_valid_filename(filename)}"


class AuditDocumento(models.Model):
    """Documento PDF del fascicolo di un audit, interno o esterno.

    Il rapporto dell'ente e le copie firmate restano nei loro campi. Un documento tolto
    resta in archivio con chi e quando, ma non si scarica più.
    """

    PIANO = "PIANO"
    CHECKLIST = "CHECKLIST"
    EVIDENZA = "EVIDENZA"
    ALTRO = "ALTRO"
    TIPO_CHOICES = [(PIANO, "Piano di audit"), (CHECKLIST, "Checklist"), (EVIDENZA, "Evidenza"),
                    (ALTRO, "Altro documento")]

    audit = models.ForeignKey(Audit, null=True, blank=True, on_delete=models.PROTECT, related_name="documenti")
    audit_esterno = models.ForeignKey(AuditEsterno, null=True, blank=True, on_delete=models.PROTECT,
                                      related_name="documenti")
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    file = models.FileField(upload_to=upload_to_documento_audit, storage=PrivateSistemaGestioneStorage(),
                            max_length=255)
    nome = models.CharField(max_length=200)
    sha256 = models.CharField(max_length=64)
    dimensione = models.PositiveIntegerField()
    caricato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")
    caricato_il = models.DateTimeField(auto_now_add=True)
    rimosso_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    rimosso_il = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["tipo", "caricato_il", "pk"]
        constraints = [models.CheckConstraint(
            condition=(models.Q(audit__isnull=False, audit_esterno__isnull=True)
                       | models.Q(audit__isnull=True, audit_esterno__isnull=False)),
            name="sg_documento_un_solo_audit")]
        verbose_name = "Documento dell'audit"
        verbose_name_plural = "Documenti degli audit"

    def __str__(self) -> str:
        return self.nome


# ---------------------------------------------------------------------------
# Audit ISMS (MT CN 276): piano MOD.171 e rapporto MOD.168
# ---------------------------------------------------------------------------

RILIEVO_ISMS_NC = "NC"
RILIEVO_ISMS_COM = "COM"
RILIEVO_ISMS_AP = "AP"
RILIEVO_ISMS_CHOICES = [
    ("", "Nessun rilievo"),
    (RILIEVO_ISMS_NC, "NC - Non conformità"),
    (RILIEVO_ISMS_COM, "COM - Commento"),
    (RILIEVO_ISMS_AP, "AP - Area di miglioramento"),
]
GRAVITA_ISMS_CHOICES = [("", "-"), ("MAGGIORE", "NC maggiore"), ("MINORE", "NC minore")]
LIVELLO_ISMS_CHOICES = [(n, str(n)) for n in range(0, 5)]


class AuditIsms(models.Model):
    """Dati propri del MOD.171 (siti oggetto di audit) e del MOD.168 (testata e valutazioni)."""

    SI_NO_CHOICES = [("", "Da indicare"), ("NO", "No"), ("SI", "Sì")]
    EFFICACIA_NCMI_CHOICES = [
        ("", "Da indicare"), ("EFFICACI", "Efficaci"),
        ("NON_EFFICACI", "Non efficaci (rilasciare una NC maggiore)"), ("NON_PRESENTI", "Non presenti"),
    ]
    REPORT_PRECEDENTI_CHOICES = [
        ("", "Da indicare"), ("EFFICACE", "Efficace"), ("NON_EFFICACE", "Non efficace"),
        ("NA", "Non applicabile (per assenza di rilievi)"),
    ]
    COMMENTI_PRECEDENTI_CHOICES = [("", "Da indicare"), ("SI", "Sì"), ("NO", "No"), ("NON_PRESENTI", "Non presenti")]

    audit = models.OneToOneField(Audit, on_delete=models.CASCADE, related_name="isms")
    # MOD.171 - Elenco siti oggetto di audit
    sito_id = models.CharField("ID sito", max_length=10, blank=True, default="1")
    sito_campo = models.TextField("Campo d'applicazione (sito)", blank=True, default="")
    sito_remoto = models.BooleanField("Attività da remoto", default=False)
    sito_funzioni = models.TextField("Funzione e/o processi", blank=True, default="Tutti i processi in scopo")
    # MOD.168 - testata
    remoto_percentuale = models.PositiveSmallIntegerField("Attività in remoto (%)", null=True, blank=True)
    remoto_date = models.CharField("Data/e attività in remoto", max_length=200, blank=True, default="")
    remoto_ore = models.CharField("Durata in remoto (ore)", max_length=50, blank=True, default="")
    campo_date = models.CharField("Data/e attività in campo", max_length=200, blank=True, default="")
    campo_ore = models.CharField("Durata in campo (ore)", max_length=50, blank=True, default="")
    sito_indirizzo = models.TextField("Indirizzo del sito", blank=True, default="")
    campo_applicazione = models.TextField("Campo d'applicazione", blank=True, default="")
    numero_addetti = models.CharField("N.ro addetti", max_length=50, blank=True, default="")
    turni = models.CharField("Turni di lavoro", max_length=200, blank=True, default="")
    # MOD.168 - Modifiche significative avvenute dopo il precedente audit
    modifiche_sistema = models.CharField("Sistema di gestione / informazioni documentate", max_length=2, choices=SI_NO_CHOICES, blank=True, default="")
    modifiche_sistema_note = models.TextField("Modifiche al sistema: specificare", blank=True, default="")
    modifiche_campo = models.CharField("Campo di applicazione del sistema di gestione", max_length=2, choices=SI_NO_CHOICES, blank=True, default="")
    modifiche_campo_note = models.TextField("Modifiche al campo: specificare", blank=True, default="")
    modifiche_addetti = models.CharField("Numero addetti", max_length=2, choices=SI_NO_CHOICES, blank=True, default="")
    modifiche_addetti_note = models.TextField("Modifiche agli addetti: specificare", blank=True, default="")
    modifiche_altro = models.TextField(
        "Altro (prodotti/servizi, processi, installazioni, impianti, infrastrutture)", blank=True, default="",
    )
    # MOD.168 - valutazioni del team di audit
    efficacia_ncmi = models.CharField(
        "Azioni sulle NC minori del precedente audit", max_length=12, choices=EFFICACIA_NCMI_CHOICES, blank=True, default="",
    )
    report_precedenti = models.CharField(
        "Trattamento dei rilievi degli ultimi due audit", max_length=12, choices=REPORT_PRECEDENTI_CHOICES, blank=True, default="",
    )
    commenti_precedenti = models.CharField(
        "Analisi dei commenti del precedente audit", max_length=12, choices=COMMENTI_PRECEDENTI_CHOICES, blank=True, default="",
    )
    # SoA usata per precompilare i livelli e revisione proposta dopo la chiusura.
    soa_revisione = models.ForeignKey(
        SoaRevisione, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_isms",
    )
    soa_proposta = models.ForeignKey(
        SoaRevisione, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_isms_proposte",
    )
    soa_proposta_il = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Dati audit ISMS"
        verbose_name_plural = "Dati audit ISMS"

    def __str__(self) -> str:
        return f"ISMS {self.audit.numero}"


class _RilievoIsms(models.Model):
    evidenze = models.TextField("Evidenze e rilievi", blank=True, default="")
    rilievo = models.CharField(max_length=3, choices=RILIEVO_ISMS_CHOICES, blank=True, default="")
    gravita = models.CharField(max_length=8, choices=GRAVITA_ISMS_CHOICES, blank=True, default="")
    ofi = models.ForeignKey(
        "gestione_specifiche.RegistroOFI", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        if self.rilievo and not self.evidenze.strip():
            raise ValidationError({"evidenze": "Descrivi l'evidenza del rilievo."})
        if self.rilievo != RILIEVO_ISMS_NC:
            self.gravita = ""
        elif not self.gravita:
            raise ValidationError({"gravita": "Indica se la NC è maggiore o minore."})


class AuditIsmsRequisito(_RilievoIsms):
    """Riga della tabella «ISO 27001:2022 - Evidenze e rilievi» del MOD.168."""

    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="isms_requisiti")
    codice = models.CharField(max_length=40)
    titolo = models.CharField(max_length=255)
    ordine = models.PositiveIntegerField(default=100)

    class Meta:
        ordering = ["ordine", "id"]
        constraints = [models.UniqueConstraint(fields=["audit", "codice"], name="sg_isms_requisito_unico")]

    def __str__(self) -> str:
        return f"{self.codice} {self.titolo}"

    @property
    def riferimento(self) -> str:
        return f"ISO/IEC 27001:2022 {self.codice}"


class AuditIsmsControllo(_RilievoIsms):
    """Riga della tabella dei 93 controlli ISO/IEC 27002:2022 del MOD.168 (applicazione 0-4)."""

    audit = models.ForeignKey(Audit, on_delete=models.CASCADE, related_name="isms_controlli")
    controllo = models.ForeignKey(ControlloIso27002, on_delete=models.PROTECT, related_name="audit_isms")
    livello_soa = models.PositiveSmallIntegerField(choices=LIVELLO_ISMS_CHOICES, null=True, blank=True)
    livello = models.PositiveSmallIntegerField("Applicazione controllo", choices=LIVELLO_ISMS_CHOICES, null=True, blank=True)

    class Meta:
        ordering = ["controllo__ordine", "id"]
        constraints = [models.UniqueConstraint(fields=["audit", "controllo"], name="sg_isms_controllo_unico")]

    def __str__(self) -> str:
        return f"{self.audit.numero} {self.controllo.codice}"

    @property
    def riferimento(self) -> str:
        return f"ISO/IEC 27002:2022 {self.controllo.codice}"

    @property
    def differisce_da_soa(self) -> bool:
        return self.livello is not None and self.livello_soa is not None and self.livello != self.livello_soa



# ---------------------------------------------------------------------------
# Analisi del rischio del MOD.165 (Threat Risk, Threats vs Controls, OT Treatment Plan)
# ---------------------------------------------------------------------------

class RischioMinaccia(models.Model):
    """Una minaccia del registro dei rischi: il rischio residuo si calcola dalle vulnerabilità della SoA.

    Residuo = rischio inerente × vulnerabilità massima dei controlli collegati / 4 (come nel MOD.165).
    """

    revisione = models.ForeignKey(SoaRevisione, on_delete=models.CASCADE, related_name="minacce")
    ordine = models.PositiveIntegerField(default=100)
    gruppo = models.CharField("Gruppo", max_length=100, blank=True, default="")
    agente = models.CharField("Agente di minaccia", max_length=150, blank=True, default="")
    minaccia = models.CharField("Minaccia", max_length=255)
    rischio_inerente = models.PositiveSmallIntegerField("Rischio inerente", null=True, blank=True)
    controlli = models.ManyToManyField(ControlloIso27002, blank=True, related_name="minacce_rischio")
    residuo_registrato = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Rischio residuo letto dal MOD.165 all'import, per confronto.",
    )
    note = models.TextField(blank=True, default="")
    aggiornata_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["ordine", "id"]
        verbose_name = "Minaccia (analisi del rischio)"
        verbose_name_plural = "Minacce (analisi del rischio)"

    def __str__(self) -> str:
        return self.minaccia


class ScenarioRischioOT(models.Model):
    """Scenario del piano di trattamento OT (asset di produzione: CNC e macchine)."""

    revisione = models.ForeignKey(SoaRevisione, on_delete=models.CASCADE, related_name="scenari_ot")
    codice = models.CharField("ID", max_length=20)
    scenario = models.TextField("Scenario di rischio OT")
    minacce = models.TextField("Minacce collegate (RAR)", blank=True, default="")
    controlli = models.ManyToManyField(ControlloIso27002, blank=True, related_name="scenari_ot")
    misure = models.TextField("Misure esistenti", blank=True, default="")
    rischio_inerente = models.PositiveSmallIntegerField("Rischio inerente", null=True, blank=True)
    vulnerabilita_attesa = models.PositiveSmallIntegerField(
        "Vulnerabilità residua attesa", choices=SoaVoce.VULNERABILITA_CHOICES, null=True, blank=True,
    )
    azioni = models.TextField("Azioni", blank=True, default="")
    opzione = models.CharField("Opzione di trattamento", max_length=120, blank=True, default="")
    responsabile = models.CharField("Responsabile", max_length=150, blank=True, default="")
    scadenza = models.DateField("Scadenza", null=True, blank=True)
    stato = models.CharField("Stato", max_length=80, blank=True, default="")
    riferimenti = models.TextField("Riferimenti", blank=True, default="")
    aggiornato_da = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["codice", "id"]
        constraints = [models.UniqueConstraint(fields=["revisione", "codice"], name="sg_scenario_ot_unico")]
        verbose_name = "Scenario di rischio OT"
        verbose_name_plural = "Scenari di rischio OT"

    def __str__(self) -> str:
        return f"{self.codice} {self.scenario[:60]}"


class Riesame(models.Model):
    """Verbale di riesame della direzione (MOD.062, MT CN 19): chi prepara propone, il DIG approva."""

    STATO_BOZZA = "BOZZA"
    STATO_PROPOSTO = "PROPOSTO"
    STATO_APPROVATO = "APPROVATO"
    STATO_CHOICES = [(STATO_BOZZA, "Bozza"), (STATO_PROPOSTO, "Proposto alla Direzione"), (STATO_APPROVATO, "Approvato")]
    GRUPPO_INGRESSO = "INGRESSO"
    GRUPPO_USCITA = "USCITA"

    anno = models.PositiveSmallIntegerField("Anno")
    data = models.DateField("Data del verbale")
    data_intermedio = models.DateField("Riunione di riesame intermedio", null=True, blank=True)
    data_pianificazione = models.DateField("Pianificazione strategica", null=True, blank=True)
    periodo_dal = models.DateField("Dati dal")
    periodo_al = models.DateField("Dati al")
    documenti_esaminati = models.TextField("Documenti esaminati", blank=True, default="")
    stato = models.CharField(max_length=10, choices=STATO_CHOICES, default=STATO_BOZZA, db_index=True)
    indicatori_aggiornati_il = models.DateTimeField(null=True, blank=True)
    fotografia_precedenti = models.JSONField(default=list, blank=True)
    preparato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    proposto_il = models.DateTimeField(null=True, blank=True)
    approvato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")
    approvato_il = models.DateTimeField(null=True, blank=True)
    copia_firmata = models.FileField(upload_to="sistema_gestione/riesami/%Y/", storage=PrivateSistemaGestioneStorage(),
                                     blank=True)
    copia_firmata_nome = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-data", "-pk"]
        verbose_name = "Verbale di riesame"
        verbose_name_plural = "Verbali di riesame"

    def __str__(self) -> str:
        return f"Riesame {self.anno} del {self.data:%d/%m/%Y}"

    @property
    def modificabile(self) -> bool:
        return self.stato == self.STATO_BOZZA


class RiesamePartecipante(models.Model):
    riesame = models.ForeignKey(Riesame, on_delete=models.CASCADE, related_name="partecipanti")
    funzione = models.CharField("Funzione", max_length=80)
    utente = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+")
    nome = models.CharField("Nome", max_length=150, blank=True, default="")

    class Meta:
        ordering = ["pk"]

    @property
    def nominativo(self) -> str:
        if self.nome:
            return self.nome
        return (self.utente.get_full_name() or self.utente.get_username()) if self.utente_id else ""


class RiesameArgomento(models.Model):
    """Un argomento del verbale, con gli indicatori fissati e l'analisi di chi verbalizza."""

    riesame = models.ForeignKey(Riesame, on_delete=models.CASCADE, related_name="argomenti")
    codice = models.CharField(max_length=10)
    gruppo = models.CharField(max_length=10)
    titolo = models.CharField(max_length=200)
    ordine = models.PositiveSmallIntegerField(default=0)
    indicatori = models.JSONField(default=list, blank=True)
    analisi = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["ordine", "pk"]


class RiesameObiettivo(models.Model):
    """Obiettivo fissato nel verbale (MT CN 19 §6.5): torna nel riesame successivo per il raggiungimento."""

    STATO_APERTO = "APERTO"
    STATO_RAGGIUNTO = "RAGGIUNTO"
    STATO_PARZIALE = "PARZIALE"
    STATO_NON_RAGGIUNTO = "NON_RAGGIUNTO"
    STATO_RIPIANIFICATO = "RIPIANIFICATO"
    STATO_CHOICES = [
        (STATO_APERTO, "In corso"), (STATO_RAGGIUNTO, "Raggiunto"), (STATO_PARZIALE, "Raggiunto in parte"),
        (STATO_NON_RAGGIUNTO, "Non raggiunto"), (STATO_RIPIANIFICATO, "Ripianificato"),
    ]

    riesame = models.ForeignKey(Riesame, on_delete=models.CASCADE, related_name="obiettivi")
    descrizione = models.TextField("Obiettivo")
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.SET_NULL, related_name="obiettivi_riesame",
                                 verbose_name="Processo")
    indicatore = models.CharField("Indicatore di misurazione", max_length=200, blank=True, default="")
    risultato_atteso = models.CharField("Risultato da raggiungere", max_length=200, blank=True, default="")
    responsabile = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+", verbose_name="Responsabile")
    risorse = models.TextField("Risorse destinate", blank=True, default="")
    scadenza = models.DateField("Scadenza", null=True, blank=True)
    stato = models.CharField(max_length=15, choices=STATO_CHOICES, default=STATO_APERTO, db_index=True)
    nota = models.TextField("Livello raggiunto e motivi", blank=True, default="")
    chiuso_in = models.ForeignKey(Riesame, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="obiettivi_valutati")
    origine = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="ripianificati")

    class Meta:
        ordering = ["scadenza", "pk"]
        verbose_name = "Obiettivo del riesame"
        verbose_name_plural = "Obiettivi del riesame"

    def __str__(self) -> str:
        return self.descrizione[:80]

# --- Collegamento con gli altri moduli: processi ed eventi ------------------------


class RegolaProcesso(models.Model):
    """A quale processo del catalogo appartengono gli eventi di un altro modulo.

    ``testo`` è il reparto, l'area o il tipo scritto nell'evento. Processo vuoto = «non
    pertinente»: l'evento non riguarda un processo (es. infortunio in itinere).
    """

    FONTE_CHOICES = [
        ("incidente", "Incidenti e quasi infortuni"),
        ("suggerimento", "Suggestion Corner"),
        ("soc", "Incidenti informatici"),
    ]

    fonte = models.CharField(max_length=20, choices=FONTE_CHOICES)
    testo = models.CharField("Reparto, area o tipo", max_length=150)
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.CASCADE, related_name="regole_collegamento",
                                 verbose_name="Processo")
    aggiornata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    aggiornata_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["fonte", "testo"]
        verbose_name = "Regola reparto → processo"
        verbose_name_plural = "Regole reparto → processo"
        constraints = [models.UniqueConstraint(fields=["fonte", "testo"], name="sg_regola_processo_unica")]

    def __str__(self) -> str:
        return f"{self.get_fonte_display()}: {self.testo} → {self.processo or 'non pertinente'}"


class AssegnazioneProcesso(models.Model):
    """Correzione sulla singola voce di un altro modulo: vince sempre sulle regole."""

    fonte = models.CharField(max_length=20, choices=RegolaProcesso.FONTE_CHOICES)
    oggetto_id = models.PositiveIntegerField()
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.CASCADE, related_name="assegnazioni_eventi",
                                 verbose_name="Processo")
    aggiornata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    aggiornata_il = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Processo di un evento"
        verbose_name_plural = "Processi degli eventi"
        constraints = [models.UniqueConstraint(fields=["fonte", "oggetto_id"], name="sg_assegnazione_processo_unica")]

    def __str__(self) -> str:
        return f"{self.fonte} {self.oggetto_id} → {self.processo or 'non pertinente'}"


# --- Indicatori calcolati dai dati del portale --------------------------------------


class IndicatoreSGI(models.Model):
    """Indicatore rilevato in automatico ogni mese (catalogo in ``services/indicatori.py``)."""

    VERSO_CHOICES = [("MIN", "Almeno il target"), ("MAX", "Al massimo il target")]

    codice = models.CharField(max_length=20, unique=True)
    nome = models.CharField(max_length=150)
    unita = models.CharField(max_length=10, blank=True, default="")
    processo = models.ForeignKey(Processo, null=True, blank=True, on_delete=models.SET_NULL, related_name="indicatori_automatici")
    verso = models.CharField(max_length=3, choices=VERSO_CHOICES, default="MIN")
    target = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    attivo = models.BooleanField(default=True)
    aggiornato_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")
    aggiornato_il = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["codice"]
        verbose_name = "Indicatore SGI"
        verbose_name_plural = "Indicatori SGI"

    def __str__(self) -> str:
        return f"{self.codice} - {self.nome}"


class MisuraIndicatore(models.Model):
    """Valore di un mese. Il target è quello in vigore alla rilevazione: cambiarlo non riscrive lo storico."""

    indicatore = models.ForeignKey(IndicatoreSGI, on_delete=models.CASCADE, related_name="misure")
    periodo_da = models.DateField()
    periodo_a = models.DateField()
    valore = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    target = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    verso = models.CharField(max_length=3, choices=IndicatoreSGI.VERSO_CHOICES, default="MIN")
    rilevata_il = models.DateTimeField()
    commento = models.TextField("Cause e azioni", blank=True, default="")
    commentata_da = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")

    class Meta:
        ordering = ["-periodo_a"]
        verbose_name = "Misura di un indicatore"
        verbose_name_plural = "Misure degli indicatori"
        constraints = [models.UniqueConstraint(fields=["indicatore", "periodo_da"], name="sg_misura_unica_mese")]

    def __str__(self) -> str:
        return f"{self.indicatore.codice} {self.periodo_da:%m/%Y}"

    @property
    def raggiunto(self) -> bool | None:
        """None quando manca il valore o il target: non è né verde né rosso."""
        if self.valore is None or self.target is None:
            return None
        return self.valore >= self.target if self.verso == "MIN" else self.valore <= self.target
